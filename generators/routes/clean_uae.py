#!/usr/bin/env python3
"""Apply the established Saudi track cleanup to the Etihad route."""
import importlib.util, json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
ROOT=Path(__file__).resolve().parents[2]
module_path=ROOT/'generators/smooth_paths.py'
from route_config import DATA
spec=importlib.util.spec_from_file_location('smooth_paths',module_path)
sp=importlib.util.module_from_spec(spec); spec.loader.exec_module(sp)
src=Path(__file__).resolve().parent/'uae_etihad_railway.geojson'
paths=sp.clean('uae',src)
out=DATA/'tracks/uae_paths.json'
out.write_text(json.dumps({'line':'uae','source':str(src.relative_to(ROOT)),'units':'satellite_detail px','paths':[[[round(float(x),4),round(float(y),4)] for x,y in p] for p in paths]}))
sp.preview('uae',paths,Path(__file__).resolve().parent/'uae_preview.png')
print('paths',len(paths),'points',[len(p) for p in paths])
