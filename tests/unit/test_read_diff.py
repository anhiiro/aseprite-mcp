from aseprite_mcp.tools.read import DIFF_CHARS, format_diff


def _value(r: int, g: int, b: int, a: int = 255) -> int:
    return r | g << 8 | b << 16 | a << 24


def test_diff_chars_leave_the_markers_free():
    assert "." not in DIFF_CHARS
    assert "-" not in DIFF_CHARS
    assert len(set(DIFF_CHARS)) == len(DIFF_CHARS)


def test_format_diff_marks_unchanged_erased_and_new_colours():
    bounds = {"x": 2, "y": 3, "w": 2, "h": 2}
    values = [-1, _value(255, 0, 0), _value(9, 9, 9, 0), _value(255, 0, 0)]

    assert format_diff(bounds, values) == {
        **bounds,
        "rows": [".A", "-A"],
        "legend": {"A": "#ff0000"},
    }


def test_format_diff_gives_a_reason_when_colours_run_out():
    values = [_value(i & 255, i >> 8 & 255, 0) for i in range(len(DIFF_CHARS) + 1)]

    note = format_diff({"x": 0, "y": 0, "w": len(values), "h": 1}, values)

    assert note == f"the changes use more than {len(DIFF_CHARS)} colours"
