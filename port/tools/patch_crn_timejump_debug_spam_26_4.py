#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar.

Root cause:
  `de.mrjulsen.crn.core.RailwayBackend.handleTimeJump()` compares the transformed world time
  against a 1-tick-per-tick expectation (`expectedTransformedTime += 1`). With custom day/night
  cycle rates (`dayRate != 1.0`, `nightRate != 1.0`), `Math.abs(delta)` reaches `200` ticks
  every 10-30 seconds. While `TrainManager.getInstance().shiftTimes(delta)` must still run to
  keep train timetables synchronized, the `< 1200` tick branch unconditionally calls
  `CreateRailwaysNavigator.LOGGER.debug("[{}] World time jumped by {} ticks. All timestamps have been corrected.", ...)`
  (and boxes `Long.valueOf(delta)`), flooding `debug.log` 200+ times per hour indefinitely.

Fix:
  In `de/mrjulsen/crn/core/RailwayBackend.class`:
    - Keep `TrainManager.getInstance().shiftTimes(delta)`, `expectedTransformedTime = currentTime`,
      and the `>= 1200L` `LOGGER.info(...)` branch (real `/time set` or sleep jumps) intact.
    - Replace `Long.valueOf(delta)` + `Logger.debug(String, Object, Object)` in the `< 1200L`
      branch with synthetic helper
      `oalgo$traceSmallTimeJump(Lorg/slf4j/Logger;Ljava/lang/String;Ljava/lang/Object;J)V`,
      which skips boxing and emits the message at TRACE level only when `logger.isTraceEnabled()`.
    - Preserves all original labels, branches, and StackMapTable frames in `handleTimeJump`.

Uses OW2 ASM 9.x (`ClassReader` flags `0` — never `EXPAND_FRAMES` — and
`ClassWriter(cr, COMPUTE_MAXS)` — never `COMPUTE_FRAMES` — verified by `CheckClassAdapter`,
`BasicVerifier`, and binary duplicate-member scan).

Usage:
  python port/tools/patch_crn_timejump_debug_spam_26_4.py --check <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_crn_timejump_debug_spam_26_4.py --apply <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_crn_timejump_debug_spam_26_4.py --self-test [jar_or_mods_dir] [--asm-dir DIR]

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

JAR_NAME = "Create-Suite-26.4.jar"
TARGET_CLASS = "de/mrjulsen/crn/core/RailwayBackend.class"

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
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

public final class PatchCrnTimeJumpDebugSpam {
    private static final String OWNER = "de/mrjulsen/crn/core/RailwayBackend";
    private static final String TARGET_METHOD = "handleTimeJump";
    private static final String TARGET_DESC = "()V";
    private static final String MSG =
            "[{}] World time jumped by {} ticks. All timestamps have been corrected.";
    private static final String SLF4J_LOGGER = "org/slf4j/Logger";
    private static final String SLF4J_LOG2_DESC =
            "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V";

    private static final String HELPER_NAME = "oalgo$traceSmallTimeJump";
    private static final String HELPER_DESC =
            "(Lorg/slf4j/Logger;Ljava/lang/String;Ljava/lang/Object;J)V";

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
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "java/lang/Long",
                "valueOf",
                "(J)Ljava/lang/Long;",
                false
        ));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                SLF4J_LOGGER,
                "trace",
                SLF4J_LOG2_DESC,
                true
        ));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        return helper;
    }

    private static Set<LabelNode> collectBranchTargets(MethodNode mn) {
        Set<LabelNode> targets = new HashSet<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode j) {
                targets.add(j.label);
            } else if (n instanceof org.objectweb.asm.tree.TableSwitchInsnNode ts) {
                targets.add(ts.dflt);
                targets.addAll(ts.labels);
            } else if (n instanceof org.objectweb.asm.tree.LookupSwitchInsnNode ls) {
                targets.add(ls.dflt);
                targets.addAll(ls.labels);
            }
        }
        if (mn.tryCatchBlocks != null) {
            for (org.objectweb.asm.tree.TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                targets.add(tcb.handler);
            }
        }
        return targets;
    }

    private static AbstractInsnNode prevRealInsn(AbstractInsnNode insn, Set<LabelNode> branchTargets) {
        AbstractInsnNode p = insn.getPrevious();
        while (p != null && p.getOpcode() < 0) {
            if (p instanceof FrameNode || (p instanceof LabelNode ln && branchTargets.contains(ln))) {
                return null;
            }
            p = p.getPrevious();
        }
        return p;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchCrnTimeJumpDebugSpam <check|apply> <in.class> <out.class>");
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

        MethodNode target = findMethod(cn, TARGET_METHOD, TARGET_DESC);
        if (target == null) {
            System.err.println("ERROR: missing method " + TARGET_METHOD + TARGET_DESC);
            System.exit(2);
        }

        Set<LabelNode> branchTargets = collectBranchTargets(target);
        int infoCount = 0;
        int debugCount = 0;
        int helperCount = 0;
        MethodInsnNode debugCall = null;
        MethodInsnNode boxCall = null;

        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && MSG.equals(ldc.cst)) {
                AbstractInsnNode q = n.getNext();
                for (int k = 0; k < 12 && q != null; k++, q = q.getNext()) {
                    if (q instanceof MethodInsnNode mi) {
                        if (mi.getOpcode() == Opcodes.INVOKEINTERFACE
                                && SLF4J_LOGGER.equals(mi.owner)
                                && SLF4J_LOG2_DESC.equals(mi.desc)) {
                            if ("info".equals(mi.name)) {
                                infoCount++;
                                break;
                            }
                            if ("debug".equals(mi.name)) {
                                AbstractInsnNode prev = prevRealInsn(mi, branchTargets);
                                if (!(prev instanceof MethodInsnNode)) {
                                    System.err.println("ERROR: expected Long.valueOf(J) immediately before Logger.debug");
                                    System.exit(2);
                                }
                                MethodInsnNode bm = (MethodInsnNode) prev;
                                if (bm.getOpcode() != Opcodes.INVOKESTATIC
                                        || !"java/lang/Long".equals(bm.owner)
                                        || !"valueOf".equals(bm.name)
                                        || !"(J)Ljava/lang/Long;".equals(bm.desc)) {
                                    System.err.println("ERROR: expected Long.valueOf(J) immediately before Logger.debug");
                                    System.exit(2);
                                }
                                debugCall = mi;
                                boxCall = bm;
                                debugCount++;
                                break;
                            }
                        }
                        if (mi.getOpcode() == Opcodes.INVOKESTATIC
                                && OWNER.equals(mi.owner)
                                && HELPER_NAME.equals(mi.name)
                                && HELPER_DESC.equals(mi.desc)) {
                            helperCount++;
                            break;
                        }
                    }
                }
            }
        }

        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_DESC) != null;
        if (infoCount != 1 || (debugCount + helperCount) != 1) {
            System.err.println("ERROR: unexpected RailwayBackend.handleTimeJump pattern: info="
                    + infoCount + " debug=" + debugCount + " helper=" + helperCount);
            System.exit(2);
        }

        boolean alreadyPatched = debugCount == 0 && helperCount == 1 && hasHelper;
        if (checkOnly) {
            System.out.println(alreadyPatched ? "PATCHED" : "UNPATCHED");
            System.exit(alreadyPatched ? 0 : 1);
        }

        if (alreadyPatched) {
            Files.write(Path.of(args[2]), raw);
            System.out.println("ALREADY_PATCHED");
            return;
        }

        if (debugCall != null && boxCall != null) {
            target.instructions.remove(boxCall);
            debugCall.setOpcode(Opcodes.INVOKESTATIC);
            debugCall.owner = OWNER;
            debugCall.name = HELPER_NAME;
            debugCall.desc = HELPER_DESC;
            debugCall.itf = false;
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
    void trace(String format, Object arg1, Object arg2);
    void debug(String format, Object arg1, Object arg2);
    void info(String format, Object arg1, Object arg2);
    void info(String format, Object arg);
    void warn(String format, Object arg);
    void error(String format, Object arg1, Object arg2);
    void debug(String format, Object... args);
    void error(String format, Object... args);
}
""",
    "de/mrjulsen/crn/CreateRailwaysNavigator.java": r"""
package de.mrjulsen.crn;
import org.slf4j.Logger;
public final class CreateRailwaysNavigator {
    public static Logger LOGGER;
}
""",
    "de/mrjulsen/crn/util/ModUtils.java": r"""
package de.mrjulsen.crn.util;
public final class ModUtils {
    public static long CURRENT_WORLD_TIME;
    public static long getTransformedWorldTime() { return CURRENT_WORLD_TIME; }
}
""",
    "de/mrjulsen/crn/core/TrainManager.java": r"""
package de.mrjulsen.crn.core;
public final class TrainManager {
    public static final TrainManager INSTANCE = new TrainManager();
    public long lastShift;
    public int shiftCount;
    public static TrainManager getInstance() { return INSTANCE; }
    public void shiftTimes(long delta) { lastShift = delta; shiftCount++; }
    public void loadNbt(Object tag) {}
    public void synchronizeWithWorld() {}
    public static void closeInstance() {}
}
""",
}

JAVA_SYNTHETIC_UNPATCHED = r"""
package de.mrjulsen.crn.core;
import de.mrjulsen.crn.CreateRailwaysNavigator;
import de.mrjulsen.crn.util.ModUtils;
public final class RailwayBackend {
    private static long expectedTransformedTime = Long.MIN_VALUE;
    private static void handleTimeJump() {
        long currentTime = ModUtils.getTransformedWorldTime();
        if (expectedTransformedTime == Long.MIN_VALUE) {
            expectedTransformedTime = currentTime;
            return;
        }
        expectedTransformedTime += 1L;
        long delta = currentTime - expectedTransformedTime;
        if (Math.abs(delta) >= 200L) {
            TrainManager.getInstance().shiftTimes(delta);
            expectedTransformedTime = currentTime;
            if (Math.abs(delta) >= 1200L) {
                CreateRailwaysNavigator.LOGGER.info(
                        "[{}] World time jumped by {} ticks. All timestamps have been corrected.",
                        "CRN Railway Backend",
                        Long.valueOf(delta)
                );
            } else {
                CreateRailwaysNavigator.LOGGER.debug(
                        "[{}] World time jumped by {} ticks. All timestamps have been corrected.",
                        "CRN Railway Backend",
                        Long.valueOf(delta)
                );
            }
        }
    }
}
"""

JAVA_RUNTIME_UNIT_TEST = r"""
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import de.mrjulsen.crn.CreateRailwaysNavigator;
import de.mrjulsen.crn.core.RailwayBackend;
import de.mrjulsen.crn.core.TrainManager;
import de.mrjulsen.crn.util.ModUtils;
import org.slf4j.Logger;

public final class TestCrnTimeJumpDebugSpam {
    private static final class RecordingLogger implements Logger {
        boolean traceEnabled;
        int traceCalls;
        int debugCalls;
        int infoCalls;
        Object lastArg2;

        @Override public boolean isTraceEnabled() { return traceEnabled; }
        @Override public void trace(String f, Object a1, Object a2) { traceCalls++; lastArg2 = a2; }
        @Override public void debug(String f, Object a1, Object a2) { debugCalls++; lastArg2 = a2; }
        @Override public void info(String f, Object a1, Object a2) { infoCalls++; lastArg2 = a2; }
        @Override public void info(String f, Object a) {}
        @Override public void warn(String f, Object a) {}
        @Override public void error(String f, Object a1, Object a2) {}
        @Override public void debug(String f, Object... args) { debugCalls++; }
        @Override public void error(String f, Object... args) {}
    }

    private static void check(boolean cond, String msg) {
        if (!cond) throw new AssertionError(msg);
    }

    public static void main(String[] args) throws Throwable {
        RecordingLogger rec = new RecordingLogger();
        CreateRailwaysNavigator.LOGGER = rec;

        MethodHandles.Lookup lookup = MethodHandles.privateLookupIn(
                RailwayBackend.class, MethodHandles.lookup());
        MethodHandle helper = lookup.findStatic(
                RailwayBackend.class,
                "oalgo$traceSmallTimeJump",
                MethodType.methodType(void.class, Logger.class, String.class, Object.class, long.class));

        rec.traceEnabled = false;
        helper.invokeExact((Logger) rec, "[{}] World time jumped by {} ticks.", (Object) "CRN", 200L);
        check(rec.traceCalls == 0 && rec.debugCalls == 0, "small jump must be silent when trace disabled");

        rec.traceEnabled = true;
        helper.invokeExact((Logger) rec, "[{}] World time jumped by {} ticks.", (Object) "CRN", -200L);
        check(rec.traceCalls == 1 && Long.valueOf(-200L).equals(rec.lastArg2), "small jump must log at trace when enabled");

        // Null logger safety
        helper.invokeExact((Logger) null, "[{}] World time jumped by {} ticks.", (Object) "CRN", 200L);

        // End-to-end handleTimeJump test (works on BOTH synthetic and real RailwayBackend!)
        rec.traceEnabled = false;
        rec.traceCalls = 0;
        rec.debugCalls = 0;
        rec.infoCalls = 0;
        TrainManager.INSTANCE.shiftCount = 0;
        MethodHandle setExp = lookup.findStaticSetter(
                RailwayBackend.class, "expectedTransformedTime", long.class);
        setExp.invokeExact(Long.MIN_VALUE);

        MethodHandle handle = lookup.findStatic(
                RailwayBackend.class, "handleTimeJump", MethodType.methodType(void.class));

        // Init tick
        ModUtils.CURRENT_WORLD_TIME = 1000L;
        handle.invokeExact();
        check(TrainManager.INSTANCE.shiftCount == 0, "init tick must not shift");

        // Small +200t jump -> shifts trains, zero debug/trace/info
        ModUtils.CURRENT_WORLD_TIME = 1201L;
        handle.invokeExact();
        check(TrainManager.INSTANCE.shiftCount == 1 && TrainManager.INSTANCE.lastShift == 200L, "must still shift +200t");
        check(rec.debugCalls == 0 && rec.traceCalls == 0 && rec.infoCalls == 0, "+200t must not emit debug/info");

        // Small -200t jump with trace enabled -> shifts trains, logs trace once
        rec.traceEnabled = true;
        ModUtils.CURRENT_WORLD_TIME = 1002L;
        handle.invokeExact();
        check(TrainManager.INSTANCE.shiftCount == 2 && TrainManager.INSTANCE.lastShift == -200L, "must still shift -200t");
        check(rec.debugCalls == 0 && rec.traceCalls == 1 && rec.infoCalls == 0, "-200t must emit trace only");

        // Large +2400t jump -> shifts trains AND still logs INFO
        ModUtils.CURRENT_WORLD_TIME = 3403L;
        handle.invokeExact();
        check(TrainManager.INSTANCE.shiftCount == 3 && TrainManager.INSTANCE.lastShift == 2400L, "must shift +2400t");
        check(rec.infoCalls == 1 && rec.debugCalls == 0, ">=1200t jump must still log INFO");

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
    with tempfile.TemporaryDirectory(prefix="crn_tj_asm_") as td:
        tmp = Path(td)
        src = tmp / "PatchCrnTimeJumpDebugSpam.java"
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
            [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchCrnTimeJumpDebugSpam", mode, str(in_cls), str(out_cls)],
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
    with tempfile.TemporaryDirectory(prefix="crn_tj_ut_") as td:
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

        test_src = tmp / "TestCrnTimeJumpDebugSpam.java"
        test_src.write_text(JAVA_RUNTIME_UNIT_TEST, encoding="utf-8")
        res_test_c = subprocess.run(
            [javac, "-cp", str(classes_dir), "-d", str(classes_dir), str(test_src)],
            capture_output=True,
            text=True,
        )
        if res_test_c.returncode != 0:
            raise RuntimeError(f"test javac failed:\n{res_test_c.stdout}\n{res_test_c.stderr}")

        cmd = [java, "-Xverify:all", "-cp", str(classes_dir), "TestCrnTimeJumpDebugSpam"]
        if full_mode:
            cmd.append("full")
        res_run = subprocess.run(cmd, capture_output=True, text=True)
        if res_run.returncode != 0:
            raise RuntimeError(f"runtime test failed:\n{res_run.stdout}\n{res_run.stderr}")
        return res_run.stdout.strip()


def build_synthetic_jar(out_jar: Path) -> None:
    javac, _ = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="crn_tj_syn_") as td:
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
    with tempfile.TemporaryDirectory(prefix="crn_tj_st_") as td:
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

        # Always run full end-to-end synthetic handleTimeJump test, and when testing a real JAR
        # also load & verify the real patched RailwayBackend class under -Xverify:all.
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
