"""Tests for stress_engine/pd_model.py (Stage 2: placeholder PD model).

Uses a small made-up SA2 grid (no ABS download) and a 4,000-loan book.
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
from stress_engine import pd_model as pdm, scenarios as sc  # noqa: E402


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    rng = np.random.default_rng(3)
    rows = [{"sa2_code": f"{sa4}{j:06d}", "sa2_name": f"Area {sa4}-{j}", "sa4_code": sa4,
             "sa2_lat": -34.9 + rng.normal(0, 0.3), "sa2_lon": 138.6 + rng.normal(0, 0.3)}
            for sa4 in range(401, 408) for j in range(6)]
    areas = build_sa2_areas.build(pd.DataFrame(rows))
    out = tmp_path_factory.mktemp("book")
    loans, borrowers, properties = gen.generate(4000, 7, areas)
    db, _ = gen.write_outputs(str(out), loans, borrowers, properties, areas)
    book, areas = pdm.load_book(db)
    cfg = sc.load_config()
    model = pdm.LogisticPD.from_config(book=book, areas=areas, anchors=cfg.anchors)
    return book, areas, cfg, model


def test_calibration_hits_target(setup):
    book, areas, cfg, model = setup
    today = pdm.today_drivers(book, areas, cfg.anchors)
    p = model.predict(today)
    assert np.mean(1 - (1 - p) ** 4) == pytest.approx(0.010, rel=1e-3)


def test_shape_and_bounds(setup):
    book, areas, cfg, model = setup
    r = pdm.run(book, areas, cfg.presets["SEVERE"], cfg.anchors, model)
    performing = (book.arrears_bucket < 90).sum()
    assert len(r.loan_quarter) == performing * cfg.anchors.horizon_quarters
    assert r.defaulted_at_start == (book.arrears_bucket >= 90).sum()
    assert r.loan_quarter.pd_q.between(0, 1).all()
    # cumulative PD never falls, and equals the sum of unconditional quarterly defaults
    lq = r.loan_quarter
    assert (lq.groupby("loan_id").cum_pd.diff().dropna() >= -1e-12).all()
    last = lq[lq.quarter == 12].set_index("loan_id").cum_pd
    assert np.allclose(last, lq.groupby("loan_id").default_in_q.sum().loc[last.index])


def test_stress_ordering(setup):
    book, areas, cfg, model = setup
    cum = {s: pdm.run(book, areas, cfg.presets[s], cfg.anchors, model).by_quarter.cum_pd.iloc[-1]
           for s in ["BASE", "RATE_200", "HPI_30", "SEVERE"]}
    assert cum["BASE"] < cum["RATE_200"] < cum["SEVERE"]
    assert cum["BASE"] < cum["HPI_30"] < cum["SEVERE"]


def test_rate_rise_moves_variable_not_fixed_before_expiry(setup):
    book, areas, cfg, model = setup
    up = sc.customise(cfg.presets["BASE"], cash_rate={"peak": 200, "quarters_to_peak": 1})
    sp = sc.build_paths(up, cfg.anchors)
    d = pdm.project_drivers(book, sp, sc.to_sa2(sp, areas, cfg.anchors), cfg.anchors, areas)
    q1 = d[d.quarter == 1].merge(book[["loan_id", "rate_type", "interest_rate", "fixed_expiry_date"]], on="loan_id")
    var = q1[q1.rate_type == "Variable"]
    assert np.allclose(var.rate, var.interest_rate + 2.0)
    fixed_long = q1[(q1.rate_type == "Fixed") & (q1.fixed_expiry_date > "2028-01-01")]
    assert np.allclose(fixed_long.rate, fixed_long.interest_rate)


def test_risks_compound(setup):
    *_, model = setup
    t = pdm.teaching_example(model)
    singles = t.drop(index=["base", "all together"]).odds_multiple
    assert (singles > 1).all()
    # logistic: odds multiply; the double trigger adds more on top
    assert t.loc["all together", "odds_multiple"] > singles.prod()


def test_layering_more_layers_more_risk(setup):
    book, areas, cfg, model = setup
    res = {s: pdm.run(book, areas, cfg.presets[s], cfg.anchors, model) for s in ["BASE", "SEVERE"]}
    t = pdm.layering_table(res, book, areas)
    assert t.SEVERE.is_monotonic_increasing
    assert (t.SEVERE / t.BASE).iloc[-1] > (t.SEVERE / t.BASE).iloc[0]


def test_any_model_can_be_swapped_in(setup):
    book, areas, cfg, _ = setup
    flat = pdm.FunctionPD("flat_2pc_annual", lambda d: np.full(len(d), 0.02), horizon="annual")
    r = pdm.run(book, areas, cfg.presets["BASE"], cfg.anchors, flat)
    assert r.model_name == "flat_2pc_annual"
    assert r.by_quarter.cum_pd.iloc[3] == pytest.approx(0.02, rel=1e-9)   # 4 quarters = 12 months
    with pytest.raises(TypeError):
        pdm.run(book, areas, cfg.presets["BASE"], cfg.anchors, object())
