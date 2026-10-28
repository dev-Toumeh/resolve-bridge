-- Build one counter (counter.py's 10 nodes) node by node, for when comp:Paste refuses
-- (it returned false on 2026-10-27 while AddTool worked). fusion_run with args:
--   name, lines (the number column text), n (line count), start, finish, out, unit, x, y,
--   scale, pitch, float, shadowz, merge (the country's Merge3D, default Merge3D1).
-- Group it afterwards with group_counter.py + group_counter.lua (one output: _Move).
function(ctx)
  local comp, a = ctx.comp, ctx.args
  local g = a.name .. "_Counter"
  local made = {}
  local flow = comp.CurrentFrame and comp.CurrentFrame.FlowView
  local function add(kind, suffix, inputs)
    -- nothing selected, or Fusion joins the new node to the selected one with a stray Merge
    -- (2026-10-27: Merge5 showed the number column a second time over the frame)
    if flow then flow:Select() end
    local t = comp:AddTool(kind, -32768, -32768)
    t:SetAttrs({ TOOLS_Name = g .. "_" .. suffix })
    for k, v in pairs(inputs or {}) do t:SetInput(k, v) end
    made[#made + 1] = t
    return t
  end
  -- keys {frame, value}; flat handles a third of the way to the neighbours (relative, as
  -- SetKeyFrames takes them); delete the key AddModifier puts at the playhead
  local function animate(tool, input, keys, kind)
    tool:AddModifier(input, kind or "BezierSpline")
    local spline = tool[input]:GetConnectedOutput():GetTool()
    local set = {}
    for i, k in ipairs(keys) do
      local key = { k[2] }
      if keys[i - 1] then key.LH = { (keys[i - 1][1] - k[1]) / 3, 0 } end
      if keys[i + 1] then key.RH = { (keys[i + 1][1] - k[1]) / 3, 0 } end
      set[k[1]] = key
    end
    spline:DeleteKeyFrames(-100000, 100000)
    spline:SetKeyFrames(set, true)
    for f in pairs(spline:GetKeyFrames() or {}) do
      if type(f) == "number" and not set[f] then spline:DeleteKeyFrames(f - 0.5, f + 0.5) end
    end
    return spline
  end
  local ok, err = pcall(function()
    local canvas = { UseFrameFormatSettings = 0, Width = 1200, Height = 600 }
    local function with(t, more) local r = {} for k, v in pairs(t) do r[k] = v end for k, v in pairs(more) do r[k] = v end return r end
    local numbers = add("TextPlus", "Numbers", with(canvas, { StyledText = a.lines, Font = "Open Sans", Style = "Bold", Size = 0.2 }))
    local window = add("RectangleMask", "Window", { UseFrameFormatSettings = 0, MaskWidth = 1200, MaskHeight = 600,
      Center = { 0.5, 0.5 }, Width = 1.2, Height = 0.18, SoftEdge = 0.02 })  -- tall enough for a comma tail
    numbers:ConnectInput("EffectMask", window)
    -- scroll: Center through an XYPath, its Y keyed from the first line to the last
    numbers:AddModifier("Center", "XYPath")
    local path = numbers.Center:GetConnectedOutput():GetTool()
    path:SetAttrs({ TOOLS_Name = g .. "_Scroll" })
    path:SetInput("X", 0.62)
    local first = 0.5 - (a.n - 1) / 2 * a.pitch
    local last = 0.5 + (a.n - 1) / 2 * a.pitch
    local sy = animate(path, "Y", { { a.start, first }, { a.finish, last } })
    sy:SetAttrs({ TOOLS_Name = g .. "_ScrollY" })
    local unit = add("TextPlus", "Unit", with(canvas, { StyledText = a.unit, Font = "Damascus", Style = "Bold", Size = 0.17, Center = { 0.24, 0.5 } }))
    local join = add("Merge", "Join")
    join:ConnectInput("Background", numbers)
    join:ConnectInput("Foreground", unit)
    local empty = add("Background", "Empty", { UseFrameFormatSettings = 0, Width = 16, Height = 8, TopLeftAlpha = 0 })
    -- gate: outside the counter's frames only the tiny Empty is built
    local gate = add("Dissolve", "Gate")
    gate:ConnectInput("Background", empty)
    gate:ConnectInput("Foreground", join)
    local gm = animate(gate, "Mix", { { a.start - 7, 0 }, { a.start - 6, 1 }, { a.out + 6, 1 }, { a.out + 7, 0 } })
    gm:SetAttrs({ TOOLS_Name = g .. "_GateMix" })
    local tshadow = add("Shadow", "TextShadow", { Softness = 0.006, Alpha = 0.6 })
    tshadow:ConnectInput("Input", gate)
    local blur = add("Blur", "Blur", { XBlurSize = 26 })
    blur:ConnectInput("Input", gate)
    local fade = { { a.start - 6, 0 }, { a.start, 1 }, { a.out, 1 }, { a.out + 6, 0 } }
    local plane = add("ImagePlane3D", "Plane", { ["Transform3DOp.Translate.Z"] = a.float, ["Transform3DOp.Scale.X"] = a.scale })
    plane:ConnectInput("MaterialInput", tshadow)
    animate(plane, "MtlStdInputs.Diffuse.Opacity", fade):SetAttrs({ TOOLS_Name = g .. "_Fade" })
    -- the shadow lies on the map, pushed down-right by the float height; black via the diffuse colour
    local sp = add("ImagePlane3D", "ShadowPlane", { ["Transform3DOp.Translate.X"] = 0.5 * a.float,
      ["Transform3DOp.Translate.Y"] = -0.6 * a.float, ["Transform3DOp.Translate.Z"] = a.shadowz,
      ["Transform3DOp.Scale.X"] = a.scale, ["MtlStdInputs.Diffuse.Color.Red"] = 0,
      ["MtlStdInputs.Diffuse.Color.Green"] = 0, ["MtlStdInputs.Diffuse.Color.Blue"] = 0 })
    sp:ConnectInput("MaterialInput", blur)
    local sfade = {}
    for i, k in ipairs(fade) do sfade[i] = { k[1], k[2] * 0.65 } end
    animate(sp, "MtlStdInputs.Diffuse.Opacity", sfade):SetAttrs({ TOOLS_Name = g .. "_ShadowFade" })
    -- the board: one Merge3D holding both planes; its Translate X/Y, Scale and Rotate Z move
    -- the counter and its shadow together (the planes sit relative to it)
    local move = add("Merge3D", "Move", { ["Transform3DOp.Translate.X"] = a.x, ["Transform3DOp.Translate.Y"] = a.y })
    move:ConnectInput("SceneInput1", sp)
    move:ConnectInput("SceneInput2", plane)
    -- into the country's Merge3D like the cities and trains (a.merge, default Merge3D1);
    -- the camera and render there draw it, so the counter shares no node with another
    local m3 = comp:FindTool(a.merge or "Merge3D1")
    local slot = 1
    while m3["SceneInput" .. slot] and m3["SceneInput" .. slot]:GetConnectedOutput() do slot = slot + 1 end
    m3:ConnectInput("SceneInput" .. slot, move)
    -- tidy: a block left of the Merge3D
    local fv = comp.CurrentFrame and comp.CurrentFrame.FlowView
    if fv then
      local x0, y0 = fv:GetPos(m3)
      x0, y0 = (x0 or 0) - 6, (y0 or 0) - 3
      local place = { { numbers, 0, 0 }, { window, 0, -1 }, { unit, 0, 1 }, { join, 1, 0 }, { empty, 1, -1 },
        { gate, 2, 0 }, { tshadow, 3, 0 }, { blur, 3, 1 }, { plane, 4, 0 }, { sp, 4, 1 }, { move, 5, 0.5 } }
      for _, p in ipairs(place) do fv:SetPos(p[1], x0 + p[2], y0 + p[3]) end
    end
  end)
  if not ok then
    for _, t in ipairs(made) do pcall(function() t:Delete() end) end
    error("counter build failed, removed what was made: " .. tostring(err))
  end
  return { made = #made, name = g }
end
