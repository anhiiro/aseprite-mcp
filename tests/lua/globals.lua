-- Test helper: counts its own runs in a global and in a global set by a dofile'd chunk.
-- In a fresh Aseprite, or a worker that keeps nothing between calls, both are 1.

local fh = assert(io.open(app.params.params, "rb"))
local P = json.decode(fh:read("a"))
fh:close()
dofile(P.lua_dir .. "/prelude.lua")

RUNS = (RUNS or 0) + 1
PRELUDE_RUNS = (rawget(_G, "PRELUDE_RUNS") or 0) + 1
rawset(_G, "PRELUDE_RUNS", PRELUDE_RUNS)

local out = assert(io.open(P.result_path, "wb"))
out:write(json.encode({ ok = true, saved = false, runs = RUNS, prelude_runs = PRELUDE_RUNS }))
out:close()
