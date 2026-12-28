"""Where does a valuation assumption lie among comparable deals?

The unit of observation is the deal, as in :mod:`fairness_ledger.analyses`: each deal counts
once, with the median midpoint of the ranges its named advisors state for the chosen analysis
of the chosen subject. Deals of financial companies (SIC 60 to 67) are left out unless an
industry is asked for, because they are mostly valued with dividend models.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from itertools import pairwise
from typing import Any

import numpy as np
import pandas as pd
from rich.console import Console
from rich.text import Text

from .analyses import FINANCIAL_SIC, UNNAMED, midpoints
from .dataset import CORE_FIELDS
from .labels import FIELD_LABELS, SUBJECT_LABELS, analysis_label, fmt_value
from .query import (
    SUBJECTS,
    filter_facts,
    resolve_field,
    resolve_name,
    resolve_sector,
    sector_label,
)

MIN_DEALS = 20
UNIT_OF_OBSERVATION = (
    "one value per deal: the median midpoint of the ranges stated by its named advisors"
)
QUANTILES = {"p10": 0.10, "q25": 0.25, "median": 0.50, "q75": 0.75, "p90": 0.90}
_STEPS = (0.1, 0.25, 0.5, 1.0, 2.0, 2.5, 5.0, 10.0, 20.0, 25.0, 50.0)


def deal_values(
    facts: pd.DataFrame,
    field: str,
    *,
    years: Iterable[int] | None = None,
    sic: str | None = None,
    sector: str | None = None,
    advisor: str | None = None,
    analysis: str = "dcf",
    subject: str = "target",
    metric: str | None = None,
) -> pd.DataFrame:
    """One row per deal with its value (see the module description for the definition)."""
    sub = filter_facts(
        facts,
        fields=[field],
        years=years,
        sic=sic,
        sector=sector,
        advisor=advisor,
        analysis=analysis,
        subject=subject,
        metric=metric,
    )
    if advisor is None:
        sub = sub[~sub["advisor"].isin(UNNAMED)]
    if sic is None and sector is None:
        sub = sub[~sub["sic"].fillna("").astype(str).str[:2].isin(FINANCIAL_SIC)]
    sub = sub.assign(value=midpoints(sub)).sort_values(["filing_date", "span_start"])
    return (
        sub.groupby("deal_id")
        .agg(
            company=("company", "first"),
            filing_date=("filing_date", "first"),
            sic=("sic", "first"),
            value=("value", "median"),
            n_facts=("value", "size"),
        )
        .reset_index()
        .sort_values(["filing_date", "deal_id"], ignore_index=True)
    )


def percentile_of(values: np.ndarray, x: float) -> dict[str, float]:
    """Position of ``x`` in a sample: shares below, equal and above, and the mid-rank percentile."""
    n = len(values)
    below, equal = int((values < x - 1e-9).sum()), int((np.abs(values - x) <= 1e-9).sum())
    return {
        "percentile": 100.0 * (below + equal / 2) / n,
        "share_below": below / n,
        "share_equal": equal / n,
        "share_above": (n - below - equal) / n,
    }


def histogram(values: np.ndarray, max_bins: int = 12) -> list[dict[str, Any]]:
    """Counts in equal bins between the 5th and 95th percentile plus two open end bins.

    Bin edges are multiples of a round step. Every value is counted, so the counts add up to
    the sample size; ``low`` or ``high`` is ``None`` for an open bin.
    """
    lo, hi = np.quantile(values, [0.05, 0.95])
    step = next((s for s in _STEPS if (hi - lo) / s <= max_bins - 2), _STEPS[-1])
    first = math.floor(lo / step + 1e-9) * step
    last = max(math.ceil(hi / step - 1e-9) * step, first + step)
    edges = np.round(np.arange(first, last + step / 2, step), 6)
    bins: list[dict[str, Any]] = [
        {"low": float(a), "high": float(b), "count": int(((values >= a) & (values < b)).sum())}
        for a, b in pairwise(edges)
    ]
    under, over = int((values < edges[0]).sum()), int((values >= edges[-1]).sum())
    if under:
        bins.insert(0, {"low": None, "high": float(edges[0]), "count": under})
    if over:
        bins.append({"low": float(edges[-1]), "high": None, "count": over})
    return bins


def benchmark(
    facts: pd.DataFrame,
    field: str,
    value: float | None = None,
    *,
    years: Iterable[int] | None = None,
    sic: str | None = None,
    sector: str | None = None,
    advisor: str | None = None,
    analysis: str = "dcf",
    subject: str = "target",
    metric: str | None = None,
) -> dict[str, Any]:
    """Distribution of an assumption over deals and, if given, the position of ``value`` in it.

    ``field`` is one of the core fields. Exit multiples are compared within one metric only
    (EBITDA unless ``metric`` says otherwise). The result is plain data: number of deals,
    quantiles, histogram, and a ``warning`` below :data:`MIN_DEALS` deals.
    """
    field = resolve_field(field, CORE_FIELDS)
    if metric is None and field in ("exit_multiple", "implied_multiple"):
        metric = "EBITDA"
    span = list(years) if years is not None else None
    analysis = resolve_name(analysis, facts["analysis"].unique(), "analysis")
    subject = resolve_name(subject, SUBJECTS, "subject")
    if metric is not None:
        metric = resolve_name(metric, facts["metric"].unique(), "metric")
    deals = deal_values(
        facts,
        field,
        years=span,
        sic=sic,
        sector=sector,
        advisor=advisor,
        analysis=analysis,
        subject=subject,
        metric=metric,
    )
    values = deals["value"].to_numpy(dtype=float)
    covered = facts["year"]
    out: dict[str, Any] = {
        "field": field,
        "unit": "x" if field in ("exit_multiple", "implied_multiple") else "pct",
        "unit_of_observation": UNIT_OF_OBSERVATION,
        "filters": {
            "years": [span[0], span[-1]] if span else [int(covered.min()), int(covered.max())],
            "sic": sic,
            "sector": resolve_sector(sector) if sector else None,
            "advisor": resolve_name(advisor, facts["advisor"].unique(), "advisor")
            if advisor
            else None,
            "analysis": analysis,
            "subject": subject,
            "metric": metric,
            "financials_excluded": sic is None and sector is None,
        },
        "n_deals": len(values),
        "n_facts": int(deals["n_facts"].sum()),
    }
    if not len(values):
        return out
    out.update({k: float(np.quantile(values, q)) for k, q in QUANTILES.items()})
    out["histogram"] = histogram(values)
    if value is not None:
        out["value"] = float(value)
        out.update(percentile_of(values, float(value)))
    if len(values) < MIN_DEALS:
        out["warning"] = (
            f"only {len(values)} deals: quartiles and percentiles are rough below {MIN_DEALS}"
        )
    return out


def describe_filters(result: dict[str, Any]) -> str:
    """The selection in words: ``target standalone, discounted cash flow, software, 2024``."""
    f = result["filters"]
    first, last = f["years"]
    parts = [SUBJECT_LABELS[f["subject"]].lower(), analysis_label(f["analysis"]).lower()]
    if f["metric"]:
        parts.append(f"multiple of {f['metric']}")
    if f["sector"]:
        parts.append(sector_label(f["sector"]))
    if f["sic"]:
        parts.append(f"SIC {f['sic']}")
    if f["advisor"]:
        parts.append(f["advisor"])
    parts.append(f"filed {first}" if first == last else f"filed {first} to {last}")
    if f["financials_excluded"]:
        parts.append("without financial companies (SIC 60 to 67)")
    return ", ".join(parts)


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def position_text(result: dict[str, Any]) -> str:
    """Where the given value lies, in one sentence."""
    value = fmt_value(result["value"], result["unit"])
    below, above = round(100 * result["share_below"]), round(100 * result["share_above"])
    equal = f", {100 - below - above}% use the same" if result["share_equal"] else ""
    return (
        f"{value} lies at the {_ordinal(round(result['percentile']))} percentile: "
        f"{below}% of the deals use less{equal}, {above}% use more."
    )


def _bin_label(b: dict[str, Any], unit: str) -> str:
    if b["low"] is None:
        return f"under {fmt_value(b['high'], unit)}"
    if b["high"] is None:
        return f"{fmt_value(b['low'], unit)} or more"
    return f"{b['low']:g} to {fmt_value(b['high'], unit)}"


def render_benchmark(console: Console, result: dict[str, Any]) -> None:
    """Print the distribution, the position of the value and a histogram with a scale."""
    unit = result["unit"]
    console.print(Text(FIELD_LABELS[result["field"]], "bold"))
    console.print(Text(describe_filters(result), "dim"))
    console.print()
    if not result["n_deals"]:
        console.print("No deal passes these filters.")
        return
    quant = {k: fmt_value(round(result[k], 2), unit) for k in QUANTILES}
    for label, text, style in (
        ("Deals", f"{result['n_deals']:,}", "bold"),
        ("Median", quant["median"], "bold"),
        ("Middle half (quartiles)", f"{quant['q25']} to {quant['q75']}", ""),
        ("10th to 90th percentile", f"{quant['p10']} to {quant['p90']}", ""),
    ):
        console.print(Text(f"{label:<26}").append(text, style))
    if "value" in result:
        console.print()
        console.print(Text(position_text(result), "bold red"))
    if "warning" in result:
        console.print(Text(f"Note: {result['warning']}.", "bold"))
    console.print()
    _render_histogram(console, result)
    console.print(Text(f"Unit: {result['unit_of_observation']}.", "dim"))


def _render_histogram(console: Console, result: dict[str, Any]) -> None:
    bins, unit = result["histogram"], result["unit"]
    value = result.get("value")
    labels = [_bin_label(b, unit) for b in bins]
    indent = max(len(s) for s in labels) + 2
    top = max(b["count"] for b in bins)
    step = next(s for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000) if top / s <= 5)
    limit = step * math.ceil(top / step)
    width = min(console.width, 90) - indent - 12
    for label, b in zip(labels, bins, strict=True):
        inside = value is not None and (
            (b["low"] is None or value >= b["low"]) and (b["high"] is None or value < b["high"])
        )
        half = round(2 * width * b["count"] / limit)
        bar = "█" * (half // 2) + "▌" * (half % 2) or ("▏" if b["count"] else "")
        line = Text(f"{label:>{indent - 2}}  ", "bold red" if inside else "", no_wrap=True)
        line.append(bar, "red" if inside else "bright_black")
        line.append(f" {b['count']}")
        if inside and value is not None:
            line.append(f"  ◀ {fmt_value(value, unit)}", "bold red")
        console.print(line)
    rule, text = ["─"] * (width + 1), [" "] * (width + 8)
    for t in range(0, limit + 1, step):
        k = round(width * t / limit)
        rule[k] = "┴"
        tag = str(t)
        start = max(0, k - len(tag) // 2)
        text[start : start + len(tag)] = list(tag)
    pad = " " * indent
    console.print(Text(f"{pad}{''.join(rule)}", "dim", no_wrap=True))
    console.print(Text(f"{pad}{''.join(text).rstrip()} deals", "dim", no_wrap=True))
    console.print()
