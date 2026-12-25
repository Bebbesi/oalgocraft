#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for TwilightForest-Suite-26.4.jar
mob AI, boss phase, progression, and tick-loop performance bugs (MC 26.4).

Summary of fixes (all verified against MC 26.4.0.32-beta & NeoForge 26.4.0.32-beta):

Correctness / Crash / Boss & Mob AI fixes:
  1. YetiRampageGoal.tick: set position & owner on spawned rampage IceBombs
     (previously spawned at world origin (0, 0, 0) instead of at the Alpha Yeti).
  2. NoClipMoveControl.tick: guard distSq < 1e-4 before dividing (prevents NaN
     velocity corrupting Ur-Ghast, Knight Phantom, and Wraith).
  3. HoverSummonGoal.tick & HoverThenDropGoal.tick: guard distanceDesired <= 1e-4
     before dividing (prevents NaN velocity on Snow Queen; keeps gravity offset).
  4. UrGhast.spawnMinionGhastsAt: only increment spawns on successful
     checkSpawnRules() so tantrum gets all 24 tries to summon up to 6 ghastlings.
  5. UrGhastAttackGoal & GhastguardAttackGoal: guard null target in tick() and
     spitFireball() to prevent NPE when target clears mid-tick (e.g. Ghast Trap).
  6. WinterWolf.canSpawnHere: fix && / || precedence so Peaceful mode cannot
     bypass the difficulty check via isDarkEnoughToSpawn().
  7. EntityUtil.properlyApplyCustomDamageSource: fix setLastHurtMob(entity) ->
     setLastHurtMob(victim).
  8. IBossLootBuffer.saveDropsIntoBoss: eliminate double table.getRandomItems()
     roll so overflow drops come from the exact same roll stored in the chest.
  9. HydraHeadContainer.setHeadFacing: fix inverted head 2 BITE_READY yaw clamp
     (60/90 -> 90/60, mirroring head 1's -60/-90).
 10. HydraHeadContainer.executeAttacks: guard (ServerPlayer) casts with
     instanceof ServerPlayer so FakePlayers cannot crash the server.
 11. Naga.setSegmentsPerHealth: guard newSegments > 0 before dividing 12.0F /
     newSegments (prevents +Infinity MOVEMENT_SPEED attribute modifier on death).
 12. BaseTFBoss.die: still mark structure conquered when MOB_DROPS is false
     (skipping Lich shadow clones and KnightPhantom, which handles its own).
 13. AvoidAnyEntityGoal.canUse: flee from avoidTarget.position() instead of
     entity.position() (fixes Redcaps/BlockChainGoblins fleeing primed TNT).
 14. ChargeAttackGoal.canContinueToUse & tick: guard chargeTarget != null &&
     chargeTarget.isAlive() so chargers stop attacking dead/removed targets.
 15. EntityEvents.onCasketBreak: fix !isAdmin || !isOwner -> !isAdmin && !isOwner.
 16. EntityEvents.adjustEntityHealthInMultiplayerFights: heal mob to its new
     scaled max health after adding group_health_boost on spawn.

Tick-Loop Performance Optimizations (zero gameplay behavior change):
 17. OalgoMobAiUtil (new helper class): zero-alloc LevelChunkSection palette
     pre-check (getChunkNow + hasOnlyAir + maybeHas).
 18. RedcapBaseGoal.findBlockTNTNearby: section-palette pre-check + MutableBlockPos
     loop (eliminates 4,913 getBlockState + BlockPos allocs per 2 ticks per Redcap).
 19. CubeMoveToRedstoneSymbolsGoal.searchForRedstoneSymbol: section-palette
     pre-check preserving OalgoDirCache.DIRECTIONS in isRedstoneSymbol.
 20. Lich.turnNearbyCandles & lightNearbyCandles: section-palette pre-check
     (skips >95% of 30k/tick & 288k-block scans).
 21. Lich.countMyMinions: replace Stream/Lambda with zero-alloc indexed loop.
 22. LichPopMobsGoal.canUse: throttle 65x33x65 Mob + LOS scan to tickCount % 10 == 0.
 23. LichMinion.aiStep: guard findNewMaster() with !level().isClientSide() (master
     is never synced to client, so client scanned 65x33x65 every tick per minion).
 24. Hydra.secondaryAttacks & findSecondaryTarget: skip 41x41x41 scan when no
     head 1..6 is idle; replace Stream/Comparator with zero-alloc loop.
 25. KnightPhantom.customServerAiStep: throttle 128x128x128 boss-bar entity scan
     to tickCount % 5 == 0.
 26. Kobold$SeekBreadGoal: cache target ItemEntity from canUse() for start()/tick()
     instead of re-scanning 17x17x17 every tick.
 27. UrGhastFlightGoal.canUse: only rebuild/shuffle pointsToVisit when empty.
 28. EntityEvents.stopEndermenFromGrabbingBlocksInTF: skip on client side.

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter(COMPUTE_MAXS) with
explicit F_FULL FrameNodes (never COMPUTE_FRAMES), verified with
CheckClassAdapter + BasicVerifier + javap -p -c -v.

Usage:
  python patch_swarm_v23_tf_mob_ai_26_4.py --check <jar>
  python patch_swarm_v23_tf_mob_ai_26_4.py --apply <jar>
  python patch_swarm_v23_tf_mob_ai_26_4.py --self-test <jar>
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
    find_asm_classpath,
    find_java_tool,
    find_java_tools,
    sha256_file,
    verify_zip_integrity,
)

FIXED_DATE_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = [
    "twilightforest/util/OalgoMobAiUtil.class",
    "twilightforest/entity/ai/goal/YetiRampageGoal.class",
    "twilightforest/entity/ai/control/NoClipMoveControl.class",
    "twilightforest/entity/ai/goal/HoverSummonGoal.class",
    "twilightforest/entity/ai/goal/HoverThenDropGoal.class",
    "twilightforest/entity/boss/UrGhast.class",
    "twilightforest/entity/ai/goal/UrGhastAttackGoal.class",
    "twilightforest/entity/ai/goal/GhastguardAttackGoal.class",
    "twilightforest/entity/monster/WinterWolf.class",
    "twilightforest/util/entities/EntityUtil.class",
    "twilightforest/entity/boss/IBossLootBuffer.class",
    "twilightforest/entity/boss/HydraHeadContainer.class",
    "twilightforest/entity/boss/Hydra.class",
    "twilightforest/entity/boss/Naga.class",
    "twilightforest/entity/boss/BaseTFBoss.class",
    "twilightforest/entity/boss/KnightPhantom.class",
    "twilightforest/entity/ai/goal/AvoidAnyEntityGoal.class",
    "twilightforest/entity/ai/goal/ChargeAttackGoal.class",
    "twilightforest/entity/ai/goal/RedcapBaseGoal.class",
    "twilightforest/entity/ai/goal/CubeMoveToRedstoneSymbolsGoal.class",
    "twilightforest/entity/boss/Lich.class",
    "twilightforest/entity/ai/goal/LichPopMobsGoal.class",
    "twilightforest/entity/monster/LichMinion.class",
    "twilightforest/entity/monster/Kobold$SeekBreadGoal.class",
    "twilightforest/entity/ai/goal/UrGhastFlightGoal.class",
    "twilightforest/events/EntityEvents.class",
]

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchTfMobAi {
    private static final String HELPER_INTERNAL = "twilightforest/util/OalgoMobAiUtil";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String MUTABLE_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String PREDICATE = "java/util/function/Predicate";
    private static final String LMF_DESC = "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;";
    private static final String MARKER_PREFIX = "oalgo$";

    private static final Handle LMF = new Handle(
        Opcodes.H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        LMF_DESC,
        false
    );

    private static ClassNode readClass(byte[] data) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static void normalizeFramesToFull(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn && fn.type == Opcodes.F_NEW) {
                    fn.type = Opcodes.F_FULL;
                }
            }
        }
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        normalizeFramesToFull(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // 1) CheckClassAdapter structural check
        ClassReader cr = new ClassReader(out);
        ClassNode chk = new ClassNode();
        cr.accept(new CheckClassAdapter(chk, false), ClassReader.EXPAND_FRAMES);

        // 2) BasicVerifier dataflow / type / stack / frame check on every method
        for (MethodNode mn : chk.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(chk.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + chk.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    private static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static MethodNode findOrCreateClinit(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) return mn;
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
        return mn;
    }

    private static void prependStaticPredicateField(ClassNode cn, String fieldName, String predMethodName) {
        if (!hasField(cn, fieldName)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                fieldName,
                "L" + PREDICATE + ";",
                "L" + PREDICATE + "<L" + BLOCK_STATE + ";>;",
                null
            ));
        }
        MethodNode clinit = findOrCreateClinit(cn);
        InsnList init = new InsnList();
        init.add(new InvokeDynamicInsnNode(
            "test",
            "()L" + PREDICATE + ";",
            LMF,
            Type.getType("(Ljava/lang/Object;)Z"),
            new Handle(Opcodes.H_INVOKESTATIC, cn.name, predMethodName, "(L" + BLOCK_STATE + ";)Z", false),
            Type.getType("(L" + BLOCK_STATE + ";)Z")
        ));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "L" + PREDICATE + ";"));
        clinit.instructions.insert(init);
    }

    private static FrameNode fullFrame(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_FULL, locals.length, locals, stack.length, stack);
    }

    // Check if an existing FrameNode is already attached at the same bytecode offset (ignoring Label/LineNumber)
    private static boolean hasFrameAt(AbstractInsnNode insn) {
        for (AbstractInsnNode p = insn.getNext(); p != null; p = p.getNext()) {
            if (p instanceof LineNumberNode || p instanceof LabelNode) continue;
            if (p instanceof FrameNode) return true;
            break;
        }
        for (AbstractInsnNode p = insn.getPrevious(); p != null; p = p.getPrevious()) {
            if (p instanceof LineNumberNode || p instanceof LabelNode) continue;
            if (p instanceof FrameNode) return true;
            break;
        }
        return false;
    }

    // Insert frame at label only if no frame is already present there
    private static void ensureFrame(InsnList list, LabelNode lbl, Object[] locals, Object[] stack) {
        if (!hasFrameAt(lbl)) {
            list.insert(lbl, fullFrame(locals, stack));
        }
    }

    // Recompute exact frame locals+stack at instruction target using BasicInterpreter is not
    // needed because every anchor below is a known entry or verified point.

    // ------------------------------------------------------------------
    // 1. NEW HELPER: twilightforest/util/OalgoMobAiUtil
    // ------------------------------------------------------------------
    private static byte[] buildHelperClass() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER_INTERNAL;
        cn.superName = "java/lang/Object";

        // private OalgoMobAiUtil() {}
        MethodNode ctor = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(ctor);

        // public static boolean hasBlockInSections(Level level, int minX, int minY, int minZ,
        //                                          int maxX, int maxY, int maxZ,
        //                                          Predicate<BlockState> pred, boolean failOpenOnUnloaded)
        // Locals: 0=level, 1=minX, 2=minY, 3=minZ, 4=maxX, 5=maxY, 6=maxZ, 7=pred, 8=failOpen,
        //         9=minCX, 10=maxCX, 11=minCZ, 12=maxCZ, 13=minSY, 14=maxSY, 15=totalSec,
        //         16=chunkSource, 17=cx, 18=cz, 19=chunk, 20=sections, 21=sy, 22=sec
        String desc = "(L" + LEVEL + ";IIIIIIL" + PREDICATE + ";Z)Z";
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "hasBlockInSections", desc, null, null);
        InsnList il = m.instructions;

        LabelNode lMinOk = new LabelNode();
        LabelNode lMaxOk = new LabelNode();
        LabelNode lCxLoop = new LabelNode();
        LabelNode lCxEnd = new LabelNode();
        LabelNode lCzLoop = new LabelNode();
        LabelNode lCzNext = new LabelNode();
        LabelNode lCzEnd = new LabelNode();
        LabelNode lHaveChunk = new LabelNode();
        LabelNode lSyLoop = new LabelNode();
        LabelNode lSyNext = new LabelNode();
        LabelNode lSyEnd = new LabelNode();

        String chunkSourceCls = "net/minecraft/world/level/chunk/ChunkSource";
        String levelChunkCls = "net/minecraft/world/level/chunk/LevelChunk";
        String secCls = "net/minecraft/world/level/chunk/LevelChunkSection";
        String secArrDesc = "[L" + secCls + ";";

        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));

        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getSectionIndex", "(I)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getSectionIndex", "(I)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getSectionsCount", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));

        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IFGE, lMinOk));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));

        il.add(lMinOk);
        il.add(fullFrame(new Object[] {
            LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, PREDICATE, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, new Object[] {}));

        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lMaxOk));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));

        il.add(lMaxOk);
        il.add(fullFrame(new Object[] {
            LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, PREDICATE, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, new Object[] {}));

        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCxEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getChunkSource", "()L" + chunkSourceCls + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 16));

        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ISTORE, 17));

        il.add(lCxLoop);
        il.add(fullFrame(new Object[] {
            LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, PREDICATE, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            chunkSourceCls, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCxEnd));

        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ISTORE, 18));

        il.add(lCzLoop);
        il.add(fullFrame(new Object[] {
            LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, PREDICATE, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            chunkSourceCls, Opcodes.INTEGER, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 18));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCzEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new VarInsnNode(Opcodes.ILOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chunkSourceCls, "getChunkNow", "(II)L" + levelChunkCls + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 19));

        il.add(new VarInsnNode(Opcodes.ALOAD, 19));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveChunk));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCzNext));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lHaveChunk);
        il.add(fullFrame(new Object[] {
            LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, PREDICATE, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            chunkSourceCls, Opcodes.INTEGER, Opcodes.INTEGER, levelChunkCls
        }, new Object[] {}));

        il.add(new VarInsnNode(Opcodes.ALOAD, 19));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, levelChunkCls, "getSections", "()" + secArrDesc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 20));

        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ISTORE, 21));

        il.add(lSyLoop);
        il.add(fullFrame(new Object[] {
            LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, PREDICATE, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            chunkSourceCls, Opcodes.INTEGER, Opcodes.INTEGER, levelChunkCls, secArrDesc, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lSyEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 20));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 22));

        il.add(new VarInsnNode(Opcodes.ALOAD, 22));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSyNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, secCls, "hasOnlyAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lSyNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 22));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, secCls, "maybeHas", "(L" + PREDICATE + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSyNext));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lSyNext);
        il.add(fullFrame(new Object[] {
            LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, PREDICATE, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            chunkSourceCls, Opcodes.INTEGER, Opcodes.INTEGER, levelChunkCls, secArrDesc, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new IincInsnNode(21, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSyLoop));

        il.add(lSyEnd);
        il.add(lCzNext);
        il.add(fullFrame(new Object[] {
            LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, PREDICATE, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            chunkSourceCls, Opcodes.INTEGER, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new IincInsnNode(18, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCzLoop));

        il.add(lCzEnd);
        il.add(fullFrame(new Object[] {
            LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, PREDICATE, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            chunkSourceCls, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new IincInsnNode(17, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCxLoop));

        il.add(lCxEnd);
        il.add(fullFrame(new Object[] {
            LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, PREDICATE, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        cn.methods.add(m);
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 2. YetiRampageGoal.tick: setPos & setOwner on spawned IceBomb
    // ------------------------------------------------------------------
    private static byte[] patchYetiRampageGoal(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasMethod(cn, MARKER_PREFIX + "yetiBombInit")) return null;
        MethodNode mn = findMethod(cn, "tick", "()V");
        MethodInsnNode shootCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "twilightforest/entity/projectile/IceBomb".equals(mi.owner)
                    && "shoot".equals(mi.name)
                    && "(DDDFF)V".equals(mi.desc)) {
                shootCall = mi;
                break;
            }
        }
        if (shootCall == null) throw new IllegalStateException("Missing IceBomb.shoot in YetiRampageGoal.tick");
        if (checkOnly) return new byte[0];

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            MARKER_PREFIX + "yetiBombInit",
            "(Ltwilightforest/entity/projectile/IceBomb;Ltwilightforest/entity/boss/AlphaYeti;)V",
            null,
            null
        );
        InsnList hi = helper.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "twilightforest/entity/boss/AlphaYeti", "getX", "()D", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "twilightforest/entity/boss/AlphaYeti", "getY", "()D", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "twilightforest/entity/boss/AlphaYeti", "getBbHeight", "()F", false));
        hi.add(new InsnNode(Opcodes.F2D));
        hi.add(new LdcInsnNode(0.5D));
        hi.add(new InsnNode(Opcodes.DMUL));
        hi.add(new InsnNode(Opcodes.DADD));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "twilightforest/entity/boss/AlphaYeti", "getZ", "()D", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "twilightforest/entity/projectile/IceBomb", "setPos", "(DDD)V", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "twilightforest/entity/projectile/IceBomb", "setOwner", "(Lnet/minecraft/world/entity/Entity;)V", false));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        // IceBomb is stored in local 1 right after `new IceBomb(...); astore 1`
        AbstractInsnNode insertAfter = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 1) {
                AbstractInsnNode prev = vi.getPrevious();
                if (prev instanceof MethodInsnNode mi
                        && "twilightforest/entity/projectile/IceBomb".equals(mi.owner)
                        && "<init>".equals(mi.name)) {
                    insertAfter = vi;
                    break;
                }
            }
        }
        if (insertAfter == null) throw new IllegalStateException("Missing IceBomb astore 1 in YetiRampageGoal.tick");
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new FieldInsnNode(Opcodes.GETFIELD, "twilightforest/entity/ai/goal/YetiRampageGoal", "yeti", "Ltwilightforest/entity/boss/AlphaYeti;"));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper.name, helper.desc, false));
        mn.instructions.insert(insertAfter, call);
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 3. NoClipMoveControl.tick: guard distSq < 1e-4 before dividing
    // ------------------------------------------------------------------
    private static byte[] patchNoClipMoveControl(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "noClipGuard")) return null;
        MethodNode mn = findMethod(cn, "tick", "()V");
        MethodInsnNode sqrtCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/util/Mth".equals(mi.owner)
                    && "sqrt".equals(mi.name)
                    && "(F)F".equals(mi.desc)) {
                sqrtCall = mi;
                break;
            }
        }
        if (sqrtCall == null) throw new IllegalStateException("Missing Mth.sqrt in NoClipMoveControl.tick");
        AbstractInsnNode dload7 = sqrtCall.getPrevious().getPrevious();
        if (!(dload7 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.DLOAD && vi.var == 7)) {
            throw new IllegalStateException("Unexpected instruction before Mth.sqrt in NoClipMoveControl.tick");
        }
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "noClipGuard", "Z", null, Integer.valueOf(1)));

        LabelNode lProceed = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.DLOAD, 7));
        guard.add(new LdcInsnNode(1.0E-4D));
        guard.add(new InsnNode(Opcodes.DCMPL));
        guard.add(new JumpInsnNode(Opcodes.IFGE, lProceed));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/ai/control/MoveControl$Operation", "WAIT", "Lnet/minecraft/world/entity/ai/control/MoveControl$Operation;"));
        guard.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "operation", "Lnet/minecraft/world/entity/ai/control/MoveControl$Operation;"));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lProceed);
        guard.add(fullFrame(new Object[] {
            cn.name, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE
        }, new Object[] {}));
        mn.instructions.insertBefore(dload7, guard);
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 4 & 5. HoverSummonGoal / HoverThenDropGoal: guard distanceDesired <= 1e-4
    // ------------------------------------------------------------------
    private static byte[] patchHoverGoalDivZero(byte[] data, boolean checkOnly, String marker, int distVar, int xVar, int yVar, int zVar, Object[] locals) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + marker)) return null;
        MethodNode mn = findMethod(cn, "tick", "()V");
        MethodInsnNode sqrtCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/util/Mth".equals(mi.owner)
                    && "sqrt".equals(mi.name)
                    && "(F)F".equals(mi.desc)) {
                sqrtCall = mi;
                break;
            }
        }
        if (sqrtCall == null) throw new IllegalStateException("Missing Mth.sqrt in " + cn.name + ".tick");
        // Find `dstore distVar` right after Mth.sqrt; f2d; dstore distVar
        AbstractInsnNode dstoreDist = sqrtCall.getNext().getNext();
        if (!(dstoreDist instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.DSTORE && vi.var == distVar)) {
            throw new IllegalStateException("Unexpected dstore after Mth.sqrt in " + cn.name + ".tick");
        }
        // Find the `push(DDD)V` call after dstoreDist
        MethodInsnNode pushCall = null;
        for (AbstractInsnNode n = dstoreDist.getNext(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "twilightforest/entity/boss/SnowQueen".equals(mi.owner)
                    && "push".equals(mi.name)
                    && "(DDD)V".equals(mi.desc)) {
                pushCall = mi;
                break;
            }
        }
        if (pushCall == null) throw new IllegalStateException("Missing SnowQueen.push in " + cn.name + ".tick");
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + marker, "Z", null, Integer.valueOf(1)));

        Object[] postLocals = Arrays.copyOf(locals, locals.length + 3);
        postLocals[locals.length] = Opcodes.DOUBLE;
        postLocals[locals.length + 1] = Opcodes.DOUBLE;
        postLocals[locals.length + 2] = Opcodes.DOUBLE;

        LabelNode lNormal = new LabelNode();
        LabelNode lAfterPush = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.DLOAD, distVar));
        guard.add(new LdcInsnNode(1.0E-4D));
        guard.add(new InsnNode(Opcodes.DCMPL));
        guard.add(new JumpInsnNode(Opcodes.IFGT, lNormal));
        // Initialize velX=0.0, velY=0.05, velZ=0.0 so downstream frames stay type-consistent
        guard.add(new InsnNode(Opcodes.DCONST_0));
        guard.add(new VarInsnNode(Opcodes.DSTORE, xVar));
        guard.add(new LdcInsnNode(0.05D));
        guard.add(new VarInsnNode(Opcodes.DSTORE, yVar));
        guard.add(new InsnNode(Opcodes.DCONST_0));
        guard.add(new VarInsnNode(Opcodes.DSTORE, zVar));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "attacker", "Lnet/minecraft/world/entity/Mob;"));
        guard.add(new TypeInsnNode(Opcodes.CHECKCAST, "twilightforest/entity/boss/SnowQueen"));
        guard.add(new VarInsnNode(Opcodes.DLOAD, xVar));
        guard.add(new VarInsnNode(Opcodes.DLOAD, yVar));
        guard.add(new VarInsnNode(Opcodes.DLOAD, zVar));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "twilightforest/entity/boss/SnowQueen", "push", "(DDD)V", false));
        guard.add(new JumpInsnNode(Opcodes.GOTO, lAfterPush));
        guard.add(lNormal);
        guard.add(fullFrame(locals, new Object[] {}));
        mn.instructions.insert(dstoreDist, guard);

        mn.instructions.insert(pushCall, lAfterPush);
        ensureFrame(mn.instructions, lAfterPush, postLocals, new Object[] {});
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 6. UrGhast.spawnMinionGhastsAt: move ++spawns inside checkSpawnRules
    // ------------------------------------------------------------------
    private static byte[] patchUrGhast(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "spawnFix")) return null;
        MethodNode mn = findMethod(cn, "spawnMinionGhastsAt", "(Lnet/minecraft/server/level/ServerLevel;III)V");
        JumpInsnNode checkJump = null;
        IincInsnNode loopInc = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "twilightforest/entity/monster/CarminiteGhastling".equals(mi.owner)
                    && "checkSpawnRules".equals(mi.name)) {
                if (mi.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    checkJump = ji;
                }
            }
            if (n instanceof IincInsnNode ii && ii.var == 11 && ii.incr == 1) {
                loopInc = ii;
            }
        }
        if (checkJump == null || loopInc == null) {
            throw new IllegalStateException("Missing expected anchor in UrGhast.spawnMinionGhastsAt");
        }
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "spawnFix", "Z", null, Integer.valueOf(1)));

        LabelNode lLoopInc = new LabelNode();
        mn.instructions.insertBefore(loopInc, lLoopInc);
        // Copy frame from checkJump.label if present to lLoopInc (same locals, empty stack)
        AbstractInsnNode target = checkJump.label;
        Object[] locals = new Object[] {
            "twilightforest/entity/boss/UrGhast",
            "net/minecraft/server/level/ServerLevel",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/world/entity/LightningBolt",
            Opcodes.INTEGER,
            "twilightforest/entity/monster/CarminiteGhastling",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE
        };
        ensureFrame(mn.instructions, lLoopInc, locals, new Object[] {});
        checkJump.label = lLoopInc;
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 7 & 8. UrGhastAttackGoal / GhastguardAttackGoal: null target guards
    // ------------------------------------------------------------------
    private static byte[] patchGhastAttackGoal(byte[] data, boolean checkOnly, String mobCls, String fieldName) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "nullTargetGuard")) return null;
        MethodNode tick = findMethod(cn, "tick", "()V");
        MethodNode spit = findMethod(cn, "spitFireball", "()V");
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "nullTargetGuard", "Z", null, Integer.valueOf(1)));

        for (MethodNode mn : new MethodNode[] { tick, spit }) {
            LabelNode lOk = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, fieldName, "L" + mobCls + ";"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mobCls, "getTarget", "()Lnet/minecraft/world/entity/LivingEntity;", false));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lOk);
            guard.add(fullFrame(new Object[] { cn.name }, new Object[] {}));
            mn.instructions.insert(guard);
        }
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 9. WinterWolf.canSpawnHere: fix && / || precedence for PEACEFUL
    // ------------------------------------------------------------------
    private static byte[] patchWinterWolf(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "peacefulFix")) return null;
        MethodNode mn = findMethod(
            cn,
            "canSpawnHere",
            "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/world/entity/EntitySpawnReason;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)Z"
        );
        JumpInsnNode peacefulJump = null;
        LabelNode falseLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && "net/minecraft/world/Difficulty".equals(fi.owner)
                    && "PEACEFUL".equals(fi.name)
                    && fi.getNext() instanceof JumpInsnNode ji
                    && ji.getOpcode() == Opcodes.IF_ACMPEQ) {
                peacefulJump = ji;
            }
            if (n instanceof InsnNode insn && insn.getOpcode() == Opcodes.ICONST_0) {
                AbstractInsnNode nxt = insn.getNext();
                while (nxt instanceof LabelNode || nxt instanceof FrameNode || nxt instanceof LineNumberNode) {
                    nxt = nxt.getNext();
                }
                if (nxt instanceof InsnNode i2 && i2.getOpcode() == Opcodes.IRETURN) {
                    // Find label immediately before ICONST_0
                    AbstractInsnNode p = insn.getPrevious();
                    while (p != null && !(p instanceof LabelNode)) {
                        if (!(p instanceof FrameNode) && !(p instanceof LineNumberNode)) { p = null; break; }
                        p = p.getPrevious();
                    }
                    if (p instanceof LabelNode ln) falseLabel = ln;
                }
            }
        }
        if (peacefulJump == null || falseLabel == null) {
            throw new IllegalStateException("Missing expected anchors in WinterWolf.canSpawnHere");
        }
        // Fallback: look for the `ifeq` target (iconst_0; ireturn is actually preceded by goto -> iconst_0; ireturn)
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "peacefulFix", "Z", null, Integer.valueOf(1)));
        peacefulJump.label = falseLabel;
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 10. EntityUtil.properlyApplyCustomDamageSource: setLastHurtMob(victim)
    // ------------------------------------------------------------------
    private static byte[] patchEntityUtil(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "lastHurtFix")) return null;
        MethodNode mn = findMethod(
            cn,
            "properlyApplyCustomDamageSource",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Mob;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/damagesource/DamageSource;Lnet/minecraft/sounds/SoundEvent;)Z"
        );
        VarInsnNode badArg = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "setLastHurtMob".equals(mi.name)
                    && "(Lnet/minecraft/world/entity/Entity;)V".equals(mi.desc)
                    && mi.getPrevious() instanceof VarInsnNode vi
                    && vi.getOpcode() == Opcodes.ALOAD
                    && vi.var == 1) {
                badArg = vi;
                break;
            }
        }
        if (badArg == null) throw new IllegalStateException("Missing setLastHurtMob(entity) in EntityUtil");
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "lastHurtFix", "Z", null, Integer.valueOf(1)));
        badArg.var = 2; // victim parameter
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 11. IBossLootBuffer.saveDropsIntoBoss: eliminate double loot roll
    // ------------------------------------------------------------------
    private static byte[] patchIBossLootBuffer(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasMethod(cn, MARKER_PREFIX + "fillFromItems")) return null;
        MethodNode save = findMethod(
            cn,
            "saveDropsIntoBoss",
            "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/level/storage/loot/LootParams;Lnet/minecraft/server/level/ServerLevel;)V"
        );
        if (checkOnly) return new byte[0];

        // public static <T extends LivingEntity & IBossLootBuffer> void oalgo$fillFromItems(
        //     T boss, ObjectArrayList<ItemStack> items, LootTable table, ServerLevel serverLevel)
        String livingCls = "net/minecraft/world/entity/LivingEntity";
        String oalCls = "it/unimi/dsi/fastutil/objects/ObjectArrayList";
        String tableCls = "net/minecraft/world/level/storage/loot/LootTable";
        String serverCls = "net/minecraft/server/level/ServerLevel";
        String itemStackCls = "net/minecraft/world/item/ItemStack";
        String itemEntCls = "net/minecraft/world/entity/item/ItemEntity";
        String randCls = "net/minecraft/util/RandomSource";
        String bufCls = "twilightforest/entity/boss/IBossLootBuffer";
        String fillDesc = "(L" + livingCls + ";L" + oalCls + ";L" + tableCls + ";L" + serverCls + ";)V";

        MethodNode helper = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, MARKER_PREFIX + "fillFromItems", fillDesc, null, null);
        InsnList hi = helper.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDrop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lEnd = new LabelNode();
        // Locals: 0=boss, 1=items, 2=table, 3=serverLevel, 4=random, 5=slots, 6=iter, 7=stack, 8=droppedItem
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, livingCls, "getRandom", "()L" + randCls + ";", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, bufCls));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, bufCls, "getAvailableSlots", "(L" + randCls + ";)Ljava/util/List;", true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tableCls, "shuffleAndSplitItems", "(L" + oalCls + ";IL" + randCls + ";)V", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, oalCls, "iterator", "()Lit/unimi/dsi/fastutil/objects/ObjectListIterator;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 6));

        hi.add(lLoop);
        hi.add(fullFrame(new Object[] {
            livingCls, oalCls, tableCls, serverCls, randCls, "java/util/List", "java/util/Iterator"
        }, new Object[] {}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, itemStackCls));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 7));

        hi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, itemStackCls, "isEmpty", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, lNext));

        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        hi.add(new JumpInsnNode(Opcodes.IFNE, lDrop));

        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, bufCls));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "removeLast", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, bufCls, "setItem", "(IL" + itemStackCls + ";)V", true));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lNext));

        hi.add(lDrop);
        hi.add(fullFrame(new Object[] {
            livingCls, oalCls, tableCls, serverCls, randCls, "java/util/List", "java/util/Iterator", itemStackCls
        }, new Object[] {}));
        hi.add(new TypeInsnNode(Opcodes.NEW, itemEntCls));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, livingCls, "getX", "()D", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, livingCls, "getY", "()D", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, livingCls, "getZ", "()D", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, itemEntCls, "<init>", "(L" + LEVEL + ";DDDL" + itemStackCls + ";)V", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 8));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, itemEntCls, "setExtendedLifetime", "()V", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, itemEntCls, "setNoPickUpDelay", "()V", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, serverCls, "addFreshEntity", "(Lnet/minecraft/world/entity/Entity;)Z", false));
        hi.add(new InsnNode(Opcodes.POP));

        hi.add(lNext);
        hi.add(fullFrame(new Object[] {
            livingCls, oalCls, tableCls, serverCls, randCls, "java/util/List", "java/util/Iterator"
        }, new Object[] {}));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        hi.add(lEnd);
        hi.add(fullFrame(new Object[] {
            livingCls, oalCls, tableCls, serverCls, randCls, "java/util/List", "java/util/Iterator"
        }, new Object[] {}));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        // Rewrite saveDropsIntoBoss to roll once and call oalgo$fillFromItems
        save.instructions.clear();
        save.tryCatchBlocks.clear();
        save.localVariables = null;
        InsnList si = save.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lGo = new LabelNode();
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, "twilightforest/config/TFConfig", "bossDropChests", "Z"));
        si.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, livingCls, "getLootTable", "()Ljava/util/Optional;", false));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        si.add(new JumpInsnNode(Opcodes.IFEQ, lGo));
        si.add(lRet);
        si.add(fullFrame(new Object[] {
            livingCls, "net/minecraft/world/level/storage/loot/LootParams", serverCls
        }, new Object[] {}));
        si.add(new InsnNode(Opcodes.RETURN));

        si.add(lGo);
        si.add(fullFrame(new Object[] {
            livingCls, "net/minecraft/world/level/storage/loot/LootParams", serverCls
        }, new Object[] {}));
        si.add(new VarInsnNode(Opcodes.ALOAD, 2));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, serverCls, "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "reloadableRegistries", "()Lnet/minecraft/server/ReloadableServerRegistries$Holder;", false));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, livingCls, "getLootTable", "()Ljava/util/Optional;", false));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        si.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/ReloadableServerRegistries$Holder", "getLootTable", "(Lnet/minecraft/resources/ResourceKey;)L" + tableCls + ";", false));
        si.add(new VarInsnNode(Opcodes.ASTORE, 3));
        si.add(new VarInsnNode(Opcodes.ALOAD, 3));
        si.add(new VarInsnNode(Opcodes.ALOAD, 1));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tableCls, "getRandomItems", "(Lnet/minecraft/world/level/storage/loot/LootParams;)L" + oalCls + ";", false));
        si.add(new VarInsnNode(Opcodes.ASTORE, 4));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new VarInsnNode(Opcodes.ALOAD, 4));
        si.add(new VarInsnNode(Opcodes.ALOAD, 3));
        si.add(new VarInsnNode(Opcodes.ALOAD, 2));
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, bufCls, helper.name, fillDesc, true));
        si.add(new InsnNode(Opcodes.RETURN));
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 12. HydraHeadContainer: fix head 2 yaw clamp + guard ServerPlayer casts
    // ------------------------------------------------------------------
    private static byte[] patchHydraHeadContainer(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasMethod(cn, MARKER_PREFIX + "sendMovePlayer")) return null;

        // (a) setHeadFacing: swap 60.0f / 90.0f for head 2
        MethodNode facing = findMethod(cn, "setHeadFacing", "()V");
        LdcInsnNode ldc60 = null;
        LdcInsnNode ldc90 = null;
        for (AbstractInsnNode n = facing.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Float fv) {
                if (fv == 60.0f && ldc.getNext() instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.FSTORE && v1.var == 1) {
                    ldc60 = ldc;
                } else if (fv == 90.0f && ldc.getNext() instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.FSTORE && v2.var == 2) {
                    ldc90 = ldc;
                }
            }
        }
        if (ldc60 == null || ldc90 == null) {
            throw new IllegalStateException("Missing head 2 yaw clamp LDCs in HydraHeadContainer.setHeadFacing");
        }

        // (b) executeAttacks: replace both unchecked (ServerPlayer) casts + sendToPlayer with safe helper
        MethodNode exec = findMethod(cn, "executeAttacks", "()V");
        List<TypeInsnNode> casts = new ArrayList<>();
        for (AbstractInsnNode n = exec.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/neoforged/neoforge/network/PacketDistributor".equals(mi.owner)
                    && "sendToPlayer".equals(mi.name)) {
                // Scan backwards to matching CHECKCAST ServerPlayer
                for (AbstractInsnNode p = mi.getPrevious(); p != null; p = p.getPrevious()) {
                    if (p instanceof TypeInsnNode ti
                            && ti.getOpcode() == Opcodes.CHECKCAST
                            && "net/minecraft/server/level/ServerPlayer".equals(ti.desc)) {
                        casts.add(ti);
                        break;
                    }
                }
            }
        }
        if (casts.size() != 2) {
            throw new IllegalStateException("Expected 2 ServerPlayer casts in HydraHeadContainer.executeAttacks, found " + casts.size());
        }
        if (checkOnly) return new byte[0];

        ldc60.cst = Float.valueOf(90.0f);
        ldc90.cst = Float.valueOf(60.0f);

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            MARKER_PREFIX + "sendMovePlayer",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V",
            null,
            null
        );
        InsnList hi = helper.instructions;
        LabelNode lRet = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer"));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            "net/neoforged/neoforge/network/PacketDistributor",
            "sendToPlayer",
            "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V",
            false
        ));
        hi.add(lRet);
        hi.add(fullFrame(new Object[] {
            "net/minecraft/world/entity/player/Player",
            "net/minecraft/network/protocol/common/custom/CustomPacketPayload",
            "[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;"
        }, new Object[] {}));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        for (TypeInsnNode cast : casts) {
            exec.instructions.remove(cast);
        }
        for (AbstractInsnNode n = exec.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/neoforged/neoforge/network/PacketDistributor".equals(mi.owner)
                    && "sendToPlayer".equals(mi.name)) {
                mi.owner = cn.name;
                mi.name = helper.name;
                mi.desc = helper.desc;
            }
        }
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 13. Hydra: skip secondaryAttacks scan when no head idle + zero-stream findSecondaryTarget
    // ------------------------------------------------------------------
    private static byte[] patchHydra(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasMethod(cn, MARKER_PREFIX + "hasIdleSecondaryHead")) return null;
        MethodNode sec = findMethod(cn, "secondaryAttacks", "()V");
        MethodNode find = findMethod(cn, "findSecondaryTarget", "(D)Lnet/minecraft/world/entity/LivingEntity;");
        if (checkOnly) return new byte[0];

        String hcCls = "twilightforest/entity/boss/HydraHeadContainer";
        String livingCls = "net/minecraft/world/entity/LivingEntity";

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE, MARKER_PREFIX + "hasIdleSecondaryHead", "()Z", null, null);
        InsnList hi = helper.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lEnd = new LabelNode();
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 1));
        hi.add(lLoop);
        hi.add(fullFrame(new Object[] { cn.name, Opcodes.INTEGER }, new Object[] {}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new IntInsnNode(Opcodes.BIPUSH, 7));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "hc", "[L" + hcCls + ";"));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new InsnNode(Opcodes.AALOAD));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, hcCls, "isDead", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "hc", "[L" + hcCls + ";"));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new InsnNode(Opcodes.AALOAD));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, hcCls, "isIdle", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(lNext);
        hi.add(fullFrame(new Object[] { cn.name, Opcodes.INTEGER }, new Object[] {}));
        hi.add(new IincInsnNode(1, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        hi.add(lEnd);
        hi.add(fullFrame(new Object[] { cn.name, Opcodes.INTEGER }, new Object[] {}));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        LabelNode lRun = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, helper.name, "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lRun));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lRun);
        guard.add(fullFrame(new Object[] { cn.name }, new Object[] {}));
        sec.instructions.insert(guard);

        // Replace findSecondaryTarget with zero-stream loop
        find.instructions.clear();
        find.tryCatchBlocks.clear();
        find.localVariables = null;
        InsnList fi = find.instructions;
        LabelNode flLoop = new LabelNode();
        LabelNode flNext = new LabelNode();
        LabelNode flEnd = new LabelNode();
        // Locals: 0=this, 1=range(D, 1-2), 3=list, 4=best, 5=bestDistSq(D, 5-6), 7=i, 8=n, 9=e, 10=distSq(D, 10-11)
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()L" + LEVEL + ";", false));
        fi.add(new LdcInsnNode(Type.getType("L" + livingCls + ";")));
        fi.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/AABB"));
        fi.add(new InsnNode(Opcodes.DUP));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getX", "()D", false));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getY", "()D", false));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getZ", "()D", false));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getX", "()D", false));
        fi.add(new InsnNode(Opcodes.DCONST_1));
        fi.add(new InsnNode(Opcodes.DADD));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getY", "()D", false));
        fi.add(new InsnNode(Opcodes.DCONST_1));
        fi.add(new InsnNode(Opcodes.DADD));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getZ", "()D", false));
        fi.add(new InsnNode(Opcodes.DCONST_1));
        fi.add(new InsnNode(Opcodes.DADD));
        fi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/AABB", "<init>", "(DDDDDD)V", false));
        fi.add(new VarInsnNode(Opcodes.DLOAD, 1));
        fi.add(new VarInsnNode(Opcodes.DLOAD, 1));
        fi.add(new VarInsnNode(Opcodes.DLOAD, 1));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(DDD)Lnet/minecraft/world/phys/AABB;", false));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntitiesOfClass", "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        fi.add(new InsnNode(Opcodes.ACONST_NULL));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        fi.add(new LdcInsnNode(Double.MAX_VALUE));
        fi.add(new VarInsnNode(Opcodes.DSTORE, 5));
        fi.add(new InsnNode(Opcodes.ICONST_0));
        fi.add(new VarInsnNode(Opcodes.ISTORE, 7));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        fi.add(new VarInsnNode(Opcodes.ISTORE, 8));

        fi.add(flLoop);
        fi.add(fullFrame(new Object[] {
            cn.name, Opcodes.DOUBLE, "java/util/List", livingCls, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER
        }, new Object[] {}));
        fi.add(new VarInsnNode(Opcodes.ILOAD, 7));
        fi.add(new VarInsnNode(Opcodes.ILOAD, 8));
        fi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, flEnd));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new VarInsnNode(Opcodes.ILOAD, 7));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        fi.add(new TypeInsnNode(Opcodes.CHECKCAST, livingCls));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 9));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 9));
        fi.add(new TypeInsnNode(Opcodes.INSTANCEOF, cn.name));
        fi.add(new JumpInsnNode(Opcodes.IFNE, flNext));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 9));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getTarget", "()L" + livingCls + ";", false));
        fi.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, flNext));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 9));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isAnyHeadTargeting", "(Lnet/minecraft/world/entity/Entity;)Z", false));
        fi.add(new JumpInsnNode(Opcodes.IFNE, flNext));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getSensing", "()Lnet/minecraft/world/entity/ai/sensing/Sensing;", false));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 9));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/sensing/Sensing", "hasLineOfSight", "(Lnet/minecraft/world/entity/Entity;)Z", false));
        fi.add(new JumpInsnNode(Opcodes.IFEQ, flNext));
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntitySelector", "NO_CREATIVE_OR_SPECTATOR", "L" + PREDICATE + ";"));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 9));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PREDICATE, "test", "(Ljava/lang/Object;)Z", true));
        fi.add(new JumpInsnNode(Opcodes.IFEQ, flNext));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 9));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "distanceToSqr", "(Lnet/minecraft/world/entity/Entity;)D", false));
        fi.add(new VarInsnNode(Opcodes.DSTORE, 10));
        fi.add(new VarInsnNode(Opcodes.DLOAD, 10));
        fi.add(new VarInsnNode(Opcodes.DLOAD, 5));
        fi.add(new InsnNode(Opcodes.DCMPL));
        fi.add(new JumpInsnNode(Opcodes.IFGE, flNext));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 9));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        fi.add(new VarInsnNode(Opcodes.DLOAD, 10));
        fi.add(new VarInsnNode(Opcodes.DSTORE, 5));

        fi.add(flNext);
        fi.add(fullFrame(new Object[] {
            cn.name, Opcodes.DOUBLE, "java/util/List", livingCls, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER
        }, new Object[] {}));
        fi.add(new IincInsnNode(7, 1));
        fi.add(new JumpInsnNode(Opcodes.GOTO, flLoop));

        fi.add(flEnd);
        fi.add(fullFrame(new Object[] {
            cn.name, Opcodes.DOUBLE, "java/util/List", livingCls, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER
        }, new Object[] {}));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fi.add(new InsnNode(Opcodes.ARETURN));
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 14. Naga.setSegmentsPerHealth: guard newSegments > 0 before dividing
    // ------------------------------------------------------------------
    private static byte[] patchNaga(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "segDivFix")) return null;
        MethodNode mn = findMethod(cn, "setSegmentsPerHealth", "()V");
        AbstractInsnNode ldc12 = null;
        LabelNode endLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Float fv && fv == 12.0f) {
                ldc12 = ldc;
            }
            if (n instanceof InsnNode insn && insn.getOpcode() == Opcodes.RETURN) {
                AbstractInsnNode p = insn.getPrevious();
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                if (p instanceof LabelNode ln) endLabel = ln;
            }
        }
        if (ldc12 == null || endLabel == null) {
            throw new IllegalStateException("Missing anchors in Naga.setSegmentsPerHealth");
        }
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "segDivFix", "Z", null, Integer.valueOf(1)));

        LabelNode lPos = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ILOAD, 2));
        guard.add(new JumpInsnNode(Opcodes.IFGT, lPos));
        guard.add(new JumpInsnNode(Opcodes.GOTO, endLabel));
        guard.add(lPos);
        guard.add(fullFrame(new Object[] { cn.name, Opcodes.INTEGER, Opcodes.INTEGER }, new Object[] {}));
        mn.instructions.insertBefore(ldc12, guard);
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 15. BaseTFBoss.die: mark structure conquered even when MOB_DROPS=false
    // ------------------------------------------------------------------
    private static byte[] patchBaseTFBoss(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasMethod(cn, MARKER_PREFIX + "markConqueredNoDrops")) return null;
        MethodNode die = findMethod(cn, "die", "(Lnet/minecraft/world/damagesource/DamageSource;)V");
        if (checkOnly) return new byte[0];

        String serverCls = "net/minecraft/server/level/ServerLevel";
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE, MARKER_PREFIX + "markConqueredNoDrops", "(L" + serverCls + ";)V", null, null);
        InsnList hi = helper.instructions;
        LabelNode lRet = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "shouldCreateSpawner", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "twilightforest/entity/boss/KnightPhantom"));
        hi.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getHomeStructure", "()Lnet/minecraft/resources/ResourceKey;", false));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            "twilightforest/util/landmarks/LandmarkUtil",
            "markStructureConquered",
            "(L" + LEVEL + ";Ltwilightforest/entity/EnforcedHomePoint;Lnet/minecraft/resources/ResourceKey;Z)V",
            false
        ));
        hi.add(lRet);
        hi.add(fullFrame(new Object[] { cn.name, serverCls }, new Object[] {}));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        // Replace `shouldSpawnLoot(server) -> ifeq ret; postmortem; ret:` with if/else
        MethodInsnNode pmCall = null;
        for (AbstractInsnNode n = die.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "postmortem".equals(mi.name)) {
                pmCall = mi;
                break;
            }
        }
        JumpInsnNode shouldSpawnJump = null;
        for (AbstractInsnNode n = die.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "shouldSpawnLoot".equals(mi.name)
                    && mi.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                shouldSpawnJump = ji;
                break;
            }
        }
        if (pmCall == null || shouldSpawnJump == null) {
            throw new IllegalStateException("Missing anchors in BaseTFBoss.die");
        }
        LabelNode lElse = new LabelNode();
        LabelNode lEnd = shouldSpawnJump.label;
        shouldSpawnJump.label = lElse;
        InsnList elseBlock = new InsnList();
        elseBlock.add(new JumpInsnNode(Opcodes.GOTO, lEnd));
        elseBlock.add(lElse);
        elseBlock.add(fullFrame(new Object[] {
            cn.name, "net/minecraft/world/damagesource/DamageSource", serverCls, LEVEL
        }, new Object[] {}));
        elseBlock.add(new VarInsnNode(Opcodes.ALOAD, 0));
        elseBlock.add(new VarInsnNode(Opcodes.ALOAD, 2));
        elseBlock.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, helper.name, helper.desc, false));
        die.instructions.insert(pmCall, elseBlock);
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 16. KnightPhantom.customServerAiStep: throttle 128^3 boss-bar scan to % 5 == 0
    // ------------------------------------------------------------------
    private static byte[] patchKnightPhantom(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "bossBarThrottle")) return null;
        MethodNode mn = findMethod(cn, "customServerAiStep", "(Lnet/minecraft/server/level/ServerLevel;)V");
        AbstractInsnNode fconst0 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InsnNode insn && insn.getOpcode() == Opcodes.FCONST_0) {
                fconst0 = insn;
                break;
            }
        }
        if (fconst0 == null) throw new IllegalStateException("Missing FCONST_0 anchor in KnightPhantom.customServerAiStep");
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "bossBarThrottle", "Z", null, Integer.valueOf(1)));

        LabelNode lRun = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tickCount", "I"));
        guard.add(new InsnNode(Opcodes.ICONST_5));
        guard.add(new InsnNode(Opcodes.IREM));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lRun));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lRun);
        guard.add(fullFrame(new Object[] { cn.name, "net/minecraft/server/level/ServerLevel" }, new Object[] {}));
        mn.instructions.insertBefore(fconst0, guard);
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 17. AvoidAnyEntityGoal.canUse: flee from avoidTarget.position()
    // ------------------------------------------------------------------
    private static byte[] patchAvoidAnyEntityGoal(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "fleeTargetFix")) return null;
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        MethodInsnNode getAway = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/world/entity/ai/util/DefaultRandomPos".equals(mi.owner)
                    && "getPosAway".equals(mi.name)) {
                getAway = mi;
                break;
            }
        }
        if (getAway == null) throw new IllegalStateException("Missing getPosAway in AvoidAnyEntityGoal.canUse");
        AbstractInsnNode posCall = getAway.getPrevious();
        AbstractInsnNode entityField = posCall != null ? posCall.getPrevious() : null;
        if (!(posCall instanceof MethodInsnNode pm && "position".equals(pm.name))
                || !(entityField instanceof FieldInsnNode fi && "entity".equals(fi.name))) {
            throw new IllegalStateException("Unexpected args to getPosAway in AvoidAnyEntityGoal.canUse");
        }
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "fleeTargetFix", "Z", null, Integer.valueOf(1)));
        fi.name = "avoidTarget";
        fi.desc = "Lnet/minecraft/world/entity/Entity;";
        pm.owner = "net/minecraft/world/entity/Entity";
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 18. ChargeAttackGoal: guard chargeTarget != null && chargeTarget.isAlive()
    // ------------------------------------------------------------------
    private static byte[] patchChargeAttackGoal(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "targetAliveGuard")) return null;
        MethodNode cont = findMethod(cn, "canContinueToUse", "()Z");
        MethodNode tick = findMethod(cn, "tick", "()V");
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "targetAliveGuard", "Z", null, Integer.valueOf(1)));

        for (MethodNode mn : new MethodNode[] { cont, tick }) {
            LabelNode lOk = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chargeTarget", "Lnet/minecraft/world/entity/LivingEntity;"));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, new LabelNode()));
            LabelNode lBad = ((JumpInsnNode) guard.getLast()).label;
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chargeTarget", "Lnet/minecraft/world/entity/LivingEntity;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "isAlive", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, lOk));
            guard.add(lBad);
            guard.add(fullFrame(new Object[] { cn.name }, new Object[] {}));
            if (mn == cont) {
                guard.add(new InsnNode(Opcodes.ICONST_0));
                guard.add(new InsnNode(Opcodes.IRETURN));
            } else {
                guard.add(new InsnNode(Opcodes.RETURN));
            }
            guard.add(lOk);
            guard.add(fullFrame(new Object[] { cn.name }, new Object[] {}));
            mn.instructions.insert(guard);
        }
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 19. RedcapBaseGoal.findBlockTNTNearby: section pre-check + MutableBlockPos
    // ------------------------------------------------------------------
    private static boolean isLegacyBlockStateIs(AbstractInsnNode n) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
            && "net/minecraft/world/level/block/state/BlockBehaviour$BlockStateBase".equals(mi.owner)
            && "is".equals(mi.name)
            && ("(L" + BLOCK + ";)Z").equals(mi.desc);
    }

    private static boolean hasLegacyBlockStateIs(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isLegacyBlockStateIs(n)) return true;
            }
        }
        return false;
    }

    private static void writeBlockEqualsPredicateBody(MethodNode pred, String blockField) {
        pred.instructions.clear();
        pred.tryCatchBlocks.clear();
        pred.localVariables = null;
        LabelNode lTrue = new LabelNode();
        pred.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pred.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()L" + BLOCK + ";", false));
        pred.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", blockField, "L" + BLOCK + ";"));
        pred.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lTrue));
        pred.instructions.add(new InsnNode(Opcodes.ICONST_0));
        pred.instructions.add(new InsnNode(Opcodes.IRETURN));
        pred.instructions.add(lTrue);
        pred.instructions.add(fullFrame(new Object[] { BLOCK_STATE }, new Object[] {}));
        pred.instructions.add(new InsnNode(Opcodes.ICONST_1));
        pred.instructions.add(new InsnNode(Opcodes.IRETURN));
    }

    private static void upgradeLegacyBlockIsToGetBlock(MethodNode mn, String blockField) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (isLegacyBlockStateIs(n)) {
                AbstractInsnNode prev = n.getPrevious();
                if (!(prev instanceof FieldInsnNode fi)
                        || fi.getOpcode() != Opcodes.GETSTATIC
                        || !"net/minecraft/world/level/block/Blocks".equals(fi.owner)
                        || !blockField.equals(fi.name)) {
                    throw new IllegalStateException("Unexpected BlockStateBase.is receiver sequence in " + mn.name);
                }
                if (!(next instanceof JumpInsnNode ji) || ji.getOpcode() != Opcodes.IFEQ) {
                    throw new IllegalStateException("Unexpected BlockStateBase.is branch sequence in " + mn.name);
                }
                mn.instructions.insertBefore(prev, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()L" + BLOCK + ";", false));
                mn.instructions.remove(n);
                ji.setOpcode(Opcodes.IF_ACMPNE);
                n = ji.getNext();
                continue;
            }
            n = next;
        }
    }

    private static byte[] patchRedcapBaseGoal(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasMethod(cn, MARKER_PREFIX + "isTnt")) {
            if (!hasLegacyBlockStateIs(cn)) return null;
            if (checkOnly) return new byte[0];
            MethodNode existingPred = findMethod(cn, MARKER_PREFIX + "isTnt", "(L" + BLOCK_STATE + ";)Z");
            writeBlockEqualsPredicateBody(existingPred, "TNT");
            MethodNode existingFind = findMethod(cn, "findBlockTNTNearby", "(I)L" + BLOCK_POS + ";");
            upgradeLegacyBlockIsToGetBlock(existingFind, "TNT");
            if (hasLegacyBlockStateIs(cn)) {
                throw new IllegalStateException("Remaining BlockStateBase.is(Block)Z in RedcapBaseGoal");
            }
            return writeAndVerify(cn);
        }
        MethodNode mn = findMethod(cn, "findBlockTNTNearby", "(I)L" + BLOCK_POS + ";");
        if (checkOnly) return new byte[0];

        MethodNode pred = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "isTnt", "(L" + BLOCK_STATE + ";)Z", null, null);
        writeBlockEqualsPredicateBody(pred, "TNT");
        cn.methods.add(pred);

        prependStaticPredicateField(cn, "OALGO$TNT_PRED", pred.name);

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lScan = new LabelNode();
        LabelNode lX = new LabelNode();
        LabelNode lY = new LabelNode();
        LabelNode lZ = new LabelNode();
        LabelNode lYEnd = new LabelNode();
        LabelNode lXEnd = new LabelNode();
        LabelNode lEnd = new LabelNode();
        // Locals: 0=this, 1=range, 2=entityPos, 3=level, 4=ex, 5=ey, 6=ez, 7=mpos, 8=x, 9=y, 10=z
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "redcap", "Ltwilightforest/entity/monster/Redcap;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "twilightforest/entity/monster/Redcap", "blockPosition", "()L" + BLOCK_POS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "redcap", "Ltwilightforest/entity/monster/Redcap;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "twilightforest/entity/monster/Redcap", "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO$TNT_PRED", "L" + PREDICATE + ";"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_INTERNAL, "hasBlockInSections", "(L" + LEVEL + ";IIIIIIL" + PREDICATE + ";Z)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lScan));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lScan);
        il.add(fullFrame(new Object[] {
            cn.name, Opcodes.INTEGER, BLOCK_POS, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new TypeInsnNode(Opcodes.NEW, MUTABLE_POS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(lX);
        il.add(fullFrame(new Object[] {
            cn.name, Opcodes.INTEGER, BLOCK_POS, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEnd));

        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(lY);
        il.add(fullFrame(new Object[] {
            cn.name, Opcodes.INTEGER, BLOCK_POS, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lXEnd));

        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(lZ);
        il.add(fullFrame(new Object[] {
            cn.name, Opcodes.INTEGER, BLOCK_POS, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lYEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        LabelNode lNotTnt = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()L" + BLOCK + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "TNT", "L" + BLOCK + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNotTnt));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "immutable", "()L" + BLOCK_POS + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lNotTnt);
        il.add(fullFrame(new Object[] {
            cn.name, Opcodes.INTEGER, BLOCK_POS, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lZ));

        il.add(lYEnd);
        il.add(fullFrame(new Object[] {
            cn.name, Opcodes.INTEGER, BLOCK_POS, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lY));

        il.add(lXEnd);
        il.add(fullFrame(new Object[] {
            cn.name, Opcodes.INTEGER, BLOCK_POS, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lX));

        il.add(lEnd);
        il.add(fullFrame(new Object[] {
            cn.name, Opcodes.INTEGER, BLOCK_POS, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUTABLE_POS, Opcodes.INTEGER
        }, new Object[] {}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 20. CubeMoveToRedstoneSymbolsGoal: palette pre-check (preserves OalgoDirCache)
    // ------------------------------------------------------------------
    private static byte[] patchCubeMoveGoal(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasMethod(cn, MARKER_PREFIX + "isRedstoneWire")) {
            if (!hasLegacyBlockStateIs(cn)) return null;
            if (checkOnly) return new byte[0];
            MethodNode existingPred = findMethod(cn, MARKER_PREFIX + "isRedstoneWire", "(L" + BLOCK_STATE + ";)Z");
            writeBlockEqualsPredicateBody(existingPred, "REDSTONE_WIRE");
            if (hasLegacyBlockStateIs(cn)) {
                throw new IllegalStateException("Remaining BlockStateBase.is(Block)Z in CubeMoveToRedstoneSymbolsGoal");
            }
            return writeAndVerify(cn);
        }
        MethodNode mn = findMethod(cn, "searchForRedstoneSymbol", "(Ltwilightforest/entity/RovingCube;)L" + BLOCK_POS + ";");
        if (checkOnly) return new byte[0];

        MethodNode pred = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "isRedstoneWire", "(L" + BLOCK_STATE + ";)Z", null, null);
        writeBlockEqualsPredicateBody(pred, "REDSTONE_WIRE");
        cn.methods.add(pred);

        prependStaticPredicateField(cn, "OALGO$REDSTONE_PRED", pred.name);

        // Insert after `cube.blockPosition(); astore 2`
        AbstractInsnNode astore2 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2) {
                astore2 = vi;
                break;
            }
        }
        if (astore2 == null) throw new IllegalStateException("Missing astore 2 in CubeMoveToRedstoneSymbolsGoal.searchForRedstoneSymbol");

        LabelNode lOk = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "twilightforest/entity/RovingCube", "level", "()L" + LEVEL + ";", false));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        pre.add(new IntInsnNode(Opcodes.BIPUSH, 17));
        pre.add(new InsnNode(Opcodes.ISUB));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        pre.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        pre.add(new InsnNode(Opcodes.ISUB));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        pre.add(new IntInsnNode(Opcodes.BIPUSH, 17));
        pre.add(new InsnNode(Opcodes.ISUB));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        pre.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        pre.add(new InsnNode(Opcodes.IADD));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        pre.add(new InsnNode(Opcodes.ICONST_5));
        pre.add(new InsnNode(Opcodes.IADD));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        pre.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        pre.add(new InsnNode(Opcodes.IADD));
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO$REDSTONE_PRED", "L" + PREDICATE + ";"));
        pre.add(new InsnNode(Opcodes.ICONST_0));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_INTERNAL, "hasBlockInSections", "(L" + LEVEL + ";IIIIIIL" + PREDICATE + ";Z)Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        pre.add(new InsnNode(Opcodes.ACONST_NULL));
        pre.add(new InsnNode(Opcodes.ARETURN));
        pre.add(lOk);
        pre.add(fullFrame(new Object[] { cn.name, "twilightforest/entity/RovingCube", BLOCK_POS }, new Object[] {}));
        mn.instructions.insert(astore2, pre);
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 21. Lich: candle palette pre-check + zero-stream countMyMinions()
    // ------------------------------------------------------------------
    private static byte[] patchLich(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasMethod(cn, MARKER_PREFIX + "isCandleOrLightable")) return null;
        MethodNode turn = findMethod(cn, "turnNearbyCandles", "(IZ)V");
        MethodNode light = findMethod(cn, "lightNearbyCandles", "()V");
        MethodNode count = findMethod(cn, "countMyMinions", "()I");
        if (checkOnly) return new byte[0];

        MethodNode pred = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "isCandleOrLightable", "(L" + BLOCK_STATE + ";)Z", null, null);
        InsnList pi = pred.instructions;
        LabelNode lTrue = new LabelNode();
        pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()L" + BLOCK + ";", false));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/AbstractCandleBlock"));
        pi.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "twilightforest/block/OminousCandleBlock"));
        pi.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "twilightforest/block/LightableBlock"));
        pi.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
        pi.add(new InsnNode(Opcodes.ICONST_0));
        pi.add(new InsnNode(Opcodes.IRETURN));
        pi.add(lTrue);
        pi.add(fullFrame(new Object[] { BLOCK_STATE, BLOCK }, new Object[] {}));
        pi.add(new InsnNode(Opcodes.ICONST_1));
        pi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(pred);

        prependStaticPredicateField(cn, "OALGO$CANDLE_PRED", pred.name);

        // Helper: private boolean oalgo$hasCandlesInRange(int xzRange, int yDown, int yUp)
        MethodNode hasCandles = new MethodNode(Opcodes.ACC_PRIVATE, MARKER_PREFIX + "hasCandlesInRange", "(III)Z", null, null);
        InsnList hi = hasCandles.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "homeOrElseCurrent", "()L" + BLOCK_POS + ";", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()L" + LEVEL + ";", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new InsnNode(Opcodes.ISUB));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new InsnNode(Opcodes.ISUB));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new InsnNode(Opcodes.ISUB));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO$CANDLE_PRED", "L" + PREDICATE + ";"));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_INTERNAL, "hasBlockInSections", "(L" + LEVEL + ";IIIIIIL" + PREDICATE + ";Z)Z", false));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hasCandles);

        // Pre-check in turnNearbyCandles right after `istore 4` (yRange)
        AbstractInsnNode istore4 = null;
        for (AbstractInsnNode n = turn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 4) {
                istore4 = vi;
                break;
            }
        }
        if (istore4 == null) throw new IllegalStateException("Missing istore 4 in Lich.turnNearbyCandles");
        LabelNode lTurnOk = new LabelNode();
        InsnList tPre = new InsnList();
        tPre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tPre.add(new VarInsnNode(Opcodes.ILOAD, 3));
        tPre.add(new InsnNode(Opcodes.ICONST_3));
        tPre.add(new VarInsnNode(Opcodes.ILOAD, 4));
        tPre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, hasCandles.name, hasCandles.desc, false));
        tPre.add(new JumpInsnNode(Opcodes.IFNE, lTurnOk));
        tPre.add(new InsnNode(Opcodes.RETURN));
        tPre.add(lTurnOk);
        tPre.add(fullFrame(new Object[] { cn.name, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER }, new Object[] {}));
        turn.instructions.insert(istore4, tPre);

        // Pre-check at entry of lightNearbyCandles
        LabelNode lLightOk = new LabelNode();
        InsnList lPre = new InsnList();
        lPre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        lPre.add(new IntInsnNode(Opcodes.BIPUSH, 40));
        lPre.add(new InsnNode(Opcodes.ICONST_3));
        lPre.add(new IntInsnNode(Opcodes.BIPUSH, 40));
        lPre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, hasCandles.name, hasCandles.desc, false));
        lPre.add(new JumpInsnNode(Opcodes.IFNE, lLightOk));
        lPre.add(new InsnNode(Opcodes.RETURN));
        lPre.add(lLightOk);
        lPre.add(fullFrame(new Object[] { cn.name }, new Object[] {}));
        light.instructions.insert(lPre);

        // Zero-stream countMyMinions()
        String minionCls = "twilightforest/entity/monster/LichMinion";
        count.instructions.clear();
        count.tryCatchBlocks.clear();
        count.localVariables = null;
        InsnList ci = count.instructions;
        LabelNode clLoop = new LabelNode();
        LabelNode clNext = new LabelNode();
        LabelNode clEnd = new LabelNode();
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()L" + LEVEL + ";", false));
        ci.add(new LdcInsnNode(Type.getType("L" + minionCls + ";")));
        ci.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/AABB"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getX", "()D", false));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getY", "()D", false));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getZ", "()D", false));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getX", "()D", false));
        ci.add(new InsnNode(Opcodes.DCONST_1));
        ci.add(new InsnNode(Opcodes.DADD));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getY", "()D", false));
        ci.add(new InsnNode(Opcodes.DCONST_1));
        ci.add(new InsnNode(Opcodes.DADD));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getZ", "()D", false));
        ci.add(new InsnNode(Opcodes.DCONST_1));
        ci.add(new InsnNode(Opcodes.DADD));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/AABB", "<init>", "(DDDDDD)V", false));
        ci.add(new LdcInsnNode(32.0D));
        ci.add(new LdcInsnNode(16.0D));
        ci.add(new LdcInsnNode(32.0D));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(DDD)Lnet/minecraft/world/phys/AABB;", false));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntitiesOfClass", "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new VarInsnNode(Opcodes.ISTORE, 2));
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new VarInsnNode(Opcodes.ISTORE, 3));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        ci.add(new VarInsnNode(Opcodes.ISTORE, 4));
        ci.add(clLoop);
        ci.add(fullFrame(new Object[] { cn.name, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER }, new Object[] {}));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ci.add(new JumpInsnNode(Opcodes.IF_ICMPGE, clEnd));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, minionCls));
        ci.add(new FieldInsnNode(Opcodes.GETFIELD, minionCls, "master", "L" + cn.name + ";"));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new JumpInsnNode(Opcodes.IF_ACMPNE, clNext));
        ci.add(new IincInsnNode(2, 1));
        ci.add(clNext);
        ci.add(fullFrame(new Object[] { cn.name, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER }, new Object[] {}));
        ci.add(new IincInsnNode(3, 1));
        ci.add(new JumpInsnNode(Opcodes.GOTO, clLoop));
        ci.add(clEnd);
        ci.add(fullFrame(new Object[] { cn.name, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER }, new Object[] {}));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ci.add(new InsnNode(Opcodes.IRETURN));
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 22. LichPopMobsGoal.canUse: throttle 65x33x65 Mob+LOS scan to % 10 == 0
    // ------------------------------------------------------------------
    private static byte[] patchLichPopMobsGoal(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "popThrottle")) return null;
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "popThrottle", "Z", null, Integer.valueOf(1)));

        LabelNode lRun = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lich", "Ltwilightforest/entity/boss/Lich;"));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, "twilightforest/entity/boss/Lich", "tickCount", "I"));
        guard.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        guard.add(new InsnNode(Opcodes.IREM));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lRun));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(lRun);
        guard.add(fullFrame(new Object[] { cn.name }, new Object[] {}));
        mn.instructions.insert(guard);
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 23. LichMinion.aiStep: skip findNewMaster() on client side
    // ------------------------------------------------------------------
    private static byte[] patchLichMinion(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "serverOnlyMaster")) return null;
        MethodNode mn = findMethod(cn, "aiStep", "()V");
        MethodInsnNode findCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "findNewMaster".equals(mi.name)) {
                findCall = mi;
                break;
            }
        }
        if (findCall == null) throw new IllegalStateException("Missing findNewMaster in LichMinion.aiStep");
        AbstractInsnNode aload0 = findCall.getPrevious();
        if (!(aload0 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0)) {
            throw new IllegalStateException("Unexpected insn before findNewMaster in LichMinion.aiStep");
        }
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "serverOnlyMaster", "Z", null, Integer.valueOf(1)));

        LabelNode lSkip = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()L" + LEVEL + ";", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
        mn.instructions.insertBefore(aload0, guard);
        mn.instructions.insert(findCall, lSkip);
        ensureFrame(mn.instructions, lSkip, new Object[] { cn.name }, new Object[] {});
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 24. Kobold$SeekBreadGoal: cache ItemEntity from canUse() for start()/tick()
    // ------------------------------------------------------------------
    private static byte[] patchKoboldSeekBread(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "targetBread")) return null;
        if (checkOnly) return new byte[0];

        String koboldCls = "twilightforest/entity/monster/Kobold";
        String itemEntCls = "net/minecraft/world/entity/item/ItemEntity";
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, MARKER_PREFIX + "targetBread", "L" + itemEntCls + ";", null, null));

        MethodNode canUse = findMethod(cn, "canUse", "()Z");
        MethodNode start = findMethod(cn, "start", "()V");
        MethodNode tick = findMethod(cn, "tick", "()V");

        // Rewrite canUse cleanly
        canUse.instructions.clear();
        canUse.tryCatchBlocks.clear();
        canUse.localVariables = null;
        InsnList cu = canUse.instructions;
        LabelNode cuCheckPanic = new LabelNode();
        LabelNode cuScan = new LabelNode();
        LabelNode cuFalse = new LabelNode();
        LabelNode cuFound = new LabelNode();
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob", "L" + koboldCls + ";"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, koboldCls, "getUseItem", "()Lnet/minecraft/world/item/ItemStack;", false));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        cu.add(new JumpInsnNode(Opcodes.IFNE, cuCheckPanic));
        cu.add(new InsnNode(Opcodes.ICONST_0));
        cu.add(new InsnNode(Opcodes.IRETURN));
        cu.add(cuCheckPanic);
        cu.add(fullFrame(new Object[] { cn.name }, new Object[] {}));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob", "L" + koboldCls + ";"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, koboldCls, "isPanicked", "()Z", false));
        cu.add(new JumpInsnNode(Opcodes.IFEQ, cuScan));
        cu.add(new InsnNode(Opcodes.ICONST_0));
        cu.add(new InsnNode(Opcodes.IRETURN));
        cu.add(cuScan);
        cu.add(fullFrame(new Object[] { cn.name }, new Object[] {}));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob", "L" + koboldCls + ";"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, koboldCls, "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        cu.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        cu.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
        cu.add(new JumpInsnNode(Opcodes.IFNE, cuFalse));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob", "L" + koboldCls + ";"));
        cu.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EquipmentSlot", "MAINHAND", "Lnet/minecraft/world/entity/EquipmentSlot;"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, koboldCls, "getItemBySlot", "(Lnet/minecraft/world/entity/EquipmentSlot;)Lnet/minecraft/world/item/ItemStack;", false));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        cu.add(new JumpInsnNode(Opcodes.IFEQ, cuFalse));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob", "L" + koboldCls + ";"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, koboldCls, "level", "()L" + LEVEL + ";", false));
        cu.add(new LdcInsnNode(Type.getType("L" + itemEntCls + ";")));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob", "L" + koboldCls + ";"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, koboldCls, "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
        cu.add(new LdcInsnNode(8.0D));
        cu.add(new LdcInsnNode(8.0D));
        cu.add(new LdcInsnNode(8.0D));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(DDD)Lnet/minecraft/world/phys/AABB;", false));
        cu.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "ALLOWED_ITEMS", "L" + PREDICATE + ";"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntitiesOfClass", "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;L" + PREDICATE + ";)Ljava/util/List;", false));
        cu.add(new VarInsnNode(Opcodes.ASTORE, 1));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cu.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        cu.add(new JumpInsnNode(Opcodes.IFEQ, cuFound));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new InsnNode(Opcodes.ACONST_NULL));
        cu.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, MARKER_PREFIX + "targetBread", "L" + itemEntCls + ";"));
        cu.add(new InsnNode(Opcodes.ICONST_0));
        cu.add(new InsnNode(Opcodes.IRETURN));
        cu.add(cuFound);
        cu.add(fullFrame(new Object[] { cn.name, "java/util/List" }, new Object[] {}));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cu.add(new InsnNode(Opcodes.ICONST_0));
        cu.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        cu.add(new TypeInsnNode(Opcodes.CHECKCAST, itemEntCls));
        cu.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, MARKER_PREFIX + "targetBread", "L" + itemEntCls + ";"));
        cu.add(new InsnNode(Opcodes.ICONST_1));
        cu.add(new InsnNode(Opcodes.IRETURN));
        cu.add(cuFalse);
        cu.add(fullFrame(new Object[] { cn.name }, new Object[] {}));
        cu.add(new InsnNode(Opcodes.ICONST_0));
        cu.add(new InsnNode(Opcodes.IRETURN));

        // Rewrite start() to reuse cached targetBread
        start.instructions.clear();
        start.tryCatchBlocks.clear();
        start.localVariables = null;
        InsnList st = start.instructions;
        LabelNode stEnd = new LabelNode();
        st.add(new VarInsnNode(Opcodes.ALOAD, 0));
        st.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, MARKER_PREFIX + "targetBread", "L" + itemEntCls + ";"));
        st.add(new VarInsnNode(Opcodes.ASTORE, 1));
        st.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.add(new JumpInsnNode(Opcodes.IFNULL, stEnd));
        st.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, itemEntCls, "isAlive", "()Z", false));
        st.add(new JumpInsnNode(Opcodes.IFEQ, stEnd));
        st.add(new VarInsnNode(Opcodes.ALOAD, 0));
        st.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob", "L" + koboldCls + ";"));
        st.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, koboldCls, "getNavigation", "()Lnet/minecraft/world/entity/ai/navigation/PathNavigation;", false));
        st.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.add(new LdcInsnNode((double) 1.2F));
        st.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/navigation/PathNavigation", "moveTo", "(Lnet/minecraft/world/entity/Entity;D)Z", false));
        st.add(new InsnNode(Opcodes.POP));
        st.add(stEnd);
        st.add(fullFrame(new Object[] { cn.name, itemEntCls }, new Object[] {}));
        st.add(new InsnNode(Opcodes.RETURN));

        // Rewrite tick() to reuse cached targetBread
        tick.instructions.clear();
        tick.tryCatchBlocks.clear();
        tick.localVariables = null;
        InsnList tk = tick.instructions;
        LabelNode tkEnd = new LabelNode();
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, MARKER_PREFIX + "targetBread", "L" + itemEntCls + ";"));
        tk.add(new VarInsnNode(Opcodes.ASTORE, 1));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new JumpInsnNode(Opcodes.IFNULL, tkEnd));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, itemEntCls, "isAlive", "()Z", false));
        tk.add(new JumpInsnNode(Opcodes.IFEQ, tkEnd));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob", "L" + koboldCls + ";"));
        tk.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EquipmentSlot", "MAINHAND", "Lnet/minecraft/world/entity/EquipmentSlot;"));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, koboldCls, "getItemBySlot", "(Lnet/minecraft/world/entity/EquipmentSlot;)Lnet/minecraft/world/item/ItemStack;", false));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        tk.add(new JumpInsnNode(Opcodes.IFEQ, tkEnd));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob", "L" + koboldCls + ";"));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, koboldCls, "getNavigation", "()Lnet/minecraft/world/entity/ai/navigation/PathNavigation;", false));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new LdcInsnNode((double) 1.2F));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/navigation/PathNavigation", "moveTo", "(Lnet/minecraft/world/entity/Entity;D)Z", false));
        tk.add(new InsnNode(Opcodes.POP));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob", "L" + koboldCls + ";"));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, koboldCls, "getLookControl", "()Lnet/minecraft/world/entity/ai/control/LookControl;", false));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, itemEntCls, "getX", "()D", false));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, itemEntCls, "getY", "()D", false));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, itemEntCls, "getZ", "()D", false));
        tk.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/entity/ai/control/LookControl", "setLookAt", "(DDD)V", true));
        tk.add(tkEnd);
        tk.add(fullFrame(new Object[] { cn.name, itemEntCls }, new Object[] {}));
        tk.add(new InsnNode(Opcodes.RETURN));

        // Add stop() to clear reference cleanly (avoids retaining discarded ItemEntity)
        if (!hasMethod(cn, "stop")) {
            MethodNode stop = new MethodNode(Opcodes.ACC_PUBLIC, "stop", "()V", null, null);
            stop.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            stop.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            stop.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, MARKER_PREFIX + "targetBread", "L" + itemEntCls + ";"));
            stop.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(stop);
        }
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 25. UrGhastFlightGoal.canUse: only rebuild pointsToVisit when empty
    // ------------------------------------------------------------------
    private static byte[] patchUrGhastFlightGoal(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "pathCacheFix")) return null;
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        VarInsnNode startAssign = null;
        FieldInsnNode endPut = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "createPath".equals(mi.name)
                    && mi.getNext() instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "pointsToVisit".equals(fi.name)) {
                AbstractInsnNode p2 = mi.getPrevious();
                AbstractInsnNode p1 = p2 != null ? p2.getPrevious() : null;
                if (p1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    startAssign = vi;
                    endPut = fi;
                    break;
                }
            }
        }
        if (startAssign == null || endPut == null) {
            throw new IllegalStateException("Missing createPath assignment in UrGhastFlightGoal.canUse");
        }
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "pathCacheFix", "Z", null, Integer.valueOf(1)));

        LabelNode lSkip = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pointsToVisit", "Ljava/util/List;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
        mn.instructions.insertBefore(startAssign, guard);
        mn.instructions.insert(endPut, lSkip);
        ensureFrame(mn.instructions, lSkip, new Object[] { cn.name, "net/minecraft/world/entity/ai/control/MoveControl" }, new Object[] {});
        return writeAndVerify(cn);
    }

    // ------------------------------------------------------------------
    // 26. EntityEvents: onCasketBreak (|| -> &&), multiplayer health heal, client Enderman skip
    // ------------------------------------------------------------------
    private static byte[] patchEntityEvents(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        if (hasField(cn, MARKER_PREFIX + "entityEventsFix")) return null;

        // (a) onCasketBreak: PermissionCheck.check -> IFEQ cancel should be IFNE return (allow admin)
        MethodNode casket = findMethod(cn, "onCasketBreak", "(Lnet/neoforged/neoforge/event/level/block/BreakBlockEvent;)V");
        JumpInsnNode adminCheckJump = null;
        LabelNode returnLabel = null;
        for (AbstractInsnNode n = casket.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/server/permissions/PermissionCheck".equals(mi.owner)
                    && "check".equals(mi.name)
                    && mi.getNext() instanceof JumpInsnNode ji
                    && ji.getOpcode() == Opcodes.IFEQ) {
                adminCheckJump = ji;
            }
            if (n instanceof InsnNode insn && insn.getOpcode() == Opcodes.RETURN) {
                AbstractInsnNode p = insn.getPrevious();
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                if (p instanceof LabelNode ln) returnLabel = ln;
            }
        }
        if (adminCheckJump == null || returnLabel == null) {
            throw new IllegalStateException("Missing anchors in EntityEvents.onCasketBreak");
        }

        // (b) adjustEntityHealthInMultiplayerFights: setHealth(getMaxHealth()) after addPermanentModifier
        MethodNode mpHealth = findMethod(cn, "adjustEntityHealthInMultiplayerFights", "(Lnet/neoforged/neoforge/event/entity/living/FinalizeSpawnEvent;)V");
        MethodInsnNode addModCall = null;
        for (AbstractInsnNode n = mpHealth.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/world/entity/ai/attributes/AttributeInstance".equals(mi.owner)
                    && "addPermanentModifier".equals(mi.name)) {
                addModCall = mi;
                break;
            }
        }
        if (addModCall == null) {
            throw new IllegalStateException("Missing addPermanentModifier in EntityEvents.adjustEntityHealthInMultiplayerFights");
        }

        // (c) stopEndermenFromGrabbingBlocksInTF: skip on client side
        MethodNode enderman = findMethod(cn, "stopEndermenFromGrabbingBlocksInTF", "(Lnet/neoforged/neoforge/event/entity/EntityJoinLevelEvent;)V");
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, MARKER_PREFIX + "entityEventsFix", "Z", null, Integer.valueOf(1)));

        // Apply (a)
        adminCheckJump.setOpcode(Opcodes.IFNE);
        adminCheckJump.label = returnLabel;

        // Apply (b)
        InsnList heal = new InsnList();
        heal.add(new VarInsnNode(Opcodes.ALOAD, 1));
        heal.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/living/FinalizeSpawnEvent", "getEntity", "()Lnet/minecraft/world/entity/Mob;", false));
        heal.add(new VarInsnNode(Opcodes.ALOAD, 1));
        heal.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/living/FinalizeSpawnEvent", "getEntity", "()Lnet/minecraft/world/entity/Mob;", false));
        heal.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "getMaxHealth", "()F", false));
        heal.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "setHealth", "(F)V", false));
        mpHealth.instructions.insert(addModCall, heal);

        // Apply (c)
        LabelNode lServer = new LabelNode();
        InsnList ePre = new InsnList();
        ePre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ePre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/EntityJoinLevelEvent", "getLevel", "()L" + LEVEL + ";", false));
        ePre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        ePre.add(new JumpInsnNode(Opcodes.IFEQ, lServer));
        ePre.add(new InsnNode(Opcodes.RETURN));
        ePre.add(lServer);
        ePre.add(fullFrame(new Object[] { cn.name, "net/neoforged/neoforge/event/entity/EntityJoinLevelEvent" }, new Object[] {}));
        enderman.instructions.insert(ePre);

        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = "--check".equals(args[0]);
        Path workDir = Path.of(args[1]);
        int patched = 0;
        int already = 0;

        // 1) New helper class
        Path helperPath = workDir.resolve("twilightforest/util/OalgoMobAiUtil.class");
        if (Files.exists(helperPath)) {
            already++;
        } else {
            patched++;
            if (!checkOnly) {
                Files.createDirectories(helperPath.getParent());
                Files.write(helperPath, buildHelperClass());
            }
        }

        // 2) Target patches
        Map<String, java.util.function.BiFunction<byte[], Boolean, byte[]>> tasks = new LinkedHashMap<>();
        tasks.put("twilightforest/entity/ai/goal/YetiRampageGoal.class", PatchTfMobAi::patchYetiRampageGoal);
        tasks.put("twilightforest/entity/ai/control/NoClipMoveControl.class", PatchTfMobAi::patchNoClipMoveControl);
        tasks.put("twilightforest/entity/ai/goal/HoverSummonGoal.class", (d, c) -> patchHoverGoalDivZero(d, c, "hoverDivGuard", 8, 10, 12, 14, new Object[] {
            "twilightforest/entity/ai/goal/HoverSummonGoal", "net/minecraft/world/entity/LivingEntity",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE
        }));
        tasks.put("twilightforest/entity/ai/goal/HoverThenDropGoal.class", (d, c) -> patchHoverGoalDivZero(d, c, "hoverDivGuard", 7, 9, 11, 13, new Object[] {
            "twilightforest/entity/ai/goal/HoverThenDropGoal",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE
        }));
        tasks.put("twilightforest/entity/boss/UrGhast.class", PatchTfMobAi::patchUrGhast);
        tasks.put("twilightforest/entity/ai/goal/UrGhastAttackGoal.class", (d, c) -> patchGhastAttackGoal(d, c, "twilightforest/entity/boss/UrGhast", "ghast"));
        tasks.put("twilightforest/entity/ai/goal/GhastguardAttackGoal.class", (d, c) -> patchGhastAttackGoal(d, c, "twilightforest/entity/monster/CarminiteGhastguard", "ghast"));
        tasks.put("twilightforest/entity/monster/WinterWolf.class", PatchTfMobAi::patchWinterWolf);
        tasks.put("twilightforest/util/entities/EntityUtil.class", PatchTfMobAi::patchEntityUtil);
        tasks.put("twilightforest/entity/boss/IBossLootBuffer.class", PatchTfMobAi::patchIBossLootBuffer);
        tasks.put("twilightforest/entity/boss/HydraHeadContainer.class", PatchTfMobAi::patchHydraHeadContainer);
        tasks.put("twilightforest/entity/boss/Hydra.class", PatchTfMobAi::patchHydra);
        tasks.put("twilightforest/entity/boss/Naga.class", PatchTfMobAi::patchNaga);
        tasks.put("twilightforest/entity/boss/BaseTFBoss.class", PatchTfMobAi::patchBaseTFBoss);
        tasks.put("twilightforest/entity/boss/KnightPhantom.class", PatchTfMobAi::patchKnightPhantom);
        tasks.put("twilightforest/entity/ai/goal/AvoidAnyEntityGoal.class", PatchTfMobAi::patchAvoidAnyEntityGoal);
        tasks.put("twilightforest/entity/ai/goal/ChargeAttackGoal.class", PatchTfMobAi::patchChargeAttackGoal);
        tasks.put("twilightforest/entity/ai/goal/RedcapBaseGoal.class", PatchTfMobAi::patchRedcapBaseGoal);
        tasks.put("twilightforest/entity/ai/goal/CubeMoveToRedstoneSymbolsGoal.class", PatchTfMobAi::patchCubeMoveGoal);
        tasks.put("twilightforest/entity/boss/Lich.class", PatchTfMobAi::patchLich);
        tasks.put("twilightforest/entity/ai/goal/LichPopMobsGoal.class", PatchTfMobAi::patchLichPopMobsGoal);
        tasks.put("twilightforest/entity/monster/LichMinion.class", PatchTfMobAi::patchLichMinion);
        tasks.put("twilightforest/entity/monster/Kobold$SeekBreadGoal.class", PatchTfMobAi::patchKoboldSeekBread);
        tasks.put("twilightforest/entity/ai/goal/UrGhastFlightGoal.class", PatchTfMobAi::patchUrGhastFlightGoal);
        tasks.put("twilightforest/events/EntityEvents.class", PatchTfMobAi::patchEntityEvents);

        for (Map.Entry<String, java.util.function.BiFunction<byte[], Boolean, byte[]>> e : tasks.entrySet()) {
            Path p = workDir.resolve(e.getKey());
            if (!Files.exists(p)) {
                throw new IllegalStateException("Missing target class: " + e.getKey());
            }
            byte[] in = Files.readAllBytes(p);
            byte[] out = e.getValue().apply(in, checkOnly);
            if (out == null) {
                already++;
            } else {
                patched++;
                if (!checkOnly) {
                    Files.write(p, out);
                }
            }
        }
        System.out.println("RESULT patched=" + patched + " already=" + already + " total=" + (patched + already));
    }
}
"""


def write_jar_with_additions(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Atomically rewrite jar_path applying replacements & new entries deterministically.
    Preserves original entry order, dates, attributes, and ZIP_STORED on nested .jar entries.
    """
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            existing = {info.filename for info in zin.infolist()}
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
                for name in sorted(replacements.keys()):
                    if name in existing:
                        continue
                    out_info = zipfile.ZipInfo(name, date_time=FIXED_DATE_TIME)
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, replacements[name])
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt ZIP entry in {jar_path.name}: {bad}")
            bad_jij = [
                zi.filename
                for zi in zchk.infolist()
                if zi.filename.startswith("META-INF/jarjar/")
                and zi.filename.endswith(".jar")
                and zi.compress_type != zipfile.ZIP_STORED
            ]
            if bad_jij:
                raise ValueError(f"Nested JiJ not ZIP_STORED: {bad_jij}")
        os.replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def compile_patcher(tmp: Path, asm_cp: str) -> tuple[str, Path]:
    javac_exe, java_exe = find_java_tools()
    src = tmp / "PatchTfMobAi.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    out_dir = tmp / "tool_classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [javac_exe, "-cp", asm_cp, "-d", str(out_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java_exe, out_dir


def run_on_jar(jar_path: Path, check_only: bool, asm_dir: str | None = None) -> tuple[int, int]:
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="tf_mob_ai_") as td:
        tmp = Path(td)
        java_exe, tool_dir = compile_patcher(tmp, asm_cp)
        work_dir = tmp / "classes"
        work_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel in names:
                    dst = work_dir / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(zf.read(rel))
        mode = "--check" if check_only else "--apply"
        cp = os.pathsep.join([asm_cp, str(tool_dir)])
        proc = subprocess.run(
            [java_exe, "-Xverify:all", "-cp", cp, "PatchTfMobAi", mode, str(work_dir)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"PatchTfMobAi failed:\n{proc.stdout}\n{proc.stderr}")
        line = proc.stdout.strip().splitlines()[-1]
        parts = dict(kv.split("=") for kv in line.split()[1:])
        patched = int(parts["patched"])
        already = int(parts["already"])
        if not check_only and patched > 0:
            replacements: dict[str, bytes] = {}
            for rel in TARGET_CLASSES:
                p = work_dir / rel
                if p.is_file():
                    replacements[rel] = p.read_bytes()
            write_jar_with_additions(jar_path, replacements)
        return patched, already


def verify_javap(jar_path: Path) -> int:
    javap_exe = find_java_tool("javap")
    class_names = [rel[:-6].replace("/", ".") for rel in TARGET_CLASSES]
    proc = subprocess.run(
        [javap_exe, "-cp", str(jar_path), "-p", "-c", "-v", *class_names],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javap failed (rc={proc.returncode}):\n{proc.stderr[:2000]}")
    errs = sum(1 for ln in (proc.stdout + proc.stderr).splitlines() if ln.startswith("Error:"))
    if errs:
        raise RuntimeError(f"javap reported {errs} Error(s)")
    return errs


def verify_bad_jij(jar_path: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        return sum(
            1
            for zi in zf.infolist()
            if zi.filename.startswith("META-INF/jarjar/")
            and zi.filename.endswith(".jar")
            and zi.compress_type != zipfile.ZIP_STORED
        )


def self_test(jar_path: Path, asm_dir: str | None = None) -> int:
    with tempfile.TemporaryDirectory(prefix="tf_mob_ai_selftest_") as td:
        tmp = Path(td)
        c1 = tmp / "a.jar"
        c2 = tmp / "b.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        # Negative check on unpatched copy
        neg_p, neg_a = run_on_jar(c1, True, asm_dir)
        neg_ok = neg_p == len(TARGET_CLASSES) and neg_a == 0

        # Apply #1
        p1, a1 = run_on_jar(c1, False, asm_dir)
        h1 = sha256_file(c1)
        chk1_p, chk1_a = run_on_jar(c1, True, asm_dir)

        # Idempotency: Apply #2 on already-patched copy
        p2, a2 = run_on_jar(c1, False, asm_dir)
        h1b = sha256_file(c1)
        idem = p2 == 0 and a2 == len(TARGET_CLASSES) and h1 == h1b

        # Determinism: Apply #1 on fresh copy c2
        run_on_jar(c2, False, asm_dir)
        h2 = sha256_file(c2)
        det = h1 == h2

        verify_zip_integrity(c1)
        bad_jij = verify_bad_jij(c1)
        javap_err = verify_javap(c1)
        print(
            f"SELF_TEST r1=({p1}/{a1}) check=({chk1_p}/{chk1_a}) "
            f"IDEM={idem} DET={det} NEG={neg_ok} "
            f"testzip=None bad_jij={bad_jij} javap_err={javap_err} sha256={h1}"
        )
        ok = idem and det and neg_ok and bad_jij == 0 and javap_err == 0
        return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Check whether jar needs patching")
    g.add_argument("--apply", action="store_true", help="Apply patches atomically")
    g.add_argument("--self-test", action="store_true", help="Verify IDEM/DET/NEG/ZIP/javap on temp copies")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars")
    ap.add_argument("jars", nargs="+", type=Path)
    args = ap.parse_args(argv)

    rc = 0
    for jar in args.jars:
        if args.self_test:
            if self_test(jar, args.asm_dir) != 0:
                rc = 1
        elif args.check:
            p, a = run_on_jar(jar, True, args.asm_dir)
            state = "PATCHED" if p == 0 else "NEEDS_PATCH"
            print(f"{jar.name}: {state} (pending={p}, already={a})")
            if p > 0:
                rc = 1
        else:
            p, a = run_on_jar(jar, False, args.asm_dir)
            print(f"{jar.name}: APPLIED (patched={p}, already={a}, sha256={sha256_file(jar)})")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
