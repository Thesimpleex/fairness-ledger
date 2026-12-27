"""Compute every number quoted in the README and write ``docs/results.json``.

python scripts/run_analyses.py [--skip-verify] [--skip-gold]

Needs ``data/release/facts.parquet`` (``fairness-ledger extract``). Gold scores need the
cached filings in ``data/raw``; provenance verification re-reads all of them.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
from collections import Counter
from datetime import date
from importlib import metadata
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from fairness_ledger import __version__, load
from fairness_ledger.analyses import (
    NOMINAL_GROWTH_BOUND_PCT,
    bank_disagreement,
    implied_growth_check,
    market_practice,
    offer_vs_ranges,
    strip_private,
)
from fairness_ledger.dataset import CORE_FIELDS
from fairness_ledger.evaluation import FROZEN, SPLITS, run_split
from fairness_ledger.gold import KEY_FIELDS, bootstrap_scores, filing_counts
from fairness_ledger.market import load_dgs10
from fairness_ledger.report import advisor_table

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261004
DRAWS = 2000

GORMSEN_HUBER = {
    "citation": (
        "Gormsen, N. J. and Huber, K. (2024), Corporate Discount Rates, NBER Working Paper "
        "31329 (June 2023, revised June 2024)."
    ),
    "statement": (
        "Within firms, a 1 percentage point increase in the perceived cost of capital raises "
        "discount rates by about 0.25 percentage points over 3 to 4 years and by about 0.7 "
        "percentage points over 7 to 11 years (paper, introduction)."
    ),
    "short_run_pp": 0.25,
    "long_run_pp": 0.7,
    "comparability": (
        "Different object: managers' within-firm discount rates against their perceived cost "
        "of capital on earnings calls, at multi-year horizons. This repository relates "
        "deal-level fairness-opinion discount rates to the ten-year Treasury yield at filing."
    ),
}


def gold_block(split: str, workers: int | None) -> dict[str, Any]:
    run = run_split(ROOT, split, workers)
    private = ("missed", "extra")
    result = {k: v for k, v in run.result.items() if k not in private and not k.startswith("_")}
    matching = run.result["_matching"]
    for name, fields in (("key_fields", KEY_FIELDS), ("overall", tuple(result["by_field"]))):
        counts = filing_counts(matching, run.accessions, fields)
        result[f"{name}_filing_bootstrap_95"] = bootstrap_scores(counts, DRAWS, SEED)
    result["n_missed"] = len(matching.missed)
    result["n_extra"] = len(matching.extra)
    return result


def gold_blocks(old: dict[str, Any], workers: int | None) -> dict[str, Any]:
    """Scores of every split with labels, and the published first run of version 0.1.0."""
    out: dict[str, Any] = {}
    published = old.get("holdout_v1_published") or old.get("holdout")
    if published:
        out["holdout_v1_published"] = published
        digest = ROOT / "gold" / "holdout_v1" / "holdout.sha256"
        out["holdout_v1_frozen_digest"] = digest.read_text().split()[0]
    for split in SPLITS:
        if split in FROZEN:
            digest = ROOT / "gold" / FROZEN[split]
            if not digest.exists():
                continue
            out[f"{split}_frozen_digest"] = digest.read_text().split()[0]
        out[split] = gold_block(split, workers)
    return out


def corpus_block(facts: pd.DataFrame, filings: pd.DataFrame) -> dict[str, Any]:
    core = facts[facts["field"].isin(CORE_FIELDS)]
    deals_with_core = core["deal_id"].nunique()
    summary_path = ROOT / "data" / "release" / "extraction_summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    flags = Counter(f for cell in facts["flags"].fillna("") for f in cell.split(";") if f)
    return {
        "n_filings": int(filings["accession"].nunique()),
        "n_deals": int(filings["deal_id"].nunique()),
        "filing_years": [
            int(filings["file_date"].str[:4].min()),
            int(filings["file_date"].str[:4].max()),
        ],
        "n_facts": len(facts),
        "n_core_facts": len(core),
        "n_deals_with_facts": int(facts["deal_id"].nunique()),
        "n_deals_with_core_facts": int(deals_with_core),
        "facts_by_field": {k: int(v) for k, v in facts.groupby("field").size().items()},
        "facts_by_tier": {k: int(v) for k, v in facts.groupby("tier").size().items()},
        "facts_by_year": {int(k): int(v) for k, v in facts.groupby("year").size().items()},
        "advisor_attribution_share_unattributed_core": float(
            (core["advisor"] == "unattributed").mean()
        ),
        "soft_flag_counts": dict(flags),
        "extraction_rejections_by_reason": summary.get("rejections_by_reason", {}),
    }


def nuvasive_example(facts: pd.DataFrame) -> dict[str, Any]:
    sub = facts[facts["company"].str.contains("NUVASIVE", case=False)]
    if sub.empty:
        return {}
    rows = sub[
        sub["field"].isin(["discount_rate", "terminal_growth", "exit_multiple", "implied_growth"])
        & (sub["analysis"] == "dcf")
    ].sort_values(["advisor", "span_start"])
    return {
        "deal_id": str(sub["deal_id"].iloc[0]),
        "facts": [
            {
                "advisor": r.advisor,
                "field": r.field,
                "low": r.low,
                "high": r.high,
                "subject": r.subject,
            }
            for r in rows.itertuples()
        ],
    }


def compute(facts: pd.DataFrame, filings: pd.DataFrame, yields: pd.Series) -> dict[str, Any]:
    """All analysis objects, including the private data frames used by the figures."""
    return {
        "disagreement": bank_disagreement(facts, DRAWS, SEED),
        "disagreement_single": bank_disagreement(facts, DRAWS, SEED, single_only=True),
        "implied": implied_growth_check(facts),
        "market": market_practice(facts, yields, DRAWS, SEED),
        "offers": offer_vs_ranges(facts, DRAWS, SEED),
        "advisors": advisor_table(facts),
    }


def versions() -> dict[str, str]:
    names = ("numpy", "scipy", "pandas", "pyarrow", "matplotlib", "rich")
    out = {n: metadata.version(n) for n in names}
    out["python"] = platform.python_version()
    out["fairness_ledger"] = __version__
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-verify", action="store_true")
    parser.add_argument("--skip-gold", action="store_true")
    parser.add_argument("--workers", type=int, help="number of processes")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "results.json")
    args = parser.parse_args()

    release = ROOT / "data" / "release"
    facts, filings = load(release), load(release, kind="filings")
    yields = load_dgs10(release / "dgs10.csv")
    computed = compute(facts, filings, yields)
    market = computed["market"]
    by_year = market["_by_year"]

    old = json.loads(args.out.read_text()) if args.out.exists() else {}
    results: dict[str, Any] = {
        "generated": date.today().isoformat(),
        "seed": SEED,
        "bootstrap_draws": DRAWS,
        "versions": versions(),
        "data_vintage": {
            "edgar_catalog_built": old.get("data_vintage", {}).get("edgar_catalog_built")
            or date.today().isoformat(),
            "dgs10_last_observation": str(yields.index.max().date()),
            "dgs10_source": "FRED series DGS10",
        },
        "corpus": corpus_block(facts, filings),
        "analyses": {
            "nominal_growth_bound_pct": NOMINAL_GROWTH_BOUND_PCT,
            "bank_disagreement": strip_private(computed["disagreement"]),
            "bank_disagreement_single_range_only": strip_private(computed["disagreement_single"]),
            "implied_growth": strip_private(computed["implied"]),
            "market_practice": strip_private(market),
            "market_practice_by_year": json.loads(by_year.to_json(orient="records")),
            "offer_vs_ranges": strip_private(computed["offers"]),
            "advisor_table": json.loads(computed["advisors"].to_json(orient="records")),
            "nuvasive_example": nuvasive_example(facts),
            "gormsen_huber_reference": GORMSEN_HUBER,
        },
    }
    if not args.skip_gold:
        results["gold"] = gold_blocks(old.get("gold", {}), args.workers)
    elif "gold" in old:
        results["gold"] = old["gold"]
    if not args.skip_verify:
        from fairness_ledger.verify import verify_dataset

        report = verify_dataset(facts, ROOT / "data" / "raw", workers=args.workers)
        results["verification"] = {
            "checked": report.checked,
            "verified": report.verified,
            "missing_filings": report.missing_filings,
            "hash_mismatch": report.hash_mismatch,
            "span_mismatch": report.span_mismatch,
        }
    elif "verification" in old:
        results["verification"] = old["verification"]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=1, sort_keys=True, default=float) + "\n")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
