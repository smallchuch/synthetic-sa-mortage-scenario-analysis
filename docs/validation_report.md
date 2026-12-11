# Validation report: synthetic SA mortgage book

As at 2026-11-30. 50,000 loans, total balance $18.67bn.

## Portfolio profile

| Metric | Value |
|---|---|
| Average / median current balance | $373,480 / $310,781 |
| Median indexed property value | $613,000 |
| Investor share (by count) | 29.5% |
| Interest-only share | 6.0% |
| Fixed-rate share | 4.3% |
| Fixed loans expiring within 12 months | 1.6% |
| Average interest rate (variable / fixed) | 6.85% / 5.54% |
| First home buyers | 21.5% |
| Mean current LVR | 0.55 |
| Current LVR > 80% / > 100% | 18.6% / 1.2% |
| Median gross DSR (repayment / gross income) | 26.4% |
| DSR > 35% | 16.8% |
| DTI >= 6 | 0.6% |
| 30+ days arrears / 90+ days arrears | 1.2% / 0.6% |
| Hardship flag | 0.9% |

## SA2 geography

174 SA2s in the driver table, 174 hold at least one loan. Driver source: dwellings=equal;price=synthetic;unemployment=synthetic;hpi_beta=synthetic;maturity=synthetic.

| Across SA2s (10th pct / median / 90th pct) | Value |
|---|---|
| Loans per SA2 | 157 / 320 / 404 |
| Median property value ($k) | 354 / 553 / 975 |
| Price relative to Adelaide median (driver) | 0.46 / 0.78 / 1.41 |
| Unemployment rate now, % (driver) | 3.31 / 4.60 / 6.57 |
| HPI beta (driver) | 0.88 / 1.06 / 1.24 |
| Mean current LVR | 0.46 / 0.53 / 0.63 |

## SA4 rollup

| SA4 | Loans | Median value | Median balance | Mean LVR | 30+ arrears |
|---|---|---|---|---|---|
| Adelaide - Central and Hills | 8,569 | $954,000 | $436,123 | 0.50 | 0.9% |
| Adelaide - North | 13,344 | $522,000 | $290,126 | 0.59 | 1.7% |
| Adelaide - South | 10,955 | $675,000 | $352,609 | 0.56 | 1.1% |
| Adelaide - West | 7,099 | $723,000 | $360,508 | 0.54 | 1.3% |
| Barossa - Yorke - Mid North | 3,467 | $428,000 | $201,716 | 0.51 | 1.0% |
| South Australia - Outback | 1,539 | $335,000 | $156,009 | 0.51 | 0.7% |
| South Australia - South East | 5,027 | $446,000 | $219,595 | 0.53 | 0.7% |

## By origination year

| Vintage | Loans | Mean LVR | Median DSR | LVR > 100% |
|---|---|---|---|---|
| 2016 | 1,611 | 0.22 | 15.2% | 0.0% |
| 2017 | 1,727 | 0.24 | 16.4% | 0.0% |
| 2018 | 2,005 | 0.26 | 17.1% | 0.0% |
| 2019 | 2,462 | 0.28 | 18.6% | 0.0% |
| 2020 | 3,479 | 0.34 | 21.1% | 0.0% |
| 2021 | 5,925 | 0.42 | 23.5% | 0.0% |
| 2022 | 5,357 | 0.49 | 25.5% | 0.0% |
| 2023 | 4,966 | 0.58 | 27.6% | 0.0% |
| 2024 | 6,467 | 0.67 | 29.4% | 0.3% |
| 2025 | 8,636 | 0.74 | 30.6% | 3.3% |
| 2026 | 7,365 | 0.75 | 31.3% | 4.3% |

## First-pass scenario sensitivity (static, at each scenario's peak quarter)

Mechanical pass-through only: variable and expiring-fixed loans reprice by the cash-rate change, values move by each SA2's HPI path, and unemployment raises an income-loss probability scaled by each borrower's industry and employment sensitivity. No behavioural or cure modelling yet.

| Scenario | Peak cash rate | Peak SA HPI | Peak SA unemp. | DSR > 40% | LVR > 100% | Income-loss share | Stressed (DSR>40% or income loss) and LVR>90% |
|---|---|---|---|---|---|---|---|
| Baseline | 4.77% | -3.0% | 5.0% | 2.4% | 3.1% | 1.2% | 0.4% |
| Rates +100bp | 5.85% | -5.0% | 5.2% | 11.9% | 4.8% | 1.5% | 3.3% |
| Rates +200bp | 6.85% | -10.0% | 5.6% | 24.1% | 9.7% | 2.0% | 8.1% |
| House prices -15% | 4.85% | -15.0% | 5.3% | 2.7% | 14.5% | 1.6% | 1.0% |
| House prices -30% | 4.85% | -30.0% | 6.0% | 2.7% | 30.9% | 2.6% | 2.1% |
| Unemployment 8% | 4.60% | -12.0% | 8.0% | 1.9% | 11.6% | 5.8% | 1.6% |
| Severe combined downturn | 5.85% | -35.0% | 10.0% | 12.2% | 37.2% | 9.2% | 11.7% |

## Risk layering by suburb maturity

SA2s split into five equal-loan groups by `maturity` (1 = young, recent-buyer suburbs; 5 = established, older-owner suburbs). Risks that compound in a downturn should cluster in group 1.

| Maturity group | Loans | Mean age | First home buyers | Loans from 2024+ | Mean LVR | Local unemployment | Severe: stressed and LVR > 90% (share of balance) |
|---|---|---|---|---|---|---|---|
| 1 | 10,000 | 36 | 38.8% | 56.3% | 0.64 | 6.2% | 22.5% |
| 2 | 10,000 | 40 | 25.2% | 48.8% | 0.58 | 5.1% | 19.1% |
| 3 | 10,000 | 43 | 19.5% | 43.9% | 0.54 | 4.5% | 16.3% |
| 4 | 10,000 | 46 | 14.1% | 40.6% | 0.51 | 4.1% | 14.4% |
| 5 | 10,000 | 49 | 10.0% | 35.0% | 0.47 | 4.1% | 11.7% |

## Where the severe scenario bites: top 10 SA2s

Share of each SA2's balance that is stressed (DSR > 40% or income loss) and LVR > 90% at the severe scenario's peak, SA2s with at least 100 loans.

| SA2 | Loans | Balance ($m) | Stressed share of balance |
|---|---|---|---|
| Munno Para West - Angle Vale (402021032) | 386 | 128.7 | 34.8% |
| Gawler - South (402011026) | 369 | 108.8 | 31.8% |
| Parafield (402041042) | 379 | 112.4 | 28.5% |
| Elizabeth East (402021031) | 406 | 95.2 | 27.6% |
| Lewiston - Two Wells (402011027) | 413 | 104.1 | 27.5% |
| Elizabeth (402021030) | 418 | 123.7 | 26.7% |
| Mannum (407031164) | 173 | 35.0 | 25.9% |
| Northgate - Northfield (402031175) | 449 | 140.0 | 25.8% |
| Mitcham (SA) (403031069) | 349 | 140.6 | 24.6% |
| Salisbury North (402041048) | 455 | 133.9 | 24.4% |
