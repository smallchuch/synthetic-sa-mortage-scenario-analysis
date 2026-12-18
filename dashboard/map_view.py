"""Data and HTML for the animated SA2 map (the dashboard's main view).

Everything here is read-only on engine results: it aggregates the Stage 4
loan-quarter table to SA2 x quarter, projects the ABS SA2 polygons to SVG
paths once, and packs it for the stress_map component (stress_map/index.html).
The component stays mounted across reruns: play, scrub, hover and metric
switches run in the browser, and a new scenario blends in rather than reloading.
"""
from __future__ import annotations

import os
import warnings

import numpy as np
import pandas as pd

from stress_engine import scenarios as sc

HERE = os.path.dirname(os.path.abspath(__file__))
BOX = 1000.0  # every view is projected into a 1000 x 1000 SVG box

# key -> (label, number format for the browser, tooltip, which way is good)
# Colours diverge around a typical area under Baseline at the same quarter: cream = normal,
# green = better than normal, amber to red = worse. "high_bad" for losses, "high_good" for house prices.
METRICS = {
    "loss_rate": ("Loss rate", "pct2", "Money lost so far, after mortgage insurance and sale of the home, "
                  "as a share of the area's lending today.", "high_bad"),
    "pl_m": ("P&L $", "pl", "Pre-tax: what the area's loans have earned so far after credit losses, $ millions: "
             "the margin before losses (the Profit setting in Capital, % a year) minus money lost, before tax. "
             "Green = profit, red = loss, cream = break-even. The other measures here are credit loss only.",
             "high_good"),
    "default_rate": ("Default rate", "pct1", "Share of the area's loans expected to have defaulted "
                     "(90+ days behind) by this quarter.", "high_bad"),
    "lgd": ("Loss per default", "pct1", "LGD: the share of a defaulted loan's balance that is lost after the "
            "home is sold and insurance pays. Higher when prices have fallen further.", "high_bad"),
    "ead_m": ("Exposure at default", "money", "EAD: loan balances owed at the point of default so far, "
              "$ millions. Includes redraw drawn down by borrowers under stress.", "high_bad"),
    "lvr": ("Loan-to-value", "pct0", "Average loan balance as a share of today's estimated home value. "
            "Rises as prices fall. Over 100% means negative equity.", "high_bad"),
    "hpi": ("Local house prices", "chg0", "Change in the area's home values since today. Some areas "
            "fall harder than the state average.", "high_good"),
    "unemp": ("Local unemployment", "lvl1", "The area's unemployment rate. Areas that start weaker "
              "get hit harder as state unemployment rises.", "high_bad"),
}
TOTALS = {  # portfolio readouts on the right of the map; the first one is the big headline
    "cet1": ("Capital low point", "pct1", "The lowest CET1 ratio so far: the bank's own capital over its "
             "risk-weighted lending. This is the number a stress test is run for. Below the buffer line "
             "(dotted) dividends and bonuses are restricted; below the minimum the regulator steps in. The line "
             "is the ratio each quarter. No dividends are paid while the ratio is below where it started, or for "
             "a year after it gets back there."),
    "loss_m": ("Loss so far", "money", "Total money lost across the book so far, $ millions, after mortgage "
               "insurance and the sale of the home."),
    "loss_rate": ("Loss rate", "pct2", "Loss so far as a share of all lending today."),
    "default_rate": ("Defaulted so far", "pct1", "Share of all loans expected to have defaulted (90+ days "
                     "behind) at some point so far. Most defaults never become a loss: see Loss per default."),
    "lgd": ("Loss per default", "pct1", "LGD: share of a defaulted balance that is lost, across the book."),
    "profit_m": ("Pre-tax profit so far", "absmoney", "Profit so far after credit losses, before tax, $ millions: "
                 "the book's margin (the Profit setting, % of performing lending a year) minus money lost. "
                 "Capital is built from the after-tax figure (30% tax)."),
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
def _cum_frames(f: pd.DataFrame, key, start: pd.DataFrame, profit_rate: float = 0.0) -> pd.DataFrame:
    """Cumulative metrics per key and quarter, with a quarter-0 row of 'today'.

    Income uses the same rule as the engine's capital path (expected_loss.capital_path): the
    profit rate a year on the balance still performing at the start of each quarter, so the
    areas' profit adds up exactly to the book's profit after losses."""
    f = f.assign(lvr_w=f.lvr * f.balance,
                 income=(f.survival + f.default_in_q) * f.balance * profit_rate / 4,
                 sale_ead=f.defaulted_ead * f.p_sale)
    flows = ["default_in_q", "defaulted_ead", "el_net", "el_gross", "sale_ead", "income"]
    g = f.groupby([key, "quarter"])[flows + ["lvr_w", "balance"]].sum()
    cum = g[flows].groupby(level=0).cumsum()
    t = cum.join(g[["lvr_w", "balance"]]).reset_index().merge(start, on=key)
    t["loss_rate"] = t.el_net / t.start_bal
    t["loss_m"] = t.el_net / 1e6
    t["pl_m"] = (t.income - t.el_net) / 1e6
    t["default_rate"] = t.default_in_q / t.loans
    t["lgd"] = np.where(t.defaulted_ead > 0, t.el_net / t.defaulted_ead.where(t.defaulted_ead > 0), np.nan)
    t["ead_m"] = t.defaulted_ead / 1e6
    t["lvr"] = t.lvr_w / t.balance
    has = t.defaulted_ead > 0
    t["lgd_gross"] = np.where(has, t.el_gross / t.defaulted_ead.where(has), np.nan)
    t["sale_share"] = np.where(has, t.sale_ead / t.defaulted_ead.where(has), np.nan)
    t["protection_m"] = (t.el_gross - t.el_net) / 1e6
    q0 = start.assign(quarter=0, loss_rate=0.0, loss_m=0.0, pl_m=0.0, default_rate=0.0, lgd=np.nan, ead_m=0.0,
                      lvr=start.lvr0, lgd_gross=np.nan, sale_share=np.nan, protection_m=0.0)
    cols = [key, "quarter", "loss_rate", "loss_m", "pl_m", "default_rate", "lgd", "ead_m", "lvr", "lgd_gross",
            "sale_share", "protection_m"]
    return pd.concat([q0[cols], t[cols]]).sort_values([key, "quarter"])


def _r(v, nd=5):
    return None if v is None or (isinstance(v, float) and not np.isfinite(v)) else round(float(v), nd)


def frames(res, paths: pd.DataFrame, setup, name: str, profit_rate: float = 0.0) -> dict:
    """Everything the browser needs for one scenario. `profit_rate`: the margin before losses,
    a year (CapitalSettings.pre_provision_profit_rate_pa), for the profit / loss metric."""
    f = res.loan_quarter
    f = f.assign(sa2_code=f.sa2_code.astype(str))
    # starting point = the loans the engine projects (quarter 1 balance), as in the engine's loss rate
    q1 = f[f.quarter == f.quarter.min()]  # current_lvr (today, before any shock) is on the loan-quarter table
    q1 = q1.assign(lvr_w=q1.current_lvr * q1.balance)
    start = q1.groupby("sa2_code").agg(loans=("loan_id", "size"), start_bal=("balance", "sum"), lvr_w=("lvr_w", "sum"))
    start["lvr0"] = start.lvr_w / start.start_bal
    sa2 = _cum_frames(f, "sa2_code", start.reset_index()[["sa2_code", "loans", "start_bal", "lvr0"]], profit_rate)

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
    tot = _cum_frames(f.assign(k=0), "k", tot_start, profit_rate)
    totals = {m: [_r(v) for v in tot[m]] for m in ("loss_rate", "loss_m", "pl_m", "default_rate", "lgd", "lvr",
                                                    "lgd_gross", "sale_share", "protection_m")}
    cap = res.capital.sort_values("quarter").reset_index(drop=True)
    totals["cet1_path"] = [_r(v) for v in cap.cet1_ratio]
    # the capital headline is the LOW POINT so far (with its quarter and $ distance from the buffer),
    # not the ratio today: after a stress the payout rule brings every scenario back to the start ratio
    low_q = [int(cap.cet1_ratio.iloc[: i + 1].idxmin()) for i in range(len(cap))]
    totals["cet1"] = [_r(cap.cet1_ratio[q]) for q in low_q]
    totals["cet1_low_q"] = low_q
    buf = setup.capital_settings.buffer_floor_ratio
    totals["cet1_gap_m"] = [_r((cap.cet1[q] - buf * cap.rwa[q]) / 1e6) for q in low_q]
    totals["profit_m"] = [_r(v) for v in (cap.profit - cap.el).cumsum() / 1e6]
    totals["dividends_m"] = [_r(v) for v in cap.dividends.cumsum() / 1e6]
    totals["tax_m"] = [_r(v) for v in cap.tax.cumsum() / 1e6]

    fac = {}
    for v in FACTORS:
        fac[v] = [_r(a.start[v], 4)] + [_r(x, 4) for x in paths.sort_values("quarter")[v]]
    return {"name": name, "sa2": by, "totals": totals, "factors": fac,
            "loans": {str(k): int(n) for k, n in start.loans.items()},
            "lmi_paid": float(getattr(setup.lgd_model, "lmi_claim_paid_share", float("nan")))}


ZERO_CENTRED = {"pl_m"}  # cream = break-even, not "typical under Baseline"


def _scale(key: str, good_high: bool, baseline: dict, *frames: dict) -> dict:
    """Diverging colour scale for a metric.

    neutral[q] = the median SA2 under Baseline at quarter q (cream on the map). The red side
    runs out to the 97th percentile of how far areas get on the bad side of that, and the green
    side to the 97th percentile on the good side, both over every scenario passed in (pass the
    most severe and the best preset so a colour means the same thing whichever scenario is on
    screen). Separate reaches per side, because losses can rise a long way but only fall to zero."""
    base = np.array([[np.nan if x is None else x for x in s[key]] for s in baseline["sa2"].values()], float)
    with warnings.catch_warnings():  # quarters with no value anywhere (LGD today) stay empty
        warnings.simplefilter("ignore", RuntimeWarning)
        neutral = np.nanmedian(base, axis=0) if np.isfinite(base).any() else np.full(base.shape[1], np.nan)
    if key in ZERO_CENTRED:
        neutral = np.zeros(base.shape[1])
    sign = -1.0 if good_high else 1.0  # positive deviation = worse
    dev = []
    for d in frames:
        for s in d["sa2"].values():
            v = np.array([np.nan if x is None else x for x in s[key]], float)
            dev.append(sign * (v - neutral[: len(v)]))
    dev = np.concatenate(dev) if dev else np.array([])
    dev = dev[np.isfinite(dev)]
    bad = float(np.percentile(dev[dev > 0], 97)) if (dev > 0).any() else 0.0
    good = float(np.percentile(-dev[dev < 0], 97)) if (dev < 0).any() else 0.0
    tiny = 1e-6
    return {"neutral": [None if not np.isfinite(x) else round(float(x), 6) for x in neutral],
            "bad": max(bad, tiny), "good": max(good, tiny), "good_high": good_high,
            "floor": None if good_high or key in ("hpi", "unemp", "pl_m") else 0.0}


def _relative(key: str, good_high: bool, frame: dict) -> dict:
    """The "vs rest of SA" scale for one scenario: cream = the median SA2 in that same scenario at
    each quarter, so the map shows where the stress concentrates rather than how big it is. The
    reaches are the 97th percentile on each side, over every quarter of that scenario."""
    v = np.array([[np.nan if x is None else x for x in s[key]] for s in frame["sa2"].values()], float)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        neutral = np.nanmedian(v, axis=0)
    dev = ((-1.0 if good_high else 1.0) * (v - neutral)).ravel()
    dev = dev[np.isfinite(dev)]
    bad = float(np.percentile(dev[dev > 0], 97)) if (dev > 0).any() else 0.0
    good = float(np.percentile(-dev[dev < 0], 97)) if (dev < 0).any() else 0.0
    return {"neutral": [None if not np.isfinite(x) else round(float(x), 6) for x in neutral],
            "bad": max(bad, 1e-6), "good": max(good, 1e-6), "good_high": good_high, "floor": None}


def _with_relative(frame: dict) -> dict:
    return {**frame, "rel": {k: _relative(k, r == "high_good", frame) for k, (_, _, _, r) in METRICS.items()}}


def payload(geo: dict, scen: dict, cmp: dict, quarters: list[str], capital, baseline: dict, height: int = 720,
            references: tuple = ()) -> dict:
    """Everything the component draws. `baseline` sets cream (normal); `references` (the best and
    the most severe preset) fix how far the green and red reach, so a colour means the same
    thing whichever scenario is on screen."""
    refs = (scen, cmp, baseline) + tuple(references)
    return {
        "geo": geo, "scen": _with_relative(scen), "cmp": _with_relative(cmp), "quarters": quarters,
        "metrics": {k: {"label": l, "fmt": f, "tip": t, "scale": _scale(k, r == "high_good", baseline, *refs)}
                    for k, (l, f, t, r) in METRICS.items()},
        "legend_tip": {"base": "Cream = a typical area under Baseline at this point. Green = better than that, "
                               "amber to red = worse. The middle number moves with the timeline.",
                      "area": "Cream = the typical area in this scenario at this point. Green = better than the "
                              "rest of SA, amber to red = worse. Shows where the stress lands, not how big it is."},
        "rel_tip": "vs Baseline: colours say how far each area is from normal times. vs rest of SA: colours say "
                   "how each area compares with the others in the same scenario.",
        "totals": {k: {"label": l, "fmt": f, "tip": t} for k, (l, f, t) in TOTALS.items()},
        "factors": {k: {"label": l, "fmt": f, "tip": t} for k, (l, f, t) in FACTORS.items()},
        "buffer": capital.buffer_floor_ratio, "minimum": capital.minimum_ratio, "height": height,
    }


def sheet_payload(map_data: dict, height: int = 720) -> dict:
    """The Sheet tab's data: the map's payload without the boundaries (names only), so the
    cells use exactly the map's numbers and colour scales."""
    areas = sorted(({"code": s["code"], "name": s["name"], "sa4": s["sa4"]} for s in map_data["geo"]["sa"]),
                   key=lambda a: a["name"])
    return {
        "areas": areas, "scen": map_data["scen"], "cmp": map_data["cmp"], "quarters": map_data["quarters"],
        "metrics": map_data["metrics"], "height": height, "rel_tip": map_data["rel_tip"],
        "sheet_tip": "Every SA2 by quarter, coloured as on the map. Opens with the worst area first at the last "
                     "quarter. Click a quarter to sort by it (worst first, click again to flip), click SA2 to sort "
                     "by name. Pale names: under 30 loans.",
    }
