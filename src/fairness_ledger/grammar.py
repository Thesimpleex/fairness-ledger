"""Extraction grammar for valuation parameters in fairness-opinion summaries.

The grammar is a set of regular expressions of the form ``cue + connector + value``
(and the reversed ``value + cue``) where a *value* is a range or a point value with an
explicit unit. It recognises

* percentages: ``9.0%``, ``9.0 percent``, ``(1.0)%``, ``(1.0%)``, ``negative 1.0%``,
  ``-1.0%``; ranges joined by ``to``, ``-``, en/em dashes, ``and``, ``through``;
* multiples: ``9.5x``, ``9.5 times``, ranges as above;
* enumerations (``9.0%, 8.13% and 7.25%``; ``10.0x to 12.0x, 4.0x to 6.0x``), each member
  becoming its own candidate.

Every candidate carries the span of the phrase it was read from. Nothing here knows
about documents, advisors or sections; see :mod:`fairness_ledger.extract`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

DASHES = "-‐‑‒–—―−"
_NUM = r"\d{1,3}(?:\.\d+)?"
_NEG = r"(?:(?:negative|minus)\s+)?"
_PCT_UNIT = r"(?:%|percent\b|per\s?cent\b)"
_X_UNIT = r"(?:x\b|×|times\b)"
_SEP = rf"(?:\s+(?:to|through|and)\s+|\s*[{DASHES}]\s*)"

_PCT_END = (
    rf"{_NEG}(?:\(\s*[{DASHES}]?{_NUM}\s*%\s*\)|\(\s*[{DASHES}]?{_NUM}\s*\)\s*{_PCT_UNIT}"
    rf"|[{DASHES}]?{_NUM}\s*{_PCT_UNIT})(?![\d.]\d)"
)
_PCT_LO = (
    rf"(?<![\w.,$]){_NEG}(?:\(\s*[{DASHES}]?{_NUM}\s*%?\s*\)\s*%?"
    rf"|[{DASHES}]?{_NUM}(?:\s*{_PCT_UNIT})?)"
)
_X_END = rf"{_NUM}\s*{_X_UNIT}"
_X_LO = rf"(?<![\w.,$]){_NUM}(?:\s*{_X_UNIT})?"

_X_RANGE_PLAIN = rf"{_X_LO}{_SEP}{_X_END}"
_PCT_RANGE = rf"(?P<lo>{_PCT_LO}){_SEP}(?P<hi>{_PCT_END})"
_NO_RANGE = rf"(?!\s*(?:to|through|[{DASHES}])\s*\(?\d[\d.]*\s*(?:%|x\b))"
_PCT_POINT = rf"(?P<pt>{_PCT_END}){_NO_RANGE}"
_X_RANGE = rf"(?P<lo>{_X_LO}){_SEP}(?P<hi>{_X_END})"
_X_POINT = rf"(?P<pt>{_X_END}){_NO_RANGE}"

_NAME = r"(?-i:[A-Z])[\w.&'’-]*(?:\s+(?-i:[A-Z])[\w.&'’-]*){0,3}"
# whom a value is about: "for Eaton", "in the case of Realty Income"
_FOR_NAME = (
    rf"(?:\s*,?\s*(?:for|in\s+the\s+case\s+of|with\s+respect\s+to)\s+(?:the\s+)?{_NAME}"
    r"(?:'s|’s)?(?:\s+(?:standalone|segment|business|division))?)"
)
# "for its Military segment", "for net operating synergies"
_FOR_WORDS = r"(?:\s+for\s+(?:[\w&'’-]+\s+){0,6}?(?:\(\W?\w{1,12}\W?\)\s+)?[\w&'’-]+)"
_ENUMERATOR = r"(?:\((?:[a-h]|[ivx]{1,4}|[1-9])\)\s*)"
_LEAD_WORD = (
    r"(?:ranging|range|ranges|ranged|from|of|between|equal(?:ed|s)?\s+to|to|at|selected|"
    r"illustrative|assumed|approximately|about|around|in|the|a|an|using|and|or|applied|used|"
    r"estimated|midpoint|per\s+annum|annual|annualized|rate|rates|was|were|is|are|"
    r"after-tax|pre-tax|nominal)"
)
_ASIDE = r"(?:\s*\([^()%$]{0,200}\))?"
_LEAD = rf"{_ASIDE}{_FOR_NAME}?(?:\s*[,:(\[]?\s*{_LEAD_WORD}){{0,8}}\s*[,:(\[]?\s*{_ENUMERATOR}?"
_UNIT_NUMBER = r"\d+(?:\.\d+)?\s*(?:x\b|%)"
_OTHER_CUE = r"discount\s+rate|tax\s+rate|cost\s+of\s+(?:equity|capital)|WACC|multiples?|exit"
_LOOSE_GAP = rf"(?:(?!{_UNIT_NUMBER}|{_OTHER_CUE})[^.;%]){{0,150}}?"
_AFTER_GUARD = (
    r"(?!\s*(?:%\s*)?(?:(?:unlevered|levered|pre-tax|after-tax|nominal|real|equity|illustrative)\s+)*"
    r"(?:perpetuity|perpetual|terminal|growth|discount\s+rate|cost\s+of|WACC|multiples?|exit))"
)

_DISCOUNT_CUE = (
    r"(?:discount\s+(?:rates?|range)|weighted[\s-]+average\s+costs?\s+of\s+capital|WACC"
    r"|costs?\s+of\s+(?:equity|capital))"
)
_GROWTH_CUE = (
    r"(?:(?:perpetuity|perpetual|terminal)(?:\s+value)?\s+(?:(?:unlevered\s+)?(?:free\s+)?"
    r"cash\s+flow\s+|dividend\s+)?growth(?:\s+rates?)?|growth\s+rates?\s+in\s+perpetuity"
    r"|perpetuity\s+rates?|(?:long[-\s]term\s+)?dividend\s+growth\s+rates?|(?-i:TGRs?)\b)"
)
_IMPLIED = r"impl(?:ied|ying|ies|y)\b"
_EXIT_CUE = (
    r"(?:(?:exit|terminal)(?:\s+[A-Za-z][A-Za-z/&\-]*){0,8}?\s+(?:multiples?|ratios?)"
    r"(?:\s+method)?)"
)
_BARE_NUM = r"\d{1,2}\.\d{1,2}"
_BARE_RANGE = (
    rf"(?P<lo>(?<![\w.,$]){_BARE_NUM}){_SEP}(?P<hi>{_BARE_NUM})"
    rf"(?!\s*(?:{_PCT_UNIT}|{_X_UNIT}|million|billion|years?|months?))(?![\d.])"
)
_BARE_LEAD = r"(?:of|ranging\s+from|range\s+of|between|from)"
_TERMINAL_VALUE_CUE = (
    r"(?:terminal\s+(?:values?|year)|exit\s+(?:\w+\s+){0,3}multiples?\s+method)"
    + _LOOSE_GAP
    + r"(?:appl(?:ied|ying)|using|selected|assum\w+|"
    r"based\s+on|utiliz\w+|multipl\w+)"
    + _LOOSE_GAP
    + r"(?:multiples?\s*,?\s*)?(?:range\s+of|ranging\s+from|of|from|"
    rf"between)\s*{_ENUMERATOR}?"
)
# "discounted to present value using rates ranging from 9.0% to 10.0%"
_DISCOUNTED_AT_CUE = (
    r"discount(?:ed|ing)\b[^.;%$]{0,170}?\b(?:at|using|by\s+applying|applying|by)\s+"
    r"(?:(?:an?|the|annual|selected|illustrative|range|of|different|various)\s+){0,4}rates?"
)
# "a terminal EBITDA multiple and a perpetuity growth rate of 5.0x to 6.0x and 0.0% to 1.0%"
_RESPECTIVE_CUE = _GROWTH_CUE + rf"[^.;%]{{0,280}}?{_X_RANGE_PLAIN},?\s+and\s+"


@dataclass(frozen=True)
class Candidate:
    """A value phrase found by the grammar, before any context is assigned."""

    field: str
    start: int
    end: int
    low: float
    high: float
    unit: str
    raw_low: str
    raw_high: str
    cue: str
    reversed_order: bool = False

    @property
    def is_point(self) -> bool:
        return self.low == self.high and self.raw_low == self.raw_high


def parse_number(text: str) -> float:
    """Parse one endpoint (``9.0%``, ``(1.0)%``, ``negative 1.5 percent``, ``$1,200.50``)."""
    s = text.strip()
    negative = bool(re.match(r"(?i)(negative|minus)\b", s))
    s = re.sub(r"(?i)^(negative|minus)\s+", "", s)
    if s.startswith("(") or s.startswith(tuple(DASHES)):
        negative = True
    match = re.search(r"\d[\d,]*(?:\.\d+)?", s)
    if match is None:
        raise ValueError(f"no number in {text!r}")
    value = float(match.group().replace(",", ""))
    return -value if negative else value


@dataclass(frozen=True)
class _Rule:
    field: str
    unit: str
    pattern: re.Pattern[str]
    direction: str
    implied_ok: bool = False
    scale: float = 1.0


_RULES: list[_Rule] = []


def _add(
    field: str,
    unit: str,
    pattern: str,
    direction: str = "fwd",
    implied_ok: bool = False,
    scale: float = 1.0,
) -> None:
    _RULES.append(_Rule(field, unit, re.compile(pattern, re.I), direction, implied_ok, scale))


def _fwd(cue: str, value: str, lead: str = _LEAD) -> str:
    return rf"(?P<cue>{cue}){lead}{value}{_AFTER_GUARD}"


_ADJ = (
    r"(?:(?:pre-tax|after-tax|nominal|annual|equity|estimated|selected|illustrative|assumed|"
    r"applied|pro\s+forma)\s+){0,2}"
)


def _rev(value: str, cue: str) -> str:
    return rf"{value}\s*,?\s*{_ADJ}(?P<cue>{cue})"


_DISC_REV_CUE = (
    r"discount\s+rates?|WACC|weighted[\s-]+average\s+cost\s+of\s+capital|"
    r"cost\s+of\s+(?:equity|capital)"
)
_POINT_START = r"(?<![\w.,$])"

for _value in (_PCT_RANGE, _PCT_POINT):
    _add("discount_rate", "pct", _fwd(_DISCOUNT_CUE, _value))
_add("discount_rate", "pct", _rev(_PCT_RANGE, _DISC_REV_CUE), "rev")
_add("discount_rate", "pct", _rev(_POINT_START + _PCT_POINT, _DISC_REV_CUE), "rev")

for _value in (_PCT_RANGE, _PCT_POINT):
    _add("discount_rate", "pct", _fwd(_DISCOUNTED_AT_CUE, _value))

for _value in (_PCT_RANGE, _PCT_POINT):
    _add("terminal_growth", "pct", _fwd(_GROWTH_CUE, _value), implied_ok=True)
_add(
    "terminal_growth",
    "pct",
    rf"(?P<cue>{_RESPECTIVE_CUE}){_PCT_RANGE},?\s+respectively",
    "loose",
)
for _value in (_PCT_RANGE, _PCT_POINT):
    _add("terminal_growth", "pct", _fwd(_GROWTH_CUE, _value, _LOOSE_GAP), "loose")
_add("terminal_growth", "pct", _rev(_PCT_RANGE, _GROWTH_CUE), "rev")
_add("terminal_growth", "pct", _rev(_POINT_START + _PCT_POINT, _GROWTH_CUE), "rev")

for _value in (_X_RANGE, _X_POINT):
    _add("exit_multiple", "x", _fwd(_EXIT_CUE, _value), implied_ok=True)
_add("exit_multiple", "x", rf"(?P<cue>{_TERMINAL_VALUE_CUE}){_X_RANGE}", "loose")
# "applying a range of terminal multiples to ... EBITDA for the next twelve months as of
# December 31, 2030, ranging from 10.5x to 15.5x"
_add(
    "exit_multiple",
    "x",
    rf"(?P<cue>(?:exit|terminal)\s+(?:\w+\s+){{0,3}}?multiples?\s+(?:to|of|on)\b[^;%$]{{0,200}}?,?\s*"
    rf"ranging\s+from\s*){_X_RANGE}",
    "loose",
)
# percentages of book value are multiples: 75% to 150% of tangible book value = 0.75x to 1.5x
_SAME_SENTENCE = r"(?:[^.;]|\.(?=\d))"
_BOOK = r"book\s+value(?:\s+per\s+(?:common\s+)?share)?"
for _pattern in (
    rf"(?P<cue>terminal\s+values?\b{_SAME_SENTENCE}{{0,320}}?\b{_BOOK}\s+(?:multiples?\s+)?"
    rf"(?:ranging\s+from|range\s+of|of|from)\s*){_PCT_RANGE}",
    rf"(?P<cue>terminal\s+values?\b{_SAME_SENTENCE}{{0,320}}?(?:ranging\s+from|range\s+of|of|from)\s*)"
    rf"{_PCT_RANGE}\s+of\s+(?:[\w'’,-]+\s+){{0,8}}?{_BOOK}",
    rf"(?P<cue>{_BOOK}\s+multiples?\s+range\s+of\s*){_PCT_RANGE}\s+referred\s+to\s+above",
):
    _add("exit_multiple", "x", _pattern, "book", scale=0.01)
# without a unit: "exit multiples ranging from 5.0 to 7.0"
_add("exit_multiple", "x", rf"(?P<cue>{_EXIT_CUE}\s+{_BARE_LEAD}\s+){_BARE_RANGE}", "loose")
_add(
    "exit_multiple",
    "x",
    _rev(_X_RANGE, r"(?:exit|terminal)(?:\s+[A-Za-z][A-Za-z/&\-]*){0,4}?\s+multiples?"),
    "rev",
)

_add(
    "exit_multiple",
    "x",
    rf"(?P<cue>multiples?\s*,?\s*(?:ranging\s+from|range\s+of|of)\s*){_X_RANGE}"
    rf"[^.;]{{0,220}}?\bterminal\s+values?",
    "loose",
)
_add(
    "exit_multiple",
    "x",
    rf"(?P<cue>(?:earnings|EPS|price)(?:\s+per\s+share)?\s+multiples?\s+range\s+of\s*){_X_RANGE}"
    r"\s+referred\s+to\s+above",
    "loose",
)
_DISCOUNT_RULE = _RULES[0]
_ENUM_RANGE = (
    rf"\s*(?:{_FOR_NAME}|{_FOR_WORDS})?(?:,\s*|\s+and\s+|\s+or\s+)(?:and\s+)?{_ENUMERATOR}?|"
    # lettered members: "(a) 1.00x to 1.60x the estimated book value and (b) 10.0x to 16.0x"
    rf"(?:(?!{_UNIT_NUMBER}|{_OTHER_CUE})[^.;%]){{0,160}}?,?\s+and\s+\((?:b|c|ii|iii|2|3)\)\s*"
)
_ENUM_POINT = r"\s*(?:,\s*|\s+and\s+|\s+or\s+)(?:and\s+)?"
_IMPLIED_FILLER = re.compile(_IMPLIED + r"\s+(?:(?:a|an|the|range|of|illustrative)\s+){0,4}$", re.I)
# "implied net income perpetuity growth rates", "the implied DCF perpetuity growth rates"
_IMPLIED_GROWTH = re.compile(
    _IMPLIED + r"\s+(?:(?:a|an|the|range|of|illustrative|following|corresponding)\s+){0,4}"
    r"(?:(?!(?:by|using|from|with|at|applying|assuming|based)\b|terminal|equity|values?\b|price|multiple|exit|share)[\w/&-]+\s+){0,3}$",
    re.I,
)
# "Discount Rates | Perpetuity Growth Rates | 11.5% - 13.5% | (1.0)% - 1.0%" and "a discount
# rate and perpetual growth rate of 9.5% and 2.5%": the second value is the growth rate
_RATE_BEFORE = re.compile(
    r"(?:discount\s+rates?(?:\s+ranges?)?|WACC|weighted[\s-]+average\s+cost\s+of\s+capital)"
    r"(?:(?P<header>\s*[|/\n][\s|/]*)|\s+and\s+(?:an?\s+)?(?:range\s+of\s+)?)$",
    re.I,
)
_SECOND_VALUE = re.compile(rf"[\s|/]*(?:,?\s*and\s+)?(?:{_PCT_RANGE}|{_PCT_POINT})", re.I)
# "implied a range of terminal value multiples based on ..." states implied multiples,
# "implied terminal values were derived by applying ... multiples" does not
_MULTIPLE_CUE = re.compile(
    r"(?:exit|terminal)\s+(?:value\s+)?(?:(?!values?\b)[\w/&-]+\s+){0,6}?multiples?\b", re.I
)
_NOT_DISCOUNT_RATE = re.compile(r"(?:federal\s+reserve|reserve\s+bank|\bprime\b|window)\W*$", re.I)

_ANCHOR = re.compile(
    r"discount\s+(?:rate|range)|WACC|weighted[\s-]+average\s+cost|costs?\s+of\s+(?:equity|capital)|growth"
    r"|multiple|ratio|terminal\s+value|discount(?:ed|ing)\b|TGR",
    re.I,
)
_WINDOW_BEFORE = 160
_WINDOW_AFTER = 520
_ENUM_PCT_RANGE = re.compile(
    rf"(?:{_ENUM_RANGE})" + rf"(?P<lo>{_PCT_LO}){_SEP}(?P<hi>{_PCT_END})", re.I
)
_ENUM_X_RANGE = re.compile(rf"(?:{_ENUM_RANGE})" + rf"(?P<lo>{_X_LO}){_SEP}(?P<hi>{_X_END})", re.I)
_ENUM_PCT_POINT = re.compile(_ENUM_POINT + rf"(?P<pt>{_PCT_END})", re.I)
_ENUM_X_POINT = re.compile(_ENUM_POINT + rf"(?P<pt>{_X_END})", re.I)
_UNIT_TOKEN = re.compile(r"%|percent|per\s?cent|x\b|×|times", re.I)


def _windows(text: str, start: int, stop: int) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for m in _ANCHOR.finditer(text, start, stop):
        lo, hi = max(start, m.start() - _WINDOW_BEFORE), min(stop, m.end() + _WINDOW_AFTER)
        if spans and lo <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(spans[-1][1], hi))
        else:
            spans.append((lo, hi))
    return spans


def _make(
    rule: _Rule, cue: str, name: str, lo_text: str, hi_text: str, start: int, end: int
) -> Candidate | None:
    try:
        low, high = parse_number(lo_text), parse_number(hi_text)
    except ValueError:
        return None
    if rule.scale != 1.0:
        low, high = round(low * rule.scale, 6), round(high * rule.scale, 6)
    return Candidate(
        field=name,
        start=start,
        end=end,
        low=low,
        high=high,
        unit=rule.unit,
        raw_low=lo_text.strip(),
        raw_high=hi_text.strip(),
        cue=cue,
        reversed_order=rule.direction == "rev",
    )


def _discount_rate_first(
    text: str, m: re.Match[str], stop: int
) -> tuple[int, int, tuple[str, str], tuple[str, str] | None] | None:
    """Span and both values if the cue of a growth rate directly follows "discount rate(s)".

    The first value then is the discount rate and the second the growth rate; the second is
    None in a table that shows only one. Without two headers or two values: None.
    """
    cue_start = m.start("cue")
    floor = max(0, cue_start - 90)
    lead = _RATE_BEFORE.search(text[floor:cue_start])
    if lead is None:
        return None
    start = floor + lead.start()
    values = m.groupdict()
    first = (values["lo"], values["hi"]) if values.get("lo") else (values["pt"], values["pt"])
    following = _SECOND_VALUE.match(text, m.end(), stop)
    if following is not None:
        v = following.groupdict()
        second = (v["lo"], v["hi"]) if v.get("lo") else (v["pt"], v["pt"])
        return start, following.end(), first, second
    if values.get("lo") and text[m.end("lo") : m.start("hi")].strip().lower() == "and":
        # "a discount rate and perpetual growth rate of 9.5% and 2.5%"
        return start, m.end(), (first[0], first[0]), (first[1], first[1])
    return (start, m.end(), first, None) if lead.group("header") else None


def _implied_lead(text: str, rule: _Rule, m: re.Match[str]) -> int | None:
    """Where "implied" starts, if the text calls the value so ("which implied growth rates of")."""
    pattern, at = _IMPLIED_FILLER, m.start("cue")
    if rule.field == "terminal_growth":
        if rule.direction == "rev":
            at = m.start()
        else:
            pattern = _IMPLIED_GROWTH
    elif rule.field == "exit_multiple":
        if not (rule.implied_ok or _MULTIPLE_CUE.match(m.group("cue"))):
            return None
    else:
        return None
    floor = max(0, at - 90)
    lead = pattern.search(text[floor:at])
    return floor + lead.start() if lead else None


def _continuations(
    text: str, rule: _Rule, cue: str, first: Candidate, is_range: bool
) -> list[Candidate]:
    """Further members of an enumeration that follows ``first`` directly."""
    if rule.direction in ("rev", "book"):
        return []
    if rule.unit == "pct":
        pattern = _ENUM_PCT_RANGE if is_range else _ENUM_PCT_POINT
    else:
        pattern = _ENUM_X_RANGE if is_range else _ENUM_X_POINT
    out: list[Candidate] = []
    pos = first.end
    while len(out) < 6:
        nxt = pattern.match(text, pos, min(len(text), pos + 220))
        if nxt is None:
            break
        if is_range:
            lo_text, hi_text = nxt.group("lo"), nxt.group("hi")
            if not _UNIT_TOKEN.search(hi_text):
                break
        else:
            lo_text = hi_text = nxt.group("pt")
        cand = _make(rule, cue, first.field, lo_text, hi_text, first.start, nxt.end())
        if cand is None:
            break
        out.append(cand)
        pos = cand.end
    return out


_RESPECTIVELY = re.compile(r"\s*,?\s*respectively\b", re.I)


def _pair(
    text: str, rule: _Rule, cue: str, name: str, match: re.Match[str]
) -> list[Candidate] | None:
    """Two values of "costs of equity of 9.4% and 9.7%, respectively" (not a range)."""
    lo, hi = match.span("lo"), match.span("hi")
    joined = text[lo[1] : hi[0]].strip().lower()
    following = _RESPECTIVELY.match(text, hi[1])
    if joined != "and" or following is None:
        return None
    if re.search(r"\bbetween\W*$", text[match.start() : lo[0]], re.I):
        return None
    if not _UNIT_TOKEN.search(match.group("lo")):
        return None
    made = [
        _make(rule, cue, name, raw, raw, match.start(), following.end())
        for raw in (match.group("lo"), match.group("hi"))
    ]
    return [c for c in made if c is not None]


def find_candidates(text: str, start: int = 0, end: int | None = None) -> list[Candidate]:
    """Find all value phrases for the supported fields inside ``text[start:end]``.

    Overlapping matches of the same field are resolved in favour of earlier rules
    (tight before loose patterns, ranges before points). A growth rate or multiple
    introduced by *implied* (the perpetuity growth rate an exit multiple implies, or
    vice versa) is reported as ``implied_growth`` / ``implied_multiple``.
    """
    stop = len(text) if end is None else end
    found: list[Candidate] = []
    windows = _windows(text, start, stop)
    taken: dict[str, list[tuple[int, int]]] = {}
    for rule in _RULES:
        spans = taken.setdefault(rule.field, [])
        for w_start, w_stop in windows:
            for m in rule.pattern.finditer(text, w_start, w_stop):
                s, e = m.start(), m.end()
                if any(s < b and a < e for a, b in spans):
                    continue
                cue_start = m.start("cue")
                if rule.field == "discount_rate" and _NOT_DISCOUNT_RATE.search(
                    text[max(0, cue_start - 30) : cue_start]
                ):
                    continue
                gd = m.groupdict()
                is_range = bool(gd.get("lo"))
                lo_text = gd["lo"] if is_range else gd["pt"]
                hi_text = gd["hi"] if is_range else lo_text
                if rule.field == "terminal_growth" and rule.direction != "rev":
                    pair = _discount_rate_first(text, m, w_stop)
                    if pair is not None:
                        s, e, first, second = pair
                        if second is None:
                            continue  # one value under two headers
                        rates = taken["discount_rate"]
                        at = m.start("lo" if is_range else "pt")
                        rate = _make(_DISCOUNT_RULE, m.group("cue"), "discount_rate", *first, s, e)
                        if rate is not None and not any(a <= at < b for a, b in rates):
                            rates.append((s, e))
                            found.append(rate)
                        lo_text, hi_text = second
                        is_range = lo_text != hi_text
                name = rule.field
                lead = _implied_lead(text, rule, m)
                if lead is not None:
                    name = "implied_growth" if name == "terminal_growth" else "implied_multiple"
                    s = min(s, lead)  # the span must show that the value is implied
                cue = m.group("cue")
                members = _pair(text, rule, cue, name, m) if is_range and e == m.end() else None
                if members is None:
                    cand = _make(rule, cue, name, lo_text, hi_text, s, e)
                    if cand is None:
                        continue
                    members = [cand, *_continuations(text, rule, cue, cand, is_range)]
                for member in members:
                    spans.append((member.start, member.end))
                    found.append(member)
    found.sort(key=lambda c: (c.start, c.end))
    return found
