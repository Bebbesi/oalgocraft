#!/usr/bin/env python3
"""Unified Phase B optimization & bugfix patcher for mob/boss/worldgen suites (MC 26.4 / Java 25).

Targets 7 JARs (strictly opt-in via --mods <dir>):
  1. mowziesmobs-26.4-1.8.2.jar
     - Remove 4 unconditional System.out.println calls (ModelSculptor x2, KeyTrack x1, AbilityData x1)
     - EntityUmvuthanaCrane$TeleportToSafeSpotGoal: per-tick cached EntityUmvuthi list (50 scans -> 1)
     - BaseProcessor.processBlock: stateless local ChunkAccess cache inside downward pillar loop
     (Deliberately keeps *.json.json untouched until GeckoLib reload verification; zero lossy audio.)
  2. arphex-26.4.jar
     - Strip 164 CRC-identical dead legacy assets/arphex/{animations,geo}/** duplicates (-9.21 MB unpacked)
       and stray .psd file (verified GeckoLib 5.x only scans geckolib/{animations,models}/)
     - FunnelWebOnTickUpdateProcedure: reuse Player.class on 2nd scan instead of scanning all Entity.class
     - ChaosGauntletHeldProcedure: skip redundant CompoundTag.putDouble writes when value unchanged
     - NearestBlockEntities.find: clamp max search radius 512.0 -> 128.0 blocks (4,225 -> 289 chunks)
     - Remove 8 unconditional System.out.println calls (AnimationGroundSupport x7, BackpedalFromTargetGoal x1)
     - ArphexModEntities: clamp clientTrackingRange in CHUNKS (>=120 -> 16, 20..119 -> 10) and
       updateInterval 1 -> 3 for non-MISC (CREATURE/MONSTER) mobs
  3. macabre-26.4.jar
     - Strip dead assets/macabre/textures/screens/skybox.png (1,078 KB) & block/sunmacabre.png (433 KB)
     - GumbombprojProjectileHitsBlockProcedure: replace 32 stream().sorted().findFirst().orElse(null)
       chains with single-pass O(N) zero-Stream oalgo$firstMin helper
     - MacabreGrassSpread: hasChunkAt guard on getBlockState/covered + flag-2 setBlock (no border loads/cascades)
     - MassGrassBlock + 10 sibling plant blocks: MutableBlockPos downward counter (0 BlockPos allocs/tick)
     - MacabreModEntities: clamp clientTrackingRange in CHUNKS (128 -> 16, 64 -> 10) and
       updateInterval 1 -> 3 for non-MISC (CREATURE/MONSTER) mobs
  4. friendsandfoes-neoforge-5.0.7+mc26.4.jar
     - GlareLocateDarkSpotTask.findDarkSpots: stride-2 MutableBlockPos + cached hasChunk + early cap 16
     - WildfireShockwaveAttackTask.tick: fire spawnShockwaveParticles max 1x/tick (hoist out of entity loop)
     - CitadelBottomProcessor.processBlock: stateless local ChunkAccess cache inside downward pillar loop
  5. IceAndFire-Suite-26.4.jar
     - WorldGenDragonCave: stride-4 heightmap sampling (400 -> 25 calls) + WorldGenRegion.isWithinWriteZone
       guard on all 6 setBlock sites
     - RenderChain.render: throttle both per-frame LOGGER.warn calls to 1 per 5,000 ms
     - IafEntityRegistry: drop dead sipush 256 overrides and clamp remaining clientTrackingRange 128 -> 16 chunks
  6. Cataclysm-Suite-26.4.jar
     - assets/cataclysm/sounds.json: fix black_hole_loop -> cataclysm:entity/black_hole_loop
     - MixinUtils.isPositionInTaggedStructure: guard WorldGenRegion.getChunk with hasChunk check
     - Death_Laser_Beam_Entity.tick: per-tick cached EventHooks.canEntityGrief helper
  7. BOMD-Suite-26.4.jar
     - GauntletStructureRepair, LichStructureRepair, ObsidilithStructureRepair, BlossomAction:
       replace flag-3 setBlockAndUpdate with flag-2 setBlock(pos, state, 2)
     - LevitationBlockEntity.tick: unroll [minX,maxX]/[minZ,maxZ] loops onto primitives (0 boxing/List.of/Iterator)

Invariants:
  - OW2 ASM 9.x, ClassWriter(cr, COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES / EXPAND_FRAMES)
  - Explicit StackMapTable frames on every inserted/replaced branch target
  - Built-in CheckClassAdapter + BasicVerifier on every transformed class
  - Preserves ZIP_STORED on META-INF/jarjar/*.jar, strips .SF/.RSA/.DSA/.EC, atomic replace
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

MARKER = "oalgo$optMobsBosses264"
MARKER_BYTES = MARKER.encode("utf-8")

JAR_LIST = (
    "mowziesmobs-26.4-1.8.2.jar",
    "arphex-26.4.jar",
    "macabre-26.4.jar",
    "friendsandfoes-neoforge-5.0.7+mc26.4.jar",
    "IceAndFire-Suite-26.4.jar",
    "Cataclysm-Suite-26.4.jar",
    "BOMD-Suite-26.4.jar",
)

MACABRE_PLANT_BLOCKS = [
    "com/curseforge/macabre/block/BigveinBlock.class",
    "com/curseforge/macabre/block/Do8Block.class",
    "com/curseforge/macabre/block/DoombloomBlock.class",
    "com/curseforge/macabre/block/EmptyEyeveinBlock.class",
    "com/curseforge/macabre/block/EyeveinBlock.class",
    "com/curseforge/macabre/block/GloomdoomBlock.class",
    "com/curseforge/macabre/block/MassGrassBlock.class",
    "com/curseforge/macabre/block/MortemGrowthBlock.class",
    "com/curseforge/macabre/block/OxygenThiefsBlock.class",
    "com/curseforge/macabre/block/SpineBlock.class",
    "com/curseforge/macabre/block/ThornTopBlock.class",
]

DEAD_MACABRE_ENTRIES = (
    "assets/macabre/textures/screens/skybox.png",
    "assets/macabre/textures/block/sunmacabre.png",
)

MARKER_CLASSES: dict[str, list[str]] = {
    "mowziesmobs-26.4-1.8.2.jar": [
        "com/bobmowzie/mowziesmobs/client/model/entity/ModelSculptor.class",
        "com/bobmowzie/mowziesmobs/client/particle/util/ParticleComponent$KeyTrack.class",
        "com/bobmowzie/mowziesmobs/server/capability/AbilityData.class",
        "com/bobmowzie/mowziesmobs/server/entity/umvuthana/EntityUmvuthanaCrane$TeleportToSafeSpotGoal.class",
        "com/bobmowzie/mowziesmobs/server/world/feature/structure/processor/BaseProcessor.class",
    ],
    "arphex-26.4.jar": [
        "net/arphex/procedures/FunnelWebOnTickUpdateProcedure.class",
        "net/arphex/procedures/ChaosGauntletHeldProcedure.class",
        "net/arphex/client/renderer/NearestBlockEntities.class",
        "net/arphex/client/renderer/AnimationGroundSupport.class",
        "net/arphex/entity/ai/BackpedalFromTargetGoal.class",
        "net/arphex/init/ArphexModEntities.class",
        "net/arphex/extras/client/ExtraItemGlint.class",
    ],
    "macabre-26.4.jar": [
        "com/curseforge/macabre/procedures/GumbombprojProjectileHitsBlockProcedure.class",
        "com/curseforge/macabrefix/MacabreGrassSpread.class",
        "com/curseforge/macabre/init/MacabreModEntities.class",
        *MACABRE_PLANT_BLOCKS,
    ],
    "friendsandfoes-neoforge-5.0.7+mc26.4.jar": [
        "com/faboslav/friendsandfoes/common/entity/ai/brain/task/glare/GlareLocateDarkSpotTask.class",
        "com/faboslav/friendsandfoes/common/entity/ai/brain/task/wildfire/WildfireShockwaveAttackTask.class",
        "com/faboslav/friendsandfoes/common/world/processor/CitadelBottomProcessor.class",
    ],
    "IceAndFire-Suite-26.4.jar": [
        "com/github/alexthe666/iceandfire/world/gen/WorldGenDragonCave.class",
        "com/github/alexthe666/iceandfire/client/render/entity/RenderChain.class",
        "com/github/alexthe666/iceandfire/entity/IafEntityRegistry.class",
        "com/github/alexthe666/iceandfire/client/render/entity/RenderDragonSkull.class",
        "com/github/alexthe666/iceandfire/client/render/IafBufferSource$Recorder.class",
    ],
    "Cataclysm-Suite-26.4.jar": [
        "com/github/L_Ender/cataclysm/util/MixinUtils.class",
        "com/github/L_Ender/cataclysm/entity/projectile/Death_Laser_Beam_Entity.class",
    ],
    "BOMD-Suite-26.4.jar": [
        "com/cerbon/bosses_of_mass_destruction/structure/structure_repair/GauntletStructureRepair.class",
        "com/cerbon/bosses_of_mass_destruction/structure/structure_repair/LichStructureRepair.class",
        "com/cerbon/bosses_of_mass_destruction/structure/structure_repair/ObsidilithStructureRepair.class",
        "com/cerbon/bosses_of_mass_destruction/entity/custom/void_blossom/BlossomAction.class",
        "com/cerbon/bosses_of_mass_destruction/block/custom/LevitationBlockEntity.class",
    ],
}

JAVA_TRANSFORMER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class OptMobsBossesTransformer implements Opcodes {
    private static final String MARKER = "oalgo$optMobsBosses264";

    // Common descriptors
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String LEVEL_ACC = "net/minecraft/world/level/LevelAccessor";
    private static final String LEVEL_READER = "net/minecraft/world/level/LevelReader";
    private static final String WGR = "net/minecraft/server/level/WorldGenRegion";
    private static final String CHUNK_ACCESS = "net/minecraft/world/level/chunk/ChunkAccess";
    private static final String CHUNK_STATUS = "net/minecraft/world/level/chunk/status/ChunkStatus";
    private static final String BP = "net/minecraft/core/BlockPos";
    private static final String MBP = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String BS = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    private static final String DIR = "net/minecraft/core/Direction";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String AABB = "net/minecraft/world/phys/AABB";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String TAG = "net/minecraft/nbt/CompoundTag";
    private static final String RAND = "net/minecraft/util/RandomSource";
    private static final String LIGHT = "net/minecraft/world/level/LightLayer";
    private static final String ET_BUILDER = "net/minecraft/world/entity/EntityType$Builder";
    private static final String MOB_CAT = "net/minecraft/world/entity/MobCategory";

    public static void main(String[] args) throws Exception {
        String jarId = args[0];
        String className = args[1];
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (hasField(cn, MARKER)) {
            Files.write(outPath, raw);
            System.out.println("SKIP_ALREADY " + className);
            return;
        }

        int edits = dispatch(jarId, className, cn);
        if (edits == 0) {
            throw new IllegalStateException("Zero edits applied to " + jarId + " :: " + className);
        }
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", null, Integer.valueOf(1)));

        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        verifyClass(out, className);
        Files.write(outPath, out);
        System.out.println("PATCHED " + className + " edits=" + edits);
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return m;
        }
        return null;
    }

    private static void verifyClass(byte[] bytes, String className) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode check = new ClassNode();
        cr.accept(new CheckClassAdapter(check, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : check.methods) {
            if (mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + className + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && (p.getType() == AbstractInsnNode.LABEL || p.getType() == AbstractInsnNode.LINE || p.getType() == AbstractInsnNode.FRAME)) {
            p = p.getPrevious();
        }
        return p;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getNext();
        while (p != null && (p.getType() == AbstractInsnNode.LABEL || p.getType() == AbstractInsnNode.LINE || p.getType() == AbstractInsnNode.FRAME)) {
            p = p.getNext();
        }
        return p;
    }

    private static Integer getIntConst(AbstractInsnNode n) {
        if (n == null) return null;
        int op = n.getOpcode();
        if (op >= ICONST_M1 && op <= ICONST_5) return Integer.valueOf(op - ICONST_0);
        if (op == BIPUSH || op == SIPUSH) return Integer.valueOf(((IntInsnNode) n).operand);
        if (op == LDC && ((LdcInsnNode) n).cst instanceof Integer iv) return iv;
        return null;
    }

    private static AbstractInsnNode makeIntConst(int v) {
        if (v >= -1 && v <= 5) return new InsnNode(ICONST_0 + v);
        if (v >= Byte.MIN_VALUE && v <= Byte.MAX_VALUE) return new IntInsnNode(BIPUSH, v);
        if (v >= Short.MIN_VALUE && v <= Short.MAX_VALUE) return new IntInsnNode(SIPUSH, v);
        return new LdcInsnNode(Integer.valueOf(v));
    }

    private static int replacePrintlnWithPop2(ClassNode cn, String methodName) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            if (methodName != null && !methodName.equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi
                        && "java/io/PrintStream".equals(mi.owner)
                        && "println".equals(mi.name)
                        && "(Ljava/lang/String;)V".equals(mi.desc)) {
                    mn.instructions.set(n, new InsnNode(POP2));
                    count++;
                }
                n = next;
            }
        }
        return count;
    }

    private static int dispatch(String jarId, String cls, ClassNode cn) {
        return switch (jarId) {
            case "mowziesmobs" -> patchMowzies(cls, cn);
            case "arphex" -> patchArphex(cls, cn);
            case "macabre" -> patchMacabre(cls, cn);
            case "friendsandfoes" -> patchFriendsAndFoes(cls, cn);
            case "iceandfire" -> patchIceAndFire(cls, cn);
            case "cataclysm" -> patchCataclysm(cls, cn);
            case "bomd" -> patchBomd(cls, cn);
            default -> throw new IllegalArgumentException("Unknown jarId: " + jarId);
        };
    }

    // =========================================================================
    // 1. MOWZIESMOBS
    // =========================================================================
    private static int patchMowzies(String cls, ClassNode cn) {
        if (cls.endsWith("ModelSculptor.class")) {
            return replacePrintlnWithPop2(cn, "gauntletVisibility");
        }
        if (cls.endsWith("ParticleComponent$KeyTrack.class")) {
            return replacePrintlnWithPop2(cn, "<init>");
        }
        if (cls.endsWith("AbilityData.class")) {
            return replacePrintlnWithPop2(cn, "activateAbility");
        }
        if (cls.endsWith("EntityUmvuthanaCrane$TeleportToSafeSpotGoal.class")) {
            return patchUmvuthanaTeleport(cn);
        }
        if (cls.endsWith("BaseProcessor.class")) {
            return patchMowziesBaseProcessor(cn);
        }
        return 0;
    }

    private static int patchUmvuthanaTeleport(ClassNode cn) {
        String goal = cn.name;
        String umvuthi = "com/bobmowzie/mowziesmobs/server/entity/umvuthana/EntityUmvuthi";
        if (!hasField(cn, "oalgo$umvuthiTick")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC, "oalgo$umvuthiTick", "J", null, null));
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC, "oalgo$umvuthis", "Ljava/util/List;", null, null));
        }
        MethodNode m = findMethod(cn, "findTeleportLocation", "()Z");
        if (m == null) return 0;
        int edits = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi
                    && LEVEL.equals(mi.owner)
                    && "getEntitiesOfClass".equals(mi.name)
                    && "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;".equals(mi.desc)) {
                InsnList call = new InsnList();
                // Stack: Level, Class, AABB -> pass goal ref as extra arg via static helper after swap?
                // Even simpler: save args inside helper? No, insert ALOAD 0 before Level? Just use helper taking (Level, Class, AABB, Goal)
                // Insert ALOAD 0 right before invokevirtual, so stack is Level, Class, AABB, Goal!
                m.instructions.insertBefore(n, new VarInsnNode(ALOAD, 0));
                m.instructions.set(n, new MethodInsnNode(
                    INVOKESTATIC, goal, "oalgo$getNearbyUmvuthi",
                    "(L" + LEVEL + ";Ljava/lang/Class;L" + AABB + ";L" + goal + ";)Ljava/util/List;", false
                ));
                edits++;
            }
            n = next;
        }
        if (edits > 0 && !hasMethod(cn, "oalgo$getNearbyUmvuthi", "(L" + LEVEL + ";Ljava/lang/Class;L" + AABB + ";L" + goal + ";)Ljava/util/List;")) {
            MethodNode h = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$getNearbyUmvuthi",
                "(L" + LEVEL + ";Ljava/lang/Class;L" + AABB + ";L" + goal + ";)Ljava/util/List;",
                null, null
            );
            // args: 0=level, 1=cls, 2=box, 3=goal
            // locals: 4..5=now (long), 6=list, 7=it, 8=e
            Label lFetch = new Label();
            Label lHave = new Label();
            Label lLoop = new Label();
            Label lEmpty = new Label();
            h.visitCode();
            h.visitVarInsn(ALOAD, 0);
            h.visitMethodInsn(INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false);
            h.visitVarInsn(LSTORE, 4);
            h.visitVarInsn(ALOAD, 3);
            h.visitFieldInsn(GETFIELD, goal, "oalgo$umvuthis", "Ljava/util/List;");
            h.visitVarInsn(ASTORE, 6);
            h.visitVarInsn(ALOAD, 6);
            h.visitJumpInsn(IFNULL, lFetch);
            h.visitVarInsn(ALOAD, 3);
            h.visitFieldInsn(GETFIELD, goal, "oalgo$umvuthiTick", "J");
            h.visitVarInsn(LLOAD, 4);
            h.visitInsn(LCMP);
            h.visitJumpInsn(IFEQ, lHave);

            h.visitLabel(lFetch);
            h.visitFrame(F_FULL, 6, new Object[]{LEVEL, "java/lang/Class", AABB, goal, LONG, "java/util/List"}, 0, new Object[]{});
            h.visitVarInsn(ALOAD, 0);
            h.visitVarInsn(ALOAD, 1);
            h.visitVarInsn(ALOAD, 2);
            h.visitLdcInsn(Double.valueOf(36.0d));
            h.visitMethodInsn(INVOKEVIRTUAL, AABB, "inflate", "(D)L" + AABB + ";", false);
            h.visitMethodInsn(INVOKEVIRTUAL, LEVEL, "getEntitiesOfClass", "(Ljava/lang/Class;L" + AABB + ";)Ljava/util/List;", false);
            h.visitVarInsn(ASTORE, 6);
            h.visitVarInsn(ALOAD, 3);
            h.visitVarInsn(ALOAD, 6);
            h.visitFieldInsn(PUTFIELD, goal, "oalgo$umvuthis", "Ljava/util/List;");
            h.visitVarInsn(ALOAD, 3);
            h.visitVarInsn(LLOAD, 4);
            h.visitFieldInsn(PUTFIELD, goal, "oalgo$umvuthiTick", "J");

            h.visitLabel(lHave);
            h.visitFrame(F_FULL, 6, new Object[]{LEVEL, "java/lang/Class", AABB, goal, LONG, "java/util/List"}, 0, new Object[]{});
            h.visitVarInsn(ALOAD, 6);
            h.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true);
            h.visitJumpInsn(IFEQ, lLoop);
            h.visitVarInsn(ALOAD, 6);
            h.visitInsn(ARETURN);

            h.visitLabel(lLoop);
            h.visitFrame(F_FULL, 6, new Object[]{LEVEL, "java/lang/Class", AABB, goal, LONG, "java/util/List"}, 0, new Object[]{});
            h.visitVarInsn(ALOAD, 6);
            h.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
            h.visitVarInsn(ASTORE, 7);
            Label lIter = new Label();
            h.visitLabel(lIter);
            h.visitFrame(F_FULL, 7, new Object[]{LEVEL, "java/lang/Class", AABB, goal, LONG, "java/util/List", "java/util/Iterator"}, 0, new Object[]{});
            h.visitVarInsn(ALOAD, 7);
            h.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
            h.visitJumpInsn(IFEQ, lEmpty);
            h.visitVarInsn(ALOAD, 7);
            h.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
            h.visitTypeInsn(CHECKCAST, ENTITY);
            h.visitVarInsn(ASTORE, 8);
            h.visitVarInsn(ALOAD, 8);
            h.visitMethodInsn(INVOKEVIRTUAL, ENTITY, "getBoundingBox", "()L" + AABB + ";", false);
            h.visitVarInsn(ALOAD, 2);
            h.visitMethodInsn(INVOKEVIRTUAL, AABB, "intersects", "(L" + AABB + ";)Z", false);
            h.visitJumpInsn(IFEQ, lIter);
            // Return singleton list so caller's .isEmpty() returns false without allocating when clear
            h.visitVarInsn(ALOAD, 8);
            h.visitMethodInsn(INVOKESTATIC, "java/util/Collections", "singletonList", "(Ljava/lang/Object;)Ljava/util/List;", false);
            h.visitInsn(ARETURN);

            h.visitLabel(lEmpty);
            h.visitFrame(F_FULL, 7, new Object[]{LEVEL, "java/lang/Class", AABB, goal, LONG, "java/util/List", "java/util/Iterator"}, 0, new Object[]{});
            h.visitMethodInsn(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false);
            h.visitInsn(ARETURN);
            h.visitMaxs(0, 0);
            h.visitEnd();
            cn.methods.add(h);
        }
        return edits;
    }

    private static int patchMowziesBaseProcessor(ClassNode cn) {
        String bp = cn.name;
        MethodNode m = findMethod(cn, "processBlock", null);
        if (m == null) return 0;
        // Replace the downward while-loop starting at ALOAD 8; getY(); ... ending at GOTO back to it (just before ALOAD 5; ARETURN)
        // Find getChunk call inside processBlock and replace the whole loop safely
        AbstractInsnNode loopStart = null;
        AbstractInsnNode loopBack = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && LEVEL_READER.equals(mi.owner) && "getChunk".equals(mi.name)) {
                // Walk back to the LabelNode targeted by a backward JumpInsnNode
                for (AbstractInsnNode b = n; b != null; b = b.getPrevious()) {
                    if (b instanceof LabelNode ln) {
                        for (AbstractInsnNode f = n; f != null; f = f.getNext()) {
                            if (f instanceof JumpInsnNode ji && ji.getOpcode() == GOTO && ji.label == ln) {
                                loopStart = ln;
                                loopBack = ji;
                                break;
                            }
                        }
                        if (loopStart != null) break;
                    }
                }
                break;
            }
        }
        if (loopStart == null || loopBack == null) return 0;
        AbstractInsnNode afterLoop = loopBack.getNext();
        while (afterLoop != null && afterLoop.getType() == AbstractInsnNode.LINE) afterLoop = afterLoop.getNext();
        if (!(afterLoop instanceof LabelNode afterLbl)) return 0;
        // Remove all instructions strictly between loopStart and afterLbl (removes stale F_APPEND frame inside loopStart)
        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new VarInsnNode(ALOAD, 1));
        call.add(new VarInsnNode(ALOAD, 8));
        call.add(new VarInsnNode(ALOAD, 9));
        call.add(new VarInsnNode(ALOAD, 10));
        call.add(new MethodInsnNode(
            INVOKESTATIC, bp, "oalgo$fillColumnDown",
            "(L" + bp + ";L" + LEVEL_READER + ";L" + MBP + ";L" + BS + ";L" + RAND + ";)V", false
        ));
        AbstractInsnNode cur = loopStart.getNext();
        while (cur != null && cur != afterLbl) {
            AbstractInsnNode nxt = cur.getNext();
            m.instructions.remove(cur);
            cur = nxt;
        }
        m.instructions.insert(loopStart, call);
        // Fix stale F_CHOP(3) at afterLbl -> F_SAME (since loop-head F_APPEND(3) was removed, previous frame is entry 0..7)
        AbstractInsnNode afterFrame = afterLbl.getNext();
        while (afterFrame != null && afterFrame.getType() == AbstractInsnNode.LINE) afterFrame = afterFrame.getNext();
        if (afterFrame instanceof FrameNode fn && fn.type == F_CHOP) {
            m.instructions.set(afterFrame, new FrameNode(F_SAME, 0, null, 0, null));
        }

        // Emit stateless local ChunkAccess helper
        MethodNode h = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$fillColumnDown",
            "(L" + bp + ";L" + LEVEL_READER + ";L" + MBP + ";L" + BS + ";L" + RAND + ";)V",
            null, null
        );
        // 0=proc, 1=level, 2=mpos, 3=state, 4=rand, 5=minY, 6=maxY, 7=chunk
        Label lLoop = new Label();
        Label lDone = new Label();
        h.visitCode();
        h.visitVarInsn(ALOAD, 1);
        h.visitMethodInsn(INVOKEINTERFACE, LEVEL_READER, "getMinY", "()I", true);
        h.visitVarInsn(ISTORE, 5);
        h.visitVarInsn(ALOAD, 1);
        h.visitMethodInsn(INVOKEINTERFACE, LEVEL_READER, "getMaxY", "()I", true);
        h.visitVarInsn(ISTORE, 6);
        h.visitVarInsn(ALOAD, 1);
        h.visitVarInsn(ALOAD, 2);
        h.visitMethodInsn(INVOKEINTERFACE, LEVEL_READER, "getChunk", "(L" + BP + ";)L" + CHUNK_ACCESS + ";", true);
        h.visitVarInsn(ASTORE, 7);

        h.visitLabel(lLoop);
        h.visitFrame(F_FULL, 8, new Object[]{bp, LEVEL_READER, MBP, BS, RAND, INTEGER, INTEGER, CHUNK_ACCESS}, 0, new Object[]{});
        h.visitVarInsn(ALOAD, 2);
        h.visitMethodInsn(INVOKEVIRTUAL, MBP, "getY", "()I", false);
        h.visitVarInsn(ILOAD, 5);
        h.visitJumpInsn(IF_ICMPLE, lDone);
        h.visitVarInsn(ALOAD, 2);
        h.visitMethodInsn(INVOKEVIRTUAL, MBP, "getY", "()I", false);
        h.visitVarInsn(ILOAD, 6);
        h.visitJumpInsn(IF_ICMPGE, lDone);
        h.visitVarInsn(ALOAD, 3);
        h.visitMethodInsn(INVOKEVIRTUAL, BS, "isSolid", "()Z", false);
        h.visitJumpInsn(IFNE, lDone);
        h.visitVarInsn(ALOAD, 7);
        h.visitVarInsn(ALOAD, 2);
        h.visitVarInsn(ALOAD, 0);
        h.visitVarInsn(ALOAD, 4);
        h.visitMethodInsn(INVOKEVIRTUAL, bp, "chooseRandomState", "(L" + RAND + ";)L" + BS + ";", false);
        h.visitMethodInsn(INVOKEVIRTUAL, CHUNK_ACCESS, "setBlockState", "(L" + BP + ";L" + BS + ";)L" + BS + ";", false);
        h.visitInsn(POP);
        h.visitVarInsn(ALOAD, 2);
        h.visitFieldInsn(GETSTATIC, DIR, "DOWN", "L" + DIR + ";");
        h.visitMethodInsn(INVOKEVIRTUAL, MBP, "move", "(L" + DIR + ";)L" + MBP + ";", false);
        h.visitInsn(POP);
        h.visitVarInsn(ALOAD, 7);
        h.visitVarInsn(ALOAD, 2);
        h.visitMethodInsn(INVOKEINTERFACE, "net/minecraft/world/level/BlockGetter", "getBlockState", "(L" + BP + ";)L" + BS + ";", true);
        h.visitVarInsn(ASTORE, 3);
        h.visitJumpInsn(GOTO, lLoop);

        h.visitLabel(lDone);
        h.visitFrame(F_FULL, 8, new Object[]{bp, LEVEL_READER, MBP, BS, RAND, INTEGER, INTEGER, CHUNK_ACCESS}, 0, new Object[]{});
        h.visitInsn(RETURN);
        h.visitMaxs(0, 0);
        h.visitEnd();
        cn.methods.add(h);
        return 1;
    }

    // =========================================================================
    // 2. ARPHEX
    // =========================================================================
    private static int patchArphex(String cls, ClassNode cn) {
        if (cls.endsWith("FunnelWebOnTickUpdateProcedure.class")) {
            MethodNode m = findMethod(cn, "execute", null);
            if (m == null) return 0;
            int edits = 0;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode li && li.cst instanceof Type t && ENTITY.equals(t.getInternalName())) {
                    // Only swap LDC Entity.class immediately feeding the 2nd getEntitiesOfClass scan
                    for (AbstractInsnNode f = n; f != null; f = f.getNext()) {
                        if (f instanceof MethodInsnNode mi && "getEntitiesOfClass".equals(mi.name)) {
                            li.cst = Type.getObjectType(PLAYER);
                            edits++;
                            break;
                        }
                        if (f instanceof JumpInsnNode) break;
                    }
                }
            }
            return edits;
        }
        if (cls.endsWith("ChaosGauntletHeldProcedure.class")) {
            MethodNode m = findMethod(cn, "execute", null);
            if (m == null) return 0;
            int edits = 0;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi
                        && TAG.equals(mi.owner)
                        && "putDouble".equals(mi.name)
                        && "(Ljava/lang/String;D)V".equals(mi.desc)) {
                    m.instructions.set(n, new MethodInsnNode(
                        INVOKESTATIC, cn.name, "oalgo$putDoubleIfChanged",
                        "(L" + TAG + ";Ljava/lang/String;D)V", false
                    ));
                    edits++;
                }
                n = next;
            }
            if (edits > 0) {
                MethodNode h = new MethodNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$putDoubleIfChanged",
                    "(L" + TAG + ";Ljava/lang/String;D)V",
                    null, null
                );
                // 0=tag, 1=key, 2..3=val, 4..5=cur
                Label lWrite = new Label();
                Label lDone = new Label();
                h.visitCode();
                h.visitVarInsn(ALOAD, 0);
                h.visitVarInsn(ALOAD, 1);
                h.visitLdcInsn(Double.valueOf(Double.NaN));
                h.visitMethodInsn(INVOKEVIRTUAL, TAG, "getDoubleOr", "(Ljava/lang/String;D)D", false);
                h.visitVarInsn(DSTORE, 4);
                h.visitVarInsn(DLOAD, 4);
                h.visitMethodInsn(INVOKESTATIC, "java/lang/Double", "doubleToRawLongBits", "(D)J", false);
                h.visitVarInsn(DLOAD, 2);
                h.visitMethodInsn(INVOKESTATIC, "java/lang/Double", "doubleToRawLongBits", "(D)J", false);
                h.visitInsn(LCMP);
                h.visitJumpInsn(IFNE, lWrite);
                h.visitInsn(RETURN);
                h.visitLabel(lWrite);
                h.visitFrame(F_FULL, 4, new Object[]{TAG, "java/lang/String", DOUBLE, DOUBLE}, 0, new Object[]{});
                h.visitVarInsn(ALOAD, 0);
                h.visitVarInsn(ALOAD, 1);
                h.visitVarInsn(DLOAD, 2);
                h.visitMethodInsn(INVOKEVIRTUAL, TAG, "putDouble", "(Ljava/lang/String;D)V", false);
                h.visitLabel(lDone);
                h.visitFrame(F_FULL, 4, new Object[]{TAG, "java/lang/String", DOUBLE, DOUBLE}, 0, new Object[]{});
                h.visitInsn(RETURN);
                h.visitMaxs(0, 0);
                h.visitEnd();
                cn.methods.add(h);
            }
            return edits;
        }
        if (cls.endsWith("NearestBlockEntities.class")) {
            MethodNode m = findMethod(cn, "find", null);
            if (m == null) return 0;
            int edits = 0;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode li && li.cst instanceof Double dv && dv.doubleValue() == 512.0d) {
                    li.cst = Double.valueOf(128.0d);
                    edits++;
                }
            }
            return edits;
        }
        if (cls.endsWith("AnimationGroundSupport.class") || cls.endsWith("BackpedalFromTargetGoal.class")) {
            return replacePrintlnWithPop2(cn, null);
        }
        if (cls.endsWith("ArphexModEntities.class")) {
            return clampEntityTracking(cn, 120, 16, 20, 10, true);
        }
        if (cls.endsWith("ExtraItemGlint.class")) {
            return patchExtraItemGlint(cn);
        }
        return 0;
    }

    private static int patchExtraItemGlint(ClassNode cn) {
        String rt = "net/minecraft/client/renderer/rendertype/RenderType";
        String is = "net/minecraft/world/item/ItemStack";
        String bir = "net/minecraft/core/registries/BuiltInRegistries";
        String dreg = "net/minecraft/core/DefaultedRegistry";
        String id = "net/minecraft/resources/Identifier";
        String ihm = "java/util/IdentityHashMap";

        MethodNode mColor = findMethod(cn, "color", "(L" + is + ";)I");
        MethodNode mMark = findMethod(cn, "mark", "([II)[I");
        MethodNode mColored = findMethod(cn, "colored", "(L" + rt + ";[I)L" + rt + ";");
        if (mColor == null || mMark == null || mColored == null) return 0;
        if (hasField(cn, "oalgo$anyMarked")) return 0;

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$anyMarked", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$colorsByItem", "L" + ihm + ";", null, null));

        // 1. Rename originals untouched
        mColor.name = "oalgo$colorImpl";
        mColor.access = ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC;
        mMark.name = "oalgo$markImpl";
        mMark.access = ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC;
        mColored.name = "oalgo$coloredImpl";
        mColored.access = ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC;

        // 2. mark(int[], int): flip oalgo$anyMarked=true only when color >= 0
        MethodNode wMark = new MethodNode(ACC_PUBLIC | ACC_STATIC, "mark", "([II)[I", null, null);
        Label lMarkGo = new Label();
        wMark.visitCode();
        wMark.visitVarInsn(ILOAD, 1);
        wMark.visitJumpInsn(IFGE, lMarkGo);
        wMark.visitVarInsn(ALOAD, 0);
        wMark.visitInsn(ARETURN);
        wMark.visitLabel(lMarkGo);
        wMark.visitFrame(F_SAME, 0, null, 0, null);
        wMark.visitInsn(ICONST_1);
        wMark.visitFieldInsn(PUTSTATIC, cn.name, "oalgo$anyMarked", "Z");
        wMark.visitVarInsn(ALOAD, 0);
        wMark.visitVarInsn(ILOAD, 1);
        wMark.visitMethodInsn(INVOKESTATIC, cn.name, "oalgo$markImpl", "([II)[I", false);
        wMark.visitInsn(ARETURN);
        wMark.visitMaxs(0, 0);
        wMark.visitEnd();
        cn.methods.add(wMark);

        // 3. colored(RenderType, int[]): lock-free zero-alloc return when !oalgo$anyMarked || arr == null
        MethodNode wColored = new MethodNode(ACC_PUBLIC | ACC_STATIC, "colored", "(L" + rt + ";[I)L" + rt + ";", null, null);
        Label lColSlow = new Label();
        wColored.visitCode();
        wColored.visitFieldInsn(GETSTATIC, cn.name, "oalgo$anyMarked", "Z");
        wColored.visitJumpInsn(IFEQ, lColSlow);
        wColored.visitVarInsn(ALOAD, 1);
        wColored.visitJumpInsn(IFNULL, lColSlow);
        wColored.visitVarInsn(ALOAD, 0);
        wColored.visitVarInsn(ALOAD, 1);
        wColored.visitMethodInsn(INVOKESTATIC, cn.name, "oalgo$coloredImpl", "(L" + rt + ";[I)L" + rt + ";", false);
        wColored.visitInsn(ARETURN);
        wColored.visitLabel(lColSlow);
        wColored.visitFrame(F_SAME, 0, null, 0, null);
        wColored.visitVarInsn(ALOAD, 0);
        wColored.visitInsn(ARETURN);
        wColored.visitMaxs(0, 0);
        wColored.visitEnd();
        cn.methods.add(wColored);

        // 4. oalgo$buildItemColors(): lazily resolves COLORS string keys -> IdentityHashMap<Item, Integer>
        MethodNode b = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$buildItemColors", "()L" + ihm + ";", null, null);
        // 0=reg, 1=out, 2=it, 3=entry, 4=item, 5=keyStr
        Label lRegReady = new Label(), lLoop = new Label(), lNext = new Label(), lEnd = new Label();
        b.visitCode();
        b.visitFieldInsn(GETSTATIC, bir, "ITEM", "L" + dreg + ";");
        b.visitVarInsn(ASTORE, 0);
        b.visitVarInsn(ALOAD, 0);
        b.visitMethodInsn(INVOKEINTERFACE, "net/minecraft/core/Registry", "size", "()I", true);
        b.visitJumpInsn(IFGT, lRegReady);
        b.visitInsn(ACONST_NULL);
        b.visitInsn(ARETURN);

        b.visitLabel(lRegReady);
        b.visitFrame(F_FULL, 1, new Object[]{dreg}, 0, new Object[]{});
        b.visitTypeInsn(NEW, ihm);
        b.visitInsn(DUP);
        b.visitFieldInsn(GETSTATIC, cn.name, "COLORS", "Ljava/util/Map;");
        b.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "size", "()I", true);
        b.visitInsn(ICONST_2);
        b.visitInsn(IMUL);
        b.visitMethodInsn(INVOKESPECIAL, ihm, "<init>", "(I)V", false);
        b.visitVarInsn(ASTORE, 1);
        b.visitFieldInsn(GETSTATIC, cn.name, "COLORS", "Ljava/util/Map;");
        b.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true);
        b.visitMethodInsn(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true);
        b.visitVarInsn(ASTORE, 2);

        b.visitLabel(lLoop);
        b.visitFrame(F_FULL, 3, new Object[]{dreg, ihm, "java/util/Iterator"}, 0, new Object[]{});
        b.visitVarInsn(ALOAD, 2);
        b.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        b.visitJumpInsn(IFEQ, lEnd);
        b.visitVarInsn(ALOAD, 2);
        b.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        b.visitTypeInsn(CHECKCAST, "java/util/Map$Entry");
        b.visitVarInsn(ASTORE, 3);
        b.visitVarInsn(ALOAD, 3);
        b.visitMethodInsn(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true);
        b.visitTypeInsn(CHECKCAST, "java/lang/String");
        b.visitVarInsn(ASTORE, 5);
        b.visitVarInsn(ALOAD, 0);
        b.visitVarInsn(ALOAD, 5);
        b.visitMethodInsn(INVOKESTATIC, id, "parse", "(Ljava/lang/String;)L" + id + ";", false);
        b.visitMethodInsn(INVOKEINTERFACE, dreg, "getValue", "(L" + id + ";)Ljava/lang/Object;", true);
        b.visitVarInsn(ASTORE, 4);
        b.visitVarInsn(ALOAD, 4);
        b.visitJumpInsn(IFNULL, lNext);
        b.visitVarInsn(ALOAD, 0);
        b.visitVarInsn(ALOAD, 4);
        b.visitMethodInsn(INVOKEINTERFACE, dreg, "getKey", "(Ljava/lang/Object;)L" + id + ";", true);
        b.visitMethodInsn(INVOKEVIRTUAL, id, "toString", "()Ljava/lang/String;", false);
        b.visitVarInsn(ALOAD, 5);
        b.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false);
        b.visitJumpInsn(IFEQ, lNext);
        b.visitVarInsn(ALOAD, 1);
        b.visitVarInsn(ALOAD, 4);
        b.visitVarInsn(ALOAD, 3);
        b.visitMethodInsn(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true);
        b.visitMethodInsn(INVOKEVIRTUAL, ihm, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false);
        b.visitInsn(POP);

        b.visitLabel(lNext);
        b.visitFrame(F_FULL, 3, new Object[]{dreg, ihm, "java/util/Iterator"}, 0, new Object[]{});
        b.visitJumpInsn(GOTO, lLoop);

        b.visitLabel(lEnd);
        b.visitFrame(F_FULL, 3, new Object[]{dreg, ihm, "java/util/Iterator"}, 0, new Object[]{});
        b.visitVarInsn(ALOAD, 1);
        b.visitMethodInsn(INVOKEVIRTUAL, ihm, "size", "()I", false);
        b.visitFieldInsn(GETSTATIC, cn.name, "COLORS", "Ljava/util/Map;");
        b.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "size", "()I", true);
        Label lRet = new Label();
        b.visitJumpInsn(IF_ICMPNE, lRet);
        b.visitVarInsn(ALOAD, 1);
        b.visitFieldInsn(PUTSTATIC, cn.name, "oalgo$colorsByItem", "L" + ihm + ";");
        b.visitLabel(lRet);
        b.visitFrame(F_FULL, 3, new Object[]{dreg, ihm, "java/util/Iterator"}, 0, new Object[]{});
        b.visitVarInsn(ALOAD, 1);
        b.visitInsn(ARETURN);
        b.visitMaxs(0, 0);
        b.visitEnd();
        cn.methods.add(b);

        // 5. color(ItemStack): check hasFoil() first, then O(1) IdentityHashMap lookup (0 String alloc, 0 getKey)
        MethodNode wColor = new MethodNode(ACC_PUBLIC | ACC_STATIC, "color", "(L" + is + ";)I", null, null);
        Label lFoil = new Label(), lHaveMap = new Label(), lRetColor = new Label();
        wColor.visitCode();
        wColor.visitVarInsn(ALOAD, 0);
        wColor.visitMethodInsn(INVOKEVIRTUAL, is, "hasFoil", "()Z", false);
        wColor.visitJumpInsn(IFNE, lFoil);
        wColor.visitInsn(ICONST_M1);
        wColor.visitInsn(IRETURN);

        wColor.visitLabel(lFoil);
        wColor.visitFrame(F_SAME, 0, null, 0, null);
        wColor.visitFieldInsn(GETSTATIC, cn.name, "oalgo$colorsByItem", "L" + ihm + ";");
        wColor.visitVarInsn(ASTORE, 1);
        wColor.visitVarInsn(ALOAD, 1);
        wColor.visitJumpInsn(IFNONNULL, lHaveMap);
        wColor.visitMethodInsn(INVOKESTATIC, cn.name, "oalgo$buildItemColors", "()L" + ihm + ";", false);
        wColor.visitVarInsn(ASTORE, 1);
        wColor.visitVarInsn(ALOAD, 1);
        wColor.visitJumpInsn(IFNONNULL, lHaveMap);
        wColor.visitVarInsn(ALOAD, 0);
        wColor.visitMethodInsn(INVOKESTATIC, cn.name, "oalgo$colorImpl", "(L" + is + ";)I", false);
        wColor.visitInsn(IRETURN);

        wColor.visitLabel(lHaveMap);
        wColor.visitFrame(F_FULL, 2, new Object[]{is, ihm}, 0, new Object[]{});
        wColor.visitVarInsn(ALOAD, 1);
        wColor.visitVarInsn(ALOAD, 0);
        wColor.visitMethodInsn(INVOKEVIRTUAL, is, "getItem", "()Lnet/minecraft/world/item/Item;", false);
        wColor.visitMethodInsn(INVOKEVIRTUAL, ihm, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
        wColor.visitTypeInsn(CHECKCAST, "java/lang/Integer");
        wColor.visitVarInsn(ASTORE, 2);
        wColor.visitVarInsn(ALOAD, 2);
        wColor.visitJumpInsn(IFNONNULL, lRetColor);
        wColor.visitInsn(ICONST_M1);
        wColor.visitInsn(IRETURN);

        wColor.visitLabel(lRetColor);
        wColor.visitFrame(F_FULL, 3, new Object[]{is, ihm, "java/lang/Integer"}, 0, new Object[]{});
        wColor.visitVarInsn(ALOAD, 2);
        wColor.visitMethodInsn(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false);
        wColor.visitInsn(IRETURN);
        wColor.visitMaxs(0, 0);
        wColor.visitEnd();
        cn.methods.add(wColor);
        return 3;
    }

    // Clamp EntityType$Builder.clientTrackingRange (in CHUNKS!) & non-MISC updateInterval(1->3)
    private static int clampEntityTracking(ClassNode cn, int bossThreshold, int bossCap, int mobThreshold, int mobCap, boolean clampInterval) {
        int edits = 0;
        for (MethodNode mn : cn.methods) {
            if (!"<clinit>".equals(mn.name) && !mn.name.startsWith("register")) continue;
            String lastCat = "";
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && MOB_CAT.equals(fi.owner)) {
                    lastCat = fi.name;
                }
                if (n instanceof MethodInsnNode mi && ET_BUILDER.equals(mi.owner)) {
                    if ("clientTrackingRange".equals(mi.name) && "(I)Lnet/minecraft/world/entity/EntityType$Builder;".equals(mi.desc)) {
                        AbstractInsnNode prev = prevReal(n);
                        Integer val = getIntConst(prev);
                        if (val != null) {
                            int v = val.intValue();
                            int nv = v;
                            if (v >= bossThreshold) nv = bossCap;
                            else if (v >= mobThreshold) nv = mobCap;
                            if (nv != v) {
                                mn.instructions.set(prev, makeIntConst(nv));
                                edits++;
                            }
                        }
                    } else if (clampInterval && "updateInterval".equals(mi.name) && "(I)Lnet/minecraft/world/entity/EntityType$Builder;".equals(mi.desc)) {
                        if ("MONSTER".equals(lastCat) || "CREATURE".equals(lastCat) || "AMBIENT".equals(lastCat) || "UNDERGROUND_WATER_CREATURE".equals(lastCat) || "WATER_CREATURE".equals(lastCat)) {
                            AbstractInsnNode prev = prevReal(n);
                            Integer val = getIntConst(prev);
                            if (val != null && val.intValue() == 1) {
                                mn.instructions.set(prev, makeIntConst(3));
                                edits++;
                            }
                        }
                    }
                }
            }
        }
        return edits;
    }

    // =========================================================================
    // 3. MACABRE
    // =========================================================================
    private static int patchMacabre(String cls, ClassNode cn) {
        if (cls.endsWith("GumbombprojProjectileHitsBlockProcedure.class")) {
            return patchGumbombproj(cn);
        }
        if (cls.endsWith("MacabreGrassSpread.class")) {
            return patchMacabreGrassSpread(cn);
        }
        if (cls.endsWith("MacabreModEntities.class")) {
            return clampEntityTracking(cn, 120, 16, 20, 10, true);
        }
        if (cls.startsWith("com/curseforge/macabre/block/") && cls.endsWith("Block.class")) {
            return patchMacabrePlantBlock(cn);
        }
        return 0;
    }

    private static int patchGumbombproj(ClassNode cn) {
        MethodNode m = findMethod(cn, "lambda$execute$0", null);
        if (m == null) return 0;
        int edits = 0;
        // Replace: List.stream() -> NOP; <comparator expr>; Stream.sorted(cmp), Stream.findFirst(), ACONST_NULL, Optional.orElse(null)
        //       -> INVOKESTATIC oalgo$firstMin(List, Comparator)Object
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi
                    && "java/util/stream/Stream".equals(mi.owner)
                    && "sorted".equals(mi.name)
                    && "(Ljava/util/Comparator;)Ljava/util/stream/Stream;".equals(mi.desc)) {
                AbstractInsnNode a1 = nextReal(n);
                AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                AbstractInsnNode a3 = a2 != null ? nextReal(a2) : null;
                if (a1 instanceof MethodInsnNode m1 && "findFirst".equals(m1.name)
                        && a2 != null && a2.getOpcode() == ACONST_NULL
                        && a3 instanceof MethodInsnNode m3 && "java/util/Optional".equals(m3.owner) && "orElse".equals(m3.name)) {
                    // Find matching preceding List.stream()
                    AbstractInsnNode streamCall = null;
                    for (AbstractInsnNode b = n.getPrevious(); b != null; b = b.getPrevious()) {
                        if (b instanceof MethodInsnNode mb
                                && "java/util/List".equals(mb.owner)
                                && "stream".equals(mb.name)
                                && "()Ljava/util/stream/Stream;".equals(mb.desc)) {
                            streamCall = mb;
                            break;
                        }
                    }
                    if (streamCall != null) {
                        m.instructions.remove(streamCall);
                        m.instructions.remove(a1);
                        m.instructions.remove(a2);
                        m.instructions.remove(a3);
                        AbstractInsnNode after = n.getNext();
                        m.instructions.set(n, new MethodInsnNode(
                            INVOKESTATIC, cn.name, "oalgo$firstMin",
                            "(Ljava/util/List;Ljava/util/Comparator;)Ljava/lang/Object;", false
                        ));
                        next = after;
                        edits++;
                    }
                }
            }
            n = next;
        }
        if (edits > 0) {
            MethodNode h = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$firstMin",
                "(Ljava/util/List;Ljava/util/Comparator;)Ljava/lang/Object;",
                null, null
            );
            // 0=list, 1=cmp, 2=size, 3=best, 4=i, 5=cur
            Label lLoop = new Label();
            Label lNext = new Label();
            Label lDone = new Label();
            h.visitCode();
            h.visitVarInsn(ALOAD, 0);
            h.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "size", "()I", true);
            h.visitVarInsn(ISTORE, 2);
            h.visitVarInsn(ILOAD, 2);
            h.visitJumpInsn(IFNE, lLoop);
            h.visitInsn(ACONST_NULL);
            h.visitInsn(ARETURN);

            h.visitLabel(lLoop);
            h.visitFrame(F_FULL, 3, new Object[]{"java/util/List", "java/util/Comparator", INTEGER}, 0, new Object[]{});
            h.visitVarInsn(ALOAD, 0);
            h.visitInsn(ICONST_0);
            h.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true);
            h.visitVarInsn(ASTORE, 3);
            h.visitInsn(ICONST_1);
            h.visitVarInsn(ISTORE, 4);

            Label lHead = new Label();
            h.visitLabel(lHead);
            h.visitFrame(F_FULL, 5, new Object[]{"java/util/List", "java/util/Comparator", INTEGER, "java/lang/Object", INTEGER}, 0, new Object[]{});
            h.visitVarInsn(ILOAD, 4);
            h.visitVarInsn(ILOAD, 2);
            h.visitJumpInsn(IF_ICMPGE, lDone);
            h.visitVarInsn(ALOAD, 0);
            h.visitVarInsn(ILOAD, 4);
            h.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true);
            h.visitVarInsn(ASTORE, 5);
            h.visitVarInsn(ALOAD, 1);
            h.visitVarInsn(ALOAD, 5);
            h.visitVarInsn(ALOAD, 3);
            h.visitMethodInsn(INVOKEINTERFACE, "java/util/Comparator", "compare", "(Ljava/lang/Object;Ljava/lang/Object;)I", true);
            h.visitJumpInsn(IFGE, lNext);
            h.visitVarInsn(ALOAD, 5);
            h.visitVarInsn(ASTORE, 3);

            h.visitLabel(lNext);
            h.visitFrame(F_FULL, 5, new Object[]{"java/util/List", "java/util/Comparator", INTEGER, "java/lang/Object", INTEGER}, 0, new Object[]{});
            h.visitIincInsn(4, 1);
            h.visitJumpInsn(GOTO, lHead);

            h.visitLabel(lDone);
            h.visitFrame(F_FULL, 5, new Object[]{"java/util/List", "java/util/Comparator", INTEGER, "java/lang/Object", INTEGER}, 0, new Object[]{});
            h.visitVarInsn(ALOAD, 3);
            h.visitInsn(ARETURN);
            h.visitMaxs(0, 0);
            h.visitEnd();
            cn.methods.add(h);
        }
        return edits;
    }

    private static int patchMacabreGrassSpread(ClassNode cn) {
        int edits = 0;
        for (MethodNode mn : cn.methods) {
            if (!"tickGrass".equals(mn.name) && !"covered".equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi && SERVER_LEVEL.equals(mi.owner)) {
                    if ("getBlockState".equals(mi.name) && ("(L" + BP + ";)L" + BS + ";").equals(mi.desc)) {
                        mn.instructions.set(n, new MethodInsnNode(
                            INVOKESTATIC, cn.name, "oalgo$getStateIfLoaded",
                            "(L" + SERVER_LEVEL + ";L" + BP + ";)L" + BS + ";", false
                        ));
                        edits++;
                    } else if ("setBlockAndUpdate".equals(mi.name) && ("(L" + BP + ";L" + BS + ";)Z").equals(mi.desc)) {
                        mn.instructions.set(n, new MethodInsnNode(
                            INVOKESTATIC, cn.name, "oalgo$setBlockFlag2IfLoaded",
                            "(L" + SERVER_LEVEL + ";L" + BP + ";L" + BS + ";)Z", false
                        ));
                        edits++;
                    }
                }
                n = next;
            }
        }
        if (edits > 0) {
            MethodNode g = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$getStateIfLoaded",
                "(L" + SERVER_LEVEL + ";L" + BP + ";)L" + BS + ";", null, null
            );
            Label lOk = new Label();
            g.visitCode();
            g.visitVarInsn(ALOAD, 0);
            g.visitVarInsn(ALOAD, 1);
            g.visitMethodInsn(INVOKEVIRTUAL, SERVER_LEVEL, "hasChunkAt", "(L" + BP + ";)Z", false);
            g.visitJumpInsn(IFNE, lOk);
            g.visitFieldInsn(GETSTATIC, BLOCKS, "AIR", "L" + BLOCK + ";");
            g.visitMethodInsn(INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BS + ";", false);
            g.visitInsn(ARETURN);
            g.visitLabel(lOk);
            g.visitFrame(F_SAME, 0, null, 0, null);
            g.visitVarInsn(ALOAD, 0);
            g.visitVarInsn(ALOAD, 1);
            g.visitMethodInsn(INVOKEVIRTUAL, SERVER_LEVEL, "getBlockState", "(L" + BP + ";)L" + BS + ";", false);
            g.visitInsn(ARETURN);
            g.visitMaxs(0, 0);
            g.visitEnd();
            cn.methods.add(g);

            MethodNode s = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$setBlockFlag2IfLoaded",
                "(L" + SERVER_LEVEL + ";L" + BP + ";L" + BS + ";)Z", null, null
            );
            Label lSet = new Label();
            s.visitCode();
            s.visitVarInsn(ALOAD, 0);
            s.visitVarInsn(ALOAD, 1);
            s.visitMethodInsn(INVOKEVIRTUAL, SERVER_LEVEL, "hasChunkAt", "(L" + BP + ";)Z", false);
            s.visitJumpInsn(IFNE, lSet);
            s.visitInsn(ICONST_0);
            s.visitInsn(IRETURN);
            s.visitLabel(lSet);
            s.visitFrame(F_SAME, 0, null, 0, null);
            s.visitVarInsn(ALOAD, 0);
            hCheckFlag2(s);
            s.visitInsn(IRETURN);
            s.visitMaxs(0, 0);
            s.visitEnd();
            cn.methods.add(s);
        }
        return edits;
    }

    private static void hCheckFlag2(MethodNode s) {
        s.visitVarInsn(ALOAD, 1);
        s.visitVarInsn(ALOAD, 2);
        s.visitInsn(ICONST_2);
        s.visitMethodInsn(INVOKEVIRTUAL, SERVER_LEVEL, "setBlock", "(L" + BP + ";L" + BS + ";I)Z", false);
    }

    private static int patchMacabrePlantBlock(ClassNode cn) {
        MethodNode m = findMethod(cn, "randomTick", null);
        if (m == null) return 0;
        // Replace: ICONST_1; ISTORE 5; L: ALOAD 2; ALOAD 3; ILOAD 5; below(I); getBlockState; ALOAD 0; is; IFEQ L_end; IINC 5 1; GOTO L
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && BP.equals(mi.owner) && "below".equals(mi.name) && ("(I)L" + BP + ";").equals(mi.desc)) {
                for (AbstractInsnNode b = n; b != null; b = b.getPrevious()) {
                    if (b.getOpcode() == ICONST_1 && nextReal(b) instanceof VarInsnNode vi && vi.getOpcode() == ISTORE && vi.var == 5) {
                        start = b;
                        break;
                    }
                }
                for (AbstractInsnNode f = n; f != null; f = f.getNext()) {
                    if (f instanceof JumpInsnNode ji && ji.getOpcode() == GOTO) {
                        end = ji;
                        break;
                    }
                }
                break;
            }
        }
        if (start == null || end == null) return 0;
        AbstractInsnNode after = end.getNext();
        while (after != null && after.getType() == AbstractInsnNode.LINE) after = after.getNext();
        if (!(after instanceof LabelNode afterLbl)) return 0;
        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 2));
        call.add(new VarInsnNode(ALOAD, 3));
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new MethodInsnNode(
            INVOKESTATIC, cn.name, "oalgo$countSameBelow",
            "(L" + SERVER_LEVEL + ";L" + BP + ";L" + BLOCK + ";)I", false
        ));
        call.add(new VarInsnNode(ISTORE, 5));
        AbstractInsnNode cur = start;
        while (cur != null && cur != afterLbl) {
            AbstractInsnNode nxt = cur.getNext();
            m.instructions.remove(cur);
            cur = nxt;
        }
        m.instructions.insertBefore(afterLbl, call);
        // Fix stale F_SAME at afterLbl -> F_APPEND(int) (since loop-head F_APPEND(int) was deleted, local 5 must be declared)
        AbstractInsnNode afterFrame = afterLbl.getNext();
        while (afterFrame != null && afterFrame.getType() == AbstractInsnNode.LINE) afterFrame = afterFrame.getNext();
        if (afterFrame instanceof FrameNode fn && fn.type == F_SAME) {
            m.instructions.set(afterFrame, new FrameNode(F_APPEND, 1, new Object[]{INTEGER}, 0, null));
        }

        MethodNode h = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$countSameBelow",
            "(L" + SERVER_LEVEL + ";L" + BP + ";L" + BLOCK + ";)I", null, null
        );
        // 0=level, 1=pos, 2=block, 3=count, 4=mpos
        Label lLoop = new Label();
        Label lDone = new Label();
        h.visitCode();
        h.visitInsn(ICONST_1);
        h.visitVarInsn(ISTORE, 3);
        h.visitVarInsn(ALOAD, 1);
        h.visitMethodInsn(INVOKEVIRTUAL, BP, "mutable", "()L" + MBP + ";", false);
        h.visitFieldInsn(GETSTATIC, DIR, "DOWN", "L" + DIR + ";");
        h.visitMethodInsn(INVOKEVIRTUAL, MBP, "move", "(L" + DIR + ";)L" + MBP + ";", false);
        h.visitVarInsn(ASTORE, 4);

        h.visitLabel(lLoop);
        h.visitFrame(F_FULL, 5, new Object[]{SERVER_LEVEL, BP, BLOCK, INTEGER, MBP}, 0, new Object[]{});
        h.visitVarInsn(ILOAD, 3);
        h.visitIntInsn(BIPUSH, 14);
        h.visitJumpInsn(IF_ICMPGE, lDone);
        h.visitVarInsn(ALOAD, 0);
        h.visitVarInsn(ALOAD, 4);
        h.visitMethodInsn(INVOKEVIRTUAL, SERVER_LEVEL, "getBlockState", "(L" + BP + ";)L" + BS + ";", false);
        h.visitVarInsn(ALOAD, 2);
        h.visitMethodInsn(INVOKEVIRTUAL, BS, "is", "(Ljava/lang/Object;)Z", false);
        h.visitJumpInsn(IFEQ, lDone);
        h.visitIincInsn(3, 1);
        h.visitVarInsn(ALOAD, 4);
        h.visitFieldInsn(GETSTATIC, DIR, "DOWN", "L" + DIR + ";");
        h.visitMethodInsn(INVOKEVIRTUAL, MBP, "move", "(L" + DIR + ";)L" + MBP + ";", false);
        h.visitInsn(POP);
        h.visitJumpInsn(GOTO, lLoop);

        h.visitLabel(lDone);
        h.visitFrame(F_FULL, 5, new Object[]{SERVER_LEVEL, BP, BLOCK, INTEGER, MBP}, 0, new Object[]{});
        h.visitVarInsn(ILOAD, 3);
        h.visitInsn(IRETURN);
        h.visitMaxs(0, 0);
        h.visitEnd();
        cn.methods.add(h);
        return 1;
    }

    // =========================================================================
    // 4. FRIENDSANDFOES
    // =========================================================================
    private static int patchFriendsAndFoes(String cls, ClassNode cn) {
        if (cls.endsWith("GlareLocateDarkSpotTask.class")) {
            return patchGlareLocateDarkSpot(cn);
        }
        if (cls.endsWith("WildfireShockwaveAttackTask.class")) {
            return patchWildfireShockwave(cn);
        }
        if (cls.endsWith("CitadelBottomProcessor.class")) {
            return patchCitadelBottomProcessor(cn);
        }
        return 0;
    }

    private static int patchGlareLocateDarkSpot(ClassNode cn) {
        String glare = "com/faboslav/friendsandfoes/common/entity/GlareEntity";
        MethodNode m = findMethod(cn, "findDarkSpots", "(L" + glare + ";)Ljava/util/ArrayList;");
        if (m == null) return 0;
        // Replace entire method body with stride-2 MutableBlockPos + cached chunk hasChunk + cap 16
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        // 0=this, 1=glare, 2=level, 3=origin, 4=out, 5=ox, 6=oy, 7=oz, 8=mpos, 9=lastCx, 10=lastCz, 11=chunkOk, 12=dx, 13=dz, 14=dy, 15=cx, 16=cz
        Label lDx = new Label(), lDxEnd = new Label();
        Label lDz = new Label(), lDzEnd = new Label();
        Label lChunkChk = new Label(), lChunkOk = new Label();
        Label lDy = new Label(), lDyNext = new Label(), lDyEnd = new Label();
        Label lDistOk = new Label();

        m.visitCode();
        m.visitVarInsn(ALOAD, 1);
        m.visitMethodInsn(INVOKEVIRTUAL, glare, "level", "()L" + LEVEL + ";", false);
        m.visitTypeInsn(CHECKCAST, SERVER_LEVEL);
        m.visitVarInsn(ASTORE, 2);
        m.visitVarInsn(ALOAD, 1);
        m.visitMethodInsn(INVOKEVIRTUAL, glare, "blockPosition", "()L" + BP + ";", false);
        m.visitVarInsn(ASTORE, 3);
        m.visitTypeInsn(NEW, "java/util/ArrayList");
        m.visitInsn(DUP);
        m.visitIntInsn(BIPUSH, 16);
        m.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false);
        m.visitVarInsn(ASTORE, 4);
        m.visitVarInsn(ALOAD, 3);
        m.visitMethodInsn(INVOKEVIRTUAL, BP, "getX", "()I", false);
        m.visitVarInsn(ISTORE, 5);
        m.visitVarInsn(ALOAD, 3);
        m.visitMethodInsn(INVOKEVIRTUAL, BP, "getY", "()I", false);
        m.visitVarInsn(ISTORE, 6);
        m.visitVarInsn(ALOAD, 3);
        m.visitMethodInsn(INVOKEVIRTUAL, BP, "getZ", "()I", false);
        m.visitVarInsn(ISTORE, 7);
        m.visitTypeInsn(NEW, MBP);
        m.visitInsn(DUP);
        m.visitMethodInsn(INVOKESPECIAL, MBP, "<init>", "()V", false);
        m.visitVarInsn(ASTORE, 8);
        m.visitLdcInsn(Integer.valueOf(Integer.MIN_VALUE));
        m.visitVarInsn(ISTORE, 9);
        m.visitLdcInsn(Integer.valueOf(Integer.MIN_VALUE));
        m.visitVarInsn(ISTORE, 10);
        m.visitInsn(ICONST_0);
        m.visitVarInsn(ISTORE, 11);

        m.visitIntInsn(BIPUSH, -16);
        m.visitVarInsn(ISTORE, 12);
        m.visitLabel(lDx);
        m.visitFrame(F_FULL, 13, new Object[]{cn.name, glare, SERVER_LEVEL, BP, "java/util/ArrayList", INTEGER, INTEGER, INTEGER, MBP, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{});
        m.visitVarInsn(ILOAD, 12);
        m.visitIntInsn(BIPUSH, 16);
        m.visitJumpInsn(IF_ICMPGT, lDxEnd);

        m.visitIntInsn(BIPUSH, -16);
        m.visitVarInsn(ISTORE, 13);
        m.visitLabel(lDz);
        m.visitFrame(F_FULL, 14, new Object[]{cn.name, glare, SERVER_LEVEL, BP, "java/util/ArrayList", INTEGER, INTEGER, INTEGER, MBP, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{});
        m.visitVarInsn(ILOAD, 13);
        m.visitIntInsn(BIPUSH, 16);
        m.visitJumpInsn(IF_ICMPGT, lDzEnd);

        // Quick horizontal radius^2 <= 256 check
        m.visitVarInsn(ILOAD, 12);
        m.visitVarInsn(ILOAD, 12);
        m.visitInsn(IMUL);
        m.visitVarInsn(ILOAD, 13);
        m.visitVarInsn(ILOAD, 13);
        m.visitInsn(IMUL);
        m.visitInsn(IADD);
        m.visitIntInsn(SIPUSH, 256);
        m.visitJumpInsn(IF_ICMPGT, lDyEnd);

        // Cached chunk check
        m.visitVarInsn(ILOAD, 5);
        m.visitVarInsn(ILOAD, 12);
        m.visitInsn(IADD);
        m.visitInsn(ICONST_4);
        m.visitInsn(ISHR);
        m.visitVarInsn(ISTORE, 15);
        m.visitVarInsn(ILOAD, 7);
        m.visitVarInsn(ILOAD, 13);
        m.visitInsn(IADD);
        m.visitInsn(ICONST_4);
        m.visitInsn(ISHR);
        m.visitVarInsn(ISTORE, 16);
        m.visitVarInsn(ILOAD, 15);
        m.visitVarInsn(ILOAD, 9);
        m.visitJumpInsn(IF_ICMPNE, lChunkChk);
        m.visitVarInsn(ILOAD, 16);
        m.visitVarInsn(ILOAD, 10);
        m.visitJumpInsn(IF_ICMPEQ, lChunkOk);

        m.visitLabel(lChunkChk);
        m.visitFrame(F_FULL, 17, new Object[]{cn.name, glare, SERVER_LEVEL, BP, "java/util/ArrayList", INTEGER, INTEGER, INTEGER, MBP, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, TOP, INTEGER, INTEGER}, 0, new Object[]{});
        m.visitVarInsn(ILOAD, 15);
        m.visitVarInsn(ISTORE, 9);
        m.visitVarInsn(ILOAD, 16);
        m.visitVarInsn(ISTORE, 10);
        m.visitVarInsn(ALOAD, 2);
        m.visitVarInsn(ILOAD, 15);
        m.visitVarInsn(ILOAD, 16);
        m.visitMethodInsn(INVOKEVIRTUAL, SERVER_LEVEL, "hasChunk", "(II)Z", false);
        m.visitVarInsn(ISTORE, 11);

        m.visitLabel(lChunkOk);
        m.visitFrame(F_FULL, 17, new Object[]{cn.name, glare, SERVER_LEVEL, BP, "java/util/ArrayList", INTEGER, INTEGER, INTEGER, MBP, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, TOP, INTEGER, INTEGER}, 0, new Object[]{});
        m.visitVarInsn(ILOAD, 11);
        m.visitJumpInsn(IFEQ, lDyEnd);

        m.visitIntInsn(BIPUSH, -8);
        m.visitVarInsn(ISTORE, 14);
        m.visitLabel(lDy);
        m.visitFrame(F_FULL, 17, new Object[]{cn.name, glare, SERVER_LEVEL, BP, "java/util/ArrayList", INTEGER, INTEGER, INTEGER, MBP, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{});
        m.visitVarInsn(ILOAD, 14);
        m.visitIntInsn(BIPUSH, 8);
        m.visitJumpInsn(IF_ICMPGT, lDyEnd);

        m.visitVarInsn(ILOAD, 12);
        m.visitVarInsn(ILOAD, 12);
        m.visitInsn(IMUL);
        m.visitVarInsn(ILOAD, 14);
        m.visitVarInsn(ILOAD, 14);
        m.visitInsn(IMUL);
        m.visitInsn(IADD);
        m.visitVarInsn(ILOAD, 13);
        m.visitVarInsn(ILOAD, 13);
        m.visitInsn(IMUL);
        m.visitInsn(IADD);
        m.visitIntInsn(SIPUSH, 256);
        m.visitJumpInsn(IF_ICMPLE, lDistOk);
        m.visitJumpInsn(GOTO, lDyNext);

        m.visitLabel(lDistOk);
        m.visitFrame(F_FULL, 17, new Object[]{cn.name, glare, SERVER_LEVEL, BP, "java/util/ArrayList", INTEGER, INTEGER, INTEGER, MBP, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{});
        m.visitVarInsn(ALOAD, 8);
        m.visitVarInsn(ILOAD, 5);
        m.visitVarInsn(ILOAD, 12);
        m.visitInsn(IADD);
        m.visitVarInsn(ILOAD, 6);
        m.visitVarInsn(ILOAD, 14);
        m.visitInsn(IADD);
        m.visitVarInsn(ILOAD, 7);
        m.visitVarInsn(ILOAD, 13);
        m.visitInsn(IADD);
        m.visitMethodInsn(INVOKEVIRTUAL, MBP, "set", "(III)L" + MBP + ";", false);
        m.visitInsn(POP);
        // isEmptyBlock(mpos)
        m.visitVarInsn(ALOAD, 2);
        m.visitVarInsn(ALOAD, 8);
        m.visitMethodInsn(INVOKEVIRTUAL, SERVER_LEVEL, "isEmptyBlock", "(L" + BP + ";)Z", false);
        m.visitJumpInsn(IFEQ, lDyNext);
        // getBrightness(BLOCK, mpos) == 0
        m.visitVarInsn(ALOAD, 2);
        m.visitFieldInsn(GETSTATIC, LIGHT, "BLOCK", "L" + LIGHT + ";");
        m.visitVarInsn(ALOAD, 8);
        m.visitMethodInsn(INVOKEVIRTUAL, SERVER_LEVEL, "getBrightness", "(L" + LIGHT + ";L" + BP + ";)I", false);
        m.visitJumpInsn(IFNE, lDyNext);
        // mpos.move(UP) -> isEmptyBlock
        m.visitVarInsn(ALOAD, 8);
        m.visitFieldInsn(GETSTATIC, DIR, "UP", "L" + DIR + ";");
        m.visitMethodInsn(INVOKEVIRTUAL, MBP, "move", "(L" + DIR + ";)L" + MBP + ";", false);
        m.visitInsn(POP);
        m.visitVarInsn(ALOAD, 2);
        m.visitVarInsn(ALOAD, 8);
        m.visitMethodInsn(INVOKEVIRTUAL, SERVER_LEVEL, "isEmptyBlock", "(L" + BP + ";)Z", false);
        m.visitJumpInsn(IFEQ, lDyNext);
        // mpos.move(DOWN, 2) -> entityCanStandOn
        m.visitVarInsn(ALOAD, 8);
        m.visitFieldInsn(GETSTATIC, DIR, "DOWN", "L" + DIR + ";");
        m.visitInsn(ICONST_2);
        m.visitMethodInsn(INVOKEVIRTUAL, MBP, "move", "(L" + DIR + ";I)L" + MBP + ";", false);
        m.visitInsn(POP);
        m.visitVarInsn(ALOAD, 2);
        m.visitVarInsn(ALOAD, 8);
        m.visitMethodInsn(INVOKEVIRTUAL, SERVER_LEVEL, "getBlockState", "(L" + BP + ";)L" + BS + ";", false);
        m.visitVarInsn(ALOAD, 2);
        m.visitVarInsn(ALOAD, 8);
        m.visitVarInsn(ALOAD, 1);
        m.visitMethodInsn(INVOKEVIRTUAL, BS, "entityCanStandOn", "(Lnet/minecraft/world/level/BlockGetter;L" + BP + ";L" + ENTITY + ";)Z", false);
        m.visitJumpInsn(IFEQ, lDyNext);
        // back up 1 -> add immutable
        m.visitVarInsn(ALOAD, 8);
        m.visitFieldInsn(GETSTATIC, DIR, "UP", "L" + DIR + ";");
        m.visitMethodInsn(INVOKEVIRTUAL, MBP, "move", "(L" + DIR + ";)L" + MBP + ";", false);
        m.visitInsn(POP);
        m.visitVarInsn(ALOAD, 4);
        m.visitVarInsn(ALOAD, 8);
        m.visitMethodInsn(INVOKEVIRTUAL, MBP, "immutable", "()L" + BP + ";", false);
        m.visitMethodInsn(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false);
        m.visitInsn(POP);
        m.visitVarInsn(ALOAD, 4);
        m.visitMethodInsn(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false);
        m.visitIntInsn(BIPUSH, 16);
        m.visitJumpInsn(IF_ICMPGE, lDxEnd);

        m.visitLabel(lDyNext);
        m.visitFrame(F_FULL, 17, new Object[]{cn.name, glare, SERVER_LEVEL, BP, "java/util/ArrayList", INTEGER, INTEGER, INTEGER, MBP, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{});
        m.visitIincInsn(14, 2);
        m.visitJumpInsn(GOTO, lDy);

        m.visitLabel(lDyEnd);
        m.visitFrame(F_FULL, 14, new Object[]{cn.name, glare, SERVER_LEVEL, BP, "java/util/ArrayList", INTEGER, INTEGER, INTEGER, MBP, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{});
        m.visitIincInsn(13, 2);
        m.visitJumpInsn(GOTO, lDz);

        m.visitLabel(lDzEnd);
        m.visitFrame(F_FULL, 13, new Object[]{cn.name, glare, SERVER_LEVEL, BP, "java/util/ArrayList", INTEGER, INTEGER, INTEGER, MBP, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{});
        m.visitIincInsn(12, 2);
        m.visitJumpInsn(GOTO, lDx);

        m.visitLabel(lDxEnd);
        m.visitFrame(F_FULL, 5, new Object[]{cn.name, glare, SERVER_LEVEL, BP, "java/util/ArrayList"}, 0, new Object[]{});
        m.visitVarInsn(ALOAD, 4);
        m.visitInsn(ARETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
        return 1;
    }

    private static int patchWildfireShockwave(ClassNode cn) {
        String wf = "com/faboslav/friendsandfoes/common/entity/WildfireEntity";
        if (!hasField(cn, "oalgo$lastShockwaveTick")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC, "oalgo$lastShockwaveTick", "J", null, null));
        }
        MethodNode m = findMethod(cn, "tick", "(L" + SERVER_LEVEL + ";L" + wf + ";J)V");
        if (m == null) return 0;
        int edits = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner) && "spawnShockwaveParticles".equals(mi.name)) {
                m.instructions.set(n, new MethodInsnNode(
                    INVOKESTATIC, cn.name, "oalgo$spawnOnce",
                    "(L" + cn.name + ";L" + wf + ";)V", false
                ));
                edits++;
            }
            n = next;
        }
        if (edits > 0) {
            MethodNode h = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$spawnOnce",
                "(L" + cn.name + ";L" + wf + ";)V", null, null
            );
            Label lGo = new Label();
            h.visitCode();
            h.visitVarInsn(ALOAD, 1);
            h.visitMethodInsn(INVOKEVIRTUAL, wf, "level", "()L" + LEVEL + ";", false);
            h.visitMethodInsn(INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false);
            h.visitVarInsn(LSTORE, 2);
            h.visitVarInsn(ALOAD, 0);
            h.visitFieldInsn(GETFIELD, cn.name, "oalgo$lastShockwaveTick", "J");
            h.visitVarInsn(LLOAD, 2);
            h.visitInsn(LCMP);
            h.visitJumpInsn(IFNE, lGo);
            h.visitInsn(RETURN);
            h.visitLabel(lGo);
            h.visitFrame(F_FULL, 3, new Object[]{cn.name, wf, LONG}, 0, new Object[]{});
            h.visitVarInsn(ALOAD, 0);
            h.visitVarInsn(LLOAD, 2);
            h.visitFieldInsn(PUTFIELD, cn.name, "oalgo$lastShockwaveTick", "J");
            h.visitVarInsn(ALOAD, 0);
            h.visitVarInsn(ALOAD, 1);
            h.visitMethodInsn(INVOKESPECIAL, cn.name, "spawnShockwaveParticles", "(L" + wf + ";)V", false);
            h.visitInsn(RETURN);
            h.visitMaxs(0, 0);
            h.visitEnd();
            cn.methods.add(h);
        }
        return edits;
    }

    private static int patchCitadelBottomProcessor(ClassNode cn) {
        MethodNode m = findMethod(cn, "processBlock", null);
        if (m == null) return 0;
        AbstractInsnNode loopStart = null, loopBack = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && LEVEL_READER.equals(mi.owner) && "getChunk".equals(mi.name)) {
                for (AbstractInsnNode b = n; b != null; b = b.getPrevious()) {
                    if (b instanceof LabelNode ln) {
                        for (AbstractInsnNode f = n; f != null; f = f.getNext()) {
                            if (f instanceof JumpInsnNode ji && ji.getOpcode() == GOTO && ji.label == ln) {
                                loopStart = ln;
                                loopBack = ji;
                                break;
                            }
                        }
                        if (loopStart != null) break;
                    }
                }
                break;
            }
        }
        if (loopStart == null || loopBack == null) return 0;
        AbstractInsnNode afterLbl = loopBack.getNext();
        while (afterLbl != null && afterLbl.getType() == AbstractInsnNode.LINE) afterLbl = afterLbl.getNext();
        if (!(afterLbl instanceof LabelNode)) return 0;

        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 1));
        call.add(new VarInsnNode(ALOAD, 7));
        call.add(new VarInsnNode(ALOAD, 8));
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new FieldInsnNode(GETFIELD, cn.name, "targetBlockOutput", "L" + BS + ";"));
        call.add(new VarInsnNode(ILOAD, 10));
        call.add(new VarInsnNode(ILOAD, 11));
        call.add(new MethodInsnNode(
            INVOKESTATIC, cn.name, "oalgo$fillDown",
            "(L" + LEVEL_READER + ";L" + MBP + ";L" + BS + ";L" + BS + ";II)V", false
        ));
        AbstractInsnNode cur = loopStart.getNext();
        while (cur != null && cur != afterLbl) {
            AbstractInsnNode nxt = cur.getNext();
            m.instructions.remove(cur);
            cur = nxt;
        }
        m.instructions.insert(loopStart, call);

        MethodNode h = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$fillDown",
            "(L" + LEVEL_READER + ";L" + MBP + ";L" + BS + ";L" + BS + ";II)V", null, null
        );
        // 0=level, 1=mpos, 2=state, 3=outState, 4=minY, 5=maxY, 6=chunk
        Label lLoop = new Label(), lSet = new Label(), lDone = new Label();
        h.visitCode();
        h.visitVarInsn(ALOAD, 0);
        h.visitVarInsn(ALOAD, 1);
        h.visitMethodInsn(INVOKEINTERFACE, LEVEL_READER, "getChunk", "(L" + BP + ";)L" + CHUNK_ACCESS + ";", true);
        h.visitVarInsn(ASTORE, 6);

        h.visitLabel(lLoop);
        h.visitFrame(F_FULL, 7, new Object[]{LEVEL_READER, MBP, BS, BS, INTEGER, INTEGER, CHUNK_ACCESS}, 0, new Object[]{});
        h.visitVarInsn(ALOAD, 1);
        h.visitMethodInsn(INVOKEVIRTUAL, MBP, "getY", "()I", false);
        h.visitVarInsn(ILOAD, 4);
        h.visitJumpInsn(IF_ICMPLE, lDone);
        h.visitVarInsn(ALOAD, 1);
        h.visitMethodInsn(INVOKEVIRTUAL, MBP, "getY", "()I", false);
        h.visitVarInsn(ILOAD, 5);
        h.visitJumpInsn(IF_ICMPGE, lDone);
        h.visitVarInsn(ALOAD, 2);
        h.visitMethodInsn(INVOKEVIRTUAL, BS, "isAir", "()Z", false);
        h.visitJumpInsn(IFNE, lSet);
        h.visitVarInsn(ALOAD, 6);
        h.visitVarInsn(ALOAD, 1);
        h.visitMethodInsn(INVOKEINTERFACE, "net/minecraft/world/level/BlockGetter", "getFluidState", "(L" + BP + ";)Lnet/minecraft/world/level/material/FluidState;", true);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/material/FluidState", "isEmpty", "()Z", false);
        h.visitJumpInsn(IFNE, lDone);

        h.visitLabel(lSet);
        h.visitFrame(F_FULL, 7, new Object[]{LEVEL_READER, MBP, BS, BS, INTEGER, INTEGER, CHUNK_ACCESS}, 0, new Object[]{});
        h.visitVarInsn(ALOAD, 6);
        h.visitVarInsn(ALOAD, 1);
        h.visitVarInsn(ALOAD, 3);
        h.visitMethodInsn(INVOKEVIRTUAL, CHUNK_ACCESS, "setBlockState", "(L" + BP + ";L" + BS + ";)L" + BS + ";", false);
        h.visitInsn(POP);
        h.visitVarInsn(ALOAD, 1);
        h.visitFieldInsn(GETSTATIC, DIR, "DOWN", "L" + DIR + ";");
        h.visitMethodInsn(INVOKEVIRTUAL, MBP, "move", "(L" + DIR + ";)L" + MBP + ";", false);
        h.visitInsn(POP);
        h.visitVarInsn(ALOAD, 6);
        h.visitVarInsn(ALOAD, 1);
        h.visitMethodInsn(INVOKEINTERFACE, "net/minecraft/world/level/BlockGetter", "getBlockState", "(L" + BP + ";)L" + BS + ";", true);
        h.visitVarInsn(ASTORE, 2);
        h.visitJumpInsn(GOTO, lLoop);

        h.visitLabel(lDone);
        h.visitFrame(F_FULL, 7, new Object[]{LEVEL_READER, MBP, BS, BS, INTEGER, INTEGER, CHUNK_ACCESS}, 0, new Object[]{});
        h.visitInsn(RETURN);
        h.visitMaxs(0, 0);
        h.visitEnd();
        cn.methods.add(h);
        return 1;
    }

    // =========================================================================
    // 5. ICE AND FIRE
    // =========================================================================
    private static int patchIceAndFire(String cls, ClassNode cn) {
        if (cls.endsWith("WorldGenDragonCave.class")) {
            return patchDragonCave(cn);
        }
        if (cls.endsWith("RenderChain.class")) {
            return patchRenderChain(cn);
        }
        if (cls.endsWith("IafEntityRegistry.class")) {
            return patchIafEntityRegistry(cn);
        }
        if (cls.endsWith("RenderDragonSkull.class")) {
            return patchRenderDragonSkull(cn);
        }
        if (cls.endsWith("IafBufferSource$Recorder.class")) {
            return patchIafRecorderReplay(cn);
        }
        return 0;
    }

    private static int patchRenderDragonSkull(ClassNode cn) {
        String skull = "com/github/alexthe666/iceandfire/entity/EntityDragonSkull";
        String pose = "com/mojang/blaze3d/vertex/PoseStack";
        String mbs = "com/github/alexthe666/iceandfire/client/render/MultiBufferSource";
        String desc = "(L" + skull + ";FFL" + pose + ";L" + mbs + ";I)V";
        MethodNode m = findMethod(cn, "renderLegacy", desc);
        if (m == null || hasField(cn, "oalgo$irisProbed")) return 0;

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$irisProbed", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$shadowHandle", "Ljava/lang/invoke/MethodHandle;", null, null));

        // Rename original untouched (all frames intact)
        m.name = "oalgo$renderLegacyImpl";
        m.access = ACC_PRIVATE | ACC_SYNTHETIC;

        // Cached MethodHandle probe to net.irisshaders.iris.shadows.ShadowRenderingState.areShadowsCurrentlyBeingRendered()Z (zero hard Iris dep)
        MethodNode probe = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$isShadowPass", "()Z", null, null);
        Label lTryStart = new Label(), lTryEnd = new Label(), lCatch = new Label();
        Label lCheck = new Label(), lRetFalse = new Label();
        probe.visitCode();
        probe.visitTryCatchBlock(lTryStart, lTryEnd, lCatch, "java/lang/Throwable");

        probe.visitFieldInsn(GETSTATIC, cn.name, "oalgo$irisProbed", "Z");
        probe.visitJumpInsn(IFNE, lCheck);
        probe.visitLabel(lTryStart);
        probe.visitInsn(ICONST_1);
        probe.visitFieldInsn(PUTSTATIC, cn.name, "oalgo$irisProbed", "Z");
        probe.visitLdcInsn("net.irisshaders.iris.shadows.ShadowRenderingState");
        probe.visitMethodInsn(INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false);
        probe.visitVarInsn(ASTORE, 0);
        probe.visitMethodInsn(INVOKESTATIC, "java/lang/invoke/MethodHandles", "publicLookup", "()Ljava/lang/invoke/MethodHandles$Lookup;", false);
        probe.visitVarInsn(ALOAD, 0);
        probe.visitLdcInsn("areShadowsCurrentlyBeingRendered");
        probe.visitFieldInsn(GETSTATIC, "java/lang/Boolean", "TYPE", "Ljava/lang/Class;");
        probe.visitMethodInsn(INVOKESTATIC, "java/lang/invoke/MethodType", "methodType", "(Ljava/lang/Class;)Ljava/lang/invoke/MethodType;", false);
        probe.visitMethodInsn(INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "findStatic", "(Ljava/lang/Class;Ljava/lang/String;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/MethodHandle;", false);
        probe.visitFieldInsn(PUTSTATIC, cn.name, "oalgo$shadowHandle", "Ljava/lang/invoke/MethodHandle;");
        probe.visitLabel(lTryEnd);
        probe.visitJumpInsn(GOTO, lCheck);

        probe.visitLabel(lCatch);
        probe.visitFrame(F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"});
        probe.visitInsn(POP);

        probe.visitLabel(lCheck);
        probe.visitFrame(F_FULL, 0, new Object[]{}, 0, new Object[]{});
        probe.visitFieldInsn(GETSTATIC, cn.name, "oalgo$shadowHandle", "Ljava/lang/invoke/MethodHandle;");
        probe.visitVarInsn(ASTORE, 0);
        probe.visitVarInsn(ALOAD, 0);
        probe.visitJumpInsn(IFNULL, lRetFalse);
        Label lCallStart = new Label(), lCallEnd = new Label(), lCallCatch = new Label();
        probe.visitTryCatchBlock(lCallStart, lCallEnd, lCallCatch, "java/lang/Throwable");
        probe.visitLabel(lCallStart);
        probe.visitVarInsn(ALOAD, 0);
        probe.visitMethodInsn(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invokeExact", "()Z", false);
        probe.visitLabel(lCallEnd);
        probe.visitInsn(IRETURN);
        probe.visitLabel(lCallCatch);
        probe.visitFrame(F_FULL, 1, new Object[]{"java/lang/invoke/MethodHandle"}, 1, new Object[]{"java/lang/Throwable"});
        probe.visitInsn(POP);

        probe.visitLabel(lRetFalse);
        probe.visitFrame(F_FULL, 1, new Object[]{"java/lang/invoke/MethodHandle"}, 0, new Object[]{});
        probe.visitInsn(ICONST_0);
        probe.visitInsn(IRETURN);
        probe.visitMaxs(0, 0);
        probe.visitEnd();
        cn.methods.add(probe);

        MethodNode wrap = new MethodNode(ACC_PROTECTED, "renderLegacy", desc, null, null);
        Label lDraw = new Label();
        wrap.visitCode();
        wrap.visitMethodInsn(INVOKESTATIC, cn.name, "oalgo$isShadowPass", "()Z", false);
        wrap.visitJumpInsn(IFEQ, lDraw);
        wrap.visitInsn(RETURN);
        wrap.visitLabel(lDraw);
        wrap.visitFrame(F_SAME, 0, null, 0, null);
        wrap.visitVarInsn(ALOAD, 0);
        wrap.visitVarInsn(ALOAD, 1);
        wrap.visitVarInsn(FLOAD, 2);
        wrap.visitVarInsn(FLOAD, 3);
        wrap.visitVarInsn(ALOAD, 4);
        wrap.visitVarInsn(ALOAD, 5);
        wrap.visitVarInsn(ILOAD, 6);
        wrap.visitMethodInsn(INVOKESPECIAL, cn.name, "oalgo$renderLegacyImpl", desc, false);
        wrap.visitInsn(RETURN);
        wrap.visitMaxs(0, 0);
        wrap.visitEnd();
        cn.methods.add(wrap);
        return 1;
    }

    private static int patchIafRecorderReplay(ClassNode cn) {
        String vc = "com/mojang/blaze3d/vertex/VertexConsumer";
        String fal = "it/unimi/dsi/fastutil/floats/FloatArrayList";
        String ial = "it/unimi/dsi/fastutil/ints/IntArrayList";
        MethodNode m = findMethod(cn, "replay", "(L" + vc + ";)V");
        if (m == null) return 0;

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        // 0=this, 1=vc, 2=fa, 3=ia, 4=n, 5=v, 6=fi, 7=ii, 8=uv1, 9=uv2
        Label lLoop = new Label(), lDone = new Label();
        m.visitCode();
        m.visitVarInsn(ALOAD, 0);
        m.visitFieldInsn(GETFIELD, cn.name, "floats", "L" + fal + ";");
        m.visitMethodInsn(INVOKEVIRTUAL, fal, "elements", "()[F", false);
        m.visitVarInsn(ASTORE, 2);
        m.visitVarInsn(ALOAD, 0);
        m.visitFieldInsn(GETFIELD, cn.name, "ints", "L" + ial + ";");
        m.visitMethodInsn(INVOKEVIRTUAL, ial, "elements", "()[I", false);
        m.visitVarInsn(ASTORE, 3);
        m.visitVarInsn(ALOAD, 0);
        m.visitFieldInsn(GETFIELD, cn.name, "count", "I");
        m.visitVarInsn(ISTORE, 4);
        m.visitInsn(ICONST_0);
        m.visitVarInsn(ISTORE, 5);
        m.visitInsn(ICONST_0);
        m.visitVarInsn(ISTORE, 6);
        m.visitInsn(ICONST_0);
        m.visitVarInsn(ISTORE, 7);

        m.visitLabel(lLoop);
        m.visitFrame(F_FULL, 8, new Object[]{cn.name, vc, "[F", "[I", INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{});
        m.visitVarInsn(ILOAD, 5);
        m.visitVarInsn(ILOAD, 4);
        m.visitJumpInsn(IF_ICMPGE, lDone);

        m.visitVarInsn(ALOAD, 3);
        m.visitVarInsn(ILOAD, 7);
        m.visitInsn(ICONST_1);
        m.visitInsn(IADD);
        m.visitInsn(IALOAD);
        m.visitVarInsn(ISTORE, 8);
        m.visitVarInsn(ALOAD, 3);
        m.visitVarInsn(ILOAD, 7);
        m.visitInsn(ICONST_2);
        m.visitInsn(IADD);
        m.visitInsn(IALOAD);
        m.visitVarInsn(ISTORE, 9);

        m.visitVarInsn(ALOAD, 1);
        m.visitVarInsn(ALOAD, 2);
        m.visitVarInsn(ILOAD, 6);
        m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 2);
        m.visitVarInsn(ILOAD, 6);
        m.visitInsn(ICONST_1);
        m.visitInsn(IADD);
        m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 2);
        m.visitVarInsn(ILOAD, 6);
        m.visitInsn(ICONST_2);
        m.visitInsn(IADD);
        m.visitInsn(FALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, vc, "addVertex", "(FFF)L" + vc + ";", true);

        m.visitVarInsn(ALOAD, 3);
        m.visitVarInsn(ILOAD, 7);
        m.visitInsn(IALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, vc, "setColor", "(I)L" + vc + ";", true);

        m.visitVarInsn(ALOAD, 2);
        m.visitVarInsn(ILOAD, 6);
        m.visitInsn(ICONST_3);
        m.visitInsn(IADD);
        m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 2);
        m.visitVarInsn(ILOAD, 6);
        m.visitInsn(ICONST_4);
        m.visitInsn(IADD);
        m.visitInsn(FALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, vc, "setUv", "(FF)L" + vc + ";", true);

        m.visitVarInsn(ILOAD, 8);
        m.visitLdcInsn(Integer.valueOf(65535));
        m.visitInsn(IAND);
        m.visitVarInsn(ILOAD, 8);
        m.visitIntInsn(BIPUSH, 16);
        m.visitInsn(IUSHR);
        m.visitMethodInsn(INVOKEINTERFACE, vc, "setUv1", "(II)L" + vc + ";", true);

        m.visitVarInsn(ILOAD, 9);
        m.visitLdcInsn(Integer.valueOf(65535));
        m.visitInsn(IAND);
        m.visitVarInsn(ILOAD, 9);
        m.visitIntInsn(BIPUSH, 16);
        m.visitInsn(IUSHR);
        m.visitMethodInsn(INVOKEINTERFACE, vc, "setUv2", "(II)L" + vc + ";", true);

        m.visitInsn(FCONST_0);
        m.visitInsn(FCONST_0);
        m.visitMethodInsn(INVOKEINTERFACE, vc, "setUv3", "(FF)L" + vc + ";", true);

        m.visitVarInsn(ALOAD, 2);
        m.visitVarInsn(ILOAD, 6);
        m.visitInsn(ICONST_5);
        m.visitInsn(IADD);
        m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 2);
        m.visitVarInsn(ILOAD, 6);
        m.visitIntInsn(BIPUSH, 6);
        m.visitInsn(IADD);
        m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 2);
        m.visitVarInsn(ILOAD, 6);
        m.visitIntInsn(BIPUSH, 7);
        m.visitInsn(IADD);
        m.visitInsn(FALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, vc, "setNormal", "(FFF)L" + vc + ";", true);
        m.visitInsn(POP);

        m.visitIincInsn(5, 1);
        m.visitIincInsn(6, 8);
        m.visitIincInsn(7, 3);
        m.visitJumpInsn(GOTO, lLoop);

        m.visitLabel(lDone);
        m.visitFrame(F_FULL, 8, new Object[]{cn.name, vc, "[F", "[I", INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{});
        m.visitInsn(RETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
        return 1;
    }

    private static int patchDragonCave(ClassNode cn) {
        int edits = 0;
        // 1. Stride-4 heightmap sampling in place()
        MethodNode place = findMethod(cn, "place", null);
        if (place != null) {
            for (AbstractInsnNode n = place.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof IincInsnNode ii && (ii.var == 8 || ii.var == 9) && ii.incr == 1) {
                    ii.incr = 4;
                    edits++;
                }
            }
        }
        // 2. Wrap ALL LevelAccessor.setBlock calls with WorldGenRegion.isWithinWriteZone guard
        int sbEdits = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi
                        && LEVEL_ACC.equals(mi.owner)
                        && "setBlock".equals(mi.name)
                        && ("(L" + BP + ";L" + BS + ";I)Z").equals(mi.desc)) {
                    mn.instructions.set(n, new MethodInsnNode(
                        INVOKESTATIC, cn.name, "oalgo$safeSetBlock",
                        "(L" + LEVEL_ACC + ";L" + BP + ";L" + BS + ";I)Z", false
                    ));
                    sbEdits++;
                }
                n = next;
            }
        }
        if (sbEdits > 0) {
            MethodNode h = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeSetBlock",
                "(L" + LEVEL_ACC + ";L" + BP + ";L" + BS + ";I)Z", null, null
            );
            Label lDo = new Label();
            h.visitCode();
            h.visitVarInsn(ALOAD, 0);
            h.visitTypeInsn(INSTANCEOF, WGR);
            h.visitJumpInsn(IFEQ, lDo);
            h.visitVarInsn(ALOAD, 0);
            h.visitTypeInsn(CHECKCAST, WGR);
            h.visitVarInsn(ALOAD, 1);
            h.visitMethodInsn(INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false);
            h.visitJumpInsn(IFNE, lDo);
            h.visitInsn(ICONST_0);
            h.visitInsn(IRETURN);
            h.visitLabel(lDo);
            h.visitFrame(F_SAME, 0, null, 0, null);
            h.visitVarInsn(ALOAD, 0);
            h.visitVarInsn(ALOAD, 1);
            h.visitVarInsn(ALOAD, 2);
            h.visitVarInsn(ILOAD, 3);
            h.visitMethodInsn(INVOKEINTERFACE, LEVEL_ACC, "setBlock", "(L" + BP + ";L" + BS + ";I)Z", true);
            h.visitInsn(IRETURN);
            h.visitMaxs(0, 0);
            h.visitEnd();
            cn.methods.add(h);
        }
        return edits + sbEdits;
    }

    private static int patchRenderChain(ClassNode cn) {
        if (!hasField(cn, "oalgo$lastWarnMs")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$lastWarnMs", "J", null, null));
        }
        MethodNode m = findMethod(cn, "render", null);
        if (m == null) return 0;
        int edits = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && "org/apache/logging/log4j/Logger".equals(mi.owner) && "warn".equals(mi.name)) {
                if ("(Ljava/lang/String;)V".equals(mi.desc)) {
                    m.instructions.set(n, new MethodInsnNode(
                        INVOKESTATIC, cn.name, "oalgo$warn1",
                        "(Lorg/apache/logging/log4j/Logger;Ljava/lang/String;)V", false
                    ));
                    edits++;
                } else if ("(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V".equals(mi.desc)) {
                    m.instructions.set(n, new MethodInsnNode(
                        INVOKESTATIC, cn.name, "oalgo$warn3",
                        "(Lorg/apache/logging/log4j/Logger;Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", false
                    ));
                    edits++;
                }
            }
            n = next;
        }
        if (edits > 0) {
            emitThrottleWarn(cn, "oalgo$warn1", "(Lorg/apache/logging/log4j/Logger;Ljava/lang/String;)V", 1);
            emitThrottleWarn(cn, "oalgo$warn3", "(Lorg/apache/logging/log4j/Logger;Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", 3);
        }
        return edits;
    }

    private static void emitThrottleWarn(ClassNode cn, String name, String desc, int nargs) {
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, name, desc, null, null);
        int nowSlot = nargs + 1;
        Label lLog = new Label();
        h.visitCode();
        h.visitMethodInsn(INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false);
        h.visitVarInsn(LSTORE, nowSlot);
        h.visitVarInsn(LLOAD, nowSlot);
        h.visitFieldInsn(GETSTATIC, cn.name, "oalgo$lastWarnMs", "J");
        h.visitInsn(LSUB);
        h.visitLdcInsn(Long.valueOf(5000L));
        h.visitInsn(LCMP);
        h.visitJumpInsn(IFGE, lLog);
        h.visitInsn(RETURN);
        h.visitLabel(lLog);
        Object[] locals = nargs == 1
            ? new Object[]{"org/apache/logging/log4j/Logger", "java/lang/String", LONG}
            : new Object[]{"org/apache/logging/log4j/Logger", "java/lang/String", "java/lang/Object", "java/lang/Object", LONG};
        h.visitFrame(F_FULL, locals.length, locals, 0, new Object[]{});
        h.visitVarInsn(LLOAD, nowSlot);
        h.visitFieldInsn(PUTSTATIC, cn.name, "oalgo$lastWarnMs", "J");
        h.visitVarInsn(ALOAD, 0);
        h.visitVarInsn(ALOAD, 1);
        if (nargs == 3) {
            h.visitVarInsn(ALOAD, 2);
            h.visitVarInsn(ALOAD, 3);
            h.visitMethodInsn(INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true);
        } else {
            h.visitMethodInsn(INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "warn", "(Ljava/lang/String;)V", true);
        }
        h.visitInsn(RETURN);
        h.visitMaxs(0, 0);
        h.visitEnd();
        cn.methods.add(h);
    }

    private static int patchIafEntityRegistry(ClassNode cn) {
        int edits = 0;
        MethodNode m = findMethod(cn, "<clinit>", "()V");
        if (m == null) return 0;
        // 1. Remove dead sipush 256/128; clientTrackingRange immediately followed by bipush N; clientTrackingRange
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && ET_BUILDER.equals(mi.owner) && "clientTrackingRange".equals(mi.name)) {
                AbstractInsnNode prev = prevReal(n);
                Integer val = getIntConst(prev);
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (val != null && val.intValue() >= 128
                        && getIntConst(n1) != null
                        && n2 instanceof MethodInsnNode mi2 && ET_BUILDER.equals(mi2.owner) && "clientTrackingRange".equals(mi2.name)) {
                    m.instructions.remove(prev);
                    m.instructions.remove(n);
                    next = n1;
                    edits++;
                    n = next;
                    continue;
                }
                if (val != null && val.intValue() >= 128) {
                    m.instructions.set(prev, makeIntConst(16));
                    edits++;
                }
            }
            n = next;
        }
        return edits;
    }

    // =========================================================================
    // 6. CATACLYSM
    // =========================================================================
    private static int patchCataclysm(String cls, ClassNode cn) {
        if (cls.endsWith("MixinUtils.class")) {
            return patchCataclysmMixinUtils(cn);
        }
        if (cls.endsWith("Death_Laser_Beam_Entity.class")) {
            return patchDeathLaser(cn);
        }
        return 0;
    }

    private static int patchCataclysmMixinUtils(ClassNode cn) {
        String desc = "(L" + WGR + ";L" + BP + ";Lnet/minecraft/tags/TagKey;)Z";
        MethodNode m = findMethod(cn, "isPositionInTaggedStructure", desc);
        if (m == null) return 0;
        String implName = "oalgo$isPositionInTaggedStructureImpl";
        if (hasMethod(cn, implName, desc)) return 0;
        // Rename original untouched (preserves all 6 compressed StackMapTable frames verbatim)
        m.name = implName;
        m.access = ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC;
        MethodNode wrap = new MethodNode(ACC_PUBLIC | ACC_STATIC, "isPositionInTaggedStructure", desc, m.signature, null);
        Label lOk = new Label();
        wrap.visitCode();
        wrap.visitVarInsn(ALOAD, 0);
        wrap.visitVarInsn(ALOAD, 1);
        wrap.visitMethodInsn(INVOKEVIRTUAL, BP, "getX", "()I", false);
        wrap.visitInsn(ICONST_4);
        wrap.visitInsn(ISHR);
        wrap.visitVarInsn(ALOAD, 1);
        wrap.visitMethodInsn(INVOKEVIRTUAL, BP, "getZ", "()I", false);
        wrap.visitInsn(ICONST_4);
        wrap.visitInsn(ISHR);
        wrap.visitMethodInsn(INVOKEVIRTUAL, WGR, "hasChunk", "(II)Z", false);
        wrap.visitJumpInsn(IFNE, lOk);
        wrap.visitInsn(ICONST_0);
        wrap.visitInsn(IRETURN);
        wrap.visitLabel(lOk);
        wrap.visitFrame(F_SAME, 0, null, 0, null);
        wrap.visitVarInsn(ALOAD, 0);
        wrap.visitVarInsn(ALOAD, 1);
        wrap.visitVarInsn(ALOAD, 2);
        wrap.visitMethodInsn(INVOKESTATIC, cn.name, implName, desc, false);
        wrap.visitInsn(IRETURN);
        wrap.visitMaxs(0, 0);
        wrap.visitEnd();
        cn.methods.add(wrap);
        return 1;
    }

    private static int patchDeathLaser(ClassNode cn) {
        if (!hasField(cn, "oalgo$griefTick")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC, "oalgo$griefTick", "I", null, null));
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC, "oalgo$griefVal", "Z", null, null));
        }
        MethodNode m = findMethod(cn, "tick", "()V");
        if (m == null) return 0;
        int edits = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi
                    && "net/neoforged/neoforge/event/EventHooks".equals(mi.owner)
                    && "canEntityGrief".equals(mi.name)) {
                m.instructions.set(n, new MethodInsnNode(
                    INVOKESTATIC, cn.name, "oalgo$canGriefCached",
                    "(L" + SERVER_LEVEL + ";L" + ENTITY + ";)Z", false
                ));
                edits++;
            }
            n = next;
        }
        if (edits > 0) {
            MethodNode h = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$canGriefCached",
                "(L" + SERVER_LEVEL + ";L" + ENTITY + ";)Z", null, null
            );
            Label lMiss = new Label(), lEval = new Label();
            h.visitCode();
            h.visitVarInsn(ALOAD, 1);
            h.visitTypeInsn(INSTANCEOF, cn.name);
            h.visitJumpInsn(IFEQ, lEval);
            h.visitVarInsn(ALOAD, 1);
            h.visitTypeInsn(CHECKCAST, cn.name);
            h.visitVarInsn(ASTORE, 2);
            h.visitVarInsn(ALOAD, 2);
            h.visitFieldInsn(GETFIELD, cn.name, "oalgo$griefTick", "I");
            h.visitVarInsn(ALOAD, 1);
            h.visitFieldInsn(GETFIELD, ENTITY, "tickCount", "I");
            h.visitInsn(ICONST_1);
            h.visitInsn(IADD);
            h.visitJumpInsn(IF_ICMPNE, lMiss);
            h.visitVarInsn(ALOAD, 2);
            h.visitFieldInsn(GETFIELD, cn.name, "oalgo$griefVal", "Z");
            h.visitInsn(IRETURN);

            h.visitLabel(lMiss);
            h.visitFrame(F_FULL, 3, new Object[]{SERVER_LEVEL, ENTITY, cn.name}, 0, new Object[]{});
            h.visitVarInsn(ALOAD, 0);
            h.visitVarInsn(ALOAD, 1);
            h.visitMethodInsn(INVOKESTATIC, "net/neoforged/neoforge/event/EventHooks", "canEntityGrief", "(L" + SERVER_LEVEL + ";L" + ENTITY + ";)Z", false);
            h.visitVarInsn(ISTORE, 3);
            h.visitVarInsn(ALOAD, 2);
            h.visitVarInsn(ALOAD, 1);
            h.visitFieldInsn(GETFIELD, ENTITY, "tickCount", "I");
            h.visitInsn(ICONST_1);
            h.visitInsn(IADD);
            h.visitFieldInsn(PUTFIELD, cn.name, "oalgo$griefTick", "I");
            h.visitVarInsn(ALOAD, 2);
            h.visitVarInsn(ILOAD, 3);
            h.visitFieldInsn(PUTFIELD, cn.name, "oalgo$griefVal", "Z");
            h.visitVarInsn(ILOAD, 3);
            h.visitInsn(IRETURN);

            h.visitLabel(lEval);
            h.visitFrame(F_FULL, 2, new Object[]{SERVER_LEVEL, ENTITY}, 0, new Object[]{});
            h.visitVarInsn(ALOAD, 0);
            h.visitVarInsn(ALOAD, 1);
            h.visitMethodInsn(INVOKESTATIC, "net/neoforged/neoforge/event/EventHooks", "canEntityGrief", "(L" + SERVER_LEVEL + ";L" + ENTITY + ";)Z", false);
            h.visitInsn(IRETURN);
            h.visitMaxs(0, 0);
            h.visitEnd();
            cn.methods.add(h);
        }
        return edits;
    }

    // =========================================================================
    // 7. BOMD
    // =========================================================================
    private static int patchBomd(String cls, ClassNode cn) {
        if (cls.endsWith("LevitationBlockEntity.class")) {
            return patchLevitationBE(cn);
        }
        // GauntletStructureRepair, LichStructureRepair, ObsidilithStructureRepair, BlossomAction
        int edits = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi
                        && SERVER_LEVEL.equals(mi.owner)
                        && "setBlockAndUpdate".equals(mi.name)
                        && ("(L" + BP + ";L" + BS + ";)Z").equals(mi.desc)) {
                    mn.instructions.set(n, new MethodInsnNode(
                        INVOKESTATIC, cn.name, "oalgo$setBlockFlag2",
                        "(L" + SERVER_LEVEL + ";L" + BP + ";L" + BS + ";)Z", false
                    ));
                    edits++;
                }
                n = next;
            }
        }
        if (edits > 0) {
            MethodNode h = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$setBlockFlag2",
                "(L" + SERVER_LEVEL + ";L" + BP + ";L" + BS + ";)Z", null, null
            );
            h.visitCode();
            h.visitVarInsn(ALOAD, 0);
            h.visitVarInsn(ALOAD, 1);
            h.visitVarInsn(ALOAD, 2);
            h.visitInsn(ICONST_2);
            h.visitMethodInsn(INVOKEVIRTUAL, SERVER_LEVEL, "setBlock", "(L" + BP + ";L" + BS + ";I)Z", false);
            h.visitInsn(IRETURN);
            h.visitMaxs(0, 0);
            h.visitEnd();
            cn.methods.add(h);
        }
        return edits;
    }

    private static int patchLevitationBE(ClassNode cn) {
        MethodNode m = findMethod(cn, "tick", null);
        if (m == null) return 0;
        // Replace body from ALOAD 4; getfield minX (offset 75) through second GOTO 196 (offset 262)
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (start == null && n instanceof FieldInsnNode fi && AABB.equals(fi.owner) && "minX".equals(fi.name)) {
                start = prevReal(n); // ALOAD 4
            }
            if (n instanceof MethodInsnNode mi && "build".equals(mi.name) && mi.owner.contains("ClientParticleBuilder")) {
                end = n;
            }
        }
        if (start == null || end == null) return 0;
        // Include trailing GOTO after end
        AbstractInsnNode trail = nextReal(end);
        AbstractInsnNode stopAt = (trail instanceof JumpInsnNode && trail.getOpcode() == GOTO) ? trail.getNext() : end.getNext();
        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 4));
        call.add(new VarInsnNode(ALOAD, 7));
        call.add(new MethodInsnNode(
            INVOKESTATIC, cn.name, "oalgo$spawnEdgeParticles",
            "(L" + AABB + ";L" + PLAYER + ";)V", false
        ));
        AbstractInsnNode cur = start;
        AbstractInsnNode insertAt = stopAt;
        while (cur != null && cur != stopAt) {
            AbstractInsnNode nxt = cur.getNext();
            m.instructions.remove(cur);
            cur = nxt;
        }
        // Remove stale inner-loop F_CHOP(2) FrameNode left right before the outer `goto 53`.
        for (AbstractInsnNode f = stopAt; f != null && f.getOpcode() < 0; ) {
            AbstractInsnNode nxt = f.getNext();
            if (f instanceof FrameNode) {
                if (insertAt == f) insertAt = nxt;
                m.instructions.remove(f);
            }
            f = nxt;
        }
        m.instructions.insertBefore(insertAt, call);

        // Emit zero-boxing helper (unrolls minX, maxX, minZ, maxZ directly onto primitives)
        String factoryOwner = "com/cerbon/bosses_of_mass_destruction/block/custom/LevitationBlockEntity$Particles";
        String builder = "com/cerbon/cerbons_api/api/general/particle/ClientParticleBuilder";
        String randUtils = "com/cerbon/cerbons_api/api/static_utilities/RandomUtils";
        MethodNode h = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$spawnEdgeParticles",
            "(L" + AABB + ";L" + PLAYER + ";)V", null, null
        );
        // 0=box, 1=player, 2..3=cx, 4..5=cz, 6..7=sx, 8..9=sz, 10=factory
        h.visitCode();
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEVIRTUAL, AABB, "getCenter", "()L" + VEC3 + ";", false);
        h.visitInsn(DUP);
        h.visitFieldInsn(GETFIELD, VEC3, "x", "D");
        h.visitVarInsn(DSTORE, 2);
        h.visitFieldInsn(GETFIELD, VEC3, "z", "D");
        h.visitVarInsn(DSTORE, 4);
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEVIRTUAL, AABB, "getXsize", "()D", false);
        h.visitVarInsn(DSTORE, 6);
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEVIRTUAL, AABB, "getZsize", "()D", false);
        h.visitVarInsn(DSTORE, 8);
        h.visitFieldInsn(GETSTATIC, factoryOwner, "particlesFactory", "L" + builder + ";");
        h.visitVarInsn(ASTORE, 10);

        // minX, maxX
        for (String fld : new String[]{"minX", "maxX"}) {
            h.visitVarInsn(ALOAD, 10);
            h.visitVarInsn(ALOAD, 0);
            h.visitFieldInsn(GETFIELD, AABB, fld, "D");
            h.visitVarInsn(ALOAD, 1);
            h.visitVarInsn(DLOAD, 4);
            h.visitVarInsn(DLOAD, 8);
            h.visitLdcInsn(Double.valueOf(0.5d));
            h.visitMethodInsn(INVOKESTATIC, randUtils, "randDouble", "(D)D", false);
            h.visitInsn(DMUL);
            h.visitInsn(DADD);
            h.visitMethodInsn(INVOKESTATIC, cn.name, "randYPos", "(DL" + PLAYER + ";D)L" + VEC3 + ";", false);
            h.visitFieldInsn(GETSTATIC, VEC3, "ZERO", "L" + VEC3 + ";");
            h.visitMethodInsn(INVOKEVIRTUAL, builder, "build", "(L" + VEC3 + ";L" + VEC3 + ";)V", false);
        }
        // minZ, maxZ
        for (String fld : new String[]{"minZ", "maxZ"}) {
            h.visitVarInsn(ALOAD, 10);
            h.visitVarInsn(DLOAD, 2);
            h.visitVarInsn(DLOAD, 6);
            h.visitLdcInsn(Double.valueOf(0.5d));
            h.visitMethodInsn(INVOKESTATIC, randUtils, "randDouble", "(D)D", false);
            h.visitInsn(DMUL);
            h.visitInsn(DADD);
            h.visitVarInsn(ALOAD, 1);
            h.visitVarInsn(ALOAD, 0);
            h.visitFieldInsn(GETFIELD, AABB, fld, "D");
            h.visitMethodInsn(INVOKESTATIC, cn.name, "randYPos", "(DL" + PLAYER + ";D)L" + VEC3 + ";", false);
            h.visitFieldInsn(GETSTATIC, VEC3, "ZERO", "L" + VEC3 + ";");
            h.visitMethodInsn(INVOKEVIRTUAL, builder, "build", "(L" + VEC3 + ";L" + VEC3 + ";)V", false);
        }
        h.visitInsn(RETURN);
        h.visitMaxs(0, 0);
        h.visitEnd();
        cn.methods.add(h);
        return 1;
    }
}
"""


def _compile_transformer(tdir: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = find_java_tools()
    src = tdir / "OptMobsBossesTransformer.java"
    src.write_text(JAVA_TRANSFORMER, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)
    return java, f"{tdir}{os.pathsep}{asm_cp}"


def _find_dead_arphex_entries(zf: zipfile.ZipFile) -> set[str]:
    names = set(zf.namelist())
    drop: set[str] = set()
    for n in names:
        if n.endswith("/"):
            continue
        if n.lower().endswith(".psd"):
            drop.add(n)
            continue
        if n.startswith("assets/arphex/animations/"):
            rel = n[len("assets/arphex/animations/"):]
            g = "assets/arphex/geckolib/animations/" + rel
            if g in names and zf.getinfo(n).CRC == zf.getinfo(g).CRC:
                drop.add(n)
        elif n.startswith("assets/arphex/geo/"):
            rel = n[len("assets/arphex/geo/"):]
            g = "assets/arphex/geckolib/models/" + rel
            if g in names and zf.getinfo(n).CRC == zf.getinfo(g).CRC:
                drop.add(n)
    return drop


def _patch_cataclysm_sounds(raw: bytes) -> tuple[bytes, bool]:
    text = raw.decode("utf-8")
    data = json.loads(text)
    entry = data.get("black_hole_loop")
    if not isinstance(entry, dict):
        return raw, False
    sounds = entry.get("sounds")
    if not isinstance(sounds, list):
        return raw, False
    changed = False
    for s in sounds:
        if isinstance(s, dict) and s.get("name") == "cataclysm:entity/black_hole_opening":
            s["name"] = "cataclysm:entity/black_hole_loop"
            changed = True
    if not changed:
        return raw, False
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), True


def _check_jar(jar_path: Path) -> tuple[bool, list[str]]:
    issues: list[str] = []
    if not jar_path.is_file():
        return False, [f"MISSING_JAR:{jar_path.name}"]
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for cls in MARKER_CLASSES[jar_path.name]:
            if cls not in names:
                issues.append(f"MISSING_CLASS:{cls}")
            elif MARKER_BYTES not in zf.read(cls):
                issues.append(f"UNPATCHED:{cls}")
        if jar_path.name == "arphex-26.4.jar":
            dead = _find_dead_arphex_entries(zf)
            if dead:
                issues.append(f"DEAD_GECKO_DUPS:{len(dead)}")
        elif jar_path.name == "macabre-26.4.jar":
            for d in DEAD_MACABRE_ENTRIES:
                if d in names:
                    issues.append(f"DEAD_ASSET:{d}")
        elif jar_path.name == "Cataclysm-Suite-26.4.jar":
            _, needs_fix = _patch_cataclysm_sounds(zf.read("assets/cataclysm/sounds.json"))
            if needs_fix:
                issues.append("SOUNDS_BLACK_HOLE_LOOP_WRONG")
    return len(issues) == 0, issues


def _jar_id(name: str) -> str:
    return {
        "mowziesmobs-26.4-1.8.2.jar": "mowziesmobs",
        "arphex-26.4.jar": "arphex",
        "macabre-26.4.jar": "macabre",
        "friendsandfoes-neoforge-5.0.7+mc26.4.jar": "friendsandfoes",
        "IceAndFire-Suite-26.4.jar": "iceandfire",
        "Cataclysm-Suite-26.4.jar": "cataclysm",
        "BOMD-Suite-26.4.jar": "bomd",
    }[name]


def _apply_jar(jar_path: Path, java_exe: str, cp: str, tdir: Path) -> bool:
    ok, _ = _check_jar(jar_path)
    if ok:
        print(f"ALREADY_APPLIED {jar_path.name}")
        return False

    jid = _jar_id(jar_path.name)
    targets = set(MARKER_CLASSES[jar_path.name])
    replacements: dict[str, bytes] = {}
    drops: set[str] = set()

    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        if jar_path.name == "arphex-26.4.jar":
            drops |= _find_dead_arphex_entries(zin)
        elif jar_path.name == "macabre-26.4.jar":
            drops |= {d for d in DEAD_MACABRE_ENTRIES if d in names}
        elif jar_path.name == "Cataclysm-Suite-26.4.jar":
            new_sj, ch = _patch_cataclysm_sounds(zin.read("assets/cataclysm/sounds.json"))
            if ch:
                replacements["assets/cataclysm/sounds.json"] = new_sj

        for cls in sorted(targets):
            if cls not in names:
                raise FileNotFoundError(f"{jar_path.name}: missing class {cls}")
            raw = zin.read(cls)
            if MARKER_BYTES in raw:
                continue
            in_f = tdir / "in.class"
            out_f = tdir / "out.class"
            in_f.write_bytes(raw)
            res = subprocess.run(
                [java_exe, "-cp", cp, "OptMobsBossesTransformer", jid, cls, str(in_f), str(out_f)],
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                raise RuntimeError(f"Transform failed {jar_path.name}::{cls}\nSTDOUT:{res.stdout}\nSTDERR:{res.stderr}")
            print(f"  [{jid}] {res.stdout.strip()}")
            replacements[cls] = out_f.read_bytes()

    if not replacements and not drops:
        return False

    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                fn = info.filename
                if is_signature_entry(fn) or fn in drops:
                    continue
                data = replacements.get(fn)
                if data is None:
                    data = zin.read(fn)
                out_zi = zipfile.ZipInfo(fn, date_time=info.date_time)
                out_zi.external_attr = info.external_attr
                out_zi.internal_attr = info.internal_attr
                out_zi.create_system = info.create_system
                out_zi.comment = info.comment
                out_zi.extra = b""
                fn_low = fn.lower()
                if info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")) or info.compress_type == zipfile.ZIP_STORED:
                    out_zi.compress_type = zipfile.ZIP_STORED
                    out_zi.file_size = len(data)
                    out_zi.compress_size = len(data)
                    out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
        print(f"UPDATED {jar_path.name}: replaced={len(replacements)}, dropped={len(drops)}")
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 mob/boss/worldgen optimization patcher.")
    parser.add_argument("--mods", type=Path, required=True, help="Directory containing the 7 target JARs")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check (exit 0 iff all 7 JARs patched)")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently in --mods")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional OW2 ASM 9 JAR directory")
    args = parser.parse_args()

    mods_dir = args.mods.resolve()
    if args.check:
        all_ok = True
        for jn in JAR_LIST:
            ok, issues = _check_jar(mods_dir / jn)
            status = "OK" if ok else f"MISSING({len(issues)}: {', '.join(issues[:4])})"
            print(f"CHECK {jn}: {status}")
            if not ok:
                all_ok = False
        return 0 if all_ok else 1

    asm_cp = find_asm_classpath(args.asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_opt_mobs_") as td:
        tdir = Path(td)
        java_exe, cp = _compile_transformer(tdir, asm_cp)
        for jn in JAR_LIST:
            jp = mods_dir / jn
            if not jp.is_file():
                print(f"ERROR: missing JAR {jp}", file=sys.stderr)
                return 2
            _apply_jar(jp, java_exe, cp, tdir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
