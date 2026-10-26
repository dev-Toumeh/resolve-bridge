function(ctx)
  -- Replaces SAU_Tracks (tracks.setting) with the generated group, keeping the
  -- live line colours, and adds the SAU_City_<Name> groups in ctx.args.cities
  -- that are not in the comp yet (existing cities are left alone). Connects each
  -- new group's one output to Merge3D1 and lays it out.
  local c = ctx.comp
  local flow = assert(c.CurrentFrame and c.CurrentFrame.FlowView, "open the Fusion page so the nodes can be laid out")
  local lines = { "North", "East", "Haramain", "Landbridge" }
  -- What the user may have changed: the line colours.
  local colours = {}
  for _, l in ipairs(lines) do
    local t = c:FindTool("SAU_" .. l .. "_Rail_Edge_1")
    if t then colours[l] = { t:GetInput("Red"), t:GetInput("Green"), t:GetInput("Blue") } end
  end
  -- Remove only what these generators made (names below), never other nodes.
  local function ours(n)
    return n:match("^SAU_Tracks") or n:match("^SAU_%a+_Sleepers")
      or n:match("^SAU_%a+_Rail_") or n:match("^SAU_%a+_Rail$")
  end
  -- Cities already in the comp stay as they are (the user edits them by hand);
  -- only missing ones are pasted.
  -- ctx.args.replace names cities to rebuild anyway (asked for by name).
  local keep, replace = {}, {}
  for _, g in ipairs(ctx.args.replace or {}) do replace[g] = true end
  for _, text in ipairs(ctx.args.cities or {}) do
    local g = text:match("\t\t(SAU_City_%a+) = GroupOperator")
    local t = c:FindTool(g)
    if t and replace[g] then t:Delete() elseif t then keep[g] = true end
  end
  -- SAU_Tracks is replaced: keep it where the user put it.
  local tx, ty = 12, -5
  if c:FindTool("SAU_Tracks") then tx, ty = flow:GetPos(c:FindTool("SAU_Tracks")) end
  local removed = 0
  -- SAU_Tracks is only replaced when tracks.setting is passed (cities-only
  -- builds never touch it).
  for pass = 1, ctx.args.settings and 3 or 0 do
    for _, t in pairs(c:GetToolList(false)) do
      local ok, n = pcall(function() return t:GetAttrs().TOOLS_Name end)
      if ok and n and ours(n) then pcall(function() t:Delete() end); removed = removed + 1 end
    end
  end
  -- bmd.readstring fails here; parse the .setting as Lua (see lua-mailbox-bridge.md).
  local env = setmetatable({}, { __index = function(_, k)
    if k == "ordered" then return function() return function(t) return t end end end
    return function(t) if type(t) == "table" then t.__ctor = k end; return t end
  end })
  local function paste(text)
    local f = assert(loadstring("return " .. text))
    setfenv(f, env)
    -- Nothing selected: pasting a 3D node while another 3D node is selected
    -- makes Fusion auto-merge them with a new Merge3D (that made Merge3D4).
    flow:Select()
    c:Paste(f())
  end
  local groups = {}
  if ctx.args.settings then paste(ctx.args.settings); groups[1] = "SAU_Tracks" end
  local added = {}
  for _, text in ipairs(ctx.args.cities or {}) do
    local g = text:match("\t\t(SAU_City_%a+) = GroupOperator")
    if not keep[g] then
      local ok, err = pcall(paste, text)
      if not ok then error(g .. ": " .. tostring(err)) end
      groups[#groups + 1] = g; added[#added + 1] = g
    end
  end
  for _, g in ipairs(groups) do assert(c:FindTool(g), g .. " missing after paste") end
  -- Pasted links to another group's outputs don't survive: link each line
  -- group's layer merges into SAU_Tracks_Shapes here (all sleepers, then all
  -- rail edges, then all rail centres; Input1 is the bottom).
  local shapes, i = c:FindTool("SAU_Tracks_Shapes"), 0
  for _, layer in ipairs(ctx.args.settings and { "Sleepers_Shown", "Rail_Edges", "Rail_Centres" } or {}) do
    for _, l in ipairs(lines) do
      i = i + 1
      shapes:ConnectInput("Input" .. i, assert(c:FindTool("SAU_" .. l .. "_" .. layer)))
    end
  end
  for l, rgb in pairs(colours) do
    local t = assert(c:FindTool("SAU_" .. l .. "_Rail_Edge_1"))
    t:SetInput("Red", rgb[1]); t:SetInput("Green", rgb[2]); t:SetInput("Blue", rgb[3])
  end
  -- One output each into Merge3D1.
  local merge = assert(c:FindTool("Merge3D1"))
  local linked = {}
  for _, g in ipairs(groups) do
    for i = 1, 64 do
      local inp = merge["SceneInput" .. i]
      if not inp or not inp:GetConnectedOutput() then
        merge:ConnectInput("SceneInput" .. i, c:FindTool(g)); linked[g] = "SceneInput" .. i; break
      end
    end
  end
  -- Layout: the groups above the old track rows; inside each group, rows.
  local function at(n, x, y) local t = c:FindTool(n); if t then flow:SetPos(t, x, y) end end
  -- SAU_Tracks first, then the cities in list order (existing ones keep their place).
  if ctx.args.settings then at("SAU_Tracks", tx, ty) end
  for i, text in ipairs(ctx.args.cities or {}) do
    local g = text:match("\t\t(SAU_City_%a+) = GroupOperator")
    if not keep[g] then at(g, 12 + i * 1.6, -5) end
  end
  for i, l in ipairs(lines) do
    at("SAU_" .. l .. "_Rail", 0, (i - 1) * 1.5)
    for p = 1, 9 do
      at(string.format("SAU_%s_Sleepers_%d", l, p), 0, (p - 1) * 1.2)
      at(string.format("SAU_%s_Rail_Edge_%d", l, p), 1.3, (p - 1) * 1.2)
      at(string.format("SAU_%s_Rail_Centre_%d", l, p), 2.6, (p - 1) * 1.2)
    end
    at("SAU_" .. l .. "_Sleepers", 4.2, 0); at("SAU_" .. l .. "_Rail_Edges", 4.2, 1.2); at("SAU_" .. l .. "_Rail_Centres", 4.2, 2.4)
    for p = 1, 9 do at(string.format("SAU_%s_Reveal_%d", l, p), 0, -1.2 * p) end
    at("SAU_" .. l .. "_Reveal", 1.3, -1.2); at("SAU_" .. l .. "_Sleepers_Shown", 5.5, 0)
  end
  at("SAU_Tracks_Shapes", 2.5, 2.25); at("SAU_Tracks_Render", 3.8, 2.25); at("SAU_Tracks_Plane", 5.1, 2.25)
  for g = 2, #groups do
    local N = groups[g]
    at(N .. "_Leader", 0, -1); at(N .. "_Dot_Ring", 0, 0); at(N .. "_Dot", 0, 1); at(N .. "_Dot_Shapes", 1.3, 0.5); at(N .. "_Dot_Render", 2.6, 0.5)
    at(N .. "_Dot_Pop", 3.9, 0.5); at(N .. "_Dot_Plane", 5.2, 0.5)
    at(N .. "_Box_Shape", 0, 2.5); at(N .. "_Box", 1.3, 2.5); at(N .. "_Text", 1.3, 3.5); at(N .. "_Label", 2.6, 3)
    at(N .. "_Pop", 3.9, 3); at(N .. "_Plane", 5.2, 3); at(N .. "_Scene", 6.5, 1.75)
  end
  return { removed = removed, groups = groups, cities_added = added, linked = linked, colours_kept = colours }
end
