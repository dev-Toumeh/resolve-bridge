function(ctx)
  -- Pastes train groups (mktrain.py: train_<kind>.setting), replacing ones of
  -- the same name, connects each group's one output to Merge3D1 and lays the
  -- groups next to the user's saudi_north_train (which is left as it is).
  local c = ctx.comp
  local flow = assert(c.CurrentFrame and c.CurrentFrame.FlowView, "open the Fusion page so the nodes can be laid out")
  local env = setmetatable({}, { __index = function(_, k)
    if k == "ordered" then return function() return function(t) return t end end end
    return function(t) if type(t) == "table" then t.__ctor = k end; return t end
  end })
  local merge = assert(c:FindTool("Merge3D1"))
  local bx, by = 11.22, -9.76
  local ref = c:FindTool("saudi_north_train")
  if ref then bx, by = flow:GetPos(ref) end
  local out = {}
  for i, text in ipairs(ctx.args.trains) do
    local g = text:match("\t\t(SAU_[%a_]+) = GroupOperator")
    local old = c:FindTool(g)
    if old then old:Delete() end
    local f = assert(loadstring("return " .. text))
    setfenv(f, env)
    flow:Select()  -- nothing selected: a 3D paste onto a selected 3D node adds a Merge3D
    c:Paste(f())
    local t = assert(c:FindTool(g), g .. " missing after paste")
    local slot
    for k = 1, 64 do
      local inp = merge["SceneInput" .. k]
      if not inp or not inp:GetConnectedOutput() then slot = k; break end
    end
    merge:ConnectInput("SceneInput" .. slot, t)
    flow:SetPos(t, bx + 1.8 * (i + (ctx.args.after or 0)), by)  -- after: groups already placed
    -- Inside: one row per car (mesh, mover), texture and merge at the ends.
    local function at(n, x, y) local u = c:FindTool(n); if u then flow:SetPos(u, x, y) end end
    at(g .. "_Texture", 0, 1)
    for k = 1, 3 do at(g .. "_Car" .. k, 1.5, k - 1 + 0.0); at(g .. "_Car" .. k .. "_Move", 3, k - 1) end
    at(g .. "_Merge", 4.5, 1)
    out[g] = "SceneInput" .. slot
  end
  return out
end
