"""Example choropleths of the synthetic loan book by SA2 (default) or SA4.

SA2 is the project's primary geography. SA4 is a rollup of SA2s, kept for
summary tables and because the loan book was originally calibrated at SA4.

A choropleth shades each area by a number. Four rules keep it honest:
  - Map a rate or average, not a count. Counts mostly show where areas are big.
  - Fit the colour scale to the data. A 0-35% scale for values that all sit
    between 20% and 30% paints everything the same blue. We use 5 quantile
    classes: each colour holds about the same number of SA2s, so the map
    always shows the ranking, and the legend shows the actual ranges.
  - Grey out areas with too few loans rather than show a noisy number.
  - Check the pattern is real. `signal_share` shuffles loans across SA2s
    to see how much variation pure chance produces. Quantile classes will
    always show contrast, even in noise, so read the map with this number.

Metrics (--metric, default all):
  avg_balance          average current balance (driven by SA2 price levels)
  severe_neg_equity    share of balance with LVR > 100% at the severe
                       scenario's trough (SA2 house-price sensitivity, and LVR)
  lvr80                share of balance with current LVR > 80% (today's book)

Outputs (PNG) to output/maps/: <metric>_by_sa2.png, and with --level sa4 or
both, <metric>_by_sa4.png.

Usage (from the repo root, after data_generation/generate_sa_mortgages.py):
  python mapping/choropleth.py --db output/sa_mortgages.sqlite [--metric all] [--level sa2|sa4|both]
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.patheffects as pe  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from abs_boundaries import load_sa2, sa4_from_sa2  # noqa: E402

# Five classes from a one-hue sequential ramp, light (low) to dark (high).
CLASS_COLOURS = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]
NO_DATA = "#e6e6e6"
GREATER_ADELAIDE_SA4 = {"401", "402", "403", "404"}
MIN_LOANS = 30
N_PERMUTATIONS = 20
CAPTION = "Synthetic loan book, not real lending data. Boundaries: ABS ASGS 2021 (CC BY 4.0)."

# metric id -> (title, legend format, kind). kind "mean" = average per loan,
# "share" = share of balance where the loan-level flag is 1.
METRICS = {
    "avg_balance": ("Average current loan balance", "${:,.0f}k", "mean"),
    "severe_neg_equity": ("Share of balance in negative equity at the severe scenario's house-price trough",
                          "{:.0%}", "share"),
    "lvr80": ("Share of balance with current LVR above 80%", "{:.0%}", "share"),
}


def loan_frame(con) -> pd.DataFrame:
    """One row per loan with each metric's loan-level value."""
    d = pd.read_sql("SELECT sa2_code, CAST(region_code AS TEXT) AS sa4_code, current_balance, "
                    "current_lvr, current_indexed_valuation FROM v_loan_book", con)
    trough = con.execute("SELECT quarters_to_peak FROM scenarios WHERE scenario_id = 'SEVERE'").fetchone()[0]
    hpi = pd.read_sql("SELECT sa2_code, sa2_hpi_change_from_now FROM scenario_sa2_paths "
                      "WHERE scenario_id = 'SEVERE' AND quarter = ?", con, params=(trough,))
    d = d.merge(hpi, on="sa2_code", how="left")
    stressed_lvr = d.current_balance / (d.current_indexed_valuation * (1 + d.sa2_hpi_change_from_now))
    return pd.DataFrame({
        "sa2_code": d.sa2_code, "sa4_code": d.sa4_code, "balance": d.current_balance,
        "avg_balance": d.current_balance / 1000,
        "severe_neg_equity": (stressed_lvr > 1).astype(float),
        "lvr80": (d.current_lvr > 0.8).astype(float),
    })


def _aggregate(key, balance, values, kind):
    df = pd.DataFrame({"key": key, "b": balance, "v": values})
    g = df.groupby("key")
    if kind == "mean":
        out = g.v.mean()
    else:
        out = (df.b * df.v).groupby(df.key).sum() / g.b.sum()
    return out, g.size()


def area_metric(loans: pd.DataFrame, metric: str, level: str) -> pd.DataFrame:
    """Metric by area, with areas under MIN_LOANS set to NaN."""
    key = loans.sa2_code if level == "sa2" else loans.sa4_code
    val, n = _aggregate(key, loans.balance, loans[metric], METRICS[metric][2])
    out = pd.DataFrame({"code": val.index, "value": val.values, "loans": n.reindex(val.index).values})
    out.loc[out.loans < MIN_LOANS, "value"] = float("nan")
    return out


def signal_share(loans: pd.DataFrame, metric: str, seed: int = 0) -> float:
    """How much of the SA2-to-SA2 variation is more than sampling noise.

    Shuffle loans across SA2s (keeping each SA2's size) so any remaining
    variation is pure chance, and compare that variance with the real one:
    1 - noise variance / observed variance. Near 0 means the map is noise.
    """
    kind = METRICS[metric][2]
    obs, n = _aggregate(loans.sa2_code, loans.balance, loans[metric], kind)
    keep = n[n >= MIN_LOANS].index
    obs_var = obs[keep].var()
    if not obs_var > 0:
        return 0.0
    rng = np.random.default_rng(seed)
    null = []
    for _ in range(N_PERMUTATIONS):
        idx = rng.permutation(len(loans))
        perm, _ = _aggregate(loans.sa2_code.values, loans.balance.values[idx], loans[metric].values[idx], kind)
        null.append(perm[keep].var())
    return float(max(0.0, 1 - np.mean(null) / obs_var))


def quantile_bins(values: pd.Series, k: int = len(CLASS_COLOURS)) -> np.ndarray:
    """Class edges so each colour holds about the same number of areas."""
    v = values.dropna()
    edges = np.unique(np.quantile(v, np.linspace(0, 1, k + 1)))
    if len(edges) < 2:
        edges = np.array([v.min(), v.min() + 1e-9])
    return edges


def _classify(values, edges):
    idx = np.digitize(values, edges[1:-1], right=True)
    return np.where(np.isnan(values), -1, idx)


def _draw(ax, gdf, edges, edge="white"):
    cls = _classify(gdf.value.to_numpy(float), edges)
    colours = [NO_DATA if c < 0 else CLASS_COLOURS[min(c, len(CLASS_COLOURS) - 1)] for c in cls]
    if len(gdf):
        gdf.plot(ax=ax, color=colours, edgecolor=edge, linewidth=0.3)
    ax.set_axis_off()


def _legend(ax, edges, fmt):
    n = len(edges) - 1
    handles = [Patch(facecolor=CLASS_COLOURS[i], label=f"{fmt.format(edges[i])} to {fmt.format(edges[i + 1])}")
               for i in range(n)]
    handles.append(Patch(facecolor=NO_DATA, label=f"fewer than {MIN_LOANS} loans"))
    ax.legend(handles=handles, loc="lower left", bbox_to_anchor=(1.0, 0.05), frameon=False, fontsize=8,
              title="Quantile classes", title_fontsize=8)


def plot(level, shapes, df, metric, path, signal=None):
    title, fmt, _ = METRICS[metric]
    key = "sa2_code" if level == "sa2" else "sa4_code"
    g = shapes.merge(df, left_on=key, right_on="code", how="left")
    edges = quantile_bins(g.value)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 7), gridspec_kw={"width_ratios": [1.1, 1]})
    _draw(ax1, g, edges)
    ga = g[g.sa4_code.isin(GREATER_ADELAIDE_SA4)]
    _draw(ax2, ga, edges)
    if level == "sa4":
        for _, r in ga.iterrows():
            p = r.geometry.representative_point()
            ax2.annotate(f"{r.sa4_name.replace('Adelaide - ', '')}\n"
                         + ("n/a" if pd.isna(r.value) else fmt.format(r.value)), (p.x, p.y),
                         ha="center", fontsize=8, color="#222",
                         path_effects=[pe.withStroke(linewidth=2.5, foreground="white")])
    ax1.set_title("South Australia", fontsize=10, color="#444")
    ax2.set_title("Greater Adelaide", fontsize=10, color="#444")
    _legend(ax2, edges, fmt)
    fig.suptitle(f"{title}, by {level.upper()}", fontsize=13)
    note = CAPTION + " Each colour holds about the same number of areas."
    if signal is not None:
        note += f" About {signal:.0%} of the SA2-to-SA2 variation is more than sampling noise."
    fig.text(0.01, 0.01, note, fontsize=7, color="#666")
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="output/sa_mortgages.sqlite")
    ap.add_argument("--sa2-file")
    ap.add_argument("--out-dir", default="output/maps")
    ap.add_argument("--level", choices=["sa2", "sa4", "both"], default="sa2",
                    help="SA2 is the primary geography; SA4 is a rollup of SA2s")
    ap.add_argument("--metric", choices=[*METRICS, "all"], default="all")
    a = ap.parse_args(argv)
    os.makedirs(a.out_dir, exist_ok=True)
    sa2 = load_sa2(a.sa2_file)
    con = sqlite3.connect(a.db)
    loans = loan_frame(con)
    con.close()
    metrics = list(METRICS) if a.metric == "all" else [a.metric]
    for m in metrics:
        sig = signal_share(loans, m)
        print(f"{m:18s} signal share across SA2s: {sig:.0%}")
        if a.level in ("sa2", "both"):
            plot("sa2", sa2, area_metric(loans, m, "sa2"), m, os.path.join(a.out_dir, f"{m}_by_sa2.png"), sig)
        if a.level in ("sa4", "both"):
            plot("sa4", sa4_from_sa2(sa2), area_metric(loans, m, "sa4"), m,
                 os.path.join(a.out_dir, f"{m}_by_sa4.png"))
    print("wrote maps to", a.out_dir)


if __name__ == "__main__":
    main()
