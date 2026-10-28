-- Put live city labels beside their dots on a named side (same rule as
-- kit/uae_native.py label_offset). Run through the fusion_run MCP tool with args:
--   labels  list of { group = 'UAE_City_Fujairah', side = 'n', gap = 8 }
--           side: n s e w ne nw se sw; gap: px between the dot ring and the box
--           (label canvas px, 1000 = the plane's width; default 8)
-- Reads each label's live box size, so boxes resized by hand stay beside their dot.
-- Rewrites <group>_Plane Translate X/Y expressions (station + camera-roll rotation of
-- the offset) and <group>_Pop Pivot (the station on the label canvas).
function(ctx)
  local c, a = ctx.comp, ctx.args
  local RING = 26  -- dot ring outer radius in canvas px (46 px ring + border)
  local SIDES = { n = { 0, 1 }, s = { 0, -1 }, e = { 1, 0 }, w = { -1, 0 },
                  ne = { 1, 1 }, nw = { -1, 1 }, se = { 1, -1 }, sw = { -1, -1 } }
  local rot = 'Camera3D1.Transform3DOp.Rotate.Z * pi / 180'
  local out = {}
  for _, l in ipairs(a.labels) do
    local g = l.group
    local function T(suffix) return assert(c:FindTool(g .. suffix), 'missing ' .. g .. suffix) end
    local plane, dot, box = T('_Plane'), T('_Dot_Plane'), T('_Box_Shape')
    local side = assert(SIDES[l.side], g .. ': bad side ' .. tostring(l.side))
    local gap = l.gap or 8
    local S = plane:GetInput('Transform3DOp.Scale.X')
    local bw, bh = box:GetInput('Width') * 1000, box:GetInput('Height') * 1000
    local ox, oy
    if side[1] ~= 0 and side[2] ~= 0 then
      local d = (RING + gap) / math.sqrt(2)
      ox, oy = side[1] * (bw / 2 + d), side[2] * (bh / 2 + d)
    else
      ox, oy = side[1] * (bw / 2 + RING + gap), side[2] * (bh / 2 + RING + gap)
    end
    -- Station: the dot sits at its Dot_Pop pivot on a 1000 x 600 canvas.
    local piv = T('_Dot_Pop'):GetInput('Pivot')
    local sx = dot:GetInput('Transform3DOp.Translate.X') + (piv[1] - 0.5) * S
    local sy = dot:GetInput('Transform3DOp.Translate.Y') + (piv[2] - 0.5) * 0.6 * S
    local dx, dy = ox * S / 1000, oy * S / 1000
    plane['Transform3DOp.Translate.X']:SetExpression(string.format('%.10f + cos(%s) * %.10f - sin(%s) * %.10f', sx, rot, dx, rot, dy))
    plane['Transform3DOp.Translate.Y']:SetExpression(string.format('%.10f + sin(%s) * %.10f + cos(%s) * %.10f', sy, rot, dx, rot, dy))
    T('_Pop').Pivot = { 0.5 - ox / 1000, 0.5 - oy / 600 }
    -- The box must stay at its canvas centre: a moved _Pop Center or Box_Shape
    -- Translate shifts the label away from where this puts it.
    local reset = {}
    local cen = T('_Pop'):GetInput('Center')
    if math.abs(cen[1] - 0.5) > 1e-6 or math.abs(cen[2] - 0.5) > 1e-6 then
      T('_Pop').Center = { 0.5, 0.5 }
      reset[#reset + 1] = string.format('_Pop Center was %.3f, %.3f', cen[1], cen[2])
    end
    for _, axis in ipairs({ 'X', 'Y' }) do
      local v = box:GetInput('Translate.' .. axis)
      if v and math.abs(v) > 1e-6 then
        box['Translate.' .. axis] = 0
        reset[#reset + 1] = string.format('Box_Shape Translate.%s was %.3f', axis, v)
      end
    end
    local text = T('_Text')
    local ok, co = pcall(function() return text:GetInput('CharacterOffset') end)
    if ok and co and (math.abs(co[1]) > 1e-6 or math.abs(co[2]) > 1e-6) then
      text.CharacterOffset = { 0, 0 }
      reset[#reset + 1] = string.format('Text CharacterOffset was %.3f, %.3f', co[1], co[2])
    end
    out[#out + 1] = string.format('%s %s: box %.0fx%.0f px, offset %.1f, %.1f px%s', g, l.side, bw, bh, ox, oy,
      #reset > 0 and ' (reset: ' .. table.concat(reset, '; ') .. ')' or '')
  end
  return out
end
