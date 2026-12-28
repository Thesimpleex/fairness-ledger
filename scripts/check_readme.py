"""Check README.md and docs against docs/results.json and against real program output.

python scripts/check_readme.py            report differences, exit code 1 if there are any
python scripts/check_readme.py --write    update numbers and outputs in place

Three rules are enforced:

* every number in a results section (:data:`SECTIONS`) belongs to one of the sentences in
  :data:`CLAIMS`, whose numbers are filled in from ``docs/results.json``, or to a phrase in
  :data:`FIXED`. Text between ``<!-- history -->`` marks compares with version 0.1.0 and is
  not checked;
* a fenced block that starts with ``$ fairness-ledger ...`` contains what this command prints
  at 80 columns; a line ``[...]`` ends the comparison (output cut for length);
* the column list in ``docs/data.md`` is the one in ``fairness_ledger.dataset.COLUMNS``.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shlex
import string
import sys
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FILES = ("README.md", "docs/findings.md", "docs/methodology.md", "docs/usage.md", "docs/data.md")
#: file -> headings whose section may only contain numbers from docs/results.json
SECTIONS = {
    "README.md": ("## Key results", "## Validation"),
    "docs/findings.md": ("# Findings",),
    "docs/methodology.md": ("### Second holdout",),
}
CUT = "[...]"

CLAIMS = (
    "{n_filings:,} merger proxies (form DEFM14A) filed {first} to {last}",
    "{n_deals:,} deals and {n_facts:,} facts",
    "{n_facts:,} facts from {deals_with_facts:,} of {n_deals:,} deals",
    "differ by {pair_median:.2f} percentage points at the median",
    "{pair_ge1:.0%} of the pairs differ by 1 point or more",
    "{pair_ge2:.0%} by 2 points or more",
    "{pairs:,} pairs in {pair_deals:,} deals",
    "Terminal growth rates differ by {growth_pair_median:.3f} points at the median "
    "({growth_pairs:,} pairs)",
    "If only advisors with a single stated range are compared, the median difference is "
    "{single_median:.2f} points ({single_pairs:,} pairs)",
    "goes with a discount rate that is {slope:.2f} points higher",
    "{slope_deals:,} non-financial deals",
    "95% interval {slope_lo:.2f} to {slope_hi:.2f}",
    "{slope_fe:.2f} within industries",
    "from {rate_2021:.1f}% in 2021 to {rate_2023:.1f}% in 2023",
    "Terminal growth rates do not follow the yield (slope {growth_slope:.2f}, "
    "{growth_deals:,} deals)",
    "for {implied_n:,} of {implied_total:,} extracted exit-multiple DCFs",
    "For {implied_n:,} of {implied_total:,} extracted exit-multiple DCFs ({implied_coverage:.1%})",
    "The reference of {bound:g}% stands for long-run nominal growth",
    "above {bound:g}% a year in {implied_high:.0%} of them",
    "the midpoint in {implied_mid:.0%}",
    "{implied_main:,} of the {implied_n:,} rates are by Goldman Sachs, and "
    "{implied_other:,} are not about the target",
    "R² is {r2:.2f}",
    "explains little of the variation between deals (R² {r2:.2f})",
    "{slope_early:.2f} for proxies filed up to 2021 and {slope_late:.2f} for those filed from 2022",
    # cash offers and ranges
    "in {dcf_inside:.0%} of {dcf_n:,} deals and above it in {dcf_above:.0%}",
    "It is above the range from trading multiples of peers in {comps_above:.0%} of {comps_n:,} "
    "deals",
    "In {dcf_n:,} deals the proxy states a cash offer and a DCF range",
    "inside this range in {dcf_inside:.0%} of the deals, above it in {dcf_above:.0%} and below it "
    "in {dcf_below:.0%}",
    "ranges from precedent transactions are lower ({prec_inside:.0%} inside, {prec_above:.0%} above, {prec_n:,} deals)",
    "ranges from trading multiples of peers lower still ({comps_inside:.0%} inside, {comps_above:.0%} above, {comps_n:,} deals)",
    "At the median the offer is {dcf_mid:.0f}%, {prec_mid:.0f}% and {comps_mid:.0f}% above the "
    "midpoint",
    "in the {all_n:,} deals that state all three types",
    "All {dcf_below_n:,} cases were read",
    # second holdout
    "on {h_filings:,} filings that were not read",
    "The {h_filings:,} filings were not read",
    "Without this filing precision is {part_p:.1%} and recall {part_r:.1%}; for the three key "
    "fields {part_key_p:.1%} and {part_key_r:.1%}",
    "on {h_filings:,} held-out filings",
    "**{p:.1%} of the extracted values are correct, and {r:.1%} of the stated values are found** "
    "({h_labels:,} labelled values)",
    "alone the figures are {key_p:.1%} and {key_r:.1%}",
    "The bank is right for {advisor:.0%} of the matched values, the valued company for "
    "{subject:.0%}",
    "exit multiples ({exit_r:.0%} found)",
    "{both:,} facts are in both sets, {only_a:,} only in the first and {only_b:,} only in the "
    "second: {agree:.1%} of all facts",
    "on the type of analysis in {agree_analysis:.1%}",
    "contingent fees ({cont_both:,} of {cont_any:,} facts in both sets)",
    "All fields: precision {p:.1%} (95% interval {p_lo:.1%} to {p_hi:.1%}), recall {r:.1%} "
    "({r_lo:.1%} to {r_hi:.1%}); {h_labels:,} labels, {tp:,} found, {fp:,} extra, {fn:,} missed",
    "gives {boot_p_lo:.1%} to {boot_p_hi:.1%} and {boot_r_lo:.1%} to {boot_r_hi:.1%}",
    "together: precision {key_p:.1%} ({key_p_lo:.1%} to {key_p_hi:.1%}), recall {key_r:.1%} "
    "({key_r_lo:.1%} to {key_r_hi:.1%})",
    "Values per share: precision {vps_p:.1%}, recall {vps_r:.1%}",
    "advisor {advisor:.1%}, valued company {subject:.1%}, type of analysis {analysis:.1%}",
    "its precision is {old_p:.1%} and its recall {old_r:.1%}",
    "Without them its recall is {old_scope:.1%}, against {new_scope:.1%} for version 0.2.0",
    "The advisor is right in {old_advisor:.1%} instead of {advisor:.1%} of the matched facts and "
    "the valued company in {old_subject:.1%} instead of {subject:.1%}",
    "precision {old_key_p:.1%} then and {key_p:.1%} now, recall {old_key_r:.1%} then and "
    "{key_r:.1%} now",
    "Exit multiples: recall {exit_r:.1%}",
    "none of the {impl_labels:,} labels found, and all {impl_fp:,} extracted values wrong",
    "Contingent fees: {cont_tp:,} of {cont_labels:,} labels found, {cont_fp:,} extra values",
    "of the {vps_fn:,} missed values per share",
    "{pool:,} of the {n_filings:,} filings had been read",
)
#: numbers that are names, settings or quotations and not results
FIXED = (
    r"[Vv]ersion \d\.\d\.\d",
    r"\(seed \d+\), \d+ filings from each",
    r"first 40 drawn filings",
    r"\"[^\"\n]*(?:\n[^\"\n]*)?\"",
    r"for 125 of 128 values from sentences",  # scripts/check_links.py
)


def values(results: dict[str, Any]) -> dict[str, Any]:
    """The numbers that :data:`CLAIMS` refer to."""
    corpus, analyses = results["corpus"], results["analyses"]
    pairs = analyses["bank_disagreement"]
    single = analyses["bank_disagreement_single_range_only"]["discount_rate"]
    market = analyses["market_practice"]
    pooled = market["pass_through"]["pooled"]
    implied = analyses["implied_growth"]
    by_year = {int(r["year"]): r for r in analyses["market_practice_by_year"]}
    limit = analyses["nominal_growth_bound_pct"]
    bound = implied["bounds"][f"{limit:g}"]
    rate, growth = pairs["discount_rate"], pairs["terminal_growth"]
    offers = analyses["offer_vs_ranges"]
    ranges: dict[str, Any] = {"all_n": offers["all_three"]["dcf"]["n_deals"]}
    for name, code in (("dcf", "dcf"), ("prec", "precedents"), ("comps", "comps")):
        block = offers["by_analysis"][code]
        ranges[f"{name}_n"] = block["n_deals"]
        ranges[f"{name}_mid"] = block["median_offer_to_midpoint_pct"]
        ranges[f"{name}_below_n"] = block["below"]["n"]
        for position in ("below", "inside", "above"):
            ranges[f"{name}_{position}"] = block[position]["share"]
    pool = (ROOT / "gold" / "dev_pool.txt").read_text(encoding="utf-8").split()
    return {
        **ranges,
        **holdout_values(results["gold"]),
        "pool": len(pool),
        "n_filings": corpus["n_filings"],
        "first": corpus["filing_years"][0],
        "last": corpus["filing_years"][1],
        "n_deals": corpus["n_deals"],
        "n_facts": corpus["n_facts"],
        "deals_with_facts": corpus["n_deals_with_facts"],
        "pair_median": rate["median_pp"],
        "pair_ge1": rate["share_ge_1pp"],
        "pair_ge2": rate["share_ge_2pp"],
        "pairs": rate["n_pairs"],
        "pair_deals": rate["n_deals"],
        "growth_pair_median": growth["median_pp"],
        "growth_pairs": growth["n_pairs"],
        "single_median": single["median_pp"],
        "single_pairs": single["n_pairs"],
        "slope": pooled["slope_pp_per_pp"],
        "slope_deals": pooled["n"],
        "slope_lo": pooled["ci_95_year_block_bootstrap"][0],
        "slope_hi": pooled["ci_95_year_block_bootstrap"][1],
        "r2": pooled["r_squared"],
        "slope_early": market["pass_through"]["by_period"]["before_2022"]["slope_pp_per_pp"],
        "slope_late": market["pass_through"]["by_period"]["from_2022"]["slope_pp_per_pp"],
        "slope_fe": market["pass_through"]["sic2_fixed_effects"]["slope_pp_per_pp"],
        "rate_2021": by_year[2021]["discount_median"],
        "rate_2023": by_year[2023]["discount_median"],
        "growth_slope": market["growth_pass_through"]["slope_pp_per_pp"],
        "growth_deals": market["growth_pass_through"]["n"],
        "implied_n": implied["n_with_disclosed_implied_growth"],
        "implied_main": implied["covered_by_advisor"]["Goldman Sachs"],
        "implied_other": sum(implied["covered_by_subject"].values())
        - implied["covered_by_subject"]["target"],
        "implied_total": implied["n_exit_multiple_dcfs"],
        "implied_coverage": implied["coverage"],
        "bound": limit,
        "implied_high": bound["high_end_share"],
        "implied_mid": bound["midpoint_share"],
    }


def holdout_values(gold: dict[str, Any]) -> dict[str, Any]:
    """Scores of the second holdout, of version 0.1.0 on it, and agreement of its readers."""
    new, old, readers = (gold[f"holdout2{s}"] for s in ("", "_version_0_1_0", "_agreement"))
    out: dict[str, Any] = {"h_filings": new["n_filings"], "h_labels": new["n_gold"]}
    for prefix, block in (("", new), ("old_", old)):
        out[f"{prefix}p"], out[f"{prefix}r"] = (
            block["overall"][m] for m in ("precision", "recall")
        )
        out[f"{prefix}key_p"], out[f"{prefix}key_r"] = (
            block["key_fields"][m] for m in ("precision", "recall")
        )
        for name in ("advisor", "subject", "analysis"):
            out[f"{prefix}{name}"] = block["attributes"][name]["accuracy"]
    for prefix, block in (("", new["overall"]), ("key_", new["key_fields"])):
        for short, metric in (("p", "precision"), ("r", "recall")):
            for end in ("lo", "hi"):
                out[f"{prefix}{short}_{end}"] = block[f"{metric}_{end}"]
    out |= {k: new["overall"][k] for k in ("tp", "fp", "fn")}
    part = new["without_overlap"]
    for prefix, name in (("part_", "overall"), ("part_key_", "key_fields")):
        out[f"{prefix}p"], out[f"{prefix}r"] = (part[name][m] for m in ("precision", "recall"))
    for short, metric in (("p", "precision"), ("r", "recall")):
        interval = new["overall_filing_bootstrap_95"][metric]
        out[f"boot_{short}_lo"], out[f"boot_{short}_hi"] = interval
    fields = new["by_field"]
    share, implied, fee = (
        fields[f] for f in ("value_per_share", "implied_multiple", "fee_contingent")
    )
    both = readers["by_field"]["fee_contingent"]
    return out | {
        "new_scope": new["scope_of_version_0_1_0"]["recall"],
        "old_scope": old["scope_of_version_0_1_0"]["recall"],
        "exit_r": fields["exit_multiple"]["recall"],
        "vps_p": share["precision"],
        "vps_r": share["recall"],
        "vps_fn": share["fn"],
        "impl_labels": implied["tp"] + implied["fn"],
        "impl_fp": implied["fp"],
        "cont_tp": fee["tp"],
        "cont_labels": fee["tp"] + fee["fn"],
        "cont_fp": fee["fp"],
        "both": readers["overall"]["both"],
        "agree": readers["overall"]["share"],
        "agree_analysis": readers["attributes"]["analysis"]["share"],
        "only_a": readers["n_only_first"],
        "only_b": readers["n_only_second"],
        "cont_both": both["both"],
        "cont_any": both["n_first"] + both["n_second"] - both["both"],
    }


def claim_pattern(template: str) -> re.Pattern[str]:
    """The sentence of a claim with any number, as a group, in place of its values."""
    out = []
    for literal, name, spec, _ in string.Formatter().parse(template):
        out.append(r"\s+".join(re.escape(part) for part in re.split(r"\s+", literal)))
        if name:
            percent = "%" if (spec or "").endswith("%") else ""
            out.append(rf"(-?(?<![\d.,])\d+(?:,\d{{3}})*(?:\.\d+)?{percent})")
    return re.compile("".join(out))


def claim_values(template: str, numbers: dict[str, Any]) -> list[str]:
    """The values of a claim in the order and format of its sentence."""
    fields = string.Formatter().parse(template)
    return [format(numbers[name], spec or "") for _, name, spec, _ in fields if name]


def section(text: str, heading: str) -> tuple[int, int]:
    """Start and end of a section: up to the next heading of its level or the reference list."""
    start = text.index(f"{heading}\n") + len(heading) + 1
    level = len(heading) - len(heading.lstrip("#"))
    following = re.compile(rf"^#{{1,{level}}} ", re.M).search(text, start)
    end = following.start() if following else len(text)
    references = re.compile(r"^## References?$", re.M).search(text, start, end)
    return start, references.start() if references else end


def check_numbers(
    text: str, headings: tuple[str, ...], numbers: dict[str, Any]
) -> tuple[str, list[str]]:
    """Text with corrected claims, and the problems that were found.

    Longer claims are matched first and every passage belongs to one claim only, so that a
    short claim cannot match inside a longer sentence.
    """
    problems: list[str] = []
    for heading in headings:
        start, end = section(text, heading)
        body = rest = text[start:end]
        edits: list[tuple[int, int, str]] = []
        for template in sorted(CLAIMS, key=len, reverse=True):
            wanted = template.format(**numbers)
            for match in list(claim_pattern(template).finditer(rest)):
                rest = rest[: match.start()] + "\0" * len(match.group()) + rest[match.end() :]
                found = " ".join(match.group().split())
                if found != wanted:
                    problems.append(f"{heading}: {found!r} should read {wanted!r}")
                    # only the numbers change, so that the line breaks of the text stay
                    edits += [
                        (*match.span(i), value)
                        for i, value in enumerate(claim_values(template, numbers), 1)
                    ]
        rest = re.sub(r"<!-- history -->.*?<!-- /history -->", " ", rest, flags=re.S)
        rest = re.sub(r'<img[^>]*?alt="([^"]*)"[^>]*>', r"\1", rest)  # texts of pictures count
        for phrase in FIXED:
            rest = re.sub(phrase, " ", rest)
        rest = re.sub(r"`[^`]*`|\]\([^)]*\)|<[^>]+>|\(\d{4}\)|^#+ .*$", " ", rest, flags=re.M)
        for line in rest.splitlines():
            if loose := re.findall(r"(?<![\w-])\d[\d,.]*%?", line):
                shown = " ".join(line.replace("\0", "").split())[:90]
                problems.append(
                    f"{heading}: {', '.join(loose)} is not tied to docs/results.json: {shown!r}"
                )
        for first, last, value in sorted(edits, reverse=True):
            body = body[:first] + value + body[last:]
        text = text[:start] + body + text[end:]
    return text, problems


def run(command: str) -> list[str]:
    """Lines that a ``fairness-ledger`` command prints at 80 columns."""
    from fairness_ledger.cli import main as cli

    os.environ["COLUMNS"] = "80"
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        cli(shlex.split(command)[1:])
    return [line.rstrip() for line in buffer.getvalue().rstrip("\n").split("\n")]


def check_outputs(text: str) -> tuple[str, list[str]]:
    """Text with refreshed command outputs, and the commands whose output differed."""
    problems: list[str] = []

    def refresh(match: re.Match[str]) -> str:
        shown = match["output"].rstrip("\n").split("\n")
        actual = run(match["command"])
        if shown[-1] == CUT:
            actual = [*actual[: len(shown) - 1], CUT]
        if shown != actual:
            problems.append(f"output of `{match['command']}` is out of date")
        return f"```text\n$ {match['command']}\n" + "\n".join(actual) + "\n```"

    pattern = r"```text\n\$ (?P<command>fairness-ledger [^\n]*)\n(?P<output>.*?)```"
    return re.sub(pattern, refresh, text, flags=re.S), problems


def check_columns(text: str) -> tuple[str, list[str]]:
    """Text with the column list of the fact table, and a problem if it had to change."""
    from fairness_ledger.dataset import COLUMNS

    lines = [f"- `{name}`: {' '.join(meaning.split())}" for name, meaning in COLUMNS.items()]
    block = "<!-- columns -->\n" + "\n".join(lines) + "\n<!-- /columns -->"
    new = re.sub(r"<!-- columns -->.*?<!-- /columns -->", lambda _: block, text, flags=re.S)
    return new, ["the column list is out of date"] if new != text else []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", action="store_true", help="update the files in place")
    args = parser.parse_args(argv)
    numbers = values(json.loads((ROOT / "docs" / "results.json").read_text(encoding="utf-8")))
    failed = False
    for name in FILES:
        path = ROOT / name
        old = path.read_text(encoding="utf-8")
        text, problems = check_numbers(old, SECTIONS.get(name, ()), numbers)
        text, outdated = check_outputs(text)
        text, columns = check_columns(text)
        outdated += columns
        for problem in problems + outdated:
            print(f"{name}: {problem}")
        if args.write and text != old:
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"{name}: updated")
            _, problems = check_numbers(text, SECTIONS.get(name, ()), numbers)
            outdated = []
        failed |= bool(problems or outdated)
    print("differences found" if failed else "README and docs agree with the results")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
