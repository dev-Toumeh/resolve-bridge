"""Lon/lat to XY for the china sv usa Military/Money world-plate scene.

Fits the app's money_usa_center detail plate (scene_v001_3d.comp), with
money_world_full placed in that scene's coordinates; not gulf_trains' Scale-2
plate or arbitrary app exports. Constants match military_build.py's metadata
and Map_3D_Detail scale. Coordinates are Mercator world units, with Y up.
"""
import math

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


def geo(lon, lat):
    """Return (world X, world Y) for longitude/latitude in degrees."""
    mx = math.radians(lon) * R
    my = R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    return (mx - CENTER[0]) * K, (my - CENTER[1]) * K
