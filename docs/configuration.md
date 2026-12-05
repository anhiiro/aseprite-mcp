# Configuration

Everything is set through environment variables, usually in the `env` block of the client
configuration (see [getting started](getting-started.md#add-it-to-a-client)).

| Variable | Default | Meaning |
|---|---|---|
| `ASEPRITE_PATH` | autodetect | Aseprite executable. When set it is the only place looked at |
| `ASEPRITE_MCP_ROOT` | the server's working directory | Folder that relative paths resolve against |
| `ASEPRITE_MCP_SANDBOX` | off | On refuses any path outside the root, and disables `run_lua` |
| `ASEPRITE_TIMEOUT_SECONDS` | `60` | Time limit for one Aseprite run, 1 to 3600 |
| `ASEPRITE_MCP_MAX_PROCS` | CPU count, at most 4 | Aseprite processes allowed at once, 1 to 32 |
| `ASEPRITE_MCP_WORKERS` | same as `ASEPRITE_MCP_MAX_PROCS` | Aseprite processes kept running between calls, 0 to 32; 0 starts one per call |
| `ASEPRITE_MCP_ALLOW_LUA` | off | On adds the `run_lua` tool (ignored in sandbox mode) |
| `ASEPRITE_MCP_MAX_READ_PIXELS` | `65536` | Most pixels `read_pixels` returns per call, up to 16777216 |
| `ASEPRITE_MCP_MAX_SCAN_PIXELS` | `16777216` | Most pixels `check_animation` scans for overlaps, up to 2^30 |
| `ASEPRITE_MCP_MAX_BATCH_OPS` | `1000` | Most ops one `batch` call accepts, up to 100000 |
| `ASEPRITE_MCP_USER_FOLDER` | a per-user cache folder, see below | Aseprite's user folder for the server's runs |
| `ASEPRITE_MCP_FONT_DIRS` | none | Extra font folders for `draw_text`, separated like `PATH`; a folder with an Aseprite `fonts.xml` adds its pixel fonts |

## Value rules

- Flags accept `1`, `true`, `yes` or `on` and `0`, `false`, `no` or `off`, in any case. An
  empty value means the default.
- Any other value, or a number outside its range, stops the server at startup with a
  message naming the variable. `aseprite-mcp --check` shows the same message and exits with
  status 2.
- Paths accept `~`. `ASEPRITE_MCP_FONT_DIRS` is split like `PATH`: `:` on Linux and macOS,
  `;` on Windows.

## Process limits

Calls on the same file run one after another. Calls on different files run in parallel, up
to `ASEPRITE_MCP_MAX_PROCS` Aseprite processes at a time; the rest wait. Raise the timeout
for very large sprites or long batches.

Starting Aseprite is most of the cost of a call, so the server keeps up to
`ASEPRITE_MCP_WORKERS` Aseprite processes running and hands calls to them: a call takes
tens of milliseconds instead of well over a hundred. Each call still opens its files from
disk and closes them at the end, so edits made elsewhere between calls are seen. A process
is replaced after a crash, a timeout, or 500 calls. Set `ASEPRITE_MCP_WORKERS=0` to start a
fresh Aseprite for every call instead.

## Aseprite's user folder

Aseprite loads every extension in its user folder at startup, batch runs included, and
writes its log, brushes and default palette there. So that your extensions do not run on
every call and the server does not touch your editor's settings, the server gives
Aseprite a folder of its own:

- Linux: `$XDG_CACHE_HOME/aseprite-mcp/aseprite-user`, or `~/.cache/...` without it
- macOS: `~/Library/Caches/aseprite-mcp/aseprite-user`
- Windows: `%LOCALAPPDATA%\aseprite-mcp\aseprite-user`

New sprites take their palette, and runs their preferences, from this folder, which starts
with Aseprite's defaults. Aseprite also reads extensions, palettes and translations from a
`data` folder under `%APPDATA%\Aseprite` on Windows and `~/.config/aseprite` on Linux; the
server points `APPDATA` and `XDG_CONFIG_HOME` at its folder for Aseprite's runs too, so
anything you placed there is left out as well. The copies that ship with Aseprite are
still used.
The server passes the folder to Aseprite as `ASEPRITE_USER_FOLDER`, so a value you set
for your editor does not reach its runs. Set `ASEPRITE_MCP_USER_FOLDER` to use another
folder, for example your own Aseprite user folder if you want its extensions and default
palette. `aseprite-mcp --check` shows the folder in use.
