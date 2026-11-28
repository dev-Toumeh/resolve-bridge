-- Swap a city label group for a rebuilt one, in two calls around a fusion_paste.
-- Run through fusion_run with args:
--   step 'take'  group: records where <group>_Scene feeds (merge + input), the group's
--                position and its ring colour control, then deletes the group.
--   step 'put'   group, feeds = { tool, input } list, pos = { x, y }: connects the pasted
--                group's <group>_Scene to the same inputs and puts it back in place.
function(ctx)
  local c, a = ctx.comp, ctx.args
  local flow = c.CurrentFrame.FlowView
  local g = assert(c:FindTool(a.group), 'missing ' .. a.group)
  local scene = assert(c:FindTool(a.group .. '_Scene'), 'missing ' .. a.group .. '_Scene')
  if a.step == 'take' then
    local feeds = {}
    for _, inp in pairs(scene.Output:GetConnectedInputs()) do
      local t = inp:GetTool()
      if not t.Name:find(a.group, 1, true) then feeds[#feeds + 1] = { tool = t.Name, input = inp.ID } end
    end
    assert(#feeds > 0, a.group .. ' feeds nothing')
    local x, y = flow:GetPos(g)
    local ring = c:FindTool(a.group .. '_Dot_Ring')
    local control = ring and (ring.Red:GetExpression() or ''):match('^(.-)%.Red$')
    g:Delete()
    return { feeds = feeds, pos = { x, y }, colour_control = control }
  end
  assert(a.step == 'put', 'step: take or put')
  for _, f in ipairs(a.feeds) do
    local t = assert(c:FindTool(f.tool), 'missing ' .. f.tool)
    t[f.input]:ConnectTo(scene.Output)
  end
  flow:SetPos(g, a.pos[1], a.pos[2])
  local check = {}
  for _, f in ipairs(a.feeds) do
    local o = c:FindTool(f.tool)[f.input]:GetConnectedOutput()
    check[#check + 1] = f.tool .. '.' .. f.input .. ' <- ' .. (o and o:GetTool().Name or '-')
  end
  return check
end
