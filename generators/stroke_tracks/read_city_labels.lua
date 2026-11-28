-- Read live city labels for the label placer (frames page). Run through fusion_run with args:
--   groups  list of label groups, e.g. { 'QAT_City_Doha', 'QAT_City_Salwa' }
--   frame   comp frame whose camera roll the page shows
-- Per group: station (world), plane scale, box size (label-canvas px), Arabic text,
-- current offset (label-canvas px, x right / y up, parsed from the _Plane expressions),
-- the hand shifts inside the label canvas (px), the label's size keys, and leader state.
-- Label-canvas px: 1000 px = the plane's width; world = px * scale / 1000.
function(ctx)
  local c, a = ctx.comp, ctx.args
  local cam = assert(c:FindTool('Camera3D1'), 'missing Camera3D1')
  local out = { frame = a.frame, roll = cam:GetInput('Transform3DOp.Rotate.Z', a.frame), labels = {} }
  for _, g in ipairs(a.groups) do
    local function T(suffix) return assert(c:FindTool(g .. suffix), 'missing ' .. g .. suffix) end
    local plane, dot, box, pop, text = T('_Plane'), T('_Dot_Plane'), T('_Box_Shape'), T('_Pop'), T('_Text')
    -- Sizes at the requested frame: labels that follow the camera are smaller when it is close.
    -- base_scale is the size without that factor (what the builder takes).
    local f = a.frame
    local S = plane:GetInput('Transform3DOp.Scale.X', f)
    local sexpr = plane['Transform3DOp.Scale.X']:GetExpression()
    local base = sexpr and tonumber(sexpr:match('^(%-?[%d%.]+)')) or S
    local piv = T('_Dot_Pop'):GetInput('Pivot')
    local sx = dot:GetInput('Transform3DOp.Translate.X', f) + (piv[1] - 0.5) * S
    local sy = dot:GetInput('Transform3DOp.Translate.Y', f) + (piv[2] - 0.5) * 0.6 * S
    -- expression: "<anchor> + cos(r) * <dx> - sin(r) * <dy>" / "<anchor> + sin(r) * <dx> + cos(r) * <dy>"
    local num = '(%-?[%d%.]+)'
    local ex = plane['Transform3DOp.Translate.X']:GetExpression() or ''
    local ey = plane['Transform3DOp.Translate.Y']:GetExpression() or ''
    -- offsets are plain numbers, or "(<number> * <camera factor>)" on labels that follow the camera
    local axv, dx, dy = ex:match('^' .. num .. ' %+ cos%b() %* %(?' .. num .. '.- %- sin%b() %* %(?' .. num)
    local ayv = ey:match('^' .. num .. ' %+')
    local cen = pop:GetInput('Center')
    local ok, co = pcall(function() return text:GetInput('CharacterOffset') end)
    co = (ok and co) or { 0, 0 }
    local keys = {}
    local o = pop.Size:GetConnectedOutput()
    if o then
      for f, k in pairs(o:GetTool():GetKeyFrames()) do keys[#keys + 1] = { f, type(k) == 'table' and k[1] or k } end
      table.sort(keys, function(p, q) return p[1] < q[1] end)
    end
    out.labels[#out.labels + 1] = {
      group = g, text = text:GetInput('StyledText'),
      station = { sx, sy }, scale = S, base_scale = base,
      box = { box:GetInput('Width') * 1000, box:GetInput('Height') * 1000 },
      -- anchor in the expression vs the station: should be 0, 0 (reported to catch odd labels)
      anchor_error = axv and { tonumber(axv) - sx, tonumber(ayv) - sy } or nil,
      offset = dx and { tonumber(dx) * 1000 / base, tonumber(dy) * 1000 / base } or nil,
      expression = { ex, ey },
      -- shifts of the box inside the label canvas, px (x right, y up)
      shift = {
        pop_center = { (cen[1] - 0.5) * 1000, (cen[2] - 0.5) * 600 },
        box_translate = { (box:GetInput('Translate.X') or 0) * 1000, (box:GetInput('Translate.Y') or 0) * 1000 },
        text_offset = { co[1] * 1000, co[2] * 1000 },
      },
      size_spline = o and o:GetTool().Name or nil,
      size_keys = keys,
      leader = c:FindTool(g .. '_Leader') ~= nil,
      -- false for a second label that reuses another group's dot (its dot stays at size 0)
      dot_visible = (function()
        local o = T('_Dot_Pop').Size:GetConnectedOutput()
        if not o then return true end
        for _, k in pairs(o:GetTool():GetKeyFrames()) do if (type(k) == 'table' and k[1] or k) > 0 then return true end end
        return false
      end)(),
      shadow = c:FindTool(g .. '_Shadow_Shape') ~= nil,
    }
  end
  return out
end
