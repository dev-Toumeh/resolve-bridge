-- Replace loose counter nodes with the groups from group_counter.py, in one step.
-- fusion_run args (top level): setting (the groups' .setting text), loose (the same nodes
-- ungrouped, pasted back if the group paste fails), groups = {prefix, ...}, merge (the
-- country's Merge3D, default Merge3D1). Each group's output goes into a free SceneInput.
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
  local groups = read(a.setting)  -- parse before touching anything
  local m3 = assert(comp:FindTool(a.merge or "Merge3D1"), "no Merge3D")
  local x, y
  if flow then x, y = flow:GetPos(comp:FindTool(a.groups[1] .. "_Move")) end
  local gone = 0
  for _, t in pairs(comp:GetToolList(false)) do
    for _, g in ipairs(a.groups) do
      if t.Name:find("^" .. g .. "_") and not t.ParentTool then t:Delete(); gone = gone + 1 break end
    end
  end
  if flow then flow:Select() end
  comp:Paste(groups)
  local ok = true
  for _, g in ipairs(a.groups) do ok = ok and comp:FindTool(g) ~= nil end
  if not ok then
    for _, g in ipairs(a.groups) do local t = comp:FindTool(g) if t then t:Delete() end end
    if flow then flow:Select() end
    comp:Paste(read(a.loose))
    error("group paste failed; the loose nodes were pasted back, relink them to " .. m3.Name)
  end
  local used = {}
  for _, i in pairs(m3:GetInputList()) do
    local n = tonumber((i.ID or ""):match("^SceneInput(%d+)$"))
    if n and i:GetConnectedOutput() then used[n] = true end
  end
  local slot, rep = 1, { "deleted " .. gone }
  for i, g in ipairs(a.groups) do
    while used[slot] do slot = slot + 1 end
    used[slot] = true
    local grp = comp:FindTool(g)
    m3:ConnectInput("SceneInput" .. slot, grp)
    if flow and x then flow:SetPos(grp, x, y + 1.5 * (i - 1)) end
    local o = m3["SceneInput" .. slot]:GetConnectedOutput()
    rep[#rep + 1] = g .. " -> " .. m3.Name .. ".SceneInput" .. slot .. " (from " .. (o and o:GetTool().Name or "none") .. ")"
  end
  return table.concat(rep, "\n")
end
