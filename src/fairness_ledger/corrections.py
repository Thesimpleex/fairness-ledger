"""Corrections of extracted facts that an automated reader checked in the filing.

``data/corrections.csv`` lists every change made to the output of the extractor, one row per
change: the fact, the attribute (or ``remove``), the extracted value, the correct value and the
reason. The list is applied when the release is built (``fairness-ledger extract``) and nowhere
else. The build stops if a listed fact does not exist, no longer has the listed value or would
get a value that the attribute does not know, so a correction cannot outlive the extraction it
refers to.

Stated numbers are never changed: a value that is not what its field says is removed.
"""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path
from typing import Any

import pandas as pd

from .advisors import _HOUSES
from .extract import _METRICS
from .labels import ADVISOR_LABELS, ANALYSIS_LABELS, FIELD_LABELS, SUBJECT_LABELS

FIELDS = ["fact_id", "attribute", "old", "new", "reason"]
REMOVE = "remove"
ATTRIBUTES = ("field", "advisor", "analysis", "subject", "metric")
#: values that a correction may set
ALLOWED = {
    "field": frozenset(FIELD_LABELS),
    "advisor": frozenset({*_HOUSES, *ADVISOR_LABELS, "M. Klein"}),  # the last: not in the list
    "analysis": frozenset(ANALYSIS_LABELS),
    "subject": frozenset(SUBJECT_LABELS),
    "metric": frozenset({*(name for name, _ in _METRICS), ""}),
}
REMOVED_FILE = "removed_facts.csv"
REMOVED_COLUMNS = [
    "fact_id",
    "deal_id",
    "company",
    "filing_date",
    "field",
    "low",
    "high",
    "unit",
    "advisor",
    "subject",
    "analysis",
    "snippet",
    "reason",
]


class CorrectionError(ValueError):
    """An entry of the list that does not fit the extracted facts."""


def stated(low: float, high: float) -> str:
    """The value of a fact as written in the list: ``9.5`` or ``9.5 to 11``."""
    return f"{low:.10g}" if low == high else f"{low:.10g} to {high:.10g}"


def read_corrections(path: str | Path) -> pd.DataFrame:
    """Read and check the list."""
    table = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(table.columns) != FIELDS:
        raise CorrectionError(f"{path}: the columns must be {', '.join(FIELDS)}")
    unknown = sorted(set(table["attribute"]) - {REMOVE, *ATTRIBUTES})
    if unknown:
        raise CorrectionError(f"{path}: unknown attribute {', '.join(unknown)}")
    for entry in table[table["attribute"] != REMOVE].itertuples():
        if entry.new not in ALLOWED[str(entry.attribute)]:
            raise CorrectionError(
                f"{path}: {entry.fact_id}: unknown {entry.attribute} {entry.new!r}"
            )
    removed = table["attribute"] == REMOVE
    problems = {
        "no reason": table["reason"].str.strip() == "",
        "new value without effect": ~removed & (table["new"] == table["old"]),
        "new value for a removed fact": removed & (table["new"] != ""),
        "listed twice": table.duplicated(["fact_id", "attribute"], keep=False),
        "removed and corrected": table["fact_id"].isin(table.loc[removed, "fact_id"]) & ~removed,
    }
    for problem, rows in problems.items():
        if rows.any():
            raise CorrectionError(f"{path}: {problem}: {table.loc[rows, 'fact_id'].iloc[0]}")
    return table


def apply_corrections(
    facts: pd.DataFrame, corrections: pd.DataFrame, filings: Collection[str] | None = None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Apply the list to extracted facts.

    Parameters
    ----------
    facts
        Fact table with unique ``fact_id``.
    corrections
        Output of :func:`read_corrections`.
    filings
        Accession numbers that were processed, if only a part of the corpus is built: entries of
        other filings are skipped. Without it every entry has to fit.

    Returns
    -------
    tuple of pandas.DataFrame
        The corrected facts, with the extracted values of changed attributes in the column
        ``corrected`` (``analysis=dcf``), and the removed facts with the reason.
    """
    out = facts.copy()
    out["corrected"] = ""
    cell: Any = out.at
    row_of = {fact_id: index for index, fact_id in out["fact_id"].items()}
    reasons: dict[object, str] = {}
    for entry in corrections.itertuples(index=False):
        if filings is not None and str(entry.fact_id).split(":")[0] not in filings:
            continue
        if entry.fact_id not in row_of:
            raise CorrectionError(f"{entry.fact_id}: no such fact")
        index = row_of[entry.fact_id]
        if entry.attribute == REMOVE:
            found = stated(float(cell[index, "low"]), float(cell[index, "high"]))
            reasons[index] = str(entry.reason)
        else:
            found = str(cell[index, entry.attribute])
            before = str(cell[index, "corrected"])
            mark = f"{entry.attribute}={found}"
            cell[index, entry.attribute] = entry.new
            cell[index, "corrected"] = f"{before};{mark}" if before else mark
        if found != entry.old:
            raise CorrectionError(
                f"{entry.fact_id}: {entry.attribute} should be {entry.old!r} but is {found!r}"
            )
    gone = list(reasons)
    removed = facts.loc[gone].assign(reason=[reasons[i] for i in gone])
    return out.drop(index=gone), removed


def write_removed(removed: pd.DataFrame, directory: str | Path) -> Path:
    """Write the removed facts with the reasons next to the dataset."""
    path = Path(directory) / REMOVED_FILE
    removed[REMOVED_COLUMNS].to_csv(path, index=False, lineterminator="\n")
    return path


def extracted_field(field: str, corrected: object) -> str:
    """Field under which the extractor read a fact, which its text span reproduces."""
    marks = corrected.split(";") if isinstance(corrected, str) else []
    return next((m.partition("=")[2] for m in marks if m.startswith("field=")), field)
