"""Example choropleths of the synthetic loan book by SA2 (default) or SA4.

SA2 is the project's primary geography. SA4 is a rollup of SA2s, kept for
summary tables and because the loan book was originally calibrated at SA4.

A choropleth shades each area by a number. Two rules keep it honest:
  - Map a rate or average, not a count. Counts mostly show where areas are
    big or populous; a share (here: % of balance with current LVR above 80%)
    is comparable across areas of any size.
  - Mark areas with too few loans as "insufficient data" rather than
    showing a noisy percentage.

Outputs (PNG) to output/maps/:
  lvr80_by_sa2.png          all SA2s, with a Greater Adelaide panel (default)
  lvr80_by_sa4.png          the 7 SA4s (--level sa4 or --level both)

Usage (from the repo root, after data_generation/generate_sa_mortgages.py):
  python mapping/choropleth.py --db output/sa_mortgages.sqlite [--level sa2|sa4|both]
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
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from abs_boundaries import load_sa2, sa4_from_sa2  # noqa: E402

# One-hue sequential ramp, light (low) to dark (high).
BLUES = LinearSegmentedColormap.from_list(
    "seq_blue", ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"])
NO_DATA = "#e6e6e6"
GREATER_ADELAIDE_SA4 = {"401", "402", "403", "404"}
MIN_LOANS = 30
CAPTION = "Synthetic loan book, not real lending data. Boundaries: ABS ASGS 2021 (CC BY 4.0)."


def metric_by(con, level: str) -> pd.DataFrame:
    """Share of current balance with current LVR > 80%, and loan count, by area."""
    key = "sa2_code" if level == "sa2" else "CAST(region_code AS TEXT)"
    q = f"""
    SELECT {key} AS code, COUNT(*) AS loans,
           SUM(current_balance) AS balance,
           SUM(CASE WHEN current_lvr > 0.8 THEN current_balance ELSE 0 END) AS bal_lvr80
    FROM v_loan_book GROUP BY 1"""
    df = pd.read_sql(q, con)
    df["lvr80_share"] = df.bal_lvr80 / df.balance
    df.loc[df.loans < MIN_LOANS, "lvr80_share"] = float("nan")
    return df


def _draw(ax, gdf, vmin, vmax, edge):
    missing, present = gdf[gdf.lvr80_share.isna()], gdf[gdf.lvr80_share.notna()]
    if len(missing):
        missing.plot(ax=ax, color=NO_DATA, edgecolor=edge, linewidth=0.3)
    if len(present):
        present.plot(ax=ax, column="lvr80_share", cmap=BLUES, vmin=vmin, vmax=vmax,
                     edgecolor=edge, linewidth=0.3)
    ax.set_axis_off()


def _colorbar(fig, ax, vmin, vmax):
    sm = plt.cm.ScalarMappable(cmap=BLUES, norm=plt.Normalize(vmin=vmin, vmax=vmax))
    cb = fig.colorbar(sm, ax=ax, fraction=0.035, pad=0.02)
    cb.ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
    cb.outline.set_visible(False)
    cb.set_label("Share of balance with LVR > 80%", color="#444")


def plot_sa4(sa4, df, path):
    g = sa4.merge(df, left_on="sa4_code", right_on="code", how="left")
    vmin, vmax = 0, max(g.lvr80_share.max(), 0.01)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 6.5), gridspec_kw={"width_ratios": [1.3, 1]})
    _draw(ax1, g, vmin, vmax, "white")
    ga = g[g.sa4_code.isin(GREATER_ADELAIDE_SA4)]
    _draw(ax2, ga, vmin, vmax, "white")
    for _, r in ga.iterrows():
        p = r.geometry.representative_point()
        ax2.annotate(f"{r.sa4_name.replace('Adelaide - ', '')}\n"
                     + ("n/a" if pd.isna(r.lvr80_share) else f"{r.lvr80_share:.0%}"), (p.x, p.y),
                     ha="center", fontsize=8, color="#222",
                     path_effects=[pe.withStroke(linewidth=2.5, foreground="white")])
    ax1.set_title("South Australia", fontsize=10, color="#444")
    ax2.set_title("Greater Adelaide", fontsize=10, color="#444")
    _colorbar(fig, ax2, vmin, vmax)
    fig.suptitle("Share of mortgage balance with current LVR above 80%, by SA4", fontsize=13)
    fig.text(0.01, 0.01, CAPTION, fontsize=7, color="#666")
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_sa2(sa2, df, path):
    g = sa2.merge(df, left_on="sa2_code", right_on="code", how="left")
    vmin, vmax = 0, max(g.lvr80_share.quantile(0.98), 0.01)  # cap so one outlier doesn't wash out the map
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 7), gridspec_kw={"width_ratios": [1.1, 1]})
    _draw(ax1, g, vmin, vmax, "white")
    _draw(ax2, g[g.sa4_code.isin(GREATER_ADELAIDE_SA4)], vmin, vmax, "white")
    ax1.set_title("South Australia", fontsize=10, color="#444")
    ax2.set_title("Greater Adelaide", fontsize=10, color="#444")
    _colorbar(fig, ax2, vmin, vmax)
    fig.suptitle("Share of mortgage balance with current LVR above 80%, by SA2", fontsize=13)
    fig.text(0.01, 0.01, f"{CAPTION} Grey: fewer than {MIN_LOANS} loans.", fontsize=7, color="#666")
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="output/sa_mortgages.sqlite")
    ap.add_argument("--sa2-file")
    ap.add_argument("--out-dir", default="output/maps")
    ap.add_argument("--level", choices=["sa2", "sa4", "both"], default="sa2",
                    help="SA2 is the primary geography; SA4 is a rollup of SA2s")
    a = ap.parse_args(argv)
    os.makedirs(a.out_dir, exist_ok=True)
    sa2 = load_sa2(a.sa2_file)
    con = sqlite3.connect(a.db)
    if a.level in ("sa2", "both"):
        plot_sa2(sa2, metric_by(con, "sa2"), os.path.join(a.out_dir, "lvr80_by_sa2.png"))
    if a.level in ("sa4", "both"):
        plot_sa4(sa4_from_sa2(sa2), metric_by(con, "sa4"), os.path.join(a.out_dir, "lvr80_by_sa4.png"))
    con.close()
    print("wrote maps to", a.out_dir)


if __name__ == "__main__":
    main()
