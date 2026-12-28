# fairness-ledger

Look up what investment banks assumed when they valued a U.S. company for a merger vote: discount rates, growth rates, multiples, values per share and fees, each linked to its sentence in the SEC filing. For valuation professionals, lawyers and researchers who need to know what is usual and where it is stated.

[![CI](https://github.com/Thesimpleex/fairness-ledger/actions/workflows/ci.yml/badge.svg)](https://github.com/Thesimpleex/fairness-ledger/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-111111)
![Licence](https://img.shields.io/badge/licence-MIT-6B6B6B)

## Try it in one minute

```bash
pip install git+https://github.com/Thesimpleex/fairness-ledger
fairness-ledger football twitter
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/football-dark.png">
  <img alt="Terminal output: values per share stated by Goldman Sachs and J.P. Morgan for Twitter as bars, cash offer of $54.20 as a line" src="docs/screenshots/football-light.png" width="820">
</picture>

The data are part of the package; no key or clone is needed. Picture files and the report also need `pip install matplotlib`.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/disagreement-dark.png">
  <img alt="Bar chart: distribution of the difference between two advisors' discount rates for the same company" src="docs/figures/disagreement-light.png">
</picture>

## What you can do with it

- **Check an assumption against comparable deals:** `fairness-ledger benchmark discount_rate --value 9.5 --sector software`
- **Read one deal, bank by bank:** `fairness-ledger show whole foods`
- **Draw its football field** (all value ranges on one scale): `fairness-ledger football twitter --out twitter.svg`
- **Quote a value with sentence and link:** `fairness-ledger cite <fact_id>`
- **Find a deal** by name, symbol or accession number: `fairness-ledger search tiffany`
- **Export:** `fairness-ledger export --field discount_rate --years 2022-2025 --out rates.csv`
- **Write a market-practice report** in HTML: `fairness-ledger report`
- **Work in Python:** `fairness_ledger.load(links=True)` returns a pandas table

Output of every command: [docs/usage.md](docs/usage.md). Columns: [docs/data.md](docs/data.md).

## Key results

The data cover 2,967 merger proxies (form DEFM14A) filed 2012 to 2025: 2,925 deals and 46,045 facts. Shareholders receive the proxy before they vote; it summarises how the banks valued the company.

- **Banks disagree.** The discount rates of two banks valuing the same company in the same proxy differ by 0.68 percentage points at the median; 40% of the pairs differ by 1 point or more (698 pairs in 465 deals).
- **Discount rates follow interest rates, partly.** A ten-year Treasury yield that is one percentage point higher goes with a discount rate that is 0.74 points higher (1,486 non-financial deals).
- **Exit multiples can imply high growth.** Only 118 of 1,801 exit-multiple DCFs (discounted cash flow analyses that end with a multiple) disclose the perpetual growth it implies. The high end is above 4% a year in 47% of them.

Exhibits and variants: [docs/findings.md](docs/findings.md).

## Method

EDGAR full-text search finds the proxies. A rule-based grammar reads ranges and single values and assigns bank, analysis and valued company. A value enters the dataset only if its wording is found at the recorded position; atypical values are flagged, not removed. Details: [docs/methodology.md](docs/methodology.md).

Earlier studies (Kisgen, Qian and Song 2009; Cain and Denis 2013) use private, hand-collected samples; here every number can be traced to its sentence.

## Validation

<!-- QUALITY -->
On 30 filings, annotated from their text without the extractor and frozen by hash before scoring, precision is 99.1% for discount rates, 100% for terminal growth and 100% for exit multiples; recall is 89.0%, 82.8% and 94.6%. Values per share are harder (precision 77.8%). Among correctly read values, the bank is right in 89% and the valued company in 71%. The labels were written once, by the author of the extractor; there is no second annotator.
<!-- /QUALITY -->

Links were tested in Chrome on local copies of the filings: of 150 randomly drawn values, 147 opened at the sentence and 3 at the top of the document.

## Limitations

- Only deals with a merger proxy are covered, not tender offers (SC 14D-9) or private targets.
- Values are missed, and the bank or valued company can be wrong: check the source before relying on a value.
- In deals paid partly in shares, the offer price is only the cash part.
- Comparisons over time mix changes in valuation and in disclosure. All results are descriptive and not investment advice.

## Reproducing

In a clone, `scripts/run_analyses.py` recomputes the results and `scripts/make_figures.py` the exhibits. Rebuilding the dataset: [docs/usage.md](docs/usage.md#rebuild-and-check-the-dataset).

## References

- Cain, M. D. and Denis, D. J. (2013). Information production by investment banks: Evidence from fairness opinions. *Journal of Law and Economics* 56(1), 245-280.
- Kisgen, D. J., Qian, J. and Song, W. (2009). Are fairness opinions fair? The case of mergers and acquisitions. *Journal of Financial Economics* 91(2), 179-207.

Licence: MIT. The repository contains extracted facts and short snippets of SEC filings.
