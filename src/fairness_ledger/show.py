"""Terminal and JSON views of one deal and of one fact, with links to the filing."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import pandas as pd
from rich import box
from rich.cells import cell_len
from rich.console import Console
from rich.table import Table
from rich.text import Text

from .dataset import CORE_FIELDS
from .football import cash_offer
from .labels import (
    FIELD_LABELS,
    OTHER_NOTE,
    SUBJECT_LABELS,
    advisor_label,
    analysis_label,
    fmt_range,
    fmt_value,
)
from .links import add_links, filing_url
from .lookup import (
    UNNAMED,
    DealMatch,
    company_names,
    deal_name,
    display_name,
    find_deals,
    fold,
)

ROWS = (*CORE_FIELDS, "value_per_share")
FEES = (("fee_total", "total"), ("fee_opinion", "opinion"), ("fee_contingent", "contingent"))
ANALYSIS_ORDER = (
    "dcf",
    "ddm",
    "pv_future_price",
    "nav",
    "comps",
    "precedents",
    "premiums",
    "sotp",
    "lbo",
    "other",
)

__all__ = [
    "cite_fact",
    "deal_to_dict",
    "find_deal",
    "fmt_range",
    "render_citation",
    "render_deal",
    "render_matches",
]


def find_deal(filings: pd.DataFrame, query: str, facts: pd.DataFrame | None = None) -> str | None:
    """Resolve a query to one ``deal_id`` without asking back.

    Ambiguous matches resolve to the deal with the most extracted facts (or the most recent
    filing if no fact table is given). :func:`fairness_ledger.lookup.find_deals` returns all.
    """
    table = facts if facts is not None else pd.DataFrame({"deal_id": [], "advisor": []})
    matches = find_deals(query, table, filings)
    return max(matches, key=lambda m: m.n_facts).deal_id if matches else None


def _ordered(codes: Sequence[str]) -> list[str]:
    position = {code: i for i, code in enumerate(ANALYSIS_ORDER)}
    return sorted(codes, key=lambda c: (position.get(c, len(position)), c))


def _cell(group: pd.DataFrame) -> str:
    """First stated range and the number of further, different ranges: ``7.5–9.5% +2``."""
    distinct = group.sort_values("span_start").drop_duplicates(["low", "high"])
    if distinct.empty:
        return "—"
    first = distinct.iloc[0]
    text = fmt_range(first["low"], first["high"], first["unit"])
    return text if len(distinct) == 1 else f"{text} +{len(distinct) - 1}"


def _sentence(text: str, raw: str, width: int, url: str = "") -> Text:
    """``text`` trimmed at word boundaries to ``width`` characters around the value ``raw``."""
    k = max(text.find(raw), 0)
    start = max(0, min(k - width // 2, len(text) - width))
    end = min(len(text), start + width)
    if start > 0:
        start = min(text.find(" ", start) + 1 or start, k)
    if end < len(text):
        end = max(text.rfind(" ", 0, end), k + len(raw))
    piece = ("… " if start > 0 else "") + text[start:end] + (" …" if end < len(text) else "")
    out = Text(piece, style=f"dim link {url}" if url else "dim")
    needle = piece.find(raw)
    if needle >= 0:
        out.stylize("not dim bold", needle, needle + len(raw))
    return out


def _table(title: str, names: Sequence[str], rows: Sequence[Sequence[str]], width: int) -> Table:
    table = Table(box=box.SIMPLE_HEAD, header_style="bold", pad_edge=False, show_edge=False)
    table.add_column("", no_wrap=True)
    for name in names:
        table.add_column(name, justify="right", no_wrap=True)
    for row in rows:
        table.add_row(*row)
    return table


def _print_block(
    console: Console, title: str, names: Sequence[str], rows: list[tuple[str, list[str]]]
) -> None:
    """Print a titled table; advisors that do not fit side by side continue below."""
    console.print(Text(title, "bold"))
    label = max(len(r[0]) for r in rows)
    widths = [
        max(cell_len(advisor_label(n)), *(cell_len(r[1][i]) for r in rows)) + 3
        for i, n in enumerate(names)
    ]
    start = 0
    while start < len(names):
        stop, used = start + 1, label + widths[start]
        while stop < len(names) and used + widths[stop] <= console.width:
            used += widths[stop]
            stop += 1
        console.print(
            _table(
                title,
                [advisor_label(n) for n in names[start:stop]],
                [(r[0], *r[1][start:stop]) for r in rows],
                console.width,
            )
        )
        start = stop


def render_deal(
    console: Console,
    facts: pd.DataFrame,
    filings: pd.DataFrame,
    deal_id: str,
    width: int | None = None,
) -> None:
    """Print the deal, its fees and every advisor's analyses side by side, with sources.

    ``width`` limits the length of the quoted sentences (default: two lines of the terminal).
    """
    deal_filings = filings[filings["deal_id"] == deal_id].sort_values("file_date")
    sub = add_links(facts[facts["deal_id"] == deal_id], deal_filings)
    quote_width = width or max(60, 2 * console.width - 24)
    _render_head(console, sub, deal_filings)
    for subject, label in SUBJECT_LABELS.items():
        block = sub[(sub["subject"] == subject) & sub["field"].isin(ROWS)]
        core = set(block.loc[block["field"].isin(CORE_FIELDS), "analysis"])
        for analysis in _ordered(list(core)):
            _render_analysis(console, block[block["analysis"] == analysis], label, quote_width)
        rest = block[~block["analysis"].isin(core)]
        if not rest.empty:
            _render_values(console, rest, label, quote_width)
    if ((sub["field"] == "value_per_share") & (sub["analysis"] == "other")).any():
        console.print(Text(f"* Other analysis: {OTHER_NOTE}. Read the sentence.", "dim"))
    console.print(
        Text("+n: further ranges of the same analysis. All values with sources: --json", "dim")
    )


def _names(block: pd.DataFrame) -> list[str]:
    return sorted(block["advisor"].unique(), key=lambda a: (a in UNNAMED, a))


def _mark(field: str, analysis: str) -> str:
    """Asterisk for values per share whose analysis is often no valuation."""
    return " *" if field == "value_per_share" and analysis == "other" else ""


def _render_analysis(console: Console, block: pd.DataFrame, subject: str, width: int) -> None:
    names = _names(block)
    rows = [
        (
            FIELD_LABELS[field] + _mark(field, str(block["analysis"].iloc[0])),
            [_cell(block[(block["field"] == field) & (block["advisor"] == n)]) for n in names],
        )
        for field in ROWS
        if (block["field"] == field).any()
    ]
    title = f"{subject} · {analysis_label(str(block['analysis'].iloc[0])).lower()}"
    _print_block(console, title, names, rows)
    for name in names:
        mine = block[block["advisor"] == name]
        rate = mine[mine["field"] == "discount_rate"]
        _print_source(console, name, (mine if rate.empty else rate), width)
    console.print()


def _render_values(console: Console, block: pd.DataFrame, subject: str, width: int) -> None:
    names = _names(block)
    rows = [
        (
            analysis_label(code) + _mark("value_per_share", code),
            [_cell(block[(block["analysis"] == code) & (block["advisor"] == n)]) for n in names],
        )
        for code in _ordered(list(block["analysis"].unique()))
    ]
    _print_block(console, f"{subject} · value per share, other analyses", names, rows)
    for name in names:
        _print_source(console, name, block[block["advisor"] == name], width)
    console.print()


def _print_source(console: Console, name: str, rows: pd.DataFrame, width: int) -> None:
    row = rows.sort_values("span_start").iloc[0]
    line = Text(f"{advisor_label(name)}: ", "dim")
    line.append_text(
        _sentence(str(row["snippet"]), str(row["raw_low"]), width, str(row["source_url"]))
    )
    for part in line.wrap(console, max(20, console.width - 4)):
        part.rstrip()
        console.print(Text("  ").append_text(part))
    console.print(Text(f"    {row['fact_id']}", "dim", no_wrap=True, overflow="ignore"))


def _render_head(console: Console, sub: pd.DataFrame, deal_filings: pd.DataFrame) -> None:
    heads = [group.iloc[-1] for _, group in deal_filings.groupby("cik", sort=False)]
    title = Text()
    for i, head in enumerate(heads):
        title.append(" / " if i else "", "bold").append(display_name(str(head["company"])), "bold")
        symbol = str(head.get("symbol") or "")
        if symbol and symbol != "nan":
            title.append(f" ({symbol})", "not bold")
    console.print(title)
    if len(heads) > 1:
        console.print(Text("Joint proxy filed by both companies, counted as one deal", "dim"))
    for head in heads:
        present = str(head["current_name"])
        if present and present != "nan" and fold(present) != fold(str(head["company"])):
            console.print(Text(f"Present name in the SEC record: {display_name(present)}", "dim"))
    advisors = sorted(set(sub["advisor"]) - UNNAMED)
    console.print(Text(f"Advisors: {', '.join(advisors) or 'none identified'}"))
    offer = cash_offer(sub)
    if offer is not None:
        price = f"{fmt_value(offer['value'], 'usd')} per share"
        if offer["earlier_proxy"]:
            price = f"none in the current proxy; {price} in the proxy filed {offer['filing_date']}"
        elif offer["earlier_values"]:
            earlier = ", ".join(fmt_value(v, "usd") for v in offer["earlier_values"])
            price += f" (earlier proxy: {earlier})"
        console.print(Text(f"Cash offer: {price}"))
    for line in _fee_lines(sub):
        console.print(Text(line))
    for _, filing in deal_filings.iterrows():
        n = int((sub["accession"] == filing["accession"]).sum())
        count = f"{n} facts" if n or len(deal_filings) == 1 else "no facts of its own"
        console.print(
            Text(f"{filing['form']} filed {filing['file_date']}, {count}: ", "dim").append(
                filing_url(filing["cik"], filing["accession"], filing["filename"])
            ),
            soft_wrap=True,
        )
    console.print()


def _fee_lines(sub: pd.DataFrame) -> list[str]:
    """One line per advisor with every distinct amount the filing states."""
    fees = sub[sub["field"].isin([f for f, _ in FEES])].sort_values(["filing_date", "span_start"])
    lines = []
    for advisor in _names(fees):
        group = fees[fees["advisor"] == advisor]
        parts = []
        for field, label in FEES:
            amounts = dict.fromkeys(group.loc[group["field"] == field, "low"])
            if amounts:
                parts.append(f"{label} {', '.join(fmt_value(a, 'usd_million') for a in amounts)}")
        lines.append(f"Fee {advisor_label(advisor)}: {'; '.join(parts)}")
    return lines


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return list(json.loads(frame.to_json(orient="records", force_ascii=False)))


def deal_to_dict(facts: pd.DataFrame, filings: pd.DataFrame, deal_id: str) -> dict[str, Any]:
    """Everything known about a deal as plain data: filings, cash offer and all facts."""
    deal_filings = filings[filings["deal_id"] == deal_id].sort_values("file_date")
    sub = add_links(facts[facts["deal_id"] == deal_id], deal_filings)
    records = _records(deal_filings)
    for record in records:
        record["url"] = filing_url(record["cik"], record["accession"], record["filename"])
    return {
        "deal_id": deal_id,
        "company": deal_name(deal_filings),
        "companies": company_names(deal_filings),
        "advisors": sorted(set(sub["advisor"]) - UNNAMED),
        "offer": cash_offer(sub),
        "filings": records,
        "facts": _records(sub),
    }


def render_matches(console: Console, matches: Sequence[DealMatch], limit: int = 25) -> None:
    """List deals, newest first: date, company, symbol, advisors, number of facts, accession."""
    grid = Table.grid(padding=(0, 2), expand=False)
    grid.add_column(no_wrap=True)
    grid.add_column()
    grid.add_column(justify="right", no_wrap=True)
    shown = matches[:limit] if limit else matches
    for m in shown:
        name = Text(display_name(m.company), "bold")
        ticker = m.symbol or m.tickers
        if ticker:
            name.append(f" ({ticker})", "not bold")
        if fold(m.present_name) != fold(m.company) and m.present_name:
            name.append(f", now {display_name(m.present_name)}", "not bold dim")
        for other in m.joint_with:
            name.append(" / ", "not bold").append(other, "bold")
        advisors = ", ".join(m.advisors) or "no advisor identified"
        name.append(f"\n{m.deal_id}  {advisors}", "not bold dim")
        grid.add_row(m.filing_date, name, f"{m.n_facts} fact{'' if m.n_facts == 1 else 's'}")
    console.print(grid)
    if len(shown) < len(matches):
        console.print(
            Text(f"… and {len(matches) - len(shown)} older deals (--limit 0 lists all)", "dim")
        )


def cite_fact(facts: pd.DataFrame, filings: pd.DataFrame, fact_id: str) -> dict[str, Any]:
    """One fact with its sentence, filing, link and a citation line."""
    from . import __version__

    rows = facts[facts["fact_id"] == fact_id.strip()]
    if rows.empty:
        raise KeyError(fact_id)
    row = add_links(rows, filings).iloc[0]
    filing = filings[filings["accession"] == row["accession"]].iloc[0]
    record = _records(rows)[0]
    value = fmt_range(record["low"], record["high"], record["unit"])
    what = FIELD_LABELS[record["field"]].lower()
    house = "" if record["advisor"] in UNNAMED else f" ({record['advisor']})"
    company = display_name(record["company"])
    url = filing_url(filing["cik"], filing["accession"], filing["filename"])
    citation = (
        f"{company}, definitive proxy statement (Form {filing['form']}), filed "
        f"{record['filing_date']}, SEC accession no. {record['accession']}, {url}; "
        f"{what} {value}{house}, extracted with fairness-ledger {__version__}."
    )
    return {
        **record,
        "value": value,
        "form": str(filing["form"]),
        "filing_url": url,
        "source_url": str(row["source_url"]),
        "citation": citation,
    }


def render_citation(console: Console, fact: dict[str, Any]) -> None:
    """Print a cited fact: value, who, sentence, link, citation line."""
    console.print(Text(f"{FIELD_LABELS[fact['field']]}  {fact['value']}", "bold"))
    details = [display_name(fact["company"]), advisor_label(fact["advisor"])]
    if fact["analysis"]:
        details += [SUBJECT_LABELS[fact["subject"]], analysis_label(fact["analysis"]).lower()]
    if fact["metric"]:
        details.append(f"metric: {fact['metric']}")
    if fact["valuation_date"]:
        details.append(f"valuation date: {fact['valuation_date']}")
    console.print(Text(" · ".join(details)))
    if fact["flags"]:
        console.print(Text(f"Consistency flags: {fact['flags']}", "dim"))
    console.print()
    sentence = _sentence(fact["snippet"], fact["raw_low"], len(fact["snippet"]))
    sentence.stylize("not dim")
    table = fact.get("layout") == "table"
    console.print(Text(f"{'Table row' if table else 'Sentence'} in the filing", "dim"))
    console.print(sentence)
    console.print()
    at_text = "#" in fact["source_url"]
    place = "at the table row" if table else "at the sentence"
    console.print(
        Text(f"Open {place if at_text else 'the filing (the link leads to its top)'}", "dim")
    )
    console.print(Text(fact["source_url"]), soft_wrap=True)
    console.print()
    console.print(Text("Citation", "dim"))
    console.print(Text(fact["citation"]), soft_wrap=True)
