-- Execute the real delete dispatcher against an offline graph.
local answer, comp
fusion = { GetCurrentComp = function() return comp end, SetData = function(_, _, v) answer = v end }
resolve = {}
local function graph()
  comp = { tools = {}, started = 0, ended = 0 }
  function comp:GetToolList() return self.tools end
  function comp:FindTool(name)
    for _, t in ipairs(self.tools) do if t.name == name then return t end end
  end
  function comp:StartUndo(label) self.started = self.started + 1; self.label = label end
  function comp:EndUndo(ok) self.ended = self.ended + 1; assert(ok) end
  local function tool(name, id, parent)
    local t = { name = name, inputs = {}, parent = parent }
    function t:GetAttrs()
      assert(not self.dead, 'read deleted tool')
      return { TOOLS_Name = name, TOOLS_RegID = id or 'Transform', TOOLH_GroupParent = parent }
    end
    function t:GetInput() error('unsafe GetInput') end
    function t:GetInputList() return self.inputs end
    function t:FindMainInput() return self.inputs[1] end
    t.output = { GetTool = function() assert(not t.dead); return t end,
                 GetAttrs = function() return { OUTS_ID = 'Output' } end }
    function t:Delete()
      assert(not self.dead)
      -- Group deletion also destroys children.
      for i = #comp.tools, 1, -1 do
        local x = comp.tools[i]
        if x == self or x.parent == self then
          x.dead = true
          table.remove(comp.tools, i)
        end
      end
      for _, x in ipairs(comp.tools) do
        for _, input in ipairs(x.inputs) do
          if input.output and input.output.GetTool == self.output.GetTool then input.output = nil end
        end
      end
      if self.ondelete then self.ondelete() end
    end
    comp.tools[#comp.tools + 1] = t
    return t
  end
  local function connect(t, source)
    local input = { output = source and source.output }
    function input:GetConnectedOutput() return self.output end
    function input:GetAttrs() return { INPS_ID = 'Input', INPS_DataType = 'Image' } end
    function input:ConnectTo(output) self.output = output end
    t.inputs[#t.inputs + 1] = input
    return input
  end
  return tool, connect
end
local function run(names, bridge, expected)
  CLAUDE_BRIDGE_CALL = { id = 1, op = 'fusion_delete', args = { names = names, bridge = bridge, label = 'test delete' } }
  dofile(arg[1])
  assert(answer:find('"ok":' .. tostring(expected ~= false), 1, true), answer)
  assert(comp.started == comp.ended)
  return answer
end
for _, bridge in ipairs({false, true}) do
  local tool, connect = graph()
  local source = tool('Source')
  local a, b, out = tool('A'), tool('B'), tool('MediaOut1', 'MediaOut')
  connect(a, source); connect(b, a)
  local consumer = connect(out, b)
  local existing = tool('ExistingEmpty', 'Merge')
  a.ondelete = function()
    local stray = tool('Merge1', 'Merge')
    consumer.output = stray.output -- simulate Fusion's unwanted insertion
    stray.ondelete = function() tool('Merge3D1', 'Merge3D') end
    local connected = tool('ConnectedNew', 'Merge')
    connect(connected, source)
    tool('OtherNew', 'Blur')
  end
  local result = run({'A', 'B'}, bridge)
  assert(comp.started == 1 and comp.label == 'test delete')
  assert(a.dead and b.dead)
  assert(comp:FindTool('Merge1') == nil and comp:FindTool('Merge3D1') == nil)
  assert(comp:FindTool('ExistingEmpty') == existing)
  assert(comp:FindTool('ConnectedNew') and comp:FindTool('OtherNew'))
  assert(consumer.output == (bridge and source.output or nil))
  assert(result:find('"removed_strays":["Merge1","Merge3D1"]', 1, true), result)
  assert(result:find('"deleted":["A","B"]', 1, true), result)
  assert(result:find('"from":"Source"', 1, true), result)
  if bridge then assert(not result:find('"to":"MediaOut1"', 1, true), result)
  else assert(result:find('"to":"MediaOut1"', 1, true), result) end
end
-- Group children with outside consumers must be captured before group deletion.
do
  local tool, connect = graph()
  local source, group = tool('Source'), tool('Group', 'GroupOperator')
  local inner = tool('Inner', 'Transform', group)
  local out = tool('Out')
  connect(inner, source)
  local consumer = connect(out, inner)
  local result = run({'Group', 'Inner'}, true)
  assert(group.dead and inner.dead and consumer.output == source.output)
  assert(result:find('"deleted":["Group","Inner"]', 1, true), result)
end
-- Missing names fail before any mutation/undo; cyclic upstream cannot bridge.
do
  local tool, connect = graph()
  local a, b, out = tool('A'), tool('B'), tool('Out')
  connect(a, b); connect(b, a)
  local consumer = connect(out, a)
  run({'A', 'Missing'}, false, false)
  assert(comp.started == 0 and not a.dead)
  run({'A', 'B'}, true)
  assert(consumer.output == nil)
end
-- Explicit primary input wins; two connections without a primary are ambiguous.
for _, hasPrimary in ipairs({false, true}) do
  local tool, connect = graph()
  local primary, secondary = tool('Primary'), tool('Secondary')
  local merge, out = tool('Target', 'Merge'), tool('Out')
  connect(merge, primary); connect(merge, secondary)
  if not hasPrimary then merge.FindMainInput = function() return nil end end
  local consumer = connect(out, merge)
  run({'Target'}, true)
  assert(consumer.output == (hasPrimary and primary.output or nil))
end
print('Delete Lua checks passed')
