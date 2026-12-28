"""Self-contained HTML market-practice report (inline CSS, figures embedded as PNG)."""

from __future__ import annotations

import base64
import html
import sys
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

import pandas as pd
from matplotlib.figure import Figure

from . import __version__
from .analyses import (
    FINANCIAL_SIC,
    NOMINAL_GROWTH_BOUND_PCT,
    UNNAMED,
    bank_disagreement,
    deal_level_rates,
    disclosure_note,
    implied_growth_check,
    market_practice,
    midpoints,
)
from .benchmark import MIN_DEALS, UNIT_OF_OBSERVATION, benchmark
from .dataset import default_data_dir
from .figures import (
    fig_disagreement,
    fig_football,
    fig_implied_growth,
    fig_rates_by_year,
    render_png,
)
from .football import football_field, notes, row_label
from .labels import advisor_label, fmt_range
from .links import filing_url
from .market import load_dgs10
from .query import SECTORS, sector_title

#: seed and draws of scripts/run_analyses.py, so that the intervals equal docs/results.json
RESULTS_SEED, RESULTS_DRAWS = 20261004, 2000
EXAMPLE_DEAL = "0001193125-22-202163"  # Twitter, Inc., proxy of 26 July 2022

CSS = """
:root{color-scheme:light;--ink:#111;--ink2:#3d3d3d;--muted:#6b6b6b;--rule:#d9d9d9}
*{box-sizing:border-box}
body{margin:0;background:#fff;color:var(--ink);font:16px/1.6 "Helvetica Neue",Helvetica,Arial,sans-serif}
.page{max-width:920px;margin:0 auto;padding:64px 40px 80px}
.kicker{font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted)}
h1,h2{font-family:Georgia,"Times New Roman",serif;font-weight:400;letter-spacing:-.01em}
h1{font-size:36px;line-height:1.2;margin:14px 0 16px;max-width:760px}
h2{font-size:25px;line-height:1.3;margin:64px 0 12px;padding-top:20px;border-top:1px solid var(--ink)}
p{margin:0 0 14px;max-width:720px}
.lead{font-size:18px;color:var(--ink2)}
dl{display:grid;grid-template-columns:repeat(4,1fr);column-gap:32px;margin:36px 0 0}
dt{order:2;color:var(--ink2);font-size:13.5px;line-height:1.4}
dd{margin:0;font:400 32px/1.2 Georgia,"Times New Roman",serif}
dl div{display:flex;flex-direction:column;border-top:1px solid var(--rule);padding-top:12px}
figure{margin:24px 0 20px}
figure img{width:100%;height:auto;display:block}
.scroll{overflow-x:auto;margin:20px 0 14px}
table{border-collapse:collapse;width:100%;font-size:14px}
th{text-align:right;font-weight:600;border-bottom:1px solid var(--ink);padding:8px 10px;vertical-align:bottom;line-height:1.35}
td{text-align:right;padding:8px 10px;border-bottom:1px solid var(--rule);font-variant-numeric:tabular-nums;white-space:nowrap}
th:first-child,td:first-child,.text{text-align:left;padding-left:0}
.text{padding-left:10px}
td.wide{white-space:normal;min-width:180px}
a{color:var(--ink);text-underline-offset:3px;text-decoration-color:var(--muted)}
.note{color:var(--muted);font-size:13.5px}
.swipe{display:none}
footer{margin-top:64px;padding-top:16px;border-top:1px solid var(--rule);color:var(--muted);font-size:13px}
@media (max-width:640px){
.page{padding:32px 18px 48px}h1{font-size:28px}h2{font-size:22px;margin-top:48px}
dl{grid-template-columns:repeat(2,1fr);row-gap:24px}dd{font-size:27px}
td,th{padding:7px 8px}figure{overflow-x:auto;margin-top:8px}figure img{width:660px}
.swipe{display:block;margin:20px 0 0;color:var(--muted);font-size:13.5px}
}
@page{size:A4;margin:16mm 17mm}
@media print{
body{font-size:10pt;line-height:1.45}
.page{max-width:none;padding:0}
h1{font-size:23pt;margin:6pt 0 8pt}h2{font-size:15pt;margin:20pt 0 6pt;padding-top:8pt}
.lead{font-size:11pt}p{max-width:none;margin-bottom:7pt}dl{margin-top:14pt}dd{font-size:18pt}dt{font-size:9pt}
h1,h2,h2+p{break-after:avoid}
p{orphans:3;widows:3}
figure{break-inside:avoid;overflow:visible;margin:8pt 0}
figure img{width:auto;max-width:100%;max-height:84mm;margin:0 auto}
.scroll{overflow:visible;margin:8pt 0}
table{font-size:8.5pt;break-inside:avoid}thead{display:table-header-group}tr{break-inside:avoid}td,th{padding:2.6pt 6pt}
.note,footer{font-size:8.5pt}footer{margin-top:16pt;padding-top:6pt;break-inside:avoid}
.swipe{display:none}
}
"""


def _fmt(x: float, nd: int = 1) -> str:
    return "n/a" if x != x else f"{x:.{nd}f}"


def _table(head: Sequence[str], rows: Iterable[Sequence[str]], text: Sequence[int] = ()) -> str:
    """HTML table; cells may contain markup, columns listed in ``text`` are left-aligned."""

    def cells(tag: str, values: Sequence[str]) -> str:
        return "".join(
            f"<{tag}{' class=text' if i in text else ''}>{v}</{tag}>" for i, v in enumerate(values)
        )

    body = "".join(f"<tr>{cells('td', r)}</tr>" for r in rows)
    return (
        f"<div class='scroll'><table><thead><tr>{cells('th', head)}</tr></thead>"
        f"<tbody>{body}</tbody></table></div>"
    )


def _figure(build: Callable[[dict[str, str]], Figure], alt: str) -> str:
    data = base64.b64encode(render_png(build, "light", dpi=200)).decode("ascii")
    return (
        "<p class=swipe>The chart is wider than this screen: swipe it sideways.</p>"
        f"<figure><img alt='{html.escape(alt)}' src='data:image/png;base64,{data}'></figure>"
    )


def _p(text: str, cls: str = "") -> str:
    return f"<p{f' class={cls}' if cls else ''}>{html.escape(text)}</p>"


def _say(text: str) -> None:
    """Progress on standard error, because the intervals take several seconds."""
    print(f"report: {text} ...", file=sys.stderr, flush=True)


def _field_notes(field: dict[str, Any]) -> str:
    """What is not drawn in the football field. The only place where the report asks for it."""
    return " ".join(notes(field))


def _slope_can_be_estimated(rates: pd.DataFrame) -> bool:
    """At least :data:`MIN_DEALS` non-financial deals, and different yields within an industry."""
    industrial = rates[~rates["financial"]]
    within = industrial.groupby("sic2")["y10"].nunique()
    return len(industrial) >= MIN_DEALS and bool((within > 1).any())


def _implied_growth(facts: pd.DataFrame) -> dict[str, Any]:
    exits = (facts["field"] == "exit_multiple") & (facts["analysis"] == "dcf")
    if not (exits & ~facts["advisor"].isin(UNNAMED)).any():
        return {"n_with_disclosed_implied_growth": 0}
    return implied_growth_check(facts)


def advisor_table(facts: pd.DataFrame, top: int = 12) -> pd.DataFrame:
    """Per-advisor summary of target standalone DCFs."""
    dcf = (
        (facts["subject"] == "target")
        & (facts["analysis"] == "dcf")
        & ~facts["sic"].astype(str).str[:2].isin(FINANCIAL_SIC)
    )
    sub = facts[dcf & (facts["field"] == "discount_rate") & ~facts["advisor"].isin(UNNAMED)].copy()
    sub["mid"] = midpoints(sub)
    sub["width"] = sub["high"] - sub["low"]
    growth = facts[dcf & (facts["field"] == "terminal_growth")].copy()
    growth["mid"] = midpoints(growth)
    out = (
        sub.groupby("advisor")
        .agg(
            deals=("deal_id", "nunique"), discount_mid=("mid", "median"), width=("width", "median")
        )
        .join(growth.groupby("advisor")["mid"].median().rename("growth_mid"))
        .sort_values("deals", ascending=False)
        .head(top)
        .reset_index()
    )
    return out


def sector_table(facts: pd.DataFrame) -> list[dict[str, Any]]:
    """Benchmarks by sector: discount rate, terminal growth and EBITDA exit multiple of target DCFs.

    Sectors with fewer than :data:`fairness_ledger.benchmark.MIN_DEALS` deals are left out, and
    so is the group ``financials``, whose parts have rows of their own.
    """
    if not ((facts["analysis"] == "dcf") & (facts["subject"] == "target")).any():
        return []
    rows = []
    for sector in SECTORS:
        rate = benchmark(facts, "discount_rate", sector=sector)
        if sector == "financials" or rate["n_deals"] < MIN_DEALS:
            continue
        rows.append(
            {
                "sector": sector,
                "discount_rate": rate,
                "terminal_growth": benchmark(facts, "terminal_growth", sector=sector),
                "exit_multiple": benchmark(facts, "exit_multiple", sector=sector),
            }
        )
    return sorted(rows, key=lambda r: r["discount_rate"]["median"])


def _example_section(facts: pd.DataFrame, filings: pd.DataFrame, deal_id: str) -> list[str]:
    if not (facts["deal_id"] == deal_id).any():
        return []
    field = football_field(facts, filings, deal_id)
    if not any(r["in_scale"] for r in field["rows"]):
        return []
    filing = filings[filings["accession"] == field["accession"]].iloc[0]
    url = filing_url(filing["cik"], filing["accession"], filing["filename"])
    rows = [
        (
            html.escape(advisor_label(r["advisor"])),
            html.escape(row_label(r)),
            fmt_range(r["low"], r["high"], "usd"),
            f"<a href='{html.escape(r['source_url'])}'>sentence</a>",
        )
        for r in field["rows"]
    ]
    return [
        f"<h2>One deal in detail: {html.escape(field['company'])}</h2>",
        _p(
            "A football field puts every advisor's value per share on one scale. "
            + _field_notes(field)
        ),
        _figure(lambda p: fig_football(field, p), f"Football field of {field['company']}"),
        _table(("Advisor", "Analysis", "Value per share", "Source"), rows, text=(1,)),
        f"<p class=note>Source: <a href='{html.escape(url)}'>Form "
        f"{html.escape(str(field['form']))} filed {html.escape(str(field['filing_date']))}</a>, SEC "
        f"accession no. {html.escape(str(field['accession']))}. Each link opens the "
        "filing at the sentence with the value.</p>",
    ]


def _sector_section(facts: pd.DataFrame) -> list[str]:
    def median(result: dict[str, Any], unit: str, nd: int) -> str:
        if result["n_deals"] < MIN_DEALS:
            return "n/a"
        return f"{result['median']:.{nd}f}{unit} <span class=note>({result['n_deals']})</span>"

    rows = [
        (
            html.escape(sector_title(r["sector"])),
            str(r["discount_rate"]["n_deals"]),
            f"{r['discount_rate']['median']:.1f}%",
            f"{r['discount_rate']['q25']:.1f} to {r['discount_rate']['q75']:.1f}%",
            median(r["terminal_growth"], "%", 1),
            median(r["exit_multiple"], "x", 1),
        )
        for r in sector_table(facts)
    ]
    if not rows:
        return []
    head = (
        "Sector",
        "Deals",
        "Discount rate, median",
        "Middle half",
        "Terminal growth, median (deals)",
        "Exit multiple of EBITDA, median (deals)",
    )
    return [
        "<h2>What is usual, by sector</h2>",
        _p(
            f"Discounted cash flow analyses of the target, all years. Unit: {UNIT_OF_OBSERVATION}. "
            f"Medians over fewer than {MIN_DEALS} deals are not shown. Sectors are fixed ranges of "
            "SIC codes; the command fairness-ledger benchmark --help lists them."
        ),
        _table(head, rows),
    ]


def _year_section(market: dict[str, Any], source: str) -> list[str]:
    by_year = market["_by_year"]
    slope = market["pass_through"]["pooled"]
    lo, hi = slope["ci_95_year_block_bootstrap"]
    title = (
        "Discount rates move with the ten-year Treasury yield, but not one for one"
        if lo > 0 and hi < 1
        else "Discount rate, terminal growth and ten-year Treasury yield by filing year"
    )
    rows = [
        (
            str(int(r["year"])),
            str(int(r["n"])),
            f"{_fmt(r['discount_median'])}%",
            f"{_fmt(r['discount_q25'])} to {_fmt(r['discount_q75'])}%",
            f"{_fmt(r['growth_median'])}%",
            f"{_fmt(r['y10_mean'], 2)}%",
        )
        for r in by_year.to_dict("records")
    ]
    return [
        "<h2>What is usual, by year</h2>",
        _p(
            f"Across {slope['n']:,} non-financial deals, a ten-year Treasury yield that is one "
            f"percentage point higher goes with a discount rate that is "
            f"{slope['slope_pp_per_pp']:.2f} points higher (95% interval {lo:.2f} to {hi:.2f}, "
            "resampling years). This is a description, not a causal estimate."
        ),
        _figure(
            lambda p: fig_rates_by_year(
                by_year,
                p,
                kicker="Market practice over time",
                title=title,
                source=f"{source}\nTen-year Treasury yield on the filing date: FRED, series DGS10.",
            ),
            "Median discount rate, terminal growth and ten-year yield by filing year",
        ),
        _table(
            (
                "Filing year",
                "Deals",
                "Discount rate, median",
                "Middle half",
                "Terminal growth, median",
                "10-year yield, mean",
            ),
            rows,
        ),
    ]


def write_report(
    facts: pd.DataFrame,
    filings: pd.DataFrame,
    out: str | Path = "fairness-ledger-report.html",
    dgs10_path: str | Path | None = None,
    seed: int = RESULTS_SEED,
    example_deal: str = EXAMPLE_DEAL,
) -> Path:
    """Write the report and return its path.

    Sections without enough data are left out, so that the report also works for a selection of
    facts. An empty table of facts raises ``ValueError``.
    """
    if facts.empty or filings.empty:
        raise ValueError("there are no facts to report on")
    path = Path(dgs10_path) if dgs10_path else default_data_dir() / "dgs10.csv"
    yields = load_dgs10(path)
    rates = deal_level_rates(facts, yields)
    market = None
    if _slope_can_be_estimated(rates):
        _say(f"computing intervals from {RESULTS_DRAWS:,} resamples")
        market = market_practice(facts, yields, draws=RESULTS_DRAWS, seed=seed)
    disagreement = bank_disagreement(facts, draws=RESULTS_DRAWS, seed=seed)["discount_rate"]
    implied = _implied_growth(facts)
    first, last = str(filings["file_date"].min())[:4], str(filings["file_date"].max())[:4]
    corpus = f"{filings['accession'].nunique():,} DEFM14A proxies filed {first} to {last}"
    source = f"Source: {corpus} (SEC EDGAR); fairness-ledger {__version__}, automatic extraction."

    figures_kpi = (
        (f"{facts['deal_id'].nunique():,}", "deals with extracted facts"),
        (f"{len(facts):,}", "facts, each with its sentence"),
        (f"{int((~rates['financial']).sum()):,}", "non-financial deals with a DCF of the target"),
        (f"{facts.loc[~facts['advisor'].isin(UNNAMED), 'advisor'].nunique()}", "advisors named"),
    )
    _say("drawing the figures")
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<title>What investment banks disclose about company value</title>",
        f"<style>{CSS}</style></head><body><main class='page'>",
        f"<div class='kicker'>Market practice in U.S. merger proxies, {first} to {last}</div>",
        "<h1>What investment banks disclose about the value of the companies they opine on</h1>",
        _p(
            f"Discount rates, growth rates, multiples and values per share from {corpus}. Every "
            "number in the dataset is tied to the sentence it was read from.",
            "lead",
        ),
        "<dl>"
        + "".join(f"<div><dt>{html.escape(b)}</dt><dd>{a}</dd></div>" for a, b in figures_kpi)
        + "</dl>",
        *_example_section(facts, filings, example_deal),
        *_sector_section(facts),
    ]

    if market is not None:
        parts += _year_section(market, source)
    if disagreement.get("n_pairs"):
        parts += [
            "<h2>How far two banks disagree about one company</h2>",
            _p(
                f"At least two advisors state a discount rate for the target in "
                f"{disagreement['n_deals']} of the deals. Their midpoints differ by {disagreement['median_pp']:.1f} "
                "percentage points at the median."
            ),
            _figure(
                lambda p: fig_disagreement(
                    disagreement["_pairs"],
                    p,
                    kicker="Advisors in the same proxy",
                    title=(
                        "Two banks valuing the same company differ by a median "
                        f"{disagreement['median_pp']:.1f} percentage points in discount rate"
                    ),
                    source=source,
                ),
                "Distribution of the difference between two advisors' discount rates",
            ),
        ]
    if implied["n_with_disclosed_implied_growth"]:
        bound = implied["bounds"][f"{NOMINAL_GROWTH_BOUND_PCT:g}"]
        parts += [
            "<h2>What exit multiples imply about growth</h2>",
            _p(
                f"{implied['n_with_disclosed_implied_growth']} of "
                f"{implied['n_exit_multiple_dcfs']:,} exit-multiple DCFs disclose the perpetual "
                f"growth rate that their multiple implies. {disclosure_note(implied)} The subset "
                "is small and may not be representative."
            ),
            _figure(
                lambda p: fig_implied_growth(
                    implied["_units"],
                    NOMINAL_GROWTH_BOUND_PCT,
                    p,
                    kicker="Exit multiples and perpetual growth",
                    title=(
                        f"{100 * bound['high_end_share']:.0f}% of the disclosed implied growth "
                        f"rates reach more than {NOMINAL_GROWTH_BOUND_PCT:g}% a year"
                    ),
                    source=source,
                ),
                "Cumulative distribution of implied perpetual growth rates",
            ),
        ]
    advisors = advisor_table(facts)
    if not advisors.empty:
        parts += [
            "<h2>The most frequent advisors</h2>",
            _table(
                (
                    "Advisor",
                    "Deals",
                    "Discount rate, median",
                    "Width of the range, median",
                    "Terminal growth, median",
                ),
                [
                    (
                        html.escape(str(r["advisor"])),
                        str(int(r["deals"])),
                        f"{_fmt(r['discount_mid'])}%",
                        f"{_fmt(r['width'])} points",
                        f"{_fmt(r['growth_mid'])}%",
                    )
                    for r in advisors.to_dict("records")
                ],
            ),
            _p(
                "DCFs of non-financial targets, medians over stated ranges. Differences between banks "
                "also reflect the companies and years they worked on.",
                "note",
            ),
        ]
    parts += [
        "<footer>Descriptive research on public filings, not investment advice. Extraction is "
        "automatic: check a value at its source before relying on it. Method, error rates and "
        "data: <a href='https://github.com/Thesimpleex/fairness-ledger'>"
        "github.com/Thesimpleex/fairness-ledger</a>.</footer>",
        "</main></body></html>",
    ]
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(parts), encoding="utf-8")
    return out
