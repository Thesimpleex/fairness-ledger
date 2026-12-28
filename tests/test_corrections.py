"""The list of corrections: applied after the extraction, only where it fits, and visible."""

from __future__ import annotations

import gzip
import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from conftest import excerpt_html
from fairness_ledger import load
from fairness_ledger.catalog import write_catalog
from fairness_ledger.cli import main
from fairness_ledger.corrections import (
    FIELDS,
    REMOVED_FILE,
    CorrectionError,
    apply_corrections,
    extracted_field,
    read_corrections,
    stated,
)
from fairness_ledger.dataset import COLUMNS, build_dataset, correct
from fairness_ledger.deals import Deal, Filing
from fairness_ledger.verify import verify_dataset

ROOT = Path(__file__).parents[1]
LIST = ROOT / "data" / "corrections.csv"
ACCESSION = "0000000001-20-000001"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    raw = tmp_path_factory.mktemp("raw")
    path = raw / "filings" / ACCESSION / "p.htm.gz"
    path.parent.mkdir(parents=True)
    path.write_bytes(gzip.compress(excerpt_html("goldman_altra").encode()))
    filing = Filing(ACCESSION, "p.htm", "DEFM14A", "2020-03-01", "1", "Altra", sic="3560")
    frame, _ = build_dataset([Deal(ACCESSION, [filing])], raw, workers=1)
    return raw, frame


def entries(*rows: tuple[str, str, str, str]) -> pd.DataFrame:
    return pd.DataFrame([(*row, "read in the filing") for row in rows], columns=FIELDS)


def test_an_attribute_is_changed_and_the_extracted_value_kept(built):
    _, frame = built
    rates = frame[frame["advisor"] == "Goldman Sachs"]
    first, second = rates["fact_id"].iloc[:2]
    old = rates["subject"].iloc[0]
    fixed, removed = correct(
        frame,
        entries((first, "subject", old, "acquirer"), (first, "advisor", "Goldman Sachs", "Citi")),
    )
    row = fixed.set_index("fact_id").loc[first]
    assert (row["subject"], row["advisor"]) == ("acquirer", "Citi")
    assert row["corrected"] == f"subject={old};advisor=Goldman Sachs"
    assert fixed.set_index("fact_id").loc[second, "corrected"] == ""
    assert removed.empty and len(fixed) == len(frame)
    assert list(fixed.columns) == list(COLUMNS)
    assert frame["corrected"].eq("").all()  # the input is not changed


def test_a_fact_is_removed_and_listed_with_the_reason(built):
    _, frame = built
    gone = frame.iloc[1]
    value = stated(gone["low"], gone["high"])
    fixed, removed = correct(frame, entries((gone["fact_id"], "remove", value, "")))
    assert gone["fact_id"] not in set(fixed["fact_id"])
    assert len(fixed) == len(frame) - 1
    assert list(removed["fact_id"]) == [gone["fact_id"]]
    assert list(removed["reason"]) == ["read in the filing"]


@pytest.mark.parametrize(
    ("attribute", "old", "message"),
    [
        ("subject", "somebody", "subject should be 'somebody'"),
        ("remove", "1 to 2", "remove should be '1 to 2'"),
    ],
)
def test_the_build_stops_if_the_old_value_does_not_fit(built, attribute, old, message):
    _, frame = built
    new = "" if attribute == "remove" else "target"
    with pytest.raises(CorrectionError, match=message):
        correct(frame, entries((frame["fact_id"].iloc[0], attribute, old, new)))


def test_an_unknown_fact_stops_the_build_unless_its_filing_was_not_processed(built):
    _, frame = built
    listed = entries(("0000000009-20-000001:discount_rate:1", "subject", "target", "acquirer"))
    with pytest.raises(CorrectionError, match="no such fact"):
        apply_corrections(frame, listed)
    fixed, _ = apply_corrections(frame, listed, filings={ACCESSION})
    assert len(fixed) == len(frame)


@pytest.mark.parametrize(("years", "code"), [(range(2012, 2026), 2), (range(2020, 2026), 0)])
def test_extract_stops_on_an_unknown_filing_in_a_build_of_all_years(
    built, tmp_path, capsys, years, code
):
    raw, _ = built
    deals = [
        Deal(f"0-{y}", [Filing(f"0-{y}", "p.htm", "DEFM14A", f"{y}-03-01", str(y), "Altra")])
        for y in years
    ]
    for deal in deals:
        shutil.copytree(raw / "filings" / ACCESSION, tmp_path / "filings" / deal.deal_id)
    write_catalog(deals, tmp_path / "filings.csv")
    listed = entries(("0009999999-99-000001:discount_rate:1", "subject", "target", "acquirer"))
    listed.to_csv(tmp_path / "list.csv", index=False)
    argv = ["extract", "--catalog", str(tmp_path / "filings.csv"), "--raw-dir", str(tmp_path)]
    argv += ["--out", str(tmp_path / "out"), "--corrections", str(tmp_path / "list.csv")]
    assert main([*argv, "--workers", "1"]) == code
    out, err = capsys.readouterr()
    assert ("0009999999-99-000001:discount_rate:1: no such fact" in err) == (code == 2)
    assert ("1 corrections of filings outside the catalog skipped" in out) == (code == 0)


def test_a_corrected_field_still_passes_the_check_of_the_span(built):
    raw, frame = built
    rate = frame[frame["field"] == "discount_rate"].iloc[0]
    fixed, _ = correct(frame, entries((rate["fact_id"], "field", "discount_rate", "fee_total")))
    row = fixed.set_index("fact_id").loc[rate["fact_id"]]
    assert (row["field"], row["tier"], row["corrected"]) == (
        "fee_total",
        "auxiliary",
        "field=discount_rate",
    )
    assert verify_dataset(fixed, raw).ok
    assert extracted_field("fee_total", row["corrected"]) == "discount_rate"
    assert extracted_field("fee_total", "") == "fee_total"


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (("a:f:1", "low", "1", "2", "why"), "unknown attribute low"),
        (("a:f:1", "subject", "target", "acquirer", " "), "no reason"),
        (("a:f:1", "subject", "target", "target", "why"), "without effect"),
        (("a:f:1", "remove", "1", "2", "why"), "new value for a removed fact"),
        (("a:f:1", "subject", "acquirer", "targget", "why"), "a:f:1: unknown subject 'targget'"),
        (("a:f:1", "advisor", "Lazard", "Goldmann Sachs", "why"), "unknown advisor"),
        (("a:f:1", "analysis", "dcf", "", "why"), "unknown analysis"),
    ],
)
def test_faulty_lists_are_rejected(tmp_path, row, message):
    path = tmp_path / "corrections.csv"
    pd.DataFrame([row], columns=FIELDS).to_csv(path, index=False)
    with pytest.raises(CorrectionError, match=message):
        read_corrections(path)


def test_the_published_list_is_applied_to_the_released_data():
    listed, facts = read_corrections(LIST), load().set_index("fact_id")
    gone = listed[listed["attribute"] == "remove"]
    assert not set(gone["fact_id"]) & set(facts.index)
    removed = pd.read_csv(ROOT / "data" / "release" / REMOVED_FILE)
    assert set(removed["fact_id"]) == set(gone["fact_id"])
    changed = listed[listed["attribute"] != "remove"]
    present = changed[changed["fact_id"].isin(facts.index)]
    for row in present.itertuples():
        assert str(facts.at[row.fact_id, row.attribute]) == row.new
        assert f"{row.attribute}={row.old}" in facts.at[row.fact_id, "corrected"].split(";")
    assert set(facts.index[facts["corrected"] != ""]) == set(present["fact_id"])


def test_no_fact_of_the_second_holdout_is_corrected():
    manifest = json.loads((ROOT / "gold" / "manifest.json").read_text(encoding="utf-8"))
    holdout = {e["accession"] for e in manifest if e["split"] == "holdout2"}
    filings = load(kind="filings")
    deals = set(filings.loc[filings["accession"].isin(holdout), "deal_id"])
    untouched = set(filings.loc[filings["deal_id"].isin(deals), "accession"])
    corrected = set(read_corrections(LIST)["fact_id"].str.split(":").str[0])
    assert not corrected & untouched
    assert corrected <= set(filings["accession"])


def test_the_counts_in_the_documents_are_those_of_the_list():
    listed = read_corrections(LIST)
    kinds = listed["attribute"].value_counts()
    facts, filings = listed["fact_id"].nunique(), listed["fact_id"].str.split(":").str[0].nunique()
    method = " ".join((ROOT / "docs" / "methodology.md").read_text(encoding="utf-8").split())
    assert (
        f"The list has {len(listed)} entries for {facts} facts in {filings} filings: "
        f"{kinds['subject']} change the valued company, {kinds['analysis']} the type of analysis, "
        f"{kinds['field']} the field, {kinds['advisor']} the advisor and {kinds['metric']} the "
        f"metric, and {kinds['remove']} facts are removed."
    ) in method
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"{len(listed)} entries for {facts} facts" in changelog
    released = load()
    doubtful = released[released["flags"].str.contains("subject_doubtful")]
    marked = f"{len(doubtful)} facts in {doubtful['deal_id'].nunique()} deals"
    assert f"The flag still marks {marked}" in method
