function(ctx)
  -- Puts mkcamera.py's keys on Camera3D1 (ctx.args.keys: camera.lua_table):
  -- Use Target on, Rotate X/Y 0, Target Z 0; each listed input gets a
  -- BezierSpline with the given keys and handles (an existing one is reused).
  local c = ctx.comp
  local cam = assert(c:FindTool("Camera3D1"))
  local keys = assert(loadstring("return " .. ctx.args.keys))()
  for id, v in pairs({ ["Transform3DOp.UseTarget"] = 1, ["Transform3DOp.Rotate.X"] = 0, ["Transform3DOp.Rotate.Y"] = 0, ["Transform3DOp.Target.Z"] = 0 }) do
    assert(not cam[id]:GetConnectedOutput(), id .. " is animated; not touching it")
    cam:SetInput(id, v)
  end
  local out = {}
  for id, k in pairs(keys) do
    local o = cam[id]:GetConnectedOutput()
    local spline = o and o:GetTool()
    if not spline then
      spline = c:BezierSpline({})
      cam[id]:ConnectTo(spline.Value)
    end
    spline:SetKeyFrames(k, true)
    local n = 0
    for _ in pairs(spline:GetKeyFrames()) do n = n + 1 end
    out[id] = string.format("%d keys, f200=%.4f f785=%.4f", n, cam:GetInput(id, 200), cam:GetInput(id, 785))
  end
  return out
end
