-- Offline fake Studio runs the real Lua dispatcher one request at a time.
local answers = {}
fusion = { SetData = function(_, k, v) answers[#answers + 1] = v end }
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
local item = { GetName = function() return "main" end, GetStart = function() return 86400 end, GetEnd = function() return 86500 end,
  GetDuration = function() return 100 end, GetSourceStartFrame = function() return 0 end, GetSourceEndFrame = function() return 99 end,
  GetClipEnabled = function() return true end, GetClipColor = function() return "" end,
  GetFusionCompCount = function() return 1 end, GetFusionCompNameList = function() return { "Composition 1" } end,
  GetFusionCompByIndex = function(_, i) return i == 1 and comp or nil end, GetFusionCompByName = function(_, n) return n == "Composition 1" and comp or nil end,
  ExportFusionComp = function(_, path) exported = path; return true end,
  GetMediaPoolItem = function() return { GetName = function() return "a.mp4" end, GetClipProperty = function(_, k) return "/x/a.mp4" end } end }
local currentTC = "01:00:01:00"
local mismatch, exportFail, renderFail = false, false, false
local exports, page = 0, "edit"
local tl = { GetName = function() return "Timeline 1" end, GetStartTimecode = function() return "01:00:00:00" end,
  GetStartFrame = function() return 86400 end, GetEndFrame = function() return 90000 end,
  GetCurrentTimecode = function() return currentTC end,
  SetCurrentTimecode = function(_, tc) if not mismatch or tc == "01:00:01:00" then currentTC = tc end; return true end,
  GetSetting = function() return "24" end, GetTrackCount = function(_, k) return k == "video" and 1 or 0 end,
  GetTrackName = function() return "V1" end, GetItemListInTrack = function() return { item } end }
local root = { folders = {}, GetName = function() return "Master" end, GetClipList = function() return {} end,
  GetSubFolderList = function(self) return self.folders end }
local pool = { GetRootFolder = function() return root end }
local p = { GetName = function() return "gulf_trains" end, GetTimelineCount = function() return 1 end, GetTimelineByIndex = function() return tl end,
  GetCurrentTimeline = function() return tl end, GetSetting = function(_, k) return k and "x" or { a = "1" } end,
  GetMediaPool = function() return pool end,
  ExportCurrentFrameAsStill = function() exports = exports + 1; if exportFail then error("export failed") end; return true end }
resolve = { GetCurrentPage = function() return page end,
  OpenPage = function() error("must not change pages") end,
  GetProductName = function() return "DaVinci Resolve Studio" end, GetVersionString = function() return "21.1" end,
  GetProjectManager = function() return { GetCurrentProject = function() return p end, GetProjectListInCurrentFolder = function() return { "gulf_trains", "pakistan" } end } end }

local canvas = fakeTool("ARE_Canvas", "Background")
local three = fakeTool("Group3D", "GroupOperator")
canvas.FindMainOutput = function() return { GetAttrs = function() return { OUTS_DataType = "Image" } end } end
three.FindMainOutput = function() return { GetAttrs = function() return { OUTS_DataType = "DataType3D" } end } end
comp.tools[#comp.tools+1] = canvas
comp.tools[#comp.tools+1] = three
comp.CurrentTime = 45
local temp
-- Like Resolve: with a tool selected, AddTool splices the new tool after it, so the bridge must
-- clear the selection first (MediaOut1 got relinked this way, 2026-10-28).
comp.ActiveTool = canvas
comp.SetActiveTool = function(_, tool) comp.ActiveTool = tool end
comp.AddTool = function(_, id)
  assert(id == "Saver")
  assert(comp.ActiveTool == nil, "AddTool called with a tool selected: it would be spliced in")
  temp = { inputs = {}, SetAttrs = function() end,
    Output = { GetConnectedInputs = function() return {} end },
    ConnectInput = function(_, name, output) assert(name == "Input"); assert(output) end }
  temp.SetInput = function(_, k, v) temp.inputs[k] = v end
  temp.Delete = function() comp:DeleteTool(temp) end
  comp.tools[#comp.tools+1] = temp
  return temp
end
comp.DeleteTool = function(_, tool)
  for i,t in ipairs(comp.tools) do if t == tool then table.remove(comp.tools,i); return end end
  error("tool not found")
end
comp.Render = function(_, settings)
  assert(settings.Wait and settings.Start == 1830 and settings.End == 1830 and settings.Tool == temp)
  if renderFail then error("render blocked in Resolve") end
  -- Like Resolve: trailing digits are the frame-number field (padding = digit count).
  local clip = temp.inputs.Clip:gsub("(%d+)(%.%w+)$", function(d, ext) return string.format("%0" .. #d .. "d", settings.Start) .. ext end)
  local f = assert(io.open(clip, "wb"))
  f:write("\137PNG\r\n\26\n", "\0\0\0\13IHDR", "\0\0\8\112\0\0\15\0")
  f:close()
  return true
end
bmd = { readstring = function(s) return assert(loadstring("return " .. s))() end }
CLAUDE_BRIDGE_OUTPUT = arg[2] or "/tmp"
local function request(op, args, expected)
  CLAUDE_BRIDGE_CALL = { id = #answers+1, op = op, args = args or {} }
  dofile(arg[1])
  local answer = answers[#answers]
  assert(answer:find('"ok":' .. tostring(expected), 1, true), answer)
  assert(CLAUDE_BRIDGE_CALL == nil)
  assert(undo.open == undo.done and locks == 0)
  return answer
end
for _,op in ipairs({"ping","info","projects","timelines","tracks","clips","media","settings","fusion_tools"}) do
  request(op, {}, true)
end
request("fusion_comps", {item="main"}, true)
request("fusion_export", { item = "main" }, true)
request("read_values", {tool="Map_Wide"}, true)
request("fusion_run", {run=function() error("boom") end}, false)
request("fusion_tools", {item="missing"}, false)
request("delete_everything", {}, false)
request("still", {frame=1830, _legacy=true}, true)
assert(currentTC == "01:00:01:00" and exports == 1 and page == "edit")
mismatch = true
assert(request("still", {frame=1830, _legacy=true}, false):find("seek mismatch",1,true))
assert(exports == 1 and currentTC == "01:00:01:00")
mismatch = false; exportFail = true
request("still", {frame=1830, _legacy=true}, false)
assert(currentTC == "01:00:01:00")
print("Studio Lua checks passed: " .. #answers .. " requests; undo balanced")
-- Native frame exports select the item or timeline, preserve comp-frame trim semantics,
-- pass crop/size options through, and never seek or export via the legacy API.
local nativeOffset, nativeOptions
local function exportFrame(self, offset, options)
  nativeOffset, nativeOptions = offset, options
  return { success=true, width=800, height=450 }
end
local beforeNativeExports = exports
tl.ExportFrame = exportFrame
request("still", {frame=120, max_dimension=800, roi={0.1,0.2,0.3,0.4}}, true)
assert(nativeOffset == 120 and nativeOptions.maxDimension == 800)
assert(nativeOptions.roiX == 0.1 and nativeOptions.roiHeight == 0.4)
assert(currentTC == "01:00:01:00" and exports == beforeNativeExports)
item.ExportFrame = exportFrame
item.GetLeftOffset = function() return 10 end
request("still", {item="main",frame=120}, true)
assert(nativeOffset == 110)
assert(currentTC == "01:00:01:00" and exports == beforeNativeExports)
