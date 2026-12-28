"""The football field of a deal: every advisor's per-share ranges on one dollar scale.

:func:`football_field` selects the ranges, :func:`render_football` draws them in the
terminal; :func:`fairness_ledger.figures.fig_football` draws the same data as a figure.

Selection rules, all reported in the result instead of applied silently:

* ranges of one subject (the target by default), because the shares of the two companies
  have different prices;
* if the deal has several proxies, the ranges of the current one;
* values of the type ``other`` are counted but left out unless ``everything=True``: many of
  them are no valuation of the company, for example an assumed takeover price in the analysis
  of a hedge;
* a range far away from the others (:data:`OUTLIER_FACTOR`) would squeeze the scale: it is
  listed with its value, not drawn.

Ranges of one advisor with the same label are numbered in the order of the filing.

The cash offer exists only for deals paid entirely in cash (field ``offer_price``).
"""

from __future__ import annotations

import math
import re
import textwrap
from collections import Counter
from typing import Any

import numpy as np
import pandas as pd
from rich.console import Console
from rich.text import Text

from .labels import OTHER_NOTE, SUBJECT_LABELS, advisor_label, analysis_label, fmt_range, fmt_value
from .links import add_links
from .lookup import deal_name
from .versions import current_proxy

OUTLIER_FACTOR = 3.0
_CASE = re.compile(
    r"\b((?:[A-Z][\w-]*|\d{4})(?:\s+(?:[A-Z][\w-]*|\d{4})){0,3}\s+"
    r"(?:Case|Forecasts?|Projections|Scenario))\b|\b(Case\s+(?:[A-Z]|\d{1,2}))\b"
)
_ORDER = ("comps", "precedents", "premiums", "dcf", "ddm", "pv_future_price", "nav", "sotp", "lbo")


def case_name(snippet: str) -> str:
    """Name of the forecast case a sentence refers to, if it names exactly one."""
    names = {a or b for a, b in _CASE.findall(snippet)}
    names = {re.sub(r"^(?:The|Using|Based|For|In)\s+", "", n) for n in names}
    return names.pop() if len(names) == 1 else ""


def cash_offer(facts: pd.DataFrame) -> dict[str, Any] | None:
    """Cash price per share of a deal: the statement of its current proxy.

    If the current proxy states none, the price of an earlier proxy is given and marked
    (``earlier_proxy``): the present terms of the deal are different ones. ``earlier_values``
    are prices that only an earlier proxy states.
    """
    offers = facts[facts["field"] == "offer_price"].sort_values(["filing_date", "span_start"])
    if offers.empty:
        return None
    current = current_proxy(offers)
    stated = offers if current.empty else current
    value = float(stated["low"].iloc[-1])
    same = stated[stated["low"] == value]
    return {
        "value": value,
        "filing_date": str(same["filing_date"].iloc[-1]),
        "fact_ids": list(same["fact_id"]),
        "other_values": sorted(set(stated["low"]) - {value}),
        "earlier_proxy": current.empty,
        "earlier_values": sorted(set(offers["low"]) - set(stated["low"])),
    }


def football_field(
    facts: pd.DataFrame,
    filings: pd.DataFrame,
    deal_id: str,
    subject: str = "target",
    everything: bool = False,
) -> dict[str, Any]:
    """Per-share ranges of a deal as plain data (see the module description for the rules).

    ``everything=True`` adds what is left out by default: values of the type ``other`` and
    ranges of earlier proxies. The number of values left out for each reason is in ``left_out``.
    """
    deal_filings = filings[filings["deal_id"] == deal_id]
    if deal_filings.empty:
        raise ValueError(f"no deal {deal_id!r} in the filing catalog")
    head = deal_filings.sort_values("file_date").iloc[-1]
    all_facts = facts[facts["deal_id"] == deal_id]
    every = all_facts[all_facts["field"] == "value_per_share"]
    current = current_proxy(every)
    replaced = not everything and not current.empty
    values = current if replaced else every
    amended = replaced and len(deal_filings) > deal_filings["cik"].nunique()
    chosen = values[values["subject"] == subject]
    left_out = {"earlier_proxy": int((every["subject"] == subject).sum()) - len(chosen)}
    for other in ("target", "acquirer", "pro_forma", "unspecified"):
        if other != subject:
            left_out[f"subject_{other}"] = int((values["subject"] == other).sum())
    rows = _rows(add_links(chosen, deal_filings))
    if not everything:
        left_out["other_analysis"] = sum(r["analysis"] == "other" for r in rows)
        rows = [r for r in rows if r["analysis"] != "other"]
    _label(rows)
    offer = cash_offer(all_facts)
    earlier_offer = None
    if offer is not None and offer["earlier_proxy"] and not current.empty:
        offer, earlier_offer = None, offer  # the ranges belong to other terms
    _mark_scale(rows, offer["value"] if offer else None)
    drawn = [r for r in rows if r["in_scale"]]
    points = [x for r in drawn for x in (r["low"], r["high"])]
    if offer is not None:
        offer["drawn"] = bool(drawn)
        if offer["drawn"]:
            points.append(offer["value"])
            offer["inside"] = sum(r["low"] <= offer["value"] <= r["high"] for r in drawn)
            offer["above"] = sum(offer["value"] > r["high"] for r in drawn)
            offer["below"] = sum(offer["value"] < r["low"] for r in drawn)
    return {
        "deal_id": deal_id,
        "company": deal_name(deal_filings),
        "form": str(head["form"]),
        "filing_date": str(head["file_date"]),
        "accession": str(head["accession"]),
        "subject": subject,
        "unit": "US dollars per share",
        "offer": offer,
        "earlier_offer": earlier_offer,
        "rows": rows,
        "ticks": nice_ticks(min(points), max(points)) if points else [],
        "left_out": {k: v for k, v in left_out.items() if v},
        "amended": str(head["file_date"]) if amended else "",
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


def _label(rows: list[dict[str, Any]]) -> None:
    """Name every row; rows of one advisor that would have the same name are numbered."""
    names = [
        f"{analysis_label(r['analysis'])}, {r['case']}"
        if r["case"]
        else analysis_label(r["analysis"])
        for r in rows
    ]
    total = Counter(zip((r["advisor"] for r in rows), names, strict=True))
    seen: Counter[tuple[str, str]] = Counter()
    for row, name in zip(rows, names, strict=True):
        key = (row["advisor"], name)
        seen[key] += 1
        row["label"] = f"{name} ({seen[key]})" if total[key] > 1 else name


def _series(parts: list[str]) -> str:
    """``inside 4, above 5 and below 1``."""
    return " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)


def notes(field: dict[str, Any], options: bool = True) -> list[str]:
    """What a reader has to know about the picture: ranges and prices that are not drawn.

    ``options=False`` leaves out the hints to options of the command line, for figures and
    the report.
    """

    def shows(n: int) -> str:
        return f" (--all shows {'it' if n == 1 else 'them'})" if options else ""

    out: list[str] = []
    offer = field["offer"]
    drawn = [r for r in field["rows"] if r["in_scale"]]
    if not drawn:
        subject = SUBJECT_LABELS[field["subject"]].lower()
        out.append(f"No per-share ranges ({subject}) to draw for this deal.")
    if earlier := field["earlier_offer"]:
        out.append(
            f"The current proxy states no cash offer price. An earlier proxy, filed "
            f"{earlier['filing_date']}, states {fmt_value(earlier['value'], 'usd')} per share."
        )
    elif not offer:
        out.append("No cash offer price was extracted for this deal.")
    elif offer["drawn"]:
        price = fmt_value(offer["value"], "usd")
        places = [f"{word} {offer[word]}" for word in ("inside", "above", "below") if offer[word]]
        where = (
            f"{places[0].split()[0]} the only range"
            if len(drawn) == 1
            else f"{_series(places)} of {len(drawn)} ranges"
        )
        out.append(f"The cash offer of {price} lies {where}.")
    else:
        price = fmt_value(offer["value"], "usd")
        out.append(f"Cash offer: {price} per share. There is no range to compare it with.")
    if offer and offer["other_values"]:
        others = ", ".join(fmt_value(v, "usd") for v in offer["other_values"])
        out.append(f"Other cash prices stated in this proxy: {others}.")
    if offer and offer["earlier_values"]:
        others = ", ".join(fmt_value(v, "usd") for v in offer["earlier_values"])
        out.append(f"Cash price of an earlier proxy of this deal: {others}.")
    for r in field["rows"]:
        if not r["in_scale"]:
            out.append(
                f"Not drawn, far outside the scale: {advisor_label(r['advisor'])}, "
                f"{r['label']}, {fmt_range(r['low'], r['high'], 'usd')}."
            )
    left = field["left_out"]
    if left.get("other_analysis"):
        n = left["other_analysis"]
        out.append(
            f"Left out: {n} {'value' if n == 1 else 'values'} of the type 'other analysis', "
            f"{OTHER_NOTE}{shows(n)}."
        )
    if left.get("earlier_proxy"):
        n = left["earlier_proxy"]
        out.append(
            f"Left out: {n} {'range' if n == 1 else 'ranges'} that only an earlier proxy of the "
            f"deal contains{shows(n)}."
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
            option = f" (--subject {code})" if options else ""
            out.append(f"Not shown: {left[key]} {noun} for {what}{option}.")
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
    labels = [r["label"] for r in drawn]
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
