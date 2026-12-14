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

function OPS.timeline_use(args)
  if type(args.name) ~= "string" or args.name == "" then error("name is required") end
  local p = project()
  local previous = safe(p.GetCurrentTimeline, p)
  local target = timeline({timeline=args.name})
  if not safe(p.SetCurrentTimeline, p, target) then error("cannot select timeline " .. args.name) end
  local current = safe(p.GetCurrentTimeline, p)
  if not current or safe(current.GetName, current) ~= args.name then error("timeline selection failed: " .. args.name) end
  return {previous=previous and safe(previous.GetName, previous), current=safe(current.GetName, current)}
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
-- Every video clip on every video track: {track, start, end, name, enabled}. Used by timeline_focus.
function OPS.timeline_video_items(args)
  local tl = timeline(args)
  local out = {}
  for track = 1, tl:GetTrackCount("video") do
    for _, item in ipairs(tl:GetItemListInTrack("video", track) or {}) do
      out[#out + 1] = { track = track, start = safe(item.GetStart, item), ["end"] = safe(item.GetEnd, item),
                        name = safe(item.GetName, item), enabled = safe(item.GetClipEnabled, item) }
    end
  end
  return { timeline = tl:GetName(), items = out }
end

-- The implementation is isolated so offline fakes exercise the real packing code.
local packSection = dofile(debug.getinfo(1, 'S').source:sub(2):match('^(.*[/\\])') .. 'pack_section.lua')
local snapshots = dofile(debug.getinfo(1, 'S').source:sub(2):match('^(.*[/\\])') .. 'snapshots.lua')
function OPS.pack_section_edit(args)
  return packSection({project=project,timeline=timeline,safe=safe,json=json,output=OUTPUT},args)
end

-- Switch clips on or off: changes = {{track, start, enabled}}. Clips are found by track and start frame.
function OPS.timeline_set_enabled(args)
  local tl = timeline(args)
  local done, missing = 0, {}
  for _, c in ipairs(args.changes or {}) do
    local found = false
    for _, item in ipairs(tl:GetItemListInTrack("video", c.track) or {}) do
      if safe(item.GetStart, item) == c.start then
        item:SetClipEnabled(c.enabled and true or false); found = true; done = done + 1; break
      end
    end
    if not found then missing[#missing + 1] = tostring(c.track) .. "@" .. tostring(c.start) end
  end
  return { changed = done, missing = missing }
end

function OPS.clips(args)
  local tl = timeline(args)
  local kind = args.type or "video"
  local index = args.track or 1
  local items = tl:GetItemListInTrack(kind, index) or {}
  local out = {}
  local count = 0
  if args.start and args["end"] and args.start >= args["end"] then error("clips: start must be less than end") end
  for i, item in ipairs(items) do
    local first, last = safe(item.GetStart, item), safe(item.GetEnd, item)
    -- Half-open record range: return clips that overlap [start, end).
    if (not args.start or (last and last > args.start)) and
       (not args["end"] or (first and first < args["end"])) then
      count = count + 1
      if #out < MAX_ITEMS then
        local row = {name=safe(item.GetName, item), track=index, start=first, ["end"]=last, type=kind}
        if not args.brief then
          local media = safe(item.GetMediaPoolItem, item)
          row.index = i
          row.duration = safe(item.GetDuration, item)
          row.sourceStart = safe(item.GetSourceStartFrame, item)
          row.sourceEnd = safe(item.GetSourceEndFrame, item)
          row.enabled = safe(item.GetClipEnabled, item)
          row.color = safe(item.GetClipColor, item)
          row.file = media and safe(media.GetClipProperty, media, "File Path") or nil
          row.media = media and safe(media.GetName, media) or nil
        end
        out[#out + 1] = row
      end
    end
  end
  return { timeline = tl:GetName(), type = kind, track = index, count = count, items = out, truncated = count > #out }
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
-- Search actual nested timeline items before considering loaded (possibly stale) comps.
local function findTimelineItem(args)
  local tl = timeline(args)
  local kind = args.type or "video"
  -- an index: a number, or "#<n>" (MCP sends strings) = n-th item on args.track (default 1); for duplicate names
  local index = type(args.item) == "number" and args.item or tonumber(tostring(args.item):match("^#(%d+)$"))
  if index then
    local items = safe(tl.GetItemListInTrack, tl, kind, args.track or 1) or {}
    return items[index] or error("no item " .. tostring(args.item))
  end
  local matches, seen, inaccessible = {}, {}, {}
  local function walk(current, path, base, depth)
    if depth > 8 or seen[current] then return end
    seen[current] = true
    for t = 1, (safe(current.GetTrackCount, current, kind) or 0) do
      if depth > 0 or not args.track or args.track == t then
        for _, item in ipairs(safe(current.GetItemListInTrack, current, kind, t) or {}) do
          local name = safe(item.GetName, item)
          local full = path == "" and name or path .. "/" .. name
          local start = safe(item.GetStart, item) or 0
          local mapped = base + start
          if args.item == full or (not tostring(args.item):find("/", 1, true) and args.item == name) then
            matches[#matches+1] = {item=item, nested=depth>0, start=mapped, path=full}
          end
          local media = safe(item.GetMediaPoolItem, item)
          local inner = media and safe(media.GetTimeline, media)
          if not inner and media and safe(media.GetClipProperty, media, "Type") == "Compound" then
            if not tostring(args.item):find("/", 1, true) or tostring(args.item):sub(1, #full+1) == full .. "/" then
              inaccessible[#inaccessible+1] = full
            end
          end
          if inner then
            walk(inner, full, mapped - (safe(item.GetLeftOffset, item) or 0) - (safe(inner.GetStartFrame, inner) or 0), depth+1)
          end
        end
      end
    end
    seen[current] = nil
  end
  walk(tl, "", 0, 0)
  if #matches > 1 then error("ambiguous timeline item " .. tostring(args.item) .. "; use Compound/Inner") end
  if #matches == 1 then return matches[1].item, matches[1] end
  local reason
  if #inaccessible > 0 then
    reason = "cannot reach inner clip " .. tostring(args.item) .. ": Resolve's MediaPoolItem:GetTimeline() returned nil for compound(s) " .. table.concat(inaccessible, ", ") ..
      "; GetSubTimeline is unavailable in Resolve 21.2. Loaded comp names do not prove compound ownership or parent frame placement; use an unpacked clip for these operations"
  end
  return nil, nil, reason
end

timelineItem = function(args)
  local item, location, reason = findTimelineItem(args)
  if not item then error(reason or ("no timeline item named " .. tostring(args.item) .. "; inner clip timeline may be unavailable")) end
  return item, location
end

local function compOf(args)
  -- item = "tool:<Name>": the loaded comp that contains a tool with that name. Comps inside compound clips have no
  -- name and no timeline item through the API (21.2), but once the user opens the compound (media pool double-click
  -- or Open in Timeline) they are loaded: find them by a node only they have. Refuses 0 or several matches.
  if type(args.item) == "string" and args.item:sub(1, 5) == "tool:" then
    local want, matches, seen = args.item:sub(6), {}, {}
    for _, comp in pairs(safe(fu.GetCompList, fu) or {}) do
      if not seen[comp] then
        seen[comp] = true
        if safe(comp.FindTool, comp, want) then matches[#matches + 1] = comp end
      end
    end
    if #matches == 0 then error("no loaded comp contains " .. want .. ": open its compound first (media pool double-click)") end
    if #matches > 1 then error(#matches .. " loaded comps contain " .. want .. ": close the other copies or use a more specific tool name") end
    return matches[1]
  end
  if args.item == nil then
    local comp = safe(fu.GetCurrentComp, fu)
    return comp or error("no composition open: name a timeline item (args.item)")
  end
  local item, _, reason = findTimelineItem(args)
  if item then
    local comp
    if type(args.comp) == "string" then comp = safe(item.GetFusionCompByName, item, args.comp)
    else comp = safe(item.GetFusionCompByIndex, item, args.comp or 1) end
    return comp or error("timeline item has no composition " .. tostring(args.comp or 1)), item
  end
  -- A qualified name must be verified through the compound, never guessed from a stale comp.
  if tostring(args.item):find("/", 1, true) then error(reason or ("cannot resolve compound/inner timeline item " .. args.item)) end
  local matches, seen = {}, {}
  for _, comp in pairs(safe(fu.GetCompList, fu) or {}) do
    if not seen[comp] then
      seen[comp] = true
      local attrs = safe(comp.GetAttrs, comp) or {}
      local filename = tostring(attrs.COMPS_FileName or ""):match("([^/\\]+)$")
      if attrs.COMPS_Name == args.item or filename == args.item then matches[#matches+1] = comp end
    end
  end
  if #matches > 1 then error("ambiguous loaded comps for " .. args.item .. ": " .. #matches .. " matches (may include stale copies); use Compound/Inner or close stale comps") end
  if #matches == 1 then return matches[1] end
  error(reason or ("no timeline item or loaded comp named " .. tostring(args.item)))
end

-- The compositions of a timeline item.
function OPS.fusion_comps(args)
  local item = timelineItem(args)
  return { item = item:GetName(), count = item:GetFusionCompCount(), names = item:GetFusionCompNameList() or {} }
end

local function snapshotEnv()
  return {project=project, timeline=timeline, timelineItem=timelineItem, compOf=compOf, safe=safe, fusion=fu}
end
function OPS.fusion_snapshot(args)
  return snapshots.snapshot(snapshotEnv(), args)
end
function OPS.fusion_snapshots(args)
  return snapshots.list(snapshotEnv(), args)
end
function OPS.fusion_rollback(args)
  return snapshots.rollback(snapshotEnv(), args)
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
  local comp, item = compOf(args)
  local index = type(args.comp) == "number" and args.comp or 1
  local path = string.format("%s/export_%s.comp", OUTPUT, tostring(args.name or os.time()))
  local ok
  if item then ok = safe(item.ExportFusionComp, item, path, index)
  else ok = safe(comp.Save, comp, path) end
  if not ok then error("Resolve refused the export to " .. path) end
  return {path=path, item=args.item, comp=index, loaded=item==nil}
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


-- Nodes can only be moved while their comp shows on the Fusion page. If it doesn't, show it (playhead on the clip,
-- Fusion page), and put page and playhead back afterwards (2026-11-27: tidy failed on the Edit page after an update).
local function show_comp(args, comp, item)
  local fv = comp.CurrentFrame and comp.CurrentFrame.FlowView
  if fv then return fv, nil end
  local tl = project():GetCurrentTimeline()
  local fps = math.floor(tonumber(tl:GetSetting("timelineFrameRate")) + 0.5)
  local function tc(f)
    return string.format("%02d:%02d:%02d:%02d", math.floor(f / (fps * 3600)), math.floor(f / (fps * 60)) % 60,
      math.floor(f / fps) % 60, f % fps)
  end
  local restore = { page = app:GetCurrentPage(), timecode = tl:GetCurrentTimecode(), tl = tl }
  tl:SetCurrentTimecode(tc(item:GetStart() + 1))
  app:OpenPage("fusion")
  for _ = 1, 30 do
    fv = comp.CurrentFrame and comp.CurrentFrame.FlowView
    if fv then break end
    bmd.wait(0.1)
  end
  if not fv then
    app:OpenPage(restore.page); tl:SetCurrentTimecode(restore.timecode)
    error("could not show this comp on the Fusion page")
  end
  return fv, restore
end

-- Fusion shifts pasted nodes relative to its view; put every pasted top-level node back at its written Pos
-- (2026-11-27: re-pasted groups landed 1406 units left of their position).
local function restore_pasted_positions(comp, settings)
  local fv = comp.CurrentFrame and comp.CurrentFrame.FlowView
  if not fv or type(settings.Tools) ~= "table" then return 0 end
  local n = 0
  for name, def in pairs(settings.Tools) do
    local vi = type(def) == "table" and def.ViewInfo
    local p = type(vi) == "table" and vi.Pos
    local t = name ~= "__ctor" and comp:FindTool(name)
    if t and type(p) == "table" and tonumber(p[1]) and tonumber(p[2]) then
      fv:SetPos(t, (tonumber(p[1]) - 55) / 110, (tonumber(p[2]) - 16.5) / 33); n = n + 1
    end
  end
  return n
end

-- Pastes .setting text (tools, groups) into a composition, one undo step.
function OPS.fusion_paste(args)
  local comp, item = compOf(args)
  -- pastes (and putting pasted nodes back in place) need the comp on the Fusion page (2026-11-27: every paste failed
  -- from the Edit page); show it and restore page and playhead afterwards
  local shown, _, restore = pcall(show_comp, args, comp, item)
  if not shown then restore = nil end
  local settings = type(args.settings) == "string" and readsetting(args.settings) or args.settings
  if type(settings) ~= "table" then error("settings: not .setting text or a table") end
  comp:StartUndo(args.label or "Claude: paste")
  local ok, err = pcall(function()
    if comp.CurrentFrame and comp.CurrentFrame.FlowView then comp.CurrentFrame.FlowView:Select() end
    comp:Paste(settings)
    restore_pasted_positions(comp, settings)
  end)
  comp:EndUndo(true)
  if restore then app:OpenPage(restore.page); restore.tl:SetCurrentTimecode(restore.timecode) end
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
    error("paste added nothing for: " .. table.concat(missing, ", ") .. "; most often a group is open in Fusion's node "
      .. "editor (close it so the node editor shows the comp's top level, then paste again); else another clip on a "
      .. "higher track owns the Fusion page")
  end
  return { pasted = true, tools = names }
end

-- Delete tools without Fusion's implicit consumer rewiring. Inspect connections
-- through GetConnectedOutput only: reading image/3D values can freeze Resolve.
function OPS.fusion_delete(args)
  local comp = compOf(args)
  if type(args.names) ~= "table" or #args.names == 0 then error("names: a nonempty list of tool names") end
  local before, tools, requested, removed = {}, {}, {}, {}
  local function collect(list)
    for _, t in pairs(list or {}) do
      if not before[t] then
        before[t] = true
        tools[#tools + 1] = t
        local a = t:GetAttrs() or {}
        if a.TOOLS_RegID == "GroupOperator" or a.TOOLS_RegID == "MacroOperator" then
          collect(safe(t.GetToolList, t, false))
        end
      end
    end
  end
  collect(comp:GetToolList(false))
  for _, name in ipairs(args.names) do
    if type(name) ~= "string" then error("names: expected strings") end
    local t = comp:FindTool(name) or error("no tool named " .. name)
    requested[t], removed[t] = true, true
  end
  -- A group's children disappear too; capture their outside wires as well.
  local changed = true
  while changed do
    changed = false
    for _, t in ipairs(tools) do
      local parent = (t:GetAttrs() or {}).TOOLH_GroupParent
      if parent and removed[parent] and not removed[t] then removed[t], changed = true, true end
    end
  end
  local wires, upstream = {}, {}
  local function toolname(t) return (t:GetAttrs() or {}).TOOLS_Name end
  for _, t in ipairs(tools) do
    local incoming = {}
    for _, input in pairs(t:GetInputList() or {}) do
      local output = input:GetConnectedOutput()
      if output then
        incoming[#incoming + 1] = output
        local source = output:GetTool()
        if removed[t] or removed[source] then
          wires[#wires + 1] = { input = input, output = output, source = source, consumer = t,
            info = { from = toolname(source), output = (output:GetAttrs() or {}).OUTS_ID,
                     to = toolname(t), input = (input:GetAttrs() or {}).INPS_ID } }
        end
      end
    end
    if removed[t] then
      -- Prefer the tool's designated primary input (e.g. Merge Background).
      -- Without one, only a single connected input is unambiguous.
      local main = safe(t.FindMainInput, t, 1)
      if main then upstream[t] = main:GetConnectedOutput()
      elseif #incoming == 1 then upstream[t] = incoming[1] end
    end
  end
  local function replacement(output, seen)
    local source = output:GetTool()
    if not removed[source] then return output end
    if seen[source] then return nil end
    seen[source] = true
    return upstream[source] and replacement(upstream[source], seen) or nil
  end
  local roots = {}
  for t in pairs(requested) do
    local parent = (t:GetAttrs() or {}).TOOLH_GroupParent
    local covered = false
    while parent do
      if requested[parent] then covered = true; break end
      parent = (parent:GetAttrs() or {}).TOOLH_GroupParent
    end
    if not covered then roots[#roots + 1] = t end
  end
  -- Resolve replacements before deleting: deleted tool/output handles are invalid.
  for _, wire in ipairs(wires) do
    if args.bridge == true and not removed[wire.consumer] then
      wire.replacement = replacement(wire.output, {})
    end
  end
  local deleted, removed_strays, dropped = {}, {}, {}
  for t in pairs(removed) do deleted[#deleted + 1] = toolname(t) end
  table.sort(deleted)
  comp:StartUndo(args.label or "Claude: delete nodes")
  local ok, err = pcall(function()
    -- Explicitly disconnect before deleting so Fusion cannot bridge by itself.
    for _, wire in ipairs(wires) do wire.input:ConnectTo(nil) end
    for _, t in ipairs(roots) do t:Delete() end
    -- Delete only NEW, empty Merge tools. Existing or connected merges survive.
    -- Repeat because deleting a stray can itself create another empty merge.
    for pass = 1, 100 do
      local strays = {}
      for _, t in pairs(comp:GetToolList(false) or {}) do
        local id = (t:GetAttrs() or {}).TOOLS_RegID
        if not before[t] and (id == "Merge" or id == "Merge3D") then
          local empty = true
          for _, input in pairs(t:GetInputList() or {}) do
            if input:GetConnectedOutput() then empty = false; break end
          end
          if empty then strays[#strays + 1] = t end
        end
      end
      if #strays == 0 then break end
      if pass == 100 then error("empty Merge cleanup did not converge") end
      for _, t in ipairs(strays) do
        removed_strays[#removed_strays + 1] = toolname(t)
        t:Delete()
      end
    end
    for _, wire in ipairs(wires) do
      local output = wire.replacement
      if not removed[wire.consumer] then wire.input:ConnectTo(output) end
      if not output then dropped[#dropped + 1] = wire.info end
    end
  end)
  comp:EndUndo(ok)
  if not ok then error(err) end
  table.sort(removed_strays)
  return { deleted = deleted, removed_strays = removed_strays, dropped_wires = dropped }
end

-- Layout-only edit, one undo step. Validate everything before moving anything.
function OPS.fusion_set_positions(args)
  local comp, item = compOf(args)
  local okv, fv, restore = pcall(show_comp, args, comp, item)
  if not okv or not fv then error("could not show this comp on the Fusion page: " .. tostring(fv)) end
  local moves = {}
  for name, pos in pairs(args.positions or {}) do
    local t = comp:FindTool(name)
    if not t then error("no tool named " .. tostring(name)) end
    local gx, gy = tonumber(pos[1]), tonumber(pos[2])
    if not gx or not gy or gx ~= gx or gy ~= gy or math.abs(gx) == math.huge or math.abs(gy) == math.huge then
      error("invalid grid position for " .. tostring(name))
    end
    moves[#moves + 1] = { t, gx, gy }
  end
  comp:StartUndo(args.label or "Claude: tidy layout")
  local ok, err = pcall(function()
    for _, m in ipairs(moves) do fv:SetPos(m[1], m[2], m[3]) end
  end)
  comp:EndUndo(ok)
  if restore then app:OpenPage(restore.page); restore.tl:SetCurrentTimecode(restore.timecode) end
  if not ok then error(err) end
  return { moved = #moves, page_switched = restore ~= nil }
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

-- Read animation metadata only, never image/3D values. Bound both rows and total keys.
function OPS.keys(args)
  local comp = compOf(args)
  local prefix, out, count = args.prefix or "", {}, 0
  for _, tool in pairs(safe(comp.GetToolList, comp, false) or {}) do
    local name = (safe(tool.GetAttrs, tool) or {}).TOOLS_Name or ""
    if name:sub(1, #prefix) == prefix then
      for _, input in pairs(safe(tool.GetInputList, tool) or {}) do
        local attrs = safe(input.GetAttrs, input) or {}
        local output = safe(input.GetConnectedOutput, input)
        local modifier = output and safe(output.GetTool, output)
        local keys = modifier and safe(modifier.GetKeyFrames, modifier)
        if type(keys) ~= "table" or next(keys) == nil then keys = safe(input.GetKeyFrames, input) end
        if type(keys) ~= "table" then keys = {} end
        local rows = {}
        for frame, key in pairs(keys or {}) do
          local value = key
          if type(key) == "table" then
            if attrs.INPS_DataType == "Point" and type(key[1]) == "number" and type(key[2]) == "number" then
              value = {key[1], key[2], key[3]}
            else
              value = key[1]
              if value == nil then value = key.Value end
              if type(value) == "table" then value = {value[1], value[2], value[3]} end
            end
          end
          if type(frame) == "number" and (type(value) == "number" or type(value) == "string" or type(value) == "boolean" or
              (type(value) == "table" and type(value[1]) == "number" and type(value[2]) == "number" and (value[3] == nil or type(value[3]) == "number"))) then
            if count >= MAX_ITEMS then
              table.sort(rows, function(a,b) return a[1]<b[1] end)
              if #rows > 0 then out[#out+1] = {tool=name, input=attrs.INPS_ID, keys=rows} end
              return {inputs=out, truncated=true, limit=MAX_ITEMS}
            end
            rows[#rows+1] = {frame, value}; count=count+1
          end
        end
        table.sort(rows, function(a,b) return a[1]<b[1] end)
        if #rows > 0 then out[#out+1] = {tool=name, input=attrs.INPS_ID, keys=rows} end
        if #out >= 200 then return {inputs=out, truncated=true, limit=MAX_ITEMS} end
      end
    end
  end
  table.sort(out, function(a,b) return a.tool .. a.input < b.tool .. b.input end)
  return {inputs=out, truncated=false, limit=MAX_ITEMS}
end

-- Set or create a BezierSpline on an input. Handles passed as absolute points
-- are converted to offsets from their key, as SetKeyFrames expects.
-- SetKeyFrames(keys, true) does not always replace: Resolve 21.2 can keep an old
-- key next to the new ones (live 2026-11-28: a key moved 212.59 -> 205.09 left
-- 212.59 behind). The same call sees the stray, so delete every key that was not
-- asked for. Deleting a key rewrites its neighbours' handles (to nonsense), so
-- the asked-for keys are set once more afterwards; then the count is checked.
-- Returns the removed frames.
local function removeStrayKeys(spline, frames, keys)
  local removed = {}
  for f, _ in pairs(spline:GetKeyFrames() or {}) do
    local wanted = false
    for _, g in ipairs(frames) do if math.abs(f - g) < 1e-4 then wanted = true; break end end
    if not wanted then spline:DeleteKeyFrames(f - 1e-4, f + 1e-4); removed[#removed + 1] = f end
  end
  if #removed > 0 then spline:SetKeyFrames(keys, true) end
  local n = 0
  for _ in pairs(spline:GetKeyFrames() or {}) do n = n + 1 end
  if n ~= #frames then error(string.format("keys after SetKeyFrames: %d, asked for %d", n, #frames)) end
  return removed
end

-- ctx.set_keys(spline, keys) for fusion_run: SetKeyFrames(keys, true) (relative
-- handles) plus the stray-key cleanup above. Returns the removed frames.
local function ctxSetKeys(spline, keys)
  local frames = {}
  for f, _ in pairs(keys) do frames[#frames + 1] = f end
  spline:SetKeyFrames(keys, true)
  return removeStrayKeys(spline, frames, keys)
end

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
  local ok, err = pcall(function() spline:SetKeyFrames(keys, true); return removeStrayKeys(spline, frames, keys) end)
  local strays = ok and err or {}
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
  return { keys = readback, largestOneFrameStep = largest, atFrame = at, removedStrayKeys = strays }
end

-- Fusion records no undo step for a group without changes (live 2026-11-28), so
-- a blind Undo after a failed run would undo the user's previous change. This
-- makes one change that cancels itself out (a tool's Comments set and put back),
-- so the run's undo step always exists. Returns true when it could.
local function markUndoStep(comp)
  local tools = safe(comp.GetToolList, comp, false) or {}
  for _, t in pairs(tools) do
    local old = safe(function() return t:GetInput("Comments") end)
    if type(old) == "string" then
      local ok = pcall(function() t:SetInput("Comments", old .. " "); t:SetInput("Comments", old) end)
      if ok then return true end
    end
  end
  return false
end

-- Runs args.run (a function, written in the request) with the composition:
-- run({ comp, fusion, resolve, project, timeline, item, args, set_keys }), one
-- undo step. All or nothing: when the run errors, its partial changes are undone.
-- Returns what it returns (plain values only).
function OPS.fusion_run(args)
  if type(args.run) ~= "function" then error("args.run: a function(ctx)") end
  local comp, item = compOf(args)
  comp:StartUndo(args.label or "Claude: edit")
  local marked = markUndoStep(comp)
  comp:Lock()
  local ok, result = pcall(args.run, { comp = comp, fusion = fu, resolve = app, project = project(), timeline = safe(timeline, {}),
    item = item, args = args, set_keys = ctxSetKeys })
  -- A run that switches project (LoadProject) or replaces the comp (ImportFusionComp) leaves `comp` dead:
  -- its methods are nil. The run itself worked, so don't report a false error (2026-12-02: "attempt to
  -- call method 'Unlock' (a nil value)" twice on successful runs).
  local alive = pcall(function() comp:Unlock() end)
  if alive then pcall(function() comp:EndUndo(true) end) end
  if not ok and not alive then
    error(tostring(result) .. " (the comp was closed or replaced during the run: nothing to undo, check the comp)")
  end
  if not ok then
    if marked and pcall(function() comp:Undo(1) end) then error(tostring(result) .. " (the run's partial changes were undone)") end
    error(tostring(result) .. " (WARNING: could not undo the run's partial changes: check the comp)")
  end
  return result
end

-- A timeline frame as non-drop timecode at the timeline's rate.
local function timecode(frame, fps)
  return string.format("%02d:%02d:%02d:%02d", math.floor(frame / (fps * 3600)), math.floor(frame / (fps * 60)) % 60,
    math.floor(frame / fps) % 60, frame % fps)
end

-- Export without seeking. The client selects a playhead page only for the legacy fallback.
function OPS.still(args)
  local p = project()
  local tl = timeline(args)
  local fps = math.floor(tonumber(tl:GetSetting("timelineFrameRate")) + 0.5)
  local target, exportItem, itemOffset
  if args.frame ~= nil then
    if args.item ~= nil then
      local item, location = timelineItem(args)
      -- a left offset is a trim only when it is shorter than the clip; Fusion clips can report their source timecode
      -- here (86400 = one hour), which dropped the hour from the seek (2026-11-27)
      local lo = safe(item.GetLeftOffset, item) or 0
      local dur = safe(item.GetDuration, item) or 0
      if lo < 0 or lo >= dur then lo = 0 end
      itemOffset = args.frame - lo
      exportItem = item
      target = item:GetStart() + itemOffset
      if location and location.nested then
        target = location.start + itemOffset
        exportItem = nil
      end
    else
      target = tl:GetStartFrame() + args.frame
    end
  end
  if args.item ~= nil and args.frame == nil then
    local item, location = timelineItem(args)
    if not location or not location.nested then exportItem = item end
  end
  local source = exportItem or tl
  local path = string.format("%s/%s.png", OUTPUT, tostring(args.name or ("still_" .. (CALL and CALL.id or os.time()))))
  if not args._legacy then
    if not source.ExportFrame then return { legacyRequired = true } end
    local was = tl:GetCurrentTimecode()
    local offset = exportItem and itemOffset or (target and target - tl:GetStartFrame())
    if offset == nil then
      if not was then error("frame is required when the current playhead is unavailable") end
      local h, m, s, f = was:match("(%d+):(%d+):(%d+)[:;](%d+)")
      target = ((tonumber(h)*60 + tonumber(m))*60 + tonumber(s))*fps + tonumber(f)
      offset = target - (exportItem and source:GetStart() or tl:GetStartFrame())
    end
    local options = { outputType = "file", filePath = path, maxDimension = args.max_dimension or 0 }
    if args.roi then
      options.roiX, options.roiY, options.roiWidth, options.roiHeight = unpack(args.roi)
    end
    local result = source:ExportFrame(offset, options)
    if not result or not result.success then error("ExportFrame failed: " .. tostring(result and result.error)) end
    return { path = path, timecode = target and timecode(target, fps) or was,
      page = app:GetCurrentPage(), restored = was, method = "ExportFrame" }
  end
  local was = tl:GetCurrentTimecode()
  if not was then error("cannot read current playhead") end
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
