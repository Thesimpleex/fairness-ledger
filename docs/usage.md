# Usage

Every command below works directly after installation, from any directory. The outputs are real; `scripts/check_readme.py` compares them with the program.

- [Find a deal](#find-a-deal)
- [See one deal in full](#see-one-deal-in-full)
- [Draw the football field](#draw-the-football-field)
- [Compare an assumption with other deals](#compare-an-assumption-with-other-deals)
- [Quote a value with its source](#quote-a-value-with-its-source)
- [Export](#export)
- [JSON output](#json-output)
- [Report](#report)
- [Python](#python)
- [Rebuild and check the dataset](#rebuild-and-check-the-dataset)

## Find a deal

By company name, former or present name, trading symbol or accession number (the SEC's number of a filing). Case, punctuation and "Inc." do not matter.

```text
$ fairness-ledger search tiffany
2020-11-27  Tiffany & Co (TIF)                               26 facts
            0001193125-20-304075  Centerview, Goldman Sachs
2020-01-06  Tiffany & Co (TIF)                               23 facts
            0001193125-20-001590  Centerview, Goldman Sachs
```

`show` and `football` accept the same queries. If several deals match, they list them and stop; `--year 2020`, `--latest` or the accession number picks one.

## See one deal in full

`show` prints every advisor's assumptions and results side by side and the fees. Under each table stands one sentence per advisor, the source of the first discount rate or value; `--json` gives every value with its source. In terminals that support links, a click on the sentence opens the filing at this place (values from tables: at the top).

```text
$ fairness-ledger show whole foods
Whole Foods Market Inc (WFM)
Advisors: Evercore
Cash offer: $42.00 per share
Fee Evercore: opinion $3.0m; contingent $45.0m
DEFM14A filed 2017-07-21, 19 facts: https://www.sec.gov/Archives/edgar/data/865436/000157104917006849/t1702075-defm14a.htm

Target standalone · discounted cash flow
                          Evercore
──────────────────────────────────
Discount rate                 7–9%
Terminal growth        2.5–3.5% +1
Exit multiple            7–9.5x +1
Value per share   $37.11–$51.22 +3
  Evercore: … and the estimated terminal value for each scenario, in each
  case, to a present value using discount rates ranging from 7.0% to 9.0%.
    0001571049-17-006849:discount_rate:186079

Target standalone · other analysis
                Evercore
────────────────────────
Discount rate         9%
  Evercore: … per share, which Evercore discounted (at a cost of equity of
  9.0% for a period of one year) to present values of $18.35 to …
    0001571049-17-006849:discount_rate:190234

Target standalone · value per share, other analyses
                                     Evercore
─────────────────────────────────────────────
Trading multiples of peers   $27.75–$36.89 +2
Precedent transactions          $31.84–$39.93
Leveraged buyout                $35.03–$42.18
  Evercore: $27.75 to $36.89
    0001571049-17-006849:value_per_share:178035

+n: further ranges of the same analysis. All values with sources: --json
```

## Draw the football field

A football field puts all ranges of value per share on one dollar scale, with the cash offer as a line.

```text
$ fairness-ledger football kellanova
Kellanova  DEFM14A filed 2024-09-26
Implied value per share, US dollars
                                         cash offer $83.50
Goldman Sachs                                    │
  Precedent transactions                █████████│████████████▌  $58.81–$118.63
  Premiums paid                              ████│                $71.80–$83.13
  Discounted cash flow                     ▐█████│                $68.42–$83.82
  Discounted future share price          ████████│██              $60.93–$90.01
Lazard                                           │
  Trading multiples of peers (1)       ▐█████▌   │                $57.20–$73.80
  Trading multiples of peers (2)       ███████▌  │                $55.90–$75.70
  Precedent transactions                       ▐█│██              $78.10–$90.20
  Premiums paid                               ▐██│                $75.60–$85.10
  Discounted cash flow                      ███▌ │                $69.60–$79.10
                                 ┴───────┴──────┴──────┴──────┴
                                 $40    $60    $80   $100   $120

The cash offer of $83.50 lies inside 5 and above 4 of 9 ranges.
```

What is not drawn is listed under the chart:

- Values of the type `other`. Many are no valuation of the company, for example a takeover price that a bank assumed for another calculation. `--all` includes them; in Python, `football_field(facts, filings, deal_id, everything=True)`.
- Ranges that only an earlier proxy of the same deal contains, also included by `--all`.
- Ranges far outside the scale.
- Ranges for the shares of the other company (`--subject acquirer`).

Ranges of one advisor that would have the same name are numbered. The offer line appears only in deals paid entirely in cash, because only then does the proxy state the whole price in dollars.

`--out kellanova.svg` (or `.png`, `.pdf`) writes a figure and needs matplotlib: `python -m pip install matplotlib`. `--theme dark` switches the colours.

## Compare an assumption with other deals

Is 9.5% a usual discount rate for a software company today?

```text
$ fairness-ledger benchmark discount_rate --value 9.5 --sector software --years 2022-2025
Discount rate
target standalone, discounted cash flow, software (SIC 7370-7379), filed 2022 to
2025

Deals                     79
Median                    12.5%
Middle half (quartiles)   10.88% to 13.5%
10th to 90th percentile   8.95% to 17.92%

9.5% lies at the 15th percentile: 14% of the deals use less, 1% use the same,
85% use more.

   under 8%  ████ 3
   8 to 10%  ██████████████████ 13  ◀ 9.5%
  10 to 12%  ████████████████████▌ 15
  12 to 14%  ██████████████████████████████████████████▌ 31
  14 to 16%  █████▌ 4
  16 to 18%  ███████ 5
  18 to 20%  ████ 3
  20 to 22%  ███ 2
22% or more  ████ 3
             ┴─────────────┴─────────────┴────────────┴─────────────┴
             0            10            20           30            40 deals

Unit: one value per deal: the median midpoint of the ranges stated by its named
advisors.
```

- Fields: `discount_rate`, `terminal_growth`, `exit_multiple`, `implied_growth`, `implied_multiple`.
- Filters: `--years`, `--sector` or `--sic`, `--advisor`, `--analysis`, `--subject`, `--metric`.
- Each deal counts once. Financial companies (SIC 60 to 67) are left out unless a sector or SIC code asks for them. Exit multiples are compared within one metric (EBITDA unless `--metric` says otherwise).
- Sectors are fixed ranges of SIC codes; `fairness-ledger benchmark --help` lists them.

## Quote a value with its source

Every value has an identifier. `show` prints it under each quoted sentence; `show --json` and the column `fact_id` of an export give it for all values.

```text
$ fairness-ledger cite 0001193125-22-202163:discount_rate:410123
Discount rate  10.25–11.25%
Twitter, Inc. · J.P. Morgan · Target standalone · discounted cash flow

Sentence in the filing
The unlevered free cash flows and the range of terminal values were then
discounted to present values using a range of discount rates from 10.25 to 11.25
percent, which was chosen by J.P. Morgan based upon an analysis of the cost of
capital of Twitter, which takes into account certain company-specif

Open at the sentence
https://www.sec.gov/Archives/edgar/data/1418091/000119312522202163/d283119ddefm14a.htm#:~:text=range%20of%20discount%20rates%20from%2010.25%20to%2011.25%20percent%2C%20which,which%20takes%20into%20account%20certain

Citation
Twitter, Inc., definitive proxy statement (Form DEFM14A), filed 2022-07-26, SEC accession no. 0001193125-22-202163, https://www.sec.gov/Archives/edgar/data/1418091/000119312522202163/d283119ddefm14a.htm; discount rate 10.25–11.25% (J.P. Morgan), extracted with fairness-ledger 0.2.0.
```

## Export

The same filters as for `benchmark`; one row per stated value, with the link in the column `source_url`. The file name decides the format: `.csv`, `.parquet` or `.json`.

```bash
fairness-ledger export --field discount_rate --field terminal_growth --years 2022-2025 --out rates.csv
fairness-ledger export --field fee_total --advisor lazard --out fees.parquet
```

## JSON output

`search`, `show`, `football`, `benchmark` and `cite` print JSON with `--json` (or write it with `--json file.json`; the name must end in `.json`). A missing value is `null` or an empty string.

- `search`, a list with one object per deal: `deal_id`, `filing_date`, `company`, `present_name`, `symbol`, `tickers`, `advisors`, `n_facts`, `matched_by`, `joint_with` (the other companies of a joint proxy)
- `football`, one object: `deal_id`, `company`, `form`, `filing_date`, `accession`, `subject`, `unit`, `offer`, `earlier_offer`, `rows`, `ticks`, `left_out`, `amended`
- `offer` in `football` (`null` if the current proxy states no cash offer): `value`, `filing_date`, `fact_ids`, `other_values`, `earlier_proxy`, `earlier_values`, `drawn`, `inside`, `above`, `below`
- each of `rows` in `football`: `advisor`, `analysis`, `case`, `low`, `high`, `fact_ids`, `source_url`, `sentence`, `label`, `in_scale`
- `benchmark`, one object: `field`, `unit`, `unit_of_observation`, `filters`, `n_deals`, `n_facts`, `p10`, `q25`, `median`, `q75`, `p90`, `histogram`
- `benchmark` with `--value` adds: `value`, `percentile`, `share_below`, `share_equal`, `share_above`

In `football`, `offer` is the price of the current proxy; `earlier_offer` is filled only if the current proxy states none and an earlier one does. `show` returns the deal with its filings and all facts, `cite` one fact; their fields are the columns in [data.md](data.md).

The names above stay the same within a minor version (0.2.x), but further names can be added. From one minor version to the next they can change; the [changelog](../CHANGELOG.md) then says so.

## Report

`fairness-ledger report --out report.html` writes one self-contained HTML page: an example deal, benchmarks by sector and year, how far banks disagree, and the most frequent advisors. It needs matplotlib.

## Python

```python
from fairness_ledger import load
from fairness_ledger.benchmark import benchmark
from fairness_ledger.football import football_field
from fairness_ledger.lookup import find_deals

facts, filings = load(links=True), load(kind="filings")

benchmark(facts, "discount_rate", 9.5, sector="software", years=range(2022, 2026))["percentile"]

deal = find_deals("twitter", facts, filings)[0]
[(r["advisor"], r["low"], r["high"]) for r in football_field(facts, filings, deal.deal_id)["rows"]]
```

Columns: [data.md](data.md).

## Rebuild and check the dataset

These commands work in a clone of the repository. `fetch` does not replace a catalog that covers more filings, and `extract` does not replace a dataset with more facts, unless `--force` is given; `--catalog` and `--out` write elsewhere. `fetch` downloads the filings (about 1.2 GB) from SEC EDGAR; the SEC asks automated clients to identify themselves with a name and an e-mail address.

```bash
git clone https://github.com/Thesimpleex/fairness-ledger && cd fairness-ledger
python -m pip install -e ".[dev]"
export SEC_USER_AGENT="Your Name your.email@example.com"
fairness-ledger fetch --years 2012-2025   # find and cache the proxies
fairness-ledger extract                   # extract, apply data/corrections.csv, write data/release/
fairness-ledger verify                    # check every value against the cached text
fairness-ledger evaluate holdout2         # precision and recall; also: dev, dev2
python scripts/run_analyses.py            # recompute docs/results.json
python scripts/make_figures.py            # redraw the exhibits
python scripts/check_readme.py            # compare the documents with results and program
```
