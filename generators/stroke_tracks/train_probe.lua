function(ctx)
  -- Read only (value inputs only, never images/scenes): the new north train,
  -- the old train chain, and where things sit in the flow.
  local c, out = ctx.comp, {}
  local flow = c.CurrentFrame and c.CurrentFrame.FlowView
  local function info(t, deep)
    local a = t:GetAttrs()
    local r = { name = a.TOOLS_Name, type = a.TOOLS_RegID }
    if flow then local x, y = flow:GetPos(t); r.pos = x and string.format("%.2f, %.2f", x, y) end
    r.parent = a.TOOLH_GroupParent and a.TOOLH_GroupParent:GetAttrs().TOOLS_Name or nil
    local ins = {}
    for _, inp in pairs(t:GetInputList()) do
      local ia = inp:GetAttrs()
      local id, dt = ia.INPS_ID or "", ia.INPS_DataType or ""
      local src = inp:GetConnectedOutput()
      local s
      if src then
        local st = src:GetTool():GetAttrs()
        s = id .. " <- " .. st.TOOLS_Name .. " (" .. st.TOOLS_RegID .. ")"
        if st.TOOLS_RegID == "BezierSpline" then
          local okk, keys = pcall(function() return src:GetTool():GetKeyFrames() end)
          if okk and type(keys) == "table" then
            local ks = {}
            for k, f in pairs(keys) do if type(f) == "number" then ks[#ks + 1] = f elseif type(k) == "number" then ks[#ks + 1] = k end end
            table.sort(ks)
            local vals = {}
            for _, f in ipairs(ks) do vals[#vals + 1] = string.format("%g:%.4g", f, tonumber(t:GetInput(id, f)) or -999) end
            s = s .. " keys " .. table.concat(vals, " ")
          end
        end
      elseif deep and (dt == "Number" or dt == "Text" or dt == "FuID" or dt == "Point") then
        local v = t:GetInput(id)
        if type(v) == "table" then v = "{" .. tostring(v[1]) .. ", " .. tostring(v[2]) .. "}" end
        local interesting = id:find("Transform3DOp%.") or id:find("ImportFile") or id:find("ObjName") or id:find("Size") or dt == "Text"
        if interesting and not id:find("Comments") and not id:find("Script") then s = id .. " = " .. tostring(v) end
      end
      if s then ins[#ins + 1] = s end
    end
    table.sort(ins)
    r.inputs = ins
    return r
  end
  for _, t in pairs(c:GetToolList(false)) do
    local n = t:GetAttrs().TOOLS_Name
    local ln = n:lower()
    if ln:find("north_train") or ln:find("train_saudi") then
      local r = info(t, true)
      out[#out + 1] = r
      if t:GetAttrs().TOOLS_RegID == "GroupOperator" then
        for _, inner in pairs(c:GetToolList(false)) do
          local p = inner:GetAttrs().TOOLH_GroupParent
          if p and p:GetAttrs().TOOLS_Name == n then out[#out + 1] = info(inner, true) end
        end
      end
    end
  end
  for _, n in ipairs({ "Transform3D1", "SAU_North_Merge3D" }) do
    local t = c:FindTool(n)
    if t then out[#out + 1] = info(t, true) end
  end
  return out
end
