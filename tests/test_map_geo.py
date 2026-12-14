"""Reference coordinates for the Military plate and the Esri test package."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kit"))
from map_geo import for_package, geo


@pytest.mark.parametrize("lon,lat,expected", [
    (-74.006, 40.7128, (0.5236666666661428, 0.02227165271202509)),
    (-77.036, 38.907, (0.4515238095233578, -0.033704664884407036)),
])
def test_geo_matches_military(lon, lat, expected):
    assert geo(lon, lat) == pytest.approx(expected, abs=1e-12)


def test_for_package_maps_the_esri_detail_plate(tmp_path):
    # From skill_tests_env/json/metadata.json. The export is untracked.
    bbox = {
        "minx": -1025858.4167119372,
        "miny": 1332616.0961000398,
        "maxx": 9040861.753827633,
        "maxy": 6995146.192028549,
    }
    metadata_dir = tmp_path / "json"
    metadata_dir.mkdir()
    (metadata_dir / "metadata.json").write_text(
        json.dumps({"detail": {"bbox_mercator": bbox}}), encoding="utf-8"
    )

    detail_scale = 1.33333333333
    package_geo, scale = for_package(tmp_path, detail_scale)
    assert scale == pytest.approx(detail_scale / (bbox["maxx"] - bbox["minx"]), rel=1e-12, abs=0)
    half_height = (bbox["maxy"] - bbox["miny"]) * scale / 2
    for lon, lat in [(-3.7, 40.4), (46.7, 24.7)]:
        x, y = package_geo(lon, lat)
        assert abs(x) < detail_scale / 2
        assert abs(y) < half_height

    for lon, lat, corner in [
        (-9.215442950749862, 53.065626001414294, (-detail_scale / 2, half_height)),
        (81.21544295074986, 11.884935349029664, (detail_scale / 2, -half_height)),
    ]:
        assert package_geo(lon, lat) == pytest.approx(corner, abs=1e-12)
