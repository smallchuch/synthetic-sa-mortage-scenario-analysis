"""Stress-testing dashboard for the synthetic SA mortgage book (Stage 5: reporting).

The SA2 map is the main view: pick a scenario, press play, and watch losses,
defaults, LGD, EAD or LVR spread across South Australia quarter by quarter, with
the macro paths and portfolio totals moving alongside. Other tabs hold the
curves, the drivers of the loss and the challenge tests.

Run from the repository root, after building output/sa_mortgages.sqlite:

    streamlit run dashboard/app.py

Every number comes from the placeholder PD, EAD and LGD models of Stages 2-3.
The dashboard adds no modelling: it calls `expected_loss.Setup` (built once)
and `Setup.run_paths` per scenario, exactly as the command-line scripts do.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import replace

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import map_view  # noqa: E402
import theme as th  # noqa: E402
from stress_engine import challenge as ch  # noqa: E402
from stress_engine import expected_loss as el  # noqa: E402
from stress_engine import scenarios as sc  # noqa: E402

DB = os.environ.get("SA_MORTGAGE_DB", os.path.join(ROOT, "output", "sa_mortgages.sqlite"))
SHORT = {"BASE": "Normal", "RATE_100": "Rates +1%", "RATE_200": "Rates +2%", "HPI_15": "Prices −15%",
         "HPI_30": "Prices −30%", "UNEMP_8": "Unemployment 8%", "SEVERE": "Severe"}
VARS = {  # variable -> (label, slider unit scale, back to model units, help)
    "cash_rate": ("Cash rate", 1, 1, "Rise (or fall) in the RBA cash rate at its peak, in basis points (100bp = 1%)."),
    "sa_hpi_change_from_now": ("House prices", 100, 0.01, "SA home values at the low point, % change from today."),
    "sa_unemployment_rate": ("Unemployment", 1, 1, "SA unemployment rate at its peak, %."),
}

# The map is a small custom component (plain HTML + JS, no build step). It stays mounted across reruns,
# so a new scenario blends in on screen instead of reloading the map.
stress_map = components.declare_component("stress_map", path=os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                          "stress_map"))

st.set_page_config(page_title="SA mortgage stress test", layout="wide", initial_sidebar_state="collapsed")
st.markdown(th.CSS, unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# Engine (cached: Setup once per database, one run per distinct scenario)
# ----------------------------------------------------------------------------
@st.cache_resource(show_spinner="Loading the loan book (once)...")
def get_setup(db: str):
    return ch.default_setup(db)


@st.cache_resource(max_entries=12, show_spinner=False)
def get_loss(db: str, scenario_json: str):
    setup, _ = get_setup(db)
    scen = sc.scenario_from_dict(json.loads(scenario_json))
    sp = sc.build_paths(scen, setup.anchors)
    return setup.run_paths(sp, sc.to_sa2(sp, setup.areas, setup.anchors)).loss, sp


@st.cache_resource(max_entries=24, show_spinner=False)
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


@st.cache_data(show_spinner="Rerunning the engine many times...")
def get_challenge(db: str, which: str):
    setup, cfg = get_setup(db)
    return {"macro": ch.macro_sensitivity, "assumptions": ch.assumption_sensitivity,
            "reverse": ch.reverse_stress, "grid": ch.breach_grid}[which](setup, cfg)


if not os.path.exists(DB):
    st.error(f"No database at {DB}. Build it first (README, Quick start, steps 1-2).")
    st.stop()
setup, cfg = get_setup(DB)
presets = list(cfg.presets)
s0 = setup.capital_settings


# ----------------------------------------------------------------------------
# Scenario state: a preset, optionally adjusted in the "Adjust" panel
# ----------------------------------------------------------------------------
def load_preset():
    """Copy the chosen preset's parameters into the adjust sliders."""
    if st.session_state.preset is None:  # clicking the active pill deselects it: keep the last one
        st.session_state.preset = st.session_state.last_preset
    st.session_state.last_preset = st.session_state.preset
    p = cfg.presets[st.session_state.preset].paths
    for v, (_, scale, _, _) in VARS.items():
        spec = p[v]
        st.session_state[f"{v}_peak"] = (round(spec.peak * scale, 1) if v == "sa_unemployment_rate"
                                         else int(round(spec.peak * scale)))
        st.session_state[f"{v}_q"] = spec.quarters_to_peak
        st.session_state[f"{v}_rec"] = int(round(spec.recovery_per_quarter * 100))


def reset_capital():
    st.session_state.cet1 = s0.starting_cet1_ratio * 100
    st.session_state.pit = s0.pit_weight
    st.session_state.ppp = s0.pre_provision_profit_rate_pa * 100


if "preset" not in st.session_state:
    st.session_state.preset = st.session_state.last_preset = "SEVERE"
    load_preset()
    reset_capital()
# Keep slider values alive across interrupted reruns and while the Adjust panel is closed
# (Streamlit drops widget state for widgets it did not draw in the last run).
for _k in [f"{v}_{p}" for v in VARS for p in ("peak", "q", "rec")] + ["cet1", "pit", "ppp", "last_preset"]:
    st.session_state[_k] = st.session_state[_k]


def scenario_from_sliders() -> sc.Scenario:
    """Keep the preset's own path for any variable whose sliders were not moved (keeps keypoint shapes)."""
    base = cfg.presets[st.session_state.preset]
    changes = {}
    for v, (_, _, back, _) in VARS.items():
        spec = base.paths[v]
        new = {"peak": st.session_state[f"{v}_peak"] * back, "quarters_to_peak": st.session_state[f"{v}_q"],
               "recovery_per_quarter": st.session_state[f"{v}_rec"] / 100}
        if (abs(new["peak"] - spec.peak) > 1e-9 or new["quarters_to_peak"] != spec.quarters_to_peak
                or abs(new["recovery_per_quarter"] - spec.recovery_per_quarter) > 1e-9):
            changes[v] = new
    if not changes:
        return base
    return sc.customise(base, scenario_id="CUSTOM", name=f"{SHORT[base.scenario_id]}, adjusted", **changes)


# ----------------------------------------------------------------------------
# Header and controls (shared by every tab)
# ----------------------------------------------------------------------------
st.markdown('<p class="eyebrow">SA mortgage book · stress test</p>', unsafe_allow_html=True)
c_scen, c_vs, c_cmp, c_adj = st.columns([7.2, 0.5, 1.6, 1.1], vertical_alignment="center")
c_scen.segmented_control("Scenario", presets, key="preset", on_change=load_preset, format_func=SHORT.get,
                         label_visibility="collapsed")
c_vs.markdown('<div class="vs-label">vs</div>', unsafe_allow_html=True)
compare = c_cmp.selectbox("Compare with", presets, index=presets.index("BASE"), format_func=SHORT.get,
                          label_visibility="collapsed")
scen = scenario_from_sliders()
custom_capital = (abs(st.session_state.cet1 - s0.starting_cet1_ratio * 100) > 1e-9 or abs(st.session_state.pit - s0.pit_weight) > 1e-9
                  or abs(st.session_state.ppp - s0.pre_provision_profit_rate_pa * 100) > 1e-9)
with c_adj.popover("Adjust ●" if scen.scenario_id == "CUSTOM" or custom_capital else "Adjust", width="stretch"):
    meta = sc.VARIABLES
    cols = st.columns(3)
    for col, (v, (label, scale, _, tip)) in zip(cols, VARS.items()):
        m = meta[v]
        col.markdown(f"##### {label}", help=tip)
        if v == "sa_unemployment_rate":
            col.slider("Peak (%)", float(m.slider_min), float(m.slider_max), step=0.1, key=f"{v}_peak")
        else:
            col.slider("Peak change" + (" (bp)" if v == "cash_rate" else " (%)"), int(m.slider_min * scale),
                       int(m.slider_max * scale), step=int(m.slider_step * scale) or 1, key=f"{v}_peak")
        col.slider("Quarters to peak", 1, 12, key=f"{v}_q", help="How fast the shock builds.")
        col.slider("Recovery per quarter (%)", 0, 50, key=f"{v}_rec",
                   help="After the peak, the share of the remaining gap back to today that closes each quarter.")
    st.markdown("##### Bank capital", help="Settings for the capital ratio. They change capital, not losses.")
    k = st.columns(3)
    k[0].slider("Starting capital ratio (%)", 8.0, 14.0, step=0.25, key="cet1",
                help="CET1 ratio today: the bank's own capital over its risk-weighted lending.")
    k[1].slider("Risk weights follow the scenario", 0.0, 1.0, step=0.05, key="pit",
                help="0 = risk weights stay at today's level; 1 = they rise fully with stressed PDs (pit_weight).")
    k[2].slider("Profit before losses (% a year)", 0.0, 2.0, step=0.1, key="ppp",
                help="Earnings that rebuild capital each quarter, as a % of lending a year.")
    b = st.columns(2)
    b[0].button("Reset to preset", on_click=load_preset, width="stretch")
    b[1].button("Reset capital", on_click=reset_capital, width="stretch")
    if scen.scenario_id == "CUSTOM" and any(cfg.presets[st.session_state.preset].paths[v].keypoints for v in VARS):
        st.caption("A moved slider replaces that preset's hand-drawn path with a simple ramp.")

cap = {"starting_cet1_ratio": st.session_state.cet1 / 100, "pit_weight": st.session_state.pit,
       "pre_provision_profit_rate_pa": st.session_state.ppp / 100}
cap_json = json.dumps(cap, sort_keys=True)
scen_json = json.dumps(sc.scenario_to_dict(scen), sort_keys=True)
cmp_json = json.dumps(sc.scenario_to_dict(cfg.presets[compare]), sort_keys=True)
res, paths = get_result(DB, scen_json, cap_json)
cmp_res, cmp_paths = get_result(DB, cmp_json, cap_json)
s = replace(s0, **cap)
scen_label = SHORT.get(scen.scenario_id, scen.name)
cmp_label = SHORT[compare]
for w in sc.check(paths):
    st.toast(w)

tab_map, tab_time, tab_why, tab_challenge = st.tabs(["Map", "Over time", "Drivers", "Challenge"])

# ----------------------------------------------------------------------------
# 1. Map (the main view)
# ----------------------------------------------------------------------------
quarters = ["Today"] + list(paths.sort_values("quarter").period)
with tab_map:
    worst = json.dumps(sc.scenario_to_dict(cfg.presets["SEVERE"]), sort_keys=True)
    stress_map(data=map_view.payload(get_shapes(DB), get_frames(DB, scen_json, cap_json, scen_label),
                                     get_frames(DB, cmp_json, cap_json, cmp_label), quarters, s, height=720,
                                     reference=get_frames(DB, worst, cap_json, "Severe")),
               key="stress_map", default=None)


def title(text: str, tip: str):
    st.markdown(f"##### {text}", help=tip)


# ----------------------------------------------------------------------------
# 2. Over time
# ----------------------------------------------------------------------------
with tab_time:
    def pair(df_s, df_c, y, fmt, height=230, hlines=()):
        x0 = df_c.quarter
        fig = th.lines(x0, [(cmp_label, df_c[y], th.COMPARE, True), (scen_label, df_s[y], th.ACCENT, False)],
                       height, fmt, hlines)
        return fig.update_xaxes(tickvals=[0, 4, 8, 12], ticktext=[quarters[i] for i in (0, 4, 8, 12)])

    def with_today(p):
        today = {"quarter": 0, **{v: setup.anchors.start[v] for v in VARS}}
        return pd.concat([pd.DataFrame([today]), p]).sort_values("quarter")

    ps, pc = with_today(paths), with_today(cmp_paths)
    c = st.columns(3)
    for col, (v, lbl, fmt, tip) in zip(c, [
            ("cash_rate", "Cash rate", ".2f", "RBA cash rate, %."),
            ("sa_hpi_change_from_now", "House prices", ".0%", "SA home values, change from today."),
            ("sa_unemployment_rate", "Unemployment", ".1f", "SA unemployment rate, %.")]):
        with col:
            title(lbl, tip)
            st.plotly_chart(pair(ps, pc, v, fmt), width="stretch", config={"displayModeBar": False})

    q_s, q_c = res.by_quarter.copy(), cmp_res.by_quarter.copy()
    for q in (q_s, q_c):
        q["default_rate_q"] = q.expected_defaults / len(setup.pd_today_q)
    c = st.columns(2)
    with c[0]:
        title("Loss so far", "Running total of money lost, net of mortgage insurance, as a share of today's lending.")
        st.plotly_chart(pair(q_s, q_c, "cum_loss_rate_net", ".2%"), width="stretch", config={"displayModeBar": False})
    with c[1]:
        title("Loans defaulting each quarter", "Share of all loans expected to default (90+ days behind) in each quarter.")
        st.plotly_chart(pair(q_s, q_c, "default_rate_q", ".2%"), width="stretch", config={"displayModeBar": False})
    c = st.columns(2)
    with c[0]:
        title("Capital ratio", "CET1 = capital after losses and profit, over risk-weighted lending. Below the buffer "
              "line, dividends and bonuses are restricted; below the minimum, the regulator steps in.")
        st.plotly_chart(pair(res.capital, cmp_res.capital, "cet1_ratio", ".1%",
                             hlines=[(s.buffer_floor_ratio, f"Buffer {s.buffer_floor_ratio:.2%}", th.AMBER),
                                     (s.minimum_ratio, f"Minimum {s.minimum_ratio:.1%}", th.RED)]),
                        width="stretch", config={"displayModeBar": False})
    with c[1]:
        title("Risk-weighted lending", "Change in risk-weighted assets from today: riskier loans need more capital.")
        st.plotly_chart(pair(res.capital, cmp_res.capital, "rwa_change_from_start", ".0%"),
                        width="stretch", config={"displayModeBar": False})
    with st.expander("Data"):
        st.dataframe(q_s.merge(res.capital.drop(columns="scenario_id"), on="quarter", how="outer"), width="stretch")

# ----------------------------------------------------------------------------
# 3. Drivers: why it moved, and where it concentrates
# ----------------------------------------------------------------------------
with tab_why:
    c = st.columns([1, 1.3], gap="large")
    with c[0]:
        title(f"Why losses changed: {cmp_label} → {scen_label}",
              "The change in 3-year loss split into more defaults (PD), bigger balances at default (EAD) and worse "
              "recoveries (LGD). Shapley split: averaged over every order of switching the factors, so the parts "
              "add up exactly.")
        at = el.attribution(cmp_res, res)
        names = {"PD effect": "More defaults", "EAD effect": "Bigger balances", "LGD effect": "Lower recoveries"}
        eff = at.loc[list(names)].reset_index(names="factor")
        eff["factor"] = eff.factor.map(names)
        fig = go.Figure(go.Bar(x=eff["$m"], y=eff.factor, orientation="h", marker_color=th.ACCENT,
                               text=[f"${v:,.0f}m" for v in eff["$m"]], textposition="outside", cliponaxis=False,
                               hovertemplate="%{y}: $%{x:,.1f}m<extra></extra>"))
        th.layout(fig, 220, yaxis_autorange="reversed")
        fig.update_layout(hovermode="closest", xaxis=dict(showticklabels=False, showgrid=False))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        h = el.headline({"s": res, "c": cmp_res})
        st.markdown(f"<span class='eyebrow' style='color:#8a8a8a'>3-year loss</span><br>"
                    f"<span style='font:700 30px Inter'>${h.loc['s', 'el_net_$m']:,.0f}m</span> "
                    f"<span style='color:#8a8a8a'>vs ${h.loc['c', 'el_net_$m']:,.0f}m</span>", unsafe_allow_html=True)
    with c[1]:
        segs = {"Loan-to-value": "lvr_band_today", "Suburb": "suburb_maturity", "First home buyer": "first_home_buyer",
                "Owner or investor": "loan_purpose", "Region": "region_name"}
        title("Where the loss concentrates", "Share of the loss over share of the lending. Above 1: the group loses "
              "more than its size.")
        pick = st.segmented_control("Segment", list(segs), default="Loan-to-value", label_visibility="collapsed") \
            or "Loan-to-value"
        t = el.by_segment(res, segs[pick], setup.book, setup.areas).reset_index()
        t[segs[pick]] = t[segs[pick]].map(lambda v: {0: "No", 1: "Yes"}.get(v, v) if not isinstance(v, str) else v)
        t["label"] = t[segs[pick]].astype(str)
        fig = go.Figure(go.Bar(x=t.label, y=t.concentration,
                               marker_color=[th.ACCENT if v > 1 else "#cbb5db" for v in t.concentration],
                               customdata=t[["el_share", "balance_share", "loss_rate_net"]],
                               hovertemplate="%{x}<br>%{customdata[0]:.0%} of loss, %{customdata[1]:.0%} of lending"
                                             "<br>loss rate %{customdata[2]:.2%}<extra></extra>"))
        fig.add_hline(y=1, line=dict(color=th.MUTED, dash="dot", width=1))
        th.layout(fig, 280)
        fig.update_layout(hovermode="closest", xaxis_type="category")
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        with st.expander("Data"):
            st.dataframe(t.drop(columns="label"), width="stretch")

# ----------------------------------------------------------------------------
# 4. Challenge
# ----------------------------------------------------------------------------
with tab_challenge:
    tests = [("macro", "Which shock drives it?", "SEVERE's paths switched on one at a time on top of BASE (~15s)."),
             ("assumptions", "Which assumption matters?", "Each model assumption flexed in turn, SEVERE rerun (~1 min)."),
             ("reverse", "How bad before capital breaks?", "Reverse stress test: scale BASE→SEVERE until the capital "
              "ratio hits the buffer and the minimum (~30s)."),
             ("grid", "Breach frontier", "Capital ratio low point across unemployment peaks and price falls (~1 min).")]
    c = st.columns(4)
    for col, (k_, lbl, tip) in zip(c, tests):
        if col.button(lbl, help=tip + " Uses presets and default capital settings.", width="stretch"):
            st.session_state[f"ch_{k_}"] = True

    if st.session_state.get("ch_macro"):
        title("One shock at a time", "If 'All together' loses far more than the sum of single shocks, the shocks "
              "compound: a borrower who loses their job and is in negative equity cannot sell to get out.")
        m = get_challenge(DB, "macro")
        st.dataframe(m[["loss_rate_net", "el_net_$m", "loss_vs_base_$m", "cet1_trough"]].astype(float).style.format(
            {"loss_rate_net": "{:.2%}", "el_net_$m": "{:,.0f}", "loss_vs_base_$m": "{:,.0f}", "cet1_trough": "{:.2%}"}),
            width="stretch")
    if st.session_state.get("ch_assumptions"):
        title("One assumption at a time", "SEVERE rerun with each assumption flexed, sorted by its effect on the "
              "capital ratio low point. Hover a bar for why it matters.")
        t = get_challenge(DB, "assumptions")
        tt = t.iloc[1:].reset_index(names="assumption")
        fig = px.bar(tt, x="cet1_trough_change", y="assumption", orientation="h",
                     color_discrete_sequence=[th.ACCENT], hover_data=["why"])
        th.layout(fig, 380, yaxis_autorange="reversed", xaxis_tickformat="+.1%")
        fig.update_layout(hovermode="closest", xaxis_title=None, yaxis_title=None)
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    if st.session_state.get("ch_reverse"):
        title("How severe before capital breaks?", "Severity 1 = SEVERE; 0.5 = halfway between BASE and SEVERE "
              "on every path. The rows give the macro story at the breaking point.")
        st.dataframe(get_challenge(DB, "reverse"), width="stretch")
    if st.session_state.get("ch_grid"):
        title("Breach frontier", f"Capital ratio low point by unemployment peak and house-price fall, other paths as "
              f"SEVERE. Red is below the {s0.buffer_floor_ratio:.2%} buffer line. The frontier bends: price falls "
              "hurt far more once unemployment is high.")
        g = get_challenge(DB, "grid")
        fig = go.Figure(go.Heatmap(
            z=g.values, x=[f"{c_:.0%}" for c_ in g.columns], y=[f"{i:g}%" for i in g.index],
            text=[[f"{v:.1%}" for v in row] for row in g.values], texttemplate="%{text}",
            colorscale=[[0, "#d9826f"], [0.5, "#efe9df"], [1, th.ACCENT]], zmid=s0.buffer_floor_ratio,
            colorbar=dict(tickformat=".0%", title="CET1", outlinewidth=0)))
        th.layout(fig, 380)
        fig.update_layout(hovermode="closest", xaxis_title="House prices", yaxis_title="Unemployment peak",
                          margin=dict(r=10))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
