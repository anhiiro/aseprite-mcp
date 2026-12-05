"""Trimming the tool list before it is served.

Every tool's schema is in the model's context on every turn, so what carries no meaning
is left out: the titles pydantic adds to each field and model ("Create Cel"), and the
output schema of a tool that returns a plain object.
"""

from typing import Any

from mcp.types import Tool

# Keywords whose values are data, not schemas: a "title" inside them is kept.
_DATA_KEYWORDS = frozenset({"default", "enum", "const", "examples"})


def compact_schema(node: Any) -> Any:
    """The JSON schema without its generated "title" keywords."""
    if isinstance(node, dict):
        return {
            key: value if key in _DATA_KEYWORDS else compact_schema(value)
            for key, value in node.items()
            if not (key == "title" and isinstance(value, str))
        }
    if isinstance(node, list):
        return [compact_schema(value) for value in node]
    return node


def _says_nothing(output: dict[str, Any]) -> bool:
    # FastMCP gives every tool returning dict[str, Any] this schema; it allows anything.
    return compact_schema(output) == {"type": "object", "additionalProperties": True}


def compact_tool(tool: Tool) -> Tool:
    output = tool.outputSchema
    if output is not None:
        output = None if _says_nothing(output) else compact_schema(output)
    return tool.model_copy(
        update={"inputSchema": compact_schema(tool.inputSchema), "outputSchema": output}
    )
