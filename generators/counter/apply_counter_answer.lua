-- fusion_run from apply_counter_answer.py: args.counters = {{group, move = {x, y}, appear,
-- count_end, fade (nil = stays on)}}. Moves each counter's board and rewrites its scroll, fade
-- and gate keys (relative handles, as SetKeyFrames takes them; only the keys set here are kept).
function(ctx)
  local comp, rep = ctx.comp, {}
  local function keys(spline, list)
    local set = {}
    for i, k in ipairs(list) do
      local key = { k[2] }
      if list[i - 1] then key.LH = { (list[i - 1][1] - k[1]) / 3, 0 } end
      if list[i + 1] then key.RH = { (list[i + 1][1] - k[1]) / 3, 0 } end
      set[k[1]] = key
    end
    -- clear the old keys over their real range (one-by-one deletes left the last key behind;
    -- a huge range deletes nothing)
    local lo, hi
    for f in pairs(spline:GetKeyFrames() or {}) do
      if type(f) == "number" then lo, hi = math.min(lo or f, f), math.max(hi or f, f) end
    end
    if lo then spline:DeleteKeyFrames(lo - 1, hi + 1) end
    spline:SetKeyFrames(set, true)
  end
  local function spline(tool, input)
    local o = comp:FindTool(tool)[input]:GetConnectedOutput()
    return assert(o, tool .. "." .. input .. " is not animated"):GetTool()
  end
  for _, c in ipairs(ctx.args.counters) do
    local g = c.group
    local mv = comp:FindTool(g .. "_Move")
    mv:SetInput("Transform3DOp.Translate.X", c.move[1])
    mv:SetInput("Transform3DOp.Translate.Y", c.move[2])
    local a, e = c.appear, c.count_end
    local f = c.fade or comp:GetAttrs().COMPN_RenderEnd
    keys(spline(g .. "_Scroll", "Y"), { { a, -1.42 }, { e, 2.42 } })
    keys(spline(g .. "_FadeImg", "Gain"), { { a - 6, 0 }, { a, 1 }, { f, 1 }, { f + 6, 0 } })
    keys(spline(g .. "_ShadowFadeImg", "Gain"), { { a - 6, 0 }, { a, 0.65 }, { f, 0.65 }, { f + 6, 0 } })
    keys(spline(g .. "_Gate", "Mix"), { { a - 7, 0 }, { a - 6, 1 }, { f + 6, 1 }, { f + 7, 0 } })
    rep[#rep + 1] = string.format("%s: move %.4f, %.4f; count %d-%d; fade %s", g, c.move[1], c.move[2], a, e, tostring(c.fade))
  end
  return table.concat(rep, "\n")
end
