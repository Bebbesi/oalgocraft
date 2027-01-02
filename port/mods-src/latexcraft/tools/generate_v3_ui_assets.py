#!/usr/bin/env python3
"""
Generates the LatexCraft V3 Shared UI Design System sprite atlases:
  - assets/latexcraft/textures/gui/v3/widgets.png       (256x256 RGBA)
  - assets/latexcraft/textures/gui/v3/panel_base.png    (256x256 RGBA)
  - assets/latexcraft/textures/gui/v3/jei_cards.png     (256x256 RGBA)
  - assets/latexcraft/textures/gui/v3/machine_badges.png (128x128 RGBA)

Palette: Dark-obsidian / gloss-latex / brushed-steel / neon-accent studio aesthetic.
Every UV origin matches LatexUiKit.java constants 1:1.
"""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "src" / "main" / "resources" / "assets" / "latexcraft" / "textures" / "gui" / "v3"

# Core Studio Palette (R, G, B, A)
C_TRANSPARENT = (0, 0, 0, 0)
C_OUTER_DARK  = (10, 12, 17, 255)
C_BEVEL_HI    = (74, 83, 102, 255)
C_BEVEL_MID   = (52, 59, 74, 255)
C_BEVEL_LO    = (22, 25, 34, 255)
C_PANEL_BG    = (34, 38, 48, 255)
C_PANEL_BG2   = (30, 34, 43, 255)
C_HEADER_TOP  = (48, 54, 68, 255)
C_HEADER_BOT  = (38, 43, 54, 255)
C_CHAMBER_BG  = (16, 19, 26, 255)
C_SLOT_BG     = (19, 22, 29, 255)
C_SLOT_SHADE  = (11, 13, 18, 255)
C_SLOT_HI     = (64, 72, 88, 255)
C_STEEL_BRIGHT = (138, 150, 172, 255)
C_STEEL_MID    = (94, 104, 124, 255)
C_STEEL_DARK   = (42, 47, 58, 255)

# Accents
C_MAGENTA      = (226, 68, 148, 255)
C_MAGENTA_HI   = (255, 166, 214, 255)
C_MAGENTA_LO   = (128, 28, 82, 255)

C_CRIMSON      = (236, 64, 52, 255)
C_CRIMSON_HI   = (255, 176, 92, 255)
C_CRIMSON_LO   = (128, 22, 20, 255)

C_CYAN         = (62, 224, 246, 255)
C_CYAN_HI      = (196, 252, 255, 255)
C_CYAN_LO      = (22, 108, 136, 255)

C_AMBER        = (244, 174, 58, 255)
C_AMBER_HI     = (255, 232, 152, 255)
C_AMBER_LO     = (138, 82, 20, 255)

C_VIOLET       = (178, 92, 248, 255)
C_VIOLET_HI    = (228, 186, 255, 255)
C_VIOLET_LO    = (86, 36, 138, 255)

C_EMERALD      = (72, 228, 148, 255)
C_EMERALD_LO   = (24, 114, 72, 255)


def blend(dst: tuple[int, int, int, int], src: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    sa = src[3] / 255.0
    da = dst[3] / 255.0
    out_a = sa + da * (1.0 - sa)
    if out_a <= 0:
        return (0, 0, 0, 0)
    r = int(round((src[0] * sa + dst[0] * da * (1.0 - sa)) / out_a))
    g = int(round((src[1] * sa + dst[1] * da * (1.0 - sa)) / out_a))
    b = int(round((src[2] * sa + dst[2] * da * (1.0 - sa)) / out_a))
    return (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)), int(round(out_a * 255)))


def put(px, x: int, y: int, col: tuple[int, int, int, int], w: int, h: int) -> None:
    if 0 <= x < w and 0 <= y < h:
        if col[3] == 255:
            px[x, y] = col
        elif col[3] > 0:
            px[x, y] = blend(px[x, y], col)


def fill_rect(px, x0: int, y0: int, rw: int, rh: int, col: tuple[int, int, int, int], w: int, h: int) -> None:
    for yy in range(y0, y0 + rh):
        for xx in range(x0, x0 + rw):
            put(px, xx, yy, col, w, h)


def lerp_color(c0: tuple[int, int, int, int], c1: tuple[int, int, int, int], t: float) -> tuple[int, int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * t)),
        int(round(c0[1] + (c1[1] - c0[1]) * t)),
        int(round(c0[2] + (c1[2] - c0[2]) * t)),
        int(round(c0[3] + (c1[3] - c0[3]) * t)),
    )


def draw_rivet(px, x: int, y: int, w: int, h: int) -> None:
    """3x3 brushed steel industrial rivet."""
    put(px, x, y, C_STEEL_BRIGHT, w, h)
    put(px, x + 1, y, C_STEEL_MID, w, h)
    put(px, x + 2, y, C_STEEL_DARK, w, h)
    put(px, x, y + 1, C_STEEL_MID, w, h)
    put(px, x + 1, y + 1, (112, 124, 144, 255), w, h)
    put(px, x + 2, y + 1, C_OUTER_DARK, w, h)
    put(px, x, y + 2, C_STEEL_DARK, w, h)
    put(px, x + 1, y + 2, C_OUTER_DARK, w, h)
    put(px, x + 2, y + 2, C_OUTER_DARK, w, h)


def draw_rounded_panel(
    px, x: int, y: int, pw: int, ph: int, w: int, h: int,
    bg_top: tuple[int, int, int, int],
    bg_bot: tuple[int, int, int, int],
    border_hi: tuple[int, int, int, int],
    border_lo: tuple[int, int, int, int],
    outer: tuple[int, int, int, int] = C_OUTER_DARK,
    rivets: bool = True,
    micro_grid: bool = True,
    gloss_top: bool = True,
) -> None:
    """Draws a crisp beveled dark-obsidian chassis with 1px chamfered corners."""
    for yy in range(ph):
        t = yy / max(1, ph - 1)
        base_col = lerp_color(bg_top, bg_bot, t)
        for xx in range(pw):
            # 1px chamfered corners
            if (xx == 0 or xx == pw - 1) and (yy == 0 or yy == ph - 1):
                continue
            gx, gy = x + xx, y + yy
            if xx == 0 or xx == pw - 1 or yy == 0 or yy == ph - 1:
                put(px, gx, gy, outer, w, h)
            elif (xx == 1 and yy == 1) or (xx == pw - 2 and yy == 1) or (xx == 1 and yy == ph - 2) or (xx == pw - 2 and yy == ph - 2):
                put(px, gx, gy, outer, w, h)
            elif yy == 1 or xx == 1:
                put(px, gx, gy, border_hi, w, h)
            elif yy == ph - 2 or xx == pw - 2:
                put(px, gx, gy, border_lo, w, h)
            else:
                col = base_col
                if micro_grid and ((xx % 4 == 0) ^ (yy % 4 == 0)):
                    col = (max(0, col[0] - 2), max(0, col[1] - 2), max(0, col[2] - 2), col[3])
                put(px, gx, gy, col, w, h)

    if gloss_top and pw > 8:
        for xx in range(3, pw - 3):
            put(px, x + xx, y + 2, (255, 255, 255, 24), w, h)

    if rivets and pw >= 20 and ph >= 20:
        draw_rivet(px, x + 3, y + 3, w, h)
        draw_rivet(px, x + pw - 6, y + 3, w, h)
        draw_rivet(px, x + 3, y + ph - 6, w, h)
        draw_rivet(px, x + pw - 6, y + ph - 6, w, h)


def draw_recessed_slot(
    px, x: int, y: int, sw: int, sh: int, w: int, h: int,
    accent: tuple[int, int, int, int] | None = None,
    double_steel: bool = False,
    watermark: str | None = None,
) -> None:
    """Draws a recessed obsidian item slot (18x18 standard or 26x26 output pedestal)."""
    if double_steel:
        # Outer steel bezel
        fill_rect(px, x, y, sw, sh, C_STEEL_DARK, w, h)
        for xx in range(sw):
            put(px, x + xx, y, C_OUTER_DARK, w, h)
            put(px, x + xx, y + sh - 1, C_STEEL_MID, w, h)
        for yy in range(sh):
            put(px, x, y + yy, C_OUTER_DARK, w, h)
            put(px, x + sw - 1, y + yy, C_STEEL_MID, w, h)
        # Corner highlight pips
        for cx, cy in [(x + 1, y + 1), (x + sw - 2, y + 1), (x + 1, y + sh - 2), (x + sw - 2, y + sh - 2)]:
            put(px, cx, cy, C_STEEL_BRIGHT, w, h)
        # Inner recessed 18x18 well at +4,+4
        ix, iy, iw, ih = x + 4, y + 4, sw - 8, sh - 8
        fill_rect(px, ix, iy, iw, ih, C_SLOT_BG, w, h)
        for xx in range(iw):
            put(px, ix + xx, iy, C_SLOT_SHADE, w, h)
            put(px, ix + xx, iy + ih - 1, C_SLOT_HI, w, h)
        for yy in range(ih):
            put(px, ix, iy + yy, C_SLOT_SHADE, w, h)
            put(px, ix + iw - 1, iy + yy, C_SLOT_HI, w, h)
        # Subtle diagonal gloss sheen
        for d in range(3, iw - 3):
            put(px, ix + d, iy + 2, (255, 255, 255, 16), w, h)
        return

    fill_rect(px, x, y, sw, sh, C_SLOT_BG, w, h)
    # Recessed top/left shadow, bottom/right specular lip
    for xx in range(sw):
        put(px, x + xx, y, C_SLOT_SHADE, w, h)
        put(px, x + xx, y + sh - 1, C_SLOT_HI, w, h)
    for yy in range(sh):
        put(px, x, y + yy, C_SLOT_SHADE, w, h)
        put(px, x + sw - 1, y + yy, C_SLOT_HI, w, h)
    # Soft inner ambient occlusion
    for xx in range(1, sw - 1):
        put(px, x + xx, y + 1, (8, 10, 14, 120), w, h)
    for yy in range(1, sh - 1):
        put(px, x + 1, y + yy, (8, 10, 14, 100), w, h)

    if accent is not None:
        a_dim = (accent[0], accent[1], accent[2], 170)
        a_soft = (accent[0], accent[1], accent[2], 70)
        # 2px corner brackets
        for cx, cy in [(x + 1, y + 1), (x + sw - 2, y + 1), (x + 1, y + sh - 2), (x + sw - 2, y + sh - 2)]:
            put(px, cx, cy, a_dim, w, h)
        put(px, x + 2, y + 1, a_soft, w, h)
        put(px, x + 1, y + 2, a_soft, w, h)
        put(px, x + sw - 3, y + 1, a_soft, w, h)
        put(px, x + sw - 2, y + 2, a_soft, w, h)

    if watermark == "catalyst":
        wm = (178, 92, 248, 42)
        cx, cy = x + sw // 2, y + sh // 2
        for dy in range(-4, 5):
            span = 4 - abs(dy)
            for dx in range(-span, span + 1):
                if abs(dx) == span or abs(dy) <= 1:
                    put(px, cx + dx, cy + dy, wm, w, h)
    elif watermark == "fuel":
        wm = (244, 152, 54, 48)
        cx, cy = x + sw // 2, y + sh // 2 + 1
        pts = [(0, -4), (-1, -3), (0, -3), (1, -3), (-2, -1), (-1, -1), (0, -1), (1, -1), (2, -1),
               (-2, 0), (-1, 0), (1, 0), (2, 0), (-2, 1), (-1, 1), (0, 1), (1, 1), (2, 1), (-1, 2), (0, 2), (1, 2)]
        for dx, dy in pts:
            put(px, cx + dx, cy + dy, wm, w, h)
    elif watermark == "fluid":
        wm = (62, 224, 246, 48)
        cx, cy = x + sw // 2, y + sh // 2
        for dy in range(-4, 5):
            r = 0 if dy == -4 else (1 if dy == -3 else (2 if dy <= -1 else (3 if dy <= 2 else (2 if dy == 3 else 1))))
            for dx in range(-r, r + 1):
                put(px, cx + dx, cy + dy, wm, w, h)
    elif watermark == "upgrade":
        wm = (62, 224, 246, 45)
        cx, cy = x + sw // 2, y + sh // 2
        for d in range(-3, 4):
            put(px, cx + d, cy, wm, w, h)
            put(px, cx, cy + d, wm, w, h)
    elif watermark == "armor":
        wm = (244, 198, 92, 48)
        cx, cy = x + sw // 2, y + sh // 2
        for dy in range(-3, 4):
            half = 3 if dy <= 0 else (3 - dy)
            for dx in range(-half, half + 1):
                if abs(dx) == half or dy == -3:
                    put(px, cx + dx, cy + dy, wm, w, h)


def draw_fluid_strip(px, x: int, y: int, fw: int, fh: int, w: int, h: int, kind: str) -> None:
    """Draws a 16x52 periodic (10px vertical period) rich liquid texture for tank gauges."""
    for yy in range(fh):
        # Strictly periodic over 10px for seamless scrolling
        phase = (yy % 10) / 10.0 * math.tau
        for xx in range(fw):
            nx = xx / max(1, fw - 1)
            cyl = math.sin(nx * math.pi)  # cylindrical shading 0 at edges -> 1 in center
            wave = 0.5 + 0.5 * math.sin(phase + nx * 2.4)
            spec = max(0.0, 1.0 - abs(nx - 0.28) * 5.2)

            if kind == "creamy_latex":
                r = int(212 + 30 * cyl + 10 * wave + 14 * spec)
                g = int(204 + 28 * cyl + 10 * wave + 14 * spec)
                b = int(190 + 26 * cyl + 10 * wave + 16 * spec)
            elif kind == "molten_latex":
                # Pitch-black glossy obsidian latex with glowing crimson-amber lava veins!
                vein = math.sin(phase * 1.0 + math.sin(nx * math.pi * 2.2) * 2.0)
                vein_hot = max(0.0, (vein - 0.55) / 0.45)
                vein_core = max(0.0, (vein - 0.80) / 0.20)
                r = int(16 + 18 * cyl + 215 * vein_hot + 25 * vein_core + 28 * spec)
                g = int(12 + 10 * cyl + 54 * vein_hot + 135 * vein_core + 14 * spec)
                b = int(20 + 16 * cyl + 32 * vein_hot + 20 * vein_core + 24 * spec)
            elif kind == "bio_gel":
                r = int(18 + 24 * cyl + 32 * wave + 90 * spec)
                g = int(146 + 68 * cyl + 28 * wave + 40 * spec)
                b = int(168 + 64 * cyl + 22 * wave + 30 * spec)
            elif kind == "black_latex":
                r = int(18 + 22 * cyl + 8 * wave + 56 * spec)
                g = int(20 + 25 * cyl + 10 * wave + 62 * spec)
                b = int(28 + 34 * cyl + 14 * wave + 76 * spec)
            else:  # violet_goo
                r = int(106 + 62 * cyl + 26 * wave + 54 * spec)
                g = int(32 + 24 * cyl + 18 * wave + 46 * spec)
                b = int(156 + 68 * cyl + 26 * wave + 42 * spec)

            col = (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)), 255)
            put(px, x + xx, y + yy, col, w, h)


def draw_arrow(
    px, x: int, y: int, aw: int, ah: int, w: int, h: int,
    c_lo: tuple[int, int, int, int],
    c_mid: tuple[int, int, int, int],
    c_hi: tuple[int, int, int, int],
    empty: bool = False,
) -> None:
    """Draws a crisp 26x16 industrial progress arrow (shaft + sharp arrowhead)."""
    cy = ah // 2
    shaft_end = aw - 9
    for yy in range(ah):
        dy = abs(yy - cy)
        for xx in range(aw):
            in_shaft = (1 <= xx <= shaft_end) and (dy <= 3)
            head_x = xx - shaft_end
            in_head = (0 <= head_x <= 7) and (dy <= (7 - head_x))
            if not (in_shaft or in_head):
                continue
            # Border detection
            is_border = (
                (in_shaft and (xx == 1 or dy == 3))
                or (in_head and (dy == (7 - head_x) or (head_x == 0 and dy > 3)))
            )
            if empty:
                col = (14, 16, 22, 255) if is_border else (26, 30, 39, 255)
                if not is_border and yy == cy - 2:
                    col = (36, 41, 52, 255)
            else:
                t = xx / max(1, aw - 1)
                if is_border:
                    col = lerp_color(c_lo, c_mid, 0.35)
                else:
                    base = lerp_color(c_lo, c_mid, 0.45 + 0.55 * t)
                    if yy <= cy - 1:
                        col = lerp_color(base, c_hi, 0.55 if yy == cy - 2 else 0.28)
                    elif yy >= cy + 2:
                        col = lerp_color(base, c_lo, 0.40)
                    else:
                        col = base
            put(px, x + xx, y + yy, col, w, h)


def draw_wide_bar(
    px, x: int, y: int, bw: int, bh: int, w: int, h: int,
    c_lo: tuple[int, int, int, int],
    c_mid: tuple[int, int, int, int],
    c_hi: tuple[int, int, int, int],
    empty: bool = False,
) -> None:
    """Draws a 44x10 recessed horizontal progress bar."""
    for yy in range(bh):
        for xx in range(bw):
            if (xx == 0 or xx == bw - 1) and (yy == 0 or yy == bh - 1):
                continue
            border = xx == 0 or xx == bw - 1 or yy == 0 or yy == bh - 1
            if empty:
                if border:
                    col = C_SLOT_SHADE if (yy == 0 or xx == 0) else C_SLOT_HI
                else:
                    col = C_CHAMBER_BG
                    if xx % 6 == 0:
                        col = (24, 28, 38, 255)
            else:
                if border:
                    col = c_lo
                else:
                    t = xx / max(1, bw - 1)
                    base = lerp_color(c_lo, c_mid, 0.35 + 0.65 * t)
                    if yy == 1 or yy == 2:
                        col = lerp_color(base, c_hi, 0.60 if yy == 1 else 0.28)
                    elif yy >= bh - 3:
                        col = lerp_color(base, c_lo, 0.45)
                    else:
                        col = base
            put(px, x + xx, y + yy, col, w, h)


def draw_flame(
    px, x: int, y: int, w: int, h: int,
    outer: tuple[int, int, int, int],
    mid: tuple[int, int, int, int],
    core: tuple[int, int, int, int],
    empty: bool = False,
) -> None:
    """14x14 crisp teardrop thermal flame icon."""
    mask = [
        "......11......",
        ".....111......",
        ".....1211.....",
        "....112211....",
        "...11222111...",
        "..112232211...",
        "..1223332211..",
        ".11233333211..",
        ".12233333221..",
        ".12233333221..",
        "..122333221...",
        "..112222211...",
        "...1112111....",
        ".....1111.....",
    ]
    for ry, row in enumerate(mask):
        for rx, ch in enumerate(row):
            if ch == ".":
                continue
            if empty:
                col = (22, 26, 35, 255) if ch == "1" else (16, 19, 26, 255)
            else:
                col = outer if ch == "1" else (mid if ch == "2" else core)
            put(px, x + rx, y + ry, col, w, h)


def draw_circular_dial(px, x: int, y: int, size: int, w: int, h: int, mode: str) -> None:
    """28x28 brushed-steel circular pressure dial or centrifuge stator."""
    cx = (size - 1) / 2.0
    cy = (size - 1) / 2.0
    r_outer = size / 2.0 - 0.5
    for yy in range(size):
        for xx in range(size):
            dx = xx - cx
            dy = yy - cy
            dist = math.hypot(dx, dy)
            if dist > r_outer:
                continue
            angle = math.atan2(dy, dx)  # -pi..pi
            if mode == "glass":
                if dist < r_outer - 2.0:
                    # Top-left curved glass specular highlight
                    if dx < 2 and dy < -2 and dist > r_outer - 7.5:
                        alpha = int(max(0, min(90, (1.0 - abs(dist - (r_outer - 4.8)) / 2.8) * 85)))
                        put(px, x + xx, y + yy, (220, 238, 255, alpha), w, h)
                continue

            if dist > r_outer - 1.2:
                col = C_OUTER_DARK
            elif dist > r_outer - 3.2:
                # Brushed steel bezel lit from top-left
                shade = 0.5 - 0.5 * math.cos(angle + math.pi * 0.75)
                col = lerp_color(C_STEEL_DARK, C_STEEL_BRIGHT, shade)
            elif dist > r_outer - 4.2:
                col = C_OUTER_DARK
            else:
                col = C_CHAMBER_BG
                if mode == "pressure":
                    # Calibrated arc from 135 deg (bottom-left) clockwise to 45 deg (bottom-right)
                    # Convert angle to degrees in [0, 360)
                    deg = (math.degrees(angle) + 360.0) % 360.0
                    # Arc sweeps deg 135 -> 360 -> 45 (total 270 deg)
                    in_arc = (deg >= 135.0) or (deg <= 45.0)
                    if in_arc and (r_outer - 7.2 <= dist <= r_outer - 5.0):
                        arc_pos = (deg - 135.0) if deg >= 135.0 else (deg + 225.0)
                        frac = arc_pos / 270.0
                        if frac < 0.55:
                            col = (44, 178, 118, 255)
                        elif frac < 0.80:
                            col = (224, 162, 46, 255)
                        else:
                            col = (224, 58, 56, 255)
                    # Center pivot boss
                    if dist <= 2.3:
                        col = C_STEEL_MID
                elif mode == "rotor":
                    # 4-quadrant stator chamber markings
                    if abs(dist - (r_outer - 6.0)) < 0.75:
                        col = (54, 62, 82, 255)
                    if (abs(dx) < 0.8 or abs(dy) < 0.8) and dist > 3.5:
                        col = (34, 40, 54, 255)
                    if dist <= 2.6:
                        col = C_VIOLET_LO
            put(px, x + xx, y + yy, col, w, h)


def draw_jei_tab(px, x: int, y: int, w: int, h: int, hovered: bool) -> None:
    """22x18 crisp JEI recipe-click button tab with miniature book/recipe icon."""
    tw, th = 22, 18
    border_hi = C_MAGENTA if hovered else C_BEVEL_HI
    bg_top = (52, 34, 56, 255) if hovered else (38, 43, 55, 255)
    bg_bot = (30, 22, 36, 255) if hovered else (24, 28, 36, 255)
    draw_rounded_panel(px, x, y, tw, th, w, h, bg_top, bg_bot, border_hi, C_BEVEL_LO, rivets=False, micro_grid=False)
    # Miniature "R" / Recipe Grid 3x3 micro-icon + arrow inside
    dot_col = C_MAGENTA_HI if hovered else C_STEEL_BRIGHT
    for ry in range(3):
        for rx in range(3):
            put(px, x + 4 + rx * 2, y + 5 + ry * 3, dot_col, w, h)
            put(px, x + 5 + rx * 2, y + 5 + ry * 3, dot_col, w, h)
            put(px, x + 4 + rx * 2, y + 6 + ry * 3, C_STEEL_MID, w, h)
    # Tiny arrow on right side of icon
    arr_col = C_CYAN_HI if hovered else C_MAGENTA
    for ax in range(12, 17):
        put(px, x + ax, y + 8, arr_col, w, h)
        put(px, x + ax, y + 9, arr_col, w, h)
    put(px, x + 15, y + 7, arr_col, w, h)
    put(px, x + 15, y + 10, arr_col, w, h)
    put(px, x + 17, y + 8, C_MAGENTA_HI, w, h)


def draw_led(px, x: int, y: int, w: int, h: int, core: tuple[int, int, int, int], rim: tuple[int, int, int, int]) -> None:
    """10x10 industrial status LED."""
    cx, cy = 4.5, 4.5
    for yy in range(10):
        for xx in range(10):
            d = math.hypot(xx - cx, yy - cy)
            if d > 4.6:
                continue
            if d > 3.6:
                col = C_OUTER_DARK
            elif d > 2.7:
                col = C_STEEL_MID if (xx + yy < 9) else C_STEEL_DARK
            elif d > 1.8:
                col = rim
            else:
                col = core
            put(px, x + xx, y + yy, col, w, h)
    put(px, x + 3, y + 3, (255, 255, 255, 190), w, h)


def draw_right_codex_tab(px, x: int, y: int, tw: int, th: int, w: int, h: int, state: str) -> None:
    """Beveled right-spine bookmark tab matching left tabs in latex_codex.png."""
    if state == "idle":
        bg_top, bg_bot, rim_hi, rim_lo = (26, 30, 44, 255), (18, 21, 32, 255), (62, 70, 94, 255), (14, 16, 24, 255)
    elif state == "hover":
        bg_top, bg_bot, rim_hi, rim_lo = (40, 46, 66, 255), (28, 33, 48, 255), (96, 108, 140, 255), (20, 23, 34, 255)
    else:
        bg_top, bg_bot, rim_hi, rim_lo = (52, 60, 84, 255), (36, 42, 60, 255), (130, 144, 184, 255), (24, 28, 42, 255)

    for yy in range(th):
        col_bg = lerp_color(bg_top, bg_bot, yy / max(1, th - 1))
        for xx in range(tw):
            # Rounded right corners only (flush on left against book spine)
            if xx == tw - 1 and (yy == 0 or yy == th - 1):
                continue
            if xx == tw - 2 and (yy == 0 or yy == th - 1):
                put(px, x + xx, y + yy, C_OUTER_DARK, w, h)
                continue
            if yy == 0 or yy == th - 1 or xx == tw - 1:
                put(px, x + xx, y + yy, C_OUTER_DARK, w, h)
            elif yy == 1:
                put(px, x + xx, y + yy, rim_hi, w, h)
            elif yy == th - 2 or xx == tw - 2:
                put(px, x + xx, y + yy, rim_lo, w, h)
            else:
                put(px, x + xx, y + yy, col_bg, w, h)
    # Gloss specular strip
    for xx in range(2, tw - 4):
        put(px, x + xx, y + 2, (255, 255, 255, 28), w, h)


def draw_small_icon(px, x: int, y: int, w: int, h: int, kind: str) -> None:
    """12x12 crisp vector-pixel icons."""
    patterns = {
        "plus": (
            C_STEEL_BRIGHT,
            [
                "............",
                ".....11.....",
                ".....11.....",
                ".....11.....",
                ".....11.....",
                ".1111111111.",
                ".1111111111.",
                ".....11.....",
                ".....11.....",
                ".....11.....",
                ".....11.....",
                "............",
            ],
        ),
        "drop": (
            C_CYAN,
            [
                ".....11.....",
                ".....11.....",
                "....1111....",
                "...112111...",
                "..11221111..",
                "..12211111..",
                ".1121111111.",
                ".1111111111.",
                ".1111111111.",
                "..11111111..",
                "...111111...",
                "............",
            ],
        ),
        "bolt": (
            C_CYAN_HI,
            [
                "......111...",
                ".....111....",
                "....111.....",
                "...1111.....",
                "..11111111..",
                "..11111111..",
                ".....1111...",
                ".....111....",
                "....111.....",
                "...111......",
                "..11........",
                "............",
            ],
        ),
        "psi": (
            C_AMBER,
            [
                "...111111...",
                "..1......1..",
                ".1..1111..1.",
                ".1.1....1.1.",
                ".1...22...1.",
                ".1..2222..1.",
                ".1...22...1.",
                ".1........1.",
                "..1......1..",
                "...111111...",
                ".....11.....",
                "....1111....",
            ],
        ),
        "gear": (
            C_VIOLET_HI,
            [
                ".....11.....",
                "..1..11..1..",
                ".1111111111.",
                "..11....11..",
                "..1..22..1..",
                "111.2222.111",
                "111.2222.111",
                "..1..22..1..",
                "..11....11..",
                ".1111111111.",
                "..1..11..1..",
                ".....11.....",
            ],
        ),
    }
    base_col, grid = patterns[kind]
    hi_col = (255, 255, 255, 220)
    for ry, row in enumerate(grid):
        for rx, ch in enumerate(row):
            if ch == "1":
                put(px, x + rx, y + ry, base_col, w, h)
            elif ch == "2":
                put(px, x + rx, y + ry, hi_col, w, h)


def build_widgets_atlas() -> Image.Image:
    W, H = 256, 256
    img = Image.new("RGBA", (W, H), C_TRANSPARENT)
    px = img.load()

    # 1. Nine-slice panels (y=0, 32x32 each, border=8)
    draw_rounded_panel(px, 0, 0, 32, 32, W, H, (40, 45, 58, 255), (28, 32, 41, 255), C_BEVEL_HI, C_BEVEL_LO, rivets=True)
    draw_rounded_panel(px, 32, 0, 32, 32, W, H, (17, 20, 28, 255), (13, 15, 22, 255), C_SLOT_SHADE, C_SLOT_HI, rivets=False, gloss_top=False)
    draw_rounded_panel(px, 64, 0, 32, 32, W, H, C_HEADER_TOP, C_HEADER_BOT, C_STEEL_MID, C_OUTER_DARK, rivets=False)
    draw_rounded_panel(px, 96, 0, 32, 32, W, H, (20, 22, 32, 244), (13, 15, 23, 244), C_MAGENTA_LO, C_OUTER_DARK, rivets=False)

    # 2. Item Slots (y=36)
    draw_recessed_slot(px, 0, 36, 18, 18, W, H)
    draw_recessed_slot(px, 20, 36, 26, 26, W, H, double_steel=True)
    draw_recessed_slot(px, 48, 36, 18, 18, W, H, accent=C_VIOLET, watermark="catalyst")
    draw_recessed_slot(px, 68, 36, 18, 18, W, H, accent=C_AMBER, watermark="fuel")
    draw_recessed_slot(px, 88, 36, 18, 18, W, H, accent=C_CYAN, watermark="fluid")
    draw_recessed_slot(px, 108, 36, 18, 18, W, H, accent=C_CYAN, watermark="upgrade")
    draw_recessed_slot(px, 128, 36, 18, 18, W, H, accent=C_AMBER, watermark="armor")
    # Slot hover gloss overlay (148, 36, 18, 18)
    for yy in range(18):
        for xx in range(18):
            border = xx == 0 or xx == 17 or yy == 0 or yy == 17
            put(px, 148 + xx, 36 + yy, (255, 198, 232, 165) if border else (255, 255, 255, 36), W, H)

    # 3. Fluid Tanks (y=68): frame (0,68,18,54), glass overlay (20,68,18,54), 5 fluid fills (16x52)
    draw_recessed_slot(px, 0, 68, 18, 54, W, H)
    # Brushed steel tank end-caps
    fill_rect(px, 1, 68, 16, 1, C_STEEL_MID, W, H)
    fill_rect(px, 1, 121, 16, 1, C_STEEL_BRIGHT, W, H)

    # Glass overlay (20, 68, 18, 54)
    for yy in range(1, 53):
        # Left glossy specular glass reflection streak
        put(px, 20 + 2, 68 + yy, (255, 255, 255, 58), W, H)
        put(px, 20 + 3, 68 + yy, (255, 255, 255, 24), W, H)
        put(px, 20 + 15, 68 + yy, (0, 0, 0, 48), W, H)
    # Etched 25/50/75% graduation meniscus ticks
    for q in (1, 2, 3):
        ty = 68 + 1 + (52 * q) // 4
        tw = 8 if q == 2 else 5
        fill_rect(px, 21, ty, tw, 1, (38, 44, 58, 185), W, H)
        fill_rect(px, 21, ty + 1, tw - 1, 1, (255, 255, 255, 68), W, H)

    draw_fluid_strip(px, 40, 68, 16, 52, W, H, "creamy_latex")
    draw_fluid_strip(px, 58, 68, 16, 52, W, H, "molten_latex")
    draw_fluid_strip(px, 76, 68, 16, 52, W, H, "bio_gel")
    draw_fluid_strip(px, 94, 68, 16, 52, W, H, "black_latex")
    draw_fluid_strip(px, 112, 68, 16, 52, W, H, "violet_goo")

    # 4. Energy & Pressure vertical bars + Circular Dials (y=68, x>=132)
    draw_recessed_slot(px, 132, 68, 10, 54, W, H)
    # Electric cyan energy fill (144, 68, 8, 52)
    for yy in range(52):
        wave = 0.5 + 0.5 * math.sin((yy % 8) / 8.0 * math.tau)
        for xx in range(8):
            cyl = math.sin((xx / 7.0) * math.pi)
            r = int(20 + 68 * cyl + 24 * wave)
            g = int(166 + 68 * cyl + 16 * wave)
            b = int(214 + 38 * cyl)
            put(px, 144 + xx, 68 + yy, (min(255, r), min(255, g), min(255, b), 255), W, H)

    # Pressure bar frame (154, 68, 12, 54) with redline zone markers on top 12px
    draw_recessed_slot(px, 154, 68, 12, 54, W, H)
    for ry in range(70, 82, 3):
        put(px, 155, ry, (236, 64, 52, 160), W, H)
        put(px, 164, ry, (236, 64, 52, 160), W, H)
    # Pressure gradient fill (168, 68, 10, 52) — emerald bottom -> amber mid -> crimson top
    for yy in range(52):
        t = 1.0 - (yy / 51.0)  # 0 bottom -> 1 top
        if t < 0.55:
            base = lerp_color(C_EMERALD_LO, C_EMERALD, t / 0.55)
        elif t < 0.80:
            base = lerp_color(C_EMERALD, C_AMBER, (t - 0.55) / 0.25)
        else:
            base = lerp_color(C_AMBER, C_CRIMSON, (t - 0.80) / 0.20)
        for xx in range(10):
            cyl = 0.65 + 0.35 * math.sin((xx / 9.0) * math.pi)
            spec = 38 if xx == 2 else 0
            col = (
                min(255, int(base[0] * cyl) + spec),
                min(255, int(base[1] * cyl) + spec),
                min(255, int(base[2] * cyl) + spec),
                255,
            )
            put(px, 168 + xx, 68 + yy, col, W, H)

    # Circular dials (28x28)
    draw_circular_dial(px, 180, 68, 28, W, H, "pressure")
    draw_circular_dial(px, 210, 68, 28, W, H, "rotor")
    draw_circular_dial(px, 180, 98, 28, W, H, "glass")

    # 5. Progress Arrows (y=128, 26x16 each)
    draw_arrow(px, 0, 128, 26, 16, W, H, C_CHAMBER_BG, C_CHAMBER_BG, C_CHAMBER_BG, empty=True)
    draw_arrow(px, 28, 128, 26, 16, W, H, C_MAGENTA_LO, C_MAGENTA, C_MAGENTA_HI)
    draw_arrow(px, 56, 128, 26, 16, W, H, C_CRIMSON_LO, C_CRIMSON, C_CRIMSON_HI)
    draw_arrow(px, 84, 128, 26, 16, W, H, C_CYAN_LO, C_CYAN, C_CYAN_HI)
    draw_arrow(px, 112, 128, 26, 16, W, H, C_AMBER_LO, C_AMBER, C_AMBER_HI)
    draw_arrow(px, 140, 128, 26, 16, W, H, C_VIOLET_LO, C_VIOLET, C_VIOLET_HI)

    # 6. Wide Progress Bars (y=148, 44x10 each)
    draw_wide_bar(px, 0, 148, 44, 10, W, H, C_CHAMBER_BG, C_CHAMBER_BG, C_CHAMBER_BG, empty=True)
    draw_wide_bar(px, 46, 148, 44, 10, W, H, C_MAGENTA_LO, C_MAGENTA, C_MAGENTA_HI)
    draw_wide_bar(px, 92, 148, 44, 10, W, H, C_CRIMSON_LO, C_CRIMSON, C_CRIMSON_HI)
    draw_wide_bar(px, 138, 148, 44, 10, W, H, C_CYAN_LO, C_CYAN, C_CYAN_HI)
    draw_wide_bar(px, 184, 148, 44, 10, W, H, C_AMBER_LO, C_AMBER, C_AMBER_HI)

    # 7. Flames, JEI tabs, Status LEDs, Icons (y=164)
    draw_flame(px, 0, 164, W, H, C_CHAMBER_BG, C_CHAMBER_BG, C_CHAMBER_BG, empty=True)
    draw_flame(px, 16, 164, W, H, (226, 98, 24, 255), C_AMBER, (255, 248, 200, 255))
    draw_flame(px, 32, 164, W, H, (176, 22, 74, 255), C_CRIMSON, (255, 214, 148, 255))
    draw_flame(px, 48, 164, W, H, C_CYAN_LO, C_CYAN, (236, 255, 255, 255))

    draw_jei_tab(px, 64, 164, W, H, hovered=False)
    draw_jei_tab(px, 88, 164, W, H, hovered=True)

    draw_led(px, 112, 164, W, H, (74, 82, 98, 255), (42, 47, 58, 255))
    draw_led(px, 124, 164, W, H, (92, 248, 182, 255), C_EMERALD_LO)
    draw_led(px, 136, 164, W, H, C_AMBER_HI, C_AMBER_LO)
    draw_led(px, 148, 164, W, H, C_CRIMSON, C_CRIMSON_LO)

    draw_small_icon(px, 160, 164, W, H, "plus")
    draw_small_icon(px, 174, 164, W, H, "drop")
    draw_small_icon(px, 188, 164, W, H, "bolt")
    draw_small_icon(px, 202, 164, W, H, "psi")
    draw_small_icon(px, 216, 164, W, H, "gear")

    # 8. Codex Right-Side Bookmark Tabs (y=188)
    draw_right_codex_tab(px, 0, 188, 26, 22, W, H, "idle")
    draw_right_codex_tab(px, 32, 188, 28, 22, W, H, "hover")
    draw_right_codex_tab(px, 64, 188, 30, 22, W, H, "active")

    return img


def build_panel_base() -> Image.Image:
    """Standard 176x166 obsidian-steel machine chassis with standard player inventory slots at (8,84)."""
    W, H = 256, 256
    img = Image.new("RGBA", (W, H), C_TRANSPARENT)
    px = img.load()

    pw, ph = 176, 166
    draw_rounded_panel(px, 0, 0, pw, ph, W, H, (38, 43, 55, 255), (27, 31, 40, 255), C_BEVEL_HI, C_BEVEL_LO, rivets=True)

    # Header bar band (y=3..14)
    for yy in range(3, 14):
        col = lerp_color(C_HEADER_TOP, C_HEADER_BOT, (yy - 3) / 10.0)
        fill_rect(px, 8, yy, pw - 16, 1, col, W, H)
    # Clean header divider line
    fill_rect(px, 3, 14, pw - 6, 1, C_OUTER_DARK, W, H)
    fill_rect(px, 4, 15, pw - 8, 1, (64, 72, 90, 180), W, H)

    # Inventory divider rule at y=71..72
    fill_rect(px, 6, 71, pw - 12, 1, (18, 21, 28, 255), W, H)
    fill_rect(px, 6, 72, pw - 12, 1, (54, 61, 76, 255), W, H)

    # Standard 9x3 player inventory slots at (8,84) -> recessed well starts at (7,83)
    for row in range(3):
        for col in range(9):
            draw_recessed_slot(px, 7 + col * 18, 83 + row * 18, 18, 18, W, H)

    # Player hotbar (9 slots at y=142 -> well at y=141)
    for col in range(9):
        draw_recessed_slot(px, 7 + col * 18, 141, 18, 18, W, H)

    return img


def build_jei_cards() -> Image.Image:
    """256x256 JEI studio card backgrounds + widget sprites (pure IDrawable, dedicated-server safe)."""
    W, H = 256, 256
    img = Image.new("RGBA", (W, H), C_TRANSPARENT)
    px = img.load()

    # 1. Vulcanizer JEI Card (0, 0, 164, 70)
    draw_rounded_panel(px, 0, 0, 164, 70, W, H, (34, 39, 50, 255), (22, 26, 35, 255), C_BEVEL_HI, C_BEVEL_LO, rivets=False)
    # Glossy magenta top accent hairline
    fill_rect(px, 4, 2, 156, 1, (226, 68, 148, 180), W, H)
    # Recessed lower readout tray (y=46..65)
    draw_rounded_panel(px, 4, 46, 156, 20, W, H, (17, 20, 28, 255), (14, 17, 24, 255), C_SLOT_SHADE, C_SLOT_HI, rivets=False, micro_grid=False, gloss_top=False)
    # Pipe conduit connecting fluid slot (x=27,y=18) -> primary slot (x=36,y=18)
    fill_rect(px, 27, 16, 9, 4, C_OUTER_DARK, W, H)
    fill_rect(px, 27, 17, 9, 2, C_STEEL_MID, W, H)
    # Conduit connecting catalyst (x=78) -> arrow (x=88)
    fill_rect(px, 78, 16, 10, 4, C_OUTER_DARK, W, H)
    fill_rect(px, 78, 17, 10, 2, C_STEEL_MID, W, H)

    # 2. LatexTap JEI Card (0, 72, 186, 76) — generous width for EN & IT single-line rate readout
    draw_rounded_panel(px, 0, 72, 186, 76, W, H, (34, 39, 50, 255), (22, 26, 35, 255), C_BEVEL_HI, C_BEVEL_LO, rivets=False)
    # Glossy cyan top accent hairline
    fill_rect(px, 4, 74, 178, 1, (62, 224, 246, 180), W, H)
    # Recessed bottom info tray (y=107..144 -> rel y=35..72) — spacious 2-band text area
    draw_rounded_panel(px, 4, 107, 178, 37, W, H, (17, 20, 28, 255), (14, 17, 24, 255), C_SLOT_SHADE, C_SLOT_HI, rivets=False, micro_grid=False, gloss_top=False)
    # Subtle divider between rateLine and logHint inside tray (rel y=50 -> atlas y=122)
    fill_rect(px, 10, 122, 166, 1, (40, 46, 60, 180), W, H)

    # 3. Shared Generic V3 Machine JEI Card (0, 150, 168, 74)
    draw_rounded_panel(px, 0, 150, 168, 74, W, H, (34, 39, 50, 255), (22, 26, 35, 255), C_BEVEL_HI, C_BEVEL_LO, rivets=False)
    fill_rect(px, 4, 152, 160, 1, (178, 92, 248, 180), W, H)
    draw_rounded_panel(px, 4, 198, 160, 22, W, H, (17, 20, 28, 255), (14, 17, 24, 255), C_SLOT_SHADE, C_SLOT_HI, rivets=False, micro_grid=False, gloss_top=False)

    # 4. JEI Reusable Widget Drawables (x>=192)
    # Dark recessed input slot (192, 0, 18, 18)
    draw_recessed_slot(px, 192, 0, 18, 18, W, H)
    # Brushed steel output pedestal slot (192, 20, 26, 26)
    draw_recessed_slot(px, 192, 20, 26, 26, W, H, double_steel=True)
    # Fluid 16x16 slot glass overlay (192, 48, 16, 16)
    for yy in range(16):
        put(px, 193, 48 + yy, (255, 255, 255, 62), W, H)
        put(px, 194, 48 + yy, (255, 255, 255, 24), W, H)
    for qy in (4, 8, 12):
        tw = 6 if qy == 8 else 4
        fill_rect(px, 192, 48 + qy, tw, 1, (36, 42, 54, 185), W, H)
    # Empty & Filled curing arrows (192, 68, 26, 16) and (220, 68, 26, 16)
    draw_arrow(px, 192, 68, 26, 16, W, H, C_CHAMBER_BG, C_CHAMBER_BG, C_CHAMBER_BG, empty=True)
    draw_arrow(px, 220, 68, 26, 16, W, H, C_MAGENTA_LO, C_MAGENTA, C_MAGENTA_HI)
    # Empty & Filled cyan arrows for tapping/bio (192, 86, 26, 16) and (220, 86, 26, 16)
    draw_arrow(px, 192, 86, 26, 16, W, H, C_CHAMBER_BG, C_CHAMBER_BG, C_CHAMBER_BG, empty=True)
    draw_arrow(px, 220, 86, 26, 16, W, H, C_CYAN_LO, C_CYAN, C_CYAN_HI)
    # Empty & Filled flames (192, 106, 14, 14) and (208, 106, 14, 14)
    draw_flame(px, 192, 106, W, H, C_CHAMBER_BG, C_CHAMBER_BG, C_CHAMBER_BG, empty=True)
    draw_flame(px, 208, 106, W, H, (226, 98, 24, 255), C_AMBER, (255, 248, 200, 255))
    # Plus sign (226, 106, 12, 12)
    draw_small_icon(px, 226, 106, W, H, "plus")

    return img


def build_machine_badges() -> Image.Image:
    """128x128 sheet of 16x16 machine emblem icons (all 10 machines)."""
    W, H = 128, 128
    img = Image.new("RGBA", (W, H), C_TRANSPARENT)
    px = img.load()
    badges = [
        (0, 0, C_MAGENTA, "V"),     # 0: Legacy Vulcanizer
        (16, 0, C_MAGENTA_HI, "I"), # 1: Industrial Vulcanizer
        (32, 0, C_AMBER, "E"),      # 2: Polymer Extruder
        (48, 0, C_CRIMSON, "F"),    # 3: Molten Latex Foundry
        (64, 0, C_STEEL_BRIGHT, "L"), # 4: Steel-Rubber Laminator
        (80, 0, C_VIOLET, "C"),     # 5: Polymer Centrifuge
        (96, 0, C_CRIMSON_HI, "A"), # 6: Curing Autoclave
        (112, 0, C_CYAN, "B"),      # 7: Bio Resin Synthesizer
        (0, 16, C_VIOLET_HI, "N"),  # 8: Latex-Steel Infuser
        (16, 16, C_EMERALD, "K"),   # 9: Vacuum Condenser
    ]
    for bx, by, acc, _ in badges:
        draw_rounded_panel(px, bx, by, 16, 16, W, H, (26, 30, 42, 255), (16, 19, 26, 255), acc, C_OUTER_DARK, rivets=False, micro_grid=False)
        # Central glowing diamond core
        for dy in range(-3, 4):
            span = 3 - abs(dy)
            for dx in range(-span, span + 1):
                c = (255, 255, 255, 230) if (abs(dx) + abs(dy) <= 1) else acc
                put(px, bx + 8 + dx, by + 8 + dy, c, W, H)
    return img


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    outputs = {
        "widgets.png": build_widgets_atlas(),
        "panel_base.png": build_panel_base(),
        "jei_cards.png": build_jei_cards(),
        "machine_badges.png": build_machine_badges(),
    }
    for name, im in outputs.items():
        dest = OUT_DIR / name
        im.save(dest, format="PNG")
        print(f"Wrote {dest} ({im.size[0]}x{im.size[1]} {im.mode})")


if __name__ == "__main__":
    main()
