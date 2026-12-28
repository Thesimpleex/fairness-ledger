from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

from fairness_ledger import load
from fairness_ledger.cli import main as cli

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_readme", ROOT / "scripts" / "check_readme.py")
check_readme = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_readme)


@pytest.fixture(scope="module")
def numbers():
    return check_readme.values(
        json.loads((ROOT / "docs" / "results.json").read_text(encoding="utf-8"))
    )


def test_readme_and_docs_agree_with_results_and_program(capsys):
    assert check_readme.main([]) == 0, capsys.readouterr().out


@pytest.mark.parametrize("name", list(check_readme.SECTIONS))
def test_a_changed_number_is_found_and_only_that_number_is_corrected(name, numbers):
    text = (ROOT / name).read_text(encoding="utf-8")
    not_checked = [
        r"<!-- history -->.*?<!-- /history -->",
        r"`[^`]*`|\]\([^)]*\)|\(\d{4}\)|<source[^>]*>",
        *check_readme.FIXED,
    ]
    skipped = [m.span() for p in not_checked for m in re.finditer(p, text, re.S)]
    corrected = checked = 0
    for heading in check_readme.SECTIONS[name]:
        start, end = check_readme.section(text, heading)
        for match in re.finditer(r"(?<![\w,.-])\d+(?:,\d{3})*(?:\.\d+)?", text[start:end]):
            at, stop = start + match.start(), start + match.end()
            if any(a <= at < b for a, b in skipped):
                continue
            wrong = text[:at] + "7" + text[at:]
            new, problems = check_readme.check_numbers(wrong, (heading,), numbers)
            assert problems, f"a change of {text[at:stop]!r} is not noticed"
            checked += 1
            corrected += new == text
    assert checked >= 25
    assert corrected >= 0.8 * checked  # the rest are numbers inside the wording of a claim


def test_a_number_without_a_claim_is_reported(numbers):
    text = "## Key results\n\nThe dataset has 12 colours.\n"
    _, problems = check_readme.check_numbers(text, ("## Key results",), numbers)
    assert len(problems) == 1
    assert "12" in problems[0]


def test_short_claims_do_not_match_inside_longer_sentences(numbers):
    sentence = "(526 pairs in 356 deals)"
    wanted = f"({numbers['pairs']:,} pairs in {numbers['pair_deals']:,} deals)"
    text, _ = check_readme.check_numbers(
        f"## Key results\n{sentence}\n", ("## Key results",), numbers
    )
    assert text == f"## Key results\n{wanted}\n"


def test_relative_links_and_pictures_exist():
    for name in check_readme.FILES:
        page = ROOT / name
        text = page.read_text(encoding="utf-8")
        targets = re.findall(r"\]\(([^)#\s]+)", text) + re.findall(r'src(?:set)?="([^"]+)"', text)
        for target in targets:
            if not target.startswith("http"):
                assert (page.parent / target).exists(), f"{name}: {target}"
        assert not re.search(r"^\s*>", text, re.M), f"{name}: block quote"


def _json_of(capsys, *command):
    assert cli([*command, "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def test_documented_json_names_are_the_names_in_the_output(capsys):
    text = (ROOT / "docs" / "usage.md").read_text(encoding="utf-8")
    start, end = check_readme.section(text, "## JSON output")
    documented = {}
    for line in text[start:end].splitlines():
        if line.startswith("- "):
            head, names = line[2:].split(": ", 1)
            documented[head.split(" (")[0].split(",")[0]] = re.findall(r"`(\w+)`", names)
    football = _json_of(capsys, "football", "twitter")
    benchmark = _json_of(capsys, "benchmark", "discount_rate")
    placed = _json_of(capsys, "benchmark", "discount_rate", "--value", "9.5")
    assert documented == {
        "`search`": list(_json_of(capsys, "search", "tiffany")[0]),
        "`football`": list(football),
        "`offer` in `football`": list(football["offer"]),
        "each of `rows` in `football`": list(football["rows"][0]),
        "`benchmark`": list(benchmark),
        "`benchmark` with `--value` adds": [name for name in placed if name not in benchmark],
    }


def test_the_fact_cited_in_the_readme_exists():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    cited = re.findall(r"fairness-ledger cite ([\d-]+:\w+:\d+)`", text)
    assert cited and set(cited) <= set(load()["fact_id"])
