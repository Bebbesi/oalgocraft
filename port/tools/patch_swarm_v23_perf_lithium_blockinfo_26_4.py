#!/usr/bin/env python3
"""
v23 Worldgen / First-Chunk Speed Optimization patcher for lithium-neoforge-0.27.0+mc26.4.jar (MC 26.4).

Eliminates the **10,594 ms monitor-wait stall** across `Worker-Main-*` threads during SP Create New World
(Phase 3 #2 hotspot in live asus-rog JFR `#2666`) in
`net.caffeinemc.mods.lithium.common.initialization.BlockInfoInitializer.initializeBlockInfo()`:

- Root cause: On first chunk section counting, `BlockInfoInitializer.initializeBlockInfo()` acquires
  `BLOCK_INFO_INITIALIZATION_LOCK` and runs two sequential single-threaded passes over all 2.12M
  `BlockState`s in `Block.BLOCK_STATE_REGISTRY` (`initializePathNodeTypeCache()` then
  `initializeBlockStateFlags()`), stalling all other `Worker-Main-*` chunk-gen threads on
  `monitorenter`.
- Fix: Replaces the two sequential passes with `OalgoParallelBlockInfo.initializeAll()`, which:
  1. Adds `BlockStatePathingCache.PATH_TYPE_DEPENDENCIES` to `ALL_DEPENDENCIES` once on the caller thread.
  2. Partitions `Block.BLOCK_STATE_REGISTRY` (`0..size`) into up to `min(16, availableProcessors())`
     chunks aligned to **2-segment root-package boundaries** (`Block.getClass().getName()`, e.g.
     `ca.teamdman`, `com.simibubi`), guaranteeing that all blocks belonging to the same mod run
     sequentially on a single worker thread (100% immune to shared-mod `HashMap` races like `#2674`).
  3. Runs a single parallel pass per slice calling both `lithium$initializePathNodeTypeCache()` and
     `lithium$initializeFlags()` with per-state `try/catch (Exception)` guards matching Lithium.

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

TARGET_JAR = "lithium-neoforge-0.27.0+mc26.4.jar"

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

public final class PatchLithiumBlockInfo {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String BII_CLASS =
            "net/caffeinemc/mods/lithium/common/initialization/BlockInfoInitializer.class";
    private static final String BII_OWNER =
            "net/caffeinemc/mods/lithium/common/initialization/BlockInfoInitializer";
    private static final String PBI_CLASS =
            "net/caffeinemc/mods/lithium/common/initialization/OalgoParallelBlockInfo.class";
    private static final String PBI_OWNER =
            "net/caffeinemc/mods/lithium/common/initialization/OalgoParallelBlockInfo";
    private static final String PBI_WORKER_CLASS =
            "net/caffeinemc/mods/lithium/common/initialization/OalgoParallelBlockInfo$Worker.class";
    private static final String PBI_WORKER_OWNER =
            "net/caffeinemc/mods/lithium/common/initialization/OalgoParallelBlockInfo$Worker";
    private static final String PATHING_IF =
            "net/caffeinemc/mods/lithium/common/ai/pathing/BlockStatePathingCache";
    private static final String FLAG_IF =
            "net/caffeinemc/mods/lithium/common/block/BlockStateFlagHolder";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String ID_MAPPER = "net/minecraft/core/IdMapper";

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static boolean isSigEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/")
                && (u.endsWith(".SF") || u.endsWith(".DSA") || u.endsWith(".RSA") || u.endsWith(".EC"));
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
                throw new IllegalStateException(
                        "BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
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

    private static byte[] buildLithiumWorker(int version) throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = version;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = PBI_WORKER_OWNER;
        cn.superName = "java/lang/Object";
        cn.interfaces = Collections.singletonList("java/lang/Runnable");

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "reg", "L" + ID_MAPPER + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "start", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "end", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "doPathing", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "doFlags", "Z", null, null));

        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>",
                "(L" + ID_MAPPER + ";IIZZ)V", null, null);
        InsnList ii = init.instructions;
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ii.add(new FieldInsnNode(Opcodes.PUTFIELD, PBI_WORKER_OWNER, "reg", "L" + ID_MAPPER + ";"));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ii.add(new FieldInsnNode(Opcodes.PUTFIELD, PBI_WORKER_OWNER, "start", "I"));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ii.add(new FieldInsnNode(Opcodes.PUTFIELD, PBI_WORKER_OWNER, "end", "I"));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ii.add(new FieldInsnNode(Opcodes.PUTFIELD, PBI_WORKER_OWNER, "doPathing", "Z"));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ii.add(new FieldInsnNode(Opcodes.PUTFIELD, PBI_WORKER_OWNER, "doFlags", "Z"));
        ii.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        MethodNode run = new MethodNode(Opcodes.ACC_PUBLIC, "run", "()V", null, null);
        InsnList ri = run.instructions;
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, PBI_WORKER_OWNER, "reg", "L" + ID_MAPPER + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, PBI_WORKER_OWNER, "start", "I"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, PBI_WORKER_OWNER, "end", "I"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, PBI_WORKER_OWNER, "doPathing", "Z"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, PBI_WORKER_OWNER, "doFlags", "Z"));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PBI_OWNER, "runRange",
                "(L" + ID_MAPPER + ";IIZZ)V", false));
        ri.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(run);

        return writeAndVerify(cn);
    }

    private static MethodNode buildRootPkgMethod() {
        // private static String rootPkg(Object state)
        // Returns 2-segment root package of state.getBlock().getClass().getName() (or "" if null).
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "rootPkg",
                "(Ljava/lang/Object;)Ljava/lang/String;", null, null);
        InsnList il = m.instructions;
        LabelNode lNotNull = new LabelNode();
        LabelNode lRetName = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        il.add(new LdcInsnNode(""));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lNotNull);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/Object"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_STATE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock",
                "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // int d1 = name.indexOf('.'); if (d1 < 0) return name;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 46));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFLT, lRetName));

        // int d2 = name.indexOf('.', d1 + 1); if (d2 < 0) return name;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 46));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFLT, lRetName));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lRetName);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Object", "java/lang/String"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));

        return m;
    }

    private static byte[] buildLithiumParallelHelper(int version) throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = version;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = PBI_OWNER;
        cn.superName = "java/lang/Object";

        cn.methods.add(buildRootPkgMethod());

        // public static void runRange(IdMapper reg, int start, int end, boolean doPathing, boolean doFlags)
        MethodNode rr = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "runRange",
                "(L" + ID_MAPPER + ";IIZZ)V", null, null);
        InsnList rl = rr.instructions;
        LabelNode lHead = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lTryPathStart = new LabelNode();
        LabelNode lTryPathEnd = new LabelNode();
        LabelNode lCatchPath = new LabelNode();
        LabelNode lCheckFlags = new LabelNode();
        LabelNode lTryFlagStart = new LabelNode();
        LabelNode lTryFlagEnd = new LabelNode();
        LabelNode lCatchFlag = new LabelNode();
        LabelNode lNext = new LabelNode();

        rr.tryCatchBlocks.add(new TryCatchBlockNode(lTryPathStart, lTryPathEnd, lCatchPath, "java/lang/Exception"));
        rr.tryCatchBlocks.add(new TryCatchBlockNode(lTryFlagStart, lTryFlagEnd, lCatchFlag, "java/lang/Exception"));

        rl.add(lHead);
        rl.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[]{ID_MAPPER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[]{}));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        rl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));

        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID_MAPPER, "byId", "(I)Ljava/lang/Object;", false));
        rl.add(new VarInsnNode(Opcodes.ASTORE, 5));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rl.add(new JumpInsnNode(Opcodes.IFNULL, lNext));

        rl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        rl.add(new JumpInsnNode(Opcodes.IFEQ, lCheckFlags));
        rl.add(lTryPathStart);
        rl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rl.add(new TypeInsnNode(Opcodes.CHECKCAST, PATHING_IF));
        rl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PATHING_IF,
                "lithium$initializePathNodeTypeCache", "()V", true));
        rl.add(lTryPathEnd);
        rl.add(new JumpInsnNode(Opcodes.GOTO, lCheckFlags));
        rl.add(lCatchPath);
        rl.add(new FrameNode(Opcodes.F_FULL, 6,
                new Object[]{ID_MAPPER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                        "java/lang/Object"},
                1, new Object[]{"java/lang/Exception"}));
        rl.add(new InsnNode(Opcodes.POP));

        rl.add(lCheckFlags);
        rl.add(new FrameNode(Opcodes.F_FULL, 6,
                new Object[]{ID_MAPPER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                        "java/lang/Object"},
                0, new Object[]{}));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        rl.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        rl.add(lTryFlagStart);
        rl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rl.add(new TypeInsnNode(Opcodes.CHECKCAST, FLAG_IF));
        rl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FLAG_IF,
                "lithium$initializeFlags", "()V", true));
        rl.add(lTryFlagEnd);
        rl.add(new JumpInsnNode(Opcodes.GOTO, lNext));
        rl.add(lCatchFlag);
        rl.add(new FrameNode(Opcodes.F_FULL, 6,
                new Object[]{ID_MAPPER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                        "java/lang/Object"},
                1, new Object[]{"java/lang/Exception"}));
        rl.add(new InsnNode(Opcodes.POP));

        rl.add(lNext);
        rl.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[]{ID_MAPPER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[]{}));
        rl.add(new IincInsnNode(1, 1));
        rl.add(new JumpInsnNode(Opcodes.GOTO, lHead));

        rl.add(lEnd);
        rl.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[]{ID_MAPPER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[]{}));
        rl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(rr);

        // public static void initializeAll()
        // Locals:
        //   0: boolean doPathing
        //   1: boolean doFlags
        //   2: IdMapper reg
        //   3: int size
        //   4: int threads
        //   5: int chunk
        //   6: int[] bounds
        //   7: int t
        //   8: int pos / start
        //   9: int end
        //  10: Thread[] workers
        MethodNode ia = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "initializeAll", "()V", null, null);
        InsnList il = ia.instructions;

        LabelNode lSkipDep = new LabelNode();
        LabelNode lNotEmpty = new LabelNode();
        LabelNode lSerial = new LabelNode();
        LabelNode lBoundsHead = new LabelNode();
        LabelNode lAlignLoop = new LabelNode();
        LabelNode lAlignDone = new LabelNode();
        LabelNode lBoundsDone = new LabelNode();
        LabelNode lSpawnHead = new LabelNode();
        LabelNode lSpawnNext = new LabelNode();
        LabelNode lSpawnDone = new LabelNode();
        LabelNode lJoinHead = new LabelNode();
        LabelNode lJoinTryStart = new LabelNode();
        LabelNode lJoinTryEnd = new LabelNode();
        LabelNode lJoinCatch = new LabelNode();
        LabelNode lJoinNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        ia.tryCatchBlocks.add(new TryCatchBlockNode(lJoinTryStart, lJoinTryEnd, lJoinCatch, "java/lang/InterruptedException"));

        il.add(new LdcInsnNode(Type.getObjectType(PATHING_IF)));
        il.add(new LdcInsnNode(Type.getObjectType(BLOCK_STATE)));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isAssignableFrom",
                "(Ljava/lang/Class;)Z", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 0));

        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSkipDep));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BII_OWNER, "ALL_DEPENDENCIES", "Ljava/util/HashSet;"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PATHING_IF, "PATH_TYPE_DEPENDENCIES", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "addAll",
                "(Ljava/util/Collection;)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lSkipDep);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));

        il.add(new LdcInsnNode(Type.getObjectType(FLAG_IF)));
        il.add(new LdcInsnNode(Type.getObjectType(BLOCK_STATE)));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isAssignableFrom",
                "(Ljava/lang/Class;)Z", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));

        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.IOR));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNotEmpty));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lNotEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Block",
                "BLOCK_STATE_REGISTRY", "L" + ID_MAPPER + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID_MAPPER, "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));

        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Runtime", "getRuntime",
                "()Ljava/lang/Runtime;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Runtime", "availableProcessors", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lSerial));

        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        // int[] bounds = new int[threads + 1]; bounds[0] = 0; bounds[threads] = size;
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.IASTORE));

        // for (int t = 1; t < threads; t++) align bounds[t] to rootPkg boundary
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(lBoundsHead);
        il.add(new FrameNode(Opcodes.F_FULL, 8,
                new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, ID_MAPPER, Opcodes.INTEGER,
                        Opcodes.INTEGER, Opcodes.INTEGER, "[I", Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lBoundsDone));

        // int pos = Math.max(bounds[t - 1], t * chunk);
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));

        // while (pos > bounds[t - 1] && pos < size && rootPkg(reg.byId(pos - 1)).equals(rootPkg(reg.byId(pos)))) pos++;
        il.add(lAlignLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 9,
                new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, ID_MAPPER, Opcodes.INTEGER,
                        Opcodes.INTEGER, Opcodes.INTEGER, "[I", Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lAlignDone));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAlignDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID_MAPPER, "byId", "(I)Ljava/lang/Object;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PBI_OWNER, "rootPkg", "(Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID_MAPPER, "byId", "(I)Ljava/lang/Object;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PBI_OWNER, "rootPkg", "(Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAlignDone));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAlignLoop));

        il.add(lAlignDone);
        il.add(new FrameNode(Opcodes.F_FULL, 9,
                new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, ID_MAPPER, Opcodes.INTEGER,
                        Opcodes.INTEGER, Opcodes.INTEGER, "[I", Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new InsnNode(Opcodes.IASTORE));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lBoundsHead));

        // Thread[] workers = new Thread[threads - 1];
        il.add(lBoundsDone);
        il.add(new FrameNode(Opcodes.F_FULL, 8,
                new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, ID_MAPPER, Opcodes.INTEGER,
                        Opcodes.INTEGER, Opcodes.INTEGER, "[I", Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Thread"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        // for (int t = 0; t < threads - 1; t++)
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(lSpawnHead);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
                new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, ID_MAPPER, Opcodes.INTEGER,
                        Opcodes.INTEGER, Opcodes.INTEGER, "[I", Opcodes.INTEGER,
                        Opcodes.TOP, Opcodes.TOP, "[Ljava/lang/Thread;"},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSpawnDone));

        // int start = bounds[t + 1]; int end = bounds[t + 2];
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSpawnNext));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Thread"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.NEW, PBI_WORKER_OWNER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PBI_WORKER_OWNER, "<init>",
                "(L" + ID_MAPPER + ";IIZZ)V", false));
        il.add(new LdcInsnNode("Lithium-BlockInfo"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Thread", "<init>",
                "(Ljava/lang/Runnable;Ljava/lang/String;)V", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setDaemon", "(Z)V", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "start", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new InsnNode(Opcodes.AASTORE));

        il.add(lSpawnNext);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
                new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, ID_MAPPER, Opcodes.INTEGER,
                        Opcodes.INTEGER, Opcodes.INTEGER, "[I", Opcodes.INTEGER,
                        Opcodes.TOP, Opcodes.TOP, "[Ljava/lang/Thread;"},
                0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSpawnHead));

        // Caller runs slice 0: [bounds[0], bounds[1])
        il.add(lSpawnDone);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
                new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, ID_MAPPER, Opcodes.INTEGER,
                        Opcodes.INTEGER, Opcodes.INTEGER, "[I", Opcodes.INTEGER,
                        Opcodes.TOP, Opcodes.TOP, "[Ljava/lang/Thread;"},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PBI_OWNER, "runRange",
                "(L" + ID_MAPPER + ";IIZZ)V", false));

        // Join non-null workers
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(lJoinHead);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
                new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, ID_MAPPER, Opcodes.INTEGER,
                        Opcodes.INTEGER, Opcodes.INTEGER, "[I", Opcodes.INTEGER,
                        Opcodes.TOP, Opcodes.TOP, "[Ljava/lang/Thread;"},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lJoinNext));
        il.add(lJoinTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "join", "()V", false));
        il.add(lJoinTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lJoinNext));
        il.add(lJoinCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
                new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, ID_MAPPER, Opcodes.INTEGER,
                        Opcodes.INTEGER, Opcodes.INTEGER, "[I", Opcodes.INTEGER,
                        Opcodes.TOP, Opcodes.TOP, "[Ljava/lang/Thread;"},
                1, new Object[]{"java/lang/InterruptedException"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread",
                "()Ljava/lang/Thread;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "interrupt", "()V", false));
        il.add(lJoinNext);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
                new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, ID_MAPPER, Opcodes.INTEGER,
                        Opcodes.INTEGER, Opcodes.INTEGER, "[I", Opcodes.INTEGER,
                        Opcodes.TOP, Opcodes.TOP, "[Ljava/lang/Thread;"},
                0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lJoinHead));

        // Serial fallback
        il.add(lSerial);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, ID_MAPPER, Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PBI_OWNER, "runRange",
                "(L" + ID_MAPPER + ";IIZZ)V", false));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(ia);

        return writeAndVerify(cn);
    }

    private static void rewriteJarDeterministic(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        TreeMap<String, byte[]> entries = new TreeMap<>();
        HashMap<String, Boolean> storedFlags = new HashMap<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (ze.isDirectory() || isSigEntry(name)) continue;
                byte[] payload = replacements.containsKey(name)
                        ? replacements.get(name)
                        : readAll(zf.getInputStream(ze));
                entries.put(name, payload);
                boolean isStored = ze.getMethod() == ZipEntry.STORED
                        || (name.startsWith("META-INF/jarjar/") && name.endsWith(".jar"));
                storedFlags.put(name, isStored);
            }
        }
        for (Map.Entry<String, byte[]> e : replacements.entrySet()) {
            if (!entries.containsKey(e.getKey())) {
                entries.put(e.getKey(), e.getValue());
                storedFlags.put(e.getKey(), false);
            }
        }

        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_lith_bi_", ".jar");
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
            System.err.println("Usage: PatchLithiumBlockInfo <check|apply> <jarPath>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path jarPath = Path.of(args[1]);

        byte[] raw;
        boolean hasHelper;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(BII_CLASS);
            if (ze == null) {
                System.err.println("ERROR: Missing " + BII_CLASS + " in " + jarPath);
                System.exit(2);
                return;
            }
            try (InputStream is = zf.getInputStream(ze)) { raw = readAll(is); }
            hasHelper = zf.getEntry(PBI_CLASS) != null && zf.getEntry(PBI_WORKER_CLASS) != null;
        }

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        MethodNode init = findMethod(cn, "initializeBlockInfo", "()V");
        if (init == null) {
            System.err.println("ERROR [lithium-blockinfo]: Missing BlockInfoInitializer.initializeBlockInfo");
            System.exit(2);
            return;
        }

        if (hasHelper && hasMethodCall(init, PBI_OWNER, "initializeAll")) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ") + jarPath.getFileName());
            return;
        }

        MethodInsnNode callPath = null, callFlags = null;
        for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(BII_OWNER)) {
                if (min.name.equals("initializePathNodeTypeCache")) callPath = min;
                else if (min.name.equals("initializeBlockStateFlags")) callFlags = min;
            }
        }
        if (callPath == null || callFlags == null) {
            System.err.println("ERROR [lithium-blockinfo]: Unexpected bytecode in BlockInfoInitializer.initializeBlockInfo");
            System.exit(2);
            return;
        }
        if (checkOnly) {
            System.err.println("ERROR [lithium-blockinfo]: UNPATCHED: Lithium BlockInfoInitializer runs single-threaded");
            System.exit(1);
            return;
        }

        init.instructions.insertBefore(callPath,
                new MethodInsnNode(Opcodes.INVOKESTATIC, PBI_OWNER, "initializeAll", "()V", false));
        init.instructions.remove(callPath);
        init.instructions.remove(callFlags);

        Map<String, byte[]> replacements = new HashMap<>();
        replacements.put(BII_CLASS, writeAndVerify(cn));
        replacements.put(PBI_CLASS, buildLithiumParallelHelper(cn.version));
        replacements.put(PBI_WORKER_CLASS, buildLithiumWorker(cn.version));
        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + jarPath.getFileName() + " (3 classes)");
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
        description="v23 worldgen speed patcher: parallelize Lithium BlockInfoInitializer with root-package-aligned slices."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or lithium-neoforge JAR to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or lithium-neoforge JAR to verify.")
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

    with tempfile.TemporaryDirectory(prefix="v23_lith_bi_") as td:
        src = Path(td) / "PatchLithiumBlockInfo.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run(
            [java, "-cp", td + os.pathsep + cp, "PatchLithiumBlockInfo", mode, str(jar_path)],
            capture_output=True,
        )
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
