"""Per-share values of every analysis type, read from sentences and from tables.

The filings are synthetic; expected values are typed next to the text they are read from.
"""

from __future__ import annotations

import html
import math

import pytest

from fairness_ledger.deal_terms import Term
from fairness_ledger.document import html_to_document
from fairness_ledger.extract import extract_document
from fairness_ledger.provenance import verify_span
from fairness_ledger.valuation import heading_type, out_of_scale, price_level, stated_per_share

COMPANY = "Acme Widgets, Inc."
OPENING = (
    'This proxy statement concerns the merger of Acme Widgets, Inc. ("Acme") with Globex '
    'Corporation ("Globex"). Acme common stock is listed on the NYSE. Holders of Acme common '
    "stock will vote on the merger. Globex common stock is not affected. The Globex board and "
    "the Acme board approved the merger agreement."
)


def filing(*parts: str) -> str:
    """HTML with an opinion section: ``#`` marks headings, ``<table`` raw tables."""
    out = [f"<p>{html.escape(OPENING)}</p>" * 3]
    out.append("<p><b>Opinion of Lazard Freres &amp; Co. LLC</b></p>")
    out.append(
        "<p>Acme retained Lazard to act as its financial advisor. Lazard rendered its opinion to "
        "the Acme board. The following is a summary of the material financial analyses that "
        "Lazard performed.</p>"
    )
    for part in parts:
        if part.startswith("<table"):
            out.append(part)
        elif part.startswith("#"):
            out.append(f"<p><b>{html.escape(part[1:].strip())}</b></p>")
        else:
            out.append(f"<p>{html.escape(part)}</p>")
    out.append("<p><b>Certain Financial Projections</b></p><p>Acme does not publish forecasts.</p>")
    return "<html><body>" + "".join(out) + "</body></html>"


def table(*rows: list[str]) -> str:
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in row) + "</tr>" for row in rows
    )
    return f"<table>{body}</table>"


def values(*parts: str) -> list[tuple]:
    doc = html_to_document("0000000000-20-000001", filing(*parts))
    facts = extract_document(doc, COMPANY).facts
    found = [f for f in facts if f.field == "value_per_share"]
    for f in found:
        assert verify_span(f, doc.text) == []
    return [(f.low, f.high, f.analysis, f.subject) for f in found]


@pytest.mark.parametrize(
    ("heading", "sentence", "expected"),
    [
        (
            "Discounted Cash Flow Analysis",
            "Lazard calculated the present value of the unlevered free cash flows of Acme. This "
            "analysis resulted in an implied value per share of Acme common stock of $21.50 to $28.75.",
            (21.5, 28.75, "dcf", "target"),
        ),
        (
            "Selected Public Companies Analysis",
            "Lazard applied EV/EBITDA multiples of 8.0x to 10.0x to the estimated EBITDA of Acme, "
            "which implied a per share equity value range of $19.00 to $25.00 for Acme common stock.",
            (19.0, 25.0, "comps", "target"),
        ),
        (
            "Selected Precedent Transactions Analysis",
            "Based on the transaction multiples, Lazard derived an implied equity value per share "
            "of Acme common stock of $22.10 to $27.40.",
            (22.1, 27.4, "precedents", "target"),
        ),
        (
            "Premiums Paid Analysis",
            "Lazard applied premiums of 20% to 40% to the closing price of Acme common stock, which "
            "resulted in an implied value per share of $24.00 to $28.00.",
            (24.0, 28.0, "premiums", "target"),
        ),
        (
            "Leveraged Buyout Analysis",
            "Assuming a target rate of return of 20% to 25%, Lazard derived an implied price per "
            "share that a financial sponsor might pay for Acme common stock of $20.25 to $23.50.",
            (20.25, 23.5, "lbo", "target"),
        ),
        (
            "Sum-of-the-Parts Analysis",
            "Adding the values of the two segments resulted in an implied equity value per share of "
            "Acme common stock of $23.00 to $30.00.",
            (23.0, 30.0, "sotp", "target"),
        ),
    ],
)
def test_sentence_values_take_the_analysis_of_their_section(heading, sentence, expected):
    assert values(f"# {heading}", sentence) == [expected]


def test_market_prices_and_targets_are_not_values():
    assert (
        values(
            "# Historical Trading Analysis",
            "During the 52-week period the closing price of Acme common stock ranged from $14.20 "
            "to $22.90 per share.",
            "# Analyst Price Targets",
            "Lazard reviewed price targets of equity research analysts, which ranged from $20.00 "
            "to $30.00 per share.",
        )
        == []
    )


def test_a_bid_in_the_background_section_is_not_a_value():
    text = (
        "<html><body><p>" + html.escape(OPENING) + "</p><p><b>Background of the Merger</b></p><p>"
        "On May 3, 2020, Globex submitted a proposal to acquire Acme for an implied value per "
        "share of $20.00 to $22.00 in cash.</p></body></html>"
    )
    doc = html_to_document("0000000000-20-000002", text)
    facts = extract_document(doc, COMPANY).facts
    assert [f for f in facts if f.field == "value_per_share"] == []


def test_table_rows_with_ranges_in_one_cell():
    rows = table(
        ["", "Implied Value Per Share of Acme Common Stock"],
        ["2020E EV/EBITDA", "$18.10 - $24.30"],
        ["2021E EV/EBITDA", "$19.40 - $26.20"],
    )
    found = values(
        "# Selected Public Companies Analysis",
        "The analysis indicated the following implied equity value per share ranges for Acme:",
        rows,
    )
    assert found == [(18.1, 24.3, "comps", "target"), (19.4, 26.2, "comps", "target")]


def test_table_with_low_and_high_columns():
    rows = table(
        ["", "Low", "High"],
        ["Management Case", "$20.15", "$27.65"],
        ["Downside Case", "$15.05", "$19.95"],
    )
    found = values(
        "# Discounted Cash Flow Analysis",
        "The analysis indicated the following implied equity values per share of Acme common stock:",
        rows,
    )
    assert found == [(20.15, 27.65, "dcf", "target"), (15.05, 19.95, "dcf", "target")]


def test_a_table_value_that_repeats_a_sentence_is_stored_once():
    sentence = (
        "This analysis resulted in an implied value per share of Acme common stock of $21.50 "
        "to $28.75."
    )
    rows = table(["", "Implied Value Per Share"], ["DCF", "$21.50 - $28.75"])
    found = values("# Discounted Cash Flow Analysis", sentence, "Summary:", rows)
    assert found == [(21.5, 28.75, "dcf", "target")]


def test_enterprise_values_in_millions_are_not_per_share_values():
    found = values(
        "# Discounted Cash Flow Analysis",
        "The analysis implied an enterprise value of Acme of $1,250 million to $1,610 million.",
    )
    assert found == []


def test_dividends_without_cash_flows_make_a_dividend_discount_model():
    found = values(
        "# Discounted Cash Flow Analysis",
        "Lazard calculated the present value of the estimated dividends of Acme and of its terminal "
        "value. This analysis resulted in an implied value per share of Acme common "
        "stock of $11.50 to $14.75.",
    )
    assert found == [(11.5, 14.75, "ddm", "target")]


@pytest.mark.parametrize(
    ("heading", "kind"),
    [
        ("Selected Companies Analysis", "comps"),
        ("Illustrative Present Value of Future Share Price Analysis", "pv_future_price"),
        ("Dividend Discount Model Analysis", "ddm"),
        ("Net Asset Value Analysis", "nav"),
        ("Precedent Transactions Analysis", "precedents"),
        ("Illustrative Leveraged Buyout Analysis", "lbo"),
        ("Interests of Directors and Executive Officers", ""),
    ],
)
def test_heading_types(heading, kind):
    assert heading_type(heading) == kind


@pytest.mark.parametrize(
    "sentence",
    [
        "Lazard calculated the value per share of the net operating losses of Acme to range from "
        "$1.38 to $2.27 per share of Acme common stock.",
        "Lazard derived an approximate implied per share equity value reference range for the Acme "
        "Spark Initiative of $0.51 to $0.78.",
        "In its review of the selected companies, Lazard then applied per pound multiples of $0.001 to "
        "$0.003 to the implied copper resources per share of Acme.",
        "The implied present value of the contingent value right was $0.71 to $0.91 per share.",
        "Lazard reviewed premiums implied per share in transactions with an equity value between "
        "$1.0 to $3.0 billion.",
        "Based on the projections of the management of Acme, Lazard derived an implied value of $0.40 "
        "to $1.66 per share for the new products of Acme.",
    ],
)
def test_the_value_of_one_item_is_not_the_value_of_the_company(sentence):
    assert values("# Discounted Cash Flow Analysis", sentence) == []


def test_a_value_including_tax_benefits_is_kept():
    found = values(
        "# Discounted Cash Flow Analysis",
        "The analysis resulted in an implied value per share of Acme common stock of (i) $26.45 to "
        "$48.36 excluding the value of its existing tax benefits and (ii) $31.90 to $54.07 "
        "including the value of its existing tax benefits.",
    )
    assert [v[:2] for v in found] == [(26.45, 48.36), (31.9, 54.07)]


def test_enterprise_values_in_a_table_headed_in_millions():
    rows = table(
        ["Benchmark", "Implied Enterprise Value ($ in millions)"],
        ["Enterprise Value/2014E EBITDA", "$25.9 - $51.6"],
    )
    assert values("# Selected Precedent Transactions Analysis", "Results:", rows) == []


def test_a_value_without_a_control_premium_is_a_value():
    found = values(
        "# Discounted Cash Flow Analysis",
        "These calculations resulted in a range of implied per share values, exclusive of any change "
        "of control premium, of $14.27 to $18.79 per share of Acme common stock.",
    )
    assert [v[:2] for v in found] == [(14.27, 18.79)]


def test_amounts_in_millions_without_a_unit_are_out_of_scale():
    def term(low, high):
        return Term("value_per_share", 0, 1, float(low), float(high), "usd", low, high, "")

    prices = " ".join(f"The closing price was $12.{i:02d} per share." for i in range(20))
    assert price_level(prices) == 12.0
    assert price_level("The closing price was $12.50 per share.") == math.inf
    values = [term("720", "889"), term("4.77", "8.61"), term("20", "25"), term("11", "14")]
    assert out_of_scale(values, 12.0) == {0, 2}
    # a high value written with cents stays, and without an outlier nothing is removed
    assert out_of_scale([term("48.00", "64.00"), term("20", "25")], 12.0) == set()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "This implied an equity value per share range of Acme ordinary shares of $210 to $300.",
            True,
        ),
        ("Accordingly, per unit equity value for Acme lies in the range of $210 to $300.", True),
        ("a future share value based on long term gold prices from $210 to $300 per ounce", False),
        ("Lazard applied $2.50 per Mcfe of proved reserves and $210 to $300 per Mcfepd", False),
    ],
)
def test_a_stated_value_per_share_is_kept_whatever_its_size(text, expected):
    start = text.index("210")
    term = Term("value_per_share", start, start + 11, 210.0, 300.0, "usd", "210", "300", "")
    assert text[term.start : term.end] == "210 to $300"
    assert stated_per_share(text, term) is expected
