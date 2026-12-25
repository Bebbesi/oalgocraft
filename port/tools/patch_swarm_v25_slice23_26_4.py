#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x Wave 3 Slice 23 patcher (MC 26.4 / NeoForge 26.4).

Targets (--target):
  scalablelux     ScalableLux-NeoForge-26.4.jar
    - ca/spottedleaf/starlight/mixin/common/world/LevelMixin.scalablelux$getAnyChunkImmediately:
      fix getChunk(chunkX, chunkX, ...) typo -> getChunk(chunkX, chunkZ, ...).

  moreculling     moreculling-neoforge-26.4-1.10.0-beta.1.jar (preserves v23 null_state & v24 alpha)
    - ca/fxco/moreculling/utils/SpriteUtils.doesHaveTranslucency:
      fix off-by-one x <= width / y <= height -> x < width / y < height (OOB on mismatched sprite sizes).
    - ca/fxco/moreculling/utils/CullingUtils:
      * shouldCullBack: null-guard Minecraft.getInstance().level (return false).
      * shouldCullPaintingBack: null-guard level (return false).
      * cullSignText: check state.hasProperty(StandingSignBlock.ROTATION) before getValue (return true).
      * shouldDrawFaceCheck: null-guard view.getBlockState(pos) (treat null as not surrounded).
    - ca/fxco/moreculling/mixin/blockstates/Block_neoforgeDrawSideMixin.moreculling$customShouldDrawSide:
      null-guard thisState/sideState (return true before casting to MoreStateCulling).

  perfutils       PerfUtils-Suite-26.4.jar (preserves v23 packetfixer_varint21 & v23 perfutils_rework)
    - dev/tonimatas/packetfixer/mixins/VarIntMixin:
      cap getByteSize & read max bytes at 5 (fixes 1.07B-iteration CPU hang on negative VarInt).
    - dev/tonimatas/packetfixer/mixins/VarLongMixin:
      cap getByteSize & read max bytes at 10 (fixes 1.07B-iteration CPU hang on negative VarLong) & fix typo.
    - dev/tonimatas/packetfixer/util/Config:
      close InputStream / OutputStream via try-finally helpers (prevents Windows FD locks).
    - de/melanx/simplebackups/compression/ZstdCompression.isAvailable:
      also verify org.apache.commons.compress.archivers.tar.TarArchiveOutputStream (avoids NCDFE).
    - de/melanx/simplebackups/merging/ZstdMerger.mergeFiles:
      guard with ZstdCompression.isAvailable() (avoids NCDFE).
    - de/melanx/simplebackups/compression/CompressionBase:
      rethrow IOException|SbkException in makeBackup instead of swallowing & returning partial file;
      close Files.walk stream in deleteTempDir.
    - de/melanx/simplebackups/BackupThread.run:
      remove duplicate trailing addBackupLog + saveStorageSize outside if (backupResult != null).
    - de/melanx/simplebackups/BackupChain:
      close Files.walk stream in deleteFiles & BufferedReader in readMetadata.
    - de/melanx/simplebackups/BackupChainManager:
      close Files.walk stream in reloadAllChains.
    - bl4ckscor3/mod/xptome/XPTomeItem:
      fix use() comparison actuallyRemoved < xpForPlayer -> actuallyRemoved < xpToRetrieve;
      fix addXP() int overflow stored + amount <= maxStorage -> amount <= maxStorage - stored.

  crashassistant  CrashAssistant-neoforge-26.4-1.11.15.jar (preserves v24 delete_race)
    Outer JAR:
    - dev/kostromdan/mods/crash_assistant/common_config/loading_utils/JarInJarHelper:
      * lambda$killAndDeleteOldApps$*: trim() before Long.parseLong(content), daemon Timer(true),
        guard else-if sibling file delete with oalgo$isOwnerAlive(processInfo).
      * unzipFromJar: close jarStream in finally.
    - dev/kostromdan/mods/crash_assistant/common_config/utils/ProcessHelperProcessHandleImpl:
      * formatChildProcessInfo: guard Optional<Instant>.get() -> -1L if empty.
    - dev/kostromdan/mods/crash_assistant/common_config/config/CrashAssistantLocalConfig:
      * getBoolean: Boolean.TRUE.equals(config.get(key)) (prevents NPE unboxing null).
    Nested META-INF/jarjar/app.jar (rewritten deterministically & stored ZIP_STORED):
    - dev/kostromdan/mods/crash_assistant/app/utils/gpu/VulkanGPUDetector:
      replace 3x removed LWJGL 3.4.3 callocStack(MemoryStack) -> calloc(MemoryStack).
    - dev/kostromdan/mods/crash_assistant/app/utils/FileUtils & FileUtils$1:
      skip *_pid<pid>.tmp when owner PID is still alive & swallow per-file IOException.
    - dev/kostromdan/mods/crash_assistant/app/logs_analyser/crash_reasons/log/ScriptedAnalysis:
      on FileAlreadyExistsException when disabling a mod, show error dialog instead of deleting modFile.
    - dev/kostromdan/mods/crash_assistant/app/logs_analyser/crash_reasons/advanced/ModuleResolution:
      guard split("java.lang.module.ResolutionException: ")[1] against AIOOBE.
    - dev/kostromdan/mods/crash_assistant/app/utils/UUIDUtils:
      set checkStartTime before isStarted.getAndSet(true).
    - dev/kostromdan/mods/crash_assistant/app/class_loading/Boot:
      drain stdout in getBootWarningsOutput before process.waitFor() (prevents pipe deadlock).

  lithium         lithium-neoforge-0.27.0+mc26.4.jar (preserves v23 perf_lithium_blockinfo)
    - sleeping.hopper.HopperBlockEntityMixin: ordinal=1 on Direction.getOpposite + null-guard tickWrapper.
    - block.hopper.HopperBlockEntityMixin: BLOCK_ENTITY mode only when instanceof BlockEntity (fixes CCE).
    - ai.non_poi_block_search.RemoveBlockGoalMixin: check NeoForge BlockState.canEntityDestroy.
    - collections.chunk_tickets.SortedArraySetMixin: Arrays.fill null tail on removeIf.
    - collections.entity_filtering.ClassInstanceMultiMapMixin: restore baseClass.isAssignableFrom guard.
    - common.shapes.VoxelShapeHelper: guard size<=0 & fill(xSize-1, ySize-1, zSize-1).
    - common.initialization.OalgoParallelBlockInfo: loop join() until terminated on InterruptedException.
    - util.item_component_and_count_tracking.ItemStackMixin: count==0 -> count<=0.
    - world.tick_scheduler.LevelChunkTicksMixin: check >=4096 before mutating TYPE_2_INDEX.
    - block.moving_block_shapes.PistonMovingBlockEntityMixin: bounds-check merged shape index.
    - sleeping.sculk_sensor_shrieker.{SculkSensor,SculkShrieker}BlockEntityMixin: wake on currentVibration!=null.
    - common.ai.brain.SensorHelper: guard double-disable overflow & normalize negative timeToTick.

  servercore      servercore-neoforge-1.6.0+26.4.jar
    - common.activation_range.ActivationRange: init maxRange to defaultActivationType().activationRange().
    - common.dynamic.DynamicManager: apply client render/sim distance on Minecraft.execute() clamped to IntRangeBase.
    - common.commands.StatisticsCommand: replace trailing \\s+\\d+$ & guard nextPage click when page>=pageCount.
    - mixin.features.activation_range.inactive_ticks.BeeMixin: use level().getGameTime()%20L instead of fullTickCount.
    - mixin.optimizations.ticking.chunk.cache.ServerChunkCacheMixin: guard chunk.loaded before ticking.

  spark           spark-1.10.201-neoforge.jar
    - common.sampler.java.JavaSampler$InsertDataTask: null-guard threadInfo before getThreadName().
    - common.metric.MetricSeries: reject out-of-order timestamps under lock (prevents uint32 delta ISE).
    - common.command.modules.SamplerModule: pass captured sampler to unsetActiveSampler on failure.
    - common.sampler.async.AsyncSampler: null-guard currentJob in stop().
    - common.sampler.java.JavaSampler: null-guard task in stop().
    - common.util.BytebinClient: safely close error/input streams in postContent finally.
    - common.sampler.async.jfr.JfrReader: close SeekableByteChannel if constructor throws.
    - common.command.modules.GcMonitoringModule (+$ReportingGcMonitor): synchronize static DecimalFormat.
    - common.monitor.tick.TickMonitor: synchronize static DecimalFormat.
    - common.monitor.memory.GarbageCollectionMonitor: CopyOnWriteArrayList for listeners.
    - common.util.StatisticFormatter: guard Strings.repeat count<=0 & max<=0.0.
    - minecraft.sender.MinecraftServerCommandSender: fix inverted getEntity()!=null -> ==null.
    - common.util.log.SparkStaticLogger: fix logger==null -> logger==Logger.FALLBACK.
    - common.sampler.async.AsyncProfilerAccess: null-guard getCause().getMessage() before contains("libstdc++").

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW FrameNodes only
(NO ClassWriter.COMPUTE_FRAMES), verified with CheckClassAdapter + BasicVerifier.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DETERMINISTIC_DT = (2026, 4, 1, 0, 0, 0)

DEFAULT_JARS: dict[str, Path] = {
    "scalablelux": Path(r"C:\oalgocraft\_build\missing-mods-staged\ScalableLux-NeoForge-26.4.jar"),
    "moreculling": Path(r"C:\oalgocraft\_build\merged-suites-v4\moreculling-neoforge-26.4-1.10.0-beta.1.jar"),
    "perfutils": Path(r"C:\oalgocraft\_build\merged-suites-v5\PerfUtils-Suite-26.4.jar"),
    "crashassistant": Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\CrashAssistant-neoforge-26.4-1.11.15.jar"),
    "lithium": Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\lithium-neoforge-0.27.0+mc26.4.jar"),
    "servercore": Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\servercore-neoforge-1.6.0+26.4.jar"),
    "spark": Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\spark-1.10.201-neoforge.jar"),
}

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchSlice23 {
    private static int pending = 0;
    private static int already = 0;

    private static ClassNode read(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : check.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(check.name, m);
            } catch (Exception e) {
                throw new IllegalStateException("BasicVerifier failed on " + check.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return m;
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: missing " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static boolean hasCall(MethodNode m, String owner, String name) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name)) return true;
        }
        return false;
    }

    // ==================== SCALABLELUX ====================
    private static byte[] patchScalableLuxLevelMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "scalablelux$getAnyChunkImmediately", "(II)Lnet/minecraft/world/level/chunk/ChunkAccess;");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/world/level/chunk/ChunkSource".equals(mi.owner)
                    && "getChunk".equals(mi.name)
                    && "(IILnet/minecraft/world/level/chunk/status/ChunkStatus;Z)Lnet/minecraft/world/level/chunk/ChunkAccess;".equals(mi.desc)) {
                AbstractInsnNode pFalse = prevReal(mi);
                AbstractInsnNode pStatus = prevReal(pFalse);
                AbstractInsnNode pArg2 = prevReal(pStatus);
                AbstractInsnNode pArg1 = prevReal(pArg2);
                if (pArg1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ILOAD && v1.var == 1
                        && pArg2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD) {
                    if (v2.var == 2) {
                        already++;
                        return data;
                    }
                    if (v2.var == 1) {
                        pending++;
                        if (checkOnly) return data;
                        v2.var = 2;
                        return writeAndVerify(cn);
                    }
                }
            }
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected scalablelux$getAnyChunkImmediately");
    }

    // ==================== MORECULLING ====================
    private static byte[] patchMoreCullingSpriteUtils(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "doesHaveTranslucency", "(Lcom/mojang/blaze3d/platform/NativeImage;Ljava/util/List;IIII)Z");
        int alreadyCount = 0;
        List<JumpInsnNode> toFix = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "com/mojang/blaze3d/platform/NativeImage".equals(mi.owner)
                    && ("getWidth".equals(mi.name) || "getHeight".equals(mi.name))
                    && "()I".equals(mi.desc)) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof JumpInsnNode j) {
                    if (j.getOpcode() == Opcodes.IF_ICMPGT) toFix.add(j);
                    else if (j.getOpcode() == Opcodes.IF_ICMPGE) alreadyCount++;
                }
            }
        }
        if (toFix.isEmpty() && alreadyCount >= 2) {
            already++;
            return data;
        }
        if (toFix.size() != 2) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected 2 IF_ICMPGT in SpriteUtils.doesHaveTranslucency, got " + toFix.size());
        }
        pending++;
        if (checkOnly) return data;
        for (JumpInsnNode j : toFix) {
            j.setOpcode(Opcodes.IF_ICMPGE);
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchMoreCullingUtils(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        // 1. shouldCullBack: null-guard level
        MethodNode mCullBack = findMethod(cn, "shouldCullBack", "(Lnet/minecraft/client/renderer/entity/state/ItemFrameRenderState;)Z");
        boolean cbDone = hasCall(mCullBack, cn.name, "oalgo$getBlockStateOrNull");
        // 2. shouldCullPaintingBack: null-guard level
        MethodNode mCullPaint = findMethod(cn, "shouldCullPaintingBack", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;Lnet/minecraft/core/Direction;)Z");
        boolean cpDone = hasCall(mCullPaint, cn.name, "oalgo$getBlockStateOrNull");
        // 3. cullSignText: hasProperty(StandingSignBlock.ROTATION)
        MethodNode mSign = findMethod(cn, "cullSignText", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;ZLnet/minecraft/world/level/block/entity/SignText;)Z");
        boolean signDone = hasCall(mSign, cn.name, "oalgo$getSignRotation");
        // 4. shouldDrawFaceCheck: null-guard view.getBlockState(pos)
        MethodNode mCheck = findMethod(cn, "shouldDrawFaceCheck", "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Ljava/util/Optional;");
        boolean chkDone = hasCall(mCheck, cn.name, "oalgo$isLeafOrFull");
        boolean hasHelpers = hasMethod(cn, "oalgo$getBlockStateOrNull", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;")
                && hasMethod(cn, "oalgo$getSignRotation", "(Lnet/minecraft/world/level/block/state/BlockState;)I")
                && hasMethod(cn, "oalgo$isLeafOrFull", "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/Direction;)Z");

        if (cbDone && cpDone && signDone && chkDone && hasHelpers) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;

        // Add tiny clean static helpers
        if (!hasMethod(cn, "oalgo$getBlockStateOrNull", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getBlockStateOrNull",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", null, null);
            LabelNode lNonNull = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lNonNull);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        if (!hasMethod(cn, "oalgo$getSignRotation", "(Lnet/minecraft/world/level/block/state/BlockState;)I")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getSignRotation",
                    "(Lnet/minecraft/world/level/block/state/BlockState;)I", null, null);
            LabelNode lHas = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/StandingSignBlock", "ROTATION", "Lnet/minecraft/world/level/block/state/properties/IntegerProperty;"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "hasProperty", "(Lnet/minecraft/world/level/block/state/properties/Property;)Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lHas));
            h.instructions.add(new InsnNode(Opcodes.ICONST_M1));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(lHas);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/level/block/state/BlockState"}, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/StandingSignBlock", "ROTATION", "Lnet/minecraft/world/level/block/state/properties/IntegerProperty;"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        if (!hasMethod(cn, "oalgo$isLeafOrFull", "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/Direction;)Z")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isLeafOrFull",
                    "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/Direction;)Z", null, null);
            LabelNode lNonNull = new LabelNode();
            LabelNode lFalse = new LabelNode();
            LabelNode lTrue = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(lNonNull);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/block/state/BlockState", "net/minecraft/core/Direction"}, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
            h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "ca/fxco/moreculling/api/block/LeavesCulling"));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "canOcclude", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "ca/fxco/moreculling/api/blockstate/StateCullingShapeCache"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getOpposite", "()Lnet/minecraft/core/Direction;", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "ca/fxco/moreculling/api/blockstate/StateCullingShapeCache", "moreculling$getFaceCullingShape", "(Lnet/minecraft/core/Direction;)Lnet/minecraft/world/phys/shapes/VoxelShape;", true));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "block", "()Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFalse));
            h.instructions.add(lTrue);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/block/state/BlockState", "net/minecraft/core/Direction"}, 0, new Object[0]));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(lFalse);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/block/state/BlockState", "net/minecraft/core/Direction"}, 0, new Object[0]));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        // Patch shouldCullBack: replace getBlockState -> oalgo$getBlockStateOrNull + if (bs == null) return false;
        if (!cbDone) {
            boolean found = false;
            for (AbstractInsnNode n = mCullBack.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && "net/minecraft/client/multiplayer/ClientLevel".equals(mi.owner)
                        && "getBlockState".equals(mi.name)
                        && "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;".equals(mi.desc)) {
                    MethodInsnNode call = new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getBlockStateOrNull",
                            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false);
                    mCullBack.instructions.set(mi, call);
                    AbstractInsnNode nxt = nextReal(call); // ASTORE 3
                    if (!(nxt instanceof VarInsnNode vStore && vStore.getOpcode() == Opcodes.ASTORE)) {
                        throw new IllegalStateException("PRECONDITION_MISMATCH: expected ASTORE after shouldCullBack.getBlockState");
                    }
                    int slot = vStore.var;
                    LabelNode lOk = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, slot));
                    g.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                    g.add(new InsnNode(Opcodes.ICONST_0));
                    g.add(new InsnNode(Opcodes.IRETURN));
                    g.add(lOk);
                    g.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                        "net/minecraft/client/renderer/entity/state/ItemFrameRenderState",
                        "net/minecraft/core/Direction",
                        "net/minecraft/core/BlockPos",
                        "net/minecraft/world/level/block/state/BlockState"
                    }, 0, new Object[0]));
                    mCullBack.instructions.insert(vStore, g);
                    found = true;
                    break;
                }
            }
            if (!found) throw new IllegalStateException("PRECONDITION_MISMATCH: shouldCullBack getBlockState not found");
        }

        // Patch shouldCullPaintingBack: replace Level.getBlockState -> oalgo$getBlockStateOrNull + if (bs == null) return false;
        if (!cpDone) {
            boolean found = false;
            for (AbstractInsnNode n = mCullPaint.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && "net/minecraft/world/level/Level".equals(mi.owner)
                        && "getBlockState".equals(mi.name)
                        && "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;".equals(mi.desc)) {
                    MethodInsnNode call = new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getBlockStateOrNull",
                            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false);
                    mCullPaint.instructions.set(mi, call);
                    AbstractInsnNode nxt = nextReal(call); // ASTORE 5
                    if (!(nxt instanceof VarInsnNode vStore && vStore.getOpcode() == Opcodes.ASTORE)) {
                        throw new IllegalStateException("PRECONDITION_MISMATCH: expected ASTORE after shouldCullPaintingBack.getBlockState");
                    }
                    int slot = vStore.var;
                    LabelNode lOk = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, slot));
                    g.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                    g.add(new InsnNode(Opcodes.ICONST_0));
                    g.add(new InsnNode(Opcodes.IRETURN));
                    g.add(lOk);
                    g.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                        "net/minecraft/core/BlockPos",
                        "net/minecraft/core/Direction",
                        "net/minecraft/core/Direction",
                        "net/minecraft/core/BlockPos",
                        "net/minecraft/world/level/Level",
                        "net/minecraft/world/level/block/state/BlockState"
                    }, 0, new Object[0]));
                    mCullPaint.instructions.insert(vStore, g);
                    found = true;
                    break;
                }
            }
            if (!found) throw new IllegalStateException("PRECONDITION_MISMATCH: shouldCullPaintingBack getBlockState not found");
        }

        // Patch cullSignText: replace getValue(ROTATION) + CHECKCAST Integer + intValue -> oalgo$getSignRotation(state); if < 0 return true;
        if (!signDone) {
            boolean found = false;
            for (AbstractInsnNode n = mSign.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && "net/minecraft/world/level/block/StandingSignBlock".equals(fi.owner)
                        && "ROTATION".equals(fi.name)) {
                    AbstractInsnNode n1 = nextReal(fi); // getValue
                    AbstractInsnNode n2 = nextReal(n1); // checkcast Integer
                    AbstractInsnNode n3 = nextReal(n2); // intValue
                    if (!(n1 instanceof MethodInsnNode mGet && "getValue".equals(mGet.name)
                            && n2 instanceof TypeInsnNode tCast && tCast.getOpcode() == Opcodes.CHECKCAST
                            && n3 instanceof MethodInsnNode mInt && "intValue".equals(mInt.name))) {
                        throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected StandingSignBlock.ROTATION sequence");
                    }
                    MethodInsnNode call = new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getSignRotation",
                            "(Lnet/minecraft/world/level/block/state/BlockState;)I", false);
                    mSign.instructions.insertBefore(fi, call);
                    mSign.instructions.remove(fi);
                    mSign.instructions.remove(n1);
                    mSign.instructions.remove(n2);
                    mSign.instructions.remove(n3);
                    LabelNode lValid = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new InsnNode(Opcodes.DUP));
                    g.add(new JumpInsnNode(Opcodes.IFGE, lValid));
                    g.add(new InsnNode(Opcodes.POP));
                    g.add(new InsnNode(Opcodes.ICONST_1));
                    g.add(new InsnNode(Opcodes.IRETURN));
                    g.add(lValid);
                    g.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                        "net/minecraft/core/BlockPos",
                        "net/minecraft/world/level/block/state/BlockState",
                        Opcodes.INTEGER,
                        "net/minecraft/world/level/block/entity/SignText",
                        "net/minecraft/world/phys/Vec3"
                    }, 1, new Object[]{Opcodes.INTEGER}));
                    mSign.instructions.insert(call, g);
                    found = true;
                    break;
                }
            }
            if (!found) throw new IllegalStateException("PRECONDITION_MISMATCH: StandingSignBlock.ROTATION not found");
        }

        // Patch shouldDrawFaceCheck: guard null state inside loop via oalgo$isLeafOrFull(state, dir)
        if (!chkDone) {
            // Replace the loop body's `state.getBlock() instanceof LeavesCulling || state.canOcclude() && ...`
            // Find `aload 11; invokevirtual getBlock` (second getBlock in method)
            int getBlockCount = 0;
            AbstractInsnNode loopStart = null;
            for (AbstractInsnNode n = mCheck.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "getBlock".equals(mi.name) && "net/minecraft/world/level/block/state/BlockState".equals(mi.owner)) {
                    getBlockCount++;
                    if (getBlockCount == 2) {
                        loopStart = prevReal(mi); // ALOAD stateVar
                        break;
                    }
                }
            }
            if (loopStart == null || !(loopStart instanceof VarInsnNode vState && vState.getOpcode() == Opcodes.ALOAD)) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: loop getBlock in shouldDrawFaceCheck not found");
            }
            int stateSlot = vState.var;
            // Find ISTORE 5 (isSurrounded &= ...) right after Shapes.block() IF_ACMPNE
            AbstractInsnNode cur = loopStart;
            AbstractInsnNode endStore = null;
            while (cur != null) {
                if (cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 5) {
                    endStore = cur;
                    break;
                }
                cur = cur.getNext();
            }
            if (endStore == null) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: ISTORE 5 in shouldDrawFaceCheck not found");
            }
            // Replace [loopStart .. prev(endStore)] with: iload 5; aload stateSlot; aload 9; invokestatic oalgo$isLeafOrFull; iand
            // Note: before loopStart there's `iload 5`! Check:
            AbstractInsnNode before = prevReal(loopStart);
            if (!(before instanceof VarInsnNode vLoad5 && vLoad5.getOpcode() == Opcodes.ILOAD && vLoad5.var == 5)) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: expected ILOAD 5 before loopStart");
            }
            // Remove everything strictly between before and endStore
            // Also find dir slot (the ALOAD before invokevirtual getOpposite inside [before..endStore])
            int dirSlot = -1;
            for (AbstractInsnNode c = loopStart; c != endStore; c = c.getNext()) {
                if (c instanceof MethodInsnNode mi && "getOpposite".equals(mi.name)) {
                    AbstractInsnNode p = prevReal(mi);
                    if (p instanceof VarInsnNode vd && vd.getOpcode() == Opcodes.ALOAD) {
                        dirSlot = vd.var;
                        break;
                    }
                }
            }
            if (dirSlot < 0) throw new IllegalStateException("PRECONDITION_MISMATCH: dirSlot not found in shouldDrawFaceCheck");
            List<AbstractInsnNode> toRem = new ArrayList<>();
            for (AbstractInsnNode c = before.getNext(); c != endStore; c = c.getNext()) {
                toRem.add(c);
            }
            for (AbstractInsnNode c : toRem) mCheck.instructions.remove(c);
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, stateSlot));
            rep.add(new VarInsnNode(Opcodes.ALOAD, dirSlot));
            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isLeafOrFull",
                    "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/Direction;)Z", false));
            rep.add(new InsnNode(Opcodes.IAND));
            mCheck.instructions.insert(before, rep);
        }

        return writeAndVerify(cn);
    }

    private static byte[] patchMoreCullingBlockNfMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "moreculling$customShouldDrawSide",
                "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/Direction;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        AbstractInsnNode first = m.instructions.getFirst();
        while (first != null && first.getOpcode() < 0) first = first.getNext();
        if (first instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 2) {
            AbstractInsnNode nxt = nextReal(v);
            if (nxt instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                already++;
                return data;
            }
        }
        pending++;
        if (checkOnly) return data;
        LabelNode lNull = new LabelNode();
        LabelNode lOk = new LabelNode();
        Object[] locals = new Object[]{
            "net/minecraft/world/level/BlockGetter",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/core/Direction",
            "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"
        };
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        g.add(new VarInsnNode(Opcodes.ALOAD, 3));
        g.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        g.add(lNull);
        g.add(new FrameNode(Opcodes.F_NEW, 6, locals, 0, new Object[0]));
        g.add(new VarInsnNode(Opcodes.ALOAD, 5));
        g.add(new InsnNode(Opcodes.ICONST_1));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable", "setReturnValue", "(Ljava/lang/Object;)V", false));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lOk);
        g.add(new FrameNode(Opcodes.F_NEW, 6, locals, 0, new Object[0]));
        m.instructions.insert(g);
        return writeAndVerify(cn);
    }

    // ==================== PERFUTILS ====================
    private static byte[] patchVarIntMixin(byte[] data, boolean checkOnly, int maxVal, String msg) {
        ClassNode cn = read(data);
        MethodNode mSize = findMethod(cn, "packetfixer$getByteSize$newSize", "(I)I");
        MethodNode mRead = findMethod(cn, "packetfixer$read$newSize", "(I)I");
        MethodNode mMsg = findMethod(cn, "packetfixer$read$newSize", "(Ljava/lang/String;)Ljava/lang/String;");
        boolean sOk = isConstReturn(mSize, maxVal);
        boolean rOk = isConstReturn(mRead, maxVal);
        boolean mOk = isLdcReturn(mMsg, msg);
        if (sOk && rOk && mOk) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        replaceWithIntConst(mSize, maxVal);
        replaceWithIntConst(mRead, maxVal);
        mMsg.instructions.clear();
        mMsg.tryCatchBlocks.clear();
        mMsg.localVariables = null;
        mMsg.instructions.add(new LdcInsnNode(msg));
        mMsg.instructions.add(new InsnNode(Opcodes.ARETURN));
        return writeAndVerify(cn);
    }

    private static boolean isConstReturn(MethodNode m, int val) {
        AbstractInsnNode n1 = m.instructions.getFirst();
        while (n1 != null && n1.getOpcode() < 0) n1 = n1.getNext();
        if (n1 == null) return false;
        AbstractInsnNode n2 = nextReal(n1);
        if (n2 == null || n2.getOpcode() != Opcodes.IRETURN) return false;
        if (val == 5) return n1.getOpcode() == Opcodes.ICONST_5;
        return n1 instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == val;
    }

    private static boolean isLdcReturn(MethodNode m, String s) {
        AbstractInsnNode n1 = m.instructions.getFirst();
        while (n1 != null && n1.getOpcode() < 0) n1 = n1.getNext();
        if (!(n1 instanceof LdcInsnNode l && s.equals(l.cst))) return false;
        AbstractInsnNode n2 = nextReal(n1);
        return n2 != null && n2.getOpcode() == Opcodes.ARETURN;
    }

    private static void replaceWithIntConst(MethodNode m, int val) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        if (val == 5) m.instructions.add(new InsnNode(Opcodes.ICONST_5));
        else m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, val));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
    }

    private static byte[] patchPacketFixerConfig(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        boolean hLoad = hasMethod(cn, "oalgo$loadClose", "(Ljava/util/Properties;Ljava/io/InputStream;)V");
        boolean hSave = hasMethod(cn, "oalgo$storeClose", "(Ljava/util/Properties;Ljava/io/OutputStream;Ljava/lang/String;)V");
        MethodNode mRun = findMethod(cn, "runProperties", "()V");
        MethodNode mSave = findMethod(cn, "save", "(Ljava/util/Properties;Ljava/io/File;)V");
        if (hLoad && hSave && hasCall(mRun, cn.name, "oalgo$loadClose") && hasCall(mSave, cn.name, "oalgo$storeClose")) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        if (!hLoad) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$loadClose",
                    "(Ljava/util/Properties;Ljava/io/InputStream;)V", null, new String[]{"java/io/IOException"});
            LabelNode t0 = new LabelNode(), t1 = new LabelNode(), t2 = new LabelNode();
            h.tryCatchBlocks.add(new TryCatchBlockNode(t0, t1, t2, null));
            h.instructions.add(t0);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Properties", "load", "(Ljava/io/InputStream;)V", false));
            h.instructions.add(t1);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            h.instructions.add(t2);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/Properties", "java/io/InputStream"}, 1, new Object[]{"java/lang/Throwable"}));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new InsnNode(Opcodes.ATHROW));
            cn.methods.add(h);
        }
        if (!hSave) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$storeClose",
                    "(Ljava/util/Properties;Ljava/io/OutputStream;Ljava/lang/String;)V", null, new String[]{"java/io/IOException"});
            LabelNode t0 = new LabelNode(), t1 = new LabelNode(), t2 = new LabelNode();
            h.tryCatchBlocks.add(new TryCatchBlockNode(t0, t1, t2, null));
            h.instructions.add(t0);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Properties", "store", "(Ljava/io/OutputStream;Ljava/lang/String;)V", false));
            h.instructions.add(t1);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/OutputStream", "close", "()V", false));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            h.instructions.add(t2);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/Properties", "java/io/OutputStream", "java/lang/String"}, 1, new Object[]{"java/lang/Throwable"}));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/OutputStream", "close", "()V", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new InsnNode(Opcodes.ATHROW));
            cn.methods.add(h);
        }
        replaceInvoke(mRun, Opcodes.INVOKEVIRTUAL, "java/util/Properties", "load", "(Ljava/io/InputStream;)V",
                Opcodes.INVOKESTATIC, cn.name, "oalgo$loadClose", "(Ljava/util/Properties;Ljava/io/InputStream;)V");
        replaceInvoke(mSave, Opcodes.INVOKEVIRTUAL, "java/util/Properties", "store", "(Ljava/io/OutputStream;Ljava/lang/String;)V",
                Opcodes.INVOKESTATIC, cn.name, "oalgo$storeClose", "(Ljava/util/Properties;Ljava/io/OutputStream;Ljava/lang/String;)V");
        return writeAndVerify(cn);
    }

    private static boolean replaceInvoke(MethodNode m, int oldOp, String oldO, String oldN, String oldD,
                                         int newOp, String newO, String newN, String newD) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == oldOp
                    && oldO.equals(mi.owner) && oldN.equals(mi.name) && oldD.equals(mi.desc)) {
                m.instructions.set(mi, new MethodInsnNode(newOp, newO, newN, newD, false));
                return true;
            }
        }
        return false;
    }

    private static byte[] patchZstdCompression(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "isAvailable", "()Z");
        if (hasCall(m, "de/melanx/simplebackups/ToolsLoader", "isClassAvailable")) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        LabelNode lFalse = new LabelNode();
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "de/melanx/simplebackups/ToolsLoader", "isZstdAvailable", "()Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        m.instructions.add(new LdcInsnNode("org.apache.commons.compress.archivers.tar.TarArchiveOutputStream"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "de/melanx/simplebackups/ToolsLoader", "isClassAvailable", "(Ljava/lang/String;)Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.add(lFalse);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 0, new Object[0]));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        return writeAndVerify(cn);
    }

    private static byte[] patchZstdMerger(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "mergeFiles", "(Ljava/util/function/Function;)V");
        if (hasCall(m, "de/melanx/simplebackups/compression/ZstdCompression", "isAvailable")) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        LabelNode lOk = new LabelNode();
        InsnList g = new InsnList();
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "de/melanx/simplebackups/compression/ZstdCompression", "isAvailable", "()Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        g.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
        g.add(new InsnNode(Opcodes.DUP));
        g.add(new LdcInsnNode("ZSTD merging requires zstd-jni and Apache Commons Compress"));
        g.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
        g.add(new InsnNode(Opcodes.ATHROW));
        g.add(lOk);
        g.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/util/function/Function"}, 0, new Object[0]));
        m.instructions.insert(g);
        return writeAndVerify(cn);
    }

    private static MethodNode buildCloseStreamHelper(String name, boolean sortedReverse) {
        // private static void name(Stream stream, Consumer action)
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name,
                "(Ljava/util/stream/Stream;Ljava/util/function/Consumer;)V", null, null);
        LabelNode t0 = new LabelNode(), t1 = new LabelNode(), t2 = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(t0, t1, t2, null));
        h.instructions.add(t0);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        if (sortedReverse) {
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Comparator", "reverseOrder", "()Ljava/util/Comparator;", true));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "sorted", "(Ljava/util/Comparator;)Ljava/util/stream/Stream;", true));
        }
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "forEach", "(Ljava/util/function/Consumer;)V", true));
        h.instructions.add(t1);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.instructions.add(t2);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/stream/Stream", "java/util/function/Consumer"}, 1, new Object[]{"java/lang/Throwable"}));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.ATHROW));
        return h;
    }

    private static boolean patchWalkClose(ClassNode cn, MethodNode m, boolean sortedReverse) {
        String hName = sortedReverse ? "oalgo$forEachRevClose" : "oalgo$forEachClose";
        if (hasCall(m, cn.name, hName)) return false;
        // Find Stream.forEach (optionally preceded by Stream.sorted(reverseOrder))
        AbstractInsnNode walkCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "forEach".equals(mi.name)) {
                walkCall = mi;
                break;
            }
        }
        if (walkCall == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing Stream.forEach in " + cn.name + "." + m.name);
        if (sortedReverse) {
            AbstractInsnNode p1 = prevReal(walkCall); // invokedynamic accept
            AbstractInsnNode p2 = prevReal(p1); // Stream.sorted
            AbstractInsnNode p3 = prevReal(p2); // Comparator.reverseOrder
            if (!(p2 instanceof MethodInsnNode ms && "sorted".equals(ms.name)
                    && p3 instanceof MethodInsnNode mr && "reverseOrder".equals(mr.name))) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: expected sorted(reverseOrder) in " + cn.name + "." + m.name);
            }
            m.instructions.remove(p3);
            m.instructions.remove(p2);
        }
        m.instructions.set(walkCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName,
                "(Ljava/util/stream/Stream;Ljava/util/function/Consumer;)V", false));
        if (!hasMethod(cn, hName, "(Ljava/util/stream/Stream;Ljava/util/function/Consumer;)V")) {
            cn.methods.add(buildCloseStreamHelper(hName, sortedReverse));
        }
        return true;
    }

    private static byte[] patchCompressionBase(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode mMake = findMethod(cn, "makeBackup", null);
        MethodNode mDel = findMethod(cn, "deleteTempDir", "(Ljava/nio/file/Path;)V");
        // Check rethrow in makeBackup (and ensure no dead instructions remain between athrow and finallyHandler)
        boolean hasRethrow = false;
        boolean hasDeadAfterThrow = false;
        AbstractInsnNode errorCall = null;
        AbstractInsnNode existingAthrow = null;
        for (AbstractInsnNode n = mMake.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && "Failed to create backup".equals(l.cst)) {
                AbstractInsnNode nxt = nextReal(n); // ALOAD 14
                AbstractInsnNode nxt2 = nextReal(nxt); // LOGGER.error
                errorCall = nxt2;
                AbstractInsnNode afterErr = nextReal(nxt2);
                if (afterErr instanceof VarInsnNode && afterErr.getOpcode() == Opcodes.ALOAD
                        && nextReal(afterErr) instanceof InsnNode ai && ai.getOpcode() == Opcodes.ATHROW) {
                    hasRethrow = true;
                    existingAthrow = ai;
                }
                break;
            }
        }
        if (errorCall == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing Failed to create backup log in CompressionBase");
        AbstractInsnNode finallyHandler = null;
        int idxErr = mMake.instructions.indexOf(errorCall);
        for (TryCatchBlockNode tcb : mMake.tryCatchBlocks) {
            if (tcb.type == null) {
                int s = mMake.instructions.indexOf(tcb.start);
                int e = mMake.instructions.indexOf(tcb.end);
                if (s <= idxErr && idxErr < e) {
                    finallyHandler = tcb.handler;
                    break;
                }
            }
        }
        if (hasRethrow && finallyHandler != null) {
            for (AbstractInsnNode d = existingAthrow.getNext(); d != null && d != finallyHandler; d = d.getNext()) {
                if (!(d instanceof LabelNode) && !(d instanceof LineNumberNode)) {
                    hasDeadAfterThrow = true;
                    break;
                }
            }
        }
        boolean rethrowDone = hasRethrow && !hasDeadAfterThrow;
        boolean walkDone = hasCall(mDel, cn.name, "oalgo$forEachRevClose");
        if (rethrowDone && walkDone) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        if (!hasRethrow) {
            AbstractInsnNode exLoad = prevReal(errorCall);
            if (!(exLoad instanceof VarInsnNode vEx && vEx.getOpcode() == Opcodes.ALOAD)) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: expected ALOAD exception before LOGGER.error");
            }
            InsnList thr = new InsnList();
            thr.add(new VarInsnNode(Opcodes.ALOAD, vEx.var));
            thr.add(new InsnNode(Opcodes.ATHROW));
            if (finallyHandler != null) {
                mMake.instructions.insert(errorCall, thr);
                existingAthrow = nextReal(nextReal(errorCall));
                hasDeadAfterThrow = true;
            } else {
                // Insert deleteTempDir cleanup before rethrow by reusing tempDir != null check directly before ATHROW:
                AbstractInsnNode tempLoad = nextReal(errorCall); // ALOAD 13 (tempDir)
                AbstractInsnNode ifNull = nextReal(tempLoad);
                AbstractInsnNode selfLoad = nextReal(ifNull);
                AbstractInsnNode tempLoad2 = nextReal(selfLoad);
                AbstractInsnNode delCall = nextReal(tempLoad2);
                if (tempLoad instanceof VarInsnNode vt && ifNull instanceof JumpInsnNode ij
                        && selfLoad instanceof VarInsnNode vs && delCall instanceof MethodInsnNode dm
                        && "deleteTempDir".equals(dm.name)) {
                    AbstractInsnNode afterDel = nextReal(delCall);
                    if (afterDel instanceof JumpInsnNode g && g.getOpcode() == Opcodes.GOTO) {
                        LabelNode lRethrow = new LabelNode();
                        ij.label = lRethrow;
                        InsnList r = new InsnList();
                        r.add(lRethrow);
                        AbstractInsnNode oldTarget = g.label;
                        while (oldTarget != null && !(oldTarget instanceof FrameNode)) oldTarget = oldTarget.getNext();
                        if (oldTarget instanceof FrameNode fn) {
                            r.add(new FrameNode(Opcodes.F_NEW, fn.local.size(), fn.local.toArray(), 0, new Object[0]));
                        }
                        r.add(new VarInsnNode(Opcodes.ALOAD, vEx.var));
                        r.add(new InsnNode(Opcodes.ATHROW));
                        mMake.instructions.insert(g, r);
                        mMake.instructions.remove(g);
                    } else {
                        throw new IllegalStateException("PRECONDITION_MISMATCH: expected GOTO after deleteTempDir");
                    }
                } else {
                    mMake.instructions.insert(errorCall, thr);
                }
            }
        }
        if (hasDeadAfterThrow && finallyHandler != null && existingAthrow != null) {
            // Remove dead unreachable instructions between athrow and finallyHandler while preserving
            // LabelNodes so ExceptionTable/LocalVariableTable end boundaries remain valid.
            List<AbstractInsnNode> dead = new ArrayList<>();
            for (AbstractInsnNode d = existingAthrow.getNext(); d != null && d != finallyHandler; d = d.getNext()) {
                if (!(d instanceof LabelNode)) {
                    dead.add(d);
                }
            }
            for (AbstractInsnNode d : dead) mMake.instructions.remove(d);
        }
        if (!walkDone) {
            patchWalkClose(cn, mDel, true);
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchBackupThread(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "run", "()V");
        List<MethodInsnNode> logCalls = new ArrayList<>();
        List<MethodInsnNode> sizeCalls = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner)) {
                if ("addBackupLog".equals(mi.name)) logCalls.add(mi);
                else if ("saveStorageSize".equals(mi.name)) sizeCalls.add(mi);
            }
        }
        if (logCalls.size() == 1 && sizeCalls.size() == 1) {
            already++;
            return data;
        }
        if (logCalls.size() != 2 || sizeCalls.size() != 2) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected 2x addBackupLog & saveStorageSize in BackupThread.run, got "
                    + logCalls.size() + "/" + sizeCalls.size());
        }
        pending++;
        if (checkOnly) return data;
        MethodInsnNode dupLog = logCalls.get(1);
        MethodInsnNode dupSize = sizeCalls.get(1);
        // Remove ALOAD 0; ALOAD 1; ALOAD 2; ALOAD 3; INVOKEVIRTUAL addBackupLog; ALOAD 0; INVOKEVIRTUAL saveStorageSize
        AbstractInsnNode a3 = prevReal(dupLog);
        AbstractInsnNode a2 = prevReal(a3);
        AbstractInsnNode a1 = prevReal(a2);
        AbstractInsnNode a0 = prevReal(a1);
        AbstractInsnNode s0 = prevReal(dupSize);
        m.instructions.remove(a0);
        m.instructions.remove(a1);
        m.instructions.remove(a2);
        m.instructions.remove(a3);
        m.instructions.remove(dupLog);
        m.instructions.remove(s0);
        m.instructions.remove(dupSize);
        return writeAndVerify(cn);
    }

    private static byte[] patchBackupChain(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode mDel = findMethod(cn, "deleteFiles", "()V");
        MethodNode mRead = findMethod(cn, "readMetadata", "(Ljava/nio/file/Path;)Lde/melanx/simplebackups/BackupChain;");
        boolean walkDone = hasCall(mDel, cn.name, "oalgo$forEachRevClose");
        boolean readerDone = hasCall(mRead, cn.name, "oalgo$fromJsonClose");
        if (walkDone && readerDone) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        if (!walkDone) {
            patchWalkClose(cn, mDel, true);
        }
        if (!readerDone) {
            if (!hasMethod(cn, "oalgo$fromJsonClose", "(Lcom/google/gson/Gson;Ljava/io/Reader;Ljava/lang/Class;)Ljava/lang/Object;")) {
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$fromJsonClose",
                        "(Lcom/google/gson/Gson;Ljava/io/Reader;Ljava/lang/Class;)Ljava/lang/Object;", null, new String[]{"java/io/IOException"});
                LabelNode t0 = new LabelNode(), t1 = new LabelNode(), t2 = new LabelNode();
                h.tryCatchBlocks.add(new TryCatchBlockNode(t0, t1, t2, null));
                h.instructions.add(t0);
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/google/gson/Gson", "fromJson", "(Ljava/io/Reader;Ljava/lang/Class;)Ljava/lang/Object;", false));
                h.instructions.add(t1);
                h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/Reader", "close", "()V", false));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                h.instructions.add(new InsnNode(Opcodes.ARETURN));
                h.instructions.add(t2);
                h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"com/google/gson/Gson", "java/io/Reader", "java/lang/Class"}, 1, new Object[]{"java/lang/Throwable"}));
                h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/Reader", "close", "()V", false));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                h.instructions.add(new InsnNode(Opcodes.ATHROW));
                cn.methods.add(h);
            }
            if (!replaceInvoke(mRead, Opcodes.INVOKEVIRTUAL, "com/google/gson/Gson", "fromJson", "(Ljava/io/Reader;Ljava/lang/Class;)Ljava/lang/Object;",
                    Opcodes.INVOKESTATIC, cn.name, "oalgo$fromJsonClose", "(Lcom/google/gson/Gson;Ljava/io/Reader;Ljava/lang/Class;)Ljava/lang/Object;")) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: missing Gson.fromJson in BackupChain.readMetadata");
            }
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchBackupChainManager(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode mReload = findMethod(cn, "reloadAllChains", "()V");
        if (hasCall(mReload, cn.name, "oalgo$forEachClose")) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        // Find Stream.filter(...) followed by Stream.forEach(...)
        AbstractInsnNode walkCall = null;
        for (AbstractInsnNode n = mReload.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "forEach".equals(mi.name)) {
                walkCall = mi;
                break;
            }
        }
        if (walkCall == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing Stream.forEach in reloadAllChains");
        // Wrap the raw Files.walk(...) result in a helper instead:
        // Replace `invokestatic Files.walk -> filter -> forEach` using a local var is awkward if filter wraps it;
        // cleanest: insert `dup; astore streamSlot` right after Files.walk, then call oalgo$closeQuietly(streamSlot)?
        // Better: move Stream.filter inside oalgo$forEachFilterClose(Stream, Predicate, Consumer).
        AbstractInsnNode pConsumer = prevReal(walkCall);
        AbstractInsnNode pCaptured = prevReal(pConsumer); // aload 1 (chains)
        AbstractInsnNode pFilter = prevReal(pCaptured);
        if (!(pFilter instanceof MethodInsnNode mf && "filter".equals(mf.name))) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected Stream.filter in reloadAllChains");
        }
        mReload.instructions.remove(pFilter);
        mReload.instructions.set(walkCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$forEachClose",
                "(Ljava/util/stream/Stream;Ljava/util/function/Predicate;Ljava/util/function/Consumer;)V", false));
        if (!hasMethod(cn, "oalgo$forEachClose", "(Ljava/util/stream/Stream;Ljava/util/function/Predicate;Ljava/util/function/Consumer;)V")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$forEachClose",
                    "(Ljava/util/stream/Stream;Ljava/util/function/Predicate;Ljava/util/function/Consumer;)V", null, null);
            LabelNode t0 = new LabelNode(), t1 = new LabelNode(), t2 = new LabelNode();
            h.tryCatchBlocks.add(new TryCatchBlockNode(t0, t1, t2, null));
            h.instructions.add(t0);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "filter", "(Ljava/util/function/Predicate;)Ljava/util/stream/Stream;", true));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "forEach", "(Ljava/util/function/Consumer;)V", true));
            h.instructions.add(t1);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            h.instructions.add(t2);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/stream/Stream", "java/util/function/Predicate", "java/util/function/Consumer"}, 1, new Object[]{"java/lang/Throwable"}));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new InsnNode(Opcodes.ATHROW));
            cn.methods.add(h);
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchXPTomeItem(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode mUse = findMethod(cn, "use", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;");
        MethodNode mAdd = findMethod(cn, "addXP", "(Lnet/minecraft/world/item/ItemStack;I)I");

        // 1. In use(): find `removeXP(...) -> istore removed; iload removed; iload <cmp>; if_icmpge`
        VarInsnNode cmpVar = null;
        int xpToRetrieveSlot = -1;
        for (AbstractInsnNode n = mUse.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "removeXP".equals(mi.name) && cn.name.equals(mi.owner)) {
                AbstractInsnNode pArg = prevReal(mi); // iload xpToRetrieve
                if (!(pArg instanceof VarInsnNode vp && vp.getOpcode() == Opcodes.ILOAD)) {
                    throw new IllegalStateException("PRECONDITION_MISMATCH: expected ILOAD before removeXP");
                }
                xpToRetrieveSlot = vp.var;
                AbstractInsnNode sRem = nextReal(mi); // istore actuallyRemoved
                AbstractInsnNode lRem = nextReal(sRem); // iload actuallyRemoved
                AbstractInsnNode lCmp = nextReal(lRem); // iload xpForPlayer (bug) or xpToRetrieve (fixed)
                AbstractInsnNode jmp = nextReal(lCmp); // if_icmpge
                if (lCmp instanceof VarInsnNode vc && vc.getOpcode() == Opcodes.ILOAD && jmp instanceof JumpInsnNode && jmp.getOpcode() == Opcodes.IF_ICMPGE) {
                    cmpVar = vc;
                    break;
                }
            }
        }
        if (cmpVar == null) throw new IllegalStateException("PRECONDITION_MISMATCH: removeXP compare not found in XPTomeItem.use");
        boolean useDone = (cmpVar.var == xpToRetrieveSlot);

        // 2. In addXP(): `iload 2 (stored); iload 1 (amount); iadd; iload 3 (max); if_icmpgt` -> `iload 1; iload 3; iload 2; isub; if_icmpgt`
        boolean addDone = false;
        AbstractInsnNode addPatternStart = null;
        for (AbstractInsnNode n = mAdd.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPGT) {
                AbstractInsnNode p1 = prevReal(j);
                AbstractInsnNode p2 = prevReal(p1);
                AbstractInsnNode p3 = prevReal(p2);
                AbstractInsnNode p4 = prevReal(p3);
                if (p1 instanceof InsnNode ai && ai.getOpcode() == Opcodes.ISUB
                        && p2 instanceof VarInsnNode v2 && v2.var == 2
                        && p3 instanceof VarInsnNode v3 && v3.var == 3
                        && p4 instanceof VarInsnNode v1 && v1.var == 1) {
                    addDone = true;
                    break;
                }
                if (p1 instanceof VarInsnNode v3 && v3.var == 3
                        && p2 instanceof InsnNode ai && ai.getOpcode() == Opcodes.IADD
                        && p3 instanceof VarInsnNode v1 && v1.var == 1
                        && p4 instanceof VarInsnNode v2 && v2.var == 2) {
                    addPatternStart = p4;
                    break;
                }
            }
        }
        if (!addDone && addPatternStart == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: overflow check not found in XPTomeItem.addXP");
        }
        if (useDone && addDone) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        if (!useDone) cmpVar.var = xpToRetrieveSlot;
        if (!addDone) {
            AbstractInsnNode p3 = nextReal(addPatternStart);
            AbstractInsnNode p2 = nextReal(p3);
            AbstractInsnNode p1 = nextReal(p2);
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ILOAD, 1));
            rep.add(new VarInsnNode(Opcodes.ILOAD, 3));
            rep.add(new VarInsnNode(Opcodes.ILOAD, 2));
            rep.add(new InsnNode(Opcodes.ISUB));
            mAdd.instructions.insertBefore(addPatternStart, rep);
            mAdd.instructions.remove(addPatternStart);
            mAdd.instructions.remove(p3);
            mAdd.instructions.remove(p2);
            mAdd.instructions.remove(p1);
        }
        return writeAndVerify(cn);
    }

    // ==================== CRASHASSISTANT (OUTER) ====================
    private static byte[] patchJarInJarHelper(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode mLam = null;
        for (MethodNode m : cn.methods) {
            if (m.name.startsWith("lambda$killAndDeleteOldApps$") && "(Ljava/nio/file/Path;Ljava/nio/file/Path;)V".equals(m.desc)) {
                mLam = m;
                break;
            }
        }
        if (mLam == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing lambda$killAndDeleteOldApps$*");
        MethodNode mUnzip = findMethod(cn, "unzipFromJar", "(Ljava/lang/String;Ljava/nio/file/Path;)V");

        // 1. Check trim before Long.parseLong(content)
        boolean trimDone = true;
        MethodInsnNode parseLongNoTrim = null;
        for (AbstractInsnNode n = mLam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Long".equals(mi.owner) && "parseLong".equals(mi.name) && "(Ljava/lang/String;)J".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                    // Check if not preceded by trim()
                    if (!(prevReal(mi) instanceof MethodInsnNode mp && "trim".equals(mp.name))) {
                        trimDone = false;
                        parseLongNoTrim = mi;
                        break;
                    }
                }
            }
        }

        // 2. Check Timer(true)
        boolean timerDone = true;
        MethodInsnNode timerInit = null;
        for (AbstractInsnNode n = mLam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Timer".equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)) {
                timerDone = false;
                timerInit = mi;
                break;
            }
        }

        // 3. Check oalgo$isOwnerAlive call count in lambda (1 from v24, 2 after guarding else-if branch)
        int aliveCalls = 0;
        for (AbstractInsnNode n = mLam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner) && "oalgo$isOwnerAlive".equals(mi.name)) {
                aliveCalls++;
            }
        }
        if (aliveCalls == 0) throw new IllegalStateException("PRECONDITION_MISMATCH: expected v24 oalgo$isOwnerAlive guard in JarInJarHelper");
        boolean elseGuardDone = (aliveCalls >= 2);

        // 4. Check unzipFromJar closes jarStream via oalgo$copyAndClose
        boolean unzipDone = hasCall(mUnzip, cn.name, "oalgo$copyAndClose");

        if (trimDone && timerDone && elseGuardDone && unzipDone) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;

        if (!trimDone && parseLongNoTrim != null) {
            mLam.instructions.insertBefore(parseLongNoTrim,
                    new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "trim", "()Ljava/lang/String;", false));
        }

        if (!timerDone && timerInit != null) {
            mLam.instructions.insertBefore(timerInit, new InsnNode(Opcodes.ICONST_1));
            timerInit.desc = "(Z)V";
        }

        if (!elseGuardDone) {
            // Find the 2nd `Files.exists(outputDirectory.resolve(processInfo + "_app.jar"))` -> `IFEQ` -> `Files.deleteIfExists(path)`
            MethodInsnNode targetDel = null;
            for (AbstractInsnNode n = mLam.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/nio/file/Files".equals(mi.owner) && "deleteIfExists".equals(mi.name)) {
                    AbstractInsnNode prev = prevReal(mi);
                    if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                        targetDel = mi; // loop keeps last one = else-if branch!
                    }
                }
            }
            if (targetDel == null) throw new IllegalStateException("PRECONDITION_MISMATCH: else-if Files.deleteIfExists(path) not found");
            // Find local var slot holding processInfo (String) in the else-if branch:
            // It's passed to `outputDirectory.resolve(new StringBuilder().append(processInfo).append("_app.jar"))` right before targetDel.
            int procInfoSlot = -1;
            for (AbstractInsnNode c = prevReal(targetDel); c != null; c = prevReal(c)) {
                if (c instanceof LdcInsnNode l && "_app.jar".equals(l.cst)) {
                    AbstractInsnNode pAppend = prevReal(l); // append(processInfo)
                    AbstractInsnNode pLoad = prevReal(pAppend);
                    if (pLoad instanceof VarInsnNode vp && vp.getOpcode() == Opcodes.ALOAD) {
                        procInfoSlot = vp.var;
                        break;
                    }
                }
            }
            if (procInfoSlot < 0) throw new IllegalStateException("PRECONDITION_MISMATCH: else-if processInfo slot not found");
            AbstractInsnNode insertBefore = prevReal(targetDel); // ALOAD 1
            // Find the try-start right before ALOAD 1 if inside try block; insert guard right BEFORE ALOAD 1 with matching F_NEW frame (only 4 locals: Path, Path, String, String).
            LabelNode lDel = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, procInfoSlot));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isOwnerAlive", "(Ljava/lang/String;)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFEQ, lDel));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(lDel);
            g.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                "java/nio/file/Path",
                "java/nio/file/Path",
                "java/lang/String",
                "java/lang/String"
            }, 0, new Object[0]));
            mLam.instructions.insertBefore(insertBefore, g);
        }

        if (!unzipDone) {
            if (!hasMethod(cn, "oalgo$copyAndClose", "(Ljava/io/InputStream;Ljava/nio/file/Path;)V")) {
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$copyAndClose",
                        "(Ljava/io/InputStream;Ljava/nio/file/Path;)V", null, new String[]{"java/io/IOException"});
                LabelNode t0 = new LabelNode(), t1 = new LabelNode(), t2 = new LabelNode();
                h.tryCatchBlocks.add(new TryCatchBlockNode(t0, t1, t2, null));
                h.instructions.add(t0);
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/nio/file/CopyOption"));
                h.instructions.add(new InsnNode(Opcodes.DUP));
                h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/nio/file/StandardCopyOption", "REPLACE_EXISTING", "Ljava/nio/file/StandardCopyOption;"));
                h.instructions.add(new InsnNode(Opcodes.AASTORE));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "copy", "(Ljava/io/InputStream;Ljava/nio/file/Path;[Ljava/nio/file/CopyOption;)J", false));
                h.instructions.add(new InsnNode(Opcodes.POP2));
                h.instructions.add(t1);
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
                h.instructions.add(new InsnNode(Opcodes.RETURN));
                h.instructions.add(t2);
                h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/io/InputStream", "java/nio/file/Path"}, 1, new Object[]{"java/lang/Throwable"}));
                h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                h.instructions.add(new InsnNode(Opcodes.ATHROW));
                cn.methods.add(h);
            }
            // Replace everything inside unzipFromJar after `if (jarStream == null) throw ...` with oalgo$copyAndClose(jarStream, extractedPath)
            // Actually simplest: rewrite entire unzipFromJar cleanly!
            mUnzip.instructions.clear();
            mUnzip.tryCatchBlocks.clear();
            mUnzip.localVariables = null;
            LabelNode lStarted = new LabelNode(), lTryStart = new LabelNode(), lNonNull = new LabelNode(), lTryEnd = new LabelNode(), lCatch = new LabelNode(), lRet = new LabelNode();
            mUnzip.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Exception"));
            mUnzip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mUnzip.instructions.add(new LdcInsnNode("/"));
            mUnzip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
            mUnzip.instructions.add(new JumpInsnNode(Opcodes.IFNE, lStarted));
            mUnzip.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
            mUnzip.instructions.add(new InsnNode(Opcodes.DUP));
            mUnzip.instructions.add(new LdcInsnNode("/"));
            mUnzip.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
            mUnzip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mUnzip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            mUnzip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            mUnzip.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
            mUnzip.instructions.add(lStarted);
            mUnzip.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", "java/nio/file/Path"}, 0, new Object[0]));
            mUnzip.instructions.add(lTryStart);
            mUnzip.instructions.add(new LdcInsnNode(Type.getObjectType(cn.name)));
            mUnzip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mUnzip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getResourceAsStream", "(Ljava/lang/String;)Ljava/io/InputStream;", false));
            mUnzip.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            mUnzip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mUnzip.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            mUnzip.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/io/FileNotFoundException"));
            mUnzip.instructions.add(new InsnNode(Opcodes.DUP));
            mUnzip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mUnzip.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/io/FileNotFoundException", "<init>", "(Ljava/lang/String;)V", false));
            mUnzip.instructions.add(new InsnNode(Opcodes.ATHROW));
            mUnzip.instructions.add(lNonNull);
            mUnzip.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/lang/String", "java/nio/file/Path", "java/io/InputStream"}, 0, new Object[0]));
            mUnzip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mUnzip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mUnzip.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$copyAndClose", "(Ljava/io/InputStream;Ljava/nio/file/Path;)V", false));
            mUnzip.instructions.add(lTryEnd);
            mUnzip.instructions.add(new JumpInsnNode(Opcodes.GOTO, lRet));
            mUnzip.instructions.add(lCatch);
            mUnzip.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", "java/nio/file/Path"}, 1, new Object[]{"java/lang/Exception"}));
            mUnzip.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            mUnzip.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
            mUnzip.instructions.add(new LdcInsnNode("Failed to unzip file from jar {}"));
            mUnzip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mUnzip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mUnzip.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "error", "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true));
            mUnzip.instructions.add(lRet);
            mUnzip.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", "java/nio/file/Path"}, 0, new Object[0]));
            mUnzip.instructions.add(new InsnNode(Opcodes.RETURN));
        }

        return writeAndVerify(cn);
    }

    private static byte[] patchProcessHelperImpl(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "formatChildProcessInfo", "(Ljava/lang/Object;)Ljava/lang/String;");
        if (hasCall(m, cn.name, "oalgo$epochOrNegOne")) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        if (!hasMethod(cn, "oalgo$epochOrNegOne", "(Ljava/util/Optional;)J")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$epochOrNegOne", "(Ljava/util/Optional;)J", null, null);
            LabelNode lPres = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lPres));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lPres));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/time/Instant"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/time/Instant", "toEpochMilli", "()J", false));
            h.instructions.add(new InsnNode(Opcodes.LRETURN));
            h.instructions.add(lPres);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/Optional"}, 0, new Object[0]));
            h.instructions.add(new LdcInsnNode(-1L));
            h.instructions.add(new InsnNode(Opcodes.LRETURN));
            cn.methods.add(h);
        }
        // Replace Optional.get(); CHECKCAST Instant; Instant.toEpochMilli() -> oalgo$epochOrNegOne
        boolean found = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Optional".equals(mi.owner) && "get".equals(mi.name)) {
                AbstractInsnNode n2 = nextReal(mi);
                AbstractInsnNode n3 = nextReal(n2);
                if (n2 instanceof TypeInsnNode tc && tc.getOpcode() == Opcodes.CHECKCAST && "java/time/Instant".equals(tc.desc)
                        && n3 instanceof MethodInsnNode mt && "toEpochMilli".equals(mt.name)) {
                    m.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$epochOrNegOne", "(Ljava/util/Optional;)J", false));
                    m.instructions.remove(mi);
                    m.instructions.remove(n2);
                    m.instructions.remove(n3);
                    found = true;
                    break;
                }
            }
        }
        if (!found) throw new IllegalStateException("PRECONDITION_MISMATCH: Optional.get -> Instant.toEpochMilli not found");
        return writeAndVerify(cn);
    }

    private static byte[] patchLocalConfig(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "getBoolean", "(Ljava/lang/String;)Z");
        if (hasCall(m, "java/lang/Boolean", "equals")) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "config", "Lcrash_assistant_relocated_libs/nightconfig/core/file/FileConfig;"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "crash_assistant_relocated_libs/nightconfig/core/file/FileConfig", "get", "(Ljava/lang/String;)Ljava/lang/Object;", true));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        return writeAndVerify(cn);
    }

    // ==================== CRASHASSISTANT (app.jar) ====================
    private static byte[] patchVulkanGPUDetector(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        int fixed = 0, alreadyCnt = 0;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.startsWith("org/lwjgl/vulkan/")) {
                    if ("callocStack".equals(mi.name) && mi.desc.startsWith("(Lorg/lwjgl/system/MemoryStack;)")) {
                        fixed++;
                        if (!checkOnly) mi.name = "calloc";
                    } else if ("calloc".equals(mi.name) && mi.desc.startsWith("(Lorg/lwjgl/system/MemoryStack;)")) {
                        alreadyCnt++;
                    }
                }
            }
        }
        if (fixed == 0 && alreadyCnt >= 3) {
            already++;
            return data;
        }
        if (fixed != 3) throw new IllegalStateException("PRECONDITION_MISMATCH: expected 3 callocStack calls, got " + fixed);
        pending++;
        return checkOnly ? data : writeAndVerify(cn);
    }

    private static byte[] patchAppFileUtils(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        String desc = "(Ljava/nio/file/Path;Ljava/nio/file/attribute/BasicFileAttributes;)V";
        if (hasMethod(cn, "oalgo$tryDeleteTmp", desc)) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        MethodNode h = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$tryDeleteTmp", desc, null, null);
        // If file endsWith(".tmp") && mtime < Boot.parentStarted:
        //   if fileName matches *_pid<digits>.tmp and ProcessHelper.isProcessAlive(pid), return.
        //   try { Files.deleteIfExists(file); } catch (IOException ignored) {}
        LabelNode lTry = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode();
        LabelNode lDone = new LabelNode(), lCheckPid = new LabelNode(), lDoDel = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/io/IOException"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "toString", "()Ljava/lang/String;", true));
        h.instructions.add(new LdcInsnNode(".tmp"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/file/attribute/BasicFileAttributes", "lastModifiedTime", "()Ljava/nio/file/attribute/FileTime;", true));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/file/attribute/FileTime", "toMillis", "()J", false));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/kostromdan/mods/crash_assistant/app/class_loading/Boot", "parentStarted", "J"));
        h.instructions.add(new InsnNode(Opcodes.LCMP));
        h.instructions.add(new JumpInsnNode(Opcodes.IFGE, lDone));
        // Parse _pid<digits>.tmp
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "getFileName", "()Ljava/nio/file/Path;", true));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "toString", "()Ljava/lang/String;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new LdcInsnNode("_pid"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "lastIndexOf", "(Ljava/lang/String;)I", false));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IFLT, lDoDel));
        h.instructions.add(lCheckPid);
        LabelNode lPidTry = new LabelNode(), lPidEnd = new LabelNode(), lPidCatch = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lPidTry, lPidEnd, lPidCatch, "java/lang/Throwable"));
        h.instructions.add(lPidTry);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new InsnNode(Opcodes.ICONST_4));
        h.instructions.add(new InsnNode(Opcodes.IADD));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        h.instructions.add(new InsnNode(Opcodes.ICONST_4));
        h.instructions.add(new InsnNode(Opcodes.ISUB));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "parseLong", "(Ljava/lang/String;)J", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/kostromdan/mods/crash_assistant/common_config/utils/ProcessHelper", "isProcessAlive", "(J)Z", false));
        h.instructions.add(lPidEnd);
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDoDel));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.instructions.add(lPidCatch);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/nio/file/Path", "java/nio/file/attribute/BasicFileAttributes", "java/lang/String", Opcodes.INTEGER}, 1, new Object[]{"java/lang/Throwable"}));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(lDoDel);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/nio/file/Path", "java/nio/file/attribute/BasicFileAttributes", "java/lang/String", Opcodes.INTEGER}, 0, new Object[0]));
        h.instructions.add(lTry);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "deleteIfExists", "(Ljava/nio/file/Path;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(lEnd);
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lDone));
        h.instructions.add(lCatch);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/nio/file/Path", "java/nio/file/attribute/BasicFileAttributes", "java/lang/String", Opcodes.INTEGER}, 1, new Object[]{"java/io/IOException"}));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(lDone);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/nio/file/Path", "java/nio/file/attribute/BasicFileAttributes"}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return writeAndVerify(cn);
    }

    private static byte[] patchAppFileUtilsVisitor(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "visitFile", "(Ljava/nio/file/Path;Ljava/nio/file/attribute/BasicFileAttributes;)Ljava/nio/file/FileVisitResult;");
        String owner = "dev/kostromdan/mods/crash_assistant/app/utils/FileUtils";
        String desc = "(Ljava/nio/file/Path;Ljava/nio/file/attribute/BasicFileAttributes;)V";
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && "oalgo$tryDeleteTmp".equals(mi.name)) {
                if (mi.getOpcode() == Opcodes.INVOKESTATIC && mi.itf) {
                    already++;
                    return data;
                }
                pending++;
                if (checkOnly) return data;
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.itf = true;
                return writeAndVerify(cn);
            }
        }
        pending++;
        if (checkOnly) return data;
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        // FileUtils is an interface, so INVOKESTATIC MUST emit InterfaceMethodref (itf=true).
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$tryDeleteTmp", desc, true));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/nio/file/FileVisitResult", "CONTINUE", "Ljava/nio/file/FileVisitResult;"));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        return writeAndVerify(cn);
    }

    private static byte[] patchScriptedAnalysis(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        for (MethodNode m : cn.methods) {
            for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
                if ("java/nio/file/FileAlreadyExistsException".equals(tcb.type)) {
                    AbstractInsnNode h = tcb.handler;
                    while (h != null && h.getOpcode() < 0) h = h.getNext();
                    // Find end of this handler (first GOTO or IOException handler)
                    AbstractInsnNode ioHandler = null;
                    for (TryCatchBlockNode t2 : m.tryCatchBlocks) {
                        if ("java/io/IOException".equals(t2.type)) { ioHandler = t2.handler; break; }
                    }
                    // Check if already patched (calls showMessageDialog inside this handler block)
                    boolean hasDelete = false;
                    boolean hasDialog = false;
                    for (AbstractInsnNode c = h; c != null && c != ioHandler && !(c instanceof InsnNode ai && ai.getOpcode() == Opcodes.RETURN); c = c.getNext()) {
                        if (c instanceof MethodInsnNode mi && "java/io/File".equals(mi.owner) && "delete".equals(mi.name)) hasDelete = true;
                        if (c instanceof MethodInsnNode mi && "javax/swing/JOptionPane".equals(mi.owner) && "showMessageDialog".equals(mi.name)) hasDialog = true;
                        if (c instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO) break;
                    }
                    if (!hasDelete && hasDialog) {
                        already++;
                        return data;
                    }
                    if (hasDelete) {
                        // Find modFile.delete() inside handler
                        for (AbstractInsnNode c = h; c != null && c != ioHandler && !(c instanceof InsnNode ai && ai.getOpcode() == Opcodes.RETURN); c = c.getNext()) {
                            if (c instanceof MethodInsnNode mi && "java/io/File".equals(mi.owner) && "delete".equals(mi.name)) {
                            pending++;
                            if (checkOnly) return data;
                            AbstractInsnNode loadFile = prevReal(mi);
                            AbstractInsnNode pop = nextReal(mi);
                            // Also find dialog (JDialog) & jarName (String) parameter slots from method desc
                            Type[] args = Type.getArgumentTypes(m.desc);
                            int dialogSlot = -1, nameSlot = -1, slot = (m.access & Opcodes.ACC_STATIC) != 0 ? 0 : 1;
                            for (Type t : args) {
                                if ("Ljavax/swing/JDialog;".equals(t.getDescriptor())) dialogSlot = slot;
                                if ("Ljava/lang/String;".equals(t.getDescriptor())) nameSlot = slot;
                                slot += t.getSize();
                            }
                            if (dialogSlot < 0 || nameSlot < 0) throw new IllegalStateException("PRECONDITION_MISMATCH: missing dialog/name slots in " + m.name + m.desc);
                            InsnList rep = new InsnList();
                            rep.add(new VarInsnNode(Opcodes.ALOAD, dialogSlot));
                            rep.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
                            rep.add(new InsnNode(Opcodes.DUP));
                            rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
                            rep.add(new VarInsnNode(Opcodes.ALOAD, nameSlot));
                            rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
                            rep.add(new LdcInsnNode(".disabled already exists. Remove or rename it first."));
                            rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
                            rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
                            rep.add(new LdcInsnNode("Error"));
                            rep.add(new InsnNode(Opcodes.ICONST_0));
                            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "javax/swing/JOptionPane", "showMessageDialog", "(Ljava/awt/Component;Ljava/lang/Object;Ljava/lang/String;I)V", false));
                            m.instructions.insertBefore(loadFile, rep);
                            m.instructions.remove(loadFile);
                            m.instructions.remove(mi);
                            if (pop != null && pop.getOpcode() == Opcodes.POP) m.instructions.remove(pop);
                            return writeAndVerify(cn);
                            }
                        }
                    }
                }
            }
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: FileAlreadyExistsException handler not found in ScriptedAnalysis");
    }

    private static byte[] patchModuleResolution(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "matches", "(Ldev/kostromdan/mods/crash_assistant/app/logs_analyser/Log;)Z");
        if (hasCall(m, cn.name, "oalgo$extractErr")) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        if (!hasMethod(cn, "oalgo$extractErr", "(Ljava/lang/String;)Ljava/lang/String;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$extractErr", "(Ljava/lang/String;)Ljava/lang/String;", null, null);
            LabelNode lFound = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new LdcInsnNode("java.lang.module.ResolutionException: "));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(Ljava/lang/String;)I", false));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFGE, lFound));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lFound);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", Opcodes.INTEGER}, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 38));
            h.instructions.add(new InsnNode(Opcodes.IADD));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        boolean found = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && "java.lang.module.ResolutionException: ".equals(l.cst)) {
                AbstractInsnNode mSplit = nextReal(l);
                AbstractInsnNode iconst1 = nextReal(mSplit);
                AbstractInsnNode aaload = nextReal(iconst1);
                if (mSplit instanceof MethodInsnNode ms && "split".equals(ms.name)
                        && iconst1 instanceof InsnNode i1 && i1.getOpcode() == Opcodes.ICONST_1
                        && aaload instanceof InsnNode aa && aa.getOpcode() == Opcodes.AALOAD) {
                    m.instructions.insertBefore(l, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$extractErr", "(Ljava/lang/String;)Ljava/lang/String;", false));
                    m.instructions.remove(l);
                    m.instructions.remove(mSplit);
                    m.instructions.remove(iconst1);
                    m.instructions.remove(aaload);
                    found = true;
                    break;
                }
            }
        }
        if (!found) throw new IllegalStateException("PRECONDITION_MISMATCH: ResolutionException split not found");
        return writeAndVerify(cn);
    }

    private static byte[] patchUUIDUtils(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "startCheck", "()V");
        if ((m.access & Opcodes.ACC_SYNCHRONIZED) != 0 && hasCall(m, "java/util/concurrent/atomic/AtomicBoolean", "get")) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        // Move `System.currentTimeMillis(); PUTSTATIC checkStartTime;` before `isStarted.getAndSet(true)`
        // (harmless if already started — only writes if we prepend? Even cleaner: write checkStartTime only on CAS? No, checkStartTime is only read after isStarted=true and before the first thread starts; setting local temp only if !isStarted isn't worth complexity — actually if already started, don't overwrite checkStartTime! Use: long now = System.currentTimeMillis(); if (isStarted.getAndSet(true)) return; checkStartTime = now; Wait: that still races! Fix properly: synchronized `startCheck()` is 1 flag bit `ACC_SYNCHRONIZED` AND waitAndGetStatus reads `checkStartTime` initialized via `static` or `checkStartTime = now` before `isStarted.set(true)`! Setting `checkStartTime = System.currentTimeMillis();` only inside `if (!isStarted.get())`? No, just do `synchronized` `startCheck()` + set `checkStartTime` BEFORE `isStarted.set(true)` — wait, `waitAndGetStatus()` checks `isStarted.get()` first without lock; so if `checkStartTime` is written BEFORE `isStarted.getAndSet(true)` when `!isStarted.get()`: `if (isStarted.get()) return; checkStartTime = now; if (isStarted.getAndSet(true)) return;` — exact safe double-check under `ACC_SYNCHRONIZED`!)
        m.access |= Opcodes.ACC_SYNCHRONIZED;
        AbstractInsnNode putTime = null, callNow = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC && "checkStartTime".equals(fi.name)) {
                putTime = fi;
                callNow = prevReal(fi);
                break;
            }
        }
        if (putTime == null || callNow == null) throw new IllegalStateException("PRECONDITION_MISMATCH: checkStartTime not found in UUIDUtils.startCheck");
        m.instructions.remove(callNow);
        m.instructions.remove(putTime);
        LabelNode lGo = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "isStarted", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "get", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lGo));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lGo);
        pre.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 0, new Object[0]));
        pre.add(callNow);
        pre.add(putTime);
        m.instructions.insert(pre);
        return writeAndVerify(cn);
    }

    private static byte[] patchBoot(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "getBootWarningsOutput", "(Ljava/util/List;)Ljava/lang/String;");
        if (hasCall(m, cn.name, "oalgo$drainAndWait")) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        // Replace `process.waitFor(); pop;` with `oalgo$drainAndWait(process)`?
        // Simpler: move waitFor() AFTER reading getInputStream()! Add helper oalgo$drainAndWait(Process): String
        if (!hasMethod(cn, "oalgo$drainAndWait", "(Ljava/lang/Process;)Ljava/lang/String;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$drainAndWait",
                    "(Ljava/lang/Process;)Ljava/lang/String;", null, new String[]{"java/lang/Exception"});
            LabelNode t0 = new LabelNode(), t1 = new LabelNode(), t2 = new LabelNode();
            h.tryCatchBlocks.add(new TryCatchBlockNode(t0, t1, t2, null));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Process", "getInputStream", "()Ljava/io/InputStream;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.instructions.add(t0);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "readAllBytes", "()[B", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            h.instructions.add(t1);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Process", "waitFor", "()I", false));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/String"));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/nio/charset/StandardCharsets", "UTF_8", "Ljava/nio/charset/Charset;"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/String", "<init>", "([BLjava/nio/charset/Charset;)V", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(t2);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/Process", "java/io/InputStream"}, 1, new Object[]{"java/lang/Throwable"}));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new InsnNode(Opcodes.ATHROW));
            cn.methods.add(h);
        }
        // Replace everything from `process.waitFor()` to end of try block with `return oalgo$drainAndWait(process);`
        MethodInsnNode waitCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Process".equals(mi.owner) && "waitFor".equals(mi.name) && "()I".equals(mi.desc)) {
                waitCall = mi;
                break;
            }
        }
        if (waitCall == null) throw new IllegalStateException("PRECONDITION_MISMATCH: Process.waitFor not found in getBootWarningsOutput");
        AbstractInsnNode procLoad = prevReal(waitCall);
        if (!(procLoad instanceof VarInsnNode vp && vp.getOpcode() == Opcodes.ALOAD)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected ALOAD process before waitFor");
        }
        // Replace `ALOAD proc; waitFor(); POP;` -> `ALOAD proc; INVOKESTATIC oalgo$drainAndWait; ARETURN` (and remove dead stream reading tryCatchBlocks? Safer: keep outer catch Throwable!)
        // Find catch(Throwable) handler label of outer try block:
        TryCatchBlockNode outer = null;
        int bestHandlerIdx = -1;
        for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
            if ("java/lang/Throwable".equals(tcb.type)) {
                int hIdx = m.instructions.indexOf(tcb.handler);
                if (hIdx > bestHandlerIdx) {
                    bestHandlerIdx = hIdx;
                    outer = tcb;
                }
            }
        }
        if (outer == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing catch(Throwable) in getBootWarningsOutput");
        LabelNode catchLbl = outer.handler;
        List<AbstractInsnNode> toRem = new ArrayList<>();
        for (AbstractInsnNode c = procLoad; c != catchLbl; c = c.getNext()) {
            toRem.add(c);
        }
        for (AbstractInsnNode c : toRem) m.instructions.remove(c);
        // Remove any TryCatchBlockNodes whose start/end/handler was removed
        final TryCatchBlockNode finalOuter = outer;
        m.tryCatchBlocks.removeIf(tcb -> tcb != finalOuter);
        InsnList rep = new InsnList();
        LabelNode endOuter = new LabelNode();
        rep.add(new VarInsnNode(Opcodes.ALOAD, vp.var));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$drainAndWait", "(Ljava/lang/Process;)Ljava/lang/String;", false));
        rep.add(endOuter);
        rep.add(new InsnNode(Opcodes.ARETURN));
        outer.end = endOuter;
        m.instructions.insertBefore(catchLbl, rep);
        return writeAndVerify(cn);
    }


    // ==================== LITHIUM ====================
    private static LabelNode ensureLabelWithFrame(ClassNode cn, MethodNode m, AbstractInsnNode target) {
        LabelNode existingLabel = null;
        boolean hasFrame = false;
        for (AbstractInsnNode p = target.getPrevious(); p != null && p.getOpcode() < 0; p = p.getPrevious()) {
            if (p instanceof FrameNode) hasFrame = true;
            if (p instanceof LabelNode ln && existingLabel == null) existingLabel = ln;
        }
        if (existingLabel != null && hasFrame) {
            return existingLabel;
        }
        LabelNode lbl = existingLabel != null ? existingLabel : new LabelNode();
        InsnList il = new InsnList();
        if (existingLabel == null) il.add(lbl);
        if (!hasFrame) {
            Object[] loc = computeFrameLocals(cn, m, target);
            il.add(new FrameNode(Opcodes.F_NEW, loc.length, loc, 0, new Object[0]));
        }
        m.instructions.insertBefore(target, il);
        return lbl;
    }

    private static byte[] patchLithiumSleepingHopper(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "updateTickedGameTimeOfReceivingSleepingHopper",
                "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;Lnet/minecraft/world/Container;)V");
        boolean ordOk = false;
        AnnotationNode targetAt = null;
        if (m.visibleAnnotations != null) {
            for (AnnotationNode an : m.visibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/injection/Inject;".equals(an.desc) && an.values != null) {
                    for (int i = 0; i < an.values.size(); i += 2) {
                        if ("at".equals(an.values.get(i)) && an.values.get(i + 1) instanceof List<?> atList) {
                            for (Object o : atList) {
                                if (o instanceof AnnotationNode at && at.values != null) {
                                    targetAt = at;
                                    for (int j = 0; j < at.values.size(); j += 2) {
                                        if ("ordinal".equals(at.values.get(j)) && Integer.valueOf(1).equals(at.values.get(j + 1))) {
                                            ordOk = true;
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        if (targetAt == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing @At on sleeping hopper mixin");
        boolean nullGuardOk = false;
        MethodInsnNode getWrap = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "lithium$getTickWrapper".equals(mi.name)) {
                getWrap = mi;
                AbstractInsnNode st = nextReal(mi);
                if (st instanceof VarInsnNode vst && vst.getOpcode() == Opcodes.ASTORE) {
                    AbstractInsnNode ld = nextReal(st);
                    AbstractInsnNode j = ld != null ? nextReal(ld) : null;
                    if (ld instanceof VarInsnNode vld && vld.getOpcode() == Opcodes.ALOAD && vld.var == vst.var
                            && j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                        nullGuardOk = true;
                    }
                }
                break;
            }
        }
        if (getWrap == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing lithium$getTickWrapper");
        if (ordOk && nullGuardOk) { already++; return data; }
        pending++;
        if (checkOnly) return data;
        if (!ordOk) {
            targetAt.values.add("ordinal");
            targetAt.values.add(Integer.valueOf(1));
        }
        if (!nullGuardOk) {
            AbstractInsnNode st = nextReal(getWrap);
            if (!(st instanceof VarInsnNode vst && vst.getOpcode() == Opcodes.ASTORE)) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: expected ASTORE after lithium$getTickWrapper");
            }
            AbstractInsnNode ret = null;
            for (AbstractInsnNode n = m.instructions.getLast(); n != null; n = n.getPrevious()) {
                if (n.getOpcode() == Opcodes.RETURN) { ret = n; break; }
            }
            if (ret == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing RETURN");
            LabelNode lRet = ensureLabelWithFrame(cn, m, ret);
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, vst.var));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            m.instructions.insert(st, guard);
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchLithiumHopperCache(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        String[] methods = {"cacheInsertBlockInventory", "cacheExtractBlockInventory"};
        String[] fields = {"insertionMode", "extractionMode"};
        String enumOwner = "net/caffeinemc/mods/lithium/common/hopper/HopperCachingState$BlockInventory";
        String enumDesc = "L" + enumOwner + ";";
        int done = 0;
        List<AbstractInsnNode[]> todo = new ArrayList<>();
        for (int k = 0; k < 2; k++) {
            MethodNode m = findMethod(cn, methods[k], "(Lnet/minecraft/world/Container;)V");
            boolean found = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                        && cn.name.equals(fi.owner) && fields[k].equals(fi.name)) {
                    AbstractInsnNode prev = prevReal(fi);
                    if (prev instanceof FieldInsnNode pfi && pfi.getOpcode() == Opcodes.GETSTATIC
                            && enumOwner.equals(pfi.owner) && "BLOCK_ENTITY".equals(pfi.name)) {
                        found = true;
                        // Check if already guarded (preceded within 6 real insns by INSTANCEOF BlockEntity)
                        boolean guarded = false;
                        AbstractInsnNode scan = prev;
                        for (int s = 0; s < 6 && scan != null; s++, scan = prevReal(scan)) {
                            if (scan instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                                    && "net/minecraft/world/level/block/entity/BlockEntity".equals(ti.desc)) {
                                guarded = true;
                                break;
                            }
                        }
                        if (guarded) done++;
                        else todo.add(new AbstractInsnNode[]{prev, fi, m.instructions.getFirst()});
                        break;
                    } else if (prev instanceof FieldInsnNode pfi2 && pfi2.getOpcode() == Opcodes.GETSTATIC
                            && enumOwner.equals(pfi2.owner) && "UNKNOWN".equals(pfi2.name)) {
                        // Already patched form ends at lSet right after GETSTATIC UNKNOWN
                        AbstractInsnNode scan = prev;
                        for (int s = 0; s < 8 && scan != null; s++, scan = prevReal(scan)) {
                            if (scan instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                                    && "net/minecraft/world/level/block/entity/BlockEntity".equals(ti.desc)) {
                                found = true;
                                done++;
                                break;
                            }
                        }
                        if (found) break;
                    }
                }
            }
            if (!found) throw new IllegalStateException("PRECONDITION_MISMATCH: missing BLOCK_ENTITY assign in " + methods[k]);
        }
        if (done == 2) {
            boolean rep = false;
            for (String mn : methods) rep |= repairErasedFrames(cn, findMethod(cn, mn, "(Lnet/minecraft/world/Container;)V"));
            if (!rep) { already++; return data; }
            pending++;
            if (checkOnly) return data;
            return writeAndVerify(cn);
        }
        pending++;
        if (checkOnly) return data;
        for (int k = 0; k < 2; k++) {
            MethodNode m = findMethod(cn, methods[k], "(Lnet/minecraft/world/Container;)V");
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                        && cn.name.equals(fi.owner) && fields[k].equals(fi.name)) {
                    AbstractInsnNode prev = prevReal(fi);
                    if (prev instanceof FieldInsnNode pfi && pfi.getOpcode() == Opcodes.GETSTATIC
                            && enumOwner.equals(pfi.owner) && "BLOCK_ENTITY".equals(pfi.name)) {
                        LabelNode lUnk = new LabelNode();
                        LabelNode lSet = new LabelNode();
                        Object[] loc = computeFrameLocals(cn, m, pfi);
                        InsnList il = new InsnList();
                        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/entity/BlockEntity"));
                        il.add(new JumpInsnNode(Opcodes.IFEQ, lUnk));
                        il.add(new FieldInsnNode(Opcodes.GETSTATIC, enumOwner, "BLOCK_ENTITY", enumDesc));
                        il.add(new JumpInsnNode(Opcodes.GOTO, lSet));
                        il.add(lUnk);
                        il.add(new FrameNode(Opcodes.F_NEW, loc.length, loc, 1, new Object[]{cn.name}));
                        il.add(new FieldInsnNode(Opcodes.GETSTATIC, enumOwner, "UNKNOWN", enumDesc));
                        il.add(lSet);
                        il.add(new FrameNode(Opcodes.F_NEW, loc.length, loc, 2, new Object[]{cn.name, enumOwner}));
                        m.instructions.insertBefore(pfi, il);
                        m.instructions.remove(pfi);
                        break;
                    }
                }
            }
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchLithiumRemoveBlockGoal(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        String helperName = "oalgo$isValidTargetAndAbove";
        String helperDesc = "(Lnet/minecraft/world/level/chunk/ChunkAccess;Lnet/minecraft/core/BlockPos$MutableBlockPos;)Z";
        if (hasMethod(cn, helperName, helperDesc)) { already++; return data; }
        pending++;
        if (checkOnly) return data;
        // Add @Shadow @Final private Mob removerMob;
        boolean hasField = false;
        for (FieldNode f : cn.fields) if ("removerMob".equals(f.name)) hasField = true;
        if (!hasField) {
            FieldNode f = new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "removerMob", "Lnet/minecraft/world/entity/Mob;", null, null);
            f.visibleAnnotations = new ArrayList<>();
            f.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Shadow;"));
            f.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Final;"));
            cn.fields.add(f);
        }
        // Add helper method
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE, helperName, helperDesc, null, null);
        LabelNode lOk = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/ChunkAccess",
                "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob", "Lnet/minecraft/world/entity/PathfinderMob;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity",
                "level", "()Lnet/minecraft/world/level/Level;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "removerMob", "Lnet/minecraft/world/entity/Mob;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "canEntityDestroy", "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/Entity;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lOk);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[]{cn.name, "net/minecraft/world/level/chunk/ChunkAccess", "net/minecraft/core/BlockPos$MutableBlockPos"}, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lithium$isValidTargetAbove", helperDesc, false));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        MethodNode m = findMethod(cn, "redirectFindNearestBlock", "(Lnet/minecraft/world/entity/ai/goal/RemoveBlockGoal;)Z");
        boolean replaced = false;
        Handle bsm = new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false);
        Handle impl = new Handle(Opcodes.H_INVOKEVIRTUAL, cn.name, helperName, helperDesc, false);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && "IS_VALID_TARGET_ABOVE_BIPREDICATE".equals(fi.name)) {
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InvokeDynamicInsnNode("test", "(L" + cn.name + ";)Ljava/util/function/BiPredicate;", bsm,
                        Type.getType("(Ljava/lang/Object;Ljava/lang/Object;)Z"),
                        impl,
                        Type.getType(helperDesc)));
                m.instructions.insertBefore(fi, il);
                m.instructions.remove(fi);
                replaced = true;
                break;
            }
        }
        if (!replaced) throw new IllegalStateException("PRECONDITION_MISMATCH: missing IS_VALID_TARGET_ABOVE_BIPREDICATE");
        return writeAndVerify(cn);
    }

    private static byte[] patchLithiumSortedArraySet(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "removeIf", "(Ljava/util/function/Predicate;)Z");
        if (hasCall(m, "java/util/Arrays", "fill")) { already++; return data; }
        pending++;
        if (checkOnly) return data;
        // Find PUTFIELD size preceded by ALOAD 0; ILOAD writeIdx;
        // Also find GETFIELD contents -> ASTORE arr, and GETFIELD size -> ISTORE writeLim
        int arrSlot = -1, limSlot = -1, writeIdxSlot = -1;
        FieldInsnNode putSize = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && cn.name.equals(fi.owner)) {
                AbstractInsnNode st = nextReal(fi);
                if ("contents".equals(fi.name) && st instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE) arrSlot = v.var;
                if ("size".equals(fi.name) && st instanceof VarInsnNode v && v.getOpcode() == Opcodes.ISTORE) limSlot = v.var;
            } else if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && cn.name.equals(fi.owner) && "size".equals(fi.name)) {
                AbstractInsnNode p = prevReal(fi);
                if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD) {
                    writeIdxSlot = v.var;
                    putSize = fi;
                }
            }
        }
        if (arrSlot < 0 || limSlot < 0 || writeIdxSlot < 0 || putSize == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected SortedArraySetMixin.removeIf");
        }
        AbstractInsnNode anchor = prevReal(prevReal(putSize)); // ALOAD 0 before ILOAD writeIdx; PUTFIELD size
        InsnList fill = new InsnList();
        fill.add(new VarInsnNode(Opcodes.ALOAD, arrSlot));
        fill.add(new VarInsnNode(Opcodes.ILOAD, writeIdxSlot));
        fill.add(new VarInsnNode(Opcodes.ILOAD, limSlot));
        fill.add(new InsnNode(Opcodes.ACONST_NULL));
        fill.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "fill", "([Ljava/lang/Object;IILjava/lang/Object;)V", false));
        m.instructions.insertBefore(anchor, fill);
        return writeAndVerify(cn);
    }

    private static byte[] patchLithiumClassInstanceMultiMap(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "find", "(Ljava/lang/Class;)Ljava/util/Collection;");
        if (hasCall(m, "java/lang/Class", "isAssignableFrom")) { already++; return data; }
        pending++;
        if (checkOnly) return data;
        boolean hasField = false;
        for (FieldNode f : cn.fields) if ("baseClass".equals(f.name)) hasField = true;
        if (!hasField) {
            FieldNode f = new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "baseClass", "Ljava/lang/Class;", null, null);
            f.visibleAnnotations = new ArrayList<>();
            f.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Shadow;"));
            f.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Final;"));
            cn.fields.add(f);
        }
        LabelNode lOk = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "baseClass", "Ljava/lang/Class;"));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isAssignableFrom", "(Ljava/lang/Class;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        guard.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalArgumentException"));
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new LdcInsnNode("Don't know how to search for "));
        guard.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/Object;)Ljava/lang/StringBuilder;", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "(Ljava/lang/String;)V", false));
        guard.add(new InsnNode(Opcodes.ATHROW));
        guard.add(lOk);
        guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/lang/Class"}, 0, new Object[0]));
        m.instructions.insert(guard);
        return writeAndVerify(cn);
    }

    private static byte[] patchLithiumVoxelShapeHelper(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "getClosestPointTo", null);
        // Find BitSetDiscreteVoxelShape.<init>(III)V and the second fill(III)V
        MethodInsnNode bsInit = null;
        MethodInsnNode fillMax = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/phys/shapes/BitSetDiscreteVoxelShape".equals(mi.owner)) {
                if ("<init>".equals(mi.name) && "(III)V".equals(mi.desc)) bsInit = mi;
                else if ("fill".equals(mi.name) && "(III)V".equals(mi.desc)) {
                    AbstractInsnNode p = prevReal(mi);
                    if (p instanceof VarInsnNode && p.getOpcode() == Opcodes.ILOAD) fillMax = mi;
                    else if (p != null && p.getOpcode() == Opcodes.ISUB) fillMax = mi;
                }
            }
        }
        if (bsInit == null || fillMax == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing BitSetDiscreteVoxelShape init/fill");
        boolean fillFixed = prevReal(fillMax).getOpcode() == Opcodes.ISUB;
        boolean sizeGuarded = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Optional".equals(mi.owner) && "empty".equals(mi.name)) {
                sizeGuarded = true;
                break;
            }
        }
        if (fillFixed && sizeGuarded) {
            boolean rep = repairErasedFrames(cn, m) | repairVoxelShapeInterfaces(m);
            if (!rep) { already++; return data; }
            pending++;
            if (checkOnly) return data;
            return writeAndVerify(cn);
        }
        pending++;
        if (checkOnly) return data;
        if (!sizeGuarded) {
            // Args to <init>(xSize, ySize, zSize)
            AbstractInsnNode az = prevReal(bsInit);
            AbstractInsnNode ay = prevReal(az);
            AbstractInsnNode ax = prevReal(ay);
            AbstractInsnNode dup = prevReal(ax);
            AbstractInsnNode nw = prevReal(dup);
            if (!(ax instanceof VarInsnNode vx && ay instanceof VarInsnNode vy && az instanceof VarInsnNode vz
                    && nw instanceof TypeInsnNode && nw.getOpcode() == Opcodes.NEW)) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected BitSetDiscreteVoxelShape args");
            }
            // Capture existing frame right before NEW BitSetDiscreteVoxelShape via Analyzer
            LabelNode lEmpty = new LabelNode();
            LabelNode lOk = new LabelNode();
            // Compute exact locals from method frame at `nw`
            Object[] locals = computeFrameLocals(cn, m, nw);
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ILOAD, vx.var));
            guard.add(new JumpInsnNode(Opcodes.IFLE, lEmpty));
            guard.add(new VarInsnNode(Opcodes.ILOAD, vy.var));
            guard.add(new JumpInsnNode(Opcodes.IFLE, lEmpty));
            guard.add(new VarInsnNode(Opcodes.ILOAD, vz.var));
            guard.add(new JumpInsnNode(Opcodes.IFGT, lOk));
            guard.add(lEmpty);
            guard.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
            guard.add(new InsnNode(Opcodes.ARETURN));
            guard.add(lOk);
            guard.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            m.instructions.insertBefore(nw, guard);
        }
        if (!fillFixed) {
            AbstractInsnNode az = prevReal(fillMax);
            AbstractInsnNode ay = prevReal(az);
            AbstractInsnNode ax = prevReal(ay);
            if (!(ax instanceof VarInsnNode && ay instanceof VarInsnNode && az instanceof VarInsnNode)) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected fill(xSize,ySize,zSize) args");
            }
            for (AbstractInsnNode a : new AbstractInsnNode[]{ax, ay, az}) {
                InsnList sub = new InsnList();
                sub.add(new InsnNode(Opcodes.ICONST_1));
                sub.add(new InsnNode(Opcodes.ISUB));
                m.instructions.insert(a, sub);
            }
        }
        repairVoxelShapeInterfaces(m);
        return writeAndVerify(cn);
    }

    private static boolean repairVoxelShapeInterfaces(MethodNode m) {
        // Javac widens locals 19,20 to DoubleList and 21,22,23 to Double2IntMap (F_NEW indices 13,14 and 15,16,17).
        boolean changed = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof FrameNode fn) || fn.local == null || fn.local.size() < 18) continue;
            List<Object> nl = new ArrayList<>(fn.local);
            boolean fc = false;
            for (int i : new int[]{13, 14}) {
                if ("it/unimi/dsi/fastutil/doubles/DoubleArrayList".equals(nl.get(i))) {
                    nl.set(i, "it/unimi/dsi/fastutil/doubles/DoubleList");
                    fc = true;
                }
            }
            for (int i : new int[]{15, 16, 17}) {
                if ("it/unimi/dsi/fastutil/doubles/Double2IntOpenHashMap".equals(nl.get(i))) {
                    nl.set(i, "it/unimi/dsi/fastutil/doubles/Double2IntMap");
                    fc = true;
                }
            }
            if (fc) { fn.local = nl; changed = true; }
        }
        return changed;
    }

    private static final class NoLoadSimpleVerifier extends SimpleVerifier {
        private final String self;
        private final String sup;
        NoLoadSimpleVerifier(ClassNode cn) {
            super(Opcodes.ASM9, Type.getObjectType(cn.name),
                    cn.superName == null ? null : Type.getObjectType(cn.superName),
                    Collections.emptyList(),
                    (cn.access & Opcodes.ACC_INTERFACE) != 0);
            this.self = cn.name;
            this.sup = cn.superName;
        }
        @Override protected boolean isInterface(Type t) { return false; }
        @Override protected Type getSuperClass(Type t) {
            if (self.equals(t.getInternalName()) && sup != null) return Type.getObjectType(sup);
            return Type.getObjectType("java/lang/Object");
        }
        @Override protected boolean isAssignableFrom(Type t, Type u) {
            if (t.equals(u)) return true;
            if ((t.getSort() == Type.OBJECT || t.getSort() == Type.ARRAY)
                    && (u.getSort() == Type.OBJECT || u.getSort() == Type.ARRAY)) {
                return true;
            }
            return false;
        }
        @Override protected Class<?> getClass(Type t) { return Object.class; }
        @Override public BasicValue merge(BasicValue v1, BasicValue v2) {
            if (v1.equals(v2)) return v1;
            Type t1 = v1.getType(), t2 = v2.getType();
            if (t1 != null && t2 != null && t1.equals(t2)) return v1;
            if (t1 != null && t2 != null
                    && (t1.getSort() == Type.OBJECT || t1.getSort() == Type.ARRAY)
                    && (t2.getSort() == Type.OBJECT || t2.getSort() == Type.ARRAY)) {
                if ("Lnull;".equals(t1.getDescriptor())) return v2;
                if ("Lnull;".equals(t2.getDescriptor())) return v1;
                return BasicValue.REFERENCE_VALUE;
            }
            return BasicValue.UNINITIALIZED_VALUE;
        }
    }

    private static Object[] frameToArray(Frame<BasicValue> f) {
        List<Object> out = new ArrayList<>();
        for (int i = 0; i < f.getLocals(); i++) {
            BasicValue bv = f.getLocal(i);
            if (bv == null || bv == BasicValue.UNINITIALIZED_VALUE) {
                out.add(Opcodes.TOP);
            } else {
                Type t = bv.getType();
                if (t == null) out.add(Opcodes.NULL);
                else switch (t.getSort()) {
                    case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> out.add(Opcodes.INTEGER);
                    case Type.FLOAT -> out.add(Opcodes.FLOAT);
                    case Type.LONG -> { out.add(Opcodes.LONG); i++; }
                    case Type.DOUBLE -> { out.add(Opcodes.DOUBLE); i++; }
                    case Type.ARRAY -> out.add(t.getDescriptor());
                    case Type.OBJECT -> out.add("Lnull;".equals(t.getDescriptor()) ? Opcodes.NULL : t.getInternalName());
                    default -> out.add(Opcodes.TOP);
                }
            }
        }
        return out.toArray();
    }

    private static Object[] computeFrameLocals(ClassNode cn, MethodNode m, AbstractInsnNode target) {
        try {
            Analyzer<BasicValue> a = new Analyzer<>(new NoLoadSimpleVerifier(cn));
            Frame<BasicValue>[] frames = a.analyze(cn.name, m);
            int idx = m.instructions.indexOf(target);
            Frame<BasicValue> f = frames[idx];
            if (f == null) throw new IllegalStateException("No frame at target in " + cn.name + "." + m.name);
            return frameToArray(f);
        } catch (AnalyzerException e) {
            throw new IllegalStateException("computeFrameLocals failed in " + cn.name + "." + m.name + ": " + e.getMessage(), e);
        }
    }

    private static boolean repairErasedFrames(ClassNode cn, MethodNode m) {
        try {
            Frame<BasicValue>[] frames = new Analyzer<>(new NoLoadSimpleVerifier(cn)).analyze(cn.name, m);
            boolean changed = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (!(n instanceof FrameNode fn) || fn.local == null) continue;
                // Find the next real instruction whose frame corresponds to this FrameNode
                AbstractInsnNode real = nextReal(fn);
                if (real == null) continue;
                Frame<BasicValue> f = frames[m.instructions.indexOf(real)];
                if (f == null) continue;
                Object[] exact = frameToArray(f);
                List<Object> newLoc = new ArrayList<>(fn.local);
                boolean fnChanged = false;
                for (int i = 0, ex = 0; i < newLoc.size() && ex < exact.length; i++, ex++) {
                    Object cur = newLoc.get(i);
                    Object want = exact[ex];
                    if ("java/lang/Object".equals(cur) && want instanceof String ws && !"java/lang/Object".equals(ws)) {
                        newLoc.set(i, ws);
                        fnChanged = true;
                    } else if (Integer.valueOf(Opcodes.INTEGER).equals(cur) && Integer.valueOf(Opcodes.TOP).equals(want)) {
                        newLoc.set(i, Opcodes.TOP);
                        fnChanged = true;
                    }
                    // Skip extra slot for LONG/DOUBLE in expanded local list? No: F_NEW stores 1 entry per LONG/DOUBLE!
                }
                if (fnChanged) {
                    fn.local = newLoc;
                    changed = true;
                }
            }
            return changed;
        } catch (AnalyzerException e) {
            throw new IllegalStateException("repairErasedFrames failed in " + cn.name + "." + m.name + ": " + e.getMessage(), e);
        }
    }

    private static byte[] patchLithiumOalgoParallelBlockInfo(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "initializeAll", "()V");
        if (hasCall(m, cn.name, "oalgo$joinAll")) { already++; return data; }
        pending++;
        if (checkOnly) return data;
        // Find the join loop starting at ICONST_0; ISTORE i; ... Thread.join() ...
        MethodInsnNode joinCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Thread".equals(mi.owner) && "join".equals(mi.name)) {
                joinCall = mi;
                break;
            }
        }
        if (joinCall == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing Thread.join in OalgoParallelBlockInfo");
        // Find runRange call right before the join loop; replace everything from after runRange to the loop exit label
        MethodInsnNode runRangeCall = null;
        for (AbstractInsnNode n = joinCall; n != null; n = n.getPrevious()) {
            if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner) && "runRange".equals(mi.name)) {
                runRangeCall = mi;
                break;
            }
        }
        if (runRangeCall == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing runRange before join");
        AbstractInsnNode startLoop = nextReal(runRangeCall);
        // Find Thread[] local slot from `ALOAD threads; ...; Thread.join()`
        int arrSlot = -1;
        for (AbstractInsnNode n = startLoop; n != joinCall; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARRAYLENGTH) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) { arrSlot = v.var; break; }
            }
        }
        if (arrSlot < 0) throw new IllegalStateException("PRECONDITION_MISMATCH: could not find Thread[] slot");
        // Find end of loop: the GOTO back to the loop header right after joinCall,
        // preserving the `else { runRange(0, size); }` block that immediately follows!
        LabelNode endLabel = null;
        for (AbstractInsnNode n = startLoop; n != joinCall; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGE) {
                endLabel = ji.label;
                break;
            }
        }
        AbstractInsnNode loopBackGoto = null;
        for (AbstractInsnNode n = joinCall; n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO
                    && m.instructions.indexOf(ji.label) < m.instructions.indexOf(joinCall)) {
                loopBackGoto = ji;
                break;
            }
        }
        if (endLabel == null || loopBackGoto == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing IF_ICMPGE/back-GOTO in join loop");
        AbstractInsnNode stopLoop = loopBackGoto.getNext();
        // Remove InterruptedException TCB inside [startLoop, stopLoop)
        int sIdx = m.instructions.indexOf(startLoop);
        int eIdx = m.instructions.indexOf(stopLoop);
        m.tryCatchBlocks.removeIf(tcb -> {
            int ts = m.instructions.indexOf(tcb.start);
            return "java/lang/InterruptedException".equals(tcb.type) && ts >= sIdx && ts < eIdx;
        });
        List<AbstractInsnNode> rem = new ArrayList<>();
        for (AbstractInsnNode d = startLoop; d != null && d != stopLoop; d = d.getNext()) {
            if (!(d instanceof LabelNode)) rem.add(d);
        }
        for (AbstractInsnNode d : rem) m.instructions.remove(d);
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, arrSlot));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$joinAll", "([Ljava/lang/Thread;)V", false));
        call.add(new JumpInsnNode(Opcodes.GOTO, endLabel));
        m.instructions.insertBefore(stopLoop, call);
        // Add oalgo$joinAll([Ljava/lang/Thread;)V
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$joinAll", "([Ljava/lang/Thread;)V", null, null);
        LabelNode lFor = new LabelNode(), lEnd = new LabelNode(), lNext = new LabelNode();
        LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lWhile = new LabelNode(), lDoneInt = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/InterruptedException"));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1)); // interrupted
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2)); // i
        h.instructions.add(lFor);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"[Ljava/lang/Thread;", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.AALOAD));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3)); // t
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        h.instructions.add(lWhile);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"[Ljava/lang/Thread;", Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/Thread"}, 0, new Object[0]));
        h.instructions.add(lTryS);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "join", "()V", false));
        h.instructions.add(lTryE);
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lNext));
        h.instructions.add(lCatch);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"[Ljava/lang/Thread;", Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/Thread"}, 1, new Object[]{"java/lang/InterruptedException"}));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lWhile));
        h.instructions.add(lNext);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"[Ljava/lang/Thread;", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        h.instructions.add(new IincInsnNode(2, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lFor));
        h.instructions.add(lEnd);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"[Ljava/lang/Thread;", Opcodes.INTEGER}, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDoneInt));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "interrupt", "()V", false));
        h.instructions.add(lDoneInt);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"[Ljava/lang/Thread;", Opcodes.INTEGER}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return writeAndVerify(cn);
    }

    private static byte[] patchLithiumItemStackMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "beforeChangeCount", "(ILorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 1) {
                AbstractInsnNode nxt = nextReal(v);
                if (nxt instanceof JumpInsnNode j) {
                    if (j.getOpcode() == Opcodes.IFGT) { already++; return data; }
                    if (j.getOpcode() == Opcodes.IFNE) {
                        pending++;
                        if (checkOnly) return data;
                        j.setOpcode(Opcodes.IFGT);
                        return writeAndVerify(cn);
                    }
                }
            }
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: missing count==0 check in ItemStackMixin.beforeChangeCount");
    }

    private static byte[] patchLithiumLevelChunkTicks(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "fixMissingType2Index", "(Ljava/lang/Object;)I");
        MethodInsnNode sizeCall = null, putCall = null;
        JumpInsnNode checkJump = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "size".equals(mi.name)) sizeCall = mi;
            else if (n instanceof MethodInsnNode mi && "put".equals(mi.name)) putCall = mi;
            else if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPLT) checkJump = j;
        }
        if (sizeCall == null || putCall == null || checkJump == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected fixMissingType2Index");
        }
        // Already fixed if checkJump appears before putCall
        if (m.instructions.indexOf(checkJump) < m.instructions.indexOf(putCall)) {
            boolean rep = repairErasedFrames(cn, m);
            if (!rep) { already++; return data; }
            pending++;
            if (checkOnly) return data;
            return writeAndVerify(cn);
        }
        pending++;
        if (checkOnly) return data;
        // Move the `if (typeIndex >= 4096) throw ISE` block immediately after ASTORE cloned (local 2)
        AbstractInsnNode iloadIdx = prevReal(prevReal(checkJump)); // ILOAD 1; SIPUSH 4096; IF_ICMPLT lOk
        AbstractInsnNode athrow = null;
        for (AbstractInsnNode n = checkJump.getNext(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ATHROW) { athrow = n; break; }
        }
        if (athrow == null || !(iloadIdx instanceof VarInsnNode)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing ISE throw block in fixMissingType2Index");
        }
        // Insert a check before `put`: `aload 2; invokevirtual size(); dup; istore 1; sipush 4096; if_icmplt lOk2; new ISE...athrow; lOk2:`
        // Simplest: just insert `aload 2; invokevirtual size(); sipush 4096; if_icmplt lOk2; new ISE; dup; ldc msg; invokespecial <init>; athrow; lOk2:` before `aload 2; aload 0`
        String msg = null;
        for (AbstractInsnNode n = checkJump.getNext(); n != athrow; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && l.cst instanceof String s) msg = s;
        }
        AbstractInsnNode putStart = prevReal(prevReal(prevReal(sizeCall))); // aload 2; aload 0; aload 2; invokevirtual size
        Object[] locals = computeFrameLocals(cn, m, putStart);
        LabelNode lOk2 = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/objects/Reference2IntOpenHashMap", "size", "()I", false));
        pre.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
        pre.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lOk2));
        pre.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
        pre.add(new InsnNode(Opcodes.DUP));
        pre.add(new LdcInsnNode(msg != null ? msg : "Lithium Tick Scheduler assumes at most 4096 block types!"));
        pre.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
        pre.add(new InsnNode(Opcodes.ATHROW));
        pre.add(lOk2);
        pre.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        m.instructions.insertBefore(putStart, pre);
        // Remove the old post-put check block (up to and including athrow)
        List<AbstractInsnNode> rem = new ArrayList<>();
        for (AbstractInsnNode d = iloadIdx; d != null; d = d.getNext()) {
            rem.add(d);
            if (d == athrow) break;
        }
        for (AbstractInsnNode d : rem) m.instructions.remove(d);
        return writeAndVerify(cn);
    }

    private static byte[] patchLithiumPistonMoving(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "skipVoxelShapeUnion", null);
        MethodInsnNode getIdx = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getIndexForMergedShape".equals(mi.name)) {
                getIdx = mi;
                break;
            }
        }
        if (getIdx == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing getIndexForMergedShape");
        AbstractInsnNode st = nextReal(getIdx);
        if (!(st instanceof VarInsnNode vst && vst.getOpcode() == Opcodes.ISTORE)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected ISTORE after getIndexForMergedShape");
        }
        AbstractInsnNode nxt = nextReal(st);
        if (nxt instanceof VarInsnNode vl && vl.getOpcode() == Opcodes.ILOAD && vl.var == vst.var
                && nextReal(vl) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFLT) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = m.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) { ret = n; break; }
        }
        if (ret == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing RETURN in skipVoxelShapeUnion");
        LabelNode lRet = ensureLabelWithFrame(cn, m, ret);
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ILOAD, vst.var));
        guard.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        guard.add(new VarInsnNode(Opcodes.ILOAD, vst.var));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "PISTON_BASE_WITH_MOVING_HEAD_SHAPES", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        guard.add(new InsnNode(Opcodes.ARRAYLENGTH));
        guard.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        m.instructions.insert(st, guard);
        return writeAndVerify(cn);
    }

    private static byte[] patchLithiumSculkWake(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "wakeupIfLoadedWithData", null);
        if (hasCall(m, "net/minecraft/world/level/gameevent/vibrations/VibrationSystem$Data", "getCurrentVibration")) {
            already++;
            return data;
        }
        pending++;
        if (checkOnly) return data;
        LabelNode lNext = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "vibrationData", "Lnet/minecraft/world/level/gameevent/vibrations/VibrationSystem$Data;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/gameevent/vibrations/VibrationSystem$Data",
                "getCurrentVibration", "()Lnet/minecraft/world/level/gameevent/vibrations/VibrationInfo;", false));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/caffeinemc/mods/lithium/common/block/entity/SleepingBlockEntity",
                "lithium$stopSleeping", "()V", true));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lNext);
        guard.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[]{cn.name, "net/minecraft/world/level/storage/ValueInput", "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"}, 0, new Object[0]));
        m.instructions.insert(guard);
        return writeAndVerify(cn);
    }

    private static byte[] patchLithiumSensorHelper(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode mDis = findMethod(cn, "disableSensor", null);
        MethodNode mEn = findMethod(cn, "enableSensor", "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/entity/ai/sensing/SensorType;Z)V");
        boolean disDone = false, enDone = false;
        for (AbstractInsnNode n = mDis.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.LCMP) { disDone = true; break; }
        }
        for (AbstractInsnNode n = mEn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.LCONST_0) {
                AbstractInsnNode p = nextReal(n);
                if (p != null && p.getOpcode() == Opcodes.LCMP) { enDone = true; break; }
            }
        }
        if (disDone && enDone) {
            boolean rep = repairErasedFrames(cn, mDis) | repairErasedFrames(cn, mEn);
            if (!rep) { already++; return data; }
            pending++;
            if (checkOnly) return data;
            return writeAndVerify(cn);
        }
        pending++;
        if (checkOnly) return data;
        if (!disDone) {
            MethodInsnNode getInt = null;
            for (AbstractInsnNode n = mDis.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "getSenseInterval".equals(mi.name)) { getInt = mi; break; }
            }
            if (getInt == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing getSenseInterval in disableSensor");
            AbstractInsnNode stInt = nextReal(getInt); // ISTORE senseInterval
            VarInsnNode vInt = (VarInsnNode) stInt;
            MethodInsnNode getTime = null;
            for (AbstractInsnNode n = mDis.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "getTimeToTick".equals(mi.name)) { getTime = mi; break; }
            }
            VarInsnNode vTime = (VarInsnNode) nextReal(getTime); // LSTORE lastSenseTime
            AbstractInsnNode ret = null;
            for (AbstractInsnNode n = mDis.instructions.getLast(); n != null; n = n.getPrevious()) {
                if (n.getOpcode() == Opcodes.RETURN) { ret = n; break; }
            }
            LabelNode lRet = ensureLabelWithFrame(cn, mDis, ret);
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ILOAD, vInt.var));
            g.add(new JumpInsnNode(Opcodes.IFLE, lRet));
            g.add(new VarInsnNode(Opcodes.LLOAD, vTime.var));
            g.add(new VarInsnNode(Opcodes.ILOAD, vInt.var));
            g.add(new InsnNode(Opcodes.I2L));
            g.add(new InsnNode(Opcodes.LCMP));
            g.add(new JumpInsnNode(Opcodes.IFGT, lRet));
            mDis.instructions.insert(stInt, g);
        }
        if (!enDone) {
            MethodInsnNode getTime = null;
            for (AbstractInsnNode n = mEn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "getTimeToTick".equals(mi.name)) { getTime = mi; break; }
            }
            AbstractInsnNode stTime = nextReal(getTime);
            VarInsnNode vTime = (VarInsnNode) stTime;
            Object[] locals = computeFrameLocals(cn, mEn, nextReal(stTime));
            LabelNode lOk = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.LLOAD, vTime.var));
            g.add(new InsnNode(Opcodes.LCONST_0));
            g.add(new InsnNode(Opcodes.LCMP));
            g.add(new JumpInsnNode(Opcodes.IFGE, lOk));
            g.add(new InsnNode(Opcodes.LCONST_0));
            g.add(new VarInsnNode(Opcodes.LSTORE, vTime.var));
            g.add(lOk);
            g.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            mEn.instructions.insert(stTime, g);
        }
        return writeAndVerify(cn);
    }

    // ==================== SERVERCORE ====================
    private static byte[] patchServerCoreActivationRange(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "activateEntities", null);
        String cfgOwner = "me/wesley1808/servercore/common/config/data/activation_range/ActivationRangeConfig";
        String typeOwner = "me/wesley1808/servercore/common/config/data/activation_range/ActivationType";
        String defDesc = "()L" + typeOwner + ";";
        MethodInsnNode existingDef = null;
        MethodInsnNode existingRange = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && cfgOwner.equals(mi.owner) && "defaultActivationType".equals(mi.name)) {
                existingDef = mi;
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof MethodInsnNode mi2 && "activationRange".equals(mi2.name) && "()I".equals(mi2.desc)) {
                    existingRange = mi2;
                }
                break;
            }
        }
        if (existingDef != null) {
            boolean exactOk = existingDef.getOpcode() == Opcodes.INVOKEINTERFACE && existingDef.itf
                    && defDesc.equals(existingDef.desc)
                    && existingRange != null
                    && existingRange.getOpcode() == Opcodes.INVOKEINTERFACE && existingRange.itf
                    && typeOwner.equals(existingRange.owner);
            if (exactOk) {
                already++;
                return data;
            }
            if (existingRange == null) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: missing activationRange() after defaultActivationType()");
            }
            pending++;
            if (checkOnly) return data;
            existingDef.setOpcode(Opcodes.INVOKEINTERFACE);
            existingDef.desc = defDesc;
            existingDef.itf = true;
            existingRange.setOpcode(Opcodes.INVOKEINTERFACE);
            existingRange.owner = typeOwner;
            existingRange.itf = true;
            return writeAndVerify(cn);
        }
        LdcInsnNode minVal = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && Integer.valueOf(Integer.MIN_VALUE).equals(l.cst)) { minVal = l; break; }
        }
        if (minVal == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing Integer.MIN_VALUE in ActivationRange.activateEntities");
        pending++;
        if (checkOnly) return data;
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 2)); // ActivationRangeConfig config
        repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, cfgOwner, "defaultActivationType", defDesc, true));
        repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, typeOwner, "activationRange", "()I", true));
        m.instructions.insertBefore(minVal, repl);
        m.instructions.remove(minVal);
        return writeAndVerify(cn);
    }

    private static byte[] patchServerCoreDynamicManager(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        if (hasMethod(cn, "oalgo$applyClientDistance", "(Lnet/minecraft/client/OptionInstance;I)V")) {
            MethodNode existing = findMethod(cn, "oalgo$applyClientDistance", "(Lnet/minecraft/client/OptionInstance;I)V");
            MethodInsnNode badClamp = null;
            for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner)
                        && "clamp".equals(mi.name) && "(III)I".equals(mi.desc)) {
                    badClamp = mi;
                    break;
                }
            }
            if (badClamp == null) {
                already++;
                return data;
            }
            pending++;
            if (checkOnly) return data;
            // JDK 25 only provides Math.clamp(long, int, int) -> widen dist (local 1) with I2L.
            VarInsnNode distLoad = null;
            for (AbstractInsnNode n = badClamp.getPrevious(); n != null; n = n.getPrevious()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 1) {
                    distLoad = vi;
                    break;
                }
            }
            if (distLoad == null) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: missing ILOAD 1 before Math.clamp(III)I");
            }
            existing.instructions.insert(distLoad, new InsnNode(Opcodes.I2L));
            badClamp.desc = "(JII)I";
            return writeAndVerify(cn);
        }
        pending++;
        if (checkOnly) return data;
        Handle bsm = new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false);
        String[] methods = {"modifyViewDistance", "modifySimulationDistance"};
        String[] optNames = {"renderDistance", "simulationDistance"};
        String[] schedNames = {"oalgo$scheduleClientView", "oalgo$scheduleClientSim"};
        String[] lamNames = {"oalgo$lamView", "oalgo$lamSim"};

        // Helper: oalgo$applyClientDistance(OptionInstance opt, int dist)
        MethodNode apply = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$applyClientDistance",
                "(Lnet/minecraft/client/OptionInstance;I)V", null, null);
        LabelNode lSet = new LabelNode();
        apply.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        apply.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/OptionInstance",
                "values", "()Lnet/minecraft/client/OptionInstance$ValueSet;", false));
        apply.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        apply.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        apply.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/client/OptionInstance$IntRangeBase"));
        apply.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSet));
        apply.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        apply.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/OptionInstance$IntRangeBase"));
        apply.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        apply.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        apply.instructions.add(new InsnNode(Opcodes.I2L));
        apply.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        apply.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/client/OptionInstance$IntRangeBase", "minInclusive", "()I", true));
        apply.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        apply.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/client/OptionInstance$IntRangeBase", "maxInclusive", "()I", true));
        apply.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false));
        apply.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        apply.instructions.add(lSet);
        apply.instructions.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[]{"net/minecraft/client/OptionInstance", Opcodes.INTEGER, "net/minecraft/client/OptionInstance$ValueSet"}, 0, new Object[0]));
        apply.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        apply.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        apply.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        apply.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/OptionInstance", "set", "(Ljava/lang/Object;)V", false));
        apply.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(apply);

        for (int k = 0; k < 2; k++) {
            MethodNode lam = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, lamNames[k], "(I)V", null, null);
            lam.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
            lam.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "options", "Lnet/minecraft/client/Options;"));
            lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Options", optNames[k], "()Lnet/minecraft/client/OptionInstance;", false));
            lam.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
            lam.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$applyClientDistance", "(Lnet/minecraft/client/OptionInstance;I)V", false));
            lam.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(lam);

            MethodNode sch = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, schedNames[k], "(I)V", null, null);
            sch.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
            sch.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
            sch.instructions.add(new InvokeDynamicInsnNode("run", "(I)Ljava/lang/Runnable;", bsm,
                    Type.getType("()V"),
                    new Handle(Opcodes.H_INVOKESTATIC, cn.name, lamNames[k], "(I)V", false),
                    Type.getType("()V")));
            sch.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "execute", "(Ljava/lang/Runnable;)V", false));
            sch.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(sch);

            MethodNode m = findMethod(cn, methods[k], "(I)V");
            MethodInsnNode mcGet = null, optSet = null;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "net/minecraft/client/Minecraft".equals(mi.owner) && "getInstance".equals(mi.name)) mcGet = mi;
                if (n instanceof MethodInsnNode mi && "net/minecraft/client/OptionInstance".equals(mi.owner) && "set".equals(mi.name)) optSet = mi;
            }
            if (mcGet == null || optSet == null) throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected " + methods[k]);
            List<AbstractInsnNode> rem = new ArrayList<>();
            for (AbstractInsnNode d = mcGet; d != null; d = d.getNext()) { rem.add(d); if (d == optSet) break; }
            InsnList call = new InsnList();
            call.add(new VarInsnNode(Opcodes.ILOAD, 1));
            call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, schedNames[k], "(I)V", false));
            m.instructions.insertBefore(mcGet, call);
            for (AbstractInsnNode d : rem) m.instructions.remove(d);
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchServerCoreStatisticsCommand(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode mParse = findMethod(cn, "parseCommand", "(Ljava/lang/String;)Ljava/lang/String;");
        MethodNode mFoot = findMethod(cn, "createFooter", null);
        boolean parseDone = false;
        LdcInsnNode ldcPat = null, ldcRep = null;
        for (AbstractInsnNode n = mParse.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l) {
                if ("\\s+\\d+$".equals(l.cst)) parseDone = true;
                else if ("\\b\\d+\\b".equals(l.cst)) ldcPat = l;
                else if ("%page_nr%".equals(l.cst) && ldcPat != null && ldcRep == null) ldcRep = l;
            }
        }
        // Check if nextPage.withStyle is guarded by page < pageCount (IF_ICMPGE)
        boolean footDone = false;
        int icmpgeCount = 0;
        for (AbstractInsnNode n = mFoot.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IF_ICMPGE) { icmpgeCount++; footDone = true; }
        }
        if (parseDone && footDone) {
            boolean rep = repairErasedFrames(cn, mFoot);
            if (!rep) { already++; return data; }
            pending++;
            if (checkOnly) return data;
            return writeAndVerify(cn);
        }
        pending++;
        if (checkOnly) return data;
        if (!parseDone) {
            if (ldcPat == null || ldcRep == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing regex in parseCommand");
            ldcPat.cst = "\\s+\\d+$";
            ldcRep.cst = " %page_nr%";
        }
        if (!footDone) {
            // Find the 2nd MutableComponent.withStyle(UnaryOperator) (first is prevPage, second is nextPage)
            List<MethodInsnNode> withStyles = new ArrayList<>();
            for (AbstractInsnNode n = mFoot.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "withStyle".equals(mi.name) && "(Ljava/util/function/UnaryOperator;)Lnet/minecraft/network/chat/MutableComponent;".equals(mi.desc)) {
                    withStyles.add(mi);
                }
            }
            if (withStyles.size() != 2) throw new IllegalStateException("PRECONDITION_MISMATCH: expected 2 withStyle calls in createFooter, got " + withStyles.size());
            MethodInsnNode nextStyle = withStyles.get(1);
            AbstractInsnNode startStmt = prevReal(prevReal(prevReal(nextStyle))); // aload nextPage; aload cmd; iload page; invokedynamic -> wait, scan back to aload nextPage
            // Walk back until we hit ASTORE of nextPage right before the statement
            for (AbstractInsnNode p = nextStyle.getPrevious(); p != null; p = p.getPrevious()) {
                if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE) {
                    startStmt = nextReal(p);
                    break;
                }
            }
            AbstractInsnNode afterPop = nextReal(nextStyle);
            if (afterPop != null && afterPop.getOpcode() == Opcodes.POP) afterPop = afterPop.getNext();
            else afterPop = nextStyle.getNext();
            Object[] locals = computeFrameLocals(cn, mFoot, startStmt);
            LabelNode lSkip = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ILOAD, 1)); // page
            g.add(new VarInsnNode(Opcodes.ILOAD, 2)); // pageCount
            g.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSkip));
            mFoot.instructions.insertBefore(startStmt, g);
            InsnList end = new InsnList();
            end.add(lSkip);
            end.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            mFoot.instructions.insertBefore(afterPop, end);
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchServerCoreBeeMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "servercore$inactiveTick", "()V");
        if (hasCall(m, "net/minecraft/world/level/Level", "getGameTime")) { already++; return data; }
        pending++;
        if (checkOnly) return data;
        MethodInsnNode fullTick = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "servercore$getFullTickCount".equals(mi.name)) { fullTick = mi; break; }
        }
        if (fullTick == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing servercore$getFullTickCount in BeeMixin");
        AbstractInsnNode b20 = nextReal(fullTick);
        AbstractInsnNode irem = nextReal(b20);
        if (!(b20 instanceof IntInsnNode ii && ii.operand == 20 && irem.getOpcode() == Opcodes.IREM)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected % 20 in BeeMixin");
        }
        InsnList repl = new InsnList();
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level", "()Lnet/minecraft/world/level/Level;", false));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getGameTime", "()J", false));
        repl.add(new LdcInsnNode(Long.valueOf(20L)));
        repl.add(new InsnNode(Opcodes.LREM));
        repl.add(new InsnNode(Opcodes.LCONST_0));
        repl.add(new InsnNode(Opcodes.LCMP));
        m.instructions.insertBefore(fullTick, repl);
        m.instructions.remove(fullTick);
        m.instructions.remove(b20);
        m.instructions.remove(irem);
        return writeAndVerify(cn);
    }

    private static byte[] patchServerCoreChunkCacheMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "servercore$cacheBlockTickingChunks$notTheCauseOfTickLag", null);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "net/minecraft/world/level/chunk/LevelChunk".equals(fi.owner) && "loaded".equals(fi.name)) {
                already++;
                return data;
            }
        }
        pending++;
        if (checkOnly) return data;
        MethodInsnNode accept = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/function/Consumer".equals(mi.owner) && "accept".equals(mi.name)) { accept = mi; break; }
        }
        if (accept == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing Consumer.accept in ServerChunkCacheMixin");
        AbstractInsnNode chunkLoad = prevReal(accept);
        AbstractInsnNode consLoad = prevReal(chunkLoad);
        if (!(chunkLoad instanceof VarInsnNode vc && vc.getOpcode() == Opcodes.ALOAD)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected ALOAD chunk before Consumer.accept");
        }
        AbstractInsnNode prevJump = prevReal(consLoad);
        if (!(prevJump instanceof JumpInsnNode pj && pj.getOpcode() == Opcodes.IFEQ)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected IFEQ before consumer load in ServerChunkCacheMixin");
        }
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, vc.var));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/level/chunk/LevelChunk", "loaded", "Z"));
        g.add(new JumpInsnNode(Opcodes.IFEQ, pj.label));
        m.instructions.insertBefore(consLoad, g);
        return writeAndVerify(cn);
    }

    // ==================== SPARK ====================
    private static byte[] patchSparkInsertDataTask(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "run", "()V");
        MethodInsnNode getName = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/management/ThreadInfo".equals(mi.owner) && "getThreadName".equals(mi.name)) {
                getName = mi;
                break;
            }
        }
        if (getName == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing ThreadInfo.getThreadName");
        AbstractInsnNode loadTi = prevReal(getName);
        if (!(loadTi instanceof VarInsnNode vti && vti.getOpcode() == Opcodes.ALOAD)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected ALOAD threadInfo");
        }
        AbstractInsnNode before = prevReal(loadTi);
        if (before instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) { already++; return data; }
        pending++;
        if (checkOnly) return data;
        // Find the existing IFNULL jump target on getThreadName() != null (loop continue label)
        JumpInsnNode nameNullJump = (JumpInsnNode) nextReal(getName);
        if (nameNullJump.getOpcode() != Opcodes.IFNULL) throw new IllegalStateException("PRECONDITION_MISMATCH: expected IFNULL after getThreadName");
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, vti.var));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, nameNullJump.label));
        m.instructions.insertBefore(loadTi, guard);
        return writeAndVerify(cn);
    }

    private static byte[] patchSparkMetricSeries(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "record", "(JLjava/lang/Object;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && cn.name.equals(fi.owner) && "newestTimestamp".equals(fi.name)) {
                boolean rep = repairErasedFrames(cn, m);
                if (!rep) { already++; return data; }
                pending++;
                if (checkOnly) return data;
                return writeAndVerify(cn);
            }
        }
        pending++;
        if (checkOnly) return data;
        // Find `this.lock.lock();` and the `this.prune(...)` call right after it
        MethodInsnNode lockCall = null, pruneCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "lock".equals(mi.name) && lockCall == null) lockCall = mi;
            else if (n instanceof MethodInsnNode mi && "prune".equals(mi.name) && pruneCall == null) pruneCall = mi;
        }
        if (lockCall == null || pruneCall == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing lock/prune in MetricSeries.record");
        // Find the label right after `putfield newestTimestamp` (where unlock(); return; runs)
        AbstractInsnNode afterPrune = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "unlock".equals(mi.name)) {
                afterPrune = prevReal(prevReal(mi)); // ALOAD 0; GETFIELD lock; INVOKEVIRTUAL unlock
                break;
            }
        }
        if (afterPrune == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing unlock in MetricSeries.record");
        LabelNode lUnlock = new LabelNode();
        Object[] unlockLocals = computeFrameLocals(cn, m, afterPrune);
        InsnList ul = new InsnList();
        ul.add(lUnlock);
        ul.add(new FrameNode(Opcodes.F_NEW, unlockLocals.length, unlockLocals, 0, new Object[0]));
        m.instructions.insertBefore(afterPrune, ul);
        // First instruction inside try block is immediately after lock.lock()
        AbstractInsnNode tryStart = nextReal(lockCall);
        if (tryStart == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing insn after lock()");
        Object[] locals = computeFrameLocals(cn, m, tryStart);
        LabelNode lCont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "size", "I"));
        g.add(new JumpInsnNode(Opcodes.IFLE, lCont));
        g.add(new VarInsnNode(Opcodes.LLOAD, 1));
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "newestTimestamp", "J"));
        g.add(new InsnNode(Opcodes.LCMP));
        g.add(new JumpInsnNode(Opcodes.IFLT, lUnlock));
        g.add(lCont);
        g.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        m.instructions.insertBefore(tryStart, g);
        return writeAndVerify(cn);
    }

    private static byte[] patchSparkSamplerModule(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode lam = findMethod(cn, "lambda$profilerStart$1", null);
        String newDesc = "(Lme/lucko/spark/common/SparkPlatform;Lme/lucko/spark/common/sampler/Sampler;Lme/lucko/spark/common/sampler/Sampler;Ljava/lang/Throwable;)V";
        if (newDesc.equals(lam.desc)) { already++; return data; }
        pending++;
        if (checkOnly) return data;
        lam.desc = newDesc;
        // Also find the InvokeDynamicInsnNode in profilerStart targeting lambda$profilerStart$1
        MethodNode m = findMethod(cn, "profilerStart", null);
        boolean updated = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode id && id.bsmArgs != null && id.bsmArgs.length >= 2
                    && id.bsmArgs[1] instanceof Handle h && "lambda$profilerStart$1".equals(h.getName())) {
                // Previous real insn loads `platform` (aload 1); before that `aload 21; invokeinterface getFuture()`
                AbstractInsnNode pPlat = prevReal(id);
                AbstractInsnNode pWhen = prevReal(pPlat); // getFuture
                AbstractInsnNode pSamp = prevReal(pWhen); // aload 21 (sampler)
                if (!(pSamp instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ALOAD)) {
                    throw new IllegalStateException("PRECONDITION_MISMATCH: expected ALOAD sampler before getFuture");
                }
                m.instructions.insertBefore(id, new VarInsnNode(Opcodes.ALOAD, vs.var));
                id.desc = "(Lme/lucko/spark/common/SparkPlatform;Lme/lucko/spark/common/sampler/Sampler;)Ljava/util/function/BiConsumer;";
                id.bsmArgs[1] = new Handle(h.getTag(), h.getOwner(), h.getName(), newDesc, h.isInterface());
                updated = true;
                break;
            }
        }
        if (!updated) throw new IllegalStateException("PRECONDITION_MISMATCH: missing InvokeDynamic lambda$profilerStart$1");
        return writeAndVerify(cn);
    }

    private static byte[] patchSparkAsyncSampler(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "stop", "(Z)V");
        // Check if currentJob is already null-guarded right after monitorenter
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && "currentJob".equals(fi.name)) {
                AbstractInsnNode p = nextReal(fi);
                if (p instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                    boolean rep = repairErasedFrames(cn, m);
                    if (!rep) { already++; return data; }
                    pending++;
                    if (checkOnly) return data;
                    return writeAndVerify(cn);
                }
                break;
            }
        }
        pending++;
        if (checkOnly) return data;
        AbstractInsnNode monEnter = null, monExit = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.MONITORENTER && monEnter == null) monEnter = n;
            else if (n.getOpcode() == Opcodes.MONITOREXIT && monEnter != null) { monExit = n; break; }
        }
        if (monEnter == null || monExit == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing synchronized block in AsyncSampler.stop");
        AbstractInsnNode firstInSync = nextReal(monEnter);
        // Find ALOAD lock before MONITOREXIT
        AbstractInsnNode beforeExit = prevReal(monExit);
        Object[] exitLocals = computeFrameLocals(cn, m, beforeExit);
        LabelNode lSkip = new LabelNode();
        InsnList sl = new InsnList();
        sl.add(lSkip);
        sl.add(new FrameNode(Opcodes.F_NEW, exitLocals.length, exitLocals, 0, new Object[0]));
        m.instructions.insertBefore(beforeExit, sl);
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "currentJob", "Lme/lucko/spark/common/sampler/async/AsyncProfilerJob;"));
        g.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
        m.instructions.insertBefore(firstInSync, g);
        return writeAndVerify(cn);
    }

    private static byte[] patchSparkJavaSampler(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "stop", "(Z)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && "task".equals(fi.name)) {
                AbstractInsnNode p = nextReal(fi);
                if (p instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) { already++; return data; }
                pending++;
                if (checkOnly) return data;
                AbstractInsnNode start = prevReal(fi); // ALOAD 0
                AbstractInsnNode cancel = nextReal(nextReal(fi)); // ICONST_0; INVOKEINTERFACE cancel
                if (!(cancel instanceof MethodInsnNode mi && "cancel".equals(mi.name))) {
                    throw new IllegalStateException("PRECONDITION_MISMATCH: expected task.cancel in JavaSampler.stop");
                }
                AbstractInsnNode after = nextReal(cancel);
                if (after.getOpcode() == Opcodes.POP) after = after.getNext();
                else after = cancel.getNext();
                LabelNode lSkip = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "task", "Ljava/util/concurrent/ScheduledFuture;"));
                g.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
                m.instructions.insertBefore(start, g);
                InsnList end = new InsnList();
                end.add(lSkip);
                end.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, Opcodes.INTEGER}, 0, new Object[0]));
                m.instructions.insertBefore(after, end);
                return writeAndVerify(cn);
            }
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: missing this.task in JavaSampler.stop");
    }

    private static byte[] patchSparkBytebinClient(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        if (hasMethod(cn, "oalgo$closeQuietly", "(Ljava/net/HttpURLConnection;)V")) {
            MethodNode oldH = findMethod(cn, "oalgo$closeQuietly", "(Ljava/net/HttpURLConnection;)V");
            boolean badJump = false;
            for (AbstractInsnNode n = oldH.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                    boolean hasF = false;
                    for (AbstractInsnNode q = j.label.getNext(); q != null && q.getOpcode() < 0; q = q.getNext()) {
                        if (q instanceof FrameNode) { hasF = true; break; }
                    }
                    if (!hasF) { badJump = true; break; }
                }
            }
            if (!badJump) { already++; return data; }
            pending++;
            if (checkOnly) return data;
            for (AbstractInsnNode n = oldH.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                    for (AbstractInsnNode q = j.label.getNext(); q != null; q = q.getNext()) {
                        if (q instanceof JumpInsnNode g && g.getOpcode() == Opcodes.GOTO) {
                            j.label = g.label;
                            break;
                        }
                    }
                }
            }
            return writeAndVerify(cn);
        }
        pending++;
        if (checkOnly) return data;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$closeQuietly", "(Ljava/net/HttpURLConnection;)V", null, null);
        LabelNode l1s = new LabelNode(), l1e = new LabelNode(), l1c = new LabelNode(), l1n = new LabelNode();
        LabelNode l2s = new LabelNode(), l2e = new LabelNode(), l2c = new LabelNode(), l2n = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(l1s, l1e, l1c, "java/lang/Throwable"));
        h.tryCatchBlocks.add(new TryCatchBlockNode(l2s, l2e, l2c, "java/lang/Throwable"));
        // errorStream
        h.instructions.add(l1s);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/net/HttpURLConnection", "getErrorStream", "()Ljava/io/InputStream;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, l1n));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
        h.instructions.add(l1e);
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, l1n));
        h.instructions.add(l1c);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/net/HttpURLConnection"}, 1, new Object[]{"java/lang/Throwable"}));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(l1n);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/net/HttpURLConnection"}, 0, new Object[0]));
        // inputStream
        h.instructions.add(l2s);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/net/HttpURLConnection", "getInputStream", "()Ljava/io/InputStream;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, l2n));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
        h.instructions.add(l2e);
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, l2n));
        h.instructions.add(l2c);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/net/HttpURLConnection"}, 1, new Object[]{"java/lang/Throwable"}));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(l2n);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/net/HttpURLConnection"}, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/net/HttpURLConnection", "disconnect", "()V", false));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);

        int replaced = 0;
        for (MethodNode m : cn.methods) {
            if (!"postContent".equals(m.name)) continue;
            List<MethodInsnNode> gis = new ArrayList<>();
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/net/HttpURLConnection".equals(mi.owner) && "getInputStream".equals(mi.name)) {
                    gis.add(mi);
                }
            }
            for (MethodInsnNode gi : gis) {
                AbstractInsnNode close = nextReal(gi);
                AbstractInsnNode ld2 = nextReal(close);
                AbstractInsnNode disc = nextReal(ld2);
                if (close instanceof MethodInsnNode mc && "close".equals(mc.name)
                        && disc instanceof MethodInsnNode md && "disconnect".equals(md.name)) {
                    m.instructions.remove(close);
                    m.instructions.remove(ld2);
                    m.instructions.remove(disc);
                    m.instructions.set(gi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$closeQuietly", "(Ljava/net/HttpURLConnection;)V", false));
                    replaced++;
                }
            }
        }
        if (replaced < 2) throw new IllegalStateException("PRECONDITION_MISMATCH: expected 2 finally close blocks in BytebinClient.postContent, got " + replaced);
        return writeAndVerify(cn);
    }

    private static byte[] patchSparkJfrReader(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "<init>", "(Ljava/nio/channels/SeekableByteChannel;)V");
        if (!m.tryCatchBlocks.isEmpty()) { already++; return data; }
        pending++;
        if (checkOnly) return data;
        AbstractInsnNode putCh = null, ret = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "ch".equals(fi.name)) putCh = n;
            if (n.getOpcode() == Opcodes.RETURN) ret = n;
        }
        if (putCh == null || ret == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing ch/return in JfrReader.<init>");
        LabelNode lS = new LabelNode(), lE = new LabelNode(), lH = new LabelNode();
        LabelNode lCs = new LabelNode(), lCe = new LabelNode(), lCc = new LabelNode(), lRethrow = new LabelNode();
        m.instructions.insert(putCh, lS);
        m.instructions.insertBefore(ret, lE);
        m.tryCatchBlocks.add(new TryCatchBlockNode(lS, lE, lH, "java/lang/Throwable"));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lCs, lCe, lCc, "java/lang/Throwable"));
        InsnList handler = new InsnList();
        handler.add(lH);
        handler.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/nio/channels/SeekableByteChannel"}, 1, new Object[]{"java/lang/Throwable"}));
        handler.add(new VarInsnNode(Opcodes.ASTORE, 2));
        handler.add(lCs);
        handler.add(new VarInsnNode(Opcodes.ALOAD, 1));
        handler.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/channels/SeekableByteChannel", "close", "()V", true));
        handler.add(lCe);
        handler.add(new JumpInsnNode(Opcodes.GOTO, lRethrow));
        handler.add(lCc);
        handler.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "java/nio/channels/SeekableByteChannel", "java/lang/Throwable"}, 1, new Object[]{"java/lang/Throwable"}));
        handler.add(new InsnNode(Opcodes.POP));
        handler.add(lRethrow);
        handler.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "java/nio/channels/SeekableByteChannel", "java/lang/Throwable"}, 0, new Object[0]));
        handler.add(new VarInsnNode(Opcodes.ALOAD, 2));
        handler.add(new InsnNode(Opcodes.ATHROW));
        m.instructions.add(handler);
        return writeAndVerify(cn);
    }

    private static byte[] patchSparkSyncDf(byte[] data, boolean checkOnly, String dfOwner, boolean addHelpers) {
        ClassNode cn = read(data);
        String fd = "oalgo$format", fl = "oalgo$formatLong";
        boolean hasHelpers = hasMethod(cn, fd, "(D)Ljava/lang/String;");
        int hit = 0;
        for (MethodNode m : cn.methods) {
            if (fd.equals(m.name) || fl.equals(m.name)) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/text/DecimalFormat".equals(mi.owner) && "format".equals(mi.name)) hit++;
            }
        }
        if (hit == 0 && (!addHelpers || hasHelpers)) { already++; return data; }
        pending++;
        if (checkOnly) return data;
        if (addHelpers && !hasHelpers) {
            for (String[] spec : new String[][]{{fd, "(D)Ljava/lang/String;", "DLOAD"}, {fl, "(J)Ljava/lang/String;", "LLOAD"}}) {
                MethodNode h = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED, spec[0], spec[1], null, null);
                h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, dfOwner, "DF", "Ljava/text/DecimalFormat;"));
                h.instructions.add(new VarInsnNode("DLOAD".equals(spec[2]) ? Opcodes.DLOAD : Opcodes.LLOAD, 0));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/text/DecimalFormat", "format", spec[1], false));
                h.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(h);
            }
        }
        for (MethodNode m : cn.methods) {
            if (fd.equals(m.name) || fl.equals(m.name)) continue;
            List<MethodInsnNode> fmts = new ArrayList<>();
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/text/DecimalFormat".equals(mi.owner) && "format".equals(mi.name)) fmts.add(mi);
            }
            for (MethodInsnNode fmt : fmts) {
                // Find preceding GETSTATIC DF or INVOKESTATIC access$000
                AbstractInsnNode dfLoad = null;
                for (AbstractInsnNode p = prevReal(fmt); p != null; p = prevReal(p)) {
                    if ((p instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && "DF".equals(fi.name))
                            || (p instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC && "access$000".equals(mi.name))) {
                        dfLoad = p;
                        break;
                    }
                }
                if (dfLoad == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing DF load before DecimalFormat.format in " + cn.name + "." + m.name);
                m.instructions.remove(dfLoad);
                String targetName = "(J)Ljava/lang/String;".equals(fmt.desc) ? fl : fd;
                m.instructions.set(fmt, new MethodInsnNode(Opcodes.INVOKESTATIC, dfOwner, targetName, fmt.desc, false));
            }
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchSparkGcMonitor(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "<init>", "()V");
        if (hasCall(m, "java/util/concurrent/CopyOnWriteArrayList", "<init>")) { already++; return data; }
        pending++;
        if (checkOnly) return data;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "listeners".equals(fi.name)) {
                AbstractInsnNode inv = prevReal(fi);
                AbstractInsnNode dup = prevReal(inv);
                AbstractInsnNode nw = prevReal(dup);
                if (nw instanceof TypeInsnNode tn && "java/util/ArrayList".equals(tn.desc)
                        && inv instanceof MethodInsnNode mi && "java/util/ArrayList".equals(mi.owner)) {
                    tn.desc = "java/util/concurrent/CopyOnWriteArrayList";
                    mi.owner = "java/util/concurrent/CopyOnWriteArrayList";
                    return writeAndVerify(cn);
                }
            }
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: missing ArrayList listeners init in GarbageCollectionMonitor");
    }

    private static byte[] patchSparkStatisticFormatter(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        if (hasMethod(cn, "oalgo$repeat", "(Ljava/lang/String;I)Ljava/lang/String;")) { already++; return data; }
        pending++;
        if (checkOnly) return data;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$repeat", "(Ljava/lang/String;I)Ljava/lang/String;", null, null);
        LabelNode lOk = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFGT, lOk));
        h.instructions.add(new LdcInsnNode(""));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lOk);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", Opcodes.INTEGER}, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/base/Strings", "repeat", "(Ljava/lang/String;I)Ljava/lang/String;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        int replaced = 0;
        for (MethodNode m : cn.methods) {
            if ("oalgo$repeat".equals(m.name)) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "com/google/common/base/Strings".equals(mi.owner) && "repeat".equals(mi.name)) {
                    mi.owner = cn.name;
                    mi.name = "oalgo$repeat";
                    replaced++;
                }
            }
        }
        if (replaced < 1) throw new IllegalStateException("PRECONDITION_MISMATCH: missing Strings.repeat in StatisticFormatter");
        return writeAndVerify(cn);
    }

    private static byte[] patchSparkCommandSender(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "getName", "()Ljava/lang/String;");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getEntity".equals(mi.name)) {
                AbstractInsnNode j = nextReal(mi);
                if (j instanceof JumpInsnNode ji) {
                    if (ji.getOpcode() == Opcodes.IFNONNULL) { already++; return data; }
                    if (ji.getOpcode() == Opcodes.IFNULL) {
                        pending++;
                        if (checkOnly) return data;
                        ji.setOpcode(Opcodes.IFNONNULL);
                        return writeAndVerify(cn);
                    }
                }
            }
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected MinecraftServerCommandSender.getName");
    }

    private static byte[] patchSparkStaticLogger(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        MethodNode m = findMethod(cn, "setLogger", "(Lme/lucko/spark/common/util/log/Logger;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && "logger".equals(fi.name)) {
                AbstractInsnNode nxt = nextReal(fi);
                if (nxt instanceof FieldInsnNode fi2 && "FALLBACK".equals(fi2.name)) { already++; return data; }
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                    pending++;
                    if (checkOnly) return data;
                    m.instructions.insert(fi, new FieldInsnNode(Opcodes.GETSTATIC, "me/lucko/spark/common/util/log/Logger", "FALLBACK", "Lme/lucko/spark/common/util/log/Logger;"));
                    ji.setOpcode(Opcodes.IF_ACMPNE);
                    return writeAndVerify(cn);
                }
            }
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected SparkStaticLogger.setLogger");
    }

    private static byte[] patchSparkAsyncProfilerAccess(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        if (hasMethod(cn, "oalgo$isLibStdCppError", "(Ljava/lang/Throwable;)Z")) { already++; return data; }
        pending++;
        if (checkOnly) return data;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isLibStdCppError", "(Ljava/lang/Throwable;)Z", null, null);
        LabelNode lFalse = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "getCause", "()Ljava/lang/Throwable;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "getMessage", "()Ljava/lang/String;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new LdcInsnNode("libstdc++"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lFalse);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/Throwable"}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        boolean replaced = false;
        for (MethodNode m : cn.methods) {
            if ("oalgo$isLibStdCppError".equals(m.name)) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode l && "libstdc++".equals(l.cst)) {
                    AbstractInsnNode contains = nextReal(l);
                    AbstractInsnNode getMsg = prevReal(l);
                    AbstractInsnNode getCause = prevReal(getMsg);
                    if (contains instanceof MethodInsnNode mc && "contains".equals(mc.name)
                            && getMsg instanceof MethodInsnNode mm && "getMessage".equals(mm.name)
                            && getCause instanceof MethodInsnNode mg && "getCause".equals(mg.name)) {
                        m.instructions.remove(getCause);
                        m.instructions.remove(getMsg);
                        m.instructions.remove(l);
                        m.instructions.set(contains, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isLibStdCppError", "(Ljava/lang/Throwable;)Z", false));
                        replaced = true;
                        break;
                    }
                }
            }
            if (replaced) break;
        }
        if (!replaced) throw new IllegalStateException("PRECONDITION_MISMATCH: missing libstdc++ check in AsyncProfilerAccess");
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        String target = args[0];
        boolean checkOnly = "check".equals(args[1]);
        Path work = Path.of(args[2]);

        Map<String, byte[]> out = new LinkedHashMap<>();
        switch (target) {
            case "scalablelux" -> {
                String k = "ca/spottedleaf/starlight/mixin/common/world/LevelMixin.class";
                out.put(k, patchScalableLuxLevelMixin(readIn(work, k), checkOnly));
            }
            case "moreculling" -> {
                String k1 = "ca/fxco/moreculling/utils/SpriteUtils.class";
                String k2 = "ca/fxco/moreculling/utils/CullingUtils.class";
                String k3 = "ca/fxco/moreculling/mixin/blockstates/Block_neoforgeDrawSideMixin.class";
                out.put(k1, patchMoreCullingSpriteUtils(readIn(work, k1), checkOnly));
                out.put(k2, patchMoreCullingUtils(readIn(work, k2), checkOnly));
                out.put(k3, patchMoreCullingBlockNfMixin(readIn(work, k3), checkOnly));
            }
            case "perfutils" -> {
                String k1 = "dev/tonimatas/packetfixer/mixins/VarIntMixin.class";
                String k2 = "dev/tonimatas/packetfixer/mixins/VarLongMixin.class";
                String k3 = "dev/tonimatas/packetfixer/util/Config.class";
                String k4 = "de/melanx/simplebackups/compression/ZstdCompression.class";
                String k5 = "de/melanx/simplebackups/merging/ZstdMerger.class";
                String k6 = "de/melanx/simplebackups/compression/CompressionBase.class";
                String k7 = "de/melanx/simplebackups/BackupThread.class";
                String k8 = "de/melanx/simplebackups/BackupChain.class";
                String k9 = "de/melanx/simplebackups/BackupChainManager.class";
                String k10 = "bl4ckscor3/mod/xptome/XPTomeItem.class";
                out.put(k1, patchVarIntMixin(readIn(work, k1), checkOnly, 5, "VarInt too big. Packet Fixer capped at 5 bytes (32-bit int max)."));
                out.put(k2, patchVarIntMixin(readIn(work, k2), checkOnly, 10, "VarLong too big. Packet Fixer capped at 10 bytes (64-bit long max)."));
                out.put(k3, patchPacketFixerConfig(readIn(work, k3), checkOnly));
                out.put(k4, patchZstdCompression(readIn(work, k4), checkOnly));
                out.put(k5, patchZstdMerger(readIn(work, k5), checkOnly));
                out.put(k6, patchCompressionBase(readIn(work, k6), checkOnly));
                out.put(k7, patchBackupThread(readIn(work, k7), checkOnly));
                out.put(k8, patchBackupChain(readIn(work, k8), checkOnly));
                out.put(k9, patchBackupChainManager(readIn(work, k9), checkOnly));
                out.put(k10, patchXPTomeItem(readIn(work, k10), checkOnly));
            }
            case "crashassistant_outer" -> {
                String k1 = "dev/kostromdan/mods/crash_assistant/common_config/loading_utils/JarInJarHelper.class";
                String k2 = "dev/kostromdan/mods/crash_assistant/common_config/utils/ProcessHelperProcessHandleImpl.class";
                String k3 = "dev/kostromdan/mods/crash_assistant/common_config/config/CrashAssistantLocalConfig.class";
                out.put(k1, patchJarInJarHelper(readIn(work, k1), checkOnly));
                out.put(k2, patchProcessHelperImpl(readIn(work, k2), checkOnly));
                out.put(k3, patchLocalConfig(readIn(work, k3), checkOnly));
            }
            case "crashassistant_app" -> {
                String k1 = "dev/kostromdan/mods/crash_assistant/app/utils/gpu/VulkanGPUDetector.class";
                String k2 = "dev/kostromdan/mods/crash_assistant/app/utils/FileUtils.class";
                String k3 = "dev/kostromdan/mods/crash_assistant/app/utils/FileUtils$1.class";
                String k4 = "dev/kostromdan/mods/crash_assistant/app/logs_analyser/crash_reasons/log/ScriptedAnalysis.class";
                String k5 = "dev/kostromdan/mods/crash_assistant/app/logs_analyser/crash_reasons/advanced/ModuleResolution.class";
                String k6 = "dev/kostromdan/mods/crash_assistant/app/utils/UUIDUtils.class";
                String k7 = "dev/kostromdan/mods/crash_assistant/app/class_loading/Boot.class";
                out.put(k1, patchVulkanGPUDetector(readIn(work, k1), checkOnly));
                out.put(k2, patchAppFileUtils(readIn(work, k2), checkOnly));
                out.put(k3, patchAppFileUtilsVisitor(readIn(work, k3), checkOnly));
                out.put(k4, patchScriptedAnalysis(readIn(work, k4), checkOnly));
                out.put(k5, patchModuleResolution(readIn(work, k5), checkOnly));
                out.put(k6, patchUUIDUtils(readIn(work, k6), checkOnly));
                out.put(k7, patchBoot(readIn(work, k7), checkOnly));
            }
            case "lithium" -> {
                String k1 = "net/caffeinemc/mods/lithium/mixin/world/block_entity_ticking/sleeping/hopper/HopperBlockEntityMixin.class";
                String k2 = "net/caffeinemc/mods/lithium/mixin/block/hopper/HopperBlockEntityMixin.class";
                String k3 = "net/caffeinemc/mods/lithium/mixin/ai/non_poi_block_search/RemoveBlockGoalMixin.class";
                String k4 = "net/caffeinemc/mods/lithium/mixin/collections/chunk_tickets/SortedArraySetMixin.class";
                String k5 = "net/caffeinemc/mods/lithium/mixin/collections/entity_filtering/ClassInstanceMultiMapMixin.class";
                String k6 = "net/caffeinemc/mods/lithium/common/shapes/VoxelShapeHelper.class";
                String k7 = "net/caffeinemc/mods/lithium/common/initialization/OalgoParallelBlockInfo.class";
                String k8 = "net/caffeinemc/mods/lithium/mixin/util/item_component_and_count_tracking/ItemStackMixin.class";
                String k9 = "net/caffeinemc/mods/lithium/mixin/world/tick_scheduler/LevelChunkTicksMixin.class";
                String k10 = "net/caffeinemc/mods/lithium/mixin/block/moving_block_shapes/PistonMovingBlockEntityMixin.class";
                String k11 = "net/caffeinemc/mods/lithium/mixin/world/block_entity_ticking/sleeping/sculk_sensor_shrieker/SculkSensorBlockEntityMixin.class";
                String k12 = "net/caffeinemc/mods/lithium/mixin/world/block_entity_ticking/sleeping/sculk_sensor_shrieker/SculkShriekerBlockEntityMixin.class";
                String k13 = "net/caffeinemc/mods/lithium/common/ai/brain/SensorHelper.class";
                out.put(k1, patchLithiumSleepingHopper(readIn(work, k1), checkOnly));
                out.put(k2, patchLithiumHopperCache(readIn(work, k2), checkOnly));
                out.put(k3, patchLithiumRemoveBlockGoal(readIn(work, k3), checkOnly));
                out.put(k4, patchLithiumSortedArraySet(readIn(work, k4), checkOnly));
                out.put(k5, patchLithiumClassInstanceMultiMap(readIn(work, k5), checkOnly));
                out.put(k6, patchLithiumVoxelShapeHelper(readIn(work, k6), checkOnly));
                out.put(k7, patchLithiumOalgoParallelBlockInfo(readIn(work, k7), checkOnly));
                out.put(k8, patchLithiumItemStackMixin(readIn(work, k8), checkOnly));
                out.put(k9, patchLithiumLevelChunkTicks(readIn(work, k9), checkOnly));
                out.put(k10, patchLithiumPistonMoving(readIn(work, k10), checkOnly));
                out.put(k11, patchLithiumSculkWake(readIn(work, k11), checkOnly));
                out.put(k12, patchLithiumSculkWake(readIn(work, k12), checkOnly));
                out.put(k13, patchLithiumSensorHelper(readIn(work, k13), checkOnly));
            }
            case "servercore" -> {
                String k1 = "me/wesley1808/servercore/common/activation_range/ActivationRange.class";
                String k2 = "me/wesley1808/servercore/common/dynamic/DynamicManager.class";
                String k3 = "me/wesley1808/servercore/common/commands/StatisticsCommand.class";
                String k4 = "me/wesley1808/servercore/mixin/features/activation_range/inactive_ticks/BeeMixin.class";
                String k5 = "me/wesley1808/servercore/mixin/optimizations/ticking/chunk/cache/ServerChunkCacheMixin.class";
                out.put(k1, patchServerCoreActivationRange(readIn(work, k1), checkOnly));
                out.put(k2, patchServerCoreDynamicManager(readIn(work, k2), checkOnly));
                out.put(k3, patchServerCoreStatisticsCommand(readIn(work, k3), checkOnly));
                out.put(k4, patchServerCoreBeeMixin(readIn(work, k4), checkOnly));
                out.put(k5, patchServerCoreChunkCacheMixin(readIn(work, k5), checkOnly));
            }
            case "spark" -> {
                String k1 = "me/lucko/spark/common/sampler/java/JavaSampler$InsertDataTask.class";
                String k2 = "me/lucko/spark/common/metric/MetricSeries.class";
                String k3 = "me/lucko/spark/common/command/modules/SamplerModule.class";
                String k4 = "me/lucko/spark/common/sampler/async/AsyncSampler.class";
                String k5 = "me/lucko/spark/common/sampler/java/JavaSampler.class";
                String k6 = "me/lucko/spark/common/util/BytebinClient.class";
                String k7 = "me/lucko/spark/common/sampler/async/jfr/JfrReader.class";
                String k8 = "me/lucko/spark/common/command/modules/GcMonitoringModule.class";
                String k9 = "me/lucko/spark/common/command/modules/GcMonitoringModule$ReportingGcMonitor.class";
                String k10 = "me/lucko/spark/common/monitor/tick/TickMonitor.class";
                String k11 = "me/lucko/spark/common/monitor/memory/GarbageCollectionMonitor.class";
                String k12 = "me/lucko/spark/common/util/StatisticFormatter.class";
                String k13 = "me/lucko/spark/minecraft/sender/MinecraftServerCommandSender.class";
                String k14 = "me/lucko/spark/common/util/log/SparkStaticLogger.class";
                String k15 = "me/lucko/spark/common/sampler/async/AsyncProfilerAccess.class";
                out.put(k1, patchSparkInsertDataTask(readIn(work, k1), checkOnly));
                out.put(k2, patchSparkMetricSeries(readIn(work, k2), checkOnly));
                out.put(k3, patchSparkSamplerModule(readIn(work, k3), checkOnly));
                out.put(k4, patchSparkAsyncSampler(readIn(work, k4), checkOnly));
                out.put(k5, patchSparkJavaSampler(readIn(work, k5), checkOnly));
                out.put(k6, patchSparkBytebinClient(readIn(work, k6), checkOnly));
                out.put(k7, patchSparkJfrReader(readIn(work, k7), checkOnly));
                out.put(k8, patchSparkSyncDf(readIn(work, k8), checkOnly, "me/lucko/spark/common/command/modules/GcMonitoringModule", true));
                out.put(k9, patchSparkSyncDf(readIn(work, k9), checkOnly, "me/lucko/spark/common/command/modules/GcMonitoringModule", false));
                out.put(k10, patchSparkSyncDf(readIn(work, k10), checkOnly, "me/lucko/spark/common/monitor/tick/TickMonitor", true));
                out.put(k11, patchSparkGcMonitor(readIn(work, k11), checkOnly));
                out.put(k12, patchSparkStatisticFormatter(readIn(work, k12), checkOnly));
                out.put(k13, patchSparkCommandSender(readIn(work, k13), checkOnly));
                out.put(k14, patchSparkStaticLogger(readIn(work, k14), checkOnly));
                out.put(k15, patchSparkAsyncProfilerAccess(readIn(work, k15), checkOnly));
            }
            default -> throw new IllegalArgumentException("Unknown target: " + target);
        }

        if (!checkOnly) {
            Path outDir = work.resolve("out");
            for (var e : out.entrySet()) {
                Path p = outDir.resolve(e.getKey());
                Files.createDirectories(p.getParent());
                Files.write(p, e.getValue());
            }
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }

    private static byte[] readIn(Path work, String entry) throws IOException {
        Path p = work.resolve("in").resolve(entry);
        if (!Files.isRegularFile(p)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing " + entry);
        }
        return Files.readAllBytes(p);
    }
}
"""

TARGET_CLASSES: dict[str, list[str]] = {
    "scalablelux": [
        "ca/spottedleaf/starlight/mixin/common/world/LevelMixin.class",
    ],
    "moreculling": [
        "ca/fxco/moreculling/utils/SpriteUtils.class",
        "ca/fxco/moreculling/utils/CullingUtils.class",
        "ca/fxco/moreculling/mixin/blockstates/Block_neoforgeDrawSideMixin.class",
    ],
    "perfutils": [
        "dev/tonimatas/packetfixer/mixins/VarIntMixin.class",
        "dev/tonimatas/packetfixer/mixins/VarLongMixin.class",
        "dev/tonimatas/packetfixer/util/Config.class",
        "de/melanx/simplebackups/compression/ZstdCompression.class",
        "de/melanx/simplebackups/merging/ZstdMerger.class",
        "de/melanx/simplebackups/compression/CompressionBase.class",
        "de/melanx/simplebackups/BackupThread.class",
        "de/melanx/simplebackups/BackupChain.class",
        "de/melanx/simplebackups/BackupChainManager.class",
        "bl4ckscor3/mod/xptome/XPTomeItem.class",
    ],
    "crashassistant_outer": [
        "dev/kostromdan/mods/crash_assistant/common_config/loading_utils/JarInJarHelper.class",
        "dev/kostromdan/mods/crash_assistant/common_config/utils/ProcessHelperProcessHandleImpl.class",
        "dev/kostromdan/mods/crash_assistant/common_config/config/CrashAssistantLocalConfig.class",
    ],
    "crashassistant_app": [
        "dev/kostromdan/mods/crash_assistant/app/utils/gpu/VulkanGPUDetector.class",
        "dev/kostromdan/mods/crash_assistant/app/utils/FileUtils.class",
        "dev/kostromdan/mods/crash_assistant/app/utils/FileUtils$1.class",
        "dev/kostromdan/mods/crash_assistant/app/logs_analyser/crash_reasons/log/ScriptedAnalysis.class",
        "dev/kostromdan/mods/crash_assistant/app/logs_analyser/crash_reasons/advanced/ModuleResolution.class",
        "dev/kostromdan/mods/crash_assistant/app/utils/UUIDUtils.class",
        "dev/kostromdan/mods/crash_assistant/app/class_loading/Boot.class",
    ],
    "lithium": [
        "net/caffeinemc/mods/lithium/mixin/world/block_entity_ticking/sleeping/hopper/HopperBlockEntityMixin.class",
        "net/caffeinemc/mods/lithium/mixin/block/hopper/HopperBlockEntityMixin.class",
        "net/caffeinemc/mods/lithium/mixin/ai/non_poi_block_search/RemoveBlockGoalMixin.class",
        "net/caffeinemc/mods/lithium/mixin/collections/chunk_tickets/SortedArraySetMixin.class",
        "net/caffeinemc/mods/lithium/mixin/collections/entity_filtering/ClassInstanceMultiMapMixin.class",
        "net/caffeinemc/mods/lithium/common/shapes/VoxelShapeHelper.class",
        "net/caffeinemc/mods/lithium/common/initialization/OalgoParallelBlockInfo.class",
        "net/caffeinemc/mods/lithium/mixin/util/item_component_and_count_tracking/ItemStackMixin.class",
        "net/caffeinemc/mods/lithium/mixin/world/tick_scheduler/LevelChunkTicksMixin.class",
        "net/caffeinemc/mods/lithium/mixin/block/moving_block_shapes/PistonMovingBlockEntityMixin.class",
        "net/caffeinemc/mods/lithium/mixin/world/block_entity_ticking/sleeping/sculk_sensor_shrieker/SculkSensorBlockEntityMixin.class",
        "net/caffeinemc/mods/lithium/mixin/world/block_entity_ticking/sleeping/sculk_sensor_shrieker/SculkShriekerBlockEntityMixin.class",
        "net/caffeinemc/mods/lithium/common/ai/brain/SensorHelper.class",
    ],
    "servercore": [
        "me/wesley1808/servercore/common/activation_range/ActivationRange.class",
        "me/wesley1808/servercore/common/dynamic/DynamicManager.class",
        "me/wesley1808/servercore/common/commands/StatisticsCommand.class",
        "me/wesley1808/servercore/mixin/features/activation_range/inactive_ticks/BeeMixin.class",
        "me/wesley1808/servercore/mixin/optimizations/ticking/chunk/cache/ServerChunkCacheMixin.class",
    ],
    "spark": [
        "me/lucko/spark/common/sampler/java/JavaSampler$InsertDataTask.class",
        "me/lucko/spark/common/metric/MetricSeries.class",
        "me/lucko/spark/common/command/modules/SamplerModule.class",
        "me/lucko/spark/common/sampler/async/AsyncSampler.class",
        "me/lucko/spark/common/sampler/java/JavaSampler.class",
        "me/lucko/spark/common/util/BytebinClient.class",
        "me/lucko/spark/common/sampler/async/jfr/JfrReader.class",
        "me/lucko/spark/common/command/modules/GcMonitoringModule.class",
        "me/lucko/spark/common/command/modules/GcMonitoringModule$ReportingGcMonitor.class",
        "me/lucko/spark/common/monitor/tick/TickMonitor.class",
        "me/lucko/spark/common/monitor/memory/GarbageCollectionMonitor.class",
        "me/lucko/spark/common/util/StatisticFormatter.class",
        "me/lucko/spark/minecraft/sender/MinecraftServerCommandSender.class",
        "me/lucko/spark/common/util/log/SparkStaticLogger.class",
        "me/lucko/spark/common/sampler/async/AsyncProfilerAccess.class",
    ],
}


def compile_patcher(work: Path) -> tuple[str, str]:
    asm_cp = os.pathsep.join(str(p) for p in find_asm_jars())
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    src = work / "PatchSlice23.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    r = subprocess.run([javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(work), str(src)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
    return java, f"{work}{os.pathsep}{asm_cp}"


def discover_jij_paths(zf: zipfile.ZipFile) -> set[str]:
    names = set(zf.namelist())
    jij: set[str] = {
        n for n in names
        if (n.startswith("META-INF/jarjar/") or n.startswith("META-INF/jars/")) and n.endswith(".jar")
    }
    if "META-INF/jarjar/metadata.json" in names:
        meta = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8"))
        for item in meta.get("jars", []):
            p = item.get("path", "")
            if p:
                jij.add(p)
    return jij


def check_bad_jij(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for p in sorted(discover_jij_paths(zf)):
            if p not in names:
                bad.append(f"missing:{p}")
            elif zf.getinfo(p).compress_type != zipfile.ZIP_STORED:
                bad.append(f"not_stored:{p}")
    return bad


def write_jar_preserving_jij(jar_path: Path, repl: dict[str, bytes]) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        jij_paths = discover_jij_paths(zf)
    if jij_paths and any(p.startswith("not_stored:") for p in check_bad_jij(jar_path)):
        tmp_path = jar_path.with_name(jar_path.name + ".tmp")
        if tmp_path.exists():
            tmp_path.unlink()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = repl.get(info.filename, zin.read(info.filename))
                ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                ni.external_attr = info.external_attr
                ni.internal_attr = info.internal_attr
                ni.create_system = info.create_system
                ni.comment = info.comment
                ni.extra = info.extra
                ni.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED or info.filename in jij_paths) else zipfile.ZIP_DEFLATED
                zout.writestr(ni, data)
        verify_zip_integrity(tmp_path)
        os.replace(tmp_path, jar_path)
    else:
        rewrite_jar_atomic(jar_path, repl)


def rewrite_nested_jar_bytes(jar_bytes: bytes, replacements: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(jar_bytes), "r") as zin, zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
        seen: set[str] = set()
        for info in sorted(zin.infolist(), key=lambda i: i.filename):
            if info.filename in seen:
                continue
            seen.add(info.filename)
            data = replacements.get(info.filename, zin.read(info.filename))
            ni = zipfile.ZipInfo(info.filename, date_time=DETERMINISTIC_DT)
            ni.external_attr = info.external_attr
            ni.internal_attr = info.internal_attr
            ni.create_system = info.create_system
            ni.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
            zout.writestr(ni, data)
    out = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(out), "r") as zchk:
        if zchk.testzip() is not None:
            raise RuntimeError("Corrupt nested app.jar after rewrite")
    return out


def run_subtarget(java: str, cp: str, work: Path, subtarget: str, jar_bytes_or_path: Path | bytes, check_only: bool) -> tuple[int, int, dict[str, bytes]]:
    sub_work = work / subtarget
    in_dir = sub_work / "in"
    out_dir = sub_work / "out"
    if sub_work.exists():
        shutil.rmtree(sub_work)
    in_dir.mkdir(parents=True)
    ctx = zipfile.ZipFile(io.BytesIO(jar_bytes_or_path), "r") if isinstance(jar_bytes_or_path, bytes) else zipfile.ZipFile(jar_bytes_or_path, "r")
    with ctx as zf:
        names = set(zf.namelist())
        for cls in TARGET_CLASSES[subtarget]:
            if cls not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {cls} for {subtarget}")
            dst = in_dir / cls
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(cls))
    mode = "check" if check_only else "apply"
    r = subprocess.run([java, "-cp", cp, "PatchSlice23", subtarget, mode, str(sub_work)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"PatchSlice23 {subtarget} failed:\n{r.stderr}\n{r.stdout}")
    res_line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
    kv = dict(tok.split("=") for tok in res_line.split()[1:])
    pending, already = int(kv["pending"]), int(kv["already"])
    repl: dict[str, bytes] = {}
    if not check_only and pending > 0:
        for cls in TARGET_CLASSES[subtarget]:
            p = out_dir / cls
            if p.is_file():
                repl[cls] = p.read_bytes()
    return pending, already, repl


def process_jar(target: str, jar_path: Path, check_only: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix=f"s23_{target}_") as td:
        work = Path(td)
        java, cp = compile_patcher(work)
        if target == "crashassistant":
            p1, a1, r1 = run_subtarget(java, cp, work, "crashassistant_outer", jar_path, check_only)
            with zipfile.ZipFile(jar_path, "r") as zf:
                if "META-INF/jarjar/app.jar" not in zf.namelist():
                    raise RuntimeError("PRECONDITION_MISMATCH: missing META-INF/jarjar/app.jar")
                app_raw = zf.read("META-INF/jarjar/app.jar")
            p2, a2, r2 = run_subtarget(java, cp, work, "crashassistant_app", app_raw, check_only)
            pending, already = p1 + p2, a1 + a2
            if check_only:
                print(f"{'PATCHED' if pending == 0 else 'UNPATCHED'} {target} {jar_path.name} (pending={pending} already={already})")
                return 0 if pending == 0 else 1
            repl = dict(r1)
            if r2:
                repl["META-INF/jarjar/app.jar"] = rewrite_nested_jar_bytes(app_raw, r2)
            needs_jij_repack = any(p.startswith("not_stored:") for p in check_bad_jij(jar_path))
            if not repl and not needs_jij_repack:
                print(f"ALREADY_PATCHED {target} {jar_path.name} (already={already})")
                return 0
            write_jar_preserving_jij(jar_path, repl)
            verify_zip_integrity(jar_path)
            bad_jij = check_bad_jij(jar_path)
            if bad_jij:
                raise RuntimeError(f"bad_jij after rewrite: {bad_jij}")
            print(f"APPLIED {target} {jar_path.name} (pending={pending} already={already} sha256={sha256_file(jar_path)})")
            return 0
        else:
            pending, already, repl = run_subtarget(java, cp, work, target, jar_path, check_only)
            if check_only:
                print(f"{'PATCHED' if pending == 0 else 'UNPATCHED'} {target} {jar_path.name} (pending={pending} already={already})")
                return 0 if pending == 0 else 1
            needs_jij_repack = any(p.startswith("not_stored:") for p in check_bad_jij(jar_path))
            if not repl and not needs_jij_repack:
                print(f"ALREADY_PATCHED {target} {jar_path.name} (already={already})")
                return 0
            write_jar_preserving_jij(jar_path, repl)
            verify_zip_integrity(jar_path)
            bad_jij = check_bad_jij(jar_path)
            if bad_jij:
                raise RuntimeError(f"bad_jij after rewrite: {bad_jij}")
            print(f"APPLIED {target} {jar_path.name} (pending={pending} already={already} sha256={sha256_file(jar_path)})")
            return 0


def self_test(target: str, jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix=f"s23_st_{target}_") as td:
        tdir = Path(td)
        a, b, neg_jar = tdir / "a.jar", tdir / "b.jar", tdir / "neg.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1 = process_jar(target, a, check_only=False)
        chk = process_jar(target, a, check_only=True)
        h1 = sha256_file(a)
        rc2 = process_jar(target, a, check_only=False)
        h2 = sha256_file(a)
        rcb = process_jar(target, b, check_only=False)
        hb = sha256_file(b)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and h1 == h2)
        det = (rcb == 0 and h1 == hb)
        with zipfile.ZipFile(neg_jar, "w") as zout:
            zout.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg = False
        try:
            process_jar(target, neg_jar, check_only=True)
        except RuntimeError as e:
            neg = "PRECONDITION_MISMATCH" in str(e)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))
        bad_jij = check_bad_jij(a)
        ok = idem and det and neg and tz is None and dups == 0 and not bad_jij
        print(f"SELF_TEST[{target}] IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={h1}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--target", choices=sorted(DEFAULT_JARS.keys()) + ["all"], required=True)
    ap.add_argument("jar", nargs="?", type=Path, default=None)
    args = ap.parse_args()

    targets = sorted(DEFAULT_JARS.keys()) if args.target == "all" else [args.target]
    if args.jar is not None and len(targets) != 1:
        print("ERROR: explicit jar path requires a single --target", file=sys.stderr)
        return 2
    rc = 0
    for t in targets:
        jp = args.jar if args.jar is not None else DEFAULT_JARS[t]
        if args.self_test:
            rc |= self_test(t, jp)
        else:
            rc |= process_jar(t, jp, check_only=args.check)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
