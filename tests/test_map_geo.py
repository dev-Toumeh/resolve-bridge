"""Reference coordinates from military_build.py's geo and plate constants."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kit"))
from map_geo import geo


@pytest.mark.parametrize("lon,lat,expected", [
    (-74.006, 40.7128, (0.5236666666661428, 0.02227165271202509)),
    (-77.036, 38.907, (0.4515238095233578, -0.033704664884407036)),
])
def test_geo_matches_military(lon, lat, expected):
    assert geo(lon, lat) == pytest.approx(expected, abs=1e-12)
