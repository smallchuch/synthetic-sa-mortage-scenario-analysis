"""Data and HTML for the animated SA2 map (the dashboard's main view).

Everything here is read-only on engine results: it aggregates the Stage 4
loan-quarter table to SA2 x quarter, projects the ABS SA2 polygons to SVG
paths once, and packs it for the stress_map component (stress_map/index.html).
The component stays mounted across reruns: play, scrub, hover and metric
switches run in the browser, and a new scenario blends in rather than reloading.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from stress_engine import scenarios as sc

HERE = os.path.dirname(os.path.abspath(__file__))
BOX = 1000.0  # every view is projected into a 1000 x 1000 SVG box

# key -> (label, number format for the browser, tooltip, colour domain rule)
METRICS = {
    "loss_rate": ("Loss rate", "pct2", "Money lost so far, after mortgage insurance and sale of the home, "
                  "as a share of the area's lending today.", "cum"),
    "loss_m": ("Loss $", "money", "Money lost so far in the area, $ millions, after insurance and sale.", "cum"),
    "default_rate": ("Default rate", "pct1", "Share of the area's loans expected to have defaulted "
                     "(90+ days behind) by this quarter.", "cum"),
    "lgd": ("Loss per default", "pct1", "LGD: the share of a defaulted loan's balance that is lost after the "
            "home is sold and insurance pays. Higher when prices have fallen further.", "level"),
    "ead_m": ("Exposure at default", "money", "EAD: loan balances owed at the point of default so far, "
              "$ millions. Includes redraw drawn down by borrowers under stress.", "cum"),
    "lvr": ("Loan-to-value", "pct0", "Average loan balance as a share of today's estimated home value. "
            "Rises as prices fall. Over 100% means negative equity.", "level"),
    "hpi": ("Local house prices", "chg0", "Change in the area's home values since today. Some areas "
            "fall harder than the state average.", "down"),
    "unemp": ("Local unemployment", "lvl1", "The area's unemployment rate. Areas that start weaker "
              "get hit harder as state unemployment rises.", "level"),
}
TOTALS = {  # portfolio readouts on the right of the map
    "loss_m": ("Loss so far", "money", "Total money lost across the book so far, $ millions, net of "
               "mortgage insurance."),
    "loss_rate": ("Loss rate", "pct2", "Loss so far as a share of all lending today."),
    "default_rate": ("Defaulted", "pct1", "Share of all loans expected to have defaulted so far."),
    "lgd": ("Loss per default", "pct1", "LGD: share of a defaulted balance that is lost, across the book."),
    "cet1": ("Capital ratio", "pct1", "CET1: the bank's own capital over its risk-weighted lending. "
             "Losses eat capital and riskier loans need more of it."),
}
FACTORS = {
    "cash_rate": ("Cash rate", "lvl2", "RBA cash rate, % a year."),
    "sa_hpi_change_from_now": ("House prices", "chg0", "SA dwelling values, change since today."),
    "sa_unemployment_rate": ("Unemployment", "lvl1", "SA unemployment rate, %."),
}


# ----------------------------------------------------------------------------
# Shapes
# ----------------------------------------------------------------------------
def _project(gdf, codes) -> list[dict]:
    """SVG path per SA2, fitted into the BOX square (Web Mercator, y flipped)."""
    g = gdf[gdf.sa2_code.isin(codes)]
    x0, y0, x1, y1 = g.total_bounds
    s = (BOX - 20) / max(x1 - x0, y1 - y0)
    ox, oy = (BOX - s * (x1 - x0)) / 2, (BOX - s * (y1 - y0)) / 2
    out = []
    for code, name, sa4, geom in zip(g.sa2_code, g.sa2_name, g.sa4_name, g.geometry):
        polys = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
        d = "".join("M" + "L".join(f"{ox + s * (x - x0):.1f},{oy + s * (y1 - y):.1f}" for x, y in p.exterior.coords)
                    + "Z" for p in polys)
        out.append({"code": str(code), "name": name, "sa4": sa4, "d": d})
    return out


def shapes(areas: pd.DataFrame) -> dict:
    """Two views of the same SA2s: Greater Adelaide, and all of SA."""
    from mapping.abs_boundaries import load_sa2
    g = load_sa2()
    g["sa2_code"] = g.sa2_code.astype(str)
    codes = set(areas.sa2_code.astype(str))
    g = g[g.sa2_code.isin(codes)].to_crs(3857)
    metro = g[g.sa4_name.str.startswith("Adelaide")]
    g_all = g.copy()
    g_all["geometry"] = g_all.geometry.simplify(400)
    metro = metro.copy()
    metro["geometry"] = metro.geometry.simplify(60)
    return {"adl": _project(metro, set(metro.sa2_code)), "sa": _project(g_all, codes)}


# ----------------------------------------------------------------------------
# Per-SA2 and portfolio frames (quarter 0 = today, then 1..12)
# ----------------------------------------------------------------------------
def _cum_frames(f: pd.DataFrame, key, start: pd.DataFrame) -> pd.DataFrame:
    """Cumulative metrics per key and quarter, with a quarter-0 row of 'today'."""
    f = f.assign(lvr_w=f.lvr * f.balance)
    g = f.groupby([key, "quarter"])[["default_in_q", "defaulted_ead", "el_net", "lvr_w", "balance"]].sum()
    cum = g[["default_in_q", "defaulted_ead", "el_net"]].groupby(level=0).cumsum()
    t = cum.join(g[["lvr_w", "balance"]]).reset_index().merge(start, on=key)
    t["loss_rate"] = t.el_net / t.start_bal
    t["loss_m"] = t.el_net / 1e6
    t["default_rate"] = t.default_in_q / t.loans
    t["lgd"] = np.where(t.defaulted_ead > 0, t.el_net / t.defaulted_ead.where(t.defaulted_ead > 0), np.nan)
    t["ead_m"] = t.defaulted_ead / 1e6
    t["lvr"] = t.lvr_w / t.balance
    q0 = start.assign(quarter=0, loss_rate=0.0, loss_m=0.0, default_rate=0.0, lgd=np.nan, ead_m=0.0,
                      lvr=start.lvr0)
    cols = [key, "quarter", "loss_rate", "loss_m", "default_rate", "lgd", "ead_m", "lvr"]
    return pd.concat([q0[cols], t[cols]]).sort_values([key, "quarter"])


def _r(v, nd=5):
    return None if v is None or (isinstance(v, float) and not np.isfinite(v)) else round(float(v), nd)


def frames(res, paths: pd.DataFrame, setup, name: str) -> dict:
    """Everything the browser needs for one scenario."""
    f = res.loan_quarter
    f = f.assign(sa2_code=f.sa2_code.astype(str))
    # starting point = the loans the engine projects (quarter 1 balance), as in the engine's loss rate
    q1 = f[f.quarter == f.quarter.min()]  # current_lvr (today, before any shock) is on the loan-quarter table
    q1 = q1.assign(lvr_w=q1.current_lvr * q1.balance)
    start = q1.groupby("sa2_code").agg(loans=("loan_id", "size"), start_bal=("balance", "sum"), lvr_w=("lvr_w", "sum"))
    start["lvr0"] = start.lvr_w / start.start_bal
    sa2 = _cum_frames(f, "sa2_code", start.reset_index()[["sa2_code", "loans", "start_bal", "lvr0"]])

    # local macro paths (same spreading rule as the engine) with today's values at quarter 0
    a = setup.anchors
    loc = sc.to_sa2(paths, setup.areas.assign(sa2_code=setup.areas.sa2_code), a)
    loc["sa2_code"] = loc.sa2_code.astype(str)
    now = setup.areas.assign(sa2_code=setup.areas.sa2_code.astype(str))
    q0 = pd.DataFrame({"sa2_code": now.sa2_code, "quarter": 0, "sa2_hpi_change_from_now": 0.0,
                       "sa2_unemployment_rate": now.unemployment_rate_now})
    loc = pd.concat([q0, loc[q0.columns]])
    sa2 = sa2.merge(loc, on=["sa2_code", "quarter"], how="left").rename(
        columns={"sa2_hpi_change_from_now": "hpi", "sa2_unemployment_rate": "unemp"})

    by = {}
    for code, g in sa2.groupby("sa2_code"):
        by[code] = {m: [_r(v) for v in g[m]] for m in METRICS}

    tot_start = pd.DataFrame({"k": [0], "loans": [len(q1)], "start_bal": [q1.balance.sum()],
                              "lvr0": [q1.lvr_w.sum() / q1.balance.sum()]})
    tot = _cum_frames(f.assign(k=0), "k", tot_start)
    totals = {m: [_r(v) for v in tot[m]] for m in ("loss_rate", "loss_m", "default_rate", "lgd", "lvr")}
    totals["cet1"] = [_r(v) for v in res.capital.sort_values("quarter").cet1_ratio]

    fac = {}
    for v in FACTORS:
        fac[v] = [_r(a.start[v], 4)] + [_r(x, 4) for x in paths.sort_values("quarter")[v]]
    return {"name": name, "sa2": by, "totals": totals, "factors": fac,
            "loans": {str(k): int(n) for k, n in start.loans.items()}}


def _domain(key: str, rule: str, *frames: dict) -> list[float]:
    """Colour range for a metric, taken over every scenario passed in (so colours mean the same
    thing when the scenario changes: pass the most severe preset as a reference)."""
    vals = np.array([x for d in frames for s in d["sa2"].values() for x in s[key] if x is not None])
    if not len(vals):
        return [0.0, 1.0]
    if rule == "cum":
        lo, hi = 0.0, float(np.percentile(vals, 97))
    elif rule == "down":  # house prices: darker = bigger fall
        lo, hi = 0.0, float(np.percentile(vals, 3))
    else:
        lo, hi = float(np.percentile(vals, 3)), float(np.percentile(vals, 97))
    if hi == lo:
        hi = lo + (1e-6 if rule != "down" else -1e-6)
    return [lo, hi]


def payload(geo: dict, scen: dict, cmp: dict, quarters: list[str], capital, height: int = 720,
            reference: dict | None = None) -> dict:
    """Everything the component draws. `reference` (the most severe preset) fixes the colour
    range, so a colour means the same loss whichever scenario is on screen."""
    refs = (scen, cmp) + ((reference,) if reference else ())
    return {
        "geo": geo, "scen": scen, "cmp": cmp, "quarters": quarters,
        "metrics": {k: {"label": l, "fmt": f, "tip": t, "domain": _domain(k, r, *refs)}
                    for k, (l, f, t, r) in METRICS.items()},
        "totals": {k: {"label": l, "fmt": f, "tip": t} for k, (l, f, t) in TOTALS.items()},
        "factors": {k: {"label": l, "fmt": f, "tip": t} for k, (l, f, t) in FACTORS.items()},
        "buffer": capital.buffer_floor_ratio, "minimum": capital.minimum_ratio, "height": height,
    }
