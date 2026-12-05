import asyncio
import json
import os
import secrets
import signal
import stat
import subprocess
import sys
import tempfile
import time
import weakref
from collections.abc import Collection, Sequence
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Settings
from .errors import AsepriteError, ToolError

LUA_DIR = Path(__file__).parent / "lua"
WORKER_SCRIPT = LUA_DIR / "worker.lua"
STDERR_TAIL = 2048
# A worker is replaced after this many calls, so a slow leak inside Aseprite stays small.
WORKER_CALLS = 500
# worker.lua ends each reply with this mark, the request's token and a JSON object.
DONE_MARK = b"\x1easeprite-mcp-done "
# Longest stdout line a worker may print; output a script prints goes through it too.
STREAM_LIMIT = 16 * 1024 * 1024
# Seconds a worker gets to exit on its own once its stdin is closed.
WORKER_EXIT_GRACE = 2.0


@dataclass
class RunResult:
    data: dict[str, Any]
    stdout: str
    stderr: str
    elapsed: float


class _LoopState:
    """Locks, semaphores and idle workers for one event loop."""

    def __init__(self) -> None:
        self.semaphores: dict[int, asyncio.Semaphore] = {}
        self.file_locks: dict[str, asyncio.Lock] = {}
        # Idle workers by (executable, user folder): workers started for other settings
        # are not handed out.
        self.idle: dict[tuple[str, str], list[_Worker]] = {}

    def idle_workers(self) -> list["_Worker"]:
        return [worker for workers in self.idle.values() for worker in workers]


_states: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _LoopState] = (
    weakref.WeakKeyDictionary()
)


def _state() -> _LoopState:
    loop = asyncio.get_running_loop()
    state = _states.get(loop)
    if state is None:
        state = _states[loop] = _LoopState()
    return state


def lock_key(path: Path) -> str:
    key = os.path.normcase(str(path.resolve()))
    # macOS file systems are case-insensitive by default; normcase leaves case there.
    return key.casefold() if sys.platform == "darwin" else key


def _tail(text: str) -> str:
    return text[-STDERR_TAIL:].strip()


def temp_sibling(path: Path) -> Path:
    token = secrets.token_hex(4)
    return path.with_name(f".{path.stem}.{token}.tmp{path.suffix}")


def check_writable(path: Path) -> None:
    if path.exists() and not os.access(path, os.W_OK):
        raise ToolError(f"{path} is read-only; make it writable first (nothing was changed)")


def replace_file(tmp: Path, final: Path) -> None:
    # The new file takes the place of the old one rather than overwriting it, so it
    # gets the old file's permission bits here; hard links to the old file are broken.
    if sys.platform != "win32":
        try:
            os.chmod(tmp, stat.S_IMODE(final.stat().st_mode))
        except OSError:
            pass
    try:
        os.replace(tmp, final)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        reason = e.strerror or "the file could not be replaced"
        raise ToolError(f"Could not write {final}: {reason}") from None


def _exists(final: Path) -> ToolError:
    return ToolError(f"{final} already exists; pass overwrite=true to replace it")


def remove_temp_files(tmp: Path) -> None:
    # Saving a multi-frame sprite to a single-image format makes Aseprite write
    # numbered siblings (.x.token.tmp1.png, ...) next to the requested name.
    prefix = tmp.name.removesuffix(tmp.suffix)
    try:
        entries = list(os.scandir(tmp.parent))
    except OSError:
        return
    for entry in entries:
        if entry.name.startswith(prefix) and entry.is_file(follow_symlinks=False):
            Path(entry.path).unlink(missing_ok=True)


def _taskkill() -> str:
    # By full path so a taskkill.exe in the working directory or on PATH is not picked up.
    system_root = os.environ.get("SystemRoot")
    if system_root:
        path = Path(system_root) / "System32" / "taskkill.exe"
        if path.is_file():
            return str(path)
    return "taskkill"


async def _kill_tree(proc: asyncio.subprocess.Process) -> None:
    if sys.platform == "win32":
        try:
            killer = await asyncio.create_subprocess_exec(
                _taskkill(),
                "/F",
                "/T",
                "/PID",
                str(proc.pid),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            await killer.wait()
        except OSError:
            # Without taskkill only the child itself is killed below.
            pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            # macOS can answer EPERM for a group whose leader already exited; the
            # child itself is still killed below.
            pass
    try:
        proc.kill()
    except ProcessLookupError:
        pass
    await proc.wait()


def _spawn_options() -> dict[str, Any]:
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


def _child_env(settings: Settings, platform: str = sys.platform) -> dict[str, str] | None:
    # Aseprite runs every extension in its user folder at startup, batch mode included,
    # and writes its log, brushes and default palette there. A folder of our own keeps
    # the user's extensions out of our runs and our runs out of their settings.
    # It also loads extensions, palettes and strings from a data/ folder that only
    # follows the user folder on macOS: %APPDATA%\Aseprite\data on Windows and
    # $XDG_CONFIG_HOME/aseprite/data on Linux, so those variables point at ours too.
    if settings.user_folder is None:
        return None
    try:
        settings.user_folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise AsepriteError(
            f"Could not create the Aseprite user folder {settings.user_folder}: "
            f"{e.strerror or e}. Set ASEPRITE_MCP_USER_FOLDER to a writable folder."
        ) from None
    folder = str(settings.user_folder)
    env = {**os.environ, "ASEPRITE_USER_FOLDER": folder}
    if platform == "win32":
        env["APPDATA"] = folder
    elif platform != "darwin":
        env["XDG_CONFIG_HOME"] = folder
    return env


async def _execute(
    argv: list[str], timeout: float, env: dict[str, str] | None = None
) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        **_spawn_options(),
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        await asyncio.shield(_kill_tree(proc))
        raise _timed_out(timeout) from None
    except BaseException:
        await asyncio.shield(_kill_tree(proc))
        raise
    return (
        proc.returncode if proc.returncode is not None else -1,
        out.decode("utf-8", errors="replace"),
        err.decode("utf-8", errors="replace"),
    )


def _timed_out(timeout: float) -> AsepriteError:
    return AsepriteError(
        f"Aseprite timed out after {timeout:g}s and was killed. "
        "Raise ASEPRITE_TIMEOUT_SECONDS if the operation needs longer."
    )


class _Worker:
    """One `aseprite --batch` running worker.lua, taking one script at a time on stdin.

    Starting Aseprite is most of the cost of a call, so a worker stays up between calls.
    worker.lua runs each script in a fresh global table and closes every sprite after
    it, so a call sees nothing of the one before.
    """

    def __init__(self, proc: asyncio.subprocess.Process) -> None:
        self.proc = proc
        self.calls = 0
        self._stderr = bytearray()
        self._drain = asyncio.ensure_future(self._read_stderr())

    @classmethod
    async def start(cls, settings: Settings) -> "_Worker":
        assert settings.aseprite is not None
        proc = await asyncio.create_subprocess_exec(
            settings.aseprite,
            "--batch",
            "--script",
            str(WORKER_SCRIPT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_child_env(settings),
            limit=STREAM_LIMIT,
            **_spawn_options(),
        )
        return cls(proc)

    @property
    def alive(self) -> bool:
        return self.proc.returncode is None

    async def _read_stderr(self) -> None:
        # Read all the time, so a chatty Aseprite never blocks on a full pipe.
        assert self.proc.stderr is not None
        while chunk := await self.proc.stderr.read(65536):
            self._stderr += chunk
            del self._stderr[:-STDERR_TAIL]

    def _stderr_text(self) -> str:
        # Best effort: stderr is a separate pipe, so the last bytes of the previous call
        # can still arrive after its reply and show up here.
        return self._stderr.decode("utf-8", errors="replace")

    async def _readline(self) -> bytes:
        assert self.proc.stdout is not None
        try:
            return await self.proc.stdout.readline()
        except ValueError:
            # The caller kills the worker: the rest of that line is still in the pipe.
            raise AsepriteError(
                f"Aseprite printed a line longer than {STREAM_LIMIT // (1024 * 1024)} MiB; "
                "print less, or add newlines"
            ) from None

    async def run(self, script: Path, params_path: Path) -> tuple[int, str, str]:
        """Run one script; returns (code, stdout, stderr) the way a one-shot run would."""
        assert self.proc.stdin is not None and self.proc.stdout is not None
        token = secrets.token_hex(8)
        request = {"token": token, "script": str(script), "params": str(params_path)}
        self._stderr.clear()
        self.calls += 1
        out = bytearray()
        try:
            self.proc.stdin.write(json.dumps(request).encode() + b"\n")
            await self.proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass  # It already exited; the read below finds the end of its output.
        mark = DONE_MARK + token.encode() + b" "
        while line := await self._readline():
            # Output the script left without a newline shares a line with the reply.
            at = line.find(mark)
            if at >= 0:
                out += line[:at]
                reply = json.loads(line[at + len(mark) :])
                error = reply.get("error") if isinstance(reply, dict) else None
                if error:
                    # A Lua error, which ends a one-shot run with exit code 1.
                    return 1, out.decode("utf-8", errors="replace"), str(error)
                return 0, out.decode("utf-8", errors="replace"), self._stderr_text()
            out += line
        # The output ended without a reply: Aseprite exited in the middle of the call.
        code = await self.proc.wait()
        try:
            await asyncio.wait_for(asyncio.shield(self._drain), WORKER_EXIT_GRACE)
        except TimeoutError:
            pass
        return code, out.decode("utf-8", errors="replace"), self._stderr_text()

    async def kill(self) -> None:
        await _kill_tree(self.proc)
        self._drain.cancel()

    async def close(self) -> None:
        """Let the worker leave its loop and exit; kill it if it does not."""
        if self.alive and self.proc.stdin is not None:
            self.proc.stdin.close()
            try:
                await asyncio.wait_for(self.proc.wait(), WORKER_EXIT_GRACE)
            except TimeoutError:
                pass
        await self.kill()


async def _run_in_worker(
    settings: Settings, script: Path, params_path: Path
) -> tuple[int, str, str]:
    assert settings.aseprite is not None
    idle = _state().idle.setdefault((settings.aseprite, str(settings.user_folder)), [])
    worker = None
    while idle and worker is None:
        candidate = idle.pop()
        if candidate.alive:
            worker = candidate
        else:
            await candidate.kill()
    if worker is None:
        worker = await _Worker.start(settings)
    finished = keep = False
    try:
        result = await asyncio.wait_for(worker.run(script, params_path), settings.timeout)
        finished = worker.alive
        keep = finished and worker.calls < WORKER_CALLS and len(idle) < settings.workers
        return result
    except TimeoutError:
        raise _timed_out(settings.timeout) from None
    finally:
        if keep:
            idle.append(worker)
        elif finished and worker.calls >= WORKER_CALLS:
            # Used up but between calls: let it exit on its own.
            await asyncio.shield(worker.close())
        else:
            # Timed out, cancelled, crashed or not needed: nothing in it is worth waiting for.
            await asyncio.shield(worker.kill())


async def close_workers() -> None:
    """Stop the idle workers of the running event loop, e.g. when the server shuts down."""
    state = _state()
    workers = state.idle_workers()
    state.idle.clear()
    await asyncio.gather(*(worker.close() for worker in workers))


def _read_result(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


async def run_script(
    script: Path,
    params: dict[str, Any],
    *,
    settings: Settings,
    lock_paths: Sequence[Path] = (),
    open_file: Path | None = None,
    save_to: Path | None = None,
    writes: Sequence[tuple[Path, Path]] = (),
    keep_existing: Collection[Path] = (),
) -> RunResult:
    """Run a script under the file locks; `save_to` and `writes` are replaced only on success.

    `writes` are (temporary, final) pairs the script writes besides the sprite. Every
    file is put in place before the locks are released; a final path listed in
    `keep_existing` that exists by then is refused instead of replaced.
    """
    if settings.aseprite is None:
        raise AsepriteError(
            "Aseprite was not found. Install Aseprite (https://www.aseprite.org) and set "
            "ASEPRITE_PATH to the executable, or put it on PATH."
        )

    state = _state()
    semaphore = state.semaphores.setdefault(
        settings.max_procs, asyncio.Semaphore(settings.max_procs)
    )
    keys = sorted({lock_key(p) for p in [*lock_paths, *(final for _, final in writes)]})
    keep = set(keep_existing)

    async with AsyncExitStack() as stack:
        for key in keys:
            await stack.enter_async_context(state.file_locks.setdefault(key, asyncio.Lock()))
        await stack.enter_async_context(semaphore)
        if save_to is not None:
            check_writable(save_to)
        for _, final in writes:
            check_writable(final)
            if final in keep and final.exists():
                raise _exists(final)
        return await _run_locked(script, params, settings, open_file, save_to, writes, keep)


async def _run_locked(
    script: Path,
    params: dict[str, Any],
    settings: Settings,
    open_file: Path | None,
    save_to: Path | None,
    writes: Sequence[tuple[Path, Path]],
    keep_existing: set[Path],
) -> RunResult:
    save_tmp = temp_sibling(save_to) if save_to is not None else None
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="aseprite-mcp-") as tmp:
            result_path = Path(tmp) / "result.json"
            params_path = Path(tmp) / "params.json"
            payload = {**params, "result_path": str(result_path), "lua_dir": str(LUA_DIR)}
            if save_tmp is not None:
                payload["save_tmp"] = str(save_tmp)
            if open_file is not None:
                # Opened from Lua: on the command line, walk_1.png would load
                # walk_2.png and the rest of the numbered sequence as frames.
                payload["open_file"] = str(open_file)
            params_path.write_text(json.dumps(payload), encoding="utf-8")

            argv = [
                settings.aseprite,
                "--batch",
                "--script-param",
                f"params={params_path}",
                "--script",
                str(script),
            ]
            if settings.workers > 0:
                code, stdout, stderr = await _run_in_worker(settings, script, params_path)
            else:
                code, stdout, stderr = await _execute(argv, settings.timeout, _child_env(settings))
            data = _read_result(result_path)

        if data is None:
            detail = _tail(stderr) or _tail(stdout) or "no output"
            if code != 0:
                raise AsepriteError(f"Aseprite exited with code {code}: {detail}")
            raise AsepriteError(f"Aseprite finished without writing a result: {detail}")
        # The script writes ok:true only after every op and the save are done, so a
        # non-zero exit after that (Aseprite failing on shutdown) does not undo the run.
        if not data.get("ok", False):
            raise AsepriteError(
                str(data.get("error") or _tail(stderr) or "Aseprite reported failure")
            )

        saved = save_to is not None and save_tmp is not None and data.get("saved")
        if saved and not save_tmp.exists():
            raise AsepriteError(f"Aseprite reported a save but {save_tmp.name} is missing")
        # Everything is checked before the first file is replaced, so a missing
        # output leaves the sprite and the other outputs as they were.
        for tmp, final in writes:
            if not tmp.is_file():
                raise AsepriteError(f"Aseprite could not write {final}")
            if final in keep_existing and final.exists():
                raise _exists(final)
        # Outputs go first: they are rendered again on every run, so if one cannot be
        # replaced the sprite is still unsaved and the same call can simply be retried.
        for tmp, final in writes:
            replace_file(tmp, final)
        if saved:
            try:
                replace_file(save_tmp, save_to)
            except ToolError as e:
                if not writes:
                    raise
                raise ToolError(
                    f"{e}; the output files were written but the sprite was not saved"
                ) from None
        return RunResult(data, stdout, stderr, time.monotonic() - started)
    finally:
        if save_tmp is not None:
            remove_temp_files(save_tmp)
        for tmp, _ in writes:
            remove_temp_files(tmp)
