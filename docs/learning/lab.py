"""A ready-made Python session for the learning workbook (docs/learning/workbook.md).

From the repository root, with the virtual environment active:

    python -i docs/learning/lab.py

It builds the synthetic book if output/ is empty, loads it, sets up the engine once and runs
BASE and SEVERE, then leaves you at the >>> prompt with these names ready:

    sc, pdm, le, el, ch    the engine modules: scenarios, pd_model, lgd_ead, expected_loss, challenge
    np, pd, replace        numpy, pandas, dataclasses.replace
    book, areas            one row per loan; one row per SA2
    cfg                    scenario anchors and presets (cfg.presets["SEVERE"])
    pd_model, ead, lgd     the placeholder models
    setup                  expected_loss.Setup: setup.run(scenario) -> PD, EAD, LGD, EL and capital
    base, severe           the two finished runs (.loan_quarter, .by_quarter, .capital)

Nothing here changes a file in the repository, apart from building output/ (git-ignored).
Type exit() to leave.
"""
import os
import sys
from dataclasses import replace  # noqa: F401  (used at the prompt)

import numpy as np  # noqa: F401
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from dashboard.first_run import build_database  # noqa: E402
from stress_engine import challenge as ch  # noqa: E402
from stress_engine import expected_loss as el  # noqa: E402
from stress_engine import lgd_ead as le  # noqa: E402,F401
from stress_engine import pd_model as pdm  # noqa: E402,F401
from stress_engine import scenarios as sc  # noqa: E402,F401

DB = os.path.join(ROOT, "output", "sa_mortgages.sqlite")
if not os.path.exists(DB):
    print("Building the loan book (first time only)...")
    build_database(os.path.dirname(DB))

print("Loading the book and running BASE and SEVERE...")
setup, cfg = ch.default_setup(DB)
book, areas = setup.book, setup.areas
pd_model, ead, lgd = setup.pd_model, setup.ead_model, setup.lgd_model
base, severe = setup.run(cfg.presets["BASE"]), setup.run(cfg.presets["SEVERE"])
pd.set_option("display.width", 160, "display.max_columns", 30)
print("Ready. Try:  el.headline({'BASE': base, 'SEVERE': severe}).T")
