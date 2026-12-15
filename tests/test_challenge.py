"""Tests for stress_engine/challenge.py (Stage 5: sensitivity and reverse stress tests).

Same small made-up SA2 grid as the other stress-engine tests, smaller book to keep it quick.
"""
import os
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "data_generation"))
import build_sa2_areas  # noqa: E402
import generate_sa_mortgages as gen  # noqa: E402
from stress_engine import challenge as ch  # noqa: E402


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    rng = np.random.default_rng(3)
    rows = [{"sa2_code": f"{sa4}{j:06d}", "sa2_name": f"Area {sa4}-{j}", "sa4_code": sa4,
             "sa2_lat": -34.9 + rng.normal(0, 0.3), "sa2_lon": 138.6 + rng.normal(0, 0.3)}
            for sa4 in range(401, 408) for j in range(6)]
    areas = build_sa2_areas.build(pd.DataFrame(rows))
    out = tmp_path_factory.mktemp("book")
    loans, borrowers, properties = gen.generate(2000, 7, areas)
    db, _ = gen.write_outputs(str(out), loans, borrowers, properties, areas)
    return ch.default_setup(db)


def test_macro_sensitivity_rows(setup):
    s, cfg = setup
    t = ch.macro_sensitivity(s, cfg)
    assert list(t.index) == ["BASE", "Cash rate only", "House prices only", "Unemployment only",
                             "All together", "Sum of single shocks"]
    assert t.loc["All together", "el_net_$m"] > t.loc["BASE", "el_net_$m"]
    assert t.loc["All together", "cet1_trough"] < t.loc["BASE", "cet1_trough"]


def test_reverse_stress_hits_target(setup):
    s, cfg = setup
    r = ch.reverse_stress(s, cfg, targets={"buffer": s.capital_settings.buffer_floor_ratio}, tol=0.05)
    k = float(r.loc["buffer", "severity"])
    assert 0 < k <= 2
    assert ch.summarise(ch.run_state_paths(s, ch.severity_paths(s, cfg, k)))["cet1_trough"] \
        <= s.capital_settings.buffer_floor_ratio + 1e-9
    below = ch.summarise(ch.run_state_paths(s, ch.severity_paths(s, cfg, k - 0.05)))["cet1_trough"]
    assert below > s.capital_settings.buffer_floor_ratio


def test_lmi_flex_raises_loss_and_coef_flex_keeps_todays_pd(setup):
    s, cfg = setup
    flex = ch._flexes(s)
    sp = ch.sc.build_paths(cfg.presets["SEVERE"], s.anchors)
    ref = ch.summarise(ch.run_state_paths(s, sp))
    worse_lmi = ch.summarise(ch.run_state_paths(flex["LMI pays 50% of claims (from 85%)"][1](), sp))
    assert worse_lmi["el_net_$m"] > ref["el_net_$m"]
    s2 = flex["Unemployment PD sensitivity x2"][1]()
    assert abs(s2.pd_today_q.mean() - s.pd_today_q.mean()) < 1e-3
