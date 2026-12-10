"""Download and load ABS Statistical Area 2 (SA2) boundaries for South Australia.

Why SA2?
  The ABS Australian Statistical Geography Standard (ASGS) nests areas:
  mesh block -> SA1 -> SA2 -> SA3 -> SA4 -> state. SA2s are the ABS's
  "suburb-sized" unit (typically 3,000-25,000 people) and every SA2 sits
  inside exactly one SA4. Our loan book already uses SA4 codes 401-407, so
  SA2 gives us suburb-level maps without breaking the existing regions.
  SA4 polygons are built by dissolving SA2s, so only one download is needed.

Source (public, CC BY 4.0, ABS ASGS Edition 3, 2021 boundaries, GDA2020):
  https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3/jul2021-jun2026/access-and-downloads/digital-boundary-files
  File: SA2_2021_AUST_SHP_GDA2020.zip (~50 MB, whole of Australia).

If the download is blocked (for example on a locked-down network), download
the zip in a browser and pass its path with --sa2-file.
"""
from __future__ import annotations

import argparse
import os
import re
import urllib.request

import geopandas as gpd

SA_STATE_CODE = "4"
SA2_ZIP_URL = (
    "https://www.abs.gov.au/statistics/standards/"
    "australian-statistical-geography-standard-asgs-edition-3/jul2021-jun2026/"
    "access-and-downloads/digital-boundary-files/SA2_2021_AUST_SHP_GDA2020.zip"
)
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CACHE = os.path.join(REPO_ROOT, "data", "abs")
SA_SA2_GPKG = "sa2_2021_sa.gpkg"   # SA-only cut, small enough to reuse quickly

# Equal-area projection for Australia: use it for areas and interior points.
ALBERS = "EPSG:3577"
WGS84 = "EPSG:4326"


def download_sa2_zip(cache_dir: str, url: str = SA2_ZIP_URL) -> str:
    os.makedirs(cache_dir, exist_ok=True)
    dest = os.path.join(cache_dir, os.path.basename(url))
    if not os.path.exists(dest):
        print(f"downloading {url}")
        urllib.request.urlretrieve(url, dest)
    return dest


def _pick(columns, pattern):
    hits = [c for c in columns if re.search(pattern, c, re.IGNORECASE)]
    if not hits:
        raise KeyError(f"no column matching {pattern!r} in {list(columns)}")
    return hits[0]


def normalise_sa2(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Rename ABS columns (SA2_CODE21, SA2_NAME21, ...) to stable names and keep SA only.

    ABS column names change between editions (SA2_CODE16, SA2_CODE21, sa2_code_2021),
    so match by pattern instead of hard-coding one edition.
    """
    cols = gdf.columns
    out = gpd.GeoDataFrame({
        "sa2_code": gdf[_pick(cols, r"^sa2_?code")].astype(str),
        "sa2_name": gdf[_pick(cols, r"^sa2_?name")].astype(str),
        "sa4_code": gdf[_pick(cols, r"^sa4_?code")].astype(str),
        "sa4_name": gdf[_pick(cols, r"^sa4_?name")].astype(str),
        "state_code": gdf[_pick(cols, r"^(ste|state)_?code")].astype(str),
    }, geometry=gdf.geometry, crs=gdf.crs)
    out = out[out.state_code == SA_STATE_CODE]
    # ABS includes non-spatial rows ("Migratory - Offshore - Shipping", "No usual address")
    # with empty geometry. They can never hold a property, so drop them.
    out = out[out.geometry.notna() & ~out.geometry.is_empty]
    return out.sort_values("sa2_code").reset_index(drop=True)


def load_sa2(sa2_file: str | None = None, cache_dir: str | None = None) -> gpd.GeoDataFrame:
    """Return SA's SA2 polygons with columns sa2_code, sa2_name, sa4_code, sa4_name, geometry.

    Order of preference: cached SA-only GeoPackage, an explicit file, then download.
    """
    cache_dir = cache_dir or DEFAULT_CACHE
    cached = os.path.join(cache_dir, SA_SA2_GPKG)
    if sa2_file is None and os.path.exists(cached):
        return gpd.read_file(cached)
    src = sa2_file or download_sa2_zip(cache_dir)
    gdf = normalise_sa2(gpd.read_file(src))
    os.makedirs(cache_dir, exist_ok=True)
    gdf.to_file(cached, driver="GPKG")
    return gdf


def sa4_from_sa2(sa2: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Dissolve SA2s into SA4s. Valid because the ASGS nests SA2s exactly inside SA4s."""
    return sa2.dissolve(by=["sa4_code", "sa4_name"], as_index=False)[["sa4_code", "sa4_name", "geometry"]]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Download ABS SA2 boundaries and cache the SA cut.")
    ap.add_argument("--sa2-file", help="local copy of the ABS SA2 zip or shapefile")
    ap.add_argument("--cache-dir", default=DEFAULT_CACHE)
    a = ap.parse_args()
    g = load_sa2(a.sa2_file, a.cache_dir)
    print(f"{len(g)} SA2s in South Australia, {g.sa4_code.nunique()} SA4s -> {a.cache_dir}/{SA_SA2_GPKG}")
