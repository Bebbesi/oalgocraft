#!/usr/bin/env python3
"""v1.0.18 Patcher 1: Atlas deduplication, cross-atlas aliasing & UV OOB clamp (MC 26.4).

Idempotent, deterministic, stdlib-only Python 3.12+ patcher covering ONLY resource/atlas/model
entries (zero `.class` or `data/` edits, safe to compose with bytecode patchers):

  1. ImmersiveEngineering-Suite-26.4.jar (34,705 Duplicate sprite WARNs -> 0):
     - Remove unscoped `{"type":"directory","source":"item","prefix":"item/"}` and redundant
       `{"type":"directory","source":"block","prefix":"block/"}` from
       `assets/minecraft/atlases/blocks.json` (which dragged every mod's `item/*` sprites into
       `blocks.png`, doubling VRAM and causing cross-atlas conflicts across the entire pack).
     - Alias `immersiveengineering:item/sawblade_blade` ->
       `immersiveengineering:block/item_ref/sawblade_blade` via `minecraft:single` in
       `blocks.json` and update `assets/immersiveengineering/models/block/metal_multiblock/sawmill.mtl`.

  2. Tinkers-Suite-26.4.jar (1,867 Tinkers armor/trim Duplicate sprite WARNs -> 0):
     - Move item trim `paletted_permutations` and `tconstruct:shield_banner_to_modifier` from
       `assets/minecraft/atlases/blocks.json` to `assets/minecraft/atlases/items.json`, and
       remove the 4 redundant `minecraft:single` `minecraft:trims/items/*_trim` entries already
       defined by vanilla `items.json`.

  3. Create-Suite-26.4.jar (5,287 rejected block models + 643 broken item icons + 13 UV OOB -> 0):
     - `createfood`: Alias all `createfood:item/*` sprites referenced by
       `assets/createfood/models/block/*.json` to `createfood:block/item_ref/*` via
       `minecraft:single` in `assets/minecraft/atlases/blocks.json` and rewrite those refs
       (fixes 5,092 rejected block models + 630 broken item icons).
     - `createbionics`: Alias all `createbionics:item/*` sprites referenced by the Flywheel
       partial models (`assets/createbionics/models/item/*.json` baked on `blocks.png`) to
       `createbionics:block/item_ref/*` in `blocks.json` and rewrite those models (187 rejected -> 0).
     - `createsifter`: Alias `createsifter:item/*_mesh` textures referenced by
       `models/block/meshes/*`, `models/block/sifter/*`, and `models/item/*_mesh.json` to
       `createsifter:block/item_ref/*` (2 rejected block models + 9 broken item icons -> 0).
     - `dndesires`: Alias `create:item/potato_cannon` and
       `dndesires:item/{handheld_saw,drill_head,handheld_drill}` to `*/block/item_ref/*` and
       rewrite the affected models (4 rejected block models + 2 broken item icons -> 0).
     - `extendedwrenches`: Alias the 5 `extendedwrenches:item/extended_wrench/*` textures to
       `extendedwrenches:block/item_ref/extended_wrench/*` and rewrite
       `models/item/extended_wrench/{item,gear}.json` (2 rejected partial models -> 0).
     - `cccbridge`: Alias `cccbridge:item/animatronic/{body,face_happy}` to
       `cccbridge:block/item_ref/animatronic/*` and rewrite `models/item/animatronic_block.json`
       (1 broken item icon -> 0).
     - `createlazytick`: Replace stray `"#missing"` face in `models/item/clock.json` with
       `"#particle"` (1 broken item icon + 1 `#missing` -> 0).
     - `createutilities`: Clamp UV coordinates to `[0, 16]` in `models/block/void_motor/*.json`
       (12 block + 1 item `NativeImage.computeTransparency` UV OOB bake failures -> 0).

  4. spelunkery-26.4.jar (1 rejected partial model -> 0):
     - Alias `spelunkery:item/parachute_model` -> `spelunkery:block/item_ref/parachute_model` in
       `assets/minecraft/atlases/blocks.json` and rewrite `models/entity/parachute.json`.

  5. crimson_curse-26.4.jar (6 broken vanilla item icons + 3 missing textures + #missing -> 0):
     - Alias all vanilla `block/*` textures used inside `assets/minecraft/models/crimson_curse/**/*.json`
       and `assets/minecraft/models/item/mace.json` into `assets/minecraft/atlases/items.json`
       as `minecraft:item/cc_block/*` and rewrite those texture refs (fixes `minecraft:bow`,
       `diamond_sword`, `diamond_axe`, `book`, `allay_spawn_egg`, `ghast_spawn_egg`, `mace`).
     - Fix missing `bloodlink_body`, `item/cc/crimson_stem`, `item/cc/crimsonified_villager`,
       and stray `"#missing"` face refs + missing `particle` in `models/crimson_curse/**/*.json`.

  6. cluttered-26.4.jar (106 block + 15 item UV OOB + missing hanging signs + 3 balustrade -> 0):
     - Clamp UV coordinates outside `[0, 16]` on all `assets/cluttered/models/**/*.json`.
     - Add missing `blockstates/` and `models/block/` for `sycamore_hanging_sign`,
       `sycamore_wall_hanging_sign`, `fluorescent_maple_hanging_sign`, and
       `fluorescent_maple_wall_hanging_sign`.
     - Fix missing namespace `"chalcedony_balustrade"` -> `"cluttered:block/chalcedony_balustrade"`
       in `models/block/balustrade.json` and `models/block/balustrade_side.json`.

Usage:
  python -B patch_swarm_v18_atlas_dedup_and_cross_atlas_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_v18_atlas_dedup_and_cross_atlas_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

BLOCKS_ATLAS = "assets/minecraft/atlases/blocks.json"
ITEMS_ATLAS = "assets/minecraft/atlases/items.json"

TARGET_JARS = (
    "ImmersiveEngineering-Suite-26.4.jar",
    "Tinkers-Suite-26.4.jar",
    "Create-Suite-26.4.jar",
    "Cataclysm-Suite-26.4.jar",
    "McJty-Suite-26.4.jar",
    "macabre-26.4.jar",
    "spelunkery-26.4.jar",
    "crimson_curse-26.4.jar",
    "cluttered-26.4.jar",
)

# Exact Flywheel PartialModel prefixes in createbionics baked on blocks.png
CREATEBIONICS_PARTIAL_RE = re.compile(
    r"^assets/createbionics/models/item/("
    r"anole_item(?:_(?:chest|hat|head|neck|tail1|tail2))?_\d+"
    r"|anole_marking(?:_(?:chest|head|tail1|tail2))?_\d+"
    r"|debug_arrow|debug_cube"
    r"|matchbox_item_\d+|matchbox_item_glow\d+|matchbox_preview_torch"
    r"|organ_(?:bellows|chimney)_[lr]"
    r"|oxhauler_(?:fire|soul_fire|head_item|head_horn[lr][12])"
    r"|replete_body_(?:item(?:_carapace_(?:front|rear)_[lr]|_rear)?|joints)"
    r"|robot_builder_gear"
    r"|seeker_(?:item|pickaxe_item)_\d+"
    r"|whistle_(?:base|end|extension|face)_(?:(?:middle|side)_)?(?:large|medium|small)\d+"
    r")\.json$"
)

DNDESIRES_CROSS_MODELS = (
    "assets/dndesires/models/block/spud_sentry/cannon.json",
    "assets/dndesires/models/block/spud_sentry/item.json",
    "assets/dndesires/models/item/handheld_saw/item.json",
    "assets/dndesires/models/item/handheld_saw/blade.json",
    "assets/dndesires/models/item/handheld_saw/cog.json",
    "assets/dndesires/models/item/handheld_drill/item.json",
    "assets/dndesires/models/item/handheld_drill/cog.json",
    "assets/dndesires/models/item/handheld_drill/drill.json",
    "assets/dndesires/models/item/handheld_drill/head.json",
)

# Anchored filter regexes for unreferenced 1024x1024 / 256x256 entity-only textures in
# createbionics (223 MB raw RGBA; all bytecode refs bind textures directly via RenderType,
# zero AtlasIds/TextureAtlas refs). Shrinks items.png-atlas from 16384x8192 (512 MiB) -> 64-128 MiB.
CREATEBIONICS_ITEMS_ATLAS_FILTERS = (
    "^item/entity/organ/exhaust/.*$",
    "^item/entity/organ/sustain/.*$",
    "^item/entity/organ/organ_(emit|redstone[12]|[0-3])$",
    "^item/entity/organ/oxhauler_[0-2]$",
    "^item/entity/oxhauler/(color|gui)/.*$",
    "^item/entity/oxhauler/oxhauler_([02]|glow[1-3])$",
)

EXTENDEDWRENCHES_CROSS_MODELS = (
    "assets/extendedwrenches/models/item/extended_wrench/item.json",
    "assets/extendedwrenches/models/item/extended_wrench/gear.json",
)

CRIMSON_CURSE_BLOCK_TEX_RE = re.compile(r"^(?:minecraft:)?block/(.+)$")
CRIMSON_CURSE_MISSING_REMAP = {
    "bloodlink_body": "item/cc/bloodlink_body",
    "minecraft:bloodlink_body": "item/cc/bloodlink_body",
    "item/cc/crimson_stem": "item/cc/bloodlink_body",
    "minecraft:item/cc/crimson_stem": "item/cc/bloodlink_body",
    "item/cc/crimsonified_villager": "item/cc/crimsonified_villager_spawn_egg",
    "minecraft:item/cc/crimsonified_villager": "item/cc/crimsonified_villager_spawn_egg",
}


def dump_json(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def parse_json_bytes(raw: bytes) -> object:
    return json.loads(raw.decode("utf-8-sig"))


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes] | None = None) -> None:
    additions = additions or {}
    out_fd, out_name = tempfile.mkstemp(prefix=".v18_atlas_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            def put(name: str, data: bytes, date_time: tuple[int, ...], attr: int, stored: bool) -> None:
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))

            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                if info.is_dir():
                    put(info.filename, b"", ENTRY_TIME, info.external_attr, True)
                    continue
                if info.filename in replacements:
                    data = replacements[info.filename]
                else:
                    data = zin.read(info.filename)
                stored = info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                dt = ENTRY_TIME if info.filename in replacements else (info.date_time or ENTRY_TIME)
                put(info.filename, data, dt, info.external_attr, stored)

            for name in sorted(additions):
                if name in seen:
                    continue
                seen.add(name)
                put(name, additions[name], ENTRY_TIME, 0o100644 << 16, False)

        with zipfile.ZipFile(out_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError(f"testzip failed on {out_path}")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError(f"archive entry verification mismatch on {out_path}")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def add_single_aliases(atlas_obj: dict, aliases: dict[str, str]) -> bool:
    """Ensure every (resource -> sprite) single alias exists in atlas_obj['sources']."""
    sources = atlas_obj.setdefault("sources", [])
    existing: set[tuple[str | None, str | None]] = set()
    for s in sources:
        if isinstance(s, dict) and s.get("type") in ("single", "minecraft:single"):
            existing.add((s.get("resource"), s.get("sprite")))
    changed = False
    for resource, sprite in sorted(aliases.items()):
        if (resource, sprite) not in existing:
            sources.append({
                "type": "minecraft:single",
                "resource": resource,
                "sprite": sprite,
            })
            existing.add((resource, sprite))
            changed = True
    return changed


def clamp_uv_in_model(obj: dict) -> bool:
    """Clamp any element face UV values outside [0, 16] to [0, 16]."""
    elems = obj.get("elements")
    if not isinstance(elems, list):
        return False
    changed = False
    for el in elems:
        if not isinstance(el, dict):
            continue
        faces = el.get("faces")
        if not isinstance(faces, dict):
            continue
        for fobj in faces.values():
            if not isinstance(fobj, dict):
                continue
            uv = fobj.get("uv")
            if isinstance(uv, list) and len(uv) == 4:
                clamped = [max(0.0, min(16.0, float(v))) if (isinstance(v, (int, float)) and (v < 0 or v > 16)) else v for v in uv]
                # Preserve int representation for exact integer boundaries
                clamped = [int(v) if isinstance(v, float) and v in (0.0, 16.0) else v for v in clamped]
                if clamped != uv:
                    fobj["uv"] = clamped
                    changed = True
    return changed


def patch_ie_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if BLOCKS_ATLAS not in names:
            raise RuntimeError(f"missing {BLOCKS_ATLAS} in {jar_path}")
        atlas = parse_json_bytes(zf.read(BLOCKS_ATLAS))
        assert isinstance(atlas, dict)
        orig_sources = atlas.get("sources", [])
        new_sources = []
        removed = 0
        for s in orig_sources:
            if (
                isinstance(s, dict)
                and s.get("type") in ("directory", "minecraft:directory")
                and s.get("source") in ("item", "block")
                and s.get("prefix") in ("item/", "block/")
            ):
                removed += 1
                continue
            new_sources.append(s)
        atlas["sources"] = new_sources
        alias_added = add_single_aliases(
            atlas,
            {"immersiveengineering:item/sawblade_blade": "immersiveengineering:block/item_ref/sawblade_blade"},
        )
        if removed > 0 or alias_added:
            repls[BLOCKS_ATLAS] = dump_json(atlas)

        sawmill_mtl = "assets/immersiveengineering/models/block/metal_multiblock/sawmill.mtl"
        if sawmill_mtl in names:
            mtl_txt = zf.read(sawmill_mtl).decode("utf-8")
            new_mtl = mtl_txt.replace(
                "map_Kd immersiveengineering:item/sawblade_blade",
                "map_Kd immersiveengineering:block/item_ref/sawblade_blade",
            )
            if new_mtl != mtl_txt:
                repls[sawmill_mtl] = new_mtl.encode("utf-8")

    if not repls:
        print(f"[v18-atlas] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v18-atlas] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def add_atlas_filters(atlas_obj: dict, patterns: list[tuple[str, str]]) -> bool:
    """Ensure every anchored (namespace_re, path_re) minecraft:filter exists in atlas_obj['sources']."""
    sources = atlas_obj.setdefault("sources", [])
    existing: set[tuple[str | None, str | None]] = set()
    for s in sources:
        if isinstance(s, dict) and s.get("type") in ("filter", "minecraft:filter"):
            pat = s.get("pattern")
            if isinstance(pat, dict):
                existing.add((pat.get("namespace"), pat.get("path")))
    changed = False
    for ns_re, path_re in patterns:
        if (ns_re, path_re) not in existing:
            sources.append({
                "type": "minecraft:filter",
                "pattern": {"namespace": ns_re, "path": path_re},
            })
            existing.add((ns_re, path_re))
            changed = True
    return changed


def patch_tinkers_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    base_trims = (
        "minecraft:trims/items/helmet_trim",
        "minecraft:trims/items/chestplate_trim",
        "minecraft:trims/items/leggings_trim",
        "minecraft:trims/items/boots_trim",
    )
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if BLOCKS_ATLAS not in names:
            raise RuntimeError(f"missing {BLOCKS_ATLAS} in {jar_path}")
        blocks_atlas = parse_json_bytes(zf.read(BLOCKS_ATLAS))
        assert isinstance(blocks_atlas, dict)
        items_atlas = parse_json_bytes(zf.read(ITEMS_ATLAS)) if ITEMS_ATLAS in names else {"sources": []}
        assert isinstance(items_atlas, dict)

        keep_blocks = []
        move_to_items = []
        dropped_singles = 0
        for s in blocks_atlas.get("sources", []):
            if not isinstance(s, dict):
                keep_blocks.append(s)
                continue
            stype = s.get("type")
            if stype in ("single", "minecraft:single") and str(s.get("resource", "")).startswith("minecraft:trims/items/"):
                dropped_singles += 1
                continue
            if stype in ("paletted_permutations", "minecraft:paletted_permutations") and s.get("palette_key") == "minecraft:trim_base":
                move_to_items.append(s)
                continue
            if stype == "tconstruct:shield_banner_to_modifier":
                move_to_items.append(s)
                continue
            keep_blocks.append(s)

        items_changed = False
        existing_items = items_atlas.setdefault("sources", [])
        existing_serialized = {json.dumps(x, sort_keys=True) for x in existing_items}
        for s in move_to_items:
            ser = json.dumps(s, sort_keys=True)
            if ser not in existing_serialized:
                existing_items.append(s)
                existing_serialized.add(ser)
                items_changed = True
        # Ensure base trim single sprites exist on items.png (needed by tconstruct armor models, 0 dup with blocks.png)
        for res in base_trims:
            entry = {"type": "minecraft:single", "resource": res}
            ser = json.dumps(entry, sort_keys=True)
            if ser not in existing_serialized:
                existing_items.append(entry)
                existing_serialized.add(ser)
                items_changed = True

        if move_to_items or dropped_singles:
            blocks_atlas["sources"] = keep_blocks
            repls[BLOCKS_ATLAS] = dump_json(blocks_atlas)
        if items_changed:
            payload = dump_json(items_atlas)
            if ITEMS_ATLAS in names:
                repls[ITEMS_ATLAS] = payload
            else:
                adds[ITEMS_ATLAS] = payload

    if not repls and not adds:
        print(f"[v18-atlas] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v18-atlas] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} mod, {len(adds)} add)")
    return True


def patch_create_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    aliases: dict[str, str] = {}
    counts = {
        "createfood": 0,
        "createbionics": 0,
        "createsifter": 0,
        "dndesires": 0,
        "extendedwrenches": 0,
        "cccbridge": 0,
        "createlazytick": 0,
        "createutilities_uv": 0,
    }

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if BLOCKS_ATLAS not in names:
            raise RuntimeError(f"missing {BLOCKS_ATLAS} in {jar_path}")
        blocks_atlas = parse_json_bytes(zf.read(BLOCKS_ATLAS))
        assert isinstance(blocks_atlas, dict)

        def png_exists(sprite_id: str) -> bool:
            if ":" in sprite_id:
                ns, path = sprite_id.split(":", 1)
            else:
                ns, path = "minecraft", sprite_id
            return f"assets/{ns}/textures/{path}.png" in names

        def rewrite_item_refs(model_path: str, allowed_prefixes: tuple[str, ...], category: str) -> None:
            if model_path not in names:
                return
            obj = parse_json_bytes(zf.read(model_path))
            if not isinstance(obj, dict):
                return
            texs = obj.get("textures")
            if not isinstance(texs, dict):
                return
            changed = False
            for k, v in list(texs.items()):
                if not isinstance(v, str) or v.startswith("#"):
                    continue
                if any(v.startswith(pref) for pref in allowed_prefixes):
                    ns, rest = v.split(":", 1)
                    if not rest.startswith("item/"):
                        continue
                    if not png_exists(v):
                        continue
                    alias_sprite = f"{ns}:block/item_ref/{rest[5:]}"
                    aliases[v] = alias_sprite
                    texs[k] = alias_sprite
                    changed = True
            if changed:
                repls[model_path] = dump_json(obj)
                counts[category] += 1

        # 1. createfood block models
        for n in sorted(names):
            if n.startswith("assets/createfood/models/block/") and n.endswith(".json"):
                rewrite_item_refs(n, ("createfood:item/",), "createfood")

        # 2. createbionics Flywheel partial models
        for n in sorted(names):
            if CREATEBIONICS_PARTIAL_RE.match(n):
                rewrite_item_refs(n, ("createbionics:item/",), "createbionics")
        for extra_cb in (
            "createbionics:item/entity/matchbox/preview_torch",
            "createbionics:item/entity/organ/organ_3",
        ):
            if png_exists(extra_cb):
                aliases[extra_cb] = "createbionics:block/item_ref/" + extra_cb.split(":item/", 1)[1]

        # 3. createsifter meshes (block + item models mixing block/ and item/)
        for n in sorted(names):
            if (
                (n.startswith("assets/createsifter/models/block/meshes/")
                 or n.startswith("assets/createsifter/models/block/sifter/")
                 or (n.startswith("assets/createsifter/models/item/") and n.endswith("_mesh.json")))
                and n.endswith(".json")
            ):
                rewrite_item_refs(n, ("createsifter:item/",), "createsifter")

        # 4. dndesires cross-atlas models
        for n in DNDESIRES_CROSS_MODELS:
            rewrite_item_refs(n, ("dndesires:item/", "create:item/"), "dndesires")

        # 5. extendedwrenches partial models
        for n in EXTENDEDWRENCHES_CROSS_MODELS:
            rewrite_item_refs(n, ("extendedwrenches:item/",), "extendedwrenches")

        # 6. cccbridge animatronic_block
        rewrite_item_refs("assets/cccbridge/models/item/animatronic_block.json", ("cccbridge:item/",), "cccbridge")

        # 7. createlazytick clock.json stray #missing face
        clock_path = "assets/createlazytick/models/item/clock.json"
        if clock_path in names:
            cobj = parse_json_bytes(zf.read(clock_path))
            if isinstance(cobj, dict):
                c_changed = False
                for el in cobj.get("elements", []):
                    for fobj in (el.get("faces") or {}).values():
                        if fobj.get("texture") == "#missing":
                            fobj["texture"] = "#particle"
                            c_changed = True
                if c_changed:
                    repls[clock_path] = dump_json(cobj)
                    counts["createlazytick"] += 1

        # 8. createutilities void_motor UV OOB
        for n in sorted(names):
            if n.startswith("assets/createutilities/models/block/void_motor/") and n.endswith(".json"):
                uobj = parse_json_bytes(zf.read(n))
                if isinstance(uobj, dict) and clamp_uv_in_model(uobj):
                    repls[n] = dump_json(uobj)
                    counts["createutilities_uv"] += 1

        # 9. createdieselgenerators lighter singles: alias to block/item_ref/* (eliminates 39 dup sprites)
        cdg_rewritten = 0
        blocks_sources = blocks_atlas.get("sources", [])
        cdg_atlas_changed = False
        for s in blocks_sources:
            if (
                isinstance(s, dict)
                and s.get("type") in ("single", "minecraft:single")
                and isinstance(s.get("resource"), str)
                and s["resource"].startswith("createdieselgenerators:item/lighter")
                and not s.get("sprite")
            ):
                rest = s["resource"].split(":item/", 1)[1]
                s["sprite"] = f"createdieselgenerators:block/item_ref/{rest}"
                cdg_atlas_changed = True
        for n in sorted(names):
            if (
                n.startswith("assets/createdieselgenerators/models/item/lighter")
                and n.endswith(".json")
            ):
                lobj = parse_json_bytes(zf.read(n))
                if isinstance(lobj, dict) and isinstance(lobj.get("textures"), dict):
                    lchanged = False
                    for k, v in list(lobj["textures"].items()):
                        if isinstance(v, str) and v.startswith("createdieselgenerators:item/lighter"):
                            rest = v.split(":item/", 1)[1]
                            lobj["textures"][k] = f"createdieselgenerators:block/item_ref/{rest}"
                            aliases[v] = lobj["textures"][k]
                            lchanged = True
                    if lchanged:
                        repls[n] = dump_json(lobj)
                        cdg_rewritten += 1
        if cdg_rewritten:
            counts["cdg_lighters"] = cdg_rewritten

        # Update blocks.json with all collected aliases
        if (aliases and add_single_aliases(blocks_atlas, aliases)) or cdg_atlas_changed:
            repls[BLOCKS_ATLAS] = dump_json(blocks_atlas)

        # 10. Filter 223 MB of unreferenced 1024x1024 / 256x256 createbionics entity PNGs from items.png
        items_atlas = parse_json_bytes(zf.read(ITEMS_ATLAS)) if ITEMS_ATLAS in names else {"sources": []}
        assert isinstance(items_atlas, dict)
        if add_atlas_filters(items_atlas, [("^createbionics$", pat) for pat in CREATEBIONICS_ITEMS_ATLAS_FILTERS]):
            repls[ITEMS_ATLAS] = dump_json(items_atlas)
            counts["cb_vram_filter"] = len(CREATEBIONICS_ITEMS_ATLAS_FILTERS)

    if not repls:
        print(f"[v18-atlas] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    summary = ", ".join(f"{k}={v}" for k, v in counts.items() if v)
    print(f"[v18-atlas] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files, {len(aliases)} aliases; {summary})")
    return True


def patch_spelunkery(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    model_path = "assets/spelunkery/models/entity/parachute.json"
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if model_path not in names:
            raise RuntimeError(f"missing {model_path} in {jar_path}")
        obj = parse_json_bytes(zf.read(model_path))
        assert isinstance(obj, dict)
        texs = obj.get("textures", {})
        changed = False
        for k, v in list(texs.items()):
            if v == "spelunkery:item/parachute_model":
                texs[k] = "spelunkery:block/item_ref/parachute_model"
                changed = True
        if changed:
            repls[model_path] = dump_json(obj)

        blocks_atlas = parse_json_bytes(zf.read(BLOCKS_ATLAS)) if BLOCKS_ATLAS in names else {"sources": []}
        assert isinstance(blocks_atlas, dict)
        if add_single_aliases(
            blocks_atlas,
            {"spelunkery:item/parachute_model": "spelunkery:block/item_ref/parachute_model"},
        ):
            payload = dump_json(blocks_atlas)
            if BLOCKS_ATLAS in names:
                repls[BLOCKS_ATLAS] = payload
            else:
                adds[BLOCKS_ATLAS] = payload

    if not repls and not adds:
        print(f"[v18-atlas] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v18-atlas] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} mod, {len(adds)} add)")
    return True


def patch_crimson_curse(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    aliases: dict[str, str] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        items_atlas = parse_json_bytes(zf.read(ITEMS_ATLAS)) if ITEMS_ATLAS in names else {"sources": []}
        assert isinstance(items_atlas, dict)

        target_models = [
            n for n in sorted(names)
            if n.endswith(".json")
            and (n.startswith("assets/minecraft/models/crimson_curse/") or n == "assets/minecraft/models/item/mace.json")
        ]
        for n in target_models:
            obj = parse_json_bytes(zf.read(n))
            if not isinstance(obj, dict):
                continue
            changed = False
            texs = obj.get("textures")
            if isinstance(texs, dict):
                for k, v in list(texs.items()):
                    if not isinstance(v, str) or v.startswith("#"):
                        continue
                    if v in CRIMSON_CURSE_MISSING_REMAP:
                        texs[k] = CRIMSON_CURSE_MISSING_REMAP[v]
                        v = texs[k]
                        changed = True
                    m = CRIMSON_CURSE_BLOCK_TEX_RE.match(v)
                    if m:
                        bpath = m.group(1)
                        # Some crimson_curse spawn egg textures mistakenly used block/ prefix
                        cc_item_png = f"assets/minecraft/textures/item/cc/{bpath}.png"
                        if cc_item_png in names:
                            texs[k] = f"item/cc/{bpath}"
                            changed = True
                        else:
                            res_id = f"minecraft:block/{bpath}"
                            spr_id = f"minecraft:item/cc_block/{bpath}"
                            aliases[res_id] = spr_id
                            texs[k] = spr_id
                            changed = True
                # Ensure particle exists on custom-element models if textures is non-empty
                if texs and "particle" not in texs and isinstance(obj.get("elements"), list):
                    first_val = next((tv for tv in texs.values() if isinstance(tv, str) and not tv.startswith("#")), None)
                    if first_val:
                        texs["particle"] = first_val
                        changed = True
                # Fix #missing face refs to first valid texture key
                first_key = next((tk for tk, tv in texs.items() if tk != "particle" and isinstance(tv, str)), None)
                if not first_key and "particle" in texs:
                    first_key = "particle"
                if first_key and isinstance(obj.get("elements"), list):
                    for el in obj["elements"]:
                        if not isinstance(el, dict):
                            continue
                        for fobj in (el.get("faces") or {}).values():
                            if isinstance(fobj, dict) and fobj.get("texture") == "#missing":
                                fobj["texture"] = f"#{first_key}"
                                changed = True
            if changed:
                repls[n] = dump_json(obj)

        # Also add stub model for missing minecraft:crimson_curse/bloodlink_marker if referenced
        marker_model = "assets/minecraft/models/crimson_curse/bloodlink_marker.json"
        if marker_model not in names and "assets/minecraft/items/structure_block.json" in names:
            adds[marker_model] = dump_json({
                "parent": "minecraft:item/generated",
                "textures": {"layer0": "minecraft:item/cc/bloodlink_body"},
            })

        if aliases and add_single_aliases(items_atlas, aliases):
            payload = dump_json(items_atlas)
            if ITEMS_ATLAS in names:
                repls[ITEMS_ATLAS] = payload
            else:
                adds[ITEMS_ATLAS] = payload

    if not repls and not adds:
        print(f"[v18-atlas] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v18-atlas] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} mod, {len(adds)} add, {len(aliases)} aliases)")
    return True


def patch_cluttered(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    uv_fixed = 0
    bal_fixed = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for n in sorted(names):
            if not n.startswith("assets/cluttered/models/") or not n.endswith(".json"):
                continue
            obj = parse_json_bytes(zf.read(n))
            if not isinstance(obj, dict):
                continue
            changed = False
            if clamp_uv_in_model(obj):
                uv_fixed += 1
                changed = True
            if n in (
                "assets/cluttered/models/block/balustrade.json",
                "assets/cluttered/models/block/balustrade_side.json",
                "assets/cluttered/models/block/picket_fence.json",
                "assets/cluttered/models/block/picket_fence_gate_closed.json",
            ):
                texs = obj.get("textures")
                if isinstance(texs, dict):
                    for k, v in list(texs.items()):
                        if v == "chalcedony_balustrade":
                            texs[k] = "cluttered:block/chalcedony_balustrade"
                            bal_fixed += 1
                            changed = True
                        elif v == "deep_chalcedony_picket_fence":
                            texs[k] = "cluttered:block/deep_chalcedony_picket_fence"
                            bal_fixed += 1
                            changed = True
                        elif v in ("block/texture", "minecraft:block/texture"):
                            texs[k] = "cluttered:block/chalcedony_picket_fence_gate"
                            bal_fixed += 1
                            changed = True
            if changed:
                repls[n] = dump_json(obj)

        # Add missing sycamore & fluorescent_maple hanging sign blockstates + block models
        for wood, particle_tex in (
            ("sycamore", "cluttered:block/stripped_sycamore_log"),
            ("fluorescent_maple", "cluttered:block/fluorescent_maple_planks"),
        ):
            bs_floor = f"assets/cluttered/blockstates/{wood}_hanging_sign.json"
            bs_wall = f"assets/cluttered/blockstates/{wood}_wall_hanging_sign.json"
            blk_model = f"assets/cluttered/models/block/{wood}_hanging_sign.json"
            bs_payload = dump_json({"variants": {"": {"model": f"cluttered:block/{wood}_hanging_sign"}}})
            mdl_payload = dump_json({"textures": {"particle": particle_tex}})
            if bs_floor not in names:
                adds[bs_floor] = bs_payload
            if bs_wall not in names:
                adds[bs_wall] = bs_payload
            if blk_model not in names:
                adds[blk_model] = mdl_payload

    if not repls and not adds:
        print(f"[v18-atlas] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v18-atlas] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} (uv={uv_fixed}, bal={bal_fixed}, +{len(adds)} sign files)")
    return True


def patch_cataclysm_suite(jar_path: Path, apply: bool) -> bool:
    """Filter the 3 Curios GUI-only cataclysm:item/empty_*_slot sprites from items.png (0 dup with gui.png)."""
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        items_atlas = parse_json_bytes(zf.read(ITEMS_ATLAS)) if ITEMS_ATLAS in names else {"sources": []}
        assert isinstance(items_atlas, dict)
        if add_atlas_filters(items_atlas, [("^cataclysm$", "^item/empty_(ring|waist|talisman)_slot$")]):
            payload = dump_json(items_atlas)
            if ITEMS_ATLAS in names:
                repls[ITEMS_ATLAS] = payload
            else:
                adds[ITEMS_ATLAS] = payload
    if not repls and not adds:
        print(f"[v18-atlas] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v18-atlas] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} (cataclysm gui/items slot dedup)")
    return True


def patch_mcjty_suite(jar_path: Path, apply: bool) -> bool:
    """Remove redundant unscoped dir(block) from McJty blocks.json so earlier blocks.json filters stay effective."""
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        if BLOCKS_ATLAS not in zf.namelist():
            print(f"[v18-atlas] {jar_path.name}: OK")
            return False
        atlas = parse_json_bytes(zf.read(BLOCKS_ATLAS))
        assert isinstance(atlas, dict)
        orig = atlas.get("sources", [])
        kept = [
            s for s in orig
            if not (
                isinstance(s, dict)
                and s.get("type") in ("directory", "minecraft:directory")
                and s.get("source") == "block"
                and s.get("prefix") == "block/"
            )
        ]
        if len(kept) != len(orig):
            atlas["sources"] = kept
            repls[BLOCKS_ATLAS] = dump_json(atlas)
    if not repls:
        print(f"[v18-atlas] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v18-atlas] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} (removed redundant dir(block))")
    return True


def patch_macabre_atlas(jar_path: Path, apply: bool) -> bool:
    """Filter 2048x2048 (16.4 MB) sky-only macabre:block/sunmacabre from blocks.png-atlas."""
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        blocks_atlas = parse_json_bytes(zf.read(BLOCKS_ATLAS)) if BLOCKS_ATLAS in names else {"sources": []}
        assert isinstance(blocks_atlas, dict)
        if add_atlas_filters(blocks_atlas, [("^macabre$", "^block/sunmacabre$")]):
            payload = dump_json(blocks_atlas)
            if BLOCKS_ATLAS in names:
                repls[BLOCKS_ATLAS] = payload
            else:
                adds[BLOCKS_ATLAS] = payload
    if not repls and not adds:
        print(f"[v18-atlas] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v18-atlas] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} (sunmacabre 2048x2048 filter)")
    return True


DISPATCH = {
    "ImmersiveEngineering-Suite-26.4.jar": patch_ie_suite,
    "Tinkers-Suite-26.4.jar": patch_tinkers_suite,
    "Create-Suite-26.4.jar": patch_create_suite,
    "Cataclysm-Suite-26.4.jar": patch_cataclysm_suite,
    "McJty-Suite-26.4.jar": patch_mcjty_suite,
    "macabre-26.4.jar": patch_macabre_atlas,
    "spelunkery-26.4.jar": patch_spelunkery,
    "crimson_curse-26.4.jar": patch_crimson_curse,
    "cluttered-26.4.jar": patch_cluttered,
}


def collect_targets(paths: list[str]) -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name in DISPATCH:
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append((p.name, p))
        elif p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    rp = cand.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        found.append((name, cand))
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("--asm-dir", default=None, help="Accepted as a no-op for CLI parity")
    ap.add_argument("targets", nargs="+")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print("[v18-atlas] ERROR: no matching target JARs found", file=sys.stderr)
        return 2

    pending = False
    try:
        for name, path in targets:
            pending |= DISPATCH[name](path, args.apply)
    except Exception as exc:
        print(f"[v18-atlas] ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check and pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
