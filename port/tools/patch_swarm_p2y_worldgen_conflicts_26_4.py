#!/usr/bin/env python3
"""
Idempotent MC 26.4 / NeoForge worldgen conflict patcher (p2y).

Fixes verified runtime worldgen conflicts across 12 mod jars without dropping
features, biomes, or structures:
  1. Biolith Step 9 feature-order cycles (43 biome JSONs across 7 jars):
     - Move ``minecraft:patch_sugar_cane`` immediately after
       ``minecraft:patch_pumpkin`` (matching vanilla MC 26.4 & 46+ modded biomes).
     - Move ``minecraft:seagrass_swamp`` immediately after
       ``minecraft:glow_lichen`` (idx 1) in ``bloomingnature:marshland`` and
       ``atmospheric:{rainforest,sparse_rainforest}`` (matching vanilla, BOP,
       and ``environmental:cedar_swamp``).
  2. Broken Jigsaw template pool typos & unqualified processor refs:
     - ``dungeons-and-taverns-6.2.0.jar``: length-prefixed NBT replace of
       ``minecraft:minecraft_empty`` -> ``minecraft:empty`` (247 .nbt files,
       1122 occurrences), and normalize unqualified
       ``"illager_manor_generic_degradation"`` ->
       ``"minecraft:illager_manor_generic_degradation"`` (10 template pools;
       processor exists at ``data/minecraft/worldgen/processor_list/``).
     - ``dungeons-and-taverns-ancient-city-overhaul-4.1.jar``: length-prefixed
       NBT replace of ``butterbee:twisted_chicken`` -> ``minecraft:empty``
       (3 ``city_center_*.nbt`` files, 6 occurrences).
     - ``lios_seafaring_dungeons-0.0.8.jar``: length-prefixed NBT replace of
       ``seafaring:oceandungeon/start/sandstone/sandstone/d4_2`` ->
       ``seafaring:oceandungeon/start/sandstone/d4_2`` (2 ``d1_1.nbt`` files:
       ``structure/`` and legacy ``structures/``).
  3. Overworld ``structure_set`` salt collisions (5 unique deterministic salts):
     - ``nova_structures:villages``: ``10387312`` -> ``194827311``
     - ``nova_structures:illager_manor``: ``10387319`` -> ``194827319``
     - ``structory:ruin``: ``992963`` -> ``209929631``
     - ``structory:ruin_quiet``: ``6942069`` -> ``206942069``
     - ``structory:old_manor``: ``22427392`` -> ``222427392``
  4. ``trek-B0.6.2.2.jar`` vs ``Nullscape`` ``end_cities``:
     - Set ``spacing=26, separation=18`` in Trek's
       ``data/minecraft/worldgen/structure_set/end_cities.json`` to match
       Nullscape's 3D End tuning regardless of pack load order.

CLI:
  python patch_swarm_p2y_worldgen_conflicts_26_4.py --check <mods_dir>
  python patch_swarm_p2y_worldgen_conflicts_26_4.py --apply <mods_dir>
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import struct
import sys
import zipfile
from pathlib import Path
from typing import Dict, List, Tuple

STEP9_BIOME_JARS: Tuple[str, ...] = (
    "atmospheric-26.4-7.1.1.jar",
    "letsdo-bloomingnature-neoforge-26.4-1.1.15.jar",
    "alexscaves-2.0.4.jar",
    "environmental-26.4-5.1.0.jar",
    "autumnity-26.4-6.1.1.jar",
    "twilightforest-26.4.0-4.12-universal.jar",
    "Quark-26.4-4.1-490.jar",
)

SEAGRASS_SWAMP_TARGET_BIOMES: Dict[str, Tuple[str, ...]] = {
    "letsdo-bloomingnature-neoforge-26.4-1.1.15.jar": (
        "data/bloomingnature/worldgen/biome/marshland.json",
    ),
    "atmospheric-26.4-7.1.1.jar": (
        "data/atmospheric/worldgen/biome/rainforest.json",
        "data/atmospheric/worldgen/biome/sparse_rainforest.json",
    ),
}

NBT_STRING_FIXES: Dict[str, Tuple[Tuple[bytes, bytes], ...]] = {
    "dungeons-and-taverns-6.2.0.jar": (
        (b"minecraft:minecraft_empty", b"minecraft:empty"),
    ),
    "dungeons-and-taverns-ancient-city-overhaul-4.1.jar": (
        (b"butterbee:twisted_chicken", b"minecraft:empty"),
    ),
    "lios_seafaring_dungeons-0.0.8.jar": (
        (
            b"seafaring:oceandungeon/start/sandstone/sandstone/d4_2",
            b"seafaring:oceandungeon/start/sandstone/d4_2",
        ),
        (
            b"minecraft:start/sandstone/sandstone/d4_2",
            b"minecraft:start/sandstone/d4_2",
        ),
    ),
}

SALT_FIXES: Dict[str, Dict[str, int]] = {
    "dungeons-and-taverns-6.2.0.jar": {
        "data/nova_structures/worldgen/structure_set/villages.json": 194827311,
        "data/nova_structures/worldgen/structure_set/illager_manor.json": 194827319,
    },
    "Structory_26.3_v1.3.18+26.3.jar": {
        "data/structory/worldgen/structure_set/ruin.json": 209929631,
        "data/structory/worldgen/structure_set/ruin_quiet.json": 206942069,
        "data/structory/worldgen/structure_set/old_manor.json": 222427392,
    },
}

TREK_JAR = "trek-B0.6.2.2.jar"
TREK_END_CITIES = "data/minecraft/worldgen/structure_set/end_cities.json"
NULLSCAPE_END_CITIES_SPACING = 26
NULLSCAPE_END_CITIES_SEPARATION = 18

DT_JAR = "dungeons-and-taverns-6.2.0.jar"
DT_UNQUALIFIED_PROC = "illager_manor_generic_degradation"
DT_QUALIFIED_PROC = "minecraft:illager_manor_generic_degradation"

PATCH_SUGAR_CANE = "minecraft:patch_sugar_cane"
PATCH_PUMPKIN = "minecraft:patch_pumpkin"
SEAGRASS_SWAMP = "minecraft:seagrass_swamp"
GLOW_LICHEN = "minecraft:glow_lichen"


def _dump_json(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _lp_bytes(raw: bytes) -> bytes:
    return struct.pack(">H", len(raw)) + raw


def _patch_nbt_bytes(raw: bytes, replacements: Tuple[Tuple[bytes, bytes], ...]) -> Tuple[bytes, int]:
    is_gzip = raw[:2] == b"\x1f\x8b"
    dec = gzip.decompress(raw) if is_gzip else raw
    hits = 0
    for old_b, new_b in replacements:
        old_lp = _lp_bytes(old_b)
        new_lp = _lp_bytes(new_b)
        count = dec.count(old_lp)
        if count:
            dec = dec.replace(old_lp, new_lp)
            hits += count
    if not hits:
        return raw, 0
    out = gzip.compress(dec, compresslevel=6, mtime=0) if is_gzip else dec
    return out, hits


def _patch_step9_biome(raw: bytes, move_seagrass: bool) -> Tuple[bytes, List[str]]:
    data = json.loads(raw.decode("utf-8"))
    features = data.get("features")
    if not isinstance(features, list) or len(features) <= 9 or not isinstance(features[9], list):
        return raw, []
    step9: List[str] = features[9]
    notes: List[str] = []

    if PATCH_SUGAR_CANE in step9 and PATCH_PUMPKIN in step9:
        i_sc = step9.index(PATCH_SUGAR_CANE)
        i_pk = step9.index(PATCH_PUMPKIN)
        if i_sc < i_pk:
            step9.pop(i_sc)
            new_pk = step9.index(PATCH_PUMPKIN)
            step9.insert(new_pk + 1, PATCH_SUGAR_CANE)
            notes.append(f"sugar_cane({i_sc})->after_pumpkin({new_pk + 1})")

    if move_seagrass and SEAGRASS_SWAMP in step9:
        i_sg = step9.index(SEAGRASS_SWAMP)
        target_idx = (step9.index(GLOW_LICHEN) + 1) if GLOW_LICHEN in step9 else 0
        if i_sg > target_idx:
            step9.pop(i_sg)
            step9.insert(target_idx, SEAGRASS_SWAMP)
            notes.append(f"seagrass_swamp({i_sg})->{target_idx}")

    if not notes:
        return raw, []
    return _dump_json(data), notes


def _patch_dt_processor(raw: bytes) -> Tuple[bytes, int]:
    data = json.loads(raw.decode("utf-8"))
    elements = data.get("elements")
    if not isinstance(elements, list):
        return raw, 0
    hits = 0
    for entry in elements:
        if not isinstance(entry, dict):
            continue
        el = entry.get("element")
        if isinstance(el, dict) and el.get("processors") == DT_UNQUALIFIED_PROC:
            el["processors"] = DT_QUALIFIED_PROC
            hits += 1
    if not hits:
        return raw, 0
    return _dump_json(data), hits


def _patch_salt(raw: bytes, new_salt: int) -> Tuple[bytes, bool]:
    data = json.loads(raw.decode("utf-8"))
    placement = data.get("placement")
    if not isinstance(placement, dict):
        return raw, False
    if placement.get("salt") == new_salt:
        return raw, False
    placement["salt"] = new_salt
    return _dump_json(data), True


def _patch_trek_end_cities(raw: bytes) -> Tuple[bytes, bool]:
    data = json.loads(raw.decode("utf-8"))
    placement = data.get("placement")
    if not isinstance(placement, dict):
        return raw, False
    if (
        placement.get("spacing") == NULLSCAPE_END_CITIES_SPACING
        and placement.get("separation") == NULLSCAPE_END_CITIES_SEPARATION
    ):
        return raw, False
    placement["spacing"] = NULLSCAPE_END_CITIES_SPACING
    placement["separation"] = NULLSCAPE_END_CITIES_SEPARATION
    return _dump_json(data), True


def _target_jars() -> List[str]:
    ordered: List[str] = []
    for name in (
        list(STEP9_BIOME_JARS)
        + list(NBT_STRING_FIXES.keys())
        + list(SALT_FIXES.keys())
        + [TREK_JAR]
    ):
        if name not in ordered:
            ordered.append(name)
    return ordered


def _copy_entry_info(src: zipfile.ZipInfo) -> zipfile.ZipInfo:
    dst = zipfile.ZipInfo(src.filename, date_time=src.date_time)
    dst.compress_type = src.compress_type
    dst.comment = src.comment
    dst.extra = src.extra
    dst.internal_attr = src.internal_attr
    dst.external_attr = src.external_attr
    dst.create_system = src.create_system
    dst.create_version = src.create_version
    dst.extract_version = src.extract_version
    dst.flag_bits = src.flag_bits
    return dst


def process_jar(jar_path: Path, apply: bool) -> Tuple[int, List[str]]:
    jar_name = jar_path.name
    changes: List[str] = []
    replacements: Dict[str, bytes] = {}
    seagrass_targets = set(SEAGRASS_SWAMP_TARGET_BIOMES.get(jar_name, ()))
    nbt_fixes = NBT_STRING_FIXES.get(jar_name)
    salt_map = SALT_FIXES.get(jar_name, {})

    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            name = info.filename
            if name.endswith("/"):
                continue

            # 1. Step 9 biome fixes
            if jar_name in STEP9_BIOME_JARS and "/worldgen/biome/" in name and name.endswith(".json"):
                raw = zf.read(info)
                new_raw, notes = _patch_step9_biome(raw, move_seagrass=(name in seagrass_targets))
                if notes:
                    replacements[name] = new_raw
                    changes.append(f"biome {name}: {', '.join(notes)}")
                continue

            # 2. NBT length-prefixed string fixes
            if nbt_fixes and name.endswith(".nbt"):
                raw = zf.read(info)
                new_raw, hits = _patch_nbt_bytes(raw, nbt_fixes)
                if hits:
                    replacements[name] = new_raw
                    changes.append(f"nbt {name}: {hits} replacement(s)")
                continue

            # 2b. Dungeons & Taverns unqualified processor normalization
            if jar_name == DT_JAR and "/worldgen/template_pool/" in name and name.endswith(".json"):
                raw = zf.read(info)
                new_raw, hits = _patch_dt_processor(raw)
                if hits:
                    replacements[name] = new_raw
                    changes.append(f"processor {name}: {hits} normalized")
                continue

            # 3. Structure set salt collisions
            if name in salt_map:
                raw = zf.read(info)
                new_raw, changed = _patch_salt(raw, salt_map[name])
                if changed:
                    replacements[name] = new_raw
                    changes.append(f"salt {name}: -> {salt_map[name]}")
                continue

            # 4. Trek vs Nullscape end_cities
            if jar_name == TREK_JAR and name == TREK_END_CITIES:
                raw = zf.read(info)
                new_raw, changed = _patch_trek_end_cities(raw)
                if changed:
                    replacements[name] = new_raw
                    changes.append(
                        f"end_cities {name}: spacing={NULLSCAPE_END_CITIES_SPACING}, "
                        f"separation={NULLSCAPE_END_CITIES_SEPARATION}"
                    )
                continue

        if apply and replacements:
            tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
            with zipfile.ZipFile(tmp_path, "w") as out_zf:
                for info in zf.infolist():
                    dst = _copy_entry_info(info)
                    if info.filename in replacements:
                        data = replacements[info.filename]
                    else:
                        data = zf.read(info)
                    if info.filename.endswith(".jar"):
                        dst.compress_type = zipfile.ZIP_STORED
                    out_zf.writestr(dst, data)
        else:
            tmp_path = None

    if tmp_path is not None:
        os.replace(tmp_path, jar_path)

    return len(replacements), changes


def main() -> int:
    parser = argparse.ArgumentParser(description="p2y MC 26.4 worldgen conflict patcher")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="MODS_DIR", help="Verify all fixes are applied (exit 0=clean, 1=pending)")
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply all fixes in-place atomically")
    args = parser.parse_args()

    apply = args.apply is not None
    mods_dir = Path(args.apply if apply else args.check)
    if not mods_dir.is_dir():
        print(f"ERROR: mods directory not found: {mods_dir}", file=sys.stderr)
        return 2

    total_entries = 0
    missing_jars: List[str] = []
    for jar_name in _target_jars():
        jar_path = mods_dir / jar_name
        if not jar_path.is_file():
            missing_jars.append(jar_name)
            print(f"MISSING: {jar_name}")
            continue
        count, changes = process_jar(jar_path, apply=apply)
        total_entries += count
        status = "PATCHED" if (apply and count) else ("PENDING" if count else "OK")
        print(f"[{status}] {jar_name}: {count} entries")
        for line in changes[:5]:
            print(f"  - {line}")
        if len(changes) > 5:
            print(f"  - ... ({len(changes) - 5} more)")

    if missing_jars:
        print(f"ERROR: {len(missing_jars)} target jar(s) missing", file=sys.stderr)
        return 2

    if apply:
        print(f"APPLIED: {total_entries} entry update(s) across {len(_target_jars())} jars")
        return 0
    if total_entries:
        print(f"CHECK FAILED: {total_entries} entry update(s) pending")
        return 1
    print(f"CHECK OK: all {len(_target_jars())} jars clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
