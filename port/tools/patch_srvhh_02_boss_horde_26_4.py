#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Slice 2: Hostile Mob, Boss & Horde Hotspots (MC 26.4).

Patches 5 JARs (8 classes, 10 verified bug sites; zero COMPUTE_FRAMES):

  1. AlexsCaves-Suite-26.4.jar (2 classes, 2 sites):
     - P1 forced-chunk leak on entity removal:
       * `com/github/alexmodguy/alexscaves/server/entity/item/BeholderEyeEntity#remove(RemovalReason)V`
         Releases `TICKET_CONTROLLER` forced chunks (`loadChunksAround(false)`) before
         `broadcastEntityEvent`/`super.remove`, matching `NuclearExplosionEntity#remove`
         (prevents permanent forced-chunk leaks of up to 169 chunks when an eye is killed/discarded).
     - P1 Player strong-reference memory leak & pathfinding thread-safety:
       * `com/github/alexthe666/citadel/server/entity/pathfinding/raycoms/pathjobs/AbstractPathJob#<clinit>()V`
         Replaces `new HashMap<>()` for `trackingMap` (`Map<Player, UUID>`) with
         `Collections.synchronizedMap(new WeakHashMap<>())`.

  2. goety-3.2.3.jar (3 classes, 4 sites):
     - P0/P1 off-thread ServerLevel/RandomSource access (`ForkJoinPool.commonPool()`):
       * `com/Polarice3/Goety/common/entities/boss/Apostle#teleport()V`
       * `com/Polarice3/Goety/common/entities/boss/Apostle#teleportTowards(Entity)V`
         Replaces `CompletableFuture.supplyAsync(Supplier)` (which calls `this.apostleRandom`
         and `BlockFinder.canSeeBlock`/`SummonPosition` -> `Level.getBlockState` off-thread)
         with `oalgo$syncFuture(Supplier)` returning a completed future safely on the server thread.
       * `com/Polarice3/Goety/common/ritual/LocateRitual#isValid(...)Z`
         Replaces `CompletableFuture.supplyAsync(Supplier)` (which executes
         `ServerLevel.findNearestMapStructure` off-thread!) with `oalgo$syncFuture(Supplier)`.
     - P1 empty-dimension tick waste across 41 empty dimensions:
       * `com/Polarice3/Goety/common/events/ModEvents#onServerTick(LevelTickEvent$Post)V`
         Skips `IllagerSpawner.tick` and `WightSpawner.tick` when `serverLevel.players().isEmpty()`.

  3. macabre-26.4.jar (1 class, 2 sites):
     - P1 empty-dimension & idle per-tick `ServerLevel.getEntities(BLOCK_DISPLAY)` scan waste:
       * `com/curseforge/macabrefix/MacabreThrownRock`
         Adds `private static volatile long oalgo$activeUntilTick;` updated in `spawn(...)`
         to `Math.max(oalgo$activeUntilTick, level.getGameTime() + 200L)` and guards
         `onLevelTick(LevelTickEvent$Post)` to return immediately when `level.players().isEmpty()`
         or when idle past `oalgo$activeUntilTick` (with a 1-in-64-tick safety poll for rocks
         reloaded from disk).

  4. arphex-26.4.jar (1 class, 1 site):
     - P1 42x global-tick bug & `MapVariables` sync-dirty churn across all dimensions:
       * `net/arphex/procedures/WorldTickProcedure#onWorldTick(LevelTickEvent$Post)V`
         `WorldTickProcedure.execute` mutates purely global `MapVariables`
         (`tormentor_seal_limit`, `tormentor_countdown`, `messagesequence`,
         `ascend_cube_coord_list`, `slow_global_check_5s`). Guards `onWorldTick` to run only on
         server-side `Level.OVERWORLD`, stopping 42x countdown acceleration and 41x wasted ticks.

  5. Fuzs-Suite-26.4.jar (1 class, 1 site — `mutantmonsters`):
     - P1 hot-path allocation & full-world scan on every non-disk mutant spawn:
       * `fuzs/mutantmonsters/common/handler/SpawningPreventionHandler#onEntityJoin(...)EventResult`
         Replaces `StreamSupport.stream(level.getAllEntities().spliterator(), false).filter(...).count()`
         with a zero-allocation `for` loop that returns `EventResult.INTERRUPT` immediately once
         `count >= limit`.

Clean audit notes (no patch required):
  - `Cataclysm-Suite-26.4.jar`: No remaining unpatched leaks, off-thread world calls, or empty-dim
    tick waste beyond `patch_xhbh_combat_mobs_26_4.py` and `patch_w6_mobs_bosses_26_4.py`.
    `BoxOctree` recursion is bounded octree depth; boss `aiStep` only runs near players.
  - `mowziesmobs-26.4-1.8.2.jar`: Clean beyond `patch_w6_mobs_bosses_26_4.py` and
    `patch_bh_mowzies_particles_26_4.py`.
  - `crimson`/`hordes`: No standalone Hordes mod JAR in server mods; `mr_crimson_curse` is a
    datapack-only mod inside `Worldgen-Suite-26.4.jar`.

Usage:
  py port/tools/patch_srvhh_02_boss_horde_26_4.py --check <mods_dir>
  py port/tools/patch_srvhh_02_boss_horde_26_4.py --apply <mods_dir>
  py port/tools/patch_srvhh_02_boss_horde_26_4.py --self-test <mods_dir>
"""
from __future__ import annotations

import argparse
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
    write_zip_entry,
)

AC_JAR = "AlexsCaves-Suite-26.4.jar"
GOETY_JAR = "goety-3.2.3.jar"
MACABRE_JAR = "macabre-26.4.jar"
ARPHEX_JAR = "arphex-26.4.jar"
FUZS_JAR = "Fuzs-Suite-26.4.jar"

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSrvhh02BossHorde {
    static final String SYNC_FUTURE_NAME = "oalgo$syncFuture";
    static final String SYNC_FUTURE_DESC = "(Ljava/util/function/Supplier;)Ljava/util/concurrent/CompletableFuture;";
    static final String ACTIVE_UNTIL_FIELD = "oalgo$activeUntilTick";

    static void verifyBytes(String label, byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(new CheckClassAdapter(cn, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) return true;
        }
        return false;
    }

    static byte[] writeClass(ClassNode cn, String label) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(label, out);
        return out;
    }

    static boolean containsMethodCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode min
                && min.getOpcode() == opcode
                && min.owner.equals(owner)
                && min.name.equals(name)
                && min.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static int replaceMethodCall(MethodNode mn, int oldOp, String oldOwner, String oldName, String oldDesc,
                                 int newOp, String newOwner, String newName, String newDesc, boolean isItf) {
        int count = 0;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode min
                && min.getOpcode() == oldOp
                && min.owner.equals(oldOwner)
                && min.name.equals(oldName)
                && min.desc.equals(oldDesc)) {
                min.setOpcode(newOp);
                min.owner = newOwner;
                min.name = newName;
                min.desc = newDesc;
                min.itf = isItf;
                count++;
            }
        }
        return count;
    }

    static void addSyncFutureHelper(ClassNode cn) {
        if (findMethod(cn, SYNC_FUTURE_NAME, SYNC_FUTURE_DESC) != null) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            SYNC_FUTURE_NAME, SYNC_FUTURE_DESC,
            "<T:Ljava/lang/Object;>(Ljava/util/function/Supplier<TT;>;)Ljava/util/concurrent/CompletableFuture<TT;>;", null);
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/Throwable"));
        InsnList il = mn.instructions;
        il.add(lStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/CompletableFuture",
            "completedFuture", "(Ljava/lang/Object;)Ljava/util/concurrent/CompletableFuture;", false));
        il.add(lEnd);
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/function/Supplier"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/CompletableFuture",
            "completedFuture", "(Ljava/lang/Object;)Ljava/util/concurrent/CompletableFuture;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 1;
        cn.methods.add(mn);
    }

    // 1. AlexsCaves: BeholderEyeEntity#remove releases TICKET_CONTROLLER forced chunks
    static byte[] patchBeholderEye(ClassNode cn, String label) {
        MethodNode mn = findMethod(cn, "remove", "(Lnet/minecraft/world/entity/Entity$RemovalReason;)V");
        if (mn == null) throw new IllegalStateException("Missing BeholderEyeEntity#remove");
        if (containsMethodCall(mn, Opcodes.INVOKEVIRTUAL, cn.name, "loadChunksAround", "(Z)V")) {
            return null;
        }
        LabelNode lOrig = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lOrig));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "loadingChunks", "Z"));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lOrig));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new InsnNode(Opcodes.ICONST_0));
        pre.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "loadingChunks", "Z"));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new InsnNode(Opcodes.ICONST_0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "loadChunksAround", "(Z)V", false));
        pre.add(lOrig);
        pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insert(pre);
        return writeClass(cn, label);
    }

    // 2. AlexsCaves/Citadel: AbstractPathJob.trackingMap -> Collections.synchronizedMap(new WeakHashMap<>())
    static byte[] patchAbstractPathJob(ClassNode cn, String label) {
        MethodNode mn = findMethod(cn, "<clinit>", "()V");
        if (mn == null) throw new IllegalStateException("Missing AbstractPathJob#<clinit>");
        if (containsMethodCall(mn, Opcodes.INVOKESTATIC, "java/util/Collections",
                "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;")) {
            return null;
        }
        boolean patched = false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fin
                && fin.getOpcode() == Opcodes.PUTSTATIC
                && fin.owner.equals(cn.name)
                && fin.name.equals("trackingMap")
                && fin.desc.equals("Ljava/util/Map;")) {
                // Walk backwards to replace NEW HashMap & INVOKESPECIAL HashMap.<init>
                boolean foundNew = false, foundInit = false;
                for (AbstractInsnNode cur = fin.getPrevious(); cur != null; cur = cur.getPrevious()) {
                    if (!foundInit && cur instanceof MethodInsnNode min
                        && min.getOpcode() == Opcodes.INVOKESPECIAL
                        && min.owner.equals("java/util/HashMap")
                        && min.name.equals("<init>")
                        && min.desc.equals("()V")) {
                        min.owner = "java/util/WeakHashMap";
                        foundInit = true;
                    } else if (!foundNew && cur instanceof TypeInsnNode tin
                        && tin.getOpcode() == Opcodes.NEW
                        && tin.desc.equals("java/util/HashMap")) {
                        tin.desc = "java/util/WeakHashMap";
                        foundNew = true;
                        break;
                    }
                }
                if (!foundNew || !foundInit) {
                    throw new IllegalStateException("Unexpected AbstractPathJob#<clinit> bytecode for trackingMap");
                }
                mn.instructions.insertBefore(fin, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, "java/util/Collections",
                    "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException("Did not find PUTSTATIC trackingMap in AbstractPathJob#<clinit>");
        return writeClass(cn, label);
    }

    // 3. Goety: Apostle#teleport & teleportTowards -> sync on server thread
    static byte[] patchApostle(ClassNode cn, String label) {
        MethodNode m1 = findMethod(cn, "teleport", "()V");
        MethodNode m2 = findMethod(cn, "teleportTowards", "(Lnet/minecraft/world/entity/Entity;)V");
        if (m1 == null || m2 == null) throw new IllegalStateException("Missing Apostle teleport methods");
        boolean c1 = containsMethodCall(m1, Opcodes.INVOKESTATIC, "java/util/concurrent/CompletableFuture",
            "supplyAsync", "(Ljava/util/function/Supplier;)Ljava/util/concurrent/CompletableFuture;");
        boolean c2 = containsMethodCall(m2, Opcodes.INVOKESTATIC, "java/util/concurrent/CompletableFuture",
            "supplyAsync", "(Ljava/util/function/Supplier;)Ljava/util/concurrent/CompletableFuture;");
        if (!c1 && !c2 && findMethod(cn, SYNC_FUTURE_NAME, SYNC_FUTURE_DESC) != null) {
            return null;
        }
        addSyncFutureHelper(cn);
        int n = 0;
        n += replaceMethodCall(m1, Opcodes.INVOKESTATIC, "java/util/concurrent/CompletableFuture",
            "supplyAsync", "(Ljava/util/function/Supplier;)Ljava/util/concurrent/CompletableFuture;",
            Opcodes.INVOKESTATIC, cn.name, SYNC_FUTURE_NAME, SYNC_FUTURE_DESC, false);
        n += replaceMethodCall(m2, Opcodes.INVOKESTATIC, "java/util/concurrent/CompletableFuture",
            "supplyAsync", "(Ljava/util/function/Supplier;)Ljava/util/concurrent/CompletableFuture;",
            Opcodes.INVOKESTATIC, cn.name, SYNC_FUTURE_NAME, SYNC_FUTURE_DESC, false);
        if (n == 0) throw new IllegalStateException("Expected supplyAsync calls in Apostle");
        return writeClass(cn, label);
    }

    // 4. Goety: LocateRitual#isValid -> run findNearestMapStructure safely on server thread
    static byte[] patchLocateRitual(ClassNode cn, String label) {
        MethodNode mn = findMethod(cn, "isValid",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lcom/Polarice3/Goety/common/blocks/entities/DarkAltarBlockEntity;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;Ljava/util/List;)Z");
        if (mn == null) throw new IllegalStateException("Missing LocateRitual#isValid");
        boolean has = containsMethodCall(mn, Opcodes.INVOKESTATIC, "java/util/concurrent/CompletableFuture",
            "supplyAsync", "(Ljava/util/function/Supplier;)Ljava/util/concurrent/CompletableFuture;");
        if (!has && findMethod(cn, SYNC_FUTURE_NAME, SYNC_FUTURE_DESC) != null) {
            return null;
        }
        addSyncFutureHelper(cn);
        int n = replaceMethodCall(mn, Opcodes.INVOKESTATIC, "java/util/concurrent/CompletableFuture",
            "supplyAsync", "(Ljava/util/function/Supplier;)Ljava/util/concurrent/CompletableFuture;",
            Opcodes.INVOKESTATIC, cn.name, SYNC_FUTURE_NAME, SYNC_FUTURE_DESC, false);
        if (n == 0) throw new IllegalStateException("Expected supplyAsync call in LocateRitual#isValid");
        return writeClass(cn, label);
    }

    // 5. Goety: ModEvents#onServerTick skip empty dimensions
    static byte[] patchGoetyModEvents(ClassNode cn, String label) {
        MethodNode mn = findMethod(cn, "onServerTick", "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Post;)V");
        if (mn == null) throw new IllegalStateException("Missing ModEvents#onServerTick");
        if (containsMethodCall(mn, Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "players", "()Ljava/util/List;")) {
            return null;
        }
        LabelNode lRet = new LabelNode();
        LabelNode lOrig = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "players", "()Ljava/util/List;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lOrig));
        pre.add(lRet);
        pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lOrig);
        pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insert(pre);
        return writeClass(cn, label);
    }

    // 6. Macabre: MacabreThrownRock empty-dim + idle grace-window gate
    static byte[] patchMacabreThrownRock(ClassNode cn, String label) {
        MethodNode mSpawn = findMethod(cn, "spawn",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/phys/Vec3;FI)V");
        MethodNode mTick = findMethod(cn, "onLevelTick", "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Post;)V");
        if (mSpawn == null || mTick == null) throw new IllegalStateException("Missing MacabreThrownRock methods");
        if (hasField(cn, ACTIVE_UNTIL_FIELD, "J")) {
            return null;
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            ACTIVE_UNTIL_FIELD, "J", null, null));

        // Update oalgo$activeUntilTick before addFreshEntity in spawn()
        boolean spawnPatched = false;
        for (AbstractInsnNode insn : mSpawn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode min
                && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                && min.owner.equals("net/minecraft/server/level/ServerLevel")
                && min.name.equals("addFreshEntity")) {
                InsnList bump = new InsnList();
                bump.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, ACTIVE_UNTIL_FIELD, "J"));
                bump.add(new VarInsnNode(Opcodes.ALOAD, 0));
                bump.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                    "getGameTime", "()J", false));
                bump.add(new LdcInsnNode(200L));
                bump.add(new InsnNode(Opcodes.LADD));
                bump.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(JJ)J", false));
                bump.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, ACTIVE_UNTIL_FIELD, "J"));
                mSpawn.instructions.insertBefore(min, bump);
                spawnPatched = true;
                break;
            }
        }
        if (!spawnPatched) throw new IllegalStateException("Did not find addFreshEntity in MacabreThrownRock#spawn");

        // Guard onLevelTick: skip client, non-ServerLevel, empty dims, and idle dims (1/64 poll safety)
        LabelNode lRet = new LabelNode();
        LabelNode lOrig = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "players", "()Ljava/util/List;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
            "getGameTime", "()J", false));
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, ACTIVE_UNTIL_FIELD, "J"));
        pre.add(new InsnNode(Opcodes.LCMP));
        pre.add(new JumpInsnNode(Opcodes.IFLE, lOrig));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
            "getGameTime", "()J", false));
        pre.add(new LdcInsnNode(63L));
        pre.add(new InsnNode(Opcodes.LAND));
        pre.add(new InsnNode(Opcodes.LCONST_0));
        pre.add(new InsnNode(Opcodes.LCMP));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lOrig));
        pre.add(lRet);
        pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lOrig);
        pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mTick.instructions.insert(pre);
        return writeClass(cn, label);
    }

    // 7. Arphex: WorldTickProcedure#onWorldTick run only on server-side Level.OVERWORLD
    static byte[] patchArphexWorldTick(ClassNode cn, String label) {
        MethodNode mn = findMethod(cn, "onWorldTick", "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Post;)V");
        if (mn == null) throw new IllegalStateException("Missing WorldTickProcedure#onWorldTick");
        if (containsMethodCall(mn, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                "dimension", "()Lnet/minecraft/resources/ResourceKey;")) {
            return null;
        }
        LabelNode lRet = new LabelNode();
        LabelNode lOrig = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
            "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/Level",
            "OVERWORLD", "Lnet/minecraft/resources/ResourceKey;"));
        pre.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lOrig));
        pre.add(lRet);
        pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lOrig);
        pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insert(pre);
        return writeClass(cn, label);
    }

    // 8. Fuzs/MutantMonsters: SpawningPreventionHandler#onEntityJoin zero-alloc early-exit loop
    static byte[] patchMutantSpawning(ClassNode cn, String label) {
        String desc = "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/server/level/ServerLevel;ZLnet/minecraft/world/entity/EntitySpawnReason;)Lfuzs/puzzleslib/common/api/event/v1/core/EventResult;";
        MethodNode mn = findMethod(cn, "onEntityJoin", desc);
        if (mn == null) throw new IllegalStateException("Missing SpawningPreventionHandler#onEntityJoin");
        if (!containsMethodCall(mn, Opcodes.INVOKESTATIC, "java/util/stream/StreamSupport",
                "stream", "(Ljava/util/Spliterator;Z)Ljava/util/stream/Stream;")) {
            return null;
        }
        String er = "fuzs/puzzleslib/common/api/event/v1/core/EventResult";
        String erDesc = "L" + er + ";";
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;
        LabelNode lPass = new LabelNode();
        LabelNode lInterrupt = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();

        // if (isLoadedFromDisk) return PASS;
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNE, lPass));
        // EntityType<?> type = entity.getType();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity",
            "getType", "()Lnet/minecraft/world/entity/EntityType;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // int limit = SPAWN_LIMITS_PER_ENTITY_TYPE.getOrDefault(type, -1);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name,
            "SPAWN_LIMITS_PER_ENTITY_TYPE", "Lit/unimi/dsi/fastutil/objects/Object2IntMap;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Object2IntMap",
            "getOrDefault", "(Ljava/lang/Object;I)I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        // if (limit == -1) return PASS;
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lPass));
        // if (limit <= 0) return INTERRUPT;
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFLE, lInterrupt));
        // int count = 0; Iterator<Entity> it = level.getAllEntities().iterator();
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "getAllEntities", "()Ljava/lang/Iterable;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable",
            "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            "net/minecraft/world/entity/Entity",
            "net/minecraft/server/level/ServerLevel",
            Opcodes.INTEGER,
            "net/minecraft/world/entity/EntitySpawnReason",
            "net/minecraft/world/entity/EntityType",
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            "java/util/Iterator"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPass));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity",
            "getType", "()Lnet/minecraft/world/entity/EntityType;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNext));
        il.add(new IincInsnNode(6, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lInterrupt));
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lInterrupt);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/minecraft/world/entity/Entity",
            "net/minecraft/server/level/ServerLevel",
            Opcodes.INTEGER,
            "net/minecraft/world/entity/EntitySpawnReason"
        }, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, er, "INTERRUPT", erDesc));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lPass);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/minecraft/world/entity/Entity",
            "net/minecraft/server/level/ServerLevel",
            Opcodes.INTEGER,
            "net/minecraft/world/entity/EntitySpawnReason"
        }, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, er, "PASS", erDesc));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.maxStack = 3;
        mn.maxLocals = 8;
        return writeClass(cn, label);
    }

    static byte[] dispatch(String key, byte[] input) {
        ClassNode cn = new ClassNode();
        new ClassReader(input).accept(cn, 0);
        return switch (key) {
            case "beholder_eye" -> patchBeholderEye(cn, key);
            case "abstract_path_job" -> patchAbstractPathJob(cn, key);
            case "apostle" -> patchApostle(cn, key);
            case "locate_ritual" -> patchLocateRitual(cn, key);
            case "goety_mod_events" -> patchGoetyModEvents(cn, key);
            case "macabre_thrown_rock" -> patchMacabreThrownRock(cn, key);
            case "arphex_world_tick" -> patchArphexWorldTick(cn, key);
            case "mutant_spawning" -> patchMutantSpawning(cn, key);
            default -> throw new IllegalArgumentException("Unknown patch key: " + key);
        };
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        int need = 0;
        for (int i = 1; i < args.length; i += 3) {
            String key = args[i];
            Path inFile = Path.of(args[i + 1]);
            Path outFile = Path.of(args[i + 2]);
            byte[] input = Files.readAllBytes(inFile);
            byte[] output = dispatch(key, input);
            if (output != null) {
                need++;
                System.out.println((checkOnly ? "NEED_PATCH " : "PATCHED ") + key);
                if (!checkOnly) {
                    Files.write(outFile, output);
                }
            } else {
                System.out.println("ALREADY_PATCHED " + key);
            }
        }
        if (checkOnly && need > 0) {
            System.exit(1);
        }
    }
}
"""


def build_jobs() -> dict[str, list[tuple[str, str]]]:
    return {
        AC_JAR: [
            ("beholder_eye", "com/github/alexmodguy/alexscaves/server/entity/item/BeholderEyeEntity.class"),
            ("abstract_path_job", "com/github/alexthe666/citadel/server/entity/pathfinding/raycoms/pathjobs/AbstractPathJob.class"),
        ],
        GOETY_JAR: [
            ("apostle", "com/Polarice3/Goety/common/entities/boss/Apostle.class"),
            ("locate_ritual", "com/Polarice3/Goety/common/ritual/LocateRitual.class"),
            ("goety_mod_events", "com/Polarice3/Goety/common/events/ModEvents.class"),
        ],
        MACABRE_JAR: [
            ("macabre_thrown_rock", "com/curseforge/macabrefix/MacabreThrownRock.class"),
        ],
        ARPHEX_JAR: [
            ("arphex_world_tick", "net/arphex/procedures/WorldTickProcedure.class"),
        ],
        FUZS_JAR: [
            ("mutant_spawning", "fuzs/mutantmonsters/common/handler/SpawningPreventionHandler.class"),
        ],
    }


def apply_jar_updates(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp = jar_path.with_name(jar_path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    data = updates.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    write_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp)
        atomic_replace(tmp, jar_path)
    except BaseException:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise


def run_patcher(mods_dir: Path, check_only: bool) -> int:
    jobs = build_jobs()
    asm_cp = ";".join(str(p) for p in find_asm_paths()) if sys.platform == "win32" else ":".join(str(p) for p in find_asm_paths())
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="srvhh02_") as td:
        work = Path(td)
        src = work / "PatchSrvhh02BossHorde.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        comp = subprocess.run([javac, "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            sys.stderr.write(comp.stderr)
            return comp.returncode

        cli_args: list[str] = ["--check" if check_only else "--apply"]
        outputs: list[tuple[str, str, Path]] = []
        for jar_name, entries in jobs.items():
            jar_path = mods_dir / jar_name
            if not jar_path.is_file():
                print(f"MISSING {jar_path}", file=sys.stderr)
                return 2
            with zipfile.ZipFile(jar_path, "r") as zf:
                for key, cls in entries:
                    in_file = work / f"{key}.in.class"
                    out_file = work / f"{key}.out.class"
                    in_file.write_bytes(zf.read(cls))
                    cli_args.extend([key, str(in_file), str(out_file)])
                    outputs.append((jar_name, cls, out_file))

        sep = ";" if sys.platform == "win32" else ":"
        run = subprocess.run(
            [java, "-Xverify:all", "-cp", f"{work}{sep}{asm_cp}", "PatchSrvhh02BossHorde", *cli_args],
            capture_output=True,
            text=True,
        )
        if run.stdout:
            sys.stdout.write(run.stdout)
        if run.stderr:
            sys.stderr.write(run.stderr)
        if run.returncode != 0:
            return run.returncode

        if not check_only:
            by_jar: dict[str, dict[str, bytes]] = {}
            for jar_name, cls, out_file in outputs:
                if out_file.exists():
                    by_jar.setdefault(jar_name, {})[cls] = out_file.read_bytes()
            for jar_name, updates in by_jar.items():
                jar_path = mods_dir / jar_name
                apply_jar_updates(jar_path, updates)
                verify_zip_integrity(jar_path)
                print(f"WROTE {jar_name}: {len(updates)} class(es), sha256={sha256_file(jar_path)}")
        return 0


def self_test(mods_dir: Path) -> int:
    jobs = build_jobs()
    with tempfile.TemporaryDirectory(prefix="srvhh02_st_") as td:
        d1 = Path(td) / "run1"
        d2 = Path(td) / "run2"
        d1.mkdir()
        d2.mkdir()
        orig_stored: dict[str, dict[str, tuple[int, int]]] = {}
        for jar_name in jobs:
            src_jar = mods_dir / jar_name
            shutil.copy2(src_jar, d1 / jar_name)
            shutil.copy2(src_jar, d2 / jar_name)
            with zipfile.ZipFile(src_jar, "r") as zf:
                orig_stored[jar_name] = {
                    zi.filename: (zi.CRC, zi.file_size)
                    for zi in zf.infolist()
                    if zi.compress_type == zipfile.ZIP_STORED and not is_signature_entry(zi.filename)
                }

        rc_pre = run_patcher(d1, check_only=True)
        rc1 = run_patcher(d1, check_only=False)
        if rc1 != 0:
            return rc1
        hashes1 = {j: sha256_file(d1 / j) for j in jobs}
        rc_post = run_patcher(d1, check_only=True)
        rc2 = run_patcher(d1, check_only=False)
        hashes1_idem = {j: sha256_file(d1 / j) for j in jobs}
        rc3 = run_patcher(d2, check_only=False)
        hashes2 = {j: sha256_file(d2 / j) for j in jobs}

        zip_ok = True
        stored_total = 0
        for jar_name in jobs:
            p = d1 / jar_name
            with zipfile.ZipFile(p, "r") as zf:
                if zf.testzip() is not None:
                    print(f"FAIL testzip() on {jar_name}", file=sys.stderr)
                    zip_ok = False
                names = zf.namelist()
                if len(names) != len(set(names)):
                    print(f"FAIL duplicate ZIP entries in {jar_name}", file=sys.stderr)
                    zip_ok = False
                info_map = {zi.filename: zi for zi in zf.infolist()}
                for fname, (crc, sz) in orig_stored[jar_name].items():
                    zi = info_map.get(fname)
                    if zi is None or zi.compress_type != zipfile.ZIP_STORED or zi.CRC != crc or zi.file_size != sz:
                        print(f"FAIL ZIP_STORED mismatch in {jar_name}!{fname}", file=sys.stderr)
                        zip_ok = False
                    stored_total += 1

        ok = (
            rc_pre == 1
            and rc_post == 0
            and rc2 == 0
            and rc3 == 0
            and hashes1 == hashes1_idem
            and hashes1 == hashes2
            and zip_ok
        )
        print(
            f"SELF_TEST pre_rc={rc_pre} post_rc={rc_post} IDEM={hashes1 == hashes1_idem} "
            f"DET={hashes1 == hashes2} ZIP_OK={zip_ok} STORED_CHECKED={stored_total} OK={ok}"
        )
        for j in jobs:
            print(f"  {j}: {hashes1[j]}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("mods_dir", type=Path, help="Directory containing the target mod JARs")
    args = ap.parse_args()
    if args.check:
        return run_patcher(args.mods_dir, check_only=True)
    if args.apply:
        return run_patcher(args.mods_dir, check_only=False)
    return self_test(args.mods_dir)


if __name__ == "__main__":
    raise SystemExit(main())
