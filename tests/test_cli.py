from __future__ import annotations

import csv
import gzip
import io
import json
import os
import subprocess
import sys

import pandas as pd
import pytest
from rich.console import Console

from conftest import excerpt_html
from fairness_ledger import __version__, load
from fairness_ledger.catalog import read_catalog, write_catalog
from fairness_ledger.cli import build_parser, main
from fairness_ledger.dataset import build_dataset, write_dataset
from fairness_ledger.deals import Deal, Filing
from fairness_ledger.labels import ANALYSIS_LABELS, fmt_range
from fairness_ledger.show import find_deal, render_deal


@pytest.fixture(scope="module")
def release(tmp_path_factory):
    root = tmp_path_factory.mktemp("rel")
    raw = root / "raw"
    filings, deals = [], []
    for accession, name, company, ticker in [
        ("0001374535-22-000001", "goldman_altra", "Altra Industrial Motion Corp.", "AIMC"),
        ("0000049615-12-000001", "lazard_chenergy", "CH Energy Group, Inc.", "CHG"),
    ]:
        path = raw / "filings" / accession / "p.htm.gz"
        path.parent.mkdir(parents=True)
        path.write_bytes(gzip.compress(excerpt_html(name).encode()))
        f = Filing(
            accession,
            "p.htm",
            "DEFM14A",
            "2022-10-31",
            accession[:10],
            company,
            "3560",
            "",
            (ticker,),
            company,
        )
        filings.append(f)
        deals.append(Deal(accession, [f]))
    frame, _ = build_dataset(deals, raw, workers=1)
    out = root / "release"
    write_dataset(frame, out)
    write_catalog(deals, out / "filings.csv")
    return out, raw


TWITTER = "0001193125-22-202163"


def run(capsys, *argv: str) -> tuple[int, str, str]:
    """Exit code, stdout and stderr of a command; argparse exits count as well."""
    try:
        code = main(list(argv))
    except SystemExit as exc:
        code = int(exc.code or 0)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_fmt_range():
    assert fmt_range(7.5, 9.5, "pct") == "7.5–9.5%"
    assert fmt_range(9.0, 9.0, "pct") == "9%"
    assert fmt_range(10.0, 12.0, "x") == "10–12x"
    assert fmt_range(21.0, 31.5, "usd") == "$21.00–$31.50"
    assert fmt_range(80.0, 80.0, "usd_million") == "$80.0m"


def test_find_deal_by_accession_ticker_and_name(release):
    out, _ = release
    filings = load(out, kind="filings")
    facts = load(out)
    assert find_deal(filings, "0001374535-22-000001", facts) == "0001374535-22-000001"
    assert find_deal(filings, "aimc", facts) == "0001374535-22-000001"
    assert find_deal(filings, "ch energy", facts) == "0000049615-12-000001"
    assert find_deal(filings, "ch energy") == "0000049615-12-000001"
    assert find_deal(filings, "no such company", facts) is None


@pytest.mark.parametrize("width", [80, 110])
def test_render_deal_shows_every_analysis_its_sentence_and_the_filing(release, width):
    out, _ = release
    console = Console(file=io.StringIO(), width=width, highlight=False, force_terminal=False)
    render_deal(console, load(out), load(out, kind="filings"), "0001374535-22-000001")
    text = console.file.getvalue()
    assert "Altra Industrial Motion Corp." in text
    assert "Target standalone · discounted cash flow\n" in text  # the title stays on one line
    assert "10–11%" in text
    assert "Goldman Sachs" in text
    assert "discount rates" in text  # the verbatim sentence under the table
    assert "https://www.sec.gov/Archives/edgar/data/1374535/000137453522000001/p.htm" in text
    assert "0001374535-22-000001:discount_rate:" in text


def test_links_are_written_for_terminals_that_support_them(release):
    out, _ = release
    console = Console(file=io.StringIO(), width=80, force_terminal=True, legacy_windows=False)
    render_deal(console, load(out), load(out, kind="filings"), "0001374535-22-000001")
    assert "\x1b]8;" in console.file.getvalue()
    assert "#:~:text=" in console.file.getvalue()


def test_many_advisors_never_lose_a_column():
    """At 80 columns every advisor of the deals with most advisors is still printed."""
    facts, filings = load(), load(kind="filings")
    dcf = facts[(facts["analysis"] == "dcf") & (facts["subject"] == "target")]
    crowded = dcf.groupby("deal_id")["advisor"].nunique().nlargest(5).index
    for deal_id in crowded:
        console = Console(file=io.StringIO(), width=80)
        render_deal(console, facts, filings, deal_id)
        text = console.file.getvalue()
        heads = [
            line for line in text.splitlines() if not line.startswith(("Fee", "Advisors", " " * 4))
        ]
        for name in set(dcf.loc[dcf["deal_id"] == deal_id, "advisor"]) - {"unattributed", "joint"}:
            assert any(name in line for line in heads)
        plain = [line for line in text.splitlines() if "https://" not in line]
        assert max(len(line) for line in plain) <= 80


def test_start_screen_lists_commands_that_work(capsys):
    code, out, err = run(capsys)
    assert (code, err) == (0, "")
    assert __version__ in out
    commands = [ln.split()[1:] for ln in out.splitlines() if ln.startswith("  fairness-ledger ")]
    assert len(commands) == 3
    for argv in commands:
        assert run(capsys, *argv)[0] == 0


def test_every_example_in_the_help_parses(capsys):
    parser = build_parser()
    choices = next(a.choices for a in parser._actions if a.dest == "command")
    assert set(choices) == {
        "search", "show", "football", "benchmark", "export", "cite", "report",
        "fetch", "extract", "verify", "evaluate",
    }  # fmt: skip
    for name, sub in choices.items():
        assert sub.description
        examples = [
            ln.strip() for ln in sub.epilog.splitlines() if ln.startswith("  fairness-ledger")
        ]
        assert examples, name
        for example in examples:
            args = next(csv.reader([example], delimiter=" "))[1:]
            assert parser.parse_args(args).command == name


def test_example_fact_id_in_the_help_exists():
    choices = next(a.choices for a in build_parser()._actions if a.dest == "command")
    fact_id = choices["cite"].epilog.split("cite ")[1].split()[0]
    assert (load()["fact_id"] == fact_id).any()


def test_show_by_symbol_name_and_accession(release, capsys):
    out, _ = release
    for query in (["AIMC"], ["altra", "industrial"], ["0001374535-22-000001"]):
        code, text, _ = run(capsys, "show", *query, "--data-dir", str(out))
        assert code == 0
        assert "Goldman Sachs" in text


def test_ambiguous_query_lists_the_deals_and_exits_2(capsys):
    code, out, _ = run(capsys, "show", "tiffany")
    assert code == 2
    assert "2 deals match 'tiffany'" in out
    assert "2020-01-06" in out
    assert "2020-11-27" in out
    code, out, err = run(capsys, "show", "tiffany", "--json")
    assert (code, out) == (2, "")  # nothing but JSON on stdout
    assert "2 deals match" in err
    code, out, _ = run(capsys, "show", "tiffany", "--latest")
    assert code == 0
    assert "2020-11-27" in out


@pytest.mark.parametrize(
    ("argv", "code", "message"),
    [
        (["show", "zzzz"], 1, "no deal matches 'zzzz'"),
        (["show", "whole", "fods"], 1, "close names: Whole Foods Market Inc"),
        (["show"], 2, "which deal?"),
        (["shwo"], 2, "did you mean 'show'?"),
        (["benchmark", "discont_rate"], 2, "did you mean 'discount_rate'?"),
        (["benchmark", "discount_rate", "--sector", "sofware"], 2, "did you mean 'software'?"),
        (["benchmark", "discount_rate", "--value", "abc"], 2, "'abc' is not a number"),
        (["benchmark", "discount_rate", "--value", "nan"], 2, "'nan' is not a number"),
        (["benchmark", "discount_rate", "--value", "inf"], 2, "'inf' is not a number"),
        (["search", "tiffany", "--limit", "-1"], 2, "'-1' is not a positive whole number; 0 lists all"),
        (["show", "twitter", "--snippet-width", "0"], 2, "'0' is not a positive whole number"),
        (["show", "twitter", "--json=out.txt"], 2, "use a name ending in .json"),
        (["show", "tiffany", "--year", "2015"], 1, "filed in 2015; it matches in 2020"),
        (["search", "tiffany", "--year", "2015"], 1, "filed in 2015; it matches in 2020"),
        (["benchmark", "discount_rate", "--years", "20x"], 2, "write 2024 or 2022-2025"),
        (["export", "--out", "facts.xlsx"], 2, "use a name ending in .csv, .parquet or .json"),
        (["export", "--years", "1999", "--out", "facts.csv"], 1, "nothing was written"),
        (["football", "twitter", "--out", "chart.gif"], 2, "use a name ending in .svg, .png or .pdf"),
        (["cite", "nonsense"], 1, "an id looks like"),
        (["cite", f"{TWITTER}:discount_rate:1"], 1, f"did you mean '{TWITTER}:discount_rate:"),
        (["show", "x", "--data-dir", "nowhere"], 2, "no facts dataset found in nowhere"),
        (["verify", "--raw-dir", "nowhere"], 2, "fairness-ledger fetch"),
        (["extract", "--catalog", "nowhere.csv"], 2, "fairness-ledger fetch"),
        (["evaluate", "dev", "--root", "nowhere"], 2, "clone of the repository"),
    ],
)  # fmt: skip
def test_errors_are_one_line_and_say_what_to_do(capsys, argv, code, message):
    got, out, err = run(capsys, *argv)
    assert got == code
    assert out == ""
    assert message in err
    assert err.startswith("error: ")
    assert err.count("\n") == 1
    assert "Errno" not in err


def test_json_output_is_complete_and_alone_on_stdout(capsys):
    code, out, err = run(capsys, "show", "--json", "twitter")
    assert (code, err) == (0, "")
    deal = json.loads(out)
    assert deal["advisors"] == ["Goldman Sachs", "J.P. Morgan"]
    assert deal["offer"]["value"] == 54.2
    assert len(deal["facts"]) == int((load()["deal_id"] == TWITTER).sum())
    assert all(f["source_url"].startswith("https://www.sec.gov/") for f in deal["facts"])
    for argv in (
        ["search", "--json", "twitter"],
        ["football", "twitter", "--json"],
        ["benchmark", "--json", "discount_rate", "--value", "9.5%"],
        ["cite", deal["facts"][0]["fact_id"], "--json"],
    ):
        code, out, err = run(capsys, *argv)
        assert (code, err) == (0, "")
        assert json.loads(out)


def test_json_can_go_to_a_file(tmp_path, capsys):
    target = tmp_path / "twitter.json"
    assert run(capsys, "football", "twitter", "--json", str(target))[0] == 0
    assert json.loads(target.read_text(encoding="utf-8"))["offer"]["value"] == 54.2


def test_cite_quotes_sentence_filing_and_link(capsys):
    fact = load().query("deal_id == @TWITTER and field == 'value_per_share'").iloc[0]
    code, out, _ = run(capsys, "cite", fact["fact_id"])
    assert code == 0
    flat = " ".join(out.split())
    assert fact["snippet"] in flat
    assert "Form DEFM14A), filed 2022-07-26, SEC accession no. 0001193125-22-202163" in flat
    assert "#:~:text=" in flat


def test_export_applies_the_filters(tmp_path, capsys):
    target = tmp_path / "rates.csv"
    code, out, _ = run(
        capsys, "export", "--field", "discount_rate", "--years", "2024", "--sector", "software",
        "--advisor", "qatalyst", "--out", str(target),
    )  # fmt: skip
    assert code == 0
    with target.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows
    assert f"{len(rows)} facts" in out
    assert {r["field"] for r in rows} == {"discount_rate"}
    assert {r["advisor"] for r in rows} == {"Qatalyst"}
    assert {r["sic"][:3] for r in rows} == {"737"}
    assert all("sec.gov" in r["source_url"] for r in rows)
    code, out, _ = run(capsys, "export", "--field", "offer_price", "--years", "2024", "--out", "-")
    assert out.startswith("fact_id,")


@pytest.mark.parametrize("suffix", ["svg", "png"])
def test_football_figure_is_written(tmp_path, capsys, suffix):
    target = tmp_path / f"twitter.{suffix}"
    assert run(capsys, "football", "twitter", "--out", str(target))[0] == 0
    head = target.read_bytes()[:400]
    assert head.startswith(b"\x89PNG") if suffix == "png" else b"<svg" in target.read_bytes()[:2000]


def test_missing_matplotlib_is_explained(tmp_path, capsys, monkeypatch):
    monkeypatch.delitem(sys.modules, "fairness_ledger.figures", raising=False)
    monkeypatch.setitem(sys.modules, "matplotlib", None)  # makes the import fail
    code, _, err = run(capsys, "football", "twitter", "--out", str(tmp_path / "x.svg"))
    assert code == 2
    assert "pip install matplotlib" in err


def test_every_analysis_code_of_the_data_has_a_label():
    codes = set(load()["analysis"]) - {""}
    assert codes <= set(ANALYSIS_LABELS)


def test_cli_extract_verify_end_to_end(release, tmp_path, capsys):
    out, raw = release
    assert run(capsys, "verify", "--data-dir", str(out), "--raw-dir", str(raw))[0] == 0
    target = tmp_path / "again"
    code, _, _ = run(
        capsys, "extract", "--catalog", str(out / "filings.csv"), "--raw-dir", str(raw),
        "--out", str(target), "--workers", "1",
    )  # fmt: skip
    assert code == 0
    assert (target / "facts.parquet").exists()
    assert (target / "facts.csv").exists()
    assert (target / "extraction_summary.json").exists()


def test_missing_sec_user_agent_is_a_clean_error(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    code, _, err = run(
        capsys, "fetch", "--years", "2020", "--raw-dir", str(tmp_path),
        "--catalog", str(tmp_path / "c.csv"),
    )  # fmt: skip
    assert code == 2
    assert "SEC_USER_AGENT" in err


@pytest.mark.parametrize(
    "command",
    [
        [],
        ["football", "twitter"],
        ["show", "twitter"],
        ["search", "tiffany"],
        ["benchmark", "discount_rate", "--value", "9.5", "--sector", "software"],
    ],
)
def test_output_redirected_with_a_western_code_page(command):
    """A redirected stream on Windows is cp1252, which has no bars and box characters."""
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0", "COLUMNS": "80"}
    argv = [sys.executable, "-m", "fairness_ledger.cli", *command]
    done = subprocess.run(argv, env=env, capture_output=True, check=False)
    assert done.returncode in (0, 2), done.stderr
    assert b"Traceback" not in done.stderr
    text = done.stdout.decode("cp1252")
    assert "?" not in text.replace("company?", "")
    if command[:1] == ["football"]:
        assert "#####|####" in text


def test_data_on_a_western_code_page_stay_exact():
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    run = [sys.executable, "-m", "fairness_ledger.cli"]
    done = subprocess.run([*run, "show", "twitter", "--json"], env=env, capture_output=True)
    facts = load()
    expected = facts[facts["deal_id"] == "0001193125-22-202163"]["snippet"]
    assert [f["snippet"] for f in json.loads(done.stdout)["facts"]] == expected.tolist()
    query = ["export", "--field", "offer_price", "--years", "2022", "--out", "-"]
    done = subprocess.run([*run, *query], env=env, capture_output=True)
    assert b"\r\r\n" not in done.stdout
    rows = pd.read_csv(io.BytesIO(done.stdout), dtype=str)
    chosen = facts[(facts["field"] == "offer_price") & (facts["year"] == 2022)]
    assert rows["snippet"].tolist() == chosen["snippet"].tolist()


def test_positions_are_integers_in_json(capsys):
    _, out, _ = run(capsys, "show", "twitter", "--json")
    filing = json.loads(out)["filings"][0]
    assert isinstance(filing["symbol_start"], int) and isinstance(filing["symbol_end"], int)


@pytest.mark.parametrize("layout", ["sentence", "table"])
def test_cite_names_a_table_row_only_for_a_value_from_a_table(capsys, layout):
    facts = load(links=True)
    plain = ~facts["source_url"].str.contains("#", regex=False)
    fact = facts[plain & (facts["layout"] == layout)].iloc[0]
    _, out, _ = run(capsys, "cite", fact["fact_id"])
    assert ("Table row in the filing" in out) == (layout == "table")
    assert ("Sentence in the filing" in out) == (layout == "sentence")
    assert "the link leads to its top" in out


@pytest.mark.skipif(sys.platform == "win32", reason="pipes close differently on Windows")
@pytest.mark.parametrize(
    "command",
    [
        ["export", "--out", "-"],
        ["show", "twitter"],
        ["show", "twitter", "--json"],
        ["search", "energy", "--limit", "0"],
        ["football", "twitter"],
        ["benchmark", "discount_rate"],
        ["export", "--help"],
        [],
    ],
)
def test_a_closed_pipe_ends_the_command_quietly(command):
    reader, writer = os.pipe()
    os.close(reader)
    argv = [sys.executable, "-m", "fairness_ledger.cli", *command]
    done = subprocess.run(argv, stdout=writer, stderr=subprocess.PIPE, check=False)
    os.close(writer)
    assert (done.returncode, done.stderr) == (141, b"")


def test_an_interrupt_gives_exit_code_130_and_no_traceback(capsys, monkeypatch):
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr("fairness_ledger.dataset.load", interrupted)
    assert run(capsys, "show", "twitter") == (130, "", "")


def test_extract_does_not_shrink_a_dataset_without_force(release, tmp_path, capsys):
    out, raw = release
    target = tmp_path / "data"
    argv = ["extract", "--raw-dir", str(raw), "--out", str(target), "--workers", "1", "--catalog"]
    assert run(capsys, *argv, str(out / "filings.csv"))[0] == 0
    before = (target / "facts.parquet").read_bytes()
    one = tmp_path / "one.csv"
    lines = (out / "filings.csv").read_text(encoding="utf-8").splitlines(keepends=True)
    one.write_text("".join(lines[:2]), encoding="utf-8")
    code, _, err = run(capsys, *argv, str(one))
    assert code == 2 and "nothing was written" in err and "--force" in err
    assert (target / "facts.parquet").read_bytes() == before
    assert run(capsys, *argv, str(one), "--force")[0] == 0
    assert (target / "facts.parquet").read_bytes() != before


def test_fetch_does_not_replace_a_catalog_that_covers_more(release, tmp_path, capsys, monkeypatch):
    out, _ = release
    catalog = tmp_path / "filings.csv"
    known = (out / "filings.csv").read_bytes()
    catalog.write_bytes(known)
    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.org")
    found = read_catalog(out / "filings.csv")
    answers = []
    monkeypatch.setattr("fairness_ledger.catalog.build_catalog", lambda *a, **k: answers.pop())
    argv = ["fetch", "--raw-dir", str(tmp_path / "raw"), "--catalog", str(catalog), "--years"]

    code, _, err = run(capsys, *argv, "2023-2024")  # refused before anything is downloaded
    assert code == 2 and "also covers 2022, which --years 2023-2024 would drop" in err
    code, _, err = run(capsys, *argv, "2022", "--no-download")  # would lose the symbols
    assert code == 2 and "trading symbols" in err and "--force" in err
    answers.append(found[:1])
    code, _, err = run(capsys, *argv, "2022")  # same years, but a filing is missing
    assert code == 2 and "1 filings of" in err and "nothing was written" in err
    assert catalog.read_bytes() == known
    answers.append(found)
    assert run(capsys, *argv, "2022")[0] == 0
    answers.append(found[:1])
    assert run(capsys, *argv, "2023", "--force")[0] == 0
    assert len(read_catalog(catalog)) == 1
