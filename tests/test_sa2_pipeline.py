"""Tests for the SA2 build, the SA2-based generator and the maps.

They use a small made-up grid of square "SA2s" (test fixture only, not ABS
geography) so they run offline and fast. Real maps need the ABS download.
"""
import os
import sqlite3
import subprocess
import sys

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "mapping"))
sys.path.insert(0, os.path.join(ROOT, "data_generation"))
import abs_boundaries  # noqa: E402
import geo  # noqa: E402
import build_sa2_areas  # noqa: E402
import choropleth  # noqa: E402
from generate_sa_mortgages import REGIONS  # noqa: E402


def fake_abs_sa2():
    """Mimics the ABS shapefile columns: 3 SA2s per SA4 401-407, plus junk rows."""
    rows = []
    for i, sa4 in enumerate(range(401, 408)):
        for j in range(6):
            x, y = 138.3 + i * 0.1, -35.2 + j * 0.1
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
def points():
    return geo.sa2_points(abs_boundaries.normalise_sa2(fake_abs_sa2()))


@pytest.fixture
def areas_csv(points, tmp_path):
    p = tmp_path / "sa2_areas.csv"
    build_sa2_areas.build(points).to_csv(p, index=False)
    return str(p)


@pytest.fixture
def db(tmp_path, areas_csv):
    out = tmp_path / "out"
    subprocess.run([sys.executable, os.path.join(ROOT, "data_generation", "generate_sa_mortgages.py"),
                    "--n", "3000", "--out", str(out), "--sa2-areas", areas_csv], check=True, capture_output=True)
    return str(out / "sa_mortgages.sqlite")


def test_normalise_keeps_sa_only_and_drops_empty_geometry():
    g = abs_boundaries.normalise_sa2(fake_abs_sa2())
    assert len(g) == 42
    assert set(g.state_code) == {"4"}
    assert list(g.columns[:4]) == ["sa2_code", "sa2_name", "sa4_code", "sa4_name"]


def test_sa2_drivers_average_back_to_sa4_calibration(points):
    a = build_sa2_areas.build(points)
    assert len(a) == 42 and a.sa2_code.is_unique
    for r in REGIONS.itertuples():
        g = a[a.sa4_code == r.region_code]
        w = g.dwelling_weight
        assert abs((g.price_rel * w).sum() / w.sum() - r.price_rel) < 1e-3
        assert abs((g.hpi_beta * w).sum() / w.sum() - r.hpi_beta) < 1e-2
        assert abs((g.unemployment_rate_now * w).sum() / w.sum() - r.unemployment_rate_now) < 1e-2
        assert g.price_rel.std() > 0  # SA2s genuinely differ
    w = a.dwelling_weight
    assert abs((a.maturity * w).sum() / w.sum()) < 1e-2  # standardised: mean 0
    pd.testing.assert_frame_equal(a, build_sa2_areas.build(points.sample(frac=1, random_state=3)))


def test_real_inputs_override_synthetic(points):
    code = points.sa2_code.iloc[0]
    inp = pd.DataFrame({"sa2_code": [code], "unemployment_rate": [12.5], "dwellings": [500]})
    a = build_sa2_areas.build(points, inputs=inp)
    assert a.set_index("sa2_code").loc[code, "unemployment_rate_now"] == 12.5
    assert "unemployment=input" in a.source.iloc[0] and "dwellings=input" in a.source.iloc[0]


def test_every_loan_has_an_sa2_inside_its_sa4(db):
    con = sqlite3.connect(db)
    v = pd.read_sql("select sa2_code, region_code, sa2_lat from v_loan_book", con)
    areas = pd.read_sql("select sa2_code, sa4_code from sa2_areas", con)
    paths = pd.read_sql("select count(*) n from scenario_sa2_paths", con).n[0]
    con.close()
    assert len(v) == 3000 and v.sa2_code.notna().all() and v.sa2_lat.notna().all()
    m = v.merge(areas, on="sa2_code")
    assert (m.sa4_code == m.region_code).all()
    assert paths == 7 * 12 * len(areas)


def test_validate_and_maps_run(db, sa2_file, tmp_path, monkeypatch):
    rep = tmp_path / "report.md"
    subprocess.run([sys.executable, os.path.join(ROOT, "data_generation", "validate.py"), db, str(rep)],
                   check=True, capture_output=True)
    assert "## SA2 geography" in rep.read_text()
    monkeypatch.setattr(abs_boundaries, "DEFAULT_CACHE", str(tmp_path / "cache"))
    out = tmp_path / "maps"
    choropleth.main(["--db", db, "--sa2-file", sa2_file, "--out-dir", str(out)])
    for m in choropleth.METRICS:
        assert (out / f"{m}_by_sa2.png").stat().st_size > 10_000
    assert not (out / "lvr80_by_sa4.png").exists()
    choropleth.main(["--db", db, "--sa2-file", sa2_file, "--out-dir", str(out), "--level", "sa4",
                     "--metric", "lvr80"])
    assert (out / "lvr80_by_sa4.png").stat().st_size > 10_000


def test_quantile_bins_follow_the_data_not_zero():
    v = pd.Series([0.21, 0.22, 0.24, 0.25, 0.27, 0.29, 0.30])
    edges = choropleth.quantile_bins(v)
    assert edges[0] == 0.21 and edges[-1] == 0.30 and len(edges) == 6


def test_signal_share_separates_real_pattern_from_noise():
    rng = np.random.default_rng(0)
    n = 6000
    sa2 = np.repeat([f"S{i}" for i in range(30)], n // 30)
    noise = pd.DataFrame({"sa2_code": sa2, "balance": 1.0, "lvr80": (rng.random(n) < 0.25).astype(float)})
    real = noise.assign(lvr80=(rng.random(n) < np.repeat(np.linspace(0.05, 0.5, 30), n // 30)).astype(float))
    assert choropleth.signal_share(noise, "lvr80") < 0.3
    assert choropleth.signal_share(real, "lvr80") > 0.8


def test_young_suburbs_get_younger_higher_lvr_borrowers(db):
    con = sqlite3.connect(db)
    v = pd.read_sql("select v.primary_age, v.first_home_buyer, v.current_lvr, s.maturity "
                    "from v_loan_book v join sa2_areas s using (sa2_code)", con)
    con.close()
    young, old = v[v.maturity < -0.5], v[v.maturity > 0.5]
    assert young.primary_age.mean() < old.primary_age.mean() - 3
    assert young.first_home_buyer.mean() > old.first_home_buyer.mean()
    assert young.current_lvr.mean() > old.current_lvr.mean()
