#!/usr/bin/env python3
"""Deterministic, idempotent JSON patcher for macabre-26.4.jar.

Disables the 16 garbage MCreator crafting recipes in `macabre-26.4.jar` whose
result is `macabre:deleted_mod_element` — including `carving_cancer_rec.json`
(which collides directly with `soaked_crafting.json` -> `minecraft:crafting_table`
on 2x2 `#macabre:planks`) and `toothyrec.json` (chest pattern of `#macabre:planks`).

Fix: adds `"neoforge:conditions": [{"type": "neoforge:never"}]` to each of the
16 recipes so NeoForge cleanly skips loading them without deleting JAR entries.

Usage:
  python port/tools/patch_bh_macabre_deleted_recipes_26_4.py --check <jar_or_dir>
  python port/tools/patch_bh_macabre_deleted_recipes_26_4.py --apply <jar_or_dir>
Exit codes: 0 ok/applied, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, is_signature_entry, verify_zip_integrity

TARGET_JAR = "macabre-26.4.jar"
NEVER_COND = [{"type": "neoforge:never"}]
TARGET_RECIPES = (
    "data/macabre/recipe/arms_recipe.json",
    "data/macabre/recipe/carving_cancer_rec.json",
    "data/macabre/recipe/chainsword_rec.json",
    "data/macabre/recipe/gorescythe_rec.json",
    "data/macabre/recipe/grossbow_rec.json",
    "data/macabre/recipe/pump_rec.json",
    "data/macabre/recipe/shield_rec.json",
    "data/macabre/recipe/shorgan_rec.json",
    "data/macabre/recipe/sickle_rec.json",
    "data/macabre/recipe/soaked_door_rec.json",
    "data/macabre/recipe/spearplunder_rec.json",
    "data/macabre/recipe/toothyrec.json",
    "data/macabre/recipe/tumor_crown_recipe.json",
    "data/macabre/recipe/waraxe_rec.json",
    "data/macabre/recipe/whip_rec.json",
    "data/macabre/recipe/wings_recipe.json",
)


def resolve_jar(arg: Path) -> Path | None:
    if arg.is_file():
        return arg
    if arg.is_dir():
        cand = arg / TARGET_JAR
        return cand if cand.is_file() else None
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    parser.add_argument("target", type=Path)
    args = parser.parse_args()

    jar = resolve_jar(args.target)
    if jar is None:
        print(f"ERROR: target JAR not found: {args.target}", file=sys.stderr)
        return 2

    updates: dict[str, bytes] = {}
    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        for entry in TARGET_RECIPES:
            if entry not in names:
                print(f"ERROR: missing recipe {entry} in {jar}", file=sys.stderr)
                return 2
            data = json.loads(zf.read(entry).decode("utf-8"))
            res = data.get("result", {})
            if res.get("id") != "macabre:deleted_mod_element":
                print(f"ERROR: unexpected result in {entry}: {res!r}", file=sys.stderr)
                return 2
            if data.get("neoforge:conditions") != NEVER_COND:
                data["neoforge:conditions"] = NEVER_COND
                updates[entry] = (json.dumps(data, indent=2) + "\n").encode("utf-8")

    if not updates:
        print(f"OK: {jar.name} (ALREADY_PATCHED)")
        return 0
    if args.check:
        print(f"UNPATCHED: {jar.name} ({len(updates)} recipes pending)")
        return 1

    tmp = jar.with_name(jar.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                payload = updates.get(info.filename)
                if payload is None:
                    payload = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                out_info.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                zout.writestr(out_info, payload)
        verify_zip_integrity(tmp)
        atomic_replace(tmp, jar)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise

    print(f"APPLIED: {jar.name} ({len(updates)} recipes disabled)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
