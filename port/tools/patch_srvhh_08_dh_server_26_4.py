#!/usr/bin/env python3
"""Server Deep Bottleneck & Bug Hunt (Slice 8): Distant Horizons & SeedGen patcher.

Deterministic, idempotent --check / --apply OW2 ASM 9.x patcher covering:
  1. DistantHorizons-3.4.1-26.4-fabric-neoforge.jar
     a) com/seibel/distanthorizons/core/sql/repo/AbstractDhRepo.class
        - Applies SQLite WAL/cache/mmap/temp/timeout PRAGMAs in lambda$getConnection$0(Thread)
          (SeedGen's SqliteTuningMixin is skipped on DH 3.4.1, leaving the 1.65 GiB WAL DB
          on SQLite defaults: 2 MiB cache_size, mmap_size=0, disk temp_store, and
          wal_autocheckpoint=1000 / ~4 MiB causing frequent mid-write sync checkpoints):
            PRAGMA cache_size = -32768;       (32 MiB/conn, bounded for multi-thread servers)
            PRAGMA mmap_size = 268435456;     (256 MiB OS-shared virtual mmap)
            PRAGMA temp_store = MEMORY;
            PRAGMA wal_autocheckpoint = 8192; (~32 MiB WAL threshold, 8x fewer stalls)
            PRAGMA busy_timeout = 5000;       (5s backoff under concurrent writers)
          Each PRAGMA is executed inside its own try/catch (SQLException) so read-only
          or edge databases cannot fail connection setup.
        - Adds oalgo$pruneDeadConnections() invoked at entry of lambda$getConnection$0(Thread)
          to remove and close connectionByThread entries for terminated threads (!isAlive()),
          preventing leaked JDBC connections, native caches, and pinned WAL reader snapshots.
     b) com/seibel/distanthorizons/core/sql/repo/FullDataSourceV2Repo.class
        - Rewrites putAllBytes(InputStream, ByteArrayList) (called 8x per loaded DTO and
          14 call sites across the repo) from a 1-byte-at-a-time virtual InputStream.read()
          + ByteArrayList.add(byte) loop starting at capacity 64 into a chunked
          InputStream.read(byte[], 0, len) + ByteArrayList.addElements(size, buf, 0, n)
          loop (buffer sized from available() in [256, 8192], fallback 4096; calls
          ensureCapacity(avail) when available() > 0). Preserves null handling, clear(),
          and EOFException suppression.
     c) com/seibel/distanthorizons/core/level/AbstractDhServerLevel.class
        - Guards shouldDoWorldGen() with oalgo$hasPlayerInLevel() checking
          serverPlayerStateManager.getConnectedPlayers() for any player in
          this.serverLevelWrapper (using ==, matching getTargetPosForGeneration).
          Handles null serverPlayerStateManager safely during constructor startup.
          (SeedGen's IdleDimensionGenMixin only checks DhClientServerLevel, leaving
          dedicated-server DhServerLevel instances generating around (0, 0) when empty;
          PregenManager bypasses shouldDoWorldGen() directly so /dh pregen still works.)
  2. DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar
     a) mobius/seedrenderer/mixin/dh/FullDataUpdatePropagatorV2Mixin.class
        - Gates seedrenderer$widenPropagationLimit behind SeedGenConfig.get().enabled.
     b) mobius/seedrenderer/mixin/dh/RetrievalQueueLimitMixin.class
        - Gates seedrenderer$deepenRetrievalLimit behind SeedGenConfig.get().enabled.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES), explicit
F_FULL FrameNodes, CheckClassAdapter + BasicVerifier verification, ZIP_STORED preservation
(exact size, compressedSize, CRC32), signature stripping, atomic replace, and testzip().

Usage:
  py -B port/tools/patch_srvhh_08_dh_server_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py -B port/tools/patch_srvhh_08_dh_server_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
Exit codes: 0 up-to-date or applied, 1 pending changes (--check), 2 error.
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
SG_JAR = "DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar"
TARGET_JARS = (DH_JAR, SG_JAR)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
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

public final class Srvhh08DhServerPatcher implements Opcodes {
    private static final String DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar";
    private static final String SG_JAR = "DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar";

    // DH types
    private static final String ABS_REPO = "com/seibel/distanthorizons/core/sql/repo/AbstractDhRepo";
    private static final String V2_REPO = "com/seibel/distanthorizons/core/sql/repo/FullDataSourceV2Repo";
    private static final String ABS_SRV_LVL = "com/seibel/distanthorizons/core/level/AbstractDhServerLevel";
    private static final String SPSM = "com/seibel/distanthorizons/core/multiplayer/server/ServerPlayerStateManager";
    private static final String SPS = "com/seibel/distanthorizons/core/multiplayer/server/ServerPlayerState";
    private static final String PLAYER_WRAP = "com/seibel/distanthorizons/core/wrapperInterfaces/misc/IServerPlayerWrapper";
    private static final String LEVEL_WRAP = "com/seibel/distanthorizons/core/wrapperInterfaces/world/IServerLevelWrapper";
    private static final String BAL = "it/unimi/dsi/fastutil/bytes/ByteArrayList";
    private static final String INPUT_STREAM = "java/io/InputStream";
    private static final String EOF_EX = "java/io/EOFException";
    private static final String SQL_STMT = "java/sql/Statement";
    private static final String SQL_CONN = "java/sql/Connection";
    private static final String SQL_EX = "java/sql/SQLException";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String ENUMERATION = "java/util/Enumeration";
    private static final String COLLECTION = "java/util/Collection";
    private static final String ITERATOR = "java/util/Iterator";
    private static final String THREAD = "java/lang/Thread";
    private static final String OBJECT = "java/lang/Object";
    private static final String STRING = "java/lang/String";
    private static final String THROWABLE = "java/lang/Throwable";
    private static final String MATH = "java/lang/Math";

    // SeedGen types
    private static final String SG_CFG = "mobius/seedrenderer/config/SeedGenConfig";
    private static final String SG_PROP_MIXIN = "mobius/seedrenderer/mixin/dh/FullDataUpdatePropagatorV2Mixin";
    private static final String SG_RET_MIXIN = "mobius/seedrenderer/mixin/dh/RetrievalQueueLimitMixin";
    private static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";

    private static final String[] SQLITE_PRAGMAS = new String[] {
        "PRAGMA cache_size = -32768;",
        "PRAGMA mmap_size = 268435456;",
        "PRAGMA temp_store = MEMORY;",
        "PRAGMA wal_autocheckpoint = 8192;",
        "PRAGMA busy_timeout = 5000;"
    };

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: Srvhh08DhServerPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        if (!"apply".equals(mode) && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        int pending = 0;
        int errors = 0;

        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String name = jarPath.getFileName().toString();
            if (DH_JAR.equals(name)) {
                int[] r = processDhJar(jarPath, apply);
                pending += r[0];
                errors += r[1];
            } else if (SG_JAR.equals(name)) {
                int[] r = processSeedGenJar(jarPath, apply);
                pending += r[0];
                errors += r[1];
            }
        }
        if (errors > 0) {
            System.exit(2);
        }
        if (!apply && pending > 0) {
            System.exit(1);
        }
    }

    @FunctionalInterface
    private interface ClassPatcher {
        byte[] apply(byte[] original);
    }

    private static int[] processDhJar(Path jarPath, boolean apply) throws IOException {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        int[] stats = new int[2];
        boolean hasSigs = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            hasSigs = hasSignatures(zf);
            checkOrPatch(zf, DH_JAR, ABS_REPO + ".class", Srvhh08DhServerPatcher::patchAbstractDhRepo, apply, replacements, stats);
            checkOrPatch(zf, DH_JAR, V2_REPO + ".class", Srvhh08DhServerPatcher::patchFullDataSourceV2Repo, apply, replacements, stats);
            checkOrPatch(zf, DH_JAR, ABS_SRV_LVL + ".class", Srvhh08DhServerPatcher::patchAbstractDhServerLevel, apply, replacements, stats);
        }
        if (stats[1] == 0 && apply && (!replacements.isEmpty() || hasSigs)) {
            rewriteJar(jarPath, replacements, hasSigs, ".srvhh08dh.tmp");
            System.out.println("ASM-patched " + DH_JAR + " (" + String.join(", ", replacements.keySet()) + ")");
        }
        return stats;
    }

    private static int[] processSeedGenJar(Path jarPath, boolean apply) throws IOException {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        int[] stats = new int[2];
        boolean hasSigs = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            hasSigs = hasSignatures(zf);
            checkOrPatch(zf, SG_JAR, SG_PROP_MIXIN + ".class", Srvhh08DhServerPatcher::patchSgPropagatorMixin, apply, replacements, stats);
            checkOrPatch(zf, SG_JAR, SG_RET_MIXIN + ".class", Srvhh08DhServerPatcher::patchSgRetrievalMixin, apply, replacements, stats);
        }
        if (stats[1] == 0 && apply && (!replacements.isEmpty() || hasSigs)) {
            rewriteJar(jarPath, replacements, hasSigs, ".srvhh08sg.tmp");
            System.out.println("ASM-patched " + SG_JAR + " (" + String.join(", ", replacements.keySet()) + ")");
        }
        return stats;
    }

    private static void checkOrPatch(
            ZipFile zf,
            String jarName,
            String entryName,
            ClassPatcher patcher,
            boolean apply,
            Map<String, byte[]> replacements,
            int[] stats) throws IOException {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            System.err.println("MISSING_CLASS: " + jarName + " :: " + entryName);
            stats[1]++;
            return;
        }
        byte[] orig = readEntry(zf, ze);
        try {
            byte[] updated = patcher.apply(orig);
            if (updated != null) {
                verifyClass(updated, jarName + " :: " + entryName);
                if (apply) {
                    replacements.put(entryName, updated);
                } else {
                    System.out.println("NEEDS_PATCH: " + jarName + " :: " + entryName);
                    stats[0]++;
                }
            } else {
                if (!apply) {
                    verifyClass(orig, jarName + " :: " + entryName);
                    System.out.println("ALREADY_PATCHED: " + jarName + " :: " + entryName);
                }
            }
        } catch (RuntimeException ex) {
            System.err.println("PATCH_ERROR: " + jarName + " :: " + entryName + " -> " + ex.getMessage());
            ex.printStackTrace(System.err);
            stats[1]++;
        }
    }

    // -------------------------------------------------------------------------
    // 1A. AbstractDhRepo — SQLite WAL/cache/mmap/temp/timeout tuning + dead-thread pruning
    // -------------------------------------------------------------------------
    private static byte[] patchAbstractDhRepo(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        boolean hasTune = findMethod(cn, "oalgo$applySqliteTuning", "(L" + SQL_STMT + ";)V") != null;
        boolean hasPrune = findMethod(cn, "oalgo$pruneDeadConnections", "()V") != null;
        MethodNode mn = requireMethod(cn, "lambda$getConnection$0", "(L" + THREAD + ";)L" + SQL_CONN + ";");

        boolean callTune = hasMethodCall(mn, INVOKESTATIC, ABS_REPO, "oalgo$applySqliteTuning", "(L" + SQL_STMT + ";)V");
        boolean callPrune = hasMethodCall(mn, INVOKESPECIAL, ABS_REPO, "oalgo$pruneDeadConnections", "()V");
        if (hasTune && hasPrune && callTune && callPrune) {
            return null;
        }

        if (!callPrune) {
            InsnList prefix = new InsnList();
            prefix.add(new VarInsnNode(ALOAD, 0));
            prefix.add(new MethodInsnNode(INVOKESPECIAL, ABS_REPO, "oalgo$pruneDeadConnections", "()V", false));
            mn.instructions.insert(prefix);
        }

        if (!callTune) {
            AbstractInsnNode insertAfter = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isMethod(n, INVOKEINTERFACE, SQL_STMT, "execute", "(L" + STRING + ";)Z")) {
                    AbstractInsnNode next = nextReal(n.getNext());
                    if (next != null && next.getOpcode() == POP) {
                        insertAfter = next;
                        break;
                    }
                }
            }
            if (insertAfter == null) {
                throw new IllegalStateException("Could not find Statement.execute(PRAGMA synchronous) + POP in lambda$getConnection$0");
            }
            InsnList hook = new InsnList();
            hook.add(new VarInsnNode(ALOAD, 3));
            hook.add(new MethodInsnNode(INVOKESTATIC, ABS_REPO, "oalgo$applySqliteTuning", "(L" + SQL_STMT + ";)V", false));
            mn.instructions.insert(insertAfter, hook);
        }

        if (!hasTune) {
            MethodNode tune = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$applySqliteTuning",
                "(L" + SQL_STMT + ";)V",
                null,
                null
            );
            InsnList il = tune.instructions;
            for (String pragma : SQLITE_PRAGMAS) {
                LabelNode lStart = new LabelNode();
                LabelNode lEnd = new LabelNode();
                LabelNode lCatch = new LabelNode();
                LabelNode lAfter = new LabelNode();
                il.add(lStart);
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new LdcInsnNode(pragma));
                il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_STMT, "execute", "(L" + STRING + ";)Z", true));
                il.add(new InsnNode(POP));
                il.add(lEnd);
                il.add(new JumpInsnNode(GOTO, lAfter));
                il.add(lCatch);
                il.add(new FrameNode(F_FULL, 1, new Object[] { SQL_STMT }, 1, new Object[] { SQL_EX }));
                il.add(new InsnNode(POP));
                il.add(lAfter);
                il.add(new FrameNode(F_FULL, 1, new Object[] { SQL_STMT }, 0, new Object[0]));
                tune.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, SQL_EX));
            }
            il.add(new InsnNode(RETURN));
            cn.methods.add(tune);
        }

        if (!hasPrune) {
            // Locals: 0=this, 1=curThread, 2=keys, 3=t, 4=conn
            MethodNode prune = new MethodNode(
                ACC_PRIVATE | ACC_SYNTHETIC,
                "oalgo$pruneDeadConnections",
                "()V",
                null,
                null
            );
            InsnList il = prune.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();

            il.add(new MethodInsnNode(INVOKESTATIC, THREAD, "currentThread", "()L" + THREAD + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ABS_REPO, "connectionByThread", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "keys", "()L" + ENUMERATION + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 3, new Object[] { ABS_REPO, THREAD, ENUMERATION }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ENUMERATION, "hasMoreElements", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ENUMERATION, "nextElement", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, THREAD));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lNext));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPEQ, lNext));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD, "isAlive", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lNext));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ABS_REPO, "connectionByThread", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "remove", "(L" + OBJECT + ";)L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, SQL_CONN));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lNext));

            il.add(lTryStart);
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_CONN, "isClosed", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lTryEnd));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_CONN, "close", "()V", true));
            il.add(lTryEnd);
            il.add(new FrameNode(F_FULL, 5, new Object[] { ABS_REPO, THREAD, ENUMERATION, THREAD, SQL_CONN }, 0, new Object[0]));
            il.add(new JumpInsnNode(GOTO, lNext));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 5, new Object[] { ABS_REPO, THREAD, ENUMERATION, THREAD, SQL_CONN }, 1, new Object[] { THROWABLE }));
            il.add(new InsnNode(POP));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, 3, new Object[] { ABS_REPO, THREAD, ENUMERATION }, 0, new Object[0]));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 3, new Object[] { ABS_REPO, THREAD, ENUMERATION }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));

            prune.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, THROWABLE));
            cn.methods.add(prune);
        }

        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // 1B. FullDataSourceV2Repo — buffered chunked putAllBytes (vs 1-byte read())
    // -------------------------------------------------------------------------
    private static byte[] patchFullDataSourceV2Repo(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        MethodNode mn = requireMethod(cn, "putAllBytes", "(L" + INPUT_STREAM + ";L" + BAL + ";)L" + BAL + ";");
        if (hasMethodCall(mn, INVOKEVIRTUAL, BAL, "addElements", "(I[BII)V")) {
            return null;
        }
        if (!hasMethodCall(mn, INVOKEVIRTUAL, INPUT_STREAM, "read", "()I")) {
            throw new IllegalStateException("Unexpected body in FullDataSourceV2Repo.putAllBytes (missing InputStream.read()I)");
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        // Locals: 0=is, 1=out, 2=avail, 3=bufSize, 4=buf, 5=n
        InsnList il = mn.instructions;
        LabelNode lOutReady = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lAllocBuf = new LabelNode();
        LabelNode lBufSizeOk = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatchEof = new LabelNode();
        LabelNode lDone = new LabelNode();

        // if (out == null) out = new ByteArrayList(256); else out.clear();
        LabelNode lClear = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNONNULL, lClear));
        il.add(new TypeInsnNode(NEW, BAL));
        il.add(new InsnNode(DUP));
        il.add(new IntInsnNode(SIPUSH, 256));
        il.add(new MethodInsnNode(INVOKESPECIAL, BAL, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new JumpInsnNode(GOTO, lOutReady));
        il.add(lClear);
        il.add(new FrameNode(F_FULL, 2, new Object[] { INPUT_STREAM, BAL }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BAL, "clear", "()V", false));

        il.add(lOutReady);
        il.add(new FrameNode(F_FULL, 2, new Object[] { INPUT_STREAM, BAL }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lDone));

        il.add(lTryStart);
        // int avail = is.available();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, INPUT_STREAM, "available", "()I", false));
        il.add(new VarInsnNode(ISTORE, 2));
        // if (avail > 0) { out.ensureCapacity(avail); bufSize = Math.min(8192, Math.max(256, avail)); } else bufSize = 4096;
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IFLE, lAllocBuf));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BAL, "ensureCapacity", "(I)V", false));
        il.add(new IntInsnNode(SIPUSH, 8192));
        il.add(new IntInsnNode(SIPUSH, 256));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "max", "(II)I", false));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH, "min", "(II)I", false));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(new JumpInsnNode(GOTO, lBufSizeOk));

        il.add(lAllocBuf);
        il.add(new FrameNode(F_FULL, 3, new Object[] { INPUT_STREAM, BAL, INTEGER }, 0, new Object[0]));
        il.add(new IntInsnNode(SIPUSH, 4096));
        il.add(new VarInsnNode(ISTORE, 3));

        il.add(lBufSizeOk);
        il.add(new FrameNode(F_FULL, 4, new Object[] { INPUT_STREAM, BAL, INTEGER, INTEGER }, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new IntInsnNode(NEWARRAY, T_BYTE));
        il.add(new VarInsnNode(ASTORE, 4));

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, 5, new Object[] { INPUT_STREAM, BAL, INTEGER, INTEGER, "[B" }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, INPUT_STREAM, "read", "([BII)I", false));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IFLT, lTryEnd));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IFEQ, lLoop));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BAL, "size", "()I", false));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BAL, "addElements", "(I[BII)V", false));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lTryEnd);
        il.add(new FrameNode(F_FULL, 5, new Object[] { INPUT_STREAM, BAL, INTEGER, INTEGER, "[B" }, 0, new Object[0]));
        il.add(new JumpInsnNode(GOTO, lDone));

        il.add(lCatchEof);
        il.add(new FrameNode(F_FULL, 2, new Object[] { INPUT_STREAM, BAL }, 1, new Object[] { EOF_EX }));
        il.add(new InsnNode(POP));

        il.add(lDone);
        il.add(new FrameNode(F_FULL, 2, new Object[] { INPUT_STREAM, BAL }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchEof, EOF_EX));
        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // 1C. AbstractDhServerLevel — skip idle empty-dimension worldgen on server
    // -------------------------------------------------------------------------
    private static byte[] patchAbstractDhServerLevel(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        MethodNode mn = requireMethod(cn, "shouldDoWorldGen", "()Z");
        boolean hasHelper = findMethod(cn, "oalgo$hasPlayerInLevel", "()Z") != null;
        boolean hasCall = hasMethodCall(mn, INVOKESPECIAL, ABS_SRV_LVL, "oalgo$hasPlayerInLevel", "()Z");
        if (hasHelper && hasCall) {
            return null;
        }

        if (!hasCall) {
            AbstractInsnNode ret = findLastOpcode(mn, IRETURN);
            if (ret == null) {
                throw new IllegalStateException("Missing IRETURN in AbstractDhServerLevel.shouldDoWorldGen");
            }
            LabelNode lFalse = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new JumpInsnNode(IFEQ, lFalse));
            guard.add(new VarInsnNode(ALOAD, 0));
            guard.add(new MethodInsnNode(INVOKESPECIAL, ABS_SRV_LVL, "oalgo$hasPlayerInLevel", "()Z", false));
            guard.add(new InsnNode(IRETURN));
            guard.add(lFalse);
            guard.add(new FrameNode(F_FULL, 1, new Object[] { ABS_SRV_LVL }, 0, new Object[0]));
            guard.add(new InsnNode(ICONST_0));
            mn.instructions.insertBefore(ret, guard);
        }

        if (!hasHelper) {
            // Locals: 0=this, 1=mgr, 2=it, 3=state, 4=player
            MethodNode helper = new MethodNode(
                ACC_PRIVATE | ACC_SYNTHETIC,
                "oalgo$hasPlayerInLevel",
                "()Z",
                null,
                null
            );
            InsnList il = helper.instructions;
            LabelNode lFalse = new LabelNode();
            LabelNode lLoop = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ABS_SRV_LVL, "serverPlayerStateManager", "L" + SPSM + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lFalse));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SPSM, "getConnectedPlayers", "()L" + COLLECTION + ";", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 3, new Object[] { ABS_SRV_LVL, SPSM, ITERATOR }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lFalse));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, SPS));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lLoop));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SPS, "getServerPlayer", "()L" + PLAYER_WRAP + ";", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lLoop));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, PLAYER_WRAP, "getLevel", "()L" + LEVEL_WRAP + ";", true));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ABS_SRV_LVL, "serverLevelWrapper", "L" + LEVEL_WRAP + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lLoop));

            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lFalse);
            il.add(new FrameNode(F_FULL, 2, new Object[] { ABS_SRV_LVL, SPSM }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            cn.methods.add(helper);
        }

        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // 2A. SeedGen FullDataUpdatePropagatorV2Mixin — gate behind SeedGenConfig.enabled
    // -------------------------------------------------------------------------
    private static byte[] patchSgPropagatorMixin(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        MethodNode mn = requireMethod(cn, "seedrenderer$widenPropagationLimit", "(L" + CIR + ";)V");
        if (hasEnabledGuardAtEntry(mn, RETURN)) {
            return null;
        }
        LabelNode cont = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new MethodInsnNode(INVOKESTATIC, SG_CFG, "get", "()L" + SG_CFG + ";", false));
        prefix.add(new FieldInsnNode(GETFIELD, SG_CFG, "enabled", "Z"));
        prefix.add(new JumpInsnNode(IFNE, cont));
        prefix.add(new InsnNode(RETURN));
        prefix.add(cont);
        prefix.add(new FrameNode(F_FULL, 1, new Object[] { CIR }, 0, new Object[0]));
        mn.instructions.insert(prefix);
        return writeNode(cn);
    }

    // -------------------------------------------------------------------------
    // 2B. SeedGen RetrievalQueueLimitMixin — gate behind SeedGenConfig.enabled
    // -------------------------------------------------------------------------
    private static byte[] patchSgRetrievalMixin(byte[] bytes) {
        ClassNode cn = readNode(bytes);
        MethodNode mn = requireMethod(cn, "seedrenderer$deepenRetrievalLimit", "(I)I");
        if (hasEnabledGuardAtEntry(mn, IRETURN)) {
            return null;
        }
        LabelNode cont = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new MethodInsnNode(INVOKESTATIC, SG_CFG, "get", "()L" + SG_CFG + ";", false));
        prefix.add(new FieldInsnNode(GETFIELD, SG_CFG, "enabled", "Z"));
        prefix.add(new JumpInsnNode(IFNE, cont));
        prefix.add(new VarInsnNode(ILOAD, 0));
        prefix.add(new InsnNode(IRETURN));
        prefix.add(cont);
        prefix.add(new FrameNode(F_FULL, 1, new Object[] { INTEGER }, 0, new Object[0]));
        mn.instructions.insert(prefix);
        return writeNode(cn);
    }

    private static boolean hasEnabledGuardAtEntry(MethodNode mn, int retOpcode) {
        AbstractInsnNode n1 = nextReal(mn.instructions.getFirst());
        if (!(n1 instanceof MethodInsnNode mi)
                || mi.getOpcode() != INVOKESTATIC
                || !SG_CFG.equals(mi.owner)
                || !"get".equals(mi.name)
                || !("()L" + SG_CFG + ";").equals(mi.desc)) {
            return false;
        }
        AbstractInsnNode n2 = nextReal(mi.getNext());
        if (!(n2 instanceof FieldInsnNode fi)
                || fi.getOpcode() != GETFIELD
                || !SG_CFG.equals(fi.owner)
                || !"enabled".equals(fi.name)
                || !"Z".equals(fi.desc)) {
            return false;
        }
        AbstractInsnNode n3 = nextReal(fi.getNext());
        if (!(n3 instanceof JumpInsnNode ji) || ji.getOpcode() != IFNE) {
            return false;
        }
        AbstractInsnNode cur = nextReal(ji.getNext());
        if (retOpcode == IRETURN) {
            if (!(cur instanceof VarInsnNode vi) || vi.getOpcode() != ILOAD || vi.var != 0) {
                return false;
            }
            cur = nextReal(cur.getNext());
        }
        return cur != null && cur.getOpcode() == retOpcode;
    }

    // -------------------------------------------------------------------------
    // Shared ASM & ZIP helpers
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

    private static void verifyClass(byte[] bytes, String label) {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : check.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
                continue;
            }
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + label + " :: " + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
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

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static AbstractInsnNode findLastOpcode(MethodNode mn, int opcode) {
        AbstractInsnNode found = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == opcode) {
                found = n;
            }
        }
        return found;
    }

    private static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == opcode
            && owner.equals(mi.owner)
            && name.equals(mi.name)
            && desc.equals(mi.desc);
    }

    private static boolean hasMethodCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, opcode, owner, name, desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasSignatures(ZipFile zf) {
        Enumeration<? extends ZipEntry> en = zf.entries();
        while (en.hasMoreElements()) {
            if (isSignatureEntry(en.nextElement().getName())) {
                return true;
            }
        }
        return false;
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) {
            return false;
        }
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry entry) throws IOException {
        try (InputStream in = zf.getInputStream(entry);
             ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) >= 0) {
                out.write(buf, 0, n);
            }
            return out.toByteArray();
        }
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8);
        String[] lines = text.split("\\r?\\n", -1);
        StringBuilder sb = new StringBuilder(text.length());
        for (String line : lines) {
            if (DIGEST_LINE.matcher(line).matches()) {
                continue;
            }
            sb.append(line).append("\r\n");
        }
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry in, byte[] data, boolean stored) throws IOException {
        ZipEntry out = new ZipEntry(in.getName());
        if (in.getLastModifiedTime() != null) {
            out.setLastModifiedTime(in.getLastModifiedTime());
        } else {
            out.setTime(in.getTime());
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

    private static void rewriteJar(Path jarPath, Map<String, byte[]> replacements, boolean hasSigs, String tmpSuffix) throws IOException {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + tmpSuffix);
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
                    if (hasSigs && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, in, data, in.getMethod() == ZipEntry.STORED);
                }
            }
            moveReplace(tmp, jarPath);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    private static void moveReplace(Path src, Path dst) throws IOException {
        try {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException ignored) {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
"""


def collect_target_jars(inputs: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    target_set = set(TARGET_JARS)
    for raw in inputs:
        p = Path(raw).resolve()
        if p.is_file() and p.name in target_set:
            if p not in seen:
                seen.add(p)
                found.append(p)
        elif p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    found.append(cand.resolve())
        else:
            sys.stderr.write(f"WARNING: Ignoring missing or non-target path: {raw}\n")
    return found


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Slice 8 DistantHorizons & SeedGen server bottleneck/bug patcher (MC 26.4)."
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if pending")
    mode_group.add_argument("--apply", action="store_true", help="Apply patches idempotently in place")
    parser.add_argument("paths", nargs="+", help="Mods directory or target JAR paths")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9.x jars")
    args = parser.parse_args(argv)

    jars = collect_target_jars(args.paths)
    if not jars:
        sys.stderr.write(f"No target JARs found in: {args.paths}\n")
        return 2

    asm_jars = find_asm_jars(args.asm_dir)
    javac, java = find_java_tools()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    mode = "apply" if args.apply else "check"

    with tempfile.TemporaryDirectory(prefix="srvhh08_dh_") as td:
        work = Path(td)
        src = work / "Srvhh08DhServerPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

        comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True)
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout.decode("utf-8", errors="replace"))
            sys.stderr.write(comp.stderr.decode("utf-8", errors="replace"))
            return 2

        run_cp = str(work) + os.pathsep + cp
        cmd = [java, "-Xverify:all", "-cp", run_cp, "Srvhh08DhServerPatcher", mode] + [str(j) for j in jars]
        res = subprocess.run(cmd, capture_output=True)
        sys.stdout.write(res.stdout.decode("utf-8", errors="replace"))
        sys.stderr.write(res.stderr.decode("utf-8", errors="replace"))
        if res.returncode != 0:
            return res.returncode

    if args.apply:
        for jar in jars:
            verify_zip_integrity(jar)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
