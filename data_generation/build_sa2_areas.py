"""Build the SA2 area table that drives the synthetic loan book.

Each South Australian SA2 gets the risk drivers the generator needs:

  dwelling_weight         how many of the SA4's loans land in this SA2
  price_rel               dwelling price relative to the Adelaide median
  hpi_beta                sensitivity of local prices to the state house-price shock
  unemployment_rate_now   local unemployment rate today (%)
  maturity                how established the suburb's owners are (standardised, mean 0, sd 1):
                          high = older owners, longer-held, lower-LVR loans (e.g. Burnside);
                          low = young first home buyers on recent, high-LVR loans (e.g. Playford)

Where the drivers come from
  By default they are *synthetic*, drawn around the SA4 calibration in
  generate_sa_mortgages.REGIONS with a fixed seed, so the SA4 averages are
  preserved exactly (dwelling-weighted). Real data can replace any column:
  pass --inputs with a CSV keyed on sa2_code holding any of
      dwellings              e.g. ABS Census 2021 dwelling counts by SA2
      median_price           e.g. SA Valuer-General / Cotality suburb medians mapped to SA2
      unemployment_rate      e.g. Jobs and Skills Australia Small Area Labour Markets (SALM), by SA2
      median_age             e.g. ABS Census 2021 median age by SA2 (sets maturity)
  Columns you supply are used as-is (median_price is converted to price_rel);
  the rest stay synthetic. The `source` column records which is which.

How the synthetic draws work (and why)
  - Price: within metro SA4s, suburbs closer to the Adelaide CBD are dearer.
    log(price) = SA4 level - 0.5 x (standardised distance to CBD) + noise.
    Regional SA4s use noise only. Why: distance to the CBD is the single most
    recognisable driver of Adelaide prices, and it makes maps look plausible
    without pretending to be real suburb data.
  - Unemployment: cheaper suburbs get higher unemployment (elasticity -0.6 on
    the price gap to the SA4 average, plus noise). Why: the price/unemployment
    link through socio-economic status is strong in published SA2 data (SALM),
    and it creates the realistic concentration of risk that a stress test
    should be able to find.
  - HPI beta: SA4 beta times small noise (sd 8%). We do *not* tie it to price,
    because evidence is mixed: in 2017-19 expensive suburbs fell most; in other
    downturns cheaper, more leveraged areas did. State this when challenged.
  - Maturity: dearer suburbs closer to the CBD are more established, and
    regional towns lean older. Why: Census 2021 shows the pattern clearly.
    Burnside (inner east) has a median age of 44, 43% of homes owned outright
    and 31% mortgaged; Playford (outer north growth corridor) has a median age
    of 33, 20% owned outright and 41% mortgaged (SA: 41, 33%, 36%). The
    generator uses maturity to tilt borrower age, loan vintage, first home
    buyer share and starting LVR, so risks that cluster in real books (young,
    high-LVR, recent loans in higher-unemployment suburbs) cluster here too.
  - Every draw is rescaled so the dwelling-weighted SA4 mean equals the SA4
    calibration. SA4 results stay comparable with the earlier version.

Usage (from the repo root):
  python data_generation/build_sa2_areas.py [--sa2-file ABS_ZIP] [--inputs real.csv] [--out output/sa2_areas.csv]
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "mapping"))
from generate_sa_mortgages import ADELAIDE_MEDIAN_DWELLING_NOW, REGIONS  # noqa: E402

DEFAULT_SEED = 20261210
ADELAIDE_CBD = (-34.9285, 138.6007)  # lat, lon
PRICE_SD = {1: 0.25, 0: 0.20}        # log-price spread within SA4: metro, regional
DIST_LOADING = 0.5                   # weight on (negative) standardised CBD distance, metro only
UNEMP_ELASTICITY = -0.6
UNEMP_SD = 0.15
BETA_SD = 0.08
# maturity = 0.5 x price z - 0.3 x CBD-distance z (metro) + regional offset + noise, then standardised
MATURITY_PRICE, MATURITY_DIST, MATURITY_REGIONAL, MATURITY_NOISE = 0.5, 0.3, 0.3, 0.6
COLUMNS = ["sa2_code", "sa2_name", "sa4_code", "sa2_lat", "sa2_lon", "dwelling_weight",
           "price_rel", "hpi_beta", "unemployment_rate_now", "maturity", "is_metro", "source"]


def _wz(x, w):
    """Dwelling-weighted z-score."""
    w = np.asarray(w, float) if np.sum(w) > 0 else np.ones(len(x))
    mu = np.average(x, weights=w)
    sd = np.sqrt(np.average((x - mu) ** 2, weights=w)) or 1.0
    return (x - mu) / sd


def km_to_cbd(lat, lon):
    lat0, lon0 = np.radians(ADELAIDE_CBD)
    la, lo = np.radians(lat), np.radians(lon)
    a = np.sin((la - lat0) / 2) ** 2 + np.cos(lat0) * np.cos(la) * np.sin((lo - lon0) / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(a))


def _weighted_rescale(x, w, target):
    """Scale x so its w-weighted mean equals target."""
    return x * target / np.average(x, weights=w)


def build(points: pd.DataFrame, seed: int = DEFAULT_SEED, inputs: pd.DataFrame | None = None) -> pd.DataFrame:
    """points: sa2_code, sa2_name, sa4_code, sa2_lat, sa2_lon (one row per SA2)."""
    rng = np.random.default_rng(seed)
    df = points.sort_values("sa2_code").reset_index(drop=True).copy()
    df["sa4_code"] = df.sa4_code.astype(int)
    df = df[df.sa4_code.isin(REGIONS.region_code)].reset_index(drop=True)
    inputs = (inputs.copy() if inputs is not None else pd.DataFrame(columns=["sa2_code"]))
    inputs["sa2_code"] = inputs.sa2_code.astype(str)
    df = df.merge(inputs, on="sa2_code", how="left")
    src = []

    # dwellings -> weight
    if "dwellings" in df and df.dwellings.notna().any():
        df["dwelling_weight"] = df.dwellings.fillna(0).astype(float)
        src.append("dwellings=input")
    else:
        df["dwelling_weight"] = 1.0
        src.append("dwellings=equal")

    df["dist_km"] = km_to_cbd(df.sa2_lat.values, df.sa2_lon.values)
    out = []
    for sa4 in REGIONS.itertuples():
        g = df[df.sa4_code == sa4.region_code].copy()
        if g.empty:
            continue
        m = len(g)
        w = g.dwelling_weight.to_numpy(float)
        w = w if w.sum() > 0 else np.ones(m)
        # price
        if sa4.is_metro and m > 1:
            dz = (g.dist_km - g.dist_km.mean()) / (g.dist_km.std() or 1)
            z = -DIST_LOADING * dz.to_numpy() + np.sqrt(1 - DIST_LOADING ** 2) * rng.standard_normal(m)
        else:
            z = rng.standard_normal(m)
        price = sa4.price_rel * np.exp(PRICE_SD[sa4.is_metro] * z)
        price = _weighted_rescale(price, w, sa4.price_rel)
        if "median_price" in g and g.median_price.notna().any():
            real = g.median_price.to_numpy(float) / ADELAIDE_MEDIAN_DWELLING_NOW
            price = np.where(np.isnan(real), price, real)
        # unemployment
        u = sa4.unemployment_rate_now * (price / sa4.price_rel) ** UNEMP_ELASTICITY \
            * np.exp(UNEMP_SD * rng.standard_normal(m))
        u = _weighted_rescale(u, w, sa4.unemployment_rate_now)
        if "unemployment_rate" in g and g.unemployment_rate.notna().any():
            u = np.where(g.unemployment_rate.isna(), u, g.unemployment_rate.to_numpy(float))
        # HPI beta
        beta = sa4.hpi_beta * np.exp(BETA_SD * rng.standard_normal(m))
        beta = _weighted_rescale(beta, w, sa4.hpi_beta)
        g["price_rel"] = np.round(price, 4)
        g["unemployment_rate_now"] = np.round(np.clip(u, 0.5, 30), 2)
        g["hpi_beta"] = np.round(beta, 3)
        g["is_metro"] = int(sa4.is_metro)
        out.append(g)
    res = pd.concat(out, ignore_index=True)

    # maturity (drawn after the loop so the other drivers keep their random draws)
    w_all = res.dwelling_weight.to_numpy(float)
    metro = res.is_metro.to_numpy() == 1
    raw = np.zeros(len(res))
    lp = np.log(res.price_rel.to_numpy(float))
    if metro.sum() > 1:
        raw[metro] = (MATURITY_PRICE * _wz(lp[metro], w_all[metro])
                      - MATURITY_DIST * _wz(res.dist_km.to_numpy(float)[metro], w_all[metro]))
    raw[~metro] = MATURITY_REGIONAL
    raw = raw + MATURITY_NOISE * rng.standard_normal(len(res))
    mat = _wz(raw, w_all)
    mat_src = "maturity=synthetic"
    if "median_age" in res and res.median_age.notna().any():
        age = res.median_age.to_numpy(float)
        ok = ~np.isnan(age)
        mat[ok] = _wz(age[ok], w_all[ok])
        mat_src = "maturity=input(median_age)"
    res["maturity"] = np.round(mat, 3)

    s = list(src)
    s.append("price=input" if "median_price" in res and res.median_price.notna().any() else "price=synthetic")
    s.append("unemployment=input" if "unemployment_rate" in res and res.unemployment_rate.notna().any()
             else "unemployment=synthetic")
    s.append("hpi_beta=synthetic")
    s.append(mat_src)
    res["source"] = ";".join(s)
    return res[COLUMNS].sort_values("sa2_code").reset_index(drop=True)


def main(argv=None):
    from abs_boundaries import load_sa2
    from geo import sa2_points
    ap = argparse.ArgumentParser(description="Build output/sa2_areas.csv from ABS SA2 boundaries.")
    ap.add_argument("--sa2-file", help="local ABS SA2 zip/shapefile (otherwise cached or downloaded)")
    ap.add_argument("--inputs", help="optional CSV of real SA2 data: sa2_code, dwellings, median_price, unemployment_rate")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--out", default=os.path.join(ROOT, "output", "sa2_areas.csv"))
    a = ap.parse_args(argv)
    pts = sa2_points(load_sa2(a.sa2_file))
    inp = pd.read_csv(a.inputs, dtype={"sa2_code": str}) if a.inputs else None
    res = build(pts, a.seed, inp)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    res.to_csv(a.out, index=False)
    print(f"wrote {a.out}: {len(res)} SA2s across {res.sa4_code.nunique()} SA4s ({res.source.iloc[0]})")


if __name__ == "__main__":
    main()
