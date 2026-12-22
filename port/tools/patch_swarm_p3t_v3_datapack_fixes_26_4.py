#!/usr/bin/env python3
"""Idempotent datapack patcher for MC 26.4 / NeoForge 26.4 v3 cross-mod compat fixes.

Fixes datapack JSON incompatibilities across live/v2-derived mod JARs when the
full v3 modpack (including JEED, BotanyPots, Forbidden & Arcanus, Immersive
Engineering, and Ceramics) is loaded together under MC 26.4 strict codecs:

1. Dead legacy JEED 1.21 recipe JSONs (`Aether-Suite`, `TwilightForest-Suite`,
   `Supplementaries-Suite`, `Create-Suite`, `the_bumblezone`):
   JEED 26.4 migrated effect/potion descriptions out of `minecraft:recipe` into
   `JEEDProviderManager` and no longer registers `jeed:effect_provider` or
   `jeed:potion_provider` recipe serializers. Removes dead `*/recipe/**/*.json`
   entries with those serializer types.
2. BotanyPots MC 26.4 recipe conversion (`FarmersDelight-Suite`, 42 recipes):
   Converts legacy `delightful` 1.20.1 `seed`/`growthTicks`/`categories` crop
   schema to `botanypots:block_derived_crop`, flattens 1.21 `{"item": ...}` /
   `{"tag": ...}` `input`/`soil` ingredients to MC 26.4 strings, and renames
   `display.block_state.block` -> `display.block_state.id`.
3. ProductiveBees x Forbidden & Arcanus compat (`productivebees`, 2 recipes):
   - `data/productivebees/forbidden_arcanus/hephaestus_forge/ritual/stellarite_bee.json`:
     `main_ingredient.type` -> `neoforge:ingredient_type`, `inputs[*].ingredient`
     `{"item": ...}` -> string, removed `forbidden_arcanus:xpetrified_orb` ->
     `forbidden_arcanus:stellarite_piece`.
   - `data/productivebees/recipe/forbidden_arcanus/clibano_combustion/deorum_bee.json`:
     `ingredients` `{"item": ...}` -> string.
4. AdAstra x Immersive Engineering hammering recipes (`AdAstra-Suite`, 3 recipes):
   Converts `data/immersiveengineering/recipe/crafting/plate_{calorite,desh,ostrum}_hammering.json`
   `ingredients` from 1.21 `{"tag": ...}` / `{"item": ...}` objects to MC 26.4 strings.
5. Tinkers' Construct x Ceramics compat (`Tinkers-Suite`, 3 recipes):
   - `data/tconstruct/recipe/smeltery/{scorched,seared}/{scorched,seared}_brick_kiln.json`:
     flattens `recipes[*].ingredient` `{"item": ...}` -> string.
   - `data/tconstruct/recipe/compat/ceramics/porcelain/blocks.json`:
     unwraps nested `neoforge:compound` into top-level `ingredient` list and
     replaces missing `ceramics:porcelain_block` tag with `ceramics:colored_porcelain`
     + `ceramics:unfired_porcelain_block`.

Usage:
  python patch_swarm_p3t_v3_datapack_fixes_26_4.py --check <jar> [<jar> ...]
  python patch_swarm_p3t_v3_datapack_fixes_26_4.py --apply <jar> [<jar> ...]
  python patch_swarm_p3t_v3_datapack_fixes_26_4.py --check --dir <mods_dir>
  python patch_swarm_p3t_v3_datapack_fixes_26_4.py --apply --dir <mods_dir>

Exit codes:
  0  --check: all target JARs are already patched (or require no changes)
     --apply: all target JARs patched cleanly (or already patched)
  1  --check: one or more target JARs still need patching
  2  invalid arguments / I/O error
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any

DEAD_JEED_TYPES = frozenset({"jeed:effect_provider", "jeed:potion_provider"})

ADASTRA_HAMMERING_RECIPES = frozenset({
    "data/immersiveengineering/recipe/crafting/plate_calorite_hammering.json",
    "data/immersiveengineering/recipe/crafting/plate_desh_hammering.json",
    "data/immersiveengineering/recipe/crafting/plate_ostrum_hammering.json",
})

PB_STELLARITE_RITUAL = "data/productivebees/forbidden_arcanus/hephaestus_forge/ritual/stellarite_bee.json"
PB_DEORUM_CLIBANO = "data/productivebees/recipe/forbidden_arcanus/clibano_combustion/deorum_bee.json"

TCON_KILN_RECIPES = frozenset({
    "data/tconstruct/recipe/smeltery/scorched/scorched_brick_kiln.json",
    "data/tconstruct/recipe/smeltery/seared/seared_brick_kiln.json",
})
TCON_PORCELAIN_MELTING = "data/tconstruct/recipe/compat/ceramics/porcelain/blocks.json"


def _dump_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def _convert_ing(val: Any) -> Any:
    if isinstance(val, dict):
        if "item" in val and len(val) == 1 and isinstance(val["item"], str):
            return val["item"]
        if "tag" in val and len(val) == 1 and isinstance(val["tag"], str):
            return "#" + val["tag"]
    if isinstance(val, list):
        return [_convert_ing(x) for x in val]
    return val


def _convert_bp_display(disp: Any) -> Any:
    if isinstance(disp, list):
        return [_convert_bp_display(x) for x in disp]
    if isinstance(disp, dict):
        d = dict(disp)
        if "block_state" in d and isinstance(d["block_state"], dict):
            bs = dict(d["block_state"])
            if "block" in bs and "id" not in bs:
                bs["id"] = bs.pop("block")
            d["block_state"] = bs
        if "phases" in d and isinstance(d["phases"], list):
            d["phases"] = [_convert_bp_display(x) for x in d["phases"]]
        return d
    return disp


def _transform_entry(name: str, data: bytes, namelist_set: set[str]) -> tuple[bytes | None, str | None]:
    """Return (new_bytes_or_None_if_removed, reason_or_None_if_unchanged)."""
    if not name.endswith(".json"):
        return data, None

    # 1. Dead legacy JEED recipe JSONs
    if "/recipe/" in name and b"jeed:" in data:
        try:
            d = json.loads(data.decode("utf-8"))
            if isinstance(d, dict) and d.get("type") in DEAD_JEED_TYPES:
                return None, "jeed_dead_recipe"
        except Exception:
            pass

    # 2. BotanyPots recipes (FarmersDelight-Suite addons)
    if "/recipe/" in name and b"botanypots:" in data:
        try:
            d = json.loads(data.decode("utf-8"))
        except Exception:
            d = None
        if isinstance(d, dict) and isinstance(d.get("type"), str) and d["type"].startswith("botanypots:"):
            # Legacy 1.20.1 BotanyPots crop schema (e.g., delightful/crop/cantaloupe.json)
            if "seed" in d or "growthTicks" in d:
                blk = d.get("display", {}).get("block") if isinstance(d.get("display"), dict) else None
                seed = d.get("seed", {}).get("item") if isinstance(d.get("seed"), dict) else d.get("seed")
                if blk and seed:
                    nd = {
                        "neoforge:conditions": [{"type": "neoforge:mod_loaded", "modid": "botanypots"}],
                        "type": "botanypots:block_derived_crop",
                        "block": blk,
                        "input": seed,
                    }
                    new_bytes = _dump_json(nd)
                    if new_bytes != data:
                        return new_bytes, "botanypots_legacy_crop"
                return None, "botanypots_legacy_drop"

            orig_canonical = json.dumps(d, sort_keys=True)
            if "input" in d:
                d["input"] = _convert_ing(d["input"])
            if "soil" in d:
                d["soil"] = _convert_ing(d["soil"])
            if "display" in d:
                d["display"] = _convert_bp_display(d["display"])
            if json.dumps(d, sort_keys=True) != orig_canonical:
                return _dump_json(d), "botanypots_26_4"

    # 3a. ProductiveBees Forbidden & Arcanus stellarite_bee ritual
    if name == PB_STELLARITE_RITUAL:
        d = json.loads(data.decode("utf-8"))
        changed = False
        mi = d.get("main_ingredient")
        if isinstance(mi, dict) and mi.get("type") == "productivebees:component":
            mi["neoforge:ingredient_type"] = mi.pop("type")
            changed = True
        for inp in d.get("inputs", []):
            ing = inp.get("ingredient")
            if isinstance(ing, dict) and "item" in ing and len(ing) == 1:
                inp["ingredient"] = ing["item"]
                changed = True
            if inp.get("ingredient") == "forbidden_arcanus:xpetrified_orb":
                inp["ingredient"] = "forbidden_arcanus:stellarite_piece"
                changed = True
        if changed:
            return _dump_json(d), "pb_stellarite_ritual"

    # 3b. ProductiveBees Forbidden & Arcanus deorum_bee clibano combustion
    if name == PB_DEORUM_CLIBANO:
        d = json.loads(data.decode("utf-8"))
        ing = d.get("ingredients")
        if isinstance(ing, dict) and "item" in ing and len(ing) == 1:
            d["ingredients"] = ing["item"]
            return _dump_json(d), "pb_deorum_clibano"

    # 4. AdAstra x Immersive Engineering hammering recipes
    if name in ADASTRA_HAMMERING_RECIPES:
        d = json.loads(data.decode("utf-8"))
        orig_ings = d.get("ingredients")
        new_ings = _convert_ing(orig_ings)
        if new_ings != orig_ings:
            d["ingredients"] = new_ings
            return _dump_json(d), "adastra_ie_hammering"

    # 5a. Tinkers x Ceramics kiln recipes
    if name in TCON_KILN_RECIPES:
        d = json.loads(data.decode("utf-8"))
        changed = False
        for r in d.get("recipes", []):
            ing = r.get("ingredient")
            if isinstance(ing, dict) and "item" in ing and len(ing) == 1:
                r["ingredient"] = ing["item"]
                changed = True
        if changed:
            return _dump_json(d), "tcon_ceramics_kiln"

    # 5b. Tinkers x Ceramics porcelain melting recipe
    if name == TCON_PORCELAIN_MELTING:
        d = json.loads(data.decode("utf-8"))
        ing_list = d.get("ingredient")
        if isinstance(ing_list, list):
            needs_fix = any(
                isinstance(e, dict)
                and (e.get("type") == "neoforge:compound" or e.get("tag") == "ceramics:porcelain_block")
                for e in ing_list
            )
            if needs_fix:
                porcelain_tag = (
                    "ceramics:colored_porcelain"
                    if "data/ceramics/tags/item/colored_porcelain.json" in namelist_set
                    else (
                        "ceramics:porcelain"
                        if "data/ceramics/tags/item/porcelain.json" in namelist_set
                        else "ceramics:rainbow_porcelain"
                    )
                )
                flat = []
                for entry in ing_list:
                    if isinstance(entry, dict) and entry.get("type") == "neoforge:compound":
                        flat.extend(entry.get("ingredients", []))
                    elif isinstance(entry, dict) and entry.get("tag") == "ceramics:porcelain_block":
                        flat.append({"tag": porcelain_tag})
                        flat.append({"item": "ceramics:unfired_porcelain_block"})
                    else:
                        flat.append(entry)
                d["ingredient"] = flat
                return _dump_json(d), "tcon_porcelain_melting"

    return data, None


def process_jar(jar_path: Path, apply: bool) -> tuple[bool, int, int]:
    """Return (needed_changes, changed_count, removed_count)."""
    if not jar_path.is_file():
        raise FileNotFoundError(f"JAR not found: {jar_path}")

    with zipfile.ZipFile(jar_path, "r") as zin:
        infos = zin.infolist()
        namelist_set = {i.filename for i in infos}
        plan: list[tuple[zipfile.ZipInfo, bytes | None, str | None]] = []
        changed = 0
        removed = 0
        for item in infos:
            raw = zin.read(item.filename)
            new_bytes, reason = _transform_entry(item.filename, raw, namelist_set)
            if reason is not None:
                if new_bytes is None:
                    removed += 1
                else:
                    changed += 1
            plan.append((item, new_bytes, reason))

    if changed == 0 and removed == 0:
        return False, 0, 0

    if not apply:
        return True, changed, removed

    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(tmp_path, "w") as zout:
            for item, payload, _ in plan:
                if payload is None:
                    continue
                zi = zipfile.ZipInfo(item.filename, item.date_time)
                zi.compress_type = item.compress_type
                zi.external_attr = item.external_attr
                zout.writestr(zi, payload)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"ZIP integrity check failed on {bad}")
        shutil.move(str(tmp_path), str(jar_path))
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    return True, changed, removed


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Patch v3 MC 26.4 datapack compat issues in mod JARs.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check if any target JAR needs patching (exit 1 if pending).")
    mode.add_argument("--apply", action="store_true", help="Apply patches in-place atomically.")
    parser.add_argument("--dir", type=Path, help="Scan all *.jar files in this directory.")
    parser.add_argument("jars", nargs="*", type=Path, help="Target JAR path(s).")
    args = parser.parse_args(argv)

    targets: list[Path] = list(args.jars)
    if args.dir is not None:
        if not args.dir.is_dir():
            print(f"ERROR: directory not found: {args.dir}", file=sys.stderr)
            return 2
        targets.extend(sorted(args.dir.glob("*.jar")))

    if not targets:
        print("ERROR: specify at least one JAR or --dir <path>", file=sys.stderr)
        return 2

    any_pending = False
    for jp in targets:
        try:
            needed, chg, rem = process_jar(jp, apply=args.apply)
        except Exception as exc:
            print(f"ERROR: {jp}: {exc}", file=sys.stderr)
            return 2
        if needed:
            if args.apply:
                print(f"PATCHED {jp.name}: changed={chg} removed={rem} size={jp.stat().st_size} sha256={sha256_file(jp)}")
            else:
                any_pending = True
                print(f"PENDING {jp.name}: changed={chg} removed={rem}")
        else:
            print(f"OK {jp.name}: already patched / clean")

    return 1 if (args.check and any_pending) else 0


if __name__ == "__main__":
    raise SystemExit(main())
