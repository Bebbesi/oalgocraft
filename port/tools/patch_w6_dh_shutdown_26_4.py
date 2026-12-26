#!/usr/bin/env python3
"""Wave 6 (MC 26.4 / NeoForge 26.4.0.32-beta) DistantHorizons shutdown & disconnect patcher.

Deterministic, idempotent --apply / --check script covering ONLY:
  mods/DistantHorizons-3.4.1-26.4-fabric-neoforge.jar

Root causes fixed (6 classes, 0 conflicts with existing DH patchers):
  1. com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/LodBufferContainer.class
     Break Render-Loader -> Render-thread AB-BA deadlock on disconnect:
       Tracks in-flight CompletableFuture<LodBufferContainer> instances created by
       tryMakeAndUploadBuffersAsync in a ConcurrentHashMap-backed set (removed in
       whenComplete) and registers a cancel hook on PriorityTaskPicker.oalgo$cancelUploadsHook
       (keeping dedicated servers from ever loading LodBufferContainer). Calling the hook
       cancels pending uploads with CancellationException, which LodBufferContainer already
       treats as a quiet shutdown exception (ExceptionUtil.isShutdownException).
  2. com/seibel/distanthorizons/core/render/QuadTree/LodRenderSection.class
     Leak-free, log-clean cancellation of blocked upload joins:
       Replaces the uninterruptible CompletableFuture.join() inside
       lambda$uploadRenderDataToGpuAsync$1 with oalgo$joinUploadQuietly(), which catches
       CancellationException / shutdown-wrapped CompletionException and returns null so the
       3 PhantomArrayListCheckouts and LodQuadBuilder close cleanly with zero ERROR spam.
  3. com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker.class
     Eliminate 5s-35s Render-thread freeze in shutdownNow():
       Invokes oalgo$invokeCancelUploadsHook() first to unblock Render Loader threads,
       cancels and clears scheduledFutureRef, clears/interrupts non-IO executors immediately
       (calling shutdownNow()), gives the IO executor (ThreadPoolUtil.getFileHandlerExecutor())
       a bounded 350ms shared deadline to flush in-flight SQLite writes cleanly before
       interrupting, gives non-IO executors at most 50ms slices of the remaining budget,
       and restores the interrupt flag instead of throwing RuntimeException.
  4. com/seibel/distanthorizons/core/util/threading/RateLimitedThreadPoolExecutor.class
     Skip post-task throttling sleep during shutdown:
       Guards afterExecute(Runnable, Throwable) with `if (this.isShutdown()) return;`
       so workers do not sleep for elapsed*(1/ratio - 1) after pool shutdown begins.
  5. com/seibel/distanthorizons/core/multiplayer/client/AbstractFullDataNetworkRequestQueue.class
     Eliminate 5s World Remote Generation Queue timeout WARN on disconnect:
       Rewrites lambda$startClosingAsync$0(boolean) to cap draining at 50ms when the
       NetworkSession is already closed (or 200ms otherwise, vs 5000ms upstream), since
       DhClientWorld.close() already closes NetworkSession (completing futures with
       SessionClosedException so cancel() returns false and never releases the semaphore).
       Suppresses false timeout WARN when the session is already closed (debug log instead).
       Leaves handleNetResponse, oalgo$shouldApplyToChildren, and oalgo$sleepBrief intact.
  6. com/seibel/distanthorizons/core/api/internal/ClientApi.class
     - pluginMessageReceived(AbstractNetworkMessage): silently returns when the network
       client handler executor is null, shut down, or terminated, and ignores
       RejectedExecutionException during the TOCTOU shutdown window (eliminates 14x
       "Plugin message executor rejected" WARNs on disconnect).
     - onClientOnlyDisconnected(): calls PriorityTaskPicker.oalgo$invokeCancelUploadsHook()
       before closing, and removes the redundant world.close() call immediately preceding
       SharedApi.setDhWorld(null) (which already closes currentWorld once under lock,
       eliminating duplicate "Closed DhWorld of type [CLIENT_ONLY]." close/logs).

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES), explicit
F_FULL FrameNodes, CheckClassAdapter + BasicVerifier verification, atomic replace, and
testzip() integrity checks.

Usage:
  py port/tools/patch_w6_dh_shutdown_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  py port/tools/patch_w6_dh_shutdown_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_java_tools,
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
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class W6DhShutdownPatcher implements Opcodes {
    private static final String DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar";

    // Target classes
    private static final String LBC = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/LodBufferContainer";
    private static final String LRS = "com/seibel/distanthorizons/core/render/QuadTree/LodRenderSection";
    private static final String PTP = "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker";
    private static final String PTP_EXEC = PTP + "$Executor";
    private static final String RLTPE = "com/seibel/distanthorizons/core/util/threading/RateLimitedThreadPoolExecutor";
    private static final String NET_Q = "com/seibel/distanthorizons/core/multiplayer/client/AbstractFullDataNetworkRequestQueue";
    private static final String NET_TASK = NET_Q + "$NetRequestTask";
    private static final String CLIENT_API = "com/seibel/distanthorizons/core/api/internal/ClientApi";

    // Helper/external types
    private static final String SHARED_API = "com/seibel/distanthorizons/core/api/internal/SharedApi";
    private static final String ABS_WORLD = "com/seibel/distanthorizons/core/world/AbstractDhWorld";
    private static final String POOL_UTIL = "com/seibel/distanthorizons/core/util/threading/ThreadPoolUtil";
    private static final String EXC_UTIL = "com/seibel/distanthorizons/core/util/ExceptionUtil";
    private static final String CNS = "com/seibel/distanthorizons/core/multiplayer/client/ClientNetworkState";
    private static final String NET_SESSION = "com/seibel/distanthorizons/core/network/session/NetworkSession";
    private static final String CLIENT_LVL = "com/seibel/distanthorizons/core/level/DhClientLevel";
    private static final String LEVEL_WRAP = "com/seibel/distanthorizons/core/wrapperInterfaces/world/ILevelWrapper";
    private static final String DH_LOGGER = "com/seibel/distanthorizons/core/logging/DhLogger";
    private static final String NET_MSG = "com/seibel/distanthorizons/core/network/messages/AbstractNetworkMessage";
    private static final String STOPWATCH = "com/google/common/base/Stopwatch";

    private static final String CF = "java/util/concurrent/CompletableFuture";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String SET = "java/util/Set";
    private static final String COLLECTION = "java/util/Collection";
    private static final String ITERATOR = "java/util/Iterator";
    private static final String LIST = "java/util/List";
    private static final String ARRAY_LIST = "java/util/ArrayList";
    private static final String MAP = "java/util/Map";
    private static final String SEMAPHORE = "java/util/concurrent/Semaphore";
    private static final String TIME_UNIT = "java/util/concurrent/TimeUnit";
    private static final String SCHED_FUTURE = "java/util/concurrent/ScheduledFuture";
    private static final String ATOMIC_BOOL = "java/util/concurrent/atomic/AtomicBoolean";
    private static final String ATOMIC_REF = "java/util/concurrent/atomic/AtomicReference";
    private static final String TPE = "java/util/concurrent/ThreadPoolExecutor";
    private static final String CANC_EX = "java/util/concurrent/CancellationException";
    private static final String COMP_EX = "java/util/concurrent/CompletionException";
    private static final String REJ_EX = "java/util/concurrent/RejectedExecutionException";
    private static final String INT_EX = "java/lang/InterruptedException";
    private static final String THREAD = "java/lang/Thread";
    private static final String SYSTEM = "java/lang/System";
    private static final String MATH = "java/lang/Math";
    private static final String RUNNABLE = "java/lang/Runnable";
    private static final String OBJECT = "java/lang/Object";
    private static final String STRING = "java/lang/String";
    private static final String THROWABLE = "java/lang/Throwable";
    private static final String SB = "java/lang/StringBuilder";
    private static final String BI_CONSUMER = "java/util/function/BiConsumer";

    private static final Handle LMF_HANDLE = new Handle(
        H_INVOKESTATIC,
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
            System.err.println("Usage: W6DhShutdownPatcher <apply|check> <jar>...");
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
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                if (isSignatureEntry(en.nextElement().getName())) {
                    hasSignatures = true;
                }
            }
            issues += checkOrPatch(zf, jarName, LBC + ".class", W6DhShutdownPatcher::patchLodBufferContainer, apply, replacements);
            issues += checkOrPatch(zf, jarName, LRS + ".class", W6DhShutdownPatcher::patchLodRenderSection, apply, replacements);
            issues += checkOrPatch(zf, jarName, PTP + ".class", W6DhShutdownPatcher::patchPriorityTaskPicker, apply, replacements);
            issues += checkOrPatch(zf, jarName, RLTPE + ".class", W6DhShutdownPatcher::patchRateLimitedPool, apply, replacements);
            issues += checkOrPatch(zf, jarName, NET_Q + ".class", W6DhShutdownPatcher::patchNetworkRequestQueue, apply, replacements);
            issues += checkOrPatch(zf, jarName, CLIENT_API + ".class", W6DhShutdownPatcher::patchClientApi, apply, replacements);
        }

        if (issues > 0) {
            return issues;
        }
        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return 0;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".w6dhshut.tmp");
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

    private static int checkOrPatch(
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
            ex.printStackTrace(System.err);
            return 1;
        }
    }

    // -------------------------------------------------------------------------
    // Fix 1: LodBufferContainer — track pending upload futures & register hook
    // -------------------------------------------------------------------------
    private static byte[] patchLodBufferContainer(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (findField(cn, "oalgo$pendingUploads") != null) {
            return null;
        }

        cn.fields.add(new FieldNode(
            ACC_PRIVATE | ACC_STATIC | ACC_FINAL,
            "oalgo$pendingUploads",
            "L" + SET + ";",
            null,
            null
        ));

        // Add <clinit> initialization + hook registration on PriorityTaskPicker
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        AbstractInsnNode lastRet = findLastReturn(clinit);
        InsnList init = new InsnList();
        init.add(new MethodInsnNode(INVOKESTATIC, CHM, "newKeySet", "()L" + CHM + "$KeySetView;", false));
        init.add(new FieldInsnNode(PUTSTATIC, LBC, "oalgo$pendingUploads", "L" + SET + ";"));
        init.add(new InvokeDynamicInsnNode(
            "run",
            "()L" + RUNNABLE + ";",
            LMF_HANDLE,
            Type.getType("()V"),
            new Handle(H_INVOKESTATIC, LBC, "oalgo$cancelPendingUploads", "()V", false),
            Type.getType("()V")
        ));
        init.add(new FieldInsnNode(PUTSTATIC, PTP, "oalgo$cancelUploadsHook", "L" + RUNNABLE + ";"));
        clinit.instructions.insertBefore(lastRet, init);

        // Hook return in tryMakeAndUploadBuffersAsync(...)
        MethodNode tryMake = requireMethod(
            cn,
            "tryMakeAndUploadBuffersAsync",
            "(JLcom/seibel/distanthorizons/core/wrapperInterfaces/world/IClientLevelWrapper;"
                + "Ljava/util/ArrayList;Ljava/util/ArrayList;Ljava/util/ArrayList;"
                + "Lcom/seibel/distanthorizons/api/enums/rendering/EDhApiTerrainVertexFormat;)"
                + "Ljava/util/concurrent/CompletableFuture;"
        );
        AbstractInsnNode ret = findLastOpcode(tryMake, ARETURN);
        if (ret == null) {
            throw new IllegalStateException("Missing ARETURN in tryMakeAndUploadBuffersAsync");
        }
        tryMake.instructions.insertBefore(
            ret,
            new MethodInsnNode(INVOKESTATIC, LBC, "oalgo$trackPendingUpload", "(L" + CF + ";)L" + CF + ";", false)
        );

        // Helper: private static CompletableFuture oalgo$trackPendingUpload(CompletableFuture f)
        MethodNode track = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$trackPendingUpload",
            "(L" + CF + ";)L" + CF + ";",
            null,
            null
        );
        {
            LabelNode lRet = new LabelNode();
            InsnList il = track.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new FieldInsnNode(GETSTATIC, LBC, "oalgo$pendingUploads", "L" + SET + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(L" + OBJECT + ";)Z", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InvokeDynamicInsnNode(
                "accept",
                "(L" + CF + ";)L" + BI_CONSUMER + ";",
                LMF_HANDLE,
                Type.getType("(Ljava/lang/Object;Ljava/lang/Object;)V"),
                new Handle(H_INVOKESTATIC, LBC, "oalgo$untrackUpload", "(L" + CF + ";L" + OBJECT + ";L" + THROWABLE + ";)V", false),
                Type.getType("(Ljava/lang/Object;Ljava/lang/Throwable;)V")
            ));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CF, "whenComplete", "(L" + BI_CONSUMER + ";)L" + CF + ";", false));
            il.add(new InsnNode(POP));
            il.add(lRet);
            il.add(new FrameNode(F_FULL, 1, new Object[] { CF }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(track);

        // Helper: private static void oalgo$untrackUpload(CompletableFuture f, Object r, Throwable t)
        MethodNode untrack = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$untrackUpload",
            "(L" + CF + ";L" + OBJECT + ";L" + THROWABLE + ";)V",
            null,
            null
        );
        {
            InsnList il = untrack.instructions;
            il.add(new FieldInsnNode(GETSTATIC, LBC, "oalgo$pendingUploads", "L" + SET + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "remove", "(L" + OBJECT + ";)Z", true));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(untrack);

        // Helper: public static void oalgo$cancelPendingUploads()
        MethodNode cancel = new MethodNode(
            ACC_PUBLIC | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$cancelPendingUploads",
            "()V",
            null,
            null
        );
        {
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            InsnList il = cancel.instructions;
            il.add(new FieldInsnNode(GETSTATIC, LBC, "oalgo$pendingUploads", "L" + SET + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 1, new Object[] { ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new FieldInsnNode(GETSTATIC, LBC, "oalgo$pendingUploads", "L" + SET + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "remove", "(L" + OBJECT + ";)Z", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lNext));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new org.objectweb.asm.tree.TypeInsnNode(CHECKCAST, CF));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CF, "cancel", "(Z)Z", false));
            il.add(new InsnNode(POP));
            il.add(lNext);
            il.add(new FrameNode(F_FULL, 1, new Object[] { ITERATOR }, 0, new Object[0]));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(F_FULL, 1, new Object[] { ITERATOR }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(cancel);

        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // Fix 2: LodRenderSection — quiet join() so checkouts & LodQuadBuilder close
    // -------------------------------------------------------------------------
    private static byte[] patchLodRenderSection(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (findMethod(cn, "oalgo$joinUploadQuietly", "(L" + CF + ";)L" + OBJECT + ";") != null) {
            return null;
        }
        MethodNode mn = requireMethod(cn, "lambda$uploadRenderDataToGpuAsync$1", "(L" + CF + ";)V");
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEVIRTUAL, CF, "join", "()L" + OBJECT + ";")) {
                MethodInsnNode mi = (MethodInsnNode) n;
                mi.setOpcode(INVOKESTATIC);
                mi.owner = LRS;
                mi.name = "oalgo$joinUploadQuietly";
                mi.desc = "(L" + CF + ";)L" + OBJECT + ";";
                mi.itf = false;
                replaced++;
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 CompletableFuture.join() in lambda$uploadRenderDataToGpuAsync$1, found " + replaced);
        }

        // Helper: returns null on CancellationException or CompletionException wrapping shutdown error.
        MethodNode helper = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$joinUploadQuietly",
            "(L" + CF + ";)L" + OBJECT + ";",
            null,
            null
        );
        {
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatchCanc = new LabelNode();
            LabelNode lCatchComp = new LabelNode();
            LabelNode lRethrow = new LabelNode();
            InsnList il = helper.instructions;
            il.add(lTryStart);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CF, "join", "()L" + OBJECT + ";", false));
            il.add(lTryEnd);
            il.add(new InsnNode(ARETURN));

            il.add(lCatchCanc);
            il.add(new FrameNode(F_FULL, 1, new Object[] { CF }, 1, new Object[] { CANC_EX }));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lCatchComp);
            il.add(new FrameNode(F_FULL, 1, new Object[] { CF }, 1, new Object[] { COMP_EX }));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, EXC_UTIL, "isShutdownException", "(L" + THROWABLE + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRethrow));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lRethrow);
            il.add(new FrameNode(F_FULL, 2, new Object[] { CF, COMP_EX }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ATHROW));

            helper.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchCanc, CANC_EX));
            helper.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchComp, COMP_EX));
        }
        cn.methods.add(helper);
        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // Fix 3: PriorityTaskPicker — bounded non-deadlocking shutdownNow() + hook
    // -------------------------------------------------------------------------
    private static byte[] patchPriorityTaskPicker(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (findField(cn, "oalgo$cancelUploadsHook") != null) {
            return null;
        }

        cn.fields.add(new FieldNode(
            ACC_PUBLIC | ACC_STATIC | ACC_VOLATILE,
            "oalgo$cancelUploadsHook",
            "L" + RUNNABLE + ";",
            null,
            null
        ));

        MethodNode invokeHook = new MethodNode(
            ACC_PUBLIC | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$invokeCancelUploadsHook",
            "()V",
            null,
            null
        );
        {
            LabelNode lDone = new LabelNode();
            InsnList il = invokeHook.instructions;
            il.add(new FieldInsnNode(GETSTATIC, PTP, "oalgo$cancelUploadsHook", "L" + RUNNABLE + ";"));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, RUNNABLE, "run", "()V", true));
            il.add(lDone);
            il.add(new FrameNode(F_FULL, 1, new Object[] { RUNNABLE }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(invokeHook);

        MethodNode sn = requireMethod(cn, "shutdownNow", "()V");
        sn.instructions.clear();
        sn.tryCatchBlocks.clear();
        sn.localVariables = null;

        // Locals:
        //  0: this (PTP)
        //  1: sf (ScheduledFuture) / later i (int)
        //  2: ioExec (PTP$Executor)
        //  3: n (int)
        //  4: i (int)
        //  5: e (PTP$Executor)
        //  6..7: deadlineNanos (long)
        //  8: interrupted (int/boolean)
        //  9..10: remNanos (long)
        //  11..12: waitNanos (long)
        //  13: ie / Throwable
        LabelNode lNoSf = new LabelNode();
        LabelNode lInitLoop = new LabelNode();
        LabelNode lInitNext = new LabelNode();
        LabelNode lInitDone = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lAwaitLoop = new LabelNode();
        LabelNode lAwaitCheck = new LabelNode();
        LabelNode lWaitNonIo = new LabelNode();
        LabelNode lWaitGo = new LabelNode();
        LabelNode lWaitTryEnd = new LabelNode();
        LabelNode lWaitCatch = new LabelNode();
        LabelNode lCheckTerm = new LabelNode();
        LabelNode lAwaitNext = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lFinallyCatch = new LabelNode();
        LabelNode lAfterFinally = new LabelNode();
        LabelNode lNormalRet = new LabelNode();

        InsnList il = sn.instructions;
        // LOGGER.info("Shutting down PriorityTaskPicker thread pool...", new Object[0]);
        il.add(new FieldInsnNode(GETSTATIC, PTP, "LOGGER", "L" + DH_LOGGER + ";"));
        il.add(new LdcInsnNode("Shutting down PriorityTaskPicker thread pool..."));
        il.add(new InsnNode(ICONST_0));
        il.add(new org.objectweb.asm.tree.TypeInsnNode(ANEWARRAY, OBJECT));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_LOGGER, "info", "(L" + STRING + ";[L" + OBJECT + ";)V", false));

        // Break Render-Loader -> Render-thread AB-BA deadlock immediately
        il.add(new MethodInsnNode(INVOKESTATIC, PTP, "oalgo$invokeCancelUploadsHook", "()V", false));

        // this.isShutDownRef.set(true);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, PTP, "isShutDownRef", "L" + ATOMIC_BOOL + ";"));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_BOOL, "set", "(Z)V", false));

        // ScheduledFuture<?> sf = (ScheduledFuture<?>) this.scheduledFutureRef.getAndSet(null);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, PTP, "scheduledFutureRef", "L" + ATOMIC_REF + ";"));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_REF, "getAndSet", "(L" + OBJECT + ";)L" + OBJECT + ";", false));
        il.add(new org.objectweb.asm.tree.TypeInsnNode(CHECKCAST, SCHED_FUTURE));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lNoSf));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SCHED_FUTURE, "cancel", "(Z)Z", true));
        il.add(new InsnNode(POP));

        il.add(lNoSf);
        il.add(new FrameNode(F_FULL, 2, new Object[] { PTP, SCHED_FUTURE }, 0, new Object[0]));
        // PTP$Executor ioExec = ThreadPoolUtil.getFileHandlerExecutor();
        il.add(new MethodInsnNode(INVOKESTATIC, POOL_UTIL, "getFileHandlerExecutor", "()L" + PTP_EXEC + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));
        // int n = this.executors.size();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, PTP, "executors", "L" + ARRAY_LIST + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 3));
        // First pass: shutdown all; clearQueue + shutdownNow immediately for non-IO executors
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(lInitLoop);
        il.add(new FrameNode(F_FULL, 5, new Object[] { PTP, SCHED_FUTURE, PTP_EXEC, INTEGER, INTEGER }, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IF_ICMPGE, lInitDone));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, PTP, "executors", "L" + ARRAY_LIST + ";"));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "get", "(I)L" + OBJECT + ";", false));
        il.add(new org.objectweb.asm.tree.TypeInsnNode(CHECKCAST, PTP_EXEC));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, lInitNext));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, PTP_EXEC, "shutdown", "()V", false));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IF_ACMPEQ, lInitNext));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, PTP_EXEC, "clearQueue", "()V", false));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, PTP_EXEC, "shutdownNow", "()L" + LIST + ";", false));
        il.add(new InsnNode(POP));

        il.add(lInitNext);
        il.add(new FrameNode(F_FULL, 5, new Object[] { PTP, SCHED_FUTURE, PTP_EXEC, INTEGER, INTEGER }, 0, new Object[0]));
        il.add(new org.objectweb.asm.tree.IincInsnNode(4, 1));
        il.add(new JumpInsnNode(GOTO, lInitLoop));

        // Second pass: single shared 350ms deadline (<=50ms slice per non-IO, remainder for IO flush)
        il.add(lInitDone);
        il.add(new FrameNode(F_FULL, 4, new Object[] { PTP, SCHED_FUTURE, PTP_EXEC, INTEGER }, 0, new Object[0]));
        il.add(new MethodInsnNode(INVOKESTATIC, SYSTEM, "nanoTime", "()J", false));
        il.add(new LdcInsnNode(350_000_000L));
        il.add(new InsnNode(LADD));
        il.add(new VarInsnNode(LSTORE, 6));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 8));

        Object[] awaitBase = new Object[] { PTP, SCHED_FUTURE, PTP_EXEC, INTEGER, INTEGER, PTP_EXEC, LONG, INTEGER };
        Object[] awaitTop = new Object[] { PTP, SCHED_FUTURE, PTP_EXEC, INTEGER, INTEGER, TOP, LONG, INTEGER };

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(lTryStart);
        il.add(lAwaitLoop);
        il.add(new FrameNode(F_FULL, 8, awaitTop, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IF_ICMPGE, lTryEnd));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, PTP, "executors", "L" + ARRAY_LIST + ";"));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "get", "(I)L" + OBJECT + ";", false));
        il.add(new org.objectweb.asm.tree.TypeInsnNode(CHECKCAST, PTP_EXEC));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, lAwaitNext));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, PTP_EXEC, "isTerminated", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lAwaitNext));

        // long remNanos = deadlineNanos - System.nanoTime();
        il.add(lAwaitCheck);
        il.add(new VarInsnNode(LLOAD, 6));
        il.add(new MethodInsnNode(INVOKESTATIC, SYSTEM, "nanoTime", "()J", false));
        il.add(new InsnNode(LSUB));
        il.add(new VarInsnNode(LSTORE, 9));
        il.add(new VarInsnNode(LLOAD, 9));
        il.add(new InsnNode(LCONST_0));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFLE, lCheckTerm));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IF_ACMPNE, lWaitNonIo));
        il.add(new VarInsnNode(LLOAD, 9));
        il.add(new JumpInsnNode(GOTO, lWaitGo));

        il.add(lWaitNonIo);
        il.add(new FrameNode(F_FULL, 9, new Object[] { PTP, SCHED_FUTURE, PTP_EXEC, INTEGER, INTEGER, PTP_EXEC, LONG, INTEGER, LONG }, 0, new Object[0]));
        il.add(new VarInsnNode(LLOAD, 9));
        il.add(new LdcInsnNode(50_000_000L));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "min", "(JJ)J", false));

        il.add(lWaitGo);
        il.add(new FrameNode(F_FULL, 9, new Object[] { PTP, SCHED_FUTURE, PTP_EXEC, INTEGER, INTEGER, PTP_EXEC, LONG, INTEGER, LONG }, 1, new Object[] { LONG }));
        il.add(new VarInsnNode(LSTORE, 11));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(LLOAD, 11));
        il.add(new FieldInsnNode(GETSTATIC, TIME_UNIT, "NANOSECONDS", "L" + TIME_UNIT + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, PTP_EXEC, "awaitTermination", "(JL" + TIME_UNIT + ";)Z", false));
        il.add(new InsnNode(POP));
        il.add(lWaitTryEnd);
        il.add(new JumpInsnNode(GOTO, lCheckTerm));

        il.add(lWaitCatch);
        il.add(new FrameNode(F_FULL, 8, awaitBase, 1, new Object[] { INT_EX }));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 8));

        il.add(lCheckTerm);
        il.add(new FrameNode(F_FULL, 8, awaitBase, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, PTP_EXEC, "isTerminated", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lAwaitNext));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, PTP_EXEC, "shutdownNow", "()L" + LIST + ";", false));
        il.add(new InsnNode(POP));

        il.add(lAwaitNext);
        il.add(new FrameNode(F_FULL, 8, awaitTop, 0, new Object[0]));
        il.add(new org.objectweb.asm.tree.IincInsnNode(4, 1));
        il.add(new JumpInsnNode(GOTO, lAwaitLoop));

        il.add(lTryEnd);
        il.add(new FrameNode(F_FULL, 8, awaitTop, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new JumpInsnNode(IFEQ, lNormalRet));
        il.add(new MethodInsnNode(INVOKESTATIC, THREAD, "currentThread", "()L" + THREAD + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD, "interrupt", "()V", false));
        il.add(lNormalRet);
        il.add(new FrameNode(F_FULL, 8, awaitTop, 0, new Object[0]));
        il.add(new InsnNode(RETURN));

        il.add(lFinallyCatch);
        il.add(new FrameNode(F_FULL, 8, awaitTop, 1, new Object[] { THROWABLE }));
        il.add(new VarInsnNode(ASTORE, 13));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new JumpInsnNode(IFEQ, lAfterFinally));
        il.add(new MethodInsnNode(INVOKESTATIC, THREAD, "currentThread", "()L" + THREAD + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD, "interrupt", "()V", false));
        il.add(lAfterFinally);
        il.add(new FrameNode(F_FULL, 13, new Object[] { PTP, SCHED_FUTURE, PTP_EXEC, INTEGER, INTEGER, TOP, LONG, INTEGER, TOP, TOP, TOP, TOP, THROWABLE }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new InsnNode(ATHROW));

        sn.tryCatchBlocks.add(new TryCatchBlockNode(lAwaitCheck, lWaitTryEnd, lWaitCatch, INT_EX));
        sn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lFinallyCatch, null));

        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // Fix 4: RateLimitedThreadPoolExecutor — no sleep after shutdown
    // -------------------------------------------------------------------------
    private static byte[] patchRateLimitedPool(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (findMethod(cn, "oalgo$afterExecuteImpl", "(L" + RUNNABLE + ";L" + THROWABLE + ";)V") != null) {
            return null;
        }
        // StackMapFrame-safe pattern: rename original untouched, add thin guarded wrapper.
        MethodNode orig = requireMethod(cn, "afterExecute", "(L" + RUNNABLE + ";L" + THROWABLE + ";)V");
        orig.name = "oalgo$afterExecuteImpl";
        orig.access = ACC_PRIVATE | ACC_SYNTHETIC;

        MethodNode wrapper = new MethodNode(
            ACC_PROTECTED,
            "afterExecute",
            "(L" + RUNNABLE + ";L" + THROWABLE + ";)V",
            null,
            null
        );
        LabelNode lImpl = new LabelNode();
        InsnList il = wrapper.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RLTPE, "isShutdown", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lImpl));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, TPE, "afterExecute", "(L" + RUNNABLE + ";L" + THROWABLE + ";)V", false));
        il.add(new InsnNode(RETURN));
        il.add(lImpl);
        il.add(new FrameNode(F_FULL, 3, new Object[] { RLTPE, RUNNABLE, THROWABLE }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, RLTPE, "oalgo$afterExecuteImpl", "(L" + RUNNABLE + ";L" + THROWABLE + ";)V", false));
        il.add(new InsnNode(RETURN));
        cn.methods.add(wrapper);
        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // Fix 5: AbstractFullDataNetworkRequestQueue — fast closed-session drain
    // -------------------------------------------------------------------------
    private static byte[] patchNetworkRequestQueue(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        MethodNode mn = requireMethod(cn, "lambda$startClosingAsync$0", "(Z)V");
        if (hasMethodCall(mn, NET_SESSION, "isClosed", "()Z")) {
            return null;
        }
        // Sanity check helper methods exist (preserves W5 patcher invariants!)
        requireMethod(cn, "oalgo$sleepBrief", "()V");
        requireMethod(cn, "oalgo$shouldApplyToChildren", "(L" + NET_Q + ";J)Z");

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        // Locals:
        //  0: this (NET_Q)
        //  1: interrupt (Z)
        //  2: sw (Stopwatch)
        //  3: sessionClosed (Z)
        //  4..5: timeoutMs (J)
        //  6: it (Iterator)
        //  7: task (NetRequestTask)
        LabelNode lSessOpen = new LabelNode();
        LabelNode lSetTimeout = new LabelNode();
        LabelNode lTimeoutOpen = new LabelNode();
        LabelNode lOuter = new LabelNode();
        LabelNode lTaskLoop = new LabelNode();
        LabelNode lTaskNext = new LabelNode();
        LabelNode lCheckDone = new LabelNode();
        LabelNode lBreak = new LabelNode();
        LabelNode lCheckWarn = new LabelNode();
        LabelNode lRecheckDone = new LabelNode();
        LabelNode lLogDebug = new LabelNode();
        LabelNode lDone = new LabelNode();

        InsnList il = mn.instructions;
        il.add(new MethodInsnNode(INVOKESTATIC, STOPWATCH, "createStarted", "()L" + STOPWATCH + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));

        // boolean sessionClosed = networkState != null && networkState.getSession() != null && networkState.getSession().isClosed();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, NET_Q, "networkState", "L" + CNS + ";"));
        il.add(new JumpInsnNode(IFNULL, lSessOpen));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, NET_Q, "networkState", "L" + CNS + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CNS, "getSession", "()L" + NET_SESSION + ";", false));
        il.add(new JumpInsnNode(IFNULL, lSessOpen));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, NET_Q, "networkState", "L" + CNS + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CNS, "getSession", "()L" + NET_SESSION + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, NET_SESSION, "isClosed", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lSessOpen));
        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(GOTO, lSetTimeout));

        il.add(lSessOpen);
        il.add(new FrameNode(F_FULL, 3, new Object[] { NET_Q, INTEGER, STOPWATCH }, 0, new Object[0]));
        il.add(new InsnNode(ICONST_0));

        il.add(lSetTimeout);
        il.add(new FrameNode(F_FULL, 3, new Object[] { NET_Q, INTEGER, STOPWATCH }, 1, new Object[] { INTEGER }));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IFEQ, lTimeoutOpen));
        il.add(new LdcInsnNode(50L));
        il.add(new VarInsnNode(LSTORE, 4));
        il.add(new JumpInsnNode(GOTO, lOuter));

        il.add(lTimeoutOpen);
        il.add(new FrameNode(F_FULL, 4, new Object[] { NET_Q, INTEGER, STOPWATCH, INTEGER }, 0, new Object[0]));
        il.add(new LdcInsnNode(200L));
        il.add(new VarInsnNode(LSTORE, 4));

        il.add(lOuter);
        il.add(new FrameNode(F_FULL, 5, new Object[] { NET_Q, INTEGER, STOPWATCH, INTEGER, LONG }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, NET_Q, "waitingTasksBySectionPos", "L" + CHM + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "values", "()L" + COLLECTION + ";", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "iterator", "()L" + ITERATOR + ";", true));
        il.add(new VarInsnNode(ASTORE, 6));

        il.add(lTaskLoop);
        il.add(new FrameNode(F_FULL, 6, new Object[] { NET_Q, INTEGER, STOPWATCH, INTEGER, LONG, ITERATOR }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lCheckDone));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
        il.add(new org.objectweb.asm.tree.TypeInsnNode(CHECKCAST, NET_TASK));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new FieldInsnNode(GETFIELD, NET_TASK, "future", "L" + CF + ";"));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CF, "cancel", "(Z)Z", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new FieldInsnNode(GETFIELD, NET_TASK, "networkDataSourceFuture", "L" + CF + ";"));
        il.add(new JumpInsnNode(IFNULL, lTaskNext));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new FieldInsnNode(GETFIELD, NET_TASK, "networkDataSourceFuture", "L" + CF + ";"));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CF, "cancel", "(Z)Z", false));
        il.add(new JumpInsnNode(IFEQ, lTaskNext));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, NET_Q, "pendingTasksSemaphore", "L" + SEMAPHORE + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SEMAPHORE, "release", "()V", false));

        il.add(lTaskNext);
        il.add(new FrameNode(F_FULL, 6, new Object[] { NET_Q, INTEGER, STOPWATCH, INTEGER, LONG, ITERATOR }, 0, new Object[0]));
        il.add(new JumpInsnNode(GOTO, lTaskLoop));

        il.add(lCheckDone);
        il.add(new FrameNode(F_FULL, 5, new Object[] { NET_Q, INTEGER, STOPWATCH, INTEGER, LONG }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, NET_Q, "pendingTasksSemaphore", "L" + SEMAPHORE + ";"));
        il.add(new org.objectweb.asm.tree.IntInsnNode(SIPUSH, 32767));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SEMAPHORE, "tryAcquire", "(I)Z", false));
        il.add(new JumpInsnNode(IFNE, lBreak));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(GETSTATIC, TIME_UNIT, "MILLISECONDS", "L" + TIME_UNIT + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, STOPWATCH, "elapsed", "(L" + TIME_UNIT + ";)J", false));
        il.add(new VarInsnNode(LLOAD, 4));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFGE, lCheckWarn));
        il.add(new MethodInsnNode(INVOKESTATIC, NET_Q, "oalgo$sleepBrief", "()V", false));
        il.add(new JumpInsnNode(GOTO, lOuter));

        il.add(lBreak);
        il.add(new FrameNode(F_FULL, 5, new Object[] { NET_Q, INTEGER, STOPWATCH, INTEGER, LONG }, 0, new Object[0]));
        il.add(new InsnNode(RETURN));

        il.add(lCheckWarn);
        il.add(new FrameNode(F_FULL, 5, new Object[] { NET_Q, INTEGER, STOPWATCH, INTEGER, LONG }, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IFNE, lLogDebug));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, NET_Q, "networkState", "L" + CNS + ";"));
        il.add(new JumpInsnNode(IFNULL, lRecheckDone));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, NET_Q, "networkState", "L" + CNS + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CNS, "getSession", "()L" + NET_SESSION + ";", false));
        il.add(new JumpInsnNode(IFNULL, lRecheckDone));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, NET_Q, "networkState", "L" + CNS + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CNS, "getSession", "()L" + NET_SESSION + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, NET_SESSION, "isClosed", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lLogDebug));

        il.add(lRecheckDone);
        il.add(new FrameNode(F_FULL, 5, new Object[] { NET_Q, INTEGER, STOPWATCH, INTEGER, LONG }, 0, new Object[0]));
        il.add(new FieldInsnNode(GETSTATIC, NET_Q, "LOGGER", "L" + DH_LOGGER + ";"));
        il.add(new org.objectweb.asm.tree.TypeInsnNode(NEW, SB));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
        il.add(new LdcInsnNode("The request queue ["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, NET_Q, "getQueueName", "()L" + STRING + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new LdcInsnNode("] for level ["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, NET_Q, "level", "L" + CLIENT_LVL + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CLIENT_LVL, "getLevelWrapper", "()L" + LEVEL_WRAP + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + OBJECT + ";)L" + SB + ";", false));
        il.add(new LdcInsnNode("] did not shutdown in ["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(GETSTATIC, TIME_UNIT, "MILLISECONDS", "L" + TIME_UNIT + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, STOPWATCH, "elapsed", "(L" + TIME_UNIT + ";)J", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(J)L" + SB + ";", false));
        il.add(new LdcInsnNode("] ms. Some unfinished tasks might be left hanging."));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()L" + STRING + ";", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new org.objectweb.asm.tree.TypeInsnNode(ANEWARRAY, OBJECT));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_LOGGER, "warn", "(L" + STRING + ";[L" + OBJECT + ";)V", false));
        il.add(new JumpInsnNode(GOTO, lDone));

        il.add(lLogDebug);
        il.add(new FrameNode(F_FULL, 5, new Object[] { NET_Q, INTEGER, STOPWATCH, INTEGER, LONG }, 0, new Object[0]));
        il.add(new FieldInsnNode(GETSTATIC, NET_Q, "LOGGER", "L" + DH_LOGGER + ";"));
        il.add(new org.objectweb.asm.tree.TypeInsnNode(NEW, SB));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
        il.add(new LdcInsnNode("The request queue ["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, NET_Q, "getQueueName", "()L" + STRING + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new LdcInsnNode("] closed after session shutdown in ["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(GETSTATIC, TIME_UNIT, "MILLISECONDS", "L" + TIME_UNIT + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, STOPWATCH, "elapsed", "(L" + TIME_UNIT + ";)J", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(J)L" + SB + ";", false));
        il.add(new LdcInsnNode("] ms."));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(L" + STRING + ";)L" + SB + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()L" + STRING + ";", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new org.objectweb.asm.tree.TypeInsnNode(ANEWARRAY, OBJECT));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_LOGGER, "debug", "(L" + STRING + ";[L" + OBJECT + ";)V", false));

        il.add(lDone);
        il.add(new FrameNode(F_FULL, 5, new Object[] { NET_Q, INTEGER, STOPWATCH, INTEGER, LONG }, 0, new Object[0]));
        il.add(new InsnNode(RETURN));

        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // Fix 6: ClientApi — pluginMessageReceived guard + single close + cancel hook
    // -------------------------------------------------------------------------
    private static byte[] patchClientApi(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        MethodNode pmr = requireMethod(cn, "pluginMessageReceived", "(L" + NET_MSG + ";)V");
        MethodNode disc = requireMethod(cn, "onClientOnlyDisconnected", "()V");

        boolean pmrDone = hasMethodCall(pmr, TPE, "isShutdown", "()Z");
        boolean discDone = hasMethodCall(disc, PTP, "oalgo$invokeCancelUploadsHook", "()V");
        if (pmrDone && discDone) {
            return null;
        }

        if (!pmrDone) {
            // Preserve the exact invokedynamic handle from the original method!
            InvokeDynamicInsnNode origIndy = null;
            for (AbstractInsnNode n = pmr.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof InvokeDynamicInsnNode indy) {
                    origIndy = indy;
                    break;
                }
            }
            if (origIndy == null) {
                throw new IllegalStateException("Missing invokedynamic in ClientApi.pluginMessageReceived");
            }

            pmr.instructions.clear();
            pmr.tryCatchBlocks.clear();
            pmr.localVariables = null;

            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lDone = new LabelNode();

            InsnList il = pmr.instructions;
            il.add(new MethodInsnNode(INVOKESTATIC, POOL_UTIL, "networkClientHandlerExecutor", "()L" + TPE + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TPE, "isShutdown", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TPE, "isTerminated", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lDone));

            il.add(lTryStart);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(origIndy);
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TPE, "execute", "(L" + RUNNABLE + ";)V", false));
            il.add(lTryEnd);
            il.add(new JumpInsnNode(GOTO, lDone));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 3, new Object[] { CLIENT_API, NET_MSG, TPE }, 1, new Object[] { REJ_EX }));
            il.add(new InsnNode(POP));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 3, new Object[] { CLIENT_API, NET_MSG, TPE }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));

            pmr.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, REJ_EX));
        }

        if (!discDone) {
            disc.instructions.clear();
            disc.tryCatchBlocks.clear();
            disc.localVariables = null;

            LabelNode lAfterWorld = new LabelNode();
            InsnList il = disc.instructions;
            il.add(new MethodInsnNode(INVOKESTATIC, SHARED_API, "getAbstractDhWorld", "()L" + ABS_WORLD + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lAfterWorld));
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_API, "LOGGER", "L" + DH_LOGGER + ";"));
            il.add(new LdcInsnNode("Client on ClientOnly mode disconnecting."));
            il.add(new InsnNode(ICONST_0));
            il.add(new org.objectweb.asm.tree.TypeInsnNode(ANEWARRAY, OBJECT));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_LOGGER, "info", "(L" + STRING + ";[L" + OBJECT + ";)V", false));
            // Break Render-Loader -> Render-thread deadlock BEFORE SharedApi.setDhWorld(null) closes world
            il.add(new MethodInsnNode(INVOKESTATIC, PTP, "oalgo$invokeCancelUploadsHook", "()V", false));
            // SharedApi.setDhWorld(null) closes currentWorld exactly once under worldLockObject
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKESTATIC, SHARED_API, "setDhWorld", "(L" + ABS_WORLD + ";)V", false));

            il.add(lAfterWorld);
            il.add(new FrameNode(F_FULL, 2, new Object[] { CLIENT_API, ABS_WORLD }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLIENT_API, "waitingChunkByClientLevelAndPos", "L" + MAP + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "clear", "()V", true));
            il.add(new InsnNode(RETURN));
        }

        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // Helpers & Verification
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

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) {
                return f;
            }
        }
        return null;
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

    private static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == op
            && owner.equals(mi.owner)
            && name.equals(mi.name)
            && desc.equals(mi.desc);
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name) && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode findLastReturn(MethodNode mn) {
        return findLastOpcode(mn, RETURN);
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
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), 0);
        for (MethodNode mn : cn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed in " + label + " :: " + mn.name + mn.desc + ": " + ex.getMessage(), ex);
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Wave 6 DistantHorizons shutdown & disconnect patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches in-place.")
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched.")
    parser.add_argument("--asm-dir", help="Optional directory containing OW2 ASM 9.x jars.")
    parser.add_argument("targets", nargs="+", help="Mods directory or JAR path(s).")
    args = parser.parse_args()

    jars = collect_target_jars(args.targets)
    if not jars:
        print(f"ERROR: no {DH_JAR} found in targets: {args.targets}", file=sys.stderr)
        return 2

    asm_jars = find_asm_jars(args.asm_dir)
    javac, java = find_java_tools()
    cp = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="w6_dh_shut_") as td:
        src = Path(td) / "W6DhShutdownPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2

        run_mode = "apply" if args.apply else "check"
        res = subprocess.run(
            [java, "-cp", str(td) + os.pathsep + cp, "W6DhShutdownPatcher", run_mode, *(str(j) for j in jars)],
            capture_output=True,
            text=True,
        )
        if res.stdout:
            sys.stdout.write(res.stdout)
        if res.stderr:
            sys.stderr.write(res.stderr)
        if res.returncode != 0:
            return res.returncode

    if args.apply:
        for jar in jars:
            verify_zip_integrity(jar)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
