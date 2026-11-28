local f=assert(io.open(arg[1]));local text=f:read('*a');f:close()
local check=assert(loadstring('return '..text))()
local function tool(name,id,used,inputs)
 return {Name=name,GetAttrs=function() return {TOOLS_RegID=id} end,GetInputList=function() return inputs or {} end,
 GetOutputList=function() return {{GetConnectedInputs=function() return used and {{}} or {} end}} end}
end
local function input(id,connected)
 return {GetAttrs=function() return {INPS_ID=id} end,GetConnectedOutput=function() return connected and {GetTool=function() return {Name='BG'} end} end}
end
local tools={tool('Over','Merge',true,{input('Background',true),input('Foreground',false)}),
 tool('Layers','MultiMerge',true,{input('Background',false),input('Layer1.Foreground',false)}),
 tool('Loose','Transform',false),tool('MediaOut1','MediaOut',false)}
local ctx={comp={GetToolList=function() return tools end}}
local out=check(ctx)
assert(out.comp_type=='2D' and #out.orphans==0 and #out.dangling==1 and out.dangling[1]=='Loose')
assert(#out.merges2d.Over==1 and out.merges2d.Over[1]=='Foreground')
assert(#out.merges2d.Layers==2)
tools[#tools+1]=tool('Scene','Merge3D',false,{input('SceneInput1',true)})
out=check(ctx)
assert(out.comp_type=='3D' and out.merges.Scene[1]=='SceneInput1=BG' and out.orphans[1]=='Scene')
assert(#out.planes==0)
ctx.args={prefix='Over'};out=check(ctx)
assert(out.comp_type=='3D' and #out.orphans==0 and #out.dangling==0 and out.merges2d.Over[1]=='Foreground')
print('Check comp Lua checks passed')
