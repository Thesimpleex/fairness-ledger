"""Freeze the labels of a holdout split: write their combined SHA-256 to ``gold/``.

    python scripts/freeze_split.py holdout2

Run once, after all labels of the split are written and before the first evaluation on them.
``scripts/evaluate_gold.py`` refuses to score a frozen split whose labels no longer match.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from fairness_ledger.evaluation import FROZEN, label_paths
from fairness_ledger.gold import labels_digest

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=sorted(FROZEN))
    parser.add_argument("--force", action="store_true", help="replace an existing digest")
    args = parser.parse_args()
    paths = label_paths(ROOT, args.split)
    missing = [p.name for p in paths if not p.exists()]
    if not paths or missing:
        print(f"{args.split}: no manifest entries or labels missing: {missing}", file=sys.stderr)
        return 1
    target = ROOT / "gold" / FROZEN[args.split]
    if target.exists() and not args.force:
        print(f"{target} exists; the split is frozen already", file=sys.stderr)
        return 1
    line = (
        f"{labels_digest(paths)}  {args.split} labels ({len(paths)} files), "
        f"frozen {date.today().isoformat()}"
    )
    target.write_text(line + "\n", encoding="utf-8", newline="\n")
    print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
