# Data

The dataset has two tables. They are installed with the package and stand in `data/release/` of the repository.

```python
import fairness_ledger

facts = fairness_ledger.load()  # one row per extracted value
facts = fairness_ledger.load(links=True)  # plus the column source_url
filings = fairness_ledger.load(kind="filings")  # one row per merger proxy
```

`load` looks for the data in this order: the path passed to it, the directory in `$FAIRNESS_LEDGER_DATA`, `data/release/` of a clone, the copy inside the package.

## Facts

One row per value or range that a filing states. A statement that recurs in an amended proxy of the same deal is stored once.

<!-- columns -->
- `fact_id`: Unique identifier: accession number, field and span start; '-2', '-3' follow if several values share one span (members of an enumeration).
- `deal_id`: Accession number of the first filing of the transaction (amendments share it).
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
- `tier`: core (discount rate, terminal growth, exit multiple and their implied counterparts: precision-validated) or auxiliary (per-share values, fees, offer price: lower measured precision, see README).
- `is_point`: True if the filing states a single value.
- `advisor`: Financial advisor performing the analysis (lexicon) or 'unattributed'.
- `subject`: target, acquirer, pro_forma or unspecified (relative to the transaction).
- `analysis`: dcf, ddm, pv_future_price, nav, comps (selected public companies), precedents (selected transactions), premiums (premiums paid), lbo, sotp (sum of the parts), other; empty for fees and the offer price.
- `region`: Section of the proxy: opinion, background or context.
- `metric`: Metric of an exit multiple: EBITDA, P/E, book value, FCF, ... (if stated).
- `valuation_date`: Discounting date stated in the same sentence (ISO), if any.
- `layout`: sentence or table: where in the filing the value stands.
- `flags`: Semicolon-separated soft consistency flags (see docs/methodology.md).
- `n_filings`: Number of filings of the deal that contain the same statement.
- `span_start`: Start of the value phrase in the normalised filing text.
- `span_end`: End (exclusive) of the value phrase.
- `snippet_start`: Start of the verbatim snippet in the normalised text.
- `snippet_end`: End (exclusive) of the snippet window.
- `snippet`: Verbatim sentence-level snippet (whitespace collapsed, at most 300 characters).
- `raw_low`: Lower endpoint as written in the filing.
- `raw_high`: Upper endpoint as written in the filing.
- `doc_sha256`: SHA-256 of the normalised text the span refers to.
<!-- /columns -->

Column added by `load(links=True)`, by `export` and by every `--json` output:

- `source_url`: Link to the filing on sec.gov with a text fragment, so that a browser opens it at the sentence with the value. Values from table rows link to the top of the filing, because table cells are not contiguous text.

Reading notes:

- Aggregate over deals, not over rows: a proxy can state one range several times and for several scenarios. `fairness-ledger benchmark` uses one value per deal, the median midpoint of the ranges its named advisors state.
- `value_per_share` covers several kinds of analysis. Filter or group by `analysis` and `subject` before comparing values.
- `offer_price` is a cash amount per share. In deals paid partly in shares it is only the cash part of the price.

## Filings

- `deal_id`: Accession number of the first proxy of the deal.
- `accession`, `filename`: Accession number and main document of the filing.
- `form`, `file_date`: Form type and filing date (ISO).
- `cik`, `company`: Filing company and its name at the time of the filing.
- `sic`, `sic_description`: Industry code from the SEC record.
- `tickers`, `current_name`: Present ticker and name in the SEC record; the ticker is empty for most acquired companies.

## Other files

- `dgs10.csv`: Ten-year Treasury yield by day (FRED, series DGS10).
- `extraction_summary.json`: Number of facts by field and of rejected candidates by reason.
