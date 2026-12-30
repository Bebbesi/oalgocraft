#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for DistantHorizonsSeedGen 0.9.1 on Vulkan.

Targets `DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar`:
  1. `mobius/seedrenderer/gpu/GlCapabilities`:
     - Detects RenderPearl Vulkan backend via cached reflection
       (`RenderSystem.tryGetDevice() -> GpuDevice.getDeviceInfo() -> DeviceInfo.backendName()`)
       before touching `GLFW` or `org.lwjgl.opengl.GL`.
     - Caches `GLFW.glfwGetCurrentContext` handle instead of calling `Class.forName` /
       `getMethod` on every probe.
     - Rejects zeroed / all-"unknown" OpenGL compute snapshots (`maxWorkGroupInvocations <= 0`,
       `maxComputeStorageBlocks <= 0`, `maxShaderStorageBlockSize <= 0`, or all of
       vendor/renderer/version unknown/empty) inside `<init>` via `oalgo$sanitizeTier` so
       `tier` is `Tier.CPU` instead of misleading `Tier.COMPUTE`.
     - Fixes upstream `summary()` bug (`if (!computeShaders)` -> `if (tier != Tier.COMPUTE)`)
       so CPU-tier devices never log `tier=COMPUTE | unknown | maxInvocations=0`.
     - `get()` logs a single clean INFO line on Vulkan skipping the GL probe and self-test.
     - `openGlUsable()` and `computeAvailable()` return `false` on Vulkan, `saidNoContext`,
       CPU-tier, or invalid GL limits (eliminating per-frame GL probing).
  2. `mobius/seedrenderer/gpu/SeedGenGpu`:
     - Skips `GpuSelfTest.runOnce()` when `GlCapabilities.get()` returns `null` or non-COMPUTE
       (eliminates duplicate skip logs and GL self-test calls on Vulkan).
     - Latches `oalgo$disabled = true` on Vulkan/CPU-tier so subsequent ticks short-circuit
       in a single volatile read.
  3. `mobius/seedrenderer/gpu/GpuSelfTest`:
     - Short-circuits `runOnce()` cleanly (caching `passed = Boolean.FALSE`) without logging a
       misleading "compute self-test failed" message when capabilities are null/CPU/unusable.
  4. `mobius/seedrenderer/gpu/GpuMeshQueue` & `GpuMeshTrial`:
     - Guards `drain()` and `runPending()` with `GlCapabilities.computeAvailable()` so
       `SectionCuller.create()` is never attempted on Vulkan even with `-Dseedrenderer.gpuRender=true`
       or `-Dseedrenderer.gpuTrial=true`.
  5. `mobius/seedrenderer/dh/ExtendedLod`:
     - Downgrades the non-fatal fallback log in `refresh(int)` when extra LOD levels are
       unsupported from `WARN` to `INFO`.
  6. `mobius/seedrenderer/dh/ColumnWriter`:
     - Adds a 1-slot MRU `(block, biome) -> id` cache before the linear scan in `idFor(...)`
       (reset in `beginSection`).
     - In `flush(...)`, skips `spanLog.clear()` when empty and reverses `spans` directly into
       an exact-sized `long[]` wrapped via `LongArrayList.wrap(dst, n)` (mutable & unshared,
       avoiding 4,096x/section `LongArrayList.add` bounds/capacity overhead).
  7. `mobius/seedrenderer/dh/SeedWorldGenerator`:
     - Fast-paths `blockWrapper(BlockState)` and `biomeWrapper(Holder)` with lock-free
       `ConcurrentHashMap.get(...)` before allocating/invoking the `computeIfAbsent` lambda.
     - Latches `oalgo$clientBiomesUnavailable = true` on `LinkageError` in `renderBiomes()`,
       eliminating 4,096 `NoClassDefFoundError` throws/section on dedicated servers/headless JVMs.
     - Caps `SEEN_POSITIONS` at 262,144 entries via `oalgo$seenCapped` (reset in
       `oalgo$clearSeenPositions()`) to prevent unbounded heap growth and global lock contention.
  8. `mobius/seedrenderer/dh/SeedRetrievalQueue`:
     - Deduplicates concurrent in-flight `submitRetrievalTask(pos, detail)` calls using
       `oalgo$pending` (`ConcurrentHashMap<Long, CompletableFuture>`), returning a failed
       `CancellationException` future for duplicates and closed queues (which DH's
       `ExceptionUtil.isInterruptOrReject` suppresses cleanly without triggering the
       `Objects.requireNonNull` NPE in `GeneratedFullDataSourceProvider.onWorldGenTaskComplete`
       or double-closing `FullDataSourceV2`).
     - Implements `requestPosExistsWhere`, `removeRetrievalRequestIf`, and cancels/clears
       pending entries in `close()`.

Invariants:
  - Uses `ClassReader(input).accept(cn, 0)` + `ClassWriter(ClassWriter.COMPUTE_MAXS)` ONLY
    (never `COMPUTE_FRAMES` or `EXPAND_FRAMES`).
  - Renames original complex methods untouched and wraps them with explicit `F_FULL` / `F_SAME` /
    `F_SAME1` FrameNodes matching exact local variable slots.
  - Verifies every modified class with `CheckClassAdapter` + `BasicVerifier` + duplicate
    `(name, desc)` member check.
  - Strips `.SF/.RSA/.DSA/.EC` signatures, preserves `ZIP_STORED` on directories and
    `META-INF/jarjar/*.jar`, writes deterministic sorted JAR atomically.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

ZIP_DT = (1980, 1, 1, 0, 0, 0)
TARGET_JAR_NAME = "DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar"

TARGET_ENTRIES: tuple[str, ...] = (
    "mobius/seedrenderer/gpu/GlCapabilities.class",
    "mobius/seedrenderer/gpu/SeedGenGpu.class",
    "mobius/seedrenderer/gpu/GpuSelfTest.class",
    "mobius/seedrenderer/gpu/GpuMeshQueue.class",
    "mobius/seedrenderer/gpu/GpuMeshTrial.class",
    "mobius/seedrenderer/dh/ExtendedLod.class",
    "mobius/seedrenderer/dh/ColumnWriter.class",
    "mobius/seedrenderer/dh/SeedWorldGenerator.class",
    "mobius/seedrenderer/dh/SeedRetrievalQueue.class",
)

JAVA_PATCHER_SOURCE = r"""
import java.lang.invoke.MethodHandle;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class S70SeedGenVulkanPatcher implements Opcodes {
    private static final String OBJ = "java/lang/Object";
    private static final String STR = "java/lang/String";
    private static final String CLS = "java/lang/Class";
    private static final String THROW = "java/lang/Throwable";
    private static final String BOOL = "java/lang/Boolean";
    private static final String LONG_OBJ = "java/lang/Long";
    private static final String METHOD = "java/lang/reflect/Method";
    private static final String LOCALE = "java/util/Locale";
    private static final String LOGGER = "org/slf4j/Logger";
    private static final String SEED_RENDERER = "mobius/seedrenderer/SeedRenderer";

    private static final String GL_CAP = "mobius/seedrenderer/gpu/GlCapabilities";
    private static final String GL_TIER = "mobius/seedrenderer/gpu/GlCapabilities$Tier";
    private static final String GL_CAP_DESC = "L" + GL_CAP + ";";
    private static final String GL_TIER_DESC = "L" + GL_TIER + ";";
    private static final String SEED_GEN_GPU = "mobius/seedrenderer/gpu/SeedGenGpu";
    private static final String GPU_SELF_TEST = "mobius/seedrenderer/gpu/GpuSelfTest";
    private static final String GPU_MESH_QUEUE = "mobius/seedrenderer/gpu/GpuMeshQueue";
    private static final String GPU_MESH_TRIAL = "mobius/seedrenderer/gpu/GpuMeshTrial";
    private static final String PERF_HELPER = "mobius/seedrenderer/compat/OalgoSeedGenPerfHelper";
    private static final String EXT_LOD = "mobius/seedrenderer/dh/ExtendedLod";
    private static final String COL_WRITER = "mobius/seedrenderer/dh/ColumnWriter";
    private static final String LONG_LIST = "it/unimi/dsi/fastutil/longs/LongArrayList";
    private static final String LONG_SET = "it/unimi/dsi/fastutil/longs/LongOpenHashSet";
    private static final String SWG = "mobius/seedrenderer/dh/SeedWorldGenerator";
    private static final String SRQ = "mobius/seedrenderer/dh/SeedRetrievalQueue";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String CF = "java/util/concurrent/CompletableFuture";
    private static final String CANCEL_EX = "java/util/concurrent/CancellationException";
    private static final String DH_BLK_WRAP = "com/seibel/distanthorizons/api/interfaces/block/IDhApiBlockStateWrapper";
    private static final String DH_BIO_WRAP = "com/seibel/distanthorizons/api/interfaces/block/IDhApiBiomeWrapper";
    private static final String FDS = "com/seibel/distanthorizons/core/dataObjects/fullData/sources/FullDataSourceV2";
    private static final String GEN_STEP = "com/seibel/distanthorizons/api/enums/worldGeneration/EDhApiWorldGenerationStep";
    private static final String COMP_MODE = "com/seibel/distanthorizons/api/enums/config/EDhApiWorldCompressionMode";
    private static final String LONG_CONSUMER = "com/seibel/distanthorizons/core/pos/DhSectionPos$IPrimitiveLongConsumer";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String REGISTRY = "net/minecraft/core/Registry";
    private static final String CLIENT_BIOMES = "mobius/seedrenderer/dh/ClientBiomes";

    private static final String LMF = "java/lang/invoke/LambdaMetafactory";
    private static final String LMF_DESC =
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
        + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
        + "Ljava/lang/invoke/CallSite;";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: S70SeedGenVulkanPatcher <check|apply> <extractDir>");
            System.exit(2);
        }
        boolean apply;
        if ("apply".equals(args[0])) {
            apply = true;
        } else if ("check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
            return;
        }
        Path dir = Path.of(args[1]);
        int pending = 0;
        pending += patchGlCapabilities(dir.resolve(GL_CAP + ".class"), apply);
        pending += patchSeedGenGpu(dir.resolve(SEED_GEN_GPU + ".class"), apply);
        pending += patchGpuSelfTest(dir.resolve(GPU_SELF_TEST + ".class"), apply);
        pending += patchGpuMeshGuard(
            dir.resolve(GPU_MESH_QUEUE + ".class"), "drain", "()V",
            "oalgo$drainImpl", "oalgo$vulkanQueuePatched", apply);
        pending += patchGpuMeshGuard(
            dir.resolve(GPU_MESH_TRIAL + ".class"), "runPending", "()V",
            "oalgo$runPendingImpl", "oalgo$vulkanTrialPatched", apply);
        pending += patchExtendedLod(dir.resolve(EXT_LOD + ".class"), apply);
        pending += patchColumnWriter(dir.resolve(COL_WRITER + ".class"), apply);
        pending += patchSeedWorldGenerator(dir.resolve(SWG + ".class"), apply);
        pending += patchSeedRetrievalQueue(dir.resolve(SRQ + ".class"), apply);
        System.out.println("PENDING_SITES=" + pending);
        if (!apply) {
            System.exit(pending > 0 ? 1 : 0);
        }
    }

    // -------------------------------------------------------------------------
    // 1. GlCapabilities
    // -------------------------------------------------------------------------
    private static int patchGlCapabilities(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        if (hasField(cn, "oalgo$vulkanCapPatched", "Z")) {
            return 0;
        }
        if (!apply) {
            return 1;
        }
        addMarker(cn, "oalgo$vulkanCapPatched");
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$vulkanDetected", "Z", null);
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$vkMethodsResolved", "Z", null);
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$vkTryGetDevice", "L" + METHOD + ";", null);
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$vkGetDeviceInfo", "L" + METHOD + ";", null);
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$vkBackendName", "L" + METHOD + ";", null);
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$vkResult", "I", null);
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$glfwChecked", "Z", null);
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$glfwGetCurrentContext", "L" + METHOD + ";", null);
        ensureField(cn, ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$invalidGlLimits", "Z", null);

        // Helper: oalgo$isUnknownString(String)Z
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$isUnknownString", "(L" + STR + ";)Z", null, null);
            InsnList il = m.instructions;
            LabelNode lTrue = new LabelNode();
            LabelNode lFalse = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lTrue));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lTrue));
            il.add(new LdcInsnNode("unknown"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "equalsIgnoreCase", "(L" + STR + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lTrue));
            il.add(lFalse);
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            il.add(lTrue);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // Helper: oalgo$isUsableComputeLimits(int, int, int, String, String, String)Z
        {
            MethodNode m = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$isUsableComputeLimits",
                "(IIIL" + STR + ";L" + STR + ";L" + STR + ";)Z",
                null, null);
            InsnList il = m.instructions;
            LabelNode lFalse = new LabelNode();
            LabelNode lOk = new LabelNode();
            il.add(new VarInsnNode(ILOAD, 0));
            il.add(new JumpInsnNode(IFLE, lFalse));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFLE, lFalse));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFLE, lFalse));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "oalgo$isUnknownString", "(L" + STR + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lOk));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "oalgo$isUnknownString", "(L" + STR + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lOk));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "oalgo$isUnknownString", "(L" + STR + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lFalse));
            il.add(lOk);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lFalse);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // Helper: oalgo$sanitizeTier(Tier)Tier
        {
            MethodNode m = new MethodNode(
                ACC_PRIVATE | ACC_SYNTHETIC,
                "oalgo$sanitizeTier",
                "(" + GL_TIER_DESC + ")" + GL_TIER_DESC,
                null, null);
            InsnList il = m.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lInvalid = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETSTATIC, GL_TIER, "COMPUTE", GL_TIER_DESC));
            il.add(new JumpInsnNode(IF_ACMPNE, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "maxWorkGroupInvocations", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "maxComputeStorageBlocks", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "maxShaderStorageBlockSize", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "vendor", "L" + STR + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "renderer", "L" + STR + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "version", "L" + STR + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "oalgo$isUsableComputeLimits",
                "(IIIL" + STR + ";L" + STR + ";L" + STR + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lInvalid));
            il.add(lRet);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
            il.add(lInvalid);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTFIELD, GL_CAP, "oalgo$invalidGlLimits", "Z"));
            il.add(new FieldInsnNode(GETSTATIC, GL_TIER, "CPU", GL_TIER_DESC));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }

        // Helper: oalgo$isVulkanBackend()Z (cached reflection against public RenderPearl interfaces)
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$isVulkanBackend", "()Z", null, null);
            InsnList il = m.instructions;
            LabelNode lNeedResolve = new LabelNode();
            LabelNode lHaveMethods = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lResTryStart = new LabelNode();
            LabelNode lResTryEnd = new LabelNode();
            LabelNode lResCatch = new LabelNode();
            LabelNode lIsVk = new LabelNode();
            LabelNode lNotVk = new LabelNode();
            LabelNode lRetFalse = new LabelNode();
            LabelNode lCached = new LabelNode();
            LabelNode lRetTrue = new LabelNode();

            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "oalgo$vkResult", "I"));
            il.add(new VarInsnNode(ISTORE, 0));
            il.add(new VarInsnNode(ILOAD, 0));
            il.add(new JumpInsnNode(IFEQ, lNeedResolve));
            il.add(lCached);
            il.add(new VarInsnNode(ILOAD, 0));
            il.add(new JumpInsnNode(IFGT, lRetTrue));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            il.add(lRetTrue);
            il.add(new FrameNode(F_FULL, 1, new Object[] { INTEGER }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lNeedResolve);
            il.add(new FrameNode(F_FULL, 1, new Object[] { INTEGER }, 0, new Object[0]));
            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "oalgo$vkMethodsResolved", "Z"));
            il.add(new JumpInsnNode(IFNE, lHaveMethods));
            il.add(lResTryStart);
            il.add(new LdcInsnNode("com.mojang.blaze3d.systems.RenderSystem"));
            il.add(new MethodInsnNode(INVOKESTATIC, CLS, "forName", "(L" + STR + ";)L" + CLS + ";", false));
            il.add(new LdcInsnNode("tryGetDevice"));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, CLS));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CLS, "getMethod", "(L" + STR + ";[L" + CLS + ";)L" + METHOD + ";", false));
            il.add(new FieldInsnNode(PUTSTATIC, GL_CAP, "oalgo$vkTryGetDevice", "L" + METHOD + ";"));
            il.add(new LdcInsnNode("com.mojang.renderpearl.api.device.GpuDevice"));
            il.add(new MethodInsnNode(INVOKESTATIC, CLS, "forName", "(L" + STR + ";)L" + CLS + ";", false));
            il.add(new LdcInsnNode("getDeviceInfo"));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, CLS));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CLS, "getMethod", "(L" + STR + ";[L" + CLS + ";)L" + METHOD + ";", false));
            il.add(new FieldInsnNode(PUTSTATIC, GL_CAP, "oalgo$vkGetDeviceInfo", "L" + METHOD + ";"));
            il.add(new LdcInsnNode("com.mojang.renderpearl.api.device.DeviceInfo"));
            il.add(new MethodInsnNode(INVOKESTATIC, CLS, "forName", "(L" + STR + ";)L" + CLS + ";", false));
            il.add(new LdcInsnNode("backendName"));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, CLS));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CLS, "getMethod", "(L" + STR + ";[L" + CLS + ";)L" + METHOD + ";", false));
            il.add(new FieldInsnNode(PUTSTATIC, GL_CAP, "oalgo$vkBackendName", "L" + METHOD + ";"));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, GL_CAP, "oalgo$vkMethodsResolved", "Z"));
            il.add(lResTryEnd);
            il.add(new JumpInsnNode(GOTO, lHaveMethods));
            il.add(lResCatch);
            il.add(new FrameNode(F_FULL, 1, new Object[] { INTEGER }, 1, new Object[] { THROW }));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, GL_CAP, "oalgo$vkMethodsResolved", "Z"));
            il.add(new InsnNode(ICONST_M1));
            il.add(new FieldInsnNode(PUTSTATIC, GL_CAP, "oalgo$vkResult", "I"));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            il.add(lHaveMethods);
            il.add(new FrameNode(F_FULL, 1, new Object[] { INTEGER }, 0, new Object[0]));
            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "oalgo$vkTryGetDevice", "L" + METHOD + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRetFalse));

            il.add(lTryStart);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, OBJ));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, METHOD, "invoke", "(L" + OBJ + ";[L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new VarInsnNode(ASTORE, 2)); // device
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lRetFalse));
            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "oalgo$vkGetDeviceInfo", "L" + METHOD + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, OBJ));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, METHOD, "invoke", "(L" + OBJ + ";[L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new VarInsnNode(ASTORE, 3)); // info
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lRetFalse));
            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "oalgo$vkBackendName", "L" + METHOD + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, OBJ));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, METHOD, "invoke", "(L" + OBJ + ";[L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new VarInsnNode(ASTORE, 4)); // nameObj
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(INSTANCEOF, STR));
            il.add(new JumpInsnNode(IFEQ, lNotVk));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(CHECKCAST, STR));
            il.add(new FieldInsnNode(GETSTATIC, LOCALE, "ROOT", "L" + LOCALE + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "toLowerCase", "(L" + LOCALE + ";)L" + STR + ";", false));
            il.add(new LdcInsnNode("vulkan"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "contains", "(Ljava/lang/CharSequence;)Z", false));
            il.add(new JumpInsnNode(IFNE, lIsVk));
            il.add(lNotVk);
            il.add(new FrameNode(F_FULL, 5, new Object[] { INTEGER, METHOD, OBJ, OBJ, OBJ }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_M1));
            il.add(new FieldInsnNode(PUTSTATIC, GL_CAP, "oalgo$vkResult", "I"));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            il.add(lIsVk);
            il.add(new FrameNode(F_FULL, 5, new Object[] { INTEGER, METHOD, OBJ, OBJ, OBJ }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, GL_CAP, "oalgo$vkResult", "I"));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lTryEnd);

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 2, new Object[] { INTEGER, METHOD }, 1, new Object[] { THROW }));
            il.add(new InsnNode(POP));
            il.add(lRetFalse);
            il.add(new FrameNode(F_FULL, 2, new Object[] { INTEGER, METHOD }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lResTryStart, lResTryEnd, lResCatch, THROW));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, THROW));
            cn.methods.add(m);
        }

        // 1a. Patch <init>(): pass computed Tier through oalgo$sanitizeTier before PUTFIELD tier
        {
            MethodNode init = requireMethod(cn, "<init>", "()V");
            AbstractInsnNode target = null;
            for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi
                        && fi.getOpcode() == PUTFIELD
                        && GL_CAP.equals(fi.owner)
                        && "tier".equals(fi.name)
                        && GL_TIER_DESC.equals(fi.desc)) {
                    target = fi;
                    break;
                }
            }
            if (target == null) {
                throw new IllegalStateException("GlCapabilities.<init> missing PUTFIELD tier");
            }
            InsnList pre = new InsnList();
            // Stack before: [this, tier]
            pre.add(new VarInsnNode(ALOAD, 0));
            pre.add(new InsnNode(SWAP));
            pre.add(new MethodInsnNode(INVOKEVIRTUAL, GL_CAP, "oalgo$sanitizeTier",
                "(" + GL_TIER_DESC + ")" + GL_TIER_DESC, false));
            init.instructions.insertBefore(target, pre);
        }

        // 1b. Wrap contextCurrent()Z
        {
            renameMethod(cn, "contextCurrent", "()Z", "oalgo$contextCurrentImpl");
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "contextCurrent", "()Z", null, null);
            InsnList il = m.instructions;
            LabelNode lTryGl = new LabelNode();
            il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "oalgo$isVulkanBackend", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lTryGl));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, GL_CAP, "oalgo$vulkanDetected", "Z"));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            il.add(lTryGl);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "oalgo$contextCurrentImpl", "()Z", false));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // 1c. Replace windowHasNoGl()Z with cached Method lookup
        {
            MethodNode m = requireMethod(cn, "windowHasNoGl", "()Z");
            resetMethod(m);
            InsnList il = m.instructions;
            LabelNode lHave = new LabelNode();
            LabelNode lNonNull = new LabelNode();
            LabelNode lResStart = new LabelNode();
            LabelNode lResEnd = new LabelNode();
            LabelNode lResCatch = new LabelNode();
            LabelNode lInvStart = new LabelNode();
            LabelNode lInvEnd = new LabelNode();
            LabelNode lInvCatch = new LabelNode();
            LabelNode lFalse = new LabelNode();

            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "oalgo$glfwChecked", "Z"));
            il.add(new JumpInsnNode(IFNE, lHave));
            il.add(lResStart);
            il.add(new LdcInsnNode("org.lwjgl.glfw.GLFW"));
            il.add(new MethodInsnNode(INVOKESTATIC, CLS, "forName", "(L" + STR + ";)L" + CLS + ";", false));
            il.add(new LdcInsnNode("glfwGetCurrentContext"));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, CLS));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CLS, "getMethod", "(L" + STR + ";[L" + CLS + ";)L" + METHOD + ";", false));
            il.add(new FieldInsnNode(PUTSTATIC, GL_CAP, "oalgo$glfwGetCurrentContext", "L" + METHOD + ";"));
            il.add(lResEnd);
            il.add(new JumpInsnNode(GOTO, lHave));
            il.add(lResCatch);
            il.add(new FrameNode(F_FULL, 0, new Object[0], 1, new Object[] { THROW }));
            il.add(new InsnNode(POP));
            il.add(lHave);
            il.add(new FrameNode(F_FULL, 0, new Object[0], 0, new Object[0]));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, GL_CAP, "oalgo$glfwChecked", "Z"));
            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "oalgo$glfwGetCurrentContext", "L" + METHOD + ";"));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lFalse));
            il.add(lInvStart);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, OBJ));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, METHOD, "invoke", "(L" + OBJ + ";[L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, LONG_OBJ));
            il.add(new JumpInsnNode(IFEQ, lFalse));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, LONG_OBJ));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_OBJ, "longValue", "()J", false));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFNE, lFalse));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lInvEnd);
            il.add(lInvCatch);
            il.add(new FrameNode(F_FULL, 1, new Object[] { METHOD }, 1, new Object[] { THROW }));
            il.add(new InsnNode(POP));
            il.add(lFalse);
            il.add(new FrameNode(F_FULL, 1, new Object[] { METHOD }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lResStart, lResEnd, lResCatch, THROW));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lInvStart, lInvEnd, lInvCatch, THROW));
        }

        // 1d. Replace get() with explicit Vulkan skip logging + zeroed-cap guard
        {
            MethodNode m = requireMethod(cn, "get", "()" + GL_CAP_DESC);
            resetMethod(m);
            InsnList il = m.instructions;
            LabelNode lRetCap = new LabelNode();
            LabelNode lNeedInit = new LabelNode();
            LabelNode lSyncStart = new LabelNode();
            LabelNode lCheckCtx = new LabelNode();
            LabelNode lNoCtxDone = new LabelNode();
            LabelNode lMsgNonVk = new LabelNode();
            LabelNode lLogNoCtx = new LabelNode();
            LabelNode lNewStart = new LabelNode();
            LabelNode lNewEnd = new LabelNode();
            LabelNode lNewCatch = new LabelNode();
            LabelNode lSyncExit = new LabelNode();
            LabelNode lSyncCatch = new LabelNode();
            LabelNode lSyncEnd = new LabelNode();

            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "instance", GL_CAP_DESC));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lNeedInit));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));

            il.add(lNeedInit);
            il.add(new FrameNode(F_FULL, 1, new Object[] { GL_CAP }, 0, new Object[0]));
            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "oalgo$vulkanDetected", "Z"));
            il.add(new JumpInsnNode(IFEQ, lSyncStart));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lSyncStart);
            il.add(new FrameNode(F_FULL, 1, new Object[] { GL_CAP }, 0, new Object[0]));
            il.add(new LdcInsnNode(Type.getObjectType(GL_CAP)));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new InsnNode(MONITORENTER));

            il.add(lCheckCtx);
            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "instance", GL_CAP_DESC));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNONNULL, lSyncExit));
            il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "contextCurrent", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lNewStart));
            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "saidNoContext", "Z"));
            il.add(new JumpInsnNode(IFNE, lNoCtxDone));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, GL_CAP, "saidNoContext", "Z"));
            il.add(new FieldInsnNode(GETSTATIC, SEED_RENDERER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "oalgo$vulkanDetected", "Z"));
            il.add(new JumpInsnNode(IFEQ, lMsgNonVk));
            il.add(new LdcInsnNode("SeedGen GPU: Vulkan backend active \u2014 skipping OpenGL probe and compute self-test (falling back cleanly to Distant Horizons' CPU mesher)"));
            il.add(new JumpInsnNode(GOTO, lLogNoCtx));
            il.add(lMsgNonVk);
            il.add(new FrameNode(F_FULL, 2, new Object[] { GL_CAP, OBJ }, 1, new Object[] { LOGGER }));
            il.add(new LdcInsnNode("SeedGen GPU: no OpenGL context on the render thread, so this is a renderer that does not use OpenGL. Distant terrain is still generated; the GPU mesher and the culler stay off."));
            il.add(lLogNoCtx);
            il.add(new FrameNode(F_FULL, 2, new Object[] { GL_CAP, OBJ }, 2, new Object[] { LOGGER, STR }));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LOGGER, "info", "(L" + STR + ";)V", true));
            il.add(lNoCtxDone);
            il.add(new FrameNode(F_FULL, 2, new Object[] { GL_CAP, OBJ }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lNewStart);
            il.add(new FrameNode(F_FULL, 2, new Object[] { GL_CAP, OBJ }, 0, new Object[0]));
            il.add(new TypeInsnNode(NEW, GL_CAP));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, GL_CAP, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(lNewEnd);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(PUTSTATIC, GL_CAP, "instance", GL_CAP_DESC));
            il.add(new FieldInsnNode(GETSTATIC, SEED_RENDERER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("SeedGen GPU: {}"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, GL_CAP, "summary", "()L" + STR + ";", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LOGGER, "info", "(L" + STR + ";L" + OBJ + ";)V", true));
            il.add(new JumpInsnNode(GOTO, lSyncExit));

            il.add(lNewCatch);
            il.add(new FrameNode(F_FULL, 2, new Object[] { GL_CAP, OBJ }, 1, new Object[] { THROW }));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new FieldInsnNode(GETSTATIC, SEED_RENDERER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("Could not query GL capabilities; staying on the CPU mesher"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LOGGER, "warn", "(L" + STR + ";L" + THROW + ";)V", true));
            il.add(lSyncEnd);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lSyncExit);
            il.add(new FrameNode(F_FULL, 2, new Object[] { GL_CAP, OBJ }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lRetCap);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));

            il.add(lSyncCatch);
            il.add(new FrameNode(F_FULL, 2, new Object[] { GL_CAP, OBJ }, 1, new Object[] { THROW }));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ATHROW));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lNewStart, lNewEnd, lNewCatch, THROW));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lCheckCtx, lNoCtxDone, lSyncCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lNewStart, lSyncEnd, lSyncCatch, null));
        }

        // 1e. Replace openGlUsable()Z
        {
            MethodNode m = requireMethod(cn, "openGlUsable", "()Z");
            resetMethod(m);
            InsnList il = m.instructions;
            LabelNode lCheckInst = new LabelNode();
            LabelNode lFallback = new LabelNode();
            LabelNode lTrue = new LabelNode();
            LabelNode lFalse = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "oalgo$vulkanDetected", "Z"));
            il.add(new JumpInsnNode(IFNE, lFalse));
            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "saidNoContext", "Z"));
            il.add(new JumpInsnNode(IFNE, lFalse));
            il.add(lCheckInst);
            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "instance", GL_CAP_DESC));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lFallback));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "tier", GL_TIER_DESC));
            il.add(new FieldInsnNode(GETSTATIC, GL_TIER, "COMPUTE", GL_TIER_DESC));
            il.add(new JumpInsnNode(IF_ACMPNE, lFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "oalgo$invalidGlLimits", "Z"));
            il.add(new JumpInsnNode(IFEQ, lTrue));
            il.add(lFalse);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            il.add(lTrue);
            il.add(new FrameNode(F_FULL, 1, new Object[] { GL_CAP }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lFallback);
            il.add(new FrameNode(F_FULL, 1, new Object[] { GL_CAP }, 0, new Object[0]));
            il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "contextCurrent", "()Z", false));
            il.add(new InsnNode(IRETURN));
        }

        // 1f. Replace computeAvailable()Z
        {
            MethodNode m = requireMethod(cn, "computeAvailable", "()Z");
            resetMethod(m);
            InsnList il = m.instructions;
            LabelNode lFalse = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, GL_CAP, "instance", GL_CAP_DESC));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "tier", GL_TIER_DESC));
            il.add(new FieldInsnNode(GETSTATIC, GL_TIER, "COMPUTE", GL_TIER_DESC));
            il.add(new JumpInsnNode(IF_ACMPNE, lFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "oalgo$invalidGlLimits", "Z"));
            il.add(new JumpInsnNode(IFNE, lFalse));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lFalse);
            il.add(new FrameNode(F_FULL, 1, new Object[] { GL_CAP }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }

        // 1g. Wrap summary()Ljava/lang/String; (fixes upstream !computeShaders bug!)
        {
            renameMethod(cn, "summary", "()L" + STR + ";", "oalgo$summaryImpl");
            MethodNode m = new MethodNode(ACC_PUBLIC, "summary", "()L" + STR + ";", null, null);
            InsnList il = m.instructions;
            LabelNode lCpu = new LabelNode();
            LabelNode lNoCs = new LabelNode();
            LabelNode lVendor = new LabelNode();
            LabelNode lBuild = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "tier", GL_TIER_DESC));
            il.add(new FieldInsnNode(GETSTATIC, GL_TIER, "COMPUTE", GL_TIER_DESC));
            il.add(new JumpInsnNode(IF_ACMPNE, lCpu));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "oalgo$invalidGlLimits", "Z"));
            il.add(new JumpInsnNode(IFNE, lCpu));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, GL_CAP, "oalgo$summaryImpl", "()L" + STR + ";", false));
            il.add(new InsnNode(ARETURN));

            il.add(lCpu);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "oalgo$invalidGlLimits", "Z"));
            il.add(new JumpInsnNode(IFEQ, lNoCs));
            il.add(new LdcInsnNode("no usable OpenGL compute limits \u2014 Vulkan/non-GL fallback"));
            il.add(new JumpInsnNode(GOTO, lBuild));
            il.add(lNoCs);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "computeShaders", "Z"));
            il.add(new JumpInsnNode(IFNE, lVendor));
            il.add(new LdcInsnNode("no compute shaders"));
            il.add(new JumpInsnNode(GOTO, lBuild));
            il.add(lVendor);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new LdcInsnNode("compute held back on this vendor; -Dseedrenderer.gpu=on to try it"));
            il.add(lBuild);
            il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[] { STR }));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(DUP));
            il.add(new LdcInsnNode("tier=CPU ("));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(L" + STR + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(L" + STR + ";)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode(") | "));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(L" + STR + ";)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "renderer", "L" + STR + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(L" + STR + ";)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode(" | "));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(L" + STR + ";)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, GL_CAP, "version", "L" + STR + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(L" + STR + ";)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()L" + STR + ";", false));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }

        writeVerifiedClass(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 2. SeedGenGpu
    // -------------------------------------------------------------------------
    private static int patchSeedGenGpu(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        if (hasField(cn, "oalgo$vulkanGpuPatched", "Z")) {
            return 0;
        }
        if (!apply) {
            return 1;
        }
        addMarker(cn, "oalgo$vulkanGpuPatched");
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$disabled", "Z", null);

        MethodNode m = requireMethod(cn, "tick", "()V");
        resetMethod(m);
        InsnList il = m.instructions;
        LabelNode lCheckInit = new LabelNode();
        LabelNode lDisable = new LabelNode();
        LabelNode lAfterInit = new LabelNode();
        LabelNode lRet = new LabelNode();
        il.add(new FieldInsnNode(GETSTATIC, SEED_GEN_GPU, "oalgo$disabled", "Z"));
        il.add(new JumpInsnNode(IFNE, lRet));
        il.add(new MethodInsnNode(INVOKESTATIC, "com/mojang/blaze3d/systems/RenderSystem", "isOnRenderThread", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lRet));
        il.add(new FieldInsnNode(GETSTATIC, SEED_GEN_GPU, "checked", "Z"));
        il.add(new JumpInsnNode(IFNE, lAfterInit));
        il.add(lCheckInit);
        il.add(new InsnNode(ICONST_1));
        il.add(new FieldInsnNode(PUTSTATIC, SEED_GEN_GPU, "checked", "Z"));
        il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "get", "()" + GL_CAP_DESC, false));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lDisable));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, GL_CAP, "tier", GL_TIER_DESC));
        il.add(new FieldInsnNode(GETSTATIC, GL_TIER, "COMPUTE", GL_TIER_DESC));
        il.add(new JumpInsnNode(IF_ACMPNE, lDisable));
        il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "computeAvailable", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lDisable));
        il.add(new MethodInsnNode(INVOKESTATIC, GPU_SELF_TEST, "runOnce", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lAfterInit));
        il.add(lDisable);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new InsnNode(ICONST_1));
        il.add(new FieldInsnNode(PUTSTATIC, SEED_GEN_GPU, "oalgo$disabled", "Z"));
        il.add(new InsnNode(RETURN));
        il.add(lAfterInit);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "openGlUsable", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lRet));
        il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "computeAvailable", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lRet));
        il.add(new MethodInsnNode(INVOKESTATIC, GPU_MESH_TRIAL, "runPending", "()V", false));
        il.add(new MethodInsnNode(INVOKESTATIC, GPU_MESH_QUEUE, "drain", "()V", false));
        il.add(lRet);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new InsnNode(RETURN));

        writeVerifiedClass(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 3. GpuSelfTest
    // -------------------------------------------------------------------------
    private static int patchGpuSelfTest(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        if (hasField(cn, "oalgo$vulkanSelfTestPatched", "Z")) {
            return 0;
        }
        if (!apply) {
            return 1;
        }
        addMarker(cn, "oalgo$vulkanSelfTestPatched");
        renameMethod(cn, "runOnce", "()Z", "oalgo$runOnceImpl");

        MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "runOnce", "()Z", null, null);
        InsnList il = m.instructions;
        LabelNode lCheckCap = new LabelNode();
        LabelNode lSkip = new LabelNode();
        LabelNode lSkipSync = new LabelNode();
        LabelNode lSkipDone = new LabelNode();
        LabelNode lSkipCatch = new LabelNode();
        LabelNode lRun = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, GPU_SELF_TEST, "passed", "L" + BOOL + ";"));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lCheckCap));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BOOL, "booleanValue", "()Z", false));
        il.add(new InsnNode(IRETURN));

        il.add(lCheckCap);
        il.add(new FrameNode(F_FULL, 1, new Object[] { BOOL }, 0, new Object[0]));
        il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "get", "()" + GL_CAP_DESC, false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lSkip));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, GL_CAP, "tier", GL_TIER_DESC));
        il.add(new FieldInsnNode(GETSTATIC, GL_TIER, "COMPUTE", GL_TIER_DESC));
        il.add(new JumpInsnNode(IF_ACMPNE, lSkip));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, PERF_HELPER, "isComputeCapUsable", "(" + GL_CAP_DESC + ")Z", false));
        il.add(new JumpInsnNode(IFNE, lRun));

        il.add(lSkip);
        il.add(new FrameNode(F_FULL, 2, new Object[] { BOOL, GL_CAP }, 0, new Object[0]));
        il.add(new LdcInsnNode(Type.getObjectType(GPU_SELF_TEST)));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new InsnNode(MONITORENTER));
        il.add(lSkipSync);
        il.add(new FieldInsnNode(GETSTATIC, GPU_SELF_TEST, "passed", "L" + BOOL + ";"));
        il.add(new JumpInsnNode(IFNONNULL, lSkipDone));
        il.add(new FieldInsnNode(GETSTATIC, BOOL, "FALSE", "L" + BOOL + ";"));
        il.add(new FieldInsnNode(PUTSTATIC, GPU_SELF_TEST, "passed", "L" + BOOL + ";"));
        il.add(lSkipDone);
        il.add(new FrameNode(F_FULL, 3, new Object[] { BOOL, GL_CAP, OBJ }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(MONITOREXIT));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        il.add(lSkipCatch);
        il.add(new FrameNode(F_FULL, 3, new Object[] { BOOL, GL_CAP, OBJ }, 1, new Object[] { THROW }));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(MONITOREXIT));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ATHROW));

        il.add(lRun);
        il.add(new FrameNode(F_FULL, 2, new Object[] { BOOL, GL_CAP }, 0, new Object[0]));
        il.add(new MethodInsnNode(INVOKESTATIC, GPU_SELF_TEST, "oalgo$runOnceImpl", "()Z", false));
        il.add(new InsnNode(IRETURN));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lSkipSync, lSkipDone, lSkipCatch, null));
        cn.methods.add(m);

        writeVerifiedClass(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 4 & 5. GpuMeshQueue / GpuMeshTrial compute guards
    // -------------------------------------------------------------------------
    private static int patchGpuMeshGuard(
            Path p, String methodName, String desc, String implName, String marker, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        if (hasField(cn, marker, "Z")) {
            return 0;
        }
        if (!apply) {
            return 1;
        }
        addMarker(cn, marker);
        renameMethod(cn, methodName, desc, implName);

        MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, methodName, desc, null, null);
        InsnList il = m.instructions;
        LabelNode lGo = new LabelNode();
        il.add(new MethodInsnNode(INVOKESTATIC, GL_CAP, "computeAvailable", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lGo));
        il.add(new InsnNode(RETURN));
        il.add(lGo);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, implName, desc, false));
        il.add(new InsnNode(RETURN));
        cn.methods.add(m);

        writeVerifiedClass(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 6. ExtendedLod.refresh(int): downgrade non-fatal fallback WARN -> INFO
    // -------------------------------------------------------------------------
    private static int patchExtendedLod(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        if (hasField(cn, "oalgo$extLodInfoPatched", "Z")) {
            return 0;
        }
        if (!apply) {
            return 1;
        }
        MethodNode m = requireMethod(cn, "refresh", "(I)V");
        int changed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEINTERFACE
                    && LOGGER.equals(mi.owner)
                    && "warn".equals(mi.name)
                    && ("(L" + STR + ";L" + OBJ + ";)V").equals(mi.desc)) {
                mi.name = "info";
                changed++;
            }
        }
        if (changed != 1) {
            throw new IllegalStateException("Expected 1 LOGGER.warn in ExtendedLod.refresh(int), found " + changed);
        }
        addMarker(cn, "oalgo$extLodInfoPatched");
        writeVerifiedClass(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 7. ColumnWriter: 1-slot MRU idFor cache + direct reversed long[] flush
    // -------------------------------------------------------------------------
    private static int patchColumnWriter(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        if (hasField(cn, "oalgo$columnWriterOptPatched", "Z")) {
            return 0;
        }
        if (!apply) {
            return 1;
        }
        addMarker(cn, "oalgo$columnWriterOptPatched");
        ensureField(cn, ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$lastBlock", "L" + DH_BLK_WRAP + ";", null);
        ensureField(cn, ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$lastBiome", "L" + DH_BIO_WRAP + ";", null);
        ensureField(cn, ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$lastId", "I", null);

        // Reset MRU cache in beginSection(FullDataSourceV2, EDhApiWorldGenerationStep)
        {
            MethodNode m = requireMethod(cn, "beginSection", "(L" + FDS + ";L" + GEN_STEP + ";)V");
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(ALOAD, 0));
            pre.add(new InsnNode(ACONST_NULL));
            pre.add(new FieldInsnNode(PUTFIELD, COL_WRITER, "oalgo$lastBlock", "L" + DH_BLK_WRAP + ";"));
            pre.add(new VarInsnNode(ALOAD, 0));
            pre.add(new InsnNode(ACONST_NULL));
            pre.add(new FieldInsnNode(PUTFIELD, COL_WRITER, "oalgo$lastBiome", "L" + DH_BIO_WRAP + ";"));
            pre.add(new VarInsnNode(ALOAD, 0));
            pre.add(new InsnNode(ICONST_M1));
            pre.add(new FieldInsnNode(PUTFIELD, COL_WRITER, "oalgo$lastId", "I"));
            m.instructions.insert(pre);
        }

        // Initialize oalgo$lastId = -1 in <init>(III)V
        {
            MethodNode init = requireMethod(cn, "<init>", "(III)V");
            for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == RETURN) {
                    InsnList pre = new InsnList();
                    pre.add(new VarInsnNode(ALOAD, 0));
                    pre.add(new InsnNode(ICONST_M1));
                    pre.add(new FieldInsnNode(PUTFIELD, COL_WRITER, "oalgo$lastId", "I"));
                    init.instructions.insertBefore(n, pre);
                    break;
                }
            }
        }

        // Wrap idFor with 1-slot MRU cache
        {
            String desc = "(L" + DH_BLK_WRAP + ";L" + DH_BIO_WRAP + ";)I";
            renameMethod(cn, "idFor", desc, "oalgo$idForImpl");
            MethodNode m = new MethodNode(ACC_PRIVATE, "idFor", desc, null,
                new String[] { "com/seibel/distanthorizons/core/util/objects/DataCorruptedException" });
            InsnList il = m.instructions;
            LabelNode lMiss = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, COL_WRITER, "oalgo$lastId", "I"));
            il.add(new JumpInsnNode(IFLT, lMiss));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, COL_WRITER, "oalgo$lastBlock", "L" + DH_BLK_WRAP + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPNE, lMiss));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, COL_WRITER, "oalgo$lastBiome", "L" + DH_BIO_WRAP + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IF_ACMPNE, lMiss));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, COL_WRITER, "oalgo$lastId", "I"));
            il.add(new InsnNode(IRETURN));

            il.add(lMiss);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESPECIAL, COL_WRITER, "oalgo$idForImpl", desc, false));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, COL_WRITER, "oalgo$lastBlock", "L" + DH_BLK_WRAP + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, COL_WRITER, "oalgo$lastBiome", "L" + DH_BIO_WRAP + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new FieldInsnNode(PUTFIELD, COL_WRITER, "oalgo$lastId", "I"));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // Optimize flush(FullDataSourceV2, int, int)
        {
            MethodNode m = requireMethod(cn, "flush", "(L" + FDS + ";II)V");
            resetMethod(m);
            InsnList il = m.instructions;
            LabelNode lAfterLog = new LabelNode();
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lLoopEnd = new LabelNode();
            LabelNode lSet = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, COL_WRITER, "spanLog", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lAfterLog));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, COL_WRITER, "spanLog", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "clear", "()V", true));

            il.add(lAfterLog);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, COL_WRITER, "spans", "L" + LONG_LIST + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 4)); // n
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFNE, lNonEmpty));
            il.add(new TypeInsnNode(NEW, LONG_LIST));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKESPECIAL, LONG_LIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 5)); // out
            il.add(new JumpInsnNode(GOTO, lSet));

            il.add(lNonEmpty);
            il.add(new FrameNode(F_FULL, 5, new Object[] { COL_WRITER, FDS, INTEGER, INTEGER, INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, COL_WRITER, "spans", "L" + LONG_LIST + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, 6)); // src
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IntInsnNode(NEWARRAY, T_LONG));
            il.add(new VarInsnNode(ASTORE, 7)); // dst
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 8)); // last = n - 1
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 9)); // i = 0

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 10,
                new Object[] { COL_WRITER, FDS, INTEGER, INTEGER, INTEGER, TOP, "[J", "[J", INTEGER, INTEGER },
                0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPGE, lLoopEnd));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(LALOAD));
            il.add(new InsnNode(LASTORE));
            il.add(new org.objectweb.asm.tree.IincInsnNode(9, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lLoopEnd);
            il.add(new FrameNode(F_FULL, 10,
                new Object[] { COL_WRITER, FDS, INTEGER, INTEGER, INTEGER, TOP, "[J", "[J", INTEGER, INTEGER },
                0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, LONG_LIST, "wrap", "([JI)L" + LONG_LIST + ";", false));
            il.add(new VarInsnNode(ASTORE, 5));

            il.add(lSet);
            il.add(new FrameNode(F_FULL, 6,
                new Object[] { COL_WRITER, FDS, INTEGER, INTEGER, INTEGER, LONG_LIST },
                0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, COL_WRITER, "sectionStep", "L" + GEN_STEP + ";"));
            il.add(new FieldInsnNode(GETSTATIC, COL_WRITER, "COMPRESSION", "L" + COMP_MODE + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FDS, "setSingleColumn",
                "(L" + LONG_LIST + ";IIL" + GEN_STEP + ";L" + COMP_MODE + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, COL_WRITER, "spans", "L" + LONG_LIST + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "clear", "()V", false));
            il.add(new InsnNode(RETURN));
        }

        writeVerifiedClass(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 8. SeedWorldGenerator
    // -------------------------------------------------------------------------
    private static int patchSeedWorldGenerator(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        if (hasField(cn, "oalgo$swgOptPatched", "Z")) {
            return 0;
        }
        if (!apply) {
            return 1;
        }
        addMarker(cn, "oalgo$swgOptPatched");
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$seenCapped", "Z", null);
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$clientBiomesUnavailable", "Z", null);

        // 8a. Fast-path blockWrapper(BlockState)
        {
            String desc = "(L" + BLOCK_STATE + ";)L" + DH_BLK_WRAP + ";";
            renameMethod(cn, "blockWrapper", desc, "oalgo$blockWrapperImpl");
            MethodNode m = new MethodNode(ACC_PRIVATE, "blockWrapper", desc, null, null);
            InsnList il = m.instructions;
            LabelNode lMiss = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SWG, "blockWrappers", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lMiss));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(CHECKCAST, DH_BLK_WRAP));
            il.add(new InsnNode(ARETURN));
            il.add(lMiss);
            il.add(new FrameNode(F_FULL, 3, new Object[] { SWG, BLOCK_STATE, OBJ }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, SWG, "oalgo$blockWrapperImpl", desc, false));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }

        // 8b. Fast-path biomeWrapper(Holder)
        {
            String desc = "(L" + HOLDER + ";)L" + DH_BIO_WRAP + ";";
            renameMethod(cn, "biomeWrapper", desc, "oalgo$biomeWrapperImpl");
            MethodNode m = new MethodNode(ACC_PRIVATE, "biomeWrapper", desc, null, null);
            InsnList il = m.instructions;
            LabelNode lMiss = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SWG, "renderBiomes", "()L" + REGISTRY + ";", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SWG, "biomeWrappers", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lMiss));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(CHECKCAST, DH_BIO_WRAP));
            il.add(new InsnNode(ARETURN));
            il.add(lMiss);
            il.add(new FrameNode(F_FULL, 3, new Object[] { SWG, HOLDER, OBJ }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, SWG, "oalgo$biomeWrapperImpl", desc, false));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }

        // 8c. renderBiomes(): latch oalgo$clientBiomesUnavailable on LinkageError
        {
            MethodNode m = requireMethod(cn, "renderBiomes", "()L" + REGISTRY + ";");
            resetMethod(m);
            InsnList il = m.instructions;
            LabelNode lCheckAvail = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatchLink = new LabelNode();
            LabelNode lCatchRun = new LabelNode();
            LabelNode lHave = new LabelNode();
            LabelNode lNonNull = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SWG, "renderBiomes", "L" + REGISTRY + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lCheckAvail));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lCheckAvail);
            il.add(new FrameNode(F_FULL, 2, new Object[] { SWG, REGISTRY }, 0, new Object[0]));
            il.add(new FieldInsnNode(GETSTATIC, SWG, "oalgo$clientBiomesUnavailable", "Z"));
            il.add(new JumpInsnNode(IFEQ, lTryStart));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lTryStart);
            il.add(new FrameNode(F_FULL, 2, new Object[] { SWG, REGISTRY }, 0, new Object[0]));
            il.add(new MethodInsnNode(INVOKESTATIC, CLIENT_BIOMES, "live", "()L" + REGISTRY + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(lTryEnd);
            il.add(new JumpInsnNode(GOTO, lHave));

            il.add(lCatchLink);
            il.add(new FrameNode(F_FULL, 2, new Object[] { SWG, REGISTRY }, 1, new Object[] { "java/lang/LinkageError" }));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, SWG, "oalgo$clientBiomesUnavailable", "Z"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lCatchRun);
            il.add(new FrameNode(F_FULL, 2, new Object[] { SWG, REGISTRY }, 1, new Object[] { "java/lang/RuntimeException" }));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lHave);
            il.add(new FrameNode(F_FULL, 3, new Object[] { SWG, REGISTRY, REGISTRY }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNONNULL, lNonNull));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
            il.add(lNonNull);
            il.add(new FrameNode(F_FULL, 3, new Object[] { SWG, REGISTRY, REGISTRY }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, SWG, "renderBiomes", "L" + REGISTRY + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SWG, "biomeWrappers", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            il.add(new FieldInsnNode(GETSTATIC, SEED_RENDERER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("Seed Renderer: biome colours for {} are now read from the registry this game is playing with"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SWG, "levelWrapper", "Lcom/seibel/distanthorizons/api/interfaces/world/IDhApiLevelWrapper;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "com/seibel/distanthorizons/api/interfaces/world/IDhApiLevelWrapper", "getDhIdentifier", "()L" + STR + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LOGGER, "info", "(L" + STR + ";L" + OBJ + ";)V", true));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchLink, "java/lang/LinkageError"));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchRun, "java/lang/RuntimeException"));
        }

        // 8d. recordRequest(IIB)V: cap SEEN_POSITIONS at 262,144 entries
        {
            MethodNode m = requireMethod(cn, "recordRequest", "(IIB)V");
            resetMethod(m);
            InsnList il = m.instructions;
            LabelNode lAfterDetail = new LabelNode();
            LabelNode lExit = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lNotDup = new LabelNode();
            LabelNode lUnlock = new LabelNode();
            LabelNode lCatch = new LabelNode();

            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFLT, lAfterDetail));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, SWG, "PER_DETAIL", "Ljava/util/concurrent/atomic/AtomicLongArray;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicLongArray", "length", "()I", false));
            il.add(new JumpInsnNode(IF_ICMPGE, lAfterDetail));
            il.add(new FieldInsnNode(GETSTATIC, SWG, "PER_DETAIL", "Ljava/util/concurrent/atomic/AtomicLongArray;"));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicLongArray", "incrementAndGet", "(I)J", false));
            il.add(new InsnNode(POP2));

            il.add(lAfterDetail);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new FieldInsnNode(GETSTATIC, SWG, "oalgo$seenCapped", "Z"));
            il.add(new JumpInsnNode(IFNE, lExit));

            // key = ((long) detail << 56) ^ ((long) x << 28) ^ ((long) z & 0xFFFFFFFL)
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(I2L));
            il.add(new IntInsnNode(BIPUSH, 56));
            il.add(new InsnNode(LSHL));
            il.add(new VarInsnNode(ILOAD, 0));
            il.add(new InsnNode(I2L));
            il.add(new IntInsnNode(BIPUSH, 28));
            il.add(new InsnNode(LSHL));
            il.add(new InsnNode(LXOR));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(I2L));
            il.add(new LdcInsnNode(268435455L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(LXOR));
            il.add(new VarInsnNode(LSTORE, 3)); // key (3,4)

            il.add(new FieldInsnNode(GETSTATIC, SWG, "SEEN_POSITIONS", "L" + LONG_SET + ";"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new InsnNode(MONITORENTER));

            il.add(lTryStart);
            il.add(new FieldInsnNode(GETSTATIC, SWG, "oalgo$seenCapped", "Z"));
            il.add(new JumpInsnNode(IFNE, lUnlock));
            il.add(new FieldInsnNode(GETSTATIC, SWG, "SEEN_POSITIONS", "L" + LONG_SET + ";"));
            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_SET, "add", "(J)Z", false));
            il.add(new JumpInsnNode(IFNE, lNotDup));
            il.add(new FieldInsnNode(GETSTATIC, SWG, "REPEAT_REQUESTS", "Ljava/util/concurrent/atomic/AtomicLong;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicLong", "incrementAndGet", "()J", false));
            il.add(new InsnNode(POP2));
            il.add(new JumpInsnNode(GOTO, lUnlock));

            il.add(lNotDup);
            il.add(new FrameNode(F_FULL, 5, new Object[] { INTEGER, INTEGER, INTEGER, LONG, LONG_SET }, 0, new Object[0]));
            il.add(new FieldInsnNode(GETSTATIC, SWG, "SEEN_POSITIONS", "L" + LONG_SET + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_SET, "size", "()I", false));
            il.add(new LdcInsnNode(262144));
            il.add(new JumpInsnNode(IF_ICMPLT, lUnlock));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, SWG, "oalgo$seenCapped", "Z"));

            il.add(lUnlock);
            il.add(new FrameNode(F_FULL, 5, new Object[] { INTEGER, INTEGER, INTEGER, LONG, LONG_SET }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lExit);
            il.add(new FrameNode(F_FULL, 3, new Object[] { INTEGER, INTEGER, INTEGER }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 5, new Object[] { INTEGER, INTEGER, INTEGER, LONG, LONG_SET }, 1, new Object[] { THROW }));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ATHROW));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lUnlock, lCatch, null));
        }

        // 8e. Reset oalgo$seenCapped in oalgo$clearSeenPositions()
        {
            MethodNode m = requireMethod(cn, "oalgo$clearSeenPositions", "()V");
            InsnList pre = new InsnList();
            pre.add(new InsnNode(ICONST_0));
            pre.add(new FieldInsnNode(PUTSTATIC, SWG, "oalgo$seenCapped", "Z"));
            m.instructions.insert(pre);
        }

        writeVerifiedClass(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 9. SeedRetrievalQueue: dedup in-flight requests + cancellation + NPE fix
    // -------------------------------------------------------------------------
    private static int patchSeedRetrievalQueue(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        if (hasField(cn, "oalgo$retrievalDedupPatched", "Z")) {
            return 0;
        }
        if (!apply) {
            return 1;
        }
        addMarker(cn, "oalgo$retrievalDedupPatched");
        ensureField(cn, ACC_PRIVATE | ACC_FINAL | ACC_SYNTHETIC, "oalgo$pending", "L" + CHM + ";", null);

        // Initialize oalgo$pending in <init>
        {
            MethodNode init = requireMethod(cn, "<init>", "(L" + SWG + ";L" + STR + ";)V");
            AbstractInsnNode ret = null;
            for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == RETURN) {
                    ret = n;
                }
            }
            if (ret == null) {
                throw new IllegalStateException("SeedRetrievalQueue.<init> missing RETURN");
            }
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(ALOAD, 0));
            pre.add(new TypeInsnNode(NEW, CHM));
            pre.add(new InsnNode(DUP));
            pre.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "()V", false));
            pre.add(new FieldInsnNode(PUTFIELD, SRQ, "oalgo$pending", "L" + CHM + ";"));
            init.instructions.insertBefore(ret, pre);
        }

        // Helper: oalgo$cancelledFuture(String)CompletableFuture
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$cancelledFuture", "(L" + STR + ";)L" + CF + ";", null, null);
            InsnList il = m.instructions;
            il.add(new TypeInsnNode(NEW, CANCEL_EX));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, CANCEL_EX, "<init>", "(L" + STR + ";)V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, CF, "failedFuture", "(L" + THROW + ";)L" + CF + ";", false));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }

        // Helper: oalgo$onDone(Long, CompletableFuture, Object, Throwable)V
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC,
                "oalgo$onDone", "(L" + LONG_OBJ + ";L" + CF + ";L" + OBJ + ";L" + THROW + ";)V", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SRQ, "oalgo$pending", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "remove", "(L" + OBJ + ";L" + OBJ + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // Wrap submitRetrievalTask(JB)CompletableFuture
        {
            String desc = "(JB)L" + CF + ";";
            renameMethod(cn, "submitRetrievalTask", desc, "oalgo$submitRetrievalTaskImpl");
            MethodNode m = new MethodNode(ACC_PUBLIC, "submitRetrievalTask", desc, null, null);
            InsnList il = m.instructions;
            LabelNode lNotClosed = new LabelNode();
            LabelNode lNewOk = new LabelNode();
            LabelNode lInvokeStart = new LabelNode();
            LabelNode lInvokeEnd = new LabelNode();
            LabelNode lInvokeCatch = new LabelNode();
            LabelNode lNonNullReal = new LabelNode();
            LabelNode lReplaced = new LabelNode();

            // Local slots: 0=this, 1..2=pos(J), 3=detail(B/I), 4=key(Long), 5=sentinel(CF), 6=real(CF)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SRQ, "closed", "Z"));
            il.add(new JumpInsnNode(IFEQ, lNotClosed));
            il.add(new LdcInsnNode("SeedGen queue closed"));
            il.add(new MethodInsnNode(INVOKESTATIC, SRQ, "oalgo$cancelledFuture", "(L" + STR + ";)L" + CF + ";", false));
            il.add(new InsnNode(ARETURN));

            il.add(lNotClosed);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, LONG_OBJ, "valueOf", "(J)L" + LONG_OBJ + ";", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new TypeInsnNode(NEW, CF));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, CF, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SRQ, "oalgo$pending", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "putIfAbsent", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new JumpInsnNode(IFNULL, lNewOk));
            il.add(new LdcInsnNode("SeedGen duplicate section request"));
            il.add(new MethodInsnNode(INVOKESTATIC, SRQ, "oalgo$cancelledFuture", "(L" + STR + ";)L" + CF + ";", false));
            il.add(new InsnNode(ARETURN));

            il.add(lNewOk);
            il.add(new FrameNode(F_FULL, 5, new Object[] { SRQ, LONG, INTEGER, LONG_OBJ, CF }, 0, new Object[0]));
            il.add(lInvokeStart);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKESPECIAL, SRQ, "oalgo$submitRetrievalTaskImpl", desc, false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(lInvokeEnd);

            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNONNULL, lNonNullReal));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SRQ, "oalgo$pending", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "remove", "(L" + OBJ + ";L" + OBJ + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new LdcInsnNode("SeedGen queue closed"));
            il.add(new MethodInsnNode(INVOKESTATIC, SRQ, "oalgo$cancelledFuture", "(L" + STR + ";)L" + CF + ";", false));
            il.add(new InsnNode(ARETURN));

            il.add(lNonNullReal);
            il.add(new FrameNode(F_FULL, 6, new Object[] { SRQ, LONG, INTEGER, LONG_OBJ, CF, CF }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SRQ, "oalgo$pending", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "replace", "(L" + OBJ + ";L" + OBJ + ";L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lReplaced));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CF, "cancel", "(Z)Z", false));
            il.add(new InsnNode(POP));
            il.add(new LdcInsnNode("SeedGen section cancelled"));
            il.add(new MethodInsnNode(INVOKESTATIC, SRQ, "oalgo$cancelledFuture", "(L" + STR + ";)L" + CF + ";", false));
            il.add(new InsnNode(ARETURN));

            il.add(lReplaced);
            il.add(new FrameNode(F_FULL, 6, new Object[] { SRQ, LONG, INTEGER, LONG_OBJ, CF, CF }, 0, new Object[0]));
            Handle bsm = new Handle(H_INVOKESTATIC, LMF, "metafactory", LMF_DESC, false);
            Handle target = new Handle(H_INVOKESPECIAL, SRQ, "oalgo$onDone",
                "(L" + LONG_OBJ + ";L" + CF + ";L" + OBJ + ";L" + THROW + ";)V", false);
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InvokeDynamicInsnNode(
                "accept",
                "(L" + SRQ + ";L" + LONG_OBJ + ";L" + CF + ";)Ljava/util/function/BiConsumer;",
                bsm,
                Type.getMethodType("(L" + OBJ + ";L" + OBJ + ";)V"),
                target,
                Type.getMethodType("(L" + OBJ + ";L" + THROW + ";)V")));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CF, "whenComplete", "(Ljava/util/function/BiConsumer;)L" + CF + ";", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ARETURN));

            il.add(lInvokeCatch);
            il.add(new FrameNode(F_FULL, 5, new Object[] { SRQ, LONG, INTEGER, LONG_OBJ, CF }, 1, new Object[] { THROW }));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SRQ, "oalgo$pending", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "remove", "(L" + OBJ + ";L" + OBJ + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ATHROW));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lInvokeStart, lInvokeEnd, lInvokeCatch, null));
            cn.methods.add(m);
        }

        // Replace requestPosExistsWhere(IPrimitiveLongConsumer)Z
        {
            MethodNode m = requireMethod(cn, "requestPosExistsWhere", "(L" + LONG_CONSUMER + ";)Z");
            resetMethod(m);
            InsnList il = m.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lFalse = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SRQ, "oalgo$pending", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "keySet", "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap$KeySetView", "iterator", "()Ljava/util/Iterator;", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 3, new Object[] { SRQ, LONG_CONSUMER, "java/util/Iterator" }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lFalse));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, LONG_OBJ));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_OBJ, "longValue", "()J", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LONG_CONSUMER, "accept", "(J)Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lFalse);
            il.add(new FrameNode(F_FULL, 3, new Object[] { SRQ, LONG_CONSUMER, "java/util/Iterator" }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }

        // Replace removeRetrievalRequestIf(IPrimitiveLongConsumer)V
        {
            MethodNode m = requireMethod(cn, "removeRetrievalRequestIf", "(L" + LONG_CONSUMER + ";)V");
            resetMethod(m);
            InsnList il = m.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SRQ, "oalgo$pending", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "entrySet", "()Ljava/util/Set;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 3, new Object[] { SRQ, LONG_CONSUMER, "java/util/Iterator" }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, LONG_OBJ));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_OBJ, "longValue", "()J", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LONG_CONSUMER, "accept", "(J)Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, CF));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CF, "cancel", "(Z)Z", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(F_FULL, 3, new Object[] { SRQ, LONG_CONSUMER, "java/util/Iterator" }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }

        // Wrap close()V: cancel & clear oalgo$pending before closing workers
        {
            renameMethod(cn, "close", "()V", "oalgo$closeImpl");
            MethodNode m = new MethodNode(ACC_PUBLIC, "close", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SRQ, "oalgo$pending", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "values", "()Ljava/util/Collection;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 2, new Object[] { SRQ, "java/util/Iterator" }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, CF));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CF, "cancel", "(Z)Z", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(F_FULL, 2, new Object[] { SRQ, "java/util/Iterator" }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, SRQ, "oalgo$pending", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, SRQ, "oalgo$closeImpl", "()V", false));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        writeVerifiedClass(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // Shared ASM helpers
    // -------------------------------------------------------------------------
    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) {
                return true;
            }
        }
        return false;
    }

    private static void ensureField(ClassNode cn, int access, String name, String desc, Object value) {
        if (!hasField(cn, name, desc)) {
            cn.fields.add(new FieldNode(access, name, desc, null, value));
        }
    }

    private static void addMarker(ClassNode cn, String name) {
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, name, "Z", Integer.valueOf(1));
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static void resetMethod(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.visibleLocalVariableAnnotations = null;
        mn.invisibleLocalVariableAnnotations = null;
    }

    private static void renameMethod(ClassNode cn, String name, String desc, String newName) {
        for (MethodNode mn : cn.methods) {
            if (newName.equals(mn.name) && desc.equals(mn.desc)) {
                throw new IllegalStateException("Target impl already exists: " + cn.name + "." + newName + desc);
            }
        }
        MethodNode orig = requireMethod(cn, name, desc);
        orig.name = newName;
        int keepStatic = orig.access & ACC_STATIC;
        orig.access = ACC_PRIVATE | ACC_SYNTHETIC | keepStatic;
        orig.visibleAnnotations = null;
        orig.invisibleAnnotations = null;
    }

    private static ClassNode readClass(Path p) throws Exception {
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void checkUniqueMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            String key = fn.name + ":" + fn.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + key);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            String key = mn.name + mn.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + key);
            }
        }
    }

    private static void writeVerifiedClass(Path p, ClassNode cn) throws Exception {
        if (cn.version > 69) {
            throw new IllegalStateException("Class major > 69 in " + cn.name + ": " + cn.version);
        }
        checkUniqueMembers(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassReader crCheck = new ClassReader(out);
        crCheck.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);

        ClassNode verifyNode = new ClassNode();
        new ClassReader(out).accept(verifyNode, 0);
        for (MethodNode mn : verifyNode.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verifyNode.name, mn);
        }
        Files.write(p, out);
    }
}
"""


def run_asm(mode: str, work_dir: pathlib.Path, extract_dir: pathlib.Path, asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    javac, java = find_java_tools()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "S70SeedGenVulkanPatcher.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

    comp = subprocess.run([javac, "--release", "25", "-cp", cp, str(src)], capture_output=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout.decode("utf-8", errors="replace"))
        sys.stderr.write(comp.stderr.decode("utf-8", errors="replace"))
        return 2

    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "S70SeedGenVulkanPatcher", mode, str(extract_dir)],
        capture_output=True,
    )
    stdout = res.stdout.decode("utf-8", errors="replace")
    stderr = res.stderr.decode("utf-8", errors="replace")
    if stdout:
        sys.stdout.write(stdout)
    if stderr:
        sys.stderr.write(stderr)
    return res.returncode


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".s70_sg_vk_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        entries: list[tuple[zipfile.ZipInfo, bytes]] = []
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                entries.append((info, data))

        entries.sort(key=lambda item: item[0].filename)
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info, data in entries:
                out_info = zipfile.ZipInfo(info.filename, date_time=ZIP_DT)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b""
                if info.is_dir() or (
                    info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                ):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)

        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def resolve_jar(target: str) -> pathlib.Path:
    p = pathlib.Path(target).resolve()
    if p.is_dir():
        return p / TARGET_JAR_NAME
    return p


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Fix DistantHorizonsSeedGen 0.9.1 Vulkan fallback, probe noise, mesher caching/alloc, and duplicate LOD gen."
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--check", metavar="JAR_OR_DIR", help="Read-only check; exit 0 iff already patched")
    mode_group.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply idempotently in place")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars")
    args = parser.parse_args(argv)

    target = args.check if args.check else args.apply
    jar_path = resolve_jar(target)
    if not jar_path.is_file():
        sys.stderr.write(f"ERROR: JAR not found: {jar_path}\n")
        return 2

    with tempfile.TemporaryDirectory(prefix="s70_sg_vk_") as td:
        work_dir = pathlib.Path(td)
        extract_dir = work_dir / "classes"
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for entry in TARGET_ENTRIES:
                if entry not in names:
                    sys.stderr.write(f"ERROR: Missing entry in JAR: {entry}\n")
                    return 2
                dst = extract_dir / entry
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(entry))

        mode = "apply" if args.apply else "check"
        rc = run_asm(mode, work_dir, extract_dir, args.asm_dir)
        if rc != 0:
            return rc

        if args.apply:
            replacements = {entry: (extract_dir / entry).read_bytes() for entry in TARGET_ENTRIES}
            rewrite_jar_deterministic(jar_path, replacements)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
