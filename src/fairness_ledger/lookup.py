"""Find deals by accession number, trading symbol or company name.

A deal is found by the symbol the company had when it filed the proxy (``symbol``), by its
present ticker (``tickers``, empty for most acquired companies), by the name at the time of the
filing (``company``) and by the present name in the SEC record (``current_name``). A joint
proxy, which both parties file, is one deal and is found under either company. Case,
punctuation, legal suffixes ("Inc.", "Corp") and state marks ("/DE/") do not matter.
"""

from __future__ import annotations

import difflib
import re
import string
import unicodedata
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Any

import pandas as pd

UNNAMED = frozenset({"", "unattributed", "joint"})
_ACCESSION = re.compile(r"^(\d{10})-?(\d{2})-?(\d{6})$")
_STATE_MARK = re.compile(r"\s*[\\/]\s*[A-Za-z]{2,4}\s*[\\/]?\s*$")
_SUFFIXES = re.compile(
    r"(?<=\w)(?: (?:inc|incorporated|corp|corporation|co|company|ltd|limited"
    r"|llc|ll?p|plc|nv|sa|ag|se))+$"
)
_KEEP_UPPER = re.compile(r"(?:LLC|LL?P|PLC|NV|SA|AG|SE|USA?|I{2,3}|IV|REIT|KBW)[.,]?")


@dataclass(frozen=True)
class DealMatch:
    """One deal that matches a query, with what is needed to tell it from the others."""

    deal_id: str
    filing_date: str
    company: str
    present_name: str
    symbol: str
    tickers: str
    advisors: tuple[str, ...]
    n_facts: int
    matched_by: str
    joint_with: tuple[str, ...] = ()
    """The other companies that filed the same joint proxy."""

    def to_dict(self) -> dict[str, Any]:
        row = asdict(self)
        row["advisors"] = list(self.advisors)
        row["joint_with"] = list(self.joint_with)
        return row


def display_name(name: str) -> str:
    """Company name for output: state marks removed, all-capitals names in title case."""
    text = _STATE_MARK.sub("", str(name)).strip()
    if not text.isupper():
        return text
    words = [w if _KEEP_UPPER.fullmatch(w) else string.capwords(w) for w in text.split()]
    return " ".join(words)


def fold(name: str) -> str:
    """Comparison form of a name: lower case, no punctuation, accents or legal suffix."""
    text = _STATE_MARK.sub("", str(name))
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"['.]", "", text.replace("&", " and "))
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return _SUFFIXES.sub("", re.sub(r"^the (?=\w)", "", text))


def _symbol(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def company_names(deal_filings: pd.DataFrame) -> list[str]:
    """Names of the companies that filed the proxy of a deal, in the order of their filings.

    One name per company, the one of its latest filing: more than one for a joint proxy.
    """
    ordered = deal_filings.sort_values(["file_date", "accession"], kind="mergesort")
    if "cik" not in ordered:
        return [display_name(str(ordered["company"].iloc[-1]))]
    names = {str(r.cik): display_name(str(r.company)) for r in ordered.itertuples()}
    return list(dict.fromkeys(names.values()))


def deal_name(deal_filings: pd.DataFrame) -> str:
    """Name of a deal for output: the company, or both companies of a joint proxy."""
    return " / ".join(company_names(deal_filings))


def _parties(filings: pd.DataFrame) -> pd.DataFrame:
    """One row per deal and filing company (its first filing) with its names and symbols."""
    ordered = filings.sort_values(["file_date", "accession"], kind="mergesort")
    keys = ["deal_id", "cik"] if "cik" in ordered else ["deal_id"]
    columns = ["deal_id", "file_date", "company", "current_name", "tickers"]
    if "symbol" in ordered:
        columns.append("symbol")
    table = ordered.drop_duplicates(keys)[columns].astype(object).fillna("").astype(str)
    if "symbol" not in table:
        table["symbol"] = ""
    return table.reset_index(drop=True)


def deal_table(facts: pd.DataFrame, filings: pd.DataFrame) -> pd.DataFrame:
    """One row per deal (first filing) with names, symbols, advisors and number of facts.

    ``joint_with`` holds the names of the other companies that filed the same joint proxy.
    """
    parties = _parties(filings)
    table = parties.drop_duplicates("deal_id").set_index("deal_id")
    others = parties[parties["deal_id"].duplicated()].groupby("deal_id")["company"].agg(tuple)
    table["joint_with"] = [others.get(d, ()) for d in table.index]
    named = facts.loc[~facts["advisor"].isin(UNNAMED), ["deal_id", "advisor"]].drop_duplicates()
    advisors = named.sort_values("advisor").groupby("deal_id")["advisor"].agg(tuple)
    table["advisors"] = [advisors.get(d, ()) for d in table.index]
    counts = facts.groupby("deal_id").size()
    table["n_facts"] = [int(counts.get(d, 0)) for d in table.index]
    return table.reset_index()


def _tiers(table: pd.DataFrame, query: str) -> Iterable[tuple[str, pd.Series]]:
    """Match rules from exact to loose: ``(what matched, mask over the rows of the table)``."""
    symbol = _symbol(query)
    folded = fold(query)
    company, present = table["company"].map(fold), table["current_name"].map(fold)
    if symbol:
        yield "symbol", table["symbol"].map(_symbol) == symbol
        yield (
            "present ticker",
            table["tickers"].map(lambda t: symbol in {_symbol(x) for x in t.split(",")}),
        )
    if not folded:
        return
    yield "name", company == folded
    yield "present name", present == folded
    phrase = re.compile(rf"\b{re.escape(folded)}\b")
    words = folded.split()

    def by_prefix(name: str) -> bool:
        tokens = name.split()
        return all(any(t.startswith(w) for t in tokens) for w in words)

    joined = folded.replace(" ", "")
    for test in (
        lambda name: phrase.search(name) is not None,
        by_prefix,
        lambda name: len(joined) >= 3 and joined in name.replace(" ", ""),
    ):
        yield "part of name", company.map(test)
        yield "part of present name", present.map(test)


_EXACT = ("symbol", "present ticker", "name", "present name")


def find_deals(
    query: str,
    facts: pd.DataFrame,
    filings: pd.DataFrame,
    years: Iterable[int] | None = None,
    widen: bool = False,
) -> list[DealMatch]:
    """Deals that match ``query``, newest first.

    Exact matches (accession number, symbol, ticker, full name) come before partial names, and
    a looser rule is used only if the stricter ones find nothing. With ``widen`` every rule is
    applied, which is what ``fairness-ledger search`` lists.
    """
    q = query.strip()
    table = deal_table(facts, filings)
    if years is not None:
        wanted = {str(y) for y in years}
        table = table[table["file_date"].str[:4].isin(wanted)].reset_index(drop=True)
    accession = _ACCESSION.match(q.split(":")[0])
    if accession:
        number = "-".join(accession.groups())
        ids = set(filings.loc[filings["accession"] == number, "deal_id"])
        return _matches(table, dict.fromkeys(ids, "accession"))
    parties = _parties(filings)
    parties = parties[parties["deal_id"].isin(table["deal_id"])]
    found: dict[str, str] = {}
    stage = ""
    for label, mask in _tiers(parties, q):
        level = "exact" if label in _EXACT else "partial"
        if found and not widen and (level == "partial" and stage == "exact"):
            break
        if found and not widen and level == "partial" and label == "part of name":
            break  # the previous partial rule (company and present name) already matched
        for deal_id in parties.loc[mask, "deal_id"]:
            found.setdefault(str(deal_id), label)
        if found and not stage:
            stage = level
    return _matches(table, found)


def _matches(table: pd.DataFrame, found: dict[str, str]) -> list[DealMatch]:
    rows = table[table["deal_id"].isin(list(found))]
    out = [
        DealMatch(
            deal_id=str(r["deal_id"]),
            filing_date=str(r["file_date"]),
            company=str(r["company"]),
            present_name=str(r["current_name"]),
            symbol=str(r["symbol"]),
            tickers=str(r["tickers"]),
            advisors=tuple(r["advisors"]),
            n_facts=int(r["n_facts"]),
            matched_by=found[str(r["deal_id"])],
            joint_with=tuple(display_name(name) for name in r["joint_with"]),
        )
        for r in rows.to_dict("records")
    ]
    return sorted(out, key=lambda m: (m.filing_date, m.deal_id), reverse=True)


def suggest(query: str, filings: pd.DataFrame, n: int = 5) -> list[str]:
    """Company names close to a query that matched nothing (spelling mistakes)."""
    folded = fold(query)
    if not folded:
        return []
    names: dict[str, str] = {}
    for column in ("company", "current_name"):
        for name in filings[column].dropna().astype(str):
            names.setdefault(fold(name), display_name(name))
    scores: dict[str, float] = {}
    matcher = difflib.SequenceMatcher(b=folded)
    width = len(folded.split())
    for name in names:
        head = " ".join(name.split()[:width])
        for candidate in {name, head}:
            matcher.set_seq1(candidate)
            if matcher.real_quick_ratio() > 0.7 and matcher.quick_ratio() > 0.7:
                scores[name] = max(scores.get(name, 0.0), matcher.ratio())
    best = sorted((s, name) for name, s in scores.items() if s > 0.7)[::-1][:n]
    return [names[name] for _, name in best]
