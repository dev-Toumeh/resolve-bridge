#!/usr/bin/env python3
"""Rebuild live city labels from the label placer's answer and swap them into their stacks.

    rebuild_labels.py answer.json [--dry-run]

answer.json: {group: {offset_px: [ox, oy], appear: int, fade: {on, frame}, leader: bool, shadow: bool, follow_camera?: {ref, power}}}
(offset in label-canvas px, x right, y up). For each group: read the live label (station,
text, box size, ring colour control), build a clean label with kit/city_label.py, then
take the old group out, paste the new one and reconnect it to the same merge input.
Needs the bridge running in Resolve.
"""
import argparse, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(REPO / 'kit'), str(REPO / 'bridge')]
from city_label import build_city_label
import claude_bridge_client as bridge

KIT = Path.home() / 'edit-projects/project2/shorts/gulf_trains_lines/kit'
TEMPLATE = KIT / 'uae_codex_20261026/live_sau_template.comp'
TEMPLATE_PLANE_SCALE = 0.22537751  # SAU_City_Riyadh_Plane Scale.X in the template


def run(lua, label, **args):
    answer = bridge.call('fusion_run', {'run': f'@lua:{HERE / lua}', 'label': label, **args}, 60)
    if not answer['ok']:
        raise SystemExit(f'{lua}: {answer["error"]}')
    return answer['result']


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('answer', type=Path)
    ap.add_argument('--dry-run', action='store_true', help='build and print, change nothing in Resolve')
    a = ap.parse_args()
    answer = json.loads(a.answer.read_text())
    live = run('read_city_labels.lua', 'Claude: read city labels', groups=list(answer), frame=0)
    template = TEMPLATE.read_text()
    for lab in live['labels']:
        g, want = lab['group'], answer[lab['group']]
        sx, sy = lab['station']
        spec = {'group': g, 'arabic': lab['text'],
                'station_detail_px': [(sx / 2 + .5) * 3840, (.5 - sy / 1.125) * 2160],
                'offset_px': want['offset_px'], 'appear': want['appear'],
                'fade': want.get('fade', {'on': False}), 'leader': want.get('leader', False),
                'shadow': want.get('shadow', False),
                'follow_camera': want.get('follow_camera'),
                'dot': lab.get('dot_visible', True),
                # the card knows one pop: keep the live label's later pops unless the answer says otherwise
                'reappear': want.get('reappear', [int(f) for f, v in lab['size_keys'] if abs(v - 1.15) < 1e-6][1:]),
                'box': [lab['box'][0] / 1000, lab['box'][1] / 1000],  # keep the live box size
                'scale': lab.get('base_scale', lab['scale']) / TEMPLATE_PLANE_SCALE,
                'colour_control': None}
        # Build once before touching Resolve: a spec the builder rejects must not remove the label.
        try:
            build_city_label(dict(spec, colour_control='CHECK'), template)
        except ValueError as e:
            print(g, 'SKIPPED (left unchanged):', e)
            continue
        if a.dry_run:
            text, report = build_city_label(dict(spec, colour_control='DRY_RUN'), template)
            print(g, json.dumps({k: report[k] for k in ('offset_px', 'pivot', 'keys', 'leader')}))
            continue
        took = run('label_swap.lua', f'Claude: take label {g}', step='take', group=g)
        spec['colour_control'] = took['colour_control']
        text, report = build_city_label(spec, template)
        pasted = bridge.call('fusion_paste', {'settings': text, 'label': f'Claude: rebuilt label {g}'}, 60)
        if not pasted['ok']:
            raise SystemExit(f'{g}: paste failed ({pasted["error"]}); the old label was removed, undo once in Fusion')
        check = run('label_swap.lua', f'Claude: connect label {g}', step='put', group=g,
                    feeds=took['feeds'], pos=took['pos'])
        print(g, 'offset', report['offset_px'], 'keys', [k[0] for k in report['keys']],
              'leader', report['leader'], 'shadow', report['shadow'], '|', '; '.join(check))


if __name__ == '__main__':
    main()
