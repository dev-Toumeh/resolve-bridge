#!/usr/bin/env python3
"""Find camera moves that "don't fit" (user, 2026-11-28): a channel (pan X/Y, zoom, roll, tilt) that flips direction
while still moving, instead of easing to a stop first. Reads the live Map_3D_Camera through the bridge (read-only).

  camera_reversals.py <item> [--from F] [--to F] [--camera Map_3D_Camera]
  item: a timeline clip name, or tool:<node> for a comp inside a component.

Speeds are per frame: pan in frame widths, zoom in log width, roll/tilt in degrees. A U-turn is a drift the other way in the 16 frames before a big move. A flip is reported when the mean
speed over the 4 frames before and the 4 after both exceed the threshold (a slow pass through zero is fine).
"""
import argparse, json, math, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bridge'))
import claude_bridge_client as c  # noqa: E402

LUA = r'''function(ctx)
  local cam = ctx.comp:FindTool(ctx.args.camera)
  assert(cam, "no camera " .. ctx.args.camera)
  local a = ctx.comp:GetAttrs()
  local f0 = ctx.args.from or a.COMPN_GlobalStart
  local f1 = ctx.args.to or a.COMPN_GlobalEnd
  local rows = {}
  for f = f0, f1 do
    rows[#rows+1] = table.concat({f, cam:GetInput("Transform3DOp.Target.X", f), cam:GetInput("Transform3DOp.Target.Y", f),
      cam:GetInput("Transform3DOp.Translate.Y", f), cam:GetInput("Transform3DOp.Translate.Z", f),
      cam:GetInput("Transform3DOp.Rotate.Z", f) or 0, cam:GetInput("AoV", f) or 19.2643}, ",")
  end
  return table.concat(rows, ";")
end'''

THRESH = {'pan_x': 0.002, 'pan_y': 0.002, 'zoom': 0.003, 'roll': 0.03, 'tilt': 0.03}


def read(item, frm, to, camera):
    args = {'camera': camera}
    if frm is not None: args['from'] = frm
    if to is not None: args['to'] = to
    ans = c.call('fusion_run', {'item': item, 'run': LUA, 'label': 'read camera (reversal check)', 'args': args}, 120, quiet=True)
    if not ans.get('ok'): sys.exit(ans.get('error'))
    res = ans['result']
    res = res if isinstance(res, str) else res.get('result', res)
    out = []
    for row in res.split(';'):
        f, tx, ty, cy, z, roll, aov = map(float, row.split(','))
        w = 0.595 * z * math.tan(math.radians(aov / 2)) / math.tan(math.radians(19.2643 / 2))
        out.append(dict(f=int(f), tx=tx, ty=ty, w=w, roll=roll, tilt=math.degrees(math.atan2(ty - cy, z))))
    return out


def speeds(cam):
    v = {k: [] for k in THRESH}
    for a, b in zip(cam, cam[1:]):
        v['pan_x'].append((b['tx'] - a['tx']) / b['w']); v['pan_y'].append((b['ty'] - a['ty']) / b['w'])
        v['zoom'].append(math.log(b['w'] / a['w'])); v['roll'].append(b['roll'] - a['roll']); v['tilt'].append(b['tilt'] - a['tilt'])
    return v


def flips(cam, n=4):
    v = speeds(cam); found = []
    for k, s in v.items():
        last = -99
        for i in range(n, len(s) - n):
            before, after = sum(s[i - n:i]) / n, sum(s[i:i + n]) / n
            if before * after < 0 and min(abs(before), abs(after)) > THRESH[k] and i - last > n:
                found.append((cam[i]['f'], k, before, after)); last = i
    # U-turn: a slow drift the opposite way just before a big move (the Military 80-117 case)
    for k, s in v.items():
        i = 0
        while i < len(s):
            if abs(s[i]) > 5 * THRESH[k] and (i == 0 or abs(s[i - 1]) <= 5 * THRESH[k]):
                pre = s[max(0, i - 16):max(0, i - 2)]
                if pre:
                    m = sum(pre) / len(pre)
                    if m * s[i] < 0 and abs(m) > THRESH[k] / 5:
                        found.append((cam[i]['f'], k + ' u-turn', m, s[i]))
            i += 1
    return sorted(found)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('item'); ap.add_argument('--from', dest='frm', type=int); ap.add_argument('--to', type=int)
    ap.add_argument('--camera', default='Map_3D_Camera'); ap.add_argument('--json', action='store_true')
    o = ap.parse_args()
    cam = read(o.item, o.frm, o.to, o.camera)
    res = flips(cam)
    if o.json: print(json.dumps(res)); sys.exit()
    print(f'{o.item}: frames {cam[0]["f"]}-{cam[-1]["f"]}, {len(res)} flips while moving')
    for f, k, b, a in res: print(f'  {f:5d} {k:6s} {b:+.4f} -> {a:+.4f} /frame')
