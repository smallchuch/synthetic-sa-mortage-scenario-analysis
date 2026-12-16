"""Tests for dashboard/map_view.py: the per-SA2, per-quarter frames behind the animated map.

The map must tell the same story as the engine: SA2 losses add up to the book's loss, and the
portfolio readouts match the engine's own quarterly summary. Same made-up SA2 grid as the other tests.
"""
import os
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "data_generation"))
sys.path.insert(0, os.path.join(ROOT, "dashboard"))
import build_sa2_areas  # noqa: E402
import generate_sa_mortgages as gen  # noqa: E402
import map_view  # noqa: E402
from stress_engine import challenge as ch  # noqa: E402
from stress_engine import scenarios as sc  # noqa: E402


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    rng = np.random.default_rng(3)
    rows = [{"sa2_code": f"{sa4}{j:06d}", "sa2_name": f"Area {sa4}-{j}", "sa4_code": sa4,
             "sa2_lat": -34.9 + rng.normal(0, 0.3), "sa2_lon": 138.6 + rng.normal(0, 0.3)}
            for sa4 in range(401, 408) for j in range(4)]
    areas = build_sa2_areas.build(pd.DataFrame(rows))
    out = tmp_path_factory.mktemp("book")
    loans, borrowers, properties = gen.generate(1500, 11, areas)
    db, _ = gen.write_outputs(str(out), loans, borrowers, properties, areas)
    setup, cfg = ch.default_setup(db)
    scen = cfg.presets["SEVERE"]
    res = setup.run(scen)
    paths = sc.build_paths(scen, setup.anchors)
    return setup, res, map_view.frames(res, paths, setup, "Severe", 0.01)


def test_shapes_of_frames(run):
    setup, res, fr = run
    assert set(fr["sa2"]) == set(setup.book.sa2_code.astype(str))
    for d in fr["sa2"].values():
        assert set(d) == set(map_view.METRICS)
        assert all(len(v) == 13 for v in d.values())        # today + 12 quarters
        assert d["loss_rate"][0] == 0 and d["lgd"][0] is None


def test_book_loss_matches_engine(run):
    setup, res, fr = run
    assert fr["totals"]["loss_m"][-1] == pytest.approx(res.loan_quarter.el_net.sum() / 1e6, rel=1e-3)


def test_sa2_profit_adds_up_to_the_book(run):
    """Per-area profit / loss uses the engine's own income rule, so the areas add up to the book's
    profit after losses (the engine's capital path at 1% a year)."""
    setup, res, fr = run
    from dataclasses import replace
    from stress_engine import expected_loss as el
    cap = el.capital_path(res.loan_quarter, replace(setup.capital_settings, pre_provision_profit_rate_pa=0.01),
                          setup.starting_rwa)
    book = (cap.profit.sum() - cap.el.sum()) / 1e6
    total = sum(d["pl_m"][-1] for d in fr["sa2"].values())
    assert total == pytest.approx(book, rel=1e-3, abs=1e-3)
    assert fr["totals"]["pl_m"][-1] == pytest.approx(book, rel=1e-3, abs=1e-3)
    assert all(d["pl_m"][0] == 0 for d in fr["sa2"].values())


def test_totals_match_engine_summary(run):
    setup, res, fr = run
    bq = res.by_quarter.sort_values("quarter")
    assert np.allclose(fr["totals"]["loss_rate"][1:], bq.cum_loss_rate_net, atol=1e-5)  # frames are rounded to 5 dp
    assert np.allclose(fr["totals"]["cet1"], res.capital.sort_values("quarter").cet1_ratio, atol=1e-5)


def test_cumulative_metrics_never_fall(run):
    _, _, fr = run
    for d in fr["sa2"].values():
        for m in ("loss_rate", "default_rate", "ead_m"):
            assert all(b >= a - 1e-9 for a, b in zip(d[m], d[m][1:]))


def test_colours_diverge_around_baseline(run):
    """White = the typical SA2 under Baseline; more loss is red, higher prices are purple."""
    _, _, fr = run
    mild = {"sa2": {k: {m: [0.0] * 13 for m in map_view.METRICS} for k in fr["sa2"]}}
    sc_loss = map_view._scale("loss_rate", False, fr, mild, fr)
    assert sc_loss["neutral"][0] == 0.0 and sc_loss["neutral"][-1] > 0
    assert sc_loss["bad"] > 0 and sc_loss["good"] > 0 and sc_loss["floor"] == 0.0
    sc_hpi = map_view._scale("hpi", True, mild, fr)
    assert sc_hpi["good_high"] and sc_hpi["neutral"][-1] == 0.0 and sc_hpi["floor"] is None
    assert sc_hpi["bad"] > 0          # falling prices are on the red side
    kinds = {k: r for k, (_, _, _, r) in map_view.METRICS.items()}
    assert kinds["hpi"] == "high_good" and kinds["pl_m"] == "high_good"
    assert all(r == "high_bad" for k, r in kinds.items() if k not in ("hpi", "pl_m"))
    sc_pl = map_view._scale("pl_m", True, fr, fr)          # profit / loss: white = break-even
    assert all(x == 0.0 for x in sc_pl["neutral"]) and sc_pl["floor"] is None


def test_profit_total_is_margin_minus_loss(run):
    _, res, fr = run
    c = res.capital.sort_values("quarter")
    assert fr["totals"]["profit_m"][0] == 0.0
    assert np.isclose(fr["totals"]["profit_m"][-1], (c.profit.sum() - c.el.sum()) / 1e6, atol=1e-4)


def test_capital_headline_is_the_low_point(run):
    _, res, fr = run
    t, c = fr["totals"], res.capital.sort_values("quarter").reset_index(drop=True)
    assert t["cet1_path"] == pytest.approx(c.cet1_ratio.tolist(), abs=1e-5)
    assert t["cet1"] == pytest.approx(c.cet1_ratio.cummin().tolist(), abs=1e-5)   # running minimum
    assert all(c.cet1_ratio[q] == pytest.approx(v, abs=1e-5) for q, v in zip(t["cet1_low_q"], t["cet1"]))
    assert next(iter(map_view.TOTALS)) == "cet1"                                # the big number on the map
    lgd = t["lgd"][-1]
    assert t["lgd_gross"][-1] >= lgd and 0 <= t["sale_share"][-1] <= 1 and t["protection_m"][-1] >= 0


def test_five_year_horizon_runs_through_engine_and_map(run):
    """The dashboard asks for 20 quarters through the engine's own horizon setting, with no engine change."""
    from dataclasses import replace
    setup, _, _ = run
    s20 = replace(setup, anchors=replace(setup.anchors, horizon_quarters=20))
    scen = sc.load_config().presets["SEVERE"]
    res = s20.run(scen)
    assert len(res.capital) == 21 and res.by_quarter.quarter.max() == 20
    fr = map_view.frames(res, sc.build_paths(scen, s20.anchors), s20, "Worst")
    assert len(fr["totals"]["loss_rate"]) == 21 and len(fr["factors"]["cash_rate"]) == 21
    some = next(iter(fr["sa2"].values()))
    assert len(some["loss_rate"]) == 21


def test_vs_rest_of_sa_scale_centres_on_the_scenario(run):
    """'vs rest of SA': cream = the median SA2 in the same scenario at each quarter."""
    _, _, fr = run
    rel = map_view._relative("loss_rate", False, fr)
    vals = np.array([d["loss_rate"] for d in fr["sa2"].values()], float)
    assert np.allclose(rel["neutral"], np.median(vals, axis=0), atol=1e-6)
    assert rel["bad"] > 0 and rel["good"] > 0 and not rel["good_high"]
    assert set(map_view._with_relative(fr)["rel"]) == set(map_view.METRICS)
