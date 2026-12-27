"""Turn a filing into provenance-linked facts.

``extract_document`` runs the grammars over the text, assigns each candidate to a section,
advisor, analysis type and subject, and admits it only if

1. valuation parameters lie in an opinion or background section (or have a local
   advisor-plus-analysis context) and per-share values come from a valuation analysis in an
   opinion section (:mod:`fairness_ledger.valuation`),
2. its numbers are inside hard plausibility bounds and ordered ``low <= high``,
3. its span provably contains the stated numbers (:mod:`fairness_ledger.provenance`).

Everything else is returned in a rejection list with the reason, never dropped silently.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from .advisors import UNATTRIBUTED, MentionIndex
from .deal_terms import (
    Term,
    find_fee_terms,
    find_offer_price,
    find_valuation_date,
    sentence_bounds,
)
from .document import Document
from .grammar import Candidate, find_candidates
from .parties import SubjectFinder, find_parties
from .sections import Segment, SegmentIndex, segment_document
from .valuation import (
    ANALYSIS_LABELS,
    MARKET,
    AnalysisIndex,
    find_per_share_values,
    out_of_scale,
    price_level,
    refine_parameter_analysis,
    refine_value_analysis,
    stated_per_share,
)

__all__ = ["ANALYSIS_LABELS", "Extraction", "Fact", "Rejection", "extract_document"]

SNIPPET_MAX = 300
VALUATION_FIELDS = (
    "discount_rate",
    "terminal_growth",
    "exit_multiple",
    "implied_growth",
    "implied_multiple",
)
FEE_FIELDS = ("fee_total", "fee_opinion", "fee_contingent")

HARD_BOUNDS: dict[str, tuple[float, float]] = {
    "discount_rate": (0.0, 60.0),
    "terminal_growth": (-20.0, 15.0),
    "implied_growth": (-60.0, 60.0),
    "exit_multiple": (0.05, 150.0),
    "implied_multiple": (0.05, 150.0),
    "value_per_share": (0.0, 20000.0),
    "offer_price": (0.5, 5000.0),
    "fee_total": (0.01, 500.0),
    "fee_opinion": (0.01, 500.0),
    "fee_contingent": (0.01, 500.0),
}

_WS = re.compile(r"\s+")
_VERB = re.compile(
    r"\s*(?:\(|and\b|,)?[^.]{0,80}?\b(?:perform|conduct|calculat|appl|deriv|us(?:e|ed|ing)|"
    r"assum|utiliz|select|discount|review|estimat|valu|prepar|also|then|analy|noted|"
    r"considered|determin|compar)",
    re.I,
)
_VALUATION_MARKER = re.compile(
    r"discounted\s+cash\s+flow|\bDCF\b|unlevered\s+free\s+cash\s+flow|dividend\s+discount|"
    r"\bDDM\b|sum[-\s]of[-\s]the[-\s]parts|net\s+(?:asset|present)\s+value|"
    r"present\s+values?\s+of|future\s+(?:stock|share)\s+price|perpetuity|terminal\s+value",
    re.I,
)
_TABLE_FOLLOW = re.compile(r"\s*\||\s+\d{1,3}(?:\.\d+)?\s*%")


@dataclass(frozen=True)
class Fact:
    """One extracted value with its provenance."""

    accession: str
    field: str
    low: float
    high: float
    unit: str
    raw_low: str
    raw_high: str
    advisor: str
    subject: str
    analysis: str
    region: str
    metric: str
    valuation_date: str
    layout: str
    span_start: int
    span_end: int
    snippet_start: int
    snippet_end: int
    snippet: str
    doc_sha256: str
    flags: tuple[str, ...] = ()

    def to_row(self) -> dict[str, object]:
        row = asdict(self)
        row["flags"] = ";".join(self.flags)
        return row


@dataclass(frozen=True)
class Rejection:
    """A candidate that was found but not admitted, with the reason."""

    accession: str
    field: str
    start: int
    end: int
    low: float
    high: float
    reason: str


@dataclass
class Extraction:
    """Result of running the extractor on one document."""

    accession: str
    doc_sha256: str
    facts: list[Fact] = field(default_factory=list)
    rejections: list[Rejection] = field(default_factory=list)


def collapse(text: str) -> str:
    """Collapse runs of whitespace (including line breaks) to single spaces."""
    return _WS.sub(" ", text).strip()


def attribute_advisor(
    text: str, position: int, seg_start: int, seg_advisor: str, index: MentionIndex
) -> str:
    """House that performs the analysis at ``position``.

    The nearest preceding house mention that acts as the subject of the clause (followed
    by an analysis verb) within 3,500 characters and the same segment wins; otherwise
    the advisor of the segment; otherwise ``unattributed``.
    """
    floor = max(seg_start, position - 3500)
    for mention in reversed(index.between(floor, position)):
        tail = text[mention.end : mention.end + 120]
        if _VERB.match(tail):
            return mention.house
    return seg_advisor


_METRICS = (
    ("EBITDA", r"EBITDA|EBITDAR|EBITDAX"),
    ("EBIT", r"\bEBIT\b"),
    ("FCF", r"free\s+cash\s+flow|\bFCF\b|distributable\s+cash"),
    ("P/E", r"earnings|\bEPS\b|price[-\s]to[-\s]earnings|net\s+income|\bP/E\b"),
    ("revenue", r"revenue|sales"),
    ("book value", r"book\s+value|\bNAV\b|net\s+asset"),
    ("FFO", r"\bA?FFO\b|funds\s+from\s+operations"),
)


def _metric_of(text: str, cand: Candidate) -> str:
    """Metric a multiple refers to: the one named closest to the value."""
    if cand.unit != "x":
        return ""

    def named(start: int, end: int) -> list[tuple[int, str]]:
        found = []
        for label, pattern in _METRICS:
            for m in re.finditer(pattern, text[start:end], re.I):
                if not re.match(r"\s+synerg", text[start + m.end() : start + m.end() + 12], re.I):
                    found.append((m.start(), label))
        return sorted(found)

    inside = named(cand.start, cand.end)
    after = named(cand.end, cand.end + 140)
    before = named(max(0, cand.start - 60), cand.start)
    metric = inside[-1][1] if inside else after[0][1] if after else before[-1][1] if before else ""
    if metric == "P/E" and re.search(
        r"\bearnings\s+multiples?\b", text[max(0, cand.start - 60) : cand.end], re.I
    ):
        # "terminal value earnings multiples ..., based on the forward EBITDA multiples"
        s, e = sentence_bounds(text, cand.start, 600)
        if re.search(r"\bEBITDA\s+multiples?\b", text[s:e]):
            return "EBITDA"
    return metric


def make_snippet(text: str, start: int, end: int) -> tuple[int, int, str]:
    """Verbatim sentence-level snippet around ``[start, end)``, whitespace-collapsed.

    The window is the sentence containing the span, trimmed symmetrically to at most
    ``SNIPPET_MAX`` characters after whitespace collapsing.
    """
    s, e = sentence_bounds(text, start, SNIPPET_MAX * 2)
    s, e = min(s, start), max(e, end)
    nl = text.rfind("\n", s, start)
    if nl >= 0:
        s = nl + 1
    nl = text.find("\n", end, e)
    if nl >= 0:
        e = nl
    snippet = collapse(text[s:e])
    while len(snippet) > SNIPPET_MAX:
        excess = max(1, len(snippet) - SNIPPET_MAX)
        before, after = start - s, e - end
        if before >= after and before > 0:
            s += min(excess, before)
        elif after > 0:
            e -= min(excess, after)
        else:
            break
        snippet = collapse(text[s:e])
    return s, e, snippet


def _bounds_problem(field_name: str, low: float, high: float) -> str | None:
    lo, hi = HARD_BOUNDS[field_name]
    if low > high:
        return "reversed_range"
    if not (lo <= low and high <= hi):
        return "outside_hard_bounds"
    return None


def _local_context(text: str, position: int, index: MentionIndex) -> bool:
    """A house mention within 3,500 and a valuation-analysis marker within 6,000 characters."""
    if not index.between(max(0, position - 3500), position):
        return False
    return bool(_VALUATION_MARKER.search(text, max(0, position - 6000), position))


def _term_candidate(term: Term) -> Candidate:
    return Candidate(
        term.field,
        term.start,
        term.end,
        term.low,
        term.high,
        term.unit,
        term.raw_low,
        term.raw_high,
        "",
    )


@dataclass(frozen=True)
class _Item:
    """A candidate on its way to becoming a fact."""

    cand: Candidate
    house: str = ""
    layout: str = "sentence"
    context: str = ""


def _opinion_values(
    text: str, segments: list[Segment]
) -> tuple[list[_Item], list[tuple[Term, str]]]:
    """Per-share values of all opinion sections and the ranges left out."""
    items: list[_Item] = []
    left_out: list[tuple[Term, str]] = []
    terms: list[Term] = []
    for seg in segments:
        if seg.kind != "opinion":
            continue
        accepted, rejected = find_per_share_values(text, seg.start, seg.end)
        items += [_Item(_term_candidate(v.term), "", v.layout, v.context) for v in accepted]
        left_out += rejected
        terms += [v.term for v in accepted]
    if terms:
        for i in sorted(out_of_scale(terms, price_level(text)), reverse=True):
            if items[i].layout == "sentence" and stated_per_share(text, terms[i]):
                continue
            left_out.append((terms[i], "not_per_share"))
            del items[i]
    return items, left_out


_RESPECTIVE_VALUES = re.compile(
    r"(?P<a>\d[\d.]*)\s?%\s+and\s+(?P<b>\d[\d.]*)\s?%,?\s+respectively", re.I
)


def _respective_house(text: str, cand: Candidate, mentions: MentionIndex) -> str:
    """House of a value in "Smith's and Jones' estimates of 9.4% and 9.7%, respectively"."""
    s, e = sentence_bounds(text, cand.start, 600)
    for m in _RESPECTIVE_VALUES.finditer(text, s, e):
        first_value, second_value = float(m.group("a")), float(m.group("b"))
        inside = cand.start < m.end() and cand.end > m.start()
        if not inside or cand.low not in (first_value, second_value):
            continue
        houses = mentions.between(max(s, m.start() - 160), m.start())
        if len(houses) < 2 or houses[-1].house == houses[-2].house:
            return ""
        first, second = houses[-2:]
        if re.fullmatch(r"(?:['’]s?)?\s+and\s+", text[first.end : second.start]):
            return (first if cand.low == first_value else second).house
    return ""


# "a WACC of 18.0%, based upon a cost of equity of 19.58% and an after-tax cost of debt of 4.01%"
_COST_OF_EQUITY = re.compile(r"cost\s+of\s+equity", re.I)
_WACC_PARTS = re.compile(r"cost\s+of\s+debt[^.;]{0,60}?\d", re.I)
# present values of retirement benefits and change-in-control payments
_BENEFITS = re.compile(
    r"\bSERPs?\b|supplemental\s+executive\s+retirement|applicable\s+federal\s+rate|\bAFR\b|"
    r"\b280G\b|parachute|accelerated\s+vesting",
    re.I,
)


class _Reader:
    """Everything that is computed once per document."""

    def __init__(self, doc: Document, company: str) -> None:
        self.doc = doc
        self.text = doc.text
        self.mentions = MentionIndex.build(self.text)
        self.segment_list = segment_document(doc, self.mentions)
        self.segments = SegmentIndex(self.segment_list)
        self.analyses = AnalysisIndex(self.text, doc.lines)
        self.subjects = SubjectFinder(self.text, find_parties(self.text, company))
        self.result = Extraction(doc.accession, doc.sha256)

    def section_advisor(self, position: int) -> str:
        seg = self.segments.at(position)
        if seg is None or seg.kind != "opinion" or seg.advisor == UNATTRIBUTED:
            return ""
        return seg.advisor

    def reject(self, cand: Candidate, reason: str) -> None:
        self.result.rejections.append(
            Rejection(
                self.doc.accession, cand.field, cand.start, cand.end, cand.low, cand.high, reason
            )
        )

    def items(self) -> list[_Item]:
        text = self.text
        out = [_Item(c) for c in find_candidates(text)]
        values, left_out = _opinion_values(text, self.segment_list)
        out += values
        for term, reason in left_out:
            self.reject(_term_candidate(term), reason)
        out += [
            _Item(_term_candidate(t), t.house)
            for t in find_fee_terms(text, self.mentions, advisor_at=self.section_advisor)
        ]
        offer = find_offer_price(text)
        if offer is not None:
            out.append(_Item(_term_candidate(offer)))
        out.sort(key=lambda i: (i.cand.start, i.cand.end, i.cand.field))
        return out

    def read(self, item: _Item) -> None:
        """Admit one candidate as a fact or record why it is left out."""
        cand, text = item.cand, self.text
        valuation = cand.field in VALUATION_FIELDS
        reject = _bounds_problem(cand.field, cand.low, cand.high)
        if (
            reject is None
            and valuation
            and cand.is_point
            and _TABLE_FOLLOW.match(text[cand.end : cand.end + 14])
        ):
            reject = "table_row"
        if (
            reject is None
            and cand.field == "discount_rate"
            and _COST_OF_EQUITY.search(text[cand.start : cand.end])
        ):
            s, e = sentence_bounds(text, cand.start, 900)
            if _WACC_PARTS.search(text[s:e]):
                reject = "part_of_wacc"
        if reject is None and cand.field == "discount_rate":
            s, e = sentence_bounds(text, cand.start, 900)
            if _BENEFITS.search(text[s:e]):
                reject = "executive_benefits"
        seg = self.segments.at(cand.start)
        region = seg.kind if seg else "other"
        if reject is None and valuation and region not in ("opinion", "background"):
            if _local_context(text, cand.start, self.mentions):
                region = "context"
            else:
                reject = "outside_analysis_context"
        if reject:
            self.reject(cand, reject)
            return
        in_segment = seg is not None and region != "context"
        floor = seg.start if in_segment and seg else max(0, cand.start - 6000)
        start = cand.start
        analysis = subject = ""
        advisor = item.house
        if valuation or cand.field == "value_per_share":
            analysis = self._analysis(item, start, floor)
            if analysis == "other" and valuation and region != "opinion":
                analysis = ""
            if not analysis:
                self.reject(cand, "no_analysis_marker")
                return
            if analysis in MARKET:
                if not valuation:
                    self.reject(cand, "market_price")
                    return
                analysis = "other"
            section = seg.advisor if in_segment and seg else UNATTRIBUTED
            advisor = _respective_house(text, cand, self.mentions)
            advisor = advisor or attribute_advisor(text, start, floor, section, self.mentions)
            subject = self.subjects.classify(start, cand.end, floor, not valuation)
        self._admit(item, start, region, advisor, subject, analysis)

    def _analysis(self, item: _Item, start: int, floor: int) -> str:
        kind = self.analyses.at(start, floor)
        if item.cand.field == "value_per_share":
            return refine_value_analysis(self.text, start, kind, item.context) or "other"
        return refine_parameter_analysis(self.text, start, kind, floor)

    def _admit(
        self, item: _Item, start: int, region: str, advisor: str, subject: str, analysis: str
    ) -> None:
        from .provenance import verify_span

        cand, text = item.cand, self.text
        s0, s1, snippet = make_snippet(text, start, cand.end)
        valuation_date = ""
        if cand.field == "discount_rate":
            ss, se = sentence_bounds(text, start, 900)
            valuation_date = find_valuation_date(text[ss:se], start - ss)
        fact = Fact(
            accession=self.doc.accession,
            field=cand.field,
            low=cand.low,
            high=cand.high,
            unit=cand.unit,
            raw_low=cand.raw_low,
            raw_high=cand.raw_high,
            advisor=advisor or UNATTRIBUTED,
            subject=subject,
            analysis=analysis,
            region=region,
            metric=_metric_of(text, cand),
            valuation_date=valuation_date,
            layout=item.layout,
            span_start=start,
            span_end=cand.end,
            snippet_start=s0,
            snippet_end=s1,
            snippet=snippet,
            doc_sha256=self.doc.sha256,
        )
        problems = verify_span(fact, text)
        if problems:
            self.reject(cand, "provenance:" + problems[0])
        else:
            self.result.facts.append(fact)


_COPY_DISTANCE = 40_000


def _drop_table_copies(result: Extraction) -> None:
    """Store a per-share range once when a table repeats the sentence next to it."""
    told = [f for f in result.facts if f.field == "value_per_share" and f.layout == "sentence"]
    kept: list[Fact] = []
    for fact in result.facts:
        copy = (
            fact.field == "value_per_share"
            and fact.layout == "table"
            and any(
                (t.low, t.high, t.advisor) == (fact.low, fact.high, fact.advisor)
                and abs(t.span_start - fact.span_start) <= _COPY_DISTANCE
                for t in told
            )
        )
        if copy:
            result.rejections.append(
                Rejection(
                    fact.accession,
                    fact.field,
                    fact.span_start,
                    fact.span_end,
                    fact.low,
                    fact.high,
                    "table_copy",
                )
            )
        else:
            kept.append(fact)
    result.facts = kept


def extract_document(doc: Document, company: str = "") -> Extraction:
    """Extract all admitted facts of one document, with rejections listed separately."""
    reader = _Reader(doc, company)
    for item in reader.items():
        reader.read(item)
    _drop_table_copies(reader.result)
    return reader.result
