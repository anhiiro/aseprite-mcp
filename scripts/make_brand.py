"""Build assets/banner.svg and assets/social-preview.png.

Both are drawn from a small pixel grid, so they are plain shapes with no font or image
dependency. Run it from the repository root: python scripts/make_brand.py
(the PNG needs Pillow, the SVG does not).
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

BG = "#1b1b2f"
CHECK_A = "#2a2a45"
CHECK_B = "#34345a"
INK = "#f4f1de"
ACCENT = "#ffb703"
SHADOW = "#7a5a00"

# 5x7 glyphs for the letters in the wordmark.
FONT = {
    "a": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "s": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "e": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "p": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "r": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "i": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"],
    "t": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "-": [".....", ".....", ".....", "#####", ".....", ".....", "....."],
    "m": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "c": [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
}

# A pencil drawn on a 12x12 grid: o = outline, b = body, t = tip, e = eraser.
PENCIL = [
    "........ooo.",
    ".......oeeo.",
    "......oeeoo.",
    ".....obbbo..",
    "....obbbo...",
    "...obbbo....",
    "..obbbo.....",
    ".obbbo......",
    "otbbo.......",
    "ottoo.......",
    "oooo........",
    "............",
]
PENCIL_COLORS = {"o": "#10101c", "b": ACCENT, "t": "#e8c9a0", "e": "#e76f51"}


def word_cells(word: str, gap: int = 1) -> list[tuple[int, int]]:
    cells: list[tuple[int, int]] = []
    x = 0
    for ch in word:
        glyph = FONT[ch]
        for y, row in enumerate(glyph):
            for dx, v in enumerate(row):
                if v == "#":
                    cells.append((x + dx, y))
        x += len(glyph[0]) + gap
    return cells


def word_width(word: str, gap: int = 1) -> int:
    return sum(len(FONT[c][0]) for c in word) + gap * (len(word) - 1)


def scene(width: int, height: int, cell: int):
    """Yield (x, y, w, h, colour) rectangles for a banner of the given pixel size."""
    cols, rows = width // cell, height // cell
    for cy in range(rows):
        for cx in range(cols):
            tone = CHECK_A if (cx + cy) % 2 == 0 else CHECK_B
            yield cx * cell, cy * cell, cell, cell, tone

    word = "aseprite-mcp"
    ww = word_width(word)
    icon = len(PENCIL)
    total = icon + 3 + ww
    ox = (cols - total) // 2
    oy = (rows - 7) // 2

    # pencil, vertically centred on the wordmark
    py = (rows - icon) // 2
    for y, row in enumerate(PENCIL):
        for x, ch in enumerate(row):
            if ch in PENCIL_COLORS:
                yield (ox + x) * cell, (py + y) * cell, cell, cell, PENCIL_COLORS[ch]

    wx = ox + icon + 3
    cells = word_cells(word)
    for x, y in cells:  # drop shadow first
        yield (wx + x + 0) * cell + cell // 2, (oy + y) * cell + cell // 2, cell, cell, SHADOW
    for x, y in cells:
        yield (wx + x) * cell, (oy + y) * cell, cell, cell, INK


def write_svg(path: Path, width: int, height: int, cell: int) -> None:
    rects = list(scene(width, height, cell))
    out = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}" role="img" aria-label="aseprite-mcp">'
        ),
        f'<rect width="{width}" height="{height}" fill="{BG}"/>',
    ]
    # group by colour to keep the file small
    by_colour: dict[str, list[tuple[int, int, int, int]]] = {}
    for x, y, w, h, c in rects:
        by_colour.setdefault(c, []).append((x, y, w, h))
    for colour, items in by_colour.items():
        d = "".join(f"M{x} {y}h{w}v{h}h-{w}z" for x, y, w, h in items)
        out.append(f'<path fill="{colour}" d="{d}"/>')
    out.append("</svg>")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def write_png(path: Path, width: int, height: int, cell: int) -> None:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)
    for x, y, w, h, c in scene(width, height, cell):
        draw.rectangle([x, y, x + w - 1, y + h - 1], fill=c)
    img.save(path, optimize=True)


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    write_svg(ASSETS / "banner.svg", 960, 240, 8)
    write_png(ASSETS / "social-preview.png", 1280, 640, 12)
    print("wrote assets/banner.svg and assets/social-preview.png")


if __name__ == "__main__":
    main()
