"""Convert lon/lat to map-plane world coordinates, with Y up.

The legacy constants fit the china sv usa Military/Money world-plate scene.
Use for_package() with other Map Asset Prep packages.
"""
import json
import math
from pathlib import Path

R = 6378137.0
DETAIL_BBOX = {
    "minx": -15139450.747885207,
    "miny": 2361253.73665452,
    "maxx": -6233891.484423319,
    "maxy": 7370630.822351832,
}
DETAIL_SCALE = 1.90476190476
K = DETAIL_SCALE / (DETAIL_BBOX["maxx"] - DETAIL_BBOX["minx"])
CENTER = (
    (DETAIL_BBOX["minx"] + DETAIL_BBOX["maxx"]) / 2,
    (DETAIL_BBOX["miny"] + DETAIL_BBOX["maxy"]) / 2,
)


def _mercator(lon, lat):
    mx = math.radians(lon) * R
    my = R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    return mx, my


def geo(lon, lat):
    """Return (world X, world Y) for longitude/latitude in degrees."""
    mx, my = _mercator(lon, lat)
    return (mx - CENTER[0]) * K, (my - CENTER[1]) * K


def for_package(package_dir, detail_scale):
    """Return (geo, K) for a centered detail plane at the given world width."""
    metadata = Path(package_dir) / "json" / "metadata.json"
    bbox = json.loads(metadata.read_text(encoding="utf-8"))["detail"]["bbox_mercator"]
    min_x, min_y, max_x, max_y = (bbox[key] for key in ("minx", "miny", "maxx", "maxy"))
    center_x = (min_x + max_x) / 2
    center_y = (min_y + max_y) / 2
    scale = detail_scale / (max_x - min_x)

    def package_geo(lon, lat):
        mx, my = _mercator(lon, lat)
        return (mx - center_x) * scale, (my - center_y) * scale

    return package_geo, scale
