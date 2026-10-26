#!/usr/bin/env python3
"""Build Fusion map overlays from one JSON video configuration."""
import argparse, importlib.util, json, sys, re
from pathlib import Path
from uae_native import build_country

KIT = Path(__file__).resolve().parent
ROOT = KIT.parent
sys.path.insert(0, str(ROOT / 'generators'))
DEFAULTS = KIT / 'templates'
TRACKS = None

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod

def build(config_path, out):
    cfg = json.loads(config_path.read_text(encoding='utf-8'))
    data_dir = Path(cfg['data_dir']).expanduser().resolve()
    map_package = Path(cfg['map_package']).expanduser().resolve()
    global TRACKS
    TRACKS = data_dir / 'tracks'
    out.mkdir(parents=True, exist_ok=True)
    # Clean route GeoJSON into per-build path JSON using the configured map and cleanup values.
    smooth = load('kit_smooth_paths', ROOT / 'generators/smooth_paths.py')
    smooth.MAP_PACKAGE = map_package
    primary_lines = [x for x in cfg['lines'] if x.get('country', 'SAU') == 'SAU']
    smooth.LINES = {x['key']: data_dir / x['route_geojson'] for x in primary_lines}
    for field, attr in {'km_per_px':'KM_PER_PX','step_px':'STEP_PX','spur_km':'SPUR_KM','loop_touch_px':'LOOP_TOUCH_PX','loop_min_px':'LOOP_MIN_PX','loop_max_px':'LOOP_MAX_PX','sigma_px':'SIGMA_PX','hook_max_px':'HOOK_MAX_PX','end_straight_px':'END_STRAIGHT_PX','snap_px':'SNAP_PX','rmin_px':'RMIN_PX','max_turn_deg':'MAX_TURN_DEG','max_shift_px':'MAX_SHIFT_PX'}.items():
        if field in cfg.get('cleanup', {}): setattr(smooth, attr, cfg['cleanup'][field])
    for key, route_path in smooth.LINES.items():
        paths = smooth.clean(key, route_path)
        payload = {'line':key,'source':route_path.relative_to(data_dir).as_posix(),'units':'satellite_detail px','paths':[[[round(float(x),4),round(float(y),4)] for x,y in path] for path in paths]}
        (out / f'{key}_paths.json').write_text(json.dumps(payload), encoding='utf-8')
    # Generator templates preserve the established Fusion geometry and key formatting.
    tracks = load('kit_mktracks', DEFAULTS / 'mktracks.py')
    tracks.HERE, tracks.TRACKS = out, out
    tracks.LINES = [(x['name'], x['key'], tuple(x['colour'])) for x in primary_lines]
    tracks.REVEAL = {x['name']: tuple(x['reveal']) for x in primary_lines}
    tracks.RENDER_W, tracks.RENDER_H = cfg['frame_size']
    tracks.DETAIL_W, tracks.DETAIL_H = cfg['frame_size']
    tracks.main = _with_argv(tracks.main, ['--w-screen', str(cfg['camera_scale']['track_W_screen_px']),
      '--screen-per-detail', str(cfg['camera_scale']['screen_px_per_detail_px']), '--z', str(cfg['camera_scale'].get('z', .00106)), '--out', str(out/'tracks.setting')])
    tracks.main()
    # Other countries get independent crops/scales and names, never SAU tools.
    for country in dict.fromkeys(x.get('country', 'SAU') for x in cfg['lines']):
        if country != 'SAU':
            build_country(cfg, country, [x for x in cfg['lines'] if x.get('country','SAU') == country],
                          out, load, _with_argv)

    city_path = DEFAULTS / 'mkcity.py'
    city_src = city_path.read_text(encoding='utf-8')
    city_src = city_src.replace('leader = np.hypot(ex, ey) > 90', "leader = bool(CONFIG_CITY.get('leader', np.hypot(ex, ey) > 90))")
    city_src = city_src.replace('CharacterOffset = Input {{ Value = {{ 0, 0.01 }}, }},', "{('CharacterOffset = Input {{ Value = {{ 0, 0.01 }}, }},' if CONFIG_CITY.get('character_offset') is not None else '')}")
    city_spec = importlib.util.spec_from_loader('kit_mkcity', loader=None)
    city = importlib.util.module_from_spec(city_spec); city.__dict__['__file__'] = str(city_path); exec(compile(city_src,str(city_path),'exec'),city.__dict__)
    city.HERE, city.TRACKS = out, out
    city.MAP = map_package / 'json/metadata.json'
    # city filenames are also the train/camera station anchors.
    city_main = city.main
    for item in cfg['cities']:
        if item.get('country', 'SAU') != 'SAU':
            continue  # cloned live-native cities were built in build_country
        plc = item['placement']
        argv = [item['name'], item['arabic'], '--line', item['line'], '--lonlat', *map(str,item['lonlat']), '--pop', str(item['pop'])]
        if 'offset' in plc: argv += ['--offset', *map(str,plc['offset'])]
        else: argv += ['--side',str(plc['side']),'--gap',str(plc['gap'])]
        if 'box' in item: argv += ['--box', *map(str,item['box'])]
        city.CONFIG_CITY = item
        _with_argv(city_main, argv)()
        setting_path = out / f"city_{item['name'].lower()}.setting"
        setting_path.write_text(re.sub(r'^[ \t]*\n', '', setting_path.read_text(encoding='utf-8'), flags=re.M), encoding='utf-8')
        report = out / f"city_{item['name'].lower()}.json"
        if 'station_snap_error_px' in item:
            data = json.loads(report.read_text()); data['off_by_px'] = item['station_snap_error_px']; report.write_text(json.dumps(data, indent=1))

    train = load('kit_mktrain', DEFAULTS / 'mktrain.py')
    train.HERE, train.TRACKS = out, out
    train.KINDS = {x['kind']: dict(group=x['group'],cars=x['cars'],route=x['route'],appear=x['appear'],start=x['start'],end=x['end'],hide=x['hide'],stations=[tuple(s) for s in x['stations']]) for x in cfg['trains']}
    train_main = train.main
    for t in cfg['trains']:
        _with_argv(train_main, [t['kind']])()

    sys.modules['mktrain'] = train
    cam_path = DEFAULTS / 'mkcamera.py'
    src = cam_path.read_text(encoding='utf-8')
    src = re.sub(r'    beats = \[.*?\n    \]\n    keys =',
      "    beats = [(f, None if T is None else np.array(T), d, tilt, rz) for f,T,d,tilt,rz in CONFIG[\"camera\"][\"beats\"]]\n    keys =", src, count=1, flags=re.S)
    spec = importlib.util.spec_from_loader('kit_mkcamera', loader=None)
    cam = importlib.util.module_from_spec(spec); cam.__dict__['CONFIG'] = cfg
    cam.__dict__['__file__'] = str(cam_path); exec(compile(src,str(cam_path),'exec'),cam.__dict__)
    cam.HERE, cam.mktrain.HERE, cam.mktrain.TRACKS = out, out, out
    cam.main()
    if 'screen_map' in cfg:
        (out / 'screen_map.json').write_text(json.dumps(cfg['screen_map']) + '\n', encoding='utf-8')

def _with_argv(fn, argv):
    # main() uses argparse; set arguments only for the duration of the call.
    def run():
        old = sys.argv
        try: sys.argv = [old[0], *argv]; return fn()
        finally: sys.argv = old
    return run

if __name__ == '__main__':
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('config',type=Path); ap.add_argument('outdir',type=Path)
    a=ap.parse_args(); build(a.config.resolve(),a.outdir.resolve())
