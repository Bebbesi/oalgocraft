#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for LetsDo-Suite-26.4.jar.

Fixes:
  1. `net/satisfy/wildernature/core/entity/ai/goal/animal/BisonGoals$BisonChargeGoal.tick()`:
     Removes all 5 debug `System.out.println("BISON CHARGE ...")` calls per charging tick
     (including 2 `StringConcatFactory.makeConcatWithConstants` allocations per tick).
  2. `net/satisfy/farm_and_charm/core/block/entity/ScarecrowBlockEntity.tick(Level, BlockEntity)`:
     Replaces `BlockPos.betweenClosedStream(min, max).forEach(lambda)` with a zero-stream
     `BlockPos.MutableBlockPos` nested loop calling the exact same crop-tick logic.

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\LetsDo-Suite-26.4.jar")

TARGET_CLASSES = (
    "net/satisfy/wildernature/core/entity/ai/goal/animal/BisonGoals$BisonChargeGoal.class",
    "net/satisfy/farm_and_charm/core/block/entity/ScarecrowBlockEntity.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchLetsDoPerf {
    static final String SCARECROW_CLS = "net/satisfy/farm_and_charm/core/block/entity/ScarecrowBlockEntity";
    static final String M_TICK_CROPS = "oalgo$tickCrops";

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

    static byte[] patchBison(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "tick", "()V");
        int removed = 0;
        List<AbstractInsnNode[]> spans = new ArrayList<>();
        AbstractInsnNode cur = mn.instructions.getFirst();
        while (cur != null) {
            if (cur instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("java/lang/System") && fi.name.equals("out")) {
                AbstractInsnNode end = cur.getNext();
                boolean matched = false;
                for (int k = 0; k < 6 && end != null; k++) {
                    if (end instanceof MethodInsnNode mi && mi.owner.equals("java/io/PrintStream")
                        && mi.name.equals("println") && mi.desc.equals("(Ljava/lang/String;)V")) {
                        spans.add(new AbstractInsnNode[]{cur, end});
                        matched = true;
                        cur = end.getNext();
                        break;
                    }
                    end = end.getNext();
                }
                if (matched) continue;
            }
            cur = cur.getNext();
        }
        if (spans.isEmpty()) return null;
        if (checkOnly) return new byte[0];

        for (AbstractInsnNode[] span : spans) {
            AbstractInsnNode p = span[0];
            while (p != null) {
                AbstractInsnNode nx = p.getNext();
                mn.instructions.remove(p);
                if (p == span[1]) break;
                p = nx;
            }
            removed++;
        }
        if (removed != 5) {
            throw new IllegalStateException("Expected 5 System.out.println spans in BisonChargeGoal.tick(), got " + removed);
        }
        mn.localVariables = null;
        return emitVerified(cn);
    }

    static byte[] patchScarecrow(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_TICK_CROPS)) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "tick",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/block/entity/BlockEntity;)V");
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
            throw new IllegalStateException("Could not find betweenClosedStream in ScarecrowBlockEntity.tick");
        }
        // Stack right before betweenClosedStream has (min, max); insert serverLevel local 3 and call helper
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCARECROW_CLS, M_TICK_CROPS,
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

        // private static void oalgo$tickCrops(BlockPos min, BlockPos max, ServerLevel level)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_TICK_CROPS,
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
        LabelNode lzNext = new LabelNode(), lyNext = new LabelNode(), lxDone = new LabelNode();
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
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCARECROW_CLS, "lambda$tick$0",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)V", false));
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
        for (int i = 0; i < 2; i++) {
            byte[] data = Files.readAllBytes(workDir.resolve("in_" + i + ".class"));
            byte[] out = i == 0 ? patchBison(data, checkOnly) : patchScarecrow(data, checkOnly);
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
    with tempfile.TemporaryDirectory(prefix="letsdo_perf_") as td:
        work = Path(td)
        src = work / "PatchLetsDoPerf.java"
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
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchLetsDoPerf", mode, str(work)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchLetsDoPerf failed:\n{r.stderr}\n{r.stdout}")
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
    with tempfile.TemporaryDirectory(prefix="letsdo_st_") as td:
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
