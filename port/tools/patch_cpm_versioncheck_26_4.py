#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for CustomPlayerModels-26.4-0.6.28c.jar.

Fixes NPE -> ExceptionInInitializerError in `EditorGui.<clinit>` when NeoForge
`config/fml.toml` has `versionCheck = false`:
  - `com.tom.cpm.CustomPlayerModels.lambda$getVersionCheck$1(ModContainer)` calls
    `VersionChecker.getResult(mc.getModInfo()).changes()` without checking whether
    `VersionChecker.getResult(...)` returned `null`.
  - Guards the result: `if (res == null) return null; return res.changes();`
    (the caller `lambda$getVersionCheck$0` already wraps it in `Optional.map(...).orElse(Collections.emptyMap())`).

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(0)` (no COMPUTE_FRAMES,
no COMPUTE_MAXS), `CheckClassAdapter`, `BasicVerifier`, deterministic ZIP entries,
and atomic JAR replacement.
"""
from __future__ import annotations

import argparse
import shutil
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\CustomPlayerModels-26.4-0.6.28c.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASS = "com/tom/cpm/CustomPlayerModels.class"

JAVA_PATCHER = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchCpmVersionCheck {
    private static final String TARGET_METHOD = "lambda$getVersionCheck$1";
    private static final String TARGET_DESC = "(Lnet/neoforged/fml/ModContainer;)Ljava/util/Map;";
    private static final String MOD_CONTAINER = "net/neoforged/fml/ModContainer";
    private static final String VERSION_CHECKER = "net/neoforged/neoforge/common/VersionChecker";
    private static final String CHECK_RESULT = "net/neoforged/neoforge/common/VersionChecker$CheckResult";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchCpmVersionCheck <check|apply> <in.class> <out.class>");
            System.exit(2);
        }
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (TARGET_METHOD.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("ERROR: method not found: " + TARGET_METHOD + TARGET_DESC);
            System.exit(2);
        }

        boolean alreadyPatched = isPatched(target);
        if ("check".equals(mode)) {
            System.out.println(alreadyPatched ? "PATCHED" : "UNPATCHED");
            System.exit(alreadyPatched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        byte[] outBytes;
        if (alreadyPatched) {
            outBytes = raw;
            System.out.println("ALREADY_PATCHED");
        } else {
            outBytes = patchClass(raw);
            verifyBytecode(outBytes);
            System.out.println("PATCHED_OK");
        }
        Files.write(outPath, outBytes);
    }

    private static boolean isPatched(MethodNode mn) {
        boolean sawGetResult = false;
        boolean sawNullGuard = false;
        boolean sawChanges = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m) {
                if (VERSION_CHECKER.equals(m.owner) && "getResult".equals(m.name)) {
                    sawGetResult = true;
                } else if (CHECK_RESULT.equals(m.owner) && "changes".equals(m.name)) {
                    sawChanges = true;
                }
            } else if (sawGetResult && insn instanceof JumpInsnNode j) {
                int op = j.getOpcode();
                if (op == Opcodes.IFNONNULL || op == Opcodes.IFNULL) {
                    sawNullGuard = true;
                }
            }
        }
        return sawGetResult && sawNullGuard && sawChanges;
    }

    private static byte[] patchClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(0);
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                final MethodVisitor outMv = super.visitMethod(access, name, desc, sig, ex);
                if (!TARGET_METHOD.equals(name) || !TARGET_DESC.equals(desc)) {
                    return outMv;
                }
                return new MethodVisitor(Opcodes.ASM9, null) {
                    @Override
                    public void visitCode() {
                        outMv.visitCode();
                        Label lNonNull = new Label();
                        outMv.visitVarInsn(Opcodes.ALOAD, 0);
                        outMv.visitMethodInsn(
                                Opcodes.INVOKEVIRTUAL,
                                MOD_CONTAINER,
                                "getModInfo",
                                "()Lnet/neoforged/neoforgespi/language/IModInfo;",
                                false);
                        outMv.visitMethodInsn(
                                Opcodes.INVOKESTATIC,
                                VERSION_CHECKER,
                                "getResult",
                                "(Lnet/neoforged/neoforgespi/language/IModInfo;)L" + CHECK_RESULT + ";",
                                false);
                        outMv.visitInsn(Opcodes.DUP);
                        outMv.visitJumpInsn(Opcodes.IFNONNULL, lNonNull);
                        outMv.visitInsn(Opcodes.POP);
                        outMv.visitInsn(Opcodes.ACONST_NULL);
                        outMv.visitInsn(Opcodes.ARETURN);
                        outMv.visitLabel(lNonNull);
                        outMv.visitFrame(
                                Opcodes.F_FULL,
                                1,
                                new Object[] { MOD_CONTAINER },
                                1,
                                new Object[] { CHECK_RESULT });
                        outMv.visitMethodInsn(
                                Opcodes.INVOKEVIRTUAL,
                                CHECK_RESULT,
                                "changes",
                                "()Ljava/util/Map;",
                                false);
                        outMv.visitInsn(Opcodes.ARETURN);
                        outMv.visitMaxs(2, 1);
                        outMv.visitEnd();
                    }
                };
            }
        };
        cr.accept(cv, ClassReader.EXPAND_FRAMES);
        return cw.toByteArray();
    }

    private static void verifyBytecode(byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
            if (TARGET_METHOD.equals(mn.name) && TARGET_DESC.equals(mn.desc) && !isPatched(mn)) {
                throw new IllegalStateException("Post-patch check returned false");
            }
        }
    }
}
"""


def compile_patcher(tmp: Path, javac: Path, asm_cp: str) -> Path:
    src = tmp / "PatchCpmVersionCheck.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run(
        [str(javac), "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return tmp


def run_class_op(
    mode: str,
    class_bytes: bytes,
    tmp: Path,
    java: Path,
    asm_cp: str,
) -> tuple[int, bytes, str]:
    in_file = tmp / "in.class"
    out_file = tmp / "out.class"
    in_file.write_bytes(class_bytes)
    cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
    res = subprocess.run(
        [str(java), "-cp", cp, "PatchCpmVersionCheck", mode, str(in_file), str(out_file)],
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
    with tempfile.TemporaryDirectory(prefix="cpm_chk_") as td:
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
    with tempfile.TemporaryDirectory(prefix="cpm_apply_") as td:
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
                    new_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    new_info.compress_type = (
                        zipfile.ZIP_STORED if name.endswith("/") else zipfile.ZIP_DEFLATED
                    )
                    new_info.external_attr = info.external_attr
                    data = patched_bytes if name == TARGET_CLASS else zin.read(name)
                    zout.writestr(new_info, data)

        verify_zip_integrity(out_jar)
        atomic_replace(out_jar, jar_path)
        print(f"{jar_path.name}: PATCHED_OK sha256={sha256_file(jar_path)}")
        return 0


def self_test() -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="cpm_selftest_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        # Synthesize a minimal unpatched CustomPlayerModels class matching upstream bytecode
        synth_src = tmp / "MakeSynth.java"
        synth_src.write_text(
            r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.*;
public final class MakeSynth {
    public static void main(String[] args) throws Exception {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "com/tom/cpm/CustomPlayerModels", null, "java/lang/Object", null);
        MethodVisitor mv = cw.visitMethod(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "lambda$getVersionCheck$1",
                "(Lnet/neoforged/fml/ModContainer;)Ljava/util/Map;",
                null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/ModContainer",
                "getModInfo", "()Lnet/neoforged/neoforgespi/language/IModInfo;", false);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/common/VersionChecker",
                "getResult", "(Lnet/neoforged/neoforgespi/language/IModInfo;)Lnet/neoforged/neoforge/common/VersionChecker$CheckResult;", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/VersionChecker$CheckResult",
                "changes", "()Ljava/util/Map;", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(1, 1);
        mv.visitEnd();
        cw.visitEnd();
        Files.write(Path.of(args[0]), cw.toByteArray());
    }
}
""",
            encoding="utf-8",
        )
        res = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(tmp), str(synth_src)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
        synth_cls = tmp / "synth.class"
        cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
        res = subprocess.run([str(java), "-cp", cp, "MakeSynth", str(synth_cls)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr

        jar1 = tmp / "test1.jar"
        jar2 = tmp / "test2.jar"
        for j in (jar1, jar2):
            with zipfile.ZipFile(j, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(zipfile.ZipInfo(TARGET_CLASS, date_time=FIXED_ZIP_TIME), synth_cls.read_bytes())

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
        print(f"SELF_TEST_PASS IDEM=True DET=True NEG=True sha256={h1}")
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
