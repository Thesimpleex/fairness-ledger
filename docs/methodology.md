# Methodology

This note describes how a filing becomes rows of the dataset, what is checked on the way,
and how the evaluation is set up. The results of the analyses are described in
`docs/findings.md`, and all numbers are in `docs/results.json`. This note repeats the scores of
the second holdout (section 6) and gives counts where they are needed to describe a step.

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
accession number. CIK, SIC and tickers come from the SEC submissions API; the company
name is the name at the time of the filing.

The rule does not read which transaction a proxy proposes. A company that proposes two transactions
within 270 days therefore appears as one deal. Seven such cases are known: Heritage Financial Group
(Alarion, then Renasant), Remy International (Fidelity National Financial, then BorgWarner),
TheStreet (sale of a division, then the merger with Maven), Harvest Natural Resources (sales of two
holdings), Hennessy Capital II (USI, then Daseke), Cambridge Capital (Parakou, then Ability) and
Falcon Minerals, later Sitio Royalties (Desert Peak, then Brigham). The filings were not searched
for others. The column `accession` separates the two proxies.

### Joint proxies

In many mergers of two listed companies both file the same document, the joint proxy, under their
own CIK. Two deals are joined if filings of different companies are at most seven days apart and
agree in at least 80% of their long paragraphs: the paragraphs of more than 200 characters are
hashed, and the similarity is the number of common hashes divided by the number of all hashes
(`deals.py`, `join_deals`). This joins 149 deals into 73, so that 2,925 deals become 2,849. The rule
separates clearly: every joined pair has a similarity of at least 0.89, the next pair has 0.65.

- Partnerships of one sponsor that are taken over at the same time with separate proxies of similar
  wording stay separate deals, for example the Southwest Royalties partnerships, Kinder Morgan
  Energy Partners and El Paso Pipeline Partners, or Enbridge Energy Partners and Enbridge Energy
  Management. Each has its own price. Passages that the proxies share are then counted in each deal.
- Companies that file one identical document count as one deal even if each has its own vote: the
  three Empire State partnerships, and FS Investment Corporation III and IV with Corporate Capital
  Trust II.

`show`, `search` and `football` find a joint proxy under each company name and symbol.

### Statements in several filings

A statement that several filings of a deal contain is stored once, with `n_filings` counting the
filings. It is the same statement if field, values and snippet agree. The attributes of the first
filing are kept, because target and acquirer can be read differently in the two copies of a joint
proxy (298 facts in 22 deals). Within one filing two facts are the same only if the attributes agree
as well.

The current proxy of a deal is the latest one, where the copies of a joint proxy count as one
version. The column `current` marks the facts that it contains (`versions.py`). Outputs and analyses
that compare a cash offer with value ranges use the current proxy only. A price that only an earlier
proxy states is named as such: the offer for LaSalle Hotel Properties was $33.50 in cash in the
proxy of July 2018, and the proxy of October 2018 proposes another merger.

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
  or tax assets alone, accretion, the value of the consideration where the sentence or the table
  header names it (exceptions under [Corrections](#corrections));
- amounts without cents that are far above every share price of the filing: columns in millions or
  dollars per acre whose unit is not stated next to the value. The scale is the 95th percentile of
  the filing's dollar amounts written with cents; three times that level excludes a value,
  unless its sentence states a value per share directly before it;
- a table value that repeats a sentence of the same advisor (`table_copy`);
- everything outside the opinion sections, so bids and preliminary values in the background
  section are not part of the data.

Values of the type `other` are much less reliable than those of the named analyses. An automated
reader examined a sample after the extractor was fixed: about four in ten were no result of a
valuation, but values of the consideration, assumed takeover prices or prices of past purchases. No
person checked the sample. The analyses in section 7 do not use them, and aggregations should filter
by `analysis`.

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
`fee_total` and `fee_opinion`. Rules are meant to leave out retainers, signing fees, expense
reimbursements, financing roles, termination fees, earlier engagements and payments to companies
that are not advisors, but they do not catch every case. In a blank-check merger the sentence
itself must name the advisor. Fees are the weakest of the frequent fields: when an automated reader
later compared 40 randomly drawn total fees with the filings, 6 were wrong. No person repeated this
check.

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

Links to values from sentences carry a text fragment, with which a browser opens the filing at the
sentence. `scripts/check_links.py` opens local copies of the cached filings in Chrome. Of 150
randomly drawn values, 128 stand in sentences and 22 in tables. 125 of the 128 opened at the
sentence: one has no fragment, and for two the browser did not find the text. Of the 22 from
tables, 5 opened at the row; nearly all others link to the top of the filing by design. The links
were not tested on sec.gov.

### Corrections

The extractor reads every filing with the same rules and makes errors. Errors that an automated
reader found in the finished dataset are corrected in a separate step, so that the output of the
extractor and the change stay visible:

- [`data/corrections.csv`](../data/corrections.csv) lists each correction with the fact, the
  attribute, the old value, the new value and the reason. An automated reader checked every
  entry against the filing; no person checked the list.
- `fairness-ledger extract` applies the list after the extraction. The build stops if a listed fact
  does not exist, if its old value differs or if the new value is not one the attribute can take. If
  the catalog holds only some of the filing years, the entries of other filings are skipped and
  counted. `--no-corrections` writes the facts as extracted.
- Values are never changed. A fact whose value is wrong is removed and listed with the reason in
  `data/release/removed_facts.csv`. Corrected facts name the extracted value in the column
  `corrected`, for example `subject=acquirer`. `fairness-ledger verify` checks them against the field
  that was extracted.

The list has 1204 entries for 1198 facts in 394 filings: 644 change the valued company, 183 the type
of analysis, 30 the field, 4 the advisor and 3 the metric, and 340 facts are removed. Most of the
removed facts are amounts filed as values per share: equity values in millions, values per square
foot or per barrel, share counts, closing prices, and 72 values of the merger consideration. Six
corrected facts turned out to repeat another fact and are stored once.

The filings were not reread completely. The corrections come from checks of suspicious patterns and
from samples, so similar errors remain. Known ones:

- the valued company in proxies whose tables show both parties side by side;
- values of parts of a company (segments, tax assets) stated per share, which are listed like values
  of the whole company;
- values of the merger consideration: those that a search found under the label `target` were read and
  removed, those under `pro_forma`, `acquirer` or `unspecified` remain in the data;
- total fees in wordings that leave open whether an amount is the total or the opinion fee.

The 40 filings of the second holdout are not corrected. Their errors are listed in
[`gold/holdout2/audit.md`](../gold/holdout2/audit.md) and remain in the data. The scores in
section 6 are computed from the output of the extractor and do not use the corrections.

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
  three times the cash offer price of the current proxy;
- `subject_doubtful`: the valued company may be another one. The flag marks facts about the acquirer
  in deals without any fact about the target, and values per share of the acquirer or the combined
  company whose midpoint lies between half and twice the cash offer price.

A flag marks a value for reading, not an error. Reserve-based valuations of oil and gas companies,
for example, state discount rates of 8% to 35% by reserve category.

`subject_doubtful` marked 939 facts in 142 deals before the corrections. Outside the second holdout
an automated reader compared all of them with the filing (924 facts in 137 deals), no person did:
the valued company was wrong for 516 facts (56%), in 65 deals for all marked facts and in 47 for
some; 28 further facts were no value of a company. The first pattern was wrong for 54% of its facts,
the second for 74%. These facts are corrected or removed. 91 of the 516 wrong ones were found only
in a second reading, after an independent check had contradicted the first, so single errors may
remain. The flag still marks 152 facts in 33 deals: 15 facts in 5 deals of the second holdout, which
are not corrected, and 137 facts that the second reading confirmed, mostly in proxies filed by the
acquirer, whose bank values the acquirer.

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
over the corpus.

## 6. Gold set and evaluation

A label is `field|low|high|advisor|analysis|subject|metric|date|quote`, where `quote` is a
verbatim phrase of the filing that contains the value (its location in the text is the label's
span). `docs/annotation_guide.md` lists the rules. `scripts/annotation_pack.py` prints a reading
pack: heading-like lines and every sentence with a valuation cue and a number, found with the
text conversion and generic regular expressions but without the extractor.

Three splits are scored separately:

- `holdout2`, 40 filings that were not read during development. Only this split estimates the
  accuracy of version 0.2.0. Its labels are hashed (`scripts/freeze_split.py`), and the evaluation
  refuses to run if they differ from the hash;
- `dev`, 25 filings that were read while the grammar was written;
- `dev2`, 30 filings that were the holdout of version 0.1.0. Their labels were hashed before the
  only evaluation with that version. The first-run scores and the unchanged labels are kept in
  `gold/holdout_v1` and in `docs/results.json` (`gold.holdout_v1_published`). The errors were then
  used to improve the extractor.

`dev` and `dev2` are a check against regressions only. Their labels were written once, in the course of developing the extractor, and revised for version 0.2.0, because the definitions became wider (values per
share of all analyses) and more exact (fees, offer price). Many of the added values per share were
taken over from the extractor's output after an automated reader had checked each in the filing.

### Scoring rule

A predicted fact matches a gold fact of the same filing if field and both values are equal and,
where both name an advisor, the advisor is the same. A fact that the filing states several times
counts once. Correct restatements are reported separately (`restated`) and are neither right nor
wrong. The rule of version 0.1.0, one-to-one matching with overlapping spans in which every
statement counts, is reported next to it (`strict`) so that both versions can be compared.

Precision is $TP/(TP+FP)$ and recall $TP/(TP+FN)$, both with Wilson intervals. Facts of one filing
share its wording and are right or wrong together, so a bootstrap over filings gives a second,
usually wider interval. Attribute accuracy (advisor, analysis, subject, metric, valuation date) is
computed on matched facts.

### Second holdout

**Filings.** A simple random draw within five periods (seed 20261227), 8 filings from each and at
most one per deal, from the filings that had not been read. Seventeen of the first 40 drawn filings
were replaced before the scoring by the next filings of the same period in the order of the draw:
sixteen had been read during development in the meantime, and of one another filing of the same deal
had been read. `gold/holdout2/draw.csv` lists every drawn filing with its use, and
`scripts/draw_holdout2.py` repeats the draw. The holdout therefore represents filings outside the
development; 962 of the 2,967 filings had been read by then (`gold/dev_pool.txt`). Filings that an
automated reader opened later, to check and correct the finished release, are listed in
`gold/read_after_freeze.txt`; they did not influence the extractor and are left out when a further
holdout is drawn.

**Labels.** Two automated readers, independent of each other and of the extractor, labelled each
filing from its text; a third automated reader decided the differences against the filing and the
written rulings (`gold/holdout2/rulings.md`). No person annotated the filings. The readers are
general-purpose text-reading programs that worked from the written guide, not rules written for this
project. They rest on the same kind of technology, so errors common to them are possible and would
not show in their agreement. One of the two readers knew the rulings when it labelled the seventeen
replacements. The readers' own labels are in `gold/holdout2/reader_a` and `reader_b`. 475 facts are
in both sets, 21 only in the first and 29 only in the second: 90.5% of all facts were found by both.
For the facts in both, the readers agree on the advisor and the valued company throughout and on the
type of analysis in 96.4%. They agree least on contingent fees (12 of 24 facts in both sets).
`scripts/agreement.py` prints the comparison.

**Scores.** The extractor was frozen (commit `41a4a64`) and scored once. The scores belong to the
extraction before the [corrections](#corrections), and no filing of the holdout was corrected.

- All fields: precision 94.5% (95% interval 92.0% to 96.3%), recall 86.9% (83.6% to 89.6%); 496
  labels, 431 found, 25 extra, 65 missed. Resampling filings instead of facts gives 91.5% to 96.6%
  and 79.1% to 91.9%.
- Discount rates, terminal growth rates and exit multiples together: precision 93.1% (87.4% to
  96.3%), recall 81.8% (74.8% to 87.1%).
- Values per share: precision 97.0%, recall 90.7%.
- Attributes of the matched facts: advisor 98.3%, valued company 90.2%, type of analysis 88.2%.

**Comparison with version 0.1.0.** `gold/holdout2/predictions_0.1.0.json` holds what the extractor of
version 0.1.0 (commit `eb924ea`) finds in the same cached filings. Under the present labels and
scoring rule its precision is 90.4% and its recall 49.4%. About a third of the labels are values per share
from analyses that version 0.1.0 did not read by definition (trading multiples, precedent
transactions, premiums and others). Without them its recall is 72.5%, against 85.1% for version
0.2.0. The advisor is right in 94.4% instead of 98.3% of the matched facts and the valued company in
75.3% instead of 90.2%. For the three fields discount rate, terminal growth and exit multiple there
is practically no change: precision 94.4% then and 93.1% now, recall 80.4% then and 81.8% now.

<!-- history -->
Version 0.1.0 had published a precision of 99.1%, 100% and 100% for these three fields on its own
holdout, whose labels were written in the course of developing the extractor; the figures measured here, with
labels independent of the extractor, are lower and are the ones to use.
<!-- /history -->

**Weak spots.** [`gold/holdout2/audit.md`](../gold/holdout2/audit.md) lists every error with its
cause. An automated reader wrote it after the scoring; no person checked the classification.

- Exit multiples: recall 62.2%. Missed are multiples applied to a future year without the word
  "exit" or "terminal" next to them, multiples stated as a percentage of book value, and values far
  from their term, as in "exit multiple range, based on its professional judgment, of 6.5x to 7.5x".
  Such insertions cause nine of all misses.
- Implied exit multiples: none of the 4 labels found, and all 3 extracted values wrong. The missed
  ones stand in one proxy after a long insertion; the wrong ones are applied exit multiples.
- Contingent fees: 5 of 8 labels found, 2 extra values. The wording often leaves open whether an
  amount is a total or a contingent fee. Fee wording causes seven misses over all fee fields.
- Tables: thirteen of the 23 missed values per share stand in one proxy, in cells without a dollar
  sign under a header with "($)".
- Another seven misses are values that were read but stored under another field or bank; each also
  counts as an extra fact.

**Limits.** One overlap was found after the scoring. The filing `0001193125-22-304884` (Ouster) is a
joint proxy, and one table row of the same text, filed by the other party, had been read during
development. Without this filing precision is 94.4% and recall 87.0%; for the three key fields 92.4%
and 82.1%.

The labelling rules were known while the extractor was developed, the labels were not.
The last changes to the extractor were made after the first labels had been written and before the
scoring; according to the audit, the labels were not consulted for them.
One example in the rules, a multiple stated as a percentage of tangible book value, came from a
filing of the holdout; all four labels of this kind were missed, so no matched fact depends on it.
Values that both the labels and the extractor omit are invisible in the scores. The number of labels
is small for some fields, and the facts of one filing are not independent of each other.

## 7. Analyses

All four are descriptive.

**Bank disagreement.** The unit is (deal, advisor). Each advisor's value is the median midpoint of
its target-standalone DCF facts; the statistic is the absolute difference of two advisors' values
within a deal, one row per advisor pair. Two advisors are compared only if one proxy, or the two
copies of a joint proxy, states ranges of both. The interval for the median resamples deals.

**Implied growth.** An analysis unit is a (deal, advisor, subject) with an exit-multiple DCF. It is
covered if an implied-growth fact of the same filing, advisor and subject lies within 6,000
characters of one of its exit multiples. The share above a bound is computed over covered units only
and reported next to the coverage. The coverage says for how many of the extracted exit-multiple
DCFs a rate was found, not how many banks state one: the extraction misses some rates. The reference
bound of 4% is a nominal long-run growth ceiling (long-run real growth of about 2% plus 2%
inflation); 3, 5 and 6% are reported for sensitivity.

**Market practice.** One observation per non-financial deal: the median midpoint of its
target-standalone DCF discount rates, and of its terminal growth rates, matched to the
last DGS10 observation on or before the first filing date. The pass-through slope is
the OLS slope of the discount rate on the yield, pooled and with SIC two-digit fixed
effects. The confidence interval is a year-block bootstrap: filing years are resampled
with replacement and the slope is recomputed on the resampled deals. The slope is also given for
proxies filed up to 2021 and from 2022, when the yield left its earlier range. The estimate is
descriptive: deal selection, composition and the timing of disclosure all vary with
rates.

**Offer against the advisors' ranges.** The unit is (deal, analysis type) for the types `dcf`,
`comps` and `precedents`. Offer and ranges come from the current proxy of the deal. Included are
deals with exactly one cash offer price and at least one range of values per share for the target
alone, from an opinion section and attributed to a named advisor. Point values are left out, and the
same range of the same advisor counts once. A deal with several ranges of one type (two advisors,
two sets of projections) is represented by the range from the median lower end to the median upper
end. The offer lies below, inside (ends included) or above that range. Shares count each deal once,
and their intervals resample deals. Two variants are reported: deals with exactly one range of the
type, and deals with a range of all three types. The sample contains only transactions that reached
a definitive proxy with a fairness opinion, so the shares do not describe offers in general.