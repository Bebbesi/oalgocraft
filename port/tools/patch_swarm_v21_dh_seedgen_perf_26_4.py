#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x performance & stability patcher for
DistantHorizons and DistantHorizonsSeedGen on MC 26.4 / NeoForge 26.4.

Targets (--target):
  dh        DistantHorizons-3.4.1-26.4-fabric-neoforge.jar
            (composes cleanly on top of #314 lazy-dim init & #325 disconnect fix):
            1. ChunkUpdateQueueManager: eliminates the 100%-core busy-spin loop
               (37.91% of total dedicated server CPU in JFR) where
               runQueueingLoop() spun continuously on updateQueue.peekClosest()
               during the 250ms UPDATE_DEBOUNCE_NANOS window (or when the
               builder executor was unavailable) whenever preUpdateQueue was
               empty and updateQueue was non-empty. Uses timed monitor wait
               (1..250ms, woken immediately by addItemToQueue.notifyAll()) and
               re-checks empty state inside the monitor to prevent lost wakeups.
            2. WorldGenerationQueue: suppresses spurious ERROR stack traces
               ("Error generating data for pos: ...") in
               lambda$startWorldGenTaskGroup$1 when the queue is already closing
               (generatorClosingFuture != null) or when server configs have
               unloaded during world shutdown.
            3. Initializer & AbstractModInitializer: downgrades non-actionable
               startup notices (Java.awt.headless, G1 Garbage collector detected,
               and expected Alex's Caves / Chunky partial-compat notices) from
               DhLogger.warn to DhLogger.info while preserving all behavior
               (Chunky disableUnchangedChunkCheck API override, chat warnings).
            4. FullDataToRenderDataTransformer: removes legacy pre-1.13
               "minecraft:snow_layer" fallback from the snowLayerBlockStates
               lookup array (retaining "minecraft:snow"), eliminating the
               BlockStateWrapper WARN on MC 26.4.

  seedgen   DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar
            (composes cleanly on top of #332/#334/#335/#336):
            1. seedrenderer.dh.mixins.json: removes the 6 DH 3.4.1-incompatible
               mixins (ExtendedLodBlazeShaderMixin, ExtendedLodBlazeUniformMixin,
               ExtendedLodStampMixin, RetrievalQueueDepthMixin,
               SchedulerPriorityMixin, StandInTerrainMixin) that DhMixinPlugin
               always skips with WARN.
            2. GpuSelfTest: skips OpenGL compute shader self-test when
               GlCapabilities reports maxWorkGroupInvocations <= 0 or
               maxComputeStorageBlocks <= 0 (Vulkan/RenderPearl), eliminating
               the startup selftest WARN.
            3. TreeGrower$StandIn: answers getWorldBorder, getLightEngine,
               getSeaLevel, getChunkSource, and
               getEntities/getEntitiesOfClass/getNearbyEntities in invoke() via
               OalgoSeedGenPerfHelper (eliminating non-fatal stand-in NPEs
               including Alex's Mobs EventBus finalizeMobSpawn NPE on
               DH-World Gen Thread), and instantiates OalgoSilentEmptyChunk
               (EmptyLevelChunk subclass with no-op markPosForPostProcessing)
               to eliminate ChunkAccess post-processing WARNs.
            4. BiomeTrees$Parser & TreeGrower:
               - Filters underground GenerationStep.Decoration steps
                 (UNDERGROUND_STRUCTURES, STRONGHOLDS, UNDERGROUND_ORES,
                 UNDERGROUND_DECORATION, FLUID_SPRINGS) out of BiomeTrees$Parser.rule
                 so underground ores/caves/springs are neither JSON-encoded/dry-run
                 at world bind nor painted per-chunk on DH-World Gen Threads.
               - Skips non-tree mob-spawner/ore/cave/crop features (e.g.
                 iceandfire:spawn_wandering_cyclops, spawn_death_worm,
                 myrmex_hive_jungle, minersdelight:wild_crop,
                 upgrade_aquatic:driftwood) before Feature.DIRECT_CODEC encode
                 and 33x stand-in dry-runs; marks non-surface/mob features as
                 non-painting so PaintedChunks never invokes them per chunk.
               - Marks features that throw during TreeGrower.growFeature so
                 TreeGrower.grow aborts immediately instead of retrying all 10
                 fallback grounds, skips Nether/End fallback grounds for
                 Overworld biomes, and breaks BiomeTrees$Parser.grow after
                 variant 0 returns empty across all grounds.
            5. SeedWorldGenerator & ModStructures$World:
               - Adds volatile oalgo$closed flag set in close(), resets shutdown
                 state on new generator construction, early-exits generate()
                 when closed, suppresses ERROR/WARN spam on post-unload
                 "before config is loaded" IllegalStateException, and aborts
                 ModStructures$World.collect()'s 426-structure loop immediately
                 on config-unloaded shutdown (eliminating 222x WARNs, 2x ERRORs,
                 and the 8s shutdown stall).
            6. SeedGenConfig & ThroughputLimits:
               - Defaults SeedGenConfig.THROUGHPUT from AGGRESSIVE (queueScale=4,
                 inFlightScale=4, renderBudgetScale=8) to BALANCED (1/2/4) and
                 ThroughputLimits.RENDER_YIELD_QUEUE from Integer.MAX_VALUE to
                 64 (still overridable via -Dseedrenderer.renderYieldQueue),
                 reining in background DH/SeedGen Eden allocation churn.
            7. NeoForgePlatform.dynamicRegistries:
               - Returns RegistryDataLoader.WORLD_REGISTRIES (which NeoForge's
                 DataPackRegistriesHooks.captureWorldRegistries populates with
                 all vanilla + modded dynamic world registries, WITHOUT
                 DIMENSION_REGISTRIES) instead of
                 DataPackRegistriesHooks.getWorldRegistriesWithDimensions().
                 ClientWorldgen.attempt() explicitly loads DIMENSION_REGISTRIES
                 in Pass 2 after WORLD_REGISTRIES are frozen and tags bound;
                 including minecraft:dimension in Pass 1 raced against
                 minecraft:worldgen/noise_settings, throwing unbound
                 the_bumblezone:bz_noise_settings RegistryDataLoader ERRORs and
                 forcing MP clients to fall back to vanilla worldgen.

Uses ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
Strict precondition guards exit with code 2 on unexpected bytecode or missing entries.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, ZIP_STORED JiJ.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

DH_TARGET_CLASSES: tuple[str, ...] = (
    "com/seibel/distanthorizons/core/api/internal/chunkUpdating/ChunkUpdateQueueManager.class",
    "com/seibel/distanthorizons/core/generation/queues/WorldGenerationQueue.class",
    "com/seibel/distanthorizons/core/Initializer.class",
    "com/seibel/distanthorizons/common/AbstractModInitializer.class",
    "com/seibel/distanthorizons/core/dataObjects/transformers/FullDataToRenderDataTransformer.class",
)

SEEDGEN_MIXIN_JSON = "seedrenderer.dh.mixins.json"
SEEDGEN_INCOMPAT_DH341_MIXINS = {
    "ExtendedLodBlazeShaderMixin",
    "ExtendedLodBlazeUniformMixin",
    "ExtendedLodStampMixin",
    "RetrievalQueueDepthMixin",
    "SchedulerPriorityMixin",
    "StandInTerrainMixin",
}

SEEDGEN_HELPER_CLASS = "mobius/seedrenderer/compat/OalgoSeedGenPerfHelper.class"
SEEDGEN_SILENT_CHUNK_CLASS = "mobius/seedrenderer/compat/OalgoSilentEmptyChunk.class"
SEEDGEN_EXTRA_CLASSES: tuple[str, ...] = (
    SEEDGEN_HELPER_CLASS,
    SEEDGEN_SILENT_CHUNK_CLASS,
)

SEEDGEN_TARGET_CLASSES: tuple[str, ...] = (
    "mobius/seedrenderer/gpu/GpuSelfTest.class",
    "mobius/seedrenderer/dh/TreeGrower$StandIn.class",
    "mobius/seedrenderer/dh/TreeGrower.class",
    "mobius/seedrenderer/dh/TreeGrower$Grown.class",
    "mobius/seedrenderer/dh/TreeGrower$World.class",
    "mobius/seedrenderer/dh/BiomeTrees$Parser.class",
    "mobius/seedrenderer/dh/SeedWorldGenerator.class",
    "mobius/seedrenderer/dh/ModStructures$World.class",
    "mobius/seedrenderer/config/SeedGenConfig.class",
    "mobius/seedrenderer/dh/ThroughputLimits.class",
    "mobius/seedrenderer/neoforge/NeoForgePlatform.class",
)

JAVA_PATCHER_SOURCE = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.ListIterator;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InnerClassNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class DhSeedGenPerfPatcher implements Opcodes {
    private static final int EXIT_UP_TO_DATE = 0;
    private static final int EXIT_PENDING = 1;
    private static final int EXIT_ERROR = 2;

    // DistantHorizons types
    private static final String DH_CUQM =
            "com/seibel/distanthorizons/core/api/internal/chunkUpdating/ChunkUpdateQueueManager";
    private static final String DH_CPQ =
            "com/seibel/distanthorizons/core/api/internal/chunkUpdating/ChunkPosQueue";
    private static final String DH_CUD =
            "com/seibel/distanthorizons/core/api/internal/chunkUpdating/ChunkUpdateData";
    private static final String DH_TPU =
            "com/seibel/distanthorizons/core/util/threading/ThreadPoolUtil";
    private static final String DH_EXEC =
            "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor";
    private static final String DH_LOGGER =
            "com/seibel/distanthorizons/core/logging/DhLogger";
    private static final String DH_WGQ =
            "com/seibel/distanthorizons/core/generation/queues/WorldGenerationQueue";
    private static final String DH_EX_UTIL =
            "com/seibel/distanthorizons/core/util/ExceptionUtil";
    private static final String DH_INIT =
            "com/seibel/distanthorizons/core/Initializer";
    private static final String DH_ABS_INIT =
            "com/seibel/distanthorizons/common/AbstractModInitializer";
    private static final String DH_FULL_TO_RENDER =
            "com/seibel/distanthorizons/core/dataObjects/transformers/FullDataToRenderDataTransformer";

    // SeedGen types
    private static final String SG_HELPER =
            "mobius/seedrenderer/compat/OalgoSeedGenPerfHelper";
    private static final String SG_SILENT_CHUNK =
            "mobius/seedrenderer/compat/OalgoSilentEmptyChunk";
    private static final String SG_GPU_SELF =
            "mobius/seedrenderer/gpu/GpuSelfTest";
    private static final String SG_GL_CAP =
            "mobius/seedrenderer/gpu/GlCapabilities";
    private static final String SG_GL_TIER =
            "mobius/seedrenderer/gpu/GlCapabilities$Tier";
    private static final String SG_STANDIN =
            "mobius/seedrenderer/dh/TreeGrower$StandIn";
    private static final String SG_TG_WORLD =
            "mobius/seedrenderer/dh/TreeGrower$World";
    private static final String SG_TG_GROWN =
            "mobius/seedrenderer/dh/TreeGrower$Grown";
    private static final String SG_TG =
            "mobius/seedrenderer/dh/TreeGrower";
    private static final String SG_BT_PARSER =
            "mobius/seedrenderer/dh/BiomeTrees$Parser";
    private static final String SG_SWG =
            "mobius/seedrenderer/dh/SeedWorldGenerator";
    private static final String SG_MS_WORLD =
            "mobius/seedrenderer/dh/ModStructures$World";
    private static final String SG_CONFIG =
            "mobius/seedrenderer/config/SeedGenConfig";
    private static final String SG_THROUGHPUT =
            "mobius/seedrenderer/config/SeedGenConfig$Throughput";
    private static final String SG_LIMITS =
            "mobius/seedrenderer/dh/ThroughputLimits";
    private static final String SG_NF_PLATFORM =
            "mobius/seedrenderer/neoforge/NeoForgePlatform";
    private static final String MC_REG_LOADER =
            "net/minecraft/resources/RegistryDataLoader";
    private static final String NF_DP_HOOKS =
            "net/neoforged/neoforge/registries/DataPackRegistriesHooks";
    private static final String MC_BLOCKSTATE =
            "net/minecraft/world/level/block/state/BlockState";
    private static final String MC_BLOCK =
            "net/minecraft/world/level/block/Block";
    private static final String MC_BLOCKS =
            "net/minecraft/world/level/block/Blocks";
    private static final String MC_LEVEL =
            "net/minecraft/world/level/Level";
    private static final String MC_SERVER_LEVEL =
            "net/minecraft/server/level/ServerLevel";
    private static final String MC_CHUNK_SOURCE =
            "net/minecraft/world/level/chunk/ChunkSource";
    private static final String MC_SERVER_CHUNK_CACHE =
            "net/minecraft/server/level/ServerChunkCache";
    private static final String MC_EMPTY_CHUNK =
            "net/minecraft/world/level/chunk/EmptyLevelChunk";
    private static final String MC_CHUNK_POS =
            "net/minecraft/world/level/ChunkPos";
    private static final String MC_BLOCK_POS =
            "net/minecraft/core/BlockPos";
    private static final String MC_HOLDER =
            "net/minecraft/core/Holder";
    private static final String MC_WORLDBORDER =
            "net/minecraft/world/level/border/WorldBorder";
    private static final String MC_LIGHTENGINE =
            "net/minecraft/world/level/lighting/LevelLightEngine";
    private static final String MC_BIOME_GEN =
            "net/minecraft/world/level/biome/BiomeGenerationSettings";

    public static void main(String[] args) {
        if (args.length != 3) {
            System.err.println("Usage: DhSeedGenPerfPatcher <check|apply> <dh|seedgen> <workDir>");
            System.exit(EXIT_ERROR);
        }
        String mode = args[0];
        String target = args[1];
        Path dir = Path.of(args[2]);
        boolean apply;
        if ("check".equals(mode)) {
            apply = false;
        } else if ("apply".equals(mode)) {
            apply = true;
        } else {
            System.err.println("Invalid mode: " + mode);
            System.exit(EXIT_ERROR);
            return;
        }
        try {
            boolean pending;
            if ("dh".equals(target)) {
                pending = patchDh(dir, apply);
            } else if ("seedgen".equals(target)) {
                pending = patchSeedGen(dir, apply);
            } else {
                throw new IllegalArgumentException("Unknown target: " + target);
            }
            if (!apply && pending) {
                System.exit(EXIT_PENDING);
            }
            System.exit(EXIT_UP_TO_DATE);
        } catch (Throwable t) {
            System.err.println("PATCH_ERROR[" + target + "]: " + t.getMessage());
            t.printStackTrace(System.err);
            System.exit(EXIT_ERROR);
        }
    }

    private static ClassNode readClass(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClass(Path path, ClassNode cn) throws IOException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(path, cw.toByteArray());
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return mn;
    }

    private static MethodNode requireMethodByName(ClassNode cn, String name) {
        MethodNode found = null;
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name)) {
                if (found != null) {
                    throw new IllegalStateException("Ambiguous method " + cn.name + "." + name);
                }
                found = mn;
            }
        }
        if (found == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name);
        }
        return found;
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) {
                return fn;
            }
        }
        return null;
    }

    private static void requireField(ClassNode cn, String name, String desc) {
        FieldNode fn = findField(cn, name);
        if (fn == null || !desc.equals(fn.desc)) {
            throw new IllegalStateException(
                    "Missing field " + cn.name + "." + name + ":" + desc);
        }
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof org.objectweb.asm.tree.LineNumberNode
                || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && (cur instanceof org.objectweb.asm.tree.LineNumberNode
                || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static boolean hasCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    // =========================================================================
    // TARGET 1: DistantHorizons
    // =========================================================================
    private static boolean patchDh(Path dir, boolean apply) throws IOException {
        boolean pending = false;
        pending |= patchDhChunkUpdateQueueManager(dir.resolve(DH_CUQM + ".class"), apply);
        pending |= patchDhWorldGenerationQueue(dir.resolve(DH_WGQ + ".class"), apply);
        pending |= patchDhInitializer(dir.resolve(DH_INIT + ".class"), apply);
        pending |= patchDhAbstractModInitializer(dir.resolve(DH_ABS_INIT + ".class"), apply);
        pending |= patchDhFullDataToRenderDataTransformer(dir.resolve(DH_FULL_TO_RENDER + ".class"), apply);
        return pending;
    }

    private static boolean patchDhInitializer(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        MethodNode preInit = requireMethod(cn, "preConfigInit", "()V");
        MethodNode postInit = requireMethod(cn, "postConfigInit", "()V");

        // 1. preConfigInit(): "Java.awt.headless is false..." DhLogger.warn -> info
        MethodInsnNode headlessLog = null;
        for (AbstractInsnNode n = preInit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s
                    && s.startsWith("Java.awt.headless is false.")) {
                AbstractInsnNode cur = n.getNext();
                for (int steps = 0; cur != null && steps < 12; steps++, cur = cur.getNext()) {
                    if (cur instanceof MethodInsnNode mi
                            && DH_LOGGER.equals(mi.owner)
                            && "(Ljava/lang/String;[Ljava/lang/Object;)V".equals(mi.desc)
                            && ("warn".equals(mi.name) || "info".equals(mi.name))) {
                        headlessLog = mi;
                        break;
                    }
                }
                break;
            }
        }
        if (headlessLog == null) {
            throw new IllegalStateException("DH Initializer.preConfigInit missing Java.awt.headless log call");
        }

        // 2. postConfigInit(): logGarbageCollectorWarning -> DhLogger.warn -> info
        MethodInsnNode gcLog = null;
        for (AbstractInsnNode n = postInit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETSTATIC
                    && "logGarbageCollectorWarning".equals(fi.name)) {
                AbstractInsnNode cur = n.getNext();
                for (int steps = 0; cur != null && steps < 40; steps++, cur = cur.getNext()) {
                    if (cur instanceof FieldInsnNode stopFi
                            && "showGarbageCollectorWarning".equals(stopFi.name)) {
                        break;
                    }
                    if (cur instanceof MethodInsnNode mi
                            && DH_LOGGER.equals(mi.owner)
                            && "(Ljava/lang/String;[Ljava/lang/Object;)V".equals(mi.desc)
                            && ("warn".equals(mi.name) || "info".equals(mi.name))) {
                        gcLog = mi;
                        break;
                    }
                }
                break;
            }
        }
        if (gcLog == null) {
            throw new IllegalStateException("DH Initializer.postConfigInit missing G1GC log call");
        }

        boolean pending = "warn".equals(headlessLog.name) || "warn".equals(gcLog.name);
        if (!pending) {
            return false;
        }
        if (!apply) {
            return true;
        }
        headlessLog.name = "info";
        gcLog.name = "info";
        writeClass(path, cn);
        return true;
    }

    private static boolean patchDhAbstractModInitializer(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        MethodNode mCompat = requireMethod(cn, "logIncompatibilityWarnings", "()V");

        // 1. Alex's Caves log call (between "alexscaves" and "wwoo")
        MethodInsnNode alexLog = null;
        for (AbstractInsnNode n = mCompat.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "alexscaves".equals(ldc.cst)) {
                AbstractInsnNode cur = n.getNext();
                for (int steps = 0; cur != null && steps < 40; steps++, cur = cur.getNext()) {
                    if (cur instanceof LdcInsnNode stopLdc && "wwoo".equals(stopLdc.cst)) {
                        break;
                    }
                    if (cur instanceof MethodInsnNode mi
                            && DH_LOGGER.equals(mi.owner)
                            && "(Ljava/lang/String;[Ljava/lang/Object;)V".equals(mi.desc)
                            && ("warn".equals(mi.name) || "info".equals(mi.name))) {
                        alexLog = mi;
                        break;
                    }
                }
                break;
            }
        }
        if (alexLog == null) {
            throw new IllegalStateException("DH AbstractModInitializer.logIncompatibilityWarnings missing alexscaves log call");
        }

        // 2. Chunky log call (between "org.popcraft.chunky.api.ChunkyAPI" and disableUnchangedChunkCheck)
        MethodInsnNode chunkyLog = null;
        for (AbstractInsnNode n = mCompat.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "org.popcraft.chunky.api.ChunkyAPI".equals(ldc.cst)) {
                AbstractInsnNode cur = n.getNext();
                for (int steps = 0; cur != null && steps < 60; steps++, cur = cur.getNext()) {
                    if (cur instanceof FieldInsnNode stopFi
                            && "disableUnchangedChunkCheck".equals(stopFi.name)) {
                        break;
                    }
                    if (cur instanceof MethodInsnNode mi
                            && DH_LOGGER.equals(mi.owner)
                            && "(Ljava/lang/String;[Ljava/lang/Object;)V".equals(mi.desc)
                            && ("warn".equals(mi.name) || "info".equals(mi.name))) {
                        chunkyLog = mi;
                        break;
                    }
                }
                break;
            }
        }
        if (chunkyLog == null) {
            throw new IllegalStateException("DH AbstractModInitializer.logIncompatibilityWarnings missing Chunky log call");
        }

        boolean pending = "warn".equals(alexLog.name) || "warn".equals(chunkyLog.name);
        if (!pending) {
            return false;
        }
        if (!apply) {
            return true;
        }
        alexLog.name = "info";
        chunkyLog.name = "info";
        writeClass(path, cn);
        return true;
    }

    private static boolean patchDhFullDataToRenderDataTransformer(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        requireField(cn, "snowLayerBlockStates", "Ljava/util/HashSet;");
        MethodNode mTrans = requireMethodByName(cn, "setRenderColumnView");

        // Locate snowLayerBlockStates string array:
        // Original: ICONST_2, ANEWARRAY String, DUP, ICONST_0, LDC "minecraft:snow", AASTORE,
        //           DUP, ICONST_1, LDC "minecraft:snow_layer", AASTORE
        // Patched:  ICONST_1, ANEWARRAY String, DUP, ICONST_0, LDC "minecraft:snow", AASTORE
        AbstractInsnNode snowLdc = null;
        AbstractInsnNode snowLayerLdc = null;
        for (AbstractInsnNode n = mTrans.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc) {
                if ("minecraft:snow".equals(ldc.cst)) {
                    snowLdc = ldc;
                } else if ("minecraft:snow_layer".equals(ldc.cst)) {
                    snowLayerLdc = ldc;
                }
            }
        }
        if (snowLdc == null) {
            throw new IllegalStateException("FullDataToRenderDataTransformer missing minecraft:snow lookup");
        }

        // Verify array construction before snowLdc:
        AbstractInsnNode iZero = prevReal(snowLdc);
        AbstractInsnNode dup0 = prevReal(iZero);
        AbstractInsnNode newArr = prevReal(dup0);
        AbstractInsnNode arrLen = prevReal(newArr);
        if (iZero == null || iZero.getOpcode() != ICONST_0
                || dup0 == null || dup0.getOpcode() != DUP
                || !(newArr instanceof TypeInsnNode tin) || tin.getOpcode() != ANEWARRAY
                || !"java/lang/String".equals(tin.desc)
                || arrLen == null) {
            throw new IllegalStateException("FullDataToRenderDataTransformer unexpected snow array init");
        }

        if (snowLayerLdc == null) {
            if (arrLen.getOpcode() == ICONST_1) {
                return false;
            }
            throw new IllegalStateException("FullDataToRenderDataTransformer snow_layer absent with unexpected array length");
        }

        // Verify exact 2-element array tail:
        AbstractInsnNode aastore0 = nextReal(snowLdc);
        AbstractInsnNode dup1 = nextReal(aastore0);
        AbstractInsnNode iOne = nextReal(dup1);
        AbstractInsnNode aastore1 = nextReal(snowLayerLdc);
        if (arrLen.getOpcode() != ICONST_2
                || aastore0 == null || aastore0.getOpcode() != AASTORE
                || dup1 == null || dup1.getOpcode() != DUP
                || iOne == null || iOne.getOpcode() != ICONST_1
                || nextReal(iOne) != snowLayerLdc
                || aastore1 == null || aastore1.getOpcode() != AASTORE) {
            throw new IllegalStateException("FullDataToRenderDataTransformer unexpected minecraft:snow_layer sequence");
        }

        if (!apply) {
            return true;
        }
        mTrans.instructions.set(arrLen, new InsnNode(ICONST_1));
        mTrans.instructions.remove(dup1);
        mTrans.instructions.remove(iOne);
        mTrans.instructions.remove(snowLayerLdc);
        mTrans.instructions.remove(aastore1);
        writeClass(path, cn);
        return true;
    }

    private static boolean patchDhChunkUpdateQueueManager(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        requireField(cn, "updateQueue", "L" + DH_CPQ + ";");
        requireField(cn, "preUpdateQueue", "L" + DH_CPQ + ";");
        requireField(cn, "queueThreadNotifier", "Ljava/lang/Object;");
        requireField(cn, "queuedChunkWrapperByChunkPos", "Lcom/google/common/cache/Cache;");
        requireField(cn, "UPDATE_DEBOUNCE_NANOS", "J");
        requireField(cn, "LOGGER", "L" + DH_LOGGER + ";");

        MethodNode runLoop = requireMethod(cn, "runQueueingLoop", "()V");
        requireMethod(cn, "processQueue", "()V");

        String helperName = "oalgo$waitIfIdleOrDebouncing";
        boolean hasHelper = findMethod(cn, helperName, "()V") != null;
        boolean hasCallInLoop = hasCall(runLoop, DH_CUQM, helperName, "()V");
        if (hasHelper && hasCallInLoop) {
            return false;
        }
        if (hasHelper != hasCallInLoop) {
            throw new IllegalStateException("Partial patch state on ChunkUpdateQueueManager");
        }
        if (!apply) {
            return true;
        }

        // Build helper: private void oalgo$waitIfIdleOrDebouncing() throws InterruptedException
        MethodNode helper = new MethodNode(
                ACC_PRIVATE, helperName, "()V", null,
                new String[]{"java/lang/InterruptedException"});
        InsnList h = helper.instructions;
        LabelNode lNotEmpty = new LabelNode();
        LabelNode lEmptySyncStart = new LabelNode();
        LabelNode lEmptySyncEnd = new LabelNode();
        LabelNode lEmptySyncHandler = new LabelNode();
        LabelNode lEmptySkipWait = new LabelNode();
        LabelNode lHeadNonNull = new LabelNode();
        LabelNode lClampMax = new LabelNode();
        LabelNode lClampMin = new LabelNode();
        LabelNode lCheckExec = new LabelNode();
        LabelNode lTimedWait = new LabelNode();
        LabelNode lTimedSyncStart = new LabelNode();
        LabelNode lTimedSyncEnd = new LabelNode();
        LabelNode lTimedSyncHandler = new LabelNode();

        // if (!this.preUpdateQueue.isEmpty()) return;
        h.add(new VarInsnNode(ALOAD, 0));
        h.add(new FieldInsnNode(GETFIELD, DH_CUQM, "preUpdateQueue", "L" + DH_CPQ + ";"));
        h.add(new MethodInsnNode(INVOKEVIRTUAL, DH_CPQ, "isEmpty", "()Z", false));
        LabelNode lPreEmpty = new LabelNode();
        h.add(new JumpInsnNode(IFNE, lPreEmpty));
        h.add(new InsnNode(RETURN));

        h.add(lPreEmpty);
        h.add(new FrameNode(F_SAME, 0, null, 0, null));
        // if (this.updateQueue.isEmpty()) { cleanUp(); synchronized(notifier) { if (both empty) wait(); } return; }
        h.add(new VarInsnNode(ALOAD, 0));
        h.add(new FieldInsnNode(GETFIELD, DH_CUQM, "updateQueue", "L" + DH_CPQ + ";"));
        h.add(new MethodInsnNode(INVOKEVIRTUAL, DH_CPQ, "isEmpty", "()Z", false));
        h.add(new JumpInsnNode(IFEQ, lNotEmpty));

        h.add(new VarInsnNode(ALOAD, 0));
        h.add(new FieldInsnNode(GETFIELD, DH_CUQM, "queuedChunkWrapperByChunkPos", "Lcom/google/common/cache/Cache;"));
        h.add(new MethodInsnNode(INVOKEINTERFACE, "com/google/common/cache/Cache", "cleanUp", "()V", true));

        h.add(new VarInsnNode(ALOAD, 0));
        h.add(new FieldInsnNode(GETFIELD, DH_CUQM, "queueThreadNotifier", "Ljava/lang/Object;"));
        h.add(new InsnNode(DUP));
        h.add(new VarInsnNode(ASTORE, 1));
        h.add(new InsnNode(MONITORENTER));

        h.add(lEmptySyncStart);
        h.add(new VarInsnNode(ALOAD, 0));
        h.add(new FieldInsnNode(GETFIELD, DH_CUQM, "updateQueue", "L" + DH_CPQ + ";"));
        h.add(new MethodInsnNode(INVOKEVIRTUAL, DH_CPQ, "isEmpty", "()Z", false));
        h.add(new JumpInsnNode(IFEQ, lEmptySkipWait));
        h.add(new VarInsnNode(ALOAD, 0));
        h.add(new FieldInsnNode(GETFIELD, DH_CUQM, "preUpdateQueue", "L" + DH_CPQ + ";"));
        h.add(new MethodInsnNode(INVOKEVIRTUAL, DH_CPQ, "isEmpty", "()Z", false));
        h.add(new JumpInsnNode(IFEQ, lEmptySkipWait));
        h.add(new VarInsnNode(ALOAD, 0));
        h.add(new FieldInsnNode(GETFIELD, DH_CUQM, "queueThreadNotifier", "Ljava/lang/Object;"));
        h.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "wait", "()V", false));

        h.add(lEmptySkipWait);
        h.add(new FrameNode(F_APPEND, 1, new Object[]{"java/lang/Object"}, 0, null));
        h.add(new VarInsnNode(ALOAD, 1));
        h.add(new InsnNode(MONITOREXIT));
        h.add(lEmptySyncEnd);
        h.add(new InsnNode(RETURN));

        h.add(lEmptySyncHandler);
        h.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        h.add(new VarInsnNode(ASTORE, 2));
        h.add(new VarInsnNode(ALOAD, 1));
        h.add(new InsnNode(MONITOREXIT));
        h.add(new VarInsnNode(ALOAD, 2));
        h.add(new InsnNode(ATHROW));

        // !updateQueue.isEmpty() && preUpdateQueue.isEmpty():
        h.add(lNotEmpty);
        h.add(new FrameNode(F_CHOP, 1, null, 0, null));
        h.add(new VarInsnNode(ALOAD, 0));
        h.add(new FieldInsnNode(GETFIELD, DH_CUQM, "updateQueue", "L" + DH_CPQ + ";"));
        h.add(new MethodInsnNode(INVOKEVIRTUAL, DH_CPQ, "peekClosest", "()L" + DH_CUD + ";", false));
        h.add(new VarInsnNode(ASTORE, 1));
        h.add(new VarInsnNode(ALOAD, 1));
        h.add(new JumpInsnNode(IFNONNULL, lHeadNonNull));
        h.add(new LdcInsnNode(5L));
        h.add(new VarInsnNode(LSTORE, 2));
        h.add(new JumpInsnNode(GOTO, lTimedWait));

        h.add(lHeadNonNull);
        h.add(new FrameNode(F_APPEND, 1, new Object[]{DH_CUD}, 0, null));
        // long rem = UPDATE_DEBOUNCE_NANOS - (System.nanoTime() - head.firstQueuedNanoTime);
        h.add(new FieldInsnNode(GETSTATIC, DH_CUQM, "UPDATE_DEBOUNCE_NANOS", "J"));
        h.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "nanoTime", "()J", false));
        h.add(new VarInsnNode(ALOAD, 1));
        h.add(new FieldInsnNode(GETFIELD, DH_CUD, "firstQueuedNanoTime", "J"));
        h.add(new InsnNode(LSUB));
        h.add(new InsnNode(LSUB));
        h.add(new VarInsnNode(LSTORE, 4));
        h.add(new VarInsnNode(LLOAD, 4));
        h.add(new InsnNode(LCONST_0));
        h.add(new InsnNode(LCMP));
        h.add(new JumpInsnNode(IFLE, lCheckExec));

        // waitMs = (rem + 999_999L) / 1_000_000L; clamp to [1, 250]
        h.add(new VarInsnNode(LLOAD, 4));
        h.add(new LdcInsnNode(999999L));
        h.add(new InsnNode(LADD));
        h.add(new LdcInsnNode(1000000L));
        h.add(new InsnNode(LDIV));
        h.add(new VarInsnNode(LSTORE, 2));
        h.add(new VarInsnNode(LLOAD, 2));
        h.add(new LdcInsnNode(250L));
        h.add(new InsnNode(LCMP));
        h.add(new JumpInsnNode(IFLE, lClampMin));
        h.add(new LdcInsnNode(250L));
        h.add(new VarInsnNode(LSTORE, 2));

        h.add(lClampMin);
        h.add(new FrameNode(F_FULL, 4, new Object[]{DH_CUQM, DH_CUD, LONG, LONG}, 0, new Object[]{}));
        h.add(new VarInsnNode(LLOAD, 2));
        h.add(new InsnNode(LCONST_1));
        h.add(new InsnNode(LCMP));
        h.add(new JumpInsnNode(IFGE, lTimedWait));
        h.add(new InsnNode(LCONST_1));
        h.add(new VarInsnNode(LSTORE, 2));
        h.add(new JumpInsnNode(GOTO, lTimedWait));

        h.add(lCheckExec);
        h.add(new FrameNode(F_FULL, 2, new Object[]{DH_CUQM, DH_CUD}, 0, new Object[]{}));
        h.add(new MethodInsnNode(INVOKESTATIC, DH_TPU, "getChunkToLodBuilderExecutor", "()L" + DH_EXEC + ";", false));
        h.add(new JumpInsnNode(IFNULL, lClampMax));
        h.add(new InsnNode(RETURN));

        h.add(lClampMax);
        h.add(new FrameNode(F_SAME, 0, null, 0, null));
        h.add(new LdcInsnNode(10L));
        h.add(new VarInsnNode(LSTORE, 2));

        h.add(lTimedWait);
        h.add(new FrameNode(F_FULL, 3, new Object[]{DH_CUQM, DH_CUD, LONG}, 0, new Object[]{}));
        h.add(new VarInsnNode(ALOAD, 0));
        h.add(new FieldInsnNode(GETFIELD, DH_CUQM, "queueThreadNotifier", "Ljava/lang/Object;"));
        h.add(new InsnNode(DUP));
        h.add(new VarInsnNode(ASTORE, 4));
        h.add(new InsnNode(MONITORENTER));

        h.add(lTimedSyncStart);
        h.add(new VarInsnNode(ALOAD, 0));
        h.add(new FieldInsnNode(GETFIELD, DH_CUQM, "queueThreadNotifier", "Ljava/lang/Object;"));
        h.add(new VarInsnNode(LLOAD, 2));
        h.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "wait", "(J)V", false));
        h.add(new VarInsnNode(ALOAD, 4));
        h.add(new InsnNode(MONITOREXIT));
        h.add(lTimedSyncEnd);
        h.add(new InsnNode(RETURN));

        h.add(lTimedSyncHandler);
        h.add(new FrameNode(F_FULL, 4, new Object[]{DH_CUQM, DH_CUD, LONG, "java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
        h.add(new VarInsnNode(ASTORE, 5));
        h.add(new VarInsnNode(ALOAD, 4));
        h.add(new InsnNode(MONITOREXIT));
        h.add(new VarInsnNode(ALOAD, 5));
        h.add(new InsnNode(ATHROW));

        helper.tryCatchBlocks.add(new TryCatchBlockNode(lEmptySyncStart, lEmptySyncEnd, lEmptySyncHandler, null));
        helper.tryCatchBlocks.add(new TryCatchBlockNode(lEmptySyncHandler, lNotEmpty, lEmptySyncHandler, null));
        helper.tryCatchBlocks.add(new TryCatchBlockNode(lTimedSyncStart, lTimedSyncEnd, lTimedSyncHandler, null));
        helper.tryCatchBlocks.add(new TryCatchBlockNode(lTimedSyncHandler, new LabelNode(), lTimedSyncHandler, null));
        // Note: place the end label right before ATHROW so monitor-exit exception is properly covered:
        LabelNode lTimedHandlerEnd = new LabelNode();
        helper.instructions.insertBefore(helper.instructions.getLast().getPrevious(), lTimedHandlerEnd);
        helper.tryCatchBlocks.get(3).end = lTimedHandlerEnd;
        LabelNode lEmptyHandlerEnd = new LabelNode();
        AbstractInsnNode emptyAthrow = lNotEmpty.getPrevious();
        helper.instructions.insertBefore(emptyAthrow.getPrevious(), lEmptyHandlerEnd);
        helper.tryCatchBlocks.get(1).end = lEmptyHandlerEnd;

        cn.methods.add(helper);

        // Rewrite runQueueingLoop() cleanly to call processQueue() + oalgo$waitIfIdleOrDebouncing()
        runLoop.instructions.clear();
        runLoop.tryCatchBlocks.clear();
        if (runLoop.localVariables != null) {
            runLoop.localVariables.clear();
        }
        InsnList rl = runLoop.instructions;
        LabelNode lTop = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatchInt = new LabelNode();
        LabelNode lCatchEx = new LabelNode();
        LabelNode lExit = new LabelNode();

        rl.add(lTop);
        rl.add(new FrameNode(F_SAME, 0, null, 0, null));
        rl.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Thread", "interrupted", "()Z", false));
        rl.add(new JumpInsnNode(IFNE, lExit));

        rl.add(lTryStart);
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, DH_CUQM, "processQueue", "()V", false));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new MethodInsnNode(INVOKESPECIAL, DH_CUQM, helperName, "()V", false));
        rl.add(lTryEnd);
        rl.add(new JumpInsnNode(GOTO, lTop));

        rl.add(lCatchInt);
        rl.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/InterruptedException"}));
        rl.add(new VarInsnNode(ASTORE, 1));
        rl.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Thread", "interrupt", "()V", false));
        rl.add(new JumpInsnNode(GOTO, lTop));

        rl.add(lCatchEx);
        rl.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/Exception"}));
        rl.add(new VarInsnNode(ASTORE, 1));
        rl.add(new FieldInsnNode(GETSTATIC, DH_CUQM, "LOGGER", "L" + DH_LOGGER + ";"));
        rl.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
        rl.add(new InsnNode(DUP));
        rl.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
        rl.add(new LdcInsnNode("Unexpected error in chunk update queueing thread, error: ["));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Exception", "getMessage", "()Ljava/lang/String;", false));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        rl.add(new LdcInsnNode("]."));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        rl.add(new InsnNode(ICONST_1));
        rl.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        rl.add(new InsnNode(DUP));
        rl.add(new InsnNode(ICONST_0));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new InsnNode(AASTORE));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, DH_LOGGER, "error", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
        rl.add(new JumpInsnNode(GOTO, lTop));

        rl.add(lExit);
        rl.add(new FrameNode(F_SAME, 0, null, 0, null));
        rl.add(new InsnNode(RETURN));

        runLoop.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchInt, "java/lang/InterruptedException"));
        runLoop.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchEx, "java/lang/Exception"));

        writeClass(path, cn);
        return true;
    }

    private static boolean patchDhWorldGenerationQueue(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        requireField(cn, "generatorClosingFuture", "Ljava/util/concurrent/CompletableFuture;");

        String helperName = "oalgo$shouldSuppressGenError";
        String helperDesc = "(Ljava/lang/Throwable;)Z";

        // Locate the completion lambda that logs "Error generating data for pos:"
        MethodNode targetLambda = null;
        MethodInsnNode interruptCall = null;
        for (MethodNode mn : cn.methods) {
            boolean hasLog = false;
            MethodInsnNode cand = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s
                        && s.contains("Error generating data for pos:")) {
                    hasLog = true;
                }
                if (n instanceof MethodInsnNode mi
                        && DH_EX_UTIL.equals(mi.owner)
                        && "isInterruptOrReject".equals(mi.name)
                        && "(Ljava/lang/Throwable;)Z".equals(mi.desc)) {
                    cand = mi;
                }
            }
            if (hasLog) {
                targetLambda = mn;
                interruptCall = cand;
                break;
            }
        }
        if (targetLambda == null) {
            throw new IllegalStateException("WorldGenerationQueue missing 'Error generating data for pos:' handler");
        }

        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        boolean hasHelperCall = hasCall(targetLambda, DH_WGQ, helperName, helperDesc);
        if (hasHelper && hasHelperCall) {
            return false;
        }
        if (hasHelper != hasHelperCall || interruptCall == null) {
            throw new IllegalStateException("Precondition failed on WorldGenerationQueue");
        }
        if (!apply) {
            return true;
        }

        // Replace `invokestatic ExceptionUtil.isInterruptOrReject(Throwable)Z`
        // with `aload_0; swap; invokespecial oalgo$shouldSuppressGenError(Throwable)Z`
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(ALOAD, 0));
        repl.add(new InsnNode(SWAP));
        repl.add(new MethodInsnNode(INVOKESPECIAL, DH_WGQ, helperName, helperDesc, false));
        targetLambda.instructions.insertBefore(interruptCall, repl);
        targetLambda.instructions.remove(interruptCall);

        // Add helper method:
        // private boolean oalgo$shouldSuppressGenError(Throwable t) {
        //   if (this.generatorClosingFuture != null) return true;
        //   if (ExceptionUtil.isInterruptOrReject(t)) return true;
        //   Throwable cur = t;
        //   for (int i = 0; i < 8 && cur != null; i++) {
        //     if (cur instanceof IllegalStateException) {
        //       String msg = cur.getMessage();
        //       if (msg != null && msg.contains("before config is loaded")) return true;
        //     }
        //     cur = cur.getCause();
        //   }
        //   return false;
        // }
        MethodNode helper = new MethodNode(ACC_PRIVATE, helperName, helperDesc, null, null);
        InsnList h = helper.instructions;
        LabelNode lNotClosing = new LabelNode();
        LabelNode lNotInterrupt = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNextCause = new LabelNode();
        LabelNode lRetFalse = new LabelNode();

        h.add(new VarInsnNode(ALOAD, 0));
        h.add(new FieldInsnNode(GETFIELD, DH_WGQ, "generatorClosingFuture", "Ljava/util/concurrent/CompletableFuture;"));
        h.add(new JumpInsnNode(IFNULL, lNotClosing));
        h.add(new InsnNode(ICONST_1));
        h.add(new InsnNode(IRETURN));

        h.add(lNotClosing);
        h.add(new FrameNode(F_SAME, 0, null, 0, null));
        h.add(new VarInsnNode(ALOAD, 1));
        h.add(new MethodInsnNode(INVOKESTATIC, DH_EX_UTIL, "isInterruptOrReject", "(Ljava/lang/Throwable;)Z", false));
        h.add(new JumpInsnNode(IFEQ, lNotInterrupt));
        h.add(new InsnNode(ICONST_1));
        h.add(new InsnNode(IRETURN));

        h.add(lNotInterrupt);
        h.add(new FrameNode(F_SAME, 0, null, 0, null));
        h.add(new VarInsnNode(ALOAD, 1));
        h.add(new VarInsnNode(ASTORE, 2));
        h.add(new InsnNode(ICONST_0));
        h.add(new VarInsnNode(ISTORE, 3));

        h.add(lLoop);
        h.add(new FrameNode(F_APPEND, 2, new Object[]{"java/lang/Throwable", INTEGER}, 0, null));
        h.add(new VarInsnNode(ILOAD, 3));
        h.add(new IntInsnNode(BIPUSH, 8));
        h.add(new JumpInsnNode(IF_ICMPGE, lRetFalse));
        h.add(new VarInsnNode(ALOAD, 2));
        h.add(new JumpInsnNode(IFNULL, lRetFalse));
        h.add(new VarInsnNode(ALOAD, 2));
        h.add(new TypeInsnNode(INSTANCEOF, "java/lang/IllegalStateException"));
        h.add(new JumpInsnNode(IFEQ, lNextCause));
        h.add(new VarInsnNode(ALOAD, 2));
        h.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Throwable", "getMessage", "()Ljava/lang/String;", false));
        h.add(new VarInsnNode(ASTORE, 4));
        h.add(new VarInsnNode(ALOAD, 4));
        h.add(new JumpInsnNode(IFNULL, lNextCause));
        h.add(new VarInsnNode(ALOAD, 4));
        h.add(new LdcInsnNode("before config is loaded"));
        h.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        h.add(new JumpInsnNode(IFEQ, lNextCause));
        h.add(new InsnNode(ICONST_1));
        h.add(new InsnNode(IRETURN));

        h.add(lNextCause);
        h.add(new FrameNode(F_SAME, 0, null, 0, null));
        h.add(new VarInsnNode(ALOAD, 2));
        h.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Throwable", "getCause", "()Ljava/lang/Throwable;", false));
        h.add(new VarInsnNode(ASTORE, 2));
        h.add(new org.objectweb.asm.tree.IincInsnNode(3, 1));
        h.add(new JumpInsnNode(GOTO, lLoop));

        h.add(lRetFalse);
        h.add(new FrameNode(F_SAME, 0, null, 0, null));
        h.add(new InsnNode(ICONST_0));
        h.add(new InsnNode(IRETURN));

        cn.methods.add(helper);
        writeClass(path, cn);
        return true;
    }

    // =========================================================================
    // TARGET 2: SeedGen
    // =========================================================================
    private static boolean helperHasStringConstant(Path path, String methodName, String literal) throws IOException {
        if (!Files.isRegularFile(path)) {
            return false;
        }
        ClassNode cn = readClass(path);
        for (MethodNode mn : cn.methods) {
            if (!methodName.equals(mn.name)) {
                continue;
            }
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && literal.equals(ldc.cst)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean patchSeedGen(Path dir, boolean apply) throws IOException {
        boolean pending = false;
        Path helperPath = dir.resolve(SG_HELPER + ".class");
        boolean helperUpToDate = helperHasStringConstant(helperPath, "answerStandInExtra", "getChunkSource");
        if (!helperUpToDate) {
            pending = true;
            if (apply) {
                Files.createDirectories(helperPath.getParent());
                writeClass(helperPath, buildSeedGenPerfHelper());
            }
        }
        Path silentChunkPath = dir.resolve(SG_SILENT_CHUNK + ".class");
        boolean silentChunkExists = Files.isRegularFile(silentChunkPath);
        if (!silentChunkExists) {
            pending = true;
            if (apply) {
                Files.createDirectories(silentChunkPath.getParent());
                writeClass(silentChunkPath, buildSilentEmptyChunk());
            }
        }
        pending |= patchGpuSelfTest(dir.resolve(SG_GPU_SELF + ".class"), apply);
        pending |= patchTreeGrowerStandInInvoke(dir.resolve(SG_STANDIN + ".class"), apply);
        pending |= patchTreeGrower(dir.resolve(SG_TG + ".class"), apply);
        pending |= patchTreeGrowerInnerVisibility(
                dir.resolve(SG_TG_GROWN + ".class"), SG_TG_GROWN, "isEmpty", "()Z", apply);
        pending |= patchTreeGrowerInnerVisibility(
                dir.resolve(SG_TG_WORLD + ".class"), SG_TG_WORLD, "level", "()L" + MC_LEVEL + ";", apply);
        pending |= patchTreeGrowerInnerVisibility(
                dir.resolve(SG_TG_WORLD + ".class"), SG_TG_WORLD, "server", "()L" + MC_SERVER_LEVEL + ";", apply);
        pending |= patchBiomeTreesParser(dir.resolve(SG_BT_PARSER + ".class"), apply);
        pending |= patchSeedWorldGenerator(dir.resolve(SG_SWG + ".class"), apply);
        pending |= patchModStructuresWorld(dir.resolve(SG_MS_WORLD + ".class"), apply);
        pending |= patchSeedGenConfig(dir.resolve(SG_CONFIG + ".class"), apply);
        pending |= patchThroughputLimits(dir.resolve(SG_LIMITS + ".class"), apply);
        pending |= patchNeoForgePlatformDynamicRegistries(dir.resolve(SG_NF_PLATFORM + ".class"), apply);
        return pending;
    }

    private static ClassNode buildSilentEmptyChunk() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = SG_SILENT_CHUNK;
        cn.superName = MC_EMPTY_CHUNK;

        String ctorDesc = "(L" + MC_LEVEL + ";L" + MC_CHUNK_POS + ";L" + MC_HOLDER + ";)V";
        MethodNode ctor = new MethodNode(ACC_PUBLIC, "<init>", ctorDesc, null, null);
        ctor.instructions.add(new VarInsnNode(ALOAD, 0));
        ctor.instructions.add(new VarInsnNode(ALOAD, 1));
        ctor.instructions.add(new VarInsnNode(ALOAD, 2));
        ctor.instructions.add(new VarInsnNode(ALOAD, 3));
        ctor.instructions.add(new MethodInsnNode(INVOKESPECIAL, MC_EMPTY_CHUNK, "<init>", ctorDesc, false));
        ctor.instructions.add(new InsnNode(RETURN));
        cn.methods.add(ctor);

        MethodNode mPost = new MethodNode(
                ACC_PUBLIC, "markPosForPostProcessing", "(L" + MC_BLOCK_POS + ";)V", null, null);
        mPost.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mPost);

        return cn;
    }

    private static ClassNode buildSeedGenPerfHelper() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = SG_HELPER;
        cn.superName = "java/lang/Object";

        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "UNHANDLED", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "configUnloaded", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "FAILED_GROW", "Ljava/util/Set;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "HARD_NON_SURFACE_WORDS", "[Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "TREE_WORDS", "[Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "NON_SURFACE_WORDS", "[Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "SMALL_DECOR_WORDS", "[Ljava/lang/String;", null, null));

        // Private ctor
        MethodNode ctor = new MethodNode(ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.instructions.add(new VarInsnNode(ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(RETURN));
        cn.methods.add(ctor);

        // Static initializer
        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        InsnList ci = clinit.instructions;
        ci.add(new TypeInsnNode(NEW, "java/lang/Object"));
        ci.add(new InsnNode(DUP));
        ci.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ci.add(new FieldInsnNode(PUTSTATIC, SG_HELPER, "UNHANDLED", "Ljava/lang/Object;"));
        ci.add(new MethodInsnNode(INVOKESTATIC, "java/util/concurrent/ConcurrentHashMap", "newKeySet", "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;", false));
        ci.add(new FieldInsnNode(PUTSTATIC, SG_HELPER, "FAILED_GROW", "Ljava/util/Set;"));
        emitStringArray(ci, new String[]{
            "spawn_", "_spawn", "spawner", "cyclops", "death_worm", "myrmex",
            "dragon_roost", "dragon_cave", "siren", "pixie", "hydra", "gorgon",
            "hippogryph", "troll", "wild_crop", "driftwood", "_ore", "ore_",
            "geode", "dungeon", "hive", "roost", "lair", "fossil", "reservoir",
            "stalactite", "stalagmite", "cobweb", "meteor", "crater", "fallen_log"
        });
        ci.add(new FieldInsnNode(PUTSTATIC, SG_HELPER, "HARD_NON_SURFACE_WORDS", "[Ljava/lang/String;"));
        emitStringArray(ci, new String[]{
            "tree", "wood", "log", "trunk", "canopy", "foliage", "sapling",
            "mushroom", "fungus", "palm", "willow", "pine", "oak", "birch",
            "spruce", "acacia", "jungle", "cherry", "sakura", "maple",
            "redwood", "sequoia", "cedar", "cypress", "baobab", "mangrove",
            "bamboo", "cactus", "azalea", "archwood", "menril", "rubber",
            "skyroot", "eucalyptus", "mahogany", "walnut", "chestnut",
            "aspen", "alder", "beech", "ebony", "_fir", "fir_", "larch",
            "hemlock", "_yew", "yew_", "poplar", "sycamore", "teak",
            "jacaranda", "blossom", "grove", "forest", "orchard", "giant_",
            "huge_", "mega_"
        });
        ci.add(new FieldInsnNode(PUTSTATIC, SG_HELPER, "TREE_WORDS", "[Ljava/lang/String;"));
        emitStringArray(ci, new String[]{
            "cave", "cavern", "ravine", "nest", "spring", "lake", "oil",
            "skeleton", "shrine", "altar", "tomb", "ruin", "temple", "well",
            "fluid", "magma", "lava", "amethyst", "dripstone", "sculk", "vein"
        });
        ci.add(new FieldInsnNode(PUTSTATIC, SG_HELPER, "NON_SURFACE_WORDS", "[Ljava/lang/String;"));
        emitStringArray(ci, new String[]{
            "flower", "grass", "fern", "weed", "seagrass", "kelp", "coral",
            "lily", "moss", "lichen", "vine", "berry", "reed", "cattail",
            "crop", "melon", "pumpkin", "patch", "disk", "pile", "pebble",
            "clover", "herb", "bush", "shrub"
        });
        ci.add(new FieldInsnNode(PUTSTATIC, SG_HELPER, "SMALL_DECOR_WORDS", "[Ljava/lang/String;"));
        ci.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // 1. isComputeCapUsable(GlCapabilities)Z
        MethodNode mCap = new MethodNode(ACC_PUBLIC | ACC_STATIC, "isComputeCapUsable",
                "(L" + SG_GL_CAP + ";)Z", null, null);
        InsnList mc = mCap.instructions;
        LabelNode lCapFalse = new LabelNode();
        mc.add(new VarInsnNode(ALOAD, 0));
        mc.add(new JumpInsnNode(IFNULL, lCapFalse));
        mc.add(new VarInsnNode(ALOAD, 0));
        mc.add(new FieldInsnNode(GETFIELD, SG_GL_CAP, "tier", "L" + SG_GL_TIER + ";"));
        mc.add(new FieldInsnNode(GETSTATIC, SG_GL_TIER, "COMPUTE", "L" + SG_GL_TIER + ";"));
        mc.add(new JumpInsnNode(IF_ACMPNE, lCapFalse));
        mc.add(new VarInsnNode(ALOAD, 0));
        mc.add(new FieldInsnNode(GETFIELD, SG_GL_CAP, "maxWorkGroupInvocations", "I"));
        mc.add(new JumpInsnNode(IFLE, lCapFalse));
        mc.add(new VarInsnNode(ALOAD, 0));
        mc.add(new FieldInsnNode(GETFIELD, SG_GL_CAP, "maxComputeStorageBlocks", "I"));
        mc.add(new JumpInsnNode(IFLE, lCapFalse));
        mc.add(new InsnNode(ICONST_1));
        mc.add(new InsnNode(IRETURN));
        mc.add(lCapFalse);
        mc.add(new FrameNode(F_SAME, 0, null, 0, null));
        mc.add(new InsnNode(ICONST_0));
        mc.add(new InsnNode(IRETURN));
        cn.methods.add(mCap);

        // 2. answerStandInExtra(TreeGrower$World, Method)Object
        MethodNode mAns = new MethodNode(ACC_PUBLIC | ACC_STATIC, "answerStandInExtra",
                "(L" + SG_TG_WORLD + ";Ljava/lang/reflect/Method;)Ljava/lang/Object;", null, null);
        InsnList ma = mAns.instructions;
        LabelNode lNotBorder = new LabelNode();
        LabelNode lBorderFallback = new LabelNode();
        LabelNode lNotLight = new LabelNode();
        LabelNode lLightNull = new LabelNode();
        LabelNode lNotSea = new LabelNode();
        LabelNode lSeaFallback = new LabelNode();
        LabelNode lNotEnt = new LabelNode();
        LabelNode lRetEnt = new LabelNode();
        LabelNode lNotChunkSrc = new LabelNode();
        LabelNode lChunkSrcTryLevel = new LabelNode();
        LabelNode lChunkSrcNull = new LabelNode();

        ma.add(new VarInsnNode(ALOAD, 1));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Method", "getName", "()Ljava/lang/String;", false));
        ma.add(new VarInsnNode(ASTORE, 2));

        // getWorldBorder
        ma.add(new LdcInsnNode("getWorldBorder"));
        ma.add(new VarInsnNode(ALOAD, 2));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        ma.add(new JumpInsnNode(IFEQ, lNotBorder));
        ma.add(new VarInsnNode(ALOAD, 0));
        ma.add(new JumpInsnNode(IFNULL, lBorderFallback));
        ma.add(new VarInsnNode(ALOAD, 0));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, SG_TG_WORLD, "level", "()L" + MC_LEVEL + ";", false));
        ma.add(new VarInsnNode(ASTORE, 3));
        ma.add(new VarInsnNode(ALOAD, 3));
        ma.add(new JumpInsnNode(IFNULL, lBorderFallback));
        ma.add(new VarInsnNode(ALOAD, 3));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, MC_LEVEL, "getWorldBorder", "()L" + MC_WORLDBORDER + ";", false));
        ma.add(new InsnNode(ARETURN));
        ma.add(lBorderFallback);
        ma.add(new FrameNode(F_APPEND, 1, new Object[]{"java/lang/String"}, 0, null));
        ma.add(new TypeInsnNode(NEW, MC_WORLDBORDER));
        ma.add(new InsnNode(DUP));
        ma.add(new MethodInsnNode(INVOKESPECIAL, MC_WORLDBORDER, "<init>", "()V", false));
        ma.add(new InsnNode(ARETURN));

        // getLightEngine
        ma.add(lNotBorder);
        ma.add(new FrameNode(F_SAME, 0, null, 0, null));
        ma.add(new LdcInsnNode("getLightEngine"));
        ma.add(new VarInsnNode(ALOAD, 2));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        ma.add(new JumpInsnNode(IFEQ, lNotLight));
        ma.add(new VarInsnNode(ALOAD, 0));
        ma.add(new JumpInsnNode(IFNULL, lLightNull));
        ma.add(new VarInsnNode(ALOAD, 0));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, SG_TG_WORLD, "level", "()L" + MC_LEVEL + ";", false));
        ma.add(new VarInsnNode(ASTORE, 3));
        ma.add(new VarInsnNode(ALOAD, 3));
        ma.add(new JumpInsnNode(IFNULL, lLightNull));
        ma.add(new VarInsnNode(ALOAD, 3));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, MC_LEVEL, "getLightEngine", "()L" + MC_LIGHTENGINE + ";", false));
        ma.add(new InsnNode(ARETURN));
        ma.add(lLightNull);
        ma.add(new FrameNode(F_SAME, 0, null, 0, null));
        ma.add(new InsnNode(ACONST_NULL));
        ma.add(new InsnNode(ARETURN));

        // getSeaLevel
        ma.add(lNotLight);
        ma.add(new FrameNode(F_SAME, 0, null, 0, null));
        ma.add(new LdcInsnNode("getSeaLevel"));
        ma.add(new VarInsnNode(ALOAD, 2));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        ma.add(new JumpInsnNode(IFEQ, lNotSea));
        ma.add(new VarInsnNode(ALOAD, 0));
        ma.add(new JumpInsnNode(IFNULL, lSeaFallback));
        ma.add(new VarInsnNode(ALOAD, 0));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, SG_TG_WORLD, "level", "()L" + MC_LEVEL + ";", false));
        ma.add(new VarInsnNode(ASTORE, 3));
        ma.add(new VarInsnNode(ALOAD, 3));
        ma.add(new JumpInsnNode(IFNULL, lSeaFallback));
        ma.add(new VarInsnNode(ALOAD, 3));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, MC_LEVEL, "getSeaLevel", "()I", false));
        ma.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        ma.add(new InsnNode(ARETURN));
        ma.add(lSeaFallback);
        ma.add(new FrameNode(F_SAME, 0, null, 0, null));
        ma.add(new IntInsnNode(BIPUSH, 63));
        ma.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        ma.add(new InsnNode(ARETURN));

        // getEntities / getEntitiesOfClass / getNearbyEntities
        ma.add(lNotSea);
        ma.add(new FrameNode(F_SAME, 0, null, 0, null));
        ma.add(new LdcInsnNode("getEntities"));
        ma.add(new VarInsnNode(ALOAD, 2));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        ma.add(new JumpInsnNode(IFNE, lRetEnt));
        ma.add(new LdcInsnNode("getEntitiesOfClass"));
        ma.add(new VarInsnNode(ALOAD, 2));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        ma.add(new JumpInsnNode(IFNE, lRetEnt));
        ma.add(new LdcInsnNode("getNearbyEntities"));
        ma.add(new VarInsnNode(ALOAD, 2));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        ma.add(new JumpInsnNode(IFEQ, lNotEnt));
        ma.add(lRetEnt);
        ma.add(new FrameNode(F_SAME, 0, null, 0, null));
        ma.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        ma.add(new InsnNode(ARETURN));

        // getChunkSource
        ma.add(lNotEnt);
        ma.add(new FrameNode(F_SAME, 0, null, 0, null));
        ma.add(new LdcInsnNode("getChunkSource"));
        ma.add(new VarInsnNode(ALOAD, 2));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        ma.add(new JumpInsnNode(IFEQ, lNotChunkSrc));
        ma.add(new VarInsnNode(ALOAD, 0));
        ma.add(new JumpInsnNode(IFNULL, lChunkSrcNull));
        ma.add(new VarInsnNode(ALOAD, 0));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, SG_TG_WORLD, "server", "()L" + MC_SERVER_LEVEL + ";", false));
        ma.add(new VarInsnNode(ASTORE, 3));
        ma.add(new VarInsnNode(ALOAD, 3));
        ma.add(new JumpInsnNode(IFNULL, lChunkSrcTryLevel));
        ma.add(new VarInsnNode(ALOAD, 3));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, MC_SERVER_LEVEL, "getChunkSource", "()L" + MC_SERVER_CHUNK_CACHE + ";", false));
        ma.add(new InsnNode(ARETURN));
        ma.add(lChunkSrcTryLevel);
        ma.add(new FrameNode(F_SAME, 0, null, 0, null));
        ma.add(new VarInsnNode(ALOAD, 0));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, SG_TG_WORLD, "level", "()L" + MC_LEVEL + ";", false));
        ma.add(new VarInsnNode(ASTORE, 3));
        ma.add(new VarInsnNode(ALOAD, 3));
        ma.add(new JumpInsnNode(IFNULL, lChunkSrcNull));
        ma.add(new VarInsnNode(ALOAD, 3));
        ma.add(new MethodInsnNode(INVOKEVIRTUAL, MC_LEVEL, "getChunkSource", "()L" + MC_CHUNK_SOURCE + ";", false));
        ma.add(new InsnNode(ARETURN));
        ma.add(lChunkSrcNull);
        ma.add(new FrameNode(F_SAME, 0, null, 0, null));
        ma.add(new InsnNode(ACONST_NULL));
        ma.add(new InsnNode(ARETURN));

        ma.add(lNotChunkSrc);
        ma.add(new FrameNode(F_SAME, 0, null, 0, null));
        ma.add(new FieldInsnNode(GETSTATIC, SG_HELPER, "UNHANDLED", "Ljava/lang/Object;"));
        ma.add(new InsnNode(ARETURN));
        cn.methods.add(mAns);

        // 3. filterSurfaceFeatureSteps(List)List
        // Skips underground steps: 3 (UNDERGROUND_STRUCTURES), 5 (STRONGHOLDS),
        // 6 (UNDERGROUND_ORES), 7 (UNDERGROUND_DECORATION), 8 (FLUID_SPRINGS).
        MethodNode mSteps = new MethodNode(ACC_PUBLIC | ACC_STATIC, "filterSurfaceFeatureSteps",
                "(Ljava/util/List;)Ljava/util/List;", null, null);
        InsnList ms = mSteps.instructions;
        LabelNode lStepsNull = new LabelNode();
        LabelNode lStepsLoop = new LabelNode();
        LabelNode lStepsNext = new LabelNode();
        LabelNode lStepsDone = new LabelNode();

        ms.add(new VarInsnNode(ALOAD, 0));
        ms.add(new JumpInsnNode(IFNONNULL, lStepsNull));
        ms.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        ms.add(new InsnNode(ARETURN));

        ms.add(lStepsNull);
        ms.add(new FrameNode(F_SAME, 0, null, 0, null));
        ms.add(new VarInsnNode(ALOAD, 0));
        ms.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        ms.add(new VarInsnNode(ISTORE, 1));
        ms.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        ms.add(new InsnNode(DUP));
        ms.add(new VarInsnNode(ILOAD, 1));
        ms.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        ms.add(new VarInsnNode(ASTORE, 2));
        ms.add(new InsnNode(ICONST_0));
        ms.add(new VarInsnNode(ISTORE, 3));

        ms.add(lStepsLoop);
        ms.add(new FrameNode(F_APPEND, 3, new Object[]{INTEGER, "java/util/ArrayList", INTEGER}, 0, null));
        ms.add(new VarInsnNode(ILOAD, 3));
        ms.add(new VarInsnNode(ILOAD, 1));
        ms.add(new JumpInsnNode(IF_ICMPGE, lStepsDone));
        // skip if i == 3 || (i >= 5 && i <= 8)
        ms.add(new VarInsnNode(ILOAD, 3));
        ms.add(new InsnNode(ICONST_3));
        ms.add(new JumpInsnNode(IF_ICMPEQ, lStepsNext));
        ms.add(new VarInsnNode(ILOAD, 3));
        ms.add(new InsnNode(ICONST_5));
        LabelNode lKeepStep = new LabelNode();
        ms.add(new JumpInsnNode(IF_ICMPLT, lKeepStep));
        ms.add(new VarInsnNode(ILOAD, 3));
        ms.add(new IntInsnNode(BIPUSH, 8));
        ms.add(new JumpInsnNode(IF_ICMPLE, lStepsNext));

        ms.add(lKeepStep);
        ms.add(new FrameNode(F_SAME, 0, null, 0, null));
        ms.add(new VarInsnNode(ALOAD, 2));
        ms.add(new VarInsnNode(ALOAD, 0));
        ms.add(new VarInsnNode(ILOAD, 3));
        ms.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        ms.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        ms.add(new InsnNode(POP));

        ms.add(lStepsNext);
        ms.add(new FrameNode(F_SAME, 0, null, 0, null));
        ms.add(new org.objectweb.asm.tree.IincInsnNode(3, 1));
        ms.add(new JumpInsnNode(GOTO, lStepsLoop));

        ms.add(lStepsDone);
        ms.add(new FrameNode(F_SAME, 0, null, 0, null));
        ms.add(new VarInsnNode(ALOAD, 2));
        ms.add(new InsnNode(ARETURN));
        cn.methods.add(mSteps);

        // 4. containsAny(String, String[])Z (private helper)
        MethodNode mAny = new MethodNode(ACC_PRIVATE | ACC_STATIC, "containsAny",
                "(Ljava/lang/String;[Ljava/lang/String;)Z", null, null);
        InsnList mca = mAny.instructions;
        LabelNode lAnyLoop = new LabelNode();
        LabelNode lAnyNext = new LabelNode();
        LabelNode lAnyFalse = new LabelNode();
        mca.add(new InsnNode(ICONST_0));
        mca.add(new VarInsnNode(ISTORE, 2));
        mca.add(lAnyLoop);
        mca.add(new FrameNode(F_APPEND, 1, new Object[]{INTEGER}, 0, null));
        mca.add(new VarInsnNode(ILOAD, 2));
        mca.add(new VarInsnNode(ALOAD, 1));
        mca.add(new InsnNode(ARRAYLENGTH));
        mca.add(new JumpInsnNode(IF_ICMPGE, lAnyFalse));
        mca.add(new VarInsnNode(ALOAD, 0));
        mca.add(new VarInsnNode(ALOAD, 1));
        mca.add(new VarInsnNode(ILOAD, 2));
        mca.add(new InsnNode(AALOAD));
        mca.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        mca.add(new JumpInsnNode(IFEQ, lAnyNext));
        mca.add(new InsnNode(ICONST_1));
        mca.add(new InsnNode(IRETURN));
        mca.add(lAnyNext);
        mca.add(new FrameNode(F_SAME, 0, null, 0, null));
        mca.add(new org.objectweb.asm.tree.IincInsnNode(2, 1));
        mca.add(new JumpInsnNode(GOTO, lAnyLoop));
        mca.add(lAnyFalse);
        mca.add(new FrameNode(F_SAME, 0, null, 0, null));
        mca.add(new InsnNode(ICONST_0));
        mca.add(new InsnNode(IRETURN));
        cn.methods.add(mAny);

        // 5. lowerKey(String, String)String (private helper)
        MethodNode mKey = new MethodNode(ACC_PRIVATE | ACC_STATIC, "lowerKey",
                "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", null, null);
        InsnList mk = mKey.instructions;
        LabelNode lA = new LabelNode();
        LabelNode lB = new LabelNode();
        mk.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
        mk.add(new InsnNode(DUP));
        mk.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
        mk.add(new VarInsnNode(ASTORE, 2));
        mk.add(new VarInsnNode(ALOAD, 0));
        mk.add(new JumpInsnNode(IFNULL, lA));
        mk.add(new VarInsnNode(ALOAD, 2));
        mk.add(new VarInsnNode(ALOAD, 0));
        mk.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        mk.add(new InsnNode(POP));
        mk.add(lA);
        mk.add(new FrameNode(F_APPEND, 1, new Object[]{"java/lang/StringBuilder"}, 0, null));
        mk.add(new VarInsnNode(ALOAD, 2));
        mk.add(new IntInsnNode(BIPUSH, 32));
        mk.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        mk.add(new InsnNode(POP));
        mk.add(new VarInsnNode(ALOAD, 1));
        mk.add(new JumpInsnNode(IFNULL, lB));
        mk.add(new VarInsnNode(ALOAD, 2));
        mk.add(new VarInsnNode(ALOAD, 1));
        mk.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        mk.add(new InsnNode(POP));
        mk.add(lB);
        mk.add(new FrameNode(F_SAME, 0, null, 0, null));
        mk.add(new VarInsnNode(ALOAD, 2));
        mk.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        mk.add(new FieldInsnNode(GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        mk.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        mk.add(new InsnNode(ARETURN));
        cn.methods.add(mKey);

        // 6. classifyForeignFeature(String name, String type)I
        // Returns: 0 = probe normally, 1 = skip tree probe (allow painting), 2 = skip tree probe AND skip painting
        MethodNode mCls = new MethodNode(ACC_PUBLIC | ACC_STATIC, "classifyForeignFeature",
                "(Ljava/lang/String;Ljava/lang/String;)I", null, null);
        InsnList mf = mCls.instructions;
        LabelNode lNotHard = new LabelNode();
        LabelNode lNotTree = new LabelNode();
        LabelNode lNotNonSurf = new LabelNode();
        LabelNode lNotSmall = new LabelNode();
        mf.add(new VarInsnNode(ALOAD, 0));
        mf.add(new VarInsnNode(ALOAD, 1));
        mf.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "lowerKey", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
        mf.add(new VarInsnNode(ASTORE, 2));
        mf.add(new VarInsnNode(ALOAD, 2));
        mf.add(new FieldInsnNode(GETSTATIC, SG_HELPER, "HARD_NON_SURFACE_WORDS", "[Ljava/lang/String;"));
        mf.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "containsAny", "(Ljava/lang/String;[Ljava/lang/String;)Z", false));
        mf.add(new JumpInsnNode(IFEQ, lNotHard));
        mf.add(new InsnNode(ICONST_2));
        mf.add(new InsnNode(IRETURN));

        mf.add(lNotHard);
        mf.add(new FrameNode(F_APPEND, 1, new Object[]{"java/lang/String"}, 0, null));
        mf.add(new VarInsnNode(ALOAD, 2));
        mf.add(new FieldInsnNode(GETSTATIC, SG_HELPER, "TREE_WORDS", "[Ljava/lang/String;"));
        mf.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "containsAny", "(Ljava/lang/String;[Ljava/lang/String;)Z", false));
        mf.add(new JumpInsnNode(IFEQ, lNotTree));
        mf.add(new InsnNode(ICONST_0));
        mf.add(new InsnNode(IRETURN));

        mf.add(lNotTree);
        mf.add(new FrameNode(F_SAME, 0, null, 0, null));
        mf.add(new VarInsnNode(ALOAD, 2));
        mf.add(new FieldInsnNode(GETSTATIC, SG_HELPER, "NON_SURFACE_WORDS", "[Ljava/lang/String;"));
        mf.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "containsAny", "(Ljava/lang/String;[Ljava/lang/String;)Z", false));
        mf.add(new JumpInsnNode(IFEQ, lNotNonSurf));
        mf.add(new InsnNode(ICONST_2));
        mf.add(new InsnNode(IRETURN));

        mf.add(lNotNonSurf);
        mf.add(new FrameNode(F_SAME, 0, null, 0, null));
        mf.add(new VarInsnNode(ALOAD, 2));
        mf.add(new FieldInsnNode(GETSTATIC, SG_HELPER, "SMALL_DECOR_WORDS", "[Ljava/lang/String;"));
        mf.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "containsAny", "(Ljava/lang/String;[Ljava/lang/String;)Z", false));
        mf.add(new JumpInsnNode(IFEQ, lNotSmall));
        mf.add(new InsnNode(ICONST_1));
        mf.add(new InsnNode(IRETURN));

        mf.add(lNotSmall);
        mf.add(new FrameNode(F_SAME, 0, null, 0, null));
        mf.add(new InsnNode(ICONST_0));
        mf.add(new InsnNode(IRETURN));
        cn.methods.add(mCls);

        // 7. markGrowFailed(Object)V & hasGrowFailed(Object)Z
        MethodNode mMark = new MethodNode(ACC_PUBLIC | ACC_STATIC, "markGrowFailed", "(Ljava/lang/Object;)V", null, null);
        LabelNode lMarkDone = new LabelNode();
        mMark.instructions.add(new VarInsnNode(ALOAD, 0));
        mMark.instructions.add(new JumpInsnNode(IFNULL, lMarkDone));
        mMark.instructions.add(new FieldInsnNode(GETSTATIC, SG_HELPER, "FAILED_GROW", "Ljava/util/Set;"));
        mMark.instructions.add(new VarInsnNode(ALOAD, 0));
        mMark.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        mMark.instructions.add(new InsnNode(POP));
        mMark.instructions.add(lMarkDone);
        mMark.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        mMark.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mMark);

        MethodNode mHasFail = new MethodNode(ACC_PUBLIC | ACC_STATIC, "hasGrowFailed", "(Ljava/lang/Object;)Z", null, null);
        LabelNode lHasFailNull = new LabelNode();
        mHasFail.instructions.add(new VarInsnNode(ALOAD, 0));
        mHasFail.instructions.add(new JumpInsnNode(IFNULL, lHasFailNull));
        mHasFail.instructions.add(new FieldInsnNode(GETSTATIC, SG_HELPER, "FAILED_GROW", "Ljava/util/Set;"));
        mHasFail.instructions.add(new VarInsnNode(ALOAD, 0));
        mHasFail.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        mHasFail.instructions.add(new InsnNode(IRETURN));
        mHasFail.instructions.add(lHasFailNull);
        mHasFail.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        mHasFail.instructions.add(new InsnNode(ICONST_0));
        mHasFail.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mHasFail);

        // 8. isNetherOrEndBlock(BlockState)Z (private helper)
        MethodNode mNE = new MethodNode(ACC_PRIVATE | ACC_STATIC, "isNetherOrEndBlock",
                "(L" + MC_BLOCKSTATE + ";)Z", null, null);
        InsnList mne = mNE.instructions;
        LabelNode lNeTrue = new LabelNode();
        LabelNode lNeFalse = new LabelNode();
        mne.add(new VarInsnNode(ALOAD, 0));
        mne.add(new JumpInsnNode(IFNULL, lNeFalse));
        mne.add(new VarInsnNode(ALOAD, 0));
        mne.add(new MethodInsnNode(INVOKEVIRTUAL, MC_BLOCKSTATE, "getBlock", "()L" + MC_BLOCK + ";", false));
        mne.add(new VarInsnNode(ASTORE, 1));
        for (String blk : new String[]{"NETHERRACK", "CRIMSON_NYLIUM", "WARPED_NYLIUM", "SOUL_SOIL", "SOUL_SAND", "END_STONE"}) {
            mne.add(new VarInsnNode(ALOAD, 1));
            mne.add(new FieldInsnNode(GETSTATIC, MC_BLOCKS, blk, "L" + MC_BLOCK + ";"));
            mne.add(new JumpInsnNode(IF_ACMPEQ, lNeTrue));
        }
        mne.add(lNeFalse);
        mne.add(new FrameNode(F_SAME, 0, null, 0, null));
        mne.add(new InsnNode(ICONST_0));
        mne.add(new InsnNode(IRETURN));
        mne.add(lNeTrue);
        mne.add(new FrameNode(F_SAME, 0, null, 0, null));
        mne.add(new InsnNode(ICONST_1));
        mne.add(new InsnNode(IRETURN));
        cn.methods.add(mNE);

        // 9. shouldSkipFallbackGround(BlockState primaryGround, BlockState candidate)Z
        MethodNode mSkipGnd = new MethodNode(ACC_PUBLIC | ACC_STATIC, "shouldSkipFallbackGround",
                "(L" + MC_BLOCKSTATE + ";L" + MC_BLOCKSTATE + ";)Z", null, null);
        InsnList msg = mSkipGnd.instructions;
        LabelNode lSkipTrue = new LabelNode();
        LabelNode lSkipFalse = new LabelNode();
        msg.add(new VarInsnNode(ALOAD, 0));
        msg.add(new VarInsnNode(ALOAD, 1));
        msg.add(new JumpInsnNode(IF_ACMPEQ, lSkipTrue));
        msg.add(new VarInsnNode(ALOAD, 0));
        msg.add(new JumpInsnNode(IFNULL, lSkipFalse));
        msg.add(new VarInsnNode(ALOAD, 0));
        msg.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "isNetherOrEndBlock", "(L" + MC_BLOCKSTATE + ";)Z", false));
        msg.add(new JumpInsnNode(IFNE, lSkipFalse));
        msg.add(new VarInsnNode(ALOAD, 1));
        msg.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "isNetherOrEndBlock", "(L" + MC_BLOCKSTATE + ";)Z", false));
        msg.add(new JumpInsnNode(IFNE, lSkipTrue));
        msg.add(lSkipFalse);
        msg.add(new FrameNode(F_SAME, 0, null, 0, null));
        msg.add(new InsnNode(ICONST_0));
        msg.add(new InsnNode(IRETURN));
        msg.add(lSkipTrue);
        msg.add(new FrameNode(F_SAME, 0, null, 0, null));
        msg.add(new InsnNode(ICONST_1));
        msg.add(new InsnNode(IRETURN));
        cn.methods.add(mSkipGnd);

        // 10. isNullOrEmpty(TreeGrower$Grown)Z
        MethodNode mEmpty = new MethodNode(ACC_PUBLIC | ACC_STATIC, "isNullOrEmpty",
                "(L" + SG_TG_GROWN + ";)Z", null, null);
        LabelNode lEmpTrue = new LabelNode();
        mEmpty.instructions.add(new VarInsnNode(ALOAD, 0));
        mEmpty.instructions.add(new JumpInsnNode(IFNULL, lEmpTrue));
        mEmpty.instructions.add(new VarInsnNode(ALOAD, 0));
        mEmpty.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, SG_TG_GROWN, "isEmpty", "()Z", false));
        mEmpty.instructions.add(new InsnNode(IRETURN));
        mEmpty.instructions.add(lEmpTrue);
        mEmpty.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        mEmpty.instructions.add(new InsnNode(ICONST_1));
        mEmpty.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mEmpty);

        // 11. isShutdownConfigError(Throwable)Z (also latches configUnloaded=true)
        MethodNode mCfgErr = new MethodNode(ACC_PUBLIC | ACC_STATIC, "isShutdownConfigError",
                "(Ljava/lang/Throwable;)Z", null, null);
        InsnList mce = mCfgErr.instructions;
        LabelNode lCeLoop = new LabelNode();
        LabelNode lCeNext = new LabelNode();
        LabelNode lCeFalse = new LabelNode();
        mce.add(new VarInsnNode(ALOAD, 0));
        mce.add(new VarInsnNode(ASTORE, 1));
        mce.add(new InsnNode(ICONST_0));
        mce.add(new VarInsnNode(ISTORE, 2));
        mce.add(lCeLoop);
        mce.add(new FrameNode(F_APPEND, 2, new Object[]{"java/lang/Throwable", INTEGER}, 0, null));
        mce.add(new VarInsnNode(ILOAD, 2));
        mce.add(new IntInsnNode(BIPUSH, 8));
        mce.add(new JumpInsnNode(IF_ICMPGE, lCeFalse));
        mce.add(new VarInsnNode(ALOAD, 1));
        mce.add(new JumpInsnNode(IFNULL, lCeFalse));
        mce.add(new VarInsnNode(ALOAD, 1));
        mce.add(new TypeInsnNode(INSTANCEOF, "java/lang/IllegalStateException"));
        mce.add(new JumpInsnNode(IFEQ, lCeNext));
        mce.add(new VarInsnNode(ALOAD, 1));
        mce.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Throwable", "getMessage", "()Ljava/lang/String;", false));
        mce.add(new VarInsnNode(ASTORE, 3));
        mce.add(new VarInsnNode(ALOAD, 3));
        mce.add(new JumpInsnNode(IFNULL, lCeNext));
        mce.add(new VarInsnNode(ALOAD, 3));
        mce.add(new LdcInsnNode("before config is loaded"));
        mce.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        mce.add(new JumpInsnNode(IFEQ, lCeNext));
        mce.add(new InsnNode(ICONST_1));
        mce.add(new FieldInsnNode(PUTSTATIC, SG_HELPER, "configUnloaded", "Z"));
        mce.add(new InsnNode(ICONST_1));
        mce.add(new InsnNode(IRETURN));
        mce.add(lCeNext);
        mce.add(new FrameNode(F_SAME, 0, null, 0, null));
        mce.add(new VarInsnNode(ALOAD, 1));
        mce.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Throwable", "getCause", "()Ljava/lang/Throwable;", false));
        mce.add(new VarInsnNode(ASTORE, 1));
        mce.add(new org.objectweb.asm.tree.IincInsnNode(2, 1));
        mce.add(new JumpInsnNode(GOTO, lCeLoop));
        mce.add(lCeFalse);
        mce.add(new FrameNode(F_SAME, 0, null, 0, null));
        mce.add(new InsnNode(ICONST_0));
        mce.add(new InsnNode(IRETURN));
        cn.methods.add(mCfgErr);

        // 12. isConfigUnloaded()Z
        MethodNode mIsUnl = new MethodNode(ACC_PUBLIC | ACC_STATIC, "isConfigUnloaded", "()Z", null, null);
        mIsUnl.instructions.add(new FieldInsnNode(GETSTATIC, SG_HELPER, "configUnloaded", "Z"));
        mIsUnl.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mIsUnl);

        // 13. resetShutdownState()V
        MethodNode mReset = new MethodNode(ACC_PUBLIC | ACC_STATIC, "resetShutdownState", "()V", null, null);
        mReset.instructions.add(new InsnNode(ICONST_0));
        mReset.instructions.add(new FieldInsnNode(PUTSTATIC, SG_HELPER, "configUnloaded", "Z"));
        mReset.instructions.add(new FieldInsnNode(GETSTATIC, SG_HELPER, "FAILED_GROW", "Ljava/util/Set;"));
        mReset.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "clear", "()V", true));
        mReset.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mReset);

        // 14. shouldSuppressGenerateError(ZLjava/lang/Throwable;)Z
        MethodNode mSup = new MethodNode(ACC_PUBLIC | ACC_STATIC, "shouldSuppressGenerateError",
                "(ZLjava/lang/Throwable;)Z", null, null);
        LabelNode lSupCheck = new LabelNode();
        mSup.instructions.add(new VarInsnNode(ILOAD, 0));
        mSup.instructions.add(new JumpInsnNode(IFEQ, lSupCheck));
        mSup.instructions.add(new InsnNode(ICONST_1));
        mSup.instructions.add(new InsnNode(IRETURN));
        mSup.instructions.add(lSupCheck);
        mSup.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        mSup.instructions.add(new VarInsnNode(ALOAD, 1));
        mSup.instructions.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "isShutdownConfigError", "(Ljava/lang/Throwable;)Z", false));
        mSup.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mSup);

        return cn;
    }

    private static void emitStringArray(InsnList il, String[] items) {
        il.add(new IntInsnNode(SIPUSH, items.length));
        il.add(new TypeInsnNode(ANEWARRAY, "java/lang/String"));
        for (int i = 0; i < items.length; i++) {
            il.add(new InsnNode(DUP));
            il.add(new IntInsnNode(SIPUSH, i));
            il.add(new LdcInsnNode(items[i]));
            il.add(new InsnNode(AASTORE));
        }
    }

    private static boolean patchGpuSelfTest(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        MethodNode run = requireMethod(cn, "run", "()Z");
        if (hasCall(run, SG_HELPER, "isComputeCapUsable", "(L" + SG_GL_CAP + ";)Z")) {
            return false;
        }
        // Locate `getstatic GlCapabilities$Tier.COMPUTE` followed by `if_acmpeq`
        AbstractInsnNode targetJump = null;
        for (AbstractInsnNode n = run.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETSTATIC
                    && SG_GL_TIER.equals(fi.owner)
                    && "COMPUTE".equals(fi.name)
                    && nextReal(n) instanceof JumpInsnNode ji
                    && ji.getOpcode() == IF_ACMPEQ) {
                targetJump = ji;
                break;
            }
        }
        if (targetJump == null) {
            throw new IllegalStateException("GpuSelfTest.run missing Tier.COMPUTE guard");
        }
        if (!apply) {
            return true;
        }
        JumpInsnNode ji = (JumpInsnNode) targetJump;
        // At `ji.label` (the fall-through when cap != null && tier == COMPUTE),
        // insert `aload_0; invokestatic isComputeCapUsable; ifne L_ok; iconst_0; ireturn; L_ok: F_SAME`
        // Wait: insert right AFTER `ji.label` (after any FrameNode at ji.label)!
        AbstractInsnNode anchor = ji.label.getNext();
        while (anchor instanceof FrameNode || anchor instanceof org.objectweb.asm.tree.LineNumberNode) {
            anchor = anchor.getNext();
        }
        LabelNode lOk = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "isComputeCapUsable", "(L" + SG_GL_CAP + ";)Z", false));
        ins.add(new JumpInsnNode(IFNE, lOk));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new InsnNode(IRETURN));
        ins.add(lOk);
        ins.add(new FrameNode(F_SAME, 0, null, 0, null));
        run.instructions.insertBefore(anchor, ins);
        writeClass(path, cn);
        return true;
    }

    private static boolean patchTreeGrowerStandInInvoke(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        requireField(cn, "world", "L" + SG_TG_WORLD + ";");
        requireField(cn, "UNANSWERED", "Ljava/util/Set;");
        MethodNode invoke = requireMethod(cn, "invoke",
                "(Ljava/lang/Object;Ljava/lang/reflect/Method;[Ljava/lang/Object;)Ljava/lang/Object;");
        MethodNode answer = requireMethod(cn, "answer",
                "(Lmobius/seedrenderer/dh/TreeGrower$StandIn$Call;[Ljava/lang/Object;)Ljava/lang/Object;");

        boolean invokePatched = hasCall(invoke, SG_HELPER, "answerStandInExtra",
                "(L" + SG_TG_WORLD + ";Ljava/lang/reflect/Method;)Ljava/lang/Object;");
        FieldInsnNode unansweredGet = null;
        if (!invokePatched) {
            for (AbstractInsnNode n = invoke.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi
                        && fi.getOpcode() == GETSTATIC
                        && SG_STANDIN.equals(fi.owner)
                        && "UNANSWERED".equals(fi.name)) {
                    unansweredGet = fi;
                    break;
                }
            }
            if (unansweredGet == null) {
                throw new IllegalStateException("TreeGrower$StandIn.invoke missing UNANSWERED site");
            }
        }

        // Check EmptyLevelChunk -> OalgoSilentEmptyChunk in answer()
        String chunkCtorDesc = "(L" + MC_LEVEL + ";L" + MC_CHUNK_POS + ";L" + MC_HOLDER + ";)V";
        TypeInsnNode newEmpty = null;
        MethodInsnNode initEmpty = null;
        boolean hasSilentNew = false;
        boolean hasSilentInit = false;
        for (AbstractInsnNode n = answer.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW) {
                if (MC_EMPTY_CHUNK.equals(ti.desc)) {
                    newEmpty = ti;
                } else if (SG_SILENT_CHUNK.equals(ti.desc)) {
                    hasSilentNew = true;
                }
            } else if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESPECIAL
                    && "<init>".equals(mi.name)
                    && chunkCtorDesc.equals(mi.desc)) {
                if (MC_EMPTY_CHUNK.equals(mi.owner)) {
                    initEmpty = mi;
                } else if (SG_SILENT_CHUNK.equals(mi.owner)) {
                    hasSilentInit = true;
                }
            }
        }
        boolean chunkPatched = hasSilentNew && hasSilentInit && newEmpty == null && initEmpty == null;
        if (!chunkPatched && (newEmpty == null || initEmpty == null || hasSilentNew || hasSilentInit)) {
            throw new IllegalStateException("TreeGrower$StandIn.answer unexpected EmptyLevelChunk state");
        }

        if (invokePatched && chunkPatched) {
            return false;
        }
        if (!apply) {
            return true;
        }
        if (!invokePatched) {
            // Insert right before `getstatic UNANSWERED` (after its label & FrameNode):
            // aload_0; getfield world; aload_2; invokestatic answerStandInExtra;
            // dup; getstatic UNHANDLED; if_acmpeq L_pop; areturn;
            // L_pop: FrameNode(F_SAME1 [Object]); pop;
            LabelNode lPop = new LabelNode();
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(ALOAD, 0));
            ins.add(new FieldInsnNode(GETFIELD, SG_STANDIN, "world", "L" + SG_TG_WORLD + ";"));
            ins.add(new VarInsnNode(ALOAD, 2));
            ins.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "answerStandInExtra",
                    "(L" + SG_TG_WORLD + ";Ljava/lang/reflect/Method;)Ljava/lang/Object;", false));
            ins.add(new InsnNode(DUP));
            ins.add(new FieldInsnNode(GETSTATIC, SG_HELPER, "UNHANDLED", "Ljava/lang/Object;"));
            ins.add(new JumpInsnNode(IF_ACMPEQ, lPop));
            ins.add(new InsnNode(ARETURN));
            ins.add(lPop);
            ins.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/Object"}));
            ins.add(new InsnNode(POP));
            invoke.instructions.insertBefore(unansweredGet, ins);
        }
        if (!chunkPatched) {
            newEmpty.desc = SG_SILENT_CHUNK;
            initEmpty.owner = SG_SILENT_CHUNK;
        }
        writeClass(path, cn);
        return true;
    }

    private static boolean patchTreeGrower(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        String grow6Desc = "(Lnet/minecraft/world/level/levelgen/feature/Feature;"
                + "Lnet/minecraft/core/Holder;JL" + MC_BLOCKSTATE + ";"
                + "L" + SG_TG_WORLD + ";Lnet/minecraft/core/BlockPos;)L" + SG_TG_GROWN + ";";
        String growFeatDesc = "(Lnet/minecraft/world/level/levelgen/feature/Feature;"
                + "Lnet/minecraft/core/Holder;L" + MC_BLOCKSTATE + ";"
                + "Lnet/minecraft/util/RandomSource;L" + SG_TG_WORLD + ";"
                + "Lnet/minecraft/core/BlockPos;)L" + SG_TG_GROWN + ";";
        MethodNode grow6 = requireMethod(cn, "grow", grow6Desc);
        MethodNode growFeat = requireMethod(cn, "growFeature", growFeatDesc);

        boolean pGrow6 = hasCall(grow6, SG_HELPER, "hasGrowFailed", "(Ljava/lang/Object;)Z")
                && hasCall(grow6, SG_HELPER, "shouldSkipFallbackGround",
                "(L" + MC_BLOCKSTATE + ";L" + MC_BLOCKSTATE + ";)Z");
        boolean pGrowFeat = hasCall(growFeat, SG_HELPER, "markGrowFailed", "(Ljava/lang/Object;)V");
        if (pGrow6 != pGrowFeat) {
            throw new IllegalStateException("Partial patch state on TreeGrower");
        }
        boolean visPending = (cn.access & ACC_PUBLIC) == 0;
        if (cn.innerClasses != null) {
            for (InnerClassNode icn : cn.innerClasses) {
                if ((SG_TG_GROWN.equals(icn.name) || SG_TG_WORLD.equals(icn.name))
                        && (icn.access & ACC_PUBLIC) == 0) {
                    visPending = true;
                }
            }
        }
        if (pGrow6 && pGrowFeat && !visPending) {
            return false;
        }
        boolean codePending = !(pGrow6 && pGrowFeat);

        JumpInsnNode loopExitJump = null;
        JumpInsnNode sameGroundSkip = null;
        JumpInsnNode sameGroundGoto = null;
        AbstractInsnNode catchStore = null;
        if (codePending) {
            // Verify preconditions before mutating:
            boolean sawGrounds = false;
            for (AbstractInsnNode n = grow6.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC && "GROUNDS".equals(fi.name)) {
                    sawGrounds = true;
                } else if (sawGrounds && loopExitJump == null && n instanceof JumpInsnNode ji && ji.getOpcode() == IF_ICMPGE) {
                    loopExitJump = ji;
                } else if (sawGrounds && loopExitJump != null && sameGroundSkip == null
                        && n instanceof JumpInsnNode ji && ji.getOpcode() == IF_ACMPNE
                        && nextReal(ji) instanceof JumpInsnNode go && go.getOpcode() == GOTO) {
                    sameGroundSkip = ji;
                    sameGroundGoto = go;
                    break;
                }
            }
            if (loopExitJump == null || sameGroundSkip == null || sameGroundGoto == null) {
                throw new IllegalStateException("TreeGrower.grow missing expected GROUNDS loop structure");
            }

            if (growFeat.tryCatchBlocks.isEmpty()) {
                throw new IllegalStateException("TreeGrower.growFeature missing exception handler");
            }
            LabelNode catchLabel = growFeat.tryCatchBlocks.get(0).handler;
            catchStore = catchLabel.getNext();
            while (catchStore instanceof FrameNode || catchStore instanceof org.objectweb.asm.tree.LineNumberNode) {
                catchStore = catchStore.getNext();
            }
            if (!(catchStore instanceof VarInsnNode vi) || vi.getOpcode() != ASTORE) {
                throw new IllegalStateException("TreeGrower.growFeature catch handler missing ASTORE");
            }
        }

        if (!apply) {
            return true;
        }

        if (visPending) {
            cn.access = (cn.access & ~(ACC_PRIVATE | ACC_PROTECTED)) | ACC_PUBLIC;
            if (cn.innerClasses != null) {
                for (InnerClassNode icn : cn.innerClasses) {
                    if (SG_TG_GROWN.equals(icn.name) || SG_TG_WORLD.equals(icn.name)) {
                        icn.access = (icn.access & ~(ACC_PRIVATE | ACC_PROTECTED)) | ACC_PUBLIC;
                    }
                }
            }
        }

        if (codePending) {
            // 1. Entry guard in grow6: if (hasGrowFailed(feature)) return null;
            LabelNode lStart = new LabelNode();
            InsnList entry = new InsnList();
            entry.add(new VarInsnNode(ALOAD, 0));
            entry.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "hasGrowFailed", "(Ljava/lang/Object;)Z", false));
            entry.add(new JumpInsnNode(IFEQ, lStart));
            entry.add(new InsnNode(ACONST_NULL));
            entry.add(new InsnNode(ARETURN));
            entry.add(lStart);
            entry.add(new FrameNode(F_SAME, 0, null, 0, null));
            grow6.instructions.insert(entry);

            // 2. Inside GROUNDS loop right after `sameGroundSkip.label` (after FrameNode/LineNumberNode):
            AbstractInsnNode tryAnchor = sameGroundSkip.label.getNext();
            while (tryAnchor instanceof FrameNode || tryAnchor instanceof org.objectweb.asm.tree.LineNumberNode) {
                tryAnchor = tryAnchor.getNext();
            }
            InsnList loopGuard = new InsnList();
            loopGuard.add(new VarInsnNode(ALOAD, 0));
            loopGuard.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "hasGrowFailed", "(Ljava/lang/Object;)Z", false));
            loopGuard.add(new JumpInsnNode(IFNE, loopExitJump.label));
            loopGuard.add(new VarInsnNode(ALOAD, 4));
            loopGuard.add(new VarInsnNode(ALOAD, 10));
            loopGuard.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "shouldSkipFallbackGround",
                    "(L" + MC_BLOCKSTATE + ";L" + MC_BLOCKSTATE + ";)Z", false));
            loopGuard.add(new JumpInsnNode(IFNE, sameGroundGoto.label));
            grow6.instructions.insertBefore(tryAnchor, loopGuard);

            // 3. In growFeature catch handler right after `astore 7`: markGrowFailed(feature);
            InsnList markCall = new InsnList();
            markCall.add(new VarInsnNode(ALOAD, 0));
            markCall.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "markGrowFailed", "(Ljava/lang/Object;)V", false));
            growFeat.instructions.insert(catchStore, markCall);
        }

        writeClass(path, cn);
        return true;
    }

    private static boolean patchTreeGrowerInnerVisibility(
            Path path, String expectedInternalName, String methodName, String methodDesc, boolean apply)
            throws IOException {
        ClassNode cn = readClass(path);
        if (!expectedInternalName.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class " + cn.name + " (expected " + expectedInternalName + ")");
        }
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        boolean pending = (cn.access & ACC_PUBLIC) == 0 || (mn.access & ACC_PUBLIC) == 0;
        if (cn.innerClasses != null) {
            for (InnerClassNode icn : cn.innerClasses) {
                if (expectedInternalName.equals(icn.name) && (icn.access & ACC_PUBLIC) == 0) {
                    pending = true;
                }
            }
        }
        if (!pending) {
            return false;
        }
        if (!apply) {
            return true;
        }
        cn.access = (cn.access & ~(ACC_PRIVATE | ACC_PROTECTED)) | ACC_PUBLIC;
        mn.access = (mn.access & ~(ACC_PRIVATE | ACC_PROTECTED)) | ACC_PUBLIC;
        if (cn.innerClasses != null) {
            for (InnerClassNode icn : cn.innerClasses) {
                if (expectedInternalName.equals(icn.name)) {
                    icn.access = (icn.access & ~(ACC_PRIVATE | ACC_PROTECTED)) | ACC_PUBLIC;
                }
            }
        }
        writeClass(path, cn);
        return true;
    }

    private static boolean patchBiomeTreesParser(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        requireField(cn, "containers", "Ljava/util/Set;");
        MethodNode mRule = requireMethod(cn, "rule",
                "(Lnet/minecraft/core/Holder;)Lmobius/seedrenderer/dh/TreeCover$Rule;");
        MethodNode mShapes = requireMethod(cn, "shapes",
                "(Lnet/minecraft/core/Holder;I)Ljava/util/List;");
        MethodNode mGrow = requireMethod(cn, "grow",
                "(Ljava/lang/String;Lnet/minecraft/world/level/levelgen/feature/Feature;"
                + "Lmobius/seedrenderer/dh/BiomeTrees$Parser$Accept;)"
                + "Lmobius/seedrenderer/dh/BiomeTrees$Parser$Grown;");

        boolean pRule = hasCall(mRule, SG_HELPER, "filterSurfaceFeatureSteps", "(Ljava/util/List;)Ljava/util/List;");
        boolean pShapes = hasCall(mShapes, SG_HELPER, "classifyForeignFeature", "(Ljava/lang/String;Ljava/lang/String;)I");
        boolean pGrow = hasCall(mGrow, SG_HELPER, "isNullOrEmpty", "(L" + SG_TG_GROWN + ";)Z");
        if (pRule && pShapes && pGrow) {
            return false;
        }
        if (pRule || pShapes || pGrow) {
            throw new IllegalStateException("Partial patch state on BiomeTrees$Parser");
        }

        // Precondition 1 (rule): find `BiomeGenerationSettings.features()Ljava/util/List;`
        MethodInsnNode featuresCall = null;
        for (AbstractInsnNode n = mRule.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && MC_BIOME_GEN.equals(mi.owner)
                    && "features".equals(mi.name)
                    && "()Ljava/util/List;".equals(mi.desc)) {
                featuresCall = mi;
                break;
            }
        }
        if (featuresCall == null) {
            throw new IllegalStateException("BiomeTrees$Parser.rule missing BiomeGenerationSettings.features()");
        }

        // Precondition 2 (shapes): find `aload_0; aload 4; iload_2; invokevirtual contents(Feature, int)`
        // and the `goto L_storeCache` right before it (`minecraft:` branch returns List.of(); goto L_storeCache)
        AbstractInsnNode contentsStart = null;
        LabelNode storeCacheLabel = null;
        for (AbstractInsnNode n = mShapes.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && SG_BT_PARSER.equals(mi.owner)
                    && "contents".equals(mi.name)
                    && "(Lnet/minecraft/world/level/levelgen/feature/Feature;I)Ljava/util/List;".equals(mi.desc)) {
                // Walk back to `aload_0`
                AbstractInsnNode p1 = prevReal(mi); // iload 2
                AbstractInsnNode p2 = prevReal(p1); // aload 4
                AbstractInsnNode p3 = prevReal(p2); // aload 0
                if (p3 instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0) {
                    contentsStart = p3;
                    // Search backwards from p3 for the preceding `goto L_storeCache`
                    for (AbstractInsnNode b = p3.getPrevious(); b != null; b = b.getPrevious()) {
                        if (b instanceof JumpInsnNode ji && ji.getOpcode() == GOTO) {
                            storeCacheLabel = ji.label;
                            break;
                        }
                    }
                }
                break;
            }
        }
        if (contentsStart == null || storeCacheLabel == null) {
            throw new IllegalStateException("BiomeTrees$Parser.shapes missing contents() fallback site");
        }

        // Precondition 3 (grow): find loop exit `if_icmpge L_exit` and the null/empty check right after `TreeGrower.grow`
        JumpInsnNode growLoopExit = null;
        AbstractInsnNode emptyCheckStart = null; // `aload 12`
        AbstractInsnNode emptyCheckEnd = null;   // `goto L_continue`
        LabelNode continueLabel = null;
        LabelNode bodyLabel = null;
        for (AbstractInsnNode n = mGrow.instructions.getFirst(); n != null; n = n.getNext()) {
            if (growLoopExit == null && n instanceof JumpInsnNode ji && ji.getOpcode() == IF_ICMPGE) {
                growLoopExit = ji;
            } else if (n instanceof MethodInsnNode mi
                    && SG_TG.equals(mi.owner)
                    && "grow".equals(mi.name)) {
                // Sequence: astore 12, aload 12, ifnull L_cont, aload 12, invokevirtual isEmpty, ifeq L_body, goto L_cont
                AbstractInsnNode a1 = nextReal(mi);
                AbstractInsnNode a2 = nextReal(a1);
                AbstractInsnNode a3 = nextReal(a2);
                AbstractInsnNode a4 = nextReal(a3);
                AbstractInsnNode a5 = nextReal(a4);
                AbstractInsnNode a6 = nextReal(a5);
                AbstractInsnNode a7 = nextReal(a6);
                if (a1 instanceof VarInsnNode vStore && vStore.getOpcode() == ASTORE && vStore.var == 12
                        && a2 instanceof VarInsnNode vLoad && vLoad.getOpcode() == ALOAD && vLoad.var == 12
                        && a3 instanceof JumpInsnNode jNull && jNull.getOpcode() == IFNULL
                        && a5 instanceof MethodInsnNode mEmp && "isEmpty".equals(mEmp.name)
                        && a6 instanceof JumpInsnNode jBody && jBody.getOpcode() == IFEQ
                        && a7 instanceof JumpInsnNode jCont && jCont.getOpcode() == GOTO
                        && jNull.label == jCont.label) {
                    emptyCheckStart = a2;
                    emptyCheckEnd = a7;
                    continueLabel = jCont.label;
                    bodyLabel = jBody.label;
                }
                break;
            }
        }
        if (growLoopExit == null || emptyCheckStart == null || emptyCheckEnd == null) {
            throw new IllegalStateException("BiomeTrees$Parser.grow missing expected TreeGrower.grow empty-check");
        }

        if (!apply) {
            return true;
        }

        // Apply 1 (rule): insert filterSurfaceFeatureSteps right after features()
        mRule.instructions.insert(featuresCall, new MethodInsnNode(
                INVOKESTATIC, SG_HELPER, "filterSurfaceFeatureSteps",
                "(Ljava/util/List;)Ljava/util/List;", false));

        // Apply 2 (shapes): before contentsStart (which sits right after the existing FrameNode at offset 661):
        //   int cls = classifyForeignFeature(name, type);
        //   if (cls != 0) {
        //       if (cls == 2) this.containers.add(feature);
        //       result = List.of();
        //       goto storeCacheLabel;
        //   }
        // Keep cls on stack (no extra local!) using dup + iconst_2 + if_icmpne!
        LabelNode lSkipAdd = new LabelNode();
        LabelNode lProbe = new LabelNode();
        InsnList sh = new InsnList();
        sh.add(new VarInsnNode(ALOAD, 6));
        sh.add(new VarInsnNode(ALOAD, 7));
        sh.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "classifyForeignFeature",
                "(Ljava/lang/String;Ljava/lang/String;)I", false));
        sh.add(new InsnNode(DUP));
        sh.add(new JumpInsnNode(IFEQ, lProbe));
        sh.add(new InsnNode(ICONST_2));
        sh.add(new JumpInsnNode(IF_ICMPNE, lSkipAdd));
        sh.add(new VarInsnNode(ALOAD, 0));
        sh.add(new FieldInsnNode(GETFIELD, SG_BT_PARSER, "containers", "Ljava/util/Set;"));
        sh.add(new VarInsnNode(ALOAD, 4));
        sh.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        sh.add(new InsnNode(POP));
        sh.add(lSkipAdd);
        sh.add(new FrameNode(F_SAME, 0, null, 0, null));
        sh.add(new MethodInsnNode(INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        sh.add(new JumpInsnNode(GOTO, storeCacheLabel));
        sh.add(lProbe);
        sh.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{INTEGER}));
        sh.add(new InsnNode(POP));
        mShapes.instructions.insertBefore(contentsStart, sh);

        // Apply 3 (grow): replace [emptyCheckStart..emptyCheckEnd] with:
        //   aload 12; invokestatic isNullOrEmpty; ifeq bodyLabel;
        //   iload 9; ifeq growLoopExit.label; goto continueLabel;
        InsnList gr = new InsnList();
        gr.add(new VarInsnNode(ALOAD, 12));
        gr.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "isNullOrEmpty", "(L" + SG_TG_GROWN + ";)Z", false));
        gr.add(new JumpInsnNode(IFEQ, bodyLabel));
        gr.add(new VarInsnNode(ILOAD, 9));
        gr.add(new JumpInsnNode(IFEQ, growLoopExit.label));
        gr.add(new JumpInsnNode(GOTO, continueLabel));
        mGrow.instructions.insertBefore(emptyCheckStart, gr);
        AbstractInsnNode cur = emptyCheckStart;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            mGrow.instructions.remove(cur);
            if (cur == emptyCheckEnd) {
                break;
            }
            cur = nxt;
        }

        writeClass(path, cn);
        return true;
    }

    private static boolean patchSeedWorldGenerator(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        requireField(cn, "IN_FLIGHT", "Ljava/util/concurrent/atomic/AtomicInteger;");
        MethodNode mInit = requireMethodByName(cn, "<init>");
        MethodNode mClose = requireMethod(cn, "close", "()V");
        MethodNode mGen = requireMethod(cn, "generate",
                "(IIIIBLcom/seibel/distanthorizons/api/objects/data/IDhApiFullDataSource;"
                + "Ljava/util/function/Consumer;)V");

        boolean hasField = findField(cn, "oalgo$closed") != null;
        boolean hasReset = hasCall(mInit, SG_HELPER, "resetShutdownState", "()V");
        boolean hasSuppress = hasCall(mGen, SG_HELPER, "shouldSuppressGenerateError", "(ZLjava/lang/Throwable;)Z");
        if (hasField && hasReset && hasSuppress) {
            return false;
        }
        if (hasField || hasReset || hasSuppress) {
            throw new IllegalStateException("Partial patch state on SeedWorldGenerator");
        }

        // Precondition: find Throwable catch handler in generate()
        TryCatchBlockNode catchTcb = null;
        for (TryCatchBlockNode tcb : mGen.tryCatchBlocks) {
            if ("java/lang/Throwable".equals(tcb.type)) {
                catchTcb = tcb;
                break;
            }
        }
        if (catchTcb == null) {
            throw new IllegalStateException("SeedWorldGenerator.generate missing Throwable catch handler");
        }
        AbstractInsnNode catchFirst = catchTcb.handler.getNext();
        while (catchFirst instanceof FrameNode || catchFirst instanceof org.objectweb.asm.tree.LineNumberNode) {
            catchFirst = catchFirst.getNext();
        }
        if (!(catchFirst instanceof VarInsnNode vi) || vi.getOpcode() != ASTORE) {
            throw new IllegalStateException("SeedWorldGenerator.generate catch handler missing ASTORE");
        }

        AbstractInsnNode initRet = null;
        for (AbstractInsnNode n = mInit.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) {
                initRet = n;
                break;
            }
        }
        if (initRet == null) {
            throw new IllegalStateException("SeedWorldGenerator.<init> missing RETURN");
        }

        if (!apply) {
            return true;
        }

        // 1. Add private volatile boolean oalgo$closed;
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_VOLATILE, "oalgo$closed", "Z", null, null));

        // 2. Call resetShutdownState() right before RETURN in <init>
        mInit.instructions.insertBefore(initRet, new MethodInsnNode(
                INVOKESTATIC, SG_HELPER, "resetShutdownState", "()V", false));

        // 3. Set this.oalgo$closed = true at entry of close()
        InsnList cl = new InsnList();
        cl.add(new VarInsnNode(ALOAD, 0));
        cl.add(new InsnNode(ICONST_1));
        cl.add(new FieldInsnNode(PUTFIELD, SG_SWG, "oalgo$closed", "Z"));
        mClose.instructions.insert(cl);

        // 4. Entry early-return in generate(): if (this.oalgo$closed) return;
        LabelNode lGenStart = new LabelNode();
        InsnList ge = new InsnList();
        ge.add(new VarInsnNode(ALOAD, 0));
        ge.add(new FieldInsnNode(GETFIELD, SG_SWG, "oalgo$closed", "Z"));
        ge.add(new JumpInsnNode(IFEQ, lGenStart));
        ge.add(new InsnNode(RETURN));
        ge.add(lGenStart);
        ge.add(new FrameNode(F_SAME, 0, null, 0, null));
        mGen.instructions.insert(ge);

        // 5. Catch handler suppression right before `astore 11` (Throwable is on top of stack):
        //   dup; aload_0; getfield oalgo$closed; swap;
        //   invokestatic shouldSuppressGenerateError(ZThrowable)Z;
        //   ifeq L_orig; pop; getstatic IN_FLIGHT; invokevirtual decrementAndGet; pop; return;
        //   L_orig: FrameNode(F_SAME1 [Throwable]);
        LabelNode lOrigCatch = new LabelNode();
        InsnList gc = new InsnList();
        gc.add(new InsnNode(DUP));
        gc.add(new VarInsnNode(ALOAD, 0));
        gc.add(new FieldInsnNode(GETFIELD, SG_SWG, "oalgo$closed", "Z"));
        gc.add(new InsnNode(SWAP));
        gc.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "shouldSuppressGenerateError",
                "(ZLjava/lang/Throwable;)Z", false));
        gc.add(new JumpInsnNode(IFEQ, lOrigCatch));
        gc.add(new InsnNode(POP));
        gc.add(new FieldInsnNode(GETSTATIC, SG_SWG, "IN_FLIGHT", "Ljava/util/concurrent/atomic/AtomicInteger;"));
        gc.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "decrementAndGet", "()I", false));
        gc.add(new InsnNode(POP));
        gc.add(new InsnNode(RETURN));
        gc.add(lOrigCatch);
        gc.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        mGen.instructions.insertBefore(catchFirst, gc);

        writeClass(path, cn);
        return true;
    }

    private static boolean patchModStructuresWorld(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        MethodNode mOnce = requireMethod(cn, "once", "(Ljava/lang/String;Ljava/lang/RuntimeException;)V");
        MethodNode mCollect = requireMethod(cn, "collect",
                "(Lmobius/seedrenderer/sample/SeedColumnSampler;IIILjava/util/List;)V");

        boolean pOnce = hasCall(mOnce, SG_HELPER, "isShutdownConfigError", "(Ljava/lang/Throwable;)Z");
        boolean pCollect = hasCall(mCollect, SG_HELPER, "isConfigUnloaded", "()Z");
        if (pOnce && pCollect) {
            return false;
        }
        if (pOnce != pCollect) {
            throw new IllegalStateException("Partial patch state on ModStructures$World");
        }

        // Precondition in collect(): find first `Iterator.hasNext()Z` followed by `IFEQ L_done`
        JumpInsnNode hasNextExit = null;
        for (AbstractInsnNode n = mCollect.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "java/util/Iterator".equals(mi.owner)
                    && "hasNext".equals(mi.name)
                    && nextReal(n) instanceof JumpInsnNode ji
                    && ji.getOpcode() == IFEQ) {
                hasNextExit = ji;
                break;
            }
        }
        if (hasNextExit == null) {
            throw new IllegalStateException("ModStructures$World.collect missing sets iterator loop");
        }

        if (!apply) {
            return true;
        }

        // 1. In once(what, problem): if (isShutdownConfigError(problem)) return;
        LabelNode lOnceCont = new LabelNode();
        InsnList oi = new InsnList();
        oi.add(new VarInsnNode(ALOAD, 2));
        oi.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "isShutdownConfigError", "(Ljava/lang/Throwable;)Z", false));
        oi.add(new JumpInsnNode(IFEQ, lOnceCont));
        oi.add(new InsnNode(RETURN));
        oi.add(lOnceCont);
        oi.add(new FrameNode(F_SAME, 0, null, 0, null));
        mOnce.instructions.insert(oi);

        // 2. In collect() right after `ifeq L_done`: if (isConfigUnloaded()) goto L_done;
        InsnList ci = new InsnList();
        ci.add(new MethodInsnNode(INVOKESTATIC, SG_HELPER, "isConfigUnloaded", "()Z", false));
        ci.add(new JumpInsnNode(IFNE, hasNextExit.label));
        mCollect.instructions.insert(hasNextExit, ci);

        writeClass(path, cn);
        return true;
    }

    private static boolean patchSeedGenConfig(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        requireField(cn, "THROUGHPUT", "L" + SG_THROUGHPUT + ";");
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        FieldInsnNode getAgg = null;
        boolean alreadyBalanced = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETSTATIC
                    && SG_THROUGHPUT.equals(fi.owner)
                    && nextReal(fi) instanceof FieldInsnNode put
                    && put.getOpcode() == PUTSTATIC
                    && SG_CONFIG.equals(put.owner)
                    && "THROUGHPUT".equals(put.name)) {
                if ("BALANCED".equals(fi.name)) {
                    alreadyBalanced = true;
                } else if ("AGGRESSIVE".equals(fi.name)) {
                    getAgg = fi;
                }
                break;
            }
        }
        if (alreadyBalanced) {
            return false;
        }
        if (getAgg == null) {
            throw new IllegalStateException("SeedGenConfig.<clinit> missing THROUGHPUT = AGGRESSIVE");
        }
        if (!apply) {
            return true;
        }
        getAgg.name = "BALANCED";
        writeClass(path, cn);
        return true;
    }

    private static boolean patchThroughputLimits(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        requireField(cn, "RENDER_YIELD_QUEUE", "I");
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        AbstractInsnNode ldcMax = null;
        boolean already64 = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "seedrenderer.renderYieldQueue".equals(ldc.cst)) {
                AbstractInsnNode nxt = nextReal(ldc);
                if (nxt instanceof LdcInsnNode val && Integer.valueOf(Integer.MAX_VALUE).equals(val.cst)) {
                    ldcMax = val;
                } else if (nxt instanceof IntInsnNode ii && ii.getOpcode() == BIPUSH && ii.operand == 64) {
                    already64 = true;
                }
                break;
            }
        }
        if (already64) {
            return false;
        }
        if (ldcMax == null) {
            throw new IllegalStateException("ThroughputLimits.<clinit> missing renderYieldQueue Integer.MAX_VALUE");
        }
        if (!apply) {
            return true;
        }
        clinit.instructions.set(ldcMax, new IntInsnNode(BIPUSH, 64));
        writeClass(path, cn);
        return true;
    }

    private static boolean patchNeoForgePlatformDynamicRegistries(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        MethodNode mn = requireMethod(cn, "dynamicRegistries", "()Ljava/util/List;");
        boolean hasOldCall = hasCall(mn, NF_DP_HOOKS, "getWorldRegistriesWithDimensions", "()Ljava/util/stream/Stream;");
        boolean hasWorldRegs = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETSTATIC
                    && MC_REG_LOADER.equals(fi.owner)
                    && "WORLD_REGISTRIES".equals(fi.name)
                    && "Ljava/util/List;".equals(fi.desc)) {
                hasWorldRegs = true;
                break;
            }
        }
        if (hasWorldRegs && !hasOldCall) {
            return false;
        }
        if (!hasOldCall || hasWorldRegs) {
            throw new IllegalStateException("NeoForgePlatform.dynamicRegistries unexpected bytecode");
        }
        if (!apply) {
            return true;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
        mn.instructions.add(new FieldInsnNode(GETSTATIC, MC_REG_LOADER, "WORLD_REGISTRIES", "Ljava/util/List;"));
        mn.instructions.add(new InsnNode(ARETURN));
        writeClass(path, cn);
        return true;
    }
}
"""


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
    if env_cp:
        parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
        if all(p.is_file() for p in parts) and len(parts) >= 2:
            return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots = [
        repo_root.parent / "_build" / "gradle-9.4.1" / "lib",
        repo_root.parent / "_build",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]
    needed = ("asm-9.", "asm-tree-9.")
    found: dict[str, pathlib.Path] = {}
    for root in search_roots:
        if not root.exists():
            continue
        for p in sorted(root.rglob("*.jar"), reverse=True):
            name = p.name
            if "sources" in name or "javadoc" in name:
                continue
            for prefix in needed:
                if name.startswith(prefix) and prefix not in found:
                    found[prefix] = p
        if len(found) == len(needed):
            break
    if len(found) != len(needed):
        raise RuntimeError("OW2 ASM 9.x jars (asm, asm-tree) not found. Set OALGO_ASM_CP.")
    return [found[k] for k in needed]


def find_jdk_tool(name: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    for env_key in ("OALGO_JDK25", "JAVA_HOME"):
        val = os.environ.get(env_key, "").strip()
        if val:
            cand = pathlib.Path(val) / "bin" / f"{name}{ext}"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"JDK tool '{name}' not found on PATH / JAVA_HOME / OALGO_JDK25.")


def patch_seedgen_mixin_json(raw: bytes) -> tuple[bytes, bool]:
    obj = json.loads(raw.decode("utf-8"))
    mixins = obj.get("mixins")
    if not isinstance(mixins, list):
        raise ValueError("seedrenderer.dh.mixins.json missing 'mixins' list")
    filtered = [m for m in mixins if m not in SEEDGEN_INCOMPAT_DH341_MIXINS]
    if len(filtered) == len(mixins):
        return raw, False
    obj["mixins"] = filtered
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8"), True


def rewrite_jar_deterministic(
    jar_path: pathlib.Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            entries = sorted(zin.infolist(), key=lambda zi: zi.filename)
            written: set[str] = set()
            with zipfile.ZipFile(tmp_jar, "w") as zout:
                for zi in entries:
                    written.add(zi.filename)
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = additions.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    out_zi = zipfile.ZipInfo(zi.filename, date_time=ZIP_DT)
                    if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                        out_zi.compress_type = zipfile.ZIP_STORED
                    else:
                        out_zi.compress_type = zipfile.ZIP_DEFLATED
                    out_zi.external_attr = zi.external_attr
                    zout.writestr(out_zi, data)
                for name in sorted(additions):
                    if name in written:
                        continue
                    out_zi = zipfile.ZipInfo(name, date_time=ZIP_DT)
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_zi, additions[name])
        os.replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink(missing_ok=True)


def run_target(mode: str, target: str, jar_path: pathlib.Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    required_classes = DH_TARGET_CLASSES if target == "dh" else SEEDGEN_TARGET_CLASSES
    mixin_bytes: bytes | None = None
    mixin_pending = False

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [c for c in required_classes if c not in names]
        if target == "seedgen" and SEEDGEN_MIXIN_JSON not in names:
            missing.append(SEEDGEN_MIXIN_JSON)
        if missing:
            print(f"ERROR [{target}]: {jar_path.name} missing required entries: {missing}", file=sys.stderr)
            return 2
        extracted: dict[str, bytes] = {c: zf.read(c) for c in required_classes}
        if target == "seedgen":
            for extra in SEEDGEN_EXTRA_CLASSES:
                if extra in names:
                    extracted[extra] = zf.read(extra)
            mixin_bytes, mixin_pending = patch_seedgen_mixin_json(zf.read(SEEDGEN_MIXIN_JSON))

    asm_jars = find_asm_jars()
    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp_asm = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_dh_sg_perf_") as td:
        work = pathlib.Path(td)
        src_dir = work / "src"
        bin_dir = work / "bin"
        cls_dir = work / "classes"
        src_dir.mkdir()
        bin_dir.mkdir()
        cls_dir.mkdir()

        java_file = src_dir / "DhSeedGenPerfPatcher.java"
        java_file.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

        for rel, raw in extracted.items():
            out_p = cls_dir / rel
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_bytes(raw)

        c_res = subprocess.run(
            [javac, "-cp", cp_asm, "-d", str(bin_dir), str(java_file)],
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print(c_res.stdout, file=sys.stderr)
            print(c_res.stderr, file=sys.stderr)
            return 2

        run_cp = cp_asm + os.pathsep + str(bin_dir)
        r_res = subprocess.run(
            [java, "-cp", run_cp, "DhSeedGenPerfPatcher", mode, target, str(cls_dir)],
            capture_output=True,
            text=True,
        )
        if r_res.stdout:
            print(r_res.stdout, end="")
        if r_res.stderr:
            print(r_res.stderr, end="", file=sys.stderr)

        if r_res.returncode not in (0, 1):
            return 2

        asm_pending = r_res.returncode == 1
        any_pending = asm_pending or mixin_pending

        if mode == "check":
            status = "pending" if any_pending else "up-to-date"
            print(f"[{target}] {jar_path.name}: {status}")
            return 1 if any_pending else 0

        replacements: dict[str, bytes] = {}
        additions: dict[str, bytes] = {}
        if mixin_pending and mixin_bytes is not None:
            replacements[SEEDGEN_MIXIN_JSON] = mixin_bytes

        for rel in required_classes:
            new_bytes = (cls_dir / rel).read_bytes()
            if new_bytes != extracted[rel]:
                replacements[rel] = new_bytes

        if target == "seedgen":
            for extra in SEEDGEN_EXTRA_CLASSES:
                extra_file = cls_dir / extra
                if extra_file.is_file():
                    new_extra = extra_file.read_bytes()
                    if extra in extracted:
                        if new_extra != extracted[extra]:
                            replacements[extra] = new_extra
                    else:
                        additions[extra] = new_extra

        if replacements or additions:
            rewrite_jar_deterministic(jar_path, replacements, additions)
            print(
                f"[{target}] {jar_path.name}: patched "
                f"(modified={len(replacements)} added={len(additions)})"
            )
        else:
            print(f"[{target}] {jar_path.name}: already up-to-date")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic ASM 9.x perf & stability patcher for DistantHorizons & SeedGen (MC 26.4)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error.")
    mode.add_argument("--apply", action="store_true", help="Apply patches deterministically in-place.")
    parser.add_argument(
        "--target",
        required=True,
        choices=("dh", "seedgen"),
        help="Which JAR patch set to run.",
    )
    parser.add_argument("jar", type=pathlib.Path, help="Path to target JAR.")
    args = parser.parse_args(sys.argv[1:])
    try:
        return run_target("apply" if args.apply else "check", args.target, args.jar)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
