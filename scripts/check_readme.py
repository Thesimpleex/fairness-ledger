"""Check README.md and docs against docs/results.json and against real program output.

python scripts/check_readme.py            report differences, exit code 1 if there are any
python scripts/check_readme.py --write    update numbers and outputs in place

Three rules are enforced:

* every number in a results section (:data:`SECTIONS`) belongs to one of the sentences in
  :data:`CLAIMS`, whose numbers are filled in from ``docs/results.json``;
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
FILES = ("README.md", "docs/findings.md", "docs/usage.md", "docs/data.md")
#: file -> headings whose section may only contain numbers from docs/results.json
SECTIONS = {
    "README.md": ("## Key results",),
    "docs/findings.md": ("# Findings",),
}
CUT = "[...]"

CLAIMS = (
    "{n_filings:,} merger proxies (form DEFM14A) filed {first} to {last}",
    "{n_deals:,} deals and {n_facts:,} facts",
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
    "{implied_n:,} of {implied_total:,} exit-multiple DCFs ({implied_coverage:.1%})",
    "{implied_n:,} of {implied_total:,} exit-multiple DCFs",
    "The reference of {bound:g}% stands for long-run nominal growth",
    "above {bound:g}% a year in {implied_high:.0%} of them",
    "the midpoint in {implied_mid:.0%}",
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
    return {
        "n_filings": corpus["n_filings"],
        "first": corpus["filing_years"][0],
        "last": corpus["filing_years"][1],
        "n_deals": corpus["n_deals"],
        "n_facts": corpus["n_facts"],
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
        "slope_fe": market["pass_through"]["sic2_fixed_effects"]["slope_pp_per_pp"],
        "rate_2021": by_year[2021]["discount_median"],
        "rate_2023": by_year[2023]["discount_median"],
        "growth_slope": market["growth_pass_through"]["slope_pp_per_pp"],
        "growth_deals": market["growth_pass_through"]["n"],
        "implied_n": implied["n_with_disclosed_implied_growth"],
        "implied_total": implied["n_exit_multiple_dcfs"],
        "implied_coverage": implied["coverage"],
        "bound": limit,
        "implied_high": bound["high_end_share"],
        "implied_mid": bound["midpoint_share"],
    }


def claim_pattern(template: str) -> re.Pattern[str]:
    """The sentence of a claim with any number in place of its values."""
    out = []
    for literal, name, spec, _ in string.Formatter().parse(template):
        out.append(r"\s+".join(re.escape(part) for part in re.split(r"\s+", literal)))
        if name:
            percent = "%" if (spec or "").endswith("%") else ""
            out.append(rf"-?(?<![\d.,])\d+(?:,\d{{3}})*(?:\.\d+)?{percent}")
    return re.compile("".join(out))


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
                    edits.append((match.start(), match.end(), wanted))
        rest = re.sub(r"<!-- QUALITY -->.*?<!-- /QUALITY -->", " ", rest, flags=re.S)
        rest = re.sub(r"`[^`]*`|\]\([^)]*\)|<[^>]+>|\(\d{4}\)|^#+ .*$", " ", rest, flags=re.M)
        for line in rest.splitlines():
            if loose := re.findall(r"(?<![\w-])\d[\d,.]*%?", line):
                shown = " ".join(line.replace("\0", "").split())[:90]
                problems.append(
                    f"{heading}: {', '.join(loose)} is not tied to docs/results.json: {shown!r}"
                )
        for first, last, wanted in sorted(edits, reverse=True):
            body = body[:first] + wanted + body[last:]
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
