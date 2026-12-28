# Methodology

This note describes how a filing becomes rows of the dataset, what is checked on the way,
and how the evaluation is set up. All numbers (counts, precision, recall, analysis
results) are in `docs/results.json`; none are repeated here.

## 1. Discovery

EDGAR full-text search is queried for form DEFM14A, one calendar year at a time, with
seven phrase queries whose union is taken (the search matches exact tokens, so
"discounted cash flow" does not match "discounted cash flows"):

`"discounted cash flow"`, `"discounted cash flows"`, `"discount rate"`, `"discount rates"`,
`"discount rates ranging from"`, `"weighted average cost of capital"`, `"perpetuity growth"`.

Search is capped at 1,000 hits per request window. A window whose reported total reaches
the cap is bisected by date until every window is below it, and the number of hits
collected must equal the reported total, otherwise discovery stops with an error. Only
main documents of the form type are kept. Every response is cached under `data/raw`
(gzip, gitignored) and requests are limited to eight per second with the declared
`SEC_USER_AGENT`.

Filings are resolved to deals: filings of the same CIK within 270 days of each other form
one deal (a revised definitive proxy repeats the same analyses). The deal id is the first
accession number. Facts identical in field, values, advisor, analysis, subject, metric,
valuation date and snippet are stored once per deal, with `n_filings` counting the filings
that contain them. CIK, SIC and tickers come from the SEC submissions API; the company
name is the name at the time of the filing.

The submissions API knows present tickers only, so most acquired companies have none. The
column `symbol` therefore holds the trading symbol that the proxy itself states ('listed on
the NYSE under the symbol "WFM"'), with its sentence and span (`symbols.py`). A symbol counts
if the nearest company named before it is the filing company; statements about preferred
stock, warrants or a listing after the merger do not count. The symbol that most statements
name wins. If two symbols are named about equally often, or if the shares are not listed, the
column is empty.

## 2. Document model

The HTML is converted to plain text by a small parser that keeps one block per paragraph
or table row (cells joined by ` | `), collapses whitespace and records, for every output
character, the offset of its source character in the original HTML (`Document.html_offsets`).
Charrefs in the Windows-1252 range are mapped to the characters a browser shows. Lines
carry two flags used downstream, bold and linked. Page numbers, "Table of Contents"
links and similar page-break artifacts that interrupt a sentence are removed so that
sentences stay contiguous.

The SHA-256 of the normalised text is stored with every fact. Spans refer to this text;
`fairness-ledger verify` rebuilds it from the cached filing and checks the hash first.

### Sections

Headings are lines that look like "Opinion of X", "Background of the Merger" or the
heading that closes a section. Table-of-contents entries (page numbers, hyperlinks,
"page N" references) are rejected. The text between headings becomes an opinion,
background or other segment. A value is admitted if it lies in an opinion or background
segment, or if a house name occurs within 3,500 characters before it and a valuation
marker (discounted cash flow, perpetuity, terminal, dividend discount, ...) within 6,000
characters before it. Values that satisfy neither are recorded as rejections
(`outside_analysis_context`).

### Analysis type

Headings, run-in headings ("Selected Companies Analysis. Lazard reviewed ...") and opening
sentences ("performed a discounted cash flow analysis") mark where an analysis starts
(`valuation.py`). The nearest preceding marker inside the segment applies, unless the sentence
of the value names another analysis. Types:

- `dcf`, `ddm` (dividend discount), `pv_future_price` (present value of a future share price),
  `nav` (net asset value);
- `comps` (selected public companies), `precedents` (selected transactions), `premiums`
  (premiums paid), `lbo`, `sotp` (sum of the parts);
- `other`, for example the discounting of analyst price targets.

An analysis headed "discounted cash flow" that discounts dividends and no cash flows is
`ddm`. A discount rate, growth rate or multiple with no marker is rejected
(`no_analysis_marker`).

### Advisor

The nearest preceding house mention that is followed by an analysis verb (performed, applied,
calculated, ...), otherwise the advisor of the opinion segment, otherwise `unattributed`. The
lexicon (`advisors.py`) lists about 140 houses and excludes publication titles that contain a
house name. Short names that a proxy defines ("Tudor, Pickering, Holt & Co. ("TPH")") are
learned from its text.

### Parties and subject

`parties.py` finds the short names of the filing company and of the other side: defined terms,
parts of the registered name, abbreviations, and names used with "common stock", "board" or
"shareholders". Votes from the merger consideration and from who acquires whom decide which
side is the target; blank-check companies are recognised by their trust account. The subject of
a value is then, in this order,

1. the company of its table column, if one header row names a company per column;
2. "pro forma" or "combined company" next to the value;
3. the company named in the clause of the value, then in its sentence;
4. the company the analysis was last said to be about.

A value that applies to both companies, or whose company is not named, is `unspecified`.

## 3. Extraction grammar

Three rule families (`grammar.py`) find discount rates, terminal growth and exit
multiples. Each combines a cue ("discount rates", "weighted average cost of capital",
"perpetuity growth rates", "terminal multiples", ...), a short lead, and a value
expression: a range ("7.5% to 9.5%", "7.5% - 9.5%", "between ... and ...", "from ... through
..."), a point, a parenthetical negative "(1.5)%", a worded negative ("negative 1.5%") or an
enumeration ("1.0%, 2.0% and 3.0%": every member becomes its own candidate, with a span
that runs from the head of the enumeration). A reverse rule handles "10.0% to 12.0% discount
rates". Candidates followed by another cue (as in "a discount rate and 3.5% perpetuity growth")
are guarded against, and table rows (a point value followed by a pipe or a second percentage)
are dropped. Implied perpetuity growth rates and implied terminal multiples are recognised
from the words "implied", "implying", "which implied" in front of the range and stored as
separate fields; the span then starts at that word. If the headers or words "discount rate" and
"perpetuity growth rate" stand next to each other, the first value is the discount rate and the
second the growth rate. Rates used for retirement benefits and change-in-control payments are left
out.

A multiple stated as a percentage of book value is converted ("75% to 150% of tangible book
value" is 0.75x to 1.5x); `raw_low` and `raw_high` keep the text.

### Values per share

`valuation.py` reads the implied value per share of every analysis in the opinion sections,
from sentences and from tables. The column `layout` tells which. A dollar range counts if its
sentence or its table header speaks of an implied value, price or reference range per share.
Three table forms are read: a range in one cell, the ends of a range in two neighbouring cells,
and columns headed Low and High. Left out, with a reason in the rejection counts:

- market prices: trading ranges, volume-weighted prices, analyst price targets, also discounted;
- amounts that are no equity value per share: enterprise values, totals in millions, synergies
  or tax assets alone, accretion, the value of the consideration;
- amounts without cents that are far above every share price of the filing: columns in millions or
  dollars per acre whose unit is not stated next to the value. The scale is the 95th percentile of
  the filing's dollar amounts written with cents; three times that level excludes a value,
  unless its sentence states a value per share directly before it;
- a table value that repeats a sentence of the same advisor (`table_copy`);
- everything outside the opinion sections, so bids and preliminary values in the background
  section are not part of the data.

Values of the type `other` are much less reliable than those of the named analyses. In a sample
read after the extractor was fixed, about four in ten were no result of a valuation: values of the
consideration, assumed takeover prices, prices of past purchases. The analyses in section 7 do not
use them, and aggregations should filter by `analysis`.

### Offer price and fees

`deal_terms.py` reads the cash offer price: a consistent cash amount per share that is stated at
least twice. It is recorded only if holders receive cash and nothing else. Mixed consideration,
an election between cash and shares, an additional contingent right and blank-check mergers have
no offer price. The same holds if most statements on what a share is converted into name shares of
another company; a cash amount in such a proxy is one part of the consideration, a market price or
the price of another security.

Each stated amount of an advisor's compensation gets one field. A transaction fee, an aggregate
fee or a fee for the advisor's services is `fee_total`, also if it is payable only at closing. A
part payable for the opinion is `fee_opinion`. A part "of which", or an additional amount, that
depends on closing is `fee_contingent`. If the opinion fee is the only fee of the engagement it is
`fee_total` and `fee_opinion`. Retainers, signing fees, expense reimbursements, financing roles,
termination fees, earlier engagements and payments to companies that are not advisors are left out.
In a blank-check merger the sentence itself must name the advisor.

The valuation date is a date tied to the discounting in the same sentence ("discounted to present
value as of ..."); dates of balance sheets, prices or market parameters do not count.

Hard bounds apply to every field (for example discount rate 0 to 60%, exit multiple 0.05x
to 150x); a violation is a rejection, never a silently corrected value.

## 4. Provenance

Every candidate becomes a fact only if `verify_span` passes:

1. the span `[start, end)` lies inside the text;
2. the stored snippet is the whitespace-collapsed text of its window, at most 300
   characters, and the window contains the span;
3. both endpoints as written (`raw_low`, `raw_high`) occur verbatim inside the span;
4. re-reading the span alone reproduces the same field and values.

The same function validates a released dataset against the cached filings. Candidates that
fail are listed in the rejection counts (`extraction_summary.json`), never in the data.

## 5. Consistency algebra

Hard checks (`low <= high`, units, bounds) are applied at extraction. Soft flags are added
to admitted facts and kept in the `flags` column:

- `rate_atypical`: discount rate outside 3 to 25%; `growth_atypical`: growth outside -3 to
  6% (implied growth: -5 to 8%); `multiple_atypical`: multiple outside 1x to 40x;
- `growth_ge_discount`: a terminal growth rate at or above the discount rate of the same
  advisor and subject within 3,000 characters (the Gordon value is then undefined);
- `implied_growth_high`: a disclosed implied growth above the nominal-growth bound of 4%;
- `wide_range`: a discount rate range wider than 10 percentage points, a growth range wider than
  5, or a multiple or value per share whose upper end is more than four times the lower end;
- `far_from_offer`: a value per share of the target that lies entirely below a third or above
  three times the cash offer price of the deal.

A flag marks a value for reading, not an error. Reserve-based valuations of oil and gas companies,
for example, state discount rates of 8% to 35% by reserve category.

### Implied perpetuity growth

An exit multiple $m$ of a terminal metric $M_T$ values the business at the end of year
$T$ at $TV = m\,M_T$. Equating this with the Gordon value of the cash flow of year $T+1$
with end-of-year discounting,

$$
TV = \frac{UFCF_T\,(1+g)}{r-g}
\qquad\Longrightarrow\qquad
g = \frac{TV\,r - UFCF_T}{TV + UFCF_T}.
$$

With mid-year discounting the perpetuity is worth a factor $(1+r)^{1/2}$ more, so
$UFCF_T$ is replaced by $UFCF_T\,(1+r)^{1/2}$ in the formula. The function
`implied_perpetuity_growth` implements both conventions; end-of-year is the default
because it is the form most disclosures state or imply. `growth_matches` compares a
disclosed and a recomputed rate up to a rounding tolerance of 0.15 percentage points.
The recomputation needs terminal-year UFCF and metric, which proxies rarely disclose in
a parseable table; it is therefore tested against closed-form inverses rather than run
over the corpus (see Limitations in the README).

## 6. Gold set and evaluation

Gold labels are written from the filing text only. Annotation uses a reading pack
(`scripts/annotation_pack.py`) that lists heading-like lines and every sentence with a
valuation cue and a number, using the text conversion and generic regular expressions but
not the extractor. A label is `field|low|high|advisor|analysis|subject|metric|date|quote`,
where `quote` is a verbatim phrase of the filing that contains the value (its location in
the text is the label's span). `docs/annotation_guide.md` lists the rules.

Three splits are scored separately:

- `dev`, 25 filings that were read while the grammar was written;
- `dev2`, 30 filings that were the holdout of version 0.1.0. They were drawn from filings never
  opened before, stratified by five filing-year eras and by dominant advisor, and hashed before
  their only evaluation with that version. The first-run scores and the unchanged labels are in
  `gold/holdout_v1` and in `docs/results.json` (`gold.holdout_v1_published`). Their errors were
  then used to improve the extractor, so they measure version 0.2.0 no longer independently;
- `holdout2`, new filings outside the development pool (`gold/dev_pool.txt`), annotated without
  the extractor. Their labels are hashed (`scripts/freeze_split.py`), and the evaluation refuses
  to run if the labels differ from the hash.

The labels of `dev` and `dev2` were revised for version 0.2.0 because the definitions became
wider (values per share of all analyses, in sentences and tables) and more exact (fees, offer
price). The added values per share were taken over from the extractor's output after each had been
read in the filing. Precision and recall of this field on `dev` and `dev2` are therefore a check
against regressions, not an estimate of accuracy; only `holdout2` gives one.

Filings read to check the finished release are listed in `gold/read_after_freeze.txt`. They did not
influence the extractor and are left out when a further holdout is drawn.

### Scoring rule

A predicted fact matches a gold fact of the same filing if field and both values are equal and,
where both name an advisor, the advisor is the same. A fact that the filing states several times
counts once. Correct restatements are reported separately (`restated`) and are neither right nor
wrong. The rule of version 0.1.0, one-to-one matching with overlapping spans in which every
statement counts, is reported next to it (`strict`) so that both versions can be compared.

Precision is $TP/(TP+FP)$ and recall $TP/(TP+FN)$, both with Wilson intervals. Facts of one filing
share its wording and are right or wrong together, so a bootstrap over filings gives a second,
usually wider interval. Attribute accuracy (advisor, analysis, subject, metric, valuation date) is
computed on matched facts. `scripts/agreement.py` compares two independent label sets of the same
filings: the share of all facts that both contain, and the agreement of their attributes.

## 7. Analyses

All four are descriptive.

**Bank disagreement.** The unit is (deal, advisor). Each advisor's value is the median
midpoint of its target-standalone DCF facts; the statistic is the absolute difference of
two advisors' values within a deal, one row per advisor pair. The interval for the median
resamples deals.

**Implied growth.** An analysis unit is a (filing, advisor, subject) with an exit-multiple
DCF. It is covered if an implied-growth fact of the same filing and advisor lies within
6,000 characters of one of its exit multiples. The share above a bound is computed over
covered units only and reported next to the coverage. The reference bound of 4% is
a nominal long-run growth ceiling (long-run real growth of about 2% plus 2% inflation);
3, 5 and 6% are reported for sensitivity.

**Market practice.** One observation per non-financial deal: the median midpoint of its
target-standalone DCF discount rates, and of its terminal growth rates, matched to the
last DGS10 observation on or before the first filing date. The pass-through slope is
the OLS slope of the discount rate on the yield, pooled and with SIC two-digit fixed
effects. The confidence interval is a year-block bootstrap: filing years are resampled
with replacement and the slope is recomputed on the resampled deals. The estimate is
descriptive: deal selection, composition and the timing of disclosure all vary with
rates.

**Offer against the advisors' ranges.** The unit is (deal, analysis type) for the types `dcf`,
`comps` and `precedents`. Included are deals with exactly one cash offer price and at least one
range of values per share for the target alone, from an opinion section and attributed to a named
advisor. Point values are left out, and the same range of the same advisor counts once. A deal with
several ranges of one type (two advisors, two sets of projections) is represented by the range from
the median lower end to the median upper end. The offer lies below, inside (ends included) or above
that range. Shares count each deal once, and their intervals resample deals. Two variants are
reported: deals with exactly one range of the type, and deals with a range of all three types. The
sample contains only transactions that reached a definitive proxy with a fairness opinion, so the
shares do not describe offers in general.
