#!/usr/bin/env python3
"""Deterministic, idempotent MC 26.4 item model, texture & lang fixes (v1.0.20).

Fixes all 27 player-visible missingno/magenta items and 7 raw untranslated
StorageDrawers pale_oak keys found by the 100% BuiltInRegistries.ITEM probe
across 8 client+shared JARs (assets/ only — zero .class or data/ edits):

1. hexerei-26.4.jar (14 items):
   - Replaces legacy pre-1.21.4 builtin/entity models with real baked / vanilla
     minecraft:chest special models using textures already shipped in the JAR:
     book_canvas, broom_keychain, crow_blank_amulet, herb_jar, mixing_cauldron,
     book_of_colors, notebook, candle, {mahogany,willow,witch_hazel}_chest,
     {mahogany,willow,witch_hazel}_broom.
2. Create-Suite-26.4.jar (4 createbionics items + 3 MULTIPLE_ATLASES WARNs):
   - Re-includes only the 2 item-referenced sprites (oxhauler/color/5 &
     organ/organ_1) after the 6 createbionics VRAM filters in items.json,
     keeping 218.81 MB of unused entity textures excluded.
3. ImmersiveEngineering-Suite-26.4.jar (5 items):
   - immersiveengineering:revolver: fixes missing item/ prefix in revolver.mtl
     and populates revolver.json textures.
   - immersivegeology:ballmill: fixes hardcoded local Windows path in
     display_ballmill.mtl and populates ballmill.json textures.
   - immersivetechnology:{solar_collector,solar_reflector}: fills empty
     `newmtl none` blocks in solar_*.mtl and populates composite children OBJ
     textures + particle.
   - immersiveengineering:charging_station: populates composite children OBJ
     textures in models/metal_device/charging_station.json.
4. Mekanism-Suite-26.4.jar (2 items):
   - Wraps mekanism:module and mekanism:upgrade item definitions in
     minecraft:condition (minecraft:has_component) so component-bearing stacks
     use mekanism:component_item identically while bare default stacks fall
     back cleanly to real module/upgrade icons instead of missingno.
5. ArsNouveau-Suite-26.4.jar (1 item):
   - Points ars_additions:enchanting_wixie_cauldron item model to
     ars_nouveau:block/wixie_cauldron_empty and fixes block/ typo in block model.
6. deeperdarker-neoforge-26.4-1.4.1.jar (1 item):
   - Replaces legacy builtin/entity gloomslate_pot item model with 3D decorated
     pot geometry using deeperdarker gloomslate block textures.
7. Abnormals-Suite-26.4.jar (1 item):
   - Copies misnamed environmental cedar/trapped_new.png -> cedar/trapped.png.
8. StorageDrawers-neoforge-26.4.0.2.jar (7 raw keys):
   - Adds missing block.storagedrawers.mat.pale_oak translation in en_us & it_it.

Exit codes:
  0: --check all clean, or --apply succeeded
  1: --check found pending patches
  2: invalid usage or missing target JARs / preconditions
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
from typing import Callable

ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/.*\.(?:SF|DSA|RSA|EC)$", re.IGNORECASE)

CREATEBIONICS_REINCLUDE_SINGLES: tuple[dict[str, str], ...] = (
    {"type": "minecraft:single", "resource": "createbionics:item/entity/oxhauler/color/5"},
    {"type": "minecraft:single", "resource": "createbionics:item/entity/organ/organ_1"},
)

HEXEREI_WOODS = ("mahogany", "willow", "witch_hazel")

BROOM_DISPLAY = {
    "thirdperson_righthand": {
        "rotation": [0, 90, 25],
        "translation": [0, 3.0, 1.0],
        "scale": [0.85, 0.85, 0.85],
    },
    "thirdperson_lefthand": {
        "rotation": [0, -90, -25],
        "translation": [0, 3.0, 1.0],
        "scale": [0.85, 0.85, 0.85],
    },
    "firstperson_righthand": {
        "rotation": [0, 90, 25],
        "translation": [1.13, 3.2, 1.13],
        "scale": [0.68, 0.68, 0.68],
    },
    "firstperson_lefthand": {
        "rotation": [0, -90, -25],
        "translation": [1.13, 3.2, 1.13],
        "scale": [0.68, 0.68, 0.68],
    },
    "ground": {
        "rotation": [0, 0, 45],
        "translation": [0, 3.0, 0],
        "scale": [0.5, 0.5, 0.5],
    },
    "gui": {
        "rotation": [20, 45, -35],
        "translation": [0.5, -0.5, 0],
        "scale": [0.75, 0.75, 0.75],
    },
    "fixed": {
        "rotation": [0, 0, -45],
        "translation": [0, 0, 0],
        "scale": [0.75, 0.75, 0.75],
    },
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


def rewrite_jar(
    jar_path: Path,
    replacements: dict[str, bytes] | None = None,
    additions: dict[str, bytes] | None = None,
) -> None:
    replacements = replacements or {}
    additions = additions or {}
    out_fd, out_name = tempfile.mkstemp(prefix=".v20_assets_", suffix=".jar", dir=str(jar_path.parent))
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
                data = replacements[info.filename] if info.filename in replacements else zin.read(info.filename)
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


def build_box(
    frm: list[float],
    to: list[float],
    tex_key: str,
    uv: list[float] | None = None,
) -> dict[str, object]:
    uv_rect = uv or [0, 0, 16, 16]
    return {
        "from": frm,
        "to": to,
        "faces": {
            face: {"uv": uv_rect, "texture": f"#{tex_key}"}
            for face in ("north", "east", "south", "west", "up", "down")
        },
    }


def patch_hexerei(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if "assets/hexerei/models/item/book_canvas.json" not in names:
            raise ValueError(f"Precondition failed: missing hexerei anchor in {jar_path.name}")

        # 1. Direct parent-replacement 2D/3D items already present in hexerei
        simple_parents = {
            "assets/hexerei/models/item/book_canvas.json": {"parent": "hexerei:item/book_canvas_back"},
            "assets/hexerei/models/item/broom_keychain.json": {"parent": "hexerei:item/broom_keychain_base"},
            "assets/hexerei/models/item/crow_blank_amulet.json": {"parent": "hexerei:item/crow_blank_amulet_trinket"},
            "assets/hexerei/models/item/book_of_colors.json": {
                "parent": "hexerei:item/book_of_shadows",
                "textures": {
                    "0": "hexerei:block/book_dyed",
                    "particle": "hexerei:block/book_dyed",
                },
            },
            "assets/hexerei/models/item/notebook.json": {
                "parent": "hexerei:item/book_of_shadows",
                "textures": {
                    "0": "hexerei:block/book",
                    "particle": "hexerei:block/book",
                },
            },
        }
        for path, target_obj in simple_parents.items():
            if path in names:
                cur = parse_json_bytes(zf.read(path))
                if cur != target_obj:
                    repls[path] = dump_json(target_obj)

        # 2. Block-model backed items (preserve existing display transforms)
        for path, new_parent in (
            ("assets/hexerei/models/item/herb_jar.json", "hexerei:block/herb_jar"),
            ("assets/hexerei/models/item/mixing_cauldron.json", "hexerei:block/mixing_cauldron"),
        ):
            if path in names:
                cur = parse_json_bytes(zf.read(path))
                if isinstance(cur, dict) and cur.get("parent") != new_parent:
                    new_obj: dict[str, object] = {"parent": new_parent}
                    if isinstance(cur.get("display"), dict):
                        new_obj["display"] = cur["display"]
                    repls[path] = dump_json(new_obj)

        # 3. Candle: 3D wax pillar + wick using hexerei:block/candle
        candle_path = "assets/hexerei/models/item/candle.json"
        if candle_path in names:
            cur = parse_json_bytes(zf.read(candle_path))
            if isinstance(cur, dict):
                candle_obj: dict[str, object] = {
                    "parent": "minecraft:block/block",
                    "textures": {
                        "wax": "hexerei:block/candle",
                        "particle": "hexerei:block/candle",
                    },
                    "elements": [
                        build_box([5.5, 0, 5.5], [10.5, 11, 10.5], "wax", [2, 2, 14, 14]),
                        build_box([7.5, 11, 7.5], [8.5, 13.5, 8.5], "wax", [7, 0, 9, 3]),
                    ],
                }
                if isinstance(cur.get("display"), dict):
                    candle_obj["display"] = cur["display"]
                if cur != candle_obj:
                    repls[candle_path] = dump_json(candle_obj)

        # 4. Mahogany / Willow / Witch Hazel chests: vanilla minecraft:chest SpecialModelRenderer
        for wood in HEXEREI_WOODS:
            item_def = f"assets/hexerei/items/{wood}_chest.json"
            target_def = {
                "model": {
                    "type": "minecraft:special",
                    "base": f"hexerei:item/{wood}_chest",
                    "model": {
                        "type": "minecraft:chest",
                        "texture": f"hexerei:{wood}",
                    },
                }
            }
            if item_def in names and parse_json_bytes(zf.read(item_def)) != target_def:
                repls[item_def] = dump_json(target_def)

            chest_model = f"assets/hexerei/models/item/{wood}_chest.json"
            target_cm = {
                "parent": "minecraft:item/chest",
                "textures": {
                    "particle": f"hexerei:block/{wood}_planks",
                },
            }
            if chest_model in names and parse_json_bytes(zf.read(chest_model)) != target_cm:
                repls[chest_model] = dump_json(target_cm)

        # 5. Mahogany / Willow / Witch Hazel brooms: 3D broomstick + bristle brush
        for wood in HEXEREI_WOODS:
            broom_path = f"assets/hexerei/models/item/{wood}_broom.json"
            if broom_path in names:
                cur = parse_json_bytes(zf.read(broom_path))
                broom_obj = {
                    "parent": "minecraft:block/block",
                    "textures": {
                        "wood": f"hexerei:block/{wood}_planks",
                        "brush": "hexerei:block/broom",
                        "particle": f"hexerei:block/{wood}_planks",
                    },
                    "elements": [
                        build_box([7.25, 5, 7.25], [8.75, 22, 8.75], "wood", [0, 0, 4, 16]),
                        build_box([6.5, 4, 6.5], [9.5, 6, 9.5], "wood", [2, 2, 14, 6]),
                        build_box([5.5, 0, 5.5], [10.5, 4.5, 10.5], "brush", [0, 0, 16, 16]),
                    ],
                    "display": BROOM_DISPLAY,
                }
                if cur != broom_obj:
                    repls[broom_path] = dump_json(broom_obj)

    if not repls:
        print(f"[v20-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v20-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def patch_create_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    items_atlas = "assets/minecraft/atlases/items.json"
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if items_atlas not in names or "assets/createbionics/models/item/oxhauler_front_item.json" not in names:
            raise ValueError(f"Precondition failed: missing createbionics/items.json in {jar_path.name}")
        obj = parse_json_bytes(zf.read(items_atlas))
        if not isinstance(obj, dict) or not isinstance(obj.get("sources"), list):
            raise ValueError(f"Invalid items.json in {jar_path.name}")
        sources = obj["sources"]
        # Find the last createbionics minecraft:filter index so singles come AFTER filters
        last_cb_filter_idx = -1
        for i, s in enumerate(sources):
            if (
                isinstance(s, dict)
                and s.get("type") == "minecraft:filter"
                and isinstance(s.get("pattern"), dict)
                and s["pattern"].get("namespace") == "^createbionics$"
            ):
                last_cb_filter_idx = i
        changed = False
        for single in CREATEBIONICS_REINCLUDE_SINGLES:
            res = single["resource"]
            # Check if an entry exists AFTER last_cb_filter_idx
            present_after = any(
                isinstance(s, dict)
                and s.get("type") in ("single", "minecraft:single")
                and s.get("resource") == res
                for s in sources[last_cb_filter_idx + 1 :]
            )
            if not present_after:
                sources.append(dict(single))
                changed = True
        if changed:
            repls[items_atlas] = dump_json(obj)

    if not repls:
        print(f"[v20-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v20-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} (createbionics 2 item singles)")
    return True


def parse_obj_mtl_textures(
    zf: zipfile.ZipFile,
    names: set[str],
    model_id: str,
    repls: dict[str, bytes],
) -> list[str]:
    ns, rel = model_id.split(":", 1) if ":" in model_id else ("minecraft", model_id)
    obj_entry = f"assets/{ns}/{rel}"
    if obj_entry not in names:
        return []
    obj_dir = obj_entry.rsplit("/", 1)[0]
    obj_txt = (repls.get(obj_entry) or zf.read(obj_entry)).decode("utf-8", "replace")
    found: list[str] = []
    seen: set[str] = set()
    for ml in re.findall(r"(?m)^\s*mtllib\s+(\S+)", obj_txt):
        mtl_entry = f"{obj_dir}/{ml}"
        if mtl_entry not in names:
            continue
        mtl_txt = (repls.get(mtl_entry) or zf.read(mtl_entry)).decode("utf-8", "replace")
        for m in re.finditer(r"(?m)^\s*map_Kd\s+(.+?)\s*$", mtl_txt):
            val = m.group(1).strip()
            if not val or val.startswith("#") or ":/" in val or ":\\" in val or " " in val:
                continue
            if val not in seen:
                seen.add(val)
                found.append(val)
    return found


def patch_ie_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if "assets/immersiveengineering/models/item/revolver.mtl" not in names:
            raise ValueError(f"Precondition failed: missing IE revolver.mtl in {jar_path.name}")

        # 1. IE revolver.mtl: add missing item/ prefix
        rev_mtl = "assets/immersiveengineering/models/item/revolver.mtl"
        txt = zf.read(rev_mtl).decode("utf-8", "replace")
        new_txt = txt.replace(
            "map_Kd immersiveengineering:revolvers/revolver",
            "map_Kd immersiveengineering:item/revolvers/revolver",
        )
        if new_txt != txt:
            repls[rev_mtl] = new_txt.encode("utf-8")

        # 2. IG display_ballmill.mtl: replace hardcoded local Windows path
        dbm_mtl = "assets/immersivegeology/models/block/multiblock/obj/ballmill/display_ballmill.mtl"
        if dbm_mtl in names:
            txt = zf.read(dbm_mtl).decode("utf-8", "replace")
            new_txt = re.sub(
                r"map_Kd\s+C:/Users/Casper Areskoug/[^\r\n]+",
                "map_Kd immersivegeology:block/multiblock/ballmill/drum",
                txt,
            )
            if new_txt != txt:
                repls[dbm_mtl] = new_txt.encode("utf-8")

        # 3. IT solar_collector & solar_reflector MTLs: fill empty `newmtl none`
        it_mtl_targets = (
            ("assets/immersivetechnology/models/multiblock/metal/solar_collector/solar_collector.mtl", "immersivetechnology:multiblock/metal/solar_collector"),
            ("assets/immersivetechnology/models/multiblock/metal/solar_collector/solar_collector_panel.mtl", "immersivetechnology:multiblock/metal/solar_collector"),
            ("assets/immersivetechnology/models/multiblock/metal/solar_collector/solar_collector_support.mtl", "immersivetechnology:multiblock/metal/solar_collector"),
            ("assets/immersivetechnology/models/multiblock/metal/solar_reflector/solar_reflector.mtl", "immersivetechnology:multiblock/metal/solar_reflector"),
        )
        for mtl_path, tex_id in it_mtl_targets:
            if mtl_path in names:
                txt = zf.read(mtl_path).decode("utf-8", "replace")
                new_txt = re.sub(
                    r"(?m)^(newmtl none(?:\.\d+)?)\r?$(?!\r?\n(?:[^\r\n]*\r?\n)*?map_Kd )",
                    rf"\1\nmap_Kd {tex_id}",
                    txt,
                )
                if new_txt != txt:
                    repls[mtl_path] = new_txt.encode("utf-8")

        # 4. Populate OBJ textures + particle on revolver, ballmill, charging_station,
        #    solar_collector, and solar_reflector (recursing into neoforge:composite children!)
        def populate_node(node: dict) -> tuple[bool, str | None]:
            ch = False
            first_tex: str | None = None
            children = node.get("children")
            if isinstance(children, dict):
                for child in children.values():
                    if isinstance(child, dict):
                        cch, cft = populate_node(child)
                        ch |= cch
                        if cft and not first_tex:
                            first_tex = cft
            loader = node.get("loader")
            if loader in ("neoforge:obj", "immersiveengineering:ie_obj"):
                mdl_ref = node.get("model")
                if isinstance(mdl_ref, str):
                    for mt in parse_obj_mtl_textures(zf, names, mdl_ref, repls):
                        mns, mpath = mt.split(":", 1) if ":" in mt else ("minecraft", mt)
                        if mns == "minecraft" or f"assets/{mns}/textures/{mpath}.png" in names:
                            texs = node.get("textures")
                            if not isinstance(texs, dict):
                                texs = {}
                                node["textures"] = texs
                            if mt not in texs:
                                texs[mt] = mt
                                ch = True
                            if not first_tex:
                                first_tex = mt
            texs = node.get("textures")
            if isinstance(texs, dict):
                if "particle" not in texs and first_tex:
                    texs["particle"] = first_tex
                    ch = True
            elif first_tex and (isinstance(children, dict) or loader in ("neoforge:obj", "immersiveengineering:ie_obj")):
                node["textures"] = {"particle": first_tex}
                ch = True
            return ch, first_tex

        model_targets = (
            "assets/immersiveengineering/models/item/revolver.json",
            "assets/immersiveengineering/models/metal_device/charging_station.json",
            "assets/immersivegeology/models/item/ballmill.json",
            "assets/immersivetechnology/models/item/solar_collector.json",
            "assets/immersivetechnology/models/item/solar_reflector.json",
        )
        for mp in model_targets:
            if mp in names:
                obj = parse_json_bytes(zf.read(mp))
                if isinstance(obj, dict):
                    changed, _ = populate_node(obj)
                    if changed:
                        repls[mp] = dump_json(obj)

    if not repls:
        print(f"[v20-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v20-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def patch_mekanism_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if "assets/mekanism/items/module.json" not in names or "assets/mekanism/items/upgrade.json" not in names:
            raise ValueError(f"Precondition failed: missing mekanism module/upgrade in {jar_path.name}")

        specs = (
            (
                "assets/mekanism/items/module.json",
                "mekanism:module_type",
                "mekanism:module",
                "mekanism:item/module",
                "assets/mekanism/models/item/module_fallback.json",
                "mekanism:item/module_fallback",
                "mekanism:item/module/energy_unit",
            ),
            (
                "assets/mekanism/items/upgrade.json",
                "mekanism:upgrade_type",
                "mekanism:upgrade",
                "mekanism:item/upgrade",
                "assets/mekanism/models/item/upgrade_fallback.json",
                "mekanism:item/upgrade_fallback",
                "mekanism:item/upgrade/speed",
            ),
        )
        for item_def, comp_id, mek_data, base_mdl, fb_path, fb_id, fb_tex in specs:
            target_def = {
                "model": {
                    "type": "minecraft:condition",
                    "property": "minecraft:has_component",
                    "component": comp_id,
                    "on_true": {
                        "type": "mekanism:component_item",
                        "mek_data": mek_data,
                        "model": base_mdl,
                    },
                    "on_false": {
                        "type": "minecraft:model",
                        "model": fb_id,
                    },
                }
            }
            if parse_json_bytes(zf.read(item_def)) != target_def:
                repls[item_def] = dump_json(target_def)

            fb_obj = {
                "parent": "minecraft:item/generated",
                "textures": {"layer0": fb_tex},
            }
            if fb_path not in names:
                adds[fb_path] = dump_json(fb_obj)
            elif parse_json_bytes(zf.read(fb_path)) != fb_obj:
                repls[fb_path] = dump_json(fb_obj)

    if not repls and not adds:
        print(f"[v20-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v20-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} mod, +{len(adds)} add)")
    return True


def patch_ars_nouveau_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        im = "assets/ars_additions/models/item/enchanting_wixie_cauldron.json"
        bm = "assets/ars_additions/models/block/enchanting_wixie_cauldron.json"
        if im not in names or "assets/ars_nouveau/models/block/wixie_cauldron_empty.json" not in names:
            raise ValueError(f"Precondition failed: missing ars_additions/wixie_cauldron in {jar_path.name}")

        target_im = {"parent": "ars_nouveau:block/wixie_cauldron_empty"}
        if parse_json_bytes(zf.read(im)) != target_im:
            repls[im] = dump_json(target_im)

        if bm in names:
            bobj = parse_json_bytes(zf.read(bm))
            if isinstance(bobj, dict) and isinstance(bobj.get("textures"), dict):
                if bobj["textures"].get("all") == "ars_nouveau:blocks/enchanting_apparatus":
                    bobj["textures"]["all"] = "ars_nouveau:block/enchanting_apparatus"
                    repls[bm] = dump_json(bobj)

    if not repls:
        print(f"[v20-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v20-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def patch_deeperdarker(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    pot_path = "assets/deeperdarker/models/item/gloomslate_pot.json"
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if pot_path not in names:
            raise ValueError(f"Precondition failed: missing gloomslate_pot.json in {jar_path.name}")
        cur = parse_json_bytes(zf.read(pot_path))
        if not isinstance(cur, dict):
            raise ValueError(f"Invalid gloomslate_pot.json in {jar_path.name}")
        target: dict[str, object] = {
            "parent": "minecraft:block/block",
            "textures": {
                "body": "deeperdarker:block/gloomslate_bricks",
                "rim": "deeperdarker:block/chiseled_gloomslate",
                "particle": "deeperdarker:block/gloomslate",
            },
            "elements": [
                build_box([1, 0, 1], [15, 14, 15], "body", [1, 1, 15, 15]),
                build_box([5, 14, 5], [11, 16, 11], "rim", [5, 0, 11, 4]),
                build_box([4, 16, 4], [12, 18, 12], "rim", [4, 0, 12, 4]),
            ],
        }
        if isinstance(cur.get("display"), dict):
            target["display"] = cur["display"]
        if cur != target:
            repls[pot_path] = dump_json(target)

    if not repls:
        print(f"[v20-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v20-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} (gloomslate_pot 3D model)")
    return True


def patch_abnormals_suite(jar_path: Path, apply: bool) -> bool:
    adds: dict[str, bytes] = {}
    src_tex = "assets/environmental/textures/entity/chest/cedar/trapped_new.png"
    dst_tex = "assets/environmental/textures/entity/chest/cedar/trapped.png"
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if src_tex not in names:
            raise ValueError(f"Precondition failed: missing {src_tex} in {jar_path.name}")
        if dst_tex not in names:
            adds[dst_tex] = zf.read(src_tex)

    if not adds:
        print(f"[v20-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, additions=adds)
    print(f"[v20-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} (+cedar/trapped.png)")
    return True


def patch_storagedrawers(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    en_path = "assets/storagedrawers/lang/en_us.json"
    it_path = "assets/storagedrawers/lang/it_it.json"
    key = "block.storagedrawers.mat.pale_oak"
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if en_path not in names:
            raise ValueError(f"Precondition failed: missing {en_path} in {jar_path.name}")
        en_obj = parse_json_bytes(zf.read(en_path))
        if not isinstance(en_obj, dict):
            raise ValueError(f"Invalid {en_path} in {jar_path.name}")
        if en_obj.get(key) != "Pale Oak":
            en_obj[key] = "Pale Oak"
            repls[en_path] = dump_json(en_obj)

        if it_path not in names:
            adds[it_path] = dump_json({key: "Quercia pallida"})
        else:
            it_obj = parse_json_bytes(zf.read(it_path))
            if isinstance(it_obj, dict) and it_obj.get(key) != "Quercia pallida":
                it_obj[key] = "Quercia pallida"
                repls[it_path] = dump_json(it_obj)

    if not repls and not adds:
        print(f"[v20-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v20-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} (pale_oak en_us + it_it)")
    return True


DISPATCH: dict[str, Callable[[Path, bool], bool]] = {
    "hexerei-26.4.jar": patch_hexerei,
    "Create-Suite-26.4.jar": patch_create_suite,
    "ImmersiveEngineering-Suite-26.4.jar": patch_ie_suite,
    "Mekanism-Suite-26.4.jar": patch_mekanism_suite,
    "ArsNouveau-Suite-26.4.jar": patch_ars_nouveau_suite,
    "deeperdarker-neoforge-26.4-1.4.1.jar": patch_deeperdarker,
    "Abnormals-Suite-26.4.jar": patch_abnormals_suite,
    "StorageDrawers-neoforge-26.4.0.2.jar": patch_storagedrawers,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft v1.0.20 item model, texture & lang fixes (MC 26.4)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check if any target JAR needs patching (exit 1 if pending)")
    mode.add_argument("--apply", action="store_true", help="Apply patches deterministically in place")
    parser.add_argument("dirs", nargs="+", type=Path, help="Directories containing target JARs")
    args = parser.parse_args(argv)

    found: list[tuple[Path, Callable[[Path, bool], bool]]] = []
    seen_names: set[str] = set()
    for d in args.dirs:
        if not d.is_dir():
            print(f"[v20-assets] ERROR: directory not found: {d}", file=sys.stderr)
            return 2
        for name, fn in DISPATCH.items():
            cand = d / name
            if cand.is_file() and name not in seen_names:
                seen_names.add(name)
                found.append((cand, fn))

    if not found:
        print("[v20-assets] ERROR: no target JARs found in given directories", file=sys.stderr)
        return 2

    any_pending = False
    for jar_path, fn in found:
        try:
            changed = fn(jar_path, apply=args.apply)
            if changed:
                any_pending = True
        except Exception as exc:
            print(f"[v20-assets] ERROR on {jar_path.name}: {exc}", file=sys.stderr)
            return 2

    if args.check and any_pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
