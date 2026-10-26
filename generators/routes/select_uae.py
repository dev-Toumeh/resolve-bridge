#!/usr/bin/env python3
"""Fetch UAE railway=rail ways and select the Etihad main line by shortest paths.
Run from the project root with  .venv/bin/python.
"""
import json
import math
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import requests
import networkx as nx
from pyproj import Geod

from route_config import DATA, MAP_PACKAGE
CACHE = DATA / 'inputs/uae_osm.json'
OUT = DATA / 'uae/uae_etihad_railway.geojson'
BBOX = (22.5, 51.4, 26.2, 56.5)
QUERY = f'[out:json][timeout:180];way[railway=rail]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});out body;>;out skel qt;'
ENDPOINTS = ['https://overpass-api.de/api/interpreter', 'https://overpass.kumi.systems/api/interpreter', 'https://overpass.private.coffee/api/interpreter']
UA = 'GulfTrainsMapProject/1.0 (OSM railway map artwork; local research)'
# The UAE border from the map package (a hand-drawn outline cut out the whole
# western line, which runs south of latitude 24 via Habshan), widened ~3 km so
# track along the Saudi border at Al-Ghuwaifat stays in.
from shapely.geometry import Point, shape
UAE = shape(json.loads((MAP_PACKAGE / 'data/geometry_ARE.geojson').read_text())['geometry']).buffer(0.03)

def inside(lon, lat):
    return UAE.contains(Point(lon, lat))

def fetch():
    if CACHE.exists():
        try:
            d = json.loads(CACHE.read_text())
            if d.get('elements'):
                return d
        except Exception:
            pass
    errors=[]
    for url in ENDPOINTS:
        try:
            r=requests.get(url, params={'data':QUERY}, headers={'User-Agent':UA}, timeout=220)
            r.raise_for_status(); d=r.json()
            if not d.get('elements'): raise ValueError('empty Overpass response')
            CACHE.write_text(json.dumps(d)); return d
        except Exception as e: errors.append(f'{url}: {e}')
    raise RuntimeError('Overpass fetch failed: '+'; '.join(errors))

def main():
    d=fetch(); ns={e['id']:(e['lon'],e['lat']) for e in d['elements'] if e['type']=='node'}
    ways=[w for w in d['elements'] if w['type']=='way' and w.get('tags',{}).get('railway')=='rail']
    geod=Geod(ellps='WGS84'); g=nx.Graph(); way_nodes={}
    for w in ways:
        ids=[n for n in w.get('nodes',[]) if n in ns]
        way_nodes[w['id']]=ids
        for a,b in zip(ids,ids[1:]):
            if not (inside(*ns[a]) and inside(*ns[b])): continue
            length=geod.inv(*ns[a],*ns[b])[2]
            # Omit explicitly tagged yard/service track; favor named Etihad line.
            tags=w.get('tags',{})
            if tags.get('service') or tags.get('usage')=='military': continue
            penalty=0.85 if 'Etihad' in tags.get('name','') else 1.0
            g.add_edge(a,b,length=length,weight=length*penalty,way=w['id'])
    if not g: raise RuntimeError('No UAE railway=rail graph after geographic filtering')
    # Snap anchors to the main network only: bits of siding near Abu Dhabi and
    # Dubai are separate pieces with no path to the rest.
    main_net = max(nx.connected_components(g), key=len)
    def nearest(lon,lat):
        return min(main_net,key=lambda n:(ns[n][0]-lon)**2*0.8+(ns[n][1]-lat)**2)
    anchors={'Al-Ghuwaifat':(51.6,24.1),'Ruwais':(52.73,24.08),'Abu Dhabi':(54.37,24.45),'Dubai':(55.27,25.20),'Fujairah':(56.33,25.13)}
    ids={k:nearest(*v) for k,v in anchors.items()}
    for k,n in ids.items(): print(k,ns[n])
    route=[]
    names=list(anchors)
    for a,b in zip(names,names[1:]):
        p=nx.shortest_path(g,ids[a],ids[b],weight='weight')
        route.extend(p if not route else p[1:])
    used=[]
    for a,b in zip(route,route[1:]):
        wid=g[a][b]['way']
        if not used or used[-1]!=wid: used.append(wid)
    length=sum(geod.inv(*ns[a],*ns[b])[2] for a,b in zip(route,route[1:]))/1000
    feature={'type':'Feature','properties':{'osm_way_ids':used,'length_km':length},'geometry':{'type':'LineString','coordinates':[ns[n] for n in route]}}
    out={'type':'FeatureCollection','source':'OpenStreetMap contributors (ODbL); Overpass API; '+d.get('osm3s',{}).get('timestamp_osm_base',''),'features':[feature]}
    OUT.write_text(json.dumps(out,indent=2)); print('ways',len(used),'length_km',round(length,2),'points',len(route))
if __name__=='__main__': main()
