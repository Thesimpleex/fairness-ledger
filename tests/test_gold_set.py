"""Integrity of the committed gold set (offline: the filings themselves are not committed)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from fairness_ledger.evaluation import FROZEN, SPLITS, label_paths, run_split, verify_frozen
from fairness_ledger.gold import ANALYSIS_CODES, FIELDS, SUBJECT_CODES, labels_digest

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / "gold" / "manifest.json").read_text(encoding="utf-8"))


def test_manifest_size_and_split_are_as_documented():
    sizes = {split: len(label_paths(ROOT, split)) for split in SPLITS}
    assert sizes["dev"] == 25 and sizes["dev2"] == 30
    assert sum(sizes.values()) == len(MANIFEST)
    assert len({m["accession"] for m in MANIFEST}) == len(MANIFEST)


def test_every_manifest_entry_has_a_label_file_and_vice_versa():
    files = {p.stem for p in (ROOT / "gold" / "labels").glob("*.txt")}
    assert files == {m["accession"] for m in MANIFEST}


def test_published_labels_of_the_first_holdout_are_kept_unchanged():
    folder = ROOT / "gold" / "holdout_v1"
    paths = sorted((folder / "labels").glob("*.txt"))
    assert len(paths) == 30
    assert (
        labels_digest(paths) == (folder / "holdout.sha256").read_text(encoding="utf-8").split()[0]
    )
    assert {p.stem for p in paths} == {p.stem for p in label_paths(ROOT, "dev2")}


@pytest.mark.parametrize("split", sorted(FROZEN))
def test_frozen_splits_match_their_digest(split):
    if not (ROOT / "gold" / FROZEN[split]).exists():
        pytest.skip(f"{split} is not part of the repository yet")
    assert verify_frozen(ROOT, split)


def frozen_copy(tmp_path):
    (tmp_path / "gold" / "labels").mkdir(parents=True)
    (tmp_path / "gold" / "labels" / "a.txt").write_text("one", encoding="utf-8")
    entry = {"accession": "a", "split": "holdout2"}
    (tmp_path / "gold" / "manifest.json").write_text(json.dumps([entry]), encoding="utf-8")
    return tmp_path / "gold" / "labels" / "a.txt"


def test_a_frozen_split_is_not_scored_without_or_against_its_digest(tmp_path):
    path = frozen_copy(tmp_path)
    assert not verify_frozen(tmp_path)
    (tmp_path / "gold" / FROZEN["holdout2"]).write_text(
        labels_digest([path]) + "  labels", encoding="utf-8"
    )
    assert verify_frozen(tmp_path)
    path.write_text("two", encoding="utf-8")
    assert not verify_frozen(tmp_path)
    with pytest.raises(RuntimeError, match="do not match"):
        run_split(tmp_path, "holdout2")
    with pytest.raises(ValueError, match="unknown split"):
        run_split(tmp_path, "holdout")


def test_label_lines_are_well_formed():
    n = 0
    for path in (ROOT / "gold" / "labels").glob("*.txt"):
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("|", 8)
            assert len(parts) == 9, (path.name, line)
            field, low, high, _advisor, analysis, subject, _metric, vdate, quote = parts
            assert field in FIELDS
            assert float(low) <= float(high)
            assert analysis in ANALYSIS_CODES
            assert subject in SUBJECT_CODES
            assert vdate == "-" or re.fullmatch(r"\d{4}-\d{2}-\d{2}", vdate)
            assert quote.strip()
            n += 1
    assert n > 1000


def test_dev_pool_excludes_holdout():
    pool = set((ROOT / "gold" / "dev_pool.txt").read_text(encoding="utf-8").split())
    frozen = {m["accession"] for m in MANIFEST if m["split"] in FROZEN}
    seen = {m["accession"] for m in MANIFEST if m["split"] not in FROZEN}
    assert seen <= pool and not pool & frozen


def test_filings_read_after_the_freeze_are_not_in_a_holdout():
    read = (ROOT / "gold" / "read_after_freeze.txt").read_text(encoding="utf-8").split()
    frozen = {m["accession"] for m in MANIFEST if m["split"] in FROZEN}
    assert read == sorted(set(read)) and not frozen & set(read)


@pytest.mark.parametrize("name", ["manifest.json", "holdout_v1/audit.md"])
def test_gold_files_exist(name):
    assert (ROOT / "gold" / name).exists()
