#!/usr/bin/env python3
"""Fix broken Bloxys advancement recipe rewards and misplaced structure tags in Worldgen-Suite-26.4.jar.

Fixes two confirmed datapack defects:
1. data/bloxysstructures/advancement/bloxys_structures_advancement.json:
   removes 13 dead "bloxysstructures:deleted_mod_element" entries from rewards.recipes.
2. data/minecraft/tags/biome/worldgen/structure/{cats_spawn_in,on_jungle_explorer_maps,on_treasure_maps,ruined_portal}.json:
   these 4 structure tag files live in the wrong directory (tags/biome/worldgen/structure/ instead of
   tags/worldgen/structure/). Merges any missing valid entries (additionalstructures:villager_house_1..4 into
   cats_spawn_in, additionalstructures:underground_nether_portal into ruined_portal) into the canonical
   data/minecraft/tags/worldgen/structure/*.json files.
   Note: the original misplaced files are intentionally retained because MC 26.4 ignores
   tags/biome/worldgen/structure/ and patch_swarm_v25_slice26_worldgen_26_4.py asserts
   on_jungle_explorer_maps.json and on_treasure_maps.json exist at the source path.

Usage:
  python port/tools/patch_bh_worldgen_adv_tags_26_4.py --check <Worldgen-Suite-26.4.jar>
  python port/tools/patch_bh_worldgen_adv_tags_26_4.py --apply <Worldgen-Suite-26.4.jar>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

BLOXYS_ADV = "data/bloxysstructures/advancement/bloxys_structures_advancement.json"
DEAD_RECIPE = "bloxysstructures:deleted_mod_element"
MISPLACED_TAGS = (
    "cats_spawn_in.json",
    "on_jungle_explorer_maps.json",
    "on_treasure_maps.json",
    "ruined_portal.json",
)
BAD_PREFIX = "data/minecraft/tags/biome/worldgen/structure/"
GOOD_PREFIX = "data/minecraft/tags/worldgen/structure/"
SIG_EXTS = (".SF", ".RSA", ".DSA", ".EC")


def _entry_key(entry: object) -> str:
    return json.dumps(entry, sort_keys=True, separators=(",", ":"))


def _is_sig_file(name: str) -> bool:
    upper = name.upper()
    return upper.startswith("META-INF/") and "/" not in upper[9:] and upper.endswith(SIG_EXTS)


def compute_changes(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str], list[str]]:
    """Return (replacements, removals, human-readable issue list) without writing."""
    names = set(zf.namelist())
    replacements: dict[str, bytes] = {}
    removals: set[str] = set()
    issues: list[str] = []

    if BLOXYS_ADV in names:
        raw = zf.read(BLOXYS_ADV)
        data = json.loads(raw.decode("utf-8"))
        recipes = data.get("rewards", {}).get("recipes")
        if isinstance(recipes, list):
            cleaned = [r for r in recipes if r != DEAD_RECIPE]
            removed_count = len(recipes) - len(cleaned)
            if removed_count > 0:
                data["rewards"]["recipes"] = cleaned
                replacements[BLOXYS_ADV] = (json.dumps(data, indent=2) + "\n").encode("utf-8")
                issues.append(f"{BLOXYS_ADV}: {removed_count}x {DEAD_RECIPE}")

    for fname in MISPLACED_TAGS:
        bad_path = BAD_PREFIX + fname
        if bad_path not in names:
            continue
        good_path = GOOD_PREFIX + fname
        bad_data = json.loads(zf.read(bad_path).decode("utf-8"))
        bad_values = bad_data.get("values", [])
        if good_path in names:
            good_data = json.loads(zf.read(good_path).decode("utf-8"))
        else:
            good_data = {"replace": False, "values": []}

        existing = {_entry_key(v) for v in good_data.get("values", [])}
        added: list[object] = []
        for entry in bad_values:
            key = _entry_key(entry)
            if key not in existing:
                good_data.setdefault("values", []).append(entry)
                existing.add(key)
                added.append(entry)

        if added:
            replacements[good_path] = (json.dumps(good_data, indent=2) + "\n").encode("utf-8")
            issues.append(f"{good_path}: merge {len(added)} missing entries from {bad_path}")

    return replacements, removals, issues


def write_patched(jar_path: Path, replacements: dict[str, bytes], removals: set[str]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.stem + ".", suffix=".tmp.jar", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            has_sigs = any(_is_sig_file(info.filename) for info in zin.infolist())
            written: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w") as zout:
                for info in zin.infolist():
                    name = info.filename
                    if name in removals or (has_sigs and _is_sig_file(name)):
                        continue
                    new_info = zipfile.ZipInfo(filename=name, date_time=info.date_time)
                    new_info.compress_type = info.compress_type
                    new_info.external_attr = info.external_attr
                    new_info.internal_attr = info.internal_attr
                    new_info.create_system = info.create_system
                    new_info.comment = info.comment
                    new_info.extra = info.extra
                    if name in replacements:
                        zout.writestr(new_info, replacements[name])
                    elif name.endswith(".jar") and info.compress_type == zipfile.ZIP_STORED:
                        raw = zin.read(info)
                        new_info.file_size = len(raw)
                        new_info.compress_size = len(raw)
                        new_info.CRC = info.CRC
                        zout.writestr(new_info, raw, compress_type=zipfile.ZIP_STORED)
                    else:
                        zout.writestr(new_info, zin.read(info))
                    written.add(name)
                for name, payload in sorted(replacements.items()):
                    if name not in written:
                        ni = zipfile.ZipInfo(filename=name, date_time=(2025, 1, 1, 0, 0, 0))
                        ni.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(ni, payload)
        os.replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 only if patch is already applied")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently in place")
    parser.add_argument("jar", type=Path, help="Path to Worldgen-Suite-26.4.jar")
    args = parser.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 1

    with zipfile.ZipFile(args.jar, "r") as zf:
        replacements, removals, issues = compute_changes(zf)

    if not issues:
        print(f"OK: {args.jar.name} already patched")
        return 0

    if args.check:
        print(f"PENDING: {args.jar.name} ({len(issues)} change(s)):")
        for issue in issues:
            print(f"  - {issue}")
        return 1

    write_patched(args.jar, replacements, removals)
    print(f"PATCHED: {args.jar.name} ({len(issues)} change(s)):")
    for issue in issues:
        print(f"  - {issue}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
