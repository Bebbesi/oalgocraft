#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Nourished-Suite-26.4.jar (SRV-6).

Fixes P2 DEBUG log spam observed on 2026-12-27 (21,794 lines / 14.9 MB in 2h):
  In dev/marie/framework/handler/SourceApplicationPipeline.process:
    1. MarieCore.LOGGER.debug("[MarieLib] total: adding {} for {} (multiplier {} not applied to total)", ...)
    2. MarieCore.LOGGER.debug("{} applied {} -> {}", ...)

  Replaces both Logger.debug(String, Object...) calls with static helper
  oalgo$debugFiltered(Logger, String, Object...) which suppresses the log when:
    - args[1] is "block.minecraft.air" or "item.minecraft.air", OR
    - args[0] is Float == 0.0f (zero total addition).
  Real non-air, non-zero food/source applications still log normally at DEBUG level.

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter(COMPUTE_MAXS) with explicit
F_NEW frames (no COMPUTE_FRAMES), CheckClassAdapter + BasicVerifier, fixed ZIP timestamps
(2025, 1, 1, 0, 0, 0), ZIP_STORED preserved for META-INF/jarjar/*.jar, and atomic replacement.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\log27-staged\Nourished-Suite-26.4.jar")
FIXED_ZIP_TIME = (2025, 1, 1, 0, 0, 0)
TARGET_CLASS = "dev/marie/framework/handler/SourceApplicationPipeline.class"

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchLog27NourishedLog {
    private static final String OWNER = "dev/marie/framework/handler/SourceApplicationPipeline";
    private static final String TARGET_METHOD = "process";
    private static final String HELPER_NAME = "oalgo$debugFiltered";
    private static final String HELPER_DESC = "(Lorg/slf4j/Logger;Ljava/lang/String;[Ljava/lang/Object;)V";

    private static final String FMT_TOTAL =
            "[MarieLib] total: adding {} for {} (multiplier {} not applied to total)";
    private static final String FMT_APPLIED =
            "{} applied {} -> {}";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchLog27NourishedLog <check|apply> <in.class> <out.class>");
            System.exit(2);
        }
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (TARGET_METHOD.equals(mn.name)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("ERROR: method not found: " + TARGET_METHOD);
            System.exit(2);
        }

        List<MethodInsnNode> unpatched = new ArrayList<>();
        int alreadyCount = 0;

        // Track the most recent LDC matching FMT_TOTAL or FMT_APPLIED before each debug call.
        String activeFmt = null;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                if (FMT_TOTAL.equals(s) || FMT_APPLIED.equals(s)) {
                    activeFmt = s;
                }
            } else if (insn instanceof MethodInsnNode mi) {
                if (activeFmt != null
                        && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && "org/slf4j/Logger".equals(mi.owner)
                        && "debug".equals(mi.name)
                        && "(Ljava/lang/String;[Ljava/lang/Object;)V".equals(mi.desc)) {
                    unpatched.add(mi);
                    activeFmt = null;
                } else if (activeFmt != null
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && OWNER.equals(mi.owner)
                        && HELPER_NAME.equals(mi.name)
                        && HELPER_DESC.equals(mi.desc)) {
                    alreadyCount++;
                    activeFmt = null;
                }
            }
        }

        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if (HELPER_NAME.equals(mn.name) && HELPER_DESC.equals(mn.desc)) {
                hasHelper = true;
                break;
            }
        }

        if (unpatched.isEmpty() && alreadyCount == 0) {
            System.err.println("ERROR: target debug log sites not found in " + TARGET_METHOD);
            System.exit(2);
        }

        boolean alreadyPatched = unpatched.isEmpty() && alreadyCount == 2 && hasHelper;
        if (checkOnly) {
            System.out.println(alreadyPatched ? "PATCHED" : "UNPATCHED");
            System.exit(alreadyPatched ? 0 : 1);
        }

        if (alreadyPatched) {
            Files.write(outPath, raw);
            System.out.println("ALREADY_PATCHED");
            return;
        }

        if (unpatched.size() + alreadyCount != 2) {
            System.err.println("ERROR: expected 2 debug sites, found unpatched="
                    + unpatched.size() + " already=" + alreadyCount);
            System.exit(2);
        }

        for (MethodInsnNode mi : unpatched) {
            mi.setOpcode(Opcodes.INVOKESTATIC);
            mi.owner = OWNER;
            mi.name = HELPER_NAME;
            mi.desc = HELPER_DESC;
            mi.itf = false;
        }
        if (!hasHelper) {
            addDebugFilteredHelper(cn);
        }

        byte[] outBytes = writeAndVerify(cn);
        Files.write(outPath, outBytes);
        System.out.println("PATCHED_OK sites=" + unpatched.size());
    }

    private static void addDebugFilteredHelper(ClassNode cn) {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                HELPER_NAME,
                HELPER_DESC,
                null,
                null);
        Label lLog = new Label();
        Label lCheckZero = new Label();

        m.visitCode();
        // if (args == null || args.length < 2) goto lLog;
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitJumpInsn(Opcodes.IFNULL, lLog);
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitInsn(Opcodes.ARRAYLENGTH);
        m.visitInsn(Opcodes.ICONST_2);
        m.visitJumpInsn(Opcodes.IF_ICMPLT, lLog);

        // Object target = args[1];
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitInsn(Opcodes.ICONST_1);
        m.visitInsn(Opcodes.AALOAD);
        m.visitVarInsn(Opcodes.ASTORE, 3);

        // if ("block.minecraft.air".equals(target) || "item.minecraft.air".equals(target)) return;
        m.visitLdcInsn("block.minecraft.air");
        m.visitVarInsn(Opcodes.ALOAD, 3);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false);
        m.visitJumpInsn(Opcodes.IFEQ, lCheckZero);
        m.visitInsn(Opcodes.RETURN);

        m.visitLabel(lCheckZero);
        m.visitFrame(
                Opcodes.F_NEW,
                4,
                new Object[] {
                        "org/slf4j/Logger",
                        "java/lang/String",
                        "[Ljava/lang/Object;",
                        "java/lang/Object"
                },
                0,
                new Object[0]);
        m.visitLdcInsn("item.minecraft.air");
        m.visitVarInsn(Opcodes.ALOAD, 3);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false);
        Label lCheckFloat = new Label();
        m.visitJumpInsn(Opcodes.IFEQ, lCheckFloat);
        m.visitInsn(Opcodes.RETURN);

        // Object first = args[0]; if (first instanceof Float && ((Float) first).floatValue() == 0.0f) return;
        m.visitLabel(lCheckFloat);
        m.visitFrame(
                Opcodes.F_NEW,
                4,
                new Object[] {
                        "org/slf4j/Logger",
                        "java/lang/String",
                        "[Ljava/lang/Object;",
                        "java/lang/Object"
                },
                0,
                new Object[0]);
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitInsn(Opcodes.ICONST_0);
        m.visitInsn(Opcodes.AALOAD);
        m.visitVarInsn(Opcodes.ASTORE, 4);
        m.visitVarInsn(Opcodes.ALOAD, 4);
        m.visitTypeInsn(Opcodes.INSTANCEOF, "java/lang/Float");
        m.visitJumpInsn(Opcodes.IFEQ, lLog);
        m.visitVarInsn(Opcodes.ALOAD, 4);
        m.visitTypeInsn(Opcodes.CHECKCAST, "java/lang/Float");
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false);
        m.visitInsn(Opcodes.FCONST_0);
        m.visitInsn(Opcodes.FCMPL);
        m.visitJumpInsn(Opcodes.IFNE, lLog);
        m.visitInsn(Opcodes.RETURN);

        // logger.debug(format, args);
        m.visitLabel(lLog);
        m.visitFrame(
                Opcodes.F_NEW,
                3,
                new Object[] {
                        "org/slf4j/Logger",
                        "java/lang/String",
                        "[Ljava/lang/Object;"
                },
                0,
                new Object[0]);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitMethodInsn(
                Opcodes.INVOKEINTERFACE,
                "org/slf4j/Logger",
                "debug",
                "(Ljava/lang/String;[Ljava/lang/Object;)V",
                true);
        m.visitInsn(Opcodes.RETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
        cn.methods.add(m);
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassReader cr = new ClassReader(out);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        ClassNode verified = new ClassNode();
        cr.accept(verified, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : verified.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            analyzer.analyze(verified.name, mn);
        }
        return out;
    }
}
"""


def compile_patcher(tmp: Path, javac: str, asm_cp: str) -> None:
    src = tmp / "PatchLog27NourishedLog.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def run_class_op(mode: str, class_bytes: bytes, tmp: Path, java: str, asm_cp: str) -> tuple[int, bytes, str]:
    in_file = tmp / "in.class"
    out_file = tmp / "out.class"
    in_file.write_bytes(class_bytes)
    cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
    res = subprocess.run(
        [java, "-cp", cp, "PatchLog27NourishedLog", mode, str(in_file), str(out_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    out_bytes = out_file.read_bytes() if out_file.exists() else b""
    return res.returncode, out_bytes, (res.stdout + res.stderr).strip()


def check_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"MISSING_CLASS: {TARGET_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        raw = zf.read(TARGET_CLASS)
    with tempfile.TemporaryDirectory(prefix="nourish_log27_chk_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        rc, _, msg = run_class_op("check", raw, tmp, java, asm_cp)
        print(f"{jar_path.name}: {msg}")
        return rc


def apply_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="nourish_log27_apply_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        with zipfile.ZipFile(jar_path, "r") as zin:
            if TARGET_CLASS not in zin.namelist():
                print(f"MISSING_CLASS: {TARGET_CLASS} in {jar_path}", file=sys.stderr)
                return 2
            raw = zin.read(TARGET_CLASS)
            rc, patched_bytes, msg = run_class_op("apply", raw, tmp, java, asm_cp)
            if rc != 0:
                print(f"ERROR patching {jar_path.name}: {msg}", file=sys.stderr)
                return rc
            if msg == "ALREADY_PATCHED":
                print(f"{jar_path.name}: ALREADY_PATCHED (no rewrite)")
                return 0

            out_jar = tmp / jar_path.name
            with zipfile.ZipFile(out_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                seen: set[str] = set()
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name) or name in seen:
                        continue
                    seen.add(name)
                    is_stored = (
                        name.endswith("/")
                        or info.compress_type == zipfile.ZIP_STORED
                        or (name.startswith("META-INF/jarjar/") and name.endswith(".jar"))
                    )
                    new_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    new_info.compress_type = zipfile.ZIP_STORED if is_stored else zipfile.ZIP_DEFLATED
                    new_info.external_attr = info.external_attr
                    data = patched_bytes if name == TARGET_CLASS else zin.read(name)
                    zout.writestr(new_info, data)

        verify_zip_integrity(out_jar)
        atomic_replace(out_jar, jar_path)
        print(f"{jar_path.name}: {msg} sha256={sha256_file(jar_path)}")
        return 0


def self_test() -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="nourish_log27_selftest_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)

        synth_dir = tmp / "synth_src"
        synth_cls = tmp / "synth_cls"
        synth_dir.mkdir()
        synth_cls.mkdir()

        # Minimal org.slf4j.Logger stub + synthetic SourceApplicationPipeline
        (synth_dir / "Logger.java").write_text(
            r"""
package org.slf4j;
public interface Logger {
    void debug(String format, Object... arguments);
}
""",
            encoding="utf-8",
        )
        (synth_dir / "SourceApplicationPipeline.java").write_text(
            r"""
package dev.marie.framework.handler;
import org.slf4j.Logger;
public final class SourceApplicationPipeline {
    public static void process(Logger logger, float total, String itemDesc, String playerName, Object data) {
        logger.debug(
                "[MarieLib] total: adding {} for {} (multiplier {} not applied to total)",
                new Object[] { Float.valueOf(total), itemDesc, Float.valueOf(1.0f) });
        logger.debug(
                "{} applied {} -> {}",
                new Object[] { playerName, itemDesc, data });
    }
}
""",
            encoding="utf-8",
        )

        res = subprocess.run(
            [
                javac,
                "-d",
                str(synth_cls),
                str(synth_dir / "Logger.java"),
                str(synth_dir / "SourceApplicationPipeline.java"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"synth javac failed:\n{res.stdout}\n{res.stderr}"

        jar1 = tmp / "test1.jar"
        jar2 = tmp / "test2.jar"
        nested_payload = b"PK\x05\x06" + b"\x00" * 18
        for j in (jar1, jar2):
            with zipfile.ZipFile(j, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(zipfile.ZipInfo(TARGET_CLASS, date_time=FIXED_ZIP_TIME), (synth_cls / TARGET_CLASS).read_bytes())
                zf.writestr(zipfile.ZipInfo("org/slf4j/Logger.class", date_time=FIXED_ZIP_TIME), (synth_cls / "org/slf4j/Logger.class").read_bytes())
                ji = zipfile.ZipInfo("META-INF/jarjar/dummy.jar", date_time=FIXED_ZIP_TIME)
                ji.compress_type = zipfile.ZIP_STORED
                zf.writestr(ji, nested_payload)

        assert check_jar(jar1) == 1, "unpatched jar must fail check (rc=1)"
        assert apply_jar(jar1) == 0, "apply1 failed"
        h1 = sha256_file(jar1)
        assert check_jar(jar1) == 0, "patched jar must pass check (rc=0)"
        assert apply_jar(jar1) == 0, "idempotent apply failed"
        h1_idem = sha256_file(jar1)
        assert h1 == h1_idem, "not idempotent"
        assert apply_jar(jar2) == 0, "apply2 failed"
        h2 = sha256_file(jar2)
        assert h1 == h2, "not deterministic"

        with zipfile.ZipFile(jar1, "r") as zf:
            ji = zf.getinfo("META-INF/jarjar/dummy.jar")
            assert ji.compress_type == zipfile.ZIP_STORED, "META-INF/jarjar/*.jar must stay ZIP_STORED"
            assert ji.date_time == FIXED_ZIP_TIME, f"Unexpected date_time: {ji.date_time}"

        # Runtime behavioral test
        runner = tmp / "RuntimeTest.java"
        runner.write_text(
            r"""
import dev.marie.framework.handler.SourceApplicationPipeline;
import java.util.ArrayList;
import java.util.List;
import org.slf4j.Logger;
public final class RuntimeTest {
    public static void main(String[] args) {
        List<String> logged = new ArrayList<>();
        Logger logger = (fmt, arguments) -> logged.add(fmt + "|" + arguments[0] + "|" + arguments[1]);
        // Air + 0.0f -> both suppressed
        SourceApplicationPipeline.process(logger, 0.0f, "block.minecraft.air", "Steve", "Data");
        if (!logged.isEmpty()) throw new AssertionError("Expected air/0.0 to be suppressed: " + logged);
        // Non-air + 0.0f -> total suppressed, applied logged
        SourceApplicationPipeline.process(logger, 0.0f, "item.minecraft.apple", "Steve", "Data");
        if (logged.size() != 1 || !logged.get(0).startsWith("{} applied")) {
            throw new AssertionError("Expected only applied log for non-air 0.0: " + logged);
        }
        logged.clear();
        // Non-air + 4.0f -> both logged
        SourceApplicationPipeline.process(logger, 4.0f, "item.minecraft.apple", "Steve", "Data");
        if (logged.size() != 2) {
            throw new AssertionError("Expected 2 logs for real apple: " + logged);
        }
        System.out.println("RUNTIME_TEST_OK");
    }
}
""",
            encoding="utf-8",
        )
        cp = f"{jar1};{tmp}" if sys.platform == "win32" else f"{jar1}:{tmp}"
        res = subprocess.run([javac, "-cp", str(jar1), "-d", str(tmp), str(runner)], capture_output=True, text=True)
        assert res.returncode == 0, f"runner javac failed:\n{res.stdout}\n{res.stderr}"
        res = subprocess.run([java, "-cp", cp, "RuntimeTest"], capture_output=True, text=True)
        assert res.returncode == 0 and "RUNTIME_TEST_OK" in res.stdout, f"RuntimeTest failed:\n{res.stdout}\n{res.stderr}"

        print(f"SELF_TEST_PASS IDEM=True DET=True NEG=True RUNTIME=True sha256={h1}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.check:
        return check_jar(args.jar)
    return apply_jar(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
