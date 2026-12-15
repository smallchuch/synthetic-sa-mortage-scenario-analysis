"""Scenario curves for the dashboard's Controls tab: between the engine's paths and the screen.

The curve editor (curve_editor/index.html) shows each macro variable as one value per
quarter, in screen units (cash rate in %, house prices in % change, unemployment in %).
A dragged curve comes back as those quarterly values and becomes a hand-drawn path:
`PathSpec.keypoints` at every quarter, so the engine runs exactly the curve on screen.
Nothing here models anything; it only converts units.
"""
from __future__ import annotations

from typing import Mapping

import numpy as np

from stress_engine import scenarios as sc

# variable -> (label, tooltip, browser format, to screen units, min, max, drag step)
CURVES = {
    "cash_rate": ("Cash rate", "RBA cash rate, % a year. Higher rates lift every variable-rate repayment.",
                  "lvl2", 1.0, 0.1, 10.0, 0.05),
    "sa_hpi_change_from_now": ("House prices", "SA home values, % change from today. Falls push loans towards "
                               "negative equity, which turns a default into a loss.", "chg1", 100.0, -50.0, 25.0, 0.5),
    "sa_unemployment_rate": ("Unemployment", "SA unemployment rate, %. Job loss is the main trigger of default.",
                             "lvl1", 1.0, 2.5, 14.0, 0.1),
}

# The dashboard's four scenarios: Best and Worst (the tails), Baseline (the central case) and one
# special case with its own starting story. Best and the rate shock live here, not in the engine's
# preset file, so Stage 1-4 outputs are untouched.

# The upside story.
BEST = sc.scenario_from_dict({
    "scenario_id": "BEST", "name": "Best case",
    "description": "Inflation settles: the RBA cuts 100bp over 2027, prices recover 8% over five years, "
                   "unemployment eases to 4.3%.",
    "paths": {"cash_rate": {"peak": -100, "quarters_to_peak": 6, "recovery_per_quarter": 0.0},
              "sa_hpi_change_from_now": {"peak": 0.08, "quarters_to_peak": 20, "recovery_per_quarter": 0.0},
              "sa_unemployment_rate": {"peak": 4.3, "quarters_to_peak": 6, "recovery_per_quarter": 0.0},
              "cpi_inflation": {"peak": 2.5, "quarters_to_peak": 8, "recovery_per_quarter": 0.0}}})


# The special case: inflation comes back while rates are already high. The cash rate starts at 4.85%
# after five hikes in 2026 and CPI at 4.9%, so this shock lands on borrowers whose repayments have
# already risen. Unlike Worst, the RBA does not ride to the rescue with cuts: rates go up 2.5 points
# in three quarters and stay there for two years. Shaped on Australia's 1989-90 squeeze (mortgage
# rates near 17%) and the 2022-23 cycle (4.25 points in 13 months). It isolates repayment stress:
# jobs hold up far better than in Worst, so any loss comes from serviceability and prices.
SHOCK = sc.scenario_from_dict({
    "scenario_id": "SHOCK", "name": "Rate shock",
    "description": "Inflation comes back on top of today's high rates: the RBA adds 2.5 points within 9 months and "
                   "holds for two years with no rescue cuts; prices slide 20%, unemployment creeps to 6.5%.",
    "paths": {"cash_rate": {"peak": 250, "quarters_to_peak": 3, "keypoints": [[3, 250], [12, 250], [16, 150]]},
              "sa_hpi_change_from_now": {"peak": -0.20, "quarters_to_peak": 8, "recovery_per_quarter": 0.02},
              "sa_unemployment_rate": {"peak": 6.5, "quarters_to_peak": 10, "recovery_per_quarter": 0.05},
              "cpi_inflation": {"peak": 7.0, "quarters_to_peak": 3, "keypoints": [[3, 7.0], [12, 3.0]]}}})


def display_path(scenario: sc.Scenario, anchors: sc.Anchors) -> dict[str, list[float]]:
    """Today (quarter 0) then quarters 1..horizon for each curve, in screen units."""
    p = sc.build_paths(scenario, anchors)
    return {v: [round(anchors.start[v] * c[3], 4)] + [round(float(x) * c[3], 4) for x in p[v]]
            for v, c in CURVES.items()}


def to_keypoints(var: str, values, anchors: sc.Anchors) -> list[tuple[int, float]]:
    """Screen values for quarters 1..n -> keypoints in the engine's units for that variable
    (bp change for the cash rate, fraction change for prices, level for unemployment)."""
    v = sc.VARIABLES[var]
    lvl = np.asarray(values, dtype=float) / CURVES[var][3]
    model = lvl if v.peak_is_level else (lvl - anchors.start[var]) * v.units_per_level
    return [(q + 1, round(float(x), 6)) for q, x in enumerate(model)]


# Screen values travel at 4 decimals (display_path rounds, the browser sends toFixed(4)), so a
# curve that differs from the preset by less than this was not touched.
SAME = 5e-5


def reshape(base: sc.Scenario, drawn: Mapping[str, list] | None, anchors: sc.Anchors,
            name: str = "Your scenario") -> sc.Scenario:
    """The preset with every curve that was dragged or typed away from it replaced by its drawn
    path. Curves that match the preset keep the preset's own spec, so an untouched preset is
    returned as is (and hits the engine cache). Any change counts, however small: the Advanced
    editor takes exact values."""
    if not drawn:
        return base
    preset = display_path(base, anchors)
    changes = {}
    for var, vals in drawn.items():
        if var in CURVES and np.max(np.abs(np.asarray(vals, float) - preset[var][1:])) > SAME:
            changes[var] = {"keypoints": to_keypoints(var, vals, anchors)}
    if not changes:
        return base
    return sc.customise(base, scenario_id="CUSTOM", name=name, **changes)
