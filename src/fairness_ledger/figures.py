"""Exhibit builders (matplotlib). Each takes computed data and a palette and only draws.

Every builder returns a finished exhibit: kicker, the finding as a sentence, a unit line,
the plot and a source line, in the house style of :mod:`fairness_ledger.viz`.
"""

from __future__ import annotations

import io
import textwrap
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import matplotlib as mpl
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

mpl.use("Agg")
import matplotlib.pyplot as plt

from .football import notes
from .labels import ANALYSIS_LABELS, FIELD_LABELS, advisor_label, fmt_range, fmt_value
from .viz import end_label, exhibit, style, wrap_title

FIGSIZE = (8.0, 5.0)


def fig_football(
    field: dict[str, Any],
    p: dict[str, str],
    *,
    kicker: str | None = None,
    title: str | None = None,
    source: str | None = None,
) -> Figure:
    """Football field of one deal from :func:`fairness_ledger.football.football_field`."""
    rows = [r for r in field["rows"] if r["in_scale"]]
    lines: list[tuple[str, dict[str, Any] | None]] = []
    for r in rows:
        name = advisor_label(r["advisor"])
        if not lines or all(name != text for text, row in lines if row is None):
            lines.append((name, None))
        lines.append((r["label"], r))
    messages = notes(field, options=False)
    offer = field["offer"]
    if title is None and offer and offer["drawn"]:
        title = f"{field['company']}: {messages[0][0].lower()}{messages[0][1:].rstrip('.')}"
    elif title is None:
        houses = len({r["advisor"] for r in rows})
        who = "one advisor" if houses == 1 else f"{houses} advisors"
        title = f"{field['company']}: values per share stated by {who}"
    source = source or (
        f"Source: Form {field['form']} filed {field['filing_date']}, SEC accession no. "
        f"{field['accession']}; fairness-ledger (automatic extraction)."
    )
    extra = messages[1:] if offer and offer["drawn"] else messages  # the first is the title
    source_lines = [w for s in (source, *extra) for w in textwrap.wrap(s, 128)]
    n_title = len(wrap_title(title))
    height = 2.35 + 0.30 * n_title + 0.29 * len(lines) + 0.16 * (len(source_lines) - 1)
    fig, ax = plt.subplots(figsize=(8.0, height))
    a, b = field["ticks"][0], field["ticks"][-1]
    for k, (text, row) in enumerate(lines):
        y = -float(k)
        if row is None:
            ax.annotate(
                text,
                (0, y - 0.05),
                xycoords=("axes fraction", "data"),
                xytext=(-190, 0),
                textcoords="offset points",
                va="center",
                color=p["ink"],
                fontsize=9.5,
                fontweight="bold",
                annotation_clip=False,
            )
            continue
        ax.annotate(
            textwrap.shorten(text, 44, placeholder=" …"),
            (0, y),
            xycoords=("axes fraction", "data"),
            xytext=(-190, 0),
            textcoords="offset points",
            va="center",
            color=p["ink_secondary"],
            fontsize=9,
            annotation_clip=False,
        )
        ax.barh(y, row["high"] - row["low"], left=row["low"], height=0.56, color=p["context"])
        ax.annotate(
            fmt_range(row["low"], row["high"], "usd"),
            (1, y),
            xycoords=("axes fraction", "data"),
            xytext=(98, 0),
            textcoords="offset points",
            ha="right",
            va="center",
            color=p["ink_secondary"],
            fontsize=9,
            annotation_clip=False,
        )
    if offer and offer["drawn"]:
        ax.axvline(offer["value"], color=p["accent"], lw=1.6, zorder=4)
        ax.annotate(
            f"Cash offer {fmt_value(offer['value'], 'usd')}",
            (offer["value"], 1),
            xycoords=("data", "axes fraction"),
            xytext=(0, 4),
            textcoords="offset points",
            ha="center",
            va="bottom",
            color=p["accent"],
            fontsize=9.5,
            fontweight="bold",
            annotation_clip=False,
        )
    ax.set_xlim(a, b)
    ax.set_ylim(-len(lines) + 0.35, 0.55)
    ax.set_yticks([])
    digits = 0 if all(float(t).is_integer() for t in field["ticks"]) else 2
    ax.set_xticks(field["ticks"])
    ax.set_xticklabels([f"${t:,.{digits}f}" for t in field["ticks"]])
    ax.grid(axis="x", color=p["grid"])
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Implied value per share, US dollars")
    exhibit(
        fig,
        p,
        kicker=kicker or f"Football field · {field['form']} filed {field['filing_date']}",
        title=title,
        subtitle="Ranges of value per share by advisor and analysis, as stated in the proxy",
        source="\n".join(source_lines),
        left_in=2.95,
        right_in=1.68,
    )
    return fig


def save_football(field: dict[str, Any], out: str | Path, theme: str = "light") -> Path:
    """Write the football field of a deal to an SVG, PNG or PDF file."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with style(theme) as p:
        fig = fig_football(field, p)
        fig.savefig(out)
        plt.close(fig)
    return out


def fig_rates_by_year(
    by_year: pd.DataFrame, p: dict[str, str], *, kicker: str, title: str, source: str
) -> Figure:
    """Deal-median discount rate and terminal growth by filing year next to the 10-year yield."""
    fig, ax = plt.subplots(figsize=FIGSIZE)
    years = by_year["year"].to_numpy()
    ax.fill_between(
        years,
        by_year["discount_q25"],
        by_year["discount_q75"],
        color=p["context"],
        alpha=0.3,
        lw=0,
        zorder=1,
    )
    ax.plot(years, by_year["y10_mean"], color=p["ink_secondary"], lw=1.4, zorder=3)
    ax.plot(years, by_year["discount_median"], color=p["accent"], lw=2.4, zorder=4)
    grown = by_year[by_year["growth_n"] >= 3]
    ax.plot(grown["year"], grown["growth_median"], color=p["context_strong"], lw=1.4, zorder=3)
    last, growth = by_year.iloc[-1], grown.iloc[-1]
    end_label(
        ax,
        last["year"],
        last["discount_median"],
        f"Discount rate {last['discount_median']:.1f}",
        p["accent"],
        bold=True,
    )
    apart = 0.45 if last["y10_mean"] >= growth["growth_median"] else -0.45
    shift = apart if abs(last["y10_mean"] - growth["growth_median"]) < 1.0 else 0.0
    end_label(
        ax,
        last["year"],
        last["y10_mean"] + shift,
        f"10-year yield {last['y10_mean']:.1f}",
        p["ink_secondary"],
    )
    end_label(
        ax,
        growth["year"],
        growth["growth_median"] - shift,
        f"Terminal growth {growth['growth_median']:.1f}",
        p["context_strong"],
    )
    top = int(max(14.0, float(by_year["discount_q75"].max()) + 1.0))
    top += top % 2
    ax.set_ylim(0, top)
    ax.set_xlim(years.min() - 0.3, years.max() + 0.3)
    ax.set_xticks(years)
    ax.set_yticks(list(range(0, top + 1, 2)))
    ax.set_ylabel("% per year")
    ax.set_xlabel("Filing year of the proxy")
    exhibit(
        fig,
        p,
        kicker=kicker,
        title=title,
        subtitle="Medians over deals (one midpoint per deal, target DCF); band: middle half of the deals",
        source=source,
        right_in=1.45,
    )
    return fig


def fig_disagreement(
    pairs: pd.DataFrame,
    p: dict[str, str],
    *,
    kicker: str,
    title: str,
    source: str,
    highlight: float = 1.0,
) -> Figure:
    """Histogram of absolute differences between two advisors' discount-rate midpoints."""
    fig, ax = plt.subplots(figsize=FIGSIZE)
    d = pairs["abs_diff"].to_numpy(dtype=float)
    top, step = 5.0, 0.5
    edges = np.arange(0.0, top + step, step)
    counts, _ = np.histogram(np.clip(d, 0, top - 1e-9), bins=edges)
    shares = 100.0 * counts / len(d)
    left = edges[:-1]
    colours = [p["accent"] if x >= highlight else p["context"] for x in left]
    ax.bar(left + step / 2, shares, width=0.92 * step, color=colours, zorder=3)
    for x, s in zip(left, shares, strict=True):
        ax.annotate(
            f"{s:.0f}" if s >= 0.95 else f"{s:.1f}",
            (x + step / 2, s),
            xytext=(0, 3),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=9,
            color=p["ink_secondary"],
            bbox={"boxstyle": "square,pad=0.12", "fc": p["surface"], "ec": "none"},
        )
    ceiling = 10 * float(np.ceil((shares.max() * 1.08) / 10))
    share = 100.0 * float((d >= highlight).mean())
    ax.text(
        highlight + 0.04,
        0.62 * ceiling,
        f"{share:.0f}% of pairs differ by {highlight:g} point or more",
        color=p["accent"],
        fontsize=10.5,
        fontweight="bold",
        va="bottom",
        bbox={"boxstyle": "square,pad=0.15", "fc": p["surface"], "ec": "none"},
    )
    ax.set_xlim(0, top)
    ax.set_xticks(np.arange(0, top + 0.1, 1.0))
    ax.set_xticklabels([f"{t:g}" for t in np.arange(0, top, 1.0)] + ["more"])
    ax.set_xlabel("Absolute difference of the two discount-rate midpoints, percentage points")
    ax.set_ylim(0, ceiling)
    ax.set_yticks(np.arange(0, ceiling + 1, 10))
    ax.set_ylabel("Share of advisor pairs, %")
    exhibit(
        fig,
        p,
        kicker=kicker,
        title=title,
        subtitle="Pairs of advisors that value the same company in the same proxy (discounted cash flow)",
        source=source,
        right_in=0.45,
    )
    return fig


def fig_implied_growth(
    units: pd.DataFrame,
    bound: float,
    p: dict[str, str],
    *,
    kicker: str,
    title: str,
    source: str,
) -> Figure:
    """Empirical distribution of the disclosed implied perpetuity growth (high end)."""
    values = np.sort(units.loc[units["covered"], "implied_high"].to_numpy(dtype=float))
    fig, ax = plt.subplots(figsize=FIGSIZE)
    y = 100.0 * np.arange(1, len(values) + 1) / len(values)
    lo = min(-2.0, 2 * float(np.floor(values.min() / 2)))
    hi = max(10.0, 2 * float(np.ceil(values.max() / 2)))
    ax.step(np.r_[lo, values, hi], np.r_[0, y, 100], where="post", color=p["ink_secondary"], lw=1.8)
    below = 100.0 * float((values <= bound).mean())
    ax.plot([bound, bound], [0, below], color=p["context_strong"], lw=1.2, zorder=3)
    ax.plot([bound, bound], [below, 100], color=p["accent"], lw=2.6, zorder=3)
    box = {"boxstyle": "square,pad=0.15", "fc": p["surface"], "ec": "none"}
    ax.text(
        bound - 0.2,
        (below + 100) / 2,
        f"{100 - below:.0f}% imply more\nthan {bound:g}% a year",
        ha="right",
        va="center",
        color=p["accent"],
        fontsize=10.5,
        fontweight="bold",
        bbox=box,
    )
    ax.text(
        bound + 0.2,
        below / 4,
        f"{below:.0f}% imply {bound:g}% or less",
        ha="left",
        va="center",
        color=p["ink_secondary"],
        fontsize=10,
        bbox=box,
    )
    ax.set_xlim(lo, hi)
    ax.set_xticks(np.arange(lo, hi + 0.1, 2))
    ax.set_ylim(0, 100)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_ylabel("Cumulative share of analyses, %")
    ax.set_xlabel("Implied perpetual growth, high end of the disclosed range, % per year")
    exhibit(
        fig,
        p,
        kicker=kicker,
        title=title,
        subtitle=f"The {len(values)} exit-multiple DCFs that disclose the growth rate their multiple implies",
        source=source,
        right_in=0.45,
    )
    return fig


GOLD_FIELDS = (
    "discount_rate",
    "terminal_growth",
    "exit_multiple",
    "implied_growth",
    "value_per_share",
    "offer_price",
    "fee_total",
)


def fig_offer_vs_ranges(
    deals: pd.DataFrame,
    p: dict[str, str],
    *,
    kicker: str,
    title: str,
    source: str,
) -> Figure:
    """Cash offers against the advisors' ranges, one row per type of analysis.

    ``deals`` is the table of :func:`fairness_ledger.analyses.offer_positions`. Left: share of
    deals with the offer below, inside or above the range. Right: offer relative to the
    midpoint of the range (10th to 90th percentile, quartiles and median over deals).
    """
    fig, (left, right) = plt.subplots(1, 2, figsize=(8.0, 5.6), sharey=True)
    codes = [c for c in ("dcf", "precedents", "comps") if (deals["analysis"] == c).any()]
    rows = np.arange(len(codes))[::-1].astype(float)
    colours = {"below": p["ink"], "inside": p["context"], "above": p["accent"]}
    labels = []
    for y, code in zip(rows, codes, strict=True):
        sub = deals[deals["analysis"] == code]
        labels.append(f"{ANALYSIS_LABELS[code]}\n{len(sub):,} deals")
        start = 0.0
        for position, colour in colours.items():
            share = 100.0 * float((sub["position"] == position).mean())
            left.barh(y, share, left=start, height=0.40, color=colour, zorder=3)
            if position == "below":
                left.text(
                    0, y - 0.25, f"{share:.0f}% below", va="top", fontsize=8.5, color=p["muted"]
                )
            else:
                left.text(
                    start + share / 2,
                    y,
                    f"{share:.0f}",
                    ha="center",
                    va="center",
                    fontsize=9.5,
                    fontweight="bold",
                    color=p["surface"] if position == "above" else p["ink"],
                    zorder=4,
                )
            if y == rows[0] and position != "below":
                left.text(
                    start + share / 2,
                    y + 0.27,
                    position.capitalize(),
                    ha="center",
                    fontsize=9.5,
                    fontweight="bold",
                    color=colour if position == "above" else p["ink_secondary"],
                )
            start += share
        q = np.percentile(100.0 * sub["to_midpoint"], [10, 25, 50, 75, 90])
        right.barh(y, q[4] - q[0], left=q[0], height=0.40, color=p["context"], alpha=0.4, zorder=2)
        right.barh(y, q[3] - q[1], left=q[1], height=0.40, color=p["context"], zorder=3)
        right.plot([q[2]] * 2, [y - 0.20, y + 0.20], color=p["accent"], lw=2.4, zorder=4)
        right.annotate(
            f"{q[2]:+.0f}%",
            (q[4], y),
            xytext=(6, 0),
            textcoords="offset points",
            va="center",
            fontsize=10,
            fontweight="bold",
            color=p["accent"],
            bbox={"boxstyle": "square,pad=0.15", "fc": p["surface"], "ec": "none"},
        )
        if y == rows[0]:
            right.annotate(
                "Median",
                (q[4], y),
                xytext=(6, 13),
                textcoords="offset points",
                fontsize=9.5,
                fontweight="bold",
                color=p["accent"],
            )
    left.set_xlim(0, 100)
    left.set_xticks([0, 25, 50, 75, 100])
    left.set_xlabel("Share of deals, %")
    left.set_yticks(rows)
    left.set_yticklabels(labels, color=p["ink_secondary"])
    left.set_ylim(-0.55, len(codes) - 0.45)
    right.axvline(0, color=p["ink"], lw=0.8, zorder=1)
    right.set_xlim(-32, 88)
    right.set_xticks([-25, 0, 25, 50, 75])
    right.set_xticklabels(["−25", "0", "+25", "+50", "+75"])
    right.set_xlabel("Offer relative to the midpoint of the range, %")
    for ax in (left, right):
        ax.grid(axis="x", color=p["grid"])
        ax.grid(axis="y", visible=False)
    exhibit(
        fig,
        p,
        kicker=kicker,
        title=title,
        subtitle="Left: offer below, inside or above the range. Right: quartiles (dark), 10th to 90th percentile (light)",
        source=source,
        left_in=2.15,
        right_in=0.4,
    )
    fig.subplots_adjust(wspace=0.16)
    return fig


def fig_gold_scores(
    reference: dict[str, Any],
    holdout: dict[str, Any],
    p: dict[str, str],
    *,
    kicker: str,
    title: str,
    source: str,
    fields: Sequence[str] = GOLD_FIELDS,
    subtitle: str = "Red: holdout filings. Grey: reference. Thin line: 95% Wilson interval",
) -> Figure:
    """Precision and recall by field: ``holdout`` (red) above ``reference`` (grey).

    The number of labelled values stands behind the name of each field.
    """
    fig, axes = plt.subplots(1, 2, figsize=(8.0, 2.7 + 0.42 * len(fields)), sharey=True)
    y = np.arange(len(fields))[::-1].astype(float)
    parts = ((0.19, holdout, p["accent"]), (-0.19, reference, p["context"]))
    for ax, metric, name in zip(
        axes, ("precision", "recall"), ("Precision", "Recall"), strict=True
    ):
        for offset, res, colour in parts:
            for yi, name_ in zip(y, fields, strict=True):
                s = res["by_field"].get(name_)
                if s is None or s[metric] is None or s[metric] != s[metric]:
                    continue
                v, lo, hi = (100 * s[k] for k in (metric, f"{metric}_lo", f"{metric}_hi"))
                ax.barh(yi + offset, v, height=0.34, color=colour, zorder=2)
                ax.plot([lo, hi], [yi + offset] * 2, color=p["ink"], lw=1.0, zorder=4)
                ax.text(
                    102.5,
                    yi + offset - 0.02,
                    f"{v:.0f}",
                    va="center",
                    fontsize=8.5,
                    color=colour if colour == p["accent"] else p["muted"],
                    clip_on=False,
                )
        ax.set_xlim(0, 100)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.set_ylim(-0.6, len(fields) - 0.4)
        ax.set_xlabel(f"{name}, %")
        ax.grid(axis="x", color=p["grid"])
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(y)
    counts = [holdout["by_field"].get(f, {}) for f in fields]
    axes[0].set_yticklabels(
        [
            f"{FIELD_LABELS[f]} ({c['tp'] + c['fn']})" if "tp" in c else FIELD_LABELS[f]
            for f, c in zip(fields, counts, strict=True)
        ],
        color=p["ink_secondary"],
    )
    exhibit(
        fig,
        p,
        kicker=kicker,
        title=title,
        subtitle=subtitle,
        source=source,
        right_in=0.55,
        left_in=2.2,
    )
    fig.subplots_adjust(wspace=0.2)
    return fig


def render_png(
    build: Callable[[dict[str, str]], Figure], theme: str = "light", dpi: int = 160
) -> bytes:
    """Render ``build(palette)`` to PNG bytes in one theme (used by the HTML report)."""
    buffer = io.BytesIO()
    with style(theme) as p:
        fig = build(p)
        fig.savefig(buffer, format="png", dpi=dpi)
        plt.close(fig)
    return buffer.getvalue()
