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
from fairness_ledger.evaluation import FROZEN, SPLITS, SplitRun, run_split
from fairness_ledger.gold import (
    KEY_FIELDS,
    GoldFact,
    Matching,
    PredictedFact,
    agreement,
    bootstrap_scores,
    evaluate,
    filing_counts,
    parse_labels,
)
from fairness_ledger.market import load_dgs10
from fairness_ledger.report import advisor_table

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261004
DRAWS = 2000
SCOPE_0_1_0 = ("dcf", "ddm", "pv_future_price", "nav")  # analyses with values per share in 0.1.0

#: joint proxy in the second holdout; a table row of the other party's copy of the same text had
#: been read during development (gold/holdout2/audit.md, Limits)
OVERLAP = "0001193125-22-304884"

GORMSEN_HUBER = {
    "citation": (
        "Gormsen, N. J. and Huber, K. (2025). Corporate discount rates. American Economic "
        "Review 115(6), 2001-2049."
    ),
    "statement": (
        "Within firms, a 1 percentage point increase in the perceived cost of capital raises "
        "discount rates by about 0.25 percentage points over 3 to 4 years and by about 0.7 "
        "percentage points over 7 to 11 years (introduction of the working paper version, NBER "
        "31329, June 2024)."
    ),
    "short_run_pp": 0.25,
    "long_run_pp": 0.7,
    "comparability": (
        "Different object: managers' within-firm discount rates against their perceived cost "
        "of capital on earnings calls, at multi-year horizons. This repository relates "
        "deal-level fairness-opinion discount rates to the ten-year Treasury yield at filing."
    ),
}


def score_block(result: dict[str, Any], accessions: list[str]) -> dict[str, Any]:
    """Public part of a scored split, with filing-level bootstrap intervals."""
    private = ("missed", "extra")
    out = {k: v for k, v in result.items() if k not in private and not k.startswith("_")}
    matching = result["_matching"]
    for name, fields in (("key_fields", KEY_FIELDS), ("overall", tuple(result["by_field"]))):
        counts = filing_counts(matching, accessions, fields)
        out[f"{name}_filing_bootstrap_95"] = bootstrap_scores(counts, DRAWS, SEED)
    out["n_missed"] = len(matching.missed)
    out["n_extra"] = len(matching.extra)
    return out


def scope_0_1_0(matching: Matching) -> dict[str, Any]:
    """Recall without the labels that version 0.1.0 did not read by definition.

    Its values per share came from discounting analyses only, not from trading multiples,
    precedent transactions, premiums and the like.
    """

    def inside(g: GoldFact) -> bool:
        return g.field != "value_per_share" or g.analysis in SCOPE_0_1_0

    found = sum(inside(g) for g, _ in matching.pairs)
    labels = found + sum(inside(g) for g in matching.missed)
    return {"tp": found, "n_gold": labels, "recall": found / labels}


def without_overlap(run: SplitRun) -> dict[str, Any]:
    """Scores without the filing :data:`OVERLAP`."""
    result = evaluate(
        [g for g in run.gold if g.accession != OVERLAP],
        [p for p in run.predicted if p.accession != OVERLAP],
    )
    accessions = [a for a in run.accessions if a != OVERLAP]
    out = {k: result[k] for k in ("overall", "key_fields", "n_gold")}
    return {**out, "accession": OVERLAP, "n_filings": len(accessions)}


def version_0_1_0_block(run: SplitRun) -> dict[str, Any]:
    """The facts that version 0.1.0 finds in the filings of ``run``, under the present scorer.

    ``gold/holdout2/predictions_0.1.0.json`` holds the output of the extractor of commit
    eb924ea on the same cached filings.
    """
    path = ROOT / "gold" / "holdout2" / "predictions_0.1.0.json"
    predicted = [PredictedFact(**p) for p in json.loads(path.read_text(encoding="utf-8"))]
    result = evaluate(run.gold, predicted)
    out = score_block(result, run.accessions)
    out["scope_of_version_0_1_0"] = scope_0_1_0(result["_matching"])
    return {**out, "split": run.split, "n_filings": len(run.accessions)}


def agreement_block(run: SplitRun) -> dict[str, Any]:
    """Agreement of the two readers' own labels, before differences were decided."""
    sets = []
    for reader in ("reader_a", "reader_b"):
        facts = []
        for accession in run.accessions:
            path = ROOT / "gold" / run.split / reader / f"{accession}.txt"
            text = path.read_text(encoding="utf-8")
            facts += parse_labels(accession, run.texts[accession], text)
        sets.append(facts)
    result = agreement(*sets)
    result["n_filings_with_facts"] = result.pop("n_filings")
    result["n_filings"] = len(run.accessions)
    for name in ("only_first", "only_second"):
        result[f"n_{name}"] = len(result.pop(name))
    return result


def gold_blocks(old: dict[str, Any], workers: int | None) -> dict[str, Any]:
    """Scores of every split with labels, and the published first run of version 0.1.0."""
    out: dict[str, Any] = {}
    published = old.get("holdout_v1_published") or old.get("holdout")
    if published:
        out["holdout_v1_published"] = published
        digest = ROOT / "gold" / "holdout_v1" / "holdout.sha256"
        out["holdout_v1_frozen_digest"] = digest.read_text(encoding="utf-8").split()[0]
    for split in SPLITS:
        if split in FROZEN:
            digest = ROOT / "gold" / FROZEN[split]
            if not digest.exists():
                continue
            out[f"{split}_frozen_digest"] = digest.read_text(encoding="utf-8").split()[0]
        run = run_split(ROOT, split, workers)
        out[split] = score_block(run.result, run.accessions)
        if split == "holdout2":
            out[split]["scope_of_version_0_1_0"] = scope_0_1_0(run.result["_matching"])
            out[split]["without_overlap"] = without_overlap(run)
            out["holdout2_version_0_1_0"] = version_0_1_0_block(run)
            out["holdout2_agreement"] = agreement_block(run)
    return out


def corpus_block(facts: pd.DataFrame, filings: pd.DataFrame) -> dict[str, Any]:
    core = facts[facts["field"].isin(CORE_FIELDS)]
    deals_with_core = core["deal_id"].nunique()
    summary_path = ROOT / "data" / "release" / "extraction_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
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


def without_nan(obj: Any) -> Any:
    """Undefined scores (no prediction, no label) as null, because JSON has no NaN."""
    if isinstance(obj, dict):
        return {k: without_nan(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [without_nan(v) for v in obj]
    return None if isinstance(obj, float) and np.isnan(obj) else obj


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

    old = json.loads(args.out.read_text(encoding="utf-8")) if args.out.exists() else {}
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
    text = (
        json.dumps(without_nan(results), indent=1, sort_keys=True, default=float, allow_nan=False)
        + "\n"
    )
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
