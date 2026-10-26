"""Pick the Saudi North railway from OSM (inputs/north_osm.json) between the four ends of the
original North PNG, and write north/saudi_north_railway.geojson (shared edges drawn once).
Run from the repo root with  .venv/bin/python."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import networkx as nx
from pyproj import Geod

from route_config import DATA, ROUTES
j = json.loads((DATA / 'inputs/north_osm.json').read_text())
ns = {x['id']: (x['lon'], x['lat']) for x in j['elements'] if x['type'] == 'node'}
geo = Geod(ellps='WGS84')
g = nx.Graph()
for w in j['elements']:
    if w['type'] != 'way':
        continue
    t = w.get('tags', {})
    name = t.get('name', '')
    if any(s in name for s in ('IRR', 'اهواز', 'خرمشهر', 'فرعی', 'شوشتر', 'پل', 'کمربندی')):
        continue  # Iraq / Iran networks inside the bbox
    north = 'الشمال' in name
    penalty = 1 if north else (3 if t.get('service') else 1.5)
    for a, b in zip(w['nodes'], w['nodes'][1:]):
        if a not in ns or b not in ns:
            continue
        length = geo.inv(*ns[a], *ns[b])[2]
        g.add_edge(a, b, length=length, weight=length * penalty, way=w['id'])


def nearest(lon, lat):
    return min(g.nodes, key=lambda n: (ns[n][0] - lon) ** 2 * 0.8 + (ns[n][1] - lat) ** 2)


# Ends of the original North PNG (detail-frame pixels converted back to lon/lat).
anchors = {'Riyadh': (46.772, 24.811), 'Qurayyat': (37.247, 31.412),
           'North branch': (38.993, 31.859), 'Ras Al-Khair': (49.263, 27.488)}
ids = {k: nearest(*p) for k, p in anchors.items()}
for k, v in ids.items():
    print(k, ns[v], round(geo.inv(*anchors[k], *ns[v])[2] / 1000, 2), 'km from anchor')
paths = [nx.shortest_path(g, ids['Riyadh'], ids['Qurayyat'], weight='weight'),
         nx.shortest_path(g, ids['North branch'], ids['Ras Al-Khair'], weight='weight')]
h = nx.Graph()
for p in paths:
    print(round(sum(g[a][b]['length'] for a, b in zip(p, p[1:])) / 1000, 1), 'km')
    for a, b in zip(p, p[1:]):
        h.add_edge(a, b, **g[a][b])
chains, seen = [], set()
for start in h:
    if h.degree(start) == 2:
        continue
    for nxt in h[start]:
        if frozenset((start, nxt)) in seen:
            continue
        p = [start, nxt]
        seen.add(frozenset((start, nxt)))
        while h.degree(p[-1]) == 2:
            n = next(x for x in h[p[-1]] if x != p[-2])
            seen.add(frozenset((p[-1], n)))
            p.append(n)
        chains.append(p)
features = [{'type': 'Feature',
             'properties': {'chain': i, 'osm_way_ids': sorted({h[a][b]['way'] for a, b in zip(p, p[1:])}),
                            'length_km': sum(h[a][b]['length'] for a, b in zip(p, p[1:])) / 1000},
             'geometry': {'type': 'LineString', 'coordinates': [ns[n] for n in p]}} for i, p in enumerate(chains)]
out = {'type': 'FeatureCollection',
       'source': 'OpenStreetMap contributors (ODbL); Overpass railway=rail; ' + j.get('osm3s', {}).get('timestamp_osm_base', ''),
       'features': features}
ROUTES['north'].write_text(json.dumps(out, indent=1))
print('chains', len(chains), 'TOTAL km', round(sum(f['properties']['length_km'] for f in features), 1))
