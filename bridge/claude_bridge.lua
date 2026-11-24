-- Resolve Studio: execute exactly one CLAUDE_BRIDGE_CALL and answer in memory.
local CALL = CLAUDE_BRIDGE_CALL
local OUTPUT = CLAUDE_BRIDGE_OUTPUT or os.getenv("TMPDIR") or "/tmp"
local MAX_ITEMS = 2000
local fu = fusion or bmd.scriptapp("Fusion")
local app = resolve or bmd.scriptapp("Resolve")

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
local timelineItem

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

-- Per-source transcription for an audio track. Starting transcription is
-- asynchronous; callers must poll this operation until missing == 0 before
-- changing timelines or cleaning up temporary media.
function OPS.subtitle_transcriptions(args)
  local p = project()
  local tl = timeline(args)
  if args.expectedProject and p:GetName() ~= args.expectedProject then error("project changed") end
  if args.expectedTimeline and tl:GetName() ~= args.expectedTimeline then error("timeline changed") end
  local track = args.track or 1
  local items, missing, startedMediaId, seen = {}, 0, nil, {}
  for _, item in ipairs(tl:GetItemListInTrack("audio", track) or {}) do
    local media = item:GetMediaPoolItem()
    if not media then error("audio item has no source media: " .. tostring(item:GetName())) end
    local id = media:GetMediaId()
    local tr = media:GetTranscription() or {}
    local segments = tr.segments or {}
    if #segments == 0 and not seen[id] then
      missing = missing + 1
      if args.startMissing and not startedMediaId then
        if not media:TranscribeAudio() then error("TranscribeAudio failed: " .. tostring(item:GetName())) end
        startedMediaId = id
      end
    end
    seen[id] = true
    items[#items + 1] = {
      name = item:GetName(), mediaId = id, start = item:GetStart(),
      ["end"] = item:GetEnd(), leftOffset = item:GetLeftOffset(),
      transcription = tr,
    }
  end
  return {
    project = p:GetName(), timeline = tl:GetName(), frameRate = tl:GetSetting("timelineFrameRate"),
    timelineStart = tl:GetStartFrame(), items = items, missing = missing,
    startedMediaId = startedMediaId, status = safe(p.GetTranscribeAudioStatus, p),
  }
end

-- Add a native subtitle track without touching clips or switching timelines.
-- A track alone is not an SRT import; caption insertion is handled separately.
function OPS.subtitle_add_track(args)
  local p = project()
  local tl = timeline(args)
  if p:GetName() ~= args.expectedProject then error("project changed") end
  if tl:GetName() ~= args.expectedTimeline then error("timeline changed") end
  local before = tl:GetTrackCount("subtitle") or 0
  if before > 0 then
    if not app:GetProjectManager():SaveProject() then error("project save failed") end
    return { project = p:GetName(), timeline = tl:GetName(), track = before, added = false }
  end
  if not tl:AddTrack("subtitle") then error("Resolve refused subtitle track") end
  local after = tl:GetTrackCount("subtitle") or 0
  if after ~= before + 1 then error("subtitle track count did not increase") end
  if args.name and not tl:SetTrackName("subtitle", after, args.name) then
    error("subtitle track was added but could not be named")
  end
  if not app:GetProjectManager():SaveProject() then error("subtitle track was added but project save failed") end
  return { project = p:GetName(), timeline = tl:GetName(), track = after, added = true }
end

-- Exact, editable Text+ captions on a full-length video clip. The source
-- remains connected to MediaOut through one Merge; updating only replaces the
-- Text+ expression. No timeline switching or background analysis is started.
function OPS.subtitle_textplus_apply(args)
  local p = project()
  local tl = timeline(args)
  if p:GetName() ~= args.expectedProject then error("project changed") end
  if tl:GetName() ~= args.expectedTimeline then error("timeline changed") end
  local item = timelineItem({ timeline = args.timeline, type = "video", track = 1, item = args.item })
  if item:GetStart() ~= tl:GetStartFrame() then error("video clip does not start with timeline") end
  local duration = item:GetEnd() - item:GetStart()
  local rows = args.captions or {}
  if #rows == 0 or #rows > 200 then error("expected 1 to 200 captions") end
  local expression = { ": local t = time;" }
  local previous = 0
  for i, row in ipairs(rows) do
    local start = row.start
    local finish = math.min(row["end"] or -1, duration)
    if type(start) ~= "number" or start < previous or start >= finish or type(row.text) ~= "string" or #row.text > 400 then
      error("invalid caption " .. i)
    end
    expression[#expression + 1] = string.format(" if t >= %d and t < %d then return Text(%q) end;", start, finish, row.text)
    previous = finish
  end
  expression[#expression + 1] = " return Text(\"\")"
  local code = table.concat(expression)
  local count = item:GetFusionCompCount()
  if count > 1 then error("video clip has multiple Fusion comps; choose one explicitly") end
  local comp = count == 0 and item:AddFusionComp() or item:GetFusionCompByIndex(1)
  if not comp then error("Resolve did not provide a Fusion composition") end
  comp:StartUndo("Arabic Text+ captions")
  comp:Lock()
  local ok, result = pcall(function()
    local text = comp:FindTool("Arabic_Captions_Text")
    local merge = comp:FindTool("Arabic_Captions_Merge")
    if not text then
      local out = comp:FindTool("MediaOut1")
      if not out then error("MediaOut1 not found") end
      local old = out.Input and out.Input:GetConnectedOutput()
      local source = old and old:GetTool() or comp:FindTool("MediaIn1")
      if not source then error("video source not found") end
      text = comp:AddTool("TextPlus", 1, 2)
      merge = comp:AddTool("Merge", 3, 1)
      text:SetAttrs({ TOOLS_Name = "Arabic_Captions_Text" })
      merge:SetAttrs({ TOOLS_Name = "Arabic_Captions_Merge" })
      text:SetInput("Font", "Damascus")
      text:SetInput("Style", "Bold")
      text:SetInput("Size", 0.065)
      text:SetInput("Center", { 0.5, 0.1 })
      merge:ConnectInput("Background", source)
      merge:ConnectInput("Foreground", text)
      out:ConnectInput("Input", merge)
    end
    if not merge then error("caption Merge is missing") end
    text.StyledText:SetExpression(code)
    return { comp = (item:GetFusionCompNameList() or {})[1], tool = text:GetAttrs().TOOLS_Name,
             count = #rows, first = rows[1].text, last = rows[#rows].text,
             duration = duration }
  end)
  comp:Unlock()
  comp:EndUndo(true)
  if not ok then error(result) end
  if not app:GetProjectManager():SaveProject() then error("caption overlay changed but save failed") end
  return result
end

-- Fusion compositions. One is picked by args.item, a timeline item (name, or
-- index on args.type/args.track, default video 1) and args.comp (name or
-- index, default 1); without args.item, the one open on the Fusion page.
timelineItem = function(args)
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

-- Writes a timeline item's composition to a .comp file in the output directory
-- (Resolve's own export: the only way out for a whole composition here).
function OPS.fusion_export(args)
  if args.item == nil then error("name a timeline item (args.item)") end
  local item = timelineItem(args)
  local index = type(args.comp) == "number" and args.comp or 1
  local path = string.format("%s/export_%s.comp", OUTPUT, tostring(args.name or os.time()))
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

-- Export the timeline image; the client runs this on a page with a timeline playhead (Color, from Fusion/Deliver).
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
  local was = tl:GetCurrentTimecode()
  if not was then error("cannot read current playhead") end
  local path = string.format("%s/%s.png", OUTPUT, tostring(args.name or ("still_" .. (CALL and CALL.id or os.time()))))
  local ok, result = pcall(function()
    local wanted = target and timecode(target, fps) or was
    if target and not tl:SetCurrentTimecode(wanted) then error("Resolve refused seek to " .. wanted) end
    local actual = tl:GetCurrentTimecode()
    if actual ~= wanted then error("seek mismatch: requested " .. wanted .. ", got " .. tostring(actual)) end
    if not p:ExportCurrentFrameAsStill(path) then error("Resolve refused the still export to " .. path) end
    return { path = path, timecode = actual, page = app:GetCurrentPage(), restored = was }
  end)
  local restored = tl:SetCurrentTimecode(was)
  if not restored or tl:GetCurrentTimecode() ~= was then error("Resolve refused to restore playhead to " .. was) end
  if not ok then error(result) end
  return result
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
