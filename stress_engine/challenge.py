"""Challenge the stress test: would a risk committee believe it?

Stage 5 (second half). Stages 1-4 give one number per scenario. A reviewer's
first questions are about how fragile that number is, so this module answers
four of them with the engine that is already built:

1. Which macro shock drives the loss?   `macro_sensitivity`: switch on one
                                        variable of the stress scenario at a
                                        time, on top of BASE. Shows whether
                                        the shocks add up or compound.
2. Which model assumption matters most? `assumption_sensitivity`: flex one
                                        PD/LGD/capital assumption at a time
                                        and rerun the same scenario (a
                                        tornado table).
3. How bad must it get to break us?     `reverse_stress`: search the severity
                                        dial (BASE -> SEVERE and beyond) for
                                        the point where the CET1 trough hits
                                        the buffer line and the minimum.
4. Where is the breaking frontier?      `breach_grid`: CET1 trough over a
                                        grid of unemployment peaks x house
                                        price falls.

Nothing here is a new model; it is all reruns of `expected_loss.Setup`.

    >>> from stress_engine import challenge as ch
    >>> setup, cfg = ch.default_setup("output/sa_mortgages.sqlite")
    >>> ch.macro_sensitivity(setup, cfg)
    >>> ch.assumption_sensitivity(setup, cfg)
    >>> ch.reverse_stress(setup, cfg)
"""
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import replace

import numpy as np
import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from stress_engine import expected_loss as el  # noqa: E402
from stress_engine import lgd_ead as le  # noqa: E402
from stress_engine import pd_model as pdm  # noqa: E402
from stress_engine import scenarios as sc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MACRO = ["cash_rate", "sa_hpi_change_from_now", "sa_unemployment_rate"]
LABEL = {"cash_rate": "Cash rate", "sa_hpi_change_from_now": "House prices", "sa_unemployment_rate": "Unemployment"}


def default_setup(db: str):
    """The Stage 4 setup with the default placeholder models."""
    book, areas = pdm.load_book(db)
    cfg = sc.load_config()
    pd_model = pdm.LogisticPD.from_config(book=book, areas=areas, anchors=cfg.anchors)
    return el.Setup.build(book, areas, cfg.anchors, pd_model, le.SimpleEAD.from_config(),
                          le.CollateralLGD.from_config()), cfg


def summarise(r: el.ELResult) -> dict:
    """The two numbers every challenge is judged on, plus the PD and LGD behind them."""
    f, cap = r.loan_quarter, r.capital
    return {"loss_rate_net": f.el_net.sum() / r.starting_balance, "el_net_$m": f.el_net.sum() / 1e6,
            "pd_12q": f.default_in_q.groupby(f.loan_id).sum().mean(),
            "lgd_net": f.el_net.sum() / max(f.defaulted_ead.sum(), 1e-9),
            "cet1_trough": cap.cet1_ratio.min(), "trough_quarter": int(cap.loc[cap.cet1_ratio.idxmin(), "quarter"])}


def run_state_paths(setup: el.Setup, paths: pd.DataFrame, capital=None) -> el.ELResult:
    return setup.run_paths(paths, sc.to_sa2(paths, setup.areas, setup.anchors), capital)


# ----------------------------------------------------------------------------
# 1. Macro sensitivity: one shock at a time
# ----------------------------------------------------------------------------
def macro_sensitivity(setup: el.Setup, cfg: sc.Config, base: str = "BASE", stress: str = "SEVERE") -> pd.DataFrame:
    """BASE, then BASE with ONE variable replaced by its stress path, then the full stress.

    'Sum of single shocks' vs 'All together' is the interaction: if the full
    scenario loses more than the singles added up, the shocks compound (the
    double trigger: a borrower who loses their job AND has negative equity).
    """
    bp = sc.build_paths(cfg.presets[base], setup.anchors)
    spth = sc.build_paths(cfg.presets[stress], setup.anchors)
    rows = {"BASE": summarise(run_state_paths(setup, bp))}
    for v in MACRO:
        p = bp.copy()
        p[v] = spth[v].to_numpy()
        p["scenario_id"] = f"{base}+{v}"
        rows[f"{LABEL[v]} only"] = summarise(run_state_paths(setup, p))
    rows["All together"] = summarise(run_state_paths(setup, spth))
    t = pd.DataFrame(rows).T
    b = t.loc["BASE"]
    singles = t.loc[[f"{LABEL[v]} only" for v in MACRO]]
    t.loc["Sum of single shocks", ["loss_rate_net", "el_net_$m"]] = \
        b[["loss_rate_net", "el_net_$m"]] + (singles[["loss_rate_net", "el_net_$m"]] - b[["loss_rate_net", "el_net_$m"]]).sum()
    t.loc["Sum of single shocks", "cet1_trough"] = b.cet1_trough + (singles.cet1_trough - b.cet1_trough).sum()
    t["loss_vs_base_$m"] = t["el_net_$m"] - b["el_net_$m"]
    return t


# ----------------------------------------------------------------------------
# 2. Assumption sensitivity: one model setting at a time (tornado)
# ----------------------------------------------------------------------------
def _flexes(setup: el.Setup) -> dict:
    """name -> (why, function returning a modified Setup). Each is a plausible error, not a worst case."""
    m = setup.pd_model
    lg = setup.lgd_model
    cs = setup.capital_settings

    def rebuild(pd_model=m, lgd_model=lg, capital=cs):
        return el.Setup.build(setup.book, setup.areas, setup.anchors, pd_model, setup.ead_model, lgd_model, capital)

    def coef(**mult):
        """Multiply some coefficients, then re-solve the intercept so today's PD is unchanged:
        the flex then changes only how strongly PD responds to the scenario."""
        c = {k: ({**v, "value": v["value"] * mult[k]} if k in mult else v) for k, v in m.coefficients.items()}
        new = replace(m, coefficients=c)
        target = m.notes["calibration"]["target_annual_pd_today"]
        new.calibrate(pdm.today_drivers(setup.book, setup.areas, setup.anchors), target)
        return new

    def scaled(k):
        return pdm.FunctionPD(f"pd_x{k:g}", lambda d: np.clip(m.predict(d) * k, 0, 0.99))

    return {
        "PD level x1.5 (today and stressed)": ("Calibration error: real 12m PD is 1.5% not 1.0%.",
                                               lambda: rebuild(pd_model=scaled(1.5))),
        "PD level x0.67": ("The other way.", lambda: rebuild(pd_model=scaled(2 / 3))),
        "Unemployment PD sensitivity x2": ("Least evidence behind it; intercept re-solved so today's PD holds.",
                                           lambda: rebuild(pd_model=coef(unemployment_change=2))),
        "Negative-equity terms x2": ("How strongly price falls feed defaults (double trigger).",
                                     lambda: rebuild(pd_model=coef(negative_equity=2, double_trigger=2))),
        "Forced-sale discount +10pp": ("Fire-sale prices worse in a crowded market.",
                                       lambda: rebuild(lgd_model=replace(lg, forced_sale_discount={
                                           k: v + 0.10 for k, v in lg.forced_sale_discount.items()}))),
        "Workout 8 quarters (from 4)": ("Slower repossession: more holding cost, sale later in the trough.",
                                        lambda: rebuild(lgd_model=replace(lg, workout_quarters=8))),
        "LMI pays 50% of claims (from 85%)": ("Insurer disputes or insurer stress in a systemic event.",
                                              lambda: rebuild(lgd_model=replace(lg, lmi_claim_paid_share=0.50))),
        "Risk weights fully point-in-time": ("Capital PD/LGD follow the scenario (pit_weight 1).",
                                             lambda: rebuild(capital=replace(cs, pit_weight=1.0))),
        "Profit 1% a year before losses": ("Earnings absorb part of the loss (default assumes none).",
                                           lambda: rebuild(capital=replace(cs, pre_provision_profit_rate_pa=0.01))),
    }


def assumption_sensitivity(setup: el.Setup, cfg: sc.Config, scenario: str = "SEVERE") -> pd.DataFrame:
    """Rerun one scenario with each assumption flexed; sorted by impact on the CET1 trough."""
    sp = sc.build_paths(cfg.presets[scenario], setup.anchors)
    ref = summarise(run_state_paths(setup, sp))
    rows = {"Reference (as built)": {**ref, "why": ""}}
    for name, (why, make) in _flexes(setup).items():
        rows[name] = {**summarise(run_state_paths(make(), sp)), "why": why}
    t = pd.DataFrame(rows).T
    t["loss_rate_change"] = t.loss_rate_net.astype(float) - ref["loss_rate_net"]
    t["cet1_trough_change"] = t.cet1_trough.astype(float) - ref["cet1_trough"]
    head, rest = t.iloc[:1], t.iloc[1:]
    rest = rest.reindex(rest.cet1_trough_change.abs().sort_values(ascending=False).index)
    return pd.concat([head, rest])


# ----------------------------------------------------------------------------
# 3. Reverse stress test: how severe before capital breaks?
# ----------------------------------------------------------------------------
def severity_paths(setup: el.Setup, cfg: sc.Config, k: float, base="BASE", stress="SEVERE") -> pd.DataFrame:
    bp = sc.build_paths(cfg.presets[base], setup.anchors)
    spth = sc.build_paths(cfg.presets[stress], setup.anchors)
    return sc.blend(bp, spth, k, scenario_id=f"{stress}_x{k:.2f}")


def reverse_stress(setup: el.Setup, cfg: sc.Config, targets=None, base="BASE", stress="SEVERE",
                   lo=0.0, hi=2.0, tol=0.01) -> pd.DataFrame:
    """Severity k on the BASE -> SEVERE dial at which the CET1 trough first touches each target.

    Bisection: the trough falls as k rises (checked at the ends), so halve the
    bracket until it is narrower than `tol`. A reverse stress test starts from
    the outcome (the bank breaks) and asks what story gets there; the dial keeps
    the story fixed (SEVERE's shape) and finds its size.
    """
    s = setup.capital_settings
    targets = targets or {"Capital buffer line": s.buffer_floor_ratio, "Regulatory minimum": s.minimum_ratio}
    cache: dict[float, dict] = {}

    def trough(k):
        k = round(k, 4)
        if k not in cache:
            cache[k] = summarise(run_state_paths(setup, severity_paths(setup, cfg, k, base, stress)))
        return cache[k]["cet1_trough"]

    rows = {}
    for name, target in targets.items():
        a, b = lo, hi
        if trough(a) <= target:
            rows[name] = {"target_ratio": target, "severity": a, "note": "breached already at the low end"}
            continue
        if trough(b) > target:
            rows[name] = {"target_ratio": target, "severity": np.nan, "note": f"not breached even at x{hi:g}"}
            continue
        while b - a > tol:
            mid = (a + b) / 2
            a, b = (mid, b) if trough(mid) > target else (a, mid)
        p = severity_paths(setup, cfg, b, base, stress)
        rows[name] = {"target_ratio": target, "severity": b, "note": "",
                      "peak_unemployment": p.sa_unemployment_rate.max(),
                      "house_price_trough": p.sa_hpi_change_from_now.min(),
                      "peak_cash_rate": p.cash_rate.max(),
                      **{k: v for k, v in cache[round(b, 4)].items() if k != "trough_quarter"}}
    return pd.DataFrame(rows).T


# ----------------------------------------------------------------------------
# 4. Breach frontier: unemployment x house prices
# ----------------------------------------------------------------------------
def breach_grid(setup: el.Setup, cfg: sc.Config, unemployment=(5.0, 6.5, 8.0, 9.5, 11.0),
                hpi=(0.0, -0.10, -0.20, -0.30, -0.40), template="SEVERE") -> pd.DataFrame:
    """CET1 trough for each (unemployment peak, house-price fall), other paths as in `template`."""
    out = {}
    for h in hpi:
        col = {}
        for u in unemployment:
            s = sc.customise(cfg.presets[template], scenario_id=f"U{u:g}_H{h:g}",
                             sa_unemployment_rate={"peak": u}, sa_hpi_change_from_now={"peak": h})
            col[u] = summarise(setup.run(s))["cet1_trough"]
        out[h] = col
    t = pd.DataFrame(out)
    t.index.name, t.columns.name = "unemployment_peak_%", "house_price_change"
    return t


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Sensitivity and reverse stress tests on the placeholder engine.")
    ap.add_argument("--db", default=os.path.join(os.path.dirname(HERE), "output", "sa_mortgages.sqlite"))
    ap.add_argument("--out", help="folder for the CSVs")
    ap.add_argument("--skip-grid", action="store_true", help="skip the 25-run breach grid (~1 minute)")
    a = ap.parse_args(argv)
    setup, cfg = default_setup(a.db)
    pct = "{:.2%}".format
    print("PLACEHOLDER models: these show how fragile the numbers are, not a real bank's position.\n")
    tables = {"macro_sensitivity": macro_sensitivity(setup, cfg),
              "assumption_sensitivity": assumption_sensitivity(setup, cfg),
              "reverse_stress": reverse_stress(setup, cfg)}
    if not a.skip_grid:
        tables["breach_grid"] = breach_grid(setup, cfg)
    with pd.option_context("display.width", 220, "display.max_columns", None, "display.max_colwidth", 60):
        m = tables["macro_sensitivity"]
        print("1. Which shock drives the SEVERE loss? (one variable switched on at a time, on top of BASE)\n",
              m[["loss_rate_net", "loss_vs_base_$m", "cet1_trough"]].astype(float).round(4), "\n")
        t = tables["assumption_sensitivity"]
        print("2. Which assumption matters most? (SEVERE rerun with one setting flexed, sorted by CET1 impact)\n",
              t[["loss_rate_net", "cet1_trough", "loss_rate_change", "cet1_trough_change"]].astype(float).round(4), "\n")
        print("3. Reverse stress test: SEVERE scaled up or down until capital breaks\n",
              tables["reverse_stress"], "\n")
        if "breach_grid" in tables:
            print("4. CET1 trough by unemployment peak (rows) and house-price change (columns), "
                  f"buffer line {setup.capital_settings.buffer_floor_ratio:.2%}\n",
                  tables["breach_grid"].map(pct))
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        for k, v in tables.items():
            v.to_csv(os.path.join(a.out, f"{k}.csv"))
        print("\nwrote", a.out)


if __name__ == "__main__":
    main()
