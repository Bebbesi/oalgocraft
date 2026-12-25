#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Redirected-Suite-26.4.jar (TxniLib cleanup & regex caching).

Fixes:
- `toni/lib/config/TomlLite.key(String)`: replaces per-call `String.matches("[A-Za-z0-9_-]+")`
  (which compiles a regex Pattern on every call) with zero-alloc ASCII loop `OalgoTomlHelper.isBareKey`.
- `toni/lib/config/TomlLite.parse(String)`: replaces per-call `String.split("\\r?\\n", -1)`
  with precompiled `Pattern` via `OalgoTomlHelper.splitLines`.
- `toni/lib/config/ConfigBase.{save,read,registerAll}`: routes raw `System.err`/`System.out`
  prints through `TxniLib.LOG.{error,warn}`.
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

from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Redirected-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASSES = (
    "toni/lib/config/TomlLite.class",
    "toni/lib/config/ConfigBase.class",
)
HELPER_CLASS = "toni/lib/config/OalgoTomlHelper.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.regex.Pattern;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchRedirected {
    private static final String HELPER = "toni/lib/config/OalgoTomlHelper";
    private static final String TXNILIB = "toni/lib/TxniLib";
    private static final String LOGGER = "org/apache/logging/log4j/Logger";

    private static byte[] buildHelper() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, HELPER, null, "java/lang/Object", null);
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "LINE_SPLIT", "Ljava/util/regex/Pattern;", null, null).visitEnd();

        // <clinit>
        MethodVisitor clinit = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.visitCode();
        clinit.visitLdcInsn("\\r?\\n");
        clinit.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, HELPER, "LINE_SPLIT", "Ljava/util/regex/Pattern;");
        clinit.visitInsn(Opcodes.RETURN);
        clinit.visitMaxs(0, 0);
        clinit.visitEnd();

        // <init>
        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        // public static String[] splitLines(String s)
        MethodVisitor split = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "splitLines", "(Ljava/lang/String;)[Ljava/lang/String;", null, null);
        split.visitCode();
        split.visitFieldInsn(Opcodes.GETSTATIC, HELPER, "LINE_SPLIT", "Ljava/util/regex/Pattern;");
        split.visitVarInsn(Opcodes.ALOAD, 0);
        split.visitInsn(Opcodes.ICONST_M1);
        split.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern", "split", "(Ljava/lang/CharSequence;I)[Ljava/lang/String;", false);
        split.visitInsn(Opcodes.ARETURN);
        split.visitMaxs(0, 0);
        split.visitEnd();

        // public static boolean isBareKey(String s)
        MethodVisitor bare = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isBareKey", "(Ljava/lang/String;)Z", null, null);
        bare.visitCode();
        Label lLoop = new Label();
        Label lOkChar = new Label();
        Label lFalse = new Label();
        Label lTrue = new Label();
        bare.visitVarInsn(Opcodes.ALOAD, 0);
        bare.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false);
        bare.visitVarInsn(Opcodes.ISTORE, 1);
        bare.visitVarInsn(Opcodes.ILOAD, 1);
        bare.visitJumpInsn(Opcodes.IFEQ, lFalse);
        bare.visitInsn(Opcodes.ICONST_0);
        bare.visitVarInsn(Opcodes.ISTORE, 2);
        bare.visitLabel(lLoop);
        bare.visitFrame(Opcodes.F_NEW, 3, new Object[]{"java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        bare.visitVarInsn(Opcodes.ILOAD, 2);
        bare.visitVarInsn(Opcodes.ILOAD, 1);
        bare.visitJumpInsn(Opcodes.IF_ICMPGE, lTrue);
        bare.visitVarInsn(Opcodes.ALOAD, 0);
        bare.visitVarInsn(Opcodes.ILOAD, 2);
        bare.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "charAt", "(I)C", false);
        bare.visitVarInsn(Opcodes.ISTORE, 3);
        // A-Z
        bare.visitVarInsn(Opcodes.ILOAD, 3);
        bare.visitIntInsn(Opcodes.BIPUSH, 'A');
        Label lCheckLower = new Label();
        bare.visitJumpInsn(Opcodes.IF_ICMPLT, lCheckLower);
        bare.visitVarInsn(Opcodes.ILOAD, 3);
        bare.visitIntInsn(Opcodes.BIPUSH, 'Z');
        bare.visitJumpInsn(Opcodes.IF_ICMPLE, lOkChar);
        // a-z
        bare.visitLabel(lCheckLower);
        bare.visitFrame(Opcodes.F_NEW, 4, new Object[]{"java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        bare.visitVarInsn(Opcodes.ILOAD, 3);
        bare.visitIntInsn(Opcodes.BIPUSH, 'a');
        Label lCheckDigit = new Label();
        bare.visitJumpInsn(Opcodes.IF_ICMPLT, lCheckDigit);
        bare.visitVarInsn(Opcodes.ILOAD, 3);
        bare.visitIntInsn(Opcodes.BIPUSH, 'z');
        bare.visitJumpInsn(Opcodes.IF_ICMPLE, lOkChar);
        // 0-9
        bare.visitLabel(lCheckDigit);
        bare.visitFrame(Opcodes.F_NEW, 4, new Object[]{"java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        bare.visitVarInsn(Opcodes.ILOAD, 3);
        bare.visitIntInsn(Opcodes.BIPUSH, '0');
        Label lCheckOther = new Label();
        bare.visitJumpInsn(Opcodes.IF_ICMPLT, lCheckOther);
        bare.visitVarInsn(Opcodes.ILOAD, 3);
        bare.visitIntInsn(Opcodes.BIPUSH, '9');
        bare.visitJumpInsn(Opcodes.IF_ICMPLE, lOkChar);
        // _ or -
        bare.visitLabel(lCheckOther);
        bare.visitFrame(Opcodes.F_NEW, 4, new Object[]{"java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        bare.visitVarInsn(Opcodes.ILOAD, 3);
        bare.visitIntInsn(Opcodes.BIPUSH, '_');
        bare.visitJumpInsn(Opcodes.IF_ICMPEQ, lOkChar);
        bare.visitVarInsn(Opcodes.ILOAD, 3);
        bare.visitIntInsn(Opcodes.BIPUSH, '-');
        bare.visitJumpInsn(Opcodes.IF_ICMPNE, lFalse);
        bare.visitLabel(lOkChar);
        bare.visitFrame(Opcodes.F_NEW, 4, new Object[]{"java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        bare.visitIincInsn(2, 1);
        bare.visitJumpInsn(Opcodes.GOTO, lLoop);
        bare.visitLabel(lTrue);
        bare.visitFrame(Opcodes.F_NEW, 3, new Object[]{"java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        bare.visitInsn(Opcodes.ICONST_1);
        bare.visitInsn(Opcodes.IRETURN);
        bare.visitLabel(lFalse);
        bare.visitFrame(Opcodes.F_NEW, 1, new Object[]{"java/lang/String"}, 0, new Object[]{});
        bare.visitInsn(Opcodes.ICONST_0);
        bare.visitInsn(Opcodes.IRETURN);
        bare.visitMaxs(0, 0);
        bare.visitEnd();

        cw.visitEnd();
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        return out;
    }

    private static void verifyBytes(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassNode(), true), ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + cn.name + "." + mn.name + mn.desc, e);
            }
        }
    }

    private static boolean patchTomlLite(ClassNode cn, boolean checkOnly) {
        int pending = 0;
        for (MethodNode mn : cn.methods) {
            if ("key".equals(mn.name) && "(Ljava/lang/String;)Ljava/lang/String;".equals(mn.desc)) {
                for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "java/lang/String".equals(min.owner) && "matches".equals(min.name)
                        && "(Ljava/lang/String;)Z".equals(min.desc)) {
                        AbstractInsnNode prev = min.getPrevious();
                        if (prev instanceof LdcInsnNode ldc && "[A-Za-z0-9_-]+".equals(ldc.cst)) {
                            pending++;
                            if (!checkOnly) {
                                mn.instructions.remove(prev);
                                mn.instructions.set(min, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "isBareKey", "(Ljava/lang/String;)Z", false));
                            }
                        }
                    }
                }
            } else if ("parse".equals(mn.name) && "(Ljava/lang/String;)Ljava/util/Map;".equals(mn.desc)) {
                for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "java/lang/String".equals(min.owner) && "split".equals(min.name)
                        && "(Ljava/lang/String;I)[Ljava/lang/String;".equals(min.desc)) {
                        AbstractInsnNode p1 = min.getPrevious();
                        AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null;
                        if (p1 != null && p1.getOpcode() == Opcodes.ICONST_M1 && p2 instanceof LdcInsnNode ldc
                            && ("\r?\n".equals(ldc.cst) || "\\r?\\n".equals(ldc.cst))) {
                            pending++;
                            if (!checkOnly) {
                                mn.instructions.remove(p2);
                                mn.instructions.remove(p1);
                                mn.instructions.set(min, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "splitLines", "(Ljava/lang/String;)[Ljava/lang/String;", false));
                            }
                        }
                    }
                }
            }
        }
        return pending > 0;
    }

    private static boolean patchConfigBase(ClassNode cn, boolean checkOnly) {
        int pending = 0;
        for (MethodNode mn : cn.methods) {
            boolean isSaveOrRead = "save".equals(mn.name) || "read".equals(mn.name);
            boolean isRegAll = "registerAll".equals(mn.name);
            if (!isSaveOrRead && !isRegAll) continue;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETSTATIC && "java/lang/System".equals(fin.owner)) {
                    boolean err = "err".equals(fin.name) && isSaveOrRead;
                    boolean out = "out".equals(fin.name) && isRegAll;
                    if (!err && !out) continue;
                    // Find matching PrintStream.println(String)
                    AbstractInsnNode cur = fin.getNext();
                    int depth = 1;
                    while (cur != null) {
                        if (cur instanceof MethodInsnNode min && "java/io/PrintStream".equals(min.owner)
                            && "println".equals(min.name) && "(Ljava/lang/String;)V".equals(min.desc)) {
                            pending++;
                            if (!checkOnly) {
                                mn.instructions.set(fin, new FieldInsnNode(Opcodes.GETSTATIC, TXNILIB, "LOG", "L" + LOGGER + ";"));
                                mn.instructions.set(min, new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, err ? "error" : "warn", "(Ljava/lang/String;)V", true));
                            }
                            break;
                        }
                        cur = cur.getNext();
                        depth++;
                        if (depth > 20) break;
                    }
                }
            }
        }
        return pending > 0;
    }

    private static boolean isTomlPatched(ClassNode cn) {
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode min && HELPER.equals(min.owner)) hits++;
            }
        }
        return hits >= 2;
    }

    private static boolean isConfigPatched(ClassNode cn) {
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof FieldInsnNode fin && TXNILIB.equals(fin.owner) && "LOG".equals(fin.name)) hits++;
            }
        }
        return hits >= 3;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        byte[] tomlBytes = Files.readAllBytes(inDir.resolve("toni/lib/config/TomlLite.class"));
        byte[] cfgBytes = Files.readAllBytes(inDir.resolve("toni/lib/config/ConfigBase.class"));

        ClassNode tomlCn = new ClassNode();
        new ClassReader(tomlBytes).accept(tomlCn, ClassReader.EXPAND_FRAMES);
        ClassNode cfgCn = new ClassNode();
        new ClassReader(cfgBytes).accept(cfgCn, ClassReader.EXPAND_FRAMES);

        boolean tomlPending = patchTomlLite(tomlCn, true);
        boolean cfgPending = patchConfigBase(cfgCn, true);
        boolean tomlAlready = isTomlPatched(tomlCn);
        boolean cfgAlready = isConfigPatched(cfgCn);

        if ("--check".equals(mode)) {
            if (!tomlPending && !cfgPending && tomlAlready && cfgAlready) {
                System.out.println("PATCHED (pending=0, already=2)");
                System.exit(0);
            } else if (tomlPending || cfgPending) {
                System.out.println("UNPATCHED (tomlPending=" + tomlPending + ", cfgPending=" + cfgPending + ")");
                System.exit(1);
            } else {
                System.out.println("UNEXPECTED (tomlAlready=" + tomlAlready + ", cfgAlready=" + cfgAlready + ")");
                System.exit(2);
            }
        }

        boolean changed = false;
        if (tomlPending) {
            patchTomlLite(tomlCn, false);
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            tomlCn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyBytes(out);
            Files.createDirectories(outDir.resolve("toni/lib/config"));
            Files.write(outDir.resolve("toni/lib/config/TomlLite.class"), out);
            changed = true;
        }
        if (cfgPending) {
            patchConfigBase(cfgCn, false);
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cfgCn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyBytes(out);
            Files.createDirectories(outDir.resolve("toni/lib/config"));
            Files.write(outDir.resolve("toni/lib/config/ConfigBase.class"), out);
            changed = true;
        }
        if (changed) {
            byte[] h = buildHelper();
            Files.createDirectories(outDir.resolve("toni/lib/config"));
            Files.write(outDir.resolve(HELPER + ".class"), h);
            System.out.println("APPLIED (toml=" + tomlPending + ", cfg=" + cfgPending + ")");
        } else if (tomlAlready && cfgAlready) {
            System.out.println("ALREADY_PATCHED");
        } else {
            throw new IllegalStateException("Neither pending nor already patched!");
        }
    }
}
"""


def run_helper(jar_path: Path, mode: str) -> tuple[int, str, dict[str, bytes]]:
    asm_jars = find_asm_paths()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        src = work / "PatchRedirected.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            for rel in TARGET_CLASSES:
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
        subprocess.run([javac, "-cp", cp, "-d", str(work), str(src)], check=True)
        proc = subprocess.run(
            [java, "-cp", f"{work}{os.pathsep}{cp}", "PatchRedirected", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        msg = (proc.stdout + proc.stderr).strip()
        repls: dict[str, bytes] = {}
        if proc.returncode == 0 and mode == "--apply":
            for p in sorted(out_dir.rglob("*.class")):
                repls[p.relative_to(out_dir).as_posix()] = p.read_bytes()
        return proc.returncode, msg, repls


def write_jar_with_additions(jar_path: Path, repls: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry: {info.filename}")
                seen.add(info.filename)
                data = repls.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.compress_type = info.compress_type
                out_info.comment = info.comment
                out_info.extra = b""
                zout.writestr(out_info, data, compress_type=info.compress_type)
            for name in sorted(repls):
                if name not in seen:
                    out_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, repls[name], compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def apply_jar(jar_path: Path) -> str:
    rc, msg, repls = run_helper(jar_path, "--apply")
    if rc != 0:
        raise RuntimeError(f"Failed ({rc}): {msg}")
    if repls:
        write_jar_with_additions(jar_path, repls)
    return msg


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        c1 = work / "c1.jar"
        c2 = work / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        m1 = apply_jar(c1)
        h1 = sha256_file(c1)
        rc_chk, m_chk, _ = run_helper(c1, "--check")
        m2 = apply_jar(c1)
        h2 = sha256_file(c1)
        apply_jar(c2)
        h3 = sha256_file(c2)
        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()
        # Negative check: corrupt TomlLite missing from expected pattern
        neg_ok = False
        try:
            neg = work / "neg.jar"
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
                for info in zin.infolist():
                    data = zin.read(info.filename)
                    if info.filename == "toni/lib/config/TomlLite.class":
                        data = data.replace(b"[A-Za-z0-9_-]+", b"[A-Za-z0-9_-]*")
                    zout.writestr(info, data)
            rc_neg, _, _ = run_helper(neg, "--check")
            neg_ok = rc_neg != 0
        except Exception:
            neg_ok = False
        idem = (h1 == h2) and ("ALREADY_PATCHED" in m2)
        det = h1 == h3
        print(f"SELF_TEST r1={m1} chk=({rc_chk},{m_chk}) r2={m2} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz}")
        if not (rc_chk == 0 and idem and det and neg_ok and tz is None):
            sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        self_test(args.jar)
    elif args.apply:
        msg = apply_jar(args.jar)
        print(f"{msg} SHA256={sha256_file(args.jar)} SIZE={args.jar.stat().st_size}")
    else:
        rc, msg, _ = run_helper(args.jar, "--check")
        print(msg)
        sys.exit(rc)


if __name__ == "__main__":
    main()
