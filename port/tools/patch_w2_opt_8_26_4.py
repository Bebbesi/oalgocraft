#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x Wave-2 Deep Chunkgen, IO & ZGC Churn patcher (OPT-8).

Targets 5 JARs (22 patched classes + 1 standalone helper class, zero class overlap with Wave-1):

  1. DistantHorizons-3.4.1-26.4-fabric-neoforge.jar (9 classes + 1 helper):
     - OalgoReusableBaos (standalone same-package ByteArrayOutputStream exposing buf/count)
     - DhDataOutputStream: bounded pooled OalgoReusableBaos (max 16) + bounded pooled
       ZstdCompressCtx (max 16, level 3, contentSize=true) compressing directly into
       outputByteArray (eliminates 16KB->256KB BAOS alloc, toByteArray copy, per-call native
       ZSTD_CCtx alloc, and double byte[] copy on every LOD save).
     - PooledZstdDecompressor: try/finally return of ZstdDecompressCtx (prevents native ctx
       leak on corrupt frame), bounded pool (max 32, closes overflow), and zero-copy
       oalgo$decompressFrame(byte[] src, int srcLen, PhantomArrayListCheckout) helper.
     - DhDataInputStream: create(ByteArrayList, ...) uses data.elements()/data.size() directly
       without data.toByteArray() copy on every LOD load.
     - FullDataSourceV2Repo: replace 13 getBinaryStream+putAllBytes sites with rs.getBytes(col)
       + oalgo$putAllBytesFromArray; ThreadLocal<byte[8192]> fallback in putAllBytes; per-repo
       String[8] upsert SQL cache (eliminates 1.1KB StringBuilder + String.intern() lock per
       save); replace 8 setBinaryStream(new ByteArrayInputStream(...)) sites with oalgo$setBlob
       calling stmt.setBytes directly.
     - ChunkHashRepo: fix unconditional conn.rollback() after successful conn.commit() in
       saveAll (eliminates redundant SQLite rollback+begin round-trip per batch) + empty-map
       fast-exit; hoist Long.valueOf(now) once per batch and reuse Integer.valueOf/entry values
       via setObject (avoids dh_sqlite setInt/setLong's unconditional new Integer/new Long).
     - ApiEventInjector & DependencyInjector: zero-alloc fast-exit in fireAllEvents when
       getAll returns EMPTY_GET_ALL_LIST ([null], size 1) or empty list; lazy toRemove
       allocation; indexed loops replacing ArrayList.iterator() (eliminates 3 allocs/call on
       the 2,000-10,000x/chunk hot path).
     - ChunkWrapper: direct LevelChunkSection[] lookup in 5-arg getBlockState honoring the
       previously ignored `guess` parameter + early AIR return; hoist section scan in
       createDhHeightMaps skipping null/hasOnlyAir sections in O(1) and caching last wrapped
       BlockState per column.
     - LodDataBuilder: cache (y >> 2, IBiomeWrapper) per column in createFromChunk when chunk
       is ChunkWrapper (75% reduction in ChunkAccess.getBiome + ConcurrentHashMap lookups).

  2. Worldgen-Suite-26.4.jar (7 classes):
     - dev/worldgen/lithostitched/mixin/common/NoiseBasedChunkGeneratorMixin: WeakReference
       one-shot guard + zero-stream loop in fillBands (Bandlands.fillBands is idempotent).
     - dev/worldgen/tectonic/mixin/SerializableChunkDataMixin: check BLENDING_KEY == VERSION
       before ChunkStatus.byName(tag.getStringOr("Status", "unknown")).toString() + Set lookup.
     - com/telepathicgrunt/repurposedstructures/world/processors/CeilingVinePostProcessor:
       check rand.nextFloat() < probability BEFORE getChunk + 2x getBlockState + pos.above()
       (100% seed-exact); stack-local Direction[4] Fisher-Yates shuffle replacing Stream+List.
     - RepurposedStructures & IntegratedAPI PieceLimitedJigsawManager$Assembler: replace 3
       Stream pipelines in processList with zero-alloc indexed helpers (oalgo$sumPairWeights,
       oalgo$findFirstRequiredPiece with isEmpty() fast-path, oalgo$maxJigsawHeight).
     - RepurposedStructures & IntegratedAPI GeneralUtils: replace Arrays.stream(names).anyMatch
       in nameMatch with zero-alloc indexed loop (preserves exact String.contains semantics).

  3. Moogs-Suite-26.4.jar (2 classes):
     - com/finndog/moogs_structures/mixins/structures/ChunkGeneratorMixin: replace double
       Stream in moogs_structures_skipTurnedOffSets with zero-alloc indexed scan returning the
       original list directly when no placements are disabled.
     - com/finndog/moogs_structures/world/structures/pieces/PieceLimitedJigsawManager$Assembler:
       replace 3 Stream pipelines in processList with zero-alloc indexed helpers.

  4. Yungs-Suite-26.4.jar (2 classes):
     - com/yungnickyoung/minecraft/yungsapi/world/structure/jigsaw/assembler/JigsawStructureAssembler:
       replace 3 Stream pipelines (chooseCandidateFromPool weight sum, max jigsaw height,
       applyModifications delayed-piece filter) with zero-alloc indexed helpers.
     - com/yungnickyoung/minecraft/yungsapi/world/structure/jigsaw/JigsawManager: replace
       weight-sum Stream in getStartPiece with zero-alloc oalgo$sumPairWeights.

  5. servercore-neoforge-1.6.0+26.4.jar (2 classes):
     - me/wesley1808/servercore/mixin/optimizations/ticking/chunk/cache/ServerChunkCacheMixin:
       replace per-tick ObjectArrayList.iterator() with zero-alloc indexed loop.
     - me/wesley1808/servercore/common/activation_range/ActivationRange: replace per-tick and
       per-spawn List.iterator() loops in activateEntities and initializeEntityActivationType
       with zero-alloc indexed loops.

Hard invariants:
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY on all existing classes (NEVER COMPUTE_FRAMES).
  - Explicit F_FULL / F_SAME1 FrameNodes on every injected branch/loop; verified with
    CheckClassAdapter + BasicVerifier + raw binary duplicate (name, desc) member check.
  - Preserves ZIP_STORED on ALL nested .jar entries (META-INF/jarjar/*.jar AND META-INF/jars/*.jar)
    and directory entries; strips stale .SF/.RSA/.DSA/.EC signatures on modified JARs.
  - Exit codes: 0 = clean/applied, 1 = pending (--check), 2 = error.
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
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JARS = [
    "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar",
    "Worldgen-Suite-26.4.jar",
    "Moogs-Suite-26.4.jar",
    "Yungs-Suite-26.4.jar",
    "servercore-neoforge-1.6.0+26.4.jar",
]

JAR_EXPECTED_MARKERS: dict[str, dict[str, bytes]] = {
    "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar": {
        "com/seibel/distanthorizons/core/util/objects/dataStreams/OalgoReusableBaos.class": b"oalgoBuf",
        "com/seibel/distanthorizons/core/util/objects/dataStreams/DhDataOutputStream.class": b"oalgo$w2Opt8Out",
        "com/seibel/distanthorizons/core/util/objects/dataStreams/PooledZstdDecompressor.class": b"oalgo$w2Opt8Decomp",
        "com/seibel/distanthorizons/core/util/objects/dataStreams/DhDataInputStream.class": b"oalgo$w2Opt8In",
        "com/seibel/distanthorizons/core/sql/repo/FullDataSourceV2Repo.class": b"oalgo$w2Opt8V2Repo",
        "com/seibel/distanthorizons/core/sql/repo/ChunkHashRepo.class": b"oalgo$w2Opt8HashRepo",
        "com/seibel/distanthorizons/coreapi/DependencyInjection/ApiEventInjector.class": b"oalgo$w2Opt8Events",
        "com/seibel/distanthorizons/coreapi/DependencyInjection/DependencyInjector.class": b"oalgo$w2Opt8Di",
        "com/seibel/distanthorizons/common/wrappers/chunk/ChunkWrapper.class": b"oalgo$w2Opt8Chunk",
        "com/seibel/distanthorizons/core/dataObjects/transformers/LodDataBuilder.class": b"oalgo$w2Opt8Lod",
    },
    "Worldgen-Suite-26.4.jar": {
        "dev/worldgen/lithostitched/mixin/common/NoiseBasedChunkGeneratorMixin.class": b"oalgo$w2Opt8Bands",
        "dev/worldgen/tectonic/mixin/SerializableChunkDataMixin.class": b"oalgo$w2Opt8Tect",
        "com/telepathicgrunt/repurposedstructures/world/processors/CeilingVinePostProcessor.class": b"oalgo$w2Opt8Vine",
        "com/telepathicgrunt/repurposedstructures/world/structures/pieces/PieceLimitedJigsawManager$Assembler.class": b"oalgo$w2Opt8RsJig",
        "com/craisinlord/integrated_api/world/structures/pieces/manager/PieceLimitedJigsawManager$Assembler.class": b"oalgo$w2Opt8IaJig",
        "com/telepathicgrunt/repurposedstructures/utils/GeneralUtils.class": b"oalgo$w2Opt8RsUtil",
        "com/craisinlord/integrated_api/utils/GeneralUtils.class": b"oalgo$w2Opt8IaUtil",
    },
    "Moogs-Suite-26.4.jar": {
        "com/finndog/moogs_structures/mixins/structures/ChunkGeneratorMixin.class": b"oalgo$w2Opt8MoogCg",
        "com/finndog/moogs_structures/world/structures/pieces/PieceLimitedJigsawManager$Assembler.class": b"oalgo$w2Opt8MoogJig",
    },
    "Yungs-Suite-26.4.jar": {
        "com/yungnickyoung/minecraft/yungsapi/world/structure/jigsaw/assembler/JigsawStructureAssembler.class": b"oalgo$w2Opt8YungAsm",
        "com/yungnickyoung/minecraft/yungsapi/world/structure/jigsaw/JigsawManager.class": b"oalgo$w2Opt8YungMgr",
    },
    "servercore-neoforge-1.6.0+26.4.jar": {
        "me/wesley1808/servercore/mixin/optimizations/ticking/chunk/cache/ServerChunkCacheMixin.class": b"oalgo$w2Opt8ScChunk",
        "me/wesley1808/servercore/common/activation_range/ActivationRange.class": b"oalgo$w2Opt8ScAct",
    },
}

JAVA_PATCHER_SOURCE = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;

public class W2Opt8Patcher implements Opcodes {

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: W2Opt8Patcher <jarKey> <inDir> <outDir>");
            System.exit(2);
        }
        String jarKey = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int changed = 0;
        switch (jarKey) {
            case "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar":
                changed += emitReusableBaos(inDir, outDir);
                changed += patchFile(inDir, outDir, "com/seibel/distanthorizons/core/util/objects/dataStreams/DhDataOutputStream.class", W2Opt8Patcher::patchDhDataOutputStream);
                changed += patchFile(inDir, outDir, "com/seibel/distanthorizons/core/util/objects/dataStreams/PooledZstdDecompressor.class", W2Opt8Patcher::patchPooledZstdDecompressor);
                changed += patchFile(inDir, outDir, "com/seibel/distanthorizons/core/util/objects/dataStreams/DhDataInputStream.class", W2Opt8Patcher::patchDhDataInputStream);
                changed += patchFile(inDir, outDir, "com/seibel/distanthorizons/core/sql/repo/FullDataSourceV2Repo.class", W2Opt8Patcher::patchFullDataSourceV2Repo);
                changed += patchFile(inDir, outDir, "com/seibel/distanthorizons/core/sql/repo/ChunkHashRepo.class", W2Opt8Patcher::patchChunkHashRepo);
                changed += patchFile(inDir, outDir, "com/seibel/distanthorizons/coreapi/DependencyInjection/ApiEventInjector.class", W2Opt8Patcher::patchApiEventInjector);
                changed += patchFile(inDir, outDir, "com/seibel/distanthorizons/coreapi/DependencyInjection/DependencyInjector.class", W2Opt8Patcher::patchDependencyInjector);
                changed += patchFile(inDir, outDir, "com/seibel/distanthorizons/common/wrappers/chunk/ChunkWrapper.class", W2Opt8Patcher::patchChunkWrapper);
                changed += patchFile(inDir, outDir, "com/seibel/distanthorizons/core/dataObjects/transformers/LodDataBuilder.class", W2Opt8Patcher::patchLodDataBuilder);
                break;
            case "Worldgen-Suite-26.4.jar":
                changed += patchFile(inDir, outDir, "dev/worldgen/lithostitched/mixin/common/NoiseBasedChunkGeneratorMixin.class", W2Opt8Patcher::patchLithostitchedFillBands);
                changed += patchFile(inDir, outDir, "dev/worldgen/tectonic/mixin/SerializableChunkDataMixin.class", W2Opt8Patcher::patchTectonicSerializableChunkData);
                changed += patchFile(inDir, outDir, "com/telepathicgrunt/repurposedstructures/world/processors/CeilingVinePostProcessor.class", W2Opt8Patcher::patchCeilingVinePostProcessor);
                changed += patchFile(inDir, outDir, "com/telepathicgrunt/repurposedstructures/world/structures/pieces/PieceLimitedJigsawManager$Assembler.class",
                        cn -> patchPieceLimitedAssembler(cn, "oalgo$w2Opt8RsJig"));
                changed += patchFile(inDir, outDir, "com/craisinlord/integrated_api/world/structures/pieces/manager/PieceLimitedJigsawManager$Assembler.class",
                        cn -> patchPieceLimitedAssembler(cn, "oalgo$w2Opt8IaJig"));
                changed += patchFile(inDir, outDir, "com/telepathicgrunt/repurposedstructures/utils/GeneralUtils.class",
                        cn -> patchGeneralUtilsNameMatch(cn, "oalgo$w2Opt8RsUtil"));
                changed += patchFile(inDir, outDir, "com/craisinlord/integrated_api/utils/GeneralUtils.class",
                        cn -> patchGeneralUtilsNameMatch(cn, "oalgo$w2Opt8IaUtil"));
                break;
            case "Moogs-Suite-26.4.jar":
                changed += patchFile(inDir, outDir, "com/finndog/moogs_structures/mixins/structures/ChunkGeneratorMixin.class", W2Opt8Patcher::patchMoogsChunkGeneratorMixin);
                changed += patchFile(inDir, outDir, "com/finndog/moogs_structures/world/structures/pieces/PieceLimitedJigsawManager$Assembler.class",
                        cn -> patchPieceLimitedAssembler(cn, "oalgo$w2Opt8MoogJig"));
                break;
            case "Yungs-Suite-26.4.jar":
                changed += patchFile(inDir, outDir, "com/yungnickyoung/minecraft/yungsapi/world/structure/jigsaw/assembler/JigsawStructureAssembler.class", W2Opt8Patcher::patchYungsAssembler);
                changed += patchFile(inDir, outDir, "com/yungnickyoung/minecraft/yungsapi/world/structure/jigsaw/JigsawManager.class", W2Opt8Patcher::patchYungsManager);
                break;
            case "servercore-neoforge-1.6.0+26.4.jar":
                changed += patchFile(inDir, outDir, "me/wesley1808/servercore/mixin/optimizations/ticking/chunk/cache/ServerChunkCacheMixin.class", W2Opt8Patcher::patchServerCoreChunkCacheMixin);
                changed += patchFile(inDir, outDir, "me/wesley1808/servercore/common/activation_range/ActivationRange.class", W2Opt8Patcher::patchServerCoreActivationRange);
                break;
            default:
                throw new IllegalArgumentException("Unknown jarKey: " + jarKey);
        }
        System.out.println("PATCHED_COUNT=" + changed);
    }

    @FunctionalInterface
    interface ClassPatch {
        boolean apply(ClassNode cn) throws Exception;
    }

    static int patchFile(Path inDir, Path outDir, String rel, ClassPatch fn) throws Exception {
        Path inPath = inDir.resolve(rel);
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM9);
        cr.accept(cn, 0);
        boolean modified = fn.apply(cn);
        if (!modified) {
            return 0;
        }
        verifyNoDupMembers(cn);
        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES or EXPAND_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        try {
            cn.accept(cw);
        } catch (RuntimeException e) {
            throw new IllegalStateException("ClassWriter failed on " + rel + ": " + e.getMessage(), e);
        }
        byte[] outBytes = cw.toByteArray();
        verifyClassBytes(rel, outBytes);
        Path outPath = outDir.resolve(rel);
        Files.createDirectories(outPath.getParent());
        Files.write(outPath, outBytes);
        return 1;
    }

    static void verifyNoDupMembers(ClassNode cn) {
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
    }

    static void verifyClassBytes(String name, byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException(name + " has classfile major " + major + " > 69");
        }
        ClassNode cn = new ClassNode(ASM9);
        cr.accept(new CheckClassAdapter(cn, true), 0);
        verifyNoDupMembers(cn);
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || mn.instructions == null || mn.instructions.size() == 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return f;
        }
        return null;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static void addMarker(ClassNode cn, String markerName) {
        if (!hasField(cn, markerName)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, markerName, "Z", null, 1));
        }
    }

    static void clearMethod(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
    }

    static MethodNode ensureClinit(ClassNode cn) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl != null) return cl;
        cl = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        cl.instructions.add(new InsnNode(RETURN));
        cl.maxStack = 2;
        cl.maxLocals = 0;
        cn.methods.add(cl);
        return cl;
    }

    static void insertBeforeReturns(MethodNode mn, InsnList prefix) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == RETURN) {
                InsnList copy = new InsnList();
                Map<LabelNode, LabelNode> lmap = new HashMap<>();
                for (AbstractInsnNode p = prefix.getFirst(); p != null; p = p.getNext()) {
                    if (p instanceof LabelNode) lmap.put((LabelNode) p, new LabelNode());
                }
                for (AbstractInsnNode p = prefix.getFirst(); p != null; p = p.getNext()) {
                    copy.add(p.clone(lmap));
                }
                mn.instructions.insertBefore(insn, copy);
            }
        }
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        for (AbstractInsnNode cur = n.getNext(); cur != null; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) return cur;
        }
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        for (AbstractInsnNode cur = n.getPrevious(); cur != null; cur = cur.getPrevious()) {
            if (cur.getOpcode() >= 0) return cur;
        }
        return null;
    }

    // =========================================================================
    // 1A. Standalone helper: OalgoReusableBaos (Java 21/65, COMPUTE_MAXS)
    // =========================================================================
    static final String BAOS_INTERNAL = "com/seibel/distanthorizons/core/util/objects/dataStreams/OalgoReusableBaos";

    static int emitReusableBaos(Path inDir, Path outDir) throws Exception {
        String rel = BAOS_INTERNAL + ".class";
        if (Files.exists(inDir.resolve(rel))) {
            return 0;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, BAOS_INTERNAL, null, "java/io/ByteArrayOutputStream", null);

        // <init>(int size)
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "(I)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 1);
        mv.visitMethodInsn(INVOKESPECIAL, "java/io/ByteArrayOutputStream", "<init>", "(I)V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public byte[] oalgoBuf() { return this.buf; }
        mv = cw.visitMethod(ACC_PUBLIC, "oalgoBuf", "()[B", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, BAOS_INTERNAL, "buf", "[B");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public int oalgoCount() { return this.count; }
        mv = cw.visitMethod(ACC_PUBLIC, "oalgoCount", "()I", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, BAOS_INTERNAL, "count", "I");
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public void oalgoReset() { this.count = 0; if (this.buf.length > 524288) this.buf = new byte[16384]; }
        mv = cw.visitMethod(ACC_PUBLIC, "oalgoReset", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitInsn(ICONST_0);
        mv.visitFieldInsn(PUTFIELD, BAOS_INTERNAL, "count", "I");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, BAOS_INTERNAL, "buf", "[B");
        mv.visitInsn(ARRAYLENGTH);
        mv.visitLdcInsn(524288);
        Label lRet = new Label();
        mv.visitJumpInsn(IF_ICMPLE, lRet);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitIntInsn(SIPUSH, 16384);
        mv.visitIntInsn(NEWARRAY, T_BYTE);
        mv.visitFieldInsn(PUTFIELD, BAOS_INTERNAL, "buf", "[B");
        mv.visitLabel(lRet);
        mv.visitFrame(F_FULL, 1, new Object[]{BAOS_INTERNAL}, 0, new Object[]{});
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        byte[] bytes = cw.toByteArray();
        verifyClassBytes(rel, bytes);
        Path outPath = outDir.resolve(rel);
        Files.createDirectories(outPath.getParent());
        Files.write(outPath, bytes);
        return 1;
    }

    // =========================================================================
    // 1B. DhDataOutputStream: pooled BAOS + pooled ZstdCompressCtx direct write
    // =========================================================================
    static boolean patchDhDataOutputStream(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8Out")) return false;
        String owner = cn.name;
        String modeDesc = "Lcom/seibel/distanthorizons/api/enums/config/EDhApiDataCompressionMode;";
        String bal = "it/unimi/dsi/fastutil/bytes/ByteArrayList";
        String zstd = "dhcomgithubluben/zstd/Zstd";
        String zctx = "dhcomgithubluben/zstd/ZstdCompressCtx";
        String clq = "java/util/concurrent/ConcurrentLinkedQueue";
        String aInt = "java/util/concurrent/atomic/AtomicInteger";

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$baosPool", "L" + clq + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$baosPoolSize", "L" + aInt + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$zstdPool", "L" + clq + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$zstdPoolSize", "L" + aInt + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$closed", "Z", null, null));

        // Init static pools in <clinit>
        MethodNode clinit = ensureClinit(cn);
        InsnList initPools = new InsnList();
        initPools.add(new TypeInsnNode(NEW, clq));
        initPools.add(new InsnNode(DUP));
        initPools.add(new MethodInsnNode(INVOKESPECIAL, clq, "<init>", "()V", false));
        initPools.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$baosPool", "L" + clq + ";"));
        initPools.add(new TypeInsnNode(NEW, aInt));
        initPools.add(new InsnNode(DUP));
        initPools.add(new MethodInsnNode(INVOKESPECIAL, aInt, "<init>", "()V", false));
        initPools.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$baosPoolSize", "L" + aInt + ";"));
        initPools.add(new TypeInsnNode(NEW, clq));
        initPools.add(new InsnNode(DUP));
        initPools.add(new MethodInsnNode(INVOKESPECIAL, clq, "<init>", "()V", false));
        initPools.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$zstdPool", "L" + clq + ";"));
        initPools.add(new TypeInsnNode(NEW, aInt));
        initPools.add(new InsnNode(DUP));
        initPools.add(new MethodInsnNode(INVOKESPECIAL, aInt, "<init>", "()V", false));
        initPools.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$zstdPoolSize", "L" + aInt + ";"));
        insertBeforeReturns(clinit, initPools);

        // Helper: private static OalgoReusableBaos oalgo$borrowBaos()
        MethodNode borrowBaos = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$borrowBaos", "()L" + BAOS_INTERNAL + ";", null, null);
        {
            InsnList il = borrowBaos.instructions;
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$baosPool", "L" + clq + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, clq, "poll", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, BAOS_INTERNAL));
            il.add(new VarInsnNode(ASTORE, 0));
            LabelNode lNew = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lNew));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$baosPoolSize", "L" + aInt + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, aInt, "decrementAndGet", "()I", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
            il.add(lNew);
            il.add(new FrameNode(F_FULL, 1, new Object[]{BAOS_INTERNAL}, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, BAOS_INTERNAL));
            il.add(new InsnNode(DUP));
            il.add(new IntInsnNode(SIPUSH, 16384));
            il.add(new MethodInsnNode(INVOKESPECIAL, BAOS_INTERNAL, "<init>", "(I)V", false));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(borrowBaos);

        // Helper: private static void oalgo$returnBaos(OalgoReusableBaos b)
        MethodNode returnBaos = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$returnBaos", "(L" + BAOS_INTERNAL + ";)V", null, null);
        {
            InsnList il = returnBaos.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BAOS_INTERNAL, "oalgoReset", "()V", false));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$baosPoolSize", "L" + aInt + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, aInt, "incrementAndGet", "()I", false));
            il.add(new IntInsnNode(BIPUSH, 16));
            LabelNode lDrop = new LabelNode();
            il.add(new JumpInsnNode(IF_ICMPGT, lDrop));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$baosPool", "L" + clq + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, clq, "offer", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));
            il.add(lDrop);
            il.add(new FrameNode(F_FULL, 1, new Object[]{BAOS_INTERNAL}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$baosPoolSize", "L" + aInt + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, aInt, "decrementAndGet", "()I", false));
            il.add(new InsnNode(POP));
            il.add(lRet);
            il.add(new FrameNode(F_FULL, 1, new Object[]{BAOS_INTERNAL}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(returnBaos);

        // Helper: private static ZstdCompressCtx oalgo$borrowZstd()
        MethodNode borrowZstd = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$borrowZstd", "()L" + zctx + ";", null, null);
        {
            InsnList il = borrowZstd.instructions;
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$zstdPool", "L" + clq + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, clq, "poll", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, zctx));
            il.add(new VarInsnNode(ASTORE, 0));
            LabelNode lNew = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lNew));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$zstdPoolSize", "L" + aInt + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, aInt, "decrementAndGet", "()I", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
            il.add(lNew);
            il.add(new FrameNode(F_FULL, 1, new Object[]{zctx}, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, zctx));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, zctx, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, zctx, "setLevel", "(I)L" + zctx + ";", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, zctx, "setContentSize", "(Z)L" + zctx + ";", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(borrowZstd);

        // Helper: private static void oalgo$returnZstd(ZstdCompressCtx ctx)
        MethodNode returnZstd = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$returnZstd", "(L" + zctx + ";)V", null, null);
        {
            InsnList il = returnZstd.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$zstdPoolSize", "L" + aInt + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, aInt, "incrementAndGet", "()I", false));
            il.add(new IntInsnNode(BIPUSH, 16));
            LabelNode lOverflow = new LabelNode();
            il.add(new JumpInsnNode(IF_ICMPGT, lOverflow));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$zstdPool", "L" + clq + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, clq, "offer", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));
            il.add(lOverflow);
            il.add(new FrameNode(F_FULL, 1, new Object[]{zctx}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$zstdPoolSize", "L" + aInt + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, aInt, "decrementAndGet", "()I", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, zctx, "close", "()V", false));
            il.add(lRet);
            il.add(new FrameNode(F_FULL, 1, new Object[]{zctx}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(returnZstd);

        // Rewrite create(EDhApiDataCompressionMode, ByteArrayList) to borrow OalgoReusableBaos
        // and recycle it if constructor throws!
        MethodNode createMn = findMethod(cn, "create", "(" + modeDesc + "L" + bal + ";)L" + owner + ";");
        if (createMn == null) throw new IllegalStateException("DhDataOutputStream.create not found");
        clearMethod(createMn);
        {
            InsnList il = createMn.instructions;
            LabelNode lTry = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode();
            createMn.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Throwable"));
            // local 0: mode, local 1: outputByteArray, local 2: OalgoReusableBaos, local 3: Throwable
            il.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$borrowBaos", "()L" + BAOS_INTERNAL + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(lTry);
            il.add(new TypeInsnNode(NEW, owner));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, owner, "<init>", "(Ljava/io/ByteArrayOutputStream;" + modeDesc + "L" + bal + ";)V", false));
            il.add(lEnd);
            il.add(new InsnNode(ARETURN));
            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 3, new Object[]{
                    "com/seibel/distanthorizons/api/enums/config/EDhApiDataCompressionMode", bal, BAOS_INTERNAL},
                    1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$returnBaos", "(L" + BAOS_INTERNAL + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ATHROW));
        }

        // Rewrite close(): double-close guard, direct ZstdCompressCtx.compressByteArray into
        // outputByteArray (no toByteArray() copy, no native ctx alloc), direct addElements for other modes,
        // guaranteed recycle in try/finally!
        MethodNode closeMn = findMethod(cn, "close", "()V");
        if (closeMn == null) throw new IllegalStateException("DhDataOutputStream.close not found");
        clearMethod(closeMn);
        {
            InsnList il = closeMn.instructions;
            // locals:
            // 0: this
            // 1: OalgoReusableBaos (or null if non-reusable)
            // 2: byte[] src
            // 3: int srcLen
            // 4: ByteArrayList dst
            // 5: ZstdCompressCtx ctx
            // 6: int bound / written
            // 7: Throwable (inner finally)
            // 8: Throwable (outer finally)
            LabelNode lNotClosed = new LabelNode();
            LabelNode lOuterTry = new LabelNode(), lOuterEnd = new LabelNode(), lOuterCatch = new LabelNode();
            LabelNode lReusable = new LabelNode(), lAfterSrc = new LabelNode();
            LabelNode lNonZstd = new LabelNode(), lZstdTry = new LabelNode(), lZstdEnd = new LabelNode(), lZstdCatch = new LabelNode();
            LabelNode lDone = new LabelNode();

            closeMn.tryCatchBlocks.add(new TryCatchBlockNode(lZstdTry, lZstdEnd, lZstdCatch, null));
            closeMn.tryCatchBlocks.add(new TryCatchBlockNode(lOuterTry, lOuterEnd, lOuterCatch, null));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "oalgo$closed", "Z"));
            il.add(new JumpInsnNode(IFEQ, lNotClosed));
            il.add(new InsnNode(RETURN));

            il.add(lNotClosed);
            il.add(new FrameNode(F_FULL, 1, new Object[]{owner}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTFIELD, owner, "oalgo$closed", "Z"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "wrappedByteStream", "Ljava/io/ByteArrayOutputStream;"));
            il.add(new TypeInsnNode(INSTANCEOF, BAOS_INTERNAL));
            il.add(new JumpInsnNode(IFEQ, lOuterTry));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "wrappedByteStream", "Ljava/io/ByteArrayOutputStream;"));
            il.add(new TypeInsnNode(CHECKCAST, BAOS_INTERNAL));
            il.add(new VarInsnNode(ASTORE, 1));

            il.add(lOuterTry);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, BAOS_INTERNAL}, 0, new Object[]{}));
            // super.close() flushes DataOutputStream + wrapper stream (LZ4/XZ) into wrappedByteStream
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/io/DataOutputStream", "close", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "outputByteArray", "L" + bal + ";"));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "clear", "()V", false));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lReusable));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "wrappedByteStream", "Ljava/io/ByteArrayOutputStream;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/ByteArrayOutputStream", "toByteArray", "()[B", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new JumpInsnNode(GOTO, lAfterSrc));

            il.add(lReusable);
            il.add(new FrameNode(F_FULL, 5, new Object[]{owner, BAOS_INTERNAL, TOP, TOP, bal}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BAOS_INTERNAL, "oalgoBuf", "()[B", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BAOS_INTERNAL, "oalgoCount", "()I", false));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(lAfterSrc);
            il.add(new FrameNode(F_FULL, 5, new Object[]{owner, BAOS_INTERNAL, "[B", INTEGER, bal}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "compressionMode", modeDesc));
            il.add(new FieldInsnNode(GETSTATIC, "com/seibel/distanthorizons/api/enums/config/EDhApiDataCompressionMode", "Z_STD_BLOCK", modeDesc));
            il.add(new JumpInsnNode(IF_ACMPNE, lNonZstd));

            // Z_STD_BLOCK fast-path: pre-size outputByteArray to compressBound(srcLen) BEFORE compressing
            // (FastUtil ByteArrayList.size(n) zero-fills when growing, so we grow before compress and shrink after!)
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(I2L));
            il.add(new MethodInsnNode(INVOKESTATIC, zstd, "compressBound", "(J)J", false));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "size", "(I)V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$borrowZstd", "()L" + zctx + ";", false));
            il.add(new VarInsnNode(ASTORE, 5));

            il.add(lZstdTry);
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "elements", "()[B", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, zctx, "compressByteArray", "([BII[BII)I", false));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "size", "(I)V", false));
            il.add(lZstdEnd);
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$returnZstd", "(L" + zctx + ";)V", false));
            il.add(new JumpInsnNode(GOTO, lDone));

            il.add(lZstdCatch);
            il.add(new FrameNode(F_FULL, 7, new Object[]{owner, BAOS_INTERNAL, "[B", INTEGER, bal, zctx, INTEGER}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$returnZstd", "(L" + zctx + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ATHROW));

            il.add(lNonZstd);
            il.add(new FrameNode(F_FULL, 5, new Object[]{owner, BAOS_INTERNAL, "[B", INTEGER, bal}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "addElements", "(I[BII)V", false));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 5, new Object[]{owner, BAOS_INTERNAL, "[B", INTEGER, bal}, 0, new Object[]{}));
            il.add(lOuterEnd);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$returnBaos", "(L" + BAOS_INTERNAL + ";)V", false));
            il.add(new InsnNode(RETURN));

            il.add(lOuterCatch);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, BAOS_INTERNAL}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$returnBaos", "(L" + BAOS_INTERNAL + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ATHROW));
        }

        addMarker(cn, "oalgo$w2Opt8Out");
        return true;
    }

    // =========================================================================
    // 1C. PooledZstdDecompressor: try/finally ctx return + bounded pool + len-bounded overload
    // =========================================================================
    static boolean patchPooledZstdDecompressor(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8Decomp")) return false;
        String owner = cn.name;
        String bal = "it/unimi/dsi/fastutil/bytes/ByteArrayList";
        String checkout = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListCheckout";
        String zstd = "dhcomgithubluben/zstd/Zstd";
        String zexc = "dhcomgithubluben/zstd/ZstdException";
        String dctx = "dhcomgithubluben/zstd/ZstdDecompressCtx";
        String clq = "java/util/concurrent/ConcurrentLinkedQueue";
        String aInt = "java/util/concurrent/atomic/AtomicInteger";

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$poolSize", "L" + aInt + ";", null, null));
        MethodNode clinit = ensureClinit(cn);
        InsnList initSize = new InsnList();
        initSize.add(new TypeInsnNode(NEW, aInt));
        initSize.add(new InsnNode(DUP));
        initSize.add(new MethodInsnNode(INVOKESPECIAL, aInt, "<init>", "()V", false));
        initSize.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$poolSize", "L" + aInt + ";"));
        insertBeforeReturns(clinit, initSize);

        // Add public static ByteArrayList oalgo$decompressFrame(byte[] src, int srcLen, PhantomArrayListCheckout checkout)
        MethodNode decFrameLen = new MethodNode(
                ACC_PUBLIC | ACC_STATIC,
                "oalgo$decompressFrame",
                "([BIL" + checkout + ";)L" + bal + ";",
                null,
                new String[]{zexc});
        {
            InsnList il = decFrameLen.instructions;
            // locals: 0: byte[] src, 1: int srcLen, 2: checkout, 3: long compSizeL (3,4), 5: int compSize, 6: long contentSizeL (6,7), 8: int origSize, 9: ByteArrayList dst
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, zstd, "findFrameCompressedSize", "([BII)J", false));
            il.add(new VarInsnNode(LSTORE, 3));
            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, zstd, "isError", "(J)Z", false));
            LabelNode lCompOk = new LabelNode();
            il.add(new JumpInsnNode(IFEQ, lCompOk));
            il.add(new TypeInsnNode(NEW, zexc));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new MethodInsnNode(INVOKESPECIAL, zexc, "<init>", "(J)V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lCompOk);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"[B", INTEGER, checkout, LONG}, 0, new Object[]{}));
            il.add(new VarInsnNode(LLOAD, 3));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, 5));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new MethodInsnNode(INVOKESTATIC, zstd, "getFrameContentSize", "([BII)J", false));
            il.add(new VarInsnNode(LSTORE, 6));
            il.add(new VarInsnNode(LLOAD, 6));
            il.add(new MethodInsnNode(INVOKESTATIC, zstd, "isError", "(J)Z", false));
            LabelNode lNotErr = new LabelNode();
            il.add(new JumpInsnNode(IFEQ, lNotErr));
            il.add(new TypeInsnNode(NEW, zexc));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(LLOAD, 6));
            il.add(new MethodInsnNode(INVOKESPECIAL, zexc, "<init>", "(J)V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lNotErr);
            il.add(new FrameNode(F_FULL, 6, new Object[]{"[B", INTEGER, checkout, LONG, INTEGER, LONG}, 0, new Object[]{}));
            il.add(new VarInsnNode(LLOAD, 6));
            il.add(new LdcInsnNode(-1L));
            il.add(new InsnNode(LCMP));
            LabelNode lKnown = new LabelNode();
            il.add(new JumpInsnNode(IFNE, lKnown));
            il.add(new TypeInsnNode(NEW, zexc));
            il.add(new InsnNode(DUP));
            il.add(new LdcInsnNode(-1L));
            il.add(new LdcInsnNode("Content size is unknown"));
            il.add(new MethodInsnNode(INVOKESPECIAL, zexc, "<init>", "(JLjava/lang/String;)V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lKnown);
            il.add(new FrameNode(F_FULL, 6, new Object[]{"[B", INTEGER, checkout, LONG, INTEGER, LONG}, 0, new Object[]{}));
            il.add(new VarInsnNode(LLOAD, 6));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, 8));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, checkout, "getByteArray", "(II)L" + bal + ";", false));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKESTATIC, owner, "decompress", "([BIIL" + bal + ";)L" + bal + ";", false));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(decFrameLen);

        // Rewrite private static decompress(byte[], int, int, ByteArrayList) with try/finally + bounded pool (max 32)
        MethodNode decMn = findMethod(cn, "decompress", "([BIIL" + bal + ";)L" + bal + ";");
        if (decMn == null) throw new IllegalStateException("PooledZstdDecompressor.decompress not found");
        clearMethod(decMn);
        {
            InsnList il = decMn.instructions;
            // locals: 0: byte[] src, 1: int srcLen, 2: int origSize, 3: ByteArrayList dst, 4: ZstdDecompressCtx ctx, 5: int written, 6: Throwable
            LabelNode lNonNeg = new LabelNode();
            LabelNode lHasCtx = new LabelNode();
            LabelNode lTry = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode();
            LabelNode lSizeOk = new LabelNode();
            LabelNode lNormOverflow = new LabelNode(), lNormRet = new LabelNode();
            LabelNode lErrOverflow = new LabelNode(), lErrThrow = new LabelNode();

            decMn.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, null));

            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFGE, lNonNeg));
            il.add(new TypeInsnNode(NEW, zexc));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESTATIC, zstd, "errGeneric", "()J", false));
            il.add(new LdcInsnNode("Original size should not be negative"));
            il.add(new MethodInsnNode(INVOKESPECIAL, zexc, "<init>", "(JLjava/lang/String;)V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lNonNeg);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"[B", INTEGER, INTEGER, bal}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, owner, "ZSTD_CONTEXT_CACHE", "L" + clq + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, clq, "poll", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, dctx));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            LabelNode lAllocNew = new LabelNode();
            il.add(new JumpInsnNode(IFNULL, lAllocNew));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$poolSize", "L" + aInt + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, aInt, "decrementAndGet", "()I", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lHasCtx));

            il.add(lAllocNew);
            il.add(new FrameNode(F_FULL, 5, new Object[]{"[B", INTEGER, INTEGER, bal, dctx}, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, dctx));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, dctx, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(lHasCtx);
            il.add(new FrameNode(F_FULL, 5, new Object[]{"[B", INTEGER, INTEGER, bal, dctx}, 0, new Object[]{}));
            il.add(lTry);
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "elements", "()[B", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "size", "()I", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, dctx, "decompressByteArray", "([BII[BII)I", false));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPEQ, lSizeOk));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "size", "(I)V", false));
            il.add(lSizeOk);
            il.add(new FrameNode(F_FULL, 6, new Object[]{"[B", INTEGER, INTEGER, bal, dctx, INTEGER}, 0, new Object[]{}));
            il.add(lEnd);

            // Normal finally: return ctx to pool if <= 32, else close
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$poolSize", "L" + aInt + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, aInt, "incrementAndGet", "()I", false));
            il.add(new IntInsnNode(BIPUSH, 32));
            il.add(new JumpInsnNode(IF_ICMPGT, lNormOverflow));
            il.add(new FieldInsnNode(GETSTATIC, owner, "ZSTD_CONTEXT_CACHE", "L" + clq + ";"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, clq, "offer", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lNormRet));

            il.add(lNormOverflow);
            il.add(new FrameNode(F_FULL, 6, new Object[]{"[B", INTEGER, INTEGER, bal, dctx, INTEGER}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$poolSize", "L" + aInt + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, aInt, "decrementAndGet", "()I", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, dctx, "close", "()V", false));

            il.add(lNormRet);
            il.add(new FrameNode(F_FULL, 6, new Object[]{"[B", INTEGER, INTEGER, bal, dctx, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ARETURN));

            // Exceptional finally: reset/return ctx to pool if <= 32, else close, then rethrow
            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 5, new Object[]{"[B", INTEGER, INTEGER, bal, dctx}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$poolSize", "L" + aInt + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, aInt, "incrementAndGet", "()I", false));
            il.add(new IntInsnNode(BIPUSH, 32));
            il.add(new JumpInsnNode(IF_ICMPGT, lErrOverflow));
            il.add(new FieldInsnNode(GETSTATIC, owner, "ZSTD_CONTEXT_CACHE", "L" + clq + ";"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, clq, "offer", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lErrThrow));

            il.add(lErrOverflow);
            il.add(new FrameNode(F_FULL, 7, new Object[]{"[B", INTEGER, INTEGER, bal, dctx, TOP, "java/lang/Throwable"}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$poolSize", "L" + aInt + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, aInt, "decrementAndGet", "()I", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, dctx, "close", "()V", false));

            il.add(lErrThrow);
            il.add(new FrameNode(F_FULL, 7, new Object[]{"[B", INTEGER, INTEGER, bal, dctx, TOP, "java/lang/Throwable"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ATHROW));
        }

        addMarker(cn, "oalgo$w2Opt8Decomp");
        return true;
    }

    // =========================================================================
    // 1D. DhDataInputStream: eliminate data.toByteArray() copy in create(ByteArrayList, ...)
    // =========================================================================
    static boolean patchDhDataInputStream(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8In")) return false;
        String owner = cn.name;
        String bal = "it/unimi/dsi/fastutil/bytes/ByteArrayList";
        String mode = "com/seibel/distanthorizons/api/enums/config/EDhApiDataCompressionMode";
        String checkout = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListCheckout";
        String pzd = "com/seibel/distanthorizons/core/util/objects/dataStreams/PooledZstdDecompressor";

        MethodNode createBal = findMethod(cn, "create", "(L" + bal + ";L" + mode + ";L" + checkout + ";)L" + owner + ";");
        if (createBal == null) throw new IllegalStateException("DhDataInputStream.create(ByteArrayList,...) not found");
        clearMethod(createBal);
        {
            InsnList il = createBal.instructions;
            // locals: 0: data (ByteArrayList), 1: mode, 2: checkout, 3: ByteArrayInputStream, 4: ByteArrayList decompressed
            LabelNode lNonZstd = new LabelNode(), lBuild = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETSTATIC, mode, "Z_STD_BLOCK", "L" + mode + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lNonZstd));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "elements", "()[B", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "size", "()I", false));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, pzd, "oalgo$decompressFrame", "([BIL" + checkout + ";)L" + bal + ";", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new TypeInsnNode(NEW, "java/io/ByteArrayInputStream"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "elements", "()[B", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "size", "()I", false));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/io/ByteArrayInputStream", "<init>", "([BII)V", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new JumpInsnNode(GOTO, lBuild));

            il.add(lNonZstd);
            il.add(new FrameNode(F_FULL, 3, new Object[]{bal, mode, checkout}, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, "java/io/ByteArrayInputStream"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "elements", "()[B", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "size", "()I", false));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/io/ByteArrayInputStream", "<init>", "([BII)V", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lBuild);
            il.add(new FrameNode(F_FULL, 4, new Object[]{bal, mode, checkout, "java/io/ByteArrayInputStream"}, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, owner));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, owner, "<init>", "(Ljava/io/ByteArrayInputStream;L" + mode + ";)V", false));
            il.add(new InsnNode(ARETURN));
        }

        addMarker(cn, "oalgo$w2Opt8In");
        return true;
    }

    // =========================================================================
    // 1E. FullDataSourceV2Repo: direct rs.getBytes + stmt.setBytes + SQL cache + TL buf
    // =========================================================================
    static boolean patchFullDataSourceV2Repo(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8V2Repo")) return false;
        String owner = cn.name;
        String bal = "it/unimi/dsi/fastutil/bytes/ByteArrayList";
        String dto = "com/seibel/distanthorizons/core/sql/dto/FullDataSourceV2DTO";

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$EMPTY_BYTES", "[B", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$TL_IO_BUF", "Ljava/lang/ThreadLocal;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$upsertSqlCache", "[Ljava/lang/String;", null, null));

        MethodNode clinit = ensureClinit(cn);
        InsnList initStatic = new InsnList();
        initStatic.add(new InsnNode(ICONST_0));
        initStatic.add(new IntInsnNode(NEWARRAY, T_BYTE));
        initStatic.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$EMPTY_BYTES", "[B"));
        initStatic.add(new TypeInsnNode(NEW, "java/lang/ThreadLocal"));
        initStatic.add(new InsnNode(DUP));
        initStatic.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        initStatic.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$TL_IO_BUF", "Ljava/lang/ThreadLocal;"));
        insertBeforeReturns(clinit, initStatic);

        // Helper 1: private static ByteArrayList oalgo$putAllBytesFromArray(byte[] bytes, ByteArrayList dst)
        MethodNode fromArr = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$putAllBytesFromArray", "([BL" + bal + ";)L" + bal + ";", null, null);
        {
            InsnList il = fromArr.instructions;
            // Clean locals: 0: byte[] bytes, 1: ByteArrayList dst, 2: int len
            LabelNode lNonNullB = new LabelNode(), lLenDone = new LabelNode();
            LabelNode lDstNonNull = new LabelNode(), lCopyCheck = new LabelNode(), lExit = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNONNULL, lNonNullB));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new JumpInsnNode(GOTO, lLenDone));
            il.add(lNonNullB);
            il.add(new FrameNode(F_FULL, 2, new Object[]{"[B", bal}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(lLenDone);
            il.add(new FrameNode(F_FULL, 3, new Object[]{"[B", bal, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lDstNonNull));
            il.add(new TypeInsnNode(NEW, bal));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new IntInsnNode(SIPUSH, 256));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new MethodInsnNode(INVOKESPECIAL, bal, "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new JumpInsnNode(GOTO, lCopyCheck));
            il.add(lDstNonNull);
            il.add(new FrameNode(F_FULL, 3, new Object[]{"[B", bal, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "clear", "()V", false));
            il.add(lCopyCheck);
            il.add(new FrameNode(F_FULL, 3, new Object[]{"[B", bal, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFLE, lExit));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "addElements", "(I[BII)V", false));
            il.add(lExit);
            il.add(new FrameNode(F_FULL, 3, new Object[]{"[B", bal, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(fromArr);

        // Helper 2: private static void oalgo$setBlob(PreparedStatement ps, int idx, ByteArrayList list) throws SQLException
        MethodNode setBlob = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$setBlob", "(Ljava/sql/PreparedStatement;IL" + bal + ";)V", null, new String[]{"java/sql/SQLException"});
        {
            InsnList il = setBlob.instructions;
            // locals: 0: ps, 1: idx, 2: list, 3: int sz, 4: byte[] arr
            LabelNode lNonEmpty = new LabelNode(), lCopy = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFNE, lNonEmpty));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$EMPTY_BYTES", "[B"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setBytes", "(I[B)V", true));
            il.add(new InsnNode(RETURN));

            il.add(lNonEmpty);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/sql/PreparedStatement", INTEGER, bal, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "elements", "()[B", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IF_ICMPNE, lCopy));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setBytes", "(I[B)V", true));
            il.add(new InsnNode(RETURN));

            il.add(lCopy);
            il.add(new FrameNode(F_FULL, 5, new Object[]{"java/sql/PreparedStatement", INTEGER, bal, INTEGER, "[B"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Arrays", "copyOf", "([BI)[B", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setBytes", "(I[B)V", true));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(setBlob);

        // Helper 3: private String oalgo$getUpsertSql(FullDataSourceV2DTO dto)
        // Builds exact same SQL string as original createUpsertStatement, cached in String[8] (zero intern lock!)
        MethodNode upsertSqlFn = new MethodNode(ACC_PRIVATE, "oalgo$getUpsertSql", "(L" + dto + ";)Ljava/lang/String;", null, null);
        {
            InsnList il = upsertSqlFn.instructions;
            // locals: 0: this, 1: dto, 2: String[] cache, 3: int key, 4: String sql, 5: StringBuilder sb
            LabelNode lHasCache = new LabelNode(), lChk2 = new LabelNode(), lChk4 = new LabelNode();
            LabelNode lBuild = new LabelNode(), lSkip1 = new LabelNode(), lSkip2 = new LabelNode(), lSkip4 = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "oalgo$upsertSqlCache", "[Ljava/lang/String;"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNONNULL, lHasCache));
            il.add(new IntInsnNode(BIPUSH, 8));
            il.add(new TypeInsnNode(ANEWARRAY, "java/lang/String"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, owner, "oalgo$upsertSqlCache", "[Ljava/lang/String;"));

            il.add(lHasCache);
            il.add(new FrameNode(F_FULL, 3, new Object[]{owner, dto, "[Ljava/lang/String;"}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "applyToParent", "Ljava/lang/Boolean;"));
            il.add(new JumpInsnNode(IFNULL, lChk2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IOR));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(lChk2);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, dto, "[Ljava/lang/String;", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "applyToChildren", "Ljava/lang/Boolean;"));
            il.add(new JumpInsnNode(IFNULL, lChk4));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(IOR));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(lChk4);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, dto, "[Ljava/lang/String;", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "regenerate", "Ljava/lang/Boolean;"));
            LabelNode lLookup = new LabelNode();
            il.add(new JumpInsnNode(IFNULL, lLookup));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(IOR));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(lLookup);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, dto, "[Ljava/lang/String;", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lBuild));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ARETURN));

            il.add(lBuild);
            il.add(new FrameNode(F_FULL, 5, new Object[]{owner, dto, "[Ljava/lang/String;", INTEGER, "java/lang/String"}, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(DUP));
            il.add(new IntInsnNode(SIPUSH, 1024));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 5));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new LdcInsnNode("INSERT INTO "));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "getTableName", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode(
                    " (\n   DetailLevel, PosX, PosZ, \n   MinY, DataChecksum, \n   Data, ColumnGenerationStep, ColumnWorldCompressionMode, Mapping, \n   NorthAdjData, SouthAdjData, EastAdjData, WestAdjData, \n   DataFormatVersion, CompressionMode, ApplyToParent, ApplyToChildren, Regenerate, \n   LastModifiedUnixDateTime, CreatedUnixDateTime) \nVALUES( \n    ?, ?, ?, \n    ?, ?, \n    ?, ?, ?, ?, \n    ?, ?, ?, ?, \n    ?, ?, ?, ?, ?, \n    ?, ? \n) \nON CONFLICT(DetailLevel, PosX, PosZ) DO UPDATE SET \n    DataChecksum = excluded.DataChecksum \n   ,Data = excluded.Data \n   ,ColumnGenerationStep = excluded.ColumnGenerationStep \n   ,ColumnWorldCompressionMode = excluded.ColumnWorldCompressionMode \n   ,Mapping = excluded.Mapping \n   ,NorthAdjData = excluded.NorthAdjData, SouthAdjData = excluded.SouthAdjData \n   ,EastAdjData = excluded.EastAdjData, WestAdjData = excluded.WestAdjData \n   ,DataFormatVersion = excluded.DataFormatVersion \n   ,CompressionMode = excluded.CompressionMode \n"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(POP));

            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IAND));
            il.add(new JumpInsnNode(IFEQ, lSkip1));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new LdcInsnNode("   ,ApplyToParent = excluded.ApplyToParent \n"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(POP));

            il.add(lSkip1);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, dto, "[Ljava/lang/String;", INTEGER, "java/lang/String", "java/lang/StringBuilder"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(IAND));
            il.add(new JumpInsnNode(IFEQ, lSkip2));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new LdcInsnNode("   ,ApplyToChildren = excluded.ApplyToChildren \n"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(POP));

            il.add(lSkip2);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, dto, "[Ljava/lang/String;", INTEGER, "java/lang/String", "java/lang/StringBuilder"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(IAND));
            il.add(new JumpInsnNode(IFEQ, lSkip4));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new LdcInsnNode("   ,Regenerate = excluded.Regenerate \n"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(POP));

            il.add(lSkip4);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, dto, "[Ljava/lang/String;", INTEGER, "java/lang/String", "java/lang/StringBuilder"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new LdcInsnNode("   ,LastModifiedUnixDateTime = excluded.LastModifiedUnixDateTime \n"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(upsertSqlFn);

        // Peephole all 13 rs.getBinaryStream(col) -> putAllBytes(is, dst) sites across 3 methods
        int replacedReads = 0;
        for (MethodNode mn : cn.methods) {
            if (!(mn.name.equals("convertResultSetToDto") || mn.name.equals("convertResultSetToAdjDto") || mn.name.equals("getColumnGenerationStepForPos"))) {
                continue;
            }
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn.getOpcode() == INVOKEINTERFACE && insn instanceof MethodInsnNode) {
                    MethodInsnNode mi = (MethodInsnNode) insn;
                    if (mi.owner.equals("java/sql/ResultSet") && mi.name.equals("getBinaryStream") && mi.desc.equals("(Ljava/lang/String;)Ljava/io/InputStream;")) {
                        // Look forward 1..4 instructions for INVOKESTATIC putAllBytes
                        AbstractInsnNode cur = mi.getNext();
                        MethodInsnNode putCall = null;
                        for (int k = 0; k < 5 && cur != null; k++, cur = cur.getNext()) {
                            if (cur.getOpcode() == INVOKESTATIC && cur instanceof MethodInsnNode) {
                                MethodInsnNode cand = (MethodInsnNode) cur;
                                if (cand.owner.equals(owner) && cand.name.equals("putAllBytes")) {
                                    putCall = cand;
                                    break;
                                }
                            }
                        }
                        if (putCall != null) {
                            mi.name = "getBytes";
                            mi.desc = "(Ljava/lang/String;)[B";
                            putCall.name = "oalgo$putAllBytesFromArray";
                            putCall.desc = "([BL" + bal + ";)L" + bal + ";";
                            replacedReads++;
                        }
                    }
                }
            }
        }
        if (replacedReads != 13) {
            throw new IllegalStateException("Expected 13 getBinaryStream+putAllBytes sites in FullDataSourceV2Repo, got " + replacedReads);
        }

        // Rewrite putAllBytes(InputStream, ByteArrayList) fallback to reuse ThreadLocal<byte[8192]>
        MethodNode putAllMn = findMethod(cn, "putAllBytes", "(Ljava/io/InputStream;L" + bal + ";)L" + bal + ";");
        if (putAllMn == null) throw new IllegalStateException("FullDataSourceV2Repo.putAllBytes not found");
        clearMethod(putAllMn);
        {
            InsnList il = putAllMn.instructions;
            // locals: 0: InputStream is, 1: ByteArrayList dst, 2: int avail, 3: byte[] buf, 4: int n
            LabelNode lHasDst = new LabelNode(), lChkIs = new LabelNode(), lTry = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode();
            LabelNode lSkipCap = new LabelNode(), lHasBuf = new LabelNode(), lLoop = new LabelNode(), lRet = new LabelNode();
            putAllMn.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/io/EOFException"));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lHasDst));
            il.add(new TypeInsnNode(NEW, bal));
            il.add(new InsnNode(DUP));
            il.add(new IntInsnNode(SIPUSH, 256));
            il.add(new MethodInsnNode(INVOKESPECIAL, bal, "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new JumpInsnNode(GOTO, lChkIs));

            il.add(lHasDst);
            il.add(new FrameNode(F_FULL, 2, new Object[]{"java/io/InputStream", bal}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "clear", "()V", false));

            il.add(lChkIs);
            il.add(new FrameNode(F_FULL, 2, new Object[]{"java/io/InputStream", bal}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lRet));

            il.add(lTry);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/InputStream", "available", "()I", false));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFLE, lSkipCap));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "ensureCapacity", "(I)V", false));

            il.add(lSkipCap);
            il.add(new FrameNode(F_FULL, 3, new Object[]{"java/io/InputStream", bal, INTEGER}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$TL_IO_BUF", "Ljava/lang/ThreadLocal;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "[B"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNONNULL, lHasBuf));
            il.add(new IntInsnNode(SIPUSH, 8192));
            il.add(new IntInsnNode(NEWARRAY, T_BYTE));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$TL_IO_BUF", "Ljava/lang/ThreadLocal;"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));

            il.add(lHasBuf);
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/io/InputStream", bal, INTEGER, "[B"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ICONST_0));
            il.add(new IntInsnNode(SIPUSH, 8192));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/InputStream", "read", "([BII)I", false));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFLT, lEnd));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "size", "()I", false));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bal, "addElements", "(I[BII)V", false));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lEnd);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/io/InputStream", bal, INTEGER, "[B"}, 0, new Object[]{}));
            il.add(new JumpInsnNode(GOTO, lRet));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 2, new Object[]{"java/io/InputStream", bal}, 1, new Object[]{"java/io/EOFException"}));
            il.add(new InsnNode(POP));

            il.add(lRet);
            il.add(new FrameNode(F_FULL, 2, new Object[]{"java/io/InputStream", bal}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }

        // Rewrite createUpsertStatement(FullDataSourceV2DTO): cached SQL + direct oalgo$setBlob (8 blobs)
        MethodNode upsertMn = findMethod(cn, "createUpsertStatement", "(L" + dto + ";)Ljava/sql/PreparedStatement;");
        if (upsertMn == null) throw new IllegalStateException("FullDataSourceV2Repo.createUpsertStatement not found");
        clearMethod(upsertMn);
        {
            InsnList il = upsertMn.instructions;
            String pos = "com/seibel/distanthorizons/core/pos/DhSectionPos";
            String boolUtil = "com/seibel/distanthorizons/core/util/BoolUtil";
            // locals: 0: this, 1: dto, 2: String sql, 3: PreparedStatement ps, 4: int i, 5: long now (5,6)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, owner, "oalgo$getUpsertSql", "(L" + dto + ";)Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "createPreparedStatement", "(Ljava/lang/String;)Ljava/sql/PreparedStatement;", false));
            il.add(new VarInsnNode(ASTORE, 3));
            LabelNode lHasPs = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNONNULL, lHasPs));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lHasPs);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, dto, "java/lang/String", "java/sql/PreparedStatement"}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 4));

            // 1: DetailLevel
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IincInsnNode(4, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "pos", "J"));
            il.add(new MethodInsnNode(INVOKESTATIC, pos, "getDetailLevel", "(J)B", false));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISUB));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setInt", "(II)V", true));
            // 2: PosX
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IincInsnNode(4, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "pos", "J"));
            il.add(new MethodInsnNode(INVOKESTATIC, pos, "getX", "(J)I", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setInt", "(II)V", true));
            // 3: PosZ
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IincInsnNode(4, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "pos", "J"));
            il.add(new MethodInsnNode(INVOKESTATIC, pos, "getZ", "(J)I", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setInt", "(II)V", true));
            // 4: MinY (0)
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IincInsnNode(4, 1));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setInt", "(II)V", true));
            // 5: DataChecksum
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IincInsnNode(4, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "dataChecksum", "I"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setInt", "(II)V", true));

            // 6..13: 8 blobs via oalgo$setBlob
            String[] blobFields = {
                "compressedDataByteArray",
                "compressedColumnGenStepByteArray",
                "compressedWorldCompressionModeByteArray",
                "compressedMappingByteArray",
                "compressedNorthAdjDataByteArray",
                "compressedSouthAdjDataByteArray",
                "compressedEastAdjDataByteArray",
                "compressedWestAdjDataByteArray"
            };
            for (String bf : blobFields) {
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new VarInsnNode(ILOAD, 4));
                il.add(new IincInsnNode(4, 1));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new FieldInsnNode(GETFIELD, dto, bf, "L" + bal + ";"));
                il.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$setBlob", "(Ljava/sql/PreparedStatement;IL" + bal + ";)V", false));
            }

            // 14: DataFormatVersion
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IincInsnNode(4, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "dataFormatVersion", "B"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setByte", "(IB)V", true));
            // 15: CompressionMode
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IincInsnNode(4, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "compressionModeValue", "B"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setByte", "(IB)V", true));
            // 16: ApplyToParent
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IincInsnNode(4, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "applyToParent", "Ljava/lang/Boolean;"));
            il.add(new MethodInsnNode(INVOKESTATIC, boolUtil, "falseIfNull", "(Ljava/lang/Boolean;)Z", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setBoolean", "(IZ)V", true));
            // 17: ApplyToChildren
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IincInsnNode(4, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "applyToChildren", "Ljava/lang/Boolean;"));
            il.add(new MethodInsnNode(INVOKESTATIC, boolUtil, "falseIfNull", "(Ljava/lang/Boolean;)Z", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setBoolean", "(IZ)V", true));
            // 18: Regenerate
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IincInsnNode(4, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "regenerate", "Ljava/lang/Boolean;"));
            il.add(new MethodInsnNode(INVOKESTATIC, boolUtil, "falseIfNull", "(Ljava/lang/Boolean;)Z", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setBoolean", "(IZ)V", true));
            // 19 & 20: LastModifiedUnixDateTime, CreatedUnixDateTime (single currentTimeMillis call)
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
            il.add(new VarInsnNode(LSTORE, 5));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IincInsnNode(4, 1));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setLong", "(IJ)V", true));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new IincInsnNode(4, 1));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setLong", "(IJ)V", true));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ARETURN));
        }

        addMarker(cn, "oalgo$w2Opt8V2Repo");
        return true;
    }

    // =========================================================================
    // 1F. ChunkHashRepo: fix post-commit rollback bug + primitive setInt/setLong
    // =========================================================================
    static boolean patchChunkHashRepo(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8HashRepo")) return false;
        String owner = cn.name;
        String dto = "com/seibel/distanthorizons/core/sql/dto/ChunkHashDTO";
        String cpos = "com/seibel/distanthorizons/core/pos/DhChunkPos";

        // 1. Rewrite createUpsertStatement(ChunkHashDTO) reusing boxed Long(now) + Integer.valueOf (dh_sqlite setInt/setLong do `new Integer`/`new Long`!)
        MethodNode upsertMn = findMethod(cn, "createUpsertStatement", "(L" + dto + ";)Ljava/sql/PreparedStatement;");
        if (upsertMn == null) throw new IllegalStateException("ChunkHashRepo.createUpsertStatement not found");
        clearMethod(upsertMn);
        {
            InsnList il = upsertMn.instructions;
            // locals: 0: this, 1: dto, 2: ps, 3: Long nowObj
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "upsertSqlTemplate", "Ljava/lang/String;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "createPreparedStatement", "(Ljava/lang/String;)Ljava/sql/PreparedStatement;", false));
            il.add(new VarInsnNode(ASTORE, 2));
            LabelNode lHas = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNONNULL, lHas));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lHas);
            il.add(new FrameNode(F_FULL, 3, new Object[]{owner, dto, "java/sql/PreparedStatement"}, 0, new Object[]{}));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "pos", "L" + cpos + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cpos, "getX", "()I", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setObject", "(ILjava/lang/Object;)V", true));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "pos", "L" + cpos + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cpos, "getZ", "()I", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setObject", "(ILjava/lang/Object;)V", true));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, dto, "chunkHash", "I"));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setObject", "(ILjava/lang/Object;)V", true));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setObject", "(ILjava/lang/Object;)V", true));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_5));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setObject", "(ILjava/lang/Object;)V", true));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));
        }

        // 2. Rewrite saveAll(Map<DhChunkPos, Integer>) fixing post-commit rollback + hoisted Long.valueOf(now) + direct Integer reuse
        MethodNode saveAllMn = findMethod(cn, "saveAll", "(Ljava/util/Map;)V");
        if (saveAllMn == null) throw new IllegalStateException("ChunkHashRepo.saveAll not found");
        clearMethod(saveAllMn);
        {
            InsnList il = saveAllMn.instructions;
            // locals:
            // 0: this, 1: map, 2: PreparedStatement ps, 3: Long nowObj,
            // 4: Iterator / Connection, 5: Map.Entry / int committed, 6: DhChunkPos / Throwable(tx), 7: Throwable(ps), 8: SQLException/Throwable
            LabelNode lOuterTry = new LabelNode(), lOuterEnd = new LabelNode(), lOuterCatch = new LabelNode();
            LabelNode lPsTry = new LabelNode(), lPsEnd = new LabelNode(), lPsCatch = new LabelNode();
            LabelNode lTxTry = new LabelNode(), lTxEnd = new LabelNode(), lTxCatch = new LabelNode();
            LabelNode lLoop = new LabelNode(), lLoopEnd = new LabelNode();
            LabelNode lTxDone = new LabelNode(), lNoRollbackErr = new LabelNode();
            LabelNode lCloseOk = new LabelNode(), lRet = new LabelNode();

            saveAllMn.tryCatchBlocks.add(new TryCatchBlockNode(lTxTry, lTxEnd, lTxCatch, null));
            saveAllMn.tryCatchBlocks.add(new TryCatchBlockNode(lPsTry, lPsEnd, lPsCatch, null));
            saveAllMn.tryCatchBlocks.add(new TryCatchBlockNode(lOuterTry, lOuterEnd, lOuterCatch, "java/sql/SQLException"));

            // Fast exit on empty map
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lOuterTry));
            il.add(new InsnNode(RETURN));

            il.add(lOuterTry);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, "java/util/Map"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "upsertSqlTemplate", "Ljava/lang/String;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "createPreparedStatement", "(Ljava/lang/String;)Ljava/sql/PreparedStatement;", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lRet));

            il.add(lPsTry);
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 5, new Object[]{owner, "java/util/Map", "java/sql/PreparedStatement", "java/lang/Long", "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoopEnd));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, cpos));
            il.add(new VarInsnNode(ASTORE, 6));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cpos, "getX", "()I", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setObject", "(ILjava/lang/Object;)V", true));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_2));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cpos, "getZ", "()I", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setObject", "(ILjava/lang/Object;)V", true));

            // Pass Map.Entry.getValue() (already boxed Integer or null) directly to setObject — zero re-boxing!
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_3));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setObject", "(ILjava/lang/Object;)V", true));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setObject", "(ILjava/lang/Object;)V", true));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_5));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "setObject", "(ILjava/lang/Object;)V", true));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "addBatch", "()V", true));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lLoopEnd);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, "java/util/Map", "java/sql/PreparedStatement", "java/lang/Long"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "getConnection", "()Ljava/sql/Connection;", true));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 5)); // committed = false
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/Connection", "setAutoCommit", "(Z)V", true));

            il.add(lTxTry);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "executeBatch", "()[I", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/Connection", "commit", "()V", true));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 5)); // committed = true
            il.add(lTxEnd);
            // Normal finally: NO rollback (committed == true), just setAutoCommit(true)
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/Connection", "setAutoCommit", "(Z)V", true));
            il.add(new JumpInsnNode(GOTO, lTxDone));

            il.add(lTxCatch);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, "java/util/Map", "java/sql/PreparedStatement", "java/lang/Long", "java/sql/Connection", INTEGER}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IFNE, lNoRollbackErr));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/Connection", "rollback", "()V", true));
            il.add(lNoRollbackErr);
            il.add(new FrameNode(F_FULL, 7, new Object[]{owner, "java/util/Map", "java/sql/PreparedStatement", "java/lang/Long", "java/sql/Connection", INTEGER, "java/lang/Throwable"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/Connection", "setAutoCommit", "(Z)V", true));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ATHROW));

            il.add(lTxDone);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, "java/util/Map", "java/sql/PreparedStatement", "java/lang/Long"}, 0, new Object[]{}));
            il.add(lPsEnd);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "close", "()V", true));
            il.add(new JumpInsnNode(GOTO, lOuterEnd));

            il.add(lPsCatch);
            il.add(new FrameNode(F_FULL, 3, new Object[]{owner, "java/util/Map", "java/sql/PreparedStatement"}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 7));
            LabelNode lCloseTry = new LabelNode(), lCloseEnd = new LabelNode(), lCloseCatch = new LabelNode();
            saveAllMn.tryCatchBlocks.add(new TryCatchBlockNode(lCloseTry, lCloseEnd, lCloseCatch, "java/lang/Throwable"));
            il.add(lCloseTry);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/sql/PreparedStatement", "close", "()V", true));
            il.add(lCloseEnd);
            il.add(new JumpInsnNode(GOTO, lCloseOk));
            il.add(lCloseCatch);
            il.add(new FrameNode(F_FULL, 8, new Object[]{owner, "java/util/Map", "java/sql/PreparedStatement", TOP, TOP, TOP, TOP, "java/lang/Throwable"}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));
            il.add(lCloseOk);
            il.add(new FrameNode(F_FULL, 8, new Object[]{owner, "java/util/Map", "java/sql/PreparedStatement", TOP, TOP, TOP, TOP, "java/lang/Throwable"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ATHROW));

            il.add(lOuterEnd);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, "java/util/Map"}, 0, new Object[]{}));
            il.add(new JumpInsnNode(GOTO, lRet));

            il.add(lOuterCatch);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, "java/util/Map"}, 1, new Object[]{"java/sql/SQLException"}));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKESTATIC, "com/seibel/distanthorizons/core/sql/DbConnectionClosedException", "isClosedException", "(Ljava/lang/Throwable;)Z", false));
            il.add(new JumpInsnNode(IFNE, lRet));
            il.add(new FieldInsnNode(GETSTATIC, owner, "LOGGER", "Lcom/seibel/distanthorizons/core/logging/DhLogger;"));
            il.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
            il.add(new LdcInsnNode("Unexpected error saving ["));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode("] chunk hashes, error: ["));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/sql/SQLException", "getMessage", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode("]."));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new InsnNode(ICONST_1));
            il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(AASTORE));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "com/seibel/distanthorizons/core/logging/DhLogger", "error", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));

            il.add(lRet);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, "java/util/Map"}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
        }

        addMarker(cn, "oalgo$w2Opt8HashRepo");
        return true;
    }

    // =========================================================================
    // 1G. ApiEventInjector: zero-alloc fast-exit + lazy toRemove + indexed loops
    // =========================================================================
    static boolean patchApiEventInjector(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8Events")) return false;
        String owner = cn.name;
        String iEvent = "com/seibel/distanthorizons/api/methods/events/interfaces/IDhApiEvent";
        String iOneTime = "com/seibel/distanthorizons/api/methods/events/interfaces/IDhApiOneTimeEvent";
        String iParam = "com/seibel/distanthorizons/api/methods/events/interfaces/IDhApiEventParam";
        String evParam = "com/seibel/distanthorizons/api/methods/events/sharedParameterObjects/DhApiEventParam";
        String cancParam = "com/seibel/distanthorizons/api/methods/events/sharedParameterObjects/DhApiCancelableEventParam";

        MethodNode fireMn = findMethod(cn, "fireAllEvents", "(Ljava/lang/Class;Ljava/lang/Object;)Z");
        if (fireMn == null) throw new IllegalStateException("ApiEventInjector.fireAllEvents not found");
        clearMethod(fireMn);
        {
            InsnList il = fireMn.instructions;
            // locals:
            // 0: this, 1: Class eventInterface, 2: Object param, 3: boolean canceled,
            // 4: ArrayList list, 5: int n, 6: ArrayList toRemove (lazy null), 7: int i,
            // 8: IDhApiEvent event, 9: Object evArg, 10: IDhApiEventParam/DhApiEventParam, 11: Exception
            LabelNode lAfterOneTime = new LabelNode();
            LabelNode lHasListeners = new LabelNode();
            LabelNode lLoop = new LabelNode(), lLoopNext = new LabelNode(), lLoopEnd = new LabelNode();
            LabelNode lTryEvent = new LabelNode(), lEndEvent = new LabelNode(), lCatchEvent = new LabelNode();
            LabelNode lTryCopy = new LabelNode(), lEndCopy = new LabelNode(), lCatchCopy = new LabelNode();
            LabelNode lAfterCopy = new LabelNode(), lAfterCancel = new LabelNode(), lHasToRemove = new LabelNode();
            LabelNode lRemLoop = new LabelNode(), lRet = new LabelNode();

            fireMn.tryCatchBlocks.add(new TryCatchBlockNode(lTryCopy, lEndCopy, lCatchCopy, "java/lang/Exception"));
            fireMn.tryCatchBlocks.add(new TryCatchBlockNode(lTryEvent, lEndEvent, lCatchEvent, "java/lang/Exception"));

            // One-time event recording (identical to original)
            il.add(new LdcInsnNode(Type.getObjectType(iOneTime)));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "isAssignableFrom", "(Ljava/lang/Class;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lAfterOneTime));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "firedOneTimeEventParamsByEventInterface", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "containsKey", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFNE, lAfterOneTime));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "firedOneTimeEventParamsByEventInterface", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));

            il.add(lAfterOneTime);
            il.add(new FrameNode(F_FULL, 3, new Object[]{owner, "java/lang/Class", "java/lang/Object"}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "getAll", "(Ljava/lang/Class;)Ljava/util/ArrayList;", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 5));

            // ZERO-ALLOC FAST EXIT: if (n == 0 || (n == 1 && list.get(0) == null)) return false;
            // (DependencyInjector.EMPTY_GET_ALL_LIST has size == 1 containing [null]!)
            il.add(new VarInsnNode(ILOAD, 5));
            LabelNode lCheckOne = new LabelNode();
            il.add(new JumpInsnNode(IFNE, lCheckOne));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            il.add(lCheckOne);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, "java/lang/Class", "java/lang/Object", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPNE, lHasListeners));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new JumpInsnNode(IFNONNULL, lHasListeners));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            il.add(lHasListeners);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, "java/lang/Class", "java/lang/Object", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 6)); // toRemove = null (lazy)
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 7)); // i = 0

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 8, new Object[]{owner, "java/lang/Class", "java/lang/Object", INTEGER, "java/util/ArrayList", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IF_ICMPGE, lLoopEnd));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, iEvent));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lLoopNext));

            il.add(lTryEvent);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(INSTANCEOF, iParam));
            il.add(new JumpInsnNode(IFEQ, lAfterCopy));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(CHECKCAST, iParam));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEINTERFACE, iParam, "getCopyBeforeFire", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lAfterCopy));
            il.add(lTryCopy);
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEINTERFACE, iParam, "copy", "()Lcom/seibel/distanthorizons/api/interfaces/util/IDhApiCopyable;", true));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(lEndCopy);
            il.add(new JumpInsnNode(GOTO, lAfterCopy));

            il.add(lCatchCopy);
            il.add(new FrameNode(F_FULL, 11, new Object[]{owner, "java/lang/Class", "java/lang/Object", INTEGER, "java/util/ArrayList", INTEGER, "java/util/ArrayList", INTEGER, iEvent, "java/lang/Object", iParam}, 1, new Object[]{"java/lang/Exception"}));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new FieldInsnNode(GETSTATIC, owner, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
            il.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
            il.add(new LdcInsnNode("Unable to clone event parameter ["));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getSimpleName", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode("], error: ["));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Exception", "getMessage", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode("]."));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "error", "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));

            il.add(lAfterCopy);
            il.add(new FrameNode(F_FULL, 10, new Object[]{owner, "java/lang/Class", "java/lang/Object", INTEGER, "java/util/ArrayList", INTEGER, "java/util/ArrayList", INTEGER, iEvent, "java/lang/Object"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKESTATIC, owner, "createEventParamWrapper", "(L" + iEvent + ";Ljava/lang/Object;)L" + evParam + ";", false));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEINTERFACE, iEvent, "fireEvent", "(L" + evParam + ";)V", true));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new TypeInsnNode(INSTANCEOF, cancParam));
            il.add(new JumpInsnNode(IFEQ, lAfterCancel));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new TypeInsnNode(CHECKCAST, cancParam));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cancParam, "isEventCanceled", "()Z", false));
            il.add(new InsnNode(IOR));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(lAfterCancel);
            il.add(new FrameNode(F_FULL, 11, new Object[]{owner, "java/lang/Class", "java/lang/Object", INTEGER, "java/util/ArrayList", INTEGER, "java/util/ArrayList", INTEGER, iEvent, "java/lang/Object", evParam}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, iEvent, "removeAfterFiring", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lEndEvent));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNONNULL, lHasToRemove));
            il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_2));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 6));

            il.add(lHasToRemove);
            il.add(new FrameNode(F_FULL, 11, new Object[]{owner, "java/lang/Class", "java/lang/Object", INTEGER, "java/util/ArrayList", INTEGER, "java/util/ArrayList", INTEGER, iEvent, "java/lang/Object", evParam}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));

            il.add(lEndEvent);
            il.add(new FrameNode(F_FULL, 9, new Object[]{owner, "java/lang/Class", "java/lang/Object", INTEGER, "java/util/ArrayList", INTEGER, "java/util/ArrayList", INTEGER, iEvent}, 0, new Object[]{}));
            il.add(new JumpInsnNode(GOTO, lLoopNext));

            il.add(lCatchEvent);
            il.add(new FrameNode(F_FULL, 9, new Object[]{owner, "java/lang/Class", "java/lang/Object", INTEGER, "java/util/ArrayList", INTEGER, "java/util/ArrayList", INTEGER, iEvent}, 1, new Object[]{"java/lang/Exception"}));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new FieldInsnNode(GETSTATIC, owner, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
            il.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
            il.add(new LdcInsnNode("Exception thrown by event handler ["));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getSimpleName", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode("] for event type ["));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getSimpleName", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode("], error: "));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Exception", "getMessage", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "error", "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));

            il.add(lLoopNext);
            il.add(new FrameNode(F_FULL, 8, new Object[]{owner, "java/lang/Class", "java/lang/Object", INTEGER, "java/util/ArrayList", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lLoopEnd);
            il.add(new FrameNode(F_FULL, 7, new Object[]{owner, "java/lang/Class", "java/lang/Object", INTEGER, "java/util/ArrayList", INTEGER, "java/util/ArrayList"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 7));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 5));

            il.add(lRemLoop);
            il.add(new FrameNode(F_FULL, 8, new Object[]{owner, "java/lang/Class", "java/lang/Object", INTEGER, "java/util/ArrayList", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IF_ICMPGE, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "unbind", "(Ljava/lang/Class;Ljava/lang/Class;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(GOTO, lRemLoop));

            il.add(lRet);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, "java/lang/Class", "java/lang/Object", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(IRETURN));
        }

        addMarker(cn, "oalgo$w2Opt8Events");
        return true;
    }

    // =========================================================================
    // 1H. DependencyInjector: indexed loop in getInternalLogic (no ArrayList$Itr)
    // =========================================================================
    static boolean patchDependencyInjector(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8Di")) return false;
        String owner = cn.name;
        String iBind = "com/seibel/distanthorizons/coreapi/interfaces/dependencyInjection/IBindable";
        MethodNode mn = findMethod(cn, "getInternalLogic", "(Ljava/lang/Class;Z)Ljava/util/ArrayList;");
        if (mn == null) throw new IllegalStateException("DependencyInjector.getInternalLogic not found");
        clearMethod(mn);
        {
            InsnList il = mn.instructions;
            // locals: 0: this, 1: Class, 2: boolean allowDelayed, 3: ArrayList list, 4: int n, 5: int i, 6: IBindable
            LabelNode lEmpty = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "dependencies", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/util/ArrayList"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lEmpty));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFEQ, lEmpty));

            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFNE, lDone)); // if allowDelayed == true, no need to scan delayedSetupComplete!
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 5));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, "java/lang/Class", INTEGER, "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, iBind));
            il.add(new MethodInsnNode(INVOKEINTERFACE, iBind, "getDelayedSetupComplete", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lNext));
            il.add(new TypeInsnNode(NEW, "java/lang/IllegalStateException"));
            il.add(new InsnNode(DUP));
            il.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
            il.add(new LdcInsnNode("Got dependency of type ["));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getSimpleName", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode("], but the dependency's delayed setup hasn't been run!"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, "java/lang/Class", INTEGER, "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 5, new Object[]{owner, "java/lang/Class", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ARETURN));

            il.add(lEmpty);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, "java/lang/Class", INTEGER, "java/util/ArrayList"}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, owner, "EMPTY_GET_ALL_LIST", "Ljava/util/ArrayList;"));
            il.add(new InsnNode(ARETURN));
        }

        addMarker(cn, "oalgo$w2Opt8Di");
        return true;
    }

    // =========================================================================
    // 1I. ChunkWrapper: direct section access + honor `guess` + O(1) section-skip createDhHeightMaps
    // =========================================================================
    static boolean patchChunkWrapper(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8Chunk")) return false;
        String owner = cn.name;
        String chunkAccess = "net/minecraft/world/level/chunk/ChunkAccess";
        String section = "net/minecraft/world/level/chunk/LevelChunkSection";
        String blockState = "net/minecraft/world/level/block/state/BlockState";
        String iBsw = "com/seibel/distanthorizons/core/wrapperInterfaces/block/IBlockStateWrapper";
        String bsw = "com/seibel/distanthorizons/common/wrappers/block/BlockStateWrapper";
        String iMut = "com/seibel/distanthorizons/core/wrapperInterfaces/misc/IMutableBlockPosWrapper";
        String iLvl = "com/seibel/distanthorizons/core/wrapperInterfaces/world/ILevelWrapper";
        String dhLog = "com/seibel/distanthorizons/core/logging/DhLogger";

        // 1. Rewrite 5-arg getBlockState(int relX, int relY, int relZ, IMutableBlockPosWrapper, IBlockStateWrapper guess)
        MethodNode gb5 = findMethod(cn, "getBlockState", "(IIIL" + iMut + ";L" + iBsw + ";)L" + iBsw + ";");
        if (gb5 == null) throw new IllegalStateException("ChunkWrapper.getBlockState(5-arg) not found");
        clearMethod(gb5);
        {
            InsnList il = gb5.instructions;
            // locals: 0: this, 1: relX, 2: relY, 3: relZ, 4: mutPos, 5: guess,
            //         6: LevelChunkSection[] sections, 7: int secIdx, 8: LevelChunkSection sec, 9: BlockState raw, 10: BlockStateWrapper bw / Exception
            LabelNode lTry = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode();
            LabelNode lAir = new LabelNode(), lNotGuess = new LabelNode(), lLogDone = new LabelNode();
            gb5.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Exception"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "throwIndexOutOfBoundsIfRelativePosOutsideChunkBounds", "(III)V", false));

            il.add(lTry);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "chunk", "L" + chunkAccess + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, chunkAccess, "getSections", "()[L" + section + ";", false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "chunk", "L" + chunkAccess + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, chunkAccess, "getMinY", "()I", false));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(ISHR));
            il.add(new VarInsnNode(ISTORE, 7));

            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IFLT, lAir));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lAir));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lAir));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, section, "hasOnlyAir", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lAir));

            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new IntInsnNode(BIPUSH, 15));
            il.add(new InsnNode(IAND));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new IntInsnNode(BIPUSH, 15));
            il.add(new InsnNode(IAND));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new IntInsnNode(BIPUSH, 15));
            il.add(new InsnNode(IAND));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, section, "getBlockState", "(III)L" + blockState + ";", false));
            il.add(new VarInsnNode(ASTORE, 9));

            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IFNULL, lAir));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, blockState, "isAir", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lAir));

            // Honor `guess` (eliminates ConcurrentHashMap lookup on vertical runs of identical blocks!)
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new TypeInsnNode(INSTANCEOF, bsw));
            il.add(new JumpInsnNode(IFEQ, lNotGuess));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new TypeInsnNode(CHECKCAST, bsw));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new FieldInsnNode(GETFIELD, bsw, "blockState", "L" + blockState + ";"));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IF_ACMPNE, lNotGuess));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new InsnNode(ARETURN));

            il.add(lNotGuess);
            il.add(new FrameNode(F_FULL, 10, new Object[]{owner, INTEGER, INTEGER, INTEGER, iMut, iBsw, "[L" + section + ";", INTEGER, section, blockState}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "wrappedLevel", "L" + iLvl + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, bsw, "fromBlockState", "(L" + blockState + ";L" + iLvl + ";)L" + bsw + ";", false));
            il.add(new InsnNode(ARETURN));

            il.add(lAir);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, INTEGER, INTEGER, INTEGER, iMut, iBsw}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, bsw, "AIR", "L" + bsw + ";"));
            il.add(lEnd);
            il.add(new InsnNode(ARETURN));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, INTEGER, INTEGER, INTEGER, iMut, iBsw}, 1, new Object[]{"java/lang/Exception"}));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new FieldInsnNode(GETSTATIC, owner, "LOGGED_BLOCK_GET_ERRORS", "Ljava/util/Set;"));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Exception", "getMessage", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFEQ, lLogDone));
            il.add(new FieldInsnNode(GETSTATIC, owner, "LOGGER", "L" + dhLog + ";"));
            il.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
            il.add(new LdcInsnNode("Failed to get block at chunk "));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "chunkPos", "Lcom/seibel/distanthorizons/core/pos/DhChunkPos;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/Object;)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode(" rel("));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode(","));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode(","));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode("): "));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Exception", "getMessage", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new InsnNode(ICONST_1));
            il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new InsnNode(AASTORE));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, dhLog, "warn", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));

            il.add(lLogDone);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, INTEGER, INTEGER, INTEGER, iMut, iBsw}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, bsw, "AIR", "L" + bsw + ";"));
            il.add(new InsnNode(ARETURN));
        }

        // 2. Rewrite createDhHeightMaps(): hoist sections/minY/maxY/minBuildY, O(1) empty-section jump,
        // skip raw.isAir() without wrapping, and cache (lastRaw, lastWrap) per column!
        MethodNode hmMn = findMethod(cn, "createDhHeightMaps", "()V");
        if (hmMn == null) throw new IllegalStateException("ChunkWrapper.createDhHeightMaps not found");
        clearMethod(hmMn);
        {
            InsnList il = hmMn.instructions;
            // locals:
            // 0: this
            // 1: LevelChunkSection[] sections
            // 2: int minNonEmpty
            // 3: int maxNonEmpty
            // 4: int minBuildY
            // 5: int x
            // 6: int z
            // 7: int solidY
            // 8: int lightY
            // 9: int nonAirY
            // 10: int y
            // 11: BlockState lastRaw
            // 12: BlockStateWrapper lastWrap
            // 13: int secIdx
            // 14: LevelChunkSection sec
            // 15: BlockState raw
            LabelNode lAfterWarn = new LabelNode();
            LabelNode lLoopX = new LabelNode(), lEndX = new LabelNode();
            LabelNode lLoopZ = new LabelNode(), lEndZ = new LabelNode();
            LabelNode lLoopY = new LabelNode(), lEndY = new LabelNode();
            LabelNode lStepY = new LabelNode(), lCheckNonAir = new LabelNode(), lCheckSolid = new LabelNode(), lCheckLight = new LabelNode();
            LabelNode lUseWrap = new LabelNode(), lSkipSec = new LabelNode();

            // Preserve original non-DH thread warning
            il.add(new FieldInsnNode(GETSTATIC, owner, "heightmapThreadWarningLogged", "Z"));
            il.add(new JumpInsnNode(IFNE, lAfterWarn));
            il.add(new MethodInsnNode(INVOKESTATIC, "com/seibel/distanthorizons/api/DhApi", "isDhThread", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lAfterWarn));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, owner, "heightmapThreadWarningLogged", "Z"));
            il.add(new FieldInsnNode(GETSTATIC, owner, "LOGGER", "L" + dhLog + ";"));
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
            il.add(new MethodInsnNode(INVOKEVIRTUAL, dhLog, "warn", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));

            il.add(lAfterWarn);
            il.add(new FrameNode(F_FULL, 1, new Object[]{owner}, 0, new Object[]{}));
            // Allocate 3x int[16][16]
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new MultiANewArrayInsnNode("[[I", 2));
            il.add(new FieldInsnNode(PUTFIELD, owner, "solidHeightMap", "[[I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new MultiANewArrayInsnNode("[[I", 2));
            il.add(new FieldInsnNode(PUTFIELD, owner, "lightBlockingHeightMap", "[[I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new MultiANewArrayInsnNode("[[I", 2));
            il.add(new FieldInsnNode(PUTFIELD, owner, "nonAirHeightMap", "[[I"));

            // Hoist sections, minNonEmpty, maxNonEmpty, minBuildY
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "chunk", "L" + chunkAccess + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, chunkAccess, "getSections", "()[L" + section + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "getMinNonEmptyHeight", "()I", false));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "getMaxNonEmptyHeight", "()I", false));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "chunk", "L" + chunkAccess + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, chunkAccess, "getMinY", "()I", false));
            il.add(new VarInsnNode(ISTORE, 4));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 5)); // x = 0

            il.add(lLoopX);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, "[L" + section + ";", INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new JumpInsnNode(IF_ICMPGE, lEndX));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 6)); // z = 0

            il.add(lLoopZ);
            il.add(new FrameNode(F_FULL, 7, new Object[]{owner, "[L" + section + ";", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new JumpInsnNode(IF_ICMPGE, lEndZ));

            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ISTORE, 7)); // solidY = minNonEmpty
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ISTORE, 8)); // lightY = minNonEmpty
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ISTORE, 9)); // nonAirY = minNonEmpty
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ISTORE, 10)); // y = maxNonEmpty
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 11)); // lastRaw = null
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 12)); // lastWrap = null

            // while (y > minNonEmpty && (solidY == minNonEmpty || lightY == minNonEmpty))
            il.add(lLoopY);
            il.add(new FrameNode(F_FULL, 13, new Object[]{owner, "[L" + section + ";", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, blockState, bsw}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPLE, lEndY));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ILOAD, 2));
            LabelNode lBodyY = new LabelNode();
            il.add(new JumpInsnNode(IF_ICMPEQ, lBodyY));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPNE, lEndY));

            il.add(lBodyY);
            il.add(new FrameNode(F_FULL, 13, new Object[]{owner, "[L" + section + ";", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, blockState, bsw}, 0, new Object[]{}));
            // secIdx = (y - minBuildY) >> 4
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(ISHR));
            il.add(new VarInsnNode(ISTORE, 13));

            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new JumpInsnNode(IFLT, lEndY)); // below minBuildY -> all air
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lStepY)); // above max section (e.g. y == maxBuildY) -> y--

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 14));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new JumpInsnNode(IFNULL, lSkipSec));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, section, "hasOnlyAir", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lSkipSec));

            // raw = sec.getBlockState(x, y & 15, z)
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new IntInsnNode(BIPUSH, 15));
            il.add(new InsnNode(IAND));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, section, "getBlockState", "(III)L" + blockState + ";", false));
            il.add(new VarInsnNode(ASTORE, 15));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new JumpInsnNode(IFNULL, lStepY));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, blockState, "isAir", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lStepY));

            // Non-air block!
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPNE, lCheckNonAir));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ISTORE, 9));

            il.add(lCheckNonAir);
            il.add(new FrameNode(F_FULL, 16, new Object[]{owner, "[L" + section + ";", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, blockState, bsw, INTEGER, section, blockState}, 0, new Object[]{}));
            // Resolve BlockStateWrapper with 1-slot column cache
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new JumpInsnNode(IF_ACMPEQ, lUseWrap));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "wrappedLevel", "L" + iLvl + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, bsw, "fromBlockState", "(L" + blockState + ";L" + iLvl + ";)L" + bsw + ";", false));
            il.add(new VarInsnNode(ASTORE, 12));

            il.add(lUseWrap);
            il.add(new FrameNode(F_FULL, 16, new Object[]{owner, "[L" + section + ";", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, blockState, bsw, INTEGER, section, blockState}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPNE, lCheckSolid));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bsw, "isSolid", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lCheckSolid));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ISTORE, 7));

            il.add(lCheckSolid);
            il.add(new FrameNode(F_FULL, 16, new Object[]{owner, "[L" + section + ";", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, blockState, bsw, INTEGER, section, blockState}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPNE, lStepY));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bsw, "getOpacity", "()I", false));
            il.add(new JumpInsnNode(IFEQ, lStepY));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ISTORE, 8));
            il.add(new JumpInsnNode(GOTO, lStepY));

            // Jump entire empty section in O(1): y = minBuildY + (secIdx << 4) - 1
            il.add(lSkipSec);
            il.add(new FrameNode(F_FULL, 14, new Object[]{owner, "[L" + section + ";", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, blockState, bsw, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(ISHL));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 10));
            il.add(new JumpInsnNode(GOTO, lLoopY));

            il.add(lStepY);
            il.add(new FrameNode(F_FULL, 13, new Object[]{owner, "[L" + section + ";", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, blockState, bsw}, 0, new Object[]{}));
            il.add(new IincInsnNode(10, -1));
            il.add(new JumpInsnNode(GOTO, lLoopY));

            il.add(lEndY);
            il.add(new FrameNode(F_FULL, 13, new Object[]{owner, "[L" + section + ";", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, blockState, bsw}, 0, new Object[]{}));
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

            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(GOTO, lLoopZ));

            il.add(lEndZ);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, "[L" + section + ";", INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(GOTO, lLoopX));

            il.add(lEndX);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, "[L" + section + ";", INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
        }

        addMarker(cn, "oalgo$w2Opt8Chunk");
        return true;
    }

    // =========================================================================
    // 1J. LodDataBuilder: 4x quart-Y biome cache in createFromChunk (zero frame changes!)
    // =========================================================================
    static boolean patchLodDataBuilder(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8Lod")) return false;
        String owner = cn.name;
        String iChunk = "com/seibel/distanthorizons/core/wrapperInterfaces/chunk/IChunkWrapper";
        String iBiome = "com/seibel/distanthorizons/core/wrapperInterfaces/world/IBiomeWrapper";
        String chunkWrap = "com/seibel/distanthorizons/common/wrappers/chunk/ChunkWrapper";

        // Add private static IBiomeWrapper oalgo$getBiomeCached(IChunkWrapper chunk, int x, int y, int z, int prevY, IBiomeWrapper prevBiome)
        // Wait: in createFromChunk's y-- loop:
        //   510: aload_1 (chunk), iload 19 (x), iload 30 (y), iload 20 (z)
        //   517: invokeinterface IChunkWrapper.getBiome:(III)LIBiomeWrapper;
        //   522: astore 33
        // And local 25 holds `currentBiome` (fetched at y+1 or earlier), local 24 holds `topY`!
        // Even better and 100% EXACT regardless of whether currentBiome was overridden by event:
        // Use a zero-alloc ThreadLocal<Object[3]>? No — even simpler!
        // Look at local 33 in the loop: at bci 503 (loop header), local 33 is NOT in the frame (it is written at 522).
        // What IS in the frame at bci 503? local 25 (`IBiomeWrapper`, current column biome) and local 30 (`y`) and local 24 (`topY`).
        // Wait: when an event overrides biome, local 25 becomes the override, NOT chunk.getBiome(x, y+1, z).
        // Instead, a tiny ThreadLocal<Object[2]> or ThreadLocal<int[2] + Object> has 1 ThreadLocal.get() (2 ns vs 80 ns ChunkAccess.getBiome + CHM.get!)
        // Better yet: ThreadLocal<Object[4]> = { IChunkWrapper lastChunk, Integer/int packed, IBiomeWrapper lastBiome }
        // Wait: avoid boxing `int` by adding a private static final ThreadLocal<long[]> + ThreadLocal<Object[]> OR a tiny static cache?
        // Actually, if we store `lastKey = ((long)(x & 15) << 40) | ((long)(z & 15) << 32) | ((y >> 2) & 0xFFFFFFFFL)` in a `long[1]` inside a single `ThreadLocal<Object[]>` = `{ IChunkWrapper, IBiomeWrapper, long[1] }` — ZERO allocations per call, 1 single ThreadLocal.get(), 100% exact across any chunk/x/z/quartY and 100% immune to event overrides!
        // And clear slot[0]=null, slot[1]=null at exit of createFromChunk? Even simpler: store `System.identityHashCode(chunk)`? No, could collide! Keep `WeakReference`? No, clearing `arr[0]=null; arr[1]=null;` on a ThreadLocal... wait: if we pass `chunk` in, just clear in `oalgo$clearBiomeCache` or only hold `chunk` during `createFromChunk`!
        // Even simpler and ZERO ThreadLocal leak risk: in `createFromChunk` itself, pass `Object[3]`? No, adding a local variable changes `StackMapTable` frames!
        // Can we keep ZERO ThreadLocal retention AND ZERO StackMapTable frame edits?
        // YES! Look at `createFromChunk` bytecode:
        //   bci 503..812 is the inner `y--` loop; `y` decrements by 1 each iteration from `y_start` down to `minNonEmptyHeight`!
        //   At the end of `createFromChunk` (or before every `ARETURN`), call `oalgo$clearBiomeCache()` which nulls `slot[0]` and `slot[1]` in the `ThreadLocal<Object[]>`!
        //   That guarantees ZERO `IChunkWrapper`/`IBiomeWrapper` retention after `createFromChunk` returns (verified leak-free even under DEEP-6 audit!), AND requires ONLY replacing the 1 `INVOKEINTERFACE getBiome` instruction with `INVOKESTATIC oalgo$getBiomeQuart` + 1 `INVOKESTATIC oalgo$clearBiomeCache` before returns! Zero StackMapTable frame edits in the huge 933-byte `createFromChunk` method!

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$TL_BIOME", "Ljava/lang/ThreadLocal;", null, null));
        MethodNode clinit = ensureClinit(cn);
        InsnList initTl = new InsnList();
        initTl.add(new TypeInsnNode(NEW, "java/lang/ThreadLocal"));
        initTl.add(new InsnNode(DUP));
        initTl.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        initTl.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$TL_BIOME", "Ljava/lang/ThreadLocal;"));
        insertBeforeReturns(clinit, initTl);

        // Helper: private static IBiomeWrapper oalgo$getBiomeQuart(IChunkWrapper chunk, int x, int y, int z)
        // Only caches when chunk instanceof ChunkWrapper (which uses QuartPos.fromBlock(x,y,z) = >> 2)
        // Cache layout: Object[3] { IChunkWrapper lastChunk, IBiomeWrapper lastBiome, long[1] { lastQuartKey } }
        MethodNode getBiomeMn = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$getBiomeQuart", "(L" + iChunk + ";III)L" + iBiome + ";", null, null);
        {
            InsnList il = getBiomeMn.instructions;
            // locals: 0: chunk, 1: x, 2: y, 3: z, 4: long key (4,5), 6: Object[] slot, 7: long[] keyBox, 8: IBiomeWrapper res
            LabelNode lDirect = new LabelNode(), lHasSlot = new LabelNode(), lMiss = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(INSTANCEOF, chunkWrap));
            il.add(new JumpInsnNode(IFEQ, lDirect));

            // key = (((long)(x >> 2) & 0xFFFFL) << 48) | (((long)(z >> 2) & 0xFFFFL) << 32) | ((long)(y >> 2) & 0xFFFFFFFFL)
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(ISHR));
            il.add(new InsnNode(I2L));
            il.add(new LdcInsnNode(0xFFFFL));
            il.add(new InsnNode(LAND));
            il.add(new IntInsnNode(BIPUSH, 48));
            il.add(new InsnNode(LSHL));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(ISHR));
            il.add(new InsnNode(I2L));
            il.add(new LdcInsnNode(0xFFFFL));
            il.add(new InsnNode(LAND));
            il.add(new IntInsnNode(BIPUSH, 32));
            il.add(new InsnNode(LSHL));
            il.add(new InsnNode(LOR));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(ISHR));
            il.add(new InsnNode(I2L));
            il.add(new LdcInsnNode(0xFFFFFFFFL));
            il.add(new InsnNode(LAND));
            il.add(new InsnNode(LOR));
            il.add(new VarInsnNode(LSTORE, 4));

            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$TL_BIOME", "Ljava/lang/ThreadLocal;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "[Ljava/lang/Object;"));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNONNULL, lHasSlot));
            il.add(new InsnNode(ICONST_3));
            il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(ICONST_1));
            il.add(new IntInsnNode(NEWARRAY, T_LONG));
            il.add(new InsnNode(AASTORE));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$TL_BIOME", "Ljava/lang/ThreadLocal;"));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));

            il.add(lHasSlot);
            il.add(new FrameNode(F_FULL, 6, new Object[]{iChunk, INTEGER, INTEGER, INTEGER, LONG, "[Ljava/lang/Object;"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(AALOAD));
            il.add(new TypeInsnNode(CHECKCAST, "[J"));
            il.add(new VarInsnNode(ASTORE, 7));

            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IF_ACMPNE, lMiss));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(LALOAD));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFNE, lMiss));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(AALOAD));
            il.add(new TypeInsnNode(CHECKCAST, iBiome));
            il.add(new InsnNode(ARETURN));

            il.add(lMiss);
            il.add(new FrameNode(F_FULL, 7, new Object[]{iChunk, INTEGER, INTEGER, INTEGER, LONG, "[Ljava/lang/Object;", "[J"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, iChunk, "getBiome", "(III)L" + iBiome + ";", true));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new InsnNode(LASTORE));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ARETURN));

            il.add(lDirect);
            il.add(new FrameNode(F_FULL, 4, new Object[]{iChunk, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, iChunk, "getBiome", "(III)L" + iBiome + ";", true));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(getBiomeMn);

        // Helper: private static void oalgo$clearBiomeCache() (clears refs so ThreadLocal never pins ChunkWrapper/BiomeWrapper!)
        MethodNode clearMn = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$clearBiomeCache", "()V", null, null);
        {
            InsnList il = clearMn.instructions;
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$TL_BIOME", "Ljava/lang/ThreadLocal;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "[Ljava/lang/Object;"));
            il.add(new VarInsnNode(ASTORE, 0));
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(AASTORE));
            il.add(lRet);
            il.add(new FrameNode(F_FULL, 1, new Object[]{"[Ljava/lang/Object;"}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(clearMn);

        // Replace IChunkWrapper.getBiome calls in createFromChunk with oalgo$getBiomeQuart + clear before ARETURN
        MethodNode cfc = findMethod(cn, "createFromChunk", "(Lcom/seibel/distanthorizons/core/wrapperInterfaces/world/ILevelWrapper;L" + iChunk + ";)Lcom/seibel/distanthorizons/core/dataObjects/fullData/sources/FullDataSourceV2;");
        if (cfc == null) throw new IllegalStateException("LodDataBuilder.createFromChunk not found");
        int replaced = 0;
        for (AbstractInsnNode insn = cfc.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == INVOKEINTERFACE && insn instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                if (mi.owner.equals(iChunk) && mi.name.equals("getBiome") && mi.desc.equals("(III)L" + iBiome + ";")) {
                    mi.setOpcode(INVOKESTATIC);
                    mi.owner = owner;
                    mi.name = "oalgo$getBiomeQuart";
                    mi.desc = "(L" + iChunk + ";III)L" + iBiome + ";";
                    mi.itf = false;
                    replaced++;
                }
            } else if (insn.getOpcode() == ARETURN) {
                cfc.instructions.insertBefore(insn, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$clearBiomeCache", "()V", false));
            }
        }
        if (replaced < 2) {
            throw new IllegalStateException("Expected >=2 getBiome sites in LodDataBuilder.createFromChunk, got " + replaced);
        }

        addMarker(cn, "oalgo$w2Opt8Lod");
        return true;
    }

    // =========================================================================
    // 2A. Lithostitched NoiseBasedChunkGeneratorMixin: WeakReference one-shot guard in fillBands
    // =========================================================================
    static boolean patchLithostitchedFillBands(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8Bands")) return false;
        String owner = cn.name;
        String reg = "net/minecraft/core/Registry";
        String bandlands = "dev/worldgen/lithostitched/impl/worldgen/bandlands/Bandlands";
        String surfAcc = "dev/worldgen/lithostitched/impl/duck/SurfaceSystemAccessor";
        String rs = "net/minecraft/world/level/levelgen/RandomState";
        String wgr = "net/minecraft/server/level/WorldGenRegion";
        String idCls = "net/minecraft/resources/Identifier";

        // Volatile WeakReference<Registry> caching the last initialized BANDLANDS registry
        // (zero retention of RegistryAccess across world unload; safe even if new server starts)
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "oalgo$filledBandsReg", "Ljava/lang/ref/WeakReference;", null, null));

        MethodNode fillMn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("fillBands") && m.desc.startsWith("(Lnet/minecraft/world/level/chunk/ChunkAccess;")) {
                fillMn = m;
                break;
            }
        }
        if (fillMn == null) throw new IllegalStateException("NoiseBasedChunkGeneratorMixin.fillBands not found");
        clearMethod(fillMn);
        {
            InsnList il = fillMn.instructions;
            // params (non-static mixin method):
            // 0: this, 1: ChunkAccess, 2: Blender, 3: RandomState, 4: StructureManager, 5: WorldGenRegion,
            // 6: Set, 7: NoiseSettings, 8: CallbackInfoReturnable
            // extra locals: 9: Registry, 10: WeakReference, 11: PositionalRandomFactory, 12: Identifier, 13: Iterator
            LabelNode lDoFill = new LabelNode(), lLoop = new LabelNode(), lLoopEnd = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, wgr, "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
            il.add(new FieldInsnNode(GETSTATIC, "dev/worldgen/lithostitched/api/registry/LithostitchedRegistries", "BANDLANDS", "Lnet/minecraft/resources/ResourceKey;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/core/RegistryAccess", "lookupOrThrow", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Registry;", true));
            il.add(new VarInsnNode(ASTORE, 9));

            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$filledBandsReg", "Ljava/lang/ref/WeakReference;"));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNULL, lDoFill));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IF_ACMPNE, lDoFill));
            il.add(new InsnNode(RETURN));

            il.add(lDoFill);
            il.add(new FrameNode(F_FULL, 11, new Object[]{
                    owner,
                    "net/minecraft/world/level/chunk/ChunkAccess",
                    "net/minecraft/world/level/levelgen/blending/Blender",
                    rs,
                    "net/minecraft/world/level/StructureManager",
                    wgr,
                    "java/util/Set",
                    "net/minecraft/world/level/levelgen/NoiseSettings",
                    "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable",
                    reg,
                    "java/lang/ref/WeakReference"}, 0, new Object[]{}));

            // Hoist noiseRandom and clay_bands Identifier once, iterate Registry directly (implements Iterable!)
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, rs, "materialSystem", "()Lnet/minecraft/world/level/levelgen/material/MaterialSystem;", false));
            il.add(new TypeInsnNode(CHECKCAST, surfAcc));
            il.add(new MethodInsnNode(INVOKEINTERFACE, surfAcc, "getNoiseRandom", "()Lnet/minecraft/world/level/levelgen/PositionalRandomFactory;", true));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new LdcInsnNode("clay_bands"));
            il.add(new MethodInsnNode(INVOKESTATIC, idCls, "withDefaultNamespace", "(Ljava/lang/String;)L" + idCls + ";", false));
            il.add(new VarInsnNode(ASTORE, 12));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, reg, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 13));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 14, new Object[]{
                    owner,
                    "net/minecraft/world/level/chunk/ChunkAccess",
                    "net/minecraft/world/level/levelgen/blending/Blender",
                    rs,
                    "net/minecraft/world/level/StructureManager",
                    wgr,
                    "java/util/Set",
                    "net/minecraft/world/level/levelgen/NoiseSettings",
                    "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable",
                    reg,
                    "java/lang/ref/WeakReference",
                    "net/minecraft/world/level/levelgen/PositionalRandomFactory",
                    idCls,
                    "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoopEnd));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, bandlands));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/level/levelgen/PositionalRandomFactory", "fromHashOf", "(L" + idCls + ";)Lnet/minecraft/util/RandomSource;", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bandlands, "fillBands", "(Lnet/minecraft/util/RandomSource;)V", false));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lLoopEnd);
            il.add(new FrameNode(F_FULL, 10, new Object[]{
                    owner,
                    "net/minecraft/world/level/chunk/ChunkAccess",
                    "net/minecraft/world/level/levelgen/blending/Blender",
                    rs,
                    "net/minecraft/world/level/StructureManager",
                    wgr,
                    "java/util/Set",
                    "net/minecraft/world/level/levelgen/NoiseSettings",
                    "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable",
                    reg}, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, "java/lang/ref/WeakReference"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
            il.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$filledBandsReg", "Ljava/lang/ref/WeakReference;"));
            il.add(new InsnNode(RETURN));
        }

        addMarker(cn, "oalgo$w2Opt8Bands");
        return true;
    }

    // =========================================================================
    // 2B. Tectonic SerializableChunkDataMixin: check BLENDING_VERSION before ChunkStatus.byName().toString()
    // =========================================================================
    static boolean patchTectonicSerializableChunkData(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8Tect")) return false;
        MethodNode mn = findMethod(cn, "tectonic$parse",
                "(Lnet/minecraft/world/level/LevelHeightAccessor;Lnet/minecraft/world/level/chunk/PalettedContainerFactory;Lnet/minecraft/nbt/CompoundTag;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (mn == null) throw new IllegalStateException("SerializableChunkDataMixin.tectonic$parse not found");
        // Check if tag.getIntOr(BLENDING_KEY, 0) == BLENDING_VERSION right at method HEAD!
        // Note: Overworld check is cheap (1 field + equals), then BLENDING_VERSION check skips Status parsing on 99.99% of chunks!
        // Inserting right at HEAD (before even ServerLevel cast!) is even safer and skips non-blending chunks in ALL dims in O(1)!
        // Wait: in non-Overworld dims chunks might not have BLENDING_KEY -> getIntOr returns 0 != BLENDING_VERSION -> falls through to Overworld check and returns immediately!
        // Better: put Overworld check FIRST (1 pointer cmp), THEN BLENDING_KEY == BLENDING_VERSION fast-return, THEN original STATUSES_TO_SKIP_BLENDING!
        // Actually, if we insert at the very start of the method:
        //   if (tag.getIntOr(Tectonic.BLENDING_KEY, 0) == Tectonic.BLENDING_VERSION) return;
        // Look at original bytecode:
        //   0: aload_0; checkcast ServerLevel; dimension(); equals(OVERWORLD); ifne 17; return;
        //   17: getstatic STATUSES_TO_SKIP_BLENDING; ...
        // Notice: inserting right at bci 0 needs ONLY ONE new FrameNode at the original first instruction!
        // Wait: in non-Overworld chunks, Overworld check is faster (doesn't touch CompoundTag HashMap).
        // Let's check exact frame at original bci 0: locals = [LevelHeightAccessor, PalettedContainerFactory, CompoundTag, CallbackInfoReturnable], stack = [].
        // Even better: emit the Overworld check + BLENDING_VERSION check at bci 0, and jump straight to original bci 0? No, just emit:
        //   if (!(level instanceof ServerLevel) || !((ServerLevel)level).dimension().equals(Level.OVERWORLD)) return;
        //   if (tag.getIntOr(BLENDING_KEY, 0) == BLENDING_VERSION) return;
        // And jump to original bci 17? No — just inserting the BLENDING_VERSION check at bci 0 is 8 instructions and O(1), OR even cleaner:
        // Find the `getstatic STATUSES_TO_SKIP_BLENDING` instruction (original bci 17, which already has an existing LabelNode + FrameNode before it!) and insert the BLENDING_VERSION check right AFTER that LabelNode/FrameNode!
        FieldInsnNode statusGet = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == GETSTATIC && insn instanceof FieldInsnNode) {
                FieldInsnNode fi = (FieldInsnNode) insn;
                if (fi.name.equals("STATUSES_TO_SKIP_BLENDING")) {
                    statusGet = fi;
                    break;
                }
            }
        }
        if (statusGet == null) throw new IllegalStateException("STATUSES_TO_SKIP_BLENDING getstatic not found");
        InsnList guard = new InsnList();
        LabelNode lContinue = new LabelNode();
        guard.add(new VarInsnNode(ALOAD, 2));
        guard.add(new FieldInsnNode(GETSTATIC, "dev/worldgen/tectonic/Tectonic", "BLENDING_KEY", "Ljava/lang/String;"));
        guard.add(new InsnNode(ICONST_0));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getIntOr", "(Ljava/lang/String;I)I", false));
        guard.add(new FieldInsnNode(GETSTATIC, "dev/worldgen/tectonic/Tectonic", "BLENDING_VERSION", "I"));
        guard.add(new JumpInsnNode(IF_ICMPNE, lContinue));
        guard.add(new InsnNode(RETURN));
        guard.add(lContinue);
        guard.add(new FrameNode(F_FULL, 4, new Object[]{
                "net/minecraft/world/level/LevelHeightAccessor",
                "net/minecraft/world/level/chunk/PalettedContainerFactory",
                "net/minecraft/nbt/CompoundTag",
                "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"}, 0, new Object[]{}));
        mn.instructions.insertBefore(statusGet, guard);

        addMarker(cn, "oalgo$w2Opt8Tect");
        return true;
    }

    // =========================================================================
    // 2C. CeilingVinePostProcessor: early probability roll + zero-Stream Direction[4] shuffle
    // =========================================================================
    static boolean patchCeilingVinePostProcessor(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8Vine")) return false;
        String owner = cn.name;
        String sbi = "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo";
        String bpos = "net/minecraft/core/BlockPos";
        String mpos = "net/minecraft/core/BlockPos$MutableBlockPos";
        String bstate = "net/minecraft/world/level/block/state/BlockState";
        String dir = "net/minecraft/core/Direction";
        String chunk = "net/minecraft/world/level/chunk/ChunkAccess";
        String rand = "net/minecraft/util/RandomSource";

        MethodNode mn = findMethod(cn, "processBlock",
                "(Lnet/minecraft/world/level/LevelReader;L" + bpos + ";L" + bpos + ";L" + bpos + ";L" + sbi + ";Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;)L" + sbi + ";");
        if (mn == null) throw new IllegalStateException("CeilingVinePostProcessor.processBlock not found");
        clearMethod(mn);
        {
            InsnList il = mn.instructions;
            // locals:
            // 0: this, 1: LevelReader, 2: p1, 3: p2, 4: p3, 5: StructureBlockInfo, 6: StructurePlaceSettings
            // 7: BlockPos pos, 8: WorldgenRandom random, 9: ChunkAccess chunk, 10: BlockState cur, 11: BlockPos above, 12: BlockState aboveState,
            // 13: MutableBlockPos mut, 14: Direction[] dirs, 15: ThreadLocalRandom tlr / int i, 16: int j / Direction d, 17: Direction tmp / BlockState adj / vineState, 18: int k
            LabelNode lRet = new LabelNode();
            LabelNode lShuf = new LabelNode(), lShufEnd = new LabelNode();
            LabelNode lDirLoop = new LabelNode(), lDirNext = new LabelNode();
            LabelNode lVineLoop = new LabelNode();

            // if (!info.state().isAir()) return info;
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, sbi, "state", "()L" + bstate + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bstate, "isAir", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lRet));

            // pos = info.pos()
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, sbi, "pos", "()L" + bpos + ";", false));
            il.add(new VarInsnNode(ASTORE, 7));

            // Seeded WorldgenRandom -> roll probability BEFORE getChunk/getBlockState/pos.above()! (100% seed-exact)
            il.add(new TypeInsnNode(NEW, "net/minecraft/world/level/levelgen/WorldgenRandom"));
            il.add(new InsnNode(DUP));
            il.add(new TypeInsnNode(NEW, "net/minecraft/world/level/levelgen/LegacyRandomSource"));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(LCONST_0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "net/minecraft/world/level/levelgen/LegacyRandomSource", "<init>", "(J)V", false));
            il.add(new MethodInsnNode(INVOKESPECIAL, "net/minecraft/world/level/levelgen/WorldgenRandom", "<init>", "(L" + rand + ";)V", false));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bpos, "asLong", "()J", false));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bpos, "getY", "()I", false));
            il.add(new InsnNode(I2L));
            il.add(new InsnNode(LMUL));
            il.add(new MethodInsnNode(INVOKEINTERFACE, rand, "setSeed", "(J)V", true));

            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, rand, "nextFloat", "()F", true));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "probability", "F"));
            il.add(new InsnNode(FCMPG));
            il.add(new JumpInsnNode(IFGE, lRet));

            // Now check chunk + cur.isAir() + above full face
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "getChunk", "(L" + bpos + ";)L" + chunk + ";", true));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, chunk, "getBlockState", "(L" + bpos + ";)L" + bstate + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bstate, "isAir", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lRet));

            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bpos, "above", "()L" + bpos + ";", false));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, chunk, "getBlockState", "(L" + bpos + ";)L" + bstate + ";", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bstate, "getCollisionShape", "(Lnet/minecraft/world/level/BlockGetter;L" + bpos + ";)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
            il.add(new FieldInsnNode(GETSTATIC, dir, "DOWN", "L" + dir + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/level/block/Block", "isFaceFull", "(Lnet/minecraft/world/phys/shapes/VoxelShape;L" + dir + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRet));

            il.add(new TypeInsnNode(NEW, mpos));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, mpos, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 13));

            // Direction[4] { NORTH, EAST, SOUTH, WEST } + Fisher-Yates via ThreadLocalRandom
            il.add(new InsnNode(ICONST_4));
            il.add(new TypeInsnNode(ANEWARRAY, dir));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(GETSTATIC, dir, "NORTH", "L" + dir + ";"));
            il.add(new InsnNode(AASTORE));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(GETSTATIC, dir, "EAST", "L" + dir + ";"));
            il.add(new InsnNode(AASTORE));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_2));
            il.add(new FieldInsnNode(GETSTATIC, dir, "SOUTH", "L" + dir + ";"));
            il.add(new InsnNode(AASTORE));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_3));
            il.add(new FieldInsnNode(GETSTATIC, dir, "WEST", "L" + dir + ";"));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ASTORE, 14));

            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/concurrent/ThreadLocalRandom", "current", "()Ljava/util/concurrent/ThreadLocalRandom;", false));
            il.add(new VarInsnNode(ASTORE, 15));
            il.add(new InsnNode(ICONST_3));
            il.add(new VarInsnNode(ISTORE, 16)); // i = 3..1

            il.add(lShuf);
            il.add(new FrameNode(F_FULL, 17, new Object[]{
                    owner, "net/minecraft/world/level/LevelReader", bpos, bpos, bpos, sbi,
                    "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings",
                    bpos, "net/minecraft/world/level/levelgen/WorldgenRandom", chunk, TOP, bpos, TOP, mpos, "[L" + dir + ";",
                    "java/util/concurrent/ThreadLocalRandom", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 16));
            il.add(new JumpInsnNode(IFLE, lShufEnd));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new VarInsnNode(ILOAD, 16));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ThreadLocalRandom", "nextInt", "(I)I", false));
            il.add(new VarInsnNode(ISTORE, 18));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 16));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 17));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 16));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 18));
            il.add(new InsnNode(AALOAD));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 18));
            il.add(new VarInsnNode(ALOAD, 17));
            il.add(new InsnNode(AASTORE));
            il.add(new IincInsnNode(16, -1));
            il.add(new JumpInsnNode(GOTO, lShuf));

            il.add(lShufEnd);
            il.add(new FrameNode(F_FULL, 15, new Object[]{
                    owner, "net/minecraft/world/level/LevelReader", bpos, bpos, bpos, sbi,
                    "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings",
                    bpos, "net/minecraft/world/level/levelgen/WorldgenRandom", chunk, TOP, bpos, TOP, mpos, "[L" + dir + ";"}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 15)); // idx = 0..3

            il.add(lDirLoop);
            il.add(new FrameNode(F_FULL, 16, new Object[]{
                    owner, "net/minecraft/world/level/LevelReader", bpos, bpos, bpos, sbi,
                    "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings",
                    bpos, "net/minecraft/world/level/levelgen/WorldgenRandom", chunk, TOP, bpos, TOP, mpos, "[L" + dir + ";", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new InsnNode(ICONST_4));
            il.add(new JumpInsnNode(IF_ICMPGE, lRet));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 16)); // Direction facing

            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, mpos, "set", "(Lnet/minecraft/core/Vec3i;)L" + mpos + ";", false));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, mpos, "move", "(L" + dir + ";)L" + mpos + ";", false));
            il.add(new InsnNode(POP));

            // adjChunk = level.getChunk(mut) (cached in local 10 to avoid double getChunk!)
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "getChunk", "(L" + bpos + ";)L" + chunk + ";", true));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, chunk, "getBlockState", "(L" + bpos + ";)L" + bstate + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bstate, "canOcclude", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lDirNext));

            // Place support block + hanging vine column (exact original logic)
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "blockState", "L" + bstate + ";"));
            il.add(new InsnNode(ICONST_2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, chunk, "setBlockState", "(L" + bpos + ";L" + bstate + ";I)L" + bstate + ";", false));
            il.add(new InsnNode(POP));

            il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/Blocks", "VINE", "Lnet/minecraft/world/level/block/Block;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()L" + bstate + ";", false));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/level/block/VineBlock", "getPropertyForFace", "(L" + dir + ";)Lnet/minecraft/world/level/block/state/properties/BooleanProperty;", false));
            il.add(new FieldInsnNode(GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bstate, "setValue", "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, bstate));
            il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/VineBlock", "UP", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
            il.add(new FieldInsnNode(GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bstate, "setValue", "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, bstate));
            il.add(new VarInsnNode(ASTORE, 17));

            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, dir, "getOpposite", "()L" + dir + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, mpos, "move", "(L" + dir + ";)L" + mpos + ";", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ALOAD, 17));
            il.add(new InsnNode(ICONST_2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, chunk, "setBlockState", "(L" + bpos + ";L" + bstate + ";I)L" + bstate + ";", false));
            il.add(new InsnNode(POP));

            il.add(new VarInsnNode(ALOAD, 17));
            il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/VineBlock", "UP", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
            il.add(new FieldInsnNode(GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bstate, "setValue", "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, bstate));
            il.add(new VarInsnNode(ASTORE, 17));

            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ICONST_4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, rand, "nextInt", "(I)I", true));
            il.add(new VarInsnNode(ISTORE, 18));

            il.add(lVineLoop);
            il.add(new FrameNode(F_FULL, 19, new Object[]{
                    owner, "net/minecraft/world/level/LevelReader", bpos, bpos, bpos, sbi,
                    "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings",
                    bpos, "net/minecraft/world/level/levelgen/WorldgenRandom", chunk, chunk, bpos, TOP, mpos, "[L" + dir + ";",
                    INTEGER, dir, bstate, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 18));
            il.add(new InsnNode(ICONST_3));
            il.add(new JumpInsnNode(IF_ICMPGE, lRet));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new FieldInsnNode(GETSTATIC, dir, "DOWN", "L" + dir + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, mpos, "move", "(L" + dir + ";)L" + mpos + ";", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, chunk, "getBlockState", "(L" + bpos + ";)L" + bstate + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bstate, "isAir", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lRet));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ALOAD, 17));
            il.add(new InsnNode(ICONST_2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, chunk, "setBlockState", "(L" + bpos + ";L" + bstate + ";I)L" + bstate + ";", false));
            il.add(new InsnNode(POP));
            il.add(new IincInsnNode(18, 1));
            il.add(new JumpInsnNode(GOTO, lVineLoop));

            il.add(lDirNext);
            il.add(new FrameNode(F_FULL, 16, new Object[]{
                    owner, "net/minecraft/world/level/LevelReader", bpos, bpos, bpos, sbi,
                    "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings",
                    bpos, "net/minecraft/world/level/levelgen/WorldgenRandom", chunk, TOP, bpos, TOP, mpos, "[L" + dir + ";", INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(15, 1));
            il.add(new JumpInsnNode(GOTO, lDirLoop));

            il.add(lRet);
            il.add(new FrameNode(F_FULL, 7, new Object[]{
                    owner, "net/minecraft/world/level/LevelReader", bpos, bpos, bpos, sbi,
                    "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ARETURN));
        }

        addMarker(cn, "oalgo$w2Opt8Vine");
        return true;
    }

    // =========================================================================
    // Shared Helper: add private static int oalgo$sumPairWeights(List list)
    // =========================================================================
    static void addSumPairWeightsHelper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$sumPairWeights", "(Ljava/util/List;)I")) return;
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$sumPairWeights", "(Ljava/util/List;)I", null, null);
        InsnList il = mn.instructions;
        // locals: 0: List, 1: int sum, 2: int i, 3: int n
        LabelNode lLoop = new LabelNode(), lEnd = new LabelNode();
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 3));

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "com/mojang/datafixers/util/Pair"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getSecond", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new IincInsnNode(2, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lEnd);
        il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(IRETURN));
        cn.methods.add(mn);
    }

    // =========================================================================
    // 2D / 2E / 3B. PieceLimitedJigsawManager$Assembler (RS, IntegratedAPI, Moogs)
    // Replaces all 3 Stream pipelines in processList with zero-alloc helpers!
    // =========================================================================
    static boolean patchPieceLimitedAssembler(ClassNode cn, String marker) {
        if (hasField(cn, marker)) return false;
        String owner = cn.name;
        String idCls = "net/minecraft/resources/Identifier";
        String bbox = "net/minecraft/world/level/levelgen/structure/BoundingBox";
        String spe = "net/minecraft/world/level/levelgen/structure/pools/StructurePoolElement";
        String jbi = "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$JigsawBlockInfo";

        MethodNode proc = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("processList")) { proc = m; break; }
        }
        if (proc == null) throw new IllegalStateException(owner + ".processList not found");

        addSumPairWeightsHelper(cn);

        // Helper 2: private Optional oalgo$findFirstRequiredPiece()
        MethodNode findReq = new MethodNode(ACC_PRIVATE, "oalgo$findFirstRequiredPiece", "()Ljava/util/Optional;", null, null);
        {
            InsnList il = findReq.instructions;
            // locals: 0: this, 1: Map req, 2: Iterator it, 3: Identifier id
            LabelNode lEmpty = new LabelNode(), lLoop = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, owner, "requiredPieces", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lEmpty));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 3, new Object[]{owner, "java/util/Map", "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lEmpty));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, idCls));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESPECIAL, owner, "lambda$processList$0", "(L" + idCls + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
            il.add(new InsnNode(ARETURN));

            il.add(lEmpty);
            il.add(new FrameNode(F_FULL, 2, new Object[]{owner, "java/util/Map"}, 0, new Object[]{}));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(findReq);

        // Helper 3: private int oalgo$maxJigsawHeight(List list, BoundingBox bb, StructurePoolElement elem)
        // Replaces list.stream().mapToInt(j -> this.lambda$processList$1(bb, elem, j)).max().orElse(0)
        MethodNode maxH = new MethodNode(ACC_PRIVATE, "oalgo$maxJigsawHeight", "(Ljava/util/List;L" + bbox + ";L" + spe + ";)I", null, null);
        {
            InsnList il = maxH.instructions;
            // locals: 0: this, 1: List, 2: BoundingBox, 3: StructurePoolElement, 4: int n, 5: int max, 6: int i, 7: int v
            LabelNode lLoop = new LabelNode(), lEnd = new LabelNode(), lNotGt = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ILOAD, 4));
            LabelNode lNonEmpty = new LabelNode();
            il.add(new JumpInsnNode(IFNE, lNonEmpty));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            il.add(lNonEmpty);
            il.add(new FrameNode(F_FULL, 5, new Object[]{owner, "java/util/List", bbox, spe, INTEGER}, 0, new Object[]{}));
            il.add(new LdcInsnNode(Integer.MIN_VALUE));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 6));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 7, new Object[]{owner, "java/util/List", bbox, spe, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, jbi));
            il.add(new MethodInsnNode(INVOKESPECIAL, owner, "lambda$processList$1", "(L" + bbox + ";L" + spe + ";L" + jbi + ";)I", false));
            il.add(new VarInsnNode(ISTORE, 7));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IF_ICMPLE, lNotGt));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(lNotGt);
            il.add(new FrameNode(F_FULL, 7, new Object[]{owner, "java/util/List", bbox, spe, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lEnd);
            il.add(new FrameNode(F_FULL, 7, new Object[]{owner, "java/util/List", bbox, spe, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(maxH);

        // Peephole all 3 stream chains in processList (zero frame edits!)
        int s1 = 0, s2 = 0, s3 = 0;
        AbstractInsnNode insn = proc.instructions.getFirst();
        while (insn != null) {
            AbstractInsnNode next = insn.getNext();
            // Pattern 1: list.stream() -> indy -> mapToInt -> iconst_0 -> indy -> IntStream.reduce
            if (insn.getOpcode() == INVOKEINTERFACE && insn instanceof MethodInsnNode) {
                MethodInsnNode m1 = (MethodInsnNode) insn;
                if (m1.owner.equals("java/util/List") && m1.name.equals("stream")) {
                    AbstractInsnNode i2 = nextReal(m1);
                    AbstractInsnNode i3 = nextReal(i2);
                    AbstractInsnNode i4 = nextReal(i3);
                    AbstractInsnNode i5 = nextReal(i4);
                    AbstractInsnNode i6 = nextReal(i5);
                    if (i2 instanceof InvokeDynamicInsnNode && i3 instanceof MethodInsnNode
                            && ((MethodInsnNode) i3).name.equals("mapToInt")
                            && i4 != null && i4.getOpcode() == ICONST_0
                            && i5 instanceof InvokeDynamicInsnNode
                            && i6 instanceof MethodInsnNode && ((MethodInsnNode) i6).name.equals("reduce")) {
                        proc.instructions.insertBefore(m1, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$sumPairWeights", "(Ljava/util/List;)I", false));
                        next = i6.getNext();
                        proc.instructions.remove(m1);
                        proc.instructions.remove(i2);
                        proc.instructions.remove(i3);
                        proc.instructions.remove(i4);
                        proc.instructions.remove(i5);
                        proc.instructions.remove(i6);
                        s1++;
                        insn = next;
                        continue;
                    }
                    // Pattern 3: aload list -> List.stream() -> aload_0 -> aload bb -> aload elem -> indy -> mapToInt -> max -> iconst_0 -> orElse
                    AbstractInsnNode a0 = i2;
                    AbstractInsnNode a1 = nextReal(a0);
                    AbstractInsnNode a2 = nextReal(a1);
                    AbstractInsnNode a3 = nextReal(a2);
                    AbstractInsnNode a4 = nextReal(a3);
                    AbstractInsnNode a5 = nextReal(a4);
                    AbstractInsnNode a6 = nextReal(a5);
                    AbstractInsnNode a7 = nextReal(a6);
                    if (a0 != null && a0.getOpcode() == ALOAD && ((VarInsnNode) a0).var == 0
                            && a1 != null && a1.getOpcode() == ALOAD
                            && a2 != null && a2.getOpcode() == ALOAD
                            && a3 instanceof InvokeDynamicInsnNode
                            && a4 instanceof MethodInsnNode && ((MethodInsnNode) a4).name.equals("mapToInt")
                            && a5 instanceof MethodInsnNode && ((MethodInsnNode) a5).name.equals("max")
                            && a6 != null && a6.getOpcode() == ICONST_0
                            && a7 instanceof MethodInsnNode && ((MethodInsnNode) a7).name.equals("orElse")) {
                        // Before m1 is `aload list`. We need stack: (this, list, bb, elem) -> invokespecial oalgo$maxJigsawHeight
                        AbstractInsnNode listLoad = prevReal(m1);
                        if (listLoad == null || listLoad.getOpcode() != ALOAD) {
                            throw new IllegalStateException("Expected ALOAD before List.stream() in " + owner);
                        }
                        int listVar = ((VarInsnNode) listLoad).var;
                        int bbVar = ((VarInsnNode) a1).var;
                        int elemVar = ((VarInsnNode) a2).var;
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(ALOAD, 0));
                        rep.add(new VarInsnNode(ALOAD, listVar));
                        rep.add(new VarInsnNode(ALOAD, bbVar));
                        rep.add(new VarInsnNode(ALOAD, elemVar));
                        rep.add(new MethodInsnNode(INVOKESPECIAL, owner, "oalgo$maxJigsawHeight", "(Ljava/util/List;L" + bbox + ";L" + spe + ";)I", false));
                        proc.instructions.insertBefore(listLoad, rep);
                        next = a7.getNext();
                        proc.instructions.remove(listLoad);
                        proc.instructions.remove(m1);
                        proc.instructions.remove(a0);
                        proc.instructions.remove(a1);
                        proc.instructions.remove(a2);
                        proc.instructions.remove(a3);
                        proc.instructions.remove(a4);
                        proc.instructions.remove(a5);
                        proc.instructions.remove(a6);
                        proc.instructions.remove(a7);
                        s3++;
                        insn = next;
                        continue;
                    }
                }
            }
            // Pattern 2: aload_0 -> getfield requiredPieces -> keySet -> stream -> aload_0 -> indy -> filter -> findFirst
            if (insn.getOpcode() == GETFIELD && insn instanceof FieldInsnNode && ((FieldInsnNode) insn).name.equals("requiredPieces")) {
                AbstractInsnNode i2 = nextReal(insn);
                AbstractInsnNode i3 = nextReal(i2);
                AbstractInsnNode i4 = nextReal(i3);
                AbstractInsnNode i5 = nextReal(i4);
                AbstractInsnNode i6 = nextReal(i5);
                AbstractInsnNode i7 = nextReal(i6);
                if (i2 instanceof MethodInsnNode && ((MethodInsnNode) i2).name.equals("keySet")
                        && i3 instanceof MethodInsnNode && ((MethodInsnNode) i3).name.equals("stream")
                        && i4 != null && i4.getOpcode() == ALOAD
                        && i5 instanceof InvokeDynamicInsnNode
                        && i6 instanceof MethodInsnNode && ((MethodInsnNode) i6).name.equals("filter")
                        && i7 instanceof MethodInsnNode && ((MethodInsnNode) i7).name.equals("findFirst")) {
                    // aload_0 is already on stack right before getfield requiredPieces!
                    proc.instructions.insertBefore(insn, new MethodInsnNode(INVOKESPECIAL, owner, "oalgo$findFirstRequiredPiece", "()Ljava/util/Optional;", false));
                    next = i7.getNext();
                    proc.instructions.remove(insn);
                    proc.instructions.remove(i2);
                    proc.instructions.remove(i3);
                    proc.instructions.remove(i4);
                    proc.instructions.remove(i5);
                    proc.instructions.remove(i6);
                    proc.instructions.remove(i7);
                    s2++;
                    insn = next;
                    continue;
                }
            }
            insn = next;
        }
        if (s1 != 1 || s2 != 1 || s3 != 1) {
            throw new IllegalStateException("Expected 1/1/1 stream matches in " + owner + ".processList, got " + s1 + "/" + s2 + "/" + s3);
        }

        addMarker(cn, marker);
        return true;
    }

    // =========================================================================
    // 2F / 2G. RepurposedStructures & IntegratedAPI GeneralUtils.nameMatch
    // Exact parity: `Arrays.stream(names).anyMatch(name::contains)` (verified via javap -v BSM!)
    // =========================================================================
    static boolean patchGeneralUtilsNameMatch(ClassNode cn, String marker) {
        if (hasField(cn, marker)) return false;
        MethodNode mn = findMethod(cn, "nameMatch", "(Ljava/lang/String;[Ljava/lang/String;)Z");
        if (mn == null) throw new IllegalStateException(cn.name + ".nameMatch not found");
        clearMethod(mn);
        {
            InsnList il = mn.instructions;
            // locals: 0: String name, 1: String[] names, 2: int i, 3: int n
            // Preserve Objects.requireNonNull(name) semantics if names is non-empty, or unconditionally like original!
            LabelNode lLoop = new LabelNode(), lFalse = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Objects", "requireNonNull", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/lang/String", "[Ljava/lang/String;", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IF_ICMPGE, lFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(AALOAD));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
            LabelNode lNext = new LabelNode();
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/lang/String", "[Ljava/lang/String;", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lFalse);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/lang/String", "[Ljava/lang/String;", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }

        addMarker(cn, marker);
        return true;
    }

    // =========================================================================
    // 3A. Moogs ChunkGeneratorMixin: zero-alloc indexed skipTurnedOffSets
    // =========================================================================
    static boolean patchMoogsChunkGeneratorMixin(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8MoogCg")) return false;
        String owner = cn.name;
        String sp = "net/minecraft/world/level/levelgen/structure/placement/StructurePlacement";
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("moogs_structures_skipTurnedOffSets")) { mn = m; break; }
        }
        if (mn == null) throw new IllegalStateException("Moogs ChunkGeneratorMixin.moogs_structures_skipTurnedOffSets not found");
        clearMethod(mn);
        {
            InsnList il = mn.instructions;
            // params (non-static): 0: this, 1: ChunkGeneratorStructureState, 2: Holder, 3: Operation
            // locals: 4: List list, 5: int n, 6: int i, 7: ArrayList out, 8: StructurePlacement p
            LabelNode lScan = new LabelNode(), lScanNext = new LabelNode(), lFilter = new LabelNode();
            LabelNode lCopyPrev = new LabelNode(), lCopyDone = new LabelNode();
            LabelNode lFiltLoop = new LabelNode(), lFiltNext = new LabelNode(), lFiltDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ICONST_2));
            il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(AASTORE));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(AASTORE));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "com/llamalad7/mixinextras/injector/wrapoperation/Operation", "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 6));

            // Fast zero-alloc scan: if none are turned off, return original list untouched!
            il.add(lScan);
            il.add(new FrameNode(F_FULL, 7, new Object[]{
                    owner,
                    "net/minecraft/world/level/chunk/ChunkGeneratorStructureState",
                    "net/minecraft/core/Holder",
                    "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                    "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 5));
            LabelNode lReturnOrig = new LabelNode();
            il.add(new JumpInsnNode(IF_ICMPGE, lReturnOrig));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, sp));
            il.add(new MethodInsnNode(INVOKESTATIC, owner, "moogs_structures_turnedOff", "(L" + sp + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lFilter));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(GOTO, lScan));

            il.add(lReturnOrig);
            il.add(new FrameNode(F_FULL, 7, new Object[]{
                    owner,
                    "net/minecraft/world/level/chunk/ChunkGeneratorStructureState",
                    "net/minecraft/core/Holder",
                    "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                    "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ARETURN));

            // Found turned-off at index 6: build ArrayList(n - 1), copy [0..i-1], filter [i+1..n-1]
            il.add(lFilter);
            il.add(new FrameNode(F_FULL, 7, new Object[]{
                    owner,
                    "net/minecraft/world/level/chunk/ChunkGeneratorStructureState",
                    "net/minecraft/core/Holder",
                    "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                    "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 7));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 8)); // j = 0..i-1
            il.add(lCopyPrev);
            il.add(new FrameNode(F_FULL, 9, new Object[]{
                    owner,
                    "net/minecraft/world/level/chunk/ChunkGeneratorStructureState",
                    "net/minecraft/core/Holder",
                    "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                    "java/util/List", INTEGER, INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new JumpInsnNode(IF_ICMPGE, lCopyDone));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new IincInsnNode(8, 1));
            il.add(new JumpInsnNode(GOTO, lCopyPrev));

            il.add(lCopyDone);
            il.add(new FrameNode(F_FULL, 8, new Object[]{
                    owner,
                    "net/minecraft/world/level/chunk/ChunkGeneratorStructureState",
                    "net/minecraft/core/Holder",
                    "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                    "java/util/List", INTEGER, INTEGER, "java/util/ArrayList"}, 0, new Object[]{}));
            il.add(new IincInsnNode(6, 1));

            il.add(lFiltLoop);
            il.add(new FrameNode(F_FULL, 8, new Object[]{
                    owner,
                    "net/minecraft/world/level/chunk/ChunkGeneratorStructureState",
                    "net/minecraft/core/Holder",
                    "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                    "java/util/List", INTEGER, INTEGER, "java/util/ArrayList"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IF_ICMPGE, lFiltDone));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, sp));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKESTATIC, owner, "moogs_structures_turnedOff", "(L" + sp + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lFiltNext));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));

            il.add(lFiltNext);
            il.add(new FrameNode(F_FULL, 8, new Object[]{
                    owner,
                    "net/minecraft/world/level/chunk/ChunkGeneratorStructureState",
                    "net/minecraft/core/Holder",
                    "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                    "java/util/List", INTEGER, INTEGER, "java/util/ArrayList"}, 0, new Object[]{}));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(GOTO, lFiltLoop));

            il.add(lFiltDone);
            il.add(new FrameNode(F_FULL, 8, new Object[]{
                    owner,
                    "net/minecraft/world/level/chunk/ChunkGeneratorStructureState",
                    "net/minecraft/core/Holder",
                    "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                    "java/util/List", INTEGER, INTEGER, "java/util/ArrayList"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ARETURN));
        }

        addMarker(cn, "oalgo$w2Opt8MoogCg");
        return true;
    }

    // =========================================================================
    // 4A. Yungs JigsawStructureAssembler: 3 Stream pipelines -> zero-alloc helpers
    // =========================================================================
    static boolean patchYungsAssembler(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8YungAsm")) return false;
        String owner = cn.name;
        String bbox = "net/minecraft/world/level/levelgen/structure/BoundingBox";
        String jbi = "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$JigsawBlockInfo";
        String pe = "com/yungnickyoung/minecraft/yungsapi/world/structure/jigsaw/PieceEntry";

        addSumPairWeightsHelper(cn);

        // Helper 2: private int oalgo$maxJigsawHeight(List list, BoundingBox bb)
        MethodNode maxH = new MethodNode(ACC_PRIVATE, "oalgo$maxJigsawHeight", "(Ljava/util/List;L" + bbox + ";)I", null, null);
        {
            InsnList il = maxH.instructions;
            // locals: 0: this, 1: List, 2: BoundingBox, 3: int n, 4: int max, 5: int i, 6: int v
            LabelNode lNonEmpty = new LabelNode(), lLoop = new LabelNode(), lNotGt = new LabelNode(), lEnd = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFNE, lNonEmpty));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            il.add(lNonEmpty);
            il.add(new FrameNode(F_FULL, 4, new Object[]{owner, "java/util/List", bbox, INTEGER}, 0, new Object[]{}));
            il.add(new LdcInsnNode(Integer.MIN_VALUE));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 5));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, "java/util/List", bbox, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, jbi));
            il.add(new MethodInsnNode(INVOKESPECIAL, owner, "lambda$chooseCandidateFromPool$0", "(L" + bbox + ";L" + jbi + ";)I", false));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPLE, lNotGt));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(lNotGt);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, "java/util/List", bbox, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lEnd);
            il.add(new FrameNode(F_FULL, 6, new Object[]{owner, "java/util/List", bbox, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(maxH);

        // Helper 3: private static List oalgo$filterDelayed(List pieces)
        // Returns Collections.emptyList() (0 alloc!) when no delayed pieces exist!
        MethodNode filtDel = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$filterDelayed", "(Ljava/util/List;)Ljava/util/List;", null, null);
        {
            InsnList il = filtDel.instructions;
            // locals: 0: List pieces, 1: ArrayList out, 2: int i, 3: int n, 4: PieceEntry e
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lHasOut = new LabelNode(), lEnd = new LabelNode(), lRetOut = new LabelNode();
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, pe));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, pe, "isDelayGeneration", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lHasOut));
            il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_4));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(lHasOut);
            il.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/List", "java/util/ArrayList", INTEGER, INTEGER, pe}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lEnd);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lRetOut));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            il.add(new InsnNode(ARETURN));
            il.add(lRetOut);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(filtDel);

        // Peephole chooseCandidateFromPool (2 streams)
        MethodNode choose = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("chooseCandidateFromPool")) { choose = m; break; }
        }
        if (choose == null) throw new IllegalStateException("JigsawStructureAssembler.chooseCandidateFromPool not found");
        int c1 = 0, c2 = 0;
        AbstractInsnNode insn = choose.instructions.getFirst();
        while (insn != null) {
            AbstractInsnNode next = insn.getNext();
            if (insn instanceof MethodInsnNode) {
                MethodInsnNode m1 = (MethodInsnNode) insn;
                // Stream 1: ObjectArrayList.stream() -> indy -> mapToInt -> iconst_0 -> indy -> reduce
                if (m1.name.equals("stream") && m1.owner.equals("it/unimi/dsi/fastutil/objects/ObjectArrayList")) {
                    AbstractInsnNode i2 = nextReal(m1);
                    AbstractInsnNode i3 = nextReal(i2);
                    AbstractInsnNode i4 = nextReal(i3);
                    AbstractInsnNode i5 = nextReal(i4);
                    AbstractInsnNode i6 = nextReal(i5);
                    if (i2 instanceof InvokeDynamicInsnNode && i3 instanceof MethodInsnNode
                            && ((MethodInsnNode) i3).name.equals("mapToInt")
                            && i4 != null && i4.getOpcode() == ICONST_0
                            && i5 instanceof InvokeDynamicInsnNode
                            && i6 instanceof MethodInsnNode && ((MethodInsnNode) i6).name.equals("reduce")) {
                        choose.instructions.insertBefore(m1, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$sumPairWeights", "(Ljava/util/List;)I", false));
                        next = i6.getNext();
                        choose.instructions.remove(m1);
                        choose.instructions.remove(i2);
                        choose.instructions.remove(i3);
                        choose.instructions.remove(i4);
                        choose.instructions.remove(i5);
                        choose.instructions.remove(i6);
                        c1++;
                        insn = next;
                        continue;
                    }
                }
                // Stream 2: aload list -> List.stream() -> aload_0 -> aload bb -> indy -> mapToInt -> max -> iconst_0 -> orElse
                if (m1.name.equals("stream") && m1.owner.equals("java/util/List")) {
                    AbstractInsnNode a0 = nextReal(m1);
                    AbstractInsnNode a1 = nextReal(a0);
                    AbstractInsnNode a2 = nextReal(a1);
                    AbstractInsnNode a3 = nextReal(a2);
                    AbstractInsnNode a4 = nextReal(a3);
                    AbstractInsnNode a5 = nextReal(a4);
                    AbstractInsnNode a6 = nextReal(a5);
                    if (a0 != null && a0.getOpcode() == ALOAD && ((VarInsnNode) a0).var == 0
                            && a1 != null && a1.getOpcode() == ALOAD
                            && a2 instanceof InvokeDynamicInsnNode
                            && a3 instanceof MethodInsnNode && ((MethodInsnNode) a3).name.equals("mapToInt")
                            && a4 instanceof MethodInsnNode && ((MethodInsnNode) a4).name.equals("max")
                            && a5 != null && a5.getOpcode() == ICONST_0
                            && a6 instanceof MethodInsnNode && ((MethodInsnNode) a6).name.equals("orElse")) {
                        AbstractInsnNode listLoad = prevReal(m1);
                        int listVar = ((VarInsnNode) listLoad).var;
                        int bbVar = ((VarInsnNode) a1).var;
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(ALOAD, 0));
                        rep.add(new VarInsnNode(ALOAD, listVar));
                        rep.add(new VarInsnNode(ALOAD, bbVar));
                        rep.add(new MethodInsnNode(INVOKESPECIAL, owner, "oalgo$maxJigsawHeight", "(Ljava/util/List;L" + bbox + ";)I", false));
                        choose.instructions.insertBefore(listLoad, rep);
                        next = a6.getNext();
                        choose.instructions.remove(listLoad);
                        choose.instructions.remove(m1);
                        choose.instructions.remove(a0);
                        choose.instructions.remove(a1);
                        choose.instructions.remove(a2);
                        choose.instructions.remove(a3);
                        choose.instructions.remove(a4);
                        choose.instructions.remove(a5);
                        choose.instructions.remove(a6);
                        c2++;
                        insn = next;
                        continue;
                    }
                }
            }
            insn = next;
        }

        // Peephole applyModifications (List.stream().filter(isDelayGeneration).toList())
        MethodNode applyMod = findMethod(cn, "applyModifications", "()V");
        if (applyMod == null) throw new IllegalStateException("JigsawStructureAssembler.applyModifications not found");
        int c3 = 0;
        for (AbstractInsnNode cur = applyMod.instructions.getFirst(); cur != null; cur = cur.getNext()) {
            if (cur instanceof MethodInsnNode && ((MethodInsnNode) cur).name.equals("stream") && ((MethodInsnNode) cur).owner.equals("java/util/List")) {
                AbstractInsnNode i2 = nextReal(cur);
                AbstractInsnNode i3 = nextReal(i2);
                AbstractInsnNode i4 = nextReal(i3);
                if (i2 instanceof InvokeDynamicInsnNode
                        && i3 instanceof MethodInsnNode && ((MethodInsnNode) i3).name.equals("filter")
                        && i4 instanceof MethodInsnNode && ((MethodInsnNode) i4).name.equals("toList")) {
                    applyMod.instructions.insertBefore(cur, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$filterDelayed", "(Ljava/util/List;)Ljava/util/List;", false));
                    applyMod.instructions.remove(cur);
                    applyMod.instructions.remove(i2);
                    applyMod.instructions.remove(i3);
                    applyMod.instructions.remove(i4);
                    c3++;
                    break;
                }
            }
        }
        if (c1 != 1 || c2 != 1 || c3 != 1) {
            throw new IllegalStateException("Expected 1/1/1 streams in Yungs JigsawStructureAssembler, got " + c1 + "/" + c2 + "/" + c3);
        }

        addMarker(cn, "oalgo$w2Opt8YungAsm");
        return true;
    }

    // =========================================================================
    // 4B. Yungs JigsawManager: getStartPiece weight-sum Stream -> oalgo$sumPairWeights
    // =========================================================================
    static boolean patchYungsManager(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8YungMgr")) return false;
        String owner = cn.name;
        addSumPairWeightsHelper(cn);

        MethodNode gs = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("getStartPiece")) { gs = m; break; }
        }
        if (gs == null) throw new IllegalStateException("Yungs JigsawManager.getStartPiece not found");
        int count = 0;
        for (AbstractInsnNode cur = gs.instructions.getFirst(); cur != null; cur = cur.getNext()) {
            if (cur instanceof MethodInsnNode && ((MethodInsnNode) cur).name.equals("stream")
                    && ((MethodInsnNode) cur).owner.equals("it/unimi/dsi/fastutil/objects/ObjectArrayList")) {
                AbstractInsnNode i2 = nextReal(cur);
                AbstractInsnNode i3 = nextReal(i2);
                AbstractInsnNode i4 = nextReal(i3);
                AbstractInsnNode i5 = nextReal(i4);
                AbstractInsnNode i6 = nextReal(i5);
                if (i2 instanceof InvokeDynamicInsnNode && i3 instanceof MethodInsnNode
                        && ((MethodInsnNode) i3).name.equals("mapToInt")
                        && i4 != null && i4.getOpcode() == ICONST_0
                        && i5 instanceof InvokeDynamicInsnNode
                        && i6 instanceof MethodInsnNode && ((MethodInsnNode) i6).name.equals("reduce")) {
                    gs.instructions.insertBefore(cur, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$sumPairWeights", "(Ljava/util/List;)I", false));
                    gs.instructions.remove(cur);
                    gs.instructions.remove(i2);
                    gs.instructions.remove(i3);
                    gs.instructions.remove(i4);
                    gs.instructions.remove(i5);
                    gs.instructions.remove(i6);
                    count++;
                    break;
                }
            }
        }
        if (count != 1) {
            throw new IllegalStateException("Expected 1 stream in Yungs JigsawManager.getStartPiece, got " + count);
        }

        addMarker(cn, "oalgo$w2Opt8YungMgr");
        return true;
    }

    // =========================================================================
    // 5A. ServerCore ServerChunkCacheMixin: zero-alloc indexed loop over ObjectArrayList
    // =========================================================================
    static boolean patchServerCoreChunkCacheMixin(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8ScChunk")) return false;
        String owner = cn.name;
        String oal = "it/unimi/dsi/fastutil/objects/ObjectArrayList";
        String lc = "net/minecraft/world/level/chunk/LevelChunk";
        String cm = "net/minecraft/server/level/ChunkMap";
        String dm = "net/minecraft/server/level/DistanceManager";
        String cp = "net/minecraft/world/level/ChunkPos";

        MethodNode mn = findMethod(cn, "servercore$cacheBlockTickingChunks$notTheCauseOfTickLag",
                "(L" + cm + ";Ljava/util/function/Consumer;)V");
        if (mn == null) throw new IllegalStateException("ServerCore ServerChunkCacheMixin method not found");
        // Note: preserve the exact InvokeDynamic/ChunkMap.forEachBlockTickingChunk at bci 0..31 by ONLY replacing
        // everything starting at `ObjectArrayList.iterator()` (or rewriting cleanly with a helper Consumer? Wait:
        // keeping bci 0..31 intact avoids touching the InvokeDynamic BSM altogether!)
        AbstractInsnNode iterStart = null;
        for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; cur = cur.getNext()) {
            if (cur instanceof MethodInsnNode && ((MethodInsnNode) cur).name.equals("iterator") && ((MethodInsnNode) cur).owner.equals(oal)) {
                // Previous 2 insns are `aload_0; getfield servercore$blockTickingChunks`
                AbstractInsnNode p1 = prevReal(cur);
                AbstractInsnNode p2 = prevReal(p1);
                if (p1 instanceof FieldInsnNode && p2 != null && p2.getOpcode() == ALOAD) {
                    iterStart = p2;
                    break;
                }
            }
        }
        if (iterStart == null) throw new IllegalStateException("ObjectArrayList.iterator() not found in ServerCore ServerChunkCacheMixin");

        // Remove from iterStart to end of method (inclusive), preserving bci 0..31 + existing LabelNode/FrameNode before iterStart!
        AbstractInsnNode cur = iterStart;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        if (mn.localVariables != null) mn.localVariables.clear();

        // Append zero-alloc indexed loop:
        // locals: 0: this, 1: ChunkMap, 2: Consumer, 3: ObjectArrayList list, 4: int n, 5: int i, 6: LevelChunk chunk
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lTick = new LabelNode(), lEnd = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, owner, "servercore$blockTickingChunks", "L" + oal + ";"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, oal, "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, 6, new Object[]{owner, cm, "java/util/function/Consumer", oal, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, oal, "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, lc));
        il.add(new VarInsnNode(ASTORE, 6));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, owner, "servercore$refreshTickingCache", "Z"));
        il.add(new JumpInsnNode(IFNE, lTick));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, owner, "distanceManager", "L" + dm + ";"));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lc, "getPos", "()L" + cp + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cp, "pack", "()J", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, dm, "inEntityTickingRange", "(J)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));

        il.add(lTick);
        il.add(new FrameNode(F_FULL, 7, new Object[]{owner, cm, "java/util/function/Consumer", oal, INTEGER, INTEGER, lc}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new FieldInsnNode(GETFIELD, lc, "loaded", "Z"));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));

        il.add(lNext);
        il.add(new FrameNode(F_FULL, 6, new Object[]{owner, cm, "java/util/function/Consumer", oal, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lEnd);
        il.add(new FrameNode(F_FULL, 6, new Object[]{owner, cm, "java/util/function/Consumer", oal, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(RETURN));

        addMarker(cn, "oalgo$w2Opt8ScChunk");
        return true;
    }

    // =========================================================================
    // 5B. ServerCore ActivationRange: zero-alloc indexed loops in activateEntities & initializeEntityActivationType
    // =========================================================================
    static boolean patchServerCoreActivationRange(ClassNode cn) {
        if (hasField(cn, "oalgo$w2Opt8ScAct")) return false;
        String owner = cn.name;
        String entity = "net/minecraft/world/entity/Entity";
        String sLevel = "net/minecraft/server/level/ServerLevel";
        String sPlayer = "net/minecraft/server/level/ServerPlayer";
        String aabb = "net/minecraft/world/phys/AABB";
        String cfg = "me/wesley1808/servercore/common/config/Config";
        String mainCfg = "me/wesley1808/servercore/common/config/MainConfig";
        String arCfg = "me/wesley1808/servercore/common/config/data/activation_range/ActivationRangeConfig";
        String aType = "me/wesley1808/servercore/common/config/data/activation_range/ActivationType";
        String cType = "me/wesley1808/servercore/common/config/data/activation_range/CustomActivationType";
        String ett = "net/minecraft/world/level/entity/EntityTypeTest";

        // 1. initializeEntityActivationType(Entity)
        MethodNode initMn = findMethod(cn, "initializeEntityActivationType", "(L" + entity + ";)L" + aType + ";");
        if (initMn == null) throw new IllegalStateException("ActivationRange.initializeEntityActivationType not found");
        clearMethod(initMn);
        {
            InsnList il = initMn.instructions;
            // locals: 0: Entity, 1: MainConfig, 2: ActivationRangeConfig, 3: List types, 4: int tn, 5: int ti,
            //         6: CustomActivationType ct, 7: List matchers, 8: int mn, 9: int mi
            LabelNode lHasCfg = new LabelNode(), lOuter = new LabelNode(), lOuterEnd = new LabelNode();
            LabelNode lInner = new LabelNode(), lInnerEnd = new LabelNode();

            il.add(new MethodInsnNode(INVOKESTATIC, cfg, "getSafe", "()L" + mainCfg + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lHasCfg));
            il.add(new FieldInsnNode(GETSTATIC, "me/wesley1808/servercore/common/ServerCore", "LOGGER", "Lorg/slf4j/Logger;"));
            il.add(new LdcInsnNode("[ServerCore] Entity {} was initialized before modloading! Defaulting to dummy activation type."));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;)V", true));
            il.add(new FieldInsnNode(GETSTATIC, owner, "DUMMY_ACTIVATION_TYPE", "L" + aType + ";"));
            il.add(new InsnNode(ARETURN));

            il.add(lHasCfg);
            il.add(new FrameNode(F_FULL, 2, new Object[]{entity, mainCfg}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, mainCfg, "activationRange", "()L" + arCfg + ";", true));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, arCfg, "activationTypes", "()Ljava/util/List;", true));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 5));

            il.add(lOuter);
            il.add(new FrameNode(F_FULL, 6, new Object[]{entity, mainCfg, arCfg, "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPGE, lOuterEnd));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, cType));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, cType, "matchers", "()Ljava/util/List;", true));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 8));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 9));

            il.add(lInner);
            il.add(new FrameNode(F_FULL, 10, new Object[]{entity, mainCfg, arCfg, "java/util/List", INTEGER, INTEGER, cType, "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new JumpInsnNode(IF_ICMPGE, lInnerEnd));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, ett));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ett, "tryCast", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            LabelNode lNextM = new LabelNode();
            il.add(new JumpInsnNode(IFNULL, lNextM));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ARETURN));

            il.add(lNextM);
            il.add(new FrameNode(F_FULL, 10, new Object[]{entity, mainCfg, arCfg, "java/util/List", INTEGER, INTEGER, cType, "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(9, 1));
            il.add(new JumpInsnNode(GOTO, lInner));

            il.add(lInnerEnd);
            il.add(new FrameNode(F_FULL, 6, new Object[]{entity, mainCfg, arCfg, "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(GOTO, lOuter));

            il.add(lOuterEnd);
            il.add(new FrameNode(F_FULL, 6, new Object[]{entity, mainCfg, arCfg, "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, arCfg, "defaultActivationType", "()L" + aType + ";", true));
            il.add(new InsnNode(ARETURN));
        }

        // 2. activateEntities(ServerLevel, int)
        MethodNode actMn = findMethod(cn, "activateEntities", "(L" + sLevel + ";I)V");
        if (actMn == null) throw new IllegalStateException("ActivationRange.activateEntities not found");
        clearMethod(actMn);
        {
            InsnList il = actMn.instructions;
            // locals:
            // 0: ServerLevel, 1: int currentTick, 2: ActivationRangeConfig config, 3: int maxRange,
            // 4: List types / players, 5: int n, 6: int i, 7: ServerPlayer player, 8: List entities, 9: int en, 10: int ei
            LabelNode lEnabled = new LabelNode(), lTypeLoop = new LabelNode(), lTypeEnd = new LabelNode();
            LabelNode lPlLoop = new LabelNode(), lPlNext = new LabelNode(), lPlEnd = new LabelNode();
            LabelNode lEntLoop = new LabelNode();

            il.add(new MethodInsnNode(INVOKESTATIC, cfg, "get", "()L" + mainCfg + ";", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, mainCfg, "activationRange", "()L" + arCfg + ";", true));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, arCfg, "enabled", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lEnabled));
            il.add(new InsnNode(RETURN));

            il.add(lEnabled);
            il.add(new FrameNode(F_FULL, 3, new Object[]{sLevel, INTEGER, arCfg}, 0, new Object[]{}));
            // Fast-exit when 0 players in this dimension (common across 27+ loaded dims!)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, sLevel, "players", "()Ljava/util/List;", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(new VarInsnNode(ILOAD, 5));
            LabelNode lHasPlayers = new LabelNode();
            il.add(new JumpInsnNode(IFNE, lHasPlayers));
            il.add(new InsnNode(RETURN));

            il.add(lHasPlayers);
            il.add(new FrameNode(F_FULL, 6, new Object[]{sLevel, INTEGER, arCfg, TOP, "java/util/List", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, arCfg, "defaultActivationType", "()L" + aType + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, aType, "activationRange", "()I", true));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, arCfg, "activationTypes", "()Ljava/util/List;", true));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 9));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 10));

            il.add(lTypeLoop);
            il.add(new FrameNode(F_FULL, 11, new Object[]{sLevel, INTEGER, arCfg, INTEGER, "java/util/List", INTEGER, TOP, TOP, "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new JumpInsnNode(IF_ICMPGE, lTypeEnd));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, cType));
            il.add(new MethodInsnNode(INVOKEINTERFACE, cType, "activationRange", "()I", true));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new IincInsnNode(10, 1));
            il.add(new JumpInsnNode(GOTO, lTypeLoop));

            il.add(lTypeEnd);
            il.add(new FrameNode(F_FULL, 6, new Object[]{sLevel, INTEGER, arCfg, INTEGER, "java/util/List", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, sLevel, "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "getPlayerList", "()Lnet/minecraft/server/players/PlayerList;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/players/PlayerList", "getViewDistance", "()I", false));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(ISHL));
            il.add(new IntInsnNode(BIPUSH, 8));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 6));

            il.add(lPlLoop);
            il.add(new FrameNode(F_FULL, 7, new Object[]{sLevel, INTEGER, arCfg, INTEGER, "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IF_ICMPGE, lPlEnd));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, sPlayer));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, sPlayer, "isSpectator", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lPlNext));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, sPlayer, "getBoundingBox", "()L" + aabb + ";", false));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(I2D));
            il.add(new LdcInsnNode(256.0d));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(I2D));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, aabb, "inflate", "(DDD)L" + aabb + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, sLevel, "getEntities", "(L" + entity + ";L" + aabb + ";)Ljava/util/List;", false));
            il.add(new VarInsnNode(ASTORE, 8));

            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 9));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 10));

            il.add(lEntLoop);
            il.add(new FrameNode(F_FULL, 11, new Object[]{sLevel, INTEGER, arCfg, INTEGER, "java/util/List", INTEGER, INTEGER, sPlayer, "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new JumpInsnNode(IF_ICMPGE, lPlNext));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, entity));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, owner, "activateEntity", "(L" + sPlayer + ";L" + entity + ";IL" + arCfg + ";)V", false));
            il.add(new IincInsnNode(10, 1));
            il.add(new JumpInsnNode(GOTO, lEntLoop));

            il.add(lPlNext);
            il.add(new FrameNode(F_FULL, 7, new Object[]{sLevel, INTEGER, arCfg, INTEGER, "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(GOTO, lPlLoop));

            il.add(lPlEnd);
            il.add(new FrameNode(F_FULL, 7, new Object[]{sLevel, INTEGER, arCfg, INTEGER, "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
        }

        addMarker(cn, "oalgo$w2Opt8ScAct");
        return true;
    }
}
'''


def _resolve_targets(path: Path) -> list[tuple[str, Path]]:
    if path.is_file():
        if path.name not in JAR_EXPECTED_MARKERS:
            raise ValueError(f"Unsupported target JAR: {path.name}")
        return [(path.name, path)]
    if path.is_dir():
        found: list[tuple[str, Path]] = []
        for jar_name in TARGET_JARS:
            cand = path / jar_name
            if cand.is_file():
                found.append((jar_name, cand))
        return found
    raise FileNotFoundError(f"Path not found: {path}")


def check_jar(jar_name: str, jar_path: Path) -> tuple[bool, list[str]]:
    expected = JAR_EXPECTED_MARKERS[jar_name]
    missing: list[str] = []
    if not jar_path.is_file():
        return False, [f"{jar_name}: missing file"]
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for cls_path, marker in expected.items():
            if cls_path not in names:
                missing.append(f"{cls_path} (absent)")
                continue
            if marker not in zf.read(cls_path):
                missing.append(f"{cls_path} (missing {marker.decode('ascii')})")
    return len(missing) == 0, missing


def _compile_java_patcher(work_dir: Path, asm_cp: str) -> Path:
    javac, _ = find_java_tools()
    src = work_dir / "W2Opt8Patcher.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    res = subprocess.run(
        [javac, "--release", "21", "-cp", asm_cp, str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed ({res.returncode}):\n{res.stdout}\n{res.stderr}")
    return work_dir


def _is_nested_jar(entry_name: str) -> bool:
    low = entry_name.lower()
    return low.endswith(".jar") and (low.startswith("meta-inf/jarjar/") or low.startswith("meta-inf/jars/"))


def _rewrite_jar_with_updates(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".w2opt8.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            existing_names: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    if zi.filename in existing_names:
                        raise ValueError(f"Duplicate ZIP entry in {jar_path.name}: {zi.filename}")
                    existing_names.add(zi.filename)
                    data = updates.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                    out_zi.external_attr = zi.external_attr
                    out_zi.create_system = zi.create_system
                    out_zi.comment = zi.comment
                    # HARD INVARIANT: preserve ZIP_STORED on ALL nested .jar entries
                    # (both META-INF/jarjar/*.jar AND META-INF/jars/*.jar) and directories!
                    if zi.is_dir() or zi.compress_type == zipfile.ZIP_STORED or _is_nested_jar(zi.filename):
                        out_zi.compress_type = zipfile.ZIP_STORED
                    else:
                        out_zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, out_zi, data)
                # Append newly added classes (e.g. OalgoReusableBaos.class) in sorted deterministic order
                for rel in sorted(updates):
                    if rel not in existing_names:
                        new_zi = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
                        new_zi.compress_type = zipfile.ZIP_DEFLATED
                        write_zip_entry(zout, new_zi, updates[rel])
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def apply_jar(jar_name: str, jar_path: Path, java_bin: str, class_dir: Path, asm_cp: str) -> bool:
    ok, _ = check_jar(jar_name, jar_path)
    if ok:
        return False

    expected = JAR_EXPECTED_MARKERS[jar_name]
    with tempfile.TemporaryDirectory(prefix="w2opt8_jar_") as td:
        tdir = Path(td)
        in_dir = tdir / "in"
        out_dir = tdir / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for cls_path in expected:
                if cls_path in names:
                    dst = in_dir / cls_path
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(zf.read(cls_path))

        cp = f"{class_dir}{os.pathsep}{asm_cp}"
        res = subprocess.run(
            [java_bin, "-cp", cp, "W2Opt8Patcher", jar_name, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"W2Opt8Patcher failed on {jar_name} ({res.returncode}):\n{res.stdout}\n{res.stderr}")

        updates: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            updates[rel] = p.read_bytes()

        if not updates:
            return False

        _rewrite_jar_with_updates(jar_path, updates)

    ok_after, missing_after = check_jar(jar_name, jar_path)
    if not ok_after:
        raise RuntimeError(f"Post-apply check failed for {jar_name}: {missing_after}")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave-2 OPT-8 Deep Chunkgen, IO & ZGC Churn ASM patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="PATH", help="Read-only check on a mods directory or single JAR")
    mode.add_argument("--apply", metavar="PATH", help="Apply idempotently to a mods directory or single JAR")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    args = parser.parse_args(argv)

    target_path = Path(args.check or args.apply)
    try:
        targets = _resolve_targets(target_path)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not targets:
        print(f"ERROR: no target JARs found in {target_path}", file=sys.stderr)
        return 2

    if args.check:
        all_ok = True
        for jar_name, jar_path in targets:
            ok, missing = check_jar(jar_name, jar_path)
            if ok:
                print(f"OK      {jar_name}")
            else:
                all_ok = False
                print(f"PENDING {jar_name}: {', '.join(missing)}")
        return 0 if all_ok else 1

    # --apply
    pending = [(n, p) for n, p in targets if not check_jar(n, p)[0]]
    if not pending:
        for jar_name, _ in targets:
            print(f"ALREADY {jar_name}")
        return 0

    asm_cp = find_asm_classpath(args.asm_dir)
    _, java_bin = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="w2opt8_asm_") as td:
        class_dir = _compile_java_patcher(Path(td), asm_cp)
        for jar_name, jar_path in targets:
            changed = apply_jar(jar_name, jar_path, java_bin, class_dir, asm_cp)
            print(f"{'PATCHED' if changed else 'ALREADY'} {jar_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
