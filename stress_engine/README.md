# Stress engine

This folder will hold the scenario stress engine, built one stage at a time:

| Stage | What gets built here | Key question it answers |
|---|---|---|
| 1. Scenario design (built) | `scenarios.py` + `scenario_presets.json`: parameterised quarterly paths, presets, SA2 spread | What paths for rates, house prices and unemployment do we test, and why? |
| 2. PD (built, placeholder) | `pd_model.py` + `pd_config.json`: quarterly PD per loan along each scenario path, swappable model | Which borrowers stop paying when repayments rise or income falls? |
| 3. LGD and EAD (built, placeholder) | `lgd_ead.py` + `lgd_ead_config.json`: EAD and LGD per loan per quarter, cure-or-sale LGD on the SA2 house-price path, LMI and guarantee recoveries, swappable models | If they default, how much do we lose? |
| 4. Expected loss and capital view (built) | `expected_loss.py` + `el_capital_config.json`: EL = PD x EAD x LGD per loan-quarter, by segment and SA2 (rolled up to SA4), BASE-to-stress attribution, IRB risk weights and the CET1 ratio path | How big is the hit, where is it concentrated, and can the capital take it? |
| 5. Reporting and challenge (built) | `../dashboard/app.py` (sliders -> quarterly losses, defaults, RWA, CET1, segments, SA2 map, attribution) and `challenge.py` (sensitivities, reverse stress test, breach frontier) | Would a risk committee believe it? |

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

## Stage 4: expected loss and a capital view

No new model: for every loan in every quarter,

    EL = default_in_q (Stage 2) x EAD (Stage 3) x LGD (Stage 3)

`default_in_q` is unconditional (survive to the quarter, then default in it), so
EL adds up across quarters and a loan can only default once. The headline uses
the net LGD (after LMI and the Home Guarantee Scheme); gross is always reported
too. The loss rate is 12-quarter EL over the performing balance at the start.

Reports:

* `headline(results)`: EL in $m, loss rate, PD, EAD per $ of balance, LGD,
  share of the gross loss paid by LMI/HGS, peak RWA change, CET1 trough.
* `by_segment(res, column, book, areas)`: EL share vs balance share
  ("concentration" > 1 = more than its share), for first home buyers, LVR band,
  suburb maturity, investor, interest-only, LMI, SA4; `by_sa2` gives the
  map-ready SA2 table and `concentration_curve` the share of loss in the worst
  10/20/50% of SA2s.
* `attribution(base, stressed)`: the change in EL split exactly into PD, EAD
  and LGD effects (Shapley: averaged over every order of swapping the factors,
  loan-quarter by loan-quarter, so the three add up to the total).

**Capital view** (simplified APRA APS 113 IRB for residential mortgages; settings
and sources in `el_capital_config.json`):

    K  = LGD x [ N( (G(PD) + sqrt(0.15) x G(0.999)) / sqrt(0.85) ) - PD ]
    RW = max(K x 12.5 x 1.4 (owner-occupier P&I) or 1.7 (other), 5%),   RWA x 1.1
    PD floor 0.05%, LGD floor 10%, LMI loans above 80% LVR: LGD x 0.8 (LMI claims not counted)

`pit_weight` sets how far the capital PD and LGD follow the scenario (0 = today's,
held; 1 = the scenario's each quarter). The book starts at an 11% CET1 ratio;
each quarter `CET1 = start - cumulative EL + cumulative profit` and
`ratio = CET1 / RWA`, read against the 9.25% buffer line and the 4.5% minimum.
Profit before losses is 0 by default (credit loss alone).

```python
from stress_engine import scenarios as sc, pd_model as pdm, lgd_ead as le, expected_loss as el
book, areas = pdm.load_book("output/sa_mortgages.sqlite")
cfg = sc.load_config()
pd_model = pdm.LogisticPD.from_config(book=book, areas=areas, anchors=cfg.anchors)
setup = el.Setup.build(book, areas, cfg.anchors, pd_model, le.SimpleEAD.from_config(), le.CollateralLGD.from_config())
base, severe = setup.run(cfg.presets["BASE"]), setup.run(cfg.presets["SEVERE"])
el.headline({"BASE": base, "SEVERE": severe})
el.attribution(base, severe)                       # PD / EAD / LGD effects
el.by_segment(severe, "suburb_maturity", book, areas)
severe.capital                                     # RWA, CET1, ratio, quarter 0..12

# dashboard: Setup once, then per slider move
mine = sc.customise(cfg.presets["BASE"], sa_unemployment_rate={"peak": 7.5, "quarters_to_peak": 4})
r = setup.run(mine)
# capital sliders re-use the loss result (fast):
from dataclasses import replace
setup.attach(r.loss, replace(setup.capital_settings, pit_weight=0.5, pre_provision_profit_rate_pa=0.01)).capital
el.capital_sensitivity(setup, severe.loss)        # CET1 trough grid
```

Command line: `python stress_engine/expected_loss.py --out output/el` (about 20 seconds for
all seven scenarios) prints the headline, loss rate and CET1 paths, the SEVERE attribution,
segment and SA4 tables, the SA2 concentration and the capital sensitivity grid, and writes CSVs
(`el_by_sa2.csv` is ready for a Stage 5 map).

## Stage 5: reporting and challenge

### The dashboard (`dashboard/app.py`)

    streamlit run dashboard/app.py

"vs" picks the comparison for the map; **Capital** holds the capital settings
(starting CET1, `pit_weight`, profit before losses). Explanations sit in hover
tooltips. The dashboard runs **5 years (20 quarters)** by building its `Setup`
with `horizon_quarters=20`, and assumes the book earns **1.0% a year before
credit losses and tax** (`DASH_PROFIT`), taxed at **30%** after losses
(`DASH_TAX`, `CapitalSettings.tax_rate`; a loss is carried forward, no tax
credit). Capital above the starting ratio is paid out, but **no payout while the
ratio is below where it started, in a quarter with an after-tax loss, or for 4
quarters after it gets back** (`payout_lock_quarters`), so nothing leaves the
bank through a stress. The engine defaults (no profit, no tax, no payout),
presets and Stages 1-4 stay as they were. A quiet "Synthetic data · placeholder
models" line under the eyebrow carries the full disclosure on hover. Three tabs:

* **Map**: the SA2 choropleth plays quarter by quarter with the macro paths and
  portfolio totals beside it, led by the **capital low point** so far, with its
  quarter and the $ distance from the buffer (the ratio at the end is back at
  the start in every scenario, so the end value says nothing). Loss per default
  shows the LGD before insurance beneath it and, on hover, the cure / forced
  sale / mortgage insurance split. Profit is labelled pre-tax (component:
  `dashboard/stress_map`). Colours are red-amber-green (the green leans blue so
  red-green colour-blind readers still see a light/dark difference). A toggle by
  the legend sets what cream means. **vs Baseline** (default): cream = a typical
  SA2 under Baseline at the same quarter, green = better, amber to red = worse;
  the reaches are fixed over Best and Worst, so a colour means the same thing
  whichever scenario is on screen (`map_view._scale`). **vs rest of SA**: cream =
  the typical SA2 in the same scenario, so the map shows where the stress lands
  rather than how big it is (`map_view._relative`). Quarters read "Mar 2028"
  (`theme.quarter_label`), not "2028Q1", which in Australia could be read as a
  financial-year quarter. **P&L $** is the one
  measure that is not credit loss alone: each area's income (the profit rate on
  its performing balance, the engine's own capital-path rule) minus its loss, so
  the areas add up to the book's profit after losses. It is centred on
  break-even (cream) and reads "profit" or "loss"; set Profit to 0 in Capital
  to see losses only.
* **Controls**: the scenario set-up (component: `dashboard/curve_editor`). Four
  scenario pills: **Best** and **Worst** (= SEVERE) are the tails, **Baseline**
  the central case, and **Rate shock** the special case: inflation returns on
  top of today's already-high rates, the RBA adds 2.5 points within 9 months and
  holds them for two years with no rescue cuts, prices slide 20%, unemployment
  creeps to 6.5% (shaped on 1989-90 and 2022-23). It isolates repayment stress.
  The scenario draws the cash rate, house price and unemployment curves, each
  with one handle per year. A handle drags up and down (the value) and left and
  right (when it happens), but never past its neighbours, so the curve cannot
  fold back. The curve runs through the handles as a monotone cubic (no
  overshoot) and is sampled at every quarter for the engine. For a preset, each
  handle sits on the quarter of its year that best fits the preset path. Best, Baseline and Worst stay as reference lines with a shaded
  Best-to-Worst band. Let go and the engine reruns; the outcome row (pre-tax
  profit rate, % a year, with a break-even line; loss so far; CET1 against the
  buffer and minimum, headed by its low point; defaults per quarter) blends to
  the new numbers. Every header names its quarter.
  `dashboard/curves.py` turns a dragged curve into `PathSpec.keypoints` at every
  quarter, so the engine runs exactly the curve on screen. Best and Rate shock
  live in `curves.py`, not the preset file, so Stage 1-4 outputs are unchanged.
* **Sheet**: the map's numbers as a scrollable heatmap table (component:
  `dashboard/sheet_view`): every SA2 by every quarter for any map measure, the
  scenario on screen or the comparison, coloured exactly as the map colours it.
  Opens with the worst area first at the last quarter; click a quarter to sort by it. The unit sits by "SA2". It has the same vs Baseline / vs rest of SA toggle. The reverse stress test (`challenge.py`) stays
  on the command line.

There are no confidence bands: Best, Baseline and Worst are fixed stories, and a
band would need a stochastic scenario generator (Monte Carlo), which the project
leaves out.

It adds no modelling. `Setup` is built once (about 1 second for 50,000 loans);
each new scenario is one `Setup.run_paths` (about 5-7 seconds over 20 quarters)
and is cached, and capital sliders reuse the cached loss result. A curve left
where the preset put it keeps the preset's own path spec, so an untouched preset
hits the cache. The full `challenge.py` tests below stay on the command line.

### Challenge (`challenge.py`)

    python stress_engine/challenge.py --out output/challenge

| Test | Question | How |
|---|---|---|
| `macro_sensitivity` | Which shock drives the loss? | BASE with one SEVERE path switched on at a time, then all together; the gap between "all together" and "sum of single shocks" is the interaction |
| `assumption_sensitivity` | Which assumption matters most? | SEVERE rerun with one PD, LGD or capital setting flexed (a tornado); PD coefficient flexes re-solve the intercept so today's PD is unchanged |
| `reverse_stress` | How bad before capital breaks? | bisection on the BASE -> SEVERE severity dial until the CET1 trough touches the buffer line and the minimum |
| `breach_grid` | Where is the breaking frontier? | CET1 trough over unemployment peak x house-price fall |

Results on the fake 161-SA2 test geography, 50,000 loans (placeholder models):

* **Shocks compound.** Alone, the SEVERE house-price path adds $67m of loss, the
  unemployment path $12m and the cash rate $1m: $80m together. All three at
  once add $277m, 3.5 times the sum. This is the double trigger: a borrower who
  loses income and is in negative equity cannot sell their way out.
* **What matters most** (change in SEVERE CET1 trough): unemployment PD
  sensitivity x2 -5.2pp, negative-equity terms x2 -4.9pp, LMI paying 50% of
  claims -4.0pp, fully point-in-time risk weights -1.7pp, forced-sale discount
  +10pp -1.3pp, 8-quarter workout -0.8pp. Profit of 1% a year adds +5.7pp.
* **PD level x1.5 *raises* the trough** (+0.3pp) although losses rise. Starting
  capital is 11% of starting RWA, and a higher PD raises starting RWA, so the bank
  starts with more capital dollars. Ratios can hide this: always look at both.
* **Reverse stress test**: CET1 touches the 9.25% buffer line at 0.41 x SEVERE
  (unemployment 7.0%, prices -16%) and the 4.5% minimum at 0.91 x SEVERE
  (unemployment 9.5%, prices -32%).
* **Breach frontier**: with prices flat, CET1 stays above the buffer until
  unemployment passes about 9%; with prices -30%, it is below the buffer at any
  unemployment level in the grid.

### Honest limits (say these before an interviewer does)

* Every model is a **placeholder** with judgement-call coefficients. The challenge
  results rank which judgement calls matter; they do not validate any of them.
* **No back-test**: the book is synthetic, so there are no observed defaults or
  losses to compare against. On real data, back-test PD and LGD against a past
  downturn (for Australia, the early 1990s for unemployment; 2017-19 Sydney and
  Melbourne price falls) before believing a stress number.
* **One scenario at a time, no probabilities**: a deterministic stress says how
  bad a chosen story is, not how likely it is (that would need Monte Carlo,
  skipped by choice).
* **No feedback loops**: no second-round effects (forced sales pushing prices
  further down), no management actions (repricing, tighter lending, raising
  capital), no new lending, a static balance sheet, and profit is a flat rate.
* **Mortgage book alone**: CET1 here is the mortgage book's share of capital, not
  a bank; other portfolios, operational risk and market risk are left out.
* The SA2 geography and drivers are synthetic unless real inputs are supplied.
