#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Re-Avaritia-neoforge-26.4-1.4.4-release.jar.

Fixes:
  1. `AvaritiaConfigScreen.mouseClicked` & `mouseReleased` (MC 26.4 SDL3 bug):
     Scrollbar drag checked `event.button() == 0` (`IFNE`) -> changed to `button() == 1` (Left).
  2. `TesseractChannelScreen.mouseClicked` & `mouseReleased` (MC 26.4 SDL3 bug):
     Scrollbar drag checked `event.button() == 0` (`IFNE`) -> changed to `button() == 1` (Left).
  3. `NeutronRingSpaces.clear(ServerLevel, BlockPos, Size)`:
     Replaces `BlockPos.betweenClosedStream(min-1, max+1).forEach(...)` with a zero-stream
     `BlockPos.MutableBlockPos` nested loop calling `Block.updateFromNeighbourShapes` and
     `setBlock(..., 2)` only when state changed.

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\Re-Avaritia-neoforge-26.4-1.4.4-release.jar")

TARGET_CLASSES = (
    "committee/nova/mods/avaritia/client/screen/AvaritiaConfigScreen.class",
    "committee/nova/mods/avaritia/client/screen/TesseractChannelScreen.class",
    "committee/nova/mods/avaritia/common/item/misc/NeutronRingSpaces.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAvaritiaSdl3Streams {
    static final String SPACES_CLS = "committee/nova/mods/avaritia/common/item/misc/NeutronRingSpaces";
    static final String M_UPDATE_NEIGHBORS = "oalgo$updateNeighbors";

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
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

    static int fixButtonZero(MethodNode mn) {
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/input/MouseButtonEvent") && mi.name.equals("button")) {
                AbstractInsnNode a1 = nextReal(mi);
                if (a1 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                    mn.instructions.insertBefore(j, new InsnNode(Opcodes.ICONST_1));
                    j.setOpcode(Opcodes.IF_ICMPNE);
                    fixed++;
                }
            }
        }
        return fixed;
    }

    static byte[] patchScreen(byte[] data, boolean checkOnly, String[] methodNames, String[] methodDescs) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        int totalFixed = 0;
        for (int i = 0; i < methodNames.length; i++) {
            MethodNode mn = findMethod(cn, methodNames[i], methodDescs[i]);
            if (checkOnly) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/input/MouseButtonEvent") && mi.name.equals("button")) {
                        AbstractInsnNode a1 = nextReal(mi);
                        if (a1 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) return new byte[0];
                    }
                }
            } else {
                totalFixed += fixButtonZero(mn);
            }
        }
        if (checkOnly || totalFixed == 0) return null;
        return emitVerified(cn);
    }

    static byte[] patchSpaces(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_UPDATE_NEIGHBORS)) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "clear",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lcommittee/nova/mods/avaritia/common/component/NeutronRingContents$Size;)V");
        AbstractInsnNode streamCall = null;
        AbstractInsnNode forEachCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/BlockPos") && mi.name.equals("betweenClosedStream")) {
                streamCall = n;
            }
            if (streamCall != null && n instanceof MethodInsnNode mi && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("forEach")) {
                forEachCall = n;
                break;
            }
        }
        if (streamCall == null || forEachCall == null) {
            throw new IllegalStateException("Could not find betweenClosedStream in NeutronRingSpaces.clear");
        }
        // Stack right before betweenClosedStream has (min-1, max+1); insert level local 0 and call helper!
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SPACES_CLS, M_UPDATE_NEIGHBORS,
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/server/level/ServerLevel;)V", false));
        mn.instructions.insertBefore(streamCall, rep);
        AbstractInsnNode cur = streamCall;
        while (cur != null) {
            AbstractInsnNode nx = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == forEachCall) break;
            cur = nx;
        }
        mn.localVariables = null;

        // private static void oalgo$updateNeighbors(BlockPos min, BlockPos max, ServerLevel level)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_UPDATE_NEIGHBORS,
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/server/level/ServerLevel;)V",
            null, null);
        InsnList hl = helper.instructions;
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 4));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 5));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 6));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 7));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 8));
        hl.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        hl.add(new InsnNode(Opcodes.DUP));
        hl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 9));

        LabelNode lx = new LabelNode(), ly = new LabelNode(), lz = new LabelNode();
        LabelNode lzNext = new LabelNode(), lyNext = new LabelNode(), lxDone = new LabelNode(), lSame = new LabelNode();
        Object[] fX = new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos", "net/minecraft/server/level/ServerLevel",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER};
        Object[] fY = new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos", "net/minecraft/server/level/ServerLevel",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] fZ = new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos", "net/minecraft/server/level/ServerLevel",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 10));
        hl.add(lx);
        hl.add(fNew(fX, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 10));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lxDone));

        hl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 11));
        hl.add(ly);
        hl.add(fNew(fY, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 11));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 7));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lyNext));

        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 12));
        hl.add(lz);
        hl.add(fNew(fZ, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 8));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lzNext));

        hl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 10));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 11));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "set",
            "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        hl.add(new InsnNode(Opcodes.POP));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBlockState",
            "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 13));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 13));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Block", "updateFromNeighbourShapes",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 14));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 13));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 14));
        hl.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lSame));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 14));
        hl.add(new InsnNode(Opcodes.ICONST_2));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "setBlock",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z", false));
        hl.add(new InsnNode(Opcodes.POP));
        hl.add(lSame);
        hl.add(fNew(fZ, new Object[]{}));
        hl.add(new IincInsnNode(12, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lz));

        hl.add(lzNext);
        hl.add(fNew(fY, new Object[]{}));
        hl.add(new IincInsnNode(11, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, ly));

        hl.add(lyNext);
        hl.add(fNew(fX, new Object[]{}));
        hl.add(new IincInsnNode(10, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lx));

        hl.add(lxDone);
        hl.add(fNew(fX, new Object[]{}));
        hl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path workDir = Path.of(args[1]);
        int pending = 0, already = 0;
        String[] mNames = {"mouseClicked", "mouseReleased"};
        String[] mDescs = {"(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z"};
        for (int i = 0; i < 3; i++) {
            byte[] data = Files.readAllBytes(workDir.resolve("in_" + i + ".class"));
            byte[] out = switch (i) {
                case 0, 1 -> patchScreen(data, checkOnly, mNames, mDescs);
                case 2 -> patchSpaces(data, checkOnly);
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
    with tempfile.TemporaryDirectory(prefix="avar_sdl3_") as td:
        work = Path(td)
        src = work / "PatchAvaritiaSdl3Streams.java"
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
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchAvaritiaSdl3Streams", mode, str(work)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchAvaritiaSdl3Streams failed:\n{r.stderr}\n{r.stdout}")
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
    with tempfile.TemporaryDirectory(prefix="avar_st_") as td:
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
