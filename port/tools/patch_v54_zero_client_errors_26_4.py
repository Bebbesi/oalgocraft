#!/usr/bin/env python3
"""Deterministic, idempotent client-error / mipmap / missing-model patcher (5 mod JARs, MC 26.4 / Java 25).

Fixes all v1.0.54 Track 2 client errors, mipmap drops, missing model/texture WARNs,
and JDTE empty-ingredients recipe WARNs across 5 mod suite JARs:

  1. AntiqueAtlas-Suite-26.4.jar
     - Registers missing biome tile mappings in `assets/<ns>/atlas/tiles/<biome>.json`
       for all 4 unmapped biomes:
         * `latexcraft:containment_citadel_grounds` -> `antiqueatlas:ruined_portal`
         * `latexcraft:latex_basin`                 -> `antiqueatlas:swamp_water`
         * `latexcraft:rubber_wastes`               -> `antiqueatlas:soul_sand_valley`
         * `nuclearcraftneohaul:nuclear_wasteland`  -> `antiqueatlas:mesa`
       Eliminates all 4 Antique Atlas ERRORs.

  2. Mekanism-Suite-26.4.jar
     - Fixes `assets/mekmm/models/block/factory/centrifuging/base.json`:
       `"parent": "block_block"` -> `"minecraft:block/block"` (eliminates missing
       model `minecraft:block_block` WARN) and ensures `"particle"` texture ref.
     - Fixes `assets/mekanism_water_provider/models/block/water_provider.json`:
       `"parent": "block/cube_all"` -> `"minecraft:block/block"` (eliminates
       unresolved `#all` texture WARN on both `block/water_provider` and
       `item/water_provider`).
     - Resizes all 46 non-mip4 `assets/remotedesk/textures/block/*.png` sprites
       (including `remotebookleaveron0.png` 566x483, `remotebookleaver.png` 694x597,
       `doff`/`dlsoff*` 617x617, `aoff`/`tlsoff*` 364x364 -> 256x256 LANCZOS, and
       4x `remote_antenna_led_*.png` 6x6 -> 48x48 exact 8x NEAREST) so every
       `remotedesk` block sprite has mipmap alignment >= 16 (miplevel 4), eliminating
       the `blocks.png` miplevel drop to 0.

  3. JustDireThings-Suite-26.4.jar
     - Fixes `assets/justdirethings/textures/item/creaturecatcher_top_animation.png.mcmeta`
       and `creaturecatcher_side_animation.png.mcmeta`: appends unused transition
       frame `8` (from the 16x144 9-frame sprite strip) to `animation.frames`,
       eliminating both `Unused frames: [8]` WARNs.
     - Patches `com/jdte/common/recipes/AEExtractionSmithingRecipe.class` via OW2 ASM 9.x
       (`ClassWriter(cr, COMPUTE_MAXS)` ONLY) to add `public boolean isSpecial() { return true; }`.
       The recipe intentionally returns `PlacementInfo.NOT_PLACEABLE`, so marking it
       special stops `RecipeManager.finalizeRecipeLoading` from logging
       `Recipe jdte:ae_extraction_upgrade_apply can't be placed due to empty ingredients
       and will be ignored` (3x WARN) and allows smithing property sets to register it.

  4. ImmersiveEngineering-Suite-26.4.jar
     - Adds missing top-level `"textures": {"particle": ...}` (matching each
       non-mirrored `*_split.json` sibling) to the 3 `immersivecooking` mirrored
       split multiblock models:
         * `cookpot_mirrored_split.json`
         * `food_fermenter_mirrored_split.json`
         * `slicer_mirrored_split.json`

  5. TaCZ-Suite-26.4.jar
     - Adds `"textures": {"particle": "minecraft:block/stone"}` (matching `tacz`'s
       own `builtin/entity` item models) to all 5 `builtin/entity` item models
       missing a `particle` texture ref:
         * `assets/lrtactical/models/item/consumable.json`
         * `assets/lrtactical/models/item/flash_shield.json`
         * `assets/lrtactical/models/item/throwable.json`
         * `assets/tacz_tactical_breaching/models/item/flashbang_grenade.json`
         * `assets/tacz_tactical_breaching/models/item/frag_grenade.json`

Invariants enforced:
  - OW2 ASM `ClassReader(..., 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY
    (never `COMPUTE_FRAMES` or `EXPAND_FRAMES`), `CheckClassAdapter`, `BasicVerifier`,
    `major <= 69`, and binary duplicate `(name, desc)` member check.
  - Preserves `ZIP_STORED` on nested JARs (`META-INF/jarjar/*.jar`, `META-INF/jars/*.jar`)
    and directories; strips `.SF/.RSA/.DSA/.EC` signature entries; atomic replace
    with ZIP integrity verification.

Usage:
  python port/tools/patch_v54_zero_client_errors_26_4.py --check <jar_or_mods_dir> [--asm-dir <path>]
  python port/tools/patch_v54_zero_client_errors_26_4.py --apply <jar_or_mods_dir> [--asm-dir <path>]
Exit code: 0 up-to-date or patched, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import io
import json
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JARS = (
    "AntiqueAtlas-Suite-26.4.jar",
    "ImmersiveEngineering-Suite-26.4.jar",
    "JustDireThings-Suite-26.4.jar",
    "Mekanism-Suite-26.4.jar",
    "TaCZ-Suite-26.4.jar",
)

ANTIQUE_ATLAS_BIOME_TILES: dict[str, str] = {
    "latexcraft:containment_citadel_grounds": "ruined_portal",
    "latexcraft:latex_basin": "swamp_water",
    "latexcraft:rubber_wastes": "soul_sand_valley",
    "nuclearcraftneohaul:nuclear_wasteland": "mesa",
}

IMMERSIVECOOKING_MIRRORED_PARTICLES: dict[str, str] = {
    "assets/immersivecooking/models/block/multiblock/cookpot_mirrored_split.json":
        "immersivecooking:block/multiblock/cookpot",
    "assets/immersivecooking/models/block/multiblock/food_fermenter_mirrored_split.json":
        "immersivecooking:block/multiblock/multiblock_base",
    "assets/immersivecooking/models/block/multiblock/slicer_mirrored_split.json":
        "immersivecooking:block/multiblock/slicer",
}

TACZ_BUILTIN_ENTITY_PARTICLE_MODELS: tuple[str, ...] = (
    "assets/lrtactical/models/item/consumable.json",
    "assets/lrtactical/models/item/flash_shield.json",
    "assets/lrtactical/models/item/throwable.json",
    "assets/tacz_tactical_breaching/models/item/flashbang_grenade.json",
    "assets/tacz_tactical_breaching/models/item/frag_grenade.json",
)

CREATURECATCHER_ANIMATIONS: tuple[str, ...] = (
    "assets/justdirethings/textures/item/creaturecatcher_top_animation.png",
    "assets/justdirethings/textures/item/creaturecatcher_side_animation.png",
)

JDTE_SMITHING_CLASS = "com/jdte/common/recipes/AEExtractionSmithingRecipe.class"
MEKMM_CENTRIFUGING_BASE = "assets/mekmm/models/block/factory/centrifuging/base.json"
WATER_PROVIDER_BLOCK_MODEL = "assets/mekanism_water_provider/models/block/water_provider.json"
REMOTEDESK_BLOCK_TEX_PREFIX = "assets/remotedesk/textures/block/"
NEW_ENTRY_DATE = (2026, 1, 1, 0, 0, 0)

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class PatchJdteAeExtractionSpecial {
    private static final String TARGET_INTERNAL = "com/jdte/common/recipes/AEExtractionSmithingRecipe";

    private static boolean hasSpecialTrue(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if ("isSpecial".equals(m.name) && "()Z".equals(m.desc)) {
                List<Integer> ops = new ArrayList<>();
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() >= 0) {
                        ops.add(n.getOpcode());
                    }
                }
                return ops.size() == 2 && ops.get(0) == Opcodes.ICONST_1 && ops.get(1) == Opcodes.IRETURN;
            }
        }
        return false;
    }

    private static void verifyBytes(byte[] data) throws Exception {
        ClassReader vr = new ClassReader(data);
        int major = ((data[6] & 0xFF) << 8) | (data[7] & 0xFF);
        if (major > Opcodes.V25) {
            throw new IllegalStateException("Class major version > 69: " + major);
        }
        ClassNode cn = new ClassNode();
        vr.accept(new CheckClassAdapter(cn, false), 0);
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String key = m.name + m.desc;
            if (!seenMethods.add(key)) {
                throw new IllegalStateException("Duplicate method: " + key);
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(cn.name, m);
        }
        Set<String> seenFields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String key = f.name + ":" + f.desc;
            if (!seenFields.add(key)) {
                throw new IllegalStateException("Duplicate field: " + key);
            }
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchJdteAeExtractionSpecial <check|apply> <in.class> [out.class]");
            System.exit(2);
        }
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!TARGET_INTERNAL.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class name: " + cn.name);
        }

        if (hasSpecialTrue(cn)) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if ("check".equals(mode)) {
            System.out.println("PENDING");
            System.exit(1);
        }
        if (!"apply".equals(mode) || args.length < 3) {
            System.err.println("apply requires <out.class>");
            System.exit(2);
        }

        for (MethodNode m : cn.methods) {
            if ("isSpecial".equals(m.name) && "()Z".equals(m.desc)) {
                throw new IllegalStateException("Existing non-standard isSpecial()Z method found");
            }
        }

        MethodNode isSpecial = new MethodNode(Opcodes.ACC_PUBLIC, "isSpecial", "()Z", null, null);
        isSpecial.instructions.add(new InsnNode(Opcodes.ICONST_1));
        isSpecial.instructions.add(new InsnNode(Opcodes.IRETURN));
        isSpecial.maxStack = 1;
        isSpecial.maxLocals = 1;
        cn.methods.add(isSpecial);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyBytes(outBytes);
        Files.write(Paths.get(args[2]), outBytes);
        System.out.println("PATCHED");
    }
}
"""


def dump_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def png_dims(data: bytes) -> tuple[int, int] | None:
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    return None


def encode_png_deterministic(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True, compress_level=9)
    return buf.getvalue()


def _should_store(name: str, orig_compress_type: int) -> bool:
    if name.endswith("/"):
        return True
    if name.startswith(("META-INF/jarjar/", "META-INF/jars/")) and name.endswith(".jar"):
        return True
    return orig_compress_type == zipfile.ZIP_STORED


def rewrite_jar_with_adds(
    jar_path: Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    if zi.filename in seen:
                        raise RuntimeError(f"Duplicate ZIP entry in source {jar_path.name}: {zi.filename}")
                    seen.add(zi.filename)
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                    out_zi.external_attr = zi.external_attr
                    out_zi.create_system = zi.create_system
                    out_zi.comment = zi.comment
                    out_zi.compress_type = (
                        zipfile.ZIP_STORED
                        if _should_store(zi.filename, zi.compress_type)
                        else zipfile.ZIP_DEFLATED
                    )
                    write_zip_entry(zout, out_zi, data)
                for add_name in sorted(additions):
                    if add_name in seen:
                        raise RuntimeError(f"Addition collides with existing entry: {add_name}")
                    seen.add(add_name)
                    out_zi = zipfile.ZipInfo(add_name, date_time=NEW_ENTRY_DATE)
                    out_zi.external_attr = 0o644 << 16
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, out_zi, additions[add_name])
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in rewritten JAR {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def patch_antique_atlas(jar_path: Path, apply: bool) -> bool:
    adds: dict[str, bytes] = {}
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for biome_id, tset in sorted(ANTIQUE_ATLAS_BIOME_TILES.items()):
            tset_entry = f"assets/antiqueatlas/atlas/texture_sets/{tset}.json"
            if tset_entry not in names:
                raise RuntimeError(f"{jar_path.name}: missing texture_set {tset_entry}")
            ns, bpath = biome_id.split(":", 1)
            entry = f"assets/{ns}/atlas/tiles/{bpath}.json"
            payload = dump_json({"version": 1, "texture_set": f"antiqueatlas:{tset}"})
            if entry not in names:
                adds[entry] = payload
            elif zf.read(entry) != payload:
                repls[entry] = payload
    if not adds and not repls:
        print(f"[v54-clean] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar_with_adds(jar_path, repls, adds)
    print(
        f"[v54-clean] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} "
        f"(+{len(adds)} biome tiles, {len(repls)} updated)"
    )
    return True


def patch_mekanism_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    resized_led = 0
    resized_oversize = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        if MEKMM_CENTRIFUGING_BASE in names:
            obj = json.loads(zf.read(MEKMM_CENTRIFUGING_BASE).decode("utf-8-sig"))
            changed = False
            if obj.get("parent") == "block_block":
                obj["parent"] = "minecraft:block/block"
                changed = True
            texs = obj.get("textures")
            if isinstance(texs, dict) and "particle" not in texs:
                texs["particle"] = texs.get("0", "mekanism:block/factory/factory_front_back")
                changed = True
            if changed:
                repls[MEKMM_CENTRIFUGING_BASE] = dump_json(obj)
        else:
            raise RuntimeError(f"{jar_path.name}: missing {MEKMM_CENTRIFUGING_BASE}")

        if WATER_PROVIDER_BLOCK_MODEL in names:
            obj = json.loads(zf.read(WATER_PROVIDER_BLOCK_MODEL).decode("utf-8-sig"))
            if obj.get("parent") in ("block/cube_all", "minecraft:block/cube_all"):
                obj["parent"] = "minecraft:block/block"
                repls[WATER_PROVIDER_BLOCK_MODEL] = dump_json(obj)
        else:
            raise RuntimeError(f"{jar_path.name}: missing {WATER_PROVIDER_BLOCK_MODEL}")

        for entry in sorted(names):
            if not entry.startswith(REMOTEDESK_BLOCK_TEX_PREFIX) or not entry.endswith(".png"):
                continue
            raw = zf.read(entry)
            dims = png_dims(raw)
            if dims is None:
                continue
            w, h = dims
            if (w % 16) == 0 and (h % 16) == 0:
                continue
            if w == 6 and h == 6:
                resized_led += 1
                if apply:
                    im = Image.open(io.BytesIO(raw)).convert("RGBA")
                    out = im.resize((48, 48), resample=Image.Resampling.NEAREST)
                    repls[entry] = encode_png_deterministic(out)
                else:
                    repls[entry] = b""
            else:
                resized_oversize += 1
                if apply:
                    im = Image.open(io.BytesIO(raw)).convert("RGBA")
                    out = im.resize((256, 256), resample=Image.Resampling.LANCZOS)
                    repls[entry] = encode_png_deterministic(out)
                else:
                    repls[entry] = b""

    if not repls:
        print(f"[v54-clean] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar_with_adds(jar_path, repls, {})
    print(
        f"[v54-clean] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} "
        f"({len(repls)} entries: models={len(repls) - resized_led - resized_oversize}, "
        f"remotedesk_6x6->48={resized_led}, remotedesk_nonpot->256={resized_oversize})"
    )
    return True


def _run_jdte_asm(raw_class: bytes, apply: bool, asm_dir: str | None) -> tuple[bool, bytes | None]:
    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="v54_jdte_asm_") as td:
        tdir = Path(td)
        src = tdir / "PatchJdteAeExtractionSpecial.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        comp = subprocess.run(
            [javac_exe, "-cp", asm_cp, "-d", str(tdir), str(src)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}")
        in_cls = tdir / "in.class"
        out_cls = tdir / "out.class"
        in_cls.write_bytes(raw_class)
        cp = f"{tdir}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
        cmd = [java_exe, "-cp", cp, "PatchJdteAeExtractionSpecial", "apply" if apply else "check", str(in_cls)]
        if apply:
            cmd.append(str(out_cls))
        run = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        out_text = run.stdout.strip()
        if run.returncode == 0:
            if "ALREADY_PATCHED" in out_text:
                return False, None
            if apply and out_cls.is_file():
                return True, out_cls.read_bytes()
            raise RuntimeError(f"Unexpected ASM helper output: {out_text}")
        if not apply and run.returncode == 1 and "PENDING" in out_text:
            return True, None
        raise RuntimeError(f"ASM helper failed (rc={run.returncode}):\n{out_text}")


def patch_justdirethings_suite(jar_path: Path, apply: bool, asm_dir: str | None) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for png_entry in CREATURECATCHER_ANIMATIONS:
            mcmeta_entry = png_entry + ".mcmeta"
            if png_entry not in names or mcmeta_entry not in names:
                raise RuntimeError(f"{jar_path.name}: missing {png_entry} or {mcmeta_entry}")
            dims = png_dims(zf.read(png_entry))
            if dims is None or dims[0] <= 0 or (dims[1] % dims[0]) != 0:
                raise RuntimeError(f"{jar_path.name}: unexpected sprite dimensions for {png_entry}: {dims}")
            n_frames = dims[1] // dims[0]
            mc = json.loads(zf.read(mcmeta_entry).decode("utf-8-sig"))
            anim = mc.get("animation")
            if not isinstance(anim, dict) or not isinstance(anim.get("frames"), list):
                raise RuntimeError(f"{jar_path.name}: unexpected mcmeta structure in {mcmeta_entry}")
            used_indices: set[int] = set()
            for item in anim["frames"]:
                if isinstance(item, int):
                    used_indices.add(item)
                elif isinstance(item, dict) and isinstance(item.get("index"), int):
                    used_indices.add(item["index"])
            missing_indices = [idx for idx in range(n_frames) if idx not in used_indices]
            if missing_indices:
                anim["frames"].extend(missing_indices)
                repls[mcmeta_entry] = dump_json(mc)

        if JDTE_SMITHING_CLASS not in names:
            raise RuntimeError(f"{jar_path.name}: missing {JDTE_SMITHING_CLASS}")
        raw_cls = zf.read(JDTE_SMITHING_CLASS)

    cls_changed, new_cls = _run_jdte_asm(raw_cls, apply=apply, asm_dir=asm_dir)
    if cls_changed:
        repls[JDTE_SMITHING_CLASS] = new_cls if apply and new_cls is not None else b""

    if not repls:
        print(f"[v54-clean] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar_with_adds(jar_path, repls, {})
    print(
        f"[v54-clean] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} "
        f"(mcmeta={sum(1 for k in repls if k.endswith('.mcmeta'))}, "
        f"asm_isSpecial={1 if cls_changed else 0})"
    )
    return True


def patch_immersiveengineering_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry, particle_tex in sorted(IMMERSIVECOOKING_MIRRORED_PARTICLES.items()):
            if entry not in names:
                raise RuntimeError(f"{jar_path.name}: missing {entry}")
            ns, rel = particle_tex.split(":", 1)
            tex_png = f"assets/{ns}/textures/{rel}.png"
            if tex_png not in names:
                raise RuntimeError(f"{jar_path.name}: missing particle texture {tex_png}")
            obj = json.loads(zf.read(entry).decode("utf-8-sig"))
            texs = obj.get("textures")
            if not isinstance(texs, dict) or texs.get("particle") != particle_tex:
                if not isinstance(texs, dict):
                    texs = {}
                    obj["textures"] = texs
                texs["particle"] = particle_tex
                repls[entry] = dump_json(obj)
    if not repls:
        print(f"[v54-clean] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar_with_adds(jar_path, repls, {})
    print(
        f"[v54-clean] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} "
        f"({len(repls)} mirrored multiblock particle refs)"
    )
    return True


def patch_tacz_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in TACZ_BUILTIN_ENTITY_PARTICLE_MODELS:
            if entry not in names:
                raise RuntimeError(f"{jar_path.name}: missing {entry}")
            obj = json.loads(zf.read(entry).decode("utf-8-sig"))
            texs = obj.get("textures")
            if not isinstance(texs, dict) or not texs.get("particle"):
                if not isinstance(texs, dict):
                    texs = {}
                    obj["textures"] = texs
                texs["particle"] = "minecraft:block/stone"
                repls[entry] = dump_json(obj)
    if not repls:
        print(f"[v54-clean] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar_with_adds(jar_path, repls, {})
    print(
        f"[v54-clean] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} "
        f"({len(repls)} builtin/entity particle refs)"
    )
    return True


def dispatch_jar(jar_path: Path, apply: bool, asm_dir: str | None) -> bool:
    name = jar_path.name
    if name == "AntiqueAtlas-Suite-26.4.jar":
        return patch_antique_atlas(jar_path, apply=apply)
    if name == "Mekanism-Suite-26.4.jar":
        return patch_mekanism_suite(jar_path, apply=apply)
    if name == "JustDireThings-Suite-26.4.jar":
        return patch_justdirethings_suite(jar_path, apply=apply, asm_dir=asm_dir)
    if name == "ImmersiveEngineering-Suite-26.4.jar":
        return patch_immersiveengineering_suite(jar_path, apply=apply)
    if name == "TaCZ-Suite-26.4.jar":
        return patch_tacz_suite(jar_path, apply=apply)
    raise RuntimeError(f"Unsupported JAR for v54 zero-client-errors patcher: {name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check if patches are already applied (no writes)")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently")
    parser.add_argument("target", type=Path, help="Single target JAR or mods directory containing target JARs")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args()

    target = args.target.resolve()
    if target.is_file():
        jars = [target]
    elif target.is_dir():
        jars = [target / name for name in TARGET_JARS if (target / name).is_file()]
        if not jars:
            print(f"[v54-clean] ERROR: none of {TARGET_JARS} found in {target}", file=sys.stderr)
            return 2
    else:
        print(f"[v54-clean] ERROR: target not found: {target}", file=sys.stderr)
        return 2

    any_pending = False
    try:
        for jp in jars:
            if dispatch_jar(jp, apply=args.apply, asm_dir=args.asm_dir):
                any_pending = True
    except Exception as exc:
        print(f"[v54-clean] ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check:
        return 1 if any_pending else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
