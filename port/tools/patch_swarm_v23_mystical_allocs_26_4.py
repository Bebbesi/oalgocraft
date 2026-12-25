#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing Mystical-Suite stream allocs & mutable-pos bug on MC 26.4.

Fixes (Mystical-Suite-26.4.jar):
  1. com/blakebr0/mysticalagriculture/block/GrowthAcceleratorBlock.tick:
     Replaces BlockPos.betweenClosedStream().filter().findFirst().ifPresent()
     (vertical 1D column!) with zero-alloc BlockPos.MutableBlockPos loop.
  2. com/blakebr0/mysticalagriculture/item/armor/EssenceChestplateItem.handleGrowthTicks:
     Replaces 11x11x11 (1,331-block) BlockPos.betweenClosedStream().forEach() +
     Math.random() with zero-alloc BlockPos.MutableBlockPos loop using
     level.getRandom().nextBoolean(), and passes pos.immutable() to randomTick()
     (fixes mutable BlockPos leak into crop/block randomTick handlers).

Uses OW2 ASM 9.x (EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames +
CheckClassAdapter + BasicVerifier + real JVM -Xverify:all). Preserves ZIP_STORED JiJ.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\Mystical-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASSES = (
    "com/blakebr0/mysticalagriculture/block/GrowthAcceleratorBlock.class",
    "com/blakebr0/mysticalagriculture/item/armor/EssenceChestplateItem.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchMysticalAllocs {
    static final String MARKER = "oalgo$mysticalAllocs264";
    static final String ACCEL = "com/blakebr0/mysticalagriculture/block/GrowthAcceleratorBlock";
    static final String CHEST = "com/blakebr0/mysticalagriculture/item/armor/EssenceChestplateItem";
    static final String BPOS = "net/minecraft/core/BlockPos";
    static final String MPOS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SLEVEL = "net/minecraft/server/level/ServerLevel";
    static final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String RAND = "net/minecraft/util/RandomSource";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";

    static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(MARKER) && mn.desc.equals("()V")) return true;
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
    }

    static void patchGrowthAccelerator(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "tick", "(L" + BSTATE + ";L" + SLEVEL + ";L" + BPOS + ";L" + RAND + ";)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();
        InsnList il = mn.instructions;

        LabelNode loop = new LabelNode(), done = new LabelNode();
        // Locals: 0=this, 1=state, 2=level, 3=pos, 4=rand, 5=x, 6=y, 7=maxY, 8=z, 9=mpos, 10=targetState
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ACCEL, "range", "I"));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new TypeInsnNode(Opcodes.NEW, MPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MPOS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        Object[] fl = {ACCEL, BSTATE, SLEVEL, BPOS, RAND, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS};
        il.add(loop);
        il.add(new FrameNode(Opcodes.F_NEW, fl.length, fl, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, done));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MPOS, "set", "(III)L" + MPOS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLEVEL, "getBlockState", "(L" + BPOS + ";)L" + BSTATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "getBlock", "()L" + BLOCK + ";", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/BonemealableBlock"));
        LabelNode next = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "immutable", "()L" + BPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "randomTick", "(L" + SLEVEL + ";L" + BPOS + ";L" + RAND + ";)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, done));

        il.add(next);
        il.add(new FrameNode(Opcodes.F_NEW, fl.length, fl, 0, new Object[]{}));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{ACCEL, BSTATE, SLEVEL, BPOS, RAND}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ACCEL, "getTickRate", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLEVEL, "scheduleTick", "(L" + BPOS + ";L" + BLOCK + ";I)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 5;
        mn.maxLocals = 11;
    }

    static void patchChestplate(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "handleGrowthTicks", "(L" + LEVEL + ";L" + PLAYER + ";)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();
        InsnList il = mn.instructions;

        LabelNode loopX = new LabelNode(), done = new LabelNode(), loopY = new LabelNode(), endY = new LabelNode();
        LabelNode loopZ = new LabelNode(), endZ = new LabelNode(), nextZ = new LabelNode();
        // Locals: 0=level, 1=player, 2=onPos, 3=cx, 4=cy, 5=cz, 6=rand, 7=slevel, 8=mpos, 9=dx, 10=dy, 11=dz, 12=state, 13=imm
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLEVEL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "getOnPos", "()L" + BPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getRandom", "()L" + RAND + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLEVEL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new TypeInsnNode(Opcodes.NEW, MPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MPOS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        Object[] fx = {LEVEL, PLAYER, BPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RAND, SLEVEL, MPOS, Opcodes.INTEGER};
        Object[] fy = {LEVEL, PLAYER, BPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RAND, SLEVEL, MPOS, Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] fz = {LEVEL, PLAYER, BPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RAND, SLEVEL, MPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

        il.add(new IntInsnNode(Opcodes.BIPUSH, -5));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(loopX);
        il.add(new FrameNode(Opcodes.F_NEW, fx.length, fx, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, done));

        il.add(new IntInsnNode(Opcodes.BIPUSH, -5));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(loopY);
        il.add(new FrameNode(Opcodes.F_NEW, fy.length, fy, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endY));

        il.add(new IntInsnNode(Opcodes.BIPUSH, -5));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(loopZ);
        il.add(new FrameNode(Opcodes.F_NEW, fz.length, fz, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextBoolean", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new VarInsnNode(Opcodes.ILOAD, 11)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MPOS, "set", "(III)L" + MPOS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLEVEL, "getBlockState", "(L" + BPOS + ";)L" + BSTATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/tags/BlockTags", "CROPS", "Lnet/minecraft/tags/TagKey;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "immutable", "()L" + BPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/blakebr0/cucumber/util/Utils", "RANDOM", "L" + RAND + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "randomTick", "(L" + SLEVEL + ";L" + BPOS + ";L" + RAND + ";)V", false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/particles/ParticleTypes", "HAPPY_VILLAGER", "Lnet/minecraft/core/particles/SimpleParticleType;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextFloat", "()F", true));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new InsnNode(Opcodes.F2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextFloat", "()F", true));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new InsnNode(Opcodes.F2D));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new LdcInsnNode(0.1d));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLEVEL, "sendParticles", "(Lnet/minecraft/core/particles/ParticleOptions;DDDIDDDD)I", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(nextZ);
        il.add(new FrameNode(Opcodes.F_NEW, fz.length, fz, 0, new Object[]{}));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopZ));
        il.add(endZ);
        il.add(new FrameNode(Opcodes.F_NEW, fy.length, fy, 0, new Object[]{}));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopY));
        il.add(endY);
        il.add(new FrameNode(Opcodes.F_NEW, fx.length, fx, 0, new Object[]{}));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopX));

        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{LEVEL, PLAYER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 17;
        mn.maxLocals = 14;
    }

    static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) analyzer.analyze(cn.name, mn);
    }

    static byte[] patchClass(byte[] in) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        if (cn.name.equals(ACCEL)) patchGrowthAccelerator(cn);
        else if (cn.name.equals(CHEST)) patchChestplate(cn);
        else throw new IllegalArgumentException("Unexpected class: " + cn.name);
        addMarker(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        try { verify(out); } catch (Throwable t) { throw new RuntimeException("verify failed for " + cn.name, t); }
        return out;
    }

    static boolean checkClass(byte[] in) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
        if (!cn.name.equals(ACCEL) && !cn.name.equals(CHEST)) throw new IllegalArgumentException("Unexpected class: " + cn.name);
        return hasMarker(cn);
    }

    public static void main(String[] args) throws Exception {
        if (args[0].equals("check")) {
            System.out.println(checkClass(Files.readAllBytes(Path.of(args[1]))) ? "PATCHED" : "UNPATCHED");
        } else if (args[0].equals("patch")) {
            byte[] res = patchClass(Files.readAllBytes(Path.of(args[1])));
            if (res == null) System.out.println("ALREADY_PATCHED");
            else {
                Files.write(Path.of(args[2]), res);
                System.out.println("PATCHED");
            }
        } else throw new IllegalArgumentException("Bad mode: " + args[0]);
    }
}
"""

JVM_VERIFY_JAVA = r"""
public class JvmVerifyMystical {
    public static void main(String[] args) throws Exception {
        ClassLoader cl = JvmVerifyMystical.class.getClassLoader();
        for (String name : args) {
            try {
                Class.forName(name, false, cl).getDeclaredMethods();
                System.out.println("OK " + name);
            } catch (VerifyError | ClassFormatError e) {
                System.out.println("VERIFY_FAIL " + name + ": " + e);
                System.exit(1);
            } catch (NoClassDefFoundError | TypeNotPresentException e) {
                System.out.println("OK_LINK " + name + " (" + e.getMessage() + ")");
            }
        }
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_asm_cp() -> str:
    roots = [
        Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm",
    ]
    mods = ("asm", "asm-tree", "asm-analysis", "asm-util", "asm-commons")
    for root in roots:
        if not root.exists():
            continue
        found = [str(sorted((root / m).rglob("*.jar"))[-1]) for m in mods if (root / m).exists() and list((root / m).rglob("*.jar"))]
        if len(found) == len(mods):
            return os.pathsep.join(found)
    raise RuntimeError("OW2 ASM 9.x JARs not found")


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchMysticalAllocs.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    res = subprocess.run(["java", "-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchMysticalAllocs", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Helper failed (rc={res.returncode}):\n{res.stdout}")
    return res.stdout.strip()


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
    return bad, bad_jij


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        states = []
        for entry in TARGET_CLASSES:
            tmp = wd / ("chk_" + entry.replace("/", "_"))
            tmp.write_bytes(zf.read(entry))
            states.append(run_helper(wd, asm_cp, "check", str(tmp)))
    return "PATCHED" if all(s == "PATCHED" for s in states) else "UNPATCHED"


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    patched_map: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry in TARGET_CLASSES:
            inp = wd / ("in_" + entry.replace("/", "_"))
            outp = wd / ("out_" + entry.replace("/", "_"))
            inp.write_bytes(zf.read(entry))
            if run_helper(wd, asm_cp, "patch", str(inp), str(outp)) == "PATCHED":
                patched_map[entry] = outp.read_bytes()
    if not patched_map:
        return "ALREADY_PATCHED"
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            data = patched_map.get(info.filename)
            if data is None:
                data = zin.read(info.filename)
            ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME if info.filename in patched_map else info.date_time)
            ni.compress_type = zipfile.ZIP_STORED if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")) else info.compress_type
            ni.external_attr = info.external_attr
            zout.writestr(ni, data)
    bad, bad_jij = verify_jar_integrity(tmp_jar)
    if bad is not None or bad_jij:
        tmp_jar.unlink(missing_ok=True)
        raise RuntimeError(f"Integrity failed: testzip={bad}, bad_jij={bad_jij}")
    os.replace(tmp_jar, jar_path)
    return "PATCHED"


def run_javap_check(jar_path: Path) -> None:
    cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
    res = subprocess.run(["javap", "-cp", str(jar_path), "-p", "-c", "-v", *cls_names], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if "Error:" in res.stdout:
        raise RuntimeError(f"javap Error in {jar_path}")


def run_jvm_verify(jar_path: Path, wd: Path) -> str:
    mc_client = Path.home() / ".gradle" / "caches" / "neoformruntime" / "artifacts" / "minecraft_26.4_client.jar"
    cp_parts = [str(wd), str(jar_path), r"C:\oalgocraft\_build\merged-suites-v4\Cucumber-Suite-26.4.jar"]
    if mc_client.exists():
        cp_parts.append(str(mc_client))
    lib_dir = Path(r"C:\oalgocraft\_tech_lab_server\libraries")
    if lib_dir.exists():
        cp_parts.extend(str(p) for p in sorted(lib_dir.rglob("*.jar")))
    src = wd / "JvmVerifyMystical.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run(["javac", str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    argfile = wd / "mys_verify.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    res = subprocess.run(["java", "-Xverify:all", f"@{argfile}", "JvmVerifyMystical", *[c[:-6].replace("/", ".") for c in TARGET_CLASSES]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0 or "VERIFY_FAIL" in res.stdout:
        raise RuntimeError(f"JVM verify failed:\n{res.stdout}")
    return f"VERIFIED_ALL={len(TARGET_CLASSES)}"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="mys_allocs_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        s1, s2 = wd / "c1.jar", wd / "c2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)
        r1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        idem = (apply_jar(s1, wd, asm_cp) == "ALREADY_PATCHED") and (h1 == sha256_file(s1))
        apply_jar(s2, wd, asm_cp)
        det = h1 == sha256_file(s2)
        bad, bad_jij = verify_jar_integrity(s1)
        run_javap_check(s1)
        jvm_v = run_jvm_verify(s1, wd)
        neg_ok = False
        neg = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg.write_bytes(zf.read("com/blakebr0/mysticalagriculture/MysticalAgriculture.class"))
        try:
            run_helper(wd, asm_cp, "check", str(neg))
        except RuntimeError:
            neg_ok = True
        print(f"SELF_TEST r1={r1} IDEM={idem} DET={det} NEG={neg_ok} testzip={bad} bad_jij={len(bad_jij)} javap_err=0 jvm={jvm_v} sha256={h1[:12]}")
        if not (idem and det and neg_ok and bad is None and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="mys_allocs_patch_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st = check_jar(args.jar, wd, asm_cp)
            print(f"CHECK {args.jar.name}: {st}")
            return 0 if st == "PATCHED" else 1
        res = apply_jar(args.jar, wd, asm_cp)
        run_javap_check(args.jar)
        print(f"APPLY {args.jar.name}: {res} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
