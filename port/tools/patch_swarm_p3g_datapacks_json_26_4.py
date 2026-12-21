#!/usr/bin/env python3
"""Swarm Phase 3g datapack & broken JSON patcher (MC 26.4 / NeoForge 26.4.0.32-beta). Data-only, stdlib only.

Fixes two classes of defects found in the 331-jar static sweep:

1. Broken JSON syntax:
   - `Titanium-Suite-26.4.jar` :: `assets/industrialforegoing/lang/uk_ua.json:20`
     Stray trailing text `infinity nuke` after the comma on line 20 causes JSON parse failure.

2. Dead plural-only 1.20 / 1.21.0 datapack directories (silently ignored by MC 26.4):
   Migrates verified active datapack files to MC 26.4 singular directories and upgrades their
   JSON payloads to MC 26.4 codecs (recipes, LootTable.DIRECT_CODEC, advancements):
   - `eureka-26.4-ported.jar`:
       data/vs_eureka/recipes/ (32)       -> data/vs_eureka/recipe/ (flat Ingredient, result.id, category)
       data/vs_eureka/loot_tables/ (29)   -> data/vs_eureka/loot_table/ (MC 26.4 LootTable.DIRECT_CODEC)
       data/vs_eureka/advancements/ (6)   -> data/vs_eureka/advancement/ (recipes/items keys + ID typo fixes)
       data/minecraft/tags/blocks/ (3)    -> data/minecraft/tags/block/
       data/vs_eureka/tags/blocks/ (3)    -> data/vs_eureka/tags/block/
       data/vs_eureka/tags/items/ (2)     -> data/vs_eureka/tags/item/
   - `BuildingWands_3.3.5_release_neoforge_26.4.jar`:
       data/wands/advancements/ (10)      -> data/wands/advancement/ (recipe -> recipes)
   - `citadel-26.4-2.7.1.jar`:
       data/citadel/loot_tables/ (1)      -> data/citadel/loot_table/ (MC 26.4 copy_components + survives_explosion)
   - `carryon-neoforge-26.4-2.12.2.jar`:
       data/carryon/tags/blocks/ (2)      -> data/carryon/tags/block/
       data/carryon/tags/entity_types/(4) -> data/carryon/tags/entity_type/
   - `Compass-Suite-26.4.jar`:
       data/minecraft/tags/items/ (1)     -> data/minecraft/tags/item/
   - `createdieselgenerators-1.21.1-1.3.16.jar`:
       data/railways/tags/blocks/ (1)     -> data/railways/tags/block/
   - `dungeonsdelight-neoforge-26.4-1.5.2.jar`:
       data/amendments/tags/items/ (1)    -> data/amendments/tags/item/
   - `ftb-quests-neoforge-2604.0.10.jar`:
       data/minecraft/tags/blocks/ (4)    -> data/minecraft/tags/block/
   - `jegn-1.8.5+neoforge26.4.jar`:
       data/jeg/tags/items/ (2)           -> data/jeg/tags/item/
   - `MyNethersDelight-26.4-1.10.4.1.jar`:
       data/mynethersdelight/tags/fluids/ -> data/mynethersdelight/tags/fluid/
   - `mysterious_mountain_lib-1.3.16-1.21.1.jar`:
       data/mmlib/tags/blocks/ (3)        -> data/mmlib/tags/block/
   - `QoL-Bundle-26.4.jar`:
       data/minecraft/tags/blocks/ (2)    -> data/minecraft/tags/block/

Intentionally NOT migrated (audited and confirmed dead / dev-only / uninstalled compat):
   - `Titanium-Suite`: `data/titanium/recipes/` (dev `test_serializer` dirt->diamond fixtures) &
     `data/titanium/loot_tables/` (dev `*_test.json` fixtures).
   - `Draconic-Evolution`: `data/forge/tags/blocks/` (legacy 1.20 `forge:` namespace; DE already ships `data/c/tags/block/`).
   - `Macaws-Suite`: `data/diagonalfences/tags/blocks/` (`diagonalfences` not installed).
   - `oceansdelight`: `data/diet/tags/items/` (`diet` not installed + invalid `"replace": "false"` string).
   - `Moogs-Suite`: `data/moogs_structures/structures/barn.nbt` (referenced only by `.json.example` files).
   - `railways`: `data/railways/structures/handcar/assembly.nbt` (unreferenced dead template).

Matches jars strictly by content (unique entry paths), never by fragile filename alone.
Idempotent, deterministic ZIP rewrite (preserves STORED nested jars & directory attrs, sets
0o644<<16 + ZIP_DEFLATED on regular entries, RFC 822 folded MANIFEST.MF digest stripping,
testzip() + exact entry verification, 8x500ms atomic replace).

Usage:
    python -B port/tools/patch_swarm_p3g_datapacks_json_26_4.py --apply <mods_dir_or_jar>...
    python -B port/tools/patch_swarm_p3g_datapacks_json_26_4.py --check <mods_dir_or_jar>...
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
from typing import Any

DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
UK_UA_PATH = "assets/industrialforegoing/lang/uk_ua.json"
UK_UA_BAD_RE = re.compile(
    r'("text\.industrialforegoing\.display\.efficiency"\s*:\s*"[^"]*",)infinity nuke(?=\r?\n)'
)

# Plural dir -> (singular dir, converter kind)
# Only active, verified-safe dirs are listed here.
MIGRATIONS: list[tuple[str, str, str]] = [
    ("data/vs_eureka/recipes/", "data/vs_eureka/recipe/", "recipe"),
    ("data/vs_eureka/loot_tables/", "data/vs_eureka/loot_table/", "loot_table"),
    ("data/vs_eureka/advancements/", "data/vs_eureka/advancement/", "advancement"),
    ("data/minecraft/tags/blocks/", "data/minecraft/tags/block/", "tag"),
    ("data/vs_eureka/tags/blocks/", "data/vs_eureka/tags/block/", "tag"),
    ("data/vs_eureka/tags/items/", "data/vs_eureka/tags/item/", "tag"),
    ("data/wands/advancements/", "data/wands/advancement/", "advancement"),
    ("data/citadel/loot_tables/", "data/citadel/loot_table/", "loot_table"),
    ("data/carryon/tags/blocks/", "data/carryon/tags/block/", "tag"),
    ("data/carryon/tags/entity_types/", "data/carryon/tags/entity_type/", "tag"),
    ("data/minecraft/tags/items/", "data/minecraft/tags/item/", "tag"),
    ("data/railways/tags/blocks/", "data/railways/tags/block/", "tag"),
    ("data/amendments/tags/items/", "data/amendments/tags/item/", "tag"),
    ("data/jeg/tags/items/", "data/jeg/tags/item/", "tag"),
    ("data/mynethersdelight/tags/fluids/", "data/mynethersdelight/tags/fluid/", "tag"),
    ("data/mmlib/tags/blocks/", "data/mmlib/tags/block/", "tag"),
]

# Guard: minecraft/tags/blocks & minecraft/tags/items are generic paths; restrict them to
# jars identified by their own content markers so unrelated jars are never touched.
GENERIC_DIR_GUARDS: dict[str, tuple[str, ...]] = {
    "data/minecraft/tags/blocks/": (
        "data/vs_eureka/",
        "data/ftbquests/",
        "data/torchmaster/",
    ),
    "data/minecraft/tags/items/": (
        "data/naturescompass/",
        "data/explorerscompass/",
        "assets/naturescompass/",
        "assets/explorerscompass/",
    ),
}

# Known typo fixes in upstream Eureka 1.20.1 recipe advancements
ADV_ITEM_FIXES = {
    "minecraft:membrane": "minecraft:phantom_membrane",
    "minecraft:gold": "minecraft:gold_ingot",
}


# ---------------------------------------------------------------- JSON converters
def _convert_ingredient(ing: Any) -> Any:
    """Convert 1.20.1 recipe Ingredient object(s) to MC 26.4 flat string / list."""
    if isinstance(ing, str):
        return ing
    if isinstance(ing, list):
        flat = [_convert_ingredient(x) for x in ing]
        return flat[0] if len(flat) == 1 else flat
    if isinstance(ing, dict):
        if "item" in ing and len(ing) == 1:
            return ing["item"]
        if "tag" in ing and len(ing) == 1:
            tag = ing["tag"]
            return tag if tag.startswith("#") else f"#{tag}"
    raise ValueError(f"Unsupported 1.20 ingredient shape: {ing!r}")


def convert_recipe(raw: bytes, path: str) -> bytes:
    obj = json.loads(raw.decode("utf-8-sig"))
    rtype = obj.get("type", "")
    if rtype not in ("minecraft:crafting_shaped", "minecraft:crafting_shapeless"):
        raise ValueError(f"{path}: unexpected recipe type {rtype!r}")
    out: dict[str, Any] = {"type": rtype}
    out["category"] = obj.get("category", "misc")
    if "group" in obj:
        out["group"] = obj["group"]
    if rtype == "minecraft:crafting_shaped":
        out["pattern"] = obj["pattern"]
        out["key"] = {k: _convert_ingredient(v) for k, v in obj["key"].items()}
    else:
        out["ingredients"] = [_convert_ingredient(x) for x in obj["ingredients"]]
    res = obj["result"]
    res_id = res.get("id") or res.get("item")
    if not res_id:
        raise ValueError(f"{path}: missing result id/item")
    out["result"] = {"id": res_id, "count": int(res.get("count", 1))}
    return (json.dumps(out, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _convert_loot_condition(cond: dict[str, Any]) -> dict[str, Any]:
    out = dict(cond)
    if "condition" in out and "type" not in out:
        out["type"] = out.pop("condition")
    return out


def _convert_loot_function(fn: dict[str, Any]) -> dict[str, Any]:
    ftype = fn.get("type") or fn.get("function")
    if ftype == "minecraft:copy_name":
        return {
            "type": "minecraft:copy_components",
            "source": fn.get("source", "block_entity"),
            "include": ["minecraft:custom_name"],
        }
    out = dict(fn)
    if "function" in out and "type" not in out:
        out["type"] = out.pop("function")
    return out


def convert_loot_table(raw: bytes, path: str) -> bytes:
    """Convert simple 1.20.1 block loot tables to MC 26.4 LootTable.DIRECT_CODEC."""
    obj = json.loads(raw.decode("utf-8-sig"))
    out: dict[str, Any] = {}
    if "type" in obj:
        out["type"] = obj["type"]
    new_pools = []
    for pool in obj.get("pools", []):
        p = dict(pool)
        rolls = p.get("rolls", 1)
        if isinstance(rolls, float) and rolls.is_integer():
            p["rolls"] = int(rolls)
        conds = p.pop("conditions", None)
        if conds:
            converted = [_convert_loot_condition(c) for c in conds]
            p["condition"] = converted[0] if len(converted) == 1 else {"type": "minecraft:all_of", "terms": converted}
        new_entries = []
        for entry in p.get("entries", []):
            e = dict(entry)
            fns = e.pop("functions", None)
            if fns:
                converted_fns = [_convert_loot_function(f) for f in fns]
                e["modifier"] = (
                    converted_fns[0]
                    if len(converted_fns) == 1
                    else {"type": "minecraft:sequence", "modifiers": converted_fns}
                )
            e_conds = e.pop("conditions", None)
            if e_conds:
                converted_ec = [_convert_loot_condition(c) for c in e_conds]
                e["condition"] = converted_ec[0] if len(converted_ec) == 1 else {"type": "minecraft:all_of", "terms": converted_ec}
            new_entries.append(e)
        p["entries"] = new_entries
        new_pools.append(p)
    if new_pools:
        out["pools"] = new_pools
    if "random_sequence" in obj:
        out["random_sequence"] = obj["random_sequence"]
    return (json.dumps(out, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _convert_item_predicate(pred: dict[str, Any]) -> dict[str, Any]:
    p = dict(pred)
    if "item" in p and "items" not in p:
        item_id = p.pop("item")
        if item_id.startswith("vs_balloon:"):
            item_id = "vs_eureka:" + item_id.split(":", 1)[1]
        item_id = ADV_ITEM_FIXES.get(item_id, item_id)
        p["items"] = item_id
    elif "tag" in p and "items" not in p:
        tag = p.pop("tag")
        p["items"] = tag if tag.startswith("#") else f"#{tag}"
    return p


def convert_advancement(raw: bytes, path: str) -> bytes:
    obj = json.loads(raw.decode("utf-8-sig"))
    criteria = obj.get("criteria")
    if isinstance(criteria, dict):
        for _cname, crit in criteria.items():
            if not isinstance(crit, dict):
                continue
            trig = crit.get("trigger", "")
            cond = crit.get("conditions")
            if not isinstance(cond, dict):
                continue
            if trig == "minecraft:recipe_unlocked" and "recipe" in cond and "recipes" not in cond:
                cond["recipes"] = cond.pop("recipe")
            elif trig == "minecraft:inventory_changed" and isinstance(cond.get("items"), list):
                cond["items"] = [_convert_item_predicate(x) if isinstance(x, dict) else x for x in cond["items"]]
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def convert_tag(raw: bytes, path: str) -> bytes:
    obj = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(obj, dict) or not isinstance(obj.get("values"), list):
        raise ValueError(f"{path}: invalid tag JSON")
    if "replace" in obj and not isinstance(obj["replace"], bool):
        raise ValueError(f"{path}: non-boolean replace field {obj['replace']!r}")
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


CONVERTERS = {
    "recipe": convert_recipe,
    "loot_table": convert_loot_table,
    "advancement": convert_advancement,
    "tag": convert_tag,
}


# ---------------------------------------------------------------- manifest & zip helpers
def _split_manifest_headers(section: str) -> list[list[str]]:
    entries: list[list[str]] = []
    for line in section.split("\n"):
        if not line:
            continue
        if line.startswith(" ") and entries:
            entries[-1].append(line)
        else:
            entries.append([line])
    return entries


def _is_digest_header(entry: list[str]) -> bool:
    return "-digest" in entry[0].split(":", 1)[0].lower()


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    raw_sections = [s for s in re.split(r"\n{2,}", text.strip("\n")) if s.strip()]
    if not raw_sections:
        return b"\r\n"
    main_entries = [e for e in _split_manifest_headers(raw_sections[0]) if not _is_digest_header(e)]
    out_sections = ["\r\n".join(line for e in main_entries for line in e)]
    for sec in raw_sections[1:]:
        kept = [e for e in _split_manifest_headers(sec) if not _is_digest_header(e)]
        if not kept or all(e[0].split(":", 1)[0].lower() == "name" for e in kept):
            continue
        out_sections.append("\r\n".join(line for e in kept for line in e))
    return ("\r\n\r\n".join(out_sections) + "\r\n\r\n").encode("utf-8")


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


# ---------------------------------------------------------------- planning & rewrite
def plan_jar(jar: Path) -> tuple[dict[str, bytes], dict[str, tuple[str, bytes]], set[str]]:
    """Return (in_place_edits, renames {old_name: (new_name, new_bytes)}, drop_dirs)."""
    in_place: dict[str, bytes] = {}
    renames: dict[str, tuple[str, bytes]] = {}
    drop_dirs: set[str] = set()

    with zipfile.ZipFile(jar, "r") as zf:
        names = zf.namelist()
        name_set = set(names)

        # 1. Titanium-Suite broken uk_ua.json
        if UK_UA_PATH in name_set:
            raw = zf.read(UK_UA_PATH)
            txt = raw.decode("utf-8-sig")
            try:
                json.loads(txt)
            except json.JSONDecodeError:
                fixed_txt, n = UK_UA_BAD_RE.subn(r"\1", txt, count=1)
                if n != 1:
                    raise RuntimeError(f"{jar.name}: {UK_UA_PATH} invalid JSON but expected pattern not found")
                json.loads(fixed_txt)  # verify valid JSON
                in_place[UK_UA_PATH] = fixed_txt.encode("utf-8")

        # 2. Plural-only active datapack dirs
        for src_pre, dst_pre, kind in MIGRATIONS:
            guards = GENERIC_DIR_GUARDS.get(src_pre)
            if guards and not any(any(n.startswith(g) for n in names) for g in guards):
                continue
            src_files = [n for n in names if n.startswith(src_pre) and not n.endswith("/") and n.endswith(".json")]
            if not src_files:
                continue
            # Only migrate if singular dir has no files yet (never overwrite existing 26.4 singular files)
            has_singular = any(n.startswith(dst_pre) and not n.endswith("/") for n in names)
            if has_singular:
                continue
            conv = CONVERTERS[kind]
            for old_name in sorted(src_files):
                new_name = dst_pre + old_name[len(src_pre):]
                new_bytes = conv(zf.read(old_name), old_name)
                # Double-check valid JSON
                json.loads(new_bytes.decode("utf-8"))
                renames[old_name] = (new_name, new_bytes)
            # Mark now-empty plural directory entries for removal
            for n in names:
                if n.endswith("/") and n.startswith(src_pre):
                    drop_dirs.add(n)

    return in_place, renames, drop_dirs


def rewrite_jar(
    jar: Path,
    in_place: dict[str, bytes],
    renames: dict[str, tuple[str, bytes]],
    drop_dirs: set[str],
) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3g_dp_", suffix=".jar", dir=str(jar.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            infos = zin.infolist()
            had_sig = any(SIG_RE.match(i.filename) for i in infos)
            for info in infos:
                fname = info.filename
                if SIG_RE.match(fname) or fname in drop_dirs:
                    continue
                if fname in renames:
                    new_name, data = renames[fname]
                    if new_name in seen:
                        continue
                    seen.add(new_name)
                    zi = zipfile.ZipInfo(new_name, date_time=info.date_time)
                    zi.create_system = 3
                    zi.external_attr = 0o644 << 16
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    expected.append((new_name, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))
                    continue

                if fname in seen:
                    continue
                seen.add(fname)
                if fname in in_place:
                    data = in_place[fname]
                    zi = zipfile.ZipInfo(fname, date_time=info.date_time)
                    zi.create_system = 3
                    zi.external_attr = 0o644 << 16
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    expected.append((fname, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))
                    continue

                data = zin.read(fname)
                if had_sig and fname == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(fname, date_time=info.date_time)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    expected.append((fname, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    expected.append((fname, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    expected.append((fname, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != expected:
                raise RuntimeError("archive entry verification mismatch")
        atomic_replace(out_path, jar)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def collect_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".jar":
            jars.append(p)
        elif p.is_dir():
            jars.extend(sorted(p.glob("*.jar"), key=lambda x: x.name.lower()))
        else:
            raise RuntimeError(f"no such file or directory: {p}")
    return jars


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or jar file path(s)")
    args = ap.parse_args()

    try:
        jars = collect_jars(args.targets)
        if not jars:
            print("ERROR: no jar files found", file=sys.stderr)
            return 2
        pending_jars = 0
        patched_jars = 0
        for jar in jars:
            in_place, renames, drop_dirs = plan_jar(jar)
            if not in_place and not renames:
                continue
            summary = f"{len(in_place)} json fix(es), {len(renames)} datapack file(s) migrated"
            if not args.apply:
                print(f"UNPATCHED: {jar.name} ({summary})")
                pending_jars += 1
            else:
                rewrite_jar(jar, in_place, renames, drop_dirs)
                print(f"PATCHED: {jar.name} ({summary})")
                patched_jars += 1
        if not args.apply:
            if pending_jars:
                print(f"SUMMARY: {pending_jars} jar(s) pending")
                return 1
            print(f"ALREADY_PATCHED: 0 pending across {len(jars)} jar(s)")
            return 0
        print(f"SUMMARY: {patched_jars} jar(s) patched across {len(jars)} scanned")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
