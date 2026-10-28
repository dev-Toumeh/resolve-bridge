"""Build a native city label from the saved Riyadh style, without live Resolve.

Offsets are label-canvas pixels, x right/y up. ``appear`` is the pop peak.
The optional ``box`` override uses normalized shape units, as legacy configs do.
"""
import json
import math
import re


# Label drop shadow: offset in label-canvas px (x right, y up), opacity, Blur XBlurSize.
SHADOW = {'offset': (6, -8), 'opacity': .45, 'blur': 6}


def camera_factor(ref, power):
    """Fusion expression: min(1, (camera-to-target distance / ref) ^ power)."""
    d = '+'.join(f'(Camera3D1.Transform3DOp.Translate.{a}-Camera3D1.Transform3DOp.Target.{a})^2' for a in 'XYZ')
    return f'min(1, (sqrt({d}) / {ref:g})^{power:g})'


def _keys(frames):
    """Smooth spline keys: flat handles a third of the way to the next key (the standard
    pop [f-6]=0, [f]=1.15, [f+4]=1), absolute (time, value) handles as setting text needs."""
    parts = []
    for i, (frame, val) in enumerate(frames):
        handles = []
        for tag, j in (('LH', i-1), ('RH', i+1)):
            if 0 <= j < len(frames):
                handles.append(f'{tag} = {{ {frame+(frames[j][0]-frame)/3:.15g}, {val:g} }}')
        parts.append(f'[{frame}] = {{ {val:g}' + ''.join(', '+h for h in handles) + ' }')
    return 'KeyFrames = { ' + ', '.join(parts) + ' }'


def build_city_label(spec, template_text):
    """Return ``(setting_text, report)`` for one complete native label group.

    ``fade`` is {on: bool, frame: first fade frame}; the dot never fades.
    Reject offsets outside the canvas and boxes intersecting the 26 px dot ring.
    """
    if __package__:
        from .uae_native import block_span, tool_block, replace_input, value
    else:
        from uae_native import block_span, tool_block, replace_input, value

    name = spec['group']
    if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', name):
        raise ValueError('group must be a Fusion identifier')
    source = spec.get('template_group', 'SAU_City_Riyadh')
    text = tool_block(template_text, source).replace(source, name)
    a, b = block_span(text, r'Output2\s*=\s*InstanceOutput\s*\{')
    text = re.sub(r'\n\s*,(?=\s*\})', '', text[:a] + text[b:])
    size = value(text, name+'_Plane', 'Transform3DOp.Scale.X') * spec['scale']
    ox, oy = map(float, spec['offset_px'])
    if not (math.isfinite(size) and size > 0 and abs(ox) < 500 and abs(oy) < 300):
        raise ValueError('station must be inside the label canvas; scale must be positive')
    width, height = spec.get('box', [
        .0363*len(spec['arabic'].replace(' ', ''))+.044,
        value(text, name+'_Box_Shape', 'Height')])
    bw, bh = width*1000, height*1000
    if not (math.isfinite(bw) and math.isfinite(bh) and bw > 0 and bh > 0):
        raise ValueError('box dimensions must be positive')
    # Nearest point on the centred rectangle to the station in shape space.
    px, py = -ox, -oy
    ex, ey = max(-bw/2, min(px, bw/2)), max(-bh/2, min(py, bh/2))
    if math.hypot(px-ex, py-ey) <= 26:
        raise ValueError('box covers the dot ring')
    sx, sy = (spec['station_detail_px'][0]/3840-.5)*2, (.5-spec['station_detail_px'][1]/2160)*1.125
    if not all(map(math.isfinite, (sx, sy))):
        raise ValueError('station coordinates must be finite')
    dx, dy = ox*size/1000, oy*size/1000
    pivot = [.5-ox/1000, .5-oy/600]

    def put(suffix, key, body):
        nonlocal text
        tool = name+suffix
        old = tool_block(text, tool)
        token = '["'+key+'"]' if '.' in key else key
        if re.search(re.escape(token)+r'\s*=\s*Input\s*\{', old):
            text = replace_input(text, tool, key, body)
        else:
            new = re.sub(r'Inputs\s*=\s*\{', lambda m: m[0]+'\n'+token+' = Input { '+body+' },', old, count=1)
            text = text.replace(old, new, 1)

    shape = name+'_Box_Shape'
    old_x = value(text, shape, 'Translate.X')+.5
    old_y = value(text, shape, 'Translate.Y')/.6+.5
    center = re.search(r'Center = Input \{ Value = \{ ([^}]+)', tool_block(text, name+'_Text'))
    tx, ty = map(float, center[1].split(',')[:2])
    put('_Text', 'Center', f'Value = {{ {.5+tx-old_x:.12g}, {.5+ty-old_y:.12g} }},')
    put('_Text', 'StyledText', 'Value = '+json.dumps(spec['arabic'], ensure_ascii=False)+',')
    for key, val in (('Width', width), ('Height', height), ('Translate.X', 0), ('Translate.Y', 0)):
        put('_Box_Shape', key, f'Value = {val:.15g},')
    for channel in ('Red', 'Green', 'Blue'):
        put('_Dot_Ring', channel, f'Expression = "{spec["colour_control"]}.{channel}",')
    # follow_camera {ref, power}: dot and label shrink as the camera comes closer than `ref`
    # (camera-to-target distance), by (distance/ref)^power, never above full size. The label's
    # offset from its dot scales with it, so it stays beside the dot.
    follow = spec.get('follow_camera')
    factor = camera_factor(follow['ref'], follow['power']) if follow else None
    times = lambda v: f'{v:.15g} * {factor}' if factor else None
    for suffix, z in (('_Plane', .01), ('_Dot_Plane', .00207)):
        for axis in 'XYZ':
            put(suffix, 'Transform3DOp.Scale.'+axis,
                f'Expression = "{times(size)}",' if factor else f'Value = {size:.15g},')
        put(suffix, 'Transform3DOp.Translate.Z', f'Value = {z:g},')
    if factor:
        # Close and tilted cameras show parallax: a label floating at Z .01 shifts away from its dot
        # (Bahrain: ~150 px). Bring it down toward the dot as the camera comes close; it stays .01
        # in wide shots and stays above trains (.0025) at the closest.
        put('_Plane', 'Transform3DOp.Translate.Z', f'Expression = "0.00207 + 0.00793 * ({factor})^2",')
    for axis, base, d in (('X', sx, .3*size), ('Y', sy, .15*size)):
        put('_Dot_Plane', 'Transform3DOp.Translate.'+axis,
            f'Expression = "{base:.15g} + {times(d)}",' if factor else f'Value = {base+d:.15g},')
    angle = '(Camera3D1.Transform3DOp.Rotate.Z * pi / 180)'
    ddx, ddy = (f'({times(dx)})', f'({times(dy)})') if factor else (f'{dx:.15g}', f'{dy:.15g}')
    expressions = [f'{sx:.15g} + cos{angle} * {ddx} - sin{angle} * {ddy}',
                   f'{sy:.15g} + sin{angle} * {ddx} + cos{angle} * {ddy}']
    for axis, expr in zip('XY', expressions):
        put('_Plane', 'Transform3DOp.Translate.'+axis, f'Expression = "{expr}",')
    put('_Plane', 'Transform3DOp.Rotate.Z', 'Expression = "Camera3D1.Transform3DOp.Rotate.Z",')
    put('_Pop', 'Center', 'Value = { 0.5, 0.5 },')
    put('_Pop', 'Pivot', f'Value = {{ {pivot[0]:.15g}, {pivot[1]:.15g} }},')
    put('_Dot_Pop', 'Pivot', 'Value = { 0.2, 0.25 },')
    f = spec['appear']
    pop = [(f-6, 0), (f, 1.15), (f+4, 1)]
    label_keys = list(pop)
    fade = spec.get('fade', {'on': False})
    if fade['on']:
        g = fade['frame']
        if g <= f+4:
            raise ValueError('fade must begin after the pop settles')
        label_keys += [(g, 1), (g+3, 1.1), (g+6, 0)]
    # reappear: the label pops in again later (standard pop), e.g. Dammam again in the Bahrain shot.
    for r in spec.get('reappear') or []:
        if label_keys[-1][1] != 0 or r-6 <= label_keys[-1][0]:
            raise ValueError('reappear needs a finished fade before it')
        label_keys += [(r-6, 0), (r, 1.15), (r+4, 1)]
    old = tool_block(text, name+'_Dot_PopSize')
    a, b = block_span(old, r'KeyFrames\s*=\s*\{')
    # dot: False = a second label for a city whose dot already exists (e.g. Dammam again in the
    # Bahrain shot): the dot stays at size 0, so two dots never sit at the same Z.
    dot_keys = pop if spec.get('dot', True) else [(f-6, 0)]
    dot_spline = old[:a]+_keys(dot_keys)+old[b:]
    label_spline = (old[:a]+_keys(label_keys)+old[b:]).replace(name+'_Dot_PopSize', name+'_LabelSize')
    text = text.replace(old, dot_spline+',\n'+label_spline, 1)
    put('_Pop', 'Size', f'SourceOp = "{name}_LabelSize", Source = "Value",')
    leader = bool(spec.get('leader', False))
    if leader:
        # Start at the dot ring's edge, not its centre: the label sits above the dot, so a line
        # from the centre is drawn across the white dot.
        length = math.hypot(ex-px, ey-py)
        sx0, sy0 = px+(ex-px)*26/length, py+(ey-py)*26/length
        points = ',\n'.join(f'{{ Linear = true, X = {x/1000:.15g}, Y = {y/1000:.15g}, LX = 0, LY = 0, RX = 0, RY = 0 }}' for x, y in ((sx0, sy0), (ex, ey)))
        nodes = f'''{name}_Leader = sPolygon {{ NameSet = true, Inputs = {{
Polyline = Input {{ Value = Polyline {{ Closed = false, Points = {{ {points} }} }}, }},
Solid = Input {{ Value = 0, }}, BorderWidth = Input {{ Value = 0.005, }}, CapStyle = Input {{ Value = 0, }},
Red = Input {{ Value = 0.4745, }}, Green = Input {{ Value = 0.4745, }}, Blue = Input {{ Value = 0.4745, }},
}}, }},
{name}_Label_Shapes = sMerge {{ NameSet = true, Inputs = {{
Input1 = Input {{ SourceOp = "{name}_Leader", Source = "Output", }},
Input2 = Input {{ SourceOp = "{name}_Box_Shape", Source = "Output", }},
}}, }},
'''
        marker = re.search(r'Tools\s*=\s*ordered\(\)\s*\{', text)
        text = text[:marker.end()]+'\n'+nodes+text[marker.end():]
        put('_Box', 'Input', f'SourceOp = "{name}_Label_Shapes", Source = "Output",')
    shadow = bool(spec.get('shadow', False))
    if shadow:
        # Soft drop shadow under the box (not the leader): a black copy of the box shape, moved
        # down-right, rendered on the same 1000x600 canvas, blurred, merged under the box.
        # It sits inside the label, so it pops and fades with it.
        dx_s, dy_s, opacity, blur = SHADOW['offset'][0]/1000, SHADOW['offset'][1]/1000, SHADOW['opacity'], SHADOW['blur']
        shape = tool_block(text, name+'_Box_Shape').replace(name+'_Box_Shape', name+'_Shadow_Shape', 1)
        shape = re.sub(r'ViewInfo\s*=\s*OperatorInfo\s*\{\s*Pos\s*=\s*\{[^}]*\}\s*\}\s*,?', '', shape)
        nodes = shape.rstrip().rstrip(',') + ',\n' + f'''{name}_Shadow_Render = sRender {{ NameSet = true, Inputs = {{
Width = Input {{ Value = 1000, }}, Height = Input {{ Value = 600, }}, UseFrameFormatSettings = Input {{ Value = 0, }},
Input = Input {{ SourceOp = "{name}_Shadow_Shape", Source = "Output", }},
}}, }},
{name}_Shadow_Blur = Blur {{ NameSet = true, Inputs = {{
XBlurSize = Input {{ Value = {blur:g}, }},
Input = Input {{ SourceOp = "{name}_Shadow_Render", Source = "Output", }},
}}, }},
{name}_Box_Shadowed = Merge {{ NameSet = true, Inputs = {{
Background = Input {{ SourceOp = "{name}_Shadow_Blur", Source = "Output", }},
Foreground = Input {{ SourceOp = "{name}_Box", Source = "Output", }},
}}, }},
'''
        marker = re.search(r'Tools\s*=\s*ordered\(\)\s*\{', text)
        text = text[:marker.end()]+'\n'+nodes+text[marker.end():]
        for key, body in (('Red', 'Value = 0,'), ('Green', 'Value = 0,'), ('Blue', 'Value = 0,'),
                          ('Opacity', f'Value = {opacity:g},'), ('Solid', 'Value = 1,'),
                          ('Translate.X', f'Value = {dx_s:g},'), ('Translate.Y', f'Value = {dy_s:g},')):
            put('_Shadow_Shape', key, body)
        put('_Label', 'Background', f'SourceOp = "{name}_Box_Shadowed", Source = "Output",')
    report = dict(group=name, template_group=source, station_detail_px=list(spec['station_detail_px']),
                  station_world=[sx, sy], offset_px=[ox, oy], offset_canvas_px=[ox, oy], offset_world=[dx, dy],
                  pivot=pivot, keys=label_keys, dot_keys=dot_keys, leader=leader, shadow=shadow, follow_camera=follow, box_px=[bw, bh], box_canvas=[bw, bh],
                  leader_points_px=[[sx0, sy0], [ex, ey]] if leader else None,
                  scale_factor=spec['scale'], plane_scale=size, pop=f-6, settled=f+4,
                  label_centre_world_at_roll_0=[sx+dx, sy+dy], dot_z=.00207, label_z=.01)
    return '{ Tools = ordered() {\n'+text+'\n} }\n', report
