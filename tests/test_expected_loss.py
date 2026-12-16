"""Tests for stress_engine/expected_loss.py (Stage 4: expected loss and capital view).

Same small made-up SA2 grid and 4,000-loan book as the PD and LGD tests.
"""
import os
import sys
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "data_generation"))
import build_sa2_areas  # noqa: E402
import generate_sa_mortgages as gen  # noqa: E402
from stress_engine import expected_loss as el, lgd_ead as le, pd_model as pdm, scenarios as sc  # noqa: E402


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
    s = el.Setup.build(book, areas, cfg.anchors, pd_model, le.SimpleEAD.from_config(), le.CollateralLGD.from_config())
    res = {i: s.run(cfg.presets[i]) for i in ["BASE", "HPI_30", "SEVERE"]}
    return book, areas, cfg, s, res


def test_el_is_pd_x_ead_x_lgd(setup):
    *_, res = setup
    f = res["SEVERE"].loan_quarter
    assert np.allclose(f.el_net, f.default_in_q * f.ead * f.lgd_net)
    assert (f.el_net <= f.el_gross + 1e-9).all()
    # a loan defaults at most once: its default probabilities over 12 quarters add to at most 1
    assert f.groupby("loan_id").default_in_q.sum().max() <= 1 + 1e-9
    h = el.headline(res)
    assert h.loc["SEVERE", "loss_rate_net"] == pytest.approx(f.el_net.sum() / res["SEVERE"].starting_balance)


def test_scenario_ordering(setup):
    *_, res = setup
    h = el.headline(res)
    assert h.loc["BASE", "el_net_$m"] < h.loc["HPI_30", "el_net_$m"] < h.loc["SEVERE", "el_net_$m"]
    assert h.loc["SEVERE", "cet1_trough"] < h.loc["BASE", "cet1_trough"]
    assert h.loc["SEVERE", "rwa_peak_change"] > h.loc["BASE", "rwa_peak_change"]


def test_attribution_adds_up(setup):
    *_, res = setup
    a = el.attribution(res["BASE"], res["SEVERE"])
    effects = a.loc[["PD effect", "EAD effect", "LGD effect"], "$m"].sum()
    assert effects == pytest.approx(a.loc["SEVERE EL", "$m"] - a.loc["BASE EL", "$m"], rel=1e-9)
    assert a.loc["BASE EL", "$m"] == pytest.approx(res["BASE"].loan_quarter.el_net.sum() / 1e6)
    # same scenario twice: nothing to explain
    z = el.attribution(res["BASE"], res["BASE"])
    assert np.allclose(z.loc[["PD effect", "EAD effect", "LGD effect"], "$m"], 0)


def test_irb_formula_known_value():
    # PD 1%, LGD 45%, R 0.15: K = 4.51%, risk weight K x 12.5 = 56.4% (the textbook Basel mortgage number)
    k = el.irb_k([0.01], [0.45], 0.15)[0]
    assert k == pytest.approx(0.0451, abs=2e-4)
    t = el.irb_teaching_table()
    assert (t.diff(axis=1).iloc[:, 1:] > 0).all().all()      # rises with PD
    assert (t.diff(axis=0).iloc[1:] > 0).all().all()         # rises with LGD


def test_capital_settings_behave(setup):
    *_, s, res = setup
    caps = pd.concat([r.capital for r in res.values()])
    q0 = caps[caps.quarter == 0]
    assert q0.cet1.nunique() == 1 and q0.cet1_ratio.iloc[0] == pytest.approx(s.capital_settings.starting_cet1_ratio)
    loss = res["SEVERE"].loss
    rigid = s.attach(loss, replace(s.capital_settings, pit_weight=0.0)).capital
    loose = s.attach(loss, replace(s.capital_settings, pit_weight=1.0)).capital
    assert rigid.rwa.max() < loose.rwa.max()
    profit = s.attach(loss, replace(s.capital_settings, pre_provision_profit_rate_pa=0.01)).capital
    assert profit.cet1_ratio.min() > res["SEVERE"].capital.cet1_ratio.min()
    lf = res["SEVERE"].loan_quarter
    assert (lf.lgd_irb >= s.capital_settings.lgd_floor - 1e-12).all()
    assert (lf.risk_weight >= s.capital_settings.rw_floor - 1e-12).all()


def test_segments_and_sa2(setup):
    book, areas, _, _, res = setup
    for col in ["first_home_buyer", "lvr_band_today", "suburb_maturity", "region_name"]:
        t = el.by_segment(res["SEVERE"], col, book, areas)
        assert t.el_share.sum() == pytest.approx(1) and t.balance_share.sum() == pytest.approx(1)
    sa2 = el.by_sa2(res["SEVERE"], book, areas)
    assert sa2.el_share.sum() == pytest.approx(1)
    assert sa2["el_net_$m"].sum() == pytest.approx(res["SEVERE"].loan_quarter.el_net.sum() / 1e6)
    lvr = el.by_segment(res["SEVERE"], "lvr_band_today", book, areas)
    assert lvr.loss_rate_net.iloc[-1] > lvr.loss_rate_net.iloc[0]   # 90%+ loses more than <60%


def _toy_capital(el_by_q, profit_rate=0.04, rwa=None, **kw):
    """capital_path on a hand-made one-loan table: balance 100, losses per quarter as given."""
    n = len(el_by_q)
    f = pd.DataFrame({"quarter": range(1, n + 1), "survival": 1.0, "default_in_q": 0.0, "balance": 100.0,
                      "expected_rwa": rwa or [100.0] * n, "el_net": el_by_q})
    s = el.CapitalSettings(starting_cet1_ratio=0.10, pre_provision_profit_rate_pa=profit_rate, **kw)
    return el.capital_path(f, s, starting_rwa=100.0).iloc[1:].reset_index(drop=True)


def test_tax_on_profit_after_losses_with_losses_carried_forward():
    # profit 1.0 a quarter; losses 0, 3, 0, 0 -> pre-tax 1, -2, 1, 1
    c = _toy_capital([0.0, 3.0, 0.0, 0.0], tax_rate=0.3)
    assert c.tax.tolist() == pytest.approx([0.3, 0.0, 0.0, 0.0])        # the -2 is used up by the next two quarters
    c = _toy_capital([0.0, 3.0, 0.0, 0.0, 0.0], tax_rate=0.3)
    assert c.tax.iloc[-1] == pytest.approx(0.3)                         # taxed again once the loss is used
    assert _toy_capital([0.0, 3.0], tax_rate=0.0).tax.sum() == 0.0      # engine default: no tax


def test_no_payout_through_a_stress_and_for_a_year_after():
    # a loss in quarter 3 pushes the ratio below the start; profit then rebuilds it
    c = _toy_capital([0.0, 0.0, 3.0] + [0.0] * 9, pay_out_above_start=True, payout_lock_quarters=4)
    below = c.cet1_ratio < 0.10 - 1e-9
    assert c.dividends.iloc[:2].gt(0).all()                              # normal times: surplus paid out
    first_back = int(np.argmax(~below.to_numpy() & (np.arange(len(c)) > 2)))
    assert c.dividends.iloc[2:first_back + 4].eq(0).all()                # nothing while below, nor for 4 quarters after
    assert c.dividends.iloc[first_back + 4:].gt(0).any()                 # then the surplus is released
    assert c.cet1_ratio.iloc[-1] == pytest.approx(0.10)
    unlocked = _toy_capital([0.0, 0.0, 3.0] + [0.0] * 9, pay_out_above_start=True, payout_lock_quarters=0)
    assert unlocked.dividends.iloc[first_back + 1:first_back + 4].gt(0).any()
