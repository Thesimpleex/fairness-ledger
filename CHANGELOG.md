# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.2.0] - Unreleased

### Added

- The dataset is part of the installed package. `load()` looks at the path it is given, `$FAIRNESS_LEDGER_DATA`, `data/release/` of a clone and the packaged copy, in this order.
- Links to the sentence behind a value: `load(links=True)`, the column `source_url` in exports and JSON, and clickable sentences in `show`.
- `search`: deals by former or present company name, trading symbol or accession number.
- `football`: all values per share of a deal on one dollar scale with the cash offer, in the terminal or as SVG, PNG or PDF.
- `benchmark`: median, quartiles and histogram of an assumption over deals, and the percentile of a given value, with filters for years, sector, SIC code, advisor, analysis and valued company.
- `export`: the same filters, written as CSV, Parquet or JSON.
- `cite`: value, sentence, filing, link and a reference for one fact.
- `--json` for `search`, `show`, `football`, `benchmark` and `cite`.
- `docs/usage.md`, `docs/data.md` and `docs/findings.md`; `scripts/check_readme.py` compares the numbers and outputs in the documents with the results and the program, `scripts/check_links.py` tests source links in Chrome.
- Type checking with mypy and a test of the built wheel outside the repository in continuous integration.

### Changed

- `show` stops with exit code 2 and lists the candidates if several deals match a query. Before, it showed one of them without notice. `--latest` and `--year` select a deal.
- Errors are one line on standard error. Exit code 2 stands for invalid input, 1 for no match.
- `report` shows an example deal with links and benchmarks by sector and year.
- Exhibits state their unit on every axis; decorative callouts are removed, and with them `fairness_ledger.viz.callout`.
- The README is shorter; the exhibits and secondary results are in `docs/findings.md`.

### Fixed

- `load()`, `show` and `report` found no data after an installation without a clone.
- `report` stopped with a `TypeError`.
- Table titles in `show` were wrapped at the width of the table.

### Removed

- The banner, the animation and the scripts that made them.

## [0.1.0] - 2026-10-04

- First version: discovery and download of DEFM14A filings, extraction with character-level provenance, consistency flags, an annotated development and holdout set, three analyses, and the commands `fetch`, `extract`, `verify`, `evaluate`, `show` and `report`.
