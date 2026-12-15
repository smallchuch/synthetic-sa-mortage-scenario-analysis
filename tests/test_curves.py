"""Tests for dashboard/curves.py: what the Controls tab's draggable curves send to the engine.

A curve dragged on screen must be exactly the path the engine runs, in the engine's units,
and an untouched preset must stay the preset (so its cached results are reused).
"""
import os
import sys
from dataclasses import replace

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "dashboard"))
import curves as cv  # noqa: E402
from stress_engine import scenarios as sc  # noqa: E402


@pytest.fixture(scope="module")
def cfg():
    c = sc.load_config()
    return c, replace(c.anchors, horizon_quarters=20)


def test_display_path_starts_today_and_covers_five_years(cfg):
    c, a = cfg
    d = cv.display_path(c.presets["SEVERE"], a)
    assert set(d) == set(cv.CURVES)
    for v, vals in d.items():
        assert len(vals) == 21
    assert d["cash_rate"][0] == pytest.approx(a.start["cash_rate"])
    assert d["sa_hpi_change_from_now"][0] == 0.0
    assert min(d["sa_hpi_change_from_now"]) < -20          # SEVERE prices fall, shown in %


def test_untouched_preset_is_returned_as_is(cfg):
    c, a = cfg
    base = c.presets["HPI_15"]
    drawn = {v: vals[1:] for v, vals in cv.display_path(base, a).items()}
    assert cv.reshape(base, drawn, a) is base
    assert cv.reshape(base, None, a) is base


@pytest.mark.parametrize("var", list(cv.CURVES))
def test_dragged_curve_is_the_path_the_engine_runs(cfg, var):
    c, a = cfg
    base = c.presets["BASE"]
    drawn = {v: vals[1:] for v, vals in cv.display_path(base, a).items()}
    bump = np.exp(-((np.arange(1, 21) - 8) ** 2) / 8.0) * {"cash_rate": 1.5, "sa_hpi_change_from_now": -12,
                                                          "sa_unemployment_rate": 3}[var]
    drawn[var] = list(np.round(np.array(drawn[var]) + bump, 2))
    s = cv.reshape(base, drawn, a)
    assert s.scenario_id == "CUSTOM"
    assert s.paths[var].keypoints is not None
    others = [v for v in cv.CURVES if v != var]
    assert all(s.paths[v] == base.paths[v] for v in others)  # the other curves keep the preset's spec
    shown = cv.display_path(s, a)[var][1:]
    assert np.allclose(shown, drawn[var], atol=1e-6 + 10 ** -sc.VARIABLES[var].decimals * cv.CURVES[var][3])


def test_best_case_is_milder_than_baseline(cfg):
    c, a = cfg
    best = sc.build_paths(cv.BEST, a)
    base = sc.build_paths(c.presets["BASE"], a)
    assert (best.sa_unemployment_rate <= base.sa_unemployment_rate + 1e-9).all()
    assert (best.sa_hpi_change_from_now >= base.sa_hpi_change_from_now - 1e-9).all()
    assert (best.cash_rate <= base.cash_rate + 1e-9).all()
    assert sc.check(best) == []


def test_rate_shock_holds_rates_up_without_rescue_cuts(cfg):
    c, a = cfg
    d = cv.display_path(cv.SHOCK, a)
    cash = d["cash_rate"]
    assert cash[3] == pytest.approx(a.start["cash_rate"] + 2.5)
    assert min(cash[3:13]) == pytest.approx(a.start["cash_rate"] + 2.5)   # held two years
    assert min(cash[1:]) > a.start["cash_rate"]                           # never cut below today
    assert max(d["sa_unemployment_rate"]) < max(cv.display_path(c.presets["SEVERE"], a)["sa_unemployment_rate"])
    assert not sc.check(sc.build_paths(cv.SHOCK, a))
