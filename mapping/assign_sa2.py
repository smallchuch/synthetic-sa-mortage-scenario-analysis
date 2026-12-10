"""Give every synthetic property an ABS SA2 (suburb-level area) and a map point.

What it does
  1. Reads properties (and their SA4 region_code) from the SQLite database.
  2. For each SA4, picks an SA2 *inside that SA4* for each property, at random
     with a fixed seed, so the book stays consistent with its SA4 calibration.
  3. Stores the SA2's interior point (lat/lon) for point maps.
  4. Writes a `property_locations` table and a `v_loan_book_geo` view.

Why these choices (defensible in an interview)
  - Separate step, separate table: the original generator and its seed are
    untouched, so every existing number (validation report, scenario results)
    is reproducible. Location is an enrichment layer, not a change to the book.
  - Sample SA2 within SA4: SA4 shares, prices and HPI betas were calibrated at
    SA4 level. Sampling within SA4 keeps those totals exactly.
  - Equal SA2 weights by default: the ABS designs SA2s to hold broadly similar
    populations, so equal weights are a fair first approximation of where
    dwellings are. Pass --weights (CSV of sa2_code,weight, for example ABS
    Census dwelling counts) for a better allocation.
  - Interior point, not centroid: the geometric centroid of a coastal or
    crescent-shaped SA2 can fall in the sea. `representative_point()` is
    guaranteed to sit inside the polygon. We give the area's point, not a
    fake street address, which keeps the data honestly synthetic.

Limits
  - The existing `postcode` field was drawn from SA4 postcode ranges and is not
    reconciled with the SA2. Use sa2_code for geography.
  - Within an SA4, SA2-level differences in price or risk are random noise from
    the SA4 draw, not modelled local effects.

Usage (from the repo root):
  python mapping/assign_sa2.py --db output/sa_mortgages.sqlite [--sa2-file PATH] [--weights CSV]
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from abs_boundaries import ALBERS, WGS84, load_sa2  # noqa: E402

DEFAULT_SEED = 20261210  # same seed as the generator, for one reproducible story


def sa2_points(sa2) -> pd.DataFrame:
    """SA2 table with an interior point in lat/lon."""
    pts = sa2.to_crs(ALBERS).representative_point().to_crs(WGS84)
    return pd.DataFrame({
        "sa2_code": sa2.sa2_code.values, "sa2_name": sa2.sa2_name.values,
        "sa4_code": sa2.sa4_code.astype(int).values,
        "sa2_lat": pts.y.round(5).values, "sa2_lon": pts.x.round(5).values,
    })


def assign(properties: pd.DataFrame, sa2: pd.DataFrame, seed: int = DEFAULT_SEED,
           weights: pd.Series | None = None) -> pd.DataFrame:
    """Return property_id -> SA2 assignment. Deterministic for a given seed and inputs."""
    rng = np.random.default_rng(seed)
    props = properties.sort_values("property_id").reset_index(drop=True)
    sa2 = sa2.sort_values("sa2_code").reset_index(drop=True)
    out = []
    for sa4, grp in props.groupby("region_code", sort=True):
        cands = sa2[sa2.sa4_code == int(sa4)]
        if cands.empty:
            raise ValueError(f"no SA2 polygons for SA4 {sa4}")
        w = np.ones(len(cands))
        if weights is not None:
            w = cands.sa2_code.map(weights).fillna(0).to_numpy(float)
            if w.sum() <= 0:
                raise ValueError(f"all weights are zero for SA4 {sa4}")
        idx = rng.choice(len(cands), size=len(grp), p=w / w.sum())
        picked = cands.iloc[idx].reset_index(drop=True)
        out.append(pd.concat([grp[["property_id"]].reset_index(drop=True), picked], axis=1))
    res = pd.concat(out, ignore_index=True)
    return res[["property_id", "sa2_code", "sa2_name", "sa4_code", "sa2_lat", "sa2_lon"]]


VIEW_SQL = """
DROP VIEW IF EXISTS v_loan_book_geo;
CREATE VIEW v_loan_book_geo AS
SELECT v.*, g.sa2_code, g.sa2_name, g.sa2_lat, g.sa2_lon
FROM v_loan_book v JOIN property_locations g USING (property_id);
"""


def write(db: str, locs: pd.DataFrame, csv_dir: str | None) -> None:
    con = sqlite3.connect(db)
    con.executescript("""
DROP VIEW IF EXISTS v_loan_book_geo;
DROP TABLE IF EXISTS property_locations;
CREATE TABLE property_locations (
  property_id TEXT PRIMARY KEY REFERENCES properties(property_id),
  sa2_code TEXT NOT NULL, sa2_name TEXT NOT NULL,
  sa4_code INTEGER NOT NULL REFERENCES regions(region_code),
  sa2_lat REAL NOT NULL, sa2_lon REAL NOT NULL);
CREATE INDEX ix_ploc_sa2 ON property_locations(sa2_code);
""")
    locs.to_sql("property_locations", con, if_exists="append", index=False)
    con.executescript(VIEW_SQL)
    con.commit()
    con.close()
    if csv_dir:
        os.makedirs(csv_dir, exist_ok=True)
        locs.to_csv(os.path.join(csv_dir, "property_locations.csv"), index=False)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default="output/sa_mortgages.sqlite")
    ap.add_argument("--sa2-file", help="local ABS SA2 zip/shapefile (otherwise cached or downloaded)")
    ap.add_argument("--weights", help="CSV with columns sa2_code,weight")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--csv-dir", default=None, help="also write property_locations.csv here")
    a = ap.parse_args(argv)

    sa2 = sa2_points(load_sa2(a.sa2_file))
    con = sqlite3.connect(a.db)
    props = pd.read_sql("SELECT property_id, region_code FROM properties", con)
    con.close()
    w = None
    if a.weights:
        wdf = pd.read_csv(a.weights, dtype={"sa2_code": str})
        w = wdf.set_index("sa2_code")["weight"]
    locs = assign(props, sa2, a.seed, w)
    write(a.db, locs, a.csv_dir)
    print(f"assigned {len(locs):,} properties to {locs.sa2_code.nunique()} SA2s")


if __name__ == "__main__":
    main()
