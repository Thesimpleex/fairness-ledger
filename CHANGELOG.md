# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.2.0] - Unreleased

### Added

Data

- Values per share of all valuation analyses (trading multiples, precedent transactions, premiums, leveraged buyout, sum of the parts), from sentences and tables; column `layout`. The dataset grows from 29,242 to 42,988 facts.
- `symbol` in the filing catalog: the trading symbol at the time of the filing, with its sentence.
- Soft flags `wide_range`, `far_from_offer` and `subject_doubtful`.
- A list of corrections, `data/corrections.csv`: 1204 entries for 1198 facts. An automated reader checked each entry against the filing; no person checked the list. `extract` applies it after the extraction and stops if a fact, an old value or a new value does not fit; `--no-corrections` leaves it out. The column `corrected` names the extracted values, `data/release/removed_facts.csv` lists the 340 facts that are removed. The filings of the second holdout are not corrected.
- Column `current`: whether the current proxy of the deal contains the statement or only an earlier one.
- Analysis of cash offers against the advisors' value ranges.
- A second holdout of 40 filings that were not read during development (one partial overlap is described in `docs/methodology.md`). Two automated readers, independent of each other and of the extractor, labelled each filing from its text; a third automated reader decided the differences. No person annotated the filings. The readers' own labels, the rulings, the output of version 0.1.0 on the same filings and an audit of every error are in `gold/holdout2`.

Program

- The dataset is part of the installed package. `load()` looks at the path it is given, `$FAIRNESS_LEDGER_DATA`, `data/release/` of a clone of this project and the packaged copy, in this order.
- Links to the filing: `load(links=True)`, the column `source_url` in exports and JSON, and clickable sentences in `show`. For values from sentences the link opens the filing at the sentence.
- `search`: deals by former or present company name, trading symbol or accession number; a joint proxy is found under both companies.
- `football`: the values per share of a deal on one dollar scale with the cash offer, in the terminal or as SVG, PNG or PDF. Values of the type `other` are left out and counted, because many are no valuation; `--all` includes them.
- `benchmark`: median, quartiles and histogram of an assumption over deals, and the percentile of a given value, with filters for years, sector, SIC code, advisor, analysis and valued company.
- `export`: the same filters, written as CSV, Parquet or JSON.
- `cite`: value, sentence, filing, link and a reference for one fact.
- `--json` for `search`, `show`, `football`, `benchmark` and `cite`.

Documents and checks

- `docs/usage.md`, `docs/data.md` and `docs/findings.md`.
- `scripts/check_readme.py` compares numbers and outputs in the documents with the results and the program, `scripts/check_links.py` tests source links in Chrome, `scripts/compare_release.py` compares two releases, `scripts/agreement.py` two sets of labels; `scripts/freeze_split.py` replaces `freeze_holdout.py`.
- Continuous integration checks types, tests the built wheel outside the repository and runs on Windows.

### Changed

- Evaluation: a fact restated in a filing counts once. The rule of version 0.1.0 is reported next to it (`strict`). The first holdout is a development split now (`dev2`); its published scores and labels are kept in `gold/holdout_v1`. `evaluate` takes `dev`, `dev2` or `holdout2`.
- Values per share are read from opinion sections only, no longer from the background section.
- `show` stops with exit code 2 and lists the candidates if several deals match a query. Before, it showed one of them without notice. `--latest` and `--year` select a deal.
- Errors are one line on standard error. Exit code 2 stands for invalid input, 1 for no match. A closed pipe (`export --out - | head`) and Ctrl-C end a command without a message, with the codes 141 and 130.
- `fetch` and `extract` do not replace a catalog or dataset that covers more, unless `--force` is given.
- `report` shows an example deal with links and benchmarks by sector and year.
- Exhibits state their unit on every axis; decorative callouts are removed, and with them `fairness_ledger.viz.callout`.
- `fetch` stops with status and reason at an HTTP error that does not pass, asks for a contact in `SEC_USER_AGENT`, and reports company records that could not be loaded.
- SciPy is no longer needed for installation.
- The README is shorter; the exhibits and secondary results are in `docs/findings.md`.

### Corrected

Accuracy

- Version 0.1.0 published a precision of 99.1% for discount rates, 100% for terminal growth and 100% for exit multiples, and a recall of 89.0%, 82.8% and 94.6%, measured on a holdout whose labels were written in the course of developing the extractor. On the second holdout, with labels independent of the extractor, the three fields together reach 94.4% precision and 80.4% recall with version 0.1.0 and 93.1% and 81.8% with version 0.2.0. The new figures are lower and are the ones to use.
- Over all fields, version 0.2.0 reaches 94.5% precision and 86.9% recall, against 90.4% and 49.4% for version 0.1.0 on the same filings. Without the values per share that version 0.1.0 did not read by definition, its recall is 72.5%, against 85.1%. The valued company is right in 90% instead of 75% of the matched facts, the advisor in 98% instead of 94%.

Data

- A joint proxy that both companies file under their own number was counted as two deals. The two filings now form one deal (73 joint proxies; 2,925 to 2,849 deals), and each statement counts once. The rule and the debatable cases are in `docs/methodology.md`.
- `offer_price`: version 0.1.0 also listed the cash part of mixed consideration, one side of an election, prices with a contingent right, prices of other securities and example amounts ("if you own 100 shares"). These entries are removed (1,413 to 1,029 facts).
- `subject` and `advisor`: many values were assigned to the wrong company or to no advisor.
- Perpetuity growth rates that a filing calls implied were partly listed as assumed `terminal_growth`, and a discount rate in a table headed "Discount Rates | Perpetuity Growth Rates" as a growth rate.
- `fee_total` and `fee_contingent`: a transaction fee payable at closing is the total fee; parts paid at announcement are not contingent.
- `fact_id` was not unique: 205 identifiers were shared by several members of one enumeration.

Published results that moved with the data. The samples grew mainly because values are now assigned to the target and to a named advisor; joint proxies count once. Three definitions changed: two advisors are compared only if one proxy states ranges of both; an exit-multiple DCF counts once per deal instead of once per filing; and its implied growth rate must belong to the same valued company.

- Difference between two advisors' discount rates: median 0.70 to 0.65 points; 1 point or more in 39% of the pairs in both versions and 2 points or more in 17% to 16% (526 to 633 pairs, 356 to 439 deals).
- Difference between two advisors' terminal growth rates: median 0.375 to 0.250 points (180 to 183 pairs). In the deals that both versions contain the median is 0.250 with either.
- Discount rate per point of Treasury yield: 0.60 to 0.71 points (95% interval 0.31 to 0.77, now 0.40 to 0.92; 1,219 to 1,486 deals); within industries 0.60 to 0.66. New: R² and the slope by period. This comes from the sample: 29 of the 1,219 deals were second copies of joint proxies; for the 1,153 deals in both versions the slope is 0.62 with the old and 0.64 with the new data; 333 deals entered, 37 left.
- Terminal growth rate per point of Treasury yield: -0.11 to -0.09 (687 to 800 deals).
- Median discount rate: 10.0% to 9.8% for 2021, 12.1% to 12.5% for 2023.
- Exit-multiple DCFs for which an implied growth rate was found: 92 of 1,578 (5.8%) to 114 of 1,704 (6.7%); high end above 4% a year in 46% then and 46% now, midpoint in 26% then and 31% now.

### Fixed

- `load()`, `show` and `report` found no data after an installation without a clone.
- `report` stopped with a `TypeError`. It now also works for a few deals, prints without split tables and figures, and shows its progress.
- Table titles in `show` were wrapped at the width of the table.
- Output redirected on Windows could stop with an encoding error.

### Removed

- The banner, the animation and the scripts that made them.

## [0.1.0] - 2026-10-04

- First version: discovery and download of DEFM14A filings, extraction with character-level provenance, consistency flags, an annotated development and holdout set, three analyses, and the commands `fetch`, `extract`, `verify`, `evaluate`, `show` and `report`.
