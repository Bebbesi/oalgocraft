#!/usr/bin/env python3
"""
p2y Modonomicon 2.28.1 entry-background & legacy-texture migration for
nourished-0.2.7-beta.5.jar on Minecraft 26.4 / NeoForge 26.4.

Root cause:
  Modonomicon 2.28.1 replaced legacy monolithic book/entry PNG sheets
  (`entry_textures.png`, `book_content.png`, `book_overview.png`,
  `book_frame.png`, `crafting_textures.png`, `single_page_entry.png`,
  `book_frame_*_overlay.png`) and entry `(background_u_index, background_v_index)`
  coordinates with GUI atlas sprites under
  `modonomicon:modonomicon/themes/default/node/entry_backgrounds/*`.

  In `BookEntry$BookEntryData.CODEC`, the optional `"background"` field defaults
  to `GuiSprite.EMPTY`, which wraps `minecraft:missingno` (0x0). Because all 61
  entries in `nourished-0.2.7-beta.5.jar::data/nourished/modonomicon/books/nourished_guide/entries/`
  only carried legacy `background_u_index`/`background_v_index` keys and lacked
  `"background"`, every node in the Nourished Guide rendered a magenta/black
  missing-texture checkerboard square behind its item icon.

Fix (idempotent, preserves all existing Food/Decor/p1/w2 patches):
  1. `data/nourished/modonomicon/books/nourished_guide/book.json`:
     Remove the 9 removed Modonomicon 1.x texture/overlay keys so the book uses
     Modonomicon 2.28.1's default sprite theme cleanly.
  2. `data/nourished/modonomicon/books/nourished_guide/categories/*.json` (7):
     Remove the removed `"entry_textures"` key.
  3. `data/nourished/modonomicon/books/nourished_guide/entries/*/*.json` (61):
     Replace legacy `background_u_index` / `background_v_index` with the exact
     Modonomicon 2.28.1 `EntryBackground` `GuiSprite` object:
       - (0, 1) -> `star_gold` (`EntryBackground.CATEGORY_START`, 26x26)
       - (0, 0) / default -> `square_gold` (`EntryBackground.DEFAULT`, 26x26)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
import zlib
from pathlib import Path
from typing import Any

TARGET_JAR = "nourished-0.2.7-beta.5.jar"

BOOK_PREFIX = "data/nourished/modonomicon/books/nourished_guide/"
BOOK_JSON = BOOK_PREFIX + "book.json"
CATEGORIES_PREFIX = BOOK_PREFIX + "categories/"
ENTRIES_PREFIX = BOOK_PREFIX + "entries/"

LEGACY_BOOK_TEXTURE_KEYS = (
    "book_content_texture",
    "book_overview_texture",
    "crafting_texture",
    "frame_texture",
    "single_page_texture",
    "top_frame_overlay",
    "bottom_frame_overlay",
    "left_frame_overlay",
    "right_frame_overlay",
)

LEGACY_CATEGORY_TEXTURE_KEYS = (
    "entry_textures",
)

SPRITE_SQUARE_GOLD = "modonomicon:modonomicon/themes/default/node/entry_backgrounds/square_gold"
SPRITE_STAR_GOLD = "modonomicon:modonomicon/themes/default/node/entry_backgrounds/star_gold"
SPRITE_CIRCLE_GOLD = "modonomicon:modonomicon/themes/default/node/entry_backgrounds/circle_gold"
SPRITE_HEXAGON_GOLD = "modonomicon:modonomicon/themes/default/node/entry_backgrounds/hexagon_gold"

# Modonomicon 1.x EntryBackground (u, v) -> Modonomicon 2.28.1 EntryBackground sprite mapping.
LEGACY_UV_TO_SPRITE: dict[tuple[int, int], str] = {
    (0, 0): SPRITE_SQUARE_GOLD,   # EntryBackground.DEFAULT
    (0, 1): SPRITE_STAR_GOLD,     # EntryBackground.CATEGORY_START
    (0, 2): SPRITE_CIRCLE_GOLD,   # EntryBackground.LINK
    (0, 3): SPRITE_HEXAGON_GOLD,
}


def make_background(sprite: str) -> dict[str, Any]:
    return {
        "height": 26,
        "sprite": sprite,
        "width": 26,
    }


def is_valid_background(bg: Any) -> bool:
    if isinstance(bg, str):
        return bool(bg) and bg != "minecraft:missingno"
    if isinstance(bg, dict):
        spr = bg.get("sprite")
        return isinstance(spr, str) and bool(spr) and spr != "minecraft:missingno"
    return False


def patch_book_json(obj: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    changed = False
    for key in LEGACY_BOOK_TEXTURE_KEYS:
        if key in obj:
            obj.pop(key)
            changed = True
    return obj, changed


def patch_category_json(obj: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    changed = False
    for key in LEGACY_CATEGORY_TEXTURE_KEYS:
        if key in obj:
            obj.pop(key)
            changed = True
    return obj, changed


def patch_entry_json(obj: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    changed = False
    had_u = "background_u_index" in obj
    had_v = "background_v_index" in obj
    u = obj.pop("background_u_index", 0)
    v = obj.pop("background_v_index", 0)
    if had_u or had_v:
        changed = True

    if not is_valid_background(obj.get("background")):
        u_int = int(u) if isinstance(u, int) else 0
        v_int = int(v) if isinstance(v, int) else 0
        sprite = LEGACY_UV_TO_SPRITE.get((u_int, v_int), SPRITE_SQUARE_GOLD)
        obj["background"] = make_background(sprite)
        changed = True

    return obj, changed


def patch_json_entry(name: str, raw: bytes) -> tuple[bytes, bool]:
    if not name.startswith(BOOK_PREFIX) or not name.endswith(".json"):
        return raw, False
    if name == BOOK_JSON:
        obj = json.loads(raw.decode("utf-8"))
        obj, changed = patch_book_json(obj)
    elif name.startswith(CATEGORIES_PREFIX):
        obj = json.loads(raw.decode("utf-8"))
        obj, changed = patch_category_json(obj)
    elif name.startswith(ENTRIES_PREFIX):
        obj = json.loads(raw.decode("utf-8"))
        obj, changed = patch_entry_json(obj)
    else:
        return raw, False

    if not changed:
        return raw, False
    encoded = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return encoded, True


def resolve_jar(path_arg: str) -> Path:
    p = Path(path_arg)
    if p.is_file():
        return p
    cand = p / TARGET_JAR
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Could not find {TARGET_JAR} in {p}")


def check_jar(jar_path: Path) -> int:
    problems: list[str] = []
    seen_book = False
    seen_cats = 0
    seen_entries = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            name = info.filename
            if not name.startswith(BOOK_PREFIX) or not name.endswith(".json"):
                continue
            raw = zf.read(name)
            try:
                obj = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                problems.append(f"{name}: invalid JSON ({exc})")
                continue

            if name == BOOK_JSON:
                seen_book = True
                legacy = [k for k in LEGACY_BOOK_TEXTURE_KEYS if k in obj]
                if legacy:
                    problems.append(f"{name}: legacy Modonomicon 1.x texture keys present: {legacy}")
            elif name.startswith(CATEGORIES_PREFIX):
                seen_cats += 1
                legacy = [k for k in LEGACY_CATEGORY_TEXTURE_KEYS if k in obj]
                if legacy:
                    problems.append(f"{name}: legacy category texture keys present: {legacy}")
            elif name.startswith(ENTRIES_PREFIX):
                seen_entries += 1
                if "background_u_index" in obj or "background_v_index" in obj:
                    problems.append(f"{name}: legacy background_u/v_index present")
                if not is_valid_background(obj.get("background")):
                    problems.append(f"{name}: missing or invalid 'background' GuiSprite")

    if not seen_book or seen_cats == 0 or seen_entries == 0:
        problems.append(
            f"Incomplete nourished_guide book structure (book={seen_book}, cats={seen_cats}, entries={seen_entries})"
        )

    if problems:
        for p in problems[:25]:
            print(f"PROBLEM: {p}")
        if len(problems) > 25:
            print(f"... and {len(problems) - 25} more problem(s).")
        print(f"CHECK FAILED: {jar_path.name} has {len(problems)} problem(s).")
        return 1

    print(
        f"CHECK OK: {jar_path.name} "
        f"(book=1, categories={seen_cats}, entries={seen_entries}, 0 problem(s))."
    )
    return 0


def apply_jar(jar_path: Path) -> int:
    changed_files: list[str] = []
    entries_out: list[tuple[zipfile.ZipInfo, bytes]] = []

    with zipfile.ZipFile(jar_path, "r") as zin:
        for info in zin.infolist():
            raw = zin.read(info.filename)
            new_raw, changed = patch_json_entry(info.filename, raw)
            if changed:
                changed_files.append(info.filename)
            entries_out.append((info, new_raw))

    if not changed_files:
        print(f"ALREADY_PATCHED: {jar_path.name} (0 changes).")
        return 0

    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp_path, "w") as zout:
            for orig_info, payload in entries_out:
                zi = zipfile.ZipInfo(orig_info.filename, date_time=orig_info.date_time)
                zi.external_attr = orig_info.external_attr
                zi.comment = orig_info.comment
                zi.extra = orig_info.extra
                if orig_info.filename.endswith("/") and len(payload) == 0:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                elif orig_info.filename.lower().endswith(".jar") or orig_info.compress_type == zipfile.ZIP_STORED:
                    # Preserve STORED + CRC32 for nested jars (Jar-in-Jar) and explicitly stored entries.
                    zi.compress_type = zipfile.ZIP_STORED
                    zi.CRC = zlib.crc32(payload) & 0xFFFFFFFF
                    zout.writestr(zi, payload, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, payload, compress_type=zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP member after rewrite: {bad}")
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    print(f"PATCHED: {jar_path.name} ({len(changed_files)} Modonomicon JSON files updated).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Patch nourished-0.2.7-beta.5.jar Modonomicon 2.28.1 entry backgrounds & legacy textures."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="PATH", help="Mods directory or nourished jar to patch in place.")
    group.add_argument("--check", metavar="PATH", help="Mods directory or nourished jar to verify.")
    args = parser.parse_args(argv)

    target = resolve_jar(args.apply or args.check)
    if args.check:
        return check_jar(target)
    return apply_jar(target)


if __name__ == "__main__":
    sys.exit(main())
