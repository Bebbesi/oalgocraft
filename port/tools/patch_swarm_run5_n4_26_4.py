#!/usr/bin/env python3
"""Swarm Run 5 N4 (MC 26.4) Mantle + legacy `forge:` tag patcher & verifier.

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves ZipEntry STORED + CRC32 + size on nested .jar entries and cleans up temp files.

Target jars (3 patched; 4 other inspected jars skipped because they contain no `forge:` tags):
1. Mantle-26.4-1.11-port.5.jar:
   - `slimeknights/mantle/recipe/helper/ItemOutput$Loadable`:
     Adds `private static RecordLoadable<ItemStack> oalgo$netStack(boolean readCount)`
     returning `ItemStackLoadable.OPTIONAL_STACK_NBT` (`READ_COUNT`) or
     `ItemStackLoadable.OPTIONAL_ITEM_NBT` (`FIXED_COUNT`), both of which serialize via
     `ItemStack.OPTIONAL_STREAM_CODEC` (allowing `ItemStack.EMPTY`).
     Updates `encode(FriendlyByteBuf, ItemOutput)` (removing the `EncoderException` throw
     when `nonEmpty && stack.isEmpty() && value instanceof OfTagPreference`) and
     `decode(FriendlyByteBuf, TypedMap)` (returning `ItemOutput.fromStack(...)`, which maps
     `ItemStack.EMPTY` -> `ItemOutput.EMPTY`) to use `oalgo$netStack(this.readCount)`.
     Matches `FluidOutput$Loadable` behavior and keeps JSON `deserialize`/`serialize` using
     `this.stack` (`REQUIRED_*_NBT` / `OPTIONAL_*_NBT`) unchanged.
2. TinkersConstruct-26.4-3.12.1-port.11.jar:
   - Migrates legacy `forge:` / `#forge:` tag strings in `data/*/recipe/**/*.json` to
     `c:` / `#c:` strictly for the 123 verified `only_c` tag paths (122 `c:item` +
     `c:fluid/creosote`) that exist in the pack solely under `data/c/tags/` and have NO
     `data/forge/tags/` definition (including `ingots/ironwood`, which caused N4, plus
     `dusts/*`, `plates/*`, `gears/*`, `wires/*`, `ingots/*`, `nuggets/*`, etc.).
   - Preserves all 62 `only_forge` tags (e.g. `forge:molten_gold`), all 91 `both` tags
     (incl. TCon's 16 non-bridge `forge:` tags like `forge:honey`/`forge:workbenches` and
     75 working `#c:` bridges), all 237 absent optional-mod `neither` tags (handled safely
     by the Mantle fix above), the 3 block-only `storage_blocks/{aluminum,chromium,enderium}`
     paths, and never touches `neoforge:`.
3. pointblank-neoforge-26.4-2.2.0.jar:
   - Migrates `"tag": "forge:ingots/copper"` -> `"c:ingots/copper"` in the 3 recipe JSONs
     (`data/pointblank/recipe/{hi_red,hi_red_zoom,spearblack}.json`).

Skipped (verified 0 `forge:` item/fluid/block tags in `data/*/recipe/**/*.json`):
- farmingforblockheads-neoforge-26.4-26.4.0.1.jar (486 `forge:mod_loaded` conditions + `betterendforge:` mod IDs)
- primity-0.3.0-beta.2+26.4-neoforge.jar (19 `forge:mod_loaded` conditions)
- cookingforblockheads-neoforge-26.4-26.4.0.1.jar (2 `forge:mod_loaded` conditions)
- deep_aether-26.4-1.1.5.1.jar (0 exact `forge:`/`#forge:` strings)

Usage:
    python port/tools/patch_swarm_run5_n4_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_run5_n4_26_4.py --check <mods_dir> [--asm-dir <path>]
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

MANTLE_JAR = "Mantle-26.4-1.11-port.5.jar"
TCON_JAR = "TinkersConstruct-26.4-3.12.1-port.11.jar"
POINTBLANK_JAR = "pointblank-neoforge-26.4-2.2.0.jar"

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

# Verified 123 tag paths present strictly in `data/c/tags/{item,fluid}/` (and absent from `data/forge/tags/`).
TCON_ONLY_C_TAGS: frozenset[str] = frozenset(
    {
        "creosote",
        "dusts/aluminum",
        "dusts/bronze",
        "dusts/cobalt",
        "dusts/copper",
        "dusts/diamond",
        "dusts/electrum",
        "dusts/emerald",
        "dusts/gold",
        "dusts/iron",
        "dusts/lead",
        "dusts/netherite",
        "dusts/nickel",
        "dusts/obsidian",
        "dusts/osmium",
        "dusts/platinum",
        "dusts/quartz",
        "dusts/refined_obsidian",
        "dusts/silver",
        "dusts/steel",
        "dusts/tin",
        "dusts/tungsten",
        "dusts/uranium",
        "dusts/zinc",
        "gears",
        "gears/diamond",
        "gears/gold",
        "gears/iron",
        "ingots/aluminum",
        "ingots/brass",
        "ingots/bronze",
        "ingots/constantan",
        "ingots/electrum",
        "ingots/fiery",
        "ingots/invar",
        "ingots/ironwood",
        "ingots/lead",
        "ingots/nickel",
        "ingots/osmium",
        "ingots/platinum",
        "ingots/refined_glowstone",
        "ingots/refined_obsidian",
        "ingots/silver",
        "ingots/steeleaf",
        "ingots/tin",
        "ingots/tungsten",
        "ingots/uranium",
        "ingots/zinc",
        "nuggets/aluminum",
        "nuggets/brass",
        "nuggets/bronze",
        "nuggets/electrum",
        "nuggets/lead",
        "nuggets/nickel",
        "nuggets/osmium",
        "nuggets/platinum",
        "nuggets/refined_glowstone",
        "nuggets/refined_obsidian",
        "nuggets/silver",
        "nuggets/tin",
        "nuggets/tungsten",
        "nuggets/uranium",
        "nuggets/zinc",
        "ores/aluminum",
        "ores/lead",
        "ores/nickel",
        "ores/osmium",
        "ores/platinum",
        "ores/silver",
        "ores/tin",
        "ores/tungsten",
        "ores/uranium",
        "ores/zinc",
        "plates",
        "plates/brass",
        "plates/copper",
        "plates/electrum",
        "plates/gold",
        "plates/iron",
        "plates/zinc",
        "raw_materials/aluminum",
        "raw_materials/bronze",
        "raw_materials/ironwood",
        "raw_materials/knightmetal",
        "raw_materials/lead",
        "raw_materials/nickel",
        "raw_materials/osmium",
        "raw_materials/platinum",
        "raw_materials/silver",
        "raw_materials/tin",
        "raw_materials/tungsten",
        "raw_materials/uranium",
        "raw_materials/zinc",
        "rods/iron",
        "storage_blocks/brass",
        "storage_blocks/bronze",
        "storage_blocks/electrum",
        "storage_blocks/fiery",
        "storage_blocks/ironwood",
        "storage_blocks/lead",
        "storage_blocks/nickel",
        "storage_blocks/osmium",
        "storage_blocks/platinum",
        "storage_blocks/raw_aluminum",
        "storage_blocks/raw_bronze",
        "storage_blocks/raw_lead",
        "storage_blocks/raw_nickel",
        "storage_blocks/raw_osmium",
        "storage_blocks/raw_platinum",
        "storage_blocks/raw_silver",
        "storage_blocks/raw_tin",
        "storage_blocks/raw_tungsten",
        "storage_blocks/raw_uranium",
        "storage_blocks/raw_zinc",
        "storage_blocks/refined_glowstone",
        "storage_blocks/refined_obsidian",
        "storage_blocks/silver",
        "storage_blocks/steeleaf",
        "storage_blocks/tin",
        "storage_blocks/zinc",
        "wires",
        "wires/copper",
        "wires/electrum",
    }
)

POINTBLANK_TAGS: frozenset[str] = frozenset({"ingots/copper"})

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmRun5MantlePatcher {
    private static final String CLS = "slimeknights/mantle/recipe/helper/ItemOutput$Loadable";
    private static final String ENTRY = CLS + ".class";
    private static final String ITEM_OUTPUT = "slimeknights/mantle/recipe/helper/ItemOutput";
    private static final String REC_LOADABLE = "slimeknights/mantle/data/loadable/record/RecordLoadable";
    private static final String ISL = "slimeknights/mantle/data/loadable/common/ItemStackLoadable";
    private static final String HELPER = "oalgo$netStack";
    private static final String HELPER_DESC = "(Z)L" + REC_LOADABLE + ";";
    private static final String ENCODE_DESC =
        "(Lnet/minecraft/network/FriendlyByteBuf;L" + ITEM_OUTPUT + ";)V";
    private static final String DECODE_DESC =
        "(Lnet/minecraft/network/FriendlyByteBuf;Lslimeknights/mantle/util/typed/TypedMap;)L" + ITEM_OUTPUT + ";";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmRun5MantlePatcher <apply|check> <mantleJar>");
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

        byte[] orig;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(ENTRY);
            if (ze == null) throw new IllegalStateException("Missing " + ENTRY);
            try (InputStream is = zf.getInputStream(ze)) {
                orig = is.readAllBytes();
            }
        }

        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);

        if (isPatched(cn)) {
            System.out.println("[ASM OK] " + jarPath.getFileName() + " :: " + ENTRY);
            return;
        }
        if (!apply) {
            System.out.println("[ASM PENDING] " + jarPath.getFileName() + " :: " + ENTRY);
            System.exit(1);
        }

        cn.methods.removeIf(mn -> HELPER.equals(mn.name) && HELPER_DESC.equals(mn.desc));
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            HELPER, HELPER_DESC, null, null
        );
        LabelNode itemLbl = new LabelNode();
        InsnList hl = helper.instructions;
        hl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, itemLbl));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, ISL, "OPTIONAL_STACK_NBT", "L" + REC_LOADABLE + ";"));
        hl.add(new InsnNode(Opcodes.ARETURN));
        hl.add(itemLbl);
        hl.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, ISL, "OPTIONAL_ITEM_NBT", "L" + REC_LOADABLE + ";"));
        hl.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 1;
        helper.maxLocals = 1;
        cn.methods.add(helper);

        boolean patchedEnc = false;
        boolean patchedDec = false;
        for (MethodNode mn : cn.methods) {
            if ("encode".equals(mn.name) && ENCODE_DESC.equals(mn.desc)) {
                InsnList el = new InsnList();
                el.add(new VarInsnNode(Opcodes.ALOAD, 0));
                el.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "readCount", "Z"));
                el.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, HELPER, HELPER_DESC, false));
                el.add(new VarInsnNode(Opcodes.ALOAD, 1));
                el.add(new VarInsnNode(Opcodes.ALOAD, 2));
                el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_OUTPUT, "get",
                    "()Lnet/minecraft/world/item/ItemStack;", false));
                el.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REC_LOADABLE, "encode",
                    "(Lnet/minecraft/network/FriendlyByteBuf;Ljava/lang/Object;)V", true));
                el.add(new InsnNode(Opcodes.RETURN));
                mn.instructions = el;
                mn.tryCatchBlocks = new ArrayList<>();
                mn.localVariables = null;
                mn.maxStack = 3;
                mn.maxLocals = 3;
                patchedEnc = true;
            } else if ("decode".equals(mn.name) && DECODE_DESC.equals(mn.desc)) {
                InsnList dl = new InsnList();
                dl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                dl.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "readCount", "Z"));
                dl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, HELPER, HELPER_DESC, false));
                dl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                dl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                dl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REC_LOADABLE, "decode",
                    "(Lnet/minecraft/network/FriendlyByteBuf;Lslimeknights/mantle/util/typed/TypedMap;)Ljava/lang/Object;", true));
                dl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
                dl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_OUTPUT, "fromStack",
                    "(Lnet/minecraft/world/item/ItemStack;)L" + ITEM_OUTPUT + ";", false));
                dl.add(new InsnNode(Opcodes.ARETURN));
                mn.instructions = dl;
                mn.tryCatchBlocks = new ArrayList<>();
                mn.localVariables = null;
                mn.maxStack = 3;
                mn.maxLocals = 3;
                patchedDec = true;
            }
        }
        if (!patchedEnc || !patchedDec) {
            throw new IllegalStateException("Failed to locate encode/decode in " + CLS);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] newBytes = cw.toByteArray();
        new ClassReader(newBytes).accept(new CheckClassAdapter(new ClassVisitor(Opcodes.ASM9) {}, false), 0);

        Path tmpPath = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun5.tmp");
        try {
            try (ZipFile inZip = new ZipFile(jarPath.toFile());
                 ZipOutputStream outZip = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpPath)))) {
                Enumeration<? extends ZipEntry> entries = inZip.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    ZipEntry outEntry = new ZipEntry(name);
                    if (ze.getTime() > 0) outEntry.setTime(ze.getTime());
                    if (ENTRY.equals(name)) {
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
        System.out.println("[ASM PATCHED] " + jarPath.getFileName() + " :: " + ENTRY);
    }

    private static boolean callsHelper(MethodNode mn) {
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && CLS.equals(mi.owner)
                    && HELPER.equals(mi.name)
                    && HELPER_DESC.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean throwsEncoderException(MethodNode mn) {
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof TypeInsnNode ti && "io/netty/handler/codec/EncoderException".equals(ti.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isPatched(ClassNode cn) {
        boolean hasHelper = false;
        boolean encOk = false;
        boolean decOk = false;
        for (MethodNode mn : cn.methods) {
            if (HELPER.equals(mn.name) && HELPER_DESC.equals(mn.desc)) {
                hasHelper = true;
            } else if ("encode".equals(mn.name) && ENCODE_DESC.equals(mn.desc)) {
                encOk = callsHelper(mn) && !throwsEncoderException(mn);
            } else if ("decode".equals(mn.name) && DECODE_DESC.equals(mn.desc)) {
                decOk = callsHelper(mn);
            }
        }
        return hasHelper && encOk && decOk;
    }
}
"""


def _find_exe(candidates: tuple[str, ...], fallback: str) -> str:
    for c in candidates:
        if os.path.isfile(c):
            return c
    return fallback


def run_mantle_asm(mantle_jar: Path, apply: bool, asm_dir: str | None) -> list[str]:
    if not mantle_jar.is_file():
        return [f"MISSING JAR: {mantle_jar.name}"]
    asm_jars = _find_asm_jars(asm_dir)
    cp = ";".join(str(p) for p in asm_jars)
    javac = _find_exe(DEFAULT_JAVAC_CANDIDATES, "javac")
    java = _find_exe(DEFAULT_JAVA_CANDIDATES, "java")
    with tempfile.TemporaryDirectory(prefix="swarm_run5_asm_") as td:
        td_path = Path(td)
        src = td_path / "SwarmRun5MantlePatcher.java"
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
            [java, "-cp", f"{td_path};{cp}", "SwarmRun5MantlePatcher", mode, str(mantle_jar)],
            capture_output=True,
            text=True,
        )
        if r_res.stdout.strip():
            print(r_res.stdout.strip())
        if r_res.returncode != 0:
            return [r_res.stderr.strip() or r_res.stdout.strip() or f"exit {r_res.returncode}"]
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


def _rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".swarmrun5.tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", allowZip64=True
        ) as zout:
            for zi in zin.infolist():
                name = zi.filename
                if name in updates:
                    out_zi = _clone_zipinfo(zi, zipfile.ZIP_DEFLATED)
                    zout.writestr(out_zi, updates[name], compress_type=zipfile.ZIP_DEFLATED)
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
        os.replace(tmp_path, jar_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _migrate_recipe_obj(obj: Any, allowed_paths: frozenset[str], parent_key: str | None = None) -> tuple[Any, int]:
    if isinstance(obj, str):
        if obj.startswith("#forge:"):
            path = obj[7:]
            if path in allowed_paths:
                return f"#c:{path}", 1
        elif obj.startswith("forge:"):
            # Only rename unprefixed `forge:` in tag-valued fields (`tag`, `match`).
            if parent_key in ("tag", "match"):
                path = obj[6:]
                if path in allowed_paths:
                    return f"c:{path}", 1
        return obj, 0
    if isinstance(obj, list):
        total = 0
        out = []
        for item in obj:
            migrated, cnt = _migrate_recipe_obj(item, allowed_paths, parent_key)
            out.append(migrated)
            total += cnt
        return out, total
    if isinstance(obj, dict):
        total = 0
        out_dict: dict[str, Any] = {}
        for k, v in obj.items():
            migrated, cnt = _migrate_recipe_obj(v, allowed_paths, k)
            out_dict[k] = migrated
            total += cnt
        return out_dict, total
    return obj, 0


def process_recipe_tags(jar_path: Path, allowed_paths: frozenset[str], apply: bool) -> list[str]:
    if not jar_path.is_file():
        return [f"MISSING JAR: {jar_path.name}"]
    updates: dict[str, bytes] = {}
    total_hits = 0
    with zipfile.ZipFile(jar_path, "r") as zin:
        for zi in zin.infolist():
            name = zi.filename
            parts = name.split("/")
            if not (len(parts) >= 4 and parts[0] == "data" and parts[2] == "recipe" and name.endswith(".json")):
                continue
            raw = zin.read(name).decode("utf-8-sig")
            if "forge:" not in raw.replace("neoforge:", ""):
                continue
            obj = json.loads(raw)
            migrated, cnt = _migrate_recipe_obj(obj, allowed_paths)
            if cnt > 0:
                total_hits += cnt
                if apply:
                    serialized = (json.dumps(migrated, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                    json.loads(serialized.decode("utf-8"))
                    updates[name] = serialized
                else:
                    updates[name] = b""

    if not updates:
        print(f"[JSON OK] {jar_path.name}: 0 pending forge:->c: recipe tags")
        return []
    if not apply:
        print(f"[JSON PENDING] {jar_path.name}: {len(updates)} file(s), {total_hits} tag ref(s)")
        return [f"{jar_path.name}: {len(updates)} recipe file(s) ({total_hits} refs) pending"]

    _rewrite_jar(jar_path, updates)
    print(f"[JSON PATCHED] {jar_path.name}: {len(updates)} file(s), {total_hits} tag ref(s)")
    return []


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply or check Swarm Run 5 N4 fixes (Mantle + TCon/PointBlank forge:->c: tags)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply Run 5 N4 fixes in MODS_DIR.")
    mode.add_argument("--check", metavar="MODS_DIR", help="Check Run 5 N4 fixes in MODS_DIR (exit 1 if pending).")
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
    problems.extend(run_mantle_asm(mods_dir / MANTLE_JAR, apply=apply, asm_dir=args.asm_dir))
    problems.extend(process_recipe_tags(mods_dir / TCON_JAR, TCON_ONLY_C_TAGS, apply=apply))
    problems.extend(process_recipe_tags(mods_dir / POINTBLANK_JAR, POINTBLANK_TAGS, apply=apply))

    if problems:
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        print(f"Run5-N4 {'apply' if apply else 'check'}: {len(problems)} problem(s)")
        return 1
    print(f"Run5-N4 {'apply' if apply else 'check'}: 0 problem(s) across 3 jars")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
