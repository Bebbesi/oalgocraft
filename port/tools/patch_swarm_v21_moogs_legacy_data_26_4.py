#!/usr/bin/env python3
"""Deterministic, idempotent JSON pre-migrator for Moogs-Suite-26.4.jar
(pre-26.3 MVS / MNS / MES datapack JSON upgrade).

Root cause:
  `Moogs-Suite-26.4.jar` ships 812 pre-26.3 JSON files across `mvs`, `mns`,
  and `mes` (`processor_list`, `template_pool`, `structure`, `loot_table`).
  On every world creation and datapack reload, `LegacyDataUpgrader.upgrade(...)`
  walks and rewrites every JSON tree on the fly, adding ~6.3s to singleplayer
  world creation and ~3.4s to dedicated server startup/reload.

Fix:
  Pre-apply the exact `com.finndog.moogs_structures.compat.LegacyDataUpgrader`
  and `BlockAliasCompatCodec.RENAMES` (`minecraft:chain` -> `minecraft:iron_chain`)
  transformations offline to all matching JSON files in `Moogs-Suite-26.4.jar`:
    1. `worldgen/processor_list`, `worldgen/template_pool`, `worldgen/structure`:
       - Rename block-state `"Name"` -> `"id"` and `"Properties"` -> `"properties"`.
       - Alias `"id": "minecraft:chain"` -> `"minecraft:iron_chain"`.
    2. `worldgen/structure` only:
       - Convert `spawn_overrides.*.spawns[*]` `minCount`/`maxCount` -> `count`
         int provider (scalar if equal, else `minecraft:uniform` with
         `min_inclusive`/`max_inclusive`).
    3. `loot_table`, `predicate`, `item_modifier`:
       - Rename `"function"` -> `"type"`, `"conditions"` array -> `"condition"`
         (single element or `minecraft:all_of` with `"terms"`), and condition
         `"condition"` primitive -> `"type"` (recursing into `"terms"`/`"term"`).
       - Add `"type": "minecraft:uniform"` to `{min, max}` objects under
         `NUMBER_FIELDS` (`rolls`, `bonus_rolls`, `count`, `levels`, `damage`,
         `amplifier`, `duration`, `amount`, `chance`).

Strict precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import sys
import zipfile
from typing import Any

ZIP_DT = (1980, 1, 1, 0, 0, 0)

MARKER_CLASS = "com/finndog/moogs_structures/compat/LegacyDataUpgrader.class"

BLOCK_STATE_RE = re.compile(
    r"^data/[^/]+/worldgen/(processor_list|template_pool|structure)/.+\.json$"
)
LOOT_RE = re.compile(
    r"^data/[^/]+/(loot_table|predicate|item_modifier)/.+\.json$"
)

BLOCK_ALIASES = {
    "minecraft:chain": "minecraft:iron_chain",
}

NUMBER_FIELDS = frozenset(
    {
        "rolls",
        "bonus_rolls",
        "count",
        "levels",
        "damage",
        "amplifier",
        "duration",
        "amount",
        "chance",
    }
)


def is_json_primitive(val: Any) -> bool:
    return isinstance(val, (str, int, float, bool))


def rename_block_states(elem: Any) -> int:
    changes = 0
    if isinstance(elem, dict):
        if (
            "Name" in elem
            and is_json_primitive(elem["Name"])
            and "id" not in elem
        ):
            elem["id"] = elem.pop("Name")
            if "Properties" in elem and "properties" not in elem:
                elem["properties"] = elem.pop("Properties")
            changes += 1
        id_val = elem.get("id")
        if isinstance(id_val, str) and id_val in BLOCK_ALIASES:
            elem["id"] = BLOCK_ALIASES[id_val]
            changes += 1
        for val in elem.values():
            changes += rename_block_states(val)
    elif isinstance(elem, list):
        for item in elem:
            changes += rename_block_states(item)
    return changes


def int_provider(min_val: int, max_val: int) -> Any:
    if min_val == max_val:
        return min_val
    return {
        "type": "minecraft:uniform",
        "min_inclusive": min_val,
        "max_inclusive": max_val,
    }


def upgrade_spawn_overrides(root: dict[str, Any]) -> int:
    so = root.get("spawn_overrides")
    if not isinstance(so, dict):
        return 0
    changes = 0
    for cat_val in so.values():
        if not isinstance(cat_val, dict):
            continue
        spawns = cat_val.get("spawns")
        if not isinstance(spawns, list):
            continue
        for entry in spawns:
            if not isinstance(entry, dict):
                continue
            if "count" in entry:
                continue
            if "minCount" not in entry and "maxCount" not in entry:
                continue
            min_c = int(entry["minCount"]) if "minCount" in entry else 1
            max_c = int(entry["maxCount"]) if "maxCount" in entry else min_c
            entry.pop("minCount", None)
            entry.pop("maxCount", None)
            entry["count"] = int_provider(min_c, max_c)
            changes += 1
    return changes


def upgrade_condition(elem: Any) -> int:
    if not isinstance(elem, dict):
        return 0
    changes = 0
    if (
        "condition" in elem
        and is_json_primitive(elem["condition"])
        and "type" not in elem
    ):
        elem["type"] = elem.pop("condition")
        changes += 1
    terms = elem.get("terms")
    if isinstance(terms, list):
        for term in terms:
            changes += upgrade_condition(term)
    if "term" in elem:
        changes += upgrade_condition(elem["term"])
    return changes


def upgrade_loot_tree(elem: Any, parent_key: str | None) -> int:
    changes = 0
    if isinstance(elem, dict):
        if (
            "function" in elem
            and is_json_primitive(elem["function"])
            and "type" not in elem
        ):
            elem["type"] = elem.pop("function")
            changes += 1
        conds = elem.get("conditions")
        if isinstance(conds, list) and "condition" not in elem:
            elem.pop("conditions")
            for c in conds:
                changes += upgrade_condition(c)
            if len(conds) == 1:
                elem["condition"] = conds[0]
            elif len(conds) > 1:
                elem["condition"] = {
                    "type": "minecraft:all_of",
                    "terms": conds,
                }
            changes += 1
        if (
            parent_key is not None
            and parent_key in NUMBER_FIELDS
            and "min" in elem
            and "max" in elem
            and "type" not in elem
        ):
            elem["type"] = "minecraft:uniform"
            changes += 1
        for k, v in list(elem.items()):
            changes += upgrade_loot_tree(v, k)
    elif isinstance(elem, list):
        for item in elem:
            changes += upgrade_loot_tree(item, parent_key)
    return changes


def upgrade_entry(entry_name: str, doc: Any) -> int:
    if not isinstance(doc, dict):
        return 0
    m_bs = BLOCK_STATE_RE.match(entry_name)
    if m_bs:
        changes = rename_block_states(doc)
        if m_bs.group(1) == "structure":
            changes += upgrade_spawn_overrides(doc)
        return changes
    m_loot = LOOT_RE.match(entry_name)
    if m_loot:
        changes = 0
        if m_loot.group(1) == "predicate":
            changes += upgrade_condition(doc)
        changes += upgrade_loot_tree(doc, None)
        return changes
    return 0


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(
    jar_path: pathlib.Path, replacements: dict[str, bytes]
) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries = sorted(zin.infolist(), key=lambda zi: zi.filename)
        with zipfile.ZipFile(tmp_jar, "w") as zout:
            for zi in entries:
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                nzi = zipfile.ZipInfo(zi.filename, date_time=ZIP_DT)
                nzi.compress_type = (
                    zipfile.ZIP_STORED
                    if zi.filename.endswith(".jar") or zi.is_dir()
                    else zipfile.ZIP_DEFLATED
                )
                nzi.external_attr = zi.external_attr
                zout.writestr(nzi, data)
    os.replace(tmp_jar, jar_path)


def run_patcher(jar_path: pathlib.Path, check_only: bool) -> int:
    if not jar_path.exists():
        print(f"PRECOND_FAIL: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    replacements: dict[str, bytes] = {}
    scanned = 0
    total_changes = 0

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if MARKER_CLASS not in names:
            print(f"PRECOND_FAIL: {MARKER_CLASS} missing in {jar_path}", file=sys.stderr)
            return 2

        for name in sorted(names):
            if not (BLOCK_STATE_RE.match(name) or LOOT_RE.match(name)):
                continue
            scanned += 1
            raw = zf.read(name)
            try:
                doc = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                print(f"PRECOND_FAIL: invalid JSON in {name}: {exc}", file=sys.stderr)
                return 2
            changes = upgrade_entry(name, doc)
            if changes > 0:
                total_changes += changes
                replacements[name] = (
                    json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
                ).encode("utf-8")

    if scanned == 0:
        print(f"PRECOND_FAIL: no Moog datapack JSONs found in {jar_path}", file=sys.stderr)
        return 2

    if not replacements:
        print(f"ALREADY_PATCHED: 0/{scanned} Moog JSONs need 26.3 upgrade")
        return 0

    if check_only:
        print(
            f"NEEDS_PATCH: {len(replacements)}/{scanned} Moog JSONs need 26.3 upgrade "
            f"({total_changes} transforms)"
        )
        return 1

    rewrite_jar_deterministic(jar_path, replacements)
    print(
        f"PATCHED: upgraded {len(replacements)}/{scanned} Moog JSONs "
        f"({total_changes} transforms)\n"
        f"SHA256: {sha256_file(jar_path)}  ({jar_path.stat().st_size} bytes)"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("jar", type=pathlib.Path, help="Path to Moogs-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check status without modifying JAR")
    args = ap.parse_args()
    return run_patcher(args.jar, args.check)


if __name__ == "__main__":
    sys.exit(main())
