#!/usr/bin/env python3
"""OalgoCraft s70-dh-2: DistantHorizons 3.4.1 memory, VRAM, SQLite & pool optimizer (MC 26.4 / Java 25).

Deterministic, idempotent `--check` / `--apply` OW2 ASM 9.x patcher for:
  DistantHorizons-3.4.1-26.4-fabric-neoforge.jar

Optimizations (13 classes, ZERO overlap with s70-dh-1 lifecycle or s70-dh-4 Iris/Bliss;
preserves patch_srvhh_08_dh_server_26_4.py and patch_w6_dh_shutdown_26_4.py markers):
  1. ByteBufferCheckoutWrapper:
     Fixes clearAndSetSize() checking `this.size < newSize` instead of
     `this.buffer.capacity() < newSize`, which discarded & reallocated large direct
     ByteBuffers on every size dip/rise. Also reuses bufferSlice without duplicate()
     and shrinks >4 MiB outlier buffers when requested <=2 MiB.
  2. PhantomArrayListPool:
     Bounds SoftReference checkout queue (16 for ByteBuffer-bearing pools with <=4
     buffers per checkout; 64 for primitive-array pools) so off-heap direct buffers
     are not pinned indefinitely by SoftReferences under large heaps.
  3. AbstractDhRepo:
     Lowers per-connection SQLite PRAGMA bounds from 32 MiB cache / 256 MiB mmap /
     temp_store=MEMORY / 32 MiB WAL down to 4 MiB cache / 32 MiB mmap /
     temp_store=DEFAULT / 8 MiB WAL for FullData repos, and 512 KiB cache / 0 mmap /
     2 MiB WAL for tiny metadata repos (BeaconBeam, ChunkHash). Also triggers
     oalgo$pruneDeadConnections() periodically in getConnection() (every 256th lookup
     when >4 connections are open). Keeps srvhh_08 method names & call sites intact.
  4. LodQuadBuilder:
     - Clears clientLevelWrapper = null in close() (stops pinning dead ClientLevel
       in every worker thread's ThreadLocal after dim change/disconnect).
     - Caps bufferQuadCacheList at 4096 quads per thread and clears quad.modelQuad.
     - Reuses per-thread scratch arrays (BufferQuad[], long[], int[]; cap 65536) in
       sortQuads() via LongArrays.radixSortIndirect(perm, keys, 0, n, true).
  5. BlazeVertexBufferWrapper:
     - Nulls vertexGpuBuffer/indexGpuBuffer in close() before decrementing
       BUFFER_COUNT_REF & closing (fixes double-close / counter corruption).
     - Reuses vertexGpuBuffer when byteSize is within [50%, 100%] of existing size().
     - Sizes indexGpuBuffer to remaining() (limit - position) instead of capacity().
     - Exception-safe null-before-create in both upload paths.
  6. BlazeUniformBufferWrapper & 7. BlazeLodUniformBufferWrapper:
     - Null-safe double-close guards on gpuBuffer, bufferSlice, and byteBufferCheckout.
     - Releases the 2 pooled direct ByteBuffers + PhantomReference immediately after
       BlazeLodUniformBufferWrapper's one-shot tryUpload() finishes (thousands of
       idle direct buffers freed across loaded LOD sections).
  8. ColumnRenderView:
     - Calls clear() in close() so pooled views never pin closed ColumnRenderSource
       LongArrayLists, and bounds COLUMN_VIEW_POOL to 512 entries.
  9. ZstdArrayCache & 10. LzmaArrayCache:
     - Removes computeIfAbsent empty-bucket leaks from get/getByteArray/getIntArray.
     - Bounds release/putArray to <=16 size buckets, <=8 entries/bucket, <=4 MiB/entry.
  11. PriorityTaskPicker$Executor:
     - Unregisters numberOfThreads ConfigEntry listener in shutdown()/shutdownNow()
       (fixes permanent leak of 7 executors + PriorityTaskPicker per world reload).
     - Enables 30s keepAliveTime + allowCoreThreadTimeOut(true) so idle DH threads
       exit and release their ThreadLocals & SQLite connections.
  12. ThreadPoolUtil:
     - Shuts down previous networkClientHandlerThreadPool on setupThreadPools() re-init.
     - Null-guards shutdownThreadPools() and clears taskPicker reference.
  13. RateLimitedThreadPoolExecutor:
     - Guards oalgo$afterExecuteImpl() against ratio <= 0 / NaN / >= 1 and skips
       redundant Thread.sleep(0) calls.

ASM invariants:
  - ClassReader(..., 0) + ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never
    COMPUTE_FRAMES / EXPAND_FRAMES)
  - Explicit Opcodes.F_FULL FrameNodes verified by CheckClassAdapter + BasicVerifier
  - Binary duplicate (name, desc) member check
  - Strips .SF/.RSA/.DSA/.EC signatures; preserves ZIP_STORED on META-INF/jarjar/*.jar
  - Atomic temp-file write + testzip() verification

Usage:
  py -3.14 port/tools/patch_s70_dh_memory_26_4.py --check <jar-or-dir> [--asm-dir <dir>]
  py -3.14 port/tools/patch_s70_dh_memory_26_4.py --apply <jar-or-dir> [--asm-dir <dir>]
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_jars, find_java_tools, is_signature_entry, verify_zip_integrity

DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"
MARKER_FIELD = "oalgo$s70DhMem"

TARGET_CLASSES = (
    "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/ByteBufferCheckoutWrapper.class",
    "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListPool.class",
    "com/seibel/distanthorizons/core/sql/repo/AbstractDhRepo.class",
    "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/LodQuadBuilder.class",
    "com/seibel/distanthorizons/common/render/blaze/wrappers/buffer/BlazeVertexBufferWrapper.class",
    "com/seibel/distanthorizons/common/render/blaze/wrappers/uniform/BlazeUniformBufferWrapper.class",
    "com/seibel/distanthorizons/common/render/blaze/wrappers/uniform/BlazeLodUniformBufferWrapper.class",
    "com/seibel/distanthorizons/core/dataObjects/render/columnViews/ColumnRenderView.class",
    "com/seibel/distanthorizons/core/util/objects/dataStreams/ZstdArrayCache.class",
    "com/seibel/distanthorizons/core/util/objects/dataStreams/LzmaArrayCache.class",
    "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor.class",
    "com/seibel/distanthorizons/core/util/threading/ThreadPoolUtil.class",
    "com/seibel/distanthorizons/core/util/threading/RateLimitedThreadPoolExecutor.class",
)

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchS70DhMemory implements Opcodes {
    static final String MARKER = "oalgo$s70DhMem";

    static final String BYTE_BUF_WRAPPER = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/ByteBufferCheckoutWrapper";
    static final String PHANTOM_POOL = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListPool";
    static final String PHANTOM_CHECKOUT = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListCheckout";
    static final String ABS_REPO = "com/seibel/distanthorizons/core/sql/repo/AbstractDhRepo";
    static final String LOD_QUAD_BUILDER = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/LodQuadBuilder";
    static final String BUFFER_QUAD = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/BufferQuad";
    static final String MERGE_DIR = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/BufferMergeDirectionEnum";
    static final String DH_BLOCK_MODEL_QUAD = "com/seibel/distanthorizons/core/dataObjects/render/textures/DhBlockModelQuad";
    static final String BLAZE_VBO = "com/seibel/distanthorizons/common/render/blaze/wrappers/buffer/BlazeVertexBufferWrapper";
    static final String BLAZE_UBO = "com/seibel/distanthorizons/common/render/blaze/wrappers/uniform/BlazeUniformBufferWrapper";
    static final String BLAZE_LOD_UBO = "com/seibel/distanthorizons/common/render/blaze/wrappers/uniform/BlazeLodUniformBufferWrapper";
    static final String COL_VIEW = "com/seibel/distanthorizons/core/dataObjects/render/columnViews/ColumnRenderView";
    static final String ZSTD_CACHE = "com/seibel/distanthorizons/core/util/objects/dataStreams/ZstdArrayCache";
    static final String LZMA_CACHE = "com/seibel/distanthorizons/core/util/objects/dataStreams/LzmaArrayCache";
    static final String PTP = "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker";
    static final String PTP_EXEC = "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor";
    static final String THREAD_POOL_UTIL = "com/seibel/distanthorizons/core/util/threading/ThreadPoolUtil";
    static final String RATE_LIMITED = "com/seibel/distanthorizons/core/util/threading/RateLimitedThreadPoolExecutor";
    static final String CFG_MULTITHREAD = "com/seibel/distanthorizons/core/config/Config$Common$MultiThreading";
    static final String CFG_ENTRY = "com/seibel/distanthorizons/core/config/types/ConfigEntry";
    static final String CFG_LISTENER = "com/seibel/distanthorizons/core/config/listeners/IConfigListener";
    static final String GPU_BUF = "com/mojang/renderpearl/api/buffers/GpuBuffer";
    static final String GPU_SLICE = "com/mojang/renderpearl/api/buffers/GpuBufferSlice";
    static final String GPU_DEV = "com/mojang/renderpearl/api/device/GpuDevice";
    static final String CMD_ENC = "com/mojang/renderpearl/api/commands/CommandEncoder";
    static final String MC_RENDER_WRAPPER = "com/seibel/distanthorizons/core/wrapperInterfaces/minecraft/IMinecraftRenderWrapper";
    static final String CLIENT_LEVEL_WRAPPER = "com/seibel/distanthorizons/core/wrapperInterfaces/world/IClientLevelWrapper";
    static final String LONG_ARRAYS = "it/unimi/dsi/fastutil/longs/LongArrays";
    static final String INT2REF_MAP = "it/unimi/dsi/fastutil/ints/Int2ReferenceArrayMap";
    static final String ATOMIC_INT = "java/util/concurrent/atomic/AtomicInteger";
    static final String CLQ = "java/util/concurrent/ConcurrentLinkedQueue";
    static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    static final String TPE = "java/util/concurrent/ThreadPoolExecutor";
    static final String SQL_STMT = "java/sql/Statement";
    static final String BYTE_BUF = "java/nio/ByteBuffer";
    static final String BYTE_ORDER = "java/nio/ByteOrder";
    static final String ARRAY_LIST = "java/util/ArrayList";
    static final String THREAD_LOCAL = "java/lang/ThreadLocal";
    static final String TIME_UNIT = "java/util/concurrent/TimeUnit";
    static final String SUPPLIER = "java/util/function/Supplier";
    static final String OBJECT = "java/lang/Object";
    static final String STRING = "java/lang/String";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("MISSING_METHOD " + cn.name + "." + name + desc);
        }
        return m;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER, "Z", null, 1));
        }
    }

    static void clearMethod(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        if (m.visibleLocalVariableAnnotations != null) m.visibleLocalVariableAnnotations.clear();
        if (m.invisibleLocalVariableAnnotations != null) m.invisibleLocalVariableAnnotations.clear();
    }

    static FrameNode fullFrame(Object[] locals, Object... stack) {
        return new FrameNode(F_FULL, locals.length, locals, stack.length, stack);
    }

    static void checkUniqueMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("DUP_FIELD " + cn.name + "." + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!methods.add(m.name + m.desc)) {
                throw new IllegalStateException("DUP_METHOD " + cn.name + "." + m.name + m.desc);
            }
        }
    }

    static byte[] writeAndVerify(ClassReader cr, ClassNode cn) {
        checkUniqueMembers(cn);
        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // CheckClassAdapter + BasicVerifier (with EXPAND_FRAMES on read-only check copy)
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(vcn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                        "BasicVerifier FAIL " + vcn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static void appendBeforeReturns(MethodNode m, InsnList snippet) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == RETURN) {
                InsnList copy = new InsnList();
                Map<LabelNode, LabelNode> lm = new HashMap<>();
                for (AbstractInsnNode s = snippet.getFirst(); s != null; s = s.getNext()) {
                    if (s instanceof LabelNode l) lm.put(l, new LabelNode());
                }
                for (AbstractInsnNode s = snippet.getFirst(); s != null; s = s.getNext()) {
                    copy.add(s.clone(lm));
                }
                m.instructions.insertBefore(n, copy);
            }
        }
    }

    static AbstractInsnNode findSuperInit(MethodNode ctor, String superOwner) {
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == INVOKESPECIAL && n instanceof MethodInsnNode mi
                    && mi.owner.equals(superOwner) && mi.name.equals("<init>")) {
                return n;
            }
        }
        throw new IllegalStateException("MISSING_SUPER_INIT " + superOwner + " in " + ctor.name + ctor.desc);
    }

    static InvokeDynamicInsnNode findFirstIndy(MethodNode m, String name, String descSuffix) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode id && id.name.equals(name) && id.desc.endsWith(descSuffix)) {
                return id;
            }
        }
        throw new IllegalStateException("MISSING_INDY " + name + " *" + descSuffix + " in " + m.name);
    }

    // -------------------------------------------------------------------------
    // 1. ByteBufferCheckoutWrapper: check capacity() not size, reuse slice,
    //    shrink >4 MiB outliers when requested <= 2 MiB.
    // -------------------------------------------------------------------------
    static void patchByteBufferCheckoutWrapper(ClassNode cn) {
        MethodNode m = reqMethod(cn, "clearAndSetSize", "(I)V");
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lCheckCap = new LabelNode();
        LabelNode lCheckShrink = new LabelNode();
        LabelNode lDoAlloc = new LabelNode();
        LabelNode lAfterAlloc = new LabelNode();
        LabelNode lReset = new LabelNode();
        Object[] locals = new Object[] { BYTE_BUF_WRAPPER, INTEGER };

        // ByteBuffer b = this.buffer;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BYTE_BUF_WRAPPER, "buffer", "L" + BYTE_BUF + ";"));
        il.add(new VarInsnNode(ASTORE, 2));
        Object[] locals3 = new Object[] { BYTE_BUF_WRAPPER, INTEGER, BYTE_BUF };

        // if (b == null) goto lDoAlloc;
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lDoAlloc));

        // int cap = b.capacity();
        il.add(lCheckCap);
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "capacity", "()I", false));
        il.add(new VarInsnNode(ISTORE, 3));
        Object[] locals4 = new Object[] { BYTE_BUF_WRAPPER, INTEGER, BYTE_BUF, INTEGER };

        // if (cap < newSize) goto lDoAlloc;
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPLT, lDoAlloc));

        // if (cap > 4194304 && newSize <= 2097152) goto lDoAlloc;
        il.add(lCheckShrink);
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new LdcInsnNode(4194304));
        il.add(new JumpInsnNode(IF_ICMPLE, lAfterAlloc));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new LdcInsnNode(2097152));
        il.add(new JumpInsnNode(IF_ICMPGT, lAfterAlloc));

        // lDoAlloc: b = ByteBuffer.allocateDirect(newSize).order(nativeOrder);
        //           this.buffer = b; this.bufferSlice = b.duplicate().order(nativeOrder);
        il.add(lDoAlloc);
        il.add(fullFrame(locals3));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, BYTE_BUF, "allocateDirect", "(I)L" + BYTE_BUF + ";", false));
        il.add(new MethodInsnNode(INVOKESTATIC, BYTE_ORDER, "nativeOrder", "()L" + BYTE_ORDER + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "order", "(L" + BYTE_ORDER + ";)L" + BYTE_BUF + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(PUTFIELD, BYTE_BUF_WRAPPER, "buffer", "L" + BYTE_BUF + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "duplicate", "()L" + BYTE_BUF + ";", false));
        il.add(new MethodInsnNode(INVOKESTATIC, BYTE_ORDER, "nativeOrder", "()L" + BYTE_ORDER + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "order", "(L" + BYTE_ORDER + ";)L" + BYTE_BUF + ";", false));
        il.add(new FieldInsnNode(PUTFIELD, BYTE_BUF_WRAPPER, "bufferSlice", "L" + BYTE_BUF + ";"));
        il.add(new JumpInsnNode(GOTO, lReset));

        // lAfterAlloc: if (this.bufferSlice == null) this.bufferSlice = b.duplicate().order(nativeOrder);
        il.add(lAfterAlloc);
        il.add(fullFrame(locals4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BYTE_BUF_WRAPPER, "bufferSlice", "L" + BYTE_BUF + ";"));
        il.add(new JumpInsnNode(IFNONNULL, lReset));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "duplicate", "()L" + BYTE_BUF + ";", false));
        il.add(new MethodInsnNode(INVOKESTATIC, BYTE_ORDER, "nativeOrder", "()L" + BYTE_ORDER + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "order", "(L" + BYTE_ORDER + ";)L" + BYTE_BUF + ";", false));
        il.add(new FieldInsnNode(PUTFIELD, BYTE_BUF_WRAPPER, "bufferSlice", "L" + BYTE_BUF + ";"));

        // lReset: this.size = newSize; reset pos=0, limit=newSize on buffer and bufferSlice
        il.add(lReset);
        il.add(fullFrame(locals3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new FieldInsnNode(PUTFIELD, BYTE_BUF_WRAPPER, "size", "I"));

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "capacity", "()I", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "limit", "(I)L" + BYTE_BUF + ";", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "position", "(I)L" + BYTE_BUF + ";", false));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "limit", "(I)L" + BYTE_BUF + ";", false));
        il.add(new InsnNode(POP));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BYTE_BUF_WRAPPER, "bufferSlice", "L" + BYTE_BUF + ";"));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "capacity", "()I", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "limit", "(I)L" + BYTE_BUF + ";", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "position", "(I)L" + BYTE_BUF + ";", false));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "limit", "(I)L" + BYTE_BUF + ";", false));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(RETURN));

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 2. PhantomArrayListPool: bound pooledCheckoutsRefs queue (16 ByteBuffer /
    //    64 array-only, drop checkouts carrying >4 ByteBuffers).
    // -------------------------------------------------------------------------
    static void patchPhantomArrayListPool(ClassNode cn) {
        if (!hasField(cn, "oalgo$pooledCount")) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_FINAL | ACC_SYNTHETIC,
                    "oalgo$pooledCount", "L" + ATOMIC_INT + ";", null, null));
        }

        MethodNode ctor = reqMethod(cn, "<init>", "(L" + STRING + ";Z)V");
        AbstractInsnNode superInit = findSuperInit(ctor, OBJECT);
        InsnList initAdd = new InsnList();
        initAdd.add(new VarInsnNode(ALOAD, 0));
        initAdd.add(new TypeInsnNode(NEW, ATOMIC_INT));
        initAdd.add(new InsnNode(DUP));
        initAdd.add(new InsnNode(ICONST_0));
        initAdd.add(new MethodInsnNode(INVOKESPECIAL, ATOMIC_INT, "<init>", "(I)V", false));
        initAdd.add(new FieldInsnNode(PUTFIELD, PHANTOM_POOL, "oalgo$pooledCount", "L" + ATOMIC_INT + ";"));
        ctor.instructions.insert(superInit, initAdd);

        // Helper: oalgo$pollCheckoutRef()Ljava/lang/Object;
        if (findMethod(cn, "oalgo$pollCheckoutRef", "()L" + OBJECT + ";") == null) {
            MethodNode poll = new MethodNode(
                    ACC_PRIVATE | ACC_SYNTHETIC,
                    "oalgo$pollCheckoutRef", "()L" + OBJECT + ";", null, null);
            InsnList pl = poll.instructions;
            LabelNode lRet = new LabelNode();
            pl.add(new VarInsnNode(ALOAD, 0));
            pl.add(new FieldInsnNode(GETFIELD, PHANTOM_POOL, "pooledCheckoutsRefs", "L" + CLQ + ";"));
            pl.add(new MethodInsnNode(INVOKEVIRTUAL, CLQ, "poll", "()L" + OBJECT + ";", false));
            pl.add(new VarInsnNode(ASTORE, 1));
            pl.add(new VarInsnNode(ALOAD, 1));
            pl.add(new JumpInsnNode(IFNULL, lRet));
            pl.add(new VarInsnNode(ALOAD, 0));
            pl.add(new FieldInsnNode(GETFIELD, PHANTOM_POOL, "oalgo$pooledCount", "L" + ATOMIC_INT + ";"));
            pl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "decrementAndGet", "()I", false));
            pl.add(new JumpInsnNode(IFGE, lRet));
            pl.add(new VarInsnNode(ALOAD, 0));
            pl.add(new FieldInsnNode(GETFIELD, PHANTOM_POOL, "oalgo$pooledCount", "L" + ATOMIC_INT + ";"));
            pl.add(new InsnNode(ICONST_0));
            pl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "set", "(I)V", false));
            pl.add(lRet);
            pl.add(fullFrame(new Object[] { PHANTOM_POOL, OBJECT }));
            pl.add(new VarInsnNode(ALOAD, 1));
            pl.add(new InsnNode(ARETURN));
            cn.methods.add(poll);
        }

        // Replace `this.pooledCheckoutsRefs.poll()` inside checkoutArrays(IIIII)
        MethodNode checkout = reqMethod(cn, "checkoutArrays", "(IIIII)L" + PHANTOM_CHECKOUT + ";");
        int replaced = 0;
        for (AbstractInsnNode n = checkout.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == INVOKEVIRTUAL && n instanceof MethodInsnNode mi
                    && mi.owner.equals(CLQ) && mi.name.equals("poll") && mi.desc.equals("()L" + OBJECT + ";")) {
                AbstractInsnNode prev = n.getPrevious();
                if (prev instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD
                        && fi.owner.equals(PHANTOM_POOL) && fi.name.equals("pooledCheckoutsRefs")) {
                    checkout.instructions.remove(prev);
                    checkout.instructions.set(n, new MethodInsnNode(
                            INVOKESPECIAL, PHANTOM_POOL, "oalgo$pollCheckoutRef", "()L" + OBJECT + ";", false));
                    replaced++;
                    break;
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("EXPECTED 1 poll() in PhantomArrayListPool.checkoutArrays, got " + replaced);
        }

        // Replace returnCheckout(PhantomArrayListCheckout) with bounded offer
        MethodNode ret = reqMethod(cn, "returnCheckout", "(L" + PHANTOM_CHECKOUT + ";)V");
        clearMethod(ret);
        InsnList rl = ret.instructions;
        LabelNode lNotNull = new LabelNode();
        LabelNode lCapArray = new LabelNode();
        LabelNode lCapReady = new LabelNode();
        LabelNode lDrop = new LabelNode();
        LabelNode lDone = new LabelNode();

        // if (checkout == null) throw new IllegalArgumentException(...)
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new JumpInsnNode(IFNONNULL, lNotNull));
        rl.add(new TypeInsnNode(NEW, "java/lang/IllegalArgumentException"));
        rl.add(new InsnNode(DUP));
        rl.add(new LdcInsnNode("Null phantom checkout, object is being closed multiple times."));
        rl.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "(L" + STRING + ";)V", false));
        rl.add(new InsnNode(ATHROW));

        // int bbCount = checkout.getByteBufferWrapperCount();
        // if (bbCount > 4) return;
        rl.add(lNotNull);
        rl.add(fullFrame(new Object[] { PHANTOM_POOL, PHANTOM_CHECKOUT }));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, PHANTOM_CHECKOUT, "getByteBufferWrapperCount", "()I", false));
        rl.add(new VarInsnNode(ISTORE, 2));
        rl.add(new VarInsnNode(ILOAD, 2));
        rl.add(new InsnNode(ICONST_4));
        rl.add(new JumpInsnNode(IF_ICMPGT, lDone));

        // int cap = (bbCount > 0) ? 16 : 64;
        rl.add(new VarInsnNode(ILOAD, 2));
        rl.add(new JumpInsnNode(IFLE, lCapArray));
        rl.add(new IntInsnNode(BIPUSH, 16));
        rl.add(new JumpInsnNode(GOTO, lCapReady));
        rl.add(lCapArray);
        rl.add(fullFrame(new Object[] { PHANTOM_POOL, PHANTOM_CHECKOUT, INTEGER }));
        rl.add(new IntInsnNode(BIPUSH, 64));
        rl.add(lCapReady);
        rl.add(fullFrame(new Object[] { PHANTOM_POOL, PHANTOM_CHECKOUT, INTEGER }, INTEGER));
        rl.add(new VarInsnNode(ISTORE, 3));

        // if (this.oalgo$pooledCount.incrementAndGet() > cap) { decrementAndGet(); return; }
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new FieldInsnNode(GETFIELD, PHANTOM_POOL, "oalgo$pooledCount", "L" + ATOMIC_INT + ";"));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "incrementAndGet", "()I", false));
        rl.add(new VarInsnNode(ILOAD, 3));
        rl.add(new JumpInsnNode(IF_ICMPGT, lDrop));

        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new FieldInsnNode(GETFIELD, PHANTOM_POOL, "pooledCheckoutsRefs", "L" + CLQ + ";"));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new FieldInsnNode(GETFIELD, PHANTOM_CHECKOUT, "ownerSoftReference", "Ljava/lang/ref/SoftReference;"));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, CLQ, "add", "(L" + OBJECT + ";)Z", false));
        rl.add(new InsnNode(POP));
        rl.add(new InsnNode(RETURN));

        rl.add(lDrop);
        rl.add(fullFrame(new Object[] { PHANTOM_POOL, PHANTOM_CHECKOUT, INTEGER, INTEGER }));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new FieldInsnNode(GETFIELD, PHANTOM_POOL, "oalgo$pooledCount", "L" + ATOMIC_INT + ";"));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "decrementAndGet", "()I", false));
        rl.add(new InsnNode(POP));

        rl.add(lDone);
        rl.add(fullFrame(new Object[] { PHANTOM_POOL, PHANTOM_CHECKOUT, INTEGER }));
        rl.add(new InsnNode(RETURN));

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 3. AbstractDhRepo: tighten SQLite cache/mmap/WAL bounds & add periodic
    //    dead-thread connection pruning (preserves srvhh_08 method names!).
    // -------------------------------------------------------------------------
    static void patchAbstractDhRepo(ClassNode cn) {
        if (!hasField(cn, "oalgo$connLookups")) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_FINAL | ACC_SYNTHETIC,
                    "oalgo$connLookups", "L" + ATOMIC_INT + ";", null, null));
        }

        MethodNode ctor = reqMethod(cn, "<init>", "(L" + STRING + ";Ljava/io/File;Ljava/lang/Class;)V");
        AbstractInsnNode superInit = findSuperInit(ctor, OBJECT);
        InsnList initAdd = new InsnList();
        initAdd.add(new VarInsnNode(ALOAD, 0));
        initAdd.add(new TypeInsnNode(NEW, ATOMIC_INT));
        initAdd.add(new InsnNode(DUP));
        initAdd.add(new InsnNode(ICONST_0));
        initAdd.add(new MethodInsnNode(INVOKESPECIAL, ATOMIC_INT, "<init>", "(I)V", false));
        initAdd.add(new FieldInsnNode(PUTFIELD, ABS_REPO, "oalgo$connLookups", "L" + ATOMIC_INT + ";"));
        ctor.instructions.insert(superInit, initAdd);

        // Replace PRAGMA constants in-place inside oalgo$applySqliteTuning(Statement)
        MethodNode tune = reqMethod(cn, "oalgo$applySqliteTuning", "(L" + SQL_STMT + ";)V");
        int pragmaUpdates = 0;
        for (AbstractInsnNode n = tune.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                if (s.equals("PRAGMA cache_size = -32768;")) {
                    ldc.cst = "PRAGMA cache_size = -4096;";
                    pragmaUpdates++;
                } else if (s.equals("PRAGMA mmap_size = 268435456;")) {
                    ldc.cst = "PRAGMA mmap_size = 33554432;";
                    pragmaUpdates++;
                } else if (s.equals("PRAGMA temp_store = MEMORY;")) {
                    ldc.cst = "PRAGMA temp_store = DEFAULT;";
                    pragmaUpdates++;
                } else if (s.equals("PRAGMA wal_autocheckpoint = 8192;")) {
                    ldc.cst = "PRAGMA wal_autocheckpoint = 2048;";
                    pragmaUpdates++;
                }
            }
        }
        if (pragmaUpdates < 3) {
            throw new IllegalStateException("EXPECTED >=3 PRAGMA updates in AbstractDhRepo.oalgo$applySqliteTuning, got " + pragmaUpdates);
        }

        // Helper: oalgo$applyRepoSqliteBounds(Statement, AbstractDhRepo)V
        if (findMethod(cn, "oalgo$applyRepoSqliteBounds", "(L" + SQL_STMT + ";L" + ABS_REPO + ";)V") == null) {
            MethodNode bounds = new MethodNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$applyRepoSqliteBounds", "(L" + SQL_STMT + ";L" + ABS_REPO + ";)V", null, null);
            InsnList bl = bounds.instructions;
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lRet = new LabelNode();
            bounds.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

            bl.add(lTryStart);
            bl.add(new VarInsnNode(ALOAD, 1));
            bl.add(new MethodInsnNode(INVOKEVIRTUAL, ABS_REPO, "getTableName", "()L" + STRING + ";", false));
            bl.add(new VarInsnNode(ASTORE, 2));
            bl.add(new LdcInsnNode("FullData"));
            bl.add(new VarInsnNode(ALOAD, 2));
            bl.add(new MethodInsnNode(INVOKEVIRTUAL, STRING, "equals", "(L" + OBJECT + ";)Z", false));
            bl.add(new JumpInsnNode(IFNE, lTryEnd));

            bl.add(new VarInsnNode(ALOAD, 0));
            bl.add(new LdcInsnNode("PRAGMA cache_size = -512;"));
            bl.add(new MethodInsnNode(INVOKEINTERFACE, SQL_STMT, "execute", "(L" + STRING + ";)Z", true));
            bl.add(new InsnNode(POP));

            bl.add(new VarInsnNode(ALOAD, 0));
            bl.add(new LdcInsnNode("PRAGMA mmap_size = 0;"));
            bl.add(new MethodInsnNode(INVOKEINTERFACE, SQL_STMT, "execute", "(L" + STRING + ";)Z", true));
            bl.add(new InsnNode(POP));

            bl.add(new VarInsnNode(ALOAD, 0));
            bl.add(new LdcInsnNode("PRAGMA wal_autocheckpoint = 512;"));
            bl.add(new MethodInsnNode(INVOKEINTERFACE, SQL_STMT, "execute", "(L" + STRING + ";)Z", true));
            bl.add(new InsnNode(POP));

            bl.add(lTryEnd);
            bl.add(fullFrame(new Object[] { SQL_STMT, ABS_REPO }));
            bl.add(new JumpInsnNode(GOTO, lRet));

            bl.add(lCatch);
            bl.add(fullFrame(new Object[] { SQL_STMT, ABS_REPO }, "java/lang/Throwable"));
            bl.add(new InsnNode(POP));

            bl.add(lRet);
            bl.add(fullFrame(new Object[] { SQL_STMT, ABS_REPO }));
            bl.add(new InsnNode(RETURN));
            cn.methods.add(bounds);
        }

        // Invoke oalgo$applyRepoSqliteBounds right after oalgo$applySqliteTuning(stmt) in lambda$getConnection$0
        MethodNode lam = reqMethod(cn, "lambda$getConnection$0", "(Ljava/lang/Thread;)Ljava/sql/Connection;");
        boolean hooked = false;
        for (AbstractInsnNode n = lam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == INVOKESTATIC && n instanceof MethodInsnNode mi
                    && mi.owner.equals(ABS_REPO) && mi.name.equals("oalgo$applySqliteTuning")
                    && mi.desc.equals("(L" + SQL_STMT + ";)V")) {
                InsnList call = new InsnList();
                call.add(new VarInsnNode(ALOAD, 3));
                call.add(new VarInsnNode(ALOAD, 0));
                call.add(new MethodInsnNode(
                        INVOKESTATIC, ABS_REPO, "oalgo$applyRepoSqliteBounds",
                        "(L" + SQL_STMT + ";L" + ABS_REPO + ";)V", false));
                lam.instructions.insert(n, call);
                hooked = true;
                break;
            }
        }
        if (!hooked) {
            throw new IllegalStateException("MISSING oalgo$applySqliteTuning call in AbstractDhRepo.lambda$getConnection$0");
        }

        // Helper: oalgo$maybePruneDeadConnections()V
        if (findMethod(cn, "oalgo$maybePruneDeadConnections", "()V") == null) {
            MethodNode mp = new MethodNode(
                    ACC_PRIVATE | ACC_SYNTHETIC,
                    "oalgo$maybePruneDeadConnections", "()V", null, null);
            InsnList mpl = mp.instructions;
            LabelNode lRet = new LabelNode();
            mpl.add(new VarInsnNode(ALOAD, 0));
            mpl.add(new FieldInsnNode(GETFIELD, ABS_REPO, "oalgo$connLookups", "L" + ATOMIC_INT + ";"));
            mpl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "incrementAndGet", "()I", false));
            mpl.add(new IntInsnNode(SIPUSH, 255));
            mpl.add(new InsnNode(IAND));
            mpl.add(new JumpInsnNode(IFNE, lRet));
            mpl.add(new VarInsnNode(ALOAD, 0));
            mpl.add(new FieldInsnNode(GETFIELD, ABS_REPO, "connectionByThread", "L" + CHM + ";"));
            mpl.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "size", "()I", false));
            mpl.add(new InsnNode(ICONST_4));
            mpl.add(new JumpInsnNode(IF_ICMPLE, lRet));
            mpl.add(new VarInsnNode(ALOAD, 0));
            mpl.add(new MethodInsnNode(INVOKESPECIAL, ABS_REPO, "oalgo$pruneDeadConnections", "()V", false));
            mpl.add(lRet);
            mpl.add(fullFrame(new Object[] { ABS_REPO }));
            mpl.add(new InsnNode(RETURN));
            cn.methods.add(mp);
        }

        // Insert oalgo$maybePruneDeadConnections() at start of getConnection() right before Thread.currentThread()
        MethodNode gc = reqMethod(cn, "getConnection", "()Ljava/sql/Connection;");
        boolean gcHooked = false;
        for (AbstractInsnNode n = gc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == INVOKESTATIC && n instanceof MethodInsnNode mi
                    && mi.owner.equals("java/lang/Thread") && mi.name.equals("currentThread")) {
                InsnList call = new InsnList();
                call.add(new VarInsnNode(ALOAD, 0));
                call.add(new MethodInsnNode(INVOKESPECIAL, ABS_REPO, "oalgo$maybePruneDeadConnections", "()V", false));
                gc.instructions.insertBefore(n, call);
                gcHooked = true;
                break;
            }
        }
        if (!gcHooked) {
            throw new IllegalStateException("MISSING Thread.currentThread() in AbstractDhRepo.getConnection");
        }

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 4. LodQuadBuilder: clear clientLevelWrapper in close(), cap quad cache
    //    at 4096 + clear modelQuad, reuse ThreadLocal sort scratch arrays.
    // -------------------------------------------------------------------------
    static void patchLodQuadBuilder(ClassNode cn) {
        if (!hasField(cn, "oalgo$sortScratchTl")) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    "oalgo$sortScratchTl", "L" + THREAD_LOCAL + ";", null, null));
        }

        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        InsnList clAdd = new InsnList();
        clAdd.add(new TypeInsnNode(NEW, THREAD_LOCAL));
        clAdd.add(new InsnNode(DUP));
        clAdd.add(new MethodInsnNode(INVOKESPECIAL, THREAD_LOCAL, "<init>", "()V", false));
        clAdd.add(new FieldInsnNode(PUTSTATIC, LOD_QUAD_BUILDER, "oalgo$sortScratchTl", "L" + THREAD_LOCAL + ";"));
        appendBeforeReturns(clinit, clAdd);

        // Replace sortQuads(ArrayList, BufferMergeDirectionEnum) with pooled scratch arrays
        MethodNode sq = reqMethod(cn, "sortQuads", "(L" + ARRAY_LIST + ";L" + MERGE_DIR + ";)V");
        clearMethod(sq);
        InsnList sl = sq.instructions;
        LabelNode lSmallReturn = new LabelNode();
        LabelNode lAllocScratch = new LabelNode();
        LabelNode lHaveScratch = new LabelNode();
        LabelNode lLoopFill = new LabelNode();
        LabelNode lFillDone = new LabelNode();
        LabelNode lFillNS = new LabelNode();
        LabelNode lFillStore = new LabelNode();
        LabelNode lLoopBack = new LabelNode();
        LabelNode lLoopBackDone = new LabelNode();

        // int n = list.size(); if (n <= 1) return;
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        sl.add(new VarInsnNode(ISTORE, 2));
        sl.add(new VarInsnNode(ILOAD, 2));
        sl.add(new InsnNode(ICONST_1));
        sl.add(new JumpInsnNode(IF_ICMPGT, lSmallReturn));
        sl.add(new InsnNode(RETURN));

        sl.add(lSmallReturn);
        sl.add(fullFrame(new Object[] { ARRAY_LIST, MERGE_DIR, INTEGER }));
        // Object[] scratch = (Object[]) oalgo$sortScratchTl.get();
        sl.add(new FieldInsnNode(GETSTATIC, LOD_QUAD_BUILDER, "oalgo$sortScratchTl", "L" + THREAD_LOCAL + ";"));
        sl.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "get", "()L" + OBJECT + ";", false));
        sl.add(new TypeInsnNode(CHECKCAST, "[L" + OBJECT + ";"));
        sl.add(new VarInsnNode(ASTORE, 3));

        // BufferQuad[] arr; long[] keys; int[] perm;
        sl.add(new VarInsnNode(ALOAD, 3));
        sl.add(new JumpInsnNode(IFNULL, lAllocScratch));
        sl.add(new VarInsnNode(ALOAD, 3));
        sl.add(new InsnNode(ICONST_0));
        sl.add(new InsnNode(AALOAD));
        sl.add(new TypeInsnNode(CHECKCAST, "[L" + BUFFER_QUAD + ";"));
        sl.add(new InsnNode(ARRAYLENGTH));
        sl.add(new VarInsnNode(ILOAD, 2));
        sl.add(new JumpInsnNode(IF_ICMPLT, lAllocScratch));

        sl.add(new VarInsnNode(ALOAD, 3));
        sl.add(new InsnNode(ICONST_0));
        sl.add(new InsnNode(AALOAD));
        sl.add(new TypeInsnNode(CHECKCAST, "[L" + BUFFER_QUAD + ";"));
        sl.add(new VarInsnNode(ASTORE, 4));
        sl.add(new VarInsnNode(ALOAD, 3));
        sl.add(new InsnNode(ICONST_1));
        sl.add(new InsnNode(AALOAD));
        sl.add(new TypeInsnNode(CHECKCAST, "[J"));
        sl.add(new VarInsnNode(ASTORE, 5));
        sl.add(new VarInsnNode(ALOAD, 3));
        sl.add(new InsnNode(ICONST_2));
        sl.add(new InsnNode(AALOAD));
        sl.add(new TypeInsnNode(CHECKCAST, "[I"));
        sl.add(new VarInsnNode(ASTORE, 6));
        sl.add(new JumpInsnNode(GOTO, lHaveScratch));

        // lAllocScratch: int cap = (n <= 65536) ? Math.max(n, 256) : n;
        sl.add(lAllocScratch);
        sl.add(fullFrame(new Object[] { ARRAY_LIST, MERGE_DIR, INTEGER, "[L" + OBJECT + ";" }));
        sl.add(new VarInsnNode(ILOAD, 2));
        sl.add(new IntInsnNode(SIPUSH, 256));
        sl.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        sl.add(new VarInsnNode(ISTORE, 7));
        sl.add(new VarInsnNode(ILOAD, 7));
        sl.add(new TypeInsnNode(ANEWARRAY, BUFFER_QUAD));
        sl.add(new VarInsnNode(ASTORE, 4));
        sl.add(new VarInsnNode(ILOAD, 7));
        sl.add(new IntInsnNode(NEWARRAY, T_LONG));
        sl.add(new VarInsnNode(ASTORE, 5));
        sl.add(new VarInsnNode(ILOAD, 7));
        sl.add(new IntInsnNode(NEWARRAY, T_INT));
        sl.add(new VarInsnNode(ASTORE, 6));
        // only cache scratch if cap <= 65536
        sl.add(new VarInsnNode(ILOAD, 7));
        sl.add(new LdcInsnNode(65536));
        sl.add(new JumpInsnNode(IF_ICMPGT, lHaveScratch));
        sl.add(new InsnNode(ICONST_3));
        sl.add(new TypeInsnNode(ANEWARRAY, OBJECT));
        sl.add(new VarInsnNode(ASTORE, 3));
        sl.add(new VarInsnNode(ALOAD, 3));
        sl.add(new InsnNode(ICONST_0));
        sl.add(new VarInsnNode(ALOAD, 4));
        sl.add(new InsnNode(AASTORE));
        sl.add(new VarInsnNode(ALOAD, 3));
        sl.add(new InsnNode(ICONST_1));
        sl.add(new VarInsnNode(ALOAD, 5));
        sl.add(new InsnNode(AASTORE));
        sl.add(new VarInsnNode(ALOAD, 3));
        sl.add(new InsnNode(ICONST_2));
        sl.add(new VarInsnNode(ALOAD, 6));
        sl.add(new InsnNode(AASTORE));
        sl.add(new FieldInsnNode(GETSTATIC, LOD_QUAD_BUILDER, "oalgo$sortScratchTl", "L" + THREAD_LOCAL + ";"));
        sl.add(new VarInsnNode(ALOAD, 3));
        sl.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "set", "(L" + OBJECT + ";)V", false));

        sl.add(lHaveScratch);
        sl.add(fullFrame(new Object[] {
                ARRAY_LIST, MERGE_DIR, INTEGER, "[L" + OBJECT + ";",
                "[L" + BUFFER_QUAD + ";", "[J", "[I"
        }));
        // boolean eastWest = (dir == BufferMergeDirectionEnum.EastWest);
        sl.add(new VarInsnNode(ALOAD, 1));
        sl.add(new FieldInsnNode(GETSTATIC, MERGE_DIR, "EastWest", "L" + MERGE_DIR + ";"));
        LabelNode lEwTrue = new LabelNode();
        LabelNode lEwSet = new LabelNode();
        sl.add(new JumpInsnNode(IF_ACMPEQ, lEwTrue));
        sl.add(new InsnNode(ICONST_0));
        sl.add(new JumpInsnNode(GOTO, lEwSet));
        sl.add(lEwTrue);
        sl.add(fullFrame(new Object[] {
                ARRAY_LIST, MERGE_DIR, INTEGER, "[L" + OBJECT + ";",
                "[L" + BUFFER_QUAD + ";", "[J", "[I"
        }));
        sl.add(new InsnNode(ICONST_1));
        sl.add(lEwSet);
        sl.add(fullFrame(new Object[] {
                ARRAY_LIST, MERGE_DIR, INTEGER, "[L" + OBJECT + ";",
                "[L" + BUFFER_QUAD + ";", "[J", "[I"
        }, INTEGER));
        sl.add(new VarInsnNode(ISTORE, 7));

        // for (int i = 0; i < n; i++) { BufferQuad q = (BufferQuad) list.get(i); arr[i] = q; keys[i] = ew ? q.sortKeyEastWest : q.sortKeyNorthSouth; perm[i] = i; }
        sl.add(new InsnNode(ICONST_0));
        sl.add(new VarInsnNode(ISTORE, 8));
        Object[] loopLocals = new Object[] {
                ARRAY_LIST, MERGE_DIR, INTEGER, "[L" + OBJECT + ";",
                "[L" + BUFFER_QUAD + ";", "[J", "[I", INTEGER, INTEGER
        };
        sl.add(lLoopFill);
        sl.add(fullFrame(loopLocals));
        sl.add(new VarInsnNode(ILOAD, 8));
        sl.add(new VarInsnNode(ILOAD, 2));
        sl.add(new JumpInsnNode(IF_ICMPGE, lFillDone));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new VarInsnNode(ILOAD, 8));
        sl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "get", "(I)L" + OBJECT + ";", false));
        sl.add(new TypeInsnNode(CHECKCAST, BUFFER_QUAD));
        sl.add(new VarInsnNode(ASTORE, 9));
        sl.add(new VarInsnNode(ALOAD, 4));
        sl.add(new VarInsnNode(ILOAD, 8));
        sl.add(new VarInsnNode(ALOAD, 9));
        sl.add(new InsnNode(AASTORE));
        sl.add(new VarInsnNode(ALOAD, 5));
        sl.add(new VarInsnNode(ILOAD, 8));
        sl.add(new VarInsnNode(ILOAD, 7));
        sl.add(new JumpInsnNode(IFEQ, lFillNS));
        sl.add(new VarInsnNode(ALOAD, 9));
        sl.add(new FieldInsnNode(GETFIELD, BUFFER_QUAD, "sortKeyEastWest", "J"));
        sl.add(new JumpInsnNode(GOTO, lFillStore));
        Object[] loopLocalsQ = new Object[] {
                ARRAY_LIST, MERGE_DIR, INTEGER, "[L" + OBJECT + ";",
                "[L" + BUFFER_QUAD + ";", "[J", "[I", INTEGER, INTEGER, BUFFER_QUAD
        };
        sl.add(lFillNS);
        sl.add(fullFrame(loopLocalsQ, "[J", INTEGER));
        sl.add(new VarInsnNode(ALOAD, 9));
        sl.add(new FieldInsnNode(GETFIELD, BUFFER_QUAD, "sortKeyNorthSouth", "J"));
        sl.add(lFillStore);
        sl.add(fullFrame(loopLocalsQ, "[J", INTEGER, LONG));
        sl.add(new InsnNode(LASTORE));
        sl.add(new VarInsnNode(ALOAD, 6));
        sl.add(new VarInsnNode(ILOAD, 8));
        sl.add(new VarInsnNode(ILOAD, 8));
        sl.add(new InsnNode(IASTORE));
        sl.add(new IincInsnNode(8, 1));
        sl.add(new JumpInsnNode(GOTO, lLoopFill));

        // LongArrays.radixSortIndirect(perm, keys, 0, n, true);
        sl.add(lFillDone);
        sl.add(fullFrame(loopLocals));
        sl.add(new VarInsnNode(ALOAD, 6));
        sl.add(new VarInsnNode(ALOAD, 5));
        sl.add(new InsnNode(ICONST_0));
        sl.add(new VarInsnNode(ILOAD, 2));
        sl.add(new InsnNode(ICONST_1));
        sl.add(new MethodInsnNode(INVOKESTATIC, LONG_ARRAYS, "radixSortIndirect", "([I[JIIZ)V", false));

        // for (int i = 0; i < n; i++) { list.set(i, arr[perm[i]]); arr[perm[i]] = null; }
        sl.add(new InsnNode(ICONST_0));
        sl.add(new VarInsnNode(ISTORE, 8));
        sl.add(lLoopBack);
        sl.add(fullFrame(loopLocals));
        sl.add(new VarInsnNode(ILOAD, 8));
        sl.add(new VarInsnNode(ILOAD, 2));
        sl.add(new JumpInsnNode(IF_ICMPGE, lLoopBackDone));
        sl.add(new VarInsnNode(ALOAD, 6));
        sl.add(new VarInsnNode(ILOAD, 8));
        sl.add(new InsnNode(IALOAD));
        sl.add(new VarInsnNode(ISTORE, 9));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new VarInsnNode(ILOAD, 8));
        sl.add(new VarInsnNode(ALOAD, 4));
        sl.add(new VarInsnNode(ILOAD, 9));
        sl.add(new InsnNode(AALOAD));
        sl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "set", "(IL" + OBJECT + ";)L" + OBJECT + ";", false));
        sl.add(new InsnNode(POP));
        sl.add(new VarInsnNode(ALOAD, 4));
        sl.add(new VarInsnNode(ILOAD, 9));
        sl.add(new InsnNode(ACONST_NULL));
        sl.add(new InsnNode(AASTORE));
        sl.add(new IincInsnNode(8, 1));
        sl.add(new JumpInsnNode(GOTO, lLoopBack));

        sl.add(lLoopBackDone);
        sl.add(fullFrame(loopLocals));
        sl.add(new InsnNode(RETURN));

        // Cap returnQuadsToCache(cache, list) at 4096 and clear quad.modelQuad = null
        MethodNode rqc = reqMethod(cn, "returnQuadsToCache", "(L" + ARRAY_LIST + ";L" + ARRAY_LIST + ";)V");
        clearMethod(rqc);
        InsnList rl = rqc.instructions;
        LabelNode lRqcLoop = new LabelNode();
        LabelNode lRqcDone = new LabelNode();
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        rl.add(new VarInsnNode(ISTORE, 2));
        rl.add(new IntInsnNode(SIPUSH, 4096));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        rl.add(new InsnNode(ISUB));
        rl.add(new VarInsnNode(ISTORE, 3));
        rl.add(new VarInsnNode(ILOAD, 3));
        rl.add(new VarInsnNode(ILOAD, 2));
        rl.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        rl.add(new VarInsnNode(ISTORE, 3));
        rl.add(new InsnNode(ICONST_0));
        rl.add(new VarInsnNode(ISTORE, 4));
        Object[] rqcLocals = new Object[] { ARRAY_LIST, ARRAY_LIST, INTEGER, INTEGER, INTEGER };
        rl.add(lRqcLoop);
        rl.add(fullFrame(rqcLocals));
        rl.add(new VarInsnNode(ILOAD, 4));
        rl.add(new VarInsnNode(ILOAD, 3));
        rl.add(new JumpInsnNode(IF_ICMPGE, lRqcDone));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new VarInsnNode(ILOAD, 4));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "get", "(I)L" + OBJECT + ";", false));
        rl.add(new TypeInsnNode(CHECKCAST, BUFFER_QUAD));
        rl.add(new VarInsnNode(ASTORE, 5));
        rl.add(new VarInsnNode(ALOAD, 5));
        rl.add(new InsnNode(ACONST_NULL));
        rl.add(new FieldInsnNode(PUTFIELD, BUFFER_QUAD, "modelQuad", "L" + DH_BLOCK_MODEL_QUAD + ";"));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new VarInsnNode(ALOAD, 5));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJECT + ";)Z", false));
        rl.add(new InsnNode(POP));
        rl.add(new IincInsnNode(4, 1));
        rl.add(new JumpInsnNode(GOTO, lRqcLoop));
        rl.add(lRqcDone);
        rl.add(fullFrame(rqcLocals));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "clear", "()V", false));
        rl.add(new InsnNode(RETURN));

        // Clear clientLevelWrapper in close() so ThreadLocal never pins a dead ClientLevel
        MethodNode close = reqMethod(cn, "close", "()V");
        InsnList clr = new InsnList();
        clr.add(new VarInsnNode(ALOAD, 0));
        clr.add(new InsnNode(ACONST_NULL));
        clr.add(new FieldInsnNode(PUTFIELD, LOD_QUAD_BUILDER, "clientLevelWrapper", "L" + CLIENT_LEVEL_WRAPPER + ";"));
        appendBeforeReturns(close, clr);

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 5. BlazeVertexBufferWrapper: double-close guard, vertex buffer reuse
    //    within [50%, 100%], index buffer sized to remaining() not capacity().
    // -------------------------------------------------------------------------
    static void addCloseGpuHelper(ClassNode cn, String methodName, String fieldName) {
        if (findMethod(cn, methodName, "()V") != null) return;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, methodName, "()V", null, null);
        InsnList il = h.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BLAZE_VBO, fieldName, "L" + GPU_BUF + ";"));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lRet));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new FieldInsnNode(PUTFIELD, BLAZE_VBO, fieldName, "L" + GPU_BUF + ";"));
        il.add(new FieldInsnNode(GETSTATIC, BLAZE_VBO, "BUFFER_COUNT_REF", "L" + ATOMIC_INT + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "decrementAndGet", "()I", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_BUF, "close", "()V", true));
        il.add(lRet);
        il.add(fullFrame(new Object[] { BLAZE_VBO, GPU_BUF }));
        il.add(new InsnNode(RETURN));
        cn.methods.add(h);
    }

    static void patchBlazeVertexBufferWrapper(ClassNode cn) {
        addCloseGpuHelper(cn, "oalgo$closeVertexBuffer", "vertexGpuBuffer");
        addCloseGpuHelper(cn, "oalgo$closeIndexBuffer", "indexGpuBuffer");

        MethodNode close = reqMethod(cn, "close", "()V");
        clearMethod(close);
        InsnList cl = close.instructions;
        cl.add(new VarInsnNode(ALOAD, 0));
        cl.add(new InsnNode(ICONST_0));
        cl.add(new FieldInsnNode(PUTFIELD, BLAZE_VBO, "uploaded", "Z"));
        cl.add(new VarInsnNode(ALOAD, 0));
        cl.add(new MethodInsnNode(INVOKESPECIAL, BLAZE_VBO, "oalgo$closeVertexBuffer", "()V", false));
        cl.add(new VarInsnNode(ALOAD, 0));
        cl.add(new MethodInsnNode(INVOKESPECIAL, BLAZE_VBO, "oalgo$closeIndexBuffer", "()V", false));
        cl.add(new InsnNode(RETURN));

        // uploadVertexBuffer(ByteBuffer, int)
        MethodNode uv = reqMethod(cn, "uploadVertexBuffer", "(L" + BYTE_BUF + ";I)V");
        InvokeDynamicInsnNode vboLabelIndy = findFirstIndy(uv, "get", "L" + SUPPLIER + ";");
        clearMethod(uv);
        InsnList ul = uv.instructions;
        LabelNode lNeedUpload = new LabelNode();
        LabelNode lHasSize = new LabelNode();
        LabelNode lAllocNew = new LabelNode();

        // int prev = this.vertexCount; this.vertexCount = vertexCount; this.indexCount = (int)(vertexCount * 1.5); this.uploaded = true;
        ul.add(new VarInsnNode(ALOAD, 0));
        ul.add(new FieldInsnNode(GETFIELD, BLAZE_VBO, "vertexCount", "I"));
        ul.add(new VarInsnNode(ISTORE, 3));
        ul.add(new VarInsnNode(ALOAD, 0));
        ul.add(new VarInsnNode(ILOAD, 2));
        ul.add(new FieldInsnNode(PUTFIELD, BLAZE_VBO, "vertexCount", "I"));
        ul.add(new VarInsnNode(ALOAD, 0));
        ul.add(new VarInsnNode(ILOAD, 2));
        ul.add(new InsnNode(I2D));
        ul.add(new LdcInsnNode(1.5d));
        ul.add(new InsnNode(DMUL));
        ul.add(new InsnNode(D2I));
        ul.add(new FieldInsnNode(PUTFIELD, BLAZE_VBO, "indexCount", "I"));
        ul.add(new VarInsnNode(ALOAD, 0));
        ul.add(new InsnNode(ICONST_1));
        ul.add(new FieldInsnNode(PUTFIELD, BLAZE_VBO, "uploaded", "Z"));

        // GpuBuffer existing = this.vertexGpuBuffer; if (existing != null && prev == vertexCount) return;
        ul.add(new VarInsnNode(ALOAD, 0));
        ul.add(new FieldInsnNode(GETFIELD, BLAZE_VBO, "vertexGpuBuffer", "L" + GPU_BUF + ";"));
        ul.add(new VarInsnNode(ASTORE, 4));
        ul.add(new VarInsnNode(ALOAD, 4));
        ul.add(new JumpInsnNode(IFNULL, lNeedUpload));
        ul.add(new VarInsnNode(ILOAD, 3));
        ul.add(new VarInsnNode(ILOAD, 2));
        ul.add(new JumpInsnNode(IF_ICMPNE, lNeedUpload));
        ul.add(new InsnNode(RETURN));

        // int byteSize = buf.limit() - buf.position(); if (byteSize <= 0) { close; uploaded=false; return; }
        ul.add(lNeedUpload);
        ul.add(fullFrame(new Object[] { BLAZE_VBO, BYTE_BUF, INTEGER, INTEGER, GPU_BUF }));
        ul.add(new VarInsnNode(ALOAD, 1));
        ul.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "limit", "()I", false));
        ul.add(new VarInsnNode(ALOAD, 1));
        ul.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "position", "()I", false));
        ul.add(new InsnNode(ISUB));
        ul.add(new VarInsnNode(ISTORE, 5));
        ul.add(new VarInsnNode(ILOAD, 5));
        ul.add(new JumpInsnNode(IFGT, lHasSize));
        ul.add(new VarInsnNode(ALOAD, 0));
        ul.add(new InsnNode(ICONST_0));
        ul.add(new FieldInsnNode(PUTFIELD, BLAZE_VBO, "uploaded", "Z"));
        ul.add(new VarInsnNode(ALOAD, 0));
        ul.add(new MethodInsnNode(INVOKESPECIAL, BLAZE_VBO, "oalgo$closeVertexBuffer", "()V", false));
        ul.add(new InsnNode(RETURN));

        // Reuse if existing != null && byteSize <= cap && byteSize >= (cap >> 1)
        ul.add(lHasSize);
        ul.add(fullFrame(new Object[] { BLAZE_VBO, BYTE_BUF, INTEGER, INTEGER, GPU_BUF, INTEGER }));
        ul.add(new VarInsnNode(ALOAD, 4));
        ul.add(new JumpInsnNode(IFNULL, lAllocNew));
        ul.add(new VarInsnNode(ALOAD, 4));
        ul.add(new MethodInsnNode(INVOKEINTERFACE, GPU_BUF, "size", "()J", true));
        ul.add(new VarInsnNode(LSTORE, 6));
        ul.add(new VarInsnNode(ILOAD, 5));
        ul.add(new InsnNode(I2L));
        ul.add(new VarInsnNode(LLOAD, 6));
        ul.add(new InsnNode(LCMP));
        ul.add(new JumpInsnNode(IFGT, lAllocNew));
        ul.add(new VarInsnNode(ILOAD, 5));
        ul.add(new InsnNode(I2L));
        ul.add(new VarInsnNode(LLOAD, 6));
        ul.add(new InsnNode(ICONST_1));
        ul.add(new InsnNode(LSHR));
        ul.add(new InsnNode(LCMP));
        ul.add(new JumpInsnNode(IFLT, lAllocNew));
        ul.add(new FieldInsnNode(GETSTATIC, BLAZE_VBO, "COMMAND_ENCODER", "L" + CMD_ENC + ";"));
        ul.add(new TypeInsnNode(NEW, GPU_SLICE));
        ul.add(new InsnNode(DUP));
        ul.add(new VarInsnNode(ALOAD, 4));
        ul.add(new InsnNode(LCONST_0));
        ul.add(new VarInsnNode(ILOAD, 5));
        ul.add(new InsnNode(I2L));
        ul.add(new MethodInsnNode(INVOKESPECIAL, GPU_SLICE, "<init>", "(L" + GPU_BUF + ";JJ)V", false));
        ul.add(new VarInsnNode(ALOAD, 1));
        ul.add(new MethodInsnNode(INVOKEINTERFACE, CMD_ENC, "writeToBuffer", "(L" + GPU_SLICE + ";L" + BYTE_BUF + ";)V", true));
        ul.add(new InsnNode(RETURN));

        // lAllocNew: close old safely, create new exact byteSize, increment counter, write
        ul.add(lAllocNew);
        ul.add(fullFrame(new Object[] { BLAZE_VBO, BYTE_BUF, INTEGER, INTEGER, GPU_BUF, INTEGER }));
        ul.add(new VarInsnNode(ALOAD, 0));
        ul.add(new MethodInsnNode(INVOKESPECIAL, BLAZE_VBO, "oalgo$closeVertexBuffer", "()V", false));
        ul.add(new FieldInsnNode(GETSTATIC, BLAZE_VBO, "GPU_DEVICE", "L" + GPU_DEV + ";"));
        ul.add(new VarInsnNode(ALOAD, 0));
        ul.add(vboLabelIndy.clone(Collections.emptyMap()));
        ul.add(new IntInsnNode(BIPUSH, 40));
        ul.add(new VarInsnNode(ILOAD, 5));
        ul.add(new InsnNode(I2L));
        ul.add(new MethodInsnNode(INVOKEINTERFACE, GPU_DEV, "createBuffer", "(L" + SUPPLIER + ";IJ)L" + GPU_BUF + ";", true));
        ul.add(new VarInsnNode(ASTORE, 4));
        ul.add(new VarInsnNode(ALOAD, 0));
        ul.add(new VarInsnNode(ALOAD, 4));
        ul.add(new FieldInsnNode(PUTFIELD, BLAZE_VBO, "vertexGpuBuffer", "L" + GPU_BUF + ";"));
        ul.add(new FieldInsnNode(GETSTATIC, BLAZE_VBO, "BUFFER_COUNT_REF", "L" + ATOMIC_INT + ";"));
        ul.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "incrementAndGet", "()I", false));
        ul.add(new InsnNode(POP));
        ul.add(new FieldInsnNode(GETSTATIC, BLAZE_VBO, "COMMAND_ENCODER", "L" + CMD_ENC + ";"));
        ul.add(new TypeInsnNode(NEW, GPU_SLICE));
        ul.add(new InsnNode(DUP));
        ul.add(new VarInsnNode(ALOAD, 4));
        ul.add(new InsnNode(LCONST_0));
        ul.add(new VarInsnNode(ILOAD, 5));
        ul.add(new InsnNode(I2L));
        ul.add(new MethodInsnNode(INVOKESPECIAL, GPU_SLICE, "<init>", "(L" + GPU_BUF + ";JJ)V", false));
        ul.add(new VarInsnNode(ALOAD, 1));
        ul.add(new MethodInsnNode(INVOKEINTERFACE, CMD_ENC, "writeToBuffer", "(L" + GPU_SLICE + ";L" + BYTE_BUF + ";)V", true));
        ul.add(new InsnNode(RETURN));

        // uploadIndexBuffer(ByteBuffer, int) — use remaining() instead of capacity()
        MethodNode ui = reqMethod(cn, "uploadIndexBuffer", "(L" + BYTE_BUF + ";I)V");
        InvokeDynamicInsnNode iboLabelIndy = findFirstIndy(ui, "get", "L" + SUPPLIER + ";");
        clearMethod(ui);
        InsnList il = ui.instructions;
        LabelNode lNotSingle = new LabelNode();
        LabelNode lNeedIbo = new LabelNode();
        LabelNode lIboHasSize = new LabelNode();
        LabelNode lIboAlloc = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BLAZE_VBO, "indexCount", "I"));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new InsnNode(I2D));
        il.add(new LdcInsnNode(1.5d));
        il.add(new InsnNode(DMUL));
        il.add(new InsnNode(D2I));
        il.add(new FieldInsnNode(PUTFIELD, BLAZE_VBO, "indexCount", "I"));
        il.add(new FieldInsnNode(GETSTATIC, BLAZE_VBO, "MC_RENDER", "L" + MC_RENDER_WRAPPER + ";"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MC_RENDER_WRAPPER, "useSingleIbo", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lNotSingle));
        il.add(new InsnNode(RETURN));

        il.add(lNotSingle);
        il.add(fullFrame(new Object[] { BLAZE_VBO, BYTE_BUF, INTEGER, INTEGER }));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BLAZE_VBO, "indexGpuBuffer", "L" + GPU_BUF + ";"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, lNeedIbo));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BLAZE_VBO, "indexCount", "I"));
        il.add(new JumpInsnNode(IF_ICMPNE, lNeedIbo));
        il.add(new InsnNode(RETURN));

        il.add(lNeedIbo);
        il.add(fullFrame(new Object[] { BLAZE_VBO, BYTE_BUF, INTEGER, INTEGER, GPU_BUF }));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "limit", "()I", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "position", "()I", false));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IFGT, lIboHasSize));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, BLAZE_VBO, "oalgo$closeIndexBuffer", "()V", false));
        il.add(new InsnNode(RETURN));

        il.add(lIboHasSize);
        il.add(fullFrame(new Object[] { BLAZE_VBO, BYTE_BUF, INTEGER, INTEGER, GPU_BUF, INTEGER }));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, lIboAlloc));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_BUF, "size", "()J", true));
        il.add(new VarInsnNode(LSTORE, 6));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(I2L));
        il.add(new VarInsnNode(LLOAD, 6));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFGT, lIboAlloc));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(I2L));
        il.add(new VarInsnNode(LLOAD, 6));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(LSHR));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFLT, lIboAlloc));
        il.add(new FieldInsnNode(GETSTATIC, BLAZE_VBO, "COMMAND_ENCODER", "L" + CMD_ENC + ";"));
        il.add(new TypeInsnNode(NEW, GPU_SLICE));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(LCONST_0));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(I2L));
        il.add(new MethodInsnNode(INVOKESPECIAL, GPU_SLICE, "<init>", "(L" + GPU_BUF + ";JJ)V", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, CMD_ENC, "writeToBuffer", "(L" + GPU_SLICE + ";L" + BYTE_BUF + ";)V", true));
        il.add(new InsnNode(RETURN));

        il.add(lIboAlloc);
        il.add(fullFrame(new Object[] { BLAZE_VBO, BYTE_BUF, INTEGER, INTEGER, GPU_BUF, INTEGER }));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, BLAZE_VBO, "oalgo$closeIndexBuffer", "()V", false));
        il.add(new FieldInsnNode(GETSTATIC, BLAZE_VBO, "GPU_DEVICE", "L" + GPU_DEV + ";"));
        il.add(iboLabelIndy.clone(Collections.emptyMap()));
        il.add(new IntInsnNode(BIPUSH, 72));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(I2L));
        il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_DEV, "createBuffer", "(L" + SUPPLIER + ";IJ)L" + GPU_BUF + ";", true));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(PUTFIELD, BLAZE_VBO, "indexGpuBuffer", "L" + GPU_BUF + ";"));
        il.add(new FieldInsnNode(GETSTATIC, BLAZE_VBO, "BUFFER_COUNT_REF", "L" + ATOMIC_INT + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "incrementAndGet", "()I", false));
        il.add(new InsnNode(POP));
        il.add(new FieldInsnNode(GETSTATIC, BLAZE_VBO, "COMMAND_ENCODER", "L" + CMD_ENC + ";"));
        il.add(new TypeInsnNode(NEW, GPU_SLICE));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(LCONST_0));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(I2L));
        il.add(new MethodInsnNode(INVOKESPECIAL, GPU_SLICE, "<init>", "(L" + GPU_BUF + ";JJ)V", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, CMD_ENC, "writeToBuffer", "(L" + GPU_SLICE + ";L" + BYTE_BUF + ";)V", true));
        il.add(new InsnNode(RETURN));

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 6. BlazeUniformBufferWrapper: null-safe close() + oalgo$releaseCpuCheckout()
    // -------------------------------------------------------------------------
    static void patchBlazeUniformBufferWrapper(ClassNode cn) {
        if (!hasField(cn, "oalgo$checkoutClosed")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$checkoutClosed", "Z", null, null));
        }

        if (findMethod(cn, "oalgo$releaseCpuCheckout", "()V") == null) {
            MethodNode rel = new MethodNode(ACC_PROTECTED | ACC_SYNTHETIC, "oalgo$releaseCpuCheckout", "()V", null, null);
            InsnList rl = rel.instructions;
            LabelNode lRet = new LabelNode();
            rl.add(new VarInsnNode(ALOAD, 0));
            rl.add(new InsnNode(ACONST_NULL));
            rl.add(new FieldInsnNode(PUTFIELD, BLAZE_UBO, "cpuBuffer", "L" + BYTE_BUF + ";"));
            rl.add(new VarInsnNode(ALOAD, 0));
            rl.add(new InsnNode(ACONST_NULL));
            rl.add(new FieldInsnNode(PUTFIELD, BLAZE_UBO, "uniformBufferBuilder", "Lcom/mojang/blaze3d/buffers/Std140Builder;"));
            rl.add(new VarInsnNode(ALOAD, 0));
            rl.add(new FieldInsnNode(GETFIELD, BLAZE_UBO, "oalgo$checkoutClosed", "Z"));
            rl.add(new JumpInsnNode(IFNE, lRet));
            rl.add(new VarInsnNode(ALOAD, 0));
            rl.add(new FieldInsnNode(GETFIELD, BLAZE_UBO, "byteBufferCheckout", "L" + PHANTOM_CHECKOUT + ";"));
            rl.add(new JumpInsnNode(IFNULL, lRet));
            rl.add(new VarInsnNode(ALOAD, 0));
            rl.add(new InsnNode(ICONST_1));
            rl.add(new FieldInsnNode(PUTFIELD, BLAZE_UBO, "oalgo$checkoutClosed", "Z"));
            rl.add(new VarInsnNode(ALOAD, 0));
            rl.add(new FieldInsnNode(GETFIELD, BLAZE_UBO, "byteBufferCheckout", "L" + PHANTOM_CHECKOUT + ";"));
            rl.add(new MethodInsnNode(INVOKEVIRTUAL, PHANTOM_CHECKOUT, "close", "()V", false));
            rl.add(lRet);
            rl.add(fullFrame(new Object[] { BLAZE_UBO }));
            rl.add(new InsnNode(RETURN));
            cn.methods.add(rel);
        }

        MethodNode close = reqMethod(cn, "close", "()V");
        clearMethod(close);
        InsnList cl = close.instructions;
        LabelNode lAfterGpu = new LabelNode();
        cl.add(new VarInsnNode(ALOAD, 0));
        cl.add(new FieldInsnNode(GETFIELD, BLAZE_UBO, "gpuBuffer", "L" + GPU_BUF + ";"));
        cl.add(new VarInsnNode(ASTORE, 1));
        cl.add(new VarInsnNode(ALOAD, 1));
        cl.add(new JumpInsnNode(IFNULL, lAfterGpu));
        cl.add(new VarInsnNode(ALOAD, 0));
        cl.add(new InsnNode(ACONST_NULL));
        cl.add(new FieldInsnNode(PUTFIELD, BLAZE_UBO, "gpuBuffer", "L" + GPU_BUF + ";"));
        cl.add(new VarInsnNode(ALOAD, 0));
        cl.add(new InsnNode(ACONST_NULL));
        cl.add(new FieldInsnNode(PUTFIELD, BLAZE_UBO, "bufferSlice", "L" + GPU_SLICE + ";"));
        cl.add(new VarInsnNode(ALOAD, 1));
        cl.add(new MethodInsnNode(INVOKEINTERFACE, GPU_BUF, "close", "()V", true));
        cl.add(lAfterGpu);
        cl.add(fullFrame(new Object[] { BLAZE_UBO, GPU_BUF }));
        cl.add(new VarInsnNode(ALOAD, 0));
        cl.add(new MethodInsnNode(INVOKEVIRTUAL, BLAZE_UBO, "oalgo$releaseCpuCheckout", "()V", false));
        cl.add(new InsnNode(RETURN));

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 7. BlazeLodUniformBufferWrapper: release pooled CPU direct ByteBuffers
    //    immediately after one-shot tryUpload().
    // -------------------------------------------------------------------------
    static void patchBlazeLodUniformBufferWrapper(ClassNode cn) {
        MethodNode tu = reqMethod(cn, "tryUpload",
                "(Lcom/seibel/distanthorizons/api/interfaces/render/renderDef/objects/IDhApiTerrainBufferContainer;)V");
        boolean patched = false;
        for (AbstractInsnNode n = tu.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == PUTFIELD && n instanceof FieldInsnNode fi
                    && fi.owner.equals(BLAZE_LOD_UBO) && fi.name.equals("uploaded")) {
                InsnList call = new InsnList();
                call.add(new VarInsnNode(ALOAD, 0));
                call.add(new MethodInsnNode(INVOKEVIRTUAL, BLAZE_UBO, "oalgo$releaseCpuCheckout", "()V", false));
                tu.instructions.insert(n, call);
                patched = true;
                break;
            }
        }
        if (!patched) {
            throw new IllegalStateException("MISSING uploaded=true in BlazeLodUniformBufferWrapper.tryUpload");
        }
        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 8. ColumnRenderView: clear() before pooling + bound COLUMN_VIEW_POOL=512.
    // -------------------------------------------------------------------------
    static void patchColumnRenderView(ClassNode cn) {
        if (!hasField(cn, "oalgo$poolCount")) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    "oalgo$poolCount", "L" + ATOMIC_INT + ";", null, null));
        }
        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        InsnList clAdd = new InsnList();
        clAdd.add(new TypeInsnNode(NEW, ATOMIC_INT));
        clAdd.add(new InsnNode(DUP));
        clAdd.add(new InsnNode(ICONST_0));
        clAdd.add(new MethodInsnNode(INVOKESPECIAL, ATOMIC_INT, "<init>", "(I)V", false));
        clAdd.add(new FieldInsnNode(PUTSTATIC, COL_VIEW, "oalgo$poolCount", "L" + ATOMIC_INT + ";"));
        appendBeforeReturns(clinit, clAdd);

        if (findMethod(cn, "oalgo$pollView", "()L" + OBJECT + ";") == null) {
            MethodNode pv = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$pollView", "()L" + OBJECT + ";", null, null);
            InsnList pl = pv.instructions;
            LabelNode lRet = new LabelNode();
            pl.add(new FieldInsnNode(GETSTATIC, COL_VIEW, "COLUMN_VIEW_POOL", "L" + CLQ + ";"));
            pl.add(new MethodInsnNode(INVOKEVIRTUAL, CLQ, "poll", "()L" + OBJECT + ";", false));
            pl.add(new VarInsnNode(ASTORE, 0));
            pl.add(new VarInsnNode(ALOAD, 0));
            pl.add(new JumpInsnNode(IFNULL, lRet));
            pl.add(new FieldInsnNode(GETSTATIC, COL_VIEW, "oalgo$poolCount", "L" + ATOMIC_INT + ";"));
            pl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "decrementAndGet", "()I", false));
            pl.add(new JumpInsnNode(IFGE, lRet));
            pl.add(new FieldInsnNode(GETSTATIC, COL_VIEW, "oalgo$poolCount", "L" + ATOMIC_INT + ";"));
            pl.add(new InsnNode(ICONST_0));
            pl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "set", "(I)V", false));
            pl.add(lRet);
            pl.add(fullFrame(new Object[] { OBJECT }));
            pl.add(new VarInsnNode(ALOAD, 0));
            pl.add(new InsnNode(ARETURN));
            cn.methods.add(pv);
        }

        MethodNode gp = reqMethod(cn, "getPooled",
                "(Lit/unimi/dsi/fastutil/longs/LongArrayList;Lit/unimi/dsi/fastutil/longs/LongArrayList;IIII)L" + COL_VIEW + ";");
        int replaced = 0;
        for (AbstractInsnNode n = gp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == INVOKEVIRTUAL && n instanceof MethodInsnNode mi
                    && mi.owner.equals(CLQ) && mi.name.equals("poll")) {
                AbstractInsnNode prev = n.getPrevious();
                if (prev instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                        && fi.owner.equals(COL_VIEW) && fi.name.equals("COLUMN_VIEW_POOL")) {
                    gp.instructions.remove(prev);
                    gp.instructions.set(n, new MethodInsnNode(
                            INVOKESTATIC, COL_VIEW, "oalgo$pollView", "()L" + OBJECT + ";", false));
                    replaced++;
                    break;
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("EXPECTED 1 poll() in ColumnRenderView.getPooled, got " + replaced);
        }

        MethodNode close = reqMethod(cn, "close", "()V");
        clearMethod(close);
        InsnList cl = close.instructions;
        LabelNode lDrop = new LabelNode();
        cl.add(new VarInsnNode(ALOAD, 0));
        cl.add(new MethodInsnNode(INVOKEVIRTUAL, COL_VIEW, "clear", "()V", false));
        cl.add(new FieldInsnNode(GETSTATIC, COL_VIEW, "oalgo$poolCount", "L" + ATOMIC_INT + ";"));
        cl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "incrementAndGet", "()I", false));
        cl.add(new IntInsnNode(SIPUSH, 512));
        cl.add(new JumpInsnNode(IF_ICMPGT, lDrop));
        cl.add(new FieldInsnNode(GETSTATIC, COL_VIEW, "COLUMN_VIEW_POOL", "L" + CLQ + ";"));
        cl.add(new VarInsnNode(ALOAD, 0));
        cl.add(new MethodInsnNode(INVOKEVIRTUAL, CLQ, "add", "(L" + OBJECT + ";)Z", false));
        cl.add(new InsnNode(POP));
        cl.add(new InsnNode(RETURN));
        cl.add(lDrop);
        cl.add(fullFrame(new Object[] { COL_VIEW }));
        cl.add(new FieldInsnNode(GETSTATIC, COL_VIEW, "oalgo$poolCount", "L" + ATOMIC_INT + ";"));
        cl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "decrementAndGet", "()I", false));
        cl.add(new InsnNode(POP));
        cl.add(new InsnNode(RETURN));

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 9. ZstdArrayCache: no empty-bucket leaks on get; cap 16 buckets x 8 x 4 MiB.
    // -------------------------------------------------------------------------
    static void patchZstdArrayCache(ClassNode cn) {
        MethodNode get = reqMethod(cn, "get", "(I)L" + BYTE_BUF + ";");
        clearMethod(get);
        InsnList gl = get.instructions;
        LabelNode lAlloc = new LabelNode();
        gl.add(new VarInsnNode(ALOAD, 0));
        gl.add(new FieldInsnNode(GETFIELD, ZSTD_CACHE, "bufferCache", "L" + INT2REF_MAP + ";"));
        gl.add(new VarInsnNode(ILOAD, 1));
        gl.add(new MethodInsnNode(INVOKEVIRTUAL, INT2REF_MAP, "get", "(I)L" + OBJECT + ";", false));
        gl.add(new TypeInsnNode(CHECKCAST, ARRAY_LIST));
        gl.add(new VarInsnNode(ASTORE, 2));
        gl.add(new VarInsnNode(ALOAD, 2));
        gl.add(new JumpInsnNode(IFNULL, lAlloc));
        gl.add(new VarInsnNode(ALOAD, 2));
        gl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        gl.add(new VarInsnNode(ISTORE, 3));
        gl.add(new VarInsnNode(ILOAD, 3));
        gl.add(new JumpInsnNode(IFLE, lAlloc));
        gl.add(new VarInsnNode(ALOAD, 2));
        gl.add(new VarInsnNode(ILOAD, 3));
        gl.add(new InsnNode(ICONST_1));
        gl.add(new InsnNode(ISUB));
        gl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "remove", "(I)L" + OBJECT + ";", false));
        gl.add(new TypeInsnNode(CHECKCAST, BYTE_BUF));
        gl.add(new VarInsnNode(ASTORE, 4));
        gl.add(new VarInsnNode(ALOAD, 4));
        gl.add(new JumpInsnNode(IFNULL, lAlloc));
        gl.add(new VarInsnNode(ALOAD, 4));
        gl.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "clear", "()L" + BYTE_BUF + ";", false));
        gl.add(new InsnNode(POP));
        gl.add(new VarInsnNode(ALOAD, 4));
        gl.add(new InsnNode(ARETURN));
        gl.add(lAlloc);
        gl.add(fullFrame(new Object[] { ZSTD_CACHE, INTEGER, ARRAY_LIST }));
        gl.add(new VarInsnNode(ILOAD, 1));
        gl.add(new MethodInsnNode(INVOKESTATIC, BYTE_BUF, "allocate", "(I)L" + BYTE_BUF + ";", false));
        gl.add(new InsnNode(ARETURN));

        MethodNode rel = reqMethod(cn, "release", "(L" + BYTE_BUF + ";)V");
        clearMethod(rel);
        InsnList rl = rel.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lHaveList = new LabelNode();
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new JumpInsnNode(IFNULL, lRet));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "hasArray", "()Z", false));
        rl.add(new JumpInsnNode(IFEQ, lRet));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "array", "()[B", false));
        rl.add(new InsnNode(ARRAYLENGTH));
        rl.add(new VarInsnNode(ISTORE, 2));
        rl.add(new VarInsnNode(ILOAD, 2));
        rl.add(new LdcInsnNode(4194304));
        rl.add(new JumpInsnNode(IF_ICMPGT, lRet));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new FieldInsnNode(GETFIELD, ZSTD_CACHE, "bufferCache", "L" + INT2REF_MAP + ";"));
        rl.add(new VarInsnNode(ILOAD, 2));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, INT2REF_MAP, "get", "(I)L" + OBJECT + ";", false));
        rl.add(new TypeInsnNode(CHECKCAST, ARRAY_LIST));
        rl.add(new VarInsnNode(ASTORE, 3));
        rl.add(new VarInsnNode(ALOAD, 3));
        rl.add(new JumpInsnNode(IFNONNULL, lHaveList));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new FieldInsnNode(GETFIELD, ZSTD_CACHE, "bufferCache", "L" + INT2REF_MAP + ";"));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, INT2REF_MAP, "size", "()I", false));
        rl.add(new IntInsnNode(BIPUSH, 16));
        rl.add(new JumpInsnNode(IF_ICMPGE, lRet));
        rl.add(new TypeInsnNode(NEW, ARRAY_LIST));
        rl.add(new InsnNode(DUP));
        rl.add(new InsnNode(ICONST_4));
        rl.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        rl.add(new VarInsnNode(ASTORE, 3));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new FieldInsnNode(GETFIELD, ZSTD_CACHE, "bufferCache", "L" + INT2REF_MAP + ";"));
        rl.add(new VarInsnNode(ILOAD, 2));
        rl.add(new VarInsnNode(ALOAD, 3));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, INT2REF_MAP, "put", "(IL" + OBJECT + ";)L" + OBJECT + ";", false));
        rl.add(new InsnNode(POP));
        rl.add(lHaveList);
        rl.add(fullFrame(new Object[] { ZSTD_CACHE, BYTE_BUF, INTEGER, ARRAY_LIST }));
        rl.add(new VarInsnNode(ALOAD, 3));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        rl.add(new IntInsnNode(BIPUSH, 8));
        rl.add(new JumpInsnNode(IF_ICMPGE, lRet));
        rl.add(new VarInsnNode(ALOAD, 3));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJECT + ";)Z", false));
        rl.add(new InsnNode(POP));
        rl.add(lRet);
        rl.add(fullFrame(new Object[] { ZSTD_CACHE, BYTE_BUF }));
        rl.add(new InsnNode(RETURN));

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 10. LzmaArrayCache: no empty-bucket leaks on get; cap 16 x 8 x 4 MiB.
    // -------------------------------------------------------------------------
    static void patchLzmaGet(ClassNode cn, String methodName, String fieldName, String arrDesc, int newArrType, String fillDesc) {
        MethodNode m = reqMethod(cn, methodName, "(IZ)" + arrDesc);
        clearMethod(m);
        InsnList gl = m.instructions;
        LabelNode lAlloc = new LabelNode();
        LabelNode lNoFill = new LabelNode();
        gl.add(new VarInsnNode(ALOAD, 0));
        gl.add(new FieldInsnNode(GETFIELD, LZMA_CACHE, fieldName, "L" + INT2REF_MAP + ";"));
        gl.add(new VarInsnNode(ILOAD, 1));
        gl.add(new MethodInsnNode(INVOKEVIRTUAL, INT2REF_MAP, "get", "(I)L" + OBJECT + ";", false));
        gl.add(new TypeInsnNode(CHECKCAST, ARRAY_LIST));
        gl.add(new VarInsnNode(ASTORE, 3));
        gl.add(new VarInsnNode(ALOAD, 3));
        gl.add(new JumpInsnNode(IFNULL, lAlloc));
        gl.add(new VarInsnNode(ALOAD, 3));
        gl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        gl.add(new VarInsnNode(ISTORE, 4));
        gl.add(new VarInsnNode(ILOAD, 4));
        gl.add(new JumpInsnNode(IFLE, lAlloc));
        gl.add(new VarInsnNode(ALOAD, 3));
        gl.add(new VarInsnNode(ILOAD, 4));
        gl.add(new InsnNode(ICONST_1));
        gl.add(new InsnNode(ISUB));
        gl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "remove", "(I)L" + OBJECT + ";", false));
        gl.add(new TypeInsnNode(CHECKCAST, arrDesc));
        gl.add(new VarInsnNode(ASTORE, 5));
        gl.add(new VarInsnNode(ALOAD, 5));
        gl.add(new JumpInsnNode(IFNULL, lAlloc));
        gl.add(new VarInsnNode(ILOAD, 2));
        gl.add(new JumpInsnNode(IFEQ, lNoFill));
        gl.add(new VarInsnNode(ALOAD, 5));
        gl.add(new InsnNode(ICONST_0));
        gl.add(new MethodInsnNode(INVOKESTATIC, "java/util/Arrays", "fill", fillDesc, false));
        gl.add(lNoFill);
        gl.add(fullFrame(new Object[] { LZMA_CACHE, INTEGER, INTEGER, ARRAY_LIST, INTEGER, arrDesc }));
        gl.add(new VarInsnNode(ALOAD, 5));
        gl.add(new InsnNode(ARETURN));
        gl.add(lAlloc);
        gl.add(fullFrame(new Object[] { LZMA_CACHE, INTEGER, INTEGER, ARRAY_LIST }));
        gl.add(new VarInsnNode(ILOAD, 1));
        gl.add(new IntInsnNode(NEWARRAY, newArrType));
        gl.add(new InsnNode(ARETURN));
    }

    static void patchLzmaPut(ClassNode cn, String fieldName, String arrDesc, int maxElems) {
        MethodNode m = reqMethod(cn, "putArray", "(" + arrDesc + ")V");
        clearMethod(m);
        InsnList rl = m.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lHaveList = new LabelNode();
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new JumpInsnNode(IFNULL, lRet));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new InsnNode(ARRAYLENGTH));
        rl.add(new VarInsnNode(ISTORE, 2));
        rl.add(new VarInsnNode(ILOAD, 2));
        rl.add(new LdcInsnNode(maxElems));
        rl.add(new JumpInsnNode(IF_ICMPGT, lRet));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new FieldInsnNode(GETFIELD, LZMA_CACHE, fieldName, "L" + INT2REF_MAP + ";"));
        rl.add(new VarInsnNode(ILOAD, 2));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, INT2REF_MAP, "get", "(I)L" + OBJECT + ";", false));
        rl.add(new TypeInsnNode(CHECKCAST, ARRAY_LIST));
        rl.add(new VarInsnNode(ASTORE, 3));
        rl.add(new VarInsnNode(ALOAD, 3));
        rl.add(new JumpInsnNode(IFNONNULL, lHaveList));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new FieldInsnNode(GETFIELD, LZMA_CACHE, fieldName, "L" + INT2REF_MAP + ";"));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, INT2REF_MAP, "size", "()I", false));
        rl.add(new IntInsnNode(BIPUSH, 16));
        rl.add(new JumpInsnNode(IF_ICMPGE, lRet));
        rl.add(new TypeInsnNode(NEW, ARRAY_LIST));
        rl.add(new InsnNode(DUP));
        rl.add(new InsnNode(ICONST_4));
        rl.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        rl.add(new VarInsnNode(ASTORE, 3));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new FieldInsnNode(GETFIELD, LZMA_CACHE, fieldName, "L" + INT2REF_MAP + ";"));
        rl.add(new VarInsnNode(ILOAD, 2));
        rl.add(new VarInsnNode(ALOAD, 3));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, INT2REF_MAP, "put", "(IL" + OBJECT + ";)L" + OBJECT + ";", false));
        rl.add(new InsnNode(POP));
        rl.add(lHaveList);
        rl.add(fullFrame(new Object[] { LZMA_CACHE, arrDesc, INTEGER, ARRAY_LIST }));
        rl.add(new VarInsnNode(ALOAD, 3));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        rl.add(new IntInsnNode(BIPUSH, 8));
        rl.add(new JumpInsnNode(IF_ICMPGE, lRet));
        rl.add(new VarInsnNode(ALOAD, 3));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJECT + ";)Z", false));
        rl.add(new InsnNode(POP));
        rl.add(lRet);
        rl.add(fullFrame(new Object[] { LZMA_CACHE, arrDesc }));
        rl.add(new InsnNode(RETURN));
    }

    static void patchLzmaArrayCache(ClassNode cn) {
        patchLzmaGet(cn, "getByteArray", "byteCache", "[B", T_BYTE, "([BB)V");
        patchLzmaGet(cn, "getIntArray", "intCache", "[I", T_INT, "([II)V");
        patchLzmaPut(cn, "byteCache", "[B", 4194304);
        patchLzmaPut(cn, "intCache", "[I", 1048576);
        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 11. PriorityTaskPicker$Executor: unregister ConfigEntry listener on
    //     shutdown/shutdownNow + 30s allowCoreThreadTimeOut(true).
    // -------------------------------------------------------------------------
    static void patchPriorityTaskPickerExecutor(ClassNode cn) {
        if (findMethod(cn, "oalgo$configureExecutor", "(L" + RATE_LIMITED + ";)L" + RATE_LIMITED + ";") == null) {
            MethodNode cfg = new MethodNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$configureExecutor", "(L" + RATE_LIMITED + ";)L" + RATE_LIMITED + ";", null, null);
            InsnList cl = cfg.instructions;
            cl.add(new VarInsnNode(ALOAD, 0));
            cl.add(new LdcInsnNode(30L));
            cl.add(new FieldInsnNode(GETSTATIC, TIME_UNIT, "SECONDS", "L" + TIME_UNIT + ";"));
            cl.add(new MethodInsnNode(INVOKEVIRTUAL, RATE_LIMITED, "setKeepAliveTime", "(JL" + TIME_UNIT + ";)V", false));
            cl.add(new VarInsnNode(ALOAD, 0));
            cl.add(new InsnNode(ICONST_1));
            cl.add(new MethodInsnNode(INVOKEVIRTUAL, RATE_LIMITED, "allowCoreThreadTimeOut", "(Z)V", false));
            cl.add(new VarInsnNode(ALOAD, 0));
            cl.add(new InsnNode(ARETURN));
            cn.methods.add(cfg);
        }

        if (findMethod(cn, "oalgo$detachListener", "(L" + PTP_EXEC + ";)V") == null) {
            MethodNode det = new MethodNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$detachListener", "(L" + PTP_EXEC + ";)V", null, null);
            InsnList dl = det.instructions;
            dl.add(new FieldInsnNode(GETSTATIC, CFG_MULTITHREAD, "numberOfThreads", "L" + CFG_ENTRY + ";"));
            dl.add(new VarInsnNode(ALOAD, 0));
            dl.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "removeListener", "(L" + CFG_LISTENER + ";)V", false));
            dl.add(new InsnNode(RETURN));
            cn.methods.add(det);
        }

        MethodNode create = reqMethod(cn, "createThreadPool", "()L" + RATE_LIMITED + ";");
        int retCount = 0;
        for (AbstractInsnNode n = create.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == ARETURN) {
                create.instructions.insertBefore(n, new MethodInsnNode(
                        INVOKESTATIC, PTP_EXEC, "oalgo$configureExecutor",
                        "(L" + RATE_LIMITED + ";)L" + RATE_LIMITED + ";", false));
                retCount++;
            }
        }
        if (retCount < 1) {
            throw new IllegalStateException("MISSING ARETURN in PriorityTaskPicker$Executor.createThreadPool");
        }

        for (String name : new String[] { "shutdown", "shutdownNow" }) {
            String desc = name.equals("shutdown") ? "()V" : "()Ljava/util/List;";
            MethodNode sm = reqMethod(cn, name, desc);
            InsnList hook = new InsnList();
            hook.add(new VarInsnNode(ALOAD, 0));
            hook.add(new MethodInsnNode(INVOKESTATIC, PTP_EXEC, "oalgo$detachListener", "(L" + PTP_EXEC + ";)V", false));
            sm.instructions.insert(hook);
        }

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 12. ThreadPoolUtil: shutdown old networkClientHandlerThreadPool on re-init,
    //     null-guard shutdownThreadPools(), clear taskPicker reference.
    // -------------------------------------------------------------------------
    static void patchThreadPoolUtil(ClassNode cn) {
        if (findMethod(cn, "oalgo$shutdownOldNettyPool", "()V") == null) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$shutdownOldNettyPool", "()V", null, null);
            InsnList hl = h.instructions;
            LabelNode lRet = new LabelNode();
            hl.add(new FieldInsnNode(GETSTATIC, THREAD_POOL_UTIL, "networkClientHandlerThreadPool", "L" + TPE + ";"));
            hl.add(new VarInsnNode(ASTORE, 0));
            hl.add(new VarInsnNode(ALOAD, 0));
            hl.add(new JumpInsnNode(IFNULL, lRet));
            hl.add(new VarInsnNode(ALOAD, 0));
            hl.add(new MethodInsnNode(INVOKEVIRTUAL, TPE, "shutdownNow", "()Ljava/util/List;", false));
            hl.add(new InsnNode(POP));
            hl.add(lRet);
            hl.add(fullFrame(new Object[] { TPE }));
            hl.add(new InsnNode(RETURN));
            cn.methods.add(h);
        }

        MethodNode setup = reqMethod(cn, "setupThreadPools", "()V");
        boolean netHooked = false;
        for (AbstractInsnNode n = setup.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "Network Client Handler".equals(ldc.cst)) {
                setup.instructions.insertBefore(n, new MethodInsnNode(
                        INVOKESTATIC, THREAD_POOL_UTIL, "oalgo$shutdownOldNettyPool", "()V", false));
                netHooked = true;
                break;
            }
        }
        if (!netHooked) {
            throw new IllegalStateException("MISSING 'Network Client Handler' in ThreadPoolUtil.setupThreadPools");
        }

        MethodNode sd = reqMethod(cn, "shutdownThreadPools", "()V");
        clearMethod(sd);
        InsnList sl = sd.instructions;
        LabelNode lTp = new LabelNode();
        LabelNode lBc = new LabelNode();
        LabelNode lDm = new LabelNode();
        LabelNode lEnd = new LabelNode();

        sl.add(new FieldInsnNode(GETSTATIC, THREAD_POOL_UTIL, "networkClientHandlerThreadPool", "L" + TPE + ";"));
        sl.add(new VarInsnNode(ASTORE, 0));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new JumpInsnNode(IFNULL, lTp));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new MethodInsnNode(INVOKEVIRTUAL, TPE, "shutdownNow", "()Ljava/util/List;", false));
        sl.add(new InsnNode(POP));

        sl.add(lTp);
        sl.add(fullFrame(new Object[] { TPE }));
        sl.add(new FieldInsnNode(GETSTATIC, THREAD_POOL_UTIL, "taskPicker", "L" + PTP + ";"));
        sl.add(new VarInsnNode(ASTORE, 1));
        sl.add(new InsnNode(ACONST_NULL));
        sl.add(new FieldInsnNode(PUTSTATIC, THREAD_POOL_UTIL, "taskPicker", "L" + PTP + ";"));
        sl.add(new VarInsnNode(ALOAD, 1));
        sl.add(new JumpInsnNode(IFNULL, lBc));
        sl.add(new VarInsnNode(ALOAD, 1));
        sl.add(new MethodInsnNode(INVOKEVIRTUAL, PTP, "shutdownNow", "()V", false));

        sl.add(lBc);
        sl.add(fullFrame(new Object[] { TPE, PTP }));
        sl.add(new FieldInsnNode(GETSTATIC, THREAD_POOL_UTIL, "beaconCullingThreadPool", "L" + TPE + ";"));
        sl.add(new VarInsnNode(ASTORE, 0));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new JumpInsnNode(IFNULL, lDm));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new MethodInsnNode(INVOKEVIRTUAL, TPE, "shutdown", "()V", false));

        sl.add(lDm);
        sl.add(fullFrame(new Object[] { TPE, PTP }));
        sl.add(new FieldInsnNode(GETSTATIC, THREAD_POOL_UTIL, "fullDataMigrationThreadPool", "L" + TPE + ";"));
        sl.add(new VarInsnNode(ASTORE, 0));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new JumpInsnNode(IFNULL, lEnd));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new MethodInsnNode(INVOKEVIRTUAL, TPE, "shutdown", "()V", false));

        sl.add(lEnd);
        sl.add(fullFrame(new Object[] { TPE, PTP }));
        sl.add(new InsnNode(RETURN));

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 13. RateLimitedThreadPoolExecutor: guard ratio <= 0 / NaN / >= 1 and skip
    //     Thread.sleep(0).
    // -------------------------------------------------------------------------
    static void patchRateLimited(ClassNode cn) {
        MethodNode m = reqMethod(cn, "oalgo$afterExecuteImpl", "(Ljava/lang/Runnable;Ljava/lang/Throwable;)V");
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lRet = new LabelNode();
        LabelNode lCompute = new LabelNode();
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/InterruptedException"));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, TPE, "afterExecute", "(Ljava/lang/Runnable;Ljava/lang/Throwable;)V", false));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, RATE_LIMITED, "runTimeRatioConfig", "L" + CFG_ENTRY + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()L" + OBJECT + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Double"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        il.add(new VarInsnNode(DSTORE, 3));

        // if (!(ratio > 0.0) || ratio >= 1.0) return;  (also handles NaN!)
        il.add(new VarInsnNode(DLOAD, 3));
        il.add(new InsnNode(DCONST_0));
        il.add(new InsnNode(DCMPL));
        il.add(new JumpInsnNode(IFLE, lRet));
        il.add(new VarInsnNode(DLOAD, 3));
        il.add(new InsnNode(DCONST_1));
        il.add(new InsnNode(DCMPL));
        il.add(new JumpInsnNode(IFLT, lCompute));
        il.add(new InsnNode(RETURN));

        il.add(lCompute);
        il.add(fullFrame(new Object[] { RATE_LIMITED, "java/lang/Runnable", "java/lang/Throwable", DOUBLE }));
        il.add(lTryStart);
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "nanoTime", "()J", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, RATE_LIMITED, "runStartTime", "L" + THREAD_LOCAL + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "get", "()L" + OBJECT + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Long"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
        il.add(new InsnNode(LSUB));
        il.add(new VarInsnNode(LSTORE, 5));

        il.add(new FieldInsnNode(GETSTATIC, TIME_UNIT, "NANOSECONDS", "L" + TIME_UNIT + ";"));
        il.add(new VarInsnNode(LLOAD, 5));
        il.add(new InsnNode(L2D));
        il.add(new VarInsnNode(DLOAD, 3));
        il.add(new InsnNode(DDIV));
        il.add(new VarInsnNode(LLOAD, 5));
        il.add(new InsnNode(L2D));
        il.add(new InsnNode(DSUB));
        il.add(new InsnNode(D2L));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TIME_UNIT, "toMillis", "(J)J", false));
        il.add(new VarInsnNode(LSTORE, 7));

        il.add(new VarInsnNode(LLOAD, 7));
        il.add(new InsnNode(LCONST_0));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFLE, lTryEnd));
        il.add(new VarInsnNode(LLOAD, 7));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Thread", "sleep", "(J)V", false));
        il.add(lTryEnd);
        il.add(fullFrame(new Object[] { RATE_LIMITED, "java/lang/Runnable", "java/lang/Throwable", DOUBLE }));
        il.add(new JumpInsnNode(GOTO, lRet));

        il.add(lCatch);
        il.add(fullFrame(new Object[] { RATE_LIMITED, "java/lang/Runnable", "java/lang/Throwable", DOUBLE }, "java/lang/InterruptedException"));
        il.add(new InsnNode(POP));

        il.add(lRet);
        il.add(fullFrame(new Object[] { RATE_LIMITED, "java/lang/Runnable", "java/lang/Throwable", DOUBLE }));
        il.add(new InsnNode(RETURN));

        addMarker(cn);
    }

    static byte[] transform(String entryName, byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return null; // Already patched

        switch (entryName) {
            case BYTE_BUF_WRAPPER + ".class" -> patchByteBufferCheckoutWrapper(cn);
            case PHANTOM_POOL + ".class" -> patchPhantomArrayListPool(cn);
            case ABS_REPO + ".class" -> patchAbstractDhRepo(cn);
            case LOD_QUAD_BUILDER + ".class" -> patchLodQuadBuilder(cn);
            case BLAZE_VBO + ".class" -> patchBlazeVertexBufferWrapper(cn);
            case BLAZE_UBO + ".class" -> patchBlazeUniformBufferWrapper(cn);
            case BLAZE_LOD_UBO + ".class" -> patchBlazeLodUniformBufferWrapper(cn);
            case COL_VIEW + ".class" -> patchColumnRenderView(cn);
            case ZSTD_CACHE + ".class" -> patchZstdArrayCache(cn);
            case LZMA_CACHE + ".class" -> patchLzmaArrayCache(cn);
            case PTP_EXEC + ".class" -> patchPriorityTaskPickerExecutor(cn);
            case THREAD_POOL_UTIL + ".class" -> patchThreadPoolUtil(cn);
            case RATE_LIMITED + ".class" -> patchRateLimited(cn);
            default -> { return null; }
        }
        return writeAndVerify(cr, cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int modified = 0;
        for (int i = 3; i < args.length; i++) {
            String rel = args[i];
            Path src = inDir.resolve(rel);
            byte[] raw = Files.readAllBytes(src);
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode();
            cr.accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
            boolean patched = hasField(cn, MARKER);
            if ("check".equals(mode)) {
                System.out.println((patched ? "APPLIED " : "PENDING ") + rel);
                if (!patched) modified++;
            } else {
                if (!patched) {
                    byte[] out = transform(rel, raw);
                    if (out == null) throw new IllegalStateException("Transform returned null for " + rel);
                    Path dst = outDir.resolve(rel);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                    System.out.println("PATCHED " + rel + " (" + raw.length + " -> " + out.length + " B)");
                    modified++;
                } else {
                    System.out.println("ALREADY " + rel);
                }
            }
        }
        if ("check".equals(mode)) {
            System.out.println("PENDING_COUNT=" + modified);
            System.exit(modified == 0 ? 0 : 1);
        }
        System.out.println("MODIFIED_COUNT=" + modified);
    }
}
"""


def resolve_jar(target: Path) -> Path:
    if target.is_file():
        return target
    if target.is_dir():
        cand = target / DH_JAR
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"Cannot locate {DH_JAR} at {target}")


def run_java_stage(mode: str, jar_path: Path, asm_dir: str | None) -> tuple[int, dict[str, bytes], str]:
    asm_jars = find_asm_jars(asm_dir)
    asm_cp = os.pathsep.join(str(j) for j in asm_jars)
    javac_exe, java_exe = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="s70_dh_mem_") as td:
        tdir = Path(td)
        in_dir = tdir / "in"
        out_dir = tdir / "out"
        src_file = tdir / "PatchS70DhMemory.java"
        src_file.write_text(JAVA_SOURCE, encoding="utf-8")

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    raise FileNotFoundError(f"Missing target class in {jar_path.name}: {rel}")
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))

        c_res = subprocess.run(
            [javac_exe, "-cp", asm_cp, "-d", str(tdir), str(src_file)],
            capture_output=True, text=True, errors="replace",
        )
        if c_res.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c_res.stdout}\n{c_res.stderr}")

        cmd = [java_exe, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "PatchS70DhMemory", mode, str(in_dir), str(out_dir), *TARGET_CLASSES]
        r_res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
        replacements: dict[str, bytes] = {}
        if mode == "apply" and r_res.returncode == 0:
            for rel in TARGET_CLASSES:
                cand = out_dir / rel
                if cand.is_file():
                    replacements[rel] = cand.read_bytes()
        return r_res.returncode, replacements, (r_res.stdout + r_res.stderr).strip()


def rewrite_jar_clean(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_name(jar_path.name + ".s70tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                if is_signature_entry(fn):
                    continue
                if fn in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {fn}")
                seen.add(fn)
                data = replacements.get(fn)
                if data is None:
                    data = zin.read(fn)
                fn_low = fn.lower()
                compress = (
                    zipfile.ZIP_STORED
                    if (info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")) or info.compress_type == zipfile.ZIP_STORED)
                    else zipfile.ZIP_DEFLATED
                )
                out_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                out_info.compress_type = compress
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b""
                zout.writestr(out_info, data, compress_type=compress)
        verify_zip_integrity(tmp_jar)
        os.replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            try:
                tmp_jar.unlink()
            except OSError:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft s70-dh-2 DistantHorizons memory/VRAM/SQLite/pool patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_DIR", help="Check if all 13 DH memory optimizations are applied (read-only)")
    mode.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply all 13 DH memory optimizations in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars")
    args = parser.parse_args()

    if args.check:
        jar = resolve_jar(Path(args.check))
        rc, _, out = run_java_stage("check", jar, args.asm_dir)
        print(out)
        print(f"CHECK {jar.name}: {'APPLIED' if rc == 0 else 'MISSING'}")
        return 0 if rc == 0 else 1

    jar = resolve_jar(Path(args.apply))
    rc, repls, out = run_java_stage("apply", jar, args.asm_dir)
    print(out)
    if rc != 0:
        return rc
    if repls:
        rewrite_jar_clean(jar, repls)
        print(f"APPLY {jar.name}: PATCHED {len(repls)} classes")
    else:
        print(f"APPLY {jar.name}: ALREADY_APPLIED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
