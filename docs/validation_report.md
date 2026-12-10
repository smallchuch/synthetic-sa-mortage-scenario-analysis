# Validation report: synthetic SA mortgage book

> **Out of date.** This report is from the earlier SA4-driven version of the book. Regenerate it with the Quick start in the README (step 4) and commit the result.

As at 2026-11-30. 50,000 loans, total balance $19.01bn.

## Portfolio profile

| Metric | Value |
|---|---|
| Average / median current balance | $380,209 / $320,604 |
| Median indexed property value | $634,000 |
| Investor share (by count) | 29.5% |
| Interest-only share | 5.9% |
| Fixed-rate share | 4.3% |
| Fixed loans expiring within 12 months | 1.5% |
| Average interest rate (variable / fixed) | 6.85% / 5.51% |
| First home buyers | 22.4% |
| Mean current LVR | 0.55 |
| Current LVR > 80% / > 100% | 18.2% / 1.1% |
| Median gross DSR (repayment / gross income) | 26.7% |
| DSR > 35% | 17.6% |
| DTI >= 6 | 0.5% |
| 30+ days arrears / 90+ days arrears | 1.2% / 0.6% |
| Hardship flag | 0.9% |

## By region

| Region | Loans | Median value | Median balance | Mean LVR | 30+ arrears |
|---|---|---|---|---|---|
| Adelaide - Central and Hills | 8,425 | $958,000 | $502,492 | 0.56 | 1.0% |
| Adelaide - North | 13,540 | $567,000 | $283,124 | 0.54 | 1.4% |
| Adelaide - South | 10,994 | $702,000 | $360,508 | 0.55 | 1.1% |
| Adelaide - West | 6,953 | $739,000 | $379,657 | 0.55 | 1.4% |
| Barossa - Yorke - Mid North | 3,559 | $443,000 | $225,452 | 0.54 | 0.9% |
| South Australia - Outback | 1,477 | $332,000 | $158,723 | 0.52 | 1.1% |
| South Australia - South East | 5,052 | $460,000 | $235,520 | 0.54 | 0.9% |

## By origination year

| Vintage | Loans | Mean LVR | Median DSR | LVR > 100% |
|---|---|---|---|---|
| 2016 | 1,511 | 0.23 | 14.5% | 0.0% |
| 2017 | 1,816 | 0.24 | 16.1% | 0.0% |
| 2018 | 2,005 | 0.26 | 17.4% | 0.0% |
| 2019 | 2,527 | 0.28 | 18.8% | 0.0% |
| 2020 | 3,381 | 0.35 | 21.4% | 0.0% |
| 2021 | 6,026 | 0.43 | 23.8% | 0.0% |
| 2022 | 5,418 | 0.49 | 25.8% | 0.0% |
| 2023 | 4,999 | 0.58 | 27.9% | 0.0% |
| 2024 | 6,396 | 0.67 | 29.8% | 0.4% |
| 2025 | 8,592 | 0.73 | 30.9% | 2.9% |
| 2026 | 7,329 | 0.75 | 31.8% | 3.7% |

## First-pass scenario sensitivity (static, at each scenario's peak quarter)

Mechanical pass-through only: variable and expiring-fixed loans reprice by the cash-rate change, values move by the regional HPI path, and unemployment raises an income-loss probability scaled by each borrower's industry and employment sensitivity. No behavioural or cure modelling yet.

| Scenario | Peak cash rate | Peak SA HPI | Peak SA unemp. | DSR > 40% | LVR > 100% | Income-loss share | Stressed (DSR>40% or income loss) and LVR>90% |
|---|---|---|---|---|---|---|---|
| Baseline | 4.77% | -3.0% | 5.0% | 2.4% | 2.8% | 0.9% | 0.4% |
| Rates +100bp | 5.85% | -5.0% | 5.2% | 12.2% | 4.4% | 1.1% | 3.2% |
| Rates +200bp | 6.85% | -10.0% | 5.6% | 24.8% | 9.0% | 1.7% | 8.2% |
| House prices -15% | 4.85% | -15.0% | 5.3% | 2.7% | 14.0% | 1.3% | 0.8% |
| House prices -30% | 4.85% | -30.0% | 6.0% | 2.7% | 30.9% | 2.4% | 2.0% |
| Unemployment 8% | 4.60% | -12.0% | 8.0% | 1.9% | 11.0% | 5.8% | 1.4% |
| Severe combined downturn | 5.85% | -35.0% | 10.0% | 12.5% | 37.3% | 9.2% | 12.0% |
