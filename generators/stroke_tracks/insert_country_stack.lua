-- Insert a country's track + city groups into its own 3D stack, safely.
-- Run through the fusion_run MCP tool with args:
--   settings  .setting text holding all the groups to paste
--   groups    ordered list of { group = 'OMN_Tracks', output = 'OMN_Tracks_Plane' }
--             (output = the tool inside the group whose output feeds the merge)
--   links     optional list of { tool = 'OMN_Tracks_Shapes', input = 'Input1', from = 'OMN_Hafeet_Sleepers_Shown' }
--             (cross-group links Fusion drops on paste)
--   plane     country plane, e.g. 'OMN_Plane'; it must feed `scene` directly
--   merge     new merge name, e.g. 'OMN_Merge3D'
--   scene     main scene merge (default 'Map_3D_Scene')
--   prefix    name prefix every new tool must have, e.g. 'OMN_'
--
-- Result: merge = plane, then the groups in order; scene's plane input now takes the merge.
-- Guards: no existing tool name loses a count (names like 'Left' repeat inside groups and
-- Fusion object proxies are not stable), merge inputs checked by their output tool's name,
-- every other scene input unchanged. Never FindTool an existing modifier by name.
-- On any failure everything new is deleted and the scene input is reconnected to the plane.
function(ctx)
  local c, a = ctx.comp, ctx.args
  local sceneName = a.scene or 'Map_3D_Scene'
  local flow = assert(c.CurrentFrame and c.CurrentFrame.FlowView, 'Fusion flow unavailable')
  local scene = assert(c:FindTool(sceneName), 'missing ' .. sceneName)
  local plane = assert(c:FindTool(a.plane), 'missing country plane ' .. a.plane)
  assert(not c:FindTool(a.merge), a.merge .. ' already exists')
  for _, g in ipairs(a.groups) do
    assert(g.group:sub(1, #a.prefix) == a.prefix, g.group .. ' lacks prefix ' .. a.prefix)
    assert(not c:FindTool(g.group), g.group .. ' already exists')
  end

  local function sourceName(input)
    local o = input and input:GetConnectedOutput()
    return o and o:GetTool():GetAttrs().TOOLS_Name
  end
  local function nameCounts()
    local n = {}
    for _, t in pairs(c:GetToolList(false)) do
      local name = t:GetAttrs().TOOLS_Name
      n[name] = (n[name] or 0) + 1
    end
    return n
  end
  local function sceneLinks()
    local l = {}
    for _, input in pairs(scene:GetInputList()) do
      local s = sourceName(input)
      if s then l[input:GetAttrs().INPS_ID] = s end
    end
    return l
  end

  -- Which scene input does the plane feed?
  local before, slot = sceneLinks(), nil
  for id, s in pairs(before) do
    if s == a.plane then assert(not slot, a.plane .. ' feeds two scene inputs'); slot = id end
  end
  assert(slot, a.plane .. ' does not feed ' .. sceneName .. ' directly')
  local countsBefore = nameCounts()

  local env = setmetatable({}, { __index = function(_, k)
    if k == 'ordered' then return function() return function(t) return t end end end
    return function(t) if type(t) == 'table' then t.__ctor = k end; return t end
  end })
  local parse = assert(loadstring('return ' .. a.settings)); setfenv(parse, env)

  local function rollback()
    -- deleting a group deletes its children; only names checked absent above
    for _, g in ipairs(a.groups) do local t = c:FindTool(g.group); if t then t:Delete() end end
    local m = c:FindTool(a.merge); if m then m:Delete() end
    scene:ConnectInput(slot, plane)
  end

  local ok, res = pcall(function()
    flow:Select()                      -- nothing selected: no auto-inserted Merge3D
    c:Paste(parse())
    for _, g in ipairs(a.groups) do
      assert(c:FindTool(g.group), 'not pasted: ' .. g.group)
      assert(c:FindTool(g.output), 'missing output tool: ' .. g.output)
    end
    for _, l in ipairs(a.links or {}) do
      assert(c:FindTool(l.tool), 'missing ' .. l.tool):ConnectInput(l.input, assert(c:FindTool(l.from), 'missing ' .. l.from))
    end

    local px, py = flow:GetPos(plane)
    local merge = c:AddTool('Merge3D', px + 2.4, py)
    merge:SetAttrs({ TOOLS_Name = a.merge })
    merge:ConnectInput('SceneInput1', plane)
    for i, g in ipairs(a.groups) do
      merge:ConnectInput('SceneInput' .. (i + 1), c:FindTool(g.output))
      flow:SetPos(c:FindTool(g.group), px, py + 2.4 * i)
    end
    scene:ConnectInput(slot, merge)

    -- Guards
    assert(sourceName(merge.SceneInput1) == a.plane, 'merge input 1 is not ' .. a.plane)
    for i, g in ipairs(a.groups) do
      local got = sourceName(merge['SceneInput' .. (i + 1)])
      assert(got == g.output, ('merge input %d: expected %s, got %s'):format(i + 1, g.output, tostring(got)))
    end
    local after = sceneLinks()
    assert(after[slot] == a.merge, sceneName .. '.' .. slot .. ' does not take ' .. a.merge)
    for id, s in pairs(before) do
      if id ~= slot then assert(after[id] == s, sceneName .. '.' .. id .. ' changed') end
    end
    -- Nothing existing may disappear; new tools (inside the pasted groups) may repeat
    -- names like 'Left', so additions are counted, not judged by name.
    local added, countsAfter = 0, nameCounts()
    for name, old in pairs(countsBefore) do
      assert((countsAfter[name] or 0) >= old, 'existing tool removed: ' .. name)
    end
    for name, n in pairs(countsAfter) do added = added + n - (countsBefore[name] or 0) end
    return { merge = a.merge, scene_input = slot, groups = #a.groups, tools_added = added }
  end)
  if not ok then rollback(); error(res) end
  return res
end
