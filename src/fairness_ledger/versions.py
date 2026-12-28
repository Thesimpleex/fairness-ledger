"""Which proxy of a deal is the current one.

A deal can have several proxies: an amended version, or a new proxy after a higher bid. The
current proxy is the latest one. The copies of a joint proxy that both companies file within
``JOINT_DAYS`` are one version, so the second copy does not replace the first.

:func:`mark_current` decides this once, when the dataset is built (column ``current``);
everything that needs the present terms of a deal goes through :func:`current_proxy`.
"""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

from .deals import JOINT_DAYS


def mark_current(rows: pd.DataFrame, statement: Sequence[str]) -> pd.Series:
    """True for every row whose statement stands in the current proxy of its deal.

    ``rows`` holds the facts of all filings, before repeats are dropped; rows that agree in the
    columns ``statement`` are the same statement. A filing without facts is not a version.
    """
    filings = rows[["deal_id", "cik", "accession", "filing_date"]].drop_duplicates("accession")
    filings = filings.sort_values(["filing_date", "accession"])
    day = pd.to_datetime(filings["filing_date"])
    last = day.groupby(filings["deal_id"]).transform("max")
    recent = filings[day >= last - pd.Timedelta(days=JOINT_DAYS)]
    latest = recent.drop_duplicates(["deal_id", "cik"], keep="last")["accession"]
    stands = rows["accession"].isin(set(latest))
    return stands.groupby([rows[c] for c in statement], dropna=False).transform("any")


def current_proxy(facts: pd.DataFrame) -> pd.DataFrame:
    """The facts that the current proxies state; those of earlier proxies only are left out.

    A table without the column ``current`` is taken to hold one proxy per deal.
    """
    return facts[facts["current"].astype(bool)] if "current" in facts else facts
