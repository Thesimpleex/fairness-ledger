"""Repeat the random draw of the second holdout and compare it with ``gold/holdout2/draw.csv``.

    python scripts/draw_holdout2.py

The draw used the catalog of version 0.1.0 (commit ``eb924ea``): one filing per deal, 14 per
period in random order, from the deals of which no filing had been read by then. The first
eight of a period were the holdout, the others its reserves. ``draw.csv`` records in the column
``use`` which filings were replaced later, and why. The script needs the git history.
"""

from __future__ import annotations

import csv
import io
import json
import random
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "eb924ea"
SEED = 20261227
PER_PERIOD = 14
PERIODS = ((2012, 2014), (2015, 2017), (2018, 2020), (2021, 2022), (2023, 2025))


def show(path: str) -> str:
    """Content of a file at the commit of version 0.1.0."""
    result = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{COMMIT}:{path}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return result.stdout


def draw() -> list[tuple[str, int, str]]:
    """(period, rank, accession number) of every drawn filing."""
    filings = pd.read_csv(io.StringIO(show("data/release/filings.csv")), dtype=str)
    read = set(show("gold/dev_pool.txt").split())
    read |= {m["accession"] for m in json.loads(show("gold/manifest.json"))}
    # 48 filings had been read in a check of the data of version 0.1.0
    read |= set(filings.sample(48, random_state=3)["accession"])
    known = set(filings.loc[filings["accession"].isin(read), "deal_id"])
    first = filings[~filings["deal_id"].isin(known)].groupby("deal_id", sort=False).first()
    years = first["file_date"].str[:4].astype(int)
    rng = random.Random(SEED)
    out: list[tuple[str, int, str]] = []
    for low, high in PERIODS:
        pool = sorted(first.loc[years.between(low, high), "accession"])
        for rank, accession in enumerate(rng.sample(pool, PER_PERIOD), 1):
            out.append((f"{low}-{high}", rank, accession))
    return out


def main() -> int:
    path = ROOT / "gold" / "holdout2" / "draw.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    recorded = [(r["period"], int(r["rank"]), r["accession"]) for r in rows]
    if draw() != recorded:
        print(f"the draw differs from {path.relative_to(ROOT)}", file=sys.stderr)
        return 1
    used = sum(r["use"] == "holdout" for r in rows)
    print(f"{len(rows)} drawn filings as recorded, {used} of them in the holdout")
    return 0


if __name__ == "__main__":
    sys.exit(main())
