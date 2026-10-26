"""Resolve paths for route tools from the selected video configuration."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path(os.environ.get('RESOLVE_BRIDGE_CONFIG', ROOT / 'kit/configs/gulf_trains.json')).expanduser()
CFG = json.loads(CONFIG.read_text())
DATA = Path(CFG['data_dir']).expanduser()
MAP_PACKAGE = Path(CFG['map_package']).expanduser()
ROUTES = {line['key']: DATA / line['route_geojson'] for line in CFG['lines']}
