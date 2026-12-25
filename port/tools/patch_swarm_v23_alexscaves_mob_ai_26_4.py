#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for AlexsCaves-Suite-26.4.jar mob AI,
MC 26.4 dead overrides, client-side ServerLevel cast crashes, and tick hotspots.

Fixes (17 classes in AlexsCaves-Suite-26.4.jar, zero nested JARs):

Group A — Client-side ClassCastException (ClientLevel -> ServerLevel):
  1. MineGuardianEntity.tick():
     Guards the `explodeProgress >= 10.0F` explosion block with
     `if (!this.level().isClientSide())` (previously ran outside the
     server-side block, casting ClientLevel to ServerLevel for canEntityGrief).
  2. MagnetronEntity.tick():
     Guards the `if (!this.isAlive() && shouldDropBlocks())` block with
     `if (!this.level().isClientSide())` (previously cast ClientLevel to
     ServerLevel for GameRules.MOB_GRIEFING when a formed Magnetron died).
  3. TremorzillaEntity.breakBlocksAround(...) & breakBlocksInBoundingBox(...):
     Checks `this.level().isClientSide()` before casting to ServerLevel for
     EventHooks.canEntityGrief(...).

Group B — Dead MC 26.4 Overrides (wrong descriptor, never called by MC 26.4):
  4. LanternfishEntity, RadgillEntity, SeaPigEntity, SweetishFishEntity,
     TrilocarisEntity:
     Adds `protected void handleAirSupply(ServerLevel, int)` forwarding to
     `this.handleAirSupply(int)` so Radgill (acid) and SweetishFish (purple
     soda) no longer suffocate in their home fluids, Trilocaris keeps its
     no-dryout behavior, and Lanternfish/SeaPig keep their custom air capacity.
  5. LuxtructosaurusEntity, TremorzillaEntity, AtlatitanEntity,
     CaramelCubeEntity, FerrouslimeEntity:
     Adds `protected int getBaseExperienceReward(ServerLevel)` forwarding to
     `this.getExperienceReward()` (MC 26.4 LivingEntity.getExperienceReward
     is final and delegates to getBaseExperienceReward(ServerLevel)).

Group C — Severe Tick-Loop Hotspots & AI Correctness:
  6. MagnetUtil.tickMagnetism(Entity):
     Replaces two per-tick PoiManager.findAll(..., range=5, ANY) calls (run
     on EVERY player/mob/item carrying iron/netherite gear) with a single
     PoiManager.getInRange(...) pass using existing predicates & lambdas, plus
     a staggered 4-tick idle throttle when magnetic delta is zero and
     attachment face is DOWN (full 20Hz once any magnet is active).
  7. EntityMixin.ac_collide(...):
     Skips ImmutableList.Builder allocation when
     MagnetUtil.getMovingBlockCollisions(...) returns an empty list.
  8. DeepOneBarterGoal.canUse():
     Moves `this.executionCooldown = 10` inside the
     `altar.getItem(0).is(DEEP_ONE_BARTERS)` branch so empty Abyssal Altars no
     longer trigger a range=64 POI scan every 10 ticks per DeepOne.
  9. DeepOneReactToPlayerGoal.canUse():
     Replaces `level().getEntitiesOfClass(Player.class, aabb)` (1,000 chunk
     sections for inflate(80)) with an O(players) `level.players()` AABB scan.
 10. HullbreakerInspectMobGoal.canUse():
     Throttles `AABB.inflate(80)` LivingEntity scan from `% 10` / `nextInt(60)`
     to `% 40` / `nextInt(240)`.
 11. GloomothFleeMothBallsGoal.canUse():
     Throttles `PoiManager.findClosest(MOTH_BALL, range=20)` from `% 10` /
     `nextInt(20)` to `% 40` / `nextInt(80)`.
 12. ForsakenAttackGoal.tick():
     Plays `FORSAKEN_SCREECH` / `FORSAKEN_AOE` only when `tryAnimation(...)`
     returns true (was spamming sound packets every tick for 30-40 ticks).
 13. LuxtructosaurusEntity.aiStep():
     Skips idle `BlockPos.betweenClosed` (~1,200 blocks/tick) when stationary
     and not colliding/in water except once every 8 ticks.
 14. NotorHologramGoal.tick():
     Fixes typo where `distMonsterToPlayer` measured `monster.distanceTo(notor)`
     instead of `monster.distanceTo(hologram)` (when non-null).

Usage:
    python port/tools/patch_swarm_v23_alexscaves_mob_ai_26_4.py --check [--jar <path>]
    python port/tools/patch_swarm_v23_alexscaves_mob_ai_26_4.py --apply [--jar <path>]
    python port/tools/patch_swarm_v23_alexscaves_mob_ai_26_4.py --self-test [--jar <path>] [--verify-cp <mc_jar>]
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
    find_asm_paths,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\AlexsCaves-Suite-26.4.jar")

TARGET_CLASSES = [
    "com/github/alexmodguy/alexscaves/server/entity/living/MineGuardianEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/MagnetronEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/TremorzillaEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/LanternfishEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/RadgillEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/SeaPigEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/SweetishFishEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/TrilocarisEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/LuxtructosaurusEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/AtlatitanEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/CaramelCubeEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/FerrouslimeEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/util/MagnetUtil.class",
    "com/github/alexmodguy/alexscaves/mixin/EntityMixin.class",
    "com/github/alexmodguy/alexscaves/server/entity/ai/DeepOneBarterGoal.class",
    "com/github/alexmodguy/alexscaves/server/entity/ai/DeepOneReactToPlayerGoal.class",
    "com/github/alexmodguy/alexscaves/server/entity/ai/HullbreakerInspectMobGoal.class",
    "com/github/alexmodguy/alexscaves/server/entity/ai/GloomothFleeMothBallsGoal.class",
    "com/github/alexmodguy/alexscaves/server/entity/ai/ForsakenAttackGoal.class",
    "com/github/alexmodguy/alexscaves/server/entity/ai/NotorHologramGoal.class",
]

JAVA_HELPER = r"""
import java.io.*;
import java.lang.invoke.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAlexsCavesMobAi {
    static final String AC = "com/github/alexmodguy/alexscaves";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    static final String MOB = "net/minecraft/world/entity/Mob";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String DIR = "net/minecraft/core/Direction";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String POI_MANAGER = "net/minecraft/world/entity/ai/village/poi/PoiManager";
    static final String POI_OCC = "net/minecraft/world/entity/ai/village/poi/PoiManager$Occupancy";
    static final String POI_RECORD = "net/minecraft/world/entity/ai/village/poi/PoiRecord";
    static final String EVENT_HOOKS = "net/neoforged/neoforge/event/EventHooks";
    static final String ANIM = "com/github/alexthe666/citadel/animation/Animation";
    static final String SOUND = "net/minecraft/sounds/SoundEvent";
    static final String IMM_BUILDER = "com/google/common/collect/ImmutableList$Builder";
    static final String IMM_LIST = "com/google/common/collect/ImmutableList";
    static final String MAGNET_UTIL = AC + "/server/entity/util/MagnetUtil";
    static final String ENTITY_MIXIN = AC + "/mixin/EntityMixin";
    static final String MINE_GUARDIAN = AC + "/server/entity/living/MineGuardianEntity";
    static final String MAGNETRON = AC + "/server/entity/living/MagnetronEntity";
    static final String TREMORZILLA = AC + "/server/entity/living/TremorzillaEntity";
    static final String LUX = AC + "/server/entity/living/LuxtructosaurusEntity";
    static final String BARTER_GOAL = AC + "/server/entity/ai/DeepOneBarterGoal";
    static final String REACT_GOAL = AC + "/server/entity/ai/DeepOneReactToPlayerGoal";
    static final String HULL_GOAL = AC + "/server/entity/ai/HullbreakerInspectMobGoal";
    static final String GLOO_GOAL = AC + "/server/entity/ai/GloomothFleeMothBallsGoal";
    static final String FORSAKEN_GOAL = AC + "/server/entity/ai/ForsakenAttackGoal";
    static final String NOTOR_GOAL = AC + "/server/entity/ai/NotorHologramGoal";
    static final String DEEP_ONE_TAG = AC + "/server/misc/ACTagRegistry";
    static final String ALTAR_BE = AC + "/server/block/blockentity/AbyssalAltarBlockEntity";
    static final String FORSAKEN = AC + "/server/entity/living/ForsakenEntity";
    static final String SOUND_REG = AC + "/server/misc/ACSoundRegistry";

    static final Set<String> AIR_CLASSES = Set.of(
        AC + "/server/entity/living/LanternfishEntity",
        AC + "/server/entity/living/RadgillEntity",
        AC + "/server/entity/living/SeaPigEntity",
        AC + "/server/entity/living/SweetishFishEntity",
        AC + "/server/entity/living/TrilocarisEntity"
    );

    static final Set<String> XP_CLASSES = Set.of(
        LUX,
        TREMORZILLA,
        AC + "/server/entity/living/AtlatitanEntity",
        AC + "/server/entity/living/CaramelCubeEntity",
        AC + "/server/entity/living/FerrouslimeEntity"
    );

    static final Handle LMF = new Handle(
        Opcodes.H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
        false
    );

    static boolean isReal(AbstractInsnNode n) {
        return !(n instanceof LabelNode) && !(n instanceof LineNumberNode) && !(n instanceof FrameNode);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (n = n.getNext(); n != null; n = n.getNext()) {
            if (isReal(n)) return n;
        }
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (n = n.getPrevious(); n != null; n = n.getPrevious()) {
            if (isReal(n)) return n;
        }
        return null;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static void validateClass(byte[] bytes, String label) {
        ClassNode checkNode = new ClassNode();
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(checkNode, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : checkNode.methods) {
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(checkNode.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeAndVerify(ClassNode cn, String label) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        validateClass(out, label);
        return out;
    }

    // ---- Patches ----

    static int patchHandleAirSupply(ClassNode cn, boolean apply) {
        String desc = "(L" + SERVER_LEVEL + ";I)V";
        if (findMethod(cn, "handleAirSupply", desc) != null) return 0; // already patched
        if (findMethod(cn, "handleAirSupply", "(I)V") == null) {
            throw new IllegalStateException("Missing handleAirSupply(I)V in " + cn.name);
        }
        if (apply) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "handleAirSupply", desc, null, null);
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "handleAirSupply", "(I)V", false));
            mn.instructions.add(new InsnNode(Opcodes.RETURN));
            mn.maxStack = 2;
            mn.maxLocals = 3;
            cn.methods.add(mn);
        }
        return 1;
    }

    static int patchBaseXpReward(ClassNode cn, boolean apply) {
        String desc = "(L" + SERVER_LEVEL + ";)I";
        if (findMethod(cn, "getBaseExperienceReward", desc) != null) return 0; // already patched
        if (findMethod(cn, "getExperienceReward", "()I") == null) {
            throw new IllegalStateException("Missing getExperienceReward()I in " + cn.name);
        }
        if (apply) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "getBaseExperienceReward", desc, null, null);
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getExperienceReward", "()I", false));
            mn.instructions.add(new InsnNode(Opcodes.IRETURN));
            mn.maxStack = 1;
            mn.maxLocals = 2;
            cn.methods.add(mn);
        }
        return 1;
    }

    static int patchMineGuardian(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing MineGuardianEntity.tick()");
        // Already patched check: helper call or isClientSide before remove(KILLED) after explodeProgress >= 10.0f
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && Float.valueOf(10.0f).equals(ldc.cst)) {
                AbstractInsnNode n1 = nextReal(ldc);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 != null && n1.getOpcode() == Opcodes.FCMPL && n2 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFLT) {
                    AbstractInsnNode afterIf = nextReal(j);
                    AbstractInsnNode afterIf2 = afterIf != null ? nextReal(afterIf) : null;
                    // Look ahead to confirm this is the exploding block calling EventHooks.canEntityGrief
                    boolean hasGrief = false;
                    AbstractInsnNode scan = afterIf;
                    for (int k = 0; k < 25 && scan != null; k++, scan = nextReal(scan)) {
                        if (scan instanceof MethodInsnNode mi && "canEntityGrief".equals(mi.name)) {
                            hasGrief = true;
                            break;
                        }
                    }
                    if (!hasGrief) continue;
                    // Already guarded?
                    if (afterIf instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                            && afterIf2 instanceof MethodInsnNode mi && "level".equals(mi.name)) {
                        return 0;
                    }
                    if (apply) {
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINE_GUARDIAN, "level", "()L" + LEVEL + ";", false));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
                        ins.add(new JumpInsnNode(Opcodes.IFNE, j.label));
                        mn.instructions.insert(j, ins);
                    }
                    return 1;
                }
            }
        }
        throw new IllegalStateException("Pattern not found in MineGuardianEntity.tick()");
    }

    static int patchMagnetron(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing MagnetronEntity.tick()");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "shouldDropBlocks".equals(mi.name)) {
                AbstractInsnNode jNode = nextReal(mi);
                if (!(jNode instanceof JumpInsnNode j) || j.getOpcode() != Opcodes.IFEQ) continue;
                AbstractInsnNode a1 = nextReal(j);
                AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                if (a1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                        && a2 instanceof MethodInsnNode m2 && "level".equals(m2.name)) {
                    return 0;
                }
                if (apply) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MAGNETRON, "level", "()L" + LEVEL + ";", false));
                    ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
                    ins.add(new JumpInsnNode(Opcodes.IFNE, j.label));
                    mn.instructions.insert(j, ins);
                }
                return 1;
            }
        }
        throw new IllegalStateException("Pattern not found in MagnetronEntity.tick()");
    }

    static int patchTremorzilla(ClassNode cn, boolean apply) {
        int needed = 0;
        needed += patchBaseXpReward(cn, apply);
        for (String[] sig : new String[][] {
            {"breakBlocksAround", "(L" + VEC3 + ";FZZF)Z"},
            {"breakBlocksInBoundingBox", "(F)Z"},
        }) {
            MethodNode mn = findMethod(cn, sig[0], sig[1]);
            if (mn == null) throw new IllegalStateException("Missing TremorzillaEntity." + sig[0] + sig[1]);
            AbstractInsnNode first = nextReal(mn.instructions.getFirst());
            if (first == null && isReal(mn.instructions.getFirst())) first = mn.instructions.getFirst();
            // Find `isBaby()Z; ifne L_false`
            MethodInsnNode isBaby = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "isBaby".equals(mi.name)) {
                    isBaby = mi;
                    break;
                }
            }
            if (isBaby == null) throw new IllegalStateException("Missing isBaby() in TremorzillaEntity." + sig[0]);
            AbstractInsnNode jNode = nextReal(isBaby);
            if (!(jNode instanceof JumpInsnNode j) || j.getOpcode() != Opcodes.IFNE) {
                throw new IllegalStateException("Unexpected jump after isBaby() in TremorzillaEntity." + sig[0]);
            }
            AbstractInsnNode a1 = nextReal(j);
            AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
            if (a1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                    && a2 instanceof MethodInsnNode m2 && "level".equals(m2.name)) {
                AbstractInsnNode a3 = nextReal(a2);
                if (a3 instanceof MethodInsnNode m3 && "isClientSide".equals(m3.name)) {
                    continue; // already patched
                }
            }
            if (apply) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TREMORZILLA, "level", "()L" + LEVEL + ";", false));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFNE, j.label));
                mn.instructions.insert(j, ins);
            }
            needed++;
        }
        return needed;
    }

    static int patchLux(ClassNode cn, boolean apply) {
        int needed = 0;
        needed += patchBaseXpReward(cn, apply);
        if (findMethod(cn, "oalgo$shouldScanBlocks", "(L" + SERVER_LEVEL + ";L" + ENTITY + ";)Z") == null) {
            MethodNode mn = findMethod(cn, "aiStep", "()V");
            if (mn == null) throw new IllegalStateException("Missing LuxtructosaurusEntity.aiStep()");
            MethodInsnNode target = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && EVENT_HOOKS.equals(mi.owner) && "canEntityGrief".equals(mi.name)) {
                    target = mi;
                    break;
                }
            }
            if (target == null) throw new IllegalStateException("Missing canEntityGrief in LuxtructosaurusEntity.aiStep()");
            if (apply) {
                mn.instructions.set(target, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, LUX, "oalgo$shouldScanBlocks",
                    "(L" + SERVER_LEVEL + ";L" + ENTITY + ";)Z", false
                ));
                MethodNode h = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "oalgo$shouldScanBlocks",
                    "(L" + SERVER_LEVEL + ";L" + ENTITY + ";)Z",
                    null, null
                );
                LabelNode doCheck = new LabelNode();
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY, "xo", "D"));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getX", "()D", false));
                h.instructions.add(new InsnNode(Opcodes.DCMPL));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNE, doCheck));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY, "yo", "D"));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getY", "()D", false));
                h.instructions.add(new InsnNode(Opcodes.DCMPL));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNE, doCheck));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY, "zo", "D"));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getZ", "()D", false));
                h.instructions.add(new InsnNode(Opcodes.DCMPL));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNE, doCheck));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY, "tickCount", "I"));
                h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 7));
                h.instructions.add(new InsnNode(Opcodes.IAND));
                h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, doCheck));
                h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                h.instructions.add(doCheck);
                h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{SERVER_LEVEL, ENTITY}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, EVENT_HOOKS, "canEntityGrief",
                    "(L" + SERVER_LEVEL + ";L" + ENTITY + ";)Z", false
                ));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                h.maxStack = 4;
                h.maxLocals = 2;
                cn.methods.add(h);
            }
            needed++;
        }
        return needed;
    }

    static int patchMagnetUtil(ClassNode cn, boolean apply) {
        if (findMethod(cn, "oalgo$applyNearbyMagnets", "(L" + ENTITY + ";L" + SERVER_LEVEL + ";I)V") != null) {
            return 0;
        }
        // Verify existing helper lambdas exist
        if (findMethod(cn, "lambda$getNearbyAttractingMagnets$0", "(L" + HOLDER + ";)Z") == null
                || findMethod(cn, "lambda$getNearbyRepellingMagnets$0", "(L" + HOLDER + ";)Z") == null
                || findMethod(cn, "lambda$tickMagnetism$0", "(L" + ENTITY + ";IL" + BLOCK_POS + ";)V") == null
                || findMethod(cn, "lambda$tickMagnetism$1", "(L" + ENTITY + ";IL" + BLOCK_POS + ";)V") == null) {
            throw new IllegalStateException("Missing expected MagnetUtil lambdas");
        }
        MethodNode mn = findMethod(cn, "tickMagnetism", "(L" + ENTITY + ";)V");
        if (mn == null) throw new IllegalStateException("Missing MagnetUtil.tickMagnetism");
        // Locate `getNearbyAttractingMagnets -> astore_3 ... aload 4 ... Stream.forEach`
        AbstractInsnNode startNode = null;
        AbstractInsnNode endNode = null;
        int forEachCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (startNode == null && n instanceof MethodInsnNode mi && "getNearbyAttractingMagnets".equals(mi.name)) {
                // Step backwards to `aload 0; invokevirtual blockPosition`
                AbstractInsnNode p = prevReal(n); // iload 2
                p = p != null ? prevReal(p) : null; // aload 1
                p = p != null ? prevReal(p) : null; // invokevirtual blockPosition
                p = p != null ? prevReal(p) : null; // aload 0
                if (!(p instanceof VarInsnNode v) || v.getOpcode() != Opcodes.ALOAD || v.var != 0) {
                    throw new IllegalStateException("Unexpected start of MagnetUtil POI scan");
                }
                startNode = p;
            }
            if (startNode != null && n instanceof MethodInsnNode mi && "forEach".equals(mi.name)) {
                forEachCount++;
                if (forEachCount == 2) {
                    endNode = n;
                    break;
                }
            }
        }
        if (startNode == null || endNode == null) {
            throw new IllegalStateException("Could not match MagnetUtil two-scan block");
        }
        if (apply) {
            // Remove [startNode .. endNode] and insert `aload 0; aload 1; iload 2; invokestatic oalgo$applyNearbyMagnets`
            InsnList call = new InsnList();
            call.add(new VarInsnNode(Opcodes.ALOAD, 0));
            call.add(new VarInsnNode(Opcodes.ALOAD, 1));
            call.add(new VarInsnNode(Opcodes.ILOAD, 2));
            call.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, MAGNET_UTIL, "oalgo$applyNearbyMagnets",
                "(L" + ENTITY + ";L" + SERVER_LEVEL + ";I)V", false
            ));
            mn.instructions.insertBefore(startNode, call);
            AbstractInsnNode cur = startNode;
            while (cur != null) {
                AbstractInsnNode next = cur.getNext();
                if (isReal(cur)) mn.instructions.remove(cur);
                if (cur == endNode) break;
                cur = next;
            }

            // Predicate helper: private static boolean oalgo$isAnyMagnetPoi(Holder holder)
            MethodNode pred = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$isAnyMagnetPoi",
                "(L" + HOLDER + ";)Z",
                null, null
            );
            LabelNode retTrue = new LabelNode();
            pred.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pred.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAGNET_UTIL, "lambda$getNearbyAttractingMagnets$0", "(L" + HOLDER + ";)Z", false));
            pred.instructions.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
            pred.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pred.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAGNET_UTIL, "lambda$getNearbyRepellingMagnets$0", "(L" + HOLDER + ";)Z", false));
            pred.instructions.add(new InsnNode(Opcodes.IRETURN));
            pred.instructions.add(retTrue);
            pred.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{HOLDER}, 0, new Object[]{}));
            pred.instructions.add(new InsnNode(Opcodes.ICONST_1));
            pred.instructions.add(new InsnNode(Opcodes.IRETURN));
            pred.maxStack = 1;
            pred.maxLocals = 1;
            cn.methods.add(pred);

            // Combined helper: private static void oalgo$applyNearbyMagnets(Entity entity, ServerLevel level, int range)
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$applyNearbyMagnets",
                "(L" + ENTITY + ";L" + SERVER_LEVEL + ";I)V",
                null, null
            );
            LabelNode doScan = new LabelNode();
            LabelNode loopHead = new LabelNode();
            LabelNode checkRepel = new LabelNode();
            LabelNode done = new LabelNode();

            // Idle 4-tick staggered throttle ONLY when delta == Vec3.ZERO && dir == Direction.DOWN
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAGNET_UTIL, "getEntityMagneticDelta", "(L" + ENTITY + ";)L" + VEC3 + ";", false));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, VEC3, "ZERO", "L" + VEC3 + ";"));
            h.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, doScan));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAGNET_UTIL, "getEntityMagneticDirection", "(L" + ENTITY + ";)L" + DIR + ";", false));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, DIR, "DOWN", "L" + DIR + ";"));
            h.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, doScan));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY, "tickCount", "I"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getId", "()I", false));
            h.instructions.add(new InsnNode(Opcodes.IADD));
            h.instructions.add(new InsnNode(Opcodes.ICONST_3));
            h.instructions.add(new InsnNode(Opcodes.IAND));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, doScan));
            h.instructions.add(new InsnNode(Opcodes.RETURN));

            // Single PoiManager.getInRange pass
            h.instructions.add(doScan);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{ENTITY, SERVER_LEVEL, Opcodes.INTEGER}, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getPoiManager", "()L" + POI_MANAGER + ";", false));
            Handle targetHandle = new Handle(Opcodes.H_INVOKESTATIC, MAGNET_UTIL, "oalgo$isAnyMagnetPoi", "(L" + HOLDER + ";)Z", false);
            Type predSam = Type.getType("(Ljava/lang/Object;)Z");
            Type predSpec = Type.getType("(L" + HOLDER + ";)Z");
            h.instructions.add(new InvokeDynamicInsnNode("test", "()Ljava/util/function/Predicate;", LMF, predSam, targetHandle, predSpec));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "blockPosition", "()L" + BLOCK_POS + ";", false));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, POI_OCC, "ANY", "L" + POI_OCC + ";"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POI_MANAGER, "getInRange", "(Ljava/util/function/Predicate;L" + BLOCK_POS + ";IL" + POI_OCC + ";)Ljava/util/stream/Stream;", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));

            // while (it.hasNext()) { ... }
            h.instructions.add(loopHead);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ENTITY, SERVER_LEVEL, Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, done));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, POI_RECORD));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POI_RECORD, "getPoiType", "()L" + HOLDER + ";", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAGNET_UTIL, "lambda$getNearbyAttractingMagnets$0", "(L" + HOLDER + ";)Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkRepel));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POI_RECORD, "getPos", "()L" + BLOCK_POS + ";", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAGNET_UTIL, "lambda$tickMagnetism$0", "(L" + ENTITY + ";IL" + BLOCK_POS + ";)V", false));
            h.instructions.add(checkRepel);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{ENTITY, SERVER_LEVEL, Opcodes.INTEGER, "java/util/Iterator", POI_RECORD, HOLDER}, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAGNET_UTIL, "lambda$getNearbyRepellingMagnets$0", "(L" + HOLDER + ";)Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, loopHead));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POI_RECORD, "getPos", "()L" + BLOCK_POS + ";", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAGNET_UTIL, "lambda$tickMagnetism$1", "(L" + ENTITY + ";IL" + BLOCK_POS + ";)V", false));
            h.instructions.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

            h.instructions.add(done);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ENTITY, SERVER_LEVEL, Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            h.maxStack = 5;
            h.maxLocals = 6;
            cn.methods.add(h);
        }
        return 1;
    }

    static int patchEntityMixin(ClassNode cn, boolean apply) {
        if (findMethod(cn, "oalgo$mergeMovingBlockCollisions", "(L" + ENTITY + ";L" + AABB + ";Ljava/util/List;)Ljava/util/List;") != null) {
            return 0;
        }
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("ac_collide".equals(m.name)) { mn = m; break; }
        }
        if (mn == null) throw new IllegalStateException("Missing EntityMixin.ac_collide");
        AbstractInsnNode callGet = null;
        AbstractInsnNode callBuild = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (callGet == null && n instanceof MethodInsnNode mi && MAGNET_UTIL.equals(mi.owner) && "getMovingBlockCollisions".equals(mi.name)) {
                callGet = mi;
            } else if (callGet != null && n instanceof MethodInsnNode mi && IMM_BUILDER.equals(mi.owner) && "build".equals(mi.name)) {
                callBuild = mi;
                break;
            }
        }
        if (callGet == null || callBuild == null) {
            throw new IllegalStateException("Could not match ImmutableList.Builder block in EntityMixin.ac_collide");
        }
        // Confirm `aload 5` sits between builder() and addAll, and `astore 5` follows build()
        AbstractInsnNode store5 = nextReal(callBuild);
        if (!(store5 instanceof VarInsnNode st) || st.getOpcode() != Opcodes.ASTORE) {
            throw new IllegalStateException("Expected astore after ImmutableList.Builder.build()");
        }
        int listSlot = st.var;
        if (apply) {
            // Replace [callGet .. callBuild] with: aload listSlot; invokestatic oalgo$mergeMovingBlockCollisions
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, listSlot));
            rep.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, ENTITY_MIXIN, "oalgo$mergeMovingBlockCollisions",
                "(L" + ENTITY + ";L" + AABB + ";Ljava/util/List;)Ljava/util/List;", false
            ));
            mn.instructions.insertBefore(callGet, rep);
            AbstractInsnNode cur = callGet;
            while (cur != null) {
                AbstractInsnNode next = cur.getNext();
                if (isReal(cur)) mn.instructions.remove(cur);
                if (cur == callBuild) break;
                cur = next;
            }
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$mergeMovingBlockCollisions",
                "(L" + ENTITY + ";L" + AABB + ";Ljava/util/List;)Ljava/util/List;",
                null, null
            );
            LabelNode nonEmpty = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, MAGNET_UTIL, "getMovingBlockCollisions",
                "(L" + ENTITY + ";L" + AABB + ";)Ljava/util/List;", false
            ));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(nonEmpty);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ENTITY, AABB, "java/util/List", "java/util/List"}, 0, new Object[]{}));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IMM_LIST, "builder", "()L" + IMM_BUILDER + ";", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IMM_BUILDER, "addAll", "(Ljava/lang/Iterable;)L" + IMM_BUILDER + ";", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IMM_BUILDER, "addAll", "(Ljava/lang/Iterable;)L" + IMM_BUILDER + ";", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IMM_BUILDER, "build", "()L" + IMM_LIST + ";", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 2;
            h.maxLocals = 4;
            cn.methods.add(h);
        }
        return 1;
    }

    static int patchDeepOneBarterGoal(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        if (mn == null) throw new IllegalStateException("Missing DeepOneBarterGoal.canUse()");
        // Match: astore_3 (after AbyssalAltarBlockEntity checkcast) ; aload_0 ; bipush 10 ; putfield executionCooldown ; aload_3 ... ItemStack.is ; ifeq
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof TypeInsnNode ti) || ti.getOpcode() != Opcodes.CHECKCAST || !ALTAR_BE.equals(ti.desc)) continue;
            AbstractInsnNode st = nextReal(ti);
            AbstractInsnNode c1 = st != null ? nextReal(st) : null;
            AbstractInsnNode c2 = c1 != null ? nextReal(c1) : null;
            AbstractInsnNode c3 = c2 != null ? nextReal(c2) : null;
            if (c1 instanceof FieldInsnNode) continue;
            if (c1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                    && c2 instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 10
                    && c3 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "executionCooldown".equals(fi.name)) {
                // Find the `ItemStack.is -> ifeq` right after
                AbstractInsnNode scan = nextReal(c3);
                JumpInsnNode ifeq = null;
                for (int k = 0; k < 10 && scan != null; k++, scan = nextReal(scan)) {
                    if (scan instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                        ifeq = j;
                        break;
                    }
                }
                if (ifeq == null) throw new IllegalStateException("Missing ifeq after DEEP_ONE_BARTERS check");
                if (apply) {
                    mn.instructions.remove(c1);
                    mn.instructions.remove(c2);
                    mn.instructions.remove(c3);
                    InsnList move = new InsnList();
                    move.add(c1);
                    move.add(c2);
                    move.add(c3);
                    mn.instructions.insert(ifeq, move);
                }
                return 1;
            }
            // Already moved: confirm executionCooldown = 10 sits right after ifeq
            AbstractInsnNode scan = nextReal(st);
            for (int k = 0; k < 12 && scan != null; k++, scan = nextReal(scan)) {
                if (scan instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "executionCooldown".equals(fi.name)) {
                    return 0;
                }
            }
        }
        throw new IllegalStateException("Pattern not found in DeepOneBarterGoal.canUse()");
    }

    static int patchDeepOneReactGoal(ClassNode cn, boolean apply) {
        if (findMethod(cn, "oalgo$getNearbyPlayers", "(L" + LEVEL + ";L" + AABB + ";)Ljava/util/List;") != null) {
            return 0;
        }
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        if (mn == null) throw new IllegalStateException("Missing DeepOneReactToPlayerGoal.canUse()");
        MethodInsnNode call = null;
        AbstractInsnNode ldcPlayer = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && LEVEL.equals(mi.owner) && "getEntitiesOfClass".equals(mi.name)) {
                call = mi;
                AbstractInsnNode p = prevReal(mi); // aload 4 (aabb)
                ldcPlayer = p != null ? prevReal(p) : null;
                break;
            }
        }
        if (call == null || !(ldcPlayer instanceof LdcInsnNode ldc) || !Type.getObjectType(PLAYER).equals(ldc.cst)) {
            throw new IllegalStateException("Pattern not found in DeepOneReactToPlayerGoal.canUse()");
        }
        if (apply) {
            mn.instructions.remove(ldcPlayer);
            mn.instructions.set(call, new MethodInsnNode(
                Opcodes.INVOKESTATIC, REACT_GOAL, "oalgo$getNearbyPlayers",
                "(L" + LEVEL + ";L" + AABB + ";)Ljava/util/List;", false
            ));
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$getNearbyPlayers",
                "(L" + LEVEL + ";L" + AABB + ";)Ljava/util/List;",
                null, null
            );
            LabelNode notEmpty = new LabelNode();
            LabelNode loopHead = new LabelNode();
            LabelNode nextIter = new LabelNode();
            LabelNode gotList = new LabelNode();
            LabelNode loopEnd = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "players", "()Ljava/util/List;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, notEmpty));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));

            h.instructions.add(notEmpty);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{LEVEL, AABB, "java/util/List"}, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3)); // out
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4)); // i
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5)); // n

            h.instructions.add(loopHead);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{LEVEL, AABB, "java/util/List", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
            h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopEnd));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, PLAYER));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "getBoundingBox", "()L" + AABB + ";", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "intersects", "(L" + AABB + ";)Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, nextIter));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, gotList));
            h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            h.instructions.add(gotList);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{LEVEL, AABB, "java/util/List", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, PLAYER}, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(nextIter);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{LEVEL, AABB, "java/util/List", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            h.instructions.add(new IincInsnNode(4, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

            h.instructions.add(loopEnd);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{LEVEL, AABB, "java/util/List", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            LabelNode retOut = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, retOut));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(retOut);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{LEVEL, AABB, "java/util/List", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 2;
            h.maxLocals = 7;
            cn.methods.add(h);
        }
        return 1;
    }

    static int patchThrottleCanUse(ClassNode cn, long oldMod, long newMod, int oldRand, int newRand, boolean apply) {
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        if (mn == null) throw new IllegalStateException("Missing canUse() in " + cn.name);
        int patched = 0;
        boolean hasNewMod = false, hasNewRand = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && Long.valueOf(oldMod).equals(ldc.cst)) {
                if (apply) ldc.cst = newMod;
                patched++;
            } else if (n instanceof LdcInsnNode ldc && Long.valueOf(newMod).equals(ldc.cst)) {
                hasNewMod = true;
            } else if (n instanceof IntInsnNode ii && (ii.getOpcode() == Opcodes.BIPUSH || ii.getOpcode() == Opcodes.SIPUSH) && ii.operand == oldRand) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof MethodInsnNode mi && "nextInt".equals(mi.name)) {
                    if (apply) {
                        ii.setOpcode(newRand > 127 ? Opcodes.SIPUSH : Opcodes.BIPUSH);
                        ii.operand = newRand;
                    }
                    patched++;
                }
            } else if (n instanceof IntInsnNode ii && ii.operand == newRand) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof MethodInsnNode mi && "nextInt".equals(mi.name)) {
                    hasNewRand = true;
                }
            }
        }
        if (patched == 0 && (!hasNewMod || !hasNewRand)) {
            throw new IllegalStateException("Throttle pattern not found in " + cn.name + ".canUse()");
        }
        if (apply && patched > 0) {
            boolean okMod = false, okRand = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && Long.valueOf(newMod).equals(ldc.cst)) okMod = true;
                if (n instanceof IntInsnNode ii && ii.operand == newRand) {
                    AbstractInsnNode nxt = nextReal(n);
                    if (nxt instanceof MethodInsnNode mi && "nextInt".equals(mi.name)) okRand = true;
                }
            }
            if (!okMod || !okRand) {
                throw new IllegalStateException("Throttle verification failed in " + cn.name + ".canUse()");
            }
        }
        return patched;
    }

    static int patchForsakenGoal(ClassNode cn, boolean apply) {
        if (findMethod(cn, "oalgo$tryAnimAndPlay", "(L" + ANIM + ";L" + SOUND + ";)V") != null) {
            return 0;
        }
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing ForsakenAttackGoal.tick()");
        int found = 0;
        List<AbstractInsnNode[]> spans = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof MethodInsnNode mi) || !FORSAKEN_GOAL.equals(mi.owner) || !"tryAnimation".equals(mi.name)) continue;
            AbstractInsnNode pop = nextReal(mi);
            if (pop == null || pop.getOpcode() != Opcodes.POP) continue;
            // Confirm next playSound is FORSAKEN_SCREECH or FORSAKEN_AOE
            AbstractInsnNode scan = nextReal(pop);
            FieldInsnNode soundField = null;
            MethodInsnNode playCall = null;
            for (int k = 0; k < 14 && scan != null; k++, scan = nextReal(scan)) {
                if (scan instanceof FieldInsnNode fi && SOUND_REG.equals(fi.owner)
                        && ("FORSAKEN_SCREECH".equals(fi.name) || "FORSAKEN_AOE".equals(fi.name))) {
                    soundField = fi;
                }
                if (soundField != null && scan instanceof MethodInsnNode m2 && "playSound".equals(m2.name)) {
                    playCall = m2;
                    break;
                }
            }
            if (soundField == null || playCall == null) continue;
            spans.add(new AbstractInsnNode[]{mi, pop, soundField, playCall});
            found++;
        }
        if (found != 2) throw new IllegalStateException("Expected 2 sonic tryAnimation+playSound pairs in ForsakenAttackGoal.tick(), got " + found);
        if (apply) {
            for (AbstractInsnNode[] sp : spans) {
                AbstractInsnNode tryCall = sp[0];
                AbstractInsnNode playCall = sp[3];
                FieldInsnNode soundField = (FieldInsnNode) sp[2];
                // Replace [tryCall .. playCall] with:
                // (stack already has `this, ANIM`)
                // getstatic SOUND_REG.<soundField>; invokevirtual get(); checkcast SoundEvent; invokevirtual oalgo$tryAnimAndPlay
                InsnList rep = new InsnList();
                rep.add(new FieldInsnNode(Opcodes.GETSTATIC, SOUND_REG, soundField.name, soundField.desc));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder", "get", "()Ljava/lang/Object;", false));
                rep.add(new TypeInsnNode(Opcodes.CHECKCAST, SOUND));
                rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FORSAKEN_GOAL, "oalgo$tryAnimAndPlay", "(L" + ANIM + ";L" + SOUND + ";)V", false));
                mn.instructions.insertBefore(tryCall, rep);
                AbstractInsnNode cur = tryCall;
                while (cur != null) {
                    AbstractInsnNode next = cur.getNext();
                    if (isReal(cur)) mn.instructions.remove(cur);
                    if (cur == playCall) break;
                    cur = next;
                }
            }
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE,
                "oalgo$tryAnimAndPlay",
                "(L" + ANIM + ";L" + SOUND + ";)V",
                null, null
            );
            LabelNode end = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FORSAKEN_GOAL, "tryAnimation", "(L" + ANIM + ";)Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, end));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, FORSAKEN_GOAL, "entity", "L" + FORSAKEN + ";"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, FORSAKEN_GOAL, "entity", "L" + FORSAKEN + ";"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FORSAKEN, "getSoundVolume", "()F", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, FORSAKEN_GOAL, "entity", "L" + FORSAKEN + ";"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FORSAKEN, "getVoicePitch", "()F", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FORSAKEN, "playSound", "(L" + SOUND + ";FF)V", false));
            h.instructions.add(end);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{FORSAKEN_GOAL, ANIM, SOUND}, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            h.maxStack = 4;
            h.maxLocals = 3;
            cn.methods.add(h);
        }
        return 1;
    }

    static int patchNotorGoal(ClassNode cn, boolean apply) {
        if (findMethod(cn, "oalgo$pickTarget", "(L" + ENTITY + ";L" + ENTITY + ";)L" + ENTITY + ";") != null) {
            return 0;
        }
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing NotorHologramGoal.tick()");
        // Find the SECOND consecutive `monster.distanceTo(notor)` (pc 356..364 -> dstore 6)
        List<MethodInsnNode> distCalls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && MOB.equals(mi.owner) && "distanceTo".equals(mi.name)) {
                AbstractInsnNode f2d = nextReal(mi);
                AbstractInsnNode dst = f2d != null ? nextReal(f2d) : null;
                if (f2d != null && f2d.getOpcode() == Opcodes.F2D && dst instanceof VarInsnNode v && v.getOpcode() == Opcodes.DSTORE) {
                    distCalls.add(mi);
                }
            }
        }
        if (distCalls.size() != 2) throw new IllegalStateException("Expected 2 distanceTo->f2d->dstore in NotorHologramGoal.tick(), got " + distCalls.size());
        if (apply) {
            MethodInsnNode second = distCalls.get(1);
            // Replace `distanceTo(notor)` with `aload 1; invokestatic oalgo$pickTarget(notor, hologram); invokevirtual Mob.distanceTo`
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1)); // hologram entity (local 1)
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NOTOR_GOAL, "oalgo$pickTarget", "(L" + ENTITY + ";L" + ENTITY + ";)L" + ENTITY + ";", false));
            mn.instructions.insertBefore(second, ins);

            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$pickTarget",
                "(L" + ENTITY + ";L" + ENTITY + ";)L" + ENTITY + ";",
                null, null
            );
            LabelNode useFallback = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, useFallback));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(useFallback);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{ENTITY, ENTITY}, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 1;
            h.maxLocals = 2;
            cn.methods.add(h);
        }
        return 1;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        int totalChanges = 0;

        try (DirectoryStream<Path> ds = Files.newDirectoryStream(inDir, "*.class")) {
            List<Path> files = new ArrayList<>();
            for (Path p : ds) files.add(p);
            files.sort(Comparator.naturalOrder());

            for (Path f : files) {
                byte[] raw = Files.readAllBytes(f);
                ClassNode cn = new ClassNode();
                new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
                int c = 0;
                if (AIR_CLASSES.contains(cn.name)) c += patchHandleAirSupply(cn, apply);
                else if (cn.name.equals(MINE_GUARDIAN)) c += patchMineGuardian(cn, apply);
                else if (cn.name.equals(MAGNETRON)) c += patchMagnetron(cn, apply);
                else if (cn.name.equals(TREMORZILLA)) c += patchTremorzilla(cn, apply);
                else if (cn.name.equals(LUX)) c += patchLux(cn, apply);
                else if (XP_CLASSES.contains(cn.name)) c += patchBaseXpReward(cn, apply);
                else if (cn.name.equals(MAGNET_UTIL)) c += patchMagnetUtil(cn, apply);
                else if (cn.name.equals(ENTITY_MIXIN)) c += patchEntityMixin(cn, apply);
                else if (cn.name.equals(BARTER_GOAL)) c += patchDeepOneBarterGoal(cn, apply);
                else if (cn.name.equals(REACT_GOAL)) c += patchDeepOneReactGoal(cn, apply);
                else if (cn.name.equals(HULL_GOAL)) c += patchThrottleCanUse(cn, 10L, 40L, 60, 240, apply);
                else if (cn.name.equals(GLOO_GOAL)) c += patchThrottleCanUse(cn, 10L, 40L, 20, 80, apply);
                else if (cn.name.equals(FORSAKEN_GOAL)) c += patchForsakenGoal(cn, apply);
                else if (cn.name.equals(NOTOR_GOAL)) c += patchNotorGoal(cn, apply);
                else throw new IllegalStateException("Unexpected class: " + cn.name);

                totalChanges += c;
                if (apply && c > 0) {
                    byte[] out = writeAndVerify(cn, cn.name);
                    Files.write(outDir.resolve(f.getFileName()), out);
                } else if (!apply) {
                    validateClass(raw, cn.name);
                }
                System.out.println((c > 0 ? (apply ? "PATCHED " : "PENDING ") : "OK ") + cn.name + " changes=" + c);
            }
        }
        if (!apply && totalChanges > 0) {
            System.out.println("CHECK_FAIL pending=" + totalChanges);
            System.exit(1);
        }
        System.out.println((apply ? "APPLY_OK " : "CHECK_OK ") + "changes=" + totalChanges);
    }
}
"""

JAVA_VERIFY = r"""
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class VerifyLoad {
    public static void main(String[] args) throws Exception {
        List<URL> urls = new ArrayList<>();
        for (int i = 0; i < args.length - 1; i++) {
            for (String p : args[i].split(java.io.File.pathSeparator)) {
                if (!p.isEmpty()) urls.add(Paths.get(p).toUri().toURL());
            }
        }
        String[] classes = args[args.length - 1].split(",");
        try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), VerifyLoad.class.getClassLoader())) {
            for (String c : classes) {
                if (c.isEmpty()) continue;
                Class<?> cls = Class.forName(c, false, cl);
                cls.getDeclaredMethods();
            }
        }
        System.out.println("JVM_VERIFY_OK classes=" + classes.length);
    }
}
"""


def compile_helpers(td: Path, javac: str, cp: str) -> None:
    src = td / "PatchAlexsCavesMobAi.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    vsrc = td / "VerifyLoad.java"
    vsrc.write_text(JAVA_VERIFY, encoding="utf-8")
    res = subprocess.run([javac, "-cp", cp, "-d", str(td), str(src), str(vsrc)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def run_mode(jar_path: Path, mode: str, td: Path, java: str, cp: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    in_dir = td / f"in_{mode}"
    out_dir = td / f"out_{mode}"
    if in_dir.exists():
        shutil.rmtree(in_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    entry_by_base: dict[str, str] = {}
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        missing = [t for t in TARGET_CLASSES if t not in names]
        if missing:
            print(f"ERROR: missing {len(missing)} classes (first: {missing[0]})", file=sys.stderr)
            return 2
        for t in TARGET_CLASSES:
            base = Path(t).name
            entry_by_base[base] = t
            (in_dir / base).write_bytes(z.read(t))

    r = subprocess.run(
        [java, "-Xverify:all", "-cp", f"{td}{os.pathsep}{cp}", "PatchAlexsCavesMobAi", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if r.stdout:
        print(r.stdout.strip())
    if r.stderr:
        print(r.stderr.strip(), file=sys.stderr)
    if r.returncode != 0:
        return r.returncode

    if mode == "apply":
        replacements: dict[str, bytes] = {}
        for f in sorted(out_dir.glob("*.class")):
            replacements[entry_by_base[f.name]] = f.read_bytes()
        if replacements:
            rewrite_jar_atomic(jar_path, replacements)
            print(f"WROTE {len(replacements)} classes -> {jar_path}")
    return 0


def run_jvm_verify(jar_path: Path, verify_cp: str, td: Path, java: str) -> None:
    cls_list = ",".join(t[:-6].replace("/", ".") for t in TARGET_CLASSES)
    r = subprocess.run(
        [java, "-Xverify:all", "-cp", str(td), "VerifyLoad", f"{jar_path}{os.pathsep}{verify_cp}", cls_list],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"VerifyLoad failed:\n{r.stdout}\n{r.stderr}")
    print(r.stdout.strip())


def run_self_test(jar_path: Path, td: Path, java: str, cp: str, verify_cp: str | None) -> int:
    c1, c2 = td / "c1.jar", td / "c2.jar"
    shutil.copy2(jar_path, c1)
    shutil.copy2(jar_path, c2)

    if run_mode(c1, "apply", td, java, cp) != 0:
        print("SELF_TEST FAIL: APPLY_1", file=sys.stderr)
        return 2
    h1 = sha256_file(c1)

    if run_mode(c1, "check", td, java, cp) != 0:
        print("SELF_TEST FAIL: CHECK_AFTER_APPLY", file=sys.stderr)
        return 2

    if run_mode(c1, "apply", td, java, cp) != 0 or sha256_file(c1) != h1:
        print("SELF_TEST FAIL: IDEM", file=sys.stderr)
        return 2

    if run_mode(c2, "apply", td, java, cp) != 0 or sha256_file(c2) != h1:
        print("SELF_TEST FAIL: DET", file=sys.stderr)
        return 2

    bad_jij = 0
    with zipfile.ZipFile(c1, "r") as z:
        tz = z.testzip()
        if tz is not None:
            print(f"SELF_TEST FAIL: testzip={tz}", file=sys.stderr)
            return 2
        for info in z.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij += 1
    if bad_jij != 0:
        print(f"SELF_TEST FAIL: bad_jij={bad_jij}", file=sys.stderr)
        return 2

    verify_zip_integrity(c1)

    if verify_cp:
        run_jvm_verify(c1, verify_cp, td, java)

    neg = td / "neg.jar"
    with zipfile.ZipFile(neg, "w") as z:
        z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
    if run_mode(neg, "check", td, java, cp) != 2:
        print("SELF_TEST FAIL: NEG", file=sys.stderr)
        return 2

    print(f"SELF_TEST PASS: IDEM=True DET=True NEG=True testzip=None bad_jij=0 sha256={h1}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--asm-dir", type=str, default=None)
    ap.add_argument("--verify-cp", type=str, default=None, help="Optional MC/NeoForge classpath for java -Xverify:all link check")
    args = ap.parse_args()

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(find_asm_paths(args.asm_dir))

    with tempfile.TemporaryDirectory(prefix="ac_mob_ai_") as td_str:
        td = Path(td_str)
        compile_helpers(td, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td, java, cp, args.verify_cp)
        return run_mode(args.jar, "apply" if args.apply else "check", td, java, cp)


if __name__ == "__main__":
    raise SystemExit(main())
