"""Trading symbol of the filing company, not of the other side."""

from __future__ import annotations

import pytest

from fairness_ledger.symbols import find_symbol

HEAD = (
    'Lakeland Bancorp, Inc. ("Lakeland") and Provident Financial Services, Inc. ("Provident") have '
    "entered into a merger agreement. Holders of Lakeland common stock will receive Provident common "
    "stock. Provident's board and Lakeland's board approved the merger. "
) * 6


def symbol(text: str, company: str = "LAKELAND BANCORP INC") -> str:
    found = find_symbol(HEAD + "\n" + text, company)
    if found is None:
        return ""
    assert (HEAD + "\n" + text)[found.start : found.end] == found.symbol
    assert found.symbol in found.snippet
    return found.symbol


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('Lakeland common stock is listed on the NASDAQ under the symbol "LBAI."', "LBAI"),
        ('Our common stock trades on the NASDAQ under the trading symbol "LBAI".', "LBAI"),
        (
            'Provident common stock is listed on the NYSE under the symbol "PFS," and Lakeland '
            'common stock is listed on the NASDAQ under the symbol "LBAI."',
            "LBAI",
        ),
        (
            "Provident common stock and Lakeland common stock are listed under the symbols "
            '"PFS" and "LBAI," respectively.',
            "LBAI",
        ),
        ('Provident common stock is listed on the NYSE under the symbol "PFS."', ""),
        ('Lakeland preferred stock is listed on the NYSE under the symbol "LBAI-A."', ""),
        (
            "After the merger the common stock of Lakeland will be listed on the NYSE under the "
            'symbol "NEWCO."',
            "",
        ),
    ],
)
def test_symbol_belongs_to_the_filing_company(text, expected):
    assert symbol(text) == expected


def test_other_side_of_the_same_text():
    text = (
        'Provident common stock is listed on the NYSE under the symbol "PFS," and Lakeland common '
        'stock is listed on the NASDAQ under the symbol "LBAI."'
    )
    assert symbol(text, "PROVIDENT FINANCIAL SERVICES INC") == "PFS"


def test_units_shares_and_warrants_of_one_company():
    text = (
        "Lakeland's units, common stock and warrants are listed under the symbols "
        '"LBAIU," "LBAI" and "LBAIW," respectively.'
    )
    assert symbol(text) == "LBAI"


def test_contradicting_statements_give_no_symbol():
    text = (
        'Lakeland common stock trades under the symbol "LBAI."\n'
        'Lakeland common stock trades under the symbol "LKLD."'
    )
    assert symbol(text) == ""
