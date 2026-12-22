#!/usr/bin/env python3
"""Convert the last Productive Bees compat recipes to their MC 26.4 schema.

In 26.4 recipes are a data-driven registry: one recipe that fails to parse aborts the whole load. These 10 are hidden on
the first world of a session, because their `productivebees:bee_exists` condition sees no bees yet, and then make every
later world load fail and `/reload` crash. They must be valid before oalgocraft-core feeds that condition in time.

  iceandfire:dragonforge/*_dragonsteel_bee (3)       dragonType/cookTime -> dragon_type/cook_time, blood -> item id
  centrifuge/iceandfire/honeycomb_*_dragonsteel (3)  drop the `fluid` with amount 0 (it must be positive)
  naturesaura/offering/{sky,depht}_ingot_bee (2)     start_item -> item id
  centrifuge/forbidden_arcanus/honeycomb_stellarite  drop the output xpetrified_orb, an item that no longer exists
  forbidden_arcanus/clibano_combustion/deorum_bee    removed: Forbidden & Arcanus replaced clibano_combustion with
                                                     melting into materials, which can't return an item

Usage: python patch_productivebees_recipes_26_4.py (--check | --apply) <productivebees jar>
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path

RECIPES = "data/productivebees/recipe/"
DRAGONFORGE = "data/iceandfire/recipe/dragonforge/{}_dragonsteel_bee.json"
DRAGONSTEEL_COMB = RECIPES + "centrifuge/iceandfire/honeycomb_{}_dragonsteel.json"
DRAGONS = ("fire", "ice", "lightning")
MISSING_ITEM = "forbidden_arcanus:xpetrified_orb"


def item_id(value):
    """{"item": "a:b"} (1.21) -> "a:b" (26.4); anything else is already converted."""
    return value["item"] if isinstance(value, dict) and set(value) == {"item"} else value


def convert_dragonforge(recipe: dict) -> dict:
    renamed = {"dragonType": "dragon_type", "cookTime": "cook_time"}
    recipe = {renamed.get(key, key): value for key, value in recipe.items()}
    recipe["blood"] = item_id(recipe["blood"])
    return recipe


def drop_empty_fluid(recipe: dict) -> dict:
    if recipe.get("fluid", {}).get("amount") == 0:
        del recipe["fluid"]
    return recipe


def convert_offering(recipe: dict) -> dict:
    recipe["start_item"] = item_id(recipe["start_item"])
    return recipe


def drop_missing_output(recipe: dict) -> dict:
    recipe["outputs"] = [output for output in recipe["outputs"] if output.get("item") != MISSING_ITEM]
    return recipe


def remove(recipe: dict) -> None:
    return None


CONVERSIONS = {
    **{DRAGONFORGE.format(dragon): convert_dragonforge for dragon in DRAGONS},
    **{DRAGONSTEEL_COMB.format(dragon): drop_empty_fluid for dragon in DRAGONS},
    RECIPES + "naturesaura/offering/sky_ingot_bee.json": convert_offering,
    RECIPES + "naturesaura/offering/depht_ingot_bee.json": convert_offering,
    RECIPES + "centrifuge/forbidden_arcanus/honeycomb_stellarite.json": drop_missing_output,
    RECIPES + "forbidden_arcanus/clibano_combustion/deorum_bee.json": remove,
}
REMOVED = {name for name, conversion in CONVERSIONS.items() if conversion is remove}


def pending(jar: zipfile.ZipFile) -> dict[str, dict | None]:
    """The recipes to rewrite, by entry name; None means delete the entry."""
    names = set(jar.namelist())
    missing = set(CONVERSIONS) - REMOVED - names
    if missing:
        raise ValueError(f"not the expected Productive Bees jar, missing {sorted(missing)}")
    changes = {}
    for name in sorted(names & set(CONVERSIONS)):
        original = json.loads(jar.read(name))
        converted = CONVERSIONS[name](json.loads(jar.read(name)))
        if converted != original:
            changes[name] = converted
    return changes


def rewrite(path: Path, changes: dict[str, dict | None]) -> None:
    """Copies every other entry as it is, then replaces the jar in one step."""
    temporary = path.with_name(path.name + ".tmp")
    try:
        with zipfile.ZipFile(path) as source, zipfile.ZipFile(temporary, "w") as target:
            for info in source.infolist():
                if info.filename not in changes:
                    target.writestr(info, source.read(info))
                elif changes[info.filename] is not None:
                    target.writestr(info, json.dumps(changes[info.filename], indent=2) + "\n")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert Productive Bees compat recipes to MC 26.4.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="only report, exit 1 if the jar needs patching")
    mode.add_argument("--apply", action="store_true", help="patch the jar in place")
    parser.add_argument("jar", type=Path)
    args = parser.parse_args()
    try:
        with zipfile.ZipFile(args.jar) as jar:
            changes = pending(jar)
        if args.apply and changes:
            rewrite(args.jar, changes)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"ERROR {args.jar}: {error}", file=sys.stderr)
        return 2
    verb = "patched" if args.apply else "pending"
    for name, recipe in changes.items():
        print(f"{verb}: {'remove' if recipe is None else 'convert'} {name}")
    print(f"{args.jar.name}: {len(changes)} {verb}")
    return 1 if args.check and changes else 0


if __name__ == "__main__":
    raise SystemExit(main())
