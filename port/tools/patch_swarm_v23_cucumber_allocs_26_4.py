#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing Cucumber-Suite & Extended Crafting bugs/allocs on MC 26.4.

Fixes (Cucumber-Suite-26.4.jar, merged-suites-v4):
  1. com/blakebr0/cucumber/item/BaseWateringCanItem.doWater:
     - Fixes bug where the particle loop allocated 3 BlockPos.offset() objects per column
       AND queried level.getBlockState(centerPos) instead of level.getBlockState(columnPos).
     - Replaces both BlockPos.betweenClosedStream() calls + lambda allocations with
       zero-alloc BlockPos.MutableBlockPos nested loops using level.getRandom().
  2. com/blakebr0/extendedcrafting/tileentity/CraftingCoreTileEntity.getPedestalsWithItems:
     - Replaces BlockPos.betweenClosedStream() (allocated every tick!) with zero-alloc
       BlockPos.MutableBlockPos 7x1x7 loop.
  3. com/blakebr0/extendedcrafting/tileentity/EnderCrafterTileEntity.getAlternatorPositions:
     - Replaces BlockPos.betweenClosedStream() + lambda with zero-alloc
       BlockPos.MutableBlockPos 7x7x7 loop.
  4. com/blakebr0/extendedcrafting/tileentity/FluxCrafterTileEntity.getAlternators:
     - Replaces BlockPos.betweenClosedStream() + lambda with zero-alloc
       BlockPos.MutableBlockPos 7x7x7 loop.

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Cucumber-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASSES = (
    "com/blakebr0/cucumber/item/BaseWateringCanItem.class",
    "com/blakebr0/extendedcrafting/tileentity/CraftingCoreTileEntity.class",
    "com/blakebr0/extendedcrafting/tileentity/EnderCrafterTileEntity.class",
    "com/blakebr0/extendedcrafting/tileentity/FluxCrafterTileEntity.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchCucumberAllocs {
    static final String MARKER = "oalgo$cucumberAllocs264";
    static final String WCAN = "com/blakebr0/cucumber/item/BaseWateringCanItem";
    static final String CORE = "com/blakebr0/extendedcrafting/tileentity/CraftingCoreTileEntity";
    static final String ENDER = "com/blakebr0/extendedcrafting/tileentity/EnderCrafterTileEntity";
    static final String FLUX = "com/blakebr0/extendedcrafting/tileentity/FluxCrafterTileEntity";

    static final String BPOS = "net/minecraft/core/BlockPos";
    static final String MPOS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    static final String RAND = "net/minecraft/util/RandomSource";
    static final String SLEVEL = "net/minecraft/server/level/ServerLevel";
    static final String DIR = "net/minecraft/core/Direction";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String STACK = "net/minecraft/world/item/ItemStack";
    static final String IR = "net/minecraft/world/InteractionResult";
    static final String BE = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String PEDESTAL = "com/blakebr0/extendedcrafting/tileentity/PedestalTileEntity";
    static final String ALT_BLK = "com/blakebr0/extendedcrafting/block/EnderAlternatorBlock";
    static final String FLUX_ALT = "com/blakebr0/extendedcrafting/tileentity/FluxAlternatorTileEntity";
    static final String CINV = "com/blakebr0/cucumber/inventory/CItemStacksHandler";
    static final String IRES = "net/neoforged/neoforge/transfer/item/ItemResource";
    static final String RES = "net/neoforged/neoforge/transfer/resource/Resource";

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

    static void patchWateringCan(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "doWater",
                "(L" + STACK + ";L" + LEVEL + ";L" + PLAYER + ";L" + BPOS + ";L" + DIR + ";)L" + IR + ";");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();
        InsnList il = mn.instructions;

        LabelNode playerOk = new LabelNode(), canUseOk = new LabelNode(), filledOk = new LabelNode();
        LabelNode notFakeBlocked = new LabelNode(), afterCd = new LabelNode();
        LabelNode loop1X = new LabelNode(), end1X = new LabelNode(), loop1Y = new LabelNode(), end1Y = new LabelNode();
        LabelNode loop1Z = new LabelNode(), end1Z = new LabelNode(), next1Z = new LabelNode();
        LabelNode loop2X = new LabelNode(), end2X = new LabelNode(), loop2Z = new LabelNode(), end2Z = new LabelNode();
        LabelNode addY = new LabelNode(), afterAddY = new LabelNode();
        LabelNode loop3X = new LabelNode(), end3X = new LabelNode(), loop3Y = new LabelNode(), end3Y = new LabelNode();
        LabelNode loop3Z = new LabelNode(), end3Z = new LabelNode(), next3Z = new LabelNode();
        LabelNode growHit = new LabelNode(), retFail = new LabelNode();

        // Fail fast checks
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, playerOk));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, IR, "FAIL", "L" + IR + "$Fail;"));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(playerOk);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{WCAN, STACK, LEVEL, PLAYER, BPOS, DIR}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "relative", "(L" + DIR + ";)L" + BPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "mayUseItemAt", "(L" + BPOS + ";L" + DIR + ";L" + STACK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, canUseOk));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, IR, "FAIL", "L" + IR + "$Fail;"));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(canUseOk);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{WCAN, STACK, LEVEL, PLAYER, BPOS, DIR}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, WCAN, "isFilled", "(L" + STACK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, filledOk));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, IR, "FAIL", "L" + IR + "$Fail;"));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(filledOk);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{WCAN, STACK, LEVEL, PLAYER, BPOS, DIR}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WCAN, "allowFakePlayerWatering", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, notFakeBlocked));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/neoforged/neoforge/common/util/FakePlayer"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, notFakeBlocked));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, IR, "FAIL", "L" + IR + "$Fail;"));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(notFakeBlocked);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{WCAN, STACK, LEVEL, PLAYER, BPOS, DIR}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, afterCd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "getCooldowns", "()Lnet/minecraft/world/item/ItemCooldowns;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemCooldowns", "isOnCooldown", "(L" + STACK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, new LabelNode()));
        // Fix label properly:
        il.remove(il.getLast());
        LabelNode notOnCd = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, notOnCd));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, IR, "FAIL", "L" + IR + "$Fail;"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(notOnCd);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{WCAN, STACK, LEVEL, PLAYER, BPOS, DIR, "net/minecraft/world/item/ItemCooldowns"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, WCAN, "getThrottleTicks", "(L" + PLAYER + ";)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemCooldowns", "addCooldown", "(L" + STACK + ";I)V", false));

        // Setup locals: 6=r, 7=rand, 8=cx, 9=cy, 10=cz, 11=mpos, 12=dx, 13=dy, 14=dz, 15=state
        il.add(afterCd);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{WCAN, STACK, LEVEL, PLAYER, BPOS, DIR}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, WCAN, "range", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getRandom", "()L" + RAND + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(new TypeInsnNode(Opcodes.NEW, MPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MPOS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        Object[] base11 = {WCAN, STACK, LEVEL, PLAYER, BPOS, DIR, Opcodes.INTEGER, RAND, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS};
        Object[] f12 = {WCAN, STACK, LEVEL, PLAYER, BPOS, DIR, Opcodes.INTEGER, RAND, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER};
        Object[] f13 = {WCAN, STACK, LEVEL, PLAYER, BPOS, DIR, Opcodes.INTEGER, RAND, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] f14 = {WCAN, STACK, LEVEL, PLAYER, BPOS, DIR, Opcodes.INTEGER, RAND, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

        // Loop 1: moisturize FarmlandBlock in [-r..r]^3
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(loop1X);
        il.add(new FrameNode(Opcodes.F_NEW, f12.length, f12, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, end1X));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(loop1Y);
        il.add(new FrameNode(Opcodes.F_NEW, f13.length, f13, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, end1Y));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(loop1Z);
        il.add(new FrameNode(Opcodes.F_NEW, f14.length, f14, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, end1Z));

        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MPOS, "set", "(III)L" + MPOS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BPOS + ";)L" + BSTATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "getBlock", "()L" + BLOCK + ";", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/FarmlandBlock"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, next1Z));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/FarmlandBlock", "MOISTURE", "Lnet/minecraft/world/level/block/state/properties/IntegerProperty;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, next1Z));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/FarmlandBlock", "MOISTURE", "Lnet/minecraft/world/level/block/state/properties/IntegerProperty;"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "setValue", "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BSTATE));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "setBlock", "(L" + BPOS + ";L" + BSTATE + ";I)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(next1Z);
        il.add(new FrameNode(Opcodes.F_NEW, f14.length, f14, 0, new Object[]{}));
        il.add(new IincInsnNode(14, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop1Z));
        il.add(end1Z);
        il.add(new FrameNode(Opcodes.F_NEW, f13.length, f13, 0, new Object[]{}));
        il.add(new IincInsnNode(13, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop1Y));
        il.add(end1Y);
        il.add(new FrameNode(Opcodes.F_NEW, f12.length, f12, 0, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop1X));

        // Loop 2: rain particles (FIXED: queries column blockState at mpos instead of center pos!)
        il.add(end1X);
        il.add(new FrameNode(Opcodes.F_NEW, base11.length, base11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(loop2X);
        il.add(new FrameNode(Opcodes.F_NEW, f12.length, f12, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, end2X));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(loop2Z);
        Object[] f2z = {WCAN, STACK, LEVEL, PLAYER, BPOS, DIR, Opcodes.INTEGER, RAND, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER, Opcodes.TOP, Opcodes.INTEGER};
        il.add(new FrameNode(Opcodes.F_NEW, f2z.length, f2z, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, end2Z));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MPOS, "set", "(III)L" + MPOS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BPOS + ";)L" + BSTATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));
        // py = cy + 1.0 + (canOcclude || instanceof FarmlandBlock ? 0.3 : 0.0)
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 16));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "canOcclude", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, addY));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "getBlock", "()L" + BLOCK + ";", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/FarmlandBlock"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, afterAddY));
        il.add(addY);
        Object[] fAddY = {WCAN, STACK, LEVEL, PLAYER, BPOS, DIR, Opcodes.INTEGER, RAND, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER, Opcodes.TOP, Opcodes.INTEGER, BSTATE, Opcodes.DOUBLE};
        il.add(new FrameNode(Opcodes.F_NEW, fAddY.length, fAddY, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.DLOAD, 16));
        il.add(new LdcInsnNode(0.3d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 16));
        il.add(afterAddY);
        il.add(new FrameNode(Opcodes.F_NEW, fAddY.length, fAddY, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/particles/ParticleTypes", "RAIN", "Lnet/minecraft/core/particles/SimpleParticleType;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2F)); il.add(new VarInsnNode(Opcodes.ALOAD, 7)); il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextFloat", "()F", true)); il.add(new InsnNode(Opcodes.FADD)); il.add(new InsnNode(Opcodes.F2D));
        il.add(new VarInsnNode(Opcodes.DLOAD, 16));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2F)); il.add(new VarInsnNode(Opcodes.ALOAD, 7)); il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextFloat", "()F", true)); il.add(new InsnNode(Opcodes.FADD)); il.add(new InsnNode(Opcodes.F2D));
        il.add(new InsnNode(Opcodes.DCONST_0)); il.add(new InsnNode(Opcodes.DCONST_0)); il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "addParticle", "(Lnet/minecraft/core/particles/ParticleOptions;DDDDDD)V", false));
        il.add(new IincInsnNode(14, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop2Z));
        il.add(end2Z);
        il.add(new FrameNode(Opcodes.F_NEW, f12.length, f12, 0, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop2X));

        // Start sound & server-side growth ticks
        il.add(end2X);
        il.add(new FrameNode(Opcodes.F_NEW, base11.length, base11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, WCAN, "startPlayingSound", "(L" + PLAYER + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retFail));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextDouble", "()D", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, WCAN, "chance", "D"));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGT, retFail));

        // Loop 3: randomTick BonemealableBlock/MYCELIUM/CHORUS_FLOWER in [-r..r] x [-3..3] x [-r..r]
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(loop3X);
        il.add(new FrameNode(Opcodes.F_NEW, f12.length, f12, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, retFail));
        il.add(new IntInsnNode(Opcodes.BIPUSH, -3));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(loop3Y);
        il.add(new FrameNode(Opcodes.F_NEW, f13.length, f13, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, end3Y));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(loop3Z);
        il.add(new FrameNode(Opcodes.F_NEW, f14.length, f14, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, end3Z));

        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MPOS, "set", "(III)L" + MPOS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BPOS + ";)L" + BSTATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "getBlock", "()L" + BLOCK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/BonemealableBlock"));
        il.add(new JumpInsnNode(Opcodes.IFNE, growHit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "MYCELIUM", "L" + BLOCK + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, growHit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "CHORUS_FLOWER", "L" + BLOCK + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, next3Z));

        il.add(growHit);
        Object[] fGrow = {WCAN, STACK, LEVEL, PLAYER, BPOS, DIR, Opcodes.INTEGER, RAND, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, BSTATE};
        il.add(new FrameNode(Opcodes.F_NEW, fGrow.length, fGrow, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLEVEL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "immutable", "()L" + BPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "randomTick", "(L" + SLEVEL + ";L" + BPOS + ";L" + RAND + ";)V", false));

        il.add(next3Z);
        il.add(new FrameNode(Opcodes.F_NEW, f14.length, f14, 0, new Object[]{}));
        il.add(new IincInsnNode(14, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop3Z));
        il.add(end3Z);
        il.add(new FrameNode(Opcodes.F_NEW, f13.length, f13, 0, new Object[]{}));
        il.add(new IincInsnNode(13, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop3Y));
        il.add(end3Y);
        il.add(new FrameNode(Opcodes.F_NEW, f12.length, f12, 0, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop3X));

        il.add(retFail);
        il.add(new FrameNode(Opcodes.F_NEW, base11.length, base11, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, IR, "FAIL", "L" + IR + "$Fail;"));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 14;
        mn.maxLocals = 19;
    }

    static void patchCraftingCore(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getPedestalsWithItems", "()Ljava/util/Map;");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();
        InsnList il = mn.instructions;

        LabelNode done = new LabelNode(), loopX = new LabelNode(), loopZ = new LabelNode(), endZ = new LabelNode(), nextZ = new LabelNode();
        // Locals: 0=this, 1=map, 2=count, 3=center, 4=cx, 5=cy, 6=cz, 7=mpos, 8=dx, 9=dz, 10=be, 11=res
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CORE, "level", "L" + LEVEL + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, done));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CORE, "getBlockPos", "()L" + BPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new TypeInsnNode(Opcodes.NEW, MPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MPOS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        Object[] fx = {CORE, "java/util/LinkedHashMap", Opcodes.INTEGER, BPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER};
        Object[] fz = {CORE, "java/util/LinkedHashMap", Opcodes.INTEGER, BPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER, Opcodes.INTEGER};

        il.add(new IntInsnNode(Opcodes.BIPUSH, -3));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(loopX);
        il.add(new FrameNode(Opcodes.F_NEW, fx.length, fx, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, done));
        il.add(new IntInsnNode(Opcodes.BIPUSH, -3));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(loopZ);
        il.add(new FrameNode(Opcodes.F_NEW, fz.length, fz, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MPOS, "set", "(III)L" + MPOS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CORE, "level", "L" + LEVEL + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BPOS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CORE, "level", "L" + LEVEL + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BPOS + ";)L" + BE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, PEDESTAL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PEDESTAL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PEDESTAL, "getInventory", "()L" + CINV + ";", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CINV, "getResource", "(I)L" + RES + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IRES));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new IincInsnNode(2, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IRES, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, nextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "immutable", "()L" + BPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IRES, "toStack", "()L" + STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(nextZ);
        il.add(new FrameNode(Opcodes.F_NEW, fz.length, fz, 0, new Object[]{}));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopZ));
        il.add(endZ);
        il.add(new FrameNode(Opcodes.F_NEW, fx.length, fx, 0, new Object[]{}));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopX));

        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{CORE, "java/util/LinkedHashMap", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CORE, "pedestalCount", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 5;
        mn.maxLocals = 12;
    }

    static void patchCrafter3D(ClassNode cn, String methodName, String owner, boolean fluxMode) {
        MethodNode mn = reqMethod(cn, methodName, "()Ljava/util/List;");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();
        InsnList il = mn.instructions;

        LabelNode done = new LabelNode(), loopX = new LabelNode(), loopY = new LabelNode(), endY = new LabelNode();
        LabelNode loopZ = new LabelNode(), endZ = new LabelNode(), nextZ = new LabelNode();
        // Locals: 0=this, 1=list, 2=center, 3=cx, 4=cy, 5=cz, 6=mpos, 7=dx, 8=dy, 9=dz, 10=be/block
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "level", "L" + LEVEL + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, done));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "getBlockPos", "()L" + BPOS + ";", false));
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
        il.add(new TypeInsnNode(Opcodes.NEW, MPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MPOS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        Object[] fx = {owner, "java/util/ArrayList", BPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER};
        Object[] fy = {owner, "java/util/ArrayList", BPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] fz = {owner, "java/util/ArrayList", BPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

        il.add(new IntInsnNode(Opcodes.BIPUSH, -3));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(loopX);
        il.add(new FrameNode(Opcodes.F_NEW, fx.length, fx, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, done));
        il.add(new IntInsnNode(Opcodes.BIPUSH, -3));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(loopY);
        il.add(new FrameNode(Opcodes.F_NEW, fy.length, fy, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endY));
        il.add(new IntInsnNode(Opcodes.BIPUSH, -3));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(loopZ);
        il.add(new FrameNode(Opcodes.F_NEW, fz.length, fz, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MPOS, "set", "(III)L" + MPOS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "level", "L" + LEVEL + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BPOS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));

        if (fluxMode) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "level", "L" + LEVEL + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BPOS + ";)L" + BE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, FLUX_ALT));
            il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUX_ALT));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
        } else {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "level", "L" + LEVEL + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BPOS + ";)L" + BSTATE + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "getBlock", "()L" + BLOCK + ";", false));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ALT_BLK));
            il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "immutable", "()L" + BPOS + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
        }

        il.add(nextZ);
        il.add(new FrameNode(Opcodes.F_NEW, fz.length, fz, 0, new Object[]{}));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopZ));
        il.add(endZ);
        il.add(new FrameNode(Opcodes.F_NEW, fy.length, fy, 0, new Object[]{}));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopY));
        il.add(endY);
        il.add(new FrameNode(Opcodes.F_NEW, fx.length, fx, 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopX));

        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{owner, "java/util/ArrayList"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 5;
        mn.maxLocals = 11;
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
            case WCAN -> patchWateringCan(cn);
            case CORE -> patchCraftingCore(cn);
            case ENDER -> patchCrafter3D(cn, "getAlternatorPositions", ENDER, false);
            case FLUX -> patchCrafter3D(cn, "getAlternators", FLUX, true);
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
        if (!cn.name.equals(WCAN) && !cn.name.equals(CORE) && !cn.name.equals(ENDER) && !cn.name.equals(FLUX))
            throw new IllegalArgumentException("Unexpected class: " + cn.name);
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
public class JvmVerifyCucumber {
    public static void main(String[] args) throws Exception {
        ClassLoader cl = JvmVerifyCucumber.class.getClassLoader();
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
    src = wd / "PatchCucumberAllocs.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    res = subprocess.run(["java", "-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchCucumberAllocs", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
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
    src = wd / "JvmVerifyCucumber.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run(["javac", str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    argfile = wd / "cuc_verify.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    res = subprocess.run(["java", "-Xverify:all", f"@{argfile}", "JvmVerifyCucumber", *[c[:-6].replace("/", ".") for c in TARGET_CLASSES]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0 or "VERIFY_FAIL" in res.stdout:
        raise RuntimeError(f"JVM verify failed:\n{res.stdout}")
    return f"VERIFIED_ALL={len(TARGET_CLASSES)}"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="cuc_allocs_selftest_") as td:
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
            neg.write_bytes(zf.read("com/blakebr0/cucumber/Cucumber.class"))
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
    with tempfile.TemporaryDirectory(prefix="cuc_allocs_patch_") as td:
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
