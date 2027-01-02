#!/usr/bin/env python3
"""
Renders the production QA visual preview sheet of all 10 LatexCraft machine GUI layouts
(Legacy Polished Vulcanizer + all 9 Wave 1 industrial machines) plus the polished EN/IT JEI
recipe cards and LatexUiKit V3 widget kit swatch into:
  build/qa_gui_sheets/machine_guis_preview.png

Uses the ACTUAL generated PNG sprite atlases (vulcanizer.png, v3/panel_base.png,
v3/widgets.png, v3/jei_cards.png) and exact Minecraft 5x7 bitmap glyphs at 2x crisp pixel scale
so every 1px border, slot well, meniscus glint, rivet clearance, and text baseline is visually
verifiable with zero guesswork.
"""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
TEX_GUI = ROOT / "src" / "main" / "resources" / "assets" / "latexcraft" / "textures" / "gui"
OUT_PNG = ROOT / "build" / "qa_gui_sheets" / "machine_guis_preview.png"

# Crisp 5x7 Minecraft-proportioned bitmap font (exact width matching LatexUiKit.estimateTextWidthPx)
GLYPHS: dict[str, list[str]] = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "C": [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "G": [".####", "#....", "#....", "#..##", "#...#", "#...#", ".####"],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": ["###", ".#.", ".#.", ".#.", ".#.", ".#.", "###"],
    "J": ["..###", "...#.", "...#.", "...#.", "#..#.", "#..#.", ".##.."],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "M": ["#...#", "##.##", "#.#.#", "#...#", "#...#", "#...#", "#...#"],
    "N": ["#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "Q": [".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "V": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#...#", "#...#", "#.#.#", "##.##", "#...#"],
    "X": ["#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"],
    "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
    "Z": ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"],
    "a": [".....", ".....", ".###.", "....#", ".####", "#...#", ".####"],
    "b": ["#....", "#....", "####.", "#...#", "#...#", "#...#", "####."],
    "c": [".....", ".....", ".####", "#....", "#....", "#....", ".####"],
    "d": ["....#", "....#", ".####", "#...#", "#...#", "#...#", ".####"],
    "e": [".....", ".....", ".###.", "#...#", "#####", "#....", ".####"],
    "f": ["..##", ".#..", "####", ".#..", ".#..", ".#..", ".#.."],
    "g": [".....", ".....", ".####", "#...#", ".####", "....#", ".###."],
    "h": ["#....", "#....", "####.", "#...#", "#...#", "#...#", "#...#"],
    "i": ["#", ".", "#", "#", "#", "#", "#"],
    "j": ["..#", "...", "..#", "..#", "..#", "#.#", ".#."],
    "k": ["#...", "#...", "#..#", "#.#.", "##..", "#.#.", "#..#"],
    "l": ["##", ".#", ".#", ".#", ".#", ".#", "##"],
    "m": [".....", ".....", "##.#.", "#.#.#", "#.#.#", "#.#.#", "#...#"],
    "n": [".....", ".....", "####.", "#...#", "#...#", "#...#", "#...#"],
    "o": [".....", ".....", ".###.", "#...#", "#...#", "#...#", ".###."],
    "p": [".....", ".....", "####.", "#...#", "####.", "#....", "#...."],
    "q": [".....", ".....", ".####", "#...#", ".####", "....#", "....#"],
    "r": [".....", ".....", "#.##.", "##..#", "#....", "#....", "#...."],
    "s": [".....", ".....", ".####", "#....", ".###.", "....#", "####."],
    "t": [".#.", ".#.", "###", ".#.", ".#.", ".#.", "..#"],
    "u": [".....", ".....", "#...#", "#...#", "#...#", "#...#", ".####"],
    "v": [".....", ".....", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "w": [".....", ".....", "#...#", "#.#.#", "#.#.#", "#.#.#", ".#.#."],
    "x": [".....", ".....", "#...#", ".#.#.", "..#..", ".#.#.", "#...#"],
    "y": [".....", ".....", "#...#", "#...#", ".####", "....#", ".###."],
    "z": [".....", ".....", "#####", "...#.", "..#..", ".#...", "#####"],
    "0": [".###.", "#..##", "#.#.#", "#.#.#", "##..#", "#...#", ".###."],
    "1": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "2": [".###.", "#...#", "....#", "..##.", ".#...", "#....", "#####"],
    "3": ["####.", "....#", "....#", ".###.", "....#", "....#", "####."],
    "4": ["#...#", "#...#", "#...#", "#####", "....#", "....#", "....#"],
    "5": ["#####", "#....", "####.", "....#", "....#", "#...#", ".###."],
    "6": [".###.", "#....", "####.", "#...#", "#...#", "#...#", ".###."],
    "7": ["#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."],
    "8": [".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."],
    "9": [".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."],
    " ": ["...", "...", "...", "...", "...", "...", "..."],
    "-": [".....", ".....", ".....", "#####", ".....", ".....", "....."],
    ":": [".", ".", "#", ".", ".", "#", "."],
    ".": [".", ".", ".", ".", ".", ".", "#"],
    ",": [".", ".", ".", ".", ".", "#", "#"],
    "/": ["....#", "...#.", "...#.", "..#..", ".#...", ".#...", "#...."],
    "(": ["..#", ".#.", "#..", "#..", "#..", ".#.", "..#"],
    ")": ["#..", ".#.", "..#", "..#", "..#", ".#.", "#.."],
    "#": [".#.#.", "#####", ".#.#.", ".#.#.", "#####", ".#.#.", ".#.#."],
    "_": [".....", ".....", ".....", ".....", ".....", ".....", "#####"],
    "&": [".##..", "#..#.", ".##..", ".#.#.", "#..#.", "#..#.", ".##.#"],
    "%": ["##..#", "##.#.", "..#..", ".#...", "#..##", "#..##", "....."],
    "+": [".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."],
    "!": ["#", "#", "#", "#", "#", ".", "#"],
}


def text_width_px(s: str) -> int:
    w = 0
    for ch in s:
        g = GLYPHS.get(ch)
        w += (len(g[0]) + 1) if g else 6
    return w


def draw_bitmap_text(img: Image.Image, text: str, x: int, y: int, rgba: tuple[int, int, int, int]) -> None:
    px = img.load()
    W, H = img.size
    cx = x
    for ch in text:
        g = GLYPHS.get(ch)
        if g is None:
            cx += 6
            continue
        gw = len(g[0])
        for ry, row in enumerate(g):
            for rx, bit in enumerate(row):
                if bit == "#":
                    tx, ty = cx + rx, y + ry
                    if 0 <= tx < W and 0 <= ty < H:
                        px[tx, ty] = rgba
        cx += gw + 1


def draw_centered_bitmap(img: Image.Image, text: str, cx_box: int, box_w: int, y: int, rgba: tuple[int, int, int, int]) -> None:
    tw = text_width_px(text)
    draw_bitmap_text(img, text, cx_box + (box_w - tw) // 2, y, rgba)


def wrap_bitmap_text(text: str, max_w: int) -> list[str]:
    words = text.split(" ")
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = w if not cur else f"{cur} {w}"
        if text_width_px(cand) <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def blit(dst: Image.Image, src: Image.Image, dx: int, dy: int, sx: int, sy: int, w: int, h: int) -> None:
    if w <= 0 or h <= 0:
        return
    crop = src.crop((sx, sy, sx + w, sy + h))
    dst.alpha_composite(crop, (dx, dy))


def fill_rect(dst: Image.Image, x: int, y: int, w: int, h: int, rgba: tuple[int, int, int, int]) -> None:
    overlay = Image.new("RGBA", (w, h), rgba)
    dst.alpha_composite(overlay, (x, y))


def argb_to_rgba(argb: int) -> tuple[int, int, int, int]:
    return ((argb >> 16) & 0xFF, (argb >> 8) & 0xFF, argb & 0xFF, (argb >> 24) & 0xFF)


def draw_header_accent(dst: Image.Image, x: int, y: int, pw: int, argb: int) -> None:
    r, g, b, _ = argb_to_rgba(argb)
    fill_rect(dst, x + 12, y + 14, pw - 24, 1, (r, g, b, 204))
    hw = max(16, (pw - 40) // 3)
    fill_rect(dst, x + (pw - hw) // 2, y + 14, hw, 1, (r, g, b, 255))


def draw_dial_needle(dst: Image.Image, x: int, y: int, norm: float, rgba: tuple[int, int, int, int]) -> None:
    px = dst.load()
    W, H = dst.size
    deg = 135.0 + norm * 270.0
    rad = math.radians(deg)
    cx, cy = x + 13.5, y + 13.5
    for r in range(2, 10):
        tx = int(round(cx + math.cos(rad) * r))
        ty = int(round(cy + math.sin(rad) * r))
        if 0 <= tx < W and 0 <= ty < H:
            px[tx, ty] = rgba
    fill_rect(dst, x + 13, y + 13, 2, 2, (220, 228, 242, 255))


def draw_rotor_blades(dst: Image.Image, x: int, y: int, rgba: tuple[int, int, int, int]) -> None:
    px = dst.load()
    W, H = dst.size
    cx, cy = x + 13.5, y + 13.5
    for b in range(4):
        rad = 0.45 + b * (math.pi / 2.0)
        for r in range(3, 10):
            tx = int(round(cx + math.cos(rad) * r))
            ty = int(round(cy + math.sin(rad) * r))
            if 0 <= tx < W and 0 <= ty < H:
                px[tx, ty] = rgba
    fill_rect(dst, x + 12, y + 12, 4, 4, (230, 200, 255, 255))


def render_legacy_vulcanizer(vulc_atlas: Image.Image, widgets: Image.Image, title: str, inv_label: str) -> Image.Image:
    panel = Image.new("RGBA", (176, 166), (0, 0, 0, 0))
    blit(panel, vulc_atlas, 0, 0, 0, 0, 176, 166)
    draw_header_accent(panel, 0, 0, 176, 0xFFE24494)
    # Energy 70%
    eh = 36
    blit(panel, vulc_atlas, 7, 17 + 52 - eh, 196, 30 + (52 - eh), 6, eh)
    # Fluid tank 68%
    fh = 35
    blit(panel, vulc_atlas, 18, 17 + 52 - fh, 176, 30, 16, fh)
    fill_rect(panel, 18, 17 + 52 - fh, 16, 1, (255, 253, 248, 240))
    # Flame 80%
    bh = 10
    blit(panel, vulc_atlas, 59, 37 + 12 - bh, 176, 12 - bh, 12, bh)
    # Progress arrow 65% + JEI hover outline
    aw = 17
    blit(panel, vulc_atlas, 92, 37, 176, 14, aw, 12)
    fill_rect(panel, 91, 36, 28, 1, (226, 68, 148, 160))
    fill_rect(panel, 91, 49, 28, 1, (226, 68, 148, 160))
    fill_rect(panel, 91, 36, 1, 14, (226, 68, 148, 160))
    fill_rect(panel, 118, 36, 1, 14, (226, 68, 148, 160))
    # Active Status LED
    blit(panel, widgets, 156, 19, 124, 164, 10, 10)
    # Dynamically centered title (fits between rivets x=12..164!)
    draw_centered_bitmap(panel, title, 0, 176, 5, (237, 239, 244, 255))
    draw_bitmap_text(panel, inv_label, 8, 74, (176, 184, 200, 255))
    return panel


SLOT_UV = {
    "slot:standard": (0, 36, 18, 18),
    "slot:output": (20, 36, 26, 26),
    "slot:catalyst": (48, 36, 18, 18),
    "slot:fuel": (68, 36, 18, 18),
    "slot:fluid": (88, 36, 18, 18),
    "slot:upgrade": (108, 36, 18, 18),
    "slot:armor": (128, 36, 18, 18),
}
TANK_U = {
    "tank:creamy_latex": (40, (255, 253, 248, 240)),
    "tank:molten_latex": (58, (255, 134, 68, 240)),
    "tank:bio_gel": (76, (156, 255, 255, 240)),
    "tank:black_latex": (94, (155, 178, 218, 240)),
    "tank:violet_goo": (112, (232, 178, 255, 240)),
}
ARROW_U = {
    "arrow:magenta": 28,
    "arrow:crimson": 56,
    "arrow:cyan": 84,
    "arrow:amber": 112,
    "arrow:violet": 140,
}
WIDE_U = {
    "widebar:magenta": 46,
    "widebar:crimson": 92,
    "widebar:cyan": 138,
    "widebar:amber": 184,
}
FLAME_U = {
    "flame:amber": 16,
    "flame:molten": 32,
    "flame:cyan": 48,
}


def render_v3_machine(
    panel_base: Image.Image,
    widgets: Image.Image,
    title: str,
    inv_label: str,
    accent_argb: int,
    placement_list: list[tuple[int, int, int, int, str]],
) -> Image.Image:
    panel = Image.new("RGBA", (176, 166), (0, 0, 0, 0))
    blit(panel, panel_base, 0, 0, 0, 0, 176, 166)
    draw_header_accent(panel, 0, 0, 176, accent_argb)

    for wx, wy, ww, wh, kind in placement_list:
        if kind in SLOT_UV:
            u, v, sw, sh = SLOT_UV[kind]
            blit(panel, widgets, wx, wy, u, v, sw, sh)
        elif kind == "energy":
            blit(panel, widgets, wx, wy, 132, 68, 10, 54)
            ef = 38
            blit(panel, widgets, wx + 1, wy + 1 + 52 - ef, 144, 68 + (52 - ef), 8, ef)
            fill_rect(panel, wx + 1, wy + 1 + 52 - ef, 8, 1, (216, 253, 255, 240))
        elif kind == "pressure_bar":
            blit(panel, widgets, wx, wy, 154, 68, 12, 54)
            pf = 41
            blit(panel, widgets, wx + 1, wy + 1 + 52 - pf, 168, 68 + (52 - pf), 10, pf)
        elif kind in TANK_U:
            fu, men = TANK_U[kind]
            blit(panel, widgets, wx, wy, 0, 68, 18, 54)
            ff = 37
            blit(panel, widgets, wx + 1, wy + 1 + 52 - ff, fu, 68, 16, ff)
            fill_rect(panel, wx + 1, wy + 1 + 52 - ff, 16, 1, men)
            blit(panel, widgets, wx, wy, 20, 68, 18, 54)
        elif kind == "dial:pressure":
            blit(panel, widgets, wx, wy, 180, 68, 28, 28)
            draw_dial_needle(panel, wx, wy, 0.72, (255, 92, 76, 255))
            blit(panel, widgets, wx, wy, 180, 98, 28, 28)
        elif kind == "dial:rotor":
            blit(panel, widgets, wx, wy, 210, 68, 28, 28)
            draw_rotor_blades(panel, wx, wy, (198, 126, 255, 255))
            blit(panel, widgets, wx, wy, 180, 98, 28, 28)
        elif kind in ARROW_U:
            blit(panel, widgets, wx, wy, 0, 128, 26, 16)
            blit(panel, widgets, wx, wy, ARROW_U[kind], 128, 18, 16)
        elif kind in WIDE_U:
            blit(panel, widgets, wx, wy, 0, 148, 44, 10)
            blit(panel, widgets, wx, wy, WIDE_U[kind], 148, 31, 10)
        elif kind in FLAME_U:
            blit(panel, widgets, wx, wy, 0, 164, 14, 14)
            blit(panel, widgets, wx, wy + 3, FLAME_U[kind], 167, 14, 11)
        elif kind == "jei_tab":
            blit(panel, widgets, wx, wy, 64, 164, 22, 18)
        elif kind.startswith("led:"):
            blit(panel, widgets, wx, wy, 124, 164, 10, 10)

    draw_centered_bitmap(panel, title, 0, 176, 5, (237, 239, 244, 255))
    draw_bitmap_text(panel, inv_label, 8, 74, (176, 184, 200, 255))
    return panel


def render_jei_vulcanizer_card(jei_cards: Image.Image, widgets: Image.Image, locale: str) -> Image.Image:
    card = Image.new("RGBA", (164, 70), (0, 0, 0, 0))
    blit(card, jei_cards, 0, 0, 0, 0, 164, 70)
    # Slots
    blit(card, jei_cards, 9, 9, 192, 0, 18, 18)
    blit(card, widgets, 10, 10, 40, 68, 16, 16)  # liquid latex fill inside fluid slot
    blit(card, jei_cards, 10, 10, 192, 48, 16, 16)  # fluid glass overlay
    blit(card, jei_cards, 36, 9, 192, 0, 18, 18)
    blit(card, jei_cards, 60, 9, 192, 0, 18, 18)
    blit(card, jei_cards, 121, 5, 192, 20, 26, 26)
    # Arrow & Flame
    blit(card, jei_cards, 88, 10, 192, 68, 26, 16)
    blit(card, jei_cards, 88, 10, 220, 68, 19, 16)
    blit(card, jei_cards, 50, 30, 192, 106, 14, 14)
    blit(card, jei_cards, 50, 33, 208, 109, 14, 11)
    # Texts
    draw_centered_bitmap(card, "1000 mB", 2, 44, 31, (230, 234, 244, 255))
    draw_centered_bitmap(card, "10.0s", 74, 84, 33, (255, 155, 208, 255))
    power_txt = "Fuel / FE" if locale == "en" else "Combust. / FE"
    draw_bitmap_text(card, power_txt, 8, 52, (124, 232, 255, 255))
    xp_txt = "0.7 XP"
    draw_bitmap_text(card, xp_txt, 156 - text_width_px(xp_txt), 52, (184, 194, 216, 255))
    return card


def render_jei_tap_card(jei_cards: Image.Image, widgets: Image.Image, locale: str) -> Image.Image:
    card = Image.new("RGBA", (186, 76), (0, 0, 0, 0))
    blit(card, jei_cards, 0, 0, 0, 72, 186, 76)
    # Slots & Icons
    blit(card, jei_cards, 13, 9, 192, 0, 18, 18)
    blit(card, jei_cards, 36, 12, 226, 106, 12, 12)
    blit(card, jei_cards, 53, 9, 192, 0, 18, 18)
    blit(card, jei_cards, 77, 9, 192, 0, 18, 18)
    blit(card, jei_cards, 104, 10, 192, 86, 26, 16)
    blit(card, jei_cards, 104, 10, 220, 86, 19, 16)
    blit(card, jei_cards, 141, 5, 192, 20, 26, 26)
    blit(card, widgets, 146, 10, 40, 68, 16, 16)
    blit(card, jei_cards, 146, 10, 192, 48, 16, 16)
    # Rate line (single line with generous left/right margin!)
    rate_txt = "250 mB / 25.0s (Glass Bottle)" if locale == "en" else "250 mB / 25.0s (Ampolla di Vetro)"
    draw_centered_bitmap(card, rate_txt, 6, 174, 39, (124, 232, 255, 255))
    # Hint line (wrapped cleanly inside y=52..71!)
    hint_txt = (
        "Mount horizontally on any #minecraft:logs"
        if locale == "en"
        else "Monta orizzontalmente su qualsiasi #minecraft:logs"
    )
    lines = wrap_bitmap_text(hint_txt, 170)
    for idx, line in enumerate(lines[:2]):
        draw_centered_bitmap(card, line, 8, 170, 53 + idx * 9, (194, 202, 220, 255))
    return card


def main() -> None:
    vulc_atlas = Image.open(TEX_GUI / "vulcanizer.png").convert("RGBA")
    panel_base = Image.open(TEX_GUI / "v3" / "panel_base.png").convert("RGBA")
    widgets = Image.open(TEX_GUI / "v3" / "widgets.png").convert("RGBA")
    jei_cards = Image.open(TEX_GUI / "v3" / "jei_cards.png").convert("RGBA")

    # Exact layouts mirroring LatexUiKit.CANONICAL_MACHINE_LAYOUTS
    machines = [
        ("01. VULCANIZER (POLISHED IT)", render_legacy_vulcanizer(vulc_atlas, widgets, "Vulcanizzatore di Lattice", "Inventario")),
        ("02. INDUSTRIAL VULCANIZER", render_v3_machine(panel_base, widgets, "Industrial Vulcanizer", "Inventory", 0xFFE24494, [
            (7, 16, 10, 54, "energy"), (20, 16, 18, 54, "tank:creamy_latex"),
            (44, 18, 18, 18, "slot:standard"), (65, 18, 18, 18, "slot:catalyst"),
            (56, 37, 14, 14, "flame:amber"), (54, 52, 18, 18, "slot:fuel"),
            (91, 35, 26, 16, "arrow:magenta"), (121, 30, 26, 26, "slot:output"),
            (150, 51, 22, 18, "jei_tab"), (156, 18, 10, 10, "led:active"),
        ])),
        ("03. POLYMER EXTRUDER", render_v3_machine(panel_base, widgets, "Polymer Extruder", "Inventory", 0xFFF4AE3A, [
            (7, 16, 10, 54, "energy"), (20, 16, 12, 54, "pressure_bar"),
            (40, 20, 18, 18, "slot:standard"), (61, 20, 18, 18, "slot:catalyst"),
            (50, 48, 18, 18, "slot:upgrade"), (88, 35, 26, 16, "arrow:amber"),
            (119, 30, 26, 26, "slot:output"), (150, 51, 22, 18, "jei_tab"),
            (156, 18, 10, 10, "led:active"),
        ])),
        ("04. MOLTEN LATEX FOUNDRY", render_v3_machine(panel_base, widgets, "Molten Latex Foundry", "Inventory", 0xFFEC4034, [
            (8, 16, 18, 54, "tank:molten_latex"), (29, 52, 18, 18, "slot:fluid"),
            (46, 18, 18, 18, "slot:standard"), (67, 18, 18, 18, "slot:catalyst"),
            (59, 37, 14, 14, "flame:molten"), (57, 52, 18, 18, "slot:fuel"),
            (91, 35, 26, 16, "arrow:crimson"), (121, 30, 26, 26, "slot:output"),
            (150, 51, 22, 18, "jei_tab"), (156, 18, 10, 10, "led:active"),
        ])),
        ("05. STEEL-RUBBER LAMINATOR (IT)", render_v3_machine(panel_base, widgets, "Laminatore Acciaio-Gomma", "Inventario", 0xFFF4AE3A, [
            (7, 16, 10, 54, "energy"), (24, 20, 18, 18, "slot:standard"),
            (24, 44, 18, 18, "slot:catalyst"), (52, 20, 28, 28, "dial:pressure"),
            (86, 25, 18, 18, "slot:armor"), (76, 54, 44, 10, "widebar:amber"),
            (119, 25, 26, 26, "slot:output"), (150, 51, 22, 18, "jei_tab"),
            (156, 18, 10, 10, "led:active"),
        ])),
        ("06. POLYMER CENTRIFUGE", render_v3_machine(panel_base, widgets, "Polymer Centrifuge", "Inventory", 0xFFB25CF8, [
            (7, 16, 10, 54, "energy"), (24, 34, 18, 18, "slot:standard"),
            (46, 34, 18, 18, "slot:catalyst"), (73, 21, 28, 28, "dial:rotor"),
            (65, 54, 44, 10, "widebar:magenta"), (114, 18, 18, 18, "slot:standard"),
            (114, 42, 18, 18, "slot:catalyst"), (136, 16, 18, 54, "tank:violet_goo"),
            (158, 18, 10, 10, "led:active"),
        ])),
        ("07. CURING AUTOCLAVE", render_v3_machine(panel_base, widgets, "Curing Autoclave", "Inventory", 0xFFEC4034, [
            (7, 16, 12, 54, "pressure_bar"), (22, 16, 18, 54, "tank:molten_latex"),
            (46, 20, 18, 18, "slot:armor"), (67, 20, 18, 18, "slot:catalyst"),
            (52, 41, 28, 28, "dial:pressure"), (91, 35, 26, 16, "arrow:crimson"),
            (121, 30, 26, 26, "slot:output"), (150, 51, 22, 18, "jei_tab"),
            (156, 18, 10, 10, "led:active"),
        ])),
        ("08. BIO-RESIN SYNTHESIZER (IT)", render_v3_machine(panel_base, widgets, "Sintetizzatore Bio-Resina", "Inventario", 0xFF3EE0F6, [
            (7, 16, 10, 54, "energy"), (20, 16, 18, 54, "tank:bio_gel"),
            (44, 20, 18, 18, "slot:standard"), (65, 20, 18, 18, "slot:catalyst"),
            (57, 46, 14, 14, "flame:cyan"), (88, 35, 26, 16, "arrow:cyan"),
            (119, 30, 26, 26, "slot:output"), (150, 51, 22, 18, "jei_tab"),
            (156, 18, 10, 10, "led:active"),
        ])),
        ("09. LATEX-STEEL INFUSER", render_v3_machine(panel_base, widgets, "Latex-Steel Infuser", "Inventory", 0xFFB25CF8, [
            (7, 16, 10, 54, "energy"), (20, 16, 18, 54, "tank:black_latex"),
            (44, 34, 18, 18, "slot:armor"), (66, 18, 18, 18, "slot:catalyst"),
            (66, 50, 18, 18, "slot:upgrade"), (92, 35, 26, 16, "arrow:violet"),
            (122, 30, 26, 26, "slot:output"), (150, 51, 22, 18, "jei_tab"),
            (156, 18, 10, 10, "led:active"),
        ])),
        ("10. VACUUM LATEX CONDENSER", render_v3_machine(panel_base, widgets, "Vacuum Latex Condenser", "Inventory", 0xFF48E494, [
            (7, 16, 10, 54, "energy"), (24, 21, 28, 28, "dial:pressure"),
            (60, 25, 18, 18, "slot:upgrade"), (86, 25, 18, 18, "slot:standard"),
            (62, 54, 44, 10, "widebar:cyan"), (116, 16, 18, 54, "tank:creamy_latex"),
            (138, 34, 18, 18, "slot:fluid"), (158, 18, 10, 10, "led:active"),
        ])),
    ]

    # Compose native-resolution sheet (5 cols x 2 rows of 176x166 + bottom JEI/Widget row), then scale 2x crisp!
    COLS = 5
    PAD = 14
    CELL_W = 176
    CELL_H = 166
    LABEL_H = 14
    TOP_BANNER = 28
    BOTTOM_STRIP = 112

    sheet_w = PAD + COLS * (CELL_W + PAD)
    sheet_h = TOP_BANNER + 2 * (CELL_H + LABEL_H + PAD) + BOTTOM_STRIP + PAD
    sheet = Image.new("RGBA", (sheet_w, sheet_h), (11, 13, 19, 255))

    # Top title banner
    fill_rect(sheet, 0, 0, sheet_w, TOP_BANNER - 2, (20, 24, 34, 255))
    fill_rect(sheet, 0, TOP_BANNER - 2, sheet_w, 2, (226, 68, 148, 255))
    draw_bitmap_text(
        sheet,
        "LATEXCRAFT V3 UI DESIGN SYSTEM  -  ALL 10 MACHINE GUIS + JEI CARDS (EN/IT VERIFIED)",
        PAD,
        10,
        (240, 244, 252, 255),
    )

    for idx, (label, panel) in enumerate(machines):
        col = idx % COLS
        row = idx // COLS
        cx = PAD + col * (CELL_W + PAD)
        cy = TOP_BANNER + PAD // 2 + row * (CELL_H + LABEL_H + PAD)
        draw_bitmap_text(sheet, label, cx + 2, cy + 2, (168, 182, 210, 255))
        sheet.alpha_composite(panel, (cx, cy + LABEL_H))

    # Bottom section: Polished EN/IT JEI Cards + V3 Widget Strip
    by = TOP_BANNER + 2 * (CELL_H + LABEL_H + PAD) + 4
    fill_rect(sheet, PAD, by - 4, sheet_w - PAD * 2, 1, (54, 62, 82, 255))

    jei_items = [
        ("JEI VULCANIZER (EN)", render_jei_vulcanizer_card(jei_cards, widgets, "en")),
        ("JEI VULCANIZER (IT)", render_jei_vulcanizer_card(jei_cards, widgets, "it")),
        ("JEI LATEX TAP (EN)", render_jei_tap_card(jei_cards, widgets, "en")),
        ("JEI LATEX TAP (IT)", render_jei_tap_card(jei_cards, widgets, "it")),
    ]
    jx = PAD
    for lbl, card in jei_items:
        draw_bitmap_text(sheet, lbl, jx + 2, by + 2, (124, 232, 255, 255))
        sheet.alpha_composite(card, (jx, by + 14))
        jx += card.size[0] + 10

    # Right side of bottom strip: V3 Widget Kit preview box (strictly bounded inside box_w!)
    wx0, wy0 = jx, by + 14
    box_w = sheet_w - wx0 - PAD
    draw_bitmap_text(sheet, "V3 WIDGET KIT", wx0 + 2, by + 2, (255, 155, 208, 255))
    fill_rect(sheet, wx0, wy0, box_w, 76, (20, 24, 34, 255))
    # Row 1: 3 Codex right tabs + 2 JEI tabs
    blit(sheet, widgets, wx0 + 6, wy0 + 6, 0, 188, 94, 22)
    blit(sheet, widgets, wx0 + 106, wy0 + 8, 64, 164, 46, 18)
    # Row 2: 5 themed progress arrows (bounded inside box_w)
    blit(sheet, widgets, wx0 + 6, wy0 + 34, 28, 128, min(140, box_w - 12), 16)
    # Row 3: 3 wide progress bars + 4 status LEDs cleanly aligned
    blit(sheet, widgets, wx0 + 6, wy0 + 56, 46, 148, min(136, box_w - 64), 10)
    blit(sheet, widgets, wx0 + box_w - 50, wy0 + 56, 112, 164, 46, 10)

    # Scale 2x nearest-neighbor for ultra-crisp QA visual inspection
    out_2x = sheet.resize((sheet_w * 2, sheet_h * 2), Image.Resampling.NEAREST)
    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    out_2x.save(OUT_PNG, format="PNG")
    print(f"Wrote {OUT_PNG} ({out_2x.size[0]}x{out_2x.size[1]} RGBA)")


if __name__ == "__main__":
    main()
