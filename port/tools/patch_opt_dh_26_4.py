#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x optimization patcher for:
  - DistantHorizons-3.4.1-26.4-fabric-neoforge.jar
  - DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar

Implements Phase A Slice 2 optimizations (zero-regression bytecode transforms):
  DH 3.4.1:
    1. ChunkPosQueue: remove redundant furthestQueue maintenance from addItem,
       popClosest, and rebuildPriorityQueues (popFurthest is overflow-only and
       now lazily scans updateDataByChunkPos); use putIfAbsent in addItem.
    2. DhChunkPos: replace Math.pow(d, 2.0) with d * d in squaredDistance/distance.
    3. PriorityTaskPicker: reuse sort scratch arrays under taskPickerLock (zero
       per-dispatch allocs), skip canRun() on empty queues (eliminates 1s timer
       schedule/cancel churn), and break to next executor with anyPaused=true on
       RejectedExecutionException (prevents infinite spin under taskPickerLock).
    4. PriorityTaskPicker$Executor + ThreadPoolUtil: add bounded O(limit)
       oalgo$isQueueLargerThan(Executor, int)Z and use it in
       updatePropagatorThreadsCanRun() and chunkBuilderOverloaded() instead of
       O(N) ConcurrentLinkedQueue.size().
    5. RateLimitedThreadPoolExecutor.oalgo$afterExecuteImpl: guard ratio <= 0 /
       NaN (prevents div-by-zero sleep hang) and skip Thread.sleep(0).
    6. DhLightingEngine.lightChunk: replace HashSet(9) + 9x new DhChunkPos with
       a 9-bit int mask (0 heap allocs, 0 hashing per chunk light bake).
    7. ChunkWrapper.createDhHeightMaps: cache LevelChunkSection per 16-block Y
       band inside the column loop.
    8. PhantomArrayListPool.runPhantomReferenceCleanupLoop: skip
       recalculateSizeForDebugging() every 5s unless F3Screen
       showCombinedObjectPools or showSeparatedObjectPools is enabled.
    9. AbstractDhRepo.close: wait for openClosables once per repo before closing
       connections instead of sleeping up to 1.0s per worker thread connection.
   10. AbstractDhMixinPlugin.isNeoforge: set firstRun = true after the check so
       Class.forName runs once instead of 22x at startup.

  SeedGen 0.9.1:
   11. ReloadCoalesceMixin.seedgen$releaseReloads: guard with
       if (!SeedGenConfig.get().enabled) return; via untouched renamed impl.
   12. ReloadCoalescer.flush: check RELEASE_AT.isEmpty() under synchronized lock
       before lazily allocating LongOpenHashSet, and iterate via nextLong().

ASM invariants:
  - ClassReader(bytes) with flags 0 (NO EXPAND_FRAMES)
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (NO COMPUTE_FRAMES)
  - Explicit FrameNode(F_FULL / F_SAME / ...) on all rewritten methods
  - CheckClassAdapter + Analyzer<BasicValue>(new BasicVerifier()) on every edit
  - Deterministic sorted ZIP, 1980-01-01 timestamps, ZIP_STORED for dirs and
    META-INF/jarjar/*.jar, strip META-INF signature files.
"""

from __future__ import annotations

import argparse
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
    sha256_file,
    verify_zip_integrity,
)

ZIP_DT = (1980, 1, 1, 0, 0, 0)

DH_PREFIX = "DistantHorizons-"
SG_PREFIX = "DistantHorizonsSeedGen-"

DH_CLASSES: tuple[str, ...] = (
    "com/seibel/distanthorizons/core/api/internal/chunkUpdating/ChunkPosQueue.class",
    "com/seibel/distanthorizons/core/pos/DhChunkPos.class",
    "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker.class",
    "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor.class",
    "com/seibel/distanthorizons/core/util/threading/ThreadPoolUtil.class",
    "com/seibel/distanthorizons/core/util/threading/RateLimitedThreadPoolExecutor.class",
    "com/seibel/distanthorizons/core/generation/DhLightingEngine.class",
    "com/seibel/distanthorizons/common/wrappers/chunk/ChunkWrapper.class",
    "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListPool.class",
    "com/seibel/distanthorizons/core/sql/repo/AbstractDhRepo.class",
    "com/seibel/distanthorizons/common/commonMixins/AbstractDhMixinPlugin.class",
)

SG_CLASSES: tuple[str, ...] = (
    "mobius/seedrenderer/mixin/dh/ReloadCoalesceMixin.class",
    "mobius/seedrenderer/dh/ReloadCoalescer.class",
)

JAVA_PATCHER_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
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
import org.objectweb.asm.tree.MultiANewArrayInsnNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class OptDhPatcher implements Opcodes {
    private static final String MARKER = "oalgo$optDhV1";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: OptDhPatcher <dh|sg> <check|apply> <extractDir>");
            System.exit(2);
        }
        String suite = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        int pending = 0;

        if ("dh".equals(suite)) {
            pending += patchChunkPosQueue(dir, apply);
            pending += patchDhChunkPos(dir, apply);
            pending += patchPriorityTaskPicker(dir, apply);
            pending += patchPriorityTaskPickerExecutor(dir, apply);
            pending += patchThreadPoolUtil(dir, apply);
            pending += patchRateLimitedExecutor(dir, apply);
            pending += patchDhLightingEngine(dir, apply);
            pending += patchChunkWrapper(dir, apply);
            pending += patchPhantomArrayListPool(dir, apply);
            pending += patchAbstractDhRepo(dir, apply);
            pending += patchAbstractDhMixinPlugin(dir, apply);
        } else if ("sg".equals(suite)) {
            pending += patchReloadCoalesceMixin(dir, apply);
            pending += patchReloadCoalescer(dir, apply);
        } else {
            System.err.println("Unknown suite: " + suite);
            System.exit(2);
        }

        if (!apply) {
            System.out.println("CHECK_PENDING=" + pending);
            System.exit(pending == 0 ? 0 : 1);
        }
        System.out.println("APPLIED=" + pending);
    }

    private static ClassNode readClass(Path path) throws Exception {
        byte[] data = Files.readAllBytes(path);
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void verifyAndWrite(Path path, ClassNode cn) throws Exception {
        // Ensure zero duplicate (name, desc) fields or methods before writing
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String key = f.name + ":" + f.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + key);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String key = m.name + m.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + key);
            }
        }
        if (cn.version > 69) {
            throw new IllegalStateException("Class major > 69 in " + cn.name + ": " + cn.version);
        }

        // COMPUTE_MAXS only — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // CheckClassAdapter + BasicVerifier verification (no external classpath needed)
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), 0);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(vcn.name, m);
            } catch (Throwable t) {
                StringWriter sw = new StringWriter();
                t.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException(
                    "BasicVerifier failed for " + vcn.name + "." + m.name + m.desc + ":\n" + sw, t);
            }
        }

        Files.write(path, out);
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static void addMarker(ClassNode cn, String name) {
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, name, "Z", null, Integer.valueOf(1)));
    }

    private static void clearMethod(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        if (m.visibleLocalVariableAnnotations != null) m.visibleLocalVariableAnnotations.clear();
        if (m.invisibleLocalVariableAnnotations != null) m.invisibleLocalVariableAnnotations.clear();
    }

    // -------------------------------------------------------------------------
    // 1. ChunkPosQueue
    // -------------------------------------------------------------------------
    private static int patchChunkPosQueue(Path dir, boolean apply) throws Exception {
        String rel = "com/seibel/distanthorizons/core/api/internal/chunkUpdating/ChunkPosQueue.class";
        String owner = "com/seibel/distanthorizons/core/api/internal/chunkUpdating/ChunkPosQueue";
        String posDesc = "Lcom/seibel/distanthorizons/core/pos/DhChunkPos;";
        String posOwner = "com/seibel/distanthorizons/core/pos/DhChunkPos";
        String dataDesc = "Lcom/seibel/distanthorizons/core/api/internal/chunkUpdating/ChunkUpdateData;";
        String dataOwner = "com/seibel/distanthorizons/core/api/internal/chunkUpdating/ChunkUpdateData";
        Path p = dir.resolve(rel);
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        // addItem: putIfAbsent, only add to closestQueue (no furthestQueue maintenance)
        MethodNode addItem = findMethod(cn, "addItem", "(" + posDesc + dataDesc + ")V");
        clearMethod(addItem);
        {
            InsnList il = addItem.instructions;
            LabelNode lAdded = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "updateDataByChunkPos", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new JumpInsnNode(IFNULL, lAdded));
            il.add(new InsnNode(RETURN));
            il.add(lAdded);
            il.add(new FrameNode(F_FULL, 3, new Object[]{owner, posOwner, dataOwner}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "closestQueue", "Ljava/util/concurrent/PriorityBlockingQueue;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/PriorityBlockingQueue", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));
        }

        // rebuildPriorityQueues: rebuild closestQueue only
        MethodNode rebuild = findMethod(cn, "rebuildPriorityQueues", "()V");
        clearMethod(rebuild);
        {
            InsnList il = rebuild.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "closestQueue", "Ljava/util/concurrent/PriorityBlockingQueue;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/PriorityBlockingQueue", "clear", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "updateDataByChunkPos", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "keySet", "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap$KeySetView", "iterator", "()Ljava/util/Iterator;", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lEnd));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, posOwner));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "closestQueue", "Ljava/util/concurrent/PriorityBlockingQueue;"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/PriorityBlockingQueue", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lEnd);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
        }

        // popClosest: poll closestQueue, skip stale entries already evicted by popFurthest (no O(N) furthestQueue.remove!)
        MethodNode popClosest = findMethod(cn, "popClosest", "()" + dataDesc);
        clearMethod(popClosest);
        {
            InsnList il = popClosest.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNotNull = new LabelNode();
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 1, new Object[]{owner}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "closestQueue", "Ljava/util/concurrent/PriorityBlockingQueue;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/PriorityBlockingQueue", "poll", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, posOwner));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lNotNull));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
            il.add(lNotNull);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, posOwner}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "updateDataByChunkPos", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, dataOwner));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lLoop));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));
        }

        // popFurthest: lazy max-distance scan over updateDataByChunkPos.keySet() (overflow-only path)
        MethodNode popFurthest = findMethod(cn, "popFurthest", "()" + dataDesc);
        clearMethod(popFurthest);
        {
            InsnList il = popFurthest.instructions;
            LabelNode lRetry = new LabelNode();
            LabelNode lIter = new LabelNode();
            LabelNode lCheck = new LabelNode();
            LabelNode lUpdate = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lAfterIter = new LabelNode();
            LabelNode lHasBest = new LabelNode();

            il.add(lRetry);
            il.add(new FrameNode(F_FULL, 1, new Object[]{owner}, 0, new Object[]{}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 1)); // best
            il.add(new LdcInsnNode(Double.valueOf(-1.0)));
            il.add(new VarInsnNode(DSTORE, 2)); // bestDist (slots 2,3)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "updateDataByChunkPos", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "keySet", "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap$KeySetView", "iterator", "()Ljava/util/Iterator;", false));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(lIter);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, posOwner, DOUBLE, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lAfterIter));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, posOwner));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKESPECIAL, owner, "squaredDistanceToCenter", "(" + posDesc + ")D", false));
            il.add(new VarInsnNode(DSTORE, 6)); // d (slots 6,7)
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lUpdate));
            il.add(lCheck);
            il.add(new VarInsnNode(DLOAD, 6));
            il.add(new VarInsnNode(DLOAD, 2));
            il.add(new InsnNode(DCMPL));
            il.add(new JumpInsnNode(IFLE, lNext));
            il.add(lUpdate);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, posOwner, DOUBLE, "java/util/Iterator", posOwner, DOUBLE}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(DLOAD, 6));
            il.add(new VarInsnNode(DSTORE, 2));
            il.add(lNext);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, posOwner, DOUBLE, "java/util/Iterator", posOwner, DOUBLE}, 0, new Object[]{}));
            il.add(new JumpInsnNode(GOTO, lIter));

            il.add(lAfterIter);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, posOwner, DOUBLE, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lHasBest));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
            il.add(lHasBest);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, posOwner, DOUBLE, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "updateDataByChunkPos", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, dataOwner));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "closestQueue", "Ljava/util/concurrent/PriorityBlockingQueue;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/PriorityBlockingQueue", "remove", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lRetry));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ARETURN));
        }

        // clear: still clears closestQueue, furthestQueue (stays empty), and updateDataByChunkPos (no edit needed)
        addMarker(cn, MARKER);
        verifyAndWrite(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 2. DhChunkPos (replace Math.pow(d, 2.0) with d * d)
    // -------------------------------------------------------------------------
    private static int patchDhChunkPos(Path dir, boolean apply) throws Exception {
        String rel = "com/seibel/distanthorizons/core/pos/DhChunkPos.class";
        String owner = "com/seibel/distanthorizons/core/pos/DhChunkPos";
        String desc = "(Lcom/seibel/distanthorizons/core/pos/DhChunkPos;)D";
        Path p = dir.resolve(rel);
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        MethodNode sq = findMethod(cn, "squaredDistance", desc);
        clearMethod(sq);
        {
            InsnList il = sq.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "x", "I"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, owner, "x", "I"));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(I2D));
            il.add(new VarInsnNode(DSTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "z", "I"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, owner, "z", "I"));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(I2D));
            il.add(new VarInsnNode(DSTORE, 4));
            il.add(new VarInsnNode(DLOAD, 2));
            il.add(new VarInsnNode(DLOAD, 2));
            il.add(new InsnNode(DMUL));
            il.add(new VarInsnNode(DLOAD, 4));
            il.add(new VarInsnNode(DLOAD, 4));
            il.add(new InsnNode(DMUL));
            il.add(new InsnNode(DADD));
            il.add(new InsnNode(DRETURN));
        }

        MethodNode dist = findMethod(cn, "distance", desc);
        clearMethod(dist);
        {
            InsnList il = dist.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "squaredDistance", desc, false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false));
            il.add(new InsnNode(DRETURN));
        }

        addMarker(cn, MARKER);
        verifyAndWrite(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 3. PriorityTaskPicker
    // -------------------------------------------------------------------------
    private static int patchPriorityTaskPicker(Path dir, boolean apply) throws Exception {
        String rel = "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker.class";
        String owner = "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker";
        String execOwner = owner + "$Executor";
        String execArrDesc = "[L" + execOwner + ";";
        String trackedOwner = owner + "$TrackedRunnable";
        Path p = dir.resolve(rel);
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        // Reusable scratch arrays guarded by taskPickerLock
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$sortExecs", execArrDesc, null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$sortPrio", "[I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$sortTime", "[J", null, null));

        // private int oalgo$fillSortedExecutors() — sorts in-place into scratch arrays under taskPickerLock
        MethodNode fill = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$fillSortedExecutors", "()I", null, null);
        {
            InsnList il = fill.instructions;
            LabelNode lHaveCap = new LabelNode();
            LabelNode lCopy = new LabelNode();
            LabelNode lCopyDone = new LabelNode();
            LabelNode lOuter = new LabelNode();
            LabelNode lInner = new LabelNode();
            LabelNode lShift = new LabelNode();
            LabelNode lInsert = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "executors", "Ljava/util/ArrayList;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 1)); // n
            il.add(new VarInsnNode(ILOAD, 1));
            LabelNode lNonZero = new LabelNode();
            il.add(new JumpInsnNode(IFNE, lNonZero));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            il.add(lNonZero);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "oalgo$sortExecs", execArrDesc));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            LabelNode lAlloc = new LabelNode();
            il.add(new JumpInsnNode(IFNULL, lAlloc));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IF_ICMPGE, lHaveCap));

            il.add(lAlloc);
            il.add(new FrameNode(F_FULL, 3, new Object[]{owner, INTEGER, execArrDesc}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new TypeInsnNode(ANEWARRAY, execOwner));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, owner, "oalgo$sortExecs", execArrDesc));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new IntInsnNode(NEWARRAY, T_INT));
            il.add(new FieldInsnNode(PUTFIELD, owner, "oalgo$sortPrio", "[I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new IntInsnNode(NEWARRAY, T_LONG));
            il.add(new FieldInsnNode(PUTFIELD, owner, "oalgo$sortTime", "[J"));

            il.add(lHaveCap);
            il.add(new FrameNode(F_FULL, 3, new Object[]{owner, INTEGER, execArrDesc}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "oalgo$sortPrio", "[I"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "oalgo$sortTime", "[J"));
            il.add(new VarInsnNode(ASTORE, 4));

            // Copy elements + priority + totalRuntimeNanos
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(lCopy);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, INTEGER, execArrDesc, "[I", "[J", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IF_ICMPGE, lCopyDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "executors", "Ljava/util/ArrayList;"));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, execOwner));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKESTATIC, execOwner, "access$100", "(L" + execOwner + ";)I", false));
            il.add(new InsnNode(IASTORE));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKESTATIC, execOwner, "access$200", "(L" + execOwner + ";)Ljava/util/concurrent/atomic/AtomicLong;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicLong", "get", "()J", false));
            il.add(new InsnNode(LASTORE));
            il.add(new org.objectweb.asm.tree.IincInsnNode(5, 1));
            il.add(new JumpInsnNode(GOTO, lCopy));

            // Insertion sort: higher priority first, tie-break by shortest totalRuntimeNanos
            il.add(lCopyDone);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, INTEGER, execArrDesc, "[I", "[J", INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 5)); // i
            il.add(lOuter);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, INTEGER, execArrDesc, "[I", "[J", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 6)); // keyExec
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ISTORE, 7)); // keyPrio
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(LALOAD));
            il.add(new VarInsnNode(LSTORE, 8)); // keyTime (8,9)
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 10)); // j

            il.add(lInner);
            il.add(new FrameNode(F_FULL, 10, new Object[]{owner, INTEGER, execArrDesc, "[I", "[J", INTEGER, execOwner, INTEGER, LONG, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new JumpInsnNode(IFLT, lInsert));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IF_ICMPLT, lShift));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IF_ICMPNE, lInsert));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(LALOAD));
            il.add(new VarInsnNode(LLOAD, 8));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFLE, lInsert));

            il.add(lShift);
            il.add(new FrameNode(F_FULL, 10, new Object[]{owner, INTEGER, execArrDesc, "[I", "[J", INTEGER, execOwner, INTEGER, LONG, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(AALOAD));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(IALOAD));
            il.add(new InsnNode(IASTORE));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(LALOAD));
            il.add(new InsnNode(LASTORE));
            il.add(new org.objectweb.asm.tree.IincInsnNode(10, -1));
            il.add(new JumpInsnNode(GOTO, lInner));

            il.add(lInsert);
            il.add(new FrameNode(F_FULL, 10, new Object[]{owner, INTEGER, execArrDesc, "[I", "[J", INTEGER, execOwner, INTEGER, LONG, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(IASTORE));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(LLOAD, 8));
            il.add(new InsnNode(LASTORE));
            il.add(new org.objectweb.asm.tree.IincInsnNode(5, 1));
            il.add(new JumpInsnNode(GOTO, lOuter));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, INTEGER, execArrDesc, "[I", "[J", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(fill);

        // Rewrite startNextTask(Z)V:
        //  - zero-alloc sorted array iteration
        //  - skip exec.canRun() when exec.taskQueue.isEmpty()
        //  - break to next executor + anyPaused=true on RejectedExecutionException (no infinite spin!)
        MethodNode start = findMethod(cn, "startNextTask", "(Z)V");
        clearMethod(start);
        {
            InsnList il = start.instructions;
            LabelNode lTryLock = new LabelNode();
            LabelNode lLocked = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lExecLoop = new LabelNode();
            LabelNode lNextExec = new LabelNode();
            LabelNode lCanRun = new LabelNode();
            LabelNode lTaskLoop = new LabelNode();
            LabelNode lRunTry = new LabelNode();
            LabelNode lRunEnd = new LabelNode();
            LabelNode lCatchRej = new LabelNode();
            LabelNode lRequeue = new LabelNode();
            LabelNode lAfterExecs = new LabelNode();
            LabelNode lSwapFuture = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lFinally = new LabelNode();

            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFEQ, lTryLock));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "taskPickerLock", "Ljava/util/concurrent/locks/ReentrantLock;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/locks/ReentrantLock", "lock", "()V", false));
            il.add(new JumpInsnNode(GOTO, lLocked));

            il.add(lTryLock);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "taskPickerLock", "Ljava/util/concurrent/locks/ReentrantLock;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/locks/ReentrantLock", "tryLock", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lLocked));
            il.add(new InsnNode(RETURN));

            il.add(lLocked);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, INTEGER}, 0, new Object[]{}));
            il.add(lTryStart);
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2)); // anyPaused
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, owner, "oalgo$fillSortedExecutors", "()I", false));
            il.add(new VarInsnNode(ISTORE, 3)); // n
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "oalgo$sortExecs", execArrDesc));
            il.add(new VarInsnNode(ASTORE, 4)); // arr
            // Hoist numberOfThreads once per lock hold
            il.add(new FieldInsnNode(GETSTATIC, "com/seibel/distanthorizons/core/config/Config$Common$MultiThreading", "numberOfThreads", "Lcom/seibel/distanthorizons/core/config/types/ConfigEntry;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "com/seibel/distanthorizons/core/config/types/ConfigEntry", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new VarInsnNode(ISTORE, 5)); // maxThreads
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 6)); // i

            il.add(lExecLoop);
            il.add(new FrameNode(F_FULL, 7, new Object[]{owner, INTEGER, INTEGER, INTEGER, execArrDesc, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IF_ICMPGE, lAfterExecs));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 7)); // exec
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKESTATIC, execOwner, "access$000", "(L" + execOwner + ";)Ljava/util/Queue;", false));
            il.add(new VarInsnNode(ASTORE, 8)); // q
            // Skip empty queues BEFORE calling canRun() (avoids timer schedule/cancel thrash!)
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Queue", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lNextExec));

            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, execOwner, "canRun", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lCanRun));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 2)); // anyPaused = true
            il.add(new JumpInsnNode(GOTO, lNextExec));

            il.add(lCanRun);
            il.add(lTaskLoop);
            il.add(new FrameNode(F_FULL, 9, new Object[]{owner, INTEGER, INTEGER, INTEGER, execArrDesc, INTEGER, INTEGER, execOwner, "java/util/Queue"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "occupiedThreadsRef", "Ljava/util/concurrent/atomic/AtomicInteger;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "get", "()I", false));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IF_ICMPGE, lNextExec));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Queue", "poll", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, trackedOwner));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 9)); // task
            il.add(new JumpInsnNode(IFNULL, lNextExec));

            il.add(lRunTry);
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, execOwner, "runTask", "(Ljava/lang/Runnable;)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "occupiedThreadsRef", "Ljava/util/concurrent/atomic/AtomicInteger;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "getAndIncrement", "()I", false));
            il.add(new InsnNode(POP));
            il.add(lRunEnd);
            il.add(new JumpInsnNode(GOTO, lTaskLoop));

            il.add(lCatchRej);
            il.add(new FrameNode(F_FULL, 10, new Object[]{owner, INTEGER, INTEGER, INTEGER, execArrDesc, INTEGER, INTEGER, execOwner, "java/util/Queue", trackedOwner}, 1, new Object[]{"java/util/concurrent/RejectedExecutionException"}));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "isShutDownRef", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "get", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lRequeue));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Queue", "clear", "()V", true));
            il.add(new JumpInsnNode(GOTO, lNextExec));
            il.add(lRequeue);
            il.add(new FrameNode(F_FULL, 10, new Object[]{owner, INTEGER, INTEGER, INTEGER, execArrDesc, INTEGER, INTEGER, execOwner, "java/util/Queue", trackedOwner}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Queue", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 2)); // anyPaused = true so timer retries
            // Break out to next executor instead of infinite spin under lock!

            il.add(lNextExec);
            il.add(new FrameNode(F_FULL, 7, new Object[]{owner, INTEGER, INTEGER, INTEGER, execArrDesc, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(6, 1));
            il.add(new JumpInsnNode(GOTO, lExecLoop));

            il.add(lAfterExecs);
            il.add(new FrameNode(F_FULL, 7, new Object[]{owner, INTEGER, INTEGER, INTEGER, execArrDesc, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 7)); // newFuture
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFEQ, lSwapFuture));
            il.add(new FieldInsnNode(GETSTATIC, owner, "SCHEDULED_EXECUTOR_SERVICE", "Ljava/util/concurrent/ScheduledExecutorService;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "startNextTaskBlockingRunnable", "Ljava/lang/Runnable;"));
            il.add(new LdcInsnNode(Long.valueOf(1000L)));
            il.add(new FieldInsnNode(GETSTATIC, "java/util/concurrent/TimeUnit", "MILLISECONDS", "Ljava/util/concurrent/TimeUnit;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/concurrent/ScheduledExecutorService", "schedule", "(Ljava/lang/Runnable;JLjava/util/concurrent/TimeUnit;)Ljava/util/concurrent/ScheduledFuture;", true));
            il.add(new VarInsnNode(ASTORE, 7));

            il.add(lSwapFuture);
            il.add(new FrameNode(F_FULL, 8, new Object[]{owner, INTEGER, INTEGER, INTEGER, execArrDesc, INTEGER, INTEGER, "java/util/concurrent/ScheduledFuture"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "scheduledFutureRef", "Ljava/util/concurrent/atomic/AtomicReference;"));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicReference", "getAndSet", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/util/concurrent/ScheduledFuture"));
            il.add(new VarInsnNode(ASTORE, 8)); // prev
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lTryEnd));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/concurrent/ScheduledFuture", "cancel", "(Z)Z", true));
            il.add(new InsnNode(POP));

            il.add(lTryEnd);
            il.add(new FrameNode(F_FULL, 9, new Object[]{owner, INTEGER, INTEGER, INTEGER, execArrDesc, INTEGER, INTEGER, "java/util/concurrent/ScheduledFuture", "java/util/concurrent/ScheduledFuture"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "taskPickerLock", "Ljava/util/concurrent/locks/ReentrantLock;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/locks/ReentrantLock", "unlock", "()V", false));
            il.add(new InsnNode(RETURN));

            il.add(lFinally);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, INTEGER}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "taskPickerLock", "Ljava/util/concurrent/locks/ReentrantLock;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/locks/ReentrantLock", "unlock", "()V", false));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new InsnNode(ATHROW));

            start.tryCatchBlocks.add(new TryCatchBlockNode(lRunTry, lRunEnd, lCatchRej, "java/util/concurrent/RejectedExecutionException"));
            start.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lFinally, null));
        }

        addMarker(cn, MARKER);
        verifyAndWrite(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 4. PriorityTaskPicker$Executor: bounded O(limit) queue threshold helper
    // -------------------------------------------------------------------------
    private static int patchPriorityTaskPickerExecutor(Path dir, boolean apply) throws Exception {
        String rel = "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor.class";
        String owner = "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor";
        Path p = dir.resolve(rel);
        ClassNode cn = readClass(p);
        if (hasMethod(cn, "oalgo$isQueueLargerThan", "(I)Z")) return 0;
        if (!apply) return 1;

        MethodNode m = new MethodNode(ACC_PUBLIC | ACC_SYNTHETIC, "oalgo$isQueueLargerThan", "(I)Z", null, null);
        {
            InsnList il = m.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lFalse = new LabelNode();
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2)); // count
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "taskQueue", "Ljava/util/Queue;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Queue", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, INTEGER, INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lFalse));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new InsnNode(POP));
            il.add(new org.objectweb.asm.tree.IincInsnNode(2, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IF_ICMPLE, lLoop));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lFalse);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, INTEGER, INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(m);
        verifyAndWrite(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 5. ThreadPoolUtil: swap getQueueSize() > limit -> oalgo$isQueueLargerThan(limit)
    // -------------------------------------------------------------------------
    private static int patchThreadPoolUtil(Path dir, boolean apply) throws Exception {
        String rel = "com/seibel/distanthorizons/core/util/threading/ThreadPoolUtil.class";
        String execOwner = "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor";
        Path p = dir.resolve(rel);
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        int patched = 0;
        for (String[] target : new String[][]{
            {"updatePropagatorThreadsCanRun", "()Z"},
            {"chunkBuilderOverloaded", "()Z"}
        }) {
            MethodNode m = findMethod(cn, target[0], target[1]);
            for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode min
                    && min.getOpcode() == INVOKEVIRTUAL
                    && min.owner.equals(execOwner)
                    && min.name.equals("getQueueSize")
                    && min.desc.equals("()I")) {
                    // Expect: getQueueSize()I ; (iload_1 | sipush 1000) ; if_icmple L
                    AbstractInsnNode limitInsn = min.getNext();
                    AbstractInsnNode cmpInsn = limitInsn != null ? limitInsn.getNext() : null;
                    if (cmpInsn instanceof JumpInsnNode jmp && jmp.getOpcode() == IF_ICMPLE) {
                        min.name = "oalgo$isQueueLargerThan";
                        min.desc = "(I)Z";
                        // Move call after limitInsn so stack is (Executor, int)
                        m.instructions.remove(min);
                        m.instructions.insert(limitInsn, min);
                        jmp.setOpcode(IFEQ);
                        patched++;
                    } else {
                        throw new IllegalStateException("Unexpected pattern after getQueueSize in " + target[0]);
                    }
                }
                insn = next;
            }
        }
        if (patched != 2) {
            throw new IllegalStateException("Expected 2 getQueueSize threshold replacements in ThreadPoolUtil, got " + patched);
        }
        addMarker(cn, MARKER);
        verifyAndWrite(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 6. RateLimitedThreadPoolExecutor.oalgo$afterExecuteImpl
    // -------------------------------------------------------------------------
    private static int patchRateLimitedExecutor(Path dir, boolean apply) throws Exception {
        String rel = "com/seibel/distanthorizons/core/util/threading/RateLimitedThreadPoolExecutor.class";
        String owner = "com/seibel/distanthorizons/core/util/threading/RateLimitedThreadPoolExecutor";
        Path p = dir.resolve(rel);
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        MethodNode m = findMethod(cn, "oalgo$afterExecuteImpl", "(Ljava/lang/Runnable;Ljava/lang/Throwable;)V");
        clearMethod(m);
        {
            InsnList il = m.instructions;
            LabelNode lTry = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lRet = new LabelNode();
            LabelNode lCheck = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/ThreadPoolExecutor", "afterExecute", "(Ljava/lang/Runnable;Ljava/lang/Throwable;)V", false));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "runTimeRatioConfig", "Lcom/seibel/distanthorizons/core/config/types/ConfigEntry;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "com/seibel/distanthorizons/core/config/types/ConfigEntry", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Double"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
            il.add(new VarInsnNode(DSTORE, 3)); // ratio (3,4)

            // if (ratio >= 1.0 || ratio <= 0.0 || Double.isNaN(ratio)) return;
            il.add(new VarInsnNode(DLOAD, 3));
            il.add(new InsnNode(DCONST_1));
            il.add(new InsnNode(DCMPL));
            il.add(new JumpInsnNode(IFGE, lRet));
            il.add(new VarInsnNode(DLOAD, 3));
            il.add(new InsnNode(DCONST_0));
            il.add(new InsnNode(DCMPG));
            il.add(new JumpInsnNode(IFLE, lRet));
            il.add(new VarInsnNode(DLOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "isNaN", "(D)Z", false));
            il.add(new JumpInsnNode(IFEQ, lCheck));
            il.add(lRet);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, "java/lang/Runnable", "java/lang/Throwable", DOUBLE}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));

            il.add(lCheck);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, "java/lang/Runnable", "java/lang/Throwable", DOUBLE}, 0, new Object[]{}));
            il.add(lTry);
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "nanoTime", "()J", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "runStartTime", "Ljava/lang/ThreadLocal;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Long"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
            il.add(new InsnNode(LSUB));
            il.add(new VarInsnNode(LSTORE, 5)); // elapsed (5,6)
            il.add(new FieldInsnNode(GETSTATIC, "java/util/concurrent/TimeUnit", "NANOSECONDS", "Ljava/util/concurrent/TimeUnit;"));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new InsnNode(L2D));
            il.add(new VarInsnNode(DLOAD, 3));
            il.add(new InsnNode(DDIV));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new InsnNode(L2D));
            il.add(new InsnNode(DSUB));
            il.add(new InsnNode(D2L));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/TimeUnit", "toMillis", "(J)J", false));
            il.add(new VarInsnNode(LSTORE, 7)); // sleepMs (7,8)
            il.add(new VarInsnNode(LLOAD, 7));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFLE, lEnd));
            il.add(new VarInsnNode(LLOAD, 7));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Thread", "sleep", "(J)V", false));
            il.add(lEnd);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, "java/lang/Runnable", "java/lang/Throwable", DOUBLE}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, "java/lang/Runnable", "java/lang/Throwable", DOUBLE}, 1, new Object[]{"java/lang/InterruptedException"}));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/InterruptedException"));
        }

        addMarker(cn, MARKER);
        verifyAndWrite(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 7. DhLightingEngine.lightChunk: replace HashSet(9)+9x new DhChunkPos with 9-bit int mask
    // -------------------------------------------------------------------------
    private static int patchDhLightingEngine(Path dir, boolean apply) throws Exception {
        String rel = "com/seibel/distanthorizons/core/generation/DhLightingEngine.class";
        String owner = "com/seibel/distanthorizons/core/generation/DhLightingEngine";
        String posOwner = "com/seibel/distanthorizons/core/pos/DhChunkPos";
        String posDesc = "L" + posOwner + ";";
        Path p = dir.resolve(rel);
        ClassNode cn = readClass(p);
        if (hasMethod(cn, "oalgo$neighborBit", "(" + posDesc + posDesc + ")I")) return 0;
        if (!apply) return 1;

        // Helper: returns 1 << ((dx+1)*3 + (dz+1)) if |dx|<=1 && |dz|<=1, else 0
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$neighborBit", "(" + posDesc + posDesc + ")I", null, null);
        {
            InsnList il = helper.instructions;
            LabelNode lOut = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, posOwner, "getX", "()I", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, posOwner, "getX", "()I", false));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 2)); // dx
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ICONST_M1));
            il.add(new JumpInsnNode(IF_ICMPLT, lOut));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPGT, lOut));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, posOwner, "getZ", "()I", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, posOwner, "getZ", "()I", false));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 3)); // dz
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_M1));
            il.add(new JumpInsnNode(IF_ICMPLT, lOut));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPGT, lOut));

            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(ICONST_3));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(ISHL));
            il.add(new InsnNode(IRETURN));

            il.add(lOut);
            il.add(new FrameNode(F_FULL, 2, new Object[]{posOwner, posOwner}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(helper);

        MethodNode lc = findMethod(cn, "lightChunk", "(Lcom/seibel/distanthorizons/core/wrapperInterfaces/chunk/IChunkWrapper;Ljava/util/ArrayList;IZZ)I");
        // Locate exact anchors:
        //  (a) NEW java/util/HashSet ... ASTORE 11 ... up to (before) ICONST_0; ISTORE 12 (start of outer loop)
        //  (b) ALOAD 11; ... HashSet.contains(...) ... IFEQ L_skip; ALOAD 11; ... HashSet.remove(...) ... POP
        //  (c) ALOAD 11; HashSet.isEmpty()Z
        AbstractInsnNode hsNew = null;
        AbstractInsnNode hsInitEnd = null;
        AbstractInsnNode containsLoad = null;
        AbstractInsnNode removePop = null;
        JumpInsnNode containsIfeq = null;
        AbstractInsnNode isEmptyLoad = null;
        MethodInsnNode isEmptyCall = null;

        for (AbstractInsnNode n = lc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (hsNew == null && n instanceof TypeInsnNode tn && tn.getOpcode() == NEW && tn.desc.equals("java/util/HashSet")) {
                hsNew = n;
            } else if (hsNew != null && hsInitEnd == null && n instanceof VarInsnNode vn && vn.getOpcode() == ISTORE && vn.var == 12) {
                // Find the ICONST_0 just before ISTORE 12
                AbstractInsnNode prev = vn.getPrevious();
                if (prev != null && prev.getOpcode() == ICONST_0) {
                    hsInitEnd = prev;
                }
            } else if (containsLoad == null && n instanceof MethodInsnNode mn
                && mn.owner.equals("java/util/HashSet") && mn.name.equals("contains")) {
                // Walk backwards to ALOAD 11
                AbstractInsnNode b = mn.getPrevious();
                while (b != null && !(b instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 11)) {
                    b = b.getPrevious();
                }
                containsLoad = b;
                containsIfeq = (JumpInsnNode) mn.getNext();
            } else if (containsIfeq != null && removePop == null && n instanceof MethodInsnNode mn
                && mn.owner.equals("java/util/HashSet") && mn.name.equals("remove")) {
                removePop = mn.getNext(); // POP
            } else if (n instanceof MethodInsnNode mn
                && mn.owner.equals("java/util/HashSet") && mn.name.equals("isEmpty")) {
                isEmptyCall = mn;
                isEmptyLoad = mn.getPrevious(); // ALOAD 11
            }
        }
        if (hsNew == null || hsInitEnd == null || containsLoad == null || containsIfeq == null
            || removePop == null || isEmptyLoad == null || isEmptyCall == null) {
            throw new IllegalStateException("DhLightingEngine.lightChunk anchors not found");
        }

        // Replace (a): replace [hsNew .. hsInitEnd) with SIPUSH 511; ISTORE 11
        {
            InsnList rep = new InsnList();
            rep.add(new IntInsnNode(SIPUSH, 511));
            rep.add(new VarInsnNode(ISTORE, 11));
            AbstractInsnNode cur = hsNew;
            while (cur != hsInitEnd) {
                AbstractInsnNode nxt = cur.getNext();
                lc.instructions.remove(cur);
                cur = nxt;
            }
            lc.instructions.insertBefore(hsInitEnd, rep);
        }

        // Replace (b): replace [containsLoad .. removePop] with bitmask check & clear
        {
            LabelNode lSkip = containsIfeq.label;
            InsnList rep = new InsnList();
            // Store neighbor bitmask in local 14 (free before PRIMARY_BLOCK_POS_REF)
            rep.add(new VarInsnNode(ALOAD, 6));
            rep.add(new VarInsnNode(ALOAD, 13));
            rep.add(new MethodInsnNode(INVOKEINTERFACE, "com/seibel/distanthorizons/core/wrapperInterfaces/chunk/IChunkWrapper", "getChunkPos", "()" + posDesc, true));
            rep.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$neighborBit", "(" + posDesc + posDesc + ")I", false));
            rep.add(new InsnNode(DUP));
            rep.add(new VarInsnNode(ISTORE, 14));
            rep.add(new VarInsnNode(ILOAD, 11));
            rep.add(new InsnNode(IAND));
            rep.add(new JumpInsnNode(IFEQ, lSkip));
            rep.add(new VarInsnNode(ILOAD, 11));
            rep.add(new VarInsnNode(ILOAD, 14));
            rep.add(new InsnNode(ICONST_M1));
            rep.add(new InsnNode(IXOR));
            rep.add(new InsnNode(IAND));
            rep.add(new VarInsnNode(ISTORE, 11));

            AbstractInsnNode stop = removePop.getNext();
            AbstractInsnNode cur = containsLoad;
            while (cur != stop) {
                AbstractInsnNode nxt = cur.getNext();
                lc.instructions.remove(cur);
                cur = nxt;
            }
            lc.instructions.insertBefore(stop, rep);
        }

        // Replace (c): ALOAD 11; HashSet.isEmpty()Z (followed by IFEQ) -> ILOAD 11; IFNE (wait: isEmpty()==true means mask==0, so swap IFEQ -> IFNE!)
        {
            JumpInsnNode afterIsEmpty = (JumpInsnNode) isEmptyCall.getNext();
            if (afterIsEmpty == null || afterIsEmpty.getOpcode() != IFEQ) {
                throw new IllegalStateException("Expected IFEQ after HashSet.isEmpty()");
            }
            lc.instructions.set(isEmptyLoad, new VarInsnNode(ILOAD, 11));
            lc.instructions.remove(isEmptyCall);
            afterIsEmpty.setOpcode(IFNE); // if (mask != 0) skip break
        }

        // Update the first FrameNode after ISTORE 12 (was F_APPEND relying on removed F_FULL inside HashSet loop)
        // to an explicit F_FULL, AND update all F_FULL FrameNodes referencing java/util/HashSet in local[11] -> INTEGER.
        boolean firstAfterInit = false;
        int framesUpdated = 0;
        for (AbstractInsnNode n = hsInitEnd; n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                if (!firstAfterInit) {
                    firstAfterInit = true;
                    Object[] full13 = new Object[]{
                        owner,
                        "com/seibel/distanthorizons/core/wrapperInterfaces/chunk/IChunkWrapper",
                        "java/util/ArrayList",
                        INTEGER,
                        INTEGER,
                        INTEGER,
                        posOwner,
                        "com/seibel/distanthorizons/core/generation/AdjacentChunkHolder",
                        INTEGER,
                        "com/seibel/distanthorizons/core/generation/DhLightingEngine$StableLightPosStack",
                        "com/seibel/distanthorizons/core/generation/DhLightingEngine$StableLightPosStack",
                        INTEGER,
                        INTEGER
                    };
                    fn.type = F_FULL;
                    fn.local = new ArrayList<>(Arrays.asList(full13));
                    fn.stack = new ArrayList<>();
                    framesUpdated++;
                } else if (fn.local != null && fn.local.size() > 11
                    && "java/util/HashSet".equals(fn.local.get(11))) {
                    fn.local.set(11, INTEGER);
                    framesUpdated++;
                }
            }
        }
        if (framesUpdated < 1) {
            throw new IllegalStateException("Expected >=1 FrameNode updated in lightChunk");
        }

        verifyAndWrite(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 8. ChunkWrapper.createDhHeightMaps: cache LevelChunkSection per 16-block Y band
    // -------------------------------------------------------------------------
    private static int patchChunkWrapper(Path dir, boolean apply) throws Exception {
        String rel = "com/seibel/distanthorizons/common/wrappers/chunk/ChunkWrapper.class";
        String owner = "com/seibel/distanthorizons/common/wrappers/chunk/ChunkWrapper";
        String secOwner = "net/minecraft/world/level/chunk/LevelChunkSection";
        String secArrDesc = "[L" + secOwner + ";";
        String bsOwner = "net/minecraft/world/level/block/state/BlockState";
        String bswOwner = "com/seibel/distanthorizons/common/wrappers/block/BlockStateWrapper";
        String lvlDesc = "Lcom/seibel/distanthorizons/core/wrapperInterfaces/world/ILevelWrapper;";
        Path p = dir.resolve(rel);
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        MethodNode m = findMethod(cn, "createDhHeightMaps", "()V");
        clearMethod(m);
        {
            InsnList il = m.instructions;
            LabelNode lSkipWarn = new LabelNode();
            LabelNode lXLoop = new LabelNode();
            LabelNode lZLoop = new LabelNode();
            LabelNode lYLoop = new LabelNode();
            LabelNode lSameSec = new LabelNode();
            LabelNode lHaveSec = new LabelNode();
            LabelNode lEmptySec = new LabelNode();
            LabelNode lCheckSolid = new LabelNode();
            LabelNode lCheckOpac = new LabelNode();
            LabelNode lYDec = new LabelNode();
            LabelNode lStore = new LabelNode();
            LabelNode lZNext = new LabelNode();
            LabelNode lXNext = new LabelNode();
            LabelNode lDone = new LabelNode();

            // Preserve original one-time thread warning
            il.add(new FieldInsnNode(GETSTATIC, owner, "heightmapThreadWarningLogged", "Z"));
            il.add(new JumpInsnNode(IFNE, lSkipWarn));
            il.add(new MethodInsnNode(INVOKESTATIC, "com/seibel/distanthorizons/api/DhApi", "isDhThread", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lSkipWarn));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, owner, "heightmapThreadWarningLogged", "Z"));
            il.add(new FieldInsnNode(GETSTATIC, owner, "LOGGER", "Lcom/seibel/distanthorizons/core/logging/DhLogger;"));
            il.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
            il.add(new LdcInsnNode("DH heightmaps should only be created on DH threads, current thread: ["));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Thread", "getName", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode("]."));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "com/seibel/distanthorizons/core/logging/DhLogger", "warn", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));

            il.add(lSkipWarn);
            il.add(new FrameNode(F_FULL, 1, new Object[]{owner}, 0, new Object[]{}));
            for (String fn : new String[]{"solidHeightMap", "lightBlockingHeightMap", "nonAirHeightMap"}) {
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new IntInsnNode(BIPUSH, 16));
                il.add(new IntInsnNode(BIPUSH, 16));
                il.add(new MultiANewArrayInsnNode("[[I", 2));
                il.add(new FieldInsnNode(PUTFIELD, owner, fn, "[[I"));
            }

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "chunk", "Lnet/minecraft/world/level/chunk/ChunkAccess;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/chunk/ChunkAccess", "getSections", "()" + secArrDesc, false));
            il.add(new VarInsnNode(ASTORE, 1)); // sections
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "getMinNonEmptyHeight", "()I", false));
            il.add(new VarInsnNode(ISTORE, 2)); // minH
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "getMaxNonEmptyHeight", "()I", false));
            il.add(new VarInsnNode(ISTORE, 3)); // maxH
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "chunk", "Lnet/minecraft/world/level/chunk/ChunkAccess;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/chunk/ChunkAccess", "getMinY", "()I", false));
            il.add(new VarInsnNode(ISTORE, 4)); // minY

            // Locals: 0=this, 1=sections, 2=minH, 3=maxH, 4=minY, 5=x, 6=z, 7=solid, 8=light, 9=nonAir, 10=y, 11=lastBs, 12=lastBsw, 13=lastSecIdx, 14=cachedSec, 15=secIdx, 16=bs
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 5)); // x
            il.add(lXLoop);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, secArrDesc, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 6)); // z
            il.add(lZLoop);
            il.add(new FrameNode(F_FULL, 7, new Object[]{owner, secArrDesc, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new JumpInsnNode(IF_ICMPGE, lXNext));

            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ISTORE, 7)); // solid
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ISTORE, 8)); // light
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ISTORE, 9)); // nonAir
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ISTORE, 10)); // y
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 11)); // lastBs
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 12)); // lastBsw
            il.add(new LdcInsnNode(Integer.valueOf(Integer.MIN_VALUE)));
            il.add(new VarInsnNode(ISTORE, 13)); // lastSecIdx
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 14)); // cachedSec

            Object[] yFrameLocals = new Object[]{owner, secArrDesc, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, bsOwner, bswOwner, INTEGER, secOwner};
            il.add(lYLoop);
            il.add(new FrameNode(F_FULL, 15, yFrameLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPLE, lStore));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPEQ, lSameSec));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPNE, lStore));

            il.add(lSameSec);
            il.add(new FrameNode(F_FULL, 15, yFrameLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(ISHR));
            il.add(new VarInsnNode(ISTORE, 15)); // secIdx
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new JumpInsnNode(IFLT, lStore));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lYDec));

            // Only fetch & check hasOnlyAir() when crossing a 16-block section boundary!
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new JumpInsnNode(IF_ICMPEQ, lHaveSec));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new VarInsnNode(ISTORE, 13));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 14));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new JumpInsnNode(IFNULL, lEmptySec));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, secOwner, "hasOnlyAir", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lHaveSec));
            il.add(lEmptySec);
            il.add(new FrameNode(F_FULL, 16, new Object[]{owner, secArrDesc, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, bsOwner, bswOwner, INTEGER, secOwner, INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 14));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(ISHL));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 10));
            il.add(new JumpInsnNode(GOTO, lYLoop));

            il.add(lHaveSec);
            il.add(new FrameNode(F_FULL, 16, new Object[]{owner, secArrDesc, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, bsOwner, bswOwner, INTEGER, secOwner, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new JumpInsnNode(IFNULL, lEmptySec));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new IntInsnNode(BIPUSH, 15));
            il.add(new InsnNode(IAND));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, secOwner, "getBlockState", "(III)L" + bsOwner + ";", false));
            il.add(new VarInsnNode(ASTORE, 16)); // bs
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new JumpInsnNode(IFNULL, lYDec));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bsOwner, "isAir", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lYDec));

            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new VarInsnNode(ILOAD, 2));
            LabelNode lNonAirSet = new LabelNode();
            il.add(new JumpInsnNode(IF_ICMPNE, lNonAirSet));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ISTORE, 9));
            il.add(lNonAirSet);
            il.add(new FrameNode(F_FULL, 17, new Object[]{owner, secArrDesc, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, bsOwner, bswOwner, INTEGER, secOwner, INTEGER, bsOwner}, 0, new Object[]{}));

            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new JumpInsnNode(IF_ACMPEQ, lCheckSolid));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "wrappedLevel", lvlDesc));
            il.add(new MethodInsnNode(INVOKESTATIC, bswOwner, "fromBlockState", "(L" + bsOwner + ";" + lvlDesc + ")L" + bswOwner + ";", false));
            il.add(new VarInsnNode(ASTORE, 12));

            il.add(lCheckSolid);
            il.add(new FrameNode(F_FULL, 17, new Object[]{owner, secArrDesc, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, bsOwner, bswOwner, INTEGER, secOwner, INTEGER, bsOwner}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPNE, lCheckOpac));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bswOwner, "isSolid", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lCheckOpac));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ISTORE, 7));

            il.add(lCheckOpac);
            il.add(new FrameNode(F_FULL, 17, new Object[]{owner, secArrDesc, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, bsOwner, bswOwner, INTEGER, secOwner, INTEGER, bsOwner}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPNE, lYDec));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bswOwner, "getOpacity", "()I", false));
            il.add(new JumpInsnNode(IFEQ, lYDec));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ISTORE, 8));

            il.add(lYDec);
            il.add(new FrameNode(F_FULL, 15, yFrameLocals, 0, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(10, -1));
            il.add(new JumpInsnNode(GOTO, lYLoop));

            il.add(lStore);
            il.add(new FrameNode(F_FULL, 15, yFrameLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "solidHeightMap", "[[I"));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(IASTORE));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "lightBlockingHeightMap", "[[I"));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(IASTORE));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "nonAirHeightMap", "[[I"));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new InsnNode(IASTORE));

            il.add(lZNext);
            il.add(new org.objectweb.asm.tree.IincInsnNode(6, 1));
            il.add(new JumpInsnNode(GOTO, lZLoop));

            il.add(lXNext);
            il.add(new FrameNode(F_FULL, 7, new Object[]{owner, secArrDesc, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(5, 1));
            il.add(new JumpInsnNode(GOTO, lXLoop));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, secArrDesc, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
        }

        addMarker(cn, MARKER);
        verifyAndWrite(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 9. PhantomArrayListPool: guard recalculateSizeForDebugging() behind F3 flags
    // -------------------------------------------------------------------------
    private static int patchPhantomArrayListPool(Path dir, boolean apply) throws Exception {
        String rel = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListPool.class";
        String owner = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListPool";
        String f3 = "com/seibel/distanthorizons/core/config/Config$Client$Advanced$Debugging$F3Screen";
        Path p = dir.resolve(rel);
        ClassNode cn = readClass(p);
        if (hasMethod(cn, "oalgo$maybeRecalcDebug", "(L" + owner + ";)V")) return 0;
        if (!apply) return 1;

        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$maybeRecalcDebug", "(L" + owner + ";)V", null, null);
        {
            InsnList il = helper.instructions;
            LabelNode lRun = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, f3, "showCombinedObjectPools", "Lcom/seibel/distanthorizons/core/config/types/ConfigEntry;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "com/seibel/distanthorizons/core/config/types/ConfigEntry", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lRun));
            il.add(new FieldInsnNode(GETSTATIC, f3, "showSeparatedObjectPools", "Lcom/seibel/distanthorizons/core/config/types/ConfigEntry;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "com/seibel/distanthorizons/core/config/types/ConfigEntry", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lRun));
            il.add(new InsnNode(RETURN));
            il.add(lRun);
            il.add(new FrameNode(F_FULL, 1, new Object[]{owner}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "recalculateSizeForDebugging", "()V", false));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(helper);

        MethodNode loop = findMethod(cn, "runPhantomReferenceCleanupLoop", "()V");
        int hits = 0;
        for (AbstractInsnNode n = loop.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mn && mn.getOpcode() == INVOKEVIRTUAL
                && mn.owner.equals(owner) && mn.name.equals("recalculateSizeForDebugging") && mn.desc.equals("()V")) {
                mn.setOpcode(INVOKESTATIC);
                mn.name = "oalgo$maybeRecalcDebug";
                mn.desc = "(L" + owner + ";)V";
                hits++;
            }
        }
        if (hits != 1) {
            throw new IllegalStateException("Expected 1 recalculateSizeForDebugging call in cleanup loop, got " + hits);
        }
        verifyAndWrite(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 10. AbstractDhRepo.close: wait for openClosables once per repo instead of per thread
    // -------------------------------------------------------------------------
    private static int patchAbstractDhRepo(Path dir, boolean apply) throws Exception {
        String rel = "com/seibel/distanthorizons/core/sql/repo/AbstractDhRepo.class";
        String owner = "com/seibel/distanthorizons/core/sql/repo/AbstractDhRepo";
        Path p = dir.resolve(rel);
        ClassNode cn = readClass(p);
        if (hasMethod(cn, "oalgo$waitOpenClosables", "()V")) return 0;
        if (!apply) return 1;

        MethodNode waiter = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$waitOpenClosables", "()V", null, null);
        {
            InsnList il = waiter.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lTry = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lRet = new LabelNode();
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 1));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "openClosables", "Ljava/util/Set;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
            il.add(new JumpInsnNode(IFEQ, lRet));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new IntInsnNode(BIPUSH, 10));
            il.add(new JumpInsnNode(IF_ICMPGE, lRet));
            il.add(new org.objectweb.asm.tree.IincInsnNode(1, 1));
            il.add(lTry);
            il.add(new LdcInsnNode(Long.valueOf(100L)));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Thread", "sleep", "(J)V", false));
            il.add(lEnd);
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, INTEGER}, 1, new Object[]{"java/lang/InterruptedException"}));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lRet));
            il.add(lRet);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
            waiter.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/InterruptedException"));
        }
        cn.methods.add(waiter);

        MethodNode close = findMethod(cn, "close", "()V");
        // Insert single call right after repoClosedRef.set(true)
        boolean inserted = false;
        int sleepsRemoved = 0;
        for (AbstractInsnNode n = close.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!inserted && n instanceof MethodInsnNode mn && mn.owner.equals("java/util/concurrent/atomic/AtomicBoolean")
                && mn.name.equals("set") && mn.desc.equals("(Z)V")) {
                InsnList call = new InsnList();
                call.add(new VarInsnNode(ALOAD, 0));
                call.add(new MethodInsnNode(INVOKESPECIAL, owner, "oalgo$waitOpenClosables", "()V", false));
                close.instructions.insert(n, call);
                inserted = true;
            } else if (n instanceof MethodInsnNode mn && mn.owner.equals("java/lang/Thread")
                && mn.name.equals("sleep") && mn.desc.equals("(J)V")) {
                // Replace inner Thread.sleep(100L) with POP2 (preserves all frames & exception blocks!)
                close.instructions.set(n, new InsnNode(POP2));
                sleepsRemoved++;
            }
        }
        if (!inserted || sleepsRemoved != 1) {
            throw new IllegalStateException("AbstractDhRepo.close anchors mismatch: inserted=" + inserted + " sleeps=" + sleepsRemoved);
        }
        verifyAndWrite(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 11. AbstractDhMixinPlugin.isNeoforge: set firstRun = true
    // -------------------------------------------------------------------------
    private static int patchAbstractDhMixinPlugin(Path dir, boolean apply) throws Exception {
        String rel = "com/seibel/distanthorizons/common/commonMixins/AbstractDhMixinPlugin.class";
        String owner = "com/seibel/distanthorizons/common/commonMixins/AbstractDhMixinPlugin";
        Path p = dir.resolve(rel);
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        MethodNode m = findMethod(cn, "isNeoforge", "()Z");
        clearMethod(m);
        {
            InsnList il = m.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lTry = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "firstRun", "Z"));
            il.add(new JumpInsnNode(IFNE, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTFIELD, owner, "firstRun", "Z"));
            il.add(lTry);
            il.add(new LdcInsnNode("net.neoforged.fml.common.Mod"));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTFIELD, owner, "isNeoforgeMixinFile", "Z"));
            il.add(lEnd);
            il.add(new JumpInsnNode(GOTO, lRet));
            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 1, new Object[]{owner}, 1, new Object[]{"java/lang/ClassNotFoundException"}));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTFIELD, owner, "isNeoforgeMixinFile", "Z"));
            il.add(lRet);
            il.add(new FrameNode(F_FULL, 1, new Object[]{owner}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "isNeoforgeMixinFile", "Z"));
            il.add(new InsnNode(IRETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/ClassNotFoundException"));
        }

        addMarker(cn, MARKER);
        verifyAndWrite(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 12. SeedGen ReloadCoalesceMixin.seedgen$releaseReloads enabled guard
    // -------------------------------------------------------------------------
    private static int patchReloadCoalesceMixin(Path dir, boolean apply) throws Exception {
        String rel = "mobius/seedrenderer/mixin/dh/ReloadCoalesceMixin.class";
        String owner = "mobius/seedrenderer/mixin/dh/ReloadCoalesceMixin";
        String ciDesc = "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
        String implName = "oalgo$seedgen$releaseReloadsImpl";
        Path p = dir.resolve(rel);
        ClassNode cn = readClass(p);
        if (hasMethod(cn, implName, ciDesc)) return 0;
        if (!apply) return 1;

        MethodNode orig = findMethod(cn, "seedgen$releaseReloads", ciDesc);
        // Rename original untouched (preserves all annotations/frames without editing them!)
        List<?> visAnns = orig.visibleAnnotations;
        List<?> invisAnns = orig.invisibleAnnotations;
        orig.name = implName;
        orig.access = ACC_PRIVATE | ACC_SYNTHETIC;
        orig.visibleAnnotations = null;
        orig.invisibleAnnotations = null;

        MethodNode wrap = new MethodNode(ACC_PRIVATE, "seedgen$releaseReloads", ciDesc, null, null);
        wrap.visibleAnnotations = (List) visAnns;
        wrap.invisibleAnnotations = (List) invisAnns;
        {
            InsnList il = wrap.instructions;
            LabelNode lGo = new LabelNode();
            il.add(new MethodInsnNode(INVOKESTATIC, "mobius/seedrenderer/config/SeedGenConfig", "get", "()Lmobius/seedrenderer/config/SeedGenConfig;", false));
            il.add(new FieldInsnNode(GETFIELD, "mobius/seedrenderer/config/SeedGenConfig", "enabled", "Z"));
            il.add(new JumpInsnNode(IFNE, lGo));
            il.add(new InsnNode(RETURN));
            il.add(lGo);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, owner, implName, ciDesc, false));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(wrap);
        verifyAndWrite(p, cn);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 13. SeedGen ReloadCoalescer.flush: lazy LongOpenHashSet + nextLong()
    // -------------------------------------------------------------------------
    private static int patchReloadCoalescer(Path dir, boolean apply) throws Exception {
        String rel = "mobius/seedrenderer/dh/ReloadCoalescer.class";
        String owner = "mobius/seedrenderer/dh/ReloadCoalescer";
        String mapDesc = "Lit/unimi/dsi/fastutil/longs/Long2LongOpenHashMap;";
        String mapOwner = "it/unimi/dsi/fastutil/longs/Long2LongOpenHashMap";
        String setOwner = "it/unimi/dsi/fastutil/longs/LongOpenHashSet";
        Path p = dir.resolve(rel);
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        MethodNode m = findMethod(cn, "flush", "(Ljava/util/function/LongConsumer;)V");
        clearMethod(m);
        {
            InsnList il = m.instructions;
            LabelNode lTry = new LabelNode();
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lReady = new LabelNode();
            LabelNode lSkip = new LabelNode();
            LabelNode lAfterSync = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lHaveReady = new LabelNode();
            LabelNode lFlushLoop = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 1)); // ready = null (lazy!)
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
            il.add(new VarInsnNode(LSTORE, 2)); // now (2,3)
            il.add(new FieldInsnNode(GETSTATIC, owner, "RELEASE_AT", mapDesc));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 4)); // lock
            il.add(new InsnNode(MONITORENTER));

            il.add(lTry);
            il.add(new FieldInsnNode(GETSTATIC, owner, "RELEASE_AT", mapDesc));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, mapOwner, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lNonEmpty));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new InsnNode(RETURN));

            il.add(lNonEmpty);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/function/LongConsumer", setOwner, LONG, "java/lang/Object"}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, owner, "RELEASE_AT", mapDesc));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, mapOwner, "long2LongEntrySet", "()Lit/unimi/dsi/fastutil/longs/Long2LongMap$FastEntrySet;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2LongMap$FastEntrySet", "iterator", "()Lit/unimi/dsi/fastutil/objects/ObjectIterator;", true));
            il.add(new VarInsnNode(ASTORE, 5));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/function/LongConsumer", setOwner, LONG, "java/lang/Object", "it/unimi/dsi/fastutil/objects/ObjectIterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/ObjectIterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lAfterSync));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/ObjectIterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "it/unimi/dsi/fastutil/longs/Long2LongMap$Entry"));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2LongMap$Entry", "getLongKey", "()J", true));
            il.add(new VarInsnNode(LSTORE, 7)); // pos (7,8)

            il.add(new VarInsnNode(LLOAD, 2));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2LongMap$Entry", "getLongValue", "()J", true));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFGE, lReady));

            il.add(new VarInsnNode(LLOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, owner, "DEADLINE", mapDesc));
            il.add(new VarInsnNode(LLOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, mapOwner, "get", "(J)J", false));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFLT, lSkip));

            il.add(lReady);
            il.add(new FrameNode(F_FULL, 7, new Object[]{"java/util/function/LongConsumer", setOwner, LONG, "java/lang/Object", "it/unimi/dsi/fastutil/objects/ObjectIterator", "it/unimi/dsi/fastutil/longs/Long2LongMap$Entry", LONG}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            LabelNode lAllocated = new LabelNode();
            il.add(new JumpInsnNode(IFNONNULL, lAllocated));
            il.add(new TypeInsnNode(NEW, setOwner));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, setOwner, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(lAllocated);
            il.add(new FrameNode(F_FULL, 7, new Object[]{"java/util/function/LongConsumer", setOwner, LONG, "java/lang/Object", "it/unimi/dsi/fastutil/objects/ObjectIterator", "it/unimi/dsi/fastutil/longs/Long2LongMap$Entry", LONG}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(LLOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, setOwner, "add", "(J)Z", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/ObjectIterator", "remove", "()V", true));
            il.add(new FieldInsnNode(GETSTATIC, owner, "DEADLINE", mapDesc));
            il.add(new VarInsnNode(LLOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, mapOwner, "remove", "(J)J", false));
            il.add(new InsnNode(POP2));

            il.add(lSkip);
            il.add(new FrameNode(F_FULL, 7, new Object[]{"java/util/function/LongConsumer", setOwner, LONG, "java/lang/Object", "it/unimi/dsi/fastutil/objects/ObjectIterator", "it/unimi/dsi/fastutil/longs/Long2LongMap$Entry", LONG}, 0, new Object[]{}));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lAfterSync);
            il.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/function/LongConsumer", setOwner, LONG, "java/lang/Object", "it/unimi/dsi/fastutil/objects/ObjectIterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new JumpInsnNode(GOTO, lHaveReady));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/function/LongConsumer", setOwner, LONG, "java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new InsnNode(ATHROW));

            il.add(lHaveReady);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/function/LongConsumer", setOwner, LONG, "java/lang/Object"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lDone));
            il.add(new InsnNode(RETURN));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/function/LongConsumer", setOwner, LONG, "java/lang/Object"}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, owner, "RELEASED", "Ljava/util/concurrent/atomic/AtomicLong;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, setOwner, "size", "()I", false));
            il.add(new InsnNode(I2L));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicLong", "addAndGet", "(J)J", false));
            il.add(new InsnNode(POP2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, setOwner, "iterator", "()Lit/unimi/dsi/fastutil/longs/LongIterator;", false));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(lFlushLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/function/LongConsumer", setOwner, LONG, "it/unimi/dsi/fastutil/longs/LongIterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/LongIterator", "hasNext", "()Z", true));
            LabelNode lExit = new LabelNode();
            il.add(new JumpInsnNode(IFEQ, lExit));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 4));
            // Zero-boxing primitive nextLong()!
            il.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/LongIterator", "nextLong", "()J", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/LongConsumer", "accept", "(J)V", true));
            il.add(new JumpInsnNode(GOTO, lFlushLoop));

            il.add(lExit);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/function/LongConsumer", setOwner, LONG, "it/unimi/dsi/fastutil/longs/LongIterator"}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lAfterSync, lCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lHaveReady, lCatch, null));
        }

        addMarker(cn, MARKER);
        verifyAndWrite(p, cn);
        return 1;
    }
}
"""


def _compile_patcher(tmp_dir: pathlib.Path, asm_dir: str | None) -> tuple[str, str]:
    javac, java = find_java_tools()
    asm_jars = [str(j) for j in find_asm_jars(asm_dir)]
    cp = os_pathsep_join(asm_jars)
    src = tmp_dir / "OptDhPatcher.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    proc = subprocess.run(
        [javac, "-encoding", "UTF-8", "-cp", cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java, os_pathsep_join([str(tmp_dir), *asm_jars])


def os_pathsep_join(parts: list[str]) -> str:
    import os
    return os.pathsep.join(parts)


def _rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            entries: dict[str, tuple[zipfile.ZipInfo, bytes]] = {}
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in entries:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                entries[info.filename] = (info, data)
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for name in sorted(entries.keys()):
                info, data = entries[name]
                out_info = zipfile.ZipInfo(name, date_time=ZIP_DT)
                out_info.external_attr = info.external_attr
                out_info.create_system = 0
                out_info.extra = b""
                fn_low = name.lower()
                if info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")):
                    out_info.compress_type = zipfile.ZIP_STORED
                elif info.compress_type == zipfile.ZIP_STORED:
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _find_target_jars(targets: list[str]) -> list[tuple[str, pathlib.Path]]:
    found: list[tuple[str, pathlib.Path]] = []
    seen: set[pathlib.Path] = set()
    for t in targets:
        p = pathlib.Path(t)
        cands = sorted(p.glob("*.jar")) if p.is_dir() else [p]
        for c in cands:
            if not c.is_file():
                continue
            rp = c.resolve()
            if rp in seen:
                continue
            if c.name.startswith(DH_PREFIX):
                seen.add(rp)
                found.append(("dh", c))
            elif c.name.startswith(SG_PREFIX):
                seen.add(rp)
                found.append(("sg", c))
    return found


def _process_jar(
    suite: str,
    jar_path: pathlib.Path,
    apply: bool,
    java_exe: str,
    classpath: str,
    work_dir: pathlib.Path,
) -> int:
    classes = DH_CLASSES if suite == "dh" else SG_CLASSES
    extract_dir = work_dir / f"ex_{suite}"
    extract_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for rel in classes:
            out_p = extract_dir / rel
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_bytes(zf.read(rel))

    mode = "apply" if apply else "check"
    proc = subprocess.run(
        [java_exe, "-cp", classpath, "OptDhPatcher", suite, mode, str(extract_dir)],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if proc.stdout.strip():
        print(f"[{jar_path.name}] {proc.stdout.strip()}")
    if proc.stderr.strip():
        print(proc.stderr.strip(), file=sys.stderr)

    if not apply:
        if proc.returncode == 0:
            return 0
        if proc.returncode == 1:
            return 1
        raise RuntimeError(f"Check failed on {jar_path.name} (rc={proc.returncode})")

    if proc.returncode != 0:
        raise RuntimeError(f"Apply failed on {jar_path.name} (rc={proc.returncode})")

    if "APPLIED=0" in proc.stdout:
        print(f"[{jar_path.name}] already patched (no-op)")
        return 0

    replacements: dict[str, bytes] = {}
    for rel in classes:
        replacements[rel] = (extract_dir / rel).read_bytes()

    before = sha256_file(jar_path)
    _rewrite_jar_deterministic(jar_path, replacements)
    after = sha256_file(jar_path)
    print(f"[{jar_path.name}] sha256 {before[:12]} -> {after[:12]}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Optimize DistantHorizons 3.4.1 & SeedGen 0.9.1 bytecode (OW2 ASM 9.x).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if all target jars are patched, 1 otherwise")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently and verify")
    parser.add_argument("--mods", help="Mods directory containing DH / SeedGen jars")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9.x library directory")
    parser.add_argument("targets", nargs="*", help="Optional jar paths or directories")
    args = parser.parse_args()

    raw_targets: list[str] = []
    if args.mods:
        raw_targets.append(args.mods)
    raw_targets.extend(args.targets)
    if not raw_targets:
        print("ERROR: specify --mods <dir> or jar/dir targets", file=sys.stderr)
        return 2

    jars = _find_target_jars(raw_targets)
    if not jars:
        print("ERROR: no DistantHorizons / DistantHorizonsSeedGen jars found", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="opt_dh_") as td:
        work_dir = pathlib.Path(td)
        java_exe, classpath = _compile_patcher(work_dir, args.asm_dir)
        pending_total = 0
        for suite, jar_path in jars:
            pending_total += _process_jar(suite, jar_path, args.apply, java_exe, classpath, work_dir)
        if args.check:
            return 0 if pending_total == 0 else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
