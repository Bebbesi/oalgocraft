#!/usr/bin/env python3
"""Swarm Run 11 (MC 26.4 / NeoForge 26.4.0.32-beta) N20 Patchouli book patcher.

Deterministic, idempotent, stdlib-only --apply / --check patcher covering ONLY
the 3 jars whose Patchouli books failed to compile in Run 10 (#129) — 4 books
total (plus unregistered multiblock_id pages in those same books that would
otherwise throw IllegalArgumentException in PageMultiblock.build:86):

1. goety-3.2.3.jar (`goety:black_book` & `goety:witches_brew`):
   - Upstream 26.4 port omitted all 5 `IComponentProcessor` classes under
     `com.Polarice3.Goety.compat.patchouli` (only `PatchouliLoaded` remains)
     and omitted all `PatchouliAPI.registerMultiblock(...)` registrations.
   - Templates (25 files across 5 locales: en_us, ja_jp, pt_br, ru_ru, zh_cn):
     `brazier`, `ritual`, `catalyst`, `cauldron`, `sacrifice`.
     Removes the missing `"processor"` key (Patchouli's `BookTemplate` skips
     `Class.forName` and `VariableAssigner` resolves page variables directly or
     falls back to `IVariable.empty()`, which `ItemStackArrayVariableSerializer`
     and `TextComponentVariableSerializer` handle cleanly), preserves all static
     images/icons, authored `#text`, and `pt_br` literal labels, and appends a
     single readable `patchouli:text` fallback displaying `#recipe#` (see JEI).
   - Bare `multiblock_id` pages (67 pages across 5 locales, 14 unregistered
     `goety:*` IDs with no inline `"multiblock"`): converts each to
     `patchouli:text`, preserving `name` -> `title`, `text` (or a clean fallback
     note when absent, e.g. the 4 revive pages), and any gating/anchor fields
     (`anchor`, `advancement`, `flag`).

2. pneumaticcraft-repressurized-8.2.25+mc26.4.jar (`pneumaticcraft:book`):
   - Upstream 26.4 port omitted the entire
     `me.desht.pneumaticcraft.common.thirdparty.patchouli` package (4
     `IComponentProcessor` classes + 1 `ICustomComponent` `ComponentFluid`) and
     all 3 `PatchouliAPI.registerMultiblock(...)` registrations.
   - Templates (12 files across 3 locales: en_us, ja_jp, pt_br):
     `amadron_trade`, `assembly_system`, `pressure_chamber`, `thermo_plant`.
     Removes the missing `"processor"` key, drops the 2 missing
     `patchouli:custom` `ComponentFluid` entries in `thermo_plant.json`, maps
     `assembly_system.json`'s header from `#name` to `#title` (matching the key
     passed by entry pages), preserves static images/icons and authored
     `#header`/`#text`, and appends a single readable `patchouli:text` fallback
     displaying `#recipe#` (see JEI).
   - Bare `multiblock_id` pages (9 pages across 3 locales, 3 unregistered
     `pneumaticcraft:pressure_chamber_{3,4,5}` IDs): converts each to
     `patchouli:text`, preserving `name` -> `title` and `text`.

3. Titanium-Suite-26.4.jar (`industrialforegoing:industrial_foregoing`):
   - Missing template `industrialforegoing:dissolution` referenced 20x (10 in
     `en_us`, 10 in `ja_jp`; Patchouli inherits `en_us` templates as fallback).
   - Adds `assets/industrialforegoing/patchouli_books/industrial_foregoing/en_us/templates/dissolution.json`
     displaying the `Dissolution Chamber` header, framed
     `industrialforegoing:dissolution_chamber` icon, and readable fallback text
     with `#recipe#` pointing to JEI.

Why pure JSON (no emitted `.class` files)?
- `0` bytecode references to any of the 10 missing Patchouli classes exist.
- Avoids injecting compile/runtime dependencies on Patchouli's client-only API
  into third-party mod jars (safe on dedicated servers and split-package checks).

Usage:
  python port/tools/patch_swarm_run11_patchouli_26_4.py --check [mods_dir]
  python port/tools/patch_swarm_run11_patchouli_26_4.py --apply [mods_dir]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

from jar_tools import write_zip_entry

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))

GOETY_JAR = "goety-3.2.3.jar"
PNC_JAR = "pneumaticcraft-repressurized-8.2.25+mc26.4.jar"
TITANIUM_JAR = "Titanium-Suite-26.4.jar"

OWNED_JARS = frozenset({GOETY_JAR, PNC_JAR, TITANIUM_JAR})

DETERMINISTIC_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_ENTRY_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

GOETY_MISSING_PROCESSORS = frozenset(
    {
        "com.Polarice3.Goety.compat.patchouli.BrazierRecipeProcessor",
        "com.Polarice3.Goety.compat.patchouli.RitualRecipeProcessor",
        "com.Polarice3.Goety.compat.patchouli.BrewingCatalystProcessor",
        "com.Polarice3.Goety.compat.patchouli.CauldronRecipeProcessor",
        "com.Polarice3.Goety.compat.patchouli.BrewingSacrificeProcessor",
    }
)

# stem -> (label, x, y)
GOETY_TEMPLATE_FALLBACK: dict[str, tuple[str, int, int]] = {
    "brazier": ("Brazier recipe: #recipe# (see JEI)", 5, 122),
    "ritual": ("Ritual recipe: #recipe# (see JEI)", 5, 120),
    "catalyst": ("Brew catalyst: #recipe# (see JEI)", 0, 38),
    "cauldron": ("Cauldron recipe: #recipe# (see JEI)", 5, 122),
    "sacrifice": ("Brew sacrifice: #recipe# (see JEI)", 0, 38),
}

GOETY_UNREGISTERED_MULTIBLOCKS = frozenset(
    {
        "goety:flame_construct",
        "goety:grave_golem",
        "goety:grave_golem_revive",
        "goety:grave_monstrosity",
        "goety:grave_monstrosity_revive",
        "goety:ice_golem",
        "goety:leapleaf",
        "goety:redstone_golem",
        "goety:redstone_golem_revive",
        "goety:redstone_monstrosity",
        "goety:redstone_monstrosity_revive",
        "goety:so_example",
        "goety:squall_golem",
        "goety:whisperer",
    }
)

PNC_MISSING_PROCESSORS = frozenset(
    {
        "me.desht.pneumaticcraft.common.thirdparty.patchouli.ProcessorAmadronTrade",
        "me.desht.pneumaticcraft.common.thirdparty.patchouli.ProcessorAssemblySystem",
        "me.desht.pneumaticcraft.common.thirdparty.patchouli.ProcessorPressureChamber",
        "me.desht.pneumaticcraft.common.thirdparty.patchouli.ProcessorThermoPlant",
    }
)

PNC_MISSING_CUSTOM_COMPONENTS = frozenset(
    {
        "me.desht.pneumaticcraft.common.thirdparty.patchouli.ComponentFluid",
    }
)

PNC_TEMPLATE_FALLBACK: dict[str, tuple[str, int, int]] = {
    "amadron_trade": ("Amadron trade: #recipe# (see JEI)", 5, 115),
    "assembly_system": ("Assembly recipe: #recipe# (see JEI)", 5, 36),
    "pressure_chamber": ("Pressure Chamber recipe: #recipe# (see JEI)", 5, 100),
    "thermo_plant": ("Thermo Plant recipe: #recipe# (see JEI)", 5, 80),
}

PNC_UNREGISTERED_MULTIBLOCKS = frozenset(
    {
        "pneumaticcraft:pressure_chamber_3",
        "pneumaticcraft:pressure_chamber_4",
        "pneumaticcraft:pressure_chamber_5",
    }
)

IF_DISSOLUTION_ENTRY = (
    "assets/industrialforegoing/patchouli_books/industrial_foregoing/en_us/templates/dissolution.json"
)
IF_DISSOLUTION_TEMPLATE: dict[str, Any] = {
    "components": [
        {
            "type": "patchouli:header",
            "text": "Dissolution Chamber",
            "centered": True,
            "x": -1,
            "y": -1,
        },
        {
            "type": "patchouli:item",
            "item": "industrialforegoing:dissolution_chamber",
            "framed": True,
            "x": 50,
            "y": 18,
        },
        {
            "type": "patchouli:text",
            "text": (
                "Crafted in the $(item)Dissolution Chamber$()."
                "$(br2)Recipe: $(2)#recipe#$()"
                "$(br2)Check JEI for full ingredients and fluid input."
            ),
            "x": 0,
            "y": 46,
        },
    ]
}

MULTIBLOCK_FALLBACK_TEXT = "Multiblock preview unavailable (see structure details on the previous page)."


def dump_json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def has_recipe_fallback(components: list[Any]) -> bool:
    for comp in components:
        if isinstance(comp, dict) and comp.get("type") == "patchouli:text":
            txt = comp.get("text")
            if isinstance(txt, str) and "#recipe#" in txt:
                return True
    return False


def has_literal_text_near(components: list[Any], y: int) -> bool:
    for comp in components:
        if isinstance(comp, dict) and comp.get("type") == "patchouli:text":
            txt = comp.get("text")
            cy = comp.get("y")
            if isinstance(txt, str) and not txt.startswith("#") and isinstance(cy, int) and abs(cy - y) <= 4:
                return True
    return False


def transform_template(
    data: dict[str, Any],
    stem: str,
    *,
    missing_processors: frozenset[str],
    missing_custom: frozenset[str],
    fallbacks: dict[str, tuple[str, int, int]],
    rebind_name_to_title: bool = False,
) -> tuple[bool, list[str]]:
    changed = False
    reasons: list[str] = []

    proc = data.get("processor")
    if isinstance(proc, str) and proc in missing_processors:
        del data["processor"]
        changed = True
        reasons.append(f"removed missing processor {proc.rsplit('.', 1)[-1]}")

    comps = data.get("components")
    if isinstance(comps, list):
        if missing_custom:
            new_comps = []
            removed = 0
            for comp in comps:
                if (
                    isinstance(comp, dict)
                    and comp.get("type") in ("patchouli:custom", "custom")
                    and comp.get("class") in missing_custom
                ):
                    removed += 1
                    continue
                new_comps.append(comp)
            if removed:
                comps = new_comps
                data["components"] = comps
                changed = True
                reasons.append(f"removed {removed} missing custom component(s)")

        if rebind_name_to_title:
            for comp in comps:
                if (
                    isinstance(comp, dict)
                    and comp.get("type") == "patchouli:header"
                    and comp.get("text") == "#name"
                ):
                    comp["text"] = "#title"
                    changed = True
                    reasons.append("rebound header #name -> #title")

        if stem in fallbacks and not has_recipe_fallback(comps):
            label, fx, fy = fallbacks[stem]
            # Avoid overlapping translated literal labels (e.g. goety pt_br/sacrifice.json).
            if stem in ("catalyst", "sacrifice") and has_literal_text_near(comps, fy):
                fy = 115
            comps.append({"type": "patchouli:text", "text": label, "x": fx, "y": fy})
            changed = True
            reasons.append("added #recipe# JEI fallback text")

    return changed, reasons


def transform_entry_multiblocks(
    data: dict[str, Any],
    unregistered_ids: frozenset[str],
) -> int:
    pages = data.get("pages")
    if not isinstance(pages, list):
        return 0
    converted = 0
    for idx, page in enumerate(pages):
        if not isinstance(page, dict):
            continue
        if page.get("type") not in ("multiblock", "patchouli:multiblock"):
            continue
        mb_id = page.get("multiblock_id")
        if not isinstance(mb_id, str) or mb_id not in unregistered_ids:
            continue
        if page.get("multiblock") is not None:
            continue
        new_page: dict[str, Any] = {"type": "patchouli:text"}
        name = page.get("name")
        if isinstance(name, str) and name:
            new_page["title"] = name
        text = page.get("text")
        if isinstance(text, str) and text:
            new_page["text"] = text
        else:
            new_page["text"] = MULTIBLOCK_FALLBACK_TEXT
        for k, v in page.items():
            if k not in ("type", "multiblock_id", "enable_visualize", "name", "text"):
                new_page[k] = v
        pages[idx] = new_page
        converted += 1
    return converted


def plan_jar(jar_path: Path) -> tuple[dict[str, bytes], dict[str, bytes], list[str]]:
    """Return (replacements, additions, messages) for one owned jar."""
    jar_name = jar_path.name
    replacements: dict[str, bytes] = {}
    additions: dict[str, bytes] = {}
    messages: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        if jar_name == GOETY_JAR:
            tpl_re = re.compile(r"^assets/goety/patchouli_books/(?:black_book|witches_brew)/[^/]+/templates/([^/]+)\.json$")
            ent_re = re.compile(r"^assets/goety/patchouli_books/(?:black_book|witches_brew)/[^/]+/entries/.+\.json$")
            tpl_count = 0
            mb_files = 0
            mb_pages = 0
            for name in sorted(names):
                mt = tpl_re.match(name)
                if mt:
                    stem = mt.group(1)
                    if stem not in GOETY_TEMPLATE_FALLBACK:
                        continue
                    data = json.loads(zf.read(name).decode("utf-8-sig"))
                    changed, _ = transform_template(
                        data,
                        stem,
                        missing_processors=GOETY_MISSING_PROCESSORS,
                        missing_custom=frozenset(),
                        fallbacks=GOETY_TEMPLATE_FALLBACK,
                    )
                    if changed:
                        replacements[name] = dump_json_bytes(data)
                        tpl_count += 1
                elif ent_re.match(name):
                    data = json.loads(zf.read(name).decode("utf-8-sig"))
                    conv = transform_entry_multiblocks(data, GOETY_UNREGISTERED_MULTIBLOCKS)
                    if conv:
                        replacements[name] = dump_json_bytes(data)
                        mb_files += 1
                        mb_pages += conv
            if tpl_count:
                messages.append(f"{jar_name}: patched {tpl_count} template JSON(s) (5 missing Goety processors)")
            if mb_pages:
                messages.append(
                    f"{jar_name}: converted {mb_pages} unregistered multiblock_id page(s) in {mb_files} entry JSON(s)"
                )

        elif jar_name == PNC_JAR:
            tpl_re = re.compile(r"^assets/pneumaticcraft/patchouli_books/book/[^/]+/templates/([^/]+)\.json$")
            ent_re = re.compile(r"^assets/pneumaticcraft/patchouli_books/book/[^/]+/entries/.+\.json$")
            tpl_count = 0
            mb_files = 0
            mb_pages = 0
            for name in sorted(names):
                mt = tpl_re.match(name)
                if mt:
                    stem = mt.group(1)
                    if stem not in PNC_TEMPLATE_FALLBACK:
                        continue
                    data = json.loads(zf.read(name).decode("utf-8-sig"))
                    changed, _ = transform_template(
                        data,
                        stem,
                        missing_processors=PNC_MISSING_PROCESSORS,
                        missing_custom=PNC_MISSING_CUSTOM_COMPONENTS,
                        fallbacks=PNC_TEMPLATE_FALLBACK,
                        rebind_name_to_title=(stem == "assembly_system"),
                    )
                    if changed:
                        replacements[name] = dump_json_bytes(data)
                        tpl_count += 1
                elif ent_re.match(name):
                    data = json.loads(zf.read(name).decode("utf-8-sig"))
                    conv = transform_entry_multiblocks(data, PNC_UNREGISTERED_MULTIBLOCKS)
                    if conv:
                        replacements[name] = dump_json_bytes(data)
                        mb_files += 1
                        mb_pages += conv
            if tpl_count:
                messages.append(
                    f"{jar_name}: patched {tpl_count} template JSON(s) (4 missing PNC processors + ComponentFluid)"
                )
            if mb_pages:
                messages.append(
                    f"{jar_name}: converted {mb_pages} unregistered multiblock_id page(s) in {mb_files} entry JSON(s)"
                )

        elif jar_name == TITANIUM_JAR:
            expected = dump_json_bytes(IF_DISSOLUTION_TEMPLATE)
            if IF_DISSOLUTION_ENTRY not in names:
                additions[IF_DISSOLUTION_ENTRY] = expected
                messages.append(f"{jar_name}: added {IF_DISSOLUTION_ENTRY}")
            else:
                cur = zf.read(IF_DISSOLUTION_ENTRY)
                if cur != expected:
                    replacements[IF_DISSOLUTION_ENTRY] = expected
                    messages.append(f"{jar_name}: updated {IF_DISSOLUTION_ENTRY}")

        else:
            raise RuntimeError(f"Refusing to plan unowned jar: {jar_name}")

    return replacements, additions, messages


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    if not replacements and not additions:
        return
    tmp_path = jar_path.with_name(jar_path.name + ".swarm_run11_patchouli.tmp")
    seen: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for zi in zin.infolist():
                name = zi.filename
                if name in seen or SIG_ENTRY_RE.match(name):
                    continue
                seen.add(name)
                if name in replacements:
                    new_zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_TIME)
                    new_zi.compress_type = zi.compress_type
                    new_zi.external_attr = zi.external_attr
                    new_zi.create_system = zi.create_system
                    write_zip_entry(zout, new_zi, replacements[name])
                else:
                    write_zip_entry(zout, zi, zin.read(zi))
            for name in sorted(additions):
                if name in seen:
                    continue
                new_zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_TIME)
                new_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, new_zi, additions[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 Run 11 N20 Patchouli book patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="?", const="", metavar="MODS_DIR", help="Verify all N20 Patchouli fixes.")
    mode.add_argument("--apply", nargs="?", const="", metavar="MODS_DIR", help="Apply all N20 Patchouli fixes.")
    parser.add_argument("--mods-dir", type=Path, default=None, help="Override mods directory.")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Accepted for CLI compatibility (unused).")
    args = parser.parse_args(argv)

    is_apply = args.apply is not None
    mode_arg = args.apply if is_apply else args.check
    if args.mods_dir is not None:
        mods_dir = args.mods_dir
    elif mode_arg:
        mods_dir = Path(mode_arg)
    else:
        mods_dir = DEFAULT_MODS_DIR

    if not mods_dir.is_dir():
        print(f"ERROR: mods dir not found: {mods_dir}", file=sys.stderr)
        return 2

    all_messages: list[str] = []
    for jar_name in (GOETY_JAR, PNC_JAR, TITANIUM_JAR):
        jar_path = mods_dir / jar_name
        if not jar_path.is_file():
            print(f"ERROR: missing target jar: {jar_path}", file=sys.stderr)
            return 2
        replacements, additions, messages = plan_jar(jar_path)
        all_messages.extend(messages)
        if is_apply and (replacements or additions):
            rewrite_jar_atomic(jar_path, replacements, additions)

    if is_apply:
        if all_messages:
            for msg in all_messages:
                print(f"[PATCHED] {msg}")
            print(f"SUMMARY: applied {len(all_messages)} change group(s) in {mods_dir}")
        else:
            print(f"SUMMARY: 0 changes (already up to date) in {mods_dir}")
        return 0

    if all_messages:
        for msg in all_messages:
            print(f"[NEEDED] {msg}")
        print(f"SUMMARY: {len(all_messages)} pending change group(s) in {mods_dir}")
        return 1

    print(f"SUMMARY: OK (all {len(OWNED_JARS)} Run 11 Patchouli jars verified clean) in {mods_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
