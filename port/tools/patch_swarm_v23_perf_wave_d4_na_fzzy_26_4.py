#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 Wave D4 performance patcher (#3173):
1. NaturesAura-Suite-26.4.jar (C:\\oalgocraft\\_build\\merged-suites-v5\\NaturesAura-Suite-26.4.jar):
   - Injects de/ellpeck/naturesaura/OalgoNaturesAuraOpt:
     * Static cached Direction[] DIRECTIONS and Direction.Axis[] AXES.
     * Pre-compiled Pattern("->") splitArrow(String).
   - Replaces mutation-safe Direction.values() / Direction$Axis.values() callsites across
     NaturesAura classes (skipping methods with AASTORE / Arrays.asList / Collections.shuffle).
   - Replaces all 4 String.split("->") callsites in de/ellpeck/naturesaura/ModConfig.
2. Fzzy-Effects-Suite-26.4.jar (C:\\oalgocraft\\_build\\merged-suites-v2\\Fzzy-Effects-Suite-26.4.jar):
   - Injects me/fzzyhmstrs/fzzy_config/OalgoFzzyOpt:
     * Static cached Direction[] DIRECTIONS and Direction.Axis[] AXES.
     * ConcurrentHashMap<Class<?>, Field[]> cache for Class.getDeclaredFields() in TranslationImpl.
   - Replaces mutation-safe Direction.values() / Direction$Axis.values() callsites across
     Fzzy-Effects / Subtle Effects classes.
   - Replaces Class.getDeclaredFields() callsites in me/fzzyhmstrs/fzzy_config/impl/TranslationImpl.

OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS (zero StackMapTable changes);
preserves ZIP_STORED on META-INF/jarjar/*.jar entries; deterministic timestamps; atomic rewrite.
"""

from __future__ import annotations

import argparse
import glob
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

MARKER_NA = "de/ellpeck/naturesaura/OalgoNaturesAuraOpt.class"
MARKER_FZZY = "me/fzzyhmstrs/fzzy_config/OalgoFzzyOpt.class"
TARGET_NA_CFG = "de/ellpeck/naturesaura/ModConfig.class"
TARGET_FZZY_TR = "me/fzzyhmstrs/fzzy_config/impl/TranslationImpl.class"

FIXED_DT = (2026, 1, 1, 0, 0, 0)


def _find_jdk_bin(tool: str) -> str:
    candidates = [
        Path(r"C:\oalgocraft\_build\jdk25\bin") / f"{tool}.exe",
        Path(os.environ.get("JAVA_HOME", "")) / "bin" / (f"{tool}.exe" if os.name == "nt" else tool),
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return tool


def _find_asm_jars() -> list[str]:
    roots = [
        r"C:\oalgocraft\_build\porter-test-server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\gpucraft-test-server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\_worldgen_bench\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\gradle-9.4.1\lib",
    ]
    for r in roots:
        if not os.path.isdir(r):
            continue
        asm = sorted(glob.glob(os.path.join(r, "**", "asm-9.*.jar"), recursive=True))
        tree = sorted(glob.glob(os.path.join(r, "**", "asm-tree-9.*.jar"), recursive=True))
        if asm and tree:
            return [asm[-1], tree[-1]]
    raise RuntimeError("Could not locate OW2 ASM 9.x (asm + asm-tree) JARs")


STUB_DIR_JAVA = r"""
package net.minecraft.core;
public enum Direction {
    DOWN, UP, NORTH, SOUTH, WEST, EAST;
    public enum Axis { X, Y, Z }
}
"""

HELPER_NA_JAVA = r"""
package de.ellpeck.naturesaura;

import java.util.regex.Pattern;
import net.minecraft.core.Direction;

public final class OalgoNaturesAuraOpt {
    public static final Direction[] DIRECTIONS = Direction.values();
    public static final Direction.Axis[] AXES = Direction.Axis.values();
    private static final Pattern ARROW = Pattern.compile("->");

    private OalgoNaturesAuraOpt() {}

    public static String[] splitArrow(String s) {
        return ARROW.split(s, 0);
    }
}
"""

HELPER_FZZY_JAVA = r"""
package me.fzzyhmstrs.fzzy_config;

import java.lang.reflect.Field;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.Direction;

public final class OalgoFzzyOpt {
    public static final Direction[] DIRECTIONS = Direction.values();
    public static final Direction.Axis[] AXES = Direction.Axis.values();
    private static final ConcurrentHashMap<Class<?>, Field[]> DECLARED_FIELDS = new ConcurrentHashMap<>();

    private OalgoFzzyOpt() {}

    public static Field[] getDeclaredFieldsCached(Class<?> cls) {
        Field[] cached = DECLARED_FIELDS.get(cls);
        if (cached != null) {
            return cached;
        }
        Field[] fields = cls.getDeclaredFields();
        Field[] prev = DECLARED_FIELDS.putIfAbsent(cls, fields);
        return prev != null ? prev : fields;
    }
}
"""

PATCHER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class WaveD4Patcher {
    public static void main(String[] args) throws Exception {
        String kind = args[0]; // "na" or "fzzy"
        Path workDir = Path.of(args[1]);
        String helperOwner = "na".equals(kind)
                ? "de/ellpeck/naturesaura/OalgoNaturesAuraOpt"
                : "me/fzzyhmstrs/fzzy_config/OalgoFzzyOpt";

        int totalClasses = 0;
        int totalSites = 0;
        for (int i = 2; i < args.length; i++) {
            String rel = args[i];
            Path p = workDir.resolve(rel);
            byte[] raw = Files.readAllBytes(p);
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);

            int sites = 0;
            for (MethodNode mn : cn.methods) {
                boolean unsafeArray = false;
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn.getOpcode() == Opcodes.AASTORE) {
                        unsafeArray = true;
                        break;
                    }
                    if (insn instanceof MethodInsnNode mi) {
                        if (("java/util/Arrays".equals(mi.owner) && "asList".equals(mi.name))
                                || ("java/util/Collections".equals(mi.owner) && "shuffle".equals(mi.name))) {
                            unsafeArray = true;
                            break;
                        }
                    }
                }
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                    AbstractInsnNode next = insn.getNext();
                    if (!unsafeArray && insn instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESTATIC
                            && "values".equals(mi.name)) {
                        if ("net/minecraft/core/Direction".equals(mi.owner)
                                && "()[Lnet/minecraft/core/Direction;".equals(mi.desc)) {
                            mn.instructions.set(mi, new FieldInsnNode(
                                    Opcodes.GETSTATIC, helperOwner, "DIRECTIONS", "[Lnet/minecraft/core/Direction;"));
                            sites++;
                        } else if ("net/minecraft/core/Direction$Axis".equals(mi.owner)
                                && "()[Lnet/minecraft/core/Direction$Axis;".equals(mi.desc)) {
                            mn.instructions.set(mi, new FieldInsnNode(
                                    Opcodes.GETSTATIC, helperOwner, "AXES", "[Lnet/minecraft/core/Direction$Axis;"));
                            sites++;
                        }
                    } else if ("na".equals(kind)
                            && "de/ellpeck/naturesaura/ModConfig".equals(cn.name)
                            && insn instanceof MethodInsnNode mi
                            && "java/lang/String".equals(mi.owner)
                            && "split".equals(mi.name)
                            && "(Ljava/lang/String;)[Ljava/lang/String;".equals(mi.desc)
                            && mi.getPrevious() instanceof LdcInsnNode ldc
                            && "->".equals(ldc.cst)) {
                        mn.instructions.remove(ldc);
                        mn.instructions.set(mi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, helperOwner, "splitArrow",
                                "(Ljava/lang/String;)[Ljava/lang/String;", false));
                        sites++;
                    } else if ("fzzy".equals(kind)
                            && "me/fzzyhmstrs/fzzy_config/impl/TranslationImpl".equals(cn.name)
                            && insn instanceof MethodInsnNode mi
                            && "java/lang/Class".equals(mi.owner)
                            && "getDeclaredFields".equals(mi.name)
                            && "()[Ljava/lang/reflect/Field;".equals(mi.desc)) {
                        mn.instructions.set(mi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, helperOwner, "getDeclaredFieldsCached",
                                "(Ljava/lang/Class;)[Ljava/lang/reflect/Field;", false));
                        sites++;
                    }
                    insn = next;
                }
            }

            if (sites > 0) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(p, cw.toByteArray());
                totalClasses++;
                totalSites += sites;
            }
        }
        System.out.println("PATCHED_STATS kind=" + kind + " classes=" + totalClasses + " sites=" + totalSites);
        if (totalSites == 0) {
            throw new IllegalStateException("Zero sites patched for " + kind);
        }
    }
}
"""


def _detect_kind(zf: zipfile.ZipFile) -> tuple[str | None, bool]:
    names = set(zf.namelist())
    if TARGET_NA_CFG in names:
        return "na", MARKER_NA in names
    if TARGET_FZZY_TR in names:
        return "fzzy", MARKER_FZZY in names
    return None, False


def _apply_jar(jar_path: Path, kind: str) -> None:
    asm_jars = _find_asm_jars()
    javac = _find_jdk_bin("javac")
    java_bin = _find_jdk_bin("java")
    marker = MARKER_NA if kind == "na" else MARKER_FZZY

    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        stubs_dir = td / "stubs"
        stubs_out = td / "stubs_out"
        helper_out = td / "helper_out"
        work_dir = td / "work"
        for d in (stubs_dir, stubs_out, helper_out, work_dir):
            d.mkdir(parents=True, exist_ok=True)

        dir_stub = stubs_dir / "net" / "minecraft" / "core" / "Direction.java"
        dir_stub.parent.mkdir(parents=True, exist_ok=True)
        dir_stub.write_text(STUB_DIR_JAVA.strip() + "\n", encoding="utf-8")
        subprocess.run([javac, "--release", "25", "-g:none", "-d", str(stubs_out), str(dir_stub)], check=True)

        if kind == "na":
            h_src = td / "de" / "ellpeck" / "naturesaura" / "OalgoNaturesAuraOpt.java"
            h_txt = HELPER_NA_JAVA
        else:
            h_src = td / "me" / "fzzyhmstrs" / "fzzy_config" / "OalgoFzzyOpt.java"
            h_txt = HELPER_FZZY_JAVA
        h_src.parent.mkdir(parents=True, exist_ok=True)
        h_src.write_text(h_txt.strip() + "\n", encoding="utf-8")
        subprocess.run([javac, "--release", "25", "-g:none", "-cp", str(stubs_out), "-d", str(helper_out), str(h_src)], check=True)
        helper_bytes = (helper_out / marker).read_bytes()

        p_src = td / "WaveD4Patcher.java"
        p_src.write_text(PATCHER_JAVA.strip() + "\n", encoding="utf-8")
        cp_compile = os.pathsep.join(asm_jars)
        subprocess.run([javac, "--release", "25", "-cp", cp_compile, "-d", str(td), str(p_src)], check=True)
        cp_run = os.pathsep.join([str(td), *asm_jars])

        with zipfile.ZipFile(jar_path, "r") as zin:
            candidates: list[str] = []
            orig_bytes: dict[str, bytes] = {}
            for fn in sorted(zin.namelist()):
                if not fn.endswith(".class"):
                    continue
                if fn == marker:
                    continue
                raw = zin.read(fn)
                if (
                    fn in (TARGET_NA_CFG, TARGET_FZZY_TR)
                    or (b"net/minecraft/core/Direction" in raw and b"values" in raw)
                ):
                    out_p = work_dir / fn
                    out_p.parent.mkdir(parents=True, exist_ok=True)
                    out_p.write_bytes(raw)
                    candidates.append(fn)
                    orig_bytes[fn] = raw

            subprocess.run(
                [java_bin, "-cp", cp_run, "WaveD4Patcher", kind, str(work_dir), *candidates],
                check=True,
            )

            patched: dict[str, bytes] = {}
            for fn in candidates:
                new_b = (work_dir / fn).read_bytes()
                if new_b != orig_bytes[fn]:
                    patched[fn] = new_b

            tmp_jar = jar_path.with_suffix(".jar.tmp")
            written: set[str] = set()
            with zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in zin.infolist():
                    fn = info.filename
                    new_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                    if fn.startswith("META-INF/jarjar/") and fn.endswith(".jar"):
                        new_info.compress_type = zipfile.ZIP_STORED
                    else:
                        new_info.compress_type = info.compress_type
                    new_info.external_attr = info.external_attr
                    new_info.comment = info.comment
                    new_info.extra = info.extra
                    new_info.create_system = info.create_system
                    if fn in patched:
                        zout.writestr(new_info, patched[fn])
                    elif fn == marker:
                        zout.writestr(new_info, helper_bytes)
                    else:
                        zout.writestr(new_info, zin.read(fn))
                    written.add(fn)
                if marker not in written:
                    new_info = zipfile.ZipInfo(marker, date_time=FIXED_DT)
                    new_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(new_info, helper_bytes)
        os.replace(tmp_jar, jar_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave D4 performance patcher for NaturesAura & Fzzy-Effects")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=None)
    ap.add_argument("pos_jar", nargs="?", type=Path, default=None)
    args = ap.parse_args()

    jar_path = args.jar or args.pos_jar
    if jar_path is None or not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        kind, already = _detect_kind(zf)

    if kind is None:
        print(f"ERROR: Not NaturesAura-Suite or Fzzy-Effects-Suite: {jar_path}", file=sys.stderr)
        return 2

    if args.check:
        if already:
            print(f"ALREADY_PATCHED ({kind}): {jar_path.name}")
            return 0
        print(f"UNPATCHED ({kind}): {jar_path.name}")
        return 1

    if already:
        print(f"NOOP (already patched, {kind}): {jar_path.name}")
        return 0

    _apply_jar(jar_path, kind)
    print(f"PATCHED ({kind}): {jar_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
