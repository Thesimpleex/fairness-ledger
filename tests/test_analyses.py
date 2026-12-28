from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from fairness_ledger.analyses import (
    advisor_values,
    bank_disagreement,
    block_bootstrap_slope,
    disclosure_note,
    implied_growth_check,
    market_practice,
    offer_positions,
    offer_vs_ranges,
    pairwise_differences,
    strip_private,
)
from fairness_ledger.market import load_dgs10, yield_on


def fact(deal, field, low, high, advisor="Lazard", subject="target", analysis="dcf", **kw):
    row = {
        "deal_id": deal,
        "accession": deal,
        "field": field,
        "low": low,
        "high": high,
        "advisor": advisor,
        "subject": subject,
        "analysis": analysis,
        "span_start": 1000,
        "filing_date": "2019-06-01",
        "year": 2019,
        "sic": "3560",
        "company": deal,
    }
    row.update(kw)
    return row


def test_bank_disagreement_pairs_advisors_within_a_deal():
    facts = pd.DataFrame(
        [
            fact("d1", "discount_rate", 8.0, 10.0, advisor="Lazard"),  # midpoint 9
            fact("d1", "discount_rate", 10.0, 12.0, advisor="Evercore"),  # midpoint 11
            fact("d1", "discount_rate", 9.0, 9.0, advisor="Evercore", span_start=2000),  # median 10
            fact("d2", "discount_rate", 7.0, 7.0, advisor="Lazard"),
            fact("d2", "discount_rate", 7.5, 7.5, advisor="unattributed"),  # excluded
            fact("d3", "discount_rate", 6.0, 8.0, advisor="Lazard", subject="acquirer"),  # excluded
        ]
    )
    values = advisor_values(facts, "discount_rate")
    assert len(values) == 3
    pairs = pairwise_differences(values)
    assert len(pairs) == 1
    assert pairs["abs_diff"].iloc[0] == pytest.approx(1.0)
    result = bank_disagreement(facts, draws=50, seed=1)
    assert result["discount_rate"]["n_pairs"] == 1
    assert result["terminal_growth"]["n_pairs"] == 0


def test_two_banks_are_compared_only_if_one_proxy_states_both():
    def rate(advisor, accession, day, cik="1", current=True):
        kw = {"accession": accession, "filing_date": day, "cik": cik, "current": current}
        return fact("d", "discount_rate", 8.0, 10.0, advisor=advisor, **kw)

    def pairs(*rows):
        return len(pairwise_differences(advisor_values(pd.DataFrame(rows), "discount_rate")))

    first = rate("Lazard", "a", "2020-01-02", current=False)
    assert pairs(first, rate("UBS", "b", "2020-05-02")) == 0  # a new proxy with another bank
    assert pairs(rate("Lazard", "a", "2020-01-02"), rate("UBS", "b", "2020-05-02")) == 1  # repeated
    assert pairs(first, rate("UBS", "a", "2020-01-02", current=False)) == 1
    copy = rate("UBS", "b", "2020-01-05", cik="2", current=False)  # other party of a joint proxy
    assert pairs(first, copy) == 1
    assert pairs(first, {**copy, "cik": "1"}) == 0  # the same company: an amended proxy


def exit_dcf(accession, advisor, implied_high=None):
    rows = [fact(accession, "exit_multiple", 8.0, 10.0, advisor=advisor)]
    if implied_high is not None:
        rows.append(
            fact(accession, "implied_growth", 1.0, implied_high, advisor=advisor, span_start=1500)
        )
    return rows


def test_implied_growth_coverage_and_bound_shares():
    rows = []
    rows += exit_dcf("a1", "Lazard", 3.0)
    rows += exit_dcf("a2", "Lazard", 5.0)
    rows += exit_dcf("a3", "Lazard", 7.5)
    rows += exit_dcf("a4", "Lazard")  # no implied growth disclosed
    rows.append(fact("a5", "implied_growth", 2.0, 9.0, span_start=90_000))
    rows += exit_dcf("a5", "Lazard")  # implied growth too far away to be paired
    result = implied_growth_check(pd.DataFrame(rows), bounds=(4.0,))
    assert result["n_exit_multiple_dcfs"] == 5
    assert result["n_with_disclosed_implied_growth"] == 3
    assert result["coverage"] == pytest.approx(0.6)
    bound = result["bounds"]["4"]
    assert bound["high_end_above"] == 2
    assert bound["high_end_share"] == pytest.approx(2 / 3)
    lo, hi = bound["high_end_ci_95"]
    assert lo < 2 / 3 < hi


def test_exit_multiple_dcf_of_an_amended_proxy_counts_once():
    first = exit_dcf("a1", "Lazard")
    second = [{**r, "accession": "a2"} for r in exit_dcf("a1", "Lazard", 5.0)]
    result = implied_growth_check(pd.DataFrame(first + second))
    assert result["n_exit_multiple_dcfs"] == 1
    assert result["n_with_disclosed_implied_growth"] == 1
    apart = [{**r, "accession": "a3"} for r in second if r["field"] == "implied_growth"]
    result = implied_growth_check(pd.DataFrame(first + apart))  # positions of two filings
    assert result["n_with_disclosed_implied_growth"] == 0


def test_implied_growth_of_another_company_does_not_cover_a_unit():
    rows = exit_dcf("a1", "Lazard")
    rows += [fact("a1", "implied_growth", 1.0, 5.0, subject="acquirer", span_start=1500)]
    rows += [{**r, "subject": "acquirer"} for r in exit_dcf("a1", "Lazard")]
    result = implied_growth_check(pd.DataFrame(rows))
    assert result["n_exit_multiple_dcfs"] == 2
    assert result["covered_by_subject"] == {"acquirer": 1}


def test_implied_growth_counts_covered_units_by_advisor_and_company():
    rows = exit_dcf("a1", "Lazard", 3.0) + exit_dcf("a2", "Lazard", 5.0)
    rows += exit_dcf("a3", "UBS", 7.5) + exit_dcf("a4", "UBS")  # the last discloses nothing
    rows += [{**r, "subject": "acquirer"} for r in exit_dcf("a5", "UBS", 2.0)]
    result = implied_growth_check(pd.DataFrame(rows))
    assert result["covered_by_advisor"] == {"Lazard": 2, "UBS": 2}
    assert result["covered_by_subject"] == {"target": 3, "acquirer": 1}
    text = "2 of the 4 rates are by Lazard, and 1 are not about the target."
    assert disclosure_note(result) == text
    by_name = {"Barclays": 1, "Lazard": 3}  # order of docs/results.json
    assert disclosure_note({**result, "covered_by_advisor": by_name}).startswith("3 of the 4")


def test_slope_by_period_and_r_squared():
    # rates on the line 8 + 0.5 y up to 2021 and 4 + 2 y from 2022
    points = [(2020, 1.0), (2021, 2.0), (2021, 3.0), (2022, 3.0), (2023, 4.0), (2024, 5.0)]
    y10 = pd.Series({pd.Timestamp(year, 1, 1 + i): y for i, (year, y) in enumerate(points)})
    rows = []
    for (day, y), (year, _) in zip(y10.items(), points, strict=True):
        rate = 8 + 0.5 * y if year < 2022 else 4 + 2 * y
        filed = day.strftime("%Y-%m-%d")
        rows.append(
            fact(filed, "discount_rate", rate, rate, filing_date=filed, year=year, sic="3500")
        )
    result = market_practice(pd.DataFrame(rows), y10, draws=20)["pass_through"]
    assert result["by_period"]["before_2022"] == {"n": 3, "slope_pp_per_pp": pytest.approx(0.5)}
    assert result["by_period"]["from_2022"] == {"n": 3, "slope_pp_per_pp": pytest.approx(2.0)}
    x = np.array([y for _, y in points])
    v = np.array([8.5, 9.0, 9.5, 10.0, 12.0, 14.0])
    residual = v - np.polyval(np.polyfit(x, v, 1), x)
    explained = 1 - (residual**2).sum() / ((v - v.mean()) ** 2).sum()
    assert result["pooled"]["r_squared"] == pytest.approx(explained)


def test_market_practice_recovers_a_known_slope(tmp_path):
    rng = np.random.default_rng(3)
    dates = pd.date_range("2012-01-02", "2021-12-31", freq="D")
    y10 = pd.Series(1.5 + 0.5 * np.sin(np.arange(len(dates)) / 400.0) + 1.0, index=dates)
    rows = []
    for i in range(160):
        filed = dates[int(rng.integers(0, len(dates)))]
        base = float(y10.loc[filed])
        rate = 6.0 + 1.0 * base + rng.normal(0, 0.2)
        rows.append(
            fact(
                f"m{i}",
                "discount_rate",
                rate - 0.5,
                rate + 0.5,
                filing_date=filed.strftime("%Y-%m-%d"),
                year=filed.year,
                sic=str(3500 + i % 7),
            )
        )
        rows.append(
            fact(
                f"m{i}",
                "terminal_growth",
                2.0,
                3.0,
                filing_date=filed.strftime("%Y-%m-%d"),
                year=filed.year,
                sic=str(3500 + i % 7),
            )
        )
    rows.append(fact("bank", "discount_rate", 9.0, 11.0, sic="6022"))
    result = market_practice(pd.DataFrame(rows), y10, draws=200, seed=0)
    pooled = result["pass_through"]["pooled"]
    assert pooled["slope_pp_per_pp"] == pytest.approx(1.0, abs=0.15)
    assert result["financials_excluded"] == 1
    assert result["n_deals"] == 160
    lo, hi = pooled["ci_95_year_block_bootstrap"]
    assert lo <= pooled["slope_pp_per_pp"] <= hi
    assert set(result["_by_year"]["year"]) <= set(range(2012, 2022))


def test_block_bootstrap_resamples_years():
    frame = pd.DataFrame(
        {
            "year": np.repeat([2015, 2016, 2017, 2018], 10),
            "y10": np.tile(np.linspace(1, 3, 10), 4),
            "discount": np.tile(np.linspace(1, 3, 10), 4) * 2.0,
            "sic2": "35",
        }
    )
    lo, hi = block_bootstrap_slope(frame, "discount", False, draws=100, seed=0)
    assert lo == pytest.approx(2.0) and hi == pytest.approx(2.0)


def test_yield_lookup_uses_last_observation_on_or_before(tmp_path):
    path = tmp_path / "dgs10.csv"
    path.write_text(
        "date,dgs10\n2020-01-02,1.8\n2020-01-03,1.9\n2020-01-06,2.0\n", encoding="utf-8"
    )
    series = load_dgs10(path)
    got = yield_on(series, pd.Series(["2020-01-01", "2020-01-04", "2020-01-06", "2020-02-01"]))
    assert math.isnan(got[0])
    assert list(got[1:]) == [1.9, 2.0, 2.0]


def test_strip_private_removes_frames_and_nan():
    tree = {"a": 1.0, "_f": pd.DataFrame(), "b": {"c": math.nan, "_g": 3}, "d": [{"_h": 1, "e": 2}]}
    assert strip_private(tree) == {"a": 1.0, "b": {"c": None}, "d": [{"e": 2}]}


def offer_case(deal, offer, *ranges):
    rows = [fact(deal, "offer_price", offer, offer, advisor="", subject="", analysis="")]
    for analysis, low, high, *advisor in ranges:
        rows.append(
            fact(
                deal,
                "value_per_share",
                low,
                high,
                analysis=analysis,
                advisor=(advisor or ["Lazard"])[0],
            )
        )
    return [{**r, "region": "opinion"} for r in rows]


def test_offer_against_the_range_of_each_analysis():
    rows = [
        *offer_case("below", 10.0, ("dcf", 12.0, 15.0), ("comps", 9.0, 11.0)),
        *offer_case("edge", 12.0, ("dcf", 12.0, 15.0)),
        # two advisors: medians 11 and 14, so 14.5 lies above although one range contains it
        *offer_case("two", 14.5, ("dcf", 10.0, 13.0), ("dcf", 12.0, 15.0, "Evercore")),
        # the same range stated again counts once
        *offer_case("again", 9.0, ("precedents", 8.0, 10.0), ("precedents", 8.0, 10.0)),
        # no single offer, a point value, an unnamed advisor
        *offer_case("raised", 20.0, ("dcf", 18.0, 22.0)),
        *offer_case("raised", 21.0),
        *offer_case("point", 20.0, ("dcf", 18.0, 18.0)),
        *offer_case("unnamed", 20.0, ("dcf", 18.0, 22.0, "unattributed")),
    ]
    facts = pd.DataFrame(rows)
    table = offer_positions(facts).set_index(["deal_id", "analysis"])["position"].to_dict()
    assert table == {
        ("below", "dcf"): "below",
        ("below", "comps"): "inside",
        ("edge", "dcf"): "inside",
        ("two", "dcf"): "above",
        ("again", "precedents"): "inside",
    }
    result = offer_vs_ranges(facts, draws=200, seed=1)
    assert result["n_deals_with_cash_offer"] == 7
    assert result["n_deals_with_several_offers_excluded"] == 1
    dcf = result["by_analysis"]["dcf"]
    assert dcf["n_deals"] == 3
    assert [dcf[k]["n"] for k in ("below", "inside", "above")] == [1, 1, 1]
    assert result["single_range"]["dcf"]["n_deals"] == 2
    assert result["all_three"]["dcf"]["n_deals"] == 0


def test_offer_shares_and_intervals_against_a_plain_loop():
    rng = np.random.default_rng(5)
    rows = []
    for i in range(60):
        low = float(rng.uniform(8, 12))
        rows += offer_case(f"d{i}", float(rng.uniform(7, 16)), ("dcf", low, low + 3.0))
    facts = pd.DataFrame(rows)
    result = offer_vs_ranges(facts, draws=3000, seed=2)["by_analysis"]["dcf"]
    inside = []
    for deal in facts["deal_id"].unique():
        sub = facts[facts["deal_id"] == deal]
        offer = sub.loc[sub["field"] == "offer_price", "low"].iloc[0]
        value = sub[sub["field"] == "value_per_share"].iloc[0]
        inside.append(value["low"] <= offer <= value["high"])
    assert result["inside"]["n"] == sum(inside)
    shares = sorted(np.mean(rng.choice(inside, size=60)) for _ in range(3000))
    assert result["inside"]["ci_95"][0] == pytest.approx(shares[75], abs=0.03)
    assert result["inside"]["ci_95"][1] == pytest.approx(shares[2924], abs=0.03)
    assert sum(result[k]["share"] for k in ("below", "inside", "above")) == pytest.approx(1.0)


@pytest.mark.parametrize("n", [0, 1, 2])
def test_small_selections_give_no_estimate_instead_of_an_error(tmp_path, n):
    path = tmp_path / "dgs10.csv"
    path.write_text("date,dgs10\n2019-01-02,2.0\n", encoding="utf-8")
    rows = [fact(f"d{i}", "discount_rate", 8 + i, 9 + i) for i in range(n)]
    facts = pd.DataFrame([*rows, fact("x", "discount_rate", 1, 2)]).iloc[:n]
    market = market_practice(facts, load_dgs10(path), draws=20)
    assert market["n_deals"] == n
    for model in ("pooled", "sic2_fixed_effects"):
        result = market["pass_through"][model]
        assert all(
            map(math.isnan, [result["slope_pp_per_pp"], *result["ci_95_year_block_bootstrap"]])
        )
    implied = implied_growth_check(facts)
    assert implied["n_with_disclosed_implied_growth"] == 0
