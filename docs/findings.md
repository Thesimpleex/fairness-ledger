# Findings

All numbers come from [`results.json`](results.json), which `scripts/run_analyses.py` writes; `scripts/check_readme.py` compares them with this text. The basis is 2,967 merger proxies (form DEFM14A) filed 2012 to 2025, that is 2,849 deals and 43,080 facts. All analyses describe what banks disclose; none of them is causal. Definitions: [methodology.md](methodology.md).

## Banks disagree about the same company

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/disagreement-dark.png">
  <img alt="Bar chart: distribution of the difference between two advisors' discount-rate midpoints for the same company" src="figures/disagreement-light.png">
</picture>

When two advisors value the same company in the same proxy, the midpoints of their discount rates differ by 0.65 percentage points at the median; 39% of the pairs differ by 1 point or more and 16% by 2 points or more (637 pairs in 439 deals). Terminal growth rates differ by 0.250 points at the median (183 pairs).

A proxy can state several ranges per advisor, for example for two forecast cases. If only advisors with a single stated range are compared, the median difference is 0.60 points (445 pairs).

## Cash offers sit high in the advisors' ranges

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/offer-vs-ranges-dark.png">
  <img alt="Left: share of deals with the cash offer below, inside and above the advisors' range, by type of analysis. Right: offer relative to the midpoint of the range" src="figures/offer-vs-ranges-light.png">
</picture>

In 818 deals the proxy states a cash offer and a DCF range for the target. The offer lies inside this range in 70% of the deals, above it in 28% and below it in 2%. Relative to the offer, ranges from precedent transactions are lower (57% inside, 39% above, 665 deals) and ranges from trading multiples of peers lower still (38% inside, 61% above, 689 deals). At the median the offer is 7%, 11% and 22% above the midpoint of the three ranges. Trading multiples contain no control premium, so an offer above the range of comparable companies is expected. The order is the same in the 547 deals that state all three types.

**Selection.** The sample contains only deals paid entirely in cash that reached a definitive proxy with a fairness opinion. An offer that a bank could not call fair does not appear. The shares do not describe offers in general, and a place inside the range does not show that a price was fair.

**Offers below the DCF range.** All 14 cases were read in the filing by an automated reader; no person checked them:

- In five, the offer is below every DCF range for the whole company: NetSpend, Ramtron, Intricon, ISTA Pharmaceuticals and IntegraMed.
- In eight, the proxy states several forecast cases or methods, and the offer is inside or above at least one of them: UTi, LMI Aerospace, Zipcar, Multiband, Telenav, CynergisTek, Clearwire and Fushi Copperweld.
- In one, the comparison fails: for Verona Pharma, values per American depositary share stand next to a price per ordinary share.

The cases below the other two types of range were not examined one by one.

## Discount rates follow interest rates, partly

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/market-practice-dark.png">
  <img alt="Line chart: median discount rate, terminal growth rate and ten-year Treasury yield by filing year" src="figures/market-practice-light.png">
</picture>

A ten-year Treasury yield that is one percentage point higher goes with a discount rate that is 0.71 points higher (1,481 non-financial deals, 95% interval 0.41 to 0.93, resampling filing years), and 0.66 within industries. The median rose from 9.8% in 2021 to 12.5% in 2023. Terminal growth rates do not follow the yield (slope -0.09, 799 deals).

The yield explains little of the difference between deals: R² is 0.03. The slope also differs by period: 0.45 for proxies filed up to 2021 and 0.90 for those filed from 2022.

<!-- history -->
Version 0.1.0 reported 0.60 for the same slope. The difference comes from the sample, not from the values: for the 1,150 deals in both versions the slope is 0.62 with the old data and 0.64 with the new. 331 deals entered, most of them because a discount rate is now assigned to the target and to a named advisor, and 40 left; 29 further deals of version 0.1.0 were second copies of joint proxies. The estimate therefore depends on which deals are included, and should be read together with its interval.
<!-- /history -->

Gormsen and Huber (2025) study a different object, the discount rates managers use inside firms. They also find that these rates move less than one for one with the cost of capital.

## Exit multiples can imply high perpetual growth

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/implied-growth-dark.png">
  <img alt="Cumulative distribution: perpetual growth rates implied by exit multiples, with the reference of long-run nominal growth" src="figures/implied-growth-light.png">
</picture>

A discounted cash flow analysis (DCF) can end with a multiple of the last year's earnings instead of a growth rate. Such a multiple implies a perpetual growth rate, but only 119 of 1,699 exit-multiple DCFs (7.0%) disclose it. The high end of the disclosed range is above 4% a year in 50% of them, the midpoint in 31%. 72 of the 119 disclosures are by Goldman Sachs, and 42 are not about the target, nearly all of them about the acquirer or the combined company. The result therefore describes the practice of one bank more than that of the market. The reference of 4% stands for long-run nominal growth. The subset is small and may not be representative.

## Extraction quality

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/extraction-quality-dark.png">
  <img alt="Bar chart: precision and recall by field on 40 held-out filings, version 0.2.0 next to version 0.1.0" src="figures/extraction-quality-light.png">
</picture>

Precision is the share of extracted values that are correct, recall the share of stated values that are found. The 40 filings were not read during development. Automated readers labelled them; no person annotated the filings. The scores belong to the extraction before the corrections, and no filing of the holdout was corrected. How they were chosen, how well the readers agree and where the extractor fails is described in [methodology.md](methodology.md#second-holdout), and every error in the [audit](../gold/holdout2/audit.md).

## Earlier studies

Kisgen, Qian and Song (2009) and Cain and Denis (2013) study fairness opinions with private, hand-collected samples. The dataset here is open, and every value can be traced to its place in the filing.

## References

- Cain, M. D. and Denis, D. J. (2013). Information production by investment banks: Evidence from fairness opinions. *Journal of Law and Economics* 56(1), 245-280.
- Gormsen, N. J. and Huber, K. (2025). Corporate discount rates. *American Economic Review* 115(6), 2001-2049.
- Kisgen, D. J., Qian, J. and Song, W. (2009). Are fairness opinions fair? The case of mergers and acquisitions. *Journal of Financial Economics* 91(2), 179-207.
