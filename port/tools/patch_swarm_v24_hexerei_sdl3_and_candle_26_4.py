#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for hexerei-26.4.jar.

Fixes:
  1. `CandleTile.tick()` (massive per-tick CPU, GC, lighting & network waste):
     - Replaces `new java.util.Random()` every tick with zero-alloc `ThreadLocalRandom.current()`.
     - Guards unconditional `level.setBlock(worldPosition, nextState, 3)` with an identity check
       (`if (nextState != currentState)`), stopping 20 chunk remeshes/light-updates/packets per
       second per placed candle when lit state hasn't changed.
     - Replaces 2× `Direction.values()` array allocations per tick with a cached `OALGO$DIRS`.
  2. `CanvasPaintingCropScreen.mouseClicked(MouseButtonEvent, boolean)` (MC 26.4 SDL3 bug):
     - Left-click branch checked `button() == 0` (`IFNE`) -> changed to `button() == 1` (Left).
     - Right-click reset branch checked `button() == 1` -> changed to `button() == 3` (Right).
  3. `MixingCauldronScreen.mouseReleased(MouseButtonEvent)` (MC 26.4 SDL3 bug):
     - Left-release check used `button() == 0` (`IFNE`) -> changed to `button() == 1` (Left).

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\hexerei-26.4.jar")

TARGET_CLASSES = (
    "net/joefoxe/hexerei/tileentity/CandleTile.class",
    "net/joefoxe/hexerei/screen/CanvasPaintingCropScreen.class",
    "net/joefoxe/hexerei/screen/MixingCauldronScreen.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchHexereiSdl3Candle {
    static final String CANDLE_CLS = "net/joefoxe/hexerei/tileentity/CandleTile";
    static final String M_SET_IF_CHANGED = "oalgo$setBlockIfChanged";
    static final String M_DIRS = "oalgo$dirs";
    static final String F_DIRS = "OALGO$DIRS";
    static final String F_CROP_MARK = "oalgo$sdl3Patched";

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    static byte[] patchCandle(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_SET_IF_CHANGED)) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "tick", "()V");
        // 1) Replace NEW java/util/Random; DUP; INVOKESPECIAL <init>()V -> ThreadLocalRandom.current()
        int randFixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/Random")) {
                AbstractInsnNode a1 = ti.getNext();
                AbstractInsnNode a2 = a1 != null ? a1.getNext() : null;
                if (a1 != null && a1.getOpcode() == Opcodes.DUP
                    && a2 instanceof MethodInsnNode mi && mi.owner.equals("java/util/Random") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    mn.instructions.insertBefore(ti, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, "java/util/concurrent/ThreadLocalRandom", "current",
                        "()Ljava/util/concurrent/ThreadLocalRandom;", false));
                    mn.instructions.remove(ti);
                    mn.instructions.remove(a1);
                    mn.instructions.remove(a2);
                    randFixed++;
                    break;
                }
            }
        }
        if (randFixed != 1) throw new IllegalStateException("Expected 1 new Random() in CandleTile.tick(), got " + randFixed);

        // 2) Replace first Level.setBlock(pos, nextState, 3) with oalgo$setBlockIfChanged(level, pos, nextState, 3, stateLocal3)
        int setFixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level")
                && mi.name.equals("setBlock") && mi.desc.equals("(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z")) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 3)); // cached state at line 269
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CANDLE_CLS, M_SET_IF_CHANGED,
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;ILnet/minecraft/world/level/block/state/BlockState;)Z",
                    false));
                mn.instructions.insertBefore(n, rep);
                mn.instructions.remove(n);
                setFixed++;
                break; // Guard the unconditional lit-sync setBlock at line 271
            }
        }
        if (setFixed != 1) throw new IllegalStateException("Expected setBlock in CandleTile.tick()");

        // 3) Replace Direction.values() calls with oalgo$dirs()
        int dirsFixed = 0;
        AbstractInsnNode cur = mn.instructions.getFirst();
        while (cur != null) {
            AbstractInsnNode nx = cur.getNext();
            if (cur instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/Direction")
                && mi.name.equals("values") && mi.desc.equals("()[Lnet/minecraft/core/Direction;")) {
                mn.instructions.insertBefore(cur, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, CANDLE_CLS, M_DIRS, "()[Lnet/minecraft/core/Direction;", false));
                mn.instructions.remove(cur);
                dirsFixed++;
            }
            cur = nx;
        }
        if (dirsFixed < 1) throw new IllegalStateException("Expected Direction.values() in CandleTile.tick()");

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            F_DIRS, "[Lnet/minecraft/core/Direction;", null, null));

        // private static boolean oalgo$setBlockIfChanged(Level, BlockPos, BlockState next, int flags, BlockState prev)
        MethodNode mSet = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_SET_IF_CHANGED,
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;ILnet/minecraft/world/level/block/state/BlockState;)Z",
            null, null);
        InsnList sl = mSet.instructions;
        LabelNode lDiff = new LabelNode();
        sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        sl.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lDiff));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new InsnNode(Opcodes.IRETURN));
        sl.add(lDiff);
        sl.add(fNew(new Object[]{
            "net/minecraft/world/level/Level",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/block/state/BlockState",
            Opcodes.INTEGER,
            "net/minecraft/world/level/block/state/BlockState"
        }, new Object[]{}));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "setBlock",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z", false));
        sl.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mSet);

        // private static Direction[] oalgo$dirs()
        MethodNode mDirs = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_DIRS, "()[Lnet/minecraft/core/Direction;", null, null);
        InsnList dl = mDirs.instructions;
        LabelNode lOk = new LabelNode();
        dl.add(new FieldInsnNode(Opcodes.GETSTATIC, CANDLE_CLS, F_DIRS, "[Lnet/minecraft/core/Direction;"));
        dl.add(new VarInsnNode(Opcodes.ASTORE, 0));
        dl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dl.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        dl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/Direction", "values", "()[Lnet/minecraft/core/Direction;", false));
        dl.add(new InsnNode(Opcodes.DUP));
        dl.add(new FieldInsnNode(Opcodes.PUTSTATIC, CANDLE_CLS, F_DIRS, "[Lnet/minecraft/core/Direction;"));
        dl.add(new InsnNode(Opcodes.ARETURN));
        dl.add(lOk);
        dl.add(fNew(new Object[]{"[Lnet/minecraft/core/Direction;"}, new Object[]{}));
        dl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mDirs);

        mn.localVariables = null;
        return emitVerified(cn);
    }

    static byte[] patchCropScreen(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        for (FieldNode f : cn.fields) if (f.name.equals(F_CROP_MARK)) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        int leftFixed = 0, rightFixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 7) {
                AbstractInsnNode a1 = nextReal(v);
                if (a1 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                    // button == 0 -> button == 1 (SDL3 Left)
                    mn.instructions.insertBefore(j, new InsnNode(Opcodes.ICONST_1));
                    j.setOpcode(Opcodes.IF_ICMPNE);
                    leftFixed++;
                } else if (a1 != null && a1.getOpcode() == Opcodes.ICONST_1) {
                    AbstractInsnNode a2 = nextReal(a1);
                    if (a2 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPNE) {
                        // button == 1 -> button == 3 (SDL3 Right)
                        mn.instructions.set(a1, new InsnNode(Opcodes.ICONST_3));
                        rightFixed++;
                    }
                }
            }
        }
        if (leftFixed != 1 || rightFixed != 1) {
            throw new IllegalStateException("CanvasPaintingCropScreen unexpected match: left=" + leftFixed + " right=" + rightFixed);
        }
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            F_CROP_MARK, "Z", null, Boolean.TRUE));
        return emitVerified(cn);
    }

    static byte[] patchCauldronScreen(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "mouseReleased", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z");
        boolean foundZero = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/input/MouseButtonEvent") && mi.name.equals("button")) {
                AbstractInsnNode a1 = nextReal(mi);
                if (a1 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                    if (checkOnly) return new byte[0];
                    mn.instructions.insertBefore(j, new InsnNode(Opcodes.ICONST_1));
                    j.setOpcode(Opcodes.IF_ICMPNE);
                    foundZero = true;
                    break;
                }
                // Already patched (ICONST_1; IF_ICMPNE)
                return null;
            }
        }
        if (!foundZero) throw new IllegalStateException("MixingCauldronScreen.mouseReleased pattern mismatch");
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path workDir = Path.of(args[1]);
        int pending = 0, already = 0;
        for (int i = 0; i < 3; i++) {
            byte[] data = Files.readAllBytes(workDir.resolve("in_" + i + ".class"));
            byte[] out = switch (i) {
                case 0 -> patchCandle(data, checkOnly);
                case 1 -> patchCropScreen(data, checkOnly);
                case 2 -> patchCauldronScreen(data, checkOnly);
                default -> throw new AssertionError();
            };
            if (out == null) already++;
            else {
                pending++;
                if (!checkOnly) Files.write(workDir.resolve("out_" + i + ".class"), out);
            }
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="hex_sdl3_") as td:
        work = Path(td)
        src = work / "PatchHexereiSdl3Candle.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            for i, name in enumerate(TARGET_CLASSES):
                if name not in zf.namelist():
                    raise RuntimeError(f"PRECONDITION_MISMATCH: missing {name} in {jar_path}")
                (work / f"in_{i}.class").write_bytes(zf.read(name))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchHexereiSdl3Candle", mode, str(work)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchHexereiSdl3Candle failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        pending = int(dict(tok.split("=") for tok in line.split()[1:])["pending"])
        replacements: dict[str, bytes] = {}
        if not check_only:
            for i, name in enumerate(TARGET_CLASSES):
                op = work / f"out_{i}.class"
                if op.exists():
                    replacements[name] = op.read_bytes()
        return pending, replacements


def check_jar(jar_path: Path) -> int:
    pending, _ = run_asm(jar_path, check_only=True)
    print(f"{'PATCHED' if pending == 0 else 'UNPATCHED'} {jar_path.name} (pending={pending})")
    return 0 if pending == 0 else 1


def apply_jar(jar_path: Path) -> int:
    _, replacements = run_asm(jar_path, check_only=False)
    if not replacements:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    print(f"APPLIED {jar_path.name} (patched={len(replacements)}, sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="hex_st_") as td:
        tdir = Path(td)
        a, b, c = tdir / "a.jar", tdir / "b.jar", tdir / "neg.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1, chk, h1 = apply_jar(a), check_jar(a), sha256_file(a)
        rc2, h2 = apply_jar(a), sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and h1 == h2)
        det = (h1 == hb)
        neg = False
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(c, "w") as zout:
            for info in zin.infolist():
                if info.filename != TARGET_CLASSES[0]:
                    zout.writestr(info, zin.read(info.filename))
        try:
            check_jar(c)
        except RuntimeError as e:
            neg = "PRECONDITION_MISMATCH" in str(e)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} sha256={h1}")
        return 0 if (idem and det and neg and tz is None) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    sys.exit(main())
