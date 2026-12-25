#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Cataclysm-Suite-26.4.jar mob/boss AI, dead overrides & tick perf.

Fixes (22 target classes):
1. Dimensional_Rift_Entity.berserkBlockBreaking(III)V
   - Replaces the 31x31x31 (29,791-iteration/tick, ~59.6k BlockPos allocs, ~59.6k getBlockState,
     ~29.8k getBlockEntity) triple loop with exact-expected-value random sampling using a single
     pair of MutableBlockPos instances (checking air/immune BEFORE above-block/BlockEntity lookups).
2. CMPathNavigateGround.tryShortcut(...)
   - Replaces the broken sweep() call (allocates 7 arrays per node and unconditionally returns true,
     causing 18 Cataclysm bosses/mobs to skip all same-Y waypoints straight into walls/pits) with
     `return true;` (safe step-by-step A* path following, zero array allocations).
3. AbstractDeepling$RidingCoralssus
   - Fixes `closest.distanceTo(entity) > entity.distanceTo(entity)` (always 0.0F -> picked last
     Coralssus and ignored isAlive/isVehicle during selection) -> proper `drowned.distanceToSqr(e)`
     filtering `e.isAlive() && !e.isVehicle()`.
   - Throttles canUse() 30x30x30 getEntitiesOfClass scan to every 20 ticks with cached target field,
     and throttles tick() moveTo() to every 10 ticks using cached target (zero per-tick world scan).
4. MobAIFindWater, MobAILeaveWater, LeviathanAIFindWater, LeviathanAIFindWaterAndPortal
   - Throttles tick() moveTo() to `navigation.isDone() || creature.tickCount % 10 == 0`
     (stopping 20x/sec A* pathfinding spam; preserves MobAILeaveWater horizontal-collision hop).
   - Fixes `blockPos.getY() > 1` -> `blockPos.getY() > creature.level().getMinY()` in the 3 find-water goals.
5. SemiAquaticAIRandomSwimming.canUse()Z
   - Checks `mob instanceof ISemiAquatic` before casting (prevents ClassCastException).
6. Animation_Monsters.tick()V
   - Tracks `oalgo$lastMusicState` and sends MessageMusic only on state change or every 20 ticks
     (1 Hz heartbeat for newly tracking players), cutting idle boss music packet spam by ~95%.
7. CMBossInfoServer.setRenderType(I)V & setLife(I)V
   - Sends MessageBossBar$Display only to `this.getPlayers()` instead of `sendToAllPlayers`.
8. Ignis_Entity.aiStep()V
   - Fixes `Ignis.ignoreMobGriefing` typo -> `Ignis.SeparatePhaseMusic` when restarting PHASE_3 music.
9. Elite_DraugrAttackGoal.canUse()Z & Elite_Draugr_Entity$CrossBowReloadGoal.stop()V
   - Stops crossbow-holding Elite Draugr from starting/stopping Elite_DraugrAttackGoal every tick when idle.
   - Resets attackState to 0 instead of 1 when CrossBowReloadGoal stops before finishing charge
     (fixes permanent reload-pose deadlock).
10. TameableAIFollowOwnerWater & FlyingFollowSummonerGoal
    - Reads `tameable.level()` / `tameAnimal.level()` dynamically in isTeleportFriendlyBlock instead of
      constructor-cached `this.world` (fixes cross-dimension portal teleport safety checks).
    - Guards `this.owner != null && this.follower.shouldFollow()` in FlyingFollowSummonerGoal.canContinueToUse.
11. Abyss_Portal_Entity.tick()V & createAndSetSister(Level, Direction)V
    - Moves ArrayList + getEntities + getEntitiesOfClass inside the server/active entrance guard.
    - Null-checks `safeDestination != null` in createAndSetSister.
12. Scylla_Ceraunus_Entity.tick()V
    - Replaces both per-tick getEntitiesOfClass(LivingEntity, deflate(0.3)) scans with direct
      `this.getBoundingBox().deflate(0.3).intersects(controller.getBoundingBox())`.
    - Discards the trident server-side if `getGrab() && controller == null`.
13. EMP_Block_Entity.tick()V
    - Guards ScreenShake, playSound, setBlockAndUpdate, and damage scan inside `!level.isClientSide()`,
      and particle spawn inside `level.isClientSide()`.
    - Fixes MC 26.4 `Level.playSound(Entity, ...)` descriptor (was `Player`) and
      `CMDamageTypes.getDamageSource(Level, ResourceKey, EntityType[])` varargs call (was 2-arg).
14. Lava_Bomb_Entity.tick()V
    - Drops `&& !BlockPos.ZERO.equals(lavaPos)` from the expiry discard check so failed-placement bombs
      do not leak permanently (`remove()` already guards clearing lava).
15. Tidal_Tentacle_Entity.tick()V & createChain(Entity)V
    - Retracts cleanly server-side when `creator == null || !creator.isAlive()` and `tickCount > 1`.
    - Null-checks `child != null` in createChain.
16. Safe LivingEntity casts & Leviathan portalTarget guard
    - Replaces unchecked `(LivingEntity) level.getEntity(id)` casts with `instanceof LivingEntity` helper
      in The_Harbinger_Entity, Abyss_Blast_Entity, Portal_Abyss_Blast_Entity, Death_Laser_Beam_Entity,
      Mini_Abyss_Blast_Entity, Void_Vortex_Entity.
    - Null-checks `portal != null` in The_Leviathan_Entity.createPortal2 and checks `isRemoved()` on
      `portalTarget` expiry check.
17. MC 26.4 dead-override bridges (verified against patched MC 26.4 server classes):
    - SemiAquaticPathNavigator.canMoveDirectly(Vec3, Vec3)Z -> delegates to 5-arg method.
    - Wave_Entity, AbstractElemental_Spear, Eye_Of_Dungeon_Entity lerpMotion(Vec3)V -> delegates to (DDD)V.
    - PointedIcicleBlock.isPathfindable(BlockState, PathComputationType)Z -> returns false.

Usage:
  python port/tools/patch_swarm_v23_cataclysm_mob_ai_26_4.py [--jar PATH] [--check] [--self-test]

Exit codes:
  0: patched / already patched / self-test passed
  1: unpatched (under --check) or verification/self-test failure
  2: unexpected class structure (JAR untouched)
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Cataclysm-Suite-26.4.jar")
DEFAULT_BUILD_ROOT = Path(r"C:\oalgocraft\_build")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_ENTRY_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

TARGET_CLASSES = [
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Dimensional_Rift_Entity.class",
    "com/github/L_Ender/cataclysm/entity/etc/path/CMPathNavigateGround.class",
    "com/github/L_Ender/cataclysm/entity/Deepling/AbstractDeepling$RidingCoralssus.class",
    "com/github/L_Ender/cataclysm/entity/AI/MobAIFindWater.class",
    "com/github/L_Ender/cataclysm/entity/AI/MobAILeaveWater.class",
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/LeviathanAIFindWater.class",
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/LeviathanAIFindWaterAndPortal.class",
    "com/github/L_Ender/cataclysm/entity/AI/SemiAquaticAIRandomSwimming.class",
    "com/github/L_Ender/cataclysm/entity/etc/Animation_Monsters.class",
    "com/github/L_Ender/cataclysm/entity/etc/CMBossInfoServer.class",
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/Ignis_Entity.class",
    "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Draugar/Goals/Elite_DraugrAttackGoal.class",
    "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Draugar/Elite_Draugr_Entity$CrossBowReloadGoal.class",
    "com/github/L_Ender/cataclysm/entity/Pet/AI/TameableAIFollowOwnerWater.class",
    "com/github/L_Ender/cataclysm/entity/Pet/Summoned_Entity/FlyingFollowSummonerGoal.class",
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Abyss_Portal_Entity.class",
    "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/IABossMonsters/Scylla/Scylla_Ceraunus_Entity.class",
    "com/github/L_Ender/cataclysm/blockentities/EMP_Block_Entity.class",
    "com/github/L_Ender/cataclysm/entity/projectile/Lava_Bomb_Entity.class",
    "com/github/L_Ender/cataclysm/entity/projectile/Tidal_Tentacle_Entity.class",
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Harbinger_Entity.class",
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Abyss_Blast_Entity.class",
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Portal_Abyss_Blast_Entity.class",
    "com/github/L_Ender/cataclysm/entity/projectile/Death_Laser_Beam_Entity.class",
    "com/github/L_Ender/cataclysm/entity/projectile/Mini_Abyss_Blast_Entity.class",
    "com/github/L_Ender/cataclysm/entity/effect/Void_Vortex_Entity.class",
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/The_Leviathan_Entity.class",
    "com/github/L_Ender/cataclysm/entity/etc/path/SemiAquaticPathNavigator.class",
    "com/github/L_Ender/cataclysm/entity/effect/Wave_Entity.class",
    "com/github/L_Ender/cataclysm/entity/projectile/AbstractElemental_Spear.class",
    "com/github/L_Ender/cataclysm/entity/projectile/Eye_Of_Dungeon_Entity.class",
    "com/github/L_Ender/cataclysm/blocks/PointedIcicleBlock.class",
]

JAVA_PATCHER_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchCataclysmMobAi {
    private static final String MARKER = "oalgo$cataclysm_mob_ai_v1";

    private static final String ENT = "net/minecraft/world/entity/Entity";
    private static final String LIV = "net/minecraft/world/entity/LivingEntity";
    private static final String MOB = "net/minecraft/world/entity/Mob";
    private static final String PFMOB = "net/minecraft/world/entity/PathfinderMob";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String SPLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SLEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String BPOS = "net/minecraft/core/BlockPos";
    private static final String MBPOS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    private static final String FSTATE = "net/minecraft/world/level/material/FluidState";
    private static final String TAGKEY = "net/minecraft/tags/TagKey";
    private static final String BE = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String AABB = "net/minecraft/world/phys/AABB";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String RNG = "net/minecraft/util/RandomSource";
    private static final String NAV = "net/minecraft/world/entity/ai/navigation/PathNavigation";
    private static final String PAYLOAD = "net/minecraft/network/protocol/common/custom/CustomPacketPayload";
    private static final String PDIST = "net/neoforged/neoforge/network/PacketDistributor";
    private static final String PCT = "net/minecraft/world/level/pathfinder/PathComputationType";
    private static final String DIR = "net/minecraft/core/Direction";
    private static final String EHOOKS = "net/neoforged/neoforge/event/EventHooks";
    private static final String MTH = "net/minecraft/util/Mth";
    private static final String SEVENT = "net/minecraft/sounds/SoundEvent";
    private static final String SSOURCE = "net/minecraft/sounds/SoundSource";
    private static final String POPT = "net/minecraft/core/particles/ParticleOptions";
    private static final String DSRC = "net/minecraft/world/damagesource/DamageSource";
    private static final String PROP = "net/minecraft/world/level/block/state/properties/Property";
    private static final String BPROP = "net/minecraft/world/level/block/state/properties/BooleanProperty";
    private static final String LIST = "java/util/List";
    private static final String ALIST = "java/util/ArrayList";
    private static final String COLL = "java/util/Collection";
    private static final String ITER = "java/util/Iterator";
    private static final String OBJ = "java/lang/Object";
    private static final String STR = "java/lang/String";

    private static final String RIFT = "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Dimensional_Rift_Entity";
    private static final String CMNAV = "com/github/L_Ender/cataclysm/entity/etc/path/CMPathNavigateGround";
    private static final String DEEPLING = "com/github/L_Ender/cataclysm/entity/Deepling/AbstractDeepling";
    private static final String RIDE_GOAL = "com/github/L_Ender/cataclysm/entity/Deepling/AbstractDeepling$RidingCoralssus";
    private static final String CORALSSUS = "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Coralssus_Entity";
    private static final String FIND_WATER = "com/github/L_Ender/cataclysm/entity/AI/MobAIFindWater";
    private static final String LEAVE_WATER = "com/github/L_Ender/cataclysm/entity/AI/MobAILeaveWater";
    private static final String LEV_FIND_W = "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/LeviathanAIFindWater";
    private static final String LEV_FIND_WP = "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/LeviathanAIFindWaterAndPortal";
    private static final String LEV = "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/The_Leviathan_Entity";
    private static final String SEMI_SWIM = "com/github/L_Ender/cataclysm/entity/AI/SemiAquaticAIRandomSwimming";
    private static final String ISEMI = "com/github/L_Ender/cataclysm/entity/etc/ISemiAquatic";
    private static final String ANIM_MON = "com/github/L_Ender/cataclysm/entity/etc/Animation_Monsters";
    private static final String MSG_MUSIC = "com/github/L_Ender/cataclysm/message/MessageMusic";
    private static final String BOSS_INFO = "com/github/L_Ender/cataclysm/entity/etc/CMBossInfoServer";
    private static final String MSG_BB_DISP = "com/github/L_Ender/cataclysm/message/MessageBossBar$Display";
    private static final String IGNIS = "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/Ignis_Entity";
    private static final String IGNIS_CFG = "com/github/L_Ender/cataclysm/config/CMCommonConfig$Ignis";
    private static final String ED_GOAL = "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Draugar/Goals/Elite_DraugrAttackGoal";
    private static final String ED_ENT = "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Draugar/Elite_Draugr_Entity";
    private static final String ED_RELOAD = "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Draugar/Elite_Draugr_Entity$CrossBowReloadGoal";
    private static final String FOLLOW_W = "com/github/L_Ender/cataclysm/entity/Pet/AI/TameableAIFollowOwnerWater";
    private static final String FOLLOW_FLY = "com/github/L_Ender/cataclysm/entity/Pet/Summoned_Entity/FlyingFollowSummonerGoal";
    private static final String IFOLLOWER = "com/github/L_Ender/cataclysm/entity/etc/IFollower";
    private static final String PORTAL = "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Abyss_Portal_Entity";
    private static final String CERAUNUS = "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/IABossMonsters/Scylla/Scylla_Ceraunus_Entity";
    private static final String SCYLLA = "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/IABossMonsters/Scylla/Scylla_Entity";
    private static final String EMP_BE = "com/github/L_Ender/cataclysm/blockentities/EMP_Block_Entity";
    private static final String EMP_BLK = "com/github/L_Ender/cataclysm/blocks/EMP_Block";
    private static final String LAVA_BOMB = "com/github/L_Ender/cataclysm/entity/projectile/Lava_Bomb_Entity";
    private static final String TENTACLE = "com/github/L_Ender/cataclysm/entity/projectile/Tidal_Tentacle_Entity";
    private static final String HARBINGER = "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Harbinger_Entity";
    private static final String ABYSS_BLAST = "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Abyss_Blast_Entity";
    private static final String P_ABYSS_BLAST = "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Portal_Abyss_Blast_Entity";
    private static final String DEATH_LASER = "com/github/L_Ender/cataclysm/entity/projectile/Death_Laser_Beam_Entity";
    private static final String MINI_BLAST = "com/github/L_Ender/cataclysm/entity/projectile/Mini_Abyss_Blast_Entity";
    private static final String VOID_VORTEX = "com/github/L_Ender/cataclysm/entity/effect/Void_Vortex_Entity";
    private static final String SEMI_NAV = "com/github/L_Ender/cataclysm/entity/etc/path/SemiAquaticPathNavigator";
    private static final String WAVE = "com/github/L_Ender/cataclysm/entity/effect/Wave_Entity";
    private static final String ELEM_SPEAR = "com/github/L_Ender/cataclysm/entity/projectile/AbstractElemental_Spear";
    private static final String EYE_DUNGEON = "com/github/L_Ender/cataclysm/entity/projectile/Eye_Of_Dungeon_Entity";
    private static final String ICICLE = "com/github/L_Ender/cataclysm/blocks/PointedIcicleBlock";
    private static final String FALLING_BLK = "com/github/L_Ender/cataclysm/entity/effect/Cm_Falling_Block_Entity";
    private static final String SHAKE = "com/github/L_Ender/cataclysm/entity/effect/ScreenShake_Entity";
    private static final String MOD_TAG = "com/github/L_Ender/cataclysm/init/ModTag";
    private static final String MOD_PARTICLE = "com/github/L_Ender/cataclysm/init/ModParticle";
    private static final String MOD_SOUNDS = "com/github/L_Ender/cataclysm/init/ModSounds";
    private static final String CMDMG = "com/github/L_Ender/cataclysm/util/CMDamageTypes";
    private static final String DEF_HOLDER = "net/neoforged/neoforge/registries/DeferredHolder";

    private static final Set<String> SAFE_CAST_CLASSES = Set.of(
        HARBINGER, ABYSS_BLAST, P_ABYSS_BLAST, DEATH_LASER, MINI_BLAST, VOID_VORTEX
    );
    private static final Set<String> LERP_CLASSES = Set.of(WAVE, ELEM_SPEAR, EYE_DUNGEON);
    private static final Set<String> FIND_WATER_CLASSES = Set.of(FIND_WATER, LEV_FIND_W, LEV_FIND_WP);

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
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

    private static FrameNode frame(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    private static void verifyClass(byte[] bytes, String name) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), false);
        cr.accept(cca, 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        BasicVerifier bv = new BasicVerifier();
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(bv);
            analyzer.analyze(cn.name, mn);
        }
    }

    private static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, Integer.valueOf(1)
            ));
        }
    }

    private static boolean hasMarker(ClassNode cn) {
        return hasField(cn, MARKER);
    }

    // Helper: private static LivingEntity oalgo$asLiving(Entity e)
    private static void ensureAsLivingHelper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$asLiving", "(L" + ENT + ";)L" + LIV + ";")) return;
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$asLiving", "(L" + ENT + ";)L" + LIV + ";", null, null
        );
        LabelNode notLiv = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, LIV));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, notLiv));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, LIV));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.add(notLiv);
        mn.instructions.add(frame(new Object[]{ENT}, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mn);
    }

    // 1. Dimensional_Rift_Entity.berserkBlockBreaking(III)V
    private static boolean patchDimensionalRift(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "berserkBlockBreaking", "(III)V");
        if (checkOnly) return true;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode done = new LabelNode();
        LabelNode loopHead = new LabelNode();
        LabelNode loopNext = new LabelNode();
        LabelNode checkAbove = new LabelNode();
        LabelNode aboveOk = new LabelNode();
        LabelNode addSample = new LabelNode();
        LabelNode noRemainder = new LabelNode();

        // if (this.level().isClientSide()) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RIFT, "level", "()L" + LEVEL + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, done));
        // if (!(level instanceof ServerLevel sl) || !EventHooks.canEntityGrief(sl, this)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RIFT, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLEVEL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLEVEL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, EHOOKS, "canEntityGrief", "(L" + SLEVEL + ";L" + ENT + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        // if (x < 0 || y < 0 || z < 0) return;
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLT, done));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFLT, done));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFLT, done));

        // mthX=6, mthY=7, mthZ=8
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RIFT, "getX", "()D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RIFT, "getY", "()D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RIFT, "getZ", "()D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));

        // spanX=9, spanY=10, spanZ=11
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));

        // vol = spanX * spanY * spanZ (slot 12)
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));

        // samples = vol / 2000 (slot 13); if (random.nextInt(2000) < vol % 2000) samples++;
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 2000));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIFT, "random", "L" + RNG + ";"));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 2000));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RNG, "nextInt", "(I)I", true));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 2000));
        il.add(new InsnNode(Opcodes.IREM));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, noRemainder));
        il.add(new IincInsnNode(13, 1));
        il.add(noRemainder);
        il.add(frame(new Object[]{RIFT, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, LEVEL, SLEVEL,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IFLE, done));

        // mutPos=14, mutAbove=15, i=16
        il.add(new TypeInsnNode(Opcodes.NEW, MBPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MBPOS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));
        il.add(new TypeInsnNode(Opcodes.NEW, MBPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MBPOS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 16));

        Object[] loopLocals = new Object[]{RIFT, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, LEVEL, SLEVEL,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MBPOS, MBPOS, Opcodes.INTEGER};

        il.add(loopHead);
        il.add(frame(loopLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));

        // px=17, py=18, pz=19
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIFT, "random", "L" + RNG + ";"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RNG, "nextInt", "(I)I", true));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 17));

        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIFT, "random", "L" + RNG + ";"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RNG, "nextInt", "(I)I", true));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 18));

        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIFT, "random", "L" + RNG + ";"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RNG, "nextInt", "(I)I", true));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 19));

        // mutPos.set(px, py, pz)
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new VarInsnNode(Opcodes.ILOAD, 18));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBPOS, "set", "(III)L" + MBPOS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        // block = sl.getBlockState(mutPos) (slot 20)
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLEVEL, "getBlockState", "(L" + BPOS + ";)L" + BSTATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 20));

        // skip if block == Blocks.AIR.defaultBlockState() || block.is(ModTag.LEVIATHAN_IMMUNE)
        il.add(new VarInsnNode(Opcodes.ALOAD, 20));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "AIR", "L" + BLOCK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BSTATE + ";", false));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, loopNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 20));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MOD_TAG, "LEVIATHAN_IMMUNE", "L" + TAGKEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "is", "(L" + TAGKEY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, loopNext));

        // mutAbove.set(px, py + 1, pz); blockon = sl.getBlockState(mutAbove) (slot 21)
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new VarInsnNode(Opcodes.ILOAD, 18));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBPOS, "set", "(III)L" + MBPOS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLEVEL, "getBlockState", "(L" + BPOS + ";)L" + BSTATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 21));

        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "AIR", "L" + BLOCK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BSTATE + ";", false));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, aboveOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "WATER", "L" + BLOCK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BSTATE + ";", false));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, loopNext));

        il.add(aboveOk);
        Object[] bodyLocals = new Object[]{RIFT, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, LEVEL, SLEVEL,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MBPOS, MBPOS, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, BSTATE, BSTATE};
        il.add(frame(bodyLocals, new Object[]{}));

        // if (sl.getBlockEntity(mutPos) != null) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLEVEL, "getBlockEntity", "(L" + BPOS + ";)L" + BE + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, loopNext));

        // immutable pos = mutPos.immutable() (slot 22)
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBPOS, "immutable", "()L" + BPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 22));
        // sl.removeBlock(pos, true);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 22));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLEVEL, "removeBlock", "(L" + BPOS + ";Z)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        // Cm_Falling_Block_Entity fb = new Cm_Falling_Block_Entity(sl, px + 0.5, py + 0.5, pz + 0.5, block, 5);
        il.add(new TypeInsnNode(Opcodes.NEW, FALLING_BLK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 18));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 20));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FALLING_BLK, "<init>", "(L" + LEVEL + ";DDDL" + BSTATE + ";I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 23));
        // sl.setBlock(pos, block.getFluidState().createLegacyBlock(), 3);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 22));
        il.add(new VarInsnNode(Opcodes.ALOAD, 20));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "getFluidState", "()L" + FSTATE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FSTATE, "createLegacyBlock", "()L" + BSTATE + ";", false));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLEVEL, "setBlock", "(L" + BPOS + ";L" + BSTATE + ";I)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        // sl.addFreshEntity(fb);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 23));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLEVEL, "addFreshEntity", "(L" + ENT + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(loopNext);
        il.add(frame(loopLocals, new Object[]{}));
        il.add(new IincInsnNode(16, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

        il.add(done);
        il.add(frame(new Object[]{RIFT, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn);
        return true;
    }

    // 2. CMPathNavigateGround.tryShortcut(...) -> return true (no broken wall-clipping shortcut, zero allocs)
    private static boolean patchCMPathNavigateGround(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "tryShortcut",
            "(Lnet/minecraft/world/level/pathfinder/Path;L" + VEC3 + ";IL" + VEC3 + ";L" + VEC3 + ";)Z");
        if (checkOnly) return true;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        addMarker(cn);
        return true;
    }

    // 3. AbstractDeepling$RidingCoralssus
    private static boolean patchRidingCoralssus(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        if (checkOnly) return true;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$target", "L" + CORALSSUS + ";", null, null));

        // getClosestCoralssus_Entity: filter isAlive() && !isVehicle(), compare drowned.distanceToSqr(e)
        MethodNode closest = findMethod(cn, "getClosestCoralssus_Entity", "()L" + CORALSSUS + ";");
        closest.instructions.clear();
        closest.tryCatchBlocks.clear();
        closest.localVariables = null;
        InsnList ci = closest.instructions;
        LabelNode cLoop = new LabelNode();
        LabelNode cNext = new LabelNode();
        LabelNode cDone = new LabelNode();

        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEEPLING, "level", "()L" + LEVEL + ";", false));
        ci.add(new LdcInsnNode(Type.getObjectType(CORALSSUS)));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEEPLING, "getBoundingBox", "()L" + AABB + ";", false));
        ci.add(new LdcInsnNode(15.0D));
        ci.add(new LdcInsnNode(15.0D));
        ci.add(new LdcInsnNode(15.0D));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(DDD)L" + AABB + ";", false));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntitiesOfClass",
            "(Ljava/lang/Class;L" + AABB + ";)L" + LIST + ";", false));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ci.add(new InsnNode(Opcodes.ACONST_NULL));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 2)); // best
        ci.add(new LdcInsnNode(Double.MAX_VALUE));
        ci.add(new VarInsnNode(Opcodes.DSTORE, 3)); // bestDistSqr (slots 3,4)
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()L" + ITER + ";", true));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 5));

        ci.add(cLoop);
        ci.add(frame(new Object[]{RIDE_GOAL, LIST, CORALSSUS, Opcodes.DOUBLE, ITER}, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, cDone));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, CORALSSUS));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CORALSSUS, "isAlive", "()Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, cNext));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CORALSSUS, "isVehicle", "()Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFNE, cNext));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEEPLING, "distanceToSqr", "(L" + ENT + ";)D", false));
        ci.add(new VarInsnNode(Opcodes.DSTORE, 7)); // slots 7,8
        ci.add(new VarInsnNode(Opcodes.DLOAD, 7));
        ci.add(new VarInsnNode(Opcodes.DLOAD, 3));
        ci.add(new InsnNode(Opcodes.DCMPG));
        ci.add(new JumpInsnNode(Opcodes.IFGE, cNext));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ci.add(new VarInsnNode(Opcodes.DLOAD, 7));
        ci.add(new VarInsnNode(Opcodes.DSTORE, 3));
        ci.add(cNext);
        ci.add(frame(new Object[]{RIDE_GOAL, LIST, CORALSSUS, Opcodes.DOUBLE, ITER}, new Object[]{}));
        ci.add(new JumpInsnNode(Opcodes.GOTO, cLoop));
        ci.add(cDone);
        ci.add(frame(new Object[]{RIDE_GOAL, LIST, CORALSSUS, Opcodes.DOUBLE, ITER}, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new InsnNode(Opcodes.ARETURN));

        // canUse(): guard isPassenger / moistness <= 300 / throttle every 20 ticks, cache oalgo$target
        MethodNode canUse = findMethod(cn, "canUse", "()Z");
        canUse.instructions.clear();
        canUse.tryCatchBlocks.clear();
        canUse.localVariables = null;
        InsnList cu = canUse.instructions;
        LabelNode cuFalse = new LabelNode();
        LabelNode cuTrue = new LabelNode();
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEEPLING, "isPassenger", "()Z", false));
        cu.add(new JumpInsnNode(Opcodes.IFNE, cuFalse));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEEPLING, "getMoistness", "()I", false));
        cu.add(new IntInsnNode(Opcodes.SIPUSH, 300));
        cu.add(new JumpInsnNode(Opcodes.IF_ICMPLE, cuFalse));
        // if ((drowned.tickCount + drowned.getId()) % 20 != 0) return false;
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, DEEPLING, "tickCount", "I"));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEEPLING, "getId", "()I", false));
        cu.add(new InsnNode(Opcodes.IADD));
        cu.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        cu.add(new InsnNode(Opcodes.IREM));
        cu.add(new JumpInsnNode(Opcodes.IFNE, cuFalse));
        // oalgo$target = getClosestCoralssus_Entity(); return oalgo$target != null;
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RIDE_GOAL, "getClosestCoralssus_Entity", "()L" + CORALSSUS + ";", false));
        cu.add(new FieldInsnNode(Opcodes.PUTFIELD, RIDE_GOAL, "oalgo$target", "L" + CORALSSUS + ";"));
        cu.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cu.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "oalgo$target", "L" + CORALSSUS + ";"));
        cu.add(new JumpInsnNode(Opcodes.IFNULL, cuFalse));
        cu.add(cuTrue);
        cu.add(new InsnNode(Opcodes.ICONST_1));
        cu.add(new InsnNode(Opcodes.IRETURN));
        cu.add(cuFalse);
        cu.add(frame(new Object[]{RIDE_GOAL}, new Object[]{}));
        cu.add(new InsnNode(Opcodes.ICONST_0));
        cu.add(new InsnNode(Opcodes.IRETURN));

        // start(): use cached oalgo$target
        MethodNode start = findMethod(cn, "start", "()V");
        start.instructions.clear();
        start.tryCatchBlocks.clear();
        start.localVariables = null;
        InsnList st = start.instructions;
        LabelNode stEnd = new LabelNode();
        st.add(new VarInsnNode(Opcodes.ALOAD, 0));
        st.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "oalgo$target", "L" + CORALSSUS + ";"));
        st.add(new VarInsnNode(Opcodes.ASTORE, 1));
        st.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.add(new JumpInsnNode(Opcodes.IFNULL, stEnd));
        st.add(new VarInsnNode(Opcodes.ALOAD, 0));
        st.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        st.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEEPLING, "getNavigation", "()L" + NAV + ";", false));
        st.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.add(new InsnNode(Opcodes.DCONST_1));
        st.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NAV, "moveTo", "(L" + ENT + ";D)Z", false));
        st.add(new InsnNode(Opcodes.POP));
        st.add(stEnd);
        st.add(frame(new Object[]{RIDE_GOAL, CORALSSUS}, new Object[]{}));
        st.add(new InsnNode(Opcodes.RETURN));

        // tick(): use cached oalgo$target, throttle moveTo every 10 ticks, mount if distance < 4.0F
        MethodNode tick = findMethod(cn, "tick", "()V");
        tick.instructions.clear();
        tick.tryCatchBlocks.clear();
        tick.localVariables = null;
        InsnList tk = tick.instructions;
        LabelNode tkEnd = new LabelNode();
        LabelNode tkCheckDist = new LabelNode();
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "oalgo$target", "L" + CORALSSUS + ";"));
        tk.add(new VarInsnNode(Opcodes.ASTORE, 1));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new JumpInsnNode(Opcodes.IFNULL, tkEnd));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CORALSSUS, "isAlive", "()Z", false));
        tk.add(new JumpInsnNode(Opcodes.IFEQ, tkEnd));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CORALSSUS, "isVehicle", "()Z", false));
        tk.add(new JumpInsnNode(Opcodes.IFNE, tkEnd));
        // if (drowned.getNavigation().isDone() || drowned.tickCount % 10 == 0) drowned.getNavigation().moveTo(sus, 1.0);
        LabelNode tkDoMove = new LabelNode();
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEEPLING, "getNavigation", "()L" + NAV + ";", false));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NAV, "isDone", "()Z", false));
        tk.add(new JumpInsnNode(Opcodes.IFNE, tkDoMove));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, DEEPLING, "tickCount", "I"));
        tk.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        tk.add(new InsnNode(Opcodes.IREM));
        tk.add(new JumpInsnNode(Opcodes.IFNE, tkCheckDist));
        tk.add(tkDoMove);
        tk.add(frame(new Object[]{RIDE_GOAL, CORALSSUS}, new Object[]{}));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEEPLING, "getNavigation", "()L" + NAV + ";", false));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new InsnNode(Opcodes.DCONST_1));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NAV, "moveTo", "(L" + ENT + ";D)Z", false));
        tk.add(new InsnNode(Opcodes.POP));
        tk.add(tkCheckDist);
        tk.add(frame(new Object[]{RIDE_GOAL, CORALSSUS}, new Object[]{}));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEEPLING, "distanceTo", "(L" + ENT + ";)F", false));
        tk.add(new LdcInsnNode(4.0F));
        tk.add(new InsnNode(Opcodes.FCMPG));
        tk.add(new JumpInsnNode(Opcodes.IFGE, tkEnd));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tk.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        tk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tk.add(new InsnNode(Opcodes.ICONST_1));
        tk.add(new InsnNode(Opcodes.ICONST_0));
        tk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEEPLING, "startRiding", "(L" + ENT + ";ZZ)Z", false));
        tk.add(new InsnNode(Opcodes.POP));
        tk.add(tkEnd);
        tk.add(frame(new Object[]{RIDE_GOAL, CORALSSUS}, new Object[]{}));
        tk.add(new InsnNode(Opcodes.RETURN));

        // stop(): clear cache + stop navigation
        MethodNode stop = findMethod(cn, "stop", "()V");
        stop.instructions.clear();
        stop.tryCatchBlocks.clear();
        stop.localVariables = null;
        stop.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        stop.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        stop.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, RIDE_GOAL, "oalgo$target", "L" + CORALSSUS + ";"));
        stop.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        stop.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RIDE_GOAL, "drowned", "L" + DEEPLING + ";"));
        stop.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEEPLING, "getNavigation", "()L" + NAV + ";", false));
        stop.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NAV, "stop", "()V", false));
        stop.instructions.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn);
        return true;
    }

    // 4. Water-finding / water-leaving goals: throttle tick() moveTo + fix getY() > 1 -> getMinY()
    private static boolean patchWaterGoal(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        if (checkOnly) return true;
        String owner = cn.name;
        boolean hasSpeedField = hasField(cn, "speed");
        String creatureDesc = LEV_FIND_WP.equals(owner) ? "L" + LEV + ";" : "L" + PFMOB + ";";
        String creatureType = LEV_FIND_WP.equals(owner) ? LEV : PFMOB;

        // Replace tick() moveTo(...) call guard: only when nav.isDone() || creature.tickCount % 10 == 0
        MethodNode tick = findMethod(cn, "tick", "()V");
        if (LEAVE_WATER.equals(owner)) {
            // Keep horizontalCollision hop verbatim; replace initial targetPos moveTo block with throttled version
            // Find first INVOKESPECIAL/INVOKEVIRTUAL moveTo(DD D D)Z and guard the `if (targetPos != null) { ... moveTo ... }`
            AbstractInsnNode moveToInsn = null;
            for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "moveTo".equals(mi.name) && "(DDDD)Z".equals(mi.desc)) {
                    moveToInsn = n;
                    break;
                }
            }
            if (moveToInsn == null) throw new IllegalStateException("MobAILeaveWater.tick missing moveTo");
            // Replace whole MobAILeaveWater.tick() cleanly (12 lines of Java!)
            tick.instructions.clear();
            tick.tryCatchBlocks.clear();
            tick.localVariables = null;
            InsnList il = tick.instructions;
            LabelNode afterMove = new LabelNode();
            LabelNode doMove = new LabelNode();
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "targetPos", "L" + BPOS + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, afterMove));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "creature", creatureDesc));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, creatureType, "getNavigation", "()L" + NAV + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NAV, "isDone", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, doMove));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "creature", creatureDesc));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, creatureType, "tickCount", "I"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 10));
            il.add(new InsnNode(Opcodes.IREM));
            il.add(new JumpInsnNode(Opcodes.IFNE, afterMove));
            il.add(doMove);
            il.add(frame(new Object[]{owner}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "creature", creatureDesc));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, creatureType, "getNavigation", "()L" + NAV + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "targetPos", "L" + BPOS + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "targetPos", "L" + BPOS + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "targetPos", "L" + BPOS + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NAV, "moveTo", "(DDDD)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(afterMove);
            il.add(frame(new Object[]{owner}, new Object[]{}));
            // if (creature.horizontalCollision && creature.isInWater()) hop forward+up
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "creature", creatureDesc));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, creatureType, "horizontalCollision", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "creature", creatureDesc));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, creatureType, "isInWater", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "creature", creatureDesc));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, creatureType, "getYRot", "()F", false));
            il.add(new LdcInsnNode((float)(Math.PI / 180.0)));
            il.add(new InsnNode(Opcodes.FMUL));
            il.add(new VarInsnNode(Opcodes.FSTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "creature", creatureDesc));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "creature", creatureDesc));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, creatureType, "getDeltaMovement", "()L" + VEC3 + ";", false));
            il.add(new VarInsnNode(Opcodes.FLOAD, 1));
            il.add(new InsnNode(Opcodes.F2D));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "sin", "(D)F", false));
            il.add(new InsnNode(Opcodes.FNEG));
            il.add(new LdcInsnNode(0.2F));
            il.add(new InsnNode(Opcodes.FMUL));
            il.add(new InsnNode(Opcodes.F2D));
            il.add(new LdcInsnNode(0.1D));
            il.add(new VarInsnNode(Opcodes.FLOAD, 1));
            il.add(new InsnNode(Opcodes.F2D));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "cos", "(D)F", false));
            il.add(new LdcInsnNode(0.2F));
            il.add(new InsnNode(Opcodes.FMUL));
            il.add(new InsnNode(Opcodes.F2D));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "add", "(DDD)L" + VEC3 + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, creatureType, "setDeltaMovement", "(L" + VEC3 + ";)V", false));
            il.add(done);
            il.add(frame(new Object[]{owner}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        } else {
            // Find-water goals: clean throttled tick()
            tick.instructions.clear();
            tick.tryCatchBlocks.clear();
            tick.localVariables = null;
            InsnList il = tick.instructions;
            LabelNode doMove = new LabelNode();
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "targetPos", "L" + BPOS + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "creature", creatureDesc));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, creatureType, "getNavigation", "()L" + NAV + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NAV, "isDone", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, doMove));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "creature", creatureDesc));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, creatureType, "tickCount", "I"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 10));
            il.add(new InsnNode(Opcodes.IREM));
            il.add(new JumpInsnNode(Opcodes.IFNE, done));
            il.add(doMove);
            il.add(frame(new Object[]{owner}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "creature", creatureDesc));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, creatureType, "getNavigation", "()L" + NAV + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "targetPos", "L" + BPOS + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "targetPos", "L" + BPOS + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "targetPos", "L" + BPOS + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            if (hasSpeedField) {
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "speed", "D"));
            } else {
                il.add(new InsnNode(Opcodes.DCONST_1));
            }
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NAV, "moveTo", "(DDDD)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(done);
            il.add(frame(new Object[]{owner}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));

            // Fix blockPos.getY() > 1 -> blockPos.getY() > this.creature.level().getMinY()
            MethodNode gen = findMethod(cn, "generateTarget", "()L" + BPOS + ";");
            boolean replacedY = false;
            for (AbstractInsnNode n = gen.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "getY".equals(mi.name) && BPOS.equals(mi.owner)) {
                    AbstractInsnNode next = n.getNext();
                    while (next != null && next.getOpcode() < 0) next = next.getNext();
                    if (next != null && next.getOpcode() == Opcodes.ICONST_1) {
                        AbstractInsnNode next2 = next.getNext();
                        while (next2 != null && next2.getOpcode() < 0) next2 = next2.getNext();
                        if (next2 != null && next2.getOpcode() == Opcodes.IF_ICMPLE) {
                            InsnList rep = new InsnList();
                            rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            rep.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "creature", creatureDesc));
                            rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, creatureType, "level", "()L" + LEVEL + ";", false));
                            rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getMinY", "()I", false));
                            gen.instructions.insert(next, rep);
                            gen.instructions.remove(next);
                            replacedY = true;
                            break;
                        }
                    }
                }
            }
            if (!replacedY) throw new IllegalStateException("Expected getY() > 1 in " + owner + ".generateTarget");
        }
        addMarker(cn);
        return true;
    }

    // 5. SemiAquaticAIRandomSwimming.canUse(): check instanceof ISemiAquatic before casting
    private static boolean patchSemiAquaticSwim(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        // Find `ALOAD 0; GETFIELD mob; CHECKCAST ISemiAquatic; INVOKEINTERFACE shouldStopMoving()Z`
        AbstractInsnNode checkCast = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ISEMI.equals(ti.desc)) {
                checkCast = n;
                break;
            }
        }
        if (checkCast == null) throw new IllegalStateException("SemiAquaticAIRandomSwimming.canUse missing CHECKCAST ISemiAquatic");
        if (checkOnly) return true;
        // Inject helper call: private static boolean oalgo$isStopped(PathfinderMob mob)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$isStopped", "(L" + PFMOB + ";)Z", null, null
        );
        LabelNode notSemi = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, ISEMI));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, notSemi));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ISEMI));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ISEMI, "shouldStopMoving", "()Z", true));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        helper.instructions.add(notSemi);
        helper.instructions.add(frame(new Object[]{PFMOB}, new Object[]{}));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        AbstractInsnNode inv = checkCast.getNext();
        while (inv != null && inv.getOpcode() < 0) inv = inv.getNext();
        if (!(inv instanceof MethodInsnNode mi) || !"shouldStopMoving".equals(mi.name)) {
            throw new IllegalStateException("Expected shouldStopMoving after CHECKCAST ISemiAquatic");
        }
        mn.instructions.remove(checkCast);
        mn.instructions.set(inv, new MethodInsnNode(Opcodes.INVOKESTATIC, SEMI_SWIM, "oalgo$isStopped", "(L" + PFMOB + ";)Z", false));
        addMarker(cn);
        return true;
    }

    // 6. Animation_Monsters.tick(): throttle MessageMusic to state-change or 1 Hz heartbeat
    private static boolean patchAnimationMonsters(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        if (checkOnly) return true;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$lastMusicState", "I", null, null));
        MethodNode mn = findMethod(cn, "tick", "()V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode done = new LabelNode();
        LabelNode doSend = new LabelNode();
        LabelNode initFix = new LabelNode();
        // super.tick()
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/monster/Monster", "tick", "()V", false));
        // if (level().isClientSide() || getBossMusic() == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIM_MON, "level", "()L" + LEVEL + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIM_MON, "getBossMusic", "()L" + SEVENT + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, done));
        // boolean play = canPlayMusic(); int state = play ? 1 : 0; (use 1/2 so default 0 = unset!)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIM_MON, "canPlayMusic", "()Z", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1)); // play (boolean)
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2)); // encoded state: 1=false, 2=true (0=never sent)
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ANIM_MON, "oalgo$lastMusicState", "I"));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, doSend));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ANIM_MON, "tickCount", "I"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        il.add(new InsnNode(Opcodes.IREM));
        il.add(new JumpInsnNode(Opcodes.IFNE, done));
        il.add(doSend);
        il.add(frame(new Object[]{ANIM_MON, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, ANIM_MON, "oalgo$lastMusicState", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, MSG_MUSIC));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIM_MON, "getId", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MSG_MUSIC, "<init>", "(IZ)V", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, PAYLOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PDIST, "sendToPlayersTrackingEntityAndSelf",
            "(L" + ENT + ";L" + PAYLOAD + ";[L" + PAYLOAD + ";)V", false));
        il.add(done);
        il.add(frame(new Object[]{ANIM_MON}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    // 7. CMBossInfoServer.setRenderType & setLife: send only to this.getPlayers()
    private static boolean patchBossInfo(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        if (checkOnly) return true;
        String[] targets = {"setRenderType", "setLife"};
        for (String mname : targets) {
            MethodNode mn = findMethod(cn, mname, "(I)V");
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            mn.localVariables = null;
            InsnList il = mn.instructions;
            LabelNode done = new LabelNode();
            LabelNode loop = new LabelNode();
            String fieldName = "setRenderType".equals(mname) ? "renderType" : "remainlife";
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BOSS_INFO, fieldName, "I"));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, BOSS_INFO, fieldName, "I"));
            // Display pkt = new Display(this.getId(), this.renderType, this.remainlife);
            il.add(new TypeInsnNode(Opcodes.NEW, MSG_BB_DISP));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOSS_INFO, "getId", "()Ljava/util/UUID;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BOSS_INFO, "renderType", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BOSS_INFO, "remainlife", "I"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MSG_BB_DISP, "<init>", "(Ljava/util/UUID;II)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOSS_INFO, "getPlayers", "()L" + COLL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(loop);
            il.add(frame(new Object[]{BOSS_INFO, Opcodes.INTEGER, MSG_BB_DISP, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SPLAYER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, PAYLOAD));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PDIST, "sendToPlayer",
                "(L" + SPLAYER + ";L" + PAYLOAD + ";[L" + PAYLOAD + ";)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(done);
            il.add(frame(new Object[]{BOSS_INFO, Opcodes.INTEGER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        addMarker(cn);
        return true;
    }

    // 8. Ignis_Entity.aiStep(): fix Ignis.ignoreMobGriefing -> Ignis.SeparatePhaseMusic before MessageMusic(true)
    private static boolean patchIgnis(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "aiStep", "()V");
        FieldInsnNode target = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && IGNIS_CFG.equals(fi.owner) && "ignoreMobGriefing".equals(fi.name)) {
                AbstractInsnNode p = n;
                for (int k = 0; k < 14 && p != null; k++) {
                    p = p.getNext();
                    if (p instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && MSG_MUSIC.equals(ti.desc)) {
                        target = fi;
                        break;
                    }
                }
                if (target != null) break;
            }
        }
        if (target == null) throw new IllegalStateException("Ignis_Entity.aiStep missing ignoreMobGriefing music typo");
        if (checkOnly) return true;
        target.name = "SeparatePhaseMusic";
        addMarker(cn);
        return true;
    }

    // 9a. Elite_DraugrAttackGoal.canUse(): do not return true when target is null/dead
    private static boolean patchEliteDraugrGoal(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        AbstractInsnNode first = mn.instructions.getFirst();
        while (first != null && first.getOpcode() < 0) first = first.getNext();
        if (first == null || first.getOpcode() != Opcodes.ALOAD) {
            throw new IllegalStateException("Unexpected start of Elite_DraugrAttackGoal.canUse");
        }
        if (checkOnly) return true;
        // Prepend: LivingEntity t = this.mob.getTarget(); if (t == null || !t.isAlive()) return false;
        InsnList pre = new InsnList();
        LabelNode retFalse = new LabelNode();
        LabelNode ok = new LabelNode();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, ED_GOAL, "mob", "L" + ED_ENT + ";"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ED_ENT, "getTarget", "()L" + LIV + ";", false));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 3)); // slots 1,2 used by long gameTime
        pre.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pre.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIV, "isAlive", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, ok));
        pre.add(retFalse);
        pre.add(frame(new Object[]{ED_GOAL, Opcodes.TOP, Opcodes.TOP, LIV}, new Object[]{}));
        pre.add(new InsnNode(Opcodes.ICONST_0));
        pre.add(new InsnNode(Opcodes.IRETURN));
        pre.add(ok);
        pre.add(frame(new Object[]{ED_GOAL, Opcodes.TOP, Opcodes.TOP, LIV}, new Object[]{}));
        mn.instructions.insert(pre);
        addMarker(cn);
        return true;
    }

    // 9b. Elite_Draugr_Entity$CrossBowReloadGoal.stop(): reset state to 0 if not charging
    private static boolean patchEliteDraugrReload(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        if (checkOnly) return true;
        MethodNode stop = findMethod(cn, "stop", "()V");
        stop.instructions.clear();
        stop.tryCatchBlocks.clear();
        stop.localVariables = null;
        InsnList il = stop.instructions;
        LabelNode useEnd = new LabelNode();
        LabelNode apply = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ED_RELOAD, "entity", "L" + ED_ENT + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ED_RELOAD, "entity", "L" + ED_ENT + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ED_ENT, "isChargingCrossbow", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, useEnd));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new JumpInsnNode(Opcodes.GOTO, apply));
        il.add(useEnd);
        il.add(frame(new Object[]{ED_RELOAD}, new Object[]{ED_ENT}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ED_RELOAD, "attackendstate", "I"));
        il.add(apply);
        il.add(frame(new Object[]{ED_RELOAD}, new Object[]{ED_ENT, Opcodes.INTEGER}));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ED_ENT, "setAttackState", "(I)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    // 10. TameableAIFollowOwnerWater & FlyingFollowSummonerGoal: read level() dynamically + owner/shouldFollow guard
    private static boolean patchFollowGoal(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        String owner = cn.name;
        boolean isWater = FOLLOW_W.equals(owner);
        String mobField = isWater ? "tameable" : "tameAnimal";
        String mobDesc = isWater
            ? "Lcom/github/L_Ender/cataclysm/entity/Pet/AnimationPet;"
            : "Lcom/github/L_Ender/cataclysm/entity/Pet/Summoned_Entity/Abstract_Summoned_Entity;";
        String mobType = isWater
            ? "com/github/L_Ender/cataclysm/entity/Pet/AnimationPet"
            : "com/github/L_Ender/cataclysm/entity/Pet/Summoned_Entity/Abstract_Summoned_Entity";

        MethodNode tp = findMethod(cn, "isTeleportFriendlyBlock", "(L" + BPOS + ";)Z");
        int count = 0;
        for (AbstractInsnNode n = tp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                && owner.equals(fi.owner) && "world".equals(fi.name)) {
                count++;
            }
        }
        if (count == 0) throw new IllegalStateException("No world field reads in " + owner + ".isTeleportFriendlyBlock");
        if (checkOnly) return true;
        List<AbstractInsnNode> toReplace = new ArrayList<>();
        for (AbstractInsnNode n = tp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                && owner.equals(fi.owner) && "world".equals(fi.name)) {
                toReplace.add(n);
            }
        }
        for (AbstractInsnNode n : toReplace) {
            InsnList rep = new InsnList();
            rep.add(new FieldInsnNode(Opcodes.GETFIELD, owner, mobField, mobDesc));
            rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mobType, "level", "()L" + LEVEL + ";", false));
            tp.instructions.insert(n, rep);
            tp.instructions.remove(n);
        }
        if (!isWater) {
            // FlyingFollowSummonerGoal.canContinueToUse(): guard owner != null && follower.shouldFollow()
            MethodNode ccu = findMethod(cn, "canContinueToUse", "()Z");
            InsnList pre = new InsnList();
            LabelNode retFalse = new LabelNode();
            LabelNode ok = new LabelNode();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "owner", "L" + LIV + ";"));
            pre.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "follower", "L" + IFOLLOWER + ";"));
            pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IFOLLOWER, "shouldFollow", "()Z", true));
            pre.add(new JumpInsnNode(Opcodes.IFNE, ok));
            pre.add(retFalse);
            pre.add(frame(new Object[]{owner}, new Object[]{}));
            pre.add(new InsnNode(Opcodes.ICONST_0));
            pre.add(new InsnNode(Opcodes.IRETURN));
            pre.add(ok);
            pre.add(frame(new Object[]{owner}, new Object[]{}));
            ccu.instructions.insert(pre);
        }
        addMarker(cn);
        return true;
    }

    // 11. Abyss_Portal_Entity.tick() & createAndSetSister()
    private static boolean patchAbyssPortal(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        MethodNode tick = findMethod(cn, "tick", "()V");
        // Find `NEW java/util/ArrayList` in tick() and guard it by moving inside the server/active check
        AbstractInsnNode newArr = null;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ALIST.equals(ti.desc)) {
                newArr = n;
                break;
            }
        }
        if (newArr == null) throw new IllegalStateException("Abyss_Portal_Entity.tick missing NEW ArrayList");
        MethodNode create = findMethod(cn, "createAndSetSister", "(L" + LEVEL + ";L" + DIR + ";)V");
        AbstractInsnNode getDest = null;
        for (AbstractInsnNode n = create.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getDestination".equals(mi.name)) {
                getDest = n;
                break;
            }
        }
        if (getDest == null) throw new IllegalStateException("Abyss_Portal_Entity.createAndSetSister missing getDestination");
        if (checkOnly) return true;

        // Add helper: private void oalgo$teleportEntities()
        MethodNode tpHelper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$teleportEntities", "()V", null, null);
        InsnList th = tpHelper.instructions;
        LabelNode thDone = new LabelNode();
        LabelNode thLoop = new LabelNode();
        LabelNode thNext = new LabelNode();
        LabelNode thOther = new LabelNode();
        // Early guard: if (level().isClientSide() || getDestination() == null || getLifespan() <= 20 || tickCount <= 20 || !getEntrance()) return;
        th.add(new VarInsnNode(Opcodes.ALOAD, 0));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PORTAL, "level", "()L" + LEVEL + ";", false));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        th.add(new JumpInsnNode(Opcodes.IFNE, thDone));
        th.add(new VarInsnNode(Opcodes.ALOAD, 0));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PORTAL, "getDestination", "()L" + BPOS + ";", false));
        th.add(new VarInsnNode(Opcodes.ASTORE, 1));
        th.add(new VarInsnNode(Opcodes.ALOAD, 1));
        th.add(new JumpInsnNode(Opcodes.IFNULL, thDone));
        th.add(new VarInsnNode(Opcodes.ALOAD, 0));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PORTAL, "getLifespan", "()I", false));
        th.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        th.add(new JumpInsnNode(Opcodes.IF_ICMPLE, thDone));
        th.add(new VarInsnNode(Opcodes.ALOAD, 0));
        th.add(new FieldInsnNode(Opcodes.GETFIELD, PORTAL, "tickCount", "I"));
        th.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        th.add(new JumpInsnNode(Opcodes.IF_ICMPLE, thDone));
        th.add(new VarInsnNode(Opcodes.ALOAD, 0));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PORTAL, "getEntrance", "()Z", false));
        th.add(new JumpInsnNode(Opcodes.IFEQ, thDone));

        // List<Entity> list = new ArrayList<>();
        th.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        th.add(new InsnNode(Opcodes.DUP));
        th.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
        th.add(new VarInsnNode(Opcodes.ASTORE, 2));
        th.add(new VarInsnNode(Opcodes.ALOAD, 2));
        th.add(new VarInsnNode(Opcodes.ALOAD, 0));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PORTAL, "level", "()L" + LEVEL + ";", false));
        th.add(new VarInsnNode(Opcodes.ALOAD, 0));
        th.add(new VarInsnNode(Opcodes.ALOAD, 0));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PORTAL, "getBoundingBox", "()L" + AABB + ";", false));
        th.add(new LdcInsnNode(0.20000000298023224D));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "deflate", "(D)L" + AABB + ";", false));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntities", "(L" + ENT + ";L" + AABB + ";)L" + LIST + ";", false));
        th.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "addAll", "(L" + COLL + ";)Z", true));
        th.add(new InsnNode(Opcodes.POP));
        th.add(new VarInsnNode(Opcodes.ALOAD, 2));
        th.add(new VarInsnNode(Opcodes.ALOAD, 0));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PORTAL, "level", "()L" + LEVEL + ";", false));
        th.add(new LdcInsnNode(Type.getObjectType(LEV)));
        th.add(new VarInsnNode(Opcodes.ALOAD, 0));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PORTAL, "getBoundingBox", "()L" + AABB + ";", false));
        th.add(new LdcInsnNode(3.0D));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(D)L" + AABB + ";", false));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntitiesOfClass",
            "(Ljava/lang/Class;L" + AABB + ";)L" + LIST + ";", false));
        th.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "addAll", "(L" + COLL + ";)Z", true));
        th.add(new InsnNode(Opcodes.POP));

        th.add(new VarInsnNode(Opcodes.ALOAD, 2));
        th.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()L" + ITER + ";", true));
        th.add(new VarInsnNode(Opcodes.ASTORE, 3));
        th.add(thLoop);
        th.add(frame(new Object[]{PORTAL, BPOS, LIST, ITER}, new Object[]{}));
        th.add(new VarInsnNode(Opcodes.ALOAD, 3));
        th.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        th.add(new JumpInsnNode(Opcodes.IFEQ, thDone));
        th.add(new VarInsnNode(Opcodes.ALOAD, 3));
        th.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        th.add(new TypeInsnNode(Opcodes.CHECKCAST, ENT));
        th.add(new VarInsnNode(Opcodes.ASTORE, 4));
        th.add(new VarInsnNode(Opcodes.ALOAD, 4));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "isOnPortalCooldown", "()Z", false));
        th.add(new JumpInsnNode(Opcodes.IFNE, thNext));
        th.add(new VarInsnNode(Opcodes.ALOAD, 4));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "isShiftKeyDown", "()Z", false));
        th.add(new JumpInsnNode(Opcodes.IFNE, thNext));
        th.add(new VarInsnNode(Opcodes.ALOAD, 4));
        th.add(new TypeInsnNode(Opcodes.INSTANCEOF, PORTAL));
        th.add(new JumpInsnNode(Opcodes.IFNE, thNext));
        th.add(new VarInsnNode(Opcodes.ALOAD, 4));
        th.add(new TypeInsnNode(Opcodes.INSTANCEOF, LEV));
        th.add(new JumpInsnNode(Opcodes.IFEQ, thOther));
        th.add(new VarInsnNode(Opcodes.ALOAD, 4));
        th.add(new TypeInsnNode(Opcodes.CHECKCAST, LEV));
        th.add(new VarInsnNode(Opcodes.ALOAD, 1));
        th.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEC3, "atCenterOf", "(Lnet/minecraft/core/Vec3i;)L" + VEC3 + ";", false));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEV, "teleportTo", "(L" + VEC3 + ";)V", false));
        th.add(new VarInsnNode(Opcodes.ALOAD, 4));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "setPortalCooldown", "()V", false));
        th.add(new VarInsnNode(Opcodes.ALOAD, 4));
        th.add(new TypeInsnNode(Opcodes.CHECKCAST, LEV));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEV, "resetPortalLogic", "()V", false));
        th.add(new JumpInsnNode(Opcodes.GOTO, thNext));
        th.add(thOther);
        th.add(frame(new Object[]{PORTAL, BPOS, LIST, ITER, ENT}, new Object[]{}));
        th.add(new VarInsnNode(Opcodes.ALOAD, 4));
        th.add(new VarInsnNode(Opcodes.ALOAD, 1));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        th.add(new InsnNode(Opcodes.I2F));
        th.add(new LdcInsnNode(0.5F));
        th.add(new InsnNode(Opcodes.FADD));
        th.add(new InsnNode(Opcodes.F2D));
        th.add(new VarInsnNode(Opcodes.ALOAD, 1));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        th.add(new InsnNode(Opcodes.I2F));
        th.add(new LdcInsnNode(0.5F));
        th.add(new InsnNode(Opcodes.FADD));
        th.add(new InsnNode(Opcodes.F2D));
        th.add(new VarInsnNode(Opcodes.ALOAD, 1));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        th.add(new InsnNode(Opcodes.I2F));
        th.add(new LdcInsnNode(0.5F));
        th.add(new InsnNode(Opcodes.FADD));
        th.add(new InsnNode(Opcodes.F2D));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "teleportTo", "(DDD)V", false));
        th.add(new VarInsnNode(Opcodes.ALOAD, 4));
        th.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "setPortalCooldown", "()V", false));
        th.add(thNext);
        th.add(frame(new Object[]{PORTAL, BPOS, LIST, ITER}, new Object[]{}));
        th.add(new JumpInsnNode(Opcodes.GOTO, thLoop));
        th.add(thDone);
        th.add(frame(new Object[]{PORTAL}, new Object[]{}));
        th.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(tpHelper);

        // In tick(), locate `this.setLifespan(this.getLifespan() - 1)` right after the entity block and replace [newArr .. before setLifespan]
        // Find the `ALOAD 0; ALOAD 0; INVOKEVIRTUAL getLifespan; ICONST_1; ISUB; INVOKEVIRTUAL setLifespan`
        AbstractInsnNode lifespanBlock = null;
        for (AbstractInsnNode n = newArr; n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "setLifespan".equals(mi.name)) {
                // Walk backwards to the matching ALOAD 0
                AbstractInsnNode a = n;
                int aload0Count = 0;
                while (a != null && aload0Count < 2) {
                    a = a.getPrevious();
                    if (a instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) aload0Count++;
                }
                lifespanBlock = a;
                break;
            }
        }
        if (lifespanBlock == null) throw new IllegalStateException("Abyss_Portal_Entity.tick missing setLifespan after entity block");
        // Insert call before lifespanBlock, remove [newArr .. lifespanBlock)
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PORTAL, "oalgo$teleportEntities", "()V", false));
        AbstractInsnNode callFirst = call.getFirst();
        // Remove all nodes from newArr up to (not including) lifespanBlock, preserving label targets
        AbstractInsnNode cur = newArr;
        while (cur != null && cur != lifespanBlock) {
            AbstractInsnNode nxt = cur.getNext();
            if (!(cur instanceof LabelNode)) {
                tick.instructions.remove(cur);
            }
            cur = nxt;
        }
        tick.instructions.insertBefore(lifespanBlock, call);
        // Collapse any stale frames/line numbers immediately before callFirst
        AbstractInsnNode prev = callFirst.getPrevious();
        while (prev != null && (prev instanceof FrameNode || prev instanceof LineNumberNode)) {
            AbstractInsnNode pp = prev.getPrevious();
            tick.instructions.remove(prev);
            prev = pp;
        }
        if (prev instanceof LabelNode) {
            tick.instructions.insertBefore(callFirst, frame(new Object[]{PORTAL}, new Object[]{}));
        }
        // After callFirst, drop removed List local from any remaining original frames
        for (AbstractInsnNode n = callFirst; n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() == 2 && LIST.equals(fn.local.get(1))) {
                fn.local = new ArrayList<>(List.of(PORTAL));
            }
        }
        // Ensure no two FrameNodes occupy the same instruction offset (no real insn between them)
        boolean seenFrameSinceInsn = false;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof FrameNode) {
                if (seenFrameSinceInsn) {
                    tick.instructions.remove(n);
                } else {
                    seenFrameSinceInsn = true;
                }
            } else if (n.getOpcode() >= 0) {
                seenFrameSinceInsn = false;
            }
            n = nxt;
        }

        // createAndSetSister: add safeDestination != null check
        AbstractInsnNode astoreDest = getDest.getNext();
        while (astoreDest != null && astoreDest.getOpcode() < 0) astoreDest = astoreDest.getNext();
        if (!(astoreDest instanceof VarInsnNode vi) || vi.getOpcode() != Opcodes.ASTORE) {
            throw new IllegalStateException("createAndSetSister expected ASTORE after getDestination");
        }
        int destSlot = vi.var;
        LabelNode retEnd = null;
        for (AbstractInsnNode n = create.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                AbstractInsnNode p = n.getPrevious();
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                retEnd = (LabelNode) p;
                break;
            }
        }
        if (retEnd == null) {
            retEnd = new LabelNode();
            AbstractInsnNode lastRet = create.instructions.getLast();
            while (lastRet != null && lastRet.getOpcode() != Opcodes.RETURN) lastRet = lastRet.getPrevious();
            create.instructions.insertBefore(lastRet, retEnd);
            create.instructions.insertBefore(lastRet, frame(new Object[]{PORTAL, LEVEL, DIR, PORTAL}, new Object[]{}));
        }
        LabelNode nonNull = new LabelNode();
        InsnList nc = new InsnList();
        nc.add(new VarInsnNode(Opcodes.ALOAD, destSlot));
        nc.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
        nc.add(new InsnNode(Opcodes.RETURN));
        nc.add(nonNull);
        nc.add(frame(new Object[]{PORTAL, LEVEL, DIR, PORTAL, BPOS}, new Object[]{}));
        create.instructions.insert(astoreDest, nc);

        addMarker(cn);
        return true;
    }

    // 12. Scylla_Ceraunus_Entity.tick(): eliminate both getEntitiesOfClass scans + discard if controller==null while grab
    private static boolean patchScyllaCeraunus(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        if (checkOnly) return true;
        MethodNode tick = findMethod(cn, "tick", "()V");
        tick.instructions.clear();
        tick.tryCatchBlocks.clear();
        tick.localVariables = null;
        InsnList il = tick.instructions;
        LabelNode notHook = new LabelNode();
        LabelNode done = new LabelNode();
        LabelNode noPass1 = new LabelNode();
        LabelNode acceptOk = new LabelNode();
        LabelNode noClient = new LabelNode();
        LabelNode noShift = new LabelNode();
        LabelNode noHit2 = new LabelNode();
        LabelNode noPass2 = new LabelNode();
        LabelNode checkNullCtrl = new LabelNode();

        // super.tick();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/projectile/arrow/AbstractArrow", "tick", "()V", false));
        // Entity controller = this.getController();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getController", "()L" + ENT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SCYLLA));
        il.add(new JumpInsnNode(Opcodes.IFEQ, checkNullCtrl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SCYLLA));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // levi
        // entityData.set(CONTROLLER_ID, levi.getId()); levi.setAnchorUUID(getUUID());
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CERAUNUS, "entityData", "Lnet/minecraft/network/syncher/SynchedEntityData;"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CERAUNUS, "CONTROLLER_ID", "Lnet/minecraft/network/syncher/EntityDataAccessor;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCYLLA, "getId", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/syncher/SynchedEntityData", "set",
            "(Lnet/minecraft/network/syncher/EntityDataAccessor;L" + OBJ + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getUUID", "()Ljava/util/UUID;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCYLLA, "setAnchorUUID", "(Ljava/util/UUID;)V", false));

        // if (getHookMode()) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getHookMode", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, notHook));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getGrab", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "level", "()L" + LEVEL + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, done));
        // direct bbox intersection with levi instead of getEntitiesOfClass
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new LdcInsnNode(0.30000001192092896D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "deflate", "(D)L" + AABB + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCYLLA, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "intersects", "(L" + AABB + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getPassengers", "()L" + LIST + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, noPass1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getPassengers", "()L" + LIST + ";", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENT));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "setShiftKeyDown", "(Z)V", false));
        il.add(noPass1);
        il.add(frame(new Object[]{CERAUNUS, ENT, SCYLLA}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "discard", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, done));

        // } else if (getGrab()) {
        il.add(notHook);
        il.add(frame(new Object[]{CERAUNUS, ENT, SCYLLA}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getGrab", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "isAcceptibleReturnOwner", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, acceptOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "discard", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, done));
        il.add(acceptOk);
        il.add(frame(new Object[]{CERAUNUS, ENT, SCYLLA}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "setNoPhysics", "(Z)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "getEyePosition", "()L" + VEC3 + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "position", "()L" + VEC3 + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "subtract", "(L" + VEC3 + ";)L" + VEC3 + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3)); // vec3
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getX", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getY", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "y", "D"));
        il.add(new LdcInsnNode(0.045D));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getZ", "()D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "setPosRaw", "(DDD)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getYrotOld", "()F", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "setYRot", "(F)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "level", "()L" + LEVEL + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, noClient));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getY", "()D", false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CERAUNUS, "yOld", "D"));
        il.add(new JumpInsnNode(Opcodes.GOTO, noHit2));
        il.add(noClient);
        il.add(frame(new Object[]{CERAUNUS, ENT, SCYLLA, VEC3}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getPassengers", "()L" + LIST + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, noShift));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getPassengers", "()L" + LIST + ";", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENT));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "isShiftKeyDown", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, noShift));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getPassengers", "()L" + LIST + ";", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENT));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "setShiftKeyDown", "(Z)V", false));
        il.add(noShift);
        il.add(frame(new Object[]{CERAUNUS, ENT, SCYLLA, VEC3}, new Object[]{}));
        // direct bbox intersection with levi
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new LdcInsnNode(0.30000001192092896D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "deflate", "(D)L" + AABB + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCYLLA, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "intersects", "(L" + AABB + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, noHit2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getPassengers", "()L" + LIST + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, noPass2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getPassengers", "()L" + LIST + ";", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENT));
        il.add(new TypeInsnNode(Opcodes.NEW, "com/github/L_Ender/cataclysm/message/MessageEntityCameraSwitch$FirstPerson"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getPassengers", "()L" + LIST + ";", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENT));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "getId", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/github/L_Ender/cataclysm/message/MessageEntityCameraSwitch$FirstPerson", "<init>", "(I)V", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, PAYLOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PDIST, "sendToPlayersTrackingEntityAndSelf",
            "(L" + ENT + ";L" + PAYLOAD + ";[L" + PAYLOAD + ";)V", false));
        il.add(noPass2);
        il.add(frame(new Object[]{CERAUNUS, ENT, SCYLLA, VEC3}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "discard", "()V", false));
        il.add(noHit2);
        il.add(frame(new Object[]{CERAUNUS, ENT, SCYLLA, VEC3}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getDeltaMovement", "()L" + VEC3 + ";", false));
        il.add(new LdcInsnNode(0.95D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "scale", "(D)L" + VEC3 + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "normalize", "()L" + VEC3 + ";", false));
        il.add(new LdcInsnNode(0.2D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "scale", "(D)L" + VEC3 + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "add", "(L" + VEC3 + ";)L" + VEC3 + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "setDeltaMovement", "(L" + VEC3 + ";)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, done));

        // else if (controller == null && !level.isClientSide() && getGrab()) discard()
        il.add(checkNullCtrl);
        il.add(frame(new Object[]{CERAUNUS, ENT}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "level", "()L" + LEVEL + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "getGrab", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CERAUNUS, "discard", "()V", false));

        il.add(done);
        il.add(frame(new Object[]{CERAUNUS, ENT}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    // 13. EMP_Block_Entity.tick(): guard server-side mutations & client-side particle + MC 26.4 ABI fixes
    private static boolean patchEmpBe(ClassNode cn, boolean checkOnly) {
        String entType = "net/minecraft/world/entity/EntityType";
        String playSoundBad = "(L" + PLAYER + ";L" + BPOS + ";L" + SEVENT + ";L" + SSOURCE + ";FF)V";
        String playSoundGood = "(L" + ENT + ";L" + BPOS + ";L" + SEVENT + ";L" + SSOURCE + ";FF)V";
        String dmgBad = "(L" + LEVEL + ";Lnet/minecraft/resources/ResourceKey;)L" + DSRC + ";";
        String dmgGood = "(L" + LEVEL + ";Lnet/minecraft/resources/ResourceKey;[L" + entType + ";)L" + DSRC + ";";

        if (hasMarker(cn)) {
            MethodNode existingTick = findMethod(cn, "tick", "()V");
            List<MethodInsnNode> badPlay = new ArrayList<>();
            List<MethodInsnNode> badDmg = new ArrayList<>();
            for (AbstractInsnNode n = existingTick.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi) {
                    if (LEVEL.equals(mi.owner) && "playSound".equals(mi.name) && playSoundBad.equals(mi.desc)) {
                        badPlay.add(mi);
                    } else if (CMDMG.equals(mi.owner) && "getDamageSource".equals(mi.name) && dmgBad.equals(mi.desc)) {
                        badDmg.add(mi);
                    }
                }
            }
            if (badPlay.isEmpty() && badDmg.isEmpty()) return false;
            if (checkOnly) return true;
            for (MethodInsnNode mi : badPlay) {
                mi.desc = playSoundGood;
            }
            for (MethodInsnNode mi : badDmg) {
                InsnList varargs = new InsnList();
                varargs.add(new InsnNode(Opcodes.ICONST_0));
                varargs.add(new TypeInsnNode(Opcodes.ANEWARRAY, entType));
                existingTick.instructions.insertBefore(mi, varargs);
                mi.desc = dmgGood;
            }
            return true;
        }
        if (checkOnly) return true;
        MethodNode mn = findMethod(cn, "tick", "()V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode notEmp1 = new LabelNode();
        LabelNode afterInc = new LabelNode();
        LabelNode afterDec = new LabelNode();
        LabelNode serverBranch = new LabelNode();
        LabelNode loop = new LabelNode();
        LabelNode done = new LabelNode();
        LabelNode retNull = new LabelNode();

        // this.prevChompProgress = this.chompProgress;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "chompProgress", "F"));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EMP_BE, "prevChompProgress", "F"));
        // boolean powered=false (1), overload=false (2)
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EMP_BE, "getBlockState", "()L" + BSTATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "getBlock", "()L" + BLOCK + ";", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, EMP_BLK));
        il.add(new JumpInsnNode(Opcodes.IFEQ, notEmp1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, EMP_BLK, "POWERED", "L" + BPROP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "getValue", "(L" + PROP + ";)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, EMP_BLK, "OVERLOAD", "L" + BPROP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "getValue", "(L" + PROP + ";)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(notEmp1);
        il.add(frame(new Object[]{EMP_BE, Opcodes.INTEGER, Opcodes.INTEGER, BSTATE}, new Object[]{}));

        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, afterInc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "chompProgress", "F"));
        il.add(new LdcInsnNode(15.0F));
        il.add(new InsnNode(Opcodes.FCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGE, afterInc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "chompProgress", "F"));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EMP_BE, "chompProgress", "F"));
        il.add(afterInc);
        il.add(frame(new Object[]{EMP_BE, Opcodes.INTEGER, Opcodes.INTEGER, BSTATE}, new Object[]{}));

        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNE, afterDec));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "chompProgress", "F"));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCMPL));
        il.add(new JumpInsnNode(Opcodes.IFLE, afterDec));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "chompProgress", "F"));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new InsnNode(Opcodes.FSUB));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EMP_BE, "chompProgress", "F"));
        il.add(afterDec);
        il.add(frame(new Object[]{EMP_BE, Opcodes.INTEGER, Opcodes.INTEGER, BSTATE}, new Object[]{}));

        // if (this.level != null && !overload && chompProgress == 15.0F)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "level", "L" + LEVEL + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, done));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "chompProgress", "F"));
        il.add(new LdcInsnNode(15.0F));
        il.add(new InsnNode(Opcodes.FCMPL));
        il.add(new JumpInsnNode(Opcodes.IFNE, done));

        // pos = getBlockPos() (slot 4)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EMP_BE, "getBlockPos", "()L" + BPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "level", "L" + LEVEL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, serverBranch));

        // client-only particle
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "level", "L" + LEVEL + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MOD_PARTICLE, "EM_PULSE", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEF_HOLDER, "get", "()L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, POPT));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "addParticle", "(L" + POPT + ";DDDDDD)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, done));

        // server-only mutation + screenshake + sound + damage
        il.add(serverBranch);
        il.add(frame(new Object[]{EMP_BE, Opcodes.INTEGER, Opcodes.INTEGER, BSTATE, BPOS}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "level", "L" + LEVEL + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEC3, "atCenterOf", "(Lnet/minecraft/core/Vec3i;)L" + VEC3 + ";", false));
        il.add(new LdcInsnNode(20.0F));
        il.add(new LdcInsnNode(0.01F));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SHAKE, "ScreenShake", "(L" + LEVEL + ";L" + VEC3 + ";FFII)V", false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "level", "L" + LEVEL + ";"));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MOD_SOUNDS, "EMP_ACTIVATED", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEF_HOLDER, "get", "()L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SEVENT));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SSOURCE, "BLOCKS", "L" + SSOURCE + ";"));
        il.add(new LdcInsnNode(4.0F));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "level", "L" + LEVEL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getRandom", "()L" + RNG + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RNG, "nextFloat", "()F", true));
        il.add(new LdcInsnNode(0.2F));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "playSound",
            "(L" + ENT + ";L" + BPOS + ";L" + SEVENT + ";L" + SSOURCE + ";FF)V", false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "level", "L" + LEVEL + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, EMP_BLK, "OVERLOAD", "L" + BPROP + ";"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "setValue",
            "(L" + PROP + ";Ljava/lang/Comparable;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BSTATE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "setBlockAndUpdate", "(L" + BPOS + ";L" + BSTATE + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        // AABB screamBox = new AABB(x-5, y-5, z-5, x+5, y+5, z+5);
        il.add(new TypeInsnNode(Opcodes.NEW, AABB));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(4.5D));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(4.5D));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(4.5D));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(5.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(5.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(5.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AABB, "<init>", "(DDDDDD)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "level", "L" + LEVEL + ";"));
        il.add(new LdcInsnNode(Type.getObjectType(LIV)));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntitiesOfClass",
            "(Ljava/lang/Class;L" + AABB + ";)L" + LIST + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(loop);
        il.add(frame(new Object[]{EMP_BE, Opcodes.INTEGER, Opcodes.INTEGER, BSTATE, BPOS, AABB, ITER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIV));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "level", "L" + LEVEL + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CMDMG, "EMP", "Lnet/minecraft/resources/ResourceKey;"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, entType));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CMDMG, "getDamageSource",
            "(L" + LEVEL + ";Lnet/minecraft/resources/ResourceKey;[L" + entType + ";)L" + DSRC + ";", false));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIV, "getRandom", "()L" + RNG + ";", false));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RNG, "nextInt", "(I)I", true));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIV, "hurt", "(L" + DSRC + ";F)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(done);
        il.add(frame(new Object[]{EMP_BE, Opcodes.INTEGER, Opcodes.INTEGER, BSTATE}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EMP_BE, "ticksExisted", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EMP_BE, "ticksExisted", "I"));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    // 14. Lava_Bomb_Entity.tick(): discard after maxLavaTime even if lavaPos == BlockPos.ZERO
    private static boolean patchLavaBomb(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "tick", "()V");
        AbstractInsnNode eqCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "equals".equals(mi.name) && BPOS.equals(mi.owner)) {
                eqCall = n;
                break;
            }
        }
        if (eqCall == null) throw new IllegalStateException("Lava_Bomb_Entity.tick missing BlockPos.ZERO.equals(lavaPos)");
        if (checkOnly) return true;
        // Replace `if (ZERO.equals(lavaPos)) skip` -> always false (POP2; ICONST_0) so IFNE never skips discard()!
        InsnList rep = new InsnList();
        rep.add(new InsnNode(Opcodes.POP2));
        rep.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.insert(eqCall, rep);
        mn.instructions.remove(eqCall);
        addMarker(cn);
        return true;
    }

    // 15. Tidal_Tentacle_Entity: retract when creator missing/dead (tickCount > 1) + null-check child in createChain
    private static boolean patchTidalTentacle(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        MethodNode tick = findMethod(cn, "tick", "()V");
        MethodNode cc = findMethod(cn, "createChain", "(L" + ENT + ";)V");
        AbstractInsnNode astoreChild = null;
        for (AbstractInsnNode n = cc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && TENTACLE.equals(ti.desc)) {
                AbstractInsnNode nxt = n.getNext();
                while (nxt != null && nxt.getOpcode() < 0) nxt = nxt.getNext();
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    astoreChild = nxt;
                    break;
                }
            }
        }
        if (astoreChild == null) throw new IllegalStateException("Tidal_Tentacle_Entity.createChain missing child ASTORE");
        if (checkOnly) return true;

        // Add helper called at start of tick(): private void oalgo$checkCreatorAlive()
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$checkCreatorAlive", "()V", null, null);
        LabelNode hDone = new LabelNode();
        LabelNode hRetract = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TENTACLE, "level", "()L" + LEVEL + ";", false));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, hDone));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, TENTACLE, "tickCount", "I"));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        helper.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, hDone));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TENTACLE, "isRetracting", "()Z", false));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, hDone));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TENTACLE, "getCreatorEntity", "()L" + ENT + ";", false));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, hRetract));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "isAlive", "()Z", false));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, hDone));
        helper.instructions.add(hRetract);
        helper.instructions.add(frame(new Object[]{TENTACLE, ENT}, new Object[]{}));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TENTACLE, "setRetracting", "(Z)V", false));
        helper.instructions.add(hDone);
        helper.instructions.add(frame(new Object[]{TENTACLE}, new Object[]{}));
        helper.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TENTACLE, "oalgo$checkCreatorAlive", "()V", false));
        tick.instructions.insert(pre);

        // createChain null-check
        int childSlot = ((VarInsnNode) astoreChild).var;
        LabelNode childOk = new LabelNode();
        InsnList nc = new InsnList();
        nc.add(new VarInsnNode(Opcodes.ALOAD, childSlot));
        nc.add(new JumpInsnNode(Opcodes.IFNONNULL, childOk));
        nc.add(new InsnNode(Opcodes.RETURN));
        nc.add(childOk);
        nc.add(frame(new Object[]{TENTACLE, ENT, TENTACLE}, new Object[]{}));
        cc.instructions.insert(astoreChild, nc);

        addMarker(cn);
        return true;
    }

    // 16a. Safe (LivingEntity) level.getEntity(id) casts
    private static boolean patchSafeLivingCast(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        List<TypeInsnNode> hits = new ArrayList<>();
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "getEntity".equals(mi.name) && "(I)Lnet/minecraft/world/entity/Entity;".equals(mi.desc)) {
                    AbstractInsnNode nxt = n.getNext();
                    while (nxt != null && nxt.getOpcode() < 0) nxt = nxt.getNext();
                    if (nxt instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && LIV.equals(ti.desc)) {
                        hits.add(ti);
                    }
                }
            }
        }
        if (hits.isEmpty()) throw new IllegalStateException("No unchecked (LivingEntity)getEntity(int) in " + cn.name);
        if (checkOnly) return true;
        ensureAsLivingHelper(cn);
        for (TypeInsnNode ti : hits) {
            MethodNode ownerMn = null;
            for (MethodNode mn : cn.methods) {
                if (mn.instructions.contains(ti)) { ownerMn = mn; break; }
            }
            if (ownerMn != null) {
                ownerMn.instructions.set(ti, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, cn.name, "oalgo$asLiving", "(L" + ENT + ";)L" + LIV + ";", false
                ));
            }
        }
        addMarker(cn);
        return true;
    }

    // 16b. The_Leviathan_Entity: null-check portal in createPortal2 + check isRemoved() on portalTarget expiry
    private static boolean patchLeviathan(ClassNode cn, boolean checkOnly) {
        if (hasMarker(cn)) return false;
        MethodNode cp2 = findMethod(cn, "createPortal2", "(DDDL" + VEC3 + ";)V");
        AbstractInsnNode astorePortal = null;
        for (AbstractInsnNode n = cp2.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && PORTAL.equals(ti.desc)) {
                AbstractInsnNode nxt = n.getNext();
                while (nxt != null && nxt.getOpcode() < 0) nxt = nxt.getNext();
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    astorePortal = nxt;
                    break;
                }
            }
        }
        if (astorePortal == null) throw new IllegalStateException("The_Leviathan_Entity.createPortal2 missing portal ASTORE");
        MethodInsnNode getLifeCall = null;
        MethodNode lifeOwner = null;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && PORTAL.equals(mi.owner) && "getLifespan".equals(mi.name) && "()I".equals(mi.desc)) {
                    getLifeCall = mi;
                    lifeOwner = mn;
                    break;
                }
            }
            if (getLifeCall != null) break;
        }
        if (getLifeCall == null) throw new IllegalStateException("The_Leviathan_Entity missing portalTarget.getLifespan()");
        if (checkOnly) return true;

        // Add helper: private static int oalgo$portalLifespan(Abyss_Portal_Entity p) -> p.isRemoved() ? 0 : p.getLifespan()
        MethodNode hLife = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$portalLifespan", "(L" + PORTAL + ";)I", null, null
        );
        LabelNode remLbl = new LabelNode();
        hLife.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hLife.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PORTAL, "isRemoved", "()Z", false));
        hLife.instructions.add(new JumpInsnNode(Opcodes.IFNE, remLbl));
        hLife.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hLife.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PORTAL, "getLifespan", "()I", false));
        hLife.instructions.add(new InsnNode(Opcodes.IRETURN));
        hLife.instructions.add(remLbl);
        hLife.instructions.add(frame(new Object[]{PORTAL}, new Object[]{}));
        hLife.instructions.add(new InsnNode(Opcodes.ICONST_0));
        hLife.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hLife);

        lifeOwner.instructions.set(getLifeCall, new MethodInsnNode(
            Opcodes.INVOKESTATIC, LEV, "oalgo$portalLifespan", "(L" + PORTAL + ";)I", false
        ));

        // createPortal2 null check
        int pSlot = ((VarInsnNode) astorePortal).var;
        LabelNode ok = new LabelNode();
        InsnList nc = new InsnList();
        nc.add(new VarInsnNode(Opcodes.ALOAD, pSlot));
        nc.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
        nc.add(new InsnNode(Opcodes.RETURN));
        nc.add(ok);
        nc.add(frame(new Object[]{LEV, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, VEC3, PORTAL}, new Object[]{}));
        cp2.instructions.insert(astorePortal, nc);

        addMarker(cn);
        return true;
    }

    // 17a. SemiAquaticPathNavigator.canMoveDirectly(Vec3, Vec3) -> delegates to 5-arg method
    private static boolean patchSemiNav(ClassNode cn, boolean checkOnly) {
        String desc = "(L" + VEC3 + ";L" + VEC3 + ";)Z";
        if (hasMethod(cn, "canMoveDirectly", desc)) return false;
        if (checkOnly) return true;
        MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "canMoveDirectly", desc, null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEMI_NAV, "canMoveDirectly",
            "(L" + VEC3 + ";L" + VEC3 + ";III)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mn);
        return true;
    }

    // 17b. lerpMotion(Vec3) -> delegates to lerpMotion(DDD)V
    private static boolean patchLerpMotion(ClassNode cn, boolean checkOnly) {
        String desc = "(L" + VEC3 + ";)V";
        if (hasMethod(cn, "lerpMotion", desc)) return false;
        if (checkOnly) return true;
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "lerpMotion", desc, null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "y", "D"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "lerpMotion", "(DDD)V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
        return true;
    }

    // 17c. PointedIcicleBlock.isPathfindable(BlockState, PathComputationType) -> false
    private static boolean patchIcicle(ClassNode cn, boolean checkOnly) {
        String desc = "(L" + BSTATE + ";L" + PCT + ";)Z";
        if (hasMethod(cn, "isPathfindable", desc)) return false;
        if (checkOnly) return true;
        MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "isPathfindable", desc, null, null);
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mn);
        return true;
    }

    private static boolean apply(ClassNode cn, boolean checkOnly) {
        String n = cn.name;
        if (RIFT.equals(n)) return patchDimensionalRift(cn, checkOnly);
        if (CMNAV.equals(n)) return patchCMPathNavigateGround(cn, checkOnly);
        if (RIDE_GOAL.equals(n)) return patchRidingCoralssus(cn, checkOnly);
        if (FIND_WATER_CLASSES.contains(n) || LEAVE_WATER.equals(n)) return patchWaterGoal(cn, checkOnly);
        if (SEMI_SWIM.equals(n)) return patchSemiAquaticSwim(cn, checkOnly);
        if (ANIM_MON.equals(n)) return patchAnimationMonsters(cn, checkOnly);
        if (BOSS_INFO.equals(n)) return patchBossInfo(cn, checkOnly);
        if (IGNIS.equals(n)) return patchIgnis(cn, checkOnly);
        if (ED_GOAL.equals(n)) return patchEliteDraugrGoal(cn, checkOnly);
        if (ED_RELOAD.equals(n)) return patchEliteDraugrReload(cn, checkOnly);
        if (FOLLOW_W.equals(n) || FOLLOW_FLY.equals(n)) return patchFollowGoal(cn, checkOnly);
        if (PORTAL.equals(n)) return patchAbyssPortal(cn, checkOnly);
        if (CERAUNUS.equals(n)) return patchScyllaCeraunus(cn, checkOnly);
        if (EMP_BE.equals(n)) return patchEmpBe(cn, checkOnly);
        if (LAVA_BOMB.equals(n)) return patchLavaBomb(cn, checkOnly);
        if (TENTACLE.equals(n)) return patchTidalTentacle(cn, checkOnly);
        if (SAFE_CAST_CLASSES.contains(n)) return patchSafeLivingCast(cn, checkOnly);
        if (LEV.equals(n)) return patchLeviathan(cn, checkOnly);
        if (SEMI_NAV.equals(n)) return patchSemiNav(cn, checkOnly);
        if (LERP_CLASSES.contains(n)) return patchLerpMotion(cn, checkOnly);
        if (ICICLE.equals(n)) return patchIcicle(cn, checkOnly);
        throw new IllegalStateException("Unhandled target class: " + n);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        if ("check".equals(mode)) {
            boolean needs = apply(cn, true);
            System.out.println(needs ? "UNPATCHED" : "PATCHED");
            System.exit(needs ? 1 : 0);
        }

        boolean changed = apply(cn, false);
        if (!changed) {
            Files.write(outPath, raw);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, cn.name);
        Files.write(outPath, out);
        System.out.println("PATCHED");
    }
}
"""

JAVA_VERIFY_SRC = r"""
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class VerifyJvmLoad {
    public static void main(String[] args) throws Exception {
        String jarPath = args[0];
        String[] extraJars = args[1].split(java.io.File.pathSeparator);
        List<URL> urls = new ArrayList<>();
        urls.add(Paths.get(jarPath).toUri().toURL());
        for (String j : extraJars) {
            if (!j.isEmpty() && Files.exists(Paths.get(j))) {
                urls.add(Paths.get(j).toUri().toURL());
            }
        }
        try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), VerifyJvmLoad.class.getClassLoader())) {
            int ok = 0;
            for (int i = 2; i < args.length; i++) {
                String cls = args[i].replace('/', '.');
                if (cls.endsWith(".class")) cls = cls.substring(0, cls.length() - 6);
                Class<?> c = Class.forName(cls, false, cl);
                // Force full bytecode verification of every method/field via getDeclaredMethods()
                c.getDeclaredMethods();
                c.getDeclaredFields();
                ok++;
            }
            System.out.println("VERIFIED_ALL=" + ok);
        }
    }
}
"""


def find_asm_cp() -> str:
    candidates = [
        DEFAULT_BUILD_ROOT / "gpucraft-test-server" / "libraries" / "org" / "ow2" / "asm",
        DEFAULT_BUILD_ROOT / "porter-test-server" / "libraries" / "org" / "ow2" / "asm",
        DEFAULT_BUILD_ROOT / "_worldgen_bench" / "libraries" / "org" / "ow2" / "asm",
    ]
    needed = ["asm", "asm-tree", "asm-analysis", "asm-util", "asm-commons"]
    for base in candidates:
        if not base.exists():
            continue
        jars = []
        for art in needed:
            found = sorted((base / art).glob("*/*.jar")) if (base / art).exists() else []
            if found:
                jars.append(str(found[-1]))
        if len(jars) == len(needed):
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-analysis, asm-util, asm-commons)")


def find_mc_verify_cp() -> str:
    jars: list[Path] = []
    patched = (
        DEFAULT_BUILD_ROOT
        / "gpucraft-repo"
        / "port"
        / "mods-src"
        / "gpucraft"
        / "build"
        / "moddev"
        / "artifacts"
        / "minecraft-patched-26.4.0.32-beta-merged.jar"
    )
    if patched.exists():
        jars.append(patched)
    lib_root = DEFAULT_BUILD_ROOT / "gpucraft-test-server" / "libraries"
    if lib_root.exists():
        for j in sorted(lib_root.rglob("*.jar")):
            s = str(j).lower()
            if any(k in s for k in ("neoforge", "fastutil", "guava", "brigadier", "datafixerupper", "serialization", "joml", "slf4j", "log4j", "commons", "netty", "gson", "jsr305", "annotations", "mixin", "bus", "fml", "modlauncher")):
                jars.append(j)
    return os.pathsep.join(str(p) for p in jars)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def check_bad_jij(jar_path: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar_path, "r") as z:
        for info in z.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad += 1
    return bad


def run_javap_check(jar_path: Path) -> int:
    classes = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
    res = subprocess.run(["javap", "-cp", str(jar_path), "-p", "-c", "-v", *classes], capture_output=True, text=True)
    return len(re.findall(r"^Error:", res.stdout + "\n" + res.stderr, re.M))


def compile_helpers(tmp: Path, asm_cp: str) -> tuple[Path, Path]:
    p_src = tmp / "PatchCataclysmMobAi.java"
    v_src = tmp / "VerifyJvmLoad.java"
    p_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    v_src.write_text(JAVA_VERIFY_SRC, encoding="utf-8")
    res = subprocess.run(["javac", "-cp", asm_cp, str(p_src), str(v_src)], capture_output=True, text=True)
    if res.returncode != 0:
        sys.stderr.write(res.stdout + "\n" + res.stderr + "\n")
        raise RuntimeError("javac failed")
    return tmp, tmp


def run_jvm_verify(jar_path: Path, helper_dir: Path) -> str:
    mc_cp = find_mc_verify_cp()
    res = subprocess.run(
        ["java", "-Xverify:all", "-cp", str(helper_dir), "VerifyJvmLoad", str(jar_path), mc_cp, *TARGET_CLASSES],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        sys.stderr.write("JVM VERIFY FAILED:\n" + res.stdout + "\n" + res.stderr + "\n")
        raise RuntimeError("java -Xverify:all failed")
    return res.stdout.strip()


def process_jar(jar_path: Path, check_only: bool, helper_dir: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        missing = [c for c in TARGET_CLASSES if c not in names]
        if missing:
            sys.stderr.write(f"MISSING_CLASSES: {missing}\n")
            return "ERROR2"

        statuses = []
        new_bytes: dict[str, bytes] = {}
        cp = f"{helper_dir}{os.pathsep}{asm_cp}"
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            for idx, cls in enumerate(TARGET_CLASSES):
                in_f = tdir / f"in_{idx}.class"
                out_f = tdir / f"out_{idx}.class"
                in_f.write_bytes(z.read(cls))
                if check_only:
                    res = subprocess.run(
                        ["java", "-cp", cp, "PatchCataclysmMobAi", "check", str(in_f)],
                        capture_output=True, text=True,
                    )
                    if res.returncode == 1 and "UNPATCHED" in res.stdout:
                        statuses.append((cls, "UNPATCHED"))
                    elif res.returncode == 0 and "PATCHED" in res.stdout:
                        statuses.append((cls, "PATCHED"))
                    else:
                        sys.stderr.write(f"CHECK_FAIL {cls}: rc={res.returncode} out={res.stdout} err={res.stderr}\n")
                        return "ERROR2"
                else:
                    res = subprocess.run(
                        ["java", "-cp", cp, "PatchCataclysmMobAi", "patch", str(in_f), str(out_f)],
                        capture_output=True, text=True,
                    )
                    if res.returncode != 0:
                        sys.stderr.write(f"PATCH_FAIL {cls}: rc={res.returncode} out={res.stdout} err={res.stderr}\n")
                        return "ERROR2"
                    st = res.stdout.strip()
                    statuses.append((cls, st))
                    if st == "PATCHED":
                        new_bytes[cls] = out_f.read_bytes()

    if check_only:
        unpatched = [c for c, s in statuses if s == "UNPATCHED"]
        return "UNPATCHED" if unpatched else "PATCHED"

    if not new_bytes:
        return "ALREADY_PATCHED"

    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in sorted(zin.infolist(), key=lambda i: i.filename):
            if SIG_ENTRY_RE.match(info.filename):
                continue
            data = new_bytes.get(info.filename)
            if data is None:
                data = zin.read(info.filename)
            zi = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            zout.writestr(zi, data)
    os.replace(tmp_jar, jar_path)
    return "PATCHED"


def self_test(jar_path: Path, helper_dir: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        j1 = tdir / "copy1.jar"
        j2 = tdir / "copy2.jar"
        shutil.copy2(jar_path, j1)
        shutil.copy2(jar_path, j2)

        r1 = process_jar(j1, False, helper_dir, asm_cp)
        h1 = sha256_file(j1)
        c1 = process_jar(j1, True, helper_dir, asm_cp)

        r1_idem = process_jar(j1, False, helper_dir, asm_cp)
        h1_idem = sha256_file(j1)

        r2 = process_jar(j2, False, helper_dir, asm_cp)
        h2 = sha256_file(j2)

        # Negative test: corrupt class check must fail cleanly (rc=2 / ERROR2)
        neg_ok = False
        bad_jar = tdir / "bad.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(bad_jar, "w") as zout:
            for info in zin.infolist():
                if info.filename == TARGET_CLASSES[0]:
                    continue
                zout.writestr(info, zin.read(info.filename))
        neg_res = process_jar(bad_jar, True, helper_dir, asm_cp)
        neg_ok = (neg_res == "ERROR2")

        with zipfile.ZipFile(j1, "r") as z:
            tz = z.testzip()
        bad_jij = check_bad_jij(j1)
        javap_err = run_javap_check(j1)
        jvm_out = run_jvm_verify(j1, helper_dir)

        idem = (h1 == h1_idem and c1 == "PATCHED" and r1_idem == "ALREADY_PATCHED")
        det = (h1 == h2 and r1 == r2)
        print(
            f"r1={r1} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} "
            f"bad_jij={bad_jij} javap_err={javap_err} jvm={jvm_out} sha256={h1}"
        )
        ok = idem and det and neg_ok and tz is None and bad_jij == 0 and javap_err == 0 and "VERIFIED_ALL=" in jvm_out
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if not args.jar.exists():
        sys.stderr.write(f"JAR not found: {args.jar}\n")
        return 2

    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory() as td:
        helper_dir, _ = compile_helpers(Path(td), asm_cp)
        if args.self_test:
            return self_test(args.jar, helper_dir, asm_cp)
        st = process_jar(args.jar, args.check, helper_dir, asm_cp)
        print(st)
        if st == "ERROR2":
            return 2
        if args.check:
            return 0 if st == "PATCHED" else 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
