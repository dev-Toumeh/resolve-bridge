-- replace_nodes.lua: delete nodes, paste their replacement, restore wires, remove Fusion's stray merges (one step).
-- Used by fusion_stack(group=True). args: settings (text), delete (comma list), wires ("dst|input|src;..."),
-- expect (comma list of names that must exist after the paste), allow_native = true.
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
  local before = {}
  for _, t in pairs(comp:GetToolList(false)) do before[t.Name] = true end
  for n in string.gmatch(ctx.args.delete, "[^,]+") do
    local t = comp:FindTool(n); if t then t:Delete() end
  end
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
  local missing = {}
  for n in string.gmatch(ctx.args.expect, "[^,]+") do if not comp:FindTool(n) then missing[#missing + 1] = n end end
  if #missing > 0 then error("paste incomplete (Cmd+Z in Fusion): " .. table.concat(missing, ", ")) end
  local strays = {}
  for _, t in pairs(comp:GetToolList(false)) do
    local id = t:GetAttrs().TOOLS_RegID
    if not before[t.Name] and (id == "Merge" or id == "Merge3D") and not t:GetAttrs().TOOLH_GroupParent then
      local used = false
      for _, inp in pairs(t:GetInputList()) do if inp:GetConnectedOutput() then used = true end end
      if not used then strays[#strays + 1] = t.Name; t:Delete() end
    end
  end
  local failed = {}
  for w in string.gmatch(ctx.args.wires or "", "[^;]+") do
    local dst, inp, src = string.match(w, "([^|]+)|([^|]+)|([^|]+)")
    local d, s = comp:FindTool(dst), comp:FindTool(src)
    if not (d and s and d:ConnectInput(inp, s)) then failed[#failed + 1] = w end
  end
  return { strays_removed = strays, failed = failed }
end
