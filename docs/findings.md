# Findings

All numbers come from [`results.json`](results.json), which `scripts/run_analyses.py` writes; `scripts/check_readme.py` compares them with this text. The basis is 2,967 merger proxies (form DEFM14A) filed 2012 to 2025, that is 2,925 deals and 46,045 facts. All analyses describe what banks disclose; none of them is causal. Definitions: [methodology.md](methodology.md).

## Banks disagree about the same company

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/disagreement-dark.png">
  <img alt="Bar chart: distribution of the difference between two advisors' discount-rate midpoints for the same company" src="figures/disagreement-light.png">
</picture>

When two advisors value the same company in the same proxy, the midpoints of their discount rates differ by 0.68 percentage points at the median; 40% of the pairs differ by 1 point or more and 16% by 2 points or more (698 pairs in 465 deals). Terminal growth rates differ by 0.250 points at the median (202 pairs).

A proxy can state several ranges per advisor, for example for two forecast cases. If only advisors with a single stated range are compared, the median difference is 0.62 points (495 pairs).

## Discount rates follow interest rates, partly

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/market-practice-dark.png">
  <img alt="Line chart: median discount rate, terminal growth rate and ten-year Treasury yield by filing year" src="figures/market-practice-light.png">
</picture>

A ten-year Treasury yield that is one percentage point higher goes with a discount rate that is 0.74 points higher (1,486 non-financial deals, 95% interval 0.44 to 0.95, resampling filing years), and 0.69 within industries. The median rose from 9.8% in 2021 to 12.5% in 2023. Terminal growth rates do not follow the yield (slope -0.08, 812 deals).

Gormsen and Huber (2023) study a different object, the discount rates managers use inside firms. They also find that these rates move less than one for one with the cost of capital.

## Exit multiples can imply high perpetual growth

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/implied-growth-dark.png">
  <img alt="Cumulative distribution: perpetual growth rates implied by exit multiples, with the share above 5.8% a year" src="figures/implied-growth-light.png">
</picture>

A discounted cash flow analysis (DCF) can end with a multiple of the last year's earnings instead of a growth rate. Such a multiple implies a perpetual growth rate, but only 118 of 1,801 exit-multiple DCFs (6.6%) disclose it. The high end of the disclosed range is above 4% a year in 47% of them, the midpoint in 31%. The reference of 4% stands for long-run nominal growth. The subset is small and may not be representative.

## Extraction quality

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/extraction-quality-dark.png">
  <img alt="Bar chart: precision and recall of the extraction by field on held-out and development filings" src="figures/extraction-quality-light.png">
</picture>

Precision is the share of extracted values that are correct, recall the share of stated values that are found. The numbers and the accuracy of the assigned bank and company are in the [README](../README.md#validation); the evaluation is described in [methodology.md](methodology.md#6-gold-set-and-evaluation).

## Reference

- Gormsen, N. J. and Huber, K. (2023). Corporate discount rates. NBER Working Paper 31329.
