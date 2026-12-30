#!/usr/bin/env python3
"""Deterministic, idempotent zero-WARN client/book/animation patcher (2 mod JARs, MC 26.4 / Java 25).

Fixes live WARNs observed on client startup and world join across 2 mod JARs:

  1. jegn-1.8.5+neoforge26.4.jar
     - Fixes `assets/jeg/textures/animated/gun/finger_gun.png.mcmeta`:
       `finger_gun.png` is a static 348x174 (2:1) image, not a 2-frame animation,
       but its `.mcmeta` omitted `width`/`height` while specifying `frames: [0]`,
       causing MC's `AnimationMetadataSection.calculateFrameSize` to slice it into
       two 174x174 frames and log `Unused frames in sprite
       jeg:textures/animated/gun/finger_gun.png: [1]` (while cropping the right half).
       Setting `"width": 348, "height": 174` (verified against PNG IHDR) yields a
       single 1x1 frame `[0]` with zero unused frames and preserves the full sprite.

  2. JustDireThings-Suite-26.4.jar
     - Fixes all 6 Patchouli recipe lookup WARNs across all locales (`en_us`, `zh_cn`):
       * `assets/jdte/patchouli_books/jdte_guide/*/entries/crafting-patterns.json`:
         changes `patchouli:crafting` -> `patchouli:smithing` for
         `jdte:advanced_essence_conversion_upgrade` and
         `jdte:ultimate_essence_conversion_upgrade` (both are
         `minecraft:smithing_transform` recipes).
       * `assets/jdte/patchouli_books/jdte_guide/*/entries/upgrades.json`:
         changes `"recipe": "jdte:ae_extraction_upgrade_apply"` (a special dynamic
         smithing recipe with empty `display()`) -> `"recipe": "jdte:ae_extraction_upgrade"`
         (the actual `minecraft:crafting_shapeless` recipe described on the entry).
       * `assets/justdirethings/patchouli_books/justdirethingsbook/*/entries/res_{blazegold,eclipsealloy,ferricore}.json`:
         changes `"recipe": "justdirethings:<metal>_ingot_smelted"` ->
         `"recipe": "minecraft:<metal>_ingot_smelted"` (matching the actual
         `data/minecraft/recipe/<metal>_ingot_smelted.json` smelting recipes).

Invariants enforced:
  - Preserves `ZIP_STORED` on nested JARs (`META-INF/jarjar/*.jar`, `META-INF/jars/*.jar`)
    and directories; strips `.SF/.RSA/.DSA/.EC` signature entries; atomic replace
    with ZIP integrity verification.

Usage:
  python port/tools/patch_v56_zero_warn_polish_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_v56_zero_warn_polish_26_4.py --apply <jar_or_mods_dir>
Exit code: 0 up-to-date or patched, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import zipfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JARS = (
    "JustDireThings-Suite-26.4.jar",
    "jegn-1.8.5+neoforge26.4.jar",
)

JEG_FINGER_GUN_PNG = "assets/jeg/textures/animated/gun/finger_gun.png"
JEG_FINGER_GUN_MCMETA = "assets/jeg/textures/animated/gun/finger_gun.png.mcmeta"

JDTE_SMITHING_RECIPES = {
    "jdte:advanced_essence_conversion_upgrade",
    "jdte:ultimate_essence_conversion_upgrade",
}
JDTE_CRAFTING_RECIPE_REMAPS = {
    "jdte:ae_extraction_upgrade_apply": "jdte:ae_extraction_upgrade",
}
JDT_SMELTING_RECIPE_REMAPS = {
    "justdirethings:blazegold_ingot_smelted": "minecraft:blazegold_ingot_smelted",
    "justdirethings:eclipsealloy_ingot_smelted": "minecraft:eclipsealloy_ingot_smelted",
    "justdirethings:ferricore_ingot_smelted": "minecraft:ferricore_ingot_smelted",
}


def dump_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def png_dimensions(data: bytes) -> tuple[int, int]:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("Invalid PNG header")
    return struct.unpack(">II", data[16:24])


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    if zi.filename in seen:
                        raise ValueError(f"Duplicate entry in source JAR {jar_path.name}: {zi.filename}")
                    seen.add(zi.filename)
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    write_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def plan_jeg_jar(jar_path: Path) -> tuple[dict[str, bytes], list[str]]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if JEG_FINGER_GUN_PNG not in names or JEG_FINGER_GUN_MCMETA not in names:
            raise RuntimeError(f"Expected {JEG_FINGER_GUN_PNG} and .mcmeta in {jar_path.name}")
        width, height = png_dimensions(zf.read(JEG_FINGER_GUN_PNG))
        meta = json.loads(zf.read(JEG_FINGER_GUN_MCMETA).decode("utf-8-sig"))
        anim = meta.get("animation")
        if not isinstance(anim, dict):
            raise RuntimeError(f"Unexpected .mcmeta structure in {JEG_FINGER_GUN_MCMETA}")
        if anim.get("width") != width or anim.get("height") != height or anim.get("frames") != [0]:
            fixed = {
                "animation": {
                    "width": width,
                    "height": height,
                    "frametime": anim.get("frametime", 1),
                    "interpolate": anim.get("interpolate", False),
                    "frames": [0],
                }
            }
            replacements[JEG_FINGER_GUN_MCMETA] = dump_json(fixed)
            notes.append(f"{JEG_FINGER_GUN_MCMETA}: set animation width={width}, height={height}, frames=[0]")
    return replacements, notes


def plan_jdt_jar(jar_path: Path) -> tuple[dict[str, bytes], list[str]]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = sorted(zf.namelist())
        # Verify target recipes exist inside the JAR before pointing Patchouli pages at them.
        name_set = set(names)
        for rid in (
            "jdte:advanced_essence_conversion_upgrade",
            "jdte:ultimate_essence_conversion_upgrade",
            "jdte:ae_extraction_upgrade",
            "minecraft:blazegold_ingot_smelted",
            "minecraft:eclipsealloy_ingot_smelted",
            "minecraft:ferricore_ingot_smelted",
        ):
            ns, path = rid.split(":", 1)
            recipe_entry = f"data/{ns}/recipe/{path}.json"
            if recipe_entry not in name_set:
                raise RuntimeError(f"Missing target recipe {recipe_entry} in {jar_path.name}")

        for entry in names:
            if not entry.endswith(".json") or "/entries/" not in entry:
                continue
            if not (
                entry.startswith("assets/jdte/patchouli_books/")
                or entry.startswith("assets/justdirethings/patchouli_books/")
            ):
                continue
            doc = json.loads(zf.read(entry).decode("utf-8-sig"))
            pages = doc.get("pages")
            if not isinstance(pages, list):
                continue
            changed = False
            for pg in pages:
                if not isinstance(pg, dict):
                    continue
                ptype = pg.get("type")
                recipe = pg.get("recipe")
                if ptype == "patchouli:crafting" and recipe in JDTE_SMITHING_RECIPES:
                    pg["type"] = "patchouli:smithing"
                    notes.append(f"{entry}: {recipe} patchouli:crafting -> patchouli:smithing")
                    changed = True
                elif ptype == "patchouli:crafting" and recipe in JDTE_CRAFTING_RECIPE_REMAPS:
                    new_recipe = JDTE_CRAFTING_RECIPE_REMAPS[recipe]
                    pg["recipe"] = new_recipe
                    notes.append(f"{entry}: {recipe} -> {new_recipe}")
                    changed = True
                elif ptype == "patchouli:smelting" and recipe in JDT_SMELTING_RECIPE_REMAPS:
                    new_recipe = JDT_SMELTING_RECIPE_REMAPS[recipe]
                    pg["recipe"] = new_recipe
                    notes.append(f"{entry}: {recipe} -> {new_recipe}")
                    changed = True
            if changed:
                replacements[entry] = dump_json(doc)
    return replacements, notes


def resolve_targets(target: Path) -> list[tuple[str, Path]]:
    if target.is_file():
        if target.name not in TARGET_JARS:
            raise RuntimeError(f"Unsupported target JAR: {target.name}")
        return [(target.name, target)]
    if target.is_dir():
        found: list[tuple[str, Path]] = []
        for jar_name in TARGET_JARS:
            p = target / jar_name
            if p.is_file():
                found.append((jar_name, p))
        if not found:
            raise RuntimeError(f"None of {TARGET_JARS} found in {target}")
        return found
    raise RuntimeError(f"Target path does not exist: {target}")


def process_target(jar_name: str, jar_path: Path, apply: bool) -> bool:
    if jar_name == "jegn-1.8.5+neoforge26.4.jar":
        replacements, notes = plan_jeg_jar(jar_path)
    elif jar_name == "JustDireThings-Suite-26.4.jar":
        replacements, notes = plan_jdt_jar(jar_path)
    else:
        raise RuntimeError(f"Unexpected jar_name: {jar_name}")

    if not replacements:
        print(f"[OK] {jar_name}: already patched")
        return False

    if not apply:
        print(f"[PENDING] {jar_name}: {len(notes)} change(s)")
        for note in notes:
            print(f"  - {note}")
        return True

    rewrite_jar(jar_path, replacements)
    print(f"[PATCHED] {jar_name}: applied {len(notes)} change(s)")
    for note in notes:
        print(f"  - {note}")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether target JAR(s) need patching")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently to target JAR(s)")
    ap.add_argument("target", type=Path, help="Path to a target JAR or mods directory")
    args = ap.parse_args()

    try:
        targets = resolve_targets(args.target)
        pending_or_changed = False
        for jar_name, jar_path in targets:
            if process_target(jar_name, jar_path, apply=args.apply):
                pending_or_changed = True
        if args.check and pending_or_changed:
            return 1
        return 0
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
