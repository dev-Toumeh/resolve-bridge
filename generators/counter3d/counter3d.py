#!/usr/bin/env python3
"""Counter3D: a reusable rolling-digit counter on a 3D plane that lives in the map scene.

Rebuilt from the user's Kuwait oil counter (project "الكويت", group `kuait_oil_state` on
`kuwait_oil_state_plan`): rolling digits behind a soft window, shadows, a fade, sitting on a
plane in the 3D scene so it moves with the camera. Made flexible:

- any value: one rolling 0-9 column per digit (odometer), thousands separators, 0-2 decimals;
- an ease-out count (fast, then the last digits settle), a colour flash as it lands;
- unit text left or right of the number (كم, مليون, ...), its own font;
- the plane follows the camera: zooms and pans with the map, turns with the camera's heading
  (Follow Heading), can stand up toward the camera (Face Camera), can keep its screen size
  (Keep Screen Size);
- an optional image input (icon, e.g. the oil barrels) with its own place, size and fade-in.

Every setting is a published control on the group (pages Counter, Look, 3D). The maths lives
in hidden inputs on `<G>_Ctrl`, so each Text+ only reads finished numbers.

    counter3d.py SAU_North --value 2750 --start 280 --end 316 --out 380 --pos -0.34 0.22
        [--unit كم] [--decimals 0] [--camera Camera3D1] [--dest DIR]

Writes <dest>/counter3d_<name>.setting with group <name>_Counter3D. Connect the map's camera
to its Camera input; output 1 is the counter rendered with that camera (frame size, transparent):
merge it over the map render in 2D. Output 2 is the flat image.
"""
import argparse
from pathlib import Path

KIT = Path.home() / 'edit-projects/project2/shorts/gulf_trains_lines/kit'

# Canvas: small on purpose (a 3D texture; every Text+ renders at this size).
CANVAS = (1200, 600)


def places(value, decimals):
    """Digit columns, as powers of ten: only those the value needs (2750 -> 10^0..10^3).
    Fewer Text+ nodes keep playback light; the Decimals control can lower, not raise, them."""
    digits = len(str(int(abs(value)))) if abs(value) >= 1 else 1
    return list(range(-decimals, digits))


def pid(p):
    return f'm{-p}' if p < 0 else str(p)


def q(s):
    """Quote for .setting text."""
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def clamp01(x):
    return f'math.min(1, math.max(0, {x}))'


class Counter:
    def __init__(self, name, camera='Camera3D1', places=range(0, 4)):
        self.g = f'{name}_Counter3D'
        self.c = f'{self.g}_Ctrl'
        self.cam = camera
        self.places = list(places)
        self.tools = []

    def C(self, i):
        return f'{self.c}.{i}'

    # ---- controls -------------------------------------------------------------------------
    def controls(self, a):
        C = self.C
        W, H = CANVAS
        visible = [  # id, label, kind, default, page, extra
            ('CValue', 'Value', 'num', a.value, 'Counter', 'INP_MinScale = 0, INP_MaxScale = 10000,'),
            ('CDec', 'Decimals', 'int', a.decimals, 'Counter', 'INP_MinScale = 0, INP_MaxScale = 2, INP_MinAllowed = 0, INP_MaxAllowed = 2,'),
            ('CStart', 'Count Start', 'int', a.start, 'Counter', 'INP_MinScale = 0, INP_MaxScale = 5000,'),
            ('CEnd', 'Count End', 'int', a.end, 'Counter', 'INP_MinScale = 0, INP_MaxScale = 5000,'),
            ('CSettle', 'Settle (ease out)', 'num', 3, 'Counter', 'INP_MinScale = 1, INP_MaxScale = 6, INP_MinAllowed = 1,'),
            ('CIn', 'Fade In Start', 'int', a.start - 6, 'Counter', 'INP_MinScale = 0, INP_MaxScale = 5000,'),
            ('CInLen', 'Fade In Length', 'num', 6, 'Counter', 'INP_MinScale = 1, INP_MaxScale = 30, INP_MinAllowed = 1,'),
            ('COut', 'Fade Out Start', 'int', a.out, 'Counter', 'INP_MinScale = 0, INP_MaxScale = 5000,'),
            ('COutLen', 'Fade Out Length', 'num', 6, 'Counter', 'INP_MinScale = 1, INP_MaxScale = 30, INP_MinAllowed = 1,'),
            ('CUnit', 'Unit', 'text', a.unit, 'Counter', ''),
            ('CUnitRight', 'Unit On Right', 'check', 0, 'Counter', ''),
            ('CSep', 'Thousands Separator', 'text', ',', 'Counter', ''),
            ('CPoint', 'Decimal Point', 'text', '.', 'Counter', ''),
            ('CFont', 'Digits Font', 'text', 'Open Sans', 'Look', ''),
            ('CStyle', 'Digits Style', 'text', 'Bold', 'Look', ''),
            ('CUnitFont', 'Unit Font', 'text', 'Damascus', 'Look', ''),
            ('CUnitStyle', 'Unit Style', 'text', 'Bold', 'Look', ''),
            ('CSize', 'Text Size', 'num', 0.2, 'Look', 'INP_MinScale = 0.05, INP_MaxScale = 0.5,'),
            ('CUnitSize', 'Unit Size', 'num', 0.17, 'Look', 'INP_MinScale = 0.05, INP_MaxScale = 0.5,'),
            ('CDigitW', 'Digit Spacing', 'num', 0.062, 'Look', 'INP_MinScale = 0.02, INP_MaxScale = 0.15,'),
            ('CSepW', 'Separator Spacing', 'num', 0.03, 'Look', 'INP_MinScale = 0, INP_MaxScale = 0.1,'),
            ('CUnitW', 'Unit Width', 'num', 0.13, 'Look', 'INP_MinScale = 0, INP_MaxScale = 0.5,'),
            ('CUnitGap', 'Unit Gap', 'num', 0.04, 'Look', 'INP_MinScale = 0, INP_MaxScale = 0.2,'),
            ('CRoll', 'Roll Travel', 'num', 0.22, 'Look', 'INP_MinScale = 0.1, INP_MaxScale = 1,'),
            ('CWindow', 'Window Height', 'num', 0.28, 'Look', 'INP_MinScale = 0.1, INP_MaxScale = 1,'),
            ('CWindowSoft', 'Window Softness', 'num', 0.025, 'Look', 'INP_MinScale = 0, INP_MaxScale = 0.3,'),
            ('CFlash', 'Landing Flash', 'num', 1, 'Look', 'INP_MinScale = 0, INP_MaxScale = 1,'),
            ('CFlashLen', 'Flash Length', 'num', 8, 'Look', 'INP_MinScale = 1, INP_MaxScale = 30, INP_MinAllowed = 1,'),
            ('CShadow', 'Shadow Strength', 'num', 1, 'Look', 'INP_MinScale = 0, INP_MaxScale = 2,'),
            ('CShadowBlur', 'Shadow Softness', 'num', 26, 'Look', 'INP_MinScale = 0, INP_MaxScale = 60,'),
            ('CIconX', 'Icon X', 'num', 0.12, 'Look', 'INP_MinScale = 0, INP_MaxScale = 1,'),
            ('CIconY', 'Icon Y', 'num', 0.5, 'Look', 'INP_MinScale = 0, INP_MaxScale = 1,'),
            ('CIconSize', 'Icon Size', 'num', 0.15, 'Look', 'INP_MinScale = 0, INP_MaxScale = 1,'),
            ('CIconIn', 'Icon Fade In', 'int', a.start - 6, 'Look', 'INP_MinScale = 0, INP_MaxScale = 5000,'),
            ('CPosX', 'Map X', 'num', a.pos[0], '3D', 'INP_MinScale = -1, INP_MaxScale = 1,'),
            ('CPosY', 'Map Y', 'num', a.pos[1], '3D', 'INP_MinScale = -1, INP_MaxScale = 1,'),
            ('CPosZ', 'Float Height', 'num', 0.04, '3D', 'INP_MinScale = 0, INP_MaxScale = 0.15,'),
            ('CLightX', 'Shadow Direction X', 'num', 0.5, '3D', 'INP_MinScale = -2, INP_MaxScale = 2,'),
            ('CLightY', 'Shadow Direction Y', 'num', -0.6, '3D', 'INP_MinScale = -2, INP_MaxScale = 2,'),
            ('CScale', 'Plane Size', 'num', a.scale, '3D', 'INP_MinScale = 0, INP_MaxScale = 1,'),
            ('CRot', 'Rotation', 'num', 0, '3D', 'INP_MinScale = -180, INP_MaxScale = 180,'),
            ('CFollow', 'Follow Heading', 'num', 1, '3D', 'INP_MinScale = 0, INP_MaxScale = 1,'),
            ('CFace', 'Face Camera', 'num', 0, '3D', 'INP_MinScale = 0, INP_MaxScale = 1,'),
            ('CKeep', 'Keep Screen Size', 'num', 0, '3D', 'INP_MinScale = 0, INP_MaxScale = 1,'),
            ('CRef', 'Keep Size Distance', 'num', 1.25, '3D', 'INP_MinScale = 0.1, INP_MaxScale = 5,'),
            ('CPop', 'Pop In', 'num', 0.15, '3D', 'INP_MinScale = 0, INP_MaxScale = 0.5,'),
        ]
        colors = [('CBase', 'Text Color', (1, 1, 1)), ('CAcc', 'Flash Color', a.accent)]

        # hidden inputs: the shared maths
        cam = self.cam
        T = lambda ax: f'{cam}.Transform3DOp.Translate.{ax}'
        Tg = lambda ax: f'{cam}.Transform3DOp.Target.{ax}'
        hidden = {
            # displayed amount in units of the last shown decimal, eased out, exact at Count End
            'CNow': (f': local p = {clamp01(f"(time - {C("CStart")}) / math.max(1, {C("CEnd")} - {C("CStart")})")}; '
                     f'local t = math.floor({C("CValue")} * 10 ^ {C("CDec")} + 0.5); '
                     f'return t * (1 - (1 - p) ^ {C("CSettle")})'),
            'CFade': (f': local a = {clamp01(f"(time - {C("CIn")}) / {C("CInLen")}")}; '
                      f'local b = {clamp01(f"(time - {C("COut")}) / {C("COutLen")}")}; return a * (1 - b)'),
            'CIconFade': f': return {clamp01(f"(time - {C("CIconIn")}) / {C("CInLen")}")}',
            'CPopNow': (f': local a = {clamp01(f"(time - {C("CIn")}) / {C("CInLen")}")}; '
                        f'return 1 - {C("CPop")} * (1 - a * a * (3 - 2 * a))'),
            # flash: rises over Flash Length to Count End, falls over twice that
            'CFl': (f': local d = time - {C("CEnd")}; local L = {C("CFlashLen")}; local f = 0; '
                    f'if d > -L and d <= 0 then f = 1 + d / L elseif d > 0 then f = math.max(0, 1 - d / (2 * L)) end; '
                    f'return {C("CFlash")} * f * f * (3 - 2 * f)'),
            # camera to plane distance, horizontal and vertical
            'CDist': (f': return math.sqrt(({T("X")} - {C("CPosX")}) ^ 2 + ({T("Y")} - {C("CPosY")}) ^ 2 + '
                      f'({T("Z")} - {C("CPosZ")}) ^ 2)'),
            'CHeading': (f': if {cam}.Transform3DOp.UseTarget == 1 then '
                         f'return -math.deg(math.atan2({Tg("X")} - {T("X")}, {Tg("Y")} - {T("Y")})) end; '
                         f'return {cam}.Transform3DOp.Rotate.Z'),
            'CTilt': (f': return math.deg(math.atan2(math.sqrt(({T("X")} - {C("CPosX")}) ^ 2 + ({T("Y")} - {C("CPosY")}) ^ 2), '
                      f'math.max(0.0001, {T("Z")} - {C("CPosZ")})))'),
        }
        for p in self.places:
            k = f'({p} + {C("CDec")})'
            hidden[f'CQ{pid(p)}'] = f': local k = {k}; if k < 0 then return 0 end; return math.floor({C("CNow")} / 10 ^ k)'
            # roll fraction: the last shown digit rolls continuously; a higher digit rolls while
            # every digit below it goes from 9 to 0 (true odometer)
            hidden[f'CR{pid(p)}'] = (f': local k = {k}; if k < 0 then return 0 end; local n = {C("CNow")}; '
                                     f'if k == 0 then return n - math.floor(n) end; local u = 10 ^ k; '
                                     f'local lo = n - math.floor(n / u) * u; return {clamp01("lo - (u - 1)")}')
            vis = '1' if p <= 0 else f'math.min(1, {C(f"CQ{pid(p)}")} + {C(f"CR{pid(p)}")})'
            hidden[f'CV{pid(p)}'] = f': if {k} < 0 then return 0 end; return {vis}'
        # layout, right to left: each element's width; the number's right edge CRight
        self.elements = []  # (kind, place, width expression)
        for p in self.places:
            self.elements.append(('digit', p, f'{C(f"CV{pid(p)}")} * {C("CDigitW")}'))
            if p == -1:
                self.elements.append(('point', p, f'({C("CDec")} > 0 and {C("CSepW")} or 0)'))
            if p in (2, 5) and p + 1 in self.places:
                self.elements.append(('sep', p + 1, f'{C(f"CV{pid(p + 1)}")} * {C("CSepW")}'))
        hidden['CW'] = ': return ' + ' + '.join(w for _, _, w in self.elements)
        hidden['CRight'] = (f': local tw = {C("CW")} + {C("CUnitGap")} + {C("CUnitW")}; local left = 0.5 - tw / 2; '
                            f'if {C("CUnitRight")} > 0.5 then return left + {C("CW")} end; '
                            f'return left + {C("CUnitW")} + {C("CUnitGap")} + {C("CW")}')
        hidden['CUnitX'] = (f': if {C("CUnitRight")} > 0.5 then return {C("CRight")} + {C("CUnitGap")} + {C("CUnitW")} / 2 end; '
                            f'return {C("CRight")} - {C("CW")} - {C("CUnitGap")} - {C("CUnitW")} / 2')

        lines, values = [], []
        for cid, label, kind, default, page, extra in visible:
            dtype, ctrl = {'num': ('Number', 'ScrewControl'), 'int': ('Number', 'ScrewControl'),
                           'text': ('Text', 'TextEditControl'), 'check': ('Number', 'CheckboxControl')}[kind]
            more = 'INP_Integer = true, ' if kind in ('int', 'check') else ''
            more += 'TEC_Lines = 1, ' if kind == 'text' else f'INP_Default = {default:g}, '
            lines.append(f'{cid} = {{ LINKS_Name = {q(label)}, LINKID_DataType = "{dtype}", '
                         f'INPID_InputControl = "{ctrl}", {more}{extra} ICS_ControlPage = "{page}", }},')
            values.append(f'{cid} = Input {{ Value = {q(default) if kind == "text" else f"{default:g}"}, }},')
        for cid, label, rgb in colors:
            for i, (ch, v) in enumerate(zip(('R', 'G', 'B'), rgb)):
                lines.append(f'{cid}{ch} = {{ {"LINKS_Name = " + q(label) + ", " if i == 0 else ""}LINKID_DataType = "Number", '
                             f'INPID_InputControl = "ColorControl", IC_ControlGroup = {1 + colors.index((cid, label, rgb))}, '
                             f'IC_ControlID = {i}, INP_Default = {v:g}, ICS_ControlPage = "Look", }},')
                values.append(f'{cid}{ch} = Input {{ Value = {v:g}, }},')
        for cid, expr in hidden.items():
            lines.append(f'{cid} = {{ LINKS_Name = {q(cid)}, LINKID_DataType = "Number", INPID_InputControl = "SliderControl", '
                         f'IC_Visible = false, INP_Passive = true, ICS_ControlPage = "Calc", }},')
            values.append(f'{cid} = Input {{ Expression = {q(expr)}, }},')
        self.published = [(cid, label) for cid, label, *_ in visible] + \
            [(f'{cid}{ch}', label if ch == 'R' else f'{label} {ch}') for cid, label, _ in colors for ch in 'RGB']
        body = (f'Inputs = {{ Width = Input {{ Value = 8, }}, Height = Input {{ Value = 8, }}, '
                f'UseFrameFormatSettings = Input {{ Value = 0, }}, TopLeftAlpha = Input {{ Value = 0, }}, '
                + ' '.join(values) + ' }, UserControls = ordered() { ' + ' '.join(lines) + ' },')
        self.tool('Ctrl', 'Background', body, (0, -2))

    # ---- nodes -----------------------------------------------------------------------------
    def tool(self, suffix, kind, body, pos):
        name = f'{self.g}_{suffix}'
        self.tools.append(f'{name} = {kind} {{ NameSet = true, {body} '
                          f'ViewInfo = OperatorInfo {{ Pos = {{ {pos[0] * 110}, {pos[1] * 33} }} }}, }},')
        return name

    def text(self, suffix, styled, center, pos, font='CFont', style='CStyle', size='CSize', alpha=None):
        C = self.C
        W, H = CANVAS
        body = (f'Inputs = {{ Width = Input {{ Value = {W}, }}, Height = Input {{ Value = {H}, }}, '
                f'UseFrameFormatSettings = Input {{ Value = 0, }}, '
                f'StyledText = Input {{ Expression = {q(styled)}, }}, '
                f'Center = Input {{ Expression = {q(center)}, }}, '
                f'Font = Input {{ Expression = {q(C(font))}, }}, Style = Input {{ Expression = {q(C(style))}, }}, '
                f'Size = Input {{ Expression = {q(C(size))}, }}, '
                + (f'Alpha1 = Input {{ Expression = {q(alpha)}, }}, ' if alpha else '') + '},')
        return self.tool(suffix, 'TextPlus', body, pos)

    def plane(self, suffix, inputs, material, pos):
        body = ' '.join(f'["{k}"] = Input {{ Expression = {q(": return " + v)}, }},' for k, v in inputs.items())
        return self.tool(suffix, 'ImagePlane3D',
                         f'Inputs = {{ {body} ["Transform3DOp.ScaleLock"] = Input {{ Value = 1, }}, '
                         f'MaterialInput = Input {{ SourceOp = "{material}", Source = "Output", }}, }},', pos)

    def multimerge(self, suffix, bg, layers, pos):
        order = ', '.join(str(i + 1) for i in range(1, len(layers)))
        body = (f'Inputs = {{ LayerOrder = Input {{ Value = ScriptVal {{ {{ [0] = 1, {order} }} }}, }}, '
                f'Background = Input {{ SourceOp = "{bg}", Source = "Output", }}, '
                + ' '.join(f'["Layer{i + 1}.Foreground"] = Input {{ SourceOp = "{n}", Source = "Output", }},'
                           for i, n in enumerate(layers)) + ' },')
        return self.tool(suffix, 'MultiMerge', body, pos)

    def build(self, a):
        C = self.C
        g = self.g
        W, H = CANVAS
        self.controls(a)
        bg = self.tool('Canvas', 'Background',
                       f'Inputs = {{ Width = Input {{ Value = {W}, }}, Height = Input {{ Value = {H}, }}, '
                       f'UseFrameFormatSettings = Input {{ Value = 0, }}, TopLeftAlpha = Input {{ Value = 0, }}, }},', (0, 0))
        layers, marks = [], []  # rolling digits (inside the window); separators, point, unit (outside)
        cum = []  # widths of the elements to the right
        col = 1
        for kind, p, width in self.elements:
            x = f'{C("CRight")} - ({" + ".join(cum) if cum else "0"}) - ({width}) / 2'
            if kind == 'digit':
                P = pid(p)
                hide = f'{p} + {C("CDec")} < 0'
                lead = 'false' if p <= 0 else f'{C(f"CQ{P}")} == 0'
                cur = (f': if {hide} or {lead} then return Text("") end; '
                       f'return Text(string.format("%d", {C(f"CQ{P}")} % 10))')
                nxt = (f': if {hide} then return Text("") end; '
                       f'return Text(string.format("%d", ({C(f"CQ{P}")} + 1) % 10))')
                r = C(f'CR{P}')
                layers.append(self.text(f'D{P}', cur, f': return Point({x}, 0.5 + {r} * {C("CRoll")})', (col, 2)))
                layers.append(self.text(f'D{P}n', nxt, f': return Point({x}, 0.5 - (1 - {r}) * {C("CRoll")})', (col, 3)))
            elif kind == 'point':
                marks.append(self.text('Point', f': if {C("CDec")} > 0 then return {C("CPoint")} end; return Text("")',
                                        f': return Point({x}, 0.5)', (col, 2)))
            else:
                # hidden by text, not only alpha: Text+ draws a zero-alpha glyph's shadow and outline
                sep = f': if {C(f"CV{pid(p)}")} <= 0.001 then return Text("") end; return {C("CSep")}'
                marks.append(self.text(f'Sep{p}', sep, f': return Point({x}, 0.5)', (col, 2),
                                        alpha=C(f'CV{pid(p)}')))
            cum.append(f'({width})')
            col += 1
        digits = self.multimerge('Digits', bg, layers, (col + 1, 2))
        # mask sizes are fractions of the image width; Window Height is a fraction of its height
        window = f'{C("CWindow")} * {H / W:g}'
        soft = f'{C("CWindowSoft")} * {H / W:g}'
        mask = self.tool('Window', 'RectangleMask',
                         f'Inputs = {{ MaskWidth = Input {{ Value = {W}, }}, MaskHeight = Input {{ Value = {H}, }}, '
                         f'UseFrameFormatSettings = Input {{ Value = 0, }}, Center = Input {{ Value = {{ 0.5, 0.5 }}, }}, '
                         f'Width = Input {{ Value = 1.2, }}, Height = Input {{ Expression = {q(window)}, }}, '
                         f'SoftEdge = Input {{ Expression = {q(soft)}, }}, }},', (col + 2, 0))
        win = self.tool('Windowed', 'Merge',
                        f'Inputs = {{ Background = Input {{ SourceOp = "{bg}", Source = "Output", }}, '
                        f'Foreground = Input {{ SourceOp = "{digits}", Source = "Output", }}, '
                        f'EffectMask = Input {{ SourceOp = "{mask}", Source = "Mask", }}, }},', (col + 2, 2))
        unit = self.text('Unit', f': return {C("CUnit")}', f': return Point({C("CUnitX")}, 0.5)', (col + 2, 4),
                         font='CUnitFont', style='CUnitStyle', size='CUnitSize')
        # outside the window, so a comma's tail is never cut off
        both = self.multimerge('Marks', win, marks + [unit], (col + 3, 2))
        def gain(c):
            base, acc = C(f'CBase{c}'), C(f'CAcc{c}')
            return q(f': return {base} + ({acc} - {base}) * {C("CFl")}')
        gains = ' '.join(f'Gain{ch} = Input {{ Expression = {gain(c)}, }},'
                         for ch, c in (('Red', 'R'), ('Green', 'G'), ('Blue', 'B')))
        shadow = C('CShadow')
        color = self.tool('Color', 'ColorGain', f'Inputs = {{ {gains} Input = Input {{ SourceOp = "{both}", Source = "Output", }}, }},', (col + 4, 2))
        # a tight soft shadow on the text itself keeps it readable; the ground shadow is its own
        # plane on the map (below), so the counter floats above it
        sh1 = self.tool('Shadow', 'Shadow',
                        f'Inputs = {{ Softness = Input {{ Value = 0.006, }}, '
                        f'Alpha = Input {{ Expression = {q(f"math.min(1, 0.6 * {shadow})")}, }}, '
                        f'Input = Input {{ SourceOp = "{color}", Source = "Output", }}, }},', (col + 5, 2))
        icon_center = q(f': return Point({C("CIconX")}, {C("CIconY")})')
        icon = self.tool('Icon', 'Merge',
                         f'Inputs = {{ Background = Input {{ SourceOp = "{sh1}", Source = "Output", }}, '
                         f'Center = Input {{ Expression = {icon_center}, }}, '
                         f'Size = Input {{ Expression = {q(C("CIconSize"))}, }}, '
                         f'Blend = Input {{ Expression = {q(C("CIconFade"))}, }}, }},', (col + 7, 2))
        # Dissolve renders only the side it shows: outside the fade nothing of the counter is built
        gate_mix = q(f': if {C("CFade")} > 0 then return 1 end; return 0')
        gate = self.tool('Gate', 'Dissolve',
                         f'Inputs = {{ Mix = Input {{ Expression = {gate_mix}, }}, '
                         f'Background = Input {{ SourceOp = "{bg}", Source = "Output", }}, '
                         f'Foreground = Input {{ SourceOp = "{icon}", Source = "Output", }}, }},', (col + 8, 2))
        T = f'{C("CScale")} * {C("CPopNow")} * (1 + {C("CKeep")} * ({C("CDist")} / {C("CRef")} - 1))'
        tilt = f'{C("CFace")} * {C("CTilt")}'
        plane_inputs = {
            'Transform3DOp.Translate.X': C('CPosX'),
            'Transform3DOp.Translate.Y': C('CPosY'),
            # lift by half the tilted plane's height so it stands on the map instead of sinking into it
            'Transform3DOp.Translate.Z': f'{C("CPosZ")} + ({T}) * {H / W:g} / 2 * math.sin(math.rad({tilt}))',
            'Transform3DOp.Rotate.X': tilt,
            'Transform3DOp.Rotate.Z': f'{C("CRot")} + {C("CFollow")} * {C("CHeading")}',
            'Transform3DOp.Scale.X': T,
            'MtlStdInputs.Diffuse.Opacity': C('CFade'),
        }
        plane = self.plane('Plane', plane_inputs, gate, (col + 9, 2))
        # ground shadow: the counter's silhouette, black and blurred, lying on the map under it,
        # pushed along the light direction by the float height (parallax shows the gap)
        fill = self.tool('ShadowFill', 'BrightnessContrast',
                         f'Inputs = {{ Gain = Input {{ Value = 0, }}, Alpha = Input {{ Value = 0, }}, '
                         f'Input = Input {{ SourceOp = "{gate}", Source = "Output", }}, }},', (col + 8, 4))
        blur = self.tool('ShadowBlur', 'Blur',
                         f'Inputs = {{ XBlurSize = Input {{ Expression = {q(C("CShadowBlur"))}, }}, '
                         f'Input = Input {{ SourceOp = "{fill}", Source = "Output", }}, }},', (col + 9, 4))
        ground = dict(plane_inputs)
        ground.update({
            'Transform3DOp.Translate.X': f'{C("CPosX")} + {C("CPosZ")} * {C("CLightX")}',
            'Transform3DOp.Translate.Y': f'{C("CPosY")} + {C("CPosZ")} * {C("CLightY")}',
            # above the flag (0.00101) and tracks (0.002), below trains (0.0025)
            'Transform3DOp.Translate.Z': '0.0022',
            'Transform3DOp.Rotate.X': '0',
            'MtlStdInputs.Diffuse.Opacity': f'{C("CFade")} * math.min(1, 0.67 * {C("CShadow")})',
        })
        shadow_plane = self.plane('ShadowPlane', ground, blur, (col + 10, 4))
        # Its own render with the map's camera (group input Camera), laid over the map render in
        # 2D. Inside the map scene its soft edges cut holes in the flag planes (the renderer is
        # Z-buffer only); here they can't. Shadow first, then the floating counter.
        scene = self.tool('Scene', 'Merge3D',
                          f'Inputs = {{ SceneInput1 = Input {{ SourceOp = "{shadow_plane}", Source = "Output", }}, '
                          f'SceneInput2 = Input {{ SourceOp = "{plane}", Source = "Output", }}, }},', (col + 11, 2))
        fw, fh = a.frame
        render = self.tool('Render', 'Renderer3D',
                           f'Inputs = {{ Width = Input {{ Value = {fw}, }}, Height = Input {{ Value = {fh}, }}, '
                           f'UseFrameFormatSettings = Input {{ Value = 0, }}, '
                           f'RendererType = Input {{ Value = FuID {{ "RendererOpenGL" }}, }}, '
                           f'SceneInput = Input {{ SourceOp = "{scene}", Source = "Output", }}, }},', (col + 12, 2))
        empty = self.tool('Empty', 'Background',
                          f'Inputs = {{ Width = Input {{ Value = {fw}, }}, Height = Input {{ Value = {fh}, }}, '
                          f'UseFrameFormatSettings = Input {{ Value = 0, }}, TopLeftAlpha = Input {{ Value = 0, }}, }},', (col + 12, 0))
        # the same gate again, so the render itself is skipped outside the counter's frames
        over = self.tool('Over', 'Dissolve',
                         f'Inputs = {{ Mix = Input {{ Expression = {gate_mix}, }}, '
                         f'Background = Input {{ SourceOp = "{empty}", Source = "Output", }}, '
                         f'Foreground = Input {{ SourceOp = "{render}", Source = "Output", }}, }},', (col + 13, 2))
        inputs = [f'{cid} = InstanceInput {{ SourceOp = "{self.c}", Source = "{cid}", Name = {q(label)}, }},'
                  for cid, label in self.published]
        inputs.insert(0, f'Icon = InstanceInput {{ SourceOp = "{icon}", Source = "Foreground", Name = "Icon", }},')
        inputs.insert(0, f'Camera = InstanceInput {{ SourceOp = "{scene}", Source = "SceneInput3", Name = "Camera", }},')
        return (f'{{ Tools = ordered() {{\n{g} = GroupOperator {{ NameSet = true,\n'
                f'\tInputs = ordered() {{ {" ".join(inputs)} }},\n'
                f'\tOutputs = {{ MainOutput1 = InstanceOutput {{ SourceOp = "{over}", Source = "Output", }}, '
                f'Output2 = InstanceOutput {{ SourceOp = "{gate}", Source = "Output", }}, }},\n'
                f'\tViewInfo = GroupInfo {{ Pos = {{ 0, 0 }} }},\n\tTools = ordered() {{\n'
                + '\n'.join(self.tools) + '\n\t},\n}\n} }\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('name')
    ap.add_argument('--value', type=float, required=True)
    ap.add_argument('--start', type=int, required=True)
    ap.add_argument('--end', type=int, required=True)
    ap.add_argument('--out', type=int, required=True, help='fade-out start frame')
    ap.add_argument('--unit', default='كم')
    ap.add_argument('--decimals', type=int, default=0, choices=(0, 1, 2))
    ap.add_argument('--pos', type=float, nargs=2, default=(0, 0), metavar=('X', 'Y'))
    ap.add_argument('--scale', type=float, default=0.25)
    ap.add_argument('--accent', type=float, nargs=3, default=(0.42, 0.85, 0.48), metavar=('R', 'G', 'B'))
    ap.add_argument('--camera', default='Camera3D1')
    ap.add_argument('--frame', type=int, nargs=2, default=(2160, 3840), metavar=('W', 'H'))
    ap.add_argument('--dest', type=Path, default=KIT)
    a = ap.parse_args()
    text = Counter(a.name, a.camera, places(a.value, a.decimals)).build(a)
    path = a.dest / f'counter3d_{a.name}.setting'
    path.write_text(text, encoding='utf-8')
    print(path)


if __name__ == '__main__':
    main()
