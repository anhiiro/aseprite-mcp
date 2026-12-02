# Security audit ledger

Internal record of what was audited and fixed. Re-audit an area only when its git hash differs from the one below (`git rev-parse HEAD:<path>`).
Audit 1: 2026-12-02, commit 5495bbf (master, clean). Mode: focused manual audit + local probes (no Aseprite process, no network). Result: **0 confirmed vulnerabilities, 0 code changes**.

**How to reuse:** before a new audit run `git rev-parse HEAD:<path>` for each row. Same hash = skip, the row stays valid. Different hash = re-audit only that area (`git diff 5495bbf -- <path>`). New tool that takes a path/folder/font/image param = new row, check it goes through `resolve_path`.

| Area (path @ hash at audit 1) | Checked | Result |
|---|---|---|
| paths.py `6138784afebc` | sandbox: `..`, symlink file, symlink dir, abs path, `~`, NUL byte, `sub/../..` (probe) | held, all refused |
| config.py `a99116a4031a` | env parsing, bounds on every numeric setting, ASEPRITE_PATH no fall-through | ok |
| runner.py `5af84d6e3fe9` | argv list (no shell), temp dir 0700, atomic replace, tmp-name cleanup prefix has random token, kill tree, per-file locks | ok |
| ops.py `04efeacd61df` | op name -> lua file mapping from fixed dir, params via JSON file not argv | ok |
| preview.py `a9388ad4e8fc` | 16 request probes: no/bad token, `..`, %2e%2e, %2f, double-encoding, symlink file/dir, dotfile, .txt, backslash, `//abs`, bad Host, HTTP/1.0 no Host, query string | all 404/403 as documented; `%00` only drops the connection (harmless) |
| tools/ `421f05ca2a00` | every path/folder/image/font param goes through `resolve_path` (sandbox); export names from `safe_stem`; import_image size/bomb limits; start_preview resolves dir | ok |
| tools/misc.py run_lua (inside tools/) | registered only if ALLOW_LUA and not sandbox, re-checked per call, script size cap | ok, documented as out of scope when enabled |
| lua/ `c370fa4a0170` | file-writing ops only use temp dir + fixed/numeric names; `load` only for own op files and run_lua | ok |
| fonts.py `ee223bb524a7` | font-by-path goes through `resolve_path` + extension check; dir scan does not follow symlinked dirs | ok |
| filenames.py `3afee7f6ca35` | Windows reserved names, forbidden chars, length | ok |
| cli.py `1b560290fa7d` / server.py `b54c0c7ee9d1` | transport is stdio only (`mcp.run()`), no HTTP/SSE listener, so MCP DNS-rebinding advisories do not apply | ok |
| pyproject.toml `2fb7103cece4` | deps mcp>=1.10, pillow>=10.1 (raised to >=10.3), pydantic>=2.6; Pillow ImageCms/ImageMath (older CVEs) not used by code | no action; floor bump to pillow>=10.3 is optional hardening only |
| .github/workflows/ci.yml `9c33bd9f07c8` | `permissions: contents: read`, no secrets, no pull_request_target; actions pinned by tag not SHA | informational only, not changed |
| git history | grep for keys/tokens/private keys in all commits | none |

Tests: `pytest -m "not aseprite"` 399 passed at audit time.

**Known accepted / out of scope:** sandbox is path-based, not an OS sandbox (symlink TOCTOU needs a local attacker); run_lua is arbitrary Lua by design; FreeType/Pillow parsing of untrusted fonts/images is delegated to those libraries; Aseprite binary itself is trusted.

**Not done:** real-Aseprite (`-m aseprite`) runs, pip-audit (no network checked), SHA-pinning GitHub Actions.

## Changes made after audit 1

- pillow floor raised to >=10.3 (pyproject.toml).
- Hashes of pyproject.toml and ci.yml in the table are from after these changes.
- CI actions pinned by commit SHA (ci.yml).
- pip-audit: only pip itself (tooling env) flagged, no project dependency findings.
- Full suite incl. real Aseprite 1.3.18.3: 1048 passed.
