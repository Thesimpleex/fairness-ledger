"""Descriptive analyses of the extracted dataset.

Four questions, all descriptive and none causal:

* how far apart are two advisors' discount rates and terminal growth rates when they value
  the same target in the same proxy (:func:`bank_disagreement`);
* how often do exit-multiple DCFs imply perpetual growth above a nominal-growth bound
  (:func:`implied_growth_check`);
* how do disclosed discount rates and terminal growth move with the ten-year Treasury yield
  (:func:`market_practice`);
* where does a cash offer lie relative to the value ranges in the advisors' opinions
  (:func:`offer_vs_ranges`).

Unit of observation: ``(filing, advisor, subject)`` for the first two, the deal for the others.
"""

from __future__ import annotations

import math
from itertools import combinations
from typing import Any

import numpy as np
import pandas as pd

from .gold import wilson_interval
from .market import yield_on
from .versions import current_proxy, proxies_of

NOMINAL_GROWTH_BOUND_PCT = 4.0
FINANCIAL_SIC = tuple(str(s) for s in range(60, 68))
UNNAMED = {"unattributed", "joint"}


def midpoints(frame: pd.DataFrame) -> pd.Series:
    """Midpoint of each fact's range (equal to the value for a point)."""
    return (frame["low"] + frame["high"]) / 2.0


def _target_dcf(facts: pd.DataFrame, field: str) -> pd.DataFrame:
    sel = (
        (facts["field"] == field)
        & (facts["subject"] == "target")
        & (facts["analysis"] == "dcf")
        & ~facts["advisor"].isin(UNNAMED)
    )
    out = facts.loc[sel].copy()
    out["mid"] = midpoints(out)
    return out


def advisor_values(facts: pd.DataFrame, field: str, single_only: bool = False) -> pd.DataFrame:
    """One value per (deal, advisor): the median midpoint of the advisor's target DCF facts.

    With ``single_only`` only advisors that state exactly one such range in the deal are
    kept, which removes ambiguity about scenarios and repeated statements. The column
    ``proxies`` names the proxies of the deal that state the ranges (see
    :func:`fairness_ledger.versions.proxies_of`).
    """
    sub = _target_dcf(facts, field)
    if single_only and not sub.empty:
        sub = sub.drop_duplicates(["deal_id", "advisor", "low", "high"])
        size = sub.groupby(["deal_id", "advisor"])["mid"].transform("size")
        sub = sub[size == 1]
    if sub.empty:
        return pd.DataFrame(columns=["deal_id", "advisor", "value", "proxies"])
    sub["proxies"] = proxies_of(sub)
    return (
        sub.groupby(["deal_id", "advisor"])
        .agg(value=("mid", "median"), proxies=("proxies", lambda sets: frozenset().union(*sets)))
        .reset_index()
    )


def pairwise_differences(values: pd.DataFrame) -> pd.DataFrame:
    """Absolute differences between advisors within a deal (one row per advisor pair).

    With a column ``proxies`` (see :func:`advisor_values`) two advisors are compared only if one
    proxy states ranges of both: a deal can have a second proxy with another bank.
    """
    rows: list[dict[str, Any]] = []
    for deal_id, group in values.groupby("deal_id"):
        if len(group) < 2:
            continue
        for (_, a), (_, b) in combinations(group.iterrows(), 2):
            if "proxies" in group and a["proxies"].isdisjoint(b["proxies"]):
                continue
            rows.append(
                {
                    "deal_id": deal_id,
                    "advisor_a": a["advisor"],
                    "advisor_b": b["advisor"],
                    "value_a": a["value"],
                    "value_b": b["value"],
                    "abs_diff": abs(a["value"] - b["value"]),
                }
            )
    return pd.DataFrame(
        rows, columns=["deal_id", "advisor_a", "advisor_b", "value_a", "value_b", "abs_diff"]
    )


def _cluster_bootstrap_median(pairs: pd.DataFrame, draws: int, seed: int) -> tuple[float, float]:
    deals = pairs["deal_id"].unique()
    by_deal = {d: g["abs_diff"].to_numpy() for d, g in pairs.groupby("deal_id")}
    rng = np.random.default_rng(seed)
    meds = np.empty(draws)
    for i in range(draws):
        pick = rng.choice(deals, size=len(deals), replace=True)
        meds[i] = np.median(np.concatenate([by_deal[d] for d in pick]))
    return float(np.quantile(meds, 0.025)), float(np.quantile(meds, 0.975))


def bank_disagreement(
    facts: pd.DataFrame, draws: int = 2000, seed: int = 0, single_only: bool = False
) -> dict[str, Any]:
    """Differences between the target-DCF midpoints of two advisors in the same proxy."""
    result: dict[str, Any] = {}
    for field, label in (
        ("discount_rate", "discount_rate"),
        ("terminal_growth", "terminal_growth"),
    ):
        values = advisor_values(facts, field, single_only)
        pairs = pairwise_differences(values)
        if pairs.empty:
            result[label] = {"n_pairs": 0, "n_deals": 0}
            continue
        d = pairs["abs_diff"].to_numpy()
        lo, hi = _cluster_bootstrap_median(pairs, draws, seed)
        result[label] = {
            "n_pairs": len(pairs),
            "n_deals": int(pairs["deal_id"].nunique()),
            "median_pp": float(np.median(d)),
            "median_ci_95": [lo, hi],
            "p25_pp": float(np.quantile(d, 0.25)),
            "p75_pp": float(np.quantile(d, 0.75)),
            "mean_pp": float(d.mean()),
            "share_ge_1pp": float((d >= 1.0).mean()),
            "share_ge_2pp": float((d >= 2.0).mean()),
            "max_pp": float(d.max()),
        }
        result[label]["_pairs"] = pairs
    return result


def implied_growth_check(
    facts: pd.DataFrame, bounds: tuple[float, ...] = (3.0, 4.0, 5.0, 6.0), window: int = 6000
) -> dict[str, Any]:
    """Share of exit-multiple DCFs whose implied perpetuity growth exceeds a bound.

    An analysis unit is ``(deal, advisor, subject)`` with at least one exit-multiple fact in a
    DCF; a deal with an amended proxy counts once. The unit is *covered* if an implied-growth
    fact of the same filing, advisor and valued company lies within ``window`` characters of one
    of its exit-multiple facts. Shares are computed only over covered units; coverage itself is
    reported, and how the covered units are distributed over advisors and valued companies. The
    coverage is a lower bound for disclosure, because the extraction misses some statements.
    """
    exits = facts[
        (facts["field"] == "exit_multiple")
        & (facts["analysis"] == "dcf")
        & ~facts["advisor"].isin(UNNAMED)
    ]
    implied = facts[facts["field"] == "implied_growth"]
    units: list[dict[str, Any]] = []
    for (deal_id, advisor, subject), group in exits.groupby(["deal_id", "advisor", "subject"]):
        near = implied[
            (implied["deal_id"] == deal_id)
            & (implied["advisor"] == advisor)
            & (implied["subject"] == subject)
        ]
        places = group.groupby("accession")["span_start"].agg(list).to_dict()
        close = [
            any(abs(position - start) <= window for position in places.get(accession, ()))
            for accession, start in zip(near["accession"], near["span_start"], strict=True)
        ]
        hit = near[close]
        units.append(
            {
                "deal_id": deal_id,
                "advisor": advisor,
                "subject": subject,
                "covered": not hit.empty,
                "implied_high": float(hit["high"].max()) if not hit.empty else math.nan,
                "implied_mid": float(midpoints(hit).median()) if not hit.empty else math.nan,
            }
        )
    frame = pd.DataFrame(
        units,
        columns=[
            "deal_id",
            "advisor",
            "subject",
            "covered",
            "implied_high",
            "implied_mid",
        ],
    )
    covered = frame[frame["covered"].astype(bool)]
    n, k = len(frame), len(covered)
    lo, hi = wilson_interval(k, n)
    result: dict[str, Any] = {
        "n_exit_multiple_dcfs": n,
        "n_with_disclosed_implied_growth": k,
        "coverage": k / n if n else math.nan,
        "coverage_ci_95": [lo, hi],
        "implied_growth_median_high_pct": float(covered["implied_high"].median())
        if k
        else math.nan,
        "bounds": {},
    }
    for bound in bounds:
        above_high = int((covered["implied_high"] > bound).sum())
        above_mid = int((covered["implied_mid"] > bound).sum())
        h_lo, h_hi = wilson_interval(above_high, k)
        m_lo, m_hi = wilson_interval(above_mid, k)
        result["bounds"][f"{bound:g}"] = {
            "n_covered": k,
            "high_end_above": above_high,
            "high_end_share": above_high / k if k else math.nan,
            "high_end_ci_95": [h_lo, h_hi],
            "midpoint_above": above_mid,
            "midpoint_share": above_mid / k if k else math.nan,
            "midpoint_ci_95": [m_lo, m_hi],
        }
    result["covered_by_advisor"] = _counts(covered["advisor"])
    result["covered_by_subject"] = _counts(covered["subject"])
    result["_units"] = frame
    return result


def disclosure_note(implied: dict[str, Any]) -> str:
    """Who states the implied growth rates that :func:`implied_growth_check` found."""
    by_advisor: dict[str, int] = implied["covered_by_advisor"]
    advisor = max(by_advisor, key=lambda name: by_advisor[name])  # results.json sorts by name
    n = by_advisor[advisor]
    total = implied["n_with_disclosed_implied_growth"]
    other = total - implied["covered_by_subject"].get("target", 0)
    return f"{n} of the {total} rates are by {advisor}, and {other} are not about the target."


def _counts(column: pd.Series) -> dict[str, int]:
    return {str(k): int(v) for k, v in column.value_counts().items()}


def deal_level_rates(facts: pd.DataFrame, yields: pd.Series) -> pd.DataFrame:
    """One row per deal: median target-DCF discount and growth midpoints, yield at filing date."""
    disc = _target_dcf(facts, "discount_rate").groupby("deal_id")["mid"].median().rename("discount")
    growth = (
        _target_dcf(facts, "terminal_growth").groupby("deal_id")["mid"].median().rename("growth")
    )
    meta = (
        facts.sort_values("filing_date")
        .groupby("deal_id")[["filing_date", "year", "sic", "company"]]
        .first()
    )
    frame = meta.join(disc, how="inner").join(growth, how="left").reset_index()
    frame["y10"] = yield_on(yields, frame["filing_date"])
    frame["sic2"] = frame["sic"].astype(str).str[:2]
    frame["financial"] = frame["sic2"].isin(FINANCIAL_SIC)
    return frame.dropna(subset=["y10"])


PERIOD_SPLIT = 2022  # first year in which the ten-year yield rose above its range of 2012-2021


def _slope(frame: pd.DataFrame, y: str, fixed_effects: bool) -> float:
    if frame.empty:
        return math.nan
    x = frame["y10"].to_numpy(dtype=float)
    v = frame[y].to_numpy(dtype=float)
    if fixed_effects:
        key = frame["sic2"].to_numpy()
        x = x - pd.Series(x).groupby(key).transform("mean").to_numpy()
        v = v - pd.Series(v).groupby(key).transform("mean").to_numpy()
    else:
        x, v = x - x.mean(), v - v.mean()
    denom = float((x * x).sum())
    return float((x * v).sum() / denom) if denom > 0 else math.nan


def r_squared(frame: pd.DataFrame, y: str) -> float:
    """Share of the variance of ``y`` that a straight line in the Treasury yield explains."""
    if frame["y10"].nunique() < 2 or frame[y].nunique() < 2:
        return math.nan
    return float(np.corrcoef(frame["y10"], frame[y])[0, 1] ** 2)


def block_bootstrap_slope(
    frame: pd.DataFrame, y: str, fixed_effects: bool, draws: int = 2000, seed: int = 0
) -> tuple[float, float]:
    """Percentile interval of the slope under a bootstrap that resamples filing years.

    Both ends are NaN if no slope can be computed, for example with one deal.
    """
    if math.isnan(_slope(frame, y, fixed_effects)):
        return math.nan, math.nan
    years = sorted(frame["year"].unique())
    by_year = {yr: frame[frame["year"] == yr] for yr in years}
    rng = np.random.default_rng(seed)
    slopes: list[float] = []
    for _ in range(draws):
        pick = rng.choice(years, size=len(years), replace=True)
        sample = pd.concat([by_year[yr] for yr in pick], ignore_index=True)
        s = _slope(sample, y, fixed_effects)
        if not math.isnan(s):
            slopes.append(s)
    return float(np.quantile(slopes, 0.025)), float(np.quantile(slopes, 0.975))


def market_practice(
    facts: pd.DataFrame, yields: pd.Series, draws: int = 2000, seed: int = 0
) -> dict[str, Any]:
    """Discount rate and terminal growth midpoints by year, and descriptive pass-through."""
    frame = deal_level_rates(facts, yields)
    industrial = frame[~frame["financial"]]
    by_year = (
        industrial.groupby("year")
        .agg(
            n=("discount", "size"),
            discount_median=("discount", "median"),
            discount_q25=("discount", lambda s: s.quantile(0.25)),
            discount_q75=("discount", lambda s: s.quantile(0.75)),
            growth_median=("growth", "median"),
            growth_n=("growth", "count"),
            y10_mean=("y10", "mean"),
        )
        .reset_index()
    )
    out: dict[str, Any] = {
        "n_deals": len(industrial),
        "n_deals_with_growth": int(industrial["growth"].notna().sum()),
        "financials_excluded": int(frame["financial"].sum()),
        "pass_through": {},
    }
    for label, fe in (("pooled", False), ("sic2_fixed_effects", True)):
        sub = (
            industrial
            if not fe
            else industrial[industrial.groupby("sic2")["sic2"].transform("size") > 1]
        )
        slope = _slope(sub, "discount", fe)
        lo, hi = block_bootstrap_slope(sub, "discount", fe, draws, seed)
        out["pass_through"][label] = {
            "n": len(sub),
            "slope_pp_per_pp": slope,
            "ci_95_year_block_bootstrap": [lo, hi],
        }
    out["pass_through"]["pooled"]["r_squared"] = r_squared(industrial, "discount")
    early = industrial["year"] < PERIOD_SPLIT
    out["pass_through"]["by_period"] = {
        label: {"n": len(part), "slope_pp_per_pp": _slope(part, "discount", False)}
        for label, part in (("before_2022", industrial[early]), ("from_2022", industrial[~early]))
        if len(part)
    }
    growth = industrial.dropna(subset=["growth"])
    if len(growth) > 30:
        slope = _slope(growth, "growth", False)
        lo, hi = block_bootstrap_slope(growth, "growth", False, draws, seed)
        out["growth_pass_through"] = {
            "n": len(growth),
            "slope_pp_per_pp": slope,
            "ci_95_year_block_bootstrap": [lo, hi],
        }
    out["_by_year"] = by_year
    out["_deals"] = frame
    return out


RANGE_ANALYSES = ("dcf", "comps", "precedents")
POSITIONS = ("below", "inside", "above")


def offer_positions(facts: pd.DataFrame) -> pd.DataFrame:
    """One row per deal and analysis type: the cash offer against the advisors' value range.

    Offer and ranges come from the current proxy of the deal. Included are deals with exactly
    one cash offer price and at least one per-share range for the target from the opinion
    section, attributed to a named advisor. Point values are left
    out, equal ranges of one advisor count once. If a deal has several ranges of one analysis
    type (two advisors, two sets of projections), its range runs from the median lower end to
    the median upper end.
    """
    facts = current_proxy(facts)
    offers = facts[facts["field"] == "offer_price"].drop_duplicates(["deal_id", "low"])
    single = offers.groupby("deal_id")["low"].agg(["size", "first"])
    price = single.loc[single["size"] == 1, "first"].rename("offer")
    ranges = facts[
        (facts["field"] == "value_per_share")
        & (facts["subject"] == "target")
        & (facts["region"] == "opinion")
        & facts["analysis"].isin(RANGE_ANALYSES)
        & (facts["advisor"] != "unattributed")
        & (facts["low"] < facts["high"])
    ].drop_duplicates(["deal_id", "analysis", "advisor", "low", "high"])
    grouped = (
        ranges.groupby(["deal_id", "analysis"])
        .agg(low=("low", "median"), high=("high", "median"), n_ranges=("low", "size"))
        .reset_index()
    )
    out = grouped.merge(price, left_on="deal_id", right_index=True, how="inner")
    out["position"] = np.select(
        [out["offer"] < out["low"], out["offer"] > out["high"]], ["below", "above"], "inside"
    )
    out["to_midpoint"] = out["offer"] / ((out["low"] + out["high"]) / 2.0) - 1.0
    return out.reset_index(drop=True)


def _position_shares(frame: pd.DataFrame, draws: int, seed: int) -> dict[str, Any]:
    n = len(frame)
    out: dict[str, Any] = {"n_deals": n}
    if n == 0:
        return out
    codes = frame["position"].to_numpy()
    gaps = frame["to_midpoint"].to_numpy(dtype=float)
    picks = np.random.default_rng(seed).integers(0, n, size=(draws, n))
    for name in POSITIONS:
        hit = codes == name
        lo, hi = np.quantile(hit[picks].mean(axis=1), [0.025, 0.975])
        out[name] = {
            "n": int(hit.sum()),
            "share": float(hit.mean()),
            "ci_95": [float(lo), float(hi)],
        }
    lo, hi = np.quantile(np.median(gaps[picks], axis=1), [0.025, 0.975])
    out["median_offer_to_midpoint_pct"] = float(100 * np.median(gaps))
    out["median_offer_to_midpoint_ci_95"] = [float(100 * lo), float(100 * hi)]
    return out


def offer_vs_ranges(facts: pd.DataFrame, draws: int = 2000, seed: int = 0) -> dict[str, Any]:
    """Share of deals whose cash offer lies below, inside or above the advisors' range.

    Deals are counted once per analysis type (see :func:`offer_positions`); intervals come from
    a bootstrap that resamples deals. ``single_range`` repeats the count for deals that state
    exactly one range of the type, ``all_three`` for deals with a range of every type. The
    shares describe disclosed opinions of completed proxies: an advisor that could not give a
    fairness opinion does not appear in the data.
    """
    offers = current_proxy(facts[facts["field"] == "offer_price"])
    per_deal = offers.groupby("deal_id")["low"].nunique()
    frame = offer_positions(facts)
    counts = frame.groupby("deal_id")["analysis"].nunique()
    complete = frame[frame["deal_id"].isin(counts.index[counts == len(RANGE_ANALYSES)])]
    result: dict[str, Any] = {
        "n_deals_with_cash_offer": len(per_deal),
        "n_deals_with_several_offers_excluded": int((per_deal > 1).sum()),
        "n_deals": int(frame["deal_id"].nunique()),
        "by_analysis": {},
        "single_range": {},
        "all_three": {},
    }
    for code in RANGE_ANALYSES:
        sub = frame[frame["analysis"] == code]
        result["by_analysis"][code] = _position_shares(sub, draws, seed)
        result["single_range"][code] = _position_shares(sub[sub["n_ranges"] == 1], draws, seed)
        result["all_three"][code] = _position_shares(
            complete[complete["analysis"] == code], draws, seed
        )
    result["_deals"] = frame
    return result


def strip_private(obj: Any) -> Any:
    """Copy of a result tree without the DataFrames stored under ``_``-prefixed keys."""
    if isinstance(obj, dict):
        return {k: strip_private(v) for k, v in obj.items() if not str(k).startswith("_")}
    if isinstance(obj, list):
        return [strip_private(v) for v in obj]
    if isinstance(obj, float) and math.isnan(obj):
        return None
    return obj
