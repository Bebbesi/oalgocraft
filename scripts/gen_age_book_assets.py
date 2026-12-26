#!/usr/bin/env python3
"""Generate the 16 OalgoCraft Age GuideME book icons, item models, descriptors, and lang entries.

Reads chapter titles/subtitles from quests/content/age_01..16.json and reuses PALETTES from
scripts/gen_gear_textures.py so every Age tome matches its gear palette.

Usage:  py -3.14 scripts/gen_age_book_assets.py
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_gear_textures import PALETTES, mix, rgba  # noqa: E402

QUEST_DIR = ROOT / "quests" / "content"
ASSETS_DIR = ROOT / "kubejs" / "assets" / "oalgocraft"
TEX_DIR = ASSETS_DIR / "textures" / "item"
MODEL_DIR = ASSETS_DIR / "models" / "item"
ITEM_DEF_DIR = ASSETS_DIR / "items"
GUIDE_DEF_DIR = ASSETS_DIR / "guideme_guides"
LANG_DIR = ASSETS_DIR / "lang"

# 16 unique 5x5 central emblem masks (1 = accent, 2 = light highlight) for each Age tome cover.
EMBLEMS: list[tuple[str, ...]] = [
    # 01 Primitive: flint spark / bone chip
    ("..2..", ".212.", "11111", ".111.", "..1.."),
    # 02 Stone: stone arch / pillar
    (".222.", "2...2", "1...1", "1.1.1", "11.11"),
    # 03 Copper: copper ring / rivet
    (".222.", "2...1", "2.1.1", "1...1", ".111."),
    # 04 Bronze: shield chevron
    ("22222", "21111", ".211.", ".111.", "..1.."),
    # 05 Iron: anvil bar
    ("22222", ".211.", "..1..", ".111.", "11111"),
    # 06 Medieval: cross-hilt sword
    ("..2..", "..1..", "22122", "..1..", "..1.."),
    # 07 Renaissance: arcane diamond rune
    ("..2..", ".2.1.", "2.1.1", ".1.1.", "..1.."),
    # 08 Industrial: cogwheel
    ("2.2.2", ".211.", "21.11", ".111.", "1.1.1"),
    # 09 Electrical: lightning bolt
    ("..22.", ".22..", "22111", "..11.", ".1..."),
    # 10 Atomic: orbital core
    ("2...2", ".2.1.", "..1..", ".1.1.", "1...1"),
    # 11 Futuristic: rocket fin
    ("..2..", ".212.", ".111.", "21.12", "1...1"),
    # 12 Cosmic: four-point star
    ("..2..", ".121.", "22122", ".111.", "..1.."),
    # 13 Divine: solar halo cross
    (".222.", "2.2.2", "22122", "..1..", ".111."),
    # 14 Dimensional: rift swirl
    (".2221", "2...1", "2.2.1", "1...1", "1111."),
    # 15 Oblivion: abyssal eye
    ("..2..", ".212.", "21212", ".111.", "..1.."),
    # 16 Singularity: convergence vortex
    ("2.1.2", ".221.", "12.21", ".112.", "2.1.2"),
]

# Parchment page edge colors for classic Minecraft tome look.
PAGE_LIGHT = (242, 231, 200, 255)
PAGE_MID = (214, 198, 160, 255)
PAGE_SHADOW = (176, 158, 122, 255)
BOOK_EDGE_DARK = (26, 20, 18, 255)


def make_book_icon(age_index: int) -> Image.Image:
    """Draw a distinct 16x16 closed hardcover codex matching the Age's palette and emblem."""
    body, light, shadow, edge, accent = PALETTES[age_index]
    c_body = rgba(body)
    c_light = rgba(light)
    c_shadow = rgba(shadow)
    c_edge = rgba(edge)
    c_accent = rgba(accent)
    c_accent_hi = mix(accent, "#FFFFFF", 0.35)
    c_spine = mix(shadow, "#000000", 0.25)
    c_clasp = c_light if age_index % 2 == 0 else c_accent

    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    px = img.putpixel

    # Outer outline rectangle: hardcover book occupying x=2..13, y=1..14.
    for x in range(3, 13):
        px((x, 1), c_edge)
        px((x, 14), c_edge)
    for y in range(2, 14):
        px((2, y), c_edge)
        px((13, y), c_edge)

    # Rounded corner pixels softened with darker edge.
    px((3, 1), BOOK_EDGE_DARK)
    px((12, 14), c_edge)

    # Spine (x=3..4, y=2..13) with vertical bands for Age-tiered binding detail.
    for y in range(2, 14):
        px((3, y), c_spine)
        px((4, y), c_shadow if y not in (4, 11) else c_edge)
    # Raised spine ribs / bands.
    for band_y in (4, 7, 11):
        px((3, band_y), c_light if age_index >= 6 else c_body)

    # Top cover highlight bevel (y=2) and leather/metal fill (x=5..12, y=2..11).
    for y in range(2, 12):
        for x in range(5, 13):
            if y == 2:
                px((x, y), c_light)
            elif x == 5:
                px((x, y), mix(body, light, 0.35))
            elif y == 11 or x == 12:
                px((x, y), c_shadow)
            else:
                # Subtle diagonal sheen matching Minecraft pixel-art shading.
                grain = (x * 17 + y * 31 + age_index * 11) % 19
                if grain == 0:
                    px((x, y), mix(body, light, 0.25))
                elif grain == 7:
                    px((x, y), mix(body, shadow, 0.22))
                else:
                    px((x, y), c_body)

    # Gold/accent corner clasps on cover corners.
    px((12, 2), c_clasp)
    px((12, 11), c_clasp)
    if age_index >= 4:
        px((5, 2), c_clasp)
    if age_index >= 8:
        px((5, 11), c_clasp)

    # Parchment page block along bottom edge (y=12..13, x=4..12).
    for x in range(4, 13):
        px((x, 12), PAGE_LIGHT if x % 2 == 0 else PAGE_MID)
        px((x, 13), PAGE_SHADOW if x < 12 else c_edge)
    px((4, 12), c_edge)
    px((4, 13), c_edge)
    px((12, 12), PAGE_MID)

    # Ribbon bookmark hanging on Ages 10+ (gives late-game tomes extra prestige).
    if age_index >= 9:
        px((9, 13), c_accent)
        px((9, 14), c_accent_hi)

    # Central 5x5 Age-specific emblem centered at (x=6..10, y=4..8).
    emblem = EMBLEMS[age_index]
    for ry, row in enumerate(emblem):
        for rx, ch in enumerate(row):
            if ch == "1":
                px((6 + rx, 4 + ry), c_accent)
            elif ch == "2":
                px((6 + rx, 4 + ry), c_accent_hi)

    # Outer crisp dark outline pixel for corner readability on dark inventories.
    px((2, 13), c_edge)
    px((13, 13), c_edge)
    return img


def hex_argb(color_hex: str) -> str:
    """Normalize #RRGGBB to opaque #FFRRGGBB as GuideME's COLOR_VALUE_CODEC serializes."""
    raw = color_hex.lstrip("#").upper()
    if len(raw) == 6:
        return f"#FF{raw}"
    if len(raw) == 8:
        return f"#{raw}"
    raise ValueError(f"Unsupported color hex: {color_hex}")


def write_json(path: Path, data: dict, indent: int = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=indent, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def update_lang(path: Path, updates: dict[str, str]) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(updates)
    sorted_data = dict(sorted(data.items(), key=lambda kv: kv[0]))
    write_json(path, sorted_data, indent=1)


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate OalgoCraft Age GuideME book icons, models, descriptors, and lang entries.")
    ap.add_argument("--quest-dir", type=Path, default=QUEST_DIR,
                    help="Override directory containing age_01..16.json quest sources (defaults to quests/content).")
    args = ap.parse_args()
    quest_dir = args.quest_dir

    for d in (TEX_DIR, MODEL_DIR, ITEM_DEF_DIR, GUIDE_DEF_DIR):
        d.mkdir(parents=True, exist_ok=True)

    en_updates: dict[str, str] = {}
    it_updates: dict[str, str] = {}

    for age in range(1, 17):
        nn = f"{age:02d}"
        quest_path = quest_dir / f"age_{nn}.json"
        quest_data = json.loads(quest_path.read_text(encoding="utf-8"))
        title_en = quest_data["chapter_title"]
        title_it = quest_data["chapter_title_it"]
        sub_en = quest_data["chapter_subtitle"]
        sub_it = quest_data["chapter_subtitle_it"]

        name_key = f"book.oalgocraft.age_{nn}.name"
        tip_key = f"book.oalgocraft.age_{nn}.tooltip"
        en_updates[name_key] = f"Age {age}: {title_en}"
        en_updates[tip_key] = sub_en
        it_updates[name_key] = f"Età {age}: {title_it}"
        it_updates[tip_key] = sub_it

        # 1. 16x16 pixel-art book icon
        make_book_icon(age - 1).save(TEX_DIR / f"age_book_{nn}.png")

        # 2. MC 26.4 item model JSON
        write_json(MODEL_DIR / f"age_book_{nn}.json", {
            "parent": "minecraft:item/generated",
            "textures": {
                "layer0": f"oalgocraft:item/age_book_{nn}",
            },
        })

        # 3. MC 26.4 client item definition (used by minecraft:item_model component)
        write_json(ITEM_DEF_DIR / f"age_book_{nn}.json", {
            "model": {
                "type": "minecraft:model",
                "model": f"oalgocraft:item/age_book_{nn}",
            },
        })

        # 4. GuideME DataDrivenGuide descriptor
        body, light, shadow, _edge, accent = PALETTES[age - 1]
        write_json(GUIDE_DEF_DIR / f"age_{nn}.json", {
            "default_language": "en_us",
            "item_settings": {
                "display_name": {"translate": name_key},
                "tooltip_lines": [{"translate": tip_key}],
                "model": f"oalgocraft:item/age_book_{nn}",
            },
            "custom_colors": {
                "oalgocraft:accent": {
                    "light_mode": hex_argb(shadow),
                    "dark_mode": hex_argb(accent),
                },
                "oalgocraft:theme": {
                    "light_mode": hex_argb(body),
                    "dark_mode": hex_argb(light),
                },
            },
        })

    update_lang(LANG_DIR / "en_us.json", en_updates)
    update_lang(LANG_DIR / "it_it.json", it_updates)
    print(f"Generated 16 Age book icons, 16 models, 16 client item defs, 16 GuideME descriptors, "
          f"and {len(en_updates)} lang entries per locale.")


if __name__ == "__main__":
    main()
