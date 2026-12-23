#!/usr/bin/env python3
"""
v23 MaterialBaker missing `particle` texture fix for tech-suite `builtin/entity` item models.

Root cause (caught in live MC 26.4 client QA):
  MC 26.4's `MaterialBaker` logs a WARN for `builtin/entity` item models that lack
  a `"textures": {"particle": ...}` definition.

Targets (7 models across 3 tech JARs):
  - `--target ae2` (`AE2-Suite-26.4.jar`, preserving #406):
    * `assets/appliedtacz/models/item/ammo_workbench.json` -> `minecraft:block/iron_block`
    * `assets/appliedtacz/models/item/attachment_workbench.json` -> `minecraft:block/iron_block`
    * `assets/appliedtacz/models/item/gun_smith_table.json` -> `minecraft:block/iron_block`
  - `--target productivebees` (`productivebees-26.4-13.13.0.jar`, preserving #414):
    * `assets/productivebees/models/item/stone_chip.json` -> `minecraft:block/stone`
    * `assets/productivebees/models/item/wood_chip.json` -> `minecraft:block/oak_planks`
    * `assets/productivebees/models/item/jar_oak.json` -> `minecraft:block/glass`
  - `--target ie` (`ImmersiveEngineering-Suite-26.4.jar`, preserving #401):
    * `assets/immersivepetroleum/models/item/auto_lube.json` -> `minecraft:block/iron_block`
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path

FIXED_ZIP_TIME = (2026, 12, 23, 0, 0, 0)

TARGETS: dict[str, dict[str, str]] = {
    "ae2": {
        "assets/appliedtacz/models/item/ammo_workbench.json": "minecraft:block/iron_block",
        "assets/appliedtacz/models/item/attachment_workbench.json": "minecraft:block/iron_block",
        "assets/appliedtacz/models/item/gun_smith_table.json": "minecraft:block/iron_block",
    },
    "productivebees": {
        "assets/productivebees/models/item/stone_chip.json": "minecraft:block/stone",
        "assets/productivebees/models/item/wood_chip.json": "minecraft:block/oak_planks",
        "assets/productivebees/models/item/jar_oak.json": "minecraft:block/glass",
    },
    "ie": {
        "assets/immersivepetroleum/models/item/auto_lube.json": "minecraft:block/iron_block",
    },
}


def rewrite_jar_deterministic(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in updates:
                    ninfo = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ninfo.compress_type = info.compress_type
                    ninfo.external_attr = info.external_attr
                    zout.writestr(ninfo, updates[info.filename])
                else:
                    ninfo = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    ninfo.compress_type = info.compress_type
                    ninfo.external_attr = info.external_attr
                    ninfo.comment = info.comment
                    ninfo.extra = info.extra
                    zout.writestr(ninfo, zin.read(info.filename))

        with zipfile.ZipFile(tmp_path, "r") as check:
            bad = check.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
            names = check.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError("Duplicate ZIP entries detected after rewrite")
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_patcher(jar_path: Path, target_name: str, check_only: bool) -> int:
    entries = TARGETS[target_name]
    updates: dict[str, bytes] = {}
    already = 0

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry, particle_tex in entries.items():
            if entry not in names:
                print(f"MISSING_ENTRY: {entry}", file=sys.stderr)
                return 2
            raw = zf.read(entry).decode("utf-8")
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                print(f"INVALID_JSON: {entry}: {exc}", file=sys.stderr)
                return 2
            if not isinstance(data, dict):
                print(f"UNEXPECTED_JSON_TYPE: {entry}", file=sys.stderr)
                return 2

            textures = data.get("textures")
            if isinstance(textures, dict) and isinstance(textures.get("particle"), str) and textures["particle"]:
                already += 1
                continue

            if not isinstance(textures, dict):
                textures = {}
                data["textures"] = textures
            textures["particle"] = particle_tex
            rendered = json.dumps(data, indent=2, sort_keys=True) + "\n"
            updates[entry] = rendered.encode("utf-8")

    if not updates:
        print(f"PATCHED target={target_name} models={already}")
        return 0
    if check_only:
        print(f"UNPATCHED target={target_name} missing_particle={len(updates)} already={already}")
        return 1

    rewrite_jar_deterministic(jar_path, updates)
    print(f"APPLIED target={target_name} updated={len(updates)} already={already}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Add missing particle textures to tech-suite builtin/entity item models."
    )
    parser.add_argument("--target", required=True, choices=sorted(TARGETS.keys()), help="Target tech JAR")
    parser.add_argument("--jar", required=True, type=Path, help="Path to target JAR")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--check", action="store_true", help="Check only: 0=patched, 1=unpatched, 2=mismatch")
    mode_group.add_argument("--apply", action="store_true", help="Apply patch in-place (default)")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"JAR not found: {args.jar}", file=sys.stderr)
        return 2
    return run_patcher(args.jar, target_name=args.target, check_only=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
