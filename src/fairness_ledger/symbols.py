"""Trading symbol of the filing company, read from the proxy text.

Proxies state where the shares trade ('our common stock is listed on the NYSE under the
symbol "WFM"'). A merger proxy often names the symbol of the other side too, so a symbol
counts only if the nearest company named before it is the filing company. If the statements
do not agree, no symbol is returned.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from .parties import Parties, find_parties

_HEAD = 1_200_000
_QUOTE = r"[\"'\u201c\u201d\u2018\u2019]{1,2}"
_NAME = r"[A-Z][A-Z0-9]{0,5}(?:[.\-/ ][A-Z]{1,3})?"
_QUOTED = rf"{_QUOTE}\s?(?:{_NAME})\s?[.,;:]?\s?{_QUOTE}"
_STATEMENT = re.compile(
    r"\b(?:symbols?|tickers?)(?:\s*(?::|of|is|was|are|,))?\s*"
    rf"(?P<list>{_QUOTED}(?:\s*(?:,\s*(?:and\s+)?|and\s+|or\s+)?{_QUOTED}){{0,5}})"
)
_ONE_SYMBOL = re.compile(rf"{_QUOTE}\s?(?P<symbol>{_NAME})\s?[.,;:]?\s?{_QUOTE}")
_SHARE_WORDS = r"(?i:stock|shares?|units?|securities|ADSs?)\b"
_OWN_SHARES = re.compile(
    rf"\b(?i:our|(?:the\s+)?company(?:['\u2019]s)?)\s+(?:[\w-]+\s+){{0,4}}?{_SHARE_WORDS}"
    rf"|\b(?i:shares?)\s+of\s+(?i:our|the\s+company)\b"
)
# "The Common Stock is quoted on ...": no owner named, so the statement only counts if the
# text has no better one
_BARE_SHARES = re.compile(
    r"(?:^|[.\n]\s*|\band\s+)(?:Shares\s+of\s+)?(?:[Tt]he\s+)?(?:Class\s+A\s+)?"
    r"(?i:common|ordinary)\s+(?i:stock|shares|units)\b"
)
_SECURITY = re.compile(
    r"\b(?P<other>preferred|preference|depositary\s+shares|warrants?|notes|debentures|rights|units)\b|"
    r"\b(?P<share>(?:common|ordinary|capital)\s+(?:stock|shares?|units)|class\s+[A-C]\b|shares?|stock)\b",
    re.I,
)
# a listing that starts, ends or changes with the transaction is not the present symbol
_NOT_PRESENT = re.compile(
    r"\bwill\b(?!\s+continue)|\bwould\b|\bexpect|\bto\s+be\s+(?:listed|traded|quoted)|\bappl(?:y|ied|ication)\b|"
    r"\bfollowing\s+the\b|\bafter\s+the\b|\bupon\s+(?:the\s+)?(?:completion|closing|consummation)|"
    r"\bformerly\b|\bpreviously\b|\bprior\s+to\s+(?:that|such|the\s+name)|\bnew\s+(?:ticker|trading|symbol)|"
    r"\bbegan\s+trading|\bchang(?:e|ed|ing)\b",
    re.I,
)
_SPLIT = re.compile(r"(?<=[.;?!\"\u201d])\s+(?=[A-Z])|\n|;")


@dataclass(frozen=True)
class Symbol:
    """A trading symbol with its place in the normalised filing text."""

    symbol: str
    start: int
    end: int
    snippet: str


def _clause_start(text: str, position: int, reach: int = 420) -> int:
    floor = max(0, position - reach)
    breaks = [m.end() for m in _SPLIT.finditer(text, floor, position)]
    return breaks[-1] if breaks else floor


def _owners(text: str, start: int, end: int, parties: Parties) -> list[tuple[int, bool]]:
    """(position, is the filing company) of every company named with its shares."""
    out = [
        (m.start(), parties.role_of(m) == parties.filer_role)
        for m in parties.pattern.finditer(text, start, end)
    ]
    out += [(m.start(), True) for m in _OWN_SHARES.finditer(text, start, end)]
    out.sort()
    merged: list[tuple[int, bool]] = []
    for item in out:
        if not merged or merged[-1][1] != item[1]:
            merged.append(item)
    return merged


def _pick(listed: list[re.Match[str]], text: str, start: int, end: int, parties: Parties) -> int:
    """Index of the filing company's share symbol in one statement, or -1."""
    owners = _owners(text, start, end, parties)
    if not owners:
        return -1
    if len(listed) == 1:
        own = owners[-1][1]
        begin = owners[-1][0] if len(owners) > 1 else start  # "the common stock of Lakeland"
        kinds = {m.lastgroup for m in _SECURITY.finditer(text, begin, end)}
        # "NewBridge (trading symbol "NBBC")" names no security
        bracket = bool(re.search(r"\(\s*(?:[\w-]+\s+){0,3}$", text[max(start, end - 40) : end]))
        return 0 if own and "other" not in kinds and ("share" in kinds or bracket) else -1
    if len(owners) == len(listed):  # "A common stock and B common stock ... "A" and "B"""
        mine = [i for i, (_, own) in enumerate(owners) if own]
        return mine[0] if len(mine) == 1 else -1
    if len(owners) == 1 and owners[0][1]:
        return _shortest_stem(listed)
    return -1


def _shortest_stem(listed: list[re.Match[str]]) -> int:
    """The share among "MITAU", "MITA" and "MITAW" (units, shares and warrants), or -1."""
    names = [m.group("symbol") for m in listed]
    for i, name in enumerate(names):
        if all(other.startswith(name) for other in names):
            return i
    return -1


def find_symbol(text: str, company: str, parties: Parties | None = None) -> Symbol | None:
    """Symbol under which the shares of the filing company trade, if the text is clear.

    Parameters
    ----------
    text
        Normalised filing text.
    company
        Name of the filing company in the filing catalog.
    parties
        Names of the two sides, if already resolved.

    Returns
    -------
    Symbol or None
        The symbol that most statements about the filing company's own shares name, with
        the span and snippet of the first of them. ``None`` if there is no such statement
        or if two symbols are named about equally often.
    """
    parties = parties or find_parties(text, company)
    named: Counter[str] = Counter()
    bare: Counter[str] = Counter()
    first: dict[str, Symbol] = {}
    others: set[str] = set()
    floor = 0
    for m in _STATEMENT.finditer(text, 0, min(len(text), _HEAD)):
        start = max(floor, _clause_start(text, m.start()))
        floor = m.end()
        if _NOT_PRESENT.search(text, start, m.end()):
            continue
        listed = list(_ONE_SYMBOL.finditer(text, m.start("list"), m.end("list")))
        index = _pick(listed, text, start, m.start(), parties)
        votes = named
        if index < 0:
            owners = _owners(text, start, m.start(), parties)
            if owners or not _BARE_SHARES.search(text[max(0, start - 1) : m.start()]):
                if owners and not any(own for _, own in owners):
                    others.update(x.group("symbol") for x in listed)
                continue
            votes, index = bare, _shortest_stem(listed)
            if index < 0:
                continue
        hit = listed[index]
        name = hit.group("symbol")
        votes[name] += 1
        left = max(start, m.start() - 200)
        snippet = " ".join(text[left : m.end()].split())
        first.setdefault(name, Symbol(name, hit.start("symbol"), hit.end("symbol"), snippet))
    ranked = named.most_common(2)
    if not ranked:
        ranked = [(name, count) for name, count in bare.most_common() if name not in others]
        return first[ranked[0][0]] if len(ranked) == 1 else None
    if len(ranked) == 2 and ranked[1][1] * 2 > ranked[0][1]:
        return None
    return first[ranked[0][0]]
