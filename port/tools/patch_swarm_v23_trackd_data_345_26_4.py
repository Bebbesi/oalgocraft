#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 data patcher for Track D Findings #3, #4, #5 (#3075):
- Finding #3 (Orphaned MC 1.20 legacy-plural -> singular, schema-verified):
  * Draconic-Suite-26.4.jar: 18 data/forge/tags/blocks/wool*.json -> tags/block/
  * ForbiddenArcanus-Suite-26.4.jar: 18 data/forge/tags/{blocks,items}/*.json -> tags/{block,item}/
  * arphex-26.4.jar: 6 data/arphex/loot_tables/block/*.json -> loot_table/blocks/ + 1 tags/blocks/ -> tags/block/
  * the_bumblezone-26.4.jar: 2 data/create/tags/fluids/*.json -> tags/fluid/
  * QoL-Bundle-26.4.jar: data/ironfurnaces/advancements/coal.json -> advancement/coal.json (with MC 26.4 icon.id & items)
- Finding #4 (Legacy "conditions" handling):
  * Aquaculture-26.4-2.10.2.jar: 13 data/aquaculture/recipe/neptun*.json ("conditions" -> "neoforge:conditions"; ConditionFactory.CONDITION_CODECS is registered)
  * NaturesAura-Suite-26.4.jar: data/naturesaura/recipe/{chunk_loader,rf_converter}.json (remove unregistered "conditions" / "neoforge:conditions" since naturesaura:enabled is not registered in MC 26.4 neoforge:condition_codecs)
- Finding #5 (MC 26.4 EntityPredicate fix):
  * AlexsMobs-Suite-26.4.jar: data/alexsmobs/advancement/alexsmobs/tame_elephant_tusked.json (ensure valid MC 26.4 entity_properties condition with entity_type sub-predicate)

Preserves ZIP_STORED on all META-INF/jarjar/*.jar entries. Atomic rewrite.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path

PLURAL_TAG_MAP = {
    ("tags", "blocks"): ("tags", "block"),
    ("tags", "items"): ("tags", "item"),
    ("tags", "fluids"): ("tags", "fluid"),
}


def _compute_plan(zf: zipfile.ZipFile) -> tuple[str | None, dict[str, tuple[bytes, tuple[int, ...]]], set[str]]:
    """
    Returns (kind, additions_or_replacements, removals).
    additions_or_replacements maps entry_name -> (new_bytes, date_time_tuple).
    If kind is None, this JAR is not a recognized target (rc=2).
    """
    names = set(zf.namelist())
    adds: dict[str, tuple[bytes, tuple[int, ...]]] = {}
    rems: set[str] = set()

    # Detect target family by unique marker entries (works both before & after patching)
    is_draconic = any(n.startswith("data/draconicevolution/") for n in names)
    is_fa = any(n.startswith("data/forbidden_arcanus/") for n in names)
    is_arphex = any(n.startswith("data/arphex/") for n in names)
    is_bumble = any(n.startswith("data/the_bumblezone/") for n in names)
    is_qol = any(n.startswith("data/ironfurnaces/") for n in names)
    is_aqua = any(n.startswith("data/aquaculture/") for n in names)
    is_na = any(n.startswith("data/naturesaura/") for n in names)
    is_am = "data/alexsmobs/advancement/alexsmobs/tame_elephant_tusked.json" in names

    kinds: list[str] = []

    # 1. Draconic / ForbiddenArcanus / Bumblezone / Arphex plural tags
    if is_draconic or is_fa or is_bumble or is_arphex:
        if is_draconic:
            kinds.append("draconic")
        if is_fa:
            kinds.append("forbidden_arcanus")
        if is_bumble:
            kinds.append("the_bumblezone")
        if is_arphex:
            kinds.append("arphex")

        for n in sorted(names):
            parts = n.split("/")
            if len(parts) >= 5 and parts[0] == "data" and (parts[2], parts[3]) in PLURAL_TAG_MAP:
                sg = PLURAL_TAG_MAP[(parts[2], parts[3])]
                dst = "/".join(parts[:2] + list(sg) + parts[4:])
                raw = zf.read(n)
                json.loads(raw.decode("utf-8"))  # validate JSON
                if dst not in names:
                    adds[dst] = (raw, zf.getinfo(n).date_time)
                rems.add(n)

    # 2. Arphex plural block loot tables
    if is_arphex:
        for n in sorted(names):
            if n.startswith("data/arphex/loot_tables/block/") and n.endswith(".json"):
                dst = "data/arphex/loot_table/blocks/" + n[len("data/arphex/loot_tables/block/"):]
                raw = zf.read(n)
                json.loads(raw.decode("utf-8"))
                if dst not in names:
                    adds[dst] = (raw, zf.getinfo(n).date_time)
                rems.add(n)

    # 3. QoL-Bundle ironfurnaces advancement
    if is_qol:
        kinds.append("qol_ironfurnaces")
        old_adv = "data/ironfurnaces/advancements/coal.json"
        new_adv = "data/ironfurnaces/advancement/coal.json"
        if old_adv in names:
            d = json.loads(zf.read(old_adv).decode("utf-8"))
            if isinstance(d.get("display"), dict) and isinstance(d["display"].get("icon"), dict):
                icon = d["display"]["icon"]
                if "item" in icon and "id" not in icon:
                    icon["id"] = icon.pop("item")
            crit = d.get("criteria", {}).get("rainbowcoal", {}).get("conditions", {})
            if isinstance(crit.get("items"), list):
                for entry in crit["items"]:
                    if isinstance(entry, dict) and "item" in entry and "items" not in entry:
                        entry["items"] = entry.pop("item")
            if new_adv not in names:
                encoded = (json.dumps(d, indent=2) + "\n").encode("utf-8")
                adds[new_adv] = (encoded, zf.getinfo(old_adv).date_time)
            rems.add(old_adv)

    # 4a. Aquaculture legacy "conditions" -> "neoforge:conditions" (registered ConditionFactory.CONDITION_CODECS)
    if is_aqua:
        kinds.append("aquaculture")
        for n in sorted(names):
            if n.startswith("data/aquaculture/recipe/") and n.endswith(".json"):
                d = json.loads(zf.read(n).decode("utf-8"))
                if isinstance(d, dict) and "conditions" in d and "neoforge:conditions" not in d:
                    new_d = {}
                    for k, v in d.items():
                        new_d["neoforge:conditions" if k == "conditions" else k] = v
                    encoded = (json.dumps(new_d, indent=2) + "\n").encode("utf-8")
                    adds[n] = (encoded, zf.getinfo(n).date_time)

    # 4b. NaturesAura chunk_loader & rf_converter: remove unregistered naturesaura:enabled condition
    if is_na:
        kinds.append("naturesaura")
        for n in (
            "data/naturesaura/recipe/chunk_loader.json",
            "data/naturesaura/recipe/rf_converter.json",
        ):
            if n in names:
                d = json.loads(zf.read(n).decode("utf-8"))
                if isinstance(d, dict) and ("conditions" in d or "neoforge:conditions" in d):
                    new_d = {k: v for k, v in d.items() if k not in ("conditions", "neoforge:conditions")}
                    encoded = (json.dumps(new_d, indent=2) + "\n").encode("utf-8")
                    adds[n] = (encoded, zf.getinfo(n).date_time)

    # 5. AlexsMobs tame_elephant_tusked: valid MC 26.4 LootItemEntityPropertyCondition + entity_type sub-predicate
    if is_am:
        kinds.append("alexsmobs")
        am_path = "data/alexsmobs/advancement/alexsmobs/tame_elephant_tusked.json"
        d = json.loads(zf.read(am_path).decode("utf-8"))
        conds = d.get("criteria", {}).get("tame", {}).get("conditions")
        target_entity = {
            "type": "minecraft:entity_properties",
            "entity": "this",
            "predicate": {
                "entity_type": "alexsmobs:elephant",
                "nbt": "{Tusked:true}",
            },
        }
        if isinstance(conds, dict) and conds.get("entity") != target_entity:
            conds["entity"] = target_entity
            encoded = (json.dumps(d, indent=2) + "\n").encode("utf-8")
            adds[am_path] = (encoded, zf.getinfo(am_path).date_time)

    if not kinds:
        return None, {}, set()
    return "+".join(kinds), adds, rems


def _rewrite_jar_atomic(
    jar_path: Path,
    adds: dict[str, tuple[bytes, tuple[int, ...]]],
    rems: set[str],
) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    written: set[str] = set()
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            fn = info.filename
            if fn in rems and fn not in adds:
                continue
            new_info = zipfile.ZipInfo(fn, date_time=info.date_time)
            if fn.startswith("META-INF/jarjar/") and fn.endswith(".jar"):
                new_info.compress_type = zipfile.ZIP_STORED
            else:
                new_info.compress_type = info.compress_type
            new_info.external_attr = info.external_attr
            new_info.comment = info.comment
            new_info.extra = info.extra
            new_info.create_system = info.create_system
            if fn in adds:
                zout.writestr(new_info, adds[fn][0])
            else:
                zout.writestr(new_info, zin.read(fn))
            written.add(fn)
        for fn in sorted(adds.keys()):
            if fn in written:
                continue
            data, dt = adds[fn]
            new_info = zipfile.ZipInfo(fn, date_time=dt)
            new_info.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(new_info, data)
    os.replace(tmp_jar, jar_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch Track D Findings #3/#4/#5 data files.")
    mode_grp = ap.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--check", action="store_true")
    mode_grp.add_argument("--apply", action="store_true")
    ap.add_argument("jar", type=Path)
    args = ap.parse_args()

    jar_path: Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        kind, adds, rems = _compute_plan(zf)

    if kind is None:
        print(f"ERROR: Not a target JAR for trackd_data_345: {jar_path}", file=sys.stderr)
        return 2

    needs_patch = bool(adds or rems)
    if args.check:
        if not needs_patch:
            print(f"OK (already patched, {kind}): {jar_path.name}")
            return 0
        print(f"UNPATCHED ({kind}: +{len(adds)} -{len(rems)}): {jar_path.name}")
        return 1

    if not needs_patch:
        print(f"NOOP (already patched, {kind}): {jar_path.name}")
        return 0

    _rewrite_jar_atomic(jar_path, adds, rems)
    print(f"PATCHED ({kind}: +{len(adds)} -{len(rems)}): {jar_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
