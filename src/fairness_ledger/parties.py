"""Who is who in a merger proxy: names of the filing company and its counterparty.

Proxies refer to a company by a short defined name ("Blue Hills Bancorp, Inc. ("BHB")").
:func:`find_parties` collects these names for the filing company and for the other side,
and infers from the wording of the merger whether the filing company is acquired or
acquires. :func:`classify_subject` uses the names to decide which company a value is about.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .advisors import canonical_house
from .deal_terms import sentence_bounds

_LEGAL = {
    "inc", "corp", "corporation", "company", "co", "ltd", "limited", "plc", "llc", "lp", "l.p",
    "nv", "n.v", "sa", "s.a", "ag", "se", "de", "the", "trust", "incorporated", "lllp", "holdings",
    "holding", "group",
}  # fmt: skip
_STRICT_LEGAL = _LEGAL - {"holdings", "holding", "group", "trust"}
_GENERIC = {
    "american", "first", "united", "national", "general", "global", "international", "new", "the",
    "bank", "financial", "bay", "blue", "steel", "media", "great", "capital", "community", "energy",
    "health", "southern", "northern", "western", "eastern", "central", "pacific", "atlantic",
    "standard", "premier", "advanced", "applied", "allied", "universal", "digital", "home", "life",
    "power", "water", "air", "state", "city", "american's", "independent", "level", "select",
}  # fmt: skip
_NOT_A_NAME = {
    "company", "parent", "merger", "sub", "the", "series", "surviving", "holders", "class", "each",
    "our", "such", "new", "no", "any", "of", "in", "for", "common", "preferred", "treasury",
    "acquiror", "acquirer", "buyer", "purchaser", "excluded", "dissenting", "restricted", "all",
    "public", "ordinary", "stock", "share", "shares", "combined", "if", "a", "b", "as", "per",
    "unvested", "vested", "outstanding", "issued", "eligible", "cancelled", "canceled", "rollover",
    "appraisal", "stockholders", "shareholders", "certain", "existing", "additional", "aggregate",
    "nasdaq", "nyse", "sec", "delaware", "llc", "inc", "corp", "and", "or", "holder", "record",
    "special", "meeting", "agreement", "plan", "transaction", "closing", "effective", "time",
    "annex", "board", "committee", "opinion", "analysis", "management", "adss", "ads", "depositary",
    "american", "selected", "upon", "under", "following", "when", "your", "these", "those", "this",
    "that", "proposal", "exchange", "act", "cash", "consideration", "option", "options", "award",
    "awards", "rsu", "rsus", "psu", "warrant", "warrants", "unit", "units", "note", "notes",
    "implied", "equity", "value", "source", "based", "both", "either", "its", "unaffiliated",
    "acquisition", "partnership", "founder", "sponsor", "trust", "business", "combination",
    "original", "initial", "redeemable", "domestication", "target", "seller", "holdco", "newco",
    "topco", "pubco", "voting", "non-voting", "institutional", "beneficial", "covered",
    "converted",
    "book-entry", "book", "entry", "uncertificated", "certificated", "requisite", "subject",
    "scheme",
    "cancellation", "base", "supporting", "party", "owned", "directors", "locked-up", "old",
    "rights",
    "people", "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december", "locked", "indemnified", "person", "predecessor",
    "successor",
    "minimum", "maximum", "total", "net", "other", "some", "many", "most", "fully", "diluted",
    "stockholder", "shareholder", "dissenter", "participating", "required", "principal", "senior",
    "significant", "specified", "performance", "registered", "non-registered", "convertible",
    "investment", "supervisory", "priority", "advisory", "asset", "forfeited", "post-scheme",
    "includes", "insider", "corporation", "deferred", "federal", "reserve", "non-rollover",
    "agreements", "involving", "equivalent", "average", "illustrative", "neither", "only", "what",
    "also", "former", "important", "adjusted", "unadjusted", "pre-merger", "authorized", "current",
    "company's", "parent's", "llp", "l.p", "u.s", "united", "states", "irs", "with", "to",
}  # fmt: skip

_LEGAL_TAIL = (
    r"(?:,?\s*(?:Inc|Corp|Corporation|Company|Co|Ltd|Limited|PLC|plc|LLC|L\.?P|N\.?V|S\.?A)\b\.?)*"
)
_DESCRIPTION = r"(?:,\s+(?:an?|the)\s+[^()\n;]{3,110}?)?"
_DEFINED = (
    r",?\s*(?:\(\s*(?:[^()\"\n]{0,70}?)\"(?P<d1>[^\"\n]{2,40}?),?\"(?:[^()\"\n]{0,25}\"(?P<d2>[^\"\n]{2,40}?),?\")?"
    r"|(?:which|who)\s+(?:we|is|are)\s+(?:hereinafter\s+)?(?:refer|referred)\s+to\s+(?:herein\s+|in\s+this\s+"
    r"(?:joint\s+)?proxy\s+statement(?:/prospectus)?\s+)?as\s+\"?"
    r"(?P<d3>[A-Z][\w&.'\- ]{1,30}?)\"?(?=,|\)|\s+(?:and|or|in|has|have|entered|will|with)\b))"
)
_NAME = r"[A-Z][\w&'\-]*(?:\s+[A-Z][\w&'\-]*){0,3}"
_OWNED = re.compile(
    rf"(?<![A-Za-z0-9])(?P<name>{_NAME})\s+(?:Class\s+[A-Z]\s+)?(?:common|ordinary|share(?:s|holders?)?\b|stockholders?|"
    r"management|board\b|Board\b|Common|Ordinary|Share(?:s|holders?)?\b|Stockholders?|Management)"
)
_GENERIC_ACQUIRER = r"\b(?:Parent|Buyer|Acquiror|Acquirer|Purchaser|Merger\s+Sub)\b"
_COMPANY_DEFINED = re.compile(r"\"(?:the\s+)?Company,?\"", re.I)
_SPAC = re.compile(r"\btrust\s+account\b", re.I)
_HEAD = 400_000


@dataclass(frozen=True)
class Parties:
    """Names of the two sides and their roles."""

    filer: tuple[str, ...] = ()
    counterparty: tuple[str, ...] = ()
    filer_role: str = "target"
    company_is_filer: bool = True
    pattern: re.Pattern[str] = field(default=re.compile(r"(?!x)x"), compare=False)

    def role_of(self, match: re.Match[str]) -> str:
        """``target`` or ``acquirer`` for a match of :attr:`pattern`."""
        other = "acquirer" if self.filer_role == "target" else "target"
        kind = match.lastgroup
        if kind == "filer":
            return self.filer_role
        if kind == "company":
            return self.filer_role if self.company_is_filer else other
        if kind == "counterparty":
            return other
        return "acquirer"


def _tokens(company: str) -> list[str]:
    raw = re.sub(r"\s*/[A-Z]{2,3}/?\s*$", "", company.strip())
    tokens = raw.replace(",", " ").split()
    if len(tokens) == 1:
        m = re.match(r"(?i)^(.{3,}?)(ltd|inc|corp|plc|llc)$", tokens[0])
        if m:
            return [m.group(1)]
    while len(tokens) > 1 and tokens[-1].lower().strip(".") in _STRICT_LEGAL:
        tokens.pop()
    if len(tokens) > 1 and tokens[0].lower() == "the":
        tokens.pop(0)
    return tokens


def _loose(name: str) -> str:
    """Pattern for a name that tolerates missing spaces, hyphens and punctuation."""
    words = re.findall(r"[A-Za-z0-9]+", name)
    parts = [r"\.?".join(w) if len(w) == 2 and w.isupper() else re.escape(w) for w in words]
    return r"[\s.,'&/\-]{0,3}".join(parts)


def _resembles(term: str, tokens: list[str]) -> bool:
    """Is a defined term a short form of the name: an acronym or one of its words?"""
    letters = re.sub(r"[^A-Za-z0-9]", "", term)
    joined = re.sub(r"[^a-z0-9]", "", " ".join(tokens).lower())
    if len(letters) < 2 or not joined:
        return False
    if letters.isupper() and len(letters) <= 6:
        initials = iter(letters.lower())
        in_order = all(t[0].lower() in initials for t in tokens[:2]) and len(tokens) >= 2
        return letters[0].lower() == joined[0] or in_order
    return joined.startswith(letters.lower()[: max(3, min(6, len(letters)))])


def _is_name(term: str) -> bool:
    words = [w.lower().strip(".") for w in term.split()]
    if (
        not words
        or not (term[0].isupper() or term[0].isdigit())
        or canonical_house(term) is not None
    ):
        return False
    return not all(w in _NOT_A_NAME for w in words)


def _owns_shares(term: str, head: str) -> bool:
    """Is the term used like a company ("AB common stock", "21CF stockholders")?"""
    use = rf"(?<![\w-]){re.escape(term)}(?:'s)?\s+(?:common|stock|share|board|management)"
    return len(re.findall(use, head)) >= 10


def _after_legal(definition: str, name: str) -> str:
    """What stands between a company's full legal name and the bracket that defines it."""
    m = re.match(rf"(?i:{name}){_LEGAL_TAIL}", definition)
    rest = definition[m.end() :] if m else ","
    return rest.split("(")[0]


def _filer_names(head: str, company: str) -> list[str]:
    """Prefixes of the registered name that the proxy uses, plus its defined short names."""
    tokens = _tokens(company)
    if not tokens:
        return []
    names: list[str] = []
    for n in range(len(tokens), 0, -1):
        name = " ".join(tokens[:n])
        words = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in _LEGAL]
        generic = not words or all(w in _GENERIC for w in words) or len("".join(words)) < 3
        if generic and (n < len(tokens) or n == 1):
            continue
        names.append(name)
    full = _loose(" ".join(tokens[: max(1, min(3, len(tokens)))]))
    defined: Counter[str] = Counter()
    rest = r"(?:\s+[A-Z][\w&.]*){0,4}"
    pattern = re.compile(rf"(?<!\w)(?i:{full}){rest}{_LEGAL_TAIL}{_DESCRIPTION}{_DEFINED}")
    for m in pattern.finditer(head):
        for key in ("d1", "d2", "d3"):
            term = (m.group(key) or "").strip(" ,.")
            term = re.sub(r"^(?:the|our|we|us)\s+", "", term, flags=re.I)
            if not term or not _is_name(term) or "." in term[:-1]:
                continue
            # "Altabancorp ("AB")": a definition right after the name needs no resemblance
            direct = key != "d3" and '"' not in m.group()[: m.start(key) - m.start() - 1]
            direct = direct and len(tokens[0]) > 3 and "," not in _after_legal(m.group(), full)
            if _resembles(term, tokens) or (direct and len(term) <= 6 and _owns_shares(term, head)):
                defined[term] += 1
    for n in range(3, len(tokens) + 1):
        initials = "".join(t[0] for t in tokens[:n] if t[0].isalnum()).upper()
        if len(initials) >= 3 and len(re.findall(rf"\b{initials}\b", head)) >= 20:
            defined[initials] += 1
    names += [t for t, _ in defined.most_common(3) if t.lower() not in {n.lower() for n in names}]
    return names


def _name_regex(names: list[str]) -> str:
    """Alternation of names, longest first; capitals required at the start of single words."""
    parts = []
    for name in sorted(set(names), key=len, reverse=True):
        words = re.findall(r"[A-Za-z0-9]+", name)
        if len(words) == 1 and name.isupper() and len(name) <= 6:
            parts.append(
                re.escape(name) + (rf"|(?=[a-z]{{0,2}}[A-Z])(?i:{name})" if len(name) >= 3 else "")
            )
        else:
            # a capital among the first letters: "Yadkin", "eBay", "sTec"
            parts.append(rf"(?=[a-z]{{0,2}}[A-Z0-9])(?i:{_loose(name)})")
    return "|".join(parts)


# "our wholly-owned subsidiary ModusLink Corporation ("ModusLink")" is no counterparty
_SUBSIDIARY = re.compile(
    r"\b(?:our|the\s+Company's|its)\s+(?:(?:direct|indirect|wholly[\s-]owned|principal|operating|and|,)\s*)*"
    r"subsidiar(?:y|ies),?\s+[^()\n;]{0,60}\(\s*(?:the\s+)?[\"“](?P<name>[A-Z][\w&' -]{1,30})[\"”]"
)


def _abbreviates(name: str, company: str) -> bool:
    """Is a capital word a loose abbreviation of the name: "HEOP" for Heritage Oaks Bancorp?

    Its letters occur in the name in that order, among them the initials of the first two words.
    """
    words = re.findall(r"[a-z0-9]+", company.lower())
    letters = name.lower()
    if not (name.isupper() and name.isalpha() and 3 <= len(name) <= 6) or len(words) < 2:
        return False
    rest = iter("".join(words))
    follow = iter(letters)
    return (
        letters[0] == words[0][0]
        and all(c in rest for c in letters)
        and all(w[0] in follow for w in words[:2])
    )


def _alias_of(name: str, tokens: list[str], company: str = "") -> bool:
    """Is a name from the running text another short form of the filing company's name?

    "Sotheby" for SOTHEBYS, "RRD" for RR Donnelley, "RAI" for Reynolds American Inc.
    """
    letters = re.sub(r"[^a-z0-9]", "", name.lower())
    parts = [re.sub(r"[^a-z0-9]", "", t.lower()) for t in tokens]
    if len(letters) < 3 or letters in _GENERIC or not parts or not parts[0]:
        return False
    if "".join(parts).startswith(letters):
        return True
    if name.isupper() and " " not in name:
        legal = re.findall(r"[a-z0-9]+", company.lower())[len(parts) :]
        words = [p for p in parts if p and p not in ("of", "the", "and", "for")]
        initials = "".join(p[0] for p in [*words, *legal])
        return initials.startswith(letters) or (len(parts[0]) >= 3 and letters.startswith(parts[0]))
    # "Carey" for W. P. Carey
    led_by_initials = [p for i, p in enumerate(parts) if i and all(len(q) == 1 for q in parts[:i])]
    return letters in led_by_initials


def _is_common_word(word: str, text: str) -> bool:
    """Does a capitalised word also occur in lower case nearly as often ("Price", "Sale")?"""
    plain = word.strip("'&-")
    if not plain.isalpha() or plain.isupper():
        return False
    capital = len(re.findall(rf"\b{plain}\b", text))
    lower = len(re.findall(rf"\b{plain.lower()}\b", text))
    return lower >= max(5, 0.4 * capital)


def _counterparty_names(
    text: str, filer: re.Pattern[str] | None, company: str
) -> tuple[list[str], list[str]]:
    """Names of the other side and further short names of the filing company."""
    tokens = _tokens(company)
    counts: Counter[str] = Counter()
    aliases: Counter[str] = Counter()
    common: dict[str, bool] = {}

    def is_common(word: str) -> bool:
        if word not in common:
            common[word] = _is_common_word(word, text[:_HEAD])
        return common[word]

    own = {m.group("name") for m in _SUBSIDIARY.finditer(text, 0, min(len(text), 900_000))}
    for m in _OWNED.finditer(text, 0, min(len(text), 900_000)):
        words = [re.sub(r"'s?$", "", w) for w in m.group("name").split()]
        while words and words[0].lower() in _NOT_A_NAME:
            words.pop(0)
        while words and words[-1].lower() in _NOT_A_NAME:
            words.pop()
        name = " ".join(words)
        if len(name) < 2 or not _is_name(name) or (len(name) == 2 and not name.isupper()):
            continue
        if name in own or (filer is not None and filer.search(name)):
            continue
        if _alias_of(name, tokens, company):
            aliases[name] += 1
            continue
        if {w.lower() for w in words} <= {t.lower() for t in tokens}:
            continue
        counts[name] += 1
    also = [name for name, count in aliases.most_common(3) if count >= 8]
    ranked = []
    for raw, count in counts.most_common(40):
        words = raw.split()
        while len(words) > 1 and is_common(words[0]):
            words.pop(0)
        if all(is_common(w) for w in words) or not _is_name(" ".join(words)):
            continue
        ranked.append((" ".join(words), count))
        if len(ranked) == 6:
            break
    loose = [(name, count) for name, count in ranked if _abbreviates(name, company)]
    if any(count >= 8 for name, count in ranked if (name, count) not in loose):
        ranked = [entry for entry in ranked if entry not in loose]
        # "GBCI" next to Guaranty and Glacier could be either
        also += [n for n, count in loose if count >= 8 and n[0] != ranked[0][0][0].upper()]
    if not ranked or ranked[0][1] < 8:
        return [], also
    top = ranked[0][1]
    names = [ranked[0][0]]
    for name, count in ranked[1:]:
        related = name in names[0] or names[0] in name
        if (related and count >= 3) or count >= max(15, 0.5 * top):
            names.append(name)
    return list(dict.fromkeys(names))[:3], also


def _role_votes(head: str, entity: str) -> tuple[int, int]:
    """Statements that an entity is acquired / that it acquires or issues its own shares."""
    e = rf"(?:the\s+)?(?:{entity})"
    acquired = re.compile(
        rf"shares?\s+of\s+(?:common\s+stock[^.;]{{0,60}}?\s+of\s+)?{e}(?:'s)?\b[^.;]{{0,320}}?(?:converted\s+into|right\s+to\s+receive|"
        rf"entitled\s+to\s+receive|exchanged\s+for)"
        rf"|(?:merge[ds]?|merger\s+of\s+[^.;]{{3,80}}?)\s+with\s+and\s+into\s+{e}\b(?=[^.;]{{0,80}}?\b(?:surviv|continu)[^.;]{{0,80}}?subsidiary)"
        rf"|{e}\s+(?:will|would|shall)\s+(?:be\s+)?(?:merged?|become)\s+(?:with\s+and\s+into|an?\s+(?:\w+[\s-]+){{0,3}}subsidiary)"
        rf"|acquisition\s+of\s+{e}\s+by\b|(?:acquire|purchase)\s+(?:all\s+of\s+)?{e}\b"
        rf"|{e}\s+(?:share|stock|unit)holders\s+will\s+(?:be\s+entitled\s+to\s+)?receive"
    )
    acquires = re.compile(
        rf"issuance\s+(?:by\s+{e}\s+)?of\s+(?:up\s+to\s+)?(?:[\d,.]+\s+)?(?:million\s+)?(?:the\s+|new\s+|additional\s+)*(?:shares\s+of\s+)?{e}(?:'s)?\s+"
        rf"(?:Class\s+A\s+)?(?:common|ordinary|shares|stock)"
        rf"|{e}\s+(?:will|would|agreed\s+to|has\s+agreed\s+to)\s+(?:\w+,\s+)?acquire\b"
        rf"|subsidiary\s+of\s+{e}\b"
    )
    # "the Lorillard share issuance" can also name the shares issued to Lorillard's holders
    issuance = re.compile(rf"{e}\s+(?:[Ss]tock|[Ss]hare|[Cc]ommon\s+[Ss]tock)\s+[Ii]ssuance")
    issues = min(10, len(issuance.findall(head)))
    return len(acquired.findall(head)), len(acquires.findall(head)) + issues


def find_parties(text: str, company: str) -> Parties:
    """Names and roles of the filing company and its counterparty in one proxy."""
    head = text[:_HEAD]
    filer = _filer_names(head, company)
    distinct = [n for n in filer if " " in n or not _is_common_word(n.title(), head)]
    filer = distinct or filer
    filer_rx = _name_regex(filer) if filer else ""
    others, also = _counterparty_names(
        text, re.compile(rf"(?<![\w-])(?:{filer_rx})(?!\w)") if filer_rx else None, company
    )
    if also:
        filer += [name for name in also if name not in filer]
        filer_rx = _name_regex(filer)
    other_rx = _name_regex(others) if others else ""
    votes = Counter[bool]()
    if filer_rx:
        for m in _COMPANY_DEFINED.finditer(head):
            opened = head.rfind("(", max(0, m.start() - 70), m.start())
            if opened < 0:
                continue
            before = head[max(0, opened - 160) : opened]
            is_filer = bool(re.search(filer_rx, before))
            is_other = bool(other_rx and re.search(other_rx, before))
            if is_filer != is_other:
                votes[is_filer] += 1
    company_is_filer = votes[True] > 0 or votes[False] < 2
    f_entity = "|".join(x for x in (filer_rx, "Company" if company_is_filer else "") if x)
    o_entity = "|".join(x for x in (other_rx, "" if company_is_filer else "Company") if x)
    f_acquired, f_acquires = _role_votes(head, f_entity) if f_entity else (0, 0)
    o_acquired, o_acquires = _role_votes(head, o_entity) if o_entity else (0, 0)
    if len(_SPAC.findall(head)) >= 20:
        role = "acquirer"
    elif o_acquired == 0:
        role = "acquirer" if f_acquires >= 5 * max(1, f_acquired) else "target"
    else:
        role = "acquirer" if f_acquires + o_acquired > f_acquired + o_acquires else "target"
    groups = [
        (key, rx)
        for key, rx in (
            ("filer", filer_rx),
            ("counterparty", other_rx),
            ("company", "Company"),
            ("generic", _GENERIC_ACQUIRER),
        )
        if rx
    ]
    pattern = re.compile("|".join(rf"(?P<{k}>(?<![\w-])(?:{rx})(?!\w))" for k, rx in groups))
    return Parties(tuple(filer), tuple(others), role, company_is_filer, pattern)


# -- subject of a value ---------------------------------------------------------------------

_PRO_FORMA = re.compile(
    r"\bpro[\s-]+forma\b(?!\s+(?:impact|effects?|revenues?|(?:adjusted\s+)?EBITDAX?|tax|net\s+debt|share\s+count|balance|financial\s+statements))|"
    r"\bcombined\s+(?:company|entity|business|basis)\b|\bnewco\b",
    re.I,
)
_PRO_FORMA_VALUE = re.compile(
    r"\bappl\w+\s+(?:to\s+)?(?:\w+\s+){0,4}exchange\s+ratio|\bvalues?\s+(?:to\s+be\s+)?received\s+(?:per|by|for)|"
    r"(?:values?|worth)\s+of\s+(?:the\s+)?(?:\w+\s+){0,4}consideration|to\s+be\s+received\s+by|"
    r"to\s+be\s+received\s+in\s+the\s+(?:proposed\s+)?(?:merger|transaction)|consideration\s+(?:to\s+be\s+received|per\s+share)[^.;]{0,60}(?:of|rang\w+|from)\s*(?:approximately\s*)?$|"
    r"giving\s+effect\s+to\s+the\s+(?:proposed\s+)?(?:merger|transaction|combination)",
    re.I,
)
_SYNERGIES = re.compile(r"\bsynerg(?:y|ies)\b|\bcost\s+savings\b", re.I)
_STANDALONE = re.compile(r"\bstand[\s-]?alone\b", re.I)
_CLAUSE_END = re.compile(
    r"[$;]|\d+(?:\.\d+)?\s*(?:%|x\b)|\bas\s+compared\b|\bcompared\s+(?:to|with)\b"
)


# "Guideline Company", "Capital IQ Company database": not the defined "Company"
_OTHER_COMPANY = re.compile(
    r"\b(?:Guideline|IQ|Selected|Comparable|Combined|Surviving|Holding|Public|Peer|Operating|"
    r"Portfolio|Insurance|Trust|Acquired|Resulting)\s+$"
)


_CELL_RANGE = re.compile(
    r"\$[\s|]*\d[\d,]*(?:\.\d+)?\s*(?:[-\u2013\u2014]|to)\s*\$?[\s|]*\d[\d,]*(?:\.\d+)?", re.I
)
_SEPARATOR = re.compile(r"[ \t|]*\|[ \t|]*")
_PRICE_CELL = re.compile(
    r"closing|trading\s+price|(?<!mplied\s)(?:stock|share)\s+price\b|merger\s+consideration|\bas\s+of\b",
    re.I,
)


def _row_bounds(text: str, position: int) -> tuple[int, int]:
    """Start and end of the table row at ``position``; cells may stand on lines of their own."""

    def line(at: int) -> tuple[int, int]:
        begin = text.rfind("\n", 0, at) + 1
        end = text.find("\n", at)
        return begin, len(text) if end < 0 else end

    begin, end = line(max(0, position))
    for _ in range(40):
        if begin < 2:
            break
        b, e = line(begin - 1)
        if not _SEPARATOR.fullmatch(text, b, e) or b < 2:
            break
        previous = line(b - 1)
        if previous[1] - previous[0] > 170:
            break
        begin = previous[0]
    for _ in range(40):
        if end >= len(text) - 1:
            break
        b, e = line(end + 1)
        following = line(min(len(text) - 1, e + 1))
        if not _SEPARATOR.fullmatch(text, b, e) or following[1] - following[0] > 170:
            break
        end = max(end, following[1])
    return begin, end


class SubjectFinder:
    """Decides which company a value is about, for one document."""

    def __init__(self, text: str, parties: Parties) -> None:
        self.text = text
        self.parties = parties
        entity = parties.pattern.pattern
        plain = "(?:" + re.sub(r"\(\?P<\w+>", "(?:", entity) + ")"
        provider = (
            rf"(?:provided|prepared|approved|furnished|reviewed|supplied|directed|instructed|discussed)"
            rf"[^.;,]{{0,40}}?\bby\s+(?:the\s+)?(?:(?:senior\s+)?managements?\s+(?:teams?\s+)?of\s+)?{plain}"
            rf"(?:'s)?(?:\s+and\s+{plain}(?:'s)?)?(?:\s+(?:senior\s+)?managements?)?"
            rf"|(?:managements?|boards?\s+of\s+directors|board|directors|use|direction|advisor)\s+(?:teams?\s+)?(?:of|by|to)\s+(?:the\s+)?{plain}"
            rf"|{plain}(?:'s)?\s+(?:(?:senior|executive)\s+)?(?:[Mm]anagements?|[Bb]oard|directors|[Ss]pecial\s+[Cc]ommittee)\b"
            rf"|{plain}[\s-]+[Pp]rovided\b"
            # whose shares a price refers to, and what a value includes, is not whose value it is
            rf"|(?:[Cc]losing|[Tt]rading|[Mm]arket)\s+(?:[\w-]+\s+){{0,2}}?prices?\s+(?:of|for|per\s+share\s+of)\s+"
            rf"(?:(?:the|a|shares?\s+of)\s+)*{plain}"
            r"|\((?:[Ii]ncluding|[Ee]xcluding)\b[^)\n]{0,160}\)?"
        )
        self._provider = re.compile(provider)
        self._joint = re.compile(
            rf"(?:{entity.replace('?P<', '?P<a_')})(?:'s)?(?:\s+[\w-]+){{0,4}}?\s*,?\s+"
            r"(?:and|or)\s+(?:of\s+|for\s+)?(?:the\s+)?"
            rf"(?:{entity.replace('?P<', '?P<b_')})"
        )
        self._explicit_tail = re.compile(
            rf"^[^.;$%\n]{{0,90}}?\b(?:for|of|per|to|evaluating|by)\s+(?:the\s+|each\s+|a\s+|fully\s+|diluted\s+|shares?\s+|of\s+)*{plain}"
        )

        self._directly_for = re.compile(
            r"^\s*(?:(?:terminal|perpetuity|perpetual|discount|long[\s-]term|growth|rates?)\s+){0,4}"
            r"(?:and\s+an?\s+\d+(?:\.\d+)?%\s+(?:(?:terminal|perpetuity|growth|rate)\s+){0,4})?"
            rf",?\s*(?:in\s+the\s+case\s+of|with\s+respect\s+to|for)\s+(?:the\s+)?{plain}"
        )

    # -- helpers

    def _mask(self, start: int, end: int) -> str:
        """Text with mentions of who supplied a forecast blanked out, same length."""
        chunk = self.text[start:end]
        return self._provider.sub(lambda m: " " * len(m.group()), chunk)

    def _hits(self, chunk: str, generic: bool = True) -> list[tuple[int, str]]:
        out = []
        for m in self.parties.pattern.finditer(chunk):
            if m.lastgroup == "generic":
                possessive = chunk[m.end() : m.end() + 2] == "'s"
                led = re.search(r"\b(?:for|of|per)\s+(?:the\s+)?$", chunk[: m.start()])
                if not generic or not (possessive or led):
                    continue
            if m.lastgroup == "company" and _OTHER_COMPANY.search(chunk[: m.start()]):
                continue
            out.append((m.start(), self.parties.role_of(m)))
        return out

    def _joint_roles(self, chunk: str) -> tuple[int, str, str] | None:
        last = None
        for m in self._joint.finditer(chunk):
            roles = []
            for prefix in ("a_", "b_"):
                kind = next(k for k, v in m.groupdict().items() if k.startswith(prefix) and v)
                roles.append(self._role_of_kind(kind[2:]))
            if roles[0] != roles[1]:
                last = (m.end(), roles[0], roles[1])
        return last

    def _role_of_kind(self, kind: str) -> str:
        other = "acquirer" if self.parties.filer_role == "target" else "target"
        if kind == "filer":
            return self.parties.filer_role
        if kind == "company":
            return self.parties.filer_role if self.parties.company_is_filer else other
        return other if kind == "counterparty" else "acquirer"

    # -- decision

    def classify(self, start: int, end: int, floor: int = 0, per_share: bool = False) -> str:
        """``target``, ``acquirer``, ``pro_forma`` or ``unspecified`` for a value span."""
        text = self.text
        s, e = sentence_bounds(text, start, 900)
        s = max(s, floor)
        head = self._mask(s, start)
        tail = self._mask(end, max(end, e))
        if head.rfind("(") > head.rfind(")") and ")" in tail:
            # a value inside parentheses belongs to what stands before them
            tail = tail[: tail.index(")")]
        clause = _CLAUSE_END.search(tail)
        near_tail = tail[: clause.start()] if clause else tail
        line_start = max(floor, text.rfind("\n", 0, start) + 1)
        opening = self._mask(line_start, min(start, line_start + 80))
        if _PRO_FORMA.search(opening) and not _STANDALONE.search(head + near_tail):
            return "pro_forma"
        directly = self._directly_for.match(tail)
        if directly and not self._joint_roles(tail[: directly.end() + 60]):
            named = self._hits(tail[: directly.end() + 1])
            if named:
                return named[-1][1]
        columns = self._from_columns(start, floor) if per_share else ""
        role = columns or self._from_sentence(head, near_tail, tail, per_share)
        if role:
            return role
        return self._from_context(s, floor)

    def _cell_role(self, cell: str) -> str:
        """Role that one header cell names: a company, a stand-alone or a pro forma basis."""
        if _PRO_FORMA.search(cell) or re.search(r"[\"“]Gets[\"”]|\bGets\s*\(", cell):
            return "pro_forma"
        roles = {role for _, role in self._hits(cell, generic=False)}
        if len(roles) == 1:
            return roles.pop()
        alone = _STANDALONE.search(cell) or re.search(r"[\"“]Has[\"”]|\bHas\s*\(", cell)
        return "alone" if alone else ""

    def _from_columns(self, start: int, floor: int) -> str:
        """Role of a value in a table whose columns stand for different companies.

        Applies to rows with several ranges below a header that names both sides, or a
        stand-alone and a pro forma column. If header cells and ranges do not pair up, the
        column cannot be told and the value is "unspecified". Empty if no such table.
        """
        text = self.text
        line_start, line_end = _row_bounds(text, start)
        row = text[line_start:line_end]
        ranges = [m.start() for m in _CELL_RANGE.finditer(row)]
        if len(ranges) < 2 or len(re.findall(r"[A-Za-z]{2,}", row)) > 14:
            return ""
        cells: list[str] = []
        end = line_start
        for _ in range(60):
            if end <= floor + 1 or line_start - end > 2500:
                break
            begin, _unused = _row_bounds(text, end - 2)
            line = text[begin:end]
            if len(line) > 260 or (len(line) > 170 and "|" not in line):
                break
            if not re.search(r"\$[\s|]*\d", line) and not _PRICE_CELL.search(line):
                roles = [self._cell_role(cell) for cell in self._mask(begin, end).split("|")]
                named = [role for role in roles if role]
                if len(set(named)) >= 2:
                    cells = named
                    break
            end = begin
        if not cells:
            return ""
        if len(cells) != len(ranges):
            return "" if "alone" in cells else "unspecified"
        role = cells[max(0, sum(line_start + r <= start for r in ranges) - 1)]
        if role == "alone":
            return "target" if self.parties.filer_role == "target" else ""
        return role

    def _from_sentence(self, head: str, near_tail: str, tail: str, per_share: bool) -> str:
        nearby = head[-220:] + " " + near_tail[:90]
        standalone = bool(_STANDALONE.search(nearby))
        if not standalone and _PRO_FORMA.search(nearby):
            return "pro_forma"
        clause = re.split(r"\$\s?\d[\d,.]*|\bcompared\s+(?:to|with)\b", head[-260:])[-1]
        if per_share and _PRO_FORMA_VALUE.search(clause):
            return "pro_forma"
        if not per_share and _SYNERGIES.search(head[-200:] + near_tail[:60]):
            including = re.search(
                r"(?:includ|exclud|without|with)\w*[^.;]{0,60}synerg", nearby, re.I
            )
            if not including:
                return "pro_forma"
        hits = self._hits(head)
        close = bool(hits) and per_share and len(head) - hits[-1][0] <= 110
        explicit = self._explicit_tail.match(near_tail)
        if (
            explicit
            and close
            and not re.fullmatch(r"\s*(?:per|for)\b[^,;()]*", near_tail[: explicit.end()])
        ):
            explicit = None
        if explicit:
            if self._joint_roles(near_tail):
                return "unspecified"
            found = self._hits(near_tail[: explicit.end() + 1])
            if found:
                return found[-1][1]
        joint = self._joint_roles(head)
        if joint and not any(pos > joint[0] for pos, _ in hits):
            between = head[joint[0] :]
            if re.search(r"\brespectively\b", tail) and len(between) < 260:
                earlier = len(
                    re.findall(r"(?:to|and|through|[\u2013\u2014-])\s*\$?\d[\d,.]*", between)
                )
                return joint[1] if earlier == 0 else joint[2]
            return "unspecified"
        if hits:
            return hits[-1][1]
        found = self._hits(near_tail)
        return found[0][1] if found else ""

    def _from_context(self, position: int, floor: int) -> str:
        """Closest earlier evidence: sub-heading or table header, then running text."""
        text = self.text
        line_end = position
        used = 0
        standalone = False
        for _ in range(60):
            line_start = text.rfind("\n", 0, max(0, line_end - 1)) + 1
            if line_end <= floor or used > 3500:
                break
            chunk = self._mask(max(line_start, floor), line_end)
            used += len(chunk)
            short = len(chunk) <= 170
            # header cells break lines anywhere: "per share of pro / forma Surviving Corporation"
            joined = self._mask(max(line_start, floor), min(line_end + 40, position))
            if short and _STANDALONE.search(chunk) and not _PRO_FORMA.search(chunk):
                standalone = True
            pro_forma = short and _PRO_FORMA.search(joined) and not _STANDALONE.search(joined)
            if pro_forma and not standalone:
                return "pro_forma"
            if short:
                chunk = re.sub(
                    r"(?:closing|trading|VWAP)[^|\n]*?(?:price|VWAP)?[^|\n]*?\b(?:of|for)\b[^|\n]*",
                    " ",
                    chunk,
                    flags=re.I,
                )
            hits = self._hits(chunk, generic=False)
            if short and not hits:
                # a name broken over two header cells: "Media / General"
                hits = [h for h in self._hits(joined, generic=False) if h[0] < len(chunk)]
            joint = self._joint_roles(chunk) if hits else None
            if joint and not any(pos > joint[0] for pos, _ in hits):
                return "unspecified"
            if hits:
                return hits[-1][1]
            line_end = line_start
        if self.parties.filer_role == "target" and not self.parties.counterparty:
            return "target"
        return "unspecified"
