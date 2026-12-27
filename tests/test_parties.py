"""Names of the two sides and the subject of a value."""

from __future__ import annotations

import pytest

from fairness_ledger.parties import SubjectFinder, find_parties

HEAD = (
    'Yadkin Financial Corporation ("Yadkin") and NewBridge Bancorp ("NewBridge") have entered into '
    "a merger agreement. NewBridge will merge with and into Yadkin, with Yadkin as the surviving "
    "corporation. Holders of NewBridge common stock will receive shares of Yadkin common stock. "
    "Yadkin's board of directors and NewBridge's board of directors approved the merger. "
) * 6


def subject(sentence: str, value: str, per_share: bool = False, company: str = "NEWBRIDGE BANCORP"):
    text = HEAD + "\nOpinion of the Financial Advisor\n" + sentence
    finder = SubjectFinder(text, find_parties(text, company))
    start = text.index(value, len(HEAD))
    return finder.classify(start, start + len(value), floor=len(HEAD), per_share=per_share)


def test_short_names_and_roles_of_a_joint_proxy():
    parties = find_parties(HEAD, "NEWBRIDGE BANCORP")
    assert "NEWBRIDGE" in parties.filer
    assert "Yadkin" in parties.counterparty
    assert parties.filer_role == "target"
    assert find_parties(HEAD, "YADKIN FINANCIAL Corp").filer_role == "acquirer"


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("The analysis of NewBridge used discount rates of 9.0% to 11.0%.", "target"),
        ("The analysis of Yadkin used discount rates of 9.0% to 11.0%.", "acquirer"),
        (
            "For the pro forma combined company the advisor used discount rates of 9.0% to 11.0%.",
            "pro_forma",
        ),
        ("The advisor compared the merger with 9.0% to 11.0% of all transactions.", "unspecified"),
    ],
)
def test_subject_from_the_names_in_the_sentence(sentence, expected):
    assert subject(sentence, "9.0% to 11.0%") == expected


def test_two_companies_with_their_own_values_in_one_sentence():
    sentence = "The advisor used discount rates of 9.0% to 11.0% for NewBridge and 8.0% to 10.0% for Yadkin."
    assert subject(sentence, "9.0% to 11.0%") == "target"
    assert subject(sentence, "8.0% to 10.0%") == "acquirer"


def test_table_columns_name_the_company_of_a_value():
    rows = (
        "Implied value per share\n | NewBridge | Yadkin\n"
        "Management case | $9.10 - $12.40 | $21.30 - $28.90\n"
    )
    assert subject(rows, "$9.10 - $12.40", per_share=True) == "target"
    assert subject(rows, "$21.30 - $28.90", per_share=True) == "acquirer"


@pytest.mark.parametrize(
    ("company", "short"),
    [("HERITAGE OAKS BANCORP", "HEOP"), ("REYNOLDS AMERICAN INC", "RAI")],
)
def test_abbreviations_of_the_filing_company_are_not_the_other_side(company, short):
    text = (
        f"{short} common stock will be exchanged. {short} shareholders vote on the merger with "
        f"Pacific Premier. Pacific Premier common stock is listed. The {short} board approved it. "
        "Pacific Premier shareholders vote as well. "
    ) * 12
    parties = find_parties(text, company)
    assert short in parties.filer
    assert parties.counterparty == ("Pacific Premier",)


def test_an_abbreviation_that_fits_both_sides_is_nobody():
    text = (
        "GBCI common stock will be issued. Guaranty shareholders vote on the merger with Glacier. "
        "Glacier common stock is listed. The Guaranty board approved it. Glacier shareholders vote. "
    ) * 12
    parties = find_parties(text, "GUARANTY BANCSHARES INC /TX/")
    assert "GBCI" not in parties.filer + parties.counterparty
