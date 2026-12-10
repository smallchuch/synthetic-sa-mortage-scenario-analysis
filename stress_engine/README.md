# Stress engine (to be built)

This folder will hold the scenario stress engine, built one stage at a time:

| Stage | What gets built here | Key question it answers |
|---|---|---|
| 1. Scenario design | loaders for `scenarios`, `scenario_paths`, `scenario_sa2_paths` | What paths for rates, house prices and unemployment do we test, and why? |
| 2. PD | probability of default by loan, per scenario and quarter | Which borrowers stop paying when repayments rise or income falls? |
| 3. LGD and EAD | loss given default from stressed property values; exposure at default | If they default, how much do we lose? |
| 4. Expected loss and capital view | EL = PD x LGD x EAD, aggregated by segment and SA2 (rolled up to SA4) | How big is the hit, and where is it concentrated? |
| 5. Reporting and challenge | tables, maps (via `mapping/`), sensitivity and back-testing notes | Would a risk committee believe it? |

Every loan carries an ABS SA2 code (`v_loan_book.sa2_code`) and every scenario has
a path per SA2 (`scenario_sa2_paths`), so each stage works at SA2 level and rolls
up to SA4. `mapping/choropleth.py` is the template for mapping any result by SA2.
