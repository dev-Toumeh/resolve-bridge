local snapshots = dofile(arg[1])
local root = arg[2]
local function safe(fn, ...) local ok,v = pcall(fn, ...); if ok then return v end end
local item = {list={'First', 'Active'}, active='Active', exports={}, loads={}, renames={}}
local comps={}
for _, name in ipairs(item.list) do
  local c={}; function c:GetAttrs() return {COMPB_Active=item.active==name} end
  comps[name]=c
end
function item:GetFusionCompNameList() local r={};for i,n in ipairs(self.list) do r[i]=n end;return r end
function item:GetFusionCompByIndex(i) return comps[self.list[i]] end
function item:ExportFusionComp(path, index)
  self.exports[#self.exports+1]=index
  local f=assert(io.open(path,'wb'));f:write('snapshot '..index);f:close();return true
end
function item:ImportFusionComp(path)
  self.imported=path
  if self.fail=='import' then self.active='First';return nil end
  local name='Resolve Assigned Import '..#self.list
  self.list[#self.list+1]=name;comps[name]={}
  self.newest=name
  self.active=name
  return comps[name]
end
function item:LoadFusionCompByName(name)
  self.loads[#self.loads+1]=name
  if self.fail=='load' and name==self.newest then self.active='First';return nil end
  if not comps[name] then return nil end
  self.active=name;return comps[name]
end
function item:RenameFusionCompByName(old,new)
  if self.fail=='rename' then return false end
  assert(comps[old] and not comps[new]); comps[new]=comps[old];comps[old]=nil
  for i,n in ipairs(self.list) do if n==old then self.list[i]=new end end
  if self.active==old then self.active=new end
  self.renames[#self.renames+1]={old,new};return true
end
function item:DeleteFusionCompByName() error('MUST NEVER DELETE') end
local p={GetName=function() return '../Project / عربي' end}
local tl={GetName=function() return 'Timeline / 1' end}
local env={root=root,safe=safe,project=function() return p end,timeline=function() return tl end,
 timelineItem=function() return item end,fusion={GetCurrentComp=function() return nil end}}
local args={item='Compound/Clip ?'}
local snap=snapshots.snapshot(env,{item=args.item,label='manual / unsafe?'})
assert(snap.comp_name=='Active' and item.exports[1]==2, 'must export active comp, not index 1')
assert(snap.path:match('/%.%._Project_') and not snap.path:find('/../',1,true))
assert(snap.path:match('/Timeline___1/Compound_Clip__/[0-9-]+_manual___unsafe_%.comp$'),snap.path)
local rows=snapshots.list(env,args)
assert(#rows==1 and rows[1].label=='manual___unsafe_' and rows[1].bytes==10)
local folder=snap.path:match('^(.*)/')
-- Unrelated files, nested snapshots and symlinks must never be pruned/listed.
local f=assert(io.open(folder..'/notes.comp','w'));f:write('keep');f:close()
os.execute("mkdir -p '"..folder.."/nested'")
local nested=assert(io.open(folder..'/nested/20000101-000000_manual.comp','w'));nested:write('keep');nested:close()
os.execute("ln -s '"..snap.path.."' '"..folder.."/20000101-000000_link.comp'")
for i=1,24 do
  local path=folder..string.format('/20000101-%06d_old.comp',i)
  local f=assert(io.open(path,'w'));f:write('old');f:close()
  os.execute("touch -t 2000010100"..string.format('%02d',i).." '"..path.."'")
end
local next=snapshots.snapshot(env,{item=args.item,label='second'})
rows=snapshots.list(env,args)
assert(#rows==20 and rows[1].file==next.path:match('([^/]+)$'))
assert(io.open(folder..'/notes.comp','r'))
assert(io.open(folder..'/nested/20000101-000000_manual.comp','r'))
assert(io.open(folder..'/20000101-000000_link.comp','r'))
assert(not io.open(folder..'/20000101-000001_old.comp','r'))
-- Same-second repeated requests never overwrite an existing snapshot.
local repeatSnap=snapshots.snapshot(env,{item=args.item,label='second'})
assert(next.path~=repeatSnap.path)
local result=snapshots.rollback(env,{item=args.item,snapshot='latest'})
assert(result.loaded==item.active and result.kept:match('^before rollback %d%d%d%d%d%d%d%d%-%d%d%d%d%d%d$'))
assert(item.renames[1][1]=='Active' and comps[result.kept])
assert(#result.comps==3 and item.imported==repeatSnap.path)
-- Reset active marker through the current-comp identity for the renamed comp.
env.fusion.GetCurrentComp=function() return comps[item.active] end
for _, failure in ipairs({'import','load','rename'}) do
  item.active=result.loaded;item.fail=failure
  local original, count=item.active,#item.list
  local ok,err=pcall(snapshots.rollback,env,{item=args.item,snapshot='latest'})
  assert(not ok and err:find('restored'),tostring(err))
  assert(item.active==original, failure..' changed active comp')
  assert(#item.list>=count, 'failure must retain every comp')
end
item.fail=nil
local ok=pcall(snapshots.rollback,env,{item=args.item,snapshot='../notes.comp'})
assert(not ok,'must reject paths outside this item')
env.fusion.GetCurrentComp=function() return nil end
local count=#item.exports
ok=pcall(snapshots.snapshot,env,{item=args.item})
assert(not ok and #item.exports==count,'unknown active comp must not fall back to comp 1')
env.fusion.GetCurrentComp=function() return comps[item.active] end
local explicit=snapshots.rollback(env,{item=args.item,snapshot=repeatSnap.path:match('([^/]+)$')})
assert(explicit.loaded==item.active and comps[explicit.kept])
local dots=snapshots.snapshot(env,{item='..',label='..'})
assert(dots.path:match('/_/[%d-]+__%.comp$'),dots.path)
-- Resolve 21.2 (live): ImportFusionComp replaces the active comp in place; no new name appears.
item.inplace=true
local realImport=item.ImportFusionComp
function item:ImportFusionComp(path) self.imported=path; return comps[self.active] end
local beforeCount=#item.list
local target=snapshots.list(env,args)[1].file
local inplace=snapshots.rollback(env,{item=args.item,snapshot='latest'})
assert(inplace.mode=='replaced' and #item.list==beforeCount, 'in-place import must succeed without a new comp')
assert(item.imported:sub(-#target)==target, 'latest must be resolved before the before-rollback save')
assert(inplace.kept_snapshot:find('_before-rollback',1,true), tostring(inplace.kept_snapshot))
item.ImportFusionComp=realImport
print('Snapshot Lua checks passed')
