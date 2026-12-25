#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Slice 7 (Wave 4).

Targets two canonical JARs (auto-detected by entry layout):
- Tinkers-Suite-26.4.jar (4 classes):
  1. slimeknights/tconstruct/world/entity/ArmoredSlimeEntity.remove:
     skip child setup when EntityType.create(...) returns null (prevents NPE /
     AssertionError under -ea when splitting slimes fail to spawn).
  2. slimeknights/tconstruct/world/worldgen/trees/feature/SlimeTreeFeature:
     - encapsulate placed BlockPos into BoundingBox in setLog/placeAir/setLeaf/placeVine
       so place() returns true and updateLeaves() updates leaf distances from 7.
     - pass foliagePositions (local 5) instead of trunkBlockPosSet (local 4) to placeCanopy().
     - guard random.nextInt(config.randomHeight) via oalgo$randHeight() when randomHeight <= 0.
     (Preserves OalgoTinkersCache.DIRECTIONS inside updateLeaves().)
  3. slimeknights/tconstruct/smeltery/block/entity/module/MultitankFuelModule:
     guard ResourceHandler slot-0 queries in getFuelInfo() and getLastFluid() against
     null or 0-slot handlers via oalgo$isSlot0Empty / oalgo$getSlot0Stack / oalgo$getSlot0Cap.
  4. slimeknights/tconstruct/smeltery/block/entity/module/MeltingModuleInventory.readFromTag:
     clamp parsed "size" to [0, 10920] via oalgo$clampSize() before Arrays.copyOf().

- Bronze-Suite-26.4.jar (1 class):
  5. com/khazoda/bronze/item/Trowel.onUseTick:
     verify level.isLoaded(hit.getBlockPos()) && player.distanceToSqr(hit.getLocation()) <= 100.0
     via oalgo$isTargetValid() before getBlockState()/setBlock() on tick 4.

Uses OW2 ASM 9.x with EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames,
CheckClassAdapter + BasicVerifier, and full-classpath HotSpot java -Xverify:all.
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

from jar_tools import find_asm_classpath, find_java_tool, rewrite_jar_atomic, sha256_file

TINKERS_CLASSES = (
    "slimeknights/tconstruct/world/entity/ArmoredSlimeEntity.class",
    "slimeknights/tconstruct/world/worldgen/trees/feature/SlimeTreeFeature.class",
    "slimeknights/tconstruct/smeltery/block/entity/module/MultitankFuelModule.class",
    "slimeknights/tconstruct/smeltery/block/entity/module/MeltingModuleInventory.class",
)

BRONZE_CLASSES = (
    "com/khazoda/bronze/item/Trowel.class",
)

TINKERS_SENTINEL = "slimeknights/tconstruct/TConstruct.class"
BRONZE_SENTINEL = "com/khazoda/bronze/BronzeCommon.class"

MC_CACHE_ROOT = (
    Path.home()
    / ".gradle"
    / "caches"
    / "fabric-loom"
    / "minecraftMaven"
    / "net"
    / "minecraft"
    / "neoforge-26.4.0.32-beta-minecraft-merged-deobf"
)

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchW4Slice7 {
    private static final String MARKER = "oalgo$w4Slice7";

    private static final String ARMORED_SLIME = "slimeknights/tconstruct/world/entity/ArmoredSlimeEntity";
    private static final String SLIME_TREE = "slimeknights/tconstruct/world/worldgen/trees/feature/SlimeTreeFeature";
    private static final String SLIME_CFG = "slimeknights/tconstruct/world/worldgen/trees/config/SlimeTreeConfig";
    private static final String MULTITANK = "slimeknights/tconstruct/smeltery/block/entity/module/MultitankFuelModule";
    private static final String MELTING_INV = "slimeknights/tconstruct/smeltery/block/entity/module/MeltingModuleInventory";
    private static final String TROWEL = "com/khazoda/bronze/item/Trowel";

    private static final String BBOX = "net/minecraft/world/level/levelgen/structure/BoundingBox";
    private static final String BPOS = "net/minecraft/core/BlockPos";
    private static final String RAND = "net/minecraft/util/RandomSource";
    private static final String RHANDLER = "net/neoforged/neoforge/transfer/ResourceHandler";
    private static final String RESOURCE = "net/neoforged/neoforge/transfer/resource/Resource";
    private static final String FRES = "net/neoforged/neoforge/transfer/fluid/FluidResource";
    private static final String FSTACK = "net/neoforged/neoforge/fluids/FluidStack";
    private static final String FUTIL = "net/neoforged/neoforge/transfer/fluid/FluidUtil";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SLEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String ISTACK = "net/minecraft/world/item/ItemStack";
    private static final String HIT = "net/minecraft/world/phys/BlockHitResult";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String NBT = "net/minecraft/nbt/CompoundTag";

    private static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(MARKER) && mn.desc.equals("()V")) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            MARKER, "()V", null, null
        );
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
    }

    private static MethodNode req(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getNext();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getPrevious();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getPrevious();
        }
        return c;
    }

    // 1. ArmoredSlimeEntity.remove: skip loop body when EntityType.create() returns null
    private static void patchArmoredSlime(ClassNode cn) {
        MethodNode mn = req(cn, "remove", "(Lnet/minecraft/world/entity/Entity$RemovalReason;)V");
        LabelNode loopHead = null;
        AbstractInsnNode insertAfter = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPGE) {
                AbstractInsnNode p1 = prevReal(i);
                AbstractInsnNode p2 = prevReal(p1);
                if (p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ILOAD && v1.var == 9
                        && p2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD && v2.var == 14) {
                    AbstractInsnNode lbl = p2.getPrevious();
                    while (lbl != null && !(lbl instanceof LabelNode)) {
                        lbl = lbl.getPrevious();
                    }
                    if (lbl instanceof LabelNode ln) loopHead = ln;
                }
            }
            if (i instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(cn.name) && fi.name.equals("$assertionsDisabled")) {
                AbstractInsnNode storeChild = prevReal(i);
                if (storeChild instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE && sv.var == 17) {
                    insertAfter = storeChild;
                }
            }
        }
        if (loopHead == null || insertAfter == null) {
            throw new IllegalStateException("ArmoredSlimeEntity.remove anchors missing: loopHead=" + loopHead + " insertAfter=" + insertAfter);
        }
        LabelNode nonNull = new LabelNode();
        Object[] locs = new Object[]{
            ARMORED_SLIME,
            "net/minecraft/world/entity/Entity$RemovalReason",
            Opcodes.INTEGER,
            LEVEL,
            "net/minecraft/network/chat/Component",
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            Opcodes.FLOAT,
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            ISTACK,
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            Opcodes.FLOAT,
            Opcodes.INTEGER,
            Opcodes.FLOAT,
            Opcodes.FLOAT,
            ARMORED_SLIME
        };
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 17));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
        guard.add(new IincInsnNode(14, 1));
        guard.add(new JumpInsnNode(Opcodes.GOTO, loopHead));
        guard.add(nonNull);
        guard.add(new FrameNode(Opcodes.F_NEW, locs.length, locs, 0, new Object[]{}));
        mn.instructions.insert(insertAfter, guard);
    }

    // 2. SlimeTreeFeature: encapsulate BoundingBox, fix placeCanopy set arg, guard randomHeight <= 0
    private static void encapsulateInSetter(ClassNode cn, String name, String desc) {
        MethodNode mn = req(cn, name, desc);
        int count = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(cn.name) && mi.name.equals("setBlock")
                    && mi.desc.equals("(Lnet/minecraft/world/level/LevelWriter;L" + BPOS + ";Lnet/minecraft/world/level/block/state/BlockState;)V")) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "encapsulate", "(L" + BPOS + ";)L" + BBOX + ";", false));
                ins.add(new InsnNode(Opcodes.POP));
                mn.instructions.insert(i, ins);
                count++;
                break;
            }
        }
        if (count != 1) throw new IllegalStateException("SlimeTreeFeature." + name + " setBlock not found: " + count);
    }

    private static void patchSlimeTree(ClassNode cn) {
        String stdDesc = "(Lnet/minecraft/world/level/WorldGenLevel;L" + RAND + ";L" + BPOS
            + ";Ljava/util/Set;L" + BBOX + ";L" + SLIME_CFG + ";)Z";
        encapsulateInSetter(cn, "setLog", stdDesc);
        encapsulateInSetter(cn, "placeAir",
            "(Lnet/minecraft/world/level/LevelSimulatedRW;L" + RAND + ";L" + BPOS + ";Ljava/util/Set;L" + BBOX + ";)Z");
        encapsulateInSetter(cn, "setLeaf", stdDesc);
        encapsulateInSetter(cn, "placeVine",
            "(Lnet/minecraft/world/level/LevelSimulatedRW;L" + RAND + ";L" + BPOS
                + ";Ljava/util/Set;L" + BBOX + ";Lnet/minecraft/world/level/block/state/BlockState;)Z");

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$randHeight", "(L" + RAND + ";I)I", null, null
        );
        LabelNode pos = new LabelNode();
        InsnList hi = helper.instructions;
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFGT, pos));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(pos);
        hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{RAND, Opcodes.INTEGER}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextInt", "(I)I", true));
        hi.add(new InsnNode(Opcodes.IRETURN));
        helper.maxStack = 2;
        helper.maxLocals = 2;
        cn.methods.add(helper);

        MethodNode place = req(cn, "place",
            "(Lnet/minecraft/world/level/WorldGenLevel;L" + RAND + ";L" + BPOS
                + ";Ljava/util/Set;Ljava/util/Set;L" + BBOX + ";L" + SLIME_CFG + ";)Z");
        int randPatched = 0;
        int canopyPatched = 0;
        for (AbstractInsnNode i = place.instructions.getFirst(); i != null; ) {
            AbstractInsnNode next = i.getNext();
            if (i instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals(RAND) && mi.name.equals("nextInt") && mi.desc.equals("(I)I")) {
                AbstractInsnNode p = prevReal(i);
                if (p instanceof FieldInsnNode fi && fi.owner.equals(SLIME_CFG) && fi.name.equals("randomHeight")) {
                    place.instructions.set(i, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, SLIME_TREE, "oalgo$randHeight", "(L" + RAND + ";I)I", false
                    ));
                    randPatched++;
                }
            } else if (i instanceof MethodInsnNode mi && mi.owner.equals(SLIME_TREE) && mi.name.equals("placeCanopy")) {
                // Arguments: (this, level, rand, height, pos, set, bb, cfg)
                AbstractInsnNode aCfg = prevReal(i);
                AbstractInsnNode aBb = prevReal(aCfg);
                AbstractInsnNode aSet = prevReal(aBb);
                if (aSet instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ALOAD && sv.var == 4) {
                    sv.var = 5;
                    canopyPatched++;
                }
            }
            i = next;
        }
        if (randPatched != 1) throw new IllegalStateException("SlimeTreeFeature.place randomHeight call count=" + randPatched);
        if (canopyPatched != 1) throw new IllegalStateException("SlimeTreeFeature.place placeCanopy set arg count=" + canopyPatched);
    }

    // 3. MultitankFuelModule: guard slot-0 ResourceHandler queries against null or 0-slot handlers
    private static void patchMultitankFuelModule(ClassNode cn) {
        // oalgo$isSlot0Empty(ResourceHandler)Z
        MethodNode isEmpty = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$isSlot0Empty", "(L" + RHANDLER + ";)Z", null, null
        );
        LabelNode emptyTrue = new LabelNode();
        InsnList ei = isEmpty.instructions;
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new JumpInsnNode(Opcodes.IFNULL, emptyTrue));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RHANDLER, "size", "()I", true));
        ei.add(new JumpInsnNode(Opcodes.IFLE, emptyTrue));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new InsnNode(Opcodes.ICONST_0));
        ei.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RHANDLER, "getResource", "(I)L" + RESOURCE + ";", true));
        ei.add(new TypeInsnNode(Opcodes.CHECKCAST, FRES));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FRES, "isEmpty", "()Z", false));
        ei.add(new InsnNode(Opcodes.IRETURN));
        ei.add(emptyTrue);
        ei.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{RHANDLER}, 0, new Object[]{}));
        ei.add(new InsnNode(Opcodes.ICONST_1));
        ei.add(new InsnNode(Opcodes.IRETURN));
        isEmpty.maxStack = 2;
        isEmpty.maxLocals = 1;
        cn.methods.add(isEmpty);

        // oalgo$getSlot0Stack(ResourceHandler)FluidStack
        MethodNode getStack = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getSlot0Stack", "(L" + RHANDLER + ";)L" + FSTACK + ";", null, null
        );
        LabelNode stackEmpty = new LabelNode();
        InsnList si = getStack.instructions;
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new JumpInsnNode(Opcodes.IFNULL, stackEmpty));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RHANDLER, "size", "()I", true));
        si.add(new JumpInsnNode(Opcodes.IFLE, stackEmpty));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new InsnNode(Opcodes.ICONST_0));
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FUTIL, "getStack", "(L" + RHANDLER + ";I)L" + FSTACK + ";", false));
        si.add(new InsnNode(Opcodes.ARETURN));
        si.add(stackEmpty);
        si.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{RHANDLER}, 0, new Object[]{}));
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, FSTACK, "EMPTY", "L" + FSTACK + ";"));
        si.add(new InsnNode(Opcodes.ARETURN));
        getStack.maxStack = 2;
        getStack.maxLocals = 1;
        cn.methods.add(getStack);

        // oalgo$getSlot0Cap(ResourceHandler, FluidResource)I
        MethodNode getCap = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getSlot0Cap", "(L" + RHANDLER + ";L" + FRES + ";)I", null, null
        );
        LabelNode capZero = new LabelNode();
        InsnList ci = getCap.instructions;
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new JumpInsnNode(Opcodes.IFNULL, capZero));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RHANDLER, "size", "()I", true));
        ci.add(new JumpInsnNode(Opcodes.IFLE, capZero));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RHANDLER, "getCapacityAsInt", "(IL" + RESOURCE + ";)I", true));
        ci.add(new InsnNode(Opcodes.IRETURN));
        ci.add(capZero);
        ci.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{RHANDLER, FRES}, 0, new Object[]{}));
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new InsnNode(Opcodes.IRETURN));
        getCap.maxStack = 3;
        getCap.maxLocals = 2;
        cn.methods.add(getCap);

        MethodNode gfi = req(cn, "getFuelInfo", "()Lslimeknights/tconstruct/smeltery/block/entity/module/FuelModule$FuelInfo;");
        int nEmpty = 0, nStack = 0, nCap = 0;
        for (AbstractInsnNode i = gfi.instructions.getFirst(); i != null; ) {
            AbstractInsnNode next = i.getNext();
            if (i instanceof MethodInsnNode mi && mi.owner.equals(RHANDLER) && mi.name.equals("getResource")
                    && mi.desc.equals("(I)L" + RESOURCE + ";")) {
                AbstractInsnNode c0 = prevReal(i);
                AbstractInsnNode cast = nextReal(i);
                AbstractInsnNode emp = nextReal(cast);
                if (c0 != null && c0.getOpcode() == Opcodes.ICONST_0
                        && cast instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(FRES)
                        && emp instanceof MethodInsnNode em && em.owner.equals(FRES) && em.name.equals("isEmpty")) {
                    next = emp.getNext();
                    gfi.instructions.remove(c0);
                    gfi.instructions.remove(cast);
                    gfi.instructions.remove(emp);
                    gfi.instructions.set(i, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, MULTITANK, "oalgo$isSlot0Empty", "(L" + RHANDLER + ";)Z", false
                    ));
                    nEmpty++;
                }
            } else if (i instanceof MethodInsnNode mi && mi.owner.equals(FUTIL) && mi.name.equals("getStack")) {
                AbstractInsnNode c0 = prevReal(i);
                if (c0 != null && c0.getOpcode() == Opcodes.ICONST_0) {
                    gfi.instructions.remove(c0);
                    gfi.instructions.set(i, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, MULTITANK, "oalgo$getSlot0Stack", "(L" + RHANDLER + ";)L" + FSTACK + ";", false
                    ));
                    nStack++;
                }
            } else if (i instanceof MethodInsnNode mi && mi.owner.equals(RHANDLER) && mi.name.equals("getCapacityAsInt")) {
                AbstractInsnNode resLoad = prevReal(i);
                AbstractInsnNode c0 = prevReal(resLoad);
                if (c0 != null && c0.getOpcode() == Opcodes.ICONST_0
                        && resLoad instanceof VarInsnNode rv && rv.getOpcode() == Opcodes.ALOAD) {
                    gfi.instructions.remove(c0);
                    gfi.instructions.set(i, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, MULTITANK, "oalgo$getSlot0Cap", "(L" + RHANDLER + ";L" + FRES + ";)I", false
                    ));
                    nCap++;
                }
            }
            i = next;
        }
        if (nEmpty != 2 || nStack != 1 || nCap != 2) {
            throw new IllegalStateException("MultitankFuelModule.getFuelInfo counts: empty=" + nEmpty + " stack=" + nStack + " cap=" + nCap);
        }

        MethodNode glf = req(cn, "getLastFluid", "()L" + FSTACK + ";");
        int nLast = 0;
        for (AbstractInsnNode i = glf.instructions.getFirst(); i != null; ) {
            AbstractInsnNode next = i.getNext();
            if (i instanceof MethodInsnNode mi && mi.owner.equals(FUTIL) && mi.name.equals("getStack")) {
                AbstractInsnNode c0 = prevReal(i);
                if (c0 != null && c0.getOpcode() == Opcodes.ICONST_0) {
                    glf.instructions.remove(c0);
                    glf.instructions.set(i, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, MULTITANK, "oalgo$getSlot0Stack", "(L" + RHANDLER + ";)L" + FSTACK + ";", false
                    ));
                    nLast++;
                }
            }
            i = next;
        }
        if (nLast != 2) {
            throw new IllegalStateException("MultitankFuelModule.getLastFluid stack count=" + nLast);
        }
    }

    // 4. MeltingModuleInventory.readFromTag: clamp "size" to [0, 10920] before Arrays.copyOf
    private static void patchMeltingInventory(ClassNode cn) {
        MethodNode clamp = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$clampSize", "(I)I", null, null
        );
        LabelNode nonNeg = new LabelNode();
        LabelNode inRange = new LabelNode();
        InsnList ci = clamp.instructions;
        ci.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ci.add(new JumpInsnNode(Opcodes.IFGE, nonNeg));
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new InsnNode(Opcodes.IRETURN));
        ci.add(nonNeg);
        ci.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ci.add(new IntInsnNode(Opcodes.SIPUSH, 10920));
        ci.add(new JumpInsnNode(Opcodes.IF_ICMPLE, inRange));
        ci.add(new IntInsnNode(Opcodes.SIPUSH, 10920));
        ci.add(new InsnNode(Opcodes.IRETURN));
        ci.add(inRange);
        ci.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ci.add(new InsnNode(Opcodes.IRETURN));
        clamp.maxStack = 2;
        clamp.maxLocals = 1;
        cn.methods.add(clamp);

        MethodNode mn = req(cn, "readFromTag", "(L" + NBT + ";Lnet/minecraft/core/HolderLookup$Provider;)V");
        int patched = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(MELTING_INV) && mi.name.equals("oalgo$readIntOrUByte")) {
                AbstractInsnNode key = prevReal(i);
                AbstractInsnNode store = nextReal(i);
                if (key instanceof LdcInsnNode ldc && "size".equals(ldc.cst)
                        && store instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ISTORE && sv.var == 3) {
                    mn.instructions.insert(i, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, MELTING_INV, "oalgo$clampSize", "(I)I", false
                    ));
                    patched++;
                    break;
                }
            }
        }
        if (patched != 1) throw new IllegalStateException("MeltingModuleInventory.readFromTag size read count=" + patched);
    }

    // 5. Trowel.onUseTick: verify target chunk is loaded and within reach (10 blocks)
    private static void patchTrowel(ClassNode cn) {
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$isTargetValid", "(L" + LEVEL + ";L" + PLAYER + ";L" + HIT + ";)Z", null, null
        );
        LabelNode retFalse = new LabelNode();
        InsnList hi = helper.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HIT, "getBlockPos", "()L" + BPOS + ";", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BPOS + ";)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HIT, "getLocation", "()L" + VEC3 + ";", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "distanceToSqr", "(L" + VEC3 + ";)D", false));
        hi.add(new LdcInsnNode(100.0d));
        hi.add(new InsnNode(Opcodes.DCMPL));
        hi.add(new JumpInsnNode(Opcodes.IFGT, retFalse));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(retFalse);
        hi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{LEVEL, PLAYER, HIT}, 0, new Object[]{}));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        helper.maxStack = 4;
        helper.maxLocals = 3;
        cn.methods.add(helper);

        MethodNode mn = req(cn, "onUseTick", "(L" + LEVEL + ";L" + LIVING + ";L" + ISTACK + ";I)V");
        int patched = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals(HIT) && mi.name.equals("getBlockPos")) {
                AbstractInsnNode storePos = nextReal(i);
                if (storePos instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE && sv.var == 9) {
                    LabelNode ok = new LabelNode();
                    Object[] locs = new Object[]{
                        TROWEL, LEVEL, LIVING, ISTACK, Opcodes.INTEGER,
                        PLAYER, Opcodes.INTEGER, SLEVEL, HIT, BPOS
                    };
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    g.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    g.add(new VarInsnNode(Opcodes.ALOAD, 8));
                    g.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC, TROWEL, "oalgo$isTargetValid",
                        "(L" + LEVEL + ";L" + PLAYER + ";L" + HIT + ";)Z", false
                    ));
                    g.add(new JumpInsnNode(Opcodes.IFNE, ok));
                    g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "releaseUsingItem", "()V", false));
                    g.add(new InsnNode(Opcodes.RETURN));
                    g.add(ok);
                    g.add(new FrameNode(Opcodes.F_NEW, locs.length, locs, 0, new Object[]{}));
                    mn.instructions.insert(storePos, g);
                    patched++;
                    break;
                }
            }
        }
        if (patched != 1) throw new IllegalStateException("Trowel.onUseTick getBlockPos anchor count=" + patched);
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static byte[] patchClass(byte[] in) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        switch (cn.name) {
            case ARMORED_SLIME -> patchArmoredSlime(cn);
            case SLIME_TREE -> patchSlimeTree(cn);
            case MULTITANK -> patchMultitankFuelModule(cn);
            case MELTING_INV -> patchMeltingInventory(cn);
            case TROWEL -> patchTrowel(cn);
            default -> throw new IllegalArgumentException("Unexpected class: " + cn.name);
        }
        addMarker(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        try {
            verify(out);
        } catch (Throwable t) {
            throw new RuntimeException("ASM verify failed for " + cn.name, t);
        }
        return out;
    }

    private static boolean checkClass(byte[] in) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
        return hasMarker(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if (mode.equals("check")) {
            for (int i = 1; i < args.length; i++) {
                if (!checkClass(Files.readAllBytes(Path.of(args[i])))) {
                    System.out.println("UNPATCHED:" + args[i]);
                    return;
                }
            }
            System.out.println("PATCHED");
        } else if (mode.equals("patch")) {
            byte[] res = patchClass(Files.readAllBytes(Path.of(args[1])));
            if (res == null) System.out.println("ALREADY_PATCHED");
            else {
                Files.write(Path.of(args[2]), res);
                System.out.println("PATCHED");
            }
        } else {
            throw new IllegalArgumentException("Bad mode: " + mode);
        }
    }
}
"""

JVM_VERIFY_JAVA = r"""
public class JvmVerifyW4Slice7 {
    public static void main(String[] args) throws Exception {
        ClassLoader cl = JvmVerifyW4Slice7.class.getClassLoader();
        int ok = 0;
        for (String name : args) {
            try {
                Class<?> c = Class.forName(name, false, cl);
                c.getDeclaredMethods();
                System.out.println("OK " + name);
                ok++;
            } catch (VerifyError | ClassFormatError e) {
                System.out.println("VERIFY_FAIL " + name + ": " + e);
                System.exit(1);
            }
        }
        System.out.println("SUMMARY ok=" + ok + " fail=0");
    }
}
"""


def detect_suite(jar_path: Path) -> tuple[str, tuple[str, ...], str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if all(c in names for c in TINKERS_CLASSES):
            return "tinkers", TINKERS_CLASSES, TINKERS_SENTINEL
        if all(c in names for c in BRONZE_CLASSES):
            return "bronze", BRONZE_CLASSES, BRONZE_SENTINEL
    raise RuntimeError(f"Unrecognized JAR (missing Slice 7 target classes): {jar_path}")


def compile_helper(wd: Path, asm_cp: str) -> None:
    javac = find_java_tool("javac")
    src = wd / "PatchW4Slice7.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    res = subprocess.run(
        [javac, "-cp", asm_cp, str(src)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    java = find_java_tool("java")
    res = subprocess.run(
        [java, "-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchW4Slice7", *args],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Helper failed (rc={res.returncode}):\n{res.stdout}")
    return res.stdout.strip()


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, int, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
    return bad, dups, bad_jij


def check_jar(jar_path: Path, wd: Path, asm_cp: str, classes: tuple[str, ...]) -> str:
    files: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for idx, cls in enumerate(classes):
            p = wd / f"chk_{idx}.class"
            p.write_bytes(zf.read(cls))
            files.append(str(p))
    return run_helper(wd, asm_cp, "check", *files)


def apply_jar(jar_path: Path, wd: Path, asm_cp: str, classes: tuple[str, ...]) -> str:
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for idx, cls in enumerate(classes):
            inp = wd / f"in_{idx}.class"
            outp = wd / f"out_{idx}.class"
            inp.write_bytes(zf.read(cls))
            st = run_helper(wd, asm_cp, "patch", str(inp), str(outp))
            if st == "PATCHED":
                replacements[cls] = outp.read_bytes()
    if not replacements:
        return "ALREADY_PATCHED"
    rewrite_jar_atomic(jar_path, replacements)
    bad, dups, bad_jij = verify_jar_integrity(jar_path)
    if bad is not None or dups != 0 or bad_jij:
        raise RuntimeError(f"Integrity failed: testzip={bad}, dups={dups}, bad_jij={bad_jij}")
    return f"PATCHED({len(replacements)})"


def run_jvm_verify(jar_path: Path, wd: Path, classes: tuple[str, ...]) -> str:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp_parts = [str(wd), str(jar_path)]
    if MC_CACHE_ROOT.exists():
        for j in sorted(MC_CACHE_ROOT.rglob("*.jar")):
            if "-sources" not in j.name:
                cp_parts.append(str(j))
    for extra in (
        Path(r"C:\oalgocraft\_build\merged-suites-v4\JEI-Suite-26.4.jar"),
        Path(r"C:\oalgocraft\_build\merged-suites-v4\Tinkers-Suite-26.4.jar"),
    ):
        if extra.exists() and extra.resolve() != jar_path.resolve():
            cp_parts.append(str(extra))
    lib_dir = Path(r"C:\oalgocraft\_tech_lab_server\libraries")
    if lib_dir.exists():
        cp_parts.extend(str(p) for p in sorted(lib_dir.rglob("*.jar")))
    src = wd / "JvmVerifyW4Slice7.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run([javac, str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    argfile = wd / "w4_slice7_verify.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    cls_names = [c[:-6].replace("/", ".") for c in classes]
    res = subprocess.run(
        [java, "-Xverify:all", f"@{argfile}", "JvmVerifyW4Slice7", *cls_names],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    if res.returncode != 0 or "VERIFY_FAIL" in res.stdout:
        raise RuntimeError(f"HotSpot -Xverify:all failed:\n{res.stdout}")
    return " | ".join(line.strip() for line in res.stdout.strip().splitlines() if line.startswith(("BEHAVIOR_OK", "SUMMARY")))


def self_test(jar_path: Path) -> None:
    suite, classes, sentinel = detect_suite(jar_path)
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix=f"w4_s7_{suite}_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        s1, s2 = wd / "c1.jar", wd / "c2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)
        r1 = apply_jar(s1, wd, asm_cp, classes)
        h1 = sha256_file(s1)
        r2 = apply_jar(s1, wd, asm_cp, classes)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == sha256_file(s1))
        apply_jar(s2, wd, asm_cp, classes)
        det = h1 == sha256_file(s2)
        bad, dups, bad_jij = verify_jar_integrity(s1)
        javap = find_java_tool("javap")
        cls_names = [c[:-6].replace("/", ".") for c in classes]
        jp = subprocess.run(
            [javap, "-cp", str(s1), "-p", "-c", "-v", *cls_names],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        javap_ok = jp.returncode == 0 and not any(line.lstrip().startswith("Error:") for line in jp.stdout.splitlines())
        jvm_v = run_jvm_verify(s1, wd, classes)
        neg = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg.write_bytes(zf.read(sentinel))
        neg_out = run_helper(wd, asm_cp, "check", str(neg))
        neg_ok = neg_out.startswith("UNPATCHED:")
        print(
            f"SELF_TEST suite={suite} r1={r1} IDEM={idem} DET={det} NEG={neg_ok} "
            f"testzip={bad} dups={dups} bad_jij={bad_jij} javap_ok={javap_ok} "
            f"jvm=[{jvm_v}] sha256={h1}"
        )
        if not (idem and det and neg_ok and bad is None and dups == 0 and not bad_jij and javap_ok):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, required=True)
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
    suite, classes, _ = detect_suite(args.jar)
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix=f"w4_s7_{suite}_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st = check_jar(args.jar, wd, asm_cp, classes)
            print(f"CHECK {args.jar.name}: {st}")
            return 0 if st == "PATCHED" else 1
        res = apply_jar(args.jar, wd, asm_cp, classes)
        print(f"APPLY {args.jar.name}: {res} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
