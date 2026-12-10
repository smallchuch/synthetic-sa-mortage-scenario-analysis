"""Tests for stress_engine/scenarios.py (Stage 1: scenario design)."""
import json
import os
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "data_generation"))
from stress_engine import scenarios as sc  # noqa: E402
import generate_sa_mortgages as gen  # noqa: E402

# The hand-coded scenario table and formula the generator used before Stage 1,
# kept here only to prove the presets reproduce it exactly.
LEGACY = [
    ("BASE", -50, -0.03, 5.0, 6), ("RATE_100", 100, -0.05, 5.2, 4), ("RATE_200", 200, -0.10, 5.6, 6),
    ("HPI_15", 0, -0.15, 5.3, 8), ("HPI_30", 0, -0.30, 6.0, 10), ("UNEMP_8", -150, -0.12, 8.0, 6),
    ("SEVERE", 100, -0.35, 10.0, 8),
]


def legacy_paths():
    rows = []
    for sid, cash_bp, hpi_pk, u_pk, n in LEGACY:
        for q in range(1, 13):
            ramp = min(q / n, 1.0)
            after = max(q - n, 0)
            if sid == "SEVERE":
                cash_delta = 100 * min(q / 3, 1) - 250 * min(max(q - 3, 0) / 7, 1)
            else:
                cash_delta = cash_bp * ramp
            yq = 2026 * 4 + 3 + q
            rows.append({"scenario_id": sid, "quarter": q, "period": f"{yq // 4}Q{yq % 4 + 1}",
                         "cash_rate": round(max(4.85 + cash_delta / 100, 0.10), 2),
                         "sa_hpi_change_from_now": round(hpi_pk * ramp * (1 - 0.04 * after), 4),
                         "sa_unemployment_rate": round(4.7 + (u_pk - 4.7) * ramp * (1 - 0.05 * after), 2)})
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def cfg():
    return sc.load_config()


@pytest.fixture
def areas():
    return pd.DataFrame({"sa2_code": ["A", "B"], "hpi_beta": [1.3, 0.8], "unemployment_rate_now": [7.0, 3.5]})


def test_presets_reproduce_the_original_seven_scenarios_exactly(cfg):
    assert list(cfg.presets) == [x[0] for x in LEGACY]
    new = sc.build_all(cfg.presets, cfg.anchors)
    cols = ["scenario_id", "quarter", "period", "cash_rate", "sa_hpi_change_from_now", "sa_unemployment_rate"]
    pd.testing.assert_frame_equal(new[cols], legacy_paths(), check_dtype=False)


def test_anchors_match_generator_config(cfg):
    assert cfg.anchors.start["cash_rate"] == gen.CASH_RATE_NOW
    assert cfg.anchors.start["sa_unemployment_rate"] == gen.SA_UNEMPLOYMENT_NOW


def test_generator_tables_use_the_module(cfg, areas):
    scen, paths, sa2 = gen.scenario_tables(areas)
    assert len(scen) == 7 and len(paths) == 84 and len(sa2) == 168
    sev = scen.set_index("scenario_id").loc["SEVERE"]
    assert sev.peak_cash_rate_change_bp == 100 and sev.peak_sa_hpi_change == -0.35 and sev.quarters_to_peak == 8
    assert "cpi_inflation" in paths


def test_sa2_spread(cfg, areas):
    p = sc.build_paths(cfg.presets["HPI_30"], cfg.anchors)
    s = sc.to_sa2(p, areas, cfg.anchors)
    trough = p.set_index("quarter").loc[10]
    a = s[s.quarter == 10].set_index("sa2_code")
    assert a.loc["A", "sa2_hpi_change_from_now"] == pytest.approx(trough.sa_hpi_change_from_now * 1.3, abs=1e-4)
    assert a.loc["A", "sa2_hpi_change_from_now"] < a.loc["B", "sa2_hpi_change_from_now"]  # high beta falls more
    # the gap to the state rate widens as the state rate rises
    gap_now = 7.0 - 4.7
    assert a.loc["A", "sa2_unemployment_rate"] - trough.sa_unemployment_rate > gap_now


def test_customise_is_pure_and_drives_the_path(cfg):
    base = cfg.presets["BASE"]
    before = sc.scenario_to_dict(base)
    mine = sc.customise(base, sa_unemployment_rate={"peak": 7.5, "quarters_to_peak": 4})
    assert sc.scenario_to_dict(base) == before          # preset untouched
    p = sc.build_paths(mine, cfg.anchors)
    assert p.sa_unemployment_rate.iloc[3] == 7.5
    assert mine.scenario_id == "BASE_CUSTOM"
    with pytest.raises(TypeError):
        base.paths["cash_rate"] = None                   # read-only mapping


def test_slider_on_a_keypoint_variable_replaces_the_keypoints(cfg):
    sev = sc.customise(cfg.presets["SEVERE"], cash_rate={"peak": 300, "quarters_to_peak": 4})
    p = sc.build_paths(sev, cfg.anchors)
    assert p.cash_rate.iloc[3] == 7.85 and p.cash_rate.iloc[-1] == 7.85


def test_round_trip_through_dict_and_json(cfg):
    for s in cfg.presets.values():
        d = json.loads(json.dumps(sc.scenario_to_dict(s)))
        assert sc.scenario_from_dict(d) == s


def test_floors_and_missing_variables(cfg):
    deep = sc.Scenario("CUT", "Deep cuts", "", {"cash_rate": sc.PathSpec(-800, 4)})
    p = sc.build_paths(deep, cfg.anchors)
    assert p.cash_rate.min() == 0.10
    assert (p.sa_unemployment_rate == 4.7).all()          # unspecified -> flat at anchor
    assert any("floor" in m for m in sc.check(p))


def test_blend_severity_dial(cfg):
    a = cfg.anchors
    b = sc.build_paths(cfg.presets["BASE"], a, rounded=False)
    s = sc.build_paths(cfg.presets["SEVERE"], a, rounded=False)
    pd.testing.assert_series_equal(sc.blend(b, s, 0).sa_unemployment_rate, b.sa_unemployment_rate.round(2))
    pd.testing.assert_series_equal(sc.blend(b, s, 1).sa_unemployment_rate, s.sa_unemployment_rate.round(2))
    half = sc.blend(b, s, 0.5)
    assert b.sa_unemployment_rate.max() < half.sa_unemployment_rate.max() < s.sa_unemployment_rate.max()


def test_check_flags_implausible_and_incoherent_paths(cfg):
    weird = sc.customise(cfg.presets["BASE"], sa_unemployment_rate={"peak": 13}, cash_rate={"peak": 200},
                         cpi_inflation={"peak": 2.0})
    msgs = sc.check(sc.build_paths(weird, cfg.anchors))
    assert any("1990s" in m for m in msgs)
    assert any("RBA would usually be cutting" in m for m in msgs)
    assert any("barely fall" in m for m in msgs)
    assert sc.check(sc.build_paths(cfg.presets["BASE"], cfg.anchors)) == []


def test_bad_specs_are_rejected():
    with pytest.raises(ValueError):
        sc.PathSpec(1, 0)
    with pytest.raises(ValueError):
        sc.PathSpec(1, 4, keypoints=((5, 1.0), (3, 2.0)))
    with pytest.raises(ValueError):
        sc.Scenario("X", "X", "", {"gdp": sc.PathSpec(1, 4)})


def test_period_labels():
    assert sc.period_labels("2027Q1", 6) == ["2027Q1", "2027Q2", "2027Q3", "2027Q4", "2028Q1", "2028Q2"]
    assert sc.period_labels("2026Q3", 3) == ["2026Q3", "2026Q4", "2027Q1"]
