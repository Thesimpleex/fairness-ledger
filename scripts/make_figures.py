"""Render every exhibit into ``docs/figures`` (light and dark).

python scripts/make_figures.py [name ...]

Numbers in titles are computed from the same objects that ``scripts/run_analyses.py``
writes to ``docs/results.json``. Terminal pictures: ``scripts/make_screenshots.py``.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from run_analyses import compute

from fairness_ledger import figures, load
from fairness_ledger.analyses import NOMINAL_GROWTH_BOUND_PCT, disclosure_note
from fairness_ledger.market import load_dgs10
from fairness_ledger.viz import save_figure

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "figures"
ALL_FIELDS = (
    "discount_rate",
    "terminal_growth",
    "exit_multiple",
    "implied_growth",
    "implied_multiple",
    "value_per_share",
    "offer_price",
    "fee_total",
    "fee_opinion",
    "fee_contingent",
)
Build = Callable[[dict[str, str]], Any]


def exhibits(results: dict[str, Any], computed: dict[str, Any]) -> dict[str, Build]:
    corpus, analyses, gold = results["corpus"], results["analyses"], results["gold"]
    first, last = corpus["filing_years"]
    base = f"Source: {corpus['n_filings']:,} DEFM14A proxies filed {first} to {last} (SEC EDGAR)"
    pairs = analyses["bank_disagreement"]["discount_rate"]
    implied = analyses["implied_growth"]
    market = analyses["market_practice"]
    offers = analyses["offer_vs_ranges"]
    by_year = computed["market"]["_by_year"]
    year = by_year.set_index("year")
    bound = f"{NOMINAL_GROWTH_BOUND_PCT:g}"
    share = implied["bounds"][bound]["high_end_share"]
    scores = gold["holdout2"]
    low, high = 2021, 2023
    return {
        "disagreement": lambda p: figures.fig_disagreement(
            computed["disagreement"]["discount_rate"]["_pairs"],
            p,
            kicker="Advisors in the same proxy",
            title=(
                f"Two banks valuing the same company differ by a median {pairs['median_pp']:.2f} "
                "percentage points in discount rate, and by 1 point or more in "
                f"{100 * pairs['share_ge_1pp']:.0f}% of pairs"
            ),
            source=(
                f"{base}; {pairs['n_pairs']} advisor pairs in {pairs['n_deals']} deals; "
                "automatic extraction."
            ),
        ),
        "market-practice": lambda p: figures.fig_rates_by_year(
            by_year,
            p,
            kicker="Market practice over time",
            title=(
                f"Median discount rates rose from {year.loc[low, 'discount_median']:.1f}% in {low} "
                f"to {year.loc[high, 'discount_median']:.1f}% in {high}, while the ten-year yield "
                f"rose from {year.loc[low, 'y10_mean']:.1f}% to {year.loc[high, 'y10_mean']:.1f}%"
            ),
            source=(
                f"{base}; {market['n_deals']:,} non-financial deals with a target DCF.\n"
                "Ten-year Treasury yield on the filing date: FRED, series DGS10."
            ),
        ),
        "implied-growth": lambda p: figures.fig_implied_growth(
            computed["implied"]["_units"],
            NOMINAL_GROWTH_BOUND_PCT,
            p,
            kicker="Exit multiples and perpetual growth",
            title=(
                f"{100 * share:.0f}% of the implied growth rates found reach more than {bound}% a "
                f"year; one was found for {100 * implied['coverage']:.0f}% of the extracted "
                "exit-multiple DCFs"
            ),
            source=(
                f"{base}; {implied['n_with_disclosed_implied_growth']} of "
                f"{implied['n_exit_multiple_dcfs']:,} extracted exit-multiple DCFs.\n"
                f"The extraction misses some rates. {disclosure_note(implied)}"
            ),
        ),
        "offer-vs-ranges": lambda p: figures.fig_offer_vs_ranges(
            computed["offers"]["_deals"],
            p,
            kicker="Cash offers and the advisors' ranges",
            title=(
                "The cash offer lies inside the DCF range in "
                f"{100 * offers['by_analysis']['dcf']['inside']['share']:.0f}% of deals, but above "
                "the range from trading multiples in "
                f"{100 * offers['by_analysis']['comps']['above']['share']:.0f}%"
            ),
            source=(
                f"{base}; {offers['n_deals']:,} deals with one cash offer price and a range for the "
                "target.\nSeveral ranges of one type in a deal: median lower to median upper end. "
                "Automatic extraction."
            ),
        ),
        "extraction-quality": lambda p: figures.fig_gold_scores(
            gold["holdout2_version_0_1_0"],
            scores,
            p,
            kicker="Extraction quality",
            title=(
                f"On {scores['n_filings']} held-out filings, "
                f"{100 * scores['overall']['precision']:.1f}% of the extracted values are correct "
                f"and {100 * scores['overall']['recall']:.1f}% of the stated values are found"
            ),
            subtitle=(
                "Red: version 0.2.0. Grey: version 0.1.0 on the same filings. "
                "Thin line: 95% Wilson interval"
            ),
            source=(
                f"Source: {scores['n_filings']} filings not read during development, "
                f"{scores['n_gold']} values (by field in brackets) labelled by automated readers, "
                "not by a person.\nPrecision: share of extracted values that are correct; recall: "
                "share of stated values found. Version 0.1.0 read values per share\nof discounting "
                "analyses only, not from multiples, precedents or premiums."
            ),
            fields=ALL_FIELDS,
        ),
    }


def main() -> int:
    release = ROOT / "data" / "release"
    results = json.loads((ROOT / "docs" / "results.json").read_text(encoding="utf-8"))
    facts, filings = load(release), load(release, kind="filings")
    computed = compute(facts, filings, load_dgs10(release / "dgs10.csv"))
    builds = exhibits(results, computed)
    wanted = sys.argv[1:] or list(builds)
    if unknown := set(wanted) - set(builds):
        print(f"unknown exhibit {sorted(unknown)}; exhibits: {', '.join(builds)}", file=sys.stderr)
        return 2
    for name in wanted:
        save_figure(builds[name], OUT / name)
        print(f"docs/figures/{name}-light.png, -dark.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
