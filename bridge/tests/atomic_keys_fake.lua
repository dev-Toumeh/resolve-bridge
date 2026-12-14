-- fusion_run all-or-nothing and the stray-key cleanup, against a fake comp that
-- behaves like Resolve 21.2 (live 2026-11-28): empty undo groups are not recorded;
-- SetKeyFrames(keys, true) keeps an old key; deleting a key scrambles neighbours.
local answer
local blend, comments = 1, ''
local stack, group = {}, nil
local function record(undo) if group then group[#group + 1] = undo end end
local c = {}
function c:StartUndo() group = {} end
function c:EndUndo() if group and #group > 0 then stack[#stack + 1] = group end; group = nil end
function c:Undo() local g = table.remove(stack); if g then for i = #g, 1, -1 do g[i]() end end end
function c:Lock() end
function c:Unlock() end
local tool = {}
function tool:GetInput(id) if id == 'Comments' then return comments end; return blend end
function tool:SetInput(id, v)
  if id == 'Comments' then local o = comments; record(function() comments = o end); comments = v
  else local o = blend; record(function() blend = o end); blend = v end
end
function c:GetToolList() return { tool } end
function c:FindTool() return tool end
local keys = { [222] = { 3.8, RH = { 300, 0 } }, [1169] = { 3.7, LH = { -300, 0 } } }
local spline = {}
function spline:GetKeyFrames() local t = {}; for f, k in pairs(keys) do t[f] = k end; return t end
function spline:SetKeyFrames(new, replace)
  local keep = keys[222]                       -- the Resolve bug: one old key survives
  keys = {}
  for f, k in pairs(new) do keys[f] = { k[1], LH = k.LH and { k.LH[1], k.LH[2] }, RH = k.RH and { k.RH[1], k.RH[2] } } end
  if keep and not keys[222] then keys[222] = keep end
end
function spline:DeleteKeyFrames(lo, hi)
  for f in pairs(keys) do if f >= lo and f <= hi then keys[f] = nil end end
  for _, k in pairs(keys) do if k.RH then k.RH = { 29818, 2.1 } end end   -- neighbours scrambled
end
fusion = { GetCurrentComp = function() return c end, SetData = function(_, _, v) answer = v end }
local p = { GetCurrentTimeline = function() return nil end }
resolve = { GetProjectManager = function() return { GetCurrentProject = function() return p end } end }
local function run(fn, ok)
  CLAUDE_BRIDGE_CALL = { id = 1, op = 'fusion_run', args = { run = fn } }; dofile(arg[1])
  assert(answer:find('"ok":' .. tostring(ok ~= false), 1, true), answer)
  return answer
end
-- 1. a failed run leaves nothing behind
local a = run(function(ctx) ctx.comp:FindTool('x'):SetInput('Blend', 0.5); error('boom') end, false)
assert(blend == 1 and comments == '', 'partial change not undone: ' .. blend)
assert(a:find('partial changes were undone', 1, true), a)
-- 2. a failed run without changes does not undo the previous run
run(function(ctx) ctx.comp:FindTool('x'):SetInput('Blend', 0.7) end)
run(function() error('nothing changed') end, false)
assert(blend == 0.7, 'previous change was undone: ' .. blend)
-- 3. ctx.set_keys removes the stray and restores the asked-for handles exactly
local removed
run(function(ctx)
  removed = ctx.set_keys(spline, { [212.5] = { 3.8, RH = { 307, -0.02 } }, [1120] = { 3.7, LH = { -312, 0.02 } } })
end)
assert(#removed == 1 and removed[1] == 222, 'stray not reported')
local n = 0; for _ in pairs(keys) do n = n + 1 end
assert(n == 2 and keys[212.5] and keys[1120], 'wrong keys')
assert(keys[212.5].RH[1] == 307 and keys[212.5].RH[2] == -0.02, 'handles not restored: ' .. keys[212.5].RH[1])
-- 4. a run that closes or replaces the comp (LoadProject / ImportFusionComp) succeeds; its error still shows
local Unlock, EndUndo = c.Unlock, c.EndUndo
run(function() c.Unlock, c.EndUndo = nil, nil end)
c.Unlock, c.EndUndo = Unlock, EndUndo
a = run(function() c.Unlock, c.EndUndo = nil, nil; error('late boom') end, false)
c.Unlock, c.EndUndo = Unlock, EndUndo
assert(a:find('late boom', 1, true) and a:find('closed or replaced', 1, true), a)
print('ok')
