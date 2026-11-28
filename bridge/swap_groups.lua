-- swap_groups.lua: replace groups with rebuilt versions in one step, keeping every outside wire.
-- fusion_run args: settings = "@text:<groups.setting>", groups = "A,B,C", allow_native = true (this is a wrapper).
function(ctx)
  local comp = ctx.comp
  local env = setmetatable({}, { __index = function(_, k)
    if k == "ordered" then return function() return function(t) return t end end end
    return function(t) if type(t) == "table" then t.__ctor = k end; return t end
  end })
  local f, err = loadstring("return " .. ctx.args.settings)
  if not f then error("settings: " .. tostring(err)) end
  setfenv(f, env)
  local settings = f()
  local groups = {}
  for g in string.gmatch(ctx.args.groups, "[^,]+") do groups[g] = true end
  -- members of each group (their names), from the live comp
  local member = {}
  for _, t in pairs(comp:GetToolList(false)) do
    local p = t:GetAttrs().TOOLH_GroupParent
    if p and groups[p.Name] then member[t.Name] = true end
  end
  for g in pairs(groups) do member[g] = true end
  -- 1. outside wires that read from the groups
  local wires, before = {}, {}
  for _, t in pairs(comp:GetToolList(false)) do
    before[t.Name] = true
    if not member[t.Name] then
      for _, inp in pairs(t:GetInputList()) do
        local o = inp:GetConnectedOutput()
        if o and member[o:GetTool().Name] then
          wires[#wires + 1] = { t.Name, inp:GetAttrs().INPS_ID, o:GetTool().Name }
        end
      end
    end
  end
  -- wires that enter the groups from outside (restored on the inner node after the paste)
  local inbound = {}
  for _, t in pairs(comp:GetToolList(false)) do
    if member[t.Name] and not groups[t.Name] then
      for _, inp in pairs(t:GetInputList()) do
        local o = inp:GetConnectedOutput()
        if o and not member[o:GetTool().Name] then
          inbound[#inbound + 1] = { t.Name, inp:GetAttrs().INPS_ID, o:GetTool().Name }
        end
      end
    end
  end
  -- 2. delete, paste
  for g in pairs(groups) do (comp:FindTool(g) or error("missing group " .. g)):Delete() end
  if comp.CurrentFrame and comp.CurrentFrame.FlowView then comp.CurrentFrame.FlowView:Select() end
  comp:Paste(settings)
  -- Fusion shifts pasted nodes relative to its view; put every pasted top-level node back at its written Pos
  -- (2026-11-27: re-pasted groups landed 1406 units left of their position).
  local restore_pasted_positions = function(comp, settings)
    local fv = comp.CurrentFrame and comp.CurrentFrame.FlowView
    if not fv or type(settings.Tools) ~= "table" then return 0 end
    local n = 0
    for name, def in pairs(settings.Tools) do
      local vi = type(def) == "table" and def.ViewInfo
      local p = type(vi) == "table" and vi.Pos
      local t = name ~= "__ctor" and comp:FindTool(name)
      if t and type(p) == "table" and tonumber(p[1]) and tonumber(p[2]) then
        fv:SetPos(t, (tonumber(p[1]) - 55) / 110, (tonumber(p[2]) - 16.5) / 33); n = n + 1
      end
    end
    return n
  end
  restore_pasted_positions(comp, settings)
  -- check real nodes only (shared curves may be renamed by Fusion)
  local missing = {}
  for g, def in pairs(settings.Tools) do
    if g ~= "__ctor" then
      if not comp:FindTool(g) then missing[#missing + 1] = g end
      for n, d in pairs(def.Tools or {}) do
        if n ~= "__ctor" and d.ViewInfo and not comp:FindTool(n) then missing[#missing + 1] = n end
      end
    end
  end
  if #missing > 0 then error("paste incomplete (Cmd+Z in Fusion): " .. table.concat(missing, ", ")) end
  -- 3. remove empty Merge/Merge3D that Fusion inserted
  local strays = {}
  for _, t in pairs(comp:GetToolList(false)) do
    local id = t:GetAttrs().TOOLS_RegID
    if not before[t.Name] and not member[t.Name] and (id == "Merge" or id == "Merge3D") then
      local p = t:GetAttrs().TOOLH_GroupParent
      if not p then strays[#strays + 1] = t.Name; t:Delete() end
    end
  end
  -- 4. reconnect
  local failed = {}
  for _, w in ipairs(wires) do
    local dst, src = comp:FindTool(w[1]), comp:FindTool(w[3])
    if not (dst and src and dst:ConnectInput(w[2], src)) then failed[#failed + 1] = w[1] .. "." .. w[2] end
  end
  for _, w in ipairs(inbound) do
    local dst, src = comp:FindTool(w[1]), comp:FindTool(w[3])
    if not (dst and src and dst:ConnectInput(w[2], src)) then failed[#failed + 1] = w[1] .. "." .. w[2] .. " (inbound)" end
  end
  return { wires = #wires, inbound = #inbound, failed = failed, strays_removed = strays }
end
