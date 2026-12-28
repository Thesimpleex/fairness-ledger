# fairness-ledger

Look up what investment banks assumed when they valued a U.S. company for a merger vote: discount rates, growth rates, multiples, values per share and fees, each with its sentence and a link to the SEC filing. For valuation professionals, lawyers and researchers who need to know what is usual and where it is stated.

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

The data come with the package. Picture files and the report also need `pip install matplotlib`.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/disagreement-dark.png">
  <img alt="Bar chart: distribution of the difference between two advisors' discount rates for the same company" src="docs/figures/disagreement-light.png">
</picture>

## What you can do with it

- **Check an assumption against comparable deals:** `fairness-ledger benchmark discount_rate --value 9.5 --sector software`
- **Read one deal, bank by bank:** `fairness-ledger show whole foods`
- **Draw its football field** (all value ranges on one scale): `fairness-ledger football twitter --out twitter.svg`
- **Quote a value with sentence and link:** `fairness-ledger cite 0001193125-22-202163:discount_rate:410123`
- **Find a deal** by name, symbol or accession number: `fairness-ledger search tiffany`
- **Export:** `fairness-ledger export --field discount_rate --years 2022-2025 --out rates.csv`
- **Write a market-practice report** in HTML: `fairness-ledger report`
- **Work in Python:** `fairness_ledger.load(links=True)` returns a pandas table

Output of every command: [docs/usage.md](docs/usage.md). Columns: [docs/data.md](docs/data.md).

## Key results

The data cover 2,967 merger proxies (form DEFM14A) filed 2012 to 2025, with 43,080 facts from 2,544 of 2,849 deals. Shareholders receive the proxy before they vote; it summarises how the banks valued the company.

- **Banks disagree.** The discount rates of two banks valuing the same company in the same proxy differ by 0.65 percentage points at the median; 39% of the pairs differ by 1 point or more (637 pairs in 439 deals).
- **Cash offers sit high in the banks' ranges.** The offer lies inside the range of the discounted cash flow analyses (DCF) in 70% of 818 deals and above it in 28%. It is above the range from trading multiples of peers in 61% of 689 deals.
- **Discount rates follow interest rates, partly.** A ten-year Treasury yield that is one percentage point higher goes with a discount rate that is 0.71 points higher (95% interval 0.41 to 0.93; 1,481 non-financial deals). The yield explains little of the variation between deals (R² 0.03).
- **Exit multiples can imply high growth.** An implied perpetual growth rate was found for 114 of 1,704 extracted exit-multiple DCFs; the extraction misses some. The high end is above 4% a year in 46% of them. 70 of the 114 rates are by Goldman Sachs, and 39 are not about the target.

Exhibits, variants and literature: [docs/findings.md](docs/findings.md).

## Method

EDGAR full-text search finds the proxies. A rule-based grammar reads ranges and single values and assigns bank, analysis and valued company. A value enters the dataset only if its wording is found at the recorded position; atypical values are flagged. Errors found later are corrected in a [visible list](data/corrections.csv): an automated reader checked each entry against the filing, no person did. The 40 filings of the validation are left out. Details: [docs/methodology.md](docs/methodology.md).

## Validation

Version 0.2.0 was scored once, on 40 filings that were not read during development: **94.5% of the extracted values are correct, and 86.9% of the stated values are found** (496 labelled values). For discount rates, growth rates and exit multiples alone the figures are 93.1% and 81.8%. The bank is right for 98% of the matched values, the valued company for 90%. Weak spots are exit multiples (62% found), fees and tables with an unusual layout.

Two automated readers, independent of each other and of the extractor, labelled each filing from its text; a third automated reader decided the differences against the filing and the written rulings. No person annotated the filings. The score belongs to the extraction before the corrections, and no filing of the holdout was corrected. Details, causes of the errors and one partial overlap with development: [docs/methodology.md](docs/methodology.md#second-holdout).

In a test with local copies in Chrome, the link opened at the sentence for 125 of 128 values from sentences. Most table values open at the top of the filing.

## Limitations

- Only deals with a merger proxy are covered, not tender offers (SC 14D-9) or private targets.
- Values are missed, and the bank or valued company can be wrong: check the source before relying on a value. Errors in the valued company cluster by deal, because target and acquirer are then exchanged throughout.
- Negative values per share are not read.
- The offer price is given only for deals paid entirely in cash.
- Comparisons over time mix changes in valuation and in disclosure. All results are descriptive and not investment advice.

## Reproducing

Results, exhibits and dataset can be rebuilt in a clone: [docs/usage.md](docs/usage.md#rebuild-and-check-the-dataset).

Licence: MIT. The repository contains extracted facts and short snippets of SEC filings.
