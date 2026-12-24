#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 Wave B5 performance patcher for Storage-Addons-Suite-26.4.jar (#3148):
1. com/tom/storagemod/inventory/MultiInventoryAccess$MultiChangeTracker:
   - Replaces both List.parallelStream() callsites with List.stream() (eliminates ForkJoinPool
     contention on server storage ticks; zero StackMapTable changes).
2. com/tom/storagemod/OalgoStorageRegexCache (injected helper):
   - Bounded ConcurrentHashMap<String, Pattern> (cap 512) caching Pattern.compile(s, CASE_INSENSITIVE)
     with Pattern.quote fallback for AbstractStorageTerminalScreen#buildPattern.
   - Pre-compiled static final Patterns for splitPipe("\\|"), splitSpace(" "), splitComma(","),
     and splitEquals("=").
3. com/tom/storagemod/screen/AbstractStorageTerminalScreen:
   - Delegates buildPattern(String) to OalgoStorageRegexCache.buildPattern(String).
   - Replaces String.split("\\|") and String.split(" ") with pre-compiled Pattern splits.
4. com/jaquadro/minecraft/storagedrawers/client/model/PlatformDecoratedModel$PlatformDecoratedItemModel:
   - Replaces String.split(",") and String.split("=") in update(...) with pre-compiled Pattern splits.

OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS; preserves ZIP_STORED on
META-INF/jarjar/*.jar entries; deterministic timestamps; atomic rewrite.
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

MARKER_CACHE = "com/tom/storagemod/OalgoStorageRegexCache.class"
TARGET_TRACKER = "com/tom/storagemod/inventory/MultiInventoryAccess$MultiChangeTracker.class"
TARGET_SCREEN = "com/tom/storagemod/screen/AbstractStorageTerminalScreen.class"
TARGET_MODEL = "com/jaquadro/minecraft/storagedrawers/client/model/PlatformDecoratedModel$PlatformDecoratedItemModel.class"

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


HELPER_JAVA = r"""
package com.tom.storagemod;

import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;

public final class OalgoStorageRegexCache {
    private static final int MAX_ENTRIES = 512;
    private static final ConcurrentHashMap<String, Pattern> PATTERN_CACHE = new ConcurrentHashMap<>();
    private static final Pattern PIPE = Pattern.compile("\\|");
    private static final Pattern SPACE = Pattern.compile(" ");
    private static final Pattern COMMA = Pattern.compile(",");
    private static final Pattern EQUALS = Pattern.compile("=");

    private OalgoStorageRegexCache() {}

    public static Pattern buildPattern(String query) {
        if (query == null) {
            return null;
        }
        Pattern cached = PATTERN_CACHE.get(query);
        if (cached != null) {
            return cached;
        }
        Pattern compiled;
        try {
            compiled = Pattern.compile(query, Pattern.CASE_INSENSITIVE);
        } catch (Throwable t1) {
            try {
                compiled = Pattern.compile(Pattern.quote(query), Pattern.CASE_INSENSITIVE);
            } catch (Throwable t2) {
                return null;
            }
        }
        if (PATTERN_CACHE.size() >= MAX_ENTRIES) {
            PATTERN_CACHE.clear();
        }
        PATTERN_CACHE.putIfAbsent(query, compiled);
        return compiled;
    }

    public static String[] splitPipe(String s) {
        return PIPE.split(s, 0);
    }

    public static String[] splitSpace(String s) {
        return SPACE.split(s, 0);
    }

    public static String[] splitComma(String s) {
        return COMMA.split(s, 0);
    }

    public static String[] splitEquals(String s) {
        return EQUALS.split(s, 0);
    }
}
"""

PATCHER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class StorageAddonsWaveB5Patcher {
    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] bytes = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if ("tracker".equals(mode)) {
            patchTracker(cn);
        } else if ("screen".equals(mode)) {
            patchScreen(cn);
        } else if ("model".equals(mode)) {
            patchModel(cn);
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
    }

    private static void patchTracker(ClassNode cn) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && "parallelStream".equals(mi.name)
                        && "()Ljava/util/stream/Stream;".equals(mi.desc)) {
                    mi.name = "stream";
                    replaced++;
                }
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("No parallelStream found in " + cn.name);
        }
    }

    private static void patchScreen(ClassNode cn) {
        boolean patchedBuild = false;
        int splits = 0;
        for (MethodNode mn : cn.methods) {
            if ("buildPattern".equals(mn.name) && "(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "com/tom/storagemod/OalgoStorageRegexCache",
                        "buildPattern",
                        mn.desc,
                        false));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                patchedBuild = true;
                continue;
            }
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode mi
                        && "java/lang/String".equals(mi.owner)
                        && "split".equals(mi.name)
                        && "(Ljava/lang/String;)[Ljava/lang/String;".equals(mi.desc)
                        && mi.getPrevious() instanceof LdcInsnNode ldc
                        && ldc.cst instanceof String pat) {
                    String helperMethod = null;
                    if ("\\|".equals(pat)) helperMethod = "splitPipe";
                    else if (" ".equals(pat)) helperMethod = "splitSpace";
                    if (helperMethod != null) {
                        mn.instructions.remove(ldc);
                        mn.instructions.set(mi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC,
                                "com/tom/storagemod/OalgoStorageRegexCache",
                                helperMethod,
                                "(Ljava/lang/String;)[Ljava/lang/String;",
                                false));
                        splits++;
                    }
                }
                insn = next;
            }
        }
        if (!patchedBuild || splits < 2) {
            throw new IllegalStateException("AbstractStorageTerminalScreen patch failed: build=" + patchedBuild + " splits=" + splits);
        }
    }

    private static void patchModel(ClassNode cn) {
        int splits = 0;
        for (MethodNode mn : cn.methods) {
            if (!"update".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode mi
                        && "java/lang/String".equals(mi.owner)
                        && "split".equals(mi.name)
                        && "(Ljava/lang/String;)[Ljava/lang/String;".equals(mi.desc)
                        && mi.getPrevious() instanceof LdcInsnNode ldc
                        && ldc.cst instanceof String pat) {
                    String helperMethod = null;
                    if (",".equals(pat)) helperMethod = "splitComma";
                    else if ("=".equals(pat)) helperMethod = "splitEquals";
                    if (helperMethod != null) {
                        mn.instructions.remove(ldc);
                        mn.instructions.set(mi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC,
                                "com/tom/storagemod/OalgoStorageRegexCache",
                                helperMethod,
                                "(Ljava/lang/String;)[Ljava/lang/String;",
                                false));
                        splits++;
                    }
                }
                insn = next;
            }
        }
        if (splits < 2) {
            throw new IllegalStateException("PlatformDecoratedItemModel patch failed: splits=" + splits);
        }
    }
}
"""


def _is_patched(zf: zipfile.ZipFile) -> tuple[bool, bool]:
    names = set(zf.namelist())
    if not (TARGET_TRACKER in names and TARGET_SCREEN in names and TARGET_MODEL in names):
        return False, False
    return True, MARKER_CACHE in names


def _apply_jar(jar_path: Path) -> None:
    asm_jars = _find_asm_jars()
    javac = _find_jdk_bin("javac")
    java_bin = _find_jdk_bin("java")
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        helper_src = td / "com" / "tom" / "storagemod" / "OalgoStorageRegexCache.java"
        helper_src.parent.mkdir(parents=True, exist_ok=True)
        helper_src.write_text(HELPER_JAVA.strip() + "\n", encoding="utf-8")
        helper_out = td / "helper_out"
        helper_out.mkdir(parents=True, exist_ok=True)
        subprocess.run([javac, "--release", "25", "-g:none", "-d", str(helper_out), str(helper_src)], check=True)
        helper_bytes = (helper_out / MARKER_CACHE).read_bytes()

        patcher_src = td / "StorageAddonsWaveB5Patcher.java"
        patcher_src.write_text(PATCHER_JAVA.strip() + "\n", encoding="utf-8")
        cp_compile = os.pathsep.join(asm_jars)
        subprocess.run([javac, "--release", "25", "-cp", cp_compile, "-d", str(td), str(patcher_src)], check=True)
        cp_run = os.pathsep.join([str(td), *asm_jars])

        with zipfile.ZipFile(jar_path, "r") as zin:
            patched: dict[str, bytes] = {}
            for mode, entry in (
                ("tracker", TARGET_TRACKER),
                ("screen", TARGET_SCREEN),
                ("model", TARGET_MODEL),
            ):
                in_f = td / f"{mode}_in.class"
                out_f = td / f"{mode}_out.class"
                in_f.write_bytes(zin.read(entry))
                subprocess.run([java_bin, "-cp", cp_run, "StorageAddonsWaveB5Patcher", mode, str(in_f), str(out_f)], check=True)
                patched[entry] = out_f.read_bytes()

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
                    elif fn == MARKER_CACHE:
                        zout.writestr(new_info, helper_bytes)
                    else:
                        zout.writestr(new_info, zin.read(fn))
                    written.add(fn)
                if MARKER_CACHE not in written:
                    new_info = zipfile.ZipInfo(MARKER_CACHE, date_time=FIXED_DT)
                    new_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(new_info, helper_bytes)
        os.replace(tmp_jar, jar_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave B5 performance patcher for Storage-Addons-Suite-26.4.jar")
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
        is_target, already = _is_patched(zf)

    if not is_target:
        print(f"ERROR: Not Storage-Addons-Suite-26.4.jar: {jar_path}", file=sys.stderr)
        return 2

    if args.check:
        if already:
            print(f"ALREADY_PATCHED: {jar_path.name}")
            return 0
        print(f"UNPATCHED: {jar_path.name}")
        return 1

    if already:
        print(f"NOOP (already patched): {jar_path.name}")
        return 0

    _apply_jar(jar_path)
    print(f"PATCHED: {jar_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
