# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `compare_frames` takes `show_diff`: a text map of the changed box, one character per
  pixel (`.` unchanged, `-` erased, otherwise the new colour from a legend), so an
  animation step can be checked pixel by pixel without reading both frames.
- README banner, a short "Why" and "How it works" section, and a Code of Conduct;
  `scripts/make_brand.py` builds the banner and the social preview image.
- Homepage README and a `docs/` folder: getting started, concepts, batch, configuration,
  security, troubleshooting and fonts.
- `docs/tools.md`, the tool reference, generated from the registry by
  `scripts/gen_tool_docs.py`.
- Contributing and security policies, issue and pull request templates.
- Tests that keep the docs honest: generated reference up to date, tool names, environment
  variables and links valid.

### Changed

- The tool list a client loads is 13% smaller, 48,063 to 41,824 tokens (counted with the
  token counting API): the schemas leave out the titles pydantic generates and output
  schemas that allow any object, and the descriptions repeated across tools (`path`,
  `layer`, `blend`, the batch hint) are shorter. A unit test keeps the list under a size
  and tool-count limit.
- Calls run in Aseprite processes kept running between them instead of a new Aseprite for
  every call, which takes the time of a typical call from about 140 ms to 15-50 ms.
  `ASEPRITE_MCP_WORKERS` sets how many are kept; `0` goes back to one process per call.

### Fixed

- `batch` accepts an op that repeats the batch's own `path` instead of failing the whole
  batch; a `path` naming another file is still refused.
- Frame ranges sent with their quotes, such as `"1-4"` or `"append:3"`, are accepted;
  the parameter descriptions no longer quote their examples, which models copied.
- Extensions, palettes and translations placed by hand in Aseprite's `data` folder under
  `%APPDATA%\Aseprite` (Windows) or `~/.config/aseprite` (Linux) no longer load in the
  server's Aseprite runs either.
- Aseprite runs use a user folder of their own (`ASEPRITE_MCP_USER_FOLDER`), so the
  extensions in your Aseprite user folder no longer run on every call and the server no
  longer writes its log, brushes and palette there. New sprites take Aseprite's default
  palette and preferences instead of yours.
- `run_lua` returns NaN and infinity as `"nan"`, `"inf"` and `"-inf"` on every OS; on
  Windows NaN came back as `"-nan(ind)"`.

## [0.1.0] - 2026-11-25

The first version (date of the first commit).

### Added

- MCP server over stdio that drives a local Aseprite in batch mode: 72 tools, plus
  `run_lua` when enabled.
- Sprites, layers (groups and tilemap layers), frames, tags, cels, slices and tilemaps.
- Drawing: pixels, lines, rectangles, ellipses, polygons, flood fill, gradients, dither
  patterns, text-art, isometric boxes and text with system and Aseprite pixel fonts.
- Colour: palettes and presets, colour ramps, palette extraction and quantising, colour
  replacement and adjustment, outlines, convolution.
- Reading: pixel reads, `view_sprite` PNG previews, bounds, frame comparison, colour
  statistics, stray pixel detection.
- Animation checks and repair, tweened and oscillating cels.
- Export to images, sprite sheets and per-layer PNGs, image import, and a localhost
  preview server.
- `batch`: many edits in one Aseprite run, saved once.
- Optional sandbox, opt-in `run_lua`, atomic saves and per-file locking.
- `aseprite-mcp --check` and `--version`; settings through environment variables.
- A `pixel_art_guide` prompt and an `aseprite://palettes` resource.
- Continuous integration on Linux, macOS and Windows with Python 3.12 and 3.13.
