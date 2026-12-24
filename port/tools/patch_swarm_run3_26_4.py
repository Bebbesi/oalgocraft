#!/usr/bin/env python3
"""Swarm Run 3 (MC 26.4) Create / TCon / CDG / FarmingForBlockheads patcher & verifier.

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves ZipEntry STORED + CRC32 + size on nested .jar entries and cleans up temp files.

Target jars (4):
1. farmingforblockheads-neoforge-26.4-26.4.0.1.jar (sole CreateWorldScreen blocker):
   - ASM on `net/blay09/mods/farmingforblockheads/loot/ShipmentValueNumberProvider`:
     adds no-op `public void validate(ValidationContext) { return; }`, matching sibling
     `ShipmentContainsCondition` and `ShipmentValueCondition` (both already no-op).
     `farmingforblockheads:gameplay/shipping_bin` declares `"type": "minecraft:generic"`
     while `ShippingBinBlockEntity` supplies unregistered `SHIPPING_BIN_CONTEXT` at
     runtime, so `VanillaRegistries.validateLootData` failed on `SHIPMENT_VALUE`.
     Preserves `getRequiredParams()` and runtime `SHIPPING_BIN_CONTEXT` behavior.
2. TinkersConstruct-26.4-3.12.1-port.11.jar (140 WARNs: 70 Multiple atlases + 70 particle):
   - Migrates all 70 `assets/tconstruct/items/<stem>.json` (matching the legacy
     `tconstruct:fluid_container` + `neoforge:item/bucket_drip` models) to NeoForge 26.4's
     multi-atlas-safe `neoforge:fluid_container` (`DynamicFluidContainerModel`),
     preserving `flip_gas` (`true` for `ichor_bucket` and `molten_cinderslime_bucket`).
   - Removes the 70 obsolete legacy `assets/tconstruct/models/item/<stem>.json` files.
     Leaves `potion_bucket.json`, `copper_can.json`, and `FluidContainerModel.class` intact.
3. create-26.4-6.0.11.jar (2 Multiple atlases WARNs):
   - `assets/create/models/item/extendo_grip/item.json`: points slot `"4"` from
     `create:item/extendo_grip` to `create:block/_item/extendo_grip` (already aliased in
     `assets/minecraft/atlases/blocks.json`), preserving #20's UV clamps and `"particle": "#4"`.
   - `assets/create/models/item/linked_controller/item.json`: points `"particle"` and
     `"redstone_bridge"` from `create:item/linked_controller` to
     `create:block/_item/linked_controller` (already aliased in `blocks.json`).
4. createdieselgenerators-1.21.1-1.3.16.jar (1 Multiple atlases WARN):
   - `assets/createdieselgenerators/models/block/chemical_turret/item.json`: points `"0"`
     and `"particle"` from `createdieselgenerators:item/chemical_sprayer` to
     `createdieselgenerators:block/_item/chemical_sprayer` (already aliased in `blocks.json`).

Usage:
    python port/tools/patch_swarm_run3_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_run3_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from jar_tools import find_asm_jars as _find_asm_jars

FFB_JAR = "farmingforblockheads-neoforge-26.4-26.4.0.1.jar"
TCON_JAR = "TinkersConstruct-26.4-3.12.1-port.11.jar"
CREATE_JAR = "create-26.4-6.0.11.jar"
CDG_JAR = "createdieselgenerators-1.21.1-1.3.16.jar"

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
)

TCON_BUCKETS: tuple[tuple[str, str, bool], ...] = (
    ("beetroot_soup_bucket", "tconstruct:beetroot_soup", False),
    ("blazing_blood_bucket", "tconstruct:blazing_blood", False),
    ("earth_slime_bucket", "tconstruct:earth_slime", False),
    ("ender_slime_bucket", "tconstruct:ender_slime", False),
    ("fiery_liquid_bucket", "tconstruct:fiery_liquid", False),
    ("honey_bucket", "tconstruct:honey", False),
    ("ichor_bucket", "tconstruct:ichor", True),
    ("liquid_soul_bucket", "tconstruct:liquid_soul", False),
    ("magma_bucket", "tconstruct:magma", False),
    ("meat_soup_bucket", "tconstruct:meat_soup", False),
    ("molten_aluminum_bucket", "tconstruct:molten_aluminum", False),
    ("molten_amethyst_bronze_bucket", "tconstruct:molten_amethyst_bronze", False),
    ("molten_amethyst_bucket", "tconstruct:molten_amethyst", False),
    ("molten_bendalloy_bucket", "tconstruct:molten_bendalloy", False),
    ("molten_brass_bucket", "tconstruct:molten_brass", False),
    ("molten_bronze_bucket", "tconstruct:molten_bronze", False),
    ("molten_cadmium_bucket", "tconstruct:molten_cadmium", False),
    ("molten_chromium_bucket", "tconstruct:molten_chromium", False),
    ("molten_cinderslime_bucket", "tconstruct:molten_cinderslime", True),
    ("molten_clay_bucket", "tconstruct:molten_clay", False),
    ("molten_cobalt_bucket", "tconstruct:molten_cobalt", False),
    ("molten_constantan_bucket", "tconstruct:molten_constantan", False),
    ("molten_copper_bucket", "tconstruct:molten_copper", False),
    ("molten_debris_bucket", "tconstruct:molten_debris", False),
    ("molten_diamond_bucket", "tconstruct:molten_diamond", False),
    ("molten_duralumin_bucket", "tconstruct:molten_duralumin", False),
    ("molten_electrum_bucket", "tconstruct:molten_electrum", False),
    ("molten_emerald_bucket", "tconstruct:molten_emerald", False),
    ("molten_ender_bucket", "tconstruct:molten_ender", False),
    ("molten_enderium_bucket", "tconstruct:molten_enderium", False),
    ("molten_glass_bucket", "tconstruct:molten_glass", False),
    ("molten_gold_bucket", "tconstruct:molten_gold", False),
    ("molten_hepatizon_bucket", "tconstruct:molten_hepatizon", False),
    ("molten_invar_bucket", "tconstruct:molten_invar", False),
    ("molten_iron_bucket", "tconstruct:molten_iron", False),
    ("molten_knightmetal_bucket", "tconstruct:molten_knightmetal", False),
    ("molten_knightslime_bucket", "tconstruct:molten_knightslime", False),
    ("molten_lead_bucket", "tconstruct:molten_lead", False),
    ("molten_lumium_bucket", "tconstruct:molten_lumium", False),
    ("molten_manyullyn_bucket", "tconstruct:molten_manyullyn", False),
    ("molten_netherite_bucket", "tconstruct:molten_netherite", False),
    ("molten_nickel_bucket", "tconstruct:molten_nickel", False),
    ("molten_nicrosil_bucket", "tconstruct:molten_nicrosil", False),
    ("molten_obsidian_bucket", "tconstruct:molten_obsidian", False),
    ("molten_osmium_bucket", "tconstruct:molten_osmium", False),
    ("molten_pewter_bucket", "tconstruct:molten_pewter", False),
    ("molten_pig_iron_bucket", "tconstruct:molten_pig_iron", False),
    ("molten_platinum_bucket", "tconstruct:molten_platinum", False),
    ("molten_porcelain_bucket", "tconstruct:molten_porcelain", False),
    ("molten_quartz_bucket", "tconstruct:molten_quartz", False),
    ("molten_queens_slime_bucket", "tconstruct:molten_queens_slime", False),
    ("molten_refined_glowstone_bucket", "tconstruct:molten_refined_glowstone", False),
    ("molten_refined_obsidian_bucket", "tconstruct:molten_refined_obsidian", False),
    ("molten_rose_gold_bucket", "tconstruct:molten_rose_gold", False),
    ("molten_signalum_bucket", "tconstruct:molten_signalum", False),
    ("molten_silver_bucket", "tconstruct:molten_silver", False),
    ("molten_slimesteel_bucket", "tconstruct:molten_slimesteel", False),
    ("molten_soulsteel_bucket", "tconstruct:molten_soulsteel", False),
    ("molten_steel_bucket", "tconstruct:molten_steel", False),
    ("molten_steeleaf_bucket", "tconstruct:molten_steeleaf", False),
    ("molten_tin_bucket", "tconstruct:molten_tin", False),
    ("molten_tungsten_bucket", "tconstruct:molten_tungsten", False),
    ("molten_uranium_bucket", "tconstruct:molten_uranium", False),
    ("molten_zinc_bucket", "tconstruct:molten_zinc", False),
    ("mushroom_stew_bucket", "tconstruct:mushroom_stew", False),
    ("rabbit_stew_bucket", "tconstruct:rabbit_stew", False),
    ("scorched_stone_bucket", "tconstruct:scorched_stone", False),
    ("seared_stone_bucket", "tconstruct:seared_stone", False),
    ("sky_slime_bucket", "tconstruct:sky_slime", False),
    ("venom_bucket", "tconstruct:venom", False),
)

TEXTURE_REPLACEMENTS: dict[str, dict[str, dict[str, str]]] = {
    CREATE_JAR: {
        "assets/create/models/item/extendo_grip/item.json": {
            "4": "create:block/_item/extendo_grip",
        },
        "assets/create/models/item/linked_controller/item.json": {
            "particle": "create:block/_item/linked_controller",
            "redstone_bridge": "create:block/_item/linked_controller",
        },
    },
    CDG_JAR: {
        "assets/createdieselgenerators/models/block/chemical_turret/item.json": {
            "0": "createdieselgenerators:block/_item/chemical_sprayer",
            "particle": "createdieselgenerators:block/_item/chemical_sprayer",
        },
    },
}

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmRun3AsmPatcher {
    private static final String TARGET_ENTRY =
        "net/blay09/mods/farmingforblockheads/loot/ShipmentValueNumberProvider.class";
    private static final String VALIDATE_NAME = "validate";
    private static final String VALIDATE_DESC =
        "(Lnet/minecraft/world/level/storage/loot/ValidationContext;)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmRun3AsmPatcher <apply|check> <ffbJar>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path jarPath = Paths.get(args[1]);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("Missing jar: " + jarPath);
            System.exit(2);
        }

        byte[] origBytes;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry entry = zf.getEntry(TARGET_ENTRY);
            if (entry == null) {
                throw new IllegalStateException("Missing entry: " + TARGET_ENTRY);
            }
            try (InputStream is = zf.getInputStream(entry)) {
                origBytes = is.readAllBytes();
            }
        }

        ClassReader cr = new ClassReader(origBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (hasNoOpValidate(cn)) {
            System.out.println("[ASM OK] " + jarPath.getFileName() + " :: " + TARGET_ENTRY);
            return;
        }

        if (!apply) {
            System.out.println("[ASM PENDING] " + jarPath.getFileName() + " :: " + TARGET_ENTRY
                + " missing no-op validate(ValidationContext)");
            System.exit(1);
        }

        cn.methods.removeIf(mn -> VALIDATE_NAME.equals(mn.name) && VALIDATE_DESC.equals(mn.desc));
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, VALIDATE_NAME, VALIDATE_DESC, null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 0;
        mn.maxLocals = 2;
        cn.methods.add(mn);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] newBytes = cw.toByteArray();

        ClassReader vr = new ClassReader(newBytes);
        vr.accept(new CheckClassAdapter(new ClassVisitor(Opcodes.ASM9) {}, false), 0);

        Path tmpPath = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun3.tmp");
        try {
            try (ZipFile inZip = new ZipFile(jarPath.toFile());
                 ZipOutputStream outZip = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpPath)))) {
                Enumeration<? extends ZipEntry> entries = inZip.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    ZipEntry outEntry = new ZipEntry(name);
                    if (ze.getTime() > 0) {
                        outEntry.setTime(ze.getTime());
                    }
                    if (TARGET_ENTRY.equals(name)) {
                        outEntry.setMethod(ZipEntry.DEFLATED);
                        outZip.putNextEntry(outEntry);
                        outZip.write(newBytes);
                        outZip.closeEntry();
                    } else {
                        byte[] raw;
                        try (InputStream is = inZip.getInputStream(ze)) {
                            raw = is.readAllBytes();
                        }
                        boolean keepStored = ze.isDirectory()
                            || ze.getMethod() == ZipEntry.STORED
                            || name.toLowerCase(Locale.ROOT).endsWith(".jar");
                        if (keepStored) {
                            CRC32 crc = new CRC32();
                            crc.update(raw);
                            outEntry.setMethod(ZipEntry.STORED);
                            outEntry.setSize(raw.length);
                            outEntry.setCompressedSize(raw.length);
                            outEntry.setCrc(crc.getValue());
                        } else {
                            outEntry.setMethod(ZipEntry.DEFLATED);
                        }
                        outZip.putNextEntry(outEntry);
                        outZip.write(raw);
                        outZip.closeEntry();
                    }
                }
            }
            Files.move(tmpPath, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } catch (Throwable t) {
            Files.deleteIfExists(tmpPath);
            throw t;
        }
        System.out.println("[ASM PATCHED] " + jarPath.getFileName() + " :: " + TARGET_ENTRY);
    }

    private static boolean hasNoOpValidate(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (!VALIDATE_NAME.equals(mn.name) || !VALIDATE_DESC.equals(mn.desc)) {
                continue;
            }
            if ((mn.access & Opcodes.ACC_PUBLIC) == 0 || (mn.access & Opcodes.ACC_STATIC) != 0) {
                return false;
            }
            int realCount = 0;
            int onlyOpcode = -1;
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn.getOpcode() >= 0) {
                    realCount++;
                    onlyOpcode = insn.getOpcode();
                }
            }
            return realCount == 1 && onlyOpcode == Opcodes.RETURN;
        }
        return false;
    }
}
"""


def _find_exe(candidates: tuple[str, ...], fallback: str) -> str:
    for c in candidates:
        if os.path.isfile(c):
            return c
    return fallback


def run_ffb_asm(ffb_jar: Path, apply: bool, asm_dir: str | None) -> list[str]:
    if not ffb_jar.is_file():
        return [f"MISSING JAR: {ffb_jar.name}"]
    asm_jars = _find_asm_jars(asm_dir)
    cp = ";".join(str(p) for p in asm_jars)
    javac = _find_exe(DEFAULT_JAVAC_CANDIDATES, "javac")
    java = _find_exe(DEFAULT_JAVA_CANDIDATES, "java")
    with tempfile.TemporaryDirectory(prefix="swarm_run3_asm_") as td:
        td_path = Path(td)
        src = td_path / "SwarmRun3AsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        c_res = subprocess.run(
            [javac, "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c_res.stdout}{c_res.stderr}")
        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td_path};{cp}", "SwarmRun3AsmPatcher", mode, str(ffb_jar)],
            capture_output=True,
            text=True,
        )
        if r_res.stdout.strip():
            print(r_res.stdout.strip())
        if r_res.returncode != 0:
            msg = (r_res.stderr.strip() or r_res.stdout.strip() or f"exit {r_res.returncode}")
            return [msg]
    return []


def _clone_zipinfo(src: zipfile.ZipInfo, compress_type: int) -> zipfile.ZipInfo:
    dst = zipfile.ZipInfo(filename=src.filename, date_time=src.date_time)
    dst.compress_type = compress_type
    dst.comment = src.comment
    dst.extra = src.extra
    dst.create_system = src.create_system
    dst.create_version = src.create_version
    dst.extract_version = src.extract_version
    dst.flag_bits = src.flag_bits & ~0x8
    dst.internal_attr = src.internal_attr
    dst.external_attr = src.external_attr
    return dst


def _rewrite_jar(
    jar_path: Path, updates: dict[str, bytes], deletes: set[str]
) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".swarmrun3.tmp")
    written: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", allowZip64=True
        ) as zout:
            for zi in zin.infolist():
                name = zi.filename
                if name in deletes:
                    continue
                if name in updates:
                    out_zi = _clone_zipinfo(zi, zipfile.ZIP_DEFLATED)
                    zout.writestr(out_zi, updates[name], compress_type=zipfile.ZIP_DEFLATED)
                    written.add(name)
                else:
                    raw = zin.read(name)
                    keep_stored = (
                        zi.is_dir()
                        or zi.compress_type == zipfile.ZIP_STORED
                        or name.lower().endswith(".jar")
                    )
                    ctype = zipfile.ZIP_STORED if keep_stored else zipfile.ZIP_DEFLATED
                    out_zi = _clone_zipinfo(zi, ctype)
                    zout.writestr(out_zi, raw, compress_type=ctype)
            for name, data in sorted(updates.items()):
                if name in written:
                    continue
                out_zi = zipfile.ZipInfo(filename=name, date_time=(2026, 4, 1, 0, 0, 0))
                out_zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED)
        os.replace(tmp_path, jar_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _format_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def process_tconstruct(jar_path: Path, apply: bool) -> list[str]:
    if not jar_path.is_file():
        return [f"MISSING JAR: {jar_path.name}"]
    updates: dict[str, bytes] = {}
    deletes: set[str] = set()
    problems: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        for stem, fluid_id, flip_gas in TCON_BUCKETS:
            item_entry = f"assets/tconstruct/items/{stem}.json"
            model_entry = f"assets/tconstruct/models/item/{stem}.json"
            expected = {
                "model": {
                    "type": "neoforge:fluid_container",
                    "textures": {
                        "base": "minecraft:item/bucket",
                        "fluid": "neoforge:item/mask/bucket_fluid_drip",
                    },
                    "fluid": fluid_id,
                    "flip_gas": flip_gas,
                }
            }
            if item_entry not in names:
                updates[item_entry] = _format_json(expected)
                problems.append(f"{jar_path.name}::{item_entry}: missing item definition")
            else:
                cur = json.loads(zin.read(item_entry).decode("utf-8-sig"))
                if cur != expected:
                    updates[item_entry] = _format_json(expected)
                    problems.append(f"{jar_path.name}::{item_entry}: not migrated to neoforge:fluid_container")
            if model_entry in names:
                deletes.add(model_entry)
                problems.append(f"{jar_path.name}::{model_entry}: legacy fluid_container bucket model still present")

    if not problems:
        print(f"[JSON OK] {jar_path.name}: {len(TCON_BUCKETS)}/{len(TCON_BUCKETS)} buckets migrated")
        return []
    if not apply:
        print(f"[JSON PENDING] {jar_path.name}: {len(updates)} item updates, {len(deletes)} legacy model deletes")
        return [f"{jar_path.name}: {len(problems)} bucket migration issue(s)"]

    _rewrite_jar(jar_path, updates, deletes)
    print(f"[JSON PATCHED] {jar_path.name}: updated {len(updates)} item defs, removed {len(deletes)} legacy models")
    return []


def process_texture_aliases(jar_path: Path, apply: bool) -> list[str]:
    if not jar_path.is_file():
        return [f"MISSING JAR: {jar_path.name}"]
    rules = TEXTURE_REPLACEMENTS[jar_path.name]
    updates: dict[str, bytes] = {}
    problems: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        for entry, slot_map in sorted(rules.items()):
            if entry not in names:
                problems.append(f"{jar_path.name}::{entry}: missing model entry")
                continue
            obj = json.loads(zin.read(entry).decode("utf-8-sig"))
            textures = obj.get("textures")
            if not isinstance(textures, dict):
                problems.append(f"{jar_path.name}::{entry}: missing textures dict")
                continue
            changed = False
            for slot, target_val in slot_map.items():
                if textures.get(slot) != target_val:
                    textures[slot] = target_val
                    changed = True
            if changed:
                updates[entry] = _format_json(obj)
                problems.append(f"{jar_path.name}::{entry}: texture slot(s) need block atlas alias")

    if not problems:
        print(f"[JSON OK] {jar_path.name}: {len(rules)}/{len(rules)} model atlas aliases clean")
        return []
    if not apply:
        print(f"[JSON PENDING] {jar_path.name}: {len(updates)} model(s) need update")
        return problems

    _rewrite_jar(jar_path, updates, set())
    print(f"[JSON PATCHED] {jar_path.name}: updated {len(updates)} model(s)")
    return []


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply or check Swarm Run 3 fixes (FFB, TinkersConstruct, Create, CDG)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply Run 3 fixes to the 4 target jars in MODS_DIR.")
    mode.add_argument("--check", metavar="MODS_DIR", help="Verify Run 3 fixes in MODS_DIR (exit 1 if pending).")
    parser.add_argument("--asm-dir", default=None, help="Optional path to OW2 ASM jars directory.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    apply = args.apply is not None
    mods_dir = Path(args.apply if apply else args.check)
    if not mods_dir.is_dir():
        print(f"ERROR: mods directory not found: {mods_dir}", file=sys.stderr)
        return 2

    problems: list[str] = []
    problems.extend(run_ffb_asm(mods_dir / FFB_JAR, apply=apply, asm_dir=args.asm_dir))
    problems.extend(process_tconstruct(mods_dir / TCON_JAR, apply=apply))
    problems.extend(process_texture_aliases(mods_dir / CREATE_JAR, apply=apply))
    problems.extend(process_texture_aliases(mods_dir / CDG_JAR, apply=apply))

    if problems:
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        print(f"Run3 {'apply' if apply else 'check'}: {len(problems)} problem(s)")
        return 1
    print(f"Run3 {'apply' if apply else 'check'}: 0 problem(s) across 4 jars")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
