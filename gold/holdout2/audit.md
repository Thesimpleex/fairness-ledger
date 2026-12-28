# Audit of the second holdout

This note explains the errors of the first and only scoring run on the second holdout: 40 filings, 496 labelled facts, 431 matched, 25 extra, 65 missed (precision 94.5%, recall 86.9%). It was made after the scoring by an automated reader that wrote neither the labels nor the extractor; no person checked the classification. Scores and extractor were not changed in response. Each passage was read in the full text of the filing and judged by the annotation guide and the rulings.

## Extra facts (25)

- extractor error: 13
- valid value that the labels omit (label error): 0
- definitional ambiguity: 5
- right value with a wrong bank or field, counted as extra and as missed: 7

### Extractor error (13)

- `0001104659-22-130575` discount rate 15–30%: "Gesher management selected"; rates of management are not labelled (ruling 3).
- `0001104659-25-019805` value per share $4.29–6.23: "$4.29 to $6.23 to $8.18"; the upper end is cut off.
- `0001140361-21-013529` total fee $0.1 million: "one-time $100,000 cash fee plus"; a part, not the total.
- `0001140361-22-019617` value per share $129.00–171.75: "present value [...] of such target stock price range"; analyst price targets.
- `0001144204-14-001326` total fee $0.25 million: paid on completion of the "market-check"; one of four instalments.
- `0001144204-15-045881` total fee $0.25 million: "for rendering its opinion"; the opinion fee, next to a transaction fee of $1.25 million.
- `0001193125-16-752346` terminal growth 3.0%: "management of the Company's estimates"; the bank applied 2.5% to 3.5%.
- `0001193125-17-304638` value per share $30.00–35.00: "research analyst reports"; analyst price targets.
- `0001193125-20-310742` value per share $9.00–13.00 (Parsley): "Aggregate Value to Proved Reserves (Boe)"; dollars per barrel of reserves.
- `0001193125-20-310742` value per share $9.00–13.00 (Pioneer): the same row in the table of the other company.
- `0001193125-20-310742` exit multiple 0.069–0.170x: "Implied Exchange Ratio"; an exchange ratio.
- `0001193125-22-027068` value per share $15.64–20.15: "will be $15.64 and $20.15, respectively"; net asset values of two companies, not a range.
- `0001193125-25-251559` terminal growth 2.0%: "2.0%~4.0%"; only the lower end was read.

### Definitional ambiguity (5)

- `0001140361-19-011648` discount rates 11.6% and 9.2% (two facts): "a high and low WACC [...] of 11.60% and 9.20%"; the label is one range, the guide also allows one fact per listed rate.
- `0001144204-15-045881` contingent fee $0.5 million: "$500,000 of such fee will be payable in cash"; a part of a fee that depends on closing as a whole.
- `0001213900-19-007724` discount rate 7.5–8.3% and terminal growth 1.5–2.5% (two facts): "a discounted cash flow analysis of Ranpak implied"; listed among the reasons of the board, the author of the analysis is not named.

### Right value, wrong bank or field (7)

- `0001140361-21-013529` 0.6–1.0x and `0001193125-22-027068` 0.90–1.10x (two facts): "implied terminal values [...] by applying a terminal multiple range"; an applied exit multiple, read as implied multiple.
- `0001193125-17-263649` discount rate 17.0% and value per share $16.50–23.25: analyses of Rothschild, credited to the research house Craig-Hallum named in the text before them.
- `0001193125-17-263649` $3.5 million "upon consummation of the merger": labelled contingent fee, read as total fee.
- `0001193125-22-304884` $4.0 million "Additional compensation": labelled total fee because the opinion fee is credited against it, read as contingent fee.

## Missed facts (65)

By wording or layout. The extractor recorded a reason for four of them; the other causes are inferred from the text.

- 13: per-share values in table cells without a dollar sign, "($)" stands only in the column head (`0001193125-21-218669`).
- 9: long insertion between the term and the value, as in "exit multiple range, based on its professional judgment, of 6.5x to 7.5x" (`0001193125-20-310742` 4, `0001193125-22-304884` 3, `0001047469-13-003323` 2).
- 7: counted under another field (5) or bank (2), listed above (`0001193125-17-263649` 3, `0001193125-22-027068` 2, `0001140361-21-013529` 1, `0001193125-22-304884` 1).
- 7: fee wording, among them a minimum fee, "for which it will be paid" and "an additional fee" (`0001144204-19-034005` 2, `0001140361-21-013529`, `0001144204-13-027503`, `0001193125-14-030663`, `0001193125-20-310742`, `0001193125-23-220091` 1 each).
- 5: multiple applied to a future year without the word "exit" or "terminal" next to it (`0001193125-21-218669` 2, `0001140361-25-015824`, `0001144204-13-027503`, `0001193125-17-263649` 1 each).
- 5: discount rate not named as such at the value: "a selected range of 9.0% to 11.0%" (`0001047469-19-000519` 3) and "discount date range", a slip in the filing (`0001193125-18-323836` 2).
- 4: multiple stated as a percentage of book value (`0001047469-19-000519` 2, `0001193125-14-436400` 2).
- 4: form of the range: reversed "14.5% to 13.5%" (`0001354488-15-004205`), tilde (`0001193125-25-251559`), three points (`0001104659-25-019805`), "high and low" (`0001140361-19-011648`).
- 4: single values per share in a sentence instead of a range (`0001144204-19-034005`).
- 2: lowest and highest value of a sensitivity grid (`0001193125-14-436400`).
- 2: first row of a table whose header also names exchange ratios (`0001193125-19-018615`, `0001193125-22-304884`).
- 3: single cases: second range of a list (implied growth, `0001047469-13-003323`), "US$6.69" as offer price (`0001144204-14-001326`), growth of -70% to -30% outside the plausibility bounds (`0001193125-22-215131`).

Filings with several misses: `0001193125-21-218669` 15; `0001144204-19-034005` 6; `0001047469-19-000519`, `0001193125-20-310742` and `0001193125-22-304884` 5 each; `0001193125-14-436400` and `0001193125-17-263649` 4 each; `0001047469-13-003323` 3; `0001140361-21-013529`, `0001144204-13-027503`, `0001193125-18-323836` and `0001193125-22-027068` 2 each. Ten filings have one miss.

Label check: all 65 values stand in the text as labelled, and none is a clear label error. Seven are debatable: the $3.5 and $4.0 million fees (total or contingent), the $0.25 million fee in `0001140361-21-013529` (work for an earlier sale process), $36.93 in `0001144204-19-034005` (estimated proceeds, given "for reference"), the two grids, and the 9.2–11.6% range discussed above.

## Effect of corrected labels

- Clear label errors only: there are none, so nothing changes (431 matched, 25 extra, 65 missed).
- For information, if all five ambiguous extras were accepted and the 9.2–11.6% label were split into two rates: 436 matched, 20 extra, 64 missed; precision 95.6%, recall 87.2%. Key fields: 125, 5, 26; 96.2% and 82.8% instead of 93.1% and 81.8%.
- One filing causes 15 of the 65 misses. Without `0001193125-21-218669` recall would be 89.5% (424 of 474) and precision 94.4%.

The published score remains that of the first run.

## Limits

- Facts that both the labels and the extractor omit are invisible here; recall is relative to the labels.
- The rules of the labels were known when the extractor was developed, the labels were not. The last changes to the extractor (commit `41a4a64`) were made after the first labels had been written and before the run; the log of that work contains none of the 40 accession numbers and no access to the label files. One example in the rules (75% to 150% of tangible book value, ruling 4) came from a filing of the holdout, `0001193125-14-436400`, and also stands in the source and a test. All four labels of this kind were missed, so no matched fact depends on it.
- 17 of the first 40 drawn filings were replaced by reserves of the draw before the run: 16 had been read during development, and of one (`0001628280-24-014367`) another filing of the same deal had been read.
- One overlap was found only after the run: `0001193125-22-304884` (Ouster) is a joint proxy, and one table row of the same text, filed by the other party as `0001193125-22-301091`, had been printed during development. Without this filing precision is 94.4% and recall 87.0% (402 matched, 24 extra, 60 missed); for the key fields 92.4% and 82.1%.
