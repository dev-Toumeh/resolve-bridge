-- Whole-comp recovery, isolated for offline testing. No comp is ever deleted.
local M = {}
local root = debug.getinfo(1, 'S').source:sub(2):match('^(.*[/\\])') .. 'snapshots'
local function clean(value)
  local name = tostring(value or ''):gsub('[^A-Za-z0-9._-]', '_')
  if name == '' or name == '.' or name == '..' then return '_' end
  return name
end
local function quote(s) return "'" .. s:gsub("'", "'\\''") .. "'" end
local function parts(file)
  return file:match('^(%d%d%d%d%d%d%d%d%-%d%d%d%d%d%d)_([A-Za-z0-9._-]+)%.comp$')
end
local function files(folder)
  local rows = {}
  -- Only regular files, never directories or symlinks; ls orders subsecond ties too.
  local pipe = io.popen('find ' .. quote(folder) .. " -maxdepth 1 -type f -name '*.comp' -exec ls -1t {} + 2>/dev/null")
  if not pipe then error('cannot list snapshots') end
  for path in pipe:lines() do
    local file = path:match('([^/]+)$')
    local time, label = parts(file or '')
    if time then
      local f = io.open(path, 'rb')
      if f then
        rows[#rows+1] = {file=file, time=time, label=label, bytes=f:seek('end')}
        f:close()
      end
    end
  end
  pipe:close()
  return rows
end
local function isTool(args)
  return type(args.item) == 'string' and args.item:sub(1, 5) == 'tool:'
end
local function context(env, args)
  assert(args.item ~= nil, 'name a timeline item (args.item)')
  local item
  if isTool(args) then item = env.compOf(args)
  else item = env.timelineItem(args) end
  local p, tl = env.project(), env.timeline(args)
  local projectName = assert(env.safe(p.GetName, p), 'cannot read project name')
  local timelineName = assert(env.safe(tl.GetName, tl), 'cannot read timeline name')
  -- Keep qualified compound paths distinct from their inner clip's name.
  local folder = (env.root or root) .. '/' .. clean(projectName) .. '/' .. clean(timelineName) .. '/' .. clean(args.item)
  return item, folder
end
local function names(env, item)
  return assert(env.safe(item.GetFusionCompNameList, item), 'cannot read comp names')
end
local function active(env, item)
  local list, current = names(env, item), env.safe(env.fusion.GetCurrentComp, env.fusion)
  local chosen, index
  for i, name in ipairs(list) do
    local comp = env.safe(item.GetFusionCompByIndex, item, i)
    local attrs = comp and env.safe(comp.GetAttrs, comp) or {}
    if comp and (#list == 1 or attrs.COMPB_Active == true or comp == current) then
      assert(not chosen, 'cannot unambiguously identify active comp')
      chosen, index = name, i
    end
  end
  assert(chosen, 'cannot identify active comp of item; open its active comp in Fusion first')
  return chosen, index, list
end
function M.snapshot(env, args)
  local item, folder = context(env, args)
  local name, index
  if isTool(args) then name = 'tool'
  else name, index = active(env, item) end
  local ok = os.execute('mkdir -p ' .. quote(folder))
  assert(ok == 0 or ok == true, 'cannot create snapshot folder')
  local stamp, label = os.date('%Y%m%d-%H%M%S'), clean(args.label or 'manual')
  local base, path, n = stamp .. '_' .. label, nil, 0
  repeat
    path = folder .. '/' .. base .. (n == 0 and '' or string.format('_%03d', n)) .. '.comp'
    local f = io.open(path, 'rb')
    if not f then break end
    f:close(); n = n + 1
  until false
  if isTool(args) then
    assert(env.safe(item.Save, item, path), 'snapshot export failed: ' .. path)
  else
    assert(env.safe(item.ExportFusionComp, item, path, index), 'snapshot export failed: ' .. path)
  end
  local f = assert(io.open(path, 'rb'), 'snapshot export did not create a file')
  f:close()
  local rows = files(folder)
  if not args.keep_all then
    for i = 21, #rows do assert(os.remove(folder .. '/' .. rows[i].file), 'cannot prune old snapshot') end
  end
  return {path=path, item=args.item, comp_name=name}
end
function M.list(env, args)
  local _, folder = context(env, args)
  return files(folder)
end
function M.rollback(env, args)
  local item, folder = context(env, args)
  local previous, before
  if not isTool(args) then
    local unused
    previous, unused, before = active(env, item)
  end
  local rows, wanted = files(folder), args.snapshot or 'latest'
  if wanted == 'latest' then wanted = rows[1] and rows[1].file end
  local found = false
  for _, row in ipairs(rows) do if row.file == wanted then found = true end end
  assert(found, 'snapshot not found for this item: ' .. tostring(wanted))
  if isTool(args) then
    error('rollback of tool: items is not supported yet; restore by hand: open ' .. folder .. '/' .. wanted .. ' in Fusion')
  end
  -- Resolve 21.2 (live 2026-11-28): ImportFusionComp REPLACES the active comp in place (count stays 1), so the
  -- current state is first saved as a snapshot file: a rollback can itself be rolled back.
  local saved = M.snapshot(env, {item=args.item, label='before-rollback', keep_all=true})   -- never prune the target
  local kept = 'before rollback ' .. os.date('%Y%m%d-%H%M%S')
  local exists = {}; for _, name in ipairs(before) do exists[name] = true end
  local base, n = kept, 1
  while exists[kept] do n = n + 1; kept = base .. ' ' .. n end
  -- Import can itself switch the active comp, even when it reports failure.
  local imported = env.safe(item.ImportFusionComp, item, folder .. '/' .. wanted)
  local function restore(message, renamed)
    local oldName = renamed and kept or previous
    local restored = env.safe(item.LoadFusionCompByName, item, oldName)
    local renamedBack = not renamed or env.safe(item.RenameFusionCompByName, item, kept, previous)
    if not restored or not renamedBack then
      error(message .. '; FAILED to restore previous active comp: ' .. oldName)
    end
    error(message .. '; previous active comp restored')
  end
  if not imported then restore('snapshot import failed') end
  -- Do not assume Resolve names the import after the file or preserves its name.
  local after = env.safe(item.GetFusionCompNameList, item)
  if not after then restore('cannot read comp names after import') end
  local loaded
  for _, name in ipairs(after) do
    if not exists[name] then
      if loaded then restore('cannot identify imported comp: multiple new names') end
      loaded = name
    end
  end
  if not loaded then
    -- Replaced in place: same names, same count. The imported state is now the active comp.
    if #after == #before then
      return {mode='replaced', loaded=previous, kept_snapshot=saved.path:match('([^/]+)$'), comps=after}
    end
    restore('cannot identify imported comp: no new name')
  end
  if not env.safe(item.LoadFusionCompByName, item, loaded) then restore('snapshot load failed') end
  if not env.safe(item.RenameFusionCompByName, item, previous, kept) then restore('cannot rename previous comp') end
  local final = env.safe(item.GetFusionCompNameList, item)
  if not final then restore('cannot read comp names after rollback', true) end
  return {mode='added', loaded=loaded, kept=kept, kept_snapshot=saved.path:match('([^/]+)$'), comps=final}
end
return M
