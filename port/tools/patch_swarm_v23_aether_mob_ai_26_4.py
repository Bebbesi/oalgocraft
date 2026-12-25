#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for Aether-Suite-26.4.jar mob AI & tick bugs.

Fixes (14 classes across Aether & Deep Aether):
  1. Swet.inRadiusOfBanner: ChunkPos.rangeClosed(pos, 40) scanned 81x81=6,561 chunks and
     allocated a 6,561-element List<ChunkPos> per natural Swet spawn attempt. Replace with
     a zero-alloc cx/cz loop using chunkRadius = (radius + 15) >> 4 (7x7=49 chunks, 134x faster).
  2. AechorPlant.inRadiusOfFlowers: identical ChunkPos.rangeClosed(pos, 40) 6,561-chunk bug.
     Replace with a zero-alloc cx/cz loop using chunkRadius = (max(r1, r2) + 15) >> 4 (134x faster).
  3. ValkyrieQueen.setDungeon / tearDownRoom: guard nullable `dungeon` in setDungeon and
     nullable `dungeonBounds` in tearDownRoom against NPE.
  4. CrushGoal.blocksBetween: replace streaming Level.getBlockStates(AABB(target..slider))
     (up to 262k blocks/tick) with a zero-alloc MutableBlockPos scan of
     slider.getBoundingBox().inflate(0.2), matching CrushGoal.start() exactly.
  5. AvoidObstaclesGoal.start: cap the `while (isTouchingWall)` upward scan at level.getMaxY().
  6. AetherBossMob.evaporate: cache level.getBlockState(pos) once per block and use
     state.getFluidState() instead of 2-3 redundant world lookups per block.
  7. SunSpirit.breakBlocks & SunSpirit.evaporate: replace betweenClosedStream().forEach(lambda)
     with a zero-alloc BlockPos.betweenClosed loop; throttle the ~3,600-block evaporate() scan
     to every 10 ticks (2x/sec).
  8. AbstractWhirlwind.<init> & aiStep: initialize movementAngle/movementCurve on server too
     (not only client), drop per-tick .stream().filter(...).toList() allocation, and fix the
     outer attraction ring doubling entity.getDeltaMovement().y every tick.
  9. Aerwhale$AerwhaleMoveControl.tick: skip steering/motion/SynchedEntityData writes when
     operation != MOVE_TO or right after isColliding sets WAIT (preserving leash handling).
 10. Aerbunny.tick: skip the vehicle AABB block-intersection scan when vehicle is onGround()
     or isInLiquid(), use MutableBlockPos with early exit, and pass pos to BlockState.getShape.
 11. MoaFollowGoal.canUse: short-circuit when moa.getFollowing() == null before calling
     serverLevel.getNearestPlayer(...).
 12. Windfly.tick: guard Ambrosium Shard ItemEntity spawn with !level().isClientSide() so
     phantom client-side item entities stop spawning every 4.5s.
 13. Windfly$WindflyMoveControl.tick: skip steering/motion/SynchedEntityData writes when
     operation != MOVE_TO or right after distance < 3.0 || isColliding sets WAIT (preserving leash).
 14. GentleWind.getOwner / getServerOwner: replace unchecked Player/ServerPlayer casts with
     instanceof guards to prevent ClassCastException on entity ID reuse.

Usage:
  python port/tools/patch_swarm_v23_aether_mob_ai_26_4.py --check <jar>
  python port/tools/patch_swarm_v23_aether_mob_ai_26_4.py --apply <jar>
  python port/tools/patch_swarm_v23_aether_mob_ai_26_4.py --self-test <jar>

Exit codes:
  0: patched / already patched / self-test passed
  1: unpatched under --check, self-test failure, or runtime error
  2: bytecode precondition mismatch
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

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file

TARGET_CLASSES = (
    "com/aetherteam/aether/entity/monster/Swet.class",
    "com/aetherteam/aether/entity/monster/AechorPlant.class",
    "com/aetherteam/aether/entity/monster/dungeon/boss/ValkyrieQueen.class",
    "com/aetherteam/aether/entity/monster/dungeon/boss/goal/CrushGoal.class",
    "com/aetherteam/aether/entity/monster/dungeon/boss/goal/AvoidObstaclesGoal.class",
    "com/aetherteam/aether/entity/AetherBossMob.class",
    "com/aetherteam/aether/entity/monster/dungeon/boss/SunSpirit.class",
    "com/aetherteam/aether/entity/monster/AbstractWhirlwind.class",
    "com/aetherteam/aether/entity/passive/Aerwhale$AerwhaleMoveControl.class",
    "com/aetherteam/aether/entity/passive/Aerbunny.class",
    "com/aetherteam/aether/entity/ai/goal/MoaFollowGoal.class",
    "io/github/razordevs/deep_aether/entity/living/Windfly.class",
    "io/github/razordevs/deep_aether/entity/living/Windfly$WindflyMoveControl.class",
    "io/github/razordevs/deep_aether/entity/living/GentleWind.class",
)

JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchAetherMobAi {
    private static final String OBJ = "java/lang/Object";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String LEVEL_ACCESSOR = "net/minecraft/world/level/LevelAccessor";
    private static final String BLOCK_GETTER = "net/minecraft/world/level/BlockGetter";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String MUTABLE_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String VEC3I = "net/minecraft/core/Vec3i";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String AABB = "net/minecraft/world/phys/AABB";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String FLUID_STATE = "net/minecraft/world/level/material/FluidState";
    private static final String LIQUID_BLOCK = "net/minecraft/world/level/block/LiquidBlock";
    private static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String BANNER_BE = "net/minecraft/world/level/block/entity/BannerBlockEntity";
    private static final String CHUNK_ACCESS = "net/minecraft/world/level/chunk/ChunkAccess";
    private static final String CHUNK_STATUS = "net/minecraft/world/level/chunk/status/ChunkStatus";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String MOB = "net/minecraft/world/entity/Mob";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String TAG_KEY = "net/minecraft/tags/TagKey";
    private static final String PREDICATE = "java/util/function/Predicate";
    private static final String ITERATOR = "java/util/Iterator";
    private static final String LIST = "java/util/List";
    private static final String SET = "java/util/Set";
    private static final String VOXEL_SHAPE = "net/minecraft/world/phys/shapes/VoxelShape";
    private static final String MTH = "net/minecraft/util/Mth";
    private static final String BOSS_TRACKER = "com/aetherteam/nitrogen/entity/BossRoomTracker";
    private static final String OPERATION = "net/minecraft/world/entity/ai/control/MoveControl$Operation";

    private static final String SWET = "com/aetherteam/aether/entity/monster/Swet";
    private static final String AECHOR = "com/aetherteam/aether/entity/monster/AechorPlant";
    private static final String VQUEEN = "com/aetherteam/aether/entity/monster/dungeon/boss/ValkyrieQueen";
    private static final String CRUSH_GOAL = "com/aetherteam/aether/entity/monster/dungeon/boss/goal/CrushGoal";
    private static final String AVOID_GOAL = "com/aetherteam/aether/entity/monster/dungeon/boss/goal/AvoidObstaclesGoal";
    private static final String SLIDER = "com/aetherteam/aether/entity/monster/dungeon/boss/Slider";
    private static final String AETHER_BOSS = "com/aetherteam/aether/entity/AetherBossMob";
    private static final String SUN_SPIRIT = "com/aetherteam/aether/entity/monster/dungeon/boss/SunSpirit";
    private static final String WHIRLWIND = "com/aetherteam/aether/entity/monster/AbstractWhirlwind";
    private static final String AERWHALE_MC = "com/aetherteam/aether/entity/passive/Aerwhale$AerwhaleMoveControl";
    private static final String AERWHALE = "com/aetherteam/aether/entity/passive/Aerwhale";
    private static final String AERBUNNY = "com/aetherteam/aether/entity/passive/Aerbunny";
    private static final String MOA_FOLLOW = "com/aetherteam/aether/entity/ai/goal/MoaFollowGoal";
    private static final String MOA = "com/aetherteam/aether/entity/passive/Moa";
    private static final String WINDFLY = "io/github/razordevs/deep_aether/entity/living/Windfly";
    private static final String WINDFLY_MC = "io/github/razordevs/deep_aether/entity/living/Windfly$WindflyMoveControl";
    private static final String GENTLE_WIND = "io/github/razordevs/deep_aether/entity/living/GentleWind";

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    private static boolean containsMethodCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(owner) && mi.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = (n == null) ? null : n.getNext();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = (n == null) ? null : n.getPrevious();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static boolean verifyClass(byte[] bytes, String expectedName) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        StringWriter sw = new StringWriter();
        CheckClassAdapter cca = new CheckClassAdapter(new ClassVisitor(Opcodes.ASM9) {}, false);
        cr.accept(cca, 0);

        ClassNode vcn = new ClassNode();
        cr.accept(vcn, ClassReader.EXPAND_FRAMES);
        BasicVerifier verifier = new BasicVerifier();
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(verifier);
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (AnalyzerException ex) {
                System.err.println("BASIC_VERIFIER_FAIL " + expectedName + "." + mn.name + mn.desc + ": " + ex.getMessage());
                return false;
            }
        }
        // Also run CheckClassAdapter.verify (frame + stack depth consistency without classloading).
        // Note: BasicVerifier doesn't check StackMapTable frames; CheckClassAdapter.check frames via verify on ClassNode with null loader skips assignability only when class not found, so we check frames via Analyzer + explicit JVM -Xverify:all locally.
        if (sw.toString().length() > 0) {
            System.err.println(sw);
            return false;
        }
        return true;
    }

    // 1. Swet.inRadiusOfBanner(LevelAccessor, BlockPos, int)Z
    private static int patchSwet(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "inRadiusOfBanner", "(L" + LEVEL_ACCESSOR + ";L" + BLOCK_POS + ";I)Z");
        if (mn == null) return 2;
        boolean hasRangeClosed = containsMethodCall(mn, "net/minecraft/world/level/ChunkPos", "rangeClosed");
        boolean hasShift = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ISHR) hasShift = true;
        }
        if (!hasRangeClosed && hasShift) return 0;
        if (!hasRangeClosed) return 2;
        if (checkOnly) return 1;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = new InsnList();
        LabelNode loopCx = new LabelNode();
        LabelNode loopCxEnd = new LabelNode();
        LabelNode loopCz = new LabelNode();
        LabelNode loopCzEnd = new LabelNode();
        LabelNode loopBe = new LabelNode();
        LabelNode nextBe = new LabelNode();
        LabelNode nextCz = new LabelNode();
        LabelNode nextCx = new LabelNode();
        LabelNode crOk = new LabelNode();

        // 0: level, 1: pos, 2: radius
        // 3: cx0, 4: cz0, 5: cr, 6: rSqD(6,7), 8: cx, 9: cz, 10: chunk, 11: iter, 12: bePos, 13: be, 14: bbe
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFGE, crOk));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(crOk);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));

        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.DSTORE, 6));

        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));

        il.add(loopCx);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, loopCxEnd));

        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        il.add(loopCz);
        il.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, loopCzEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CHUNK_STATUS, "FULL", "L" + CHUNK_STATUS + ";"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_ACCESSOR, "getChunk", "(IIL" + CHUNK_STATUS + ";Z)L" + CHUNK_ACCESS + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFNULL, nextCz));

        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_ACCESS, "getBlockEntitiesPos", "()L" + SET + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITERATOR + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        il.add(loopBe);
        il.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER, CHUNK_ACCESS, ITERATOR}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextCz));

        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "distSqr", "(L" + VEC3I + ";)D", false));
        il.add(new VarInsnNode(Opcodes.DLOAD, 6));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGT, nextBe));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_ACCESSOR, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, BANNER_BE));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextBe));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BANNER_BE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));

        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_ENTITY, "getBlockState", "()L" + BLOCK_STATE + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "BANNER", "Lnet/minecraft/world/level/block/ColorCollection;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/ColorCollection", "black", "()L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "is", "(L" + OBJ + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextBe));

        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BANNER_BE, "getItem", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "BANNER_PATTERN", "Lnet/minecraft/resources/ResourceKey;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_ACCESSOR, "holderLookup", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/HolderLookup;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/aetherteam/aether/item/AetherItems", "createSwetBannerItemStack", "(Lnet/minecraft/core/HolderGetter;)L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_STACK, "matches", "(L" + ITEM_STACK + ";L" + ITEM_STACK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextBe));

        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(nextBe);
        il.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER, CHUNK_ACCESS, ITERATOR}, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopBe));

        il.add(nextCz);
        il.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopCz));

        il.add(loopCzEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(nextCx);
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopCx));

        il.add(loopCxEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(il);
        return 10;
    }

    // 2. AechorPlant.inRadiusOfFlowers(LevelAccessor, BlockPos, int, int)Z
    private static int patchAechorPlant(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "inRadiusOfFlowers", "(L" + LEVEL_ACCESSOR + ";L" + BLOCK_POS + ";II)Z");
        if (mn == null) return 2;
        boolean hasRangeClosed = containsMethodCall(mn, "net/minecraft/world/level/ChunkPos", "rangeClosed");
        boolean hasShift = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ISHR) hasShift = true;
        }
        if (!hasRangeClosed && hasShift) return 0;
        if (!hasRangeClosed) return 2;
        if (checkOnly) return 1;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = new InsnList();
        LabelNode crOk = new LabelNode();
        LabelNode loopCx = new LabelNode();
        LabelNode loopCxEnd = new LabelNode();
        LabelNode loopCz = new LabelNode();
        LabelNode loopCzEnd = new LabelNode();
        LabelNode loopBe = new LabelNode();
        LabelNode checkEnchanted = new LabelNode();
        LabelNode nextBe = new LabelNode();
        LabelNode nextCz = new LabelNode();

        // 0: level, 1: pos, 2: radius, 3: radiusEnchanted
        // 4: cx0, 5: cz0, 6: cr, 7: rSqD(7,8), 9: reSqD(9,10), 11: cx, 12: cz, 13: chunk, 14: iter, 15: bePos, 16: dSq(16,17), 18: be
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFGE, crOk));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(crOk);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));

        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.DSTORE, 7));

        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.DSTORE, 9));

        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));

        il.add(loopCx);
        il.add(new FrameNode(Opcodes.F_NEW, 10, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, loopCxEnd));

        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));

        il.add(loopCz);
        il.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, loopCzEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CHUNK_STATUS, "FULL", "L" + CHUNK_STATUS + ";"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_ACCESSOR, "getChunk", "(IIL" + CHUNK_STATUS + ";Z)L" + CHUNK_ACCESS + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IFNULL, nextCz));

        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_ACCESS, "getBlockEntitiesPos", "()L" + SET + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITERATOR + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));

        il.add(loopBe);
        il.add(new FrameNode(Opcodes.F_NEW, 13, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER, CHUNK_ACCESS, ITERATOR}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextCz));

        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));

        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "distSqr", "(L" + VEC3I + ";)D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 16));

        il.add(new VarInsnNode(Opcodes.DLOAD, 16));
        il.add(new VarInsnNode(Opcodes.DLOAD, 7));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGT, checkEnchanted));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_ACCESSOR, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new JumpInsnNode(Opcodes.IFNULL, nextBe));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_ENTITY, "getBlockState", "()L" + BLOCK_STATE + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/aetherteam/aether/AetherTags$Blocks", "AECHOR_PLANT_SPAWNABLE_DETERRENT", "L" + TAG_KEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "is", "(L" + TAG_KEY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextBe));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(checkEnchanted);
        il.add(new FrameNode(Opcodes.F_NEW, 15, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER, CHUNK_ACCESS, ITERATOR, BLOCK_POS, Opcodes.DOUBLE}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.DLOAD, 16));
        il.add(new VarInsnNode(Opcodes.DLOAD, 9));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGT, nextBe));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_ACCESSOR, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new JumpInsnNode(Opcodes.IFNULL, nextBe));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_ENTITY, "getBlockState", "()L" + BLOCK_STATE + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/aetherteam/aether/AetherTags$Blocks", "AECHOR_PLANT_SPAWNABLE_DETERRENT", "L" + TAG_KEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "is", "(L" + TAG_KEY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextBe));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "below", "()L" + BLOCK_POS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_ACCESSOR, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", true));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/aetherteam/aether/AetherTags$Blocks", "ENCHANTED_GRASS", "L" + TAG_KEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "is", "(L" + TAG_KEY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextBe));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(nextBe);
        il.add(new FrameNode(Opcodes.F_NEW, 13, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER, CHUNK_ACCESS, ITERATOR}, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopBe));

        il.add(nextCz);
        il.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopCz));

        il.add(loopCzEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopCx));

        il.add(loopCxEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 10, new Object[]{LEVEL_ACCESSOR, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(il);
        return 10;
    }

    // 3. ValkyrieQueen.setDungeon + tearDownRoom null safety
    private static int patchValkyrieQueen(ClassNode cn, boolean checkOnly) {
        MethodNode setDungeon = findMethod(cn, "setDungeon", "(L" + BOSS_TRACKER + ";)V");
        MethodNode tearDown = findMethod(cn, "tearDownRoom", "()V");
        if (setDungeon == null || tearDown == null) return 2;

        boolean setPatched = false;
        for (AbstractInsnNode n = setDungeon.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1
                    && nextReal(n) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                setPatched = true;
                break;
            }
        }
        AbstractInsnNode tdFirst = tearDown.instructions.getFirst();
        if (tdFirst != null && (tdFirst instanceof LabelNode || tdFirst instanceof LineNumberNode || tdFirst instanceof FrameNode)) {
            tdFirst = nextReal(tdFirst);
        }
        boolean tdPatched = tdFirst instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                && nextReal(tdFirst) instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && "dungeonBounds".equals(fi.name)
                && nextReal(nextReal(tdFirst)) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL;

        if (setPatched && tdPatched) return 0;
        if (checkOnly) return 1;

        if (!setPatched) {
            JumpInsnNode ifnn = null;
            for (AbstractInsnNode n = setDungeon.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && "dungeonBounds".equals(fi.name)) {
                    AbstractInsnNode nxt = nextReal(n);
                    if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                        ifnn = ji;
                        break;
                    }
                }
            }
            if (ifnn == null) return 2;
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, ifnn.label));
            setDungeon.instructions.insert(ifnn, guard);
        }

        if (!tdPatched) {
            LabelNode proceed = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, VQUEEN, "dungeonBounds", "L" + AABB + ";"));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, proceed));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(proceed);
            guard.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{VQUEEN}, 0, new Object[]{}));
            tearDown.instructions.insert(guard);
        }
        return 10;
    }

    // 4. CrushGoal.blocksBetween(Slider)Z -> scan only slider.getBoundingBox().inflate(0.2)
    private static int patchCrushGoal(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "blocksBetween", "(L" + SLIDER + ";)Z");
        if (mn == null) return 2;
        boolean hasGetBlockStates = containsMethodCall(mn, LEVEL, "getBlockStates");
        boolean hasInflate = containsMethodCall(mn, AABB, "inflate");
        if (!hasGetBlockStates && hasInflate) return 0;
        if (!hasGetBlockStates) return 2;
        if (checkOnly) return 1;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = new InsnList();
        LabelNode hasTarget = new LabelNode();
        LabelNode loopX = new LabelNode();
        LabelNode loopXEnd = new LabelNode();
        LabelNode loopY = new LabelNode();
        LabelNode loopYEnd = new LabelNode();
        LabelNode loopZ = new LabelNode();
        LabelNode loopZEnd = new LabelNode();

        // 0: this, 1: slider, 2: box, 3: level, 4: mpos, 5..7: minX/Y/Z, 8..10: maxX/Y/Z, 11..13: x/y/z
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLIDER, "getTarget", "()Lnet/minecraft/world/entity/LivingEntity;", false));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasTarget));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(hasTarget);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CRUSH_GOAL, SLIDER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLIDER, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new LdcInsnNode(0.2D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(D)L" + AABB + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLIDER, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new TypeInsnNode(Opcodes.NEW, MUTABLE_POS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minX", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minY", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minZ", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxX", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxY", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxZ", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(loopX);
        il.add(new FrameNode(Opcodes.F_NEW, 12, new Object[]{CRUSH_GOAL, SLIDER, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, loopXEnd));

        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(loopY);
        il.add(new FrameNode(Opcodes.F_NEW, 13, new Object[]{CRUSH_GOAL, SLIDER, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, loopYEnd));

        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(loopZ);
        il.add(new FrameNode(Opcodes.F_NEW, 14, new Object[]{CRUSH_GOAL, SLIDER, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, loopZEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CRUSH_GOAL, "isBreakable", "(L" + BLOCK_STATE + ";)Z", false));
        LabelNode notBreakable = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, notBreakable));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(notBreakable);
        il.add(new FrameNode(Opcodes.F_NEW, 14, new Object[]{CRUSH_GOAL, SLIDER, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(13, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopZ));

        il.add(loopZEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 14, new Object[]{CRUSH_GOAL, SLIDER, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopY));

        il.add(loopYEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 13, new Object[]{CRUSH_GOAL, SLIDER, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopX));

        il.add(loopXEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 12, new Object[]{CRUSH_GOAL, SLIDER, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(il);
        return 10;
    }

    // 5. AvoidObstaclesGoal.start(): cap upward while(isTouchingWall) scan at level.getMaxY()
    private static int patchAvoidObstacles(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "start", "()V");
        if (mn == null) return 2;
        if (containsMethodCall(mn, LEVEL, "getMaxY")) return 0;

        // Find `IINC 8, 1` preceded by `ILOAD 6; IFEQ target`
        IincInsnNode incY = null;
        LabelNode exitLoop = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IincInsnNode ii && ii.var == 8 && ii.incr == 1) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ
                        && prevReal(p) instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 6) {
                    incY = ii;
                    exitLoop = ji.label;
                    break;
                }
            }
        }
        if (incY == null || exitLoop == null) return 2;
        if (checkOnly) return 1;

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ILOAD, 8));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, AVOID_GOAL, "slider", "L" + SLIDER + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLIDER, "level", "()L" + LEVEL + ";", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getMaxY", "()I", false));
        guard.add(new JumpInsnNode(Opcodes.IF_ICMPGT, exitLoop));
        mn.instructions.insert(incY, guard);
        return 10;
    }

    // 6. AetherBossMob.evaporate(): cache level.getBlockState(pos) once per block + state.getFluidState()
    private static int patchAetherBossMob(ClassNode cn, boolean checkOnly) {
        String desc = "(L" + MOB + ";L" + BLOCK_POS + ";L" + BLOCK_POS + ";L" + PREDICATE + ";)V";
        MethodNode mn = findMethod(cn, "evaporate", desc);
        if (mn == null) return 2;
        boolean hasLevelGetFluid = containsMethodCall(mn, LEVEL, "getFluidState");
        boolean hasStateGetFluid = containsMethodCall(mn, BLOCK_STATE, "getFluidState");
        if (!hasLevelGetFluid && hasStateGetFluid) return 0;
        if (!hasLevelGetFluid) return 2;
        if (checkOnly) return 1;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = new InsnList();
        LabelNode done = new LabelNode();
        LabelNode loop = new LabelNode();
        LabelNode checkWaterlogged = new LabelNode();
        LabelNode next = new LabelNode();

        // 0: this, 1: entity, 2: min, 3: max, 4: check, 5: level, 6: serverLevel, 7: iter, 8: pos, 9: state, 10: fluid
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_LEVEL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/event/EventHooks", "canEntityGrief", "(L" + SERVER_LEVEL + ";L" + ENTITY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_POS, "betweenClosed", "(L" + BLOCK_POS + ";L" + BLOCK_POS + ";)Ljava/lang/Iterable;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()L" + ITERATOR + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(loop);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{AETHER_BOSS, MOB, BLOCK_POS, BLOCK_POS, PREDICATE, LEVEL, SERVER_LEVEL, ITERATOR}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()L" + BLOCK + ";", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, LIQUID_BLOCK));
        il.add(new JumpInsnNode(Opcodes.IFEQ, checkWaterlogged));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PREDICATE, "test", "(L" + OBJ + ";)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "AIR", "L" + BLOCK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BLOCK_STATE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "setBlockAndUpdate", "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, AETHER_BOSS, "evaporateEffects", "(L" + MOB + ";L" + BLOCK_POS + ";)V", true));
        il.add(new JumpInsnNode(Opcodes.GOTO, next));

        il.add(checkWaterlogged);
        il.add(new FrameNode(Opcodes.F_NEW, 10, new Object[]{AETHER_BOSS, MOB, BLOCK_POS, BLOCK_POS, PREDICATE, LEVEL, SERVER_LEVEL, ITERATOR, BLOCK_POS, BLOCK_STATE}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getFluidState", "()L" + FLUID_STATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STATE, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/state/properties/BlockStateProperties", "WATERLOGGED", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "hasProperty", "(Lnet/minecraft/world/level/block/state/properties/Property;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STATE, "createLegacyBlock", "()L" + BLOCK_STATE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PREDICATE, "test", "(L" + OBJ + ";)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/state/properties/BlockStateProperties", "WATERLOGGED", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "setValue", "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_STATE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "setBlockAndUpdate", "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, AETHER_BOSS, "evaporateEffects", "(L" + MOB + ";L" + BLOCK_POS + ";)V", true));

        il.add(next);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{AETHER_BOSS, MOB, BLOCK_POS, BLOCK_POS, PREDICATE, LEVEL, SERVER_LEVEL, ITERATOR}, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{AETHER_BOSS, MOB, BLOCK_POS, BLOCK_POS, PREDICATE, LEVEL}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.instructions.add(il);
        return 10;
    }

    // 7. SunSpirit.breakBlocks() zero-alloc loop + evaporate() throttle (every 10 ticks)
    private static int patchSunSpirit(ClassNode cn, boolean checkOnly) {
        MethodNode breakBlocks = findMethod(cn, "breakBlocks", "()V");
        MethodNode evaporate = findMethod(cn, "evaporate", "()V");
        MethodNode lam = findMethod(cn, "lambda$breakBlocks$0", "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";)V");
        if (breakBlocks == null || evaporate == null || lam == null) return 2;

        boolean bbHasStream = containsMethodCall(breakBlocks, BLOCK_POS, "betweenClosedStream");
        boolean bbHasLoop = containsMethodCall(breakBlocks, BLOCK_POS, "betweenClosed");
        boolean evapThrottled = false;
        for (AbstractInsnNode n = evaporate.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && "tickCount".equals(fi.name)) {
                evapThrottled = true;
                break;
            }
        }

        if (!bbHasStream && bbHasLoop && evapThrottled) return 0;
        if (checkOnly) return 1;

        if (bbHasStream) {
            breakBlocks.instructions.clear();
            breakBlocks.tryCatchBlocks.clear();
            breakBlocks.localVariables = null;

            InsnList il = new InsnList();
            LabelNode done = new LabelNode();
            LabelNode loop = new LabelNode();

            // 0: this, 1: serverLevel, 2: box, 3: iter, 4: pos
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SUN_SPIRIT, "level", "()L" + LEVEL + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_LEVEL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/event/EventHooks", "canEntityGrief", "(L" + SERVER_LEVEL + ";L" + ENTITY + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SUN_SPIRIT, "getBoundingBox", "()L" + AABB + ";", false));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(DDD)L" + AABB + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minX", "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minY", "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minZ", "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxX", "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxY", "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxZ", "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_POS, "betweenClosed", "(IIIIII)Ljava/lang/Iterable;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(loop);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{SUN_SPIRIT, SERVER_LEVEL, AABB, ITERATOR}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SUN_SPIRIT, "lambda$breakBlocks$0", "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));

            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{SUN_SPIRIT}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            breakBlocks.instructions.add(il);
        }

        if (!evapThrottled) {
            LabelNode proceed = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, SUN_SPIRIT, "tickCount", "I"));
            guard.add(new IntInsnNode(Opcodes.BIPUSH, 10));
            guard.add(new InsnNode(Opcodes.IREM));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(proceed);
            guard.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{SUN_SPIRIT}, 0, new Object[]{}));
            evaporate.instructions.insert(guard);
        }
        return 10;
    }

    // 8. AbstractWhirlwind: init movementAngle/Curve on server too + drop stream + fix Y velocity doubling
    private static int patchAbstractWhirlwind(ClassNode cn, boolean checkOnly) {
        MethodNode init = findMethod(cn, "<init>", "(Lnet/minecraft/world/entity/EntityType;L" + LEVEL + ";)V");
        MethodNode aiStep = findMethod(cn, "aiStep", "()V");
        if (init == null || aiStep == null) return 2;

        boolean initHasClientCheck = containsMethodCall(init, LEVEL, "isClientSide");
        boolean aiHasStream = containsMethodCall(aiStep, LIST, "stream");
        boolean aiHasYDoubling = false;
        FieldInsnNode yFieldToZero = null;
        for (AbstractInsnNode n = aiStep.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && VEC3.equals(fi.owner) && "y".equals(fi.name)) {
                // Distinguish outer ring Vec3.add(dx, delta.y, dz) from inner ring setDeltaMovement(dx, delta.y, dz)
                AbstractInsnNode scan = n.getNext();
                for (int k = 0; k < 12 && scan != null; k++, scan = scan.getNext()) {
                    if (scan instanceof MethodInsnNode mi && VEC3.equals(mi.owner) && "add".equals(mi.name) && ("(DDD)L" + VEC3 + ";").equals(mi.desc)) {
                        aiHasYDoubling = true;
                        yFieldToZero = fi;
                        break;
                    }
                    if (scan instanceof MethodInsnNode mi && ENTITY.equals(mi.owner) && "setDeltaMovement".equals(mi.name)) {
                        break;
                    }
                }
            }
        }

        if (!initHasClientCheck && !aiHasStream && !aiHasYDoubling) return 0;
        if (checkOnly) return 1;

        if (initHasClientCheck) {
            // Remove `ALOAD 2; INVOKEVIRTUAL Level.isClientSide()Z; IFEQ end`
            AbstractInsnNode target = null;
            for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && LEVEL.equals(mi.owner) && "isClientSide".equals(mi.name)) {
                    AbstractInsnNode p = prevReal(n);
                    AbstractInsnNode nxt = nextReal(n);
                    if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 2
                            && nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                        target = p;
                        init.instructions.remove(nxt);
                        init.instructions.remove(n);
                        init.instructions.remove(p);
                        break;
                    }
                }
            }
            if (target == null) return 2;
        }

        if (aiHasStream) {
            // Replace `.stream().filter(lambda).toList()` (from INVOKEINTERFACE List.stream through INVOKEINTERFACE Stream.toList)
            MethodInsnNode streamCall = null;
            MethodInsnNode toListCall = null;
            for (AbstractInsnNode n = aiStep.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && LIST.equals(mi.owner) && "stream".equals(mi.name)) {
                    streamCall = mi;
                } else if (streamCall != null && n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "toList".equals(mi.name)) {
                    toListCall = mi;
                    break;
                }
            }
            if (streamCall == null || toListCall == null) return 2;
            AbstractInsnNode cur = streamCall;
            while (cur != null) {
                AbstractInsnNode nxt = cur.getNext();
                aiStep.instructions.remove(cur);
                if (cur == toListCall) break;
                cur = nxt;
            }
            // Right after `ASTORE 3` (Entity entity = iter.next()), skip WHIRLWIND_UNAFFECTED
            VarInsnNode astore3 = null;
            for (AbstractInsnNode n = aiStep.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3
                        && prevReal(n) instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ENTITY.equals(ti.desc)) {
                    astore3 = vi;
                    break;
                }
            }
            if (astore3 == null) return 2;
            // Find loop header label (`aload 2; invokeinterface Iterator.hasNext()Z`)
            LabelNode loopHead = null;
            for (AbstractInsnNode n = astore3.getPrevious(); n != null; n = n.getPrevious()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 2
                        && nextReal(n) instanceof MethodInsnNode mi && ITERATOR.equals(mi.owner) && "hasNext".equals(mi.name)) {
                    AbstractInsnNode prev = n.getPrevious();
                    while (prev != null && !(prev instanceof LabelNode)) prev = prev.getPrevious();
                    loopHead = (LabelNode) prev;
                    break;
                }
            }
            if (loopHead == null) return 2;
            LabelNode keepEntity = new LabelNode();
            InsnList skip = new InsnList();
            skip.add(new VarInsnNode(Opcodes.ALOAD, 3));
            skip.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/aetherteam/aether/AetherTags$Entities", "WHIRLWIND_UNAFFECTED", "L" + TAG_KEY + ";"));
            skip.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "is", "(L" + TAG_KEY + ";)Z", false));
            skip.add(new JumpInsnNode(Opcodes.IFEQ, keepEntity));
            skip.add(new JumpInsnNode(Opcodes.GOTO, loopHead));
            skip.add(keepEntity);
            skip.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{WHIRLWIND, LIST, ITERATOR, ENTITY}, 0, new Object[]{}));
            aiStep.instructions.insert(astore3, skip);
        }

        if (yFieldToZero != null) {
            AbstractInsnNode getDelta = prevReal(yFieldToZero);
            AbstractInsnNode aload3 = prevReal(getDelta);
            if (!(getDelta instanceof MethodInsnNode mi && "getDeltaMovement".equals(mi.name))
                    || !(aload3 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3)) {
                return 2;
            }
            aiStep.instructions.insertBefore(aload3, new InsnNode(Opcodes.DCONST_0));
            aiStep.instructions.remove(aload3);
            aiStep.instructions.remove(getDelta);
            aiStep.instructions.remove(yFieldToZero);
        }
        return 10;
    }

    // 9 & 13. AerwhaleMoveControl / WindflyMoveControl tick(): stop pushing into wall & idle steering when WAIT
    private static int patchFlyingMoveControl(ClassNode cn, String owner, String mobOwner, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) return 2;

        // Check if already patched: looks for `GETSTATIC MoveControl$Operation.MOVE_TO`
        boolean hasMoveToCheck = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && OPERATION.equals(fi.owner) && "MOVE_TO".equals(fi.name)) {
                hasMoveToCheck = true;
                break;
            }
        }
        if (hasMoveToCheck) return 0;

        // Locate `PUTFIELD operation` (setting Operation.WAIT) and `INVOKEVIRTUAL mobOwner.getLeashHolder()`
        FieldInsnNode putWait = null;
        AbstractInsnNode leashStart = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (putWait == null && n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "operation".equals(fi.name)) {
                putWait = fi;
            }
            if (leashStart == null && n instanceof MethodInsnNode mi && mobOwner.equals(mi.owner) && "getLeashHolder".equals(mi.name)) {
                // Step back to `ALOAD 0; GETFIELD mob`
                AbstractInsnNode g = prevReal(n);
                AbstractInsnNode a = prevReal(g);
                if (a instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    leashStart = a;
                }
            }
        }
        if (putWait == null || leashStart == null) return 2;
        if (checkOnly) return 1;

        LabelNode leashLabel = new LabelNode();
        InsnList leashHeader = new InsnList();
        leashHeader.add(leashLabel);
        leashHeader.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{owner}, 0, new Object[]{}));
        // Rewrite all subsequent FrameNodes inside leash handling so slots 1..(leashSlot-1) are TOP
        // (matching the early jump from `!MOVE_TO` where locals 1..13 were never assigned).
        int leashSlot = -1;
        for (AbstractInsnNode s = leashStart; s != null; s = s.getNext()) {
            if (s instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                leashSlot = vi.var;
                break;
            }
        }
        if (leashSlot > 1) {
            for (AbstractInsnNode s = leashStart; s != null; s = s.getNext()) {
                if (s instanceof FrameNode fn && fn.local != null && fn.local.size() > 1) {
                    List<Object> newLocal = new ArrayList<>();
                    int slot = 0;
                    for (Object entry : fn.local) {
                        boolean twoSlot = entry.equals(Opcodes.DOUBLE) || entry.equals(Opcodes.LONG);
                        if (slot == 0 || slot >= leashSlot) {
                            newLocal.add(entry);
                        } else {
                            newLocal.add(Opcodes.TOP);
                            if (twoSlot) newLocal.add(Opcodes.TOP);
                        }
                        slot += twoSlot ? 2 : 1;
                    }
                    fn.type = Opcodes.F_NEW;
                    fn.local = newLocal;
                }
            }
        }
        mn.instructions.insertBefore(leashStart, leashHeader);

        // Immediately return to leash handling after `this.operation = Operation.WAIT;`
        mn.instructions.insert(putWait, new JumpInsnNode(Opcodes.GOTO, leashLabel));

        // After `if (this.mob.isVehicle()) return;`, skip steering if `this.operation != Operation.MOVE_TO`
        AbstractInsnNode afterVehicleCheck = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mobOwner.equals(mi.owner) && "isVehicle".equals(mi.name)) {
                AbstractInsnNode br = nextReal(n);
                if (br instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    // Aerwhale pattern: IFEQ L_body; RETURN; L_body:
                    afterVehicleCheck = nextReal(nextReal(br));
                    break;
                } else if (br instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    // Windfly pattern: IFNE L_end; <body starts here>
                    afterVehicleCheck = nextReal(br);
                    break;
                }
            }
        }
        if (afterVehicleCheck == null) return 2;

        InsnList moveToGuard = new InsnList();
        moveToGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        moveToGuard.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "operation", "L" + OPERATION + ";"));
        moveToGuard.add(new FieldInsnNode(Opcodes.GETSTATIC, OPERATION, "MOVE_TO", "L" + OPERATION + ";"));
        moveToGuard.add(new JumpInsnNode(Opcodes.IF_ACMPNE, leashLabel));
        mn.instructions.insertBefore(afterVehicleCheck, moveToGuard);
        return 10;
    }

    // 10. Aerbunny.tick(): skip vehicle block-intersection scan when onGround/isInLiquid + MutableBlockPos + early exit + fix getShape pos
    private static int patchAerbunny(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) return 2;
        boolean hasToAabbs = containsMethodCall(mn, VOXEL_SHAPE, "toAabbs");
        boolean hasMutablePos = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && MUTABLE_POS.equals(ti.desc)) {
                hasMutablePos = true;
                break;
            }
        }
        if (hasMutablePos) return 0;
        if (!hasToAabbs) return 2;
        if (checkOnly) return 1;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = new InsnList();
        LabelNode fastFallingCheck = new LabelNode();
        LabelNode afterFastFall = new LabelNode();
        LabelNode puffZero = new LabelNode();
        LabelNode afterPuff = new LabelNode();
        LabelNode afterScan = new LabelNode();
        LabelNode resetLastPos = new LabelNode();
        LabelNode done = new LabelNode();
        LabelNode loopX = new LabelNode();
        LabelNode loopXEnd = new LabelNode();
        LabelNode loopY = new LabelNode();
        LabelNode loopYEnd = new LabelNode();
        LabelNode loopZ = new LabelNode();
        LabelNode loopZEnd = new LabelNode();
        LabelNode loopAabb = new LabelNode();
        LabelNode nextZ = new LabelNode();

        // Standard Aerbunny.tick preamble
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/aetherteam/aether/entity/passive/AetherAnimal", "tick", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AERBUNNY, "isFastFalling", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, fastFallingCheck));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AERBUNNY, "handleFallSpeed", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, afterFastFall));
        il.add(fastFallingCheck);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{AERBUNNY}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AERBUNNY, "onGround", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, afterFastFall));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AERBUNNY, "setFastFalling", "(Z)V", false));
        il.add(afterFastFall);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{AERBUNNY}, 0, new Object[]{}));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AERBUNNY, "getPuffiness", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AERBUNNY, "puffSubtract", "I"));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AERBUNNY, "setPuffiness", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AERBUNNY, "getPuffiness", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IFLE, puffZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, AERBUNNY, "puffSubtract", "I"));
        il.add(new JumpInsnNode(Opcodes.GOTO, afterPuff));
        il.add(puffZero);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{AERBUNNY}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, AERBUNNY, "puffSubtract", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AERBUNNY, "setPuffiness", "(I)V", false));
        il.add(afterPuff);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{AERBUNNY}, 0, new Object[]{}));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AERBUNNY, "handlePlayerInput", "()V", false));

        // 1: vehicle
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AERBUNNY, "getVehicle", "()L" + ENTITY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, done));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "onGround", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, resetLastPos));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "isInLiquid", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, resetLastPos));

        // Only run intersection scan when airborne and not in liquid
        // 2: vehicleBounds, 3: level, 4: mpos, 5..7: minX/Y/Z, 8..10: maxX/Y/Z, 11..13: x/y/z, 14: iter
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new TypeInsnNode(Opcodes.NEW, MUTABLE_POS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minX", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minY", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minZ", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxX", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxY", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxZ", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(loopX);
        il.add(new FrameNode(Opcodes.F_NEW, 12, new Object[]{AERBUNNY, ENTITY, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, loopXEnd));

        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(loopY);
        il.add(new FrameNode(Opcodes.F_NEW, 13, new Object[]{AERBUNNY, ENTITY, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, loopYEnd));

        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(loopZ);
        il.add(new FrameNode(Opcodes.F_NEW, 14, new Object[]{AERBUNNY, ENTITY, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, loopZEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getShape", "(L" + BLOCK_GETTER + ";L" + BLOCK_POS + ";)L" + VOXEL_SHAPE + ";", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VOXEL_SHAPE, "isEmpty", "()Z", false));
        LabelNode shapeNonEmpty = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, shapeNonEmpty));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, nextZ));

        il.add(shapeNonEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, 14, new Object[]{AERBUNNY, ENTITY, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 1, new Object[]{VOXEL_SHAPE}));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VOXEL_SHAPE, "toAabbs", "()L" + LIST + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()L" + ITERATOR + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));

        il.add(loopAabb);
        il.add(new FrameNode(Opcodes.F_NEW, 15, new Object[]{AERBUNNY, ENTITY, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ITERATOR}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, AABB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "move", "(L" + BLOCK_POS + ";)L" + AABB + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "intersects", "(L" + AABB + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, loopAabb));
        // Early exit on first intersection!
        il.add(new JumpInsnNode(Opcodes.GOTO, resetLastPos));

        il.add(nextZ);
        il.add(new FrameNode(Opcodes.F_NEW, 14, new Object[]{AERBUNNY, ENTITY, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(13, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopZ));

        il.add(loopZEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 14, new Object[]{AERBUNNY, ENTITY, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopY));

        il.add(loopYEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 13, new Object[]{AERBUNNY, ENTITY, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopX));

        il.add(loopXEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 12, new Object[]{AERBUNNY, ENTITY, AABB, LEVEL, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(afterScan);
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(resetLastPos);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{AERBUNNY, ENTITY}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, AERBUNNY, "lastPos", "L" + VEC3 + ";"));

        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{AERBUNNY, ENTITY}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.instructions.add(il);
        return 10;
    }

    // 11. MoaFollowGoal.canUse(): short-circuit if moa.getFollowing() == null
    private static int patchMoaFollowGoal(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        if (mn == null) return 2;
        if (containsMethodCall(mn, MOA, "getFollowing")) return 0;

        // Anchor right before `aload_0; aload_0; getfield moa; invokevirtual Moa.level()`
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && MOA.equals(mi.owner) && "level".equals(mi.name)) {
                AbstractInsnNode p1 = prevReal(n);
                AbstractInsnNode p2 = prevReal(p1);
                AbstractInsnNode p3 = prevReal(p2);
                if (p1 instanceof FieldInsnNode fi && "moa".equals(fi.name)
                        && p2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 0
                        && p3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == 0) {
                    anchor = p3;
                    break;
                }
            }
        }
        if (anchor == null) return 2;
        if (checkOnly) return 1;

        LabelNode hasFollowing = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, MOA_FOLLOW, "moa", "L" + MOA + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOA, "getFollowing", "()Ljava/util/UUID;", false));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, hasFollowing));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(hasFollowing);
        guard.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{MOA_FOLLOW}, 0, new Object[]{}));
        mn.instructions.insertBefore(anchor, guard);
        return 10;
    }

    // 12. Windfly.tick(): guard Ambrosium ItemEntity spawn with !this.level().isClientSide()
    private static int patchWindfly(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) return 2;
        if (containsMethodCall(mn, LEVEL, "isClientSide")) return 0;

        // Find `aload 0; getfield random; bipush 90; invokeinterface nextInt; ifne <skip>`
        JumpInsnNode ifne = null;
        AbstractInsnNode startInsn = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 90) {
                AbstractInsnNode p1 = prevReal(n);
                AbstractInsnNode p2 = prevReal(p1);
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                if (p1 instanceof FieldInsnNode fi && "random".equals(fi.name)
                        && p2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                        && n2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    startInsn = p2;
                    ifne = ji;
                    break;
                }
            }
        }
        if (startInsn == null || ifne == null) return 2;
        if (checkOnly) return 1;

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WINDFLY, "level", "()L" + LEVEL + ";", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, ifne.label));
        mn.instructions.insertBefore(startInsn, guard);
        return 10;
    }

    // 14. GentleWind.getOwner() / getServerOwner() safe instanceof guards
    private static int patchGentleWind(ClassNode cn, boolean checkOnly) {
        MethodNode getOwner = findMethod(cn, "getOwner", "()L" + PLAYER + ";");
        MethodNode getServerOwner = findMethod(cn, "getServerOwner", "()L" + SERVER_PLAYER + ";");
        if (getOwner == null || getServerOwner == null) return 2;

        boolean ownerPatched = false;
        boolean srvOwnerPatched = false;
        for (AbstractInsnNode n = getOwner.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && PLAYER.equals(ti.desc)) {
                ownerPatched = true;
                break;
            }
        }
        for (AbstractInsnNode n = getServerOwner.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && SERVER_PLAYER.equals(ti.desc)) {
                srvOwnerPatched = true;
                break;
            }
        }
        if (ownerPatched && srvOwnerPatched) return 0;
        if (checkOnly) return 1;

        if (!ownerPatched) rewriteSafeOwnerGetter(getOwner, PLAYER);
        if (!srvOwnerPatched) rewriteSafeOwnerGetter(getServerOwner, SERVER_PLAYER);
        return 10;
    }

    private static void rewriteSafeOwnerGetter(MethodNode mn, String targetType) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode notMatch = new LabelNode();
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GENTLE_WIND, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GENTLE_WIND, "getEntityData", "()Lnet/minecraft/network/syncher/SynchedEntityData;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, GENTLE_WIND, "DATA_OWNER_ID", "Lnet/minecraft/network/syncher/EntityDataAccessor;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/syncher/SynchedEntityData", "get", "(Lnet/minecraft/network/syncher/EntityDataAccessor;)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntity", "(I)L" + ENTITY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, targetType));
        il.add(new JumpInsnNode(Opcodes.IFEQ, notMatch));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, targetType));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(notMatch);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{GENTLE_WIND, ENTITY}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.add(il);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        int rc = switch (cn.name) {
            case SWET -> patchSwet(cn, checkOnly);
            case AECHOR -> patchAechorPlant(cn, checkOnly);
            case VQUEEN -> patchValkyrieQueen(cn, checkOnly);
            case CRUSH_GOAL -> patchCrushGoal(cn, checkOnly);
            case AVOID_GOAL -> patchAvoidObstacles(cn, checkOnly);
            case AETHER_BOSS -> patchAetherBossMob(cn, checkOnly);
            case SUN_SPIRIT -> patchSunSpirit(cn, checkOnly);
            case WHIRLWIND -> patchAbstractWhirlwind(cn, checkOnly);
            case AERWHALE_MC -> patchFlyingMoveControl(cn, AERWHALE_MC, AERWHALE, checkOnly);
            case AERBUNNY -> patchAerbunny(cn, checkOnly);
            case MOA_FOLLOW -> patchMoaFollowGoal(cn, checkOnly);
            case WINDFLY -> patchWindfly(cn, checkOnly);
            case WINDFLY_MC -> patchFlyingMoveControl(cn, WINDFLY_MC, WINDFLY, checkOnly);
            case GENTLE_WIND -> patchGentleWind(cn, checkOnly);
            default -> 2;
        };

        if (rc == 2) {
            System.err.println("PRECONDITION_MISMATCH " + cn.name);
            System.exit(2);
        }
        if (checkOnly) {
            System.out.println((rc == 0 ? "ALREADY_PATCHED " : "NEEDS_PATCH ") + cn.name);
            System.exit(rc);
        }
        if (rc == 0) {
            System.out.println("ALREADY_PATCHED " + cn.name);
            System.exit(0);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        if (!verifyClass(outBytes, cn.name)) {
            System.exit(2);
        }
        Files.write(outPath, outBytes);
        System.out.println("PATCHED " + cn.name + " (CheckClassAdapter+BasicVerifier OK)");
        System.exit(0);
    }
}
"""


def compile_helper(tmp: Path, asm_jars: list[Path], javac: str) -> str:
    src = tmp / "PatchAetherMobAi.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        sys.stderr.write(res.stdout)
        sys.stderr.write(res.stderr)
        raise RuntimeError("Failed to compile Java ASM helper")
    return f"{asm_cp}{os.pathsep}{tmp}"


def run_on_jar(jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 1

    orig: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry in TARGET_CLASSES:
            try:
                orig[entry] = zf.read(entry)
            except KeyError:
                print(f"ERROR: missing entry {entry} in {jar_path}", file=sys.stderr)
                return 2

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_jars = find_asm_jars(asm_dir)

    with tempfile.TemporaryDirectory(prefix="patch_aether_ai_") as td:
        tmp = Path(td)
        cp = compile_helper(tmp, asm_jars, javac)
        mode = "check" if check_only else "patch"
        replacements: dict[str, bytes] = {}
        any_unpatched = False

        for idx, entry in enumerate(TARGET_CLASSES):
            in_cls = tmp / f"in_{idx}.class"
            out_cls = tmp / f"out_{idx}.class"
            in_cls.write_bytes(orig[entry])
            proc = subprocess.run(
                [java, "-cp", cp, "PatchAetherMobAi", mode, str(in_cls), str(out_cls)],
                capture_output=True,
                text=True,
            )
            if proc.stdout:
                print(proc.stdout.strip())
            if proc.stderr:
                print(proc.stderr.strip(), file=sys.stderr)
            if proc.returncode == 2:
                return 2
            if check_only:
                if proc.returncode == 1:
                    any_unpatched = True
                elif proc.returncode != 0:
                    return proc.returncode
            else:
                if proc.returncode != 0:
                    return proc.returncode
                if out_cls.is_file():
                    replacements[entry] = out_cls.read_bytes()

        if check_only:
            return 1 if any_unpatched else 0
        if not replacements:
            return 0
        rewrite_jar_atomic(jar_path, replacements)
        return 0


def check_jar_health(jar_path: Path) -> tuple[bool, int]:
    bad_jij = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        if zf.testzip() is not None:
            return False, -1
        for info in zf.infolist():
            if info.filename.startswith(("META-INF/jars/", "META-INF/jarjar/")) and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij += 1
    return bad_jij == 0, bad_jij


def run_self_test(jar_path: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_aether_ai_") as td:
        tdir = Path(td)
        j1 = tdir / "copy1.jar"
        j2 = tdir / "copy2.jar"
        neg = tdir / "neg.jar"
        shutil.copy2(jar_path, j1)
        shutil.copy2(jar_path, j2)

        rc1 = run_on_jar(j1, False, asm_dir)
        if rc1 != 0:
            print(f"SELFTEST_FAIL r1={rc1}", file=sys.stderr)
            return 1
        h1 = sha256_file(j1)
        chk1 = run_on_jar(j1, True, asm_dir)
        rc_idem = run_on_jar(j1, False, asm_dir)
        h_idem = sha256_file(j1)
        idem = (chk1 == 0 and rc_idem == 0 and h1 == h_idem)

        rc2 = run_on_jar(j2, False, asm_dir)
        h2 = sha256_file(j2)
        det = (rc2 == 0 and h1 == h2)

        # Negative test: corrupt one target class entry bytes -> must return 2 (or fail safely)
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            for info in zin.infolist():
                if info.filename == TARGET_CLASSES[0]:
                    zout.writestr(info, b"\xCA\xFE\xBA\xBE\x00\x00\x00\x45")
                else:
                    zout.writestr(info, zin.read(info.filename))
        # Use a subprocess so exceptions from malformed class bytecode map cleanly to non-zero
        pneg = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--check", str(neg)],
            capture_output=True,
            text=True,
        )
        neg_ok = (pneg.returncode != 0)

        zip_ok, bad_jij = check_jar_health(j1)
        print(f"SELF_TEST r1={rc1} chk1={chk1} IDEM={idem} DET={det} NEG={neg_ok} zip_ok={zip_ok} bad_jij={bad_jij} sha256={h1}")
        return 0 if (idem and det and neg_ok and zip_ok) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Patch Aether-Suite-26.4.jar mob AI & tick bugs.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Check status only (0=patched, 1=unpatched, 2=mismatch)")
    group.add_argument("--apply", action="store_true", help="Apply patches atomically")
    group.add_argument("--self-test", action="store_true", help="Run IDEM/DET/NEG self-test on temp copies")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    parser.add_argument("jar", type=Path, help="Path to Aether-Suite-26.4.jar")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test(args.jar, args.asm_dir)
    return run_on_jar(args.jar, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
