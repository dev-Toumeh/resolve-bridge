-- Actual production dispatch, with no Resolve connection.
local answer, current, loaded, exported, frame
local c={}
function c:GetAttrs() return {COMPS_Name='Inner.png'} end
function c:StartUndo() end
function c:EndUndo() end
function c:Lock() end
function c:Unlock() end
function c:Save(path) exported=path;return true end
local input={GetAttrs=function() return {INPS_ID='Size',INPS_DataType='Number'} end,
 GetKeyFrames=function() return {[12]={4},[0]={0}} end,GetInput=function() error('must not read values') end}
local tool={GetAttrs=function() return {TOOLS_Name='S1_Size',TOOLS_RegID='Transform'} end,GetInputList=function() return {input} end}
function c:GetToolList() return {tool} end
local inner={GetName=function() return 'Inner.png' end,GetStart=function() return 30 end,
 GetLeftOffset=function() return 5 end,GetDuration=function() return 80 end,
 GetFusionCompByIndex=function() return c end,ExportFusionComp=function(_,path) exported=path;return true end}
local inside={GetTrackCount=function() return 1 end,GetItemListInTrack=function() return {inner} end,GetStartFrame=function() return 0 end}
local compound={GetName=function() return 'Compound' end,GetStart=function() return 1100 end,GetLeftOffset=function() return 20 end,
 GetMediaPoolItem=function() return {GetTimeline=function() return inside end} end}
local parent={GetName=function() return 'Main' end,GetTrackCount=function() return 1 end,GetItemListInTrack=function() return {compound} end,
 GetStartFrame=function() return 1000 end,GetSetting=function() return '24' end,GetCurrentTimecode=function() return '00:00:00:00' end,
 ExportFrame=function(_,offset) frame=offset;return {success=true} end}
local second={GetName=function() return 'Second' end}
current=parent
local p={GetCurrentTimeline=function() return current end,GetTimelineCount=function() return 2 end,
 GetTimelineByIndex=function(_,i) return ({parent,second})[i] end,SetCurrentTimeline=function(_,tl) current=tl;return true end}
fusion={GetCompList=function() return loaded or {} end,SetData=function(_,_,v) answer=v end}
resolve={GetProjectManager=function() return {GetCurrentProject=function() return p end} end,GetCurrentPage=function() return 'edit' end}
local function run(op,args,ok)
 CLAUDE_BRIDGE_CALL={id=1,op=op,args=args};dofile(arg[1])
 assert(answer:find('"ok":'..tostring(ok~=false),1,true),answer)
 return answer
end
local switched=run('timeline_use',{name='Second'})
assert(switched:find('"previous":"Main"',1,true) and switched:find('"current":"Second"',1,true))
run('timeline_use',{name='Missing'},false);assert(current==second)
run('timeline_use',{name='Main'})
for _,name in ipairs({'Inner.png','Compound/Inner.png'}) do
 assert(run('fusion_tools',{item=name}):find('S1_Size',1,true))
 assert(run('fusion_run',{item=name,run=function(ctx) assert(ctx.comp==c and ctx.item==inner);return {sample=42} end}):find('"sample":42',1,true))
 run('fusion_export',{item=name,name='test'});assert(exported:find('export_test.comp',1,true))
 run('still',{item=name,frame=10});assert(frame==115,frame) -- 1100-20+30+10-5 -1000
end
local keys=run('keys',{item='Inner.png',prefix='S1_'})
assert(keys:find('"keys":[[0,0],[12,4]]',1,true),keys)
assert(run('keys',{item='Inner.png',prefix='Other'}):find('"inputs":[]',1,true))
local sizeKeys=input.GetKeyFrames
input.GetKeyFrames=nil
local spline={GetKeyFrames=function() return {[3]={2},[9]={8}} end}
input.GetConnectedOutput=function() return {GetTool=function() return spline end} end
assert(run('keys',{item='Inner.png',prefix='S1_'}):find('"keys":[[3,2],[9,8]]',1,true))
input.GetConnectedOutput=nil
input.GetKeyFrames=function() return {[7]={{0.25,0.75}}} end
assert(run('keys',{item='Inner.png',prefix='S1_'}):find('"keys":[[7,[0.25,0.75]]]',1,true))
local many={};for i=1,2100 do many[i]={i} end
input.GetKeyFrames=function() return many end
assert(run('keys',{item='Inner.png',prefix='S1_'}):find('"truncated":true',1,true))
c.Paste=function() end
c.FindTool=function() return nil end
local empty=run('fusion_paste',{item='Inner.png',settings='{Tools={Missing=Background{}}}'},false)
assert(empty:find('another clip on a higher track may own the Fusion page',1,true),empty)
-- Range overlap excludes touching endpoints; brief rows contain only five fields.
inner.GetEnd=function() return 110 end
parent.GetItemListInTrack=function() return {inner} end
local brief=run('clips',{start=30,['end']=110,brief=true})
assert(brief:find('"count":1',1,true) and brief:find('"track":1',1,true),brief)
for _,field in ipairs({'sourceStart','index','duration','enabled','file','media'}) do
 assert(not brief:find('"'..field..'":',1,true),brief)
end
assert(run('clips',{start=110}):find('"count":0',1,true))
assert(run('clips',{['end']=30}):find('"count":0',1,true))
run('clips',{start=10,['end']=10},false)
-- Actual Studio compound behavior: no timeline object and no named loaded comp.
parent.GetItemListInTrack=function() return {compound} end
compound.GetMediaPoolItem=function() return {
 GetTimeline=function() return nil end,
 GetClipProperty=function(_,key) if key=='Type' then return 'Compound' end end} end
for _,name in ipairs({'Compound/Inner.png','Inner.png'}) do
 for _,op in ipairs({'fusion_tools','keys','fusion_export','fusion_run','still'}) do
  local failure=run(op,{item=name,frame=0,run=function() error('unreachable') end},false)
  assert(failure:find('GetTimeline() returned nil',1,true),failure)
 end
end
-- Loaded fallback is allowed only when unique, and qualified names cannot guess ownership.
parent.GetItemListInTrack=function() return {} end
loaded={c,c};run('fusion_tools',{item='Inner.png'}) -- duplicate references count once
loaded={c,{GetAttrs=c.GetAttrs}}
assert(run('fusion_tools',{item='Inner.png'},false):find('ambiguous loaded comps',1,true))
loaded={c};run('fusion_export',{item='Inner.png',name='loaded'});assert(exported:find('export_loaded.comp',1,true))
run('fusion_tools',{item='Compound/Inner.png'},false)
run('still',{item='Inner.png',frame=0},false)
print('Skills fixes Lua checks passed')
