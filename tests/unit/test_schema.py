from mcp.types import Tool

from aseprite_mcp.schema import compact_schema, compact_tool


def test_compact_schema_drops_generated_titles():
    schema = {
        "title": "draw_rectArguments",
        "type": "object",
        "properties": {"fill": {"title": "Fill", "type": "boolean"}},
        "$defs": {"Rect": {"title": "Rect", "type": "object"}},
    }
    assert compact_schema(schema) == {
        "type": "object",
        "properties": {"fill": {"type": "boolean"}},
        "$defs": {"Rect": {"type": "object"}},
    }


def test_compact_schema_keeps_a_property_named_title_and_values():
    schema = {
        "properties": {
            "title": {"title": "Title", "type": "string", "default": {"title": "x"}},
            "mode": {"enum": [{"title": "kept"}]},
        }
    }
    assert compact_schema(schema) == {
        "properties": {
            "title": {"type": "string", "default": {"title": "x"}},
            "mode": {"enum": [{"title": "kept"}]},
        }
    }


def test_compact_tool_drops_an_output_schema_that_says_nothing():
    generic = {"additionalProperties": True, "title": "fooDictOutput", "type": "object"}
    tool = Tool(name="foo", inputSchema={"type": "object"}, outputSchema=generic)
    assert compact_tool(tool).outputSchema is None


def test_compact_tool_keeps_a_real_output_schema():
    real = {
        "title": "fooOutput",
        "type": "object",
        "properties": {"result": {"title": "Result", "type": "string"}},
        "required": ["result"],
    }
    tool = Tool(name="foo", inputSchema={"type": "object"}, outputSchema=real)
    assert compact_tool(tool).outputSchema == {
        "type": "object",
        "properties": {"result": {"type": "string"}},
        "required": ["result"],
    }
