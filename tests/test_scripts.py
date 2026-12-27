"""Release comparison and label scripts on small inputs."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fact(accession, low, high, start, **kw):
    row = {
        "accession": accession,
        "deal_id": "d",
        "field": "discount_rate",
        "low": low,
        "high": high,
        "advisor": "Lazard",
        "analysis": "dcf",
        "subject": "target",
        "metric": "",
        "valuation_date": "",
        "span_start": start,
        "span_end": start + 10,
    }
    row.update(kw)
    return row


def test_compare_release_sorts_every_fact_into_one_group():
    old = pd.DataFrame(
        [
            fact("a", 8.0, 9.0, 100),
            fact("a", 8.0, 9.0, 500, subject="acquirer"),
            fact("a", 7.0, 9.0, 900),
            fact("a", 6.0, 9.0, 1300),
        ]
    )
    new = pd.DataFrame(
        [
            fact("a", 8.0, 9.0, 102),
            fact("a", 8.0, 9.0, 500),
            fact("a2", 7.0, 9.0, 40),
            fact("a", 5.0, 9.0, 1300),
        ]
    )
    status, is_new, changed = script("compare_release").compare(old, new)
    assert status.tolist() == ["unchanged", "reattributed", "moved", "gone"]
    assert is_new.tolist() == [False, False, False, True]
    assert changed["subject"] == 1 and sum(changed.values()) == 1


def test_gold_filings_are_drawn_evenly_over_advisors():
    import random

    pick = script("select_gold").pick
    candidates = [
        {"accession": f"{name}{i}", "dominant_advisor": name}
        for name, count in (("A", 9), ("B", 3), ("C", 1))
        for i in range(count)
    ]
    drawn = pick(candidates, 6, random.Random(1))
    names = [d["dominant_advisor"] for d in drawn]
    assert len({d["accession"] for d in drawn}) == 6
    assert (names.count("A"), names.count("B"), names.count("C")) == (3, 2, 1)
