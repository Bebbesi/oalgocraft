#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher fixing DistantHorizonsSeedGen
cross-dimension and cross-direction FullData ID Map corruption.

Root cause (observed as 213x DH-Render Loader Thread WARNs in MC 26.4):
  `Unable to get data point with id [2] (Max possible ID: [1]) ...
   Error: [FullData ID Map out of sync for pos: 13*3,1. ID: [2] greater than
   the number of known ID's: [2].]`

  Even when SeedGen worldgen is disabled ("Off"), its Mixin
  `FullDataSourceV2RepoMixin` (and `RepoWriteInvalidationMixin`) are active on
  `FullDataSourceV2Repo`. Two bugs in SeedGen's static caches corrupt
  `FullDataSourceV2DTO` pairs returned from `getAdjByPosAndDirection(...)` and
  `getColumnGenerationStepForPos(...)`:

  1. Global static cache keys (cross-dimension pollution):
     `AdjacencyCache.ROWS` and `CompleteSectionCache.COMPLETE_SECTIONS` are
     static maps keyed only by `long pos`, not scoped to the
     `FullDataSourceV2Repo` instance (dimension). Switching dimensions
     (e.g. overworld -> moon -> overworld) clears the cache when the new repo
     opens, populates it with the second dimension's rows, and then serves
     those rows (e.g. 1-2 entry mappings) to the already-open overworld repo.
     `FullDataSourceV2RepoMixin.seedrenderer$resetCachesForNewWorld` also
     called global `clear()` whenever any dimension's repo opened.

  2. Shared mutable metadata across directions in `AdjacencyCache.remember`:
     `AdjacencyCache$Row` stores four separate `adjacent[0..3]` blobs
     (NORTH/SOUTH/EAST/WEST) alongside one shared `mapping`,
     `generationStep`, `worldCompressionMode`, `checksum`, `formatVersion`,
     and `compressionMode`. Updating direction B overwrote the shared
     `mapping` without validating or clearing the other three `adjacent[]`
     slots, pairing direction A's stale data blob (referencing ID 2) with
     direction B's newer smaller mapping (IDs 0..1). `Regenerate` was also
     dropped on cache hits.

Fix (5 classes in DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar):
  1. `AdjacencyCache$Row`: add `Boolean regenerate` field.
  2. `AdjacencyCache`: scope cache entries in a `WeakHashMap<Object, Map<Long, Row>>`
     keyed by the calling `FullDataSourceV2Repo` instance (legacy un-scoped
     methods delegate to `DEFAULT_SCOPE`), preserve `dto.regenerate`, clear
     other direction slots in `remember(...)` whenever metadata/mapping bytes
     differ, recompute `retainedBytes` on trim/query so GC'd repos never drift
     the 64 MB budget, and add `clear(Object)` / `invalidate(Object, long)`.
  3. `CompleteSectionCache`: scope entries in a
     `WeakHashMap<Object, Long2IntMap>` keyed by repo instance, with
     `fillIfComplete(Object, long, ByteArrayList)`,
     `recordIfComplete(Object, long, ByteArrayList)`,
     `invalidate(Object, long)`, and `clear(Object)`.
  4. `FullDataSourceV2RepoMixin`: pass `this` as repo scope into all
     `AdjacencyCache` and `CompleteSectionCache` calls (including `<init>`
     TAIL `clear(this)`).
  5. `RepoWriteInvalidationMixin`: pass `this` as repo scope on save/delete/
     deleteAll and invalidate `CompleteSectionCache` on delete/deleteAll/save.

Uses `ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS` with explicit
`FrameNode`s only, verified with `CheckClassAdapter` + `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import find_asm_jars, find_java_tools, is_signature_entry

TARGET_JAR_NAME = "DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "mobius/seedrenderer/dh/AdjacencyCache$Row.class",
    "mobius/seedrenderer/dh/AdjacencyCache.class",
    "mobius/seedrenderer/dh/CompleteSectionCache.class",
    "mobius/seedrenderer/mixin/dh/FullDataSourceV2RepoMixin.class",
    "mobius/seedrenderer/mixin/dh/RepoWriteInvalidationMixin.class",
)

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchW2DhSeedGenIdMap implements Opcodes {
    private static final String ADJ = "mobius/seedrenderer/dh/AdjacencyCache";
    private static final String ROW = "mobius/seedrenderer/dh/AdjacencyCache$Row";
    private static final String CSC = "mobius/seedrenderer/dh/CompleteSectionCache";
    private static final String REPO_MIXIN = "mobius/seedrenderer/mixin/dh/FullDataSourceV2RepoMixin";
    private static final String WRITE_MIXIN = "mobius/seedrenderer/mixin/dh/RepoWriteInvalidationMixin";

    private static final String DTO = "com/seibel/distanthorizons/core/sql/dto/FullDataSourceV2DTO";
    private static final String DIR = "com/seibel/distanthorizons/core/enums/EDhDirection";
    private static final String BAL = "it/unimi/dsi/fastutil/bytes/ByteArrayList";
    private static final String L2I_MAP = "it/unimi/dsi/fastutil/longs/Long2IntMap";
    private static final String L2I_HASH = "it/unimi/dsi/fastutil/longs/Long2IntOpenHashMap";
    private static final String ATOMIC_LONG = "java/util/concurrent/atomic/AtomicLong";

    private static final String F_REPO_ROWS = "oalgo$repoRows";
    private static final String F_DEFAULT_SCOPE = "oalgo$defaultScope";
    private static final String F_REGENERATE = "oalgo$regenerate";
    private static final String F_REPO_COMPLETE = "oalgo$repoCompleteSections";

    private static final String OBJ = "java/lang/Object";
    private static final String LONG_BOX = "java/lang/Long";
    private static final String INT_BOX = "java/lang/Integer";
    private static final String BOOL_BOX = "java/lang/Boolean";
    private static final String MAP = "java/util/Map";
    private static final String WEAK_MAP = "java/util/WeakHashMap";
    private static final String LINKED_MAP = "java/util/LinkedHashMap";
    private static final String COLLECTION = "java/util/Collection";
    private static final String SET = "java/util/Set";
    private static final String ITER = "java/util/Iterator";
    private static final String ENTRY = "java/util/Map$Entry";
    private static final String ARRAYS = "java/util/Arrays";
    private static final String OBJECTS = "java/util/Objects";

    private static final String D_OBJ = "L" + OBJ + ";";
    private static final String D_LONG_BOX = "L" + LONG_BOX + ";";
    private static final String D_BOOL_BOX = "L" + BOOL_BOX + ";";
    private static final String D_MAP = "L" + MAP + ";";
    private static final String D_BAL = "L" + BAL + ";";
    private static final String D_DTO = "L" + DTO + ";";
    private static final String D_DIR = "L" + DIR + ";";
    private static final String D_ROW = "L" + ROW + ";";
    private static final String D_L2I_MAP = "L" + L2I_MAP + ";";
    private static final String D_ATOMIC_LONG = "L" + ATOMIC_LONG + ";";
    private static final String D_BYTES = "[B";
    private static final String D_BYTES2 = "[[B";

    private static final long BUDGET_BYTES = 67108864L;

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchW2DhSeedGenIdMap <check|apply> <workDir>");
            System.exit(2);
        }
        String mode = args[0];
        if (!"check".equals(mode) && !"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        Path dir = Path.of(args[1]);

        int pending = 0;
        int already = 0;

        if (patchRow(dir.resolve("AdjacencyCache$Row.class"), apply)) pending++; else already++;
        if (patchAdjacencyCache(dir.resolve("AdjacencyCache.class"), apply)) pending++; else already++;
        if (patchCompleteSectionCache(dir.resolve("CompleteSectionCache.class"), apply)) pending++; else already++;
        if (patchRepoMixin(dir.resolve("FullDataSourceV2RepoMixin.class"), apply)) pending++; else already++;
        if (patchWriteMixin(dir.resolve("RepoWriteInvalidationMixin.class"), apply)) pending++; else already++;

        if (!apply) {
            if (pending > 0) {
                System.out.println("PENDING pending=" + pending + " already=" + already);
                System.exit(1);
            }
            System.out.println("UP_TO_DATE pending=0 already=" + already);
            System.exit(0);
        }
        System.out.println("APPLIED pending=" + pending + " already=" + already);
        System.exit(0);
    }

    private static ClassNode readClass(Path p) throws Exception {
        if (!Files.isRegularFile(p)) {
            throw new IllegalStateException("Missing class file: " + p);
        }
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, 0);
        return cn;
    }

    private static void writeAndVerify(Path p, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vcn, false), 0);
        BasicVerifier verifier = new BasicVerifier();
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(verifier);
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                        "BasicVerifier failed for " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        Files.write(p, bytes);
    }

    private static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) {
                return fn;
            }
        }
        return null;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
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

    private static void replaceOrAddMethod(ClassNode cn, MethodNode replacement) {
        for (int i = 0; i < cn.methods.size(); i++) {
            MethodNode m = cn.methods.get(i);
            if (m.name.equals(replacement.name) && m.desc.equals(replacement.desc)) {
                cn.methods.set(i, replacement);
                return;
            }
        }
        cn.methods.add(replacement);
    }

    private static boolean hasCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(owner) && mi.name.equals(name)
                    && (desc == null || mi.desc.equals(desc))) {
                return true;
            }
        }
        return false;
    }

    private static boolean patchRow(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        if (!ROW.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        if (findField(cn, F_REGENERATE, D_BOOL_BOX) != null) {
            return false;
        }
        if (!apply) {
            return true;
        }
        cn.fields.add(new FieldNode(0, F_REGENERATE, D_BOOL_BOX, null, null));
        writeAndVerify(p, cn);
        return true;
    }

    private static boolean isAdjPatched(ClassNode cn) {
        if (findField(cn, F_REPO_ROWS, D_MAP) == null || findField(cn, F_DEFAULT_SCOPE, D_OBJ) == null) {
            return false;
        }
        MethodNode mRem = findMethod(cn, "remember", "(" + D_OBJ + "J" + D_DIR + D_DTO + ")V");
        MethodNode mTake = findMethod(cn, "take", "(" + D_OBJ + "J" + D_DIR + ")" + D_DTO);
        MethodNode mAbs = findMethod(cn, "isKnownAbsent", "(" + D_OBJ + "J)Z");
        MethodNode mInv = findMethod(cn, "invalidate", "(" + D_OBJ + "J)V");
        MethodNode mClr = findMethod(cn, "clear", "(" + D_OBJ + ")V");
        return mRem != null && mTake != null && mAbs != null && mInv != null && mClr != null
                && hasCall(mRem, ARRAYS, "equals", "([B[B)Z")
                && hasCall(mRem, ARRAYS, "fill", "([Ljava/lang/Object;Ljava/lang/Object;)V");
    }

    private static boolean patchAdjacencyCache(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        if (!ADJ.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        // Sanity check expected upstream structure
        requireMethod(cn, "copyOf", "(" + D_BAL + ")" + D_BYTES);
        requireMethod(cn, "fill", "(" + D_BAL + D_BYTES + ")V");
        if (findField(cn, "ROWS", D_MAP) == null || findField(cn, "retainedBytes", "J") == null) {
            throw new IllegalStateException("AdjacencyCache missing expected fields");
        }
        if (isAdjPatched(cn)) {
            return false;
        }
        if (!apply) {
            return true;
        }

        if (findField(cn, F_REPO_ROWS, D_MAP) == null) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, F_REPO_ROWS, D_MAP, null, null));
        }
        if (findField(cn, F_DEFAULT_SCOPE, D_OBJ) == null) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, F_DEFAULT_SCOPE, D_OBJ, null, null));
        }

        // Update <clinit> to initialize oalgo$repoRows and oalgo$defaultScope idempotently
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        boolean initAdded = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC && ADJ.equals(fi.owner)
                    && F_REPO_ROWS.equals(fi.name)) {
                initAdded = true;
                break;
            }
        }
        if (!initAdded) {
            AbstractInsnNode ret = null;
            for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
                if (n.getOpcode() == RETURN) {
                    ret = n;
                    break;
                }
            }
            if (ret == null) {
                throw new IllegalStateException("AdjacencyCache.<clinit> missing RETURN");
            }
            InsnList add = new InsnList();
            add.add(new TypeInsnNode(NEW, WEAK_MAP));
            add.add(new InsnNode(DUP));
            add.add(new MethodInsnNode(INVOKESPECIAL, WEAK_MAP, "<init>", "()V", false));
            add.add(new FieldInsnNode(PUTSTATIC, ADJ, F_REPO_ROWS, D_MAP));
            add.add(new LdcInsnNode(Type.getObjectType(ADJ)));
            add.add(new FieldInsnNode(PUTSTATIC, ADJ, F_DEFAULT_SCOPE, D_OBJ));
            clinit.instructions.insertBefore(ret, add);
        }

        replaceOrAddMethod(cn, buildAdjScopeOf());
        replaceOrAddMethod(cn, buildAdjRowsFor());
        replaceOrAddMethod(cn, buildAdjRecomputeRetainedBytes());
        replaceOrAddMethod(cn, buildAdjTrim());
        replaceOrAddMethod(cn, buildAdjIsKnownAbsentScoped());
        replaceOrAddMethod(cn, buildAdjIsKnownAbsentLegacy());
        replaceOrAddMethod(cn, buildAdjTakeScoped());
        replaceOrAddMethod(cn, buildAdjTakeLegacy());
        replaceOrAddMethod(cn, buildAdjRememberScoped());
        replaceOrAddMethod(cn, buildAdjRememberLegacy());
        replaceOrAddMethod(cn, buildAdjInvalidateScoped());
        replaceOrAddMethod(cn, buildAdjInvalidateLegacy());
        replaceOrAddMethod(cn, buildAdjClearScoped());
        replaceOrAddMethod(cn, buildAdjClearLegacy());
        replaceOrAddMethod(cn, buildAdjRetainedMegabytes());
        replaceOrAddMethod(cn, buildAdjSize());

        writeAndVerify(p, cn);
        return true;
    }

    private static FrameNode fullFrame(Object... locals) {
        return new FrameNode(F_FULL, locals.length, locals, 0, new Object[0]);
    }

    private static FrameNode catchFrame(String exType, Object... locals) {
        return new FrameNode(F_FULL, locals.length, locals, 1, new Object[]{exType});
    }

    private static MethodNode buildAdjScopeOf() {
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$scopeOf", "(" + D_OBJ + ")" + D_OBJ, null, null);
        InsnList il = mn.instructions;
        LabelNode nonNull = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNONNULL, nonNull));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_DEFAULT_SCOPE, D_OBJ));
        il.add(new InsnNode(ARETURN));
        il.add(nonNull);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ARETURN));
        mn.maxStack = 1;
        mn.maxLocals = 1;
        return mn;
    }

    private static MethodNode buildAdjRowsFor() {
        // Called while holding monitor on oalgo$repoRows
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$rowsFor", "(" + D_OBJ + "Z)" + D_MAP, null, null);
        InsnList il = mn.instructions;
        LabelNode done = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "oalgo$scopeOf", "(" + D_OBJ + ")" + D_OBJ, false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(" + D_OBJ + ")" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, MAP));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNONNULL, done));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IFEQ, done));
        il.add(new TypeInsnNode(NEW, LINKED_MAP));
        il.add(new InsnNode(DUP));
        il.add(new IntInsnNode(SIPUSH, 256));
        il.add(new LdcInsnNode(0.75f));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKESPECIAL, LINKED_MAP, "<init>", "(IFZ)V", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(" + D_OBJ + D_OBJ + ")" + D_OBJ, true));
        il.add(new InsnNode(POP));
        il.add(done);
        il.add(fullFrame(OBJ, INTEGER, OBJ, MAP));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ARETURN));
        mn.maxStack = 5;
        mn.maxLocals = 4;
        return mn;
    }

    private static MethodNode buildAdjRecomputeRetainedBytes() {
        // Called while holding monitor on oalgo$repoRows
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$recomputeRetainedBytes", "()J", null, null);
        InsnList il = mn.instructions;
        LabelNode outerLoop = new LabelNode();
        LabelNode outerEnd = new LabelNode();
        LabelNode innerLoop = new LabelNode();
        LabelNode innerEnd = new LabelNode();
        // long total = 0L; (locals 0,1)
        il.add(new InsnNode(LCONST_0));
        il.add(new VarInsnNode(LSTORE, 0));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(outerLoop);
        il.add(fullFrame(LONG, ITER));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, outerEnd));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, MAP));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(innerLoop);
        il.add(fullFrame(LONG, ITER, ITER));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, innerEnd));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, ROW));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ROW, "byteSize", "()I", false));
        il.add(new InsnNode(I2L));
        il.add(new VarInsnNode(LLOAD, 0));
        il.add(new InsnNode(LADD));
        il.add(new VarInsnNode(LSTORE, 0));
        il.add(new JumpInsnNode(GOTO, innerLoop));
        il.add(innerEnd);
        il.add(fullFrame(LONG, ITER));
        il.add(new JumpInsnNode(GOTO, outerLoop));
        il.add(outerEnd);
        il.add(fullFrame(LONG));
        il.add(new VarInsnNode(LLOAD, 0));
        il.add(new FieldInsnNode(PUTSTATIC, ADJ, "retainedBytes", "J"));
        il.add(new VarInsnNode(LLOAD, 0));
        il.add(new InsnNode(LRETURN));
        mn.maxStack = 4;
        mn.maxLocals = 4;
        return mn;
    }

    private static MethodNode buildAdjTrim() {
        // Called while holding monitor on oalgo$repoRows
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC, "trim", "()V", null, null);
        InsnList il = mn.instructions;
        LabelNode ret = new LabelNode();
        LabelNode outerLoop = new LabelNode();
        LabelNode innerLoop = new LabelNode();
        LabelNode afterInner = new LabelNode();
        LabelNode checkRemoveEmpty = new LabelNode();
        LabelNode end = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, ADJ, "retainedBytes", "J"));
        il.add(new LdcInsnNode(BUDGET_BYTES));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFGT, ret));
        il.add(new InsnNode(RETURN));
        il.add(ret);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "oalgo$recomputeRetainedBytes", "()J", false));
        il.add(new LdcInsnNode(BUDGET_BYTES));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFLE, end));

        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 0));

        il.add(outerLoop);
        il.add(fullFrame(ITER));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, "retainedBytes", "J"));
        il.add(new LdcInsnNode(BUDGET_BYTES));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFLE, end));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, end));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, ENTRY));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ENTRY, "getValue", "()" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, MAP));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 2));

        il.add(innerLoop);
        il.add(fullFrame(ITER, MAP, ITER));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, "retainedBytes", "J"));
        il.add(new LdcInsnNode(BUDGET_BYTES));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFLE, afterInner));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, afterInner));

        il.add(new FieldInsnNode(GETSTATIC, ADJ, "retainedBytes", "J"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, ENTRY));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ENTRY, "getValue", "()" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, ROW));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ROW, "byteSize", "()I", false));
        il.add(new InsnNode(I2L));
        il.add(new InsnNode(LSUB));
        il.add(new FieldInsnNode(PUTSTATIC, ADJ, "retainedBytes", "J"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "remove", "()V", true));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, "EVICTIONS", D_ATOMIC_LONG));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "incrementAndGet", "()J", false));
        il.add(new InsnNode(POP2));
        il.add(new JumpInsnNode(GOTO, innerLoop));

        il.add(afterInner);
        il.add(fullFrame(ITER, MAP, ITER));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, checkRemoveEmpty));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "remove", "()V", true));
        il.add(checkRemoveEmpty);
        il.add(fullFrame(ITER, MAP, ITER));
        il.add(new JumpInsnNode(GOTO, outerLoop));

        il.add(end);
        il.add(fullFrame());
        il.add(new InsnNode(RETURN));
        mn.maxStack = 5;
        mn.maxLocals = 3;
        return mn;
    }

    private static MethodNode buildAdjIsKnownAbsentLegacy() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "isKnownAbsent", "(J)Z", null, null);
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_DEFAULT_SCOPE, D_OBJ));
        il.add(new VarInsnNode(LLOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "isKnownAbsent", "(" + D_OBJ + "J)Z", false));
        il.add(new InsnNode(IRETURN));
        mn.maxStack = 3;
        mn.maxLocals = 2;
        return mn;
    }

    private static MethodNode buildAdjIsKnownAbsentScoped() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "isKnownAbsent", "(" + D_OBJ + "J)Z", null, null);
        InsnList il = mn.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode notAbsent = new LabelNode();
        LabelNode retFalse = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "oalgo$rowsFor", "(" + D_OBJ + "Z)" + D_MAP, false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, notAbsent));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(LLOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, LONG_BOX, "valueOf", "(J)" + D_LONG_BOX, false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(" + D_OBJ + ")" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, ROW));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, notAbsent));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new FieldInsnNode(GETFIELD, ROW, "absent", "Z"));
        il.add(new JumpInsnNode(IFEQ, notAbsent));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, "HITS", D_ATOMIC_LONG));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "incrementAndGet", "()J", false));
        il.add(new InsnNode(POP2));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEnd);
        il.add(new InsnNode(IRETURN));

        il.add(notAbsent);
        il.add(fullFrame(OBJ, LONG, OBJ));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(MONITOREXIT));
        LabelNode tryEnd2 = new LabelNode();
        il.add(tryEnd2);
        il.add(new JumpInsnNode(GOTO, retFalse));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", OBJ, LONG, OBJ));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(MONITOREXIT));
        LabelNode handlerEnd = new LabelNode();
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new InsnNode(ATHROW));

        il.add(retFalse);
        il.add(fullFrame(OBJ, LONG));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(notAbsent, tryEnd2, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 4;
        mn.maxLocals = 7;
        return mn;
    }

    private static MethodNode buildAdjTakeLegacy() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "take", "(J" + D_DIR + ")" + D_DTO, null, null);
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_DEFAULT_SCOPE, D_OBJ));
        il.add(new VarInsnNode(LLOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "take", "(" + D_OBJ + "J" + D_DIR + ")" + D_DTO, false));
        il.add(new InsnNode(ARETURN));
        mn.maxStack = 4;
        mn.maxLocals = 3;
        return mn;
    }

    private static MethodNode buildAdjTakeScoped() {
        // Locals:
        // 0: repo (Object), 1-2: pos (long), 3: dir (EDhDirection), 4: dirIdx (int)
        // 5: data, 6: gen, 7: comp, 8: mapping (byte[])
        // 9: checksum (int), 10: formatVer (int/byte), 11: compMode (int/byte)
        // 12: applyParent (boolean), 13: applyChildren (boolean), 14: regenerate (Boolean)
        // 15-16: lastMod (long), 17-18: created (long)
        // 19: lock / dto, 20: map, 21: row, 22: ex
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "take", "(" + D_OBJ + "J" + D_DIR + ")" + D_DTO, null, null);
        InsnList il = mn.instructions;
        LabelNode badDir = new LabelNode();
        LabelNode dirOk = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode tryEndMiss = new LabelNode();
        LabelNode miss = new LabelNode();
        LabelNode hit = new LabelNode();
        LabelNode tryEndHit = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode handlerEnd = new LabelNode();
        LabelNode buildDto = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, badDir));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, DIR, "compassIndex", "I"));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IFLT, badDir));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(ICONST_4));
        il.add(new JumpInsnNode(IF_ICMPLT, dirOk));
        il.add(badDir);
        il.add(fullFrame(OBJ, LONG, DIR));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));

        il.add(dirOk);
        il.add(fullFrame(OBJ, LONG, DIR, INTEGER));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 19));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "oalgo$rowsFor", "(" + D_OBJ + "Z)" + D_MAP, false));
        il.add(new VarInsnNode(ASTORE, 20));
        il.add(new VarInsnNode(ALOAD, 20));
        il.add(new JumpInsnNode(IFNULL, miss));
        il.add(new VarInsnNode(ALOAD, 20));
        il.add(new VarInsnNode(LLOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, LONG_BOX, "valueOf", "(J)" + D_LONG_BOX, false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(" + D_OBJ + ")" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, ROW));
        il.add(new VarInsnNode(ASTORE, 21));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new JumpInsnNode(IFNULL, miss));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, "absent", "Z"));
        il.add(new JumpInsnNode(IFNE, miss));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, "adjacent", D_BYTES2));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(AALOAD));
        il.add(new JumpInsnNode(IFNONNULL, hit));

        il.add(miss);
        il.add(fullFrame(
                OBJ, LONG, DIR, INTEGER,
                TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP,
                OBJ));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, "MISSES", D_ATOMIC_LONG));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "incrementAndGet", "()J", false));
        il.add(new InsnNode(POP2));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEndMiss);
        il.add(new InsnNode(ARETURN));

        il.add(hit);
        il.add(fullFrame(
                OBJ, LONG, DIR, INTEGER,
                TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP,
                OBJ, MAP, ROW));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, "adjacent", D_BYTES2));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, "generationStep", D_BYTES));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, "worldCompressionMode", D_BYTES));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, "mapping", D_BYTES));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, "checksum", "I"));
        il.add(new VarInsnNode(ISTORE, 9));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, "formatVersion", "B"));
        il.add(new VarInsnNode(ISTORE, 10));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, "compressionMode", "B"));
        il.add(new VarInsnNode(ISTORE, 11));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, "applyToParent", "Z"));
        il.add(new VarInsnNode(ISTORE, 12));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, "applyToChildren", "Z"));
        il.add(new VarInsnNode(ISTORE, 13));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, F_REGENERATE, D_BOOL_BOX));
        il.add(new VarInsnNode(ASTORE, 14));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, "lastModifiedUnixTime", "J"));
        il.add(new VarInsnNode(LSTORE, 15));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, ROW, "createdUnixTime", "J"));
        il.add(new VarInsnNode(LSTORE, 17));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEndHit);
        il.add(new JumpInsnNode(GOTO, buildDto));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", 
                OBJ, LONG, DIR, INTEGER,
                TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP, TOP,
                OBJ));
        il.add(new VarInsnNode(ASTORE, 22));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new InsnNode(MONITOREXIT));
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 22));
        il.add(new InsnNode(ATHROW));

        il.add(buildDto);
        il.add(fullFrame(OBJ, LONG, DIR, INTEGER,
                D_BYTES, D_BYTES, D_BYTES, D_BYTES,
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, BOOL_BOX,
                LONG, LONG));
        il.add(new MethodInsnNode(INVOKESTATIC, DTO, "CreateEmptyDataSourceForDecoding", "()" + D_DTO, false));
        il.add(new VarInsnNode(ASTORE, 19));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(LLOAD, 1));
        il.add(new FieldInsnNode(PUTFIELD, DTO, "pos", "J"));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new FieldInsnNode(GETFIELD, DTO, "compressedDataByteArray", D_BAL));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "fill", "(" + D_BAL + D_BYTES + ")V", false));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new FieldInsnNode(GETFIELD, DTO, "compressedColumnGenStepByteArray", D_BAL));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "fill", "(" + D_BAL + D_BYTES + ")V", false));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new FieldInsnNode(GETFIELD, DTO, "compressedWorldCompressionModeByteArray", D_BAL));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "fill", "(" + D_BAL + D_BYTES + ")V", false));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new FieldInsnNode(GETFIELD, DTO, "compressedMappingByteArray", D_BAL));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "fill", "(" + D_BAL + D_BYTES + ")V", false));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new FieldInsnNode(PUTFIELD, DTO, "dataChecksum", "I"));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new FieldInsnNode(PUTFIELD, DTO, "dataFormatVersion", "B"));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new FieldInsnNode(PUTFIELD, DTO, "compressionModeValue", "B"));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new MethodInsnNode(INVOKESTATIC, BOOL_BOX, "valueOf", "(Z)" + D_BOOL_BOX, false));
        il.add(new FieldInsnNode(PUTFIELD, DTO, "applyToParent", D_BOOL_BOX));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new MethodInsnNode(INVOKESTATIC, BOOL_BOX, "valueOf", "(Z)" + D_BOOL_BOX, false));
        il.add(new FieldInsnNode(PUTFIELD, DTO, "applyToChildren", D_BOOL_BOX));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(ALOAD, 14));
        il.add(new FieldInsnNode(PUTFIELD, DTO, "regenerate", D_BOOL_BOX));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(LLOAD, 15));
        il.add(new FieldInsnNode(PUTFIELD, DTO, "lastModifiedUnixDateTime", "J"));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(LLOAD, 17));
        il.add(new FieldInsnNode(PUTFIELD, DTO, "createdUnixDateTime", "J"));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, "HITS", D_ATOMIC_LONG));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "incrementAndGet", "()J", false));
        il.add(new InsnNode(POP2));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new InsnNode(ARETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEndMiss, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(hit, tryEndHit, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 4;
        mn.maxLocals = 23;
        return mn;
    }

    private static MethodNode buildAdjRememberLegacy() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "remember", "(J" + D_DIR + D_DTO + ")V", null, null);
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_DEFAULT_SCOPE, D_OBJ));
        il.add(new VarInsnNode(LLOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "remember", "(" + D_OBJ + "J" + D_DIR + D_DTO + ")V", false));
        il.add(new InsnNode(RETURN));
        mn.maxStack = 5;
        mn.maxLocals = 4;
        return mn;
    }

    private static MethodNode buildAdjRememberScoped() {
        // Locals:
        // 0: repo, 1-2: pos, 3: dir, 4: dto, 5: dirIdx
        // 6: data, 7: gen, 8: comp, 9: mapping
        // 10: lock, 11: map, 12: row, 13: isNew, 14: newApplyP, 15: newApplyC
        // 16: same, 17: ex
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "remember", "(" + D_OBJ + "J" + D_DIR + D_DTO + ")V", null, null);
        InsnList il = mn.instructions;
        LabelNode badDir = new LabelNode();
        LabelNode dirOk = new LabelNode();
        LabelNode dNull = new LabelNode();
        LabelNode dDone = new LabelNode();
        LabelNode gNull = new LabelNode();
        LabelNode gDone = new LabelNode();
        LabelNode cNull = new LabelNode();
        LabelNode cDone = new LabelNode();
        LabelNode mNull = new LabelNode();
        LabelNode mDone = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode rowExists = new LabelNode();
        LabelNode afterLookup = new LabelNode();
        LabelNode nonNullDto = new LabelNode();
        LabelNode notSame = new LabelNode();
        LabelNode metaChecked = new LabelNode();
        LabelNode finishRow = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode handlerEnd = new LabelNode();
        LabelNode ret = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, badDir));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, DIR, "compassIndex", "I"));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IFLT, badDir));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ICONST_4));
        il.add(new JumpInsnNode(IF_ICMPLT, dirOk));
        il.add(badDir);
        il.add(fullFrame(OBJ, LONG, DIR, DTO));
        il.add(new InsnNode(RETURN));

        il.add(dirOk);
        il.add(fullFrame(OBJ, LONG, DIR, DTO, INTEGER));

        // Copy byte[] blobs before acquiring lock
        emitCopyDtoField(il, 4, "compressedDataByteArray", 6, dNull, dDone, 6);
        emitCopyDtoField(il, 4, "compressedColumnGenStepByteArray", 7, gNull, gDone, 7);
        emitCopyDtoField(il, 4, "compressedWorldCompressionModeByteArray", 8, cNull, cDone, 8);
        emitCopyDtoField(il, 4, "compressedMappingByteArray", 9, mNull, mDone, 9);

        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "oalgo$rowsFor", "(" + D_OBJ + "Z)" + D_MAP, false));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new VarInsnNode(LLOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, LONG_BOX, "valueOf", "(J)" + D_LONG_BOX, false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(" + D_OBJ + ")" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, ROW));
        il.add(new VarInsnNode(ASTORE, 12));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 13));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new JumpInsnNode(IFNONNULL, rowExists));
        il.add(new TypeInsnNode(NEW, ROW));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, ROW, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 12));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new VarInsnNode(LLOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, LONG_BOX, "valueOf", "(J)" + D_LONG_BOX, false));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(" + D_OBJ + D_OBJ + ")" + D_OBJ, true));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 13));
        il.add(new JumpInsnNode(GOTO, afterLookup));

        il.add(rowExists);
        il.add(fullFrame(
                OBJ, LONG, DIR, DTO, INTEGER,
                D_BYTES, D_BYTES, D_BYTES, D_BYTES,
                OBJ, MAP, ROW, INTEGER));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, "retainedBytes", "J"));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ROW, "byteSize", "()I", false));
        il.add(new InsnNode(I2L));
        il.add(new InsnNode(LSUB));
        il.add(new FieldInsnNode(PUTSTATIC, ADJ, "retainedBytes", "J"));

        il.add(afterLookup);
        il.add(fullFrame(
                OBJ, LONG, DIR, DTO, INTEGER,
                D_BYTES, D_BYTES, D_BYTES, D_BYTES,
                OBJ, MAP, ROW, INTEGER));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNONNULL, nonNullDto));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new InsnNode(ICONST_1));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "absent", "Z"));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "adjacent", D_BYTES2));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new MethodInsnNode(INVOKESTATIC, ARRAYS, "fill", "([Ljava/lang/Object;Ljava/lang/Object;)V", false));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "generationStep", D_BYTES));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "worldCompressionMode", D_BYTES));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "mapping", D_BYTES));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new FieldInsnNode(PUTFIELD, ROW, F_REGENERATE, D_BOOL_BOX));
        il.add(new JumpInsnNode(GOTO, finishRow));

        il.add(nonNullDto);
        il.add(fullFrame(
                OBJ, LONG, DIR, DTO, INTEGER,
                D_BYTES, D_BYTES, D_BYTES, D_BYTES,
                OBJ, MAP, ROW, INTEGER));
        il.add(new FieldInsnNode(GETSTATIC, BOOL_BOX, "TRUE", D_BOOL_BOX));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "applyToParent", D_BOOL_BOX));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BOOL_BOX, "equals", "(" + D_OBJ + ")Z", false));
        il.add(new VarInsnNode(ISTORE, 14));
        il.add(new FieldInsnNode(GETSTATIC, BOOL_BOX, "TRUE", D_BOOL_BOX));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "applyToChildren", D_BOOL_BOX));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BOOL_BOX, "equals", "(" + D_OBJ + ")Z", false));
        il.add(new VarInsnNode(ISTORE, 15));

        // Check whether existing row metadata & mapping match the incoming dto exactly;
        // if not, clear all other directions so adjacent[otherDir] is never paired with a new mapping.
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new JumpInsnNode(IFNE, notSame));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "absent", "Z"));
        il.add(new JumpInsnNode(IFNE, notSame));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "checksum", "I"));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "dataChecksum", "I"));
        il.add(new JumpInsnNode(IF_ICMPNE, notSame));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "formatVersion", "B"));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "dataFormatVersion", "B"));
        il.add(new JumpInsnNode(IF_ICMPNE, notSame));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "compressionMode", "B"));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "compressionModeValue", "B"));
        il.add(new JumpInsnNode(IF_ICMPNE, notSame));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "applyToParent", "Z"));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new JumpInsnNode(IF_ICMPNE, notSame));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "applyToChildren", "Z"));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new JumpInsnNode(IF_ICMPNE, notSame));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, F_REGENERATE, D_BOOL_BOX));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "regenerate", D_BOOL_BOX));
        il.add(new MethodInsnNode(INVOKESTATIC, OBJECTS, "equals", "(" + D_OBJ + D_OBJ + ")Z", false));
        il.add(new JumpInsnNode(IFEQ, notSame));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "lastModifiedUnixTime", "J"));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "lastModifiedUnixDateTime", "J"));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFNE, notSame));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "createdUnixTime", "J"));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "createdUnixDateTime", "J"));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFNE, notSame));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "mapping", D_BYTES));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKESTATIC, ARRAYS, "equals", "([B[B)Z", false));
        il.add(new JumpInsnNode(IFEQ, notSame));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "generationStep", D_BYTES));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKESTATIC, ARRAYS, "equals", "([B[B)Z", false));
        il.add(new JumpInsnNode(IFEQ, notSame));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "worldCompressionMode", D_BYTES));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKESTATIC, ARRAYS, "equals", "([B[B)Z", false));
        il.add(new JumpInsnNode(IFNE, metaChecked));

        il.add(notSame);
        il.add(fullFrame(
                OBJ, LONG, DIR, DTO, INTEGER,
                D_BYTES, D_BYTES, D_BYTES, D_BYTES,
                OBJ, MAP, ROW, INTEGER, INTEGER, INTEGER));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "adjacent", D_BYTES2));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new MethodInsnNode(INVOKESTATIC, ARRAYS, "fill", "([Ljava/lang/Object;Ljava/lang/Object;)V", false));

        il.add(metaChecked);
        il.add(fullFrame(
                OBJ, LONG, DIR, DTO, INTEGER,
                D_BYTES, D_BYTES, D_BYTES, D_BYTES,
                OBJ, MAP, ROW, INTEGER, INTEGER, INTEGER));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new InsnNode(ICONST_0));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "absent", "Z"));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETFIELD, ROW, "adjacent", D_BYTES2));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new InsnNode(AASTORE));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "generationStep", D_BYTES));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "worldCompressionMode", D_BYTES));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "mapping", D_BYTES));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "dataChecksum", "I"));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "checksum", "I"));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "dataFormatVersion", "B"));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "formatVersion", "B"));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "compressionModeValue", "B"));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "compressionMode", "B"));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "applyToParent", "Z"));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "applyToChildren", "Z"));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "regenerate", D_BOOL_BOX));
        il.add(new FieldInsnNode(PUTFIELD, ROW, F_REGENERATE, D_BOOL_BOX));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "lastModifiedUnixDateTime", "J"));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "lastModifiedUnixTime", "J"));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, DTO, "createdUnixDateTime", "J"));
        il.add(new FieldInsnNode(PUTFIELD, ROW, "createdUnixTime", "J"));

        il.add(finishRow);
        il.add(fullFrame(
                OBJ, LONG, DIR, DTO, INTEGER,
                D_BYTES, D_BYTES, D_BYTES, D_BYTES,
                OBJ, MAP, ROW));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, "retainedBytes", "J"));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ROW, "byteSize", "()I", false));
        il.add(new InsnNode(I2L));
        il.add(new InsnNode(LADD));
        il.add(new FieldInsnNode(PUTSTATIC, ADJ, "retainedBytes", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "trim", "()V", false));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEnd);
        il.add(new JumpInsnNode(GOTO, ret));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", 
                OBJ, LONG, DIR, DTO, INTEGER,
                D_BYTES, D_BYTES, D_BYTES, D_BYTES,
                OBJ));
        il.add(new VarInsnNode(ASTORE, 16));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new InsnNode(MONITOREXIT));
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new InsnNode(ATHROW));

        il.add(ret);
        il.add(fullFrame(OBJ, LONG, DIR, DTO, INTEGER,
                D_BYTES, D_BYTES, D_BYTES, D_BYTES));
        il.add(new InsnNode(RETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 5;
        mn.maxLocals = 17;
        return mn;
    }

    private static void emitCopyDtoField(InsnList il, int dtoLocal, String field, int dstLocal,
                                         LabelNode isNull, LabelNode done, int frameSlotCount) {
        List<Object> base = new ArrayList<>();
        base.add(OBJ);
        base.add(LONG);
        base.add(DIR);
        base.add(DTO);
        base.add(INTEGER);
        for (int i = 6; i < frameSlotCount; i++) {
            base.add(D_BYTES);
        }
        il.add(new VarInsnNode(ALOAD, dtoLocal));
        il.add(new JumpInsnNode(IFNULL, isNull));
        il.add(new VarInsnNode(ALOAD, dtoLocal));
        il.add(new FieldInsnNode(GETFIELD, DTO, field, D_BAL));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "copyOf", "(" + D_BAL + ")" + D_BYTES, false));
        il.add(new JumpInsnNode(GOTO, done));
        il.add(isNull);
        il.add(new FrameNode(F_FULL, base.size(), base.toArray(), 0, new Object[0]));
        il.add(new InsnNode(ACONST_NULL));
        il.add(done);
        il.add(new FrameNode(F_FULL, base.size(), base.toArray(), 1, new Object[]{D_BYTES}));
        il.add(new VarInsnNode(ASTORE, dstLocal));
    }

    private static MethodNode buildAdjInvalidateLegacy() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "invalidate", "(J)V", null, null);
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_DEFAULT_SCOPE, D_OBJ));
        il.add(new VarInsnNode(LLOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "invalidate", "(" + D_OBJ + "J)V", false));
        il.add(new InsnNode(RETURN));
        mn.maxStack = 3;
        mn.maxLocals = 2;
        return mn;
    }

    private static MethodNode buildAdjInvalidateScoped() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "invalidate", "(" + D_OBJ + "J)V", null, null);
        InsnList il = mn.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode done = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode handlerEnd = new LabelNode();
        LabelNode ret = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "oalgo$rowsFor", "(" + D_OBJ + "Z)" + D_MAP, false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, done));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(LLOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, LONG_BOX, "valueOf", "(J)" + D_LONG_BOX, false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "remove", "(" + D_OBJ + ")" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, ROW));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, done));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, "retainedBytes", "J"));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ROW, "byteSize", "()I", false));
        il.add(new InsnNode(I2L));
        il.add(new InsnNode(LSUB));
        il.add(new FieldInsnNode(PUTSTATIC, ADJ, "retainedBytes", "J"));
        il.add(done);
        il.add(fullFrame(OBJ, LONG, OBJ));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEnd);
        il.add(new JumpInsnNode(GOTO, ret));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", OBJ, LONG, OBJ));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(MONITOREXIT));
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new InsnNode(ATHROW));

        il.add(ret);
        il.add(fullFrame(OBJ, LONG));
        il.add(new InsnNode(RETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 4;
        mn.maxLocals = 7;
        return mn;
    }

    private static MethodNode buildAdjClearScoped() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "clear", "(" + D_OBJ + ")V", null, null);
        InsnList il = mn.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode done = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode handlerEnd = new LabelNode();
        LabelNode ret = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);
        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "oalgo$scopeOf", "(" + D_OBJ + ")" + D_OBJ, false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "remove", "(" + D_OBJ + ")" + D_OBJ, true));
        il.add(new JumpInsnNode(IFNULL, done));
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "oalgo$recomputeRetainedBytes", "()J", false));
        il.add(new InsnNode(POP2));
        il.add(done);
        il.add(fullFrame(OBJ, OBJ));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEnd);
        il.add(new JumpInsnNode(GOTO, ret));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", OBJ, OBJ));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(MONITOREXIT));
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ATHROW));

        il.add(ret);
        il.add(fullFrame(OBJ));
        il.add(new InsnNode(RETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 2;
        mn.maxLocals = 3;
        return mn;
    }

    private static MethodNode buildAdjClearLegacy() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "clear", "()V", null, null);
        InsnList il = mn.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode handlerEnd = new LabelNode();
        LabelNode after = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);
        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "clear", "()V", true));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, "ROWS", D_MAP));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "clear", "()V", true));
        il.add(new InsnNode(LCONST_0));
        il.add(new FieldInsnNode(PUTSTATIC, ADJ, "retainedBytes", "J"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEnd);
        il.add(new JumpInsnNode(GOTO, after));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", OBJ));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ATHROW));

        il.add(after);
        il.add(fullFrame());
        il.add(new FieldInsnNode(GETSTATIC, ADJ, "HITS", D_ATOMIC_LONG));
        il.add(new InsnNode(LCONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "set", "(J)V", false));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, "MISSES", D_ATOMIC_LONG));
        il.add(new InsnNode(LCONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "set", "(J)V", false));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, "EVICTIONS", D_ATOMIC_LONG));
        il.add(new InsnNode(LCONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "set", "(J)V", false));
        il.add(new InsnNode(RETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 3;
        mn.maxLocals = 2;
        return mn;
    }

    private static MethodNode buildAdjRetainedMegabytes() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "retainedMegabytes", "()J", null, null);
        InsnList il = mn.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode handlerEnd = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);
        il.add(new MethodInsnNode(INVOKESTATIC, ADJ, "oalgo$recomputeRetainedBytes", "()J", false));
        il.add(new LdcInsnNode(1048576L));
        il.add(new InsnNode(LDIV));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEnd);
        il.add(new InsnNode(LRETURN));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", OBJ));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ATHROW));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 4;
        mn.maxLocals = 2;
        return mn;
    }

    private static MethodNode buildAdjSize() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "size", "()I", null, null);
        InsnList il = mn.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode loop = new LabelNode();
        LabelNode loopEnd = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode handlerEnd = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new FieldInsnNode(GETSTATIC, ADJ, F_REPO_ROWS, D_MAP));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(loop);
        il.add(fullFrame(OBJ, INTEGER, ITER));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, loopEnd));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, MAP));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "size", "()I", true));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new JumpInsnNode(GOTO, loop));
        il.add(loopEnd);
        il.add(fullFrame(OBJ, INTEGER, ITER));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEnd);
        il.add(new InsnNode(IRETURN));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", OBJ));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ATHROW));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 2;
        mn.maxLocals = 4;
        return mn;
    }

    private static boolean isCscPatched(ClassNode cn) {
        return findField(cn, F_REPO_COMPLETE, D_MAP) != null
                && findField(cn, F_DEFAULT_SCOPE, D_OBJ) != null
                && findMethod(cn, "fillIfComplete", "(" + D_OBJ + "J" + D_BAL + ")Z") != null
                && findMethod(cn, "recordIfComplete", "(" + D_OBJ + "J" + D_BAL + ")V") != null
                && findMethod(cn, "invalidate", "(" + D_OBJ + "J)V") != null
                && findMethod(cn, "clear", "(" + D_OBJ + ")V") != null;
    }

    private static boolean patchCompleteSectionCache(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        if (!CSC.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        if (findField(cn, "COMPLETE", "B") == null || findField(cn, "COMPLETE_SECTIONS", D_L2I_MAP) == null) {
            throw new IllegalStateException("CompleteSectionCache missing expected fields");
        }
        if (isCscPatched(cn)) {
            return false;
        }
        if (!apply) {
            return true;
        }

        if (findField(cn, F_REPO_COMPLETE, D_MAP) == null) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, F_REPO_COMPLETE, D_MAP, null, null));
        }
        if (findField(cn, F_DEFAULT_SCOPE, D_OBJ) == null) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, F_DEFAULT_SCOPE, D_OBJ, null, null));
        }

        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        boolean initAdded = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC && CSC.equals(fi.owner)
                    && F_REPO_COMPLETE.equals(fi.name)) {
                initAdded = true;
                break;
            }
        }
        if (!initAdded) {
            AbstractInsnNode ret = null;
            for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
                if (n.getOpcode() == RETURN) {
                    ret = n;
                    break;
                }
            }
            if (ret == null) {
                throw new IllegalStateException("CompleteSectionCache.<clinit> missing RETURN");
            }
            InsnList add = new InsnList();
            add.add(new TypeInsnNode(NEW, WEAK_MAP));
            add.add(new InsnNode(DUP));
            add.add(new MethodInsnNode(INVOKESPECIAL, WEAK_MAP, "<init>", "()V", false));
            add.add(new FieldInsnNode(PUTSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
            add.add(new LdcInsnNode(Type.getObjectType(CSC)));
            add.add(new FieldInsnNode(PUTSTATIC, CSC, F_DEFAULT_SCOPE, D_OBJ));
            clinit.instructions.insertBefore(ret, add);
        }

        replaceOrAddMethod(cn, buildCscScopeOf());
        replaceOrAddMethod(cn, buildCscFillLegacy());
        replaceOrAddMethod(cn, buildCscFillScoped());
        replaceOrAddMethod(cn, buildCscRecordLegacy());
        replaceOrAddMethod(cn, buildCscRecordScoped());
        replaceOrAddMethod(cn, buildCscInvalidateScoped());
        replaceOrAddMethod(cn, buildCscClearScoped());
        replaceOrAddMethod(cn, buildCscClearLegacy());
        replaceOrAddMethod(cn, buildCscSize());

        writeAndVerify(p, cn);
        return true;
    }

    private static MethodNode buildCscScopeOf() {
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$scopeOf", "(" + D_OBJ + ")" + D_OBJ, null, null);
        InsnList il = mn.instructions;
        LabelNode nonNull = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNONNULL, nonNull));
        il.add(new FieldInsnNode(GETSTATIC, CSC, F_DEFAULT_SCOPE, D_OBJ));
        il.add(new InsnNode(ARETURN));
        il.add(nonNull);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ARETURN));
        mn.maxStack = 1;
        mn.maxLocals = 1;
        return mn;
    }

    private static MethodNode buildCscFillLegacy() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "fillIfComplete", "(J" + D_BAL + ")Z", null, null);
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(GETSTATIC, CSC, F_DEFAULT_SCOPE, D_OBJ));
        il.add(new VarInsnNode(LLOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, CSC, "fillIfComplete", "(" + D_OBJ + "J" + D_BAL + ")Z", false));
        il.add(new InsnNode(IRETURN));
        mn.maxStack = 4;
        mn.maxLocals = 3;
        return mn;
    }

    private static MethodNode buildCscFillScoped() {
        // 0: repo, 1-2: pos, 3: out, 4: count, 5: lock/i, 6: map, 7: ex
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "fillIfComplete", "(" + D_OBJ + "J" + D_BAL + ")Z", null, null);
        InsnList il = mn.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode gotCount = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode handlerEnd = new LabelNode();
        LabelNode afterLock = new LabelNode();
        LabelNode fill = new LabelNode();
        LabelNode loop = new LabelNode();
        LabelNode done = new LabelNode();

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new FieldInsnNode(GETSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);
        il.add(new FieldInsnNode(GETSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, CSC, "oalgo$scopeOf", "(" + D_OBJ + ")" + D_OBJ, false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(" + D_OBJ + ")" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, L2I_MAP));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNULL, gotCount));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(LLOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, L2I_MAP, "get", "(J)I", true));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(gotCount);
        il.add(fullFrame(OBJ, LONG, BAL, INTEGER, OBJ, L2I_MAP));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEnd);
        il.add(new JumpInsnNode(GOTO, afterLock));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", OBJ, LONG, BAL, INTEGER, OBJ));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(MONITOREXIT));
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new InsnNode(ATHROW));

        il.add(afterLock);
        il.add(fullFrame(OBJ, LONG, BAL, INTEGER));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IFGT, fill));
        il.add(new FieldInsnNode(GETSTATIC, CSC, "MISSES", D_ATOMIC_LONG));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "incrementAndGet", "()J", false));
        il.add(new InsnNode(POP2));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        il.add(fill);
        il.add(fullFrame(OBJ, LONG, BAL, INTEGER));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BAL, "clear", "()V", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(loop);
        il.add(fullFrame(OBJ, LONG, BAL, INTEGER, INTEGER));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGE, done));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETSTATIC, CSC, "COMPLETE", "B"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BAL, "add", "(B)Z", false));
        il.add(new InsnNode(POP));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(GOTO, loop));

        il.add(done);
        il.add(fullFrame(OBJ, LONG, BAL, INTEGER, INTEGER));
        il.add(new FieldInsnNode(GETSTATIC, CSC, "HITS", D_ATOMIC_LONG));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_LONG, "incrementAndGet", "()J", false));
        il.add(new InsnNode(POP2));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 3;
        mn.maxLocals = 8;
        return mn;
    }

    private static MethodNode buildCscRecordLegacy() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "recordIfComplete", "(J" + D_BAL + ")V", null, null);
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(GETSTATIC, CSC, F_DEFAULT_SCOPE, D_OBJ));
        il.add(new VarInsnNode(LLOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, CSC, "recordIfComplete", "(" + D_OBJ + "J" + D_BAL + ")V", false));
        il.add(new InsnNode(RETURN));
        mn.maxStack = 4;
        mn.maxLocals = 3;
        return mn;
    }

    private static MethodNode buildCscRecordScoped() {
        // 0: repo, 1-2: pos, 3: steps, 4: size, 5: i/lock, 6: scope, 7: map, 8: ex
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "recordIfComplete", "(" + D_OBJ + "J" + D_BAL + ")V", null, null);
        InsnList il = mn.instructions;
        LabelNode nonEmpty = new LabelNode();
        LabelNode checkLoop = new LabelNode();
        LabelNode checkOk = new LabelNode();
        LabelNode record = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode hasMap = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode handlerEnd = new LabelNode();
        LabelNode ret = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BAL, "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IFNE, nonEmpty));
        il.add(new InsnNode(RETURN));

        il.add(nonEmpty);
        il.add(fullFrame(OBJ, LONG, BAL, INTEGER));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(checkLoop);
        il.add(fullFrame(OBJ, LONG, BAL, INTEGER, INTEGER));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGE, record));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BAL, "getByte", "(I)B", false));
        il.add(new FieldInsnNode(GETSTATIC, CSC, "COMPLETE", "B"));
        il.add(new JumpInsnNode(IF_ICMPGE, checkOk));
        il.add(new InsnNode(RETURN));
        il.add(checkOk);
        il.add(fullFrame(OBJ, LONG, BAL, INTEGER, INTEGER));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(GOTO, checkLoop));

        il.add(record);
        il.add(fullFrame(OBJ, LONG, BAL, INTEGER, INTEGER));
        il.add(new FieldInsnNode(GETSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, CSC, "oalgo$scopeOf", "(" + D_OBJ + ")" + D_OBJ, false));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new FieldInsnNode(GETSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(" + D_OBJ + ")" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, L2I_MAP));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNONNULL, hasMap));
        il.add(new TypeInsnNode(NEW, L2I_HASH));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, L2I_HASH, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new FieldInsnNode(GETSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(" + D_OBJ + D_OBJ + ")" + D_OBJ, true));
        il.add(new InsnNode(POP));
        il.add(hasMap);
        il.add(fullFrame(OBJ, LONG, BAL, INTEGER, OBJ, OBJ, L2I_MAP));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(LLOAD, 1));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, L2I_MAP, "put", "(JI)I", true));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEnd);
        il.add(new JumpInsnNode(GOTO, ret));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", OBJ, LONG, BAL, INTEGER, OBJ));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(MONITOREXIT));
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new InsnNode(ATHROW));

        il.add(ret);
        il.add(fullFrame(OBJ, LONG, BAL, INTEGER));
        il.add(new InsnNode(RETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 4;
        mn.maxLocals = 9;
        return mn;
    }

    private static MethodNode buildCscInvalidateScoped() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "invalidate", "(" + D_OBJ + "J)V", null, null);
        InsnList il = mn.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode done = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode handlerEnd = new LabelNode();
        LabelNode ret = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);
        il.add(new FieldInsnNode(GETSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, CSC, "oalgo$scopeOf", "(" + D_OBJ + ")" + D_OBJ, false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(" + D_OBJ + ")" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, L2I_MAP));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, done));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(LLOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, L2I_MAP, "remove", "(J)I", true));
        il.add(new InsnNode(POP));
        il.add(done);
        il.add(fullFrame(OBJ, LONG, OBJ));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEnd);
        il.add(new JumpInsnNode(GOTO, ret));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", OBJ, LONG, OBJ));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(MONITOREXIT));
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(ATHROW));

        il.add(ret);
        il.add(fullFrame(OBJ, LONG));
        il.add(new InsnNode(RETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 3;
        mn.maxLocals = 6;
        return mn;
    }

    private static MethodNode buildCscClearScoped() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "clear", "(" + D_OBJ + ")V", null, null);
        InsnList il = mn.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode handlerEnd = new LabelNode();
        LabelNode ret = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);
        il.add(new FieldInsnNode(GETSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, CSC, "oalgo$scopeOf", "(" + D_OBJ + ")" + D_OBJ, false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "remove", "(" + D_OBJ + ")" + D_OBJ, true));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEnd);
        il.add(new JumpInsnNode(GOTO, ret));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", OBJ, OBJ));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(MONITOREXIT));
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ATHROW));

        il.add(ret);
        il.add(fullFrame(OBJ));
        il.add(new InsnNode(RETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 2;
        mn.maxLocals = 3;
        return mn;
    }

    private static MethodNode buildCscClearLegacy() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "clear", "()V", null, null);
        InsnList il = mn.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode handlerEnd = new LabelNode();
        LabelNode ret = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);
        il.add(new FieldInsnNode(GETSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "clear", "()V", true));
        il.add(new FieldInsnNode(GETSTATIC, CSC, "COMPLETE_SECTIONS", D_L2I_MAP));
        il.add(new MethodInsnNode(INVOKEINTERFACE, L2I_MAP, "clear", "()V", true));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEnd);
        il.add(new JumpInsnNode(GOTO, ret));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", OBJ));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ATHROW));

        il.add(ret);
        il.add(fullFrame());
        il.add(new InsnNode(RETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 2;
        mn.maxLocals = 2;
        return mn;
    }

    private static MethodNode buildCscSize() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "size", "()I", null, null);
        InsnList il = mn.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode loop = new LabelNode();
        LabelNode loopEnd = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        LabelNode handlerEnd = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new InsnNode(MONITORENTER));
        il.add(tryStart);
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new FieldInsnNode(GETSTATIC, CSC, F_REPO_COMPLETE, D_MAP));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(loop);
        il.add(fullFrame(OBJ, INTEGER, ITER));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, loopEnd));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()" + D_OBJ, true));
        il.add(new TypeInsnNode(CHECKCAST, L2I_MAP));
        il.add(new MethodInsnNode(INVOKEINTERFACE, L2I_MAP, "size", "()I", true));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new JumpInsnNode(GOTO, loop));
        il.add(loopEnd);
        il.add(fullFrame(OBJ, INTEGER, ITER));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(tryEnd);
        il.add(new InsnNode(IRETURN));

        il.add(handler);
        il.add(catchFrame("java/lang/Throwable", OBJ));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(MONITOREXIT));
        il.add(handlerEnd);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ATHROW));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(handler, handlerEnd, handler, null));
        mn.maxStack = 2;
        mn.maxLocals = 4;
        return mn;
    }

    private static boolean patchRepoMixin(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        if (!REPO_MIXIN.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        boolean changed = false;

        MethodNode mSkip = requireMethod(cn, "seedrenderer$skipQueryForCompleteSections",
                "(J" + D_BAL + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (hasCall(mSkip, CSC, "fillIfComplete", "(J" + D_BAL + ")Z")) {
            changed = true;
            if (apply) {
                insertThisBeforeFirstLload1(mSkip, CSC, "fillIfComplete", "(J" + D_BAL + ")Z", "(" + D_OBJ + "J" + D_BAL + ")Z");
            }
        } else if (!hasCall(mSkip, CSC, "fillIfComplete", "(" + D_OBJ + "J" + D_BAL + ")Z")) {
            throw new IllegalStateException("Unexpected body in seedrenderer$skipQueryForCompleteSections");
        }

        MethodNode mRemC = requireMethod(cn, "seedrenderer$rememberCompleteSections",
                "(J" + D_BAL + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (hasCall(mRemC, CSC, "recordIfComplete", "(J" + D_BAL + ")V")) {
            changed = true;
            if (apply) {
                insertThisBeforeFirstLload1(mRemC, CSC, "recordIfComplete", "(J" + D_BAL + ")V", "(" + D_OBJ + "J" + D_BAL + ")V");
            }
        } else if (!hasCall(mRemC, CSC, "recordIfComplete", "(" + D_OBJ + "J" + D_BAL + ")V")) {
            throw new IllegalStateException("Unexpected body in seedrenderer$rememberCompleteSections");
        }

        MethodNode mServe = requireMethod(cn, "seedrenderer$serveAdjacentFromMemory",
                "(J" + D_DIR + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (hasCall(mServe, ADJ, "isKnownAbsent", "(J)Z") || hasCall(mServe, ADJ, "take", "(J" + D_DIR + ")" + D_DTO)) {
            changed = true;
            if (apply) {
                rewriteCallWithThisBeforeArg(mServe, ADJ, "isKnownAbsent", "(J)Z", "(" + D_OBJ + "J)Z", 1, LLOAD);
                rewriteCallWithThisBeforeArg(mServe, ADJ, "take", "(J" + D_DIR + ")" + D_DTO, "(" + D_OBJ + "J" + D_DIR + ")" + D_DTO, 1, LLOAD);
            }
        } else if (!hasCall(mServe, ADJ, "isKnownAbsent", "(" + D_OBJ + "J)Z")
                || !hasCall(mServe, ADJ, "take", "(" + D_OBJ + "J" + D_DIR + ")" + D_DTO)) {
            throw new IllegalStateException("Unexpected body in seedrenderer$serveAdjacentFromMemory");
        }

        MethodNode mRemA = requireMethod(cn, "seedrenderer$rememberAdjacent",
                "(J" + D_DIR + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (hasCall(mRemA, ADJ, "remember", "(J" + D_DIR + D_DTO + ")V")) {
            changed = true;
            if (apply) {
                insertThisBeforeFirstLload1(mRemA, ADJ, "remember", "(J" + D_DIR + D_DTO + ")V", "(" + D_OBJ + "J" + D_DIR + D_DTO + ")V");
            }
        } else if (!hasCall(mRemA, ADJ, "remember", "(" + D_OBJ + "J" + D_DIR + D_DTO + ")V")) {
            throw new IllegalStateException("Unexpected body in seedrenderer$rememberAdjacent");
        }

        for (String name : new String[]{"seedrenderer$invalidateOnApplyToParent", "seedrenderer$invalidateOnApplyToChild"}) {
            MethodNode mInv = requireMethod(cn, name,
                    "(JZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
            if (hasCall(mInv, ADJ, "invalidate", "(J)V")) {
                changed = true;
                if (apply) {
                    insertThisBeforeFirstLload1(mInv, ADJ, "invalidate", "(J)V", "(" + D_OBJ + "J)V");
                }
            } else if (!hasCall(mInv, ADJ, "invalidate", "(" + D_OBJ + "J)V")) {
                throw new IllegalStateException("Unexpected body in " + name);
            }
        }

        MethodNode mReset = requireMethod(cn, "seedrenderer$resetCachesForNewWorld",
                "(Ljava/lang/String;Ljava/io/File;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (hasCall(mReset, ADJ, "clear", "()V") || hasCall(mReset, CSC, "clear", "()V")) {
            changed = true;
            if (apply) {
                rewriteZeroArgToThis(mReset, ADJ, "clear", "(" + D_OBJ + ")V");
                rewriteZeroArgToThis(mReset, CSC, "clear", "(" + D_OBJ + ")V");
            }
        } else if (!hasCall(mReset, ADJ, "clear", "(" + D_OBJ + ")V")
                || !hasCall(mReset, CSC, "clear", "(" + D_OBJ + ")V")) {
            throw new IllegalStateException("Unexpected body in seedrenderer$resetCachesForNewWorld");
        }

        if (changed && apply) {
            writeAndVerify(p, cn);
        }
        return changed;
    }

    private static boolean patchWriteMixin(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        if (!WRITE_MIXIN.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        boolean changed = false;

        MethodNode mSave = requireMethod(cn, "seedgen$invalidateOnSave",
                "(Lcom/seibel/distanthorizons/core/sql/dto/IBaseDTO;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (hasCall(mSave, ADJ, "invalidate", "(J)V")) {
            changed = true;
            if (apply) {
                patchWriteLongInvalidate(mSave, 4, true);
            }
        } else if (!hasCall(mSave, ADJ, "invalidate", "(" + D_OBJ + "J)V")
                || !hasCall(mSave, CSC, "invalidate", "(" + D_OBJ + "J)V")) {
            throw new IllegalStateException("Unexpected body in seedgen$invalidateOnSave");
        }

        MethodNode mDel = requireMethod(cn, "seedgen$invalidateOnDelete",
                "(Ljava/lang/Object;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (hasCall(mDel, ADJ, "invalidate", "(J)V")) {
            changed = true;
            if (apply) {
                patchWriteLongInvalidate(mDel, 3, true);
            }
        } else if (!hasCall(mDel, ADJ, "invalidate", "(" + D_OBJ + "J)V")
                || !hasCall(mDel, CSC, "invalidate", "(" + D_OBJ + "J)V")) {
            throw new IllegalStateException("Unexpected body in seedgen$invalidateOnDelete");
        }

        MethodNode mDelAll = requireMethod(cn, "seedgen$invalidateOnDeleteAll",
                "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (hasCall(mDelAll, ADJ, "clear", "()V")) {
            changed = true;
            if (apply) {
                MethodInsnNode call = findCall(mDelAll, ADJ, "clear", "()V");
                mDelAll.instructions.insertBefore(call, new VarInsnNode(ALOAD, 0));
                call.desc = "(" + D_OBJ + ")V";
                InsnList extra = new InsnList();
                extra.add(new VarInsnNode(ALOAD, 0));
                extra.add(new MethodInsnNode(INVOKESTATIC, CSC, "clear", "(" + D_OBJ + ")V", false));
                mDelAll.instructions.insert(call, extra);
            }
        } else if (!hasCall(mDelAll, ADJ, "clear", "(" + D_OBJ + ")V")
                || !hasCall(mDelAll, CSC, "clear", "(" + D_OBJ + ")V")) {
            throw new IllegalStateException("Unexpected body in seedgen$invalidateOnDeleteAll");
        }

        if (changed && apply) {
            writeAndVerify(p, cn);
        }
        return changed;
    }

    private static void patchWriteLongInvalidate(MethodNode mn, int boxedLocal, boolean alsoCsc) {
        MethodInsnNode call = findCall(mn, ADJ, "invalidate", "(J)V");
        AbstractInsnNode longVal = prevReal(call);
        AbstractInsnNode aloadBox = prevReal(longVal);
        if (!(aloadBox instanceof VarInsnNode vi) || vi.getOpcode() != ALOAD || vi.var != boxedLocal
                || !(longVal instanceof MethodInsnNode lv) || !LONG_BOX.equals(lv.owner) || !"longValue".equals(lv.name)) {
            throw new IllegalStateException("Unexpected invalidate sequence in " + mn.name);
        }
        mn.instructions.insertBefore(aloadBox, new VarInsnNode(ALOAD, 0));
        call.desc = "(" + D_OBJ + "J)V";
        if (alsoCsc) {
            InsnList extra = new InsnList();
            extra.add(new VarInsnNode(ALOAD, 0));
            extra.add(new VarInsnNode(ALOAD, boxedLocal));
            extra.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_BOX, "longValue", "()J", false));
            extra.add(new MethodInsnNode(INVOKESTATIC, CSC, "invalidate", "(" + D_OBJ + "J)V", false));
            mn.instructions.insert(call, extra);
        }
    }

    private static MethodInsnNode findCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && mi.owner.equals(owner) && mi.name.equals(name) && mi.desc.equals(desc)) {
                return mi;
            }
        }
        throw new IllegalStateException("Missing call " + owner + "." + name + desc + " in " + mn.name);
    }

    private static void insertThisBeforeFirstLload1(MethodNode mn, String owner, String name, String oldDesc, String newDesc) {
        MethodInsnNode call = findCall(mn, owner, name, oldDesc);
        AbstractInsnNode lload = prevRealMatching(call, LLOAD, 1);
        if (lload == null) {
            throw new IllegalStateException("No LLOAD 1 before " + name + " in " + mn.name);
        }
        mn.instructions.insertBefore(lload, new VarInsnNode(ALOAD, 0));
        call.desc = newDesc;
    }

    private static void rewriteCallWithThisBeforeArg(MethodNode mn, String owner, String name,
                                                      String oldDesc, String newDesc, int varIdx, int opcode) {
        MethodInsnNode call = findCall(mn, owner, name, oldDesc);
        AbstractInsnNode load = prevRealMatching(call, opcode, varIdx);
        if (load == null) {
            throw new IllegalStateException("No load var " + varIdx + " before " + name + " in " + mn.name);
        }
        mn.instructions.insertBefore(load, new VarInsnNode(ALOAD, 0));
        call.desc = newDesc;
    }

    private static void rewriteZeroArgToThis(MethodNode mn, String owner, String name, String newDesc) {
        MethodInsnNode call = findCall(mn, owner, name, "()V");
        mn.instructions.insertBefore(call, new VarInsnNode(ALOAD, 0));
        call.desc = newDesc;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static AbstractInsnNode prevRealMatching(AbstractInsnNode n, int opcode, int varIdx) {
        for (AbstractInsnNode cur = n.getPrevious(); cur != null; cur = cur.getPrevious()) {
            if (cur instanceof VarInsnNode vi && vi.getOpcode() == opcode && vi.var == varIdx) {
                return cur;
            }
        }
        return null;
    }
}
"""

BEHAVIOR_TEST_STUBS = {
    "com/seibel/distanthorizons/api/enums/worldGeneration/EDhApiWorldGenerationStep.java": r"""
package com.seibel.distanthorizons.api.enums.worldGeneration;
public enum EDhApiWorldGenerationStep {
    EMPTY(0), STRUCTURE_START(1), STRUCTURE_REFERENCE(2), BIOMES(3), NOISE(4), SURFACE(5), CARVERS(6), LIQUID_CARVERS(7), FEATURES(8), LIGHT(9);
    public final byte value;
    EDhApiWorldGenerationStep(int v) { this.value = (byte) v; }
}
""",
    "com/seibel/distanthorizons/core/enums/EDhDirection.java": r"""
package com.seibel.distanthorizons.core.enums;
public enum EDhDirection {
    NORTH(0), SOUTH(1), EAST(2), WEST(3), UP(-1), DOWN(-1);
    public final int compassIndex;
    EDhDirection(int i) { this.compassIndex = i; }
}
""",
    "it/unimi/dsi/fastutil/bytes/ByteArrayList.java": r"""
package it.unimi.dsi.fastutil.bytes;
import java.util.Arrays;
public class ByteArrayList {
    private byte[] a;
    private int size;
    public ByteArrayList() { this.a = new byte[0]; }
    public ByteArrayList(byte[] src) { this.a = Arrays.copyOf(src, src.length); this.size = src.length; }
    public byte[] elements() { return a; }
    public int size() { return size; }
    public byte getByte(int i) { return a[i]; }
    public void clear() { size = 0; }
    public boolean add(byte v) {
        if (size == a.length) a = Arrays.copyOf(a, Math.max(8, a.length * 2));
        a[size++] = v;
        return true;
    }
    public void addElements(int idx, byte[] src) {
        if (idx == 0 && size == 0) {
            a = Arrays.copyOf(src, src.length);
            size = src.length;
        } else {
            throw new UnsupportedOperationException();
        }
    }
}
""",
    "it/unimi/dsi/fastutil/longs/Long2IntMap.java": r"""
package it.unimi.dsi.fastutil.longs;
public interface Long2IntMap {
    int get(long k);
    int put(long k, int v);
    int remove(long k);
    void clear();
    int size();
}
""",
    "it/unimi/dsi/fastutil/longs/Long2IntOpenHashMap.java": r"""
package it.unimi.dsi.fastutil.longs;
import java.util.HashMap;
public class Long2IntOpenHashMap implements Long2IntMap {
    private final HashMap<Long, Integer> m = new HashMap<>();
    public int get(long k) { return m.getOrDefault(k, 0); }
    public int put(long k, int v) { Integer old = m.put(k, v); return old == null ? 0 : old; }
    public int remove(long k) { Integer old = m.remove(k); return old == null ? 0 : old; }
    public void clear() { m.clear(); }
    public int size() { return m.size(); }
}
""",
    "com/seibel/distanthorizons/core/sql/dto/FullDataSourceV2DTO.java": r"""
package com.seibel.distanthorizons.core.sql.dto;
import it.unimi.dsi.fastutil.bytes.ByteArrayList;
public class FullDataSourceV2DTO {
    public long pos;
    public ByteArrayList compressedDataByteArray = new ByteArrayList();
    public ByteArrayList compressedColumnGenStepByteArray = new ByteArrayList();
    public ByteArrayList compressedWorldCompressionModeByteArray = new ByteArrayList();
    public ByteArrayList compressedMappingByteArray = new ByteArrayList();
    public int dataChecksum;
    public byte dataFormatVersion;
    public byte compressionModeValue;
    public Boolean applyToParent;
    public Boolean applyToChildren;
    public Boolean regenerate;
    public long lastModifiedUnixDateTime;
    public long createdUnixDateTime;
    public static FullDataSourceV2DTO CreateEmptyDataSourceForDecoding() {
        return new FullDataSourceV2DTO();
    }
}
""",
    "TestSeedGenCache.java": r"""
import java.util.Arrays;
import com.seibel.distanthorizons.core.enums.EDhDirection;
import com.seibel.distanthorizons.core.sql.dto.FullDataSourceV2DTO;
import it.unimi.dsi.fastutil.bytes.ByteArrayList;
import mobius.seedrenderer.dh.AdjacencyCache;
import mobius.seedrenderer.dh.CompleteSectionCache;

public final class TestSeedGenCache {
    private static FullDataSourceV2DTO dto(byte[] data, byte[] map, byte[] gen, int csum, long ts, Boolean regen) {
        FullDataSourceV2DTO d = new FullDataSourceV2DTO();
        d.compressedDataByteArray = new ByteArrayList(data);
        d.compressedMappingByteArray = new ByteArrayList(map);
        d.compressedColumnGenStepByteArray = new ByteArrayList(gen);
        d.compressedWorldCompressionModeByteArray = new ByteArrayList(new byte[]{1});
        d.dataChecksum = csum;
        d.dataFormatVersion = 3;
        d.compressionModeValue = 4;
        d.applyToParent = Boolean.FALSE;
        d.applyToChildren = Boolean.FALSE;
        d.regenerate = regen;
        d.lastModifiedUnixDateTime = ts;
        d.createdUnixDateTime = 100L;
        return d;
    }
    private static void req(boolean ok, String msg) {
        if (!ok) throw new AssertionError(msg);
    }
    public static void main(String[] args) {
        Object overworld = new Object();
        Object moon = new Object();
        long pos = 68719477517L;

        // 1. Cross-dimension isolation for AdjacencyCache
        AdjacencyCache.remember(overworld, pos, EDhDirection.NORTH, dto(new byte[]{10, 20}, new byte[]{0, 1, 2}, new byte[]{9, 9}, 11, 1000L, Boolean.TRUE));
        AdjacencyCache.remember(moon, pos, EDhDirection.NORTH, dto(new byte[]{99}, new byte[]{0, 1}, new byte[]{9, 9}, 22, 2000L, Boolean.FALSE));
        FullDataSourceV2DTO owHit = AdjacencyCache.take(overworld, pos, EDhDirection.NORTH);
        FullDataSourceV2DTO moonHit = AdjacencyCache.take(moon, pos, EDhDirection.NORTH);
        req(owHit != null && Arrays.equals(Arrays.copyOf(owHit.compressedMappingByteArray.elements(), owHit.compressedMappingByteArray.size()), new byte[]{0, 1, 2}), "overworld mapping isolated");
        req(Boolean.TRUE.equals(owHit.regenerate), "regenerate TRUE preserved");
        req(moonHit != null && Arrays.equals(Arrays.copyOf(moonHit.compressedMappingByteArray.elements(), moonHit.compressedMappingByteArray.size()), new byte[]{0, 1}), "moon mapping isolated");
        req(Boolean.FALSE.equals(moonHit.regenerate), "regenerate FALSE preserved");

        // 2. Same-dimension direction change with different mapping must clear stale directions
        AdjacencyCache.remember(overworld, pos, EDhDirection.SOUTH, dto(new byte[]{30}, new byte[]{0, 1}, new byte[]{9, 9}, 33, 3000L, null));
        req(AdjacencyCache.take(overworld, pos, EDhDirection.NORTH) == null, "stale NORTH cleared on SOUTH metadata change");
        FullDataSourceV2DTO southHit = AdjacencyCache.take(overworld, pos, EDhDirection.SOUTH);
        req(southHit != null && southHit.regenerate == null, "SOUTH present and null regenerate preserved");

        // 3. Same-dimension direction addition with identical metadata preserves previous direction
        AdjacencyCache.remember(overworld, pos, EDhDirection.EAST, dto(new byte[]{40}, new byte[]{0, 1}, new byte[]{9, 9}, 33, 3000L, null));
        req(AdjacencyCache.take(overworld, pos, EDhDirection.SOUTH) != null, "SOUTH preserved on EAST same-metadata remember");
        req(AdjacencyCache.take(overworld, pos, EDhDirection.EAST) != null, "EAST stored");

        // 4. Absent marking and invalidate/clear scoped per repo
        AdjacencyCache.remember(overworld, pos, EDhDirection.WEST, null);
        req(AdjacencyCache.isKnownAbsent(overworld, pos), "overworld absent");
        req(!AdjacencyCache.isKnownAbsent(moon, pos), "moon unaffected by overworld absent");
        req(AdjacencyCache.take(moon, pos, EDhDirection.NORTH) != null, "moon row intact");

        AdjacencyCache.invalidate(overworld, pos);
        req(AdjacencyCache.take(moon, pos, EDhDirection.NORTH) != null, "moon survives overworld invalidate");
        AdjacencyCache.clear(overworld);
        req(AdjacencyCache.take(moon, pos, EDhDirection.NORTH) != null, "moon survives overworld clear(repo)");
        req(AdjacencyCache.size() == 1, "size == 1 after overworld clear");
        AdjacencyCache.clear();
        req(AdjacencyCache.size() == 0, "size == 0 after global clear()");

        // 5. Cross-dimension isolation for CompleteSectionCache
        CompleteSectionCache.recordIfComplete(overworld, pos, new ByteArrayList(new byte[]{9, 9, 9}));
        ByteArrayList out = new ByteArrayList();
        req(CompleteSectionCache.fillIfComplete(overworld, pos, out) && out.size() == 3, "overworld complete hit");
        req(!CompleteSectionCache.fillIfComplete(moon, pos, out), "moon must not see overworld complete");
        CompleteSectionCache.invalidate(moon, pos);
        req(CompleteSectionCache.fillIfComplete(overworld, pos, out), "overworld survives moon invalidate");
        CompleteSectionCache.clear(moon);
        req(CompleteSectionCache.fillIfComplete(overworld, pos, out), "overworld survives moon clear(repo)");
        CompleteSectionCache.clear(overworld);
        req(!CompleteSectionCache.fillIfComplete(overworld, pos, out), "overworld cleared");
        CompleteSectionCache.recordIfComplete(moon, pos, new ByteArrayList(new byte[]{9, 9}));
        req(CompleteSectionCache.size() == 1, "csc size == 1");
        CompleteSectionCache.clear();
        req(CompleteSectionCache.size() == 0, "csc size == 0");

        System.out.println("BEHAVIOR_TEST_OK");
    }
}
""",
}


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_jar_hygiene(jar_path: pathlib.Path) -> tuple[bool, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad_jij = [
            zi.filename
            for zi in zf.infolist()
            if zi.filename.startswith("META-INF/jarjar/")
            and zi.filename.endswith(".jar")
            and zi.compress_type != zipfile.ZIP_STORED
        ]
    return bad is None, dups, bad_jij


def compile_patcher(work_dir: pathlib.Path, asm_dir: str | None) -> tuple[str, str, str]:
    javac, java = find_java_tools()
    asm_jars = find_asm_jars(asm_dir)
    if not asm_jars:
        raise RuntimeError("OW2 ASM 9.x jars not found (pass --asm-dir)")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "PatchW2DhSeedGenIdMap.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}{res.stderr}")
    return javac, java, cp


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".w2_dhsg_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                ni.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    else info.compress_type
                )
                ni.external_attr = info.external_attr
                ni.create_system = info.create_system
                ni.comment = info.comment
                ni.extra = info.extra
                zout.writestr(ni, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_on_jar(mode: str, jar_path: pathlib.Path, java: str, cp: str, tool_dir: pathlib.Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [c for c in TARGET_CLASSES if c not in names]
        if missing:
            print(f"ERROR: {jar_path.name} missing classes: {missing}", file=sys.stderr)
            return 2
        extracted = {c: zf.read(c) for c in TARGET_CLASSES}

    with tempfile.TemporaryDirectory(prefix="w2_dhsg_cls_") as td:
        cdir = pathlib.Path(td)
        for entry, raw in extracted.items():
            (cdir / pathlib.PurePosixPath(entry).name).write_bytes(raw)
        run_cp = str(tool_dir) + os.pathsep + cp
        res = subprocess.run(
            [java, "-cp", run_cp, "PatchW2DhSeedGenIdMap", mode, str(cdir)],
            capture_output=True,
            text=True,
        )
        if res.stdout:
            sys.stdout.write(res.stdout)
        if res.stderr:
            sys.stderr.write(res.stderr)
        if mode == "apply":
            if res.returncode != 0:
                return 2
            if "pending=0 " in res.stdout:
                return 0
            replacements = {
                entry: (cdir / pathlib.PurePosixPath(entry).name).read_bytes()
                for entry in TARGET_CLASSES
            }
            rewrite_jar_deterministic(jar_path, replacements)
            return 0
        return res.returncode


def run_behavior_test(jar_path: pathlib.Path, javac: str, java: str) -> None:
    with tempfile.TemporaryDirectory(prefix="w2_dhsg_beh_") as td:
        tdir = pathlib.Path(td)
        stubs_dir = tdir / "stubs"
        out_dir = tdir / "classes"
        out_dir.mkdir()
        src_files: list[str] = []
        for rel, code in BEHAVIOR_TEST_STUBS.items():
            dst = stubs_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(code, encoding="utf-8")
            src_files.append(str(dst))
        # Extract real patched cache classes into out_dir (keep package layout)
        with zipfile.ZipFile(jar_path, "r") as zf:
            for entry in (
                "mobius/seedrenderer/dh/AdjacencyCache$Row.class",
                "mobius/seedrenderer/dh/AdjacencyCache.class",
                "mobius/seedrenderer/dh/CompleteSectionCache.class",
            ):
                dst = out_dir / entry
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(entry))
        # Compile stubs first, then test harness against stubs + real patched classes
        test_src = str(stubs_dir / "TestSeedGenCache.java")
        stub_only = [s for s in src_files if s != test_src]
        c1 = subprocess.run([javac, "-d", str(out_dir), *stub_only], capture_output=True, text=True)
        if c1.returncode != 0:
            raise RuntimeError(f"stub javac failed:\n{c1.stdout}{c1.stderr}")
        c2 = subprocess.run(
            [javac, "-cp", str(out_dir), "-d", str(out_dir), test_src],
            capture_output=True,
            text=True,
        )
        if c2.returncode != 0:
            raise RuntimeError(f"test javac failed:\n{c2.stdout}{c2.stderr}")
        r = subprocess.run(
            [java, "-Xverify:all", "-cp", str(out_dir), "TestSeedGenCache"],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0 or "BEHAVIOR_TEST_OK" not in r.stdout:
            raise RuntimeError(f"behavior test failed (rc={r.returncode}):\n{r.stdout}{r.stderr}")


def run_self_test(jar_path: pathlib.Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="w2_dhsg_st_") as td:
        tdir = pathlib.Path(td)
        tool_dir = tdir / "tool"
        tool_dir.mkdir()
        javac, java, cp = compile_patcher(tool_dir, asm_dir)

        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        rc0 = run_on_jar("check", a, java, cp, tool_dir)
        if rc0 != 1:
            print(f"SELF_TEST FAIL: initial check expected rc=1, got rc={rc0}", file=sys.stderr)
            return 1
        assert run_on_jar("apply", a, java, cp, tool_dir) == 0
        sha_a1 = sha256_file(a)
        assert run_on_jar("check", a, java, cp, tool_dir) == 0
        assert run_on_jar("apply", a, java, cp, tool_dir) == 0
        sha_a2 = sha256_file(a)
        idem = sha_a1 == sha_a2

        assert run_on_jar("apply", b, java, cp, tool_dir) == 0
        sha_b = sha256_file(b)
        det = sha_a1 == sha_b

        neg_jar = tdir / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg = run_on_jar("check", neg_jar, java, cp, tool_dir) != 0

        ok_zip, dups, bad_jij = verify_jar_hygiene(a)
        run_behavior_test(a, javac, java)

        print(
            f"SELF_TEST IDEM={idem} DET={det} NEG={neg} "
            f"testzip={'None' if ok_zip else 'BAD'} dups={dups} bad_jij={bad_jij} "
            f"behavior=OK sha={sha_a1[:16]}"
        )
        return 0 if (idem and det and neg and ok_zip and dups == 0 and not bad_jij) else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    mx.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    mx.add_argument("--self-test", action="store_true", help="Verify idempotency, determinism, negative case, and JVM behavior")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars")
    ap.add_argument("jar", type=pathlib.Path, help="Path to DistantHorizonsSeedGen JAR")
    args = ap.parse_args(argv)

    if args.self_test:
        return run_self_test(args.jar, args.asm_dir)

    with tempfile.TemporaryDirectory(prefix="w2_dhsg_tool_") as td:
        tool_dir = pathlib.Path(td)
        _javac, java, cp = compile_patcher(tool_dir, args.asm_dir)
        mode = "check" if args.check else "apply"
        rc = run_on_jar(mode, args.jar, java, cp, tool_dir)
        if args.apply and rc == 0:
            ok_zip, dups, bad_jij = verify_jar_hygiene(args.jar)
            if not (ok_zip and dups == 0 and not bad_jij):
                print(f"ERROR: JAR hygiene failed ok_zip={ok_zip} dups={dups} bad_jij={bad_jij}", file=sys.stderr)
                return 2
        return rc


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
