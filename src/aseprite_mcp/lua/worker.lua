-- Long-lived runner: aseprite --batch --script worker.lua, fed one request per stdin line.
-- A request is JSON {token, script, params}: run `script` as if Aseprite had been started
-- with --script-param params=<params> --script <script>, then answer with one line
-- DONE_MARK .. token .. " " .. JSON {error}. Anything the script prints comes before it.
--
-- Each request runs in a fresh global table, so nothing a script defines survives into
-- the next one, and every sprite is closed afterwards, so the next request opens files
-- from disk again.

local DONE_MARK = "\30aseprite-mcp-done "
local real_app = app
local real_loadfile = loadfile

local function close_sprites()
  local open = {}
  for _, spr in ipairs(real_app.sprites) do
    open[#open + 1] = spr
  end
  for _, spr in ipairs(open) do
    pcall(function() spr:close() end)
  end
end

local function run(req)
  local env = setmetatable({}, { __index = _G })
  -- app.params is read-only; scripts see this table's params instead, and everything
  -- else goes to the real app, writes included.
  env.app = setmetatable({ params = { params = req.params } }, {
    __index = function(_, key) return real_app[key] end,
    __newindex = function(_, key, value) real_app[key] = value end,
  })
  env._G = env
  env.dofile = function(path)
    local chunk = assert(real_loadfile(path, "t", env))
    return chunk()
  end
  local chunk, err = real_loadfile(req.script, "t", env)
  if not chunk then
    return err
  end
  local ok, res = xpcall(chunk, debug.traceback)
  if not ok then
    return tostring(res)
  end
  return nil
end

while true do
  local line = io.read("l")
  if line == nil then
    break
  end
  local req = json.decode(line)
  local token = tostring(req.token)
  local ok, err = pcall(run, { script = tostring(req.script), params = tostring(req.params) })
  if not ok then
    err = tostring(err)
  end
  close_sprites()
  -- ok is always there: json.encode writes a table with no keys as [] instead of {}.
  io.write(DONE_MARK, token, " ", json.encode({ ok = err == nil, error = err }), "\n")
  io.flush()
end
