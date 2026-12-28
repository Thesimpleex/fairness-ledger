from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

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


def test_a_changed_number_is_found_and_only_that_number_is_corrected(numbers):
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    headings = check_readme.SECTIONS["README.md"]
    start, end = check_readme.section(text, headings[0])
    found = 0
    for match in re.finditer(r"(?<![\w,.-])\d+(?:,\d{3})*(?:\.\d+)?", text[start:end]):
        at, stop = start + match.start(), start + match.end()
        wrong = text[:at] + "7" + text[at:]
        corrected, problems = check_readme.check_numbers(wrong, headings, numbers)
        assert problems, f"a change of {text[at:stop]!r} is not noticed"
        found += corrected == text
    assert found >= 14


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
