#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Slice B-2 Combat & Vehicles server hotspots (MC 26.4).

Patches 6 JARs (11 classes, 15 bytecode-verified sites; zero COMPUTE_FRAMES):

  1. tacz-neoforge-26.4-1.2.0-hotfix2.jar (4 classes, 5 sites):
     - `com/tacz/guns/mixin/common/LivingEntityMixin#onTickServerSide`:
       Idle non-gun LivingEntity fast-path. When `currentGunItem == null`, `currentGunId == null`,
       `!isAiming`, `!isBolting`, `!isCrawling`, `aimingProgress == 0`, `sprintTimeS == 0`,
       `cacheProperty == null`, and `reloadStateType == NOT_RELOADING`, return immediately instead
       of allocating 2x `ReloadState`, running 4x `GunScriptGuard.run`, calling 2x `GunTime.nowMillis`,
       and issuing 8x boxed `SyncedDataKey.setValue` calls (creating 8 `DataEntry` map entries per
       mob/animal/villager on the server every tick).
     - `com/tacz/guns/entity/sync/core/DataHolder#get` & `#set`:
       Replace `dataMap.computeIfAbsent(key, DataHolder::lambda)` with `get(key)` fast-path
       (only allocate `new DataEntry(key)` and `put` on cache miss). Eliminates invokedynamic
       lambda dispatch on every synced data read/write.
     - `com/tacz/guns/entity/sync/core/DataHolder#set`:
       Also fix `this.dirty = shouldSync` -> `if (shouldSync) this.dirty = true;` so a `NONE`-mode
       key change cannot clear a pending `SELF`/`TRACKING` sync flag.
     - `com/tacz/guns/entity/sync/core/SyncedEntityData#set`:
       Deduplicate `dirtyEntities.add(entity)` in O(1) using `wasDirty = holder.isDirty()` captured
       before `holder.set(...)` so changing multiple keys on one entity in one tick adds it once.
     - `com/tacz/guns/event/SyncedEntityDataEvent#onServerTick`:
       Replace 2x `dirty.stream().filter(...).collect(Collectors.toList())` per dirty entity with
       a single indexed loop allocating `ArrayList` lazily only when self/tracking entries exist.

  2. pointblank-neoforge-26.4-2.2.0.jar (1 class, 1 site):
     - `com/vicmatskiv/pointblank/util/ServerTaskScheduler#run()V`:
       Guard `if (this.queue.isEmpty()) return;` before allocating `new ArrayList<>()` on every
       server tick (20 allocs/s eliminated when idle).

  3. jegn-1.8.5+neoforge26.4.jar (3 classes, 4 sites):
     - `ttv/migami/jeg/mixin/VehiclePickMixin#jeg$projectileVehicleParts` & `#jeg$pickVehicleParts`:
       Injected into EVERY `ProjectileUtil.getEntityHitResult` call game-wide. Previously called
       `level.getEntities(source, aabb.inflate(16.0), filter)` (scanning every mob/item/arrow/XP orb
       in a 32x32x32+ volume) followed by `stream().noneMatch(e -> e instanceof VehicleEntity)`.
       Reuse `inflated = aabb.inflate(16.0)`, short-circuit immediately if
       `level.getEntitiesOfClass(VehicleEntity.class, inflated).isEmpty()` (O(1) `ClassInstanceMultiMap`
       lookup), and replace the `.stream().noneMatch(...)` allocation with a plain loop.
     - `ttv/migami/jeg/faction/NaturalGunnerDifficulty#tick(PathfinderMob)V`:
       Called on every `PathfinderMob` every tick. Check `mob.tickCount % 100 != 0` BEFORE calling
       `applies(mob)` (5x `entityTags().contains(...)` + `RaidDifficulty.forMob`), eliminating 99% of
       per-mob tag checks.
     - `ttv/migami/jeg/faction/GunnerFriendlyFireEvents#clearIgnoredVehicleStrikeTarget(Mob)V`:
       Short-circuit `if (IGNORED_VEHICLE_STRIKES.isEmpty()) return;` before calling
       `GunnerFactionRelations.isTaggedGunner(mob)` on every `PathfinderMob` every tick. Also fix
       copy-paste bug where `clearHurt` tested `target == null` (`aload_2`) instead of
       `lastHurtBy == null` (`aload_3`).

  4. Immersive-Suite-26.4.jar (1 class, 1 site):
     - `immersive_aircraft/mixin/ProjectileUtilMixin#ia$vehicleTrace`:
       Injected into EVERY `ProjectileUtil.getEntityHitResult` call game-wide. Replace
       `level.getEntities(source, aabb.inflate(16.0), VehicleEntity.class::isInstance)` (which scans
       every entity in a 32x32x32+ box) with `level.getEntitiesOfClass(VehicleEntity.class,
       aabb.inflate(16.0))` and skip `entity == source` in-loop.

  5. BetterCombat-Suite-26.4.jar (1 class, 3 sites):
     - `net/bettercombat/network/ServerNetwork#handleBlockHit`:
       Anti-exploit / chunk-force-load guard: check `level.isLoaded(pos)` and
       `player.distanceToSqr(x+0.5, y+0.5, z+0.5) <= 256.0` (16-block radius) before calling
       `level.getBlockState(pos)` or playing block hit sound.
     - `net/bettercombat/network/ServerNetwork#handleAttackAnimation` & `#handleAttackRequest`:
       Replace `server.getAllLevels()` + `Iterables.tryFind(...)` linear scan across all 42 dimensions
       with direct `player.level()`. In `handleAttackAnimation`, also replace `e.printStackTrace()`
       with `LOGGER.warn("Failed to send attack animation packet", e)`.

  6. Immersive-Vehicles-26.4-24.0.0.jar (1 class, 1 site):
     - `mcinterface261/WrapperWorld#getEntitiesHostile(IWrapperEntity, double)Ljava/util/List;`:
       Replace `world.getEntities(exclude, bb.inflate(range))` (scans items/arrows/XP orbs/etc.)
       with `world.getEntitiesOfClass(Mob.class, bb.inflate(range))` and skip `entity == exclude`.

Usage:
    py port/tools/patch_srvhh_12_combat_vehicles_26_4.py --check <mods_dir> [--asm-dir <path>]
    py port/tools/patch_srvhh_12_combat_vehicles_26_4.py --apply <mods_dir> [--asm-dir <path>]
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

from jar_tools import find_asm_classpath, find_java_tool, rewrite_jar_atomic, verify_zip_integrity

TACZ_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar"
PB_JAR = "pointblank-neoforge-26.4-2.2.0.jar"
JEG_JAR = "jegn-1.8.5+neoforge26.4.jar"
IMM_JAR = "Immersive-Suite-26.4.jar"
BC_JAR = "BetterCombat-Suite-26.4.jar"
IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar"

TARGETS: tuple[tuple[str, str, str], ...] = (
    ("tacz_living", TACZ_JAR, "com/tacz/guns/mixin/common/LivingEntityMixin.class"),
    ("tacz_holder", TACZ_JAR, "com/tacz/guns/entity/sync/core/DataHolder.class"),
    ("tacz_synced", TACZ_JAR, "com/tacz/guns/entity/sync/core/SyncedEntityData.class"),
    ("tacz_event", TACZ_JAR, "com/tacz/guns/event/SyncedEntityDataEvent.class"),
    ("pb_sched", PB_JAR, "com/vicmatskiv/pointblank/util/ServerTaskScheduler.class"),
    ("jeg_pick", JEG_JAR, "ttv/migami/jeg/mixin/VehiclePickMixin.class"),
    ("jeg_diff", JEG_JAR, "ttv/migami/jeg/faction/NaturalGunnerDifficulty.class"),
    ("jeg_ff", JEG_JAR, "ttv/migami/jeg/faction/GunnerFriendlyFireEvents.class"),
    ("imm_proj", IMM_JAR, "immersive_aircraft/mixin/ProjectileUtilMixin.class"),
    ("bc_net", BC_JAR, "net/bettercombat/network/ServerNetwork.class"),
    ("iv_world", IV_JAR, "mcinterface261/WrapperWorld.class"),
)

JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class Srvhh12CombatVehiclesPatcher {
    private static final int ASM_API = Opcodes.ASM9;

    private static final String MARKER_DESC = "Ljava/lang/Deprecated;";

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + check.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "#" + name + desc);
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    private static boolean hasFieldCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof FieldInsnNode fi && fi.owner.equals(owner) && fi.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi && mi.owner.equals(owner) && mi.name.equals(name)
                && (desc == null || mi.desc.equals(desc))) return true;
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() < 0)) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() < 0)) n = n.getPrevious();
        return n;
    }

    private static boolean hasAnnotation(MethodNode mn, String desc) {
        if (mn.visibleAnnotations != null) {
            for (AnnotationNode an : mn.visibleAnnotations) {
                if (desc.equals(an.desc)) return true;
            }
        }
        return false;
    }

    private static int maxLocalUsed(MethodNode mn) {
        int max = mn.maxLocals;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof VarInsnNode vi) {
                int end = vi.var + (vi.getOpcode() == Opcodes.LLOAD || vi.getOpcode() == Opcodes.DLOAD
                    || vi.getOpcode() == Opcodes.LSTORE || vi.getOpcode() == Opcodes.DSTORE ? 2 : 1);
                if (end > max) max = end;
            } else if (in instanceof IincInsnNode ii) {
                if (ii.var + 1 > max) max = ii.var + 1;
            }
        }
        return max;
    }

    private static boolean isReturn(AbstractInsnNode n) {
        int op = n.getOpcode();
        return op == Opcodes.RETURN || op == Opcodes.IRETURN || op == Opcodes.ARETURN
            || op == Opcodes.LRETURN || op == Opcodes.FRETURN || op == Opcodes.DRETURN;
    }

    // -----------------------------------------------------------------------
    // 1a. tacz: LivingEntityMixin#onTickServerSide idle fast-path
    // -----------------------------------------------------------------------
    private static boolean patchTaczLiving(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "onTickServerSide",
            "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        final String holder = "com/tacz/guns/entity/shooter/ShooterDataHolder";
        final String stateType = "com/tacz/guns/api/entity/ReloadState$StateType";
        if (hasFieldCall(mn, holder, "cacheProperty")) {
            return false;
        }
        // Locate: if (level().isClientSide()) return;  (jump target is final RETURN)
        AbstractInsnNode firstJump = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                AbstractInsnNode prev = prevReal(in.getPrevious());
                if (prev instanceof MethodInsnNode mi && mi.name.equals("isClientSide")) {
                    firstJump = in;
                    break;
                }
            }
        }
        if (firstJump == null) {
            throw new IllegalStateException("tacz LivingEntityMixin: isClientSide guard not found");
        }
        if (!apply) return true;
        LabelNode retLabel = ((JumpInsnNode) firstJump).label;
        LabelNode proceed = new LabelNode();

        InsnList add = new InsnList();
        // if (d.currentGunItem == null && d.currentGunId == null && !d.isAiming && !d.isBolting
        //     && !d.isCrawling && d.aimingProgress == 0f && d.sprintTimeS == 0f
        //     && d.cacheProperty == null && d.reloadStateType == NOT_RELOADING) return;
        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tacz$data", "L" + holder + ";"));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, holder, "currentGunItem", "Ljava/util/function/Supplier;"));
        add.add(new JumpInsnNode(Opcodes.IFNONNULL, proceed));

        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tacz$data", "L" + holder + ";"));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, holder, "currentGunId", "Lnet/minecraft/resources/Identifier;"));
        add.add(new JumpInsnNode(Opcodes.IFNONNULL, proceed));

        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tacz$data", "L" + holder + ";"));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, holder, "isAiming", "Z"));
        add.add(new JumpInsnNode(Opcodes.IFNE, proceed));

        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tacz$data", "L" + holder + ";"));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, holder, "isBolting", "Z"));
        add.add(new JumpInsnNode(Opcodes.IFNE, proceed));

        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tacz$data", "L" + holder + ";"));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, holder, "isCrawling", "Z"));
        add.add(new JumpInsnNode(Opcodes.IFNE, proceed));

        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tacz$data", "L" + holder + ";"));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, holder, "aimingProgress", "F"));
        add.add(new InsnNode(Opcodes.FCONST_0));
        add.add(new InsnNode(Opcodes.FCMPL));
        add.add(new JumpInsnNode(Opcodes.IFNE, proceed));

        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tacz$data", "L" + holder + ";"));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, holder, "sprintTimeS", "F"));
        add.add(new InsnNode(Opcodes.FCONST_0));
        add.add(new InsnNode(Opcodes.FCMPL));
        add.add(new JumpInsnNode(Opcodes.IFNE, proceed));

        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tacz$data", "L" + holder + ";"));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, holder, "cacheProperty", "Lcom/tacz/guns/resource/modifier/AttachmentCacheProperty;"));
        add.add(new JumpInsnNode(Opcodes.IFNONNULL, proceed));

        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tacz$data", "L" + holder + ";"));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, holder, "reloadStateType", "L" + stateType + ";"));
        add.add(new FieldInsnNode(Opcodes.GETSTATIC, stateType, "NOT_RELOADING", "L" + stateType + ";"));
        add.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, retLabel));

        add.add(proceed);
        add.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insert(firstJump, add);
        return true;
    }

    // -----------------------------------------------------------------------
    // 1b. tacz: DataHolder#get / #set fast-path + dirty flag fix
    // -----------------------------------------------------------------------
    private static boolean patchTaczDataHolder(ClassNode cn, boolean apply) {
        MethodNode mGet = findMethod(cn, "get", "(Lcom/tacz/guns/entity/sync/core/SyncedDataKey;)Ljava/lang/Object;");
        MethodNode mSet = findMethod(cn, "set", "(Lnet/minecraft/world/entity/Entity;Lcom/tacz/guns/entity/sync/core/SyncedDataKey;Ljava/lang/Object;)Z");
        boolean needGet = hasMethodCall(mGet, "java/util/Map", "computeIfAbsent", null);
        boolean needSet = hasMethodCall(mSet, "java/util/Map", "computeIfAbsent", null);
        if (!needGet && !needSet) return false;
        if (!apply) return true;

        final String entryCls = "com/tacz/guns/entity/sync/core/DataEntry";
        final String keyDesc = "Lcom/tacz/guns/entity/sync/core/SyncedDataKey;";

        if (needGet) {
            mGet.instructions.clear();
            mGet.tryCatchBlocks.clear();
            mGet.localVariables = null;
            LabelNode lHit = new LabelNode();
            InsnList il = mGet.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "dataMap", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, entryCls));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
            il.add(new TypeInsnNode(Opcodes.NEW, entryCls));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, entryCls, "<init>", "(" + keyDesc + ")V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "dataMap", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lHit);
            il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{entryCls}, 0, null));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entryCls, "getValue", "()Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        if (needSet) {
            mSet.instructions.clear();
            mSet.tryCatchBlocks.clear();
            mSet.localVariables = null;
            LabelNode lHit = new LabelNode();
            LabelNode lNotSync = new LabelNode();
            LabelNode lHasSync = new LabelNode();
            LabelNode lSkipDirty = new LabelNode();
            LabelNode lUnchanged = new LabelNode();
            InsnList il = mSet.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "dataMap", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, entryCls));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
            il.add(new TypeInsnNode(Opcodes.NEW, entryCls));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, entryCls, "<init>", "(" + keyDesc + ")V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "dataMap", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lHit);
            il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{entryCls}, 0, null));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entryCls, "getValue", "()Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lUnchanged));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level", "()Lnet/minecraft/world/level/Level;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNotSync));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entryCls, "getKey", "()" + keyDesc, false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tacz/guns/entity/sync/core/SyncedDataKey", "syncMode", "()Lcom/tacz/guns/entity/sync/core/SyncedDataKey$SyncMode;", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/tacz/guns/entity/sync/core/SyncedDataKey$SyncMode", "NONE", "Lcom/tacz/guns/entity/sync/core/SyncedDataKey$SyncMode;"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNotSync));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lHasSync));
            il.add(lNotSync);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(lHasSync);
            il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{Opcodes.INTEGER}));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entryCls, "setValue", "(Ljava/lang/Object;Z)V", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSkipDirty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "dirty", "Z"));
            il.add(lSkipDirty);
            il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lUnchanged);
            il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        return true;
    }

    // -----------------------------------------------------------------------
    // 1c. tacz: SyncedEntityData#set dedupe dirtyEntities in O(1)
    // -----------------------------------------------------------------------
    private static boolean patchTaczSynced(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "set",
            "(Lnet/minecraft/world/entity/Entity;Lcom/tacz/guns/entity/sync/core/SyncedDataKey;Ljava/lang/Object;)V");
        if (hasMethodCall(mn, "com/tacz/guns/entity/sync/core/DataHolder", "isDirty", "()Z")) {
            return false;
        }
        AbstractInsnNode holderSetCall = null;
        AbstractInsnNode addCall = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi) {
                if (mi.owner.equals("com/tacz/guns/entity/sync/core/DataHolder") && mi.name.equals("set")) {
                    holderSetCall = in;
                } else if (mi.owner.equals("java/util/List") && mi.name.equals("add")) {
                    addCall = in;
                }
            }
        }
        if (holderSetCall == null || addCall == null) {
            throw new IllegalStateException("tacz SyncedEntityData#set: expected DataHolder.set / List.add not found");
        }
        if (!apply) return true;

        int wasDirtySlot = maxLocalUsed(mn);
        // Find holder store instruction just before holder.set (astore 4 -> aload 4; ifnull exit)
        AbstractInsnNode beforeSet = null;
        for (AbstractInsnNode n = holderSetCall; n != null; n = n.getPrevious()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4) {
                beforeSet = n;
                break;
            }
        }
        if (beforeSet == null) throw new IllegalStateException("tacz SyncedEntityData#set: holder load not found");
        // Insert before `aload 4` that starts holder.set: boolean wasDirty = holder.isDirty();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tacz/guns/entity/sync/core/DataHolder", "isDirty", "()Z", false));
        pre.add(new VarInsnNode(Opcodes.ISTORE, wasDirtySlot));
        mn.instructions.insertBefore(beforeSet, pre);

        // Guard dirtyEntities.add(entity): only when !wasDirty
        AbstractInsnNode dirtyLoad = null;
        for (AbstractInsnNode n = addCall; n != null; n = n.getPrevious()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                dirtyLoad = n;
                break;
            }
        }
        if (dirtyLoad == null) throw new IllegalStateException("tacz SyncedEntityData#set: dirtyEntities load not found");
        AbstractInsnNode popAfterAdd = nextReal(addCall.getNext());
        // Reuse the existing return label immediately following dirtyEntities.add(...);
        AbstractInsnNode afterPop = popAfterAdd.getNext();
        LabelNode retLabel = null;
        while (afterPop != null && afterPop.getOpcode() < 0) {
            if (afterPop instanceof LabelNode ln) {
                retLabel = ln;
                break;
            }
            afterPop = afterPop.getNext();
        }
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ILOAD, wasDirtySlot));
        if (retLabel != null) {
            guard.add(new JumpInsnNode(Opcodes.IFNE, retLabel));
            mn.instructions.insertBefore(dirtyLoad, guard);
        } else {
            LabelNode skipAdd = new LabelNode();
            guard.add(new JumpInsnNode(Opcodes.IFNE, skipAdd));
            mn.instructions.insertBefore(dirtyLoad, guard);
            mn.instructions.insert(popAfterAdd, skipAdd);
            mn.instructions.insert(skipAdd, new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        }
        return true;
    }

    // -----------------------------------------------------------------------
    // 1d. tacz: SyncedEntityDataEvent#onServerTick replace 2x stream().filter().collect()
    // -----------------------------------------------------------------------
    private static boolean patchTaczEvent(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "onServerTick",
            "(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Post;)V");
        if (!hasMethodCall(mn, "java/util/List", "stream", "()Ljava/util/stream/Stream;")) {
            return false;
        }
        if (!apply) return true;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        final String syncedCls = "com/tacz/guns/entity/sync/core/SyncedEntityData";
        final String holderCls = "com/tacz/guns/entity/sync/core/DataHolder";
        final String entryCls = "com/tacz/guns/entity/sync/core/DataEntry";
        final String keyCls = "com/tacz/guns/entity/sync/core/SyncedDataKey";
        final String modeCls = "com/tacz/guns/entity/sync/core/SyncedDataKey$SyncMode";
        final String msgCls = "com/tacz/guns/network/message/ServerMessageUpdateEntityData";
        final String distCls = "net/neoforged/neoforge/network/PacketDistributor";
        final String payloadArr = "[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;";

        LabelNode lNotIdle = new LabelNode();
        LabelNode lNonEmpty = new LabelNode();
        LabelNode lEntLoop = new LabelNode();
        LabelNode lEntDone = new LabelNode();
        LabelNode lSplitLoop = new LabelNode();
        LabelNode lSplitDone = new LabelNode();
        LabelNode lNotSelf = new LabelNode();
        LabelNode lSelfCreated = new LabelNode();
        LabelNode lNotTrack = new LabelNode();
        LabelNode lTrackCreated = new LabelNode();
        LabelNode lSendTrack = new LabelNode();
        LabelNode lClean = new LabelNode();

        InsnList il = mn.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, syncedCls, "instance", "()L" + syncedCls + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, syncedCls, "isDirty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNotIdle));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lNotIdle);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{syncedCls}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, syncedCls, "getDirtyEntities", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, syncedCls, "setDirty", "(Z)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lNonEmpty);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/List"}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // Entity loop
        il.add(lEntLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/neoforged/neoforge/event/tick/ServerTickEvent$Post", syncedCls, "java/util/List", "java/util/Iterator"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEntDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, syncedCls, "getDataHolder", "(Lnet/minecraft/world/entity/Entity;)L" + holderCls + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEntLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, holderCls, "isDirty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEntLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, holderCls, "gatherDirty", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEntLoop));

        // Lazy split loop: slot 7 = selfList, slot 8 = trackList, slot 9 = i, slot 10 = size, slot 11 = entry, slot 12 = mode
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        il.add(lSplitLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            "net/neoforged/neoforge/event/tick/ServerTickEvent$Post", syncedCls, "java/util/List", "java/util/Iterator",
            "net/minecraft/world/entity/Entity", holderCls, "java/util/List", "java/util/List", "java/util/List",
            Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSplitDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, entryCls));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entryCls, "getKey", "()L" + keyCls + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, keyCls, "syncMode", "()L" + modeCls + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, modeCls, "isSelf", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotSelf));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lSelfCreated));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(lSelfCreated);
        il.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{entryCls, modeCls}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNotSelf);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, modeCls, "isTracking", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotTrack));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lTrackCreated));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(lTrackCreated);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNotTrack);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSplitLoop));

        // Send self
        il.add(lSplitDone);
        il.add(new FrameNode(Opcodes.F_CHOP, 2, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSendTrack));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSendTrack));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
        il.add(new TypeInsnNode(Opcodes.NEW, msgCls));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getId", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, msgCls, "<init>", "(ILjava/util/List;)V", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, distCls, "sendToPlayer", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;" + payloadArr + ")V", false));

        // Send tracking
        il.add(lSendTrack);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lClean));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.NEW, msgCls));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getId", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, msgCls, "<init>", "(ILjava/util/List;)V", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, distCls, "sendToPlayersTrackingEntity", "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;" + payloadArr + ")V", false));

        il.add(lClean);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, holderCls, "clean", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lEntLoop));

        il.add(lEntDone);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/neoforged/neoforge/event/tick/ServerTickEvent$Post", syncedCls, "java/util/List", "java/util/Iterator"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, syncedCls, "setDirty", "(Z)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // -----------------------------------------------------------------------
    // 2. pointblank: ServerTaskScheduler#run idle guard
    // -----------------------------------------------------------------------
    private static boolean patchPbScheduler(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "run", "()V");
        if (hasMethodCall(mn, "java/util/concurrent/DelayQueue", "isEmpty", "()Z")) {
            return false;
        }
        if (!apply) return true;
        LabelNode proceed = new LabelNode();
        InsnList add = new InsnList();
        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "queue", "Ljava/util/concurrent/DelayQueue;"));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/DelayQueue", "isEmpty", "()Z", false));
        add.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
        add.add(new InsnNode(Opcodes.RETURN));
        add.add(proceed);
        add.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insert(add);
        return true;
    }

    // -----------------------------------------------------------------------
    // 3a. jegn: VehiclePickMixin fast-path via getEntitiesOfClass(VehicleEntity.class, inflated)
    // -----------------------------------------------------------------------
    private static boolean patchJegPickMethod(MethodNode mn, int levelVar, int sourceVar, int aabbVar, int filterVar, boolean hasLevelLocal, boolean apply) {
        if (hasMethodCall(mn, "net/minecraft/world/level/Level", "getEntitiesOfClass",
            "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;")) {
            return false;
        }
        AbstractInsnNode getEntCall = null;
        AbstractInsnNode noneMatchCall = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi) {
                if (mi.owner.equals("net/minecraft/world/level/Level") && mi.name.equals("getEntities")) {
                    getEntCall = in;
                } else if (mi.owner.equals("java/util/stream/Stream") && mi.name.equals("noneMatch")) {
                    noneMatchCall = in;
                }
            }
        }
        if (getEntCall == null || noneMatchCall == null) {
            throw new IllegalStateException("jegn VehiclePickMixin#" + mn.name + ": expected getEntities / noneMatch not found");
        }
        if (!apply) return true;

        // Replace instructions from start up to `if (noneMatch) return;`
        AbstractInsnNode first = mn.instructions.getFirst();
        AbstractInsnNode afterStreamJump = nextReal(noneMatchCall.getNext());
        if (!(afterStreamJump instanceof JumpInsnNode)) {
            throw new IllegalStateException("jegn VehiclePickMixin#" + mn.name + ": jump after noneMatch missing");
        }
        AbstractInsnNode afterReturn = nextReal(afterStreamJump.getNext());
        if (!isReturn(afterReturn)) {
            throw new IllegalStateException("jegn VehiclePickMixin#" + mn.name + ": return after noneMatch missing");
        }
        AbstractInsnNode listStore = nextReal(getEntCall.getNext());
        if (!(listStore instanceof VarInsnNode viStore) || viStore.getOpcode() != Opcodes.ASTORE) {
            throw new IllegalStateException("jegn VehiclePickMixin#" + mn.name + ": ASTORE after getEntities missing");
        }
        int listSlot = viStore.var;
        int inflatedSlot = maxLocalUsed(mn);
        int iSlot = inflatedSlot + 1;
        int sizeSlot = inflatedSlot + 2;
        int foundSlot = inflatedSlot + 3;

        // Remove prefix instructions up to and including the return after noneMatch
        AbstractInsnNode cursor = first;
        while (cursor != null) {
            AbstractInsnNode next = cursor.getNext();
            mn.instructions.remove(cursor);
            if (cursor == afterReturn) break;
            cursor = next;
        }
        // Also remove any immediately-following FrameNode so our lProceed frame is never doubled
        AbstractInsnNode trail = mn.instructions.getFirst();
        while (trail != null && trail.getOpcode() < 0) {
            AbstractInsnNode nxt = trail.getNext();
            if (trail instanceof FrameNode) {
                mn.instructions.remove(trail);
            }
            trail = nxt;
        }

        final String vehicleCls = "ttv/migami/jeg/vehicle/entity/base/VehicleEntity";
        LabelNode lHasVeh = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lProceed = new LabelNode();

        InsnList il = new InsnList();
        // AABB inflated = aabb.inflate(16.0);
        il.add(new VarInsnNode(Opcodes.ALOAD, aabbVar));
        il.add(new LdcInsnNode(Double.valueOf(16.0)));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(D)Lnet/minecraft/world/phys/AABB;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, inflatedSlot));

        // Level lvl = hasLevelLocal ? level : source.level();
        if (hasLevelLocal) {
            il.add(new VarInsnNode(Opcodes.ALOAD, levelVar));
        } else {
            il.add(new VarInsnNode(Opcodes.ALOAD, sourceVar));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level", "()Lnet/minecraft/world/level/Level;", false));
        }
        il.add(new LdcInsnNode(Type.getObjectType(vehicleCls)));
        il.add(new VarInsnNode(Opcodes.ALOAD, inflatedSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntitiesOfClass",
            "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lHasVeh));
        il.add(new InsnNode(Opcodes.RETURN));

        // At least 1 VehicleEntity exists in inflated AABB -> run exact filtered getEntities
        il.add(lHasVeh);
        Object[] paramLocals = buildCompactLocals(mn, listSlot, inflatedSlot, -1, -1, -1, false);
        il.add(new FrameNode(Opcodes.F_FULL, paramLocals.length, paramLocals, 0, new Object[]{}));
        if (hasLevelLocal) {
            il.add(new VarInsnNode(Opcodes.ALOAD, levelVar));
        } else {
            il.add(new VarInsnNode(Opcodes.ALOAD, sourceVar));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level", "()Lnet/minecraft/world/level/Level;", false));
        }
        il.add(new VarInsnNode(Opcodes.ALOAD, sourceVar));
        il.add(new VarInsnNode(Opcodes.ALOAD, inflatedSlot));
        il.add(new VarInsnNode(Opcodes.ALOAD, filterVar));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntities",
            "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/AABB;Ljava/util/function/Predicate;)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, listSlot));

        // Check if any matched entity is VehicleEntity without allocating a Stream
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, foundSlot));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, iSlot));
        il.add(new VarInsnNode(Opcodes.ALOAD, listSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, sizeSlot));

        il.add(lLoop);
        Object[] loopLocals = buildCompactLocals(mn, listSlot, inflatedSlot, iSlot, sizeSlot, foundSlot, true);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, iSlot));
        il.add(new VarInsnNode(Opcodes.ILOAD, sizeSlot));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, listSlot));
        il.add(new VarInsnNode(Opcodes.ILOAD, iSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, vehicleCls));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, foundSlot));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDone));
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new IincInsnNode(iSlot, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, foundSlot));
        il.add(new JumpInsnNode(Opcodes.IFNE, lProceed));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lProceed);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

        mn.instructions.insert(il);
        return true;
    }

    private static Object[] buildCompactLocals(MethodNode mn, int listSlot, int inflatedSlot, int iSlot, int sizeSlot, int foundSlot, boolean withLoop) {
        // Build JVM-slot-indexed map first, then compact LONG/DOUBLE (1 StackMapTable entry each).
        int endSlot = withLoop ? foundSlot : inflatedSlot;
        Object[] bySlot = new Object[endSlot + 1];
        boolean[] skip = new boolean[endSlot + 1];
        Arrays.fill(bySlot, Opcodes.TOP);
        int slot = 0;
        for (Type t : Type.getArgumentTypes(mn.desc)) {
            bySlot[slot] = asmFrameType(t);
            if (t.getSize() == 2) skip[slot + 1] = true;
            slot += t.getSize();
        }
        bySlot[inflatedSlot] = "net/minecraft/world/phys/AABB";
        if (withLoop) {
            bySlot[listSlot] = "java/util/List";
            bySlot[iSlot] = Opcodes.INTEGER;
            bySlot[sizeSlot] = Opcodes.INTEGER;
            bySlot[foundSlot] = Opcodes.INTEGER;
        }
        List<Object> compact = new ArrayList<>();
        for (int s = 0; s <= endSlot; s++) {
            if (!skip[s]) compact.add(bySlot[s]);
        }
        return compact.toArray();
    }

    private static Object asmFrameType(Type t) {
        return switch (t.getSort()) {
            case Type.BOOLEAN, Type.CHAR, Type.BYTE, Type.SHORT, Type.INT -> Opcodes.INTEGER;
            case Type.FLOAT -> Opcodes.FLOAT;
            case Type.LONG -> Opcodes.LONG;
            case Type.DOUBLE -> Opcodes.DOUBLE;
            case Type.ARRAY, Type.OBJECT -> t.getInternalName();
            default -> Opcodes.TOP;
        };
    }

    private static boolean patchJegPick(ClassNode cn, boolean apply) {
        MethodNode mProj = findMethod(cn, "jeg$projectileVehicleParts",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/AABB;Ljava/util/function/Predicate;FLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        MethodNode mPick = findMethod(cn, "jeg$pickVehicleParts",
            "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/AABB;Ljava/util/function/Predicate;DLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        boolean c1 = patchJegPickMethod(mProj, 0, 1, 4, 5, true, apply);
        boolean c2 = patchJegPickMethod(mPick, -1, 0, 3, 4, false, apply);
        return c1 || c2;
    }

    // -----------------------------------------------------------------------
    // 3b. jegn: NaturalGunnerDifficulty#tick check tickCount % 100 != 0 FIRST
    // -----------------------------------------------------------------------
    private static boolean patchJegDiff(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "tick", "(Lnet/minecraft/world/entity/PathfinderMob;)V");
        // Already patched if first real instruction is ALOAD 0; GETFIELD tickCount
        AbstractInsnNode first = nextReal(mn.instructions.getFirst());
        AbstractInsnNode second = nextReal(first.getNext());
        if (second instanceof FieldInsnNode fi && fi.name.equals("tickCount")) {
            return false;
        }
        // Expect: aload_0; invokestatic applies; ifeq Lret; aload_0; getfield tickCount; bipush 100; irem; ifeq Lgo; Lret: return;
        if (!(second instanceof MethodInsnNode mi && mi.name.equals("applies"))) {
            throw new IllegalStateException("jegn NaturalGunnerDifficulty#tick: unexpected start");
        }
        if (!apply) return true;
        LabelNode retLabel = new LabelNode();
        LabelNode goLabel = new LabelNode();
        // Find the existing `if (tickCount % 100 == 0) goto Lgo;` and replace lines 0..17 cleanly
        AbstractInsnNode ifeqGo = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                AbstractInsnNode prev = prevReal(in.getPrevious());
                if (prev != null && prev.getOpcode() == Opcodes.IREM) {
                    ifeqGo = in;
                    break;
                }
            }
        }
        if (ifeqGo == null) throw new IllegalStateException("jegn NaturalGunnerDifficulty#tick: irem/ifeq not found");
        AbstractInsnNode oldRet = nextReal(ifeqGo.getNext());
        if (!isReturn(oldRet)) throw new IllegalStateException("jegn NaturalGunnerDifficulty#tick: return not found");

        AbstractInsnNode cur = mn.instructions.getFirst();
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == oldRet) break;
            cur = nxt;
        }
        AbstractInsnNode dtrail = mn.instructions.getFirst();
        while (dtrail != null && dtrail.getOpcode() < 0) {
            AbstractInsnNode nxt = dtrail.getNext();
            if (dtrail instanceof FrameNode) {
                mn.instructions.remove(dtrail);
            }
            dtrail = nxt;
        }
        InsnList add = new InsnList();
        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/PathfinderMob", "tickCount", "I"));
        add.add(new IntInsnNode(Opcodes.BIPUSH, 100));
        add.add(new InsnNode(Opcodes.IREM));
        add.add(new JumpInsnNode(Opcodes.IFNE, retLabel));
        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "applies", "(Lnet/minecraft/world/entity/Mob;)Z", false));
        add.add(new JumpInsnNode(Opcodes.IFNE, goLabel));
        add.add(retLabel);
        add.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        add.add(new InsnNode(Opcodes.RETURN));
        add.add(goLabel);
        add.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insert(add);
        return true;
    }

    // -----------------------------------------------------------------------
    // 3c. jegn: GunnerFriendlyFireEvents#clearIgnoredVehicleStrikeTarget
    // -----------------------------------------------------------------------
    private static boolean patchJegFf(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "clearIgnoredVehicleStrikeTarget", "(Lnet/minecraft/world/entity/Mob;)V");
        AbstractInsnNode first = nextReal(mn.instructions.getFirst());
        boolean needEmptyGuard = !(first instanceof FieldInsnNode fi && fi.name.equals("IGNORED_VEHICLE_STRIKES"));

        // Find copy-paste bug: boolean clearHurt = (target == null) || shouldClear(lastHurtBy, strike);
        VarInsnNode bugLoad = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                AbstractInsnNode prev = prevReal(in.getPrevious());
                AbstractInsnNode after = nextReal(in.getNext());
                AbstractInsnNode after2 = after != null ? nextReal(after.getNext()) : null;
                if (prev instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 2
                    && after instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 3
                    && after2 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == 1) {
                    bugLoad = v1;
                    break;
                }
            }
        }
        if (!needEmptyGuard && bugLoad == null) return false;
        if (!apply) return true;

        if (bugLoad != null) {
            bugLoad.var = 3;
        }
        if (needEmptyGuard) {
            LabelNode proceed = new LabelNode();
            InsnList add = new InsnList();
            add.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "IGNORED_VEHICLE_STRIKES", "Ljava/util/Map;"));
            add.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            add.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
            add.add(new InsnNode(Opcodes.RETURN));
            add.add(proceed);
            add.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mn.instructions.insert(add);
        }
        return true;
    }

    // -----------------------------------------------------------------------
    // 4. Immersive-Suite: immersive_aircraft/mixin/ProjectileUtilMixin#ia$vehicleTrace
    // -----------------------------------------------------------------------
    private static boolean patchImmProj(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "ia$vehicleTrace",
            "(Lnet/minecraft/world/phys/EntityHitResult;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/AABB;Ljava/util/function/Predicate;FD)Ljava/util/Optional;");
        if (hasMethodCall(mn, "net/minecraft/world/level/Level", "getEntitiesOfClass",
            "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;")) {
            return false;
        }
        AbstractInsnNode getEntCall = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level")
                && mi.name.equals("getEntities")) {
                getEntCall = in;
                break;
            }
        }
        if (getEntCall == null) throw new IllegalStateException("ia$vehicleTrace: getEntities not found");
        if (!apply) return true;

        final String vehicleCls = "immersive_aircraft/entity/VehicleEntity";
        // Find `aload 1` (level) starting the getEntities call chain
        AbstractInsnNode start = getEntCall;
        while (start != null && !(start instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1)) {
            start = start.getPrevious();
        }
        if (start == null) throw new IllegalStateException("ia$vehicleTrace: level load not found");

        // Remove start..getEntCall (inclusive) and replace with getEntitiesOfClass(VehicleEntity.class, aabb.inflate(16.0))
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new LdcInsnNode(Type.getObjectType(vehicleCls)));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        repl.add(new LdcInsnNode(Double.valueOf(16.0)));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(D)Lnet/minecraft/world/phys/AABB;", false));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntitiesOfClass",
            "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        mn.instructions.insertBefore(start, repl);

        AbstractInsnNode cur = start;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == getEntCall) break;
            cur = nxt;
        }

        // Skip entity == source (param 2) right after `astore 15`
        AbstractInsnNode storeEnt = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 15) {
                storeEnt = in;
                break;
            }
        }
        if (storeEnt == null) throw new IllegalStateException("ia$vehicleTrace: astore 15 not found");
        // Find the existing loop head jump target (IF_... jumping back)
        LabelNode continueLabel = null;
        for (AbstractInsnNode n = storeEnt.getNext(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                continueLabel = ji.label;
                break;
            }
        }
        if (continueLabel == null) throw new IllegalStateException("ia$vehicleTrace: continue label not found");
        LabelNode notSelf = new LabelNode();
        InsnList selfCheck = new InsnList();
        selfCheck.add(new VarInsnNode(Opcodes.ALOAD, 15));
        selfCheck.add(new VarInsnNode(Opcodes.ALOAD, 2));
        selfCheck.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, continueLabel));
        selfCheck.add(notSelf);
        mn.instructions.insert(storeEnt, selfCheck);
        return true;
    }

    // -----------------------------------------------------------------------
    // 5. BetterCombat: ServerNetwork security + remove 42-dim getAllLevels scan
    // -----------------------------------------------------------------------
    private static boolean patchBcNet(ClassNode cn, boolean apply) {
        MethodNode mAnim = findMethod(cn, "handleAttackAnimation",
            "(Lnet/bettercombat/network/Packets$AttackAnimation;Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;)V");
        MethodNode mReq = findMethod(cn, "handleAttackRequest",
            "(Lnet/bettercombat/network/Packets$C2S_AttackRequest;Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/server/network/ServerGamePacketListenerImpl;)V");
        MethodNode mBlock = findMethod(cn, "handleBlockHit",
            "(Lnet/bettercombat/network/Packets$C2S_BlockHit;Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;)V");

        boolean needAnim = hasMethodCall(mAnim, "net/minecraft/server/MinecraftServer", "getAllLevels", null)
            || hasMethodCall(mAnim, "java/lang/Exception", "printStackTrace", null);
        boolean needReq = hasMethodCall(mReq, "net/minecraft/server/MinecraftServer", "getAllLevels", null);
        boolean needBlock = !hasMethodCall(mBlock, cn.name, "oalgo$canPlayBlockHit", null);

        if (!needAnim && !needReq && !needBlock) return false;
        if (!apply) return true;

        if (needAnim) {
            replaceAllLevelsLookup(mAnim, 2, 3);
            for (AbstractInsnNode in : mAnim.instructions) {
                if (in instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Exception")
                    && mi.name.equals("printStackTrace") && mi.desc.equals("()V")) {
                    InsnList rep = new InsnList();
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "LOGGER", "Lorg/slf4j/Logger;"));
                    rep.add(new LdcInsnNode("Failed to send attack animation packet"));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn",
                        "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));
                    AbstractInsnNode prev = prevReal(in.getPrevious());
                    if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 5) {
                        mAnim.instructions.insertBefore(prev, rep);
                        mAnim.instructions.remove(prev);
                        mAnim.instructions.remove(in);
                    }
                    break;
                }
            }
        }
        if (needReq) {
            replaceAllLevelsLookup(mReq, 2, 4);
        }
        if (needBlock) {
            // Add private static helper if absent
            if (!hasMethod(cn, "oalgo$canPlayBlockHit",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/core/BlockPos;)Z")) {
                MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "oalgo$canPlayBlockHit",
                    "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/core/BlockPos;)Z",
                    null, null);
                LabelNode lFalse = new LabelNode();
                InsnList hl = helper.instructions;
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "isLoaded",
                    "(Lnet/minecraft/core/BlockPos;)Z", false));
                hl.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
                hl.add(new InsnNode(Opcodes.I2D));
                hl.add(new LdcInsnNode(Double.valueOf(0.5)));
                hl.add(new InsnNode(Opcodes.DADD));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
                hl.add(new InsnNode(Opcodes.I2D));
                hl.add(new LdcInsnNode(Double.valueOf(0.5)));
                hl.add(new InsnNode(Opcodes.DADD));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
                hl.add(new InsnNode(Opcodes.I2D));
                hl.add(new LdcInsnNode(Double.valueOf(0.5)));
                hl.add(new InsnNode(Opcodes.DADD));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "distanceToSqr",
                    "(DDD)D", false));
                hl.add(new LdcInsnNode(Double.valueOf(256.0)));
                hl.add(new InsnNode(Opcodes.DCMPL));
                hl.add(new JumpInsnNode(Opcodes.IFGT, lFalse));
                hl.add(new InsnNode(Opcodes.ICONST_1));
                hl.add(new InsnNode(Opcodes.IRETURN));
                hl.add(lFalse);
                hl.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                hl.add(new InsnNode(Opcodes.ICONST_0));
                hl.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(helper);
            }
            // Insert check right before `level.getBlockState(packet.pos())`
            AbstractInsnNode getBs = null;
            for (AbstractInsnNode in : mBlock.instructions) {
                if (in instanceof MethodInsnNode mi && mi.name.equals("getBlockState")) {
                    getBs = in;
                    break;
                }
            }
            if (getBs == null) throw new IllegalStateException("bc handleBlockHit: getBlockState not found");
            // Walk back to `aload 3`
            AbstractInsnNode loadLevel = prevReal(getBs.getPrevious());
            while (loadLevel != null && !(loadLevel instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3)) {
                loadLevel = prevReal(loadLevel.getPrevious());
            }
            if (loadLevel == null) throw new IllegalStateException("bc handleBlockHit: level load not found");
            LabelNode ok = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/bettercombat/network/Packets$C2S_BlockHit", "pos",
                "()Lnet/minecraft/core/BlockPos;", false));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canPlayBlockHit",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/core/BlockPos;)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, ok));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(ok);
            guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mBlock.instructions.insertBefore(loadLevel, guard);
        }
        return true;
    }

    private static void replaceAllLevelsLookup(MethodNode mn, int playerVar, int levelVar) {
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (start == null && in instanceof MethodInsnNode mi && mi.name.equals("getAllLevels")) {
                start = prevReal(in.getPrevious());
            } else if (start != null && in instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == levelVar) {
                end = in;
                break;
            }
        }
        if (start == null || end == null) {
            throw new IllegalStateException("bc " + mn.name + ": getAllLevels block not found");
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, playerVar));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "level",
            "()Lnet/minecraft/server/level/ServerLevel;", false));
        repl.add(new VarInsnNode(Opcodes.ASTORE, levelVar));
        mn.instructions.insertBefore(start, repl);

        AbstractInsnNode cur = start;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == end) break;
            cur = nxt;
        }
    }

    // -----------------------------------------------------------------------
    // 6. Immersive-Vehicles: WrapperWorld#getEntitiesHostile use getEntitiesOfClass(Mob.class, ...)
    // -----------------------------------------------------------------------
    private static boolean patchIvWorld(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "getEntitiesHostile",
            "(Lminecrafttransportsimulator/mcinterface/IWrapperEntity;D)Ljava/util/List;");
        if (hasMethodCall(mn, "net/minecraft/world/level/Level", "getEntitiesOfClass",
            "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;")) {
            return false;
        }
        AbstractInsnNode getEntCall = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level")
                && mi.name.equals("getEntities")) {
                getEntCall = in;
                break;
            }
        }
        if (getEntCall == null) throw new IllegalStateException("iv getEntitiesHostile: getEntities not found");
        if (!apply) return true;

        // Replace `aload 5 (exclude); aload 5; getBoundingBox; dload 2; inflate; getEntities`
        // with `ldc Mob.class; aload 5; getBoundingBox; dload 2; inflate; getEntitiesOfClass`
        AbstractInsnNode loadExclude = null;
        for (AbstractInsnNode n = getEntCall; n != null; n = n.getPrevious()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 5) {
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (nxt instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 5) {
                    loadExclude = n;
                    break;
                }
            }
        }
        if (loadExclude == null) throw new IllegalStateException("iv getEntitiesHostile: exclude arg not found");
        mn.instructions.set(loadExclude, new LdcInsnNode(Type.getObjectType("net/minecraft/world/entity/Mob")));
        mn.instructions.set(getEntCall, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
            "getEntitiesOfClass", "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));

        // Skip entity == exclude (local 7 == local 5) right after `astore 7`
        AbstractInsnNode storeEnt = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 7) {
                storeEnt = in;
                break;
            }
        }
        if (storeEnt == null) throw new IllegalStateException("iv getEntitiesHostile: astore 7 not found");
        LabelNode continueLabel = null;
        for (AbstractInsnNode n = storeEnt.getNext(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                continueLabel = ji.label;
                break;
            }
        }
        if (continueLabel == null) throw new IllegalStateException("iv getEntitiesHostile: continue label not found");
        InsnList selfCheck = new InsnList();
        selfCheck.add(new VarInsnNode(Opcodes.ALOAD, 7));
        selfCheck.add(new VarInsnNode(Opcodes.ALOAD, 5));
        selfCheck.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, continueLabel));
        mn.instructions.insert(storeEnt, selfCheck);
        return true;
    }

    public static void main(String[] args) throws Exception {
        String key = args[0];
        String mode = args[1];
        Path inPath = Path.of(args[2]);
        boolean apply = mode.equals("apply");
        byte[] bytes = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        boolean changed = switch (key) {
            case "tacz_living" -> patchTaczLiving(cn, apply);
            case "tacz_holder" -> patchTaczDataHolder(cn, apply);
            case "tacz_synced" -> patchTaczSynced(cn, apply);
            case "tacz_event" -> patchTaczEvent(cn, apply);
            case "pb_sched" -> patchPbScheduler(cn, apply);
            case "jeg_pick" -> patchJegPick(cn, apply);
            case "jeg_diff" -> patchJegDiff(cn, apply);
            case "jeg_ff" -> patchJegFf(cn, apply);
            case "imm_proj" -> patchImmProj(cn, apply);
            case "bc_net" -> patchBcNet(cn, apply);
            case "iv_world" -> patchIvWorld(cn, apply);
            default -> throw new IllegalArgumentException("Unknown target key: " + key);
        };

        if (!apply) {
            if (changed) {
                System.out.println("NEEDS_PATCH");
                System.exit(1);
            }
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (!changed) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        byte[] out = writeAndVerify(cn);
        Files.write(Path.of(args[3]), out);
        System.out.println("PATCHED:" + out.length);
    }
}
"""


def compile_helper(tmp_dir: Path, asm_cp: str) -> tuple[str, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    src = tmp_dir / "Srvhh12CombatVehiclesPatcher.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    proc = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java, f"{asm_cp}{os.pathsep}{tmp_dir}"


def run_targets(java: str, cp: str, tmp_dir: Path, mods_dir: Path, check_only: bool) -> bool:
    # Group targets by JAR so each JAR is rewritten at most once atomically.
    by_jar: dict[str, list[tuple[str, str]]] = {}
    for key, jar_name, entry in TARGETS:
        by_jar.setdefault(jar_name, []).append((key, entry))

    all_ok = True
    for jar_name, entries in by_jar.items():
        jar_path = mods_dir / jar_name
        if not jar_path.is_file():
            raise FileNotFoundError(f"Missing target jar: {jar_path}")
        replacements: dict[str, bytes] = {}
        with zipfile.ZipFile(jar_path, "r") as zf:
            for key, entry in entries:
                in_cls = tmp_dir / f"{key}.in.class"
                out_cls = tmp_dir / f"{key}.out.class"
                in_cls.write_bytes(zf.read(entry))
                mode = "check" if check_only else "apply"
                cmd = [java, "-Xverify:all", "-cp", cp, "Srvhh12CombatVehiclesPatcher", key, mode, str(in_cls)]
                if not check_only:
                    cmd.append(str(out_cls))
                proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
                status = (proc.stdout or "").strip()
                if check_only:
                    if proc.returncode == 0 and status == "ALREADY_PATCHED":
                        print(f"[OK] {jar_name}: {entry} already patched")
                    elif proc.returncode == 1 and status == "NEEDS_PATCH":
                        print(f"[NEEDS_PATCH] {jar_name}: {entry}")
                        all_ok = False
                    else:
                        raise RuntimeError(f"Check failed on {jar_name} ({entry}): rc={proc.returncode}\n{proc.stdout}\n{proc.stderr}")
                else:
                    if proc.returncode != 0:
                        raise RuntimeError(f"Apply failed on {jar_name} ({entry}): rc={proc.returncode}\n{proc.stdout}\n{proc.stderr}")
                    if status == "ALREADY_PATCHED":
                        print(f"[SKIP] {jar_name}: {entry} already patched")
                    else:
                        replacements[entry] = out_cls.read_bytes()
                        print(f"[PATCHED] {jar_name}: {entry} ({status})")
        if not check_only and replacements:
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
    return all_ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Slice B-2 combat & vehicles server hotspot MC 26.4 patcher")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if all jars are patched, 1 otherwise")
    group.add_argument("--apply", action="store_true", help="Apply idempotent patches in-place atomically")
    parser.add_argument("mods_dir", type=Path, help="Directory containing the target mod jars")
    parser.add_argument("--asm-dir", type=str, default=None, help="Optional directory containing OW2 ASM 9 jars")
    args = parser.parse_args(argv)

    if not args.mods_dir.is_dir():
        print(f"ERROR: mods_dir not found: {args.mods_dir}", file=sys.stderr)
        return 2

    asm_cp = find_asm_classpath(args.asm_dir)
    tmp_dir = Path(tempfile.mkdtemp(prefix="srvhh12_combat_vehicles_"))
    try:
        java, cp = compile_helper(tmp_dir, asm_cp)
        ok = run_targets(java, cp, tmp_dir, args.mods_dir, check_only=args.check)
        return 0 if ok else 1
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
