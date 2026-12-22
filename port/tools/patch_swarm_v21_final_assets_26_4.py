#!/usr/bin/env python3
"""Deterministic, idempotent MC 26.4 final asset cleanup (v1.0.21).

Eliminates ALL remaining mod MaterialBaker WARNs (38/38 -> 0; only 4 vanilla
bamboo_fence_side_* remain in MC itself), the final 2 non-internal
model_missingno items (immersiveengineering:revolver, jeg:abstract_gun),
all 3 visible empty models (ars_nouveau:magic_fire, enderio:conduit,
eternal_starlight:tangled_skull), and all 169 non-hidden particle_missingno
items across 15 client+shared JARs (assets/ only — zero .class or data/ edits):

1. ImmersiveEngineering-Suite-26.4.jar (38 MaterialBaker WARNs + revolver + 13 particle_missingno):
   - powerpack.json: removes stale minecraft:entity/shield/base ref & sets particle.
   - revolver: filters ^immersiveengineering$ / ^item/revolvers/ from items.json
     and adds scoped minecraft:single entries into blocks.json so
     RevolverCallbacks.retrieveRevolverTextures(blocksAtlas) resolves all revolver
     skins with 0 duplicate sprites.
   - 8 immersivegeology:dynamic/*.json: binds #coredrill/#pelletizer/#steam_turbine/
     #rotary_kiln/#alternator slots + particle to their existing default multiblock PNGs.
   - 8 immersiveengineering:conf_sides models + 9 catwalk/railing models +
     coresample/potion_bucket/feedthrough/ie_empty/coredrill/well_pipe_cracked_mirrored:
     adds concrete particle textures.
2. jegn-1.8.5+neoforge26.4.jar (jeg:abstract_gun model_missingno + 2 particle_missingno):
   - Switches abstract_gun.json fallback from broken builtin/entity model to
     geckolib:geckolib special renderer and adds particle to abstract_gun & finger_gun.
3. ArsNouveau-Suite-26.4.jar (ars_nouveau:magic_fire empty model + 39 particle_missingno):
   - Replaces empty particle-only magic_fire item model with minecraft:block/cross
     using ars_nouveau:block/fire_0 (+ items/magic_fire.json).
   - Adds particle to all 39 ars_nouveau builtin/entity special base models.
4. eternalstarlight-26.4.jar (eternal_starlight:tangled_skull empty model):
   - Replaces empty template_skull item model with 3D skull cube geometry using
     eternal_starlight grimstone textures.
5. EnderIO-Suite-26.4.jar (enderio:conduit empty model):
   - Wraps items/conduit.json in minecraft:condition (minecraft:has_component
     enderio:conduit) so configured conduits keep enderio:conduit identically
     while bare default stacks render enderio:item/conduit (+ particle).
6. Abnormals-Suite-26.4.jar (32 particle_missingno in 1 file):
   - Adds particle to blueprint:models/item/template_chest.json.
7. Cataclysm-Suite-26.4.jar (20), Mekanism-Suite-26.4.jar (8),
   oritech-2.0.0-exp18.jar (32), easy-villagers-neoforge-1.1.49+26.4.jar (9),
   goety-3.2.3.jar (8), AlexsCaves-Suite-26.4.jar (3),
   malum-26.4-1.8.2.jar (1), IronsSpellbooks-Suite-26.4.jar (1),
   Quark-Suite-26.4.jar (1):
   - Adds concrete particle texture to builtin/entity special base item models
     lacking textures.particle (preserving parent & display untouched).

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

IG_DYNAMIC_TEX: dict[str, tuple[str, str]] = {
    "assets/immersivegeology/models/dynamic/alternator_wheel.json": (
        "alternator",
        "immersivegeology:block/multiblock/alternator/default",
    ),
    "assets/immersivegeology/models/dynamic/coredrill_bit.json": (
        "coredrill",
        "immersivegeology:block/multiblock/coredrill/default",
    ),
    "assets/immersivegeology/models/dynamic/coredrill_engine.json": (
        "coredrill",
        "immersivegeology:block/multiblock/coredrill/default",
    ),
    "assets/immersivegeology/models/dynamic/coredrill_gears.json": (
        "coredrill",
        "immersivegeology:block/multiblock/coredrill/default",
    ),
    "assets/immersivegeology/models/dynamic/coredrill_vagons.json": (
        "coredrill",
        "immersivegeology:block/multiblock/coredrill/default",
    ),
    "assets/immersivegeology/models/dynamic/pelletizer_dish.json": (
        "pelletizer",
        "immersivegeology:block/multiblock/pelletizer/default",
    ),
    "assets/immersivegeology/models/dynamic/rotarykiln_tube.json": (
        "rotary_kiln",
        "immersivegeology:block/multiblock/rotary_kiln/default",
    ),
    "assets/immersivegeology/models/dynamic/steam_turbine_rotor.json": (
        "steam_turbine",
        "immersivegeology:block/multiblock/steam_turbine/default",
    ),
}

IE_PARTICLE_MAP: dict[str, str] = {
    "assets/immersiveengineering/models/block/metal_device/fluid_placer.json": "immersiveengineering:block/metal_device/fluid_placer_side_none",
    "assets/immersiveengineering/models/block/metal_device/capacitor_lv.json": "immersiveengineering:block/metal_device/capacitor_lv_down_none",
    "assets/immersiveengineering/models/block/metal_device/capacitor_mv.json": "immersiveengineering:block/metal_device/capacitor_mv_down_none",
    "assets/immersiveengineering/models/block/metal_device/capacitor_hv.json": "immersiveengineering:block/metal_device/capacitor_hv_down_none",
    "assets/immersiveengineering/models/block/metal_device/capacitor_creative.json": "immersiveengineering:block/metal_device/capacitor_creative_down_none",
    "assets/immersiveengineering/models/metal_device/pump_bottom.json": "immersiveengineering:block/metal_device/fluid_pump_side_none",
    "assets/immersiveengineering/models/metal_devices/barrel.json": "immersiveengineering:block/metal_device/barrel_side",
    "assets/immersiveengineering/models/wooden_devices/barrel.json": "immersiveengineering:block/wooden_device/barrel_side",
    "assets/immersiveengineering/models/block/treated_catwalk_item.json": "immersiveengineering:block/wooden_decoration/scaffolding",
    "assets/immersiveengineering/models/block/alu_catwalk_item.json": "immersiveengineering:block/metal_decoration/alu_scaffolding_standard_side",
    "assets/immersiveengineering/models/block/steel_catwalk_item.json": "immersiveengineering:block/metal_decoration/steel_scaffolding_standard_side",
    "assets/immersiveengineering/models/block/treated_catwalk_stairs_railing_l.json": "immersiveengineering:block/wooden_decoration/scaffolding",
    "assets/immersiveengineering/models/block/treated_catwalk_stairs_railing_r.json": "immersiveengineering:block/wooden_decoration/scaffolding",
    "assets/immersiveengineering/models/block/alu_catwalk_stairs_railing_l.json": "immersiveengineering:block/metal_decoration/alu_scaffolding_standard_side",
    "assets/immersiveengineering/models/block/alu_catwalk_stairs_railing_r.json": "immersiveengineering:block/metal_decoration/alu_scaffolding_standard_side",
    "assets/immersiveengineering/models/block/steel_catwalk_stairs_railing_l.json": "immersiveengineering:block/metal_decoration/steel_scaffolding_standard_side",
    "assets/immersiveengineering/models/block/steel_catwalk_stairs_railing_r.json": "immersiveengineering:block/metal_decoration/steel_scaffolding_standard_side",
    "assets/immersiveengineering/models/item/coresample.json": "minecraft:block/stone",
    "assets/immersiveengineering/models/item/potion_bucket.json": "minecraft:item/bucket",
    "assets/immersiveengineering/models/item/feedthrough.json": "minecraft:block/iron_block",
    "assets/immersiveengineering/models/block/connector/feedthrough.json": "minecraft:block/iron_block",
    "assets/immersiveengineering/models/block/ie_empty.json": "minecraft:block/iron_block",
    "assets/immersivegeology/models/item/coredrill.json": "immersivegeology:block/multiblock/coredrill/default",
    "assets/immersivepetroleum/models/block/well_pipe_cracked_mirrored.json": "immersivepetroleum:block/concrete_cracked",
}

SKULL_DISPLAY = {
    "gui": {
        "rotation": [30, 45, 0],
        "translation": [0, 2.5, 0],
        "scale": [0.95, 0.95, 0.95],
    },
    "ground": {
        "rotation": [0, 0, 0],
        "translation": [0, 3, 0],
        "scale": [0.5, 0.5, 0.5],
    },
    "thirdperson_righthand": {
        "rotation": [45, 45, 0],
        "translation": [0, 3, 0],
        "scale": [0.5, 0.5, 0.5],
    },
    "firstperson_righthand": {
        "rotation": [0, 45, 0],
        "translation": [0, 3, 0],
        "scale": [0.5, 0.5, 0.5],
    },
    "fixed": {
        "rotation": [0, 180, 0],
        "translation": [0, 2, 0],
        "scale": [0.95, 0.95, 0.95],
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
    out_fd, out_name = tempfile.mkstemp(prefix=".v21_assets_", suffix=".jar", dir=str(jar_path.parent))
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


def add_particle_to_builtin_item_models(
    zf: zipfile.ZipFile,
    names: set[str],
    ns: str,
    particle_tex: str,
    repls: dict[str, bytes],
) -> int:
    """Add textures.particle to builtin/entity special base item models under ns."""
    prefix = f"assets/{ns}/models/item/"
    count = 0
    for n in sorted(names):
        if not n.startswith(prefix) or not n.endswith(".json") or n in repls:
            continue
        obj = parse_json_bytes(zf.read(n))
        if not isinstance(obj, dict):
            continue
        parent = obj.get("parent")
        if parent not in ("builtin/entity", "minecraft:builtin/entity"):
            continue
        texs = obj.get("textures")
        if isinstance(texs, dict) and "particle" in texs:
            continue
        if not isinstance(texs, dict):
            obj["textures"] = {"particle": particle_tex}
        else:
            texs["particle"] = particle_tex
        repls[n] = dump_json(obj)
        count += 1
    return count


def patch_ie_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if "assets/immersiveengineering/models/item/powerpack.json" not in names:
            raise ValueError(f"Precondition failed: missing IE powerpack.json in {jar_path.name}")

        # 1. powerpack.json: drop stale shield/base texture & fix particle
        pp = "assets/immersiveengineering/models/item/powerpack.json"
        pobj = parse_json_bytes(zf.read(pp))
        if isinstance(pobj, dict) and isinstance(pobj.get("textures"), dict):
            ch = False
            if "minecraft:entity/shield/base" in pobj["textures"]:
                del pobj["textures"]["minecraft:entity/shield/base"]
                ch = True
            if pobj["textures"].get("particle") == "minecraft:entity/shield/base":
                pobj["textures"]["particle"] = "immersiveengineering:item/powerpack"
                ch = True
            if ch:
                repls[pp] = dump_json(pobj)

        # 2. Revolver textures: filter from items.json & register scoped singles in blocks.json
        rev_pngs = sorted(
            n for n in names
            if n.startswith("assets/immersiveengineering/textures/item/revolvers/") and n.endswith(".png")
        )
        rev_filter = {
            "type": "minecraft:filter",
            "pattern": {"namespace": "^immersiveengineering$", "path": "^item/revolvers/"},
        }
        items_atlas = "assets/minecraft/atlases/items.json"
        if items_atlas in names:
            iobj = parse_json_bytes(zf.read(items_atlas))
            if isinstance(iobj, dict) and isinstance(iobj.get("sources"), list):
                if not any(s == rev_filter for s in iobj["sources"]):
                    iobj["sources"].append(rev_filter)
                    repls[items_atlas] = dump_json(iobj)
        else:
            adds[items_atlas] = dump_json({"sources": [rev_filter]})

        blocks_atlas = "assets/minecraft/atlases/blocks.json"
        if blocks_atlas in names and rev_pngs:
            bobj = parse_json_bytes(zf.read(blocks_atlas))
            if isinstance(bobj, dict) and isinstance(bobj.get("sources"), list):
                existing_res = {
                    s.get("resource")
                    for s in bobj["sources"]
                    if isinstance(s, dict) and s.get("type") in ("single", "minecraft:single") and "sprite" not in s
                }
                b_ch = False
                for png in rev_pngs:
                    rel = png.removeprefix("assets/immersiveengineering/textures/").removesuffix(".png")
                    res_id = f"immersiveengineering:{rel}"
                    if res_id not in existing_res:
                        bobj["sources"].append({"type": "minecraft:single", "resource": res_id})
                        existing_res.add(res_id)
                        b_ch = True
                if b_ch:
                    repls[blocks_atlas] = dump_json(bobj)

        # 3. 8 immersivegeology:dynamic/*.json unresolved #slot + particle
        for dp, (slot, tex_id) in IG_DYNAMIC_TEX.items():
            if dp not in names:
                continue
            dobj = parse_json_bytes(zf.read(dp))
            if not isinstance(dobj, dict):
                continue
            texs = dobj.get("textures")
            if not isinstance(texs, dict):
                texs = {}
                dobj["textures"] = texs
            ch = False
            if texs.get(slot) != tex_id:
                texs[slot] = tex_id
                ch = True
            if "particle" not in texs:
                texs["particle"] = tex_id
                ch = True
            if ch:
                repls[dp] = dump_json(dobj)

        # 4. Remaining IE/IG/IP missing particle textures (24 models -> 29 MaterialBaker WARNs + 12 items)
        for mp, ptex in IE_PARTICLE_MAP.items():
            if mp not in names:
                continue
            # Ensure target texture exists if it's in IE/IG/IP namespace
            mns, mrel = ptex.split(":", 1)
            if mns != "minecraft" and f"assets/{mns}/textures/{mrel}.png" not in names:
                ptex = "minecraft:block/iron_block"
            mobj = parse_json_bytes(zf.read(mp))
            if not isinstance(mobj, dict):
                continue
            texs = mobj.get("textures")
            if not isinstance(texs, dict):
                mobj["textures"] = {"particle": ptex}
                repls[mp] = dump_json(mobj)
            elif "particle" not in texs:
                texs["particle"] = ptex
                repls[mp] = dump_json(mobj)

    if not repls and not adds:
        print(f"[v21-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v21-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} mod, +{len(adds)} add)")
    return True


def patch_jegn(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        ag_item = "assets/jeg/items/abstract_gun.json"
        if ag_item not in names:
            raise ValueError(f"Precondition failed: missing {ag_item} in {jar_path.name}")

        obj = parse_json_bytes(zf.read(ag_item))
        if isinstance(obj, dict) and isinstance(obj.get("model"), dict):
            want_fb = {
                "type": "minecraft:special",
                "base": "jeg:item/abstract_gun",
                "model": {"type": "geckolib:geckolib"},
            }
            if obj["model"].get("fallback") != want_fb:
                obj["model"]["fallback"] = want_fb
                repls[ag_item] = dump_json(obj)

        for mp in ("assets/jeg/models/item/abstract_gun.json", "assets/jeg/models/item/finger_gun.json"):
            if mp in names:
                mobj = parse_json_bytes(zf.read(mp))
                if isinstance(mobj, dict):
                    texs = mobj.get("textures")
                    if not isinstance(texs, dict):
                        mobj["textures"] = {"particle": "minecraft:block/iron_block"}
                        repls[mp] = dump_json(mobj)
                    elif "particle" not in texs:
                        texs["particle"] = "minecraft:block/iron_block"
                        repls[mp] = dump_json(mobj)

    if not repls:
        print(f"[v21-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v21-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def patch_ars_nouveau_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        mf_model = "assets/ars_nouveau/models/item/magic_fire.json"
        if mf_model not in names:
            raise ValueError(f"Precondition failed: missing {mf_model} in {jar_path.name}")

        # 1. ars_nouveau:magic_fire visible empty model -> cross with ars_nouveau:block/fire_0
        want_mf = {
            "parent": "minecraft:block/cross",
            "textures": {
                "cross": "ars_nouveau:block/fire_0",
                "particle": "ars_nouveau:block/fire_0",
            },
        }
        if parse_json_bytes(zf.read(mf_model)) != want_mf:
            repls[mf_model] = dump_json(want_mf)

        mf_item = "assets/ars_nouveau/items/magic_fire.json"
        want_mfi = {"model": {"type": "minecraft:model", "model": "ars_nouveau:item/magic_fire"}}
        if mf_item not in names:
            adds[mf_item] = dump_json(want_mfi)
        elif parse_json_bytes(zf.read(mf_item)) != want_mfi:
            repls[mf_item] = dump_json(want_mfi)

        # 2. All 39 ars_nouveau builtin/entity special base models missing particle
        add_particle_to_builtin_item_models(zf, names, "ars_nouveau", "ars_nouveau:block/sourcestone", repls)

    if not repls and not adds:
        print(f"[v21-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v21-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} mod, +{len(adds)} add)")
    return True


def patch_eternalstarlight(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    skull_path = "assets/eternal_starlight/models/item/tangled_skull.json"
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if skull_path not in names:
            raise ValueError(f"Precondition failed: missing {skull_path} in {jar_path.name}")
        want_skull = {
            "parent": "minecraft:block/block",
            "textures": {
                "face": "eternal_starlight:block/chiseled_grimstone",
                "side": "eternal_starlight:block/grimstone",
                "particle": "eternal_starlight:block/grimstone",
            },
            "elements": [
                {
                    "from": [4, 0, 4],
                    "to": [12, 8, 12],
                    "faces": {
                        "north": {"uv": [0, 0, 16, 16], "texture": "#face"},
                        "east": {"uv": [0, 0, 16, 16], "texture": "#side"},
                        "south": {"uv": [0, 0, 16, 16], "texture": "#side"},
                        "west": {"uv": [0, 0, 16, 16], "texture": "#side"},
                        "up": {"uv": [0, 0, 16, 16], "texture": "#side"},
                        "down": {"uv": [0, 0, 16, 16], "texture": "#side"},
                    },
                }
            ],
            "display": SKULL_DISPLAY,
        }
        if parse_json_bytes(zf.read(skull_path)) != want_skull:
            repls[skull_path] = dump_json(want_skull)

    if not repls:
        print(f"[v21-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v21-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} (tangled_skull 3D model)")
    return True


def patch_enderio_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        ci = "assets/enderio/items/conduit.json"
        cm = "assets/enderio/models/item/conduit.json"
        if ci not in names or cm not in names:
            raise ValueError(f"Precondition failed: missing enderio conduit files in {jar_path.name}")

        want_ci = {
            "model": {
                "type": "minecraft:condition",
                "property": "minecraft:has_component",
                "component": "enderio:conduit",
                "on_true": {"type": "enderio:conduit"},
                "on_false": {"type": "minecraft:model", "model": "enderio:item/conduit"},
            }
        }
        if parse_json_bytes(zf.read(ci)) != want_ci:
            repls[ci] = dump_json(want_ci)

        cm_obj = parse_json_bytes(zf.read(cm))
        if isinstance(cm_obj, dict) and isinstance(cm_obj.get("textures"), dict):
            if "particle" not in cm_obj["textures"]:
                cm_obj["textures"]["particle"] = "enderio:block/conduit/energy"
                repls[cm] = dump_json(cm_obj)

    if not repls:
        print(f"[v21-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v21-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def patch_abnormals_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    tc = "assets/blueprint/models/item/template_chest.json"
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if tc not in names:
            raise ValueError(f"Precondition failed: missing {tc} in {jar_path.name}")
        obj = parse_json_bytes(zf.read(tc))
        if isinstance(obj, dict):
            texs = obj.get("textures")
            if not isinstance(texs, dict):
                obj["textures"] = {"particle": "minecraft:block/oak_planks"}
                repls[tc] = dump_json(obj)
            elif "particle" not in texs:
                texs["particle"] = "minecraft:block/oak_planks"
                repls[tc] = dump_json(obj)

    if not repls:
        print(f"[v21-assets] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v21-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} (blueprint template_chest particle)")
    return True


def make_builtin_particle_patcher(ns: str, anchor: str, particle_tex: str) -> Callable[[Path, bool], bool]:
    def _patch(jar_path: Path, apply: bool) -> bool:
        repls: dict[str, bytes] = {}
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            if anchor not in names:
                raise ValueError(f"Precondition failed: missing {anchor} in {jar_path.name}")
            add_particle_to_builtin_item_models(zf, names, ns, particle_tex, repls)
        if not repls:
            print(f"[v21-assets] {jar_path.name}: OK")
            return False
        if apply:
            rewrite_jar(jar_path, repls)
        print(f"[v21-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} particle fixes)")
        return True
    return _patch


DISPATCH: dict[str, Callable[[Path, bool], bool]] = {
    "ImmersiveEngineering-Suite-26.4.jar": patch_ie_suite,
    "jegn-1.8.5+neoforge26.4.jar": patch_jegn,
    "ArsNouveau-Suite-26.4.jar": patch_ars_nouveau_suite,
    "eternalstarlight-26.4.jar": patch_eternalstarlight,
    "EnderIO-Suite-26.4.jar": patch_enderio_suite,
    "Abnormals-Suite-26.4.jar": patch_abnormals_suite,
    "Cataclysm-Suite-26.4.jar": make_builtin_particle_patcher(
        "cataclysm", "assets/cataclysm/models/item/ancient_spear.json", "minecraft:block/obsidian"
    ),
    "Mekanism-Suite-26.4.jar": make_builtin_particle_patcher(
        "mekanism_extras", "assets/mekanism_extras/models/item/absolute_energy_cube.json", "minecraft:block/iron_block"
    ),
    "oritech-2.0.0-exp18.jar": make_builtin_particle_patcher(
        "oritech", "assets/oritech/models/item/assembler.json", "minecraft:block/iron_block"
    ),
    "easy-villagers-neoforge-1.1.49+26.4.jar": make_builtin_particle_patcher(
        "easy_villagers", "assets/easy_villagers/models/item/trader.json", "minecraft:block/glass"
    ),
    "goety-3.2.3.jar": make_builtin_particle_patcher(
        "goety", "assets/goety/models/item/black_crystal.json", "minecraft:block/obsidian"
    ),
    "AlexsCaves-Suite-26.4.jar": make_builtin_particle_patcher(
        "alexscaves", "assets/alexscaves/models/item/raygun.json", "minecraft:block/iron_block"
    ),
    "malum-26.4-1.8.2.jar": make_builtin_particle_patcher(
        "malum", "assets/malum/models/item/geas.json", "minecraft:block/obsidian"
    ),
    "IronsSpellbooks-Suite-26.4.jar": make_builtin_particle_patcher(
        "cataclysm_spellbooks", "assets/cataclysm_spellbooks/models/item/spirit_sunderer.json", "minecraft:block/obsidian"
    ),
    "Quark-Suite-26.4.jar": make_builtin_particle_patcher(
        "quark", "assets/quark/models/item/tiny_potato.json", "minecraft:item/potato"
    ),
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft v1.0.21 final MaterialBaker/empty/particle asset fixes (MC 26.4)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check if any target JAR needs patching (exit 1 if pending)")
    mode.add_argument("--apply", action="store_true", help="Apply patches deterministically in place")
    parser.add_argument("dirs", nargs="+", type=Path, help="Directories containing target JARs")
    args = parser.parse_args(argv)

    found: list[tuple[Path, Callable[[Path, bool], bool]]] = []
    seen_names: set[str] = set()
    for d in args.dirs:
        if not d.is_dir():
            print(f"[v21-assets] ERROR: directory not found: {d}", file=sys.stderr)
            return 2
        for name, fn in DISPATCH.items():
            cand = d / name
            if cand.is_file() and name not in seen_names:
                seen_names.add(name)
                found.append((cand, fn))

    if not found:
        print("[v21-assets] ERROR: no target JARs found in given directories", file=sys.stderr)
        return 2

    any_pending = False
    for jar_path, fn in found:
        try:
            changed = fn(jar_path, apply=args.apply)
            if changed:
                any_pending = True
        except Exception as exc:
            print(f"[v21-assets] ERROR on {jar_path.name}: {exc}", file=sys.stderr)
            return 2

    if args.check and any_pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
