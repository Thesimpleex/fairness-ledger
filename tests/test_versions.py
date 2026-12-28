"""The current proxy of a deal: one rule for every output and analysis."""

from __future__ import annotations

import io

import pandas as pd
import pytest
from rich.console import Console

from fairness_ledger import load
from fairness_ledger.analyses import offer_positions
from fairness_ledger.football import cash_offer, football_field
from fairness_ledger.show import deal_to_dict, render_deal
from fairness_ledger.versions import current_proxy, mark_current

COLUMNS = ["deal_id", "cik", "accession", "filing_date", "value"]


def current(*rows: tuple[str, str, str, str, int]) -> list[bool]:
    return list(mark_current(pd.DataFrame(rows, columns=COLUMNS), ["deal_id", "value"]))


def test_an_amended_proxy_replaces_what_it_does_not_repeat():
    marks = current(
        ("d", "1", "a", "2020-01-02", 10),
        ("d", "1", "a", "2020-01-02", 11),
        ("d", "1", "b", "2020-01-05", 11),
        ("d", "1", "b", "2020-01-05", 12),
    )
    assert marks == [False, True, True, True]


def test_both_copies_of_a_joint_proxy_are_current_until_it_is_amended():
    joint = [("d", "1", "a", "2020-01-02", 10), ("d", "2", "b", "2020-01-06", 12)]
    assert current(*joint) == [True, True]
    assert current(*joint, ("d", "2", "c", "2020-03-01", 13)) == [False, False, True]


def test_a_table_without_the_column_has_one_proxy_per_deal():
    facts = pd.DataFrame({"low": [1, 2]})
    assert len(current_proxy(facts)) == 2
    assert len(current_proxy(facts.assign(current=[True, False]))) == 1


@pytest.fixture(scope="module")
def released():
    return load(), load(kind="filings")


def test_lasalle_cash_price_of_the_earlier_proxy_is_marked(released):
    # $33.50 in cash (proxy of July 2018); the proxy of October 2018 proposes another merger
    facts, filings = released
    deal = filings.loc[filings["accession"] == "0001047469-18-006913", "deal_id"].iloc[0]
    assert deal == "0001047469-18-005282"
    offer = deal_to_dict(facts, filings, deal)["offer"]
    assert (offer["value"], offer["earlier_proxy"]) == (33.5, True)
    field = football_field(facts, filings, deal)
    assert field["offer"] is None and field["earlier_offer"]["value"] == 33.5
    console = Console(file=io.StringIO(), width=100)
    render_deal(console, facts, filings, deal)
    head = console.file.getvalue()
    assert "none in the current proxy; $33.50 per share in the proxy filed 2018-07-30" in head
    assert deal not in set(offer_positions(facts)["deal_id"])


@pytest.mark.parametrize("deal", ["0001193125-16-599026", "0001193125-20-000960"])
def test_mixed_consideration_of_the_current_proxy_replaces_the_cash_price(released, deal):
    facts, _ = released
    offer = cash_offer(facts[facts["deal_id"] == deal])
    assert offer is not None and offer["earlier_proxy"]
    assert deal not in set(offer_positions(facts)["deal_id"])


def test_the_second_filing_of_a_joint_proxy_does_not_replace_the_first(released):
    facts, filings = released
    companies = filings.groupby("deal_id")["cik"].nunique()
    versions = filings.groupby("deal_id")["accession"].nunique()
    joint = companies.index[(companies > 1) & (companies == versions)]
    assert len(joint) > 60
    assert facts.loc[facts["deal_id"].isin(joint), "current"].all()


def test_show_and_football_state_the_same_cash_offer(released):
    """In every deal with several proxies and a cash price, among them the three named ones."""
    facts, filings = released
    versions = filings.groupby("deal_id")["accession"].nunique()
    several = versions[versions > 1].index
    offers = facts[(facts["field"] == "offer_price") & facts["deal_id"].isin(several)]
    named = {
        "0001047469-18-005282": 33.5,  # LaSalle Hotel Properties
        "0001193125-16-599026": 30.0,  # Carmike Cinemas
        "0001193125-20-000960": 93.5,  # Anixter
    }
    deals = set(offers["deal_id"])
    assert set(named) <= deals
    for deal in deals:
        shown = deal_to_dict(facts, filings, deal)["offer"]
        field = football_field(facts, filings, deal)
        drawn = field["offer"] or field["earlier_offer"]
        assert {k: drawn[k] for k in shown} == shown
        if deal in named:
            assert (shown["value"], shown["earlier_proxy"]) == (named[deal], True)
