-- Exercise the production Lua implementation without a Resolve connection.
local pack=dofile(arg[1])
local current,items,fail,serial,mutations,appends,deleted,first,last
local function item(name,track,s,e,options)
 options=options or {}; serial=serial+1
 local c={name=name,track=track,s=s,e=e,left=options.left or 100,right=10000,enabled=options.enabled~=false,
  props=options.props or {Opacity=79.39,ZoomX=1.81,Pan=7,CompositeMode=3},fades=options.fades or {FadeIn=0,FadeOut=0},fusion=options.fusion or 0}
 local m=options.noMedia and nil or {GetClipProperty=function(_,key) return ({Type=options.kind or 'Still',Frames='1000'})[key] end}
 if options.noMedia then m=nil end
 function c:GetName() return self.name end
 function c:GetStart() return self.s end
 function c:GetEnd() return self.e end
 function c:GetDuration() return self.e-self.s end
 function c:GetLeftOffset() return self.left end
 function c:GetRightOffset() return self.right end
 function c:GetSourceStartFrame() return options.sourceStart or 50 end
 function c:GetSourceEndFrame() return options.sourceEnd or 50+(e-s)-1 end
 function c:GetFusionCompCount() return self.fusion end
 local range={COMPN_GlobalStart=options.fusion and -14 or 0,COMPN_GlobalEnd=options.fusion and 85 or e-s-1,
  COMPN_RenderStart=options.fusion and -14 or 0,COMPN_RenderEnd=options.fusion and 85 or e-s-1}
 function c:GetFusionCompByIndex()
  return {GetToolList=function() return options.tools or {} end,GetAttrs=function() return range end,SetAttrs=function(_,values) for k,v in pairs(values) do range[k]=v end end}
 end
 function c:GetMediaPoolItem() return m end
 function c:GetProperty(k) return k and self.props[k] or self.props end
 function c:GetFades() return self.fades end
 function c:GetClipEnabled() return self.enabled end
 function c:SetProperty(k,v) self.props[k]=v;return true end
 function c:SetFades(v) self.fades=v;return true end
 function c:SetClipEnabled(v) self.enabled=v;return true end
 function c:SetLeftOffset(v) local delta=v-self.left;self.left=v;self.s=self.s+delta;range.COMPN_GlobalStart=range.COMPN_GlobalStart+delta;return true end
 function c:SetRightOffset(v) local delta=v-self.right;self.right=v;self.e=self.e-delta;range.COMPN_GlobalEnd=range.COMPN_GlobalEnd-delta;return true end
 function c:CopyAttributes(targets) for _,x in ipairs(targets) do x.props=self.props end;return true end
 function c:ExportFusionComp() return true end
 function c:ImportFusionComp() self.fusion=self.fusion+1;return {} end
 items[#items+1]=c;return c
end
local tl={}
function tl:GetName() return 'Timeline 1 - test' end
function tl:GetStartFrame() return 0 end
function tl:GetEndFrame() local n=1000;for _,c in ipairs(items) do n=math.max(n,c.e) end;return n end
function tl:GetTrackCount(kind) assert(kind=='video');return 2 end
function tl:GetIsTrackLocked() return false end
function tl:GetIsTrackEnabled() return self.enabled~=false end
function tl:SetTrackEnable(_,_,v) self.enabled=v;return true end
function tl:GetItemListInTrack(kind,t) assert(kind=='video');local a={};for _,c in ipairs(items) do if c.track==t then a[#a+1]=c end end;return a end
function tl:DeleteClips(list,ripple)
 assert(current==tl and ripple==false);mutations=mutations+1
 for _,c in ipairs(list) do for i=#items,1,-1 do if items[i]==c then table.remove(items,i) end end end
 return true
end
function tl:CreateCompoundClip(list,info)
 assert(current==tl); if fail=='compound' then error('compound failure') end
 local s,e=math.huge,0
 for _,c in ipairs(list) do s=math.min(s,c.s);e=math.max(e,c.e) end
 tl:DeleteClips(list,false)
 return item(info.name,1,s,e,{kind='Compound'})
end
local bin={GetName=function() return 'pack handles' end}
local root={GetSubFolderList=function() return {bin} end}
local pool={}
function pool:GetRootFolder() return root end
function pool:GetCurrentFolder() return root end
function pool:SetCurrentFolder() return true end
function pool:ImportMedia(paths) return {{GetClipProperty=function() return 'Still' end}} end
function pool:AppendToTimeline(list)
 assert(current==tl);mutations=mutations+1;appends=appends+1
 if fail=='final' and list[1].recordFrame==100 then fail=nil;return nil end
 local v=list[1];assert(v.mediaType==1)
 local duration=v.mediaPoolItem:GetClipProperty('Type')=='Compound' and v.endFrame-v.startFrame or 120
 return {item('copy',v.trackIndex,v.recordFrame,v.recordFrame+duration,{sourceStart=v.startFrame})}
end
local p={GetCurrentTimeline=function() return current end,GetMediaPool=function() return pool end,
 SetCurrentTimeline=function(_,value) current=value;return true end}
local previous={}
local env={project=function() return p end,timeline=function() return tl end,safe=function(f,...) if f then return f(...) end end,
 output='/tmp',json=function(v)
 -- canonical serializer sufficient for exact preflight comparisons in the fake
 local function encode(x) if type(x)~='table' then return tostring(x) end;local keys={};for k in pairs(x) do keys[#keys+1]=k end;table.sort(keys,function(a,b)return tostring(a)<tostring(b)end);local a={};for _,k in ipairs(keys)do a[#a+1]=tostring(k)..'='..encode(x[k])end;return '{'..table.concat(a,',')..'}' end
 return encode(v)
end}
local function reset()
 current=previous;items={};serial=0;mutations=0;appends=0;fail=nil
 item('chart',1,100,200,{fusion=1,enabled=false,left=86})
 item('paper',2,114,200,{enabled=false})
end
local function args(action,signature) return {timeline='Timeline 1 - test',start=100,['end']=200,name='section',handles=20,action=action,signature=signature,token='fake',holds={['1']={Before='/tmp/first.png',After='/tmp/last.png'},['2']={After='/tmp/paper.png'}}} end
reset()
item('loader clip',2,120,140,{fusion=1,enabled=false,tools={{GetAttrs=function() return {TOOLS_RegID='Loader',TOOLS_Name='FlagLoader'} end}}})
for _,action in ipairs({'plan','apply','prepare_hold'}) do
 local refused=pack(env,args(action))
 assert(refused.status=='refused' and mutations==0)
 assert(table.concat(refused.refused,';'):find('use MediaIn: pack re-imports the comp and Loaders come back empty: loader clip #1/FlagLoader',1,true))
end
reset()
local plan=pack(env,args('plan'));assert(plan.status=='planned' and mutations==0)
assert(plan.items[1].heldBefore==20 and plan.items[1].heldAfter==20 and plan.items[2].heldAfter==20)
assert(plan.items[1].handleSources.before=='held still')
local result=pack(env,args('apply',plan.signature))
assert(result.status=='packed' and current==previous)
assert(#items==1 and items[1].s==100 and items[1].e==200)
assert(result.compound.handleBefore==20 and result.compound.handleAfter==20)
reset();item('Mosaic Dissolve',2,90,110,{noMedia=true})
plan=pack(env,args('plan'));assert(plan.status=='refused' and mutations==0 and plan.refused[1]:find('crosses section edge'))
reset();item('Text+',2,120,150,{noMedia=true})
plan=pack(env,args('plan'));assert(plan.status=='refused' and mutations==0 and plan.refused[1]=='pack by hand: Text+')
assert(items[1].enabled==false and result.compound.innerLength==140)
reset();items[1].enabled=true
plan=pack(env,args('plan'));assert(plan.status=='refused' and mutations==0 and plan.refused[1]=='mixed on/off: pack by hand')
reset();plan=pack(env,args('plan'));items[1].props.Pan=100
local ok,why=pcall(pack,env,args('apply',plan.signature));assert(not ok and why:find('timeline changed') and mutations==0 and current==previous)
for _,failure in ipairs({'compound','final'}) do
 reset();plan=pack(env,args('plan'));fail=failure
 ok,why=pcall(pack,env,args('apply',plan.signature))
 assert(not ok and current==previous,why)
 assert(#items==2,'cleanup/rollback must retain exactly two original clips: '..#items)
 assert(items[1].s==100 and items[1].e==200 and items[1].fusion==1)
 assert(items[2].s==114 and items[2].e==200)
end
reset();items={};item('video',1,100,200,{kind='Video',sourceStart=7,sourceEnd=998})
plan=pack(env,args('plan'));assert(plan.items[1].before==0 and plan.items[1].after==0)
assert(plan.items[1].heldBefore==20 and plan.items[1].heldAfter==20)
reset();items={};item('video',1,100,200,{kind='Video',sourceStart=50,sourceEnd=149})
plan=pack(env,args('plan'));assert(plan.items[1].before==20 and plan.items[1].after==20 and plan.items[1].heldBefore==0)
reset();for _,c in ipairs(items) do c.enabled=true end
plan=pack(env,args('plan'));result=pack(env,args('apply',plan.signature));assert(items[1].enabled==true)
reset();plan=pack(env,args('plan'))
local prep=args('prepare_hold',plan.signature);prep.index=1
local scratch=pack(env,prep);assert(scratch.start>1000 and current==previous)
local clean=args('cleanup_hold');clean.scratch=scratch
pack(env,clean);assert(#items==2 and current==previous and pack(env,args('plan')).signature==plan.signature)
print('Pack section Lua checks passed')
