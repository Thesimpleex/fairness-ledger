"""Compare two releases of the dataset fact by fact.

    python scripts/compare_release.py <old directory> [<new directory>]
        [--sample gone 40 | --sample new 60] [--seed 1] [--field value_per_share] [--out FILE]

Per field, each fact of the old release is one of

* unchanged: same filing, field, values, overlapping span and the same attributes;
* re-attributed: the same, but advisor, analysis, subject, metric or valuation date differ;
* moved: field and values are still there for the deal, but read from another sentence;
* gone: no such value for this deal in the new release.

New facts are those of the new release that none of the old facts explains. ``--sample``
prints a random sample of one group with its snippets for reading.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from fairness_ledger import load

ROOT = Path(__file__).resolve().parents[1]
ATTRIBUTES = ("advisor", "analysis", "subject", "metric", "valuation_date")
GROUPS = ("unchanged", "reattributed", "moved", "gone")


def compare(old: pd.DataFrame, new: pd.DataFrame) -> tuple[pd.Series, pd.Series, dict[str, int]]:
    """Status of every old fact, whether each new fact is new, and changes by attribute."""
    here: dict[tuple, list[int]] = {}
    deal: dict[tuple, list[int]] = {}
    rows = list(new.itertuples())
    for i, r in enumerate(rows):
        here.setdefault((r.accession, r.field, r.low, r.high), []).append(i)
        deal.setdefault((r.deal_id, r.field, r.low, r.high), []).append(i)
    used: set[int] = set()
    status: dict[object, str] = {}
    changed = dict.fromkeys(ATTRIBUTES, 0)
    waiting = []
    for r in old.itertuples():
        options = [
            i
            for i in here.get((r.accession, r.field, r.low, r.high), [])
            if i not in used and rows[i].span_start < r.span_end and r.span_start < rows[i].span_end
        ]
        if not options:
            waiting.append(r)
            continue
        same = {
            i: [a for a in ATTRIBUTES if (getattr(r, a) or "") != (getattr(rows[i], a) or "")]
            for i in options
        }
        best = min(options, key=lambda i: (len(same[i]), i))
        used.add(best)
        for a in same[best]:
            changed[a] += 1
        status[r.Index] = "reattributed" if same[best] else "unchanged"
    for r in waiting:
        options = deal.get((r.deal_id, r.field, r.low, r.high), [])
        free = [i for i in options if i not in used]
        if free:
            used.add(free[0])
        status[r.Index] = "moved" if options else "gone"
    is_new = pd.Series([i not in used for i in range(len(rows))], index=new.index)
    return pd.Series(status).reindex(old.index), is_new, changed


def show(frame: pd.DataFrame, size: int, seed: int) -> None:
    sample = frame.sample(min(size, len(frame)), random_state=seed)
    for n, r in enumerate(sample.itertuples(), 1):
        tags = "/".join([r.advisor, r.analysis or "-", r.subject or "-"])
        print(f"{n:3d}. {r.accession} {r.company[:34]} | {r.field} {r.low:g}-{r.high:g} [{tags}]")
        print(f"     {r.snippet}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path, nargs="?", default=ROOT / "data" / "release")
    parser.add_argument("--field")
    parser.add_argument("--sample", nargs=2, metavar=("GROUP", "N"))
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--out", type=Path, help="write the counts as JSON")
    args = parser.parse_args()
    old, new = (load(p).reset_index(drop=True) for p in (args.old, args.new))
    if args.field:
        old, new = (f[f["field"] == args.field].reset_index(drop=True) for f in (old, new))
    status, is_new, changed = compare(old, new)
    table = (
        pd.crosstab(old["field"], status)
        .reindex(columns=list(GROUPS), fill_value=0)
        .join(is_new.groupby(new["field"]).sum().rename("new"), how="outer")
        .fillna(0)
        .astype(int)
    )
    table.insert(0, "old", old.groupby("field").size().reindex(table.index, fill_value=0))
    table["total_new"] = new.groupby("field").size().reindex(table.index, fill_value=0)
    table.loc["all"] = table.sum()
    print(table.to_string())
    print("changed attributes:", ", ".join(f"{k} {v}" for k, v in changed.items()))
    if args.sample:
        group, size = args.sample
        frame = new[is_new] if group == "new" else old[status == group]
        show(frame, int(size), args.seed)
    if args.out:
        result = {"by_field": table.to_dict("index"), "changed_attributes": changed}
        args.out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
