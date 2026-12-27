#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for server performance,
concurrency, chunk-gen race, SimpleBackups, and memory-leak bugs (MC 26.4).

Confirmed bytecode fixes (5 JARs, 18 classes):

1. `Create-Suite-26.4.jar`:
   - `createstructuresarise/config/CreateStructuresAriseServerConfig`:
     Eliminates 189,420x `CSA config read:` Log4j2 debug log spam across 13
     chunk-gen workers (17,757+ in `#6150`, 189k in Run 2 `debug.log`) and caches
     all `ModConfigSpec` lookups (`readBoolean`/`readInt`/`readDouble`/`readString`/
     `readStringList`, `structure`, `effectiveSpacing`, `effectiveSeparation`,
     `brassAgeCompatibility`, `worldgenCompatibility`) in thread-safe
     `ConcurrentHashMap` / `volatile` caches invalidated in `validateLiveConfig`
     (invoked on config load, reload, `/createarise reload`, and config-screen save).
   - `createstructuresarise/compat/BrassAgeCompatibility`:
     Caches `isLoaded()` (`ModList.get().isLoaded(...)` loop previously executed
     for every block in every CSA structure template).
   - `com/george_vi/electroenergetics/simulation/simulator/SimulationTicker`:
     Replaces leaking unsynchronized `Object2ObjectArrayMap<Level, SimulationStats>`
     `allStats` with `Collections.synchronizedMap(new WeakHashMap<>())`, clears
     `allStats` in `stopServer()`, and null-guards `electricalWorkerThread.shutdown()`.
   - `com/george_vi/electroenergetics/content/wire_spool/WireSparkEffectTicker`:
     Replaces static `HashMap<Level, Stack<...>>` maps (`placedConnections`,
     `connectionsToCheck`) with `WeakHashMap` to prevent pinning unloaded levels.
   - `com/george_vi/electroenergetics/events/GameEvents`:
     Moves `BlownFuseTracker.tick()` from per-dimension `serverLevelTickEvent`
     (which ticked 42x per server tick across 42 loaded dimensions, breaking the
     30-second fuse streak window into ~0.7s) to once-per-tick `serverTickEvent`.
   - `dev/eriksonn/aeronautics/api/levitite_blend_crystallization/LevititeCrystallizerManager`:
     Replaces static `HashMap<LevelAccessor, List<...>>` maps (`tickers`,
     `queuedTickers`) with `WeakHashMap` so unloaded dimensions and dynamic
     Sable sublevels are not retained until full server shutdown.

2. `Worldgen-Suite-26.4.jar`:
   - `com/supermartijn642/formations/structure/processors/BedColorProcessor`:
     Replaces shared static `LegacyRandomSource` (`RANDOM.setSeed` + `nextInt`)
     in `processBlock(...)` with local `RandomSource.create(headPos.asLong())`,
     fixing multithreaded chunk-gen `ThreadingDetector` crashes and bed half
     color mismatch races.
   - `dev/worldgen/lithostitched/impl/worldgen/structure/StructureAttributeHandler`:
     Replaces broken shared static `delay` counter (decremented 42x per tick
     across 42 loaded dimensions, allocating `RegistryOps` on empty dimensions
     and starving 4/5 of dimensions when dim count is a multiple of 5) with an
     early `level.players().isEmpty()` guard and per-level `getGameTime() % 5L == 0`.

3. `PerfUtils-Suite-26.4.jar` (SimpleBackups):
   - `de/melanx/simplebackups/BackupThread` & `de/melanx/simplebackups/merging/MergerBase`:
     Adds `AtomicBoolean oalgo$xhbhRunning` mutual exclusion preventing overlapping
     auto/manual `BackupThread` runs (and mutual exclusion with `MergerBase` merges)
     that previously raced `BackupChainManager.chains` and overwrote identical
     incremental filenames (`0001.zip`). Always clears flag in `try/finally`.
   - `de/melanx/simplebackups/BackupChainManager` & `de/melanx/simplebackups/BackupChain`:
     Replaces `BackupChainManager.INSTANCES` `HashMap` with `ConcurrentHashMap` and
     synchronizes `BackupChainManager` chain-list and `BackupChain` children-list
     accessors/mutators across `BackupThread` and server command threads.
   - `de/melanx/simplebackups/merging/MergerBase$MergingThread`:
     Marshals `sendFailure` / `sendSuccess` command feedback from the background
     `MergingThread` onto the server thread via `server.execute(...)`.
   - `de/melanx/simplebackups/EventListener`:
     Fixes `checkForTickCounterConfigUpdate` to persist the converted `lastTimeSaved`
     via `data.updateSaveTime(lastTimeSaved)` (previously computed, logged, and
     discarded, permanently freezing auto-backups when toggling `useTickCounter`).
   - `de/melanx/simplebackups/compression/CompressionBase`:
     Guards `server.executeBlocking(...)` in `makeBackup` with `server.isRunning()`
     to prevent a shutdown hang if `/stop` triggers during backup startup.

4. `Compass-Suite-26.4.jar`:
   - `com/chaosthedude/naturescompass/worker/BiomeSearchWorker`:
     Caches `NoiseBiomeResolver` and resolved target `Biome` on the worker
     instance instead of calling `createUncachedResolver(...)` and 3x
     `registryAccess().lookup(Registries.BIOME)` + 5x `Optional` allocations on
     every `(x, y, z)` sample inside `doWork()` and `checkConnections()` on the
     server tick thread.

5. `Moogs-Suite-26.4.jar`:
   - `com/finndog/moogs_structures/utils/AsyncLocator` & `AsyncLocator$1`:
     Marks `LOCATING_EXECUTOR_SERVICE` `volatile`, synchronizes setup/shutdown,
     uses `shutdownNow()` and nulls the executor on stop, lazily re-initializes
     on submit (preventing NPE/`RejectedExecutionException`), catches worker
     `Throwable`s to call `completeExceptionally(t)`, and marks worker threads
     as daemon (`setDaemon(true)`) so JVM shutdown cannot hang.

Usage:
  py -B port/tools/patch_xhbh_perf_server_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py -B port/tools/patch_xhbh_perf_server_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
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
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

JAR_SPEC: dict[str, list[tuple[str, str]]] = {
    "Create-Suite-26.4.jar": [
        ("csa_config", "createstructuresarise/config/CreateStructuresAriseServerConfig.class"),
        ("csa_brass", "createstructuresarise/compat/BrassAgeCompatibility.class"),
        ("cee_sim", "com/george_vi/electroenergetics/simulation/simulator/SimulationTicker.class"),
        ("cee_spark", "com/george_vi/electroenergetics/content/wire_spool/WireSparkEffectTicker.class"),
        ("cee_events", "com/george_vi/electroenergetics/events/GameEvents.class"),
        ("aero_levitite", "dev/eriksonn/aeronautics/api/levitite_blend_crystallization/LevititeCrystallizerManager.class"),
    ],
    "Worldgen-Suite-26.4.jar": [
        ("formations_bed", "com/supermartijn642/formations/structure/processors/BedColorProcessor.class"),
        ("litho_attr", "dev/worldgen/lithostitched/impl/worldgen/structure/StructureAttributeHandler.class"),
    ],
    "PerfUtils-Suite-26.4.jar": [
        ("sb_thread", "de/melanx/simplebackups/BackupThread.class"),
        ("sb_merger_base", "de/melanx/simplebackups/merging/MergerBase.class"),
        ("sb_merger_thread", "de/melanx/simplebackups/merging/MergerBase$MergingThread.class"),
        ("sb_chain_mgr", "de/melanx/simplebackups/BackupChainManager.class"),
        ("sb_chain", "de/melanx/simplebackups/BackupChain.class"),
        ("sb_events", "de/melanx/simplebackups/EventListener.class"),
        ("sb_compress", "de/melanx/simplebackups/compression/CompressionBase.class"),
    ],
    "Compass-Suite-26.4.jar": [
        ("compass_biome", "com/chaosthedude/naturescompass/worker/BiomeSearchWorker.class"),
    ],
    "Moogs-Suite-26.4.jar": [
        ("moogs_locator", "com/finndog/moogs_structures/utils/AsyncLocator.class"),
        ("moogs_locator_tf", "com/finndog/moogs_structures/utils/AsyncLocator$1.class"),
    ],
}

JAVA_SRC = r"""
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

public final class PatchXhbhPerfServer {

    static final Handle LAMBDA_METAFACTORY = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                + "Ljava/lang/invoke/CallSite;",
            false);

    static ClassNode readClass(Path p, String expectedName) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        if (!expectedName.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name + " (expected " + expectedName + ")");
        }
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return m;
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return f;
        }
        return null;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return m;
    }

    static void verifyClass(byte[] bytes) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : check.methods) {
            analyzer.analyze(check.name, m);
        }
    }

    static void writeAndVerify(ClassNode cn, Path outPath) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        Files.write(outPath, out);
    }

    static void insertBeforeAllReturns(MethodNode m, InsnListSupplier supplier) {
        int count = 0;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                m.instructions.insertBefore(insn, supplier.get());
                count++;
            }
        }
        if (count == 0) {
            throw new IllegalStateException("No RETURN found in " + m.name + m.desc);
        }
    }

    @FunctionalInterface
    interface InsnListSupplier {
        InsnList get();
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n != null ? n.getNext() : null;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    static int replaceNewMapInit(MethodNode clinit, String oldType, String helperOwner, String helperName) {
        int replaced = 0;
        for (AbstractInsnNode insn : clinit.instructions.toArray()) {
            if (insn instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.NEW
                    && oldType.equals(ti.desc)) {
                AbstractInsnNode dup = nextReal(ti);
                AbstractInsnNode init = nextReal(dup);
                if (dup != null && dup.getOpcode() == Opcodes.DUP
                        && init instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && oldType.equals(mi.owner)
                        && "<init>".equals(mi.name)
                        && "()V".equals(mi.desc)) {
                    clinit.instructions.set(ti, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, helperOwner, helperName, "()Ljava/util/Map;", false));
                    clinit.instructions.remove(dup);
                    clinit.instructions.remove(init);
                    replaced++;
                }
            }
        }
        return replaced;
    }

    static MethodNode buildNewMapHelper(String name, String mapInternalName, boolean syncWrap) {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                name, "()Ljava/util/Map;", null, null);
        InsnList il = m.instructions;
        il.add(new TypeInsnNode(Opcodes.NEW, mapInternalName));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, mapInternalName, "<init>", "()V", false));
        if (syncWrap) {
            il.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap",
                    "(Ljava/util/Map;)Ljava/util/Map;", false));
        }
        il.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    // =========================================================================
    // 1A. CreateStructuresAriseServerConfig (P2 PERF #6150: 189k debug spam + uncached config reads)
    // =========================================================================
    static int patchCsaConfig(Path inPath, Path outPath) throws Exception {
        final String CLS = "createstructuresarise/config/CreateStructuresAriseServerConfig";
        final String CHM = "java/util/concurrent/ConcurrentHashMap";
        final String CHM_DESC = "L" + CHM + ";";
        final String ID = "net/minecraft/resources/Identifier";
        final String STRUCT_CFG = CLS + "$StructureConfig";
        final String BRASS_CFG = CLS + "$BrassAgeCompatibilityConfig";
        final String WG_CFG = CLS + "$WorldgenCompatibilityConfig";
        final String BOOL_VAL = "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue";
        final String INT_VAL = "net/neoforged/neoforge/common/ModConfigSpec$IntValue";
        final String DBL_VAL = "net/neoforged/neoforge/common/ModConfigSpec$DoubleValue";
        final String CFG_VAL = "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue";

        final String F_SCALAR = "oalgo$xhbhScalarCache";
        final String F_STRUCT = "oalgo$xhbhStructureCache";
        final String F_SPACE = "oalgo$xhbhSpacingCache";
        final String F_SEP = "oalgo$xhbhSeparationCache";
        final String F_BRASS = "oalgo$xhbhBrassAgeCache";
        final String F_WG = "oalgo$xhbhWorldgenCache";
        final String M_CLEAR = "oalgo$xhbhClearCaches";

        ClassNode cn = readClass(inPath, CLS);
        if (findField(cn, F_SCALAR) != null) {
            return 0;
        }

        // Add cache fields
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                F_SCALAR, CHM_DESC, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                F_STRUCT, CHM_DESC, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                F_SPACE, CHM_DESC, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                F_SEP, CHM_DESC, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                F_BRASS, "L" + BRASS_CFG + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                F_WG, "L" + WG_CFG + ";", null, null));

        // Initialize ConcurrentHashMaps in <clinit>
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        insertBeforeAllReturns(clinit, () -> {
            InsnList il = new InsnList();
            for (String f : new String[] { F_SCALAR, F_STRUCT, F_SPACE, F_SEP }) {
                il.add(new TypeInsnNode(Opcodes.NEW, CHM));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
                il.add(new FieldInsnNode(Opcodes.PUTSTATIC, CLS, f, CHM_DESC));
            }
            return il;
        });

        // Build oalgo$xhbhClearCaches()
        MethodNode clearMethod = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                M_CLEAR, "()V", null, null);
        {
            InsnList il = clearMethod.instructions;
            for (String f : new String[] { F_SCALAR, F_STRUCT, F_SPACE, F_SEP }) {
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, f, CHM_DESC));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "clear", "()V", false));
            }
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, CLS, F_BRASS, "L" + BRASS_CFG + ";"));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, CLS, F_WG, "L" + WG_CFG + ";"));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(clearMethod);

        // Call oalgo$xhbhClearCaches() at start of validateLiveConfig(String, Path)
        MethodNode validate = requireMethod(cn, "validateLiveConfig", "(Ljava/lang/String;Ljava/nio/file/Path;)V");
        validate.instructions.insert(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, M_CLEAR, "()V", false));

        // Rewrite readBoolean(String, BooleanValue)Z (remove debug log + cache in oalgo$xhbhScalarCache)
        {
            MethodNode m = requireMethod(cn, "readBoolean", "(Ljava/lang/String;L" + BOOL_VAL + ";)Z");
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            InsnList il = m.instructions;
            LabelNode lMiss = new LabelNode();
            LabelNode lSkipPut = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SCALAR, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { "java/lang/String", BOOL_VAL, "java/lang/Object" }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOOL_VAL, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSkipPut));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SCALAR, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lSkipPut);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] { "java/lang/String", BOOL_VAL, "java/lang/Object", "java/lang/Boolean" }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        // Rewrite readInt(String, IntValue)I
        {
            MethodNode m = requireMethod(cn, "readInt", "(Ljava/lang/String;L" + INT_VAL + ";)I");
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            InsnList il = m.instructions;
            LabelNode lMiss = new LabelNode();
            LabelNode lSkipPut = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SCALAR, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { "java/lang/String", INT_VAL, "java/lang/Object" }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INT_VAL, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSkipPut));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SCALAR, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lSkipPut);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] { "java/lang/String", INT_VAL, "java/lang/Object", "java/lang/Integer" }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        // Rewrite readDouble(String, DoubleValue)D
        {
            MethodNode m = requireMethod(cn, "readDouble", "(Ljava/lang/String;L" + DBL_VAL + ";)D");
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            InsnList il = m.instructions;
            LabelNode lMiss = new LabelNode();
            LabelNode lSkipPut = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SCALAR, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
            il.add(new InsnNode(Opcodes.DRETURN));
            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { "java/lang/String", DBL_VAL, "java/lang/Object" }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DBL_VAL, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSkipPut));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SCALAR, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lSkipPut);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] { "java/lang/String", DBL_VAL, "java/lang/Object", "java/lang/Double" }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
            il.add(new InsnNode(Opcodes.DRETURN));
        }

        // Rewrite readString(String, ConfigValue)String
        {
            MethodNode m = requireMethod(cn, "readString", "(Ljava/lang/String;L" + CFG_VAL + ";)Ljava/lang/String;");
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            InsnList il = m.instructions;
            LabelNode lMiss = new LabelNode();
            LabelNode lSkipPut = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SCALAR, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { "java/lang/String", CFG_VAL, "java/lang/Object" }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CFG_VAL, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSkipPut));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SCALAR, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lSkipPut);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] { "java/lang/String", CFG_VAL, "java/lang/Object", "java/lang/String" }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // Strip debug log from readStringList and wrap with oalgo$xhbhScalarCache
        {
            String desc = "(Ljava/lang/String;L" + CFG_VAL + ";)Ljava/util/List;";
            MethodNode impl = requireMethod(cn, "readStringList", desc);
            int stripped = 0;
            for (AbstractInsnNode insn : impl.instructions.toArray()) {
                if (insn instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && "createstructuresarise/CreateStructuresAriseMod".equals(fi.owner)
                        && "LOGGER".equals(fi.name)) {
                    AbstractInsnNode n1 = nextReal(fi);
                    AbstractInsnNode n2 = nextReal(n1);
                    AbstractInsnNode n3 = nextReal(n2);
                    AbstractInsnNode n4 = nextReal(n3);
                    if (n1 instanceof LdcInsnNode ldc && "CSA config read: {} = {}".equals(ldc.cst)
                            && n2 instanceof VarInsnNode && n2.getOpcode() == Opcodes.ALOAD
                            && n3 instanceof VarInsnNode && n3.getOpcode() == Opcodes.ALOAD
                            && n4 instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                            && "debug".equals(mi.name)) {
                        impl.instructions.remove(fi);
                        impl.instructions.remove(n1);
                        impl.instructions.remove(n2);
                        impl.instructions.remove(n3);
                        impl.instructions.remove(n4);
                        stripped++;
                    }
                }
            }
            if (stripped != 1) {
                throw new IllegalStateException("Expected 1 debug log in readStringList, stripped " + stripped);
            }
            impl.name = "oalgo$xhbhReadStringListImpl";
            impl.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

            MethodNode wrap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "readStringList", desc, null, null);
            InsnList il = wrap.instructions;
            LabelNode lMiss = new LabelNode();
            LabelNode lSkipPut = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SCALAR, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { "java/lang/String", CFG_VAL, "java/lang/Object" }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, impl.name, desc, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSkipPut));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SCALAR, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lSkipPut);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] { "java/lang/String", CFG_VAL, "java/lang/Object", "java/util/List" }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(wrap);
        }

        // Wrap structure(Identifier)StructureConfig with oalgo$xhbhStructureCache
        {
            String desc = "(L" + ID + ";)L" + STRUCT_CFG + ";";
            MethodNode impl = requireMethod(cn, "structure", desc);
            impl.name = "oalgo$xhbhStructureImpl";
            impl.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

            MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "structure", desc, null, null);
            InsnList il = wrap.instructions;
            LabelNode lMiss = new LabelNode();
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_STRUCT, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, STRUCT_CFG));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { ID }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, impl.name, desc, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_STRUCT, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { ID, Opcodes.TOP, STRUCT_CFG }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(wrap);
        }

        // Wrap effectiveSpacing(Identifier, int, int)I with oalgo$xhbhSpacingCache (only caches keys in STRUCTURE_VALUES)
        {
            String desc = "(L" + ID + ";II)I";
            MethodNode impl = requireMethod(cn, "effectiveSpacing", desc);
            impl.name = "oalgo$xhbhEffectiveSpacingImpl";
            impl.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

            MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "effectiveSpacing", desc, null, null);
            InsnList il = wrap.instructions;
            LabelNode lMiss = new LabelNode();
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SPACE, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { ID, Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, impl.name, desc, false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, "STRUCTURE_VALUES", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SPACE, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[] { ID, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(wrap);
        }

        // Wrap effectiveSeparation(Identifier, int)I with oalgo$xhbhSeparationCache
        {
            String desc = "(L" + ID + ";I)I";
            MethodNode impl = requireMethod(cn, "effectiveSeparation", desc);
            impl.name = "oalgo$xhbhEffectiveSeparationImpl";
            impl.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

            MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "effectiveSeparation", desc, null, null);
            InsnList il = wrap.instructions;
            LabelNode lMiss = new LabelNode();
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SEP, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { ID, Opcodes.INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, impl.name, desc, false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, "STRUCTURE_VALUES", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_SEP, CHM_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] { ID, Opcodes.INTEGER, Opcodes.TOP, Opcodes.INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(wrap);
        }

        // Wrap brassAgeCompatibility() with volatile field cache
        {
            String desc = "()L" + BRASS_CFG + ";";
            MethodNode impl = requireMethod(cn, "brassAgeCompatibility", desc);
            impl.name = "oalgo$xhbhBrassAgeImpl";
            impl.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

            MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "brassAgeCompatibility", desc, null, null);
            InsnList il = wrap.instructions;
            LabelNode lMiss = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_BRASS, "L" + BRASS_CFG + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[] {}, 0, new Object[] {}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, impl.name, desc, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, CLS, F_BRASS, "L" + BRASS_CFG + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(wrap);
        }

        // Wrap worldgenCompatibility() with volatile field cache
        {
            String desc = "()L" + WG_CFG + ";";
            MethodNode impl = requireMethod(cn, "worldgenCompatibility", desc);
            impl.name = "oalgo$xhbhWorldgenImpl";
            impl.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

            MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "worldgenCompatibility", desc, null, null);
            InsnList il = wrap.instructions;
            LabelNode lMiss = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_WG, "L" + WG_CFG + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[] {}, 0, new Object[] {}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, impl.name, desc, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, CLS, F_WG, "L" + WG_CFG + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(wrap);
        }

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 1B. BrassAgeCompatibility (cache isLoaded() across per-block worldgen calls)
    // =========================================================================
    static int patchCsaBrass(Path inPath, Path outPath) throws Exception {
        final String CLS = "createstructuresarise/compat/BrassAgeCompatibility";
        final String FIELD = "oalgo$xhbhLoadedCache";
        ClassNode cn = readClass(inPath, CLS);
        if (findField(cn, FIELD) != null) {
            return 0;
        }
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                FIELD, "I", null, null));

        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        insertBeforeAllReturns(clinit, () -> {
            InsnList il = new InsnList();
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, CLS, FIELD, "I"));
            return il;
        });

        MethodNode impl = requireMethod(cn, "isLoaded", "()Z");
        impl.name = "oalgo$xhbhIsLoadedImpl";
        impl.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isLoaded", "()Z", null, null);
        InsnList il = wrap.instructions;
        LabelNode lCompute = new LabelNode();
        LabelNode lFalse = new LabelNode();
        LabelNode lStoreFalse = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, FIELD, "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFLT, lCompute));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { Opcodes.INTEGER }, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lCompute);
        il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[] {}, 0, new Object[] {}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, impl.name, "()Z", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lStoreFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, CLS, FIELD, "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lStoreFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { Opcodes.TOP, Opcodes.INTEGER }, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, CLS, FIELD, "I"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(wrap);

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 1C. ElectroEnergetics SimulationTicker (ServerLevel leak in allStats + stopServer NPE)
    // =========================================================================
    static int patchCeeSim(Path inPath, Path outPath) throws Exception {
        final String CLS = "com/george_vi/electroenergetics/simulation/simulator/SimulationTicker";
        final String WORKER = "com/george_vi/electroenergetics/simulation/util/WorkerThread";
        final String HELPER = "oalgo$xhbhInitAllStats";
        ClassNode cn = readClass(inPath, CLS);
        if (findMethod(cn, HELPER, "()Ljava/util/Map;") != null) {
            return 0;
        }
        cn.methods.add(buildNewMapHelper(HELPER, "java/util/WeakHashMap", true));

        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        int replaced = replaceNewMapInit(clinit, "it/unimi/dsi/fastutil/objects/Object2ObjectArrayMap", CLS, HELPER);
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 Object2ObjectArrayMap init in SimulationTicker.<clinit>, found " + replaced);
        }

        MethodNode stop = requireMethod(cn, "stopServer", "()V");
        stop.instructions.clear();
        stop.tryCatchBlocks.clear();
        stop.localVariables = null;
        InsnList il = stop.instructions;
        LabelNode lAfterWorker = new LabelNode();
        LabelNode lDone = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, "electricalWorkerThread", "L" + WORKER + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, CLS, "electricalWorkerThread", "L" + WORKER + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterWorker));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WORKER, "shutdown", "()V", false));
        il.add(lAfterWorker);
        il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[] {}, 0, new Object[] {}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, "allStats", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[] {}, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.RETURN));

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 1D. ElectroEnergetics WireSparkEffectTicker (HashMap<Level, ...> -> WeakHashMap)
    // =========================================================================
    static int patchCeeSpark(Path inPath, Path outPath) throws Exception {
        final String CLS = "com/george_vi/electroenergetics/content/wire_spool/WireSparkEffectTicker";
        final String HELPER = "oalgo$xhbhNewWeakMap";
        ClassNode cn = readClass(inPath, CLS);
        if (findMethod(cn, HELPER, "()Ljava/util/Map;") != null) {
            return 0;
        }
        cn.methods.add(buildNewMapHelper(HELPER, "java/util/WeakHashMap", false));
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        int replaced = replaceNewMapInit(clinit, "java/util/HashMap", CLS, HELPER);
        if (replaced != 2) {
            throw new IllegalStateException("Expected 2 HashMap inits in WireSparkEffectTicker.<clinit>, found " + replaced);
        }
        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 1E. ElectroEnergetics GameEvents (BlownFuseTracker.tick 42x/tick -> 1x/tick)
    // =========================================================================
    static int patchCeeEvents(Path inPath, Path outPath) throws Exception {
        final String CLS = "com/george_vi/electroenergetics/events/GameEvents";
        final String FUSE = "com/george_vi/electroenergetics/content/fuse/BlownFuseTracker";
        final String HELPER = "oalgo$xhbhTickFuses";
        ClassNode cn = readClass(inPath, CLS);
        if (findMethod(cn, HELPER, "()V") != null) {
            return 0;
        }
        MethodNode lvlTick = requireMethod(cn, "serverLevelTickEvent",
                "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Post;)V");
        int removed = 0;
        for (AbstractInsnNode insn : lvlTick.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && FUSE.equals(mi.owner)
                    && "tick".equals(mi.name)
                    && "()V".equals(mi.desc)) {
                lvlTick.instructions.set(mi, new InsnNode(Opcodes.NOP));
                removed++;
            }
        }
        if (removed != 1) {
            throw new IllegalStateException("Expected 1 BlownFuseTracker.tick() in serverLevelTickEvent, found " + removed);
        }

        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                HELPER, "()V", null, null);
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FUSE, "tick", "()V", false));
        helper.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        MethodNode srvTick = requireMethod(cn, "serverTickEvent",
                "(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Post;)V");
        insertBeforeAllReturns(srvTick, () -> {
            InsnList il = new InsnList();
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, HELPER, "()V", false));
            return il;
        });

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 1F. Aeronautics LevititeCrystallizerManager (HashMap<LevelAccessor, ...> -> WeakHashMap)
    // =========================================================================
    static int patchAeroLevitite(Path inPath, Path outPath) throws Exception {
        final String CLS = "dev/eriksonn/aeronautics/api/levitite_blend_crystallization/LevititeCrystallizerManager";
        final String HELPER = "oalgo$xhbhNewWeakMap";
        ClassNode cn = readClass(inPath, CLS);
        if (findMethod(cn, HELPER, "()Ljava/util/Map;") != null) {
            return 0;
        }
        cn.methods.add(buildNewMapHelper(HELPER, "java/util/WeakHashMap", false));
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        int replaced = replaceNewMapInit(clinit, "java/util/HashMap", CLS, HELPER);
        if (replaced != 2) {
            throw new IllegalStateException("Expected 2 HashMap inits in LevititeCrystallizerManager.<clinit>, found " + replaced);
        }
        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 2A. Formations BedColorProcessor (shared static LegacyRandomSource chunk-gen crash)
    // =========================================================================
    static int patchFormationsBed(Path inPath, Path outPath) throws Exception {
        final String CLS = "com/supermartijn642/formations/structure/processors/BedColorProcessor";
        final String HELPER = "oalgo$xhbhPickBedColorIndex";
        final String HELPER_DESC = "(Lnet/minecraft/core/BlockPos;I)I";
        final String RAND = "net/minecraft/util/RandomSource";
        ClassNode cn = readClass(inPath, CLS);
        if (findMethod(cn, HELPER, HELPER_DESC) != null) {
            return 0;
        }

        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                HELPER, HELPER_DESC, null, null);
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "asLong", "()J", false));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RAND, "create", "(J)L" + RAND + ";", true));
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RAND, "nextInt", "(I)I", true));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        MethodNode proc = requireMethod(cn, "processBlock",
                "(Lcom/supermartijn642/formations/structure/BlockInstance;Lnet/minecraft/core/BlockPos;"
                + "Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;"
                + "Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;Ljava/util/Map;)"
                + "Lcom/supermartijn642/formations/structure/BlockInstance;");

        int seedRemoved = 0;
        int nextReplaced = 0;
        int headPosLocal = -1;
        for (AbstractInsnNode insn : proc.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && CLS.equals(fi.owner)
                    && "RANDOM".equals(fi.name)) {
                AbstractInsnNode n1 = nextReal(fi);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD
                        && n2 instanceof MethodInsnNode mAsLong && "asLong".equals(mAsLong.name)
                        && n3 instanceof MethodInsnNode mSetSeed && "setSeed".equals(mSetSeed.name)) {
                    headPosLocal = vi.var;
                    proc.instructions.remove(fi);
                    proc.instructions.remove(n1);
                    proc.instructions.remove(n2);
                    proc.instructions.remove(n3);
                    seedRemoved++;
                } else if (headPosLocal >= 0) {
                    // Second GETSTATIC RANDOM followed by GETSTATIC BED_COLORS, List.size(), RandomSource.nextInt(I)I
                    AbstractInsnNode mSize = nextReal(n1);
                    AbstractInsnNode mNext = nextReal(mSize);
                    if (n1 instanceof FieldInsnNode fColors && "BED_COLORS".equals(fColors.name)
                            && mSize instanceof MethodInsnNode miSize && "size".equals(miSize.name)
                            && mNext instanceof MethodInsnNode miNext && "nextInt".equals(miNext.name)) {
                        proc.instructions.set(fi, new VarInsnNode(Opcodes.ALOAD, headPosLocal));
                        proc.instructions.set(mNext, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, CLS, HELPER, HELPER_DESC, false));
                        nextReplaced++;
                    }
                }
            }
        }
        if (seedRemoved != 1 || nextReplaced != 1) {
            throw new IllegalStateException("Unexpected BedColorProcessor RANDOM pattern: seedRemoved="
                    + seedRemoved + " nextReplaced=" + nextReplaced);
        }

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 2B. Lithostitched StructureAttributeHandler (shared static delay across 42 dims)
    // =========================================================================
    static int patchLithoAttr(Path inPath, Path outPath) throws Exception {
        final String CLS = "dev/worldgen/lithostitched/impl/worldgen/structure/StructureAttributeHandler";
        final String SL = "net/minecraft/server/level/ServerLevel";
        final String DESC = "(L" + SL + ";)V";
        final String IMPL = "oalgo$xhbhTickImpl";
        ClassNode cn = readClass(inPath, CLS);
        if (findMethod(cn, IMPL, DESC) != null) {
            return 0;
        }

        MethodNode impl = requireMethod(cn, "tick", DESC);
        // Strip the shared static delay preamble:
        // GETSTATIC delay; ICONST_1; ISUB; PUTSTATIC delay; GETSTATIC delay; IFGT <ret>; ICONST_5; PUTSTATIC delay;
        AbstractInsnNode a0 = impl.instructions.getFirst();
        while (a0 != null && a0.getOpcode() < 0) a0 = a0.getNext();
        AbstractInsnNode a1 = nextReal(a0);
        AbstractInsnNode a2 = nextReal(a1);
        AbstractInsnNode a3 = nextReal(a2);
        AbstractInsnNode a4 = nextReal(a3);
        AbstractInsnNode a5 = nextReal(a4);
        AbstractInsnNode a6 = nextReal(a5);
        AbstractInsnNode a7 = nextReal(a6);
        if (!(a0 instanceof FieldInsnNode f0 && f0.getOpcode() == Opcodes.GETSTATIC && "delay".equals(f0.name)
                && a1 != null && a1.getOpcode() == Opcodes.ICONST_1
                && a2 != null && a2.getOpcode() == Opcodes.ISUB
                && a3 instanceof FieldInsnNode f3 && f3.getOpcode() == Opcodes.PUTSTATIC && "delay".equals(f3.name)
                && a4 instanceof FieldInsnNode f4 && f4.getOpcode() == Opcodes.GETSTATIC && "delay".equals(f4.name)
                && a5 instanceof JumpInsnNode j5 && j5.getOpcode() == Opcodes.IFGT
                && a6 != null && a6.getOpcode() == Opcodes.ICONST_5
                && a7 instanceof FieldInsnNode f7 && f7.getOpcode() == Opcodes.PUTSTATIC && "delay".equals(f7.name))) {
            throw new IllegalStateException("Unexpected StructureAttributeHandler.tick delay preamble");
        }
        impl.instructions.remove(a0);
        impl.instructions.remove(a1);
        impl.instructions.remove(a2);
        impl.instructions.remove(a3);
        impl.instructions.remove(a4);
        impl.instructions.remove(a5);
        impl.instructions.remove(a6);
        impl.instructions.remove(a7);
        impl.name = IMPL;
        impl.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "tick", DESC, null, null);
        InsnList il = wrap.instructions;
        LabelNode lRet = new LabelNode();
        // if (level.players().isEmpty()) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "players", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        // if ((level.getGameTime() % 5L) != 0L) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getGameTime", "()J", false));
        il.add(new LdcInsnNode(5L));
        il.add(new InsnNode(Opcodes.LREM));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        // oalgo$xhbhTickImpl(level);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, IMPL, DESC, false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { SL }, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 3A. SimpleBackups BackupThread (mutual exclusion vs concurrent backups & merges)
    // =========================================================================
    static int patchSbThread(Path inPath, Path outPath) throws Exception {
        final String CLS = "de/melanx/simplebackups/BackupThread";
        final String MERGER = "de/melanx/simplebackups/merging/MergerBase";
        final String SRV = "net/minecraft/server/MinecraftServer";
        final String FMT = "de/melanx/simplebackups/compression/CompressionBase$BackupFormat";
        final String AB = "java/util/concurrent/atomic/AtomicBoolean";
        final String AB_DESC = "L" + AB + ";";
        final String F_RUN = "oalgo$xhbhRunning";

        ClassNode cn = readClass(inPath, CLS);
        if (findField(cn, F_RUN) != null) {
            return 0;
        }

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                F_RUN, AB_DESC, null, null));

        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        insertBeforeAllReturns(clinit, () -> {
            InsnList il = new InsnList();
            il.add(new TypeInsnNode(Opcodes.NEW, AB));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AB, "<init>", "(Z)V", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, CLS, F_RUN, AB_DESC));
            return il;
        });

        // public static boolean oalgo$xhbhIsRunning()
        MethodNode isRun = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$xhbhIsRunning", "()Z", null, null);
        isRun.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_RUN, AB_DESC));
        isRun.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AB, "get", "()Z", false));
        isRun.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(isRun);

        // Wrap tryCreateBackup(MinecraftServer)Z
        {
            String desc = "(L" + SRV + ";)Z";
            MethodNode impl = requireMethod(cn, "tryCreateBackup", desc);
            impl.name = "oalgo$xhbhTryCreateBackupImpl";
            impl.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

            MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "tryCreateBackup", desc, null, null);
            InsnList il = wrap.instructions;
            LabelNode lFalse = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lKeep = new LabelNode();
            wrap.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_RUN, AB_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AB, "get", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MERGER, "oalgo$xhbhIsRunning", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, "shouldRunBackup", desc, false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_RUN, AB_DESC));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AB, "compareAndSet", "(ZZ)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));

            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, impl.name, desc, false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(lTryEnd);
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNE, lKeep));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_RUN, AB_DESC));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AB, "set", "(Z)V", false));
            il.add(lKeep);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { SRV, Opcodes.INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { SRV }, 1, new Object[] { "java/lang/Throwable" }));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_RUN, AB_DESC));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AB, "set", "(Z)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(lFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { SRV }, 0, new Object[] {}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(wrap);
        }

        // Wrap createBackup(MinecraftServer, boolean, BackupFormat)V
        {
            String desc = "(L" + SRV + ";ZL" + FMT + ";)V";
            MethodNode impl = requireMethod(cn, "createBackup", desc);
            impl.name = "oalgo$xhbhCreateBackupImpl";
            impl.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

            MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "createBackup", desc, null, null);
            InsnList il = wrap.instructions;
            LabelNode lSkip = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            wrap.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MERGER, "oalgo$xhbhIsRunning", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_RUN, AB_DESC));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AB, "compareAndSet", "(ZZ)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));

            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, impl.name, desc, false));
            il.add(lTryEnd);
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { SRV, Opcodes.INTEGER, FMT }, 1, new Object[] { "java/lang/Throwable" }));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_RUN, AB_DESC));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AB, "set", "(Z)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(lSkip);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { SRV, Opcodes.INTEGER, FMT }, 0, new Object[] {}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, "LOGGER", "Lorg/slf4j/Logger;"));
            il.add(new LdcInsnNode("Skipping backup start: another backup or merge is already in progress."));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;)V", true));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(wrap);
        }

        // Wrap run()V in try/finally releasing oalgo$xhbhRunning
        {
            MethodNode impl = requireMethod(cn, "run", "()V");
            impl.name = "oalgo$xhbhRunImpl";
            impl.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

            MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC, "run", "()V", null, null);
            InsnList il = wrap.instructions;
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            wrap.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CLS, impl.name, "()V", false));
            il.add(lTryEnd);
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_RUN, AB_DESC));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AB, "set", "(Z)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { CLS }, 1, new Object[] { "java/lang/Throwable" }));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, F_RUN, AB_DESC));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AB, "set", "(Z)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ATHROW));
            cn.methods.add(wrap);
        }

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 3B. SimpleBackups MergerBase (expose RUNNING + block merge while backup running)
    // =========================================================================
    static int patchSbMergerBase(Path inPath, Path outPath) throws Exception {
        final String CLS = "de/melanx/simplebackups/merging/MergerBase";
        final String BT = "de/melanx/simplebackups/BackupThread";
        final String AB = "java/util/concurrent/atomic/AtomicBoolean";
        final String EXC = "com/mojang/brigadier/exceptions/CommandSyntaxException";
        final String SCE = "com/mojang/brigadier/exceptions/SimpleCommandExceptionType";

        ClassNode cn = readClass(inPath, CLS);
        if (findMethod(cn, "oalgo$xhbhIsRunning", "()Z") != null) {
            return 0;
        }

        MethodNode isRun = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$xhbhIsRunning", "()Z", null, null);
        isRun.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, "RUNNING", "L" + AB + ";"));
        isRun.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AB, "get", "()Z", false));
        isRun.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(isRun);

        MethodNode impl = requireMethod(cn, "merge", "()V");
        impl.name = "oalgo$xhbhMergeImpl";
        impl.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC, "merge", "()V", null, new String[] { EXC });
        InsnList il = wrap.instructions;
        LabelNode lOk = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BT, "oalgo$xhbhIsRunning", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lOk));
        il.add(new TypeInsnNode(Opcodes.NEW, SCE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("A backup is currently running; please wait for it to finish before merging."));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "literal",
                "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SCE, "<init>", "(Lcom/mojang/brigadier/Message;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCE, "create", "()L" + EXC + ";", false));
        il.add(new InsnNode(Opcodes.ATHROW));
        il.add(lOk);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { CLS }, 0, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CLS, impl.name, "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 3C. SimpleBackups MergerBase$MergingThread (marshal chat feedback onto server thread)
    // =========================================================================
    static int patchSbMergerThread(Path inPath, Path outPath) throws Exception {
        final String CLS = "de/melanx/simplebackups/merging/MergerBase$MergingThread";
        final String CSS = "net/minecraft/commands/CommandSourceStack";
        final String COMP = "net/minecraft/network/chat/Component";
        final String SUP = "java/util/function/Supplier";
        final String SRV = "net/minecraft/server/MinecraftServer";

        ClassNode cn = readClass(inPath, CLS);
        if (findMethod(cn, "oalgo$xhbhSendFailure", "(L" + CSS + ";L" + COMP + ";)V") != null) {
            return 0;
        }

        // Helper target lambdas
        MethodNode doFail = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$xhbhDoSendFailure", "(L" + CSS + ";L" + COMP + ";)V", null, null);
        doFail.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        doFail.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        doFail.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CSS, "sendFailure", "(L" + COMP + ";)V", false));
        doFail.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(doFail);

        MethodNode doSucc = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$xhbhDoSendSuccess", "(L" + CSS + ";L" + SUP + ";Z)V", null, null);
        doSucc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        doSucc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        doSucc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        doSucc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CSS, "sendSuccess", "(L" + SUP + ";Z)V", false));
        doSucc.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(doSucc);

        // Marshaling wrappers
        MethodNode sendFail = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$xhbhSendFailure", "(L" + CSS + ";L" + COMP + ";)V", null, null);
        {
            InsnList il = sendFail.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CSS, "getServer", "()L" + SRV + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRV, "isRunning", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            Handle h = new Handle(Opcodes.H_INVOKESTATIC, CLS, doFail.name, doFail.desc, false);
            il.add(new InvokeDynamicInsnNode("run", "(L" + CSS + ";L" + COMP + ";)Ljava/lang/Runnable;",
                    LAMBDA_METAFACTORY, Type.getMethodType("()V"), h, Type.getMethodType("()V")));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRV, "execute", "(Ljava/lang/Runnable;)V", false));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { CSS, COMP, SRV }, 0, new Object[] {}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(sendFail);

        MethodNode sendSucc = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$xhbhSendSuccess", "(L" + CSS + ";L" + SUP + ";Z)V", null, null);
        {
            InsnList il = sendSucc.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CSS, "getServer", "()L" + SRV + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRV, "isRunning", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            Handle h = new Handle(Opcodes.H_INVOKESTATIC, CLS, doSucc.name, doSucc.desc, false);
            il.add(new InvokeDynamicInsnNode("run", "(L" + CSS + ";L" + SUP + ";Z)Ljava/lang/Runnable;",
                    LAMBDA_METAFACTORY, Type.getMethodType("()V"), h, Type.getMethodType("()V")));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRV, "execute", "(Ljava/lang/Runnable;)V", false));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] { CSS, SUP, Opcodes.INTEGER, SRV }, 0, new Object[] {}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(sendSucc);

        MethodNode run = requireMethod(cn, "run", "()V");
        int failRewrites = 0;
        int succRewrites = 0;
        for (AbstractInsnNode insn : run.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL && CSS.equals(mi.owner)) {
                if ("sendFailure".equals(mi.name) && ("(L" + COMP + ";)V").equals(mi.desc)) {
                    run.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, sendFail.name, sendFail.desc, false));
                    failRewrites++;
                } else if ("sendSuccess".equals(mi.name) && ("(L" + SUP + ";Z)V").equals(mi.desc)) {
                    run.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, sendSucc.name, sendSucc.desc, false));
                    succRewrites++;
                }
            }
        }
        if (failRewrites != 1 || succRewrites != 1) {
            throw new IllegalStateException("Expected 1 sendFailure & 1 sendSuccess in MergingThread.run, got "
                    + failRewrites + "/" + succRewrites);
        }

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 3D. SimpleBackups BackupChainManager (ConcurrentHashMap INSTANCES + synchronized chains)
    // =========================================================================
    static int patchSbChainMgr(Path inPath, Path outPath) throws Exception {
        final String CLS = "de/melanx/simplebackups/BackupChainManager";
        final String HELPER = "oalgo$xhbhNewConcurrentMap";
        ClassNode cn = readClass(inPath, CLS);
        if (findMethod(cn, HELPER, "()Ljava/util/Map;") != null) {
            return 0;
        }
        cn.methods.add(buildNewMapHelper(HELPER, "java/util/concurrent/ConcurrentHashMap", false));
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        int replaced = replaceNewMapInit(clinit, "java/util/HashMap", CLS, HELPER);
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 HashMap init in BackupChainManager.<clinit>, found " + replaced);
        }
        Set<String> syncNames = new HashSet<>(Arrays.asList(
                "addChain", "removeChain", "getChains", "getFirstChain",
                "getLatestChain", "getFileSize", "reloadAllChains"));
        int synced = 0;
        for (MethodNode m : cn.methods) {
            if (syncNames.contains(m.name)) {
                m.access |= Opcodes.ACC_SYNCHRONIZED;
                synced++;
            }
        }
        if (synced != syncNames.size()) {
            throw new IllegalStateException("Expected " + syncNames.size() + " synced methods in BackupChainManager, got " + synced);
        }
        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 3E. SimpleBackups BackupChain (synchronized children list methods)
    // =========================================================================
    static int patchSbChain(Path inPath, Path outPath) throws Exception {
        final String CLS = "de/melanx/simplebackups/BackupChain";
        final String MARKER = "oalgo$xhbhSyncMarker";
        ClassNode cn = readClass(inPath, CLS);
        if (findMethod(cn, MARKER, "()V") != null) {
            return 0;
        }
        Set<String> syncNames = new HashSet<>(Arrays.asList(
                "getChildren", "addChild", "createChild", "getSize", "writeMetadata"));
        int synced = 0;
        for (MethodNode m : cn.methods) {
            if (syncNames.contains(m.name)) {
                m.access |= Opcodes.ACC_SYNCHRONIZED;
                synced++;
            }
        }
        if (synced != syncNames.size()) {
            throw new IllegalStateException("Expected " + syncNames.size() + " synced methods in BackupChain, got " + synced);
        }
        MethodNode marker = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                MARKER, "()V", null, null);
        marker.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(marker);

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 3F. SimpleBackups EventListener (persist converted lastTimeSaved in checkForTickCounterConfigUpdate)
    // =========================================================================
    static int patchSbEvents(Path inPath, Path outPath) throws Exception {
        final String CLS = "de/melanx/simplebackups/EventListener";
        final String DATA = "de/melanx/simplebackups/BackupData";
        ClassNode cn = readClass(inPath, CLS);
        MethodNode m = requireMethod(cn, "checkForTickCounterConfigUpdate", "(Lnet/minecraft/server/MinecraftServer;)V");

        int existing = 0;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && DATA.equals(mi.owner) && "updateSaveTime".equals(mi.name)) {
                existing++;
            }
        }
        if (existing == 2) {
            return 0;
        }
        if (existing != 0) {
            throw new IllegalStateException("Unexpected existing updateSaveTime count in EventListener: " + existing);
        }

        int inserted = 0;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof String s
                    && s.startsWith("Final lastTimeSaved after max comparison")) {
                // Find the Logger.info call that consumes this message
                AbstractInsnNode cur = insn.getNext();
                while (cur != null) {
                    if (cur instanceof MethodInsnNode mi
                            && "org/slf4j/Logger".equals(mi.owner)
                            && "info".equals(mi.name)) {
                        InsnList add = new InsnList();
                        add.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        add.add(new VarInsnNode(Opcodes.LLOAD, 3));
                        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DATA, "updateSaveTime", "(J)V", false));
                        m.instructions.insert(mi, add);
                        inserted++;
                        break;
                    }
                    cur = cur.getNext();
                }
            }
        }
        if (inserted != 2) {
            throw new IllegalStateException("Expected 2 updateSaveTime insertions in EventListener, got " + inserted);
        }

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 3G. SimpleBackups CompressionBase (guard executeBlocking with server.isRunning())
    // =========================================================================
    static int patchSbCompress(Path inPath, Path outPath) throws Exception {
        final String CLS = "de/melanx/simplebackups/compression/CompressionBase";
        final String SRV = "net/minecraft/server/MinecraftServer";
        final String HELPER = "oalgo$xhbhExecuteBlockingIfRunning";
        final String HELPER_DESC = "(L" + SRV + ";Ljava/lang/Runnable;)V";
        ClassNode cn = readClass(inPath, CLS);
        if (findMethod(cn, HELPER, HELPER_DESC) != null) {
            return 0;
        }

        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                HELPER, HELPER_DESC, null, null);
        InsnList il = helper.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRV, "isRunning", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRV, "executeBlocking", "(Ljava/lang/Runnable;)V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { SRV, "java/lang/Runnable" }, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        MethodNode make = requireMethod(cn, "makeBackup",
                "(Lnet/minecraft/server/MinecraftServer;"
                + "Lnet/minecraft/world/level/storage/LevelStorageSource$LevelStorageAccess;"
                + "Ljava/nio/file/Path;Ljava/nio/file/Path;Z"
                + "Lde/melanx/simplebackups/compression/CompressionBase$BackupFormat;J)"
                + "Lde/melanx/simplebackups/BackupResult;");
        int replaced = 0;
        for (AbstractInsnNode insn : make.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && SRV.equals(mi.owner)
                    && "executeBlocking".equals(mi.name)
                    && "(Ljava/lang/Runnable;)V".equals(mi.desc)) {
                make.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, HELPER, HELPER_DESC, false));
                replaced++;
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 executeBlocking call in CompressionBase.makeBackup, got " + replaced);
        }

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 4A. NaturesCompass BiomeSearchWorker (hoist NoiseBiomeResolver + target Biome out of inner Y loop)
    // =========================================================================
    static int patchCompassBiome(Path inPath, Path outPath) throws Exception {
        final String CLS = "com/chaosthedude/naturescompass/worker/BiomeSearchWorker";
        final String SL = "net/minecraft/server/level/ServerLevel";
        final String SCC = "net/minecraft/server/level/ServerChunkCache";
        final String CG = "net/minecraft/world/level/chunk/ChunkGenerator";
        final String BS = "net/minecraft/world/level/biome/BiomeSource";
        final String NBR = "net/minecraft/world/level/biome/NoiseBiomeResolver";
        final String BIOME = "net/minecraft/world/level/biome/Biome";
        final String ID = "net/minecraft/resources/Identifier";
        final String REG = "net/minecraft/core/Registry";
        final String REGA = "net/minecraft/core/RegistryAccess";
        final String REGS = "net/minecraft/core/registries/Registries";
        final String OPT = "java/util/Optional";
        final String F_RES = "oalgo$xhbhResolver";
        final String F_TRES = "oalgo$xhbhTargetResolved";
        final String F_TBIOME = "oalgo$xhbhTargetBiome";
        final String F_TOPT = "oalgo$xhbhTargetIdOpt";
        final String M_GET_RES = "oalgo$xhbhGetResolver";
        final String M_MATCH = "oalgo$xhbhMatchBiome";

        ClassNode cn = readClass(inPath, CLS);
        if (findField(cn, F_RES) != null) {
            return 0;
        }

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, F_RES, "L" + NBR + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, F_TRES, "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, F_TBIOME, "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, F_TOPT, "L" + OPT + ";", null, null));

        // private NoiseBiomeResolver oalgo$xhbhGetResolver()
        MethodNode getRes = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                M_GET_RES, "()L" + NBR + ";", null, null);
        {
            InsnList il = getRes.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, F_RES, "L" + NBR + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "level", "L" + SL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getChunkSource", "()L" + SCC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCC, "getGenerator", "()L" + CG + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CG, "getBiomeSource", "()L" + BS + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCC, "randomState", "()Lnet/minecraft/world/level/levelgen/RandomState;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "createUncachedResolver",
                    "(Lnet/minecraft/world/level/levelgen/RandomState;)L" + NBR + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, CLS, F_RES, "L" + NBR + ";"));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { CLS, NBR }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(getRes);

        // private Optional<Identifier> oalgo$xhbhMatchBiome(Biome b)
        MethodNode matchBiome = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                M_MATCH, "(L" + BIOME + ";)L" + OPT + ";", null, null);
        {
            InsnList il = matchBiome.instructions;
            LabelNode lCompare = new LabelNode();
            LabelNode lMiss = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, F_TRES, "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCompare));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, CLS, F_TRES, "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "biomeId", "L" + ID + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lCompare));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "level", "L" + SL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "registryAccess", "()L" + REGA + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGS, "BIOME", "Lnet/minecraft/resources/ResourceKey;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGA, "lookup", "(Lnet/minecraft/resources/ResourceKey;)L" + OPT + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCompare));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, REG));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "biomeId", "L" + ID + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REG, "getOptional", "(L" + ID + ";)L" + OPT + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCompare));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "get", "()Ljava/lang/Object;", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, CLS, F_TBIOME, "Ljava/lang/Object;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "biomeId", "L" + ID + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "of", "(Ljava/lang/Object;)L" + OPT + ";", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, CLS, F_TOPT, "L" + OPT + ";"));

            il.add(lCompare);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { CLS, BIOME }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, F_TBIOME, "Ljava/lang/Object;"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, F_TOPT, "L" + OPT + ";"));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { CLS, BIOME }, 0, new Object[] {}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "empty", "()L" + OPT + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(matchBiome);

        int resolverRewrites = 0;
        int idRewrites = 0;
        for (String targetName : new String[] { "doWork", "checkConnections" }) {
            MethodNode m = requireMethod(cn, targetName, "doWork".equals(targetName) ? "()Z" : "()V");
            for (AbstractInsnNode insn : m.instructions.toArray()) {
                // Match 10-insn resolver chain starting with ALOAD 0, GETFIELD level, ... createUncachedResolver
                if (insn instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0) {
                    AbstractInsnNode n1 = nextReal(v0);
                    AbstractInsnNode n2 = nextReal(n1);
                    AbstractInsnNode n3 = nextReal(n2);
                    AbstractInsnNode n4 = nextReal(n3);
                    AbstractInsnNode n5 = nextReal(n4);
                    AbstractInsnNode n6 = nextReal(n5);
                    AbstractInsnNode n7 = nextReal(n6);
                    AbstractInsnNode n8 = nextReal(n7);
                    AbstractInsnNode n9 = nextReal(n8);
                    if (n1 instanceof FieldInsnNode f1 && "level".equals(f1.name)
                            && n2 instanceof MethodInsnNode m2 && "getChunkSource".equals(m2.name)
                            && n3 instanceof MethodInsnNode m3 && "getGenerator".equals(m3.name)
                            && n4 instanceof MethodInsnNode m4 && "getBiomeSource".equals(m4.name)
                            && n5 instanceof VarInsnNode v5 && v5.getOpcode() == Opcodes.ALOAD && v5.var == 0
                            && n6 instanceof FieldInsnNode f6 && "level".equals(f6.name)
                            && n7 instanceof MethodInsnNode m7 && "getChunkSource".equals(m7.name)
                            && n8 instanceof MethodInsnNode m8 && "randomState".equals(m8.name)
                            && n9 instanceof MethodInsnNode m9 && "createUncachedResolver".equals(m9.name)) {
                        m.instructions.remove(n1);
                        m.instructions.remove(n2);
                        m.instructions.remove(n3);
                        m.instructions.remove(n4);
                        m.instructions.remove(n5);
                        m.instructions.remove(n6);
                        m.instructions.remove(n7);
                        m.instructions.remove(n8);
                        m.instructions.set(n9, new MethodInsnNode(Opcodes.INVOKESPECIAL, CLS, M_GET_RES, getRes.desc, false));
                        resolverRewrites++;
                        continue;
                    }
                    // Match 4-insn BiomeUtils.getIdForBiome(this.level, biome):
                    // ALOAD 0, GETFIELD level, ALOAD biomeVar, INVOKESTATIC BiomeUtils.getIdForBiome
                    if (n1 instanceof FieldInsnNode f1 && "level".equals(f1.name)
                            && n2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD
                            && n3 instanceof MethodInsnNode m3
                            && "com/chaosthedude/naturescompass/util/BiomeUtils".equals(m3.owner)
                            && "getIdForBiome".equals(m3.name)) {
                        m.instructions.remove(n1);
                        m.instructions.set(n3, new MethodInsnNode(Opcodes.INVOKESPECIAL, CLS, M_MATCH, matchBiome.desc, false));
                        idRewrites++;
                    }
                }
            }
        }
        if (resolverRewrites != 2 || idRewrites != 2) {
            throw new IllegalStateException("Expected 2 resolver & 2 getIdForBiome rewrites in BiomeSearchWorker, got "
                    + resolverRewrites + "/" + idRewrites);
        }

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 5A. Moogs-Suite AsyncLocator (volatile/sync lifecycle, shutdownNow+null, lazy submit, catch Throwable)
    // =========================================================================
    static int patchMoogsLocator(Path inPath, Path outPath) throws Exception {
        final String CLS = "com/finndog/moogs_structures/utils/AsyncLocator";
        final String ES = "java/util/concurrent/ExecutorService";
        final String ES_DESC = "L" + ES + ";";
        final String FUT = "java/util/concurrent/Future";
        final String CF = "java/util/concurrent/CompletableFuture";
        final String REE = "java/util/concurrent/RejectedExecutionException";
        final String M_GET_EX = "oalgo$xhbhGetExecutor";
        final String M_SUBMIT = "oalgo$xhbhSubmit";

        ClassNode cn = readClass(inPath, CLS);
        if (findMethod(cn, M_SUBMIT, "(Ljava/lang/Runnable;)L" + FUT + ";") != null) {
            return 0;
        }

        FieldNode fEx = findField(cn, "LOCATING_EXECUTOR_SERVICE");
        if (fEx == null) {
            throw new IllegalStateException("Missing LOCATING_EXECUTOR_SERVICE field");
        }
        fEx.access |= Opcodes.ACC_VOLATILE;

        MethodNode setup = requireMethod(cn, "setupExecutorService", "()V");
        setup.access |= Opcodes.ACC_SYNCHRONIZED;

        MethodNode shutdown = requireMethod(cn, "shutdownExecutorService", "()V");
        shutdown.access |= Opcodes.ACC_SYNCHRONIZED;
        shutdown.instructions.clear();
        shutdown.tryCatchBlocks.clear();
        shutdown.localVariables = null;
        {
            InsnList il = shutdown.instructions;
            LabelNode lDone = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, "LOCATING_EXECUTOR_SERVICE", ES_DESC));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, CLS, "LOCATING_EXECUTOR_SERVICE", ES_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ES, "shutdownNow", "()Ljava/util/List;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { ES }, 0, new Object[] {}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // private static synchronized ExecutorService oalgo$xhbhGetExecutor()
        MethodNode getEx = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC,
                M_GET_EX, "()" + ES_DESC, null, null);
        {
            InsnList il = getEx.instructions;
            LabelNode lInit = new LabelNode();
            LabelNode lRet = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, "LOCATING_EXECUTOR_SERVICE", ES_DESC));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lInit));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ES, "isShutdown", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(lInit);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { ES }, 0, new Object[] {}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, "setupExecutorService", "()V", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLS, "LOCATING_EXECUTOR_SERVICE", ES_DESC));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { ES }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(getEx);

        // private static Future<?> oalgo$xhbhSubmit(Runnable)
        MethodNode submit = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                M_SUBMIT, "(Ljava/lang/Runnable;)L" + FUT + ";", null, null);
        {
            InsnList il = submit.instructions;
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            submit.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, REE));

            il.add(lTryStart);
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, M_GET_EX, "()" + ES_DESC, false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ES, "submit", "(Ljava/lang/Runnable;)L" + FUT + ";", true));
            il.add(lTryEnd);
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { "java/lang/Runnable" }, 1, new Object[] { REE }));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, M_GET_EX, "()" + ES_DESC, false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ES, "submit", "(Ljava/lang/Runnable;)L" + FUT + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(submit);

        // Rewrite submit sites in both locate(...) methods
        int submitRewrites = 0;
        for (MethodNode m : cn.methods) {
            if (!"locate".equals(m.name)) continue;
            int gotField = 0;
            int gotSubmit = 0;
            for (AbstractInsnNode insn : m.instructions.toArray()) {
                if (insn instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && CLS.equals(fi.owner)
                        && "LOCATING_EXECUTOR_SERVICE".equals(fi.name)) {
                    m.instructions.remove(fi);
                    gotField++;
                } else if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && ES.equals(mi.owner)
                        && "submit".equals(mi.name)
                        && ("(Ljava/lang/Runnable;)L" + FUT + ";").equals(mi.desc)) {
                    m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, M_SUBMIT, submit.desc, false));
                    gotSubmit++;
                }
            }
            if (gotField != 1 || gotSubmit != 1) {
                throw new IllegalStateException("Unexpected submit pattern in AsyncLocator.locate: " + gotField + "/" + gotSubmit);
            }
            submitRewrites++;
        }
        if (submitRewrites != 2) {
            throw new IllegalStateException("Expected 2 AsyncLocator.locate overloads, got " + submitRewrites);
        }

        // Wrap doLocateLevel & doLocateChunkGenerator in try/catch -> completeExceptionally
        String[][] doLocates = {
            { "doLocateLevel",
              "(Ljava/util/concurrent/CompletableFuture;Lnet/minecraft/server/level/ServerLevel;"
              + "Lnet/minecraft/tags/TagKey;Lnet/minecraft/core/BlockPos;IZ)V",
              "net/minecraft/tags/TagKey", "oalgo$xhbhDoLocateLevelImpl" },
            { "doLocateChunkGenerator",
              "(Ljava/util/concurrent/CompletableFuture;Lnet/minecraft/server/level/ServerLevel;"
              + "Lnet/minecraft/core/HolderSet;Lnet/minecraft/core/BlockPos;IZ)V",
              "net/minecraft/core/HolderSet", "oalgo$xhbhDoLocateChunkGeneratorImpl" },
        };
        for (String[] spec : doLocates) {
            String name = spec[0], desc = spec[1], arg2Type = spec[2], implName = spec[3];
            MethodNode impl = requireMethod(cn, name, desc);
            impl.name = implName;
            impl.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

            MethodNode wrap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, desc, null, null);
            InsnList il = wrap.instructions;
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            wrap.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLS, implName, desc, false));
            il.add(lTryEnd);
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lCatch);
            il.add(new FrameNode(
                    Opcodes.F_FULL,
                    6,
                    new Object[] { CF, "net/minecraft/server/level/ServerLevel", arg2Type,
                                   "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER },
                    1,
                    new Object[] { "java/lang/Throwable" }));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CF, "completeExceptionally", "(Ljava/lang/Throwable;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(wrap);
        }

        writeAndVerify(cn, outPath);
        return 1;
    }

    // =========================================================================
    // 5B. Moogs-Suite AsyncLocator$1 (setDaemon(true) on worker threads)
    // =========================================================================
    static int patchMoogsLocatorTf(Path inPath, Path outPath) throws Exception {
        final String CLS = "com/finndog/moogs_structures/utils/AsyncLocator$1";
        ClassNode cn = readClass(inPath, CLS);
        MethodNode m = requireMethod(cn, "newThread", "(Ljava/lang/Runnable;)Ljava/lang/Thread;");
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && "java/lang/Thread".equals(mi.owner)
                    && "setDaemon".equals(mi.name)) {
                return 0;
            }
        }
        int patched = 0;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.ARETURN) {
                InsnList add = new InsnList();
                add.add(new InsnNode(Opcodes.DUP));
                add.add(new InsnNode(Opcodes.ICONST_1));
                add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setDaemon", "(Z)V", false));
                m.instructions.insertBefore(insn, add);
                patched++;
            }
        }
        if (patched != 1) {
            throw new IllegalStateException("Expected 1 ARETURN in AsyncLocator$1.newThread, got " + patched);
        }
        writeAndVerify(cn, outPath);
        return 1;
    }

    static int dispatch(String mode, Path inPath, Path outPath) throws Exception {
        switch (mode) {
            case "csa_config": return patchCsaConfig(inPath, outPath);
            case "csa_brass": return patchCsaBrass(inPath, outPath);
            case "cee_sim": return patchCeeSim(inPath, outPath);
            case "cee_spark": return patchCeeSpark(inPath, outPath);
            case "cee_events": return patchCeeEvents(inPath, outPath);
            case "aero_levitite": return patchAeroLevitite(inPath, outPath);
            case "formations_bed": return patchFormationsBed(inPath, outPath);
            case "litho_attr": return patchLithoAttr(inPath, outPath);
            case "sb_thread": return patchSbThread(inPath, outPath);
            case "sb_merger_base": return patchSbMergerBase(inPath, outPath);
            case "sb_merger_thread": return patchSbMergerThread(inPath, outPath);
            case "sb_chain_mgr": return patchSbChainMgr(inPath, outPath);
            case "sb_chain": return patchSbChain(inPath, outPath);
            case "sb_events": return patchSbEvents(inPath, outPath);
            case "sb_compress": return patchSbCompress(inPath, outPath);
            case "compass_biome": return patchCompassBiome(inPath, outPath);
            case "moogs_locator": return patchMoogsLocator(inPath, outPath);
            case "moogs_locator_tf": return patchMoogsLocatorTf(inPath, outPath);
            default: throw new IllegalArgumentException("Unknown mode: " + mode);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length == 0 || args.length % 3 != 0) {
            throw new IllegalArgumentException("Expected triples of <mode> <inClass> <outClass>");
        }
        for (int i = 0; i < args.length; i += 3) {
            String mode = args[i];
            Path inPath = Path.of(args[i + 1]);
            Path outPath = Path.of(args[i + 2]);
            int changed = dispatch(mode, inPath, outPath);
            System.out.println(mode + "=" + changed);
        }
    }
}
"""


def resolve_targets(paths: list[str]) -> list[tuple[Path, list[tuple[str, str]]]]:
    found: list[tuple[Path, list[tuple[str, str]]]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if not p.exists():
            continue
        if p.is_dir():
            for jar_name, classes in JAR_SPEC.items():
                jar = (p / jar_name).resolve()
                if jar.is_file() and jar not in seen:
                    seen.add(jar)
                    found.append((jar, classes))
        elif p.is_file() and p.name in JAR_SPEC:
            jar = p.resolve()
            if jar not in seen:
                seen.add(jar)
                found.append((jar, JAR_SPEC[p.name]))
    return found


def rewrite_jar_drop_sigs(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Neon XHigh perf/concurrency/leak/SimpleBackups OW2 ASM 9.x patcher (MC 26.4)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 1 if patches are pending, 0 if up to date.")
    group.add_argument("--apply", action="store_true", help="Apply patches atomically and verify.")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9 jars.")
    parser.add_argument("targets", nargs="+", help="Mods directory or target JAR path(s).")
    args = parser.parse_args()

    targets = resolve_targets(args.targets)
    if not targets:
        print(
            "No target jars found (" + ", ".join(JAR_SPEC.keys()) + ").",
            file=sys.stderr,
        )
        return 2

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    pending_total = 0
    with tempfile.TemporaryDirectory(prefix="patch_xhbh_perf_server_") as td:
        tmp = Path(td)
        java_file = tmp / "PatchXhbhPerfServer.java"
        java_file.write_text(JAVA_SRC, encoding="utf-8")
        compile_res = subprocess.run(
            [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(tmp), str(java_file)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if compile_res.returncode != 0:
            print(compile_res.stdout + compile_res.stderr, file=sys.stderr)
            return 2

        full_cp = str(tmp) + os.pathsep + asm_cp

        for jar, class_specs in targets:
            cli_args: list[str] = []
            io_map: dict[str, tuple[str, Path, int]] = {}
            with zipfile.ZipFile(jar, "r") as zf:
                names = set(zf.namelist())
                for mode, cls_entry in class_specs:
                    if cls_entry not in names:
                        print(f"[{jar.name}] Missing {cls_entry}", file=sys.stderr)
                        return 2
                    raw = zf.read(cls_entry)
                    in_cls = tmp / f"{mode}.in.class"
                    out_cls = tmp / f"{mode}.out.class"
                    in_cls.write_bytes(raw)
                    if out_cls.exists():
                        out_cls.unlink()
                    cli_args.extend([mode, str(in_cls), str(out_cls)])
                    io_map[mode] = (cls_entry, out_cls, len(raw))

            res = subprocess.run(
                [java, "-cp", full_cp, "PatchXhbhPerfServer", *cli_args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if res.returncode != 0:
                print(f"[{jar.name}] FAILED:\n{res.stdout}{res.stderr}", file=sys.stderr)
                return 2

            results: dict[str, bool] = {}
            for line in res.stdout.splitlines():
                line = line.strip()
                if "=" in line:
                    k, v = line.split("=", 1)
                    results[k] = v == "1"
            if len(results) != len(class_specs):
                print(f"[{jar.name}] Unexpected transformer output:\n{res.stdout}", file=sys.stderr)
                return 2

            changed_modes = [mode for mode, _ in class_specs if results.get(mode)]
            if args.check:
                if changed_modes:
                    pending_total += len(changed_modes)
                    print(f"[{jar.name}] PENDING ({len(changed_modes)}/{len(class_specs)}: {', '.join(changed_modes)})")
                else:
                    print(f"[{jar.name}] OK ({len(class_specs)}/{len(class_specs)})")
            else:
                if changed_modes:
                    replacements: dict[str, bytes] = {}
                    details: list[str] = []
                    for mode in changed_modes:
                        cls_entry, out_cls, orig_len = io_map[mode]
                        patched = out_cls.read_bytes()
                        replacements[cls_entry] = patched
                        details.append(f"{mode}:{orig_len}->{len(patched)}")
                    rewrite_jar_drop_sigs(jar, replacements)
                    print(f"[{jar.name}] PATCHED ({len(changed_modes)}/{len(class_specs)}: {', '.join(details)})")
                else:
                    print(f"[{jar.name}] ALREADY_PATCHED ({len(class_specs)}/{len(class_specs)})")

    if args.check:
        return 1 if pending_total > 0 else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
