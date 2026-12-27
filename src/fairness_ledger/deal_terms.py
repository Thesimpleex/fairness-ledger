"""Deal-level grammar: offer price, advisor fees and valuation dates.

These finders complement :mod:`fairness_ledger.grammar` (valuation parameters). Each
returns :class:`Term` objects whose span is the dollar phrase itself (``$2.5 million``,
``$44.76 to $51.30``); contextual decisions (section, analysis type) are made in
:mod:`fairness_ledger.extract`.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from .advisors import Mention, MentionIndex
from .grammar import DASHES

_MONEY = (
    r"(?<![\w.])(?:U\.S\.)?\$\s?(?P<n>\d{1,4}(?:,\d{3})*(?:\.\d+)?)"
    r"(?:\s*(?P<s>million|billion|thousand))?"
)
_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_MONTH_LIST = [m.lower() for m in _MONTHS.split("|")]
_DATE_MDY = re.compile(rf"(?P<m>{_MONTHS})\s+(?P<d>\d{{1,2}}),?\s+(?P<y>(?:19|20)\d{{2}})", re.I)
_DATE_DMY = re.compile(rf"(?P<d>\d{{1,2}})\s+(?P<m>{_MONTHS}),?\s+(?P<y>(?:19|20)\d{{2}})", re.I)
_SENT_SPLIT = re.compile(
    r"(?<!\b[A-Z]\.)(?<!Inc\.)(?<!Co\.)(?<!Corp\.)(?<!Ltd\.)(?<!No\.)"
    r"(?<=[.;!?])\s+(?=[A-Z\"'(\[$])|\n"
)


@dataclass(frozen=True)
class Term:
    """A deal-level value; ``house`` is set for fees."""

    field: str
    start: int
    end: int
    low: float
    high: float
    unit: str
    raw_low: str
    raw_high: str
    house: str = ""


def money_value(amount: str, scale: str | None, unit: str) -> float:
    """Numeric value of a dollar phrase in dollars (``usd``) or millions (``usd_million``)."""
    value = float(amount.replace(",", ""))
    factor = {"thousand": 1e3, "million": 1e6, "billion": 1e9}.get((scale or "").lower(), 1.0)
    dollars = value * factor
    return dollars if unit == "usd" else dollars / 1e6


def reparse_money(span_text: str, unit: str) -> list[float]:
    """All dollar values in ``span_text`` in the given unit (used by the provenance check).

    A range with one scale word ("$11-14 million") yields both endpoints.
    """
    out: list[float] = []
    for m in _FEE_AMOUNT.finditer(span_text):
        low, high = _amount_values(m, unit)
        out.append(low)
        if m.group("n2") or m.group("n3"):
            out.append(high)
    return out


def sentence_bounds(text: str, position: int, window: int = 900) -> tuple[int, int]:
    """Start and end of the sentence around ``position`` (bounded by ``window``)."""
    lo = max(0, position - window)
    s = lo
    for boundary in _SENT_SPLIT.finditer(text, lo, position):
        s = boundary.end()
    hi = min(len(text), position + window)
    following = _SENT_SPLIT.search(text, position, hi)
    return s, following.start() if following else hi


# -- offer price ---------------------------------------------------------------------

_OFFER = re.compile(
    r"(?:entitled\s+to\s+receive|right\s+to\s+receive|will\s+receive|receive|"
    r"merger\s+consideration\s+of|consideration\s+of|offer\s+price\s+of|purchase\s+price\s+of|"
    r"price\s+of|(?:will|to)\s+pay|amount\s+in\s+cash\s+equal\s+to|cash\s+equal\s+to)\s+"
    r"(?:(?:an\s+amount\s+)?(?:in\s+cash\s+)?(?:equal\s+to\s+)?|approximately\s+|\(a\)\s+)?"
    + _MONEY,
    re.I,
)
# "if you own 100 shares, you will receive $3,500 in cash"
_EXAMPLE = re.compile(
    r"\bown(?:s|ed)?\s+(?:\d[\d,]*|one\s+hundred)\s+(?:\w+\s+){0,4}?shares\b", re.I
)
_MIXED_AFTER = re.compile(
    r"\s*,?\s*(?:and|plus|together\s+with)\s+(?:\(?[a-z0-9]\)\s+)?"
    r"(?:\d[\d.,]*|one|a\s+fraction|the\s+(?:remainder|balance)|[\d.,]+\s+of\s+a)"
    r"[^;$]{0,60}?(?:shares?|common\s+stock|stock|units)",
    re.I,
)
_NOT_OFFER_BEFORE = re.compile(
    r"premium|closing\s+(?:stock\s+)?price|trading\s+price|"
    # directly before "price of $18.10"
    r"\b(?:closing|trading|market|redemption|conversion)\s+(?:(?:stock|share|sales?|market)\s+)?$|\bhigh\b|\blow\b|average|VWAP|"
    r"52-week|termination|break-?up|exercise\s+price|strike|option|warrant|liquidation|fee|"
    r"book\s+value|reference\s+price|unaffected|value\s+per\s+share|proposal|between|"
    r"increase|increased|reduc|initial|revised|preferred|series\s+[a-z]\b|CVR|implied|"
    r"aggregate|equity\s+value|transaction\s+value",
    re.I,
)


# another part of the consideration in the same sentence: shares or contingent rights
_OTHER_PART = re.compile(
    r"(?<![\d$.,])(?<!\$\s)\d{1,2}\.\d{2,7}\b(?:\s*\([^)]{0,140}\))?\s+(?:of\s+(?:a|an|one)\s+)?"
    r"(?:(?:newly|validly|fully|duly|issued|paid|nonassessable|non-assessable|and|an?)[\s,]+){0,8}"
    r"(?:(?:(?-i:[A-Z][\w.&'\u2019-]*)|common|ordinary|class|series|subordinate|voting|of|a)\s+){0,6}"
    r"(?:shares?|units?|stock|ADSs?)\b|"
    r"(?:contingent\s+(?:value|payment|consideration)\s+rights?|\bCVRs?\b|proceeds?\s+rights?)|"
    r"\bworth\s+of\s+(?:[\w.&'-]+\s+){0,4}(?:shares|units|stock)\b|"
    r"\b(?:the\s+)?exchange\s+ratio\b|\bstock\s+(?:election\s+)?consideration\b|\bstock\s+election\b|"
    r"\bmixed\s+(?:election|consideration)\b",
    re.I,
)
_RECEIVES = re.compile(
    r"right\s+to\s+receive|entitled\s+to\s+receive|converted\s+into|will\s+receive|consideration",
    re.I,
)
_BLANK_CHECK = re.compile(r"\btrust\s+account\b", re.I)


def _is_blank_check(text: str) -> bool:
    """Is the filing a SPAC merger proxy? Its holders keep shares or redeem at trust value."""
    return sum(1 for _ in _BLANK_CHECK.finditer(text, 0, 600_000)) >= 15


_AWARDS = re.compile(r"\b(?:options?|awards?|RSUs?|restricted|multiplied|divided)\b", re.I)


# what holders receive: "each share will be converted into the right to receive ..."
_CONVERSION = re.compile(
    r"convert(?:ed|s)?\s+(?:automatically\s+)?(?:into|to)\s+(?:(?:and\s+)?[^.;$]{0,90}?\s+)?"
    r"right\s+to\s+receive\b|"
    r"(?:holders?|stockholders?|shareholders?|unitholders?|you)\s+(?:of\s+[^.;$]{0,60}\s+)?will\s+"
    r"(?:be\s+entitled\s+to\s+|have\s+the\s+right\s+to\s+)?receive\b",
    re.I,
)
_NOT_COMMON = re.compile(
    r"\b(?:options?|awards?|RSUs?|PSUs?|restricted|warrants?|notes?|dissent\w*|fractional|"
    r"equity-based)\b",
    re.I,
)


# "the right to receive (i) one Globex common unit and (ii) an amount in cash"
_ONE_FOR_ONE = re.compile(
    r"^[\s,:]*(?:\(?(?:i|a|1|x)\)\s*)?one\s+(?:[\w.&'\u2019()-]+\s+){0,6}?(?:shares?|units?|ADSs?)\b",
    re.I,
)


def _conversions(text: str, limit: int) -> tuple[int, int]:
    """Statements of what a common share becomes: with shares of another company, cash only."""
    mixed = cash = 0
    for m in _CONVERSION.finditer(text, 0, min(len(text), limit)):
        if _NOT_COMMON.search(text, max(0, m.start() - 160), m.start()):
            continue
        what = re.split(r"\.\s+[A-Z]|\n[A-Z][^\n]{40}", text[m.end() : m.end() + 420])[0]
        if _NOT_COMMON.search(what[:60]):
            continue
        if _OTHER_PART.search(what) or _ONE_FOR_ONE.search(what):
            mixed += 1
        elif "$" in what and "cash" in what:
            cash += 1
    return mixed, cash


def _with_other_part(text: str, amount: str, limit: int) -> int:
    """Sentences that give holders this amount in cash together with something else."""
    count = 0
    for m in re.finditer(rf"\$\s?{re.escape(amount)}(?![\d.]*\d)", text[:limit]):
        s, e = sentence_bounds(text, m.start(), 500)
        part = _OTHER_PART.search(text, m.end(), e)
        if (
            part
            and _RECEIVES.search(text, s, m.start())
            and not _AWARDS.search(text, s, part.end())
        ):
            between = text[m.end() : part.start()]
            count += bool(re.search(r"\band\b|\bplus\b", between)) and "$" not in between
    return count


def find_offer_price(text: str, limit: int = 1_500_000) -> Term | None:
    """Per-share cash consideration, if one consistent cash price is stated at least twice.

    Matches of the consideration pattern vote; the most frequent price wins (ties:
    earliest). The price counts only if holders receive cash and nothing else: statements
    with share consideration, an election between cash and shares or a contingent right in
    the same sentence count against it. A proxy that mostly says that shares are converted
    into shares of another company has no offer price, nor has a SPAC merger.
    """
    votes: Counter[float] = Counter()
    against: Counter[float] = Counter()
    first: dict[float, re.Match[str]] = {}
    for m in _OFFER.finditer(text, 0, min(len(text), limit)):
        after = text[m.end() : m.end() + 160]
        cash_at = after[:70].find("cash")
        if cash_at < 0 and "cash" not in text[max(0, m.start() - 40) : m.start()]:
            continue
        price = money_value(m.group("n"), m.group("s"), "usd")
        if not 0.5 <= price <= 5000:
            continue
        tail = after[cash_at + 4 :] if cash_at >= 0 else after
        if _MIXED_AFTER.match(tail) or (
            re.match(r"\s*,\s*\(?[a-z]{1,3}\)\s+[\d.,]+\s+(?:of\s+a\s+)?shares?", tail, re.I)
            and not re.search(r"\bor\b", tail[:200])
        ):
            against[price] += 1
            continue
        before = text[max(0, m.start() - 70) : m.start()]
        if _NOT_OFFER_BEFORE.search(before):
            continue
        s, e = sentence_bounds(text, m.start(), 700)
        sentence = text[s:e]
        if _EXAMPLE.search(sentence):
            continue
        votes[price] += 1
        first.setdefault(price, m)
        if _RECEIVES.search(sentence) and _OTHER_PART.search(sentence):
            against[price] += 1
    if not votes or _is_blank_check(text):
        return None
    best = max(votes, key=lambda p: (votes[p], -first[p].start()))
    if votes[best] < 2 or against[best] >= max(1.0, 0.25 * votes[best]):
        return None
    m = first[best]
    mixed, cash = _conversions(text, limit)
    if mixed >= 2 and mixed > cash:
        return None
    if _with_other_part(text, m.group("n"), limit) >= max(2.0, 0.25 * votes[best]):
        return None
    raw = text[m.start("n") - 1 : m.end()]
    raw = raw[raw.index("$") :]
    return Term("offer_price", m.start("n") - 1, m.end(), best, best, "usd", raw, raw)


# -- advisor fees --------------------------------------------------------------------

_FEE_WORD = re.compile(r"\bfees?\b|\bcompensation\b|\bpa(?:y|id)\b", re.I)
_ADVISORY = re.compile(
    r"opinion|financial\s+advis|advisory|engagement|transaction\s+fee|for\s+(?:its|such|their)\s+services|services\s+rendered|"
    r"success\s+fee|retain|investment\s+bank",
    re.I,
)
_AGREED = re.compile(r"\bagreed\b|\bwill\b|entitled|engagement|pursuant|became|estimated", re.I)
_PAST = re.compile(
    r"(?:two|three|2|3)[\s-]years?\b[^.;]{0,60}(?:prior|preceding|period|before|ended)|"
    r"\b(?:prior|preceding|past|last|previous)\s+(?:two|three|2|3)\b|"
    r"\breceived\s+(?:\w+\s+){0,2}aggregate\s+(?:fees|compensation)|"
    r"aggregate\s+(?:amount\s+of\s+)?(?:fees|compensation)\s+(?:that\s+)?(?:[\w'.&]+\s+){0,5}?"
    r"(?:received|recogni[sz]ed|paid)\b|\bperiod\s+(?:beginning|commencing|between)\b|\bunrelated\b|\bpreviously\s+provided\b|\bin\s+the\s+past\b|\bhave\s+paid\s+fees\b|"
    r"for\s+which\s+(?:[\w'.&]+\s+){1,5}received|^\W*In\s+(?:19|20)\d\d,|portfolio\s+companies|period\s+from\s+January|"
    r"\bwith\s+(?:the|its|our)\s+(?:19|20)\d\d\s+(?:merger|transaction|acquisition|offering)",
    re.I,
)
_RECEIVED = re.compile(
    r"\b(?:has|have|had)\s+(?:[\w,]+\s+){0,4}received\b[^.;]{0,80}\b(?:fees?|compensation)", re.I
)
_FOR_THIS_OPINION = re.compile(
    r"\b(?:upon|for|with|concurrently\s+with|as\s+a\s+result\s+of|following)\s+(?:the\s+|its\s+)?"
    r"(?:delivery|rendering|issuance|delivering|providing)\b[^.;$]{0,60}\bopinions?\b",
    re.I,
)
_OTHER_FEE = re.compile(
    r"terminat\w*\s+(?:[\w-]+\s+){0,2}(?:fee|payment|amount)|break-?up|filing\s+fee|solicit|severance|\bdirectors?\s+(?:fees?|compensation)|"
    r"\blegal\s+fees|attorneys?|audit(?:or)?s?\s+fees|interchange|information\s+agent|"
    r"proxy\s+(?:advis|firm)|currently\s+negotiating|would\s+likely|annual\s+fee|management\s+fee|consulting\s+fees|"
    r"per\s+(?:year|annum)|commitment\s+fee|(?:acquisition|disposition|loan\s+coordination)\s+fee|"
    r"minimum\s+of\s+\$[^$]{0,30}\bin\s+cash\s+on\b",
    re.I,
)
# a payment on termination or a bonus, unless the sentence is about the fee of the engagement
_TERMINATION = re.compile(r"terminat|\bbonus", re.I)
_ENGAGEMENT_FEE = re.compile(
    r"\b(?:advisory|transaction|success|opinion|engagement)\s+fees?\b", re.I
)
_FINANCING_FEE = re.compile(
    r"underwrit|book-?\s?runn|lead\s+arrang|arranger|placement|financing|\blender|gross\s+proceeds|"
    r"public\s+offering|\bIPO\b|trust\s+account|capital\s+rais",
    re.I,
)
_FINANCING_ROLE = re.compile(
    r"participat\w+\s+in\s+the\s+financing|\barrangers?\b|book-?\s?runner|co-?manager|\bunderwriters?\b|"
    r"\b(?:to\s+)?lend(?:er|ing|s)?\b|initial\s+purchaser|financing\s+commitments?|public\s+offering",
    re.I,
)
_EXPENSES = re.compile(r"(?:reimburs|expenses|out-of-pocket|indemnif)(?!.*\bfee\b)", re.I | re.S)
_OPINION_WORDS = (
    r"(?:deliver(?:y|ed|ing|s)?|render(?:ed|ing|s)?|issu(?:ance|ed|ing)|provid(?:ed|ing)|providing|"
    r"in\s+connection\s+with|for)"
)
_OPINION_RIGHT = re.compile(rf"\b{_OPINION_WORDS}\b[^.;$]{{0,90}}?\bopinions?\b", re.I)
_OPINION_LEFT = re.compile(
    r"\bopinion\s+fees?\s+(?:of|equal\s+to)?\s*(?:approximately\s+)?$|"
    r"\b(?:upon|for|with)\s+(?:the\s+|its\s+)?(?:delivery|rendering|issuance|delivering|providing)[^.;$]{0,70}opinions?,?"
    r"(?:(?!\band\b|as\s+well|\bplus\b|additional|transaction|contingent|advisory|success|completion)"
    r"[^.;$]){0,60}\bfees?\s+(?:of|equal\s+to)\s*(?:approximately\s+)?$",
    re.I,
)
# "(b) $31.0 million base fee and up to $2.5 million ...": no statement of its own
_UNSPOKEN = re.compile(r"(?!.*\b(?:payable|paid|due|earned)\b)\W*(?:[\w-]+\W+){0,7}", re.I | re.S)
_NOT_FOR_OPINION = re.compile(
    r"as\s+of\s+the\s+(?:date\s+of\s+(?:the\s+)?)?delivery|"
    r"opinions?\s+(?:related|relating|with\s+respect)\s+to\s+[^.;$]{0,80}\bpotential\b|"
    r"work\s+necessary|completed\s+its\s+work|whether\s+it\s+(?:was|would\s+be)\s+able|"
    r"(?:another|any\s+(?:additional|further|subsequent|other)(?:\s+(?:or|and)\s+\w+)?)\s+opinion",
    re.I,
)
_PER_SHARE = re.compile(
    r"\bper\s+(?:\w+\s+){0,2}share\b|^\s*(?:per|a|each)\s+(?:month|quarter)", re.I
)
_RETAINER_RIGHT = re.compile(r"^\s+(?:[\w-]+\s+){0,2}(?:retainer|engagement|initial)\b", re.I)
_CLOSING = re.compile(
    r"\b(?:if|in\s+the\s+event)\b[^.;$]{0,170}?\b(?:is|are|be|been)\s+(?:consummated|completed)\b|"
    r"(?:contingent|conditional|conditioned|payable|due|paid|earn(?:ed)?|become|only)\b[^.;$]{0,70}?"
    r"\b(?:closing|consummat\w+|completion|completed|effective(?:ness|\s+time)|closes)\b|"
    r"^[\s,]*(?:\w+\s+){0,3}(?:upon|at|following|on|after)\s+(?:the\s+)?(?:successful\s+)?"
    r"(?:closing|consummation|completion)",
    re.I,
)
_NOT_CLOSING = re.compile(
    r"\b(?:not|no\s+(?:portion|part)|neither|regardless|irrespective)\b", re.I
)
_SIGNING = re.compile(
    r"retainer|up-?front|non-?refundable\s+fee|monthly|quarterly|announcement|"
    r"(?:upon|on|at|with|following|when|for)\s+(?:the\s+)?(?:[\w']+\s+){0,4}?(?:execution|signing|entry|entering|engagement|"
    r"commencement|executed|signed|engaged|entered|announced|entry)\b|(?:merger\s+agreement|engagement\s+letter)\s+was\s+(?:executed|signed)",
    re.I,
)
# a whole fee is a signing fee only if it is payable then; "estimated as of the date of
# announcement" merely dates the estimate
_PAID_AT_SIGNING = re.compile(
    r"^[\s,]*(?:\([^)]{0,60}\)[\s,]*)?(?:(?:payable|paid|due|earned|received|fee|became|was|is|to|the|and|which)\s+|(?-i:[A-Z])[\w.&'\u2019-]*\s+){0,9}"
    r"(?:upon|on|at|with|following|when|concurrently\s+with)\s+[^.;$]{0,60}?"
    r"\b(?:execution|signing|entry|entering|engagement|commencement|executed|signed|engaged|entered|"
    r"announced|announcement)\b",
    re.I,
)
_SIGNING_LEFT = re.compile(
    r"\b(?:retainer|signing|announcement|monthly|quarterly|engagement|periodic|initial)\s+(?:fees?|payments?)\b[^$]{0,30}$|"
    r"\bretainers?\s+(?:of|equal\s+to|totall?ing)\s*(?:approximately\s+)?$",
    re.I,
)
_PART_RIGHT = re.compile(
    r"^\)?\s*(?:\([^)]{0,40}\)\s*)?,?\s*(?:\(\w\)\s*)?of\s+(?:which|(?:such|this|that|the)\s+(?:fee|amount|compensation))\s+"
    r"(?!(?:(?:an?|the)\s+(?:\w+\s+){0,2}(?:portion|part|majority|remainder|balance))|"
    r"half\b|one[\s-]\w+|two[\s-]\w+|\d+%|portions)\w",
    re.I,
)
_WHOLE_RIGHT = re.compile(
    r"\bof\s+which,?\s*(?:\(\w{1,3}\)\s*)?(?:(?:an?\s+)?(?:opinion|announcement|retainer)\s+fees?\s+of\s+)?"
    r"(?:approximately\s+|up\s+to\s+|an?\s+)?$",
    re.I,
)
_PART_LEFT = re.compile(
    r"(?:of\s+which|against\s+which|inclusive\s+of|consisting\s+of|comprised\s+of|including)\b[^.;$]{0,60}$|"
    r"\bthe\s+remaining\s+(?:approximately\s+)?$",
    re.I,
)
_PORTION_LEFT = re.compile(
    r"\b(?:portion|part|installment)\s+of\s+(?:the|its|such|this|that)\s+(?:\w+\s+){0,3}fee\b[^$]{0,30}$",
    re.I,
)
_PART_NEXT = re.compile(r"(?:^|[,;]|\band\b)[^.;$]{0,40}$", re.I)
_ADDITIONAL = re.compile(
    r"\b(?:additional|incremental|further|supplemental|discretionary)\s+(?:\w+\s+){0,2}"
    r"(?:fees?|compensation|amount)\b|\b(?:additional|further|plus)\b[^.;$]{0,30}$",
    re.I,
)
_MAY_PAY = re.compile(r"^\W*In\s+addition,?\s[^$]{0,120}\bmay\b[^$]{0,30}\b(?:pay|receive)\b", re.I)
_FEE_LABEL = re.compile(
    r"\bfees?\b(?!(?:,|\s+and|\s+or)\s+(?:\w+\s+)?(?:expenses|costs))|\bcompensation\b|"
    r"\bsuch\s+amount\s+(?:was|is)\s+(?:calculated|estimated)\b",
    re.I,
)
_FEE_RIGHT = re.compile(r"^\s+(?:[\w-]+\s+){0,3}fee\b", re.I)
_PAID_LEFT = re.compile(r"\bpa(?:y|id)\s+(?:[A-Z][\w.&'-]*\s+){1,5}(?:an\s+additional\s+)?$")
# "will be entitled to an additional $6,400,000, payable upon consummation of the mergers",
# "approximately $31,000,000 is expected to become payable to Barclays on completion"
_PAYABLE_RIGHT = re.compile(
    r"^\W*(?:(?:will|is|are|be|to|and|which|that|expected|also|become|becomes)\s+){0,6}payable\s+"
    r"(?:to\s+(?:[A-Z][\w.&'\u2019-]*\s+){1,4})?(?:if|only|up?on|on|at)\b"
)
# "all but $1.5 million of which will become payable only if the merger is consummated"
_ALL_BUT = re.compile(r"\ball\s+but\s+(?:approximately\s+)?$", re.I)
# "pay Stone Point Capital LLC a transaction fee of $15.0 million": a company, not an advisor
_PAYEE = re.compile(
    r"\bpa(?:y|id|ying)\s+(?P<who>(?:(?:[A-Z][\w.&'\u2019-]*|and),?\s+){1,9}?(?:LLC|L\.?P\.?|Inc\.?|Corp\.?|"
    r"Ltd\.?|Holdings|Sponsor))\s"
)
_NUMBER = r"\d{1,4}(?:,\d{3})*(?:\.\d+)?"
_SCALE = r"million|billion|thousand"
_FEE_AMOUNT = re.compile(
    rf"(?<![\w.])(?:U\.?S\.?\s?)?\$\s?(?P<n>{_NUMBER})(?:\s*(?P<s0>{_SCALE}))?"
    rf"(?:\s*(?:[{DASHES}]|to)\s*(?:\$\s?(?P<n2>{_NUMBER})|(?P<n3>{_NUMBER})(?=\s*(?:{_SCALE}))))?"
    rf"(?:\s*(?P<s>{_SCALE}))?(?![\d%])",
    re.I,
)

_FEE_BETWEEN = re.compile(_FEE_AMOUNT.pattern.replace("|to)", "|to|and)", 1), re.I)


def _amount_values(m: re.Match[str], unit: str) -> tuple[float, float]:
    """Low and high of a dollar amount; both are equal unless a range is stated."""
    first = m.group("s0") or m.group("s")
    low = money_value(m.group("n"), first, unit)
    second = m.group("n2") or m.group("n3")
    if second is None:
        return low, low
    return low, money_value(second, m.group("s") or m.group("s0"), unit)


# Full stops of abbreviations ("J.P. Morgan", "Inc.") must not end a clause.
_ABBREVIATION = re.compile(r"\b(?:(?:[A-Z]\.){1,4}|(?:Inc|Co|Corp|Ltd|No|Mr|Ms|Dr|approx)\.)")


def _without_abbreviation_stops(text: str) -> str:
    return _ABBREVIATION.sub(lambda m: m.group().replace(".", " "), text)


def _introduced_as_fee(left: str, right: str) -> bool:
    """Is the amount introduced as a fee: "a fee of $X", "a $X fee", "paid Barclays $X"?"""
    if _FEE_RIGHT.match(right) or _PAID_LEFT.search(left) or _PAYABLE_RIGHT.match(right):
        return True
    labels = list(_FEE_LABEL.finditer(left))
    if not labels:
        return False
    between = left[labels[-1].end() :]
    return "%" not in between and len(between) <= 280


@dataclass(frozen=True)
class _Amount:
    """A dollar amount with the wording before it, after it and in its own clause."""

    match: re.Match[str]
    left: str
    right: str
    clause: str
    follow: str

    @property
    def values(self) -> tuple[float, float]:
        return _amount_values(self.match, "usd_million")


# where the statement about one amount ends and the statement about its parts begins
_CLAUSE_CUT = re.compile(
    r"[,(;]?\s*(?<!payment\s)(?:(?:all|substantially\s+all|half|one-\w+|portions|an?\s+(?:\w+\s+){0,2}(?:portion|part)|"
    r"the\s+(?:\w+\s+)?majority)\s+)?of\s+which\b|"
    r"[,(;]?\s*\b(?:less|plus|inclusive|together\s+with|against\s+which|in\s+addition\s+to)\b|"
    r"[,(;]?\s*\bwhich\s+(?:\w+\s+){0,2}includes?\b|"
    r",?\s*\b(?:and\s+)?the\s+(?:remainder|remaining|balance|rest)\b|"
    r",?\s*\bwhich\s+(?:\w+\s+){0,2}(?:fee|amount|portion)?\s*(?:will|is|shall)\s+(?:be\s+)?(?:fully\s+)?credit",
    re.I,
)


def _depends_on_closing(clause: str) -> bool:
    """Does the clause tie the amount to closing ("not contingent upon closing" does not)?"""
    for m in _CLOSING.finditer(clause):
        before = clause[max(0, m.start() - 30) : m.start()]
        if not _NOT_CLOSING.search(before + m.group()):
            return True
    return False


def _own_clause(right: str) -> str:
    # "(against which the initial fee was credited)" does not end the statement
    right = re.sub(
        r"\((?:against|inclusive|less|including|of\s+which)\b[^()$]{0,120}\)", " ", right
    )
    part = _PART_RIGHT.match(right)
    begin = part.end() if part else 0
    cut = _CLAUSE_CUT.search(right, begin)
    return right[: cut.start()] if cut else right


def _fee_matches(text: str, start: int, end: int) -> list[re.Match[str]]:
    """Dollar amounts and ranges; "and" joins a range only in "between $41 and $42 million"."""
    out: list[re.Match[str]] = []
    position = start
    while m := _FEE_AMOUNT.search(text, position, end):
        if re.search(
            r"\bbetween\s+(?:approximately\s+)?$", text[max(start, m.start() - 30) : m.start()]
        ):
            m = _FEE_BETWEEN.match(text, m.start(), end) or m
        out.append(m)
        position = m.end()
    return out


def _sentence_amounts(text: str, start: int, end: int) -> list[_Amount]:
    matches = _fee_matches(text, start, end)
    plain = _without_abbreviation_stops(text[start:end])
    out = []
    for i, m in enumerate(matches):
        lo = matches[i - 1].end() if i else start
        hi = matches[i + 1].start() if i + 1 < len(matches) else end
        left = plain[max(lo, m.start() - 420) - start : m.start() - start]
        right = plain[m.end() - start : hi - start]
        out.append(_Amount(m, left, right, _own_clause(right)[:480], plain[m.end() - start :]))
    return out


# "fees in excess of $75,000", "subject to upward adjustment by approximately $11.5 million"
_CHANGE_LEFT = re.compile(
    r"(?:\bin\s+excess\s+of|(?<!not\sto\s)(?<!not\s)\bexceed(?:s|ing)?|\b"
    r"(?:adjust(?:ed|ment)|increased?|reduced?|reduction|decreased?)\s+(?:\w+\s+){0,2}?(?:by|of))\s*"
    r"(?:(?:up\s+to|approximately|an\s+additional)\s+)*$",
    re.I,
)


def _is_excluded(amount: _Amount) -> bool:
    """Financing roles, expenses, share prices and implausibly small or large amounts."""
    low, high = amount.values
    return (
        bool(_FINANCING_FEE.search(amount.left[-90:] + " | " + amount.clause[:60]))
        or bool(_EXPENSES.search(amount.left[-70:]))
        or bool(_CHANGE_LEFT.search(amount.left))
        or bool(_ALL_BUT.search(amount.left))
        or bool(_PER_SHARE.search(amount.right[:60]))
        or not 0.01 <= low <= high <= 1000
    )


def _fee_kinds(
    amounts: list[_Amount], houses: list[list[str]], sentence: str, passage: str
) -> list[list[str]]:
    """Fields of each amount of one sentence (empty: retainer, signing fee, expenses, ...)."""
    kinds: list[list[str]] = []
    in_parts = False
    totals: set[str] = set()
    fee_before = False
    several = bool(_OTHER_ENGAGEMENT_FEE.search(passage) or _MORE_FEES.search(sentence))
    for i, a in enumerate(amounts):
        has_total = bool(totals.intersection(houses[i]))
        whole = bool(_WHOLE_RIGHT.search(a.right)) and i + 1 < len(amounts)
        part = not whole and (
            bool(_PART_RIGHT.match(a.right))
            or bool(_PART_LEFT.search(a.left))
            or bool(_PORTION_LEFT.search(a.left))
            or (in_parts and i > 0 and bool(_PART_NEXT.search(a.left[-60:])))
        )
        in_parts = in_parts or part or whole or " of which " in a.right
        # "for its opinion an aggregate fee of $1.8 million, $200,000 of which upon delivery"
        divided = i + 1 < len(amounts) and bool(
            _WHOLE_FEE.search(a.left)
            and _PART_RIGHT.match(amounts[i + 1].right)
            and _OPINION_RIGHT.search(amounts[i + 1].clause)
        )
        opinion = bool(_OPINION_RIGHT.search(a.clause)) or (
            bool(_OPINION_LEFT.search(a.left)) and not divided
        )
        unfinished = bool(_NOT_FOR_OPINION.search(a.clause))
        opinion = opinion and not unfinished
        closing = _depends_on_closing(a.clause)
        if part and not closing and not opinion and _UNSPOKEN.fullmatch(a.right):
            closing = _depends_on_closing(a.follow[:200])
        when = _SIGNING if part else _PAID_AT_SIGNING
        signing = bool(when.search(a.clause[:150])) or bool(_SIGNING_LEFT.search(a.left))
        signing = signing or bool(_RETAINER_RIGHT.match(a.right))
        found: list[str] = []
        if _is_excluded(a) or _CREDITED.match(a.right):
            pass
        elif part:
            if opinion:
                found = ["fee_opinion"]
            elif closing and not signing:
                found = ["fee_contingent"]
        elif i > 0 and fee_before and _NEXT_FEE.search(a.left) and (opinion or closing):
            found = ["fee_opinion"] if opinion else ["fee_contingent"]
        elif _introduced_as_fee(a.left, a.right):
            fee_before = True
            additional = bool(_ADDITIONAL.search(a.left) or _MAY_PAY.search(a.left))
            if opinion:
                others = any(
                    j != i
                    and _introduced_as_fee(x.left, x.right)
                    and not any(" of which " in y.right for y in amounts[i:j])
                    for j, x in enumerate(amounts)
                )
                alone = not (has_total or additional or others) and (
                    not several or bool(_WHOLE_FEE.search(a.left))
                )
                found = ["fee_total", "fee_opinion"] if alone else ["fee_opinion"]
            elif additional:
                found = ["fee_contingent"] if closing or _ALL_AT_CLOSING.match(a.right) else []
            elif not _MAIN_FEE.search(a.left[-120:]) and any(
                _MAIN_FEE.search(x.left[-120:]) for x in amounts[i + 1 :]
            ):
                found = []  # a periodic or announcement fee before the main fee
            elif not signing and not has_total and not (unfinished and not closing):
                found = ["fee_total"]
                totals.update(houses[i])
        kinds.append(found)
    return kinds


_OTHER_ENGAGEMENT_FEE = re.compile(
    r"\d(?:\.\d+)?\s?%|additional\s+(?:fee|compensation|\$)|transaction\s+fee|success\s+fee|completion\s+fee|advisory\s+fee|"
    r"credit(?:ed|able)|aggregate\s+fee|\bbalance\b|\bremainder\b|fee\s+(?:for|in)\s+(?:such|its|connection)",
    re.I,
)
_TO_NAME = re.compile(
    r"\s+(?:(?:as\s+)?(?:an?\s+)?(?:\w+\s+)?fee\s+)?(?:\([^)]{0,40}\)\s+)?to\s+", re.I
)
# "$1 million upon delivery of the opinion and $5 million upon the closing"
_NEXT_FEE = re.compile(
    r"(?:[,;]|\band\b|\bplus\b|,\s+with)\s*(?:\(\w{1,3}\)\s*)?(?:(?:approximately|up\s+to|an\s+additional)\s+)*$",
    re.I,
)
_ALL_AT_CLOSING = re.compile(
    r"\s*,?\s*(?:all|(?:the\s+)?payment)\s+of\s+which\s+(?:is|will\s+be)\s+(?:contingent|payable|conditional)"
    r"[^.;$]{0,50}\b(?:closing|consummation|completion)\b",
    re.I,
)
# another fee of the same engagement in the same sentence
_MORE_FEES = re.compile(
    r"\d(?:\.\d+)?\s?%|\badditional\b|(?:transaction|success|completion|advisory|aggregate)\s+fee|"
    r"credit(?:ed|able)|\bbalance\b|\bremainder\b",
    re.I,
)
_MAIN_FEE = re.compile(
    r"\b(?:transaction|success|completion|aggregate|total)\s+(?:\w+\s+)?fees?\b", re.I
)
_MAIN_FEE_OF = re.compile(
    r"\b(?:transaction|advisory|success)\s+fee\s+(?:of|equal|estimated|that)\b|"
    r"\bfor\s+its\s+services\s+in\s+connection\s+with\s+the\s+(?:proposed\s+)?(?:merger|transaction)",
    re.I,
)
_WHOLE_FEE = re.compile(r"\b(?:aggregate|total)\s+(?:\w+\s+)?fees?\b[^$]{0,60}$", re.I)
_CREDITED = re.compile(r"^\W*of\s+which\s+(?:\w+\s+){0,3}credit(?:ed|able)\b", re.I)
_EACH_OF = re.compile(r"\beach\s+of\b", re.I)


def _amount_houses(
    text: str, start: int, amount: re.Match[str], mentions: list[Mention], fallback: str
) -> list[str]:
    """The advisor (or advisors: "each of X and Y") an amount of one sentence belongs to."""
    if not mentions:
        return [fallback]
    following = _TO_NAME.match(text, amount.end())
    if following:
        named = [m.house for m in mentions if m.start == following.end()]
        if named:
            return named
    preceding = [m for m in mentions if m.start < amount.start()]
    if not preceding:
        return [mentions[0].house]
    if len(preceding) >= 2 and _EACH_OF.search(text[start : preceding[-2].start]):
        return list(dict.fromkeys(m.house for m in preceding[-2:]))
    return [preceding[-1].house]


def find_fee_terms(
    text: str,
    index: MentionIndex,
    start: int = 0,
    end: int | None = None,
    advisor_at: Callable[[int], str] | None = None,
) -> list[Term]:
    """Fee amounts disclosed for a financial advisor of this transaction.

    Every amount gets one field: a transaction fee, an aggregate fee or a fee for the
    advisor's services is ``fee_total``, also if it is payable only at closing; a part payable
    for the opinion is ``fee_opinion``; a part or an additional amount that depends on closing
    is ``fee_contingent``. If the opinion fee is the only fee of the engagement it is
    ``fee_total`` and ``fee_opinion``. Retainers, signing fees, expenses, financing roles and
    earlier engagements are left out.

    Parameters
    ----------
    text, index
        Document text and its advisor mentions.
    start, end
        Part of the text to search.
    advisor_at
        Fallback that names the advisor of the section at a position ("" if unknown).
    """
    stop = len(text) if end is None else end
    blank_check = _is_blank_check(text)
    out: list[Term] = []
    done = -1
    for m in _FEE_AMOUNT.finditer(text, start, stop):
        if m.start() < done:
            continue
        s, e = sentence_bounds(text, m.start(), 1100)
        done = e
        sentence = text[s:e]
        before = text[max(0, s - 700) : s]
        if not _FEE_WORD.search(sentence) or _OTHER_FEE.search(sentence):
            continue
        if _TERMINATION.search(sentence) and not _ENGAGEMENT_FEE.search(sentence):
            continue
        if not _ADVISORY.search(sentence + before[-300:]) or _PAST.search(sentence):
            continue
        if _FINANCING_ROLE.search(sentence) and not (
            _FOR_THIS_OPINION.search(sentence) or _MAIN_FEE_OF.search(sentence)
        ):
            continue
        this_deal = bool(
            _FOR_THIS_OPINION.search(sentence)
            or re.search(r"\btransaction\s+fee\b", sentence, re.I)
        )
        if _RECEIVED.search(sentence) and not this_deal:
            continue
        earlier = _PAST.search(before) or _RECEIVED.search(before)
        if earlier and not (this_deal or _AGREED.search(sentence)):
            continue
        mentions = index.between(s, e)
        previous = index.between(max(0, s - 250), s)
        fallback = advisor_at(s) if advisor_at else ""
        if not mentions and (blank_check or not (previous or fallback)):
            continue
        amounts = _sentence_amounts(text, s, e)
        passage = before[-450:] + " " + text[e : e + 450]
        fallback_house = previous[-1].house if previous else fallback
        houses = [_amount_houses(text, s, a.match, mentions, fallback_house) for a in amounts]
        kinds = _fee_kinds(amounts, houses, sentence, passage)
        payees = [
            p
            for p in _PAYEE.finditer(sentence)
            if not index.between(*(s + x for x in p.span("who")))
        ]
        for i, amount in enumerate(amounts):
            if any(0 <= amount.match.start() - s - p.end() <= 120 for p in payees):
                kinds[i] = []  # paid to a company that is not an advisor
        for amount, named, fields in zip(amounts, houses, kinds, strict=True):
            at = amount.match.start()
            raw_low = raw_high = text[at : amount.match.end()]
            second = "n2" if amount.match.group("n2") else "n3"
            if amount.match.group(second):
                raw_low, raw_high = amount.match.group("n"), amount.match.group(second)
            low, high = amount.values
            for house in named:
                for name in fields:
                    out.append(
                        Term(
                            name,
                            at,
                            amount.match.end(),
                            low,
                            high,
                            "usd_million",
                            raw_low,
                            raw_high,
                            house,
                        )
                    )
    out.sort(key=lambda t: (t.start, t.field, t.house))
    return out


# -- valuation date ----------------------------------------------------------------------


_DISCOUNTING = re.compile(
    r"\bpresent\s+values?\b|\bdiscount(?:ed|ing|s)?\b|\bback\b|\bvaluation\s+date\b|"
    r"\b(?:range|calculat\w+|deriv\w+)[^.;$]{0,60}\bvalues?\b",
    re.I,
)
_TO_DATE = re.compile(r",?\s+(?:back\s+)?to\s+[A-Z][a-z]+\s+\d{1,2},?\s+(?:19|20)\d\d")
_FROM_DATE = re.compile(r"[A-Z][a-z]+\s+\d{1,2},?\s+(?:19|20)\d\d,?\s+(?:back\s+)?to\s+$")
_DATE_LEAD = re.compile(r"(?P<gap>[^;$]{0,130}?)(?:as\s+of|\bto|\bat|\()\s*$", re.I)
# dates of a balance, a price or a parameter, not of the discounting
_OTHER_DATE = re.compile(
    r"book\s+value|net\s+debt|outstanding|clos(?:ing|ed)|\bprices?\b|\brates?\b|\bcash\s+(?:and|balance)|"
    r"premium|targets?\b|\bbeta\b|\bdated\b|\b20\d\d\b",
    re.I,
)


def find_valuation_date(sentence: str, anchor: int) -> str:
    """ISO date to which values are discounted, if ``sentence`` states it.

    The date must be tied to the discounting ("discounted to present value as of ...",
    "back to ..."); dates of balance sheets, share prices or market parameters do not count.
    If several qualify, the one closest to ``anchor`` is returned.
    """
    best, best_distance = "", 10**9
    for pattern in (_DATE_MDY, _DATE_DMY):
        for m in pattern.finditer(sentence):
            if _TO_DATE.match(sentence, m.end()):
                # "discounted the value as of December 31, 2021 to September 30, 2018"
                continue
            chained = _FROM_DATE.search(sentence[max(0, m.start() - 60) : m.start()])
            cues = list(_DISCOUNTING.finditer(sentence, max(0, m.start() - 220), m.start()))
            lead = _DATE_LEAD.fullmatch(sentence, cues[-1].end(), m.start()) if cues else None
            if not (chained and cues) and (lead is None or _OTHER_DATE.search(lead.group("gap"))):
                continue
            month = _MONTH_LIST.index(m.group("m").lower()) + 1
            try:
                iso = date(int(m.group("y")), month, int(m.group("d"))).isoformat()
            except ValueError:
                continue
            distance = abs(m.start() - anchor)
            if distance < best_distance:
                best, best_distance = iso, distance
    return best
