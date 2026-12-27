from __future__ import annotations

import pytest

from fairness_ledger.advisors import MentionIndex
from fairness_ledger.deal_terms import (
    find_fee_terms,
    find_offer_price,
    find_valuation_date,
    money_value,
    reparse_money,
)


def test_money_value_scales():
    assert money_value("1,250", "thousand", "usd_million") == pytest.approx(1.25)
    assert money_value("2.5", "million", "usd_million") == 2.5
    assert money_value("1.2", "billion", "usd_million") == pytest.approx(1200.0)
    assert money_value("62.00", None, "usd") == 62.0
    assert reparse_money("$21.8 million, of which $4.5 million", "usd_million") == [21.8, 4.5]


def test_offer_price_needs_cash_consideration_and_repetition():
    text = (
        "each share will be converted into the right to receive $62.00 in cash, without interest. "
        "Stockholders will receive $62.00 in cash for each share. A break-up fee of $15.00 applies."
    )
    term = find_offer_price(text)
    assert term is not None and term.low == 62.0 and term.field == "offer_price"


def test_offer_price_is_skipped_for_mixed_consideration():
    text = (
        "right to receive $20.00 in cash and 0.776 of a share of Parent common stock. "
        "right to receive $20.00 in cash and 0.776 of a share of Parent common stock."
    )
    assert find_offer_price(text) is None


def test_fee_total_opinion_and_contingent():
    text = (
        "Evercore will receive an aggregate fee of approximately $21.8 million, of which "
        "$4.5 million became payable upon delivery of its opinion and $17.3 million is "
        "contingent upon the closing of the merger."
    )
    terms = find_fee_terms(text, MentionIndex.build(text))
    assert {t.field: t.low for t in terms} == {
        "fee_total": 21.8,
        "fee_opinion": 4.5,
        "fee_contingent": 17.3,
    }
    assert all(t.house == "Evercore" for t in terms)


def test_termination_fee_is_not_an_advisor_fee():
    text = "Goldman Sachs advised Parent. The Company must pay a termination fee of $120 million."
    assert find_fee_terms(text, MentionIndex.build(text)) == []


def test_valuation_date_in_both_notations():
    mdy = "discounted to present value as of September 30, 2022 at discount rates"
    dmy = "discounted to present value as of 30 September 2022 at discount rates"
    assert find_valuation_date(mdy, 60) == "2022-09-30"
    assert find_valuation_date(dmy, 60) == "2022-09-30"
    assert find_valuation_date("The meeting was held on May 3, 2021 to vote", 5) == ""


def fees(text):
    return sorted((t.field, t.low, t.house) for t in find_fee_terms(text, MentionIndex.build(text)))


@pytest.mark.parametrize(
    "text",
    [
        "At the election of the holder, each share is converted into the right to receive $110.00 in "
        "cash or 2.5011 shares of Parent common stock. ",
        "Each share is converted into the right to receive $11.45 in cash and one contingent value "
        "right. ",
        "Each share is converted into the right to receive 0.862 of a share of Parent common stock "
        "and $21.00 in cash. ",
    ],
)
def test_offer_price_needs_cash_and_nothing_else(text):
    assert find_offer_price(text * 3) is None


def test_prices_of_other_securities_in_a_share_exchange_are_no_offer():
    text = (
        "Each share of Acme common stock will be converted into the right to receive 0.762 newly "
        "issued shares of Globex common stock. Globex may redeem the Series D Preferred Stock for "
        "cash at a redemption price of $25.00 per share. The implied value was compared with the "
        "cash flows and the closing stock price of $18.10 per share. "
    )
    assert find_offer_price(text * 4) is None


def test_offer_price_survives_a_sentence_about_equity_awards():
    text = (
        "Each share will be converted into the right to receive $7.50 in cash. "
        "Each option will be converted into the right to receive the excess of $7.50 over its "
        "exercise price and each award into restricted stock units of Parent. "
        "Stockholders will receive $7.50 in cash for each share. "
    )
    term = find_offer_price(text)
    assert term is not None and term.low == 7.5


def test_a_blank_check_merger_has_no_offer_price():
    text = "Holders may redeem their shares for $10.00 in cash from the trust account. " * 20
    assert find_offer_price(text) is None


def test_transaction_fee_payable_only_at_closing_is_the_total_fee():
    text = (
        "The Company agreed to pay Goldman Sachs a transaction fee of approximately $29 million, "
        "all of which is contingent upon consummation of the merger."
    )
    assert fees(text) == [("fee_total", 29.0, "Goldman Sachs")]


def test_part_paid_at_announcement_is_not_contingent():
    text = (
        "The Company agreed to pay Goldman Sachs a transaction fee of $39.6 million, $5.0 million "
        "of which became payable at announcement of the merger, and the remainder of which is "
        "contingent upon consummation of the merger."
    )
    assert fees(text) == [("fee_total", 39.6, "Goldman Sachs")]


def test_an_amount_not_contingent_upon_closing():
    text = (
        "Lazard became entitled to receive (1) a transaction fee of $1.6 million contingent upon "
        "closing of the merger and (2) additional fees of $0.6 million not contingent upon closing."
    )
    assert fees(text) == [("fee_total", 1.6, "Lazard")]


def test_an_opinion_fee_that_is_the_only_fee_is_also_the_total():
    text = "Houlihan Lokey will receive a fee of $750,000 for rendering its opinion."
    assert fees(text) == [
        ("fee_opinion", 0.75, "Houlihan Lokey"),
        ("fee_total", 0.75, "Houlihan Lokey"),
    ]


def test_opinion_fee_next_to_an_additional_closing_fee():
    text = (
        "The Company agreed to pay Evercore a fee of $1.5 million upon delivery of its opinion and "
        "an additional fee of $16.4 million upon consummation of the merger."
    )
    assert fees(text) == [
        ("fee_contingent", 16.4, "Evercore"),
        ("fee_opinion", 1.5, "Evercore"),
    ]


def test_the_same_fee_of_two_advisors():
    text = (
        "Eaton agreed to pay each of Citi and Morgan Stanley a transaction fee of approximately "
        "$12 million, contingent upon the closing of the transaction."
    )
    assert fees(text) == [("fee_total", 12.0, "Citi"), ("fee_total", 12.0, "Morgan Stanley")]


@pytest.mark.parametrize(
    "text",
    [
        "During the two years prior to its opinion, Barclays received aggregate fees of "
        "approximately $12.6 million from the Company for investment banking services.",
        "The aggregate amount of fees that Barclays received from the Company for the services "
        "described above was approximately $12.6 million.",
        "Barclays will be reimbursed for the fees of its counsel, provided that fees in excess of "
        "$75,000 require consent.",
        "Jefferies acted as underwriter of the public offering and received an underwriting fee of "
        "$4 million.",
        "At signing, Barclays received a portion of the transaction fee equal to $83,333.",
    ],
)
def test_other_payments_to_an_advisor_are_not_fees_of_the_transaction(text):
    assert fees(text) == []


def test_a_fee_range_between_two_amounts():
    text = (
        "LionTree will be paid a fee for its services estimated to be between approximately $41 "
        "million and $42 million, contingent upon the consummation of the merger."
    )
    (term,) = find_fee_terms(text, MentionIndex.build(text))
    assert (term.field, term.low, term.high) == ("fee_total", 41.0, 42.0)
    assert (term.raw_low, term.raw_high) == ("41", "42")


def test_an_adjustment_of_the_fee_is_not_a_fee():
    text = (
        "The transaction fee of Goldman Sachs is subject to upward adjustment by approximately "
        "$11.5 million if none of the notes are redeemed."
    )
    assert fees(text) == []


def test_a_fee_not_to_exceed_an_amount_is_a_fee():
    text = (
        "Goldman Sachs will receive a transaction fee estimated to be an amount not to exceed "
        "approximately $14.3 million, all of which is payable upon the consummation of the merger."
    )
    assert fees(text) == [("fee_total", 14.3, "Goldman Sachs")]


def test_one_unit_and_cash_is_not_a_cash_offer():
    text = (
        "Each share of Acme common stock will be converted into the right to receive (i) one Globex "
        "Midstream Common Unit and (ii) an amount in cash. The cash portion of the "
        "consideration is approximately $2.05 per share in cash. "
    )
    assert find_offer_price(text * 3) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (  # the part that does not depend on closing
            "The Company has agreed to pay Lazard a fee of $16.3 million for its services, all but "
            "$1.5 million of which will become payable only if the merger is consummated.",
            [("fee_total", 16.3, "Lazard")],
        ),
        (
            "The Company has agreed to pay Lazard an aggregate fee of $3.0 million, of which "
            "opinion fees of $1.0 million have been paid and the remainder of which is payable "
            "contingent upon consummation of the merger.",
            [("fee_opinion", 1.0, "Lazard"), ("fee_total", 3.0, "Lazard")],
        ),
        (
            "For services rendered in connection with the delivery of its opinion, the Company has "
            "agreed to pay Lazard an aggregate fee of $1.8 million, $200,000 of which was payable "
            "upon the rendering of Lazard's opinion.",
            [("fee_opinion", 0.2, "Lazard"), ("fee_total", 1.8, "Lazard")],
        ),
        (
            "The Company paid Lazard an initial fee of $250,000 upon execution of its engagement "
            "letter and a fee of $1,250,000 (against which the initial fee was credited) upon "
            "Lazard's rendering its opinion.",
            [("fee_opinion", 1.25, "Lazard")],
        ),
        (
            "Lazard received an opinion fee. In addition, Lazard will be entitled to an additional "
            '$6,400,000, payable upon consummation of the merger (the "Success Fee").',
            [("fee_contingent", 6.4, "Lazard")],
        ),
        (
            "Acme will pay Lazard a fee of $6 million for its opinion, of which $1 million was "
            "payable upon the signing of the merger agreement and $5 million will be payable upon "
            "the closing of the merger.",
            [
                ("fee_contingent", 5.0, "Lazard"),
                ("fee_opinion", 6.0, "Lazard"),
                ("fee_total", 6.0, "Lazard"),
            ],
        ),
        (  # paid to a company that is no advisor
            "Lazard advised the committee. The Company agreed to pay Stone Bridge Capital LLC a "
            "transaction fee of $15.0 million if the merger is consummated.",
            [],
        ),
        (  # an earlier engagement
            "Lazard served as financial advisor in connection with the 2011 merger and received a "
            "fee of $225,000 for those services.",
            [],
        ),
    ],
)
def test_one_field_for_every_stated_amount(text, expected):
    assert fees(text) == expected


def test_the_example_of_a_holding_is_not_the_offer_price():
    text = (
        "Holders will receive $35.00 per share in cash, without interest. For example, if you own "
        "100 Shares, you will receive $3,500 in cash in exchange for your Shares. "
    )
    offer = find_offer_price(text * 3)
    assert offer is not None and offer.low == 35.0
    assert find_offer_price(text[text.index("For example") :] * 3) is None
