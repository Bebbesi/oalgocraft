#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Nourished-Suite-26.4.jar.

Root cause:
  During mod loading, `dev.marie.framework.compat.ModCompat` loads 17 Tier 1 built-in
  compat entries from `data/nourished/compat/compat_registry.json`. During datapack reload,
  Nourished loads 35 `data/nourished/nourished/compat/*.json` definitions via
  `CompatRegistrationDelegate.registerCompatEntry` -> `ModCompat.registerExternal(...)`
  (followed by registering each definition's nutrition source mappings). Twelve of those
  entries overlap Tier 1 or sibling JSONs (`tough_as_nails`, `sereneseasons`,
  `pamhc2foodcore` x2, `cold_sweat`, `legendarysurvivaloverhaul`, `herbsandharvest`,
  `farmersdelight`, `croptopia`, `pamhc2crops`, `endersdelight`, `peakstamina`), logging
  `[MarieLib] Skipping duplicate compat entry for: {}` 12x per boot/reload in `debug.log`
  (and `resolveRuntimeData` keeps the same message at INFO level).

Fix:
  In `dev/marie/framework/compat/ModCompat.class`:
    - Keep duplicate-entry deduplication and all downstream `CompatRegistrationDelegate`
      source-mapping registrations completely intact.
    - Redirect both `[MarieLib] Skipping duplicate compat entry for: {}` logging sites
      (`registerExternal` and `resolveRuntimeData`) from `Logger.{debug|info|warn}` to
      synthetic helper `oalgo$traceDuplicateCompat(Lorg/slf4j/Logger;Ljava/lang/String;Ljava/lang/Object;)V`,
      which logs at TRACE level only when `logger.isTraceEnabled()`.
    - Remains 100% compatible with `patch_swarm_v25_nourished_26_4.py --check` (zero `Logger.info`
      calls remain on the duplicate message).
    - Preserves all original labels, branches, and StackMapTable frames in both methods.

Uses OW2 ASM 9.x (`ClassReader` flags `0` — never `EXPAND_FRAMES` — and
`ClassWriter(cr, COMPUTE_MAXS)` — never `COMPUTE_FRAMES` — verified by `CheckClassAdapter`,
`BasicVerifier`, and binary duplicate-member scan).

Usage:
  python port/tools/patch_marielib_dup_compat_spam_26_4.py --check <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_marielib_dup_compat_spam_26_4.py --apply <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_marielib_dup_compat_spam_26_4.py --self-test [jar_or_mods_dir] [--asm-dir DIR]

Exit codes:
  --check:     0 already patched, 1 unpatched, 2 invalid jar or unexpected bytecode
  --apply:     0 patched or already patched, 2 error
  --self-test: 0 all checks and JVM unit tests passed, 1 failure
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

JAR_NAME = "Nourished-Suite-26.4.jar"
TARGET_CLASS = "dev/marie/framework/compat/ModCompat.class"

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchMarieLibDupCompatSpam {
    private static final String OWNER = "dev/marie/framework/compat/ModCompat";
    private static final String MSG = "[MarieLib] Skipping duplicate compat entry for: {}";
    private static final String SLF4J_LOGGER = "org/slf4j/Logger";
    private static final String SLF4J_LOG1_DESC = "(Ljava/lang/String;Ljava/lang/Object;)V";

    private static final String HELPER_NAME = "oalgo$traceDuplicateCompat";
    private static final String HELPER_DESC =
            "(Lorg/slf4j/Logger;Ljava/lang/String;Ljava/lang/Object;)V";

    private static final String[][] TARGET_METHODS = {
        {"registerExternal", "(Ldev/marie/framework/compat/CompatDefinition;)V"},
        {"resolveRuntimeData", "(Ljava/util/Map;)V"},
    };

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static void verifyNoDuplicateMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            String key = fn.name + ":" + fn.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + key);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            String key = mn.name + mn.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + key);
            }
        }
    }

    private static void verifyBytecode(byte[] bytes) {
        ClassNode vcn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        verifyNoDuplicateMembers(vcn);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                        "BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static MethodNode buildTraceHelper() {
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                HELPER_NAME,
                HELPER_DESC,
                null,
                null
        );
        InsnList il = helper.instructions;
        LabelNode lDone = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                SLF4J_LOGGER,
                "isTraceEnabled",
                "()Z",
                true
        ));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                SLF4J_LOGGER,
                "trace",
                SLF4J_LOG1_DESC,
                true
        ));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        return helper;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchMarieLibDupCompatSpam <check|apply> <in.class> <out.class>");
            System.exit(2);
        }
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        byte[] raw = Files.readAllBytes(Path.of(args[1]));
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (!OWNER.equals(cn.name)) {
            System.err.println("ERROR: unexpected class name: " + cn.name);
            System.exit(2);
        }

        List<MethodInsnNode> unpatchedSites = new ArrayList<>();
        int patchedCount = 0;

        for (String[] spec : TARGET_METHODS) {
            MethodNode mn = findMethod(cn, spec[0], spec[1]);
            if (mn == null) {
                System.err.println("ERROR: missing method " + spec[0] + spec[1]);
                System.exit(2);
            }
            int methodUnpatched = 0;
            int methodPatched = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && MSG.equals(ldc.cst)) {
                    AbstractInsnNode q = n.getNext();
                    for (int k = 0; k < 8 && q != null; k++, q = q.getNext()) {
                        if (q instanceof MethodInsnNode mi) {
                            if (mi.getOpcode() == Opcodes.INVOKEINTERFACE
                                    && SLF4J_LOGGER.equals(mi.owner)
                                    && SLF4J_LOG1_DESC.equals(mi.desc)
                                    && ("debug".equals(mi.name) || "info".equals(mi.name) || "warn".equals(mi.name))) {
                                unpatchedSites.add(mi);
                                methodUnpatched++;
                                break;
                            }
                            if (mi.getOpcode() == Opcodes.INVOKESTATIC
                                    && OWNER.equals(mi.owner)
                                    && HELPER_NAME.equals(mi.name)
                                    && HELPER_DESC.equals(mi.desc)) {
                                patchedCount++;
                                methodPatched++;
                                break;
                            }
                        }
                    }
                }
            }
            if ((methodUnpatched + methodPatched) != 1) {
                System.err.println("ERROR: expected 1 duplicate-compat log site in " + spec[0]
                        + ", found unpatched=" + methodUnpatched + " patched=" + methodPatched);
                System.exit(2);
            }
        }

        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_DESC) != null;
        boolean alreadyPatched = unpatchedSites.isEmpty()
                && patchedCount == TARGET_METHODS.length
                && hasHelper;

        if (checkOnly) {
            System.out.println(alreadyPatched ? "PATCHED" : "UNPATCHED");
            System.exit(alreadyPatched ? 0 : 1);
        }

        if (alreadyPatched) {
            Files.write(Path.of(args[2]), raw);
            System.out.println("ALREADY_PATCHED");
            return;
        }

        for (MethodInsnNode mi : unpatchedSites) {
            mi.setOpcode(Opcodes.INVOKESTATIC);
            mi.owner = OWNER;
            mi.name = HELPER_NAME;
            mi.desc = HELPER_DESC;
            mi.itf = false;
        }
        if (!hasHelper) {
            cn.methods.add(buildTraceHelper());
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytecode(out);
        Files.write(Path.of(args[2]), out);
        System.out.println("PATCHED_OK");
    }
}
"""

JAVA_SYNTHETIC_STUBS: dict[str, str] = {
    "org/slf4j/Logger.java": r"""
package org.slf4j;
public interface Logger {
    boolean isTraceEnabled();
    void trace(String format, Object arg);
    void debug(String format, Object arg);
    void info(String format, Object arg);
    void warn(String format, Object arg);
    void info(String msg);
    void debug(String msg);
    void warn(String msg);
    void error(String msg, Throwable t);
    void error(String format, Object arg1, Object arg2);
    void warn(String format, Object arg1, Object arg2);
    void info(String format, Object arg1, Object arg2);
    void debug(String format, Object arg1, Object arg2);
}
""",
    "dev/marie/framework/core/MarieCore.java": r"""
package dev.marie.framework.core;
import org.slf4j.Logger;
public final class MarieCore {
    public static Logger LOGGER;
}
""",
    "dev/marie/framework/compat/CompatDefinition.java": r"""
package dev.marie.framework.compat;
public final class CompatDefinition {
    private final String modId;
    public CompatDefinition(String modId) { this.modId = modId; }
    public String getModId() { return modId; }
}
""",
    "dev/marie/framework/compat/ConflictBehavior.java": r"""
package dev.marie.framework.compat;
public final class ConflictBehavior {
    public static final ConflictBehavior NONE = new ConflictBehavior();
}
""",
    "com/google/gson/Gson.java": r"""
package com.google.gson;
public final class Gson {}
""",
    "com/google/gson/GsonBuilder.java": r"""
package com.google.gson;
public final class GsonBuilder {
    public Gson create() { return new Gson(); }
}
""",
}

JAVA_SYNTHETIC_UNPATCHED = r"""
package dev.marie.framework.compat;
import java.util.LinkedHashMap;
import java.util.Map;
import dev.marie.framework.core.MarieCore;
import org.slf4j.Logger;

public final class ModCompat {
    private static final Logger LOGGER = MarieCore.LOGGER;
    private static final Map<String, Object> ENTRIES_BY_MODID = new LinkedHashMap<>();

    public static void registerExternal(CompatDefinition definition) {
        if (ENTRIES_BY_MODID.containsKey(definition.getModId())) {
            LOGGER.debug("[MarieLib] Skipping duplicate compat entry for: {}", definition.getModId());
            return;
        }
        ENTRIES_BY_MODID.put(definition.getModId(), definition);
        LOGGER.info("[MarieLib] Registered external compat entry: {}", definition.getModId());
    }

    private static void resolveRuntimeData(Map<String, Object> merged) {
        for (Map.Entry<String, Object> e : merged.entrySet()) {
            String modId = e.getKey();
            if (ENTRIES_BY_MODID.containsKey(modId)) {
                LOGGER.info("[MarieLib] Skipping duplicate compat entry for: {}", modId);
                continue;
            }
            ENTRIES_BY_MODID.put(modId, e.getValue());
        }
    }
}
"""

JAVA_RUNTIME_UNIT_TEST = r"""
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.LinkedHashMap;
import java.util.Map;
import dev.marie.framework.compat.CompatDefinition;
import dev.marie.framework.compat.ModCompat;
import dev.marie.framework.core.MarieCore;
import org.slf4j.Logger;

public final class TestMarieLibDupCompatSpam {
    private static final class RecordingLogger implements Logger {
        boolean traceEnabled;
        int traceCalls;
        int debugCalls;
        int infoCalls;
        int warnCalls;
        Object lastArg;

        @Override public boolean isTraceEnabled() { return traceEnabled; }
        @Override public void trace(String f, Object a) { traceCalls++; lastArg = a; }
        @Override public void debug(String f, Object a) { debugCalls++; lastArg = a; }
        @Override public void info(String f, Object a) { infoCalls++; lastArg = a; }
        @Override public void warn(String f, Object a) { warnCalls++; lastArg = a; }
        @Override public void info(String m) { infoCalls++; }
        @Override public void debug(String m) { debugCalls++; }
        @Override public void warn(String m) { warnCalls++; }
        @Override public void error(String m, Throwable t) {}
        @Override public void error(String f, Object a1, Object a2) {}
        @Override public void warn(String f, Object a1, Object a2) { warnCalls++; }
        @Override public void info(String f, Object a1, Object a2) { infoCalls++; }
        @Override public void debug(String f, Object a1, Object a2) { debugCalls++; }
    }

    private static void check(boolean cond, String msg) {
        if (!cond) throw new AssertionError(msg);
    }

    public static void main(String[] args) throws Throwable {
        RecordingLogger rec = new RecordingLogger();
        MarieCore.LOGGER = rec;

        MethodHandles.Lookup lookup = MethodHandles.privateLookupIn(
                ModCompat.class, MethodHandles.lookup());
        MethodHandle helper = lookup.findStatic(
                ModCompat.class,
                "oalgo$traceDuplicateCompat",
                MethodType.methodType(void.class, Logger.class, String.class, Object.class));

        rec.traceEnabled = false;
        helper.invokeExact((Logger) rec, "[MarieLib] Skipping duplicate compat entry for: {}", (Object) "farmersdelight");
        check(rec.traceCalls == 0 && rec.debugCalls == 0 && rec.infoCalls == 0,
                "duplicate compat must be silent when trace disabled");

        rec.traceEnabled = true;
        helper.invokeExact((Logger) rec, "[MarieLib] Skipping duplicate compat entry for: {}", (Object) "sereneseasons");
        check(rec.traceCalls == 1 && "sereneseasons".equals(rec.lastArg),
                "duplicate compat must log at trace when enabled");

        // Null logger safety
        helper.invokeExact((Logger) null, "[MarieLib] Skipping duplicate compat entry for: {}", (Object) "pamhc2foodcore");

        if (args.length > 0 && "full".equals(args[0])) {
            rec.traceEnabled = false;
            rec.traceCalls = 0;
            rec.debugCalls = 0;
            rec.infoCalls = 0;

            // First registration logs INFO once
            ModCompat.registerExternal(new CompatDefinition("farmersdelight"));
            check(rec.infoCalls == 1 && rec.debugCalls == 0 && rec.traceCalls == 0,
                    "new external entry must still register and log INFO");

            // Duplicate registration in registerExternal is silent at DEBUG/INFO
            ModCompat.registerExternal(new CompatDefinition("farmersdelight"));
            check(rec.infoCalls == 1 && rec.debugCalls == 0 && rec.traceCalls == 0,
                    "duplicate registerExternal must not emit debug/info");

            // Duplicate registration in resolveRuntimeData is also silent at INFO/DEBUG
            MethodHandle resolve = lookup.findStatic(
                    ModCompat.class, "resolveRuntimeData", MethodType.methodType(void.class, Map.class));
            Map<String, Object> merged = new LinkedHashMap<>();
            merged.put("farmersdelight", "dup");
            resolve.invokeExact(merged);
            check(rec.infoCalls == 1 && rec.debugCalls == 0 && rec.traceCalls == 0,
                    "duplicate resolveRuntimeData must not emit info/debug");

            // With trace enabled, both sites emit TRACE
            rec.traceEnabled = true;
            ModCompat.registerExternal(new CompatDefinition("farmersdelight"));
            resolve.invokeExact(merged);
            check(rec.traceCalls == 2 && rec.debugCalls == 0 && rec.infoCalls == 1,
                    "both sites must emit trace when trace is enabled");
        }

        System.out.println("UNIT_TESTS=PASS");
    }
}
"""


def resolve_jar(path: Path) -> Path:
    if path.is_dir():
        candidate = path / JAR_NAME
        if candidate.is_file():
            return candidate
        raise FileNotFoundError(f"{JAR_NAME} not found in directory: {path}")
    if path.is_file():
        return path
    raise FileNotFoundError(f"JAR not found: {path}")


def verify_nested_jars(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            low = info.filename.lower()
            if low.startswith("meta-inf/jarjar/") and low.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(info.filename)
    return bad


def _run_asm(mode: str, raw_class: bytes, asm_cp: str) -> tuple[int, bytes, str]:
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="marielib_dup_asm_") as td:
        tmp = Path(td)
        src = tmp / "PatchMarieLibDupCompatSpam.java"
        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        in_cls.write_bytes(raw_class)

        res_c = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(tmp), str(src)],
            capture_output=True,
            text=True,
        )
        if res_c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{res_c.stdout}\n{res_c.stderr}")

        res_r = subprocess.run(
            [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchMarieLibDupCompatSpam", mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        out_bytes = out_cls.read_bytes() if out_cls.is_file() else b""
        combined = (res_r.stdout + res_r.stderr).strip()
        return res_r.returncode, out_bytes, combined


def check_jar(jar_path: Path, asm_cp: str) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"ERROR: missing {TARGET_CLASS} in {jar_path.name}", file=sys.stderr)
            return 2
        raw = zf.read(TARGET_CLASS)
    rc, _, msg = _run_asm("check", raw, asm_cp)
    print(f"CHECK {jar_path.name}: {msg or rc}")
    return rc


def apply_jar(jar_path: Path, asm_cp: str) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            raise KeyError(f"Missing {TARGET_CLASS} in {jar_path.name}")
        raw = zf.read(TARGET_CLASS)
    rc, patched, msg = _run_asm("apply", raw, asm_cp)
    if rc != 0:
        raise RuntimeError(f"ASM apply failed ({rc}): {msg}")
    if msg == "ALREADY_PATCHED":
        return False, msg

    tmp_jar = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate ZIP entry in {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = patched if info.filename == TARGET_CLASS else zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                low = info.filename.lower()
                if low.startswith("meta-inf/jarjar/") and low.endswith(".jar"):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = info.compress_type
                write_zip_entry(zout, out_info, data)
        verify_zip_integrity(tmp_jar)
        bad_jij = verify_nested_jars(tmp_jar)
        if bad_jij:
            raise RuntimeError(f"Non-ZIP_STORED nested jars: {bad_jij}")
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()
    return True, msg


def run_runtime_unit_tests(patched_class_bytes: bytes, full_mode: bool) -> str:
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="marielib_dup_ut_") as td:
        tmp = Path(td)
        src_root = tmp / "src"
        classes_dir = tmp / "classes"
        classes_dir.mkdir(parents=True, exist_ok=True)
        java_files: list[str] = []
        for rel, content in JAVA_SYNTHETIC_STUBS.items():
            p = src_root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            java_files.append(str(p))

        res_stubs = subprocess.run([javac, "-d", str(classes_dir), *java_files], capture_output=True, text=True)
        if res_stubs.returncode != 0:
            raise RuntimeError(f"stub javac failed:\n{res_stubs.stdout}\n{res_stubs.stderr}")

        target_out = classes_dir / TARGET_CLASS
        target_out.parent.mkdir(parents=True, exist_ok=True)
        target_out.write_bytes(patched_class_bytes)

        test_src = tmp / "TestMarieLibDupCompatSpam.java"
        test_src.write_text(JAVA_RUNTIME_UNIT_TEST, encoding="utf-8")
        res_test_c = subprocess.run(
            [javac, "-cp", str(classes_dir), "-d", str(classes_dir), str(test_src)],
            capture_output=True,
            text=True,
        )
        if res_test_c.returncode != 0:
            raise RuntimeError(f"test javac failed:\n{res_test_c.stdout}\n{res_test_c.stderr}")

        cmd = [java, "-Xverify:all", "-cp", str(classes_dir), "TestMarieLibDupCompatSpam"]
        if full_mode:
            cmd.append("full")
        res_run = subprocess.run(cmd, capture_output=True, text=True)
        if res_run.returncode != 0:
            raise RuntimeError(f"runtime test failed:\n{res_run.stdout}\n{res_run.stderr}")
        return res_run.stdout.strip()


def build_synthetic_jar(out_jar: Path) -> None:
    javac, _ = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="marielib_dup_syn_") as td:
        tmp = Path(td)
        src_root = tmp / "src"
        classes_dir = tmp / "classes"
        classes_dir.mkdir(parents=True, exist_ok=True)
        java_files: list[str] = []
        for rel, content in JAVA_SYNTHETIC_STUBS.items():
            p = src_root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            java_files.append(str(p))
        target_java = src_root / TARGET_CLASS.replace(".class", ".java")
        target_java.parent.mkdir(parents=True, exist_ok=True)
        target_java.write_text(JAVA_SYNTHETIC_UNPATCHED, encoding="utf-8")
        java_files.append(str(target_java))

        res_c = subprocess.run([javac, "-d", str(classes_dir), *java_files], capture_output=True, text=True)
        if res_c.returncode != 0:
            raise RuntimeError(f"synthetic javac failed:\n{res_c.stdout}\n{res_c.stderr}")
        with zipfile.ZipFile(out_jar, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(TARGET_CLASS, (classes_dir / TARGET_CLASS).read_bytes())


def self_test(jar: Path | None, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory(prefix="marielib_dup_st_") as td:
        tmp = Path(td)
        syn_jar = tmp / "synthetic.jar"
        build_synthetic_jar(syn_jar)
        source_jar = syn_jar if jar is None else jar

        first = tmp / "first.jar"
        second = tmp / "second.jar"
        neg = tmp / "neg.jar"
        shutil.copy2(source_jar, first)
        shutil.copy2(source_jar, second)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        rc_pre = check_jar(first, asm_cp)
        changed1, log1 = apply_jar(first, asm_cp)
        digest1 = sha256_file(first)
        rc_post = check_jar(first, asm_cp)
        changed2, log2 = apply_jar(first, asm_cp)
        idempotent = (not changed2) and (sha256_file(first) == digest1)

        apply_jar(second, asm_cp)
        deterministic = sha256_file(second) == digest1

        neg_rc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--check", str(neg)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ).returncode

        with zipfile.ZipFile(source_jar, "r") as old, zipfile.ZipFile(first, "r") as new:
            expected_names = [n for n in old.namelist() if not is_signature_entry(n)]
            same_names = expected_names == new.namelist()
            other_diff = [
                n for n in expected_names
                if n != TARGET_CLASS and old.read(n) != new.read(n)
            ]
            no_sigs = not any(is_signature_entry(n) for n in new.namelist())
            bad_jij = verify_nested_jars(first)
            bad_zip = new.testzip()
            patched_bytes = new.read(TARGET_CLASS)

        if jar is None:
            ut_out = run_runtime_unit_tests(patched_bytes, full_mode=True)
        else:
            apply_jar(syn_jar, asm_cp)
            with zipfile.ZipFile(syn_jar, "r") as sz:
                syn_out = run_runtime_unit_tests(sz.read(TARGET_CLASS), full_mode=True)
            real_out = run_runtime_unit_tests(patched_bytes, full_mode=False)
            ut_out = f"SYN={syn_out} REAL={real_out}"
        ut_ok = "UNIT_TESTS=PASS" in ut_out and (jar is None or "REAL=UNIT_TESTS=PASS" in ut_out)

        print(f"APPLY_1: {log1} | APPLY_2: {log2} | {ut_out}")
        print(
            f"SELF_TEST: pre={rc_pre} post={rc_post} changed={changed1} IDEM={idempotent} "
            f"DET={deterministic} NEG_RC={neg_rc} UNIT_OK={ut_ok} names={same_names} "
            f"other_diff={len(other_diff)} no_sigs={no_sigs} bad_jij={bad_jij} testzip={bad_zip}"
        )
        ok = (
            rc_pre in (0, 1)
            and rc_post == 0
            and idempotent
            and deterministic
            and neg_rc == 2
            and ut_ok
            and same_names
            and not other_diff
            and no_sigs
            and not bad_jij
            and bad_zip is None
        )
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff already patched; never modifies jar")
    mode.add_argument("--apply", action="store_true", help="Apply patch atomically in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run idempotency, determinism, and JVM unit tests")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("jar", nargs="?", type=Path, help=f"Path to {JAR_NAME} or mods directory")
    args = parser.parse_args()

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
        if args.self_test:
            target = resolve_jar(args.jar) if args.jar is not None else None
            return self_test(target, asm_cp)

        if args.jar is None:
            parser.error("jar argument is required for --check and --apply")
        jar_path = resolve_jar(args.jar)

        if args.check:
            return check_jar(jar_path, asm_cp)

        changed, log = apply_jar(jar_path, asm_cp)
        print(f"APPLY {jar_path.name}: {'PATCHED' if changed else 'ALREADY_APPLIED'} ({log})")
        return 0
    except (FileNotFoundError, KeyError, zipfile.BadZipFile, RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
