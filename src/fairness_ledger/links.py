"""Links from a fact to its sentence in the filing on sec.gov.

A link has two parts: the address of the filing's main document in the EDGAR archive and
a *text fragment* (``#:~:text=...``), which current browsers use to scroll to a passage and
highlight it. The fragment is built from the verbatim snippet stored with the fact:

* it names the words around the value (``start``) and, for a longer sentence, the last words
  of the snippet (``start,end``), so that page breaks inside the sentence do not matter;
* words that a 300-character snippet may have cut in half are left out, because browsers
  match whole words only;
* every reserved character is percent-encoded, including ``-``, ``,`` and ``&``, which have a
  meaning of their own inside a fragment;
* table rows (cells joined by ``|``) get no fragment, because the passage is not contiguous
  text in the page. The link then opens the filing at the top.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

import pandas as pd

ARCHIVE = "https://www.sec.gov/Archives/edgar/data"
CUT_LENGTH = 280  # snippets this long may start or end inside a word (limit: 300 characters)
MAX_WHOLE = 12  # up to this many words the passage is given in full
BEFORE, AFTER, TAIL = 5, 2, 5  # words kept before the value, after it, and at the end


def filing_url(cik: str | int, accession: str, filename: str) -> str:
    """Address of a filing's main document in the EDGAR archive."""
    number = str(cik).strip().lstrip("0")
    folder = accession.replace("-", "")
    return f"{ARCHIVE}/{number}/{folder}/{quote(filename)}"


def _encode(text: str) -> str:
    return quote(text, safe="").replace("-", "%2D")


def text_fragment(snippet: str, raw_low: str = "", raw_high: str = "") -> str:
    """Text fragment that points at ``snippet``, or ``""`` if none can match.

    ``raw_low`` and ``raw_high`` are the endpoints as written in the filing; they anchor the
    fragment at the value, which makes it specific where a phrase recurs in the document.
    """
    if "|" in snippet:
        return ""
    words = snippet.split()
    if len(snippet) >= CUT_LENGTH:
        words = words[1:-1]
    if len(words) < 3:
        return ""
    if len(words) <= MAX_WHOLE:
        return "#:~:text=" + _encode(" ".join(words))
    first = _word_with(words, raw_low, 0)
    last = _word_with(words, raw_high, first)
    start = max(0, first - BEFORE)
    stop = min(len(words), last + 1 + AFTER)
    if len(words) - stop < TAIL:
        stop = len(words)
    head = " ".join(words[start:stop])
    if stop == len(words):
        return "#:~:text=" + _encode(head)
    return "#:~:text=" + _encode(head) + "," + _encode(" ".join(words[-TAIL:]))


def _word_with(words: list[str], raw: str, start: int) -> int:
    """Index of the first word from ``start`` on that contains ``raw`` (or its first word)."""
    needle = raw.split()[0] if raw.split() else ""
    if needle:
        for i in range(start, len(words)):
            if needle in words[i]:
                return i
    return start


def source_url(fact: Mapping[str, Any] | pd.Series, filename: str | None = None) -> str:
    """Link to the sentence of ``fact`` in the filing it was read from.

    ``fact`` is one row of the fact table. The file name of the filing comes from the row
    (column ``filename``) or from the ``filename`` argument; :func:`fairness_ledger.load` with
    ``links=True`` adds the finished link as column ``source_url`` instead.
    """
    name = filename if filename is not None else str(fact["filename"])
    fragment = text_fragment(
        str(fact["snippet"]), str(fact.get("raw_low", "")), str(fact.get("raw_high", ""))
    )
    return filing_url(fact["cik"], str(fact["accession"]), name) + fragment


def add_links(facts: pd.DataFrame, filings: pd.DataFrame) -> pd.DataFrame:
    """Copy of ``facts`` with a ``source_url`` column."""
    names = dict(zip(filings["accession"], filings["filename"], strict=True))
    out = facts.copy()
    columns = ["accession", "cik", "snippet", "raw_low", "raw_high"]
    out["source_url"] = [
        filing_url(cik, accession, names[accession]) + text_fragment(snippet, low, high)
        if accession in names
        else ""
        for accession, cik, snippet, low, high in facts[columns].itertuples(index=False, name=None)
    ]
    return out
