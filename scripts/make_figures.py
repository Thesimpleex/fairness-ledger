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
from fairness_ledger.analyses import NOMINAL_GROWTH_BOUND_PCT
from fairness_ledger.market import load_dgs10
from fairness_ledger.viz import save_figure

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "figures"
Build = Callable[[dict[str, str]], Any]


def exhibits(results: dict[str, Any], computed: dict[str, Any]) -> dict[str, Build]:
    corpus, analyses, gold = results["corpus"], results["analyses"], results["gold"]
    first, last = corpus["filing_years"]
    base = f"Source: {corpus['n_filings']:,} DEFM14A proxies filed {first} to {last} (SEC EDGAR)"
    pairs = analyses["bank_disagreement"]["discount_rate"]
    implied = analyses["implied_growth"]
    market = analyses["market_practice"]
    by_year = computed["market"]["_by_year"]
    year = by_year.set_index("year")
    bound = f"{NOMINAL_GROWTH_BOUND_PCT:g}"
    share = implied["bounds"][bound]["high_end_share"]
    held_out, labels = held_out_scores(gold)
    key = held_out["key_fields"]
    low, high = 2021, 2023
    return {
        "disagreement": lambda p: figures.fig_disagreement(
            computed["disagreement"]["discount_rate"]["_pairs"],
            p,
            kicker="Advisors in the same proxy",
            title=(
                f"Two banks valuing the same company differ by a median {pairs['median_pp']:.1f} "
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
                f"{100 * share:.0f}% of the implied growth rates that banks disclose reach more "
                f"than {bound}% a year, but only {100 * implied['coverage']:.0f}% of exit-multiple "
                "DCFs disclose one"
            ),
            source=(
                f"{base}; {implied['n_with_disclosed_implied_growth']} of "
                f"{implied['n_exit_multiple_dcfs']:,} exit-multiple DCFs disclose implied growth."
            ),
        ),
        "extraction-quality": lambda p: figures.fig_gold_scores(
            gold["dev"],
            held_out,
            p,
            kicker="Extraction quality",
            title=(
                f"On held-out filings, {100 * key['precision']:.1f}% of the extracted discount "
                "rates, growth rates and exit multiples are correct"
            ),
            source=(
                f"Source: annotated filings ({gold['dev']['n_filings']} development, "
                f"{held_out['n_filings']} {labels}); labels frozen by hash before scoring."
            ),
        ),
    }


def held_out_scores(gold: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Scores of the newest holdout set in ``docs/results.json`` and what to call it."""
    for name in ("holdout2", "holdout_v1_published", "holdout"):
        if gold.get(name):
            return gold[name], "holdout"
    raise KeyError("docs/results.json contains no holdout scores")


def main() -> int:
    release = ROOT / "data" / "release"
    results = json.loads((ROOT / "docs" / "results.json").read_text())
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
