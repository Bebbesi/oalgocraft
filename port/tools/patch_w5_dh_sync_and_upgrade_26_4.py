#!/usr/bin/env python3
"""Wave 5 (MC 26.4 / NeoForge 26.4.0.32-beta) DistantHorizons MP sync & upgrade patcher.

Deterministic, idempotent --apply / --check script covering ONLY:
  mods/DistantHorizons-3.4.1-26.4-fabric-neoforge.jar

Fixes (3 classes, 0 overlap with existing DH patchers):
  1. com/seibel/distanthorizons/core/multiplayer/server/FullDataSourceRequestHandler.class
     Cached-SQLite server fetch fast-path:
       When a clientTimestamp == null FullDataSourceRequestMessage hits a section that
       is already cached and fully generated (non-EMPTY, non-DOWN_SAMPLED, meeting
       generationStepsAreFullyGenerated) in the server's FullDataSourceV2Repo, serve it
       under syncOnLoginRateLimiter (at syncOnLoadRateLimit) instead of blocking behind
       generationRequestRateLimiter. Truly ungenerated / partial / DOWN_SAMPLED sections
       still go strictly through generationRequestRateLimiter. Probing runs asynchronously
       on ThreadPoolUtil.getFileHandlerExecutor() (never blocking Netty), payload encoding
       runs on getNetworkCompressionExecutor(), FullDataSourceV2 and PhantomArrayListCheckout
       are always closed, and syncOnLoginRateLimiter permits are always released on every
       exit path (closed session, cache miss, executor rejection, send error, completion).
  2. com/seibel/distanthorizons/core/multiplayer/client/AbstractFullDataNetworkRequestQueue.class
     Prevent CHUNKS_ONLY coarse-parent downsampling cascade & timestamp poisoning:
       In handleNetResponse, do not set dto.applyToChildren = true for detailLevel > 6 when
       level.remoteDataSourceProvider.getGeneratorPlan() == EDhApiGeneratorPlan.CHUNKS_ONLY.
       Coarse DL=1..8 horizon sections still sync and render normally, while never cascading
       downward to fabricate DL=0 DOWN_SAMPLED flat-cube stubs with fresh timestamps.
  3. com/seibel/distanthorizons/core/dataObjects/fullData/sources/FullDataSourceV2.class
     Clear sticky Regenerate=1 on real incoming data:
       In updateFromDataSource (same detail level branch), when incoming.regenerateLeaf is
       not TRUE and all columns of either incoming or the merged target have reached at
       least EDhApiWorldGenerationStep.FEATURES (8, covering FEATURES/LIGHT and excluding
       DOWN_SAMPLED=-1, EMPTY=0, and partial updates), clear this.regenerateLeaf = false
       instead of OR-ing true | false back to true.

Note on AbstractDhServerLevel.lambda$registerNetworkHandlers$0 (SyncOnLoad branch):
  Intentionally NOT modified. Rejecting detailLevel > 6 on SyncOnLoad for CHUNKS_ONLY
  would break distant DL=1..8 horizon syncing. Once Fix #2 disables applyToChildren on
  CHUNKS_ONLY clients, coarse DL=1..8 SyncOnLoad updates are safe and preserve horizon range.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES), explicit
F_FULL FrameNodes, CheckClassAdapter + BasicVerifier verification, STORED nested jar
preservation (exact size, compressedSize, CRC32), atomic replace, and testzip().

Usage:
  py port/tools/patch_w5_dh_sync_and_upgrade_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  py port/tools/patch_w5_dh_sync_and_upgrade_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"
TARGET_JARS = (DH_JAR,)
TARGET_SET = set(TARGET_JARS)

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
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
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
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class W5DhSyncAndUpgradePatcher {
    private static final String DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar";

    // Fix #1 types
    private static final String HDR = "com/seibel/distanthorizons/core/multiplayer/server/FullDataSourceRequestHandler";
    private static final String HDR_ENTRY = HDR + ".class";
    private static final String SPS = "com/seibel/distanthorizons/core/multiplayer/server/ServerPlayerState";
    private static final String RLS = SPS + "$RateLimiterSet";
    private static final String MSG = "com/seibel/distanthorizons/core/network/messages/fullData/FullDataSourceRequestMessage";
    private static final String RESP = "com/seibel/distanthorizons/core/network/messages/fullData/FullDataSourceResponseMessage";
    private static final String TRACKABLE = "com/seibel/distanthorizons/core/network/messages/AbstractTrackableMessage";
    private static final String REQ_DATA = "com/seibel/distanthorizons/core/multiplayer/server/DataSourceRequestGroup$RequestData";
    private static final String LIMITER = "com/seibel/distanthorizons/core/util/ratelimiting/SupplierBasedRateAndConcurrencyLimiter";
    private static final String SESSION_CFG = "com/seibel/distanthorizons/core/multiplayer/config/SessionConfig";
    private static final String CFG_SERVER = "com/seibel/distanthorizons/core/config/Config$Server";
    private static final String CFG_ENTRY = "com/seibel/distanthorizons/core/config/types/ConfigEntry";
    private static final String POOL_UTIL = "com/seibel/distanthorizons/core/util/threading/ThreadPoolUtil";
    private static final String EXEC = "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor";
    private static final String NET_SESSION = "com/seibel/distanthorizons/core/network/session/NetworkSession";
    private static final String GFDSP = "com/seibel/distanthorizons/core/file/fullDatafile/GeneratedFullDataSourceProvider";
    private static final String REPO = "com/seibel/distanthorizons/core/sql/repo/FullDataSourceV2Repo";
    private static final String PAL_POOL = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListPool";
    private static final String PAL_CHK = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListCheckout";
    private static final String PAYLOAD = "com/seibel/distanthorizons/core/multiplayer/fullData/FullDataPayload";
    private static final String SENDER = "com/seibel/distanthorizons/core/multiplayer/fullData/FullDataPayloadSender";
    private static final String DH_LOGGER = "com/seibel/distanthorizons/core/logging/DhLogger";
    private static final String SEC_POS = "com/seibel/distanthorizons/core/pos/DhSectionPos";
    private static final String BAL = "it/unimi/dsi/fastutil/bytes/ByteArrayList";
    private static final String CF = "java/util/concurrent/CompletableFuture";
    private static final String SB = "java/lang/StringBuilder";
    private static final String THROWABLE = "java/lang/Throwable";
    private static final String OBJECT = "java/lang/Object";
    private static final String INTEGER = "java/lang/Integer";
    private static final String LONG = "java/lang/Long";
    private static final String BOOLEAN = "java/lang/Boolean";
    private static final String STRING = "java/lang/String";
    private static final String RUNNABLE = "java/lang/Runnable";
    private static final String EXECUTOR = "java/util/concurrent/Executor";
    private static final String LIST = "java/util/List";

    // Fix #2 types
    private static final String NET_Q = "com/seibel/distanthorizons/core/multiplayer/client/AbstractFullDataNetworkRequestQueue";
    private static final String NET_Q_ENTRY = NET_Q + ".class";
    private static final String DTO = "com/seibel/distanthorizons/core/sql/dto/FullDataSourceV2DTO";
    private static final String CLIENT_LVL = "com/seibel/distanthorizons/core/level/DhClientLevel";
    private static final String REMOTE_PROV = "com/seibel/distanthorizons/core/file/fullDatafile/RemoteFullDataSourceProvider";
    private static final String GEN_PLAN = "com/seibel/distanthorizons/api/enums/worldGeneration/EDhApiGeneratorPlan";

    // Fix #3 types
    private static final String FDS = "com/seibel/distanthorizons/core/dataObjects/fullData/sources/FullDataSourceV2";
    private static final String FDS_ENTRY = FDS + ".class";
    private static final String BOOL_UTIL = "com/seibel/distanthorizons/core/util/BoolUtil";
    private static final String GEN_STEP = "com/seibel/distanthorizons/api/enums/worldGeneration/EDhApiWorldGenerationStep";

    private static final Handle LMF_HANDLE = new Handle(
        Opcodes.H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
            + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
            + "Ljava/lang/invoke/CallSite;",
        false
    );

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: W5DhSyncAndUpgradePatcher <apply|check> <jar>...");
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
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                if (isSignatureEntry(entries.nextElement().getName())) {
                    hasSignatures = true;
                }
            }
            issues += checkOrPatchEntry(zf, jarName, HDR_ENTRY, W5DhSyncAndUpgradePatcher::patchRequestHandler, apply, replacements);
            issues += checkOrPatchEntry(zf, jarName, NET_Q_ENTRY, W5DhSyncAndUpgradePatcher::patchNetworkRequestQueue, apply, replacements);
            issues += checkOrPatchEntry(zf, jarName, FDS_ENTRY, W5DhSyncAndUpgradePatcher::patchFullDataSourceV2, apply, replacements);
        }

        if (issues > 0) {
            return issues;
        }
        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return 0;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".w5dhsync.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8);
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp), StandardCharsets.UTF_8)) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry in = entries.nextElement();
                    String name = in.getName();
                    if (isSignatureEntry(name)) {
                        continue;
                    }
                    byte[] data = replacements.containsKey(name) ? replacements.get(name) : readEntry(zf, in);
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, in, data, in.getMethod() == ZipEntry.STORED);
                }
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + String.join(", ", replacements.keySet()) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return 0;
    }

    @FunctionalInterface
    private interface ClassPatcher {
        byte[] apply(byte[] original);
    }

    private static int checkOrPatchEntry(
            ZipFile zf,
            String jarName,
            String entryName,
            ClassPatcher patcher,
            boolean apply,
            Map<String, byte[]> replacements) throws IOException {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            System.err.println("MISSING_CLASS: " + jarName + " :: " + entryName);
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
            return 1;
        }
    }

    // -------------------------------------------------------------------------
    // Fix #1: FullDataSourceRequestHandler cached-SQLite sync fast-path
    // -------------------------------------------------------------------------
    private static byte[] patchRequestHandler(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = false;

        String qDesc = "(L" + SPS + ";L" + MSG + ";L" + RLS + ";)V";
        MethodNode mn = findMethod(cn, "queueWorldGenForRequestMessage", qDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing FullDataSourceRequestHandler.queueWorldGenForRequestMessage" + qDesc);
        }

        boolean callPatched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, Opcodes.INVOKESPECIAL, HDR, "oalgo$queueWorldGenWithCacheFastPath", qDesc)) {
                callPatched = true;
                break;
            }
        }
        if (!callPatched) {
            AbstractInsnNode cutStart = findWorldGenLimiterStart(mn);
            if (cutStart == null) {
                throw new IllegalStateException("Unexpected body in queueWorldGenForRequestMessage");
            }
            List<AbstractInsnNode> toRemove = new ArrayList<>();
            for (AbstractInsnNode n = cutStart; n != null; n = n.getNext()) {
                toRemove.add(n);
            }
            for (AbstractInsnNode n : toRemove) {
                mn.instructions.remove(n);
            }
            mn.localVariables = null;
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HDR, "oalgo$queueWorldGenWithCacheFastPath", qDesc, false));
            mn.instructions.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        }

        if (findMethod(cn, "oalgo$queueWorldGenWithCacheFastPath", qDesc) == null) {
            cn.methods.add(buildQueueWorldGenWithCacheFastPath(qDesc));
            changed = true;
        }
        if (findMethod(cn, "oalgo$queueUncachedWorldGen", qDesc) == null) {
            cn.methods.add(buildQueueUncachedWorldGen(qDesc));
            changed = true;
        }
        String isCachedDesc = "(L" + GFDSP + ";J)Z";
        if (findMethod(cn, "oalgo$isCachedFullyGenerated", isCachedDesc) == null) {
            cn.methods.add(buildIsCachedFullyGenerated(isCachedDesc));
            changed = true;
        }
        String probeDesc = "(L" + SPS + ";L" + MSG + ";L" + RLS + ";L" + EXEC + ";)V";
        if (findMethod(cn, "oalgo$probeAndDispatch", probeDesc) == null) {
            cn.methods.add(buildProbeAndDispatch(probeDesc, qDesc, isCachedDesc));
            changed = true;
        }
        String sendDesc = "(L" + SPS + ";L" + MSG + ";L" + RLS + ";L" + FDS + ";)V";
        if (findMethod(cn, "oalgo$sendCachedDataSource", sendDesc) == null) {
            cn.methods.add(buildSendCachedDataSource(sendDesc));
            changed = true;
        }
        String finishDesc = "(L" + MSG + ";L" + PAYLOAD + ";L" + RLS + ";)V";
        if (findMethod(cn, "oalgo$finishCachedSend", finishDesc) == null) {
            cn.methods.add(buildFinishCachedSend(finishDesc));
            changed = true;
        }

        if (!changed) {
            return null;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static AbstractInsnNode findWorldGenLimiterStart(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 3) {
                AbstractInsnNode next = nextReal(n);
                if (next instanceof FieldInsnNode f
                        && f.getOpcode() == Opcodes.GETFIELD
                        && RLS.equals(f.owner)
                        && "generationRequestRateLimiter".equals(f.name)
                        && ("L" + LIMITER + ";").equals(f.desc)) {
                    return n;
                }
            }
        }
        return null;
    }

    private static MethodNode buildQueueWorldGenWithCacheFastPath(String qDesc) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$queueWorldGenWithCacheFastPath", qDesc, null, null);
        InsnList il = m.instructions;
        LabelNode lFallback = new LabelNode();
        LabelNode lAcquired = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        // if (!playerState.sessionConfig.getSynchronizeOnLoad()) goto lFallback
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SPS, "sessionConfig", "L" + SESSION_CFG + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SESSION_CFG, "getSynchronizeOnLoad", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));

        // if (Config$Server.syncOnLoadRateLimit.get().intValue() <= 0) goto lFallback
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CFG_SERVER, "syncOnLoadRateLimit", "L" + CFG_ENTRY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CFG_ENTRY, "get", "()L" + OBJECT + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, INTEGER));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INTEGER, "intValue", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IFLE, lFallback));

        // fileExec = ThreadPoolUtil.getFileHandlerExecutor(); netExec = ThreadPoolUtil.getNetworkCompressionExecutor();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, POOL_UTIL, "getFileHandlerExecutor", "()L" + EXEC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, POOL_UTIL, "getNetworkCompressionExecutor", "()L" + EXEC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));

        // if (!rateLimiterSet.syncOnLoginRateLimiter.tryAcquire(msg)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RLS, "syncOnLoginRateLimiter", "L" + LIMITER + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIMITER, "tryAcquire", "(L" + OBJECT + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lAcquired));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lAcquired);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[] {HDR, SPS, MSG, RLS, EXEC, EXEC}, 0, new Object[0]));
        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        Handle probeHandle = new Handle(
            Opcodes.H_INVOKESPECIAL,
            HDR,
            "oalgo$probeAndDispatch",
            "(L" + SPS + ";L" + MSG + ";L" + RLS + ";L" + EXEC + ";)V",
            false
        );
        il.add(new InvokeDynamicInsnNode(
            "run",
            "(L" + HDR + ";L" + SPS + ";L" + MSG + ";L" + RLS + ";L" + EXEC + ";)L" + RUNNABLE + ";",
            LMF_HANDLE,
            Type.getType("()V"),
            probeHandle,
            Type.getType("()V")
        ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CF, "runAsync", "(L" + RUNNABLE + ";L" + EXECUTOR + ";)L" + CF + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lTryEnd);
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[] {HDR, SPS, MSG, RLS, EXEC, EXEC}, 1, new Object[] {THROWABLE}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RLS, "syncOnLoginRateLimiter", "L" + LIMITER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIMITER, "release", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] {HDR, SPS, MSG, RLS}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HDR, "oalgo$queueUncachedWorldGen", qDesc, false));
        il.add(new InsnNode(Opcodes.RETURN));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        return m;
    }

    private static MethodNode buildQueueUncachedWorldGen(String qDesc) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$queueUncachedWorldGen", qDesc, null, null);
        InsnList il = m.instructions;
        LabelNode lOk = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RLS, "generationRequestRateLimiter", "L" + LIMITER + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIMITER, "tryAcquire", "(L" + OBJECT + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lOk);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] {HDR, SPS, MSG, RLS}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, REQ_DATA));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, REQ_DATA, "<init>", qDesc, false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HDR, "doQueueWorldGenForRequestMessage", "(L" + REQ_DATA + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    private static MethodNode buildIsCachedFullyGenerated(String desc) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isCachedFullyGenerated", desc, null, null);
        InsnList il = m.instructions;
        LabelNode lFalse = new LabelNode();
        LabelNode lNotCached = new LabelNode();
        LabelNode lCloseRet = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        // repo = provider.repo; if (repo == null || !repo.existsWithKey(Long.valueOf(pos))) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, GFDSP, "repo", "L" + REPO + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LONG, "valueOf", "(J)L" + LONG + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REPO, "existsWithKey", "(L" + OBJECT + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));

        // try (checkout = GeneratedFullDataSourceProvider.ARRAY_LIST_POOL.checkoutByteArrays(1))
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, GFDSP, "ARRAY_LIST_POOL", "L" + PAL_POOL + ";"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAL_POOL, "checkoutByteArrays", "(I)L" + PAL_CHK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAL_CHK, "getByteArray", "(II)L" + BAL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REPO, "getColumnGenerationStepForPos", "(JL" + BAL + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BAL, "size", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotCached));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GFDSP, "generationStepsAreFullyGenerated", "(JL" + BAL + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotCached));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCloseRet));

        il.add(lNotCached);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[] {GFDSP, Opcodes.LONG, REPO, PAL_CHK, BAL}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        il.add(lCloseRet);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[] {GFDSP, Opcodes.LONG, REPO, PAL_CHK, BAL, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(lTryEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAL_CHK, "close", "()V", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] {GFDSP, Opcodes.LONG, REPO, PAL_CHK}, 1, new Object[] {THROWABLE}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAL_CHK, "close", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] {GFDSP, Opcodes.LONG, REPO}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        return m;
    }

    private static MethodNode buildProbeAndDispatch(String probeDesc, String qDesc, String isCachedDesc) {
        // Locals: 0=this, 1=playerState, 2=msg, 3=rateLimiterSet, 4=netExec, 5=permitTransferred, 6=cachedDs
        // Inside try: 7=provider, 8..9=pos(J), 10=dsToSend, 11=sendRejected
        // In outer catch: 7=outerThrowable
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$probeAndDispatch", probeDesc, null, null);
        InsnList il = m.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lSessionOk = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lMissAfterClose = new LabelNode();
        LabelNode lSendTryStart = new LabelNode();
        LabelNode lSendTryEnd = new LabelNode();
        LabelNode lSendCatch = new LabelNode();
        LabelNode lClosedTryEnd = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lDispatchWg = new LabelNode();
        LabelNode lRet = new LabelNode();
        LabelNode lOuterCatch = new LabelNode();
        LabelNode lOuterRel = new LabelNode();
        LabelNode lOuterDone = new LabelNode();

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lTryStart);
        // if (playerState.networkSession != null && playerState.networkSession.isClosed()) { release sync permit; return; }
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SPS, "networkSession", "L" + NET_SESSION + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSessionOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SPS, "networkSession", "L" + NET_SESSION + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NET_SESSION, "isClosed", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSessionOk));
        il.add(lClosedTryEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RLS, "syncOnLoginRateLimiter", "L" + LIMITER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIMITER, "release", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lSessionOk);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[] {HDR, SPS, MSG, RLS, EXEC, Opcodes.INTEGER, FDS}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HDR, "fullDataSourceProvider", "()L" + GFDSP + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, GFDSP, "repo", "L" + REPO + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MSG, "sectionPos", "J"));
        il.add(new VarInsnNode(Opcodes.LSTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.LLOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HDR, "oalgo$isCachedFullyGenerated", isCachedDesc, false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lMiss));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.LLOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GFDSP, "get", "(J)L" + FDS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FDS, "columnGenerationSteps", "L" + BAL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BAL, "size", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.LLOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FDS, "columnGenerationSteps", "L" + BAL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GFDSP, "generationStepsAreFullyGenerated", "(JL" + BAL + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lMiss));

        // Cache hit: transfer ds ownership to dsToSend (10), null out cachedDs (6)
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lSendTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        Handle sendHandle = new Handle(
            Opcodes.H_INVOKESPECIAL,
            HDR,
            "oalgo$sendCachedDataSource",
            "(L" + SPS + ";L" + MSG + ";L" + RLS + ";L" + FDS + ";)V",
            false
        );
        il.add(new InvokeDynamicInsnNode(
            "run",
            "(L" + HDR + ";L" + SPS + ";L" + MSG + ";L" + RLS + ";L" + FDS + ";)L" + RUNNABLE + ";",
            LMF_HANDLE,
            Type.getType("()V"),
            sendHandle,
            Type.getType("()V")
        ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CF, "runAsync", "(L" + RUNNABLE + ";L" + EXECUTOR + ";)L" + CF + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(lSendTryEnd);
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lSendCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[] {HDR, SPS, MSG, RLS, EXEC, Opcodes.INTEGER, FDS, GFDSP, Opcodes.LONG, FDS}, 1, new Object[] {THROWABLE}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FDS, "close", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new InsnNode(Opcodes.ATHROW));

        // Cache miss: close cachedDs if non-null, exit try block, release sync permit, dispatch uncached worldgen
        il.add(lMiss);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[] {HDR, SPS, MSG, RLS, EXEC, Opcodes.INTEGER, FDS}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMissAfterClose));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FDS, "close", "()V", false));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lMissAfterClose);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[] {HDR, SPS, MSG, RLS, EXEC, Opcodes.INTEGER, FDS}, 0, new Object[0]));
        il.add(lTryEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RLS, "syncOnLoginRateLimiter", "L" + LIMITER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIMITER, "release", "()V", false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SPS, "networkSession", "L" + NET_SESSION + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDispatchWg));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SPS, "networkSession", "L" + NET_SESSION + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NET_SESSION, "isClosed", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        il.add(lDispatchWg);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[] {HDR, SPS, MSG, RLS, EXEC, Opcodes.INTEGER, FDS}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HDR, "oalgo$queueUncachedWorldGen", qDesc, false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[] {HDR, SPS, MSG, RLS, EXEC, Opcodes.INTEGER, FDS}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lOuterCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[] {HDR, SPS, MSG, RLS, EXEC, Opcodes.INTEGER, FDS}, 1, new Object[] {THROWABLE}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lOuterRel));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FDS, "close", "()V", false));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lOuterRel);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[] {HDR, SPS, MSG, RLS, EXEC, Opcodes.INTEGER, FDS, THROWABLE}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNE, lOuterDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RLS, "syncOnLoginRateLimiter", "L" + LIMITER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIMITER, "release", "()V", false));

        il.add(lOuterDone);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[] {HDR, SPS, MSG, RLS, EXEC, Opcodes.INTEGER, FDS, THROWABLE}, 0, new Object[0]));
        emitLogError(il, "Unexpected issue probing cached LOD for pos [", 2, 7);
        il.add(new InsnNode(Opcodes.RETURN));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lSendTryStart, lSendTryEnd, lSendCatch, null));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lClosedTryEnd, lOuterCatch, null));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lSessionOk, lTryEnd, lOuterCatch, null));
        return m;
    }

    private static MethodNode buildSendCachedDataSource(String sendDesc) {
        // Locals: 0=this, 1=playerState, 2=msg, 3=rateLimiterSet, 4=ds, 5=permitTransferred, 6=payload, 7=err
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$sendCachedDataSource", sendDesc, null, null);
        InsnList il = m.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lPayloadEnd = new LabelNode();
        LabelNode lPayloadCatch = new LabelNode();
        LabelNode lAfterPayload = new LabelNode();
        LabelNode lClosedEnd = new LabelNode();
        LabelNode lDoSend = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lOuterCatch = new LabelNode();
        LabelNode lOuterDone = new LabelNode();

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        il.add(lTryStart);
        il.add(new TypeInsnNode(Opcodes.NEW, PAYLOAD));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MSG, "sectionPos", "J"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HDR, "getAllBeamsForPos", "(J)L" + LIST + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PAYLOAD, "<init>", "(L" + FDS + ";L" + LIST + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(lPayloadEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FDS, "close", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterPayload));

        il.add(lPayloadCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[] {HDR, SPS, MSG, RLS, FDS, Opcodes.INTEGER}, 1, new Object[] {THROWABLE}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FDS, "close", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lAfterPayload);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[] {HDR, SPS, MSG, RLS, FDS, Opcodes.INTEGER, PAYLOAD}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SPS, "networkSession", "L" + NET_SESSION + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDoSend));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SPS, "networkSession", "L" + NET_SESSION + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NET_SESSION, "isClosed", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDoSend));
        il.add(lClosedEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RLS, "syncOnLoginRateLimiter", "L" + LIMITER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIMITER, "release", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lDoSend);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[] {HDR, SPS, MSG, RLS, FDS, Opcodes.INTEGER, PAYLOAD}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SPS, "fullDataPayloadSender", "L" + SENDER + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        Handle finishHandle = new Handle(
            Opcodes.H_INVOKESTATIC,
            HDR,
            "oalgo$finishCachedSend",
            "(L" + MSG + ";L" + PAYLOAD + ";L" + RLS + ";)V",
            false
        );
        il.add(new InvokeDynamicInsnNode(
            "run",
            "(L" + MSG + ";L" + PAYLOAD + ";L" + RLS + ";)L" + RUNNABLE + ";",
            LMF_HANDLE,
            Type.getType("()V"),
            finishHandle,
            Type.getType("()V")
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SENDER, "sendInChunks", "(L" + PAYLOAD + ";L" + RUNNABLE + ";)V", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(lTryEnd);
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lOuterCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[] {HDR, SPS, MSG, RLS, FDS, Opcodes.INTEGER}, 1, new Object[] {THROWABLE}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNE, lOuterDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RLS, "syncOnLoginRateLimiter", "L" + LIMITER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIMITER, "release", "()V", false));

        il.add(lOuterDone);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[] {HDR, SPS, MSG, RLS, FDS, Opcodes.INTEGER, Opcodes.TOP, THROWABLE}, 0, new Object[0]));
        emitLogError(il, "Unexpected issue sending cached LOD for pos [", 2, 7);
        il.add(new InsnNode(Opcodes.RETURN));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lPayloadEnd, lPayloadCatch, null));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lClosedEnd, lOuterCatch, null));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lDoSend, lTryEnd, lOuterCatch, null));
        return m;
    }

    private static MethodNode buildFinishCachedSend(String desc) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$finishCachedSend", desc, null, null);
        InsnList il = m.instructions;
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        il.add(lStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, RESP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, RESP, "<init>", "(L" + PAYLOAD + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MSG, "sendResponse", "(L" + TRACKABLE + ";)V", false));
        il.add(lEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RLS, "syncOnLoginRateLimiter", "L" + LIMITER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIMITER, "release", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] {MSG, PAYLOAD, RLS}, 1, new Object[] {THROWABLE}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RLS, "syncOnLoginRateLimiter", "L" + LIMITER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIMITER, "release", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ATHROW));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, null));
        return m;
    }

    private static void emitLogError(InsnList il, String prefix, int msgVar, int errVar) {
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, HDR, "LOGGER", "L" + DH_LOGGER + ";"));
        il.add(new TypeInsnNode(Opcodes.NEW, SB));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SB, "<init>", "()V", false));
        il.add(new LdcInsnNode(prefix));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, msgVar));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MSG, "sectionPos", "J"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SEC_POS, "toString", "(J)L" + STRING + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new LdcInsnNode("], error: ["));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, errVar));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THROWABLE, "getMessage", "()L" + STRING + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new LdcInsnNode("]."));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "toString", "()L" + STRING + ";", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, OBJECT));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, errVar));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DH_LOGGER, "error", "(L" + STRING + ";[L" + OBJECT + ";)V", false));
    }

    // -------------------------------------------------------------------------
    // Fix #2: AbstractFullDataNetworkRequestQueue disable CHUNKS_ONLY applyToChildren
    // -------------------------------------------------------------------------
    private static byte[] patchNetworkRequestQueue(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = false;

        String hDesc = "(L" + NET_Q + "$NetRequestTask;L" + RESP + ";L" + THROWABLE + ";)V";
        MethodNode mn = findMethod(cn, "handleNetResponse", hDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing AbstractFullDataNetworkRequestQueue.handleNetResponse" + hDesc);
        }

        String helperDesc = "(L" + NET_Q + ";J)Z";
        boolean callPatched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, Opcodes.INVOKESTATIC, NET_Q, "oalgo$shouldApplyToChildren", helperDesc)) {
                callPatched = true;
                break;
            }
        }
        if (!callPatched) {
            AbstractInsnNode[] bounds = findApplyToChildrenBlock(mn);
            if (bounds == null) {
                throw new IllegalStateException("Could not locate dto.applyToChildren assignment in handleNetResponse");
            }
            AbstractInsnNode first = bounds[0];
            AbstractInsnNode last = bounds[1];
            AbstractInsnNode anchor = first.getPrevious();

            List<AbstractInsnNode> toRemove = new ArrayList<>();
            for (AbstractInsnNode n = first; n != null; n = n.getNext()) {
                toRemove.add(n);
                if (n == last) {
                    break;
                }
            }
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            repl.add(new VarInsnNode(Opcodes.ALOAD, 4));
            repl.add(new FieldInsnNode(Opcodes.GETFIELD, DTO, "pos", "J"));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NET_Q, "oalgo$shouldApplyToChildren", helperDesc, false));
            if (anchor != null) {
                mn.instructions.insert(anchor, repl);
            } else {
                mn.instructions.insert(repl);
            }
            for (AbstractInsnNode n : toRemove) {
                mn.instructions.remove(n);
            }
            mn.localVariables = null;
            changed = true;
        }

        if (findMethod(cn, "oalgo$shouldApplyToChildren", helperDesc) == null) {
            cn.methods.add(buildShouldApplyToChildren(helperDesc));
            changed = true;
        }

        if (!changed) {
            return null;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static AbstractInsnNode[] findApplyToChildrenBlock(MethodNode mn) {
        // Match: ALOAD 4; GETFIELD DTO.pos; INVOKESTATIC DhSectionPos.getDetailLevel; BIPUSH 6;
        //        IF_ICMPLE; ICONST_1; GOTO; ICONST_0; INVOKESTATIC Boolean.valueOf; PUTFIELD DTO.applyToChildren
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 4)) {
                continue;
            }
            AbstractInsnNode i1 = nextReal(n);
            AbstractInsnNode i2 = nextReal(i1);
            AbstractInsnNode i3 = nextReal(i2);
            AbstractInsnNode i4 = nextReal(i3);
            AbstractInsnNode i5 = nextReal(i4);
            AbstractInsnNode i6 = nextReal(i5);
            AbstractInsnNode i7 = nextReal(i6);
            AbstractInsnNode i8 = nextReal(i7);
            AbstractInsnNode i9 = nextReal(i8);
            if (i1 instanceof FieldInsnNode f1 && f1.getOpcode() == Opcodes.GETFIELD && DTO.equals(f1.owner) && "pos".equals(f1.name) && "J".equals(f1.desc)
                    && isMethod(i2, Opcodes.INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B")
                    && i3 instanceof IntInsnNode bi && bi.getOpcode() == Opcodes.BIPUSH && bi.operand == 6
                    && i4 instanceof JumpInsnNode j4 && j4.getOpcode() == Opcodes.IF_ICMPLE
                    && i5 != null && i5.getOpcode() == Opcodes.ICONST_1
                    && i6 instanceof JumpInsnNode j6 && j6.getOpcode() == Opcodes.GOTO
                    && i7 != null && i7.getOpcode() == Opcodes.ICONST_0
                    && isMethod(i8, Opcodes.INVOKESTATIC, BOOLEAN, "valueOf", "(Z)L" + BOOLEAN + ";")
                    && i9 instanceof FieldInsnNode f9 && f9.getOpcode() == Opcodes.PUTFIELD && DTO.equals(f9.owner) && "applyToChildren".equals(f9.name) && ("L" + BOOLEAN + ";").equals(f9.desc)) {
                return new AbstractInsnNode[] {n, i7};
            }
        }
        return null;
    }

    private static MethodNode buildShouldApplyToChildren(String desc) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$shouldApplyToChildren", desc, null, null);
        InsnList il = m.instructions;
        LabelNode lCheckPlan = new LabelNode();
        LabelNode lReturnTrue = new LabelNode();

        // if (DhSectionPos.getDetailLevel(pos) > 6) goto lCheckPlan; return false;
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCheckPlan));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // if (self != null && self.level != null && self.level.remoteDataSourceProvider != null
        //         && self.level.remoteDataSourceProvider.getGeneratorPlan() == EDhApiGeneratorPlan.CHUNKS_ONLY) return false;
        il.add(lCheckPlan);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {NET_Q, Opcodes.LONG}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, NET_Q, "level", "L" + CLIENT_LVL + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, NET_Q, "level", "L" + CLIENT_LVL + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CLIENT_LVL, "remoteDataSourceProvider", "L" + REMOTE_PROV + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, NET_Q, "level", "L" + CLIENT_LVL + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CLIENT_LVL, "remoteDataSourceProvider", "L" + REMOTE_PROV + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REMOTE_PROV, "getGeneratorPlan", "()L" + GEN_PLAN + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, GEN_PLAN, "CHUNKS_ONLY", "L" + GEN_PLAN + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lReturnTrue));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lReturnTrue);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {NET_Q, Opcodes.LONG}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    // -------------------------------------------------------------------------
    // Fix #3: FullDataSourceV2 clear sticky regenerateLeaf on fully generated data
    // -------------------------------------------------------------------------
    private static byte[] patchFullDataSourceV2(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = false;

        String uDesc = "(L" + FDS + ";)Z";
        MethodNode mn = findMethod(cn, "updateFromDataSource", uDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing FullDataSourceV2.updateFromDataSource" + uDesc);
        }

        String mergeDesc = "(L" + FDS + ";L" + FDS + ";)V";
        boolean callPatched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, Opcodes.INVOKESTATIC, FDS, "oalgo$mergeRegenerateLeaf", mergeDesc)) {
                callPatched = true;
                break;
            }
        }
        if (!callPatched) {
            AbstractInsnNode[] bounds = findRegenerateLeafMergeBlock(mn);
            if (bounds == null) {
                throw new IllegalStateException("Could not locate regenerateLeaf merge block in updateFromDataSource");
            }
            AbstractInsnNode first = bounds[0];
            AbstractInsnNode last = bounds[1];
            AbstractInsnNode anchor = first.getPrevious();

            List<AbstractInsnNode> toRemove = new ArrayList<>();
            for (AbstractInsnNode n = first; n != null; n = n.getNext()) {
                toRemove.add(n);
                if (n == last) {
                    break;
                }
            }
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FDS, "oalgo$mergeRegenerateLeaf", mergeDesc, false));
            if (anchor != null) {
                mn.instructions.insert(anchor, repl);
            } else {
                mn.instructions.insert(repl);
            }
            for (AbstractInsnNode n : toRemove) {
                mn.instructions.remove(n);
            }
            mn.localVariables = null;
            changed = true;
        }

        if (findMethod(cn, "oalgo$mergeRegenerateLeaf", mergeDesc) == null) {
            cn.methods.add(buildMergeRegenerateLeaf(mergeDesc));
            changed = true;
        }
        String fullDesc = "(L" + BAL + ";)Z";
        if (findMethod(cn, "oalgo$isFullyGeneratedForRegenClear", fullDesc) == null) {
            cn.methods.add(buildIsFullyGeneratedForRegenClear(fullDesc));
            changed = true;
        }

        if (!changed) {
            return null;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static AbstractInsnNode[] findRegenerateLeafMergeBlock(MethodNode mn) {
        // Match PC 171..214 in updateFromDataSource (stopping right before GOTO 325)
        String bDesc = "L" + BOOLEAN + ";";
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0)) {
                continue;
            }
            AbstractInsnNode[] ops = new AbstractInsnNode[19];
            AbstractInsnNode cur = n;
            ops[0] = cur;
            for (int i = 1; i < ops.length; i++) {
                cur = nextReal(cur);
                ops[i] = cur;
            }
            if (ops[18] == null) {
                continue;
            }
            boolean match =
                isField(ops[1], Opcodes.GETFIELD, FDS, "regenerateLeaf", bDesc)
                && ops[2] instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFNONNULL
                && isAload(ops[3], 1)
                && isField(ops[4], Opcodes.GETFIELD, FDS, "regenerateLeaf", bDesc)
                && ops[5] instanceof JumpInsnNode j5 && j5.getOpcode() == Opcodes.IFNULL
                && isAload(ops[6], 0)
                && isAload(ops[7], 0)
                && isField(ops[8], Opcodes.GETFIELD, FDS, "regenerateLeaf", bDesc)
                && isMethod(ops[9], Opcodes.INVOKESTATIC, BOOL_UTIL, "falseIfNull", "(" + bDesc + ")Z")
                && ops[10] instanceof JumpInsnNode j10 && j10.getOpcode() == Opcodes.IFNE
                && isAload(ops[11], 1)
                && isField(ops[12], Opcodes.GETFIELD, FDS, "regenerateLeaf", bDesc)
                && isMethod(ops[13], Opcodes.INVOKESTATIC, BOOL_UTIL, "falseIfNull", "(" + bDesc + ")Z")
                && ops[14] instanceof JumpInsnNode j14 && j14.getOpcode() == Opcodes.IFEQ
                && ops[15].getOpcode() == Opcodes.ICONST_1
                && ops[16] instanceof JumpInsnNode j16 && j16.getOpcode() == Opcodes.GOTO
                && ops[17].getOpcode() == Opcodes.ICONST_0
                && isMethod(ops[18], Opcodes.INVOKESTATIC, BOOLEAN, "valueOf", "(Z)" + bDesc);
            if (!match) {
                continue;
            }
            AbstractInsnNode put = nextReal(ops[18]);
            if (isField(put, Opcodes.PUTFIELD, FDS, "regenerateLeaf", bDesc)) {
                return new AbstractInsnNode[] {ops[0], put};
            }
        }
        return null;
    }

    private static MethodNode buildMergeRegenerateLeaf(String desc) {
        String bDesc = "L" + BOOLEAN + ";";
        String fullDesc = "(L" + BAL + ";)Z";
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$mergeRegenerateLeaf", desc, null, null);
        InsnList il = m.instructions;
        LabelNode lHasAny = new LabelNode();
        LabelNode lNotIncTrue = new LabelNode();
        LabelNode lClear = new LabelNode();
        LabelNode lKeep = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FDS, "regenerateLeaf", bDesc));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FDS, "regenerateLeaf", bDesc));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // if (cur == null && inc == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasAny));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasAny));
        il.add(new InsnNode(Opcodes.RETURN));

        // if (BoolUtil.falseIfNull(inc)) { target.regenerateLeaf = Boolean.TRUE; return; }
        il.add(lHasAny);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] {FDS, FDS, BOOLEAN, BOOLEAN}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BOOL_UTIL, "falseIfNull", "(" + bDesc + ")Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotIncTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BOOLEAN, "TRUE", bDesc));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, FDS, "regenerateLeaf", bDesc));
        il.add(new InsnNode(Opcodes.RETURN));

        // boolean curFlag = BoolUtil.falseIfNull(cur);
        // if (curFlag && (isFullyGenerated(incoming.columnGenerationSteps) || isFullyGenerated(target.columnGenerationSteps))) {
        //     target.regenerateLeaf = Boolean.FALSE; return;
        // }
        il.add(lNotIncTrue);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] {FDS, FDS, BOOLEAN, BOOLEAN}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BOOL_UTIL, "falseIfNull", "(" + bDesc + ")Z", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lKeep));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FDS, "columnGenerationSteps", "L" + BAL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FDS, "oalgo$isFullyGeneratedForRegenClear", fullDesc, false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lClear));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FDS, "columnGenerationSteps", "L" + BAL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FDS, "oalgo$isFullyGeneratedForRegenClear", fullDesc, false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lKeep));

        il.add(lClear);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[] {FDS, FDS, BOOLEAN, BOOLEAN, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BOOLEAN, "FALSE", bDesc));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, FDS, "regenerateLeaf", bDesc));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lKeep);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[] {FDS, FDS, BOOLEAN, BOOLEAN, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BOOLEAN, "valueOf", "(Z)" + bDesc, false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, FDS, "regenerateLeaf", bDesc));
        il.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    private static MethodNode buildIsFullyGeneratedForRegenClear(String desc) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isFullyGeneratedForRegenClear", desc, null, null);
        InsnList il = m.instructions;
        LabelNode lNonNull = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {BAL}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BAL, "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFGT, lLoop));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // byte minStep = EDhApiWorldGenerationStep.FEATURES.value; (8)
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {BAL, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, GEN_STEP, "FEATURES", "L" + GEN_STEP + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, GEN_STEP, "value", "B"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));

        LabelNode lCond = new LabelNode();
        il.add(lCond);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] {BAL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BAL, "getByte", "(I)B", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        LabelNode lNext = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNext));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] {BAL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new org.objectweb.asm.tree.IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCond));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] {BAL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    // -------------------------------------------------------------------------
    // Helpers & Verification
    // -------------------------------------------------------------------------
    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) {
            return null;
        }
        for (AbstractInsnNode c = n.getNext(); c != null; c = c.getNext()) {
            if (c.getOpcode() >= 0) {
                return c;
            }
        }
        return null;
    }

    private static boolean isAload(AbstractInsnNode n, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == var;
    }

    private static boolean isField(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof FieldInsnNode f
            && f.getOpcode() == opcode
            && owner.equals(f.owner)
            && name.equals(f.name)
            && desc.equals(f.desc);
    }

    private static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == opcode
            && owner.equals(m.owner)
            && name.equals(m.name)
            && desc.equals(m.desc);
    }

    private static void verifyClass(byte[] classBytes, String label) {
        try {
            ClassReader cr = new ClassReader(classBytes);
            ClassWriter cw = new ClassWriter(0);
            cr.accept(new CheckClassAdapter(cw, true), 0);

            ClassNode cn = new ClassNode();
            new ClassReader(classBytes).accept(cn, ClassReader.EXPAND_FRAMES);
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            for (MethodNode mn : cn.methods) {
                try {
                    analyzer.analyze(cn.name, mn);
                } catch (AnalyzerException ex) {
                    throw new IllegalStateException(
                        "BasicVerifier failed for " + label + " :: " + mn.name + mn.desc + ": " + ex.getMessage(), ex);
                }
            }
        } catch (RuntimeException ex) {
            throw new IllegalStateException("Class verification failed for " + label + ": " + ex.getMessage(), ex);
        }
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry in, byte[] data, boolean stored) throws IOException {
        ZipEntry out = new ZipEntry(in.getName());
        if (in.getExtra() != null) {
            out.setExtra(in.getExtra());
        }
        if (in.getLastModifiedTime() != null) {
            out.setLastModifiedTime(in.getLastModifiedTime());
        } else if (in.getTime() != -1L) {
            out.setTime(in.getTime());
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
        if (data.length > 0) {
            zos.write(data);
        }
        zos.closeEntry();
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) {
            return false;
        }
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] sections = text.split("\n\n", -1);
        List<String> kept = new ArrayList<>();
        for (int i = 0; i < sections.length; i++) {
            String sec = sections[i];
            if (i == 0) {
                kept.add(sec.replaceAll("^\n+|\n+$", ""));
                continue;
            }
            String[] lines = sec.split("\n", -1);
            List<String> filtered = new ArrayList<>();
            boolean hasName = false;
            for (String ln : lines) {
                if (ln.isEmpty() || DIGEST_LINE.matcher(ln).matches()) {
                    continue;
                }
                if (ln.startsWith("Name:")) {
                    hasName = true;
                }
                filtered.add(ln);
            }
            if (hasName && filtered.size() > 1) {
                kept.add(String.join("\r\n", filtered));
            }
        }
        return (String.join("\r\n\r\n", kept) + "\r\n").getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze);
             ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int r;
            while ((r = is.read(buf)) != -1) {
                baos.write(buf, 0, r);
            }
            return baos.toByteArray();
        }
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


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    if not jars:
        return 0
    lib_jars = [str(p) for p in find_asm_jars(asm_dir)]
    javac_bin, java_bin = find_java_tools()
    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="w5_dh_sync_") as tmp:
        src = Path(tmp) / "W5DhSyncAndUpgradePatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "W5DhSyncAndUpgradePatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def check_archives(jars: list[Path]) -> int:
    issues = 0
    for jp in jars:
        fname = jp.name
        try:
            verify_zip_integrity(jp)
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            issues += 1
            continue
        with zipfile.ZipFile(jp, "r") as zf:
            nested_count = 0
            for info in zf.infolist():
                entry = info.filename
                if is_signature_entry(entry):
                    print(f"SIGNATURE_PRESENT: {fname} :: {entry}", file=sys.stderr)
                    issues += 1
                if entry.endswith(".jar"):
                    nested_count += 1
                    if info.compress_type != zipfile.ZIP_STORED:
                        print(f"NESTED_JAR_NOT_STORED: {fname} :: {entry}", file=sys.stderr)
                        issues += 1
                    try:
                        with zipfile.ZipFile(io.BytesIO(zf.read(entry)), "r") as nzf:
                            nbad = nzf.testzip()
                            if nbad is not None:
                                print(f"CORRUPT_NESTED_JAR: {fname} :: {entry} :: {nbad}", file=sys.stderr)
                                issues += 1
                    except zipfile.BadZipFile as exc:
                        print(f"BAD_NESTED_JAR: {fname} :: {entry} -> {exc}", file=sys.stderr)
                        issues += 1
            print(f"Archive OK: {fname} ({nested_count} nested STORED jar(s) verified)")
    return issues


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        jars.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar" and p.name in TARGET_SET:
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Wave 5 (MC 26.4) DistantHorizons MP sync, cascade & regenerate patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    jars = collect_target_jars(args.apply if args.apply else args.check)
    if not jars:
        print("No target .jar files found.", file=sys.stderr)
        return 1

    if args.apply:
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        rc_zip = check_archives(jars)
        if rc_zip != 0:
            return 1
        print(f"Wave 5 DH --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
