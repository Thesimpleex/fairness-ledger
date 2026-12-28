"""Evaluate the extractor on one split of the gold set.

    python scripts/evaluate_gold.py dev [--errors] [--confusion subject] [--strict]
    python scripts/evaluate_gold.py holdout2     # verifies the frozen hash first

A fact that a filing states several times counts once; ``--strict`` prints the scores under
the rule of version 0.1.0 (every statement counts, spans must overlap).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from fairness_ledger.evaluation import SPLITS, run_split
from fairness_ledger.gold import KEY_FIELDS, bootstrap_scores, filing_counts

ROOT = Path(__file__).resolve().parents[1]


def pct(x: float) -> str:
    return "  n/a" if x != x else f"{100 * x:5.1f}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=SPLITS)
    parser.add_argument("--strict", action="store_true", help="scores under the rule of 0.1.0")
    parser.add_argument("--errors", action="store_true", help="print missed and extra facts")
    parser.add_argument("--confusion", help="attribute: print gold/predicted pairs per filing")
    parser.add_argument("--workers", type=int, help="number of processes")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        run = run_split(ROOT, args.split, args.workers)
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 2
    res = run.result
    shown = res["strict"] if args.strict else res
    print(
        f"split={args.split} filings={res['n_filings']} gold={shown['n_gold']} "
        f"predicted={res['n_predicted']} restated={res['n_restated']}"
    )
    for name, s in sorted(shown["by_field"].items()):
        print(
            f"  {name:17s} tp={s['tp']:4d} fp={s['fp']:3d} fn={s['fn']:3d}  "
            f"P={pct(s['precision'])} [{pct(s['precision_lo'])},{pct(s['precision_hi'])}] "
            f"R={pct(s['recall'])} [{pct(s['recall_lo'])},{pct(s['recall_hi'])}]"
        )
    for label, key in (("KEY(disc,growth,exit)", "key_fields"), ("OVERALL", "overall")):
        o = shown[key]
        print(
            f"  {label:21s} tp={o['tp']} fp={o['fp']} fn={o['fn']} "
            f"P={pct(o['precision'])} [{pct(o['precision_lo'])},{pct(o['precision_hi'])}] "
            f"R={pct(o['recall'])} [{pct(o['recall_lo'])},{pct(o['recall_hi'])}]"
        )
    for k, v in shown["attributes"].items():
        print(f"  attr {k:15s} {v['correct']}/{v['n']} = {pct(v['accuracy'])}")
    if not args.strict:
        fields = sorted(res["by_field"])
        for label, chosen in (("key fields", KEY_FIELDS), ("all fields", fields)):
            counts = filing_counts(res["_matching"], run.accessions, chosen)
            ci = bootstrap_scores(counts)
            print(
                f"  filing bootstrap, {label}: "
                f"P [{pct(ci['precision'][0])},{pct(ci['precision'][1])}] "
                f"R [{pct(ci['recall'][0])},{pct(ci['recall'][1])}]"
            )
    if args.errors:
        print("--- MISSED")
        for g in res["missed"]:
            why = [
                r["reason"]
                for r in run.rejected[g["accession"]]
                if r["field"] == g["field"]
                and r["start"] < g["span_end"]
                and g["span_start"] < r["end"]
            ]
            print(
                f"{g['accession']} {g['field']} {g['low']}-{g['high']} | {g['quote'][:80]} | {why}"
            )
        print("--- EXTRA")
        for p in res["extra"]:
            text = run.texts[p["accession"]]
            context = text[max(0, p["span_start"] - 80) : p["span_end"] + 40]
            tags = f"{p['advisor']}/{p['analysis']}/{p['subject']}"
            print(f"{p['accession']} {p['field']} {p['low']}-{p['high']} [{tags}] | {context!r}")
    if args.confusion:
        confusion: dict[str, Counter] = defaultdict(Counter)
        for g, p in res["_matching"].pairs:
            want = getattr(g, args.confusion)
            if want:
                confusion[g.accession][(want, getattr(p, args.confusion))] += 1
        for acc, pairs in confusion.items():
            print(acc, dict(pairs))
    if args.out:
        public = {k: v for k, v in res.items() if not k.startswith("_")}
        args.out.write_text(json.dumps(public, indent=1, default=float), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
