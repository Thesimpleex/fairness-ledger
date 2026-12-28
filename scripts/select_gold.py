"""Draw the filings of a gold split: stratified by era and dominant advisor, seeded.

    python scripts/select_gold.py holdout2 --per-era 6 --seed 1

Dev filings come from the development pool listed in ``gold/dev_pool.txt`` (the filings used
while the extractor was written). Holdout filings are drawn from all other filings, without
the deals that have a filing in the pool or in ``gold/read_after_freeze.txt`` (filings read to
check the finished release). The drawn filings are added to
``gold/manifest.json``; a split that is there already is not drawn again. The splits ``dev``
and ``dev2`` were drawn with version 0.1.0 of this script (5 and 6 filings per era, seed
20261004).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from fairness_ledger.advisors import find_mentions
from fairness_ledger.catalog import read_catalog
from fairness_ledger.edgar import read_cached_filing
from fairness_ledger.evaluation import SPLITS

ROOT = Path(__file__).resolve().parents[1]
ERAS = [(2012, 2014), (2015, 2017), (2018, 2020), (2021, 2022), (2023, 2025)]


def dominant_advisor(args: tuple[str, str]) -> tuple[str, str]:
    accession, filename = args
    path = ROOT / "data" / "raw" / "filings" / accession / f"{filename}.gz"
    text = read_cached_filing(path).decode("latin-1")
    counts = Counter(m.house for m in find_mentions(text))
    return accession, counts.most_common(1)[0][0] if counts else "unattributed"


def pick(candidates: list[dict], quota: int, rng: random.Random) -> list[dict]:
    by_advisor: dict[str, list[dict]] = defaultdict(list)
    for c in candidates:
        by_advisor[c["dominant_advisor"]].append(c)
    for group in by_advisor.values():
        rng.shuffle(group)
    order = sorted(by_advisor, key=lambda a: (-len(by_advisor[a]), a))
    chosen: list[dict] = []
    while len(chosen) < quota and any(by_advisor.values()):
        for advisor in order:
            if by_advisor[advisor] and len(chosen) < quota:
                chosen.append(by_advisor[advisor].pop())
    return chosen


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=SPLITS)
    parser.add_argument("--per-era", type=int, default=6)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--workers", type=int)
    args = parser.parse_args()
    target = ROOT / "gold" / "manifest.json"
    manifest = json.loads(target.read_text(encoding="utf-8"))
    if any(m["split"] == args.split for m in manifest):
        print(f"{args.split} is in the manifest already", file=sys.stderr)
        return 1
    deals = read_catalog(ROOT / "data" / "release" / "filings.csv")
    pool = set((ROOT / "gold" / "dev_pool.txt").read_text(encoding="utf-8").split())
    labelled = {m["accession"] for m in manifest}
    if args.split.startswith("dev"):
        filings = [f for d in deals for f in d.filings if f.accession in pool - labelled]
    else:
        seen = pool | set(
            (ROOT / "gold" / "read_after_freeze.txt").read_text(encoding="utf-8").split()
        )
        filings = [f for d in deals if not seen & set(d.accessions) for f in d.filings]
    with ProcessPoolExecutor(args.workers) as ex:
        dom = dict(
            ex.map(dominant_advisor, [(f.accession, f.filename) for f in filings], chunksize=16)
        )
    rng = random.Random(args.seed)
    drawn = []
    for lo, hi in ERAS:
        cands = [
            {
                "accession": f.accession,
                "company": f.company,
                "file_date": f.file_date,
                "era": f"{lo}-{hi}",
                "dominant_advisor": dom[f.accession],
                "split": args.split,
            }
            for f in filings
            if lo <= f.year <= hi
        ]
        drawn += pick(sorted(cands, key=lambda c: c["accession"]), args.per_era, rng)
    target.write_text(json.dumps(manifest + drawn, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(len(drawn), Counter(m["era"] for m in drawn))
    print(Counter(m["dominant_advisor"] for m in drawn).most_common())
    return 0


if __name__ == "__main__":
    sys.exit(main())
