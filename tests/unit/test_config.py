import os
import sys
from pathlib import Path

import pytest

from aseprite_mcp.config import ConfigError, default_user_folder, find_aseprite, load_settings


@pytest.mark.parametrize("raw", ["abc", "inf", "-1", "nan", "0", "1e-9", "86400"])
def test_timeout_out_of_range_is_refused(raw):
    with pytest.raises(ConfigError, match="ASEPRITE_TIMEOUT_SECONDS"):
        load_settings({"ASEPRITE_TIMEOUT_SECONDS": raw})


def test_empty_timeout_uses_default():
    assert load_settings({"ASEPRITE_TIMEOUT_SECONDS": " "}).timeout == 60.0


def test_timeout_valid():
    assert load_settings({"ASEPRITE_TIMEOUT_SECONDS": "12.5"}).timeout == 12.5


def test_defaults(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = load_settings({})
    assert s.root == Path.cwd()
    assert s.sandbox is False
    assert s.allow_lua is False
    assert s.max_read_pixels == 65536
    assert s.max_scan_pixels == 16 * 1024 * 1024
    assert s.max_procs == min(4, os.cpu_count() or 1)


def test_numeric_and_bool_parsing(tmp_path):
    s = load_settings(
        {
            "ASEPRITE_MCP_ROOT": str(tmp_path),
            "ASEPRITE_MCP_SANDBOX": "Yes",
            "ASEPRITE_MCP_ALLOW_LUA": "1",
            "ASEPRITE_MCP_MAX_PROCS": "2",
            "ASEPRITE_MCP_MAX_READ_PIXELS": "100",
        }
    )
    assert (s.root, s.sandbox, s.allow_lua, s.max_procs, s.max_read_pixels) == (
        tmp_path,
        True,
        True,
        2,
        100,
    )


@pytest.mark.parametrize("raw", ["0", "-3", "x", "2.5", "999"])
def test_bad_max_procs_is_refused(raw):
    with pytest.raises(ConfigError, match="ASEPRITE_MCP_MAX_PROCS"):
        load_settings({"ASEPRITE_MCP_MAX_PROCS": raw})


def test_empty_ints_use_defaults():
    s = load_settings({"ASEPRITE_MCP_MAX_PROCS": "", "ASEPRITE_MCP_MAX_READ_PIXELS": ""})
    assert s.max_procs == min(4, os.cpu_count() or 1)
    assert s.max_read_pixels == 65536


def test_read_pixel_limit_above_largest_canvas_is_refused():
    with pytest.raises(ConfigError, match="from 1 to 16777216"):
        load_settings({"ASEPRITE_MCP_MAX_READ_PIXELS": "16777217"})


@pytest.mark.parametrize("raw", ["enabled", "2", "y", "nope"])
def test_unrecognised_sandbox_value_is_refused(raw):
    with pytest.raises(ConfigError, match="ASEPRITE_MCP_SANDBOX"):
        load_settings({"ASEPRITE_MCP_SANDBOX": raw})


def test_unrecognised_allow_lua_value_is_refused():
    with pytest.raises(ConfigError, match="ASEPRITE_MCP_ALLOW_LUA"):
        load_settings({"ASEPRITE_MCP_ALLOW_LUA": "enable"})


@pytest.mark.parametrize("raw", ["0", "false", "No", " OFF ", ""])
def test_false_spellings_turn_sandbox_off(raw):
    assert load_settings({"ASEPRITE_MCP_SANDBOX": raw}).sandbox is False


@pytest.mark.parametrize("raw", ["1", "TRUE", "yes", "on"])
def test_true_spellings_turn_sandbox_on(raw):
    assert load_settings({"ASEPRITE_MCP_SANDBOX": raw}).sandbox is True


def test_scan_pixel_limit_from_env():
    assert load_settings({"ASEPRITE_MCP_MAX_SCAN_PIXELS": "500"}).max_scan_pixels == 500


def test_workers_default_to_the_process_limit():
    s = load_settings({"ASEPRITE_MCP_MAX_PROCS": "3"})
    assert s.workers == 3


def test_zero_workers_turns_them_off():
    assert load_settings({"ASEPRITE_MCP_WORKERS": "0"}).workers == 0


@pytest.mark.parametrize("raw", ["-1", "33", "many"])
def test_bad_workers_value_is_refused(raw):
    with pytest.raises(ConfigError, match="ASEPRITE_MCP_WORKERS"):
        load_settings({"ASEPRITE_MCP_WORKERS": raw})


def test_user_folder_default_is_per_user_on_each_platform():
    home = Path("/home/u")
    tail = Path("aseprite-mcp/aseprite-user")
    assert (
        default_user_folder({"LOCALAPPDATA": "D:/Local"}, "win32", home) == Path("D:/Local") / tail
    )
    assert default_user_folder({}, "win32", home) == home / "AppData/Local" / tail
    assert default_user_folder({}, "darwin", home) == home / "Library/Caches" / tail
    assert default_user_folder({"XDG_CACHE_HOME": "/c"}, "linux", home) == Path("/c") / tail
    # A relative XDG_CACHE_HOME is invalid by the spec and ignored.
    assert default_user_folder({"XDG_CACHE_HOME": "c"}, "linux", home) == home / ".cache" / tail


def test_user_folder_from_env(tmp_path):
    s = load_settings({"ASEPRITE_MCP_USER_FOLDER": str(tmp_path / "ase")})
    assert s.user_folder == (tmp_path / "ase").resolve()


def test_user_folder_defaults_when_unset():
    assert load_settings({}).user_folder == default_user_folder({})


def test_find_aseprite_env_wins(tmp_path):
    exe = tmp_path / "my aseprite"
    exe.write_text("")
    assert find_aseprite({"ASEPRITE_PATH": str(exe)}, "linux") == str(exe)


def test_find_aseprite_bad_env_path_returns_none(tmp_path):
    assert find_aseprite({"ASEPRITE_PATH": str(tmp_path / "missing")}, "linux") is None


def test_find_aseprite_uses_path_lookup(tmp_path):
    exe = tmp_path / ("aseprite.exe" if sys.platform == "win32" else "aseprite")
    exe.write_text("")
    if sys.platform != "win32":
        exe.chmod(0o755)
    found = find_aseprite({"PATH": str(tmp_path)}, "linux")
    assert found is not None and Path(found) == exe


def test_find_aseprite_known_location(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert find_aseprite({"PATH": ""}, "darwin") is None
    exe = (
        tmp_path
        / "Library/Application Support/Steam/steamapps/common/Aseprite"
        / "Aseprite.app/Contents/MacOS/aseprite"
    )
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    assert find_aseprite({"PATH": ""}, "darwin") == str(exe)


def test_find_aseprite_windows_uses_env_mapping(tmp_path):
    exe = tmp_path / "Aseprite" / "Aseprite.exe"
    exe.parent.mkdir()
    exe.write_text("")
    env = {"PATH": "", "ProgramFiles": str(tmp_path)}
    assert find_aseprite(env, "win32") == str(exe)
