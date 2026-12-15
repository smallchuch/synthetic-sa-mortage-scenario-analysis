"""Stress-testing dashboard for the synthetic SA mortgage book (Stage 5: reporting).

Move the sliders (cash rate, house prices, unemployment, capital settings) and
see the portfolio quarter by quarter: losses, defaults, risk-weighted assets and
the CET1 ratio against the buffer line, where the loss sits, why it moved, and
how fragile the answer is.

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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from stress_engine import challenge as ch  # noqa: E402
from stress_engine import expected_loss as el  # noqa: E402
from stress_engine import scenarios as sc  # noqa: E402

# Colours: scenario = categorical slot 1, comparison = neutral grey, status lines reserved.
BLUE, GREY, AMBER, RED = "#257de0", "#8a8a8a", "#d28e05", "#c0392b"
VARS = {  # variable -> (label, scale to slider units, scale back to model units)
    "cash_rate": ("Cash rate change (bp)", 1, 1),
    "sa_hpi_change_from_now": ("House prices, change from now (%)", 100, 0.01),
    "sa_unemployment_rate": ("Unemployment peak (%)", 1, 1),
}

st.set_page_config(page_title="SA mortgage stress test", layout="wide")


# ----------------------------------------------------------------------------
# Engine (cached: Setup once per database, one run per distinct scenario)
# ----------------------------------------------------------------------------
@st.cache_resource(show_spinner="Loading the loan book and calibrating the models (once)...")
def get_setup(db: str):
    return ch.default_setup(db)


@st.cache_resource(max_entries=12, show_spinner="Running the scenario through PD, EAD and LGD...")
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


@st.cache_data(show_spinner="Challenge runs: this reruns the whole engine many times...")
def get_challenge(db: str, which: str):
    setup, cfg = get_setup(db)
    return {"macro": ch.macro_sensitivity, "assumptions": ch.assumption_sensitivity,
            "reverse": ch.reverse_stress, "grid": ch.breach_grid}[which](setup, cfg)


# ----------------------------------------------------------------------------
# Sidebar: the sliders
# ----------------------------------------------------------------------------
st.sidebar.title("Scenario")
db = st.sidebar.text_input("Loan book (SQLite)", os.path.join(ROOT, "output", "sa_mortgages.sqlite"))
if not os.path.exists(db):
    st.error(f"No database at {db}. Build it first (README, Quick start, steps 1-2).")
    st.stop()
setup, cfg = get_setup(db)
presets = list(cfg.presets)


def load_preset():
    """Copy the chosen preset's parameters into the sliders."""
    p = cfg.presets[st.session_state.preset].paths
    for v, (_, scale, _) in VARS.items():
        spec = p[v]
        st.session_state[f"{v}_peak"] = round(spec.peak * scale, 1) if v == "sa_unemployment_rate" else int(round(spec.peak * scale))
        st.session_state[f"{v}_q"] = spec.quarters_to_peak
        st.session_state[f"{v}_rec"] = int(round(spec.recovery_per_quarter * 100))


if "preset" not in st.session_state:
    st.session_state.preset = "SEVERE"
    load_preset()
st.sidebar.selectbox("Start from preset", presets, key="preset", on_change=load_preset,
                     format_func=lambda i: f"{i}: {cfg.presets[i].name}")
compare = st.sidebar.selectbox("Compare against", presets, index=presets.index("BASE"),
                               format_func=lambda i: f"{i}: {cfg.presets[i].name}")

meta = sc.VARIABLES
for v, (label, scale, _) in VARS.items():
    with st.sidebar.expander(label, expanded=True):
        m = meta[v]
        if v == "sa_unemployment_rate":
            st.slider("Peak level (%)", float(m.slider_min), float(m.slider_max), step=0.1, key=f"{v}_peak")
        else:
            st.slider("Peak change" + (" (bp)" if v == "cash_rate" else " (%)"),
                      int(m.slider_min * scale), int(m.slider_max * scale),
                      step=int(m.slider_step * scale) or 1, key=f"{v}_peak")
        st.slider("Quarters to peak", 1, 12, key=f"{v}_q")
        st.slider("Recovery per quarter after the peak (% of the gap)", 0, 50, key=f"{v}_rec")

with st.sidebar.expander("Capital settings", expanded=False):
    s0 = setup.capital_settings
    cap = {
        "starting_cet1_ratio": st.slider("Starting CET1 ratio (%)", 8.0, 14.0, s0.starting_cet1_ratio * 100, 0.25) / 100,
        "pit_weight": st.slider("How far risk weights follow the scenario (pit_weight)", 0.0, 1.0, s0.pit_weight, 0.05),
        "pre_provision_profit_rate_pa": st.slider("Profit before losses (% of balance a year)", 0.0, 2.0,
                                                  s0.pre_provision_profit_rate_pa * 100, 0.1) / 100,
    }


def scenario_from_sliders() -> sc.Scenario:
    """Keep the preset's own path for any variable whose sliders were not moved (keeps keypoint shapes)."""
    base = cfg.presets[st.session_state.preset]
    changes = {}
    for v, (_, _, back) in VARS.items():
        spec = base.paths[v]
        new = {"peak": st.session_state[f"{v}_peak"] * back, "quarters_to_peak": st.session_state[f"{v}_q"],
               "recovery_per_quarter": st.session_state[f"{v}_rec"] / 100}
        if (abs(new["peak"] - spec.peak) > 1e-9 or new["quarters_to_peak"] != spec.quarters_to_peak
                or abs(new["recovery_per_quarter"] - spec.recovery_per_quarter) > 1e-9):
            changes[v] = new
    if not changes:
        return base
    return sc.customise(base, scenario_id="CUSTOM", name=f"{base.name}, adjusted", **changes)


scen = scenario_from_sliders()
if scen.scenario_id == "CUSTOM" and any(cfg.presets[st.session_state.preset].paths[v].keypoints for v in VARS):
    st.sidebar.caption("This preset has a hand-drawn path (e.g. hike then cut). A moved slider replaces "
                       "that variable's path with a simple ramp to the peak.")

cap_json = json.dumps(cap, sort_keys=True)
res, paths = get_result(db, json.dumps(sc.scenario_to_dict(scen), sort_keys=True), cap_json)
cmp_res, cmp_paths = get_result(db, json.dumps(sc.scenario_to_dict(cfg.presets[compare]), sort_keys=True), cap_json)
s = replace(setup.capital_settings, **cap)

# ----------------------------------------------------------------------------
# Headline
# ----------------------------------------------------------------------------
st.title("SA mortgage book: stress test")
st.caption(f"Synthetic book of {len(setup.book):,} loans as at {setup.anchors.as_of}, 12 quarters from "
           f"{setup.anchors.first_period}. Placeholder PD, EAD and LGD models: the numbers show the method, "
           "not a real bank's position.")
for w in sc.check(paths):
    st.warning(w)

h = el.headline({"s": res, "c": cmp_res})
a, b = h.loc["s"], h.loc["c"]
k = st.columns(5)
k[0].metric("Net loss, 12 quarters", f"${a['el_net_$m']:,.0f}m", f"{a['el_net_$m'] - b['el_net_$m']:+,.0f}m vs {compare}",
            delta_color="inverse")
k[1].metric("Loss rate (net of LMI)", f"{a.loss_rate_net:.2%}", f"{(a.loss_rate_net - b.loss_rate_net) * 1e4:+.0f}bp",
            delta_color="inverse")
k[2].metric("Loans defaulting, 12 quarters", f"{a.pd_12q:.1%}", f"{(a.pd_12q - b.pd_12q) * 100:+.1f}pp", delta_color="inverse")
k[3].metric("Loss given default (net)", f"{a.lgd_net:.1%}", f"{(a.lgd_net - b.lgd_net) * 100:+.1f}pp", delta_color="inverse")
k[4].metric("CET1 ratio trough", f"{a.cet1_trough:.2%}", f"{(a.cet1_trough - b.cet1_trough) * 100:+.2f}pp")
if a.cet1_trough < s.minimum_ratio:
    st.error(f"CET1 falls below the {s.minimum_ratio:.1%} regulatory minimum (quarter {int(a.trough_quarter)}).")
elif a.cet1_trough < s.buffer_floor_ratio:
    st.warning(f"CET1 falls below the {s.buffer_floor_ratio:.2%} buffer line: dividend and bonus restrictions apply.")


def lines(df_s, df_c, y, title, fmt=".1%", hlines=()):
    """Scenario (blue, solid) vs comparison (grey, dashed) over quarters, with optional reference lines."""
    fig = go.Figure()
    fig.add_scatter(x=df_c.quarter, y=df_c[y], name=compare, line=dict(color=GREY, width=2, dash="dash"))
    fig.add_scatter(x=df_s.quarter, y=df_s[y], name=scen.name, line=dict(color=BLUE, width=2))
    for val, label, col in hlines:
        fig.add_hline(y=val, line=dict(color=col, width=1, dash="dot"), annotation_text=label,
                      annotation_position="bottom right")
    fig.update_layout(title=title, height=300, margin=dict(l=10, r=10, t=40, b=10), hovermode="x unified",
                      yaxis_tickformat=fmt, xaxis_title="Quarter", legend=dict(orientation="h", y=-0.25))
    return fig


tab_time, tab_where, tab_why, tab_challenge = st.tabs(
    ["Over time", "Where the loss sits", "Why it moved", "Challenge"])

# ----------------------------------------------------------------------------
# 1. Over time
# ----------------------------------------------------------------------------
with tab_time:
    st.subheader("The scenario")
    c = st.columns(3)
    c[0].plotly_chart(lines(paths, cmp_paths, "cash_rate", "Cash rate (%)", ".2f"), width="stretch")
    c[1].plotly_chart(lines(paths, cmp_paths, "sa_hpi_change_from_now", "SA house prices, change from now"),
                      width="stretch")
    c[2].plotly_chart(lines(paths, cmp_paths, "sa_unemployment_rate", "SA unemployment (%)", ".1f"),
                      width="stretch")

    st.subheader("What it does to the book")
    q_s, q_c = res.by_quarter.copy(), cmp_res.by_quarter.copy()
    for q in (q_s, q_c):
        q["default_rate_q"] = q.expected_defaults / len(setup.pd_today_q)
    c = st.columns(2)
    c[0].plotly_chart(lines(q_s, q_c, "cum_loss_rate_net", "Cumulative net loss rate", ".2%"), width="stretch")
    c[1].plotly_chart(lines(q_s, q_c, "default_rate_q", "Loans defaulting each quarter", ".2%"), width="stretch")
    c = st.columns(2)
    c[0].plotly_chart(lines(res.capital, cmp_res.capital, "cet1_ratio", "CET1 ratio", ".1%",
                            [(s.buffer_floor_ratio, f"buffer line {s.buffer_floor_ratio:.2%}", AMBER),
                             (s.minimum_ratio, f"minimum {s.minimum_ratio:.1%}", RED)]), width="stretch")
    c[1].plotly_chart(lines(res.capital, cmp_res.capital, "rwa_change_from_start",
                            "Risk-weighted assets, change from today", ".0%"), width="stretch")
    st.caption("CET1 = starting capital - cumulative net loss + cumulative profit, over risk-weighted assets. "
               "Both moves squeeze the ratio: losses eat capital, and riskier loans need more of it.")
    with st.expander("Data (per quarter)"):
        st.dataframe(q_s.merge(res.capital.drop(columns="scenario_id"), on="quarter", how="outer"),
                     width="stretch")

# ----------------------------------------------------------------------------
# 2. Where
# ----------------------------------------------------------------------------
with tab_where:
    st.markdown("**Concentration** = share of the loss / share of the balance. Above 1: the segment loses "
                "more than its size.")
    segs = {"First home buyer": "first_home_buyer", "LVR today": "lvr_band_today",
            "Suburb maturity": "suburb_maturity", "Owner-occupier or investor": "loan_purpose",
            "SA4 (rollup)": "region_name"}
    pick = st.selectbox("Segment", list(segs))
    t = el.by_segment(res, segs[pick], setup.book, setup.areas)
    show = t[["loans", "start_balance_$m", "el_net_$m", "balance_share", "el_share", "concentration",
              "loss_rate_net", "pd_12q", "lgd_net"]]
    tb = t.reset_index()
    tb[segs[pick]] = tb[segs[pick]].map(lambda v: {0: "No", 1: "Yes"}.get(v, v) if not isinstance(v, str) else v)
    fig = px.bar(tb, x=segs[pick], y="concentration", color_discrete_sequence=[BLUE],
                 title=f"Loss concentration by {pick.lower()}")
    fig.add_hline(y=1, line=dict(color=GREY, dash="dot"))
    fig.update_layout(height=320, margin=dict(l=10, r=10, t=40, b=10), xaxis_title=None, xaxis_type="category")
    st.plotly_chart(fig, width="stretch")
    st.dataframe(show.style.format({"start_balance_$m": "{:,.0f}", "el_net_$m": "{:,.1f}", "balance_share": "{:.1%}",
                                      "el_share": "{:.1%}", "concentration": "{:.2f}", "loss_rate_net": "{:.2%}",
                                      "pd_12q": "{:.1%}", "lgd_net": "{:.1%}"}), width="stretch")

    sa2 = el.by_sa2(res, setup.book, setup.areas).merge(setup.areas[["sa2_code", "sa2_lat", "sa2_lon"]], on="sa2_code")
    sa2 = sa2[sa2.enough_loans]
    fig = px.scatter_map(sa2, lat="sa2_lat", lon="sa2_lon", color="loss_rate_net", size="start_balance_$m",
                         hover_name="sa2_name", hover_data={"loss_rate_net": ":.2%", "loans": True,
                                                            "concentration": ":.2f", "sa2_lat": False, "sa2_lon": False},
                         color_continuous_scale="Blues", zoom=6.5, center={"lat": -34.9, "lon": 138.6},
                         map_style="carto-positron", title="Net loss rate by SA2 (dot size = balance)")
    fig.update_layout(height=520, margin=dict(l=10, r=10, t=40, b=10), coloraxis_colorbar_tickformat=".1%")
    st.plotly_chart(fig, width="stretch")
    cc = el.concentration_curve(sa2)
    st.caption(f"The worst 10% of SA2s hold {cc.iloc[1]:.0%} of the balance and {cc.iloc[0]:.0%} of the loss. "
               "SA2s with fewer than 30 loans are left off the map. The base map needs an internet connection.")

# ----------------------------------------------------------------------------
# 3. Why
# ----------------------------------------------------------------------------
with tab_why:
    st.markdown(f"The change in 12-quarter loss from **{compare}** to **{scen.name}**, split into the part "
                "due to more defaults (PD), bigger balances at default (EAD) and worse recoveries (LGD). "
                "Shapley split: averaged over every order of switching the factors, so the three add up exactly.")
    at = el.attribution(cmp_res, res)
    eff = at.loc[[i for i in at.index if i.endswith("effect")]].reset_index(names="factor")
    fig = px.bar(eff, x="$m", y="factor", orientation="h", color_discrete_sequence=[BLUE], text_auto=".1f")
    fig.update_layout(height=260, margin=dict(l=10, r=10, t=10, b=10), yaxis_title=None, xaxis_title="$m")
    st.plotly_chart(fig, width="stretch")
    st.dataframe(at.style.format({"$m": "{:,.1f}", "share of change": "{:.0%}"}, na_rep=""), width="stretch")

# ----------------------------------------------------------------------------
# 4. Challenge
# ----------------------------------------------------------------------------
with tab_challenge:
    st.markdown("Would a risk committee believe it? Four tests of how fragile the answer is. Each reruns the "
                "engine many times, so they run only when asked (results are kept for the session). "
                "They use the presets and default capital settings, not the sliders.")
    c = st.columns(4)
    want = {k: c[i].button(lbl, width="stretch") for i, (k, lbl) in enumerate(
        [("macro", "1. Which shock drives it? (~15s)"), ("assumptions", "2. Which assumption matters? (~1 min)"),
         ("reverse", "3. Reverse stress test (~30s)"), ("grid", "4. Breach frontier (~1 min)")])}
    for k_, on in want.items():
        if on:
            st.session_state[f"ch_{k_}"] = True

    if st.session_state.get("ch_macro"):
        st.subheader("1. One shock at a time (SEVERE paths switched on one by one, on top of BASE)")
        m = get_challenge(db, "macro")
        st.dataframe(m[["loss_rate_net", "el_net_$m", "loss_vs_base_$m", "cet1_trough"]].astype(float).style.format(
            {"loss_rate_net": "{:.2%}", "el_net_$m": "{:,.0f}", "loss_vs_base_$m": "{:,.0f}", "cet1_trough": "{:.2%}"}),
            width="stretch")
        st.caption("If 'All together' loses far more than the 'Sum of single shocks', the shocks compound: "
                   "a borrower who loses their job AND is in negative equity cannot sell to get out.")
    if st.session_state.get("ch_assumptions"):
        st.subheader("2. One assumption at a time (SEVERE rerun), sorted by impact on the CET1 trough")
        t = get_challenge(db, "assumptions")
        tt = t.iloc[1:].reset_index(names="assumption")
        fig = px.bar(tt, x="cet1_trough_change", y="assumption", orientation="h", color_discrete_sequence=[BLUE],
                     hover_data=["why"])
        fig.update_layout(height=380, margin=dict(l=10, r=10, t=10, b=10), yaxis_title=None,
                          xaxis_tickformat="+.1%", xaxis_title="Change in CET1 trough", yaxis_autorange="reversed")
        st.plotly_chart(fig, width="stretch")
        st.dataframe(t[["loss_rate_net", "cet1_trough", "loss_rate_change", "cet1_trough_change", "why"]]
                     .style.format({"loss_rate_net": "{:.2%}", "cet1_trough": "{:.2%}", "loss_rate_change": "{:+.2%}",
                                    "cet1_trough_change": "{:+.2%}"}), width="stretch")
    if st.session_state.get("ch_reverse"):
        st.subheader("3. Reverse stress test: how severe before capital breaks?")
        r = get_challenge(db, "reverse")
        st.dataframe(r, width="stretch")
        st.caption("Severity 1 = SEVERE; 0.5 = halfway between BASE and SEVERE on every path. The rows give the "
                   "macro story at the breaking point.")
    if st.session_state.get("ch_grid"):
        st.subheader("4. CET1 trough by unemployment peak and house-price fall (other paths as SEVERE)")
        g = get_challenge(db, "grid")
        fig = go.Figure(go.Heatmap(
            z=g.values, x=[f"{c_:.0%}" for c_ in g.columns], y=[f"{i:g}%" for i in g.index],
            text=[[f"{v:.1%}" for v in row] for row in g.values], texttemplate="%{text}",
            colorscale=[[0, "#ec4647"], [0.5, "#e6e6e6"], [1, BLUE]], zmid=setup.capital_settings.buffer_floor_ratio,
            colorbar=dict(tickformat=".0%", title="CET1")))
        fig.update_layout(height=380, margin=dict(l=10, r=10, t=10, b=10), xaxis_title="House prices, change",
                          yaxis_title="Unemployment peak")
        st.plotly_chart(fig, width="stretch")
        st.caption(f"Grey = at the {setup.capital_settings.buffer_floor_ratio:.2%} buffer line, red = below it. "
                   "The frontier bends: price falls hurt far more once unemployment is high, and the other way round.")
