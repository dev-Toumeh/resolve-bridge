-- Swap counters (a group <prefix>, or loose <prefix>_* nodes) for new groups from a .setting,
-- keeping where each one was plugged in (the 3D merge input its output fed).
-- fusion_run args (top level): setting, original (the same counters as they are now, pasted
-- back if the paste fails), groups = {prefix, ...}.
function(ctx)
  local comp, a = ctx.comp, ctx.args
  local flow = comp.CurrentFrame and comp.CurrentFrame.FlowView
  local function read(text)
    local env = setmetatable({}, { __index = function(_, k)
      if k == "ordered" then return function() return function(t) return t end end end
      return function(t) t.__ctor = k; return t end end })
    local f = assert(loadstring("return " .. text)); setfenv(f, env)
    return f()
  end
  local new, old = read(a.setting), read(a.original)
  local plug, pos = {}, {}
  for _, g in ipairs(a.groups) do
    local out = comp:FindTool(g) or comp:FindTool(g .. "_Move")
    plug[g] = {}
    for _, o in ipairs(out:GetOutputList()) do
      for _, i in ipairs(o:GetConnectedInputs() or {}) do
        if not i:GetTool().Name:find("^" .. g) then plug[g][#plug[g] + 1] = { i:GetTool().Name, i.ID } end
      end
    end
    if flow then pos[g] = { flow:GetPos(out) } end
  end
  local function remove()
    for _, g in ipairs(a.groups) do
      local t = comp:FindTool(g)
      if t then t:Delete() end
      for _, x in pairs(comp:GetToolList(false)) do
        if x.Name:find("^" .. g .. "_") then pcall(function() x:Delete() end) end
      end
    end
  end
  local function relink()
    for _, g in ipairs(a.groups) do
      local t = comp:FindTool(g) or comp:FindTool(g .. "_Move")
      for _, p in ipairs(plug[g]) do comp:FindTool(p[1]):ConnectInput(p[2], t) end
      if flow and pos[g][1] then flow:SetPos(t, pos[g][1], pos[g][2]) end
    end
  end
  remove()
  if flow then flow:Select() end
  comp:Paste(new)
  local ok = true
  for _, g in ipairs(a.groups) do ok = ok and comp:FindTool(g) ~= nil end
  if not ok then
    remove()
    if flow then flow:Select() end
    comp:Paste(old)
    relink()
    error("paste of the new groups failed; the old ones are back and relinked")
  end
  relink()
  local rep = {}
  for _, g in ipairs(a.groups) do
    local n = 0
    for _, x in pairs(comp:GetToolList(false)) do if x.ParentTool and x.ParentTool.Name == g then n = n + 1 end end
    local l = {}
    for _, p in ipairs(plug[g]) do local o = comp:FindTool(p[1])[p[2]]:GetConnectedOutput() l[#l + 1] = p[1] .. "." .. p[2] .. "<" .. (o and o:GetTool().Name or "none") end
    rep[#rep + 1] = g .. ": " .. n .. " nodes, " .. table.concat(l, ",")
  end
  return table.concat(rep, "\n")
end
