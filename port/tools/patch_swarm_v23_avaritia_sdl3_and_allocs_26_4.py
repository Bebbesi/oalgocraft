#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing Re-Avaritia SDL3 mouse bugs & stream allocs on MC 26.4.

Fixes (Re-Avaritia-neoforge-26.4-1.4.4-release.jar):
  1. TesseractChannelScreen.mouseClicked: first button == 1 (search clear on isMouseOver)
     -> button == 3 (Right-click under MC 26.4 SDL3; left-click was wiping search box!).
     Leaves scrollbar drag (second button == 1) and mouseReleased (button == 1) untouched;
     AvaritiaConfigScreen is already SDL3-clean (1/1) post-#3801.
  2. WorldUtils.getPositionsFromBox(BlockPos, BlockPos): returns BlockPos.betweenClosed(a, b)
     directly instead of wrapping BlockPos.betweenClosedStream(a, b).iterator() in a lambda.
  3. FireBallEntity.onHitBlock: replaces both BlockPos.betweenClosedStream + lambda calls
     with zero-alloc BlockPos.MutableBlockPos nested loops.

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\Re-Avaritia-neoforge-26.4-1.4.4-release.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASSES = (
    "committee/nova/mods/avaritia/client/screen/TesseractChannelScreen.class",
    "committee/nova/mods/avaritia/api/utils/WorldUtils.class",
    "committee/nova/mods/avaritia/common/entity/ball/FireBallEntity.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchAvaritiaFixes {
    static final String MARKER = "oalgo$avaritiaFixes264";
    static final String CONFIG = "committee/nova/mods/avaritia/client/screen/AvaritiaConfigScreen";
    static final String TESS = "committee/nova/mods/avaritia/client/screen/TesseractChannelScreen";
    static final String WORLD_UTILS = "committee/nova/mods/avaritia/api/utils/WorldUtils";
    static final String FIREBALL = "committee/nova/mods/avaritia/common/entity/ball/FireBallEntity";
    static final String MOUSE_EVT = "net/minecraft/client/input/MouseButtonEvent";
    static final String BPOS = "net/minecraft/core/BlockPos";
    static final String MPOS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    static final String SPLAYER = "net/minecraft/server/level/ServerPlayer";

    static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(MARKER) && mn.desc.equals("()V")) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getNext();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) c = c.getNext();
        return c;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
    }

    static void patchDirectBtn(MethodNode mn, int oldBtn, int newBtn, int expected) {
        int found = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                if (mi.owner.equals(MOUSE_EVT) && mi.name.equals("button") && mi.desc.equals("()I")) {
                    AbstractInsnNode n1 = nextReal(mi);
                    if (oldBtn == 0 && n1 != null && n1.getOpcode() == Opcodes.IFNE) {
                        mn.instructions.insertBefore(n1, new InsnNode(newBtn == 1 ? Opcodes.ICONST_1 : Opcodes.ICONST_3));
                        ((JumpInsnNode) n1).setOpcode(Opcodes.IF_ICMPNE);
                        found++;
                    } else if (oldBtn == 1 && n1 != null && n1.getOpcode() == Opcodes.ICONST_1) {
                        AbstractInsnNode n2 = nextReal(n1);
                        if (n2 != null && n2.getOpcode() == Opcodes.IF_ICMPNE) {
                            mn.instructions.set(n1, new InsnNode(newBtn == 3 ? Opcodes.ICONST_3 : Opcodes.ICONST_1));
                            found++;
                        }
                    }
                }
            }
        }
        if (found != expected) {
            throw new IllegalStateException(mn.name + " old=" + oldBtn + ": expected " + expected + ", got " + found);
        }
    }

    static void patchWorldUtils(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getPositionsFromBox", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Ljava/lang/Iterable;");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BPOS, "betweenClosed",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Ljava/lang/Iterable;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 2;
    }

    static void emitLoop(InsnList il, String owner, int radius, boolean sandToGlass, int baseLocal, LabelNode exitTarget) {
        // Locals: 0=this, 3=ServerPlayer, 4=hitPos, base=level, base+1=cx, base+2=cy, base+3=cz, base+4=mpos, base+5=dx, base+6=dy, base+7=dz
        int lvl = baseLocal, cx = baseLocal + 1, cy = baseLocal + 2, cz = baseLocal + 3;
        int mp = baseLocal + 4, dx = baseLocal + 5, dy = baseLocal + 6, dz = baseLocal + 7;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, lvl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, cx));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, cy));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, cz));
        il.add(new TypeInsnNode(Opcodes.NEW, MPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MPOS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, mp));

        LabelNode loopX = new LabelNode();
        LabelNode loopY = new LabelNode(), endY = new LabelNode();
        LabelNode loopZ = new LabelNode(), endZ = new LabelNode();
        LabelNode nextZ = new LabelNode();

        Object[] fx = new Object[]{owner, "net/minecraft/world/phys/BlockHitResult", "net/minecraft/world/entity/Entity",
                SPLAYER, BPOS, BSTATE, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER};
        Object[] fy = new Object[]{owner, "net/minecraft/world/phys/BlockHitResult", "net/minecraft/world/entity/Entity",
                SPLAYER, BPOS, BSTATE, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] fz = new Object[]{owner, "net/minecraft/world/phys/BlockHitResult", "net/minecraft/world/entity/Entity",
                SPLAYER, BPOS, BSTATE, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

        il.add(new IntInsnNode(Opcodes.BIPUSH, -radius));
        il.add(new VarInsnNode(Opcodes.ISTORE, dx));
        il.add(loopX);
        il.add(new FrameNode(Opcodes.F_NEW, fx.length, fx, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, dx));
        il.add(new IntInsnNode(Opcodes.BIPUSH, radius));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, exitTarget));

        il.add(new IntInsnNode(Opcodes.BIPUSH, -radius));
        il.add(new VarInsnNode(Opcodes.ISTORE, dy));
        il.add(loopY);
        il.add(new FrameNode(Opcodes.F_NEW, fy.length, fy, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, dy));
        il.add(new IntInsnNode(Opcodes.BIPUSH, radius));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endY));

        il.add(new IntInsnNode(Opcodes.BIPUSH, -radius));
        il.add(new VarInsnNode(Opcodes.ISTORE, dz));
        il.add(loopZ);
        il.add(new FrameNode(Opcodes.F_NEW, fz.length, fz, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, dz));
        il.add(new IntInsnNode(Opcodes.BIPUSH, radius));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, mp));
        il.add(new VarInsnNode(Opcodes.ILOAD, cx));
        il.add(new VarInsnNode(Opcodes.ILOAD, dx));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, cy));
        il.add(new VarInsnNode(Opcodes.ILOAD, dy));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, cz));
        il.add(new VarInsnNode(Opcodes.ILOAD, dz));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MPOS, "set", "(III)L" + MPOS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        if (sandToGlass) {
            il.add(new VarInsnNode(Opcodes.ALOAD, lvl));
            il.add(new VarInsnNode(Opcodes.ALOAD, mp));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BPOS + ";)L" + BSTATE + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "SAND", "L" + BLOCK + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "is", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, mp));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "immutable", "()L" + BPOS + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "GLASS", "L" + BLOCK + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BSTATE + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "checkedPlaceBlock",
                    "(L" + SPLAYER + ";L" + BPOS + ";L" + BSTATE + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
        } else {
            il.add(new VarInsnNode(Opcodes.ALOAD, lvl));
            il.add(new VarInsnNode(Opcodes.ALOAD, mp));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isEmptyBlock", "(L" + BPOS + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, mp));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "immutable", "()L" + BPOS + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "FIRE", "L" + BLOCK + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BSTATE + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "checkedPlaceBlock",
                    "(L" + SPLAYER + ";L" + BPOS + ";L" + BSTATE + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
        }

        il.add(nextZ);
        il.add(new FrameNode(Opcodes.F_NEW, fz.length, fz, 0, new Object[]{}));
        il.add(new IincInsnNode(dz, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopZ));

        il.add(endZ);
        il.add(new FrameNode(Opcodes.F_NEW, fy.length, fy, 0, new Object[]{}));
        il.add(new IincInsnNode(dy, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopY));

        il.add(endY);
        il.add(new FrameNode(Opcodes.F_NEW, fx.length, fx, 0, new Object[]{}));
        il.add(new IincInsnNode(dx, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopX));
    }

    static void patchFireBall(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "onHitBlock", "(Lnet/minecraft/world/phys/BlockHitResult;)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();

        LabelNode end = new LabelNode();
        LabelNode notObs = new LabelNode();
        LabelNode notSand = new LabelNode();

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/projectile/ThrowableProjectile",
                "onHitBlock", "(Lnet/minecraft/world/phys/BlockHitResult;)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FIREBALL, "level", "()L" + LEVEL + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, end));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FIREBALL, "getOwner", "()Lnet/minecraft/world/entity/Entity;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, SPLAYER));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, end));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SPLAYER));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/BlockHitResult", "getBlockPos", "()L" + BPOS + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FIREBALL, "level", "()L" + LEVEL + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BPOS + ";)L" + BSTATE + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "OBSIDIAN", "L" + BLOCK + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "is", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, notObs));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FIREBALL, "level", "()L" + LEVEL + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "LAVA", "L" + BLOCK + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BSTATE + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "setBlockAndUpdate", "(L" + BPOS + ";L" + BSTATE + ";)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, end));

        mn.instructions.add(notObs);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{FIREBALL, "net/minecraft/world/phys/BlockHitResult",
                "net/minecraft/world/entity/Entity", SPLAYER, BPOS, BSTATE}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "SAND", "L" + BLOCK + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "is", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, notSand));
        emitLoop(mn.instructions, FIREBALL, 2, true, 6, end);

        mn.instructions.add(notSand);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{FIREBALL, "net/minecraft/world/phys/BlockHitResult",
                "net/minecraft/world/entity/Entity", SPLAYER, BPOS, BSTATE}, 0, new Object[]{}));
        emitLoop(mn.instructions, FIREBALL, 1, false, 6, end);

        mn.instructions.add(end);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{FIREBALL, "net/minecraft/world/phys/BlockHitResult"}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 6;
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

    static void patchTesseractSearchClear(MethodNode mn) {
        // Patch ONLY the first `button() == 1` check (search.isMouseOver -> setValue("")).
        // Verify the block invokes EditBox.setValue("") and leave the second `button() == 1` (scrollbar) untouched.
        int seen = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                if (mi.owner.equals(MOUSE_EVT) && mi.name.equals("button") && mi.desc.equals("()I")) {
                    AbstractInsnNode n1 = nextReal(mi);
                    AbstractInsnNode n2 = (n1 != null) ? nextReal(n1) : null;
                    if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1 && n2 != null && n2.getOpcode() == Opcodes.IF_ICMPNE) {
                        seen++;
                        if (seen == 1) {
                            // Sanity check: confirm search field clear sits in this branch before target label
                            LabelNode endTarget = ((JumpInsnNode) n2).label;
                            boolean hasSetValue = false;
                            for (AbstractInsnNode c = n2.getNext(); c != null && c != endTarget; c = c.getNext()) {
                                if (c instanceof MethodInsnNode m && m.owner.equals("net/minecraft/client/gui/components/EditBox")
                                        && m.name.equals("setValue")) {
                                    hasSetValue = true;
                                    break;
                                }
                            }
                            if (!hasSetValue) {
                                throw new IllegalStateException("First button()==1 branch in TesseractChannelScreen.mouseClicked is not search clear");
                            }
                            mn.instructions.set(n1, new InsnNode(Opcodes.ICONST_3));
                        }
                    }
                }
            }
        }
        if (seen != 2) {
            throw new IllegalStateException("TesseractChannelScreen.mouseClicked: expected 2 button()==1 checks (search clear + scrollbar), got " + seen);
        }
    }

    static byte[] patchClass(byte[] in) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        switch (cn.name) {
            case TESS -> {
                MethodNode mc = reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
                patchTesseractSearchClear(mc);
            }
            case WORLD_UTILS -> patchWorldUtils(cn);
            case FIREBALL -> patchFireBall(cn);
            default -> throw new IllegalArgumentException("Unexpected class: " + cn.name);
        }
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
        if (!cn.name.equals(TESS) && !cn.name.equals(WORLD_UTILS) && !cn.name.equals(FIREBALL)) {
            throw new IllegalArgumentException("Unexpected class: " + cn.name);
        }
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
public class JvmVerifyAvaritia {
    public static void main(String[] args) throws Exception {
        ClassLoader cl = JvmVerifyAvaritia.class.getClassLoader();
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
    src = wd / "PatchAvaritiaFixes.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    res = subprocess.run(["java", "-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchAvaritiaFixes", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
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
    cp_parts = [str(wd), str(jar_path)]
    if mc_client.exists():
        cp_parts.append(str(mc_client))
    lib_dir = Path(r"C:\oalgocraft\_tech_lab_server\libraries")
    if lib_dir.exists():
        cp_parts.extend(str(p) for p in sorted(lib_dir.rglob("*.jar")))
    src = wd / "JvmVerifyAvaritia.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run(["javac", str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    argfile = wd / "ava_verify.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    res = subprocess.run(["java", "-Xverify:all", f"@{argfile}", "JvmVerifyAvaritia", *[c[:-6].replace("/", ".") for c in TARGET_CLASSES]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0 or "VERIFY_FAIL" in res.stdout:
        raise RuntimeError(f"JVM verify failed:\n{res.stdout}")
    return f"VERIFIED_ALL={len(TARGET_CLASSES)}"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="ava_fixes_selftest_") as td:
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
            neg.write_bytes(zf.read("committee/nova/mods/avaritia/Const.class"))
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
    with tempfile.TemporaryDirectory(prefix="ava_fixes_patch_") as td:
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
