#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing PneumaticCraft SDL3 mouse bugs & stream allocs on MC 26.4.

Fixes (pneumaticcraft-repressurized-8.2.25+mc26.4.jar):
  1. ItemSearcherScreen.mouseClicked: button == 0 -> button == 1 (scrollbar unclickable).
  2. ArmorStatMoveScreen.mouseClicked: button < 2 -> (button == 1 || button == 3);
     mouseReleased: (button == 0 || button == 1) -> (button == 1 || button == 3).
     (Keeps button == 2 middle-click left/right flip.)
  3. WidgetTextField.mouseClicked: button == 1 -> button == 3 (right-click clears field,
     left-click no longer wipes typed text).
  4. WidgetComboBox.mouseClicked: button == 0 -> button == 1 (dropdowns unclickable).
  5. WidgetFluidStack.mouseClicked: tableswitch {0->dec, 1->inc, 2->clear} ->
     SDL3 tableswitch {1->dec, 2->clear, 3->inc}.
  6. RemoteEditorScreen.mouseClicked: tableswitch {0->drag, 1->ctx, 2->mid} ->
     SDL3 tableswitch {1->drag, 2->mid, 3->ctx}.
  7. VortexEntity.tick: replaces BlockPos.betweenClosedStream(AABB).filter().forEach()
     with zero-alloc BlockPos.MutableBlockPos nested loop.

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\pneumaticcraft-repressurized-8.2.25+mc26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASSES = (
    "me/desht/pneumaticcraft/client/gui/ItemSearcherScreen.class",
    "me/desht/pneumaticcraft/client/gui/pneumatic_armor/ArmorStatMoveScreen.class",
    "me/desht/pneumaticcraft/client/gui/widget/WidgetTextField.class",
    "me/desht/pneumaticcraft/client/gui/widget/WidgetComboBox.class",
    "me/desht/pneumaticcraft/client/gui/widget/WidgetFluidStack.class",
    "me/desht/pneumaticcraft/client/gui/remote/RemoteEditorScreen.class",
    "me/desht/pneumaticcraft/common/entity/projectile/VortexEntity.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchPncFixes {
    static final String MARKER = "oalgo$pncSdl3Fixes264";
    static final String SEARCH = "me/desht/pneumaticcraft/client/gui/ItemSearcherScreen";
    static final String ARMOR_MOVE = "me/desht/pneumaticcraft/client/gui/pneumatic_armor/ArmorStatMoveScreen";
    static final String TEXT = "me/desht/pneumaticcraft/client/gui/widget/WidgetTextField";
    static final String COMBO = "me/desht/pneumaticcraft/client/gui/widget/WidgetComboBox";
    static final String FLUID = "me/desht/pneumaticcraft/client/gui/widget/WidgetFluidStack";
    static final String REMOTE = "me/desht/pneumaticcraft/client/gui/remote/RemoteEditorScreen";
    static final String VORTEX = "me/desht/pneumaticcraft/common/entity/projectile/VortexEntity";

    static final String BPOS = "net/minecraft/core/BlockPos";
    static final String MPOS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";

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

    static void patchLocalIfne(MethodNode mn, int localIdx, int expected) {
        int found = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) insn).var == localIdx) {
                AbstractInsnNode n1 = nextReal(insn);
                if (n1 != null && n1.getOpcode() == Opcodes.IFNE) {
                    mn.instructions.insertBefore(n1, new InsnNode(Opcodes.ICONST_1));
                    ((JumpInsnNode) n1).setOpcode(Opcodes.IF_ICMPNE);
                    found++;
                }
            }
        }
        if (found != expected) throw new IllegalStateException(mn.name + " expected " + expected + ", got " + found);
    }

    static void patchLocalEq1To3(MethodNode mn, int localIdx, int expected) {
        int found = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) insn).var == localIdx) {
                AbstractInsnNode n1 = nextReal(insn);
                if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1) {
                    AbstractInsnNode n2 = nextReal(n1);
                    if (n2 != null && n2.getOpcode() == Opcodes.IF_ICMPNE) {
                        mn.instructions.set(n1, new InsnNode(Opcodes.ICONST_3));
                        found++;
                    }
                }
            }
        }
        if (found != expected) throw new IllegalStateException(mn.name + " expected " + expected + ", got " + found);
    }

    static void patchTable012To123(MethodNode mn) {
        // GLFW {0:left, 1:right, 2:middle} -> SDL3 {1:left, 2:middle, 3:right}
        int found = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TableSwitchInsnNode ts && ts.min == 0 && ts.max == 2 && ts.labels.size() == 3) {
                LabelNode left = ts.labels.get(0);
                LabelNode right = ts.labels.get(1);
                LabelNode middle = ts.labels.get(2);
                ts.min = 1;
                ts.max = 3;
                ts.labels.set(0, left);   // 1 = Left
                ts.labels.set(1, middle); // 2 = Middle
                ts.labels.set(2, right);  // 3 = Right
                found++;
            }
        }
        if (found != 1) throw new IllegalStateException(mn.name + ": expected 1 tableswitch(0..2), got " + found);
    }

    static void patchArmorStatMove(ClassNode cn) {
        // mouseClicked: replace `iload 7; iconst_2; if_icmpge skip` (meaning btn == 0 || btn == 1)
        // with SDL3: `iload 7; iconst_1; if_icmpeq doRep; iload 7; iconst_3; if_icmpne skip; doRep:`
        MethodNode mc = reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        int patchedMc = 0;
        for (AbstractInsnNode insn = mc.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) insn).var == 7) {
                AbstractInsnNode n1 = nextReal(insn);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                if (n1 != null && n1.getOpcode() == Opcodes.ICONST_2 && n2 != null && n2.getOpcode() == Opcodes.IF_ICMPGE) {
                    LabelNode skip = ((JumpInsnNode) n2).label;
                    LabelNode doRep = new LabelNode();
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ILOAD, 7));
                    rep.add(new InsnNode(Opcodes.ICONST_1));
                    rep.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, doRep));
                    rep.add(new VarInsnNode(Opcodes.ILOAD, 7));
                    rep.add(new InsnNode(Opcodes.ICONST_3));
                    rep.add(new JumpInsnNode(Opcodes.IF_ICMPNE, skip));
                    rep.add(doRep);
                    rep.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                            ARMOR_MOVE, "net/minecraft/client/input/MouseButtonEvent",
                            Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER
                    }, 0, new Object[]{}));
                    mc.instructions.insertBefore(insn, rep);
                    mc.instructions.remove(insn);
                    mc.instructions.remove(n1);
                    mc.instructions.remove(n2);
                    patchedMc++;
                    break;
                }
            }
        }
        if (patchedMc != 1) throw new IllegalStateException("ArmorStatMoveScreen.mouseClicked: expected 1 site, got " + patchedMc);

        // mouseReleased: replace `iload 6; ifeq doRel; iload 6; iconst_1; if_icmpne skip`
        // with `iload 6; iconst_1; if_icmpeq doRel; iload 6; iconst_3; if_icmpne skip`
        MethodNode mr = reqMethod(cn, "mouseReleased", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z");
        int patchedMr = 0;
        for (AbstractInsnNode insn = mr.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) insn).var == 6) {
                AbstractInsnNode n1 = nextReal(insn);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2);
                AbstractInsnNode n4 = n3 == null ? null : nextReal(n3);
                if (n1 != null && n1.getOpcode() == Opcodes.IFEQ
                        && n2 != null && n2.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) n2).var == 6
                        && n3 != null && n3.getOpcode() == Opcodes.ICONST_1
                        && n4 != null && n4.getOpcode() == Opcodes.IF_ICMPNE) {
                    mr.instructions.insertBefore(n1, new InsnNode(Opcodes.ICONST_1));
                    ((JumpInsnNode) n1).setOpcode(Opcodes.IF_ICMPEQ);
                    mr.instructions.set(n3, new InsnNode(Opcodes.ICONST_3));
                    patchedMr++;
                    break;
                }
            }
        }
        if (patchedMr != 1) throw new IllegalStateException("ArmorStatMoveScreen.mouseReleased: expected 1 site, got " + patchedMr);
    }

    static void patchVortex(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "tick", "()V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();

        LabelNode afterScan = new LabelNode();
        LabelNode notSlow = new LabelNode();
        LabelNode loopX = new LabelNode(), loopY = new LabelNode(), endY = new LabelNode();
        LabelNode loopZ = new LabelNode(), endZ = new LabelNode(), nextZ = new LabelNode();

        // Locals: 0=this, 1=level, 2=minX, 3=minY, 4=minZ, 5=maxX, 6=maxY, 7=maxZ, 8=mpos, 9=x, 10=y, 11=z, 12=aabb
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/projectile/ThrowableProjectile", "tick", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VORTEX, "level", "()L" + LEVEL + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, afterScan));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VORTEX, "getBoundingBox", "()L" + AABB + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 12));

        // minX/Y/Z = Mth.floor(bb.min*), maxX/Y/Z = Mth.floor(bb.max*)
        emitFloorField(mn.instructions, 12, "minX", 2);
        emitFloorField(mn.instructions, 12, "minY", 3);
        emitFloorField(mn.instructions, 12, "minZ", 4);
        emitFloorField(mn.instructions, 12, "maxX", 5);
        emitFloorField(mn.instructions, 12, "maxY", 6);
        emitFloorField(mn.instructions, 12, "maxZ", 7);

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, MPOS));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MPOS, "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));

        Object[] fx = {VORTEX, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER};
        Object[] fy = {VORTEX, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] fz = {VORTEX, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 9));
        mn.instructions.add(loopX);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, fx.length, fx, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, afterScan));

        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));
        mn.instructions.add(loopY);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, fy.length, fy, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endY));

        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 11));
        mn.instructions.add(loopZ);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, fz.length, fz, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endZ));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MPOS, "set", "(III)L" + MPOS + ";", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VORTEX, "vortexBreakable", "(L" + LEVEL + ";L" + BPOS + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "immutable", "()L" + BPOS + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VORTEX, "handleVortexCollision", "(L" + BPOS + ";)V", false));

        mn.instructions.add(nextZ);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, fz.length, fz, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(11, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, loopZ));

        mn.instructions.add(endZ);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, fy.length, fy, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(10, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, loopY));

        mn.instructions.add(endY);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, fx.length, fx, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(9, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, loopX));

        mn.instructions.add(afterScan);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{VORTEX, LEVEL}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VORTEX, "getDeltaMovement", "()L" + VEC3 + ";", false));
        mn.instructions.add(new LdcInsnNode(0.99d));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "scale", "(D)L" + VEC3 + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VORTEX, "setDeltaMovement", "(L" + VEC3 + ";)V", false));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VORTEX, "getDeltaMovement", "()L" + VEC3 + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "lengthSqr", "()D", false));
        mn.instructions.add(new LdcInsnNode(0.1d));
        mn.instructions.add(new InsnNode(Opcodes.DCMPG));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFGE, notSlow));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VORTEX, "discard", "()V", false));

        mn.instructions.add(notSlow);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{VORTEX, LEVEL}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 5;
        mn.maxLocals = 13;
    }

    static void emitFloorField(InsnList il, int bbVar, String field, int destVar) {
        il.add(new VarInsnNode(Opcodes.ALOAD, bbVar));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, field, "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, destVar));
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
        switch (cn.name) {
            case SEARCH -> patchLocalIfne(reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z"), 7, 1);
            case ARMOR_MOVE -> patchArmorStatMove(cn);
            case TEXT -> patchLocalEq1To3(reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z"), 3, 1);
            case COMBO -> patchLocalIfne(reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z"), 7, 1);
            case FLUID -> patchTable012To123(reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z"));
            case REMOTE -> patchTable012To123(reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z"));
            case VORTEX -> {
                boolean ok = false;
                for (MethodNode m : cn.methods) {
                    if (m.name.equals("handleVortexCollision") && m.desc.equals("(Lnet/minecraft/core/BlockPos;)V")
                            && (m.access & Opcodes.ACC_STATIC) == 0) ok = true;
                }
                if (!ok) throw new IllegalStateException("Missing VortexEntity.handleVortexCollision(BlockPos)V");
                patchVortex(cn);
            }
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
        if (!cn.name.equals(SEARCH) && !cn.name.equals(ARMOR_MOVE) && !cn.name.equals(TEXT)
                && !cn.name.equals(COMBO) && !cn.name.equals(FLUID) && !cn.name.equals(REMOTE) && !cn.name.equals(VORTEX)) {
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
public class JvmVerifyPnc {
    public static void main(String[] args) throws Exception {
        ClassLoader cl = JvmVerifyPnc.class.getClassLoader();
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
    src = wd / "PatchPncFixes.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    res = subprocess.run(["java", "-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchPncFixes", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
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
    src = wd / "JvmVerifyPnc.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run(["javac", str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    argfile = wd / "pnc_verify.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    res = subprocess.run(["java", "-Xverify:all", f"@{argfile}", "JvmVerifyPnc", *[c[:-6].replace("/", ".") for c in TARGET_CLASSES]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0 or "VERIFY_FAIL" in res.stdout:
        raise RuntimeError(f"JVM verify failed:\n{res.stdout}")
    return f"VERIFIED_ALL={len(TARGET_CLASSES)}"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="pnc_fixes_selftest_") as td:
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
            neg.write_bytes(zf.read("me/desht/pneumaticcraft/PneumaticCraftRepressurized.class"))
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
    with tempfile.TemporaryDirectory(prefix="pnc_fixes_patch_") as td:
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
