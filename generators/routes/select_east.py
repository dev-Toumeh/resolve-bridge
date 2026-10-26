import json,math
import networkx as nx
from pyproj import Geod
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from route_config import DATA, ROUTES
j=json.loads((DATA / 'inputs/east_osm.json').read_text()); ns={x['id']:(x['lon'],x['lat']) for x in j['elements'] if x['type']=='node'};geo=Geod(ellps='WGS84');g=nx.Graph()
for w in j['elements']:
 if w['type']!='way':continue
 t=w.get('tags',{});name=t.get('name','')
 if 'الشمال' in name or 'الجبيل' in name:continue
 for a,b in zip(w['nodes'],w['nodes'][1:]):
  length=geo.inv(*ns[a],*ns[b])[2];g.add_edge(a,b,length=length,weight=length*(3 if t.get('service') else 1),way=w['id'])
g=g.subgraph(max(nx.connected_components(g),key=len)).copy()
def nearest(lon,lat):return min(g.nodes,key=lambda n:(ns[n][0]-lon)**2*0.82+(ns[n][1]-lat)**2)
anchors={'Riyadh':(46.7545,24.6407),'Dry port':(46.764,24.633),'Haradh':(49.071,24.15),'Hofuf':(49.566,25.38),'Dammam':(50.126,26.410),'Port':(50.185,26.49)}
ids={k:nearest(*p) for k,p in anchors.items()};print({k:(v,ns[v]) for k,v in ids.items()})
ids['Haradh']=353820337  # main freight track at Haradh; avoid the adjacent siding
paths=[]
for name,keys in [('passenger',['Riyadh','Hofuf','Dammam']),('freight',['Dry port','Haradh','Hofuf']),('port',['Dammam','Port'])]:
 p=[]
 for a,b in zip(keys,keys[1:]):
  q=nx.shortest_path(g,ids[a],ids[b],weight='weight');p+=q if not p else q[1:]
 print(name,sum(g[a][b]['length'] for a,b in zip(p,p[1:]))/1000,sorted({g[a][b]['way'] for a,b in zip(p,p[1:])}));paths.append((name,p))
# Union shared edges, then maximal chains, preserving source way attribution.
h=nx.Graph()
for name,p in paths:
 for a,b in zip(p,p[1:]):h.add_edge(a,b,**g[a][b])
chains=[];seen=set()
for start in h:
 if h.degree(start)==2:continue
 for nxt in h[start]:
  if frozenset((start,nxt)) in seen:continue
  p=[start,nxt];seen.add(frozenset((start,nxt)))
  while h.degree(p[-1])==2:
   n=next(x for x in h[p[-1]] if x!=p[-2]);seen.add(frozenset((p[-1],n)));p.append(n)
  chains.append(p)
features=[]
for i,p in enumerate(chains):
 features.append({'type':'Feature','properties':{'chain':i,'osm_way_ids':sorted({h[a][b]['way'] for a,b in zip(p,p[1:])}),'length_km':sum(h[a][b]['length'] for a,b in zip(p,p[1:]))/1000},'geometry':{'type':'LineString','coordinates':[ns[n] for n in p]}})
result={'type':'FeatureCollection','source':'OpenStreetMap contributors; Overpass railway=rail; 2026-10-24','features':features}
ROUTES['east'].write_text(json.dumps(result,indent=2));print('TOTAL',sum(f['properties']['length_km'] for f in features))
