function(ctx)
  -- Read only: the camera the renderer uses, and Locator3D's inputs/outputs
  -- (temporary tool, deleted). Only value inputs are read (see probe.lua).
  local c, out = ctx.comp, {}
  local function inputs(t)
    local list = {}
    for _, inp in pairs(t:GetInputList()) do
      local a = inp:GetAttrs()
      local id, dt = a.INPS_ID or "", a.INPS_DataType or ""
      local v = (dt == "Number" or dt == "Point" or dt == "Text" or dt == "FuID") and t:GetInput(id) or ("<" .. dt .. ">")
      if type(v) == "table" then v = "{" .. tostring(v[1]) .. ", " .. tostring(v[2]) .. "}" end
      local s = id .. " = " .. tostring(v)
      local src = inp:GetConnectedOutput()
      if src then s = s .. " <- " .. src:GetTool():GetAttrs().TOOLS_Name .. "." .. (src:GetAttrs().OUTS_ID or "?") end
      list[#list + 1] = s
    end
    table.sort(list)
    return list
  end
  local cam = c:FindTool("Camera3D1")
  out.camera = inputs(cam)
  out.camera_keys = {}
  for _, id in ipairs({ "Transform3DOp.Translate.X", "Transform3DOp.Translate.Y", "Transform3DOp.Translate.Z", "Transform3DOp.Rotate.X", "Transform3DOp.Rotate.Y", "Transform3DOp.Rotate.Z", "Transform3DOp.Target.X", "Transform3DOp.Target.Y", "AoV" }) do
    local samples = {}
    for _, f in ipairs({ 0, 100, 190, 300, 363, 420, 470, 600, 1000, 2000, 3000 }) do samples[#samples + 1] = string.format("%d:%.4f", f, tonumber(cam:GetInput(id, f)) or -999) end
    out.camera_keys[id] = table.concat(samples, " ")
  end
  local t = c:AddTool("Locator3D", -32000, -32000)
  if t then
    out.locator = inputs(t)
    local outs = {}
    for _, o in pairs(t:GetOutputList()) do local a = o:GetAttrs(); outs[#outs + 1] = (a.OUTS_ID or "?") .. " (" .. (a.OUTS_DataType or "") .. ")" end
    out.locator_outputs = outs
    t:Delete()
  end
  return out
end
