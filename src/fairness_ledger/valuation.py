"""Valuation analyses of an opinion section and the per-share values they produce.

:class:`AnalysisIndex` cuts an opinion section into analyses ("Selected Companies Analysis",
"Discounted Cash Flow Analysis", ...) from its headings, run-in headings and opening
sentences. :func:`find_per_share_values` reads the implied equity values per share that these
analyses state, in sentences and in tables. Market price ranges, analyst price targets,
exchange ratios, bids and aggregate values are recognised and left out.
"""

from __future__ import annotations

import math
import re
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass

from .deal_terms import Term, sentence_bounds
from .document import Line
from .grammar import DASHES

ANALYSIS_LABELS: dict[str, str] = {
    "dcf": "Discounted cash flow",
    "ddm": "Dividend discount",
    "pv_future_price": "Present value of future share price",
    "nav": "Net asset value",
    "comps": "Selected public companies",
    "precedents": "Selected transactions",
    "premiums": "Premiums paid",
    "lbo": "Leveraged buyout",
    "sotp": "Sum of the parts",
    "other": "Other analysis",
}
# analyses whose per-share ranges are market observations, not valuation results
MARKET = ("price_targets", "trading_range")

# order matters: the first type that matches a heading names it
_TYPES: list[tuple[str, re.Pattern[str]]] = [
    (name, re.compile(pattern, re.I))
    for name, pattern in (
        ("sotp", r"sum[\s-]of[\s-](?:the[\s-])?parts|\bSOTP\b"),
        (
            "price_targets",
            r"price\s+targets?|target\s+(?:stock\s+|share\s+)?prices?|analysts?['\u2019]?\s+(?:\w+\s+){0,3}targets?",
        ),
        (
            "pv_future_price",
            r"present\s+values?\s+of\s+(?:[\w\u2019'-]+\s+){0,5}?future\s+(?:(?:pro|forma|combined|company)\s+)*(?:stock|share|equity|value|unit|trading|price)|"
            r"future\s+(?:stock|share|unit|trading|equity)\s+(?:price|value)|discounted\s+(?:future\s+)?"
            r"(?:equity|share|stock)\s+(?:value|price)|future\s+values?\s+(?:of|per)",
        ),
        (
            "trading_range",
            r"52[\s-]week|historical\s+(?:closing\s+)?(?:stock|share|unit|trading|price|common|market|exchange)|"
            r"trading\s+(?:range|history|price|activity)|(?:stock|share|unit)\s+(?:price|trading)\s+"
            r"(?:performance|history|analysis|range)|\bVWAP\b|volume[\s-]weighted",
        ),
        (
            "lbo",
            r"leveraged\s+(?:buy|recap|acqui)|\bLBO\b|ability[\s-]to[\s-]pay|(?:financial\s+)?sponsor\s+"
            r"(?:ability|analysis|returns)|take[\s-]private\s+analysis",
        ),
        (
            "ddm",
            r"dividends?[\s-]+discount|\bDDM\b|discounted\s+dividend|"
            r"net\s+present\s+value\s+(?:analys[ie]s|per\s+share)",
        ),
        ("nav", r"net\s+asset\s+valu(?:es?|ations?)|\bNAV\b"),
        (
            "premiums",
            r"(?<!deposit\s)(?<!deposits\s)(?<!NAV\s)premi(?:um|a)s?\b"
            r"(?!\s*(?:/|\(|tax\b|written|earned|or\b|to\s+(?:nav|net\s+asset|surplus|book|tangible)))",
        ),
        (
            "dcf",
            r"discounted\s+(?:unlevered\s+|levered\s+|free\s+|future\s+)*cash|\bDCF\b|"
            r"discounted\s+(?:un)?levered|present\s+value\s+analys|intrinsic\s+value",
        ),
        (
            "precedents",
            r"precedents?\b|(?:selected|comparable|relevant|merger|m&a|acquisition|change[\s-]of[\s-]control|"
            r"recent|similar|industry|control)\W+(?:[\w&\u2019'-]+\W+){0,4}?(?:transactions?|mergers|acquisitions|deals)\b|"
            r"transactions?\s+(?:analys|multiples?|comparables)",
        ),
        (
            "comps",
            r"(?:selected|comparable|comparative|peer|guideline|similar)\W+(?:[\w&\u2019'-]+\W+){0,5}?(?:compan(?:y|ies)|"
            r"trading|groups?|banks|institutions|reits|issuers|peers|corporations|partnerships|trusts|mlps|insurers)\b|"
            r"public(?:ly)?[\s-]+(?:traded|trading|compan|comparable|market)|trading\s+(?:multiples?|comparables?|comps|"
            r"analys|companies)|peer\s+(?:group|compan|analys)|compan(?:y|ies)\s+analys|relative\s+valuation|"
            r"multiples?\s+analys",
        ),
        (
            "other",
            r"contribution\s+analys|accretion|dilution|has[\s/-]*gets|exchange\s+ratio|value\s+creation|"
            r"liquidation|pro\s+forma\s+(?:\w+\s+){0,4}analys|break[\s-]?up\s+analys|synerg\w+\s+analys|"
            r"cost\s+approach|returns?\s+analys|financial\s+impact",
        ),
    )
]
_CASH_FLOWS = re.compile(r"present\s+values?\s+of\s[^.;$]{0,120}\bcash\s+flows?\b", re.I)
_DIVIDENDS = re.compile(
    r"present\s+values?\s+of\s+(?:the\s+|its\s+|estimated\s+|projected\s+|future\s+|cash\s+)*dividends?\b",
    re.I,
)
_PRESENT_VALUE = re.compile(r"\bpresent\s+value", re.I)
_CASH_FLOW_TYPES = ("dcf", "ddm", "pv_future_price", "nav", "sotp", "price_targets")
_PERFORMED = re.compile(
    r"\b(?:performed|conducted|undertook|prepared|completed)\s+(?:an?|its|the|two|three|separate|various)?\s*"
    r"(?P<what>[^.;]{0,140}?\banalys[ie]s\b)",
    re.I,
)
_RUN_IN = re.compile(
    r"^[\W\d_]*(?P<head>[^.:\n]{4,150}?)(?:\.|:|\s[\u2013\u2014-]\s|\u2014)(?=\s|\S)"
)
_TITLE_WORDS = re.compile(r"analys|review|range|histor|performance|premi", re.I)
_COLUMN_WORDS = re.compile(r"closing|implied\s+by|reference\s+range|per\s+share\s+price", re.I)
_SMALL = frozenset(
    ["of", "the", "and", "to", "for", "in", "on", "by", "a", "an", "or", "as", "at", "with", "per"]
)


def heading_type(heading: str) -> str:
    """Analysis type named in a heading, or an empty string."""
    for name, pattern in _TYPES:
        if pattern.search(heading):
            return name
    return ""


def _capitalised_share(text: str) -> float:
    words = [w for w in re.findall(r"[A-Za-z][\w\u2019'&-]*", text) if w.lower() not in _SMALL]
    return sum(w[0].isupper() for w in words) / len(words) if words else 0.0


@dataclass(frozen=True)
class Marker:
    """Start of an analysis: a heading or an opening sentence."""

    start: int
    end: int
    kind: str
    heading: bool
    leading: bool = False


class AnalysisIndex:
    """Analysis type by position, from the headings of the document."""

    def __init__(self, text: str, lines: Sequence[Line]) -> None:
        self.text = text
        self.markers: list[Marker] = []
        for line in lines:
            marker = self._marker(line)
            if marker is not None:
                self.markers.append(marker)
        self._starts = [m.start for m in self.markers]

    @staticmethod
    def _heading_kind(heading: str) -> str:
        """Type of a heading; table fragments such as "Closing Trading Price" have none."""
        if "|" in heading or "$" in heading:
            return ""
        kind = heading_type(heading)
        if kind in ("trading_range", "other", "price_targets"):
            titled = _TITLE_WORDS.search(heading) or re.search(r"targets|gets", heading, re.I)
            if not titled or _COLUMN_WORDS.search(heading):
                return ""
        if kind in ("nav", "premiums") and not re.search(
            r"analys|model|approach|valuation|method|net\s+asset\s+value|paid|premia", heading, re.I
        ):
            return ""
        return kind

    def _marker(self, line: Line) -> Marker | None:
        raw = self.text[line.start : min(line.end, line.start + 600)]
        length = line.end - line.start
        if length < 3 or line.linked >= 0.5:
            return None
        if length <= 170 and not re.search(r"\$\s?\d|\d\.\d+x|\d%", raw):
            stripped = raw.strip(" |\u2022*")
            sentence = stripped.endswith((".", ";", ",")) and _capitalised_share(stripped) < 0.6
            if not sentence and (line.bold >= 0.5 or _capitalised_share(stripped) >= 0.6):
                kind = self._heading_kind(stripped)
                return Marker(line.start, line.end, kind, True) if kind else None
        # a table row that swallowed the next heading: "$51.46 | $59.17 | DCF Analysis"
        cell = (
            re.search(r"\d[\s|]+(?P<head>[A-Z][A-Za-z'\u2019&,\s-]{6,100})$", raw)
            if length <= 300
            else None
        )
        if cell and _capitalised_share(cell.group("head")) >= 0.8:
            kind = self._heading_kind(cell.group("head"))
            if kind and "analys" in cell.group("head").lower():
                return Marker(line.start + cell.start("head"), line.end, kind, True)
        run_in = _RUN_IN.match(raw)
        if run_in and _capitalised_share(run_in.group("head")) >= 0.6:
            kind = self._heading_kind(run_in.group("head"))
            if kind:
                return Marker(line.start, line.start + run_in.end(), kind, True)
        performed = _PERFORMED.search(raw[:320])
        if performed:
            kind = heading_type(performed.group("what"))
            if kind:
                leading = performed.start() <= 60 and len(performed.group("what")) <= 60
                return Marker(line.start, line.start + performed.end(), kind, False, leading)
        return None

    def before(self, position: int, floor: int = 0) -> Marker | None:
        """Nearest marker at or before ``position`` and not before ``floor``."""
        i = bisect_right(self._starts, position) - 1
        opening: Marker | None = None
        while (
            i >= 0 and self.markers[i].start >= floor and position - self.markers[i].start < 15000
        ):
            marker = self.markers[i]
            if marker.heading:
                if opening is not None and (
                    opening.leading or marker.kind in ("other", "trading_range")
                ):
                    return opening
                return marker
            opening = opening or marker
            i -= 1
        return opening

    def at(self, position: int, floor: int = 0) -> str:
        """Analysis type that applies at ``position`` (empty if none is recognised)."""
        marker = self.before(position, floor)
        if marker is None:
            return ""
        if marker.kind == "dcf":
            # a "discounted cash flow analysis" of a bank may discount dividends only
            described = self.text[marker.start : max(position, marker.start + 1500)][:2500]
            if _DIVIDENDS.search(described) and not _CASH_FLOWS.search(described):
                return "ddm"
        return marker.kind


_OWN_ANALYSIS = re.compile(
    r"\b(?:performed|conducted|undertook|prepared)\b[^.;$%]{0,80}?\b"
    r"(?P<what>discounted\s+cash\s+flow|dividend\s+discount|returns?|leveraged\s+buyout)\s+"
    r"(?:model\s+)?analys[ei]s\b",
    re.I,
)
_PRICE_TARGETS = _TYPES[1][1]
_PREMIUMS = next(pattern for name, pattern in _TYPES if name == "premiums")


def refine_parameter_analysis(text: str, position: int, kind: str, floor: int) -> str:
    """Analysis type of a discount rate, growth rate or terminal multiple.

    The sentence of the value decides if it names the analysis or discounts analyst price
    targets. Otherwise the heading does. These parameters belong to cash-flow analyses; if
    the heading is of another type (a multiples analysis that precedes an unheaded DCF
    paragraph), the nearest cash-flow marker within the last 2,500 characters is used.
    """
    s, e = sentence_bounds(text, position, 900)
    s = max(s, floor)
    if _PRICE_TARGETS.search(text, s, e):
        return "price_targets"
    own = _OWN_ANALYSIS.search(text, s, position)
    if own:
        return heading_type(own.group("what") + " analysis")
    if kind in _CASH_FLOW_TYPES or kind == "lbo":
        return kind
    best = (-1, "")
    for name, pattern in _TYPES:
        if name not in _CASH_FLOW_TYPES:
            continue
        for m in pattern.finditer(text, max(floor, position - 2500), position):
            best = max(best, (m.start(), name))
    if best[1] or kind:
        return best[1] or kind
    near = text[max(floor, position - 500) : position + 120]
    if _CASH_FLOWS.search(near):
        return "dcf"
    # a single payment, e.g. under a contingent value right, brought to present value
    return "other" if _PRESENT_VALUE.search(near) else ""


_CROSS_REFERENCE = re.compile(
    r"\b(?:caption|captioned|described|above|below|heading|section|entitled|see|under)\b", re.I
)


# "using the same methodology described above in Goldcorp NAV Analysis"
_SAME_METHOD = re.compile(
    r"\bsame\s+methodolog\w+[^.;$]{0,60}?\b(?:in|under)\s+(?P<name>[^.;$]{4,80}?\s+analys[ei]s)\b",
    re.I,
)


def refine_value_analysis(text: str, position: int, kind: str, context: str) -> str:
    """Analysis type of a per-share value: wording next to the value beats the heading.

    A premiums analysis is often described inside a transactions section, and overview
    tables name the method in the row of the value.
    """
    line_start = text.rfind("\n", 0, position) + 1
    row = text[line_start:position]
    own = ""
    if len(row) <= 160 and "|" in row:
        own = heading_type(row)
    if not own:
        named = [
            m
            for m in re.finditer(r"\b([^.;$]{4,110}?)\banalys[ie]s\b", context, re.I)
            if not _CROSS_REFERENCE.search(context, max(0, m.start() - 40), m.end() + 25)
        ]
        kinds = [heading_type(m.group(1) + "analysis") for m in named]
        # an introduction that lists several analyses does not say which one a row belongs to
        if kinds and not (kind in kinds and len(set(kinds) - {""}) > 1):
            own = kinds[-1]
        same = _SAME_METHOD.search(context)
        if same:
            own = heading_type(same.group("name"))
    if own == "dcf" and kind == "ddm":
        return kind
    if own and own not in MARKET and own != "other":
        return own
    if kind in ("precedents", "comps", "other", ""):
        sentence = context[-600:]
        if _PREMIUMS.search(re.sub(r"implied\s+premium", "", sentence)) and not re.search(
            r"multiples?\b|EBITDA|premium\s+tax", sentence, re.I
        ):
            return "premiums"
    return kind


# -- per-share values ---------------------------------------------------------------------

_AMOUNT = r"\d{1,4}(?:,\d{3})*(?:\.\d{1,3})?"
_PER_UNIT = r"(?:\s+per\s+(?:[\w.&\u2019'-]+\s+){0,5}?(?:share|unit|ADS)\b)?"
_CENTS = r"(?!\s*(?:million|billion|thousand|%|percent|x\b|times\b|bps))"
_RANGE = re.compile(
    rf"(?<![\w.])(?:U\.?S\.?\s?)?\$\s?(?:\|\s?)?(?P<lo>{_AMOUNT}){_PER_UNIT}"
    rf"(?:\s+(?:to|through|and|up\s+to|to\s+approximately|to\s+a\s+high\s+of)\s+|\s*(?:\|\s*)?(?:to|[{DASHES}]+)\s*(?:\|\s*)?)"
    rf"(?:approximately\s+)?(?:U\.?S\.?\s?)?(?:\$\s?(?:\|\s?)?)?(?P<hi>{_AMOUNT})(?![\d,]*[\d%]){_CENTS}",
    re.I,
)
_SHARE = re.compile(
    r"\bper[\s-]+(?:[\w.,&\u2019'-]+\s+){0,7}?(?:shares?|units?|ADSs?)\b|\b(?:share|stock|unit)\s+(?:prices?|values?)\b|"
    r"\bper-share\b|\bfor\s+each\s+share\b|\ba\s+share\s+of\b|"
    r"\branges?\s+for\s+[^.;$]{0,60}?\b(?:common|ordinary)\s+(?:stock|shares)\b",
    re.I,
)
_VALUE = re.compile(
    r"\bimpl(?:ied|y|ies|ying)|\bindicat|\billustrative|\bequity\s+values?\b|\breference\s+ranges?\b|"
    r"\bpresent\s+values?\b|\b(?:values?|valuation|prices?)\s+range|\branges?\s+of\s+(?:[\w-]+\s+){0,4}?(?:values?|prices?)|"
    r"\bvalues?\s+(?:indications?\s+)?per\b|\bper\s+share\s+(?:equity\s+)?values?|\bresult(?:ed|ing|s)?\b|\byield|\bderiv|\bnet\s+asset\s+value|"
    r"\bestimated\s+values?|\bproduc(?:ed|ing)|\bvalued\b|\bsuggest",
    re.I,
)
_MARKET = re.compile(
    r"52[\s-]week|\bclosing\s+(?:stock\s+|share\s+|market\s+)?prices?\s+(?:rang|of\s+[^.;]{0,60}?\brang|during|for\s+the)|"
    r"trading\s+(?:range|prices?\s+(?:rang|during|of|for))|traded\s+(?:between|from|at|in)|intra-?day|"
    r"price\s+targets?|target\s+prices?|targets?\s+(?:rang|of)|historical\s+(?:stock|share|trading|closing|high|low)|"
    r"high\s+and\s+low|low\s+(?:and|to)\s+high|lows?\s+and\s+highs?|\bVWAPs?\b|volume[\s-]weighted|"
    r"analysts?['\u2019]?\s+(?:\w+\s+){0,3}(?:estimates|targets)\s+(?:rang|of)",
    re.I,
)
_MARKET_ROW = re.compile(
    r"52[\s-]week|price\s+targets?|target\s+prices?|historical|trading\s+range|high\s+and\s+low|"
    r"(?:stock|share|unit|trading)\s+prices?\s+range|\bpast\s+year\b|"
    r"low\s+(?:and|to)\s+high|\bVWAPs?\b|volume[\s-]weighted|analysts?\b",
    re.I,
)
_NOT_EQUITY = re.compile(
    r"\b(?:reduc|increas|decreas|adjust)ed\s+by\s*(?:approximately\s*)?$|"
    r"hypothetical\s+(?:purchase\s+)?prices?\b[^.;]{0,60}$|"
    r"(?:average|mean)\s+and\s+median\b[^.;]{0,40}$|median\s+and\s+(?:average|mean)\b[^.;]{0,40}$|"
    r"implied\s+consideration\s+value|assumed\s+per\s+[^.;]{0,30}value\s+rang|"
    r"(?<!for\sthe\s)(?<!by\sthe\s)(?<!applying\sthe\s)exchange\s+ratios?\s*(?:reference\s+)?(?:ranges?|of|from|between)?[^.;]{0,30}$|(?<!control\s)\bpremi(?:um|a)s?\b[^.;]{0,30}$|"
    r"dividends?\s+(?:per\s+share\s+)?(?:of|rang\w+)[^.;]{0,30}$|"
    r"(?:earnings|EPS|book\s+value|cash\s+flow|FFO|revenue|EBITDA)\s+per\s+(?:diluted\s+)?share\s+(?:estimates?\s+)?(?:of|rang\w+|was|were|between|guidance|from)[^.;]{0,40}$|"
    r"values?\s+of\s+(?:[\w'-]+\s+){0,6}?synerg(?:y|ies)\b[^.;]{0,40}$|synerg(?:y|ies)\s+(?:of|ranged|ranging)[^.;]{0,30}$|"
    r"values?\s+(?:per\s+share\s+)?of\s+(?:[\w'-]+\s+){0,6}?(?:NOLs?|net\s+operating\s+loss(?:es)?|"
    r"tax\s+(?:assets?|attributes?|benefits?|basis))\b"
    r"(?:(?!\bvalues?\b|\bindicat|\(i|\band\b)[^.;$]){0,90}$|tax\s+benefits?\s+of\s*$|"
    r"warrant\s+consideration\b[^.;]{0,20}$|"
    r"\bfor\s+(?:the\s+)?(?:[\w-]+\s+){0,4}?(?:segments?|initiatives?|programs?|division)\s+"
    r"(?:of|rang\w+\s+from)\s*(?:approximately\s*)?$|"
    r"(?:merger\s+consideration\s+ranges?\s+of|ranges?\s+for\s+the\s+merger\s+consideration\s+of)\s*"
    r"(?:approximately\s*)?$|"
    r"enterprise\s+values?\s*(?:reference\s+)?(?:ranges?\s+)?(?:of|from|rang\w+)?[^.;]{0,30}$|"
    r"(?:in|\$)\s*(?:millions|billions)\)?[^A-Za-z]*$|"
    r"per\s+(?:barrel|boe|mcf|mmbtu|acre|ounce|pound|ton|mile|square\s+foot|subscriber|key|bed)\b|"
    r"strike\s+price|exercise\s+price|break[\s-]?(?:up|age)\s+fee",
    re.I,
)
_NOT_EQUITY_ROW = re.compile(
    r"implied\s+(?:total\s+)?(?:enterprise|firm|aggregate|transaction)\s+value|"
    r"(?<!implied\sby\s)exchange\s+ratio|"
    r"(?:in|\$)\s*(?:millions|billions)\b|dividends?\s+per\s+share|"
    r"\$\s*/\s*(?:mcfe?|boe|bbl|mmbtu|mmboe|acre|ounce|oz|ton|bed|key|unit\s+of)\b|"
    r"\b(?:accretion|dilution)\b",
    re.I,
)
# a contingent value right is part of the consideration, not of the company's own value
_CONTINGENT_RIGHT = re.compile(
    r"contingent\s+(?:value|payment|consideration)\s+rights?|\bCVRs?\b", re.I
)
_WHOLE_VALUE = re.compile(r"equity\s+value|reference\s+range|value\s+per\s+share", re.I)
# "a $2.97 - $3.86 net operating loss value per share", "$0.40 to $1.66 per share for the new
# products": the value of one item or one line of business only
_ITEM_TAIL = re.compile(
    r"^\s*(?:per\s+share\s+(?:of|for)\s+)?(?:net\s+operating\s+loss|NOLs?\b|tax\s+(?:asset|attribute|benefit)|"
    r"synerg(?:y|ies)\b)|"
    r"^\s*per\s+share\s+for\s+(?:the\s+)?(?:[\w-]+\s+){0,4}?"
    r"(?:products?|segments?|initiatives?|programs?|pipeline|division)\b",
    re.I,
)
# "EV / Proved Reserves | $14.00 - $17.00 | $35.98 | $45.96": a multiple per unit, then the values
_PER_UNIT_ROW = re.compile(r"\b(?:reserves|production|acreage|resources)\b", re.I)
_AS_OF_COLUMN = re.compile(
    r"[^\n|]*(?:VWAP|(?:closing|trading)\s+(?:stock\s+|share\s+|trading\s+)*price)[^|$]{0,60}?"
    r"(?:\bas\s+of|\bon)\s+[A-Z]\w+\s+\d{1,2},?\s+\d{4}",
    re.I,
)
_STRONG = re.compile(
    r"\bimpl(?:ied|y|ies|ying)\b|\billustrative|\bpresent\s+values?\b|\breference\s+ranges?\b", re.I
)
_BID = re.compile(
    r"proposal|\bbid\b|expressions?\s+of\s+interest|indications?\s+of\s+interest|offered\s+to|willing(?:ness)?\s+to\s+(?:pay|offer)|counter-?offer",
    re.I,
)


@dataclass(frozen=True)
class PerShareValue:
    """A per-share value with the text that explains it."""

    term: Term
    layout: str
    context: str


def _header_block(text: str, line_start: int, floor: int) -> int:
    """Start of the table header (short lines) and of the sentence that introduces it."""
    start = line_start
    for _ in range(80):
        if start <= floor or line_start - start > 3000:
            return max(start, floor)
        previous = text.rfind("\n", 0, start - 1) + 1
        if start - previous > 230:
            # introducing paragraph: its last sentence
            s, _ = sentence_bounds(text, start - 2, 700)
            return max(s, previous, floor)
        start = previous
    return start


# two cells of a Low / High table: "$ | 21.00 | | $ | 46.25" or "33.00 | | 60.50"
_CELL_PAIR = re.compile(
    rf"^\$?[\s|]*(?P<lo>{_AMOUNT})(?:\s*[|\n])+[\s|]*\$?[\s|]*(?P<hi>{_AMOUNT})$"
)


def reparse_per_share(span: str) -> tuple[float, float] | None:
    """Endpoints of a per-share value read from its span alone (provenance check)."""
    m = _RANGE.search(span) or _CELL_PAIR.match(span)
    if m is None:
        return None
    return float(m.group("lo").replace(",", "")), float(m.group("hi").replace(",", ""))


def find_per_share_values(
    text: str, start: int, end: int
) -> tuple[list[PerShareValue], list[tuple[Term, str]]]:
    """Implied values per share in ``text[start:end]`` and the ranges left out, with reasons."""
    accepted: list[PerShareValue] = []
    rejected: list[tuple[Term, str]] = []
    last_end = start
    for m in _RANGE.finditer(text, start, end):
        dollar = text.index("$", m.start())
        term = _per_share_term(dollar, m.end("hi"), m.group("lo"), m.group("hi"))
        reason, layout, context_start = _judge(text, m, dollar, last_end, start)
        last_end = m.end()
        if term.low > term.high:
            reason = "reversed_range"
        if reason:
            rejected.append((term, reason))
        else:
            accepted.append(PerShareValue(term, layout, text[context_start : m.end()]))
    for value in _low_high_tables(text, start, end):
        if not any(
            v.term.start < value.term.end and value.term.start < v.term.end for v in accepted
        ):
            accepted.append(value)
    return sorted(accepted, key=lambda v: v.term.start), rejected


# "$31.41": share prices are written with cents, amounts in millions or per acre are not
_WITH_CENTS = re.compile(
    r"\$[\s|]{0,4}(\d{1,3}(?:,\d{3})+|\d{1,5})\.\d{2}(?![\d%x])(?!\s*(?:%|x\b|million|billion|to\s+1))"
)
_HAS_CENTS = re.compile(r"\.\d\d")


def price_level(text: str) -> float:
    """Upper level (95th percentile) of the dollar amounts with cents; infinite if below ten."""
    amounts = sorted(int(m.group(1).replace(",", "")) for m in _WITH_CENTS.finditer(text))
    return float(amounts[int(0.95 * (len(amounts) - 1))]) if len(amounts) >= 10 else math.inf


def out_of_scale(values: Sequence[Term], level: float) -> set[int]:
    """Indices of values without cents that are far above every share price of the filing.

    Such a value is an amount in millions or per acre from a column without its unit. If one
    is found (more than three times ``level``), the bar for the others is lower.
    """
    plain = [
        i
        for i, v in enumerate(values)
        if not (_HAS_CENTS.search(v.raw_low) or _HAS_CENTS.search(v.raw_high))
    ]
    if not any(values[i].low > 3.0 * level for i in plain):
        return set()
    return {i for i in plain if values[i].low > 1.5 * level}


# "an equity value per share range of Acme ordinary shares of $210 to $300"
_STATED_PER_SHARE = re.compile(
    r"\bvalues?\s+per\s+(?:[a-z]+\s+){0,2}(?:share|unit|ADS)\b[^.;$%|\n]{0,120}$|"
    r"\bper[\s-]+(?:share|unit|ADS)\s+(?:equity\s+)?values?\b[^.;$%|\n]{0,120}$",
    re.I,
)
_OTHER_UNIT = re.compile(
    r"[\s,\u2013-]*(?:US)?\$?[\d,]*\s*(?:per|/)\s*(?!(?:share|unit|ADS)\b)\w", re.I
)


def stated_per_share(text: str, term: Term) -> bool:
    """True if the words directly before the value say that it is a value per share."""
    before = text[max(0, term.start - 200) : term.start].rstrip(" $")
    return bool(_STATED_PER_SHARE.search(before)) and not _OTHER_UNIT.match(text, term.end)


def _per_share_term(start: int, end: int, raw_low: str, raw_high: str) -> Term:
    low, high = (float(raw.replace(",", "")) for raw in (raw_low, raw_high))
    return Term("value_per_share", start, end, low, high, "usd", raw_low, raw_high)


# -- tables with a Low and a High column

_LOW_HIGH = re.compile(r"\blow\b(?:\s*[|\n])+[\s|]*high\b", re.I)
_CELL = re.compile(r"[^|\n]+")
_MONEY_CELL = re.compile(rf"\$?\s*(?P<amount>{_AMOUNT})")
_PER_SHARE_CELL = re.compile(
    r"per[\s-]+(?:[\w.&\u2019'-]+\s+){0,4}?(?:share|unit|ADS)\b|/\s*(?:share|unit)\b|"
    r"\b(?:share|unit|stock)\s+(?:price|value)",
    re.I,
)
_TOTAL_CELL = re.compile(
    r"enterprise|aggregate|multiple|\(?in\s+(?:millions|billions)|exchange\s+ratio|percent|premium\b|"
    r"\bequity\s+value(?!s?\s+(?:reference\s+)?(?:ranges?\s+)?(?:per|\(?\$?/))",
    re.I,
)


@dataclass
class _Row:
    """A table row read cell by cell: its label and its plain amounts."""

    label: str
    start: int
    amounts: list[tuple[int, int, str]]


def _low_high_tables(text: str, start: int, end: int) -> list[PerShareValue]:
    """Per-share values from tables whose header has the columns Low and High."""
    out: list[PerShareValue] = []
    last = start
    for m in _LOW_HIGH.finditer(text, start, end):
        if m.start() < last:
            continue
        pairs, body = 1, m.end()
        while True:
            again = re.compile(r"[\s|]*").match(text, body)
            following = _LOW_HIGH.match(text, again.end() if again else body)
            if following is None:
                break
            pairs, body = pairs + 1, following.end()
        intro = _header_block(text, text.rfind("\n", 0, m.start()) + 1, start)
        header = text[intro : m.start()]
        rows, last = _read_rows(text, body, end)
        if not _SHARE.search(header) or not _VALUE.search(header) or _BID.search(header):
            continue
        market = [x.end() for x in _MARKET.finditer(header)]
        if market and not _STRONG.search(header, market[-1]):
            continue
        cells = [c.group().strip() for c in _CELL.finditer(header[-420:]) if c.group().strip()]
        groups = [c for c in cells[-2 * pairs - 2 :] if len(c) <= 70]
        only_last = bool(groups) and bool(_PER_SHARE_CELL.search(" ".join(groups[-2:])))
        totals = any(_TOTAL_CELL.search(c) for c in groups)
        for row in rows:
            label = _AS_OF_COLUMN.sub("", row.label)
            if (
                _MARKET_ROW.search(label)
                or _NOT_EQUITY_ROW.search(label)
                or re.search(r"\bin\s+(?:millions|billions)", label, re.I)
            ):
                continue
            chosen: list[tuple[tuple[int, int, str], tuple[int, int, str]]] = []
            if len(row.amounts) == 2 * pairs and not (totals and pairs > 1):
                chosen = list(zip(row.amounts[::2], row.amounts[1::2], strict=True))
            elif len(row.amounts) >= 2 and pairs > 1 and only_last:
                chosen = [(row.amounts[-2], row.amounts[-1])]
            smallest = min((float(x[0][2].replace(",", "")) for x in chosen), default=0.0)
            for low, high in chosen:
                if float(low[2].replace(",", "")) > 10 * max(smallest, 1.0):
                    continue  # totals next to per-share values
                term = _per_share_term(low[0], high[1], low[2], high[2])
                if term.low <= term.high:
                    context = text[intro:body] + "\n" + text[row.start : high[1]]
                    out.append(PerShareValue(term, "table", context))
    return out


def _read_rows(text: str, start: int, end: int) -> tuple[list[_Row], int]:
    """Rows after a table header, up to the next paragraph or the next header."""
    rows: list[_Row] = []
    row = _Row("", start, [])
    dollar = -1
    seen_dollar = False
    position = start
    for cell in _CELL.finditer(text, start, min(end, start + 6000)):
        content = cell.group().strip()
        position = cell.start()
        if not content:
            continue
        if len(content) > 170 or content.lower() == "low":
            break
        if content == "$":
            dollar = cell.start() + cell.group().index("$")
            continue
        money = _MONEY_CELL.fullmatch(content)
        if money:
            offset = cell.start() + len(cell.group()) - len(cell.group().lstrip())
            begin = dollar if dollar >= 0 else offset
            seen_dollar = seen_dollar or dollar >= 0 or content.startswith("$")
            if seen_dollar:
                row.amounts.append((begin, offset + money.end("amount"), money.group("amount")))
        elif re.search(r"[A-Za-z]{3,}", content) and not re.fullmatch(
            r"[$\d,.\s]+(?:million|billion)", content
        ):
            if row.amounts:
                rows.append(row)
                row = _Row("", cell.start(), [])
            row.label = f"{row.label} {content}".strip()
        dollar = -1
    if row.amounts:
        rows.append(row)
    return rows, position


def _judge(
    text: str, m: re.Match[str], dollar: int, last_end: int, floor: int
) -> tuple[str, str, int]:
    """Reason for leaving a range out (or ""), its layout, and where its context starts."""
    line_start = text.rfind("\n", 0, dollar) + 1
    line_end = text.find("\n", m.end())
    line_end = len(text) if line_end < 0 else line_end
    before = text[line_start:dollar]
    after = text[m.end() : line_end]
    words = len(re.findall(r"[A-Za-z]{2,}", before))
    prose = words >= 9 or (words >= 4 and len(after) > 60 and "|" not in after[:20])
    if prose:
        s, e = sentence_bounds(text, dollar, 900)
        s = max(s, line_start, floor)
        e = min(e, line_end)
        head = text[s:dollar]
        context_start = s
        if len(re.findall(r"[A-Za-z]{2,}", head)) < 9 or not _VALUE.search(head):
            # a continuation: use what introduces the paragraph or bullet
            context_start = max(floor, _header_block(text, line_start, floor), dollar - 1200)
            if line_start > context_start and s > line_start:
                context_start = line_start
        context = text[context_start:dollar]
        tail = re.split(r"\$|;", text[m.end() : e][:140])[0]
        local = text[max(context_start, last_end if last_end > s else s) : dollar]
        layout = "sentence"
    else:
        context_start = max(floor, _header_block(text, line_start, floor))
        context = text[context_start:dollar]
        tail = after[:80]
        local = text[max(line_start, last_end) : dollar]
        if not re.search(r"[A-Za-z]{2,}", local):
            local = text[max(context_start, last_end, dollar - 120) : dollar]
        layout = "table"
    if re.match(
        r"(?:\.\d+)?\s*(?:million|billion|bn\b|MM?\b|B\b)|\s+in\s+(?:cash|millions)",
        text[m.end() : m.end() + 14],
    ):
        return "not_per_share", layout, context_start
    if prose:
        reason = _prose_problem(context, local, tail)
    else:
        label = _AS_OF_COLUMN.sub("", local)
        reason = ""
        row_label = (
            before if re.search(r"[A-Za-z]{3,}", before) else text[line_start - 90 : line_start]
        )
        if re.search(r"\b(?:accretion|dilution)\b", row_label, re.I):
            return "not_equity_value", layout, context_start
        # rows of a premiums table name the price the premium is applied to: "52-Week High"
        applied = re.search(r"\bimplied\s+(?:equity\s+)?values?\b", context, re.I) and re.search(
            r"\bappl(?:ied|ying)\b[^.]{0,120}\bpremi(?:um|a)s?\b",
            text[max(floor, context_start - 700) : dollar],
            re.I,
        )
        if _in_millions(text, m, line_start, line_end, context):
            reason = "not_per_share"
        elif _MARKET_ROW.search(label) and not applied:
            reason = "market_price"
        elif _NOT_EQUITY_ROW.search(label) or (
            _PER_UNIT_ROW.search(before)
            and "$" not in before
            and re.search(r"\|\s*\$[\s|]*\d", after)
            and not re.search(r"\d[\s|]*(?:[-\u2013\u2014]|to)[\s|]*\$?[\s|]*\d", after)
        ):
            reason = "not_equity_value"
        elif _BID.search(label):
            reason = "bid"
    if reason:
        return reason, layout, context_start
    if not _SHARE.search(context + text[dollar : m.end()] + " " + tail):
        return "not_per_share", layout, context_start
    if not _VALUE.search(context + tail):
        return "no_value_cue", layout, context_start
    return "", layout, context_start


def _in_millions(text: str, m: re.Match[str], line_start: int, line_end: int, context: str) -> bool:
    """Is a table range a total in millions, next to or instead of per-share values?"""
    low = float(m.group("lo").replace(",", ""))
    header = [x for x in context.split("\n") if 0 < len(x) < 120]
    if any(re.search(r"\bin\s+millions\b", x, re.I) for x in header) and not any(
        _SHARE.search(x) for x in header
    ):
        return True
    if low < 50 or not re.search(r"\$\s?MM\b|\bin\s+(?:millions|MM)\b|\(MM\)", context, re.I):
        return False
    others = [
        float(x.group("lo").replace(",", "")) for x in _RANGE.finditer(text, line_start, line_end)
    ]
    if any(other * 8 < low for other in others) or re.search(r"\bNM\b", text[line_start:line_end]):
        return True
    return low >= 200 and not re.search(r"except\s+(?:for\s+)?per[\s-]", context, re.I)


def _prose_problem(context: str, local: str, tail: str) -> str:
    """Why a range in running text is not a valuation result, or an empty string."""
    ending = re.split(r"(?<=[a-z)])\.\s", tail)[0]
    if re.search(r"price\s+targets?|target\s+prices?", context + ending, re.I):
        return "market_price"
    market_hits = [x.end() for x in _MARKET.finditer(context)]
    if market_hits and not _STRONG.search(context, market_hits[-1]):
        return "market_price"
    if _MARKET.search(re.split(r"\bcompared\b", tail[:60])[0]):
        return "market_price"
    if _NOT_EQUITY.search(local) or _ITEM_TAIL.search(tail):
        return "not_equity_value"
    rights = [x.end() for x in _CONTINGENT_RIGHT.finditer(context)]
    if rights and not _WHOLE_VALUE.search(context, rights[-1]):
        return "not_equity_value"
    bids = [x.end() for x in _BID.finditer(context)]
    if bids and not _STRONG.search(context, bids[-1]):
        return "bid"
    return ""
