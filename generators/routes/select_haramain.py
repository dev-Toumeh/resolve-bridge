"""Pick the Haramain high-speed main line (Makkah - Jeddah - KAEC - Madinah) from OSM
(inputs/haramain_osm.json) and write haramain/saudi_haramain_railway.geojson.
The Jeddah airport branch and depot sidings are left out. Run from the repo root
with  .venv/bin/python."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import networkx as nx
from pyproj import Geod

from route_config import DATA, ROUTES
j = json.loads((DATA / 'inputs/haramain_osm.json').read_text())
ns = {x['id']: (x['lon'], x['lat']) for x in j['elements'] if x['type'] == 'node'}
geo = Geod(ellps='WGS84')
g = nx.Graph()
for w in j['elements']:
    if w['type'] != 'way':
        continue
    t = w.get('tags', {})
    name = t.get('name', '')
    if 'Airport' in name:
        continue
    if not ('الحرمين' in name or 'Haramain' in name or t.get('highspeed') == 'yes'):
        continue
    penalty = 3 if t.get('service') else 1
    for a, b in zip(w['nodes'], w['nodes'][1:]):
        if a in ns and b in ns:
            length = geo.inv(*ns[a], *ns[b])[2]
            g.add_edge(a, b, length=length, weight=length * penalty, way=w['id'])
g = g.subgraph(max(nx.connected_components(g), key=len)).copy()


def nearest(lon, lat):
    return min(g.nodes, key=lambda n: (ns[n][0] - lon) ** 2 * 0.87 + (ns[n][1] - lat) ** 2)


# Station areas: Makkah (Al-Rusaifah), Jeddah Al-Sulaymaniyah, KAEC, Madinah.
stops = {'Makkah': (39.790, 21.386), 'Jeddah': (39.215, 21.513), 'KAEC': (39.130, 22.400),
         'Madinah': (39.553, 24.553)}
ids = {k: nearest(*p) for k, p in stops.items()}
for k, v in ids.items():
    print(k, ns[v], round(geo.inv(*stops[k], *ns[v])[2] / 1000, 2), 'km from station')
path = []
for a, b in zip(list(stops), list(stops)[1:]):
    q = nx.shortest_path(g, ids[a], ids[b], weight='weight')
    path += q if not path else q[1:]
km = sum(g[a][b]['length'] for a, b in zip(path, path[1:])) / 1000
feature = {'type': 'Feature',
           'properties': {'osm_way_ids': sorted({g[a][b]['way'] for a, b in zip(path, path[1:])}), 'length_km': km},
           'geometry': {'type': 'LineString', 'coordinates': [ns[n] for n in path]}}
out = {'type': 'FeatureCollection',
       'source': 'OpenStreetMap contributors (ODbL); Overpass railway=rail; ' + j.get('osm3s', {}).get('timestamp_osm_base', ''),
       'features': [feature]}
ROUTES['haramain'].write_text(json.dumps(out, indent=1))
print('length km', round(km, 1))
