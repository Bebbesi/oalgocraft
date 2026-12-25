#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 4 Slice 17 (MC 26.4).

Targets (--target):
  macaws           Macaws-Suite-26.4.jar
    - GothicWindow.setWasInteractedWith: stop mutating singleton Block field
      wasInteractedWith (permanently disables auto-connection for all gothic windows
      of that variant after one hammer right-click; mirrors Wave 3 ConnectedWindow fix).
    - Desk.getStateForPlacement: set FACING_TWO_DIRECTIONAL before calling TableState()
      so TableState reads the placed facing instead of default NORTH.
    - Couch.getStateForPlacement: set FACING before calling StairState() so StairState
      reads the placed facing instead of default NORTH.

  supermartijn642  SuperMartijn642-Suite-26.4.jar
    - PlayerActivityTracker$ActiveTime.compareTo: tie-break equal lastActiveTime by
      player UUID so TreeSet does not drop/collide simultaneous logouts.
    - PlayerActivityTracker.onPlayerLeave: remove prior ActiveTime from sortedActiveTimes
      when overwriting lastActiveTimePerPlayer.
    - PlayerActivityTracker.onServerTick: skip deactivating players still in onlinePlayers
      (and only clear lastActiveTimePerPlayer if it still points to the removed entry).
    - PlayerActivityTracker.read: guard Optional.get() and UUID int[4] length; deduplicate
      prior sortedActiveTimes entry if the same UUID appears twice.
    - ServerChunkLoadingCapability.removeChunkLoader: null-guard chunkLoadersPerPlayer and
      availableChunksPerPlayer lookups (matching loadedChunksPerPlayer and client side).
    - ChunkLoaderBlockEntity.setOwner: removeChunkLoader(this) before changing a non-null
      owner to a different UUID so the old owner's entries/chunks do not leak.
    - ChunkLoaderCache.read: guard Optional.get(), ChunkLoaderType.byIndex null, and
      owner UUID int[4] length (return null on malformed NBT).
    - ChunkLoadingCapability.lambda$read$0 / lambda$read$1 and
      ClientChunkLoadingCapability.lambda$readServerInfo$0 / $1 / $3: null-guard
      ChunkLoaderCache and guard Optional.get() + UUID int[4] length.
    - BlockEntityBasePacket.handle(BlockPos, PacketContext): catch ClassCastException
      around handle(BlockEntity, PacketContext) (the catch inside getTileEntity is erased
      and dead code, so mismatched BE types crash packet handling).

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS with explicit F_NEW frames only
(never ClassWriter.COMPUTE_FRAMES), CheckClassAdapter + BasicVerifier.
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_CLASSES: dict[str, list[str]] = {
    "macaws": [
        "com/mcwwindows/kikoz/objects/GothicWindow.class",
        "com/mcwfurnitures/kikoz/objects/Desk.class",
        "com/mcwfurnitures/kikoz/objects/Couch.class",
    ],
    "supermartijn642": [
        "com/supermartijn642/chunkloaders/capability/PlayerActivityTracker$ActiveTime.class",
        "com/supermartijn642/chunkloaders/capability/PlayerActivityTracker.class",
        "com/supermartijn642/chunkloaders/capability/ServerChunkLoadingCapability.class",
        "com/supermartijn642/chunkloaders/ChunkLoaderBlockEntity.class",
        "com/supermartijn642/chunkloaders/capability/ChunkLoaderCache.class",
        "com/supermartijn642/chunkloaders/capability/ChunkLoadingCapability.class",
        "com/supermartijn642/chunkloaders/capability/ClientChunkLoadingCapability.class",
        "com/supermartijn642/core/network/BlockEntityBasePacket.class",
    ],
}

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchW4Slice17 {
    static void die(String msg) {
        System.err.println("PRECONDITION_FAIL: " + msg);
        System.exit(2);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, false), 0);
        for (MethodNode mn : check.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException(
                    "VERIFY_FAIL " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static boolean isReal(AbstractInsnNode n) {
        return n != null && n.getOpcode() >= 0;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && !isReal(n)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && !isReal(n)) n = n.getPrevious();
        return n;
    }

    static AbstractInsnNode firstReal(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isReal(n)) return n;
        }
        return null;
    }

    static void clearCode(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
    }

    static FrameNode frameFull(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static boolean hasCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals(owner)
                    && mi.name.equals(name)
                    && (desc == null || mi.desc.equals(desc))) {
                return true;
            }
        }
        return false;
    }

    static int callIndex(MethodNode mn, String owner, String name, String desc) {
        int idx = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals(owner)
                    && mi.name.equals(name)
                    && (desc == null || mi.desc.equals(desc))) {
                return idx;
            }
            if (isReal(n)) idx++;
        }
        return -1;
    }

    static FieldInsnNode findFieldInsn(MethodNode mn, int opcode, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == opcode
                    && fi.owner.equals(owner)
                    && fi.name.equals(name)) {
                return fi;
            }
        }
        return null;
    }

    static void patchMacaws(String rel, ClassNode cn, boolean[] changed) {
        switch (rel) {
            case "com/mcwwindows/kikoz/objects/GothicWindow.class" -> {
                MethodNode mn = findMethod(cn, "setWasInteractedWith",
                    "(ZLnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V");
                if (mn == null) die("GothicWindow.setWasInteractedWith missing");
                AbstractInsnNode first = firstReal(mn);
                if (first != null && first.getOpcode() == Opcodes.RETURN && nextReal(first) == null
                        && mn.tryCatchBlocks.isEmpty()) {
                    return;
                }
                if (findFieldInsn(mn, Opcodes.PUTFIELD, cn.name, "wasInteractedWith") == null) {
                    die("GothicWindow.setWasInteractedWith unexpected body");
                }
                clearCode(mn);
                mn.instructions.add(new InsnNode(Opcodes.RETURN));
                changed[0] = true;
            }
            case "com/mcwfurnitures/kikoz/objects/Desk.class" -> {
                String bs = "net/minecraft/world/level/block/state/BlockState";
                String ctx = "net/minecraft/world/item/context/BlockPlaceContext";
                String dir = "net/minecraft/core/Direction";
                String prop = "net/minecraft/world/level/block/state/properties/Property";
                String enumProp = "net/minecraft/world/level/block/state/properties/EnumProperty";
                String tableDesc = "(L" + bs + ";Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;)L" + bs + ";";
                MethodNode mn = findMethod(cn, "getStateForPlacement", "(L" + ctx + ";)L" + bs + ";");
                if (mn == null) die("Desk.getStateForPlacement missing");
                int iTable = callIndex(mn, cn.name, "TableState", tableDesc);
                int iSet = callIndex(mn, bs, "setValue", "(L" + prop + ";Ljava/lang/Comparable;)Ljava/lang/Object;");
                if (iTable < 0 || iSet < 0) die("Desk.getStateForPlacement unexpected calls");
                if (iSet < iTable) return;
                if (findFieldInsn(mn, Opcodes.GETSTATIC, cn.name, "FACING_TWO_DIRECTIONAL") == null
                        || findFieldInsn(mn, Opcodes.GETSTATIC, cn.name + "$1", "$SwitchMap$net$minecraft$core$Direction") == null) {
                    die("Desk.getStateForPlacement missing expected fields");
                }
                clearCode(mn);
                LabelNode l1 = new LabelNode(), l2 = new LabelNode(), l3 = new LabelNode(),
                          l4 = new LabelNode(), lDef = new LabelNode(), lMerge = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ctx, "getHorizontalDirection", "()L" + dir + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
                    "com/mcwfurnitures/kikoz/objects/FurnitureObjectNonFaceable",
                    "getStateForPlacement", "(L" + ctx + ";)L" + bs + ";", false));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FACING_TWO_DIRECTIONAL", "L" + enumProp + ";"));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name + "$1", "$SwitchMap$net$minecraft$core$Direction", "[I"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, dir, "ordinal", "()I", false));
                il.add(new InsnNode(Opcodes.IALOAD));
                il.add(new TableSwitchInsnNode(1, 4, lDef, l1, l2, l3, l4));
                Object[] loc = new Object[]{cn.name, ctx, dir};
                Object[] stPre = new Object[]{bs, enumProp};
                il.add(l1); il.add(frameFull(loc, stPre));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, dir, "EAST", "L" + dir + ";"));
                il.add(new JumpInsnNode(Opcodes.GOTO, lMerge));
                il.add(l2); il.add(frameFull(loc, stPre));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, dir, "NORTH", "L" + dir + ";"));
                il.add(new JumpInsnNode(Opcodes.GOTO, lMerge));
                il.add(l3); il.add(frameFull(loc, stPre));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, dir, "EAST", "L" + dir + ";"));
                il.add(new JumpInsnNode(Opcodes.GOTO, lMerge));
                il.add(l4); il.add(frameFull(loc, stPre));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, dir, "NORTH", "L" + dir + ";"));
                il.add(new JumpInsnNode(Opcodes.GOTO, lMerge));
                il.add(lDef); il.add(frameFull(loc, stPre));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, dir, "NORTH", "L" + dir + ";"));
                il.add(lMerge); il.add(frameFull(loc, new Object[]{bs, enumProp, dir}));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bs, "setValue",
                    "(L" + prop + ";Ljava/lang/Comparable;)Ljava/lang/Object;", false));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, bs));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ctx, "getLevel", "()Lnet/minecraft/world/level/Level;", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ctx, "getClickedPos", "()Lnet/minecraft/core/BlockPos;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "TableState", tableDesc, false));
                il.add(new InsnNode(Opcodes.ARETURN));
                changed[0] = true;
            }
            case "com/mcwfurnitures/kikoz/objects/Couch.class" -> {
                String bs = "net/minecraft/world/level/block/state/BlockState";
                String ctx = "net/minecraft/world/item/context/BlockPlaceContext";
                String dir = "net/minecraft/core/Direction";
                String prop = "net/minecraft/world/level/block/state/properties/Property";
                String enumProp = "net/minecraft/world/level/block/state/properties/EnumProperty";
                String stairDesc = "(L" + bs + ";Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;)L" + bs + ";";
                MethodNode mn = findMethod(cn, "getStateForPlacement", "(L" + ctx + ";)L" + bs + ";");
                if (mn == null) die("Couch.getStateForPlacement missing");
                int iStair = callIndex(mn, cn.name, "StairState", stairDesc);
                int iSet = callIndex(mn, bs, "setValue", "(L" + prop + ";Ljava/lang/Comparable;)Ljava/lang/Object;");
                if (iStair < 0 || iSet < 0) die("Couch.getStateForPlacement unexpected calls");
                if (iSet < iStair) return;
                if (findFieldInsn(mn, Opcodes.GETSTATIC, cn.name, "FACING") == null
                        || !hasCall(mn, "net/minecraft/world/level/block/Block", "getStateForPlacement", "(L" + ctx + ";)L" + bs + ";")) {
                    die("Couch.getStateForPlacement missing expected refs");
                }
                clearCode(mn);
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ctx, "getHorizontalDirection", "()L" + dir + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, dir, "getClockWise", "()L" + dir + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
                    "net/minecraft/world/level/block/Block", "getStateForPlacement", "(L" + ctx + ";)L" + bs + ";", false));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FACING", "L" + enumProp + ";"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bs, "setValue",
                    "(L" + prop + ";Ljava/lang/Comparable;)Ljava/lang/Object;", false));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, bs));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ctx, "getLevel", "()Lnet/minecraft/world/level/Level;", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ctx, "getClickedPos", "()Lnet/minecraft/core/BlockPos;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "StairState", stairDesc, false));
                il.add(new InsnNode(Opcodes.ARETURN));
                changed[0] = true;
            }
            default -> die("Unexpected macaws class: " + rel);
        }
    }

    static boolean patchPlayerOptGuard(MethodNode mn, String owner, String tagClass, String uuidUtil) {
        if (hasCall(mn, "java/util/Optional", "isEmpty", "()Z")) return false;
        // Original starts: aload_1; ldc "player"; getIntArray; Optional.get; checkcast [I; uuidFromIntArray; astore_2
        AbstractInsnNode n0 = firstReal(mn);
        AbstractInsnNode n1 = nextReal(n0);
        AbstractInsnNode n2 = nextReal(n1);
        AbstractInsnNode n3 = nextReal(n2);
        AbstractInsnNode n4 = nextReal(n3);
        AbstractInsnNode n5 = nextReal(n4);
        AbstractInsnNode n6 = nextReal(n5);
        if (!(n0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 1
                && n1 instanceof LdcInsnNode l1 && "player".equals(l1.cst)
                && n2 instanceof MethodInsnNode m2 && m2.owner.equals(tagClass) && m2.name.equals("getIntArray")
                && n3 instanceof MethodInsnNode m3 && m3.owner.equals("java/util/Optional") && m3.name.equals("get")
                && n4 instanceof TypeInsnNode t4 && t4.getOpcode() == Opcodes.CHECKCAST && "[I".equals(t4.desc)
                && n5 instanceof MethodInsnNode m5 && m5.owner.equals(uuidUtil) && m5.name.equals("uuidFromIntArray")
                && n6 instanceof VarInsnNode v6 && v6.getOpcode() == Opcodes.ASTORE && v6.var == 2)) {
            die(owner + "." + mn.name + " unexpected prefix");
        }
        AbstractInsnNode after = n6.getNext();
        LabelNode lHasOpt = new LabelNode(), lValidLen = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g.add(new LdcInsnNode("player"));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tagClass, "getIntArray", "(Ljava/lang/String;)Ljava/util/Optional;", false));
        g.add(new VarInsnNode(Opcodes.ASTORE, 2));
        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, lHasOpt));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lHasOpt);
        g.add(frameFull(new Object[]{owner, tagClass, "java/util/Optional"}, new Object[]{}));
        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        g.add(new TypeInsnNode(Opcodes.CHECKCAST, "[I"));
        g.add(new VarInsnNode(Opcodes.ASTORE, 3));
        g.add(new VarInsnNode(Opcodes.ALOAD, 3));
        g.add(new InsnNode(Opcodes.ARRAYLENGTH));
        g.add(new InsnNode(Opcodes.ICONST_4));
        g.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lValidLen));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lValidLen);
        g.add(frameFull(new Object[]{owner, tagClass, "java/util/Optional", "[I"}, new Object[]{}));
        g.add(new VarInsnNode(Opcodes.ALOAD, 3));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, uuidUtil, "uuidFromIntArray", "([I)Ljava/util/UUID;", false));
        g.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.remove(n0);
        mn.instructions.remove(n1);
        mn.instructions.remove(n2);
        mn.instructions.remove(n3);
        mn.instructions.remove(n4);
        mn.instructions.remove(n5);
        mn.instructions.remove(n6);
        mn.instructions.insertBefore(after, g);
        return true;
    }

    static boolean prependCacheNullGuard(MethodNode mn, String owner, String cacheClass) {
        AbstractInsnNode n0 = firstReal(mn);
        AbstractInsnNode n1 = nextReal(n0);
        AbstractInsnNode n2 = nextReal(n1);
        if (n0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 1
                && n1 instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFNONNULL
                && n2 instanceof InsnNode i2 && i2.getOpcode() == Opcodes.RETURN) {
            return false;
        }
        LabelNode lOk = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lOk);
        g.add(frameFull(new Object[]{owner, cacheClass}, new Object[]{}));
        mn.instructions.insertBefore(n0, g);
        return true;
    }

    static void placeSkipLabel(MethodNode mn, AbstractInsnNode target, LabelNode label, Object[] fallbackLocals) {
        FrameNode existing = null;
        for (AbstractInsnNode p = target.getPrevious(); p != null && !isReal(p); p = p.getPrevious()) {
            if (p instanceof FrameNode fn) {
                existing = fn;
                break;
            }
        }
        if (existing != null) {
            mn.instructions.insertBefore(existing, label);
        } else {
            mn.instructions.insertBefore(target, label);
            mn.instructions.insert(label, frameFull(fallbackLocals, new Object[]{}));
        }
    }

    static void patchSuperMartijn642(String rel, ClassNode cn, boolean[] changed) {
        String pat = "com/supermartijn642/chunkloaders/capability/PlayerActivityTracker";
        String at = pat + "$ActiveTime";
        String cache = "com/supermartijn642/chunkloaders/capability/ChunkLoaderCache";
        String clType = "com/supermartijn642/chunkloaders/ChunkLoaderType";
        String clBe = "com/supermartijn642/chunkloaders/ChunkLoaderBlockEntity";
        String cap = "com/supermartijn642/chunkloaders/capability/ChunkLoadingCapability";
        String srvCap = "com/supermartijn642/chunkloaders/capability/ServerChunkLoadingCapability";
        String tag = "net/minecraft/nbt/CompoundTag";
        String listTag = "net/minecraft/nbt/ListTag";
        String uuid = "java/util/UUID";
        String uuidUtil = "net/minecraft/core/UUIDUtil";
        String bpos = "net/minecraft/core/BlockPos";
        String level = "net/minecraft/world/level/Level";
        String beClass = "net/minecraft/world/level/block/entity/BlockEntity";

        switch (rel) {
            case "com/supermartijn642/chunkloaders/capability/PlayerActivityTracker$ActiveTime.class" -> {
                MethodNode mn = findMethod(cn, "compareTo", "(L" + at + ";)I");
                if (mn == null) die("ActiveTime.compareTo missing");
                if (hasCall(mn, uuid, "compareTo", "(L" + uuid + ";)I")) return;
                if (!hasCall(mn, "java/lang/Long", "compare", "(JJ)I")) {
                    die("ActiveTime.compareTo unexpected body");
                }
                clearCode(mn);
                LabelNode lTie = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, at, "lastActiveTime", "J"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, at, "lastActiveTime", "J"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "compare", "(JJ)I", false));
                il.add(new VarInsnNode(Opcodes.ISTORE, 2));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lTie));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lTie);
                il.add(frameFull(new Object[]{at, at, Opcodes.INTEGER}, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, at, "player", "L" + uuid + ";"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, at, "player", "L" + uuid + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, uuid, "compareTo", "(L" + uuid + ";)I", false));
                il.add(new InsnNode(Opcodes.IRETURN));
                changed[0] = true;
            }
            case "com/supermartijn642/chunkloaders/capability/PlayerActivityTracker.class" -> {
                boolean c = false;
                // 1) onPlayerLeave: remove prior ActiveTime from sortedActiveTimes
                String loEv = "net/neoforged/neoforge/event/entity/player/PlayerEvent$PlayerLoggedOutEvent";
                MethodNode leave = findMethod(cn, "onPlayerLeave", "(L" + loEv + ";)V");
                if (leave == null) die("PlayerActivityTracker.onPlayerLeave missing");
                if (!hasCall(leave, "java/util/SortedSet", "remove", "(Ljava/lang/Object;)Z")) {
                    if (!hasCall(leave, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;")) {
                        die("PlayerActivityTracker.onPlayerLeave unexpected body");
                    }
                    clearCode(leave);
                    LabelNode lAdd = new LabelNode();
                    InsnList il = leave.instructions;
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, loEv, "getEntity",
                        "()Lnet/minecraft/world/entity/player/Player;", false));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                        "getUUID", "()L" + uuid + ";", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "onlinePlayers", "Ljava/util/Set;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "remove", "(Ljava/lang/Object;)Z", true));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(new TypeInsnNode(Opcodes.NEW, at));
                    il.add(new InsnNode(Opcodes.DUP));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
                    il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, at, "<init>", "(L" + uuid + ";J)V", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "lastActiveTimePerPlayer", "Ljava/util/Map;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
                        "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, at));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new JumpInsnNode(Opcodes.IFNULL, lAdd));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "sortedActiveTimes", "Ljava/util/SortedSet;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/SortedSet", "remove", "(Ljava/lang/Object;)Z", true));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(lAdd);
                    il.add(frameFull(new Object[]{loEv, uuid, at, at}, new Object[]{}));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "sortedActiveTimes", "Ljava/util/SortedSet;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/SortedSet", "add", "(Ljava/lang/Object;)Z", true));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(new InsnNode(Opcodes.ICONST_1));
                    il.add(new FieldInsnNode(Opcodes.PUTSTATIC, pat, "dirty", "Z"));
                    il.add(new InsnNode(Opcodes.RETURN));
                    c = true;
                }

                // 2) onServerTick: skip online players and guard stale map entry removal
                String tkEv = "net/neoforged/neoforge/event/tick/ServerTickEvent$Post";
                MethodNode tick = findMethod(cn, "onServerTick", "(L" + tkEv + ";)V");
                if (tick == null) die("PlayerActivityTracker.onServerTick missing");
                if (!hasCall(tick, "java/util/Set", "contains", "(Ljava/lang/Object;)Z")) {
                    InvokeDynamicInsnNode indy = null;
                    for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof InvokeDynamicInsnNode id && "accept".equals(id.name)) {
                            indy = (InvokeDynamicInsnNode) id.clone(Collections.emptyMap());
                            break;
                        }
                    }
                    if (indy == null) die("PlayerActivityTracker.onServerTick missing lambda indy");
                    clearCode(tick);
                    LabelNode lLoop = new LabelNode(), lNotOnline = new LabelNode(),
                              lSkipMapRemove = new LabelNode(), lAfterForEach = new LabelNode(),
                              lExit = new LabelNode();
                    Object[] loopLoc = new Object[]{tkEv, Opcodes.LONG};
                    Object[] bodyLoc = new Object[]{tkEv, Opcodes.LONG, at};
                    InsnList il = tick.instructions;
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, pat, "getInactivityTimeout", "()J", false));
                    il.add(new InsnNode(Opcodes.LSUB));
                    il.add(new VarInsnNode(Opcodes.LSTORE, 1));
                    il.add(lLoop);
                    il.add(frameFull(loopLoc, new Object[]{}));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "sortedActiveTimes", "Ljava/util/SortedSet;"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/SortedSet", "isEmpty", "()Z", true));
                    il.add(new JumpInsnNode(Opcodes.IFNE, lExit));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "sortedActiveTimes", "Ljava/util/SortedSet;"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/SortedSet", "first", "()Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, at));
                    il.add(new InsnNode(Opcodes.DUP));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, at, "lastActiveTime", "J"));
                    il.add(new VarInsnNode(Opcodes.LLOAD, 1));
                    il.add(new InsnNode(Opcodes.LCMP));
                    il.add(new JumpInsnNode(Opcodes.IFGE, lExit));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "sortedActiveTimes", "Ljava/util/SortedSet;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/SortedSet", "remove", "(Ljava/lang/Object;)Z", true));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "onlinePlayers", "Ljava/util/Set;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, at, "player", "L" + uuid + ";"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lNotOnline));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "lastActiveTimePerPlayer", "Ljava/util/Map;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, at, "player", "L" + uuid + ";"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lLoop));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "lastActiveTimePerPlayer", "Ljava/util/Map;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, at, "player", "L" + uuid + ";"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                    il.add(lNotOnline);
                    il.add(frameFull(bodyLoc, new Object[]{}));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "lastActiveTimePerPlayer", "Ljava/util/Map;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, at, "player", "L" + uuid + ";"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lSkipMapRemove));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "lastActiveTimePerPlayer", "Ljava/util/Map;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, at, "player", "L" + uuid + ";"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(lSkipMapRemove);
                    il.add(frameFull(bodyLoc, new Object[]{}));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "activePlayers", "Ljava/util/Set;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, at, "player", "L" + uuid + ";"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "remove", "(Ljava/lang/Object;)Z", true));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(new InsnNode(Opcodes.ICONST_1));
                    il.add(new FieldInsnNode(Opcodes.PUTSTATIC, pat, "dirty", "Z"));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, pat, "isInactivityTimeOutEnabled", "()Z", false));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterForEach));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        "net/neoforged/neoforge/server/ServerLifecycleHooks", "getCurrentServer",
                        "()Lnet/minecraft/server/MinecraftServer;", false));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer",
                        "getAllLevels", "()Ljava/lang/Iterable;", false));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(indy);
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable",
                        "forEach", "(Ljava/util/function/Consumer;)V", true));
                    il.add(lAfterForEach);
                    il.add(frameFull(bodyLoc, new Object[]{}));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                    il.add(lExit);
                    il.add(frameFull(loopLoc, new Object[]{}));
                    il.add(new InsnNode(Opcodes.RETURN));
                    c = true;
                }

                // 3) read(CompoundTag): guard Optional.get() & int[4] length & dedup sortedActiveTimes
                MethodNode read = findMethod(cn, "read", "(L" + tag + ";)V");
                if (read == null) die("PlayerActivityTracker.read missing");
                if (!hasCall(read, "java/util/Optional", "isEmpty", "()Z")) {
                    if (!hasCall(read, tag, "getListOrEmpty", "(Ljava/lang/String;)L" + listTag + ";")) {
                        die("PlayerActivityTracker.read unexpected body");
                    }
                    clearCode(read);
                    LabelNode lLoop = new LabelNode(), lDone = new LabelNode(),
                              lIsTag = new LabelNode(), lHasKeys = new LabelNode(),
                              lHasPlayer = new LabelNode(), lValidLen = new LabelNode(),
                              lHasTime = new LabelNode(), lAdd = new LabelNode();
                    Object[] loopLoc = new Object[]{tag, listTag, "java/util/Iterator"};
                    Object[] entryLoc = new Object[]{tag, listTag, "java/util/Iterator", "net/minecraft/nbt/Tag", tag};
                    InsnList il = read.instructions;
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new LdcInsnNode("times"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tag, "getListOrEmpty", "(Ljava/lang/String;)L" + listTag + ";", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, listTag, "iterator", "()Ljava/util/Iterator;", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                    il.add(lLoop);
                    il.add(frameFull(loopLoc, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/Tag"));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new TypeInsnNode(Opcodes.INSTANCEOF, tag));
                    il.add(new JumpInsnNode(Opcodes.IFNE, lIsTag));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                    il.add(lIsTag);
                    il.add(frameFull(new Object[]{tag, listTag, "java/util/Iterator", "net/minecraft/nbt/Tag"}, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, tag));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    il.add(new LdcInsnNode("player"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tag, "contains", "(Ljava/lang/String;)Z", false));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    il.add(new LdcInsnNode("time"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tag, "contains", "(Ljava/lang/String;)Z", false));
                    il.add(new JumpInsnNode(Opcodes.IFNE, lHasKeys));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                    il.add(lHasKeys);
                    il.add(frameFull(entryLoc, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    il.add(new LdcInsnNode("player"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tag, "getIntArray", "(Ljava/lang/String;)Ljava/util/Optional;", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 5));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
                    il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
                    il.add(lHasPlayer);
                    il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[I"));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 6));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    il.add(new InsnNode(Opcodes.ARRAYLENGTH));
                    il.add(new InsnNode(Opcodes.ICONST_4));
                    il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lLoop));
                    il.add(lValidLen);
                    il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    il.add(new LdcInsnNode("time"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tag, "getLong", "(Ljava/lang/String;)Ljava/util/Optional;", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 7));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
                    il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
                    il.add(lHasTime);
                    il.add(new TypeInsnNode(Opcodes.NEW, at));
                    il.add(new InsnNode(Opcodes.DUP));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, uuidUtil, "uuidFromIntArray", "([I)L" + uuid + ";", false));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Long"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
                    il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, at, "<init>", "(L" + uuid + ";J)V", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 5));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "activePlayers", "Ljava/util/Set;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, at, "player", "L" + uuid + ";"));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "lastActiveTimePerPlayer", "Ljava/util/Map;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, at, "player", "L" + uuid + ";"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
                        "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(Opcodes.CHECKCAST, at));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 6));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    il.add(new JumpInsnNode(Opcodes.IFNULL, lAdd));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "sortedActiveTimes", "Ljava/util/SortedSet;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/SortedSet", "remove", "(Ljava/lang/Object;)Z", true));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(lAdd);
                    il.add(frameFull(new Object[]{tag, listTag, "java/util/Iterator", "net/minecraft/nbt/Tag", tag, at, at, "java/util/Optional"}, new Object[]{}));
                    il.add(new FieldInsnNode(Opcodes.GETSTATIC, pat, "sortedActiveTimes", "Ljava/util/SortedSet;"));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/SortedSet", "add", "(Ljava/lang/Object;)Z", true));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                    il.add(lDone);
                    il.add(frameFull(loopLoc, new Object[]{}));
                    il.add(new InsnNode(Opcodes.RETURN));
                    c = true;
                }
                if (c) changed[0] = true;
            }
            case "com/supermartijn642/chunkloaders/capability/ServerChunkLoadingCapability.class" -> {
                MethodNode mn = findMethod(cn, "removeChunkLoader", "(L" + clBe + ";)V");
                if (mn == null) die("ServerChunkLoadingCapability.removeChunkLoader missing");
                boolean g6 = false, g8a = false, g8b = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 6) {
                        AbstractInsnNode nx = nextReal(n);
                        if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) g6 = true;
                    }
                    if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 8) {
                        AbstractInsnNode nx = nextReal(n);
                        if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                            if (!g8a) g8a = true;
                            else g8b = true;
                        }
                    }
                }
                if (g6 && g8a && g8b) return;
                if (g6 || g8a || g8b) die("ServerChunkLoadingCapability.removeChunkLoader partial patch state");

                // 1) Guard playerLoaders (local 6) around lines 93..123
                AbstractInsnNode astore6 = null;
                AbstractInsnNode cacheMapGet = null;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (astore6 == null && n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 6) {
                        astore6 = n;
                    } else if (astore6 != null && cacheMapGet == null && n instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETFIELD && "chunkLoaderCacheMap".equals(fi.name)) {
                        cacheMapGet = prevReal(n); // aload_0
                        break;
                    }
                }
                if (astore6 == null || cacheMapGet == null) die("ServerChunkLoadingCapability local 6 site missing");

                // 2) Guard availableChunks (local 8) around set.remove(chunk) (lines 390..399)
                AbstractInsnNode availRemStart = null;
                AbstractInsnNode availRemEnd = null;
                for (AbstractInsnNode n = cacheMapGet; n != null; n = n.getNext()) {
                    if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 8) {
                        AbstractInsnNode nx = nextReal(n);
                        if (nx instanceof VarInsnNode v12 && v12.getOpcode() == Opcodes.ALOAD && v12.var == 12) {
                            availRemStart = n;
                            AbstractInsnNode popNode = nextReal(nextReal(nx));
                            if (popNode == null || popNode.getOpcode() != Opcodes.POP) {
                                die("ServerChunkLoadingCapability local 8 remove unexpected end");
                            }
                            availRemEnd = nextReal(popNode); // iinc 11, 1
                            break;
                        }
                    }
                }
                if (availRemStart == null || availRemEnd == null) die("ServerChunkLoadingCapability local 8 remove site missing");

                // 3) Guard availableChunks (local 8) around isEmpty() (lines 412..433)
                AbstractInsnNode availEmptyStart = null;
                AbstractInsnNode availEmptyEnd = null;
                for (AbstractInsnNode n = availRemEnd; n != null; n = n.getNext()) {
                    if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 8) {
                        AbstractInsnNode nx = nextReal(n);
                        if (nx instanceof MethodInsnNode mi && "isEmpty".equals(mi.name)) {
                            availEmptyStart = n;
                            for (AbstractInsnNode m = nx; m != null; m = m.getNext()) {
                                if (m instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                                        && ti.desc.endsWith("PackedChunkLoaderRemoved")) {
                                    availEmptyEnd = prevReal(m); // aload_0
                                    break;
                                }
                            }
                            break;
                        }
                    }
                }
                if (availEmptyStart == null || availEmptyEnd == null) die("ServerChunkLoadingCapability local 8 isEmpty site missing");

                // Capture existing frame locals at availEmptyStart / availEmptyEnd (after outer loop exits)
                Object[] outerLoc = new Object[]{
                    srvCap, clBe, bpos, "net/minecraft/world/level/ChunkPos", "java/util/Set",
                    uuid, "java/util/Set", "java/util/Set", "java/util/Set", Opcodes.INTEGER
                };
                Object[] innerLoc = new Object[]{
                    srvCap, clBe, bpos, "net/minecraft/world/level/ChunkPos", "java/util/Set",
                    uuid, "java/util/Set", "java/util/Set", "java/util/Set", Opcodes.INTEGER,
                    Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/level/ChunkPos"
                };
                Object[] sixLoc = new Object[]{
                    srvCap, clBe, bpos, "net/minecraft/world/level/ChunkPos", "java/util/Set",
                    uuid, "java/util/Set"
                };

                LabelNode lSkip6 = new LabelNode();
                InsnList i6 = new InsnList();
                i6.add(new VarInsnNode(Opcodes.ALOAD, 6));
                i6.add(new JumpInsnNode(Opcodes.IFNULL, lSkip6));
                mn.instructions.insert(astore6, i6);
                placeSkipLabel(mn, cacheMapGet, lSkip6, sixLoc);

                LabelNode lSkip8a = new LabelNode();
                InsnList i8a = new InsnList();
                i8a.add(new VarInsnNode(Opcodes.ALOAD, 8));
                i8a.add(new JumpInsnNode(Opcodes.IFNULL, lSkip8a));
                mn.instructions.insertBefore(availRemStart, i8a);
                placeSkipLabel(mn, availRemEnd, lSkip8a, innerLoc);

                LabelNode lSkip8b = new LabelNode();
                InsnList i8b = new InsnList();
                i8b.add(new VarInsnNode(Opcodes.ALOAD, 8));
                i8b.add(new JumpInsnNode(Opcodes.IFNULL, lSkip8b));
                mn.instructions.insertBefore(availEmptyStart, i8b);
                placeSkipLabel(mn, availEmptyEnd, lSkip8b, outerLoc);
                changed[0] = true;
            }
            case "com/supermartijn642/chunkloaders/ChunkLoaderBlockEntity.class" -> {
                MethodNode mn = findMethod(cn, "setOwner", "(L" + uuid + ";)V");
                if (mn == null) die("ChunkLoaderBlockEntity.setOwner missing");
                if (hasCall(mn, srvCap, "removeChunkLoader", "(L" + clBe + ";)V")) return;
                FieldInsnNode fiLevel = findFieldInsn(mn, Opcodes.GETFIELD, clBe, "level");
                if (fiLevel == null) fiLevel = findFieldInsn(mn, Opcodes.GETFIELD, beClass, "level");
                if (fiLevel == null || !hasCall(mn, srvCap, "addChunkLoader", "(L" + clBe + ";)V")) {
                    die("ChunkLoaderBlockEntity.setOwner unexpected body");
                }
                String lvlOwner = fiLevel.owner;
                clearCode(mn);
                LabelNode lAssign = new LabelNode(), lRet = new LabelNode();
                Object[] loc = new Object[]{clBe, uuid};
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, lvlOwner, "level", "L" + level + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, level, "isClientSide", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, clBe, "owner", "L" + uuid + ";"));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lAssign));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, clBe, "owner", "L" + uuid + ";"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, uuid, "equals", "(Ljava/lang/Object;)Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lAssign));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, lvlOwner, "level", "L" + level + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cap, "get", "(L" + level + ";)L" + cap + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cap, "castServer", "()L" + srvCap + ";", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, srvCap, "removeChunkLoader", "(L" + clBe + ";)V", false));
                il.add(lAssign);
                il.add(frameFull(loc, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, clBe, "owner", "L" + uuid + ";"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, clBe, "dataChanged", "()V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, lvlOwner, "level", "L" + level + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cap, "get", "(L" + level + ";)L" + cap + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cap, "castServer", "()L" + srvCap + ";", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, srvCap, "addChunkLoader", "(L" + clBe + ";)V", false));
                il.add(lRet);
                il.add(frameFull(loc, new Object[]{}));
                il.add(new InsnNode(Opcodes.RETURN));
                changed[0] = true;
            }
            case "com/supermartijn642/chunkloaders/capability/ChunkLoaderCache.class" -> {
                MethodNode mn = findMethod(cn, "read", "(L" + tag + ";)L" + cache + ";");
                if (mn == null) die("ChunkLoaderCache.read missing");
                if (hasCall(mn, "java/util/Optional", "isEmpty", "()Z")) return;
                if (!hasCall(mn, clType, "byIndex", "(I)L" + clType + ";")) {
                    die("ChunkLoaderCache.read unexpected body");
                }
                clearCode(mn);
                LabelNode lHasPos = new LabelNode(), lHasType = new LabelNode(),
                          lHasTypeVal = new LabelNode(), lHasOwner = new LabelNode(),
                          lValidOwner = new LabelNode(), lNull = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new LdcInsnNode("chunkLoaderPos"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tag, "getLong", "(Ljava/lang/String;)Ljava/util/Optional;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lNull));
                il.add(lHasPos);
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new LdcInsnNode("chunkLoaderType"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tag, "getInt", "(Ljava/lang/String;)Ljava/util/Optional;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lNull));
                il.add(lHasType);
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, clType, "byIndex", "(I)L" + clType + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
                il.add(lHasTypeVal);
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new LdcInsnNode("owner"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tag, "getIntArray", "(Ljava/lang/String;)Ljava/util/Optional;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lNull));
                il.add(lHasOwner);
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[I"));
                il.add(new VarInsnNode(Opcodes.ASTORE, 5));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new InsnNode(Opcodes.ARRAYLENGTH));
                il.add(new InsnNode(Opcodes.ICONST_4));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNull));
                il.add(lValidOwner);
                il.add(new TypeInsnNode(Opcodes.NEW, cache));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Long"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, bpos, "of", "(J)L" + bpos + ";", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, uuidUtil, "uuidFromIntArray", "([I)L" + uuid + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cache, "<init>",
                    "(L" + bpos + ";L" + clType + ";L" + uuid + ";)V", false));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lNull);
                il.add(frameFull(new Object[]{tag}, new Object[]{}));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new InsnNode(Opcodes.ARETURN));
                changed[0] = true;
            }
            case "com/supermartijn642/chunkloaders/capability/ChunkLoadingCapability.class" -> {
                boolean c = false;
                MethodNode l0 = findMethod(cn, "lambda$read$0", "(L" + cache + ";)V");
                if (l0 == null) die("ChunkLoadingCapability.lambda$read$0 missing");
                c |= prependCacheNullGuard(l0, cn.name, cache);
                MethodNode l1 = findMethod(cn, "lambda$read$1", "(L" + tag + ";)V");
                if (l1 == null) die("ChunkLoadingCapability.lambda$read$1 missing");
                c |= patchPlayerOptGuard(l1, cn.name, tag, uuidUtil);
                if (c) changed[0] = true;
            }
            case "com/supermartijn642/chunkloaders/capability/ClientChunkLoadingCapability.class" -> {
                boolean c = false;
                MethodNode l0 = findMethod(cn, "lambda$readServerInfo$0", "(L" + cache + ";)V");
                if (l0 == null) die("ClientChunkLoadingCapability.lambda$readServerInfo$0 missing");
                c |= prependCacheNullGuard(l0, cn.name, cache);
                MethodNode l1 = findMethod(cn, "lambda$readServerInfo$1", "(L" + tag + ";)V");
                if (l1 == null) die("ClientChunkLoadingCapability.lambda$readServerInfo$1 missing");
                c |= patchPlayerOptGuard(l1, cn.name, tag, uuidUtil);
                MethodNode l3 = findMethod(cn, "lambda$readServerInfo$3", "(L" + tag + ";)V");
                if (l3 == null) die("ClientChunkLoadingCapability.lambda$readServerInfo$3 missing");
                c |= patchPlayerOptGuard(l3, cn.name, tag, uuidUtil);
                if (c) changed[0] = true;
            }
            case "com/supermartijn642/core/network/BlockEntityBasePacket.class" -> {
                String pCtx = "com/supermartijn642/core/network/PacketContext";
                MethodNode mn = findMethod(cn, "handle", "(L" + bpos + ";L" + pCtx + ";)V");
                if (mn == null) die("BlockEntityBasePacket.handle(BlockPos,PacketContext) missing");
                for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                    if ("java/lang/ClassCastException".equals(tcb.type)) return;
                }
                if (!hasCall(mn, cn.name, "getTileEntity", "(L" + pCtx + ";)L" + beClass + ";")
                        || !hasCall(mn, cn.name, "handle", "(L" + beClass + ";L" + pCtx + ";)V")) {
                    die("BlockEntityBasePacket.handle unexpected calls");
                }
                clearCode(mn);
                LabelNode lTryStart = new LabelNode(), lTryEnd = new LabelNode(),
                          lCatch = new LabelNode(), lDone = new LabelNode();
                Object[] loc = new Object[]{cn.name, bpos, pCtx, beClass};
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getTileEntity",
                    "(L" + pCtx + ";)L" + beClass + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
                il.add(lTryStart);
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "handle",
                    "(L" + beClass + ";L" + pCtx + ";)V", false));
                il.add(lTryEnd);
                il.add(new JumpInsnNode(Opcodes.GOTO, lDone));
                il.add(lCatch);
                il.add(frameFull(loc, new Object[]{"java/lang/ClassCastException"}));
                il.add(new InsnNode(Opcodes.POP));
                il.add(lDone);
                il.add(frameFull(loc, new Object[]{}));
                il.add(new InsnNode(Opcodes.RETURN));
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/ClassCastException"));
                changed[0] = true;
            }
            default -> die("Unexpected supermartijn642 class: " + rel);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) die("Usage: PatchW4Slice17 <target> <checkOnly> <manifest>");
        String target = args[0];
        boolean checkOnly = Boolean.parseBoolean(args[1]);
        Path manifest = Path.of(args[2]);
        boolean anyChanged = false;
        for (String line : Files.readAllLines(manifest)) {
            if (line.isBlank()) continue;
            String[] parts = line.split("\t");
            String rel = parts[0];
            Path inPath = Path.of(parts[1]);
            Path outPath = Path.of(parts[2]);
            ClassNode cn = readClass(Files.readAllBytes(inPath));
            boolean[] changed = {false};
            switch (target) {
                case "macaws" -> patchMacaws(rel, cn, changed);
                case "supermartijn642" -> patchSuperMartijn642(rel, cn, changed);
                default -> die("Unknown target: " + target);
            }
            if (changed[0]) {
                anyChanged = true;
                byte[] out = writeAndVerify(cn);
                if (checkOnly) {
                    System.out.println("PENDING " + rel);
                } else {
                    Files.write(outPath, out);
                    System.out.println("PATCHED " + rel + " (" + out.length + " bytes)");
                }
            } else {
                System.out.println("OK " + rel);
            }
        }
        System.exit(checkOnly && anyChanged ? 10 : 0);
    }
}
"""


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    fn = zi.filename
                    if fn in seen or is_signature_entry(fn):
                        continue
                    seen.add(fn)
                    data = replacements[fn] if fn in replacements else zin.read(zi)
                    write_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_java_tool(tmp_dir: Path, asm_jars: list[Path]) -> list[str]:
    src = tmp_dir / "PatchW4Slice17.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    res = subprocess.run([javac, "-cp", cp, "-d", str(tmp_dir), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return [str(tmp_dir), *(str(p) for p in asm_jars)]


def check_bad_jij(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for n in zf.namelist():
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                with zipfile.ZipFile(io.BytesIO(zf.read(n))) as jz:
                    if jz.testzip() is not None:
                        bad.append(n)
    return bad


def run_target(target: str, jar_path: Path, check_only: bool, asm_jars: list[Path]) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    classes = TARGET_CLASSES[target]
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [c for c in classes if c not in names]
        if missing:
            print(f"PRECONDITION_FAIL: missing classes in {jar_path.name}: {missing}", file=sys.stderr)
            return 2

        with tempfile.TemporaryDirectory(prefix="w4s17_asm_") as td:
            td_path = Path(td)
            cp_parts = compile_java_tool(td_path, asm_jars)
            manifest = td_path / "manifest.tsv"
            lines = []
            for idx, cls_rel in enumerate(classes):
                in_p = td_path / f"in_{idx}.class"
                out_p = td_path / f"out_{idx}.class"
                in_p.write_bytes(zf.read(cls_rel))
                lines.append(f"{cls_rel}\t{in_p}\t{out_p}")
            manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")

            java = find_java_tool("java")
            res = subprocess.run(
                [java, "-cp", os.pathsep.join(cp_parts), "PatchW4Slice17", target, str(check_only).lower(), str(manifest)],
                capture_output=True,
                text=True,
            )
            if res.stdout:
                print(res.stdout, end="")
            if res.stderr:
                print(res.stderr, end="", file=sys.stderr)
            if res.returncode == 2:
                return 2
            if check_only:
                if res.returncode == 10:
                    return 1
                if res.returncode == 0:
                    return 0
                raise RuntimeError(f"PatchW4Slice17 failed with rc={res.returncode}")
            if res.returncode != 0:
                raise RuntimeError(f"PatchW4Slice17 failed with rc={res.returncode}")

            replacements: dict[str, bytes] = {}
            for idx, cls_rel in enumerate(classes):
                out_p = td_path / f"out_{idx}.class"
                if out_p.exists():
                    replacements[cls_rel] = out_p.read_bytes()

    if not replacements:
        print(f"ALREADY_CLEAN {target} ({jar_path.name})")
        return 0

    rewrite_jar(jar_path, replacements)
    print(f"APPLIED {target} ({jar_path.name}): repl={len(replacements)} sha256={sha256_file(jar_path)}")
    return 0


def run_self_test(target: str, src_jar: Path, asm_jars: list[Path]) -> int:
    with tempfile.TemporaryDirectory(prefix="w4s17_st_") as td:
        td_path = Path(td)
        a = td_path / "run_a.jar"
        b = td_path / "run_b.jar"
        neg = td_path / "neg.jar"
        shutil.copy2(src_jar, a)
        shutil.copy2(src_jar, b)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("dummy.txt", b"not a mod")

        rc_a1 = run_target(target, a, False, asm_jars)
        sha_a1 = sha256_file(a)
        rc_a2 = run_target(target, a, False, asm_jars)
        sha_a2 = sha256_file(a)
        rc_chk = run_target(target, a, True, asm_jars)
        rc_b1 = run_target(target, b, False, asm_jars)
        sha_b1 = sha256_file(b)
        rc_neg = run_target(target, neg, True, asm_jars)

        with zipfile.ZipFile(a, "r") as zf:
            names = zf.namelist()
            tz = zf.testzip()
            dups = len(names) - len(set(names))
        bad_jij = check_bad_jij(a)

        idem = (rc_a1 == 0 and rc_a2 == 0 and sha_a1 == sha_a2 and rc_chk == 0)
        det = (rc_b1 == 0 and sha_a1 == sha_b1)
        neg_ok = (rc_neg == 2)
        print(
            f"SELF_TEST[{target}]: IDEM={idem} DET={det} NEG={neg_ok} "
            f"testzip={tz} dups={dups} bad_jij={bad_jij} sha256={sha_a1}"
        )
        return 0 if (idem and det and neg_ok and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", required=True, choices=sorted(TARGET_CLASSES.keys()))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", type=Path, default=None)
    ap.add_argument("jar", type=Path)
    args = ap.parse_args()

    asm_jars = find_asm_jars(args.asm_dir)
    if args.self_test:
        return run_self_test(args.target, args.jar, asm_jars)
    if args.check:
        return run_target(args.target, args.jar, True, asm_jars)
    return run_target(args.target, args.jar, False, asm_jars)


if __name__ == "__main__":
    raise SystemExit(main())
