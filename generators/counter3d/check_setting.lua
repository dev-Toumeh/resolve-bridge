-- Parse a .setting like the bridge does and compile every expression: luajit check_setting.lua <file>
local f = assert(io.open(arg[1], "rb")); local text = f:read("*a"); f:close()
local env = setmetatable({ ordered = function() return function(t) return t end end }, { __index = function(_, k)
  return function(t) if type(t) == "table" then t.__ctor = k end; return t end end })
local chunk = assert(loadstring("return " .. text))
setfenv(chunk, env)
local t = chunk()
local n, bad = 0, 0
local function walk(x)
  for k, v in pairs(x) do
    if type(v) == "table" then walk(v)
    elseif k == "Expression" then
      n = n + 1
      local src = v:sub(1,1) == ":" and v:sub(2) or ("return " .. v)
      local ok, err = loadstring(src)
      if not ok then bad = bad + 1; print("BAD:", err, v:sub(1, 200)) end
    end
  end
end
walk(t)
print("expressions", n, "bad", bad)
