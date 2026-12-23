#!/usr/bin/env python3
"""
v23 Wave 4 Performance Optimization patcher for Create-Suite-26.4.jar (MC 26.4).

Eliminates two concrete hotspots — one on the Client Render thread and one on the Server thread:

1. Client FPS & GC (`CreateSubmitNodeBufferSource` + `CreateSubmitNodeBufferSource$RecordingVertexConsumer`):
   - Measured in live client Spark 30s profile (`VA0M3B7RRm`):
     `RecordingVertexConsumer.ensureCapacity` consumed **632 ms (4.1% of active Render thread)**
     reallocating and `Arrays.copyOf`-ing 8 primitive arrays (`xyz`, `rgba`, `uv`, `uv1`, `uv2`,
     `normal`, `lineWidth`, `flags`) starting from `capacity = 64` on every Create BlockEntity
     every frame, then discarding the buffers as garbage after `replay()`.
   - Fix:
     * Widen `RecordingVertexConsumer.<init>()`, `vertexCount`, and `capacity` to package-private
       and raise initial `capacity` from `64` to `256`.
     * Add a bounded thread-safe FIFO buffer pool (`OALGO_POOL`, max 512 buffers, max capacity
       16,384 vertices) on `CreateSubmitNodeBufferSource` (`oalgo$acquire` / `oalgo$release`).
     * `lambda$getBuffer$0` acquires from `OALGO_POOL` (resetting `vertexCount = 0` on acquire);
       `lambda$flush$0` replays and returns the buffer to `OALGO_POOL` in `try/finally`
       (FIFO reuse without zeroing on release so same-frame double-replay stays safe).

2. Server CPU (`de.mrjulsen.ctt.CreateThreadedTrains.preTick`):
   - Measured in live 18-zone Tech Lab 60s JFR profile (`profile_20261223_215214`):
     `CreateThreadedTrains.preTick` was the #2 remaining Server-thread hotspot (**14 CPU samples**)
     allocating a `Runnable` + `FutureTask`, locking `LinkedBlockingQueue`, waking `Train Worker`,
     and blocking on `future.get()` in `postTick` 20 times/sec even with 0 trains and 0 tracks.
   - Fix: When `Create.RAILWAYS` has empty `trains`, `trackNetworks`, and `signalEdgeGroups`
     and `server.overworld().getGameTime() % 100L != 0L`, set `future = null` and return
     immediately (skipping 99% of idle worker-thread handoffs while preserving the 100-tick
     `GlobalTrainDisplayData.updateTick` cadence).

Preserves all prior Create-Suite-26.4.jar patches (#402 RecipeTrie, #405 LINES setLineWidth, #411 CapCache).
Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit F_FULL FrameNodes only
(never COMPUTE_FRAMES), verified with ASM BasicVerifier before writing.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, ZIP_STORED JiJ.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TARGET_JAR = "Create-Suite-26.4.jar"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchCreatePerfWave4 {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String SUBMIT_SRC = "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource.class";
    private static final String REC_VC = "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource$RecordingVertexConsumer.class";
    private static final String CTT = "de/mrjulsen/ctt/CreateThreadedTrains.class";

    private static final String SUBMIT_SRC_I = "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource";
    private static final String REC_VC_I = "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource$RecordingVertexConsumer";
    private static final String CTT_I = "de/mrjulsen/ctt/CreateThreadedTrains";

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static boolean isSigEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/") && (u.endsWith(".SF") || u.endsWith(".DSA") || u.endsWith(".RSA") || u.endsWith(".EC"));
    }

    private static void verifyClass(byte[] bytecode) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytecode).accept(check, 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes);
        return bytes;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(owner) && min.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 1. RecordingVertexConsumer: widen <init>/vertexCount/capacity, raise init cap 64 -> 256
    // -------------------------------------------------------------------------
    private static byte[] patchRecordingVertexConsumer(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode init = findMethod(cn, "<init>", "()V");
        if (init == null) {
            throw new IllegalStateException("Missing RecordingVertexConsumer.<init>()V");
        }

        boolean capRaised = false;
        IntInsnNode capInsn = null;
        for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof IntInsnNode iin) {
                AbstractInsnNode nxt = insn.getNext();
                if (nxt instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.PUTFIELD && fin.name.equals("capacity")) {
                    if (iin.operand == 256) capRaised = true;
                    else if (iin.operand == 64) capInsn = iin;
                }
            }
        }

        boolean ctorVisible = (init.access & Opcodes.ACC_PRIVATE) == 0;
        boolean fieldsVisible = true;
        for (FieldNode fn : cn.fields) {
            if ((fn.name.equals("vertexCount") || fn.name.equals("capacity")) && (fn.access & Opcodes.ACC_PRIVATE) != 0) {
                fieldsVisible = false;
            }
        }

        if (capRaised && ctorVisible && fieldsVisible) {
            return null;
        }
        if (!capRaised && capInsn == null) {
            throw new IllegalStateException("Unexpected bytecode in RecordingVertexConsumer.<init> (missing capacity=64)");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: RecordingVertexConsumer");
        }

        if (capInsn != null) {
            capInsn.setOpcode(Opcodes.SIPUSH);
            capInsn.operand = 256;
        }
        init.access &= ~Opcodes.ACC_PRIVATE;
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals("vertexCount") || fn.name.equals("capacity")) {
                fn.access &= ~Opcodes.ACC_PRIVATE;
            }
        }
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 2. CreateSubmitNodeBufferSource: bounded FIFO pool (max 512 buffers, cap <= 16384)
    // -------------------------------------------------------------------------
    private static byte[] patchSubmitNodeBufferSource(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode getBuf = findMethod(cn, "lambda$getBuffer$0",
                "(Lnet/minecraft/client/renderer/rendertype/RenderType;)L" + REC_VC_I + ";");
        MethodNode flush = findMethod(cn, "lambda$flush$0",
                "(L" + REC_VC_I + ";Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V");
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (getBuf == null || flush == null || clinit == null) {
            throw new IllegalStateException("Missing expected methods in CreateSubmitNodeBufferSource");
        }

        boolean alreadyPatched = hasField(cn, "OALGO_POOL")
                && hasMethodCall(getBuf, SUBMIT_SRC_I, "oalgo$acquire")
                && hasMethodCall(flush, SUBMIT_SRC_I, "oalgo$release");
        if (alreadyPatched) {
            return null;
        }
        if (hasField(cn, "OALGO_POOL")) {
            throw new IllegalStateException("Partially patched CreateSubmitNodeBufferSource");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: CreateSubmitNodeBufferSource");
        }

        // Add static fields OALGO_POOL & OALGO_POOL_SIZE
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "OALGO_POOL", "Ljava/util/concurrent/ConcurrentLinkedDeque;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "OALGO_POOL_SIZE", "Ljava/util/concurrent/atomic/AtomicInteger;", null, null));

        // Initialize fields in <clinit> before RETURN
        AbstractInsnNode retInsn = null;
        for (AbstractInsnNode insn = clinit.instructions.getLast(); insn != null; insn = insn.getPrevious()) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                retInsn = insn;
                break;
            }
        }
        if (retInsn == null) {
            throw new IllegalStateException("Missing RETURN in CreateSubmitNodeBufferSource.<clinit>");
        }
        InsnList clInitAdd = new InsnList();
        clInitAdd.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentLinkedDeque"));
        clInitAdd.add(new InsnNode(Opcodes.DUP));
        clInitAdd.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentLinkedDeque", "<init>", "()V", false));
        clInitAdd.add(new FieldInsnNode(Opcodes.PUTSTATIC, SUBMIT_SRC_I, "OALGO_POOL", "Ljava/util/concurrent/ConcurrentLinkedDeque;"));
        clInitAdd.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/atomic/AtomicInteger"));
        clInitAdd.add(new InsnNode(Opcodes.DUP));
        clInitAdd.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/atomic/AtomicInteger", "<init>", "()V", false));
        clInitAdd.add(new FieldInsnNode(Opcodes.PUTSTATIC, SUBMIT_SRC_I, "OALGO_POOL_SIZE", "Ljava/util/concurrent/atomic/AtomicInteger;"));
        clinit.instructions.insertBefore(retInsn, clInitAdd);

        // Add oalgo$acquire()
        MethodNode acq = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$acquire", "()L" + REC_VC_I + ";", null, null);
        {
            LabelNode lNew = new LabelNode();
            InsnList insns = new InsnList();
            insns.add(new FieldInsnNode(Opcodes.GETSTATIC, SUBMIT_SRC_I, "OALGO_POOL", "Ljava/util/concurrent/ConcurrentLinkedDeque;"));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentLinkedDeque", "pollFirst", "()Ljava/lang/Object;", false));
            insns.add(new TypeInsnNode(Opcodes.CHECKCAST, REC_VC_I));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 0));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new JumpInsnNode(Opcodes.IFNULL, lNew));
            insns.add(new FieldInsnNode(Opcodes.GETSTATIC, SUBMIT_SRC_I, "OALGO_POOL_SIZE", "Ljava/util/concurrent/atomic/AtomicInteger;"));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "decrementAndGet", "()I", false));
            insns.add(new InsnNode(Opcodes.POP));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new InsnNode(Opcodes.ICONST_0));
            insns.add(new FieldInsnNode(Opcodes.PUTFIELD, REC_VC_I, "vertexCount", "I"));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new InsnNode(Opcodes.ARETURN));

            insns.add(lNew);
            insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{REC_VC_I}, 0, new Object[0]));
            insns.add(new TypeInsnNode(Opcodes.NEW, REC_VC_I));
            insns.add(new InsnNode(Opcodes.DUP));
            insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, REC_VC_I, "<init>", "()V", false));
            insns.add(new InsnNode(Opcodes.ARETURN));
            acq.instructions = insns;
        }
        cn.methods.add(acq);

        // Add oalgo$release(RecordingVertexConsumer)
        MethodNode rel = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$release", "(L" + REC_VC_I + ";)V", null, null);
        {
            LabelNode lDone = new LabelNode();
            InsnList insns = new InsnList();
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new FieldInsnNode(Opcodes.GETFIELD, REC_VC_I, "capacity", "I"));
            insns.add(new IntInsnNode(Opcodes.SIPUSH, 16384));
            insns.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDone));
            insns.add(new FieldInsnNode(Opcodes.GETSTATIC, SUBMIT_SRC_I, "OALGO_POOL_SIZE", "Ljava/util/concurrent/atomic/AtomicInteger;"));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "get", "()I", false));
            insns.add(new IntInsnNode(Opcodes.SIPUSH, 512));
            insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            insns.add(new FieldInsnNode(Opcodes.GETSTATIC, SUBMIT_SRC_I, "OALGO_POOL_SIZE", "Ljava/util/concurrent/atomic/AtomicInteger;"));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "incrementAndGet", "()I", false));
            insns.add(new InsnNode(Opcodes.POP));
            insns.add(new FieldInsnNode(Opcodes.GETSTATIC, SUBMIT_SRC_I, "OALGO_POOL", "Ljava/util/concurrent/ConcurrentLinkedDeque;"));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentLinkedDeque", "offerLast", "(Ljava/lang/Object;)Z", false));
            insns.add(new InsnNode(Opcodes.POP));

            insns.add(lDone);
            insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{REC_VC_I}, 0, new Object[0]));
            insns.add(new InsnNode(Opcodes.RETURN));
            rel.instructions = insns;
        }
        cn.methods.add(rel);

        // Rewrite lambda$getBuffer$0 -> return oalgo$acquire();
        {
            InsnList insns = new InsnList();
            insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SUBMIT_SRC_I, "oalgo$acquire", "()L" + REC_VC_I + ";", false));
            insns.add(new InsnNode(Opcodes.ARETURN));
            getBuf.instructions = insns;
            getBuf.tryCatchBlocks = new ArrayList<>();
            getBuf.localVariables = null;
        }

        // Rewrite lambda$flush$0 -> try { rec.replay(vc); } finally { oalgo$release(rec); }
        {
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            InsnList insns = new InsnList();
            insns.add(lTryStart);
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REC_VC_I, "replay", "(Lcom/mojang/blaze3d/vertex/VertexConsumer;)V", false));
            insns.add(lTryEnd);
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SUBMIT_SRC_I, "oalgo$release", "(L" + REC_VC_I + ";)V", false));
            insns.add(new InsnNode(Opcodes.RETURN));

            insns.add(lCatch);
            insns.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
                    REC_VC_I,
                    "com/mojang/blaze3d/vertex/PoseStack$Pose",
                    "com/mojang/blaze3d/vertex/VertexConsumer"
            }, 1, new Object[]{"java/lang/Throwable"}));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SUBMIT_SRC_I, "oalgo$release", "(L" + REC_VC_I + ";)V", false));
            insns.add(new InsnNode(Opcodes.ATHROW));

            flush.instructions = insns;
            flush.tryCatchBlocks = new ArrayList<>();
            flush.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
            flush.localVariables = null;
        }

        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 3. CreateThreadedTrains.preTick: skip worker submission when 0 trains/tracks/signals
    // -------------------------------------------------------------------------
    private static byte[] patchCreateThreadedTrains(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode preTick = findMethod(cn, "preTick", "(Lnet/minecraft/server/MinecraftServer;)V");
        if (preTick == null) {
            throw new IllegalStateException("Missing CreateThreadedTrains.preTick");
        }

        boolean alreadyPatched = hasMethodCall(preTick, "java/util/Map", "isEmpty")
                && hasMethodCall(preTick, "net/minecraft/server/level/ServerLevel", "getGameTime");
        if (alreadyPatched) {
            // Check if the guard is actually reachable (after IFNONNULL target, not jumped over)
            boolean jumpOverBug = false;
            for (AbstractInsnNode insn = preTick.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof JumpInsnNode jin && jin.getOpcode() == Opcodes.IFNONNULL) {
                    AbstractInsnNode cur = jin.label;
                    boolean sawIsEmpty = false;
                    while (cur != null) {
                        if (cur instanceof MethodInsnNode min && min.name.equals("isEmpty")) {
                            sawIsEmpty = true;
                            break;
                        }
                        cur = cur.getNext();
                    }
                    if (!sawIsEmpty) jumpOverBug = true;
                    break;
                }
            }
            if (!jumpOverBug) {
                return null;
            }
        }
        boolean expected = hasMethodCall(preTick, "de/mrjulsen/ctt/WorkerThread", "submitTask");
        if (!expected) {
            throw new IllegalStateException("Unexpected bytecode in CreateThreadedTrains.preTick");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: CreateThreadedTrains.preTick");
        }

        // Locate the InvokeDynamicNode for submitTask so we preserve its exact BSM handle/args
        InvokeDynamicInsnNode runIndy = null;
        for (AbstractInsnNode insn = preTick.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof InvokeDynamicInsnNode idn && idn.name.equals("run")) {
                runIndy = idn;
                break;
            }
        }
        if (runIndy == null) {
            throw new IllegalStateException("Missing invokedynamic run in CreateThreadedTrains.preTick");
        }

        final String GRM = "com/simibubi/create/content/trains/GlobalRailwayManager";
        LabelNode lRet = new LabelNode();
        LabelNode lSubmit = new LabelNode();
        InsnList insns = new InsnList();

        // if (thread == null) return;
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, CTT_I, "thread", "Lde/mrjulsen/ctt/WorkerThread;"));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // GlobalRailwayManager rm = Create.RAILWAYS;
        // if (rm != null && rm.trains.isEmpty() && rm.trackNetworks.isEmpty() && rm.signalEdgeGroups.isEmpty()
        //     && server.overworld() != null && (server.overworld().getGameTime() % 100L != 0L)) {
        //     future = null; return;
        // }
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/simibubi/create/Create", "RAILWAYS", "L" + GRM + ";"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lSubmit));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, GRM, "trains", "Ljava/util/Map;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lSubmit));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, GRM, "trackNetworks", "Ljava/util/Map;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lSubmit));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, GRM, "signalEdgeGroups", "Ljava/util/Map;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lSubmit));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "overworld", "()Lnet/minecraft/server/level/ServerLevel;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lSubmit));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getGameTime", "()J", false));
        insns.add(new LdcInsnNode(100L));
        insns.add(new InsnNode(Opcodes.LREM));
        insns.add(new InsnNode(Opcodes.LCONST_0));
        insns.add(new InsnNode(Opcodes.LCMP));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lSubmit));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, CTT_I, "future", "Ljava/util/concurrent/Future;"));
        insns.add(new InsnNode(Opcodes.RETURN));

        insns.add(lSubmit);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/server/MinecraftServer"}, 0, new Object[0]));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, CTT_I, "thread", "Lde/mrjulsen/ctt/WorkerThread;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new InvokeDynamicInsnNode(runIndy.name, runIndy.desc, runIndy.bsm, runIndy.bsmArgs));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/mrjulsen/ctt/WorkerThread", "submitTask", "(Ljava/lang/Runnable;)Ljava/util/concurrent/Future;", false));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, CTT_I, "future", "Ljava/util/concurrent/Future;"));

        insns.add(lRet);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/server/MinecraftServer"}, 0, new Object[0]));
        insns.add(new InsnNode(Opcodes.RETURN));

        preTick.instructions = insns;
        preTick.tryCatchBlocks = new ArrayList<>();
        preTick.localVariables = null;
        return writeAndVerify(cn);
    }

    private static void rewriteJarDeterministic(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        Map<String, byte[]> entries = new TreeMap<>();
        Map<String, Boolean> storedFlags = new HashMap<>();
        try (ZipFile zin = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zin.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (isSigEntry(name) || entries.containsKey(name)) continue;
                byte[] payload = replacements.get(name);
                if (payload == null) {
                    try (InputStream is = zin.getInputStream(ze)) {
                        payload = readAll(is);
                    }
                }
                entries.put(name, payload);
                boolean store = ze.isDirectory() || name.toLowerCase(Locale.ROOT).endsWith(".jar") || ze.getMethod() == ZipEntry.STORED;
                storedFlags.put(name, store);
            }
        }
        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_perf_w4_", ".jar");
        try {
            try (ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                for (Map.Entry<String, byte[]> e : entries.entrySet()) {
                    String name = e.getKey();
                    byte[] payload = e.getValue();
                    ZipEntry outE = new ZipEntry(name);
                    outE.setTime(FIXED_ZIP_TIME);
                    if (Boolean.TRUE.equals(storedFlags.get(name))) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(payload.length);
                        outE.setCompressedSize(payload.length);
                        CRC32 crc = new CRC32();
                        crc.update(payload);
                        outE.setCrc(crc.getValue());
                    } else {
                        outE.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outE);
                    if (payload.length > 0) zout.write(payload);
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchCreatePerfWave4 <check|apply> <jarPath>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path jarPath = Path.of(args[1]);

        byte[] rawRec, rawSrc, rawCtt;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry z1 = zf.getEntry(REC_VC);
            ZipEntry z2 = zf.getEntry(SUBMIT_SRC);
            ZipEntry z3 = zf.getEntry(CTT);
            if (z1 == null || z2 == null || z3 == null) {
                System.err.println("ERROR: Missing Create target classes in " + jarPath);
                System.exit(2);
                return;
            }
            try (InputStream i1 = zf.getInputStream(z1); InputStream i2 = zf.getInputStream(z2); InputStream i3 = zf.getInputStream(z3)) {
                rawRec = readAll(i1);
                rawSrc = readAll(i2);
                rawCtt = readAll(i3);
            }
        }

        Map<String, byte[]> replacements = new HashMap<>();
        try {
            byte[] p1 = patchRecordingVertexConsumer(rawRec, checkOnly);
            if (p1 != null) replacements.put(REC_VC, p1);
            byte[] p2 = patchSubmitNodeBufferSource(rawSrc, checkOnly);
            if (p2 != null) replacements.put(SUBMIT_SRC, p2);
            byte[] p3 = patchCreateThreadedTrains(rawCtt, checkOnly);
            if (p3 != null) replacements.put(CTT, p3);
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [create-w4]: " + ex.getMessage());
            System.exit(checkOnly && ex.getMessage() != null && ex.getMessage().startsWith("UNPATCHED:") ? 1 : 2);
            return;
        }

        if (replacements.isEmpty()) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ") + jarPath.getFileName());
            return;
        }

        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + jarPath.getFileName() + " (" + replacements.size() + " classes updated).");
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    cands = [Path(asm_dir)] if asm_dir else [Path(d) for d in DEFAULT_ASM_DIRS]
    prefixes = ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9.")
    for d in cands:
        if d.is_dir():
            jars = sorted(d.rglob("*.jar"))
            by_prefix: dict[str, Path] = {}
            for j in jars:
                if "-sources" in j.name or "-javadoc" in j.name:
                    continue
                for pfx in prefixes:
                    if j.name.startswith(pfx):
                        by_prefix[pfx] = j
            if all(pfx in by_prefix for pfx in ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")):
                return list(by_prefix.values())
    raise FileNotFoundError("OW2 ASM 9.x jars not found; pass --asm-dir")


def find_java_tools() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for base in (
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.10.7-hotspot\bin"),
    ):
        if (base / "javac.exe").is_file() and (base / "java.exe").is_file():
            return str(base / "javac.exe"), str(base / "java.exe")
    raise FileNotFoundError("JDK javac/java not found")


def resolve_jar(path_arg: str) -> Path:
    p = Path(path_arg)
    if p.is_file():
        return p
    cand = p / TARGET_JAR
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Could not find {TARGET_JAR} in {p}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="v23 Wave 4 performance patcher for Create-Suite: RecordingVertexConsumer pool + CreateThreadedTrains idle skip."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or Create-Suite-26.4.jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or Create-Suite-26.4.jar to verify.")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    try:
        jar_path = resolve_jar(args.apply or args.check)
    except FileNotFoundError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2

    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="v23_perf_w4_") as td:
        src = Path(td) / "PatchCreatePerfWave4.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchCreatePerfWave4", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
