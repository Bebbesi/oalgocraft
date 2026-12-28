#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bug-fix patcher for ClientQoL-Suite-26.4.jar (FallingLeaves).

Fixes (`de/cheaterpaul/fallingleaves/leaves/mod/util/LeafHelper.class`):
1. `averageColor(NativeImage)`: guards `count <= 0` via private static helper
   `oalgo$safeAvg(DDDI)[D` returning `{1.0, 1.0, 1.0}` instead of dividing by zero
   (`0.0 / 0.0 = NaN`), which otherwise permanently caches `{NaN, NaN, NaN}` in
   `TextureCache.INST` for fully transparent sprites/layers and produces invisible or
   black falling leaf particles.
2. `getBlockTextureColor(BlockState, ClientLevel, BlockPos)`: replaces the
   `parts.stream().flatMap(p -> p.getQuads(Direction.DOWN).stream()).toList()` pipeline
   with zero-stream helper `oalgo$collectQuads(List)[List]` that collects
   `Direction.DOWN` quads first and, if empty, falls back to unculled (`null`-direction)
   quads before falling through to `model.particleMaterial().sprite()` with hardcoded
   `isTinted = true` (prevents untinted modded/custom leaf models without a `down` face
   from being wrongly tinted green, and eliminates stream/lambda allocations per spawn).

Usage:
  python -B port/tools/patch_leaves_fallingleaves_26_4.py --check [jar_or_dir]
  python -B port/tools/patch_leaves_fallingleaves_26_4.py --apply [jar_or_dir]
  python -B port/tools/patch_leaves_fallingleaves_26_4.py --self-test [jar_or_dir]
Exit code: 0 ok/patched, 1 pending (--check), 2 error.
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
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\ClientQoL-Suite-26.4.jar")
JAR_NAME = "ClientQoL-Suite-26.4.jar"
TARGET_CLASS = "de/cheaterpaul/fallingleaves/leaves/mod/util/LeafHelper.class"

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public class PatchFallingLeavesLeafHelper {
    static final String MARKER_AVG = "oalgo$safeAvg";
    static final String MARKER_QUADS = "oalgo$collectQuads";
    static final String MODEL_PART = "net/minecraft/client/renderer/block/dispatch/BlockStateModelPart";
    static final String DIRECTION = "net/minecraft/core/Direction";

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) if (name.equals(mn.name)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static void verifyClass(byte[] bytes, String label) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(new StringWriter() {
            @Override public void close() throws IOException {
                String s = toString();
                if (!s.isEmpty()) throw new IllegalStateException("CheckClassAdapter failed on " + label + ":\n" + s);
            }
        }));
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static int patchAverageColor(ClassNode cn) {
        if (hasMethod(cn, MARKER_AVG)) return 0;
        MethodNode mn = findMethod(cn, "averageColor", "(Lcom/mojang/blaze3d/platform/NativeImage;)[D");
        if (mn == null) throw new IllegalStateException("LeafHelper.averageColor not found");

        // Match tail sequence starting at: ICONST_3, NEWARRAY T_DOUBLE, DUP, ICONST_0, DLOAD 3, ILOAD 9, I2D, DDIV, LDC 255.0, DDIV, DASTORE, ... ARETURN
        AbstractInsnNode[] arr = mn.instructions.toArray();
        int startIdx = -1;
        int endIdx = -1;
        for (int i = 0; i <= arr.length - 10; i++) {
            if (arr[i].getOpcode() == Opcodes.ICONST_3
                && arr[i + 1] instanceof IntInsnNode ia && ia.getOpcode() == Opcodes.NEWARRAY && ia.operand == Opcodes.T_DOUBLE
                && arr[i + 2].getOpcode() == Opcodes.DUP
                && arr[i + 3].getOpcode() == Opcodes.ICONST_0
                && arr[i + 4] instanceof VarInsnNode vd && vd.getOpcode() == Opcodes.DLOAD && vd.var == 3
                && arr[i + 5] instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 9
                && arr[i + 6].getOpcode() == Opcodes.I2D
                && arr[i + 7].getOpcode() == Opcodes.DDIV) {
                startIdx = i;
                for (int j = i + 8; j < arr.length; j++) {
                    if (arr[j].getOpcode() == Opcodes.ARETURN) {
                        endIdx = j;
                        break;
                    }
                }
                break;
            }
        }
        if (startIdx < 0 || endIdx < 0) {
            throw new IllegalStateException("LeafHelper.averageColor tail pattern mismatch: " + startIdx + ".." + endIdx);
        }

        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.DLOAD, 3));
        rep.add(new VarInsnNode(Opcodes.DLOAD, 5));
        rep.add(new VarInsnNode(Opcodes.DLOAD, 7));
        rep.add(new VarInsnNode(Opcodes.ILOAD, 9));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, MARKER_AVG, "(DDDI)[D", false));
        rep.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.insertBefore(arr[startIdx], rep);
        for (int i = startIdx; i <= endIdx; i++) mn.instructions.remove(arr[i]);

        // Helper: private static double[] oalgo$safeAvg(double r, double g, double b, int count)
        // Locals: r=0..1, g=2..3, b=4..5, count=6
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, MARKER_AVG, "(DDDI)[D", null, null);
        h.visitCode();
        Label ok = new Label();
        h.visitVarInsn(Opcodes.ILOAD, 6);
        h.visitJumpInsn(Opcodes.IFGT, ok);
        h.visitInsn(Opcodes.ICONST_3);
        h.visitIntInsn(Opcodes.NEWARRAY, Opcodes.T_DOUBLE);
        h.visitInsn(Opcodes.DUP);
        h.visitInsn(Opcodes.ICONST_0);
        h.visitInsn(Opcodes.DCONST_1);
        h.visitInsn(Opcodes.DASTORE);
        h.visitInsn(Opcodes.DUP);
        h.visitInsn(Opcodes.ICONST_1);
        h.visitInsn(Opcodes.DCONST_1);
        h.visitInsn(Opcodes.DASTORE);
        h.visitInsn(Opcodes.DUP);
        h.visitInsn(Opcodes.ICONST_2);
        h.visitInsn(Opcodes.DCONST_1);
        h.visitInsn(Opcodes.DASTORE);
        h.visitInsn(Opcodes.ARETURN);
        h.visitLabel(ok);
        h.visitFrame(Opcodes.F_NEW, 4, new Object[]{Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitVarInsn(Opcodes.ILOAD, 6);
        h.visitInsn(Opcodes.I2D);
        h.visitLdcInsn(255.0d);
        h.visitInsn(Opcodes.DMUL);
        h.visitVarInsn(Opcodes.DSTORE, 7);
        h.visitInsn(Opcodes.ICONST_3);
        h.visitIntInsn(Opcodes.NEWARRAY, Opcodes.T_DOUBLE);
        h.visitInsn(Opcodes.DUP);
        h.visitInsn(Opcodes.ICONST_0);
        h.visitVarInsn(Opcodes.DLOAD, 0);
        h.visitVarInsn(Opcodes.DLOAD, 7);
        h.visitInsn(Opcodes.DDIV);
        h.visitInsn(Opcodes.DASTORE);
        h.visitInsn(Opcodes.DUP);
        h.visitInsn(Opcodes.ICONST_1);
        h.visitVarInsn(Opcodes.DLOAD, 2);
        h.visitVarInsn(Opcodes.DLOAD, 7);
        h.visitInsn(Opcodes.DDIV);
        h.visitInsn(Opcodes.DASTORE);
        h.visitInsn(Opcodes.DUP);
        h.visitInsn(Opcodes.ICONST_2);
        h.visitVarInsn(Opcodes.DLOAD, 4);
        h.visitVarInsn(Opcodes.DLOAD, 7);
        h.visitInsn(Opcodes.DDIV);
        h.visitInsn(Opcodes.DASTORE);
        h.visitInsn(Opcodes.ARETURN);
        h.visitMaxs(6, 9);
        h.visitEnd();
        cn.methods.add(h);
        return 1;
    }

    static int patchGetBlockTextureColor(ClassNode cn) {
        if (hasMethod(cn, MARKER_QUADS)) return 0;
        MethodNode mn = findMethod(cn, "getBlockTextureColor",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/client/multiplayer/ClientLevel;Lnet/minecraft/core/BlockPos;)[D");
        if (mn == null) throw new IllegalStateException("LeafHelper.getBlockTextureColor not found");

        // Match: ArrayList.stream(), InvokeDynamic apply, Stream.flatMap, Stream.toList
        AbstractInsnNode[] arr = mn.instructions.toArray();
        int matchIdx = -1;
        for (int i = 0; i <= arr.length - 4; i++) {
            if (arr[i] instanceof MethodInsnNode m0 && "java/util/ArrayList".equals(m0.owner) && "stream".equals(m0.name)
                && arr[i + 1] instanceof InvokeDynamicInsnNode id && "apply".equals(id.name)
                && arr[i + 2] instanceof MethodInsnNode m1 && "java/util/stream/Stream".equals(m1.owner) && "flatMap".equals(m1.name)
                && arr[i + 3] instanceof MethodInsnNode m2 && "java/util/stream/Stream".equals(m2.owner) && "toList".equals(m2.name)) {
                matchIdx = i;
                break;
            }
        }
        if (matchIdx < 0) {
            throw new IllegalStateException("LeafHelper.getBlockTextureColor stream pipeline not found");
        }

        mn.instructions.insertBefore(arr[matchIdx],
                new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, MARKER_QUADS, "(Ljava/util/List;)Ljava/util/List;", false));
        for (int k = 0; k < 4; k++) mn.instructions.remove(arr[matchIdx + k]);

        // Helper: private static List oalgo$collectQuads(List parts)
        // Collects Direction.DOWN quads first; if empty, falls back to unculled (null) quads.
        // Locals: 0=parts, 1=out, 2=size, 3=i
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, MARKER_QUADS, "(Ljava/util/List;)Ljava/util/List;", null, null);
        h.visitCode();
        Label loopDown = new Label(), doneDown = new Label();
        Label loopNull = new Label(), doneAll = new Label();

        h.visitTypeInsn(Opcodes.NEW, "java/util/ArrayList");
        h.visitInsn(Opcodes.DUP);
        h.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        h.visitVarInsn(Opcodes.ASTORE, 1);

        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true);
        h.visitVarInsn(Opcodes.ISTORE, 2);

        // Pass 1: Direction.DOWN quads
        h.visitInsn(Opcodes.ICONST_0);
        h.visitVarInsn(Opcodes.ISTORE, 3);
        h.visitLabel(loopDown);
        h.visitFrame(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitVarInsn(Opcodes.ILOAD, 3);
        h.visitVarInsn(Opcodes.ILOAD, 2);
        h.visitJumpInsn(Opcodes.IF_ICMPGE, doneDown);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitVarInsn(Opcodes.ILOAD, 3);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true);
        h.visitTypeInsn(Opcodes.CHECKCAST, MODEL_PART);
        h.visitFieldInsn(Opcodes.GETSTATIC, DIRECTION, "DOWN", "L" + DIRECTION + ";");
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, MODEL_PART, "getQuads", "(L" + DIRECTION + ";)Ljava/util/List;", true);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "addAll", "(Ljava/util/Collection;)Z", false);
        h.visitInsn(Opcodes.POP);
        h.visitIincInsn(3, 1);
        h.visitJumpInsn(Opcodes.GOTO, loopDown);

        h.visitLabel(doneDown);
        h.visitFrame(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false);
        h.visitJumpInsn(Opcodes.IFEQ, doneAll);

        // Pass 2: unculled (null) quads fallback
        h.visitInsn(Opcodes.ICONST_0);
        h.visitVarInsn(Opcodes.ISTORE, 3);
        h.visitLabel(loopNull);
        h.visitFrame(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitVarInsn(Opcodes.ILOAD, 3);
        h.visitVarInsn(Opcodes.ILOAD, 2);
        h.visitJumpInsn(Opcodes.IF_ICMPGE, doneAll);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitVarInsn(Opcodes.ILOAD, 3);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true);
        h.visitTypeInsn(Opcodes.CHECKCAST, MODEL_PART);
        h.visitInsn(Opcodes.ACONST_NULL);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, MODEL_PART, "getQuads", "(L" + DIRECTION + ";)Ljava/util/List;", true);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "addAll", "(Ljava/util/Collection;)Z", false);
        h.visitInsn(Opcodes.POP);
        h.visitIincInsn(3, 1);
        h.visitJumpInsn(Opcodes.GOTO, loopNull);

        h.visitLabel(doneAll);
        h.visitFrame(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitInsn(Opcodes.ARETURN);
        h.visitMaxs(4, 4);
        h.visitEnd();
        cn.methods.add(h);
        return 1;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        String entry = "de/cheaterpaul/fallingleaves/leaves/mod/util/LeafHelper.class";
        int pending = 0, already = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(entry);
            if (ze == null) throw new IllegalStateException("Missing target class: " + entry);
            byte[] orig;
            try (InputStream is = zf.getInputStream(ze)) { orig = is.readAllBytes(); }
            ClassNode cn = new ClassNode();
            new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
            int c1 = patchAverageColor(cn);
            int c2 = patchGetBlockTextureColor(cn);
            if (c1 == 0 && c2 == 0) {
                already++;
            } else {
                pending++;
                if ("apply".equals(mode)) {
                    byte[] out = writeClass(cn);
                    verifyClass(out, entry);
                    Path dst = outDir.resolve(entry);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                }
            }
        }
        System.out.println("RESULT mode=" + mode + " pending=" + pending + " already=" + already);
        if ("check".equals(mode) && pending > 0) System.exit(1);
    }
}
"""


def resolve_jar(arg: str | None) -> Path:
    if not arg:
        return DEFAULT_JAR
    p = Path(arg)
    if p.is_file():
        return p
    if p.is_dir():
        cand = p / JAR_NAME
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"Cannot locate {JAR_NAME} from {arg}")


def compile_helper(tmp: Path) -> tuple[str, str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    src = tmp / "PatchFallingLeavesLeafHelper.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    rc = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if rc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{rc.stderr}\n{rc.stdout}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def apply_jar(jar_path: Path, mode: str) -> int:
    with tempfile.TemporaryDirectory(prefix="fl_leafhelper_") as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp)
        out_dir = tmp / "out"
        rc = subprocess.run(
            [java, "-Xverify:all", "-cp", cp, "PatchFallingLeavesLeafHelper", mode, str(jar_path), str(out_dir)],
            capture_output=True,
            text=True,
        )
        print(rc.stdout.strip())
        if rc.stderr.strip():
            print(rc.stderr.strip(), file=sys.stderr)
        if mode == "check":
            return rc.returncode
        if rc.returncode != 0:
            return 2
        f = out_dir / TARGET_CLASS
        if not f.is_file():
            return 0
        replacements = {TARGET_CLASS: f.read_bytes()}
        with zipfile.ZipFile(jar_path, "r") as zf:
            has_sig = any(is_signature_entry(n) for n in zf.namelist())
        if has_sig:
            tmp_jar = jar_path.with_name(jar_path.name + ".nosig.tmp")
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    data = replacements.get(info.filename, zin.read(info.filename))
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    out_info.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
            os.replace(tmp_jar, jar_path)
        else:
            rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
        return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="fl_selftest_") as td:
        tmp = Path(td)
        a = tmp / "a.jar"
        b = tmp / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        c0 = apply_jar(a, "check")
        r1 = apply_jar(a, "apply")
        h1 = sha256_file(a)
        chk = apply_jar(a, "check")
        r2 = apply_jar(a, "apply")
        h2 = sha256_file(a)
        r3 = apply_jar(b, "apply")
        h3 = sha256_file(b)
        idem = (c0 in (0, 1) and r1 == 0 and chk == 0 and r2 == 0 and h1 == h2)
        det = (r3 == 0 and h1 == h3)
        bad = tmp / "bad.jar"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("dummy.txt", b"x")
        neg = (apply_jar(bad, "apply") == 2)
        with zipfile.ZipFile(a, "r") as z:
            tz = z.testzip()
            bad_jij = sum(
                1 for info in z.infolist()
                if info.filename.startswith("META-INF/jarjar/")
                and info.filename.endswith(".jar")
                and info.compress_type != zipfile.ZIP_STORED
            )
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij} sha256={h1}")
        return 0 if (idem and det and neg and tz is None and bad_jij == 0) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("target", nargs="?")
    args = ap.parse_args()
    try:
        jar = resolve_jar(args.target)
        if args.self_test:
            return self_test(jar)
        return apply_jar(jar, "check" if args.check else "apply")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
