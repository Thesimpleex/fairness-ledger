from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from rich.console import Console
from scipy.stats import percentileofscore

from fairness_ledger import load
from fairness_ledger.benchmark import (
    benchmark,
    deal_values,
    histogram,
    percentile_of,
    position_text,
    render_benchmark,
)
from fairness_ledger.query import (
    SECTORS,
    QueryError,
    filter_facts,
    in_sector,
    in_sic,
    parse_years,
    resolve_field,
    resolve_name,
    write_table,
)

ROOT = Path(__file__).resolve().parents[1]


def _fact(deal, advisor, low, high, **over):
    row = {
        "fact_id": f"{deal}:{advisor}:{low}", "deal_id": deal, "accession": deal, "company": deal,
        "sic": "7372", "filing_date": "2024-03-01", "year": 2024, "field": "discount_rate",
        "low": low, "high": high, "unit": "pct", "advisor": advisor, "subject": "target",
        "analysis": "dcf", "metric": "", "span_start": 1,
    }  # fmt: skip
    return row | over


@pytest.fixture
def facts():
    return pd.DataFrame(
        [
            _fact("a", "Lazard", 8.0, 10.0),  # midpoint 9
            _fact("a", "Goldman Sachs", 10.0, 12.0),  # midpoint 11, deal a: median 10
            _fact("a", "unattributed", 30.0, 30.0),  # not a named advisor
            _fact("b", "Lazard", 12.0, 12.0),
            _fact("c", "Lazard", 7.0, 9.0, year=2023, filing_date="2023-05-01"),
            _fact("d", "Lazard", 20.0, 22.0, sic="6021"),  # bank
            _fact("e", "Lazard", 5.0, 5.0, subject="acquirer"),
            _fact("f", "Lazard", 6.0, 6.0, sic="2834"),
            _fact("g", "Lazard", 8.0, 12.0, field="exit_multiple", unit="x", metric="EBITDA"),
            _fact("h", "Lazard", 18.0, 22.0, field="exit_multiple", unit="x", metric="P/E"),
        ]
    )


def test_each_deal_counts_once_with_the_median_midpoint_of_its_named_advisors(facts):
    values = deal_values(facts, "discount_rate").set_index("deal_id")["value"]
    assert values.to_dict() == {"a": 10.0, "b": 12.0, "c": 8.0, "f": 6.0}


def test_filters_by_year_industry_advisor_and_subject(facts):
    assert benchmark(facts, "discount rate", years=[2024])["n_deals"] == 3
    assert benchmark(facts, "discount-rate", sector="software")["n_deals"] == 3
    assert benchmark(facts, "discount_rate", sic="28")["n_deals"] == 1
    assert benchmark(facts, "discount_rate", sector="banks")["median"] == 21.0
    assert benchmark(facts, "discount_rate", advisor="goldman")["median"] == 11.0
    assert benchmark(facts, "discount_rate", subject="acquirer")["median"] == 5.0


def test_multiples_are_compared_within_one_metric(facts):
    assert benchmark(facts, "exit_multiple")["median"] == 10.0
    assert benchmark(facts, "exit_multiple", metric="P/E")["median"] == 20.0


def test_percentile_agrees_with_scipy():
    rng = np.random.default_rng(3)
    values = np.round(rng.normal(10, 2, 200), 1)
    for x in (2.0, 9.5, float(values[0]), 30.0):
        got = percentile_of(values, x)
        assert got["percentile"] == pytest.approx(percentileofscore(values, x, kind="mean"))
        assert got["share_below"] + got["share_equal"] + got["share_above"] == pytest.approx(1.0)


def test_histogram_counts_every_value_once():
    rng = np.random.default_rng(4)
    for values in (
        rng.gamma(9, 1.2, 500),
        np.full(7, 9.0),
        np.array([1.0, 50.0]),
        rng.normal(2, 1, 60),
    ):
        bins = histogram(values)
        assert sum(b["count"] for b in bins) == len(values)
        assert len(bins) <= 13
        for b in bins:
            low = -np.inf if b["low"] is None else b["low"]
            high = np.inf if b["high"] is None else b["high"]
            assert b["count"] == int(((values >= low) & (values < high)).sum())


def test_released_benchmarks_reproduce_the_published_medians_by_year():
    published = json.loads((ROOT / "docs" / "results.json").read_text(encoding="utf-8"))
    rows = published["analyses"]["market_practice_by_year"]
    facts = load(ROOT / "data" / "release")
    for row in rows:
        got = benchmark(facts, "discount_rate", years=[row["year"]])
        assert got["n_deals"] == row["n"]
        assert got["median"] == pytest.approx(row["discount_median"], abs=1e-6)
        assert got["q25"] == pytest.approx(row["discount_q25"], abs=1e-6)
        assert got["q75"] == pytest.approx(row["discount_q75"], abs=1e-6)


def test_output_states_unit_scale_position_and_warning(facts):
    console = Console(file=io.StringIO(), width=80)
    result = benchmark(facts, "discount_rate", 9.0)
    render_benchmark(console, result)
    text = console.file.getvalue()
    assert "one value per deal" in text
    assert "only 4 deals" in text
    assert "9% lies at the 50th percentile: 50% of the deals use less, 50% use more." in text
    assert "◀ 9%" in text
    assert "deals" in text.splitlines()[-4]
    assert all(len(line) <= 80 for line in text.splitlines())
    json.dumps(result, allow_nan=False)


def test_no_matching_deal_is_reported_without_statistics(facts):
    result = benchmark(facts, "discount_rate", 9.0, years=[1999])
    assert result["n_deals"] == 0
    assert "median" not in result
    console = Console(file=io.StringIO(), width=80)
    render_benchmark(console, result)
    assert "No deal passes these filters" in console.file.getvalue()


def test_position_text_mentions_ties():
    result = {"value": 9.5, "unit": "pct", "percentile": 22.0, "share_below": 0.20,
              "share_equal": 0.04, "share_above": 0.76}  # fmt: skip
    assert position_text(result) == (
        "9.5% lies at the 22nd percentile: 20% of the deals use less, 4% use the same, 76% use more."
    )


def test_sectors_do_not_overlap_except_for_the_group_of_financials():
    codes = pd.Series([f"{c:04d}" for c in range(100, 10000)])
    hits = sum(in_sector(codes, s).astype(int) for s in SECTORS if s != "financials")
    assert hits.max() == 1
    grouped = (
        in_sector(codes, "banks") | in_sector(codes, "insurance") | in_sector(codes, "real-estate")
    )
    assert not (grouped & ~in_sector(codes, "financials")).any()


def test_sector_ranges_agree_with_the_sec_descriptions():
    filings = load(ROOT / "data" / "release", kind="filings").dropna(
        subset=["sic", "sic_description"]
    )
    expected = {
        "software": "Services-Prepackaged Software",
        "biopharma": "Pharmaceutical Preparations",
        "banks": "State Commercial Banks",
        "oil-gas": "Crude Petroleum & Natural Gas",
        "semiconductors": "Semiconductors & Related Devices",
        "medical-devices": "Surgical & Medical Instruments & Apparatus",
        "utilities": "Electric Services",
        "real-estate": "Real Estate Investment Trusts",
        "leisure-restaurants": "Retail-Eating  Places",
        "retail": "Retail-Grocery Stores",
        "telecom": "Telephone Communications (No Radiotelephone)",
        "media": "Television Broadcasting Stations",
        "insurance": "Life Insurance",
    }
    for sector, description in expected.items():
        codes = filings.loc[filings["sic_description"] == description, "sic"]
        assert len(codes)
        assert in_sector(codes, sector).all(), sector


def test_years_are_read_or_explained():
    assert list(parse_years("2022-2024")) == [2022, 2023, 2024]
    assert list(parse_years("2024")) == [2024]
    with pytest.raises(QueryError, match="2024 or 2022-2025"):
        parse_years("last year")
    with pytest.raises(QueryError, match="backwards"):
        parse_years("2025-2022")


def test_unknown_names_come_with_a_suggestion(facts):
    with pytest.raises(QueryError, match="did you mean 'discount_rate'"):
        resolve_field("discont_rate")
    with pytest.raises(QueryError, match="did you mean 'software'"):
        benchmark(facts, "discount_rate", sector="sofware")
    with pytest.raises(QueryError, match="did you mean 'Lazard'"):
        benchmark(facts, "discount_rate", advisor="lazzard")
    with pytest.raises(QueryError, match="ambiguous: Goldman Sachs, Sachs"):
        resolve_name("sach", ["Goldman Sachs", "Sachs"], "advisor")
    with pytest.raises(QueryError, match="SIC"):
        in_sic(facts["sic"], "abc")


def test_years_refer_to_the_first_proxy_of_a_deal():
    rows = pd.DataFrame(
        [_fact("a", "Lazard", 8.0, 10.0, year=2023), _fact("a", "UBS", 9.0, 9.0, year=2024)]
    )
    assert len(filter_facts(rows, years=[2023])) == 2
    assert len(filter_facts(rows, years=[2024])) == 0


@pytest.mark.parametrize("suffix", [".csv", ".parquet", ".json"])
def test_exported_table_reads_back(facts, tmp_path, suffix):
    path = write_table(facts, tmp_path / f"sub/out{suffix}")
    reader = {".csv": pd.read_csv, ".parquet": pd.read_parquet, ".json": pd.read_json}[suffix]
    assert reader(path)["low"].tolist() == facts["low"].tolist()
    with pytest.raises(QueryError, match=r"\.csv, \.parquet or \.json"):
        write_table(facts, tmp_path / "out.xlsx")


def test_the_metric_is_echoed_as_the_data_write_it():
    facts = load(ROOT / "data" / "release")
    result = benchmark(facts, "exit_multiple", metric="ebitda")
    assert result["filters"]["metric"] == "EBITDA"
    assert result["n_deals"] == benchmark(facts, "exit_multiple")["n_deals"]
