function(ctx)
  -- Read only: flow positions of all tools near the track rows (x 10..30).
  local c, out = ctx.comp, {}
  local flow = assert(c.CurrentFrame and c.CurrentFrame.FlowView, "open the Fusion page")
  for _, t in pairs(c:GetToolList(false)) do
    local x, y = flow:GetPos(t)
    local a = t:GetAttrs()
    if x and x > 10 and x < 32 and not a.TOOLH_GroupParent then
      out[#out + 1] = string.format("%7.2f %7.2f %s (%s)", x, y, a.TOOLS_Name, a.TOOLS_RegID)
    end
  end
  table.sort(out, function(p, q) return tonumber(p:sub(9, 15)) < tonumber(q:sub(9, 15)) end)
  return out
end
