#!/usr/bin/env python3
"""Idempotent OW2 ASM 9.x patcher for Naturalist AI & tick-scan performance (MC 26.4).

Targets: `naturalist-neoforge-26.4-2.0.7.jar`
Fixes:
1. `Snail` + `CropBlockMixin`:
   - `CropBlockMixin.naturalist$onRandomTick` runs on every `CropBlock.randomTick` server-wide,
     executing `ServerLevel.getEntitiesOfClass(Snail.class, new AABB(pos).inflate(2.0))` before
     even checking `random.nextBoolean()`.
   - Adds `public static volatile long oalgo$lastServerTick` (init `-1000L`) on `Snail`, updated
     in `Snail.aiStep()` when server-side.
   - Checks `random.nextBoolean()` first (2x cut even with Snails present) and fast-returns when
     no Snail ticked in the last 40 game ticks (~100% elimination across Snail-free farms).
2. `Vulture$VultureSearchForFoodGoal`:
   - Previously executed `getEntitiesOfClass(ItemEntity.class, ...)` in `canUse()`, again in
     `start()`, and on every single `tick()`, plus `navigation.moveTo(...)` every tick.
   - Adds `oalgo$targetItem` cache + `oalgo$repathCooldown` + `(tickCount + getId()) & 7` idle
     poll throttle; removes duplicate `start()`/`tick()` scans and repaths every 10 ticks or
     when `navigation.isDone()`.
3. `Ant.findNearbyFood()`:
   - Replaces `.stream().min(Comparator.comparingDouble(this::distanceToSqr)).orElse(null)` with
     a zero-allocation loop.
4. `BeachedMob.findNearestWaterDirection(Mob)`:
   - Replaces `BlockPos.betweenClosed(-16, -8, -16, 16, 1, 16)` (10,890 `getFluidState` calls
     even in unloaded chunks + `BlockPos.immutable()` allocations) with a single
     `MutableBlockPos` nested `(x, z, y)` scan guarded by `Level.hasChunk(x >> 4, z >> 4)` and
     exact `distSqr >= bestDistSqr` early skipping (100% identical nearest water block).
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\naturalist-neoforge-26.4-2.0.7.jar")
DEFAULT_ASM_DIR = Path(r"C:\oalgocraft\_build\gpucraft-test-server\libraries\org\ow2\asm")

CLASS_KEYS = {
    "snail": "com/crispytwig/naturalist/world/entity/animal/snail/Snail.class",
    "crop": "com/crispytwig/naturalist/mixin/CropBlockMixin.class",
    "vulture": "com/crispytwig/naturalist/world/entity/animal/vulture/Vulture$VultureSearchForFoodGoal.class",
    "ant": "com/crispytwig/naturalist/world/entity/animal/ant/Ant.class",
    "beached": "com/crispytwig/naturalist/world/entity/BeachedMob.class",
}

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchNaturalistAiPerf {
    static final String SNAIL = "com/crispytwig/naturalist/world/entity/animal/snail/Snail";
    static final String CROP = "com/crispytwig/naturalist/mixin/CropBlockMixin";
    static final String VULTURE = "com/crispytwig/naturalist/world/entity/animal/vulture/Vulture";
    static final String VGOAL = "com/crispytwig/naturalist/world/entity/animal/vulture/Vulture$VultureSearchForFoodGoal";
    static final String ANT = "com/crispytwig/naturalist/world/entity/animal/ant/Ant";
    static final String BEACHED = "com/crispytwig/naturalist/world/entity/BeachedMob";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String MOB = "net/minecraft/world/entity/Mob";
    static final String ITEM_ENTITY = "net/minecraft/world/entity/item/ItemEntity";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String MUTABLE_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String RANDOM = "net/minecraft/util/RandomSource";
    static final String CI = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";
    static final String INGREDIENT = "net/minecraft/world/item/crafting/Ingredient";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String NAV = "net/minecraft/world/entity/ai/navigation/PathNavigation";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String FLUID_STATE = "net/minecraft/world/level/material/FluidState";
    static final String FLUID_TAGS = "net/minecraft/tags/FluidTags";
    static final String TAG_KEY = "net/minecraft/tags/TagKey";
    static final String LIST = "java/util/List";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String TICK_FIELD = "oalgo$lastServerTick";

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static boolean containsField(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && owner.equals(f.owner) && name.equals(f.name)) return true;
        }
        return false;
    }

    static boolean patchSnail(ClassNode cn) {
        MethodNode aiStep = findMethod(cn, "aiStep", "()V");
        if (aiStep == null) throw new IllegalStateException("Missing Snail.aiStep");
        if (hasField(cn, TICK_FIELD, "J") && containsField(aiStep, SNAIL, TICK_FIELD)) return false;

        if (!hasField(cn, TICK_FIELD, "J")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                TICK_FIELD, "J", null, -1000L));
        }
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new LdcInsnNode(-1000L));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, SNAIL, TICK_FIELD, "J"));
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            boolean found = false;
            for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTSTATIC && SNAIL.equals(f.owner) && TICK_FIELD.equals(f.name)) {
                    found = true; break;
                }
            }
            if (!found) {
                InsnList pre = new InsnList();
                pre.add(new LdcInsnNode(-1000L));
                pre.add(new FieldInsnNode(Opcodes.PUTSTATIC, SNAIL, TICK_FIELD, "J"));
                clinit.instructions.insert(pre);
            }
        }
        InsnList pre = new InsnList();
        LabelNode lCont = new LabelNode();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SNAIL, "level", "()L" + LEVEL + ";", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SNAIL, "level", "()L" + LEVEL + ";", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
        pre.add(new FieldInsnNode(Opcodes.PUTSTATIC, SNAIL, TICK_FIELD, "J"));
        pre.add(lCont);
        pre.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{SNAIL}, 0, new Object[]{}));
        aiStep.instructions.insert(pre);
        return true;
    }

    static boolean patchCrop(ClassNode cn) {
        String desc = "(Lnet/minecraft/world/level/block/state/BlockState;L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";L" + RANDOM + ";L" + CI + ";)V";
        MethodNode mn = findMethod(cn, "naturalist$onRandomTick", desc);
        if (mn == null) throw new IllegalStateException("Missing CropBlockMixin.naturalist$onRandomTick");
        if (containsField(mn, SNAIL, TICK_FIELD)) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lScan = new LabelNode();
        // 1) if (!random.nextBoolean()) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RANDOM, "nextBoolean", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        // 2) long now = level.getGameTime(); long last = Snail.oalgo$lastServerTick; if (now < last || now - last > 40L) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getGameTime", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 6));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SNAIL, TICK_FIELD, "J"));
        il.add(new VarInsnNode(Opcodes.LSTORE, 8));
        il.add(new VarInsnNode(Opcodes.LLOAD, 6));
        il.add(new VarInsnNode(Opcodes.LLOAD, 8));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        il.add(new VarInsnNode(Opcodes.LLOAD, 6));
        il.add(new VarInsnNode(Opcodes.LLOAD, 8));
        il.add(new InsnNode(Opcodes.LSUB));
        il.add(new LdcInsnNode(40L));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLE, lScan));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            CROP, "net/minecraft/world/level/block/state/BlockState", SERVER_LEVEL, BLOCK_POS, RANDOM, CI}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        // 3) if (!level.getEntitiesOfClass(Snail.class, new AABB(pos).inflate(2.0)).isEmpty()) ci.cancel();
        il.add(lScan);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            CROP, "net/minecraft/world/level/block/state/BlockState", SERVER_LEVEL, BLOCK_POS, RANDOM, CI}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode(Type.getObjectType(SNAIL)));
        il.add(new TypeInsnNode(Opcodes.NEW, AABB));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AABB, "<init>", "(L" + BLOCK_POS + ";)V", false));
        il.add(new LdcInsnNode(2.0d));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(D)L" + AABB + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getEntitiesOfClass", "(Ljava/lang/Class;L" + AABB + ";)L" + LIST + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        LabelNode lEnd = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CI, "cancel", "()V", false));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            CROP, "net/minecraft/world/level/block/state/BlockState", SERVER_LEVEL, BLOCK_POS, RANDOM, CI}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    static boolean patchVulture(ClassNode cn) {
        if (hasField(cn, "oalgo$targetItem", "L" + ITEM_ENTITY + ";")) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$targetItem", "L" + ITEM_ENTITY + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$repathCooldown", "I", null, null));

        // Ensure lambda$canUse$0 exists and check its descriptor
        MethodNode canUse = findMethod(cn, "canUse", "()Z");
        MethodNode start = findMethod(cn, "start", "()V");
        MethodNode tick = findMethod(cn, "tick", "()V");
        if (canUse == null || start == null || tick == null) throw new IllegalStateException("Missing VultureSearchForFoodGoal methods");

        // Grab existing InvokeDynamic from canUse to preserve exact predicate bootstrap
        InvokeDynamicInsnNode predIndy = null;
        for (AbstractInsnNode n = canUse.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy) {
                predIndy = (InvokeDynamicInsnNode) indy.clone(new java.util.HashMap<>());
                break;
            }
        }
        if (predIndy == null) throw new IllegalStateException("Missing predicate InvokeDynamic in VultureSearchForFoodGoal.canUse");

        // Rebuild canUse():
        //   if (Vulture.FOOD_ITEMS.test(mob.getMainHandItem())) return false;
        //   if (((mob.tickCount + mob.getId()) & 7) != 0) return false;
        //   List<ItemEntity> list = mob.level().getEntitiesOfClass(ItemEntity.class, mob.getBoundingBox().inflate(h, v, h), pred);
        //   if (list.isEmpty()) { targetItem = null; return false; }
        //   targetItem = list.getFirst();
        //   return true;
        canUse.instructions.clear();
        canUse.tryCatchBlocks.clear();
        canUse.localVariables = null;
        InsnList cu = canUse.instructions;
        LabelNode lFalse = new LabelNode();
        LabelNode lNotEmpty = new LabelNode();
        cu.add(new FieldInsnNode(Opcodes.GETSTATIC, VULTURE, "FOOD_ITEMS", "L" + INGREDIENT + ";"));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "mob", "L" + VULTURE + ";"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VULTURE, "getMainHandItem", "()L" + ITEM_STACK + ";", false));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INGREDIENT, "test", "(L" + ITEM_STACK + ";)Z", false));
        cu.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "mob", "L" + VULTURE + ";"));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, VULTURE, "tickCount", "I"));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "mob", "L" + VULTURE + ";"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VULTURE, "getId", "()I", false));
        cu.add(new InsnNode(Opcodes.IADD));
        cu.add(new IntInsnNode(Opcodes.BIPUSH, 7));
        cu.add(new InsnNode(Opcodes.IAND));
        cu.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "mob", "L" + VULTURE + ";"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VULTURE, "level", "()L" + LEVEL + ";", false));
        cu.add(new LdcInsnNode(Type.getObjectType(ITEM_ENTITY)));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "mob", "L" + VULTURE + ";"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VULTURE, "getBoundingBox", "()L" + AABB + ";", false));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "horizontalSearchRange", "D"));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "verticalSearchRange", "D"));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "horizontalSearchRange", "D"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(DDD)L" + AABB + ";", false));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(predIndy);
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntitiesOfClass", "(Ljava/lang/Class;L" + AABB + ";Ljava/util/function/Predicate;)L" + LIST + ";", false));
        cu.add(new VarInsnNode(Opcodes.ASTORE, 1));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cu.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        cu.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new InsnNode(Opcodes.ACONST_NULL));
        cu.add(new FieldInsnNode(Opcodes.PUTFIELD, VGOAL, "oalgo$targetItem", "L" + ITEM_ENTITY + ";"));
        cu.add(lFalse);
        cu.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{VGOAL}, 0, new Object[]{}));
        cu.add(new InsnNode(Opcodes.ICONST_0));
        cu.add(new InsnNode(Opcodes.IRETURN));
        cu.add(lNotEmpty);
        cu.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{VGOAL, LIST}, 0, new Object[]{}));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cu.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "getFirst", "()Ljava/lang/Object;", true));
        cu.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_ENTITY));
        cu.add(new FieldInsnNode(Opcodes.PUTFIELD, VGOAL, "oalgo$targetItem", "L" + ITEM_ENTITY + ";"));
        cu.add(new InsnNode(Opcodes.ICONST_1));
        cu.add(new InsnNode(Opcodes.IRETURN));

        // Rebuild start(): reuse oalgo$targetItem, zero duplicate scan
        start.instructions.clear();
        start.tryCatchBlocks.clear();
        start.localVariables = null;
        LabelNode sEnd = new LabelNode();
        InsnList st = start.instructions;
        st.add(new VarInsnNode(Opcodes.ALOAD, 0));
        st.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "oalgo$targetItem", "L" + ITEM_ENTITY + ";"));
        st.add(new VarInsnNode(Opcodes.ASTORE, 1));
        st.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.add(new JumpInsnNode(Opcodes.IFNULL, sEnd));
        st.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_ENTITY, "isAlive", "()Z", false));
        st.add(new JumpInsnNode(Opcodes.IFEQ, sEnd));
        st.add(new VarInsnNode(Opcodes.ALOAD, 0));
        st.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "mob", "L" + VULTURE + ";"));
        st.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VULTURE, "getNavigation", "()L" + NAV + ";", false));
        st.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.add(new VarInsnNode(Opcodes.ALOAD, 0));
        st.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "speedModifier", "D"));
        st.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NAV, "moveTo", "(L" + ENTITY + ";D)Z", false));
        st.add(new InsnNode(Opcodes.POP));
        st.add(new VarInsnNode(Opcodes.ALOAD, 0));
        st.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        st.add(new FieldInsnNode(Opcodes.PUTFIELD, VGOAL, "oalgo$repathCooldown", "I"));
        st.add(sEnd);
        st.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{VGOAL, ITEM_ENTITY}, 0, new Object[]{}));
        st.add(new InsnNode(Opcodes.RETURN));

        // Rebuild tick(): zero getEntitiesOfClass, repath every 10 ticks or when done
        tick.instructions.clear();
        tick.tryCatchBlocks.clear();
        tick.localVariables = null;
        LabelNode tRet = new LabelNode();
        LabelNode tMove = new LabelNode();
        LabelNode tCheckDone = new LabelNode();
        InsnList tk = tick.instructions;
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "oalgo$targetItem", "L" + ITEM_ENTITY + ";"));
        tk.add(new VarInsnNode(Opcodes.ASTORE, 1));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new JumpInsnNode(Opcodes.IFNULL, tRet));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_ENTITY, "isAlive", "()Z", false));
        tk.add(new JumpInsnNode(Opcodes.IFEQ, tRet));
        tk.add(new FieldInsnNode(Opcodes.GETSTATIC, VULTURE, "FOOD_ITEMS", "L" + INGREDIENT + ";"));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "mob", "L" + VULTURE + ";"));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VULTURE, "getMainHandItem", "()L" + ITEM_STACK + ";", false));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INGREDIENT, "test", "(L" + ITEM_STACK + ";)Z", false));
        tk.add(new JumpInsnNode(Opcodes.IFNE, tRet));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new InsnNode(Opcodes.DUP));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "oalgo$repathCooldown", "I"));
        tk.add(new InsnNode(Opcodes.ICONST_1));
        tk.add(new InsnNode(Opcodes.ISUB));
        tk.add(new InsnNode(Opcodes.DUP_X1));
        tk.add(new FieldInsnNode(Opcodes.PUTFIELD, VGOAL, "oalgo$repathCooldown", "I"));
        tk.add(new JumpInsnNode(Opcodes.IFLE, tMove));
        tk.add(tCheckDone);
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "mob", "L" + VULTURE + ";"));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VULTURE, "getNavigation", "()L" + NAV + ";", false));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NAV, "isDone", "()Z", false));
        tk.add(new JumpInsnNode(Opcodes.IFEQ, tRet));
        tk.add(tMove);
        tk.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{VGOAL, ITEM_ENTITY}, 0, new Object[]{}));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        tk.add(new FieldInsnNode(Opcodes.PUTFIELD, VGOAL, "oalgo$repathCooldown", "I"));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "mob", "L" + VULTURE + ";"));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VULTURE, "getNavigation", "()L" + NAV + ";", false));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, VGOAL, "speedModifier", "D"));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NAV, "moveTo", "(L" + ENTITY + ";D)Z", false));
        tk.add(new InsnNode(Opcodes.POP));
        tk.add(tRet);
        tk.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{VGOAL, ITEM_ENTITY}, 0, new Object[]{}));
        tk.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    static boolean patchAnt(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findNearbyFood", "()L" + ITEM_ENTITY + ";");
        if (mn == null) throw new IllegalStateException("Missing Ant.findNearbyFood");
        boolean hasStream = false;
        InvokeDynamicInsnNode predIndy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "stream".equals(m.name)) hasStream = true;
            if (predIndy == null && n instanceof InvokeDynamicInsnNode indy && indy.desc.endsWith("Ljava/util/function/Predicate;")) {
                predIndy = (InvokeDynamicInsnNode) indy.clone(new java.util.HashMap<>());
            }
        }
        if (!hasStream) return false;
        if (predIndy == null) throw new IllegalStateException("Missing predicate in Ant.findNearbyFood");

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANT, "level", "()L" + LEVEL + ";", false));
        il.add(new LdcInsnNode(Type.getObjectType(ITEM_ENTITY)));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANT, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new LdcInsnNode(8.0d));
        il.add(new LdcInsnNode(4.0d));
        il.add(new LdcInsnNode(8.0d));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(DDD)L" + AABB + ";", false));
        il.add(predIndy);
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntitiesOfClass", "(Ljava/lang/Class;L" + AABB + ";Ljava/util/function/Predicate;)L" + LIST + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // best
        il.add(new LdcInsnNode(Double.MAX_VALUE));
        il.add(new VarInsnNode(Opcodes.DSTORE, 3)); // bestDist
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // i
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6)); // size
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lNext = new LabelNode();
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{ANT, LIST, ITEM_ENTITY, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_ENTITY));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7)); // item
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANT, "distanceToSqr", "(L" + ENTITY + ";)D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 8)); // d
        il.add(new VarInsnNode(Opcodes.DLOAD, 8));
        il.add(new VarInsnNode(Opcodes.DLOAD, 3));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGE, lNext));
        il.add(new VarInsnNode(Opcodes.DLOAD, 8));
        il.add(new VarInsnNode(Opcodes.DSTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{ANT, LIST, ITEM_ENTITY, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{ANT, LIST, ITEM_ENTITY, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    static boolean patchBeached(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findNearestWaterDirection", "(L" + MOB + ";)L" + VEC3 + ";");
        if (mn == null) throw new IllegalStateException("Missing BeachedMob.findNearestWaterDirection");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "hasChunk".equals(m.name)) return false;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        // locals:
        // 0: mob
        // 1: level
        // 2: ox (I), 3: oy (I), 4: oz (I)
        // 5: found (I)
        // 6: bestX (I), 7: bestY (I), 8: bestZ (I)
        // 9: bestDist (I)
        // 10: cursor (MutableBlockPos)
        // 11: dx (I), 12: dz (I), 13: hDist (I), 14: dy (I), 15: d2 (I)
        Object[] outerLocals = {
            MOB, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, MUTABLE_POS
        };
        Object[] dxLocals = {
            MOB, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER
        };
        Object[] dzLocals = {
            MOB, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] dyLocals = {
            MOB, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER
        };
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "blockPosition", "()L" + BLOCK_POS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new LdcInsnNode(Integer.MAX_VALUE));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new TypeInsnNode(Opcodes.NEW, MUTABLE_POS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        // for (dx = -16; dx <= 16; dx++)
        il.add(new IntInsnNode(Opcodes.BIPUSH, -16));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        LabelNode lDxLoop = new LabelNode();
        LabelNode lDxEnd = new LabelNode();
        LabelNode lDxNext = new LabelNode();
        il.add(lDxLoop);
        il.add(new FrameNode(Opcodes.F_NEW, dxLocals.length, dxLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDxEnd));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDxNext));

        // for (dz = -16; dz <= 16; dz++)
        il.add(new IntInsnNode(Opcodes.BIPUSH, -16));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        LabelNode lDzLoop = new LabelNode();
        LabelNode lDzNext = new LabelNode();
        il.add(lDzLoop);
        il.add(new FrameNode(Opcodes.F_NEW, dzLocals.length, dzLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDxNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDzNext));
        // if (!level.hasChunk((ox + dx) >> 4, (oz + dz) >> 4)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "hasChunk", "(II)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDzNext));

        // for (dy = -8; dy <= 1; dy++)
        il.add(new IntInsnNode(Opcodes.BIPUSH, -8));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        LabelNode lDyLoop = new LabelNode();
        LabelNode lDyNext = new LabelNode();
        il.add(lDyLoop);
        il.add(new FrameNode(Opcodes.F_NEW, dyLocals.length, dyLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDzNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDyNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getFluidState", "(L" + BLOCK_POS + ";)L" + FLUID_STATE + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUID_TAGS, "WATER", "L" + TAG_KEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STATE, "is", "(L" + TAG_KEY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDyNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(lDyNext);
        il.add(new FrameNode(Opcodes.F_NEW, dyLocals.length, dyLocals, 0, new Object[]{}));
        il.add(new IincInsnNode(14, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDyLoop));

        il.add(lDzNext);
        il.add(new FrameNode(Opcodes.F_NEW, dzLocals.length, dzLocals, 0, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDzLoop));
        il.add(lDxNext);
        il.add(new FrameNode(Opcodes.F_NEW, dxLocals.length, dxLocals, 0, new Object[]{}));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDxLoop));
        il.add(lDxEnd);
        il.add(new FrameNode(Opcodes.F_NEW, outerLocals.length, outerLocals, 0, new Object[]{}));

        LabelNode lFound = new LabelNode();
        LabelNode lRetNull = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFound));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lFound);
        il.add(new FrameNode(Opcodes.F_NEW, outerLocals.length, outerLocals, 0, new Object[]{}));
        // Vec3 dir = new Vec3(bestX + 0.5 - mob.getX(), 0.0, bestZ + 0.5 - mob.getZ());
        il.add(new TypeInsnNode(Opcodes.NEW, VEC3));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "getX", "()D", false));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "getZ", "()D", false));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VEC3, "<init>", "(DDD)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "lengthSqr", "()D", false));
        il.add(new LdcInsnNode(1.0E-4d));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFLT, lRetNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "normalize", "()L" + VEC3 + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lRetNull);
        Object[] retLocals = {
            MOB, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, MUTABLE_POS, VEC3
        };
        il.add(new FrameNode(Opcodes.F_NEW, retLocals.length, retLocals, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassNode(), false), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if (mn.instructions.size() > 0) analyzer.analyze(cn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String key = args[1];
        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = switch (key) {
            case "snail" -> patchSnail(cn);
            case "crop" -> patchCrop(cn);
            case "vulture" -> patchVulture(cn);
            case "ant" -> patchAnt(cn);
            case "beached" -> patchBeached(cn);
            default -> throw new IllegalArgumentException("Unknown key: " + key);
        };
        if ("check".equals(mode)) {
            verify(raw);
            System.out.println(changed ? "UNPATCHED" : "PATCHED");
            return;
        }
        if (!changed) {
            verify(raw);
            Files.write(outPath, raw);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        Files.write(outPath, out);
        System.out.println("PATCHED");
    }
}
"""


def find_asm_cp(asm_dir: Path) -> str:
    jars = []
    for name in ("asm", "asm-tree", "asm-analysis", "asm-util"):
        matches = sorted(asm_dir.glob(f"{name}/*/*.jar"))
        if not matches:
            raise FileNotFoundError(f"Missing OW2 ASM jar {name} under {asm_dir}")
        jars.append(str(matches[-1]))
    return os.pathsep.join(jars)


def compile_helper(tmp: Path, cp: str) -> Path:
    src = tmp / "PatchNaturalistAiPerf.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", cp, str(src)], check=True)
    return tmp


def run_helper(cls_dir: Path, cp: str, mode: str, key: str, in_path: Path, out_path: Path | None = None) -> str:
    cmd = ["java", "-Xverify:all", "-cp", f"{cp}{os.pathsep}{cls_dir}", "PatchNaturalistAiPerf", mode, key, str(in_path)]
    if out_path is not None:
        cmd.append(str(out_path))
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return res.stdout.strip()


def process_jar(jar_path: Path, apply: bool, asm_dir: Path) -> str:
    cp = find_asm_cp(asm_dir)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cls_dir = compile_helper(tmp, cp)
        replacements: dict[str, bytes] = {}
        statuses: dict[str, str] = {}
        with zipfile.ZipFile(jar_path, "r") as zf:
            for key, entry in CLASS_KEYS.items():
                in_file = tmp / f"{key}.in.class"
                out_file = tmp / f"{key}.out.class"
                in_file.write_bytes(zf.read(entry))
                if not apply:
                    statuses[key] = run_helper(cls_dir, cp, "check", key, in_file)
                else:
                    st = run_helper(cls_dir, cp, "apply", key, in_file, out_file)
                    statuses[key] = st
                    if st == "PATCHED":
                        replacements[entry] = out_file.read_bytes()
        if not apply:
            all_patched = all(s == "PATCHED" for s in statuses.values())
            print(f"CHECK {jar_path.name}: {'PATCHED' if all_patched else 'UNPATCHED'} {statuses}")
            return "PATCHED" if all_patched else "UNPATCHED"
        if replacements:
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
            print(f"APPLIED {jar_path.name}: {len(replacements)} classes updated {statuses}")
            return "PATCHED"
        verify_zip_integrity(jar_path)
        print(f"ALREADY_PATCHED {jar_path.name}: {statuses}")
        return "ALREADY_PATCHED"


def self_test(jar_path: Path, asm_dir: Path) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        j1 = tmp / "run1.jar"
        j2 = tmp / "run2.jar"
        j1b = tmp / "run1b.jar"
        jneg = tmp / "neg.jar"
        shutil.copy2(jar_path, j1)
        r1 = process_jar(j1, True, asm_dir)
        chk1 = process_jar(j1, False, asm_dir)
        h1 = sha256_file(j1)
        shutil.copy2(j1, j2)
        r2 = process_jar(j2, True, asm_dir)
        h2 = sha256_file(j2)
        idem = (r2 == "ALREADY_PATCHED" and h1 == h2 and chk1 == "PATCHED")

        shutil.copy2(jar_path, j1b)
        process_jar(j1b, True, asm_dir)
        det = (sha256_file(j1b) == h1)

        neg = False
        shutil.copy2(j1, jneg)
        rewrite_jar_atomic(jneg, {CLASS_KEYS["crop"]: b"\xca\xfe\xba\xbe\x00\x00\x00\x45bad"})
        try:
            process_jar(jneg, False, asm_dir)
        except subprocess.CalledProcessError:
            neg = True

        javap_err = 0
        for entry in CLASS_KEYS.values():
            cls_name = entry[:-6].replace("/", ".")
            p = subprocess.run(["javap", "-cp", str(j1), "-p", "-c", "-v", cls_name], capture_output=True, text=True)
            if p.returncode != 0 or "Error:" in p.stderr or "Error:" in p.stdout:
                javap_err += 1
        print(f"SELF_TEST r1={r1} IDEM={idem} DET={det} NEG={neg} javap_err={javap_err} sha256={h1}")
        return 0 if (idem and det and neg and javap_err == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar, args.asm_dir)
    st = process_jar(args.jar, args.apply, args.asm_dir)
    return 0 if (args.apply or st == "PATCHED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
