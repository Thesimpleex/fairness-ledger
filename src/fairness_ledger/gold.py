"""Gold-set labels: format, span location, freezing and evaluation.

A label file ``gold/labels/<accession>.txt`` has one fact per line::

    field|low|high|advisor|analysis|subject|metric|valuation_date|quote[#k]

``quote`` is a verbatim phrase of the filing text (whitespace-insensitive) that contains
the value; ``#k`` selects the k-th occurrence when the phrase repeats. The span of a
label is the location of its quote, so every label is anchored in the document.
Labels are written from the filing text; docs/annotation_guide.md says for which splits and
fields the extractor's output was used as well.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from dataclasses import field as dc_field
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats

from .advisors import same_house

ANALYSIS_CODES = {
    "dcf": "dcf",
    "ddm": "ddm",
    "pvfp": "pv_future_price",
    "nav": "nav",
    "comps": "comps",
    "precedents": "precedents",
    "premiums": "premiums",
    "lbo": "lbo",
    "sotp": "sotp",
    "other": "other",
    "-": "",
}
SUBJECT_CODES = {"T": "target", "A": "acquirer", "P": "pro_forma", "U": "unspecified", "-": ""}
FIELDS = (
    "discount_rate",
    "terminal_growth",
    "exit_multiple",
    "implied_growth",
    "implied_multiple",
    "value_per_share",
    "offer_price",
    "fee_total",
    "fee_opinion",
    "fee_contingent",
)
JOINT = "joint"


@dataclass(frozen=True)
class GoldFact:
    """One annotated fact with the span of its quote."""

    accession: str
    field: str
    low: float
    high: float
    advisor: str
    analysis: str
    subject: str
    metric: str
    valuation_date: str
    quote: str
    span_start: int
    span_end: int


def _quote_regex(quote: str) -> re.Pattern[str]:
    words = quote.split()
    return re.compile(r"\s+".join(re.escape(w) for w in words))


def locate_quote(text: str, quote: str, occurrence: int | None) -> tuple[int, int]:
    """Span of ``quote`` in ``text``; ``occurrence`` is 1-based, ``None`` requires uniqueness."""
    matches = list(_quote_regex(quote).finditer(text))
    if not matches:
        raise ValueError(f"quote not found: {quote!r}")
    if occurrence is None:
        if len(matches) > 1:
            raise ValueError(f"quote is ambiguous ({len(matches)} matches): {quote!r}")
        match = matches[0]
    else:
        if occurrence > len(matches):
            raise ValueError(f"only {len(matches)} matches for {quote!r}, wanted #{occurrence}")
        match = matches[occurrence - 1]
    return match.start(), match.end()


def parse_labels(accession: str, text: str, label_text: str) -> list[GoldFact]:
    """Parse one label file against its document text."""
    facts: list[GoldFact] = []
    for number, raw in enumerate(label_text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("|", 8)
        if len(parts) != 9:
            raise ValueError(f"{accession}:{number}: expected 9 fields, got {len(parts)}")
        field, low, high, advisor, analysis, subject, metric, vdate, quote = parts
        if field not in FIELDS:
            raise ValueError(f"{accession}:{number}: unknown field {field!r}")
        occurrence = None
        match = re.search(r"#(\d+)$", quote)
        if match:
            occurrence = int(match.group(1))
            quote = quote[: match.start()]
        try:
            start, end = locate_quote(text, quote, occurrence)
        except ValueError as exc:
            if field == "offer_price" and "ambiguous" in str(exc):
                start, end = locate_quote(text, quote, 1)
            else:
                raise ValueError(f"{accession}:{number}: {exc}") from exc
        facts.append(
            GoldFact(
                accession=accession,
                field=field,
                low=float(low),
                high=float(high),
                advisor="" if advisor == "-" else advisor,
                analysis=ANALYSIS_CODES[analysis],
                subject=SUBJECT_CODES[subject],
                metric="" if metric == "-" else metric,
                valuation_date="" if vdate == "-" else vdate,
                quote=quote,
                span_start=start,
                span_end=end,
            )
        )
    return facts


def labels_digest(paths: Iterable[Path]) -> str:
    """SHA-256 over the sorted (name, bytes) pairs of the label files.

    Line endings count as ``\\n``, so that a checkout with Windows line endings has the
    same digest.
    """
    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda p: p.name):
        digest.update(path.name.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
        digest.update(b"\0")
    return digest.hexdigest()


# -- evaluation -----------------------------------------------------------------


@dataclass(frozen=True)
class PredictedFact:
    """Minimal view of an extracted fact needed for matching."""

    accession: str
    field: str
    low: float
    high: float
    advisor: str
    analysis: str
    subject: str
    metric: str
    valuation_date: str
    span_start: int
    span_end: int


def _same(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=0.0, abs_tol=1e-9)


def match_facts(
    gold: Sequence[GoldFact], predicted: Sequence[PredictedFact]
) -> tuple[list[tuple[GoldFact, PredictedFact]], list[GoldFact], list[PredictedFact]]:
    """One-to-one matching on field, values and span overlap (offer price: values only)."""
    pairs: list[tuple[GoldFact, PredictedFact]] = []
    used: set[int] = set()
    missed: list[GoldFact] = []
    for g in gold:
        found = None
        for i, p in enumerate(predicted):
            if i in used or p.accession != g.accession or p.field != g.field:
                continue
            if not (_same(p.low, g.low) and _same(p.high, g.high)):
                continue
            if g.field == "offer_price" or (
                p.span_start < g.span_end and g.span_start < p.span_end
            ):
                found = i
                break
        if found is None:
            missed.append(g)
        else:
            used.add(found)
            pairs.append((g, predicted[found]))
    extra = [p for i, p in enumerate(predicted) if i not in used]
    return pairs, missed, extra


@dataclass
class Matching:
    """Result of :func:`match_statements`."""

    pairs: list[tuple[GoldFact, PredictedFact]] = dc_field(default_factory=list)
    missed: list[GoldFact] = dc_field(default_factory=list)
    extra: list[PredictedFact] = dc_field(default_factory=list)
    restated: list[PredictedFact] = dc_field(default_factory=list)


def unique_gold(gold: Sequence[GoldFact]) -> list[GoldFact]:
    """Gold facts with restatements removed: same filing, field, values and attributes."""
    seen: set[tuple[object, ...]] = set()
    out: list[GoldFact] = []
    for g in gold:
        key = (g.accession, g.field, g.low, g.high, g.advisor, g.analysis, g.subject, g.metric)
        if key not in seen:
            seen.add(key)
            out.append(g)
    return out


def _compatible(g: GoldFact, p: PredictedFact) -> bool:
    if p.accession != g.accession or p.field != g.field:
        return False
    if not (_same(p.low, g.low) and _same(p.high, g.high)):
        return False
    stated = g.advisor not in ("", JOINT) and p.advisor not in ("", "unattributed")
    return not stated or same_house(g.advisor, p.advisor)


def match_statements(gold: Sequence[GoldFact], predicted: Sequence[PredictedFact]) -> Matching:
    """Matching in which a fact restated elsewhere in the filing counts once.

    A predicted fact matches a gold fact of the same filing and field if both values are
    equal and, where both name an advisor, the advisor is the same. Each gold fact (after
    :func:`unique_gold`) takes the best remaining candidate: overlapping spans first, then
    the number of equal attributes. Remaining predictions that agree with some gold fact in
    field, values and advisor are ``restated``; all others are ``extra``.
    """
    result = Matching()
    unique = unique_gold(gold)
    by_key: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, p in enumerate(predicted):
        by_key[(p.accession, p.field)].append(i)
    options: list[tuple[int, int, int, int]] = []
    for gi, g in enumerate(unique):
        for pi in by_key[(g.accession, g.field)]:
            p = predicted[pi]
            if _compatible(g, p):
                overlap = int(p.span_start < g.span_end and g.span_start < p.span_end)
                equal = int(p.analysis == g.analysis) + int(p.subject == g.subject)
                options.append((-overlap, -equal, gi, pi))
    gold_used: dict[int, int] = {}
    predicted_used: set[int] = set()
    for _, _, gi, pi in sorted(options):
        if gi not in gold_used and pi not in predicted_used:
            gold_used[gi] = pi
            predicted_used.add(pi)
    explained = {pi for _, _, _, pi in options}
    for gi, g in enumerate(unique):
        if gi in gold_used:
            result.pairs.append((g, predicted[gold_used[gi]]))
        else:
            result.missed.append(g)
    for pi, p in enumerate(predicted):
        if pi not in predicted_used:
            (result.restated if pi in explained else result.extra).append(p)
    return result


def wilson_interval(successes: int, total: int, confidence: float = 0.95) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion (NaN bounds for ``total == 0``)."""
    if total == 0:
        return math.nan, math.nan
    z = float(stats.norm.ppf(0.5 + confidence / 2))
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


@dataclass(frozen=True)
class Score:
    """Precision and recall with Wilson intervals."""

    tp: int
    fp: int
    fn: int

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else math.nan

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else math.nan

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        if math.isnan(p) or math.isnan(r) or p + r == 0:
            return math.nan
        return 2 * p * r / (p + r)

    def to_dict(self) -> dict[str, float | int]:
        p_lo, p_hi = wilson_interval(self.tp, self.tp + self.fp)
        r_lo, r_hi = wilson_interval(self.tp, self.tp + self.fn)
        return {
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": self.precision,
            "precision_lo": p_lo,
            "precision_hi": p_hi,
            "recall": self.recall,
            "recall_lo": r_lo,
            "recall_hi": r_hi,
            "f1": self.f1,
        }


KEY_FIELDS = ("discount_rate", "terminal_growth", "exit_multiple")
ATTRIBUTES = ("advisor", "analysis", "subject", "metric", "valuation_date")


def _attribute_scores(
    pairs: Sequence[tuple[GoldFact, PredictedFact]],
) -> dict[str, dict[str, float | int]]:
    out: dict[str, dict[str, float | int]] = {}
    for attr in ATTRIBUTES:
        correct = total = 0
        for g, p in pairs:
            want, got = getattr(g, attr), getattr(p, attr)
            if not want or (attr == "advisor" and want == JOINT):
                continue
            total += 1
            correct += int(same_house(want, got) if attr == "advisor" else got == want)
        lo, hi = wilson_interval(correct, total)
        out[attr] = {
            "n": total,
            "correct": correct,
            "accuracy": correct / total if total else math.nan,
            "lo": lo,
            "hi": hi,
        }
    return out


def evaluate(
    gold: Sequence[GoldFact],
    predicted: Sequence[PredictedFact],
    group_of: dict[str, dict[str, str]] | None = None,
    strict: bool = False,
) -> dict[str, Any]:
    """Field-level scores overall and by era/advisor groups.

    Parameters
    ----------
    gold, predicted
        Facts of the evaluated filings only.
    group_of
        Mapping ``{"era": {accession: label}, "advisor": {accession: label}}`` used for
        the stratified tables.
    strict
        Use the rule of version 0.1.0 (:func:`match_facts`: one-to-one with overlapping
        spans, every restatement counts) instead of :func:`match_statements`.
    """
    if strict:
        pairs, missed, extra = match_facts(gold, predicted)
        matching = Matching(pairs, missed, extra)
    else:
        matching = match_statements(gold, predicted)
    result: dict[str, Any] = {
        "n_gold": len(matching.pairs) + len(matching.missed),
        "n_predicted": len(predicted),
        "n_restated": len(matching.restated),
    }

    def score(sel: set[str] | None, keep_acc: set[str] | None = None) -> Score:
        def keep(fact: GoldFact | PredictedFact) -> bool:
            return (sel is None or fact.field in sel) and (
                keep_acc is None or fact.accession in keep_acc
            )

        return Score(
            sum(keep(g) for g, _ in matching.pairs),
            sum(keep(p) for p in matching.extra),
            sum(keep(g) for g in matching.missed),
        )

    fields_present = sorted({g.field for g in gold} | {p.field for p in predicted})
    result["by_field"] = {
        f: {**score({f}).to_dict(), "restated": sum(p.field == f for p in matching.restated)}
        for f in fields_present
    }
    result["overall"] = score(None).to_dict()
    result["key_fields"] = score(set(KEY_FIELDS)).to_dict()
    strata: dict[str, dict[str, dict[str, float | int]]] = {}
    for name, mapping in (group_of or {}).items():
        groups: dict[str, set[str]] = defaultdict(set)
        for acc, label in mapping.items():
            groups[label].add(acc)
        strata[name] = {
            label: score(set(KEY_FIELDS), accs).to_dict() for label, accs in sorted(groups.items())
        }
    result["by_group"] = strata
    result["attributes"] = _attribute_scores(matching.pairs)
    result["missed"] = [g.__dict__ for g in matching.missed]
    result["extra"] = [p.__dict__ for p in matching.extra]
    result["_matching"] = matching
    return result


def agreement(first: Sequence[GoldFact], second: Sequence[GoldFact]) -> dict[str, Any]:
    """Agreement of two independent label sets of the same filings.

    ``share`` of a field is the number of facts in both sets divided by the number of facts in
    at least one of them; a fact stated several times in a filing counts once. ``attributes``
    compares the attributes of the facts in both sets, where at least one set states a value.
    """
    a, b = unique_gold(first), unique_gold(second)
    predicted = [
        PredictedFact(
            g.accession,
            g.field,
            g.low,
            g.high,
            g.advisor,
            g.analysis,
            g.subject,
            g.metric,
            g.valuation_date,
            g.span_start,
            g.span_end,
        )
        for g in b
    ]
    position = {id(p): i for i, p in enumerate(predicted)}
    matching = match_statements(a, predicted)
    taken = {position[id(p)] for _, p in matching.pairs}

    def row(field: str | None) -> dict[str, float | int]:
        n_a = sum(field is None or g.field == field for g in a)
        n_b = sum(field is None or g.field == field for g in b)
        both = sum(field is None or g.field == field for g, _ in matching.pairs)
        union = n_a + n_b - both
        share = both / union if union else math.nan
        return {"n_first": n_a, "n_second": n_b, "both": both, "share": share}

    attributes: dict[str, dict[str, float | int]] = {}
    for attr in ATTRIBUTES:
        stated = [
            (getattr(g, attr), getattr(p, attr))
            for g, p in matching.pairs
            if getattr(g, attr) or getattr(p, attr)
        ]
        equal = sum(
            x == y or (attr == "advisor" and bool(x) and bool(y) and same_house(x, y))
            for x, y in stated
        )
        share = equal / len(stated) if stated else math.nan
        attributes[attr] = {"n": len(stated), "equal": equal, "share": share}
    fields = sorted({g.field for g in a} | {g.field for g in b})
    return {
        "n_filings": len({g.accession for g in [*a, *b]}),
        "by_field": {f: row(f) for f in fields},
        "overall": row(None),
        "attributes": attributes,
        "only_first": matching.missed,
        "only_second": [g for i, g in enumerate(b) if i not in taken],
    }


def filing_counts(
    matching: Matching, accessions: Sequence[str], fields: Sequence[str]
) -> dict[str, tuple[int, int, int]]:
    """``{accession: (tp, fp, fn)}`` over the given fields, zeros included."""
    counts = {a: [0, 0, 0] for a in accessions}
    for g, _ in matching.pairs:
        if g.field in fields:
            counts[g.accession][0] += 1
    for p in matching.extra:
        if p.field in fields:
            counts[p.accession][1] += 1
    for g in matching.missed:
        if g.field in fields:
            counts[g.accession][2] += 1
    return {a: (c[0], c[1], c[2]) for a, c in counts.items()}


def bootstrap_scores(
    counts: dict[str, tuple[int, int, int]], draws: int = 2000, seed: int = 0
) -> dict[str, list[float]]:
    """Filing-level bootstrap 95% intervals of precision and recall.

    Filings, not facts, are resampled, because the facts of one filing share its wording
    and are right or wrong together.
    """
    rng = np.random.default_rng(seed)
    table = np.array([counts[k] for k in sorted(counts)], dtype=float)
    idx = rng.integers(0, len(table), size=(draws, len(table)))
    tp, fp, fn = np.moveaxis(table[idx].sum(axis=1), 1, 0)
    out: dict[str, list[float]] = {}
    for name, denominator in (("precision", tp + fp), ("recall", tp + fn)):
        with np.errstate(invalid="ignore", divide="ignore"):
            values = tp / denominator
        values = values[~np.isnan(values)]
        out[name] = (
            [float(np.quantile(values, 0.025)), float(np.quantile(values, 0.975))]
            if len(values)
            else [math.nan, math.nan]
        )
    return out


def bootstrap_precision(
    pairs_by_filing: dict[str, tuple[int, int]], draws: int = 2000, seed: int = 0
) -> tuple[float, float]:
    """Filing-level bootstrap 95% interval of precision from ``{acc: (tp, fp)}``."""
    rng = np.random.default_rng(seed)
    keys = sorted(pairs_by_filing)
    tp = np.array([pairs_by_filing[k][0] for k in keys], dtype=float)
    fp = np.array([pairs_by_filing[k][1] for k in keys], dtype=float)
    idx = rng.integers(0, len(keys), size=(draws, len(keys)))
    t, f = tp[idx].sum(axis=1), fp[idx].sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        prec = t / (t + f)
    prec = prec[~np.isnan(prec)]
    return float(np.quantile(prec, 0.025)), float(np.quantile(prec, 0.975))


def dump_json(obj: object, path: Path) -> None:
    text = json.dumps(obj, indent=2, sort_keys=True, default=float) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
