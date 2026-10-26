function(ctx)
  -- Read only: what each tool downstream of Map_3D_Renderer feeds, up to
  -- MediaOut1, and which of their value inputs are animated or linked.
  local c, out, seen = ctx.comp, {}, {}
  local function users(name)
    local list = {}
    for _, t in pairs(c:GetToolList(false)) do
      for _, inp in pairs(t:GetInputList()) do
        local src = inp:GetConnectedOutput()
        if src and src:GetTool():GetAttrs().TOOLS_Name == name then
          list[#list + 1] = t:GetAttrs().TOOLS_Name .. "." .. (inp:GetAttrs().INPS_ID or "?")
        end
      end
    end
    return list
  end
  local queue = { "Map_3D_Renderer" }
  while #queue > 0 and #out < 40 do
    local n = table.remove(queue, 1)
    if not seen[n] then
      seen[n] = true
      local t = c:FindTool(n)
      local driven = {}
      for _, inp in pairs(t:GetInputList()) do
        local a = inp:GetAttrs()
        local src = inp:GetConnectedOutput()
        if src and (a.INPS_DataType == "Number" or a.INPS_DataType == "Point") then
          driven[#driven + 1] = a.INPS_ID .. "<-" .. src:GetTool():GetAttrs().TOOLS_Name
        end
      end
      local u = users(n)
      out[#out + 1] = n .. " (" .. t:GetAttrs().TOOLS_RegID .. ") -> " .. table.concat(u, ", ") .. " | driven: " .. table.concat(driven, ", ")
      for _, s in ipairs(u) do queue[#queue + 1] = s:match("^[^.]+") end
    end
  end
  return out
end
