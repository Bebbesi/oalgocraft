#!/usr/bin/env python3
"""Deterministic, idempotent MC 26.4 / NeoForge 26.4.0.32-beta recipe, tag & physics data patcher.

Fixes verified across full 134-JAR R2 pack audit:

1. Create-Suite-26.4.jar
   - [P0 FATAL — create_dragons_plus]: Guard orphaned fragile fluid tank recipes & recipe
     unlock advancements with NeoForge 26.4 `neoforge:registered` conditions (mirroring
     their existing block loot tables) so fresh installs where `create_dragons_plus-local.toml`
     defaults `"fluid/fragile_fluid_tank" = true` do not crash `RegistryDataLoader` with
     `Unknown registry key -> Unbound values in minecraft:recipe`:
       * data/create_dragons_plus/recipe/crafting/fragile_fluid_tank.json
       * data/create_dragons_plus/recipe/crafting/levitite_fragile_fluid_tank.json
       * data/create_dragons_plus/advancement/recipes/fragile_fluid_tank.json
       * data/create_dragons_plus/advancement/recipes/levitite_fragile_fluid_tank.json
   - [P1 ERROR x4 — creatingspace / Almost Unified]: Remove `creatingspace:deepslate_nickel_ore`
     from `data/c/tags/block/ores_in_ground/stone.json` (already in `deepslate.json`),
     eliminating Almost Unified stone-variant tag conflict errors on boot and `/reload`.
   - [P2 DEBUG x45 — sable / copycats]: Remove stale
     `data/copycats/physics_block_properties/copycat_catwalk.json` (`copycats:copycat_catwalk`
     is an item-only `BlockItem` placing `copycats:copycat_board`, which already has identical
     `sable:mass=0.25, sable:volume=0.25` in `copycat_board.json`).

2. FarmersDelight-Suite-26.4.jar
   - [P0 LATENT — delightful x ars_nouveau]: In `data/ars_nouveau/recipe/source_berry_pie_alt1.json`,
     replace unregistered item ID `ars_nouveau:source_berry` with `ars_nouveau:sourceberry_bush`
     (matching Ars Nouveau's own `source_berry_pie.json`), preventing a `RegistryDataLoader`
     crash if `source_berry_pie_slice` is disabled in `delightful-local.toml`.
   - [P1 SCHEMA — delightful x create]: In
     `data/create/recipe/rose_quartz_block_from_rose_quartz_stonecutting.json`, migrate legacy
     MC 1.20.4 `"result": "create:rose_quartz_block", "count": 2` to MC 26.4 `ItemStackTemplate`
     object `"result": {"id": "create:rose_quartz_block", "count": 2}` (removing top-level
     `"count"`, which `SingleItemRecipe` ignores, halving stonecutter yield).
   - [P2 TAG — fruitsdelight]: Remove malformed empty-path entry `{"id": "biomesoplenty:", ...}`
     from `data/fruitsdelight/tags/worldgen/biome/compat/warm.json`.

Preserves entry order, timestamps, attributes, and `ZIP_STORED` (with CRC32 + size) on all
originally stored entries (including nested `META-INF/jarjar/*.jar` and `META-INF/jars/*.jar`),
strips JAR signature files if present when rewriting, and validates `testzip() is None` before
atomic replacement.

Usage:
    python port/tools/patch_xhbh_recipes_tags_26_4.py --check <mods_dir_or_jar>...
    python port/tools/patch_xhbh_recipes_tags_26_4.py --apply <mods_dir_or_jar>...
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

from jar_tools import (
    atomic_replace,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

CREATE_SUITE_JAR = "Create-Suite-26.4.jar"
FARMERS_DELIGHT_SUITE_JAR = "FarmersDelight-Suite-26.4.jar"
SUPPORTED_JARS: tuple[str, ...] = (CREATE_SUITE_JAR, FARMERS_DELIGHT_SUITE_JAR)

# Create-Suite targets
CDP_FRAGILE_GUARDS: dict[str, tuple[str, ...]] = {
    "data/create_dragons_plus/recipe/crafting/fragile_fluid_tank.json": (
        "create_dragons_plus:fragile_fluid_tank",
    ),
    "data/create_dragons_plus/recipe/crafting/levitite_fragile_fluid_tank.json": (
        "create_dragons_plus:fragile_fluid_tank",
        "create_dragons_plus:levitite_fragile_fluid_tank",
    ),
    "data/create_dragons_plus/advancement/recipes/fragile_fluid_tank.json": (
        "create_dragons_plus:fragile_fluid_tank",
    ),
    "data/create_dragons_plus/advancement/recipes/levitite_fragile_fluid_tank.json": (
        "create_dragons_plus:fragile_fluid_tank",
        "create_dragons_plus:levitite_fragile_fluid_tank",
    ),
}
STONE_ORES_TAG = "data/c/tags/block/ores_in_ground/stone.json"
ERRONEOUS_DEEPSLATE_ORE = "creatingspace:deepslate_nickel_ore"
STALE_CATWALK_PHYSICS = "data/copycats/physics_block_properties/copycat_catwalk.json"
BOARD_PHYSICS_PRECONDITION = "data/copycats/physics_block_properties/copycat_board.json"

# FarmersDelight-Suite targets
SOURCE_BERRY_PIE_ALT1 = "data/ars_nouveau/recipe/source_berry_pie_alt1.json"
BAD_SOURCE_BERRY = "ars_nouveau:source_berry"
GOOD_SOURCE_BERRY = "ars_nouveau:sourceberry_bush"
ROSE_QUARTZ_STONECUTTING = "data/create/recipe/rose_quartz_block_from_rose_quartz_stonecutting.json"
FRUITS_WARM_BIOME_TAG = "data/fruitsdelight/tags/worldgen/biome/compat/warm.json"


def _encode_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _has_registered_guard(conds: list[Any], item_id: str) -> bool:
    for c in conds:
        if (
            isinstance(c, dict)
            and c.get("type") == "neoforge:registered"
            and c.get("value") == item_id
            and c.get("registry", "minecraft:item") in ("minecraft:item", "item")
        ):
            return True
    return False


def _strip_manifest_digests(manifest_bytes: bytes) -> bytes:
    """Strip per-entry signature digest sections from MANIFEST.MF when rewriting signed JARs."""
    text = manifest_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n")
    main_section = text.split("\n\n", 1)[0]
    cleaned_lines = [
        ln
        for ln in main_section.splitlines()
        if not re.match(r"^(SHA-256|SHA1|SHA-512|MD5)-Digest", ln, re.IGNORECASE)
    ]
    return ("\r\n".join(cleaned_lines) + "\r\n\r\n").encode("utf-8")


def _rewrite_jar_atomic_with_removals(
    jar_path: Path,
    replacements: dict[str, bytes],
    removals: set[str],
) -> None:
    """Atomically rewrite jar_path applying replacements & removals while preserving ZIP_STORED."""
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    expected_stored: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            infos = zin.infolist()
            had_sigs = any(is_signature_entry(i.filename) for i in infos)
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in infos:
                    name = info.filename
                    if name in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                    seen.add(name)
                    if name in removals:
                        continue
                    if had_sigs and is_signature_entry(name):
                        continue
                    if name in replacements:
                        data = replacements[name]
                    elif had_sigs and name == "META-INF/MANIFEST.MF":
                        data = _strip_manifest_digests(zin.read(name))
                    else:
                        data = zin.read(name)
                    if info.compress_type == zipfile.ZIP_STORED:
                        expected_stored.add(name)
                    write_zip_entry(zout, info, data)

        # Verify ZIP integrity, uniqueness, removals, and ZIP_STORED preservation
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            out_infos = zchk.infolist()
            out_names = [i.filename for i in out_infos]
            if len(out_names) != len(set(out_names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            out_map = {i.filename: i for i in out_infos}
            for rem in removals:
                if rem in out_map:
                    raise ValueError(f"Removed entry still present in {jar_path.name}: {rem}")
            for st_name in expected_stored:
                if st_name not in out_map:
                    raise ValueError(f"Expected stored entry missing in {jar_path.name}: {st_name}")
                if out_map[st_name].compress_type != zipfile.ZIP_STORED:
                    raise ValueError(
                        f"ZIP_STORED not preserved for {st_name} in {jar_path.name}: "
                        f"got {out_map[st_name].compress_type}"
                    )

        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def plan_create_suite(jar_path: Path) -> tuple[dict[str, bytes], set[str], list[str]]:
    replacements: dict[str, bytes] = {}
    removals: set[str] = set()
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # Precondition sanity checks
        for req_entry in (*CDP_FRAGILE_GUARDS.keys(), STONE_ORES_TAG, BOARD_PHYSICS_PRECONDITION):
            if req_entry not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {req_entry} in {jar_path}")

        # 1. P0 create_dragons_plus fragile_fluid_tank recipes & recipe advancements
        for entry, required_items in CDP_FRAGILE_GUARDS.items():
            obj = json.loads(zf.read(entry).decode("utf-8-sig"))
            if not isinstance(obj, dict):
                raise RuntimeError(f"PRECONDITION_MISMATCH: non-object JSON in {entry}")
            conds = obj.get("neoforge:conditions")
            if not isinstance(conds, list):
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing neoforge:conditions list in {entry}")
            added: list[str] = []
            new_conds = list(conds)
            for item_id in required_items:
                if not _has_registered_guard(new_conds, item_id):
                    new_conds.append({"type": "neoforge:registered", "value": item_id})
                    added.append(item_id)
            if added:
                obj["neoforge:conditions"] = new_conds
                replacements[entry] = _encode_json(obj)
                notes.append(f"{entry}: +neoforge:registered({', '.join(added)})")

        # 2. P1 creatingspace:deepslate_nickel_ore in c:ores_in_ground/stone.json
        stone_obj = json.loads(zf.read(STONE_ORES_TAG).decode("utf-8-sig"))
        if not isinstance(stone_obj, dict) or not isinstance(stone_obj.get("values"), list):
            raise RuntimeError(f"PRECONDITION_MISMATCH: invalid tag JSON in {STONE_ORES_TAG}")
        old_vals = stone_obj["values"]
        new_vals = [
            v
            for v in old_vals
            if not (
                v == ERRONEOUS_DEEPSLATE_ORE
                or (isinstance(v, dict) and v.get("id") == ERRONEOUS_DEEPSLATE_ORE)
            )
        ]
        if len(new_vals) != len(old_vals):
            stone_obj["values"] = new_vals
            replacements[STONE_ORES_TAG] = _encode_json(stone_obj)
            notes.append(
                f"{STONE_ORES_TAG}: removed {ERRONEOUS_DEEPSLATE_ORE} "
                f"({len(old_vals)} -> {len(new_vals)} entries)"
            )

        # 3. P2 stale copycats:copycat_catwalk physics_block_properties entry
        if STALE_CATWALK_PHYSICS in names:
            removals.add(STALE_CATWALK_PHYSICS)
            notes.append(f"{STALE_CATWALK_PHYSICS}: removed stale non-block selector entry")

    return replacements, removals, notes


def plan_farmers_delight_suite(jar_path: Path) -> tuple[dict[str, bytes], set[str], list[str]]:
    replacements: dict[str, bytes] = {}
    removals: set[str] = set()
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req_entry in (SOURCE_BERRY_PIE_ALT1, ROSE_QUARTZ_STONECUTTING, FRUITS_WARM_BIOME_TAG):
            if req_entry not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {req_entry} in {jar_path}")

        # 4. Latent P0: ars_nouveau:source_berry -> ars_nouveau:sourceberry_bush
        pie_obj = json.loads(zf.read(SOURCE_BERRY_PIE_ALT1).decode("utf-8-sig"))
        if not isinstance(pie_obj, dict) or not isinstance(pie_obj.get("ingredients"), list):
            raise RuntimeError(f"PRECONDITION_MISMATCH: invalid recipe JSON in {SOURCE_BERRY_PIE_ALT1}")
        old_ings = pie_obj["ingredients"]
        new_ings = [GOOD_SOURCE_BERRY if x == BAD_SOURCE_BERRY else x for x in old_ings]
        if new_ings != old_ings:
            pie_obj["ingredients"] = new_ings
            replacements[SOURCE_BERRY_PIE_ALT1] = _encode_json(pie_obj)
            n_rep = sum(1 for x in old_ings if x == BAD_SOURCE_BERRY)
            notes.append(
                f"{SOURCE_BERRY_PIE_ALT1}: {BAD_SOURCE_BERRY} -> {GOOD_SOURCE_BERRY} ({n_rep}x)"
            )

        # 5. P1 schema: stonecutting top-level count=2 ignored on bare string result
        rq_obj = json.loads(zf.read(ROSE_QUARTZ_STONECUTTING).decode("utf-8-sig"))
        if not isinstance(rq_obj, dict):
            raise RuntimeError(f"PRECONDITION_MISMATCH: invalid recipe JSON in {ROSE_QUARTZ_STONECUTTING}")
        res = rq_obj.get("result")
        top_count = rq_obj.get("count")
        if isinstance(res, str) and isinstance(top_count, int):
            rq_obj["result"] = {"id": res, "count": top_count}
            rq_obj.pop("count", None)
            replacements[ROSE_QUARTZ_STONECUTTING] = _encode_json(rq_obj)
            notes.append(
                f"{ROSE_QUARTZ_STONECUTTING}: migrated result={res!r} + count={top_count} -> "
                f"ItemStackTemplate object"
            )
        elif not (isinstance(res, dict) and res.get("id") == "create:rose_quartz_block" and res.get("count") == 2 and "count" not in rq_obj):
            raise RuntimeError(
                f"PRECONDITION_MISMATCH: unexpected result/count in {ROSE_QUARTZ_STONECUTTING}: "
                f"result={res!r}, count={top_count!r}"
            )

        # 6. P2 tag: empty-path biome entry "biomesoplenty:"
        warm_obj = json.loads(zf.read(FRUITS_WARM_BIOME_TAG).decode("utf-8-sig"))
        if not isinstance(warm_obj, dict) or not isinstance(warm_obj.get("values"), list):
            raise RuntimeError(f"PRECONDITION_MISMATCH: invalid tag JSON in {FRUITS_WARM_BIOME_TAG}")
        old_wvals = warm_obj["values"]
        new_wvals = [
            v
            for v in old_wvals
            if not (
                v == "biomesoplenty:"
                or (isinstance(v, dict) and v.get("id") == "biomesoplenty:")
            )
        ]
        if len(new_wvals) != len(old_wvals):
            warm_obj["values"] = new_wvals
            replacements[FRUITS_WARM_BIOME_TAG] = _encode_json(warm_obj)
            notes.append(
                f"{FRUITS_WARM_BIOME_TAG}: removed malformed empty-path 'biomesoplenty:' "
                f"({len(old_wvals)} -> {len(new_wvals)} entries)"
            )

    return replacements, removals, notes


PLANNERS = {
    CREATE_SUITE_JAR: plan_create_suite,
    FARMERS_DELIGHT_SUITE_JAR: plan_farmers_delight_suite,
}


def resolve_targets(raw_paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_paths:
        p = Path(raw)
        if not p.exists():
            raise FileNotFoundError(f"Target path not found: {p}")
        if p.is_dir():
            for name in SUPPORTED_JARS:
                cand = p / name
                if cand.is_file():
                    rp = cand.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        found.append(cand)
        elif p.is_file():
            if p.name not in PLANNERS:
                raise ValueError(
                    f"Unsupported JAR {p.name}; expected one of: {', '.join(SUPPORTED_JARS)}"
                )
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(p)
        else:
            raise FileNotFoundError(f"Not a file or directory: {p}")
    if not found:
        raise FileNotFoundError(
            f"None of ({', '.join(SUPPORTED_JARS)}) found under: {', '.join(raw_paths)}"
        )
    return found


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Patch MC 26.4 recipe, tag, and Sable physics data bugs in Create-Suite and FarmersDelight-Suite."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check",
        nargs="+",
        metavar="PATH",
        help="Check target JAR(s) or mods directory without modifying files (exit 1 if pending).",
    )
    mode.add_argument(
        "--apply",
        nargs="+",
        metavar="PATH",
        help="Apply fixes atomically in-place to target JAR(s) or mods directory.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    apply = args.apply is not None
    raw_paths = args.apply if apply else args.check

    try:
        targets = resolve_targets(raw_paths)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    total_pending = 0
    patched_jars = 0

    for jar_path in targets:
        planner = PLANNERS[jar_path.name]
        try:
            replacements, removals, notes = planner(jar_path)
        except Exception as exc:
            print(f"ERROR [{jar_path.name}]: {exc}", file=sys.stderr)
            return 2

        n_changes = len(replacements) + len(removals)
        total_pending += n_changes
        if n_changes == 0:
            print(f"[OK] {jar_path.name}: already patched (0 pending) sha256={sha256_file(jar_path)[:16]}")
            continue

        if not apply:
            print(f"[PENDING] {jar_path.name}: {n_changes} change(s)")
            for note in notes:
                print(f"  - {note}")
        else:
            before_sha = sha256_file(jar_path)
            _rewrite_jar_atomic_with_removals(jar_path, replacements, removals)
            after_sha = sha256_file(jar_path)
            patched_jars += 1
            print(
                f"[PATCHED] {jar_path.name}: {n_changes} change(s) "
                f"sha256={before_sha[:12]}..->{after_sha[:12]}.."
            )
            for note in notes:
                print(f"  - {note}")

    if not apply:
        print(f"xhbh-recipes-tags check: jars={len(targets)} pending_changes={total_pending}")
        return 1 if total_pending > 0 else 0

    print(
        f"xhbh-recipes-tags apply: jars={len(targets)} patched_jars={patched_jars} "
        f"applied_changes={total_pending}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
