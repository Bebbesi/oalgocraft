#!/usr/bin/env python3
"""Generate original OalgoCraft pixel-art gear icons and worn armor atlases with Pillow."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "scripts" / "gear_spec.json"
AGE_SLUGS = [
    "primitive", "stone", "copper", "bronze", "wrought_iron", "medieval_steel",
    "arcane_steel", "industrial_steel", "voltaic", "irradiated", "titanium",
    "quantum", "celestial_gold", "dimensional", "abyssal", "singularity",
]
QUEST_AGE_KEYS = [
    "primitive", "stone", "copper", "bronze", "iron", "medieval",
    "renaissance", "industrial", "electrical", "atomic", "futuristic",
    "cosmic", "divine", "dimensional", "oblivion", "singularity",
]
# Per-Age body, highlight, shadow, outline, and accent colors.
PALETTES = [
    ("#A99670", "#E0D0A7", "#67563F", "#342D27", "#B6DDD2"),
    ("#7F8585", "#C1C3B6", "#4D5559", "#282F34", "#B9A47C"),
    ("#B9673D", "#F1B878", "#743D32", "#392B2A", "#FFE0A0"),
    ("#B78342", "#E7C77D", "#704B31", "#382D2A", "#F7E5AC"),
    ("#899097", "#D5D7D1", "#59636C", "#2B333A", "#EAF0EA"),
    ("#758491", "#C4CFD2", "#465563", "#252D39", "#D8E0E2"),
    ("#65658D", "#B9A6E5", "#45415F", "#24243C", "#75D8C8"),
    ("#697681", "#B7BEC1", "#394956", "#202B32", "#CA8C56"),
    ("#48A6A7", "#B2FAE3", "#28646F", "#183342", "#F6D75A"),
    ("#7C8950", "#D8DE72", "#50572F", "#292E25", "#B7F45A"),
    ("#648C9D", "#C9E6E7", "#37596D", "#233748", "#6FDED0"),
    ("#8065C7", "#D3B4FF", "#4A378A", "#261D50", "#72F2E3"),
    ("#D2A743", "#FFF0A0", "#8F5F2A", "#483527", "#FFFCE2"),
    ("#4E89AE", "#C5E7F5", "#344E9B", "#232B56", "#B991FF"),
    ("#40395E", "#9A83C7", "#28233F", "#171622", "#6F54A0"),
    ("#262638", "#7163A9", "#171722", "#0B0B12", "#74E5EF"),
]


def polygon(draw: ImageDraw.ImageDraw, points, colors):
    body, light, shadow, edge, accent = colors
    draw.polygon(points, fill=shadow, outline=edge)
    cx = sum(point[0] for point in points) / len(points)
    cy = sum(point[1] for point in points) / len(points)
    inner = [
        (round(cx + (x - cx) * 0.72), round(cy + (y - cy) * 0.72))
        for x, y in points
    ]
    draw.polygon(inner, fill=body)
    if len(points) >= 2:
        draw.line((points[0], points[1]), fill=light, width=1)


ARMOR_KINDS = ("helmet", "chestplate", "leggings", "boots")

# 16x16 pixel-art armor templates across 3 visual tiers (matching Armor.tier):
#   '.': transparent, 'O': outline, 'S': deep shadow, 'M': mid shadow,
#   'B': base body, 'L': light, 'H': highlight, 'W': peak gleam,
#   'A': accent, 'G': bright accent, 'V': dark interior / strap
ARMOR_TEMPLATES = {
    "helmet": {
        0: [
            "................",
            "................",
            "....OOOOOOOO....",
            "...OWHHHHLLBO...",
            "..OHHHLLLLBBMO..",
            "..OHLLBBBBBMMSO.",
            "..OLLLLBBBBBMSO.",
            "..OBOOOVVVOOOBO.",
            "..OBO......OBMO.",
            "..OMO......OMSO.",
            "..OSOO....OOMSO.",
            "...OO......OOO..",
            "................",
            "................",
            "................",
            "................",
        ],
        1: [
            "................",
            ".....OOOOOO.....",
            "...OOWHHHLLOO...",
            "..OHHHHLLLLBBO..",
            "..OHLLBBAAABBMO.",
            ".OHLLBBBBBBBMMSO",
            ".OBBBOOOOOOOBMSO",
            ".OBBOVVVAVVVOBSO",
            ".OMBO..OBO..OMSO",
            ".OMSO..OMO..OSSO",
            "..OSOO.OOO.OOSO.",
            "...OOO.....OOO..",
            "................",
            "................",
            "................",
            "................",
        ],
        2: [
            "......OOOO......",
            "....OOWHHHOO....",
            "..OOWHHGGHHHOO..",
            ".OWHHLLAAALLBBO.",
            ".OHHLLBBBBBBBMO.",
            ".OHLLBGGGGGBBMSO",
            ".OBBBOOOOOOOBMSO",
            ".OBOOGGGGGGOOBSO",
            ".OMBOOVVVVVOOMSO",
            ".OMSO..OBO..OSSO",
            "..OSOO.OMO.OOSO.",
            "...OOO.OOO.OOO..",
            "................",
            "................",
            "................",
            "................",
        ],
    },
    "chestplate": {
        0: [
            "................",
            "..OOOO....OOOO..",
            ".OWHLLOOOOLLBBO.",
            ".OHHLBVVVVBLLMO.",
            ".OHLLBBBBBBBBMO.",
            ".OBBBBBMMBBBBMSO",
            "..OOBBMMMMBBBOO.",
            "...OBBMMMMBBMO..",
            "...OBBVAAVBMSO..",
            "...OBBBMMBBMSO..",
            "...OMBBMMBMSSO..",
            "...OMMMMMMMSSO..",
            "...OSSSSSSSSSO..",
            "....OOOOOOOOO...",
            "................",
            "................",
        ],
        1: [
            "..OOOO....OOOO..",
            ".OWHHLOOOOLBBMO.",
            "OWHHHLLVVLLBBMSO",
            "OHHLLBBBBBBBMMOO",
            "OBBBLBBGGMBBMMSO",
            ".OOOBBMMMMBBBOO.",
            "...OBBMAAMBBMO..",
            "...OBBBMMBBMSO..",
            "...OMBBMMBBMSO..",
            "...OMMBMMBMSSO..",
            "...OMMMMMMMSSO..",
            "...OSSSSSSSSSO..",
            "....OOOOOOOOO...",
            "................",
            "................",
            "................",
        ],
        2: [
            ".OOOOO....OOOOO.",
            "OWHHHLOOOOLHBBMO",
            "OHHHLBVVVVBLLMSO",
            "OHLLBBAGGABBMMOO",
            "OBBBLBGGGGMBBMSO",
            ".OOOBBAGGABBBMO.",
            "...OBBMMMMBBMSO.",
            "...OBBMAAMBBMSO.",
            "...OMBBMMBMSSSO.",
            "...OMMMMMMMSSSO.",
            "...OSSSSGSSSSSO.",
            "....OOOOOOOOOO..",
            "................",
            "................",
            "................",
            "................",
        ],
    },
    "leggings": {
        0: [
            "................",
            "...OOOOOOOOOO...",
            "..OVVVVAAMVVVO..",
            "..OHHHLLLLBBMO..",
            "..OHLLBBBBBMMSO.",
            "..OBBBBBMMBBMSO.",
            "..OBBBBOOBBBMSO.",
            "..OMBBO..OBMSSO.",
            "..OMMSO..OMSSSO.",
            "..OMMSO..OMSSSO.",
            "..OSSSO..OSSSSO.",
            "..OSSSO..OSSSSO.",
            "..OSSSO..OSSSSO.",
            "...OOO....OOOO..",
            "................",
            "................",
        ],
        1: [
            "..OOOOOOOOOOOO..",
            "..OHHLLAAALLBMO.",
            "..OVVVVMMVVVMSO.",
            "..OHLLBBBBBMMSO.",
            "..OBBBBMMBBBMSO.",
            "..OBBBBOOBBBMSO.",
            "..OMBBO..OBMSSO.",
            "..OLHLO..OLHLSO.",
            "..OBBBO..OBBMSO.",
            "..OMMSO..OMSSSO.",
            "..OMMSO..OMSSSO.",
            "..OSSSO..OSSSSO.",
            "..OSSSO..OSSSSO.",
            "...OOO....OOOO..",
            "................",
            "................",
        ],
        2: [
            "..OOOOOOOOOOOO..",
            ".OWHHLLGGLLBBMO.",
            ".OVVVVVAAVVVMSO.",
            ".OHHLLBBBBBBMMSO",
            "..OBBBBMMBBBMSO.",
            "..OBBBBOOBBBMSO.",
            "..OMGBO..OBMGSO.",
            "..OLHLO..OLHLSO.",
            "..OGGGO..OGGGSO.",
            "..OBBBO..OBBMSO.",
            "..OMMSO..OMSSSO.",
            "..OSSSO..OSSSSO.",
            "..OSSSO..OSSSSO.",
            "...OOO....OOOO..",
            "................",
            "................",
        ],
    },
    "boots": {
        0: [
            "................",
            "................",
            "................",
            "................",
            "................",
            "..OOOO....OOOO..",
            ".OHLLBO..OHLLBO.",
            ".OBBBMO..OBBBMO.",
            ".OBBMOO..OOBBMO.",
            ".OMBMOO..OOMBMO.",
            ".OMMMSSO.OSSMMO.",
            ".OSSSSSO.OSSSSO.",
            "..OOOOO...OOOOO.",
            "................",
            "................",
            "................",
        ],
        1: [
            "................",
            "................",
            "................",
            "..OOOO....OOOO..",
            ".OWHLBO..OWHLBO.",
            ".OHLBMO..OHLBMO.",
            ".OBBBMO..OBBBMO.",
            ".OBAMMO..OMMABO.",
            ".OMBMOO..OOMBMO.",
            ".OMMMSSO.OSSMMO.",
            ".OSSSSSO.OSSSSO.",
            "..OOOOO...OOOOO.",
            "................",
            "................",
            "................",
            "................",
        ],
        2: [
            "................",
            "................",
            "..OOOO....OOOO..",
            ".OWHHBO..OWHHBO.",
            ".OHLBMO..OHLBMO.",
            ".OBGBMO..OBGBMO.",
            ".OBBMOO..OOBBMO.",
            ".OMAMSO..OSSMAO.",
            ".OMBMSSO.OSSBMO.",
            ".OSSSSSO.OSSSSO.",
            "..OOOOO...OOOOO.",
            "................",
            "................",
            "................",
            "................",
            "................",
        ],
    },
}


def armor_icon(kind, age_index):
    body, light, shadow, edge, accent = PALETTES[age_index]
    tier = 0 if age_index < 4 else 1 if age_index < 10 else 2
    tech = age_index >= 6
    grid = ARMOR_TEMPLATES[kind][tier]
    palette = {
        "O": rgba(edge),
        "S": rgba(shadow),
        "M": mix(shadow, body, 0.5),
        "B": rgba(body),
        "L": mix(body, light, 0.55),
        "H": rgba(light),
        "W": mix(light, "#FFFFFF", 0.35),
        "A": rgba(accent) if tech else rgba(light),
        "G": mix(accent, "#FFFFFF", 0.35) if tech else mix(light, "#FFFFFF", 0.25),
        "V": mix(edge, "#0B0B12", 0.45),
    }
    image = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    for y, row in enumerate(grid):
        for x, ch in enumerate(row):
            if ch != ".":
                image.putpixel((x, y), palette[ch])
    return image


def icon(kind, colors):
    image = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    body, light, shadow, edge, accent = colors
    if kind == "helmet":
        polygon(draw, [(3, 3), (5, 1), (11, 1), (13, 3), (14, 10), (11, 11),
                       (10, 9), (6, 9), (5, 11), (2, 10)], colors)
        draw.line((4, 5, 12, 5), fill=light, width=1)
        draw.rectangle((6, 7, 10, 8), fill=accent)
    elif kind == "chestplate":
        polygon(draw, [(3, 2), (6, 1), (8, 3), (10, 1), (13, 2), (15, 5),
                       (13, 8), (12, 14), (4, 14), (3, 8), (1, 5)], colors)
        draw.line((8, 4, 8, 12), fill=light, width=1)
        draw.point((5, 6), fill=accent)
        draw.point((11, 6), fill=accent)
    elif kind == "leggings":
        polygon(draw, [(2, 2), (14, 2), (13, 7), (11, 8), (11, 14), (9, 15),
                       (8, 9), (7, 15), (5, 14), (5, 8), (3, 7)], colors)
        draw.line((3, 4, 13, 4), fill=light, width=1)
        draw.point((6, 10), fill=accent)
    elif kind == "boots":
        polygon(draw, [(2, 2), (7, 2), (7, 9), (9, 10), (13, 10), (14, 14),
                       (11, 15), (2, 14)], colors)
        polygon(draw, [(9, 2), (14, 2), (14, 8), (12, 9), (12, 13), (10, 14), (8, 12)], colors)
        draw.point((4, 12), fill=light)
        draw.point((11, 11), fill=accent)
    elif kind == "relic":
        polygon(draw, [(8, 0), (12, 3), (15, 8), (11, 13), (8, 15), (5, 13), (1, 8), (4, 3)], colors)
        draw.line((8, 1, 8, 13), fill=light, width=1)
        draw.line((4, 6, 8, 8, 12, 5), fill=accent, width=1)
        draw.point((8, 11), fill=accent)
    elif kind == "attunement":
        draw.ellipse((2, 1, 13, 14), outline=edge, width=2)
        draw.ellipse((4, 3, 11, 12), outline=body, width=2)
        draw.line((4, 8, 12, 8), fill=accent, width=1)
        draw.point((8, 5), fill=light)
        draw.point((8, 11), fill=shadow)
    elif kind == "guide":
        polygon(draw, [(2, 2), (7, 3), (8, 5), (9, 3), (14, 2), (14, 13),
                       (9, 14), (8, 15), (7, 14), (2, 13)], colors)
        draw.line((8, 5, 8, 13), fill=light, width=1)
        draw.line((4, 6, 6, 7), fill=accent, width=1)
        draw.line((10, 6, 12, 6), fill=accent, width=1)
    elif kind == "catalyst":
        polygon(draw, [(8, 0), (10, 5), (15, 8), (10, 10), (8, 16), (6, 10), (1, 8), (6, 5)], colors)
        draw.rectangle((7, 6, 9, 9), fill=light, outline=edge)
        draw.point((8, 7), fill=accent)
    elif kind in ("ingot", "crystal", "core"):
        if kind == "ingot":
            polygon(draw, [(2, 6), (5, 3), (12, 3), (14, 5), (13, 10),
                           (10, 13), (3, 12), (1, 9)], colors)
            draw.line((4, 7, 12, 6), fill=light, width=1)
            draw.line((4, 10, 11, 10), fill=shadow, width=1)
            draw.point((12, 5), fill=accent)
        elif kind == "crystal":
            polygon(draw, [(8, 0), (12, 4), (13, 9), (8, 15), (3, 10), (4, 4)], colors)
            draw.line((8, 1, 8, 13), fill=light, width=1)
            draw.line((5, 5, 8, 7, 11, 4), fill=accent, width=1)
        else:
            polygon(draw, [(8, 1), (12, 3), (14, 7), (12, 12), (8, 15),
                           (4, 12), (2, 7), (4, 3)], colors)
            draw.rectangle((6, 5, 10, 10), fill=body, outline=light)
            draw.point((8, 7), fill=accent)
    else:
        polygon(draw, [(3, 2), (12, 2), (14, 5), (13, 12), (9, 14), (3, 12), (1, 6)], colors)
    return image


# ---------------------------------------------------------------------------
# Tools and weapons: diagonal, vanilla-style sprites (handle bottom-left, head
# top-right) so they sit correctly in the item/handheld model. Each kind is a
# map of pixel roles; outlines and light-from-top-left shading are derived.
# ---------------------------------------------------------------------------
TOOL_KINDS = ("pickaxe", "axe", "shovel", "hoe", "sword", "greatsword",
              "dagger", "spear", "halberd", "battle_axe")
# Handle palettes (outline, dark, mid, light). Age 1 gear uses a bone handle,
# every later Age a wooden stick, matching HANDLES in oalgocraft_gear.js.
WOOD = ("#3B2614", "#5E3E22", "#80582F", "#A8773F")
BONE = ("#4D473A", "#A39B82", "#CEC7AD", "#EFEAD8")
LEATHER = "#8A6238"


def rgba(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


def mix(a, b, t):
    a, b = rgba(a), rgba(b)
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3)) + (255,)


def mirror(cells):
    """Reflect across the handle axis (x + y = 15) so a head stays symmetric."""
    return set(cells) | {(15 - y, 15 - x) for x, y in cells}


def rows(spec):
    return {(x, y) for y, xs in spec.items() for x in xs}


PICK_HEAD = mirror(rows({1: range(5, 10), 2: range(4, 12), 3: [4, 10, 11, 12]}))
HOE_HEAD = rows({2: range(5, 13), 3: [4, 5, 6, 10, 11, 12, 13], 4: [4, 5], 5: [4, 5], 6: [4]})


def stick(u, v, lo, hi):
    return v == 0 and lo <= u <= hi


def tool_role(kind, x, y):
    """Role of pixel (x, y): head, edge, handle, bind, accent or None.

    u runs along the handle axis (bottom-left -15 .. top-right +15) and v across
    it (negative = upper-left side). A pixel exists only where u and v have
    opposite parity, which is what gives the clean diagonal staircases.
    """
    u, v = x - y, x + y - 15
    if kind == "pickaxe":
        if (x, y) == (11, 4): return "bind"
        if (x, y) in PICK_HEAD: return "head"
        if stick(u, v, -13, 7): return "handle"
    elif kind == "hoe":
        if (x, y) == (11, 4): return "bind"
        if (x, y) in HOE_HEAD: return "head"
        if stick(u, v, -13, 7): return "handle"
    elif kind == "axe":
        if (x, y) == (10, 5): return "bind"
        if stick(u, v, -13, 8): return "handle"
        if -6 <= v <= -1:
            half = {-6: 3, -5: 3, -4: 2, -3: 2, -2: 1, -1: 1}[v]
            if 4 - half - (v <= -5) <= u <= 4 + half:
                return "edge" if v == -6 else "head"
        if v == 1 and 3 <= u <= 5: return "head"
    elif kind == "battle_axe":
        if 4 <= u <= 6 and v == 0: return "bind"
        if stick(u, v, -13, 9): return "handle"
        if 10 <= u <= 11 and v == 0: return "head"
        if 1 <= abs(v) <= 5:
            half = {1: 1, 2: 1, 3: 2, 4: 2, 5: 3}[abs(v)]
            if abs(u - 5) <= half:
                return "edge" if abs(v) == 5 else "head"
    elif kind == "halberd":
        if u == 9 and abs(v) == 1: return "bind"
        if stick(u, v, -13, 8): return "handle"
        if 9 <= u <= 13 and v == 0: return "head"
        if -5 <= v <= -1:
            half = {-5: 2, -4: 2, -3: 1, -2: 1, -1: 1}[v]
            if 5 - half - (v <= -4) <= u <= 5 + half:
                return "edge" if v == -5 else "head"
        if 1 <= v <= 3 and abs(u - 5) <= 3 - v: return "head"
    elif kind == "shovel":
        if u == 3 and abs(v) <= 1: return "bind"
        if stick(u, v, -13, 2): return "handle"
        if 4 <= u <= 12 and abs(v) <= 2 and not (u >= 11 and abs(v) >= 2):
            return "head"
    elif kind == "spear":
        if u in (4, 5) and abs(v) <= 1: return "bind"
        if stick(u, v, -13, 3): return "handle"
        if 6 <= u <= 13:
            width = {6: 1, 7: 2, 8: 2, 9: 2, 10: 1, 11: 1, 12: 0, 13: 0}[u]
            if abs(v) <= width: return "head"
    elif kind == "sword":
        if u <= -12 and v == 0: return "accent"              # pommel
        if stick(u, v, -11, -8): return "handle"
        if u in (-7, -6) and abs(v) <= 3:                     # crossguard
            return "accent" if (u, v) == (-7, 0) else "head"
        if -5 <= u <= 11 and abs(v) <= 1 and (u <= 9 or v == 0): return "head"
    elif kind == "greatsword":
        if u <= -12 and v == 0: return "accent"
        if stick(u, v, -11, -9): return "handle"
        if u in (-8, -7) and abs(v) <= 4:
            return "accent" if (u, v) == (-7, 0) else "head"
        if -6 <= u <= 13 and abs(v) <= 2 and not (u >= 12 and v != 0) and not (u >= 10 and abs(v) > 1):
            return "head"
    elif kind == "dagger":
        if u == -11 and v == 0: return "accent"
        if stick(u, v, -10, -5): return "handle"
        if u == -4 and abs(v) <= 3: return "head"
        if -3 <= u <= 6 and abs(v) <= 1 and not (u >= 5 and v != 0): return "head"
    return None


def tool_icon(kind, age_index):
    body, light, shadow, edge, accent = PALETTES[age_index]
    handle = BONE if age_index == 0 else WOOD
    bind = LEATHER if age_index < 6 else accent
    tones = {  # role -> (outline, highlight, body, shadow)
        "head": (rgba(edge), rgba(light), rgba(body), rgba(shadow)),
        "edge": (rgba(edge), mix(light, "#FFFFFF", 0.5), mix(light, "#FFFFFF", 0.3), rgba(light)),
        "handle": (rgba(handle[0]), rgba(handle[3]), rgba(handle[2]), rgba(handle[1])),
        "bind": (rgba(edge), mix(bind, "#FFFFFF", 0.3), rgba(bind), mix(bind, "#000000", 0.3)),
        "accent": (rgba(edge), mix(accent, "#FFFFFF", 0.4), rgba(accent), mix(accent, "#000000", 0.3)),
    }
    pixels = {}
    for y in range(16):
        for x in range(16):
            role = tool_role(kind, x, y)
            if role:
                pixels[(x, y)] = role

    image = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    # Outline: every empty 4-neighbour; metal outlines win over the handle's.
    for (x, y), role in pixels.items():
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if (nx, ny) in pixels or not (0 <= nx < 16 and 0 <= ny < 16):
                continue
            if image.getpixel((nx, ny))[3] == 0 or role in ("head", "edge"):
                image.putpixel((nx, ny), tones[role][0])
    # Shading: light from the top-left, shadow on bottom-right edges.
    for (x, y), role in pixels.items():
        same = lambda p: pixels.get(p) == role
        up, left = same((x, y - 1)), same((x - 1, y))
        down, right = same((x, y + 1)), same((x + 1, y))
        if not up and not left:
            tone = 1
        elif not up or not left:
            tone = 2 if role == "handle" else 1
        elif not down or not right:
            tone = 3
        else:
            tone = 2
        image.putpixel((x, y), tones[role][tone])
    return image


# ---------------------------------------------------------------------------
# Worn armor: 64x32 atlases on the vanilla humanoid armor UV layout. Layer 1
# carries the helmet (head box), chestplate (body + arm boxes) and boots (lower
# leg box); layer 2 carries the leggings (waist of the body box + upper legs).
# Coverage grows with the Age tier but always leaves skin visible: the face,
# belly, upper arms, hands and the back of the knees stay open.
# ---------------------------------------------------------------------------
# Boxes: (u, v, width, height, depth) of the humanoid armor model.
HEAD = (0, 0, 8, 8, 8)
BODY = (16, 16, 8, 12, 4)
ARM = (40, 16, 4, 12, 4)
LEG = (0, 16, 4, 12, 4)


def face(box, name):
    u, v, w, h, d = box
    return {
        "top": (u + d, v, w, d), "bottom": (u + d + w, v, w, d),
        "right": (u, v + d, d, h), "front": (u + d, v + d, w, h),
        "left": (u + d + w, v + d, d, h), "back": (u + 2 * d + w, v + d, w, h),
    }[name]


SIDES = ("right", "front", "left", "back")


class Armor:
    def __init__(self, age_index):
        self.age = age_index
        body, light, shadow, edge, accent = PALETTES[age_index]
        self.t = {
            "O": rgba(edge), "S": rgba(shadow), "B": rgba(body), "L": rgba(light),
            "H": mix(light, "#FFFFFF", 0.35), "A": rgba(accent), "a": mix(accent, "#000000", 0.35),
            "M": mix(body, shadow, 0.5),
        }
        self.tier = 0 if age_index < 4 else 1 if age_index < 8 else 2
        self.tech = age_index >= 7

    def new(self):
        return Image.new("RGBA", (64, 32), (0, 0, 0, 0))

    # -- primitives ---------------------------------------------------------
    def px(self, img, x, y, tone):
        color = self.t[tone]
        if tone == "B":  # subtle material grain
            n = (x * 73 + y * 151 + self.age * 7) % 13
            if n == 0: color = mix_rgba(color, self.t["L"], 0.35)
            elif n == 5: color = mix_rgba(color, self.t["S"], 0.35)
        img.putpixel((x, y), color)

    def band(self, img, box, r0, r1, sides=SIDES, top="L", bottom="O", fill="B"):
        """Paint rows r0..r1 (inclusive, 0 = top of the side faces) around the box."""
        for name in sides:
            x0, y0, w, _ = face(box, name)
            for r in range(r0, r1 + 1):
                tone = top if r == r0 else bottom if r == r1 else fill
                for c in range(w):
                    self.px(img, x0 + c, y0 + r, tone)

    def cap(self, img, box, name, rim=True):
        x0, y0, w, h = face(box, name)
        for y in range(h):
            for x in range(w):
                edge = rim and (x in (0, w - 1) or y in (0, h - 1))
                self.px(img, x0 + x, y0 + y, "M" if edge else "B")

    def rect(self, img, box, name, cols, rows, tone):
        x0, y0, _, _ = face(box, name)
        for r in rows:
            for c in cols:
                self.px(img, x0 + c, y0 + r, tone)

    # -- pieces ---------------------------------------------------------------
    def helmet(self, img):
        t = self.tier
        self.cap(img, HEAD, "top")
        # crown band all round; deeper at the back and sides
        brow = 1 + (t >= 1) + (t >= 2)              # rows of brow on the face
        self.band(img, HEAD, 0, brow, top="L", bottom="O")
        self.band(img, HEAD, 0, 4 + t, sides=("back",), top="L", bottom="O")
        self.band(img, HEAD, 0, 3 + t, sides=("right", "left"), top="L", bottom="O")
        # trim line on the brow
        if self.tech:
            self.rect(img, HEAD, "front", range(1, 7), [brow - 1], "A")
        if t >= 1:  # nose guard
            self.rect(img, HEAD, "front", [3, 4], range(brow + 1, brow + 3), "B")
            self.rect(img, HEAD, "front", [3, 4], [brow + 3], "O")
        if t >= 2:  # cheek guards hug the sides of the face, the eyes stay clear
            for side, col in (("right", 7), ("left", 0)):
                self.rect(img, HEAD, side, [col], range(4 + t, 7), "B")
                self.rect(img, HEAD, side, [col], [7], "O")
            self.rect(img, HEAD, "front", [0, 7], range(brow + 1, 7), "M")
            self.rect(img, HEAD, "front", [0, 7], [7], "O")
        # ornament: crest on top for metal ages, accent studs for tech
        if t >= 1:
            self.rect(img, HEAD, "top", [3, 4], range(0, 8), "L")
        if self.tech:
            self.rect(img, HEAD, "back", [3, 4], [2], "A")

    def chestplate(self, img):
        t = self.tier
        rows = 7 + t                                 # chest coverage, belly stays open
        self.cap(img, BODY, "top", rim=False)
        self.band(img, BODY, 0, rows, top="L", bottom="O")
        # open collar
        self.rect(img, BODY, "front", [3, 4], [0], "O")
        # breastplate details: centre ridge and pec lines
        self.rect(img, BODY, "front", [3], range(1, rows), "L")
        self.rect(img, BODY, "front", [4], range(1, rows), "M")
        if t >= 1:
            self.rect(img, BODY, "front", range(0, 8), [3], "M")
            self.rect(img, BODY, "back", range(0, 8), [3], "M")
            self.rect(img, BODY, "back", [3, 4], range(1, rows), "M")
        if self.tech:  # glowing core
            self.rect(img, BODY, "front", [3, 4], [4, 5], "A")
            self.rect(img, BODY, "front", [2, 5], [4, 5], "a")
        elif t >= 1:
            self.rect(img, BODY, "front", [3, 4], [4], "H")
        # tassets / fauld for the heavier tiers
        if t >= 2:
            self.rect(img, BODY, "front", [0, 1, 6, 7], [rows + 1], "M")
            self.rect(img, BODY, "front", [0, 1, 6, 7], [rows + 2], "O")
        # pauldrons
        self.cap(img, ARM, "top")
        self.band(img, ARM, 0, 2 + t, top="H", bottom="O")
        if t >= 1:
            self.rect(img, ARM, "right", range(4), [1], "L")
        # vambraces
        if t >= 1:
            top = 7 if t == 1 else 6
            self.band(img, ARM, top, 10, top="L", bottom="O")
            if self.tech:
                self.band(img, ARM, top + 1, top + 1, sides=("right", "front", "back"), top="A", bottom="A", fill="A")

    def leggings(self, img):
        t = self.tier
        # belt around the waist (bottom rows of the body box)
        self.band(img, BODY, 9, 11, top="L", bottom="O")
        self.rect(img, BODY, "front", range(8), [10], "S")
        self.rect(img, BODY, "front", [3, 4], [9, 10, 11], "A" if self.tech else "H")
        self.rect(img, BODY, "back", range(8), [10], "S")
        # thigh guards
        self.cap(img, LEG, "top", rim=False)
        self.band(img, LEG, 0, 5 + t, top="M", bottom="O")
        self.rect(img, LEG, "front", [0], range(1, 5 + t), "L")
        # knee cops on the front only: the back of the knee stays open
        if t >= 1:
            knee = 6 + t
            self.rect(img, LEG, "front", range(4), [knee], "L")
            self.rect(img, LEG, "front", range(4), [knee + 1], "B")
            self.rect(img, LEG, "front", range(4), [knee + 2], "O")
            self.rect(img, LEG, "front", [1, 2], [knee + 1], "A" if self.tech else "H")

    def boots(self, img):
        t = self.tier
        top = 8 - t                                  # boot shaft height grows with tier
        self.band(img, LEG, top, 11, top="H", bottom="O")
        self.rect(img, LEG, "front", range(4), [top + 1], "L")
        if self.tech:
            self.band(img, LEG, top + 1, top + 1, sides=("right", "left", "back"), top="A", bottom="A", fill="A")
        self.cap(img, LEG, "bottom")

    def layers(self):
        l1, l2 = self.new(), self.new()
        self.helmet(l1); self.chestplate(l1); self.boots(l1)
        self.leggings(l2)
        return l1, l2


def mix_rgba(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3)) + (255,)


def main():
    spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    item_dir = ROOT / "kubejs/assets/oalgocraft/textures/item"
    armor_dir = ROOT / "kubejs/assets/oalgocraft/textures/models/armor"
    worn_dir = ROOT / "kubejs/assets/oalgocraft/textures/entity/equipment"
    equipment_dir = ROOT / "kubejs/assets/oalgocraft/equipment"
    for folder in (item_dir, armor_dir, worn_dir / "humanoid", worn_dir / "humanoid_leggings", equipment_dir):
        folder.mkdir(parents=True, exist_ok=True)

    for item_id, entry in spec.items():
        namespace, path = item_id.split(":", 1)
        if namespace != "oalgocraft":
            continue
        age_index = int(entry["age"]) - 1
        kind = entry["type"]
        if kind == "material":
            shape = "crystal" if path.endswith("_crystal") else "core" if path.endswith("_core") else "ingot"
        else:
            shape = kind
        if shape in TOOL_KINDS:
            tool_icon(shape, age_index).save(item_dir / f"{path}.png")
        elif shape in ARMOR_KINDS:
            armor_icon(shape, age_index).save(item_dir / f"{path}.png")
        else:
            icon(shape, PALETTES[age_index]).save(item_dir / f"{path}.png")

    # Quest relics and progression items use the same per-Age palettes but have
    # distinct pixel-art templates from the equipment silhouettes.
    for index, key in enumerate(QUEST_AGE_KEYS):
        icon("relic", PALETTES[index]).save(item_dir / f"relic_{key}.png")
    for age in (7, 9, 13, 14, 15, 16):
        icon("attunement", PALETTES[age - 1]).save(item_dir / f"attunement_age{age:02d}.png")
    icon("guide", PALETTES[0]).save(item_dir / "age_guide.png")
    icon("catalyst", PALETTES[15]).save(item_dir / "singularity_catalyst.png")

    for index, slug in enumerate(AGE_SLUGS):
        layer_1, layer_2 = Armor(index).layers()
        layer_1.save(armor_dir / f"{slug}_layer_1.png")
        layer_2.save(armor_dir / f"{slug}_layer_2.png")
        # 1.21.1 reads the two files above. Minecraft 26.4 reads equipment/<asset id of the armor material>.json, which
        # names a texture in textures/entity/equipment/<layer type>/; a set without that file is invisible when worn.
        layer_1.save(worn_dir / "humanoid" / f"{slug}.png")
        layer_2.save(worn_dir / "humanoid_leggings" / f"{slug}.png")
        texture = [{"texture": f"oalgocraft:{slug}"}]
        (equipment_dir / f"{slug}.json").write_text(
            json.dumps({"layers": {"humanoid": texture, "humanoid_leggings": texture}}, indent=2) + "\n",
            encoding="utf-8", newline="\n")
    special_count = len(AGE_SLUGS) + 6 + 2
    print(f"Generated {len(spec) + special_count} item icons and {len(AGE_SLUGS) * 2} armor layer textures "
          f"with {len(AGE_SLUGS)} equipment assets.")


if __name__ == "__main__":
    main()
