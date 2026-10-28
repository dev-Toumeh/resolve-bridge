#!/usr/bin/env python3
"""File-only label placement requests; no Resolve access."""
import argparse
import copy
import json
import math
from pathlib import Path
import uuid

import frames

KIT = Path.home() / 'edit-projects/project2/shorts/gulf_trains_lines/kit'
CONFIG = Path(__file__).resolve().parents[1] / 'kit/configs/gulf_trains.json'
SAUDI_GREEN = (0, .424, .208)  # Saudi lines after 1665, and the links inside Saudi Arabia
MAP = Path.home() / 'edit-projects/davinvi-resolve/exports/saudi_arabia_qatar_united_arab_emirates_kuwait_bahrain_oman/images/satellite_detail.png'


def px_to_world(point):
    x, y = point
    return [(x / 3840 - .5) * 2, (.5 - y / 2160) * 1.125]


def world_to_px(point):
    x, y = point
    return [(x / 2 + .5) * 3840, (.5 - y / 1.125) * 2160]


def rotate(point, degrees):
    a = math.radians(degrees)
    x, y = point
    return [math.cos(a) * x - math.sin(a) * y, math.sin(a) * x + math.cos(a) * y]


def clamp(offset):
    return [max(-499.999, min(499.999, float(offset[0]))), max(-299.999, min(299.999, float(offset[1])))]


def shift(label):
    s = label.get('shift', {})
    return [sum(s.get(k, [0, 0])[i] for k in ('pop_center', 'box_translate')) for i in range(2)]


def prefill(label):
    keys = sorted(label.get('size_keys', []))
    peak = next((i for i, (_, v) in enumerate(keys) if abs(v - 1.15) < 1e-6), None)
    fade = None
    if peak is not None:
        for i in range(peak + 1, len(keys)):
            if abs(keys[i][1] - 1) > 1e-6:
                continue
            # A fade may overshoot first (1 -> 1.1 -> 0). Another 1 is a new hold.
            following = []
            for _, value in keys[i + 1:]:
                if abs(value - 1) < 1e-6:
                    break
                following.append(value)
            if any(value < 1 for value in following):
                fade = keys[i][0]
                break
    return {'appear': int(keys[peak][0]) if peak is not None else 0,
            'fade': {'on': fade is not None, 'frame': int(fade) if fade is not None else None},
            'leader': bool(label.get('leader', False)),
            'shadow': bool(label.get('shadow', False))}


def prepare(data, title):
    labels = copy.deepcopy(data['labels'])
    if not labels:
        raise ValueError('at least one label is required')
    roll = float(data.get('roll', 0))
    extents = []
    for label in labels:
        label['current_box_px'] = [a + b for a, b in zip(label['offset'], shift(label))]
        label['prefill'] = prefill(label)
        x, y = rotate(label['station'], -roll)
        s = label['scale'] / 1000
        # Include the entire box at either drag limit, plus its fixed shifts.
        dx, dy = shift(label)
        w, h = label['box']
        mx = max(500 + abs(dx), abs(label['current_box_px'][0])) + w / 2 + 40
        my = max(300 + abs(dy), abs(label['current_box_px'][1])) + h / 2 + 40
        extents.extend([(x - mx*s, y - my*s), (x + mx*s, y + my*s)])
    left, right = min(p[0] for p in extents), max(p[0] for p in extents)
    bottom, top = min(p[1] for p in extents), max(p[1] for p in extents)
    center = rotate([(left + right)/2, (bottom + top)/2], roll)
    corners = [rotate([x, y], roll) for x in (left, right) for y in (bottom, top)]
    crop = {'center': center, 'width': right-left, 'height': top-bottom,
            'world_bounds': [min(p[0] for p in corners), min(p[1] for p in corners),
                             max(p[0] for p in corners), max(p[1] for p in corners)]}
    return {'kind': 'labels', 'title': title, 'frame': data['frame'], 'roll': roll,
            'crop': crop, 'labels': labels, 'other_cities': data.get('other_cities', [])}


def render_map(req, destination, map_path=MAP, tracks_dir=KIT/'tracks'):
    from PIL import Image, ImageDraw
    crop = req['crop']
    width = 1600
    height = max(1, math.ceil(width * crop['height']/crop['width']))
    # Use the same world units per pixel on both axes, including after rounding.
    crop['height'] = height * crop['width'] / width
    unit = crop['width']/width
    cx, cy = crop['center']
    corners = [rotate([x, y], req['roll']) for x in (-crop['width']/2, crop['width']/2) for y in (-crop['height']/2, crop['height']/2)]
    crop['world_bounds'] = [cx+min(p[0] for p in corners), cy+min(p[1] for p in corners),
                            cx+max(p[0] for p in corners), cy+max(p[1] for p in corners)]
    def source(x, y):
        dx, dy = rotate([(x-width/2)*unit, (height/2-y)*unit], req['roll'])
        return world_to_px([cx+dx, cy+dy])
    p, q, r = source(0, 0), source(1, 0), source(0, 1)
    # Track colours as the video shows them at this frame (gulf_trains config).
    lines = {l['key']: l['colour'] for l in json.loads(CONFIG.read_text())['lines']}
    def track_colour(key, frame):
        if key in ('qat_saudi_link', 'salwa_alahsa'):
            return None  # train routes only; the Saudi section draws this stretch
        if key in ('north', 'east', 'haramain', 'landbridge') and frame >= 1665:
            rgb = SAUDI_GREEN
        elif key.endswith('saudi_link'):
            rgb = SAUDI_GREEN
        elif key == 'hafeet_link':
            rgb = lines['uae']
        else:
            rgb = lines.get(key, [1, .81, .33])
        return tuple(round(v*255) for v in rgb)
    affine = (q[0]-p[0], r[0]-p[0], p[0], q[1]-p[1], r[1]-p[1], p[1])
    with Image.open(map_path) as original:
        image = original.convert('RGB').transform((width, height), Image.Transform.AFFINE, affine, Image.Resampling.BICUBIC)
    draw = ImageDraw.Draw(image)
    def screen(world):
        x, y = rotate([world[0]-cx, world[1]-cy], -req['roll'])
        return (width/2+x/unit, height/2-y/unit)
    for path in sorted(tracks_dir.glob('*_paths.json')):
        colour = track_colour(path.stem[:-len('_paths')], req['frame'])
        if colour is None:
            continue
        for points in json.loads(path.read_text())['paths']:
            if len(points) > 1:
                line = [screen(px_to_world(p)) for p in points]
                draw.line(line, fill='#1a1a1a', width=8, joint='curve')
                draw.line(line, fill=colour, width=5, joint='curve')
    for city in req.get('other_cities', []):
        x, y = screen(city['station'] if isinstance(city, dict) else city)
        draw.ellipse((x-4, y-4, x+4, y+4), fill='white', outline='black')
    destination.parent.mkdir(parents=True, exist_ok=True)
    image.save(destination)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=frames.port_default())
    parser.add_argument('--store', default=str(frames.data_default()), help='server data file (never the read JSON)')
    sub = parser.add_subparsers(dest='command', required=True)
    ask = sub.add_parser('ask'); ask.add_argument('--data', required=True); ask.add_argument('--title', default='Label positions')
    get = sub.add_parser('get'); get.add_argument('id')
    args = parser.parse_args(argv)
    frames.ensure(args.port, Path(args.store), frames.open_default())
    base = f'http://127.0.0.1:{args.port}'
    if args.command == 'ask':
        req = prepare(json.loads(Path(args.data).read_text()), args.title)
        req['id'] = uuid.uuid4().hex[:16]
        destination = KIT/'labels'/f"{req['id']}.png"
        try:
            render_map(req, destination)
            result = frames.request(base+'/api/requests', req)
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        print(result['id'])
    else:
        state = frames.request(base+'/api/state')
        req = next((r for r in state['requests'] if r['id'] == args.id and r.get('kind') == 'labels'), None)
        if req is None:
            raise SystemExit('label request not found')
        print(json.dumps(req.get('answer'), ensure_ascii=False))


if __name__ == '__main__':
    main()
