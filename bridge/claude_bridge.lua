-- claude_bridge: Workspace > Scripts > claude_bridge starts it.
--
-- A mailbox bridge between Claude and this Resolve (the free App Store
-- build: Lua only, no `io`, no Python). Claude drops requests into the
-- mailbox folder as req_000001.lua, req_000002.lua, ... each returning a data
-- table { op = "clips", args = { ... } }. This script runs them in order
-- (dofile) and answers in Fusion's preferences, Global.ClaudeBridge.Response
-- (JSON), which Fusion saves to disk for Claude to read. It only knows the
-- operations in OPS; anything else is refused. Most only read; the fusion_*
-- edits (fusion_paste, fusion_run) each make one undo step in the
-- composition, so Cmd+Z in Fusion takes the whole edit back.
--
-- It runs until a { op = "stop" } request, or after IDLE_LIMIT seconds
-- without one. It saves the preferences only when it starts, answers or
-- stops: Fusion's own interface (the colour picker, quitting) uses the same
-- file, and saving it every few seconds from here crashed Resolve
-- (2026-10-26). Scripts-menu scripts run as their own process, so Resolve's
-- interface stays responsive meanwhile.

-- Studio (2026-10-28): the client runs one request through fusion:Execute with CLAUDE_BRIDGE_CALL
-- = { id, op, args } and CLAUDE_BRIDGE_MAILBOX set; see the end of this file.
local MAILBOX = CLAUDE_BRIDGE_MAILBOX or [[/Users/naseemtoumeh/Library/Containers/com.blackmagic-design.DaVinciResolveLite/Data/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/.claude_lua_bridge]]
local CALL = CLAUDE_BRIDGE_CALL
-- Seconds between looks at the mailbox, and of silence before it stops by
-- itself.
local POLL = 0.25
local IDLE_LIMIT = 2 * 3600
-- Most items any one answer lists, so the preferences file stays small.
local MAX_ITEMS = 2000

local fu = fusion or bmd.scriptapp("Fusion")
local app = resolve or bmd.scriptapp("Resolve")

local function pref(key, value) fu:SetPrefs("Global.ClaudeBridge." .. key, value) end
-- Resolve 21.1.2 (App Store update, 2026-10-28): fusion:SavePrefs is nil. Use the first object
-- that still saves; if none does, stop with a list of what exists (the Console shows errors).
local saver = CALL and fu
if not CALL then for _, get in ipairs({ function() return fu end, function() return bmd.scriptapp("Fusion") end,
    function() return app:Fusion() end, function() return comp end }) do
  local ok, obj = pcall(get)
  if ok and obj and pcall(function() return obj.SavePrefs end) and obj.SavePrefs then saver = obj break end
end end
if not saver then
  local r = {}
  for _, k in ipairs({ "SetPrefs", "GetPrefs", "SavePrefs", "LoadPrefs", "GetPrefsFile", "MapPath" }) do
    local ok, v = pcall(function() return fu[k] end); r[#r + 1] = "fusion." .. k .. "=" .. (ok and type(v) or "ERR")
  end
  for _, k in ipairs({ "writefile", "readfile", "fileexists", "createdir" }) do
    local ok, v = pcall(function() return bmd[k] end); r[#r + 1] = "bmd." .. k .. "=" .. (ok and type(v) or "ERR")
  end
  r[#r + 1] = "io=" .. type(io)
  r[#r + 1] = "jit=" .. type(jit)
  local okf, ffi = pcall(require, "ffi"); r[#r + 1] = "ffi=" .. (okf and type(ffi) or "no")
  if okf and ffi then
    local okc = pcall(function() ffi.cdef("typedef struct FILE FILE; FILE *fopen(const char*, const char*); int fputs(const char*, FILE*); int fclose(FILE*);") end)
    local okw = okc and pcall(function()
      local fh = ffi.C.fopen(MAILBOX .. "/probe_ffi.txt", "w"); ffi.C.fputs("ffi works", fh); ffi.C.fclose(fh) end)
    r[#r + 1] = "ffi.fopen_write=" .. tostring(okw)
  end
  for _, k in ipairs({ "execute", "rename", "remove", "getenv", "tmpname" }) do r[#r + 1] = "os." .. k .. "=" .. type(os and os[k]) end
  r[#r + 1] = "package.loadlib=" .. type(package and package.loadlib)
  local okc2, c = pcall(function() return fu:GetCurrentComp() end)
  if okc2 and c then
    -- route 1: an answer as custom data on MediaOut1, written with SaveSettings (nodes untouched)
    local okt, t = pcall(function() return c:FindTool("MediaOut1") end)
    if okt and t then
      local okw = pcall(function()
        t:SetData("ClaudeProbe", "savesettings works")
        t:SaveSettings(MAILBOX .. "/probe_savesettings.setting")
        t:SetData("ClaudeProbe", nil)
      end)
      r[#r + 1] = "MediaOut1.SaveSettings=" .. tostring(okw) .. " exists=" .. tostring(bmd.fileexists(MAILBOX .. "/probe_savesettings.setting"))
    else r[#r + 1] = "MediaOut1=none" end
  else r[#r + 1] = "comp=none" end
  -- Resolve's own exports (they write files as their normal job)
  local function try(name, f)
    local ok, res = pcall(f); r[#r + 1] = name .. "=" .. (ok and tostring(res) or ("ERR " .. tostring(res)))
  end
  local pm = app:GetProjectManager(); local project = pm and pm:GetCurrentProject()
  local tl = project and project:GetCurrentTimeline()
  try("export_comp", function()
    local item = tl:GetCurrentVideoItem()
    local cc = fu:GetCurrentComp(); if cc then cc:SetData("ClaudeProbe", "export carries data") end
    local ok = item:ExportFusionComp(MAILBOX .. "/probe_export.comp", 1)
    if cc then cc:SetData("ClaudeProbe", nil) end
    return tostring(ok) .. "/" .. tostring(bmd.fileexists(MAILBOX .. "/probe_export.comp"))
  end)
  try("export_meta", function()
    local mp = project:GetMediaPool(); local clips = mp:GetRootFolder():GetClipList()
    local ok = mp:ExportMetadata(MAILBOX .. "/probe_meta.csv", { clips[1] })
    return tostring(ok) .. "/" .. tostring(bmd.fileexists(MAILBOX .. "/probe_meta.csv"))
  end)
  try("export_edl", function()
    local ok = tl:Export(MAILBOX .. "/probe_tl.edl", app.EXPORT_EDL, app.EXPORT_NONE)
    return tostring(ok) .. "/" .. tostring(bmd.fileexists(MAILBOX .. "/probe_tl.edl"))
  end)
  error("claude_bridge: no SavePrefs in this Resolve. CLAUDE PROBE: " .. table.concat(r, " | "))
end
local function save() saver:SavePrefs() end

-- JSON, enough for answers: tables with 1..n keys are arrays, others objects.
local function json(v)
  local t = type(v)
  if t == "nil" then return "null" end
  if t == "boolean" then return v and "true" or "false" end
  if t == "number" then
    if v ~= v or v == math.huge or v == -math.huge then return "null" end
    return string.format("%.14g", v)
  end
  if t == "string" then
    return '"' .. v:gsub('[%c"\\]', function(c)
      local named = { ['"'] = '\\"', ['\\'] = '\\\\', ['\n'] = '\\n', ['\r'] = '\\r', ['\t'] = '\\t' }
      return named[c] or string.format("\\u%04x", c:byte())
    end) .. '"'
  end
  if t == "table" then
    -- Resolve tags some lists with an internal __flags entry: not data.
    local n = 0
    for k in pairs(v) do if k ~= "__flags" then n = n + 1 end end
    -- Empty tables are lists ("no items"), the commoner case here.
    local array = #v == n
    local parts = {}
    if array then
      for i = 1, n do parts[i] = json(v[i]) end
      return "[" .. table.concat(parts, ",") .. "]"
    end
    for k, x in pairs(v) do if k ~= "__flags" then parts[#parts + 1] = json(tostring(k)) .. ":" .. json(x) end end
    return "{" .. table.concat(parts, ",") .. "}"
  end
  return json(tostring(v))
end

-- A value from the API, or nil if the call fails (some fail on some items).
local function safe(f, ...)
  local ok, v = pcall(f, ...)
  if ok then return v end
  return nil
end

local function project()
  local pm = app:GetProjectManager()
  local p = pm and pm:GetCurrentProject()
  if not p then error("no project open") end
  return p
end

-- The timeline named by args.timeline (name or 1-based index), else the
-- current one.
local function timeline(args)
  local p = project()
  local want = args and args.timeline
  if want == nil then
    local tl = p:GetCurrentTimeline()
    if not tl then error("no timeline open") end
    return tl
  end
  if type(want) == "number" then
    local tl = p:GetTimelineByIndex(want)
    if not tl then error("no timeline " .. want) end
    return tl
  end
  for i = 1, p:GetTimelineCount() do
    local tl = p:GetTimelineByIndex(i)
    if tl and tl:GetName() == want then return tl end
  end
  error("no timeline named " .. tostring(want))
end

local TRACK_TYPES = { "video", "audio", "subtitle" }

local OPS = {}

-- Is anyone there?
function OPS.ping()
  return { pong = true, time = os.time() }
end

-- Resolve, the project, the current timeline and its tracks.
function OPS.info()
  local out = { product = app:GetProductName(), version = app:GetVersionString() }
  local pm = app:GetProjectManager()
  local p = pm and pm:GetCurrentProject()
  if p then
    out.project = p:GetName()
    out.timelineCount = p:GetTimelineCount()
    local tl = p:GetCurrentTimeline()
    if tl then
      out.timeline = {
        name = tl:GetName(),
        startTimecode = safe(tl.GetStartTimecode, tl),
        startFrame = safe(tl.GetStartFrame, tl),
        endFrame = safe(tl.GetEndFrame, tl),
        playhead = safe(tl.GetCurrentTimecode, tl),
        frameRate = safe(tl.GetSetting, tl, "timelineFrameRate"),
        width = safe(tl.GetSetting, tl, "timelineResolutionWidth"),
        height = safe(tl.GetSetting, tl, "timelineResolutionHeight"),
        tracks = {},
      }
      for _, kind in ipairs(TRACK_TYPES) do out.timeline.tracks[kind] = safe(tl.GetTrackCount, tl, kind) end
    end
  end
  return out
end

-- The projects in the project manager's current folder.
function OPS.projects()
  local pm = app:GetProjectManager()
  return { current = safe(function() return pm:GetCurrentProject():GetName() end), projects = pm:GetProjectListInCurrentFolder() or {} }
end

-- The project's timelines.
function OPS.timelines()
  local p = project()
  local current = p:GetCurrentTimeline()
  local out = {}
  for i = 1, p:GetTimelineCount() do
    local tl = p:GetTimelineByIndex(i)
    if tl then
      out[#out + 1] = { index = i, name = tl:GetName(), current = current ~= nil and tl:GetName() == current:GetName(), startTimecode = safe(tl.GetStartTimecode, tl) }
    end
  end
  return out
end

-- A timeline's tracks: their names and how many items each holds.
function OPS.tracks(args)
  local tl = timeline(args)
  local out = { timeline = tl:GetName() }
  for _, kind in ipairs(TRACK_TYPES) do
    local list = {}
    for i = 1, (safe(tl.GetTrackCount, tl, kind) or 0) do
      local items = safe(tl.GetItemListInTrack, tl, kind, i) or {}
      list[#list + 1] = { index = i, name = safe(tl.GetTrackName, tl, kind, i), items = #items }
    end
    out[kind] = list
  end
  return out
end

-- The items on one track (args.type: "video" (default), "audio" or
-- "subtitle"; args.track: 1-based, default 1): where they sit and what they
-- come from.
function OPS.clips(args)
  local tl = timeline(args)
  local kind = args.type or "video"
  local index = args.track or 1
  local items = tl:GetItemListInTrack(kind, index) or {}
  local out = {}
  for i, item in ipairs(items) do
    if i > MAX_ITEMS then break end
    local media = safe(item.GetMediaPoolItem, item)
    out[#out + 1] = {
      index = i,
      name = safe(item.GetName, item),
      start = safe(item.GetStart, item),
      ["end"] = safe(item.GetEnd, item),
      duration = safe(item.GetDuration, item),
      sourceStart = safe(item.GetSourceStartFrame, item),
      sourceEnd = safe(item.GetSourceEndFrame, item),
      enabled = safe(item.GetClipEnabled, item),
      color = safe(item.GetClipColor, item),
      file = media and safe(media.GetClipProperty, media, "File Path") or nil,
      media = media and safe(media.GetName, media) or nil,
    }
  end
  return { timeline = tl:GetName(), type = kind, track = index, count = #items, items = out }
end

-- A timeline's markers, by frame.
function OPS.markers(args)
  local tl = timeline(args)
  local out = {}
  for frame, m in pairs(tl:GetMarkers() or {}) do
    out[#out + 1] = { frame = frame, color = m.color, name = m.name, note = m.note, duration = m.duration, customData = m.customData }
  end
  table.sort(out, function(a, b) return a.frame < b.frame end)
  return { timeline = tl:GetName(), markers = out }
end

-- The media pool's folders and clips (args.depth: how deep, default 3).
function OPS.media(args)
  local pool = project():GetMediaPool()
  local depth = args.depth or 3
  local count = 0
  local function folder(f, level)
    local clips = {}
    for _, clip in ipairs(safe(f.GetClipList, f) or {}) do
      count = count + 1
      if count > MAX_ITEMS then break end
      clips[#clips + 1] = { name = safe(clip.GetName, clip), file = safe(clip.GetClipProperty, clip, "File Path"), duration = safe(clip.GetClipProperty, clip, "Duration") }
    end
    local subs = {}
    if level < depth then
      for _, sub in ipairs(safe(f.GetSubFolderList, f) or {}) do subs[#subs + 1] = folder(sub, level + 1) end
    end
    return { name = safe(f.GetName, f), clips = clips, folders = subs }
  end
  return folder(pool:GetRootFolder(), 1)
end

-- Project settings: one (args.name) or all.
function OPS.settings(args)
  local p = project()
  if args.name then return { [args.name] = p:GetSetting(args.name) } end
  return p:GetSetting()
end

-- Fusion compositions. One is picked by args.item, a timeline item (name, or
-- index on args.type/args.track, default video 1) and args.comp (name or
-- index, default 1); without args.item, the one open on the Fusion page.
local function timelineItem(args)
  local tl = timeline(args)
  local kind = args.type or "video"
  if type(args.item) == "number" then
    local items = tl:GetItemListInTrack(kind, args.track or 1) or {}
    return items[args.item] or error("no item " .. args.item .. " on " .. kind .. " " .. (args.track or 1))
  end
  for t = 1, (tl:GetTrackCount(kind) or 0) do
    if not args.track or args.track == t then
      for _, item in ipairs(tl:GetItemListInTrack(kind, t) or {}) do
        if item:GetName() == args.item then return item end
      end
    end
  end
  error("no timeline item named " .. tostring(args.item))
end

local function compOf(args)
  if args.item == nil then
    local comp = fu:GetCurrentComp()
    return comp or error("no composition open: name a timeline item (args.item)")
  end
  local item = timelineItem(args)
  local comp
  if type(args.comp) == "string" then comp = item:GetFusionCompByName(args.comp) else comp = item:GetFusionCompByIndex(args.comp or 1) end
  return comp or error("timeline item has no composition " .. tostring(args.comp or 1)), item
end

-- The compositions of a timeline item.
function OPS.fusion_comps(args)
  local item = timelineItem(args)
  return { item = item:GetName(), count = item:GetFusionCompCount(), names = item:GetFusionCompNameList() or {} }
end

-- Every tool of a composition: name, type, its group, and the inputs fed by
-- other tools.
function OPS.fusion_tools(args)
  local comp = compOf(args)
  local out = {}
  for _, tool in pairs(comp:GetToolList(false) or {}) do
    local a = tool:GetAttrs() or {}
    local links = {}
    for _, input in pairs(safe(tool.GetInputList, tool) or {}) do
      local from = safe(input.GetConnectedOutput, input)
      if from then
        local src = safe(from.GetTool, from)
        links[#links + 1] = { input = safe(function() return input:GetAttrs().INPS_ID end), from = src and safe(function() return src:GetAttrs().TOOLS_Name end) }
      end
    end
    local parent = a.TOOLH_GroupParent
    out[#out + 1] = { name = a.TOOLS_Name, type = a.TOOLS_RegID, group = parent and safe(function() return parent:GetAttrs().TOOLS_Name end) or nil, links = links }
    if #out >= MAX_ITEMS then break end
  end
  table.sort(out, function(x, y) return tostring(x.name) < tostring(y.name) end)
  return { count = #out, tools = out }
end

-- Writes a timeline item's composition to a .comp file in the mailbox
-- (Resolve's own export: the only way out for a whole composition here).
function OPS.fusion_export(args)
  if args.item == nil then error("name a timeline item (args.item)") end
  local item = timelineItem(args)
  local index = type(args.comp) == "number" and args.comp or 1
  local path = string.format("%s/export_%s.comp", MAILBOX, tostring(args.name or os.time()))
  local ok = item:ExportFusionComp(path, index)
  if not ok then error("Resolve refused the export to " .. path) end
  return { path = path, item = item:GetName(), comp = index }
end

-- .setting text as the table comp:Paste takes. bmd.readstring fails in free
-- Resolve 21.1.1 ("attempt to index a string value"), so this reads it as Lua:
-- each constructor call Name{...} becomes that table with __ctor = "Name".
local function readsetting(text)
  local env = setmetatable({}, { __index = function(_, k)
    if k == "ordered" then return function() return function(t) return t end end end
    return function(t) if type(t) == "table" then t.__ctor = k end; return t end
  end })
  local f, err = loadstring("return " .. text)
  if not f then error("settings: " .. tostring(err)) end
  setfenv(f, env)
  return f()
end

-- Pastes .setting text (tools, groups) into a composition, one undo step.
function OPS.fusion_paste(args)
  local comp = compOf(args)
  local settings = type(args.settings) == "string" and readsetting(args.settings) or args.settings
  if type(settings) ~= "table" then error("settings: not .setting text or a table") end
  comp:StartUndo(args.label or "Claude: paste")
  local ok, err = pcall(function()
    if comp.CurrentFrame and comp.CurrentFrame.FlowView then comp.CurrentFrame.FlowView:Select() end
    comp:Paste(settings)
  end)
  comp:EndUndo(true)
  if not ok then error(err) end
  -- Paste can quietly add nothing (2026-10-26): look every top-level tool up.
  local names, missing = {}, {}
  for name in pairs(type(settings.Tools) == "table" and settings.Tools or {}) do
    if name ~= "__ctor" then
      names[#names + 1] = name
      if not comp:FindTool(name) then missing[#missing + 1] = name end
    end
  end
  if #missing > 0 then
    error("paste added nothing for: " .. table.concat(missing, ", ") .. " (retry once)")
  end
  return { pasted = true, tools = names }
end

-- Read scalar/value inputs only; image and 3D inputs can hang Resolve.
function OPS.read_values(args)
  local comp = compOf(args)
  local tool = comp:FindTool(args.tool) or error("no tool named " .. tostring(args.tool))
  local wanted, out = {}, { tool = args.tool, values = {}, refused = {} }
  if args.ids then for _, id in ipairs(args.ids) do wanted[id] = true end end
  for _, input in pairs(safe(tool.GetInputList, tool) or {}) do
    local a = safe(input.GetAttrs, input) or {}
    local id, kind = a.INPS_ID, a.INPS_DataType
    if not args.ids or wanted[id] then
      if kind == "Number" or kind == "Point" or kind == "Text" or kind == "FuID" then
        local connected = safe(input.GetConnectedOutput, input)
        if connected then
          local src = safe(connected.GetTool, connected)
          out.values[id] = { connected = src and safe(function() return src:GetAttrs().TOOLS_Name end) or "?" }
        else out.values[id] = { value = safe(tool.GetInput, tool, id), animated = safe(tool.GetInput, tool, id, 0) ~= nil } end
      else out.refused[#out.refused + 1] = { id = id, dataType = kind, note = "not read: unsafe input type" } end
    end
  end
  return out
end

-- Set or create a BezierSpline on an input. Handles passed as absolute points
-- are converted to offsets from their key, as SetKeyFrames expects.
function OPS.set_keys(args)
  local comp = compOf(args)
  local tool = comp:FindTool(args.tool) or error("no tool named " .. tostring(args.tool))
  -- Inputs are fields of the tool (tool["Size"]); Resolve's Lua has no FindInput.
  local input = tool[args.input] or error("no input named " .. tostring(args.input))
  comp:StartUndo(args.label or "Claude: set keys")
  local spline = safe(input.GetConnectedOutput, input)
  spline = spline and safe(spline.GetTool, spline)
  if not spline or safe(function() return spline:GetAttrs().TOOLS_RegID end) ~= "BezierSpline" then
    spline = comp:BezierSpline({})
    input:ConnectTo(spline.Value)
  end
  -- Keys as Fusion takes them: { value, LH = {...}, RH = {...} }. SetKeyFrames
  -- wants handles RELATIVE to their key; .comp text and args.absolute (the
  -- default) give them absolute, so convert.
  local keys, frames = {}, {}
  for frame, key in pairs(args.keys or {}) do
    local f = tonumber(frame)
    local v = key.value or key[1]
    local function rel(h)
      if not h then return nil end
      if args.absolute ~= false then return { h[1] - f, h[2] - v } end
      return { h[1], h[2] }
    end
    keys[f] = { v, LH = rel(key.LH), RH = rel(key.RH) }
    frames[#frames + 1] = f
  end
  table.sort(frames)
  local ok, err = pcall(function() spline:SetKeyFrames(keys, true) end)
  comp:EndUndo(true)
  if not ok then error(err) end
  -- Read back what Resolve plays: every key, and the largest one-frame step
  -- over the whole keyed range (a jump between keys shows up here).
  local readback, largest, at = {}, 0, nil
  for _, f in ipairs(frames) do readback[tostring(f)] = tool:GetInput(args.input, f) end
  local prev = frames[1] and tool:GetInput(args.input, frames[1])
  for f = (frames[1] or 0) + 1, frames[#frames] or 0 do
    local v = tool:GetInput(args.input, f)
    if type(v) == "number" and type(prev) == "number" and math.abs(v - prev) > largest then largest, at = math.abs(v - prev), f end
    prev = v
  end
  return { keys = readback, largestOneFrameStep = largest, atFrame = at }
end

-- Runs args.run (a function, written in the request) with the composition:
-- run({ comp, fusion, resolve, project, timeline, item, args }), one undo
-- step. Returns what it returns (plain values only).
function OPS.fusion_run(args)
  if type(args.run) ~= "function" then error("args.run: a function(ctx)") end
  local comp, item = compOf(args)
  comp:StartUndo(args.label or "Claude: edit")
  comp:Lock()
  local ok, result = pcall(args.run, { comp = comp, fusion = fu, resolve = app, project = project(), timeline = safe(timeline, {}), item = item, args = args })
  comp:Unlock()
  comp:EndUndo(true)
  if not ok then error(result) end
  return result
end

-- A timeline frame as non-drop timecode at the timeline's rate.
local function timecode(frame, fps)
  return string.format("%02d:%02d:%02d:%02d", math.floor(frame / (fps * 3600)), math.floor(frame / (fps * 60)) % 60,
    math.floor(frame / fps) % 60, frame % fps)
end

-- Exports a still of the whole timeline image (all tracks) as a PNG in the
-- mailbox. Stills and playhead moves only work on the Color page, so it goes
-- there, moves, exports, then puts the playhead and the page back.
-- args.frame: frame counted from the timeline start, or with args.item from
-- that item's start in its own (composition) frames; none = where the
-- playhead is. args.name: file name without .png; args.settle: seconds to
-- wait after each switch (default 1.5).
function OPS.still(args)
  local p = project()
  local tl = p:GetCurrentTimeline() or error("no timeline open")
  local fps = math.floor(tonumber(tl:GetSetting("timelineFrameRate")) + 0.5)
  local target
  if args.frame ~= nil then
    if args.item ~= nil then
      local item = timelineItem(args)
      target = item:GetStart() + args.frame - (safe(item.GetLeftOffset, item) or 0)
    else
      target = tl:GetStartFrame() + args.frame
    end
  end
  local settle = tonumber(args.settle) or 1.5
  local page = app:GetCurrentPage()
  local path = string.format("%s/%s.png", MAILBOX, tostring(args.name or ("still_" .. (args.frame or os.time()))))
  app:OpenPage("color")
  bmd.wait(settle)
  -- Read the playhead here: on the Fusion page timecode calls don't reflect it.
  local was = safe(tl.GetCurrentTimecode, tl)
  local ok, result = pcall(function()
    local moved = nil
    if target then
      moved = tl:SetCurrentTimecode(timecode(target, fps))
      bmd.wait(settle)
    end
    return { exported = p:ExportCurrentFrameAsStill(path), moved = moved, timecode = tl:GetCurrentTimecode() }
  end)
  if was then safe(tl.SetCurrentTimecode, tl, was) end
  app:OpenPage(page)
  if not ok then error(result) end
  if not result.exported then error("Resolve refused the still export to " .. path) end
  result.path, result.page, result.restored = path, page, was
  return result
end

function OPS.render_presets()
  return { presets = project():GetRenderPresetList() or {} }
end

function OPS.render_add(args)
  local p = project()
  -- Without an output folder Resolve opens a "Render Path Inaccessible" dialog
  -- the user has to dismiss; refuse instead. The App Store build is sandboxed:
  -- use a folder Resolve can already write to.
  local settings = args.settings or {}
  if not settings.TargetDir then error("render_add needs settings.TargetDir (an output folder Resolve can write to)") end
  if args.preset and not p:LoadRenderPreset(args.preset) then error("no render preset " .. tostring(args.preset)) end
  if not p:SetRenderSettings(settings) then error("Resolve refused the render settings") end
  local id = p:AddRenderJob()
  if not id or id == "" then error("Resolve did not add the job (check the output folder and settings)") end
  return { job = id }
end

function OPS.render_start(args)
  local p = project()
  return { started = p:StartRendering(args.job), rendering = p:IsRenderingInProgress() }
end

function OPS.render_status(args)
  local p = project()
  return { job = args.job and p:GetRenderJobStatus(args.job) or nil, rendering = p:IsRenderingInProgress() }
end

function OPS.render_jobs()
  return { jobs = project():GetRenderJobList() or {} }
end

function OPS.render_delete(args)
  return { deleted = project():DeleteRenderJob(args.job) }
end

function OPS.media_import(args)
  local pool = project():GetMediaPool()
  local folder = pool:GetRootFolder()
  if args.bin then
    local found
    for _, sub in ipairs(folder:GetSubFolderList() or {}) do if sub:GetName() == args.bin then found = sub; break end end
    folder = found or pool:AddSubFolder(folder, args.bin)
  end
  pool:SetCurrentFolder(folder)
  local clips = pool:ImportMedia(args.paths or {}) or {}
  local names = {}
  for _, clip in ipairs(clips) do names[#names + 1] = clip:GetName() end
  return { clips = names }
end

function OPS.marker_add(args)
  local tl = timeline(args)
  -- Marker frames count from the timeline start (as GetMarkers returns them).
  local frame = args.frame
  return { added = tl:AddMarker(frame, args.color or "Blue", args.name or "", args.note or "", args.duration or 1, args.customData or ""), frame = frame }
end

function OPS.marker_delete(args)
  local tl = timeline(args)
  if args.customData ~= nil then return { deleted = tl:DeleteMarkerByCustomData(args.customData) } end
  if args.frame == nil then error("args.frame or args.customData required") end
  return { deleted = tl:DeleteMarkerAtFrame(args.frame) }
end

-- Studio: one request, answered in fusion:SetData (memory, read back by the client); no loop.
if CALL then
  CLAUDE_BRIDGE_CALL = nil
  local answer
  if OPS[CALL.op] then
    local ok, result = pcall(OPS[CALL.op], type(CALL.args) == "table" and CALL.args or {})
    answer = { id = CALL.id, ok = ok, result = ok and result or nil, error = (not ok) and tostring(result) or nil }
  else
    answer = { id = CALL.id, ok = false, error = "unknown op " .. tostring(CALL.op) }
  end
  fu:SetData("ClaudeBridge.Response", json(answer))
  return
end

-- Run by the Studio client without a request: never start the loop below, which would block
-- Fusion's script thread for hours (happened 2026-10-28).
if CLAUDE_BRIDGE_MAILBOX then return end

-- The loop (App Store build): one request at a time, in order.
-- GetPrefs returns nothing at all (not nil) for a key never set.
local saved = fu:GetPrefs("Global.ClaudeBridge.Next")
local nextId = tonumber(saved) or 1
-- One bridge at a time: starting it again (or a second copy left running) made two loops answer
-- the same request, one of them "skipped" (2026-10-27). Each start claims the bridge with a token;
-- an older copy that sees a newer token stops at once, without touching Status.
local token = os.time() .. "-" .. math.floor(os.clock() * 1e6)
pref("Instance", token)
pref("Status", "running")
pref("Started", os.date("%Y-%m-%d %H:%M:%S"))
pref("Beat", os.time())
save()
print("claude_bridge: running, waiting for request " .. nextId)

local lastRequest = os.time()
local stopping = false
local replaced = false
while not stopping do
  local file = string.format("%s/req_%06d.lua", MAILBOX, nextId)
  if fu:GetPrefs("Global.ClaudeBridge.Instance") ~= token then
    replaced = true
    break
  elseif bmd.fileexists(file) then
    -- Mark the request as running before touching it: if it crashes Resolve, the next
    -- start finds Busy == this id and skips it instead of crashing again.
    local busy = fu:GetPrefs("Global.ClaudeBridge.Busy") -- nothing at all when never set
    local crashed = tonumber(busy) == nextId
    pref("Busy", nextId)
    save()
    local loaded, req = false, nil
    if not crashed then loaded, req = pcall(dofile, file) end
    local answer
    if crashed then
      answer = { id = nextId, ok = false, error = "skipped: this request was running when Resolve last quit (crash?)" }
    elseif not loaded or type(req) ~= "table" then
      answer = { id = nextId, ok = false, error = "unreadable request: " .. tostring(req) }
    elseif req.op == "stop" then
      answer = { id = nextId, ok = true, result = "stopping" }
      stopping = true
    elseif OPS[req.op] then
      local ok, result = pcall(OPS[req.op], type(req.args) == "table" and req.args or {})
      answer = { id = nextId, ok = ok, result = ok and result or nil, error = (not ok) and tostring(result) or nil }
    else
      answer = { id = nextId, ok = false, error = "unknown op " .. tostring(req.op) }
    end
    -- No print per request: Console printing from this script thread can crash Resolve
    -- (FusionDoc::PrintF waiting on a mutex, 2026-10-27 15:55). The answer is in the prefs.
    nextId = nextId + 1
    pref("Response", json(answer))
    pref("Next", nextId)
    pref("Busy", 0)
    pref("Beat", os.time())
    save()
    lastRequest = os.time()
  else
    if os.time() - lastRequest > IDLE_LIMIT then
      print("claude_bridge: idle for " .. IDLE_LIMIT .. " s, stopping")
      break
    end
    bmd.wait(POLL)
  end
end
if not replaced then
  pref("Status", "stopped")
  save()
end
print("claude_bridge: stopped")
