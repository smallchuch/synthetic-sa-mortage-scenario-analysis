# Mortgage stress testing on a synthetic South Australian loan book

A bank-style mortgage stress test built from scratch: macro scenario in, loan-level
defaults, losses and a capital ratio out, mapped across South Australia's suburbs
(ABS SA2 areas) quarter by quarter, with an interactive dashboard to drag the
scenario and watch the book respond.

**[Open the live dashboard](https://synthetic-sa-mortage-scenario-analysis-dnaefhyvxuedgckyidrwma.streamlit.app)** (Streamlit Community Cloud. If
nobody has used it for a while it shows a "gone to sleep" page: press the button to
wake it, then allow about a minute while it builds the loan book and runs the first
scenarios)

> **Read this first.** Everything here is **synthetic**: 50,000 made-up loans,
> invented suburb drivers and hand-set placeholder models. It shows *how* a
> mortgage stress test works, not what would happen to any real lender. The full
> list of what it does not do is in **[docs/LIMITATIONS.md](docs/LIMITATIONS.md)**.

![Dashboard map tab: loss rate by SA2 under a stress scenario, with the macro paths on the left and the capital low point, losses and defaults on the right](docs/images/dashboard_map.png)

*Screenshots are from development builds. The scenarios have since been
recalibrated, so the numbers in the live app differ from the ones shown here.*

## The question it answers

*If interest rates rise, house prices fall or unemployment climbs, which loans get
into trouble, how much could the lender lose, where in South Australia is that loss
concentrated, and does the capital hold?*

## How the engine works

Each stage is its own module with a swappable model behind a small interface, so a
real model can replace a placeholder without touching the rest.

```mermaid
flowchart LR
    S["Scenario<br/>cash rate, house prices,<br/>unemployment per quarter"] --> D["Loan drivers<br/>repayment, DSR, LVR,<br/>local job-loss shock"]
    D --> PD["PD<br/>chance of default<br/>each quarter"]
    D --> EAD["EAD<br/>balance owed<br/>at default"]
    D --> LGD["LGD<br/>cure or forced sale,<br/>after mortgage insurance"]
    PD --> EL["Expected loss<br/>PD x EAD x LGD<br/>per loan per quarter"]
    EAD --> EL
    LGD --> EL
    EL --> C["Capital<br/>IRB risk weights,<br/>CET1 ratio path"]
    EL --> M["SA2 map, sheet<br/>and dashboard"]
    C --> M
```

| Stage | Module | What it does |
|---|---|---|
| 0. Loan book | `data_generation/` | 50,000 loans, borrowers and properties, each placed in a real ABS SA2 area, seeded and reproducible |
| 1. Scenario | `stress_engine/scenarios.py` | A scenario is a few parameters per macro variable (peak, timing, recovery, or explicit points), turned into quarterly paths for the state and then for each SA2 |
| 2. PD | `stress_engine/pd_model.py` | Projects each loan's repayment, serviceability, LVR and local unemployment along the path, then a logistic model gives a quarterly probability of default (90+ days past due). **Placeholder** coefficients |
| 3. EAD and LGD | `stress_engine/lgd_ead.py` | EAD: scheduled balance plus capitalised interest and part of the undrawn redraw. LGD: the loan cures or the property is sold at the SA2 price a year later, less a forced-sale discount and costs, then mortgage insurance pays its share. **Placeholders** |
| 4. Loss and capital | `stress_engine/expected_loss.py` | EL = PD x EAD x LGD for every loan in every quarter; concentration by segment and SA2; an exact PD / EAD / LGD attribution of the change in loss; a simplified APRA APS 113 IRB capital view and CET1 ratio path |
| 5. Challenge and reporting | `stress_engine/challenge.py`, `dashboard/` | Which shock and which assumption matter most, a reverse stress test (how bad before capital breaks) and the interactive dashboard |

The maths, settings and a "why this choice" note for every assumption are in
[stress_engine/README.md](stress_engine/README.md) and the `*_config.json` files beside each module.

## The dashboard

Three tabs, with two scenarios compared side by side (Best, Baseline, Worst, a Rate
shock special case, or your own Custom curves):

* **Map**: the SA2 choropleth plays quarter by quarter. Switch the measure (loss rate,
  profit and loss, default rate, loss per default, exposure, LVR, local house prices,
  local unemployment) and the comparison (against Baseline, or against the rest of SA).
* **Controls**: drag the cash rate, house price and unemployment curves, one handle a
  year; the engine reruns and the outcome charts (profit, loss, capital ratio against
  its buffer and minimum, defaults) follow.
* **Sheet**: every SA2 by every quarter as a heatmap table, coloured as on the map.

| Controls | Side by side |
|---|---|
| ![Controls tab: draggable scenario curves for cash rate, house prices and unemployment above outcome charts for profit, loss, capital ratio and defaults](docs/images/dashboard_controls.png) | ![Map tab in side-by-side mode comparing a custom scenario with the rate shock](docs/images/dashboard_side_by_side.png) |

![Sheet tab: SA2 by quarter heatmap of loss rate, worst areas first](docs/images/dashboard_sheet.png)

Dashboard-only assumptions, so the capital path reads like a bank's rather than a
loss counter: the book earns a flat **1% a year before credit losses**, profit after
losses is taxed at **30%** (a loss is carried forward, no tax credit), and capital
above the starting ratio is paid out, **except** while the ratio is below where it
started, in a quarter with an after-tax loss, or for four quarters after it recovers
(the *payout lock*), so no capital leaves the bank during a stress. The engine's own
defaults stay at no profit, no tax and no payout. The **Worst** scenario is a severe
combined downturn, with house prices falling sharply and unemployment climbing at the
same time; its exact settings live in the code (`stress_engine/scenario_presets.json`
and `dashboard/curves.py`), so read the numbers from the app rather than from here.

## What it shows

These are properties of the method, which hold however the scenarios are tuned:

* **Shocks compound.** Rate, price and unemployment shocks together cost far more
  than the sum of each alone: a borrower who loses income *and* is in negative
  equity cannot sell their way out (the "double trigger").
* **Risk layers by suburb.** Young first home buyers on recent, high-LVR loans cluster
  in outer suburbs with higher unemployment, so the same borrowers are hit twice. The
  map shows the loss concentrating there, not spread evenly.
* **Mortgage insurance hides a lot.** Loss before mortgage insurance is two to three
  times the loss after it, so an assumption about how much insurers pay is one of the biggest levers.
* **Ratios can mislead.** A higher PD raises starting risk-weighted assets, so a bank
  holding the same *ratio* starts with more capital dollars; always read both.
* **The low point matters, not the end.** With profit and the payout lock, capital
  recovers by the end of every scenario, so the dashboard leads with the lowest
  capital ratio and when it happens.

## Run it locally

Needs Python 3.12 or newer (tested on 3.13 and 3.14). On **Windows PowerShell**:

```powershell
git clone https://github.com/smallchuch/synthetic-sa-mortage-scenario-analysis.git
cd synthetic-sa-mortage-scenario-analysis
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

streamlit run dashboard/app.py
```

The dashboard opens at http://localhost:8501 (Ctrl+C in the terminal stops it). On
first run it builds the loan book itself (about 5 seconds; the South Australian SA2
boundaries are committed in `data/abs/`, so nothing is downloaded), then takes about
30 seconds to run the first scenarios.

If PowerShell refuses with "running scripts is disabled on this system", allow local
scripts for your user once, then activate again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

(In the old Command Prompt, activate with `.venv\Scripts\activate.bat`. On macOS or
Linux: `python3 -m venv .venv` then `source .venv/bin/activate`.)

### Quick start: the full pipeline, stage by stage

The commands are the same on every system once the virtual environment is active.

```powershell
# 1. SA2 driver table: price level, price sensitivity, unemployment, maturity per SA2
python data_generation/build_sa2_areas.py --out output/sa2_areas.csv

# 2. The loan book. Same seed + same SA2 table -> identical output
python data_generation/generate_sa_mortgages.py --n 50000 --seed 20261210 --sa2-areas output/sa2_areas.csv --out output

# 3. Sanity checks -> markdown report
python data_generation/validate.py output/sa_mortgages.sqlite docs/validation_report.md

# 4. Example SA2 maps -> output/maps/  (add --level both for the SA4 rollup too)
python mapping/choropleth.py --db output/sa_mortgages.sqlite

# 5-7. PD, then EAD and LGD, then expected loss and capital, for every preset scenario
python stress_engine/pd_model.py --out output/pd
python stress_engine/lgd_ead.py --out output/lgd_ead
python stress_engine/expected_loss.py --out output/el

# 8. Challenge: sensitivities, reverse stress test, breach grid (about 2.5 minutes; --skip-grid for 1.5)
python stress_engine/challenge.py --out output/challenge

# Tests (offline, on a made-up test grid)
python -m pytest -q tests
```

Generated data lands in `output/`, which is git-ignored: the code and the seed *are*
the data, so anyone rebuilds the identical book in seconds.

## Repository layout

```
data_generation/   build the synthetic book: SA2 drivers, loans/borrowers/properties, validation
mapping/           ABS SA2 boundaries, interior points, example choropleths
stress_engine/     the engine: scenarios, PD, EAD/LGD, expected loss and capital, challenge
                   (each with a *_config.json holding every setting and its "why")
dashboard/         Streamlit app; map, curve editor and sheet are plain HTML/JS components
docs/              limitations, technical notes, validation report, learning guide pointer
tests/             pytest checks
data/abs/          South Australia's SA2 boundaries (3 MB cut of the ABS file)
```

## Documentation

* [docs/LIMITATIONS.md](docs/LIMITATIONS.md): what is synthetic, what is a placeholder,
  what is left out, and what would change with real data.
* [docs/technical-notes.md](docs/technical-notes.md): the data model, the SA2 geography
  and its synthetic drivers, reading the maps, and deploying to Streamlit Cloud.
* [docs/interview/](docs/interview/README.md): the finance concepts in plain language, an Excel version of the
  engine's core for 20 loans, and how to repeat the analysis on another portfolio. No Python needed.
* [stress_engine/README.md](stress_engine/README.md): each engine stage in detail,
  with the formulas, code examples and the challenge results.
* [docs/validation_report.md](docs/validation_report.md): checks on the generated book.
* [docs/learning/](docs/learning/): the staged learning guide (concept, code, result,
  "why this choice" and interview questions for each stage).

## How it was built

I built this to learn scenario analysis and mortgage stress testing end to end, one
stage at a time: the loan book, scenario design, PD, LGD and EAD, expected loss and
capital, then challenge and reporting. I set the direction, made the modelling and
design calls, and reviewed each stage. The reasoning behind every assumption is written
down beside it so it can be checked and challenged.

## Data and credits

* All loans, borrowers and suburb drivers are synthetic. Calibration anchors (cash
  rate, SA unemployment, house-price trend as at late 2026) and their sources are in
  the docstring of `data_generation/generate_sa_mortgages.py`.
* SA2 boundaries: Australian Bureau of Statistics, ASGS Edition 3 (2021) digital
  boundary files, © Commonwealth of Australia, licensed under CC BY 4.0.
