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
  generate_sa_mortgages.py   loans, borrowers, properties, regions, scenarios -> SQLite + CSV
  validate.py                sanity checks + first-pass scenario sensitivity -> markdown report
mapping/             Suburb-level geography and maps (ABS SA2, rolled up to SA4)
  abs_boundaries.py          download and cache ABS SA2 polygons for SA
  assign_sa2.py              give each property an SA2 code and lat/lon point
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

# 1. Build the loan book (about 3 seconds). Same seed -> byte-identical output.
python data_generation/generate_sa_mortgages.py --n 50000 --seed 20261210 --out output

# 2. Check it
python data_generation/validate.py output/sa_mortgages.sqlite docs/validation_report.md

# 3. Add suburb-level (SA2) locations. Downloads ~50 MB of ABS boundaries once.
python mapping/assign_sa2.py --db output/sa_mortgages.sqlite --csv-dir output/csv

# 4. Draw the example SA2 map -> output/maps/  (add --level both for the SA4 rollup too)
python mapping/choropleth.py --db output/sa_mortgages.sqlite

# Tests
python -m pytest -q tests
```

If the ABS download is blocked on your network, download
`SA2_2021_AUST_SHP_GDA2020.zip` from the
[ABS digital boundary files page](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3/jul2021-jun2026/access-and-downloads/digital-boundary-files)
in a browser and add `--sa2-file path/to/SA2_2021_AUST_SHP_GDA2020.zip` to steps 3 and 4.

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
| `properties` | SA4 region, dwelling type, valuation at origination and today |
| `regions` | the 7 SA4s (ABS codes 401-407) with price level and HPI sensitivity |
| `scenarios`, `scenario_paths`, `scenario_region_paths` | 7 scenarios x 12 quarters of cash rate, house prices and unemployment |
| `property_locations` | SA2 code and name, SA2 interior point (lat/lon), added by `mapping/assign_sa2.py` |
| `v_loan_book` / `v_loan_book_geo` | flat loan-level views (the `_geo` one includes SA2) |

Scenarios: Baseline, Rates +100bp, Rates +200bp, House prices -15%, House prices -30%,
Unemployment 8%, Severe combined downturn. Calibration anchors and their sources are in
the docstring of `generate_sa_mortgages.py`.

## Geography: SA2 first, SA4 as a rollup

The ABS Australian Statistical Geography Standard (ASGS) nests areas:
SA1 -> **SA2** (suburb-sized, typically 3,000-25,000 people) -> SA3 -> **SA4** -> state.

**SA2 is the project's primary geography.** Maps, and later the stress results, are
reported by SA2. SA4 is used only as a rollup (7 areas are too coarse to show where
risk concentrates: one SA4 can span inner-city suburbs and outer growth corridors).

- The loan book was originally calibrated at **SA4** level: 4 Greater Adelaide SA4s and
  3 regional ones. Those SA4 parameters (price level, HPI sensitivity, unemployment) are
  still what drives each loan today.
- `mapping/assign_sa2.py` places each property in an **SA2 inside its own SA4**, using the
  public ABS boundary files. SA4 totals are unchanged, so every existing result still holds.
- Each property gets its SA2's interior point (lat/lon). We deliberately do not invent
  street addresses: an area-level point is honest about the data being synthetic.
- SA4 shapes are made by dissolving SA2s, which is exact because the ASGS nests them.
- Honest caveat for interviews: until SA2-level drivers are added (for example SA2 price
  levels or unemployment), differences between SA2s *inside the same SA4* come from
  sampling, not from modelled local risk. The maps show where loans sit, and the SA4
  pattern underneath; they do not yet show genuine suburb-level risk differences.

Choices and limits, stated plainly:

| Choice | Why | Limit |
|---|---|---|
| Separate enrichment step and table | Generator and seed untouched; all existing numbers reproduce | One more step to run |
| SA2 drawn within SA4 | Keeps SA4 calibration exact | Within-SA4 variation between SA2s is noise, not modelled local risk |
| Equal SA2 weights (default) | ABS designs SA2s to have broadly similar populations | Use `--weights` with Census dwelling counts for realism |
| Interior point, not centroid | A centroid can fall outside a coastal or crescent-shaped area | Not a property location |
| Map shares, not counts | Counts mostly show where areas are big | Areas with < 30 loans greyed out |

The `postcode` column was drawn from SA4 postcode ranges and is not reconciled with
the SA2. Use `sa2_code` for geography.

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
