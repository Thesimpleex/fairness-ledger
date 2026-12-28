"""Build, write and load the released dataset of extracted facts.

One row per admitted fact. Every row carries its provenance: accession number, character
span in the normalised text, a verbatim snippet, and the SHA-256 of that text so a reader
can re-derive the span from the SEC filing (``fairness-ledger verify``).
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Callable, Collection, Iterable, Sequence
from pathlib import Path

import pandas as pd

from .consistency import add_flags
from .corrections import apply_corrections
from .deals import Deal, Filing
from .document import html_to_document
from .edgar import read_cached_filing
from .extract import Extraction, Fact, extract_document
from .versions import mark_current
from .workers import process_pool

CORE_FIELDS = (
    "discount_rate",
    "terminal_growth",
    "exit_multiple",
    "implied_growth",
    "implied_multiple",
)

READ_ATTRIBUTES = ("advisor", "analysis", "subject", "metric", "valuation_date")

COLUMNS: dict[str, str] = {
    "fact_id": (
        "Unique identifier: accession number, field as extracted and span start; '-2', '-3' "
        "follow if several values share one span (members of an enumeration)."
    ),
    "deal_id": (
        "Accession number of the first filing of the transaction (amended proxies and the "
        "filings of both companies of a joint proxy share it)."
    ),
    "accession": "SEC accession number of the filing the value was read from.",
    "cik": "CIK of the filing company (the target in most proxies).",
    "company": "Company name at the time of the filing.",
    "sic": "SIC code from the SEC submissions record.",
    "filing_date": "Filing date (ISO).",
    "year": "Filing year.",
    "field": (
        "discount_rate, terminal_growth, exit_multiple, implied_growth (perpetuity growth implied "
        "by an exit multiple), implied_multiple (terminal multiple implied by a perpetuity "
        "growth rate), value_per_share (implied equity value per share of a valuation analysis; "
        "see analysis), "
        "offer_price (cash per share), fee_total, fee_opinion, fee_contingent."
    ),
    "low": "Lower end of the stated range (equal to ``high`` for a point value).",
    "high": "Upper end of the stated range.",
    "unit": "pct (percent), x (multiple), usd (dollars per share) or usd_million.",
    "tier": (
        "core (discount rate, terminal growth, exit multiple and their implied counterparts) or "
        "auxiliary (values per share, fees, offer price)."
    ),
    "is_point": "True if the filing states a single value.",
    "advisor": "Financial advisor performing the analysis (lexicon) or 'unattributed'.",
    "subject": "target, acquirer, pro_forma or unspecified (relative to the transaction).",
    "analysis": (
        "dcf, ddm, pv_future_price, nav, comps (selected public companies), precedents (selected "
        "transactions), premiums (premiums paid), lbo, sotp (sum of the parts), other; empty for "
        "fees and the offer price."
    ),
    "region": (
        "Where the value stands: opinion (summary of an advisor's analyses), background (history "
        "of the merger), context (a passage about a valuation outside both) or other."
    ),
    "metric": "Metric of an exit multiple: EBITDA, P/E, book value, FCF, ... (if stated).",
    "valuation_date": "Discounting date stated in the same sentence (ISO), if any.",
    "layout": "sentence or table: where in the filing the value stands.",
    "flags": "Semicolon-separated soft consistency flags (see docs/methodology.md).",
    "corrected": (
        "Attributes corrected after an automated check, with the extracted value "
        "('analysis=dcf'); empty for facts as extracted (see data/corrections.csv)."
    ),
    "n_filings": "Number of filings of the deal that contain the same statement.",
    "current": (
        "True if the current proxy of the deal contains the statement, False if only an earlier "
        "proxy does (the copies of a joint proxy are one version)."
    ),
    "span_start": "Start of the value phrase in the normalised filing text.",
    "span_end": "End (exclusive) of the value phrase.",
    "snippet_start": "Start of the verbatim snippet in the normalised text.",
    "snippet_end": "End (exclusive) of the snippet window.",
    "snippet": "Verbatim sentence-level snippet (whitespace collapsed, at most 300 characters).",
    "raw_low": "Lower endpoint as written in the filing.",
    "raw_high": "Upper endpoint as written in the filing.",
    "doc_sha256": "SHA-256 of the normalised text the span refers to.",
}


def _process(args: tuple[Filing, str, str]) -> tuple[str, str, list[Fact], dict[str, int]]:
    filing, raw_dir, deal_id = args
    raw = read_cached_filing(Path(raw_dir) / "filings" / filing.accession / f"{filing.filename}.gz")
    doc = html_to_document(filing.accession, raw)
    result: Extraction = extract_document(doc, filing.company)
    reasons: dict[str, int] = {}
    for r in result.rejections:
        reasons[r.reason] = reasons.get(r.reason, 0) + 1
    return filing.accession, deal_id, result.facts, reasons


def build_dataset(
    deals: Iterable[Deal],
    raw_dir: str | Path = "data/raw",
    workers: int | None = None,
    progress: Callable[[int, int], None] | None = None,
    only: Sequence[str] | None = None,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Extract facts from every cached filing of ``deals`` and de-duplicate within deals.

    Returns the fact table and the total rejection counts by reason.
    """
    deals = list(deals)
    jobs = [
        (f, str(raw_dir), d.deal_id)
        for d in deals
        for f in d.filings
        if only is None or f.accession in only
    ]
    meta = {f.accession: f for d in deals for f in d.filings}
    rows: list[dict[str, object]] = []
    totals: dict[str, int] = {}
    with process_pool(workers) as pool:
        for i, (accession, deal_id, facts, reasons) in enumerate(
            pool.map(_process, jobs, chunksize=4), 1
        ):
            f = meta[accession]
            for fact in facts:
                row = fact.to_row()
                row.update(
                    deal_id=deal_id,
                    cik=f.cik,
                    company=f.company,
                    sic=f.sic,
                    filing_date=f.file_date,
                    year=f.year,
                )
                rows.append(row)
            for k, v in reasons.items():
                totals[k] = totals.get(k, 0) + v
            if progress:
                progress(i, len(jobs))
    return finalize(pd.DataFrame(rows)), totals


def finalize(frame: pd.DataFrame) -> pd.DataFrame:
    """Add identifiers and flags, drop repeats within a filing and across filings of one deal."""
    if frame.empty:
        return pd.DataFrame(columns=list(COLUMNS))
    frame = frame.copy()
    frame["is_point"] = frame["low"] == frame["high"]
    frame["tier"] = _tier(frame["field"])
    frame = frame.sort_values(["filing_date", "accession", "span_start"], kind="mergesort")
    frame = _drop_repeats(frame).reset_index(drop=True)
    frame["fact_id"] = _fact_ids(frame)
    frame["corrected"] = ""
    return add_flags(frame)[list(COLUMNS)]


def _drop_repeats(frame: pd.DataFrame) -> pd.DataFrame:
    """Keep the first of equal statements and count the filings of the deal that contain it.

    Within a filing two facts are equal if value, attributes and sentence are. Across the filings
    of a deal value and sentence decide: the text is the same, so the attributes read from its
    first filing apply.
    """
    statement = ["deal_id", "field", "low", "high", "snippet"]
    frame = frame.drop_duplicates(["accession", *statement, *READ_ATTRIBUTES], keep="first")
    filings = frame.groupby(statement, dropna=False)["accession"]
    first = frame["accession"] == filings.transform("first")
    frame = frame.assign(
        n_filings=filings.transform("nunique"), current=mark_current(frame, statement)
    )
    return frame[first]


def correct(
    frame: pd.DataFrame, corrections: pd.DataFrame, filings: Collection[str] | None = None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Apply ``data/corrections.csv`` to a built dataset; returns it and the removed facts.

    Facts that a correction makes equal to another one of the same filing are kept once, and the
    flags are computed again. See :func:`fairness_ledger.corrections.apply_corrections`.
    """
    fixed, removed = apply_corrections(frame, corrections, filings)
    same = ["accession", "field", "low", "high", "snippet", *READ_ATTRIBUTES]
    fixed = fixed.drop_duplicates(same, keep="first").reset_index(drop=True)
    fixed["tier"] = _tier(fixed["field"])
    fixed = add_flags(fixed)[list(COLUMNS)]
    return fixed, removed[[*COLUMNS, "reason"]].reset_index(drop=True)


def _tier(field: pd.Series) -> pd.Series:
    return field.map(lambda f: "core" if f in CORE_FIELDS else "auxiliary")


def _fact_ids(frame: pd.DataFrame) -> pd.Series:
    """``accession:field:span_start``, numbered from the second fact on the same span."""
    base = frame["accession"] + ":" + frame["field"] + ":" + frame["span_start"].astype(str)
    order = base.groupby(base).cumcount()
    return base.where(order == 0, base + "-" + (order + 1).astype(str))


def write_dataset(frame: pd.DataFrame, directory: str | Path = "data/release") -> list[Path]:
    """Write ``facts.parquet`` and ``facts.csv`` into ``directory``."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    parquet, csv = directory / "facts.parquet", directory / "facts.csv"
    frame.to_parquet(parquet, index=False)
    frame.to_csv(csv, index=False)
    return [parquet, csv]


DATA_FILES = ("facts.parquet", "facts.csv")


def _has_facts(directory: Path) -> bool:
    return any((directory / name).is_file() for name in DATA_FILES)


def _is_clone(directory: Path) -> bool:
    """Whether ``directory`` is the root of a clone of this project."""
    try:
        text = (directory / "pyproject.toml").read_text(encoding="utf-8")
        return tomllib.loads(text).get("project", {}).get("name") == "fairness-ledger"
    except (OSError, ValueError):
        return False


def default_data_dir() -> Path:
    """Directory of the released dataset if no path is given.

    In this order: ``$FAIRNESS_LEDGER_DATA``; ``data/release`` of a clone (the working
    directory or the repository the package is installed from); the copy inside the package.
    A directory ``data/release`` of another project is not used.
    """
    env = os.environ.get("FAIRNESS_LEDGER_DATA")
    if env:
        return Path(env)
    package = Path(__file__).resolve().parent
    for root in (Path(), package.parents[1]):
        if _is_clone(root) and _has_facts(root / "data" / "release"):
            return root / "data" / "release"
    return package / "data"


def load(path: str | Path | None = None, kind: str = "facts", links: bool = False) -> pd.DataFrame:
    """Load the released dataset.

    Parameters
    ----------
    path
        Directory or file; defaults to :func:`default_data_dir`, which finds the copy that is
        installed with the package.
    kind
        ``"facts"`` (extracted values) or ``"filings"`` (the filing catalog).
    links
        Add the column ``source_url``: a link that opens the filing on sec.gov at the
        sentence the value was read from (facts only, needs the filing catalog next to them).
    """
    if kind not in ("facts", "filings"):
        raise ValueError("kind must be 'facts' or 'filings'")
    if links and kind != "facts":
        raise ValueError("links are available for kind='facts' only")
    base = Path(path) if path is not None else default_data_dir()
    frame = _read_kind(base, kind)
    if links:
        from .links import add_links

        frame = add_links(frame, _read_kind(base.parent if base.is_file() else base, "filings"))
    return frame


def _expected(kind: str) -> list[str]:
    """Columns a table must have; those added in version 0.2.0 may be missing."""
    if kind == "facts":
        return [c for c in COLUMNS if c not in ("layout", "corrected", "current")]
    return ["deal_id", *(k for k in Filing.__dataclass_fields__ if not k.startswith("symbol"))]


def _read_kind(base: Path, kind: str) -> pd.DataFrame:
    names = [base] if base.is_file() else [base / f"{kind}.parquet", base / f"{kind}.csv"]
    path = next((p for p in names if p.is_file()), None)
    if path is None:
        hint = (
            "$FAIRNESS_LEDGER_DATA points there; unset it to use the installed copy"
            if str(base) == os.environ.get("FAIRNESS_LEDGER_DATA")
            else "expected a directory with facts.parquet and filings.csv"
        )
        raise FileNotFoundError(f"no {kind} dataset found in {base} ({hint})")
    if path.suffix == ".parquet":
        frame = pd.read_parquet(path)
    else:
        # the positions of the symbol are whole numbers and empty for some filings
        types = {"cik": "str", "sic": "str", "symbol_start": "Int64", "symbol_end": "Int64"}
        frame = pd.read_csv(path, dtype=types)
    missing = [c for c in _expected(kind) if c not in frame]
    if missing:
        more = f" and {len(missing) - 3} more" if len(missing) > 3 else ""
        raise ValueError(
            f"{path} is no {kind} table of fairness-ledger: "
            f"missing {'column' if len(missing) == 1 else 'columns'} {', '.join(missing[:3])}{more}"
        )
    return frame
