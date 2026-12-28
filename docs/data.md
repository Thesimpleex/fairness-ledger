# Data

The dataset has two tables. They are installed with the package and stand in `data/release/` of the repository.

```python
import fairness_ledger

facts = fairness_ledger.load()  # one row per extracted value
facts = fairness_ledger.load(links=True)  # plus the column source_url
filings = fairness_ledger.load(kind="filings")  # one row per merger proxy
```

`load` looks for the data in this order: the path passed to it, the directory in `$FAIRNESS_LEDGER_DATA`, `data/release/` of a clone of this project (the working directory or the clone the package is installed from), the copy inside the package. A directory `data/release/` of another project is not read; pass its path, or `--data-dir` on the command line.

## Facts

One row per value or range that a filing states. A statement that recurs in an amended proxy, or in the copy of a joint proxy that the other company files, is stored once.

<!-- columns -->
- `fact_id`: Unique identifier: accession number, field as extracted and span start; '-2', '-3' follow if several values share one span (members of an enumeration).
- `deal_id`: Accession number of the first filing of the transaction (amended proxies and the filings of both companies of a joint proxy share it).
- `accession`: SEC accession number of the filing the value was read from.
- `cik`: CIK of the filing company (the target in most proxies).
- `company`: Company name at the time of the filing.
- `sic`: SIC code from the SEC submissions record.
- `filing_date`: Filing date (ISO).
- `year`: Filing year.
- `field`: discount_rate, terminal_growth, exit_multiple, implied_growth (perpetuity growth implied by an exit multiple), implied_multiple (terminal multiple implied by a perpetuity growth rate), value_per_share (implied equity value per share of a valuation analysis; see analysis), offer_price (cash per share), fee_total, fee_opinion, fee_contingent.
- `low`: Lower end of the stated range (equal to ``high`` for a point value).
- `high`: Upper end of the stated range.
- `unit`: pct (percent), x (multiple), usd (dollars per share) or usd_million.
- `tier`: core (discount rate, terminal growth, exit multiple and their implied counterparts) or auxiliary (values per share, fees, offer price).
- `is_point`: True if the filing states a single value.
- `advisor`: Financial advisor performing the analysis (lexicon) or 'unattributed'.
- `subject`: target, acquirer, pro_forma or unspecified (relative to the transaction).
- `analysis`: dcf, ddm, pv_future_price, nav, comps (selected public companies), precedents (selected transactions), premiums (premiums paid), lbo, sotp (sum of the parts), other; empty for fees and the offer price.
- `region`: Where the value stands: opinion (summary of an advisor's analyses), background (history of the merger), context (a passage about a valuation outside both) or other.
- `metric`: Metric of an exit multiple: EBITDA, P/E, book value, FCF, ... (if stated).
- `valuation_date`: Discounting date stated in the same sentence (ISO), if any.
- `layout`: sentence or table: where in the filing the value stands.
- `flags`: Semicolon-separated soft consistency flags (see docs/methodology.md).
- `corrected`: Attributes corrected after an automated check, with the extracted value ('analysis=dcf'); empty for facts as extracted (see data/corrections.csv).
- `n_filings`: Number of filings of the deal that contain the same statement.
- `current`: True if the current proxy of the deal contains the statement, False if only an earlier proxy does (the copies of a joint proxy are one version).
- `span_start`: Start of the value phrase in the normalised filing text.
- `span_end`: End (exclusive) of the value phrase.
- `snippet_start`: Start of the verbatim snippet in the normalised text.
- `snippet_end`: End (exclusive) of the snippet window.
- `snippet`: Verbatim sentence-level snippet (whitespace collapsed, at most 300 characters).
- `raw_low`: Lower endpoint as written in the filing.
- `raw_high`: Upper endpoint as written in the filing.
- `doc_sha256`: SHA-256 of the normalised text the span refers to.
<!-- /columns -->

Column added by `load(links=True)`, by `export` and by the JSON output of `show`, `football` and `cite` (`search` and `benchmark` return no single facts):

- `source_url`: Link to the filing on sec.gov. For values from sentences it has a text fragment, with which a browser opens the filing at the sentence. Most values from tables link to the top of the filing, because table cells are not contiguous text.

Reading notes:

- Aggregate over deals, not over rows: a proxy can state one range several times and for several scenarios. `fairness-ledger benchmark` uses one value per deal, the median midpoint of the ranges its named advisors state.
- `value_per_share` covers several kinds of analysis. Filter or group by `analysis` and `subject` before comparing values, and leave out the type `other`: many of its values are no valuation of the company, for example an assumed takeover price. `football` leaves them out unless `--all` is given.
- `layout` says whether a value stands in a sentence or in a table. Only values per share are read from tables. `snippet` then holds the table row.
- `offer_price` is given only if holders receive cash and nothing else.
- Spreadsheets: a few snippets begin with "-", which a spreadsheet can take for a formula. Import the column `snippet` as text.
- `current` is False for statements that only an earlier proxy of the deal contains. Use the rows with True if the present terms of the deal matter, for example to compare the cash offer with the ranges.
- `corrected` names the extracted value of each attribute that was corrected, for example `subject=acquirer`; it is empty for all other facts. An automated reader checked the corrections against the filings; no person did.
- `flags` marks values to be read before use; it does not say that they are wrong. `wide_range`: a discount rate range wider than 10 percentage points, a growth range wider than 5, or a multiple or value per share whose upper end is more than four times the lower end. `far_from_offer`: a value per share of the target entirely below a third or above three times the cash offer. `subject_doubtful`: the valued company may be another one. All flags: [methodology.md](methodology.md#5-consistency-algebra).

## Filings

- `deal_id`: Accession number of the first proxy of the deal. A joint proxy that both companies file has one `deal_id` and one row per filing; the rule is described in [methodology.md](methodology.md#joint-proxies).
- `accession`, `filename`: Accession number and main document of the filing.
- `form`, `file_date`: Form type and filing date (ISO).
- `cik`, `company`: Filing company and its name at the time of the filing.
- `sic`, `sic_description`: Industry code from the SEC record.
- `tickers`, `current_name`: Present ticker and name in the SEC record; the ticker is empty for most acquired companies.
- `symbol`: Trading symbol at the time of the filing, as the proxy states it; empty if it states none or if the company is not clear. `search`, `show` and `football` find a deal by it.
- `symbol_snippet`, `symbol_start`, `symbol_end`: Sentence with the symbol and its span in the normalised text.

## Other files

- `dgs10.csv`: Ten-year Treasury yield by day in percent (Federal Reserve Bank of St. Louis, FRED, series [DGS10](https://fred.stlouisfed.org/series/DGS10)), retrieved on 4 October 2026. `fairness_ledger.market.fetch_dgs10(path)` downloads the current series in the same format.
- `extraction_summary.json`: Number of facts by field, of corrected and removed facts, and of rejected candidates by reason.
- `removed_facts.csv`: Facts that the list of corrections removes, with the reason. It is in the repository, not in the package.
- `data/corrections.csv`: The list of corrections: `fact_id`, `attribute` (or `remove`), `old`, `new`, `reason`. An automated reader checked each entry against the filing; no person checked the list. It is applied after the extraction; see [methodology.md](methodology.md#corrections).
