# Stress engine

This folder will hold the scenario stress engine, built one stage at a time:

| Stage | What gets built here | Key question it answers |
|---|---|---|
| 1. Scenario design (built) | `scenarios.py` + `scenario_presets.json`: parameterised quarterly paths, presets, SA2 spread | What paths for rates, house prices and unemployment do we test, and why? |
| 2. PD (built, placeholder) | `pd_model.py` + `pd_config.json`: quarterly PD per loan along each scenario path, swappable model | Which borrowers stop paying when repayments rise or income falls? |
| 3. LGD and EAD (built, placeholder) | `lgd_ead.py` + `lgd_ead_config.json`: EAD and LGD per loan per quarter, cure-or-sale LGD on the SA2 house-price path, LMI and guarantee recoveries, swappable models | If they default, how much do we lose? |
| 4. Expected loss and capital view | EL = PD x LGD x EAD, aggregated by segment and SA2 (rolled up to SA4) | How big is the hit, and where is it concentrated? |
| 5. Reporting and challenge | tables, maps (via `mapping/`), sensitivity and back-testing notes | Would a risk committee believe it? |

Every loan carries an ABS SA2 code (`v_loan_book.sa2_code`) and every scenario has
a path per SA2 (`scenario_sa2_paths`), so each stage works at SA2 level and rolls
up to SA4. `mapping/choropleth.py` is the template for mapping any result by SA2.

## Stage 1: scenarios

A scenario is a few parameters per macro variable (peak, quarters to peak,
recovery per quarter, or explicit keypoints). `scenarios.py` turns them into
quarterly paths with pure functions, so a dashboard slider only has to change a
parameter and call `build_paths` again.

| Variable | Slider value means | Starting value (anchor) |
|---|---|---|
| `cash_rate` | change in bp | 4.85% |
| `sa_hpi_change_from_now` | change in SA dwelling values (-0.30 = -30%) | 0 |
| `sa_unemployment_rate` | peak level, % | 4.7% |
| `cpi_inflation` | peak level, % y/y | 4.9% |

```python
from stress_engine import scenarios as sc
cfg = sc.load_config()                                   # anchors + 7 presets from JSON
severe = sc.build_paths(cfg.presets["SEVERE"], cfg.anchors)
mine = sc.customise(cfg.presets["BASE"], sa_unemployment_rate={"peak": 7.5, "quarters_to_peak": 4})
half = sc.blend(sc.build_paths(cfg.presets["BASE"], cfg.anchors), severe, 0.5)   # severity dial
by_sa2 = sc.to_sa2(severe, sa2_areas, cfg.anchors)        # spread to SA2s
print(sc.check(severe))                                  # plausibility notes
```

From the command line: `python stress_engine/scenarios.py --scenario SEVERE --csv output/severe.csv`.
The generator writes the same presets to `scenario_paths` and `scenario_sa2_paths`;
`tests/test_scenarios.py` proves they match the original hand-coded seven exactly.

## Stage 2: probability of default (placeholder model)

**This PD model is a placeholder.** Its coefficients are judgement calls with a
"why" note each in `pd_config.json`, not estimates from real default data. It is
there to show what a PD model does inside a stress test and to feed Stage 3. An
estimated model can be swapped in without touching anything else.

Two halves, kept apart so the model can be replaced:

1. `project_drivers` (model-free): for each performing loan and each of the 12
   quarters, the cash-rate path moves the loan rate (variable now; fixed loans at
   expiry, to the revert rate), the repayment is recalculated (interest-only loans
   switch to P&I at expiry), the balance amortises, the SA2 house-price path
   revalues the property and the SA2 unemployment path sets the job-loss shock.
   Output columns: `rate, repayment, balance, dsr, payment_shock, lvr,
   unemployment_change, unemployment_change_x_sensitivity, buffer_months`, plus
   static borrower fields.
2. A PD model maps those drivers to a quarterly PD. The placeholder `LogisticPD`
   adds up log-odds terms (serviceability, payment shock, unemployment x
   sensitivity, LVR over 80%, negative equity, a negative-equity x cash-flow
   "double trigger", buffer, credit score, employment type, arrears and hardship
   at the start, recent first home buyer). Its intercept is solved so the
   performing book has a 1.0% 12-month PD today.

`run` chains the quarters: each quarterly PD is conditional on surviving to that
quarter, so `cum_pd = 1 - prod(1 - pd_q)`. Loans already 90+ days past due are
defaulted stock and are not projected.

```python
from stress_engine import scenarios as sc, pd_model as pdm
book, areas = pdm.load_book("output/sa_mortgages.sqlite")
cfg = sc.load_config()
model = pdm.LogisticPD.from_config(book=book, areas=areas, anchors=cfg.anchors)   # calibrated
res = pdm.run(book, areas, cfg.presets["SEVERE"], cfg.anchors, model)
res.by_quarter                      # portfolio PD per quarter
res.loan_quarter                    # drivers + pd_q, survival, default_in_q, cum_pd per loan-quarter
model.contributions(res.loan_quarter.head())   # why each PD is what it is, term by term
pdm.teaching_example(model)         # one borrower: each shock alone, then all together

# dashboard: slider -> scenario -> paths -> PD
mine = sc.customise(cfg.presets["BASE"], sa_unemployment_rate={"peak": 7.5, "quarters_to_peak": 4})
pdm.run(book, areas, mine, cfg.anchors, model).by_quarter
```

Command line: `python stress_engine/pd_model.py --out output/pd` (all presets, about 8 seconds
for 50,000 loans) prints quarterly PD, 12-quarter cumulative PD, PD by number of risk
layers and the one-borrower what-if table, and writes CSVs.

**Swapping in another model.** Anything with a `name` and `predict(drivers) -> quarterly PD`
works. For a model that gives 12-month PDs:

```python
mine = pdm.FunctionPD("my_pd_model", lambda d: my_model.predict(my_features(d)), horizon="annual")
pdm.run(book, areas, cfg.presets["SEVERE"], cfg.anchors, mine)
```

`horizon="annual"` converts with a constant hazard, `1 - (1 - PD_12m) ** 0.25`.

## Stage 3: exposure at default and loss given default (placeholder models)

**Both models are placeholders**, like the PD model: every setting is a judgement
call with a "why" note in `lgd_ead_config.json`. They are worked out for every
loan in every quarter as if it defaulted then; Stage 4 weights them by the
chance it actually does (EL = PD x LGD x EAD).

**EAD** (`SimpleEAD`): the Stage 2 scheduled balance at the start of the default
quarter, plus three months of capitalised interest (default is 90+ days past
due), plus 75% of undrawn redraw. Offset balances are not netted.

**LGD** (`CollateralLGD`): a default either cures (1% loss) or ends in a forced
sale. The chance of a forced sale rises with LVR at default (30% at 80%, 59% at
100%). If sold, the property is valued at the SA2 house-price level four
quarters after default, cut by a forced-sale discount (10% houses, 12%
townhouses, 15% units), less 3% sale costs and 2% a year holding costs, and
discounted back at the loan rate. Shortfall / EAD is the loss if sold.
`lgd_gross` is before credit protection; `lgd_net` is after LMI claims (85% paid)
and Home Guarantee Scheme payments. `lgd_floor` (default 0) gives a
regulatory-style floor.

```python
from stress_engine import scenarios as sc, pd_model as pdm, lgd_ead as le
book, areas = pdm.load_book("output/sa_mortgages.sqlite")
cfg = sc.load_config()
pd_model = pdm.LogisticPD.from_config(book=book, areas=areas, anchors=cfg.anchors)
ead, lgd = le.SimpleEAD.from_config(), le.CollateralLGD.from_config()
res = le.run(book, areas, cfg.presets["SEVERE"], cfg.anchors, pd_model, ead, lgd)
res.by_quarter                      # EAD, LGD of the book and of expected defaulters, per quarter
res.loan_quarter                    # every waterfall step per loan-quarter
le.lgd_by_band(res)                 # LGD curve by LVR at default
le.teaching_waterfall(ead, lgd)     # one loan, flat / -15% / -30% prices, with and without LMI

# dashboard sliders: any setting can be overridden
harsh = le.CollateralLGD.from_config(workout_quarters=6, forced_sale_discount={"House": .2, "Townhouse": .25, "Unit/Apartment": .3})
```

Command line: `python stress_engine/lgd_ead.py --out output/lgd_ead` prints the 12-quarter
LGD per scenario, LGD by quarter, the LGD curve by LVR and the one-loan waterfall, and
writes CSVs (the per-loan-quarter CSV is large; writing it takes most of the 40 seconds).

**Swapping in another model.** An EAD model needs a `name` and `predict(frame) -> EAD
dollars`; an LGD model needs a `name` and `predict(frame) -> DataFrame` with at least
`lgd_gross` and `lgd_net`. `frame` is `le.loss_drivers(...)`: the Stage 2 table plus
`property_value` per quarter and the static loan facts. Use `le.attach(pd_result, book,
sa2_paths, ead_model, lgd_model)` to add them to an existing Stage 2 result.
