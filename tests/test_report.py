from __future__ import annotations

import json
from html.parser import HTMLParser
from pathlib import Path

import pytest

from fairness_ledger import load
from fairness_ledger.benchmark import MIN_DEALS, benchmark
from fairness_ledger.report import advisor_table, sector_table, write_report

VOID = {"meta", "img", "br"}


class Page(HTMLParser):
    """Collects tables, links and images and checks that every tag is closed."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[str] = []
        self.tables: list[list[list[str]]] = []
        self.links: list[str] = []
        self.images: list[dict[str, str | None]] = []
        self.text = ""

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.stack.append(tag)
        if tag == "table":
            self.tables.append([])
        elif tag == "tr":
            self.tables[-1].append([])
        elif tag in ("td", "th"):
            self.tables[-1][-1].append("")
        elif tag == "a":
            self.links.append(dict(attrs)["href"])
        elif tag == "img":
            self.images.append(dict(attrs))

    def handle_endtag(self, tag):
        assert self.stack.pop() == tag

    def handle_data(self, data):
        if "td" in self.stack or "th" in self.stack:
            self.tables[-1][-1][-1] += data
        elif "style" not in self.stack:
            self.text += data


@pytest.fixture(scope="module")
def data():
    return load(), load(kind="filings")


@pytest.fixture(scope="module")
def page(data, tmp_path_factory):
    path = write_report(*data, tmp_path_factory.mktemp("report") / "sub" / "report.html")
    parsed = Page()
    parsed.feed(path.read_text(encoding="utf-8"))
    parsed.close()
    return parsed


def test_report_is_well_formed_and_complete(page):
    assert page.stack == []
    assert len(page.images) == 4
    assert all(i["alt"] and i["src"].startswith("data:image/png;base64,") for i in page.images)
    assert len(page.tables) == 4
    for table in page.tables:
        assert len({len(row) for row in table}) == 1  # every row has every column
        assert not any("nan" in cell.lower() for row in table for cell in row)
    assert "nan" not in page.text.lower().split()


def test_example_deal_links_every_range_to_its_sentence(page):
    example = page.tables[0]
    assert ["J.P. Morgan", "Discounted cash flow", "$36.50–$57.60", "sentence"] in example
    sentences = [link for link in page.links if "#:~:text=" in link]
    assert len(sentences) >= 3
    assert all(
        link.startswith("https://www.sec.gov/Archives/edgar/data/1418091/") for link in sentences
    )


def test_sector_rows_equal_the_benchmark_command(page, data):
    software = next(row for row in page.tables[1] if row[0] == "Software")
    expected = benchmark(data[0], "discount_rate", sector="software")
    assert software[1] == str(expected["n_deals"])
    assert software[2] == f"{expected['median']:.1f}%"
    rows = sector_table(data[0])
    assert all(r["discount_rate"]["n_deals"] >= MIN_DEALS for r in rows)
    medians = [r["discount_rate"]["median"] for r in rows]
    assert medians == sorted(medians)


def test_interval_equals_the_published_results(page):
    root = Path(__file__).resolve().parents[1]
    results = json.loads((root / "docs" / "results.json").read_text(encoding="utf-8"))
    low, high = results["analyses"]["market_practice"]["pass_through"]["pooled"][
        "ci_95_year_block_bootstrap"
    ]
    assert f"95% interval {low:.2f} to {high:.2f}" in " ".join(page.text.split())


def test_advisor_table_counts_deals_by_hand(data):
    facts = data[0]
    top = advisor_table(facts, top=1).iloc[0]
    mine = facts[
        (facts["advisor"] == top["advisor"])
        & (facts["field"] == "discount_rate")
        & (facts["subject"] == "target")
        & (facts["analysis"] == "dcf")
        & ~facts["sic"].str.startswith(("60", "61", "62", "63", "64", "65", "66", "67"))
    ]
    assert top["deals"] == mine["deal_id"].nunique()


def test_report_without_the_example_deal(data, tmp_path):
    facts, filings = data
    path = write_report(facts, filings, tmp_path / "r.html", example_deal="unknown")
    assert "One deal in detail" not in path.read_text(encoding="utf-8")
