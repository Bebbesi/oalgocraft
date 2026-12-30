#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + lossless asset optimizer for:
  - AlexsCaves-Suite-26.4.jar
  - AlexsMobs-Suite-26.4.jar
  - naturalist-neoforge-26.4-2.0.7.jar

Implements verified Slice 5 optimizations (MC 26.4 / NeoForge 26.4.0.32-beta):

Asset & dead-code optimizations (zero lossy audio re-encoding):
  1. naturalist.png: bicubic downscale 2910x2910 -> 256x256 RGBA PNG (-33.6 MB VRAM).
  2. AlexsCaves assets/alexscaves/sounds.json: set "stream": true on all large OGGs
     (>=150 KB uncompressed; 15 stereo ambient/mood/addition/SFX clips, -15-25 MB OpenAL RAM).
  3. Lossless SHA-1 OGG deduplication via sounds.json aliasing:
     - AlexsCaves: 138 duplicate groups (138 files, ~1.19 MB).
     - naturalist: 21 duplicate groups (33 files, ~0.23 MB).
     Only removes duplicates with zero direct .class / non-sounds.json references.
  4. Dead codec strip in AlexsCaves-Suite: removes unused org/jcodec/** and
     net/sourceforge/jaad/** (0 external refs across pack; only referenced by unused
     citadel/client/video/Video.class). Preserves the 5 minimal JAAD classes
     (AACException, BitStream, IBitStream, AACDecoderConfig, PCE) so
     patch_swarm_w4_mod13_alexscaves_26_4.py --check remains green.
  5. Removes unreferenced oversized mod icons (9.49 MB potential VRAM):
     citadel.png (AC), META-INF/alexsmobs_icon.png & assets/codxlib/icon.png (AM).

Bytecode optimizations (ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit
F_NEW frames; zero COMPUTE_FRAMES; verified with CheckClassAdapter + BasicVerifier):
  AlexsCaves-Suite-26.4.jar (+ OalgoOptAC.class common, OalgoOptACClient.class client):
    - CameraMixin.ac_onSyncedDataUpdated: tick-cache 128^3 Mob screen-shake scan (4-tick
      window) and compute distanceTo once per winner (95-99% fewer per-frame scans).
    - MultiNoiseBiomeSourceMixin.ac_resolveCaveBiome + BiomeGenerationConfig.reloadConfig:
      cached snapshot arrays, skip 6D Climate$Sampler.sample() when rarityOffset absent,
      reverse-scan returning first match (identical last-wins semantics).
    - NaturalSpawnerMixin: hoist getHeight out of 5-iter loop; air-first + quart-Y biome
      cache in getCaveCreatureSpawnPos.
    - ACBiomeRarity: ThreadLocal<VoronoiGenerator> + cached spacing/width config (fixes
      async multi-thread setSeed race).
    - Citadel Pathfinding & CitadelThreadFactory: volatile + synchronized getExecutor(),
      Thread.NORM_PRIORITY - 1 (4 vs 10), AtomicInteger thread id.
    - BiomeAmbientSoundsHandlerMixin.ac_tick: move isAlive() fast-return to HEAD.
    - RelicheirusPushTreesGoal: iterative ArrayDeque + HashSet O(1) gatherAttachedBlocks,
      single getBlockState per step in getBottomOfTree / isValidTarget.
    - CaveBiomeMapWorldWorker: defer/cache Mth.outFromOrigin inside isQuartInRareBiome;
      send UpdateCaveBiomeMapTagMessage only to owning ServerPlayer (not sendMSGToAll).
    - MobTargetItemGoal & NotorScanGoal: stagger (gameTime + id) % 20, direct AABB math,
      reorder width > 2.0 && onGround() before hasLineOfSight, track bestDistSqr.
    - MagnetUtil.isEntityOnMovingMetal: early return false when !hasActiveMovingBlocks().
    - FillBiomeAboveFeature & AbstractCaveGenerationStructurePiece: drop redundant
      Field.setAccessible(true) inside section loop.

  AlexsMobs-Suite-26.4.jar (+ OalgoOptAM.class common, OalgoOptAMClient.class client):
    - SmartClimbPathNavigator: remove duplicate GroundPathNavigation.tick() call; inline
      horizontal dx*dx + dz*dz check in doStuckDetection (no Vec3 alloc).
    - Shaded Citadel Pathfinding & CitadelThreadFactory: volatile + synchronized
      getExecutor(), Thread.NORM_PRIORITY - 1 (4 vs 10), AtomicInteger thread id.
    - ChunkCache.<init>: single chunkMap lookup + reused MutableBlockPos; set empty=false.
    - CreatureAITargetItems: stagger (gameTime + id) % 20, direct AABB math, reorder
      width > 2.0 && onGround() before hasLineOfSight.
    - ClientEvents.onFogColor & onGetStarBrightness: add player == null guard.
    - EntityOutlineColorMixin & ClientLevelMixin: fast-guard before allocating
      EventGetOutlineColor / EventGetStarBrightness.

  naturalist-neoforge-26.4-2.0.7.jar:
    - MobMixin: 1-byte cached naturalist$isNaturalistCached field; direct
      this.getType() != EntityTypes.FROG compare in naturalist$onDoHurtTarget.
    - FireflyGlowLayer: lazy ThreadLocal<PoseStack> (zero PoseStack allocs/frame).
    - AntHillFeature.buildHill: setBlock flag 3 -> 2 (avoid worldgen neighbor cascades).

Usage:
  py -3.14 port/tools/patch_opt_alex_naturalist_26_4.py --check --mods <dir>
  py -3.14 port/tools/patch_opt_alex_naturalist_26_4.py --apply --mods <dir>
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from collections import defaultdict
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, is_signature_entry, sha256_file

DEFAULT_MODS_DIR = Path("mods")
AC_JAR = "AlexsCaves-Suite-26.4.jar"
AM_JAR = "AlexsMobs-Suite-26.4.jar"
NAT_JAR = "naturalist-neoforge-26.4-2.0.7.jar"
FIXED_TIME = (2026, 1, 1, 0, 0, 0)
STREAM_SIZE_THRESHOLD = 150_000
MAX_ICON_DIM = 256

# Keep minimal JAAD closure required by patch_swarm_w4_mod13_alexscaves_26_4.py --check.
KEEP_JAAD_CLASSES = frozenset({
    "net/sourceforge/jaad/aac/AACException.class",
    "net/sourceforge/jaad/aac/syntax/BitStream.class",
    "net/sourceforge/jaad/aac/syntax/IBitStream.class",
    "net/sourceforge/jaad/aac/AACDecoderConfig.class",
    "net/sourceforge/jaad/aac/syntax/PCE.class",
})

UNREF_ICONS = {
    AC_JAR: ("citadel.png",),
    AM_JAR: ("META-INF/alexsmobs_icon.png", "assets/codxlib/icon.png"),
}

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchOptAlexNat {
    static final int ASM_VER = Opcodes.ASM9;
    static final int CLASS_VER = Opcodes.V21;

    static final String AC = "com/github/alexmodguy/alexscaves";
    static final String AC_FAST = AC + "/OalgoOptAC";
    static final String AC_FAST_CL = AC + "/OalgoOptACClient";
    static final String AM = "com/github/alexthe666/alexsmobs";
    static final String AM_FAST = AM + "/OalgoOptAM";
    static final String AM_FAST_CL = AM + "/OalgoOptAMClient";

    static final String OBJ = "java/lang/Object";
    static final String STR = "java/lang/String";
    static final String MAP = "java/util/Map";
    static final String LIST = "java/util/List";
    static final String SET = "java/util/Set";
    static final String ITER = "java/util/Iterator";
    static final String COLL = "java/util/Collection";
    static final String ARRAY_LIST = "java/util/ArrayList";
    static final String HASH_SET = "java/util/HashSet";
    static final String ARRAY_DEQUE = "java/util/ArrayDeque";
    static final String THREAD_LOCAL = "java/lang/ThreadLocal";
    static final String ATOMIC_INT = "java/util/concurrent/atomic/AtomicInteger";
    static final String PRED = "java/util/function/Predicate";

    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    static final String MOB = "net/minecraft/world/entity/Mob";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String ITEM_ENTITY = "net/minecraft/world/entity/item/ItemEntity";
    static final String ENEMY = "net/minecraft/world/entity/monster/Enemy";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String LEVEL_READER = "net/minecraft/world/level/LevelReader";
    static final String LEVEL_ACCESSOR = "net/minecraft/world/level/LevelAccessor";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String SERVER_LEVEL_ACC = "net/minecraft/world/level/ServerLevelAccessor";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String MUT_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String VEC3I = "net/minecraft/core/Vec3i";
    static final String DIR = "net/minecraft/core/Direction";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    static final String LEVEL_CHUNK = "net/minecraft/world/level/chunk/LevelChunk";
    static final String SERVER_CHUNK_CACHE = "net/minecraft/server/level/ServerChunkCache";
    static final String CHUNK_MAP = "net/minecraft/server/level/ChunkMap";
    static final String CHUNK_HOLDER = "net/minecraft/server/level/ChunkHolder";
    static final String CHUNK_RESULT = "net/minecraft/server/level/ChunkResult";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String RES_KEY = "net/minecraft/resources/ResourceKey";
    static final String BIOME = "net/minecraft/world/level/biome/Biome";
    static final String RAND = "net/minecraft/util/RandomSource";
    static final String HM_TYPES = "net/minecraft/world/level/levelgen/Heightmap$Types";
    static final String ENV_ATTR_MAP = "net/minecraft/world/attribute/EnvironmentAttributeMap";
    static final String ENV_ATTR_ENTRY = "net/minecraft/world/attribute/EnvironmentAttributeMap$Entry";
    static final String ENV_ATTR = "net/minecraft/world/attribute/EnvironmentAttribute";
    static final String ENV_ATTRS = "net/minecraft/world/attribute/EnvironmentAttributes";
    static final String MOB_SPAWN_SETTINGS = "net/minecraft/world/level/biome/MobSpawnSettings";
    static final String WEIGHTED_LIST = "net/minecraft/util/random/WeightedList";
    static final String UTIL = "net/minecraft/util/Util";
    static final String MTH = "net/minecraft/util/Mth";
    static final String INT_STREAM = "java/util/stream/IntStream";
    static final String ENTITY_TYPE = "net/minecraft/world/entity/EntityType";
    static final String ENTITY_TYPES = "net/minecraft/world/entity/EntityTypes";
    static final String SIMPLEX = "net/minecraft/world/level/levelgen/synth/SimplexNoise";
    static final String SAMPLER = "net/minecraft/world/level/biome/Climate$Sampler";
    static final String TARGET_PT = "net/minecraft/world/level/biome/Climate$TargetPoint";
    static final String CLIMATE = "net/minecraft/world/level/biome/Climate";
    static final String MC = "net/minecraft/client/Minecraft";
    static final String LOCAL_PLAYER = "net/minecraft/client/player/LocalPlayer";
    static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    static final String PAYLOAD = "net/minecraft/network/protocol/common/custom/CustomPacketPayload";
    static final String PACKET_DIST = "net/neoforged/neoforge/network/PacketDistributor";
    static final String TAG_KEY = "net/minecraft/tags/TagKey";

    static final String BIOME_GEN_CFG = AC + "/server/config/BiomeGenerationConfig";
    static final String BIOME_COND = AC + "/server/config/BiomeGenerationNoiseCondition";
    static final String BIOME_SRC_ACC = AC + "/server/level/biome/BiomeSourceAccessor";
    static final String AC_RARITY = AC + "/server/level/biome/ACBiomeRarity";
    static final String VORONOI = AC + "/server/misc/VoronoiGenerator";
    static final String VORONOI_INFO = AC + "/server/misc/VoronoiGenerator$VoronoiInfo";
    static final String AC_ENT_REG = AC + "/server/entity/ACEntityRegistry";
    static final String AC_TAG_REG = AC + "/server/misc/ACTagRegistry";
    static final String AC_OPT7 = AC + "/OalgoOpt7Fast";
    static final String SHAKES = AC + "/server/entity/util/ShakesScreen";
    static final String NOTOR = AC + "/server/entity/living/NotorEntity";
    static final String RELI_GOAL = AC + "/server/entity/ai/RelicheirusPushTreesGoal";
    static final String AC_MOB_TARGET_ITEM = AC + "/server/entity/ai/MobTargetItemGoal";
    static final String AC_NOTOR_SCAN = AC + "/server/entity/ai/NotorScanGoal";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return f;
        }
        return null;
    }

    static boolean callsMethod(MethodNode m, String owner, String name) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(owner) && mi.name.equals(name)) return true;
        }
        return false;
    }

    static ClassNode readClass(byte[] data) {
        ClassNode cn = new ClassNode(ASM_VER);
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        // Compute maxs ONLY (never COMPUTE_FRAMES).
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        // Structural check via CheckClassAdapter
        new ClassReader(out).accept(new CheckClassAdapter(new ClassVisitor(ASM_VER) {}, false), ClassReader.EXPAND_FRAMES);
        // BasicVerifier check on every method
        ClassNode chk = readClass(out);
        for (MethodNode m : chk.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
                a.analyze(chk.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + chk.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static void setBody(MethodNode m, InsnList body) {
        m.instructions.clear();
        if (m.tryCatchBlocks != null) m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        if (m.visibleLocalVariableAnnotations != null) m.visibleLocalVariableAnnotations.clear();
        if (m.invisibleLocalVariableAnnotations != null) m.invisibleLocalVariableAnnotations.clear();
        m.instructions.add(body);
    }

    static void pruneStaleLocals(MethodNode m) {
        if (m.localVariables == null || m.localVariables.isEmpty()) return;
        Set<LabelNode> live = Collections.newSetFromMap(new IdentityHashMap<>());
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode ln) live.add(ln);
        }
        m.localVariables.removeIf(lv -> !live.contains(lv.start) || !live.contains(lv.end));
    }

    static boolean sameBytes(Path p, byte[] data) throws IOException {
        return Files.isRegularFile(p) && Arrays.equals(Files.readAllBytes(p), data);
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static boolean isConstInt(AbstractInsnNode n, int val) {
        if (val == -1) return n.getOpcode() == Opcodes.ICONST_M1;
        if (val == 0) return n.getOpcode() == Opcodes.ICONST_0;
        if (val == 1) return n.getOpcode() == Opcodes.ICONST_1;
        if (val == 2) return n.getOpcode() == Opcodes.ICONST_2;
        if (val == 3) return n.getOpcode() == Opcodes.ICONST_3;
        if (val == 4) return n.getOpcode() == Opcodes.ICONST_4;
        if (val == 5) return n.getOpcode() == Opcodes.ICONST_5;
        if (n instanceof IntInsnNode ii && (ii.getOpcode() == Opcodes.BIPUSH || ii.getOpcode() == Opcodes.SIPUSH)) {
            return ii.operand == val;
        }
        return n instanceof LdcInsnNode li && li.cst instanceof Integer iv && iv == val;
    }

    static boolean isConstLong(AbstractInsnNode n, long val) {
        if (val == 0L) return n.getOpcode() == Opcodes.LCONST_0;
        if (val == 1L) return n.getOpcode() == Opcodes.LCONST_1;
        return n instanceof LdcInsnNode li && li.cst instanceof Long lv && lv == val;
    }

    static boolean patchGameTimeThrottle(MethodNode m, String goalOwner, boolean[] changed) {
        // Replaces: `aload_0; getfield mob/notor; invokevirtual level; invokevirtual getGameTime; ldc2_w 10L; lrem`
        // With:     `aload_0; getfield mob/notor; invokevirtual level; invokevirtual getGameTime;
        //            aload_0; getfield mob/notor; invokevirtual getId; i2l; ladd; ldc2_w 20L; lrem`
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(LEVEL) && mi.name.equals("getGameTime")
                && mi.desc.equals("()J")) {
                AbstractInsnNode c10 = n.getNext();
                AbstractInsnNode lrem = c10 != null ? c10.getNext() : null;
                if (c10 != null && lrem != null && isConstLong(c10, 10L) && lrem.getOpcode() == Opcodes.LREM) {
                    // Find preceding getfield for mob/notor
                    FieldInsnNode gf = null;
                    for (AbstractInsnNode b = n.getPrevious(); b != null; b = b.getPrevious()) {
                        if (b instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.owner.equals(goalOwner)
                            && (fi.name.equals("mob") || fi.name.equals("notor"))) {
                            gf = fi;
                            break;
                        }
                    }
                    if (gf == null) continue;
                    InsnList add = new InsnList();
                    add.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    add.add(new FieldInsnNode(Opcodes.GETFIELD, gf.owner, gf.name, gf.desc));
                    add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gf.desc.substring(1, gf.desc.length() - 1), "getId", "()I", false));
                    add.add(new InsnNode(Opcodes.I2L));
                    add.add(new InsnNode(Opcodes.LADD));
                    m.instructions.insert(n, add);
                    m.instructions.set(c10, new LdcInsnNode(20L));
                    changed[0] = true;
                    return true;
                }
                if (c10 != null && c10.getOpcode() == Opcodes.ALOAD) {
                    return true; // already patched
                }
            }
        }
        return false;
    }

    static boolean patchTargetItemTickOrder(MethodNode m, boolean[] changed) {
        // Reorders: `if (targetEntity != null && mob.hasLineOfSight(targetEntity) && mob.getBbWidth() > 2.0 && mob.onGround())`
        // To:       `if (targetEntity != null && mob.getBbWidth() > 2.0 && mob.onGround() && mob.hasLineOfSight(targetEntity))`
        // Find invokevirtual Mob.hasLineOfSight immediately before `if (width > 2.0)`
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(MOB) && mi.name.equals("hasLineOfSight")) {
                AbstractInsnNode prev1 = n.getPrevious(); // getfield targetEntity
                AbstractInsnNode prev2 = prev1 != null ? prev1.getPrevious() : null; // aload 0
                AbstractInsnNode prev3 = prev2 != null ? prev2.getPrevious() : null; // getfield mob
                AbstractInsnNode prev4 = prev3 != null ? prev3.getPrevious() : null; // aload 0
                AbstractInsnNode ifeqLos = n.getNext();
                if (prev4 == null || ifeqLos == null || ifeqLos.getOpcode() != Opcodes.IFEQ) continue;
                LabelNode skipLbl = ((JumpInsnNode) ifeqLos).label;
                // Confirm next block checks getBbWidth() > 2.0 and onGround()
                AbstractInsnNode cur = ifeqLos.getNext();
                MethodInsnNode wCall = null;
                JumpInsnNode wJump = null;
                MethodInsnNode gCall = null;
                JumpInsnNode gJump = null;
                for (int k = 0; k < 20 && cur != null; k++, cur = cur.getNext()) {
                    if (cur instanceof MethodInsnNode cm && cm.name.equals("getBbWidth")) wCall = cm;
                    else if (wCall != null && wJump == null && cur instanceof JumpInsnNode j && j.label == skipLbl) wJump = j;
                    else if (wJump != null && cur instanceof MethodInsnNode cm && cm.name.equals("onGround")) gCall = cm;
                    else if (gCall != null && gJump == null && cur instanceof JumpInsnNode j && j.label == skipLbl) { gJump = j; break; }
                }
                if (wCall == null || wJump == null || gCall == null || gJump == null) continue;
                // Already reordered? (check if hasLineOfSight is after onGround — here it's before wCall)
                // Collect LOS insns [prev4 .. ifeqLos] and move them right after gJump.
                List<AbstractInsnNode> losNodes = new ArrayList<>();
                for (AbstractInsnNode x = prev4; x != ifeqLos.getNext(); x = x.getNext()) losNodes.add(x);
                for (AbstractInsnNode x : losNodes) m.instructions.remove(x);
                AbstractInsnNode anchor = gJump;
                for (AbstractInsnNode x : losNodes) {
                    m.instructions.insert(anchor, x);
                    anchor = x;
                }
                changed[0] = true;
                return true;
            }
        }
        return false;
    }

    static void patchDirectAABB(MethodNode m, String goalOwner, boolean[] changed) {
        if (callsMethod(m, AC_FAST, "targetArea") || callsMethod(m, AM_FAST, "targetArea")) return;
        String helper = goalOwner.startsWith(AC) ? AC_FAST : AM_FAST;
        InsnList body = new InsnList();
        body.add(new VarInsnNode(Opcodes.ALOAD, 0));
        body.add(new FieldInsnNode(Opcodes.GETFIELD, goalOwner, "mob", "L" + MOB + ";"));
        body.add(new VarInsnNode(Opcodes.ALOAD, 0));
        body.add(new FieldInsnNode(Opcodes.GETFIELD, goalOwner, "radius", "F"));
        body.add(new MethodInsnNode(Opcodes.INVOKESTATIC, helper, "targetArea", "(L" + MOB + ";F)L" + AABB + ";", false));
        body.add(new InsnNode(Opcodes.ARETURN));
        setBody(m, body);
        changed[0] = true;
    }

    static void patchCitadelPathfinding(ClassNode cn, boolean[] changed) {
        FieldNode f = findField(cn, "executor");
        if (f != null && (f.access & Opcodes.ACC_VOLATILE) == 0) {
            f.access |= Opcodes.ACC_VOLATILE;
            changed[0] = true;
        }
        MethodNode m = findMethod(cn, "getExecutor", "()Ljava/util/concurrent/ThreadPoolExecutor;");
        if (m != null && (m.access & Opcodes.ACC_SYNCHRONIZED) == 0) {
            m.access |= Opcodes.ACC_SYNCHRONIZED;
            changed[0] = true;
        }
    }

    static void patchCitadelThreadFactory(ClassNode cn, String helperCls, boolean[] changed) {
        MethodNode m = findMethod(cn, "newThread", "(Ljava/lang/Runnable;)Ljava/lang/Thread;");
        if (m == null) throw new IllegalStateException("Missing newThread in " + cn.name);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Thread") && mi.name.equals("setPriority")) {
                AbstractInsnNode p = n.getPrevious();
                if (p != null && isConstInt(p, 10)) {
                    m.instructions.set(p, new InsnNode(Opcodes.ICONST_4));
                    changed[0] = true;
                }
            }
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.owner.equals(cn.name) && fi.name.equals("id")) {
                AbstractInsnNode n1 = fi.getNext();
                AbstractInsnNode n2 = n1 != null ? n1.getNext() : null;
                AbstractInsnNode n3 = n2 != null ? n2.getNext() : null;
                AbstractInsnNode n4 = n3 != null ? n3.getNext() : null;
                if (n1 != null && n1.getOpcode() == Opcodes.DUP
                    && n2 != null && n2.getOpcode() == Opcodes.ICONST_1
                    && n3 != null && n3.getOpcode() == Opcodes.IADD
                    && n4 instanceof FieldInsnNode put && put.getOpcode() == Opcodes.PUTSTATIC && put.owner.equals(cn.name) && put.name.equals("id")) {
                    MethodInsnNode rep = new MethodInsnNode(Opcodes.INVOKESTATIC, helperCls, "nextCitadelThreadId", "()I", false);
                    m.instructions.set(fi, rep);
                    m.instructions.remove(n1);
                    m.instructions.remove(n2);
                    m.instructions.remove(n3);
                    m.instructions.remove(n4);
                    n = rep;
                    changed[0] = true;
                }
            }
        }
    }

    static byte[] buildOalgoOptAC() {
        ClassNode cn = new ClassNode(ASM_VER);
        cn.visit(CLASS_VER, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, AC_FAST, null, OBJ, null);

        // Fields
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "THREAD_ID", "L" + ATOMIC_INT + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "TL_VORONOI", "L" + THREAD_LOCAL + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "offsetAmount", "D", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "widthRandomness", "D", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "biomeGen", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "cachedBiomeGen", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "cachedBiomeSize", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "cachedBiomeKeys", "[L" + RES_KEY + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "cachedBiomeConds", "[L" + BIOME_COND + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "cachedBiomeOffsets", "[I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "TL_OUT_ORIGIN", "L" + THREAD_LOCAL + ";", null, null));

        // <init>
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // <clinit>
        {
            MethodNode m = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, ATOMIC_INT));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ATOMIC_INT, "<init>", "(I)V", false));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "THREAD_ID", "L" + ATOMIC_INT + ";"));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, THREAD_LOCAL));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, THREAD_LOCAL, "<init>", "()V", false));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "TL_VORONOI", "L" + THREAD_LOCAL + ";"));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, THREAD_LOCAL));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, THREAD_LOCAL, "<init>", "()V", false));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "TL_OUT_ORIGIN", "L" + THREAD_LOCAL + ";"));
            m.instructions.add(new LdcInsnNode(0.25D));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "offsetAmount", "D"));
            m.instructions.add(new LdcInsnNode(0.5D));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "widthRandomness", "D"));
            m.instructions.add(new InsnNode(Opcodes.ICONST_M1));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "cachedBiomeGen", "I"));
            m.instructions.add(new InsnNode(Opcodes.ICONST_M1));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "cachedBiomeSize", "I"));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // nextCitadelThreadId()I
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "nextCitadelThreadId", "()I", null, null);
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "THREAD_ID", "L" + ATOMIC_INT + ";"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "getAndIncrement", "()I", false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // syncRarityConfig(DD)V
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "syncRarityConfig", "(DD)V", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "offsetAmount", "D"));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "widthRandomness", "D"));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // invalidateBiomeConfig()V
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "invalidateBiomeConfig", "()V", null, null);
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "biomeGen", "I"));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new InsnNode(Opcodes.IADD));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "biomeGen", "I"));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // computeRareBiomeInfoForQuad(long seed, int qx, int qz, double biomeSize, double sep, SimplexNoise nx, SimplexNoise nz) -> VoronoiInfo
        // Locals: 0-1=seed(J), 2=qx, 3=qz, 4-5=biomeSize(D), 6-7=sep(D), 8=nx, 9=nz, 10=vg, 11-12=dx(D), 13-14=dz(D), 15-16=wr(D), 17=info
        {
            String desc = "(JIIDDL" + SIMPLEX + ";L" + SIMPLEX + ";)L" + VORONOI_INFO + ";";
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "computeRareBiomeInfoForQuad", desc, null, null);
            LabelNode lHave = new LabelNode();
            LabelNode lNull = new LabelNode();
            InsnList il = m.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "TL_VORONOI", "L" + THREAD_LOCAL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, VORONOI));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
            il.add(new TypeInsnNode(Opcodes.NEW, VORONOI));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode(42L));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VORONOI, "<init>", "(J)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "TL_VORONOI", "L" + THREAD_LOCAL + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "set", "(Ljava/lang/Object;)V", false));
            il.add(lHave);
            il.add(fNew(new Object[]{Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, SIMPLEX, SIMPLEX, VORONOI}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "offsetAmount", "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VORONOI, "setOffsetAmount", "(D)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.LLOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VORONOI, "setSeed", "(J)V", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new InsnNode(Opcodes.DDIV));
            il.add(new VarInsnNode(Opcodes.DSTORE, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new InsnNode(Opcodes.DDIV));
            il.add(new VarInsnNode(Opcodes.DSTORE, 13));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "widthRandomness", "D"));
            il.add(new VarInsnNode(Opcodes.DSTORE, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.DLOAD, 11));
            il.add(new VarInsnNode(Opcodes.DLOAD, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.DLOAD, 11));
            il.add(new VarInsnNode(Opcodes.DLOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SIMPLEX, "get", "(DD)F", false));
            il.add(new InsnNode(Opcodes.F2D));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DLOAD, 13));
            il.add(new VarInsnNode(Opcodes.DLOAD, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.DLOAD, 11));
            il.add(new VarInsnNode(Opcodes.DLOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SIMPLEX, "get", "(DD)F", false));
            il.add(new InsnNode(Opcodes.F2D));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VORONOI, "get2", "(DD)L" + VORONOI_INFO + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 17));
            il.add(new VarInsnNode(Opcodes.ALOAD, 17));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VORONOI_INFO, "distance", "()D", false));
            il.add(new VarInsnNode(Opcodes.DLOAD, 4));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new InsnNode(Opcodes.DDIV));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFGE, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 17));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNull);
            il.add(fNew(new Object[]{Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, SIMPLEX, SIMPLEX, VORONOI, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, VORONOI_INFO}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // rebuildBiomeCache()V
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED, "rebuildBiomeCache", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            // 0=map, 1=n, 2=keys, 3=conds, 4=offsets, 5=it, 6=idx, 7=entry
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BIOME_GEN_CFG, "BIOMES", "Ljava/util/LinkedHashMap;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashMap", "size", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, RES_KEY));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, BIOME_COND));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashMap", "entrySet", "()Ljava/util/Set;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(lLoop);
            il.add(fNew(new Object[]{"java/util/LinkedHashMap", Opcodes.INTEGER, "[L" + RES_KEY + ";", "[L" + BIOME_COND + ";", "[I", ITER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RES_KEY));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BIOME_COND));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BIOME_COND, "getRarityOffset", "()I", false));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fNew(new Object[]{"java/util/LinkedHashMap", Opcodes.INTEGER, "[L" + RES_KEY + ";", "[L" + BIOME_COND + ";", "[I", ITER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "cachedBiomeKeys", "[L" + RES_KEY + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "cachedBiomeConds", "[L" + BIOME_COND + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "cachedBiomeOffsets", "[I"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "cachedBiomeSize", "I"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "biomeGen", "I"));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST, "cachedBiomeGen", "I"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // resolveCaveBiome(long seed, ResourceKey dim, Map keyMap, int x, int y, int z, Climate$Sampler sampler) -> Holder
        // Locals: 0-1=seed, 2=dim, 3=keyMap, 4=x, 5=y, 6=z, 7=sampler, 8=info, 9=offId,
        //         10=keys, 11=conds, 12=offsets, 13=i, 14=sampled, 15=depth
        {
            String desc = "(JL" + RES_KEY + ";L" + MAP + ";IIIL" + SAMPLER + ";)L" + HOLDER + ";";
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "resolveCaveBiome", desc, null, null);
            InsnList il = m.instructions;
            LabelNode lHaveInfo = new LabelNode();
            LabelNode lCacheOk = new LabelNode();
            LabelNode lScan = new LabelNode();
            LabelNode lHaveDepth = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lRetNull = new LabelNode();

            il.add(new VarInsnNode(Opcodes.LLOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_RARITY, "getRareBiomeInfoForQuad", "(JII)L" + VORONOI_INFO + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveInfo));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lHaveInfo);
            il.add(fNew(new Object[]{Opcodes.LONG, RES_KEY, MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, SAMPLER, VORONOI_INFO}, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "cachedBiomeGen", "I"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "biomeGen", "I"));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lRetNull));
            // wait: if invalid, rebuild instead of returning null! Redirect below.
            AbstractInsnNode fixJmp = il.getLast();
            LabelNode lRebuild = new LabelNode();
            ((JumpInsnNode) fixJmp).label = lRebuild;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "cachedBiomeSize", "I"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BIOME_GEN_CFG, "BIOMES", "Ljava/util/LinkedHashMap;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashMap", "size", "()I", false));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lRebuild));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "cachedBiomeOffsets", "[I"));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCacheOk));

            il.add(lRebuild);
            il.add(fNew(new Object[]{Opcodes.LONG, RES_KEY, MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, SAMPLER, VORONOI_INFO}, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_FAST, "rebuildBiomeCache", "()V", false));

            il.add(lCacheOk);
            il.add(fNew(new Object[]{Opcodes.LONG, RES_KEY, MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, SAMPLER, VORONOI_INFO}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_RARITY, "getRareBiomeOffsetId", "(L" + VORONOI_INFO + ";)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "cachedBiomeKeys", "[L" + RES_KEY + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "cachedBiomeConds", "[L" + BIOME_COND + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "cachedBiomeOffsets", "[I"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            // Reverse iterate so first match == original last-wins semantics; defer sampler.sample() until offset matches!
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 13));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 14));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new VarInsnNode(Opcodes.FSTORE, 15));

            il.add(lScan);
            il.add(fNew(new Object[]{Opcodes.LONG, RES_KEY, MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, SAMPLER, VORONOI_INFO,
                    Opcodes.INTEGER, "[L" + RES_KEY + ";", "[L" + BIOME_COND + ";", "[I", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new JumpInsnNode(Opcodes.IFLT, lRetNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNext));
            // Lazy 6D noise sample
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new JumpInsnNode(Opcodes.IFNE, lHaveDepth));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SAMPLER, "sample", "(III)L" + TARGET_PT + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TARGET_PT, "depth", "()J", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIMATE, "unquantizeCoord", "(J)F", false));
            il.add(new VarInsnNode(Opcodes.FSTORE, 15));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 14));
            il.add(lHaveDepth);
            il.add(fNew(new Object[]{Opcodes.LONG, RES_KEY, MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, SAMPLER, VORONOI_INFO,
                    Opcodes.INTEGER, "[L" + RES_KEY + ";", "[L" + BIOME_COND + ";", "[I", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.FLOAD, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BIOME_COND, "test", "(IIIFL" + SAMPLER + ";L" + RES_KEY + ";L" + VORONOI_INFO + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNext);
            il.add(fNew(new Object[]{Opcodes.LONG, RES_KEY, MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, SAMPLER, VORONOI_INFO,
                    Opcodes.INTEGER, "[L" + RES_KEY + ";", "[L" + BIOME_COND + ";", "[I", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT}, new Object[]{}));
            il.add(new IincInsnNode(13, -1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lScan));
            il.add(lRetNull);
            il.add(fNew(new Object[]{Opcodes.LONG, RES_KEY, MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, SAMPLER, VORONOI_INFO,
                    Opcodes.INTEGER, "[L" + RES_KEY + ";", "[L" + BIOME_COND + ";", "[I", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // getCaveCreaturesBiome(ServerLevelAccessor, ChunkPos, RandomSource) -> Holder
        // Hoists getHeight() outside the 5-iter loop!
        {
            String desc = "(L" + SERVER_LEVEL_ACC + ";L" + CHUNK_POS + ";L" + RAND + ";)L" + HOLDER + ";";
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getCaveCreaturesBiome", desc, null, null);
            InsnList il = m.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            LabelNode lRet = new LabelNode();
            // 0=level, 1=chunkPos, 2=rand, 3=list, 4=mpos, 5=minY, 6=heightSpan, 7=i, 8=y, 9=holder, 10=entry
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "getMiddleBlockX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // temp midX
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "getMiddleBlockZ", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6)); // temp midZ
            il.add(new TypeInsnNode(Opcodes.NEW, MUT_POS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUT_POS, "<init>", "(III)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, HM_TYPES, "MOTION_BLOCKING_NO_LEAVES", "L" + HM_TYPES + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SERVER_LEVEL_ACC, "getHeight", "(L" + HM_TYPES + ";II)I", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SERVER_LEVEL_ACC, "getMinY", "()I", true));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // minY
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6)); // heightSpan
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(lLoop);
            il.add(fNew(new Object[]{SERVER_LEVEL_ACC, CHUNK_POS, RAND, ARRAY_LIST, MUT_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new InsnNode(Opcodes.ICONST_5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.I2F));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextFloat", "()F", true));
            il.add(new InsnNode(Opcodes.FMUL));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "round", "(F)I", false));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "setY", "(I)L" + MUT_POS + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SERVER_LEVEL_ACC, "getBiome", "(L" + BLOCK_POS + ";)L" + HOLDER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BIOME));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BIOME, "getAttributes", "()L" + ENV_ATTR_MAP + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ENV_ATTRS, "NATURAL_MOB_SPAWNS", "L" + ENV_ATTR + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENV_ATTR_MAP, "get", "(L" + ENV_ATTR + ";)L" + ENV_ATTR_ENTRY + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, MOB_SPAWN_SETTINGS, "EMPTY", "L" + MOB_SPAWN_SETTINGS + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENV_ATTR_ENTRY, "applyModifier", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, MOB_SPAWN_SETTINGS));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_ENT_REG, "CAVE_CREATURE", "Lnet/minecraft/world/entity/MobCategory;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB_SPAWN_SETTINGS, "getMobsToSpawn", "(Lnet/minecraft/world/entity/MobCategory;)L" + WEIGHTED_LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WEIGHTED_LIST, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lNext);
            il.add(fNew(new Object[]{SERVER_LEVEL_ACC, CHUNK_POS, RAND, ARRAY_LIST, MUT_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fNew(new Object[]{SERVER_LEVEL_ACC, CHUNK_POS, RAND, ARRAY_LIST, MUT_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lRet);
            il.add(fNew(new Object[]{SERVER_LEVEL_ACC, CHUNK_POS, RAND, ARRAY_LIST, MUT_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, UTIL, "getRandom", "(L" + LIST + ";L" + RAND + ";)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // getCaveCreatureSpawnPos(ServerLevelAccessor, RandomSource, Holder, EntityType, int x, int z) -> BlockPos
        // Checks isAir() FIRST and caches biome per quart Y (y >> 2) -> 4x fewer getBiome calls!
        {
            String desc = "(L" + SERVER_LEVEL_ACC + ";L" + RAND + ";L" + HOLDER + ";L" + ENTITY_TYPE + ";II)L" + BLOCK_POS + ";";
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getCaveCreatureSpawnPos", desc, null, null);
            InsnList il = m.instructions;
            LabelNode lFindAir = new LabelNode();
            LabelNode lStepDown = new LabelNode();
            LabelNode lCheckBiome = new LabelNode();
            LabelNode lTestSame = new LabelNode();
            LabelNode lFindFloor = new LabelNode();
            LabelNode lDone = new LabelNode();
            // 0=level, 1=rand, 2=biome, 3=type, 4=x, 5=z, 6=minY, 7=maxY, 8=mpos, 9=lastQuartY, 10=lastMatch(I)
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, HM_TYPES, "MOTION_BLOCKING_NO_LEAVES", "L" + HM_TYPES + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SERVER_LEVEL_ACC, "getHeight", "(L" + HM_TYPES + ";II)I", true));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // maxH
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SERVER_LEVEL_ACC, "getMinY", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6)); // minY
            il.add(new TypeInsnNode(Opcodes.NEW, MUT_POS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextInt", "(I)I", true));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUT_POS, "<init>", "(III)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new LdcInsnNode(Integer.MIN_VALUE));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));

            il.add(lFindAir);
            il.add(fNew(new Object[]{SERVER_LEVEL_ACC, RAND, HOLDER, ENTITY_TYPE, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUT_POS, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "getY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lFindFloor));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SERVER_LEVEL_ACC, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isAir", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lStepDown));
            // Check biome only when quart Y changes!
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "getY", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lTestSame));
            il.add(lCheckBiome);
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "getY", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SERVER_LEVEL_ACC, "getBiome", "(L" + BLOCK_POS + ";)L" + HOLDER + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "is", "(L" + HOLDER + ";)Z", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            il.add(lTestSame);
            il.add(fNew(new Object[]{SERVER_LEVEL_ACC, RAND, HOLDER, ENTITY_TYPE, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUT_POS, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFindFloor));
            il.add(lStepDown);
            il.add(fNew(new Object[]{SERVER_LEVEL_ACC, RAND, HOLDER, ENTITY_TYPE, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUT_POS, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DIR, "DOWN", "L" + DIR + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "move", "(L" + DIR + ";)L" + MUT_POS + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lFindAir));

            il.add(lFindFloor);
            il.add(fNew(new Object[]{SERVER_LEVEL_ACC, RAND, HOLDER, ENTITY_TYPE, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUT_POS, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SERVER_LEVEL_ACC, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isAir", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "getY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DIR, "DOWN", "L" + DIR + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "move", "(L" + DIR + ";)L" + MUT_POS + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lFindFloor));

            il.add(lDone);
            il.add(fNew(new Object[]{SERVER_LEVEL_ACC, RAND, HOLDER, ENTITY_TYPE, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MUT_POS, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "above", "()L" + BLOCK_POS + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "immutable", "()L" + BLOCK_POS + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // gatherAttachedBlocks(RelicheirusPushTreesGoal, BlockPos origin, BlockPos start, List out)V — iterative HashSet BFS O(N)
        {
            String desc = "(L" + RELI_GOAL + ";L" + BLOCK_POS + ";L" + BLOCK_POS + ";L" + LIST + ";)V";
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "gatherAttachedBlocks", desc, null, null);
            InsnList il = m.instructions;
            LabelNode lOuter = new LabelNode();
            LabelNode lInner = new LabelNode();
            LabelNode lNextNb = new LabelNode();
            LabelNode lDone = new LabelNode();
            // 0=goal, 1=origin, 2=start, 3=out, 4=visited(HashSet), 5=queue(ArrayDeque), 6=cur, 7=it, 8=nb, 9=imm
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 300));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new TypeInsnNode(Opcodes.NEW, HASH_SET));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASH_SET, "<init>", "(L" + COLL + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_SET, "add", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_DEQUE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_DEQUE, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_DEQUE, "addLast", "(Ljava/lang/Object;)V", false));

            il.add(lOuter);
            il.add(fNew(new Object[]{RELI_GOAL, BLOCK_POS, BLOCK_POS, LIST, HASH_SET, ARRAY_DEQUE}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_DEQUE, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 300));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_DEQUE, "removeFirst", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_POS, "betweenClosed", "(IIIIII)Ljava/lang/Iterable;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            il.add(lInner);
            il.add(fNew(new Object[]{RELI_GOAL, BLOCK_POS, BLOCK_POS, LIST, HASH_SET, ARRAY_DEQUE, BLOCK_POS, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lOuter));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 300));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNextNb));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_SET, "contains", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNextNb));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "distToCenterSqr", "(DDD)D", false));
            il.add(new LdcInsnNode(144.0D));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFGE, lNextNb));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RELI_GOAL, "isTreePart", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNextNb));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "immutable", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_SET, "add", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNextNb));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_DEQUE, "addLast", "(Ljava/lang/Object;)V", false));
            il.add(lNextNb);
            il.add(fNew(new Object[]{RELI_GOAL, BLOCK_POS, BLOCK_POS, LIST, HASH_SET, ARRAY_DEQUE, BLOCK_POS, ITER}, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, lInner));
            il.add(lDone);
            il.add(fNew(new Object[]{RELI_GOAL, BLOCK_POS, BLOCK_POS, LIST}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // getBottomOfTree(LevelReader, BlockPos) -> BlockPos (1 getBlockState per step!)
        {
            String desc = "(L" + LEVEL_READER + ";L" + BLOCK_POS + ";)L" + BLOCK_POS + ";";
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getBottomOfTree", desc, null, null);
            InsnList il = m.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lStep = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_READER, "getMinY", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(lLoop);
            il.add(fNew(new Object[]{LEVEL_READER, BLOCK_POS, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_READER, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isAir", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lStep));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_TAG_REG, "RELICHEIRUS_KNOCKABLE_LEAVES", "L" + TAG_KEY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "is", "(L" + TAG_KEY + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lStep));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_TAG_REG, "RELICHEIRUS_KNOCKABLE_LOGS", "L" + TAG_KEY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "is", "(L" + TAG_KEY + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(lStep);
            il.add(fNew(new Object[]{LEVEL_READER, BLOCK_POS, Opcodes.INTEGER, BLOCK_STATE}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "below", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fNew(new Object[]{LEVEL_READER, BLOCK_POS, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // getOutFromOrigin(int playerY, int minY, int maxY, int range) -> int[]
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getOutFromOrigin", "(IIII)[I", null, null);
            InsnList il = m.instructions;
            LabelNode lMiss = new LabelNode();
            // Cache Object[4] = {int[]{playerY, minY, maxY, range}, int[] arr}
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "TL_OUT_ORIGIN", "L" + THREAD_LOCAL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[Ljava/lang/Object;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[I"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[I"));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lMiss);
            il.add(fNew(new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[Ljava/lang/Object;"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "outFromOrigin", "(IIII)L" + INT_STREAM + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, INT_STREAM, "toArray", "()[I", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, OBJ));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST, "TL_OUT_ORIGIN", "L" + THREAD_LOCAL + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "set", "(Ljava/lang/Object;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // sendCaveMapToPlayer(Player, CustomPacketPayload)V
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "sendCaveMapToPlayer", "(L" + PLAYER + ";L" + PAYLOAD + ";)V", null, null);
            InsnList il = m.instructions;
            LabelNode lEnd = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_PLAYER));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_PLAYER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, PAYLOAD));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PACKET_DIST, "sendToPlayer", "(L" + SERVER_PLAYER + ";L" + PAYLOAD + ";[L" + PAYLOAD + ";)V", false));
            il.add(lEnd);
            il.add(fNew(new Object[]{PLAYER, PAYLOAD}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // targetArea(Mob, float radius) -> AABB (zero Vec3 + single AABB alloc)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "targetArea", "(L" + MOB + ";F)L" + AABB + ";", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "getX", "()D", false));
            il.add(new LdcInsnNode(0.5D));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DSTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "getY", "()D", false));
            il.add(new LdcInsnNode(0.5D));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DSTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "getZ", "()D", false));
            il.add(new LdcInsnNode(0.5D));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DSTORE, 6));
            il.add(new VarInsnNode(Opcodes.FLOAD, 1));
            il.add(new InsnNode(Opcodes.F2D));
            il.add(new VarInsnNode(Opcodes.DSTORE, 8));
            il.add(new TypeInsnNode(Opcodes.NEW, AABB));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.DLOAD, 2));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.DLOAD, 4));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.DLOAD, 2));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DLOAD, 4));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AABB, "<init>", "(DDDDDD)V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // findNotorScanTarget(NotorEntity, List) -> LivingEntity (tracks bestDistSqr)
        {
            String desc = "(L" + NOTOR + ";L" + LIST + ";)L" + LIVING + ";";
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "findNotorScanTarget", desc, null, null);
            InsnList il = m.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lChkPlayer = new LabelNode();
            LabelNode lPick = new LabelNode();
            LabelNode lDone = new LabelNode();
            // 0=notor, 1=list, 2=best, 3-4=bestDistSqr(D), 5=it, 6=cand, 7-8=d(D)
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new LdcInsnNode(Double.MAX_VALUE));
            il.add(new VarInsnNode(Opcodes.DSTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(lLoop);
            il.add(fNew(new Object[]{NOTOR, LIST, LIVING, Opcodes.DOUBLE, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIVING));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, NOTOR));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "distanceToSqr", "(L" + ENTITY + ";)D", false));
            il.add(new VarInsnNode(Opcodes.DSTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lPick));
            il.add(new VarInsnNode(Opcodes.DLOAD, 7));
            il.add(new VarInsnNode(Opcodes.DLOAD, 3));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFGE, lChkPlayer));
            il.add(lPick);
            il.add(fNew(new Object[]{NOTOR, LIST, LIVING, Opcodes.DOUBLE, ITER, LIVING, Opcodes.DOUBLE}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NOTOR, "hasLineOfSight", "(L" + ENTITY + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lChkPlayer));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.DLOAD, 7));
            il.add(new VarInsnNode(Opcodes.DSTORE, 3));
            il.add(new JumpInsnNode(Opcodes.GOTO, lNext));
            il.add(lChkPlayer);
            il.add(fNew(new Object[]{NOTOR, LIST, LIVING, Opcodes.DOUBLE, ITER, LIVING, Opcodes.DOUBLE}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, PLAYER));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, PLAYER));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.DLOAD, 7));
            il.add(new VarInsnNode(Opcodes.DSTORE, 3));
            il.add(lNext);
            il.add(fNew(new Object[]{NOTOR, LIST, LIVING, Opcodes.DOUBLE, ITER}, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fNew(new Object[]{NOTOR, LIST, LIVING, Opcodes.DOUBLE, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        return writeAndVerify(cn);
    }

    static byte[] buildOalgoOptACClient() {
        // Strictly client-only helper so dedicated server never loads ClientLevel.
        ClassNode cn = new ClassNode(ASM_VER);
        cn.visit(CLASS_VER, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, AC_FAST_CL, null, OBJ, null);
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "lastShakeLevel", "L" + OBJ + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "lastShakeTick", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "cachedShake", "F", null, null));

        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        {
            MethodNode m = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            m.instructions.add(new LdcInsnNode(Integer.MIN_VALUE));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST_CL, "lastShakeTick", "I"));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        // isShakesScreen(Mob)Z
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isShakesScreen", "(L" + MOB + ";)Z", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, SHAKES));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        // scanShakeCached(ClientLevel level, Entity cam, float partialTick) -> float
        // Caches 128^3 Mob scan for 4 ticks per (level, cam.tickCount) — cuts 95-99% of per-frame scans!
        {
            String desc = "(L" + CLIENT_LEVEL + ";L" + ENTITY + ";F)F";
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "scanShakeCached", desc, null, null);
            InsnList il = m.instructions;
            LabelNode lScan = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            // 0=level, 1=cam, 2=pt, 3=tick, 4=shake(F), 5-6=closest(D), 7=it, 8=mob, 9=sh, 10-11=d(D)
            LabelNode lHasLvl = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasLvl));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new InsnNode(Opcodes.FRETURN));
            il.add(lHasLvl);
            il.add(fNew(new Object[]{CLIENT_LEVEL, ENTITY, Opcodes.FLOAT}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY, "tickCount", "I"));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST_CL, "lastShakeLevel", "L" + OBJ + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lScan));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST_CL, "lastShakeTick", "I"));
            il.add(new InsnNode(Opcodes.ISUB));
            LabelNode lNeg = new LabelNode();
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new JumpInsnNode(Opcodes.IFLT, lNeg));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lScan));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_FAST_CL, "cachedShake", "F"));
            il.add(new InsnNode(Opcodes.FRETURN));
            il.add(lNeg);
            il.add(fNew(new Object[]{CLIENT_LEVEL, ENTITY, Opcodes.FLOAT, Opcodes.INTEGER}, new Object[]{Opcodes.INTEGER}));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lScan);
            il.add(fNew(new Object[]{CLIENT_LEVEL, ENTITY, Opcodes.FLOAT, Opcodes.INTEGER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new VarInsnNode(Opcodes.FSTORE, 4));
            il.add(new LdcInsnNode(Double.MAX_VALUE));
            il.add(new VarInsnNode(Opcodes.DSTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode(Type.getType("L" + MOB + ";")));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getBoundingBox", "()L" + AABB + ";", false));
            il.add(new LdcInsnNode(64.0D));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(D)L" + AABB + ";", false));
            // Use Predicate via existing lambda or null + instanceof inside loop (zero invokedynamic/bootstrap needed!).
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_LEVEL, "getEntitiesOfClass", "(Ljava/lang/Class;L" + AABB + ";L" + PRED + ";)L" + LIST + ";", false));
            // Wait: ClientLevel.getEntitiesOfClass(cls, aabb, pred) may require non-null predicate; call 2-arg overload!
            AbstractInsnNode lastCall = il.getLast();
            AbstractInsnNode nullArg = lastCall.getPrevious();
            il.remove(nullArg);
            ((MethodInsnNode) lastCall).desc = "(Ljava/lang/Class;L" + AABB + ";)L" + LIST + ";";
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            il.add(lLoop);
            il.add(fNew(new Object[]{CLIENT_LEVEL, ENTITY, Opcodes.FLOAT, Opcodes.INTEGER, Opcodes.FLOAT, Opcodes.DOUBLE, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, MOB));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SHAKES));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SHAKES));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SHAKES, "canFeelShake", "(L" + ENTITY + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "distanceTo", "(L" + ENTITY + ";)F", false));
            il.add(new InsnNode(Opcodes.F2D));
            il.add(new VarInsnNode(Opcodes.DSTORE, 10));
            il.add(new VarInsnNode(Opcodes.DLOAD, 10));
            il.add(new VarInsnNode(Opcodes.DLOAD, 5));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFGE, lNext));
            il.add(new VarInsnNode(Opcodes.DLOAD, 10));
            il.add(new VarInsnNode(Opcodes.DSTORE, 5));
            il.add(new InsnNode(Opcodes.FCONST_1));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SHAKES, "getShakeDistance", "()D", true));
            il.add(new InsnNode(Opcodes.DDIV));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
            il.add(new InsnNode(Opcodes.D2F));
            il.add(new InsnNode(Opcodes.FSUB));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.FLOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SHAKES, "getScreenShakeAmount", "(F)F", true));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
            il.add(new InsnNode(Opcodes.FMUL));
            il.add(new LdcInsnNode(2.0F));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false));
            il.add(new VarInsnNode(Opcodes.FSTORE, 4));
            il.add(lNext);
            il.add(fNew(new Object[]{CLIENT_LEVEL, ENTITY, Opcodes.FLOAT, Opcodes.INTEGER, Opcodes.FLOAT, Opcodes.DOUBLE, ITER}, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fNew(new Object[]{CLIENT_LEVEL, ENTITY, Opcodes.FLOAT, Opcodes.INTEGER, Opcodes.FLOAT, Opcodes.DOUBLE, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST_CL, "lastShakeLevel", "L" + OBJ + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST_CL, "lastShakeTick", "I"));
            il.add(new VarInsnNode(Opcodes.FLOAD, 4));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, AC_FAST_CL, "cachedShake", "F"));
            il.add(new VarInsnNode(Opcodes.FLOAD, 4));
            il.add(new InsnNode(Opcodes.FRETURN));
            cn.methods.add(m);
        }

        return writeAndVerify(cn);
    }

    static byte[] buildOalgoOptAM() {
        ClassNode cn = new ClassNode(ASM_VER);
        cn.visit(CLASS_VER, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, AM_FAST, null, OBJ, null);
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "THREAD_ID", "L" + ATOMIC_INT + ";", null, null));

        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        {
            MethodNode m = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, ATOMIC_INT));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ATOMIC_INT, "<init>", "(I)V", false));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, AM_FAST, "THREAD_ID", "L" + ATOMIC_INT + ";"));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "nextCitadelThreadId", "()I", null, null);
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, AM_FAST, "THREAD_ID", "L" + ATOMIC_INT + ";"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "getAndIncrement", "()I", false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        // targetArea(Mob, float) -> AABB
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "targetArea", "(L" + MOB + ";F)L" + AABB + ";", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "getX", "()D", false));
            il.add(new LdcInsnNode(0.5D));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DSTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "getY", "()D", false));
            il.add(new LdcInsnNode(0.5D));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DSTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "getZ", "()D", false));
            il.add(new LdcInsnNode(0.5D));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DSTORE, 6));
            il.add(new VarInsnNode(Opcodes.FLOAD, 1));
            il.add(new InsnNode(Opcodes.F2D));
            il.add(new VarInsnNode(Opcodes.DSTORE, 8));
            il.add(new TypeInsnNode(Opcodes.NEW, AABB));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.DLOAD, 2));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.DLOAD, 4));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.DLOAD, 2));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DLOAD, 4));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new VarInsnNode(Opcodes.DLOAD, 8));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AABB, "<init>", "(DDDDDD)V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }
        // fillChunkCache(Level, int cx0, int cz0, int cx1, int cz1, LevelChunk[][] arr) -> boolean empty
        // Single getVisibleChunkIfPresent + reused MutableBlockPos + sets empty=false!
        {
            String desc = "(L" + LEVEL + ";IIII[[L" + LEVEL_CHUNK + ";)Z";
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "fillChunkCache", desc, null, null);
            InsnList il = m.instructions;
            LabelNode lOuter = new LabelNode();
            LabelNode lInner = new LabelNode();
            LabelNode lNextZ = new LabelNode();
            LabelNode lNextX = new LabelNode();
            LabelNode lDone = new LabelNode();
            // 0=level, 1=cx0, 2=cz0, 3=cx1, 4=cz1, 5=arr, 6=empty(I), 7=sl, 8=cmap, 9=mpos, 10=x, 11=z, 12=ch, 13=lc
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_LEVEL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getChunkSource", "()L" + SERVER_CHUNK_CACHE + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_CHUNK_CACHE, "chunkMap", "L" + CHUNK_MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new TypeInsnNode(Opcodes.NEW, MUT_POS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUT_POS, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));

            il.add(lOuter);
            il.add(fNew(new Object[]{LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[[L" + LEVEL_CHUNK + ";",
                    Opcodes.INTEGER, SERVER_LEVEL, CHUNK_MAP, MUT_POS, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDone));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));

            il.add(lInner);
            il.add(fNew(new Object[]{LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[[L" + LEVEL_CHUNK + ";",
                    Opcodes.INTEGER, SERVER_LEVEL, CHUNK_MAP, MUT_POS, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextX));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHUNK_POS, "pack", "(II)J", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_MAP, "getVisibleChunkIfPresent", "(J)L" + CHUNK_HOLDER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNextZ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_HOLDER, "getFullChunkFuture", "()Ljava/util/concurrent/CompletableFuture;", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CHUNK_HOLDER, "UNLOADED_LEVEL_CHUNK", "L" + CHUNK_RESULT + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/CompletableFuture", "getNow", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, CHUNK_RESULT));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CHUNK_RESULT, "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL_CHUNK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNextZ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHL));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "set", "(III)L" + MUT_POS + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "isPositionEntityTicking", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNextZ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));

            il.add(lNextZ);
            il.add(fNew(new Object[]{LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[[L" + LEVEL_CHUNK + ";",
                    Opcodes.INTEGER, SERVER_LEVEL, CHUNK_MAP, MUT_POS, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(11, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lInner));

            il.add(lNextX);
            il.add(fNew(new Object[]{LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[[L" + LEVEL_CHUNK + ";",
                    Opcodes.INTEGER, SERVER_LEVEL, CHUNK_MAP, MUT_POS, Opcodes.INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(10, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lOuter));

            il.add(lDone);
            il.add(fNew(new Object[]{LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[[L" + LEVEL_CHUNK + ";",
                    Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        return writeAndVerify(cn);
    }

    static byte[] buildOalgoOptAMClient() {
        ClassNode cn = new ClassNode(ASM_VER);
        cn.visit(CLASS_VER, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, AM_FAST_CL, null, OBJ, null);
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        // mightHaveOutlineColor(Entity)Z: true iff ItemEntity OR (Enemy && PROXY.getSingingBlueJayId() != -1)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "mightHaveOutlineColor", "(L" + ENTITY + ";)Z", null, null);
            InsnList il = m.instructions;
            LabelNode lTrue = new LabelNode();
            LabelNode lFalse = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_ENTITY));
            il.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ENEMY));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AM + "/AlexsMobs", "PROXY", "L" + AM + "/CommonProxy;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AM + "/CommonProxy", "getSingingBlueJayId", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lFalse));
            il.add(lTrue);
            il.add(fNew(new Object[]{ENTITY}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(fNew(new Object[]{ENTITY}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        // mightAdjustStarBrightness()Z: true iff Minecraft.getInstance().player != null
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "mightAdjustStarBrightness", "()Z", null, null);
            InsnList il = m.instructions;
            LabelNode lFalse = new LabelNode();
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "L" + LOCAL_PLAYER + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(fNew(new Object[]{}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        return writeAndVerify(cn);
    }

    static void patchAC(Path inDir, Path outDir, String mode, List<String> missing, Map<String, byte[]> extra) throws Exception {
        // Check/generate helpers
        boolean hasFast = Files.exists(inDir.resolve(AC_FAST + ".class"));
        boolean hasFastCl = Files.exists(inDir.resolve(AC_FAST_CL + ".class"));
        if (mode.equals("apply")) {
            byte[] bFast = buildOalgoOptAC();
            byte[] bFastCl = buildOalgoOptACClient();
            if (!sameBytes(inDir.resolve(AC_FAST + ".class"), bFast)) extra.put(AC_FAST + ".class", bFast);
            if (!sameBytes(inDir.resolve(AC_FAST_CL + ".class"), bFastCl)) extra.put(AC_FAST_CL + ".class", bFastCl);
        } else {
            if (!hasFast) missing.add("AC:" + AC_FAST);
            if (!hasFastCl) missing.add("AC:" + AC_FAST_CL);
        }

        // 1. CameraMixin
        {
            String rel = AC + "/mixin/client/CameraMixin.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode m = findMethod(cn, "ac_onSyncedDataUpdated", "(FLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
            if (m == null) throw new IllegalStateException("Missing CameraMixin.ac_onSyncedDataUpdated");
            if (!callsMethod(m, AC_FAST_CL, "scanShakeCached")) {
                AbstractInsnNode startNode = null, endNode = null;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (startNode == null && n instanceof LdcInsnNode li && li.cst instanceof Double dv && dv == 64.0D) {
                        startNode = n;
                    } else if (startNode != null && n instanceof MethodInsnNode mi && mi.owner.equals(SHAKES) && mi.name.equals("getScreenShakeAmount")) {
                        // walk forward to fstore 6
                        for (AbstractInsnNode k = n; k != null; k = k.getNext()) {
                            if (k instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.FSTORE && vi.var == 6) {
                                // Skip LabelNode/LineNumberNode/FrameNode to include the trailing goto back to loop head.
                                AbstractInsnNode g = k.getNext();
                                while (g instanceof LabelNode || g instanceof LineNumberNode || g instanceof FrameNode) {
                                    g = g.getNext();
                                }
                                endNode = (g != null && g.getOpcode() == Opcodes.GOTO) ? g : k;
                                break;
                            }
                        }
                        break;
                    }
                }
                if (startNode == null || endNode == null) throw new IllegalStateException("Cannot locate shake scan loop in CameraMixin");
                InsnList rep = new InsnList();
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
                rep.add(new VarInsnNode(Opcodes.FLOAD, 1));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_FAST_CL, "scanShakeCached", "(L" + CLIENT_LEVEL + ";L" + ENTITY + ";F)F", false));
                rep.add(new VarInsnNode(Opcodes.FSTORE, 6));
                AbstractInsnNode afterEnd = endNode.getNext();
                m.instructions.insertBefore(startNode, rep);
                AbstractInsnNode cur = startNode;
                while (cur != afterEnd) {
                    AbstractInsnNode nx = cur.getNext();
                    m.instructions.remove(cur);
                    cur = nx;
                }
                pruneStaleLocals(m);
                ch[0] = true;
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AC:CameraMixin");
        }

        // 2. MultiNoiseBiomeSourceMixin
        {
            String rel = AC + "/mixin/MultiNoiseBiomeSourceMixin.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode m = findMethod(cn, "ac_resolveCaveBiome", "(IIIL" + SAMPLER + ";)L" + HOLDER + ";");
            if (m == null) throw new IllegalStateException("Missing ac_resolveCaveBiome");
            if (!callsMethod(m, AC_FAST, "resolveCaveBiome")) {
                InsnList body = new InsnList();
                body.add(new VarInsnNode(Opcodes.ALOAD, 0));
                body.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lastSampledWorldSeed", "J"));
                body.add(new VarInsnNode(Opcodes.ALOAD, 0));
                body.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lastSampledDimension", "L" + RES_KEY + ";"));
                body.add(new VarInsnNode(Opcodes.ALOAD, 0));
                body.add(new TypeInsnNode(Opcodes.CHECKCAST, BIOME_SRC_ACC));
                body.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BIOME_SRC_ACC, "getResourceKeyMap", "()L" + MAP + ";", true));
                body.add(new VarInsnNode(Opcodes.ILOAD, 1));
                body.add(new VarInsnNode(Opcodes.ILOAD, 2));
                body.add(new VarInsnNode(Opcodes.ILOAD, 3));
                body.add(new VarInsnNode(Opcodes.ALOAD, 4));
                body.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_FAST, "resolveCaveBiome", "(JL" + RES_KEY + ";L" + MAP + ";IIIL" + SAMPLER + ";)L" + HOLDER + ";", false));
                body.add(new InsnNode(Opcodes.ARETURN));
                setBody(m, body);
                ch[0] = true;
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AC:MultiNoiseBiomeSourceMixin");
        }

        // 3. BiomeGenerationConfig.reloadConfig -> invalidateBiomeConfig()
        {
            String rel = BIOME_GEN_CFG + ".class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode m = findMethod(cn, "reloadConfig", "()V");
            if (m == null) throw new IllegalStateException("Missing BiomeGenerationConfig.reloadConfig");
            if (!callsMethod(m, AC_FAST, "invalidateBiomeConfig")) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.RETURN) {
                        m.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, AC_FAST, "invalidateBiomeConfig", "()V", false));
                        ch[0] = true;
                    }
                }
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AC:BiomeGenerationConfig");
        }

        // 4. NaturalSpawnerMixin
        {
            String rel = AC + "/mixin/NaturalSpawnerMixin.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode m1 = findMethod(cn, "getCaveCreaturesBiome", "(L" + SERVER_LEVEL_ACC + ";L" + CHUNK_POS + ";L" + RAND + ";)L" + HOLDER + ";");
            if (m1 != null && !callsMethod(m1, AC_FAST, "getCaveCreaturesBiome")) {
                InsnList b = new InsnList();
                b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                b.add(new VarInsnNode(Opcodes.ALOAD, 1));
                b.add(new VarInsnNode(Opcodes.ALOAD, 2));
                b.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_FAST, "getCaveCreaturesBiome", m1.desc, false));
                b.add(new InsnNode(Opcodes.ARETURN));
                setBody(m1, b);
                ch[0] = true;
            }
            MethodNode m2 = findMethod(cn, "getCaveCreatureSpawnPos", "(L" + SERVER_LEVEL_ACC + ";L" + RAND + ";L" + HOLDER + ";L" + ENTITY_TYPE + ";II)L" + BLOCK_POS + ";");
            if (m2 != null && !callsMethod(m2, AC_FAST, "getCaveCreatureSpawnPos")) {
                InsnList b = new InsnList();
                b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                b.add(new VarInsnNode(Opcodes.ALOAD, 1));
                b.add(new VarInsnNode(Opcodes.ALOAD, 2));
                b.add(new VarInsnNode(Opcodes.ALOAD, 3));
                b.add(new VarInsnNode(Opcodes.ILOAD, 4));
                b.add(new VarInsnNode(Opcodes.ILOAD, 5));
                b.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_FAST, "getCaveCreatureSpawnPos", m2.desc, false));
                b.add(new InsnNode(Opcodes.ARETURN));
                setBody(m2, b);
                ch[0] = true;
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AC:NaturalSpawnerMixin");
        }

        // 5. ACBiomeRarity
        {
            String rel = AC_RARITY + ".class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode mInit = findMethod(cn, "init", "()V");
            if (mInit != null && !callsMethod(mInit, AC_FAST, "syncRarityConfig")) {
                String cfgDesc = "L" + AC + "/server/config/ACServerConfig;";
                String dvDesc = "Lnet/neoforged/neoforge/common/ModConfigSpec$DoubleValue;";
                for (AbstractInsnNode n = mInit.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.RETURN) {
                        InsnList add = new InsnList();
                        add.add(new FieldInsnNode(Opcodes.GETSTATIC, AC + "/AlexsCaves", "COMMON_CONFIG", cfgDesc));
                        add.add(new FieldInsnNode(Opcodes.GETFIELD, AC + "/server/config/ACServerConfig", "caveBiomeSpacingRandomness", dvDesc));
                        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_RARITY, "oalgo$safeDouble", "(" + dvDesc + ")D", false));
                        add.add(new FieldInsnNode(Opcodes.GETSTATIC, AC + "/AlexsCaves", "COMMON_CONFIG", cfgDesc));
                        add.add(new FieldInsnNode(Opcodes.GETFIELD, AC + "/server/config/ACServerConfig", "caveBiomeWidthRandomness", dvDesc));
                        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_RARITY, "oalgo$safeDouble", "(" + dvDesc + ")D", false));
                        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_FAST, "syncRarityConfig", "(DD)V", false));
                        mInit.instructions.insertBefore(n, add);
                        ch[0] = true;
                        break;
                    }
                }
            }
            MethodNode mComp = findMethod(cn, "oalgo$computeRareBiomeInfoForQuad", "(JII)L" + VORONOI_INFO + ";");
            if (mComp == null) throw new IllegalStateException("Missing ACBiomeRarity.oalgo$computeRareBiomeInfoForQuad");
            if (!callsMethod(mComp, AC_FAST, "computeRareBiomeInfoForQuad")) {
                InsnList b = new InsnList();
                b.add(new VarInsnNode(Opcodes.LLOAD, 0));
                b.add(new VarInsnNode(Opcodes.ILOAD, 2));
                b.add(new VarInsnNode(Opcodes.ILOAD, 3));
                b.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_RARITY, "biomeSize", "D"));
                b.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_RARITY, "seperationDistance", "D"));
                b.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_RARITY, "NOISE_X", "L" + SIMPLEX + ";"));
                b.add(new FieldInsnNode(Opcodes.GETSTATIC, AC_RARITY, "NOISE_Z", "L" + SIMPLEX + ";"));
                b.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_FAST, "computeRareBiomeInfoForQuad", "(JIIDDL" + SIMPLEX + ";L" + SIMPLEX + ";)L" + VORONOI_INFO + ";", false));
                b.add(new InsnNode(Opcodes.ARETURN));
                setBody(mComp, b);
                ch[0] = true;
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AC:ACBiomeRarity");
        }

        // 6. Citadel Pathfinding & Factory
        {
            String rel = "com/github/alexthe666/citadel/server/entity/pathfinding/raycoms/Pathfinding.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            patchCitadelPathfinding(cn, ch);
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AC:CitadelPathfinding");
        }
        {
            String rel = "com/github/alexthe666/citadel/server/entity/pathfinding/raycoms/Pathfinding$CitadelThreadFactory.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            patchCitadelThreadFactory(cn, AC_FAST, ch);
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AC:CitadelThreadFactory");
        }

        // 7. BiomeAmbientSoundsHandlerMixin.ac_tick — inverted isAlive guard
        {
            String rel = AC + "/mixin/client/BiomeAmbientSoundsHandlerMixin.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode m = findMethod(cn, "ac_tick", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
            if (m == null) throw new IllegalStateException("Missing BiomeAmbientSoundsHandlerMixin.ac_tick");
            AbstractInsnNode first = m.instructions.getFirst();
            while (first instanceof LineNumberNode || first instanceof LabelNode) first = first.getNext();
            boolean already = (first instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                    && first.getNext() instanceof FieldInsnNode fi && fi.name.equals("player")
                    && fi.getNext() instanceof MethodInsnNode mi && mi.name.equals("isAlive"));
            if (!already) {
                LabelNode lCont = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "player", "L" + LOCAL_PLAYER + ";"));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOCAL_PLAYER, "isAlive", "()Z", false));
                pre.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
                pre.add(new InsnNode(Opcodes.RETURN));
                pre.add(lCont);
                pre.add(fNew(new Object[]{cn.name, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"}, new Object[]{}));
                m.instructions.insert(pre);
                ch[0] = true;
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AC:BiomeAmbientSoundsHandlerMixin");
        }

        // 8. RelicheirusPushTreesGoal
        {
            String rel = RELI_GOAL + ".class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode mg = findMethod(cn, "gatherAttachedBlocks", "(L" + BLOCK_POS + ";L" + BLOCK_POS + ";L" + LIST + ";)V");
            if (mg != null && !callsMethod(mg, AC_FAST, "gatherAttachedBlocks")) {
                InsnList b = new InsnList();
                b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                b.add(new VarInsnNode(Opcodes.ALOAD, 1));
                b.add(new VarInsnNode(Opcodes.ALOAD, 2));
                b.add(new VarInsnNode(Opcodes.ALOAD, 3));
                b.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_FAST, "gatherAttachedBlocks", "(L" + RELI_GOAL + ";L" + BLOCK_POS + ";L" + BLOCK_POS + ";L" + LIST + ";)V", false));
                b.add(new InsnNode(Opcodes.RETURN));
                setBody(mg, b);
                ch[0] = true;
            }
            MethodNode mb = findMethod(cn, "getBottomOfTree", "(L" + LEVEL_READER + ";L" + BLOCK_POS + ";)L" + BLOCK_POS + ";");
            if (mb != null && !callsMethod(mb, AC_FAST, "getBottomOfTree")) {
                InsnList b = new InsnList();
                b.add(new VarInsnNode(Opcodes.ALOAD, 1));
                b.add(new VarInsnNode(Opcodes.ALOAD, 2));
                b.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_FAST, "getBottomOfTree", "(L" + LEVEL_READER + ";L" + BLOCK_POS + ";)L" + BLOCK_POS + ";", false));
                b.add(new InsnNode(Opcodes.ARETURN));
                setBody(mb, b);
                ch[0] = true;
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AC:RelicheirusPushTreesGoal");
        }

        // 9. CaveBiomeMapWorldWorker
        {
            String rel = AC + "/server/level/map/CaveBiomeMapWorldWorker.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode mWork = findMethod(cn, "doWork", "()Z");
            if (mWork != null && !callsMethod(mWork, AC_FAST, "getOutFromOrigin")) {
                for (AbstractInsnNode n = mWork.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(MTH) && mi.name.equals("outFromOrigin")) {
                        AbstractInsnNode toArr = mi.getNext();
                        if (toArr instanceof MethodInsnNode tmi && tmi.name.equals("toArray")) {
                            mWork.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, AC_FAST, "getOutFromOrigin", "(IIII)[I", false));
                            mWork.instructions.remove(toArr);
                            ch[0] = true;
                            break;
                        }
                    }
                }
            }
            MethodNode mDone = findMethod(cn, "onWorkComplete", "(L" + BLOCK_POS + ";)V");
            if (mDone != null && !callsMethod(mDone, AC_FAST, "sendCaveMapToPlayer")) {
                for (AbstractInsnNode n = mDone.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(AC + "/AlexsCaves") && mi.name.equals("sendMSGToAll")) {
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "player", "L" + PLAYER + ";"));
                        rep.add(new InsnNode(Opcodes.SWAP));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_FAST, "sendCaveMapToPlayer", "(L" + PLAYER + ";L" + PAYLOAD + ";)V", false));
                        mDone.instructions.insertBefore(n, rep);
                        mDone.instructions.remove(n);
                        ch[0] = true;
                        break;
                    }
                }
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AC:CaveBiomeMapWorldWorker");
        }

        // 10. MobTargetItemGoal
        {
            String rel = AC_MOB_TARGET_ITEM + ".class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode mc = findMethod(cn, "canUse", "()Z");
            if (mc != null) patchGameTimeThrottle(mc, cn.name, ch);
            MethodNode ma = findMethod(cn, "getTargetableArea", "(D)L" + AABB + ";");
            if (ma != null) patchDirectAABB(ma, cn.name, ch);
            MethodNode mt = findMethod(cn, "tick", "()V");
            if (mt != null) patchTargetItemTickOrder(mt, ch);
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AC:MobTargetItemGoal");
        }

        // 11. NotorScanGoal
        {
            String rel = AC_NOTOR_SCAN + ".class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode mc = findMethod(cn, "canUse", "()Z");
            if (mc != null) {
                patchGameTimeThrottle(mc, cn.name, ch);
                if (!callsMethod(mc, AC_FAST, "findNotorScanTarget")) {
                    // Replace scan loop [aconst_null; astore 5 .. aload 5; putfield scanTarget]
                    AbstractInsnNode s = null, e = null;
                    for (AbstractInsnNode n = mc.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (s == null && n.getOpcode() == Opcodes.ACONST_NULL && n.getNext() instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 5) {
                            s = n;
                        } else if (s != null && n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("scanTarget")) {
                            e = fi;
                            break;
                        }
                    }
                    if (s != null && e != null) {
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "notor", "L" + NOTOR + ";"));
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_FAST, "findNotorScanTarget", "(L" + NOTOR + ";L" + LIST + ";)L" + LIVING + ";", false));
                        rep.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "scanTarget", "L" + LIVING + ";"));
                        AbstractInsnNode after = e.getNext();
                        mc.instructions.insertBefore(s, rep);
                        AbstractInsnNode cur = s;
                        while (cur != after) {
                            AbstractInsnNode nx = cur.getNext();
                            mc.instructions.remove(cur);
                            cur = nx;
                        }
                        // Drop removed slot-5 `closest` (LivingEntity) from all trailing frames after the replaced loop.
                        for (AbstractInsnNode fn = after; fn != null; fn = fn.getNext()) {
                            if (fn instanceof FrameNode f && f.local != null && f.local.size() > 4) {
                                Object[] newLocals = new Object[]{cn.name, Opcodes.LONG, AABB, LIST};
                                Object[] newStack = (f.stack == null || f.stack.isEmpty()) ? new Object[]{} : f.stack.toArray();
                                FrameNode nf = fNew(newLocals, newStack);
                                AbstractInsnNode nextFn = fn.getNext();
                                mc.instructions.set(fn, nf);
                                fn = nf;
                                if (nextFn == null) break;
                            }
                        }
                        pruneStaleLocals(mc);
                        ch[0] = true;
                    }
                }
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AC:NotorScanGoal");
        }

        // 12. MagnetUtil.isEntityOnMovingMetal
        {
            String rel = AC + "/server/entity/util/MagnetUtil.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode m = findMethod(cn, "isEntityOnMovingMetal", "(L" + ENTITY + ";)Z");
            if (m != null && !callsMethod(m, AC_OPT7, "hasActiveMovingBlocks")) {
                LabelNode lCont = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AC_OPT7, "hasActiveMovingBlocks", "()Z", false));
                pre.add(new JumpInsnNode(Opcodes.IFNE, lCont));
                pre.add(new InsnNode(Opcodes.ICONST_0));
                pre.add(new InsnNode(Opcodes.IRETURN));
                pre.add(lCont);
                pre.add(fNew(new Object[]{ENTITY}, new Object[]{}));
                m.instructions.insert(pre);
                ch[0] = true;
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AC:MagnetUtil");
        }

        // 13. FillBiomeAboveFeature & AbstractCaveGenerationStructurePiece: drop redundant setAccessible(true)
        for (String[] pair : new String[][]{
            {AC + "/server/level/feature/FillBiomeAboveFeature.class", "place"},
            {AC + "/server/level/structure/piece/AbstractCaveGenerationStructurePiece.class", "replaceBiomes"},
        }) {
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(pair[0])));
            boolean[] ch = {false};
            for (MethodNode m : cn.methods) {
                if (!m.name.equals(pair[1])) continue;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/reflect/Field") && mi.name.equals("setAccessible")) {
                        AbstractInsnNode p1 = n.getPrevious();
                        AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null;
                        if (p1 != null && p1.getOpcode() == Opcodes.ICONST_1 && p2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                            m.instructions.remove(p2);
                            m.instructions.remove(p1);
                            m.instructions.remove(n);
                            ch[0] = true;
                            break;
                        }
                    }
                }
            }
            handleClassResult(pair[0], cn, ch[0], mode, outDir, missing, "AC:" + pair[1]);
        }
    }

    static void patchAM(Path inDir, Path outDir, String mode, List<String> missing, Map<String, byte[]> extra) throws Exception {
        boolean hasFast = Files.exists(inDir.resolve(AM_FAST + ".class"));
        boolean hasFastCl = Files.exists(inDir.resolve(AM_FAST_CL + ".class"));
        if (mode.equals("apply")) {
            byte[] bFast = buildOalgoOptAM();
            byte[] bFastCl = buildOalgoOptAMClient();
            if (!sameBytes(inDir.resolve(AM_FAST + ".class"), bFast)) extra.put(AM_FAST + ".class", bFast);
            if (!sameBytes(inDir.resolve(AM_FAST_CL + ".class"), bFastCl)) extra.put(AM_FAST_CL + ".class", bFastCl);
        } else {
            if (!hasFast) missing.add("AM:" + AM_FAST);
            if (!hasFastCl) missing.add("AM:" + AM_FAST_CL);
        }

        // 1. SmartClimbPathNavigator: remove duplicate super.tick() + zero-alloc doStuckDetection
        {
            String rel = AM + "/entity/ai/SmartClimbPathNavigator.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode mt = findMethod(cn, "tick", "()V");
            if (mt != null) {
                int count = 0;
                AbstractInsnNode secondCall = null;
                for (AbstractInsnNode n = mt.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.owner.equals("net/minecraft/world/entity/ai/navigation/GroundPathNavigation") && mi.name.equals("tick")) {
                        count++;
                        if (count == 2) { secondCall = n; break; }
                    }
                }
                if (secondCall != null) {
                    AbstractInsnNode p = secondCall.getPrevious();
                    if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                        mt.instructions.remove(p);
                        mt.instructions.remove(secondCall);
                        ch[0] = true;
                    }
                }
            }
            MethodNode ms = findMethod(cn, "doStuckDetection", "(L" + VEC3 + ";)V");
            if (ms != null) {
                boolean hasNewVec3 = false;
                for (AbstractInsnNode n = ms.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(VEC3)) {
                        hasNewVec3 = true;
                        break;
                    }
                }
                if (hasNewVec3) {
                    LabelNode lDone = new LabelNode();
                    LabelNode lSkipStop = new LabelNode();
                    InsnList b = new InsnList();
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tick", "I"));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lastStuckCheck", "I"));
                    b.add(new InsnNode(Opcodes.ISUB));
                    b.add(new IntInsnNode(Opcodes.BIPUSH, 40));
                    b.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lDone));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    b.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lastStuckCheckPos", "L" + VEC3 + ";"));
                    b.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
                    b.add(new InsnNode(Opcodes.DSUB));
                    b.add(new VarInsnNode(Opcodes.DSTORE, 2));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    b.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lastStuckCheckPos", "L" + VEC3 + ";"));
                    b.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
                    b.add(new InsnNode(Opcodes.DSUB));
                    b.add(new VarInsnNode(Opcodes.DSTORE, 4));
                    b.add(new VarInsnNode(Opcodes.DLOAD, 2));
                    b.add(new VarInsnNode(Opcodes.DLOAD, 2));
                    b.add(new InsnNode(Opcodes.DMUL));
                    b.add(new VarInsnNode(Opcodes.DLOAD, 4));
                    b.add(new VarInsnNode(Opcodes.DLOAD, 4));
                    b.add(new InsnNode(Opcodes.DMUL));
                    b.add(new InsnNode(Opcodes.DADD));
                    b.add(new LdcInsnNode(2.25D));
                    b.add(new InsnNode(Opcodes.DCMPG));
                    b.add(new JumpInsnNode(Opcodes.IFGE, lSkipStop));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "stop", "()V", false));
                    b.add(lSkipStop);
                    b.add(fNew(new Object[]{cn.name, VEC3, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[]{}));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tick", "I"));
                    b.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "lastStuckCheck", "I"));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    b.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "lastStuckCheckPos", "L" + VEC3 + ";"));
                    b.add(lDone);
                    b.add(fNew(new Object[]{cn.name, VEC3}, new Object[]{}));
                    b.add(new InsnNode(Opcodes.RETURN));
                    setBody(ms, b);
                    ch[0] = true;
                }
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AM:SmartClimbPathNavigator");
        }

        // 2. Shaded Citadel Pathfinding & Factory
        {
            String rel = AM + "/citadel/server/entity/pathfinding/raycoms/Pathfinding.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            patchCitadelPathfinding(cn, ch);
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AM:CitadelPathfinding");
        }
        {
            String rel = AM + "/citadel/server/entity/pathfinding/raycoms/Pathfinding$CitadelThreadFactory.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            patchCitadelThreadFactory(cn, AM_FAST, ch);
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AM:CitadelThreadFactory");
        }

        // 3. ChunkCache.<init> -> single lookup + MutableBlockPos + set empty correctly
        {
            String rel = AM + "/citadel/server/entity/pathfinding/raycoms/ChunkCache.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode ctor = findMethod(cn, "<init>", "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_POS + ";ILnet/minecraft/world/level/dimension/DimensionType;)V");
            if (ctor == null) throw new IllegalStateException("Missing ChunkCache.<init>");
            if (!callsMethod(ctor, AM_FAST, "fillChunkCache")) {
                // Find loop `aload 0; getfield chunkX; istore 8` .. `putfield dimType`
                AbstractInsnNode s = null, e = null;
                for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (s == null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 8) {
                        AbstractInsnNode b1 = n.getPrevious();
                        AbstractInsnNode b2 = b1 != null ? b1.getPrevious() : null;
                        if (b2 != null) s = b2;
                    } else if (s != null && n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("dimType")) {
                        // Start replacing before the preceding `aload 0; aload 5`
                        AbstractInsnNode a5 = fi.getPrevious();
                        e = a5 != null && a5.getPrevious() != null ? a5.getPrevious() : fi;
                        break;
                    }
                }
                if (s == null || e == null) throw new IllegalStateException("Cannot locate ChunkCache loop");
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chunkX", "I"));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chunkZ", "I"));
                rep.add(new VarInsnNode(Opcodes.ILOAD, 6));
                rep.add(new VarInsnNode(Opcodes.ILOAD, 7));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chunkArray", "[[L" + LEVEL_CHUNK + ";"));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AM_FAST, "fillChunkCache", "(L" + LEVEL + ";IIII[[L" + LEVEL_CHUNK + ";)Z", false));
                rep.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "empty", "Z"));
                ctor.instructions.insertBefore(s, rep);
                AbstractInsnNode cur = s;
                while (cur != e) {
                    AbstractInsnNode nx = cur.getNext();
                    ctor.instructions.remove(cur);
                    cur = nx;
                }
                ch[0] = true;
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AM:ChunkCache");
        }

        // 4. CreatureAITargetItems
        {
            String rel = AM + "/entity/ai/CreatureAITargetItems.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode mc = findMethod(cn, "canUse", "()Z");
            if (mc != null) patchGameTimeThrottle(mc, cn.name, ch);
            MethodNode ma = findMethod(cn, "getTargetableArea", "(D)L" + AABB + ";");
            if (ma != null) patchDirectAABB(ma, cn.name, ch);
            MethodNode mt = findMethod(cn, "tick", "()V");
            if (mt != null) patchTargetItemTickOrder(mt, ch);
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AM:CreatureAITargetItems");
        }

        // 5. ClientEvents.onFogColor & onGetStarBrightness — player == null guard
        {
            String rel = AM + "/client/event/ClientEvents.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            for (String[] sig : new String[][]{
                {"onGetStarBrightness", "(Lcom/github/alexthe666/alexsmobs/citadel/client/event/EventGetStarBrightness;)V"},
                {"onFogColor", "(Lnet/neoforged/neoforge/client/event/ViewportEvent$ComputeFogColor;)V"},
            }) {
                MethodNode m = findMethod(cn, sig[0], sig[1]);
                if (m == null) continue;
                AbstractInsnNode first = m.instructions.getFirst();
                while (first instanceof LineNumberNode || first instanceof LabelNode) first = first.getNext();
                boolean guarded = (first instanceof MethodInsnNode mi && mi.owner.equals(MC) && mi.name.equals("getInstance")
                        && mi.getNext() instanceof FieldInsnNode fi && fi.name.equals("player")
                        && fi.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL);
                if (!guarded) {
                    LabelNode lCont = new LabelNode();
                    String argDesc = sig[1].substring(2, sig[1].indexOf(')'));
                    InsnList pre = new InsnList();
                    pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
                    pre.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "L" + LOCAL_PLAYER + ";"));
                    pre.add(new JumpInsnNode(Opcodes.IFNONNULL, lCont));
                    pre.add(new InsnNode(Opcodes.RETURN));
                    pre.add(lCont);
                    pre.add(fNew(new Object[]{cn.name, argDesc.substring(0, argDesc.length() - 1)}, new Object[]{}));
                    m.instructions.insert(pre);
                    ch[0] = true;
                }
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AM:ClientEvents");
        }

        // 6. EntityOutlineColorMixin — fast-guard before allocating event
        {
            String rel = AM + "/mixin/client/EntityOutlineColorMixin.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode m = findMethod(cn, "alexsmobs_getOutlineColor", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
            if (m != null && !callsMethod(m, AM_FAST_CL, "mightHaveOutlineColor")) {
                LabelNode lCont = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                pre.add(new TypeInsnNode(Opcodes.CHECKCAST, ENTITY));
                pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AM_FAST_CL, "mightHaveOutlineColor", "(L" + ENTITY + ";)Z", false));
                pre.add(new JumpInsnNode(Opcodes.IFNE, lCont));
                pre.add(new InsnNode(Opcodes.RETURN));
                pre.add(lCont);
                pre.add(fNew(new Object[]{cn.name, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"}, new Object[]{}));
                m.instructions.insert(pre);
                ch[0] = true;
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AM:EntityOutlineColorMixin");
        }

        // 7. ClientLevelMixin — fast-guard before allocating EventGetStarBrightness
        {
            String rel = AM + "/mixin/client/ClientLevelMixin.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            String desc = "(L" + CLIENT_LEVEL + ";FLnet/minecraft/client/Camera;Lnet/minecraft/client/renderer/state/level/SkyRenderState;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
            MethodNode m = findMethod(cn, "alexsmobs_getStarBrightness", desc);
            if (m != null && !callsMethod(m, AM_FAST_CL, "mightAdjustStarBrightness")) {
                LabelNode lCont = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AM_FAST_CL, "mightAdjustStarBrightness", "()Z", false));
                pre.add(new JumpInsnNode(Opcodes.IFNE, lCont));
                pre.add(new InsnNode(Opcodes.RETURN));
                pre.add(lCont);
                pre.add(fNew(new Object[]{cn.name, CLIENT_LEVEL, Opcodes.FLOAT, "net/minecraft/client/Camera",
                        "net/minecraft/client/renderer/state/level/SkyRenderState", "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"}, new Object[]{}));
                m.instructions.insert(pre);
                ch[0] = true;
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "AM:ClientLevelMixin");
        }
    }

    static void patchNAT(Path inDir, Path outDir, String mode, List<String> missing) throws Exception {
        String NAT = "com/crispytwig/naturalist";
        // 1. MobMixin — 1-byte cached naturalist$isNaturalistCached + direct == EntityTypes.FROG
        {
            String rel = NAT + "/mixin/MobMixin.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            if (findField(cn, "naturalist$isNaturalistCached") == null) {
                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "naturalist$isNaturalistCached", "B", null, null));
                ch[0] = true;
            }
            MethodNode mi = findMethod(cn, "naturalist$isNaturalistMob", "()Z");
            if (mi != null) {
                boolean cached = false;
                for (AbstractInsnNode n = mi.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.name.equals("naturalist$isNaturalistCached")) { cached = true; break; }
                }
                if (!cached) {
                    LabelNode lCompute = new LabelNode();
                    LabelNode lRetFalse = new LabelNode();
                    LabelNode lStoreFalse = new LabelNode();
                    LabelNode lStoreTrue = new LabelNode();
                    InsnList b = new InsnList();
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "naturalist$isNaturalistCached", "B"));
                    b.add(new VarInsnNode(Opcodes.ISTORE, 1));
                    b.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    b.add(new JumpInsnNode(Opcodes.IFEQ, lCompute));
                    b.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    b.add(new InsnNode(Opcodes.ICONST_2));
                    b.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lRetFalse));
                    b.add(new InsnNode(Opcodes.ICONST_1));
                    b.add(new InsnNode(Opcodes.IRETURN));
                    b.add(lRetFalse);
                    b.add(fNew(new Object[]{cn.name, Opcodes.INTEGER}, new Object[]{}));
                    b.add(new InsnNode(Opcodes.ICONST_0));
                    b.add(new InsnNode(Opcodes.IRETURN));
                    b.add(lCompute);
                    b.add(fNew(new Object[]{cn.name, Opcodes.INTEGER}, new Object[]{}));
                    b.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "ENTITY_TYPE", "Lnet/minecraft/core/DefaultedRegistry;"));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getType", "()L" + ENTITY_TYPE + ";", false));
                    b.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
                    b.add(new VarInsnNode(Opcodes.ASTORE, 2));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    b.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getNamespace", "()Ljava/lang/String;", false));
                    b.add(new LdcInsnNode("naturalist"));
                    b.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "equals", "(Ljava/lang/Object;)Z", false));
                    b.add(new JumpInsnNode(Opcodes.IFEQ, lStoreFalse));
                    b.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "naturalist$excluded", "Ljava/util/Set;"));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    b.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getPath", "()Ljava/lang/String;", false));
                    b.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "contains", "(Ljava/lang/Object;)Z", true));
                    b.add(new JumpInsnNode(Opcodes.IFNE, lStoreFalse));
                    b.add(lStoreTrue);
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new InsnNode(Opcodes.ICONST_2));
                    b.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "naturalist$isNaturalistCached", "B"));
                    b.add(new InsnNode(Opcodes.ICONST_1));
                    b.add(new InsnNode(Opcodes.IRETURN));
                    b.add(lStoreFalse);
                    b.add(fNew(new Object[]{cn.name, Opcodes.INTEGER, "net/minecraft/resources/Identifier"}, new Object[]{}));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new InsnNode(Opcodes.ICONST_1));
                    b.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "naturalist$isNaturalistCached", "B"));
                    b.add(new InsnNode(Opcodes.ICONST_0));
                    b.add(new InsnNode(Opcodes.IRETURN));
                    setBody(mi, b);
                    ch[0] = true;
                }
            }
            MethodNode mh = findMethod(cn, "naturalist$onDoHurtTarget", "(L" + SERVER_LEVEL + ";L" + ENTITY + ";Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
            if (mh != null) {
                boolean hasGetKey = false;
                for (AbstractInsnNode n = mh.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi2 && mi2.name.equals("getKey")) { hasGetKey = true; break; }
                }
                if (hasGetKey) {
                    LabelNode lDone = new LabelNode();
                    InsnList b = new InsnList();
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getType", "()L" + ENTITY_TYPE + ";", false));
                    b.add(new FieldInsnNode(Opcodes.GETSTATIC, ENTITY_TYPES, "FROG", "L" + ENTITY_TYPE + ";"));
                    b.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lDone));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    b.add(new TypeInsnNode(Opcodes.INSTANCEOF, NAT + "/world/entity/animal/firefly/Firefly"));
                    b.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/effect/MobEffectInstance"));
                    b.add(new InsnNode(Opcodes.DUP));
                    b.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/effect/MobEffects", "GLOWING", "L" + HOLDER + ";"));
                    b.add(new IntInsnNode(Opcodes.BIPUSH, 60));
                    b.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/effect/MobEffectInstance", "<init>", "(L" + HOLDER + ";I)V", false));
                    b.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "addEffect", "(Lnet/minecraft/world/effect/MobEffectInstance;)Z", false));
                    b.add(new InsnNode(Opcodes.POP));
                    b.add(lDone);
                    b.add(fNew(new Object[]{cn.name, SERVER_LEVEL, ENTITY, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"}, new Object[]{}));
                    b.add(new InsnNode(Opcodes.RETURN));
                    setBody(mh, b);
                    ch[0] = true;
                }
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "NAT:MobMixin");
        }

        // 2. FireflyGlowLayer — lazy ThreadLocal<PoseStack>
        {
            String rel = NAT + "/client/renderer/entity/layers/FireflyGlowLayer.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            if (findField(cn, "oalgo$poseStack") == null) {
                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$poseStack", "L" + THREAD_LOCAL + ";", null, null));
                MethodNode clinit = findMethod(cn, "<clinit>", "()V");
                if (clinit != null) {
                    for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n.getOpcode() == Opcodes.RETURN) {
                            InsnList add = new InsnList();
                            add.add(new TypeInsnNode(Opcodes.NEW, THREAD_LOCAL));
                            add.add(new InsnNode(Opcodes.DUP));
                            add.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, THREAD_LOCAL, "<init>", "()V", false));
                            add.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$poseStack", "L" + THREAD_LOCAL + ";"));
                            clinit.instructions.insertBefore(n, add);
                            break;
                        }
                    }
                }
                MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getPoseStack", "()L" + POSE_STACK + ";", null, null);
                LabelNode lRet = new LabelNode();
                InsnList hb = helper.instructions;
                hb.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$poseStack", "L" + THREAD_LOCAL + ";"));
                hb.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "get", "()Ljava/lang/Object;", false));
                hb.add(new TypeInsnNode(Opcodes.CHECKCAST, POSE_STACK));
                hb.add(new VarInsnNode(Opcodes.ASTORE, 0));
                hb.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hb.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
                hb.add(new TypeInsnNode(Opcodes.NEW, POSE_STACK));
                hb.add(new InsnNode(Opcodes.DUP));
                hb.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, POSE_STACK, "<init>", "()V", false));
                hb.add(new VarInsnNode(Opcodes.ASTORE, 0));
                hb.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$poseStack", "L" + THREAD_LOCAL + ";"));
                hb.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hb.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "set", "(Ljava/lang/Object;)V", false));
                hb.add(lRet);
                hb.add(fNew(new Object[]{POSE_STACK}, new Object[]{}));
                hb.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hb.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(helper);
                ch[0] = true;
            }
            MethodNode lam = null;
            for (MethodNode m : cn.methods) {
                if (m.name.equals("lambda$submitAnimated$0")) { lam = m; break; }
            }
            if (lam != null) {
                for (AbstractInsnNode n = lam.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(POSE_STACK)) {
                        AbstractInsnNode n1 = n.getNext();
                        AbstractInsnNode n2 = n1 != null ? n1.getNext() : null;
                        if (n1 != null && n1.getOpcode() == Opcodes.DUP
                            && n2 instanceof MethodInsnNode mi2 && mi2.owner.equals(POSE_STACK) && mi2.name.equals("<init>")) {
                            lam.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getPoseStack", "()L" + POSE_STACK + ";", false));
                            lam.instructions.remove(n1);
                            lam.instructions.remove(n2);
                            ch[0] = true;
                            break;
                        }
                    }
                }
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "NAT:FireflyGlowLayer");
        }

        // 3. AntHillFeature.buildHill — flag 3 -> 2
        {
            String rel = NAT + "/world/level/levelgen/feature/AntHillFeature.class";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve(rel)));
            boolean[] ch = {false};
            MethodNode m = findMethod(cn, "buildHill", "(L" + LEVEL_ACCESSOR + ";L" + BLOCK_POS + ";L" + RAND + ";[L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/Rotation;Ljava/util/UUID;)V");
            if (m != null) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(LEVEL_ACCESSOR) && mi.name.equals("setBlock")) {
                        AbstractInsnNode prev = n.getPrevious();
                        if (prev != null && prev.getOpcode() == Opcodes.ICONST_3) {
                            m.instructions.set(prev, new InsnNode(Opcodes.ICONST_2));
                            ch[0] = true;
                        }
                    }
                }
            }
            handleClassResult(rel, cn, ch[0], mode, outDir, missing, "NAT:AntHillFeature");
        }
    }

    static void handleClassResult(String rel, ClassNode cn, boolean changed, String mode, Path outDir, List<String> missing, String tag) throws Exception {
        if (mode.equals("check")) {
            if (changed) missing.add(tag);
            return;
        }
        if (changed) {
            byte[] bytes = writeAndVerify(cn);
            Path out = outDir.resolve(rel);
            Files.createDirectories(out.getParent());
            Files.write(out, bytes);
            System.out.println("PATCHED " + tag + " (" + bytes.length + "B)");
        }
    }

    public static void main(String[] args) throws Exception {
        String which = args[0]; // ac | am | nat
        String mode = args[1];  // check | apply
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        List<String> missing = new ArrayList<>();
        Map<String, byte[]> extra = new LinkedHashMap<>();
        if (which.equals("ac")) patchAC(inDir, outDir, mode, missing, extra);
        else if (which.equals("am")) patchAM(inDir, outDir, mode, missing, extra);
        else if (which.equals("nat")) patchNAT(inDir, outDir, mode, missing);
        else throw new IllegalArgumentException("Unknown target: " + which);

        for (Map.Entry<String, byte[]> e : extra.entrySet()) {
            Path p = outDir.resolve(e.getKey());
            Files.createDirectories(p.getParent());
            Files.write(p, e.getValue());
        }
        if (mode.equals("check")) {
            if (missing.isEmpty()) {
                System.out.println("ASM_OK " + which);
                System.exit(0);
            } else {
                System.out.println("ASM_MISSING " + which + ": " + String.join(", ", missing));
                System.exit(2);
            }
        }
        System.out.println("ASM_DONE " + which);
    }
}
"""

TARGET_CLASSES_BY_JAR = {
    AC_JAR: [
        "com/github/alexmodguy/alexscaves/mixin/client/CameraMixin.class",
        "com/github/alexmodguy/alexscaves/mixin/MultiNoiseBiomeSourceMixin.class",
        "com/github/alexmodguy/alexscaves/server/config/BiomeGenerationConfig.class",
        "com/github/alexmodguy/alexscaves/mixin/NaturalSpawnerMixin.class",
        "com/github/alexmodguy/alexscaves/server/level/biome/ACBiomeRarity.class",
        "com/github/alexthe666/citadel/server/entity/pathfinding/raycoms/Pathfinding.class",
        "com/github/alexthe666/citadel/server/entity/pathfinding/raycoms/Pathfinding$CitadelThreadFactory.class",
        "com/github/alexmodguy/alexscaves/mixin/client/BiomeAmbientSoundsHandlerMixin.class",
        "com/github/alexmodguy/alexscaves/server/entity/ai/RelicheirusPushTreesGoal.class",
        "com/github/alexmodguy/alexscaves/server/level/map/CaveBiomeMapWorldWorker.class",
        "com/github/alexmodguy/alexscaves/server/entity/ai/MobTargetItemGoal.class",
        "com/github/alexmodguy/alexscaves/server/entity/ai/NotorScanGoal.class",
        "com/github/alexmodguy/alexscaves/server/entity/util/MagnetUtil.class",
        "com/github/alexmodguy/alexscaves/server/level/feature/FillBiomeAboveFeature.class",
        "com/github/alexmodguy/alexscaves/server/level/structure/piece/AbstractCaveGenerationStructurePiece.class",
        "com/github/alexmodguy/alexscaves/OalgoOptAC.class",
        "com/github/alexmodguy/alexscaves/OalgoOptACClient.class",
    ],
    AM_JAR: [
        "com/github/alexthe666/alexsmobs/entity/ai/SmartClimbPathNavigator.class",
        "com/github/alexthe666/alexsmobs/citadel/server/entity/pathfinding/raycoms/Pathfinding.class",
        "com/github/alexthe666/alexsmobs/citadel/server/entity/pathfinding/raycoms/Pathfinding$CitadelThreadFactory.class",
        "com/github/alexthe666/alexsmobs/citadel/server/entity/pathfinding/raycoms/ChunkCache.class",
        "com/github/alexthe666/alexsmobs/entity/ai/CreatureAITargetItems.class",
        "com/github/alexthe666/alexsmobs/client/event/ClientEvents.class",
        "com/github/alexthe666/alexsmobs/mixin/client/EntityOutlineColorMixin.class",
        "com/github/alexthe666/alexsmobs/mixin/client/ClientLevelMixin.class",
        "com/github/alexthe666/alexsmobs/OalgoOptAM.class",
        "com/github/alexthe666/alexsmobs/OalgoOptAMClient.class",
    ],
    NAT_JAR: [
        "com/crispytwig/naturalist/mixin/MobMixin.class",
        "com/crispytwig/naturalist/client/renderer/entity/layers/FireflyGlowLayer.class",
        "com/crispytwig/naturalist/world/level/levelgen/feature/AntHillFeature.class",
    ],
}

SHORT_KEY = {AC_JAR: "ac", AM_JAR: "am", NAT_JAR: "nat"}
SOUNDS_NS = {AC_JAR: "alexscaves", NAT_JAR: "naturalist"}


def _downscale_icon_if_needed(png_bytes: bytes) -> tuple[bytes | None, str | None]:
    from PIL import Image
    with Image.open(io.BytesIO(png_bytes)) as im:
        w, h = im.size
        if w <= MAX_ICON_DIM and h <= MAX_ICON_DIM:
            return None, None
        rgba = im.convert("RGBA")
        # Preserve aspect ratio within MAX_ICON_DIM x MAX_ICON_DIM
        rgba.thumbnail((MAX_ICON_DIM, MAX_ICON_DIM), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        rgba.save(buf, format="PNG", optimize=True)
        out = buf.getvalue()
        return out, f"naturalist.png {w}x{h} ({len(png_bytes)}B) -> {rgba.size[0]}x{rgba.size[1]} ({len(out)}B)"


def _plan_assets(jar_name: str, jar_path: Path) -> tuple[dict[str, bytes], set[str], list[str]]:
    repl: dict[str, bytes] = {}
    removes: set[str] = set()
    notes: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())

        # A1: Downscale naturalist.png
        if jar_name == NAT_JAR and "naturalist.png" in names:
            raw = z.read("naturalist.png")
            new_png, msg = _downscale_icon_if_needed(raw)
            if new_png is not None and msg is not None:
                repl["naturalist.png"] = new_png
                notes.append(msg)

        # A6: Remove unreferenced oversized mod icons (verify zero refs first)
        for icon in UNREF_ICONS.get(jar_name, ()):
            if icon in names:
                needle = icon.encode("utf-8")
                referenced = any(
                    n.endswith((".toml", ".json", ".class")) and needle in z.read(n)
                    for n in names
                )
                if not referenced:
                    removes.add(icon)
                    notes.append(f"remove unref icon {icon}")

        # A5: Strip dead org/jcodec/** & net/sourceforge/jaad/** (preserving 5 JAAD w4_mod13 classes)
        if jar_name == AC_JAR:
            dead = [
                n for n in names
                if (n.startswith("org/jcodec/") or n.startswith("net/sourceforge/jaad/"))
                and n not in KEEP_JAAD_CLASSES
            ]
            if dead:
                removes.update(dead)
                notes.append(f"remove {len(dead)} dead jcodec/jaad entries (kept 5 JAAD classes for w4_mod13)")

        # A2 & A3: sounds.json stream:true + lossless SHA-1 OGG dedup
        ns = SOUNDS_NS.get(jar_name)
        sjson_path = f"assets/{ns}/sounds.json" if ns else None
        if ns and sjson_path in names:
            orig_bytes = z.read(sjson_path)
            sj = json.loads(orig_bytes.decode("utf-8"))
            sj_dirty = False
            ogg_sizes = {i.filename: i.file_size for i in z.infolist() if i.filename.endswith(".ogg")}

            # A2: stream=true on large OGGs (>=150KB) in AlexsCaves
            streamed_added = 0
            if jar_name == AC_JAR:
                for evt, obj in sj.items():
                    sounds = obj.get("sounds")
                    if not isinstance(sounds, list):
                        continue
                    for idx, s in enumerate(sounds):
                        if isinstance(s, str):
                            sname = s
                            is_stream = False
                        elif isinstance(s, dict):
                            sname = s.get("name", "")
                            is_stream = bool(s.get("stream", False))
                        else:
                            continue
                        if is_stream:
                            continue
                        rel = sname.split(":", 1)[-1]
                        if f"assets/{ns}/sounds/{rel}.ogg" in ogg_sizes and ogg_sizes[f"assets/{ns}/sounds/{rel}.ogg"] >= STREAM_SIZE_THRESHOLD:
                            if isinstance(s, str):
                                sounds[idx] = {"name": s, "stream": True}
                            else:
                                s["stream"] = True
                            streamed_added += 1
                            sj_dirty = True
                if streamed_added:
                    notes.append(f"sounds.json stream:true added on {streamed_added} OGG entries (>=150KB)")

            # A3: Lossless SHA-1 OGG dedup
            hmap: dict[str, list[str]] = defaultdict(list)
            for info in z.infolist():
                fn = info.filename
                if fn.startswith(f"assets/{ns}/sounds/") and fn.endswith(".ogg") and info.file_size >= 1024:
                    hmap[hashlib.sha1(z.read(fn)).hexdigest()].append(fn)
            alias_map: dict[str, str] = {}
            for grp in hmap.values():
                if len(grp) > 1:
                    grp.sort()
                    canon = grp[0]
                    canon_id = f"{ns}:{canon.split('/sounds/', 1)[1][:-4]}"
                    for dup in grp[1:]:
                        dup_rel = dup.split("/sounds/", 1)[1][:-4]
                        alias_map[dup_rel] = canon_id
            if alias_map:
                # Safety: skip any dup referenced directly by .class or other .json
                cls_blobs = [z.read(n) for n in names if n.endswith(".class")]
                json_blobs = [z.read(n) for n in names if n.endswith(".json") and n != sjson_path]
                safe_alias: dict[str, str] = {}
                for dup_rel, canon_id in alias_map.items():
                    nb = dup_rel.encode("utf-8")
                    if any(nb in b for b in cls_blobs) or any(nb in b for b in json_blobs):
                        continue
                    safe_alias[dup_rel] = canon_id
                if safe_alias:
                    for evt, obj in sj.items():
                        sounds = obj.get("sounds")
                        if not isinstance(sounds, list):
                            continue
                        for idx, s in enumerate(sounds):
                            sname = s if isinstance(s, str) else (s.get("name", "") if isinstance(s, dict) else "")
                            if ":" in sname:
                                sns, srel = sname.split(":", 1)
                                if sns != ns:
                                    continue
                            else:
                                srel = sname
                            if srel in safe_alias:
                                if isinstance(s, str):
                                    sounds[idx] = safe_alias[srel]
                                else:
                                    s["name"] = safe_alias[srel]
                                sj_dirty = True
                    # Remove duplicate files only if no remaining sound entry references them
                    still_used: set[str] = set()
                    for obj in sj.values():
                        for s in obj.get("sounds", []):
                            sname = s if isinstance(s, str) else (s.get("name", "") if isinstance(s, dict) else "")
                            srel = sname.split(":", 1)[-1] if ":" in sname else sname
                            still_used.add(srel)
                    removed_oggs = 0
                    for dup_rel in safe_alias:
                        if dup_rel not in still_used:
                            p = f"assets/{ns}/sounds/{dup_rel}.ogg"
                            if p in names:
                                removes.add(p)
                                removed_oggs += 1
                    if removed_oggs:
                        notes.append(f"deduped {removed_oggs} duplicate OGG files via sounds.json")

            if sj_dirty:
                repl[sjson_path] = json.dumps(sj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    return repl, removes, notes


def _compile_helper(asm_dir: Path | None, work_dir: Path) -> tuple[str, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_cp = os.pathsep.join(str(p) for p in find_asm_jars(asm_dir))
    src = work_dir / "PatchOptAlexNat.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(work_dir), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
    return java, asm_cp + os.pathsep + str(work_dir)


def _rewrite_jar(src_jar: Path, dst_jar: Path, repl: dict[str, bytes], removes: set[str]) -> None:
    tmp_path = dst_jar.with_name(dst_jar.name + ".opt.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(src_jar, "r") as zin, zipfile.ZipFile(tmp_path, "w", allowZip64=True) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                if fn in seen or fn in removes or is_signature_entry(fn):
                    continue
                seen.add(fn)
                data = repl.get(fn)
                if data is None:
                    data = zin.read(fn)
                    dt = info.date_time
                else:
                    dt = FIXED_TIME
                zi = zipfile.ZipInfo(fn, date_time=dt)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.extra = b"" if fn in repl else info.extra
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    if zi.compress_type == zipfile.ZIP_STORED:
                        zi.file_size = len(data)
                        zi.compress_size = len(data)
                        zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
            # Append newly generated classes in deterministic sorted order
            for fn in sorted(repl.keys()):
                if fn in seen or fn in removes:
                    continue
                seen.add(fn)
                data = repl[fn]
                zi = zipfile.ZipInfo(fn, date_time=FIXED_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP after rewrite: {bad}")
        os.replace(tmp_path, dst_jar)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _run_jar(jar_name: str, jar_path: Path, mode: str, java: str, cp: str, work_dir: Path) -> tuple[bool, list[str]]:
    asset_repl, asset_rem, asset_notes = _plan_assets(jar_name, jar_path)
    sub = work_dir / SHORT_KEY[jar_name]
    in_dir = sub / "in"
    out_dir = sub / "out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for rel in TARGET_CLASSES_BY_JAR[jar_name]:
            if rel in names:
                p = in_dir / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(z.read(rel))

    r = subprocess.run(
        [java, "-cp", cp, "PatchOptAlexNat", SHORT_KEY[jar_name], mode, str(in_dir), str(out_dir)],
        capture_output=True, text=True,
    )
    if mode == "check":
        ok = (r.returncode == 0) and (not asset_notes)
        msgs = list(asset_notes)
        if r.returncode != 0:
            msgs.append((r.stdout + r.stderr).strip())
        return ok, msgs

    if r.returncode != 0:
        raise RuntimeError(f"ASM apply failed on {jar_name}:\n{r.stdout}\n{r.stderr}")

    repl = dict(asset_repl)
    for rel in TARGET_CLASSES_BY_JAR[jar_name]:
        p = out_dir / rel
        if p.exists():
            repl[rel] = p.read_bytes()

    msgs = list(asset_notes)
    if r.stdout.strip():
        msgs.extend(l for l in r.stdout.strip().splitlines() if l.startswith("PATCHED "))

    if repl or asset_rem:
        before = jar_path.stat().st_size
        _rewrite_jar(jar_path, jar_path, repl, asset_rem)
        after = jar_path.stat().st_size
        msgs.append(f"size {before:,} -> {after:,} B ({after - before:+,} B), sha256={sha256_file(jar_path)[:16]}")
    return True, msgs


def main() -> int:
    ap = argparse.ArgumentParser(description="Slice 5 optimizer for AlexsCaves, AlexsMobs, and naturalist (MC 26.4).")
    mg = ap.add_mutually_exclusive_group(required=True)
    mg.add_argument("--check", action="store_true")
    mg.add_argument("--apply", action="store_true")
    ap.add_argument("--mods", type=Path, default=DEFAULT_MODS_DIR)
    ap.add_argument("--asm-dir", type=Path, default=None)
    args = ap.parse_args()

    mods_dir: Path = args.mods.resolve()
    mode = "check" if args.check else "apply"
    targets = [(j, mods_dir / j) for j in (AC_JAR, AM_JAR, NAT_JAR) if (mods_dir / j).is_file()]
    if not targets:
        print(f"No Slice 5 JARs found in {mods_dir}", file=sys.stderr)
        return 1

    all_ok = True
    with tempfile.TemporaryDirectory(prefix="opt_alex_nat_") as td:
        work = Path(td)
        java, cp = _compile_helper(args.asm_dir, work)
        for jname, jpath in targets:
            ok, msgs = _run_jar(jname, jpath, mode, java, cp, work)
            print(f"[{mode.upper()}] {jname}: {'OK' if ok else 'NEEDS_PATCH'}")
            for msg in msgs:
                print(f"  - {msg}")
            if not ok:
                all_ok = False
    return 0 if all_ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
