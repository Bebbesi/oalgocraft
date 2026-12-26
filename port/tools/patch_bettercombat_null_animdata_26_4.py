#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for BetterCombat-Suite-26.4.jar.

Fixes client-side NullPointerException crash when Customizable Player Models (CPM)
and/or Iris Shadows invoke `PlayerModel.setupAnim` before PlayerAnimationLib has
populated `AdjustmentModifier.data`:
  java.lang.NullPointerException:
    Cannot invoke "com.zigythebird.playeranimcore.animation.AnimationData.isFirstPersonPass()"
    because "data" is null
    at net.bettercombat.client.animation.AttackAnimationStack.lambda$createAttackAdjustment$0(AttackAnimationStack.java:94)

Root cause:
  `AdjustmentModifier.get3DTransform` explicitly allows `this.data` to be `null`
  (line 176 guards `this.data == null ? 0.0f : this.data.getPartialTick()`), but
  both BetterCombat adjustment lambdas dereference `data.isFirstPersonPass()`
  without a null check:
    1. `net/bettercombat/client/animation/AttackAnimationStack.lambda$createAttackAdjustment$0`
    2. `net/bettercombat/client/animation/PoseAnimationStack.lambda$createPoseAdjustment$0`

Fix:
  Adds `private static synthetic boolean oalgo$isFirstPersonPass(AnimationData)`
  returning `data != null && data.isFirstPersonPass()` to both classes, and
  rewrites `INVOKEVIRTUAL AnimationData.isFirstPersonPass()Z` in both lambdas to
  `INVOKESTATIC <owner>.oalgo$isFirstPersonPass(AnimationData)Z`.

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(0)` (no COMPUTE_FRAMES,
no COMPUTE_MAXS), `CheckClassAdapter`, `BasicVerifier`, deterministic ZIP entries,
and atomic JAR replacement.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\BetterCombat-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGETS: tuple[tuple[str, str, str], ...] = (
    (
        "net/bettercombat/client/animation/AttackAnimationStack.class",
        "net/bettercombat/client/animation/AttackAnimationStack",
        "lambda$createAttackAdjustment$0",
    ),
    (
        "net/bettercombat/client/animation/PoseAnimationStack.class",
        "net/bettercombat/client/animation/PoseAnimationStack",
        "lambda$createPoseAdjustment$0",
    ),
)

JAVA_PATCHER = r"""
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
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchBetterCombatNullAnimData {
    private static final String TARGET_DESC =
            "(Ljava/lang/String;Lcom/zigythebird/playeranimcore/animation/AnimationData;)Ljava/util/Optional;";
    private static final String ANIM_DATA =
            "com/zigythebird/playeranimcore/animation/AnimationData";
    private static final String HELPER_NAME = "oalgo$isFirstPersonPass";
    private static final String HELPER_DESC =
            "(Lcom/zigythebird/playeranimcore/animation/AnimationData;)Z";

    public static void main(String[] args) throws Exception {
        if (args.length != 5) {
            System.err.println(
                    "Usage: PatchBetterCombatNullAnimData <check|apply> <owner> <method> <in.class> <out.class>");
            System.exit(2);
        }
        String mode = args[0];
        String owner = args[1];
        String targetMethod = args[2];
        Path inPath = Path.of(args[3]);
        Path outPath = Path.of(args[4]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        int[] state = inspect(cn, owner, targetMethod);
        if (state == null) {
            System.err.println("ERROR: target method or isFirstPersonPass call not found in " + owner + "." + targetMethod);
            System.exit(2);
        }
        boolean alreadyPatched = (state[0] == 1 && state[1] == 0 && state[2] >= 1);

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
            outBytes = patchClass(raw, owner, targetMethod, state[0] == 1);
            verifyBytecode(outBytes, owner, targetMethod);
            System.out.println("PATCHED_OK");
        }
        Files.write(outPath, outBytes);
    }

    // Returns [hasHelper (0/1), rawCalls, safeCalls], or null if target method / call site missing.
    private static int[] inspect(ClassNode cn, String owner, String targetMethod) {
        boolean hasHelper = false;
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (HELPER_NAME.equals(mn.name) && HELPER_DESC.equals(mn.desc)) {
                hasHelper = true;
            }
            if (targetMethod.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
            }
        }
        if (target == null) {
            return null;
        }
        int rawCalls = 0;
        int safeCalls = 0;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m) {
                if (m.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && ANIM_DATA.equals(m.owner)
                        && "isFirstPersonPass".equals(m.name)
                        && "()Z".equals(m.desc)) {
                    rawCalls++;
                } else if (m.getOpcode() == Opcodes.INVOKESTATIC
                        && owner.equals(m.owner)
                        && HELPER_NAME.equals(m.name)
                        && HELPER_DESC.equals(m.desc)) {
                    safeCalls++;
                }
            }
        }
        if (rawCalls == 0 && safeCalls == 0) {
            return null;
        }
        return new int[] { hasHelper ? 1 : 0, rawCalls, safeCalls };
    }

    private static byte[] patchClass(byte[] raw, String owner, String targetMethod, boolean hasHelper) {
        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(0);
        int[] rewritten = new int[] { 0 };
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                MethodVisitor outMv = super.visitMethod(access, name, desc, sig, ex);
                if (!targetMethod.equals(name) || !TARGET_DESC.equals(desc)) {
                    return outMv;
                }
                return new MethodVisitor(Opcodes.ASM9, outMv) {
                    @Override
                    public void visitMethodInsn(
                            int opcode, String mOwner, String mName, String mDesc, boolean isInterface) {
                        if (opcode == Opcodes.INVOKEVIRTUAL
                                && ANIM_DATA.equals(mOwner)
                                && "isFirstPersonPass".equals(mName)
                                && "()Z".equals(mDesc)) {
                            rewritten[0]++;
                            super.visitMethodInsn(Opcodes.INVOKESTATIC, owner, HELPER_NAME, HELPER_DESC, false);
                            return;
                        }
                        super.visitMethodInsn(opcode, mOwner, mName, mDesc, isInterface);
                    }
                };
            }

            @Override
            public void visitEnd() {
                if (!hasHelper) {
                    MethodVisitor mv = super.visitMethod(
                            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                            HELPER_NAME,
                            HELPER_DESC,
                            null,
                            null);
                    mv.visitCode();
                    Label lNonNull = new Label();
                    mv.visitVarInsn(Opcodes.ALOAD, 0);
                    mv.visitJumpInsn(Opcodes.IFNONNULL, lNonNull);
                    mv.visitInsn(Opcodes.ICONST_0);
                    mv.visitInsn(Opcodes.IRETURN);
                    mv.visitLabel(lNonNull);
                    mv.visitFrame(Opcodes.F_FULL, 1, new Object[] { ANIM_DATA }, 0, new Object[] {});
                    mv.visitVarInsn(Opcodes.ALOAD, 0);
                    mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ANIM_DATA, "isFirstPersonPass", "()Z", false);
                    mv.visitInsn(Opcodes.IRETURN);
                    mv.visitMaxs(1, 1);
                    mv.visitEnd();
                }
                super.visitEnd();
            }
        };
        cr.accept(cv, ClassReader.EXPAND_FRAMES);
        if (rewritten[0] == 0) {
            throw new IllegalStateException("Expected to rewrite at least one isFirstPersonPass call in " + owner);
        }
        return cw.toByteArray();
    }

    private static void verifyBytecode(byte[] bytecode, String owner, String targetMethod) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
        int[] state = inspect(cn, owner, targetMethod);
        if (state == null || state[0] != 1 || state[1] != 0 || state[2] < 1) {
            throw new IllegalStateException("Post-patch check failed for " + owner);
        }
    }
}
"""


def compile_patcher(tmp: Path, javac: Path, asm_cp: str) -> Path:
    src = tmp / "PatchBetterCombatNullAnimData.java"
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
    owner: str,
    method: str,
    class_bytes: bytes,
    tmp: Path,
    java: Path,
    asm_cp: str,
) -> tuple[int, bytes, str]:
    in_file = tmp / "in.class"
    out_file = tmp / "out.class"
    if out_file.exists():
        out_file.unlink()
    in_file.write_bytes(class_bytes)
    cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
    res = subprocess.run(
        [str(java), "-cp", cp, "PatchBetterCombatNullAnimData", mode, owner, method, str(in_file), str(out_file)],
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
    with tempfile.TemporaryDirectory(prefix="bc_animdata_chk_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        all_patched = True
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for entry, owner, method in TARGETS:
                if entry not in names:
                    print(f"MISSING_CLASS: {entry} in {jar_path}", file=sys.stderr)
                    return 2
                rc, _, msg = run_class_op("check", owner, method, zf.read(entry), tmp, java, asm_cp)
                if rc == 2:
                    print(f"ERROR {entry}: {msg}", file=sys.stderr)
                    return 2
                if rc != 0:
                    all_patched = False
        print(f"{jar_path.name}: {'PATCHED' if all_patched else 'UNPATCHED'}")
        return 0 if all_patched else 1


def apply_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="bc_animdata_apply_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        with zipfile.ZipFile(jar_path, "r") as zin:
            names = set(zin.namelist())
            replacements: dict[str, bytes] = {}
            any_changed = False
            for entry, owner, method in TARGETS:
                if entry not in names:
                    print(f"MISSING_CLASS: {entry} in {jar_path}", file=sys.stderr)
                    return 2
                rc, patched_bytes, msg = run_class_op("apply", owner, method, zin.read(entry), tmp, java, asm_cp)
                if rc != 0:
                    print(f"ERROR patching {entry} in {jar_path.name}: {msg}", file=sys.stderr)
                    return rc
                if msg != "ALREADY_PATCHED":
                    any_changed = True
                replacements[entry] = patched_bytes

            if not any_changed:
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
                    data = replacements[name] if name in replacements else zin.read(name)
                    zout.writestr(new_info, data)

        verify_zip_integrity(out_jar)
        atomic_replace(out_jar, jar_path)
        print(f"{jar_path.name}: PATCHED_OK sha256={sha256_file(jar_path)}")
        return 0


def self_test() -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="bc_animdata_selftest_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        synth_src = tmp / "MakeSynth.java"
        synth_src.write_text(
            r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.*;
public final class MakeSynth {
    private static byte[] makeClass(String owner, String methodName) {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, owner, null, "java/lang/Object", null);
        MethodVisitor mv = cw.visitMethod(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                methodName,
                "(Ljava/lang/String;Lcom/zigythebird/playeranimcore/animation/AnimationData;)Ljava/util/Optional;",
                null, null);
        mv.visitCode();
        Label lElse = new Label();
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(
                Opcodes.INVOKEVIRTUAL,
                "com/zigythebird/playeranimcore/animation/AnimationData",
                "isFirstPersonPass",
                "()Z",
                false);
        mv.visitJumpInsn(Opcodes.IFEQ, lElse);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitLabel(lElse);
        mv.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(1, 3);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }
    public static void main(String[] args) throws Exception {
        Files.write(Path.of(args[0]), makeClass(
                "net/bettercombat/client/animation/AttackAnimationStack",
                "lambda$createAttackAdjustment$0"));
        Files.write(Path.of(args[1]), makeClass(
                "net/bettercombat/client/animation/PoseAnimationStack",
                "lambda$createPoseAdjustment$0"));
    }
}
""",
            encoding="utf-8",
        )
        res = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(tmp), str(synth_src)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
        cls1 = tmp / "attack.class"
        cls2 = tmp / "pose.class"
        cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
        res = subprocess.run([str(java), "-cp", cp, "MakeSynth", str(cls1), str(cls2)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr

        jar1 = tmp / "test1.jar"
        jar2 = tmp / "test2.jar"
        for j in (jar1, jar2):
            with zipfile.ZipFile(j, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(zipfile.ZipInfo(TARGETS[0][0], date_time=FIXED_ZIP_TIME), cls1.read_bytes())
                zf.writestr(zipfile.ZipInfo(TARGETS[1][0], date_time=FIXED_ZIP_TIME), cls2.read_bytes())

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
