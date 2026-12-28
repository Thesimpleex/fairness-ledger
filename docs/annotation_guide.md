# Annotation guide for the gold set

Labels are written from the filing text without looking at extractor output; the exceptions in
the development splits are named under Splits. The reading pack of `scripts/annotation_pack.py`
lists headings and every sentence with a valuation cue and a number; it never calls the extractor.
Labels live in `gold/labels/<accession>.txt`,
one fact per line:

```
field|low|high|advisor|analysis|subject|metric|valuation_date|quote[#k]
```

`quote` is a verbatim phrase of the filing (whitespace-insensitive) that contains the
value; `#k` picks the k-th occurrence if the phrase repeats. `scripts/check_gold.py`
verifies that every quote resolves to a span of its filing.

## Scope

Only analyses by a financial advisor count. Rates used by a company's own management or
board are not facts of this dataset.

## Fields

- `discount_rate`: a discount rate, weighted average cost of capital or cost of equity used
  to discount cash flows in a DCF or dividend discount analysis. A range is one fact. An
  enumeration of several rates is one fact per rate. A rate used by the bank to discount
  analyst price targets is a `discount_rate` with analysis `other`.
- `terminal_growth`: a perpetuity (terminal) growth rate used to compute a terminal value.
- `exit_multiple`: a multiple applied to a terminal-year metric. A multiple stated as a
  percentage of book value is converted (75% to 150% of tangible book value is 0.75x to
  1.5x); the endpoints as written are kept. Terminal dividend yields, distribution yields
  and capitalisation rates are not exit multiples.
- `implied_growth`, `implied_multiple`: the growth rate or multiple that the other terminal
  method implies, as stated by the advisor.
- `value_per_share`: the implied equity value per share (a range, or a single value if the
  bank states one) that an advisor's valuation analysis in the opinion section produces for
  the stock of the target, the acquirer or the combined company, stated in a sentence or in
  a table. Not included: historical trading ranges and other pure market price ranges,
  analyst price targets (discounted or not), bid prices in the background section, exchange
  ratios, enterprise or aggregate equity values, the value of synergies alone, the assumed value
  of the consideration. Ranges with a negative end are not labelled. A rounded range in a summary
  table next to an unrounded one in the text is a fact of its own.
- `offer_price`: the cash price per share of this transaction, only if holders receive cash
  and nothing else. Not the cash part of mixed consideration or of an election, and not a
  price in a footnote about something else.
- `fee_total`, `fee_opinion`, `fee_contingent`: advisor compensation in millions of dollars
  for the advisor's engagement on this transaction. Each stated amount gets one field:
  - a transaction fee, an aggregate fee or a fee for the advisor's services is `fee_total`,
    also if it is payable only at closing or wholly contingent;
  - a part payable on or for the opinion is `fee_opinion`;
  - a part "of which", or an additional amount, that depends on closing is `fee_contingent`;
  - the same amount never carries both `fee_total` and `fee_contingent`;
  - if the whole engagement is one opinion fee, it is `fee_total` and `fee_opinion`;
  - an additional or discretionary fee payable at closing is `fee_contingent`; a discretionary fee
    without a reference to closing has no field;
  - a fee for the work necessary for an opinion, or for presenting results, is no opinion fee;
  - a stated minimum fee counts as the amount; retainers and signing fees have no field;
  - for blank-check companies, a dollar merger-advisory fee of a financial advisor counts;
    fees linked to the proceeds of the public offering, placement and financing fees do not.

Values in tables are labelled like values in sentences. A rate or multiple that a table repeats in
every row is labelled once per table; if it differs by row, each different range once. `dev` and
`dev2` follow an older rule for rates and multiples: there, those in tables are not labelled. The
extractor reads only values per share from tables, so a rate or multiple that stands in a table
alone counts as missed in `holdout2`.

Not labelled: discount rates, growth rates or multiples in lists of inputs of other analyses, in
descriptions of the Federal Reserve discount rate, or in a different sense (for example interest
rates of financing); multiples of the compared companies.

## Attributes

- `advisor`: the house that performed the analysis; `-` if the filing does not say, `joint`
  if two houses are named together. Joint labels are excluded from advisor accuracy.
- `analysis`: `dcf`; `ddm` (dividend discount, also a terminal value plus dividends
  discounted to the present); `pvfp` (present value of a future share price without
  dividends); `nav` (net asset value); `comps` (selected public companies, trading
  multiples); `precedents` (selected transactions); `premiums` (premiums paid); `lbo`;
  `sotp` (sum of the parts); `other` (for example liquidation proceeds per share). In a
  sum-of-the-parts table with one column per method, the analysis is the method of the
  column.
- `subject`: `T` target, also including synergies; `A` acquirer standalone; `P` pro forma:
  the combined company or the value of the stock consideration; `U` not stated, or one
  statement for both companies.
- `metric`: the terminal metric of an exit multiple (EBITDA, P/E, book value, ...). EBITDAX
  counts as EBITDA.
- `valuation_date`: ISO date the cash flows are discounted to, only if the same sentence or
  bullet states it.

## Restatements

A fact restated elsewhere in the filing counts once in the gold set. The scorer therefore
matches by field and values, and by advisor where both sides state one, and reports correct
restatements separately instead of counting them as false positives. The stricter score of
version 0.1.0 (one-to-one matching with overlapping spans) is reported next to it.

## Splits

- `dev`: 25 filings from the development pool (`gold/dev_pool.txt`), annotated while the
  grammar was written. Scores are diagnostic.
- `dev2`: 30 filings that were the holdout of version 0.1.0. They were annotated and hashed
  before their first evaluation; the first-run scores were published with 0.1.0. Their error
  audit was then used to improve the extractor, so they no longer measure it independently.
- `holdout2`: 40 filings that were not read during development. Two automated readers,
  independent of each other and of the extractor, labelled each filing from its text; a third
  automated reader decided the differences against the filing and the written rulings
  (`gold/holdout2/rulings.md`). No person annotated the filings. The labels were hashed
  (`scripts/freeze_split.py`) before the only evaluation. The readers' own labels are in
  `gold/holdout2/reader_a` and `gold/holdout2/reader_b`.

The labels of `dev` and `dev2` were written once, in the course of developing the extractor. For version 0.2.0
they were revised to the definitions above. Values per share were taken over from the extractor's
output after an automated reader had checked each in the filing, and values it had missed were added; for this field
the two splits are therefore a check against regressions and no independent measurement. The
labels of `dev2` as published with 0.1.0 are kept in `gold/holdout_v1/labels`.
`scripts/agreement.py` compares two independent label sets of the same filings.
