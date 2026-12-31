#!/usr/bin/env python3
"""Distant Horizons 3.4.1 DirectByteBuffer pool cap & right-sizing patcher (MC 26.4 / Java 25).

Fixes `java.lang.OutOfMemoryError: Direct buffer memory` in DistantHorizons-3.4.1-26.4-*.jar
even on clients running an older launcher with `-XX:MaxDirectMemorySize=2G` and
`-XX:+DisableExplicitGC`:

  1. `ByteBufferCheckoutWrapper.clearAndSetSize(int)`:
     - Fixes upstream checking `this.size < newSize` instead of `this.buffer.capacity() < newSize`,
       which discarded and reallocated large DirectByteBuffers on every size dip/rise (leaking
       off-heap direct memory whenever explicit GC was disabled).
     - Uses `ByteBuffer.slice(0, newSize).order(nativeOrder())` when `newSize != this.size`
       (zero direct-memory allocation, exact `capacity() == newSize` for Vulkan/Blaze callers)
       and `bufferSlice.clear()` (zero heap allocation) when `newSize == this.size`.
     - Shrinks >4 MiB outlier buffers when requested <=2 MiB.
  2. `OalgoTrackedSoftRef` (emitted `SoftReference` subclass) + `PhantomArrayListCheckout`:
     - Tracks exact pooled DirectByteBuffer capacity per checkout on `ownerSoftReference` so
       accounting stays 100% drift-free even if GC clears a `SoftReference` in the queue.
     - Guards `returnCheckout` with an atomic `inPool` CAS flag (prevents double-return /
       aliasing / use-after-free across concurrent threads).
     - Trims excess >4 ByteBuffer wrappers per checkout and drops >4 MiB single direct buffers
       before pooling.
  3. `PhantomArrayListPool`:
     - Enforces lock-free CAS byte caps on retained pooled DirectByteBuffers:
       per-pool cap (default 48 MiB) AND global cap across all pools combined (default 96 MiB,
       64 MiB in Potato Mode, overrideable via `-Doalgo.dh.maxPooledDirectMb=16..256`), plus
       checkout count bounds (32 for ByteBuffer-bearing checkouts, 64 for primitive arrays).
     - Clears direct buffer references on rejected excess checkouts so `SoftReference` never
       pins dead off-heap buffers.
     - Preserves all prior DH patcher hooks (`oalgo$poolAdd`/`Size`/`Get`,
       `runPhantomReferenceCleanupLoop`, `LodBufferContainer`, `LodRenderSection`, etc.).
  4. `LodQuadBuilder.makeVertexBuffers(...)`:
     - Sizes vertex DirectByteBuffers to power-of-two/bucketed capacities matching the section's
       actual quad count (`16 KiB` / `64 KiB` / `256 KiB` / `512 KiB` / `1 MiB` / `maxBufferByteSize`)
       instead of unconditionally allocating 2.0 MiB for tiny transparent/without-SSAO sections.

Hard ASM invariants:
  - OW2 ASM 9.x (`ASM9`), `ClassReader.accept(cn, 0)` (NO `EXPAND_FRAMES`).
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY on existing classes (NEVER `COMPUTE_FRAMES`).
  - Explicit `Opcodes.F_FULL` `FrameNode`s verified with `CheckClassAdapter` + `BasicVerifier`
    + raw binary duplicate `(name, desc)` member check + classfile `major <= 69`.
  - Strips `.SF`/`.RSA`/`.DSA`/`.EC` signatures, preserves `ZIP_STORED` on nested JiJ JARs
    and directories, deterministic output, atomic replace, `testzip()` verified.

Usage:
  python port/tools/patch_dh_directmem_pool_cap_26_4.py --check <jar-or-dir>... [--asm-dir <dir>]
  python port/tools/patch_dh_directmem_pool_cap_26_4.py --apply <jar-or-dir>... [--asm-dir <dir>]
  python port/tools/patch_dh_directmem_pool_cap_26_4.py --self-test [--jar <real-dh-jar>] [--asm-dir <dir>]
Exit codes: 0 = clean/applied/pass, 1 = pending (--check), 2 = error.
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

MARKER_FIELD = "oalgo$dhDirectMemPoolCapV1"
FIXED_DT = (1980, 1, 1, 0, 0, 0)

CLS_WRAPPER = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/ByteBufferCheckoutWrapper.class"
CLS_CHECKOUT = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListCheckout.class"
CLS_POOL = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListPool.class"
CLS_QUAD_BUILDER = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/LodQuadBuilder.class"
CLS_TRACKED_REF = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/OalgoTrackedSoftRef.class"

REQUIRED_CLASSES = (CLS_WRAPPER, CLS_CHECKOUT, CLS_POOL, CLS_QUAD_BUILDER)

JAVA_PATCHER_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchDhDirectMemPoolCap implements Opcodes {
    static final String MARKER = "oalgo$dhDirectMemPoolCapV1";

    static final String PKG_POOL = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/";
    static final String WRAPPER = PKG_POOL + "ByteBufferCheckoutWrapper";
    static final String CHECKOUT = PKG_POOL + "PhantomArrayListCheckout";
    static final String POOL = PKG_POOL + "PhantomArrayListPool";
    static final String STAT_TRACKER = PKG_POOL + "PhantomArrayListPoolStatTracker";
    static final String TRACKED_REF = PKG_POOL + "OalgoTrackedSoftRef";

    static final String QUAD_BUILDER = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/LodQuadBuilder";
    static final String BUFFER_QUAD = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/BufferQuad";
    static final String VERTEX_FMT = "com/seibel/distanthorizons/api/enums/rendering/EDhApiTerrainVertexFormat";

    static final String OBJECT = "java/lang/Object";
    static final String STRING = "java/lang/String";
    static final String SYSTEM = "java/lang/System";
    static final String LONG_CLS = "java/lang/Long";
    static final String MATH = "java/lang/Math";
    static final String THROWABLE = "java/lang/Throwable";
    static final String SOFT_REF = "java/lang/ref/SoftReference";
    static final String BYTE_BUF = "java/nio/ByteBuffer";
    static final String BYTE_ORDER = "java/nio/ByteOrder";
    static final String ARRAY_LIST = "java/util/ArrayList";
    static final String CLQ = "java/util/concurrent/ConcurrentLinkedQueue";
    static final String ATOMIC_INT = "java/util/concurrent/atomic/AtomicInteger";
    static final String ATOMIC_LONG = "java/util/concurrent/atomic/AtomicLong";
    static final String ATOMIC_BOOL = "java/util/concurrent/atomic/AtomicBoolean";
    static final String ILLEGAL_ARG = "java/lang/IllegalArgumentException";

    static final int MAX_BB_PER_CHECKOUT = 4;
    static final int MAX_SINGLE_BB_BYTES = 4 * 1024 * 1024;       // 4 MiB
    static final int SHRINK_RETAIN_THRESHOLD = 2 * 1024 * 1024;   // 2 MiB
    static final int MAX_BB_POOLED_CHECKOUTS = 32;
    static final int MAX_ARRAY_POOLED_CHECKOUTS = 64;
    static final long DEFAULT_GLOBAL_CAP_MB = 96L;
    static final long POTATO_GLOBAL_CAP_MB = 64L;
    static final long MIN_GLOBAL_CAP_MB = 16L;
    static final long MAX_GLOBAL_CAP_MB = 256L;

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchDhDirectMemPoolCap <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        pending += processTrackedRef(inDir, outDir, apply);
        pending += processClass(inDir, outDir, WRAPPER + ".class", apply, PatchDhDirectMemPoolCap::patchWrapper);
        pending += processClass(inDir, outDir, CHECKOUT + ".class", apply, PatchDhDirectMemPoolCap::patchCheckout);
        pending += processClass(inDir, outDir, POOL + ".class", apply, PatchDhDirectMemPoolCap::patchPool);
        pending += processClass(inDir, outDir, QUAD_BUILDER + ".class", apply, PatchDhDirectMemPoolCap::patchQuadBuilder);

        if (!apply) {
            System.out.println("PENDING=" + pending);
            System.exit(pending == 0 ? 0 : 1);
        }
        System.out.println("APPLIED=" + pending);
    }

    @FunctionalInterface
    interface ClassPatch {
        void apply(ClassNode cn);
    }

    static int processClass(Path inDir, Path outDir, String rel, boolean apply, ClassPatch patch) throws Exception {
        Path inPath = inDir.resolve(rel);
        if (!Files.isRegularFile(inPath)) {
            throw new IllegalStateException("MISSING_CLASS " + rel);
        }
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM9);
        // HARD INVARIANT: flags = 0 (NO EXPAND_FRAMES)
        cr.accept(cn, 0);
        if (hasField(cn, MARKER, "Z")) {
            if (!apply) {
                verifyClassBytes(rel, raw);
            }
            return 0;
        }
        if (!apply) {
            return 1;
        }
        patch.apply(cn);
        addMarker(cn);
        checkUniqueMembers(cn);
        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY (NEVER COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(rel, out);
        Path outPath = outDir.resolve(rel);
        Files.createDirectories(outPath.getParent());
        Files.write(outPath, out);
        return 1;
    }

    static int processTrackedRef(Path inDir, Path outDir, boolean apply) throws Exception {
        String rel = TRACKED_REF + ".class";
        Path inPath = inDir.resolve(rel);
        if (Files.isRegularFile(inPath)) {
            if (!apply) {
                verifyClassBytes(rel, Files.readAllBytes(inPath));
            }
            return 0;
        }
        if (!apply) {
            return 1;
        }
        byte[] bytes = buildTrackedSoftRefClass();
        verifyClassBytes(rel, bytes);
        Path outPath = outDir.resolve(rel);
        Files.createDirectories(outPath.getParent());
        Files.write(outPath, bytes);
        return 1;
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

    static void verifyClassBytes(String rel, byte[] bytes) throws Exception {
        if (bytes.length < 8) {
            throw new IllegalStateException("TRUNCATED_CLASS " + rel);
        }
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("CLASS_MAJOR_GT_69 " + rel + " major=" + major);
        }
        ClassNode vcn = new ClassNode(ASM9);
        new ClassReader(bytes).accept(new CheckClassAdapter(vcn, false), 0);
        checkUniqueMembers(vcn);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || m.instructions == null || m.instructions.size() == 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(vcn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                        "BasicVerifier FAIL " + vcn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && (desc == null || f.desc.equals(desc))) return true;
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
        if (!hasField(cn, MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER, "Z", null, Integer.valueOf(1)));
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

    static AbstractInsnNode findSuperInit(MethodNode ctor, String superOwner) {
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == INVOKESPECIAL && n instanceof MethodInsnNode mi
                    && mi.owner.equals(superOwner) && mi.name.equals("<init>")) {
                return n;
            }
        }
        throw new IllegalStateException("MISSING_SUPER_INIT " + superOwner + " in " + ctor.name + ctor.desc);
    }

    static void insertBeforeReturns(MethodNode m, InsnList snippet) {
        List<AbstractInsnNode> rets = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == RETURN) rets.add(n);
        }
        if (rets.isEmpty()) {
            throw new IllegalStateException("NO_RETURN in " + m.name + m.desc);
        }
        for (AbstractInsnNode r : rets) {
            InsnList copy = new InsnList();
            Map<LabelNode, LabelNode> lmap = new HashMap<>();
            for (AbstractInsnNode s = snippet.getFirst(); s != null; s = s.getNext()) {
                if (s instanceof LabelNode l) lmap.put(l, new LabelNode());
            }
            for (AbstractInsnNode s = snippet.getFirst(); s != null; s = s.getNext()) {
                copy.add(s.clone(lmap));
            }
            m.instructions.insertBefore(r, copy);
        }
    }

    // =========================================================================
    // 1. OalgoTrackedSoftRef extends SoftReference (zero branches, major 65)
    // =========================================================================
    static byte[] buildTrackedSoftRefClass() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_FINAL | ACC_SUPER | ACC_SYNTHETIC, TRACKED_REF, null, SOFT_REF, null);

        cw.visitField(ACC_PRIVATE | ACC_FINAL, "trackedBytes", "L" + ATOMIC_LONG + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "inPool", "L" + ATOMIC_BOOL + ";", null, null).visitEnd();

        // <init>(Object referent)
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "(L" + OBJECT + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKESPECIAL, SOFT_REF, "<init>", "(L" + OBJECT + ";)V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitTypeInsn(NEW, ATOMIC_LONG);
        mv.visitInsn(DUP);
        mv.visitInsn(LCONST_0);
        mv.visitMethodInsn(INVOKESPECIAL, ATOMIC_LONG, "<init>", "(J)V", false);
        mv.visitFieldInsn(PUTFIELD, TRACKED_REF, "trackedBytes", "L" + ATOMIC_LONG + ";");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitTypeInsn(NEW, ATOMIC_BOOL);
        mv.visitInsn(DUP);
        mv.visitInsn(ICONST_0);
        mv.visitMethodInsn(INVOKESPECIAL, ATOMIC_BOOL, "<init>", "(Z)V", false);
        mv.visitFieldInsn(PUTFIELD, TRACKED_REF, "inPool", "L" + ATOMIC_BOOL + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public boolean tryMarkInPool() { return inPool.compareAndSet(false, true); }
        mv = cw.visitMethod(ACC_PUBLIC, "tryMarkInPool", "()Z", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, TRACKED_REF, "inPool", "L" + ATOMIC_BOOL + ";");
        mv.visitInsn(ICONST_0);
        mv.visitInsn(ICONST_1);
        mv.visitMethodInsn(INVOKEVIRTUAL, ATOMIC_BOOL, "compareAndSet", "(ZZ)Z", false);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public void markCheckedOut() { inPool.set(false); }
        mv = cw.visitMethod(ACC_PUBLIC, "markCheckedOut", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, TRACKED_REF, "inPool", "L" + ATOMIC_BOOL + ";");
        mv.visitInsn(ICONST_0);
        mv.visitMethodInsn(INVOKEVIRTUAL, ATOMIC_BOOL, "set", "(Z)V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public void setTrackedBytes(long bytes) { trackedBytes.set(bytes); }
        mv = cw.visitMethod(ACC_PUBLIC, "setTrackedBytes", "(J)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, TRACKED_REF, "trackedBytes", "L" + ATOMIC_LONG + ";");
        mv.visitVarInsn(LLOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, ATOMIC_LONG, "set", "(J)V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public long takeTrackedBytes() { return trackedBytes.getAndSet(0L); }
        mv = cw.visitMethod(ACC_PUBLIC, "takeTrackedBytes", "()J", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, TRACKED_REF, "trackedBytes", "L" + ATOMIC_LONG + ";");
        mv.visitInsn(LCONST_0);
        mv.visitMethodInsn(INVOKEVIRTUAL, ATOMIC_LONG, "getAndSet", "(J)J", false);
        mv.visitInsn(LRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    // =========================================================================
    // 2. ByteBufferCheckoutWrapper.clearAndSetSize(int)
    // =========================================================================
    static void patchWrapper(ClassNode cn) {
        MethodNode m = reqMethod(cn, "clearAndSetSize", "(I)V");
        clearMethod(m);
        InsnList il = m.instructions;

        // Locals: 0=this, 1=newSize, 2=b(ByteBuffer), 3=reallocated(int), 4=cap(int)
        Object[] f4 = new Object[] { WRAPPER, INTEGER, BYTE_BUF, INTEGER };

        LabelNode lDoAlloc = new LabelNode();
        LabelNode lAfterAlloc = new LabelNode();
        LabelNode lMakeSlice = new LabelNode();

        // ByteBuffer b = this.buffer; int reallocated = 0;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, WRAPPER, "buffer", "L" + BYTE_BUF + ";"));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 3));

        // if (b == null) goto lDoAlloc;
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lDoAlloc));

        // int cap = b.capacity();
        // if (cap < newSize || (cap > 4 MiB && newSize <= 2 MiB)) goto lDoAlloc;
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "capacity", "()I", false));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPLT, lDoAlloc));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new LdcInsnNode(MAX_SINGLE_BB_BYTES));
        il.add(new JumpInsnNode(IF_ICMPLE, lAfterAlloc));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new LdcInsnNode(SHRINK_RETAIN_THRESHOLD));
        il.add(new JumpInsnNode(IF_ICMPGT, lAfterAlloc));

        // lDoAlloc:
        il.add(lDoAlloc);
        il.add(fullFrame(f4));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, BYTE_BUF, "allocateDirect", "(I)L" + BYTE_BUF + ";", false));
        il.add(new MethodInsnNode(INVOKESTATIC, BYTE_ORDER, "nativeOrder", "()L" + BYTE_ORDER + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "order", "(L" + BYTE_ORDER + ";)L" + BYTE_BUF + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(PUTFIELD, WRAPPER, "buffer", "L" + BYTE_BUF + ";"));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 3));

        // lAfterAlloc:
        // Reset backing buffer bounds BEFORE slice(0, newSize) (Java ByteBuffer.slice(int,int)
        // validates index+length <= limit(), NOT capacity(), so dip-then-rise requires clear() first!).
        il.add(lAfterAlloc);
        il.add(fullFrame(f4));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "clear", "()L" + BYTE_BUF + ";", false));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "limit", "(I)L" + BYTE_BUF + ";", false));
        il.add(new InsnNode(POP));

        // if (reallocated != 0 || this.bufferSlice == null || this.size != newSize) goto lMakeSlice;
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IFNE, lMakeSlice));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, WRAPPER, "bufferSlice", "L" + BYTE_BUF + ";"));
        il.add(new JumpInsnNode(IFNULL, lMakeSlice));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, WRAPPER, "size", "I"));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPNE, lMakeSlice));

        // Fast zero-alloc reuse path: bufferSlice.clear(); return;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, WRAPPER, "bufferSlice", "L" + BYTE_BUF + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "clear", "()L" + BYTE_BUF + ";", false));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(RETURN));

        // lMakeSlice: this.bufferSlice = b.slice(0, newSize).order(nativeOrder()); this.size = newSize; return;
        il.add(lMakeSlice);
        il.add(fullFrame(f4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "slice", "(II)L" + BYTE_BUF + ";", false));
        il.add(new MethodInsnNode(INVOKESTATIC, BYTE_ORDER, "nativeOrder", "()L" + BYTE_ORDER + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "order", "(L" + BYTE_ORDER + ";)L" + BYTE_BUF + ";", false));
        il.add(new FieldInsnNode(PUTFIELD, WRAPPER, "bufferSlice", "L" + BYTE_BUF + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new FieldInsnNode(PUTFIELD, WRAPPER, "size", "I"));
        il.add(new InsnNode(RETURN));
    }

    // =========================================================================
    // 3. PhantomArrayListCheckout: OalgoTrackedSoftRef + trim/measure/clear
    // =========================================================================
    static void patchCheckout(ClassNode cn) {
        MethodNode ctor = reqMethod(cn, "<init>", "(L" + POOL + ";)V");
        int newReplaced = 0;
        int initReplaced = 0;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == NEW && n instanceof TypeInsnNode ti && SOFT_REF.equals(ti.desc)) {
                ti.desc = TRACKED_REF;
                newReplaced++;
            } else if (n.getOpcode() == INVOKESPECIAL && n instanceof MethodInsnNode mi
                    && SOFT_REF.equals(mi.owner) && "<init>".equals(mi.name)
                    && ("(L" + OBJECT + ";)V").equals(mi.desc)) {
                mi.owner = TRACKED_REF;
                initReplaced++;
            }
        }
        if (newReplaced != 1 || initReplaced != 1) {
            throw new IllegalStateException(
                    "Unexpected SoftReference init in PhantomArrayListCheckout.<init>: new="
                            + newReplaced + ", init=" + initReplaced);
        }

        // public long oalgo$trimAndMeasureDirectBytes(int maxWrappers, int maxSingleBytes)
        if (findMethod(cn, "oalgo$trimAndMeasureDirectBytes", "(II)J") == null) {
            MethodNode tm = new MethodNode(
                    ACC_PUBLIC | ACC_SYNTHETIC, "oalgo$trimAndMeasureDirectBytes", "(II)J", null, null);
            InsnList il = tm.instructions;
            // Locals: 0=this, 1=maxWrappers, 2=maxSingleBytes, 3=list, 4..5=totalBytes(J), 6=i, 7=w, 8=buf, 9=cap
            Object[] fLoop = new Object[] { CHECKOUT, INTEGER, INTEGER, ARRAY_LIST, LONG, INTEGER };
            Object[] fW = new Object[] { CHECKOUT, INTEGER, INTEGER, ARRAY_LIST, LONG, INTEGER, WRAPPER };

            LabelNode lTrimLoop = new LabelNode();
            LabelNode lTrimDec = new LabelNode();
            LabelNode lMeasureStart = new LabelNode();
            LabelNode lMeasureLoop = new LabelNode();
            LabelNode lMeasureNext = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CHECKOUT, "byteBufferWrapperList", "L" + ARRAY_LIST + ";"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new InsnNode(LCONST_0));
            il.add(new VarInsnNode(LSTORE, 4));

            // Loop 1: trim excess wrappers from end while i >= maxWrappers
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 6));

            il.add(lTrimLoop);
            il.add(fullFrame(fLoop));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IF_ICMPLT, lMeasureStart));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "remove", "(I)L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, WRAPPER));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new JumpInsnNode(IFNULL, lTrimDec));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, WRAPPER, "buffer", "L" + BYTE_BUF + ";"));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, WRAPPER, "bufferSlice", "L" + BYTE_BUF + ";"));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ICONST_M1));
            il.add(new FieldInsnNode(PUTFIELD, WRAPPER, "size", "I"));

            il.add(lTrimDec);
            il.add(fullFrame(fW));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CHECKOUT, "owningPool", "L" + POOL + ";"));
            il.add(new FieldInsnNode(GETFIELD, POOL, "byteBufferPoolStatTracker", "L" + STAT_TRACKER + ";"));
            il.add(new FieldInsnNode(GETFIELD, STAT_TRACKER, "totalArrayCountRef", "L" + ATOMIC_INT + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "decrementAndGet", "()I", false));
            il.add(new InsnNode(POP));
            il.add(new IincInsnNode(6, -1));
            il.add(new JumpInsnNode(GOTO, lTrimLoop));

            // Loop 2: measure remaining wrappers; drop any single buffer > maxSingleBytes
            il.add(lMeasureStart);
            il.add(fullFrame(fLoop));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 6));

            il.add(lMeasureLoop);
            il.add(fullFrame(fLoop));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new JumpInsnNode(IFLT, lDone));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "get", "(I)L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, WRAPPER));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new JumpInsnNode(IFNULL, lMeasureNext));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new FieldInsnNode(GETFIELD, WRAPPER, "buffer", "L" + BYTE_BUF + ";"));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lMeasureNext));

            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "capacity", "()I", false));
            il.add(new VarInsnNode(ISTORE, 9));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new VarInsnNode(ILOAD, 2));
            LabelNode lAddBytes = new LabelNode();
            il.add(new JumpInsnNode(IF_ICMPLE, lAddBytes));

            // Single buffer exceeds maxSingleBytes: drop direct reference
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, WRAPPER, "buffer", "L" + BYTE_BUF + ";"));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, WRAPPER, "bufferSlice", "L" + BYTE_BUF + ";"));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ICONST_M1));
            il.add(new FieldInsnNode(PUTFIELD, WRAPPER, "size", "I"));
            il.add(new JumpInsnNode(GOTO, lMeasureNext));

            il.add(lAddBytes);
            il.add(fullFrame(new Object[] { CHECKOUT, INTEGER, INTEGER, ARRAY_LIST, LONG, INTEGER, WRAPPER, BYTE_BUF, INTEGER }));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new InsnNode(I2L));
            il.add(new InsnNode(LADD));
            il.add(new VarInsnNode(LSTORE, 4));

            il.add(lMeasureNext);
            il.add(fullFrame(fLoop));
            il.add(new IincInsnNode(6, -1));
            il.add(new JumpInsnNode(GOTO, lMeasureLoop));

            il.add(lDone);
            il.add(fullFrame(fLoop));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new InsnNode(LRETURN));
            cn.methods.add(tm);
        }

        // public void oalgo$clearDirectBuffers()
        if (findMethod(cn, "oalgo$clearDirectBuffers", "()V") == null) {
            MethodNode cl = new MethodNode(
                    ACC_PUBLIC | ACC_SYNTHETIC, "oalgo$clearDirectBuffers", "()V", null, null);
            InsnList il = cl.instructions;
            // Locals: 0=this, 1=list, 2=i, 3=w
            Object[] fLoop = new Object[] { CHECKOUT, ARRAY_LIST, INTEGER };
            Object[] fW = new Object[] { CHECKOUT, ARRAY_LIST, INTEGER, WRAPPER };

            LabelNode lLoop = new LabelNode();
            LabelNode lDec = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CHECKOUT, "byteBufferWrapperList", "L" + ARRAY_LIST + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 2));

            il.add(lLoop);
            il.add(fullFrame(fLoop));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFLT, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "remove", "(I)L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, WRAPPER));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lDec));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, WRAPPER, "buffer", "L" + BYTE_BUF + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, WRAPPER, "bufferSlice", "L" + BYTE_BUF + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ICONST_M1));
            il.add(new FieldInsnNode(PUTFIELD, WRAPPER, "size", "I"));

            il.add(lDec);
            il.add(fullFrame(fW));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CHECKOUT, "owningPool", "L" + POOL + ";"));
            il.add(new FieldInsnNode(GETFIELD, POOL, "byteBufferPoolStatTracker", "L" + STAT_TRACKER + ";"));
            il.add(new FieldInsnNode(GETFIELD, STAT_TRACKER, "totalArrayCountRef", "L" + ATOMIC_INT + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "decrementAndGet", "()I", false));
            il.add(new InsnNode(POP));
            il.add(new IincInsnNode(2, -1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(fLoop));
            il.add(new InsnNode(RETURN));
            cn.methods.add(cl);
        }
    }

    // =========================================================================
    // 4. PhantomArrayListPool: global + per-pool direct byte caps + count caps
    // =========================================================================
    static void patchPool(ClassNode cn) {
        boolean hadPooledCount = hasField(cn, "oalgo$pooledCount", "L" + ATOMIC_INT + ";");
        if (!hadPooledCount) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_FINAL | ACC_SYNTHETIC, "oalgo$pooledCount", "L" + ATOMIC_INT + ";", null, null));
        }
        if (!hasField(cn, "oalgo$pooledDirectBytes", "L" + ATOMIC_LONG + ";")) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_FINAL | ACC_SYNTHETIC, "oalgo$pooledDirectBytes", "L" + ATOMIC_LONG + ";", null, null));
        }
        if (!hasField(cn, "oalgo$globalPooledDirectBytes", "L" + ATOMIC_LONG + ";")) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$globalPooledDirectBytes", "L" + ATOMIC_LONG + ";", null, null));
        }
        if (!hasField(cn, "oalgo$globalMaxDirectBytes", "J")) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$globalMaxDirectBytes", "J", null, null));
        }
        if (!hasField(cn, "oalgo$perPoolMaxDirectBytes", "J")) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$perPoolMaxDirectBytes", "J", null, null));
        }

        // Static helpers: computeGlobalCap, computePerPoolCap, tryReserveBytes, releaseBytes, getters
        addPoolCapHelpers(cn);

        // Initialize static fields in <clinit>
        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        InsnList clInit = new InsnList();
        clInit.add(new TypeInsnNode(NEW, ATOMIC_LONG));
        clInit.add(new InsnNode(DUP));
        clInit.add(new InsnNode(LCONST_0));
        clInit.add(new MethodInsnNode(INVOKESPECIAL, ATOMIC_LONG, "<init>", "(J)V", false));
        clInit.add(new FieldInsnNode(PUTSTATIC, POOL, "oalgo$globalPooledDirectBytes", "L" + ATOMIC_LONG + ";"));
        clInit.add(new MethodInsnNode(INVOKESTATIC, POOL, "oalgo$computeGlobalCap", "()J", false));
        clInit.add(new InsnNode(DUP2));
        clInit.add(new FieldInsnNode(PUTSTATIC, POOL, "oalgo$globalMaxDirectBytes", "J"));
        clInit.add(new MethodInsnNode(INVOKESTATIC, POOL, "oalgo$computePerPoolCap", "(J)J", false));
        clInit.add(new FieldInsnNode(PUTSTATIC, POOL, "oalgo$perPoolMaxDirectBytes", "J"));
        insertBeforeReturns(clinit, clInit);

        // Initialize instance fields in <init>(String, boolean) right after super()
        MethodNode ctor = reqMethod(cn, "<init>", "(L" + STRING + ";Z)V");
        AbstractInsnNode superInit = findSuperInit(ctor, OBJECT);
        InsnList ctorInit = new InsnList();
        if (!hadPooledCount) {
            ctorInit.add(new VarInsnNode(ALOAD, 0));
            ctorInit.add(new TypeInsnNode(NEW, ATOMIC_INT));
            ctorInit.add(new InsnNode(DUP));
            ctorInit.add(new InsnNode(ICONST_0));
            ctorInit.add(new MethodInsnNode(INVOKESPECIAL, ATOMIC_INT, "<init>", "(I)V", false));
            ctorInit.add(new FieldInsnNode(PUTFIELD, POOL, "oalgo$pooledCount", "L" + ATOMIC_INT + ";"));
        }
        ctorInit.add(new VarInsnNode(ALOAD, 0));
        ctorInit.add(new TypeInsnNode(NEW, ATOMIC_LONG));
        ctorInit.add(new InsnNode(DUP));
        ctorInit.add(new InsnNode(LCONST_0));
        ctorInit.add(new MethodInsnNode(INVOKESPECIAL, ATOMIC_LONG, "<init>", "(J)V", false));
        ctorInit.add(new FieldInsnNode(PUTFIELD, POOL, "oalgo$pooledDirectBytes", "L" + ATOMIC_LONG + ";"));
        ctor.instructions.insert(superInit, ctorInit);

        // Add or replace oalgo$pollCheckoutRef()Ljava/lang/Object;
        MethodNode poll = findMethod(cn, "oalgo$pollCheckoutRef", "()L" + OBJECT + ";");
        if (poll == null) {
            poll = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$pollCheckoutRef", "()L" + OBJECT + ";", null, null);
            cn.methods.add(poll);
        } else {
            clearMethod(poll);
        }
        {
            InsnList il = poll.instructions;
            // Locals: 0=this, 1=obj, 2=tr(OalgoTrackedSoftRef), 3..4=bytes(J)
            LabelNode lCountOk = new LabelNode();
            LabelNode lMarkOut = new LabelNode();
            LabelNode lRet = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, POOL, "pooledCheckoutsRefs", "L" + CLQ + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CLQ, "poll", "()L" + OBJECT + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRet));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, POOL, "oalgo$pooledCount", "L" + ATOMIC_INT + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "decrementAndGet", "()I", false));
            il.add(new JumpInsnNode(IFGE, lCountOk));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, POOL, "oalgo$pooledCount", "L" + ATOMIC_INT + ";"));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "set", "(I)V", false));

            il.add(lCountOk);
            il.add(fullFrame(new Object[] { POOL, OBJECT }));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, TRACKED_REF));
            il.add(new JumpInsnNode(IFEQ, lRet));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, TRACKED_REF));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TRACKED_REF, "takeTrackedBytes", "()J", false));
            il.add(new VarInsnNode(LSTORE, 3));
            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFLE, lMarkOut));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, POOL, "oalgo$pooledDirectBytes", "L" + ATOMIC_LONG + ";"));
            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, POOL, "oalgo$releaseBytes", "(L" + ATOMIC_LONG + ";J)V", false));
            il.add(new FieldInsnNode(GETSTATIC, POOL, "oalgo$globalPooledDirectBytes", "L" + ATOMIC_LONG + ";"));
            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, POOL, "oalgo$releaseBytes", "(L" + ATOMIC_LONG + ";J)V", false));

            il.add(lMarkOut);
            il.add(fullFrame(new Object[] { POOL, OBJECT, TRACKED_REF, LONG }));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TRACKED_REF, "markCheckedOut", "()V", false));

            il.add(lRet);
            il.add(fullFrame(new Object[] { POOL, OBJECT }));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }

        // Hook checkoutArrays(IIIII) poll() -> oalgo$pollCheckoutRef()
        MethodNode checkout = reqMethod(cn, "checkoutArrays", "(IIIII)L" + CHECKOUT + ";");
        int pollReplaced = 0;
        boolean alreadyHooked = false;
        for (AbstractInsnNode n = checkout.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == INVOKESPECIAL && POOL.equals(mi.owner)
                        && "oalgo$pollCheckoutRef".equals(mi.name) && ("()L" + OBJECT + ";").equals(mi.desc)) {
                    alreadyHooked = true;
                } else if (mi.getOpcode() == INVOKEVIRTUAL && CLQ.equals(mi.owner)
                        && "poll".equals(mi.name) && ("()L" + OBJECT + ";").equals(mi.desc)) {
                    AbstractInsnNode prev = n.getPrevious();
                    if (prev instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD
                            && POOL.equals(fi.owner) && "pooledCheckoutsRefs".equals(fi.name)) {
                        checkout.instructions.remove(prev);
                        checkout.instructions.set(n, new MethodInsnNode(
                                INVOKESPECIAL, POOL, "oalgo$pollCheckoutRef", "()L" + OBJECT + ";", false));
                        pollReplaced++;
                        break;
                    }
                }
            }
        }
        if (pollReplaced != 1 && !alreadyHooked) {
            throw new IllegalStateException("EXPECTED 1 poll() in PhantomArrayListPool.checkoutArrays, got " + pollReplaced);
        }

        // Rewrite returnCheckout(PhantomArrayListCheckout) with atomic double-return guard + byte & count caps
        MethodNode ret = reqMethod(cn, "returnCheckout", "(L" + CHECKOUT + ";)V");
        clearMethod(ret);
        {
            InsnList il = ret.instructions;
            // Locals: 0=this, 1=checkout, 2=ref(SoftReference), 3=bbCount(I), 4..5=bbBytes(J), 6=countCap(I)
            LabelNode lNotNull = new LabelNode();
            LabelNode lAfterMark = new LabelNode();
            LabelNode lNoBb = new LabelNode();
            LabelNode lHaveBbBytes = new LabelNode();
            LabelNode lCapArray = new LabelNode();
            LabelNode lHaveCap = new LabelNode();
            LabelNode lCountReject = new LabelNode();
            LabelNode lCountRejectDone = new LabelNode();
            LabelNode lPoolBytesFail = new LabelNode();
            LabelNode lGlobalBytesFail = new LabelNode();
            LabelNode lEnqueue = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lNotNull));
            il.add(new TypeInsnNode(NEW, ILLEGAL_ARG));
            il.add(new InsnNode(DUP));
            il.add(new LdcInsnNode("Null phantom checkout, object is being closed multiple times."));
            il.add(new MethodInsnNode(INVOKESPECIAL, ILLEGAL_ARG, "<init>", "(L" + STRING + ";)V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lNotNull);
            il.add(fullFrame(new Object[] { POOL, CHECKOUT }));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, CHECKOUT, "ownerSoftReference", "L" + SOFT_REF + ";"));
            il.add(new VarInsnNode(ASTORE, 2));

            // Double-close guard via OalgoTrackedSoftRef.tryMarkInPool()
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(INSTANCEOF, TRACKED_REF));
            il.add(new JumpInsnNode(IFEQ, lAfterMark));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(CHECKCAST, TRACKED_REF));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TRACKED_REF, "tryMarkInPool", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lAfterMark));
            il.add(new InsnNode(RETURN));

            il.add(lAfterMark);
            il.add(fullFrame(new Object[] { POOL, CHECKOUT, SOFT_REF }));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHECKOUT, "getByteBufferWrapperCount", "()I", false));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFLE, lNoBb));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new IntInsnNode(BIPUSH, MAX_BB_PER_CHECKOUT));
            il.add(new LdcInsnNode(MAX_SINGLE_BB_BYTES));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHECKOUT, "oalgo$trimAndMeasureDirectBytes", "(II)J", false));
            il.add(new VarInsnNode(LSTORE, 4));
            il.add(new JumpInsnNode(GOTO, lHaveBbBytes));

            il.add(lNoBb);
            il.add(fullFrame(new Object[] { POOL, CHECKOUT, SOFT_REF, INTEGER }));
            il.add(new InsnNode(LCONST_0));
            il.add(new VarInsnNode(LSTORE, 4));

            il.add(lHaveBbBytes);
            il.add(fullFrame(new Object[] { POOL, CHECKOUT, SOFT_REF, INTEGER, LONG }));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFLE, lCapArray));
            il.add(new IntInsnNode(BIPUSH, MAX_BB_POOLED_CHECKOUTS));
            il.add(new JumpInsnNode(GOTO, lHaveCap));

            il.add(lCapArray);
            il.add(fullFrame(new Object[] { POOL, CHECKOUT, SOFT_REF, INTEGER, LONG }));
            il.add(new IntInsnNode(BIPUSH, MAX_ARRAY_POOLED_CHECKOUTS));

            il.add(lHaveCap);
            il.add(fullFrame(new Object[] { POOL, CHECKOUT, SOFT_REF, INTEGER, LONG }, INTEGER));
            il.add(new VarInsnNode(ISTORE, 6));

            // Count bound check
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, POOL, "oalgo$pooledCount", "L" + ATOMIC_INT + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "incrementAndGet", "()I", false));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new JumpInsnNode(IF_ICMPGT, lCountReject));

            // If bbBytes > 0, reserve per-pool AND global direct byte budgets atomically
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFLE, lEnqueue));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, POOL, "oalgo$pooledDirectBytes", "L" + ATOMIC_LONG + ";"));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new FieldInsnNode(GETSTATIC, POOL, "oalgo$perPoolMaxDirectBytes", "J"));
            il.add(new MethodInsnNode(INVOKESTATIC, POOL, "oalgo$tryReserveBytes", "(L" + ATOMIC_LONG + ";JJ)Z", false));
            il.add(new JumpInsnNode(IFEQ, lPoolBytesFail));

            il.add(new FieldInsnNode(GETSTATIC, POOL, "oalgo$globalPooledDirectBytes", "L" + ATOMIC_LONG + ";"));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new FieldInsnNode(GETSTATIC, POOL, "oalgo$globalMaxDirectBytes", "J"));
            il.add(new MethodInsnNode(INVOKESTATIC, POOL, "oalgo$tryReserveBytes", "(L" + ATOMIC_LONG + ";JJ)Z", false));
            il.add(new JumpInsnNode(IFEQ, lGlobalBytesFail));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(INSTANCEOF, TRACKED_REF));
            il.add(new JumpInsnNode(IFEQ, lEnqueue));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(CHECKCAST, TRACKED_REF));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TRACKED_REF, "setTrackedBytes", "(J)V", false));

            il.add(lEnqueue);
            il.add(fullFrame(new Object[] { POOL, CHECKOUT, SOFT_REF, INTEGER, LONG, INTEGER }));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, POOL, "pooledCheckoutsRefs", "L" + CLQ + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CLQ, "add", "(L" + OBJECT + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));

            // Global byte cap exceeded: rollback per-pool bytes + count, clear direct buffers
            il.add(lGlobalBytesFail);
            il.add(fullFrame(new Object[] { POOL, CHECKOUT, SOFT_REF, INTEGER, LONG, INTEGER }));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, POOL, "oalgo$pooledDirectBytes", "L" + ATOMIC_LONG + ";"));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, POOL, "oalgo$releaseBytes", "(L" + ATOMIC_LONG + ";J)V", false));

            // Per-pool byte cap exceeded: rollback count, clear direct buffers
            il.add(lPoolBytesFail);
            il.add(fullFrame(new Object[] { POOL, CHECKOUT, SOFT_REF, INTEGER, LONG, INTEGER }));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, POOL, "oalgo$pooledCount", "L" + ATOMIC_INT + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "decrementAndGet", "()I", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHECKOUT, "oalgo$clearDirectBuffers", "()V", false));
            il.add(new InsnNode(RETURN));

            // Count cap exceeded: rollback count, clear direct buffers if bbCount > 0
            il.add(lCountReject);
            il.add(fullFrame(new Object[] { POOL, CHECKOUT, SOFT_REF, INTEGER, LONG, INTEGER }));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, POOL, "oalgo$pooledCount", "L" + ATOMIC_INT + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "decrementAndGet", "()I", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFLE, lCountRejectDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHECKOUT, "oalgo$clearDirectBuffers", "()V", false));

            il.add(lCountRejectDone);
            il.add(fullFrame(new Object[] { POOL, CHECKOUT, SOFT_REF, INTEGER, LONG, INTEGER }));
            il.add(new InsnNode(RETURN));
        }
    }

    static void addPoolCapHelpers(ClassNode cn) {
        // oalgo$computeGlobalCap()J
        if (findMethod(cn, "oalgo$computeGlobalCap", "()J") == null) {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$computeGlobalCap", "()J", null, null);
            InsnList il = m.instructions;
            // Locals: 0..1=mb(J), 2=raw(String)
            LabelNode lTry = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lNotPotato = new LabelNode();
            LabelNode lClamp = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, THROWABLE));

            il.add(new LdcInsnNode(DEFAULT_GLOBAL_CAP_MB));
            il.add(new VarInsnNode(LSTORE, 0));
            il.add(new LdcInsnNode("true"));
            il.add(new LdcInsnNode("oalgocraft.potato"));
            il.add(new MethodInsnNode(INVOKESTATIC, SYSTEM, "getProperty", "(L" + STRING + ";)L" + STRING + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STRING, "equalsIgnoreCase", "(L" + STRING + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lNotPotato));
            il.add(new LdcInsnNode(POTATO_GLOBAL_CAP_MB));
            il.add(new VarInsnNode(LSTORE, 0));

            il.add(lNotPotato);
            il.add(fullFrame(new Object[] { LONG }));
            il.add(new LdcInsnNode("oalgo.dh.maxPooledDirectMb"));
            il.add(new MethodInsnNode(INVOKESTATIC, SYSTEM, "getProperty", "(L" + STRING + ";)L" + STRING + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lClamp));

            il.add(lTry);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STRING, "trim", "()L" + STRING + ";", false));
            il.add(new MethodInsnNode(INVOKESTATIC, LONG_CLS, "parseLong", "(L" + STRING + ";)J", false));
            il.add(new VarInsnNode(LSTORE, 0));
            il.add(lEnd);
            il.add(new JumpInsnNode(GOTO, lClamp));

            il.add(lCatch);
            il.add(fullFrame(new Object[] { LONG, STRING }, THROWABLE));
            il.add(new InsnNode(POP));

            il.add(lClamp);
            il.add(fullFrame(new Object[] { LONG, STRING }));
            il.add(new VarInsnNode(LLOAD, 0));
            il.add(new LdcInsnNode(MIN_GLOBAL_CAP_MB));
            il.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(JJ)J", false));
            il.add(new LdcInsnNode(MAX_GLOBAL_CAP_MB));
            il.add(new MethodInsnNode(INVOKESTATIC, MATH, "min", "(JJ)J", false));
            il.add(new LdcInsnNode(1048576L));
            il.add(new InsnNode(LMUL));
            il.add(new InsnNode(LRETURN));
            cn.methods.add(m);
        }

        // oalgo$computePerPoolCap(long globalCap)J -> min(globalCap, max(16 MiB, globalCap / 2))
        if (findMethod(cn, "oalgo$computePerPoolCap", "(J)J") == null) {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$computePerPoolCap", "(J)J", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(LLOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(16L * 1048576L));
            il.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(JJ)J", false));
            il.add(new VarInsnNode(LLOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, MATH, "min", "(JJ)J", false));
            il.add(new InsnNode(LRETURN));
            cn.methods.add(m);
        }

        // oalgo$tryReserveBytes(AtomicLong counter, long delta, long limit)Z
        if (findMethod(cn, "oalgo$tryReserveBytes", "(L" + ATOMIC_LONG + ";JJ)Z") == null) {
            MethodNode m = new MethodNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$tryReserveBytes", "(L" + ATOMIC_LONG + ";JJ)Z", null, null);
            InsnList il = m.instructions;
            // Locals: 0=counter, 1..2=delta(J), 3..4=limit(J), 5..6=cur(J), 7..8=next(J)
            LabelNode lLoop = new LabelNode();
            LabelNode lFail = new LabelNode();

            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFGT, lLoop));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lLoop);
            il.add(fullFrame(new Object[] { ATOMIC_LONG, LONG, LONG }));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "get", "()J", false));
            il.add(new VarInsnNode(LSTORE, 5));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new InsnNode(LADD));
            il.add(new VarInsnNode(LSTORE, 7));

            il.add(new VarInsnNode(LLOAD, 7));
            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFGT, lFail));
            il.add(new VarInsnNode(LLOAD, 7));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFLT, lFail));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new VarInsnNode(LLOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "compareAndSet", "(JJ)Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lFail);
            il.add(fullFrame(new Object[] { ATOMIC_LONG, LONG, LONG, LONG, LONG }));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // oalgo$releaseBytes(AtomicLong counter, long delta)V
        if (findMethod(cn, "oalgo$releaseBytes", "(L" + ATOMIC_LONG + ";J)V") == null) {
            MethodNode m = new MethodNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$releaseBytes", "(L" + ATOMIC_LONG + ";J)V", null, null);
            InsnList il = m.instructions;
            // Locals: 0=counter, 1..2=delta(J), 3..4=cur(J), 5..6=next(J)
            LabelNode lLoop = new LabelNode();
            LabelNode lCas = new LabelNode();

            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFGT, lLoop));
            il.add(new InsnNode(RETURN));

            il.add(lLoop);
            il.add(fullFrame(new Object[] { ATOMIC_LONG, LONG }));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "get", "()J", false));
            il.add(new VarInsnNode(LSTORE, 3));
            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new InsnNode(LSUB));
            il.add(new VarInsnNode(LSTORE, 5));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFGE, lCas));
            il.add(new InsnNode(LCONST_0));
            il.add(new VarInsnNode(LSTORE, 5));

            il.add(lCas);
            il.add(fullFrame(new Object[] { ATOMIC_LONG, LONG, LONG, LONG }));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "compareAndSet", "(JJ)Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // Diagnostic read-only getters for verification/monitoring
        if (findMethod(cn, "oalgo$getGlobalPooledDirectBytes", "()J") == null) {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC | ACC_SYNTHETIC, "oalgo$getGlobalPooledDirectBytes", "()J", null, null);
            m.instructions.add(new FieldInsnNode(GETSTATIC, POOL, "oalgo$globalPooledDirectBytes", "L" + ATOMIC_LONG + ";"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "get", "()J", false));
            m.instructions.add(new InsnNode(LRETURN));
            cn.methods.add(m);
        }
        if (findMethod(cn, "oalgo$getGlobalMaxDirectBytes", "()J") == null) {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC | ACC_SYNTHETIC, "oalgo$getGlobalMaxDirectBytes", "()J", null, null);
            m.instructions.add(new FieldInsnNode(GETSTATIC, POOL, "oalgo$globalMaxDirectBytes", "J"));
            m.instructions.add(new InsnNode(LRETURN));
            cn.methods.add(m);
        }
        if (findMethod(cn, "oalgo$getPooledDirectBytes", "()J") == null) {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_SYNTHETIC, "oalgo$getPooledDirectBytes", "()J", null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, POOL, "oalgo$pooledDirectBytes", "L" + ATOMIC_LONG + ";"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "get", "()J", false));
            m.instructions.add(new InsnNode(LRETURN));
            cn.methods.add(m);
        }
    }

    // =========================================================================
    // 5. LodQuadBuilder.makeVertexBuffers: bucket-size vertex DirectByteBuffers
    // =========================================================================
    static void patchQuadBuilder(ClassNode cn) {
        if (findMethod(cn, "oalgo$computeBufferSize", "(III)I") == null) {
            MethodNode sz = new MethodNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$computeBufferSize", "(III)I", null, null);
            InsnList il = sz.instructions;
            // Locals: 0=remainingQuads(I), 1=bytesPerQuad(I), 2=maxBufSize(I), 3..4=need(J), 5=req(I), 6=bucket(I)
            Object[] fReq = new Object[] { INTEGER, INTEGER, INTEGER, LONG, INTEGER };
            Object[] fBucket = new Object[] { INTEGER, INTEGER, INTEGER, LONG, INTEGER, INTEGER };

            LabelNode lNotMax = new LabelNode();
            LabelNode lCheck64 = new LabelNode();
            LabelNode lCheck256 = new LabelNode();
            LabelNode lCheck512 = new LabelNode();
            LabelNode lCheck1M = new LabelNode();
            LabelNode lClamp = new LabelNode();
            LabelNode lCheckMin = new LabelNode();
            LabelNode lRet = new LabelNode();

            // long need = (long) remainingQuads * (long) bytesPerQuad;
            il.add(new VarInsnNode(ILOAD, 0));
            il.add(new InsnNode(I2L));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(I2L));
            il.add(new InsnNode(LMUL));
            il.add(new VarInsnNode(LSTORE, 3));

            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(I2L));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFLT, lNotMax));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(IRETURN));

            il.add(lNotMax);
            il.add(fullFrame(new Object[] { INTEGER, INTEGER, INTEGER, LONG }));
            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, 5));

            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new IntInsnNode(SIPUSH, 16384));
            il.add(new JumpInsnNode(IF_ICMPGT, lCheck64));
            il.add(new IntInsnNode(SIPUSH, 16384));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(new JumpInsnNode(GOTO, lClamp));

            il.add(lCheck64);
            il.add(fullFrame(fReq));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new LdcInsnNode(65536));
            il.add(new JumpInsnNode(IF_ICMPGT, lCheck256));
            il.add(new LdcInsnNode(65536));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(new JumpInsnNode(GOTO, lClamp));

            il.add(lCheck256);
            il.add(fullFrame(fReq));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new LdcInsnNode(262144));
            il.add(new JumpInsnNode(IF_ICMPGT, lCheck512));
            il.add(new LdcInsnNode(262144));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(new JumpInsnNode(GOTO, lClamp));

            il.add(lCheck512);
            il.add(fullFrame(fReq));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new LdcInsnNode(524288));
            il.add(new JumpInsnNode(IF_ICMPGT, lCheck1M));
            il.add(new LdcInsnNode(524288));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(new JumpInsnNode(GOTO, lClamp));

            il.add(lCheck1M);
            il.add(fullFrame(fReq));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new LdcInsnNode(1048576));
            LabelNode lFull = new LabelNode();
            il.add(new JumpInsnNode(IF_ICMPGT, lFull));
            il.add(new LdcInsnNode(1048576));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(new JumpInsnNode(GOTO, lClamp));

            il.add(lFull);
            il.add(fullFrame(fReq));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ISTORE, 6));

            il.add(lClamp);
            il.add(fullFrame(fBucket));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPLE, lCheckMin));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ISTORE, 6));

            il.add(lCheckMin);
            il.add(fullFrame(fBucket));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IF_ICMPGE, lRet));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ISTORE, 6));

            il.add(lRet);
            il.add(fullFrame(fBucket));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(sz);
        }

        String desc = "(L" + CHECKOUT + ";[L" + ARRAY_LIST + ";L" + ARRAY_LIST + ";)L" + ARRAY_LIST + ";";
        MethodNode m = reqMethod(cn, "makeVertexBuffers", desc);
        clearMethod(m);
        InsnList il = m.instructions;

        // Locals:
        //  0=this(LodQuadBuilder), 1=checkout, 2=boxQuads([ArrayList), 3=modelQuads(ArrayList),
        //  4=buffers(ArrayList), 5=maxBufSize(I), 6=buf(ByteBuffer), 7=bytesPerQuad(I),
        //  8=remainingQuads(I), 9=dirIdx(I), 10=quadList(ArrayList), 11=quadIdx(I),
        //  12=allocSize(I), 13=wrapper(ByteBufferCheckoutWrapper)
        String arrListArr = "[L" + ARRAY_LIST + ";";

        LabelNode lCountLoop = new LabelNode();
        LabelNode lCountDone = new LabelNode();
        LabelNode lNonEmpty = new LabelNode();
        LabelNode lOuterLoop = new LabelNode();
        LabelNode lUseModel = new LabelNode();
        LabelNode lHaveList = new LabelNode();
        LabelNode lInnerLoop = new LabelNode();
        LabelNode lNeedBuf = new LabelNode();
        LabelNode lReuseWrapper = new LabelNode();
        LabelNode lAfterGetBuf = new LabelNode();
        LabelNode lPutQuad = new LabelNode();
        LabelNode lOuterNext = new LabelNode();
        LabelNode lFlipStart = new LabelNode();
        LabelNode lFlipLoop = new LabelNode();
        LabelNode lFlipDone = new LabelNode();

        // Count total quads upfront so tiny sections never allocate 2 MiB buffers
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 9));

        Object[] fCount = new Object[] { QUAD_BUILDER, CHECKOUT, arrListArr, ARRAY_LIST, TOP, TOP, TOP, TOP, INTEGER, INTEGER };
        il.add(lCountLoop);
        il.add(fullFrame(fCount));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new JumpInsnNode(IF_ICMPGE, lCountDone));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(AALOAD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lCountLoop));

        il.add(lCountDone);
        il.add(fullFrame(fCount));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new JumpInsnNode(IFNE, lNonEmpty));
        il.add(new TypeInsnNode(NEW, ARRAY_LIST));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        il.add(new InsnNode(ARETURN));

        il.add(lNonEmpty);
        il.add(fullFrame(fCount));
        il.add(new TypeInsnNode(NEW, ARRAY_LIST));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_3));
        il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, QUAD_BUILDER, "getMaxBufferByteSize", "()I", false));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, QUAD_BUILDER, "vertexFormat", "L" + VERTEX_FMT + ";"));
        il.add(new FieldInsnNode(GETFIELD, VERTEX_FMT, "bytesPerVertex", "I"));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(IMUL));
        il.add(new VarInsnNode(ISTORE, 7));

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 9));

        Object[] fOuter = new Object[] {
            QUAD_BUILDER, CHECKOUT, arrListArr, ARRAY_LIST,
            ARRAY_LIST, INTEGER, BYTE_BUF, INTEGER, INTEGER, INTEGER
        };
        Object[] fInner = new Object[] {
            QUAD_BUILDER, CHECKOUT, arrListArr, ARRAY_LIST,
            ARRAY_LIST, INTEGER, BYTE_BUF, INTEGER, INTEGER, INTEGER,
            ARRAY_LIST, INTEGER
        };
        Object[] fAlloc = new Object[] {
            QUAD_BUILDER, CHECKOUT, arrListArr, ARRAY_LIST,
            ARRAY_LIST, INTEGER, BYTE_BUF, INTEGER, INTEGER, INTEGER,
            ARRAY_LIST, INTEGER, INTEGER
        };

        il.add(lOuterLoop);
        il.add(fullFrame(fOuter));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new JumpInsnNode(IF_ICMPGT, lFlipStart));

        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new JumpInsnNode(IF_ICMPGE, lUseModel));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(AALOAD));
        il.add(new JumpInsnNode(GOTO, lHaveList));

        il.add(lUseModel);
        il.add(fullFrame(fOuter));
        il.add(new VarInsnNode(ALOAD, 3));

        il.add(lHaveList);
        il.add(fullFrame(fOuter, ARRAY_LIST));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lOuterNext));

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 11));

        il.add(lInnerLoop);
        il.add(fullFrame(fInner));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        il.add(new JumpInsnNode(IF_ICMPGE, lOuterNext));

        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNULL, lNeedBuf));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "remaining", "()I", false));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new JumpInsnNode(IF_ICMPGE, lPutQuad));

        il.add(lNeedBuf);
        il.add(fullFrame(fInner));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, QUAD_BUILDER, "oalgo$computeBufferSize", "(III)I", false));
        il.add(new VarInsnNode(ISTORE, 12));

        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHECKOUT, "getByteBufferWrapperCount", "()I", false));
        il.add(new JumpInsnNode(IF_ICMPLE, lReuseWrapper));

        il.add(new TypeInsnNode(NEW, WRAPPER));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new MethodInsnNode(INVOKESPECIAL, WRAPPER, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 13));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHECKOUT, "addByteBufferWrapper", "(L" + WRAPPER + ";)V", false));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new FieldInsnNode(GETFIELD, WRAPPER, "buffer", "L" + BYTE_BUF + ";"));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new JumpInsnNode(GOTO, lAfterGetBuf));

        il.add(lReuseWrapper);
        il.add(fullFrame(fAlloc));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHECKOUT, "getByteBuffer", "(II)L" + BYTE_BUF + ";", false));
        il.add(new VarInsnNode(ASTORE, 6));

        il.add(lAfterGetBuf);
        il.add(fullFrame(fAlloc));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJECT + ";)Z", false));
        il.add(new InsnNode(POP));

        il.add(lPutQuad);
        il.add(fullFrame(fInner));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "get", "(I)L" + OBJECT + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, BUFFER_QUAD));
        il.add(new MethodInsnNode(INVOKESPECIAL, QUAD_BUILDER, "putQuad", "(L" + BYTE_BUF + ";L" + BUFFER_QUAD + ";)V", false));
        il.add(new IincInsnNode(8, -1));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(GOTO, lInnerLoop));

        il.add(lOuterNext);
        il.add(fullFrame(fOuter));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lOuterLoop));

        // Flip every populated buffer identically to upstream
        il.add(lFlipStart);
        il.add(fullFrame(fOuter));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 9));

        il.add(lFlipLoop);
        il.add(fullFrame(fOuter));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        il.add(new JumpInsnNode(IF_ICMPGE, lFlipDone));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "get", "(I)L" + OBJECT + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, BYTE_BUF));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "position", "()I", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "limit", "(I)L" + BYTE_BUF + ";", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_BUF, "rewind", "()L" + BYTE_BUF + ";", false));
        il.add(new InsnNode(POP));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lFlipLoop));

        il.add(lFlipDone);
        il.add(fullFrame(fOuter));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ARETURN));
    }
}
"""

SYNTHETIC_GEN_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;

public final class GenSyntheticDhJar implements Opcodes {
    static final String PKG_POOL = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/";
    static final String WRAPPER = PKG_POOL + "ByteBufferCheckoutWrapper";
    static final String CHECKOUT = PKG_POOL + "PhantomArrayListCheckout";
    static final String POOL = PKG_POOL + "PhantomArrayListPool";
    static final String STAT_TRACKER = PKG_POOL + "PhantomArrayListPoolStatTracker";
    static final String QUAD_BUILDER = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/LodQuadBuilder";
    static final String BUFFER_QUAD = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/BufferQuad";
    static final String VERTEX_FMT = "com/seibel/distanthorizons/api/enums/rendering/EDhApiTerrainVertexFormat";

    public static void main(String[] args) throws Exception {
        Path out = Path.of(args[0]);
        write(out, STAT_TRACKER, genStatTracker());
        write(out, WRAPPER, genWrapper());
        write(out, CHECKOUT, genCheckout());
        write(out, POOL, genPool());
        write(out, BUFFER_QUAD, genBufferQuad());
        write(out, VERTEX_FMT, genVertexFormat());
        write(out, QUAD_BUILDER, genQuadBuilder());
    }

    static void write(Path root, String internal, byte[] bytes) throws Exception {
        Path p = root.resolve(internal + ".class");
        Files.createDirectories(p.getParent());
        Files.write(p, bytes);
    }

    static byte[] genStatTracker() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC, STAT_TRACKER, null, "java/lang/Object", null);
        cw.visitField(ACC_PUBLIC | ACC_FINAL, "totalArrayCountRef", "Ljava/util/concurrent/atomic/AtomicInteger;", null, null).visitEnd();
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitTypeInsn(NEW, "java/util/concurrent/atomic/AtomicInteger");
        mv.visitInsn(DUP);
        mv.visitInsn(ICONST_0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/concurrent/atomic/AtomicInteger", "<init>", "(I)V", false);
        mv.visitFieldInsn(PUTFIELD, STAT_TRACKER, "totalArrayCountRef", "Ljava/util/concurrent/atomic/AtomicInteger;");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] genWrapper() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC, WRAPPER, null, "java/lang/Object", null);
        cw.visitField(ACC_PUBLIC, "buffer", "Ljava/nio/ByteBuffer;", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "size", "I", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "bufferSlice", "Ljava/nio/ByteBuffer;", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitInsn(ICONST_M1);
        mv.visitFieldInsn(PUTFIELD, WRAPPER, "size", "I");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "<init>", "(I)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, WRAPPER, "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, WRAPPER, "clearAndSetSize", "(I)V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "clearAndSetSize", "(I)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 1);
        mv.visitMethodInsn(INVOKESTATIC, "java/nio/ByteBuffer", "allocateDirect", "(I)Ljava/nio/ByteBuffer;", false);
        mv.visitFieldInsn(PUTFIELD, WRAPPER, "buffer", "Ljava/nio/ByteBuffer;");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, WRAPPER, "buffer", "Ljava/nio/ByteBuffer;");
        mv.visitFieldInsn(PUTFIELD, WRAPPER, "bufferSlice", "Ljava/nio/ByteBuffer;");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 1);
        mv.visitFieldInsn(PUTFIELD, WRAPPER, "size", "I");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] genCheckout() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC, CHECKOUT, null, "java/lang/Object", new String[] { "java/lang/AutoCloseable" });
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "owningPool", "L" + POOL + ";", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC | ACC_FINAL, "ownerSoftReference", "Ljava/lang/ref/SoftReference;", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "byteBufferWrapperList", "Ljava/util/ArrayList;", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "(L" + POOL + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitTypeInsn(NEW, "java/util/ArrayList");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        mv.visitFieldInsn(PUTFIELD, CHECKOUT, "byteBufferWrapperList", "Ljava/util/ArrayList;");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(PUTFIELD, CHECKOUT, "owningPool", "L" + POOL + ";");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitTypeInsn(NEW, "java/lang/ref/SoftReference");
        mv.visitInsn(DUP);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/ref/SoftReference", "<init>", "(Ljava/lang/Object;)V", false);
        mv.visitFieldInsn(PUTFIELD, CHECKOUT, "ownerSoftReference", "Ljava/lang/ref/SoftReference;");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "addByteBufferWrapper", "(L" + WRAPPER + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, CHECKOUT, "owningPool", "L" + POOL + ";");
        mv.visitFieldInsn(GETFIELD, POOL, "byteBufferPoolStatTracker", "L" + STAT_TRACKER + ";");
        mv.visitFieldInsn(GETFIELD, STAT_TRACKER, "totalArrayCountRef", "Ljava/util/concurrent/atomic/AtomicInteger;");
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "getAndIncrement", "()I", false);
        mv.visitInsn(POP);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, CHECKOUT, "byteBufferWrapperList", "Ljava/util/ArrayList;");
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false);
        mv.visitInsn(POP);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "getByteBufferWrapperCount", "()I", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, CHECKOUT, "byteBufferWrapperList", "Ljava/util/ArrayList;");
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "getByteBuffer", "(II)Ljava/nio/ByteBuffer;", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, CHECKOUT, "byteBufferWrapperList", "Ljava/util/ArrayList;");
        mv.visitVarInsn(ILOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false);
        mv.visitTypeInsn(CHECKCAST, WRAPPER);
        mv.visitVarInsn(ASTORE, 3);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitMethodInsn(INVOKEVIRTUAL, WRAPPER, "clearAndSetSize", "(I)V", false);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitFieldInsn(GETFIELD, WRAPPER, "bufferSlice", "Ljava/nio/ByteBuffer;");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "close", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, CHECKOUT, "owningPool", "L" + POOL + ";");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKEVIRTUAL, POOL, "returnCheckout", "(L" + CHECKOUT + ";)V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] genPool() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC, POOL, null, "java/lang/Object", null);
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "pooledCheckoutsRefs", "Ljava/util/concurrent/ConcurrentLinkedQueue;", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC | ACC_FINAL, "byteBufferPoolStatTracker", "L" + STAT_TRACKER + ";", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
        mv.visitCode();
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "<init>", "(Ljava/lang/String;Z)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitTypeInsn(NEW, "java/util/concurrent/ConcurrentLinkedQueue");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/concurrent/ConcurrentLinkedQueue", "<init>", "()V", false);
        mv.visitFieldInsn(PUTFIELD, POOL, "pooledCheckoutsRefs", "Ljava/util/concurrent/ConcurrentLinkedQueue;");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitTypeInsn(NEW, STAT_TRACKER);
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, STAT_TRACKER, "<init>", "()V", false);
        mv.visitFieldInsn(PUTFIELD, POOL, "byteBufferPoolStatTracker", "L" + STAT_TRACKER + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "checkoutArrays", "(IIIII)L" + CHECKOUT + ";", null, null);
        mv.visitCode();
        Label lNew = new Label();
        Label lRet = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, POOL, "pooledCheckoutsRefs", "Ljava/util/concurrent/ConcurrentLinkedQueue;");
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentLinkedQueue", "poll", "()Ljava/lang/Object;", false);
        mv.visitTypeInsn(CHECKCAST, "java/lang/ref/SoftReference");
        mv.visitVarInsn(ASTORE, 6);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitJumpInsn(IFNULL, lNew);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/ref/SoftReference", "get", "()Ljava/lang/Object;", false);
        mv.visitTypeInsn(CHECKCAST, CHECKOUT);
        mv.visitVarInsn(ASTORE, 7);
        mv.visitVarInsn(ALOAD, 7);
        mv.visitJumpInsn(IFNONNULL, lRet);
        mv.visitLabel(lNew);
        mv.visitFrame(F_FULL, 6, new Object[] { POOL, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER }, 0, new Object[0]);
        mv.visitTypeInsn(NEW, CHECKOUT);
        mv.visitInsn(DUP);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, CHECKOUT, "<init>", "(L" + POOL + ";)V", false);
        mv.visitVarInsn(ASTORE, 7);
        mv.visitLabel(lRet);
        mv.visitFrame(F_FULL, 8, new Object[] { POOL, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, TOP, CHECKOUT }, 0, new Object[0]);
        mv.visitVarInsn(ALOAD, 7);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "returnCheckout", "(L" + CHECKOUT + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, POOL, "pooledCheckoutsRefs", "Ljava/util/concurrent/ConcurrentLinkedQueue;");
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(GETFIELD, CHECKOUT, "ownerSoftReference", "Ljava/lang/ref/SoftReference;");
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentLinkedQueue", "add", "(Ljava/lang/Object;)Z", false);
        mv.visitInsn(POP);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] genBufferQuad() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC, BUFFER_QUAD, null, "java/lang/Object", null);
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] genVertexFormat() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC, VERTEX_FMT, null, "java/lang/Object", null);
        cw.visitField(ACC_PUBLIC | ACC_FINAL, "bytesPerVertex", "I", null, null).visitEnd();
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "(I)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 1);
        mv.visitFieldInsn(PUTFIELD, VERTEX_FMT, "bytesPerVertex", "I");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] genQuadBuilder() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC, QUAD_BUILDER, null, "java/lang/Object", null);
        cw.visitField(ACC_PRIVATE, "vertexFormat", "L" + VERTEX_FMT + ";", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "(L" + VERTEX_FMT + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(PUTFIELD, QUAD_BUILDER, "vertexFormat", "L" + VERTEX_FMT + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "getMaxBufferByteSize", "()I", null, null);
        mv.visitCode();
        mv.visitLdcInsn(2097152);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PRIVATE, "putQuad", "(Ljava/nio/ByteBuffer;L" + BUFFER_QUAD + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "position", "()I", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, QUAD_BUILDER, "vertexFormat", "L" + VERTEX_FMT + ";");
        mv.visitFieldInsn(GETFIELD, VERTEX_FMT, "bytesPerVertex", "I");
        mv.visitInsn(ICONST_4);
        mv.visitInsn(IMUL);
        mv.visitInsn(IADD);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "position", "(I)Ljava/nio/ByteBuffer;", false);
        mv.visitInsn(POP);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PRIVATE, "makeVertexBuffers",
                "(L" + CHECKOUT + ";[Ljava/util/ArrayList;Ljava/util/ArrayList;)Ljava/util/ArrayList;", null, null);
        mv.visitCode();
        mv.visitTypeInsn(NEW, "java/util/ArrayList");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }
}
"""


def compile_java(work_dir: Path, asm_cp: str, name: str, source: str) -> tuple[str, str]:
    javac, java = find_java_tools()
    src = work_dir / f"{name}.java"
    src.write_text(source, encoding="utf-8", newline="\n")
    res = subprocess.run(
        [javac, "-proc:none", "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed for {name}:\n{res.stdout}\n{res.stderr}")
    return java, f"{work_dir}{os.pathsep}{asm_cp}"


def is_dh_jar(jar_path: Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            return all(req in names for req in REQUIRED_CLASSES)
    except zipfile.BadZipFile:
        return False


def collect_targets(raw_paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc in seen:
                continue
            if is_dh_jar(c):
                seen.add(rc)
                found.append(c)
    return found


def strip_manifest_digests(raw: bytes) -> bytes:
    lines = raw.decode("utf-8", errors="replace").splitlines()
    out: list[str] = []
    skip_section = False
    for line in lines:
        if line == "":
            if not skip_section:
                out.append("")
            skip_section = False
            continue
        if line.startswith("Name: "):
            skip_section = True
            continue
        if skip_section:
            continue
        upper = line.upper()
        if any(upper.startswith(p) for p in ("SHA-256-DIGEST:", "SHA-384-DIGEST:", "SHA-512-DIGEST:", "SHA1-DIGEST:", "MD5-DIGEST:")):
            continue
        out.append(line)
    text = "\r\n".join(out).rstrip("\r\n") + "\r\n\r\n"
    return text.encode("utf-8")


def process_jar(jar_path: Path, apply: bool, java: str, cp: str, work_dir: Path) -> int:
    in_dir = work_dir / f"in_{abs(hash(str(jar_path))) % 1000000}"
    out_dir = work_dir / f"out_{abs(hash(str(jar_path))) % 1000000}"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    has_sigs = False
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for n in names:
            if is_signature_entry(n):
                has_sigs = True
        for rel in (*REQUIRED_CLASSES, CLS_TRACKED_REF):
            if rel in names:
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))

    mode = "apply" if apply else "check"
    res = subprocess.run(
        [java, "-XX:AOTMode=off", "-cp", cp, "PatchDhDirectMemPoolCap", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if res.returncode == 1 and not apply:
        print(f"UNPATCHED: {jar_path} ({res.stdout.strip()})")
        return 1
    if res.returncode != 0:
        raise RuntimeError(f"PatchDhDirectMemPoolCap({mode}) failed on {jar_path}:\n{res.stdout}\n{res.stderr}")

    if not apply:
        print(f"PATCHED: {jar_path}")
        return 0

    replacements: dict[str, bytes] = {}
    for p in sorted(out_dir.rglob("*.class")):
        rel = p.relative_to(out_dir).as_posix()
        replacements[rel] = p.read_bytes()

    if not replacements and not has_sigs:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0

    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".dh_dmem_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.pop(info.filename, None)
                if data is None:
                    data = zin.read(info.filename)
                if has_sigs and info.filename == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                write_zip_entry(zout, info, data)

            for rel in sorted(replacements):
                zi = zipfile.ZipInfo(rel, date_time=FIXED_DT)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, replacements[rel])

        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
        print(f"APPLIED: {jar_path} ({res.stdout.strip()})")
        return 0
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def inspect_jar_invariants(jar_path: Path) -> tuple[str | None, int, int, int, int]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        infos = zf.infolist()
        names = [i.filename for i in infos]
        dups = len(names) - len(set(names))
        sigs = sum(1 for n in names if is_signature_entry(n))
        bad_jij = sum(
            1
            for i in infos
            if (i.filename.startswith("META-INF/jarjar/") or i.filename.startswith("META-INF/jars/"))
            and i.filename.endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        )
        max_major = 0
        for i in infos:
            if i.filename.endswith(".class"):
                hdr = zf.read(i.filename)[:8]
                if len(hdr) >= 8:
                    maj = struct.unpack(">H", hdr[6:8])[0]
                    if maj > max_major:
                        max_major = maj
    return bad, dups, sigs, bad_jij, max_major


def run_self_test(asm_dir: str | None, real_jar: Path | None) -> int:
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="dh_dmem_selftest_") as td:
        tmp = Path(td)
        java, cp = compile_java(tmp, asm_cp, "PatchDhDirectMemPoolCap", JAVA_PATCHER_SRC)

        if real_jar is not None:
            src_jar = real_jar
            label = real_jar.name
        else:
            label = "synthetic"
            _, gen_cp = compile_java(tmp, asm_cp, "GenSyntheticDhJar", SYNTHETIC_GEN_SRC)
            gen_dir = tmp / "synth_classes"
            gen_dir.mkdir(parents=True, exist_ok=True)
            r = subprocess.run([java, "-XX:AOTMode=off", "-cp", gen_cp, "GenSyntheticDhJar", str(gen_dir)], capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(f"GenSyntheticDhJar failed:\n{r.stdout}\n{r.stderr}")
            src_jar = tmp / "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"
            with zipfile.ZipFile(src_jar, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(zipfile.ZipInfo("META-INF/MANIFEST.MF", FIXED_DT), "Manifest-Version: 1.0\r\n\r\n")
                jij = zipfile.ZipInfo("META-INF/jarjar/nested.jar", FIXED_DT)
                jij.compress_type = zipfile.ZIP_STORED
                zf.writestr(jij, b"PK\x05\x06" + b"\x00" * 18)
                for p in sorted(gen_dir.rglob("*.class")):
                    rel = p.relative_to(gen_dir).as_posix()
                    zi = zipfile.ZipInfo(rel, FIXED_DT)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zf.writestr(zi, p.read_bytes())

        c1 = tmp / "copy1.jar"
        c2 = tmp / "copy2.jar"
        shutil.copy2(src_jar, c1)
        shutil.copy2(src_jar, c2)

        pre = process_jar(c1, False, java, cp, tmp)
        a1 = process_jar(c1, True, java, cp, tmp)
        a2 = process_jar(c2, True, java, cp, tmp)
        h1 = sha256_file(c1)
        h2 = sha256_file(c2)
        post = process_jar(c1, False, java, cp, tmp)
        a3 = process_jar(c1, True, java, cp, tmp)
        h3 = sha256_file(c1)

        # Negative control: empty jar must fail with exit code 2 via CLI
        neg = tmp / "empty.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_rc = 0 if collect_targets([str(neg)]) else 2

        bad, dups, sigs, bad_jij, max_major = inspect_jar_invariants(c1)
        det = h1 == h2
        idem = (a1 == 0 and a2 == 0 and post == 0 and a3 == 0 and h1 == h3)
        ok = (
            pre == 1
            and post == 0
            and idem
            and det
            and neg_rc == 2
            and bad is None
            and dups == 0
            and sigs == 0
            and bad_jij == 0
            and max_major <= 69
        )
        print(
            f"SELFTEST({label}): pre={pre} post={post} IDEM={idem} DET={det} "
            f"NEG_RC={neg_rc} bad_zip={bad} dups={dups} sigs={sigs} "
            f"bad_jij={bad_jij} max_major={max_major} sha={h1[:16]}"
        )
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("targets", nargs="*", help="DistantHorizons jar(s) or mods directory")
    ap.add_argument("--jar", type=Path, default=None, help="Optional real DH jar for --self-test")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    args = ap.parse_args()

    try:
        if args.self_test:
            selftest_jar = args.jar or (Path(args.targets[0]) if args.targets else None)
            return run_self_test(args.asm_dir, selftest_jar)
        if not args.targets:
            ap.error("--check and --apply require at least one jar or directory target")
        targets = collect_targets(args.targets)
        if not targets:
            print(f"ERROR: No DistantHorizons JARs found in {args.targets}", file=sys.stderr)
            return 2
        asm_cp = find_asm_classpath(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="dh_dmem_") as td:
            tmp = Path(td)
            java, cp = compile_java(tmp, asm_cp, "PatchDhDirectMemPoolCap", JAVA_PATCHER_SRC)
            rc = 0
            for jar in targets:
                r = process_jar(jar, args.apply, java, cp, tmp)
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
