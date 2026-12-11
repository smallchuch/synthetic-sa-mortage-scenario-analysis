"""Tests for stress_engine/lgd_ead.py (Stage 3: placeholder EAD and LGD).

Same small made-up SA2 grid and 4,000-loan book as the PD tests.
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
from stress_engine import lgd_ead as le, pd_model as pdm, scenarios as sc  # noqa: E402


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
    pd_model = pdm.LogisticPD.from_config(book=book, areas=areas, anchors=cfg.anchors)
    ead, lgd = le.SimpleEAD.from_config(), le.CollateralLGD.from_config()
    res = {s: le.run(book, areas, cfg.presets[s], cfg.anchors, pd_model, ead, lgd) for s in ["BASE", "SEVERE", "HPI_30"]}
    return book, areas, cfg, pd_model, ead, lgd, res


def test_shape_and_bounds(setup):
    *_, res = setup
    x = res["SEVERE"].loan_quarter
    assert len(x) == len(res["SEVERE"].pd_result.loan_quarter)
    for c in ["lgd_gross", "lgd_net", "p_sale"]:
        assert x[c].between(0, 1).all(), c
    assert (x.lgd_net <= x.lgd_gross + 1e-12).all()       # protection never adds loss
    assert (x.ead >= x.balance).all()                      # arrears and redraw only add


def test_ead_components(setup):
    book, *_ = setup
    f = pd.DataFrame({"balance": [100_000.0], "rate": [6.0], "redraw_available": [8_000.0], "offset_balance": [5_000.0]})
    e = le.SimpleEAD(months_of_arrears_capitalised=3, redraw_ccf=0.5)
    assert e.predict(f)[0] == pytest.approx(100_000 + 100_000 * 0.06 / 12 * 3 + 4_000)
    assert le.SimpleEAD(redraw_ccf=0.5, offset_netting=True).predict(f)[0] == pytest.approx(100_000 + 1_500 + 4_000 - 5_000)


def test_lgd_rises_with_price_falls(setup):
    *_, ead, lgd, res = setup
    w = le.teaching_waterfall(ead, lgd)
    g = w.loc["LGD gross (cure or sale)"]
    assert g["prices flat"] < g["prices -15%"] < g["prices -30%"]
    assert w.loc["LGD net", "prices -30%, LMI"] < w.loc["LGD net", "prices -30%"]
    assert w.loc["shortfall if sold", "prices flat"] == 0       # equity absorbs the loss


def test_scenario_ordering(setup):
    *_, res = setup
    def lgd12(r):
        x = r.loan_quarter
        return np.average(x.lgd_gross, weights=x.default_in_q * x.ead)
    assert lgd12(res["BASE"]) < lgd12(res["HPI_30"])
    assert lgd12(res["BASE"]) < lgd12(res["SEVERE"])


def test_lgd_curve_increasing_in_lvr(setup):
    *_, res = setup
    t = le.lgd_by_band(res["SEVERE"])
    assert t.lgd_gross.is_monotonic_increasing
    assert t.p_sale.is_monotonic_increasing


def test_sale_uses_later_quarter_value(setup):
    *_, res = setup
    x = res["SEVERE"].loan_quarter
    one = x[x.loan_id == x.loan_id.iloc[0]].set_index("quarter")
    assert one.loc[1, "value_at_sale"] == pytest.approx(one.loc[5, "property_value"])
    assert one.loc[12, "value_at_sale"] == pytest.approx(one.loc[12, "property_value"])   # held after horizon


def test_floor_and_swap(setup):
    book, areas, cfg, pd_model, ead, lgd, res = setup
    floored = le.CollateralLGD.from_config(lgd_floor=0.10)
    r = le.attach(res["BASE"].pd_result, book, sc.to_sa2(sc.build_paths(cfg.presets["BASE"], cfg.anchors), areas,
                                                          cfg.anchors), ead, floored)
    assert r.loan_quarter.lgd_gross.min() >= 0.10

    class FlatLGD:
        name = "flat_20pct"

        def predict(self, f):
            return pd.DataFrame({"lgd_gross": np.full(len(f), 0.2), "lgd_net": np.full(len(f), 0.2)}, index=f.index)

    class BadLGD:
        name = "bad"

        def predict(self, f):
            return pd.DataFrame({"lgd": np.zeros(len(f))}, index=f.index)

    sa2 = sc.to_sa2(sc.build_paths(cfg.presets["BASE"], cfg.anchors), areas, cfg.anchors)
    flat = le.attach(res["BASE"].pd_result, book, sa2, ead, FlatLGD())
    assert np.allclose(flat.by_quarter.lgd_gross_defaulters, 0.2)
    with pytest.raises(ValueError):
        le.attach(res["BASE"].pd_result, book, sa2, ead, BadLGD())
