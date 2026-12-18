# Limitations

This project shows how a mortgage stress test is put together and how the pieces
interact. It does **not** estimate what would happen to any real lender. The numbers
are only as good as the assumptions below, most of which are judgement calls written
down beside the code so they can be challenged. Read them before reading any result.

## 1. The data is synthetic

* **The loan book is made up.** 50,000 loans, borrowers and properties are generated
  from a fixed seed (`data_generation/generate_sa_mortgages.py`). Distributions are
  calibrated to broad public anchors (cash rate, SA unemployment, house-price trend,
  typical LVR and serviceability limits), but no real lending data is used, and some
  anchors are unsourced estimates (for example the Adelaide median dwelling value).
* **The geography is real, the suburb drivers are not.** Every loan sits in a real ABS
  SA2 area, but each SA2's price level, house-price sensitivity, unemployment rate and
  "maturity" (how established its owners are) are synthetic draws designed to average
  to the SA4 calibration. The map therefore shows *where the assumptions put the risk*,
  not where risk really is. Real Census and Small Area Labour Markets data can be
  dropped in with `build_sa2_areas.py --inputs`; the `source` column records which
  values were real.
* **Some patterns are designed in.** Outer, less established suburbs are given younger
  borrowers, more first home buyers, newer loans and higher LVRs, because real books
  look like that. The risk layering the stress test "finds" was partly put there on
  purpose so the engine had something realistic to find.
* Known gaps in the book: debt-to-income runs lower than national figures (the
  serviceability cap binds), and the `postcode` column is not reconciled with the SA2.

## 2. The models are placeholders

* **PD** (`stress_engine/pd_model.py`) is a logistic model with **hand-set coefficients**,
  each with a written reason in `pd_config.json`, and an intercept solved so the book
  has a 1% 12-month PD today. It is not fitted to default data. It sits behind a small
  interface so an estimated model can be swapped in.
* **EAD and LGD** (`stress_engine/lgd_ead.py`) are also placeholders: the cure rate,
  forced-sale probability, sale discounts, costs, workout time and mortgage insurance
  payout rate are judgement calls in `lgd_ead_config.json`.
* **No back-test.** With synthetic data there are no observed defaults or losses to
  compare against. On real data the models would need back-testing against a past
  downturn before any stress number could be trusted.
* The challenge tests (`stress_engine/challenge.py`) rank which judgement calls matter
  most. They do not validate any of them.

## 3. The balance sheet is static

* **Run-off only.** No new lending, no prepayment or refinancing, no early repayment.
  Loans amortise on schedule; interest-only loans switch to principal and interest at
  expiry; variable rates follow the cash rate.
* **No provisions.** Loss is expected loss (PD x EAD x LGD) as it occurs, not an
  accounting provision (no AASB 9 staging, no forward-looking overlay).
* **Borrower incomes do not move** with inflation or wages; only the job-loss shock
  from local unemployment hits income. The inflation path is set in each scenario but
  is not wired into the models.
* **No feedback loops or management actions.** Forced sales do not push prices down
  further, the bank does not reprice, tighten lending or raise capital, and borrowers
  do not change behaviour beyond what the PD drivers capture.

## 4. The capital view is simplified

* **Mortgage book alone.** The CET1 ratio is the mortgage book's own capital, starting
  at a set ratio, not a bank's: other portfolios, operational and market risk are left out.
* **Simplified IRB.** Risk weights follow a simplified APRA APS 113 residential mortgage
  formula with set multipliers and floors. How far risk weights follow the scenario
  (`pit_weight`) is a judgement call, and the capital result is very sensitive to it.
* **Dashboard-only profit, tax and payout rules.** The dashboard assumes the book earns
  a flat 1% a year before credit losses (not linked to rates or margins), taxes profit
  after losses at 30% (losses carried forward, no tax credit), and pays out capital
  above the starting ratio except while the ratio is below the start, in a quarter with
  an after-tax loss, or for four quarters after it recovers (the payout lock). These
  are simple stand-ins for a bank's earnings and dividend policy. The engine itself
  defaults to no profit, no tax and no payout.

## 5. Scenarios are stories, not probabilities

* Each scenario is one deterministic path. A stress test says how bad a chosen story
  is, not how likely it is. There are no confidence bands, because there is no
  stochastic scenario generator (Monte Carlo was left out by choice).
* The scenarios are calibrated by judgement and loosely shaped on Australian episodes
  (the early 1990s recession, the 2022-23 rate rises). The **Worst** scenario's
  severity is a setting in the code and has been recalibrated during the project, so
  quote its numbers from the current app, not from old screenshots.
* Only three macro variables drive the book: the cash rate, house prices and
  unemployment.

## 6. How it was built

The code was written with an AI assistant (Claude). I directed the work, made the
modelling and design choices, and reviewed each stage; the reasoning for every
assumption is recorded next to it (`*_config.json` files, module docstrings and
[stress_engine/README.md](../stress_engine/README.md)). It is a learning and portfolio
project, not production software, and it has not been independently reviewed.

## What would change with real data

1. Replace the synthetic SA2 drivers with Census dwelling counts and ages, suburb
   median prices and Small Area Labour Markets unemployment (`--inputs`).
2. Fit PD, LGD and EAD on observed defaults and recoveries, and plug them in through
   the existing interfaces (`FunctionPD`, any EAD/LGD object with `predict`).
3. Back-test against a past downturn, then add prepayment, new lending and provisions.
4. Add a stochastic scenario generator to put probabilities on the outcomes.
