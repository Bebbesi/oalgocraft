#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Quark-Suite-26.4.jar.

Fixes fatal client & server ClassCastException when placing/checking non-vanilla
fuel in a Furnace:
  java.lang.ClassCastException:
    org.violetmoon.zeta.event.play.ZFurnaceFuelBurnTime$Simple cannot be cast to
    org.violetmoon.zetaimplforge.event.play.ForgeZFurnaceFuelBurnTime
    at org.violetmoon.zetaimplforge.event.ForgeEventsRemapper.createForgeEvent(ForgeEventsRemapper.java:92)

Root cause in `org/violetmoon/zetaimplforge/mod/ZetaModCommonProxy.addKnownZetaPlayEvents`:
  The `invokedynamic` BootstrapMethod for `ForgeZFurnaceFuelBurnTime::new` has
  `instantiatedMethodType` (`bsmArgs[2]`) narrowed to:
    (Lorg/violetmoon/zetaimplforge/event/play/ForgeZFurnaceFuelBurnTime;)Lnet/neoforged/bus/api/Event;
  causing `LambdaMetafactory` to emit a runtime `CHECKCAST ForgeZFurnaceFuelBurnTime`
  before invoking `ForgeZFurnaceFuelBurnTime.<init>(ZFurnaceFuelBurnTime)`.

Fix:
  Widen `bsmArgs[2]` to:
    (Lorg/violetmoon/zeta/event/play/ZFurnaceFuelBurnTime;)Lnet/neoforged/bus/api/Event;
  matching the constructor parameter type.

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Quark-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASS = "org/violetmoon/zetaimplforge/mod/ZetaModCommonProxy.class"

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchZetaFurnaceBurnEvent {
    private static final String TARGET_METHOD = "addKnownZetaPlayEvents";
    private static final String FORGE_EVENT_OWNER =
            "org/violetmoon/zetaimplforge/event/play/ForgeZFurnaceFuelBurnTime";
    private static final String CTOR_DESC =
            "(Lorg/violetmoon/zeta/event/play/ZFurnaceFuelBurnTime;)V";
    private static final String BAD_INST_DESC =
            "(Lorg/violetmoon/zetaimplforge/event/play/ForgeZFurnaceFuelBurnTime;)Lnet/neoforged/bus/api/Event;";
    private static final String GOOD_INST_DESC =
            "(Lorg/violetmoon/zeta/event/play/ZFurnaceFuelBurnTime;)Lnet/neoforged/bus/api/Event;";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchZetaFurnaceBurnEvent <check|apply> <in.class> <out.class>");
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
            if (TARGET_METHOD.equals(mn.name)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("ERROR: method not found: " + TARGET_METHOD);
            System.exit(2);
        }

        int[] counts = inspect(target);
        int badCount = counts[0];
        int goodCount = counts[1];
        if (badCount == 0 && goodCount == 0) {
            System.err.println("ERROR: ForgeZFurnaceFuelBurnTime invokedynamic not found in " + TARGET_METHOD);
            System.exit(2);
        }

        boolean alreadyPatched = (badCount == 0 && goodCount >= 1);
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

    private static boolean isTargetHandle(Object arg) {
        if (!(arg instanceof Handle h)) {
            return false;
        }
        return h.getTag() == Opcodes.H_NEWINVOKESPECIAL
                && FORGE_EVENT_OWNER.equals(h.getOwner())
                && "<init>".equals(h.getName())
                && CTOR_DESC.equals(h.getDesc())
                && !h.isInterface();
    }

    private static int[] inspect(MethodNode mn) {
        int bad = 0;
        int good = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof InvokeDynamicInsnNode indy
                    && indy.bsmArgs != null
                    && indy.bsmArgs.length >= 3
                    && isTargetHandle(indy.bsmArgs[1])
                    && indy.bsmArgs[2] instanceof Type t) {
                String d = t.getDescriptor();
                if (BAD_INST_DESC.equals(d)) {
                    bad++;
                } else if (GOOD_INST_DESC.equals(d)) {
                    good++;
                }
            }
        }
        return new int[] { bad, good };
    }

    private static byte[] patchClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(0);
        int[] patched = new int[] { 0 };
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                MethodVisitor outMv = super.visitMethod(access, name, desc, sig, ex);
                if (!TARGET_METHOD.equals(name)) {
                    return outMv;
                }
                return new MethodVisitor(Opcodes.ASM9, outMv) {
                    @Override
                    public void visitInvokeDynamicInsn(
                            String indyName, String indyDesc, Handle bsm, Object... bsmArgs) {
                        if (bsmArgs != null
                                && bsmArgs.length >= 3
                                && isTargetHandle(bsmArgs[1])
                                && bsmArgs[2] instanceof Type t
                                && BAD_INST_DESC.equals(t.getDescriptor())) {
                            Object[] nextArgs = bsmArgs.clone();
                            nextArgs[2] = Type.getMethodType(GOOD_INST_DESC);
                            patched[0]++;
                            super.visitInvokeDynamicInsn(indyName, indyDesc, bsm, nextArgs);
                            return;
                        }
                        super.visitInvokeDynamicInsn(indyName, indyDesc, bsm, bsmArgs);
                    }
                };
            }
        };
        cr.accept(cv, ClassReader.EXPAND_FRAMES);
        if (patched[0] == 0) {
            throw new IllegalStateException("Expected to patch at least one invokedynamic site");
        }
        return cw.toByteArray();
    }

    private static void verifyBytecode(byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        boolean verifiedTarget = false;
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
            if (TARGET_METHOD.equals(mn.name)) {
                int[] counts = inspect(mn);
                if (counts[0] != 0 || counts[1] < 1) {
                    throw new IllegalStateException(
                            "Post-patch check failed: bad=" + counts[0] + " good=" + counts[1]);
                }
                verifiedTarget = true;
            }
        }
        if (!verifiedTarget) {
            throw new IllegalStateException("Target method missing after patch");
        }
    }
}
"""


def compile_patcher(tmp: Path, javac: Path, asm_cp: str) -> Path:
    src = tmp / "PatchZetaFurnaceBurnEvent.java"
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
        [str(java), "-cp", cp, "PatchZetaFurnaceBurnEvent", mode, str(in_file), str(out_file)],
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
    with tempfile.TemporaryDirectory(prefix="zeta_burn_chk_") as td:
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
    with tempfile.TemporaryDirectory(prefix="zeta_burn_apply_") as td:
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
    with tempfile.TemporaryDirectory(prefix="zeta_burn_selftest_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        synth_src = tmp / "MakeSynth.java"
        synth_src.write_text(
            r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.*;
public final class MakeSynth {
    public static void main(String[] args) throws Exception {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC,
                "org/violetmoon/zetaimplforge/mod/ZetaModCommonProxy",
                null, "java/lang/Object", null);
        MethodVisitor mv = cw.visitMethod(
                Opcodes.ACC_PRIVATE,
                "addKnownZetaPlayEvents",
                "()V",
                null, null);
        mv.visitCode();
        Handle bsm = new Handle(
                Opcodes.H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                        + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;"
                        + "Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
                false);
        Handle impl = new Handle(
                Opcodes.H_NEWINVOKESPECIAL,
                "org/violetmoon/zetaimplforge/event/play/ForgeZFurnaceFuelBurnTime",
                "<init>",
                "(Lorg/violetmoon/zeta/event/play/ZFurnaceFuelBurnTime;)V",
                false);
        mv.visitInvokeDynamicInsn(
                "apply",
                "()Ljava/util/function/Function;",
                bsm,
                Type.getMethodType("(Ljava/lang/Object;)Ljava/lang/Object;"),
                impl,
                Type.getMethodType(
                        "(Lorg/violetmoon/zetaimplforge/event/play/ForgeZFurnaceFuelBurnTime;)Lnet/neoforged/bus/api/Event;"));
        mv.visitInsn(Opcodes.POP);
        mv.visitInsn(Opcodes.RETURN);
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
