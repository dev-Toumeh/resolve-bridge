function(ctx)
  -- Read only (the temporary shape tools are deleted again): the camera chain,
  -- the renderer size, the line colours, and what the shape tools offer.
  local c, out = ctx.comp, {}
  local function inputs(t, filter)
    local list = {}
    for _, inp in pairs(t:GetInputList()) do
      local a = inp:GetAttrs()
      local id = a.INPS_ID or ""
      if not filter or id:lower():find(filter) then
        -- Never GetInput an image or 3D scene input: it makes Fusion evaluate
        -- the whole tree from the script, which hung the bridge (req 83).
        local dt = a.INPS_DataType or ""
        local v = (dt == "Number" or dt == "Point" or dt == "Text" or dt == "FuID") and t:GetInput(id) or ("<" .. dt .. ">")
        local src = inp:GetConnectedOutput()
        local s = id .. " (" .. (a.INPS_Name or "") .. ")"
        if type(v) == "table" then v = "{" .. tostring(v[1]) .. ", " .. tostring(v[2]) .. "}" end
        s = s .. " = " .. tostring(v)
        if src then
          local st = src:GetTool()
          s = s .. " <- " .. st:GetAttrs().TOOLS_Name .. "." .. (src:GetAttrs().OUTS_ID or "?")
          local okx, ex = pcall(function() return inp:GetExpression() end); if not okx then ex = nil end
          if ex then s = s .. " expr: " .. ex end
        end
        list[#list + 1] = s
      end
    end
    table.sort(list)
    return list
  end
  local cam = c:FindTool("Map_3D_Camera")
  out.camera = inputs(cam)
  out.camera_keys = {}
  for _, id in ipairs({ "Transform3DOp.Translate.X", "Transform3DOp.Translate.Y", "Transform3DOp.Translate.Z", "Transform3DOp.Rotate.X", "Transform3DOp.Rotate.Y", "Transform3DOp.Rotate.Z", "AoV", "FLength" }) do
    local samples = {}
    for _, f in ipairs({ 0, 100, 190, 300, 363, 420, 470, 1000, 2000, 3000 }) do samples[#samples + 1] = string.format("%d:%.4f", f, tonumber(cam:GetInput(id, f)) or -999) end
    out.camera_keys[id] = table.concat(samples, " ")
  end
  for _, n in ipairs({ "Map_3D_Renderer", "Map_3D_Detail", "Map_3D_Scene", "Merge3D1", "SAU_Plane" }) do
    local t = c:FindTool(n)
    out[n] = t and inputs(t, nil) or "missing"
  end
  out.colors = {}
  for _, n in ipairs({ "SAU_North_Track_Color", "SAU_East_Track_Color", "SAU_Haramain_Track_Color", "SAU_Landbridge_Track_Color" }) do
    local t = c:FindTool(n)
    if t then
      local s = {}
      for _, id in ipairs({ "GainRed", "GainGreen", "GainBlue", "GainNest", "LiftRed", "LiftGreen", "LiftBlue", "LiftNest", "GammaNest", "GainAlpha" }) do s[#s + 1] = id .. "=" .. tostring(t:GetInput(id)) end
      out.colors[n] = table.concat(s, " ")
    end
  end
  for _, id in ipairs({ "sOutline", "sPolygon", "sRender", "sMerge" }) do
    local t = c:AddTool(id, -32000, -32000)
    if t then out[id] = inputs(t); t:Delete() else out[id] = "AddTool failed" end
  end
  return out
end
