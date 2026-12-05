"""Stand-in for the aseprite binary, driven by params["fake"].

With --script-param it is a one-shot batch run. Without, it is a worker speaking
worker.lua's protocol: one JSON request per stdin line, one marked reply line each.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path


def _params_path(argv: list[str]) -> Path:
    for i, arg in enumerate(argv):
        if arg == "--script-param" and argv[i + 1].startswith("params="):
            return Path(argv[i + 1].removeprefix("params="))
    raise SystemExit("no params= given")


def _log(params: dict, event: str) -> None:
    if params.get("log"):
        with open(params["log"], "a", encoding="utf-8") as fh:
            fh.write(f"{event} {time.time()}\n")


DONE_MARK = "\x1easeprite-mcp-done "


class ScriptError(Exception):
    """A Lua error: a batch run exits with 1, a worker reports it and carries on."""


def handle(params: dict) -> int:
    mode = params.get("fake", "ok")
    result_path = Path(params["result_path"])

    if mode == "sleep":
        if params.get("save_tmp"):
            Path(params["save_tmp"]).write_text("partial")
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        Path(params["pid_file"]).write_text(str(child.pid))
        time.sleep(30)
        return 0
    if mode == "crash":
        print("boom: something went wrong", file=sys.stderr)
        return 3
    if mode == "noresult":
        return 0
    if mode == "fail":
        result_path.write_text(json.dumps({"ok": False, "error": "no such layer"}))
        return 0
    if mode == "numbered":
        tmp = Path(params["save_tmp"])
        for n in (1, 2):
            tmp.with_name(f"{tmp.stem}{n}{tmp.suffix}").write_text("frame")
        result_path.write_text(json.dumps({"ok": True, "results": [], "saved": True}))
        return 0
    if mode == "env":
        data = {"ok": True, "results": [], "saved": False}
        data["user_folder"] = os.environ.get("ASEPRITE_USER_FOLDER")
        result_path.write_text(json.dumps(data))
        return 0
    if mode == "pid":
        data = {"ok": True, "results": [], "saved": False, "pid": os.getpid()}
        result_path.write_text(json.dumps(data))
        return 0
    if mode == "script_error":
        raise ScriptError("main.lua:1: attempt to index a nil value")
    if mode == "no_newline":
        sys.stdout.write(params.get("text", "partial"))
        result_path.write_text(json.dumps({"ok": True, "results": [], "saved": False}))
        return 0
    if mode == "unicode":
        sys.stdout.buffer.write("pixel éè ☃ ".encode() + b"\xff\n")
        result_path.write_text(json.dumps({"ok": True, "results": [], "saved": False}))
        return 0

    _log(params, "start")
    time.sleep(params.get("delay", 0))
    saved = False
    if params.get("save_tmp") and params.get("write_save"):
        Path(params["save_tmp"]).write_text(params["write_save"])
        saved = True
    if params.get("create_meanwhile"):
        Path(params["create_meanwhile"]).write_text("theirs")
    for name in params.get("write_files", []):
        Path(name).write_text(params.get("file_text", "new"))
    result_path.write_text(json.dumps({"ok": True, "results": [], "saved": saved}))
    _log(params, "end")
    return 0


def worker() -> int:
    for line in sys.stdin:
        req = json.loads(line)
        params = json.loads(Path(req["params"]).read_text(encoding="utf-8"))
        error = None
        try:
            code = handle(params)
        except ScriptError as e:
            error, code = str(e), 0
        if code != 0:
            sys.stdout.flush()
            sys.stderr.flush()
            return code
        sys.stdout.write(
            DONE_MARK
            + req["token"]
            + " "
            + json.dumps({"ok": error is None, "error": error})
            + "\n"
        )
        sys.stdout.flush()
    return 0


def main() -> int:
    if "--script-param" not in sys.argv:
        return worker()
    params = json.loads(_params_path(sys.argv).read_text(encoding="utf-8"))
    try:
        return handle(params)
    except ScriptError as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
