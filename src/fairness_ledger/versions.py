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


def proxies_of(facts: pd.DataFrame) -> pd.Series:
    """The proxies of its deal in which each fact is known to stand, as a set of labels.

    A label is the first accession number of a proxy; both copies of a joint proxy have the same
    one. A fact that the current proxy repeats also has the label ``current``. A table without the
    column ``current`` is taken to hold one proxy per deal.
    """
    if "current" not in facts:
        return pd.Series(
            [frozenset({deal}) for deal in facts["deal_id"]], facts.index, dtype=object
        )
    filings = facts[["deal_id", "cik", "accession", "filing_date"]].drop_duplicates("accession")
    label: dict[str, str] = {}
    for _, group in filings.sort_values(["filing_date", "accession"]).groupby("deal_id"):
        first, start, companies = "", pd.Timestamp.min, set[str]()
        for row in group.itertuples(index=False):
            day = pd.Timestamp(str(row.filing_date))
            if not first or row.cik in companies or (day - start).days > JOINT_DAYS:
                first, start, companies = str(row.accession), day, set()
            companies.add(str(row.cik))
            label[str(row.accession)] = first
    current = facts["current"].astype(bool)
    return pd.Series(
        [
            frozenset({label[a], "current"} if c else {label[a]})
            for a, c in zip(facts["accession"], current, strict=True)
        ],
        facts.index,
        dtype=object,
    )


def current_proxy(facts: pd.DataFrame) -> pd.DataFrame:
    """The facts that the current proxies state; those of earlier proxies only are left out.

    A table without the column ``current`` is taken to hold one proxy per deal.
    """
    return facts[facts["current"].astype(bool)] if "current" in facts else facts
