"""Stress-testing dashboard for the synthetic SA mortgage book (Stage 5: reporting).

Three tabs:

* Map: the SA2 map. Press play and watch losses, defaults, LGD, EAD or LVR
  spread across South Australia quarter by quarter.
* Controls: the scenario set-up. Pick one of four scenarios (Best, Baseline,
  Rate shock, Worst); it draws the cash rate, house price and unemployment
  curves, and any curve can be dragged to reshape it. Best, Baseline and Worst
  stay on every chart as reference lines, and the outcome row (profit, loss,
  capital, defaults) reruns when a curve is let go.
* Breaking point: a reverse stress test. How much worse than the scenario on
  screen before the bank's capital falls through its buffer and minimum?

The dashboard runs a 5-year horizon (20 quarters) through the engine's own
`horizon_quarters` setting; the engine, presets and Stage 1-4 scripts keep
their 3-year default. Likewise the dashboard assumes the book earns 1.0% a
year before credit losses (DASH_PROFIT; Chuch's choice, 2026-12-15), so profit
after losses can be shown, while the engine's own default stays 0.

Run from the repository root, after building output/sa_mortgages.sqlite:

    streamlit run dashboard/app.py

Every number comes from the placeholder PD, EAD and LGD models of Stages 2-3.
The dashboard adds no modelling: it builds `expected_loss.Setup` once and calls
`Setup.run_paths` per scenario, exactly as the command-line scripts do.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import replace

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
import curves as cv  # noqa: E402
import map_view  # noqa: E402
import theme as th  # noqa: E402
from stress_engine import challenge as ch  # noqa: E402
from stress_engine import expected_loss as el  # noqa: E402
from stress_engine import lgd_ead as le  # noqa: E402
from stress_engine import pd_model as pdm  # noqa: E402
from stress_engine import scenarios as sc  # noqa: E402

DB = os.environ.get("SA_MORTGAGE_DB", os.path.join(ROOT, "output", "sa_mortgages.sqlite"))
HORIZON = 20  # quarters shown on the dashboard (5 years). The engine default stays 12.
DASH_PROFIT = 0.01  # profit before credit losses, a year, on performing lending. Engine default stays 0.
SHORT = {"BEST": "Best", "BASE": "Baseline", "SHOCK": "Rate shock", "SEVERE": "Worst"}
BEST, CURVES = cv.BEST, cv.CURVES
REFS = {"best": "BEST", "base": "BASE", "worst": "SEVERE"}
# Both components are plain HTML + JS (no build step). They stay mounted across reruns,
# so new numbers blend in on screen instead of reloading.
stress_map = components.declare_component("stress_map", path=os.path.join(HERE, "stress_map"))
curve_editor = components.declare_component("curve_editor", path=os.path.join(HERE, "curve_editor"))

st.set_page_config(page_title="SA mortgage stress test", layout="wide", initial_sidebar_state="collapsed")
st.markdown(th.CSS, unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# Engine (cached: Setup once per database, one run per distinct scenario)
# ----------------------------------------------------------------------------
@st.cache_resource(show_spinner="Loading the loan book (once)...")
def get_setup(db: str):
    """The Stage 4 setup (as challenge.default_setup) with the calendar stretched to HORIZON quarters."""
    book, areas = pdm.load_book(db)
    cfg = sc.load_config()
    anchors = replace(cfg.anchors, horizon_quarters=HORIZON)
    pd_model = pdm.LogisticPD.from_config(book=book, areas=areas, anchors=anchors)
    setup = el.Setup.build(book, areas, anchors, pd_model, le.SimpleEAD.from_config(), le.CollateralLGD.from_config())
    return setup, cfg


@st.cache_resource(max_entries=16, show_spinner=False)
def get_loss(db: str, scenario_json: str):
    setup, _ = get_setup(db)
    sp = sc.build_paths(sc.scenario_from_dict(json.loads(scenario_json)), setup.anchors)
    return setup.run_paths(sp, sc.to_sa2(sp, setup.areas, setup.anchors)).loss, sp


@st.cache_resource(max_entries=32, show_spinner=False)
def get_result(db: str, scenario_json: str, capital_json: str):
    setup, _ = get_setup(db)
    loss, sp = get_loss(db, scenario_json)
    return setup.attach(loss, replace(setup.capital_settings, **json.loads(capital_json))), sp


@st.cache_data(max_entries=24, show_spinner=False)
def get_frames(db: str, scenario_json: str, capital_json: str, name: str):
    setup, _ = get_setup(db)
    res, sp = get_result(db, scenario_json, capital_json)
    return map_view.frames(res, sp, setup, name)


@st.cache_data(show_spinner="Drawing SA2 boundaries (once)...")
def get_shapes(db: str):
    setup, _ = get_setup(db)
    return map_view.shapes(setup.areas)


@st.cache_data(max_entries=8, show_spinner=False)
def get_breaking(db: str, scenario_json: str, capital_json: str):
    """Capital ratio low point as the scenario is scaled: severity k blends Baseline (0) to the
    scenario (1) and beyond, quarter by quarter, on every path (scenarios.blend)."""
    setup, cfg = get_setup(db)
    capital = replace(setup.capital_settings, **json.loads(capital_json))
    bp = sc.build_paths(cfg.presets["BASE"], setup.anchors)
    spth = sc.build_paths(sc.scenario_from_dict(json.loads(scenario_json)), setup.anchors)
    rows = []
    for k in np.round(np.arange(0, 2.01, 0.25), 2):
        p = sc.blend(bp, spth, float(k), scenario_id=f"x{k:g}")
        r = ch.summarise(ch.run_state_paths(setup, p, capital))
        rows.append({"severity": float(k), "cet1_trough": r["cet1_trough"], "loss_rate": r["loss_rate_net"],
                     "unemployment": p.sa_unemployment_rate.max(), "prices": p.sa_hpi_change_from_now.min(),
                     "cash_rate": p.cash_rate.max()})
    return pd.DataFrame(rows)


if not os.path.exists(DB):
    st.error(f"No database at {DB}. Build it first (README, Quick start, steps 1-2).")
    st.stop()
setup, cfg = get_setup(DB)
# Four scenarios: the two tails, the central case, and one special case (curves.SHOCK).
# The engine's other presets (rates +1%, prices -15%, ...) stay in the engine for Stages 1-4.
PRESETS = {"BEST": BEST, "BASE": cfg.presets["BASE"], "SHOCK": cv.SHOCK, "SEVERE": cfg.presets["SEVERE"]}
presets = list(PRESETS)
# Dashboard capital view: 1% profit a year, and capital above the starting ratio paid out as dividends
# (otherwise retained profit lifts the ratio for ever). Engine defaults: 0 and off.
s0 = replace(setup.capital_settings, pre_provision_profit_rate_pa=DASH_PROFIT, pay_out_above_start=True)


def display_path(scenario: sc.Scenario) -> dict[str, list[float]]:
    return cv.display_path(scenario, setup.anchors)


# ----------------------------------------------------------------------------
# Scenario state: a preset, optionally reshaped by dragging its curves
# ----------------------------------------------------------------------------
def on_preset():
    if st.session_state.preset is None:  # clicking the active pill deselects it: keep the last one
        st.session_state.preset = st.session_state.last_preset
    st.session_state.last_preset = st.session_state.preset
    st.session_state.round += 1          # new token: the curve editor adopts the preset's curves
    st.session_state.drawn = None


def reset_capital():
    st.session_state.cet1 = s0.starting_cet1_ratio * 100
    st.session_state.pit = s0.pit_weight
    st.session_state.ppp = s0.pre_provision_profit_rate_pa * 100


if "preset" not in st.session_state:
    st.session_state.preset = st.session_state.last_preset = "SEVERE"
    st.session_state.round, st.session_state.drawn, st.session_state.applied = 0, None, 0
    reset_capital()
for _k in ["cet1", "pit", "ppp", "last_preset"]:  # keep values alive while the Capital panel is closed
    st.session_state[_k] = st.session_state[_k]
token = f"{st.session_state.preset}:{st.session_state.round}"

# What the curve editor sent back last (it keeps its own value between reruns).
_val = st.session_state.get("curves")
if _val and _val.get("token") == token and _val.get("n", 0) != st.session_state.applied:
    st.session_state.drawn, st.session_state.applied = _val["values"], _val["n"]


def current_scenario() -> sc.Scenario:
    """The preset, with any dragged curve replaced by its hand-drawn quarterly path (PathSpec.keypoints)."""
    return cv.reshape(PRESETS[st.session_state.preset], st.session_state.drawn, setup.anchors)


# ----------------------------------------------------------------------------
# Header and controls (shared by every tab)
# ----------------------------------------------------------------------------
if st.session_state.preset not in PRESETS:  # a scenario from an older version of the dashboard
    st.session_state.preset = st.session_state.last_preset = "SEVERE"
c_eb, c_vs, c_cmp, c_adj = st.columns([7.2, 0.5, 1.6, 1.1], vertical_alignment="center")
c_eb.markdown('<p class="eyebrow">SA mortgage book · stress test · 5 years</p>', unsafe_allow_html=True)
c_vs.markdown('<div class="vs-label">vs</div>', unsafe_allow_html=True)
compare = c_cmp.selectbox("Compare with", presets, index=presets.index("BASE"), format_func=SHORT.get,
                          label_visibility="collapsed", help="The map's side-by-side view compares against this.")
tab_map, tab_time, tab_break = st.tabs(["Map", "Controls", "Breaking point"])
with tab_time:  # the scenario picker lives on the Controls tab, above the curves it draws
    st.segmented_control("Scenario", presets, key="preset", on_change=on_preset, format_func=SHORT.get,
                         label_visibility="collapsed",
                         help="Best and Worst are the two tails, Baseline the central case. Rate shock: "
                              + cv.SHOCK.description)
scen = current_scenario()
custom_capital = (abs(st.session_state.cet1 - s0.starting_cet1_ratio * 100) > 1e-9 or abs(st.session_state.pit - s0.pit_weight) > 1e-9
                  or abs(st.session_state.ppp - s0.pre_provision_profit_rate_pa * 100) > 1e-9)
with c_adj.popover("Capital ●" if custom_capital else "Capital", width="stretch",
                   help="Bank capital settings. They change the capital ratio, not the losses."):
    st.slider("Starting capital ratio (%)", 8.0, 14.0, step=0.25, key="cet1",
              help="CET1 ratio today: the bank's own capital over its risk-weighted lending.")
    st.slider("Risk weights follow the scenario", 0.0, 1.0, step=0.05, key="pit",
              help="0 = risk weights stay at today's level; 1 = they rise fully with stressed PDs (pit_weight).")
    st.slider("Profit before losses (% a year)", 0.0, 2.0, step=0.1, key="ppp",
              help="The book's margin after funding and running costs, before credit losses, as a % of performing "
                   "lending a year. Real mortgage books earn roughly 0.8-1.2%. It adds to profit and rebuilds capital "
                   "every quarter; 0 shows the credit loss alone.")
    st.button("Reset", on_click=reset_capital, width="stretch")

cap = {"starting_cet1_ratio": st.session_state.cet1 / 100, "pit_weight": st.session_state.pit,
       "pre_provision_profit_rate_pa": st.session_state.ppp / 100, "pay_out_above_start": True}
cap_json = json.dumps(cap, sort_keys=True)


def sj(s_: sc.Scenario) -> str:
    return json.dumps(sc.scenario_to_dict(s_), sort_keys=True)


scen_json, cmp_json = sj(scen), sj(PRESETS[compare])
res, paths = get_result(DB, scen_json, cap_json)
cmp_res, cmp_paths = get_result(DB, cmp_json, cap_json)
s = replace(s0, **cap)
scen_label = SHORT.get(scen.scenario_id, scen.name)
cmp_label = SHORT[compare]
for w in sc.check(paths):
    st.toast(w)

# ----------------------------------------------------------------------------
# 1. Map (the main view)
# ----------------------------------------------------------------------------
quarters = ["Today"] + list(paths.sort_values("quarter").period)
with tab_map:
    stress_map(data=map_view.payload(get_shapes(DB), get_frames(DB, scen_json, cap_json, scen_label),
                                     get_frames(DB, cmp_json, cap_json, cmp_label), quarters, s,
                                     baseline=get_frames(DB, sj(PRESETS["BASE"]), cap_json, "Baseline"),
                                     references=(get_frames(DB, sj(PRESETS["SEVERE"]), cap_json, "Worst"),
                                                 get_frames(DB, sj(PRESETS["BEST"]), cap_json, "Best")),
                                     height=720),
               key="stress_map", default=None)


# ----------------------------------------------------------------------------
# 2. Controls: pick a scenario, drag its curves, watch the outcome
# ----------------------------------------------------------------------------
def outcomes(r) -> dict[str, list]:
    """Quarter 0 (today) .. HORIZON of the four outcome lines."""
    q = r.by_quarter.sort_values("quarter")
    c = r.capital.sort_values("quarter")
    n = len(setup.pd_today_q)
    # profit after losses in each quarter, at an annual rate, as a share of today's lending
    profit = (c.profit - c.el).to_numpy()[1:] * 4 / r.starting_balance
    return {"profit": [None] + [round(float(x), 6) for x in profit],
            "loss": [0.0] + [round(float(x), 6) for x in q.cum_loss_rate_net],
            "cet1": [round(float(x), 6) for x in r.capital.sort_values("quarter").cet1_ratio],
            "defaults": [None] + [round(float(x) / n, 6) for x in q.expected_defaults]}


with tab_time:
    ref_res = {k: get_result(DB, sj(PRESETS[v]), cap_json)[0] for k, v in REFS.items()}
    ref_curves = {k: display_path(PRESETS[v]) for k, v in REFS.items()}
    ref_out = {k: outcomes(r) for k, r in ref_res.items()}
    mine_out = outcomes(res)
    preset_curves = display_path(PRESETS[st.session_state.preset])
    mine_curves = display_path(scen)
    panels = [{"key": v, "kind": "edit", "label": c[0], "tip": c[1], "fmt": c[2], "min": c[4], "max": c[5],
               "step": c[6], "preset": preset_curves[v], "mine": mine_curves[v],
               **{k: ref_curves[k][v] for k in REFS}} for v, c in CURVES.items()]
    out_meta = [
        ("profit", "Profit after losses", "pct2", "What the book earns in each quarter, at a yearly rate, as a share "
         "of today's lending: the margin before losses (Capital settings, 1% a year by default) minus that quarter's "
         "credit losses. A loan book makes money in normal times; only a deep stress pushes it below zero.",
         [{"v": 0.0, "label": "Break-even", "color": "#8a8a8a"}], False),
        ("loss", "Loss so far", "pct2", "Running total of money lost, after mortgage insurance and the sale of the "
         "home, as a share of today's lending.", [], True),
        ("cet1", "Capital ratio", "pct1", "CET1: the bank's own capital over its risk-weighted lending. Below the "
         "buffer line dividends and bonuses stop; below the minimum the regulator steps in. Profit that would lift "
         "the ratio above where it started is paid out as dividends, so profit only rebuilds capital after losses.",
         [{"v": s.buffer_floor_ratio, "label": "Buffer", "color": "#b67e00"},
          {"v": s.minimum_ratio, "label": "Minimum", "color": "#b8432f"}], False),
        ("defaults", "Defaults each quarter", "pct2", "Share of all loans expected to fall 90+ days behind in the "
         "quarter.", [], True),
    ]
    panels += [{"key": k, "kind": "out", "label": lbl, "tip": tip, "fmt": f, "hlines": hl, "zero": z,
                "mine": mine_out[k], **{r: ref_out[r][k] for r in REFS}} for k, lbl, f, tip, hl, z in out_meta]
    curve_editor(data={
        "token": token, "applied": st.session_state.applied, "quarters": quarters,
        "ticks": ["Today"] + [quarters[q][:4] for q in range(1, HORIZON + 1)], "panels": panels,
        "labels": {
            "scenario": "Scenario", "outcome": "Outcome", "mine": "Yours",
            "scenario_tip": "Pick a scenario above, then drag any curve to reshape it. Nearby quarters bend with it; "
                            "hold Shift to move one quarter. Let go and the engine reruns.",
            "outcome_tip": "The loan book's response to the scenario, rerun every time a curve is let go.",
            "best_tip": BEST.description, "base_tip": PRESETS["BASE"].description,
            "worst_tip": PRESETS["SEVERE"].description, "mine_tip": f"The scenario on screen: {SHORT[st.session_state.preset]}"
            + (", reshaped by hand." if scen.scenario_id == "CUSTOM" else ".") + " The shaded band runs from Best to Worst.",
        }}, key="curves", default=None)

# ----------------------------------------------------------------------------
# 3. Breaking point: a reverse stress test on the scenario on screen
# ----------------------------------------------------------------------------
with tab_break:
    target = scen if scen.scenario_id not in ("BASE", "BEST") else PRESETS["SEVERE"]  # scaling towards Best never breaks
    tlabel = SHORT.get(target.scenario_id, target.name)
    run_key = f"brk:{sj(target)}:{cap_json}"
    c = st.columns([5, 1.2], vertical_alignment="center")
    c[0].markdown(f"##### How much worse than {tlabel} before capital breaks?",
                  help="A reverse stress test starts from the bad outcome and asks what it takes to get there. Every "
                       f"path is scaled from Baseline (0×) to {tlabel} (1×) and beyond (2× = twice as far from "
                       "Baseline), the engine reruns at each step, and the lowest capital ratio over five years is "
                       "plotted. Where the line crosses the buffer or the minimum is the breaking point.")
    if c[1].button("Run (~1 min)", width="stretch", help="Nine full engine runs over five years."):
        st.session_state[run_key] = True
    if st.session_state.get(run_key):
        b = get_breaking(DB, sj(target), cap_json)
        fig = go.Figure()
        fig.add_scatter(x=b.severity, y=b.cet1_trough, mode="lines+markers", line=dict(color=th.ACCENT, width=2.6, shape="spline"),
                        marker=dict(size=7, color=th.ACCENT, line=dict(color="#fff", width=1.5)),
                        customdata=b[["unemployment", "prices", "cash_rate", "loss_rate"]],
                        hovertemplate="<b>%{x:.2f}×</b><br>Capital low point %{y:.1%}<br>Unemployment peak "
                                      "%{customdata[0]:.1f}%<br>Prices %{customdata[1]:+.0%}<br>Cash rate peak "
                                      "%{customdata[2]:.2f}%<br>Loss %{customdata[3]:.2%}<extra></extra>")
        for val, lbl, colour in [(s.buffer_floor_ratio, "Buffer", th.AMBER), (s.minimum_ratio, "Minimum", th.RED)]:
            fig.add_hline(y=val, line=dict(color=colour, width=1, dash="dot"))
            xs, ys = b.severity.to_numpy(), b.cet1_trough.to_numpy()
            below = np.nonzero(ys <= val)[0]
            if len(below) and below[0] > 0:  # first crossing, straight-line between the two runs around it
                i = below[0]
                k = xs[i - 1] + (ys[i - 1] - val) / (ys[i - 1] - ys[i]) * (xs[i] - xs[i - 1])
                fig.add_scatter(x=[k], y=[val], mode="markers", marker=dict(size=11, color=colour, symbol="circle-open",
                                line=dict(width=2.5)), hovertemplate=f"{lbl} breaks at {k:.2f}×<extra></extra>")
                fig.add_annotation(x=k, y=val, text=f"<b>{lbl}</b> {k:.2f}×", showarrow=False, yshift=14,
                                   font=dict(color=colour, size=12))
            elif len(below):
                fig.add_annotation(x=0, y=val, text=f"<b>{lbl}</b> already broken", showarrow=False, yshift=14,
                                   xanchor="left", font=dict(color=colour, size=12))
            else:
                fig.add_annotation(x=xs[-1], y=val, text=f"<b>{lbl}</b> holds to 2×", showarrow=False, yshift=14,
                                   xanchor="right", font=dict(color=colour, size=12))
        th.layout(fig, 420, ".1%")
        fig.update_layout(hovermode="closest", margin=dict(l=6, r=20, t=8, b=6))
        fig.update_xaxes(tickvals=[0, 0.5, 1, 1.5, 2], ticktext=["Baseline", "0.5×", tlabel, "1.5×", "2×"])
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
