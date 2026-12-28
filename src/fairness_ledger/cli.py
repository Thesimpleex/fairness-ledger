"""Command line interface."""

from __future__ import annotations

import argparse
import codecs
import difflib
import json
import math
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeRemainingColumn
from rich.table import Table
from rich.text import Text

from . import __version__

DEFAULT_RAW = "data/raw"
DEFAULT_RELEASE = "data/release"
DEFAULT_CATALOG = f"{DEFAULT_RELEASE}/filings.csv"
DEFAULT_CORRECTIONS = "data/corrections.csv"
#: filing years of the published data
CORPUS_YEARS = frozenset(range(2012, 2026))
REPOSITORY = "https://github.com/Thesimpleex/fairness-ledger"
STDOUT = "-"

START = f"""\
fairness-ledger {__version__}

What investment banks disclosed when they valued companies for a merger vote:
discount rates, growth rates, multiples, values per share and fees from U.S.
merger proxies, each with its sentence and a link to the filing.

Try
  fairness-ledger football twitter
      every bank's value per share on one scale, with the cash offer
  fairness-ledger benchmark discount_rate --value 9.5 --sector software
      is 9.5% a usual discount rate for a software company?
  fairness-ledger show whole foods
      one deal: assumptions of every advisor side by side, with sources

All commands: fairness-ledger --help
"""


class CommandError(Exception):
    """A problem the user can fix; printed as one line, exit code 2."""


class NotFound(CommandError):
    """A lookup without a match; exit code 1, as for ``grep``."""


# -- data ------------------------------------------------------------------


def _load(args: argparse.Namespace) -> tuple[Any, Any]:
    from .dataset import load

    return load(args.data_dir), load(args.data_dir, kind="filings")


def _years(text: str | None) -> range | None:
    from .query import parse_years

    return parse_years(text) if text else None


def _number(text: str) -> float:
    try:
        number = float(text.strip().lstrip("$").rstrip("%xX").replace(",", ""))
    except ValueError:
        number = math.nan
    if not math.isfinite(number):
        raise argparse.ArgumentTypeError(f"{text!r} is not a number; write 9.5")
    return number


def _whole(least: int, zero: str = "") -> Callable[[str], int]:
    """Parser of a whole number that is at least ``least``."""

    def parse(text: str) -> int:
        if text.strip().isdecimal() and int(text) >= least:
            return int(text)
        raise argparse.ArgumentTypeError(f"{text!r} is not a positive whole number{zero}")

    return parse


_positive = _whole(1)


def _json_target(text: str) -> str:
    if text != STDOUT and not text.lower().endswith(".json"):
        raise argparse.ArgumentTypeError(f"cannot write {text!r}; use a name ending in .json")
    return text


_STAND_INS = str.maketrans(
    {"█": "#", "▌": "#", "▐": "#", "│": "|", "─": "-", "┴": "+", "◀": "<", "–": "-", "—": "-",
     "…": "...", "·": "-", "“": '"', "”": '"', "‘": "'", "’": "'"}
)  # fmt: skip


def _stand_in(error: UnicodeError) -> tuple[str, int]:
    """Replace the characters a stream cannot encode by similar ASCII characters."""
    if not isinstance(error, UnicodeEncodeError):
        raise error
    text = error.object[error.start : error.end].translate(_STAND_INS)
    return text.encode("ascii", "replace").decode("ascii"), error.end


def _is_utf(stream: Any) -> bool:
    return (getattr(stream, "encoding", None) or "utf-8").lower().startswith("utf")


def _tolerant_streams() -> None:
    """Print stand-ins instead of failing where a stream has no bars and box characters.

    Output that is redirected on Windows uses the code page of the system.
    """
    codecs.register_error("fairness_ledger", _stand_in)
    for stream in (sys.stdout, sys.stderr):
        if not _is_utf(stream) and hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="fairness_ledger")


def _emit_json(payload: Any, target: str, console: Console) -> None:
    ascii_only = target == STDOUT and not _is_utf(sys.stdout)
    text = json.dumps(payload, indent=2, ensure_ascii=ascii_only, allow_nan=False) + "\n"
    if target == STDOUT:
        sys.stdout.write(text)
        return
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    console.print(f"written to {path}", soft_wrap=True)


def _query(args: argparse.Namespace) -> str:
    """The words of the query; quotation marks around a name are optional."""
    text = " ".join(args.query).strip()
    if not text:
        raise CommandError(f"which deal? for example: fairness-ledger {args.command} twitter")
    return text


def _one_deal(args: argparse.Namespace, facts: Any, filings: Any, console: Console) -> str | None:
    """The deal a query stands for, or ``None`` after listing several."""
    from .lookup import find_deals
    from .show import render_matches

    query = _query(args)
    matches = find_deals(query, facts, filings, years=_years(args.year))
    if not matches:
        raise NotFound(_no_match(args, query, facts, filings))
    if len(matches) == 1 or args.latest:
        return matches[0].deal_id
    out = Console(stderr=True, highlight=False) if args.json == STDOUT else console
    out.print(
        f"{len(matches)} deals match {query!r}. Narrow it down with the accession number, "
        "a longer name, --year or --latest:"
    )
    render_matches(out, matches)
    return None


def _no_match(args: argparse.Namespace, query: str, facts: Any, filings: Any) -> str:
    from .lookup import find_deals, suggest

    if args.year:
        elsewhere = {m.filing_date[:4] for m in find_deals(query, facts, filings)}
        if elsewhere:
            found = ", ".join(sorted(elsewhere))
            return f"no deal matches {query!r} filed in {args.year}; it matches in {found}"
    close = suggest(query, filings)
    if close:
        return f"no deal matches {query!r}; close names: {', '.join(close)}"
    return (
        f"no deal matches {query!r} "
        "(the data cover merger proxies, form DEFM14A, filed 2012 to 2025)"
    )


# -- commands that work on the released data -------------------------------


def _cmd_search(args: argparse.Namespace, console: Console) -> int:
    from .lookup import find_deals
    from .show import render_matches

    query = _query(args)
    facts, filings = _load(args)
    matches = find_deals(query, facts, filings, years=_years(args.year), widen=True)
    if args.json:
        _emit_json([m.to_dict() for m in matches], args.json, console)
        return 0 if matches else 1
    if not matches:
        raise NotFound(_no_match(args, query, facts, filings))
    render_matches(console, matches, args.limit)
    return 0


def _cmd_show(args: argparse.Namespace, console: Console) -> int:
    from .show import deal_to_dict, render_deal

    facts, filings = _load(args)
    deal_id = _one_deal(args, facts, filings, console)
    if deal_id is None:
        return 2
    if args.json:
        _emit_json(deal_to_dict(facts, filings, deal_id), args.json, console)
    else:
        render_deal(console, facts, filings, deal_id, width=args.snippet_width)
    return 0


def _cmd_football(args: argparse.Namespace, console: Console) -> int:
    from .football import football_field, render_football

    if args.out and Path(args.out).suffix.lower() not in (".svg", ".png", ".pdf"):
        raise CommandError(f"cannot write {args.out!r}; use a name ending in .svg, .png or .pdf")
    facts, filings = _load(args)
    deal_id = _one_deal(args, facts, filings, console)
    if deal_id is None:
        return 2
    field = football_field(facts, filings, deal_id, subject=args.subject, everything=args.all)
    if args.json:
        _emit_json(field, args.json, console)
    if args.out:
        if not any(r["in_scale"] for r in field["rows"]):
            raise NotFound(f"no per-share ranges to draw for {field['company']}")
        _plotting("figures").save_football(field, args.out, args.theme)
        if args.json != STDOUT:
            console.print(f"figure written to {args.out}", soft_wrap=True)
    if not args.json and not args.out:
        render_football(console, field)
    return 0


def _plotting(module: str) -> Any:
    """Import a module that needs matplotlib, or say how to get it."""
    import importlib

    try:
        return importlib.import_module(f"fairness_ledger.{module}")
    except ModuleNotFoundError as exc:
        if (exc.name or "").split(".")[0] != "matplotlib":
            raise
        raise CommandError(
            "figures need matplotlib (the extra 'plot'), which is not installed; "
            "run: python -m pip install matplotlib"
        ) from None


def _cmd_benchmark(args: argparse.Namespace, console: Console) -> int:
    from .benchmark import benchmark, render_benchmark

    facts, _ = _load(args)
    result = benchmark(
        facts,
        args.field,
        args.value,
        years=_years(args.years),
        sic=args.sic,
        sector=args.sector,
        advisor=args.advisor,
        analysis=args.analysis,
        subject=args.subject,
        metric=args.metric,
    )
    if args.json:
        _emit_json(result, args.json, console)
    else:
        render_benchmark(console, result)
    return 0 if result["n_deals"] else 1


def _cmd_export(args: argparse.Namespace, console: Console) -> int:
    from .links import add_links
    from .query import check_export_name, filter_facts, write_table

    if args.out != STDOUT:
        check_export_name(args.out)
    facts, filings = _load(args)
    rows = filter_facts(
        facts,
        fields=args.field,
        years=_years(args.years),
        sic=args.sic,
        sector=args.sector,
        advisor=args.advisor,
        analysis=args.analysis,
        subject=args.subject,
        metric=args.metric,
    )
    if rows.empty:
        raise NotFound("no fact passes these filters; nothing was written")
    rows = add_links(rows, filings)
    if args.out == STDOUT:
        if hasattr(sys.stdout, "reconfigure"):  # data are UTF-8 everywhere
            sys.stdout.reconfigure(encoding="utf-8")
        rows.to_csv(sys.stdout, index=False, lineterminator="\n")
        return 0
    path = write_table(rows, args.out)
    console.print(
        f"{len(rows):,} facts from {rows['deal_id'].nunique():,} deals written to {path}",
        soft_wrap=True,
    )
    return 0


def _cmd_cite(args: argparse.Namespace, console: Console) -> int:
    from .show import cite_fact, render_citation

    facts, filings = _load(args)
    try:
        fact = cite_fact(facts, filings, args.fact_id)
    except KeyError:
        raise NotFound(_no_fact(args.fact_id, list(facts["fact_id"]))) from None
    if args.json:
        _emit_json(fact, args.json, console)
    else:
        render_citation(console, fact)
    return 0


def _no_fact(fact_id: str, known: list[str]) -> str:
    accession = fact_id.split(":")[0]
    same = [k for k in known if k.startswith(f"{accession}:")]
    close = difflib.get_close_matches(fact_id, same, n=1, cutoff=0.0)
    if close:
        return f"no fact {fact_id!r}; did you mean {close[0]!r}?"
    return (
        f"no fact {fact_id!r}; an id looks like 0001193125-22-202163:discount_rate:12345 "
        "and stands under each source in `fairness-ledger show <deal>`"
    )


def _cmd_report(args: argparse.Namespace, console: Console) -> int:
    from .dataset import default_data_dir

    report = _plotting("report")
    facts, filings = _load(args)
    own = Path(args.data_dir or "") / "dgs10.csv"
    yields = own if args.data_dir and own.exists() else default_data_dir() / "dgs10.csv"
    path = report.write_report(facts, filings, args.out, dgs10_path=yields)
    console.print(f"report written to {path}", soft_wrap=True)
    return 0


# -- commands that rebuild or check the data -------------------------------


def _progress(console: Console) -> Progress:
    return Progress(
        TextColumn("[bold]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeRemainingColumn(),
        console=console,
        transient=True,
    )


def _need(path: Path, what: str, remedy: str) -> None:
    if not path.exists():
        raise CommandError(f"{what} not found at {path}; {remedy}")


_KEEP_OR_FORCE = "nothing was written. {option} writes elsewhere, --force replaces it"


def _filings_by_year(catalog: Path) -> dict[int, set[str]]:
    from .catalog import read_catalog

    out: dict[int, set[str]] = {}
    for deal in read_catalog(catalog):
        for filing in deal.filings:
            out.setdefault(filing.year, set()).add(filing.accession)
    return out


def _spans(years: Sequence[int]) -> str:
    """``2012 to 2020, 2022``."""
    runs: list[list[int]] = []
    for year in years:
        if runs and year == runs[-1][-1] + 1:
            runs[-1].append(year)
        else:
            runs.append([year])
    return ", ".join(f"{r[0]} to {r[-1]}" if len(r) > 1 else str(r[0]) for r in runs)


def _released_facts(directory: Path) -> int:
    """Number of facts in ``directory``, 0 if there are none."""
    from .dataset import load

    try:
        return len(load(directory))
    except FileNotFoundError:
        return 0


def _cmd_fetch(args: argparse.Namespace, console: Console) -> int:
    from rich.progress import TaskID

    from .catalog import build_catalog, write_catalog
    from .edgar import DEFAULT_QUERIES, SecClient

    years = _years(args.years) or sorted(CORPUS_YEARS)
    target = Path(args.catalog)
    known = {} if args.force or not target.exists() else _filings_by_year(target)
    others = sorted(set(known) - set(years))
    if others:
        raise CommandError(
            f"{target} also covers {_spans(others)}, which --years {args.years} would drop; "
            f"{_KEEP_OR_FORCE.format(option='--catalog FILE')}"
        )
    if known and args.no_download:
        raise CommandError(
            f"--no-download finds no trading symbols and joint proxies, which {target} may hold; "
            f"{_KEEP_OR_FORCE.format(option='--catalog FILE')}"
        )
    client = SecClient(args.raw_dir)
    with _progress(console) as bar:
        tasks: dict[str, TaskID] = {}

        def progress(stage: str, done: int, total: int) -> None:
            key = stage.split(" ")[0]
            if key not in tasks:
                tasks[key] = bar.add_task(stage, total=total)
            bar.update(tasks[key], completed=done, total=total, description=stage)

        deals = build_catalog(
            client,
            years,
            queries=args.query or DEFAULT_QUERIES,
            download=not args.no_download,
            workers=args.workers,
            progress=progress,
        )
    n_filings = sum(len(d.filings) for d in deals)
    lost = set().union(*known.values()) - {a for d in deals for a in d.accessions}
    if lost:
        raise CommandError(
            f"{len(lost):,} filings of {target} are not among the {n_filings:,} found now, for "
            f"example {min(lost)}; {_KEEP_OR_FORCE.format(option='--catalog FILE')}"
        )
    write_catalog(deals, target)
    console.print(f"{n_filings} filings in {len(deals)} deals, catalog written to {args.catalog}")
    return 0


def _cmd_extract(args: argparse.Namespace, console: Console) -> int:
    from .catalog import read_catalog
    from .corrections import read_corrections, write_removed
    from .dataset import build_dataset, correct, write_dataset

    _need(Path(args.catalog), "filing catalog", "run `fairness-ledger fetch` first")
    if not args.no_corrections:
        _need(
            Path(args.corrections),
            "list of corrections",
            "--no-corrections writes the facts as extracted",
        )
        corrections = read_corrections(args.corrections)
    _need(Path(args.raw_dir) / "filings", "cached filings", "run `fairness-ledger fetch` first")
    deals = read_catalog(args.catalog)
    with _progress(console) as bar:
        task = bar.add_task("extracting", total=sum(len(d.filings) for d in deals))

        def progress(done: int, total: int) -> None:
            bar.update(task, completed=done, total=total)

        frame, rejections = build_dataset(
            deals, args.raw_dir, workers=args.workers, progress=progress
        )
    counts = {}
    if not args.no_corrections:
        part = None  # in a build of all years every entry of the list has to fit
        if not {f.year for d in deals for f in d.filings} >= CORPUS_YEARS:
            part = {a for d in deals for a in d.accessions}
            others = corrections[~corrections["fact_id"].str.split(":").str[0].isin(part)]
            if len(others):
                console.print(f"{len(others)} corrections of filings outside the catalog skipped")
        frame, removed = correct(frame, corrections, part)
        counts = {"n_corrected": int((frame["corrected"] != "").sum()), "n_removed": len(removed)}
    before = 0 if args.force else _released_facts(Path(args.out))
    if len(frame) < before:
        raise CommandError(
            f"{args.out} holds {before:,} facts, this extraction has {len(frame):,}; "
            f"{_KEEP_OR_FORCE.format(option='--out DIR')}"
        )
    paths = write_dataset(frame, args.out)
    if not args.no_corrections:
        write_removed(removed, args.out)
    summary = {
        "n_filings": sum(len(d.filings) for d in deals),
        "n_deals": len(deals),
        "n_facts": len(frame),
        "facts_by_field": {k: int(v) for k, v in frame.groupby("field").size().items()},
        "rejections_by_reason": rejections,
        **counts,
    }
    (Path(args.out) / "extraction_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    console.print(f"{len(frame)} facts from {summary['n_filings']} filings -> {paths[0].parent}")
    return 0


def _cmd_verify(args: argparse.Namespace, console: Console) -> int:
    from .verify import verify_dataset

    _need(
        Path(args.raw_dir) / "filings",
        "cached filings",
        "verify compares the data with the filings that `fairness-ledger fetch` downloads "
        "(to check one value by eye: fairness-ledger cite <fact_id>)",
    )
    facts, _ = _load(args)
    report = verify_dataset(facts, args.raw_dir, limit=args.limit)
    grid = Table.grid(padding=(0, 3))
    grid.add_column()
    grid.add_column(justify="right")
    for label, count in (
        ("facts checked", report.checked),
        ("provenance verified", report.verified),
        ("filings missing from cache", report.missing_filings),
        ("text hash mismatch", report.hash_mismatch),
        ("span or value mismatch", report.span_mismatch),
    ):
        grid.add_row(label, f"{count:,}")
    console.print(grid)
    return 0 if report.ok else 1


def _cmd_evaluate(args: argparse.Namespace, console: Console) -> int:
    from .evaluation import run_split

    root = Path(args.root)
    _need(
        root / "gold" / "manifest.json",
        "labelled filings",
        f"evaluate works in a clone of the repository (git clone {REPOSITORY}) "
        "after `fairness-ledger fetch`; --root names the clone",
    )
    _need(root / DEFAULT_RAW / "filings", "cached filings", "run `fairness-ledger fetch` first")
    res = run_split(root, args.split).result
    console.print(
        Text(
            f"{args.split}: {res['n_filings']} filings, {res['n_gold']} labelled facts, "
            f"{res['n_predicted']} extracted",
            "dim",
        )
    )
    grid = Table.grid(padding=(0, 3))
    columns = ("field", "correct", "restated", "wrong", "missed", "precision", "recall")
    for col in columns:
        grid.add_column(justify="left" if col == "field" else "right")
    grid.add_row(*[Text(c, "bold") for c in columns])
    for name, s in sorted(res["by_field"].items()):
        shares = ["n/a" if s[k] != s[k] else f"{100 * s[k]:.1f}%" for k in ("precision", "recall")]
        counts = [str(s.get(k, 0)) for k in ("tp", "restated", "fp", "fn")]
        grid.add_row(name, *counts, *shares)
    console.print(grid)
    return 0


# -- parser ----------------------------------------------------------------


class _Parser(argparse.ArgumentParser):
    """Errors in one line on stderr, without the usage block."""

    def error(self, message: str) -> Any:
        self.exit(2, f"error: {message} (see {self.prog} --help)\n")

    def _check_value(self, action: argparse.Action, value: Any) -> None:
        if action.dest == "command" and value not in (action.choices or ()):
            known = list(action.choices or ())
            close = difflib.get_close_matches(str(value), known, n=1, cutoff=0.5)
            hint = f"did you mean {close[0]!r}?" if close else f"commands: {', '.join(known)}"
            raise argparse.ArgumentError(None, f"unknown command {value!r}; {hint}")
        super()._check_value(action, value)


Handler = Callable[[argparse.Namespace, Console], int]


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="fairness-ledger",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        usage="fairness-ledger <command> [options]",
        description=(
            "Valuation assumptions and results that investment banks disclosed in U.S. merger\n"
            "proxies (SEC form DEFM14A), each with its sentence and a link to the filing."
        ),
        epilog=(
            "These work directly after installation: search, show, football, benchmark,\n"
            "export, cite, report. The commands fetch, extract, verify and evaluate rebuild or\n"
            f"check the data; run them in a clone of {REPOSITORY}.\n\n"
            "Exit codes: 0 done, 1 nothing found or check failed, 2 unclear or invalid input.\n"
            "Help on one command, with examples: fairness-ledger <command> --help"
        ),
    )
    parser.add_argument("--version", action="version", version=f"fairness-ledger {__version__}")
    sub = parser.add_subparsers(
        dest="command", metavar="<command>", title="commands", prog="fairness-ledger"
    )

    def command(
        name: str, func: Handler, summary: str, description: str, examples: Sequence[str]
    ) -> argparse.ArgumentParser:
        p = sub.add_parser(
            name,
            help=summary,
            description=description,
            epilog="examples:\n" + "\n".join(f"  fairness-ledger {e}" for e in examples),
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        p.set_defaults(func=func)
        return p

    def data_options(p: argparse.ArgumentParser, as_json: bool = True) -> None:
        if as_json:
            p.add_argument(
                "--json",
                nargs="?",
                const=STDOUT,
                type=_json_target,
                metavar="FILE",
                help="machine-readable output, to stdout or to FILE (a name ending in .json)",
            )
        p.add_argument(
            "--data-dir",
            metavar="DIR",
            help="directory with facts.parquet and filings.csv (default: the installed data)",
        )

    def deal_options(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "query",
            nargs="*",
            metavar="deal",
            help="company name, trading symbol or accession number",
        )
        p.add_argument("--year", metavar="YEARS", help="filing year or range, e.g. 2018")
        p.add_argument("--latest", action="store_true", help="newest deal if several match")

    def filter_options(
        p: argparse.ArgumentParser, analysis: str | None, subject: str | None
    ) -> None:
        p.add_argument("--years", metavar="YEARS", help="filing years: 2024 or 2022-2025")
        industry = p.add_mutually_exclusive_group()
        industry.add_argument("--sector", help="industry by name, e.g. software (list below)")
        industry.add_argument("--sic", metavar="CODE", help="SIC code or its first digits: 737")
        p.add_argument("--advisor", metavar="NAME", help="one bank, e.g. goldman")
        p.add_argument(
            "--analysis",
            default=analysis,
            metavar="CODE",
            help="dcf, ddm, pv_future_price, nav, comps, precedents, ..."
            + (f" (default: {analysis})" if analysis else ""),
        )
        p.add_argument(
            "--subject",
            default=subject,
            metavar="WHO",
            help="target, acquirer, pro_forma or unspecified"
            + (f" (default: {subject})" if subject else ""),
        )
        p.add_argument("--metric", help="metric of a multiple: EBITDA, P/E, revenue, ...")

    from .query import FIELDS, SECTORS, sector_label

    sector_list = "sectors:\n" + "\n".join(f"  {sector_label(s)}" for s in SECTORS)

    p = command(
        "search",
        _cmd_search,
        "list deals by company name, symbol or accession number",
        "List every deal that matches: date, company, symbol, accession number, advisors and\n"
        "number of extracted facts. Case, punctuation and legal suffixes do not matter.",
        ["search whole foods", "search energy --year 2024"],
    )
    p.add_argument("query", metavar="text", nargs="*", help="name, symbol or accession number")
    p.add_argument("--year", metavar="YEARS", help="filing year or range, e.g. 2022-2024")
    p.add_argument(
        "--limit",
        type=_whole(0, "; 0 lists all"),
        default=25,
        metavar="N",
        help="deals to list, 0 for all (default: 25)",
    )
    data_options(p)

    p = command(
        "show",
        _cmd_show,
        "one deal: every advisor's analyses side by side, with sources",
        "Show the assumptions and results of every advisor of a deal, its fees and its filings.\n"
        "Under each table stands one sentence per advisor, the source of the first discount rate\n"
        "or value (a link in terminals that support it). --json gives every value with its source.",
        ["show twitter", "show whole foods", "show 0001193125-22-202163 --json"],
    )
    deal_options(p)
    p.add_argument(
        "--snippet-width", type=_positive, metavar="N", help="length of the quoted sentences"
    )
    data_options(p)

    p = command(
        "football",
        _cmd_football,
        "football field: per-share ranges of a deal on one scale, with the offer",
        "Draw every advisor's range of values per share by analysis on one dollar scale, with\n"
        "the cash offer as a line. Ranges that are left out are listed below the chart; --all\n"
        "includes them.",
        [
            "football twitter",
            "football twitter --out twitter.svg",
            "football twitter --all",
            "football twitter --json",
        ],
    )
    deal_options(p)
    p.add_argument(
        "--subject",
        default="target",
        choices=["target", "acquirer", "pro_forma", "unspecified"],
        help="whose shares (default: target)",
    )
    p.add_argument(
        "--all",
        action="store_true",
        help="include values of the type 'other analysis' (often no valuation) and ranges of\n"
        "earlier proxies",
    )
    p.add_argument("--out", metavar="FILE", help="write a figure: .svg, .png or .pdf (matplotlib)")
    p.add_argument("--theme", choices=["light", "dark"], default="light", help="figure colours")
    data_options(p)

    p = command(
        "benchmark",
        _cmd_benchmark,
        "where an assumption lies among comparable deals",
        "Distribution of an assumption over deals: median, quartiles, 10th and 90th percentile,\n"
        "a histogram, and the percentile of --value. Each deal counts once, with the median\n"
        "midpoint of the ranges its named advisors state. Financial companies (SIC 60 to 67) are\n"
        "left out unless --sector or --sic asks for them.",
        [
            "benchmark discount_rate --value 9.5 --sector software --years 2022-2025",
            "benchmark terminal_growth --advisor goldman",
            "benchmark exit_multiple --metric EBITDA --sic 737",
        ],
    )
    p.epilog = f"{p.epilog}\n\n{sector_list}"
    p.add_argument(
        "field",
        help="discount_rate, terminal_growth, exit_multiple, implied_growth or implied_multiple",
    )
    p.add_argument("--value", type=_number, metavar="X", help="value to place, e.g. 9.5")
    filter_options(p, "dcf", "target")
    data_options(p)

    p = command(
        "export",
        _cmd_export,
        "write selected facts with links to CSV, Parquet or JSON",
        "Write the facts that pass the filters, one row per fact, with the link to the\n"
        "sentence in the column source_url. The columns are described in docs/data.md.",
        [
            "export --field discount_rate --years 2022-2025 --out rates.csv",
            "export --field fee_total --advisor lazard --out fees.parquet",
        ],
    )
    p.epilog = f"{p.epilog}\n\n{sector_list}"
    p.add_argument(
        "--field",
        action="append",
        metavar="NAME",
        help=f"repeatable: {', '.join(FIELDS)} (default: all)",
    )
    filter_options(p, None, None)
    p.add_argument(
        "--out", required=True, metavar="FILE", help=".csv, .parquet or .json; - for CSV on stdout"
    )
    data_options(p, as_json=False)

    p = command(
        "cite",
        _cmd_cite,
        "one fact: value, sentence, filing, link, citation line",
        "Show where a value comes from. `show` prints the id of a fact under each quoted\n"
        "sentence; `show --json` and the column fact_id of an export give the ids of all facts.",
        ["cite 0001193125-22-202163:discount_rate:410123"],
    )
    p.add_argument("fact_id")
    data_options(p)

    p = command(
        "report",
        _cmd_report,
        "market practice as one HTML page (needs matplotlib)",
        "Write a self-contained HTML page: market practice by year, sector and advisor, how far\n"
        "banks disagree, an example deal, and links to the sources.",
        ["report --out report.html"],
    )
    p.add_argument("--out", default="fairness-ledger-report.html", metavar="FILE")
    data_options(p, as_json=False)

    p = command(
        "fetch",
        _cmd_fetch,
        "clone only: find proxies on SEC EDGAR and download them",
        "Discover DEFM14A filings with EDGAR full-text search and cache them (about 1.2 GB for\n"
        "2012 to 2025). The SEC asks automated clients to identify themselves: set\n"
        "SEC_USER_AGENT to a name and an e-mail address first. Writes to data/ in the working\n"
        "directory; meant for a clone of the repository. A catalog that covers more filings is\n"
        "not replaced without --force.",
        ["fetch --years 2012-2025", "fetch --years 2025 --catalog data/2025.csv"],
    )
    p.add_argument("--years", default="2012-2025", help="filing years (default: 2012-2025)")
    p.add_argument("--query", action="append", help="full-text query (repeatable)")
    p.add_argument("--raw-dir", default=DEFAULT_RAW, metavar="DIR")
    p.add_argument("--catalog", default=DEFAULT_CATALOG, metavar="FILE")
    p.add_argument("--workers", type=_positive, default=4, metavar="N")
    p.add_argument("--no-download", action="store_true", help="only build the catalog")
    p.add_argument("--force", action="store_true", help="replace a catalog that covers more")

    p = command(
        "extract",
        _cmd_extract,
        "clone only: extract facts from the downloaded proxies",
        "Extract the facts from the cached filings, apply the list of corrections and write the\n"
        "dataset. Needs the filings that `fetch` downloads; meant for a clone of the repository.\n"
        "A dataset with more facts is not replaced without --force.",
        ["extract --workers 4"],
    )
    p.add_argument("--catalog", default=DEFAULT_CATALOG, metavar="FILE")
    p.add_argument("--raw-dir", default=DEFAULT_RAW, metavar="DIR")
    p.add_argument("--out", default=DEFAULT_RELEASE, metavar="DIR")
    p.add_argument("--corrections", default=DEFAULT_CORRECTIONS, metavar="FILE")
    p.add_argument("--no-corrections", action="store_true", help="write the facts as extracted")
    p.add_argument("--force", action="store_true", help="replace a dataset with more facts")
    p.add_argument("--workers", type=_positive, default=None, metavar="N")

    p = command(
        "verify",
        _cmd_verify,
        "clone only: check every fact against the downloaded proxies",
        "Rebuild the text of each cached filing and check that every value stands where the\n"
        "dataset says. Needs the filings that `fetch` downloads; meant for a clone.",
        ["verify --limit 500"],
    )
    p.add_argument("--raw-dir", default=DEFAULT_RAW, metavar="DIR")
    p.add_argument("--limit", type=_positive, metavar="N", help="check only the first N facts")
    data_options(p, as_json=False)

    p = command(
        "evaluate",
        _cmd_evaluate,
        "clone only: precision and recall on labelled proxies",
        "Score the extractor against labelled filings. Needs the directory gold/ of the\n"
        "repository and the filings that `fetch` downloads.",
        ["evaluate dev"],
    )
    p.add_argument("split", help="dev, dev2 or holdout2")
    p.add_argument("--root", default=".", metavar="DIR", help="the clone (default: here)")
    return parser


def _separate_json(argv: Sequence[str]) -> list[str]:
    """``show --json twitter``: only ``-`` or a name ending in .json is the target of --json."""
    out: list[str] = []
    for i, word in enumerate(argv):
        following = argv[i + 1] if i + 1 < len(argv) else ""
        takes = following == STDOUT or following.lower().endswith(".json")
        out.append(f"--json={STDOUT}" if word == "--json" and not takes else word)
    return out


class _Console(Console):
    """Leaves a closed pipe to :func:`main` instead of ending the program with exit code 1."""

    def on_broken_pipe(self) -> None:
        raise BrokenPipeError


def main(argv: Sequence[str] | None = None) -> int:
    """Run a command and return its exit code.

    A reader that closes the pipe (``fairness-ledger export --out - | head``) ends the command
    without a message, and so does Ctrl-C. The exit codes are those of the shell: 141 and 130.
    """
    _tolerant_streams()
    try:
        try:
            return _run(sys.argv[1:] if argv is None else argv)
        finally:
            sys.stdout.flush()  # a closed pipe shows here and not at the end of the program
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 141
    except KeyboardInterrupt:
        return 130


def _run(argv: Sequence[str]) -> int:
    args = build_parser().parse_args(_separate_json(argv))
    if args.command is None:
        sys.stdout.write(START)
        return 0
    try:
        # without a terminal there is no old Windows console that needs a narrower layout
        legacy = None if sys.stdout.isatty() else False
        return int(args.func(args, _Console(highlight=False, legacy_windows=legacy)))
    except NotFound as exc:
        return _fail(str(exc), 1)
    except (CommandError, ValueError, RuntimeError) as exc:
        return _fail(str(exc), 2)
    except FileNotFoundError as exc:
        return _fail(f"{exc.filename} not found" if exc.filename else str(exc), 2)
    except BrokenPipeError:
        raise
    except OSError as exc:
        return _fail(f"{exc.filename}: {exc.strerror}" if exc.filename else str(exc), 2)


def _fail(message: str, code: int) -> int:
    Console(stderr=True, highlight=False).print(
        Text("error: ", "red").append(message, "default"), soft_wrap=True
    )
    return code


if __name__ == "__main__":
    sys.exit(main())
