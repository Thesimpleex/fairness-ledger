"""Readable labels for the codes of the fact table, used by every view."""

from __future__ import annotations

FIELD_LABELS = {
    "discount_rate": "Discount rate",
    "terminal_growth": "Terminal growth",
    "exit_multiple": "Exit multiple",
    "implied_growth": "Implied perpetual growth",
    "implied_multiple": "Implied exit multiple",
    "value_per_share": "Value per share",
    "offer_price": "Cash offer per share",
    "fee_total": "Advisory fee, total",
    "fee_opinion": "Advisory fee, opinion",
    "fee_contingent": "Advisory fee, contingent",
}
ANALYSIS_LABELS = {
    "dcf": "Discounted cash flow",
    "ddm": "Dividend discount",
    "pv_future_price": "Discounted future share price",
    "nav": "Net asset value",
    "comps": "Trading multiples of peers",
    "precedents": "Precedent transactions",
    "premiums": "Premiums paid",
    "lbo": "Leveraged buyout",
    "sotp": "Sum of the parts",
    "other": "Other analysis",
}
#: why values per share of the type ``other`` are set apart in every view
OTHER_NOTE = "often no valuation, for example an assumed takeover price"
SUBJECT_LABELS = {
    "target": "Target standalone",
    "acquirer": "Acquirer standalone",
    "pro_forma": "Pro forma combined",
    "unspecified": "Subject not stated",
}
ADVISOR_LABELS = {"unattributed": "Advisor not identified", "joint": "Several advisors jointly"}


def analysis_label(code: str) -> str:
    return ANALYSIS_LABELS.get(code, code.replace("_", " ") or "Analysis not stated")


def advisor_label(name: str) -> str:
    return ADVISOR_LABELS.get(name, name)


def fmt_value(value: float, unit: str) -> str:
    """One value with its unit: ``9.5%``, ``11.5x``, ``$54.20`` or ``$80.0m``."""
    if unit == "usd":
        return f"${value:,.2f}"
    if unit == "usd_million":
        return f"${value:,.1f}m"
    return f"{value:g}" + {"pct": "%", "x": "x"}.get(unit, "")


def fmt_range(low: float, high: float, unit: str) -> str:
    """Compact range such as ``7.5–9.5%``, ``9.5–11.5x`` or ``$21.00–$31.00``."""
    if low == high:
        return fmt_value(low, unit)
    if unit in ("usd", "usd_million"):
        return f"{fmt_value(low, unit)}–{fmt_value(high, unit)}"
    return f"{low:g}–{fmt_value(high, unit)}"
