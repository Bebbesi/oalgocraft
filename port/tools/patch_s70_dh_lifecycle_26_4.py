#!/usr/bin/env python3
"""S70 DH Lifecycle & Disconnect Cleanup Patcher (MC 26.4 / NeoForge 26.4.0.32-beta).

Deterministic, idempotent --check / --apply / --self-test OW2 ASM 9.x patcher for:
  DistantHorizons-3.4.1-26.4-fabric-neoforge.jar

Root causes fixed (9 classes; preserves all existing DH patchers incl. w4, w5, w6,
log27, logfix_a, v23_idle_fastpath, v21_disconnect, srvhh_08, oalgo_preset):
  1. com/seibel/distanthorizons/core/level/ClientLevelModule.class
     - startRenderer(): fast-path return when already closed or ClientRenderStateRef != null
       (avoids eagerly constructing/closing a full LodQuadTree, thread pool, and
       BeaconRenderHandler box group and eliminates "Renderer already started for [...]"
       WARN spam on rapid dimension switches). Concurrent CAS-loser path logs DEBUG and
       closes the duplicate; concurrent close() cleans up immediately (no zombie state).
     - stopRenderer(): atomic getAndSet(null) eliminates spurious "Tried to stop the
       renderer... when it was not started" WARN and concurrent double-close races.
     - close(): marks oalgo$closed=true, atomically drains ClientRenderStateRef once,
       clears genericRendererRegister (prevents BeaconRenderHandler box-group leaks),
       and safely removes fullDataSourceProvider listener.
     - clientTick(): view-diameter rebuild uses oalgo$replaceRenderState() with CAS +
       oalgo$closed checks so stopRenderer()/close() cannot resurrect a zombie quadtree.
       Preserves entry guard ClientApi.oalgo$isRenderingDisabled().
  2. com/seibel/distanthorizons/core/world/DhClientServerWorld.class
     - lambda$getOrLoadLevel$2(): guards startRenderer() with !level.isRendering() and
       validates clientLevelWrapperSetByDhLevel entry exists before starting/attaching
       (stops unconditional startRenderer() during overworld <-> dimension transitions
       within the 30s ClientLevelWrapper cleanup window).
     - getOrLoadLevel(): after computeIfAbsent returns (outside CHM bin lock), evicts
       superseded stale ClientLevelWrapper instances for the same DhClientServerLevel so
       old ClientLevel instances and blockColorCacheByBlockState maps are freed immediately.
     - unloadLevel(): removes TOCTOU/NPE races, synchronizes wrapper-set mutation, and
       drains/unloads associated client wrappers when a server level unloads.
     - close(): idempotent via oalgo$closed; skips super.close() (which double-closed
       levels and logged Closed DhWorld twice!); deduplicates levels via IdentityHashMap,
       unloads all tracked ClientLevelWrappers (not just current), clears BOTH maps,
       cancels clientTickTimer, closes each unique level exactly once, and logs once.
     - lambda$close$0(): wraps close() in try/catch/finally completing closeFuture so
       shutdown joins can never hang permanently.
  3. com/seibel/distanthorizons/core/world/AbstractDhServerWorld.class
     - close(): idempotent via oalgo$serverWorldClosed and deduplicates levels via
       IdentityHashMap (fixes duplicate closes on multi-keyed maps & double-close).
     - lambda$close$0(): try/catch/finally completing closeFuture.
  4. com/seibel/distanthorizons/core/world/DhClientWorld.class
     - unloadLevel(): null-guards wrapperSet / removed level, synchronizes wrapperSet
       mutation, and removes empty wrapperSet entries from clientLevelWrapperSetByDhId.
     - close(): idempotent synchronized guard via oalgo$clientWorldClosed.
     - lambda$close$0(): try/catch/finally completing closeFuture.
  5. com/seibel/distanthorizons/core/level/DhClientServerLevel.class
     - close(): synchronized idempotent guard via oalgo$markClosed() (preserves all
       patch_swarm_w4_dh_race_26_4.py oalgo$* helpers and call sites).
  6. com/seibel/distanthorizons/core/level/DhClientLevel.class
     - close(): synchronized idempotent guard via oalgo$markClosed() (preserves all
       existing markers and patches).
  7. com/seibel/distanthorizons/common/wrappers/world/ClientLevelWrapper.class
     - onUnload(): conditional remove under LEVEL_WRAPPER_REF_BY_CLIENT_LEVEL monitor
       (only removes if entry maps to null or this), nulls dhLevel, and clears
       blockColorCacheByBlockState to release retained tint caches immediately.
  8. com/seibel/distanthorizons/core/api/internal/ServerApi.class
     - serverUnloadEvent(): removes redundant dhWorld.close() before
       SharedApi.setDhWorld(null) (which already closes currentWorld under lock).
  9. com/seibel/distanthorizons/core/render/QuadTree/LodQuadTree.class
     - close(): falls back to inline cleanup task execution if cleanupExecutor is null,
       shut down, terminated, or rejects execution (prevents leaked LodRenderSections).

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS ONLY (never COMPUTE_FRAMES),
explicit F_FULL FrameNodes, CheckClassAdapter + BasicVerifier + duplicate (name, desc)
member checks, signature stripping, ZIP_STORED preservation for nested/JiJ JARs, atomic
replacement, and testzip() integrity verification.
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
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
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
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class S70DhLifecyclePatcher implements Opcodes {
    private static final String DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar";

    private static final String CLM = "com/seibel/distanthorizons/core/level/ClientLevelModule";
    private static final String CRS = CLM + "$ClientRenderState";
    private static final String DCSW = "com/seibel/distanthorizons/core/world/DhClientServerWorld";
    private static final String ADSW = "com/seibel/distanthorizons/core/world/AbstractDhServerWorld";
    private static final String DCW = "com/seibel/distanthorizons/core/world/DhClientWorld";
    private static final String DCSL = "com/seibel/distanthorizons/core/level/DhClientServerLevel";
    private static final String DCL = "com/seibel/distanthorizons/core/level/DhClientLevel";
    private static final String ADSL = "com/seibel/distanthorizons/core/level/AbstractDhServerLevel";
    private static final String CLW = "com/seibel/distanthorizons/common/wrappers/world/ClientLevelWrapper";
    private static final String SERVER_API = "com/seibel/distanthorizons/core/api/internal/ServerApi";
    private static final String LQT = "com/seibel/distanthorizons/core/render/QuadTree/LodQuadTree";

    private static final String CLIENT_API = "com/seibel/distanthorizons/core/api/internal/ClientApi";
    private static final String SHARED_API = "com/seibel/distanthorizons/core/api/internal/SharedApi";
    private static final String ABS_WORLD = "com/seibel/distanthorizons/core/world/AbstractDhWorld";
    private static final String E_WORLD_ENV = "com/seibel/distanthorizons/core/world/EWorldEnvironment";
    private static final String IDH_CLIENT_LVL = "com/seibel/distanthorizons/core/level/IDhClientLevel";
    private static final String IDH_LVL = "com/seibel/distanthorizons/core/level/IDhLevel";
    private static final String I_LVL_WRAP = "com/seibel/distanthorizons/core/wrapperInterfaces/world/ILevelWrapper";
    private static final String I_CLI_WRAP = "com/seibel/distanthorizons/core/wrapperInterfaces/world/IClientLevelWrapper";
    private static final String I_SRV_WRAP = "com/seibel/distanthorizons/core/wrapperInterfaces/world/IServerLevelWrapper";
    private static final String I_API_LVL = "com/seibel/distanthorizons/api/interfaces/world/IDhApiLevelWrapper";
    private static final String UNLOAD_EVENT = "com/seibel/distanthorizons/api/methods/events/abstractEvents/DhApiLevelUnloadEvent";
    private static final String UNLOAD_PARAM = UNLOAD_EVENT + "$EventParam";
    private static final String API_EVENT_INJ = "com/seibel/distanthorizons/coreapi/DependencyInjection/ApiEventInjector";
    private static final String FDSP_V2 = "com/seibel/distanthorizons/core/file/fullDatafile/V2/FullDataSourceProviderV2";
    private static final String UPDATE_LISTENER = "com/seibel/distanthorizons/core/file/fullDatafile/IDataSourceUpdateListenerFunc";
    private static final String GRH = "com/seibel/distanthorizons/core/render/renderer/GenericRenderHandler";
    private static final String SPSM = "com/seibel/distanthorizons/core/multiplayer/server/ServerPlayerStateManager";
    private static final String DH_LOGGER = "com/seibel/distanthorizons/core/logging/DhLogger";

    private static final String OBJECT = "java/lang/Object";
    private static final String STRING = "java/lang/String";
    private static final String SB = "java/lang/StringBuilder";
    private static final String THROWABLE = "java/lang/Throwable";
    private static final String RUNNABLE = "java/lang/Runnable";
    private static final String THREAD = "java/lang/Thread";
    private static final String TIMER = "java/util/Timer";
    private static final String SET = "java/util/Set";
    private static final String MAP = "java/util/Map";
    private static final String COLLECTION = "java/util/Collection";
    private static final String ITERATOR = "java/util/Iterator";
    private static final String ARRAY_LIST = "java/util/ArrayList";
    private static final String COLLECTIONS = "java/util/Collections";
    private static final String IDENTITY_MAP = "java/util/IdentityHashMap";
    private static final String WEAK_REF = "java/lang/ref/WeakReference";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String CF = "java/util/concurrent/CompletableFuture";
    private static final String ATOMIC_REF = "java/util/concurrent/atomic/AtomicReference";
    private static final String TPE = "java/util/concurrent/ThreadPoolExecutor";
    private static final String REJ_EX = "java/util/concurrent/RejectedExecutionException";

    private static final String MARKER = "oalgo$s70DhLifecyclePatched";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    @FunctionalInterface
    private interface ClassPatcher {
        byte[] apply(byte[] original);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: S70DhLifecyclePatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        if (!"apply".equals(mode) && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        int problems = 0;
        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            if (DH_JAR.equals(jarPath.getFileName().toString())) {
                problems += processJar(jarPath, apply);
            } else {
                System.err.println("SKIP_NON_DH: " + jarPath.getFileName());
            }
        }
        if (problems > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, boolean apply) throws IOException {
        String jarName = jarPath.getFileName().toString();
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean hasSignatures = false;
        int issues = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                if (isSignatureEntry(en.nextElement().getName())) {
                    hasSignatures = true;
                }
            }
            issues += checkOrPatch(zf, jarName, CLM + ".class", S70DhLifecyclePatcher::patchClientLevelModule, apply, replacements);
            issues += checkOrPatch(zf, jarName, DCSW + ".class", S70DhLifecyclePatcher::patchDhClientServerWorld, apply, replacements);
            issues += checkOrPatch(zf, jarName, ADSW + ".class", S70DhLifecyclePatcher::patchAbstractDhServerWorld, apply, replacements);
            issues += checkOrPatch(zf, jarName, DCW + ".class", S70DhLifecyclePatcher::patchDhClientWorld, apply, replacements);
            issues += checkOrPatch(zf, jarName, DCSL + ".class", S70DhLifecyclePatcher::patchDhClientServerLevel, apply, replacements);
            issues += checkOrPatch(zf, jarName, DCL + ".class", S70DhLifecyclePatcher::patchDhClientLevel, apply, replacements);
            issues += checkOrPatch(zf, jarName, CLW + ".class", S70DhLifecyclePatcher::patchClientLevelWrapper, apply, replacements);
            issues += checkOrPatch(zf, jarName, SERVER_API + ".class", S70DhLifecyclePatcher::patchServerApi, apply, replacements);
            issues += checkOrPatch(zf, jarName, LQT + ".class", S70DhLifecyclePatcher::patchLodQuadTree, apply, replacements);
        }

        if (issues > 0) {
            return issues;
        }
        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return 0;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s70dhlc.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8);
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp), StandardCharsets.UTF_8)) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureEntry(name)) {
                        continue;
                    }
                    byte[] data = replacements.containsKey(name) ? replacements.get(name) : readEntry(zf, in);
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    boolean stored = in.getMethod() == ZipEntry.STORED
                        || (name.toLowerCase(Locale.ROOT).startsWith("meta-inf/jarjar/")
                            && name.toLowerCase(Locale.ROOT).endsWith(".jar"));
                    writeEntry(zos, in, data, stored);
                }
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + replacements.size() + " classes: "
                + String.join(", ", replacements.keySet()) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return 0;
    }

    private static int checkOrPatch(
            ZipFile zf,
            String jarName,
            String entryName,
            ClassPatcher patcher,
            boolean apply,
            Map<String, byte[]> replacements) throws IOException {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            System.err.println("PRECONDITION_MISMATCH: missing class " + jarName + " :: " + entryName);
            return 1;
        }
        byte[] orig = readEntry(zf, ze);
        try {
            byte[] updated = patcher.apply(orig);
            if (updated != null) {
                if (apply) {
                    verifyClass(updated, jarName + " :: " + entryName);
                    replacements.put(entryName, updated);
                } else {
                    System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + entryName);
                    return 1;
                }
            } else if (!apply) {
                verifyClass(orig, jarName + " :: " + entryName);
            }
            return 0;
        } catch (RuntimeException ex) {
            System.err.println("PATCH_ERROR: " + jarName + " :: " + entryName + " -> " + ex.getMessage());
            ex.printStackTrace(System.err);
            return 1;
        }
    }

    // -------------------------------------------------------------------------
    // 1. ClientLevelModule
    // -------------------------------------------------------------------------
    private static byte[] patchClientLevelModule(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasField(cn, MARKER)) {
            return null;
        }
        requireField(cn, "ClientRenderStateRef", "L" + ATOMIC_REF + ";");
        requireField(cn, "clientLevel", "L" + IDH_CLIENT_LVL + ";");
        requireField(cn, "fullDataSourceProvider", "L" + FDSP_V2 + ";");
        requireField(cn, "genericRendererRegister", "L" + GRH + ";");
        requireField(cn, "LOGGER", "L" + DH_LOGGER + ";");

        MethodNode tick = requireMethod(cn, "clientTick", "()V");
        if (!hasMethodCall(tick, CLIENT_API, "oalgo$isRenderingDisabled", "()Z")) {
            throw new IllegalStateException("Expected idle fast-path guard in ClientLevelModule.clientTick");
        }

        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", Boolean.TRUE);
        ensureField(cn, ACC_PRIVATE | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$closed", "Z", null);

        // startRenderer()
        MethodNode start = requireMethod(cn, "startRenderer", "()V");
        start.instructions.clear();
        start.tryCatchBlocks.clear();
        start.localVariables = null;
        {
            LabelNode lCreate = new LabelNode();
            LabelNode lLostCas = new LabelNode();
            LabelNode lCheckClosed = new LabelNode();
            LabelNode lDone = new LabelNode();
            InsnList il = start.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "oalgo$closed", "Z"));
            il.add(new JumpInsnNode(IFNE, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "ClientRenderStateRef", "L" + ATOMIC_REF + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_REF, "get", "()L" + OBJECT + ";", false));
            il.add(new JumpInsnNode(IFNULL, lCreate));
            il.add(new InsnNode(RETURN));

            il.add(lCreate);
            il.add(new FrameNode(F_FULL, 1, new Object[] { CLM }, 0, new Object[0]));
            il.add(new TypeInsnNode(NEW, CRS));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "clientLevel", "L" + IDH_CLIENT_LVL + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "clientLevel", "L" + IDH_CLIENT_LVL + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, IDH_CLIENT_LVL, "getFullDataProvider", "()L" + FDSP_V2 + ";", true));
            il.add(new MethodInsnNode(INVOKESPECIAL, CRS, "<init>", "(L" + IDH_CLIENT_LVL + ";L" + FDSP_V2 + ";)V", false));
            il.add(new VarInsnNode(ASTORE, 1));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "ClientRenderStateRef", "L" + ATOMIC_REF + ";"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_REF, "compareAndSet", "(L" + OBJECT + ";L" + OBJECT + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lLostCas));
            il.add(new JumpInsnNode(GOTO, lCheckClosed));

            il.add(lLostCas);
            il.add(new FrameNode(F_FULL, 2, new Object[] { CLM, CRS }, 0, new Object[0]));
            il.add(new FieldInsnNode(GETSTATIC, CLM, "LOGGER", "L" + DH_LOGGER + ";"));
            il.add(new LdcInsnNode("Renderer already started concurrently for [{}]. Closing duplicate."));
            il.add(new InsnNode(ICONST_1));
            il.add(new TypeInsnNode(ANEWARRAY, OBJECT));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "clientLevel", "L" + IDH_CLIENT_LVL + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, IDH_CLIENT_LVL, "getClientLevelWrapper", "()L" + I_CLI_WRAP + ";", true));
            il.add(new InsnNode(AASTORE));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_LOGGER, "debug", "(L" + STRING + ";[L" + OBJECT + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CRS, "close", "()V", false));
            il.add(new InsnNode(RETURN));

            il.add(lCheckClosed);
            il.add(new FrameNode(F_FULL, 2, new Object[] { CLM, CRS }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "oalgo$closed", "Z"));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "ClientRenderStateRef", "L" + ATOMIC_REF + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_REF, "compareAndSet", "(L" + OBJECT + ";L" + OBJECT + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CRS, "close", "()V", false));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 1, new Object[] { CLM }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }

        // stopRenderer()
        MethodNode stop = requireMethod(cn, "stopRenderer", "()V");
        stop.instructions.clear();
        stop.tryCatchBlocks.clear();
        stop.localVariables = null;
        {
            LabelNode lDone = new LabelNode();
            InsnList il = stop.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "ClientRenderStateRef", "L" + ATOMIC_REF + ";"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_REF, "getAndSet", "(L" + OBJECT + ";)L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, CRS));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CRS, "close", "()V", false));
            il.add(lDone);
            il.add(new FrameNode(F_FULL, 2, new Object[] { CLM, CRS }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }

        // close()
        MethodNode close = requireMethod(cn, "close", "()V");
        close.instructions.clear();
        close.tryCatchBlocks.clear();
        close.localVariables = null;
        {
            LabelNode lAfterState = new LabelNode();
            LabelNode lAfterGen = new LabelNode();
            LabelNode lDone = new LabelNode();
            InsnList il = close.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTFIELD, CLM, "oalgo$closed", "Z"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "ClientRenderStateRef", "L" + ATOMIC_REF + ";"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_REF, "getAndSet", "(L" + OBJECT + ";)L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, CRS));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lAfterState));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CRS, "close", "()V", false));

            il.add(lAfterState);
            il.add(new FrameNode(F_FULL, 2, new Object[] { CLM, CRS }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "genericRendererRegister", "L" + GRH + ";"));
            il.add(new JumpInsnNode(IFNULL, lAfterGen));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "genericRendererRegister", "L" + GRH + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, GRH, "clear", "()V", false));

            il.add(lAfterGen);
            il.add(new FrameNode(F_FULL, 2, new Object[] { CLM, CRS }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "fullDataSourceProvider", "L" + FDSP_V2 + ";"));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "fullDataSourceProvider", "L" + FDSP_V2 + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FDSP_V2, "removeDataSourceUpdateListener", "(L" + UPDATE_LISTENER + ";)V", false));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 2, new Object[] { CLM, CRS }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }

        // clientTick() view-diameter rebuild: delegate lines 45..85 to oalgo$replaceRenderState(s)
        JumpInsnNode viewEq = null;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && CRS.equals(mi.owner)
                    && "getViewDiameterInBlocks".equals(mi.name)
                    && "()I".equals(mi.desc)) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == IF_ICMPEQ) {
                    viewEq = j;
                    break;
                }
            }
        }
        if (viewEq == null) {
            throw new IllegalStateException("Could not find viewDiameterInBlocks IF_ICMPEQ in clientTick");
        }
        LabelNode targetEq = viewEq.label;
        AbstractInsnNode cur = viewEq.getNext();
        while (cur != null && cur != targetEq) {
            AbstractInsnNode next = cur.getNext();
            tick.instructions.remove(cur);
            cur = next;
        }
        if (cur != targetEq) {
            throw new IllegalStateException("Could not reach viewDiameterInBlocks branch target in clientTick");
        }
        InsnList callReplace = new InsnList();
        callReplace.add(new VarInsnNode(ALOAD, 0));
        callReplace.add(new VarInsnNode(ALOAD, 1));
        callReplace.add(new MethodInsnNode(INVOKEVIRTUAL, CLM, "oalgo$replaceRenderState", "(L" + CRS + ";)L" + CRS + ";", false));
        callReplace.add(new VarInsnNode(ASTORE, 1));
        callReplace.add(new VarInsnNode(ALOAD, 1));
        callReplace.add(new JumpInsnNode(IFNONNULL, targetEq));
        callReplace.add(new InsnNode(RETURN));
        tick.instructions.insertBefore(targetEq, callReplace);

        if (findMethod(cn, "oalgo$replaceRenderState", "(L" + CRS + ";)L" + CRS + ";") == null) {
            MethodNode rep = new MethodNode(
                ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$replaceRenderState", "(L" + CRS + ";)L" + CRS + ";", null, null);
            LabelNode lTrySwap = new LabelNode();
            LabelNode lCloseNext = new LabelNode();
            LabelNode lRetNull = new LabelNode();
            InsnList il = rep.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "oalgo$closed", "Z"));
            il.add(new JumpInsnNode(IFEQ, lTrySwap));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lTrySwap);
            il.add(new FrameNode(F_FULL, 2, new Object[] { CLM, CRS }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "ClientRenderStateRef", "L" + ATOMIC_REF + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_REF, "compareAndSet", "(L" + OBJECT + ";L" + OBJECT + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRetNull));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CRS, "close", "()V", false));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "oalgo$closed", "Z"));
            il.add(new JumpInsnNode(IFNE, lRetNull));
            il.add(new MethodInsnNode(INVOKESTATIC, CLIENT_API, "oalgo$isRenderingDisabled", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lRetNull));

            il.add(new TypeInsnNode(NEW, CRS));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "clientLevel", "L" + IDH_CLIENT_LVL + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "clientLevel", "L" + IDH_CLIENT_LVL + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, IDH_CLIENT_LVL, "getFullDataProvider", "()L" + FDSP_V2 + ";", true));
            il.add(new MethodInsnNode(INVOKESPECIAL, CRS, "<init>", "(L" + IDH_CLIENT_LVL + ";L" + FDSP_V2 + ";)V", false));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "oalgo$closed", "Z"));
            il.add(new JumpInsnNode(IFNE, lCloseNext));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLM, "ClientRenderStateRef", "L" + ATOMIC_REF + ";"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_REF, "compareAndSet", "(L" + OBJECT + ";L" + OBJECT + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lCloseNext));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));

            il.add(lCloseNext);
            il.add(new FrameNode(F_FULL, 3, new Object[] { CLM, CRS, CRS }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CRS, "close", "()V", false));

            il.add(lRetNull);
            il.add(new FrameNode(F_FULL, 2, new Object[] { CLM, CRS }, 0, new Object[0]));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(rep);
        }

        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // 2. DhClientServerWorld
    // -------------------------------------------------------------------------
    private static byte[] patchDhClientServerWorld(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasField(cn, MARKER)) {
            return null;
        }
        requireField(cn, "clientLevelWrapperSetByDhLevel", "L" + MAP + ";");
        requireField(cn, "clientTickTimer", "L" + TIMER + ";");

        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", Boolean.TRUE);
        ensureField(cn, ACC_PRIVATE | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$closed", "Z", null);

        // Save lambda$close$0 invokedynamic before rewriting close()
        MethodNode close = requireMethod(cn, "close", "()V");
        InvokeDynamicInsnNode closeIndy = findFirstIndy(close, "run");
        if (closeIndy == null) {
            throw new IllegalStateException("Missing close thread invokedynamic in DhClientServerWorld.close");
        }

        // a) lambda$getOrLoadLevel$2: delegate lines starting at level.startRenderer() to oalgo$attachClientWrapper
        MethodNode lam2 = requireMethod(
            cn, "lambda$getOrLoadLevel$2", "(L" + I_LVL_WRAP + ";L" + I_LVL_WRAP + ";)L" + DCSL + ";");
        AbstractInsnNode startCall = findMethodInsn(lam2, INVOKEVIRTUAL, DCSL, "startRenderer", "()V");
        if (startCall == null) {
            throw new IllegalStateException("Missing startRenderer() in DhClientServerWorld.lambda$getOrLoadLevel$2");
        }
        AbstractInsnNode cutStart = startCall.getPrevious();
        while (cutStart != null && cutStart.getOpcode() < 0) {
            cutStart = cutStart.getPrevious();
        }
        if (!(cutStart instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 5)) {
            throw new IllegalStateException("Unexpected instruction before startRenderer() in lambda$getOrLoadLevel$2");
        }
        while (cutStart != null) {
            AbstractInsnNode nx = cutStart.getNext();
            lam2.instructions.remove(cutStart);
            cutStart = nx;
        }
        lam2.instructions.add(new VarInsnNode(ALOAD, 0));
        lam2.instructions.add(new VarInsnNode(ALOAD, 5));
        lam2.instructions.add(new VarInsnNode(ALOAD, 3));
        lam2.instructions.add(new VarInsnNode(ALOAD, 1));
        lam2.instructions.add(new MethodInsnNode(
            INVOKEVIRTUAL, DCSW, "oalgo$attachClientWrapper",
            "(L" + DCSL + ";L" + I_CLI_WRAP + ";L" + I_LVL_WRAP + ";)L" + DCSL + ";", false));
        lam2.instructions.add(new InsnNode(ARETURN));
        lam2.localVariables = null;

        // Helper: oalgo$attachClientWrapper(level, clientLevelWrapper, wrapper)
        MethodNode attach = new MethodNode(
            ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$attachClientWrapper",
            "(L" + DCSL + ";L" + I_CLI_WRAP + ";L" + I_LVL_WRAP + ";)L" + DCSL + ";", null, null);
        {
            LabelNode lRetNull = new LabelNode();
            LabelNode lAfterStart = new LabelNode();
            InsnList il = attach.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "oalgo$closed", "Z"));
            il.add(new JumpInsnNode(IFNE, lRetNull));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRetNull));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "clientLevelWrapperSetByDhLevel", "L" + MAP + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(L" + OBJECT + ";)L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, SET));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lRetNull));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DCSL, "isRendering", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lAfterStart));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DCSL, "startRenderer", "()V", false));

            il.add(lAfterStart);
            il.add(new FrameNode(F_FULL, 5, new Object[] { DCSW, DCSL, I_CLI_WRAP, I_LVL_WRAP, SET }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_CLI_WRAP, "setDhLevel", "(L" + IDH_LVL + ";)V", true));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(L" + OBJECT + ";)Z", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lRetNull);
            il.add(new FrameNode(F_FULL, 4, new Object[] { DCSW, DCSL, I_CLI_WRAP, I_LVL_WRAP }, 0, new Object[0]));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(attach);

        // b) getOrLoadLevel(ILevelWrapper): call oalgo$evictStaleClientWrappers after computeIfAbsent (outside CHM lock!)
        MethodNode goll = requireMethod(cn, "getOrLoadLevel", "(L" + I_LVL_WRAP + ";)L" + DCSL + ";");
        AbstractInsnNode lastRet = findLastOpcode(goll, ARETURN);
        InsnList evictCall = new InsnList();
        evictCall.add(new VarInsnNode(ASTORE, 2));
        evictCall.add(new VarInsnNode(ALOAD, 0));
        evictCall.add(new VarInsnNode(ALOAD, 1));
        evictCall.add(new VarInsnNode(ALOAD, 2));
        evictCall.add(new MethodInsnNode(
            INVOKEVIRTUAL, DCSW, "oalgo$evictStaleClientWrappers", "(L" + I_LVL_WRAP + ";L" + DCSL + ";)V", false));
        evictCall.add(new VarInsnNode(ALOAD, 2));
        goll.instructions.insertBefore(lastRet, evictCall);

        // Helper: oalgo$evictStaleClientWrappers(current, level)
        MethodNode evict = new MethodNode(
            ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$evictStaleClientWrappers", "(L" + I_LVL_WRAP + ";L" + DCSL + ";)V", null, null);
        {
            LabelNode lTry = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lEndLoop = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lDrain = new LabelNode();
            LabelNode lDrainLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            InsnList il = evict.instructions;
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, I_CLI_WRAP));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "clientLevelWrapperSetByDhLevel", "L" + MAP + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(L" + OBJECT + ";)L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, SET));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lDone));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_LVL_WRAP, "getWrappedMcObject", "()L" + OBJECT + ";", true));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 5)); // ArrayList stale

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new InsnNode(MONITORENTER));

            il.add(lTry);
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 7));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 8, new Object[] { DCSW, I_LVL_WRAP, DCSL, SET, OBJECT, ARRAY_LIST, OBJECT, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lEndLoop));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, I_LVL_WRAP));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lNext));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPEQ, lNext));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new TypeInsnNode(INSTANCEOF, I_CLI_WRAP));
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_LVL_WRAP, "getWrappedMcObject", "()L" + OBJECT + ";", true));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IF_ACMPEQ, lNext));

            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "remove", "()V", true));
            il.add(new VarInsnNode(ALOAD, 5));
            LabelNode lAddStale = new LabelNode();
            il.add(new JumpInsnNode(IFNONNULL, lAddStale));
            il.add(new TypeInsnNode(NEW, ARRAY_LIST));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 5));

            il.add(lAddStale);
            il.add(new FrameNode(F_FULL, 9, new Object[] { DCSW, I_LVL_WRAP, DCSL, SET, OBJECT, ARRAY_LIST, OBJECT, ITERATOR, I_LVL_WRAP }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJECT + ";)Z", false));
            il.add(new InsnNode(POP));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, 8, new Object[] { DCSW, I_LVL_WRAP, DCSL, SET, OBJECT, ARRAY_LIST, OBJECT, ITERATOR }, 0, new Object[0]));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lEndLoop);
            il.add(new FrameNode(F_FULL, 8, new Object[] { DCSW, I_LVL_WRAP, DCSL, SET, OBJECT, ARRAY_LIST, OBJECT, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new JumpInsnNode(GOTO, lDrain));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 7, new Object[] { DCSW, I_LVL_WRAP, DCSL, SET, OBJECT, ARRAY_LIST, OBJECT }, 1, new Object[] { THROWABLE }));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new InsnNode(ATHROW));

            il.add(lDrain);
            il.add(new FrameNode(F_FULL, 6, new Object[] { DCSW, I_LVL_WRAP, DCSL, SET, OBJECT, ARRAY_LIST }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "iterator", "()L" + ITERATOR + ";", false));
            il.add(new VarInsnNode(ASTORE, 7));

            il.add(lDrainLoop);
            il.add(new FrameNode(F_FULL, 8, new Object[] { DCSW, I_LVL_WRAP, DCSL, SET, OBJECT, ARRAY_LIST, TOP, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, I_LVL_WRAP));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "dhLevelByLevelWrapper", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "remove", "(L" + OBJECT + ";L" + OBJECT + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_LVL_WRAP, "onUnload", "()V", true));
            il.add(new JumpInsnNode(GOTO, lDrainLoop));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 3, new Object[] { DCSW, I_LVL_WRAP, DCSL }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));

            evict.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEndLoop, lCatch, null));
            evict.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lDrain, lCatch, null));
        }
        cn.methods.add(evict);

        // c) unloadLevel(ILevelWrapper)
        MethodNode unload = requireMethod(cn, "unloadLevel", "(L" + I_LVL_WRAP + ";)Z");
        unload.instructions.clear();
        unload.tryCatchBlocks.clear();
        unload.localVariables = null;
        {
            LabelNode lClient = new LabelNode();
            LabelNode lSyncTry = new LabelNode();
            LabelNode lSyncEnd = new LabelNode();
            LabelNode lSyncCatch = new LabelNode();
            LabelNode lSrvDrain = new LabelNode();
            LabelNode lSrvDrainLoop = new LabelNode();
            LabelNode lCliTry = new LabelNode();
            LabelNode lCliEnd = new LabelNode();
            LabelNode lCliCatch = new LabelNode();
            LabelNode lCliCheckStop = new LabelNode();
            LabelNode lCliStopDone = new LabelNode();
            LabelNode lFireEvent = new LabelNode();
            LabelNode lRetFalse = new LabelNode();
            InsnList il = unload.instructions;
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRetFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "dhLevelByLevelWrapper", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "remove", "(L" + OBJECT + ";)L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, DCSL));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lRetFalse));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, I_SRV_WRAP));
            il.add(new JumpInsnNode(IFEQ, lClient));

            // Server level branch
            il.add(new FieldInsnNode(GETSTATIC, DCSW, "LOGGER", "L" + DH_LOGGER + ";"));
            il.add(new TypeInsnNode(NEW, SB));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
            il.add(new LdcInsnNode("Unloading level "));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + OBJECT + ";)L" + SB + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()L" + STRING + ";", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, OBJECT));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_LOGGER, "info", "(L" + STRING + ";[L" + OBJECT + ";)V", false));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_LVL_WRAP, "onUnload", "()V", true));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DCSL, "close", "()V", false));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "clientLevelWrapperSetByDhLevel", "L" + MAP + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "remove", "(L" + OBJECT + ";)L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, SET));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lFireEvent));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new InsnNode(MONITORENTER));
            il.add(lSyncTry);
            il.add(new TypeInsnNode(NEW, ARRAY_LIST));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(L" + COLLECTION + ";)V", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "clear", "()V", true));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lSyncEnd);
            il.add(new JumpInsnNode(GOTO, lSrvDrain));

            il.add(lSyncCatch);
            il.add(new FrameNode(F_FULL, 5, new Object[] { DCSW, I_LVL_WRAP, DCSL, SET, OBJECT }, 1, new Object[] { THROWABLE }));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ATHROW));

            il.add(lSrvDrain);
            il.add(new FrameNode(F_FULL, 6, new Object[] { DCSW, I_LVL_WRAP, DCSL, SET, OBJECT, ARRAY_LIST }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "iterator", "()L" + ITERATOR + ";", false));
            il.add(new VarInsnNode(ASTORE, 6));

            il.add(lSrvDrainLoop);
            il.add(new FrameNode(F_FULL, 7, new Object[] { DCSW, I_LVL_WRAP, DCSL, SET, OBJECT, ARRAY_LIST, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lFireEvent));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, I_LVL_WRAP));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new JumpInsnNode(IFNULL, lSrvDrainLoop));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "dhLevelByLevelWrapper", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "remove", "(L" + OBJECT + ";L" + OBJECT + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_LVL_WRAP, "onUnload", "()V", true));
            il.add(new JumpInsnNode(GOTO, lSrvDrainLoop));

            // Client level branch
            il.add(lClient);
            il.add(new FrameNode(F_FULL, 3, new Object[] { DCSW, I_LVL_WRAP, DCSL }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "clientLevelWrapperSetByDhLevel", "L" + MAP + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(L" + OBJECT + ";)L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, SET));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 4)); // shouldStop
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lCliCheckStop));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new InsnNode(MONITORENTER));
            il.add(lCliTry);
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "remove", "(L" + OBJECT + ";)Z", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lCliEnd);
            il.add(new JumpInsnNode(GOTO, lCliCheckStop));

            il.add(lCliCatch);
            il.add(new FrameNode(F_FULL, 6, new Object[] { DCSW, I_LVL_WRAP, DCSL, SET, INTEGER, OBJECT }, 1, new Object[] { THROWABLE }));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ATHROW));

            il.add(lCliCheckStop);
            il.add(new FrameNode(F_FULL, 5, new Object[] { DCSW, I_LVL_WRAP, DCSL, SET, INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFEQ, lCliStopDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DCSL, "isRendering", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lCliStopDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DCSL, "stopRenderer", "()V", false));

            il.add(lCliStopDone);
            il.add(new FrameNode(F_FULL, 5, new Object[] { DCSW, I_LVL_WRAP, DCSL, SET, INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_LVL_WRAP, "onUnload", "()V", true));

            il.add(lFireEvent);
            il.add(new FrameNode(F_FULL, 3, new Object[] { DCSW, I_LVL_WRAP, DCSL }, 0, new Object[0]));
            il.add(new FieldInsnNode(GETSTATIC, API_EVENT_INJ, "INSTANCE", "L" + API_EVENT_INJ + ";"));
            il.add(new LdcInsnNode(org.objectweb.asm.Type.getType("L" + UNLOAD_EVENT + ";")));
            il.add(new TypeInsnNode(NEW, UNLOAD_PARAM));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, UNLOAD_PARAM, "<init>", "(L" + I_API_LVL + ";)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, API_EVENT_INJ, "fireAllEvents", "(Ljava/lang/Class;L" + OBJECT + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lRetFalse);
            il.add(new FrameNode(F_FULL, 2, new Object[] { DCSW, I_LVL_WRAP }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            unload.tryCatchBlocks.add(new TryCatchBlockNode(lSyncTry, lSyncEnd, lSyncCatch, null));
            unload.tryCatchBlocks.add(new TryCatchBlockNode(lSyncCatch, lSrvDrain, lSyncCatch, null));
            unload.tryCatchBlocks.add(new TryCatchBlockNode(lCliTry, lCliEnd, lCliCatch, null));
            unload.tryCatchBlocks.add(new TryCatchBlockNode(lCliCatch, lCliCheckStop, lCliCatch, null));
        }

        // d) close(): idempotent, deduplicated, NO super.close(), clears BOTH maps, cancels timer, logs ONCE
        close.instructions.clear();
        close.tryCatchBlocks.clear();
        close.localVariables = null;
        {
            LabelNode lStart = new LabelNode();
            LabelNode lValLoop = new LabelNode();
            LabelNode lValNext = new LabelNode();
            LabelNode lMapTry = new LabelNode();
            LabelNode lMapLoop = new LabelNode();
            LabelNode lSetTry = new LabelNode();
            LabelNode lSetLoop = new LabelNode();
            LabelNode lSetEnd = new LabelNode();
            LabelNode lSetCatch = new LabelNode();
            LabelNode lMapNext = new LabelNode();
            LabelNode lMapEnd = new LabelNode();
            LabelNode lMapCatch = new LabelNode();
            LabelNode lUnloadCw = new LabelNode();
            LabelNode lCwLoop = new LabelNode();
            LabelNode lCloseLvlLoop = new LabelNode();
            LabelNode lAfterSw = new LabelNode();
            LabelNode lJoinLoop = new LabelNode();
            LabelNode lDone = new LabelNode();

            InsnList il = close.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "oalgo$closed", "Z"));
            il.add(new JumpInsnNode(IFEQ, lStart));
            il.add(new InsnNode(RETURN));

            il.add(lStart);
            il.add(new FrameNode(F_FULL, 1, new Object[] { DCSW }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTFIELD, DCSW, "oalgo$closed", "Z"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DCSW, "getServerPlayerStateManager", "()L" + SPSM + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SPSM, "close", "()V", false));

            // Set uniqueLevels = Collections.newSetFromMap(new IdentityHashMap())
            il.add(new TypeInsnNode(NEW, IDENTITY_MAP));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, IDENTITY_MAP, "<init>", "()V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "newSetFromMap", "(L" + MAP + ";)L" + SET + ";", false));
            il.add(new VarInsnNode(ASTORE, 1)); // uniqueLevels

            il.add(new TypeInsnNode(NEW, IDENTITY_MAP));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, IDENTITY_MAP, "<init>", "()V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "newSetFromMap", "(L" + MAP + ";)L" + SET + ";", false));
            il.add(new VarInsnNode(ASTORE, 2)); // uniqueClientWrappers

            // Collect dhLevelByLevelWrapper.values()
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "dhLevelByLevelWrapper", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "values", "()L" + COLLECTION + ";", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lValLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[] { DCSW, SET, SET, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lMapTry));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, DCSL));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lValNext));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(L" + OBJECT + ";)Z", true));
            il.add(new InsnNode(POP));
            il.add(lValNext);
            il.add(new FrameNode(F_FULL, 4, new Object[] { DCSW, SET, SET, ITERATOR }, 0, new Object[0]));
            il.add(new JumpInsnNode(GOTO, lValLoop));

            // Synchronized snapshot + clear of clientLevelWrapperSetByDhLevel
            il.add(lMapTry);
            il.add(new FrameNode(F_FULL, 3, new Object[] { DCSW, SET, SET }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "clientLevelWrapperSetByDhLevel", "L" + MAP + ";"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 3)); // mapMon
            il.add(new InsnNode(MONITORENTER));

            LabelNode lMapMonStart = new LabelNode();
            il.add(lMapMonStart);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "clientLevelWrapperSetByDhLevel", "L" + MAP + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()L" + SET + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(lMapLoop);
            il.add(new FrameNode(F_FULL, 5, new Object[] { DCSW, SET, SET, OBJECT, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lMapEnd));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP + "$Entry"));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP + "$Entry", "getKey", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, DCSL));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lSetTry));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(L" + OBJECT + ";)Z", true));
            il.add(new InsnNode(POP));

            il.add(lSetTry);
            il.add(new FrameNode(F_FULL, 6, new Object[] { DCSW, SET, SET, OBJECT, ITERATOR, MAP + "$Entry" }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP + "$Entry", "getValue", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, SET));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new JumpInsnNode(IFNULL, lMapNext));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 8)); // setMon
            il.add(new InsnNode(MONITORENTER));
            LabelNode lSetMonStart = new LabelNode();
            il.add(lSetMonStart);
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 9));

            il.add(lSetLoop);
            il.add(new FrameNode(F_FULL, 10, new Object[] { DCSW, SET, SET, OBJECT, ITERATOR, MAP + "$Entry", TOP, SET, OBJECT, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lSetEnd));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, I_LVL_WRAP));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNULL, lSetLoop));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(L" + OBJECT + ";)Z", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lSetLoop));

            il.add(lSetEnd);
            il.add(new FrameNode(F_FULL, 9, new Object[] { DCSW, SET, SET, OBJECT, ITERATOR, MAP + "$Entry", TOP, SET, OBJECT }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(MONITOREXIT));
            LabelNode lSetMonExit = new LabelNode();
            il.add(lSetMonExit);
            il.add(new JumpInsnNode(GOTO, lMapNext));

            il.add(lSetCatch);
            il.add(new FrameNode(F_FULL, 9, new Object[] { DCSW, SET, SET, OBJECT, ITERATOR, MAP + "$Entry", TOP, SET, OBJECT }, 1, new Object[] { THROWABLE }));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new InsnNode(ATHROW));

            il.add(lMapNext);
            il.add(new FrameNode(F_FULL, 5, new Object[] { DCSW, SET, SET, OBJECT, ITERATOR }, 0, new Object[0]));
            il.add(new JumpInsnNode(GOTO, lMapLoop));

            il.add(lMapEnd);
            il.add(new FrameNode(F_FULL, 4, new Object[] { DCSW, SET, SET, OBJECT }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "clientLevelWrapperSetByDhLevel", "L" + MAP + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "clear", "()V", true));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(MONITOREXIT));
            LabelNode lMapMonExit = new LabelNode();
            il.add(lMapMonExit);
            il.add(new JumpInsnNode(GOTO, lUnloadCw));

            il.add(lMapCatch);
            il.add(new FrameNode(F_FULL, 4, new Object[] { DCSW, SET, SET, OBJECT }, 1, new Object[] { THROWABLE }));
            il.add(new VarInsnNode(ASTORE, 12));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new InsnNode(ATHROW));

            // Unload all unique tracked client wrappers
            il.add(lUnloadCw);
            il.add(new FrameNode(F_FULL, 3, new Object[] { DCSW, SET, SET }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lCwLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[] { DCSW, SET, SET, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lCloseLvlLoop));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, I_LVL_WRAP));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_LVL_WRAP, "onUnload", "()V", true));
            il.add(new FieldInsnNode(GETSTATIC, API_EVENT_INJ, "INSTANCE", "L" + API_EVENT_INJ + ";"));
            il.add(new LdcInsnNode(org.objectweb.asm.Type.getType("L" + UNLOAD_EVENT + ";")));
            il.add(new TypeInsnNode(NEW, UNLOAD_PARAM));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESPECIAL, UNLOAD_PARAM, "<init>", "(L" + I_API_LVL + ";)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, API_EVENT_INJ, "fireAllEvents", "(Ljava/lang/Class;L" + OBJECT + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lCwLoop));

            // Close each unique DhClientServerLevel ONCE in parallel threads
            il.add(lCloseLvlLoop);
            il.add(new FrameNode(F_FULL, 3, new Object[] { DCSW, SET, SET }, 0, new Object[0]));
            il.add(new TypeInsnNode(NEW, ARRAY_LIST));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 3)); // closeFutures
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 4));

            LabelNode lSpawnLoop = new LabelNode();
            il.add(lSpawnLoop);
            il.add(new FrameNode(F_FULL, 5, new Object[] { DCSW, SET, SET, ARRAY_LIST, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lJoinLoop));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, DCSL));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DCSL, "getServerLevelWrapper", "()L" + I_SRV_WRAP + ";", false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lAfterSw));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_SRV_WRAP, "onUnload", "()V", true));
            il.add(new FieldInsnNode(GETSTATIC, API_EVENT_INJ, "INSTANCE", "L" + API_EVENT_INJ + ";"));
            il.add(new LdcInsnNode(org.objectweb.asm.Type.getType("L" + UNLOAD_EVENT + ";")));
            il.add(new TypeInsnNode(NEW, UNLOAD_PARAM));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKESPECIAL, UNLOAD_PARAM, "<init>", "(L" + I_API_LVL + ";)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, API_EVENT_INJ, "fireAllEvents", "(Ljava/lang/Class;L" + OBJECT + ";)Z", false));
            il.add(new InsnNode(POP));

            il.add(lAfterSw);
            il.add(new FrameNode(F_FULL, 7, new Object[] { DCSW, SET, SET, ARRAY_LIST, ITERATOR, DCSL, I_SRV_WRAP }, 0, new Object[0]));
            il.add(new TypeInsnNode(NEW, CF));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, CF, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new TypeInsnNode(NEW, THREAD));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(closeIndy);
            il.add(new LdcInsnNode("level shutdown"));
            il.add(new MethodInsnNode(INVOKESPECIAL, THREAD, "<init>", "(L" + RUNNABLE + ";L" + STRING + ";)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD, "start", "()V", false));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJECT + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lSpawnLoop));

            il.add(lJoinLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[] { DCSW, SET, SET, ARRAY_LIST }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "iterator", "()L" + ITERATOR + ";", false));
            il.add(new VarInsnNode(ASTORE, 4));
            LabelNode lJoinIter = new LabelNode();
            il.add(lJoinIter);
            il.add(new FrameNode(F_FULL, 5, new Object[] { DCSW, SET, SET, ARRAY_LIST, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, CF));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CF, "join", "()L" + OBJECT + ";", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lJoinIter));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 4, new Object[] { DCSW, SET, SET, ARRAY_LIST }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "dhLevelByLevelWrapper", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "clientTickTimer", "L" + TIMER + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TIMER, "cancel", "()V", false));

            il.add(new FieldInsnNode(GETSTATIC, DCSW, "LOGGER", "L" + DH_LOGGER + ";"));
            il.add(new TypeInsnNode(NEW, SB));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
            il.add(new LdcInsnNode("Closed DhWorld of type ["));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCSW, "environment", "L" + E_WORLD_ENV + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + OBJECT + ";)L" + SB + ";", false));
            il.add(new LdcInsnNode("]."));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()L" + STRING + ";", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, OBJECT));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_LOGGER, "info", "(L" + STRING + ";[L" + OBJECT + ";)V", false));
            il.add(new InsnNode(RETURN));

            close.tryCatchBlocks.add(new TryCatchBlockNode(lSetMonStart, lSetEnd, lSetCatch, null));
            close.tryCatchBlocks.add(new TryCatchBlockNode(lSetCatch, lMapNext, lSetCatch, null));
            close.tryCatchBlocks.add(new TryCatchBlockNode(lMapMonStart, lMapEnd, lMapCatch, null));
            close.tryCatchBlocks.add(new TryCatchBlockNode(lMapCatch, lUnloadCw, lMapCatch, null));
        }

        // e) lambda$close$0(DCSL, CompletableFuture): try/catch/finally complete(null)
        rewriteSafeCloseLambda(cn, DCSW, DCSL);

        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // 3. AbstractDhServerWorld
    // -------------------------------------------------------------------------
    private static byte[] patchAbstractDhServerWorld(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasField(cn, MARKER)) {
            return null;
        }
        requireField(cn, "dhLevelByLevelWrapper", "L" + CHM + ";");
        requireField(cn, "serverPlayerStateManager", "L" + SPSM + ";");

        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", Boolean.TRUE);
        ensureField(cn, ACC_PRIVATE | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$serverWorldClosed", "Z", null);

        MethodNode close = requireMethod(cn, "close", "()V");
        close.access |= ACC_SYNCHRONIZED;
        InvokeDynamicInsnNode closeIndy = findFirstIndy(close, "run");
        if (closeIndy == null) {
            throw new IllegalStateException("Missing close thread invokedynamic in AbstractDhServerWorld.close");
        }
        close.instructions.clear();
        close.tryCatchBlocks.clear();
        close.localVariables = null;
        {
            LabelNode lStart = new LabelNode();
            LabelNode lAddLoop = new LabelNode();
            LabelNode lSpawn = new LabelNode();
            LabelNode lSpawnLoop = new LabelNode();
            LabelNode lAfterSw = new LabelNode();
            LabelNode lJoin = new LabelNode();
            LabelNode lJoinLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            InsnList il = close.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ADSW, "oalgo$serverWorldClosed", "Z"));
            il.add(new JumpInsnNode(IFEQ, lStart));
            il.add(new InsnNode(RETURN));

            il.add(lStart);
            il.add(new FrameNode(F_FULL, 1, new Object[] { ADSW }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTFIELD, ADSW, "oalgo$serverWorldClosed", "Z"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ADSW, "serverPlayerStateManager", "L" + SPSM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SPSM, "close", "()V", false));

            il.add(new TypeInsnNode(NEW, IDENTITY_MAP));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, IDENTITY_MAP, "<init>", "()V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "newSetFromMap", "(L" + MAP + ";)L" + SET + ";", false));
            il.add(new VarInsnNode(ASTORE, 1)); // uniqueLevels
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ADSW, "dhLevelByLevelWrapper", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "values", "()L" + COLLECTION + ";", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lAddLoop);
            il.add(new FrameNode(F_FULL, 3, new Object[] { ADSW, SET, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lSpawn));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, ADSL));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lAddLoop));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(L" + OBJECT + ";)Z", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lAddLoop));

            il.add(lSpawn);
            il.add(new FrameNode(F_FULL, 2, new Object[] { ADSW, SET }, 0, new Object[0]));
            il.add(new TypeInsnNode(NEW, ARRAY_LIST));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 2)); // closeFutures
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lSpawnLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[] { ADSW, SET, ARRAY_LIST, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lJoin));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, ADSL));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ADSL, "getServerLevelWrapper", "()L" + I_SRV_WRAP + ";", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lAfterSw));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_SRV_WRAP, "onUnload", "()V", true));
            il.add(new FieldInsnNode(GETSTATIC, API_EVENT_INJ, "INSTANCE", "L" + API_EVENT_INJ + ";"));
            il.add(new LdcInsnNode(org.objectweb.asm.Type.getType("L" + UNLOAD_EVENT + ";")));
            il.add(new TypeInsnNode(NEW, UNLOAD_PARAM));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKESPECIAL, UNLOAD_PARAM, "<init>", "(L" + I_API_LVL + ";)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, API_EVENT_INJ, "fireAllEvents", "(Ljava/lang/Class;L" + OBJECT + ";)Z", false));
            il.add(new InsnNode(POP));

            il.add(lAfterSw);
            il.add(new FrameNode(F_FULL, 6, new Object[] { ADSW, SET, ARRAY_LIST, ITERATOR, ADSL, I_SRV_WRAP }, 0, new Object[0]));
            il.add(new TypeInsnNode(NEW, CF));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, CF, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new TypeInsnNode(NEW, THREAD));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(closeIndy);
            il.add(new LdcInsnNode("level shutdown"));
            il.add(new MethodInsnNode(INVOKESPECIAL, THREAD, "<init>", "(L" + RUNNABLE + ";L" + STRING + ";)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD, "start", "()V", false));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJECT + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lSpawnLoop));

            il.add(lJoin);
            il.add(new FrameNode(F_FULL, 3, new Object[] { ADSW, SET, ARRAY_LIST }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "iterator", "()L" + ITERATOR + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(lJoinLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[] { ADSW, SET, ARRAY_LIST, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, CF));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CF, "join", "()L" + OBJECT + ";", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lJoinLoop));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 3, new Object[] { ADSW, SET, ARRAY_LIST }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ADSW, "dhLevelByLevelWrapper", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
            il.add(new FieldInsnNode(GETSTATIC, ADSW, "LOGGER", "L" + DH_LOGGER + ";"));
            il.add(new TypeInsnNode(NEW, SB));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
            il.add(new LdcInsnNode("Closed DhWorld of type ["));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ADSW, "environment", "L" + E_WORLD_ENV + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + OBJECT + ";)L" + SB + ";", false));
            il.add(new LdcInsnNode("]."));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()L" + STRING + ";", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, OBJECT));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_LOGGER, "info", "(L" + STRING + ";[L" + OBJECT + ";)V", false));
            il.add(new InsnNode(RETURN));
        }

        rewriteSafeCloseLambda(cn, ADSW, ADSL);
        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // 4. DhClientWorld
    // -------------------------------------------------------------------------
    private static byte[] patchDhClientWorld(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasField(cn, MARKER)) {
            return null;
        }
        requireField(cn, "clientLevelByDhId", "L" + CHM + ";");
        requireField(cn, "clientLevelWrapperSetByDhId", "L" + MAP + ";");

        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", Boolean.TRUE);
        ensureField(cn, ACC_PRIVATE | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$clientWorldClosed", "Z", null);

        // unloadLevel(ILevelWrapper)
        MethodNode unload = requireMethod(cn, "unloadLevel", "(L" + I_LVL_WRAP + ";)Z");
        unload.instructions.clear();
        unload.tryCatchBlocks.clear();
        unload.localVariables = null;
        {
            LabelNode lRetFalse = new LabelNode();
            LabelNode lSyncTry = new LabelNode();
            LabelNode lKeepMap = new LabelNode();
            LabelNode lSyncEnd = new LabelNode();
            LabelNode lSyncCatch = new LabelNode();
            LabelNode lCheckClose = new LabelNode();
            LabelNode lFire = new LabelNode();
            InsnList il = unload.instructions;
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, I_CLI_WRAP));
            il.add(new JumpInsnNode(IFEQ, lRetFalse));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_LVL_WRAP, "getDhIdentifier", "()L" + STRING + ";", true));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCW, "clientLevelByDhId", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(L" + OBJECT + ";)L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, DCL));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lRetFalse));

            il.add(new FieldInsnNode(GETSTATIC, DCW, "LOGGER", "L" + DH_LOGGER + ";"));
            il.add(new TypeInsnNode(NEW, SB));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
            il.add(new LdcInsnNode("Unloading level ["));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + OBJECT + ";)L" + SB + ";", false));
            il.add(new LdcInsnNode("]."));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()L" + STRING + ";", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, OBJECT));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_LOGGER, "info", "(L" + STRING + ";[L" + OBJECT + ";)V", false));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_LVL_WRAP, "onUnload", "()V", true));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCW, "clientLevelWrapperSetByDhId", "L" + MAP + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(L" + OBJECT + ";)L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, SET));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 5)); // shouldClose
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lCheckClose));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new InsnNode(MONITORENTER));
            il.add(lSyncTry);
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "remove", "(L" + OBJECT + ";)Z", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IFEQ, lKeepMap));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCW, "clientLevelWrapperSetByDhId", "L" + MAP + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "remove", "(L" + OBJECT + ";L" + OBJECT + ";)Z", true));
            il.add(new InsnNode(POP));

            il.add(lKeepMap);
            il.add(new FrameNode(F_FULL, 7, new Object[] { DCW, I_LVL_WRAP, STRING, DCL, SET, INTEGER, OBJECT }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lSyncEnd);
            il.add(new JumpInsnNode(GOTO, lCheckClose));

            il.add(lSyncCatch);
            il.add(new FrameNode(F_FULL, 7, new Object[] { DCW, I_LVL_WRAP, STRING, DCL, SET, INTEGER, OBJECT }, 1, new Object[] { THROWABLE }));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ATHROW));

            il.add(lCheckClose);
            il.add(new FrameNode(F_FULL, 6, new Object[] { DCW, I_LVL_WRAP, STRING, DCL, SET, INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IFEQ, lFire));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DCW, "clientLevelByDhId", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "remove", "(L" + OBJECT + ";)L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, DCL));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new JumpInsnNode(IFNULL, lFire));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DCL, "close", "()V", false));

            il.add(lFire);
            il.add(new FrameNode(F_FULL, 6, new Object[] { DCW, I_LVL_WRAP, STRING, DCL, SET, INTEGER }, 0, new Object[0]));
            il.add(new FieldInsnNode(GETSTATIC, API_EVENT_INJ, "INSTANCE", "L" + API_EVENT_INJ + ";"));
            il.add(new LdcInsnNode(org.objectweb.asm.Type.getType("L" + UNLOAD_EVENT + ";")));
            il.add(new TypeInsnNode(NEW, UNLOAD_PARAM));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, UNLOAD_PARAM, "<init>", "(L" + I_API_LVL + ";)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, API_EVENT_INJ, "fireAllEvents", "(Ljava/lang/Class;L" + OBJECT + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lRetFalse);
            il.add(new FrameNode(F_FULL, 2, new Object[] { DCW, I_LVL_WRAP }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            unload.tryCatchBlocks.add(new TryCatchBlockNode(lSyncTry, lSyncEnd, lSyncCatch, null));
            unload.tryCatchBlocks.add(new TryCatchBlockNode(lSyncCatch, lCheckClose, lSyncCatch, null));
        }

        // close(): wrapper rename (preserves original StackMapTable untouched!) + idempotent synchronized guard
        MethodNode origClose = requireMethod(cn, "close", "()V");
        origClose.name = "oalgo$closeImpl";
        origClose.access = ACC_PRIVATE | ACC_SYNTHETIC;
        MethodNode close = new MethodNode(ACC_PUBLIC | ACC_SYNCHRONIZED, "close", "()V", null, null);
        LabelNode lProceed = new LabelNode();
        InsnList guard = close.instructions;
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new FieldInsnNode(GETFIELD, DCW, "oalgo$clientWorldClosed", "Z"));
        guard.add(new JumpInsnNode(IFEQ, lProceed));
        guard.add(new InsnNode(RETURN));
        guard.add(lProceed);
        guard.add(new FrameNode(F_FULL, 1, new Object[] { DCW }, 0, new Object[0]));
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new InsnNode(ICONST_1));
        guard.add(new FieldInsnNode(PUTFIELD, DCW, "oalgo$clientWorldClosed", "Z"));
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new MethodInsnNode(INVOKESPECIAL, DCW, "oalgo$closeImpl", "()V", false));
        guard.add(new InsnNode(RETURN));
        cn.methods.add(close);

        rewriteSafeCloseLambda(cn, DCW, DCL);
        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // 5 & 6. DhClientServerLevel & DhClientLevel — synchronized idempotent close()
    // -------------------------------------------------------------------------
    private static byte[] patchDhClientServerLevel(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasField(cn, MARKER)) {
            return null;
        }
        // Preserve patch_swarm_w4_dh_race_26_4.py invariant (oalgo$close call stays inside close())
        MethodNode close = requireMethod(cn, "close", "()V");
        if (!hasMethodCall(close, DCSL, "oalgo$close", "(L" + CLM + ";)V")) {
            throw new IllegalStateException("Expected w4 oalgo$close call in DhClientServerLevel.close");
        }
        addIdempotentLevelCloseGuard(cn, DCSL, close, false);
        return writeNode(cn);
    }

    private static byte[] patchDhClientLevel(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasField(cn, MARKER)) {
            return null;
        }
        MethodNode close = requireMethod(cn, "close", "()V");
        addIdempotentLevelCloseGuard(cn, DCL, close, true);
        return writeNode(cn);
    }

    private static void addIdempotentLevelCloseGuard(ClassNode cn, String owner, MethodNode close, boolean wrapRename) {
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", Boolean.TRUE);
        ensureField(cn, ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC, "oalgo$levelClosed", "Z", null);

        MethodNode mark = new MethodNode(
            ACC_PRIVATE | ACC_SYNCHRONIZED | ACC_SYNTHETIC, "oalgo$markClosed", "()Z", null, null);
        LabelNode lFirst = new LabelNode();
        InsnList mil = mark.instructions;
        mil.add(new VarInsnNode(ALOAD, 0));
        mil.add(new FieldInsnNode(GETFIELD, owner, "oalgo$levelClosed", "Z"));
        mil.add(new JumpInsnNode(IFEQ, lFirst));
        mil.add(new InsnNode(ICONST_0));
        mil.add(new InsnNode(IRETURN));
        mil.add(lFirst);
        mil.add(new FrameNode(F_FULL, 1, new Object[] { owner }, 0, new Object[0]));
        mil.add(new VarInsnNode(ALOAD, 0));
        mil.add(new InsnNode(ICONST_1));
        mil.add(new FieldInsnNode(PUTFIELD, owner, "oalgo$levelClosed", "Z"));
        mil.add(new InsnNode(ICONST_1));
        mil.add(new InsnNode(IRETURN));
        cn.methods.add(mark);

        if (wrapRename) {
            close.name = "oalgo$closeImpl";
            close.access = ACC_PRIVATE | ACC_SYNTHETIC;
            MethodNode wrapper = new MethodNode(ACC_PUBLIC, "close", "()V", null, null);
            LabelNode lProceed = new LabelNode();
            InsnList wil = wrapper.instructions;
            wil.add(new VarInsnNode(ALOAD, 0));
            wil.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "oalgo$markClosed", "()Z", false));
            wil.add(new JumpInsnNode(IFNE, lProceed));
            wil.add(new InsnNode(RETURN));
            wil.add(lProceed);
            wil.add(new FrameNode(F_FULL, 1, new Object[] { owner }, 0, new Object[0]));
            wil.add(new VarInsnNode(ALOAD, 0));
            wil.add(new MethodInsnNode(INVOKESPECIAL, owner, "oalgo$closeImpl", "()V", false));
            wil.add(new InsnNode(RETURN));
            cn.methods.add(wrapper);
        } else {
            LabelNode lProceed = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(ALOAD, 0));
            guard.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "oalgo$markClosed", "()Z", false));
            guard.add(new JumpInsnNode(IFNE, lProceed));
            guard.add(new InsnNode(RETURN));
            guard.add(lProceed);
            guard.add(new FrameNode(F_FULL, 1, new Object[] { owner }, 0, new Object[0]));
            close.instructions.insert(guard);
        }
    }

    // -------------------------------------------------------------------------
    // 7. ClientLevelWrapper — safe conditional remove + clear blockColorCacheByBlockState
    // -------------------------------------------------------------------------
    private static byte[] patchClientLevelWrapper(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasField(cn, MARKER)) {
            return null;
        }
        requireField(cn, "LEVEL_WRAPPER_REF_BY_CLIENT_LEVEL", "L" + MAP + ";");
        requireField(cn, "level", "Lnet/minecraft/client/multiplayer/ClientLevel;");
        requireField(cn, "dhLevel", "L" + IDH_LVL + ";");
        requireField(cn, "blockColorCacheByBlockState", "L" + CHM + ";");

        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", Boolean.TRUE);

        MethodNode onUnload = requireMethod(cn, "onUnload", "()V");
        onUnload.instructions.clear();
        onUnload.tryCatchBlocks.clear();
        onUnload.localVariables = null;
        {
            LabelNode lTry = new LabelNode();
            LabelNode lRemove = new LabelNode();
            LabelNode lAfterMap = new LabelNode();
            LabelNode lEndTry = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lClear = new LabelNode();
            InsnList il = onUnload.instructions;
            il.add(new FieldInsnNode(GETSTATIC, CLW, "LEVEL_WRAPPER_REF_BY_CLIENT_LEVEL", "L" + MAP + ";"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new InsnNode(MONITORENTER));

            il.add(lTry);
            il.add(new FieldInsnNode(GETSTATIC, CLW, "LEVEL_WRAPPER_REF_BY_CLIENT_LEVEL", "L" + MAP + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLW, "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(L" + OBJECT + ";)L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, WEAK_REF));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lAfterMap));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WEAK_REF, "get", "()L" + OBJECT + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lRemove));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IF_ACMPNE, lAfterMap));

            il.add(lRemove);
            il.add(new FrameNode(F_FULL, 4, new Object[] { CLW, OBJECT, WEAK_REF, OBJECT }, 0, new Object[0]));
            il.add(new FieldInsnNode(GETSTATIC, CLW, "LEVEL_WRAPPER_REF_BY_CLIENT_LEVEL", "L" + MAP + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLW, "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "remove", "(L" + OBJECT + ";)L" + OBJECT + ";", true));
            il.add(new InsnNode(POP));

            il.add(lAfterMap);
            il.add(new FrameNode(F_FULL, 3, new Object[] { CLW, OBJECT, WEAK_REF }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lEndTry);
            il.add(new JumpInsnNode(GOTO, lClear));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 2, new Object[] { CLW, OBJECT }, 1, new Object[] { THROWABLE }));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ATHROW));

            il.add(lClear);
            il.add(new FrameNode(F_FULL, 1, new Object[] { CLW }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, CLW, "dhLevel", "L" + IDH_LVL + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLW, "blockColorCacheByBlockState", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
            il.add(new InsnNode(RETURN));

            onUnload.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEndTry, lCatch, null));
            onUnload.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lClear, lCatch, null));
        }

        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // 8. ServerApi — drop redundant dhWorld.close() before SharedApi.setDhWorld(null)
    // -------------------------------------------------------------------------
    private static byte[] patchServerApi(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasField(cn, MARKER)) {
            return null;
        }
        MethodNode mn = requireMethod(cn, "serverUnloadEvent", "()V");
        AbstractInsnNode closeCall = findMethodInsn(mn, INVOKEVIRTUAL, ABS_WORLD, "close", "()V");
        AbstractInsnNode setCall = findMethodInsn(mn, INVOKESTATIC, SHARED_API, "setDhWorld", "(L" + ABS_WORLD + ";)V");
        if (closeCall == null || setCall == null) {
            throw new IllegalStateException("Missing expected close/setDhWorld calls in ServerApi.serverUnloadEvent");
        }
        AbstractInsnNode aload = closeCall.getPrevious();
        while (aload != null && aload.getOpcode() < 0) {
            aload = aload.getPrevious();
        }
        if (!(aload instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 1)) {
            throw new IllegalStateException("Unexpected instruction before dhWorld.close() in ServerApi.serverUnloadEvent");
        }
        mn.instructions.remove(aload);
        mn.instructions.remove(closeCall);
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", Boolean.TRUE);
        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // 9. LodQuadTree — inline cleanup fallback when cleanupExecutor unavailable/shut down
    // -------------------------------------------------------------------------
    private static byte[] patchLodQuadTree(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasField(cn, MARKER)) {
            return null;
        }
        MethodNode close = requireMethod(cn, "close", "()V");
        MethodInsnNode execCall = findMethodInsn(close, INVOKEVIRTUAL, TPE, "execute", "(L" + RUNNABLE + ";)V");
        if (execCall == null) {
            throw new IllegalStateException("Missing cleanupExecutor.execute(Runnable) in LodQuadTree.close");
        }
        execCall.setOpcode(INVOKESTATIC);
        execCall.owner = LQT;
        execCall.name = "oalgo$runOrQueueCleanup";
        execCall.desc = "(L" + TPE + ";L" + RUNNABLE + ";)V";
        execCall.itf = false;

        MethodNode helper = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$runOrQueueCleanup", "(L" + TPE + ";L" + RUNNABLE + ";)V", null, null);
        {
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lInline = new LabelNode();
            LabelNode lDone = new LabelNode();
            InsnList il = helper.instructions;
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lInline));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TPE, "isShutdown", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lInline));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TPE, "isTerminated", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lInline));

            il.add(lTryStart);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TPE, "execute", "(L" + RUNNABLE + ";)V", false));
            il.add(lTryEnd);
            il.add(new InsnNode(RETURN));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 2, new Object[] { TPE, RUNNABLE }, 1, new Object[] { REJ_EX }));
            il.add(new InsnNode(POP));

            il.add(lInline);
            il.add(new FrameNode(F_FULL, 2, new Object[] { TPE, RUNNABLE }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, RUNNABLE, "run", "()V", true));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 2, new Object[] { TPE, RUNNABLE }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));

            helper.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, REJ_EX));
        }
        cn.methods.add(helper);
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", Boolean.TRUE);
        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // Shared safe lambda$close$0 rewriter: try { level.close(); } catch (Throwable) { log; } finally { future.complete(null); }
    // -------------------------------------------------------------------------
    private static void rewriteSafeCloseLambda(ClassNode cn, String owner, String levelType) {
        MethodNode lam = requireMethod(cn, "lambda$close$0", "(L" + levelType + ";L" + CF + ";)V");
        lam.instructions.clear();
        lam.tryCatchBlocks.clear();
        lam.localVariables = null;

        LabelNode lTry = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCatchEnd = new LabelNode();
        LabelNode lFinally = new LabelNode();
        LabelNode lComplete = new LabelNode();

        InsnList il = lam.instructions;
        il.add(lTry);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, levelType, "close", "()V", false));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(GOTO, lComplete));

        il.add(lCatch);
        il.add(new FrameNode(F_FULL, 2, new Object[] { levelType, CF }, 1, new Object[] { THROWABLE }));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new FieldInsnNode(GETSTATIC, owner, "LOGGER", "L" + DH_LOGGER + ";"));
        il.add(new LdcInsnNode("Error closing level [{}] during world shutdown."));
        il.add(new InsnNode(ICONST_2));
        il.add(new TypeInsnNode(ANEWARRAY, OBJECT));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(AASTORE));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_LOGGER, "error", "(L" + STRING + ";[L" + OBJECT + ";)V", false));
        il.add(lCatchEnd);
        il.add(new JumpInsnNode(GOTO, lComplete));

        il.add(lFinally);
        il.add(new FrameNode(F_FULL, 2, new Object[] { levelType, CF }, 1, new Object[] { THROWABLE }));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CF, "complete", "(L" + OBJECT + ";)Z", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ATHROW));

        il.add(lComplete);
        il.add(new FrameNode(F_FULL, 2, new Object[] { levelType, CF }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CF, "complete", "(L" + OBJECT + ";)Z", false));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(RETURN));

        lam.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lTryEnd, lCatch, THROWABLE));
        lam.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lTryEnd, lFinally, null));
        lam.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatchEnd, lFinally, null));
    }

    // -------------------------------------------------------------------------
    // ASM & ZIP Helpers
    // -------------------------------------------------------------------------
    private static ClassNode readNode(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeNode(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) {
                return true;
            }
        }
        return false;
    }

    private static void requireField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) {
                return;
            }
        }
        throw new IllegalStateException("Missing field " + cn.name + "." + name + ":" + desc);
    }

    private static void ensureField(ClassNode cn, int access, String name, String desc, Object value) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) {
                return;
            }
        }
        cn.fields.add(new FieldNode(access, name, desc, null, value));
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return m;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static MethodInsnNode findMethodInsn(MethodNode mn, int op, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == op
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return mi;
            }
        }
        return null;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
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

    private static InvokeDynamicInsnNode findFirstIndy(MethodNode mn, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy && name.equals(indy.name)) {
                return indy;
            }
        }
        return null;
    }

    private static AbstractInsnNode findLastOpcode(MethodNode mn, int opcode) {
        for (AbstractInsnNode n = mn.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == opcode) {
                return n;
            }
        }
        throw new IllegalStateException("Missing opcode " + opcode + " in " + mn.name + mn.desc);
    }

    private static void verifyClass(byte[] bytes, String label) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), ClassReader.EXPAND_FRAMES);
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!methods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + m.name + m.desc);
            }
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, m);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "BasicVerifier failed in " + label + " :: " + m.name + m.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) {
            return false;
        }
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] manifest) {
        String text = new String(manifest, StandardCharsets.UTF_8);
        StringBuilder out = new StringBuilder(text.length());
        String[] lines = text.split("\r?\n", -1);
        for (int i = 0; i < lines.length; i++) {
            String line = lines[i];
            if (DIGEST_LINE.matcher(line).matches()) {
                while (i + 1 < lines.length && lines[i + 1].startsWith(" ")) {
                    i++;
                }
                continue;
            }
            out.append(line);
            if (i + 1 < lines.length) {
                out.append("\r\n");
            }
        }
        return out.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream in = zf.getInputStream(ze);
             ByteArrayOutputStream bos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[8192];
            int r;
            while ((r = in.read(buf)) >= 0) {
                bos.write(buf, 0, r);
            }
            return bos.toByteArray();
        }
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry in, byte[] data, boolean stored) throws IOException {
        ZipEntry out = new ZipEntry(in.getName());
        out.setTime(in.getTime());
        if (in.getLastModifiedTime() != null) {
            out.setLastModifiedTime(in.getLastModifiedTime());
        }
        if (in.getComment() != null) {
            out.setComment(in.getComment());
        }
        if (stored) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(data.length);
            out.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(out);
        zos.write(data);
        zos.closeEntry();
    }

    private static void moveReplace(Path src, Path dst) throws IOException {
        try {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException ex) {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
"""


def collect_target_jars(inputs: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in inputs:
        p = Path(raw).resolve()
        if p.is_dir():
            cand = p / DH_JAR
            if cand.is_file() and cand not in seen:
                seen.add(cand)
                found.append(cand)
        elif p.is_file() and p.name == DH_JAR and p not in seen:
            seen.add(p)
            found.append(p)
    return found


def run_asm(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    javac, java = find_java_tools()
    cp = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="s70_dh_lc_") as td:
        src = Path(td) / "S70DhLifecyclePatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2

        res = subprocess.run(
            [java, "-cp", str(td) + os.pathsep + cp, "S70DhLifecyclePatcher", mode, *(str(j) for j in jars)],
            capture_output=True,
            text=True,
        )
        if res.stdout:
            sys.stdout.write(res.stdout)
        if res.stderr:
            sys.stderr.write(res.stderr)
        return res.returncode


def self_test(jar: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="s70_dh_lc_st_") as td:
        tdir = Path(td)
        a = tdir / DH_JAR
        b = tdir / "b" / DH_JAR
        neg = tdir / "neg" / DH_JAR
        b.parent.mkdir()
        neg.parent.mkdir()
        shutil.copy2(jar, a)
        shutil.copy2(jar, b)
        with zipfile.ZipFile(neg, "w") as zout:
            zout.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        rc_pre = run_asm("check", [a], asm_dir)
        rc_neg = run_asm("check", [neg], asm_dir)
        rc_a1 = run_asm("apply", [a], asm_dir)
        h1 = sha256_file(a)
        rc_chk = run_asm("check", [a], asm_dir)
        rc_a2 = run_asm("apply", [a], asm_dir)
        h2 = sha256_file(a)
        rc_b1 = run_asm("apply", [b], asm_dir)
        hb = sha256_file(b)

        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            sigs = [n for n in zf.namelist() if is_signature_entry(n)]
            bad_jij = [
                i.filename
                for i in zf.infolist()
                if i.filename.lower().startswith("meta-inf/jarjar/")
                and i.filename.lower().endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]

        ok = (
            rc_pre == 1
            and rc_neg == 1
            and rc_a1 == 0
            and rc_chk == 0
            and rc_a2 == 0
            and rc_b1 == 0
            and h1 == h2
            and h1 == hb
            and tz is None
            and not sigs
            and not bad_jij
        )
        print(
            f"SELF_TEST {'PASS' if ok else 'FAIL'} | PRE={rc_pre} NEG={rc_neg} "
            f"IDEM={h1 == h2} DET={h1 == hb} testzip={tz} sigs={len(sigs)} bad_jij={len(bad_jij)} sha256={h1}"
        )
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="S70 DistantHorizons lifecycle & disconnect cleanup patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches in-place (idempotent).")
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched.")
    mode.add_argument("--self-test", action="store_true", help="Run temp-copy apply/idempotency/determinism/neg test.")
    parser.add_argument("--asm-dir", help="Optional directory containing OW2 ASM 9.x jars.")
    parser.add_argument("targets", nargs="+", help="Mods directory or DH JAR path(s).")
    args = parser.parse_args()

    jars = collect_target_jars(args.targets)
    if not jars:
        print(f"ERROR: no {DH_JAR} found in targets: {args.targets}", file=sys.stderr)
        return 2

    if args.self_test:
        return self_test(jars[0], args.asm_dir)

    rc = run_asm("apply" if args.apply else "check", jars, args.asm_dir)
    if rc != 0:
        return rc
    if args.apply:
        for jar in jars:
            verify_zip_integrity(jar)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
