function(ctx)
  -- Sets Camera3D1 to static values (ctx.args.values: input id -> number),
  -- or reads them back with ctx.args.read; only for testing the rig.
  local cam = assert(ctx.comp:FindTool("Camera3D1"))
  local ids = { "Transform3DOp.Translate.X", "Transform3DOp.Translate.Y", "Transform3DOp.Translate.Z",
    "Transform3DOp.Rotate.X", "Transform3DOp.Rotate.Y", "Transform3DOp.Rotate.Z", "Transform3DOp.UseTarget",
    "Transform3DOp.Target.X", "Transform3DOp.Target.Y", "Transform3DOp.Target.Z" }
  for id, v in pairs(ctx.args.values or {}) do
    assert(not cam[id]:GetConnectedOutput(), id .. " is animated")
    cam:SetInput(id, v)
  end
  local out = {}
  for _, id in ipairs(ids) do out[id] = cam:GetInput(id) end
  return out
end
