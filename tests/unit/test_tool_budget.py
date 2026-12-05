"""The tool list is sent to the model on every turn, so its size is kept in check here.

Raising a limit is fine when a change needs it; do it on purpose, in the same commit,
and say why. MAX_TOOL_LIST_CHARS is the compact JSON of tools/list. Schemas tokenize
densely: measured with the token counting API, 97_607 characters were 41_824 tokens,
about 2.3 characters per token.
"""

import json

from aseprite_mcp.server import mcp

MAX_TOOLS = 72
MAX_TOOL_LIST_CHARS = 100_000  # 97_607 when set; 119_688 before titles were dropped


def _titles(node, path="") -> list[str]:
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "title" and isinstance(value, str):
                found.append(path)
            elif key not in ("default", "enum", "const", "examples"):
                found += _titles(value, f"{path}/{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            found += _titles(value, f"{path}/{i}")
    return found


def _ours(name: str) -> bool:
    # The default list: run_lua is opt-in (ASEPRITE_MCP_ALLOW_LUA), so it is left out
    # whatever the shell running the tests has set. Other tests may register throwaway
    # tools on the shared server; only the real ones count.
    module = mcp._tool_manager.get_tool(name).fn.__module__
    return name != "run_lua" and module.startswith("aseprite_mcp.tools.")


async def _served() -> list[dict]:
    return [
        tool.model_dump(mode="json", exclude_none=True)
        for tool in await mcp.list_tools()
        if _ours(tool.name)
    ]


async def test_tool_count_stays_within_the_limit():
    assert len(await _served()) <= MAX_TOOLS


async def test_tool_list_size_stays_within_the_limit():
    size = len(json.dumps(await _served(), separators=(",", ":")))
    assert size <= MAX_TOOL_LIST_CHARS, f"tools/list is {size} characters"


async def test_served_schemas_have_no_generated_titles():
    tools = await _served()
    assert [(t["name"], p) for t in tools for p in _titles(t.get("inputSchema"))] == []
    assert [(t["name"], p) for t in tools for p in _titles(t.get("outputSchema"))] == []
