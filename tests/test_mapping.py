"""Tests for the mapping module.

They use a small made-up grid of square "SA2s" (test fixture only, not ABS
geography) so they run offline and fast. Real maps need the ABS download.
"""
import os
import sqlite3
import subprocess
import sys

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "mapping"))
import abs_boundaries  # noqa: E402
import assign_sa2  # noqa: E402
import choropleth  # noqa: E402


def fake_abs_sa2():
    """Mimics the ABS shapefile columns: 3 SA2s per SA4 401-407, plus junk rows."""
    rows = []
    for i, sa4 in enumerate(range(401, 408)):
        for j in range(3):
            x, y = 138.0 + i * 0.2, -35.0 + j * 0.2
            rows.append({"SA2_CODE21": f"{sa4}0{j}1001", "SA2_NAME21": f"Area {sa4}-{j}",
                         "SA4_CODE21": str(sa4), "SA4_NAME21": f"SA4 {sa4}", "STE_CODE21": "4",
                         "geometry": box(x, y, x + 0.2, y + 0.2)})
    rows.append({"SA2_CODE21": "497979799", "SA2_NAME21": "Migratory - Offshore - Shipping (SA)",
                 "SA4_CODE21": "497", "SA4_NAME21": "Migratory", "STE_CODE21": "4", "geometry": None})
    rows.append({"SA2_CODE21": "101021007", "SA2_NAME21": "Elsewhere NSW", "SA4_CODE21": "101",
                 "SA4_NAME21": "NSW", "STE_CODE21": "1", "geometry": box(150, -33, 150.1, -32.9)})
    return gpd.GeoDataFrame(rows, crs="EPSG:7844")


@pytest.fixture
def sa2_file(tmp_path):
    p = tmp_path / "fake_sa2.gpkg"
    fake_abs_sa2().to_file(p, driver="GPKG")
    return str(p)


@pytest.fixture
def db(tmp_path):
    out = tmp_path / "out"
    subprocess.run([sys.executable, os.path.join(ROOT, "data_generation", "generate_sa_mortgages.py"),
                    "--n", "3000", "--out", str(out)], check=True, capture_output=True)
    return str(out / "sa_mortgages.sqlite")


def test_normalise_keeps_sa_only_and_drops_empty_geometry():
    g = abs_boundaries.normalise_sa2(fake_abs_sa2())
    assert len(g) == 21
    assert set(g.state_code) == {"4"}
    assert list(g.columns[:4]) == ["sa2_code", "sa2_name", "sa4_code", "sa4_name"]


def test_assignment_stays_inside_sa4_and_is_reproducible():
    sa2 = assign_sa2.sa2_points(abs_boundaries.normalise_sa2(fake_abs_sa2()))
    props = pd.DataFrame({"property_id": [f"P{i:05d}" for i in range(700)],
                          "region_code": [401 + i % 7 for i in range(700)]})
    a = assign_sa2.assign(props, sa2, seed=1)
    b = assign_sa2.assign(props.sample(frac=1, random_state=0), sa2, seed=1)
    pd.testing.assert_frame_equal(a, b)
    merged = a.merge(props, on="property_id")
    assert (merged.sa4_code == merged.region_code).all()
    # interior point falls inside its square
    assert a.sa2_lat.between(-35.0, -34.4).all() and a.sa2_lon.between(138.0, 139.4).all()


def test_weights_send_all_loans_to_the_weighted_sa2():
    sa2 = assign_sa2.sa2_points(abs_boundaries.normalise_sa2(fake_abs_sa2()))
    props = pd.DataFrame({"property_id": ["P1", "P2", "P3"], "region_code": [401, 401, 401]})
    w = pd.Series({"401001001": 1.0})
    a = assign_sa2.assign(props, sa2, seed=1, weights=w)
    assert set(a.sa2_code) == {"401001001"}


def test_end_to_end_tables_and_maps(db, sa2_file, tmp_path, monkeypatch):
    monkeypatch.setattr(abs_boundaries, "DEFAULT_CACHE", str(tmp_path / "cache"))
    assign_sa2.main(["--db", db, "--sa2-file", sa2_file])
    con = sqlite3.connect(db)
    n_props = con.execute("select count(*) from properties").fetchone()[0]
    n_geo = con.execute("select count(*) from v_loan_book_geo").fetchone()[0]
    con.close()
    assert n_props == n_geo == 3000
    out = tmp_path / "maps"
    choropleth.main(["--db", db, "--sa2-file", sa2_file, "--out-dir", str(out)])
    assert (out / "lvr80_by_sa2.png").exists() and not (out / "lvr80_by_sa4.png").exists()
    choropleth.main(["--db", db, "--sa2-file", sa2_file, "--out-dir", str(out), "--level", "both"])
    assert (out / "lvr80_by_sa4.png").stat().st_size > 10_000
    assert (out / "lvr80_by_sa2.png").stat().st_size > 10_000
