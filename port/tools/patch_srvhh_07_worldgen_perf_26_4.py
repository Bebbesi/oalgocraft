#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Slice 7 worldgen,
sync chunk-load, thread-safety, and memory-leak bugs (MC 26.4).

Confirmed bytecode fixes (2 JARs, 6 classes):

1. `Worldgen-Suite-26.4.jar` (4 classes):
   - `dev/worldgen/lithostitched/impl/worldgen/blockpredicate/InStructurePredicate`:
     Replaces off-thread `ServerLevel.getChunk(cx, cz, ChunkStatus.STRUCTURE_REFERENCES)`
     inside `test(...)` -> `lambda$test$0` with a non-creating `WorldGenLevel` helper
     `oalgo$collectRefs(Stream, Map, WorldGenLevel)` that checks `hasChunk(cx, cz)`,
     calls `getChunk(cx, cz, ChunkStatus.STRUCTURE_REFERENCES, false)`, and checks
     null + status before reading `getAllReferences()`. Eliminates off-thread
     `ServerChunkCache` sync chunk-loads / worldgen deadlocks.
   - `dev/worldgen/lithostitched/impl/worldgen/bandlands/Bandlands`:
     Marks `filledBandlands` as `volatile` and wraps `fillBands(RandomSource)`
     lazy initialization in double-checked `synchronized (this)` locking so
     concurrent chunk-gen workers cannot observe a partially populated array.
   - `com/telepathicgrunt/repurposedstructures/utils/GeneralUtils`:
     Replaces `CACHED_HEIGHT` lookup in `getCachedFreeHeight(...)` (which strongly
     retained `ChunkGenerator` in `HeightKey`, omitted `Heightmap.Types` causing
     cross-heightmap cache collisions, and raced `size() >= 2048 -> clear()`) with a
     weak-keyed `MapMaker().weakKeys().makeMap()` outer cache keyed by
     `ChunkGenerator`, lock-free `AtomicReferenceArray` indexed by
     `Heightmap.Types.ordinal()`, and lossless packed `(x, z)` `Long` keys
     (bounded to 2,048 entries per `(generator, type)`).
   - `com/craisinlord/integrated_api/utils/GeneralUtils`:
     Same fix as `repurposedstructures` `GeneralUtils.getCachedFreeHeight(...)`.

2. `Yungs-Suite-26.4.jar` (2 classes):
   - `com/yungnickyoung/minecraft/yungsapi/util/MixinUtils`:
     Adds missing `if (!region.hasChunk(secPos.x(), secPos.z())) return false;`
     guard in `isPositionInTaggedStructure(...)` before `WorldGenRegion.getChunk`.
   - `com/yungnickyoung/minecraft/betterdeserttemples/mixin/ServerPlayerTickMixin`:
     Adds `if (!this.level().isLoaded(pos)) return;` in
     `betterdeserttemples_playerTick(...)` BEFORE calling
     `structureManager().getStructureWithPieceAt(pos, ...)`.

Usage:
    python port/tools/patch_srvhh_07_worldgen_perf_26_4.py --check [mods_dir]
    python port/tools/patch_srvhh_07_worldgen_perf_26_4.py --apply [mods_dir]
    python port/tools/patch_srvhh_07_worldgen_perf_26_4.py --check --worldgen <jar> --yungs <jar>
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

WORLDGEN_JAR_NAME = "Worldgen-Suite-26.4.jar"
YUNGS_JAR_NAME = "Yungs-Suite-26.4.jar"

WORLDGEN_CLASSES = [
    "dev/worldgen/lithostitched/impl/worldgen/blockpredicate/InStructurePredicate.class",
    "dev/worldgen/lithostitched/impl/worldgen/bandlands/Bandlands.class",
    "com/telepathicgrunt/repurposedstructures/utils/GeneralUtils.class",
    "com/craisinlord/integrated_api/utils/GeneralUtils.class",
]

YUNGS_CLASSES = [
    "com/yungnickyoung/minecraft/yungsapi/util/MixinUtils.class",
    "com/yungnickyoung/minecraft/betterdeserttemples/mixin/ServerPlayerTickMixin.class",
]

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSrvhh07WorldgenPerf {
    static final String MARK_IN_STRUCT = "oalgo$collectRefs";
    static final String MARK_HEIGHT_CACHE = "oalgo$heightCache";
    static final String MARK_YUNGS_GUARD = "oalgo$hasChunkChecked";

    static int pending = 0;
    static int already = 0;

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        String target = args[1]; // worldgen | yungs
        Path work = Path.of(args[2]);
        boolean apply = "apply".equals(mode);

        if ("worldgen".equals(target)) {
            process(work, "wg_0.class", "out_wg_0.class", apply, PatchSrvhh07WorldgenPerf::patchInStructurePredicate);
            process(work, "wg_1.class", "out_wg_1.class", apply, PatchSrvhh07WorldgenPerf::patchBandlands);
            process(work, "wg_2.class", "out_wg_2.class", apply, cn -> patchGeneralUtilsHeightCache(
                cn, "com/telepathicgrunt/repurposedstructures/utils/GeneralUtils"));
            process(work, "wg_3.class", "out_wg_3.class", apply, cn -> patchGeneralUtilsHeightCache(
                cn, "com/craisinlord/integrated_api/utils/GeneralUtils"));
        } else if ("yungs".equals(target)) {
            process(work, "yg_0.class", "out_yg_0.class", apply, PatchSrvhh07WorldgenPerf::patchYungsMixinUtils);
            process(work, "yg_1.class", "out_yg_1.class", apply, PatchSrvhh07WorldgenPerf::patchDesertTemplePlayerTick);
        } else {
            throw new IllegalArgumentException("Unknown target: " + target);
        }

        System.out.println("RESULT pending=" + pending + " already=" + already);
    }

    @FunctionalInterface
    interface Patcher {
        // Returns true if modified/pending, false if already patched.
        boolean run(ClassNode cn);
    }

    static void process(Path work, String inName, String outName, boolean apply, Patcher patcher) throws Exception {
        byte[] raw = Files.readAllBytes(work.resolve(inName));
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean needsPatch = patcher.run(cn);
        if (!needsPatch) {
            already++;
            return;
        }
        pending++;
        if (!apply) {
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Structural verification with CheckClassAdapter + BasicVerifier
        ClassNode verifyNode = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(verifyNode, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : verifyNode.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(verifyNode.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + verifyNode.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        Files.write(work.resolve(outName), out);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return f;
        }
        return null;
    }

    // -------------------------------------------------------------------------
    // 1. InStructurePredicate: avoid off-thread ServerLevel.getChunk sync load
    // -------------------------------------------------------------------------
    static boolean patchInStructurePredicate(ClassNode cn) {
        String helperDesc = "(Ljava/util/stream/Stream;Ljava/util/Map;Lnet/minecraft/world/level/WorldGenLevel;)V";
        if (findMethod(cn, MARK_IN_STRUCT, helperDesc) != null) {
            return false;
        }
        MethodNode test = findMethod(cn, "test", "(Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;)Z");
        if (test == null) {
            throw new IllegalStateException("Missing test() in " + cn.name);
        }

        // Find:
        //   ALOAD 7 (map)
        //   ALOAD 4 (serverLevel)
        //   INVOKEDYNAMIC accept
        //   INVOKEINTERFACE java/util/stream/Stream.forEach
        AbstractInsnNode targetStart = null;
        AbstractInsnNode targetEnd = null;
        for (AbstractInsnNode n = test.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                && "java/util/stream/Stream".equals(mi.owner)
                && "forEach".equals(mi.name)
                && "(Ljava/util/function/Consumer;)V".equals(mi.desc)) {
                AbstractInsnNode p1 = prevReal(mi);
                AbstractInsnNode p2 = prevReal(p1);
                AbstractInsnNode p3 = prevReal(p2);
                if (p1 instanceof InvokeDynamicInsnNode indy
                    && "accept".equals(indy.name)
                    && "(Ljava/util/Map;Lnet/minecraft/server/level/ServerLevel;)Ljava/util/function/Consumer;".equals(indy.desc)
                    && p2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 4
                    && p3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == 7) {
                    targetStart = p3;
                    targetEnd = mi;
                    break;
                }
            }
        }
        if (targetStart == null) {
            throw new IllegalStateException("Unexpected Stream.forEach shape in " + cn.name + ".test");
        }

        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 7)); // Map
        repl.add(new VarInsnNode(Opcodes.ALOAD, 3)); // WorldGenLevel
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, MARK_IN_STRUCT, helperDesc, false));
        test.instructions.insertBefore(targetStart, repl);
        AbstractInsnNode cur = targetStart;
        while (true) {
            AbstractInsnNode next = cur.getNext();
            test.instructions.remove(cur);
            if (cur == targetEnd) break;
            cur = next;
        }

        // Add helper method oalgo$collectRefs(Stream, Map, WorldGenLevel)V
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            MARK_IN_STRUCT,
            helperDesc,
            null,
            null
        );
        InsnList il = helper.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();

        // Iterator<ChunkPos> it = stream.iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // while (it.hasNext())
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{
                "java/util/stream/Stream",
                "java/util/Map",
                "net/minecraft/world/level/WorldGenLevel",
                "java/util/Iterator"
            }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));

        // ChunkPos cp = (ChunkPos) it.next();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/ChunkPos"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // int cx = cp.x(); int cz = cp.z();
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "x", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "z", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        // if (!wgl.hasChunk(cx, cz)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "hasChunk", "(II)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

        // ChunkAccess chunk = wgl.getChunk(cx, cz, ChunkStatus.STRUCTURE_REFERENCES, false);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/chunk/status/ChunkStatus", "STRUCTURE_REFERENCES", "Lnet/minecraft/world/level/chunk/status/ChunkStatus;"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "getChunk",
            "(IILnet/minecraft/world/level/chunk/status/ChunkStatus;Z)Lnet/minecraft/world/level/chunk/ChunkAccess;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // if (chunk == null) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));

        // if (!chunk.getHighestGeneratedStatus().isOrAfter(ChunkStatus.STRUCTURE_REFERENCES)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/ChunkAccess",
            "getHighestGeneratedStatus", "()Lnet/minecraft/world/level/chunk/status/ChunkStatus;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/chunk/status/ChunkStatus", "STRUCTURE_REFERENCES", "Lnet/minecraft/world/level/chunk/status/ChunkStatus;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/status/ChunkStatus",
            "isOrAfter", "(Lnet/minecraft/world/level/chunk/status/ChunkStatus;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

        // map.putAll(chunk.getAllReferences());
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/ChunkAccess",
            "getAllReferences", "()Ljava/util/Map;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "putAll", "(Ljava/util/Map;)V", true));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{
                "java/util/stream/Stream",
                "java/util/Map",
                "net/minecraft/world/level/WorldGenLevel",
                "java/util/Iterator"
            }, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        helper.maxStack = 5;
        helper.maxLocals = 8;
        cn.methods.add(helper);
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. Bandlands: volatile filledBandlands + DCL synchronized fillBands
    // -------------------------------------------------------------------------
    static boolean patchBandlands(ClassNode cn) {
        FieldNode f = findField(cn, "filledBandlands");
        if (f == null) throw new IllegalStateException("Missing filledBandlands field in " + cn.name);
        MethodNode m = findMethod(cn, "fillBands", "(Lnet/minecraft/util/RandomSource;)V");
        if (m == null) throw new IllegalStateException("Missing fillBands() in " + cn.name);

        boolean hasMonitor = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.MONITORENTER) {
                hasMonitor = true;
                break;
            }
        }
        if ((f.access & Opcodes.ACC_VOLATILE) != 0 && hasMonitor) {
            return false;
        }

        f.access |= Opcodes.ACC_VOLATILE;
        String desc = m.desc;
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        InsnList il = m.instructions;
        LabelNode lFastRet = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lExitNoInit = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();

        // if (this.filledBandlands != null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "filledBandlands", "[Lnet/minecraft/world/level/block/state/BlockState;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFastRet));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lFastRet);
        il.add(new FrameNode(Opcodes.F_NEW, 2,
            new Object[]{cn.name, "net/minecraft/util/RandomSource"}, 0, new Object[]{}));
        // synchronized (this)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.MONITORENTER));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "filledBandlands", "[Lnet/minecraft/world/level/block/state/BlockState;"));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lExitNoInit));

        // BlockState[] arr = new BlockState[192];
        il.add(new IntInsnNode(Opcodes.SIPUSH, 192));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/world/level/block/state/BlockState"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // Arrays.fill(arr, this.base);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "base", "Lnet/minecraft/world/level/block/state/BlockState;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "fill", "([Ljava/lang/Object;Ljava/lang/Object;)V", false));

        // for (Band band : this.bands) band.fill(arr, random);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "bands", "Ljava/util/List;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{
                cn.name,
                "net/minecraft/util/RandomSource",
                "java/lang/Object",
                "[Lnet/minecraft/world/level/block/state/BlockState;",
                "java/util/Iterator"
            }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoopEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/worldgen/lithostitched/api/worldgen/bandlands/Band"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "dev/worldgen/lithostitched/api/worldgen/bandlands/Band",
            "fill", "([Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/util/RandomSource;)V", true));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lLoopEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{
                cn.name,
                "net/minecraft/util/RandomSource",
                "java/lang/Object",
                "[Lnet/minecraft/world/level/block/state/BlockState;",
                "java/util/Iterator"
            }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "filledBandlands", "[Lnet/minecraft/world/level/block/state/BlockState;"));

        il.add(lExitNoInit);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{cn.name, "net/minecraft/util/RandomSource", "java/lang/Object"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(lTryEnd);
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{cn.name, "net/minecraft/util/RandomSource", "java/lang/Object"},
            1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        LabelNode lCatchEnd = new LabelNode();
        il.add(lCatchEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ATHROW));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatchEnd, lCatch, null));
        m.maxStack = 3;
        m.maxLocals = 6;
        return true;
    }

    // -------------------------------------------------------------------------
    // 3 & 4. RepurposedStructures / IntegratedAPI GeneralUtils.getCachedFreeHeight
    // -------------------------------------------------------------------------
    static boolean patchGeneralUtilsHeightCache(ClassNode cn, String expectedName) {
        if (!expectedName.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class " + cn.name);
        }
        if (findField(cn, MARK_HEIGHT_CACHE) != null) {
            return false;
        }
        MethodNode m = findMethod(cn, "getCachedFreeHeight",
            "(Lnet/minecraft/world/level/chunk/ChunkGenerator;IILnet/minecraft/world/level/levelgen/Heightmap$Types;Lnet/minecraft/world/level/LevelHeightAccessor;Lnet/minecraft/world/level/levelgen/RandomState;)I");
        if (m == null) throw new IllegalStateException("Missing getCachedFreeHeight in " + cn.name);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("Missing <clinit> in " + cn.name);

        // Add private static final ConcurrentMap oalgo$heightCache;
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARK_HEIGHT_CACHE,
            "Ljava/util/concurrent/ConcurrentMap;",
            null,
            null
        ));

        // Initialize in <clinit> before RETURN
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                ret = n;
                break;
            }
        }
        if (ret == null) throw new IllegalStateException("Missing RETURN in <clinit> of " + cn.name);
        InsnList initList = new InsnList();
        initList.add(new TypeInsnNode(Opcodes.NEW, "com/google/common/collect/MapMaker"));
        initList.add(new InsnNode(Opcodes.DUP));
        initList.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/google/common/collect/MapMaker", "<init>", "()V", false));
        initList.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/google/common/collect/MapMaker", "weakKeys", "()Lcom/google/common/collect/MapMaker;", false));
        initList.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/google/common/collect/MapMaker", "makeMap", "()Ljava/util/concurrent/ConcurrentMap;", false));
        initList.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, MARK_HEIGHT_CACHE, "Ljava/util/concurrent/ConcurrentMap;"));
        clinit.instructions.insertBefore(ret, initList);

        // Rewrite getCachedFreeHeight:
        // Params: 0=gen, 1=x, 2=z, 3=type, 4=heightAccessor, 5=randomState
        // Locals: 6=outer, 7=byType (AtomicReferenceArray), 8=prev/ord, 9=ord, 10=bucket, 11=fresh, 12..13=keyLong, 14=keyObj, 15=cached
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        InsnList il = m.instructions;
        LabelNode lHaveArray = new LabelNode();
        LabelNode lHaveBucket = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lNoClear = new LabelNode();

        // ConcurrentMap outer = oalgo$heightCache;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, MARK_HEIGHT_CACHE, "Ljava/util/concurrent/ConcurrentMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // AtomicReferenceArray byType = (AtomicReferenceArray) outer.get(gen);
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/concurrent/ConcurrentMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/atomic/AtomicReferenceArray"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // if (byType == null) { byType = new AtomicReferenceArray(Heightmap.Types.values().length); prev = outer.putIfAbsent(gen, byType); if (prev != null) byType = prev; }
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveArray));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/atomic/AtomicReferenceArray"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/levelgen/Heightmap$Types",
            "values", "()[Lnet/minecraft/world/level/levelgen/Heightmap$Types;", false));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/atomic/AtomicReferenceArray", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/concurrent/ConcurrentMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/atomic/AtomicReferenceArray"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lHaveArray));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lHaveArray);
        il.add(new FrameNode(Opcodes.F_NEW, 8,
            new Object[]{
                "net/minecraft/world/level/chunk/ChunkGenerator",
                Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/world/level/levelgen/Heightmap$Types",
                "net/minecraft/world/level/LevelHeightAccessor",
                "net/minecraft/world/level/levelgen/RandomState",
                "java/util/concurrent/ConcurrentMap",
                "java/util/concurrent/atomic/AtomicReferenceArray"
            }, 0, new Object[]{}));

        // int ord = type.ordinal();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/Heightmap$Types", "ordinal", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        // ConcurrentHashMap bucket = (ConcurrentHashMap) byType.get(ord);
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicReferenceArray", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        // if (bucket == null) { fresh = new ConcurrentHashMap(256); if (byType.compareAndSet(ord, null, fresh)) bucket = fresh; else bucket = (ConcurrentHashMap) byType.get(ord); }
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveBucket));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicReferenceArray",
            "compareAndSet", "(ILjava/lang/Object;Ljava/lang/Object;)Z", false));
        LabelNode lCasFail = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCasFail));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveBucket));

        il.add(lCasFail);
        il.add(new FrameNode(Opcodes.F_NEW, 12,
            new Object[]{
                "net/minecraft/world/level/chunk/ChunkGenerator",
                Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/world/level/levelgen/Heightmap$Types",
                "net/minecraft/world/level/LevelHeightAccessor",
                "net/minecraft/world/level/levelgen/RandomState",
                "java/util/concurrent/ConcurrentMap",
                "java/util/concurrent/atomic/AtomicReferenceArray",
                Opcodes.TOP,
                Opcodes.INTEGER,
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/concurrent/ConcurrentHashMap"
            }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicReferenceArray", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        il.add(lHaveBucket);
        il.add(new FrameNode(Opcodes.F_NEW, 11,
            new Object[]{
                "net/minecraft/world/level/chunk/ChunkGenerator",
                Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/world/level/levelgen/Heightmap$Types",
                "net/minecraft/world/level/LevelHeightAccessor",
                "net/minecraft/world/level/levelgen/RandomState",
                "java/util/concurrent/ConcurrentMap",
                "java/util/concurrent/atomic/AtomicReferenceArray",
                Opcodes.TOP,
                Opcodes.INTEGER,
                "java/util/concurrent/ConcurrentHashMap"
            }, 0, new Object[]{}));

        // Long keyObj = Long.valueOf((((long) x) << 32) | (((long) z) & 0xFFFFFFFFL));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        il.add(new InsnNode(Opcodes.LSHL));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new LdcInsnNode(0xFFFFFFFFL));
        il.add(new InsnNode(Opcodes.LAND));
        il.add(new InsnNode(Opcodes.LOR));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        // Integer cached = (Integer) bucket.get(keyObj);
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));

        // if (cached != null) return cached.intValue();
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Miss: if (bucket.size() >= 2048) bucket.clear();
        il.add(lMiss);
        il.add(new FrameNode(Opcodes.F_NEW, 14,
            new Object[]{
                "net/minecraft/world/level/chunk/ChunkGenerator",
                Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/world/level/levelgen/Heightmap$Types",
                "net/minecraft/world/level/LevelHeightAccessor",
                "net/minecraft/world/level/levelgen/RandomState",
                "java/util/concurrent/ConcurrentMap",
                "java/util/concurrent/atomic/AtomicReferenceArray",
                Opcodes.TOP,
                Opcodes.INTEGER,
                "java/util/concurrent/ConcurrentHashMap",
                Opcodes.TOP,
                "java/lang/Long",
                "java/lang/Integer"
            }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNoClear));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "clear", "()V", false));

        il.add(lNoClear);
        il.add(new FrameNode(Opcodes.F_NEW, 14,
            new Object[]{
                "net/minecraft/world/level/chunk/ChunkGenerator",
                Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/world/level/levelgen/Heightmap$Types",
                "net/minecraft/world/level/LevelHeightAccessor",
                "net/minecraft/world/level/levelgen/RandomState",
                "java/util/concurrent/ConcurrentMap",
                "java/util/concurrent/atomic/AtomicReferenceArray",
                Opcodes.TOP,
                Opcodes.INTEGER,
                "java/util/concurrent/ConcurrentHashMap",
                Opcodes.TOP,
                "java/lang/Long",
                "java/lang/Integer"
            }, 0, new Object[]{}));
        // int val = gen.getFirstFreeHeight(x, z, type, heightAccessor, randomState);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/ChunkGenerator",
            "getFirstFreeHeight",
            "(IILnet/minecraft/world/level/levelgen/Heightmap$Types;Lnet/minecraft/world/level/LevelHeightAccessor;Lnet/minecraft/world/level/levelgen/RandomState;)I",
            false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));

        // bucket.put(keyObj, Integer.valueOf(val));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new InsnNode(Opcodes.IRETURN));

        m.maxStack = 6;
        m.maxLocals = 15;
        return true;
    }

    // -------------------------------------------------------------------------
    // 5. YUNG's API MixinUtils: guard WorldGenRegion.getChunk with hasChunk
    // -------------------------------------------------------------------------
    static boolean patchYungsMixinUtils(ClassNode cn) {
        MethodNode m = findMethod(cn, "isPositionInTaggedStructure",
            "(Lnet/minecraft/server/level/WorldGenRegion;Lnet/minecraft/core/BlockPos;Lnet/minecraft/tags/TagKey;)Z");
        if (m == null) throw new IllegalStateException("Missing isPositionInTaggedStructure in " + cn.name);

        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "net/minecraft/server/level/WorldGenRegion".equals(mi.owner)
                && "hasChunk".equals(mi.name)
                && "(II)Z".equals(mi.desc)) {
                return false;
            }
        }

        // Find ASTORE 4 right after SectionPos.of(BlockPos)
        AbstractInsnNode insertAfter = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "net/minecraft/core/SectionPos".equals(mi.owner)
                && "of".equals(mi.name)
                && "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/SectionPos;".equals(mi.desc)) {
                AbstractInsnNode next = nextReal(mi);
                if (next instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 4) {
                    insertAfter = next;
                    break;
                }
            }
        }
        if (insertAfter == null) {
            throw new IllegalStateException("Unexpected SectionPos.of shape in " + cn.name + ".isPositionInTaggedStructure");
        }

        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/SectionPos", "x", "()I", false));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/SectionPos", "z", "()I", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/WorldGenRegion", "hasChunk", "(II)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{
                "net/minecraft/server/level/WorldGenRegion",
                "net/minecraft/core/BlockPos",
                "net/minecraft/tags/TagKey",
                "net/minecraft/core/Registry",
                "net/minecraft/core/SectionPos"
            }, 0, new Object[]{}));
        m.instructions.insert(insertAfter, guard);
        return true;
    }

    // -------------------------------------------------------------------------
    // 6. BetterDesertTemples ServerPlayerTickMixin: check isLoaded before lookup
    // -------------------------------------------------------------------------
    static boolean patchDesertTemplePlayerTick(ClassNode cn) {
        MethodNode m = findMethod(cn, "betterdeserttemples_playerTick",
            "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (m == null) throw new IllegalStateException("Missing betterdeserttemples_playerTick in " + cn.name);

        // Locate ASTORE 2 after blockPosition() and check whether isLoaded already precedes getStructureWithPieceAt
        AbstractInsnNode blockPosStore = null;
        int isLoadedIdx = -1;
        int structLookupIdx = -1;
        int idx = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext(), idx++) {
            if (n instanceof MethodInsnNode mi) {
                if ("blockPosition".equals(mi.name) && "()Lnet/minecraft/core/BlockPos;".equals(mi.desc)) {
                    AbstractInsnNode next = nextReal(mi);
                    if (next instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2) {
                        blockPosStore = next;
                    }
                } else if ("isLoaded".equals(mi.name) && "(Lnet/minecraft/core/BlockPos;)Z".equals(mi.desc) && isLoadedIdx < 0) {
                    isLoadedIdx = idx;
                } else if ("getStructureWithPieceAt".equals(mi.name) && structLookupIdx < 0) {
                    structLookupIdx = idx;
                }
            }
        }
        if (blockPosStore == null || structLookupIdx < 0) {
            throw new IllegalStateException("Unexpected bytecode shape in " + cn.name + ".betterdeserttemples_playerTick");
        }
        if (isLoadedIdx >= 0 && isLoadedIdx < structLookupIdx) {
            return false;
        }

        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/server/level/ServerLevel;", false));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{
                cn.name,
                "org/spongepowered/asm/mixin/injection/callback/CallbackInfo",
                "net/minecraft/core/BlockPos"
            }, 0, new Object[]{}));
        m.instructions.insert(blockPosStore, guard);
        return true;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }
}
"""


def compile_helper(tmp_dir: Path, asm_jars: list[Path]) -> tuple[Path, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    src = tmp_dir / "PatchSrvhh07WorldgenPerf.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    cp = ";".join(str(p) for p in asm_jars)
    res = subprocess.run([str(javac), "-cp", cp, str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return java, f"{tmp_dir};{cp}"


def run_target(
    jar_path: Path,
    target_key: str,
    prefix: str,
    class_entries: list[str],
    apply_mode: bool,
    java_exe: Path,
    classpath: str,
    tmp_dir: Path,
) -> tuple[int, int, bool]:
    sub = tmp_dir / target_key
    sub.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for i, entry in enumerate(class_entries):
            (sub / f"{prefix}_{i}.class").write_bytes(zf.read(entry))

    cmd = [
        str(java_exe),
        "-Xverify:all",
        "-cp",
        classpath,
        "PatchSrvhh07WorldgenPerf",
        "apply" if apply_mode else "check",
        target_key,
        str(sub),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ASM patcher failed for {jar_path.name}:\n{res.stdout}\n{res.stderr}")

    pending = 0
    already = 0
    for line in res.stdout.splitlines():
        if line.startswith("RESULT "):
            for part in line.split()[1:]:
                k, v = part.split("=", 1)
                if k == "pending":
                    pending = int(v)
                elif k == "already":
                    already = int(v)

    changed = False
    if apply_mode and pending > 0:
        replacements: dict[str, bytes] = {}
        for i, entry in enumerate(class_entries):
            out_file = sub / f"out_{prefix}_{i}.class"
            if out_file.exists():
                replacements[entry] = out_file.read_bytes()
        if replacements:
            before = sha256_file(jar_path)
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
            after = sha256_file(jar_path)
            changed = before != after
            print(f"[APPLIED] {jar_path.name}: {len(replacements)} class(es) updated ({before[:12]} -> {after[:12]})")
    elif not apply_mode:
        state = "ALREADY_PATCHED" if pending == 0 else "NEEDS_PATCH"
        print(f"[CHECK] {jar_path.name}: {state} (pending={pending}, already={already})")
    else:
        print(f"[NOOP] {jar_path.name}: already patched (already={already})")

    return pending, already, changed


def main() -> int:
    parser = argparse.ArgumentParser(description="Slice 7 worldgen/perf ASM JAR patcher (MC 26.4).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether patches are needed.")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically.")
    parser.add_argument("mods_dir", nargs="?", type=Path, help="Mods directory containing target suite JARs.")
    parser.add_argument("--worldgen", type=Path, help=f"Explicit path to {WORLDGEN_JAR_NAME}.")
    parser.add_argument("--yungs", type=Path, help=f"Explicit path to {YUNGS_JAR_NAME}.")
    parser.add_argument("--asm-dir", type=Path, help="Optional directory containing OW2 ASM 9.x JARs.")
    args = parser.parse_args()

    wg_jar = args.worldgen or (args.mods_dir / WORLDGEN_JAR_NAME if args.mods_dir else None)
    yg_jar = args.yungs or (args.mods_dir / YUNGS_JAR_NAME if args.mods_dir else None)
    if wg_jar is None and yg_jar is None:
        parser.error("Provide mods_dir or at least one of --worldgen / --yungs.")

    if args.asm_dir:
        asm_jars = sorted(args.asm_dir.glob("*.jar"))
    else:
        asm_jars = find_asm_jars()
    if not asm_jars:
        raise RuntimeError("No OW2 ASM 9.x JARs found.")

    tmp_dir = Path(tempfile.mkdtemp(prefix="srvhh07_"))
    try:
        java_exe, cp = compile_helper(tmp_dir, asm_jars)
        total_pending = 0
        total_already = 0
        if wg_jar is not None:
            if not wg_jar.exists():
                raise FileNotFoundError(f"Missing {wg_jar}")
            p, a, _ = run_target(wg_jar, "worldgen", "wg", WORLDGEN_CLASSES, args.apply, java_exe, cp, tmp_dir)
            total_pending += p
            total_already += a
        if yg_jar is not None:
            if not yg_jar.exists():
                raise FileNotFoundError(f"Missing {yg_jar}")
            p, a, _ = run_target(yg_jar, "yungs", "yg", YUNGS_CLASSES, args.apply, java_exe, cp, tmp_dir)
            total_pending += p
            total_already += a

        print(f"SUMMARY pending={total_pending} already={total_already}")
        if args.check:
            return 0 if total_pending == 0 else 1
        return 0
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
