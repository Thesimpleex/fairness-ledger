"""Agreement of two independent sets of labels for the same filings.

    python scripts/agreement.py <directory A> <directory B> [--list]

Both directories hold label files ``<accession>.txt`` in the format of ``gold/labels``. The
filings in both directories are compared. Per field: facts in A, in B and in both, and the
share of all facts that both sets contain. For the facts in both: how often the attributes
agree. Facts are matched like predictions (:func:`fairness_ledger.gold.match_statements`): by
filing, field, values and, where both sets name one, advisor.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from fairness_ledger.catalog import read_catalog
from fairness_ledger.document import html_to_document
from fairness_ledger.edgar import read_cached_filing
from fairness_ledger.gold import GoldFact, agreement, parse_labels

ROOT = Path(__file__).resolve().parents[1]


def pct(x: float) -> str:
    return "  n/a" if x != x else f"{100 * x:5.1f}%"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--list", action="store_true", help="print the facts of one set only")
    parser.add_argument("--out", type=Path, help="write the result as JSON")
    args = parser.parse_args()
    names = {p.stem for p in args.first.glob("*.txt")} & {p.stem for p in args.second.glob("*.txt")}
    if not names:
        print("no filing is labelled in both directories", file=sys.stderr)
        return 1
    filings = {
        f.accession: f
        for d in read_catalog(ROOT / "data" / "release" / "filings.csv")
        for f in d.filings
    }
    a: list[GoldFact] = []
    b: list[GoldFact] = []
    for accession in sorted(names):
        path = ROOT / "data/raw/filings" / accession / f"{filings[accession].filename}.gz"
        text = html_to_document(accession, read_cached_filing(path)).text
        for facts, folder in ((a, args.first), (b, args.second)):
            label_text = (folder / f"{accession}.txt").read_text(encoding="utf-8")
            facts += parse_labels(accession, text, label_text)
    result = agreement(a, b)
    print(f"{len(names)} filings")
    for name, row in [*result["by_field"].items(), ("all fields", result["overall"])]:
        print(
            f"  {name:17s} A={row['n_first']:4d} B={row['n_second']:4d} both={row['both']:4d}  "
            f"share of all facts found by both {pct(row['share'])}"
        )
    for name, row in result["attributes"].items():
        print(f"  attribute {name:15s} {row['equal']}/{row['n']} = {pct(row['share'])}")
    if args.list:
        for label in ("only_first", "only_second"):
            print(f"--- {label}")
            for g in result[label]:
                print(f"{g.accession} {g.field} {g.low:g}-{g.high:g} {g.advisor} | {g.quote[:90]}")
    if args.out:
        public = {k: v for k, v in result.items() if not k.startswith("only_")}
        args.out.write_text(json.dumps(public, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
