# Validation report: synthetic SA mortgage book

As at 2026-11-30. 50,000 loans, total balance $18.99bn.

## Portfolio profile

| Metric | Value |
|---|---|
| Average / median current balance | $379,764 / $308,509 |
| Median indexed property value | $610,000 |
| Investor share (by count) | 29.5% |
| Interest-only share | 5.9% |
| Fixed-rate share | 4.3% |
| Fixed loans expiring within 12 months | 1.5% |
| Average interest rate (variable / fixed) | 6.85% / 5.51% |
| First home buyers | 22.4% |
| Mean current LVR | 0.55 |
| Current LVR > 80% / > 100% | 18.3% / 1.1% |
| Median gross DSR (repayment / gross income) | 26.2% |
| DSR > 35% | 16.8% |
| DTI >= 6 | 0.6% |
| 30+ days arrears / 90+ days arrears | 1.2% / 0.6% |
| Hardship flag | 0.9% |

## SA2 geography

174 SA2s in the driver table, 174 hold at least one loan. Driver source: dwellings=equal;price=synthetic;unemployment=synthetic;hpi_beta=synthetic.

| Across SA2s (10th pct / median / 90th pct) | Value |
|---|---|
| Loans per SA2 | 165 / 320 / 407 |
| Median property value ($k) | 357 / 556 / 976 |
| Price relative to Adelaide median (driver) | 0.46 / 0.78 / 1.41 |
| Unemployment rate now, % (driver) | 3.31 / 4.60 / 6.57 |
| HPI beta (driver) | 0.88 / 1.06 / 1.24 |
| Mean current LVR | 0.53 / 0.55 / 0.57 |

## SA4 rollup

| SA4 | Loans | Median value | Median balance | Mean LVR | 30+ arrears |
|---|---|---|---|---|---|
| Adelaide - Central and Hills | 8,425 | $939,000 | $492,576 | 0.56 | 0.9% |
| Adelaide - North | 13,540 | $533,000 | $267,135 | 0.54 | 1.5% |
| Adelaide - South | 10,994 | $674,000 | $345,563 | 0.55 | 1.0% |
| Adelaide - West | 6,953 | $716,000 | $364,774 | 0.55 | 1.4% |
| Barossa - Yorke - Mid North | 3,559 | $429,000 | $215,833 | 0.54 | 1.0% |
| South Australia - Outback | 1,477 | $322,000 | $156,764 | 0.52 | 1.1% |
| South Australia - South East | 5,052 | $445,000 | $226,215 | 0.54 | 0.9% |

## By origination year

| Vintage | Loans | Mean LVR | Median DSR | LVR > 100% |
|---|---|---|---|---|
| 2016 | 1,511 | 0.23 | 14.1% | 0.0% |
| 2017 | 1,816 | 0.24 | 15.7% | 0.0% |
| 2018 | 2,005 | 0.26 | 17.1% | 0.0% |
| 2019 | 2,527 | 0.29 | 18.2% | 0.0% |
| 2020 | 3,381 | 0.35 | 20.8% | 0.0% |
| 2021 | 6,026 | 0.43 | 23.4% | 0.0% |
| 2022 | 5,418 | 0.49 | 25.3% | 0.0% |
| 2023 | 4,999 | 0.58 | 27.6% | 0.0% |
| 2024 | 6,396 | 0.67 | 29.4% | 0.4% |
| 2025 | 8,592 | 0.73 | 30.4% | 2.9% |
| 2026 | 7,329 | 0.75 | 31.4% | 3.7% |

## First-pass scenario sensitivity (static, at each scenario's peak quarter)

Mechanical pass-through only: variable and expiring-fixed loans reprice by the cash-rate change, values move by each SA2's HPI path, and unemployment raises an income-loss probability scaled by each borrower's industry and employment sensitivity. No behavioural or cure modelling yet.

| Scenario | Peak cash rate | Peak SA HPI | Peak SA unemp. | DSR > 40% | LVR > 100% | Income-loss share | Stressed (DSR>40% or income loss) and LVR>90% |
|---|---|---|---|---|---|---|---|
| Baseline | 4.77% | -3.0% | 5.0% | 2.3% | 2.8% | 1.2% | 0.4% |
| Rates +100bp | 5.85% | -5.0% | 5.2% | 11.7% | 4.4% | 1.5% | 3.2% |
| Rates +200bp | 6.85% | -10.0% | 5.6% | 23.9% | 9.1% | 2.0% | 8.0% |
| House prices -15% | 4.85% | -15.0% | 5.3% | 2.6% | 14.1% | 1.6% | 0.8% |
| House prices -30% | 4.85% | -30.0% | 6.0% | 2.6% | 30.9% | 2.6% | 2.0% |
| Unemployment 8% | 4.60% | -12.0% | 8.0% | 1.8% | 11.0% | 5.8% | 1.4% |
| Severe combined downturn | 5.85% | -35.0% | 10.0% | 12.1% | 37.3% | 9.2% | 11.7% |

## Where the severe scenario bites: top 10 SA2s

Share of each SA2's balance that is stressed (DSR > 40% or income loss) and LVR > 90% at the severe scenario's peak, SA2s with at least 100 loans.

| SA2 | Loans | Balance ($m) | Stressed share of balance |
|---|---|---|---|
| Lewiston - Two Wells (402011027) | 413 | 92.3 | 26.3% |
| Marino - Seaview Downs (403021060) | 337 | 161.4 | 24.9% |
| Torrens Island (404021103) | 354 | 93.5 | 23.6% |
| Northgate - Northfield (402031175) | 375 | 116.8 | 23.6% |
| Elizabeth (402021030) | 437 | 117.7 | 23.4% |
| Gawler - South (402011026) | 421 | 103.4 | 23.3% |
| Munno Para West - Angle Vale (402021032) | 392 | 111.0 | 22.8% |
| Fulham (404031105) | 343 | 129.3 | 22.7% |
| Hackham - Onkaparinga Hills (403041078) | 297 | 133.4 | 22.7% |
| Port Augusta (406021142) | 102 | 19.8 | 22.6% |
