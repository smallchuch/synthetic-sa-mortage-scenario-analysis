"""Stress-testing dashboard for the synthetic SA mortgage book (Stage 5: reporting).

Top right: Scenario 1 vs Scenario 2. Each picks Best, Baseline, Rate shock, Worst or Custom, so
any two scenarios, including two of your own, can be compared. Capital settings sit next to them and
apply to both sides.

Three tabs:

* Map: the SA2 map of X. Press play and watch losses, defaults, LGD, EAD or LVR spread
  across South Australia quarter by quarter. Side by side puts Scenario 1 (left) next to Scenario 2 (right).
* Controls: one side's cash rate, house price and unemployment curves (pills pick Scenario 1 or 2).
  Each curve has one handle per year that drags up, down, left or right (never past its
  neighbours), and an Advanced view to type each handle's value and quarter, or fix one
  value for all five years. Editing a preset turns that scenario into Custom; picking Custom
  again later brings those curves back. The other side stays on every chart as a dark line,
  with Best, Baseline and Worst as references, and the outcome row (profit, loss, capital,
  defaults) reruns for both.
* Sheet: the map's numbers as a heatmap table, every SA2 by every quarter,
  for any map measure, coloured exactly as the map colours it.

The dashboard runs a 5-year horizon (20 quarters) through the engine's own
`horizon_quarters` setting; the engine, presets and Stage 1-4 scripts keep
their 3-year default. Likewise the dashboard assumes the book earns 1.0% a
year before credit losses (DASH_PROFIT; Chuch's choice, 2026-12-15), so profit
after losses can be shown, while the engine's own default stays 0.

Run from the repository root:

    streamlit run dashboard/app.py

If output/sa_mortgages.sqlite is missing (a clean clone, or Streamlit Community Cloud),
the app builds it first with the fixed seed (dashboard/first_run.py, about 10 seconds).

Every number comes from the placeholder PD, EAD and LGD models of Stages 2-3.
The dashboard adds no modelling: it builds `expected_loss.Setup` once and calls
`Setup.run_paths` per scenario, exactly as the command-line scripts do.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import replace
from types import SimpleNamespace

import streamlit as st
import streamlit.components.v1 as components

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
import curves as cv  # noqa: E402
import map_view  # noqa: E402
import theme as th  # noqa: E402
from stress_engine import expected_loss as el  # noqa: E402
from stress_engine import lgd_ead as le  # noqa: E402
from stress_engine import pd_model as pdm  # noqa: E402
from stress_engine import scenarios as sc  # noqa: E402

DEFAULT_DB = os.path.join(ROOT, "output", "sa_mortgages.sqlite")  # built on first run if missing
DB = os.environ.get("SA_MORTGAGE_DB", DEFAULT_DB)
HORIZON = 20  # quarters shown on the dashboard (5 years). The engine default stays 12.
DASH_PROFIT = 0.01  # profit before credit losses and tax, a year, on performing lending. Engine default stays 0.
DASH_TAX = 0.30     # company tax on profit after losses, in the capital path. Engine default stays 0.
SHORT = {"BEST": "Best", "BASE": "Baseline", "SHOCK": "Rate shock", "SEVERE": "Worst"}
BEST, CURVES = cv.BEST, cv.CURVES
REFS = {"best": "BEST", "base": "BASE", "worst": "SEVERE"}
# Both components are plain HTML + JS (no build step). They stay mounted across reruns,
# so new numbers blend in on screen instead of reloading.
stress_map = components.declare_component("stress_map", path=os.path.join(HERE, "stress_map"))
curve_editor = components.declare_component("curve_editor", path=os.path.join(HERE, "curve_editor"))
sheet_view = components.declare_component("sheet_view", path=os.path.join(HERE, "sheet_view"))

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


# Memory: one scenario's loan-by-quarter tables (50,000 loans x 20 quarters) take about 1 GB,
# and Streamlit Community Cloud allows about 2.7 GB in all. So only the newest scenario's loss
# table is kept (it is reused when only the capital settings change), and each result is cut
# down to what the screen shows (a few hundred KB) before it is cached.
@st.cache_resource(max_entries=1, show_spinner=False)
def get_loss(db: str, scenario_json: str):
    setup, _ = get_setup(db)
    sp = sc.build_paths(sc.scenario_from_dict(json.loads(scenario_json)), setup.anchors)
    return setup.run_paths(sp, sc.to_sa2(sp, setup.areas, setup.anchors)).loss, sp


def _free_memory() -> None:
    """Hand freed memory back to the system (Linux), so the host's meter sees it."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


@st.cache_data(max_entries=64, show_spinner=False)
def get_result(db: str, scenario_json: str, capital_json: str) -> tuple[SimpleNamespace, object]:
    """One scenario under one set of capital settings, cut down to what the dashboard shows:
    the map frames, the per-quarter summary and the capital path."""
    setup, _ = get_setup(db)
    loss, sp = get_loss(db, scenario_json)
    cap = json.loads(capital_json)
    res = setup.attach(loss, replace(setup.capital_settings, **cap))
    slim = SimpleNamespace(frames=map_view.frames(res, sp, setup, "", cap["pre_provision_profit_rate_pa"]),
                           by_quarter=res.by_quarter, capital=res.capital, starting_balance=res.starting_balance)
    del res
    _free_memory()
    return slim, sp


def get_frames(db: str, scenario_json: str, capital_json: str, name: str) -> dict:
    return {**get_result(db, scenario_json, capital_json)[0].frames, "name": name}


@st.cache_data(show_spinner="Drawing SA2 boundaries (once)...")
def get_shapes(db: str):
    setup, _ = get_setup(db)
    return map_view.shapes(setup.areas)


@st.cache_resource(show_spinner="First run: building the synthetic loan book (about 10 seconds)...")
def ensure_db(db: str) -> bool:
    """Build output/sa_mortgages.sqlite with the fixed seed if it is missing (dashboard/first_run.py).

    Cached, so one build per server even when several visitors arrive at once."""
    if not os.path.exists(db) and db == DEFAULT_DB:
        import first_run
        first_run.build_database(os.path.dirname(db))
    return os.path.exists(db)


if not ensure_db(DB):
    st.error(f"No database at {DB}. Build it first (README, Quick start, steps 1-2).")
    st.stop()
setup, cfg = get_setup(DB)
# Four scenarios: the two tails, the central case, and one special case (curves.SHOCK).
# The engine's other presets (rates +1%, prices -15%, ...) stay in the engine for Stages 1-4.
PRESETS = {"BEST": BEST, "BASE": cfg.presets["BASE"], "SHOCK": cv.SHOCK, "SEVERE": cfg.presets["SEVERE"]}
presets = list(PRESETS)
# Dashboard capital view: 1% profit a year, and capital above the starting ratio paid out as dividends
# (otherwise retained profit lifts the ratio for ever). Engine defaults: 0 and off.
# Payouts stop while the ratio is below the start, and for a year after (CapitalSettings.payout_lock_quarters).
s0 = replace(setup.capital_settings, pre_provision_profit_rate_pa=DASH_PROFIT, pay_out_above_start=True,
             tax_rate=DASH_TAX)


def display_path(scenario: sc.Scenario) -> dict[str, list[float]]:
    return cv.display_path(scenario, setup.anchors)


# ----------------------------------------------------------------------------
# Scenario state: two sides, Scenario 1 (key X) and Scenario 2 (key Y), compared on every tab
# ----------------------------------------------------------------------------
# Each side picks Best, Baseline, Rate shock, Worst or Custom. Custom is the side's own scenario:
# a preset (its "base") with curves dragged or typed away from it. Editing a preset's curves turns
# that side into Custom; picking a preset again puts its curves back, and picking Custom again
# brings the side's last custom curves back. The Controls tab edits one side at a time.
SIDES = ("X", "Y")   # internal keys; on screen they are Scenario 1 and Scenario 2
NUM = {"X": "1", "Y": "2"}
CUSTOM = "CUSTOM"
CHOICES = presets + [CUSTOM]


def side_name(s_: str) -> str:
    pick = st.session_state[f"pick_{s_}"]
    return "Custom" if pick == CUSTOM else SHORT[pick]


def on_pick(s_: str):
    pick = st.session_state[f"pick_{s_}"]
    if pick is None:
        st.session_state[f"pick_{s_}"] = pick = st.session_state[f"last_{s_}"]
    if pick == CUSTOM:
        if st.session_state[f"saved_{s_}"]:   # the side's last custom curves
            st.session_state[f"base_{s_}"], st.session_state[f"drawn_{s_}"] = st.session_state[f"saved_{s_}"]
    else:
        st.session_state[f"base_{s_}"], st.session_state[f"drawn_{s_}"] = pick, None
    st.session_state[f"last_{s_}"] = pick
    st.session_state.side = s_              # the side just picked is the one the Controls tab edits
    st.session_state.round += 1             # new token: the curve editor adopts the side's curves


def on_side():
    if st.session_state.side is None:       # clicking the active pill deselects it: keep the last one
        st.session_state.side = st.session_state.last_side
    st.session_state.last_side = st.session_state.side
    st.session_state.round += 1


def reset_capital():
    st.session_state.cet1 = s0.starting_cet1_ratio * 100
    st.session_state.pit = s0.pit_weight
    st.session_state.ppp = s0.pre_provision_profit_rate_pa * 100


if "pick_X" not in st.session_state or st.session_state.get("base_X") not in PRESETS \
        or st.session_state.get("base_Y") not in PRESETS:   # first run, or state from an older dashboard
    for s_, p_ in zip(SIDES, ("SEVERE", "BASE")):
        st.session_state[f"pick_{s_}"] = st.session_state[f"last_{s_}"] = st.session_state[f"base_{s_}"] = p_
        st.session_state[f"drawn_{s_}"] = st.session_state[f"saved_{s_}"] = None
    st.session_state.side = st.session_state.last_side = "X"
    st.session_state.round, st.session_state.applied = 0, 0
    if "cet1" not in st.session_state:
        reset_capital()
for _k in ["cet1", "pit", "ppp", "side", "last_side"] + [f"{a}_{s_}" for a in ("pick", "last") for s_ in SIDES]:
    st.session_state[_k] = st.session_state[_k]   # keep widget values alive while their panel or tab is closed
side = st.session_state.side
other = "Y" if side == "X" else "X"
token = f"{side}:{st.session_state.round}"


def side_scenario(s_: str) -> sc.Scenario:
    """The side's preset, with any edited curve replaced by its quarterly path (PathSpec.keypoints)."""
    return cv.reshape(PRESETS[st.session_state[f"base_{s_}"]], st.session_state[f"drawn_{s_}"], setup.anchors,
                      name="Custom")


# What the curve editor sent back last (it keeps its own value between reruns). It edits `side`.
_val = st.session_state.get("curves")
if _val and _val.get("token") == token and _val.get("n", 0) != st.session_state.applied:
    st.session_state[f"drawn_{side}"], st.session_state.applied = _val["values"], _val["n"]
    if side_scenario(side).scenario_id == "CUSTOM":     # an edit makes the side Custom, and is remembered
        st.session_state[f"pick_{side}"] = st.session_state[f"last_{side}"] = CUSTOM
        st.session_state[f"saved_{side}"] = (st.session_state[f"base_{side}"], _val["values"])
    elif st.session_state[f"pick_{side}"] == CUSTOM:    # every curve put back: the side is its preset again
        st.session_state[f"pick_{side}"] = st.session_state[f"last_{side}"] = st.session_state[f"base_{side}"]
        st.session_state[f"drawn_{side}"] = st.session_state[f"saved_{side}"] = None

# ----------------------------------------------------------------------------
# Header: Scenario 1 vs Scenario 2 at the top right, then Capital (shared by every tab)
# ----------------------------------------------------------------------------
c_eb, c_x, c_vs, c_y, c_adj = st.columns([4.6, 1.9, 0.3, 1.9, 1.0], vertical_alignment="center")
_n_loans, _bal = len(setup.book), float(setup.book.current_balance.sum())
_disclose = (f"Illustrative only. Synthetic book: {_n_loans:,} made-up loans, ${_bal / 1e9:.1f}bn, as at "
             f"{th.as_at(setup.anchors.as_of)}, generated from a fixed seed. Area prices, unemployment and "
             "sensitivities are invented, so the map shows where the assumptions put the risk, not where it is. "
             "PD, EAD and LGD are hand-set placeholder models, not fitted to data. Static book: no new lending, "
             "prepayment or provisions. Profit is a flat margin before losses and tax; capital is after "
             f"{DASH_TAX:.0%} tax, with no dividends while capital is below where it started.")
c_eb.markdown('<p class="eyebrow">SA mortgage book · stress test · 5 years</p>'
              f'<p class="disclose-line"><span class="disclose" data-tip="{_disclose.replace("$", "&#36;")}">'
              'Synthetic data · placeholder models <i>i</i></span></p>',
              unsafe_allow_html=True)
_pick_help = ("Best and Worst are the two tails, Baseline the central case. Rate shock: " + cv.SHOCK.description
              + " Custom: your own curves, made on the Controls tab (drag a handle or use Advanced).")
for col, s_ in ((c_x, "X"), (c_y, "Y")):
    col.selectbox(f"Scenario {NUM[s_]}", CHOICES, key=f"pick_{s_}", on_change=on_pick, args=(s_,),
                  format_func=lambda k, s_=s_: f"Scenario {NUM[s_]}: " + ("Custom" if k == CUSTOM else SHORT[k]),
                  label_visibility="collapsed",
                  help=("Scenario 1: the one on the map." if s_ == "X" else "Scenario 2: what Scenario 1 is compared with: the map's "
                        "side-by-side view, the 'vs' numbers and the second line on the Controls tab. ") + " "
                  + _pick_help)
c_vs.markdown('<div class="vs-label">vs</div>', unsafe_allow_html=True)
tab_map, tab_time, tab_sheet = st.tabs(["Map", "Controls", "Sheet"])
with tab_time:  # which side's curves are on the Controls tab
    names = {s_: f"Scenario {NUM[s_]}: {side_name(s_)}" for s_ in SIDES}
    st.segmented_control("Edit", SIDES, key="side", on_change=on_side, format_func=names.get,
                         label_visibility="collapsed",
                         help="Which scenario's curves to edit. Changing a preset's curves turns that scenario into Custom; "
                              "the other one stays as the second line on every chart.")
scen, cmp_scen = side_scenario("X"), side_scenario("Y")
custom_capital = (abs(st.session_state.cet1 - s0.starting_cet1_ratio * 100) > 1e-9 or abs(st.session_state.pit - s0.pit_weight) > 1e-9
                  or abs(st.session_state.ppp - s0.pre_provision_profit_rate_pa * 100) > 1e-9)
with c_adj.popover("Capital ●" if custom_capital else "Capital", width="stretch",
                   help="Bank capital settings, the same for both scenarios. They change the capital ratio, not the losses."):
    st.slider("Starting capital ratio (%)", 8.0, 14.0, step=0.05, key="cet1",
              help="CET1 ratio today: the bank's own capital over its risk-weighted lending. Click the slider "
                   "and use the arrow keys for exact steps.")
    st.slider("Risk weights follow the scenario", 0.0, 1.0, step=0.01, key="pit",
              help="0 = risk weights stay at today's level; 1 = they rise fully with stressed PDs (pit_weight).")
    st.slider("Profit before losses and tax (% a year)", 0.0, 2.0, step=0.05, key="ppp",
              help="The book's margin after funding and running costs, before credit losses and tax, as a % of "
                   f"performing lending a year. Real mortgage books earn roughly 0.8-1.2%. Flat: it does not move "
                   f"with the cash rate. After losses it is taxed at {DASH_TAX:.0%} and the rest rebuilds capital; "
                   "0 shows the credit loss alone.")
    st.button("Reset", on_click=reset_capital, width="stretch")

cap = {"starting_cet1_ratio": st.session_state.cet1 / 100, "pit_weight": st.session_state.pit,
       "pre_provision_profit_rate_pa": st.session_state.ppp / 100, "pay_out_above_start": True, "tax_rate": DASH_TAX}
cap_json = json.dumps(cap, sort_keys=True)


def sj(s_: sc.Scenario) -> str:
    return json.dumps(sc.scenario_to_dict(s_), sort_keys=True)


scen_json, cmp_json = sj(scen), sj(cmp_scen)
res, paths = get_result(DB, scen_json, cap_json)
cmp_res, cmp_paths = get_result(DB, cmp_json, cap_json)
s = replace(s0, **cap)
scen_label, cmp_label = side_name("X"), side_name("Y")
if scen_label == cmp_label:
    scen_label, cmp_label = f"Scenario 1: {scen_label}", f"Scenario 2: {cmp_label}"
for w in sc.check(paths) + sc.check(cmp_paths):
    st.toast(w)

# ----------------------------------------------------------------------------
# 1. Map (the main view)
# ----------------------------------------------------------------------------
periods = list(paths.sort_values("quarter").period)   # engine format, e.g. 2028Q1
quarters = ["Today"] + [th.quarter_label(p_) for p_ in periods]   # for people: "Mar 2028"
map_data = map_view.payload(get_shapes(DB), get_frames(DB, scen_json, cap_json, scen_label),
                            get_frames(DB, cmp_json, cap_json, cmp_label), quarters, s,
                            baseline=get_frames(DB, sj(PRESETS["BASE"]), cap_json, "Baseline"),
                            references=(get_frames(DB, sj(PRESETS["SEVERE"]), cap_json, "Worst"),
                                        get_frames(DB, sj(PRESETS["BEST"]), cap_json, "Best")),
                            height=720)
with tab_map:
    stress_map(data=map_data, key="stress_map", default=None)


# ----------------------------------------------------------------------------
# 2. Controls: edit one side's curves (drag or Advanced), watch both outcomes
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
    mine_scen, other_scen = (scen, cmp_scen) if side == "X" else (cmp_scen, scen)
    mine_res, other_res = (res, cmp_res) if side == "X" else (cmp_res, res)
    mine_out, other_out = outcomes(mine_res), outcomes(other_res)
    preset_curves = display_path(PRESETS[st.session_state[f"base_{side}"]])
    mine_curves, other_curves = display_path(mine_scen), display_path(other_scen)
    mine_label, other_label = (scen_label, cmp_label) if side == "X" else (cmp_label, scen_label)
    panels = [{"key": v, "kind": "edit", "label": c[0], "tip": c[1], "fmt": c[2], "min": c[4], "max": c[5],
               "step": c[6], "preset": preset_curves[v], "mine": mine_curves[v], "other": other_curves[v],
               **{k: ref_curves[k][v] for k in REFS}} for v, c in CURVES.items()]
    out_meta = [
        ("profit", "Profit rate, % a year", "pct2", "Pre-tax, this quarter only: what the book earns in the quarter "
         "after that quarter's credit losses, at a yearly rate, as a share of today's lending. The margin is 1% a year "
         "of performing lending (Capital settings), so it starts below 1% as loans repay. Not the same as the Map's "
         "Pre-tax profit so far, which is a running total in $.",
         [{"v": 0.0, "label": "Break-even", "color": "#8a8a8a"}], False),
        ("loss", "Loss so far", "pct2", "Running total of money lost, after mortgage insurance and the sale of the "
         "home, as a share of today's lending.", [], True),
        ("cet1", "Capital ratio", "pct1", "CET1: the bank's own capital over its risk-weighted lending. Below the "
         "buffer line dividends and bonuses are restricted; below the minimum the regulator steps in. Capital above "
         "the starting ratio is paid out, but nothing is paid while the ratio is below where it started or for a "
         "year after it gets back. Profit is taxed at 30% first. The header shows the low point.",
         [{"v": s.buffer_floor_ratio, "label": "Buffer", "color": "#b67e00"},
          {"v": s.minimum_ratio, "label": "Minimum", "color": "#b8432f"}], False),
        ("defaults", "Defaults each quarter", "pct2", "Share of all loans expected to fall 90+ days behind in the "
         "quarter.", [], True),
    ]
    panels += [{"key": k, "kind": "out", "label": lbl, "tip": tip, "fmt": f, "hlines": hl, "zero": z,
                "low": k == "cet1",
                "mine": mine_out[k], "other": other_out[k], **{r: ref_out[r][k] for r in REFS}}
               for k, lbl, f, tip, hl, z in out_meta]
    base_name = SHORT[st.session_state[f"base_{side}"]]
    curve_editor(data={
        "token": token, "applied": st.session_state.applied, "quarters": quarters,
        "ticks": ["Today"] + [periods[q - 1][:4] for q in range(1, HORIZON + 1)], "panels": panels,
        "labels": {
            "scenario": "Scenario", "outcome": "Outcome", "mine": mine_label, "other": other_label,
            "scenario_tip": "Drag a handle (one per year) up, down, left or right; handles cannot pass each other "
                            "in time. Advanced: type each year's value, or fix one value for all five years. "
                            "Let go, or press Enter, and the engine reruns.",
            "outcome_tip": "The loan book's response to both scenarios, rerun every time a curve changes.",
            "best_tip": BEST.description, "base_tip": PRESETS["BASE"].description,
            "worst_tip": PRESETS["SEVERE"].description,
            "mine_tip": f"Scenario {NUM[side]}, the one you are editing: {mine_label}"
            + (f", built from {base_name}." if mine_scen.scenario_id == "CUSTOM" else ".")
            + " The shaded band runs from Best to Worst.",
            "other_tip": f"Scenario {NUM[other]}, the other one: {other_label}. Switch sides with the pills above.",
            "advanced_tip": "Type exact values: one per year at each handle, and the quarter it falls in. "
                            "Or fix one value for the whole five years.",
            "reset_tip": f"Put this curve back to {base_name}.",
        }}, key="curves", default=None)

# ----------------------------------------------------------------------------
# 3. Sheet: the map's numbers, every SA2 by every quarter
# ----------------------------------------------------------------------------
with tab_sheet:
    sheet_view(data=map_view.sheet_payload(map_data, height=720), key="sheet_view", default=None)
