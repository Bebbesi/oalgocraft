#!/usr/bin/env python3
"""Wave 9 Distant Horizons data allocation & CPU optimization patcher (MC 26.4 / Java 25).

Standalone, deterministic, idempotent OW2 ASM 9.x patcher targeting Group B classes in
`DistantHorizons-Suite-26.4.jar` (0% overlap with `patch_dh_mem_leaks_26_4.py`,
`patch_dh_stringpool_sqlite_26_4.py`, and `patch_dh_render_opt_26_4.py`; 0 @Mixin classes):

  1. NEW `com/seibel/distanthorizons/core/util/objects/dataStreams/OalgoAllocFastBais.class`:
     Unsynchronized `ByteArrayInputStream` subclass exposing direct `byte[]`/pos/count
     accessors plus 1-byte fast-path `oalgoReadVarint()` / `oalgoReadByte()`.
  2. `DhDataInputStream.class`:
     Replaces `new ByteArrayInputStream(...)` with `new OalgoAllocFastBais(...)` and caches
     `public final OalgoAllocFastBais oalgo$fastBais` (non-null for UNCOMPRESSED / Z_STD_BLOCK,
     null for LZ4 / LZMA2 / Z_STD_STREAM). Preserves `oalgo$w2Opt8In` & `oalgo$decompressFrame`.
  3. `OalgoReusableBaos.class`:
     Adds unsynchronized `write(int)`, `write(byte[], int, int)`, and direct `oalgoWriteVarint(int)`
     to eliminate monitor locking on single-threaded stream writes. Preserves `oalgoBuf`,
     `oalgoCount`, and `oalgoReset`.
  4. `DhDataOutputStream.class`:
     Caches `public final OalgoReusableBaos oalgo$fastBaos` (non-null for UNCOMPRESSED /
     Z_STD_BLOCK) and adds unsynchronized `write(int)` / `write(byte[], int, int)`.
     Preserves `oalgo$w2Opt8Out` and all `oalgo$baosPool`/`oalgo$zstdPool` anchors.
  5. `VarintUtil.class`:
     Direct `OalgoAllocFastBais` / `OalgoReusableBaos` fast paths in `readVarint` / `writeVarint`,
     preserving exact exception types/messages and fallback stream behavior for LZ4 / LZMA2.
  6. `FullDataSourceV2DTO.class`:
     - `readBlobToDataSourceDataArrayV2`: hoisted local `byte[]`/pos/end with 1-byte inline
       varint fast path + direct `long[] elements()` across all 5 passes (plus raw `long[]`
       stream fallback for LZ4 / LZMA2).
     - `writeDataSourceDataArrayToBlobV2`: direct `long[] elements()` + `OalgoReusableBaos`
       fast path across all 5 passes.
     - `writeGenerationStepsToBlob` & `writeWorldCompressionModeToBlob`: single bulk
       `out.write(list.elements(), 0, list.size())` replacing 4,096 per-byte calls.
  7. `FullDataOcclusionCuller.class`:
     Adds `oalgo$cullAllColumns(FullDataSourceV2)` with ThreadLocal precomputed `boolean[]`
     see-through LUT, skipping border columns `0`/`63` and endpoints `0`/`len-1`, raw `long[]`
     occlusion checks, and right-to-left in-place compaction (at most one `System.arraycopy`).
     Also optimizes single-column `cullHiddenDatapointsInColumn`.
  8. `FullDataSourceV2.class`:
     - Replaces `IntArrayList.sort(null)` (Integer[] boxing) + O(K^2) `contains()` + per-column
       `LongArrayList` / array allocations in `updateFromOneBelowDetailLevel` /
       `mergeInputTwoByTwoDataColumn` with primitive-only ThreadLocal scratch buffers
       (`int[]`, `boolean[]`, `long[]`), `Arrays.sort(int[], 0, n)`, precomputed `isAirById`,
       and in-place reuse of pooled `this.dataPoints[parentIdx]` with fused remap.
     - Eliminates `Long` boxing in `downsampleFromOneAboveDetailLevel` and virtual `getLong`
       overhead in `updateFromSameDetailLevel` / `remapDataColumn`.
     - Replaces the 4,096-call occlusion loop in `updateFromDataSource` with
       `FullDataOcclusionCuller.oalgo$cullAllColumns(this)`.
     - Preserves all `patch_s50_jar_21` (`oalgo$remapBufTl`, `oalgo$yListTl`, `oalgo$borrowYList`,
       `oalgo$removeUnusedIdsAndRemap`) and `patch_w5_dh_sync_and_upgrade`
       (`oalgo$mergeRegenerateLeaf`, `oalgo$isFullyGeneratedForRegenClear`) anchors.
  9. `PriorityTaskPicker.class`:
     Deduplicates backpressure retry scheduling in `startNextTask(boolean)` (skips redundant
     `ScheduledFuture` allocation/cancel when non-blocking and an unelapsed retry is already
     pending; skips redundant `getAndSet(null)` when already null). Preserves all
     `patch_opt_dh`, `patch_s50_jar_21`, and `patch_w6_dh_shutdown` anchors.

Usage:
  python port/tools/patch_dh_data_allocs_26_4.py --check --mods <mods_dir> [--asm-dir <dir>]
  python port/tools/patch_dh_data_allocs_26_4.py --apply --mods <mods_dir> [--asm-dir <dir>]
  python port/tools/patch_dh_data_allocs_26_4.py --check --jar <dh_jar> [--asm-dir <dir>]
  python port/tools/patch_dh_data_allocs_26_4.py --apply <dh_jar_or_mods_dir>... [--asm-dir <dir>]
Exit codes: 0 = clean/applied, 1 = pending (--check), 2 = error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

CANONICAL_DT = (2026, 4, 1, 0, 0, 0)
DH_JAR_NAMES = (
    "DistantHorizons-Suite-26.4.jar",
    "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar",
)

JAVA_PATCHER_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchDhDataAllocs implements Opcodes {
    static final String MARKER = "oalgo$w9AllocV1";

    static final String PKG_STREAMS = "com/seibel/distanthorizons/core/util/objects/dataStreams/";
    static final String FAST_BAIS = PKG_STREAMS + "OalgoAllocFastBais";
    static final String DH_IN = PKG_STREAMS + "DhDataInputStream";
    static final String REUSE_BAOS = PKG_STREAMS + "OalgoReusableBaos";
    static final String DH_OUT = PKG_STREAMS + "DhDataOutputStream";

    static final String VARINT = "com/seibel/distanthorizons/core/sql/dto/util/VarintUtil";
    static final String DTO = "com/seibel/distanthorizons/core/sql/dto/FullDataSourceV2DTO";
    static final String CULLER = "com/seibel/distanthorizons/core/dataObjects/transformers/FullDataOcclusionCuller";
    static final String FDS = "com/seibel/distanthorizons/core/dataObjects/fullData/sources/FullDataSourceV2";
    static final String PTP = "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker";

    // Referenced DH & fastutil types
    static final String ID_MAP = "com/seibel/distanthorizons/core/dataObjects/fullData/FullDataPointIdMap";
    static final String DP_UTIL = "com/seibel/distanthorizons/core/util/FullDataPointUtil";
    static final String SEC_POS = "com/seibel/distanthorizons/core/pos/DhSectionPos";
    static final String LIST_UTIL = "com/seibel/distanthorizons/core/util/ListUtil";
    static final String MIN_MAX_UTIL = "com/seibel/distanthorizons/core/sql/dto/util/FullDataMinMaxPosUtil";
    static final String COMP_MODE = "com/seibel/distanthorizons/api/enums/config/EDhApiDataCompressionMode";
    static final String DIR = "com/seibel/distanthorizons/core/enums/EDhDirection";
    static final String GEN_STEP = "com/seibel/distanthorizons/api/enums/worldGeneration/EDhApiWorldGenerationStep";
    static final String BLOCK_STATE = "com/seibel/distanthorizons/core/wrapperInterfaces/block/IBlockStateWrapper";
    static final String CORRUPT_EX = "com/seibel/distanthorizons/core/util/objects/DataCorruptedException";
    static final String DH_LOGGER = "com/seibel/distanthorizons/core/logging/DhLogger";
    static final String POOL = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListPool";
    static final String CHECKOUT = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListCheckout";

    static final String LONG_LIST = "it/unimi/dsi/fastutil/longs/LongArrayList";
    static final String BYTE_LIST = "it/unimi/dsi/fastutil/bytes/ByteArrayList";

    // JDK types
    static final String OBJ = "java/lang/Object";
    static final String STR = "java/lang/String";
    static final String SB = "java/lang/StringBuilder";
    static final String THROWABLE = "java/lang/Throwable";
    static final String SYSTEM = "java/lang/System";
    static final String MATH = "java/lang/Math";
    static final String ARRAYS = "java/util/Arrays";
    static final String TL = "java/lang/ThreadLocal";
    static final String IO_EX = "java/io/IOException";
    static final String EOF_EX = "java/io/EOFException";
    static final String IN_STREAM = "java/io/InputStream";
    static final String FILTER_IN = "java/io/FilterInputStream";
    static final String BAIS = "java/io/ByteArrayInputStream";
    static final String OUT_STREAM = "java/io/OutputStream";
    static final String FILTER_OUT = "java/io/FilterOutputStream";
    static final String DATA_OUT = "java/io/DataOutputStream";
    static final String BAOS = "java/io/ByteArrayOutputStream";
    static final String NPE = "java/lang/NullPointerException";
    static final String IOOBE = "java/lang/IndexOutOfBoundsException";
    static final String IAE = "java/lang/IllegalArgumentException";
    static final String OOME = "java/lang/OutOfMemoryError";
    static final String SCHED_EXEC = "java/util/concurrent/ScheduledExecutorService";
    static final String SCHED_FUT = "java/util/concurrent/ScheduledFuture";
    static final String ATOMIC_REF = "java/util/concurrent/atomic/AtomicReference";
    static final String TIME_UNIT = "java/util/concurrent/TimeUnit";
    static final String RUNNABLE = "java/lang/Runnable";

    static final String[] TARGET_ENTRIES = new String[] {
        DH_IN + ".class",
        REUSE_BAOS + ".class",
        DH_OUT + ".class",
        VARINT + ".class",
        DTO + ".class",
        CULLER + ".class",
        FDS + ".class",
        PTP + ".class"
    };

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchDhDataAllocs <check|apply> <jarPath> <outDir>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        Path jarPath = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            // 1. New helper class OalgoAllocFastBais
            String fastBaisEntry = FAST_BAIS + ".class";
            ZipEntry fbZe = zf.getEntry(fastBaisEntry);
            byte[] expectedFastBais = buildFastBaisClass();
            verifyClassBytes(fastBaisEntry, expectedFastBais);
            if (fbZe == null) {
                pending++;
                if (apply) {
                    writeOut(outDir, fastBaisEntry, expectedFastBais);
                }
            } else {
                byte[] existing = readZipBytes(zf, fbZe);
                if (!Arrays.equals(existing, expectedFastBais)) {
                    pending++;
                    if (apply) {
                        writeOut(outDir, fastBaisEntry, expectedFastBais);
                    }
                } else if (!apply) {
                    verifyClassBytes(fastBaisEntry, existing);
                }
            }

            // 2..9. Existing Group B classes
            pending += handleClass(zf, outDir, DH_IN + ".class", apply, PatchDhDataAllocs::patchDhDataInputStream);
            pending += handleClass(zf, outDir, REUSE_BAOS + ".class", apply, PatchDhDataAllocs::patchReusableBaos);
            pending += handleClass(zf, outDir, DH_OUT + ".class", apply, PatchDhDataAllocs::patchDhDataOutputStream);
            pending += handleClass(zf, outDir, VARINT + ".class", apply, PatchDhDataAllocs::patchVarintUtil);
            pending += handleClass(zf, outDir, DTO + ".class", apply, PatchDhDataAllocs::patchFullDataSourceV2DTO);
            pending += handleClass(zf, outDir, CULLER + ".class", apply, PatchDhDataAllocs::patchFullDataOcclusionCuller);
            pending += handleClass(zf, outDir, FDS + ".class", apply, PatchDhDataAllocs::patchFullDataSourceV2);
            pending += handleClass(zf, outDir, PTP + ".class", apply, PatchDhDataAllocs::patchPriorityTaskPicker);
        }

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

    static int handleClass(ZipFile zf, Path outDir, String entry, boolean apply, ClassPatch patch) throws Exception {
        ZipEntry ze = zf.getEntry(entry);
        if (ze == null) {
            throw new IllegalStateException("MISSING_CLASS " + entry);
        }
        byte[] raw = readZipBytes(zf, ze);
        ClassNode cn = new ClassNode(ASM9);
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER, "Z")) {
            if (!apply) {
                verifyClassBytes(entry, raw);
            }
            return 0;
        }
        if (!apply) {
            return 1;
        }
        patch.apply(cn);
        addMarker(cn);
        checkUniqueMembers(cn);
        checkNoDuplicateOffsetFrames(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(entry, out);
        writeOut(outDir, entry, out);
        return 1;
    }

    static byte[] readZipBytes(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream in = zf.getInputStream(ze); ByteArrayOutputStream bos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int n;
            while ((n = in.read(buf)) >= 0) bos.write(buf, 0, n);
            return bos.toByteArray();
        }
    }

    static void writeOut(Path outDir, String entry, byte[] bytes) throws IOException {
        Path p = outDir.resolve(entry);
        Files.createDirectories(p.getParent());
        Files.write(p, bytes);
    }

    // =========================================================================
    // 1. NEW CLASS: OalgoAllocFastBais extends ByteArrayInputStream
    // =========================================================================
    static byte[] buildFastBaisClass() {
        ClassNode cn = new ClassNode(ASM9);
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = FAST_BAIS;
        cn.superName = BAIS;
        addMarker(cn);

        // <init>(byte[])
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "<init>", "([B)V", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, BAIS, "<init>", "([B)V", false));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // <init>(byte[], int, int)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "<init>", "([BII)V", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKESPECIAL, BAIS, "<init>", "([BII)V", false));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // public int read() (unsynchronized)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "read", "()I", null, null);
            InsnList il = m.instructions;
            LabelNode lEof = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "pos", "I"));
            il.add(new VarInsnNode(ISTORE, 1));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "count", "I"));
            il.add(new JumpInsnNode(IF_ICMPGE, lEof));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new FieldInsnNode(PUTFIELD, BAIS, "pos", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "buf", "[B"));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(BALOAD));
            il.add(new IntInsnNode(SIPUSH, 255));
            il.add(new InsnNode(IAND));
            il.add(new InsnNode(IRETURN));
            il.add(lEof);
            il.add(frameNew(new Object[] { FAST_BAIS, INTEGER }, new Object[0]));
            il.add(new InsnNode(ICONST_M1));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // public int read(byte[] b, int off, int len) (unsynchronized)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "read", "([BII)I", null, null);
            InsnList il = m.instructions;
            LabelNode lNotNull = new LabelNode();
            LabelNode lBadBounds = new LabelNode();
            LabelNode lBoundsOk = new LabelNode();
            LabelNode lNotEof = new LabelNode();
            LabelNode lLenOk = new LabelNode();
            LabelNode lDoCopy = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lNotNull));
            il.add(new TypeInsnNode(NEW, NPE));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, NPE, "<init>", "()V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lNotNull);
            il.add(frameNew(new Object[] { FAST_BAIS, "[B", INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFLT, lBadBounds));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFLT, lBadBounds));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ISUB));
            il.add(new JumpInsnNode(IF_ICMPLE, lBoundsOk));

            il.add(lBadBounds);
            il.add(frameNew(new Object[] { FAST_BAIS, "[B", INTEGER, INTEGER }, new Object[0]));
            il.add(new TypeInsnNode(NEW, IOOBE));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, IOOBE, "<init>", "()V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lBoundsOk);
            il.add(frameNew(new Object[] { FAST_BAIS, "[B", INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "pos", "I"));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "count", "I"));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IF_ICMPLT, lNotEof));
            il.add(new InsnNode(ICONST_M1));
            il.add(new InsnNode(IRETURN));

            il.add(lNotEof);
            il.add(frameNew(new Object[] { FAST_BAIS, "[B", INTEGER, INTEGER, INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new JumpInsnNode(IF_ICMPLE, lLenOk));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(lLenOk);
            il.add(frameNew(new Object[] { FAST_BAIS, "[B", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFGT, lDoCopy));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            il.add(lDoCopy);
            il.add(frameNew(new Object[] { FAST_BAIS, "[B", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "buf", "[B"));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, SYSTEM, "arraycopy", "(Ljava/lang/Object;ILjava/lang/Object;II)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(IADD));
            il.add(new FieldInsnNode(PUTFIELD, BAIS, "pos", "I"));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // public long skip(long n) (unsynchronized)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "skip", "(J)J", null, null);
            InsnList il = m.instructions;
            LabelNode lNonNeg = new LabelNode();
            LabelNode lDoneClamp = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "pos", "I"));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "count", "I"));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(I2L));
            il.add(new VarInsnNode(LSTORE, 4));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFGE, lDoneClamp));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFGE, lNonNeg));
            il.add(new InsnNode(LCONST_0));
            il.add(new VarInsnNode(LSTORE, 4));
            il.add(new JumpInsnNode(GOTO, lDoneClamp));
            il.add(lNonNeg);
            il.add(frameNew(new Object[] { FAST_BAIS, LONG, INTEGER, LONG }, new Object[0]));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new VarInsnNode(LSTORE, 4));
            il.add(lDoneClamp);
            il.add(frameNew(new Object[] { FAST_BAIS, LONG, INTEGER, LONG }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new InsnNode(L2I));
            il.add(new InsnNode(IADD));
            il.add(new FieldInsnNode(PUTFIELD, BAIS, "pos", "I"));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new InsnNode(LRETURN));
            cn.methods.add(m);
        }

        // public int available() (unsynchronized)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "available", "()I", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "count", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "pos", "I"));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // public byte[] oalgoBuf()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgoBuf", "()[B", null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, BAIS, "buf", "[B"));
            m.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }

        // public int oalgoPos()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgoPos", "()I", null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, BAIS, "pos", "I"));
            m.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // public int oalgoCount()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgoCount", "()I", null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, BAIS, "count", "I"));
            m.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // public void oalgoSetPos(int p)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgoSetPos", "(I)V", null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new VarInsnNode(ILOAD, 1));
            m.instructions.add(new FieldInsnNode(PUTFIELD, BAIS, "pos", "I"));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // public int oalgoReadVarint() throws IOException
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgoReadVarint", "()I", null, new String[] { IO_EX });
            InsnList il = m.instructions;
            LabelNode lSlow = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNotInvalid = new LabelNode();
            LabelNode lNotEof = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "buf", "[B"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "pos", "I"));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "count", "I"));
            il.add(new VarInsnNode(ISTORE, 3));

            // 1-byte fast path for values 0..127
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IF_ICMPGE, lSlow));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(BALOAD));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFLT, lSlow));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new FieldInsnNode(PUTFIELD, BAIS, "pos", "I"));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(IRETURN));

            il.add(lSlow);
            il.add(frameNew(new Object[] { FAST_BAIS, "[B", INTEGER, INTEGER }, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 4)); // result
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 5)); // shift

            il.add(lLoop);
            il.add(frameNew(new Object[] { FAST_BAIS, "[B", INTEGER, INTEGER, INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new IntInsnNode(BIPUSH, 32));
            il.add(new JumpInsnNode(IF_ICMPLT, lNotInvalid));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, BAIS, "pos", "I"));
            il.add(new TypeInsnNode(NEW, IO_EX));
            il.add(new InsnNode(DUP));
            il.add(new LdcInsnNode("invalid varint"));
            il.add(new MethodInsnNode(INVOKESPECIAL, IO_EX, "<init>", "(Ljava/lang/String;)V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lNotInvalid);
            il.add(frameNew(new Object[] { FAST_BAIS, "[B", INTEGER, INTEGER, INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IF_ICMPLT, lNotEof));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, BAIS, "pos", "I"));
            il.add(new TypeInsnNode(NEW, EOF_EX));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, EOF_EX, "<init>", "()V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lNotEof);
            il.add(frameNew(new Object[] { FAST_BAIS, "[B", INTEGER, INTEGER, INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new IincInsnNode(2, 1));
            il.add(new InsnNode(BALOAD));
            il.add(new VarInsnNode(ISTORE, 6)); // byte v
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new IntInsnNode(BIPUSH, 127));
            il.add(new InsnNode(IAND));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(ISHL));
            il.add(new InsnNode(IOR));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new IincInsnNode(5, 7));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new IntInsnNode(SIPUSH, 128));
            il.add(new InsnNode(IAND));
            il.add(new JumpInsnNode(IFNE, lLoop));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, BAIS, "pos", "I"));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // public byte oalgoReadByte() throws IOException
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgoReadByte", "()B", null, new String[] { IO_EX });
            InsnList il = m.instructions;
            LabelNode lOk = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "pos", "I"));
            il.add(new VarInsnNode(ISTORE, 1));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "count", "I"));
            il.add(new JumpInsnNode(IF_ICMPLT, lOk));
            il.add(new TypeInsnNode(NEW, EOF_EX));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, EOF_EX, "<init>", "()V", false));
            il.add(new InsnNode(ATHROW));
            il.add(lOk);
            il.add(frameNew(new Object[] { FAST_BAIS, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new FieldInsnNode(PUTFIELD, BAIS, "pos", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAIS, "buf", "[B"));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(BALOAD));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        checkUniqueMembers(cn);
        checkNoDuplicateOffsetFrames(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // =========================================================================
    // 2. DhDataInputStream
    // =========================================================================
    static void patchDhDataInputStream(ClassNode cn) {
        // Verify prior anchor from patch_w2_opt_8
        requireField(cn, "oalgo$w2Opt8In", "Z");

        cn.fields.add(new FieldNode(
            ACC_PUBLIC | ACC_FINAL,
            "oalgo$fastBais",
            "L" + FAST_BAIS + ";",
            null,
            null
        ));

        // Replace ByteArrayInputStream allocations with OalgoAllocFastBais in both create() methods
        int replacedNews = 0;
        for (MethodNode m : cn.methods) {
            if (!"create".equals(m.name)) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && BAIS.equals(ti.desc)) {
                    ti.desc = FAST_BAIS;
                    replacedNews++;
                } else if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKESPECIAL
                        && BAIS.equals(mi.owner)
                        && "<init>".equals(mi.name)) {
                    mi.owner = FAST_BAIS;
                }
            }
        }
        if (replacedNews < 4) {
            throw new IllegalStateException("Expected >=4 ByteArrayInputStream NEW in DhDataInputStream.create, got " + replacedNews);
        }

        // Helper: private static OalgoAllocFastBais oalgo$asFastBais(InputStream)
        MethodNode helper = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$asFastBais",
            "(L" + IN_STREAM + ";)L" + FAST_BAIS + ";",
            null,
            null
        );
        {
            InsnList il = helper.instructions;
            LabelNode lNotFast = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(INSTANCEOF, FAST_BAIS));
            il.add(new JumpInsnNode(IFEQ, lNotFast));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(CHECKCAST, FAST_BAIS));
            il.add(new InsnNode(ARETURN));
            il.add(lNotFast);
            il.add(frameNew(new Object[] { IN_STREAM }, new Object[0]));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(helper);

        // Initialize oalgo$fastBais in <init>(ByteArrayInputStream, EDhApiDataCompressionMode)
        MethodNode ctor = requireMethod(cn, "<init>", "(L" + BAIS + ";L" + COMP_MODE + ";)V");
        AbstractInsnNode ret = findLastOpcode(ctor, RETURN);
        InsnList init = new InsnList();
        init.add(new VarInsnNode(ALOAD, 0));
        init.add(new VarInsnNode(ALOAD, 0));
        init.add(new FieldInsnNode(GETFIELD, FILTER_IN, "in", "L" + IN_STREAM + ";"));
        init.add(new MethodInsnNode(INVOKESTATIC, DH_IN, "oalgo$asFastBais", "(L" + IN_STREAM + ";)L" + FAST_BAIS + ";", false));
        init.add(new FieldInsnNode(PUTFIELD, DH_IN, "oalgo$fastBais", "L" + FAST_BAIS + ";"));
        ctor.instructions.insertBefore(ret, init);
    }

    // =========================================================================
    // 3. OalgoReusableBaos
    // =========================================================================
    static void patchReusableBaos(ClassNode cn) {
        // Verify prior anchors from patch_w2_opt_8
        requireMethod(cn, "oalgoBuf", "()[B");
        requireMethod(cn, "oalgoCount", "()I");
        requireMethod(cn, "oalgoReset", "()V");

        // private void oalgoEnsure(int minCap)
        {
            MethodNode m = new MethodNode(ACC_PRIVATE, "oalgoEnsure", "(I)V", null, null);
            InsnList il = m.instructions;
            LabelNode lNeg = new LabelNode();
            LabelNode lUseMin = new LabelNode();
            LabelNode lCopy = new LabelNode();
            LabelNode lRet = new LabelNode();

            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFGE, lNeg));
            il.add(new TypeInsnNode(NEW, OOME));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, OOME, "<init>", "()V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lNeg);
            il.add(frameNew(new Object[] { REUSE_BAOS, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAOS, "buf", "[B"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IF_ICMPLE, lRet));

            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFLT, lUseMin));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IF_ICMPGE, lCopy));

            il.add(lUseMin);
            il.add(frameNew(new Object[] { REUSE_BAOS, INTEGER, "[B", INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ISTORE, 4));

            il.add(lCopy);
            il.add(frameNew(new Object[] { REUSE_BAOS, INTEGER, "[B", INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, ARRAYS, "copyOf", "([BI)[B", false));
            il.add(new FieldInsnNode(PUTFIELD, BAOS, "buf", "[B"));

            il.add(lRet);
            il.add(frameNew(new Object[] { REUSE_BAOS, INTEGER, "[B", INTEGER }, new Object[0]));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // public void write(int b) (unsynchronized)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "write", "(I)V", null, null);
            InsnList il = m.instructions;
            LabelNode lFits = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAOS, "count", "I"));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAOS, "buf", "[B"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPLT, lFits));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new MethodInsnNode(INVOKESPECIAL, REUSE_BAOS, "oalgoEnsure", "(I)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAOS, "buf", "[B"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(lFits);
            il.add(frameNew(new Object[] { REUSE_BAOS, INTEGER, INTEGER, "[B" }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(I2B));
            il.add(new InsnNode(BASTORE));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new FieldInsnNode(PUTFIELD, BAOS, "count", "I"));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // public void write(byte[] b, int off, int len) (unsynchronized)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "write", "([BII)V", null, null);
            InsnList il = m.instructions;
            LabelNode lNotNull = new LabelNode();
            LabelNode lBadBounds = new LabelNode();
            LabelNode lBoundsOk = new LabelNode();
            LabelNode lNonZero = new LabelNode();
            LabelNode lNeedGrow = new LabelNode();
            LabelNode lCopy = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lNotNull));
            il.add(new TypeInsnNode(NEW, NPE));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, NPE, "<init>", "()V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lNotNull);
            il.add(frameNew(new Object[] { REUSE_BAOS, "[B", INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFLT, lBadBounds));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFLT, lBadBounds));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ISUB));
            il.add(new JumpInsnNode(IF_ICMPLE, lBoundsOk));

            il.add(lBadBounds);
            il.add(frameNew(new Object[] { REUSE_BAOS, "[B", INTEGER, INTEGER }, new Object[0]));
            il.add(new TypeInsnNode(NEW, IOOBE));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, IOOBE, "<init>", "()V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lBoundsOk);
            il.add(frameNew(new Object[] { REUSE_BAOS, "[B", INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFNE, lNonZero));
            il.add(new InsnNode(RETURN));

            il.add(lNonZero);
            il.add(frameNew(new Object[] { REUSE_BAOS, "[B", INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAOS, "count", "I"));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IFLT, lNeedGrow));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAOS, "buf", "[B"));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPLE, lCopy));

            il.add(lNeedGrow);
            il.add(frameNew(new Object[] { REUSE_BAOS, "[B", INTEGER, INTEGER, INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new MethodInsnNode(INVOKESPECIAL, REUSE_BAOS, "oalgoEnsure", "(I)V", false));

            il.add(lCopy);
            il.add(frameNew(new Object[] { REUSE_BAOS, "[B", INTEGER, INTEGER, INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAOS, "buf", "[B"));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, SYSTEM, "arraycopy", "(Ljava/lang/Object;ILjava/lang/Object;II)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new FieldInsnNode(PUTFIELD, BAOS, "count", "I"));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // public void oalgoWriteVarint(int v) -- caller guarantees v >= 0
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgoWriteVarint", "(I)V", null, null);
            InsnList il = m.instructions;
            LabelNode lFits = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lFinalByte = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAOS, "count", "I"));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAOS, "buf", "[B"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ICONST_5));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPLE, lFits));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ICONST_5));
            il.add(new InsnNode(IADD));
            il.add(new MethodInsnNode(INVOKESPECIAL, REUSE_BAOS, "oalgoEnsure", "(I)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, BAOS, "buf", "[B"));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lFits);
            il.add(lLoop);
            il.add(frameNew(new Object[] { REUSE_BAOS, INTEGER, INTEGER, "[B" }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new IntInsnNode(SIPUSH, 128));
            il.add(new JumpInsnNode(IF_ICMPLT, lFinalByte));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new IincInsnNode(2, 1));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new IntInsnNode(SIPUSH, 128));
            il.add(new InsnNode(IOR));
            il.add(new InsnNode(I2B));
            il.add(new InsnNode(BASTORE));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new IntInsnNode(BIPUSH, 7));
            il.add(new InsnNode(IUSHR));
            il.add(new VarInsnNode(ISTORE, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lFinalByte);
            il.add(frameNew(new Object[] { REUSE_BAOS, INTEGER, INTEGER, "[B" }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new IincInsnNode(2, 1));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(I2B));
            il.add(new InsnNode(BASTORE));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, BAOS, "count", "I"));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }
    }

    // =========================================================================
    // 4. DhDataOutputStream
    // =========================================================================
    static void patchDhDataOutputStream(ClassNode cn) {
        // Verify prior anchors from patch_w2_opt_8
        requireField(cn, "oalgo$w2Opt8Out", "Z");
        requireField(cn, "oalgo$baosPool", "Ljava/util/concurrent/ConcurrentLinkedQueue;");

        cn.fields.add(new FieldNode(
            ACC_PUBLIC | ACC_FINAL,
            "oalgo$fastBaos",
            "L" + REUSE_BAOS + ";",
            null,
            null
        ));

        // Helper: private static OalgoReusableBaos oalgo$asFastBaos(OutputStream)
        MethodNode helper = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$asFastBaos",
            "(L" + OUT_STREAM + ";)L" + REUSE_BAOS + ";",
            null,
            null
        );
        {
            InsnList il = helper.instructions;
            LabelNode lNotFast = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(INSTANCEOF, REUSE_BAOS));
            il.add(new JumpInsnNode(IFEQ, lNotFast));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(CHECKCAST, REUSE_BAOS));
            il.add(new InsnNode(ARETURN));
            il.add(lNotFast);
            il.add(frameNew(new Object[] { OUT_STREAM }, new Object[0]));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(helper);

        // Initialize oalgo$fastBaos in <init>
        MethodNode ctor = requireMethod(cn, "<init>", "(L" + BAOS + ";L" + COMP_MODE + ";L" + BYTE_LIST + ";)V");
        AbstractInsnNode ret = findLastOpcode(ctor, RETURN);
        InsnList init = new InsnList();
        init.add(new VarInsnNode(ALOAD, 0));
        init.add(new VarInsnNode(ALOAD, 0));
        init.add(new FieldInsnNode(GETFIELD, FILTER_OUT, "out", "L" + OUT_STREAM + ";"));
        init.add(new MethodInsnNode(INVOKESTATIC, DH_OUT, "oalgo$asFastBaos", "(L" + OUT_STREAM + ";)L" + REUSE_BAOS + ";", false));
        init.add(new FieldInsnNode(PUTFIELD, DH_OUT, "oalgo$fastBaos", "L" + REUSE_BAOS + ";"));
        ctor.instructions.insertBefore(ret, init);

        // Unsynchronized write(int) override
        if (findMethod(cn, "write", "(I)V") == null) {
            MethodNode m = new MethodNode(ACC_PUBLIC, "write", "(I)V", null, new String[] { IO_EX });
            InsnList il = m.instructions;
            LabelNode lOk = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FILTER_OUT, "out", "L" + OUT_STREAM + ";"));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OUT_STREAM, "write", "(I)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DATA_OUT, "written", "I"));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFGE, lOk));
            il.add(new LdcInsnNode(Integer.MAX_VALUE));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(lOk);
            il.add(frameNew(new Object[] { DH_OUT, INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, DATA_OUT, "written", "I"));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // Unsynchronized write(byte[], int, int) override
        if (findMethod(cn, "write", "([BII)V") == null) {
            MethodNode m = new MethodNode(ACC_PUBLIC, "write", "([BII)V", null, new String[] { IO_EX });
            InsnList il = m.instructions;
            LabelNode lOk = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FILTER_OUT, "out", "L" + OUT_STREAM + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OUT_STREAM, "write", "([BII)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DATA_OUT, "written", "I"));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFGE, lOk));
            il.add(new LdcInsnNode(Integer.MAX_VALUE));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(lOk);
            il.add(frameNew(new Object[] { DH_OUT, "[B", INTEGER, INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new FieldInsnNode(PUTFIELD, DATA_OUT, "written", "I"));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }
    }

    // =========================================================================
    // 5. VarintUtil
    // =========================================================================
    static void patchVarintUtil(ClassNode cn) {
        // writeVarint(DhDataOutputStream, int)
        {
            MethodNode m = requireMethod(cn, "writeVarint", "(L" + DH_OUT + ";I)V");
            clearMethod(m);
            InsnList il = m.instructions;
            LabelNode lPos = new LabelNode();
            LabelNode lFallback = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lLast = new LabelNode();

            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFGE, lPos));
            il.add(new TypeInsnNode(NEW, IAE));
            il.add(new InsnNode(DUP));
            il.add(new TypeInsnNode(NEW, SB));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
            il.add(new LdcInsnNode("varint given ["));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode("], varint only accepts positive values."));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKESPECIAL, IAE, "<init>", "(Ljava/lang/String;)V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lPos);
            il.add(frameNew(new Object[] { DH_OUT, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DH_OUT, "oalgo$fastBaos", "L" + REUSE_BAOS + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lFallback));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, REUSE_BAOS, "oalgoWriteVarint", "(I)V", false));
            il.add(new InsnNode(RETURN));

            il.add(lFallback);
            il.add(lLoop);
            il.add(frameNew(new Object[] { DH_OUT, INTEGER, REUSE_BAOS }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new IntInsnNode(SIPUSH, 128));
            il.add(new JumpInsnNode(IF_ICMPLT, lLast));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new IntInsnNode(SIPUSH, 128));
            il.add(new InsnNode(IOR));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_OUT, "writeByte", "(I)V", false));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new IntInsnNode(BIPUSH, 7));
            il.add(new InsnNode(IUSHR));
            il.add(new VarInsnNode(ISTORE, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lLast);
            il.add(frameNew(new Object[] { DH_OUT, INTEGER, REUSE_BAOS }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_OUT, "writeByte", "(I)V", false));
            il.add(new InsnNode(RETURN));
        }

        // readVarint(DhDataInputStream)
        {
            MethodNode m = requireMethod(cn, "readVarint", "(L" + DH_IN + ";)I");
            clearMethod(m);
            InsnList il = m.instructions;
            LabelNode lFallback = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lOk = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DH_IN, "oalgo$fastBais", "L" + FAST_BAIS + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lFallback));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoReadVarint", "()I", false));
            il.add(new InsnNode(IRETURN));

            il.add(lFallback);
            il.add(frameNew(new Object[] { DH_IN, FAST_BAIS }, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2)); // result
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3)); // shift

            il.add(lLoop);
            il.add(frameNew(new Object[] { DH_IN, FAST_BAIS, INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new IntInsnNode(BIPUSH, 32));
            il.add(new JumpInsnNode(IF_ICMPLT, lOk));
            il.add(new TypeInsnNode(NEW, IO_EX));
            il.add(new InsnNode(DUP));
            il.add(new LdcInsnNode("invalid varint"));
            il.add(new MethodInsnNode(INVOKESPECIAL, IO_EX, "<init>", "(Ljava/lang/String;)V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lOk);
            il.add(frameNew(new Object[] { DH_IN, FAST_BAIS, INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_IN, "readByte", "()B", false));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IntInsnNode(BIPUSH, 127));
            il.add(new InsnNode(IAND));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ISHL));
            il.add(new InsnNode(IOR));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new IincInsnNode(3, 7));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IntInsnNode(SIPUSH, 128));
            il.add(new InsnNode(IAND));
            il.add(new JumpInsnNode(IFNE, lLoop));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(IRETURN));
        }
    }

    // =========================================================================
    // 6. FullDataSourceV2DTO
    // =========================================================================
    static void patchFullDataSourceV2DTO(ClassNode cn) {
        // 6a. Bulk writes for GenerationSteps and WorldCompressionMode
        rewriteBulkByteListWrite(requireMethod(cn, "writeGenerationStepsToBlob", "(L" + BYTE_LIST + ";L" + BYTE_LIST + ";L" + COMP_MODE + ";)V"));
        rewriteBulkByteListWrite(requireMethod(cn, "writeWorldCompressionModeToBlob", "(L" + BYTE_LIST + ";L" + BYTE_LIST + ";L" + COMP_MODE + ";)V"));

        // 6b. Add fast & stream helpers for V2 write & read
        cn.methods.add(buildDtoWriteV2Fast());
        cn.methods.add(buildDtoWriteV2Stream());
        cn.methods.add(buildDtoReadV2Fast());
        cn.methods.add(buildDtoReadV2Stream());

        // 6c. Rewrite writeDataSourceDataArrayToBlobV2 to dispatch to fast/stream helpers
        {
            MethodNode m = requireMethod(
                cn,
                "writeDataSourceDataArrayToBlobV2",
                "([L" + LONG_LIST + ";L" + BYTE_LIST + ";L" + DIR + ";L" + COMP_MODE + ";)V"
            );
            clearMethod(m);
            InsnList il = m.instructions;
            LabelNode lNoDir = new LabelNode();
            LabelNode lHaveBounds = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lStreamPath = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lCloseStart = new LabelNode();
            LabelNode lCloseEnd = new LabelNode();
            LabelNode lCloseCatch = new LabelNode();
            LabelNode lRethrow = new LabelNode();
            LabelNode lDone = new LabelNode();

            emitMinMaxBounds(il, 2, 4, 5, 6, 7, 8, lNoDir, lHaveBounds,
                new Object[] { "[L" + LONG_LIST + ";", BYTE_LIST, DIR, COMP_MODE });

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, DH_OUT, "create", "(L" + COMP_MODE + ";L" + BYTE_LIST + ";)L" + DH_OUT + ";", false));
            il.add(new VarInsnNode(ASTORE, 8));

            Object[] localsWithOut = new Object[] {
                "[L" + LONG_LIST + ";", BYTE_LIST, DIR, COMP_MODE,
                INTEGER, INTEGER, INTEGER, INTEGER, DH_OUT
            };

            il.add(lTryStart);
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new FieldInsnNode(GETFIELD, DH_OUT, "oalgo$fastBaos", "L" + REUSE_BAOS + ";"));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IFNULL, lStreamPath));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new MethodInsnNode(INVOKESTATIC, DTO, "oalgo$writeDataV2Fast",
                "(L" + REUSE_BAOS + ";L" + DH_OUT + ";[L" + LONG_LIST + ";IIII)V", false));
            il.add(new JumpInsnNode(GOTO, lTryEnd));

            il.add(lStreamPath);
            il.add(frameNew(new Object[] {
                "[L" + LONG_LIST + ";", BYTE_LIST, DIR, COMP_MODE,
                INTEGER, INTEGER, INTEGER, INTEGER, DH_OUT, REUSE_BAOS
            }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new MethodInsnNode(INVOKESTATIC, DTO, "oalgo$writeDataV2Stream",
                "(L" + DH_OUT + ";[L" + LONG_LIST + ";IIII)V", false));

            il.add(lTryEnd);
            il.add(frameNew(localsWithOut, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_OUT, "close", "()V", false));
            il.add(new JumpInsnNode(GOTO, lDone));

            il.add(lCatch);
            il.add(frameNew(localsWithOut, new Object[] { THROWABLE }));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lRethrow));
            il.add(lCloseStart);
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_OUT, "close", "()V", false));
            il.add(lCloseEnd);
            il.add(new JumpInsnNode(GOTO, lRethrow));

            il.add(lCloseCatch);
            il.add(frameNew(new Object[] {
                "[L" + LONG_LIST + ";", BYTE_LIST, DIR, COMP_MODE,
                INTEGER, INTEGER, INTEGER, INTEGER, DH_OUT, THROWABLE
            }, new Object[] { THROWABLE }));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THROWABLE, "addSuppressed", "(L" + THROWABLE + ";)V", false));

            il.add(lRethrow);
            il.add(frameNew(new Object[] {
                "[L" + LONG_LIST + ";", BYTE_LIST, DIR, COMP_MODE,
                INTEGER, INTEGER, INTEGER, INTEGER, DH_OUT, THROWABLE
            }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new InsnNode(ATHROW));

            il.add(lDone);
            il.add(frameNew(localsWithOut, new Object[0]));
            il.add(new InsnNode(RETURN));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, THROWABLE));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lCloseStart, lCloseEnd, lCloseCatch, THROWABLE));
        }

        // 6d. Rewrite readBlobToDataSourceDataArrayV2 to dispatch to fast/stream helpers
        {
            MethodNode m = requireMethod(
                cn,
                "readBlobToDataSourceDataArrayV2",
                "(L" + BYTE_LIST + ";[L" + LONG_LIST + ";L" + DIR + ";L" + COMP_MODE + ";)V"
            );
            clearMethod(m);
            InsnList il = m.instructions;
            LabelNode lNoDir = new LabelNode();
            LabelNode lHaveBounds = new LabelNode();
            LabelNode lEofTryStart = new LabelNode();
            LabelNode lChkTryStart = new LabelNode();
            LabelNode lInTryStart = new LabelNode();
            LabelNode lStreamPath = new LabelNode();
            LabelNode lInTryEnd = new LabelNode();
            LabelNode lInCatch = new LabelNode();
            LabelNode lInCloseStart = new LabelNode();
            LabelNode lInCloseEnd = new LabelNode();
            LabelNode lInCloseCatch = new LabelNode();
            LabelNode lInRethrow = new LabelNode();
            LabelNode lChkTryEnd = new LabelNode();
            LabelNode lChkCatch = new LabelNode();
            LabelNode lChkCloseStart = new LabelNode();
            LabelNode lChkCloseEnd = new LabelNode();
            LabelNode lChkCloseCatch = new LabelNode();
            LabelNode lChkRethrow = new LabelNode();
            LabelNode lEofTryEnd = new LabelNode();
            LabelNode lEofCatch = new LabelNode();
            LabelNode lRet = new LabelNode();

            Object[] base4 = new Object[] { BYTE_LIST, "[L" + LONG_LIST + ";", DIR, COMP_MODE };
            emitMinMaxBounds(il, 2, 4, 5, 6, 7, 8, lNoDir, lHaveBounds, base4);

            Object[] localsBounds = new Object[] {
                BYTE_LIST, "[L" + LONG_LIST + ";", DIR, COMP_MODE,
                INTEGER, INTEGER, INTEGER, INTEGER
            };
            Object[] localsChk = new Object[] {
                BYTE_LIST, "[L" + LONG_LIST + ";", DIR, COMP_MODE,
                INTEGER, INTEGER, INTEGER, INTEGER, CHECKOUT
            };
            Object[] localsIn = new Object[] {
                BYTE_LIST, "[L" + LONG_LIST + ";", DIR, COMP_MODE,
                INTEGER, INTEGER, INTEGER, INTEGER, CHECKOUT, DH_IN
            };

            il.add(lEofTryStart);
            il.add(new FieldInsnNode(GETSTATIC, DTO, "ARRAY_LIST_POOL", "L" + POOL + ";"));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, POOL, "checkoutByteArrays", "(I)L" + CHECKOUT + ";", false));
            il.add(new VarInsnNode(ASTORE, 8));

            il.add(lChkTryStart);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKESTATIC, DH_IN, "create",
                "(L" + BYTE_LIST + ";L" + COMP_MODE + ";L" + CHECKOUT + ";)L" + DH_IN + ";", false));
            il.add(new VarInsnNode(ASTORE, 9));

            il.add(lInTryStart);
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new FieldInsnNode(GETFIELD, DH_IN, "oalgo$fastBais", "L" + FAST_BAIS + ";"));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNULL, lStreamPath));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new MethodInsnNode(INVOKESTATIC, DTO, "oalgo$readDataV2Fast",
                "(L" + FAST_BAIS + ";[L" + LONG_LIST + ";IIII)V", false));
            il.add(new JumpInsnNode(GOTO, lInTryEnd));

            il.add(lStreamPath);
            il.add(frameNew(new Object[] {
                BYTE_LIST, "[L" + LONG_LIST + ";", DIR, COMP_MODE,
                INTEGER, INTEGER, INTEGER, INTEGER, CHECKOUT, DH_IN, FAST_BAIS
            }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new MethodInsnNode(INVOKESTATIC, DTO, "oalgo$readDataV2Stream",
                "(L" + DH_IN + ";[L" + LONG_LIST + ";IIII)V", false));

            il.add(lInTryEnd);
            il.add(frameNew(localsIn, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IFNULL, lChkTryEnd));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_IN, "close", "()V", false));
            il.add(new JumpInsnNode(GOTO, lChkTryEnd));

            il.add(lInCatch);
            il.add(frameNew(localsIn, new Object[] { THROWABLE }));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IFNULL, lInRethrow));
            il.add(lInCloseStart);
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_IN, "close", "()V", false));
            il.add(lInCloseEnd);
            il.add(new JumpInsnNode(GOTO, lInRethrow));

            il.add(lInCloseCatch);
            il.add(frameNew(new Object[] {
                BYTE_LIST, "[L" + LONG_LIST + ";", DIR, COMP_MODE,
                INTEGER, INTEGER, INTEGER, INTEGER, CHECKOUT, DH_IN, THROWABLE
            }, new Object[] { THROWABLE }));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THROWABLE, "addSuppressed", "(L" + THROWABLE + ";)V", false));

            il.add(lInRethrow);
            il.add(frameNew(new Object[] {
                BYTE_LIST, "[L" + LONG_LIST + ";", DIR, COMP_MODE,
                INTEGER, INTEGER, INTEGER, INTEGER, CHECKOUT, DH_IN, THROWABLE
            }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new InsnNode(ATHROW));

            il.add(lChkTryEnd);
            il.add(frameNew(localsChk, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lEofTryEnd));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHECKOUT, "close", "()V", false));
            il.add(new JumpInsnNode(GOTO, lEofTryEnd));

            il.add(lChkCatch);
            il.add(frameNew(localsChk, new Object[] { THROWABLE }));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lChkRethrow));
            il.add(lChkCloseStart);
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHECKOUT, "close", "()V", false));
            il.add(lChkCloseEnd);
            il.add(new JumpInsnNode(GOTO, lChkRethrow));

            il.add(lChkCloseCatch);
            il.add(frameNew(new Object[] {
                BYTE_LIST, "[L" + LONG_LIST + ";", DIR, COMP_MODE,
                INTEGER, INTEGER, INTEGER, INTEGER, CHECKOUT, THROWABLE
            }, new Object[] { THROWABLE }));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THROWABLE, "addSuppressed", "(L" + THROWABLE + ";)V", false));

            il.add(lChkRethrow);
            il.add(frameNew(new Object[] {
                BYTE_LIST, "[L" + LONG_LIST + ";", DIR, COMP_MODE,
                INTEGER, INTEGER, INTEGER, INTEGER, CHECKOUT, THROWABLE
            }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new InsnNode(ATHROW));

            il.add(lEofTryEnd);
            il.add(frameNew(localsBounds, new Object[0]));
            il.add(new JumpInsnNode(GOTO, lRet));

            il.add(lEofCatch);
            il.add(frameNew(localsBounds, new Object[] { EOF_EX }));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new TypeInsnNode(NEW, CORRUPT_EX));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKESPECIAL, CORRUPT_EX, "<init>", "(Ljava/lang/Exception;)V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lRet);
            il.add(frameNew(localsBounds, new Object[0]));
            il.add(new InsnNode(RETURN));

            m.tryCatchBlocks.add(new TryCatchBlockNode(lInTryStart, lInTryEnd, lInCatch, THROWABLE));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lInCloseStart, lInCloseEnd, lInCloseCatch, THROWABLE));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lChkTryStart, lChkTryEnd, lChkCatch, THROWABLE));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lChkCloseStart, lChkCloseEnd, lChkCloseCatch, THROWABLE));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lEofTryStart, lEofTryEnd, lEofCatch, EOF_EX));
        }
    }

    static void rewriteBulkByteListWrite(MethodNode m) {
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCloseStart = new LabelNode();
        LabelNode lCloseEnd = new LabelNode();
        LabelNode lCloseCatch = new LabelNode();
        LabelNode lRethrow = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, DH_OUT, "create", "(L" + COMP_MODE + ";L" + BYTE_LIST + ";)L" + DH_OUT + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));

        il.add(lTryStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_LIST, "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IFLE, lTryEnd));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_LIST, "elements", "()[B", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_OUT, "write", "([BII)V", false));

        il.add(lTryEnd);
        il.add(frameNew(new Object[] { BYTE_LIST, BYTE_LIST, COMP_MODE, DH_OUT }, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lDone));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_OUT, "close", "()V", false));
        il.add(new JumpInsnNode(GOTO, lDone));

        il.add(lCatch);
        il.add(frameNew(new Object[] { BYTE_LIST, BYTE_LIST, COMP_MODE, DH_OUT }, new Object[] { THROWABLE }));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lRethrow));
        il.add(lCloseStart);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_OUT, "close", "()V", false));
        il.add(lCloseEnd);
        il.add(new JumpInsnNode(GOTO, lRethrow));

        il.add(lCloseCatch);
        il.add(frameNew(new Object[] { BYTE_LIST, BYTE_LIST, COMP_MODE, DH_OUT, THROWABLE }, new Object[] { THROWABLE }));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, THROWABLE, "addSuppressed", "(L" + THROWABLE + ";)V", false));

        il.add(lRethrow);
        il.add(frameNew(new Object[] { BYTE_LIST, BYTE_LIST, COMP_MODE, DH_OUT, THROWABLE }, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ATHROW));

        il.add(lDone);
        il.add(frameNew(new Object[] { BYTE_LIST, BYTE_LIST, COMP_MODE, DH_OUT }, new Object[0]));
        il.add(new InsnNode(RETURN));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, THROWABLE));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lCloseStart, lCloseEnd, lCloseCatch, THROWABLE));
    }

    static void emitMinMaxBounds(
            InsnList il, int dirVar, int minXVar, int maxXVar, int minZVar, int maxZVar, int encLongVar,
            LabelNode lNoDir, LabelNode lHaveBounds, Object[] prefixLocals) {
        il.add(new VarInsnNode(ALOAD, dirVar));
        il.add(new JumpInsnNode(IFNULL, lNoDir));
        il.add(new VarInsnNode(ALOAD, dirVar));
        il.add(new MethodInsnNode(INVOKESTATIC, MIN_MAX_UTIL, "getEncodedMinMaxPos", "(L" + DIR + ";)J", false));
        il.add(new VarInsnNode(LSTORE, encLongVar));
        il.add(new VarInsnNode(LLOAD, encLongVar));
        il.add(new MethodInsnNode(INVOKESTATIC, MIN_MAX_UTIL, "getAdjMinX", "(J)I", false));
        il.add(new VarInsnNode(ISTORE, minXVar));
        il.add(new VarInsnNode(LLOAD, encLongVar));
        il.add(new MethodInsnNode(INVOKESTATIC, MIN_MAX_UTIL, "getAdjMaxX", "(J)I", false));
        il.add(new VarInsnNode(ISTORE, maxXVar));
        il.add(new VarInsnNode(LLOAD, encLongVar));
        il.add(new MethodInsnNode(INVOKESTATIC, MIN_MAX_UTIL, "getAdjMinZ", "(J)I", false));
        il.add(new VarInsnNode(ISTORE, minZVar));
        il.add(new VarInsnNode(LLOAD, encLongVar));
        il.add(new MethodInsnNode(INVOKESTATIC, MIN_MAX_UTIL, "getAdjMaxZ", "(J)I", false));
        il.add(new VarInsnNode(ISTORE, maxZVar));
        il.add(new JumpInsnNode(GOTO, lHaveBounds));

        il.add(lNoDir);
        il.add(frameNew(prefixLocals, new Object[0]));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, minXVar));
        il.add(new IntInsnNode(BIPUSH, 63));
        il.add(new VarInsnNode(ISTORE, maxXVar));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, minZVar));
        il.add(new IntInsnNode(BIPUSH, 63));
        il.add(new VarInsnNode(ISTORE, maxZVar));

        il.add(lHaveBounds);
        Object[] withBounds = new Object[prefixLocals.length + 4];
        System.arraycopy(prefixLocals, 0, withBounds, 0, prefixLocals.length);
        withBounds[prefixLocals.length] = INTEGER;
        withBounds[prefixLocals.length + 1] = INTEGER;
        withBounds[prefixLocals.length + 2] = INTEGER;
        withBounds[prefixLocals.length + 3] = INTEGER;
        il.add(frameNew(withBounds, new Object[0]));
    }

    // Helper: emit varint write either to OalgoReusableBaos (if fast==true) or VarintUtil.writeVarint(out, val)
    static void emitDtoWriteVarintVal(
            InsnList il, boolean fast, int fbVar, int outVar, int valVar, Object[] frameLocals, LabelNode externalAfter) {
        if (fast) {
            LabelNode lNeg = new LabelNode();
            LabelNode lAfter = (externalAfter != null) ? externalAfter : new LabelNode();
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new JumpInsnNode(IFLT, lNeg));
            il.add(new VarInsnNode(ALOAD, fbVar));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, REUSE_BAOS, "oalgoWriteVarint", "(I)V", false));
            il.add(new JumpInsnNode(GOTO, lAfter));
            il.add(lNeg);
            il.add(frameNew(frameLocals, new Object[0]));
            il.add(new VarInsnNode(ALOAD, outVar));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new MethodInsnNode(INVOKESTATIC, VARINT, "writeVarint", "(L" + DH_OUT + ";I)V", false));
            if (externalAfter == null) {
                il.add(lAfter);
                il.add(frameNew(frameLocals, new Object[0]));
            }
        } else {
            il.add(new VarInsnNode(ALOAD, outVar));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new MethodInsnNode(INVOKESTATIC, VARINT, "writeVarint", "(L" + DH_OUT + ";I)V", false));
        }
    }

    static MethodNode buildDtoWriteV2Fast() {
        return buildDtoWriteV2HelperClean(true);
    }

    static MethodNode buildDtoWriteV2Stream() {
        return buildDtoWriteV2HelperClean(false);
    }

    static MethodNode buildDtoWriteV2HelperClean(boolean fast) {
        String name = fast ? "oalgo$writeDataV2Fast" : "oalgo$writeDataV2Stream";
        String desc = fast
            ? "(L" + REUSE_BAOS + ";L" + DH_OUT + ";[L" + LONG_LIST + ";IIII)V"
            : "(L" + DH_OUT + ";[L" + LONG_LIST + ";IIII)V";
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, name, desc, null, new String[] { IO_EX });
        InsnList il = m.instructions;

        int off = fast ? 1 : 0;
        int fbVar = 0;
        int outVar = off;
        int dpVar = off + 1;
        int minX = off + 2;
        int maxX = off + 3;
        int minZ = off + 4;
        int maxZ = off + 5;
        // All single-slot locals contiguous from off+6 .. off+15
        int prevMinY = off + 6;
        int xVar = off + 7;
        int zVar = off + 8;
        int colVar = off + 9;
        int lenVar = off + 10;
        int arrVar = off + 11;
        int iVar = off + 12;
        int valVar = off + 13;
        int hVar = off + 14;
        int byVar = off + 15;
        // Long local at the very end: off+16 (occupies slots off+16, off+17 -> 1 entry in frame array!)
        int dpLongVar = off + 16;

        Object[] base = fast
            ? new Object[] { REUSE_BAOS, DH_OUT, "[L" + LONG_LIST + ";", INTEGER, INTEGER, INTEGER, INTEGER }
            : new Object[] { DH_OUT, "[L" + LONG_LIST + ";", INTEGER, INTEGER, INTEGER, INTEGER };

        // ---- PASS 1: column lengths ----
        {
            LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
            LabelNode lZ = new LabelNode(), lZEnd = new LabelNode();
            LabelNode lNull = new LabelNode(), lWrite = new LabelNode();

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, prevMinY));
            il.add(new VarInsnNode(ILOAD, minX));
            il.add(new VarInsnNode(ISTORE, xVar));

            il.add(lX);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new VarInsnNode(ILOAD, maxX));
            il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

            il.add(new VarInsnNode(ILOAD, minZ));
            il.add(new VarInsnNode(ISTORE, zVar));
            il.add(lZ);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new VarInsnNode(ILOAD, maxZ));
            il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

            il.add(new VarInsnNode(ALOAD, dpVar));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, colVar));

            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new JumpInsnNode(IFNULL, lNull));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, lenVar));
            il.add(new JumpInsnNode(GOTO, lWrite));

            il.add(lNull);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST), new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, lenVar));

            il.add(lWrite);
            Object[] f1 = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER);
            il.add(frameNew(f1, new Object[0]));
            emitDtoWriteVarintVal(il, fast, fbVar, outVar, lenVar, f1, null);

            il.add(new IincInsnNode(zVar, 1));
            il.add(new JumpInsnNode(GOTO, lZ));

            il.add(lZEnd);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(xVar, 1));
            il.add(new JumpInsnNode(GOTO, lX));

            il.add(lXEnd);
            il.add(frameNew(concat(base, INTEGER), new Object[0]));
        }

        // ---- PASS 2: id + flags ----
        {
            LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
            LabelNode lZ = new LabelNode(), lZEnd = new LabelNode(), lZNext = new LabelNode();
            LabelNode lI = new LabelNode();
            LabelNode lNoLight = new LabelNode(), lCheckMinY = new LabelNode();
            LabelNode lNoCustom = new LabelNode(), lEmit = new LabelNode();

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, prevMinY));
            il.add(new VarInsnNode(ILOAD, minX));
            il.add(new VarInsnNode(ISTORE, xVar));

            il.add(lX);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new VarInsnNode(ILOAD, maxX));
            il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

            il.add(new VarInsnNode(ILOAD, minZ));
            il.add(new VarInsnNode(ISTORE, zVar));
            il.add(lZ);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new VarInsnNode(ILOAD, maxZ));
            il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

            il.add(new VarInsnNode(ALOAD, dpVar));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, colVar));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new JumpInsnNode(IFNULL, lZNext));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, lenVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IFLE, lZNext));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, arrVar));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, iVar));

            Object[] fI = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER, "[J", INTEGER);
            Object[] fFull = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER, "[J", INTEGER, INTEGER, INTEGER, INTEGER, LONG);

            il.add(lI);
            il.add(frameNew(fI, new Object[0]));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IF_ICMPGE, lZNext));

            il.add(new VarInsnNode(ALOAD, arrVar));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new InsnNode(LALOAD));
            il.add(new VarInsnNode(LSTORE, dpLongVar));

            // val = (id << 2)
            il.add(new VarInsnNode(LLOAD, dpLongVar));
            il.add(new LdcInsnNode(0x7FFFFFFFL));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ISTORE, valVar));

            // h = (int)((dp >> 32) & 0xFFFL)
            il.add(new VarInsnNode(LLOAD, dpLongVar));
            il.add(new IntInsnNode(BIPUSH, 32));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(4095L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, hVar));

            // by = (int)((dp >> 44) & 0xFFFL)
            il.add(new VarInsnNode(LLOAD, dpLongVar));
            il.add(new IntInsnNode(BIPUSH, 44));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(4095L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, byVar));

            // if ((dp >>> 56) != 0L) val |= 2
            il.add(new VarInsnNode(LLOAD, dpLongVar));
            il.add(new IntInsnNode(BIPUSH, 56));
            il.add(new InsnNode(LUSHR));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFEQ, lCheckMinY));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(IOR));
            il.add(new VarInsnNode(ISTORE, valVar));

            il.add(lCheckMinY);
            il.add(frameNew(fFull, new Object[0]));
            // if (by != prevMinY - h) val |= 1
            il.add(new VarInsnNode(ILOAD, byVar));
            il.add(new VarInsnNode(ILOAD, prevMinY));
            il.add(new VarInsnNode(ILOAD, hVar));
            il.add(new InsnNode(ISUB));
            il.add(new JumpInsnNode(IF_ICMPEQ, lEmit));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IOR));
            il.add(new VarInsnNode(ISTORE, valVar));

            il.add(lEmit);
            il.add(frameNew(fFull, new Object[0]));
            il.add(new VarInsnNode(ILOAD, byVar));
            il.add(new VarInsnNode(ISTORE, prevMinY));
            emitDtoWriteVarintVal(il, fast, fbVar, outVar, valVar, fFull, null);

            il.add(new IincInsnNode(iVar, 1));
            il.add(new JumpInsnNode(GOTO, lI));

            il.add(lZNext);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(zVar, 1));
            il.add(new JumpInsnNode(GOTO, lZ));

            il.add(lZEnd);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(xVar, 1));
            il.add(new JumpInsnNode(GOTO, lX));

            il.add(lXEnd);
            il.add(frameNew(concat(base, INTEGER), new Object[0]));
        }

        // ---- PASS 3: heights ----
        {
            LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
            LabelNode lZ = new LabelNode(), lZEnd = new LabelNode(), lZNext = new LabelNode();
            LabelNode lI = new LabelNode();

            il.add(new VarInsnNode(ILOAD, minX));
            il.add(new VarInsnNode(ISTORE, xVar));

            il.add(lX);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new VarInsnNode(ILOAD, maxX));
            il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

            il.add(new VarInsnNode(ILOAD, minZ));
            il.add(new VarInsnNode(ISTORE, zVar));
            il.add(lZ);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new VarInsnNode(ILOAD, maxZ));
            il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

            il.add(new VarInsnNode(ALOAD, dpVar));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, colVar));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new JumpInsnNode(IFNULL, lZNext));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, lenVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IFLE, lZNext));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, arrVar));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, iVar));

            Object[] fI = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER, "[J", INTEGER);
            Object[] fV = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER, "[J", INTEGER, INTEGER);

            il.add(lI);
            il.add(frameNew(fI, new Object[0]));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IF_ICMPGE, lZNext));

            il.add(new VarInsnNode(ALOAD, arrVar));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new InsnNode(LALOAD));
            il.add(new IntInsnNode(BIPUSH, 32));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(4095L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, valVar));
            if (fast) {
                il.add(new VarInsnNode(ALOAD, fbVar));
                il.add(new VarInsnNode(ILOAD, valVar));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, REUSE_BAOS, "oalgoWriteVarint", "(I)V", false));
            } else {
                il.add(new VarInsnNode(ALOAD, outVar));
                il.add(new VarInsnNode(ILOAD, valVar));
                il.add(new MethodInsnNode(INVOKESTATIC, VARINT, "writeVarint", "(L" + DH_OUT + ";I)V", false));
            }

            il.add(new IincInsnNode(iVar, 1));
            il.add(new JumpInsnNode(GOTO, lI));

            il.add(lZNext);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(zVar, 1));
            il.add(new JumpInsnNode(GOTO, lZ));

            il.add(lZEnd);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(xVar, 1));
            il.add(new JumpInsnNode(GOTO, lX));

            il.add(lXEnd);
            il.add(frameNew(concat(base, INTEGER), new Object[0]));
        }

        // ---- PASS 4: minY deltas ----
        {
            LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
            LabelNode lZ = new LabelNode(), lZEnd = new LabelNode(), lZNext = new LabelNode();
            LabelNode lI = new LabelNode(), lSame = new LabelNode();

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, prevMinY));
            il.add(new VarInsnNode(ILOAD, minX));
            il.add(new VarInsnNode(ISTORE, xVar));

            il.add(lX);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new VarInsnNode(ILOAD, maxX));
            il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

            il.add(new VarInsnNode(ILOAD, minZ));
            il.add(new VarInsnNode(ISTORE, zVar));
            il.add(lZ);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new VarInsnNode(ILOAD, maxZ));
            il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

            il.add(new VarInsnNode(ALOAD, dpVar));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, colVar));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new JumpInsnNode(IFNULL, lZNext));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, lenVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IFLE, lZNext));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, arrVar));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, iVar));

            Object[] fI = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER, "[J", INTEGER);
            Object[] fFull = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER, "[J", INTEGER, INTEGER, INTEGER, INTEGER, LONG);

            il.add(lI);
            il.add(frameNew(fI, new Object[0]));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IF_ICMPGE, lZNext));

            il.add(new VarInsnNode(ALOAD, arrVar));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new InsnNode(LALOAD));
            il.add(new VarInsnNode(LSTORE, dpLongVar));

            il.add(new VarInsnNode(LLOAD, dpLongVar));
            il.add(new IntInsnNode(BIPUSH, 32));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(4095L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, hVar));

            il.add(new VarInsnNode(LLOAD, dpLongVar));
            il.add(new IntInsnNode(BIPUSH, 44));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(4095L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, byVar));

            il.add(new VarInsnNode(ILOAD, byVar));
            il.add(new VarInsnNode(ILOAD, prevMinY));
            il.add(new VarInsnNode(ILOAD, hVar));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(ISUB)); // diff = by - (prevMinY - h)
            il.add(new VarInsnNode(ISTORE, valVar));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new JumpInsnNode(IFEQ, lSame));

            // zigzagEncode(diff) = (diff << 1) ^ (diff >> 31)
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new IntInsnNode(BIPUSH, 31));
            il.add(new InsnNode(ISHR));
            il.add(new InsnNode(IXOR));
            il.add(new VarInsnNode(ISTORE, valVar));
            emitDtoWriteVarintVal(il, fast, fbVar, outVar, valVar, fFull, lSame);

            il.add(lSame);
            il.add(frameNew(fFull, new Object[0]));
            il.add(new VarInsnNode(ILOAD, byVar));
            il.add(new VarInsnNode(ISTORE, prevMinY));
            il.add(new IincInsnNode(iVar, 1));
            il.add(new JumpInsnNode(GOTO, lI));

            il.add(lZNext);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(zVar, 1));
            il.add(new JumpInsnNode(GOTO, lZ));

            il.add(lZEnd);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(xVar, 1));
            il.add(new JumpInsnNode(GOTO, lX));

            il.add(lXEnd);
            il.add(frameNew(concat(base, INTEGER), new Object[0]));
        }

        // ---- PASS 5: light bytes ----
        {
            LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
            LabelNode lZ = new LabelNode(), lZEnd = new LabelNode(), lZNext = new LabelNode();
            LabelNode lI = new LabelNode(), lZero = new LabelNode();

            il.add(new VarInsnNode(ILOAD, minX));
            il.add(new VarInsnNode(ISTORE, xVar));

            il.add(lX);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new VarInsnNode(ILOAD, maxX));
            il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

            il.add(new VarInsnNode(ILOAD, minZ));
            il.add(new VarInsnNode(ISTORE, zVar));
            il.add(lZ);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new VarInsnNode(ILOAD, maxZ));
            il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

            il.add(new VarInsnNode(ALOAD, dpVar));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, colVar));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new JumpInsnNode(IFNULL, lZNext));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, lenVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IFLE, lZNext));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, arrVar));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, iVar));

            Object[] fI = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER, "[J", INTEGER);

            il.add(lI);
            il.add(frameNew(fI, new Object[0]));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IF_ICMPGE, lZNext));

            il.add(new VarInsnNode(ALOAD, arrVar));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new InsnNode(LALOAD));
            il.add(new IntInsnNode(BIPUSH, 56));
            il.add(new InsnNode(LUSHR));
            il.add(new InsnNode(L2I));
            il.add(new InsnNode(I2B));
            il.add(new VarInsnNode(ISTORE, valVar));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new JumpInsnNode(IFEQ, lZero));
            if (fast) {
                il.add(new VarInsnNode(ALOAD, fbVar));
                il.add(new VarInsnNode(ILOAD, valVar));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, REUSE_BAOS, "write", "(I)V", false));
            } else {
                il.add(new VarInsnNode(ALOAD, outVar));
                il.add(new VarInsnNode(ILOAD, valVar));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_OUT, "writeByte", "(I)V", false));
            }

            il.add(lZero);
            il.add(frameNew(fI, new Object[0]));
            il.add(new IincInsnNode(iVar, 1));
            il.add(new JumpInsnNode(GOTO, lI));

            il.add(lZNext);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(zVar, 1));
            il.add(new JumpInsnNode(GOTO, lZ));

            il.add(lZEnd);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(xVar, 1));
            il.add(new JumpInsnNode(GOTO, lX));

            il.add(lXEnd);
            il.add(frameNew(concat(base, INTEGER), new Object[0]));
        }

        il.add(new InsnNode(RETURN));
        return m;
    }

    // Inline 1-byte fast-path varint read from local (buf, pos, end) into valVar (or delegate to fb.oalgoReadVarint())
    static void emitInlineFastVarintRead(
            InsnList il, int fbVar, int bufVar, int posVar, int endVar, int valVar, Object[] frameBeforeVal) {
        LabelNode lEof = new LabelNode();
        LabelNode lSlow = new LabelNode();
        LabelNode lGot = new LabelNode();

        il.add(new VarInsnNode(ILOAD, posVar));
        il.add(new VarInsnNode(ILOAD, endVar));
        il.add(new JumpInsnNode(IF_ICMPGE, lEof));
        il.add(new VarInsnNode(ALOAD, bufVar));
        il.add(new VarInsnNode(ILOAD, posVar));
        il.add(new IincInsnNode(posVar, 1));
        il.add(new InsnNode(BALOAD));
        il.add(new VarInsnNode(ISTORE, valVar));
        il.add(new VarInsnNode(ILOAD, valVar));
        il.add(new JumpInsnNode(IFGE, lGot));

        // Multi-byte varint: rewind 1 byte, delegate to fb.oalgoReadVarint(), reload pos
        il.add(lSlow);
        il.add(new VarInsnNode(ALOAD, fbVar));
        il.add(new VarInsnNode(ILOAD, posVar));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoSetPos", "(I)V", false));
        il.add(new VarInsnNode(ALOAD, fbVar));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoReadVarint", "()I", false));
        il.add(new VarInsnNode(ISTORE, valVar));
        il.add(new VarInsnNode(ALOAD, fbVar));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoPos", "()I", false));
        il.add(new VarInsnNode(ISTORE, posVar));
        il.add(new JumpInsnNode(GOTO, lGot));

        il.add(lEof);
        il.add(frameNew(frameBeforeVal, new Object[0]));
        il.add(new VarInsnNode(ALOAD, fbVar));
        il.add(new VarInsnNode(ILOAD, posVar));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoSetPos", "(I)V", false));
        il.add(new TypeInsnNode(NEW, EOF_EX));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, EOF_EX, "<init>", "()V", false));
        il.add(new InsnNode(ATHROW));

        il.add(lGot);
        il.add(frameNew(concat(frameBeforeVal, INTEGER), new Object[0]));
    }

    static MethodNode buildDtoReadV2Fast() {
        return buildDtoReadV2Helper(true);
    }

    static MethodNode buildDtoReadV2Stream() {
        return buildDtoReadV2Helper(false);
    }

    // fast=true:  (OalgoAllocFastBais fb, LongArrayList[] dp, int minX, int maxX, int minZ, int maxZ)
    // fast=false: (DhDataInputStream in, LongArrayList[] dp, int minX, int maxX, int minZ, int maxZ)
    static MethodNode buildDtoReadV2Helper(boolean fast) {
        String name = fast ? "oalgo$readDataV2Fast" : "oalgo$readDataV2Stream";
        String desc = fast
            ? "(L" + FAST_BAIS + ";[L" + LONG_LIST + ";IIII)V"
            : "(L" + DH_IN + ";[L" + LONG_LIST + ";IIII)V";
        MethodNode m = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, name, desc, null, new String[] { IO_EX, CORRUPT_EX }
        );
        InsnList il = m.instructions;

        int srcVar = 0; // fb or in
        int dpVar = 1;
        int minX = 2;
        int maxX = 3;
        int minZ = 4;
        int maxZ = 5;
        // If fast: 6=buf([B), 7=pos(I), 8=end(I); else no extra 3 slots
        int off = fast ? 3 : 0;
        int bufVar = 6;
        int posVar = 7;
        int endVar = 8;

        int prevMinY = 6 + off;
        int xVar = 7 + off;
        int zVar = 8 + off;
        int colVar = 9 + off;
        int lenVar = 10 + off;
        int arrVar = 11 + off;
        int iVar = 12 + off;
        int valVar = 13 + off;
        int auxVar = 14 + off;
        // Long local at very end: 15 + off
        int dpLongVar = 15 + off;

        Object[] base;
        if (fast) {
            il.add(new VarInsnNode(ALOAD, srcVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoBuf", "()[B", false));
            il.add(new VarInsnNode(ASTORE, bufVar));
            il.add(new VarInsnNode(ALOAD, srcVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoPos", "()I", false));
            il.add(new VarInsnNode(ISTORE, posVar));
            il.add(new VarInsnNode(ALOAD, srcVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoCount", "()I", false));
            il.add(new VarInsnNode(ISTORE, endVar));
            base = new Object[] { FAST_BAIS, "[L" + LONG_LIST + ";", INTEGER, INTEGER, INTEGER, INTEGER, "[B", INTEGER, INTEGER };
        } else {
            base = new Object[] { DH_IN, "[L" + LONG_LIST + ";", INTEGER, INTEGER, INTEGER, INTEGER };
        }

        // ---- PASS 1: column lengths ----
        {
            LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
            LabelNode lZ = new LabelNode(), lZEnd = new LabelNode();

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, prevMinY));
            il.add(new VarInsnNode(ILOAD, minX));
            il.add(new VarInsnNode(ISTORE, xVar));

            il.add(lX);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new VarInsnNode(ILOAD, maxX));
            il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

            il.add(new VarInsnNode(ILOAD, minZ));
            il.add(new VarInsnNode(ISTORE, zVar));
            il.add(lZ);
            Object[] fZ = concat(base, INTEGER, INTEGER, INTEGER);
            il.add(frameNew(fZ, new Object[0]));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new VarInsnNode(ILOAD, maxZ));
            il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

            il.add(new VarInsnNode(ALOAD, dpVar));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, colVar));

            Object[] fCol = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST);
            if (fast) {
                emitInlineFastVarintRead(il, srcVar, bufVar, posVar, endVar, lenVar, fCol);
            } else {
                il.add(new VarInsnNode(ALOAD, srcVar));
                il.add(new MethodInsnNode(INVOKESTATIC, VARINT, "readVarint", "(L" + DH_IN + ";)I", false));
                il.add(new VarInsnNode(ISTORE, lenVar));
            }
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new MethodInsnNode(INVOKESTATIC, LIST_UTIL, "clearAndSetSize", "(L" + LONG_LIST + ";I)V", false));

            il.add(new IincInsnNode(zVar, 1));
            il.add(new JumpInsnNode(GOTO, lZ));

            il.add(lZEnd);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(xVar, 1));
            il.add(new JumpInsnNode(GOTO, lX));

            il.add(lXEnd);
            il.add(frameNew(concat(base, INTEGER), new Object[0]));
        }

        // ---- PASS 2: IDs + flags ----
        {
            LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
            LabelNode lZ = new LabelNode(), lZEnd = new LabelNode(), lZNext = new LabelNode();
            LabelNode lI = new LabelNode(), lValidate = new LabelNode(), lStored = new LabelNode();

            il.add(new VarInsnNode(ILOAD, minX));
            il.add(new VarInsnNode(ISTORE, xVar));

            il.add(lX);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new VarInsnNode(ILOAD, maxX));
            il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

            il.add(new VarInsnNode(ILOAD, minZ));
            il.add(new VarInsnNode(ISTORE, zVar));
            il.add(lZ);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new VarInsnNode(ILOAD, maxZ));
            il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

            il.add(new VarInsnNode(ALOAD, dpVar));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, colVar));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, lenVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IFLE, lZNext));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, arrVar));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, iVar));

            Object[] fI = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER, "[J", INTEGER);
            Object[] fVal = concat(fI, INTEGER);

            il.add(lI);
            il.add(frameNew(fI, new Object[0]));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IF_ICMPGE, lZNext));

            if (fast) {
                emitInlineFastVarintRead(il, srcVar, bufVar, posVar, endVar, valVar, fI);
            } else {
                il.add(new VarInsnNode(ALOAD, srcVar));
                il.add(new MethodInsnNode(INVOKESTATIC, VARINT, "readVarint", "(L" + DH_IN + ";)I", false));
                il.add(new VarInsnNode(ISTORE, valVar));
            }

            il.add(new FieldInsnNode(GETSTATIC, DP_UTIL, "RUN_VALIDATION", "Z"));
            il.add(new JumpInsnNode(IFNE, lValidate));

            // Direct pack matching FullDataPointUtil.encode(v >> 2, 1, v & 1, (byte)(v & 2), (byte)0)
            il.add(new VarInsnNode(ALOAD, arrVar));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(ISHR));
            il.add(new InsnNode(I2L));
            il.add(new LdcInsnNode(0x7FFFFFFFL));
            il.add(new InsnNode(LAND));
            il.add(new LdcInsnNode(1L << 32));
            il.add(new InsnNode(LOR));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IAND));
            il.add(new InsnNode(I2L));
            il.add(new IntInsnNode(BIPUSH, 44));
            il.add(new InsnNode(LSHL));
            il.add(new InsnNode(LOR));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(IAND));
            il.add(new InsnNode(I2L));
            il.add(new IntInsnNode(BIPUSH, 60));
            il.add(new InsnNode(LSHL));
            il.add(new InsnNode(LOR));
            il.add(new InsnNode(LASTORE));
            il.add(new JumpInsnNode(GOTO, lStored));

            il.add(lValidate);
            il.add(frameNew(fVal, new Object[0]));
            il.add(new VarInsnNode(ALOAD, arrVar));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(ISHR));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IAND));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(IAND));
            il.add(new InsnNode(I2B));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKESTATIC, DP_UTIL, "encode", "(IIIBB)J", false));
            il.add(new InsnNode(LASTORE));

            il.add(lStored);
            il.add(frameNew(fVal, new Object[0]));
            il.add(new IincInsnNode(iVar, 1));
            il.add(new JumpInsnNode(GOTO, lI));

            il.add(lZNext);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(zVar, 1));
            il.add(new JumpInsnNode(GOTO, lZ));

            il.add(lZEnd);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(xVar, 1));
            il.add(new JumpInsnNode(GOTO, lX));

            il.add(lXEnd);
            il.add(frameNew(concat(base, INTEGER), new Object[0]));
        }

        // ---- PASS 3: heights ----
        {
            LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
            LabelNode lZ = new LabelNode(), lZEnd = new LabelNode(), lZNext = new LabelNode();
            LabelNode lI = new LabelNode();

            il.add(new VarInsnNode(ILOAD, minX));
            il.add(new VarInsnNode(ISTORE, xVar));

            il.add(lX);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new VarInsnNode(ILOAD, maxX));
            il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

            il.add(new VarInsnNode(ILOAD, minZ));
            il.add(new VarInsnNode(ISTORE, zVar));
            il.add(lZ);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new VarInsnNode(ILOAD, maxZ));
            il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

            il.add(new VarInsnNode(ALOAD, dpVar));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, colVar));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, lenVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IFLE, lZNext));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, arrVar));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, iVar));

            Object[] fI = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER, "[J", INTEGER);

            il.add(lI);
            il.add(frameNew(fI, new Object[0]));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IF_ICMPGE, lZNext));

            if (fast) {
                emitInlineFastVarintRead(il, srcVar, bufVar, posVar, endVar, valVar, fI);
            } else {
                il.add(new VarInsnNode(ALOAD, srcVar));
                il.add(new MethodInsnNode(INVOKESTATIC, VARINT, "readVarint", "(L" + DH_IN + ";)I", false));
                il.add(new VarInsnNode(ISTORE, valVar));
            }
            il.add(new VarInsnNode(ALOAD, arrVar));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(ALOAD, arrVar));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new InsnNode(LALOAD));
            il.add(new LdcInsnNode(0xFFFFF000FFFFFFFFL));
            il.add(new InsnNode(LAND));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new InsnNode(I2L));
            il.add(new IntInsnNode(BIPUSH, 32));
            il.add(new InsnNode(LSHL));
            il.add(new InsnNode(LOR));
            il.add(new InsnNode(LASTORE));

            il.add(new IincInsnNode(iVar, 1));
            il.add(new JumpInsnNode(GOTO, lI));

            il.add(lZNext);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(zVar, 1));
            il.add(new JumpInsnNode(GOTO, lZ));

            il.add(lZEnd);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(xVar, 1));
            il.add(new JumpInsnNode(GOTO, lX));

            il.add(lXEnd);
            il.add(frameNew(concat(base, INTEGER), new Object[0]));
        }

        // ---- PASS 4: minY deltas ----
        {
            LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
            LabelNode lZ = new LabelNode(), lZEnd = new LabelNode(), lZNext = new LabelNode();
            LabelNode lI = new LabelNode(), lNoDelta = new LabelNode();

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, prevMinY));
            il.add(new VarInsnNode(ILOAD, minX));
            il.add(new VarInsnNode(ISTORE, xVar));

            il.add(lX);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new VarInsnNode(ILOAD, maxX));
            il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

            il.add(new VarInsnNode(ILOAD, minZ));
            il.add(new VarInsnNode(ISTORE, zVar));
            il.add(lZ);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new VarInsnNode(ILOAD, maxZ));
            il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

            il.add(new VarInsnNode(ALOAD, dpVar));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, colVar));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, lenVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IFLE, lZNext));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, arrVar));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, iVar));

            Object[] fI = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER, "[J", INTEGER);
            // Order of locals here: fI, valVar(delta), auxVar(raw), dpLongVar(LONG)
            // Keep auxVar initialized to 0 before branch so frame is contiguous!
            Object[] fPreRead = concat(fI, INTEGER, INTEGER, LONG);
            Object[] fAfterDelta = fPreRead;

            il.add(lI);
            il.add(frameNew(fI, new Object[0]));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IF_ICMPGE, lZNext));

            il.add(new VarInsnNode(ALOAD, arrVar));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new InsnNode(LALOAD));
            il.add(new VarInsnNode(LSTORE, dpLongVar));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, valVar)); // delta = 0
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, auxVar));

            il.add(new VarInsnNode(LLOAD, dpLongVar));
            il.add(new IntInsnNode(BIPUSH, 44));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(4095L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFEQ, lNoDelta));

            // Read raw varint into auxVar
            if (fast) {
                LabelNode lEof4 = new LabelNode(), lGot4 = new LabelNode();
                il.add(new VarInsnNode(ILOAD, posVar));
                il.add(new VarInsnNode(ILOAD, endVar));
                il.add(new JumpInsnNode(IF_ICMPGE, lEof4));
                il.add(new VarInsnNode(ALOAD, bufVar));
                il.add(new VarInsnNode(ILOAD, posVar));
                il.add(new IincInsnNode(posVar, 1));
                il.add(new InsnNode(BALOAD));
                il.add(new VarInsnNode(ISTORE, auxVar));
                il.add(new VarInsnNode(ILOAD, auxVar));
                il.add(new JumpInsnNode(IFGE, lGot4));
                il.add(new VarInsnNode(ALOAD, srcVar));
                il.add(new VarInsnNode(ILOAD, posVar));
                il.add(new InsnNode(ICONST_1));
                il.add(new InsnNode(ISUB));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoSetPos", "(I)V", false));
                il.add(new VarInsnNode(ALOAD, srcVar));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoReadVarint", "()I", false));
                il.add(new VarInsnNode(ISTORE, auxVar));
                il.add(new VarInsnNode(ALOAD, srcVar));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoPos", "()I", false));
                il.add(new VarInsnNode(ISTORE, posVar));
                il.add(new JumpInsnNode(GOTO, lGot4));
                il.add(lEof4);
                il.add(frameNew(fPreRead, new Object[0]));
                il.add(new VarInsnNode(ALOAD, srcVar));
                il.add(new VarInsnNode(ILOAD, posVar));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoSetPos", "(I)V", false));
                il.add(new TypeInsnNode(NEW, EOF_EX));
                il.add(new InsnNode(DUP));
                il.add(new MethodInsnNode(INVOKESPECIAL, EOF_EX, "<init>", "()V", false));
                il.add(new InsnNode(ATHROW));
                il.add(lGot4);
                il.add(frameNew(fPreRead, new Object[0]));
            } else {
                il.add(new VarInsnNode(ALOAD, srcVar));
                il.add(new MethodInsnNode(INVOKESTATIC, VARINT, "readVarint", "(L" + DH_IN + ";)I", false));
                il.add(new VarInsnNode(ISTORE, auxVar));
            }
            // zigzagDecode(auxVar) = (auxVar >>> 1) ^ -(auxVar & 1)
            il.add(new VarInsnNode(ILOAD, auxVar));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IUSHR));
            il.add(new VarInsnNode(ILOAD, auxVar));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IAND));
            il.add(new InsnNode(INEG));
            il.add(new InsnNode(IXOR));
            il.add(new VarInsnNode(ISTORE, valVar));

            il.add(lNoDelta);
            il.add(frameNew(fAfterDelta, new Object[0]));
            // minY = prevMinY - height + delta
            il.add(new VarInsnNode(ILOAD, prevMinY));
            il.add(new VarInsnNode(LLOAD, dpLongVar));
            il.add(new IntInsnNode(BIPUSH, 32));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(4095L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, prevMinY));

            il.add(new VarInsnNode(ALOAD, arrVar));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(LLOAD, dpLongVar));
            il.add(new LdcInsnNode(0xFF000FFFFFFFFFFFL));
            il.add(new InsnNode(LAND));
            il.add(new VarInsnNode(ILOAD, prevMinY));
            il.add(new InsnNode(I2L));
            il.add(new IntInsnNode(BIPUSH, 44));
            il.add(new InsnNode(LSHL));
            il.add(new InsnNode(LOR));
            il.add(new InsnNode(LASTORE));

            il.add(new IincInsnNode(iVar, 1));
            il.add(new JumpInsnNode(GOTO, lI));

            il.add(lZNext);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(zVar, 1));
            il.add(new JumpInsnNode(GOTO, lZ));

            il.add(lZEnd);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(xVar, 1));
            il.add(new JumpInsnNode(GOTO, lX));

            il.add(lXEnd);
            il.add(frameNew(concat(base, INTEGER), new Object[0]));
        }

        // ---- PASS 5: light bytes ----
        {
            LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
            LabelNode lZ = new LabelNode(), lZEnd = new LabelNode(), lZNext = new LabelNode();
            LabelNode lI = new LabelNode(), lNoLight = new LabelNode(), lSetLight = new LabelNode();

            il.add(new VarInsnNode(ILOAD, minX));
            il.add(new VarInsnNode(ISTORE, xVar));

            il.add(lX);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new VarInsnNode(ILOAD, maxX));
            il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

            il.add(new VarInsnNode(ILOAD, minZ));
            il.add(new VarInsnNode(ISTORE, zVar));
            il.add(lZ);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new VarInsnNode(ILOAD, maxZ));
            il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

            il.add(new VarInsnNode(ALOAD, dpVar));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, colVar));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, lenVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IFLE, lZNext));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, arrVar));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, iVar));

            Object[] fI = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER, "[J", INTEGER);
            Object[] fL = concat(fI, INTEGER, INTEGER, LONG);

            il.add(lI);
            il.add(frameNew(fI, new Object[0]));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IF_ICMPGE, lZNext));

            il.add(new VarInsnNode(ALOAD, arrVar));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new InsnNode(LALOAD));
            il.add(new VarInsnNode(LSTORE, dpLongVar));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, valVar));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, auxVar));

            il.add(new VarInsnNode(LLOAD, dpLongVar));
            il.add(new IntInsnNode(BIPUSH, 60));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(15L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFEQ, lSetLight));

            if (fast) {
                LabelNode lByteOk = new LabelNode();
                il.add(new VarInsnNode(ILOAD, posVar));
                il.add(new VarInsnNode(ILOAD, endVar));
                il.add(new JumpInsnNode(IF_ICMPLT, lByteOk));
                il.add(new VarInsnNode(ALOAD, srcVar));
                il.add(new VarInsnNode(ILOAD, posVar));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoSetPos", "(I)V", false));
                il.add(new TypeInsnNode(NEW, EOF_EX));
                il.add(new InsnNode(DUP));
                il.add(new MethodInsnNode(INVOKESPECIAL, EOF_EX, "<init>", "()V", false));
                il.add(new InsnNode(ATHROW));
                il.add(lByteOk);
                il.add(frameNew(fL, new Object[0]));
                il.add(new VarInsnNode(ALOAD, bufVar));
                il.add(new VarInsnNode(ILOAD, posVar));
                il.add(new IincInsnNode(posVar, 1));
                il.add(new InsnNode(BALOAD));
            } else {
                il.add(new VarInsnNode(ALOAD, srcVar));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_IN, "readByte", "()B", false));
            }
            il.add(new IntInsnNode(SIPUSH, 255));
            il.add(new InsnNode(IAND));
            il.add(new VarInsnNode(ISTORE, valVar));

            il.add(lSetLight);
            il.add(frameNew(fL, new Object[0]));
            il.add(new VarInsnNode(ALOAD, arrVar));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(LLOAD, dpLongVar));
            il.add(new LdcInsnNode(0x00FFFFFFFFFFFFFFL));
            il.add(new InsnNode(LAND));
            il.add(new VarInsnNode(ILOAD, valVar));
            il.add(new InsnNode(I2L));
            il.add(new IntInsnNode(BIPUSH, 56));
            il.add(new InsnNode(LSHL));
            il.add(new InsnNode(LOR));
            il.add(new InsnNode(LASTORE));

            il.add(new IincInsnNode(iVar, 1));
            il.add(new JumpInsnNode(GOTO, lI));

            il.add(lZNext);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(zVar, 1));
            il.add(new JumpInsnNode(GOTO, lZ));

            il.add(lZEnd);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(xVar, 1));
            il.add(new JumpInsnNode(GOTO, lX));

            il.add(lXEnd);
            il.add(frameNew(concat(base, INTEGER), new Object[0]));
        }

        if (fast) {
            il.add(new VarInsnNode(ALOAD, srcVar));
            il.add(new VarInsnNode(ILOAD, posVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FAST_BAIS, "oalgoSetPos", "(I)V", false));
        }

        // ---- PASS 6: RUN_VALIDATION (if dev build) ----
        {
            LabelNode lSkipVal = new LabelNode();
            LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
            LabelNode lZ = new LabelNode(), lZEnd = new LabelNode(), lZNext = new LabelNode();
            LabelNode lI = new LabelNode();

            il.add(new FieldInsnNode(GETSTATIC, DP_UTIL, "RUN_VALIDATION", "Z"));
            il.add(new JumpInsnNode(IFEQ, lSkipVal));

            il.add(new VarInsnNode(ILOAD, minX));
            il.add(new VarInsnNode(ISTORE, xVar));
            il.add(lX);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new VarInsnNode(ILOAD, maxX));
            il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

            il.add(new VarInsnNode(ILOAD, minZ));
            il.add(new VarInsnNode(ISTORE, zVar));
            il.add(lZ);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new VarInsnNode(ILOAD, maxZ));
            il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

            il.add(new VarInsnNode(ALOAD, dpVar));
            il.add(new VarInsnNode(ILOAD, xVar));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ILOAD, zVar));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, colVar));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, lenVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IFLE, lZNext));
            il.add(new VarInsnNode(ALOAD, colVar));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, arrVar));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, iVar));

            Object[] fI = concat(base, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER, "[J", INTEGER);
            il.add(lI);
            il.add(frameNew(fI, new Object[0]));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new VarInsnNode(ILOAD, lenVar));
            il.add(new JumpInsnNode(IF_ICMPGE, lZNext));
            il.add(new VarInsnNode(ALOAD, arrVar));
            il.add(new VarInsnNode(ILOAD, iVar));
            il.add(new InsnNode(LALOAD));
            il.add(new MethodInsnNode(INVOKESTATIC, DP_UTIL, "validateDatapoint", "(J)V", false));
            il.add(new IincInsnNode(iVar, 1));
            il.add(new JumpInsnNode(GOTO, lI));

            il.add(lZNext);
            il.add(frameNew(concat(base, INTEGER, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(zVar, 1));
            il.add(new JumpInsnNode(GOTO, lZ));

            il.add(lZEnd);
            il.add(frameNew(concat(base, INTEGER, INTEGER), new Object[0]));
            il.add(new IincInsnNode(xVar, 1));
            il.add(new JumpInsnNode(GOTO, lX));

            il.add(lXEnd);
            il.add(lSkipVal);
            il.add(frameNew(concat(base, INTEGER), new Object[0]));
        }

        il.add(new InsnNode(RETURN));
        return m;
    }

    // =========================================================================
    // 7. FullDataOcclusionCuller
    // =========================================================================
    static void patchFullDataOcclusionCuller(ClassNode cn) {
        cn.fields.add(new FieldNode(
            ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
            "oalgo$seeThroughTl",
            "L" + TL + ";",
            null,
            null
        ));

        // Add or extend <clinit>
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new TypeInsnNode(NEW, TL));
            clinit.instructions.add(new InsnNode(DUP));
            clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, TL, "<init>", "()V", false));
            clinit.instructions.add(new FieldInsnNode(PUTSTATIC, CULLER, "oalgo$seeThroughTl", "L" + TL + ";"));
            clinit.instructions.add(new InsnNode(RETURN));
            cn.methods.add(clinit);
        } else {
            AbstractInsnNode ret = findLastOpcode(clinit, RETURN);
            InsnList init = new InsnList();
            init.add(new TypeInsnNode(NEW, TL));
            init.add(new InsnNode(DUP));
            init.add(new MethodInsnNode(INVOKESPECIAL, TL, "<init>", "()V", false));
            init.add(new FieldInsnNode(PUTSTATIC, CULLER, "oalgo$seeThroughTl", "L" + TL + ";"));
            clinit.instructions.insertBefore(ret, init);
        }

        // Helper 1: private static boolean[] oalgo$buildSeeThroughTable(FullDataPointIdMap mapping)
        {
            MethodNode m = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$buildSeeThroughTable",
                "(L" + ID_MAP + ";)[Z",
                null,
                null
            );
            InsnList il = m.instructions;
            LabelNode lNeedAlloc = new LabelNode();
            LabelNode lHaveBuf = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lLoopEnd = new LabelNode();
            LabelNode lTrue = new LabelNode();
            LabelNode lStore = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ID_MAP, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 1)); // n

            il.add(new FieldInsnNode(GETSTATIC, CULLER, "oalgo$seeThroughTl", "L" + TL + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "[Z"));
            il.add(new VarInsnNode(ASTORE, 2)); // tbl

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lNeedAlloc));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IF_ICMPGE, lHaveBuf));

            il.add(lNeedAlloc);
            il.add(frameNew(new Object[] { ID_MAP, INTEGER, "[Z" }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new IntInsnNode(SIPUSH, 256));
            il.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(II)I", false));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new IntInsnNode(NEWARRAY, T_BOOLEAN));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new LdcInsnNode(65536));
            il.add(new JumpInsnNode(IF_ICMPGT, lHaveBuf));
            il.add(new FieldInsnNode(GETSTATIC, CULLER, "oalgo$seeThroughTl", "L" + TL + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "set", "(Ljava/lang/Object;)V", false));

            il.add(lHaveBuf);
            il.add(frameNew(new Object[] { ID_MAP, INTEGER, "[Z" }, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3)); // id = 0

            il.add(lLoop);
            il.add(frameNew(new Object[] { ID_MAP, INTEGER, "[Z", INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IF_ICMPGE, lLoopEnd));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ID_MAP, "getBlockStateWrapper", "(I)L" + BLOCK_STATE + ";", false));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, BLOCK_STATE, "getOpacity", "()I", true));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new JumpInsnNode(IF_ICMPLT, lTrue));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, BLOCK_STATE, "isFullBlock", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lTrue));
            il.add(new InsnNode(ICONST_0));
            il.add(new JumpInsnNode(GOTO, lStore));

            il.add(lTrue);
            il.add(frameNew(new Object[] { ID_MAP, INTEGER, "[Z", INTEGER, BLOCK_STATE }, new Object[0]));
            il.add(new InsnNode(ICONST_1));

            il.add(lStore);
            il.add(frameNew(new Object[] { ID_MAP, INTEGER, "[Z", INTEGER, BLOCK_STATE }, new Object[] { INTEGER }));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(BASTORE));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lLoopEnd);
            il.add(frameNew(new Object[] { ID_MAP, INTEGER, "[Z", INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }

        // Helper 2: private static boolean oalgo$isSeeThroughFast(FullDataSourceV2 ds, boolean[] tbl, int mapSize, long dp)
        {
            MethodNode m = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$isSeeThroughFast",
                "(L" + FDS + ";[ZIJ)Z",
                null,
                null
            );
            InsnList il = m.instructions;
            LabelNode lFallback = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lFallback));
            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new LdcInsnNode(0x7FFFFFFFL));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IFLT, lFallback));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPGE, lFallback));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(BALOAD));
            il.add(new InsnNode(IRETURN));

            il.add(lFallback);
            il.add(frameNew(new Object[] { FDS, "[Z", INTEGER, LONG }, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, CULLER, "isSeeThrough", "(L" + FDS + ";J)Z", false));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // Helper 3: private static int oalgo$checkOcclusionRaw(
        //     FullDataSourceV2 ds, boolean[] tbl, int mapSize, int dpBottomY, int dpTopY, long[] nArr, int nLen, int nIdx)
        {
            MethodNode m = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$checkOcclusionRaw",
                "(L" + FDS + ";[ZIII[JII)I",
                null,
                null
            );
            InsnList il = m.instructions;
            Object[] base = new Object[] { FDS, "[Z", INTEGER, INTEGER, INTEGER, "[J", INTEGER, INTEGER };
            LabelNode lOne = new LabelNode();
            LabelNode lLp = new LabelNode();
            LabelNode lSolid = new LabelNode();
            LabelNode lDec = new LabelNode();
            LabelNode lFail = new LabelNode();

            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new JumpInsnNode(IFNE, lOne));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(ICONST_M1));
            il.add(new InsnNode(IXOR));
            il.add(new InsnNode(IRETURN));

            il.add(lOne);
            il.add(frameNew(base, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPNE, lLp));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(LALOAD));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFNE, lLp));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(ICONST_M1));
            il.add(new InsnNode(IXOR));
            il.add(new InsnNode(IRETURN));

            il.add(lLp);
            il.add(frameNew(base, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IFLT, lFail));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(LALOAD));
            il.add(new VarInsnNode(LSTORE, 9));

            il.add(new VarInsnNode(LLOAD, 9));
            il.add(new IntInsnNode(BIPUSH, 44));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(4095L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(LLOAD, 9));
            il.add(new IntInsnNode(BIPUSH, 32));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(4095L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 8));

            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IF_ICMPLE, lDec));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(LLOAD, 9));
            il.add(new MethodInsnNode(INVOKESTATIC, CULLER, "oalgo$isSeeThroughFast", "(L" + FDS + ";[ZIJ)Z", false));
            il.add(new JumpInsnNode(IFEQ, lSolid));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(ICONST_M1));
            il.add(new InsnNode(IXOR));
            il.add(new InsnNode(IRETURN));

            il.add(lSolid);
            il.add(frameNew(concat(base, INTEGER, LONG), new Object[0]));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ILOAD, 4)); // dpTopY
            il.add(new JumpInsnNode(IF_ICMPLT, lDec));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(IRETURN));

            il.add(lDec);
            il.add(frameNew(base, new Object[0]));
            il.add(new IincInsnNode(7, -1));
            il.add(new JumpInsnNode(GOTO, lLp));

            il.add(lFail);
            il.add(frameNew(base, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(ICONST_M1));
            il.add(new InsnNode(IXOR));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // Helper 4: private static void oalgo$cullColumnWithTable(
        //     FullDataSourceV2 ds, boolean[] tbl, int mapSize,
        //     LongArrayList col, LongArrayList nPx, LongArrayList nNx, LongArrayList nPz, LongArrayList nNz)
        {
            MethodNode m = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$cullColumnWithTable",
                "(L" + FDS + ";[ZIL" + LONG_LIST + ";L" + LONG_LIST + ";L" + LONG_LIST + ";L" + LONG_LIST + ";L" + LONG_LIST + ";)V",
                null,
                null
            );
            InsnList il = m.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lLoopEnd = new LabelNode();
            LabelNode lKeep = new LabelNode();
            LabelNode lKeepSkipStore = new LabelNode();
            LabelNode lCheckNx = new LabelNode();
            LabelNode lCheckPz = new LabelNode();
            LabelNode lCheckNz = new LabelNode();
            LabelNode lDoCull = new LabelNode();

            Object[] params = new Object[] { FDS, "[Z", INTEGER, LONG_LIST, LONG_LIST, LONG_LIST, LONG_LIST, LONG_LIST };

            // Null checks on col & all 4 neighbors
            for (int p : new int[] { 3, 4, 5, 6, 7 }) {
                il.add(new VarInsnNode(ALOAD, p));
                il.add(new JumpInsnNode(IFNULL, lRet));
            }
            // len = col.size(); if (len <= 2) return;
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 8)); // len
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(ICONST_2));
            il.add(new JumpInsnNode(IF_ICMPLE, lRet));

            // Neighbor sizes
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 9)); // pxLen
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new JumpInsnNode(IFEQ, lRet));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 10)); // nxLen
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new JumpInsnNode(IFEQ, lRet));

            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 11)); // pzLen
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new JumpInsnNode(IFEQ, lRet));

            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 12)); // nzLen
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new JumpInsnNode(IFEQ, lRet));

            // Raw arrays: 13=arr, 14=pxArr, 15=nxArr, 16=pzArr, 17=nzArr
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, 13));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, 14));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, 15));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, 16));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, 17));

            // Indices: 18=pxIdx, 19=nxIdx, 20=pzIdx, 21=nzIdx, 22=dst, 23=i
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 18));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 19));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 20));
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 21));

            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 22)); // dst = len - 1
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 23)); // i = len - 2

            // Extra slots inside loop: 24=dpBottomY, 25=dpHeight, 26=dpTopY, 27=dp(LONG), 29=above(LONG)
            Object[] fLoop = concat(params,
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER,
                "[J", "[J", "[J", "[J", "[J",
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER);
            Object[] fIn = concat(fLoop, INTEGER, INTEGER, INTEGER, LONG);

            il.add(lLoop);
            il.add(frameNew(fLoop, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 23));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPLT, lLoopEnd));

            // dp = arr[i]
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ILOAD, 23));
            il.add(new InsnNode(LALOAD));
            il.add(new VarInsnNode(LSTORE, 27));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 24));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 25));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 26));

            // Check self seeThrough
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(LLOAD, 27));
            il.add(new MethodInsnNode(INVOKESTATIC, CULLER, "oalgo$isSeeThroughFast", "(L" + FDS + ";[ZIJ)Z", false));
            il.add(new JumpInsnNode(IFNE, lKeep));

            // Check above (arr[i - 1]) seeThrough
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ILOAD, 23));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(LALOAD));
            il.add(new MethodInsnNode(INVOKESTATIC, CULLER, "oalgo$isSeeThroughFast", "(L" + FDS + ";[ZIJ)Z", false));
            il.add(new JumpInsnNode(IFNE, lKeep));

            // Check below (arr[dst]) seeThrough
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ILOAD, 22));
            il.add(new InsnNode(LALOAD));
            il.add(new MethodInsnNode(INVOKESTATIC, CULLER, "oalgo$isSeeThroughFast", "(L" + FDS + ";[ZIJ)Z", false));
            il.add(new JumpInsnNode(IFNE, lKeep));

            // Compute dpBottomY, dpHeight, dpTopY
            il.add(new VarInsnNode(LLOAD, 27));
            il.add(new IntInsnNode(BIPUSH, 44));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(4095L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, 24));

            il.add(new VarInsnNode(LLOAD, 27));
            il.add(new IntInsnNode(BIPUSH, 32));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(4095L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, 25));

            il.add(new VarInsnNode(ILOAD, 24));
            il.add(new VarInsnNode(ILOAD, 25));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 26));

            // Neighbor 1 (+X)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 24));
            il.add(new VarInsnNode(ILOAD, 26));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new VarInsnNode(ILOAD, 18));
            il.add(new MethodInsnNode(INVOKESTATIC, CULLER, "oalgo$checkOcclusionRaw", "(L" + FDS + ";[ZIII[JII)I", false));
            il.add(new VarInsnNode(ISTORE, 18));
            il.add(new VarInsnNode(ILOAD, 18));
            il.add(new JumpInsnNode(IFGE, lCheckNx));
            il.add(new VarInsnNode(ILOAD, 18));
            il.add(new InsnNode(ICONST_M1));
            il.add(new InsnNode(IXOR));
            il.add(new VarInsnNode(ISTORE, 18));
            il.add(new JumpInsnNode(GOTO, lKeep));

            // Neighbor 2 (-X)
            il.add(lCheckNx);
            il.add(frameNew(fIn, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 24));
            il.add(new VarInsnNode(ILOAD, 26));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ILOAD, 19));
            il.add(new MethodInsnNode(INVOKESTATIC, CULLER, "oalgo$checkOcclusionRaw", "(L" + FDS + ";[ZIII[JII)I", false));
            il.add(new VarInsnNode(ISTORE, 19));
            il.add(new VarInsnNode(ILOAD, 19));
            il.add(new JumpInsnNode(IFGE, lCheckPz));
            il.add(new VarInsnNode(ILOAD, 19));
            il.add(new InsnNode(ICONST_M1));
            il.add(new InsnNode(IXOR));
            il.add(new VarInsnNode(ISTORE, 19));
            il.add(new JumpInsnNode(GOTO, lKeep));

            // Neighbor 3 (+Z)
            il.add(lCheckPz);
            il.add(frameNew(fIn, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 24));
            il.add(new VarInsnNode(ILOAD, 26));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new VarInsnNode(ILOAD, 20));
            il.add(new MethodInsnNode(INVOKESTATIC, CULLER, "oalgo$checkOcclusionRaw", "(L" + FDS + ";[ZIII[JII)I", false));
            il.add(new VarInsnNode(ISTORE, 20));
            il.add(new VarInsnNode(ILOAD, 20));
            il.add(new JumpInsnNode(IFGE, lCheckNz));
            il.add(new VarInsnNode(ILOAD, 20));
            il.add(new InsnNode(ICONST_M1));
            il.add(new InsnNode(IXOR));
            il.add(new VarInsnNode(ISTORE, 20));
            il.add(new JumpInsnNode(GOTO, lKeep));

            // Neighbor 4 (-Z)
            il.add(lCheckNz);
            il.add(frameNew(fIn, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 24));
            il.add(new VarInsnNode(ILOAD, 26));
            il.add(new VarInsnNode(ALOAD, 17));
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new VarInsnNode(ILOAD, 21));
            il.add(new MethodInsnNode(INVOKESTATIC, CULLER, "oalgo$checkOcclusionRaw", "(L" + FDS + ";[ZIII[JII)I", false));
            il.add(new VarInsnNode(ISTORE, 21));
            il.add(new VarInsnNode(ILOAD, 21));
            il.add(new JumpInsnNode(IFGE, lDoCull));
            il.add(new VarInsnNode(ILOAD, 21));
            il.add(new InsnNode(ICONST_M1));
            il.add(new InsnNode(IXOR));
            il.add(new VarInsnNode(ISTORE, 21));
            il.add(new JumpInsnNode(GOTO, lKeep));

            // CULL dp: merge bottomY and height into arr[i - 1], do NOT decrement dst
            il.add(lDoCull);
            il.add(frameNew(fIn, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ILOAD, 23));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(LALOAD));
            il.add(new VarInsnNode(LSTORE, 29)); // above

            il.add(new VarInsnNode(LLOAD, 29));
            il.add(new VarInsnNode(ILOAD, 24)); // dpBottomY
            il.add(new MethodInsnNode(INVOKESTATIC, DP_UTIL, "setBottomY", "(JI)J", false));
            il.add(new VarInsnNode(LSTORE, 29));

            il.add(new VarInsnNode(LLOAD, 29));
            il.add(new VarInsnNode(ILOAD, 25)); // dpHeight
            il.add(new VarInsnNode(LLOAD, 29));
            il.add(new MethodInsnNode(INVOKESTATIC, DP_UTIL, "getHeight", "(J)I", false));
            il.add(new InsnNode(IADD));
            il.add(new MethodInsnNode(INVOKESTATIC, DP_UTIL, "setHeight", "(JI)J", false));
            il.add(new VarInsnNode(LSTORE, 29));

            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ILOAD, 23));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(LLOAD, 29));
            il.add(new InsnNode(LASTORE));
            il.add(new IincInsnNode(23, -1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            // KEEP dp: dst--; if (dst != i) arr[dst] = dp;
            il.add(lKeep);
            il.add(frameNew(fIn, new Object[0]));
            il.add(new IincInsnNode(22, -1));
            il.add(new VarInsnNode(ILOAD, 22));
            il.add(new VarInsnNode(ILOAD, 23));
            il.add(new JumpInsnNode(IF_ICMPEQ, lKeepSkipStore));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ILOAD, 22));
            il.add(new VarInsnNode(LLOAD, 27));
            il.add(new InsnNode(LASTORE));

            il.add(lKeepSkipStore);
            il.add(frameNew(fIn, new Object[0]));
            il.add(new IincInsnNode(23, -1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            // Loop end: keep index 0; if any culled (dst > 0), compact in a single System.arraycopy
            il.add(lLoopEnd);
            il.add(frameNew(fLoop, new Object[0]));
            il.add(new IincInsnNode(22, -1)); // dst--
            il.add(new VarInsnNode(ILOAD, 22));
            il.add(new JumpInsnNode(IFEQ, lRet));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ILOAD, 22));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(LALOAD));
            il.add(new InsnNode(LASTORE));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ILOAD, 22));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 24)); // newLen = len - dst
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ILOAD, 22));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ILOAD, 24));
            il.add(new MethodInsnNode(INVOKESTATIC, SYSTEM, "arraycopy", "(Ljava/lang/Object;ILjava/lang/Object;II)V", false));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 24));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "(I)V", false));

            il.add(lRet);
            il.add(frameNew(params, new Object[0]));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // Public batch entry point: public static void oalgo$cullAllColumns(FullDataSourceV2 ds)
        {
            MethodNode m = new MethodNode(
                ACC_PUBLIC | ACC_STATIC,
                "oalgo$cullAllColumns",
                "(L" + FDS + ";)V",
                null,
                null
            );
            InsnList il = m.instructions;
            LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
            LabelNode lZ = new LabelNode(), lZEnd = new LabelNode(), lZNext = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FDS, "mapping", "L" + ID_MAP + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ID_MAP, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 2)); // mapSize
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, CULLER, "oalgo$buildSeeThroughTable", "(L" + ID_MAP + ";)[Z", false));
            il.add(new VarInsnNode(ASTORE, 3)); // seeThrough
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FDS, "dataPoints", "[L" + LONG_LIST + ";"));
            il.add(new VarInsnNode(ASTORE, 4)); // dataPoints

            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 5)); // x = 1

            il.add(lX);
            il.add(frameNew(new Object[] { FDS, ID_MAP, INTEGER, "[Z", "[L" + LONG_LIST + ";", INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new IntInsnNode(BIPUSH, 63));
            il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ISTORE, 6)); // rowBase = x << 6
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 7)); // z = 1

            il.add(lZ);
            il.add(frameNew(new Object[] { FDS, ID_MAP, INTEGER, "[Z", "[L" + LONG_LIST + ";", INTEGER, INTEGER, INTEGER }, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new IntInsnNode(BIPUSH, 63));
            il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 8)); // idx
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 9)); // col
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IFNULL, lZNext));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new InsnNode(ICONST_2));
            il.add(new JumpInsnNode(IF_ICMPLE, lZNext));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new IntInsnNode(BIPUSH, 64));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new IntInsnNode(BIPUSH, 64));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(AALOAD));
            il.add(new MethodInsnNode(INVOKESTATIC, CULLER, "oalgo$cullColumnWithTable",
                "(L" + FDS + ";[ZIL" + LONG_LIST + ";L" + LONG_LIST + ";L" + LONG_LIST + ";L" + LONG_LIST + ";L" + LONG_LIST + ";)V", false));

            il.add(lZNext);
            il.add(frameNew(new Object[] { FDS, ID_MAP, INTEGER, "[Z", "[L" + LONG_LIST + ";", INTEGER, INTEGER, INTEGER }, new Object[0]));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(GOTO, lZ));

            il.add(lZEnd);
            il.add(frameNew(new Object[] { FDS, ID_MAP, INTEGER, "[Z", "[L" + LONG_LIST + ";", INTEGER }, new Object[0]));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(GOTO, lX));

            il.add(lXEnd);
            il.add(frameNew(new Object[] { FDS, ID_MAP, INTEGER, "[Z", "[L" + LONG_LIST + ";", INTEGER }, new Object[0]));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // Also optimize single-column cullHiddenDatapointsInColumn(FullDataSourceV2, int, int)
        {
            MethodNode m = requireMethod(cn, "cullHiddenDatapointsInColumn", "(L" + FDS + ";II)V");
            clearMethod(m);
            InsnList il = m.instructions;
            LabelNode lRet = new LabelNode();

            // Preserve getColumnAtRelPos bounds check behavior
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FDS, "getColumnAtRelPos", "(II)L" + LONG_LIST + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFLE, lRet));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new IntInsnNode(BIPUSH, 63));
            il.add(new JumpInsnNode(IF_ICMPGE, lRet));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFLE, lRet));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new IntInsnNode(BIPUSH, 63));
            il.add(new JumpInsnNode(IF_ICMPGE, lRet));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new InsnNode(ICONST_2));
            il.add(new JumpInsnNode(IF_ICMPLE, lRet));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FDS, "dataPoints", "[L" + LONG_LIST + ";"));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISHL));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 5));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new IntInsnNode(BIPUSH, 64));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new IntInsnNode(BIPUSH, 64));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(AALOAD));
            il.add(new MethodInsnNode(INVOKESTATIC, CULLER, "oalgo$cullColumnWithTable",
                "(L" + FDS + ";[ZIL" + LONG_LIST + ";L" + LONG_LIST + ";L" + LONG_LIST + ";L" + LONG_LIST + ";L" + LONG_LIST + ";)V", false));

            il.add(lRet);
            il.add(frameNew(new Object[] { FDS, INTEGER, INTEGER, LONG_LIST }, new Object[0]));
            il.add(new InsnNode(RETURN));
        }
    }

    // =========================================================================
    // 8. FullDataSourceV2
    // =========================================================================
    static void patchFullDataSourceV2(ClassNode cn) {
        // Verify prior anchors from patch_s50_jar_21 & patch_w5_dh_sync_and_upgrade
        requireField(cn, "oalgo$remapBufTl", "L" + TL + ";");
        requireField(cn, "oalgo$yListTl", "L" + TL + ";");
        requireMethod(cn, "oalgo$mergeRegenerateLeaf", "(L" + FDS + ";L" + FDS + ";)V");
        requireMethod(cn, "oalgo$isFullyGeneratedForRegenClear", "(L" + BYTE_LIST + ";)Z");

        // Add primitive-only ThreadLocal scratch fields (ZERO object references retained!)
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$w9YBufTl", "L" + TL + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$w9IsAirTl", "L" + TL + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$w9QuadStateTl", "L" + TL + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$w9MergeOutTl", "L" + TL + ";", null, null));

        // Initialize in <clinit>
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        AbstractInsnNode clRet = findLastOpcode(clinit, RETURN);
        InsnList clInit = new InsnList();
        for (String f : new String[] { "oalgo$w9YBufTl", "oalgo$w9IsAirTl", "oalgo$w9QuadStateTl", "oalgo$w9MergeOutTl" }) {
            clInit.add(new TypeInsnNode(NEW, TL));
            clInit.add(new InsnNode(DUP));
            clInit.add(new MethodInsnNode(INVOKESPECIAL, TL, "<init>", "()V", false));
            clInit.add(new FieldInsnNode(PUTSTATIC, FDS, f, "L" + TL + ";"));
        }
        clinit.instructions.insertBefore(clRet, clInit);

        // Add helpers
        cn.methods.add(buildFdsBuildIsAirTable());
        cn.methods.add(buildFdsBorrowQuadState());
        cn.methods.add(buildFdsBorrowYBuf());
        cn.methods.add(buildFdsBorrowMergeOut());
        cn.methods.add(buildFdsSampleChildColumn());
        cn.methods.add(buildFdsDetermineMostCommonFromState());
        cn.methods.add(buildFdsDetermineAvgFromState());
        cn.methods.add(buildFdsMergeTwoByTwoIntoBuf());

        // Patch methods
        patchFdsUpdateFromDataSource(requireMethod(cn, "updateFromDataSource", "(L" + FDS + ";)Z"));
        rewriteFdsRemapDataColumn(requireMethod(cn, "remapDataColumn", "(I[I)V"));
        rewriteFdsUpdateFromSameDetailLevel(requireMethod(cn, "updateFromSameDetailLevel", "(L" + FDS + ";[I)Z"));
        rewriteFdsUpdateFromOneBelowDetailLevel(requireMethod(cn, "updateFromOneBelowDetailLevel", "(L" + FDS + ";[I)Z"));
        rewriteFdsMergeInputTwoByTwoDataColumn(requireMethod(cn, "mergeInputTwoByTwoDataColumn", "(L" + FDS + ";II)L" + LONG_LIST + ";"));
        rewriteFdsDownsampleFromOneAboveDetailLevel(requireMethod(cn, "downsampleFromOneAboveDetailLevel", "(L" + FDS + ";[I)Z"));
    }

    static MethodNode buildFdsBuildIsAirTable() {
        MethodNode m = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$buildIsAirTable", "(L" + ID_MAP + ";)[Z", null, null
        );
        InsnList il = m.instructions;
        LabelNode lNotNull = new LabelNode();
        LabelNode lAlloc = new LabelNode();
        LabelNode lHave = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNONNULL, lNotNull));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));

        il.add(lNotNull);
        il.add(frameNew(new Object[] { ID_MAP }, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ID_MAP, "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 1));

        il.add(new FieldInsnNode(GETSTATIC, FDS, "oalgo$w9IsAirTl", "L" + TL + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "[Z"));
        il.add(new VarInsnNode(ASTORE, 2));

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lAlloc));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPGE, lHave));

        il.add(lAlloc);
        il.add(frameNew(new Object[] { ID_MAP, INTEGER, "[Z" }, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new IntInsnNode(SIPUSH, 256));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(II)I", false));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new IntInsnNode(NEWARRAY, T_BOOLEAN));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new LdcInsnNode(65536));
        il.add(new JumpInsnNode(IF_ICMPGT, lHave));
        il.add(new FieldInsnNode(GETSTATIC, FDS, "oalgo$w9IsAirTl", "L" + TL + ";"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "set", "(Ljava/lang/Object;)V", false));

        il.add(lHave);
        il.add(frameNew(new Object[] { ID_MAP, INTEGER, "[Z" }, new Object[0]));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 3));

        il.add(lLoop);
        il.add(frameNew(new Object[] { ID_MAP, INTEGER, "[Z", INTEGER }, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ID_MAP, "getBlockStateWrapper", "(I)L" + BLOCK_STATE + ";", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, BLOCK_STATE, "isAir", "()Z", true));
        il.add(new InsnNode(BASTORE));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lEnd);
        il.add(frameNew(new Object[] { ID_MAP, INTEGER, "[Z", INTEGER }, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));
        return m;
    }

    static MethodNode buildFdsBorrowQuadState() {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$borrowQuadState", "()[I", null, null);
        InsnList il = m.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new FieldInsnNode(GETSTATIC, FDS, "oalgo$w9QuadStateTl", "L" + TL + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "[I"));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNONNULL, lRet));
        il.add(new IntInsnNode(BIPUSH, 16));
        il.add(new IntInsnNode(NEWARRAY, T_INT));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new FieldInsnNode(GETSTATIC, FDS, "oalgo$w9QuadStateTl", "L" + TL + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "set", "(Ljava/lang/Object;)V", false));
        il.add(lRet);
        il.add(frameNew(new Object[] { "[I" }, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ARETURN));
        return m;
    }

    static MethodNode buildFdsBorrowYBuf() {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$borrowYBuf", "(I)[I", null, null);
        InsnList il = m.instructions;
        LabelNode lAlloc = new LabelNode();
        LabelNode lRet = new LabelNode();
        il.add(new FieldInsnNode(GETSTATIC, FDS, "oalgo$w9YBufTl", "L" + TL + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "[I"));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lAlloc));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new VarInsnNode(ILOAD, 0));
        il.add(new JumpInsnNode(IF_ICMPGE, lRet));

        il.add(lAlloc);
        il.add(frameNew(new Object[] { INTEGER, "[I" }, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 0));
        il.add(new IntInsnNode(SIPUSH, 256));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(II)I", false));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new IntInsnNode(NEWARRAY, T_INT));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new LdcInsnNode(65536));
        il.add(new JumpInsnNode(IF_ICMPGT, lRet));
        il.add(new FieldInsnNode(GETSTATIC, FDS, "oalgo$w9YBufTl", "L" + TL + ";"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "set", "(Ljava/lang/Object;)V", false));

        il.add(lRet);
        il.add(frameNew(new Object[] { INTEGER, "[I" }, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));
        return m;
    }

    static MethodNode buildFdsBorrowMergeOut() {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$borrowMergeOut", "(I)[J", null, null);
        InsnList il = m.instructions;
        LabelNode lAlloc = new LabelNode();
        LabelNode lRet = new LabelNode();
        il.add(new FieldInsnNode(GETSTATIC, FDS, "oalgo$w9MergeOutTl", "L" + TL + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "[J"));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lAlloc));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new VarInsnNode(ILOAD, 0));
        il.add(new JumpInsnNode(IF_ICMPGE, lRet));

        il.add(lAlloc);
        il.add(frameNew(new Object[] { INTEGER, "[J" }, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 0));
        il.add(new IntInsnNode(SIPUSH, 128));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(II)I", false));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new IntInsnNode(NEWARRAY, T_LONG));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new LdcInsnNode(16384));
        il.add(new JumpInsnNode(IF_ICMPGT, lRet));
        il.add(new FieldInsnNode(GETSTATIC, FDS, "oalgo$w9MergeOutTl", "L" + TL + ";"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "set", "(Ljava/lang/Object;)V", false));

        il.add(lRet);
        il.add(frameNew(new Object[] { INTEGER, "[J" }, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));
        return m;
    }

    // private static int oalgo$sampleChildColumn(long[] arr, int idx, int midY, int[] state, int colSlot)
    static MethodNode buildFdsSampleChildColumn() {
        MethodNode m = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$sampleChildColumn", "([JII[II)I", null, null
        );
        InsnList il = m.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lCheckIn = new LabelNode();
        LabelNode lBreak = new LabelNode();

        Object[] base = new Object[] { "[J", INTEGER, INTEGER, "[I", INTEGER };
        // Locals: 5=bY, 6=tY, 7=dp(LONG)
        il.add(lLoop);
        il.add(frameNew(base, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IFLT, lBreak));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(LALOAD));
        il.add(new VarInsnNode(LSTORE, 7));

        il.add(new VarInsnNode(LLOAD, 7));
        il.add(new IntInsnNode(BIPUSH, 44));
        il.add(new InsnNode(LSHR));
        il.add(new LdcInsnNode(4095L));
        il.add(new InsnNode(LAND));
        il.add(new InsnNode(L2I));
        il.add(new VarInsnNode(ISTORE, 5)); // bY

        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(LLOAD, 7));
        il.add(new IntInsnNode(BIPUSH, 32));
        il.add(new InsnNode(LSHR));
        il.add(new LdcInsnNode(4095L));
        il.add(new InsnNode(LAND));
        il.add(new InsnNode(L2I));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 6)); // tY

        il.add(new VarInsnNode(ILOAD, 2)); // midY
        il.add(new VarInsnNode(ILOAD, 6)); // tY
        il.add(new JumpInsnNode(IF_ICMPLT, lCheckIn));
        il.add(new IincInsnNode(1, -1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lCheckIn);
        il.add(frameNew(concat(base, INTEGER, INTEGER, LONG), new Object[0]));
        il.add(new VarInsnNode(ILOAD, 2)); // midY
        il.add(new VarInsnNode(ILOAD, 5)); // bY
        il.add(new JumpInsnNode(IF_ICMPLT, lBreak));

        // state[4 + colSlot] = id
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(LLOAD, 7));
        il.add(new LdcInsnNode(0x7FFFFFFFL));
        il.add(new InsnNode(LAND));
        il.add(new InsnNode(L2I));
        il.add(new InsnNode(IASTORE));

        // state[8 + colSlot] = blockLight
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new IntInsnNode(BIPUSH, 8));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(LLOAD, 7));
        il.add(new IntInsnNode(BIPUSH, 60));
        il.add(new InsnNode(LSHR));
        il.add(new LdcInsnNode(15L));
        il.add(new InsnNode(LAND));
        il.add(new InsnNode(L2I));
        il.add(new InsnNode(IASTORE));

        // state[12 + colSlot] = skyLight
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new IntInsnNode(BIPUSH, 12));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(LLOAD, 7));
        il.add(new IntInsnNode(BIPUSH, 56));
        il.add(new InsnNode(LSHR));
        il.add(new LdcInsnNode(15L));
        il.add(new InsnNode(LAND));
        il.add(new InsnNode(L2I));
        il.add(new InsnNode(IASTORE));

        il.add(lBreak);
        il.add(frameNew(base, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(IRETURN));
        return m;
    }

    // private static int oalgo$determineMostCommonFromState(int[] state, boolean[] isAirById, int mapSize, FullDataPointIdMap mapping)
    static MethodNode buildFdsDetermineMostCommonFromState() {
        MethodNode m = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$determineMostCommonFromState",
            "([I[ZIL" + ID_MAP + ";)I",
            null,
            null
        );
        InsnList il = m.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();
        LabelNode lFallbackAir = new LabelNode();
        LabelNode lNotAir = new LabelNode();
        LabelNode lChk1 = new LabelNode();
        LabelNode lChk2 = new LabelNode();
        LabelNode lChk3 = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lRet1 = new LabelNode();
        LabelNode lRet2 = new LabelNode();
        LabelNode lRet3 = new LabelNode();

        // Locals: 0=state, 1=isAir, 2=mapSize, 3=mapping
        // 4=v0, 5=c0, 6=v1, 7=c1, 8=v2, 9=c2, 10=v3, 11=c3, 12=i, 13=id
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new InsnNode(ICONST_4)); il.add(new InsnNode(IALOAD)); il.add(new VarInsnNode(ISTORE, 4));
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 5));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new InsnNode(ICONST_5)); il.add(new InsnNode(IALOAD)); il.add(new VarInsnNode(ISTORE, 6));
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 7));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new IntInsnNode(BIPUSH, 6)); il.add(new InsnNode(IALOAD)); il.add(new VarInsnNode(ISTORE, 8));
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 9));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new IntInsnNode(BIPUSH, 7)); il.add(new InsnNode(IALOAD)); il.add(new VarInsnNode(ISTORE, 10));
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 11));
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 12));

        Object[] fLoop = new Object[] {
            "[I", "[Z", INTEGER, ID_MAP,
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        };
        Object[] fWithId = concat(fLoop, INTEGER);

        il.add(lLoop);
        il.add(frameNew(fLoop, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new InsnNode(ICONST_4));
        il.add(new JumpInsnNode(IF_ICMPGE, lLoopEnd));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(IADD));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ISTORE, 13)); // id

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lFallbackAir));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new JumpInsnNode(IFLT, lFallbackAir));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IF_ICMPGE, lFallbackAir));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new InsnNode(BALOAD));
        il.add(new JumpInsnNode(IFNE, lNext));
        il.add(new JumpInsnNode(GOTO, lNotAir));

        il.add(lFallbackAir);
        il.add(frameNew(fWithId, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lNotAir));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ID_MAP, "getBlockStateWrapper", "(I)L" + BLOCK_STATE + ";", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, BLOCK_STATE, "isAir", "()Z", true));
        il.add(new JumpInsnNode(IFNE, lNext));

        il.add(lNotAir);
        il.add(frameNew(fWithId, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPNE, lChk1));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(GOTO, lNext));

        il.add(lChk1);
        il.add(frameNew(fWithId, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new JumpInsnNode(IF_ICMPNE, lChk2));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(GOTO, lNext));

        il.add(lChk2);
        il.add(frameNew(fWithId, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new JumpInsnNode(IF_ICMPNE, lChk3));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lNext));

        il.add(lChk3);
        il.add(frameNew(fWithId, new Object[0]));
        il.add(new IincInsnNode(11, 1));

        il.add(lNext);
        il.add(frameNew(fLoop, new Object[0]));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lLoopEnd);
        il.add(frameNew(fLoop, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(II)I", false));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(II)I", false));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(II)I", false));
        il.add(new VarInsnNode(ISTORE, 12)); // max

        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPNE, lRet1));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(IRETURN));

        il.add(lRet1);
        il.add(frameNew(fLoop, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new JumpInsnNode(IF_ICMPNE, lRet2));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new InsnNode(IRETURN));

        il.add(lRet2);
        il.add(frameNew(fLoop, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new JumpInsnNode(IF_ICMPNE, lRet3));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new InsnNode(IRETURN));

        il.add(lRet3);
        il.add(frameNew(fLoop, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(IRETURN));
        return m;
    }

    // private static int oalgo$determineAvgFromState(int[] state, int valOff, int targetId)
    static MethodNode buildFdsDetermineAvgFromState() {
        MethodNode m = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$determineAvgFromState", "([III)I", null, null
        );
        InsnList il = m.instructions;
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lEnd = new LabelNode(), lDiv = new LabelNode();

        // 0=state, 1=valOff, 2=targetId, 3=sum, 4=cnt, 5=i
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 3));
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 4));
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 5));

        Object[] f = new Object[] { "[I", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER };
        il.add(lLoop);
        il.add(frameNew(f, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ICONST_4));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(IADD));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IF_ICMPNE, lNext));

        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(IADD));
        il.add(new InsnNode(IALOAD));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(new IincInsnNode(4, 1));

        il.add(lNext);
        il.add(frameNew(f, new Object[0]));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lEnd);
        il.add(frameNew(f, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IFNE, lDiv));

        // Average all 4
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new VarInsnNode(ILOAD, 1)); il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new VarInsnNode(ILOAD, 1)); il.add(new InsnNode(ICONST_1)); il.add(new InsnNode(IADD)); il.add(new InsnNode(IALOAD)); il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new VarInsnNode(ILOAD, 1)); il.add(new InsnNode(ICONST_2)); il.add(new InsnNode(IADD)); il.add(new InsnNode(IALOAD)); il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new VarInsnNode(ILOAD, 1)); il.add(new InsnNode(ICONST_3)); il.add(new InsnNode(IADD)); il.add(new InsnNode(IALOAD)); il.add(new InsnNode(IADD));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(IDIV));
        il.add(new InsnNode(IRETURN));

        il.add(lDiv);
        il.add(frameNew(f, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(IDIV));
        il.add(new InsnNode(IRETURN));
        return m;
    }

    // private static long[] oalgo$mergeTwoByTwoIntoBuf(
    //     FullDataSourceV2 input, int baseX, int baseZ, boolean[] isAirById, int mapSize, int[] state)
    // Writes merged datapoints in top-down order into returned long[] and stores outLen into state[0].
    static MethodNode buildFdsMergeTwoByTwoIntoBuf() {
        MethodNode m = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$mergeTwoByTwoIntoBuf",
            "(L" + FDS + ";II[ZI[I)[J",
            null,
            null
        );
        InsnList il = m.instructions;

        // Params: 0=input, 1=baseX, 2=baseZ, 3=isAir, 4=mapSize, 5=state
        // Locals (all single-slot, longs at slots 34..37):
        // 6=a0([J), 7=l0(I), 8=a1([J), 9=l1(I), 10=a2([J), 11=l2(I), 12=a3([J), 13=l3(I)
        // 14=yBuf([I), 15=yCount(I), 16=unique(I), 17=outBuf([J), 18=outLen(I)
        // 19=idx0, 20=idx1, 21=idx2, 22=idx3
        // 23=lastId, 24=lastBl, 25=lastSl, 26=lastBottomY, 27=lastHeight
        // 28=k, 29=sliceBottomY, 30=sliceHeight, 31=midY, 32=sliceId, 33=sliceBl, 34=sliceSl
        // 35=dp(LONG), 37=tmp(LONG)
        Object[] params = new Object[] { FDS, INTEGER, INTEGER, "[Z", INTEGER, "[I" };

        // Load 4 child columns from input.dataPoints in exact (baseX,baseZ), (baseX,baseZ+1), (baseX+1,baseZ), (baseX+1,baseZ+1) order
        // Using slots 14..18 temporarily for dataPoints and col refs, then overwrite cleanly
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDS, "dataPoints", "[L" + LONG_LIST + ";"));
        il.add(new VarInsnNode(ASTORE, 14)); // temporary dpArr

        int[][] offsets = new int[][] { { 0, 0, 6, 7 }, { 0, 1, 8, 9 }, { 1, 0, 10, 11 }, { 1, 1, 12, 13 } };
        Object[] curFrame = new Object[15];
        System.arraycopy(params, 0, curFrame, 0, 6);
        for (int s = 6; s < 14; s++) curFrame[s] = TOP;
        curFrame[14] = "[L" + LONG_LIST + ";";

        for (int c = 0; c < 4; c++) {
            int dx = offsets[c][0], dz = offsets[c][1], aSlot = offsets[c][2], lSlot = offsets[c][3];
            LabelNode lNull = new LabelNode(), lValOk = new LabelNode(), lDoneCol = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 1));
            if (dx != 0) { il.add(new InsnNode(ICONST_1)); il.add(new InsnNode(IADD)); }
            il.add(new VarInsnNode(ILOAD, 2));
            if (dz != 0) { il.add(new InsnNode(ICONST_1)); il.add(new InsnNode(IADD)); }
            il.add(new MethodInsnNode(INVOKESTATIC, FDS, "relativePosToIndex", "(II)I", false));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 15)); // col

            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new JumpInsnNode(IFNULL, lNull));

            il.add(new FieldInsnNode(GETSTATIC, FDS, "RUN_DATA_ORDER_VALIDATION", "Z"));
            il.add(new JumpInsnNode(IFEQ, lValOk));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKESTATIC, FDS, "throwIfDataColumnInWrongOrder", "(JL" + LONG_LIST + ";)V", false));

            il.add(lValOk);
            il.add(frameNew(concat(curFrame, LONG_LIST), new Object[0]));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, lSlot));
            il.add(new VarInsnNode(ILOAD, lSlot));
            il.add(new JumpInsnNode(IFLE, lNull));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            il.add(new VarInsnNode(ASTORE, aSlot));
            il.add(new JumpInsnNode(GOTO, lDoneCol));

            il.add(lNull);
            il.add(frameNew(concat(curFrame, LONG_LIST), new Object[0]));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, aSlot));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, lSlot));

            curFrame[aSlot] = "[J";
            curFrame[lSlot] = INTEGER;
            il.add(lDoneCol);
            il.add(frameNew(curFrame, new Object[0]));
        }

        // totalEntries = l0 + l1 + l2 + l3
        LabelNode lNonEmpty = new LabelNode();
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 15)); // totalEntries
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new JumpInsnNode(IFGT, lNonEmpty));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IASTORE));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "oalgo$borrowMergeOut", "(I)[J", false));
        il.add(new InsnNode(ARETURN));

        Object[] fCols = new Object[] {
            FDS, INTEGER, INTEGER, "[Z", INTEGER, "[I",
            "[J", INTEGER, "[J", INTEGER, "[J", INTEGER, "[J", INTEGER
        };
        il.add(lNonEmpty);
        il.add(frameNew(concat(fCols, "[L" + LONG_LIST + ";", INTEGER), new Object[0]));

        // yBuf = oalgo$borrowYBuf(totalEntries * 2)
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISHL));
        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "oalgo$borrowYBuf", "(I)[I", false));
        il.add(new VarInsnNode(ASTORE, 14)); // yBuf
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 15)); // yCount = 0

        // Collect all bottomY and topY from a0..a3 into yBuf
        for (int c = 0; c < 4; c++) {
            int aSlot = offsets[c][2], lSlot = offsets[c][3];
            LabelNode lLp = new LabelNode(), lEnd = new LabelNode();
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 16)); // i = 0
            il.add(lLp);
            il.add(frameNew(concat(fCols, "[I", INTEGER, INTEGER), new Object[0]));
            il.add(new VarInsnNode(ILOAD, 16));
            il.add(new VarInsnNode(ILOAD, lSlot));
            il.add(new JumpInsnNode(IF_ICMPGE, lEnd));

            il.add(new VarInsnNode(ALOAD, aSlot));
            il.add(new VarInsnNode(ILOAD, 16));
            il.add(new InsnNode(LALOAD));
            il.add(new VarInsnNode(LSTORE, 35)); // dp

            il.add(new VarInsnNode(LLOAD, 35));
            il.add(new IntInsnNode(BIPUSH, 44));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(4095L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, 19)); // bottomY

            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new IincInsnNode(15, 1));
            il.add(new VarInsnNode(ILOAD, 19));
            il.add(new InsnNode(IASTORE));

            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new IincInsnNode(15, 1));
            il.add(new VarInsnNode(ILOAD, 19));
            il.add(new VarInsnNode(LLOAD, 35));
            il.add(new IntInsnNode(BIPUSH, 32));
            il.add(new InsnNode(LSHR));
            il.add(new LdcInsnNode(4095L));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(L2I));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(IASTORE));

            il.add(new IincInsnNode(16, 1));
            il.add(new JumpInsnNode(GOTO, lLp));
            il.add(lEnd);
            il.add(frameNew(concat(fCols, "[I", INTEGER, INTEGER), new Object[0]));
        }

        // Primitive Arrays.sort(yBuf, 0, yCount) -- ZERO boxing!
        il.add(new VarInsnNode(ALOAD, 14));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new MethodInsnNode(INVOKESTATIC, ARRAYS, "sort", "([III)V", false));

        // Linear O(K) in-place deduplication
        {
            LabelNode lDedup = new LabelNode(), lDedupNext = new LabelNode(), lDedupEnd = new LabelNode();
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 16)); // unique = 1
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ISTORE, 19)); // prevY = yBuf[0]
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 20)); // i = 1

            Object[] fDedup = concat(fCols, "[I", INTEGER, INTEGER, TOP, TOP, INTEGER, INTEGER);
            il.add(lDedup);
            il.add(frameNew(fDedup, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 20));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new JumpInsnNode(IF_ICMPGE, lDedupEnd));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 20));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ISTORE, 21)); // cur
            il.add(new VarInsnNode(ILOAD, 21));
            il.add(new VarInsnNode(ILOAD, 19));
            il.add(new JumpInsnNode(IF_ICMPEQ, lDedupNext));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 16));
            il.add(new IincInsnNode(16, 1));
            il.add(new VarInsnNode(ILOAD, 21));
            il.add(new InsnNode(IASTORE));
            il.add(new VarInsnNode(ILOAD, 21));
            il.add(new VarInsnNode(ISTORE, 19));
            il.add(lDedupNext);
            il.add(frameNew(fDedup, new Object[0]));
            il.add(new IincInsnNode(20, 1));
            il.add(new JumpInsnNode(GOTO, lDedup));
            il.add(lDedupEnd);
            il.add(frameNew(fDedup, new Object[0]));
        }

        // Borrow outBuf of at least unique slots
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "oalgo$borrowMergeOut", "(I)[J", false));
        il.add(new VarInsnNode(ASTORE, 17)); // outBuf
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 18)); // outLen = 0

        // Cursors idx0..idx3 = l0-1 .. l3-1
        il.add(new VarInsnNode(ILOAD, 7)); il.add(new InsnNode(ICONST_1)); il.add(new InsnNode(ISUB)); il.add(new VarInsnNode(ISTORE, 19));
        il.add(new VarInsnNode(ILOAD, 9)); il.add(new InsnNode(ICONST_1)); il.add(new InsnNode(ISUB)); il.add(new VarInsnNode(ISTORE, 20));
        il.add(new VarInsnNode(ILOAD, 11)); il.add(new InsnNode(ICONST_1)); il.add(new InsnNode(ISUB)); il.add(new VarInsnNode(ISTORE, 21));
        il.add(new VarInsnNode(ILOAD, 13)); il.add(new InsnNode(ICONST_1)); il.add(new InsnNode(ISUB)); il.add(new VarInsnNode(ISTORE, 22));

        // Run state: 23=lastId, 24=lastBl, 25=lastSl, 26=lastBottomY, 27=lastHeight, 28=k
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 23));
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 24));
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 25));
        il.add(new VarInsnNode(ALOAD, 14)); il.add(new InsnNode(ICONST_0)); il.add(new InsnNode(IALOAD)); il.add(new VarInsnNode(ISTORE, 26));
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 27));
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 28));

        Object[] fMain = concat(fCols,
            "[I", INTEGER, INTEGER, "[J", INTEGER,
            INTEGER, INTEGER, INTEGER, INTEGER,
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER);
        Object[] fSlice = concat(fMain, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER);

        LabelNode lK = new LabelNode(), lKEnd = new LabelNode(), lKNext = new LabelNode();
        LabelNode lHaveRun = new LabelNode(), lEmitTryStart = new LabelNode(), lEmitTryEnd = new LabelNode(), lEmitCatch = new LabelNode();
        LabelNode lResetRun = new LabelNode(), lSameRun = new LabelNode();

        il.add(lK);
        il.add(frameNew(fMain, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 28));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new JumpInsnNode(IF_ICMPGE, lKEnd));

        il.add(new VarInsnNode(ALOAD, 14));
        il.add(new VarInsnNode(ILOAD, 28));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ISTORE, 29)); // sliceBottomY

        il.add(new VarInsnNode(ALOAD, 14));
        il.add(new VarInsnNode(ILOAD, 28));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ILOAD, 29));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 30)); // sliceHeight

        il.add(new VarInsnNode(ILOAD, 29));
        il.add(new VarInsnNode(ILOAD, 30));
        il.add(new InsnNode(ICONST_2));
        il.add(new InsnNode(IDIV));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 31)); // midY

        // Zero state[4..15]
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(ICONST_4));
        il.add(new IntInsnNode(BIPUSH, 16));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESTATIC, ARRAYS, "fill", "([IIII)V", false));

        // Sample 4 child columns
        int[][] sampleSpecs = new int[][] { { 6, 19, 0 }, { 8, 20, 1 }, { 10, 21, 2 }, { 12, 22, 3 } };
        Object[] fMid = concat(fMain, INTEGER, INTEGER, INTEGER);
        for (int[] sp : sampleSpecs) {
            LabelNode lSkip = new LabelNode();
            il.add(new VarInsnNode(ILOAD, sp[1]));
            il.add(new JumpInsnNode(IFLT, lSkip));
            il.add(new VarInsnNode(ALOAD, sp[0]));
            il.add(new VarInsnNode(ILOAD, sp[1]));
            il.add(new VarInsnNode(ILOAD, 31));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new IntInsnNode(BIPUSH, sp[2]));
            il.add(new MethodInsnNode(INVOKESTATIC, FDS, "oalgo$sampleChildColumn", "([JII[II)I", false));
            il.add(new VarInsnNode(ISTORE, sp[1]));
            il.add(lSkip);
            il.add(frameNew(fMid, new Object[0]));
        }

        // sliceId, sliceBl, sliceSl
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDS, "mapping", "L" + ID_MAP + ";"));
        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "oalgo$determineMostCommonFromState", "([I[ZIL" + ID_MAP + ";)I", false));
        il.add(new VarInsnNode(ISTORE, 32));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new IntInsnNode(BIPUSH, 8));
        il.add(new VarInsnNode(ILOAD, 32));
        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "oalgo$determineAvgFromState", "([III)I", false));
        il.add(new InsnNode(I2B));
        il.add(new VarInsnNode(ISTORE, 33));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new IntInsnNode(BIPUSH, 12));
        il.add(new VarInsnNode(ILOAD, 32));
        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "oalgo$determineAvgFromState", "([III)I", false));
        il.add(new InsnNode(I2B));
        il.add(new VarInsnNode(ISTORE, 34));

        // Run merge
        il.add(new VarInsnNode(ILOAD, 27));
        il.add(new JumpInsnNode(IFNE, lHaveRun));
        il.add(new VarInsnNode(ILOAD, 32)); il.add(new VarInsnNode(ISTORE, 23));
        il.add(new VarInsnNode(ILOAD, 33)); il.add(new VarInsnNode(ISTORE, 24));
        il.add(new VarInsnNode(ILOAD, 34)); il.add(new VarInsnNode(ISTORE, 25));
        il.add(new VarInsnNode(ILOAD, 29)); il.add(new VarInsnNode(ISTORE, 26));
        il.add(new VarInsnNode(ILOAD, 30)); il.add(new VarInsnNode(ISTORE, 27));
        il.add(new JumpInsnNode(GOTO, lKNext));

        il.add(lHaveRun);
        il.add(frameNew(fSlice, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 32));
        il.add(new VarInsnNode(ILOAD, 23));
        il.add(new JumpInsnNode(IF_ICMPNE, lEmitTryStart));
        il.add(new VarInsnNode(ILOAD, 33));
        il.add(new VarInsnNode(ILOAD, 24));
        il.add(new JumpInsnNode(IF_ICMPNE, lEmitTryStart));
        il.add(new VarInsnNode(ILOAD, 34));
        il.add(new VarInsnNode(ILOAD, 25));
        il.add(new JumpInsnNode(IF_ICMPEQ, lSameRun));

        il.add(lEmitTryStart);
        il.add(frameNew(fSlice, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 23));
        il.add(new VarInsnNode(ILOAD, 27));
        il.add(new VarInsnNode(ILOAD, 26));
        il.add(new VarInsnNode(ILOAD, 24));
        il.add(new VarInsnNode(ILOAD, 25));
        il.add(new MethodInsnNode(INVOKESTATIC, DP_UTIL, "encode", "(IIIBB)J", false));
        il.add(new VarInsnNode(LSTORE, 35));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new IincInsnNode(18, 1));
        il.add(new VarInsnNode(LLOAD, 35));
        il.add(new InsnNode(LASTORE));
        il.add(lEmitTryEnd);
        il.add(new JumpInsnNode(GOTO, lResetRun));

        il.add(lEmitCatch);
        il.add(frameNew(fSlice, new Object[] { CORRUPT_EX }));
        il.add(new InsnNode(POP));
        emitLogCorruptDatapoint(il, 0, 1, 2, 23, 27, 26, 24, 25);

        il.add(lResetRun);
        il.add(frameNew(fSlice, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 32)); il.add(new VarInsnNode(ISTORE, 23));
        il.add(new VarInsnNode(ILOAD, 33)); il.add(new VarInsnNode(ISTORE, 24));
        il.add(new VarInsnNode(ILOAD, 34)); il.add(new VarInsnNode(ISTORE, 25));
        il.add(new VarInsnNode(ILOAD, 29)); il.add(new VarInsnNode(ISTORE, 26));
        il.add(new VarInsnNode(ILOAD, 30)); il.add(new VarInsnNode(ISTORE, 27));
        il.add(new JumpInsnNode(GOTO, lKNext));

        il.add(lSameRun);
        il.add(frameNew(fSlice, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 27));
        il.add(new VarInsnNode(ILOAD, 30));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 27));

        il.add(lKNext);
        il.add(frameNew(fMain, new Object[0]));
        il.add(new IincInsnNode(28, 1));
        il.add(new JumpInsnNode(GOTO, lK));

        // Flush final run
        LabelNode lFinalTryStart = new LabelNode(), lFinalTryEnd = new LabelNode(), lFinalCatch = new LabelNode();
        LabelNode lAfterFinal = new LabelNode();
        il.add(lKEnd);
        il.add(frameNew(fMain, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 27));
        il.add(new JumpInsnNode(IFLE, lAfterFinal));

        il.add(lFinalTryStart);
        il.add(new VarInsnNode(ILOAD, 23));
        il.add(new VarInsnNode(ILOAD, 27));
        il.add(new VarInsnNode(ILOAD, 26));
        il.add(new VarInsnNode(ILOAD, 24));
        il.add(new VarInsnNode(ILOAD, 25));
        il.add(new MethodInsnNode(INVOKESTATIC, DP_UTIL, "encode", "(IIIBB)J", false));
        il.add(new VarInsnNode(LSTORE, 35));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new IincInsnNode(18, 1));
        il.add(new VarInsnNode(LLOAD, 35));
        il.add(new InsnNode(LASTORE));
        il.add(lFinalTryEnd);
        il.add(new JumpInsnNode(GOTO, lAfterFinal));

        il.add(lFinalCatch);
        il.add(frameNew(fMain, new Object[] { CORRUPT_EX }));
        il.add(new InsnNode(POP));
        emitLogCorruptDatapoint(il, 0, 1, 2, 23, 27, 26, 24, 25);

        // Reverse in-place if outLen >= 2 && getBottomY(out[0]) < getBottomY(out[outLen - 1])
        LabelNode lRevLoop = new LabelNode(), lDoneRev = new LabelNode();
        il.add(lAfterFinal);
        il.add(frameNew(fMain, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new InsnNode(ICONST_2));
        il.add(new JumpInsnNode(IF_ICMPLT, lDoneRev));

        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(LALOAD));
        il.add(new IntInsnNode(BIPUSH, 44));
        il.add(new InsnNode(LSHR));
        il.add(new LdcInsnNode(4095L));
        il.add(new InsnNode(LAND));
        il.add(new InsnNode(L2I));

        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new InsnNode(LALOAD));
        il.add(new IntInsnNode(BIPUSH, 44));
        il.add(new InsnNode(LSHR));
        il.add(new LdcInsnNode(4095L));
        il.add(new InsnNode(LAND));
        il.add(new InsnNode(L2I));
        il.add(new JumpInsnNode(IF_ICMPGE, lDoneRev));

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 29)); // lo = 0
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 30)); // hi = outLen - 1

        il.add(lRevLoop);
        il.add(frameNew(concat(fMain, INTEGER, INTEGER), new Object[0]));
        il.add(new VarInsnNode(ILOAD, 29));
        il.add(new VarInsnNode(ILOAD, 30));
        il.add(new JumpInsnNode(IF_ICMPGE, lDoneRev));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ILOAD, 29));
        il.add(new InsnNode(LALOAD));
        il.add(new VarInsnNode(LSTORE, 35));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ILOAD, 29));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ILOAD, 30));
        il.add(new InsnNode(LALOAD));
        il.add(new InsnNode(LASTORE));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ILOAD, 30));
        il.add(new VarInsnNode(LLOAD, 35));
        il.add(new InsnNode(LASTORE));
        il.add(new IincInsnNode(29, 1));
        il.add(new IincInsnNode(30, -1));
        il.add(new JumpInsnNode(GOTO, lRevLoop));

        il.add(lDoneRev);
        il.add(frameNew(fMain, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new InsnNode(IASTORE));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new InsnNode(ARETURN));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lEmitTryStart, lEmitTryEnd, lEmitCatch, CORRUPT_EX));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lFinalTryStart, lFinalTryEnd, lFinalCatch, CORRUPT_EX));
        return m;
    }

    static void emitLogCorruptDatapoint(
            InsnList il, int inputVar, int bxVar, int bzVar,
            int idVar, int hVar, int minYVar, int blVar, int slVar) {
        il.add(new FieldInsnNode(GETSTATIC, FDS, "LOGGER", "L" + DH_LOGGER + ";"));
        il.add(new TypeInsnNode(NEW, SB));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
        il.add(new LdcInsnNode("Skipping corrupt datapoint for pos ["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ALOAD, inputVar));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "toString", "(J)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("] at relative position ["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ILOAD, bxVar));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode(","));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ILOAD, bzVar));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("] with data: ID["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ILOAD, idVar));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("], Height["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ILOAD, hVar));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("], minY["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ILOAD, minYVar));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("], lastBlockLight["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ILOAD, blVar));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("], lastSkyLight["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ILOAD, slVar));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("]."));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, OBJ));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_LOGGER, "warn", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
    }

    // Surgical edit in FullDataSourceV2.updateFromDataSource:
    // ONLY replace the 64x64 FullDataOcclusionCuller.cullHiddenDatapointsInColumn loop with oalgo$cullAllColumns(this).
    // Preserves oalgo$mergeRegenerateLeaf and everything else 100%!
    static void patchFdsUpdateFromDataSource(MethodNode m) {
        // Verify patch_w5 anchor call exists
        boolean hasMergeRegen = false;
        MethodInsnNode cullCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (FDS.equals(mi.owner) && "oalgo$mergeRegenerateLeaf".equals(mi.name)) {
                    hasMergeRegen = true;
                }
                if (CULLER.equals(mi.owner) && "cullHiddenDatapointsInColumn".equals(mi.name)) {
                    cullCall = mi;
                }
            }
        }
        if (!hasMergeRegen) {
            throw new IllegalStateException("Missing prior anchor oalgo$mergeRegenerateLeaf in FullDataSourceV2.updateFromDataSource");
        }
        if (cullCall == null) {
            throw new IllegalStateException("Missing cullHiddenDatapointsInColumn call in FullDataSourceV2.updateFromDataSource");
        }

        // Walk backward from cullCall to find `IFEQ <afterLoop>` guarding the occlusion block
        JumpInsnNode guardJump = null;
        for (AbstractInsnNode p = cullCall.getPrevious(); p != null; p = p.getPrevious()) {
            if (p instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ) {
                AbstractInsnNode prev = prevReal(p);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == 7) {
                    guardJump = ji;
                    break;
                }
            }
        }
        if (guardJump == null) {
            throw new IllegalStateException("Could not locate occlusion guard IFEQ in FullDataSourceV2.updateFromDataSource");
        }
        LabelNode afterLoop = guardJump.label;

        // Remove all instructions strictly between guardJump and afterLoop
        AbstractInsnNode cur = guardJump.getNext();
        while (cur != null && cur != afterLoop) {
            AbstractInsnNode next = cur.getNext();
            m.instructions.remove(cur);
            cur = next;
        }
        if (cur != afterLoop) {
            throw new IllegalStateException("afterLoop label not found after guardJump in updateFromDataSource");
        }

        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(ALOAD, 0));
        repl.add(new MethodInsnNode(INVOKESTATIC, CULLER, "oalgo$cullAllColumns", "(L" + FDS + ";)V", false));
        m.instructions.insert(guardJump, repl);
    }

    static void rewriteFdsRemapDataColumn(MethodNode m) {
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lLoop = new LabelNode(), lRet = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDS, "dataPoints", "[L" + LONG_LIST + ";"));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IFLE, lRet));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 6));

        Object[] f = new Object[] { FDS, INTEGER, "[I", LONG_LIST, INTEGER, "[J", INTEGER };
        il.add(lLoop);
        il.add(frameNew(f, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGE, lRet));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new InsnNode(LALOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, DP_UTIL, "remap", "([IJ)J", false));
        il.add(new InsnNode(LASTORE));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lRet);
        il.add(frameNew(new Object[] { FDS, INTEGER, "[I", LONG_LIST, INTEGER }, new Object[0]));
        il.add(new InsnNode(RETURN));
    }

    static void rewriteFdsUpdateFromSameDetailLevel(MethodNode m) {
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lDetailOk = new LabelNode();
        LabelNode lIdxLoop = new LabelNode(), lIdxNext = new LabelNode(), lIdxEnd = new LabelNode();
        LabelNode lNotDownsampled = new LabelNode(), lChkShould = new LabelNode();
        LabelNode lDstNotNull = new LabelNode(), lDoCmp = new LabelNode(), lCmpLoop = new LabelNode();
        LabelNode lAfterCmp = new LabelNode(), lCopyLoop = new LabelNode(), lCopyEnd = new LabelNode();
        LabelNode lSkipVal = new LabelNode();

        // Detail check
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B", false));
        il.add(new JumpInsnNode(IF_ICMPEQ, lDetailOk));

        il.add(new TypeInsnNode(NEW, IAE));
        il.add(new InsnNode(DUP));
        il.add(new TypeInsnNode(NEW, SB));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
        il.add(new LdcInsnNode("Both data sources must have the same detail level. Expected ["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("], received ["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("]."));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, IAE, "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(ATHROW));

        il.add(lDetailOk);
        il.add(frameNew(new Object[] { FDS, FDS, "[I" }, new Object[0]));

        // Hoist arrays & enum bytes:
        // 3=changed, 4=thisDp, 5=inDp, 6=thisGen, 7=inGen, 8=thisComp, 9=inComp, 10=dsStep, 11=emptyStep, 12=idx
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 3));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new FieldInsnNode(GETFIELD, FDS, "dataPoints", "[L" + LONG_LIST + ";")); il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 1)); il.add(new FieldInsnNode(GETFIELD, FDS, "dataPoints", "[L" + LONG_LIST + ";")); il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new FieldInsnNode(GETFIELD, FDS, "columnGenerationSteps", "L" + BYTE_LIST + ";")); il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_LIST, "elements", "()[B", false)); il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 1)); il.add(new FieldInsnNode(GETFIELD, FDS, "columnGenerationSteps", "L" + BYTE_LIST + ";")); il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_LIST, "elements", "()[B", false)); il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new FieldInsnNode(GETFIELD, FDS, "columnWorldCompressionMode", "L" + BYTE_LIST + ";")); il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_LIST, "elements", "()[B", false)); il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 1)); il.add(new FieldInsnNode(GETFIELD, FDS, "columnWorldCompressionMode", "L" + BYTE_LIST + ";")); il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_LIST, "elements", "()[B", false)); il.add(new VarInsnNode(ASTORE, 9));
        il.add(new FieldInsnNode(GETSTATIC, GEN_STEP, "DOWN_SAMPLED", "L" + GEN_STEP + ";")); il.add(new FieldInsnNode(GETFIELD, GEN_STEP, "value", "B")); il.add(new VarInsnNode(ISTORE, 10));
        il.add(new FieldInsnNode(GETSTATIC, GEN_STEP, "EMPTY", "L" + GEN_STEP + ";")); il.add(new FieldInsnNode(GETFIELD, GEN_STEP, "value", "B")); il.add(new VarInsnNode(ISTORE, 11));
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 12));

        Object[] fLoop = new Object[] {
            FDS, FDS, "[I", INTEGER,
            "[L" + LONG_LIST + ";", "[L" + LONG_LIST + ";",
            "[B", "[B", "[B", "[B",
            INTEGER, INTEGER, INTEGER
        };
        // Per-column slots: 13=srcCol, 14=thisStep, 15=inStep, 16=should, 17=dstCol, 18=srcLen, 19=srcArr, 20=dstArr, 21=k
        Object[] fStep = concat(fLoop, LONG_LIST, INTEGER, INTEGER, INTEGER);
        Object[] fCopy = concat(fStep, LONG_LIST, INTEGER, "[J", "[J", INTEGER);

        il.add(lIdxLoop);
        il.add(frameNew(fLoop, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new IntInsnNode(SIPUSH, 4096));
        il.add(new JumpInsnNode(IF_ICMPGE, lIdxEnd));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 13));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new JumpInsnNode(IFNULL, lIdxNext));

        il.add(new VarInsnNode(ALOAD, 6)); il.add(new VarInsnNode(ILOAD, 12)); il.add(new InsnNode(BALOAD)); il.add(new VarInsnNode(ISTORE, 14));
        il.add(new VarInsnNode(ALOAD, 7)); il.add(new VarInsnNode(ILOAD, 12)); il.add(new InsnNode(BALOAD)); il.add(new VarInsnNode(ISTORE, 15));
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 16));

        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new JumpInsnNode(IF_ICMPNE, lNotDownsampled));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new JumpInsnNode(IF_ICMPEQ, new LabelNode())); // replace cleanly below
        // Emit cleanly:
        il.remove(il.getLast()); // remove dummy jump
        LabelNode lSetTrue = new LabelNode();
        il.add(new JumpInsnNode(IF_ICMPEQ, lSetTrue));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new JumpInsnNode(IF_ICMPNE, lChkShould));
        il.add(lSetTrue);
        il.add(frameNew(fStep, new Object[0]));
        il.add(new InsnNode(ICONST_1)); il.add(new VarInsnNode(ISTORE, 16));
        il.add(new JumpInsnNode(GOTO, lChkShould));

        il.add(lNotDownsampled);
        il.add(frameNew(fStep, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new JumpInsnNode(IF_ICMPEQ, lChkShould));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new JumpInsnNode(IF_ICMPGT, lChkShould));
        il.add(new InsnNode(ICONST_1)); il.add(new VarInsnNode(ISTORE, 16));

        il.add(lChkShould);
        il.add(frameNew(fStep, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new JumpInsnNode(IFEQ, lIdxNext));

        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 17)); // dstCol
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 18)); // srcLen
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
        il.add(new VarInsnNode(ASTORE, 19)); // srcArr

        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new JumpInsnNode(IFNONNULL, lDstNotNull));
        il.add(new TypeInsnNode(NEW, LONG_LIST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new MethodInsnNode(INVOKESPECIAL, LONG_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 17));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(new JumpInsnNode(GOTO, lAfterCmp));

        il.add(lDstNotNull);
        il.add(frameNew(concat(fStep, LONG_LIST, INTEGER, "[J"), new Object[0]));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IFNE, lAfterCmp));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new JumpInsnNode(IF_ICMPEQ, lDoCmp));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(new JumpInsnNode(GOTO, lAfterCmp));

        il.add(lDoCmp);
        il.add(frameNew(concat(fStep, LONG_LIST, INTEGER, "[J"), new Object[0]));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
        il.add(new VarInsnNode(ASTORE, 20));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 21));

        il.add(lCmpLoop);
        il.add(frameNew(fCopy, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new JumpInsnNode(IF_ICMPGE, lAfterCmp));
        il.add(new VarInsnNode(ALOAD, 20));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new InsnNode(LALOAD));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new InsnNode(LALOAD));
        il.add(new InsnNode(LCMP));
        LabelNode lCmpEq = new LabelNode();
        il.add(new JumpInsnNode(IFEQ, lCmpEq));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(new JumpInsnNode(GOTO, lAfterCmp));
        il.add(lCmpEq);
        il.add(frameNew(fCopy, new Object[0]));
        il.add(new IincInsnNode(21, 1));
        il.add(new JumpInsnNode(GOTO, lCmpLoop));

        il.add(lAfterCmp);
        il.add(frameNew(concat(fStep, LONG_LIST, INTEGER, "[J"), new Object[0]));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "(I)V", false));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
        il.add(new VarInsnNode(ASTORE, 20));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 21));

        il.add(lCopyLoop);
        il.add(frameNew(fCopy, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new JumpInsnNode(IF_ICMPGE, lCopyEnd));
        il.add(new VarInsnNode(ALOAD, 20));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new InsnNode(LALOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, DP_UTIL, "remap", "([IJ)J", false));
        il.add(new InsnNode(LASTORE));
        il.add(new IincInsnNode(21, 1));
        il.add(new JumpInsnNode(GOTO, lCopyLoop));

        il.add(lCopyEnd);
        il.add(frameNew(fCopy, new Object[0]));
        il.add(new FieldInsnNode(GETSTATIC, FDS, "RUN_DATA_ORDER_VALIDATION", "Z"));
        il.add(new JumpInsnNode(IFEQ, lSkipVal));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "throwIfDataColumnInWrongOrder", "(JL" + LONG_LIST + ";)V", false));

        il.add(lSkipVal);
        il.add(frameNew(fCopy, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 6)); il.add(new VarInsnNode(ILOAD, 12)); il.add(new VarInsnNode(ILOAD, 15)); il.add(new InsnNode(BASTORE));
        il.add(new VarInsnNode(ALOAD, 8)); il.add(new VarInsnNode(ILOAD, 12)); il.add(new VarInsnNode(ALOAD, 9)); il.add(new VarInsnNode(ILOAD, 12)); il.add(new InsnNode(BALOAD)); il.add(new InsnNode(BASTORE));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new InsnNode(ICONST_0)); il.add(new FieldInsnNode(PUTFIELD, FDS, "isEmpty", "Z"));

        il.add(lIdxNext);
        il.add(frameNew(fLoop, new Object[0]));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(GOTO, lIdxLoop));

        il.add(lIdxEnd);
        il.add(frameNew(fLoop, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new InsnNode(IRETURN));
    }

    static void rewriteFdsUpdateFromOneBelowDetailLevel(MethodNode m) {
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lDetailOk = new LabelNode();
        LabelNode lXOff32 = new LabelNode(), lHaveXOff = new LabelNode();
        LabelNode lZOff32 = new LabelNode(), lHaveZOff = new LabelNode();
        LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
        LabelNode lZ = new LabelNode(), lZEnd = new LabelNode();
        LabelNode lDstNotNull = new LabelNode(), lDoCmp = new LabelNode(), lCmpLoop = new LabelNode(), lCmpEq = new LabelNode();
        LabelNode lAfterCmp = new LabelNode(), lRemapLoop = new LabelNode(), lRemapEnd = new LabelNode(), lSkipVal = new LabelNode();

        // Detail check
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B", false));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B", false));
        il.add(new JumpInsnNode(IF_ICMPEQ, lDetailOk));

        il.add(new TypeInsnNode(NEW, IAE));
        il.add(new InsnNode(DUP));
        il.add(new TypeInsnNode(NEW, SB));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
        il.add(new LdcInsnNode("Input data source must be exactly 1 detail level below this data source. Expected ["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B", false));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("], received ["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("]."));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, IAE, "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(ATHROW));

        il.add(lDetailOk);
        il.add(frameNew(new Object[] { FDS, FDS, "[I" }, new Object[0]));

        // xOffset -> slot 3, zOffset -> slot 4
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getX", "(J)I", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getChildByIndex", "(JI)J", false));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getX", "(J)I", false));
        il.add(new JumpInsnNode(IF_ICMPNE, lXOff32));
        il.add(new InsnNode(ICONST_0));
        il.add(new JumpInsnNode(GOTO, lHaveXOff));
        il.add(lXOff32);
        il.add(frameNew(new Object[] { FDS, FDS, "[I" }, new Object[0]));
        il.add(new IntInsnNode(BIPUSH, 32));
        il.add(lHaveXOff);
        il.add(frameNew(new Object[] { FDS, FDS, "[I" }, new Object[] { INTEGER }));
        il.add(new VarInsnNode(ISTORE, 3));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getZ", "(J)I", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getChildByIndex", "(JI)J", false));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getZ", "(J)I", false));
        il.add(new JumpInsnNode(IF_ICMPNE, lZOff32));
        il.add(new InsnNode(ICONST_0));
        il.add(new JumpInsnNode(GOTO, lHaveZOff));
        il.add(lZOff32);
        il.add(frameNew(new Object[] { FDS, FDS, "[I", INTEGER }, new Object[0]));
        il.add(new IntInsnNode(BIPUSH, 32));
        il.add(lHaveZOff);
        il.add(frameNew(new Object[] { FDS, FDS, "[I", INTEGER }, new Object[] { INTEGER }));
        il.add(new VarInsnNode(ISTORE, 4));

        // Precompute once per call:
        // 5=dataChanged, 6=isAir([Z), 7=inMapSize(I), 8=state([I),
        // 9=thisDp, 10=inGen([B), 11=thisGen([B), 12=inComp([B), 13=thisComp([B)
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 5));
        il.add(new VarInsnNode(ALOAD, 1)); il.add(new FieldInsnNode(GETFIELD, FDS, "mapping", "L" + ID_MAP + ";"));
        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "oalgo$buildIsAirTable", "(L" + ID_MAP + ";)[Z", false)); il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 1)); il.add(new FieldInsnNode(GETFIELD, FDS, "mapping", "L" + ID_MAP + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ID_MAP, "size", "()I", false)); il.add(new VarInsnNode(ISTORE, 7));
        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "oalgo$borrowQuadState", "()[I", false)); il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new FieldInsnNode(GETFIELD, FDS, "dataPoints", "[L" + LONG_LIST + ";")); il.add(new VarInsnNode(ASTORE, 9));
        il.add(new VarInsnNode(ALOAD, 1)); il.add(new FieldInsnNode(GETFIELD, FDS, "columnGenerationSteps", "L" + BYTE_LIST + ";")); il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_LIST, "elements", "()[B", false)); il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new FieldInsnNode(GETFIELD, FDS, "columnGenerationSteps", "L" + BYTE_LIST + ";")); il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_LIST, "elements", "()[B", false)); il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ALOAD, 1)); il.add(new FieldInsnNode(GETFIELD, FDS, "columnWorldCompressionMode", "L" + BYTE_LIST + ";")); il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_LIST, "elements", "()[B", false)); il.add(new VarInsnNode(ASTORE, 12));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new FieldInsnNode(GETFIELD, FDS, "columnWorldCompressionMode", "L" + BYTE_LIST + ";")); il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_LIST, "elements", "()[B", false)); il.add(new VarInsnNode(ASTORE, 13));

        Object[] fBase = new Object[] {
            FDS, FDS, "[I", INTEGER, INTEGER, INTEGER,
            "[Z", INTEGER, "[I", "[L" + LONG_LIST + ";", "[B", "[B", "[B", "[B"
        };
        // Loop vars: 14=x, 15=z, 16=parentIdx, 17=mergedBuf([J), 18=mergedLen(I), 19=target(LONG_LIST), 20=tArr([J), 21=k(I)
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 14)); // x = 0

        il.add(lX);
        il.add(frameNew(concat(fBase, INTEGER), new Object[0]));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new IntInsnNode(BIPUSH, 64));
        il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 15)); // z = 0
        il.add(lZ);
        il.add(frameNew(concat(fBase, INTEGER, INTEGER), new Object[0]));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new IntInsnNode(BIPUSH, 64));
        il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

        // parentIdx = (((x >> 1) + xOff) << 6) + ((z >> 1) + zOff)
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISHR));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new InsnNode(IADD));
        il.add(new IntInsnNode(BIPUSH, 6));
        il.add(new InsnNode(ISHL));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISHR));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(IADD));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 16)); // parentIdx

        // childBaseIdx = (x << 6) + z (stored temporarily in slot 18)
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new IntInsnNode(BIPUSH, 6));
        il.add(new InsnNode(ISHL));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 18));

        // minGen of 4 child bytes -> thisGen[parentIdx]
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new VarInsnNode(ALOAD, 10)); il.add(new VarInsnNode(ILOAD, 18)); il.add(new InsnNode(BALOAD));
        il.add(new VarInsnNode(ALOAD, 10)); il.add(new VarInsnNode(ILOAD, 18)); il.add(new InsnNode(ICONST_1)); il.add(new InsnNode(IADD)); il.add(new InsnNode(BALOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "min", "(II)I", false));
        il.add(new VarInsnNode(ALOAD, 10)); il.add(new VarInsnNode(ILOAD, 18)); il.add(new IntInsnNode(BIPUSH, 64)); il.add(new InsnNode(IADD)); il.add(new InsnNode(BALOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "min", "(II)I", false));
        il.add(new VarInsnNode(ALOAD, 10)); il.add(new VarInsnNode(ILOAD, 18)); il.add(new IntInsnNode(BIPUSH, 65)); il.add(new InsnNode(IADD)); il.add(new InsnNode(BALOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "min", "(II)I", false));
        il.add(new InsnNode(I2B));
        il.add(new InsnNode(BASTORE));

        // maxComp of 4 child bytes -> thisComp[parentIdx]
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new VarInsnNode(ALOAD, 12)); il.add(new VarInsnNode(ILOAD, 18)); il.add(new InsnNode(BALOAD));
        il.add(new VarInsnNode(ALOAD, 12)); il.add(new VarInsnNode(ILOAD, 18)); il.add(new InsnNode(ICONST_1)); il.add(new InsnNode(IADD)); il.add(new InsnNode(BALOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(II)I", false));
        il.add(new VarInsnNode(ALOAD, 12)); il.add(new VarInsnNode(ILOAD, 18)); il.add(new IntInsnNode(BIPUSH, 64)); il.add(new InsnNode(IADD)); il.add(new InsnNode(BALOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(II)I", false));
        il.add(new VarInsnNode(ALOAD, 12)); il.add(new VarInsnNode(ILOAD, 18)); il.add(new IntInsnNode(BIPUSH, 65)); il.add(new InsnNode(IADD)); il.add(new InsnNode(BALOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(II)I", false));
        il.add(new InsnNode(I2B));
        il.add(new InsnNode(BASTORE));

        // mergedBuf = oalgo$mergeTwoByTwoIntoBuf(input, x, z, isAir, inMapSize, state); mergedLen = state[0];
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "oalgo$mergeTwoByTwoIntoBuf", "(L" + FDS + ";II[ZI[I)[J", false));
        il.add(new VarInsnNode(ASTORE, 17));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ISTORE, 18)); // mergedLen

        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 19)); // target

        Object[] fTgt = concat(fBase, INTEGER, INTEGER, INTEGER, "[J", INTEGER, LONG_LIST);
        Object[] fArr = concat(fTgt, "[J", INTEGER);

        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new JumpInsnNode(IFNONNULL, lDstNotNull));
        il.add(new TypeInsnNode(NEW, LONG_LIST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new MethodInsnNode(INVOKESPECIAL, LONG_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 19));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new JumpInsnNode(GOTO, lAfterCmp));

        il.add(lDstNotNull);
        il.add(frameNew(fTgt, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IFNE, lAfterCmp));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new JumpInsnNode(IF_ICMPEQ, lDoCmp));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new JumpInsnNode(GOTO, lAfterCmp));

        il.add(lDoCmp);
        il.add(frameNew(fTgt, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
        il.add(new VarInsnNode(ASTORE, 20));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 21));

        il.add(lCmpLoop);
        il.add(frameNew(fArr, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new JumpInsnNode(IF_ICMPGE, lAfterCmp));
        il.add(new VarInsnNode(ALOAD, 20));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new InsnNode(LALOAD));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new InsnNode(LALOAD));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFEQ, lCmpEq));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new JumpInsnNode(GOTO, lAfterCmp));
        il.add(lCmpEq);
        il.add(frameNew(fArr, new Object[0]));
        il.add(new IincInsnNode(21, 1));
        il.add(new JumpInsnNode(GOTO, lCmpLoop));

        // Populate & remap directly into pooled target LongArrayList!
        il.add(lAfterCmp);
        il.add(frameNew(fTgt, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "(I)V", false));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
        il.add(new VarInsnNode(ASTORE, 20));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 21));

        il.add(lRemapLoop);
        il.add(frameNew(fArr, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new JumpInsnNode(IF_ICMPGE, lRemapEnd));
        il.add(new VarInsnNode(ALOAD, 20));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new InsnNode(LALOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, DP_UTIL, "remap", "([IJ)J", false));
        il.add(new InsnNode(LASTORE));
        il.add(new IincInsnNode(21, 1));
        il.add(new JumpInsnNode(GOTO, lRemapLoop));

        il.add(lRemapEnd);
        il.add(frameNew(fArr, new Object[0]));
        il.add(new FieldInsnNode(GETSTATIC, FDS, "RUN_DATA_ORDER_VALIDATION", "Z"));
        il.add(new JumpInsnNode(IFEQ, lSkipVal));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "throwIfDataColumnInWrongOrder", "(JL" + LONG_LIST + ";)V", false));

        il.add(lSkipVal);
        il.add(frameNew(fArr, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_0));
        il.add(new FieldInsnNode(PUTFIELD, FDS, "isEmpty", "Z"));

        il.add(new IincInsnNode(15, 2));
        il.add(new JumpInsnNode(GOTO, lZ));

        il.add(lZEnd);
        il.add(frameNew(concat(fBase, INTEGER), new Object[0]));
        il.add(new IincInsnNode(14, 2));
        il.add(new JumpInsnNode(GOTO, lX));

        il.add(lXEnd);
        il.add(frameNew(concat(fBase, INTEGER), new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(IRETURN));
    }

    static void rewriteFdsMergeInputTwoByTwoDataColumn(MethodNode m) {
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lRet = new LabelNode();

        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "oalgo$borrowQuadState", "()[I", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "oalgo$mergeTwoByTwoIntoBuf", "(L" + FDS + ";II[ZI[I)[J", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ISTORE, 5));

        il.add(new TypeInsnNode(NEW, LONG_LIST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKESPECIAL, LONG_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IFLE, lRet));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "(I)V", false));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, SYSTEM, "arraycopy", "(Ljava/lang/Object;ILjava/lang/Object;II)V", false));

        il.add(lRet);
        il.add(frameNew(new Object[] { FDS, INTEGER, INTEGER, "[I", "[J", INTEGER, LONG_LIST }, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new InsnNode(ARETURN));
    }

    static void rewriteFdsDownsampleFromOneAboveDetailLevel(MethodNode m) {
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lDetailOk = new LabelNode();
        LabelNode lXOff32 = new LabelNode(), lHaveXOff = new LabelNode();
        LabelNode lZOff32 = new LabelNode(), lHaveZOff = new LabelNode();
        LabelNode lX = new LabelNode(), lXEnd = new LabelNode();
        LabelNode lZ = new LabelNode(), lZEnd = new LabelNode();
        LabelNode lCheckEmpty = new LabelNode(), lScanLoop = new LabelNode(), lScanNext = new LabelNode();
        LabelNode lAfterScan = new LabelNode(), lDstNotNull = new LabelNode();
        LabelNode lCopyLoop = new LabelNode(), lCopyEnd = new LabelNode(), lSkipVal = new LabelNode(), lNotEmpty = new LabelNode();

        // Detail check (identical message)
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B", false));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B", false));
        il.add(new JumpInsnNode(IF_ICMPEQ, lDetailOk));

        il.add(new TypeInsnNode(NEW, IAE));
        il.add(new InsnNode(DUP));
        il.add(new TypeInsnNode(NEW, SB));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
        il.add(new LdcInsnNode("Input data source must be exactly 1 detail level above this data source. Expected ["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B", false));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("], received ["));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getDetailLevel", "(J)B", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("]."));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, IAE, "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(ATHROW));

        il.add(lDetailOk);
        il.add(frameNew(new Object[] { FDS, FDS, "[I" }, new Object[0]));

        // xOffset -> slot 3, zOffset -> slot 4
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getX", "(J)I", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getChildByIndex", "(JI)J", false));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getX", "(J)I", false));
        il.add(new JumpInsnNode(IF_ICMPNE, lXOff32));
        il.add(new InsnNode(ICONST_0));
        il.add(new JumpInsnNode(GOTO, lHaveXOff));
        il.add(lXOff32);
        il.add(frameNew(new Object[] { FDS, FDS, "[I" }, new Object[0]));
        il.add(new IntInsnNode(BIPUSH, 32));
        il.add(lHaveXOff);
        il.add(frameNew(new Object[] { FDS, FDS, "[I" }, new Object[] { INTEGER }));
        il.add(new VarInsnNode(ISTORE, 3));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getZ", "(J)I", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getChildByIndex", "(JI)J", false));
        il.add(new MethodInsnNode(INVOKESTATIC, SEC_POS, "getZ", "(J)I", false));
        il.add(new JumpInsnNode(IF_ICMPNE, lZOff32));
        il.add(new InsnNode(ICONST_0));
        il.add(new JumpInsnNode(GOTO, lHaveZOff));
        il.add(lZOff32);
        il.add(frameNew(new Object[] { FDS, FDS, "[I", INTEGER }, new Object[0]));
        il.add(new IntInsnNode(BIPUSH, 32));
        il.add(lHaveZOff);
        il.add(frameNew(new Object[] { FDS, FDS, "[I", INTEGER }, new Object[] { INTEGER }));
        il.add(new VarInsnNode(ISTORE, 4));

        // 5=dataChanged, 6=downSampledByte, 7=thisDp, 8=inDp, 9=thisGen, 10=inComp, 11=thisComp
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 5));
        il.add(new FieldInsnNode(GETSTATIC, GEN_STEP, "DOWN_SAMPLED", "L" + GEN_STEP + ";"));
        il.add(new FieldInsnNode(GETFIELD, GEN_STEP, "value", "B"));
        il.add(new VarInsnNode(ISTORE, 6));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new FieldInsnNode(GETFIELD, FDS, "dataPoints", "[L" + LONG_LIST + ";")); il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 1)); il.add(new FieldInsnNode(GETFIELD, FDS, "dataPoints", "[L" + LONG_LIST + ";")); il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new FieldInsnNode(GETFIELD, FDS, "columnGenerationSteps", "L" + BYTE_LIST + ";")); il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_LIST, "elements", "()[B", false)); il.add(new VarInsnNode(ASTORE, 9));
        il.add(new VarInsnNode(ALOAD, 1)); il.add(new FieldInsnNode(GETFIELD, FDS, "columnWorldCompressionMode", "L" + BYTE_LIST + ";")); il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_LIST, "elements", "()[B", false)); il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ALOAD, 0)); il.add(new FieldInsnNode(GETFIELD, FDS, "columnWorldCompressionMode", "L" + BYTE_LIST + ";")); il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTE_LIST, "elements", "()[B", false)); il.add(new VarInsnNode(ASTORE, 11));

        Object[] fBase = new Object[] {
            FDS, FDS, "[I", INTEGER, INTEGER, INTEGER, INTEGER,
            "[L" + LONG_LIST + ";", "[L" + LONG_LIST + ";", "[B", "[B", "[B"
        };
        // Loop: 12=x, 13=z, 14=idx, 15=inIdx, 16=dstCol, 17=isEmptyCol, 18=arr/srcCol, 19=len, 20=k, 21=srcArr, 22=dstArr
        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 12));
        il.add(lX);
        il.add(frameNew(concat(fBase, INTEGER), new Object[0]));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new IntInsnNode(BIPUSH, 64));
        il.add(new JumpInsnNode(IF_ICMPGE, lXEnd));

        il.add(new InsnNode(ICONST_0)); il.add(new VarInsnNode(ISTORE, 13));
        il.add(lZ);
        il.add(frameNew(concat(fBase, INTEGER, INTEGER), new Object[0]));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new IntInsnNode(BIPUSH, 64));
        il.add(new JumpInsnNode(IF_ICMPGE, lZEnd));

        // idx = (x << 6) + z; inIdx = (((x >> 1) + xOff) << 6) + ((z >> 1) + zOff)
        il.add(new VarInsnNode(ILOAD, 12)); il.add(new IntInsnNode(BIPUSH, 6)); il.add(new InsnNode(ISHL)); il.add(new VarInsnNode(ILOAD, 13)); il.add(new InsnNode(IADD)); il.add(new VarInsnNode(ISTORE, 14));
        il.add(new VarInsnNode(ILOAD, 12)); il.add(new InsnNode(ICONST_1)); il.add(new InsnNode(ISHR)); il.add(new VarInsnNode(ILOAD, 3)); il.add(new InsnNode(IADD));
        il.add(new IntInsnNode(BIPUSH, 6)); il.add(new InsnNode(ISHL));
        il.add(new VarInsnNode(ILOAD, 13)); il.add(new InsnNode(ICONST_1)); il.add(new InsnNode(ISHR)); il.add(new VarInsnNode(ILOAD, 4)); il.add(new InsnNode(IADD));
        il.add(new InsnNode(IADD)); il.add(new VarInsnNode(ISTORE, 15));

        il.add(new VarInsnNode(ALOAD, 9)); il.add(new VarInsnNode(ILOAD, 14)); il.add(new VarInsnNode(ILOAD, 6)); il.add(new InsnNode(BASTORE));
        il.add(new VarInsnNode(ALOAD, 11)); il.add(new VarInsnNode(ILOAD, 14)); il.add(new VarInsnNode(ALOAD, 10)); il.add(new VarInsnNode(ILOAD, 15)); il.add(new InsnNode(BALOAD)); il.add(new InsnNode(BASTORE));

        il.add(new VarInsnNode(ALOAD, 7)); il.add(new VarInsnNode(ILOAD, 14)); il.add(new InsnNode(AALOAD)); il.add(new VarInsnNode(ASTORE, 16));
        il.add(new InsnNode(ICONST_1)); il.add(new VarInsnNode(ISTORE, 17)); // isEmptyCol = true

        Object[] fCol = concat(fBase, INTEGER, INTEGER, INTEGER, INTEGER, LONG_LIST, INTEGER);

        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new JumpInsnNode(IFNULL, lAfterScan));

        // Raw long[] scan -- ZERO LongListIterator / Long.valueOf boxing!
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
        il.add(new VarInsnNode(ASTORE, 18));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 19));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 20));

        Object[] fScan = concat(fCol, "[J", INTEGER, INTEGER);
        il.add(lScanLoop);
        il.add(frameNew(fScan, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 20));
        il.add(new VarInsnNode(ILOAD, 19));
        il.add(new JumpInsnNode(IF_ICMPGE, lAfterScan));
        il.add(new VarInsnNode(ALOAD, 18));
        il.add(new VarInsnNode(ILOAD, 20));
        il.add(new InsnNode(LALOAD));
        il.add(new InsnNode(LCONST_0));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFEQ, lScanNext));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 17));
        il.add(new JumpInsnNode(GOTO, lAfterScan));

        il.add(lScanNext);
        il.add(frameNew(fScan, new Object[0]));
        il.add(new IincInsnNode(20, 1));
        il.add(new JumpInsnNode(GOTO, lScanLoop));

        il.add(lAfterScan);
        il.add(frameNew(fCol, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 17));
        il.add(new JumpInsnNode(IFEQ, lNotEmpty));

        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 18)); // srcCol
        il.add(new VarInsnNode(ALOAD, 18));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 19)); // srcLen

        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new JumpInsnNode(IFNONNULL, lDstNotNull));
        il.add(new TypeInsnNode(NEW, LONG_LIST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ILOAD, 19));
        il.add(new MethodInsnNode(INVOKESPECIAL, LONG_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 16));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new InsnNode(AASTORE));

        il.add(lDstNotNull);
        il.add(frameNew(concat(fCol, LONG_LIST, INTEGER), new Object[0]));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new VarInsnNode(ILOAD, 19));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "(I)V", false));
        il.add(new VarInsnNode(ALOAD, 18));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
        il.add(new VarInsnNode(ASTORE, 21));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
        il.add(new VarInsnNode(ASTORE, 22));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 20));

        Object[] fCopy = concat(fCol, LONG_LIST, INTEGER, INTEGER, "[J", "[J");
        il.add(lCopyLoop);
        il.add(frameNew(fCopy, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 20));
        il.add(new VarInsnNode(ILOAD, 19));
        il.add(new JumpInsnNode(IF_ICMPGE, lCopyEnd));
        il.add(new VarInsnNode(ALOAD, 22));
        il.add(new VarInsnNode(ILOAD, 20));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new VarInsnNode(ILOAD, 20));
        il.add(new InsnNode(LALOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, DP_UTIL, "remap", "([IJ)J", false));
        il.add(new InsnNode(LASTORE));
        il.add(new IincInsnNode(20, 1));
        il.add(new JumpInsnNode(GOTO, lCopyLoop));

        il.add(lCopyEnd);
        il.add(frameNew(fCopy, new Object[0]));
        il.add(new FieldInsnNode(GETSTATIC, FDS, "RUN_DATA_ORDER_VALIDATION", "Z"));
        il.add(new JumpInsnNode(IFEQ, lSkipVal));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, FDS, "pos", "J"));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new MethodInsnNode(INVOKESTATIC, FDS, "throwIfDataColumnInWrongOrder", "(JL" + LONG_LIST + ";)V", false));

        il.add(lSkipVal);
        il.add(frameNew(fCopy, new Object[0]));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 5));

        il.add(lNotEmpty);
        il.add(frameNew(fCol, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_0));
        il.add(new FieldInsnNode(PUTFIELD, FDS, "isEmpty", "Z"));

        il.add(new IincInsnNode(13, 1));
        il.add(new JumpInsnNode(GOTO, lZ));

        il.add(lZEnd);
        il.add(frameNew(concat(fBase, INTEGER), new Object[0]));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(GOTO, lX));

        il.add(lXEnd);
        il.add(frameNew(concat(fBase, INTEGER), new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(IRETURN));
    }

    // =========================================================================
    // 9. PriorityTaskPicker
    // =========================================================================
    static void patchPriorityTaskPicker(ClassNode cn) {
        // Verify ALL prior anchors
        requireField(cn, "oalgo$optDhV1", "Z");
        requireField(cn, "oalgo$cancelUploadsHook", "L" + RUNNABLE + ";");
        requireMethod(cn, "oalgo$fillSortedExecutors", "()I");
        requireMethod(cn, "oalgo$sortedExecutorsIterator", "(Ljava/util/ArrayList;)Ljava/util/Iterator;");
        requireMethod(cn, "oalgo$invokeCancelUploadsHook", "()V");

        // Helper: private void oalgo$updateRetrySchedule(boolean blocking, boolean anyPaused)
        {
            MethodNode h = new MethodNode(
                ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$updateRetrySchedule", "(ZZ)V", null, null
            );
            InsnList il = h.instructions;
            LabelNode lNotPaused = new LabelNode();
            LabelNode lDoSchedule = new LabelNode();
            LabelNode lRet = new LabelNode();

            Object[] base = new Object[] { PTP, INTEGER, INTEGER };

            il.add(new VarInsnNode(ILOAD, 2)); // anyPaused
            il.add(new JumpInsnNode(IFEQ, lNotPaused));

            // If non-blocking (!blocking) and existing retry is still pending with delay > 0ns, keep it!
            il.add(new VarInsnNode(ILOAD, 1)); // blocking
            il.add(new JumpInsnNode(IFNE, lDoSchedule));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PTP, "scheduledFutureRef", "L" + ATOMIC_REF + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_REF, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, SCHED_FUT));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lDoSchedule));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SCHED_FUT, "isDone", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lDoSchedule));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(GETSTATIC, TIME_UNIT, "NANOSECONDS", "L" + TIME_UNIT + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SCHED_FUT, "getDelay", "(L" + TIME_UNIT + ";)J", true));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFLE, lDoSchedule));
            il.add(new InsnNode(RETURN));

            il.add(lDoSchedule);
            il.add(frameNew(base, new Object[0]));
            il.add(new FieldInsnNode(GETSTATIC, PTP, "SCHEDULED_EXECUTOR_SERVICE", "L" + SCHED_EXEC + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PTP, "startNextTaskBlockingRunnable", "L" + RUNNABLE + ";"));
            il.add(new LdcInsnNode(1000L));
            il.add(new FieldInsnNode(GETSTATIC, TIME_UNIT, "MILLISECONDS", "L" + TIME_UNIT + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SCHED_EXEC, "schedule",
                "(L" + RUNNABLE + ";JL" + TIME_UNIT + ";)L" + SCHED_FUT + ";", true));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PTP, "scheduledFutureRef", "L" + ATOMIC_REF + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_REF, "getAndSet", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, SCHED_FUT));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SCHED_FUT, "cancel", "(Z)Z", true));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));

            il.add(lNotPaused);
            il.add(frameNew(base, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PTP, "scheduledFutureRef", "L" + ATOMIC_REF + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_REF, "get", "()Ljava/lang/Object;", false));
            il.add(new JumpInsnNode(IFNULL, lRet));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PTP, "scheduledFutureRef", "L" + ATOMIC_REF + ";"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_REF, "getAndSet", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, SCHED_FUT));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SCHED_FUT, "cancel", "(Z)Z", true));
            il.add(new InsnNode(POP));

            il.add(lRet);
            il.add(frameNew(base, new Object[0]));
            il.add(new InsnNode(RETURN));
            cn.methods.add(h);
        }

        // Surgical replacement in startNextTask(boolean): replace bc 183..237 with oalgo$updateRetrySchedule(blocking, anyPaused)
        MethodNode m = requireMethod(cn, "startNextTask", "(Z)V");
        AbstractInsnNode schedAnchor = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && SCHED_EXEC.equals(mi.owner) && "schedule".equals(mi.name)) {
                schedAnchor = n;
                break;
            }
        }
        if (schedAnchor == null) {
            throw new IllegalStateException("Missing ScheduledExecutorService.schedule in PriorityTaskPicker.startNextTask");
        }

        // Walk backward to `ACONST_NULL; ASTORE 7;` right after the executor-loop exit label
        AbstractInsnNode blockStart = null;
        for (AbstractInsnNode p = schedAnchor.getPrevious(); p != null; p = p.getPrevious()) {
            if (p.getOpcode() == ACONST_NULL) {
                AbstractInsnNode nx = nextReal(p);
                if (nx instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 7) {
                    blockStart = p;
                    break;
                }
            }
        }
        if (blockStart == null) {
            throw new IllegalStateException("Could not find ACONST_NULL; ASTORE 7 before schedule in PriorityTaskPicker.startNextTask");
        }

        // Walk forward to `aload_0; getfield taskPickerLock; invokevirtual unlock`
        AbstractInsnNode blockEnd = null;
        for (AbstractInsnNode q = schedAnchor.getNext(); q != null; q = q.getNext()) {
            if (q instanceof FieldInsnNode fi && PTP.equals(fi.owner) && "taskPickerLock".equals(fi.name)) {
                AbstractInsnNode prev = prevReal(fi);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0) {
                    blockEnd = prev;
                    break;
                }
            }
        }
        if (blockEnd == null) {
            throw new IllegalStateException("Could not find taskPickerLock.unlock after schedule in PriorityTaskPicker.startNextTask");
        }

        // Also check if there is a LabelNode right before blockEnd that belongs to the try-end or skip-cancel
        // Keep any LabelNode / FrameNode at or after blockEnd, and remove instructions from blockStart up to (not including) the LabelNode directly preceding blockEnd if referenced by try-catch!
        AbstractInsnNode stopNode = blockEnd;
        // Walk back over any FrameNode/LineNumberNode/LabelNode directly preceding blockEnd so try-catch end labels stay valid!
        while (stopNode.getPrevious() != null) {
            AbstractInsnNode prev = stopNode.getPrevious();
            if (prev instanceof LabelNode || prev instanceof FrameNode || prev instanceof LineNumberNode) {
                stopNode = prev;
            } else {
                break;
            }
        }

        // Remove [blockStart, stopNode)
        AbstractInsnNode cur = blockStart;
        while (cur != null && cur != stopNode) {
            AbstractInsnNode next = cur.getNext();
            m.instructions.remove(cur);
            cur = next;
        }
        // If stopNode was a FrameNode (formerly from `ifnull 238`), update/remove it if no jump targets the label before it!
        // Actually: because we removed the `ifnull 238` jump, the label right before `taskPickerLock.unlock` is STILL the try-block `end` label (bc 238 in exception table: `25..238 -> 246`)!
        // Keeping that LabelNode as the try-block end, and removing any stale FrameNode immediately after it (since nothing jumps to it anymore) avoids dead-frame issues!
        Set<LabelNode> jumpedLabels = new HashSet<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji) jumpedLabels.add(ji.label);
            else if (n instanceof LookupSwitchInsnNode ls) { jumpedLabels.add(ls.dflt); jumpedLabels.addAll(ls.labels); }
            else if (n instanceof TableSwitchInsnNode ts) { jumpedLabels.add(ts.dflt); jumpedLabels.addAll(ts.labels); }
        }
        for (TryCatchBlockNode tcb : m.tryCatchBlocks) jumpedLabels.add(tcb.handler);
        AbstractInsnNode scan = stopNode;
        while (scan != null && scan != blockEnd) {
            AbstractInsnNode next = scan.getNext();
            if (scan instanceof FrameNode) {
                // Only keep if preceded by a jumped/handler label
                boolean targeted = false;
                for (AbstractInsnNode back = scan.getPrevious(); back != null; back = back.getPrevious()) {
                    if (back instanceof LabelNode ln) {
                        if (jumpedLabels.contains(ln)) { targeted = true; break; }
                    } else if (!(back instanceof LineNumberNode)) {
                        break;
                    }
                }
                if (!targeted) {
                    m.instructions.remove(scan);
                }
            }
            scan = next;
        }

        // Insert `this.oalgo$updateRetrySchedule(blocking, anyPaused)` right before stopNode (inside try block!)
        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new VarInsnNode(ILOAD, 1));
        call.add(new VarInsnNode(ILOAD, 2));
        call.add(new MethodInsnNode(INVOKESPECIAL, PTP, "oalgo$updateRetrySchedule", "(ZZ)V", false));
        m.instructions.insertBefore(stopNode, call);
    }

    // =========================================================================
    // ASM & Verification Utilities
    // =========================================================================
    static FrameNode frameNew(Object[] locals, Object[] stack) {
        return new FrameNode(F_NEW, locals.length, locals, stack.length, stack);
    }

    static Object[] concat(Object[] base, Object... extra) {
        Object[] out = new Object[base.length + extra.length];
        System.arraycopy(base, 0, out, 0, base.length);
        System.arraycopy(extra, 0, out, base.length, extra.length);
        return out;
    }

    static Object[] padTo(Object[] base, int size) {
        Object[] out = new Object[size];
        System.arraycopy(base, 0, out, 0, Math.min(base.length, size));
        for (int i = base.length; i < size; i++) out[i] = TOP;
        return out;
    }

    static void clearMethod(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        m.maxStack = 0;
        m.maxLocals = 0;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n.getNext(); c != null; c = c.getNext()) {
            if (c.getOpcode() >= 0) return c;
        }
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n.getPrevious(); c != null; c = c.getPrevious()) {
            if (c.getOpcode() >= 0) return c;
        }
        return null;
    }

    static AbstractInsnNode findLastOpcode(MethodNode m, int op) {
        for (AbstractInsnNode n = m.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == op) return n;
        }
        throw new IllegalStateException("Missing opcode " + op + " in " + m.name + m.desc);
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) return true;
        }
        return false;
    }

    static void requireField(ClassNode cn, String name, String desc) {
        if (!hasField(cn, name, desc)) {
            throw new IllegalStateException("Missing required field " + cn.name + "." + name + ":" + desc);
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("Missing required method " + cn.name + "." + name + desc);
        }
        return m;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                MARKER, "Z", null, Integer.valueOf(1)
            ));
        }
    }

    static void checkNoDuplicateOffsetFrames(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            boolean sawFrame = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode) {
                    if (sawFrame) {
                        throw new IllegalStateException("Duplicate FrameNode at same bytecode offset in " + cn.name + "." + m.name + m.desc);
                    }
                    sawFrame = true;
                } else if (n.getOpcode() >= 0) {
                    sawFrame = false;
                }
            }
        }
    }

    static void checkUniqueMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String k = f.name + ":" + f.desc;
            if (!fields.add(k)) {
                throw new IllegalStateException("Duplicate field " + cn.name + "." + k);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String k = m.name + m.desc;
            if (!methods.add(k)) {
                throw new IllegalStateException("Duplicate method " + cn.name + "." + k);
            }
        }
    }

    static void verifyClassBytes(String label, byte[] raw) {
        if (raw.length < 24 || (raw[0] & 0xFF) != 0xCA || (raw[1] & 0xFF) != 0xFE
                || (raw[2] & 0xFF) != 0xBA || (raw[3] & 0xFF) != 0xBE) {
            throw new IllegalStateException("Invalid class magic in " + label);
        }
        int major = ((raw[6] & 0xFF) << 8) | (raw[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Class major version " + major + " > 69 in " + label);
        }
        ClassNode cn = new ClassNode(ASM9);
        new ClassReader(raw).accept(new CheckClassAdapter(cn, true), 0);
        checkUniqueMembers(cn);
        for (MethodNode mn : cn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed in " + label + " :: " + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
    }
}
"""


def _strip_manifest_digests(manifest_bytes: bytes) -> bytes:
    lines = manifest_bytes.decode("utf-8", errors="replace").splitlines(keepends=True)
    out: list[str] = []
    skip_cont = False
    for line in lines:
        if skip_cont:
            if line.startswith(" "):
                continue
            skip_cont = False
        upper = line.upper()
        if any(
            upper.startswith(p)
            for p in ("SHA-256-DIGEST:", "SHA-384-DIGEST:", "SHA-512-DIGEST:", "SHA1-DIGEST:", "MD5-DIGEST:")
        ):
            skip_cont = True
            continue
        out.append(line)
    return "".join(out).encode("utf-8")


def rewrite_jar_canonical(jar_path: Path, updates: dict[str, bytes]) -> None:
    """Canonical Python zipfile rewrite aligned across all Wave 9 DH patchers."""
    entries: dict[str, bytes] = {}
    has_signatures = False
    with zipfile.ZipFile(jar_path, "r") as zin:
        for info in zin.infolist():
            name = info.filename
            if is_signature_entry(name):
                has_signatures = True
                continue
            if name in entries:
                raise ValueError(f"Duplicate entry in source JAR {jar_path.name}: {name}")
            entries[name] = zin.read(name)

    entries.update(updates)
    if has_signatures and "META-INF/MANIFEST.MF" in entries:
        entries["META-INF/MANIFEST.MF"] = _strip_manifest_digests(entries["META-INF/MANIFEST.MF"])

    tmp_path = jar_path.with_name(jar_path.name + ".w09alloc.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for name in sorted(entries):
                data = entries[name]
                lower = name.lower()
                is_stored = name.endswith("/") or (lower.startswith("meta-inf/jarjar/") and lower.endswith(".jar"))
                zi = zipfile.ZipInfo(name, date_time=CANONICAL_DT)
                zi.create_system = 0
                zi.external_attr = 0
                zi.extra = b""
                zi.comment = b""
                if is_stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zi.file_size = len(data)
                    zi.compress_size = len(data)
                    zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def resolve_target_jars(args: argparse.Namespace) -> list[Path]:
    raw_targets: list[Path] = []
    if args.jar:
        for j in args.jar:
            raw_targets.append(Path(j))
    if args.mods:
        raw_targets.append(Path(args.mods))
    for p in args.targets:
        raw_targets.append(Path(p))
    if not raw_targets:
        raise ValueError("Provide --jar <path>, --mods <dir>, or a positional jar/mods path.")

    jars: list[Path] = []
    seen: set[Path] = set()
    for target in raw_targets:
        if target.is_file():
            resolved = target.resolve()
            if resolved not in seen:
                seen.add(resolved)
                jars.append(resolved)
        elif target.is_dir():
            found = None
            for name in DH_JAR_NAMES:
                candidate = target / name
                if candidate.is_file():
                    found = candidate.resolve()
                    break
            if found is None:
                raise FileNotFoundError(
                    f"No Distant Horizons JAR ({', '.join(DH_JAR_NAMES)}) found in {target}"
                )
            if found not in seen:
                seen.add(found)
                jars.append(found)
        else:
            raise FileNotFoundError(f"Path not found: {target}")
    return jars


def compile_patcher(tmp_dir: Path, javac: str, asm_cp: str) -> Path:
    src = tmp_dir / "PatchDhDataAllocs.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    classes_dir = tmp_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [javac, "--release", "21", "-cp", asm_cp, "-d", str(classes_dir), str(src)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed (rc={proc.returncode}):\n{proc.stdout}")
    return classes_dir


def run_on_jar(jar_path: Path, apply: bool, java: str, cp: str, work_dir: Path) -> int:
    out_dir = work_dir / "out"
    if out_dir.exists():
        for root, dirs, files in os.walk(out_dir, topdown=False):
            for fn in files:
                Path(root, fn).unlink()
            for dn in dirs:
                Path(root, dn).rmdir()
    out_dir.mkdir(parents=True, exist_ok=True)

    mode = "apply" if apply else "check"
    proc = subprocess.run(
        [java, "-cp", cp, "PatchDhDataAllocs", mode, str(jar_path), str(out_dir)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.stdout.strip():
        print(f"[{jar_path.name}] {proc.stdout.strip()}")

    if not apply:
        return proc.returncode

    if proc.returncode != 0:
        return 2

    updates: dict[str, bytes] = {}
    for p in sorted(out_dir.rglob("*.class")):
        rel = p.relative_to(out_dir).as_posix()
        updates[rel] = p.read_bytes()

    if updates:
        rewrite_jar_canonical(jar_path, updates)
        print(f"[{jar_path.name}] Rewrote JAR canonically ({len(updates)} class entries updated).")
    else:
        print(f"[{jar_path.name}] Already up to date (0 changes).")
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Wave 9 Distant Horizons data allocs & CPU patcher (Group B).")
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true", help="Exit 0 if all patches applied & verified, 1 if pending.")
    mx.add_argument("--apply", action="store_true", help="Apply patches deterministically and idempotently.")
    ap.add_argument("--mods", help="Mods directory containing DistantHorizons-Suite-26.4.jar.")
    ap.add_argument("--jar", action="append", help="Explicit path to DistantHorizons JAR.")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars.")
    ap.add_argument("targets", nargs="*", help="Optional positional JAR or mods directory paths.")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        jars = resolve_target_jars(args)
        javac, java = find_java_tools()
        asm_cp = find_asm_classpath(args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="w09_dh_allocs_") as td:
        tmp_dir = Path(td)
        try:
            classes_dir = compile_patcher(tmp_dir, javac, asm_cp)
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

        full_cp = f"{classes_dir}{os.pathsep}{asm_cp}"
        overall_rc = 0
        for idx, jar_path in enumerate(jars):
            rc = run_on_jar(jar_path, args.apply, java, full_cp, tmp_dir / f"jar_{idx}")
            if rc == 2:
                return 2
            if rc != 0:
                overall_rc = 1
        return overall_rc


if __name__ == "__main__":
    raise SystemExit(main())
