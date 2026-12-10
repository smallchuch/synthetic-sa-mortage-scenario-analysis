# Stress engine

This folder will hold the scenario stress engine, built one stage at a time:

| Stage | What gets built here | Key question it answers |
|---|---|---|
| 1. Scenario design (built) | `scenarios.py` + `scenario_presets.json`: parameterised quarterly paths, presets, SA2 spread | What paths for rates, house prices and unemployment do we test, and why? |
| 2. PD | probability of default by loan, per scenario and quarter | Which borrowers stop paying when repayments rise or income falls? |
| 3. LGD and EAD | loss given default from stressed property values; exposure at default | If they default, how much do we lose? |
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
