from __future__ import annotations

from urllib.parse import unquote

import pandas as pd
import pytest

from fairness_ledger import load
from fairness_ledger.links import CUT_LENGTH, filing_url, source_url, text_fragment

PREFIX = "#:~:text="


def _parts(fragment: str) -> list[str]:
    assert fragment.startswith(PREFIX)
    return [unquote(part) for part in fragment[len(PREFIX) :].split(",")]


def test_filing_url_follows_the_edgar_archive_layout():
    # address of the Twitter merger proxy as EDGAR shows it
    assert filing_url("0001418091", "0001193125-22-202163", "d283119ddefm14a.htm") == (
        "https://www.sec.gov/Archives/edgar/data/1418091/000119312522202163/d283119ddefm14a.htm"
    )


def test_short_sentence_is_given_in_full_and_reserved_characters_are_encoded():
    fragment = text_fragment("R&D-heavy peers, 7.0% to 9.0%", "7.0%", "9.0%")
    assert fragment == PREFIX + "R%26D%2Dheavy%20peers%2C%207.0%25%20to%209.0%25"


def test_long_sentence_becomes_start_and_end_around_the_value():
    text = (
        "Lazard then discounted the projected cash flows of the company to present value "
        "using discount rates ranging from 7.0% to 9.0% that reflect its estimate of the "
        "weighted average cost of capital."
    )
    start, end = _parts(text_fragment(text, "7.0%", "9.0%"))
    assert start == "using discount rates ranging from 7.0% to 9.0% that reflect"
    assert end == "weighted average cost of capital."


def test_words_cut_by_the_snippet_limit_are_not_used():
    text = "ounted " + "alpha beta gamma delta " * 13 + "7.0% to 9.0% of the comp"
    assert len(text) >= CUT_LENGTH
    joined = " ".join(_parts(text_fragment(text, "7.0%", "9.0%")))
    assert "ounted" not in joined
    assert not joined.endswith("comp")


def test_table_rows_and_fragments_too_short_to_be_specific_get_no_fragment():
    assert text_fragment("Discount rate | 7.0% | 9.0%", "7.0%", "9.0%") == ""
    assert text_fragment("7.0% 9.0%", "7.0%", "9.0%") == ""


def test_every_released_fragment_quotes_its_snippet_in_order():
    facts = load()
    for snippet, low, high in facts[["snippet", "raw_low", "raw_high"]].itertuples(index=False):
        fragment = text_fragment(snippet, low, high)
        if not fragment:
            assert "|" in snippet or len(snippet.split()) < 5
            continue
        assert " " not in fragment
        assert "-" not in fragment
        parts = _parts(fragment)
        assert 1 <= len(parts) <= 2
        padded = f" {snippet} "
        first = padded.index(f" {parts[0]} ")  # whole words only
        if len(parts) == 2:
            assert padded.index(f" {parts[1]} ", first + len(parts[0])) > first


def test_load_adds_links_and_agrees_with_source_url():
    facts = load(links=True)
    assert facts["source_url"].str.startswith("https://www.sec.gov/Archives/edgar/data/").all()
    names = load(kind="filings").set_index("accession")["filename"]
    for _, fact in facts.sample(50, random_state=0).iterrows():
        assert source_url(fact, names[fact["accession"]]) == fact["source_url"]
    with pytest.raises(ValueError, match="facts"):
        load(kind="filings", links=True)


def test_default_data_directory_order(tmp_path, monkeypatch):
    from fairness_ledger import dataset

    monkeypatch.delenv("FAIRNESS_LEDGER_DATA", raising=False)
    (tmp_path / "data" / "release").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    # an unrelated data/release directory without facts does not hide the installed data
    assert dataset.default_data_dir().resolve() != (tmp_path / "data" / "release").resolve()
    pd.DataFrame({"fact_id": ["a"]}).to_parquet(tmp_path / "data" / "release" / "facts.parquet")
    # and neither does the data directory of another project
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "other"\n', encoding="utf-8")
    assert dataset.default_data_dir().resolve() != (tmp_path / "data" / "release").resolve()
    project = '[project]\nname = "fairness-ledger"\n'
    (tmp_path / "pyproject.toml").write_text(project, encoding="utf-8")
    assert dataset.default_data_dir().resolve() == (tmp_path / "data" / "release").resolve()
    monkeypatch.setenv("FAIRNESS_LEDGER_DATA", str(tmp_path / "elsewhere"))
    assert dataset.default_data_dir() == tmp_path / "elsewhere"
    with pytest.raises(FileNotFoundError, match="FAIRNESS_LEDGER_DATA"):
        load()


def test_package_copy_is_the_last_resort(tmp_path, monkeypatch):
    """Outside a clone the data next to the installed modules are used."""
    from fairness_ledger import dataset

    monkeypatch.delenv("FAIRNESS_LEDGER_DATA", raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dataset, "__file__", str(tmp_path / "lib" / "pkg" / "sub" / "dataset.py"))
    assert dataset.default_data_dir() == tmp_path / "lib" / "pkg" / "sub" / "data"
