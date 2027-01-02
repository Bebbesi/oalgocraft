#!/usr/bin/env python3
"""Wave 9 (MC 26.4 / NeoForge 26.4.0.32-beta / JDK 25) Distant Horizons Group A patcher.

Optimizes StringPool, FullDataPointIdMap, SQLite JDBC4 PreparedStatement caching,
FullDataSourceV2Repo queries/flags, ChunkWrapper block-light scanning & cache carry-over,
LodDataBuilder deferred light reads & local quartY biome caching, DhLightingEngine
linear level-bucketed skylight BFS & zero-DhBlockPos chunk lighting, and dedicated-server
idle LOD thread gating/backoff.

Target JAR: DistantHorizons-Suite-26.4.jar (0 nested JiJs, 0 @Mixin classes touched,
0 new classes added, 100% disjoint from w09-dh-fix-mem, w09-dh-fix-allocs, and
w09-dh-fix-render).

Modified classes (10):
  1. com/seibel/distanthorizons/core/util/objects/pooling/StringPool.class
     - Lock-free open-addressed String[] intern table replacing per-char TrieNode
       StampedLock + ConcurrentHashMap<Character, TrieNode> (5.2s self CPU).
     - Adds oalgo$getPooledString(char[], int, int) and
       oalgo$getPooledStringAsciiBytes(byte[], int, int) (Latin-1/ISO-8859-1 parity).
  2. com/seibel/distanthorizons/core/dataObjects/fullData/FullDataPointIdMap.class
     - Bulk inputStream.readFully(byte[], 0, len) + reusable ThreadLocal byte[] +
       direct byte-slice separator scan ("_DH-BSW_") + StringPool Latin-1 interning
       (eliminates 3-CharArrayList checkout, per-byte readByte(), and dead HashMap).
     - Removes dead HashMap in serialize(DhDataOutputStream).
     - Hoists blockBiomePairList.hashCode() out of O(N^2) loop in generateHashCode()
       with 100% bit-exact parity.
  3. dh_sqlite/jdbc4/JDBC4Connection.class
     - Bounded per-connection PreparedStatement cache (max 32 entries) for single-statement
       SELECT/INSERT/UPDATE/DELETE queries (0% overlap with AbstractDhRepo).
     - Removes on borrow (reentrant-safe), puts back on close, physically closes all
       cached statements in close() before super.close().
  4. dh_sqlite/jdbc4/JDBC4PreparedStatement.class
     - Intercepts close() for poolable statements: resets generated keys, result set
       (disabling closeStmt recursion), maxRows, queryTimeout, batch/parameters/bindings,
       and native stmt via SafeStmtPtr.safeRunInt(DB::reset) before returning to cache;
       tracks oalgo$inPool for idempotent double-close safety.
     - Overrides getResultSet() to restore cached rs.colsMeta (skips DB.column_names JNI).
  5. com/seibel/distanthorizons/core/sql/repo/FullDataSourceV2Repo.class
     - Replaces name-based ResultSet getters with 1-based column indices in explicit-column
       queries (getPositionsToUpdate, getChildPositionsToRegen, getAllPositions,
       getTimestampForPos, getTimestampsForRange); leaves SELECT * DTO methods untouched.
     - Uses stmt.executeUpdate() in setApplyToFlag() with closed/corrupted DB guards.
     - Preserves all prior w2Opt8 and srvhh_08 anchors (putAllBytes, etc.).
  6. com/seibel/distanthorizons/common/wrappers/chunk/ChunkWrapper.class
     - Rewrites getWorldBlockLightPosList() to build into a local ArrayList via
       LevelChunkSection.hasOnlyAir() + LevelChunkSection.maybeHas(oalgo$LIGHT_PRED)
       (static LambdaMetafactory predicate checking BlockState.getLightEmission() > 0),
       skipping ~95% of sections without NeoForge dynamic-light overhead.
     - Marks blockLightPosList volatile, publishes min/maxNonEmptyHeight once, and carries
       over blockLightPosList/minNonEmptyHeight/maxNonEmptyHeight in copy()/copyWithLevel().
     - Preserves oalgo$optDhV1 and oalgo$w2Opt8Chunk anchors.
  7. com/seibel/distanthorizons/core/dataObjects/transformers/LodDataBuilder.class
     - Hoists DhApiChunkProcessingEvent listener check & EventParam allocation outside loops.
     - Replaces per-Y oalgo$getBiomeQuart ThreadLocal lookups with local quartY cache.
     - Defers getDhBlockLight/getDhSkyLight until run transitions and checks == before equals.
     - Preserves oalgo$w2Opt8Lod, oalgo$TL_BIOME, oalgo$getBiomeQuart, oalgo$clearBiomeCache.
  8. com/seibel/distanthorizons/core/generation/DhLightingEngine.class
     - Replaces exponential recursive DFS in bakeDataSourceSkyLight() with linear O(V)
       level-bucketed BFS using ThreadLocal scratch buckets and precomputed byte[] opacity
       table, preserving Pass 0, Pass 1/2 skylight propagation, and Pass 3 opaque/semi-opaque
       attenuation with bit-exact parity.
     - Eliminates ~230k DhBlockPos allocations + getMinBlockX/Z calls in lightChunk() skylight
       seeding and guards bigglobe check with 1-char fast reject.
     - Preserves oalgo$neighborBit anchor and public recursivelyLightAdjacentDataPoints ABI.
  9. com/seibel/distanthorizons/core/file/fullDatafile/V2/FullDataUpdatePropagatorV2.class
     - Gates dedicated-server tryQueueRegeneration() via AbstractDhServerLevel.shouldDoWorldGen()
       (idle 0-player gate; Chunky pregen via runParentUpdates unaffected).
     - Adaptive idle backoff in runUpdateQueue() (250ms -> 500 -> 1000 -> 2000ms, 5000ms when
       dedicated server has 0 players) + empty-list early returns in runParentUpdates/runChildUpdates.
     - Hoists 4x per-child setApplyToChild(parentPos, false) calls in lambda$runChildUpdates$0
       to a single call after the 4-child loop.
     - Keeps autoCommit=true in lambda$runParentUpdates$1 so concurrent DH-Update Propagator
       threads never attempt DEFERRED read->write upgrades (SQLITE_BUSY_SNAPSHOT) under WAL.
     - Preserves getMaxPropagateTaskCount() untouched for FullDataUpdatePropagatorV2Mixin.
 10. com/seibel/distanthorizons/core/generation/queues/LodRequestModule.class
     - Sleeps 500ms instead of 20ms in tickLoop() when !isWorldGenRunning() and
       !onWorldGenCompleteListener.shouldDoWorldGen().

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES), explicit
F_FULL FrameNodes, CheckClassAdapter + BasicVerifier, canonical deterministic sorted ZIP
rewrite, atomic replace, and testzip() verification.

Usage:
  py -3 port/tools/patch_dh_stringpool_sqlite_26_4.py --check [--jar <jar>] [--mods <dir>] [<path>...]
  py -3 port/tools/patch_dh_stringpool_sqlite_26_4.py --apply [--jar <jar>] [--mods <dir>] [<path>...]
Exit codes: 0 up-to-date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

DH_SUITE_JAR = "DistantHorizons-Suite-26.4.jar"
DH_LEGACY_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"
CANONICAL_DATE_TIME = (2026, 4, 1, 0, 0, 0)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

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
import org.objectweb.asm.tree.IincInsnNode;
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
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class W09DhStringPoolSqlitePatcher implements Opcodes {
    private static final String MARKER = "oalgo$w9SpV1";

    // Target internal names (10 classes, strictly disjoint Group A)
    private static final String STRING_POOL = "com/seibel/distanthorizons/core/util/objects/pooling/StringPool";
    private static final String ID_MAP = "com/seibel/distanthorizons/core/dataObjects/fullData/FullDataPointIdMap";
    private static final String JDBC4_CONN = "dh_sqlite/jdbc4/JDBC4Connection";
    private static final String JDBC3_CONN = "dh_sqlite/jdbc3/JDBC3Connection";
    private static final String SQLITE_CONN = "dh_sqlite/SQLiteConnection";
    private static final String JDBC4_PSTMT = "dh_sqlite/jdbc4/JDBC4PreparedStatement";
    private static final String JDBC3_PSTMT = "dh_sqlite/jdbc3/JDBC3PreparedStatement";
    private static final String CORE_PSTMT = "dh_sqlite/core/CorePreparedStatement";
    private static final String JDBC4_STMT = "dh_sqlite/jdbc4/JDBC4Statement";
    private static final String JDBC3_STMT = "dh_sqlite/jdbc3/JDBC3Statement";
    private static final String CORE_STMT = "dh_sqlite/core/CoreStatement";
    private static final String CORE_RS = "dh_sqlite/core/CoreResultSet";
    private static final String SAFE_PTR = "dh_sqlite/core/SafeStmtPtr";
    private static final String SAFE_INT_FN = "dh_sqlite/core/SafeStmtPtr$SafePtrIntFunction";
    private static final String SQLITE_DB = "dh_sqlite/core/DB";
    private static final String V2_REPO = "com/seibel/distanthorizons/core/sql/repo/FullDataSourceV2Repo";
    private static final String CHUNK_WRAP = "com/seibel/distanthorizons/common/wrappers/chunk/ChunkWrapper";
    private static final String LOD_BUILDER = "com/seibel/distanthorizons/core/dataObjects/transformers/LodDataBuilder";
    private static final String LIGHT_ENGINE = "com/seibel/distanthorizons/core/generation/DhLightingEngine";
    private static final String PROPAGATOR = "com/seibel/distanthorizons/core/file/fullDatafile/V2/FullDataUpdatePropagatorV2";
    private static final String REQ_MOD = "com/seibel/distanthorizons/core/generation/queues/LodRequestModule";

    // External / DH / MC types
    private static final String OBJ = "java/lang/Object";
    private static final String STR = "java/lang/String";
    private static final String SB = "java/lang/StringBuilder";
    private static final String THROW = "java/lang/Throwable";
    private static final String EXC = "java/lang/Exception";
    private static final String RUNTIME_EX = "java/lang/RuntimeException";
    private static final String INT_EX = "java/lang/InterruptedException";
    private static final String THREAD = "java/lang/Thread";
    private static final String THREAD_LOCAL = "java/lang/ThreadLocal";
    private static final String MATH = "java/lang/Math";
    private static final String STD_CHARSETS = "java/nio/charset/StandardCharsets";
    private static final String CHARSET = "java/nio/charset/Charset";
    private static final String ARRAY_LIST = "java/util/ArrayList";
    private static final String HASH_MAP = "java/util/HashMap";
    private static final String HASH_SET = "java/util/HashSet";
    private static final String COLLECTION = "java/util/Collection";
    private static final String ITERATOR = "java/util/Iterator";
    private static final String PREDICATE = "java/util/function/Predicate";
    private static final String SQL_CONN = "java/sql/Connection";
    private static final String SQL_PSTMT = "java/sql/PreparedStatement";
    private static final String SQL_RS = "java/sql/ResultSet";
    private static final String SQL_EX = "java/sql/SQLException";
    private static final String CHAR_LIST = "it/unimi/dsi/fastutil/chars/CharArrayList";
    private static final String LONG_LIST = "it/unimi/dsi/fastutil/longs/LongArrayList";

    private static final String DH_DIS = "com/seibel/distanthorizons/core/util/objects/dataStreams/DhDataInputStream";
    private static final String ILEVEL = "com/seibel/distanthorizons/core/wrapperInterfaces/world/ILevelWrapper";
    private static final String ICHUNK = "com/seibel/distanthorizons/core/wrapperInterfaces/chunk/IChunkWrapper";
    private static final String IBIOME = "com/seibel/distanthorizons/core/wrapperInterfaces/world/IBiomeWrapper";
    private static final String IBLOCK = "com/seibel/distanthorizons/core/wrapperInterfaces/block/IBlockStateWrapper";
    private static final String IWRAP_FACT = "com/seibel/distanthorizons/core/wrapperInterfaces/IWrapperFactory";
    private static final String BB_PAIR = "com/seibel/distanthorizons/core/dataObjects/BlockBiomeWrapperPair";
    private static final String DATA_CORRUPT_EX = "com/seibel/distanthorizons/core/util/objects/DataCorruptedException";
    private static final String DH_SEC_POS = "com/seibel/distanthorizons/core/pos/DhSectionPos";
    private static final String DH_BLOCK_POS = "com/seibel/distanthorizons/core/pos/blockPos/DhBlockPos";
    private static final String DH_CHUNK_POS = "com/seibel/distanthorizons/core/pos/DhChunkPos";
    private static final String LOD_UTIL = "com/seibel/distanthorizons/core/util/LodUtil";
    private static final String FULL_DP_UTIL = "com/seibel/distanthorizons/core/util/FullDataPointUtil";
    private static final String FULL_DS_V2 = "com/seibel/distanthorizons/core/dataObjects/fullData/sources/FullDataSourceV2";
    private static final String DB_CLOSED_EX = "com/seibel/distanthorizons/core/sql/DbConnectionClosedException";
    private static final String DB_CORRUPT_EX = "com/seibel/distanthorizons/core/sql/DbCorruptedException";
    private static final String API_EVT_INJ = "com/seibel/distanthorizons/coreapi/DependencyInjection/ApiEventInjector";
    private static final String CHUNK_PROC_EVT = "com/seibel/distanthorizons/api/methods/events/abstractEvents/DhApiChunkProcessingEvent";
    private static final String CHUNK_PROC_PARAM = CHUNK_PROC_EVT + "$EventParam";
    private static final String ABS_SRV_LVL = "com/seibel/distanthorizons/core/level/AbstractDhServerLevel";
    private static final String IDH_LVL = "com/seibel/distanthorizons/core/level/IDhLevel";
    private static final String IMINE_SHARED = "com/seibel/distanthorizons/core/wrapperInterfaces/minecraft/IMinecraftSharedWrapper";
    private static final String FDSP_V2 = "com/seibel/distanthorizons/core/file/fullDatafile/V2/FullDataSourceProviderV2";
    private static final String WG_LISTENER = "com/seibel/distanthorizons/core/file/fullDatafile/GeneratedFullDataSourceProvider$IOnWorldGenCompleteListener";
    private static final String LIGHT_STACK = LIGHT_ENGINE + "$StableLightPosStack";

    private static final String MC_CHUNK_ACCESS = "net/minecraft/world/level/chunk/ChunkAccess";
    private static final String MC_SECTION = "net/minecraft/world/level/chunk/LevelChunkSection";
    private static final String MC_BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";

    private static final Handle LMF_HANDLE = new Handle(
        H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
            + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
            + "Ljava/lang/invoke/CallSite;",
        false
    );

    @FunctionalInterface
    private interface ClassPatcher {
        byte[] patch(byte[] original);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: W09DhStringPoolSqlitePatcher <check|apply> <jarPath> [outDir]");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        Path jarPath = Path.of(args[1]);
        Path outDir = (args.length >= 3) ? Path.of(args[2]) : null;
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("JAR not found: " + jarPath);
            System.exit(2);
        }

        Map<String, ClassPatcher> targets = new LinkedHashMap<>();
        targets.put(STRING_POOL + ".class", W09DhStringPoolSqlitePatcher::patchStringPool);
        targets.put(ID_MAP + ".class", W09DhStringPoolSqlitePatcher::patchFullDataPointIdMap);
        targets.put(JDBC4_CONN + ".class", W09DhStringPoolSqlitePatcher::patchJdbc4Connection);
        targets.put(JDBC4_PSTMT + ".class", W09DhStringPoolSqlitePatcher::patchJdbc4PreparedStatement);
        targets.put(V2_REPO + ".class", W09DhStringPoolSqlitePatcher::patchFullDataSourceV2Repo);
        targets.put(CHUNK_WRAP + ".class", W09DhStringPoolSqlitePatcher::patchChunkWrapper);
        targets.put(LOD_BUILDER + ".class", W09DhStringPoolSqlitePatcher::patchLodDataBuilder);
        targets.put(LIGHT_ENGINE + ".class", W09DhStringPoolSqlitePatcher::patchDhLightingEngine);
        targets.put(PROPAGATOR + ".class", W09DhStringPoolSqlitePatcher::patchFullDataUpdatePropagatorV2);
        targets.put(REQ_MOD + ".class", W09DhStringPoolSqlitePatcher::patchLodRequestModule);

        int pending = 0;
        int errors = 0;
        int patchedCount = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            for (Map.Entry<String, ClassPatcher> e : targets.entrySet()) {
                String entryName = e.getKey();
                ZipEntry ze = zf.getEntry(entryName);
                if (ze == null) {
                    System.err.println("MISSING_CLASS: " + entryName);
                    errors++;
                    continue;
                }
                byte[] orig = readEntry(zf, ze);
                try {
                    byte[] updated = e.getValue().patch(orig);
                    if (updated == null) {
                        verifyClass(orig, entryName);
                        System.out.println("ALREADY_PATCHED: " + entryName);
                    } else {
                        verifyClass(updated, entryName);
                        if (apply) {
                            if (outDir == null) {
                                throw new IllegalStateException("outDir required in apply mode");
                            }
                            Path dest = outDir.resolve(entryName);
                            Files.createDirectories(dest.getParent());
                            Files.write(dest, updated);
                            patchedCount++;
                            System.out.println("PATCHED: " + entryName);
                        } else {
                            pending++;
                            System.out.println("NEEDS_PATCH: " + entryName);
                        }
                    }
                } catch (Throwable ex) {
                    System.err.println("PATCH_ERROR: " + entryName + " -> " + ex.getMessage());
                    ex.printStackTrace(System.err);
                    errors++;
                }
            }
        }

        if (errors > 0) {
            System.exit(2);
        }
        if (!apply) {
            System.out.println("SUMMARY: check pending=" + pending + " total=" + targets.size());
            System.exit(pending > 0 ? 1 : 0);
        }
        System.out.println("SUMMARY: apply patched=" + patchedCount + " total=" + targets.size());
        System.exit(0);
    }

    // =========================================================================
    // Common ASM & Verification Helpers
    // =========================================================================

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

    private static boolean hasMarker(ClassNode cn) {
        return findField(cn, MARKER) != null;
    }

    private static void addMarker(ClassNode cn) {
        if (findField(cn, MARKER) == null) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                MARKER, "Z", null, Integer.valueOf(1)));
        }
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return f;
        }
        return null;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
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

    private static MethodNode getOrCreateMethod(ClassNode cn, int access, String name, String desc, String[] exceptions) {
        MethodNode m = findMethod(cn, name, desc);
        if (m != null) {
            m.access = access;
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            if (m.localVariables != null) m.localVariables.clear();
            return m;
        }
        m = new MethodNode(access, name, desc, null, exceptions);
        cn.methods.add(m);
        return m;
    }

    private static void resetMethodBody(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getPrevious();
        }
        return n;
    }

    private static FrameNode fullFrame(Object[] locals, Object[] stack) {
        return new FrameNode(F_NEW, locals.length, locals, stack.length, stack);
    }

    private static void appendLocalsToFrames(
            MethodNode mn,
            AbstractInsnNode startExcl,
            AbstractInsnNode endExcl,
            int targetSlot,
            Object... newTypes) {
        for (AbstractInsnNode n = startExcl; n != null && n != endExcl; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                if (fn.type != F_FULL && fn.type != F_NEW) {
                    throw new IllegalStateException("Unexpected non-F_FULL frame in " + mn.name + ": " + fn.type);
                }
                List<Object> expanded = expandLocalSlots(fn.local);
                while (expanded.size() < targetSlot) {
                    expanded.add(TOP);
                }
                for (int i = 0; i < newTypes.length; i++) {
                    Object t = newTypes[i];
                    int slotIdx = targetSlot + i;
                    if (slotIdx < expanded.size()) {
                        expanded.set(slotIdx, t);
                    } else {
                        expanded.add(t);
                    }
                    if (t == LONG || t == DOUBLE) {
                        // caller should pass single-slot types or handle slot spacing explicitly
                    }
                }
                fn.local = compactLocalSlots(expanded);
            }
        }
    }

    private static List<Object> expandLocalSlots(List<Object> asmLocals) {
        List<Object> slots = new ArrayList<>();
        if (asmLocals != null) {
            for (Object t : asmLocals) {
                slots.add(t);
                if (t == LONG || t == DOUBLE) {
                    slots.add(null); // second half marker
                }
            }
        }
        return slots;
    }

    private static List<Object> compactLocalSlots(List<Object> slots) {
        List<Object> out = new ArrayList<>(slots.size());
        for (int i = 0; i < slots.size(); i++) {
            Object t = slots.get(i);
            if (t == null) continue;
            out.add(t);
        }
        return out;
    }

    private static void verifyClass(byte[] classBytes, String label) {
        ClassReader cr = new ClassReader(classBytes);
        ClassWriter cw = new ClassWriter(0);
        CheckClassAdapter cca = new CheckClassAdapter(cw, true);
        cr.accept(cca, 0);

        ClassNode cn = new ClassNode();
        new ClassReader(classBytes).accept(cn, 0);
        for (MethodNode m : cn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || m.instructions.size() == 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, m);
            } catch (Exception ex) {
                StringWriter sw = new StringWriter();
                ex.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException(
                    "BasicVerifier failed on " + label + " :: " + m.name + m.desc + ": " + ex.getMessage() + "\n" + sw);
            }
        }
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

    // =========================================================================
    // A1. StringPool — Lock-free open-addressed String[] intern table
    // =========================================================================
    private static byte[] patchStringPool(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasMarker(cn)) {
            return null;
        }
        addMarker(cn);

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_VOLATILE, "oalgo$table", "[Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_VOLATILE, "oalgo$size", "I", null, null));

        // 1. Rewrite <init>()V -> root = null; oalgo$table = new String[4096]; oalgo$size = 0;
        MethodNode init = requireMethod(cn, "<init>", "()V");
        resetMethodBody(init);
        InsnList il = init.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, OBJ, "<init>", "()V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new FieldInsnNode(PUTFIELD, STRING_POOL, "root",
            "Lcom/seibel/distanthorizons/core/util/objects/pooling/StringPool$TrieNode;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new IntInsnNode(SIPUSH, 4096));
        il.add(new TypeInsnNode(ANEWARRAY, STR));
        il.add(new FieldInsnNode(PUTFIELD, STRING_POOL, "oalgo$table", "[Ljava/lang/String;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_0));
        il.add(new FieldInsnNode(PUTFIELD, STRING_POOL, "oalgo$size", "I"));
        il.add(new InsnNode(RETURN));

        // 2. private static boolean oalgo$equalsChars(String s, char[] chars, int offset, int length)
        MethodNode eqChars = getOrCreateMethod(cn, ACC_PRIVATE | ACC_STATIC, "oalgo$equalsChars",
            "(Ljava/lang/String;[CII)Z", null);
        {
            InsnList c = eqChars.instructions;
            LabelNode loop = new LabelNode();
            LabelNode retTrue = new LabelNode();
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 4));
            c.add(loop);
            c.add(fullFrame(new Object[]{STR, "[C", INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new JumpInsnNode(IF_ICMPGE, retTrue));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "charAt", "(I)C", false));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new InsnNode(IADD));
            c.add(new InsnNode(CALOAD));
            LabelNode next = new LabelNode();
            c.add(new JumpInsnNode(IF_ICMPEQ, next));
            c.add(new InsnNode(ICONST_0));
            c.add(new InsnNode(IRETURN));
            c.add(next);
            c.add(fullFrame(new Object[]{STR, "[C", INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new IincInsnNode(4, 1));
            c.add(new JumpInsnNode(GOTO, loop));
            c.add(retTrue);
            c.add(fullFrame(new Object[]{STR, "[C", INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IRETURN));
        }

        // 3. private static boolean oalgo$equalsAsciiBytes(String s, byte[] bytes, int offset, int length)
        MethodNode eqBytes = getOrCreateMethod(cn, ACC_PRIVATE | ACC_STATIC, "oalgo$equalsAsciiBytes",
            "(Ljava/lang/String;[BII)Z", null);
        {
            InsnList c = eqBytes.instructions;
            LabelNode loop = new LabelNode();
            LabelNode retTrue = new LabelNode();
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 4));
            c.add(loop);
            c.add(fullFrame(new Object[]{STR, "[B", INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new JumpInsnNode(IF_ICMPGE, retTrue));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "charAt", "(I)C", false));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new InsnNode(IADD));
            c.add(new InsnNode(BALOAD));
            c.add(new IntInsnNode(SIPUSH, 255));
            c.add(new InsnNode(IAND));
            LabelNode next = new LabelNode();
            c.add(new JumpInsnNode(IF_ICMPEQ, next));
            c.add(new InsnNode(ICONST_0));
            c.add(new InsnNode(IRETURN));
            c.add(next);
            c.add(fullFrame(new Object[]{STR, "[B", INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new IincInsnNode(4, 1));
            c.add(new JumpInsnNode(GOTO, loop));
            c.add(retTrue);
            c.add(fullFrame(new Object[]{STR, "[B", INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IRETURN));
        }

        // 4. private synchronized String oalgo$insertSlow(String created, int hash)
        // Double-checks current table by String.equals, inserts or rehashes (up to 262144 slots).
        MethodNode insertSlow = getOrCreateMethod(cn, ACC_PRIVATE | ACC_SYNCHRONIZED, "oalgo$insertSlow",
            "(Ljava/lang/String;I)Ljava/lang/String;", null);
        {
            // locals: 0=this, 1=created, 2=hash, 3=tbl, 4=mask, 5=idx, 6=existing, 7=newTbl, 8=newMask, 9=i, 10=e, 11=eh, 12=nIdx
            InsnList c = insertSlow.instructions;
            LabelNode probeLoop = new LabelNode();
            LabelNode probeNext = new LabelNode();
            LabelNode notFound = new LabelNode();
            LabelNode doRehash = new LabelNode();
            LabelNode rehashLoop = new LabelNode();
            LabelNode rehashProbe = new LabelNode();
            LabelNode rehashNext = new LabelNode();
            LabelNode rehashDone = new LabelNode();
            LabelNode newInsertProbe = new LabelNode();

            // ensure created.hashCode() is cached before publication
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "hashCode", "()I", false));
            c.add(new InsnNode(POP));

            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, STRING_POOL, "oalgo$table", "[Ljava/lang/String;"));
            c.add(new VarInsnNode(ASTORE, 3));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISUB));
            c.add(new VarInsnNode(ISTORE, 4));

            // idx = (hash ^ (hash >>> 16)) & mask
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new IntInsnNode(BIPUSH, 16));
            c.add(new InsnNode(IUSHR));
            c.add(new InsnNode(IXOR));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new InsnNode(IAND));
            c.add(new VarInsnNode(ISTORE, 5));

            c.add(probeLoop);
            c.add(fullFrame(new Object[]{STRING_POOL, STR, INTEGER, "[Ljava/lang/String;", INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ASTORE, 6));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new JumpInsnNode(IFNULL, notFound));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "equals", "(Ljava/lang/Object;)Z", false));
            c.add(new JumpInsnNode(IFEQ, probeNext));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new InsnNode(ARETURN));

            c.add(probeNext);
            c.add(fullFrame(new Object[]{STRING_POOL, STR, INTEGER, "[Ljava/lang/String;", INTEGER, INTEGER, STR}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new InsnNode(IAND));
            c.add(new VarInsnNode(ISTORE, 5));
            c.add(new JumpInsnNode(GOTO, probeLoop));

            // notFound: check if (oalgo$size + 1) * 2 >= tbl.length
            c.add(notFound);
            c.add(fullFrame(new Object[]{STRING_POOL, STR, INTEGER, "[Ljava/lang/String;", INTEGER, INTEGER, STR}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, STRING_POOL, "oalgo$size", "I"));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IADD));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISHL));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new JumpInsnNode(IF_ICMPGE, doRehash));

            // Direct insert into tbl[idx]
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new InsnNode(AASTORE));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, STRING_POOL, "oalgo$size", "I"));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IADD));
            c.add(new FieldInsnNode(PUTFIELD, STRING_POOL, "oalgo$size", "I"));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new InsnNode(ARETURN));

            // doRehash: if tbl.length >= 262144 return created (bounded table cap = 131,072 entries)
            c.add(doRehash);
            c.add(fullFrame(new Object[]{STRING_POOL, STR, INTEGER, "[Ljava/lang/String;", INTEGER, INTEGER, STR}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new LdcInsnNode(Integer.valueOf(262144)));
            LabelNode canGrow = new LabelNode();
            c.add(new JumpInsnNode(IF_ICMPLT, canGrow));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new InsnNode(ARETURN));

            c.add(canGrow);
            c.add(fullFrame(new Object[]{STRING_POOL, STR, INTEGER, "[Ljava/lang/String;", INTEGER, INTEGER, STR}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISHL));
            c.add(new TypeInsnNode(ANEWARRAY, STR));
            c.add(new VarInsnNode(ASTORE, 7));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISUB));
            c.add(new VarInsnNode(ISTORE, 8));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 9));

            c.add(rehashLoop);
            c.add(fullFrame(
                new Object[]{STRING_POOL, STR, INTEGER, "[Ljava/lang/String;", INTEGER, INTEGER, STR,
                             "[Ljava/lang/String;", INTEGER, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 9));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new JumpInsnNode(IF_ICMPGE, rehashDone));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new VarInsnNode(ILOAD, 9));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ASTORE, 10));
            c.add(new VarInsnNode(ALOAD, 10));
            c.add(new JumpInsnNode(IFNULL, rehashNext));
            c.add(new VarInsnNode(ALOAD, 10));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "hashCode", "()I", false));
            c.add(new VarInsnNode(ISTORE, 11));
            c.add(new VarInsnNode(ILOAD, 11));
            c.add(new VarInsnNode(ILOAD, 11));
            c.add(new IntInsnNode(BIPUSH, 16));
            c.add(new InsnNode(IUSHR));
            c.add(new InsnNode(IXOR));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new InsnNode(IAND));
            c.add(new VarInsnNode(ISTORE, 12));

            c.add(rehashProbe);
            c.add(fullFrame(
                new Object[]{STRING_POOL, STR, INTEGER, "[Ljava/lang/String;", INTEGER, INTEGER, STR,
                             "[Ljava/lang/String;", INTEGER, INTEGER, STR, INTEGER, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new InsnNode(AALOAD));
            LabelNode putOld = new LabelNode();
            c.add(new JumpInsnNode(IFNULL, putOld));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new InsnNode(IAND));
            c.add(new VarInsnNode(ISTORE, 12));
            c.add(new JumpInsnNode(GOTO, rehashProbe));

            c.add(putOld);
            c.add(fullFrame(
                new Object[]{STRING_POOL, STR, INTEGER, "[Ljava/lang/String;", INTEGER, INTEGER, STR,
                             "[Ljava/lang/String;", INTEGER, INTEGER, STR, INTEGER, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new VarInsnNode(ALOAD, 10));
            c.add(new InsnNode(AASTORE));

            c.add(rehashNext);
            c.add(fullFrame(
                new Object[]{STRING_POOL, STR, INTEGER, "[Ljava/lang/String;", INTEGER, INTEGER, STR,
                             "[Ljava/lang/String;", INTEGER, INTEGER},
                new Object[]{}));
            c.add(new IincInsnNode(9, 1));
            c.add(new JumpInsnNode(GOTO, rehashLoop));

            // Insert created into newTbl
            c.add(rehashDone);
            c.add(fullFrame(
                new Object[]{STRING_POOL, STR, INTEGER, "[Ljava/lang/String;", INTEGER, INTEGER, STR,
                             "[Ljava/lang/String;", INTEGER, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new IntInsnNode(BIPUSH, 16));
            c.add(new InsnNode(IUSHR));
            c.add(new InsnNode(IXOR));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new InsnNode(IAND));
            c.add(new VarInsnNode(ISTORE, 12));

            c.add(newInsertProbe);
            c.add(fullFrame(
                new Object[]{STRING_POOL, STR, INTEGER, "[Ljava/lang/String;", INTEGER, INTEGER, STR,
                             "[Ljava/lang/String;", INTEGER, INTEGER, TOP, TOP, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new InsnNode(AALOAD));
            LabelNode putCreated = new LabelNode();
            c.add(new JumpInsnNode(IFNULL, putCreated));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new InsnNode(IAND));
            c.add(new VarInsnNode(ISTORE, 12));
            c.add(new JumpInsnNode(GOTO, newInsertProbe));

            c.add(putCreated);
            c.add(fullFrame(
                new Object[]{STRING_POOL, STR, INTEGER, "[Ljava/lang/String;", INTEGER, INTEGER, STR,
                             "[Ljava/lang/String;", INTEGER, INTEGER, TOP, TOP, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new InsnNode(AASTORE));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, STRING_POOL, "oalgo$size", "I"));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IADD));
            c.add(new FieldInsnNode(PUTFIELD, STRING_POOL, "oalgo$size", "I"));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new FieldInsnNode(PUTFIELD, STRING_POOL, "oalgo$table", "[Ljava/lang/String;"));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new InsnNode(ARETURN));
        }

        // 5. public String oalgo$getPooledString(char[] chars, int offset, int length)
        MethodNode getChars = getOrCreateMethod(cn, ACC_PUBLIC, "oalgo$getPooledString",
            "([CII)Ljava/lang/String;", null);
        {
            // locals: 0=this, 1=chars, 2=offset, 3=length, 4=h, 5=i/mask, 6=tbl, 7=idx, 8=s
            InsnList c = getChars.instructions;
            LabelNode nonEmpty = new LabelNode();
            LabelNode hashLoop = new LabelNode();
            LabelNode hashDone = new LabelNode();
            LabelNode probeLoop = new LabelNode();
            LabelNode probeNext = new LabelNode();
            LabelNode miss = new LabelNode();

            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new JumpInsnNode(IFGT, nonEmpty));
            c.add(new LdcInsnNode(""));
            c.add(new InsnNode(ARETURN));

            c.add(nonEmpty);
            c.add(fullFrame(new Object[]{STRING_POOL, "[C", INTEGER, INTEGER}, new Object[]{}));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 4));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 5));

            c.add(hashLoop);
            c.add(fullFrame(new Object[]{STRING_POOL, "[C", INTEGER, INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new JumpInsnNode(IF_ICMPGE, hashDone));
            c.add(new IntInsnNode(BIPUSH, 31));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new InsnNode(IMUL));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new InsnNode(IADD));
            c.add(new InsnNode(CALOAD));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ISTORE, 4));
            c.add(new IincInsnNode(5, 1));
            c.add(new JumpInsnNode(GOTO, hashLoop));

            c.add(hashDone);
            c.add(fullFrame(new Object[]{STRING_POOL, "[C", INTEGER, INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, STRING_POOL, "oalgo$table", "[Ljava/lang/String;"));
            c.add(new VarInsnNode(ASTORE, 6));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISUB));
            c.add(new VarInsnNode(ISTORE, 5)); // reuse slot 5 as mask
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new IntInsnNode(BIPUSH, 16));
            c.add(new InsnNode(IUSHR));
            c.add(new InsnNode(IXOR));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new InsnNode(IAND));
            c.add(new VarInsnNode(ISTORE, 7));

            c.add(probeLoop);
            c.add(fullFrame(
                new Object[]{STRING_POOL, "[C", INTEGER, INTEGER, INTEGER, INTEGER, "[Ljava/lang/String;", INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new VarInsnNode(ILOAD, 7));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ASTORE, 8));
            c.add(new VarInsnNode(ALOAD, 8));
            c.add(new JumpInsnNode(IFNULL, miss));
            c.add(new VarInsnNode(ALOAD, 8));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "length", "()I", false));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new JumpInsnNode(IF_ICMPNE, probeNext));
            c.add(new VarInsnNode(ALOAD, 8));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "hashCode", "()I", false));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new JumpInsnNode(IF_ICMPNE, probeNext));
            c.add(new VarInsnNode(ALOAD, 8));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new MethodInsnNode(INVOKESTATIC, STRING_POOL, "oalgo$equalsChars", "(Ljava/lang/String;[CII)Z", false));
            c.add(new JumpInsnNode(IFEQ, probeNext));
            c.add(new VarInsnNode(ALOAD, 8));
            c.add(new InsnNode(ARETURN));

            c.add(probeNext);
            c.add(fullFrame(
                new Object[]{STRING_POOL, "[C", INTEGER, INTEGER, INTEGER, INTEGER, "[Ljava/lang/String;", INTEGER, STR},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 7));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new InsnNode(IAND));
            c.add(new VarInsnNode(ISTORE, 7));
            c.add(new JumpInsnNode(GOTO, probeLoop));

            c.add(miss);
            c.add(fullFrame(
                new Object[]{STRING_POOL, "[C", INTEGER, INTEGER, INTEGER, INTEGER, "[Ljava/lang/String;", INTEGER, STR},
                new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new TypeInsnNode(NEW, STR));
            c.add(new InsnNode(DUP));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new MethodInsnNode(INVOKESPECIAL, STR, "<init>", "([CII)V", false));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new MethodInsnNode(INVOKESPECIAL, STRING_POOL, "oalgo$insertSlow", "(Ljava/lang/String;I)Ljava/lang/String;", false));
            c.add(new InsnNode(ARETURN));
        }

        // 6. public String oalgo$getPooledStringAsciiBytes(byte[] bytes, int offset, int length)
        // Exact Latin-1 (ISO-8859-1) mapping matching (char)(b & 0xFF) for ALL bytes 0..255!
        MethodNode getBytes = getOrCreateMethod(cn, ACC_PUBLIC, "oalgo$getPooledStringAsciiBytes",
            "([BII)Ljava/lang/String;", null);
        {
            InsnList c = getBytes.instructions;
            LabelNode nonEmpty = new LabelNode();
            LabelNode hashLoop = new LabelNode();
            LabelNode hashDone = new LabelNode();
            LabelNode probeLoop = new LabelNode();
            LabelNode probeNext = new LabelNode();
            LabelNode miss = new LabelNode();

            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new JumpInsnNode(IFGT, nonEmpty));
            c.add(new LdcInsnNode(""));
            c.add(new InsnNode(ARETURN));

            c.add(nonEmpty);
            c.add(fullFrame(new Object[]{STRING_POOL, "[B", INTEGER, INTEGER}, new Object[]{}));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 4));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 5));

            c.add(hashLoop);
            c.add(fullFrame(new Object[]{STRING_POOL, "[B", INTEGER, INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new JumpInsnNode(IF_ICMPGE, hashDone));
            c.add(new IntInsnNode(BIPUSH, 31));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new InsnNode(IMUL));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new InsnNode(IADD));
            c.add(new InsnNode(BALOAD));
            c.add(new IntInsnNode(SIPUSH, 255));
            c.add(new InsnNode(IAND));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ISTORE, 4));
            c.add(new IincInsnNode(5, 1));
            c.add(new JumpInsnNode(GOTO, hashLoop));

            c.add(hashDone);
            c.add(fullFrame(new Object[]{STRING_POOL, "[B", INTEGER, INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, STRING_POOL, "oalgo$table", "[Ljava/lang/String;"));
            c.add(new VarInsnNode(ASTORE, 6));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISUB));
            c.add(new VarInsnNode(ISTORE, 5));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new IntInsnNode(BIPUSH, 16));
            c.add(new InsnNode(IUSHR));
            c.add(new InsnNode(IXOR));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new InsnNode(IAND));
            c.add(new VarInsnNode(ISTORE, 7));

            c.add(probeLoop);
            c.add(fullFrame(
                new Object[]{STRING_POOL, "[B", INTEGER, INTEGER, INTEGER, INTEGER, "[Ljava/lang/String;", INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new VarInsnNode(ILOAD, 7));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ASTORE, 8));
            c.add(new VarInsnNode(ALOAD, 8));
            c.add(new JumpInsnNode(IFNULL, miss));
            c.add(new VarInsnNode(ALOAD, 8));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "length", "()I", false));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new JumpInsnNode(IF_ICMPNE, probeNext));
            c.add(new VarInsnNode(ALOAD, 8));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "hashCode", "()I", false));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new JumpInsnNode(IF_ICMPNE, probeNext));
            c.add(new VarInsnNode(ALOAD, 8));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new MethodInsnNode(INVOKESTATIC, STRING_POOL, "oalgo$equalsAsciiBytes", "(Ljava/lang/String;[BII)Z", false));
            c.add(new JumpInsnNode(IFEQ, probeNext));
            c.add(new VarInsnNode(ALOAD, 8));
            c.add(new InsnNode(ARETURN));

            c.add(probeNext);
            c.add(fullFrame(
                new Object[]{STRING_POOL, "[B", INTEGER, INTEGER, INTEGER, INTEGER, "[Ljava/lang/String;", INTEGER, STR},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 7));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new InsnNode(IAND));
            c.add(new VarInsnNode(ISTORE, 7));
            c.add(new JumpInsnNode(GOTO, probeLoop));

            c.add(miss);
            c.add(fullFrame(
                new Object[]{STRING_POOL, "[B", INTEGER, INTEGER, INTEGER, INTEGER, "[Ljava/lang/String;", INTEGER, STR},
                new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new TypeInsnNode(NEW, STR));
            c.add(new InsnNode(DUP));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new FieldInsnNode(GETSTATIC, STD_CHARSETS, "ISO_8859_1", "L" + CHARSET + ";"));
            c.add(new MethodInsnNode(INVOKESPECIAL, STR, "<init>", "([BIIL" + CHARSET + ";)V", false));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new MethodInsnNode(INVOKESPECIAL, STRING_POOL, "oalgo$insertSlow", "(Ljava/lang/String;I)Ljava/lang/String;", false));
            c.add(new InsnNode(ARETURN));
        }

        // 7. Rewrite getPooledString(CharArrayList, int, int)
        MethodNode getListSlice = requireMethod(cn, "getPooledString", "(L" + CHAR_LIST + ";II)Ljava/lang/String;");
        resetMethodBody(getListSlice);
        {
            InsnList c = getListSlice.instructions;
            LabelNode nonEmpty = new LabelNode();
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new JumpInsnNode(IFGT, nonEmpty));
            c.add(new LdcInsnNode(""));
            c.add(new InsnNode(ARETURN));
            c.add(nonEmpty);
            c.add(fullFrame(new Object[]{STRING_POOL, CHAR_LIST, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, CHAR_LIST, "elements", "()[C", false));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STRING_POOL, "oalgo$getPooledString", "([CII)Ljava/lang/String;", false));
            c.add(new InsnNode(ARETURN));
        }

        // 8. Rewrite getPooledString(CharArrayList)
        MethodNode getList = requireMethod(cn, "getPooledString", "(L" + CHAR_LIST + ";)Ljava/lang/String;");
        resetMethodBody(getList);
        {
            InsnList c = getList.instructions;
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, CHAR_LIST, "elements", "()[C", false));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, CHAR_LIST, "size", "()I", false));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STRING_POOL, "oalgo$getPooledString", "([CII)Ljava/lang/String;", false));
            c.add(new InsnNode(ARETURN));
        }

        // 9. Rewrite clear() -> synchronized
        MethodNode clear = requireMethod(cn, "clear", "()V");
        clear.access = ACC_PUBLIC | ACC_SYNCHRONIZED;
        resetMethodBody(clear);
        {
            InsnList c = clear.instructions;
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new IntInsnNode(SIPUSH, 4096));
            c.add(new TypeInsnNode(ANEWARRAY, STR));
            c.add(new FieldInsnNode(PUTFIELD, STRING_POOL, "oalgo$table", "[Ljava/lang/String;"));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new InsnNode(ICONST_0));
            c.add(new FieldInsnNode(PUTFIELD, STRING_POOL, "oalgo$size", "I"));
            c.add(new InsnNode(RETURN));
        }

        // 10. Rewrite approximateSize()
        MethodNode approx = requireMethod(cn, "approximateSize", "()J");
        resetMethodBody(approx);
        {
            InsnList c = approx.instructions;
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, STRING_POOL, "oalgo$size", "I"));
            c.add(new InsnNode(I2L));
            c.add(new InsnNode(LRETURN));
        }

        return writeNode(cn);
    }

    // =========================================================================
    // A2. FullDataPointIdMap — bulk readFully + Latin-1 intern + O(N) hashCode
    // =========================================================================
    private static byte[] patchFullDataPointIdMap(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasMarker(cn)) {
            return null;
        }
        addMarker(cn);

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$TL_STR_BUF",
            "L" + THREAD_LOCAL + ";", null, null));

        // Init oalgo$TL_STR_BUF in <clinit>
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) {
                ret = n;
                break;
            }
        }
        if (ret == null) throw new IllegalStateException("No RETURN in FullDataPointIdMap.<clinit>");
        InsnList tlInit = new InsnList();
        tlInit.add(new TypeInsnNode(NEW, THREAD_LOCAL));
        tlInit.add(new InsnNode(DUP));
        tlInit.add(new MethodInsnNode(INVOKESPECIAL, THREAD_LOCAL, "<init>", "()V", false));
        tlInit.add(new FieldInsnNode(PUTSTATIC, ID_MAP, "oalgo$TL_STR_BUF", "L" + THREAD_LOCAL + ";"));
        clinit.instructions.insertBefore(ret, tlInit);

        // Helper: private static int oalgo$findSeparator(byte[] buf, int len)
        // Searches for "_DH-BSW_" = {95, 68, 72, 45, 66, 83, 87, 95}
        MethodNode findSep = getOrCreateMethod(cn, ACC_PRIVATE | ACC_STATIC, "oalgo$findSeparator", "([BI)I", null);
        {
            InsnList c = findSep.instructions;
            LabelNode loop = new LabelNode();
            LabelNode next = new LabelNode();
            LabelNode notFound = new LabelNode();
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new IntInsnNode(BIPUSH, 8));
            c.add(new InsnNode(ISUB));
            c.add(new VarInsnNode(ISTORE, 2)); // limit
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 3)); // j

            c.add(loop);
            c.add(fullFrame(new Object[]{"[B", INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new JumpInsnNode(IF_ICMPGT, notFound));

            int[] pat = {95, 68, 72, 45, 66, 83, 87, 95};
            for (int k = 0; k < pat.length; k++) {
                c.add(new VarInsnNode(ALOAD, 0));
                c.add(new VarInsnNode(ILOAD, 3));
                if (k > 0) {
                    c.add(new IntInsnNode(BIPUSH, k));
                    c.add(new InsnNode(IADD));
                }
                c.add(new InsnNode(BALOAD));
                c.add(new IntInsnNode(BIPUSH, pat[k]));
                c.add(new JumpInsnNode(IF_ICMPNE, next));
            }
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new InsnNode(IRETURN));

            c.add(next);
            c.add(fullFrame(new Object[]{"[B", INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new IincInsnNode(3, 1));
            c.add(new JumpInsnNode(GOTO, loop));

            c.add(notFound);
            c.add(fullFrame(new Object[]{"[B", INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new InsnNode(ICONST_M1));
            c.add(new InsnNode(IRETURN));
        }

        // 1. Rewrite deserialize(FullDataPointIdMap, DhDataInputStream, long, ILevelWrapper)
        MethodNode deser = requireMethod(cn, "deserialize",
            "(L" + ID_MAP + ";L" + DH_DIS + ";JL" + ILEVEL + ";)V");
        resetMethodBody(deser);
        {
            // locals:
            // 0: map (FullDataPointIdMap)
            // 1: inputStream (DhDataInputStream)
            // 2-3: pos (long)
            // 4: levelWrapper (ILevelWrapper)
            // 5: entityCount (int)
            // 6: buf (byte[])
            // 7: i (int)
            // 8: strLen (int)
            // 9: curBuf (byte[])
            // 10: sepIdx (int)
            // 11: biomeStr (String)
            // 12: biome (IBiomeWrapper)
            // 13: blockStr (String)
            // 14: blockState (IBlockStateWrapper)
            InsnList c = deser.instructions;
            LabelNode countOk = new LabelNode();
            LabelNode bufReady = new LabelNode();
            LabelNode loop = new LabelNode();
            LabelNode notInterrupted = new LabelNode();
            LabelNode curBufReady = new LabelNode();
            LabelNode sepOk = new LabelNode();
            LabelNode loopDone = new LabelNode();
            LabelNode sizeOk = new LabelNode();

            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, DH_DIS, "readInt", "()I", false));
            c.add(new VarInsnNode(ISTORE, 5));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new JumpInsnNode(IFGE, countOk));

            c.add(new TypeInsnNode(NEW, DATA_CORRUPT_EX));
            c.add(new InsnNode(DUP));
            c.add(new TypeInsnNode(NEW, SB));
            c.add(new InsnNode(DUP));
            c.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
            c.add(new LdcInsnNode("FullDataPointIdMap deserialize entry count should have a number greater than or equal to 0, returned value ["));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
            c.add(new LdcInsnNode("]."));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
            c.add(new MethodInsnNode(INVOKESPECIAL, DATA_CORRUPT_EX, "<init>", "(Ljava/lang/String;)V", false));
            c.add(new InsnNode(ATHROW));

            c.add(countOk);
            c.add(fullFrame(new Object[]{ID_MAP, DH_DIS, LONG, ILEVEL, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(LLOAD, 2));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ID_MAP, "clear", "(J)V", false));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, ID_MAP, "blockBiomePairList", "L" + ARRAY_LIST + ";"));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "ensureCapacity", "(I)V", false));

            // byte[] buf = (byte[]) oalgo$TL_STR_BUF.get();
            c.add(new FieldInsnNode(GETSTATIC, ID_MAP, "oalgo$TL_STR_BUF", "L" + THREAD_LOCAL + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "get", "()Ljava/lang/Object;", false));
            c.add(new TypeInsnNode(CHECKCAST, "[B"));
            c.add(new VarInsnNode(ASTORE, 6));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new JumpInsnNode(IFNONNULL, bufReady));
            c.add(new IntInsnNode(SIPUSH, 512));
            c.add(new IntInsnNode(NEWARRAY, T_BYTE));
            c.add(new VarInsnNode(ASTORE, 6));
            c.add(new FieldInsnNode(GETSTATIC, ID_MAP, "oalgo$TL_STR_BUF", "L" + THREAD_LOCAL + ";"));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "set", "(Ljava/lang/Object;)V", false));

            c.add(bufReady);
            c.add(fullFrame(new Object[]{ID_MAP, DH_DIS, LONG, ILEVEL, INTEGER, "[B"}, new Object[]{}));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 7));

            c.add(loop);
            c.add(fullFrame(new Object[]{ID_MAP, DH_DIS, LONG, ILEVEL, INTEGER, "[B", INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 7));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new JumpInsnNode(IF_ICMPGE, loopDone));

            // if (Thread.interrupted()) throw new InterruptedException(...)
            c.add(new MethodInsnNode(INVOKESTATIC, THREAD, "interrupted", "()Z", false));
            c.add(new JumpInsnNode(IFEQ, notInterrupted));
            c.add(new TypeInsnNode(NEW, INT_EX));
            c.add(new InsnNode(DUP));
            c.add(new LdcInsnNode("[FullDataPointIdMap] deserializing interrupted."));
            c.add(new MethodInsnNode(INVOKESPECIAL, INT_EX, "<init>", "(Ljava/lang/String;)V", false));
            c.add(new InsnNode(ATHROW));

            c.add(notInterrupted);
            c.add(fullFrame(new Object[]{ID_MAP, DH_DIS, LONG, ILEVEL, INTEGER, "[B", INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, DH_DIS, "readUnsignedShort", "()I", false));
            c.add(new VarInsnNode(ISTORE, 8));

            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new VarInsnNode(ASTORE, 9));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new JumpInsnNode(IF_ICMPLE, curBufReady));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISHL));
            c.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(II)I", false));
            c.add(new IntInsnNode(NEWARRAY, T_BYTE));
            c.add(new VarInsnNode(ASTORE, 9));
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new IntInsnNode(SIPUSH, 8192));
            c.add(new JumpInsnNode(IF_ICMPGT, curBufReady));
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new VarInsnNode(ASTORE, 6));
            c.add(new FieldInsnNode(GETSTATIC, ID_MAP, "oalgo$TL_STR_BUF", "L" + THREAD_LOCAL + ";"));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "set", "(Ljava/lang/Object;)V", false));

            c.add(curBufReady);
            c.add(fullFrame(new Object[]{ID_MAP, DH_DIS, LONG, ILEVEL, INTEGER, "[B", INTEGER, INTEGER, "[B"}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, DH_DIS, "readFully", "([BII)V", false));

            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new MethodInsnNode(INVOKESTATIC, ID_MAP, "oalgo$findSeparator", "([BI)I", false));
            c.add(new VarInsnNode(ISTORE, 10));
            c.add(new VarInsnNode(ILOAD, 10));
            c.add(new JumpInsnNode(IFGE, sepOk));

            c.add(new TypeInsnNode(NEW, DATA_CORRUPT_EX));
            c.add(new InsnNode(DUP));
            c.add(new TypeInsnNode(NEW, SB));
            c.add(new InsnNode(DUP));
            c.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
            c.add(new LdcInsnNode("Failed to deserialize BiomeBlockStateEntry ["));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            c.add(new TypeInsnNode(NEW, STR));
            c.add(new InsnNode(DUP));
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new FieldInsnNode(GETSTATIC, STD_CHARSETS, "ISO_8859_1", "L" + CHARSET + ";"));
            c.add(new MethodInsnNode(INVOKESPECIAL, STR, "<init>", "([BIIL" + CHARSET + ";)V", false));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            c.add(new LdcInsnNode("], unable to find separator."));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
            c.add(new MethodInsnNode(INVOKESPECIAL, DATA_CORRUPT_EX, "<init>", "(Ljava/lang/String;)V", false));
            c.add(new InsnNode(ATHROW));

            c.add(sepOk);
            c.add(fullFrame(new Object[]{ID_MAP, DH_DIS, LONG, ILEVEL, INTEGER, "[B", INTEGER, INTEGER, "[B", INTEGER}, new Object[]{}));
            // biomeStr = StringPool.INSTANCE.oalgo$getPooledStringAsciiBytes(curBuf, 0, sepIdx)
            c.add(new FieldInsnNode(GETSTATIC, STRING_POOL, "INSTANCE", "L" + STRING_POOL + ";"));
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ILOAD, 10));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STRING_POOL, "oalgo$getPooledStringAsciiBytes", "([BII)Ljava/lang/String;", false));
            c.add(new VarInsnNode(ASTORE, 11));
            c.add(new FieldInsnNode(GETSTATIC, ID_MAP, "WRAPPER_FACTORY", "L" + IWRAP_FACT + ";"));
            c.add(new VarInsnNode(ALOAD, 11));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new MethodInsnNode(INVOKEINTERFACE, IWRAP_FACT, "deserializeBiomeWrapperOrGetDefault",
                "(Ljava/lang/String;L" + ILEVEL + ";)L" + IBIOME + ";", true));
            c.add(new VarInsnNode(ASTORE, 12));

            // blockStr = StringPool.INSTANCE.oalgo$getPooledStringAsciiBytes(curBuf, sepIdx + 8, strLen - (sepIdx + 8))
            c.add(new FieldInsnNode(GETSTATIC, STRING_POOL, "INSTANCE", "L" + STRING_POOL + ";"));
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new VarInsnNode(ILOAD, 10));
            c.add(new IntInsnNode(BIPUSH, 8));
            c.add(new InsnNode(IADD));
            c.add(new InsnNode(DUP));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new InsnNode(SWAP));
            c.add(new InsnNode(ISUB));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STRING_POOL, "oalgo$getPooledStringAsciiBytes", "([BII)Ljava/lang/String;", false));
            c.add(new VarInsnNode(ASTORE, 13));
            c.add(new FieldInsnNode(GETSTATIC, ID_MAP, "WRAPPER_FACTORY", "L" + IWRAP_FACT + ";"));
            c.add(new VarInsnNode(ALOAD, 13));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new MethodInsnNode(INVOKEINTERFACE, IWRAP_FACT, "deserializeBlockStateWrapperOrGetDefault",
                "(Ljava/lang/String;L" + ILEVEL + ";)L" + IBLOCK + ";", true));
            c.add(new VarInsnNode(ASTORE, 14));

            // map.blockBiomePairList.add(BlockBiomeWrapperPair.get(blockState, biome))
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, ID_MAP, "blockBiomePairList", "L" + ARRAY_LIST + ";"));
            c.add(new VarInsnNode(ALOAD, 14));
            c.add(new VarInsnNode(ALOAD, 12));
            c.add(new MethodInsnNode(INVOKESTATIC, BB_PAIR, "get",
                "(L" + IBLOCK + ";L" + IBIOME + ";)L" + BB_PAIR + ";", false));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
            c.add(new InsnNode(POP));

            c.add(new IincInsnNode(7, 1));
            c.add(new JumpInsnNode(GOTO, loop));

            // Post-loop exact size check
            c.add(loopDone);
            c.add(fullFrame(new Object[]{ID_MAP, DH_DIS, LONG, ILEVEL, INTEGER, "[B", INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ID_MAP, "size", "()I", false));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new JumpInsnNode(IF_ICMPEQ, sizeOk));
            c.add(new TypeInsnNode(NEW, SB));
            c.add(new InsnNode(DUP));
            c.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
            c.add(new LdcInsnNode("ID maps failed to deserialize for pos: ["));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            c.add(new VarInsnNode(LLOAD, 2));
            c.add(new MethodInsnNode(INVOKESTATIC, DH_SEC_POS, "toString", "(J)Ljava/lang/String;", false));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            c.add(new LdcInsnNode("], incorrect entity count. Expected count ["));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
            c.add(new LdcInsnNode("], actual count ["));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ID_MAP, "size", "()I", false));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
            c.add(new LdcInsnNode("]"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
            c.add(new MethodInsnNode(INVOKESTATIC, LOD_UTIL, "assertNotReach", "(Ljava/lang/String;)V", false));

            c.add(sizeOk);
            c.add(fullFrame(new Object[]{ID_MAP, DH_DIS, LONG, ILEVEL, INTEGER, "[B", INTEGER}, new Object[]{}));
            c.add(new InsnNode(RETURN));
        }

        // 2. Remove dead HashMap allocation in serialize(DhDataOutputStream)
        MethodNode ser = requireMethod(cn, "serialize",
            "(Lcom/seibel/distanthorizons/core/util/objects/dataStreams/DhDataOutputStream;)V");
        for (AbstractInsnNode n = ser.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && HASH_MAP.equals(ti.desc)) {
                AbstractInsnNode n1 = ti.getNext();
                AbstractInsnNode n2 = (n1 != null) ? n1.getNext() : null;
                AbstractInsnNode n3 = (n2 != null) ? n2.getNext() : null;
                if (n1 != null && n1.getOpcode() == DUP
                        && n2 instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                        && HASH_MAP.equals(mi.owner) && "<init>".equals(mi.name)
                        && n3 instanceof VarInsnNode vi && vi.getOpcode() == ASTORE) {
                    // Replace with aconst_null + astore so FrameNodes stay 100% valid
                    ser.instructions.insertBefore(ti, new InsnNode(ACONST_NULL));
                    ser.instructions.remove(ti);
                    ser.instructions.remove(n1);
                    ser.instructions.remove(n2);
                    break;
                }
            }
        }

        // 3. Rewrite generateHashCode() — O(N) bit-exact match to O(N^2) original!
        MethodNode genHash = requireMethod(cn, "generateHashCode", "()V");
        resetMethodBody(genHash);
        {
            InsnList c = genHash.instructions;
            LabelNode loop = new LabelNode();
            LabelNode done = new LabelNode();
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, ID_MAP, "pos", "J"));
            c.add(new MethodInsnNode(INVOKESTATIC, DH_SEC_POS, "hashCode", "(J)I", false));
            c.add(new VarInsnNode(ISTORE, 1)); // result
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, ID_MAP, "blockBiomePairList", "L" + ARRAY_LIST + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
            c.add(new VarInsnNode(ISTORE, 2)); // n
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new JumpInsnNode(IFLE, done));

            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, ID_MAP, "blockBiomePairList", "L" + ARRAY_LIST + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "hashCode", "()I", false));
            c.add(new VarInsnNode(ISTORE, 3)); // listHash
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 4)); // i

            c.add(loop);
            c.add(fullFrame(new Object[]{ID_MAP, INTEGER, INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new JumpInsnNode(IF_ICMPGE, done));
            c.add(new IntInsnNode(BIPUSH, 31));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new InsnNode(IMUL));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ISTORE, 1));
            c.add(new IincInsnNode(4, 1));
            c.add(new JumpInsnNode(GOTO, loop));

            c.add(done);
            c.add(fullFrame(new Object[]{ID_MAP, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new FieldInsnNode(PUTFIELD, ID_MAP, "cachedHashCode", "I"));
            c.add(new InsnNode(RETURN));
        }

        return writeNode(cn);
    }

    // =========================================================================
    // A3. dh_sqlite/jdbc4/JDBC4Connection — Per-connection PreparedStatement cache
    // =========================================================================
    private static byte[] patchJdbc4Connection(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasMarker(cn)) {
            return null;
        }
        addMarker(cn);

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "oalgo$stmtCache", "L" + HASH_MAP + ";", null, null));

        // 1. Initialize oalgo$stmtCache = new HashMap(32) in <init>(String, String, Properties)
        MethodNode init = requireMethod(cn, "<init>", "(Ljava/lang/String;Ljava/lang/String;Ljava/util/Properties;)V");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = init.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) {
                ret = n;
                break;
            }
        }
        if (ret == null) throw new IllegalStateException("No RETURN in JDBC4Connection.<init>");
        InsnList cacheInit = new InsnList();
        cacheInit.add(new VarInsnNode(ALOAD, 0));
        cacheInit.add(new TypeInsnNode(NEW, HASH_MAP));
        cacheInit.add(new InsnNode(DUP));
        cacheInit.add(new IntInsnNode(BIPUSH, 32));
        cacheInit.add(new MethodInsnNode(INVOKESPECIAL, HASH_MAP, "<init>", "(I)V", false));
        cacheInit.add(new FieldInsnNode(PUTFIELD, JDBC4_CONN, "oalgo$stmtCache", "L" + HASH_MAP + ";"));
        init.instructions.insertBefore(ret, cacheInit);

        // 2. public static boolean oalgo$isPoolableSql(String sql)
        // True iff single-statement SELECT / INSERT / UPDATE / DELETE (length <= 4096) with no second statement after ';'
        MethodNode isPoolable = getOrCreateMethod(cn, ACC_PUBLIC | ACC_STATIC, "oalgo$isPoolableSql",
            "(Ljava/lang/String;)Z", null);
        {
            // locals: 0=sql, 1=len, 2=i, 3=semi, 4=j
            InsnList c = isPoolable.instructions;
            LabelNode retFalse = new LabelNode();
            LabelNode wsLoop = new LabelNode();
            LabelNode checkKw = new LabelNode();
            LabelNode kwMatched = new LabelNode();
            LabelNode semiLoop = new LabelNode();
            LabelNode retTrue = new LabelNode();

            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new JumpInsnNode(IFNULL, retFalse));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "length", "()I", false));
            c.add(new VarInsnNode(ISTORE, 1));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new IntInsnNode(BIPUSH, 7));
            c.add(new JumpInsnNode(IF_ICMPLT, retFalse));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new IntInsnNode(SIPUSH, 4096));
            c.add(new JumpInsnNode(IF_ICMPGT, retFalse));

            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 2));
            c.add(wsLoop);
            c.add(fullFrame(new Object[]{STR, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new JumpInsnNode(IF_ICMPGE, retFalse));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "charAt", "(I)C", false));
            c.add(new IntInsnNode(BIPUSH, 32));
            c.add(new JumpInsnNode(IF_ICMPGT, checkKw));
            c.add(new IincInsnNode(2, 1));
            c.add(new JumpInsnNode(GOTO, wsLoop));

            c.add(checkKw);
            c.add(fullFrame(new Object[]{STR, INTEGER, INTEGER}, new Object[]{}));
            // Must have at least 7 chars left (6-char keyword + space)
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new IntInsnNode(BIPUSH, 7));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new JumpInsnNode(IF_ICMPGT, retFalse));
            // char at i + 6 must be whitespace <= ' '
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new IntInsnNode(BIPUSH, 6));
            c.add(new InsnNode(IADD));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "charAt", "(I)C", false));
            c.add(new IntInsnNode(BIPUSH, 32));
            c.add(new JumpInsnNode(IF_ICMPGT, retFalse));

            String[] kws = {"SELECT", "INSERT", "UPDATE", "DELETE"};
            for (String kw : kws) {
                c.add(new VarInsnNode(ALOAD, 0));
                c.add(new InsnNode(ICONST_1)); // ignoreCase = true
                c.add(new VarInsnNode(ILOAD, 2));
                c.add(new LdcInsnNode(kw));
                c.add(new InsnNode(ICONST_0));
                c.add(new IntInsnNode(BIPUSH, 6));
                c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "regionMatches", "(ZILjava/lang/String;II)Z", false));
                c.add(new JumpInsnNode(IFNE, kwMatched));
            }
            c.add(new JumpInsnNode(GOTO, retFalse));

            // Check no second statement after ';'
            c.add(kwMatched);
            c.add(fullFrame(new Object[]{STR, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new IntInsnNode(BIPUSH, ';'));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "indexOf", "(II)I", false));
            c.add(new VarInsnNode(ISTORE, 3));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new JumpInsnNode(IFLT, retTrue));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ISTORE, 4));

            c.add(semiLoop);
            c.add(fullFrame(new Object[]{STR, INTEGER, INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new JumpInsnNode(IF_ICMPGE, retTrue));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "charAt", "(I)C", false));
            c.add(new IntInsnNode(BIPUSH, 32));
            c.add(new JumpInsnNode(IF_ICMPGT, retFalse));
            c.add(new IincInsnNode(4, 1));
            c.add(new JumpInsnNode(GOTO, semiLoop));

            c.add(retTrue);
            c.add(fullFrame(new Object[]{STR, INTEGER, INTEGER}, new Object[]{}));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IRETURN));

            c.add(retFalse);
            c.add(fullFrame(new Object[]{STR}, new Object[]{}));
            c.add(new InsnNode(ICONST_0));
            c.add(new InsnNode(IRETURN));
        }

        // 3. public JDBC4PreparedStatement oalgo$borrowStmt(String sql)
        MethodNode borrow = getOrCreateMethod(cn, ACC_PUBLIC, "oalgo$borrowStmt",
            "(Ljava/lang/String;)L" + JDBC4_PSTMT + ";", null);
        {
            InsnList c = borrow.instructions;
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchAll = new LabelNode();
            LabelNode isNull = new LabelNode();
            borrow.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAll, null));

            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_CONN, "oalgo$stmtCache", "L" + HASH_MAP + ";"));
            c.add(new InsnNode(DUP));
            c.add(new VarInsnNode(ASTORE, 2));
            c.add(new InsnNode(MONITORENTER));
            c.add(tryStart);
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, HASH_MAP, "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            c.add(new TypeInsnNode(CHECKCAST, JDBC4_PSTMT));
            c.add(new VarInsnNode(ASTORE, 3));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new JumpInsnNode(IFNULL, isNull));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new InsnNode(ICONST_0));
            c.add(new FieldInsnNode(PUTFIELD, JDBC4_PSTMT, "oalgo$inPool", "Z"));
            c.add(isNull);
            c.add(fullFrame(new Object[]{JDBC4_CONN, STR, HASH_MAP, JDBC4_PSTMT}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new InsnNode(MONITOREXIT));
            c.add(tryEnd);
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new InsnNode(ARETURN));

            c.add(catchAll);
            c.add(fullFrame(new Object[]{JDBC4_CONN, STR, HASH_MAP}, new Object[]{THROW}));
            c.add(new VarInsnNode(ASTORE, 4));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new InsnNode(MONITOREXIT));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(ATHROW));
        }

        // 4. public boolean oalgo$returnStmt(String sql, JDBC4PreparedStatement stmt)
        MethodNode retStmt = getOrCreateMethod(cn, ACC_PUBLIC, "oalgo$returnStmt",
            "(Ljava/lang/String;L" + JDBC4_PSTMT + ";)Z", new String[]{SQL_EX});
        {
            InsnList c = retStmt.instructions;
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchAll = new LabelNode();
            LabelNode reject = new LabelNode();
            retStmt.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAll, null));

            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_CONN, "oalgo$stmtCache", "L" + HASH_MAP + ";"));
            c.add(new InsnNode(DUP));
            c.add(new VarInsnNode(ASTORE, 3));
            c.add(new InsnNode(MONITORENTER));
            c.add(tryStart);
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, JDBC4_CONN, "isClosed", "()Z", false));
            c.add(new JumpInsnNode(IFNE, reject));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, HASH_MAP, "size", "()I", false));
            c.add(new IntInsnNode(BIPUSH, 32));
            c.add(new JumpInsnNode(IF_ICMPGE, reject));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, HASH_MAP, "containsKey", "(Ljava/lang/Object;)Z", false));
            c.add(new JumpInsnNode(IFNE, reject));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new InsnNode(ICONST_1));
            c.add(new FieldInsnNode(PUTFIELD, JDBC4_PSTMT, "oalgo$inPool", "Z"));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, HASH_MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            c.add(new InsnNode(POP));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new InsnNode(MONITOREXIT));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IRETURN));

            c.add(reject);
            c.add(fullFrame(new Object[]{JDBC4_CONN, STR, JDBC4_PSTMT, HASH_MAP}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new InsnNode(MONITOREXIT));
            c.add(tryEnd);
            c.add(new InsnNode(ICONST_0));
            c.add(new InsnNode(IRETURN));

            c.add(catchAll);
            c.add(fullFrame(new Object[]{JDBC4_CONN, STR, JDBC4_PSTMT, HASH_MAP}, new Object[]{THROW}));
            c.add(new VarInsnNode(ASTORE, 4));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new InsnNode(MONITOREXIT));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(ATHROW));
        }

        // 5. public void oalgo$closeCachedStmts()
        MethodNode closeAll = getOrCreateMethod(cn, ACC_PUBLIC, "oalgo$closeCachedStmts", "()V", null);
        {
            // locals: 0=this, 1=cache, 2=drained(ArrayList), 3=i, 4=stmt
            InsnList c = closeAll.instructions;
            LabelNode syncStart = new LabelNode();
            LabelNode syncEnd = new LabelNode();
            LabelNode syncCatch = new LabelNode();
            LabelNode emptyCache = new LabelNode();
            LabelNode loop = new LabelNode();
            LabelNode closeStart = new LabelNode();
            LabelNode closeEnd = new LabelNode();
            LabelNode closeCatch = new LabelNode();
            LabelNode loopNext = new LabelNode();
            LabelNode done = new LabelNode();

            closeAll.tryCatchBlocks.add(new TryCatchBlockNode(syncStart, syncEnd, syncCatch, null));
            closeAll.tryCatchBlocks.add(new TryCatchBlockNode(closeStart, closeEnd, closeCatch, THROW));

            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_CONN, "oalgo$stmtCache", "L" + HASH_MAP + ";"));
            c.add(new VarInsnNode(ASTORE, 1));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new JumpInsnNode(IFNULL, done));

            c.add(new InsnNode(ACONST_NULL));
            c.add(new VarInsnNode(ASTORE, 2));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new InsnNode(MONITORENTER));
            c.add(syncStart);
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, HASH_MAP, "isEmpty", "()Z", false));
            c.add(new JumpInsnNode(IFNE, emptyCache));
            c.add(new TypeInsnNode(NEW, ARRAY_LIST));
            c.add(new InsnNode(DUP));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, HASH_MAP, "values", "()L" + COLLECTION + ";", false));
            c.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(L" + COLLECTION + ";)V", false));
            c.add(new VarInsnNode(ASTORE, 2));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, HASH_MAP, "clear", "()V", false));
            c.add(emptyCache);
            c.add(fullFrame(new Object[]{JDBC4_CONN, HASH_MAP, ARRAY_LIST}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new InsnNode(MONITOREXIT));
            c.add(syncEnd);

            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new JumpInsnNode(IFNULL, done));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 3));

            c.add(loop);
            c.add(fullFrame(new Object[]{JDBC4_CONN, HASH_MAP, ARRAY_LIST, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
            c.add(new JumpInsnNode(IF_ICMPGE, done));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "get", "(I)Ljava/lang/Object;", false));
            c.add(new TypeInsnNode(CHECKCAST, JDBC4_PSTMT));
            c.add(new VarInsnNode(ASTORE, 4));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new JumpInsnNode(IFNULL, loopNext));

            c.add(closeStart);
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(ICONST_1));
            c.add(new FieldInsnNode(PUTFIELD, JDBC4_PSTMT, "oalgo$forceClose", "Z"));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(ICONST_0));
            c.add(new FieldInsnNode(PUTFIELD, JDBC4_PSTMT, "oalgo$inPool", "Z"));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, JDBC4_PSTMT, "close", "()V", false));
            c.add(closeEnd);
            c.add(new JumpInsnNode(GOTO, loopNext));

            c.add(closeCatch);
            c.add(fullFrame(new Object[]{JDBC4_CONN, HASH_MAP, ARRAY_LIST, INTEGER, JDBC4_PSTMT}, new Object[]{THROW}));
            c.add(new InsnNode(POP));

            c.add(loopNext);
            c.add(fullFrame(new Object[]{JDBC4_CONN, HASH_MAP, ARRAY_LIST, INTEGER}, new Object[]{}));
            c.add(new IincInsnNode(3, 1));
            c.add(new JumpInsnNode(GOTO, loop));

            c.add(syncCatch);
            c.add(fullFrame(new Object[]{JDBC4_CONN, HASH_MAP, ARRAY_LIST}, new Object[]{THROW}));
            c.add(new VarInsnNode(ASTORE, 5));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new InsnNode(MONITOREXIT));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new InsnNode(ATHROW));

            c.add(done);
            c.add(fullFrame(new Object[]{JDBC4_CONN, HASH_MAP}, new Object[]{}));
            c.add(new InsnNode(RETURN));
        }

        // 6. Rewrite prepareStatement(String sql, int rst, int rsc, int rsh)
        MethodNode prep = requireMethod(cn, "prepareStatement", "(Ljava/lang/String;III)L" + SQL_PSTMT + ";");
        resetMethodBody(prep);
        {
            InsnList c = prep.instructions;
            LabelNode createNew = new LabelNode();
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, JDBC4_CONN, "checkOpen", "()V", false));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, JDBC4_CONN, "checkCursor", "(III)V", false));

            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKESTATIC, JDBC4_CONN, "oalgo$isPoolableSql", "(Ljava/lang/String;)Z", false));
            c.add(new JumpInsnNode(IFEQ, createNew));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, JDBC4_CONN, "oalgo$borrowStmt",
                "(Ljava/lang/String;)L" + JDBC4_PSTMT + ";", false));
            c.add(new VarInsnNode(ASTORE, 5));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new JumpInsnNode(IFNULL, createNew));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "pointer", "L" + SAFE_PTR + ";"));
            c.add(new JumpInsnNode(IFNULL, createNew));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "pointer", "L" + SAFE_PTR + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SAFE_PTR, "isClosed", "()Z", false));
            c.add(new JumpInsnNode(IFNE, createNew));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new InsnNode(ARETURN));

            c.add(createNew);
            c.add(fullFrame(new Object[]{JDBC4_CONN, STR, INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new TypeInsnNode(NEW, JDBC4_PSTMT));
            c.add(new InsnNode(DUP));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKESPECIAL, JDBC4_PSTMT, "<init>", "(L" + SQLITE_CONN + ";Ljava/lang/String;)V", false));
            c.add(new InsnNode(ARETURN));
        }

        // 7. Override close()V -> oalgo$closeCachedStmts(); super.close();
        MethodNode close = getOrCreateMethod(cn, ACC_PUBLIC, "close", "()V", new String[]{SQL_EX});
        {
            InsnList c = close.instructions;
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, JDBC4_CONN, "oalgo$closeCachedStmts", "()V", false));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKESPECIAL, JDBC3_CONN, "close", "()V", false));
            c.add(new InsnNode(RETURN));
        }

        return writeNode(cn);
    }

    // =========================================================================
    // A4. dh_sqlite/jdbc4/JDBC4PreparedStatement — Poolable close() + cached colsMeta
    // =========================================================================
    private static byte[] patchJdbc4PreparedStatement(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasMarker(cn)) {
            return null;
        }
        addMarker(cn);

        cn.fields.add(new FieldNode(ACC_PUBLIC, "oalgo$poolable", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC, "oalgo$forceClose", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC, "oalgo$inPool", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC, "oalgo$cachedColsMeta", "[Ljava/lang/String;", null, null));

        // 1. Update <init>(SQLiteConnection, String)
        MethodNode init = requireMethod(cn, "<init>", "(L" + SQLITE_CONN + ";Ljava/lang/String;)V");
        resetMethodBody(init);
        {
            InsnList c = init.instructions;
            LabelNode notJdbc4 = new LabelNode();
            LabelNode setFlag = new LabelNode();
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new MethodInsnNode(INVOKESPECIAL, JDBC3_PSTMT, "<init>", "(L" + SQLITE_CONN + ";Ljava/lang/String;)V", false));

            // this.oalgo$cachedColsMeta = this.rs.colsMeta;
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "rs", "L" + CORE_RS + ";"));
            c.add(new FieldInsnNode(GETFIELD, CORE_RS, "colsMeta", "[Ljava/lang/String;"));
            c.add(new FieldInsnNode(PUTFIELD, JDBC4_PSTMT, "oalgo$cachedColsMeta", "[Ljava/lang/String;"));

            // this.oalgo$poolable = (conn instanceof JDBC4Connection) && JDBC4Connection.oalgo$isPoolableSql(sql);
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new TypeInsnNode(INSTANCEOF, JDBC4_CONN));
            c.add(new JumpInsnNode(IFEQ, notJdbc4));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new MethodInsnNode(INVOKESTATIC, JDBC4_CONN, "oalgo$isPoolableSql", "(Ljava/lang/String;)Z", false));
            c.add(new JumpInsnNode(IFEQ, notJdbc4));
            c.add(new InsnNode(ICONST_1));
            c.add(new JumpInsnNode(GOTO, setFlag));
            c.add(notJdbc4);
            c.add(fullFrame(new Object[]{JDBC4_PSTMT, SQLITE_CONN, STR}, new Object[]{JDBC4_PSTMT}));
            c.add(new InsnNode(ICONST_0));
            c.add(setFlag);
            c.add(fullFrame(new Object[]{JDBC4_PSTMT, SQLITE_CONN, STR}, new Object[]{JDBC4_PSTMT, INTEGER}));
            c.add(new FieldInsnNode(PUTFIELD, JDBC4_PSTMT, "oalgo$poolable", "Z"));
            c.add(new InsnNode(RETURN));
        }

        // 2. Override getResultSet() -> restore rs.colsMeta before super.getResultSet()
        MethodNode getRs = getOrCreateMethod(cn, ACC_PUBLIC, "getResultSet", "()L" + SQL_RS + ";", new String[]{SQL_EX});
        {
            InsnList c = getRs.instructions;
            LabelNode callSuper = new LabelNode();
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "rs", "L" + CORE_RS + ";"));
            c.add(new FieldInsnNode(GETFIELD, CORE_RS, "colsMeta", "[Ljava/lang/String;"));
            c.add(new JumpInsnNode(IFNONNULL, callSuper));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "oalgo$cachedColsMeta", "[Ljava/lang/String;"));
            c.add(new JumpInsnNode(IFNULL, callSuper));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "rs", "L" + CORE_RS + ";"));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "oalgo$cachedColsMeta", "[Ljava/lang/String;"));
            c.add(new FieldInsnNode(PUTFIELD, CORE_RS, "colsMeta", "[Ljava/lang/String;"));

            c.add(callSuper);
            c.add(fullFrame(new Object[]{JDBC4_PSTMT}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKESPECIAL, JDBC3_PSTMT, "getResultSet", "()L" + SQL_RS + ";", false));
            c.add(new InsnNode(ARETURN));
        }

        // 3. Override close()V -> reset & return to JDBC4Connection pool when eligible
        MethodNode close = getOrCreateMethod(cn, ACC_PUBLIC, "close", "()V", new String[]{SQL_EX});
        {
            InsnList c = close.instructions;
            LabelNode checkPool = new LabelNode();
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchAll = new LabelNode();
            LabelNode skipBatchNull = new LabelNode();
            LabelNode physClose = new LabelNode();
            close.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAll, THROW));

            // Idempotent no-op if already in pool and not force-closing
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "oalgo$forceClose", "Z"));
            c.add(new JumpInsnNode(IFNE, physClose));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "oalgo$inPool", "Z"));
            c.add(new JumpInsnNode(IFEQ, checkPool));
            c.add(new InsnNode(RETURN));

            c.add(checkPool);
            c.add(fullFrame(new Object[]{JDBC4_PSTMT}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "oalgo$poolable", "Z"));
            c.add(new JumpInsnNode(IFEQ, physClose));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "conn", "L" + SQLITE_CONN + ";"));
            c.add(new TypeInsnNode(INSTANCEOF, JDBC4_CONN));
            c.add(new JumpInsnNode(IFEQ, physClose));

            c.add(tryStart);
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "conn", "L" + SQLITE_CONN + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SQLITE_CONN, "isClosed", "()Z", false));
            c.add(new JumpInsnNode(IFNE, physClose));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "pointer", "L" + SAFE_PTR + ";"));
            c.add(new JumpInsnNode(IFNULL, physClose));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "pointer", "L" + SAFE_PTR + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SAFE_PTR, "isClosed", "()Z", false));
            c.add(new JumpInsnNode(IFNE, physClose));

            // Clean statement state thoroughly before pooling
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, JDBC4_PSTMT, "clearGeneratedKeys", "()V", false));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "rs", "L" + CORE_RS + ";"));
            c.add(new InsnNode(ICONST_0));
            c.add(new FieldInsnNode(PUTFIELD, CORE_RS, "closeStmt", "Z"));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "rs", "L" + CORE_RS + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, CORE_RS, "close", "()V", false));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "rs", "L" + CORE_RS + ";"));
            c.add(new InsnNode(LCONST_0));
            c.add(new FieldInsnNode(PUTFIELD, CORE_RS, "maxRows", "J"));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new InsnNode(ICONST_0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, JDBC4_PSTMT, "setQueryTimeout", "(I)V", false));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, JDBC4_PSTMT, "clearBatch", "()V", false));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, JDBC4_PSTMT, "clearParameters", "()V", false));

            // Release oversized multi-row batch array
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "batch", "[Ljava/lang/Object;"));
            c.add(new JumpInsnNode(IFNULL, skipBatchNull));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "batch", "[Ljava/lang/Object;"));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "paramCount", "I"));
            c.add(new JumpInsnNode(IF_ICMPLE, skipBatchNull));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new InsnNode(ACONST_NULL));
            c.add(new FieldInsnNode(PUTFIELD, JDBC4_PSTMT, "batch", "[Ljava/lang/Object;"));

            c.add(skipBatchNull);
            c.add(fullFrame(new Object[]{JDBC4_PSTMT}, new Object[]{}));
            // this.pointer.safeRunInt(DB::reset)
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "pointer", "L" + SAFE_PTR + ";"));
            c.add(new InvokeDynamicInsnNode(
                "run",
                "()L" + SAFE_INT_FN + ";",
                LMF_HANDLE,
                Type.getMethodType("(L" + SQLITE_DB + ";J)I"),
                new Handle(H_INVOKEVIRTUAL, SQLITE_DB, "reset", "(J)I", false),
                Type.getMethodType("(L" + SQLITE_DB + ";J)I")
            ));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, SAFE_PTR, "safeRunInt", "(L" + SAFE_INT_FN + ";)I", false));
            c.add(new InsnNode(POP));

            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new InsnNode(ICONST_0));
            c.add(new FieldInsnNode(PUTFIELD, JDBC4_PSTMT, "resultsWaiting", "Z"));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new InsnNode(ICONST_0));
            c.add(new FieldInsnNode(PUTFIELD, JDBC4_PSTMT, "exhaustedResults", "Z"));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new InsnNode(LCONST_0));
            c.add(new FieldInsnNode(PUTFIELD, JDBC4_PSTMT, "updateCount", "J"));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new InsnNode(ICONST_0));
            c.add(new FieldInsnNode(PUTFIELD, JDBC4_PSTMT, "closeOnCompletion", "Z"));

            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "conn", "L" + SQLITE_CONN + ";"));
            c.add(new TypeInsnNode(CHECKCAST, JDBC4_CONN));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, JDBC4_PSTMT, "sql", "Ljava/lang/String;"));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, JDBC4_CONN, "oalgo$returnStmt",
                "(Ljava/lang/String;L" + JDBC4_PSTMT + ";)Z", false));
            c.add(new JumpInsnNode(IFEQ, physClose));
            c.add(new InsnNode(RETURN));
            c.add(tryEnd);

            c.add(catchAll);
            c.add(fullFrame(new Object[]{JDBC4_PSTMT}, new Object[]{THROW}));
            c.add(new InsnNode(POP));

            c.add(physClose);
            c.add(fullFrame(new Object[]{JDBC4_PSTMT}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new InsnNode(ICONST_0));
            c.add(new FieldInsnNode(PUTFIELD, JDBC4_PSTMT, "oalgo$inPool", "Z"));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKESPECIAL, JDBC3_PSTMT, "close", "()V", false));
            c.add(new InsnNode(RETURN));
        }

        return writeNode(cn);
    }

    // =========================================================================
    // A5. FullDataSourceV2Repo — index col getters + direct executeUpdate in setApplyToFlag
    // =========================================================================
    private static byte[] patchFullDataSourceV2Repo(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasMarker(cn)) {
            return null;
        }
        addMarker(cn);

        // 1. Positional ResultSet column getters in explicit-column queries ONLY (never SELECT *)
        int replaced = 0;
        replaced += replaceNamedRsGetters(requireMethod(cn, "getPositionsToUpdate", "(IIILjava/lang/String;)L" + LONG_LIST + ";"),
            Map.of("DetailLevel", 1, "PosX", 2, "PosZ", 3));
        replaced += replaceNamedRsGetters(requireMethod(cn, "getChildPositionsToRegen", "(IIII)L" + LONG_LIST + ";"),
            Map.of("DetailLevel", 1, "PosX", 2, "PosZ", 3));
        replaced += replaceNamedRsGetters(requireMethod(cn, "getAllPositions", "()L" + LONG_LIST + ";"),
            Map.of("DetailLevel", 1, "PosX", 2, "PosZ", 3));
        replaced += replaceNamedRsGetters(requireMethod(cn, "getTimestampForPos", "(J)Ljava/lang/Long;"),
            Map.of("LastModifiedUnixDateTime", 1));
        replaced += replaceNamedRsGetters(requireMethod(cn, "getTimestampsForRange", "(BIIII)Ljava/util/Map;"),
            Map.of("PosX", 1, "PosZ", 2, "LastModifiedUnixDateTime", 3));
        if (replaced < 13) {
            throw new IllegalStateException("Expected >=13 named ResultSet getters replaced in FullDataSourceV2Repo, got " + replaced);
        }

        // 2. Rewrite setApplyToFlag(long, boolean, String) to call stmt.executeUpdate() directly
        MethodNode setFlag = requireMethod(cn, "setApplyToFlag", "(JZLjava/lang/String;)V");
        resetMethodBody(setFlag);
        {
            // locals: 0=this, 1-2=pos, 3=flag, 4=sql, 5=stmt, 6=ex/t
            InsnList c = setFlag.instructions;
            LabelNode outerStart = new LabelNode();
            LabelNode outerEnd = new LabelNode();
            LabelNode outerCatchSql = new LabelNode();
            LabelNode tryStmtStart = new LabelNode();
            LabelNode tryStmtEnd = new LabelNode();
            LabelNode catchStmtClose = new LabelNode();
            LabelNode execStart = new LabelNode();
            LabelNode execEnd = new LabelNode();
            LabelNode execCatchSql = new LabelNode();
            LabelNode notClosed = new LabelNode();
            LabelNode normalClose = new LabelNode();
            LabelNode retLabel = new LabelNode();

            setFlag.tryCatchBlocks.add(new TryCatchBlockNode(execStart, execEnd, execCatchSql, SQL_EX));
            setFlag.tryCatchBlocks.add(new TryCatchBlockNode(tryStmtStart, tryStmtEnd, catchStmtClose, null));
            setFlag.tryCatchBlocks.add(new TryCatchBlockNode(outerStart, outerEnd, outerCatchSql, SQL_EX));

            c.add(outerStart);
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, V2_REPO, "createPreparedStatement",
                "(Ljava/lang/String;)L" + SQL_PSTMT + ";", false));
            c.add(new VarInsnNode(ASTORE, 5));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new JumpInsnNode(IFNULL, retLabel));

            c.add(tryStmtStart);
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new InsnNode(ICONST_1));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new MethodInsnNode(INVOKEINTERFACE, SQL_PSTMT, "setBoolean", "(IZ)V", true));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new InsnNode(ICONST_2));
            c.add(new VarInsnNode(LLOAD, 1));
            c.add(new MethodInsnNode(INVOKESTATIC, DH_SEC_POS, "getDetailLevel", "(J)B", false));
            c.add(new IntInsnNode(BIPUSH, 6));
            c.add(new InsnNode(ISUB));
            c.add(new MethodInsnNode(INVOKEINTERFACE, SQL_PSTMT, "setInt", "(II)V", true));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new InsnNode(ICONST_3));
            c.add(new VarInsnNode(LLOAD, 1));
            c.add(new MethodInsnNode(INVOKESTATIC, DH_SEC_POS, "getX", "(J)I", false));
            c.add(new MethodInsnNode(INVOKEINTERFACE, SQL_PSTMT, "setInt", "(II)V", true));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new InsnNode(ICONST_4));
            c.add(new VarInsnNode(LLOAD, 1));
            c.add(new MethodInsnNode(INVOKESTATIC, DH_SEC_POS, "getZ", "(J)I", false));
            c.add(new MethodInsnNode(INVOKEINTERFACE, SQL_PSTMT, "setInt", "(II)V", true));

            c.add(execStart);
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new MethodInsnNode(INVOKEINTERFACE, SQL_PSTMT, "executeUpdate", "()I", true));
            c.add(new InsnNode(POP));
            c.add(execEnd);
            c.add(new JumpInsnNode(GOTO, normalClose));

            c.add(execCatchSql);
            c.add(fullFrame(new Object[]{V2_REPO, LONG, INTEGER, STR, SQL_PSTMT}, new Object[]{SQL_EX}));
            c.add(new VarInsnNode(ASTORE, 6));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new MethodInsnNode(INVOKESTATIC, DB_CLOSED_EX, "isClosedException", "(Ljava/lang/Throwable;)Z", false));
            c.add(new JumpInsnNode(IFNE, normalClose));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new MethodInsnNode(INVOKESTATIC, DB_CORRUPT_EX, "isCorruptedException", "(L" + SQL_EX + ";)Z", false));
            c.add(new JumpInsnNode(IFEQ, notClosed));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, V2_REPO, "query", "(L" + SQL_PSTMT + ";)L" + SQL_RS + ";", false));
            c.add(new VarInsnNode(ASTORE, 7));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new JumpInsnNode(IFNULL, normalClose));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new MethodInsnNode(INVOKEINTERFACE, SQL_RS, "close", "()V", true));
            c.add(new JumpInsnNode(GOTO, normalClose));

            c.add(notClosed);
            c.add(fullFrame(new Object[]{V2_REPO, LONG, INTEGER, STR, SQL_PSTMT, SQL_EX}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new InsnNode(ATHROW));

            c.add(normalClose);
            c.add(tryStmtEnd);
            c.add(fullFrame(new Object[]{V2_REPO, LONG, INTEGER, STR, SQL_PSTMT}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new MethodInsnNode(INVOKEINTERFACE, SQL_PSTMT, "close", "()V", true));
            c.add(new JumpInsnNode(GOTO, retLabel));

            c.add(catchStmtClose);
            c.add(fullFrame(new Object[]{V2_REPO, LONG, INTEGER, STR, SQL_PSTMT}, new Object[]{THROW}));
            c.add(new VarInsnNode(ASTORE, 6));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new MethodInsnNode(INVOKEINTERFACE, SQL_PSTMT, "close", "()V", true));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new InsnNode(ATHROW));

            c.add(outerEnd);
            c.add(outerCatchSql);
            c.add(fullFrame(new Object[]{V2_REPO, LONG, INTEGER, STR}, new Object[]{SQL_EX}));
            c.add(new VarInsnNode(ASTORE, 5));
            c.add(new TypeInsnNode(NEW, RUNTIME_EX));
            c.add(new InsnNode(DUP));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new MethodInsnNode(INVOKESPECIAL, RUNTIME_EX, "<init>", "(Ljava/lang/Throwable;)V", false));
            c.add(new InsnNode(ATHROW));

            c.add(retLabel);
            c.add(fullFrame(new Object[]{V2_REPO, LONG, INTEGER, STR}, new Object[]{}));
            c.add(new InsnNode(RETURN));
        }

        return writeNode(cn);
    }

    private static int replaceNamedRsGetters(MethodNode mn, Map<String, Integer> colMap) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nextIter = n.getNext();
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String colName && colMap.containsKey(colName)) {
                AbstractInsnNode next = nextReal(ldc.getNext());
                if (next instanceof MethodInsnNode mi && SQL_RS.equals(mi.owner)) {
                    String newDesc = null;
                    if ("getByte".equals(mi.name) && "(Ljava/lang/String;)B".equals(mi.desc)) newDesc = "(I)B";
                    else if ("getInt".equals(mi.name) && "(Ljava/lang/String;)I".equals(mi.desc)) newDesc = "(I)I";
                    else if ("getLong".equals(mi.name) && "(Ljava/lang/String;)J".equals(mi.desc)) newDesc = "(I)J";
                    if (newDesc != null) {
                        int idx = colMap.get(colName);
                        AbstractInsnNode idxInsn = (idx >= 1 && idx <= 5)
                            ? new InsnNode(ICONST_0 + idx) : new IntInsnNode(BIPUSH, idx);
                        mn.instructions.set(ldc, idxInsn);
                        mi.desc = newDesc;
                        count++;
                    }
                }
            }
            n = nextIter;
        }
        return count;
    }

    // =========================================================================
    // A6. ChunkWrapper — fast palette light scan + copy() cache carry-over
    // =========================================================================
    private static byte[] patchChunkWrapper(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasMarker(cn)) {
            return null;
        }
        addMarker(cn);

        // Make blockLightPosList volatile for JMM-safe publication to copy()/copyWithLevel()
        FieldNode lightField = findField(cn, "blockLightPosList");
        if (lightField == null) throw new IllegalStateException("ChunkWrapper.blockLightPosList not found");
        lightField.access |= ACC_VOLATILE;

        // Add private static final Predicate oalgo$LIGHT_PRED + lambda target method
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$LIGHT_PRED",
            "L" + PREDICATE + ";", null, null));

        MethodNode predFn = getOrCreateMethod(cn, ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$hasStaticLight", "(L" + MC_BLOCK_STATE + ";)Z", null);
        {
            InsnList c = predFn.instructions;
            LabelNode retFalse = new LabelNode();
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new JumpInsnNode(IFNULL, retFalse));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, MC_BLOCK_STATE, "getLightEmission", "()I", false));
            c.add(new JumpInsnNode(IFLE, retFalse));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IRETURN));
            c.add(retFalse);
            c.add(fullFrame(new Object[]{MC_BLOCK_STATE}, new Object[]{}));
            c.add(new InsnNode(ICONST_0));
            c.add(new InsnNode(IRETURN));
        }

        // Init oalgo$LIGHT_PRED in <clinit>
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        AbstractInsnNode clRet = null;
        for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) {
                clRet = n;
                break;
            }
        }
        if (clRet == null) throw new IllegalStateException("No RETURN in ChunkWrapper.<clinit>");
        InsnList predInit = new InsnList();
        predInit.add(new InvokeDynamicInsnNode(
            "test",
            "()L" + PREDICATE + ";",
            LMF_HANDLE,
            Type.getMethodType("(Ljava/lang/Object;)Z"),
            new Handle(H_INVOKESTATIC, CHUNK_WRAP, "oalgo$hasStaticLight", "(L" + MC_BLOCK_STATE + ";)Z", false),
            Type.getMethodType("(L" + MC_BLOCK_STATE + ";)Z")
        ));
        predInit.add(new FieldInsnNode(PUTSTATIC, CHUNK_WRAP, "oalgo$LIGHT_PRED", "L" + PREDICATE + ";"));
        clinit.instructions.insertBefore(clRet, predInit);

        // 1. Rewrite getWorldBlockLightPosList() — local ArrayList + maybeHas(oalgo$LIGHT_PRED)
        MethodNode getLights = requireMethod(cn, "getWorldBlockLightPosList", "()L" + ARRAY_LIST + ";");
        resetMethodBody(getLights);
        {
            // locals: 0=this, 1=list, 2=sections, 3=minBuildY, 4=minBlockX, 5=minBlockZ, 6=sIdx,
            //         7=sec, 8=baseY, 9=y, 10=wy, 11=z, 12=wz, 13=x
            InsnList c = getLights.instructions;
            LabelNode needScan = new LabelNode();
            LabelNode secLoop = new LabelNode();
            LabelNode secNext = new LabelNode();
            LabelNode yLoop = new LabelNode();
            LabelNode zLoop = new LabelNode();
            LabelNode xLoop = new LabelNode();
            LabelNode xNext = new LabelNode();
            LabelNode zEnd = new LabelNode();
            LabelNode yEnd = new LabelNode();
            LabelNode scanDone = new LabelNode();

            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "blockLightPosList", "L" + ARRAY_LIST + ";"));
            c.add(new VarInsnNode(ASTORE, 1));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new JumpInsnNode(IFNULL, needScan));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new InsnNode(ARETURN));

            c.add(needScan);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, ARRAY_LIST}, new Object[]{}));
            c.add(new TypeInsnNode(NEW, ARRAY_LIST));
            c.add(new InsnNode(DUP));
            c.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
            c.add(new VarInsnNode(ASTORE, 1));

            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "chunk", "L" + MC_CHUNK_ACCESS + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, MC_CHUNK_ACCESS, "getSections", "()[L" + MC_SECTION + ";", false));
            c.add(new VarInsnNode(ASTORE, 2));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "chunk", "L" + MC_CHUNK_ACCESS + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, MC_CHUNK_ACCESS, "getMinY", "()I", false));
            c.add(new VarInsnNode(ISTORE, 3));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "chunkPos", "L" + DH_CHUNK_POS + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, DH_CHUNK_POS, "getMinBlockX", "()I", false));
            c.add(new VarInsnNode(ISTORE, 4));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "chunkPos", "L" + DH_CHUNK_POS + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, DH_CHUNK_POS, "getMinBlockZ", "()I", false));
            c.add(new VarInsnNode(ISTORE, 5));

            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 6));

            c.add(secLoop);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, ARRAY_LIST, "[L" + MC_SECTION + ";", INTEGER, INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 6));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new JumpInsnNode(IF_ICMPGE, scanDone));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new VarInsnNode(ILOAD, 6));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ASTORE, 7));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new JumpInsnNode(IFNULL, secNext));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, MC_SECTION, "hasOnlyAir", "()Z", false));
            c.add(new JumpInsnNode(IFNE, secNext));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new FieldInsnNode(GETSTATIC, CHUNK_WRAP, "oalgo$LIGHT_PRED", "L" + PREDICATE + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, MC_SECTION, "maybeHas", "(L" + PREDICATE + ";)Z", false));
            c.add(new JumpInsnNode(IFEQ, secNext));

            // baseY = minBuildY + (sIdx << 4)
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new VarInsnNode(ILOAD, 6));
            c.add(new InsnNode(ICONST_4));
            c.add(new InsnNode(ISHL));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ISTORE, 8));

            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 9));
            c.add(yLoop);
            c.add(fullFrame(
                new Object[]{CHUNK_WRAP, ARRAY_LIST, "[L" + MC_SECTION + ";", INTEGER, INTEGER, INTEGER, INTEGER, MC_SECTION, INTEGER, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 9));
            c.add(new IntInsnNode(BIPUSH, 16));
            c.add(new JumpInsnNode(IF_ICMPGE, secNext));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new VarInsnNode(ILOAD, 9));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ISTORE, 10));

            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 11));
            c.add(zLoop);
            c.add(fullFrame(
                new Object[]{CHUNK_WRAP, ARRAY_LIST, "[L" + MC_SECTION + ";", INTEGER, INTEGER, INTEGER, INTEGER, MC_SECTION, INTEGER, INTEGER, INTEGER, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 11));
            c.add(new IntInsnNode(BIPUSH, 16));
            c.add(new JumpInsnNode(IF_ICMPGE, yEnd));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new VarInsnNode(ILOAD, 11));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ISTORE, 12));

            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 13));
            c.add(xLoop);
            c.add(fullFrame(
                new Object[]{CHUNK_WRAP, ARRAY_LIST, "[L" + MC_SECTION + ";", INTEGER, INTEGER, INTEGER, INTEGER, MC_SECTION, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 13));
            c.add(new IntInsnNode(BIPUSH, 16));
            c.add(new JumpInsnNode(IF_ICMPGE, zEnd));

            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new VarInsnNode(ILOAD, 13));
            c.add(new VarInsnNode(ILOAD, 9));
            c.add(new VarInsnNode(ILOAD, 11));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, MC_SECTION, "getBlockState", "(III)L" + MC_BLOCK_STATE + ";", false));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, MC_BLOCK_STATE, "getLightEmission", "()I", false));
            c.add(new JumpInsnNode(IFLE, xNext));

            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new TypeInsnNode(NEW, DH_BLOCK_POS));
            c.add(new InsnNode(DUP));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new VarInsnNode(ILOAD, 13));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ILOAD, 10));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new MethodInsnNode(INVOKESPECIAL, DH_BLOCK_POS, "<init>", "(III)V", false));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
            c.add(new InsnNode(POP));

            c.add(xNext);
            c.add(fullFrame(
                new Object[]{CHUNK_WRAP, ARRAY_LIST, "[L" + MC_SECTION + ";", INTEGER, INTEGER, INTEGER, INTEGER, MC_SECTION, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER},
                new Object[]{}));
            c.add(new IincInsnNode(13, 1));
            c.add(new JumpInsnNode(GOTO, xLoop));

            c.add(zEnd);
            c.add(fullFrame(
                new Object[]{CHUNK_WRAP, ARRAY_LIST, "[L" + MC_SECTION + ";", INTEGER, INTEGER, INTEGER, INTEGER, MC_SECTION, INTEGER, INTEGER, INTEGER, INTEGER},
                new Object[]{}));
            c.add(new IincInsnNode(11, 1));
            c.add(new JumpInsnNode(GOTO, zLoop));

            c.add(yEnd);
            c.add(fullFrame(
                new Object[]{CHUNK_WRAP, ARRAY_LIST, "[L" + MC_SECTION + ";", INTEGER, INTEGER, INTEGER, INTEGER, MC_SECTION, INTEGER, INTEGER},
                new Object[]{}));
            c.add(new IincInsnNode(9, 1));
            c.add(new JumpInsnNode(GOTO, yLoop));

            c.add(secNext);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, ARRAY_LIST, "[L" + MC_SECTION + ";", INTEGER, INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new IincInsnNode(6, 1));
            c.add(new JumpInsnNode(GOTO, secLoop));

            c.add(scanDone);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, ARRAY_LIST, "[L" + MC_SECTION + ";", INTEGER, INTEGER, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new FieldInsnNode(PUTFIELD, CHUNK_WRAP, "blockLightPosList", "L" + ARRAY_LIST + ";"));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new InsnNode(ARETURN));
        }

        // 2. Make getMinNonEmptyHeight() and getMaxNonEmptyHeight() publish field ONCE after scan
        MethodNode getMinH = requireMethod(cn, "getMinNonEmptyHeight", "()I");
        resetMethodBody(getMinH);
        {
            InsnList c = getMinH.instructions;
            LabelNode scan = new LabelNode();
            LabelNode loop = new LabelNode();
            LabelNode next = new LabelNode();
            LabelNode done = new LabelNode();
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "minNonEmptyHeight", "I"));
            c.add(new VarInsnNode(ISTORE, 1));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new LdcInsnNode(Integer.valueOf(Integer.MIN_VALUE)));
            c.add(new JumpInsnNode(IF_ICMPEQ, scan));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new InsnNode(IRETURN));

            c.add(scan);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_WRAP, "getInclusiveMinBuildHeight", "()I", false));
            c.add(new VarInsnNode(ISTORE, 1));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "chunk", "L" + MC_CHUNK_ACCESS + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, MC_CHUNK_ACCESS, "getSections", "()[L" + MC_SECTION + ";", false));
            c.add(new VarInsnNode(ASTORE, 2));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 3));

            c.add(loop);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, INTEGER, "[L" + MC_SECTION + ";", INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new JumpInsnNode(IF_ICMPGE, done));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ASTORE, 4));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new JumpInsnNode(IFNULL, next));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, MC_SECTION, "hasOnlyAir", "()Z", false));
            c.add(new JumpInsnNode(IFNE, next));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new MethodInsnNode(INVOKESPECIAL, CHUNK_WRAP, "getChunkSectionMinHeight", "(I)I", false));
            c.add(new VarInsnNode(ISTORE, 1));
            c.add(new JumpInsnNode(GOTO, done));

            c.add(next);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, INTEGER, "[L" + MC_SECTION + ";", INTEGER}, new Object[]{}));
            c.add(new IincInsnNode(3, 1));
            c.add(new JumpInsnNode(GOTO, loop));

            c.add(done);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, INTEGER, "[L" + MC_SECTION + ";", INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new FieldInsnNode(PUTFIELD, CHUNK_WRAP, "minNonEmptyHeight", "I"));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new InsnNode(IRETURN));
        }

        MethodNode getMaxH = requireMethod(cn, "getMaxNonEmptyHeight", "()I");
        resetMethodBody(getMaxH);
        {
            InsnList c = getMaxH.instructions;
            LabelNode scan = new LabelNode();
            LabelNode loop = new LabelNode();
            LabelNode next = new LabelNode();
            LabelNode done = new LabelNode();
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "maxNonEmptyHeight", "I"));
            c.add(new VarInsnNode(ISTORE, 1));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new LdcInsnNode(Integer.valueOf(Integer.MAX_VALUE)));
            c.add(new JumpInsnNode(IF_ICMPEQ, scan));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new InsnNode(IRETURN));

            c.add(scan);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_WRAP, "getExclusiveMaxBuildHeight", "()I", false));
            c.add(new VarInsnNode(ISTORE, 1));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "chunk", "L" + MC_CHUNK_ACCESS + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, MC_CHUNK_ACCESS, "getSections", "()[L" + MC_SECTION + ";", false));
            c.add(new VarInsnNode(ASTORE, 2));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISUB));
            c.add(new VarInsnNode(ISTORE, 3));

            c.add(loop);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, INTEGER, "[L" + MC_SECTION + ";", INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new JumpInsnNode(IFLT, done));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new MethodInsnNode(INVOKESPECIAL, CHUNK_WRAP, "getChunkSectionMinHeight", "(I)I", false));
            c.add(new IntInsnNode(BIPUSH, 16));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ISTORE, 1));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ASTORE, 4));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new JumpInsnNode(IFNULL, next));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, MC_SECTION, "hasOnlyAir", "()Z", false));
            c.add(new JumpInsnNode(IFNE, next));
            c.add(new JumpInsnNode(GOTO, done));

            c.add(next);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, INTEGER, "[L" + MC_SECTION + ";", INTEGER}, new Object[]{}));
            c.add(new IincInsnNode(3, -1));
            c.add(new JumpInsnNode(GOTO, loop));

            c.add(done);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, INTEGER, "[L" + MC_SECTION + ";", INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new FieldInsnNode(PUTFIELD, CHUNK_WRAP, "maxNonEmptyHeight", "I"));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new InsnNode(IRETURN));
        }

        // 3. Helper: private ChunkWrapper oalgo$copyReadOnlyCaches(ChunkWrapper target)
        MethodNode copyHelper = getOrCreateMethod(cn, ACC_PRIVATE, "oalgo$copyReadOnlyCaches",
            "(L" + CHUNK_WRAP + ";)L" + CHUNK_WRAP + ";", null);
        {
            InsnList c = copyHelper.instructions;
            LabelNode noLights = new LabelNode();
            LabelNode noMin = new LabelNode();
            LabelNode noMax = new LabelNode();
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "blockLightPosList", "L" + ARRAY_LIST + ";"));
            c.add(new VarInsnNode(ASTORE, 2));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new JumpInsnNode(IFNULL, noLights));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ALOAD, 2));
            c.add(new FieldInsnNode(PUTFIELD, CHUNK_WRAP, "blockLightPosList", "L" + ARRAY_LIST + ";"));

            c.add(noLights);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, CHUNK_WRAP, ARRAY_LIST}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "minNonEmptyHeight", "I"));
            c.add(new VarInsnNode(ISTORE, 3));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new LdcInsnNode(Integer.valueOf(Integer.MIN_VALUE)));
            c.add(new JumpInsnNode(IF_ICMPEQ, noMin));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new FieldInsnNode(PUTFIELD, CHUNK_WRAP, "minNonEmptyHeight", "I"));

            c.add(noMin);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, CHUNK_WRAP, ARRAY_LIST, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "maxNonEmptyHeight", "I"));
            c.add(new VarInsnNode(ISTORE, 4));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new LdcInsnNode(Integer.valueOf(Integer.MAX_VALUE)));
            c.add(new JumpInsnNode(IF_ICMPEQ, noMax));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new FieldInsnNode(PUTFIELD, CHUNK_WRAP, "maxNonEmptyHeight", "I"));

            c.add(noMax);
            c.add(fullFrame(new Object[]{CHUNK_WRAP, CHUNK_WRAP, ARRAY_LIST, INTEGER, INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new InsnNode(ARETURN));
        }

        // 4. Update copy() and copyWithLevel(ILevelWrapper)
        MethodNode copyM = requireMethod(cn, "copy", "()L" + CHUNK_WRAP + ";");
        resetMethodBody(copyM);
        {
            InsnList c = copyM.instructions;
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new TypeInsnNode(NEW, CHUNK_WRAP));
            c.add(new InsnNode(DUP));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "chunk", "L" + MC_CHUNK_ACCESS + ";"));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "wrappedLevel", "L" + ILEVEL + ";"));
            c.add(new MethodInsnNode(INVOKESPECIAL, CHUNK_WRAP, "<init>", "(L" + MC_CHUNK_ACCESS + ";L" + ILEVEL + ";)V", false));
            c.add(new MethodInsnNode(INVOKESPECIAL, CHUNK_WRAP, "oalgo$copyReadOnlyCaches",
                "(L" + CHUNK_WRAP + ";)L" + CHUNK_WRAP + ";", false));
            c.add(new InsnNode(ARETURN));
        }

        MethodNode copyLvlM = requireMethod(cn, "copyWithLevel", "(L" + ILEVEL + ";)L" + CHUNK_WRAP + ";");
        resetMethodBody(copyLvlM);
        {
            InsnList c = copyLvlM.instructions;
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new TypeInsnNode(NEW, CHUNK_WRAP));
            c.add(new InsnNode(DUP));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, CHUNK_WRAP, "chunk", "L" + MC_CHUNK_ACCESS + ";"));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKESPECIAL, CHUNK_WRAP, "<init>", "(L" + MC_CHUNK_ACCESS + ";L" + ILEVEL + ";)V", false));
            c.add(new MethodInsnNode(INVOKESPECIAL, CHUNK_WRAP, "oalgo$copyReadOnlyCaches",
                "(L" + CHUNK_WRAP + ";)L" + CHUNK_WRAP + ";", false));
            c.add(new InsnNode(ARETURN));
        }

        return writeNode(cn);
    }

    // =========================================================================
    // A7. LodDataBuilder — hoist event check, local quartY biome cache, deferred light reads
    // =========================================================================
    private static byte[] patchLodDataBuilder(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasMarker(cn)) {
            return null;
        }
        addMarker(cn);

        // Helper: private static boolean oalgo$hasChunkProcessingListeners()
        MethodNode hasEv = getOrCreateMethod(cn, ACC_PRIVATE | ACC_STATIC, "oalgo$hasChunkProcessingListeners", "()Z", null);
        {
            InsnList c = hasEv.instructions;
            LabelNode retFalse = new LabelNode();
            c.add(new FieldInsnNode(GETSTATIC, API_EVT_INJ, "INSTANCE", "L" + API_EVT_INJ + ";"));
            c.add(new LdcInsnNode(Type.getObjectType(CHUNK_PROC_EVT)));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, API_EVT_INJ, "getAll", "(Ljava/lang/Class;)L" + ARRAY_LIST + ";", false));
            c.add(new VarInsnNode(ASTORE, 0));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new JumpInsnNode(IFNULL, retFalse));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "isEmpty", "()Z", false));
            c.add(new JumpInsnNode(IFNE, retFalse));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IRETURN));
            c.add(retFalse);
            c.add(fullFrame(new Object[]{ARRAY_LIST}, new Object[]{}));
            c.add(new InsnNode(ICONST_0));
            c.add(new InsnNode(IRETURN));
        }

        MethodNode mn = requireMethod(cn, "createFromChunk", "(L" + ILEVEL + ";L" + ICHUNK + ";)L" + FULL_DS_V2 + ";");
        InsnList insns = mn.instructions;

        // Locate anchors in createFromChunk
        AbstractInsnNode newEventParamInsn = null;
        AbstractInsnNode storeEventParamInsn = null;
        List<MethodInsnNode> biomeCalls = new ArrayList<>();
        MethodInsnNode getBlockLightCall = null;
        MethodInsnNode getSkyLightCall = null;
        MethodInsnNode biomeEqualsCall = null;
        MethodInsnNode blockEqualsCall = null;
        MethodInsnNode updateForPosCall = null;
        MethodInsnNode getBiomeOverrideCall = null;
        VarInsnNode storeBlockLightAssign = null; // istore 28
        VarInsnNode storeSkyLightAssign = null;   // istore 29
        List<MethodInsnNode> clearBiomeCalls = new ArrayList<>();

        for (AbstractInsnNode n = insns.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && CHUNK_PROC_PARAM.equals(ti.desc)) {
                newEventParamInsn = ti;
            } else if (newEventParamInsn != null && storeEventParamInsn == null
                    && n instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 14) {
                storeEventParamInsn = vi;
            } else if (n instanceof MethodInsnNode mi) {
                if (LOD_BUILDER.equals(mi.owner) && "oalgo$getBiomeQuart".equals(mi.name)) {
                    biomeCalls.add(mi);
                } else if (LOD_BUILDER.equals(mi.owner) && "oalgo$clearBiomeCache".equals(mi.name)) {
                    clearBiomeCalls.add(mi);
                } else if (ICHUNK.equals(mi.owner) && "getDhBlockLight".equals(mi.name)) {
                    getBlockLightCall = mi;
                } else if (ICHUNK.equals(mi.owner) && "getDhSkyLight".equals(mi.name)) {
                    getSkyLightCall = mi;
                } else if (IBIOME.equals(mi.owner) && "equals".equals(mi.name)) {
                    biomeEqualsCall = mi;
                } else if (IBLOCK.equals(mi.owner) && "equals".equals(mi.name)) {
                    blockEqualsCall = mi;
                } else if (CHUNK_PROC_PARAM.equals(mi.owner) && "updateForPosition".equals(mi.name)) {
                    updateForPosCall = mi;
                } else if (CHUNK_PROC_PARAM.equals(mi.owner) && "getBiomeOverride".equals(mi.name)) {
                    getBiomeOverrideCall = mi; // second occurrence sets local 33
                }
            } else if (n instanceof VarInsnNode vi && vi.getOpcode() == ISTORE && vi.var == 28) {
                // Distinguish transition assignment (preceded by iload 35) from initial iconst_0
                if (prevReal(vi.getPrevious()) instanceof VarInsnNode prev && prev.getOpcode() == ILOAD && prev.var == 35) {
                    storeBlockLightAssign = vi;
                }
            } else if (n instanceof VarInsnNode vi && vi.getOpcode() == ISTORE && vi.var == 29) {
                if (prevReal(vi.getPrevious()) instanceof VarInsnNode prev && prev.getOpcode() == ILOAD && prev.var == 36) {
                    storeSkyLightAssign = vi;
                }
            }
        }

        if (newEventParamInsn == null || storeEventParamInsn == null || biomeCalls.size() != 2
                || getBlockLightCall == null || getSkyLightCall == null
                || biomeEqualsCall == null || blockEqualsCall == null
                || updateForPosCall == null || getBiomeOverrideCall == null
                || storeBlockLightAssign == null || storeSkyLightAssign == null) {
            throw new IllegalStateException("Unexpected LodDataBuilder.createFromChunk bytecode shape: biomeCalls="
                + biomeCalls.size());
        }

        // Slots 37..40 (beyond original 0..36)
        final int SLOT_HAS_EVT = 37;
        final int SLOT_IS_MC = 38;
        final int SLOT_LAST_QY = 39;
        final int SLOT_CACHED_BIOME = 40;

        // First, locate the catch(DataCorruptedException) block start so we know the end of the try body
        AbstractInsnNode catchStart = null;
        for (TryCatchBlockNode tc : mn.tryCatchBlocks) {
            if (DATA_CORRUPT_EX.equals(tc.type)) {
                catchStart = tc.handler;
                break;
            }
        }
        if (catchStart == null) throw new IllegalStateException("Missing DataCorruptedException catch in createFromChunk");

        // Update existing F_FULL frames inside [storeEventParamInsn .. catchStart):
        // - Before first biomeCall (outer loop): slots 37=INT, 38=INT
        // - After first biomeCall (inner column & y loop): slots 37=INT, 38=INT, 39=INT, 40=IBIOME
        // Also clear slots 35/36 -> TOP in any existing frame inside the transition block (they are no longer written before transition!)
        MethodInsnNode topBiomeCall = biomeCalls.get(0);
        MethodInsnNode loopBiomeCall = biomeCalls.get(1);
        AbstractInsnNode topBiomeStore = nextReal(topBiomeCall.getNext()); // astore 25
        if (!(topBiomeStore instanceof VarInsnNode vi25 && vi25.getOpcode() == ASTORE && vi25.var == 25)) {
            throw new IllegalStateException("Expected astore 25 after top biome call");
        }
        // All 4 extra locals (37..40) are initialized right before newEventParamInsn,
        // so every frame in [storeEventParamInsn.getNext() .. catchStart) uniformly carries 37..40!
        appendLocalsToFrames(mn, storeEventParamInsn.getNext(), catchStart, SLOT_HAS_EVT, INTEGER, INTEGER, INTEGER, IBIOME);
        // Clear stale local 35/36 (blockLight/skyLight) from existing frames between getSkyLightCall and catchStart
        for (AbstractInsnNode n = getSkyLightCall; n != null && n != catchStart; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                List<Object> expanded = expandLocalSlots(fn.local);
                if (expanded.size() > 35) expanded.set(35, TOP);
                if (expanded.size() > 36) expanded.set(36, TOP);
                fn.local = compactLocalSlots(expanded);
            }
        }

        // Capture a reference frame template right before newEventParamInsn (locals 0..13)
        // Locals 0..13 at newEventParamInsn:
        // 0:ILevelWrapper, 1:IChunkWrapper, 2:I, 3:I, 4:I, 5:I, 6-7:J, 8:FullDataSourceV2, 9:I, 10:I,
        // 11:EDhApiWorldCompressionMode, 12:IMutableBlockPosWrapper, 13:IBlockStateWrapper
        final String WCM = "com/seibel/distanthorizons/api/enums/config/EDhApiWorldCompressionMode";
        final String IMBP = "com/seibel/distanthorizons/core/wrapperInterfaces/misc/IMutableBlockPosWrapper";
        Object[] preEvtLocals = {
            ILEVEL, ICHUNK, INTEGER, INTEGER, INTEGER, INTEGER, LONG, FULL_DS_V2,
            INTEGER, INTEGER, WCM, IMBP, IBLOCK
        };

        // 1. Guard EventParam allocation with hasEventListeners & init isMcChunk, lastQuartY, cachedBiome
        {
            LabelNode noEvt = new LabelNode();
            LabelNode afterEvt = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new MethodInsnNode(INVOKESTATIC, LOD_BUILDER, "oalgo$hasChunkProcessingListeners", "()Z", false));
            pre.add(new VarInsnNode(ISTORE, SLOT_HAS_EVT));
            pre.add(new VarInsnNode(ALOAD, 1));
            pre.add(new TypeInsnNode(INSTANCEOF, CHUNK_WRAP));
            pre.add(new VarInsnNode(ISTORE, SLOT_IS_MC));
            pre.add(new InsnNode(ICONST_0));
            pre.add(new VarInsnNode(ISTORE, SLOT_LAST_QY));
            pre.add(new InsnNode(ACONST_NULL));
            pre.add(new VarInsnNode(ASTORE, SLOT_CACHED_BIOME));
            pre.add(new VarInsnNode(ILOAD, SLOT_HAS_EVT));
            pre.add(new JumpInsnNode(IFEQ, noEvt));
            insns.insertBefore(newEventParamInsn, pre);

            InsnList post = new InsnList();
            post.add(new JumpInsnNode(GOTO, afterEvt));
            post.add(noEvt);
            // At noEvt, slots 0..13 are preEvtLocals, 14..36 are TOP, 37=INT, 38=INT, 39=INT, 40=IBIOME
            Object[] noEvtLocals = buildFullLocals(preEvtLocals, 41);
            noEvtLocals[SLOT_HAS_EVT] = INTEGER;
            noEvtLocals[SLOT_IS_MC] = INTEGER;
            noEvtLocals[SLOT_LAST_QY] = INTEGER;
            noEvtLocals[SLOT_CACHED_BIOME] = IBIOME;
            post.add(fullFrame(compactArray(noEvtLocals), new Object[]{}));
            post.add(new InsnNode(ACONST_NULL));
            post.add(new VarInsnNode(ASTORE, 14));
            post.add(afterEvt);
            Object[] afterEvtLocals = buildFullLocals(preEvtLocals, 41);
            afterEvtLocals[14] = CHUNK_PROC_PARAM;
            afterEvtLocals[SLOT_HAS_EVT] = INTEGER;
            afterEvtLocals[SLOT_IS_MC] = INTEGER;
            afterEvtLocals[SLOT_LAST_QY] = INTEGER;
            afterEvtLocals[SLOT_CACHED_BIOME] = IBIOME;
            post.add(fullFrame(compactArray(afterEvtLocals), new Object[]{}));
            insns.insert(storeEventParamInsn, post);
        }

        // 2. Replace top-of-column oalgo$getBiomeQuart with direct chunk.getBiome + seed local quartY cache
        {
            topBiomeCall.setOpcode(INVOKEINTERFACE);
            topBiomeCall.owner = ICHUNK;
            topBiomeCall.name = "getBiome";
            topBiomeCall.desc = "(III)L" + IBIOME + ";";
            topBiomeCall.itf = true;

            InsnList seed = new InsnList();
            seed.add(new VarInsnNode(ILOAD, 24));
            seed.add(new InsnNode(ICONST_2));
            seed.add(new InsnNode(ISHR));
            seed.add(new VarInsnNode(ISTORE, SLOT_LAST_QY));
            seed.add(new VarInsnNode(ALOAD, 25));
            seed.add(new VarInsnNode(ASTORE, SLOT_CACHED_BIOME));
            insns.insert(topBiomeStore, seed);
        }

        // 3. Replace inner y-loop oalgo$getBiomeQuart (bc 508..518) with local quartY cache!
        // Find the 4 push insns before loopBiomeCall: aload 1, iload 19, iload 30, iload 20
        {
            AbstractInsnNode p4 = prevReal(loopBiomeCall.getPrevious()); // iload 20
            AbstractInsnNode p3 = (p4 != null) ? prevReal(p4.getPrevious()) : null; // iload 30
            AbstractInsnNode p2 = (p3 != null) ? prevReal(p3.getPrevious()) : null; // iload 19
            AbstractInsnNode p1 = (p2 != null) ? prevReal(p2.getPrevious()) : null; // aload 1
            AbstractInsnNode store33 = nextReal(loopBiomeCall.getNext()); // astore 33
            if (!(p1 instanceof VarInsnNode v1 && v1.var == 1
                    && p2 instanceof VarInsnNode v2 && v2.var == 19
                    && p3 instanceof VarInsnNode v3 && v3.var == 30
                    && p4 instanceof VarInsnNode v4 && v4.var == 20
                    && store33 instanceof VarInsnNode v33 && v33.getOpcode() == ASTORE && v33.var == 33)) {
                throw new IllegalStateException("Unexpected inner biome call pattern in LodDataBuilder");
            }

            // Build y-loop frame locals (slots 0..32 + 37..40)
            Object[] yLoopLocals = buildYLoopLocals(WCM, IMBP, false);
            LabelNode missBiome = new LabelNode();
            LabelNode nonMcBiome = new LabelNode();
            LabelNode gotBiome = new LabelNode();

            InsnList fastBiome = new InsnList();
            fastBiome.add(new VarInsnNode(ILOAD, SLOT_IS_MC));
            fastBiome.add(new JumpInsnNode(IFEQ, nonMcBiome));
            fastBiome.add(new VarInsnNode(ILOAD, 30));
            fastBiome.add(new InsnNode(ICONST_2));
            fastBiome.add(new InsnNode(ISHR));
            fastBiome.add(new InsnNode(DUP));
            fastBiome.add(new VarInsnNode(ILOAD, SLOT_LAST_QY));
            fastBiome.add(new JumpInsnNode(IF_ICMPNE, missBiome));
            fastBiome.add(new InsnNode(POP));
            fastBiome.add(new VarInsnNode(ALOAD, SLOT_CACHED_BIOME));
            fastBiome.add(new JumpInsnNode(GOTO, gotBiome));

            fastBiome.add(missBiome);
            fastBiome.add(fullFrame(yLoopLocals, new Object[]{INTEGER}));
            fastBiome.add(new VarInsnNode(ISTORE, SLOT_LAST_QY));
            fastBiome.add(new VarInsnNode(ALOAD, 1));
            fastBiome.add(new VarInsnNode(ILOAD, 19));
            fastBiome.add(new VarInsnNode(ILOAD, 30));
            fastBiome.add(new VarInsnNode(ILOAD, 20));
            fastBiome.add(new MethodInsnNode(INVOKEINTERFACE, ICHUNK, "getBiome", "(III)L" + IBIOME + ";", true));
            fastBiome.add(new InsnNode(DUP));
            fastBiome.add(new VarInsnNode(ASTORE, SLOT_CACHED_BIOME));
            fastBiome.add(new JumpInsnNode(GOTO, gotBiome));

            fastBiome.add(nonMcBiome);
            fastBiome.add(fullFrame(yLoopLocals, new Object[]{}));
            fastBiome.add(new VarInsnNode(ALOAD, 1));
            fastBiome.add(new VarInsnNode(ILOAD, 19));
            fastBiome.add(new VarInsnNode(ILOAD, 30));
            fastBiome.add(new VarInsnNode(ILOAD, 20));
            fastBiome.add(new MethodInsnNode(INVOKEINTERFACE, ICHUNK, "getBiome", "(III)L" + IBIOME + ";", true));

            fastBiome.add(gotBiome);
            fastBiome.add(fullFrame(yLoopLocals, new Object[]{IBIOME}));

            insns.insertBefore(p1, fastBiome);
            insns.remove(p1);
            insns.remove(p2);
            insns.remove(p3);
            insns.remove(p4);
            insns.remove(loopBiomeCall);
        }

        // 4. Remove eager getDhBlockLight (bc 541..556) and getDhSkyLight (bc 558..573)
        {
            // Pattern: aload 1, iload 19, iload 30, iconst_1, iadd, iload 20, invokeinterface getDhBlockLight, i2b, istore 35
            //          aload 1, iload 19, iload 30, iconst_1, iadd, iload 20, invokeinterface getDhSkyLight, i2b, istore 36
            AbstractInsnNode startDel = getBlockLightCall;
            for (int k = 0; k < 6; k++) startDel = prevReal(startDel.getPrevious());
            AbstractInsnNode endDel = nextReal(nextReal(getSkyLightCall.getNext()).getNext()); // istore 36
            if (!(startDel instanceof VarInsnNode vs && vs.getOpcode() == ALOAD && vs.var == 1
                    && endDel instanceof VarInsnNode ve && ve.getOpcode() == ISTORE && ve.var == 36)) {
                throw new IllegalStateException("Unexpected eager light fetch pattern in LodDataBuilder");
            }
            AbstractInsnNode cur = startDel;
            while (true) {
                AbstractInsnNode next = cur.getNext();
                if (cur.getOpcode() >= 0) insns.remove(cur);
                if (cur == endDel) break;
                cur = next;
            }
        }

        // 5. Fast == check before equals() on newBiome vs prevBiome and newBlock vs prevBlock
        {
            // biomeEqualsCall is preceded by: aload 33, aload 25; followed by ifeq <transition>
            AbstractInsnNode bLoad2 = prevReal(biomeEqualsCall.getPrevious()); // aload 25
            AbstractInsnNode bLoad1 = prevReal(bLoad2.getPrevious());          // aload 33
            AbstractInsnNode bJump = nextReal(biomeEqualsCall.getNext());      // ifeq transition
            AbstractInsnNode sLoad2 = prevReal(blockEqualsCall.getPrevious()); // aload 26
            AbstractInsnNode sLoad1 = prevReal(sLoad2.getPrevious());          // aload 34
            AbstractInsnNode sJump = nextReal(blockEqualsCall.getNext());      // ifeq transition
            if (!(bLoad1 instanceof VarInsnNode && bJump instanceof JumpInsnNode
                    && sLoad1 instanceof VarInsnNode && sJump instanceof JumpInsnNode)) {
                throw new IllegalStateException("Unexpected equals check shape in LodDataBuilder");
            }
            Object[] cmpLocals = buildYLoopLocals(WCM, IMBP, true);
            LabelNode checkBlock = new LabelNode();
            LabelNode checkNonSolid = new LabelNode();

            InsnList bFast = new InsnList();
            bFast.add(new VarInsnNode(ALOAD, 33));
            bFast.add(new VarInsnNode(ALOAD, 25));
            bFast.add(new JumpInsnNode(IF_ACMPEQ, checkBlock));
            insns.insertBefore(bLoad1, bFast);

            InsnList bAfter = new InsnList();
            bAfter.add(checkBlock);
            bAfter.add(fullFrame(cmpLocals, new Object[]{}));
            bAfter.add(new VarInsnNode(ALOAD, 34));
            bAfter.add(new VarInsnNode(ALOAD, 26));
            bAfter.add(new JumpInsnNode(IF_ACMPEQ, checkNonSolid));
            insns.insert(bJump, bAfter);

            InsnList sAfter = new InsnList();
            sAfter.add(checkNonSolid);
            sAfter.add(fullFrame(cmpLocals, new Object[]{}));
            insns.insert(sJump, sAfter);
        }

        // 6. Guard eventParam.updateForPosition .. getBiomeOverride block with if (hasEventListeners)
        {
            // updateForPosCall is preceded by: aload 14, iload 19, iload 30, iload 20, aload 34, aload 33
            AbstractInsnNode evStart = updateForPosCall;
            for (int k = 0; k < 6; k++) evStart = prevReal(evStart.getPrevious());
            if (!(evStart instanceof VarInsnNode v14 && v14.getOpcode() == ALOAD && v14.var == 14)) {
                throw new IllegalStateException("Unexpected event block start in LodDataBuilder");
            }
            // End of event block is astore 33 right after checkcast IBiomeWrapper after second getBiomeOverride
            AbstractInsnNode evEnd = nextReal(getBiomeOverrideCall.getNext()); // checkcast
            if (evEnd != null) evEnd = nextReal(evEnd.getNext()); // astore 33
            if (!(evEnd instanceof VarInsnNode v33 && v33.getOpcode() == ASTORE && v33.var == 33)) {
                throw new IllegalStateException("Unexpected event block end in LodDataBuilder");
            }
            // Find the existing LabelNode right after evEnd (target of ifnull before second getBiomeOverride)
            LabelNode skipEvTarget = null;
            for (AbstractInsnNode scan = evEnd.getNext(); scan != null && scan.getOpcode() < 0; scan = scan.getNext()) {
                if (scan instanceof LabelNode ln) {
                    skipEvTarget = ln;
                    break;
                }
            }
            if (skipEvTarget == null) {
                skipEvTarget = new LabelNode();
                insns.insert(evEnd, skipEvTarget);
                insns.insert(skipEvTarget, fullFrame(buildYLoopLocals(WCM, IMBP, true), new Object[]{}));
            }
            InsnList evGuard = new InsnList();
            evGuard.add(new VarInsnNode(ILOAD, SLOT_HAS_EVT));
            evGuard.add(new JumpInsnNode(IFEQ, skipEvTarget));
            insns.insertBefore(evStart, evGuard);
        }

        // 7. Compute getDhBlockLight(x, y+1, z) and getDhSkyLight(x, y+1, z) right at transition assignment (764..770)
        {
            AbstractInsnNode load35 = prevReal(storeBlockLightAssign.getPrevious());
            AbstractInsnNode load36 = prevReal(storeSkyLightAssign.getPrevious());
            InsnList deferredLight = new InsnList();
            deferredLight.add(new VarInsnNode(ALOAD, 1));
            deferredLight.add(new VarInsnNode(ILOAD, 19));
            deferredLight.add(new VarInsnNode(ILOAD, 30));
            deferredLight.add(new InsnNode(ICONST_1));
            deferredLight.add(new InsnNode(IADD));
            deferredLight.add(new VarInsnNode(ILOAD, 20));
            deferredLight.add(new MethodInsnNode(INVOKEINTERFACE, ICHUNK, "getDhBlockLight", "(III)I", true));
            deferredLight.add(new InsnNode(I2B));
            deferredLight.add(new VarInsnNode(ISTORE, 28));

            deferredLight.add(new VarInsnNode(ALOAD, 1));
            deferredLight.add(new VarInsnNode(ILOAD, 19));
            deferredLight.add(new VarInsnNode(ILOAD, 30));
            deferredLight.add(new InsnNode(ICONST_1));
            deferredLight.add(new InsnNode(IADD));
            deferredLight.add(new VarInsnNode(ILOAD, 20));
            deferredLight.add(new MethodInsnNode(INVOKEINTERFACE, ICHUNK, "getDhSkyLight", "(III)I", true));
            deferredLight.add(new InsnNode(I2B));
            deferredLight.add(new VarInsnNode(ISTORE, 29));

            insns.insertBefore(load35, deferredLight);
            insns.remove(load35);
            insns.remove(storeBlockLightAssign);
            insns.remove(load36);
            insns.remove(storeSkyLightAssign);
        }

        // 8. Remove obsolete oalgo$clearBiomeCache() calls in createFromChunk (keep method & TL for w2Opt8 anchor!)
        for (MethodInsnNode call : clearBiomeCalls) {
            insns.remove(call);
        }

        return writeNode(cn);
    }

    private static Object[] buildFullLocals(Object[] prefix, int totalSlots) {
        // prefix uses ASM slot representation (LONG occupies 1 element representing 2 JVM slots)
        // Build JVM-slot-indexed array of length totalSlots
        Object[] slots = new Object[totalSlots];
        int s = 0;
        for (Object t : prefix) {
            slots[s++] = t;
            if (t == LONG || t == DOUBLE) {
                slots[s++] = null; // 2nd half marker
            }
        }
        while (s < totalSlots) {
            slots[s++] = TOP;
        }
        return slots;
    }

    private static Object[] compactArray(Object[] slots) {
        List<Object> out = new ArrayList<>(slots.length);
        for (Object t : slots) {
            if (t != null) out.add(t);
        }
        return out.toArray();
    }

    private static Object[] buildYLoopLocals(String wcm, String imbp, boolean withNewBiomeAndBlock) {
        Object[] slots = new Object[41];
        slots[0] = ILEVEL;
        slots[1] = ICHUNK;
        slots[2] = INTEGER; // chunkX
        slots[3] = INTEGER; // chunkZ
        slots[4] = INTEGER; // secX
        slots[5] = INTEGER; // secZ
        slots[6] = LONG;    // secPos
        slots[7] = null;
        slots[8] = FULL_DS_V2;
        slots[9] = INTEGER; // xOff
        slots[10] = INTEGER; // zOff
        slots[11] = wcm;
        slots[12] = imbp;
        slots[13] = IBLOCK; // prevBlockStateGuess
        slots[14] = CHUNK_PROC_PARAM;
        slots[15] = INTEGER; // minNonEmptyY
        slots[16] = INTEGER; // maxBuildY
        slots[17] = INTEGER; // minBuildY
        slots[18] = INTEGER; // colCap
        slots[19] = INTEGER; // x
        slots[20] = INTEGER; // z
        slots[21] = INTEGER; // relX
        slots[22] = INTEGER; // relZ
        slots[23] = LONG_LIST; // col
        slots[24] = INTEGER; // prevTopY
        slots[25] = IBIOME;  // prevBiome
        slots[26] = IBLOCK;  // prevBlock
        slots[27] = INTEGER; // prevId
        slots[28] = INTEGER; // prevBlockLight
        slots[29] = INTEGER; // prevSkyLight
        slots[30] = INTEGER; // y
        slots[31] = IBLOCK;  // topBlockState
        slots[32] = INTEGER; // prevWasNonSolid
        slots[33] = withNewBiomeAndBlock ? IBIOME : TOP;
        slots[34] = withNewBiomeAndBlock ? IBLOCK : TOP;
        slots[35] = TOP;
        slots[36] = TOP;
        slots[37] = INTEGER; // hasEventListeners
        slots[38] = INTEGER; // isMcChunk
        slots[39] = INTEGER; // lastQuartY
        slots[40] = IBIOME;  // cachedBiome
        return compactArray(slots);
    }

    // =========================================================================
    // A8. DhLightingEngine — linear level-bucketed skylight BFS + zero DhBlockPos in lightChunk
    // =========================================================================
    private static byte[] patchDhLightingEngine(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasMarker(cn)) {
            return null;
        }
        addMarker(cn);

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$TL_SKY_SCRATCH",
            "L" + THREAD_LOCAL + ";", null, null));

        // Init oalgo$TL_SKY_SCRATCH in <clinit>
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        AbstractInsnNode clRet = null;
        for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) {
                clRet = n;
                break;
            }
        }
        if (clRet == null) throw new IllegalStateException("No RETURN in DhLightingEngine.<clinit>");
        InsnList tlInit = new InsnList();
        tlInit.add(new TypeInsnNode(NEW, THREAD_LOCAL));
        tlInit.add(new InsnNode(DUP));
        tlInit.add(new MethodInsnNode(INVOKESPECIAL, THREAD_LOCAL, "<init>", "()V", false));
        tlInit.add(new FieldInsnNode(PUTSTATIC, LIGHT_ENGINE, "oalgo$TL_SKY_SCRATCH", "L" + THREAD_LOCAL + ";"));
        clinit.instructions.insertBefore(clRet, tlInit);

        // 1. Helper: private static boolean oalgo$isBigGlobeBlock(IBlockStateWrapper bs)
        MethodNode isBg = getOrCreateMethod(cn, ACC_PRIVATE | ACC_STATIC, "oalgo$isBigGlobeBlock",
            "(L" + IBLOCK + ";)Z", null);
        {
            InsnList c = isBg.instructions;
            LabelNode retFalse = new LabelNode();
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEINTERFACE, IBLOCK, "getSerialString", "()Ljava/lang/String;", true));
            c.add(new VarInsnNode(ASTORE, 1));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new JumpInsnNode(IFNULL, retFalse));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "length", "()I", false));
            c.add(new IntInsnNode(BIPUSH, 8));
            c.add(new JumpInsnNode(IF_ICMPLT, retFalse));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new InsnNode(ICONST_0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "charAt", "(I)C", false));
            c.add(new IntInsnNode(BIPUSH, 'b'));
            c.add(new JumpInsnNode(IF_ICMPNE, retFalse));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new LdcInsnNode("bigglobe"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "contains", "(Ljava/lang/CharSequence;)Z", false));
            c.add(new InsnNode(IRETURN));
            c.add(retFalse);
            c.add(fullFrame(new Object[]{IBLOCK, STR}, new Object[]{}));
            c.add(new InsnNode(ICONST_0));
            c.add(new InsnNode(IRETURN));
        }

        // 2. Patch lightChunk(IChunkWrapper, ArrayList, int, boolean, boolean)I:
        //    a) Replace blockState.getSerialString().contains("bigglobe") with oalgo$isBigGlobeBlock(blockState)
        //    b) Eliminate new DhBlockPos(...) + getMinBlockX/Z + mutateToChunkRelativePos in skylight seeding loop!
        MethodNode lc = requireMethod(cn, "lightChunk", "(L" + ICHUNK + ";L" + ARRAY_LIST + ";IZZ)I");
        {
            InsnList insns = lc.instructions;
            boolean patchedBg = false;
            boolean patchedSkyPos = false;

            for (AbstractInsnNode n = insns.getFirst(); n != null; ) {
                AbstractInsnNode nextIter = n.getNext();
                // a) getSerialString() -> ldc "bigglobe" -> contains(CharSequence)Z
                if (!patchedBg && n instanceof MethodInsnNode mi
                        && IBLOCK.equals(mi.owner) && "getSerialString".equals(mi.name)) {
                    AbstractInsnNode ldc = nextReal(mi.getNext());
                    AbstractInsnNode contains = (ldc != null) ? nextReal(ldc.getNext()) : null;
                    if (ldc instanceof LdcInsnNode l && "bigglobe".equals(l.cst)
                            && contains instanceof MethodInsnNode cm && STR.equals(cm.owner) && "contains".equals(cm.name)) {
                        nextIter = contains.getNext();
                        insns.set(mi, new MethodInsnNode(INVOKESTATIC, LIGHT_ENGINE, "oalgo$isBigGlobeBlock",
                            "(L" + IBLOCK + ";)Z", false));
                        insns.remove(ldc);
                        insns.remove(contains);
                        patchedBg = true;
                        n = nextIter;
                        continue;
                    }
                }
                // b) new DhBlockPos(...) inside skylight seeding (393..475)
                if (!patchedSkyPos && n instanceof TypeInsnNode ti
                        && ti.getOpcode() == NEW && DH_BLOCK_POS.equals(ti.desc)) {
                    // Find end: invokeinterface IChunkWrapper.setDhSkyLight:(IIII)V
                    AbstractInsnNode end = ti;
                    while (end != null) {
                        if (end instanceof MethodInsnNode sm
                                && ICHUNK.equals(sm.owner) && "setDhSkyLight".equals(sm.name)) {
                            break;
                        }
                        end = end.getNext();
                    }
                    if (end == null) throw new IllegalStateException("Could not find setDhSkyLight in lightChunk");
                    nextIter = end.getNext();

                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(ALOAD, 10));
                    rep.add(new VarInsnNode(ALOAD, 13));
                    rep.add(new MethodInsnNode(INVOKEINTERFACE, ICHUNK, "getMinBlockX", "()I", true));
                    rep.add(new VarInsnNode(ILOAD, 19));
                    rep.add(new InsnNode(IADD));
                    rep.add(new VarInsnNode(ILOAD, 21));
                    rep.add(new VarInsnNode(ALOAD, 13));
                    rep.add(new MethodInsnNode(INVOKEINTERFACE, ICHUNK, "getMinBlockZ", "()I", true));
                    rep.add(new VarInsnNode(ILOAD, 20));
                    rep.add(new InsnNode(IADD));
                    rep.add(new VarInsnNode(ILOAD, 3));
                    rep.add(new MethodInsnNode(INVOKEVIRTUAL, LIGHT_STACK, "push", "(IIII)V", false));

                    rep.add(new VarInsnNode(ALOAD, 13));
                    rep.add(new VarInsnNode(ILOAD, 19));
                    rep.add(new VarInsnNode(ILOAD, 21));
                    rep.add(new VarInsnNode(ILOAD, 20));
                    rep.add(new VarInsnNode(ILOAD, 3));
                    rep.add(new MethodInsnNode(INVOKEINTERFACE, ICHUNK, "setDhSkyLight", "(IIII)V", true));

                    insns.insertBefore(ti, rep);
                    AbstractInsnNode cur = ti;
                    while (true) {
                        AbstractInsnNode next = cur.getNext();
                        if (cur.getOpcode() >= 0) insns.remove(cur);
                        if (cur == end) break;
                        cur = next;
                    }
                    patchedSkyPos = true;
                    break;
                }
                n = nextIter;
            }
            if (!patchedBg || !patchedSkyPos) {
                throw new IllegalStateException("lightChunk patch incomplete: bg=" + patchedBg + " skyPos=" + patchedSkyPos);
            }
        }

        // 3. Helper: private static void oalgo$pushBucket(int[][] buckets, int[] counts, int level, int packed)
        MethodNode pushB = getOrCreateMethod(cn, ACC_PRIVATE | ACC_STATIC, "oalgo$pushBucket", "([[I[III)V", null);
        {
            InsnList c = pushB.instructions;
            LabelNode hasArr = new LabelNode();
            LabelNode hasCap = new LabelNode();
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ASTORE, 4)); // arr
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new InsnNode(IALOAD));
            c.add(new VarInsnNode(ISTORE, 5)); // cnt

            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new JumpInsnNode(IFNONNULL, hasArr));
            c.add(new IntInsnNode(SIPUSH, 256));
            c.add(new IntInsnNode(NEWARRAY, T_INT));
            c.add(new VarInsnNode(ASTORE, 4));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(AASTORE));

            c.add(hasArr);
            c.add(fullFrame(new Object[]{"[[I", "[I", INTEGER, INTEGER, "[I", INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new JumpInsnNode(IF_ICMPLT, hasCap));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISHL));
            c.add(new MethodInsnNode(INVOKESTATIC, "java/util/Arrays", "copyOf", "([II)[I", false));
            c.add(new VarInsnNode(ASTORE, 4));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(AASTORE));

            c.add(hasCap);
            c.add(fullFrame(new Object[]{"[[I", "[I", INTEGER, INTEGER, "[I", INTEGER}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new InsnNode(IASTORE));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IADD));
            c.add(new InsnNode(IASTORE));
            c.add(new InsnNode(RETURN));
        }

        // 4. Helper: private static void oalgo$spreadToNeighborCol(
        //       LongArrayList nCol, byte[] opacityById, int curBottomY, int curTopY,
        //       int nextL, int nColIdx, int[][] buckets, int[] counts)
        MethodNode spread = getOrCreateMethod(cn, ACC_PRIVATE | ACC_STATIC, "oalgo$spreadToNeighborCol",
            "(L" + LONG_LIST + ";[BIIII[[I[I)V", null);
        {
            // locals:
            // 0: nCol, 1: opacityById, 2: curBottomY, 3: curTopY, 4: nextL, 5: nColIdx, 6: buckets, 7: counts
            // 8: nArr(long[]), 9: nLen, 10: ni, 11-12: nDp(long), 13: nBottomY, 14: nTopY, 15: nId
            InsnList c = spread.instructions;
            LabelNode ret = new LabelNode();
            LabelNode loop = new LabelNode();
            LabelNode next = new LabelNode();
            LabelNode skipPush = new LabelNode();

            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new JumpInsnNode(IFNULL, ret));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            c.add(new VarInsnNode(ISTORE, 9));
            c.add(new VarInsnNode(ILOAD, 9));
            c.add(new JumpInsnNode(IFLE, ret));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            c.add(new VarInsnNode(ASTORE, 8));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 10));

            c.add(loop);
            c.add(fullFrame(
                new Object[]{LONG_LIST, "[B", INTEGER, INTEGER, INTEGER, INTEGER, "[[I", "[I", "[J", INTEGER, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 10));
            c.add(new VarInsnNode(ILOAD, 9));
            c.add(new JumpInsnNode(IF_ICMPGE, ret));

            c.add(new VarInsnNode(ALOAD, 8));
            c.add(new VarInsnNode(ILOAD, 10));
            c.add(new InsnNode(LALOAD));
            c.add(new VarInsnNode(LSTORE, 11));

            c.add(new VarInsnNode(LLOAD, 11));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "getBottomY", "(J)I", false));
            c.add(new VarInsnNode(ISTORE, 13));
            c.add(new VarInsnNode(ILOAD, 13));
            c.add(new VarInsnNode(ILOAD, 3));
            c.add(new JumpInsnNode(IF_ICMPGE, next)); // nBottomY >= curTopY -> continue

            c.add(new VarInsnNode(LLOAD, 11));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "getHeight", "(J)I", false));
            c.add(new VarInsnNode(ILOAD, 13));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ISTORE, 14));
            c.add(new VarInsnNode(ILOAD, 14));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new JumpInsnNode(IF_ICMPLE, ret)); // nTopY <= curBottomY -> break (sorted top-down)

            c.add(new VarInsnNode(LLOAD, 11));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "getId", "(J)I", false));
            c.add(new VarInsnNode(ISTORE, 15));
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new JumpInsnNode(IFLT, next));
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new JumpInsnNode(IF_ICMPGE, next));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new InsnNode(BALOAD));
            c.add(new JumpInsnNode(IFNE, next)); // opaque -> continue

            c.add(new VarInsnNode(ILOAD, 4)); // nextL
            c.add(new VarInsnNode(LLOAD, 11));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "getSkyLight", "(J)I", false));
            c.add(new JumpInsnNode(IF_ICMPLE, next)); // nextL <= curSkyLight -> continue

            // nArr[ni] = FullDataPointUtil.setSkyLight(nDp, nextL)
            c.add(new VarInsnNode(ALOAD, 8));
            c.add(new VarInsnNode(ILOAD, 10));
            c.add(new VarInsnNode(LLOAD, 11));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "setSkyLight", "(JI)J", false));
            c.add(new InsnNode(LASTORE));

            // if (nextL >= 2 && ni < 0x100000) pushBucket(buckets, counts, nextL, (nColIdx << 20) | ni)
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new InsnNode(ICONST_2));
            c.add(new JumpInsnNode(IF_ICMPLT, skipPush));
            c.add(new VarInsnNode(ILOAD, 10));
            c.add(new LdcInsnNode(Integer.valueOf(0x100000)));
            c.add(new JumpInsnNode(IF_ICMPGE, skipPush));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new VarInsnNode(ILOAD, 4));
            c.add(new VarInsnNode(ILOAD, 5));
            c.add(new IntInsnNode(BIPUSH, 20));
            c.add(new InsnNode(ISHL));
            c.add(new VarInsnNode(ILOAD, 10));
            c.add(new InsnNode(IOR));
            c.add(new MethodInsnNode(INVOKESTATIC, LIGHT_ENGINE, "oalgo$pushBucket", "([[I[III)V", false));

            c.add(skipPush);
            c.add(next);
            c.add(fullFrame(
                new Object[]{LONG_LIST, "[B", INTEGER, INTEGER, INTEGER, INTEGER, "[[I", "[I", "[J", INTEGER, INTEGER},
                new Object[]{}));
            c.add(new IincInsnNode(10, 1));
            c.add(new JumpInsnNode(GOTO, loop));

            c.add(ret);
            c.add(fullFrame(
                new Object[]{LONG_LIST, "[B", INTEGER, INTEGER, INTEGER, INTEGER, "[[I", "[I"},
                new Object[]{}));
            c.add(new InsnNode(RETURN));
        }

        // 5. Rewrite bakeDataSourceSkyLight(FullDataSourceV2, int) with linear level-bucketed BFS!
        // Keep public recursivelyLightAdjacentDataPoints untouched for ABI safety.
        MethodNode bake = requireMethod(cn, "bakeDataSourceSkyLight", "(L" + FULL_DS_V2 + ";I)V");
        resetMethodBody(bake);
        {
            // locals:
            // 0: this, 1: dataSource, 2: maxSkyLight
            // 3: dataPoints (LongArrayList[])
            // 4: scratch (Object[3] = {byte[] opacity, int[][] buckets, int[] counts})
            // 5: opacityById (byte[])
            // 6: buckets (int[][])
            // 7: counts (int[])
            // 8: mapSize / colIdx / L
            // 9: i / col (LongArrayList)
            // 10: arr (long[]) / bucket (int[])
            // 11: len / packed
            // 12: j / colIdx2 / aboveLight
            // 13-14: dp (long)
            // 15: id / dpIdx2 / aboveOpacity
            // 16: curBottomY / attenuation
            // 17: curTopY
            // 18: nextL
            InsnList c = bake.instructions;
            final String DPL_ARR = "[L" + LONG_LIST + ";";

            LabelNode scratchReady = new LabelNode();
            LabelNode opCapOk = new LabelNode();
            LabelNode opLoop = new LabelNode();
            LabelNode opDone = new LabelNode();
            LabelNode p1ColLoop = new LabelNode();
            LabelNode p1DpLoop = new LabelNode();
            LabelNode p1DpNext = new LabelNode();
            LabelNode p1ColNext = new LabelNode();
            LabelNode p1Done = new LabelNode();
            LabelNode bfsLevelLoop = new LabelNode();
            LabelNode bfsPopLoop = new LabelNode();
            LabelNode bfsPopNext = new LabelNode();
            LabelNode bfsLevelNext = new LabelNode();
            LabelNode bfsDone = new LabelNode();
            LabelNode p3ColLoop = new LabelNode();
            LabelNode p3DpLoop = new LabelNode();
            LabelNode p3NotZero = new LabelNode();
            LabelNode p3OpaqueAbove = new LabelNode();
            LabelNode p3DpNext = new LabelNode();
            LabelNode p3ColNext = new LabelNode();
            LabelNode p3Done = new LabelNode();

            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new FieldInsnNode(GETFIELD, FULL_DS_V2, "dataPoints", DPL_ARR));
            c.add(new VarInsnNode(ASTORE, 3));

            // Fetch or init ThreadLocal scratch = {byte[256], new int[16][], new int[16]}
            c.add(new FieldInsnNode(GETSTATIC, LIGHT_ENGINE, "oalgo$TL_SKY_SCRATCH", "L" + THREAD_LOCAL + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "get", "()Ljava/lang/Object;", false));
            c.add(new TypeInsnNode(CHECKCAST, "[Ljava/lang/Object;"));
            c.add(new VarInsnNode(ASTORE, 4));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new JumpInsnNode(IFNONNULL, scratchReady));
            c.add(new InsnNode(ICONST_3));
            c.add(new TypeInsnNode(ANEWARRAY, OBJ));
            c.add(new VarInsnNode(ASTORE, 4));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(ICONST_0));
            c.add(new IntInsnNode(SIPUSH, 256));
            c.add(new IntInsnNode(NEWARRAY, T_BYTE));
            c.add(new InsnNode(AASTORE));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(ICONST_1));
            c.add(new IntInsnNode(BIPUSH, 16));
            c.add(new TypeInsnNode(ANEWARRAY, "[I"));
            c.add(new InsnNode(AASTORE));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(ICONST_2));
            c.add(new IntInsnNode(BIPUSH, 16));
            c.add(new IntInsnNode(NEWARRAY, T_INT));
            c.add(new InsnNode(AASTORE));
            c.add(new FieldInsnNode(GETSTATIC, LIGHT_ENGINE, "oalgo$TL_SKY_SCRATCH", "L" + THREAD_LOCAL + ";"));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "set", "(Ljava/lang/Object;)V", false));

            c.add(scratchReady);
            c.add(fullFrame(new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;"}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(ICONST_0));
            c.add(new InsnNode(AALOAD));
            c.add(new TypeInsnNode(CHECKCAST, "[B"));
            c.add(new VarInsnNode(ASTORE, 5));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(AALOAD));
            c.add(new TypeInsnNode(CHECKCAST, "[[I"));
            c.add(new VarInsnNode(ASTORE, 6));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(ICONST_2));
            c.add(new InsnNode(AALOAD));
            c.add(new TypeInsnNode(CHECKCAST, "[I"));
            c.add(new VarInsnNode(ASTORE, 7));

            // Zero counts[0..15]
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new InsnNode(ICONST_0));
            c.add(new MethodInsnNode(INVOKESTATIC, "java/util/Arrays", "fill", "([II)V", false));

            // Precompute opacityById[0..mapSize-1]
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new FieldInsnNode(GETFIELD, FULL_DS_V2, "mapping", "L" + ID_MAP + ";"));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ID_MAP, "size", "()I", false));
            c.add(new VarInsnNode(ISTORE, 8));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new JumpInsnNode(IF_ICMPLE, opCapOk));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new IntInsnNode(NEWARRAY, T_BYTE));
            c.add(new VarInsnNode(ASTORE, 5));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new LdcInsnNode(Integer.valueOf(65536)));
            c.add(new JumpInsnNode(IF_ICMPGT, opCapOk));
            c.add(new VarInsnNode(ALOAD, 4));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new InsnNode(AASTORE));

            c.add(opCapOk);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I", INTEGER},
                new Object[]{}));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 9));

            c.add(opLoop);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I", INTEGER, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 9));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new JumpInsnNode(IF_ICMPGE, opDone));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new VarInsnNode(ILOAD, 9));
            c.add(new VarInsnNode(ALOAD, 1));
            c.add(new FieldInsnNode(GETFIELD, FULL_DS_V2, "mapping", "L" + ID_MAP + ";"));
            c.add(new VarInsnNode(ILOAD, 9));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ID_MAP, "getBlockStateWrapper", "(I)L" + IBLOCK + ";", false));
            c.add(new MethodInsnNode(INVOKEINTERFACE, IBLOCK, "getOpacity", "()I", true));
            c.add(new InsnNode(I2B));
            c.add(new InsnNode(BASTORE));
            c.add(new IincInsnNode(9, 1));
            c.add(new JumpInsnNode(GOTO, opLoop));

            // Combined Pass 0 + Pass 1:
            // For each colIdx = 0..dataPoints.length-1:
            //   Walk j = 0..len-1 top-down:
            //     track openSky (starts true):
            //     if openSky && id < mapSize && opacityById[id] == 0:
            //         arr[j] = setSkyLight(dp, maxSkyLight);
            //         if (maxSkyLight >= 2 && maxSkyLight <= 15 && j < 0x100000) pushBucket(maxSkyLight, (colIdx << 20) | j);
            //     else:
            //         openSky = false;
            //         if (dp != 0L) arr[j] = setSkyLight(dp, 0);
            c.add(opDone);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I", INTEGER},
                new Object[]{}));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 8)); // reuse slot 8 as colIdx

            c.add(p1ColLoop);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I", INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new JumpInsnNode(IF_ICMPGE, p1Done));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ASTORE, 9)); // col
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new JumpInsnNode(IFNULL, p1ColNext));
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            c.add(new VarInsnNode(ISTORE, 11)); // len
            c.add(new VarInsnNode(ILOAD, 11));
            c.add(new JumpInsnNode(IFLE, p1ColNext));
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            c.add(new VarInsnNode(ASTORE, 10)); // arr
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 12)); // j
            c.add(new InsnNode(ICONST_1));
            c.add(new VarInsnNode(ISTORE, 16)); // openSky = true

            c.add(p1DpLoop);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I",
                             INTEGER, LONG_LIST, "[J", INTEGER, INTEGER, TOP, TOP, TOP, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new VarInsnNode(ILOAD, 11));
            c.add(new JumpInsnNode(IF_ICMPGE, p1ColNext));
            c.add(new VarInsnNode(ALOAD, 10));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new InsnNode(LALOAD));
            c.add(new VarInsnNode(LSTORE, 13)); // dp

            LabelNode p1NotOpen = new LabelNode();
            c.add(new VarInsnNode(ILOAD, 16));
            c.add(new JumpInsnNode(IFEQ, p1NotOpen));
            c.add(new VarInsnNode(LLOAD, 13));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "getId", "(J)I", false));
            c.add(new VarInsnNode(ISTORE, 15));
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new JumpInsnNode(IFLT, p1NotOpen));
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new JumpInsnNode(IF_ICMPGE, p1NotOpen));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new InsnNode(BALOAD));
            c.add(new JumpInsnNode(IFNE, p1NotOpen));

            // Open-sky transparent datapoint: setSkyLight(dp, maxSkyLight)
            c.add(new VarInsnNode(ALOAD, 10));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new VarInsnNode(LLOAD, 13));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "setSkyLight", "(JI)J", false));
            c.add(new InsnNode(LASTORE));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new InsnNode(ICONST_2));
            c.add(new JumpInsnNode(IF_ICMPLT, p1DpNext));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new IntInsnNode(BIPUSH, 15));
            c.add(new JumpInsnNode(IF_ICMPGT, p1DpNext));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new LdcInsnNode(Integer.valueOf(0x100000)));
            c.add(new JumpInsnNode(IF_ICMPGE, p1DpNext));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new IntInsnNode(BIPUSH, 20));
            c.add(new InsnNode(ISHL));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new InsnNode(IOR));
            c.add(new MethodInsnNode(INVOKESTATIC, LIGHT_ENGINE, "oalgo$pushBucket", "([[I[III)V", false));
            c.add(new JumpInsnNode(GOTO, p1DpNext));

            c.add(p1NotOpen);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I",
                             INTEGER, LONG_LIST, "[J", INTEGER, INTEGER, LONG, TOP, INTEGER},
                new Object[]{}));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 16)); // openSky = false
            c.add(new VarInsnNode(LLOAD, 13));
            c.add(new InsnNode(LCONST_0));
            c.add(new InsnNode(LCMP));
            c.add(new JumpInsnNode(IFEQ, p1DpNext));
            c.add(new VarInsnNode(ALOAD, 10));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new VarInsnNode(LLOAD, 13));
            c.add(new InsnNode(ICONST_0));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "setSkyLight", "(JI)J", false));
            c.add(new InsnNode(LASTORE));

            c.add(p1DpNext);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I",
                             INTEGER, LONG_LIST, "[J", INTEGER, INTEGER, TOP, TOP, TOP, INTEGER},
                new Object[]{}));
            c.add(new IincInsnNode(12, 1));
            c.add(new JumpInsnNode(GOTO, p1DpLoop));

            c.add(p1ColNext);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I", INTEGER},
                new Object[]{}));
            c.add(new IincInsnNode(8, 1));
            c.add(new JumpInsnNode(GOTO, p1ColLoop));

            // Pass 2: Linear level-bucketed BFS from L = min(maxSkyLight, 15) down to 2
            c.add(p1Done);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I"},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new IntInsnNode(BIPUSH, 15));
            c.add(new MethodInsnNode(INVOKESTATIC, MATH, "min", "(II)I", false));
            c.add(new VarInsnNode(ISTORE, 8)); // L

            c.add(bfsLevelLoop);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I", INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new InsnNode(ICONST_2));
            c.add(new JumpInsnNode(IF_ICMPLT, bfsDone));

            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new InsnNode(IALOAD));
            c.add(new JumpInsnNode(IFLE, bfsLevelNext));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ASTORE, 10)); // bucket int[]
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISUB));
            c.add(new VarInsnNode(ISTORE, 18)); // nextL = L - 1

            c.add(bfsPopLoop);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I",
                             INTEGER, TOP, "[I", TOP, TOP, TOP, TOP, TOP, TOP, TOP, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new InsnNode(IALOAD));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISUB));
            c.add(new VarInsnNode(ISTORE, 11)); // newCount
            c.add(new VarInsnNode(ILOAD, 11));
            c.add(new JumpInsnNode(IFLT, bfsLevelNext));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new VarInsnNode(ILOAD, 11));
            c.add(new InsnNode(IASTORE));

            c.add(new VarInsnNode(ALOAD, 10));
            c.add(new VarInsnNode(ILOAD, 11));
            c.add(new InsnNode(IALOAD));
            c.add(new InsnNode(DUP));
            c.add(new IntInsnNode(BIPUSH, 20));
            c.add(new InsnNode(IUSHR));
            c.add(new VarInsnNode(ISTORE, 12)); // colIdx2
            c.add(new LdcInsnNode(Integer.valueOf(0xFFFFF)));
            c.add(new InsnNode(IAND));
            c.add(new VarInsnNode(ISTORE, 15)); // dpIdx2

            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new InsnNode(AALOAD));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new InsnNode(LALOAD));
            c.add(new VarInsnNode(LSTORE, 13)); // dp

            // Skip stale entry if skyLight != L
            c.add(new VarInsnNode(LLOAD, 13));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "getSkyLight", "(J)I", false));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new JumpInsnNode(IF_ICMPNE, bfsPopNext));

            c.add(new VarInsnNode(LLOAD, 13));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "getBottomY", "(J)I", false));
            c.add(new VarInsnNode(ISTORE, 16)); // curBottomY
            c.add(new VarInsnNode(LLOAD, 13));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "getHeight", "(J)I", false));
            c.add(new VarInsnNode(ILOAD, 16));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ISTORE, 17)); // curTopY

            Object[] bfsBodyLocals = {
                LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I",
                INTEGER, TOP, "[I", INTEGER, INTEGER, LONG, INTEGER, INTEGER, INTEGER, INTEGER
            };

            // Neighbor 1: x - 1 -> colIdx2 >= 64 -> colIdx2 - 64
            LabelNode n2 = new LabelNode();
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new IntInsnNode(BIPUSH, 64));
            c.add(new JumpInsnNode(IF_ICMPLT, n2));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new IntInsnNode(BIPUSH, 64));
            c.add(new InsnNode(ISUB));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new VarInsnNode(ILOAD, 16));
            c.add(new VarInsnNode(ILOAD, 17));
            c.add(new VarInsnNode(ILOAD, 18));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new IntInsnNode(BIPUSH, 64));
            c.add(new InsnNode(ISUB));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new MethodInsnNode(INVOKESTATIC, LIGHT_ENGINE, "oalgo$spreadToNeighborCol",
                "(L" + LONG_LIST + ";[BIIII[[I[I)V", false));

            // Neighbor 2: x + 1 -> colIdx2 < 4032 -> colIdx2 + 64
            c.add(n2);
            c.add(fullFrame(bfsBodyLocals, new Object[]{}));
            LabelNode n3 = new LabelNode();
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new IntInsnNode(SIPUSH, 4032));
            c.add(new JumpInsnNode(IF_ICMPGE, n3));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new IntInsnNode(BIPUSH, 64));
            c.add(new InsnNode(IADD));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new VarInsnNode(ILOAD, 16));
            c.add(new VarInsnNode(ILOAD, 17));
            c.add(new VarInsnNode(ILOAD, 18));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new IntInsnNode(BIPUSH, 64));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new MethodInsnNode(INVOKESTATIC, LIGHT_ENGINE, "oalgo$spreadToNeighborCol",
                "(L" + LONG_LIST + ";[BIIII[[I[I)V", false));

            // Neighbor 3: z - 1 -> (colIdx2 & 63) > 0 -> colIdx2 - 1
            c.add(n3);
            c.add(fullFrame(bfsBodyLocals, new Object[]{}));
            LabelNode n4 = new LabelNode();
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new IntInsnNode(BIPUSH, 63));
            c.add(new InsnNode(IAND));
            c.add(new JumpInsnNode(IFLE, n4));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISUB));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new VarInsnNode(ILOAD, 16));
            c.add(new VarInsnNode(ILOAD, 17));
            c.add(new VarInsnNode(ILOAD, 18));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISUB));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new MethodInsnNode(INVOKESTATIC, LIGHT_ENGINE, "oalgo$spreadToNeighborCol",
                "(L" + LONG_LIST + ";[BIIII[[I[I)V", false));

            // Neighbor 4: z + 1 -> (colIdx2 & 63) < 63 -> colIdx2 + 1
            c.add(n4);
            c.add(fullFrame(bfsBodyLocals, new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new IntInsnNode(BIPUSH, 63));
            c.add(new InsnNode(IAND));
            c.add(new IntInsnNode(BIPUSH, 63));
            c.add(new JumpInsnNode(IF_ICMPGE, bfsPopNext));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IADD));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new VarInsnNode(ILOAD, 16));
            c.add(new VarInsnNode(ILOAD, 17));
            c.add(new VarInsnNode(ILOAD, 18));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IADD));
            c.add(new VarInsnNode(ALOAD, 6));
            c.add(new VarInsnNode(ALOAD, 7));
            c.add(new MethodInsnNode(INVOKESTATIC, LIGHT_ENGINE, "oalgo$spreadToNeighborCol",
                "(L" + LONG_LIST + ";[BIIII[[I[I)V", false));

            c.add(bfsPopNext);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I",
                             INTEGER, TOP, "[I", TOP, TOP, TOP, TOP, TOP, TOP, TOP, INTEGER},
                new Object[]{}));
            c.add(new JumpInsnNode(GOTO, bfsPopLoop));

            c.add(bfsLevelNext);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I", INTEGER},
                new Object[]{}));
            c.add(new IincInsnNode(8, -1));
            c.add(new JumpInsnNode(GOTO, bfsLevelLoop));

            // Pass 3: Exact match to original bc 319..534 (top dp gets maxSkyLight; non-transparent gets above's skylight attenuated by aboveOpacity * aboveHeight)
            c.add(bfsDone);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I"},
                new Object[]{}));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 8)); // colIdx

            c.add(p3ColLoop);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I", INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new JumpInsnNode(IF_ICMPGE, p3Done));
            c.add(new VarInsnNode(ALOAD, 3));
            c.add(new VarInsnNode(ILOAD, 8));
            c.add(new InsnNode(AALOAD));
            c.add(new VarInsnNode(ASTORE, 9));
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new JumpInsnNode(IFNULL, p3ColNext));
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "size", "()I", false));
            c.add(new VarInsnNode(ISTORE, 11));
            c.add(new VarInsnNode(ILOAD, 11));
            c.add(new JumpInsnNode(IFLE, p3ColNext));
            c.add(new VarInsnNode(ALOAD, 9));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "elements", "()[J", false));
            c.add(new VarInsnNode(ASTORE, 10));
            c.add(new InsnNode(ICONST_0));
            c.add(new VarInsnNode(ISTORE, 12)); // j

            c.add(p3DpLoop);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I",
                             INTEGER, LONG_LIST, "[J", INTEGER, INTEGER},
                new Object[]{}));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new VarInsnNode(ILOAD, 11));
            c.add(new JumpInsnNode(IF_ICMPGE, p3ColNext));
            c.add(new VarInsnNode(ALOAD, 10));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new InsnNode(LALOAD));
            c.add(new VarInsnNode(LSTORE, 13)); // dp

            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new JumpInsnNode(IFNE, p3NotZero));
            c.add(new VarInsnNode(ALOAD, 10));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new VarInsnNode(LLOAD, 13));
            c.add(new VarInsnNode(ILOAD, 2));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "setSkyLight", "(JI)J", false));
            c.add(new InsnNode(LASTORE));
            c.add(new JumpInsnNode(GOTO, p3DpNext));

            c.add(p3NotZero);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I",
                             INTEGER, LONG_LIST, "[J", INTEGER, INTEGER, LONG},
                new Object[]{}));
            // Only adjust non-transparent datapoints (opacityById[id] != 0)
            c.add(new VarInsnNode(LLOAD, 13));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "getId", "(J)I", false));
            c.add(new VarInsnNode(ISTORE, 15));
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new JumpInsnNode(IFLT, p3DpNext));
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new InsnNode(ARRAYLENGTH));
            c.add(new JumpInsnNode(IF_ICMPGE, p3DpNext));
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new InsnNode(BALOAD));
            c.add(new JumpInsnNode(IFEQ, p3DpNext));

            // long above = arr[j - 1]; int aboveSkyLight = getSkyLight(above);
            c.add(new VarInsnNode(ALOAD, 10));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(ISUB));
            c.add(new InsnNode(LALOAD));
            c.add(new VarInsnNode(LSTORE, 17)); // slots 17-18: above
            c.add(new VarInsnNode(LLOAD, 17));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "getSkyLight", "(J)I", false));
            c.add(new VarInsnNode(ISTORE, 16)); // aboveSkyLight
            c.add(new VarInsnNode(LLOAD, 17));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "getId", "(J)I", false));
            c.add(new VarInsnNode(ISTORE, 15)); // aboveId
            c.add(new VarInsnNode(ALOAD, 5));
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new InsnNode(BALOAD));
            c.add(new IntInsnNode(SIPUSH, 255));
            c.add(new InsnNode(IAND));
            c.add(new VarInsnNode(ISTORE, 15)); // aboveOpacity
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new JumpInsnNode(IFNE, p3OpaqueAbove));

            // Above is transparent: copy aboveSkyLight directly
            c.add(new VarInsnNode(ALOAD, 10));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new VarInsnNode(LLOAD, 13));
            c.add(new VarInsnNode(ILOAD, 16));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "setSkyLight", "(JI)J", false));
            c.add(new InsnNode(LASTORE));
            c.add(new JumpInsnNode(GOTO, p3DpNext));

            c.add(p3OpaqueAbove);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I",
                             INTEGER, LONG_LIST, "[J", INTEGER, INTEGER, LONG, INTEGER, INTEGER, LONG},
                new Object[]{}));
            // attenuation = aboveOpacity * getHeight(above); if (attenuation < aboveSkyLight) setSkyLight(aboveSkyLight - attenuation)
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new VarInsnNode(LLOAD, 17));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "getHeight", "(J)I", false));
            c.add(new InsnNode(IMUL));
            c.add(new VarInsnNode(ISTORE, 15));
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new VarInsnNode(ILOAD, 16));
            c.add(new JumpInsnNode(IF_ICMPGE, p3DpNext));
            c.add(new VarInsnNode(ALOAD, 10));
            c.add(new VarInsnNode(ILOAD, 12));
            c.add(new VarInsnNode(LLOAD, 13));
            c.add(new VarInsnNode(ILOAD, 16));
            c.add(new VarInsnNode(ILOAD, 15));
            c.add(new InsnNode(ISUB));
            c.add(new MethodInsnNode(INVOKESTATIC, FULL_DP_UTIL, "setSkyLight", "(JI)J", false));
            c.add(new InsnNode(LASTORE));

            c.add(p3DpNext);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I",
                             INTEGER, LONG_LIST, "[J", INTEGER, INTEGER},
                new Object[]{}));
            c.add(new IincInsnNode(12, 1));
            c.add(new JumpInsnNode(GOTO, p3DpLoop));

            c.add(p3ColNext);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I", INTEGER},
                new Object[]{}));
            c.add(new IincInsnNode(8, 1));
            c.add(new JumpInsnNode(GOTO, p3ColLoop));

            c.add(p3Done);
            c.add(fullFrame(
                new Object[]{LIGHT_ENGINE, FULL_DS_V2, INTEGER, DPL_ARR, "[Ljava/lang/Object;", "[B", "[[I", "[I"},
                new Object[]{}));
            c.add(new InsnNode(RETURN));
        }

        return writeNode(cn);
    }

    // =========================================================================
    // A9. FullDataUpdatePropagatorV2 — idle regen gate, adaptive backoff, hoist 4x flag
    // =========================================================================
    private static byte[] patchFullDataUpdatePropagatorV2(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasMarker(cn)) {
            return null;
        }
        addMarker(cn);

        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$emptyPolls", "I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$didWorkThisTick", "Z", null, null));

        // Init oalgo$didWorkThisTick = true in <init> so initial poll stays 250ms
        MethodNode init = requireMethod(cn, "<init>",
            "(L" + FDSP_V2 + ";Lcom/seibel/distanthorizons/core/file/fullDatafile/V2/FullDataUpdaterV2;L" + IDH_LVL + ";)V");
        AbstractInsnNode initRet = null;
        for (AbstractInsnNode n = init.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) {
                initRet = n;
                break;
            }
        }
        if (initRet == null) throw new IllegalStateException("No RETURN in FullDataUpdatePropagatorV2.<init>");
        InsnList initWork = new InsnList();
        initWork.add(new VarInsnNode(ALOAD, 0));
        initWork.add(new InsnNode(ICONST_1));
        initWork.add(new FieldInsnNode(PUTFIELD, PROPAGATOR, "oalgo$didWorkThisTick", "Z"));
        init.instructions.insertBefore(initRet, initWork);

        // 1. Helper: private long oalgo$nextSleepMs()
        MethodNode nextSleep = getOrCreateMethod(cn, ACC_PRIVATE, "oalgo$nextSleepMs", "()J", null);
        {
            InsnList c = nextSleep.instructions;
            LabelNode idlePath = new LabelNode();
            LabelNode pollsCapped = new LabelNode();
            LabelNode retNormal = new LabelNode();

            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, PROPAGATOR, "oalgo$didWorkThisTick", "Z"));
            c.add(new JumpInsnNode(IFEQ, idlePath));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new InsnNode(ICONST_0));
            c.add(new FieldInsnNode(PUTFIELD, PROPAGATOR, "oalgo$emptyPolls", "I"));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new InsnNode(ICONST_0));
            c.add(new FieldInsnNode(PUTFIELD, PROPAGATOR, "oalgo$didWorkThisTick", "Z"));
            c.add(new LdcInsnNode(Long.valueOf(250L)));
            c.add(new InsnNode(LRETURN));

            c.add(idlePath);
            c.add(fullFrame(new Object[]{PROPAGATOR}, new Object[]{}));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, PROPAGATOR, "oalgo$emptyPolls", "I"));
            c.add(new VarInsnNode(ISTORE, 1));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new IntInsnNode(BIPUSH, 16));
            c.add(new JumpInsnNode(IF_ICMPGE, pollsCapped));
            c.add(new IincInsnNode(1, 1));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new FieldInsnNode(PUTFIELD, PROPAGATOR, "oalgo$emptyPolls", "I"));

            c.add(pollsCapped);
            c.add(fullFrame(new Object[]{PROPAGATOR, INTEGER}, new Object[]{}));
            // if (polls >= 4 && MC_SHARED.isDedicatedServer() && dhLevel instanceof AbstractDhServerLevel && !shouldDoWorldGen()) return 5000L;
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new InsnNode(ICONST_4));
            c.add(new JumpInsnNode(IF_ICMPLT, retNormal));
            c.add(new FieldInsnNode(GETSTATIC, PROPAGATOR, "MC_SHARED", "L" + IMINE_SHARED + ";"));
            c.add(new MethodInsnNode(INVOKEINTERFACE, IMINE_SHARED, "isDedicatedServer", "()Z", true));
            c.add(new JumpInsnNode(IFEQ, retNormal));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, PROPAGATOR, "dhLevel", "L" + IDH_LVL + ";"));
            c.add(new TypeInsnNode(INSTANCEOF, ABS_SRV_LVL));
            c.add(new JumpInsnNode(IFEQ, retNormal));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, PROPAGATOR, "dhLevel", "L" + IDH_LVL + ";"));
            c.add(new TypeInsnNode(CHECKCAST, ABS_SRV_LVL));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ABS_SRV_LVL, "shouldDoWorldGen", "()Z", false));
            c.add(new JumpInsnNode(IFNE, retNormal));
            c.add(new LdcInsnNode(Long.valueOf(5000L)));
            c.add(new InsnNode(LRETURN));

            c.add(retNormal);
            c.add(fullFrame(new Object[]{PROPAGATOR, INTEGER}, new Object[]{}));
            c.add(new LdcInsnNode(Long.valueOf(250L)));
            c.add(new VarInsnNode(ILOAD, 1));
            c.add(new InsnNode(ICONST_3));
            c.add(new MethodInsnNode(INVOKESTATIC, MATH, "min", "(II)I", false));
            c.add(new InsnNode(LSHL));
            c.add(new InsnNode(LRETURN));
        }

        // 2. Patch runUpdateQueue(): replace ldc2_w 250L with this.oalgo$nextSleepMs()
        MethodNode runQ = requireMethod(cn, "runUpdateQueue", "()V");
        {
            boolean replaced = false;
            for (AbstractInsnNode n = runQ.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && Long.valueOf(250L).equals(ldc.cst)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(ALOAD, 0));
                    rep.add(new MethodInsnNode(INVOKESPECIAL, PROPAGATOR, "oalgo$nextSleepMs", "()J", false));
                    runQ.instructions.insertBefore(ldc, rep);
                    runQ.instructions.remove(ldc);
                    replaced = true;
                    break;
                }
            }
            if (!replaced) throw new IllegalStateException("Could not find 250L sleep in runUpdateQueue");
        }

        // 3. Patch runParentUpdates(): empty early return + set oalgo$didWorkThisTick = true
        MethodNode runParent = requireMethod(cn, "runParentUpdates",
            "(Lcom/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor;L" + DH_BLOCK_POS + ";)V");
        {
            boolean patched = false;
            for (AbstractInsnNode n = runParent.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && V2_REPO.equals(mi.owner)
                        && "getParentPositionsToUpdate".equals(mi.name)) {
                    AbstractInsnNode astore4 = nextReal(mi.getNext());
                    if (!(astore4 instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 4)) {
                        throw new IllegalStateException("Expected astore 4 after getParentPositionsToUpdate");
                    }
                    LabelNode hasWork = new LabelNode();
                    InsnList check = new InsnList();
                    check.add(new VarInsnNode(ALOAD, 4));
                    check.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "isEmpty", "()Z", false));
                    check.add(new JumpInsnNode(IFEQ, hasWork));
                    check.add(new InsnNode(RETURN));
                    check.add(hasWork);
                    check.add(fullFrame(
                        new Object[]{PROPAGATOR,
                                     "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor",
                                     DH_BLOCK_POS, INTEGER, LONG_LIST},
                        new Object[]{}));
                    check.add(new VarInsnNode(ALOAD, 0));
                    check.add(new InsnNode(ICONST_1));
                    check.add(new FieldInsnNode(PUTFIELD, PROPAGATOR, "oalgo$didWorkThisTick", "Z"));
                    runParent.instructions.insert(astore4, check);
                    patched = true;
                    break;
                }
            }
            if (!patched) throw new IllegalStateException("getParentPositionsToUpdate not found in runParentUpdates");
        }

        // 4. Patch runChildUpdates(): empty early return + set oalgo$didWorkThisTick = true
        MethodNode runChild = requireMethod(cn, "runChildUpdates",
            "(Lcom/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor;L" + DH_BLOCK_POS + ";)V");
        {
            boolean patched = false;
            for (AbstractInsnNode n = runChild.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && V2_REPO.equals(mi.owner)
                        && "getChildPositionsToUpdate".equals(mi.name)) {
                    AbstractInsnNode astore4 = nextReal(mi.getNext());
                    if (!(astore4 instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 4)) {
                        throw new IllegalStateException("Expected astore 4 after getChildPositionsToUpdate");
                    }
                    LabelNode hasWork = new LabelNode();
                    InsnList check = new InsnList();
                    check.add(new VarInsnNode(ALOAD, 4));
                    check.add(new MethodInsnNode(INVOKEVIRTUAL, LONG_LIST, "isEmpty", "()Z", false));
                    check.add(new JumpInsnNode(IFEQ, hasWork));
                    check.add(new InsnNode(RETURN));
                    check.add(hasWork);
                    check.add(fullFrame(
                        new Object[]{PROPAGATOR,
                                     "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor",
                                     DH_BLOCK_POS, INTEGER, LONG_LIST},
                        new Object[]{}));
                    check.add(new VarInsnNode(ALOAD, 0));
                    check.add(new InsnNode(ICONST_1));
                    check.add(new FieldInsnNode(PUTFIELD, PROPAGATOR, "oalgo$didWorkThisTick", "Z"));
                    runChild.instructions.insert(astore4, check);
                    patched = true;
                    break;
                }
            }
            if (!patched) throw new IllegalStateException("getChildPositionsToUpdate not found in runChildUpdates");
        }

        // 5. Patch tryQueueRegeneration(DhBlockPos): idle dedicated-server 0-player gate
        // Helper: private boolean oalgo$canServerRegen()
        MethodNode canSrvRegen = getOrCreateMethod(cn, ACC_PRIVATE, "oalgo$canServerRegen", "()Z", null);
        {
            InsnList c = canSrvRegen.instructions;
            LabelNode notSrvLvl = new LabelNode();
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, PROPAGATOR, "dhLevel", "L" + IDH_LVL + ";"));
            c.add(new TypeInsnNode(INSTANCEOF, ABS_SRV_LVL));
            c.add(new JumpInsnNode(IFEQ, notSrvLvl));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, PROPAGATOR, "dhLevel", "L" + IDH_LVL + ";"));
            c.add(new TypeInsnNode(CHECKCAST, ABS_SRV_LVL));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, ABS_SRV_LVL, "shouldDoWorldGen", "()Z", false));
            c.add(new InsnNode(IRETURN));
            c.add(notSrvLvl);
            c.add(fullFrame(new Object[]{PROPAGATOR}, new Object[]{}));
            c.add(new InsnNode(ICONST_1));
            c.add(new InsnNode(IRETURN));
        }

        MethodNode tryRegen = requireMethod(cn, "tryQueueRegeneration", "(L" + DH_BLOCK_POS + ";)V");
        {
            // Pattern: invokeinterface isDedicatedServer()Z; ifeq L; iconst_1; istore_2;
            boolean patched = false;
            for (AbstractInsnNode n = tryRegen.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && IMINE_SHARED.equals(mi.owner)
                        && "isDedicatedServer".equals(mi.name)) {
                    AbstractInsnNode j = nextReal(mi.getNext());
                    AbstractInsnNode c1 = (j != null) ? nextReal(j.getNext()) : null;
                    AbstractInsnNode st2 = (c1 != null) ? nextReal(c1.getNext()) : null;
                    if (j instanceof JumpInsnNode && j.getOpcode() == IFEQ
                            && c1 != null && c1.getOpcode() == ICONST_1
                            && st2 instanceof VarInsnNode v2 && v2.getOpcode() == ISTORE && v2.var == 2) {
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(ALOAD, 0));
                        rep.add(new MethodInsnNode(INVOKESPECIAL, PROPAGATOR, "oalgo$canServerRegen", "()Z", false));
                        tryRegen.instructions.insertBefore(c1, rep);
                        tryRegen.instructions.remove(c1);
                        patched = true;
                        break;
                    }
                }
            }
            if (!patched) throw new IllegalStateException("Could not patch isDedicatedServer branch in tryQueueRegeneration");
        }

        // 6. Patch lambda$runChildUpdates$0(J)V: remove 4 inside-loop setApplyToChild(pos, false) calls
        //    and call it ONCE right after the 4-child loop (both normal and Throwable exit)!
        MethodNode childLam = requireMethod(cn, "lambda$runChildUpdates$0", "(J)V");
        {
            List<MethodInsnNode> calls = new ArrayList<>();
            for (AbstractInsnNode n = childLam.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && V2_REPO.equals(mi.owner)
                        && "setApplyToChild".equals(mi.name) && "(JZ)V".equals(mi.desc)) {
                    calls.add(mi);
                }
            }
            // Expected 5 total: 1 at bc 18 (detailLevel >= 12 early exit), 4 inside the 0..3 child loop!
            if (calls.size() != 5) {
                throw new IllegalStateException("Expected 5 setApplyToChild calls in lambda$runChildUpdates$0, got " + calls.size());
            }
            // Remove the last 4 calls (each is: aload 0, getfield provider, getfield repo, lload 1, iconst_0, invokevirtual setApplyToChild)
            for (int k = 1; k < 5; k++) {
                MethodInsnNode call = calls.get(k);
                AbstractInsnNode n5 = prevReal(call.getPrevious()); // iconst_0
                AbstractInsnNode n4 = (n5 != null) ? prevReal(n5.getPrevious()) : null; // lload 1
                AbstractInsnNode n3 = (n4 != null) ? prevReal(n4.getPrevious()) : null; // getfield repo
                AbstractInsnNode n2 = (n3 != null) ? prevReal(n3.getPrevious()) : null; // getfield provider
                AbstractInsnNode n1 = (n2 != null) ? prevReal(n2.getPrevious()) : null; // aload 0
                if (!(n1 instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0
                        && n5 != null && n5.getOpcode() == ICONST_0)) {
                    throw new IllegalStateException("Unexpected setApplyToChild sequence #" + k);
                }
                childLam.instructions.remove(n1);
                childLam.instructions.remove(n2);
                childLam.instructions.remove(n3);
                childLam.instructions.remove(n4);
                childLam.instructions.remove(n5);
                childLam.instructions.remove(call);
            }

            // Insert single setApplyToChild(pos, false) right after the 4-child loop (before parent.close() at bc 633)
            // AND in the parent try-with-resources Throwable handler (right after astore 6 at bc 646, before parent.close())!
            AbstractInsnNode afterLoopTarget = null;
            for (AbstractInsnNode n = childLam.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof IincInsnNode ii && ii.var == 6 && ii.incr == 1) {
                    AbstractInsnNode g = nextReal(ii.getNext());
                    if (g instanceof JumpInsnNode && g.getOpcode() == GOTO) {
                        AbstractInsnNode cur = nextReal(g.getNext());
                        if (cur instanceof VarInsnNode v5 && v5.getOpcode() == ALOAD && v5.var == 5) {
                            afterLoopTarget = cur;
                            break;
                        }
                    }
                }
            }
            if (afterLoopTarget == null) {
                throw new IllegalStateException("Could not find post-loop parent close in lambda$runChildUpdates$0");
            }
            // Also find the Throwable handler for the parent try-with-resources (catches 185..633)
            AbstractInsnNode catchParentTarget = null;
            for (TryCatchBlockNode tc : childLam.tryCatchBlocks) {
                if (THROW.equals(tc.type)) {
                    AbstractInsnNode cur = nextReal(tc.handler.getNext());
                    if (cur instanceof VarInsnNode v6 && v6.getOpcode() == ASTORE && v6.var == 6) {
                        catchParentTarget = cur.getNext(); // insert right after astore 6
                        break;
                    }
                }
            }
            if (catchParentTarget == null) {
                throw new IllegalStateException("Could not find parent Throwable handler in lambda$runChildUpdates$0");
            }

            // Safe helper: private void oalgo$clearApplyToChildQuietly(long pos)
            MethodNode clearChildQuiet = getOrCreateMethod(cn, ACC_PRIVATE, "oalgo$clearApplyToChildQuietly", "(J)V", null);
            {
                InsnList c = clearChildQuiet.instructions;
                LabelNode tStart = new LabelNode();
                LabelNode tEnd = new LabelNode();
                LabelNode tCatch = new LabelNode();
                LabelNode ret = new LabelNode();
                clearChildQuiet.tryCatchBlocks.add(new TryCatchBlockNode(tStart, tEnd, tCatch, THROW));
                c.add(tStart);
                c.add(new VarInsnNode(ALOAD, 0));
                c.add(new FieldInsnNode(GETFIELD, PROPAGATOR, "provider", "L" + FDSP_V2 + ";"));
                c.add(new FieldInsnNode(GETFIELD, FDSP_V2, "repo", "L" + V2_REPO + ";"));
                c.add(new VarInsnNode(LLOAD, 1));
                c.add(new InsnNode(ICONST_0));
                c.add(new MethodInsnNode(INVOKEVIRTUAL, V2_REPO, "setApplyToChild", "(JZ)V", false));
                c.add(tEnd);
                c.add(new JumpInsnNode(GOTO, ret));
                c.add(tCatch);
                c.add(fullFrame(new Object[]{PROPAGATOR, LONG}, new Object[]{THROW}));
                c.add(new InsnNode(POP));
                c.add(ret);
                c.add(fullFrame(new Object[]{PROPAGATOR, LONG}, new Object[]{}));
                c.add(new InsnNode(RETURN));
            }

            // Normal exit after loop: call setApplyToChild(pos, false) directly once
            InsnList normClear = new InsnList();
            normClear.add(new VarInsnNode(ALOAD, 0));
            normClear.add(new FieldInsnNode(GETFIELD, PROPAGATOR, "provider", "L" + FDSP_V2 + ";"));
            normClear.add(new FieldInsnNode(GETFIELD, FDSP_V2, "repo", "L" + V2_REPO + ";"));
            normClear.add(new VarInsnNode(LLOAD, 1));
            normClear.add(new InsnNode(ICONST_0));
            normClear.add(new MethodInsnNode(INVOKEVIRTUAL, V2_REPO, "setApplyToChild", "(JZ)V", false));
            childLam.instructions.insertBefore(afterLoopTarget, normClear);

            // Throwable exit: call oalgo$clearApplyToChildQuietly(pos) so original Throwable is never masked
            InsnList errClear = new InsnList();
            errClear.add(new VarInsnNode(ALOAD, 0));
            errClear.add(new VarInsnNode(LLOAD, 1));
            errClear.add(new MethodInsnNode(INVOKESPECIAL, PROPAGATOR, "oalgo$clearApplyToChildQuietly", "(J)V", false));
            childLam.instructions.insertBefore(catchParentTarget, errClear);
        }

        // Note: lambda$runParentUpdates$1 intentionally keeps autoCommit=true. Wrapping its
        // HashSet loop (which interleaves provider.get() SELECTs with setApplyToParent UPDATEs)
        // in BEGIN DEFERRED causes SQLITE_BUSY_SNAPSHOT (517) across concurrent DH-Update
        // Propagator threads under WAL mode; under WAL + NORMAL sync + cached PreparedStatement +
        // direct executeUpdate(), individual autoCommit writes already avoid per-write fsync and
        // honor PRAGMA busy_timeout cleanly.

        return writeNode(cn);
    }

    // =========================================================================
    // A10. LodRequestModule — 500ms idle sleep when worldgen inactive & not requested
    // =========================================================================
    private static byte[] patchLodRequestModule(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        if (hasMarker(cn)) {
            return null;
        }
        addMarker(cn);

        MethodNode sleepHelper = getOrCreateMethod(cn, ACC_PRIVATE, "oalgo$getSleepMs", "()J", null);
        {
            InsnList c = sleepHelper.instructions;
            LabelNode active = new LabelNode();
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new MethodInsnNode(INVOKEVIRTUAL, REQ_MOD, "isWorldGenRunning", "()Z", false));
            c.add(new JumpInsnNode(IFNE, active));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, REQ_MOD, "onWorldGenCompleteListener", "L" + WG_LISTENER + ";"));
            c.add(new JumpInsnNode(IFNULL, active));
            c.add(new VarInsnNode(ALOAD, 0));
            c.add(new FieldInsnNode(GETFIELD, REQ_MOD, "onWorldGenCompleteListener", "L" + WG_LISTENER + ";"));
            c.add(new MethodInsnNode(INVOKEINTERFACE, WG_LISTENER, "shouldDoWorldGen", "()Z", true));
            c.add(new JumpInsnNode(IFNE, active));
            c.add(new LdcInsnNode(Long.valueOf(500L)));
            c.add(new InsnNode(LRETURN));
            c.add(active);
            c.add(fullFrame(new Object[]{REQ_MOD}, new Object[]{}));
            c.add(new LdcInsnNode(Long.valueOf(20L)));
            c.add(new InsnNode(LRETURN));
        }

        MethodNode tickLoop = requireMethod(cn, "tickLoop", "()V");
        boolean replaced = false;
        for (AbstractInsnNode n = tickLoop.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && Long.valueOf(20L).equals(ldc.cst)) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(ALOAD, 0));
                rep.add(new MethodInsnNode(INVOKESPECIAL, REQ_MOD, "oalgo$getSleepMs", "()J", false));
                tickLoop.instructions.insertBefore(ldc, rep);
                tickLoop.instructions.remove(ldc);
                replaced = true;
                break;
            }
        }
        if (!replaced) {
            throw new IllegalStateException("Could not find 20L sleep in LodRequestModule.tickLoop");
        }

        return writeNode(cn);
    }
}
"""


def rewrite_jar_canonical(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Canonical, deterministic, order-independent ZIP rewrite (sorted entries, fixed timestamp)."""
    entries: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zin:
        for info in zin.infolist():
            name = info.filename
            if is_signature_entry(name):
                continue
            if name in entries:
                raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
            entries[name] = replacements.get(name) if name in replacements else zin.read(name)

    for name, data in replacements.items():
        if name not in entries:
            entries[name] = data

    tmp_path = jar_path.with_name(jar_path.name + ".w09sp.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for name in sorted(entries):
                data = entries[name]
                zi = zipfile.ZipInfo(name, date_time=CANONICAL_DATE_TIME)
                low = name.lower()
                is_stored = name.endswith("/") or (low.startswith("meta-inf/jarjar/") and low.endswith(".jar"))
                zi.compress_type = zipfile.ZIP_STORED if is_stored else zipfile.ZIP_DEFLATED
                zi.create_system = 0
                zi.external_attr = 0
                zi.extra = b""
                zout.writestr(zi, data, compress_type=zi.compress_type)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def resolve_target_jars(jar_args: list[str], mods_arg: str | None, positional: list[str]) -> list[Path]:
    candidates: list[Path] = []
    seen: set[Path] = set()

    def add_jar(p: Path) -> None:
        rp = p.resolve()
        if rp not in seen:
            seen.add(rp)
            candidates.append(rp)

    def add_from_dir(d: Path) -> None:
        for name in (DH_SUITE_JAR, DH_LEGACY_JAR):
            cand = d / name
            if cand.is_file():
                add_jar(cand)
                return
        for cand in sorted(d.glob("DistantHorizons*.jar")):
            if cand.is_file():
                add_jar(cand)
                return

    for raw in jar_args:
        p = Path(raw)
        if not p.is_file():
            raise FileNotFoundError(f"JAR not found: {p}")
        add_jar(p)

    if mods_arg:
        d = Path(mods_arg)
        if not d.is_dir():
            raise FileNotFoundError(f"Mods directory not found: {d}")
        add_from_dir(d)

    for raw in positional:
        p = Path(raw)
        if p.is_file():
            add_jar(p)
        elif p.is_dir():
            add_from_dir(p)
        else:
            raise FileNotFoundError(f"Target not found: {p}")

    return candidates


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Wave 9 Distant Horizons StringPool/IdMap/SQLite/LOD Group A patcher."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched.")
    mode.add_argument("--apply", action="store_true", help="Apply patches in-place.")
    parser.add_argument("--jar", action="append", default=[], help="Path to DistantHorizons-Suite-26.4.jar.")
    parser.add_argument("--mods", help="Mods directory containing DistantHorizons-Suite-26.4.jar.")
    parser.add_argument("--asm-dir", help="Optional directory containing OW2 ASM 9.x JARs.")
    parser.add_argument("targets", nargs="*", help="Optional JAR file(s) or mods directory(ies).")
    args = parser.parse_args()

    try:
        jars = resolve_target_jars(args.jar, args.mods, args.targets)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not jars:
        print(f"ERROR: no {DH_SUITE_JAR} found in arguments", file=sys.stderr)
        return 2

    asm_jars = find_asm_jars(args.asm_dir)
    javac, java = find_java_tools()
    cp = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="w09_dh_sp_") as td:
        work = Path(td)
        src = work / "W09DhStringPoolSqlitePatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        comp = subprocess.run([javac, "-encoding", "UTF-8", "-cp", cp, str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2

        any_pending = False
        for jar in jars:
            out_dir = work / "out"
            if out_dir.exists():
                for f in sorted(out_dir.rglob("*"), reverse=True):
                    if f.is_file():
                        f.unlink()
                    elif f.is_dir():
                        f.rmdir()
            out_dir.mkdir(parents=True, exist_ok=True)

            cmd = [java, "-cp", str(work) + os.pathsep + cp, "W09DhStringPoolSqlitePatcher",
                   "apply" if args.apply else "check", str(jar)]
            if args.apply:
                cmd.append(str(out_dir))

            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.stdout:
                sys.stdout.write(res.stdout)
            if res.stderr:
                sys.stderr.write(res.stderr)

            if args.check:
                if res.returncode == 1:
                    any_pending = True
                elif res.returncode != 0:
                    return 2
            else:
                if res.returncode != 0:
                    return 2
                replacements: dict[str, bytes] = {}
                for f in sorted(out_dir.rglob("*.class")):
                    rel = f.relative_to(out_dir).as_posix()
                    replacements[rel] = f.read_bytes()
                if replacements:
                    rewrite_jar_canonical(jar, replacements)
                    print(f"REWRITTEN: {jar.name} ({len(replacements)} classes)")

        if args.check and any_pending:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
