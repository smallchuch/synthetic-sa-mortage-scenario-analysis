# Synthetic South Australian mortgage book: scenario analysis and stress testing

A learning project that builds a bank-style mortgage stress test from scratch on a
**fully synthetic** loan book of 50,000 South Australian home loans. No real
borrowers or lending data are used.

The question the project answers: *if interest rates rise, house prices fall or
unemployment climbs, which loans get into trouble, how much could the lender
lose, and where in South Australia is that loss concentrated?*

## Repository layout

```
data_generation/     Build the synthetic loan book (seeded, reproducible)
  build_sa2_areas.py         SA2 driver table: price level, HPI sensitivity, unemployment per SA2
  generate_sa_mortgages.py   loans, borrowers, properties, SA2s, scenarios -> SQLite + CSV
  validate.py                sanity checks + first-pass scenario sensitivity -> markdown report
mapping/             Suburb-level geography and maps (ABS SA2, rolled up to SA4)
  abs_boundaries.py          download and cache ABS SA2 polygons for SA
  geo.py                     SA2 interior points (lat/lon)
  choropleth.py              example choropleths by SA2 (default) or SA4
stress_engine/       The stress test itself, built stage by stage (PD, LGD, EAD, EL)
  scenarios.py               Stage 1: scenario paths from parameters (slider-ready), SA2 spread
  scenario_presets.json      anchors and the 7 preset scenarios
  pd_model.py                Stage 2: quarterly PD per loan along a scenario (placeholder, swappable)
  pd_config.json             PD coefficients, each with a "why" note
  lgd_ead.py                 Stage 3: EAD and LGD per loan per quarter (placeholders, swappable)
  lgd_ead_config.json        EAD and LGD settings, each with a "why" note
  expected_loss.py           Stage 4: EL = PD x EAD x LGD, concentration, attribution, capital view
  el_capital_config.json     capital settings (APRA IRB formula, CET1 start and buffers), each with a "why" note
  challenge.py               Stage 5: macro and assumption sensitivity, reverse stress test, breach frontier
dashboard/
  app.py                     Stage 5: the stress-testing dashboard (Streamlit): animated SA2 map first, then curves,
                             drivers and challenge tabs
  map_view.py                per-SA2, per-quarter frames for the map (aggregates engine output, no modelling)
  first_run.py               builds the loan book (Quick start steps 1-2, fixed seeds) if it is missing
  stress_map/index.html      the map component: plain HTML + JS, no build step; blends between scenarios
  theme.py                   shared look (same palette and fonts as the author's other dashboards)
docs/
  validation_report.md       output of validate.py for the default seed
  learning/                  pointer to the staged learning guide
tests/               pytest checks (offline, use a made-up test grid)
output/              generated data and maps (git-ignored, rebuild below)
data/                downloaded ABS files (git-ignored, except data/abs/sa2_2021_sa.gpkg, the 3 MB SA cut)
```

## Quick start

Create a virtual environment and install the packages.

macOS / Linux (bash or zsh):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell refuses with "running scripts is disabled on this system", allow
local scripts for your user once, then activate again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

(In the old Command Prompt, `cmd.exe`, activate with `.venv\Scripts\activate.bat`.)

Then run the pipeline. The commands are the same on every system; on Windows
`python` works once the virtual environment is active.

```bash
# 1. Build the SA2 driver table. Downloads ~50 MB of ABS boundaries once.
python data_generation/build_sa2_areas.py --out output/sa2_areas.csv

# 2. Build the loan book (a few seconds). Same seed + same SA2 table -> identical output.
python data_generation/generate_sa_mortgages.py --n 50000 --seed 20261210 --sa2-areas output/sa2_areas.csv --out output

# 3. Check it
python data_generation/validate.py output/sa_mortgages.sqlite docs/validation_report.md

# 4. Draw the example SA2 maps -> output/maps/  (add --level both for the SA4 rollup too)
python mapping/choropleth.py --db output/sa_mortgages.sqlite

# 5. Quarterly PD per loan for every scenario (placeholder model) -> output/pd/
python stress_engine/pd_model.py --out output/pd

# 6. EAD and LGD per loan-quarter (placeholder models) -> output/lgd_ead/
python stress_engine/lgd_ead.py --out output/lgd_ead

# 7. Expected loss, where it sits, why it moved, and the CET1 ratio path -> output/el/
python stress_engine/expected_loss.py --out output/el

# 8. Challenge the result: which shock and which assumption matter, how severe before capital breaks
#    (about 2.5 minutes; add --skip-grid for about 1.5) -> output/challenge/
python stress_engine/challenge.py --out output/challenge

# 9. The dashboard: opens in your browser at http://localhost:8501 (Ctrl+C in the terminal to stop).
#    It needs only steps 1-2, and builds them itself if output/sa_mortgages.sqlite is missing.
streamlit run dashboard/app.py

# Tests
python -m pytest -q tests
```

If the ABS download is blocked on your network, download
`SA2_2021_AUST_SHP_GDA2020.zip` from the
[ABS digital boundary files page](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3/jul2021-jun2026/access-and-downloads/digital-boundary-files)
in a browser and add `--sa2-file path/to/SA2_2021_AUST_SHP_GDA2020.zip` to steps 1 and 4.
After the first run the SA-only cut is cached in `data/abs/`, so the flag is not needed again.

### Why generated data is not in git

The SQLite file is about 26 MB and the CSVs about 17 MB. They are fully
determined by the code and the seed, so the code *is* the data: anyone can
rebuild the exact same book in seconds. Keeping outputs out of git avoids a
bloated history and makes it obvious which numbers come from which code version.

The one input that is committed is `data/abs/sa2_2021_sa.gpkg`: South Australia's
SA2 boundaries cut from the ABS file (about 3 MB, instead of the 50 MB national zip).
It is an external input, not an output, and with it a clean clone needs no download.
Source: Australian Bureau of Statistics, ASGS Edition 3 digital boundary files,
licensed under CC BY 4.0.

## Deploying the dashboard (Streamlit Community Cloud)

The app runs from a clean clone with no manual steps. On its first start it sees that
`output/sa_mortgages.sqlite` is missing and builds it with the fixed seeds
(`dashboard/first_run.py`, Quick start steps 1-2, about 5 seconds), so every visitor sees
the same book you see locally. The first page load after a deploy or reboot then takes
about 30 seconds while three scenarios run; after that it is quick.

Settings when you create the app at share.streamlit.io:

| Setting | Value |
|---|---|
| Repository | `smallchuch/synthetic-sa-mortage-scenario-analysis` |
| Branch | `main` |
| Main file path | `dashboard/app.py` |
| Python version (Advanced settings) | 3.12 or newer (tested on 3.13 and 3.14) |

Packages come from `requirements.txt`; no secrets are needed. Pushing to `main`
redeploys the app automatically.

Memory: the free tier allows about 2.7 GB. One scenario's loan-by-quarter tables take
about 1 GB, so the dashboard keeps only the newest one and caches each result cut down to
what the screen shows. The app peaks at about 1.8 GB on first load and settles near 1 GB.
Changing the Capital settings re-runs each scenario on screen (about 7 seconds each).

If the app shows "over its resource limits" or an old error, open the app's menu
(bottom right, "Manage app"), then the three dots, then **Reboot app**.

## The data model

One row per loan, borrower and property (1:1:1), as at 30 Nov 2026.

| Table | What it holds |
|---|---|
| `loans` | balance, rate, term, repayment type, LVR, DTI, DSR, arrears, hardship |
| `borrowers` | income, employment type and industry, savings, credit score |
| `properties` | SA2 code (and its SA4), dwelling type, valuation at origination and today |
| `sa2_areas` | every SA SA2: name, SA4, lat/lon point, dwelling weight, price level, HPI beta, unemployment now, maturity, data source |
| `regions` | the 7 SA4s (ABS codes 401-407): calibration anchors the SA2 drivers average to |
| `scenarios`, `scenario_paths` | 7 scenarios x 12 quarters of state cash rate, house prices and unemployment |
| `scenario_sa2_paths` | the same scenarios translated to each SA2's house prices and unemployment |
| `v_loan_book` | flat loan-level view, including SA2 code, name and lat/lon |

Scenarios: Baseline, Rates +100bp, Rates +200bp, House prices -15%, House prices -30%,
Unemployment 8%, Severe combined downturn. Calibration anchors and their sources are in
the docstring of `generate_sa_mortgages.py`.

## Geography: SA2 first, SA4 as a rollup

The ABS Australian Statistical Geography Standard (ASGS) nests areas:
SA1 -> **SA2** (suburb-sized, typically 3,000-25,000 people) -> SA3 -> **SA4** -> state.

**SA2 is the project's primary geography.** Every loan sits in an SA2, and the SA2's
own drivers decide its property value, its house-price path under stress and its
borrower's unemployment risk. SA4 is used only as a rollup and as the calibration
anchor. Seven SA4s are too coarse to show where risk concentrates: one SA4 can span
inner-city suburbs and outer growth corridors.

How it fits together:

1. `build_sa2_areas.py` reads the ABS SA2 boundaries and gives each SA2 a price level,
   an HPI beta, an unemployment rate and a *maturity* score (how established its owners are). By default these are synthetic draws around
   the SA4 calibration; real SA2 data can replace any of them (`--inputs`, see below).
2. `generate_sa_mortgages.py` places each loan in an SA2, with probability
   SA4 loan share x the SA2's share of that SA4's dwellings, then uses the SA2's
   drivers for valuations, arrears and the borrower's local unemployment. Maturity
   tilts who borrows there: younger borrowers, more first home buyers, more recent
   loans and higher starting LVRs in low-maturity suburbs; the reverse in established ones.
3. Scenario paths are set for the state, then translated to each SA2:
   SA2 house-price change = state change x SA2 beta, and SA2 unemployment keeps its
   gap to the state rate, widening in proportion as the state rate rises.

Why the synthetic SA2 drivers look the way they do:

| Choice | Why | Limit |
|---|---|---|
| Dwelling-weighted SA2 averages equal the SA4 calibration | SA4 totals stay comparable with the earlier version and with published SA4 data | SA2 spread is assumed, not measured |
| Metro prices fall with distance from the Adelaide CBD | The most recognisable driver of Adelaide prices; gives plausible maps | Ignores coast, hills and school-zone premiums |
| Cheaper SA2s have higher unemployment (elasticity -0.6) | Published SA2 unemployment (SALM) tracks socio-economic status, so risk concentrates realistically | Strength of the link is an assumption |
| Maturity: dearer, closer-to-CBD suburbs more established; regional towns lean older | Census 2021: Burnside median age 44, 43% owned outright, 31% mortgaged; Playford 33, 20%, 41% (SA 41, 33%, 36%) | Effect sizes (3.5 years of age, FHB odds, vintage tilt, LVR per sd) are judgement calls, centred so state totals hold |
| HPI beta = SA4 beta with small noise, not tied to price | Evidence is mixed: in 2017-19 dearer suburbs fell most, in other downturns cheaper ones did | Local price sensitivity is not differentiated systematically |
| Equal SA2 dwelling weights (default) | ABS designs SA2s to have broadly similar populations | Use Census dwelling counts for realism |
| Interior point, not centroid | A centroid can fall outside a coastal or crescent-shaped area | Not a property location |
| Map shares or averages, not counts | Counts mostly show where areas are big | Areas with < 30 loans greyed out |

Replacing synthetic drivers with real data: pass
`--inputs real_sa2.csv` to `build_sa2_areas.py`, keyed on `sa2_code`, with any of
`dwellings` (ABS Census dwelling counts), `median_price` (suburb medians mapped to SA2),
`unemployment_rate` (Jobs and Skills Australia Small Area Labour Markets) and
`median_age` (ABS Census; sets maturity). The
`source` column of `sa2_areas` records what was real and what was synthetic, so a
reviewer can always tell.

**Why maturity matters for stress testing: risk layering.** In a real book the
risks are not independent. Young first home buyers on recent, high-LVR loans have
had little time to build equity, and they cluster in outer suburbs that also have
higher unemployment. A shock that raises unemployment and cuts prices hits the
same borrowers twice. The validation report's "risk layering by suburb maturity"
table shows this: on a test geography, the least established fifth of suburbs had
41% first home buyers, mean LVR 0.65 and 5.9% unemployment, and 22% of their
balance ended up stressed with LVR above 90% in the severe scenario. The most
established fifth had 10%, 0.46, 4.3% and 12%.

Honest caveat for interviews: unless you supply real inputs, the SA2 differences are
*designed*, not observed. They are there so the stress engine has realistic
concentrations to find, and the method is the same once real data is dropped in.

The `postcode` column is still drawn from SA4 postcode ranges and is not reconciled
with the SA2. Use `sa2_code` for geography.

## Reading the maps: colour scales and noise

`mapping/choropleth.py` draws three SA2 maps: average balance, share of balance in
negative equity at the severe scenario's house-price trough, and share of balance with
current LVR above 80%.

**Why the colour scale matters.** The first version shaded LVR > 80% on a 0-35% scale.
Almost every SA2 sat between 20% and 30%, so almost every suburb came out the same blue
and the map said nothing. A colour scale should be fitted to the spread of the data,
not anchored at zero. The maps now use **5 quantile classes**: each colour holds about
the same number of SA2s, and the legend gives each class's actual range. Trade-off:
quantile classes always show contrast, even when the differences are tiny or random,
so always read the legend ranges, and the noise check below.

**Is the pattern real or noise?** With about 300 loans per SA2, a 25% share has a
sampling error of a few percentage points, so some SA2s look dark by chance. The
script shuffles loans across SA2s (keeping each SA2's size) to see how much variation
chance alone produces. It prints, and writes on each map, the share of SA2-to-SA2
variation that is more than noise. On a 160-SA2 test geography:

| Map | Signal beyond noise | Why |
|---|---|---|
| Average balance | ~99% | driven directly by SA2 price levels |
| Negative equity at severe trough | ~95% | driven by SA2 house-price sensitivity and current LVR |
| LVR > 80% today | ~0% before suburb maturity was added, ~94% after | see below |

**Why LVR > 80% first showed no suburb pattern.** A dearer suburb scales up both the
property value and the loan, so price alone does not change LVR. Today's LVR depends
on origination LVR, first home buyer status and vintage, which at first did not vary
by SA2. Suburb maturity (above) now drives those, so LVR varies by suburb as it does
in real books. The noise check is how we found the gap: worth telling in an interview.

Boundaries: ABS ASGS Edition 3 (2021), © Commonwealth of Australia, CC BY 4.0.

## Learning stages

The project is built in stages, each with the concept, code, result, a "why this
choice" note and likely interview questions. See [docs/learning/](docs/learning/).

0. The loan book and its risk drivers (done: `data_generation/`)
1. Scenario design (done: `stress_engine/scenarios.py`)
2. Probability of default (PD) (done, placeholder model: `stress_engine/pd_model.py`)
3. Loss given default (LGD) and exposure at default (EAD) (done, placeholder models: `stress_engine/lgd_ead.py`)
4. Expected loss and a capital view (done: `stress_engine/expected_loss.py`)
5. Reporting and challenge (done: `dashboard/app.py` and `stress_engine/challenge.py`)
