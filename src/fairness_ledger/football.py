"""The football field of a deal: every advisor's per-share ranges on one dollar scale.

:func:`football_field` selects the ranges, :func:`render_football` draws them in the
terminal; :func:`fairness_ledger.figures.fig_football` draws the same data as a figure.

Selection rules, all reported in the result instead of applied silently:

* ranges of one subject (the target by default), because the shares of the two companies
  have different prices;
* ranges from the opinion section; earlier, preliminary ranges told in the background
  section are counted but left out unless ``everything=True``;
* if the proxy was amended, the ranges of the latest version;
* values of the type ``other`` are counted but left out unless ``everything=True``: many of
  them are no valuation of the company, for example an assumed takeover price in the analysis
  of a hedge;
* a range far away from the others (:data:`OUTLIER_FACTOR`) would squeeze the scale: it is
  listed with its value, not drawn;
* the cash offer is drawn only if it is the whole price. In a deal paid in cash and shares
  the extracted amount is the cash part, which cannot be compared with the ranges.
"""

from __future__ import annotations

import math
import re
import textwrap
from typing import Any

import numpy as np
import pandas as pd
from rich.console import Console
from rich.text import Text

from .labels import OTHER_NOTE, SUBJECT_LABELS, advisor_label, analysis_label, fmt_range, fmt_value
from .links import add_links
from .lookup import display_name

OUTLIER_FACTOR = 3.0
CASH_PART_FACTOR = 0.7  # a cash amount this far below every range is taken for a part of the price
_CASE = re.compile(
    r"\b((?:[A-Z][\w-]*|\d{4})(?:\s+(?:[A-Z][\w-]*|\d{4})){0,3}\s+"
    r"(?:Case|Forecasts?|Projections|Scenario))\b|\b(Case\s+(?:[A-Z]|\d{1,2}))\b"
)
_SAME_SENTENCE = r"(?:(?!\.\s+[A-Z]).)"
_SHARES = r"(?:shares?|fraction|units?|ADSs?|contingent value right)\b"
_MIXED = re.compile(
    rf"\bin cash\b{_SAME_SENTENCE}{{0,90}}?\b(?:and|plus|together with)\b{_SAME_SENTENCE}{{0,60}}?"
    r"(?:\d*\.\d+|\bone|\ban?|\ban equal number of|\ba number of)\s+"
    r"(?:validly issued, fully paid and non-?assessable\s+|of an?\s+|additional\s+)?"
    rf"{_SHARES}"
    r"|\b(?:stock|share|unit) consideration\b"
    rf"|\bexchange ratio\b{_SAME_SENTENCE}{{0,120}}?\bcash\b"
    rf"|\bcash consideration\b{_SAME_SENTENCE}{{0,120}}?"
    r"\b(?:exchange ratio|closing (?:stock )?price)",
    re.I,
)
_ORDER = ("comps", "precedents", "premiums", "dcf", "ddm", "pv_future_price", "nav", "sotp", "lbo")


def case_name(snippet: str) -> str:
    """Name of the forecast case a sentence refers to, if it names exactly one."""
    names = {a or b for a, b in _CASE.findall(snippet)}
    names = {re.sub(r"^(?:The|Using|Based|For|In)\s+", "", n) for n in names}
    return names.pop() if len(names) == 1 else ""


def is_cash_part(snippet: str) -> bool:
    """Does the sentence say that holders receive shares in addition to (or instead of) cash?"""
    return _MIXED.search(snippet) is not None


def _current(facts: pd.DataFrame, filings: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """Facts of the latest proxy of a deal (an amended proxy repeats or replaces statements)."""
    latest = filings.sort_values(["file_date", "accession"]).iloc[-1]
    keep = (facts["accession"] == latest["accession"]) | (facts["n_filings"] > 1)
    if len(filings) > 1 and (keep & (facts["field"] == "value_per_share")).any():
        return facts[keep], str(latest["file_date"])
    return facts, ""


def cash_offer(facts: pd.DataFrame) -> dict[str, Any] | None:
    """Cash price per share of a deal: the statement in its latest filing."""
    offers = facts[facts["field"] == "offer_price"].sort_values(["filing_date", "span_start"])
    if offers.empty:
        return None
    value = float(offers["low"].iloc[-1])
    same = offers[offers["low"] == value]
    return {
        "value": value,
        "whole_price": not any(is_cash_part(str(s)) for s in same["snippet"]),
        "fact_ids": list(same["fact_id"]),
        "other_values": sorted(set(offers["low"]) - {value}),
    }


def football_field(
    facts: pd.DataFrame,
    filings: pd.DataFrame,
    deal_id: str,
    subject: str = "target",
    everything: bool = False,
) -> dict[str, Any]:
    """Per-share ranges of a deal as plain data (see the module description for the rules).

    ``everything=True`` adds what is left out by default: values of the type ``other``,
    preliminary ranges from the background section, and ranges of earlier proxies. The number
    of values left out for each reason is in ``left_out``.
    """
    deal_filings = filings[filings["deal_id"] == deal_id]
    if deal_filings.empty:
        raise ValueError(f"no deal {deal_id!r} in the filing catalog")
    head = deal_filings.sort_values("file_date").iloc[-1]
    all_facts = facts[facts["deal_id"] == deal_id]
    current, amended = (all_facts, "") if everything else _current(all_facts, deal_filings)
    values = current[current["field"] == "value_per_share"]
    chosen = values[values["subject"] == subject]
    every = all_facts[all_facts["field"] == "value_per_share"]
    left_out = {"earlier_proxy": int((every["subject"] == subject).sum()) - len(chosen)}
    for other in ("target", "acquirer", "pro_forma", "unspecified"):
        if other != subject:
            left_out[f"subject_{other}"] = int((values["subject"] == other).sum())
    left_out["background_section"] = 0
    if not everything and (chosen["region"] == "opinion").any():
        left_out["background_section"] = int((chosen["region"] != "opinion").sum())
        chosen = chosen[chosen["region"] == "opinion"]
    rows = _rows(add_links(chosen, deal_filings))
    if not everything:
        left_out["other_analysis"] = sum(r["analysis"] == "other" for r in rows)
        rows = [r for r in rows if r["analysis"] != "other"]
    offer = cash_offer(current)
    _mark_scale(rows, offer["value"] if offer and offer["whole_price"] else None)
    drawn = [r for r in rows if r["in_scale"]]
    points = [x for r in drawn for x in (r["low"], r["high"])]
    if offer is not None:
        offer["drawn"] = False
        if offer["whole_price"] and drawn:
            offer["drawn"] = offer["value"] >= CASH_PART_FACTOR * min(r["low"] for r in drawn)
        if offer["drawn"]:
            points.append(offer["value"])
            offer["inside"] = sum(r["low"] <= offer["value"] <= r["high"] for r in drawn)
            offer["above"] = sum(offer["value"] > r["high"] for r in drawn)
            offer["below"] = sum(offer["value"] < r["low"] for r in drawn)
    return {
        "deal_id": deal_id,
        "company": display_name(str(head["company"])),
        "form": str(head["form"]),
        "filing_date": str(head["file_date"]),
        "accession": str(head["accession"]),
        "subject": subject,
        "unit": "US dollars per share",
        "offer": offer,
        "rows": rows,
        "ticks": nice_ticks(min(points), max(points)) if points else [],
        "left_out": {k: v for k, v in left_out.items() if v},
        "amended": amended,
    }


def _rows(values: pd.DataFrame) -> list[dict[str, Any]]:
    rows: dict[tuple[Any, ...], dict[str, Any]] = {}
    for r in values.sort_values(["accession", "span_start"]).to_dict("records"):
        case = case_name(str(r["snippet"]))
        key = (r["advisor"], r["analysis"], case, r["low"], r["high"])
        if key in rows:
            rows[key]["fact_ids"].append(r["fact_id"])
            continue
        rows[key] = {
            "advisor": str(r["advisor"]),
            "analysis": str(r["analysis"]),
            "case": case,
            "low": float(r["low"]),
            "high": float(r["high"]),
            "fact_ids": [str(r["fact_id"])],
            "source_url": str(r["source_url"]),
            "sentence": str(r["snippet"]),
        }
    position = {code: i for i, code in enumerate(_ORDER)}
    return sorted(
        rows.values(),
        key=lambda r: (
            r["advisor"] in ("unattributed", "joint"),
            r["advisor"],
            position.get(r["analysis"], len(_ORDER)),
        ),
    )


def _mark_scale(rows: list[dict[str, Any]], price: float | None) -> None:
    """Mark the ranges that fit one scale: near the offer price, else near the middle range."""

    def near(row: dict[str, Any], centre: float) -> bool:
        return bool(centre / OUTLIER_FACTOR <= row["high"] <= centre * OUTLIER_FACTOR)

    centre = price
    if centre is None or not any(near(r, centre) for r in rows):
        middles = [(r["low"] + r["high"]) / 2 for r in rows]
        # with two ranges and no price there is no telling which one is out of line
        centre = float(np.median(middles)) if len(rows) > 2 else None
    for r in rows:
        r["in_scale"] = centre is None or near(r, centre)


def nice_ticks(low: float, high: float, target: int = 6) -> list[float]:
    """Round tick values that enclose ``[low, high]``."""
    span = high - low or max(abs(high), 1.0) * 0.2
    raw = span / max(target - 1, 1)
    base = 10 ** math.floor(math.log10(raw))
    step = next(m * base for m in (1, 2, 5, 10) if m * base >= raw * 0.999)
    first = math.floor(low / step + 1e-9)
    last = max(math.ceil(high / step - 1e-9), first + 1)
    return [round(i * step, 10) for i in range(first, last + 1)]


def row_label(row: dict[str, Any]) -> str:
    label = analysis_label(row["analysis"])
    return f"{label}, {row['case']}" if row["case"] else label


def notes(field: dict[str, Any]) -> list[str]:
    """What a reader has to know about the picture: ranges and prices that are not drawn."""
    out: list[str] = []
    offer = field["offer"]
    drawn = [r for r in field["rows"] if r["in_scale"]]
    if not drawn:
        subject = SUBJECT_LABELS[field["subject"]].lower()
        out.append(f"No per-share ranges ({subject}) to draw for this deal.")
    if not offer:
        out.append("No cash offer price was extracted for this deal.")
    elif offer["drawn"]:
        price = fmt_value(offer["value"], "usd")
        places = [f"{word} {offer[word]}" for word in ("inside", "above", "below") if offer[word]]
        where = (
            f"{places[0].split()[0]} the only range"
            if len(drawn) == 1
            else f"{' and '.join(places)} of {len(drawn)} ranges"
        )
        out.append(f"The cash offer of {price} lies {where}.")
    else:
        price = fmt_value(offer["value"], "usd")
        reason = (
            "below every range, so probably one part of a price that also contains shares"
            if offer["whole_price"] and drawn
            else "the price also contains shares or other components"
            if not offer["whole_price"]
            else "there is no range to compare it with"
        )
        out.append(f"Cash amount of {price} per share not drawn: {reason}.")
    if offer and offer["other_values"]:
        others = ", ".join(fmt_value(v, "usd") for v in offer["other_values"])
        out.append(f"Other cash prices stated in the proxies of this deal: {others}.")
    for r in field["rows"]:
        if not r["in_scale"]:
            out.append(
                f"Not drawn, far outside the scale: {advisor_label(r['advisor'])}, "
                f"{row_label(r)}, {fmt_range(r['low'], r['high'], 'usd')}."
            )
    left = field["left_out"]
    if left.get("other_analysis"):
        n = left["other_analysis"]
        what, them = ("value", "it") if n == 1 else ("values", "them")
        out.append(
            f"Left out: {n} {what} of the type 'other analysis', {OTHER_NOTE} (--all shows {them})."
        )
    if left.get("background_section"):
        out.append(
            f"Left out: {left['background_section']} preliminary ranges from the background "
            "section (--all shows them)."
        )
    if left.get("earlier_proxy"):
        out.append(
            f"Left out: {left['earlier_proxy']} ranges that only the earlier version of the "
            "proxy contains (--all shows them)."
        )
    subjects = {
        "subject_acquirer": ("the acquirer's shares", "acquirer"),
        "subject_pro_forma": ("the combined company", "pro_forma"),
        "subject_unspecified": ("a subject that is not stated", "unspecified"),
        "subject_target": ("the target's shares", "target"),
    }
    for key, (what, code) in subjects.items():
        if left.get(key):
            noun = "range" if left[key] == 1 else "ranges"
            out.append(f"Not shown: {left[key]} {noun} for {what} (--subject {code}).")
    return out


def _bar(low: float, high: float, a: float, b: float, width: int) -> list[str]:
    """Bar cells at half-character resolution."""
    half = 2 * width
    i = round((low - a) / (b - a) * half)
    j = max(round((high - a) / (b - a) * half), i + 1)
    cells = []
    for k in range(width):
        left, right = i <= 2 * k < j, i <= 2 * k + 1 < j
        cells.append("█" if left and right else "▌" if left else "▐" if right else " ")
    return cells


def render_football(console: Console, field: dict[str, Any]) -> None:
    """Draw the football field as aligned bars with an axis (80 columns are enough)."""
    title = Text(field["company"], "bold")
    title.append(f"  {field['form']} filed {field['filing_date']}", "not bold dim")
    console.print(title)
    drawn = [r for r in field["rows"] if r["in_scale"]]
    if drawn:
        _draw(console, field, drawn)
    for line in notes(field):
        console.print(Text(line, "dim"))


def _draw(console: Console, field: dict[str, Any], drawn: list[dict[str, Any]]) -> None:
    total = min(console.width, 110)
    ranges = [fmt_range(r["low"], r["high"], "usd") for r in drawn]
    right = max(len(r) for r in ranges)
    labels = [row_label(r) for r in drawn]
    label_width = min(max(len(s) for s in labels) + 2, max(26, total - right - 34))
    width = total - label_width - right - 4
    ticks = field["ticks"]
    a, b = ticks[0], ticks[-1]
    offer = field["offer"]
    at = None
    if offer and offer["drawn"]:
        at = min(width - 1, max(0, int((offer["value"] - a) / (b - a) * width)))
    console.print(Text("Implied value per share, US dollars", "dim"))
    if at is not None:
        tag = f"cash offer {fmt_value(offer['value'], 'usd')}"
        start = min(max(0, at - len(tag) // 2), max(0, width - len(tag)))
        console.print(Text(" " * (label_width + 1 + start)).append(tag, "bold red"))

    def line(label: str, style: str, cells: list[str], value: str) -> Text:
        out = Text(f"{label:<{label_width + 1}}", style, no_wrap=True)
        cut = len(cells) if at is None else at
        out.append("".join(cells[:cut]), "not bold bright_black")
        for cell in cells[cut : cut + 1]:
            out.append("│", "not bold red" + ("" if cell == " " else " on bright_black"))
        out.append("".join(cells[cut + 1 :]), "not bold bright_black")
        out.append(f"  {value:>{right}}", "not bold")
        out.rstrip()
        return out

    empty = [" "] * width
    previous = None
    for row, label, value in zip(drawn, labels, ranges, strict=True):
        if row["advisor"] != previous:
            previous = row["advisor"]
            console.print(line(advisor_label(row["advisor"]), "bold", empty, ""))
        first, *more = textwrap.wrap(label, label_width - 2)
        console.print(line(f"  {first}", "", _bar(row["low"], row["high"], a, b, width), value))
        for rest in more:
            console.print(line(f"  {rest}", "", empty, ""))
    console.print(_axis(ticks, width, label_width + 1))
    console.print()


def _axis(ticks: list[float], width: int, indent: int) -> Text:
    a, b = ticks[0], ticks[-1]
    digits = 0 if all(float(t).is_integer() for t in ticks) else 2
    rule = ["─"] * width
    text = [" "] * (width + 8)
    end = -1
    for t in ticks:
        k = min(width - 1, round((t - a) / (b - a) * width))
        rule[k] = "┴"
        tag = f"${t:,.{digits}f}"
        start = max(0, min(k - len(tag) // 2, width + 8 - len(tag)))
        if start > end:
            text[start : start + len(tag)] = list(tag)
            end = start + len(tag)
    pad = " " * indent
    return Text(f"{pad}{''.join(rule)}\n{pad}{''.join(text).rstrip()}", "dim", no_wrap=True)
