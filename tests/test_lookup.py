from __future__ import annotations

import pandas as pd
import pytest

from fairness_ledger.lookup import (
    company_names,
    deal_name,
    display_name,
    find_deals,
    fold,
    suggest,
)

FILINGS = pd.DataFrame(
    [
        # deal_id, file_date, company, current_name, tickers, symbol
        ("0000000001-22-000001", "2022-07-26", "TWITTER, INC.", "X Holdings", "", "TWTR"),
        ("0000000002-17-000001", "2017-07-21", "WHOLE FOODS MARKET INC", "", "", "WFM"),
        ("0000000003-14-000001", "2014-02-05", "CROSSTEX ENERGY INC", "EnLink", "", "XTXI"),
        ("0000000004-20-000001", "2020-01-06", "TIFFANY & CO", "TIFFANY & CO", "", "TIF"),
        ("0000000004-20-000009", "2020-11-27", "TIFFANY & CO", "TIFFANY & CO", "", "TIF"),
        ("0000000005-25-000001", "2025-10-10", "Epsilon Energy Ltd.", "", "EPSN", ""),
        (
            "0000000006-19-000001",
            "2019-01-10",
            "BANK ONE \\OH\\",
            "New Bank Corp /DE/",
            "NB,NB-A",
            "",
        ),
    ],
    columns=["deal_id", "file_date", "company", "current_name", "tickers", "symbol"],
).assign(accession=lambda d: d["deal_id"])
FACTS = pd.DataFrame(
    {
        "deal_id": ["0000000001-22-000001"] * 3 + ["0000000004-20-000009"],
        "advisor": ["J.P. Morgan", "Goldman Sachs", "unattributed", "Centerview"],
    }
)


def ids(query: str, **kwargs) -> list[str]:
    return [m.deal_id for m in find_deals(query, FACTS, FILINGS, **kwargs)]


@pytest.mark.parametrize(
    "query",
    ["TWTR", "twtr", "Twitter", "twitter inc", "TWITTER, INC.", "x holdings", "0000000001-22-000001",
     "000000000122000001", "0000000001-22-000001:discount_rate:12"],
)  # fmt: skip
def test_symbol_name_former_name_and_accession_find_the_deal(query):
    assert ids(query) == ["0000000001-22-000001"]


@pytest.mark.parametrize(
    ("query", "deal"),
    [
        ("whole foods", "0000000002-17-000001"),
        ("WholeFoods", "0000000002-17-000001"),
        ("foods whole", "0000000002-17-000001"),
        ("EPSN", "0000000005-25-000001"),
        ("nb a", "0000000006-19-000001"),
        ("bank one", "0000000006-19-000001"),
    ],
)
def test_partial_names_and_present_tickers(query, deal):
    assert ids(query) == [deal]


def test_several_matches_are_all_returned_newest_first():
    assert ids("tiffany") == ["0000000004-20-000009", "0000000004-20-000001"]
    assert ids("energy") == ["0000000005-25-000001", "0000000003-14-000001"]
    assert ids("tiffany", years=[2019]) == []


def test_exact_match_beats_a_partial_one_unless_widened():
    more = pd.concat(
        [FILINGS, FILINGS.iloc[[0]].assign(deal_id="0000000009-23-000001", company="Twitter Ads Co",
                                           accession="0000000009-23-000001", symbol="",
                                           file_date="2023-01-01")]
    )  # fmt: skip
    assert len(find_deals("twitter", FACTS, more)) == 1
    assert len(find_deals("twitter", FACTS, more, widen=True)) == 2


def test_match_carries_what_tells_deals_apart():
    match = find_deals("twtr", FACTS, FILINGS)[0]
    assert match.advisors == ("Goldman Sachs", "J.P. Morgan")
    assert match.n_facts == 3
    assert match.matched_by == "symbol"
    assert match.to_dict()["advisors"] == ["Goldman Sachs", "J.P. Morgan"]


def test_catalog_without_symbol_column_still_works():
    old = FILINGS.drop(columns="symbol")
    assert find_deals("twitter", FACTS, old)[0].symbol == ""
    assert find_deals("TWTR", FACTS, old) == []


def test_spelling_mistakes_get_suggestions():
    assert suggest("whole fods", FILINGS)[0] == "Whole Foods Market Inc"
    assert "Twitter, Inc." in suggest("twiter", FILINGS)
    assert suggest("qqqq", FILINGS) == []
    assert suggest("", FILINGS) == []


def test_names_are_folded_and_displayed():
    assert fold("The Coca-Cola Company") == "coca cola"
    assert fold("Tiffany & Co.") == "tiffany and"
    assert fold("L'Oréal S.A.") == "loreal"
    assert fold("CO") == "co"
    assert display_name("BLUE COAT SYSTEMS INC") == "Blue Coat Systems Inc"
    assert display_name("COMMERCIAL BANCSHARES INC \\OH\\") == "Commercial Bancshares Inc"
    assert display_name("EL PASO CORP/DE") == "El Paso Corp"
    assert display_name("DemandTec, Inc.") == "DemandTec, Inc."
    assert display_name("MCDONALD'S LLC") == "Mcdonald's LLC"


JOINT = pd.DataFrame(
    [
        ("0000000007-18-000001", "0000000007-18-000001", "7", "2018-07-24", "SCRIPTS CO", "SCRP"),
        ("0000000007-18-000001", "0000000008-18-000001", "8", "2018-07-24", "MEDCARE CORP", "MCI"),
        ("0000000009-19-000001", "0000000009-19-000001", "9", "2019-07-24", "MEDCARE LLC", ""),
    ],
    columns=["deal_id", "accession", "cik", "file_date", "company", "symbol"],
).assign(current_name="", tickers="")


@pytest.mark.parametrize(
    "query", ["scripts", "SCRP", "medcare corp", "MCI", "0000000008-18-000001"]
)
def test_a_joint_proxy_is_found_under_both_companies(query):
    match = find_deals(query, FACTS, JOINT)[-1]
    assert match.deal_id == "0000000007-18-000001"
    assert match.company == "SCRIPTS CO" and match.joint_with == ("Medcare Corp",)
    assert match.to_dict()["joint_with"] == ["Medcare Corp"]


def test_a_joint_proxy_is_listed_once_and_named_after_both_companies():
    assert len(find_deals("medcare", FACTS, JOINT, widen=True)) == 2
    joint = JOINT[JOINT["deal_id"] == "0000000007-18-000001"]
    assert company_names(joint) == ["Scripts Co", "Medcare Corp"]
    assert deal_name(joint) == "Scripts Co / Medcare Corp"
    assert deal_name(FILINGS[FILINGS["symbol"] == "TIF"].iloc[:1]) == "Tiffany & Co"
