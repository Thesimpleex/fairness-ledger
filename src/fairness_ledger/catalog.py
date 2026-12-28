"""Build and read the filing catalog: discovery, company metadata, deal grouping."""

from __future__ import annotations

import csv
import sys
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

from .deals import Deal, Filing, filing_from_hit, group_deals, join_deals, paragraph_prints
from .document import html_to_document
from .edgar import DEFAULT_QUERIES, FetchError, SecClient, read_cached_filing
from .symbols import Symbol, find_symbol

CATALOG_FIELDS = [
    "deal_id",
    "accession",
    "filename",
    "form",
    "file_date",
    "cik",
    "company",
    "sic",
    "sic_description",
    "tickers",
    "current_name",
    "symbol",
    "symbol_snippet",
    "symbol_start",
    "symbol_end",
]


def build_catalog(
    client: SecClient,
    years: Iterable[int],
    queries: Sequence[str] = DEFAULT_QUERIES,
    download: bool = True,
    workers: int = 4,
    progress: Callable[[str, int, int], None] | None = None,
) -> list[Deal]:
    """Discover filings, attach company metadata, group into deals, optionally download.

    Parameters
    ----------
    client
        Cached SEC client.
    years
        Filing years to search.
    queries
        Full-text-search phrases; a filing is kept if any of them matches.
    download
        Fetch every discovered document into the cache, recognise joint proxies and read the
        trading symbols.
    workers
        Download threads (the shared rate limiter still bounds requests per second) and
        processes that read the documents.
    progress
        Optional callback ``(stage, done, total)``.
    """
    say = progress or (lambda stage, done, total: None)
    hits = client.discover(years, queries=queries, progress=lambda y, n: say(f"search {y}", n, n))
    ciks = sorted({h.ciks[0] for h in hits if h.ciks})
    companies: dict[str, dict[str, Any]] = {}
    failed: dict[str, str] = {}

    def company(cik: str) -> tuple[str, dict[str, Any]]:
        try:
            return cik, client.submissions(cik)
        except FetchError as exc:
            failed[cik] = str(exc)
            return cik, {}

    with ThreadPoolExecutor(workers) as pool:
        for i, (cik, record) in enumerate(pool.map(company, ciks), 1):
            companies[cik] = record
            say("company metadata", i, len(ciks))
    filings = [filing_from_hit(h, companies.get(h.ciks[0] if h.ciks else "")) for h in hits]
    deals = group_deals(filings)
    if download:
        by_key = {(h.accession, h.filename): h for h in hits}

        def fetch(filing: Filing) -> str:
            client.fetch_filing(by_key[(filing.accession, filing.filename)])
            return filing.accession

        todo = [f for d in deals for f in d.filings]
        with ThreadPoolExecutor(workers) as pool:
            for i, _ in enumerate(pool.map(fetch, todo), 1):
                say("download", i, len(todo))
        deals = join_proxies(deals, client.cache_dir, workers)
        deals = add_symbols(deals, client.cache_dir, workers)
    if failed:
        first = min(failed)
        print(
            f"warning: no company record for {len(failed)} of {len(ciks)} companies, so their SIC "
            f"code, ticker and present name are missing; run fetch again. First: CIK {first}, "
            f"{failed[first]}",
            file=sys.stderr,
        )
    return deals


def write_catalog(deals: Iterable[Deal], path: str | Path) -> None:
    """Write the filing catalog as CSV (one row per filing)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CATALOG_FIELDS)
        writer.writeheader()
        for deal in deals:
            for filing in deal.filings:
                writer.writerow({"deal_id": deal.deal_id, **filing.to_row()})


def read_catalog(path: str | Path) -> list[Deal]:
    """Read a catalog written by :func:`write_catalog`."""
    deals: dict[str, Deal] = {}
    with Path(path).open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            filing = Filing(
                accession=row["accession"],
                filename=row["filename"],
                form=row["form"],
                file_date=row["file_date"],
                cik=row["cik"],
                company=row["company"],
                sic=row["sic"],
                sic_description=row["sic_description"],
                tickers=tuple(t for t in row["tickers"].split(",") if t),
                current_name=row.get("current_name", ""),
                symbol=row.get("symbol") or "",
                symbol_snippet=row.get("symbol_snippet") or "",
                symbol_start=int(row["symbol_start"]) if row.get("symbol_start") else None,
                symbol_end=int(row["symbol_end"]) if row.get("symbol_end") else None,
            )
            deals.setdefault(row["deal_id"], Deal(row["deal_id"])).filings.append(filing)
    return list(deals.values())


def _text_of(filing: Filing, raw_dir: str) -> str:
    path = Path(raw_dir) / "filings" / filing.accession / f"{filing.filename}.gz"
    return html_to_document(filing.accession, read_cached_filing(path)).text


def _prints_of(args: tuple[Filing, str]) -> frozenset[int]:
    return paragraph_prints(_text_of(*args))


def join_proxies(
    deals: Iterable[Deal], raw_dir: str | Path = "data/raw", workers: int | None = None
) -> list[Deal]:
    """Give the filings of a joint proxy one deal id, by comparing the cached proxy texts.

    See :func:`fairness_ledger.deals.join_deals` for the rule.
    """
    deals = list(deals)
    filings = [f for d in deals for f in d.filings]
    with ProcessPoolExecutor(workers) as pool:
        prints = pool.map(_prints_of, [(f, str(raw_dir)) for f in filings], chunksize=8)
        return join_deals(deals, dict(zip((f.accession for f in filings), prints, strict=True)))


def _symbol_of(args: tuple[Filing, str]) -> Symbol | None:
    return find_symbol(_text_of(*args), args[0].company)


def add_symbols(
    deals: Iterable[Deal], raw_dir: str | Path = "data/raw", workers: int | None = None
) -> list[Deal]:
    """Fill the trading symbol of every filing from its cached proxy text.

    The columns ``symbol``, ``symbol_snippet``, ``symbol_start`` and ``symbol_end`` stay
    empty where the text gives no clear answer (see :func:`fairness_ledger.symbols.find_symbol`).
    """
    deals = list(deals)
    filings = [f for d in deals for f in d.filings]
    with ProcessPoolExecutor(workers) as pool:
        found = list(pool.map(_symbol_of, [(f, str(raw_dir)) for f in filings], chunksize=8))
    filled = {
        f.accession: replace(
            f,
            symbol=s.symbol if s else "",
            symbol_snippet=s.snippet if s else "",
            symbol_start=s.start if s else None,
            symbol_end=s.end if s else None,
        )
        for f, s in zip(filings, found, strict=True)
    }
    return [Deal(d.deal_id, [filled[f.accession] for f in d.filings]) for d in deals]
