"""Lexicon of financial-advisor house names and a mention finder.

Attribution is deliberately lexicon-based and conservative: a house that is not in the
lexicon is never guessed, the value goes to the explicit ``UNATTRIBUTED`` bucket.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass

UNATTRIBUTED = "unattributed"

# canonical name -> surface forms (matched case-sensitively with word boundaries)
_HOUSES: dict[str, tuple[str, ...]] = {
    "Goldman Sachs": ("Goldman Sachs", "Goldman, Sachs", "Goldman Sach", "GS&Co"),
    "J.P. Morgan": ("J.P. Morgan", "J.P.Morgan", "JPMorgan", "JP Morgan", "J. P. Morgan", "JPM"),
    "Morgan Stanley": ("Morgan Stanley",),
    "BofA Securities": (
        "BofA Securities",
        "BofA Merrill Lynch",
        "BofA",
        "Merrill Lynch",
        "Bank of America Merrill Lynch",
        "Bank of America Securities",
        "Bank of America",
        "BAML",
    ),
    "Citi": ("Citigroup", "Citi", "Citibank"),
    "Credit Suisse": ("Credit Suisse",),
    "Barclays": ("Barclays",),
    "UBS": ("UBS",),
    "Deutsche Bank": ("Deutsche Bank",),
    "Lazard": ("Lazard",),
    "Evercore": ("Evercore",),
    "Centerview": ("Centerview",),
    "Moelis": ("Moelis",),
    "PJT Partners": ("PJT Partners", "PJT"),
    "Perella Weinberg": ("Perella Weinberg", "PWP"),
    "Guggenheim": ("Guggenheim",),
    "Jefferies": ("Jefferies",),
    "Houlihan Lokey": ("Houlihan Lokey", "Houlihan"),
    "RBC Capital Markets": ("RBC Capital Markets", "RBCCM", "RBC"),
    "Wells Fargo": ("Wells Fargo Securities", "Wells Fargo"),
    "Piper Sandler": ("Piper Sandler", "Piper Jaffray"),
    "Sandler O'Neill": ("Sandler O'Neill", "Sandler O’Neill"),
    "Raymond James": ("Raymond James",),
    "KBW": ("Keefe, Bruyette & Woods", "Keefe, Bruyette and Woods", "KBW"),
    "Stifel": ("Stifel",),
    "Cowen": ("Cowen",),
    "Leerink": ("Leerink", "SVB Securities"),
    "Qatalyst": ("Qatalyst",),
    "Allen & Company": ("Allen & Company", "Allen & Co."),
    "Duff & Phelps": ("Duff & Phelps",),
    "Kroll": ("Kroll",),
    "Greenhill": ("Greenhill",),
    "William Blair": ("William Blair",),
    "KeyBanc": ("KeyBanc", "KBCM"),
    "Truist": ("Truist",),
    "SunTrust Robinson Humphrey": ("SunTrust Robinson Humphrey", "SunTrust"),
    "Janney": ("Janney",),
    "Baird": ("Robert W. Baird", "Baird"),
    "Needham": ("Needham",),
    "Lincoln International": ("Lincoln International",),
    "Macquarie": ("Macquarie",),
    "BMO": ("BMO Capital Markets", "BMO"),
    "TD Securities": ("TD Securities",),
    "Mizuho": ("Mizuho",),
    "MUFG": ("MUFG",),
    "Nomura": ("Nomura",),
    "B. Riley": ("B. Riley",),
    "Oppenheimer": ("Oppenheimer",),
    "Canaccord": ("Canaccord",),
    "Craig-Hallum": ("Craig-Hallum",),
    "Roth": ("Roth Capital", "ROTH"),
    "Ladenburg Thalmann": ("Ladenburg",),
    "Stephens": ("Stephens Inc", "Stephens"),
    "LionTree": ("LionTree",),
    "Ducera": ("Ducera",),
    "FT Partners": ("Financial Technology Partners", "FT Partners"),
    "Hovde": ("Hovde",),
    "Boenning & Scattergood": ("Boenning",),
    "Wedbush": ("Wedbush",),
    "Northland": ("Northland",),
    "Imperial Capital": ("Imperial Capital",),
    "Cantor Fitzgerald": ("Cantor Fitzgerald",),
    "Tudor Pickering Holt": ("Tudor, Pickering, Holt", "Tudor Pickering Holt", "TPH"),
    "Petrie Partners": ("Petrie Partners",),
    "Peter J. Solomon": ("Peter J. Solomon", "PJ Solomon", "Solomon Partners", "PJSC"),
    "Rothschild": ("Rothschild",),
    "Santander": ("Santander",),
    "HSBC": ("HSBC",),
    "BNP Paribas": ("BNP Paribas",),
    "Societe Generale": ("Société Générale", "Societe Generale"),
    "Marathon Capital": ("Marathon Capital",),
    "Gordon Dyal": ("Gordon Dyal",),
    "Mooreland Partners": ("Mooreland",),
    "JMP Securities": ("JMP Securities",),
    "D.A. Davidson": ("D.A. Davidson",),
    "Dougherty": ("Dougherty",),
    "Chardan": ("Chardan",),
    "H.C. Wainwright": ("H.C. Wainwright",),
    "Maxim Group": ("Maxim Group",),
    "Alantra": ("Alantra",),
    "Blackstone": ("Blackstone Advisory",),
    "Union Square Advisors": ("Union Square",),
    "Gleacher": ("Gleacher",),
    "Simmons": ("Simmons & Company", "Simmons"),
    "Brean Capital": ("Brean",),
    "Seaport": ("Seaport",),
    "Berkshire Capital": ("Berkshire Capital",),
    "Capital One Securities": ("Capital One Securities",),
    "Fifth Third": ("Fifth Third Securities",),
    "Huntington": ("Huntington Capital Markets",),
    "ING": ("ING Bank",),
    "Natixis": ("Natixis",),
    "Scotiabank": ("Scotia Capital", "Scotiabank"),
    "CIBC": ("CIBC",),
    "National Bank": ("National Bank Financial",),
    "Ankura": ("Ankura Capital",),
    "Ardea Partners": ("Ardea Partners",),
    "Austin Associates": ("Austin Associates", "ProBank Austin"),
    "BB&T Capital Markets": ("BB&T Capital Markets", "Scott & Stringfellow"),
    "Benchmark Company": ("Benchmark Company",),
    "BSP Securities": ("BSP Securities", "Banks Street Partners"),
    "Cain Brothers": ("Cain Brothers",),
    "Cassel Salpeter": ("Cassel Salpeter",),
    "CSCA": ("CSCA",),
    "Dean Bradley Osborne": ("Dean Bradley Osborne",),
    "EarlyBirdCapital": ("EarlyBirdCapital", "EarlyBird"),
    "Energy Capital Solutions": ("Energy Capital Solutions",),
    "FIG Partners": ("FIG Partners",),
    "FinPro": ("FinPro",),
    "Foros": ("Foros",),
    "GCA": ("GCA Savvian", "GCA Advisors"),
    "Greentech Capital": ("Greentech Capital",),
    "Griffin Financial": ("Griffin Financial",),
    "Harris Williams": ("Harris Williams",),
    "Houlihan Capital": ("Houlihan Capital",),
    "Intrepid Partners": ("Intrepid Partners",),
    "Intrinsic": ("Intrinsic, LLC",),
    "Johnson Rice": ("Johnson Rice",),
    "Lake Street": ("Lake Street Capital",),
    "Marshall & Stevens": ("Marshall & Stevens",),
    "Mercer Capital": ("Mercer Capital",),
    "Mesirow": ("Mesirow",),
    "Morpheus Securities": ("Morpheus Securities",),
    "Donnelly Penman": ("Donnelly Penman", "Donnelly, Penman"),
    "Financo": ("Financo",),
    "MTS": ("MTS Health Partners", "MTS Securities"),
    "Newbridge Securities": ("Newbridge Securities",),
    "Performance Trust": ("Performance Trust",),
    "Feldman Financial": ("Feldman Financial",),
    "RP Financial": ("RP Financial",),
    "Robert A. Stanger": ("Robert A. Stanger",),
    "Sagent": ("Sagent Advisors",),
    "SC&H": ("SC&H",),
    "Sterne Agee": ("Sterne Agee", "Sterne, Agee"),
    "Stone Key": ("Stone Key",),
    "TAP Advisors": ("TAP Advisors",),
    "ThinkEquity": ("ThinkEquity",),
    "Torreya": ("Torreya",),
    "Valuation Research": ("Valuation Research Corp",),
    "ValueScope": ("ValueScope",),
}

_SURFACE: dict[str, str] = {}
for _canonical, _forms in _HOUSES.items():
    for _form in _forms:
        _SURFACE[_form] = _canonical
        if len(_form) >= 6:  # headings in capitals: OPINION OF GOLDMAN SACHS & CO. LLC
            _SURFACE.setdefault(_form.upper(), _canonical)


def _mention_pattern(forms: list[str]) -> str:
    """Alternation of all forms, longest first, grouped by first letter for speed."""
    groups: dict[str, list[str]] = {}
    for form in sorted(forms, key=len, reverse=True):
        rest = re.escape(form[1:]) + (r"\b" if form[-1].isalnum() else "")
        groups.setdefault(form[0], []).append(rest)
    return r"\b(?:" + "|".join(f"{c}(?:{'|'.join(g)})" for c, g in sorted(groups.items())) + ")"


_MENTION = re.compile(_mention_pattern(list(_SURFACE)))


_PUBLICATION = re.compile(
    r"\s+(?:Valuation\s+Handbook|Cost\s+of\s+Capital|Risk\s+Premium|Size\s+Study|Navigator)"
)


@dataclass(frozen=True)
class Mention:
    """One occurrence of a house name in the text."""

    start: int
    end: int
    house: str


def canonical_house(surface: str) -> str | None:
    """Canonical house name for a surface form, or ``None``."""
    return _SURFACE.get(surface)


def find_mentions(text: str, start: int = 0, end: int | None = None) -> list[Mention]:
    """All house-name mentions in ``text[start:end]`` in order of appearance."""
    stop = len(text) if end is None else end
    return [
        Mention(m.start(), m.end(), _SURFACE[m.group()])
        for m in _MENTION.finditer(text, start, stop)
        if m.group() in _SURFACE and not _PUBLICATION.match(text, m.end())
    ]


# legal name of a house followed by the short name the document defines for it
_DEFINED = re.compile(
    r"(?P<rest>[\w\s.,&'’-]{0,90}?)\s*(?:"
    r"\([^()\"“”]{0,60}[\"“](?P<alias>[A-Z][\w.&' ’-]{1,30})[\"”]|"
    r",?\s*(?:which|whom)\s+we\s+(?:\w+\s+){0,2}refer\s+to\s+(?:\w+\s+){0,6}?as\s+[\"“]?"
    r"(?P<plain>[A-Z][\w.&'’-]*[\w])[\"”]?(?=[\s,.;]))"
)


def _is_short_name(alias: str, name: str) -> bool:
    """Is ``alias`` made of words of ``name`` or an acronym of it?"""
    words = set(re.findall(r"[\w&'’]+", name))
    parts = re.findall(r"[\w&'’]+", alias)
    if parts and all(part in words for part in parts):
        return len(alias) >= 4
    if not re.fullmatch(r"[A-Z][A-Z&.]{1,6}[a-z]?", alias):
        return False
    capitals = iter(c for c in name if c.isupper() or c == "&")
    return all(c in capitals for c in alias if c.isupper() or c == "&")


def defined_short_names(text: str, mentions: list[Mention]) -> dict[str, str]:
    """Short names the document itself defines for a listed house.

    ``BMO Capital Markets Corp. ("BMOCM")`` makes BMOCM a mention of BMO. Only words or
    capitals of the full name qualify, so that ``Citi (the "Agent")`` defines nothing.
    """
    out: dict[str, str] = {}
    for i, mention in enumerate(mentions):
        m = _DEFINED.match(text, mention.end)
        if m is None or "\n" in m.group("rest"):
            continue
        if i + 1 < len(mentions) and mentions[i + 1].start < m.end("rest"):
            continue  # the definition belongs to the house named next
        alias = (m.group("alias") or m.group("plain")).strip()
        name = text[mention.start : m.end("rest")]
        if alias in _SURFACE or alias in out or not _is_short_name(alias, name):
            continue
        out[alias] = mention.house
    return out


def _with_short_names(text: str, mentions: list[Mention]) -> list[Mention]:
    names = defined_short_names(text, mentions)
    if not names:
        return mentions
    pattern = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    starts = [m.start for m in mentions]
    extra = []
    for m in re.finditer(rf"\b(?:{pattern})(?!\w)", text):
        i = bisect_right(starts, m.start()) - 1
        if i >= 0 and mentions[i].end >= m.end():
            continue  # part of a longer listed name, e.g. "Piper Sandler"
        extra.append(Mention(m.start(), m.end(), names[m.group()]))
    return sorted(mentions + extra, key=lambda m: m.start)


_HOUSE_SUFFIX = re.compile(
    r"[\s,]+(?:l\.?l\.?c|l\.?p|inc|ltd|limited|plc|corp|co|company|partners|securities|advisors|"
    r"capital\s+markets|group|& co)\.?$",
    re.I,
)


def house_key(name: str) -> str:
    """Comparison key of a house name: canonical form, else the name without legal suffixes."""
    canonical = canonical_house(name)
    if canonical is not None:
        return canonical.lower()
    key = name.strip()
    while True:
        shorter = _HOUSE_SUFFIX.sub("", key)
        if shorter == key or not shorter:
            return re.sub(r"[^a-z0-9]+", " ", key.lower()).strip()
        key = shorter


def same_house(a: str, b: str) -> bool:
    """Do two names denote the same advisor (spelling and legal form aside)?"""
    return house_key(a) == house_key(b)


class MentionIndex:
    """Sorted mention list with fast look-ups by position."""

    def __init__(self, mentions: list[Mention]) -> None:
        self.mentions = mentions
        self._starts = [m.start for m in mentions]

    @classmethod
    def build(cls, text: str) -> MentionIndex:
        """Mentions of listed houses, including the short names defined in ``text``."""
        return cls(_with_short_names(text, find_mentions(text)))

    def between(self, start: int, end: int) -> list[Mention]:
        lo = bisect_right(self._starts, start - 1)
        hi = bisect_right(self._starts, end - 1)
        return self.mentions[lo:hi]

    def last_before(self, position: int, floor: int = 0) -> Mention | None:
        i = bisect_right(self._starts, position - 1) - 1
        if i >= 0 and self.mentions[i].start >= floor:
            return self.mentions[i]
        return None
