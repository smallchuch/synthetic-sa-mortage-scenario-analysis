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
docs/
  validation_report.md       output of validate.py for the default seed
  learning/                  pointer to the staged learning guide
tests/               pytest checks (offline, use a made-up test grid)
output/              generated data and maps (git-ignored, rebuild below)
data/                downloaded ABS files (git-ignored)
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

# 4. Draw the example SA2 map -> output/maps/  (add --level both for the SA4 rollup too)
python mapping/choropleth.py --db output/sa_mortgages.sqlite

# Tests
python -m pytest -q tests
```

If the ABS download is blocked on your network, download
`SA2_2021_AUST_SHP_GDA2020.zip` from the
[ABS digital boundary files page](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3/jul2021-jun2026/access-and-downloads/digital-boundary-files)
in a browser and add `--sa2-file path/to/SA2_2021_AUST_SHP_GDA2020.zip` to steps 1 and 4.
After the first run the SA-only cut is cached in `data/abs/`, so the flag is not needed again.

### Why generated data is not in git

The SQLite file is about 23 MB and the CSVs about 17 MB. They are fully
determined by the code and the seed, so the code *is* the data: anyone can
rebuild the exact same book in seconds. Keeping outputs out of git avoids a
bloated history and makes it obvious which numbers come from which code version.

## The data model

One row per loan, borrower and property (1:1:1), as at 30 Nov 2026.

| Table | What it holds |
|---|---|
| `loans` | balance, rate, term, repayment type, LVR, DTI, DSR, arrears, hardship |
| `borrowers` | income, employment type and industry, savings, credit score |
| `properties` | SA2 code (and its SA4), dwelling type, valuation at origination and today |
| `sa2_areas` | every SA SA2: name, SA4, lat/lon point, dwelling weight, price level, HPI beta, unemployment now, data source |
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
   an HPI beta and an unemployment rate. By default these are synthetic draws around
   the SA4 calibration; real SA2 data can replace any of them (`--inputs`, see below).
2. `generate_sa_mortgages.py` places each loan in an SA2, with probability
   SA4 loan share x the SA2's share of that SA4's dwellings, then uses the SA2's
   drivers for valuations, arrears and the borrower's local unemployment.
3. Scenario paths are set for the state, then translated to each SA2:
   SA2 house-price change = state change x SA2 beta, and SA2 unemployment keeps its
   gap to the state rate, widening in proportion as the state rate rises.

Why the synthetic SA2 drivers look the way they do:

| Choice | Why | Limit |
|---|---|---|
| Dwelling-weighted SA2 averages equal the SA4 calibration | SA4 totals stay comparable with the earlier version and with published SA4 data | SA2 spread is assumed, not measured |
| Metro prices fall with distance from the Adelaide CBD | The most recognisable driver of Adelaide prices; gives plausible maps | Ignores coast, hills and school-zone premiums |
| Cheaper SA2s have higher unemployment (elasticity -0.6) | Published SA2 unemployment (SALM) tracks socio-economic status, so risk concentrates realistically | Strength of the link is an assumption |
| HPI beta = SA4 beta with small noise, not tied to price | Evidence is mixed: in 2017-19 dearer suburbs fell most, in other downturns cheaper ones did | Local price sensitivity is not differentiated systematically |
| Equal SA2 dwelling weights (default) | ABS designs SA2s to have broadly similar populations | Use Census dwelling counts for realism |
| Interior point, not centroid | A centroid can fall outside a coastal or crescent-shaped area | Not a property location |
| Map shares, not counts | Counts mostly show where areas are big | Areas with < 30 loans greyed out |

Replacing synthetic drivers with real data: pass
`--inputs real_sa2.csv` to `build_sa2_areas.py`, keyed on `sa2_code`, with any of
`dwellings` (ABS Census dwelling counts), `median_price` (suburb medians mapped to SA2)
and `unemployment_rate` (Jobs and Skills Australia Small Area Labour Markets). The
`source` column of `sa2_areas` records what was real and what was synthetic, so a
reviewer can always tell.

Honest caveat for interviews: unless you supply real inputs, the SA2 differences are
*designed*, not observed. They are there so the stress engine has realistic
concentrations to find, and the method is the same once real data is dropped in.

The `postcode` column is still drawn from SA4 postcode ranges and is not reconciled
with the SA2. Use `sa2_code` for geography.

Boundaries: ABS ASGS Edition 3 (2021), © Commonwealth of Australia, CC BY 4.0.

## Learning stages

The project is built in stages, each with the concept, code, result, a "why this
choice" note and likely interview questions. See [docs/learning/](docs/learning/).

0. The loan book and its risk drivers (done: `data_generation/`)
1. Scenario design
2. Probability of default (PD)
3. Loss given default (LGD) and exposure at default (EAD)
4. Expected loss and a capital view
5. Reporting and challenge (maps from `mapping/` slot in here)
