"""Filters shared by ``benchmark`` and ``export``: field, years, industry, advisor, analysis.

Industries are SIC codes as assigned by the SEC. ``--sic`` takes a code or its first digits;
``--sector`` takes one of the names in :data:`SECTORS`, which stand for fixed SIC ranges.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterable, Sequence
from pathlib import Path

import pandas as pd

from .dataset import CORE_FIELDS

FIELDS = (
    *CORE_FIELDS,
    "value_per_share",
    "offer_price",
    "fee_total",
    "fee_opinion",
    "fee_contingent",
)
SUBJECTS = ("target", "acquirer", "pro_forma", "unspecified")

#: Sector name -> inclusive SIC ranges. ``financials`` contains banks, insurance and real estate.
SECTORS: dict[str, tuple[tuple[int, int], ...]] = {
    "banks": ((6000, 6099),),
    "biopharma": ((2833, 2836), (8731, 8731)),
    "business-services": ((7320, 7369), (7380, 7389), (8700, 8730), (8732, 8799)),
    "chemicals-materials": (
        (2400, 2499),
        (2600, 2699),
        (2800, 2829),
        (2850, 2899),
        (3000, 3099),
        (3200, 3399),
    ),
    "consumer-goods": (
        (2000, 2399),
        (2500, 2599),
        (2840, 2844),
        (3100, 3199),
        (3630, 3639),
        (3900, 3999),
    ),
    "electronics": ((3570, 3579), (3660, 3673), (3675, 3679), (3820, 3829)),
    "financials": ((6000, 6799),),
    "healthcare-services": ((8000, 8099),),
    "industrials": (
        (1500, 1799),
        (3400, 3532),
        (3534, 3569),
        (3580, 3629),
        (3640, 3659),
        (3690, 3819),
    ),
    "insurance": ((6300, 6499),),
    "leisure-restaurants": ((5810, 5819), (7000, 7099), (7900, 7999)),
    "media": ((2700, 2799), (4830, 4849), (7310, 7319), (7800, 7899)),
    "medical-devices": ((3840, 3851),),
    "mining": ((1000, 1299), (1400, 1499)),
    "oil-gas": ((1300, 1399), (2900, 2999), (3533, 3533), (4600, 4699), (4922, 4922)),
    "real-estate": ((6500, 6599), (6798, 6798)),
    "retail": ((5200, 5809), (5820, 5999)),
    "semiconductors": ((3674, 3674),),
    "software": ((7370, 7379),),
    "telecom": ((4800, 4829), (4850, 4899)),
    "transport": ((4000, 4599), (4700, 4799)),
    "utilities": ((4900, 4921), (4923, 4949)),
    "wholesale": ((5000, 5199),),
}


class QueryError(ValueError):
    """A filter that cannot be applied; the message says what to use instead."""


def _did_you_mean(word: str, known: Sequence[str]) -> str:
    close = difflib.get_close_matches(word.lower(), [k.lower() for k in known], n=1, cutoff=0.6)
    for k in known:
        if close and k.lower() == close[0]:
            return f"; did you mean {k!r}?"
    return ""


def parse_years(text: str) -> range:
    """``2024`` or ``2022-2025`` as a range of filing years."""
    match = re.fullmatch(r"\s*(\d{4})\s*(?:[-–:]\s*(\d{4})\s*)?", text)
    if not match:
        raise QueryError(f"cannot read years {text!r}; write 2024 or 2022-2025")
    first, last = int(match[1]), int(match[2] or match[1])
    if last < first:
        raise QueryError(f"years {text!r} run backwards; write {last}-{first}")
    return range(first, last + 1)


def resolve_field(name: str, known: Sequence[str] = FIELDS) -> str:
    """Field name with ``-`` or spaces for ``_`` accepted."""
    key = re.sub(r"[\s-]+", "_", name.strip().lower())
    if key in known:
        return key
    raise QueryError(
        f"unknown field {name!r}{_did_you_mean(key, known)} (fields: {', '.join(known)})"
    )


def resolve_sector(name: str) -> str:
    """Sector name in the spelling of :data:`SECTORS`."""
    key = re.sub(r"[\s_&]+", "-", name.strip().lower())
    if key in SECTORS:
        return key
    raise QueryError(
        f"unknown sector {name!r}{_did_you_mean(key, list(SECTORS))} "
        f"(sectors: {', '.join(SECTORS)})"
    )


def resolve_name(name: str, known: Iterable[str], what: str) -> str:
    """The one entry of ``known`` that ``name`` stands for; a unique part of it is enough."""
    options = sorted({str(k) for k in known if str(k)})
    lowered = name.strip().lower()
    exact = [k for k in options if k.lower() == lowered]
    part = exact or [k for k in options if lowered and lowered in k.lower()]
    if len(part) == 1:
        return part[0]
    if part:
        raise QueryError(f"{what} {name!r} is ambiguous: {', '.join(part)}")
    raise QueryError(f"unknown {what} {name!r}{_did_you_mean(name, options)}")


def sector_label(name: str) -> str:
    """Sector with its SIC ranges, for output: ``software (SIC 7370-7379)``."""
    spans = ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in SECTORS[name])
    return f"{name} (SIC {spans})"


def sector_title(name: str) -> str:
    """Sector name for headings and tables: ``Oil and gas``."""
    pairs = ("chemicals-materials", "leisure-restaurants", "oil-gas")
    return name.replace("-", " and " if name in pairs else " ").capitalize()


def in_sector(sic: pd.Series, name: str) -> pd.Series:
    """Which SIC codes belong to a sector (a missing code belongs to none)."""
    codes = pd.to_numeric(sic, errors="coerce")
    mask = pd.Series(False, index=sic.index)
    for low, high in SECTORS[name]:
        mask |= codes.between(low, high)
    return mask


def in_sic(sic: pd.Series, prefix: str) -> pd.Series:
    """Which SIC codes start with ``prefix``; several prefixes are separated by commas."""
    parts = tuple(p.strip() for p in prefix.split(",") if p.strip())
    if not parts or not all(re.fullmatch(r"\d{1,4}", p) for p in parts):
        raise QueryError(f"cannot read SIC code {prefix!r}; write 7372, 737 or 7372,7374")
    return sic.fillna("").astype(str).str.startswith(parts)


def filter_facts(
    facts: pd.DataFrame,
    *,
    fields: Sequence[str] | None = None,
    years: Iterable[int] | None = None,
    sic: str | None = None,
    sector: str | None = None,
    advisor: str | None = None,
    analysis: str | None = None,
    subject: str | None = None,
    metric: str | None = None,
) -> pd.DataFrame:
    """Rows of the fact table that pass every given filter.

    Names may be abbreviated as long as they stay unique (``advisor="goldman"``). ``years``
    refers to the first proxy of the deal, so a deal with an amended proxy counts once.
    Raises :class:`QueryError` with a suggestion for an unknown name.
    """
    mask = pd.Series(True, index=facts.index)
    if fields:
        mask &= facts["field"].isin([resolve_field(f) for f in fields])
    if years is not None:
        mask &= facts.groupby("deal_id")["year"].transform("min").isin(list(years))
    if sic is not None:
        mask &= in_sic(facts["sic"], sic)
    if sector is not None:
        mask &= in_sector(facts["sic"], resolve_sector(sector))
    if advisor is not None:
        mask &= facts["advisor"] == resolve_name(advisor, facts["advisor"].unique(), "advisor")
    if analysis is not None:
        mask &= facts["analysis"] == resolve_name(analysis, facts["analysis"].unique(), "analysis")
    if subject is not None:
        mask &= facts["subject"] == resolve_name(subject, SUBJECTS, "subject")
    if metric is not None:
        mask &= facts["metric"] == resolve_name(metric, facts["metric"].unique(), "metric")
    return facts[mask]


EXPORT_FORMATS = (".csv", ".parquet", ".json")


def check_export_name(path: str | Path) -> Path:
    """The path, if its extension names a format that can be written."""
    path = Path(path)
    if path.suffix.lower() not in EXPORT_FORMATS:
        raise QueryError(
            f"cannot write {path.name!r}; use a name ending in .csv, .parquet or .json"
        )
    return path


def write_table(frame: pd.DataFrame, path: str | Path) -> Path:
    """Write rows as CSV, Parquet or JSON (a list of records), chosen by the file extension."""
    path = check_export_name(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        frame.to_csv(path, index=False)
    elif suffix == ".parquet":
        frame.to_parquet(path, index=False)
    else:
        frame.to_json(path, orient="records", indent=2, force_ascii=False)
    return path
