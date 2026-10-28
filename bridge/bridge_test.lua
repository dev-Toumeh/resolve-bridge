-- Offline test for claude_bridge.lua: runs the real script under LuaJIT with a
-- fake Fusion (prefs in a table; GetPrefs returns nothing for unset keys, as
-- the real one does) and a fake Resolve, through every op, three bad requests
-- and stop. Answers go to answers.txt, one JSON per line.
--   luajit bridge_test.lua claude_bridge.lua
-- Fakes for the bridge: prefs in a table, a project with one timeline.
local prefs, saved, answers = {}, 0, {}
fusion = { SetPrefs = function(_, k, v) prefs[k] = v; if k == "Global.ClaudeBridge.Response" then answers[#answers + 1] = v end end,
           GetPrefs = function(_, k) if prefs[k] ~= nil then return prefs[k] end end, SavePrefs = function() saved = saved + 1 end }
-- A fake composition: tools by name, undo and lock bookkeeping.
local undo, locks, pasted, exported = { open = 0, done = 0 }, 0, nil, nil
local function fakeTool(name, id, parent)
  local t = { name = name }
  t.GetAttrs = function() return { TOOLS_Name = name, TOOLS_RegID = id, TOOLH_GroupParent = parent } end
  t.GetInputList = function() return {} end
  setmetatable(t, { __index = function(_, key) return rawget(t, "inputs") and t.inputs[key] end })
  t.GetInput = function(_, key) return t[key] end
  t.SetInput = function(_, k, v) t[k] = v end
  return t
end
local group = fakeTool("train_saudi_1", "GroupOperator")
local comp = { tools = { fakeTool("Map_Wide", "MediaIn"), group, fakeTool("FBXMesh3D1", "SurfaceFBXMesh", group) } }
local animated = { GetAttrs = function() return { INPS_ID = "Center", INPS_DataType = "Point" } end,
  GetConnectedOutput = function() return nil end }
local sourceTool = fakeTool("Source", "Transform")
local unsafe = { GetAttrs = function() return { INPS_ID = "Input", INPS_DataType = "Image" } end }
comp.tools[1].inputs = { Center = animated, Input = unsafe }
comp.tools[1].GetInputList = function() return { animated, unsafe } end
spline = { GetAttrs = function() return { TOOLS_RegID = "BezierSpline" } end, Value = {},
  SetKeyFrames = function(_, k) spline.keys = k end, GetValue = function(_, f) return f end }
comp.FindTool = function(_, n) for _, t in ipairs(comp.tools) do if t.name == n then return t end end; if n == "BezierSpline1" then return spline end end
comp.BezierSpline = function() comp.tools[#comp.tools + 1] = spline; return spline end
animated.ConnectTo = function(_, v) animated.connected = v end
comp.GetToolList = function() return comp.tools end
comp.FindTool = function(_, n) for _, t in ipairs(comp.tools) do if t.name == n then return t end end end
comp.StartUndo = function() undo.open = undo.open + 1 end
comp.EndUndo = function() undo.done = undo.done + 1 end
comp.Lock = function() locks = locks + 1 end
comp.Unlock = function() locks = locks - 1 end
local selected = false
comp.CurrentFrame = { FlowView = { Select = function() selected = true end } }
comp.Paste = function(_, t) pasted = t end
fusion.GetCurrentComp = function() return comp end
local item = { GetName = function() return 'clip "a"\n' end, GetStart = function() return 86400 end, GetEnd = function() return 86500 end,
  GetDuration = function() return 100 end, GetSourceStartFrame = function() return 0 end, GetSourceEndFrame = function() return 99 end,
  GetClipEnabled = function() return true end, GetClipColor = function() return "" end,
  GetFusionCompCount = function() return 1 end, GetFusionCompNameList = function() return { "Composition 1" } end,
  GetFusionCompByIndex = function(_, i) return i == 1 and comp or nil end, GetFusionCompByName = function(_, n) return n == "Composition 1" and comp or nil end,
  ExportFusionComp = function(_, path) exported = path; return true end,
  GetMediaPoolItem = function() return { GetName = function() return "a.mp4" end, GetClipProperty = function(_, k) return "/x/a.mp4" end } end }
local markers = {}
local tl = { GetName = function() return "Timeline 1" end, GetStartTimecode = function() return "01:00:00:00" end,
  GetStartFrame = function() return 86400 end, GetEndFrame = function() return 90000 end, GetCurrentTimecode = function() return "01:00:01:00" end,
  GetSetting = function(_, k) return "25" end, GetTrackCount = function(_, k) return k == "video" and 1 or 0 end,
  GetTrackName = function() return "V1" end, GetItemListInTrack = function() return { item } end,
  GetMarkers = function() return markers end,
  AddMarker = function(_, f, c, n, note, d, data) markers[f] = { color=c,name=n,note=note,duration=d,customData=data }; return true end,
  DeleteMarkerAtFrame = function(_, f) markers[f] = nil; return true end,
  DeleteMarkerByCustomData = function(_, data) for f,m in pairs(markers) do if m.customData == data then markers[f]=nil end end; return true end }
local root = { folders = {}, GetName = function() return "Master" end, GetClipList = function() return {} end,
  GetSubFolderList = function(self) return self.folders end }
local pool
pool = { GetRootFolder = function() return root end,
  AddSubFolder = function(_, parent, name) local f={name=name,clips={}}; f.GetName=function() return name end; f.GetSubFolderList=function() return {} end; parent.folders[#parent.folders+1]=f; return f end,
  SetCurrentFolder = function(_, f) pool.current=f end,
  ImportMedia = function(_, paths) local cs={}; for i,path in ipairs(paths) do cs[i]={GetName=function() return path:match("([^/]+)$") end} end; return cs end }
local p = { GetName = function() return "gulf_trains" end, GetTimelineCount = function() return 1 end, GetTimelineByIndex = function() return tl end,
  GetCurrentTimeline = function() return tl end, GetSetting = function(_, k) return k and "x" or { a = "1" } end,
  GetMediaPool = function() return pool end,
  GetRenderPresetList = function() return {"YouTube"} end,
  LoadRenderPreset = function() return true end, SetRenderSettings = function() return true end,
  AddRenderJob = function() return "job-1" end, StartRendering = function() return true end,
  IsRenderingInProgress = function() return false end, GetRenderJobStatus = function() return { Job="job-1", Status="Queued" } end,
  GetRenderJobList = function() return {{JobId="job-1"}} end, DeleteRenderJob = function() return true end }
resolve = { GetProductName = function() return "DaVinci Resolve" end, GetVersionString = function() return "21.1" end,
  GetProjectManager = function() return { GetCurrentProject = function() return p end, GetProjectListInCurrentFolder = function() return { "gulf_trains", "pakistan" } end } end }
-- Requests: every op, a bad one, an unknown one, then stop.
local reqs = { { op = "ping" }, { op = "info" }, { op = "projects" }, { op = "timelines" }, { op = "tracks" }, { op = "clips", args = { track = 1 } },
  { op = "markers" }, { op = "media" }, { op = "settings" }, { op = "clips", args = { timeline = "nope" } }, { op = "delete_everything" }, 42,
  -- Fusion: by timeline item name, and the open one.
  { op = "fusion_comps", args = { item = 'clip "a"\n' } },
  { op = "fusion_tools", args = { item = 'clip "a"\n' } },
  { op = "fusion_export", args = { item = 'clip "a"\n', name = "main" } },
  { op = "fusion_paste", args = { settings = "{ Tools = { } }" } },
  -- The fake Paste adds nothing: the bridge must say so, not "pasted".
  { op = "fusion_paste", args = { settings = "{ Tools = ordered() { Ghost = Background { }, }, }" } },
  { op = "read_values", args = { tool = "Map_Wide" } },
  { op = "set_keys", args = { tool="Map_Wide", input="Center", keys={ [10]={value=1,LH={9,0},RH={11,2}}, [12]={value=3} } } },
  { op = "render_presets" }, { op = "render_add", args = { preset="YouTube", settings={TargetDir="/tmp"} } },
  { op = "render_start", args = { job="job-1" } }, { op = "render_status", args = { job="job-1" } },
  { op = "render_jobs" }, { op = "render_delete", args = { job="job-1" } },
  { op = "media_import", args = { paths={"/tmp/a.mov"}, bin="test" } },
  { op = "marker_add", args = { frame=4, name="test", customData="test" } },
  { op = "marker_delete", args = { customData="test" } },
  { op = "fusion_run", args = { item = 'clip "a"\n', run = function(ctx) ctx.comp:FindTool("Map_Wide"):SetInput("Blend", 0.5); return { set = ctx.comp:FindTool("Map_Wide").Blend } end } },
  { op = "fusion_run", args = { run = function(ctx) error("boom") end } },
  { op = "fusion_tools", args = { item = "missing" } },
  { op = "stop" } }
local n = 0
bmd = { fileexists = function(f) return tonumber(f:match("req_(%d+)%.lua$")) <= #reqs end, wait = function() end,
  readstring = function(s) return assert(loadstring("return " .. s))() end }
local realdofile = dofile
dofile = function(f) local i = tonumber(f:match("req_(%d+)%.lua$")); return reqs[i] end
realdofile(arg[1])
local out = io.open("answers.txt", "w"); for _, a in ipairs(answers) do out:write(a, "\n") end; out:close()
print("answers", #answers, "saves", saved, "status", prefs["Global.ClaudeBridge.Status"], "next", prefs["Global.ClaudeBridge.Next"])
local okCount = 0
for i, a in ipairs(answers) do
  local ok = a:match('"ok":true') ~= nil
  if ok then okCount = okCount + 1 end
  print(i, ok and "ok" or "expected error")
end
print("ok answers", okCount, "of", #answers)
-- Every edit is exactly one undo step, closed even when it fails; locks undone.
print("undo opened", undo.open, "closed", undo.done, "locks", locks, "pasted", type(pasted), "selected", selected, "exported", exported and exported:match("[^/]+$"))
