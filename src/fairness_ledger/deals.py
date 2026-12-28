"""Filings, companies and deals.

A merger is often filed more than once. Filings are therefore resolved to *deals*:

* a revised definitive proxy or a supplement under the same form type: filings that share a
  CIK and lie within ``window_days`` of each other form one deal (:func:`group_deals`);
* a joint proxy, one document that both companies file: filings of different companies that
  lie within a few days of each other and share nearly all long paragraphs belong to one deal
  (:func:`join_deals`).
"""

from __future__ import annotations

import re
import zlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from .edgar import Hit

JOINT_DAYS = 7
JOINT_SIMILARITY = 0.8
PARAGRAPH_LENGTH = 200


@dataclass(frozen=True)
class Filing:
    """One definitive proxy document of a target company."""

    accession: str
    filename: str
    form: str
    file_date: str
    cik: str
    company: str
    sic: str = ""
    sic_description: str = ""
    tickers: tuple[str, ...] = ()
    current_name: str = ""
    symbol: str = ""
    symbol_snippet: str = ""
    symbol_start: int | None = None
    symbol_end: int | None = None

    @property
    def year(self) -> int:
        return int(self.file_date[:4])

    def to_row(self) -> dict[str, Any]:
        row = asdict(self)
        row["tickers"] = ",".join(self.tickers)
        for key in ("symbol_start", "symbol_end"):
            row[key] = "" if row[key] is None else row[key]
        return row


@dataclass
class Deal:
    """Filings of one transaction, ordered by filing date.

    The filings of a joint proxy come from different companies; see :attr:`companies`.
    """

    deal_id: str
    filings: list[Filing] = field(default_factory=list)

    @property
    def target(self) -> Filing:
        return self.filings[0]

    @property
    def accessions(self) -> list[str]:
        return [f.accession for f in self.filings]

    @property
    def companies(self) -> list[str]:
        """Names of the filing companies, one per CIK, in the order of their first filing."""
        names: dict[str, str] = {}
        for f in self.filings:
            names.setdefault(f.cik, f.company)
        return list(names.values())


def clean_company_name(display_name: str) -> str:
    """Strip the ``(CIK ...)`` suffix and ticker annotations from an EDGAR display name.

    The display name of a search hit is the company name at the time of the filing.
    """
    name = re.sub(r"\s*\([^)]*\)", "", display_name.split("(CIK")[0])
    return " ".join(name.split()).strip(" ,")


def filing_from_hit(hit: Hit, company: dict[str, Any] | None = None) -> Filing:
    """Build a :class:`Filing`, preferring the submissions record over search metadata."""
    company = company or {}
    cik = hit.ciks[0] if hit.ciks else ""
    current = str(company.get("name") or "")
    name = clean_company_name(hit.names[0]) if hit.names else current
    sic = str(company.get("sic") or (hit.sics[0] if hit.sics else ""))
    return Filing(
        accession=hit.accession,
        filename=hit.filename,
        form=hit.form,
        file_date=hit.file_date,
        cik=cik,
        company=name,
        sic=sic,
        sic_description=str(company.get("sicDescription") or ""),
        tickers=tuple(company.get("tickers") or ()),
        current_name=current,
    )


def group_deals(filings: Iterable[Filing], window_days: int = 270) -> list[Deal]:
    """Group filings of the same company filed within ``window_days`` into deals.

    Parameters
    ----------
    filings
        Filings of any number of companies.
    window_days
        Maximum gap between consecutive filings of one company that still counts
        as the same transaction.

    Returns
    -------
    list of Deal
        Deals ordered by first filing date; ``deal_id`` is the first accession number.
    """
    if window_days <= 0:
        raise ValueError("window_days must be positive")
    ordered = sorted(filings, key=lambda f: (f.file_date, f.accession))
    by_cik: dict[str, list[Deal]] = {}
    deals: list[Deal] = []
    for filing in ordered:
        candidates = by_cik.setdefault(filing.cik, [])
        current = candidates[-1] if candidates else None
        if current is not None and _gap_days(current.filings[-1].file_date, filing.file_date) <= (
            window_days
        ):
            current.filings.append(filing)
            continue
        deal = Deal(deal_id=filing.accession, filings=[filing])
        candidates.append(deal)
        deals.append(deal)
    return deals


def paragraph_prints(text: str) -> frozenset[int]:
    """Checksums of the paragraphs with more than ``PARAGRAPH_LENGTH`` characters."""
    return frozenset(
        zlib.crc32(line.encode("utf-8"))
        for line in text.split("\n")
        if len(line) > PARAGRAPH_LENGTH
    )


def similarity(a: frozenset[int], b: frozenset[int]) -> float:
    """Share of the long paragraphs of two texts that both contain (Jaccard index)."""
    return len(a & b) / len(a | b) if a and b else 0.0


def join_deals(deals: Iterable[Deal], prints: Mapping[str, frozenset[int]]) -> list[Deal]:
    """Merge deals that are two filings of the same joint proxy.

    Two deals are merged if they contain filings of different companies, filed at most
    ``JOINT_DAYS`` apart, whose texts share at least ``JOINT_SIMILARITY`` of their long
    paragraphs. Proxies that only follow the same template (partnerships of one sponsor) or
    that contain another proxy as an annex share far fewer.

    Parameters
    ----------
    deals
        Deals as grouped by :func:`group_deals`.
    prints
        :func:`paragraph_prints` of every filing by accession number.

    Returns
    -------
    list of Deal
        Deals ordered by first filing date; the ``deal_id`` of a merged deal is its first
        accession number.
    """
    deals = list(deals)
    home = {f.accession: i for i, d in enumerate(deals) for f in d.filings}
    group = list(range(len(deals)))
    ordered = sorted(
        (f for d in deals for f in d.filings), key=lambda f: (f.file_date, f.accession)
    )
    for i, first in enumerate(ordered):
        for second in ordered[i + 1 :]:
            if _gap_days(first.file_date, second.file_date) > JOINT_DAYS:
                break
            a, b = group[home[first.accession]], group[home[second.accession]]
            if first.cik == second.cik or a == b:
                continue
            pair = prints.get(first.accession), prints.get(second.accession)
            if pair[0] and pair[1] and similarity(pair[0], pair[1]) >= JOINT_SIMILARITY:
                group = [a if g == b else g for g in group]
    merged: dict[int, list[Filing]] = {}
    for deal, g in zip(deals, group, strict=True):
        merged.setdefault(g, []).extend(deal.filings)
    out = []
    for filings in merged.values():
        filings.sort(key=lambda f: (f.file_date, f.accession))
        out.append(Deal(filings[0].accession, filings))
    return sorted(out, key=lambda d: (d.filings[0].file_date, d.deal_id))


def _gap_days(earlier: str, later: str) -> int:
    return (date.fromisoformat(later) - date.fromisoformat(earlier)).days


def deal_index(deals: Sequence[Deal]) -> dict[str, str]:
    """Map every accession number to its deal id."""
    return {f.accession: d.deal_id for d in deals for f in d.filings}
