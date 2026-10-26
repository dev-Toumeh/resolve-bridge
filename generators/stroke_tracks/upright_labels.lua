function(ctx)
  -- Keeps the city labels upright while the camera rolls. Each label plane
  -- turns with Camera3D1's Rotate Z, and its position is its offset from the
  -- station turned by the same angle (expressions), so it circles the station
  -- and keeps the same screen offset; at roll 0 it is exactly where it was.
  local c, out = ctx.comp, {}
  local a = "(Camera3D1.Transform3DOp.Rotate.Z * pi / 180)"
  for _, t in pairs(c:GetToolList(false)) do
    local n = t:GetAttrs().TOOLS_Name:match("^SAU_City_(%a+)_Plane$")
    if n then
      local dot = c:FindTool("SAU_City_" .. n .. "_Dot_Plane")
      local piv = c:FindTool("SAU_City_" .. n .. "_Dot_Pop"):GetInput("Pivot")
      local ds = dot:GetInput("Transform3DOp.Scale.X")
      -- The station: the dot canvas anchor, on the dot plane.
      local sx = dot:GetInput("Transform3DOp.Translate.X") + (piv[1] - 0.5) * ds
      local sy = dot:GetInput("Transform3DOp.Translate.Y") + (piv[2] - 0.5) * 0.6 * ds
      -- The label's resting position (its value at roll 0), kept if already set.
      local tx = ctx.args.rest and ctx.args.rest[n] and ctx.args.rest[n][1] or t:GetInput("Transform3DOp.Translate.X")
      local ty = ctx.args.rest and ctx.args.rest[n] and ctx.args.rest[n][2] or t:GetInput("Transform3DOp.Translate.Y")
      local ox, oy = tx - sx, ty - sy
      t:SetInput("Transform3DOp.Pivot.X", 0)
      t:SetInput("Transform3DOp.Pivot.Y", 0)
      t["Transform3DOp.Translate.X"]:SetExpression(string.format("%.8f + cos%s * %.8f - sin%s * %.8f", sx, a, ox, a, oy))
      t["Transform3DOp.Translate.Y"]:SetExpression(string.format("%.8f + sin%s * %.8f + cos%s * %.8f", sy, a, ox, a, oy))
      t["Transform3DOp.Rotate.Z"]:SetExpression("Camera3D1.Transform3DOp.Rotate.Z")
      out[n] = { tx, ty }
    end
  end
  return out
end
