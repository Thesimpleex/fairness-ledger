from __future__ import annotations

import io
import json
from itertools import pairwise

import pandas as pd
import pytest
from rich.console import Console

from fairness_ledger import load
from fairness_ledger.football import (
    _bar,
    case_name,
    football_field,
    nice_ticks,
    notes,
    render_football,
)

FILINGS = pd.DataFrame(
    {
        "deal_id": ["d", "d"],
        "accession": ["d", "e"],
        "filename": ["a.htm", "b.htm"],
        "form": ["DEFM14A", "DEFM14A"],
        "file_date": ["2020-01-02", "2020-03-02"],
        "cik": ["0000000042", "0000000042"],
        "company": ["TARGET CO", "TARGET CO"],
        "current_name": ["", ""],
    }
)


def _value(low, high, advisor="Lazard", **over):
    row = {
        "fact_id": f"d:value_per_share:{advisor}{low}{high}", "deal_id": "d", "accession": "d",
        "cik": "0000000042", "field": "value_per_share", "low": low, "high": high, "unit": "usd",
        "advisor": advisor, "subject": "target", "analysis": "dcf", "region": "opinion",
        "n_filings": 1, "current": True, "filing_date": "2020-01-02", "span_start": int(low * 100), "raw_low": f"${low}",
        "raw_high": f"${high}", "snippet": f"This analysis implied a range of ${low} to ${high} per share.",
    }  # fmt: skip
    return row | over


def _offer(price, snippet="each share will receive the merger price in cash", **over):
    base = _value(
        price, price, advisor="unattributed", field="offer_price", analysis="", subject=""
    )
    return base | {"fact_id": f"d:offer_price:{price}", "snippet": snippet} | over


def _field(rows, **kwargs):
    return football_field(pd.DataFrame(rows), FILINGS.iloc[:1], "d", **kwargs)


def _text(field, width=80):
    console = Console(file=io.StringIO(), width=width)
    render_football(console, field)
    return console.file.getvalue()


def test_offer_position_is_counted_by_hand():
    field = _field([_value(20, 30), _value(26, 40), _value(10, 24), _offer(25.0)])
    offer = field["offer"]
    assert (offer["inside"], offer["above"], offer["below"]) == (1, 1, 1)
    assert "The cash offer of $25.00 lies inside 1, above 1 and below 1 of 3 ranges." in notes(
        field
    )


def test_equal_rows_merge_but_different_ranges_of_one_analysis_stay_apart():
    field = _field(
        [_value(20, 30), _value(20, 30, fact_id="again", span_start=9000), _value(22, 33)]
    )
    assert [(r["low"], r["high"], len(r["fact_ids"])) for r in field["rows"]] == [
        (20, 30, 2),
        (22, 33, 1),
    ]


def test_what_is_left_out_is_counted():
    rows = [
        _value(20, 30),
        _value(70, 90, subject="acquirer"),
        _value(400, 600, analysis="lbo"),
        _offer(24.0),
    ]
    field = _field(rows)
    assert field["left_out"] == {"subject_acquirer": 1}
    text = _text(field)
    assert "Not shown: 1 range for the acquirer's shares (--subject acquirer)." in " ".join(
        text.split()
    )
    assert "Not drawn, far outside the scale: Lazard, Leveraged buyout, $400.00–$600.00." in text
    assert field["ticks"][-1] < 100  # the outlier does not stretch the scale
    assert _field(rows, subject="acquirer")["rows"][0]["low"] == 70


def test_values_of_the_type_other_are_left_out_and_counted():
    rows = [
        _value(20, 30),
        _value(26, 40, analysis="other"),
        _value(26, 40, analysis="other", span_start=9, fact_id="again"),
        _offer(24.0),
    ]
    field = _field(rows)
    assert [r["analysis"] for r in field["rows"]] == ["dcf"]
    assert field["left_out"] == {"other_analysis": 1}  # the same range twice is one row
    assert field["offer"]["inside"] == 1
    text = " ".join(_text(field).split())
    assert "Left out: 1 value of the type 'other analysis'" in text
    assert "(--all shows it)" in text
    assert "inside the only range" in text
    everything = _field(rows, everything=True)
    assert [r["analysis"] for r in everything["rows"]] == ["dcf", "other"]
    assert everything["left_out"] == {}
    only = _field(rows[1:])
    assert only["rows"] == []
    assert "No per-share ranges (target standalone) to draw" in " ".join(_text(only).split())


def test_scale_without_an_offer_follows_the_middle_range():
    field = _field([_value(20, 30), _value(22, 28, "UBS"), _value(400, 600)])
    assert [r["in_scale"] for r in field["rows"]] == [True, False, True]
    two = _field([_value(20, 30), _value(400, 600)])  # no majority: both are drawn
    assert all(r["in_scale"] for r in two["rows"])
    wrong_price = _field([_value(200, 300), _value(220, 280, "UBS"), _offer(2.0)])
    assert all(r["in_scale"] for r in wrong_price["rows"])


def test_amended_proxy_replaces_the_ranges_of_the_first_version():
    rows = pd.DataFrame(
        [
            _value(20, 30, current=False),
            _value(21, 31, n_filings=2),
            _value(25, 35, accession="e", filing_date="2020-03-02"),
            _offer(22.0, current=False),
            _offer(27.0, accession="e", filing_date="2020-03-02"),
        ]
    )
    field = football_field(rows, FILINGS, "d")
    assert sorted(r["low"] for r in field["rows"]) == [21, 25]
    assert field["offer"]["value"] == 27.0
    assert field["offer"]["earlier_values"] == [22.0]
    assert field["amended"] == "2020-03-02"
    assert field["left_out"] == {"earlier_proxy": 1}
    assert len(football_field(rows, FILINGS, "d", everything=True)["rows"]) == 3


def test_price_of_an_earlier_proxy_is_not_compared_with_the_present_ranges():
    rows = [
        _offer(22.0, current=False),
        _value(25, 35, accession="e", filing_date="2020-03-02"),
    ]
    field = football_field(pd.DataFrame(rows), FILINGS, "d")
    assert field["offer"] is None and field["earlier_offer"]["value"] == 22.0
    assert (
        "The current proxy states no cash offer price. An earlier proxy, filed 2020-01-02, "
        "states $22.00 per share."
    ) in notes(field)


def test_offer_far_from_the_ranges_is_drawn_and_described():
    # Agile Therapeutics 2024: $1.52 in cash against a range of $6.01 to $11.97
    field = _field([_value(6.01, 11.97), _offer(1.52)])
    assert field["offer"]["drawn"] is True
    assert notes(field)[0] == "The cash offer of $1.52 lies below the only range."


def test_offer_without_a_range_is_stated():
    field = _field([_offer(18.0)])
    assert field["offer"]["drawn"] is False
    assert "Cash offer: $18.00 per share. There is no range to compare it with." in notes(field)


def test_bar_geometry_follows_the_scale():
    # 10 to 20 on a scale from 0 to 40 in 20 cells: cells 5 to 9 full
    assert "".join(_bar(10, 20, 0, 40, 20)) == " " * 5 + "█" * 5 + " " * 10
    assert "".join(_bar(11, 20, 0, 40, 20)).count("▐") == 1  # half a cell
    assert "".join(_bar(10, 10, 0, 40, 20)).strip() != ""  # a point stays visible


@pytest.mark.parametrize(("low", "high"), [(36.5, 60.9), (0.12, 0.31), (980, 1420), (5, 5)])
def test_ticks_are_round_evenly_spaced_and_enclose_the_data(low, high):
    ticks = nice_ticks(low, high)
    steps = {round(b - a, 9) for a, b in pairwise(ticks)}
    assert len(steps) == 1
    assert ticks[0] <= low <= high <= ticks[-1]
    assert 2 <= len(ticks) <= 8


def test_case_names_are_used_only_if_unambiguous():
    assert (
        case_name("using the February 2025 Forecasts, which resulted in")
        == "February 2025 Forecasts"
    )
    assert case_name("Using the Contingency Case, Morgan Stanley") == "Contingency Case"
    assert case_name("$15.75 for Case A, $54.25 for Case B") == ""
    assert case_name("This analysis implied a range") == ""


def test_twitter_matches_the_proxy():
    """Ranges and offer as printed in the proxy of 26 July 2022."""
    field = football_field(load(), load(kind="filings"), "0001193125-22-202163")
    ranges = {(r["advisor"], r["analysis"], r["low"], r["high"]) for r in field["rows"]}
    assert ("Goldman Sachs", "dcf", 39.10, 60.90) in ranges
    assert ("Goldman Sachs", "pv_future_price", 45.50, 60.10) in ranges
    assert ("J.P. Morgan", "dcf", 36.50, 57.60) in ranges
    assert field["offer"]["value"] == 54.20
    assert field["offer"]["drawn"] is True
    # $50.00 to $70.00 is the takeover price assumed in the analysis of a hedge
    assert all(r["high"] < 70 for r in field["rows"])
    assert field["left_out"]["other_analysis"] == 1


@pytest.mark.parametrize("width", [60, 80, 120])
def test_every_released_deal_renders_within_the_terminal(width):
    facts, filings = load(), load(kind="filings")
    deals = facts.loc[facts["field"] == "value_per_share", "deal_id"].drop_duplicates()
    for deal_id in deals.sample(40, random_state=width):
        field = football_field(facts, filings, deal_id)
        json.dumps(field, allow_nan=False)
        text = _text(field, width)
        assert max(len(line) for line in text.splitlines()) <= width
        ids = {i for r in field["rows"] for i in r["fact_ids"]}
        assert ids <= set(facts["fact_id"])


def test_offer_line_runs_through_every_row():
    text = _text(_field([_value(20, 30), _value(26, 40, "UBS"), _offer(25.0)]))
    rows = [line for line in text.splitlines() if "│" in line]
    assert len(rows) == 4  # two advisor lines, two bars
    assert len({line.index("│") for line in rows}) == 1


def test_notes_for_figures_name_no_options():
    field = _field(
        [_value(20, 30), _value(70, 90, subject="acquirer"), _value(1, 2, analysis="other")]
    )
    assert sum("--" in note for note in notes(field)) == 2
    plain = notes(field, options=False)
    assert len(plain) == len(notes(field)) and not any("--" in note for note in plain)


def test_rows_with_the_same_name_are_numbered_per_advisor():
    rows = [_value(20, 30), _value(22, 33), _value(21, 31, advisor="Evercore")]
    labels = [(r["advisor"], r["label"]) for r in _field(rows)["rows"]]
    assert labels == [
        ("Evercore", "Discounted cash flow"),
        ("Lazard", "Discounted cash flow (1)"),
        ("Lazard", "Discounted cash flow (2)"),
    ]


def test_no_released_deal_has_two_rows_with_the_same_name():
    facts, filings = load(), load(kind="filings")
    values = facts[(facts["field"] == "value_per_share") & (facts["subject"] == "target")]
    for deal_id in values.groupby("deal_id").size().nlargest(60).index:
        rows = football_field(facts, filings, deal_id)["rows"]
        assert len({(r["advisor"], r["label"]) for r in rows}) == len(rows)
