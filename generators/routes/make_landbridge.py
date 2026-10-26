"""Schematic Saudi Landbridge (planned; no published track geometry, none in OSM as of
2026-10-25): a great-circle route Riyadh -> Jeddah, cut into dashes so it reads as a
planned line. Writes landbridge/saudi_landbridge_dashed.geojson.
Run from the repo root with  .venv/bin/python."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pyproj import Geod

DASH_KM, GAP_KM = 22, 12
riyadh, jeddah = (46.72, 24.69), (39.19, 21.54)
geo = Geod(ellps='WGS84')
total = geo.inv(*riyadh, *jeddah)[2] / 1000
step = 1.0  # km between points
pts = [riyadh] + geo.npts(*riyadh, *jeddah, int(total / step)) + [jeddah]
features, i, pos = [], 0, 0.0
while i < len(pts) - 1:
    dash = [pts[i]]
    while i < len(pts) - 1 and len(dash) * step < DASH_KM:
        i += 1
        dash.append(pts[i])
    features.append({'type': 'Feature', 'properties': {'dash': len(features)},
                     'geometry': {'type': 'LineString', 'coordinates': dash}})
    i += int(GAP_KM / step)
out = {'type': 'FeatureCollection',
       'source': 'Schematic: great circle Riyadh-Jeddah (planned Landbridge; no official geometry)',
       'features': features}
from route_config import DATA
(DATA / 'landbridge/saudi_landbridge_dashed.geojson').write_text(json.dumps(out))
print(round(total), 'km straight;', len(features), 'dashes')
