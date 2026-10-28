"""Country-scoped tracks and city clones from a saved live native group.

No live API calls: only new build artifacts are produced. The source template
is deliberately versioned with the video, so user-fixed typography survives.
"""
import json
import math
import re
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d


def block_span(text, marker):
    match = re.search(marker, text)
    if not match:
        raise ValueError('Missing block: ' + marker)
    opening = text.index('{', match.start())
    depth, quoted, escaped = 0, False, False
    for end in range(opening, len(text)):
        ch = text[end]
        if quoted:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == '"':
                quoted = False
        elif ch == '"':
            quoted = True
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                return match.start(), end + 1
    raise ValueError('Unclosed block: ' + marker)


def tool_block(text, name):
    a, b = block_span(text, r'\b' + re.escape(name) + r'\s*=\s*\w+\s*\{')
    return text[a:b]


def replace_input(text, name, input_id, body):
    old = tool_block(text, name)
    key = '["' + input_id + '"]' if '.' in input_id else input_id
    pattern = re.escape(key) + r'\s*=\s*Input\s*\{'
    a, b = block_span(old, pattern)
    new = old[:a] + key + ' = Input { ' + body + ' }' + old[b:]
    return text.replace(old, new, 1)


def value(text, name, input_id):
    block = tool_block(text, name)
    key = '["' + input_id + '"]' if '.' in input_id else input_id
    match = re.search(re.escape(key) + r'\s*=\s*Input\s*\{\s*Value\s*=\s*([^,}]+)', block)
    if not match:
        raise ValueError((name, input_id))
    return float(match[1])


def project(lonlat, metadata):
    p = metadata['detail']['pixel_transform']
    lon, lat = lonlat
    ox, oy = p['origin_top_left_mercator']
    mx = 6378137 * math.radians(lon)
    my = 6378137 * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    return np.array([(mx - ox) / p['meters_per_pixel_x'],
                     (oy - my) / p['meters_per_pixel_y']])


def clean_route(path, metadata, options):
    """Remove exact return loops, lightly smooth, densely sample for close zoom.

    This input is an already selected, ordered main route, not an unordered
    network. Do not run Saudi's ~6 km smoothing over the UAE mountain bends.
    """
    geo = json.loads(path.read_text())
    if len(geo['features']) != 1 or geo['features'][0]['geometry']['type'] != 'LineString':
        raise ValueError('Close route must be one selected ordered LineString')
    raw = np.array([project(c[:2], metadata) for c in geo['features'][0]['geometry']['coordinates']])
    stack, indices = [], {}
    for point in raw:
        key = tuple(np.round(point, 6))
        if key in indices:
            cut = indices[key]
            for old in stack[cut+1:]:
                indices.pop(tuple(np.round(old, 6)), None)
            stack = stack[:cut+1]
        else:
            indices[key] = len(stack)
            stack.append(point)
    p = np.array(stack)
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    step = options.get('step_px', .05)
    at = np.linspace(0, d[-1], math.ceil(d[-1]/step)+1)
    dense = np.c_[np.interp(at, d, p[:, 0]), np.interp(at, d, p[:, 1])]
    smoothed = gaussian_filter1d(dense, options.get('sigma_px', .25)/step, axis=0, mode='nearest')
    smoothed[0], smoothed[-1] = dense[0], dense[-1]
    from smooth_paths import simplify
    result = simplify(smoothed, options.get('simplify_px', .01))
    return result, {'raw_points': len(raw), 'loop_erased_points': len(raw)-len(p),
                    'points': len(result), 'max_smoothing_shift_detail_px':
                    float(np.linalg.norm(smoothed-dense, axis=1).max())}


def nearest_on_path(path, point):
    a, v = path[:-1], np.diff(path, axis=0)
    u = np.clip(((point-a)*v).sum(1)/np.maximum((v*v).sum(1),1e-15),0,1)
    q = a + u[:, None]*v
    i = int(np.linalg.norm(q-point,axis=1).argmin())
    return q[i], float(np.linalg.norm(q[i]-point))


# Label placement. A city names a side; the box goes right beside the dot on that side.
# Label-canvas px (1000 px = the plane's width), x right, y up, measured from the station.
RING_PX = 26  # dot ring outer radius: 46 px ring + its border
SIDES = {'n': (0, 1), 's': (0, -1), 'e': (1, 0), 'w': (-1, 0),
         'ne': (1, 1), 'nw': (-1, 1), 'se': (1, -1), 'sw': (-1, -1)}


def label_offset(side, gap, bw, bh, ring=RING_PX):
    """Box centre from the station: the box edge facing the dot (on a diagonal, its
    corner) `gap` px outside the ring. bw, bh: box size in label-canvas px."""
    sx, sy = SIDES[side]
    if sx and sy:
        d = (ring + gap) / 2 ** .5
        return sx * (bw / 2 + d), sy * (bh / 2 + d)
    return sx * (bw / 2 + ring + gap), sy * (bh / 2 + ring + gap)


def clone_city(template, item, station, scale, control):
    if __package__:
        from .city_label import build_city_label
    else:
        from city_label import build_city_label
    source = item.get('template_group', 'SAU_City_Riyadh')
    width, height = item.get('box', [
        .0363*len(item['arabic'].replace(' ', ''))+.044,
        value(template, source+'_Box_Shape', 'Height')])
    placement = item['placement']
    offset = placement['offset'] if 'offset' in placement else label_offset(
        placement['side'], placement.get('gap', 8), width*1000, height*1000)
    spec = dict(group=item['country']+'_City_'+item['name'], arabic=item['arabic'],
                station_detail_px=list(station), offset_px=list(offset), appear=item['pop']+6,
                fade=item.get('fade', {'on': False}), leader=item.get('leader', False),
                colour_control=control, scale=scale, box=[width, height], template_group=source)
    text, report = build_city_label(spec, template)
    report['placement'] = placement
    return text, report


def build_country(cfg, country, lines, out, load, with_argv):
    data=Path(cfg['data_dir']).expanduser()
    metadata=json.loads((Path(cfg['map_package'])/'json/metadata.json').read_text())
    options=cfg['country_overlays'][country]
    scale=options['close_distance']/options['sau_reference_distance']
    sub=out/country.lower();sub.mkdir(exist_ok=True)
    reports={}
    for line in lines:
        p,report=clean_route(data/line['route_geojson'],metadata,line.get('cleanup',{}))
        if p[0,0]>p[-1,0]: p=p[::-1]
        reports[line['key']]=report
        (sub/(line['key']+'_paths.json')).write_text(json.dumps({'paths':[p.tolist()],'units':'satellite_detail px'}))
    tracks=load('kit_tracks_'+country,Path(__file__).parent/'templates/mktracks.py')
    tracks.HERE=tracks.TRACKS=sub
    tracks.LINES=[(l['name'],l['key'],tuple(l['colour'])) for l in lines]
    tracks.REVEAL={l['name']:tuple(l['reveal']) for l in lines}
    track= sub/'tracks.setting'
    with_argv(tracks.main,['--w-screen',str(cfg['camera_scale']['track_W_screen_px']*scale),
                          '--screen-per-detail',str(cfg['camera_scale']['screen_px_per_detail_px']),
                          '--z',str(options.get('z',.00106)),'--out',str(track)])()
    text=track.read_text().replace('SAU_',country+'_')
    track.write_text(text)
    meta=json.loads((sub/'tracks.json').read_text())
    template=(data/options['city_template']).read_text()
    cities=[]
    for item in cfg['cities']:
        if item.get('country','SAU')!=country: continue
        line=next(l for l in lines if l['key']==item['line'])
        path=np.array(json.loads((sub/(item['line']+'_paths.json')).read_text())['paths'][0])
        station,error=nearest_on_path(path,project(item['lonlat'],metadata))
        setting,report=clone_city(template,item,station,scale,country+'_'+line['name']+'_Rail_Edge_1')
        report['station_snap_error_detail_px']=error
        name='city_'+item['name'].lower()
        (sub/(name+'.setting')).write_text(setting)
        (sub/(name+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2))
        cities.append(report)
    # Virtual framing only: no camera keys are written or applied.
    f=3840/(2*math.tan(math.radians(options['vertical_fov_degrees']/2)))
    pixels_per_world=f/options['close_distance']
    allp=np.vstack([np.array(json.loads((sub/(l['key']+'_paths.json')).read_text())['paths'][0]) for l in lines])
    lo,hi=allp.min(0),allp.max(0)
    centre=(lo+hi)/2
    boxes=[]
    for city in cities:
        st=np.array(city['station_detail_px'])
        screen=(st-centre)*np.array([1,-1])*pixels_per_world/1920+np.array([1080,1920])
        c=screen+np.array(city['offset_world'])*np.array([1,-1])*pixels_per_world
        wh=np.array(city['box_canvas'])*city['plane_scale']/1000*pixels_per_world
        box=[*(c-wh/2),*(c+wh/2)]
        boxes.append((city['group'],box))
    overlaps=[]
    for i,(a,x) in enumerate(boxes):
        for b,y in boxes[i+1:]:
            if x[0]<y[2] and y[0]<x[2] and x[1]<y[3] and y[1]<x[3]: overlaps.append([a,b])
    H=np.array(cfg['screen_map']['homography_detail_to_frame'])
    def jacobian(p):
        q=H@np.r_[p,1.];return (H[:2,:2]*q[2]-q[:2,None]*H[2,:2])/q[2]**2
    sau=np.array([1632.1331,1244.2237]);u=centre
    # Isotropic mean scale of the measured H; extrapolate it by distance ratio.
    sau_j=float(np.sqrt(abs(np.linalg.det(jacobian(sau)))))
    uae_j=float(np.sqrt(abs(np.linalg.det(jacobian(u)))))
    d_ref=options['homography_reference_distance']
    report={'country':country,'scale_factor':scale,'close_distance':options['close_distance'],
            'sau_reference_distance':options['sau_reference_distance'],
            'framing_assumption':'virtual nadir, roll 0; existing camera remains untouched',
            'target_world':[(centre[0]/3840-.5)*2,(.5-centre[1]/2160)*1.125],
            'route_screen_span_px':((hi-lo)*pixels_per_world/1920).tolist(),
            'sau_width_detail_px':cfg['camera_scale']['track_W_screen_px']/cfg['camera_scale']['screen_px_per_detail_px'],
            'uae_width_detail_px':meta['W_detail_px'],
            'sau_width_screen_px_pinhole':cfg['camera_scale']['track_W_screen_px']/cfg['camera_scale']['screen_px_per_detail_px']*f/options['sau_reference_distance']/1920,
            'uae_width_screen_px_pinhole':meta['W_detail_px']*pixels_per_world/1920,
            'homography_reference_distance_assumption':d_ref,
            'sau_width_screen_px_homography':cfg['camera_scale']['track_W_screen_px']/cfg['camera_scale']['screen_px_per_detail_px']*sau_j*d_ref/options['sau_reference_distance'],
            'uae_width_screen_px_homography':meta['W_detail_px']*uae_j*d_ref/options['close_distance'],
            'label_boxes_virtual_frame':boxes,'label_overlaps':overlaps,
            'route_cleanup':reports,'cities':cities}
    if overlaps: raise ValueError('Overlapping UAE labels: '+str(overlaps))
    if any(x[0]<0 or x[1]<0 or x[2]>2160 or x[3]>3840 for _,x in boxes):
        raise ValueError('UAE label outside planned framing')
    (sub/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print('COUNTRY_OVERLAY',json.dumps({k:v for k,v in report.items() if k not in ('cities','label_boxes_virtual_frame')},ensure_ascii=False))
