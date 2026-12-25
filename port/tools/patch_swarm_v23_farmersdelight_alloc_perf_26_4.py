#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for FarmersDelight-Suite-26.4.jar (alloc & tick perf rework).

Fixes:
1. `cn/mcmod_mmf/mmlib/utils/VillagerUtils`: caches an `ImmutableMap` snapshot rebuilt only in
   `addFoodToVillage`, eliminating full `ImmutableMap.copyOf(FOOD_POINTS)` allocations on every
   villager pickup check (`VillagerMixin.onWantsToPickUp`) and food count check.
2. `cn/mcmod_mmf/mmlib/mixin/VillagerMixin.onCountFoodPointsInInventory`: replaces
   `getFoodPoints().entrySet().stream().mapToInt(...).sum()` with O(invSize) zero-alloc loop
   via `OalgoFdPerfHelper.countVillagerFoodPoints`.
3. `vectorwing/farmersdelight/common/block/entity/Basket.getItemsToCollect`: eliminates per-tick
   `VoxelShape.toAabbs().stream().flatMap(...stream()).collect(Collectors.toList())` via cached
   `AABB[][]` and zero-stream loop in `OalgoFdPerfHelper.getBasketItemsToCollect`.
4. `vectorwing/farmersdelight/common/block/entity/AbstractStoveBlockEntity.getNextEmptySlot`:
   replaces `IntStream.range(0, size).filter(...).findFirst().orElse(-1)` with zero-alloc loop.
5. `vectorwing/farmersdelight/common/block/RichSoilFarmlandBlock.isNearWater`: replaces
   `BlockPos.betweenClosed` + `offset()`×2 + iterator allocation with single `MutableBlockPos`
   loop + per-column `hasChunk` guard via `OalgoFdPerfHelper.isRichSoilNearWater`.
6. `net/yirmiri/dungeonsdelight/common/block/LivingCandleBlock.getShape`: caches static
   `OALGO$SHAPE` in `<clinit>` instead of allocating `VoxelShape[3]`, `Block.box`×3,
   `Stream.of().reduce(Shapes::or).get()` on every `getShape` call.
7. `net/yirmiri/dungeonsdelight/common/entity/monster_yam/MonsterYamEntity.tick`: gates the
   6-block undead `STRENGTH`/`SPEED` (40-tick duration) `getEntitiesOfClass` aura scan to
   `(tickCount + getId()) % 10 == 0` (10× fewer server entity scans, zero behavior loss).
8. `dev/xkmc/fruitsdelight/content/effects/RangeSearchEffect.getEntitiesInRange`: replaces
   `.stream().sorted(Comparator.comparingDouble(...)).collect(Collectors.toList())` with
   zero-stream in-place sort via `OalgoFdPerfHelper.sortByDistanceSqr`.
9. Replaces hot `Direction.values()` array-clone calls in
   `dev/xkmc/cuisinedelight/content/client/FluidRenderer.renderFluidBox`,
   `dev/xkmc/fruitsdelight/content/block/BaseLeavesBlock.findNextFlowerTarget`, and
   `dev/xkmc/fruitsdelight/content/block/PeachLeavesBlock.scanLeaves` with cached
   `OalgoFdPerfHelper.DIRECTIONS`.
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
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\FarmersDelight-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "cn/mcmod_mmf/mmlib/utils/VillagerUtils.class",
    "cn/mcmod_mmf/mmlib/mixin/VillagerMixin.class",
    "vectorwing/farmersdelight/common/block/entity/Basket.class",
    "vectorwing/farmersdelight/common/block/entity/AbstractStoveBlockEntity.class",
    "vectorwing/farmersdelight/common/block/RichSoilFarmlandBlock.class",
    "net/yirmiri/dungeonsdelight/common/block/LivingCandleBlock.class",
    "net/yirmiri/dungeonsdelight/common/entity/monster_yam/MonsterYamEntity.class",
    "dev/xkmc/fruitsdelight/content/effects/RangeSearchEffect.class",
    "dev/xkmc/cuisinedelight/content/client/FluidRenderer.class",
    "dev/xkmc/fruitsdelight/content/block/BaseLeavesBlock.class",
    "dev/xkmc/fruitsdelight/content/block/PeachLeavesBlock.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchFD {
    private static final String HELPER = "vectorwing/farmersdelight/common/utility/OalgoFdPerfHelper";
    private static final String CMP = "vectorwing/farmersdelight/common/utility/OalgoDistComparator";
    private static final String BASKET = "vectorwing/farmersdelight/common/block/entity/Basket";
    private static final String VILLAGER_UTILS = "cn/mcmod_mmf/mmlib/utils/VillagerUtils";
    private static final String VILLAGER_MIXIN = "cn/mcmod_mmf/mmlib/mixin/VillagerMixin";
    private static final String STOVE = "vectorwing/farmersdelight/common/block/entity/AbstractStoveBlockEntity";
    private static final String RICH_SOIL = "vectorwing/farmersdelight/common/block/RichSoilFarmlandBlock";
    private static final String CANDLE = "net/yirmiri/dungeonsdelight/common/block/LivingCandleBlock";
    private static final String MONSTER_YAM = "net/yirmiri/dungeonsdelight/common/entity/monster_yam/MonsterYamEntity";
    private static final String RANGE_EFF = "dev/xkmc/fruitsdelight/content/effects/RangeSearchEffect";
    private static final String FLUID_REND = "dev/xkmc/cuisinedelight/content/client/FluidRenderer";
    private static final String BASE_LEAVES = "dev/xkmc/fruitsdelight/content/block/BaseLeavesBlock";
    private static final String PEACH_LEAVES = "dev/xkmc/fruitsdelight/content/block/PeachLeavesBlock";

    private static void verifyBytes(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassNode(), true), ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + cn.name + "." + mn.name + mn.desc, e);
            }
        }
    }

    private static byte[] buildDistComparator() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, CMP,
            "Ljava/lang/Object;Ljava/util/Comparator<Lnet/minecraft/world/entity/Entity;>;",
            "java/lang/Object", new String[]{"java/util/Comparator"});
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "origin", "Lnet/minecraft/world/phys/Vec3;", null, null).visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "(Lnet/minecraft/world/phys/Vec3;)V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitVarInsn(Opcodes.ALOAD, 1);
        init.visitFieldInsn(Opcodes.PUTFIELD, CMP, "origin", "Lnet/minecraft/world/phys/Vec3;");
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        MethodVisitor cmp = cw.visitMethod(Opcodes.ACC_PUBLIC, "compare", "(Ljava/lang/Object;Ljava/lang/Object;)I", null, null);
        cmp.visitCode();
        cmp.visitVarInsn(Opcodes.ALOAD, 1);
        cmp.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity");
        cmp.visitVarInsn(Opcodes.ALOAD, 0);
        cmp.visitFieldInsn(Opcodes.GETFIELD, CMP, "origin", "Lnet/minecraft/world/phys/Vec3;");
        cmp.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "distanceToSqr", "(Lnet/minecraft/world/phys/Vec3;)D", false);
        cmp.visitVarInsn(Opcodes.ALOAD, 2);
        cmp.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity");
        cmp.visitVarInsn(Opcodes.ALOAD, 0);
        cmp.visitFieldInsn(Opcodes.GETFIELD, CMP, "origin", "Lnet/minecraft/world/phys/Vec3;");
        cmp.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "distanceToSqr", "(Lnet/minecraft/world/phys/Vec3;)D", false);
        cmp.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Double", "compare", "(DD)I", false);
        cmp.visitInsn(Opcodes.IRETURN);
        cmp.visitMaxs(0, 0);
        cmp.visitEnd();

        cw.visitEnd();
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        return out;
    }

    private static byte[] buildHelper() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, HELPER, null, "java/lang/Object", null);
        cw.visitField(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "DIRECTIONS", "[Lnet/minecraft/core/Direction;", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "basketAabbs", "[[Lnet/minecraft/world/phys/AABB;", null, null).visitEnd();

        MethodVisitor clinit = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.visitCode();
        clinit.visitMethodInsn(Opcodes.INVOKESTATIC, "net/minecraft/core/Direction", "values", "()[Lnet/minecraft/core/Direction;", false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, HELPER, "DIRECTIONS", "[Lnet/minecraft/core/Direction;");
        clinit.visitInsn(Opcodes.RETURN);
        clinit.visitMaxs(0, 0);
        clinit.visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        // private static AABB[][] getBasketAabbs()
        MethodVisitor gba = cw.visitMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "getBasketAabbs", "()[[Lnet/minecraft/world/phys/AABB;", null, null);
        gba.visitCode();
        Label lHave = new Label(), lLoop = new Label(), lEndLoop = new Label();
        gba.visitFieldInsn(Opcodes.GETSTATIC, HELPER, "basketAabbs", "[[Lnet/minecraft/world/phys/AABB;");
        gba.visitVarInsn(Opcodes.ASTORE, 0);
        gba.visitVarInsn(Opcodes.ALOAD, 0);
        gba.visitJumpInsn(Opcodes.IFNONNULL, lHave);
        gba.visitFieldInsn(Opcodes.GETSTATIC, BASKET, "COLLECTION_AREA_SHAPES", "[Lnet/minecraft/world/phys/shapes/VoxelShape;");
        gba.visitVarInsn(Opcodes.ASTORE, 1);
        gba.visitVarInsn(Opcodes.ALOAD, 1);
        gba.visitInsn(Opcodes.ARRAYLENGTH);
        gba.visitTypeInsn(Opcodes.ANEWARRAY, "[Lnet/minecraft/world/phys/AABB;");
        gba.visitVarInsn(Opcodes.ASTORE, 0);
        gba.visitInsn(Opcodes.ICONST_0);
        gba.visitVarInsn(Opcodes.ISTORE, 2);
        gba.visitLabel(lLoop);
        gba.visitFrame(Opcodes.F_NEW, 3, new Object[]{"[[Lnet/minecraft/world/phys/AABB;", "[Lnet/minecraft/world/phys/shapes/VoxelShape;", Opcodes.INTEGER}, 0, new Object[]{});
        gba.visitVarInsn(Opcodes.ILOAD, 2);
        gba.visitVarInsn(Opcodes.ALOAD, 1);
        gba.visitInsn(Opcodes.ARRAYLENGTH);
        gba.visitJumpInsn(Opcodes.IF_ICMPGE, lEndLoop);
        gba.visitVarInsn(Opcodes.ALOAD, 1);
        gba.visitVarInsn(Opcodes.ILOAD, 2);
        gba.visitInsn(Opcodes.AALOAD);
        gba.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/shapes/VoxelShape", "toAabbs", "()Ljava/util/List;", false);
        gba.visitVarInsn(Opcodes.ASTORE, 3);
        gba.visitVarInsn(Opcodes.ALOAD, 0);
        gba.visitVarInsn(Opcodes.ILOAD, 2);
        gba.visitVarInsn(Opcodes.ALOAD, 3);
        gba.visitInsn(Opcodes.ICONST_0);
        gba.visitTypeInsn(Opcodes.ANEWARRAY, "net/minecraft/world/phys/AABB");
        gba.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", true);
        gba.visitTypeInsn(Opcodes.CHECKCAST, "[Lnet/minecraft/world/phys/AABB;");
        gba.visitInsn(Opcodes.AASTORE);
        gba.visitIincInsn(2, 1);
        gba.visitJumpInsn(Opcodes.GOTO, lLoop);
        gba.visitLabel(lEndLoop);
        gba.visitFrame(Opcodes.F_NEW, 3, new Object[]{"[[Lnet/minecraft/world/phys/AABB;", "[Lnet/minecraft/world/phys/shapes/VoxelShape;", Opcodes.INTEGER}, 0, new Object[]{});
        gba.visitVarInsn(Opcodes.ALOAD, 0);
        gba.visitFieldInsn(Opcodes.PUTSTATIC, HELPER, "basketAabbs", "[[Lnet/minecraft/world/phys/AABB;");
        gba.visitLabel(lHave);
        gba.visitFrame(Opcodes.F_NEW, 1, new Object[]{"[[Lnet/minecraft/world/phys/AABB;"}, 0, new Object[]{});
        gba.visitVarInsn(Opcodes.ALOAD, 0);
        gba.visitInsn(Opcodes.ARETURN);
        gba.visitMaxs(0, 0);
        gba.visitEnd();

        // public static List<ItemEntity> getBasketItemsToCollect(Basket basket, Level level, int facing)
        MethodVisitor gb = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getBasketItemsToCollect",
            "(L" + BASKET + ";Lnet/minecraft/world/level/Level;I)Ljava/util/List;", null, null);
        gb.visitCode();
        Label bNotZero = new Label(), bNotOne = new Label(), bLoop = new Label(), bRet = new Label();
        gb.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "getBasketAabbs", "()[[Lnet/minecraft/world/phys/AABB;", false);
        gb.visitVarInsn(Opcodes.ILOAD, 2);
        gb.visitInsn(Opcodes.AALOAD);
        gb.visitVarInsn(Opcodes.ASTORE, 3); // AABB[]
        gb.visitVarInsn(Opcodes.ALOAD, 3);
        gb.visitInsn(Opcodes.ARRAYLENGTH);
        gb.visitJumpInsn(Opcodes.IFNE, bNotZero);
        gb.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false);
        gb.visitInsn(Opcodes.ARETURN);

        gb.visitLabel(bNotZero);
        gb.visitFrame(Opcodes.F_NEW, 4, new Object[]{BASKET, "net/minecraft/world/level/Level", Opcodes.INTEGER, "[Lnet/minecraft/world/phys/AABB;"}, 0, new Object[]{});
        gb.visitVarInsn(Opcodes.ALOAD, 0);
        gb.visitMethodInsn(Opcodes.INVOKEINTERFACE, BASKET, "getLevelX", "()D", true);
        gb.visitLdcInsn(0.5d);
        gb.visitInsn(Opcodes.DSUB);
        gb.visitVarInsn(Opcodes.DSTORE, 4);
        gb.visitVarInsn(Opcodes.ALOAD, 0);
        gb.visitMethodInsn(Opcodes.INVOKEINTERFACE, BASKET, "getLevelY", "()D", true);
        gb.visitLdcInsn(0.5d);
        gb.visitInsn(Opcodes.DSUB);
        gb.visitVarInsn(Opcodes.DSTORE, 6);
        gb.visitVarInsn(Opcodes.ALOAD, 0);
        gb.visitMethodInsn(Opcodes.INVOKEINTERFACE, BASKET, "getLevelZ", "()D", true);
        gb.visitLdcInsn(0.5d);
        gb.visitInsn(Opcodes.DSUB);
        gb.visitVarInsn(Opcodes.DSTORE, 8);

        // Fast-path single AABB
        gb.visitVarInsn(Opcodes.ALOAD, 3);
        gb.visitInsn(Opcodes.ARRAYLENGTH);
        gb.visitInsn(Opcodes.ICONST_1);
        gb.visitJumpInsn(Opcodes.IF_ICMPNE, bNotOne);
        gb.visitVarInsn(Opcodes.ALOAD, 1);
        gb.visitLdcInsn(Type.getType("Lnet/minecraft/world/entity/item/ItemEntity;"));
        gb.visitVarInsn(Opcodes.ALOAD, 3);
        gb.visitInsn(Opcodes.ICONST_0);
        gb.visitInsn(Opcodes.AALOAD);
        gb.visitVarInsn(Opcodes.DLOAD, 4);
        gb.visitVarInsn(Opcodes.DLOAD, 6);
        gb.visitVarInsn(Opcodes.DLOAD, 8);
        gb.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "move", "(DDD)Lnet/minecraft/world/phys/AABB;", false);
        gb.visitFieldInsn(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntitySelector", "ENTITY_STILL_ALIVE", "Ljava/util/function/Predicate;");
        gb.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntitiesOfClass",
            "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;Ljava/util/function/Predicate;)Ljava/util/List;", false);
        gb.visitInsn(Opcodes.ARETURN);

        gb.visitLabel(bNotOne);
        gb.visitFrame(Opcodes.F_NEW, 7, new Object[]{BASKET, "net/minecraft/world/level/Level", Opcodes.INTEGER, "[Lnet/minecraft/world/phys/AABB;", Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE}, 0, new Object[]{});
        gb.visitTypeInsn(Opcodes.NEW, "java/util/ArrayList");
        gb.visitInsn(Opcodes.DUP);
        gb.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        gb.visitVarInsn(Opcodes.ASTORE, 10);
        gb.visitInsn(Opcodes.ICONST_0);
        gb.visitVarInsn(Opcodes.ISTORE, 11);
        gb.visitLabel(bLoop);
        gb.visitFrame(Opcodes.F_NEW, 9, new Object[]{BASKET, "net/minecraft/world/level/Level", Opcodes.INTEGER, "[Lnet/minecraft/world/phys/AABB;", Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[]{});
        gb.visitVarInsn(Opcodes.ILOAD, 11);
        gb.visitVarInsn(Opcodes.ALOAD, 3);
        gb.visitInsn(Opcodes.ARRAYLENGTH);
        gb.visitJumpInsn(Opcodes.IF_ICMPGE, bRet);
        gb.visitVarInsn(Opcodes.ALOAD, 10);
        gb.visitVarInsn(Opcodes.ALOAD, 1);
        gb.visitLdcInsn(Type.getType("Lnet/minecraft/world/entity/item/ItemEntity;"));
        gb.visitVarInsn(Opcodes.ALOAD, 3);
        gb.visitVarInsn(Opcodes.ILOAD, 11);
        gb.visitInsn(Opcodes.AALOAD);
        gb.visitVarInsn(Opcodes.DLOAD, 4);
        gb.visitVarInsn(Opcodes.DLOAD, 6);
        gb.visitVarInsn(Opcodes.DLOAD, 8);
        gb.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "move", "(DDD)Lnet/minecraft/world/phys/AABB;", false);
        gb.visitFieldInsn(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntitySelector", "ENTITY_STILL_ALIVE", "Ljava/util/function/Predicate;");
        gb.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntitiesOfClass",
            "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;Ljava/util/function/Predicate;)Ljava/util/List;", false);
        gb.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "addAll", "(Ljava/util/Collection;)Z", false);
        gb.visitInsn(Opcodes.POP);
        gb.visitIincInsn(11, 1);
        gb.visitJumpInsn(Opcodes.GOTO, bLoop);
        gb.visitLabel(bRet);
        gb.visitFrame(Opcodes.F_NEW, 9, new Object[]{BASKET, "net/minecraft/world/level/Level", Opcodes.INTEGER, "[Lnet/minecraft/world/phys/AABB;", Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[]{});
        gb.visitVarInsn(Opcodes.ALOAD, 10);
        gb.visitInsn(Opcodes.ARETURN);
        gb.visitMaxs(0, 0);
        gb.visitEnd();

        // public static int countVillagerFoodPoints(SimpleContainer inv, Map<Item, Integer> map)
        MethodVisitor cv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "countVillagerFoodPoints",
            "(Lnet/minecraft/world/SimpleContainer;Ljava/util/Map;)I", null, null);
        cv.visitCode();
        Label vLoop = new Label(), vNext = new Label(), vDone = new Label();
        cv.visitInsn(Opcodes.ICONST_0);
        cv.visitVarInsn(Opcodes.ISTORE, 2); // sum
        cv.visitVarInsn(Opcodes.ALOAD, 0);
        cv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/SimpleContainer", "getContainerSize", "()I", false);
        cv.visitVarInsn(Opcodes.ISTORE, 3); // size
        cv.visitInsn(Opcodes.ICONST_0);
        cv.visitVarInsn(Opcodes.ISTORE, 4); // i
        cv.visitLabel(vLoop);
        cv.visitFrame(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/world/SimpleContainer", "java/util/Map", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        cv.visitVarInsn(Opcodes.ILOAD, 4);
        cv.visitVarInsn(Opcodes.ILOAD, 3);
        cv.visitJumpInsn(Opcodes.IF_ICMPGE, vDone);
        cv.visitVarInsn(Opcodes.ALOAD, 0);
        cv.visitVarInsn(Opcodes.ILOAD, 4);
        cv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/SimpleContainer", "getItem", "(I)Lnet/minecraft/world/item/ItemStack;", false);
        cv.visitVarInsn(Opcodes.ASTORE, 5);
        cv.visitVarInsn(Opcodes.ALOAD, 5);
        cv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false);
        cv.visitJumpInsn(Opcodes.IFNE, vNext);
        cv.visitVarInsn(Opcodes.ALOAD, 1);
        cv.visitVarInsn(Opcodes.ALOAD, 5);
        cv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false);
        cv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
        cv.visitTypeInsn(Opcodes.CHECKCAST, "java/lang/Integer");
        cv.visitVarInsn(Opcodes.ASTORE, 6);
        cv.visitVarInsn(Opcodes.ALOAD, 6);
        cv.visitJumpInsn(Opcodes.IFNULL, vNext);
        cv.visitVarInsn(Opcodes.ILOAD, 2);
        cv.visitVarInsn(Opcodes.ALOAD, 5);
        cv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false);
        cv.visitVarInsn(Opcodes.ALOAD, 6);
        cv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false);
        cv.visitInsn(Opcodes.IMUL);
        cv.visitInsn(Opcodes.IADD);
        cv.visitVarInsn(Opcodes.ISTORE, 2);
        cv.visitLabel(vNext);
        cv.visitFrame(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/world/SimpleContainer", "java/util/Map", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        cv.visitIincInsn(4, 1);
        cv.visitJumpInsn(Opcodes.GOTO, vLoop);
        cv.visitLabel(vDone);
        cv.visitFrame(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/world/SimpleContainer", "java/util/Map", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        cv.visitVarInsn(Opcodes.ILOAD, 2);
        cv.visitInsn(Opcodes.IRETURN);
        cv.visitMaxs(0, 0);
        cv.visitEnd();

        // public static boolean isRichSoilNearWater(LevelReader level, BlockPos pos)
        MethodVisitor rs = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isRichSoilNearWater",
            "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;)Z", null, null);
        rs.visitCode();
        Label rX = new Label(), rZ = new Label(), rY = new Label(), rNextZ = new Label(), rNextX = new Label(), rDone = new Label();
        rs.visitVarInsn(Opcodes.ALOAD, 1);
        rs.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false);
        rs.visitVarInsn(Opcodes.ISTORE, 2); // bx
        rs.visitVarInsn(Opcodes.ALOAD, 1);
        rs.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false);
        rs.visitVarInsn(Opcodes.ISTORE, 3); // by
        rs.visitVarInsn(Opcodes.ALOAD, 1);
        rs.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false);
        rs.visitVarInsn(Opcodes.ISTORE, 4); // bz
        rs.visitTypeInsn(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos");
        rs.visitInsn(Opcodes.DUP);
        rs.visitMethodInsn(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false);
        rs.visitVarInsn(Opcodes.ASTORE, 5); // cur

        rs.visitIntInsn(Opcodes.BIPUSH, -4);
        rs.visitVarInsn(Opcodes.ISTORE, 6); // dx
        rs.visitLabel(rX);
        rs.visitFrame(Opcodes.F_NEW, 7, new Object[]{"net/minecraft/world/level/LevelReader", "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER}, 0, new Object[]{});
        rs.visitVarInsn(Opcodes.ILOAD, 6);
        rs.visitInsn(Opcodes.ICONST_4);
        rs.visitJumpInsn(Opcodes.IF_ICMPGT, rDone);
        rs.visitVarInsn(Opcodes.ILOAD, 2);
        rs.visitVarInsn(Opcodes.ILOAD, 6);
        rs.visitInsn(Opcodes.IADD);
        rs.visitVarInsn(Opcodes.ISTORE, 7); // x

        rs.visitIntInsn(Opcodes.BIPUSH, -4);
        rs.visitVarInsn(Opcodes.ISTORE, 8); // dz
        rs.visitLabel(rZ);
        rs.visitFrame(Opcodes.F_NEW, 9, new Object[]{"net/minecraft/world/level/LevelReader", "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        rs.visitVarInsn(Opcodes.ILOAD, 8);
        rs.visitInsn(Opcodes.ICONST_4);
        rs.visitJumpInsn(Opcodes.IF_ICMPGT, rNextX);
        rs.visitVarInsn(Opcodes.ILOAD, 4);
        rs.visitVarInsn(Opcodes.ILOAD, 8);
        rs.visitInsn(Opcodes.IADD);
        rs.visitVarInsn(Opcodes.ISTORE, 9); // z
        // Per-column hasChunk(x >> 4, z >> 4)
        rs.visitVarInsn(Opcodes.ALOAD, 0);
        rs.visitVarInsn(Opcodes.ILOAD, 7);
        rs.visitInsn(Opcodes.ICONST_4);
        rs.visitInsn(Opcodes.ISHR);
        rs.visitVarInsn(Opcodes.ILOAD, 9);
        rs.visitInsn(Opcodes.ICONST_4);
        rs.visitInsn(Opcodes.ISHR);
        rs.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "hasChunk", "(II)Z", true);
        rs.visitJumpInsn(Opcodes.IFEQ, rNextZ);

        rs.visitInsn(Opcodes.ICONST_0);
        rs.visitVarInsn(Opcodes.ISTORE, 10); // dy
        rs.visitLabel(rY);
        rs.visitFrame(Opcodes.F_NEW, 11, new Object[]{"net/minecraft/world/level/LevelReader", "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        rs.visitVarInsn(Opcodes.ILOAD, 10);
        rs.visitInsn(Opcodes.ICONST_1);
        rs.visitJumpInsn(Opcodes.IF_ICMPGT, rNextZ);
        rs.visitVarInsn(Opcodes.ALOAD, 5);
        rs.visitVarInsn(Opcodes.ILOAD, 7);
        rs.visitVarInsn(Opcodes.ILOAD, 3);
        rs.visitVarInsn(Opcodes.ILOAD, 10);
        rs.visitInsn(Opcodes.IADD);
        rs.visitVarInsn(Opcodes.ILOAD, 9);
        rs.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "set", "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false);
        rs.visitInsn(Opcodes.POP);
        rs.visitVarInsn(Opcodes.ALOAD, 0);
        rs.visitVarInsn(Opcodes.ALOAD, 5);
        rs.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "getFluidState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/material/FluidState;", true);
        rs.visitFieldInsn(Opcodes.GETSTATIC, "net/minecraft/tags/FluidTags", "WATER", "Lnet/minecraft/tags/TagKey;");
        rs.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/material/FluidState", "is", "(Lnet/minecraft/tags/TagKey;)Z", false);
        Label rNotWater = new Label();
        rs.visitJumpInsn(Opcodes.IFEQ, rNotWater);
        rs.visitInsn(Opcodes.ICONST_1);
        rs.visitInsn(Opcodes.IRETURN);
        rs.visitLabel(rNotWater);
        rs.visitFrame(Opcodes.F_NEW, 11, new Object[]{"net/minecraft/world/level/LevelReader", "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        rs.visitIincInsn(10, 1);
        rs.visitJumpInsn(Opcodes.GOTO, rY);

        rs.visitLabel(rNextZ);
        rs.visitFrame(Opcodes.F_NEW, 10, new Object[]{"net/minecraft/world/level/LevelReader", "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        rs.visitIincInsn(8, 1);
        rs.visitJumpInsn(Opcodes.GOTO, rZ);

        rs.visitLabel(rNextX);
        rs.visitFrame(Opcodes.F_NEW, 8, new Object[]{"net/minecraft/world/level/LevelReader", "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{});
        rs.visitIincInsn(6, 1);
        rs.visitJumpInsn(Opcodes.GOTO, rX);

        rs.visitLabel(rDone);
        rs.visitFrame(Opcodes.F_NEW, 7, new Object[]{"net/minecraft/world/level/LevelReader", "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER}, 0, new Object[]{});
        rs.visitVarInsn(Opcodes.ALOAD, 0);
        rs.visitVarInsn(Opcodes.ALOAD, 1);
        rs.visitMethodInsn(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/common/FarmlandWaterManager", "hasBlockWaterTicket", "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;)Z", false);
        rs.visitInsn(Opcodes.IRETURN);
        rs.visitMaxs(0, 0);
        rs.visitEnd();

        // public static List sortByDistanceSqr(List list, Vec3 origin)
        MethodVisitor sd = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "sortByDistanceSqr",
            "(Ljava/util/List;Lnet/minecraft/world/phys/Vec3;)Ljava/util/List;", null, null);
        sd.visitCode();
        Label sdRet = new Label();
        sd.visitVarInsn(Opcodes.ALOAD, 0);
        sd.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true);
        sd.visitInsn(Opcodes.ICONST_1);
        sd.visitJumpInsn(Opcodes.IF_ICMPLE, sdRet);
        sd.visitVarInsn(Opcodes.ALOAD, 0);
        sd.visitTypeInsn(Opcodes.NEW, CMP);
        sd.visitInsn(Opcodes.DUP);
        sd.visitVarInsn(Opcodes.ALOAD, 1);
        sd.visitMethodInsn(Opcodes.INVOKESPECIAL, CMP, "<init>", "(Lnet/minecraft/world/phys/Vec3;)V", false);
        sd.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "sort", "(Ljava/util/Comparator;)V", true);
        sd.visitLabel(sdRet);
        sd.visitFrame(Opcodes.F_NEW, 2, new Object[]{"java/util/List", "net/minecraft/world/phys/Vec3"}, 0, new Object[]{});
        sd.visitVarInsn(Opcodes.ALOAD, 0);
        sd.visitInsn(Opcodes.ARETURN);
        sd.visitMaxs(0, 0);
        sd.visitEnd();

        cw.visitEnd();
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        return out;
    }

    private static boolean patchVillagerUtils(ClassNode cn, boolean checkOnly) {
        boolean hasField = cn.fields.stream().anyMatch(f -> "OALGO$SNAPSHOT".equals(f.name));
        if (hasField) return false;
        if (checkOnly) return true;
        cn.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "OALGO$SNAPSHOT", "Ljava/util/Map;", null, null).visitEnd();
        for (MethodNode mn : cn.methods) {
            if ("addFoodToVillage".equals(mn.name)) {
                for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in.getOpcode() == Opcodes.RETURN) {
                        InsnList ins = new InsnList();
                        ins.add(new InsnNode(Opcodes.ACONST_NULL));
                        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, VILLAGER_UTILS, "OALGO$SNAPSHOT", "Ljava/util/Map;"));
                        mn.instructions.insertBefore(in, ins);
                    }
                }
            } else if ("getFoodPoints".equals(mn.name) && "()Ljava/util/Map;".equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lRet = new LabelNode();
                mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, VILLAGER_UTILS, "OALGO$SNAPSHOT", "Ljava/util/Map;"));
                mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
                mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, VILLAGER_UTILS, "FOOD_POINTS", "Ljava/util/Map;"));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/collect/ImmutableMap", "copyOf", "(Ljava/util/Map;)Lcom/google/common/collect/ImmutableMap;", false));
                mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, VILLAGER_UTILS, "OALGO$SNAPSHOT", "Ljava/util/Map;"));
                mn.instructions.add(lRet);
                mn.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/Map"}, 0, new Object[]{}));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));
            }
        }
        return true;
    }

    private static boolean patchVillagerMixin(ClassNode cn, boolean checkOnly) {
        for (MethodNode mn : cn.methods) {
            if (!"onCountFoodPointsInInventory".equals(mn.name)) continue;
            boolean already = false, hasStream = false;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode min) {
                    if (HELPER.equals(min.owner) && "countVillagerFoodPoints".equals(min.name)) already = true;
                    if ("stream".equals(min.name)) hasStream = true;
                }
            }
            if (already || !hasStream) return false;
            if (checkOnly) return true;
            // Original: 0: aload_0; checkcast Villager; getInventory; astore_2; ... stream sum ...; istore_3; aload_1; iload_3; Integer.valueOf; setReturnValue; return
            // Rewrite cleanly while preserving exact CallbackInfoReturnable call!
            MethodInsnNode setRet = null;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode min && "setReturnValue".equals(min.name)) {
                    setRet = min;
                    break;
                }
            }
            if (setRet == null) throw new IllegalStateException("Missing setReturnValue in VillagerMixin");
            String cirOwner = setRet.owner;
            String cirDesc = setRet.desc;
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            mn.localVariables = null;
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/npc/villager/Villager"));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/npc/villager/Villager", "getInventory", "()Lnet/minecraft/world/SimpleContainer;", false));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VILLAGER_UTILS, "getFoodPoints", "()Ljava/util/Map;", false));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "countVillagerFoodPoints", "(Lnet/minecraft/world/SimpleContainer;Ljava/util/Map;)I", false));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cirOwner, "setReturnValue", cirDesc, false));
            mn.instructions.add(new InsnNode(Opcodes.RETURN));
            return true;
        }
        return false;
    }

    private static boolean patchBasket(ClassNode cn, boolean checkOnly) {
        for (MethodNode mn : cn.methods) {
            if (!"getItemsToCollect".equals(mn.name)) continue;
            boolean already = false, hasStream = false;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode min) {
                    if (HELPER.equals(min.owner) && "getBasketItemsToCollect".equals(min.name)) already = true;
                    if ("stream".equals(min.name)) hasStream = true;
                }
            }
            if (already || !hasStream) return false;
            if (checkOnly) return true;
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            mn.localVariables = null;
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getBasketItemsToCollect", "(L" + BASKET + ";Lnet/minecraft/world/level/Level;I)Ljava/util/List;", false));
            mn.instructions.add(new InsnNode(Opcodes.ARETURN));
            return true;
        }
        return false;
    }

    private static boolean patchStove(ClassNode cn, boolean checkOnly) {
        for (MethodNode mn : cn.methods) {
            if (!"getNextEmptySlot".equals(mn.name) || !"()I".equals(mn.desc)) continue;
            boolean hasStream = false;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode min && "java/util/stream/IntStream".equals(min.owner)) hasStream = true;
            }
            if (!hasStream) return false;
            if (checkOnly) return true;
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            mn.localVariables = null;
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lNotFound = new LabelNode();
            mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
            mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, STOVE, "items", "Lnet/neoforged/neoforge/transfer/item/ItemStacksResourceHandler;"));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemStacksResourceHandler", "size", "()I", false));
            mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            mn.instructions.add(lLoop);
            mn.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{STOVE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNotFound));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, STOVE, "items", "Lnet/neoforged/neoforge/transfer/item/ItemStacksResourceHandler;"));
            mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemStacksResourceHandler", "getResource", "(I)Lnet/neoforged/neoforge/transfer/resource/Resource;", false));
            mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforge/transfer/item/ItemResource"));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource", "isEmpty", "()Z", false));
            mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            mn.instructions.add(new InsnNode(Opcodes.IRETURN));
            mn.instructions.add(lNext);
            mn.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{STOVE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            mn.instructions.add(new IincInsnNode(1, 1));
            mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            mn.instructions.add(lNotFound);
            mn.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{STOVE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            mn.instructions.add(new InsnNode(Opcodes.ICONST_M1));
            mn.instructions.add(new InsnNode(Opcodes.IRETURN));
            return true;
        }
        return false;
    }

    private static boolean patchRichSoil(ClassNode cn, boolean checkOnly) {
        for (MethodNode mn : cn.methods) {
            if (!"isNearWater".equals(mn.name)) continue;
            boolean hasBc = false;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode min && "betweenClosed".equals(min.name)) hasBc = true;
            }
            if (!hasBc) return false;
            if (checkOnly) return true;
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            mn.localVariables = null;
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "isRichSoilNearWater", "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;)Z", false));
            mn.instructions.add(new InsnNode(Opcodes.IRETURN));
            return true;
        }
        return false;
    }

    private static boolean patchCandle(ClassNode cn, boolean checkOnly) {
        boolean hasField = cn.fields.stream().anyMatch(f -> "OALGO$SHAPE".equals(f.name));
        if (hasField) return false;
        if (checkOnly) return true;
        cn.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "OALGO$SHAPE", "Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null).visitEnd();
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) {
                for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in.getOpcode() == Opcodes.RETURN) {
                        InsnList ins = new InsnList();
                        ins.add(new LdcInsnNode(6.0d)); ins.add(new LdcInsnNode(3.0d)); ins.add(new LdcInsnNode(6.0d));
                        ins.add(new LdcInsnNode(10.0d)); ins.add(new LdcInsnNode(11.0d)); ins.add(new LdcInsnNode(10.0d));
                        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Block", "box", "(DDDDDD)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
                        ins.add(new LdcInsnNode(7.0d)); ins.add(new InsnNode(Opcodes.DCONST_1)); ins.add(new LdcInsnNode(7.0d));
                        ins.add(new LdcInsnNode(9.0d)); ins.add(new LdcInsnNode(3.0d)); ins.add(new LdcInsnNode(9.0d));
                        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Block", "box", "(DDDDDD)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
                        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "or", "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/VoxelShape;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
                        ins.add(new LdcInsnNode(5.0d)); ins.add(new InsnNode(Opcodes.DCONST_0)); ins.add(new LdcInsnNode(5.0d));
                        ins.add(new LdcInsnNode(11.0d)); ins.add(new InsnNode(Opcodes.DCONST_1)); ins.add(new LdcInsnNode(11.0d));
                        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Block", "box", "(DDDDDD)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
                        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "or", "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/VoxelShape;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
                        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, CANDLE, "OALGO$SHAPE", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
                        mn.instructions.insertBefore(in, ins);
                    }
                }
            } else if ("getShape".equals(mn.name)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CANDLE, "OALGO$SHAPE", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));
            }
        }
        return true;
    }

    private static boolean patchMonsterYam(ClassNode cn, boolean checkOnly) {
        for (MethodNode mn : cn.methods) {
            if (!"tick".equals(mn.name) || !"()V".equals(mn.desc)) continue;
            // Check already patched
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode min && "getId".equals(min.name) && "()I".equals(min.desc)) return false;
            }
            // Locate first getEntitiesOfClass(LivingEntity.class, ...) and the getTarget() right after the aura loop
            AbstractInsnNode auraStart = null;
            AbstractInsnNode auraEnd = null;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (auraStart == null && in instanceof MethodInsnNode min && "getEntitiesOfClass".equals(min.name)) {
                    // Walk back to `aload_0` before `invokevirtual level()`
                    AbstractInsnNode back = min;
                    while (back != null) {
                        if (back instanceof MethodInsnNode bm && "level".equals(bm.name) && back.getPrevious() instanceof VarInsnNode v && v.var == 0) {
                            auraStart = v;
                            break;
                        }
                        back = back.getPrevious();
                    }
                } else if (auraStart != null && in instanceof MethodInsnNode min && "getTarget".equals(min.name) && min.getPrevious() instanceof VarInsnNode v && v.var == 0) {
                    auraEnd = v;
                    break;
                }
            }
            if (auraStart == null || auraEnd == null) throw new IllegalStateException("MonsterYamEntity.tick pattern not found");
            if (checkOnly) return true;

            // Reuse the existing LabelNode + FrameNode immediately before auraEnd (offset 150)
            LabelNode lSkip = null;
            for (AbstractInsnNode back = auraEnd.getPrevious(); back != null; back = back.getPrevious()) {
                if (back instanceof LabelNode ln) {
                    lSkip = ln;
                    break;
                }
                if (!(back instanceof FrameNode) && !(back instanceof LineNumberNode)) break;
            }
            boolean needFrame = (lSkip == null);
            if (lSkip == null) lSkip = new LabelNode();

            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, MONSTER_YAM, "tickCount", "I"));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MONSTER_YAM, "getId", "()I", false));
            guard.add(new InsnNode(Opcodes.IADD));
            guard.add(new IntInsnNode(Opcodes.BIPUSH, 10));
            guard.add(new InsnNode(Opcodes.IREM));
            guard.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
            mn.instructions.insertBefore(auraStart, guard);

            if (needFrame) {
                InsnList target = new InsnList();
                target.add(lSkip);
                target.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{MONSTER_YAM}, 0, new Object[]{}));
                mn.instructions.insertBefore(auraEnd, target);
            }
            return true;
        }
        return false;
    }

    private static boolean patchRangeEffect(ClassNode cn, boolean checkOnly) {
        for (MethodNode mn : cn.methods) {
            if (!"getEntitiesInRange".equals(mn.name)) continue;
            AbstractInsnNode streamCall = null;
            AbstractInsnNode retInsn = null;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode min && "stream".equals(min.name)) streamCall = min;
                if (streamCall != null && in.getOpcode() == Opcodes.ARETURN) {
                    retInsn = in;
                    break;
                }
            }
            if (streamCall == null) return false;
            if (checkOnly) return true;
            // Remove everything from streamCall up to (not including) retInsn
            AbstractInsnNode cur = streamCall;
            while (cur != null && cur != retInsn) {
                AbstractInsnNode nxt = cur.getNext();
                mn.instructions.remove(cur);
                cur = nxt;
            }
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, 3)); // Vec3 pos
            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "sortByDistanceSqr", "(Ljava/util/List;Lnet/minecraft/world/phys/Vec3;)Ljava/util/List;", false));
            mn.instructions.insertBefore(retInsn, rep);
            return true;
        }
        return false;
    }

    private static boolean patchDirectionValues(ClassNode cn, boolean checkOnly) {
        int pending = 0;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) continue;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESTATIC
                    && "net/minecraft/core/Direction".equals(min.owner) && "values".equals(min.name)) {
                    pending++;
                    if (!checkOnly) {
                        mn.instructions.set(min, new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "DIRECTIONS", "[Lnet/minecraft/core/Direction;"));
                    }
                }
            }
        }
        return pending > 0;
    }

    private static boolean hasDirCache(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof FieldInsnNode fin && HELPER.equals(fin.owner) && "DIRECTIONS".equals(fin.name)) return true;
            }
        }
        return false;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        Map<String, String> pending = new LinkedHashMap<>();
        int patched = 0;
        int already = 0;

        String[] files = {
            VILLAGER_UTILS, VILLAGER_MIXIN, BASKET, STOVE, RICH_SOIL,
            CANDLE, MONSTER_YAM, RANGE_EFF, FLUID_REND, BASE_LEAVES, PEACH_LEAVES
        };
        for (String rel : files) {
            byte[] bytes = Files.readAllBytes(inDir.resolve(rel + ".class"));
            ClassNode cn = new ClassNode();
            new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean isPending = switch (rel) {
                case VILLAGER_UTILS -> patchVillagerUtils(cn, true);
                case VILLAGER_MIXIN -> patchVillagerMixin(cn, true);
                case BASKET -> patchBasket(cn, true);
                case STOVE -> patchStove(cn, true);
                case RICH_SOIL -> patchRichSoil(cn, true);
                case CANDLE -> patchCandle(cn, true);
                case MONSTER_YAM -> patchMonsterYam(cn, true);
                case RANGE_EFF -> patchRangeEffect(cn, true);
                case FLUID_REND, BASE_LEAVES, PEACH_LEAVES -> patchDirectionValues(cn, true);
                default -> false;
            };
            if (isPending) {
                pending.put(rel, "pending");
                if ("--apply".equals(mode)) {
                    switch (rel) {
                        case VILLAGER_UTILS -> patchVillagerUtils(cn, false);
                        case VILLAGER_MIXIN -> patchVillagerMixin(cn, false);
                        case BASKET -> patchBasket(cn, false);
                        case STOVE -> patchStove(cn, false);
                        case RICH_SOIL -> patchRichSoil(cn, false);
                        case CANDLE -> patchCandle(cn, false);
                        case MONSTER_YAM -> patchMonsterYam(cn, false);
                        case RANGE_EFF -> patchRangeEffect(cn, false);
                        case FLUID_REND, BASE_LEAVES, PEACH_LEAVES -> patchDirectionValues(cn, false);
                    }
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] out = cw.toByteArray();
                    verifyBytes(out);
                    Path dst = outDir.resolve(rel + ".class");
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                    patched++;
                }
            } else {
                already++;
            }
        }

        if ("--check".equals(mode)) {
            if (pending.isEmpty() && already == files.length) {
                System.out.println("PATCHED (pending=0, already=" + already + ")");
                System.exit(0);
            } else {
                System.out.println("UNPATCHED (pending=" + pending.keySet() + ", already=" + already + ")");
                System.exit(1);
            }
        }

        if (patched > 0) {
            Path hp = outDir.resolve(HELPER + ".class");
            Files.createDirectories(hp.getParent());
            Files.write(hp, buildHelper());
            Files.write(outDir.resolve(CMP + ".class"), buildDistComparator());
            System.out.println("APPLIED classes=" + patched + " helpers=2");
        } else if (pending.isEmpty() && already == files.length) {
            System.out.println("ALREADY_PATCHED");
        } else {
            throw new IllegalStateException("Unexpected state: " + pending.keySet());
        }
    }
}
"""


def run_helper(jar_path: Path, mode: str) -> tuple[int, str, dict[str, bytes]]:
    asm_jars = find_asm_paths()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        src = work / "PatchFD.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            for rel in TARGET_CLASSES:
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
        subprocess.run([javac, "-cp", cp, "-d", str(work), str(src)], check=True)
        proc = subprocess.run(
            [java, "-cp", f"{work}{os.pathsep}{cp}", "PatchFD", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        msg = (proc.stdout + proc.stderr).strip()
        repls: dict[str, bytes] = {}
        if proc.returncode == 0 and mode == "--apply":
            for p in sorted(out_dir.rglob("*.class")):
                repls[p.relative_to(out_dir).as_posix()] = p.read_bytes()
        return proc.returncode, msg, repls


def write_jar_with_additions(jar_path: Path, repls: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry: {info.filename}")
                seen.add(info.filename)
                data = repls.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.compress_type = info.compress_type
                out_info.comment = info.comment
                out_info.extra = b""
                zout.writestr(out_info, data, compress_type=info.compress_type)
            for name in sorted(repls):
                if name not in seen:
                    out_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, repls[name], compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def apply_jar(jar_path: Path) -> str:
    rc, msg, repls = run_helper(jar_path, "--apply")
    if rc != 0:
        raise RuntimeError(f"Failed ({rc}): {msg}")
    if repls:
        write_jar_with_additions(jar_path, repls)
    return msg


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        c1 = work / "c1.jar"
        c2 = work / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        m1 = apply_jar(c1)
        h1 = sha256_file(c1)
        rc_chk, m_chk, _ = run_helper(c1, "--check")
        m2 = apply_jar(c1)
        h2 = sha256_file(c1)
        apply_jar(c2)
        h3 = sha256_file(c2)
        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()
        rc_neg, _, _ = run_helper(jar_path, "--check")
        neg_ok = rc_neg == 1
        idem = (h1 == h2) and ("ALREADY_PATCHED" in m2)
        det = h1 == h3
        print(f"SELF_TEST r1={m1} chk=({rc_chk},{m_chk}) r2={m2} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz}")
        if not (rc_chk == 0 and idem and det and neg_ok and tz is None):
            sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        self_test(args.jar)
    elif args.apply:
        msg = apply_jar(args.jar)
        print(f"{msg} SHA256={sha256_file(args.jar)} SIZE={args.jar.stat().st_size}")
    else:
        rc, msg, _ = run_helper(args.jar, "--check")
        print(msg)
        sys.exit(rc)


if __name__ == "__main__":
    main()
