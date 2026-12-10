"""Small geometry helpers shared by the data build and the maps."""
from __future__ import annotations

import pandas as pd

from abs_boundaries import ALBERS, WGS84


def sa2_points(sa2) -> pd.DataFrame:
    """One row per SA2 with an interior point in lat/lon.

    Interior point, not centroid: the centroid of a coastal or crescent-shaped
    SA2 can fall in the sea or a neighbouring area. `representative_point()`
    is guaranteed to lie inside the polygon.
    """
    pts = sa2.to_crs(ALBERS).representative_point().to_crs(WGS84)
    return pd.DataFrame({
        "sa2_code": sa2.sa2_code.astype(str).values, "sa2_name": sa2.sa2_name.values,
        "sa4_code": sa2.sa4_code.astype(int).values,
        "sa2_lat": pts.y.round(5).values, "sa2_lon": pts.x.round(5).values,
    })
