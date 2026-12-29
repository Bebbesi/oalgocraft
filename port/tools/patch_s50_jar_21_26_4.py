#!/usr/bin/env python3
"""MC 26.4 / Java 25 bytecode bug-fix and optimization patcher for DH, SeedGen, Lithium, PerfUtils & Spark.

Deterministic, idempotent OW2 ASM 9.x patcher (`--check` / `--apply`) covering 5 JARs (16 classes):

1. `spark-1.10.201-neoforge.jar` (4 classes):
   - `me/lucko/spark/minecraft/plugin/MinecraftServerSparkPlugin.executeSync(Runnable)`:
     Guards `server != null && !server.isStopped() && server.isRunning()` and catches
     `RejectedExecutionException` (fixes uncaught shutdown ERRORs on spark-monitoring threads).
   - `me/lucko/spark/minecraft/plugin/MinecraftClientSparkPlugin.executeSync(Runnable)`:
     Symmetric null + `RejectedExecutionException` shutdown guard.
   - `me/lucko/spark/common/monitor/memory/MemoryAllocationInfo$PollingTask.run()`:
     Guards `elapsedMillis > 0L` and `Double.isFinite(allocatedBytesPerSecond)` before
     recording metrics / constructing `BigDecimal(double)` (fixes live
     `NumberFormatException: Infinite or NaN` crashing spark-monitoring during saves).
   - `me/lucko/spark/common/monitor/memory/MemoryAllocationInfo.getTotalThreadAllocatedBytes()`:
     Replaces Java 8/17 reflective `Method.invoke(BEAN, new Object[0])` + `Long` boxing with
     direct JDK 21+/25 `com.sun.management.ThreadMXBean.getTotalThreadAllocatedBytes()`.

2. `DistantHorizons-3.4.1-26.4-fabric-neoforge.jar` (8 classes):
   - `com/seibel/distanthorizons/core/multiplayer/client/AbstractFullDataNetworkRequestQueue`:
     Lowers dimension-switch timeout log `"did not shutdown in [...] ms"` in
     `lambda$startClosingAsync$0` from `DhLogger.warn` to `DhLogger.debug`.
   - `com/seibel/distanthorizons/core/dataObjects/fullData/sources/FullDataSourceV2`:
     * Rewrites `removeUnusedIdsAndRemap()` to use a `ThreadLocal<int[]>` remap table instead
       of allocating `Int2IntOpenHashMap` and invoking `addIfNotPresentAndGetId` on every
       datapoint (~500x fewer `ConcurrentHashMap.compute` calls per section), with an identity
       early-exit skipping `mapping.clear/addAll` and the entire second 64x64 pass when no
       IDs are unused or reordered.
     * Reuses a `ThreadLocal<IntArrayList>` in `mergeInputTwoByTwoDataColumn(...)` instead of
       allocating 1,024 `IntArrayList` instances per LOD section update.
   - `com/seibel/distanthorizons/common/wrappers/block/ClientBlockStateColorCache`:
     * Replaces `static synchronized` `oalgo$syncContains` / `oalgo$syncAdd` with lock-free
       `ConcurrentHashMap.newKeySet()` + volatile empty fast-path (eliminates 2 global monitor
       locks per tinted voxel across DH worker threads).
     * Reuses a `ThreadLocal<DhBlockPosMutable>` in `getColor(...)` instead of allocating
       `new DhBlockPosMutable(pos)` per tinted voxel (verified non-escaping in
       `AbstractDhTintGetter.tryGetBlockTint`).
   - `com/seibel/distanthorizons/core/dataObjects/render/textures/BlockRenderRegistry`:
     Maintains a volatile `BlockRenderSet[]` snapshot synced under existing write locks in
     `<init>`, `registerBlockState`, and `clear`, and removes `ACC_SYNCHRONIZED` from
     `getRenderSet(int)` for lock-free LOD mesh palette lookups.
   - `com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker`:
     Replaces `executors.stream().sorted(cmp).iterator()` inside `taskPickerLock` with a
     zero-stream insertion sort over snapshotted `(priority, totalRuntimeNanos)` arrays
     (eliminates per-dispatch Stream/TimSort allocations and concurrent `AtomicLong`
     comparator transitivity races).
   - `com/seibel/distanthorizons/common/wrappers/block/BlockStateWrapper`:
     Caches parsed CSV config tokens for `blockTagInCsv` and `blockSerialInCsv` in bounded
     `ConcurrentHashMap`s (max 128 entries), eliminating 6x `toLowerCase().split(",")` per
     constructed `BlockStateWrapper`.
   - `com/seibel/distanthorizons/common/wrappers/block/BiomeWrapper`:
     Replaces TOCTOU double-lookup (`containsKey` + `get`) in `deserialize` with a single
     `get` + null check, and makes `oalgo$syncContains` / `oalgo$syncAdd` lock-free.
   - `com/seibel/distanthorizons/core/multiplayer/server/ServerPlayerStateManager`:
     Replaces single-use `.stream().filter(isReady)::iterator` in `getReadyPlayers()` with a
     zero-stream `oalgo$collectReadyPlayers` helper returning `Collections.emptyList()` when
     no ready players exist.

3. `lithium-neoforge-0.27.0+mc26.4.jar` (1 class):
   - `net/caffeinemc/mods/lithium/common/reflection/ReflectionUtil`:
     Replaces unsynchronized static `WeakHashMap` access in `isBlockStateEntityTouchable` with
     lock-free `ConcurrentHashMap` and updates the stale 4-arg MC 1.21.1 `entityInside`
     parameter list to the MC 26.4 6-arg signature
     `(BlockState, Level, BlockPos, Entity, InsideBlockEffectApplier, boolean)`.

4. `PerfUtils-Suite-26.4.jar` (2 classes):
   - `de/melanx/simplebackups/compression/CompressionBase$CompressionFileVisitor`:
     Lazily compiles and caches `ignoredFilesRegex` as a `Pattern` instead of recompiling
     `String.matches(this.ignoredFilesRegex)` on every walked file during world backups.
   - `de/melanx/simplebackups/BackupThread`:
     Eagerly preloads `BackupResult`, `BackupThread$Timer`, `BackupThread$LogSnapshot`,
     `StorageSize`, and `NotEnoughDiskSpaceException` in `<clinit>` while the FML module is
     open, and guards `run()` against late shutdown `LinkageError` (`NoClassDefFoundError`
     after FML closes modules when `server == null || !server.isRunning()`) while preserving
     `oalgo$xhbhRunning.set(false)` cleanup and rethrowing any `LinkageError` while running.

5. `DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar` (1 class):
   - `mobius/seedrenderer/dh/ExtendedLod`:
     Replaces direct `GETFIELD LodBufferContainer.vboOpaqueWrappers` /
     `vboTransparentWrappers` reads (stale removed `IVertexBufferWrapper[]` descriptor and
     private fields in DH 3.4.1, guaranteed `NoSuchFieldError`) with public DH 3.4.1 API
     getters `getVboOpaqueWrappers()`, `getVboTransparentWrappers()`, and
     `getVboWithoutSsaoWrappers()` (`IDhApiVertexBufferWrapper[]`), removing the dead private
     `mark(IVertexBufferWrapper[], float)` overload.

Safety invariants:
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES` or `EXPAND_FRAMES`).
  - Explicit `F_FULL` / `F_SAME1` `FrameNode`s on all inserted branches/loops.
  - `CheckClassAdapter` + `BasicVerifier` + duplicate `(name, desc)` binary guard on every class.
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and directories; strips JAR signatures.
  - Atomic temp-file write and `verify_zip_integrity()`.

Usage:
  python port/tools/patch_s50_jar_21_26_4.py --check <jar_or_mods_dir>... [--asm-dir <path>]
  python port/tools/patch_s50_jar_21_26_4.py --apply <jar_or_mods_dir>... [--asm-dir <path>]

Exit codes:
  0  patched / already up-to-date
  1  pending changes (--check)
  2  error / verification failure
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_classpath, find_java_tools, verify_zip_integrity

SPARK_JAR = "spark-1.10.201-neoforge.jar"
DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"
SG_JAR = "DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar"
LITHIUM_JAR = "lithium-neoforge-0.27.0+mc26.4.jar"
PERFUTILS_JAR = "PerfUtils-Suite-26.4.jar"

TARGET_JARS = (
    SPARK_JAR,
    DH_JAR,
    SG_JAR,
    LITHIUM_JAR,
    PERFUTILS_JAR,
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchS50Jar21 implements Opcodes {
    static final String SPARK_JAR = "spark-1.10.201-neoforge.jar";
    static final String DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar";
    static final String SG_JAR = "DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar";
    static final String LITHIUM_JAR = "lithium-neoforge-0.27.0+mc26.4.jar";
    static final String PERFUTILS_JAR = "PerfUtils-Suite-26.4.jar";

    static final String OBJ = "java/lang/Object";
    static final String STR = "java/lang/String";
    static final String CLS = "java/lang/Class";
    static final String BOOL = "java/lang/Boolean";
    static final String RUNNABLE = "java/lang/Runnable";
    static final String REJ_EX = "java/util/concurrent/RejectedExecutionException";
    static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    static final String CHM_KEYSET = "java/util/concurrent/ConcurrentHashMap$KeySetView";
    static final String SET = "java/util/Set";
    static final String HASHSET = "java/util/HashSet";
    static final String LIST = "java/util/List";
    static final String ARRAYLIST = "java/util/ArrayList";
    static final String COLLECTION = "java/util/Collection";
    static final String ITERABLE = "java/lang/Iterable";
    static final String ITERATOR = "java/util/Iterator";
    static final String ARRAYS = "java/util/Arrays";
    static final String COLLECTIONS = "java/util/Collections";
    static final String TL = "java/lang/ThreadLocal";
    static final String PAT = "java/util/regex/Pattern";
    static final String MATCHER = "java/util/regex/Matcher";

    @FunctionalInterface
    interface Transformer {
        byte[] transform(byte[] raw) throws Exception;
    }

    public static void main(String[] args) {
        try {
            if (args.length < 2) {
                System.err.println("Usage: PatchS50Jar21 <check|apply> <jar1> [jar2 ...]");
                System.exit(2);
            }
            boolean apply = "apply".equals(args[0]);
            if (!apply && !"check".equals(args[0])) {
                throw new IllegalArgumentException("Invalid mode: " + args[0]);
            }
            boolean pending = false;
            for (int i = 1; i < args.length; i++) {
                Path jarPath = Path.of(args[i]);
                String jarName = jarPath.getFileName().toString();
                if (!Files.isRegularFile(jarPath)) {
                    throw new IllegalArgumentException("Missing JAR: " + jarPath);
                }
                boolean changed = processJar(jarPath, jarName, apply);
                if (changed) pending = true;
                System.out.printf("TARGET=%s mode=%s changed=%s%n", jarName, args[0], changed);
            }
            if (!apply && pending) {
                System.exit(1);
            }
        } catch (Throwable t) {
            t.printStackTrace(System.err);
            System.exit(2);
        }
    }

    private static boolean processJar(Path jarPath, String jarName, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(jarPath);
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();
        boolean hasSigs = false;
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(orig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (isSignatureEntry(nm)) hasSigs = true;
                if (entryData.containsKey(nm)) continue;
                entries.add(ze);
                entryData.put(nm, zis.readAllBytes());
            }
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        switch (jarName) {
            case SPARK_JAR -> {
                patchEntry(entryData, replacements, apply,
                    "me/lucko/spark/minecraft/plugin/MinecraftServerSparkPlugin.class",
                    PatchS50Jar21::patchSparkServerExecuteSync);
                patchEntry(entryData, replacements, apply,
                    "me/lucko/spark/minecraft/plugin/MinecraftClientSparkPlugin.class",
                    PatchS50Jar21::patchSparkClientExecuteSync);
                patchEntry(entryData, replacements, apply,
                    "me/lucko/spark/common/monitor/memory/MemoryAllocationInfo$PollingTask.class",
                    PatchS50Jar21::patchSparkPollingTaskNaN);
                patchEntry(entryData, replacements, apply,
                    "me/lucko/spark/common/monitor/memory/MemoryAllocationInfo.class",
                    PatchS50Jar21::patchSparkDirectThreadAlloc);
            }
            case DH_JAR -> {
                patchEntry(entryData, replacements, apply,
                    "com/seibel/distanthorizons/core/multiplayer/client/AbstractFullDataNetworkRequestQueue.class",
                    PatchS50Jar21::patchDhQueueShutdownWarn);
                patchEntry(entryData, replacements, apply,
                    "com/seibel/distanthorizons/core/dataObjects/fullData/sources/FullDataSourceV2.class",
                    PatchS50Jar21::patchDhFullDataSourceV2);
                patchEntry(entryData, replacements, apply,
                    "com/seibel/distanthorizons/common/wrappers/block/ClientBlockStateColorCache.class",
                    PatchS50Jar21::patchDhColorCache);
                patchEntry(entryData, replacements, apply,
                    "com/seibel/distanthorizons/core/dataObjects/render/textures/BlockRenderRegistry.class",
                    PatchS50Jar21::patchDhBlockRenderRegistry);
                patchEntry(entryData, replacements, apply,
                    "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker.class",
                    PatchS50Jar21::patchDhPriorityTaskPicker);
                patchEntry(entryData, replacements, apply,
                    "com/seibel/distanthorizons/common/wrappers/block/BlockStateWrapper.class",
                    PatchS50Jar21::patchDhBlockStateCsvCache);
                patchEntry(entryData, replacements, apply,
                    "com/seibel/distanthorizons/common/wrappers/block/BiomeWrapper.class",
                    PatchS50Jar21::patchDhBiomeWrapper);
                patchEntry(entryData, replacements, apply,
                    "com/seibel/distanthorizons/core/multiplayer/server/ServerPlayerStateManager.class",
                    PatchS50Jar21::patchDhServerPlayerStateManager);
            }
            case LITHIUM_JAR -> patchEntry(entryData, replacements, apply,
                "net/caffeinemc/mods/lithium/common/reflection/ReflectionUtil.class",
                PatchS50Jar21::patchLithiumReflectionUtil);
            case PERFUTILS_JAR -> {
                patchEntry(entryData, replacements, apply,
                    "de/melanx/simplebackups/compression/CompressionBase$CompressionFileVisitor.class",
                    PatchS50Jar21::patchSimpleBackupsRegexCache);
                patchEntry(entryData, replacements, apply,
                    "de/melanx/simplebackups/BackupThread.class",
                    PatchS50Jar21::patchSimpleBackupsBackupThread);
            }
            case SG_JAR -> patchEntry(entryData, replacements, apply,
                "mobius/seedrenderer/dh/ExtendedLod.class",
                PatchS50Jar21::patchSeedGenExtendedLod);
            default -> { return false; }
        }

        if (replacements.isEmpty()) return false;
        if (!apply) return true;

        ByteArrayOutputStream baos = new ByteArrayOutputStream(orig.length + 65536);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry ze : entries) {
                String nm = ze.getName();
                if (isSignatureEntry(nm)) continue;
                byte[] data = replacements.getOrDefault(nm, entryData.get(nm));
                ZipEntry out = new ZipEntry(nm);
                if (ze.getLastModifiedTime() != null) out.setLastModifiedTime(ze.getLastModifiedTime());
                int method = (ze.isDirectory() || ze.getMethod() == ZipEntry.STORED || nm.startsWith("META-INF/jarjar/"))
                    ? ZipEntry.STORED : ZipEntry.DEFLATED;
                out.setMethod(method);
                if (method == ZipEntry.STORED) {
                    out.setSize(data.length);
                    out.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    out.setCrc(crc.getValue());
                }
                zos.putNextEntry(out);
                if (!ze.isDirectory()) zos.write(data);
                zos.closeEntry();
            }
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s50j21tmp");
        Files.write(tmp, baos.toByteArray());
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                last = null;
                break;
            } catch (IOException ex) {
                last = ex;
                Thread.sleep(300);
            }
        }
        if (last != null) {
            Files.deleteIfExists(tmp);
            throw last;
        }
        return true;
    }

    private static void patchEntry(
            Map<String, byte[]> entryData,
            Map<String, byte[]> replacements,
            boolean apply,
            String entryName,
            Transformer fn) throws Exception {
        byte[] raw = entryData.get(entryName);
        if (raw == null) {
            throw new IllegalStateException("Missing expected class entry: " + entryName);
        }
        byte[] out = fn.transform(raw);
        if (out != null) {
            verifyClass(entryName, out);
            replacements.put(entryName, apply ? out : new byte[0]);
            System.out.println("  PATCHED " + entryName);
        }
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode(ASM9);
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    private static byte[] writeClass(byte[] raw, ClassNode cn) {
        // Check zero duplicate (name, desc) fields or methods before writing
        Set<String> fseen = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String k = f.name + ":" + f.desc;
            if (!fseen.add(k)) {
                throw new IllegalStateException("Duplicate field " + k + " in " + cn.name);
            }
        }
        Set<String> mseen = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String k = m.name + m.desc;
            if (!mseen.add(k)) {
                throw new IllegalStateException("Duplicate method " + k + " in " + cn.name);
            }
        }
        ClassReader cr = new ClassReader(raw);
        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void verifyClass(String entryName, byte[] out) throws Exception {
        ClassReader cr = new ClassReader(out);
        int major = ((out[6] & 0xFF) << 8) | (out[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException(entryName + " major version " + major + " > 69");
        }
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        ClassNode check = new ClassNode(ASM9);
        cr.accept(check, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : check.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + check.name + "." + mn.name + mn.desc, ex);
            }
        }
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (name.equals(f.name)) return true;
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (name.equals(m.name) && desc.equals(m.desc)) return true;
        return false;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    private static void insertBeforeClinitReturn(ClassNode cn, InsnList initInsns) {
        MethodNode clinit = null;
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) {
                clinit = m;
                break;
            }
        }
        if (clinit == null) {
            clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(initInsns);
            clinit.instructions.add(new InsnNode(RETURN));
            cn.methods.add(clinit);
            return;
        }
        int inserted = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == RETURN) {
                clinit.instructions.insertBefore(n, cloneInsnList(initInsns));
                inserted++;
            }
        }
        if (inserted == 0) {
            throw new IllegalStateException("No RETURN found in " + cn.name + ".<clinit>");
        }
    }

    private static void insertAtClinitEntry(ClassNode cn, InsnList initInsns) {
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        clinit.instructions.insert(initInsns);
    }

    private static InsnList cloneInsnList(InsnList src) {
        InsnList dst = new InsnList();
        Map<LabelNode, LabelNode> lmap = new HashMap<>();
        for (AbstractInsnNode n = src.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode ln) lmap.put(ln, new LabelNode());
        }
        for (AbstractInsnNode n = src.getFirst(); n != null; n = n.getNext()) {
            dst.add(n.clone(lmap));
        }
        return dst;
    }

    // =========================================================================
    // 1A. Spark: MinecraftServerSparkPlugin.executeSync shutdown safety guard
    // =========================================================================
    private static byte[] patchSparkServerExecuteSync(byte[] raw) {
        ClassNode cn = readClass(raw);
        String srv = "net/minecraft/server/MinecraftServer";
        String helperDesc = "(L" + srv + ";L" + RUNNABLE + ";)V";
        if (hasMethod(cn, "oalgo$executeSyncSafe", helperDesc)) return null;

        MethodNode exec = requireMethod(cn, "executeSync", "(L" + RUNNABLE + ";)V");
        exec.instructions.clear();
        exec.tryCatchBlocks.clear();
        exec.localVariables = null;
        exec.instructions.add(new VarInsnNode(ALOAD, 0));
        exec.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "server", "L" + srv + ";"));
        exec.instructions.add(new VarInsnNode(ALOAD, 1));
        exec.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$executeSyncSafe", helperDesc, false));
        exec.instructions.add(new InsnNode(RETURN));

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$executeSyncSafe", helperDesc, null, null);
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lRet = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, REJ_EX));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new JumpInsnNode(IFNULL, lRet));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new JumpInsnNode(IFNULL, lRet));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, srv, "isStopped", "()Z", false));
        h.instructions.add(new JumpInsnNode(IFNE, lRet));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, srv, "isRunning", "()Z", false));
        h.instructions.add(new JumpInsnNode(IFEQ, lRet));
        h.instructions.add(lTryStart);
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, srv, "executeIfPossible", "(L" + RUNNABLE + ";)V", false));
        h.instructions.add(lTryEnd);
        h.instructions.add(new JumpInsnNode(GOTO, lRet));
        h.instructions.add(lCatch);
        h.instructions.add(new FrameNode(F_FULL, 2, new Object[]{srv, RUNNABLE}, 1, new Object[]{REJ_EX}));
        h.instructions.add(new InsnNode(POP));
        h.instructions.add(lRet);
        h.instructions.add(new FrameNode(F_FULL, 2, new Object[]{srv, RUNNABLE}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(RETURN));
        cn.methods.add(h);
        return writeClass(raw, cn);
    }

    // =========================================================================
    // 1B. Spark: MinecraftClientSparkPlugin.executeSync shutdown safety guard
    // =========================================================================
    private static byte[] patchSparkClientExecuteSync(byte[] raw) {
        ClassNode cn = readClass(raw);
        String mc = "net/minecraft/client/Minecraft";
        String helperDesc = "(L" + mc + ";L" + RUNNABLE + ";)V";
        if (hasMethod(cn, "oalgo$executeSyncSafe", helperDesc)) return null;

        MethodNode exec = requireMethod(cn, "executeSync", "(L" + RUNNABLE + ";)V");
        exec.instructions.clear();
        exec.tryCatchBlocks.clear();
        exec.localVariables = null;
        exec.instructions.add(new VarInsnNode(ALOAD, 0));
        exec.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "minecraft", "L" + mc + ";"));
        exec.instructions.add(new VarInsnNode(ALOAD, 1));
        exec.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$executeSyncSafe", helperDesc, false));
        exec.instructions.add(new InsnNode(RETURN));

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$executeSyncSafe", helperDesc, null, null);
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lRet = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, REJ_EX));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new JumpInsnNode(IFNULL, lRet));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new JumpInsnNode(IFNULL, lRet));
        h.instructions.add(lTryStart);
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, mc, "executeIfPossible", "(L" + RUNNABLE + ";)V", false));
        h.instructions.add(lTryEnd);
        h.instructions.add(new JumpInsnNode(GOTO, lRet));
        h.instructions.add(lCatch);
        h.instructions.add(new FrameNode(F_FULL, 2, new Object[]{mc, RUNNABLE}, 1, new Object[]{REJ_EX}));
        h.instructions.add(new InsnNode(POP));
        h.instructions.add(lRet);
        h.instructions.add(new FrameNode(F_FULL, 2, new Object[]{mc, RUNNABLE}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(RETURN));
        cn.methods.add(h);
        return writeClass(raw, cn);
    }

    // =========================================================================
    // 1C. Spark: MemoryAllocationInfo$PollingTask.run() NaN/Infinity guard
    // =========================================================================
    private static byte[] patchSparkPollingTaskNaN(byte[] raw) {
        ClassNode cn = readClass(raw);
        MethodNode run = requireMethod(cn, "run", "()V");
        for (AbstractInsnNode n = run.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Double".equals(mi.owner) && "isFinite".equals(mi.name)) {
                return null;
            }
        }

        // Find: LLOAD 5; LCONST_0; LCMP; IFLT L_end
        JumpInsnNode iflt = null;
        for (AbstractInsnNode n = run.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == LLOAD && v.var == 5) {
                AbstractInsnNode n1 = nextReal(v);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 != null && n1.getOpcode() == LCONST_0
                        && n2 != null && n2.getOpcode() == LCMP
                        && n3 instanceof JumpInsnNode j && j.getOpcode() == IFLT) {
                    iflt = j;
                    break;
                }
            }
        }
        if (iflt == null) {
            throw new IllegalStateException("Could not find allocatedBytes < 0 check in PollingTask.run");
        }
        LabelNode lEnd = iflt.label;

        // Find DSTORE 9 (allocatedBytesPerSecond)
        VarInsnNode dstore9 = null;
        for (AbstractInsnNode n = iflt.getNext(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == DSTORE && v.var == 9) {
                dstore9 = v;
                break;
            }
        }
        if (dstore9 == null) {
            throw new IllegalStateException("Could not find DSTORE 9 in PollingTask.run");
        }

        // Insert elapsedMillis <= 0L guard jumping to existing L_end
        InsnList g1 = new InsnList();
        g1.add(new VarInsnNode(LLOAD, 7));
        g1.add(new InsnNode(LCONST_0));
        g1.add(new InsnNode(LCMP));
        g1.add(new JumpInsnNode(IFLE, lEnd));
        run.instructions.insert(iflt, g1);

        // Insert !Double.isFinite(bps) guard jumping to existing L_end
        InsnList g2 = new InsnList();
        g2.add(new VarInsnNode(DLOAD, 9));
        g2.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "isFinite", "(D)Z", false));
        g2.add(new JumpInsnNode(IFEQ, lEnd));
        run.instructions.insert(dstore9, g2);

        return writeClass(raw, cn);
    }

    // =========================================================================
    // 1D. Spark: MemoryAllocationInfo.getTotalThreadAllocatedBytes() JDK 25 direct
    // =========================================================================
    private static byte[] patchSparkDirectThreadAlloc(byte[] raw) {
        ClassNode cn = readClass(raw);
        MethodNode m = requireMethod(cn, "getTotalThreadAllocatedBytes", "()J");
        String bean = "com/sun/management/ThreadMXBean";
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && bean.equals(mi.owner) && "getTotalThreadAllocatedBytes".equals(mi.name)) {
                return null;
            }
        }
        int replaced = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f0 && f0.getOpcode() == GETSTATIC
                    && "GET_TOTAL_THREAD_ALLOCATED_BYTES_METHOD".equals(f0.name)) {
                AbstractInsnNode n1 = nextReal(f0);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                AbstractInsnNode n5 = nextReal(n4);
                AbstractInsnNode n6 = nextReal(n5);
                if (n1 instanceof FieldInsnNode f1 && f1.getOpcode() == GETSTATIC && "BEAN".equals(f1.name)
                        && n2 != null && n2.getOpcode() == ICONST_0
                        && n3 instanceof TypeInsnNode t3 && t3.getOpcode() == ANEWARRAY
                        && n4 instanceof MethodInsnNode m4 && "java/lang/reflect/Method".equals(m4.owner) && "invoke".equals(m4.name)
                        && n5 instanceof TypeInsnNode t5 && t5.getOpcode() == CHECKCAST
                        && n6 instanceof MethodInsnNode m6 && "java/lang/Long".equals(m6.owner) && "longValue".equals(m6.name)) {
                    m.instructions.remove(f0);
                    m.instructions.remove(n2);
                    m.instructions.remove(n3);
                    m.instructions.remove(n4);
                    m.instructions.remove(n5);
                    m.instructions.set(n6, new MethodInsnNode(INVOKEINTERFACE, bean, "getTotalThreadAllocatedBytes", "()J", true));
                    replaced++;
                    break;
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 reflective invoke in MemoryAllocationInfo.getTotalThreadAllocatedBytes, got " + replaced);
        }
        return writeClass(raw, cn);
    }

    // =========================================================================
    // 2A. DH: AbstractFullDataNetworkRequestQueue dimension-switch WARN -> DEBUG
    // =========================================================================
    private static byte[] patchDhQueueShutdownWarn(byte[] raw) {
        ClassNode cn = readClass(raw);
        MethodNode m = requireMethod(cn, "lambda$startClosingAsync$0", "(Z)V");
        int changed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && "com/seibel/distanthorizons/core/logging/DhLogger".equals(mi.owner)
                    && "warn".equals(mi.name)
                    && "(Ljava/lang/String;[Ljava/lang/Object;)V".equals(mi.desc)) {
                mi.name = "debug";
                changed++;
            }
        }
        if (changed == 0) return null;
        return writeClass(raw, cn);
    }

    // =========================================================================
    // 2B. DH: FullDataSourceV2 removeUnusedIdsAndRemap + mergeInputTwoByTwoDataColumn
    // =========================================================================
    private static byte[] patchDhFullDataSourceV2(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasField(cn, "oalgo$remapBufTl")) return null;

        String owner = cn.name;
        String idMap = "com/seibel/distanthorizons/core/dataObjects/fullData/FullDataPointIdMap";
        String dpUtil = "com/seibel/distanthorizons/core/util/FullDataPointUtil";
        String lal = "it/unimi/dsi/fastutil/longs/LongArrayList";
        String ial = "it/unimi/dsi/fastutil/ints/IntArrayList";
        String biomeWrap = "com/seibel/distanthorizons/core/wrapperInterfaces/world/IBiomeWrapper";
        String blockWrap = "com/seibel/distanthorizons/core/wrapperInterfaces/block/IBlockStateWrapper";

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$remapBufTl", "L" + TL + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$yListTl", "L" + TL + ";", null, null));

        InsnList cl = new InsnList();
        cl.add(new TypeInsnNode(NEW, TL));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, TL, "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$remapBufTl", "L" + TL + ";"));
        cl.add(new TypeInsnNode(NEW, TL));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, TL, "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$yListTl", "L" + TL + ";"));
        insertBeforeClinitReturn(cn, cl);

        // 1. Replace `new IntArrayList()` in mergeInputTwoByTwoDataColumn with oalgo$borrowYList()
        MethodNode merge = requireMethod(cn, "mergeInputTwoByTwoDataColumn", "(L" + owner + ";II)L" + lal + ";");
        int replacedY = 0;
        for (AbstractInsnNode n = merge.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == NEW && ial.equals(t.desc)) {
                AbstractInsnNode n1 = nextReal(t);
                AbstractInsnNode n2 = nextReal(n1);
                if (n1 != null && n1.getOpcode() == DUP
                        && n2 instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                        && ial.equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)) {
                    merge.instructions.set(t, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$borrowYList", "()L" + ial + ";", false));
                    merge.instructions.remove(n1);
                    merge.instructions.remove(n2);
                    replacedY++;
                    break;
                }
            }
        }
        if (replacedY != 1) {
            throw new IllegalStateException("Expected 1 new IntArrayList() in mergeInputTwoByTwoDataColumn, got " + replacedY);
        }

        // Helper: oalgo$borrowYList() -> IntArrayList
        MethodNode borrowY = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$borrowYList", "()L" + ial + ";", null, null);
        LabelNode lHasList = new LabelNode();
        borrowY.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$yListTl", "L" + TL + ";"));
        borrowY.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "get", "()L" + OBJ + ";", false));
        borrowY.instructions.add(new TypeInsnNode(CHECKCAST, ial));
        borrowY.instructions.add(new VarInsnNode(ASTORE, 0));
        borrowY.instructions.add(new VarInsnNode(ALOAD, 0));
        borrowY.instructions.add(new JumpInsnNode(IFNONNULL, lHasList));
        borrowY.instructions.add(new TypeInsnNode(NEW, ial));
        borrowY.instructions.add(new InsnNode(DUP));
        borrowY.instructions.add(new IntInsnNode(BIPUSH, 64));
        borrowY.instructions.add(new MethodInsnNode(INVOKESPECIAL, ial, "<init>", "(I)V", false));
        borrowY.instructions.add(new VarInsnNode(ASTORE, 0));
        borrowY.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$yListTl", "L" + TL + ";"));
        borrowY.instructions.add(new VarInsnNode(ALOAD, 0));
        borrowY.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "set", "(L" + OBJ + ";)V", false));
        borrowY.instructions.add(new VarInsnNode(ALOAD, 0));
        borrowY.instructions.add(new InsnNode(ARETURN));
        borrowY.instructions.add(lHasList);
        borrowY.instructions.add(new FrameNode(F_FULL, 1, new Object[]{ial}, 0, new Object[]{}));
        borrowY.instructions.add(new VarInsnNode(ALOAD, 0));
        borrowY.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ial, "clear", "()V", false));
        borrowY.instructions.add(new VarInsnNode(ALOAD, 0));
        borrowY.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(borrowY);

        // 2. Replace removeUnusedIdsAndRemap() body -> delegate to oalgo$removeUnusedIdsAndRemap(this)
        MethodNode remapM = requireMethod(cn, "removeUnusedIdsAndRemap", "()V");
        remapM.instructions.clear();
        remapM.tryCatchBlocks.clear();
        remapM.localVariables = null;
        remapM.instructions.add(new VarInsnNode(ALOAD, 0));
        remapM.instructions.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$removeUnusedIdsAndRemap", "(L" + owner + ";)V", false));
        remapM.instructions.add(new InsnNode(RETURN));

        // Helper: oalgo$removeUnusedIdsAndRemap(FullDataSourceV2 self)
        // Locals:
        //  0: self (FullDataSourceV2)
        //  1: origMap (FullDataPointIdMap)
        //  2: mapSize (int)
        //  3: remap (int[])
        //  4: newMap (FullDataPointIdMap)
        //  5: dps (LongArrayList[])
        //  6: usedCount (int)
        //  7: allIdentity (int/boolean)
        //  8: idx (int)
        //  9: col (LongArrayList)
        // 10: sz (int)
        // 11: elems (long[])
        // 12: i (int)
        // 13: oldId (int)
        // 14: newId (int)  / in Pass 2: 13-14 = dp (long), 15 = oldId (int), 16 = newId (int)
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$removeUnusedIdsAndRemap", "(L" + owner + ";)V", null, null);
        InsnList ins = h.instructions;

        LabelNode lRetEarly = new LabelNode();
        LabelNode lHaveBuf = new LabelNode();
        LabelNode lAllocBuf = new LabelNode();
        LabelNode lP1Outer = new LabelNode();
        LabelNode lP1Inner = new LabelNode();
        LabelNode lP1NextI = new LabelNode();
        LabelNode lP1NextCol = new LabelNode();
        LabelNode lP1Done = new LabelNode();
        LabelNode lDoPass2 = new LabelNode();
        LabelNode lP2Outer = new LabelNode();
        LabelNode lP2Inner = new LabelNode();
        LabelNode lP2NextI = new LabelNode();
        LabelNode lP2NextCol = new LabelNode();
        LabelNode lP2Done = new LabelNode();

        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new FieldInsnNode(GETFIELD, owner, "mapping", "L" + idMap + ";"));
        ins.add(new VarInsnNode(ASTORE, 1));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, idMap, "size", "()I", false));
        ins.add(new VarInsnNode(ISTORE, 2));
        ins.add(new VarInsnNode(ILOAD, 2));
        ins.add(new JumpInsnNode(IFLE, lRetEarly));

        ins.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$remapBufTl", "L" + TL + ";"));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "get", "()L" + OBJ + ";", false));
        ins.add(new TypeInsnNode(CHECKCAST, "[I"));
        ins.add(new VarInsnNode(ASTORE, 3));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new JumpInsnNode(IFNULL, lAllocBuf));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new InsnNode(ARRAYLENGTH));
        ins.add(new VarInsnNode(ILOAD, 2));
        ins.add(new JumpInsnNode(IF_ICMPGE, lHaveBuf));

        ins.add(lAllocBuf);
        ins.add(new FrameNode(F_FULL, 4, new Object[]{owner, idMap, INTEGER, "[I"}, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 2));
        ins.add(new IntInsnNode(SIPUSH, 256));
        ins.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        ins.add(new IntInsnNode(NEWARRAY, T_INT));
        ins.add(new VarInsnNode(ASTORE, 3));
        ins.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$remapBufTl", "L" + TL + ";"));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "set", "(L" + OBJ + ";)V", false));

        ins.add(lHaveBuf);
        ins.add(new FrameNode(F_FULL, 4, new Object[]{owner, idMap, INTEGER, "[I"}, 0, new Object[]{}));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new VarInsnNode(ILOAD, 2));
        ins.add(new InsnNode(ICONST_M1));
        ins.add(new MethodInsnNode(INVOKESTATIC, ARRAYS, "fill", "([IIII)V", false));

        ins.add(new FieldInsnNode(GETSTATIC, owner, "DATA_MAP_FOR_REMAPPING_REF", "L" + TL + ";"));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "get", "()L" + OBJ + ";", false));
        ins.add(new TypeInsnNode(CHECKCAST, idMap));
        ins.add(new VarInsnNode(ASTORE, 4));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new FieldInsnNode(GETFIELD, owner, "pos", "J"));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, idMap, "clear", "(J)V", false));

        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new FieldInsnNode(GETFIELD, owner, "dataPoints", "[L" + lal + ";"));
        ins.add(new VarInsnNode(ASTORE, 5));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new VarInsnNode(ISTORE, 6)); // usedCount = 0
        ins.add(new InsnNode(ICONST_1));
        ins.add(new VarInsnNode(ISTORE, 7)); // allIdentity = true
        ins.add(new InsnNode(ICONST_0));
        ins.add(new VarInsnNode(ISTORE, 8)); // idx = 0

        Object[] fP1Outer = new Object[]{owner, idMap, INTEGER, "[I", idMap, "[L" + lal + ";", INTEGER, INTEGER, INTEGER};
        Object[] fP1Inner = new Object[]{owner, idMap, INTEGER, "[I", idMap, "[L" + lal + ";", INTEGER, INTEGER, INTEGER, lal, INTEGER, "[J", INTEGER};

        ins.add(lP1Outer);
        ins.add(new FrameNode(F_FULL, fP1Outer.length, fP1Outer, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 8));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new InsnNode(ARRAYLENGTH));
        ins.add(new JumpInsnNode(IF_ICMPGE, lP1Done));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new VarInsnNode(ILOAD, 8));
        ins.add(new InsnNode(AALOAD));
        ins.add(new VarInsnNode(ASTORE, 9));
        ins.add(new VarInsnNode(ALOAD, 9));
        ins.add(new JumpInsnNode(IFNULL, lP1NextCol));
        ins.add(new VarInsnNode(ALOAD, 9));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, lal, "size", "()I", false));
        ins.add(new VarInsnNode(ISTORE, 10));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new JumpInsnNode(IFLE, lP1NextCol));
        ins.add(new VarInsnNode(ALOAD, 9));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, lal, "elements", "()[J", false));
        ins.add(new VarInsnNode(ASTORE, 11));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new VarInsnNode(ISTORE, 12));

        ins.add(lP1Inner);
        ins.add(new FrameNode(F_FULL, fP1Inner.length, fP1Inner, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 12));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new JumpInsnNode(IF_ICMPGE, lP1NextCol));
        ins.add(new VarInsnNode(ALOAD, 11));
        ins.add(new VarInsnNode(ILOAD, 12));
        ins.add(new InsnNode(LALOAD));
        ins.add(new MethodInsnNode(INVOKESTATIC, dpUtil, "getId", "(J)I", false));
        ins.add(new VarInsnNode(ISTORE, 13));
        ins.add(new VarInsnNode(ILOAD, 13));
        ins.add(new JumpInsnNode(IFLT, lP1NextI));
        ins.add(new VarInsnNode(ILOAD, 13));
        ins.add(new VarInsnNode(ILOAD, 2));
        ins.add(new JumpInsnNode(IF_ICMPGE, lP1NextI));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new VarInsnNode(ILOAD, 13));
        ins.add(new InsnNode(IALOAD));
        ins.add(new InsnNode(ICONST_M1));
        ins.add(new JumpInsnNode(IF_ICMPNE, lP1NextI));

        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new VarInsnNode(ILOAD, 13));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, idMap, "getBiomeWrapper", "(I)L" + biomeWrap + ";", false));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new VarInsnNode(ILOAD, 13));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, idMap, "getBlockStateWrapper", "(I)L" + blockWrap + ";", false));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, idMap, "addIfNotPresentAndGetId", "(L" + biomeWrap + ";L" + blockWrap + ";)I", false));
        ins.add(new VarInsnNode(ISTORE, 14));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new VarInsnNode(ILOAD, 13));
        ins.add(new VarInsnNode(ILOAD, 14));
        ins.add(new InsnNode(IASTORE));
        ins.add(new IincInsnNode(6, 1));
        ins.add(new VarInsnNode(ILOAD, 14));
        ins.add(new VarInsnNode(ILOAD, 13));
        ins.add(new JumpInsnNode(IF_ICMPEQ, lP1NextI));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new VarInsnNode(ISTORE, 7));

        ins.add(lP1NextI);
        ins.add(new FrameNode(F_FULL, fP1Inner.length, fP1Inner, 0, new Object[]{}));
        ins.add(new IincInsnNode(12, 1));
        ins.add(new JumpInsnNode(GOTO, lP1Inner));

        ins.add(lP1NextCol);
        ins.add(new FrameNode(F_FULL, fP1Outer.length, fP1Outer, 0, new Object[]{}));
        ins.add(new IincInsnNode(8, 1));
        ins.add(new JumpInsnNode(GOTO, lP1Outer));

        ins.add(lP1Done);
        ins.add(new FrameNode(F_FULL, fP1Outer.length, fP1Outer, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 6));
        ins.add(new VarInsnNode(ILOAD, 2));
        ins.add(new JumpInsnNode(IF_ICMPNE, lDoPass2));
        ins.add(new VarInsnNode(ILOAD, 7));
        ins.add(new JumpInsnNode(IFEQ, lDoPass2));
        ins.add(new InsnNode(RETURN));

        ins.add(lDoPass2);
        ins.add(new FrameNode(F_FULL, fP1Outer.length, fP1Outer, 0, new Object[]{}));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new FieldInsnNode(GETFIELD, owner, "pos", "J"));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, idMap, "clear", "(J)V", false));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, idMap, "addAll", "(L" + idMap + ";)V", false));

        ins.add(new InsnNode(ICONST_0));
        ins.add(new VarInsnNode(ISTORE, 8));

        ins.add(lP2Outer);
        ins.add(new FrameNode(F_FULL, fP1Outer.length, fP1Outer, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 8));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new InsnNode(ARRAYLENGTH));
        ins.add(new JumpInsnNode(IF_ICMPGE, lP2Done));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new VarInsnNode(ILOAD, 8));
        ins.add(new InsnNode(AALOAD));
        ins.add(new VarInsnNode(ASTORE, 9));
        ins.add(new VarInsnNode(ALOAD, 9));
        ins.add(new JumpInsnNode(IFNULL, lP2NextCol));
        ins.add(new VarInsnNode(ALOAD, 9));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, lal, "size", "()I", false));
        ins.add(new VarInsnNode(ISTORE, 10));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new JumpInsnNode(IFLE, lP2NextCol));
        ins.add(new VarInsnNode(ALOAD, 9));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, lal, "elements", "()[J", false));
        ins.add(new VarInsnNode(ASTORE, 11));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new VarInsnNode(ISTORE, 12));

        ins.add(lP2Inner);
        ins.add(new FrameNode(F_FULL, fP1Inner.length, fP1Inner, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 12));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new JumpInsnNode(IF_ICMPGE, lP2NextCol));
        ins.add(new VarInsnNode(ALOAD, 11));
        ins.add(new VarInsnNode(ILOAD, 12));
        ins.add(new InsnNode(LALOAD));
        ins.add(new VarInsnNode(LSTORE, 13));
        ins.add(new VarInsnNode(LLOAD, 13));
        ins.add(new MethodInsnNode(INVOKESTATIC, dpUtil, "getId", "(J)I", false));
        ins.add(new VarInsnNode(ISTORE, 15));
        ins.add(new VarInsnNode(ILOAD, 15));
        ins.add(new JumpInsnNode(IFLT, lP2NextI));
        ins.add(new VarInsnNode(ILOAD, 15));
        ins.add(new VarInsnNode(ILOAD, 2));
        ins.add(new JumpInsnNode(IF_ICMPGE, lP2NextI));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new VarInsnNode(ILOAD, 15));
        ins.add(new InsnNode(IALOAD));
        ins.add(new VarInsnNode(ISTORE, 16));
        ins.add(new VarInsnNode(ILOAD, 16));
        ins.add(new VarInsnNode(ILOAD, 15));
        ins.add(new JumpInsnNode(IF_ICMPEQ, lP2NextI));
        ins.add(new VarInsnNode(ALOAD, 11));
        ins.add(new VarInsnNode(ILOAD, 12));
        ins.add(new VarInsnNode(LLOAD, 13));
        ins.add(new VarInsnNode(ILOAD, 16));
        ins.add(new MethodInsnNode(INVOKESTATIC, dpUtil, "setId", "(JI)J", false));
        ins.add(new InsnNode(LASTORE));

        ins.add(lP2NextI);
        ins.add(new FrameNode(F_FULL, fP1Inner.length, fP1Inner, 0, new Object[]{}));
        ins.add(new IincInsnNode(12, 1));
        ins.add(new JumpInsnNode(GOTO, lP2Inner));

        ins.add(lP2NextCol);
        ins.add(new FrameNode(F_FULL, fP1Outer.length, fP1Outer, 0, new Object[]{}));
        ins.add(new IincInsnNode(8, 1));
        ins.add(new JumpInsnNode(GOTO, lP2Outer));

        ins.add(lP2Done);
        ins.add(new FrameNode(F_FULL, fP1Outer.length, fP1Outer, 0, new Object[]{}));
        ins.add(new InsnNode(RETURN));

        ins.add(lRetEarly);
        ins.add(new FrameNode(F_FULL, 3, new Object[]{owner, idMap, INTEGER}, 0, new Object[]{}));
        ins.add(new InsnNode(RETURN));
        cn.methods.add(h);

        return writeClass(raw, cn);
    }

    // =========================================================================
    // 2C. DH: ClientBlockStateColorCache lock-free sets + ThreadLocal scratch pos
    // =========================================================================
    private static byte[] patchDhColorCache(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasField(cn, "oalgo$brokenConcurrent")) return null;

        String owner = cn.name;
        String dhPos = "com/seibel/distanthorizons/core/pos/blockPos/DhBlockPos";
        String dhPosMut = "com/seibel/distanthorizons/core/pos/blockPos/DhBlockPosMutable";

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$brokenConcurrent", "L" + SET + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$needLevelConcurrent", "L" + SET + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$hasBroken", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$hasNeedLevel", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$scratchPosTl", "L" + TL + ";", null, null));

        InsnList cl = new InsnList();
        cl.add(new MethodInsnNode(INVOKESTATIC, CHM, "newKeySet", "()L" + CHM_KEYSET + ";", false));
        cl.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$brokenConcurrent", "L" + SET + ";"));
        cl.add(new MethodInsnNode(INVOKESTATIC, CHM, "newKeySet", "()L" + CHM_KEYSET + ";", false));
        cl.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$needLevelConcurrent", "L" + SET + ";"));
        cl.add(new TypeInsnNode(NEW, TL));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, TL, "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$scratchPosTl", "L" + TL + ";"));
        insertBeforeClinitReturn(cn, cl);

        // Rewrite oalgo$syncContains (remove ACC_SYNCHRONIZED)
        MethodNode sc = requireMethod(cn, "oalgo$syncContains", "(L" + HASHSET + ";L" + OBJ + ";)Z");
        sc.access &= ~ACC_SYNCHRONIZED;
        sc.instructions.clear();
        sc.tryCatchBlocks.clear();
        sc.localVariables = null;
        LabelNode scFalse = new LabelNode();
        LabelNode scCheckNeed = new LabelNode();
        sc.instructions.add(new VarInsnNode(ALOAD, 1));
        sc.instructions.add(new JumpInsnNode(IFNULL, scFalse));
        sc.instructions.add(new VarInsnNode(ALOAD, 0));
        sc.instructions.add(new FieldInsnNode(GETSTATIC, owner, "BROKEN_BLOCK_STATES", "L" + HASHSET + ";"));
        sc.instructions.add(new JumpInsnNode(IF_ACMPNE, scCheckNeed));
        sc.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$hasBroken", "Z"));
        sc.instructions.add(new JumpInsnNode(IFEQ, scFalse));
        sc.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$brokenConcurrent", "L" + SET + ";"));
        sc.instructions.add(new VarInsnNode(ALOAD, 1));
        sc.instructions.add(new MethodInsnNode(INVOKEINTERFACE, SET, "contains", "(L" + OBJ + ";)Z", true));
        sc.instructions.add(new InsnNode(IRETURN));
        sc.instructions.add(scCheckNeed);
        sc.instructions.add(new FrameNode(F_FULL, 2, new Object[]{HASHSET, OBJ}, 0, new Object[]{}));
        sc.instructions.add(new VarInsnNode(ALOAD, 0));
        sc.instructions.add(new FieldInsnNode(GETSTATIC, owner, "BLOCK_STATES_THAT_NEED_LEVEL", "L" + HASHSET + ";"));
        sc.instructions.add(new JumpInsnNode(IF_ACMPNE, scFalse));
        sc.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$hasNeedLevel", "Z"));
        sc.instructions.add(new JumpInsnNode(IFEQ, scFalse));
        sc.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$needLevelConcurrent", "L" + SET + ";"));
        sc.instructions.add(new VarInsnNode(ALOAD, 1));
        sc.instructions.add(new MethodInsnNode(INVOKEINTERFACE, SET, "contains", "(L" + OBJ + ";)Z", true));
        sc.instructions.add(new InsnNode(IRETURN));
        sc.instructions.add(scFalse);
        sc.instructions.add(new FrameNode(F_FULL, 2, new Object[]{HASHSET, OBJ}, 0, new Object[]{}));
        sc.instructions.add(new InsnNode(ICONST_0));
        sc.instructions.add(new InsnNode(IRETURN));

        // Rewrite oalgo$syncAdd (remove ACC_SYNCHRONIZED, add BEFORE volatile store!)
        MethodNode sa = requireMethod(cn, "oalgo$syncAdd", "(L" + HASHSET + ";L" + OBJ + ";)Z");
        sa.access &= ~ACC_SYNCHRONIZED;
        sa.instructions.clear();
        sa.tryCatchBlocks.clear();
        sa.localVariables = null;
        LabelNode saFalse = new LabelNode();
        LabelNode saCheckNeed = new LabelNode();
        sa.instructions.add(new VarInsnNode(ALOAD, 1));
        sa.instructions.add(new JumpInsnNode(IFNULL, saFalse));
        sa.instructions.add(new VarInsnNode(ALOAD, 0));
        sa.instructions.add(new FieldInsnNode(GETSTATIC, owner, "BROKEN_BLOCK_STATES", "L" + HASHSET + ";"));
        sa.instructions.add(new JumpInsnNode(IF_ACMPNE, saCheckNeed));
        sa.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$brokenConcurrent", "L" + SET + ";"));
        sa.instructions.add(new VarInsnNode(ALOAD, 1));
        sa.instructions.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(L" + OBJ + ";)Z", true));
        sa.instructions.add(new InsnNode(ICONST_1));
        sa.instructions.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$hasBroken", "Z"));
        sa.instructions.add(new InsnNode(IRETURN));
        sa.instructions.add(saCheckNeed);
        sa.instructions.add(new FrameNode(F_FULL, 2, new Object[]{HASHSET, OBJ}, 0, new Object[]{}));
        sa.instructions.add(new VarInsnNode(ALOAD, 0));
        sa.instructions.add(new FieldInsnNode(GETSTATIC, owner, "BLOCK_STATES_THAT_NEED_LEVEL", "L" + HASHSET + ";"));
        sa.instructions.add(new JumpInsnNode(IF_ACMPNE, saFalse));
        sa.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$needLevelConcurrent", "L" + SET + ";"));
        sa.instructions.add(new VarInsnNode(ALOAD, 1));
        sa.instructions.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(L" + OBJ + ";)Z", true));
        sa.instructions.add(new InsnNode(ICONST_1));
        sa.instructions.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$hasNeedLevel", "Z"));
        sa.instructions.add(new InsnNode(IRETURN));
        sa.instructions.add(saFalse);
        sa.instructions.add(new FrameNode(F_FULL, 2, new Object[]{HASHSET, OBJ}, 0, new Object[]{}));
        sa.instructions.add(new InsnNode(ICONST_0));
        sa.instructions.add(new InsnNode(IRETURN));

        // Add oalgo$borrowPos(DhBlockPos) -> DhBlockPosMutable
        MethodNode bp = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$borrowPos", "(L" + dhPos + ";)L" + dhPosMut + ";", null, null);
        LabelNode lHavePos = new LabelNode();
        bp.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$scratchPosTl", "L" + TL + ";"));
        bp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "get", "()L" + OBJ + ";", false));
        bp.instructions.add(new TypeInsnNode(CHECKCAST, dhPosMut));
        bp.instructions.add(new VarInsnNode(ASTORE, 1));
        bp.instructions.add(new VarInsnNode(ALOAD, 1));
        bp.instructions.add(new JumpInsnNode(IFNONNULL, lHavePos));
        bp.instructions.add(new TypeInsnNode(NEW, dhPosMut));
        bp.instructions.add(new InsnNode(DUP));
        bp.instructions.add(new MethodInsnNode(INVOKESPECIAL, dhPosMut, "<init>", "()V", false));
        bp.instructions.add(new VarInsnNode(ASTORE, 1));
        bp.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$scratchPosTl", "L" + TL + ";"));
        bp.instructions.add(new VarInsnNode(ALOAD, 1));
        bp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TL, "set", "(L" + OBJ + ";)V", false));
        bp.instructions.add(lHavePos);
        bp.instructions.add(new FrameNode(F_FULL, 2, new Object[]{dhPos, dhPosMut}, 0, new Object[]{}));
        bp.instructions.add(new VarInsnNode(ALOAD, 1));
        bp.instructions.add(new VarInsnNode(ALOAD, 0));
        bp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dhPos, "getX", "()I", false));
        bp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dhPosMut, "setX", "(I)V", false));
        bp.instructions.add(new VarInsnNode(ALOAD, 1));
        bp.instructions.add(new VarInsnNode(ALOAD, 0));
        bp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dhPos, "getY", "()I", false));
        bp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dhPosMut, "setY", "(I)V", false));
        bp.instructions.add(new VarInsnNode(ALOAD, 1));
        bp.instructions.add(new VarInsnNode(ALOAD, 0));
        bp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dhPos, "getZ", "()I", false));
        bp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dhPosMut, "setZ", "(I)V", false));
        bp.instructions.add(new VarInsnNode(ALOAD, 1));
        bp.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(bp);

        // Replace `new DhBlockPosMutable(pos)` in getColor with `oalgo$borrowPos(pos)`
        MethodNode gc = requireMethod(cn, "getColor",
            "(Lcom/seibel/distanthorizons/common/wrappers/block/BiomeWrapper;"
            + "Lcom/seibel/distanthorizons/core/dataObjects/fullData/sources/FullDataSourceV2;"
            + "L" + dhPos + ";Z)I");
        int rep = 0;
        for (AbstractInsnNode n = gc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == NEW && dhPosMut.equals(t.desc)) {
                AbstractInsnNode n1 = nextReal(t);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 != null && n1.getOpcode() == DUP
                        && n2 instanceof VarInsnNode v2 && v2.getOpcode() == ALOAD && v2.var == 3
                        && n3 instanceof MethodInsnNode m3 && m3.getOpcode() == INVOKESPECIAL
                        && dhPosMut.equals(m3.owner) && "<init>".equals(m3.name) && ("(L" + dhPos + ";)V").equals(m3.desc)) {
                    gc.instructions.remove(t);
                    gc.instructions.remove(n1);
                    gc.instructions.set(n3, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$borrowPos", "(L" + dhPos + ";)L" + dhPosMut + ";", false));
                    rep++;
                    break;
                }
            }
        }
        if (rep != 1) {
            throw new IllegalStateException("Expected 1 new DhBlockPosMutable(pos) in ClientBlockStateColorCache.getColor, got " + rep);
        }

        return writeClass(raw, cn);
    }

    // =========================================================================
    // 2D. DH: BlockRenderRegistry lock-free volatile BlockRenderSet[] snapshot
    // =========================================================================
    private static byte[] patchDhBlockRenderRegistry(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasField(cn, "oalgo$renderSetsSnap")) return null;

        String owner = cn.name;
        String rset = "com/seibel/distanthorizons/core/dataObjects/render/textures/BlockRenderSet";
        String rsetArr = "[L" + rset + ";";

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$renderSetsSnap", rsetArr, null, null));

        // Helper: private void oalgo$syncRenderSetsSnap()
        MethodNode sync = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$syncRenderSetsSnap", "()V", null, null);
        sync.instructions.add(new VarInsnNode(ALOAD, 0));
        sync.instructions.add(new FieldInsnNode(GETFIELD, owner, "renderSetsById", "L" + ARRAYLIST + ";"));
        sync.instructions.add(new VarInsnNode(ASTORE, 1));
        sync.instructions.add(new VarInsnNode(ALOAD, 0));
        sync.instructions.add(new VarInsnNode(ALOAD, 1));
        sync.instructions.add(new VarInsnNode(ALOAD, 1));
        sync.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAYLIST, "size", "()I", false));
        sync.instructions.add(new TypeInsnNode(ANEWARRAY, rset));
        sync.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAYLIST, "toArray", "([L" + OBJ + ";)[L" + OBJ + ";", false));
        sync.instructions.add(new TypeInsnNode(CHECKCAST, rsetArr));
        sync.instructions.add(new FieldInsnNode(PUTFIELD, owner, "oalgo$renderSetsSnap", rsetArr));
        sync.instructions.add(new InsnNode(RETURN));
        cn.methods.add(sync);

        // Hook every `renderSetsById.add(...)` + POP in <init>, registerBlockState, clear
        for (String mname : new String[]{"<init>", "registerBlockState", "clear"}) {
            MethodNode target = null;
            for (MethodNode m : cn.methods) {
                if (mname.equals(m.name)) { target = m; break; }
            }
            if (target == null) throw new IllegalStateException("Missing method " + mname + " in BlockRenderRegistry");
            int hooks = 0;
            for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD && "renderSetsById".equals(fi.name)) {
                    // Find subsequent ArrayList method on this renderSetsById receiver
                    AbstractInsnNode cur = nextReal(fi);
                    int steps = 0;
                    while (cur != null && steps < 40) {
                        if (cur instanceof MethodInsnNode mi && ARRAYLIST.equals(mi.owner)) {
                            if ("add".equals(mi.name)) {
                                AbstractInsnNode afterAdd = nextReal(mi);
                                AbstractInsnNode anchor = (afterAdd != null && afterAdd.getOpcode() == POP) ? afterAdd : mi;
                                InsnList call = new InsnList();
                                call.add(new VarInsnNode(ALOAD, 0));
                                call.add(new MethodInsnNode(INVOKESPECIAL, owner, "oalgo$syncRenderSetsSnap", "()V", false));
                                target.instructions.insert(anchor, call);
                                hooks++;
                            }
                            break;
                        }
                        if (cur instanceof JumpInsnNode || cur.getOpcode() == RETURN || cur.getOpcode() == ARETURN) break;
                        cur = nextReal(cur);
                        steps++;
                    }
                }
            }
            if (hooks != 1) {
                throw new IllegalStateException("Expected 1 renderSetsById.add hook in BlockRenderRegistry." + mname + ", got " + hooks);
            }
        }

        // Rewrite getRenderSet(int) to lock-free volatile array load
        MethodNode grs = requireMethod(cn, "getRenderSet", "(I)L" + rset + ";");
        grs.access &= ~ACC_SYNCHRONIZED;
        grs.instructions.clear();
        grs.tryCatchBlocks.clear();
        grs.localVariables = null;
        LabelNode lNull = new LabelNode();
        grs.instructions.add(new VarInsnNode(ALOAD, 0));
        grs.instructions.add(new FieldInsnNode(GETFIELD, owner, "oalgo$renderSetsSnap", rsetArr));
        grs.instructions.add(new VarInsnNode(ASTORE, 2));
        grs.instructions.add(new VarInsnNode(ALOAD, 2));
        grs.instructions.add(new JumpInsnNode(IFNULL, lNull));
        grs.instructions.add(new VarInsnNode(ILOAD, 1));
        grs.instructions.add(new JumpInsnNode(IFLE, lNull));
        grs.instructions.add(new VarInsnNode(ILOAD, 1));
        grs.instructions.add(new VarInsnNode(ALOAD, 2));
        grs.instructions.add(new InsnNode(ARRAYLENGTH));
        grs.instructions.add(new JumpInsnNode(IF_ICMPGE, lNull));
        grs.instructions.add(new VarInsnNode(ALOAD, 2));
        grs.instructions.add(new VarInsnNode(ILOAD, 1));
        grs.instructions.add(new InsnNode(AALOAD));
        grs.instructions.add(new InsnNode(ARETURN));
        grs.instructions.add(lNull);
        grs.instructions.add(new FrameNode(F_FULL, 3, new Object[]{owner, INTEGER, rsetArr}, 0, new Object[]{}));
        grs.instructions.add(new InsnNode(ACONST_NULL));
        grs.instructions.add(new InsnNode(ARETURN));

        return writeClass(raw, cn);
    }

    // =========================================================================
    // 2E. DH: PriorityTaskPicker zero-stream snapshotted insertion sort
    // =========================================================================
    private static byte[] patchDhPriorityTaskPicker(byte[] raw) {
        ClassNode cn = readClass(raw);
        String helperDesc = "(L" + ARRAYLIST + ";)L" + ITERATOR + ";";
        if (hasMethod(cn, "oalgo$sortedExecutorsIterator", helperDesc)) return null;

        String owner = cn.name;
        String execCls = "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor";
        String execArr = "[L" + execCls + ";";
        String atomLong = "java/util/concurrent/atomic/AtomicLong";

        MethodNode m = requireMethod(cn, "getExecutorIteratorSortedByShortestTotalRunTime", "()L" + ITERATOR + ";");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new FieldInsnNode(GETFIELD, owner, "executors", "L" + ARRAYLIST + ";"));
        m.instructions.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$sortedExecutorsIterator", helperDesc, false));
        m.instructions.add(new InsnNode(ARETURN));

        // Locals:
        // 0: list (ArrayList)
        // 1: n (int)
        // 2: arr (Executor[])
        // 3: prios (int[])
        // 4: times (long[])
        // 5: i (int)
        // 6: keyExec (Executor)
        // 7: keyPrio (int)
        // 8-9: keyTime (long)
        // 10: j (int)
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$sortedExecutorsIterator", helperDesc, null, null);
        InsnList ins = h.instructions;

        LabelNode lNotEmpty = new LabelNode();
        LabelNode lMulti = new LabelNode();
        LabelNode lSnapLoop = new LabelNode();
        LabelNode lSnapDone = new LabelNode();
        LabelNode lSortOuter = new LabelNode();
        LabelNode lSortInner = new LabelNode();
        LabelNode lShift = new LabelNode();
        LabelNode lPlace = new LabelNode();
        LabelNode lSortDone = new LabelNode();

        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAYLIST, "size", "()I", false));
        ins.add(new VarInsnNode(ISTORE, 1));
        ins.add(new VarInsnNode(ILOAD, 1));
        ins.add(new JumpInsnNode(IFNE, lNotEmpty));
        ins.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "emptyIterator", "()L" + ITERATOR + ";", false));
        ins.add(new InsnNode(ARETURN));

        ins.add(lNotEmpty);
        ins.add(new FrameNode(F_FULL, 2, new Object[]{ARRAYLIST, INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new VarInsnNode(ILOAD, 1));
        ins.add(new TypeInsnNode(ANEWARRAY, execCls));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAYLIST, "toArray", "([L" + OBJ + ";)[L" + OBJ + ";", false));
        ins.add(new TypeInsnNode(CHECKCAST, execArr));
        ins.add(new VarInsnNode(ASTORE, 2));
        ins.add(new VarInsnNode(ILOAD, 1));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new JumpInsnNode(IF_ICMPGT, lMulti));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new MethodInsnNode(INVOKESTATIC, ARRAYS, "asList", "([L" + OBJ + ";)L" + LIST + ";", false));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "iterator", "()L" + ITERATOR + ";", true));
        ins.add(new InsnNode(ARETURN));

        ins.add(lMulti);
        ins.add(new FrameNode(F_FULL, 3, new Object[]{ARRAYLIST, INTEGER, execArr}, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 1));
        ins.add(new IntInsnNode(NEWARRAY, T_INT));
        ins.add(new VarInsnNode(ASTORE, 3));
        ins.add(new VarInsnNode(ILOAD, 1));
        ins.add(new IntInsnNode(NEWARRAY, T_LONG));
        ins.add(new VarInsnNode(ASTORE, 4));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new VarInsnNode(ISTORE, 5));

        Object[] fSnap = new Object[]{ARRAYLIST, INTEGER, execArr, "[I", "[J", INTEGER};
        Object[] fInner = new Object[]{ARRAYLIST, INTEGER, execArr, "[I", "[J", INTEGER, execCls, INTEGER, LONG, INTEGER};

        ins.add(lSnapLoop);
        ins.add(new FrameNode(F_FULL, fSnap.length, fSnap, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 5));
        ins.add(new VarInsnNode(ILOAD, 1));
        ins.add(new JumpInsnNode(IF_ICMPGE, lSnapDone));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new VarInsnNode(ILOAD, 5));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new VarInsnNode(ILOAD, 5));
        ins.add(new InsnNode(AALOAD));
        ins.add(new MethodInsnNode(INVOKESTATIC, execCls, "access$100", "(L" + execCls + ";)I", false));
        ins.add(new InsnNode(IASTORE));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new VarInsnNode(ILOAD, 5));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new VarInsnNode(ILOAD, 5));
        ins.add(new InsnNode(AALOAD));
        ins.add(new MethodInsnNode(INVOKESTATIC, execCls, "access$200", "(L" + execCls + ";)L" + atomLong + ";", false));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, atomLong, "get", "()J", false));
        ins.add(new InsnNode(LASTORE));
        ins.add(new IincInsnNode(5, 1));
        ins.add(new JumpInsnNode(GOTO, lSnapLoop));

        ins.add(lSnapDone);
        ins.add(new FrameNode(F_FULL, fSnap.length, fSnap, 0, new Object[]{}));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new VarInsnNode(ISTORE, 5));

        ins.add(lSortOuter);
        ins.add(new FrameNode(F_FULL, fSnap.length, fSnap, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 5));
        ins.add(new VarInsnNode(ILOAD, 1));
        ins.add(new JumpInsnNode(IF_ICMPGE, lSortDone));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new VarInsnNode(ILOAD, 5));
        ins.add(new InsnNode(AALOAD));
        ins.add(new VarInsnNode(ASTORE, 6));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new VarInsnNode(ILOAD, 5));
        ins.add(new InsnNode(IALOAD));
        ins.add(new VarInsnNode(ISTORE, 7));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new VarInsnNode(ILOAD, 5));
        ins.add(new InsnNode(LALOAD));
        ins.add(new VarInsnNode(LSTORE, 8));
        ins.add(new VarInsnNode(ILOAD, 5));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new InsnNode(ISUB));
        ins.add(new VarInsnNode(ISTORE, 10));

        ins.add(lSortInner);
        ins.add(new FrameNode(F_FULL, fInner.length, fInner, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new JumpInsnNode(IFLT, lPlace));
        // Shift if prios[j] < keyPrio OR (prios[j] == keyPrio && times[j] > keyTime)
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new InsnNode(IALOAD));
        ins.add(new VarInsnNode(ILOAD, 7));
        ins.add(new JumpInsnNode(IF_ICMPLT, lShift));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new InsnNode(IALOAD));
        ins.add(new VarInsnNode(ILOAD, 7));
        ins.add(new JumpInsnNode(IF_ICMPNE, lPlace));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new InsnNode(LALOAD));
        ins.add(new VarInsnNode(LLOAD, 8));
        ins.add(new InsnNode(LCMP));
        ins.add(new JumpInsnNode(IFLE, lPlace));

        ins.add(lShift);
        ins.add(new FrameNode(F_FULL, fInner.length, fInner, 0, new Object[]{}));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new InsnNode(IADD));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new InsnNode(AALOAD));
        ins.add(new InsnNode(AASTORE));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new InsnNode(IADD));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new InsnNode(IALOAD));
        ins.add(new InsnNode(IASTORE));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new InsnNode(IADD));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new InsnNode(LALOAD));
        ins.add(new InsnNode(LASTORE));
        ins.add(new IincInsnNode(10, -1));
        ins.add(new JumpInsnNode(GOTO, lSortInner));

        ins.add(lPlace);
        ins.add(new FrameNode(F_FULL, fInner.length, fInner, 0, new Object[]{}));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new InsnNode(IADD));
        ins.add(new VarInsnNode(ALOAD, 6));
        ins.add(new InsnNode(AASTORE));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new InsnNode(IADD));
        ins.add(new VarInsnNode(ILOAD, 7));
        ins.add(new InsnNode(IASTORE));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new VarInsnNode(ILOAD, 10));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new InsnNode(IADD));
        ins.add(new VarInsnNode(LLOAD, 8));
        ins.add(new InsnNode(LASTORE));
        ins.add(new IincInsnNode(5, 1));
        ins.add(new JumpInsnNode(GOTO, lSortOuter));

        ins.add(lSortDone);
        ins.add(new FrameNode(F_FULL, fSnap.length, fSnap, 0, new Object[]{}));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new MethodInsnNode(INVOKESTATIC, ARRAYS, "asList", "([L" + OBJ + ";)L" + LIST + ";", false));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "iterator", "()L" + ITERATOR + ";", true));
        ins.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        return writeClass(raw, cn);
    }

    // =========================================================================
    // 2F. DH: BlockStateWrapper cached CSV parsing for blockTagInCsv / blockSerialInCsv
    // =========================================================================
    private static byte[] patchDhBlockStateCsvCache(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasField(cn, "oalgo$serialCsvCache")) return null;

        String owner = cn.name;
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$tagCsvCache", "L" + CHM + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$serialCsvCache", "L" + CHM + ";", null, null));

        // IMPORTANT: insert at <clinit> ENTRY so maps exist BEFORE `AIR = new BlockStateWrapper(...)`!
        InsnList cl = new InsnList();
        cl.add(new TypeInsnNode(NEW, CHM));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$tagCsvCache", "L" + CHM + ";"));
        cl.add(new TypeInsnNode(NEW, CHM));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$serialCsvCache", "L" + CHM + ";"));
        insertAtClinitEntry(cn, cl);

        // Helper 1: oalgo$getTagCsvList(String csv) -> List<String>
        MethodNode tagHelper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$getTagCsvList", "(L" + STR + ";)L" + LIST + ";", null, null);
        LabelNode thMiss = new LabelNode();
        LabelNode thStore = new LabelNode();
        tagHelper.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$tagCsvCache", "L" + CHM + ";"));
        tagHelper.instructions.add(new VarInsnNode(ALOAD, 0));
        tagHelper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
        tagHelper.instructions.add(new TypeInsnNode(CHECKCAST, LIST));
        tagHelper.instructions.add(new VarInsnNode(ASTORE, 1));
        tagHelper.instructions.add(new VarInsnNode(ALOAD, 1));
        tagHelper.instructions.add(new JumpInsnNode(IFNULL, thMiss));
        tagHelper.instructions.add(new VarInsnNode(ALOAD, 1));
        tagHelper.instructions.add(new InsnNode(ARETURN));
        tagHelper.instructions.add(thMiss);
        tagHelper.instructions.add(new FrameNode(F_FULL, 2, new Object[]{STR, LIST}, 0, new Object[]{}));
        tagHelper.instructions.add(new VarInsnNode(ALOAD, 0));
        tagHelper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "toLowerCase", "()L" + STR + ";", false));
        tagHelper.instructions.add(new LdcInsnNode(","));
        tagHelper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "split", "(L" + STR + ";)[L" + STR + ";", false));
        tagHelper.instructions.add(new MethodInsnNode(INVOKESTATIC, ARRAYS, "asList", "([L" + OBJ + ";)L" + LIST + ";", false));
        tagHelper.instructions.add(new VarInsnNode(ASTORE, 1));
        tagHelper.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$tagCsvCache", "L" + CHM + ";"));
        tagHelper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "size", "()I", false));
        tagHelper.instructions.add(new IntInsnNode(SIPUSH, 128));
        tagHelper.instructions.add(new JumpInsnNode(IF_ICMPLT, thStore));
        tagHelper.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$tagCsvCache", "L" + CHM + ";"));
        tagHelper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
        tagHelper.instructions.add(thStore);
        tagHelper.instructions.add(new FrameNode(F_FULL, 2, new Object[]{STR, LIST}, 0, new Object[]{}));
        tagHelper.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$tagCsvCache", "L" + CHM + ";"));
        tagHelper.instructions.add(new VarInsnNode(ALOAD, 0));
        tagHelper.instructions.add(new VarInsnNode(ALOAD, 1));
        tagHelper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
        tagHelper.instructions.add(new InsnNode(POP));
        tagHelper.instructions.add(new VarInsnNode(ALOAD, 1));
        tagHelper.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(tagHelper);

        // Replace `toLowerCase(); astore 1; aload 1; ldc ","; split(","); Arrays.asList` in blockTagInCsv
        MethodNode bt = requireMethod(cn, "blockTagInCsv", "(Lnet/minecraft/world/level/block/state/BlockState;L" + STR + ";)Z");
        int btRep = 0;
        for (AbstractInsnNode n = bt.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 1) {
                AbstractInsnNode n1 = nextReal(v0);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                AbstractInsnNode n5 = nextReal(n4);
                AbstractInsnNode n6 = nextReal(n5);
                if (n1 instanceof MethodInsnNode m1 && STR.equals(m1.owner) && "toLowerCase".equals(m1.name)
                        && n2 instanceof VarInsnNode v2 && v2.getOpcode() == ASTORE && v2.var == 1
                        && n3 instanceof VarInsnNode v3 && v3.getOpcode() == ALOAD && v3.var == 1
                        && n4 instanceof LdcInsnNode l4 && ",".equals(l4.cst)
                        && n5 instanceof MethodInsnNode m5 && STR.equals(m5.owner) && "split".equals(m5.name)
                        && n6 instanceof MethodInsnNode m6 && ARRAYS.equals(m6.owner) && "asList".equals(m6.name)) {
                    bt.instructions.remove(n1);
                    bt.instructions.remove(n2);
                    bt.instructions.remove(n3);
                    bt.instructions.remove(n4);
                    bt.instructions.remove(n5);
                    bt.instructions.set(n6, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$getTagCsvList", "(L" + STR + ";)L" + LIST + ";", false));
                    btRep++;
                    break;
                }
            }
        }
        if (btRep != 1) {
            throw new IllegalStateException("Expected 1 CSV split in BlockStateWrapper.blockTagInCsv, got " + btRep);
        }

        // Helper 2: oalgo$getSerialCsvTokens(String csv) -> String[] (non-blank lowercase entries)
        String strArr = "[L" + STR + ";";
        MethodNode sh = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$getSerialCsvTokens", "(L" + STR + ";)" + strArr, null, null);
        InsnList si = sh.instructions;
        LabelNode shMiss = new LabelNode();
        LabelNode shLoop = new LabelNode();
        LabelNode shSkip = new LabelNode();
        LabelNode shDoneLoop = new LabelNode();
        LabelNode shStore = new LabelNode();
        si.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$serialCsvCache", "L" + CHM + ";"));
        si.add(new VarInsnNode(ALOAD, 0));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
        si.add(new TypeInsnNode(CHECKCAST, strArr));
        si.add(new VarInsnNode(ASTORE, 1));
        si.add(new VarInsnNode(ALOAD, 1));
        si.add(new JumpInsnNode(IFNULL, shMiss));
        si.add(new VarInsnNode(ALOAD, 1));
        si.add(new InsnNode(ARETURN));

        si.add(shMiss);
        si.add(new FrameNode(F_FULL, 2, new Object[]{STR, strArr}, 0, new Object[]{}));
        si.add(new VarInsnNode(ALOAD, 0));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "toLowerCase", "()L" + STR + ";", false));
        si.add(new LdcInsnNode(","));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "split", "(L" + STR + ";)" + strArr, false));
        si.add(new VarInsnNode(ASTORE, 2)); // rawParts
        si.add(new TypeInsnNode(NEW, ARRAYLIST));
        si.add(new InsnNode(DUP));
        si.add(new VarInsnNode(ALOAD, 2));
        si.add(new InsnNode(ARRAYLENGTH));
        si.add(new MethodInsnNode(INVOKESPECIAL, ARRAYLIST, "<init>", "(I)V", false));
        si.add(new VarInsnNode(ASTORE, 3)); // kept
        si.add(new InsnNode(ICONST_0));
        si.add(new VarInsnNode(ISTORE, 4)); // i

        Object[] fSh = new Object[]{STR, strArr, strArr, ARRAYLIST, INTEGER};
        si.add(shLoop);
        si.add(new FrameNode(F_FULL, fSh.length, fSh, 0, new Object[]{}));
        si.add(new VarInsnNode(ILOAD, 4));
        si.add(new VarInsnNode(ALOAD, 2));
        si.add(new InsnNode(ARRAYLENGTH));
        si.add(new JumpInsnNode(IF_ICMPGE, shDoneLoop));
        si.add(new VarInsnNode(ALOAD, 2));
        si.add(new VarInsnNode(ILOAD, 4));
        si.add(new InsnNode(AALOAD));
        si.add(new VarInsnNode(ASTORE, 5));
        si.add(new VarInsnNode(ALOAD, 5));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "trim", "()L" + STR + ";", false));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "isEmpty", "()Z", false));
        si.add(new JumpInsnNode(IFNE, shSkip));
        si.add(new VarInsnNode(ALOAD, 3));
        si.add(new VarInsnNode(ALOAD, 5));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAYLIST, "add", "(L" + OBJ + ";)Z", false));
        si.add(new InsnNode(POP));
        si.add(shSkip);
        si.add(new FrameNode(F_FULL, fSh.length, fSh, 0, new Object[]{}));
        si.add(new IincInsnNode(4, 1));
        si.add(new JumpInsnNode(GOTO, shLoop));

        si.add(shDoneLoop);
        si.add(new FrameNode(F_FULL, fSh.length, fSh, 0, new Object[]{}));
        si.add(new VarInsnNode(ALOAD, 3));
        si.add(new VarInsnNode(ALOAD, 3));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAYLIST, "size", "()I", false));
        si.add(new TypeInsnNode(ANEWARRAY, STR));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAYLIST, "toArray", "([L" + OBJ + ";)[L" + OBJ + ";", false));
        si.add(new TypeInsnNode(CHECKCAST, strArr));
        si.add(new VarInsnNode(ASTORE, 1));
        si.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$serialCsvCache", "L" + CHM + ";"));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "size", "()I", false));
        si.add(new IntInsnNode(SIPUSH, 128));
        si.add(new JumpInsnNode(IF_ICMPLT, shStore));
        si.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$serialCsvCache", "L" + CHM + ";"));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
        si.add(shStore);
        si.add(new FrameNode(F_FULL, fSh.length, fSh, 0, new Object[]{}));
        si.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$serialCsvCache", "L" + CHM + ";"));
        si.add(new VarInsnNode(ALOAD, 0));
        si.add(new VarInsnNode(ALOAD, 1));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
        si.add(new InsnNode(POP));
        si.add(new VarInsnNode(ALOAD, 1));
        si.add(new InsnNode(ARETURN));
        cn.methods.add(sh);

        // Rewrite blockSerialInCsv(String serial, String csv) -> loop over cached String[]
        MethodNode bs = requireMethod(cn, "blockSerialInCsv", "(L" + STR + ";L" + STR + ";)Z");
        bs.instructions.clear();
        bs.tryCatchBlocks.clear();
        bs.localVariables = null;
        LabelNode bsEarlyFalse = new LabelNode();
        LabelNode bsLoop = new LabelNode();
        LabelNode bsNext = new LabelNode();
        LabelNode bsFalse = new LabelNode();
        bs.instructions.add(new VarInsnNode(ALOAD, 0));
        bs.instructions.add(new JumpInsnNode(IFNULL, bsEarlyFalse));
        bs.instructions.add(new VarInsnNode(ALOAD, 1));
        bs.instructions.add(new JumpInsnNode(IFNULL, bsEarlyFalse));
        bs.instructions.add(new VarInsnNode(ALOAD, 1));
        bs.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "isEmpty", "()Z", false));
        bs.instructions.add(new JumpInsnNode(IFNE, bsEarlyFalse));
        bs.instructions.add(new VarInsnNode(ALOAD, 1));
        bs.instructions.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$getSerialCsvTokens", "(L" + STR + ";)" + strArr, false));
        bs.instructions.add(new VarInsnNode(ASTORE, 2));
        bs.instructions.add(new InsnNode(ICONST_0));
        bs.instructions.add(new VarInsnNode(ISTORE, 3));
        bs.instructions.add(bsLoop);
        bs.instructions.add(new FrameNode(F_FULL, 4, new Object[]{STR, STR, strArr, INTEGER}, 0, new Object[]{}));
        bs.instructions.add(new VarInsnNode(ILOAD, 3));
        bs.instructions.add(new VarInsnNode(ALOAD, 2));
        bs.instructions.add(new InsnNode(ARRAYLENGTH));
        bs.instructions.add(new JumpInsnNode(IF_ICMPGE, bsFalse));
        bs.instructions.add(new VarInsnNode(ALOAD, 0));
        bs.instructions.add(new VarInsnNode(ALOAD, 2));
        bs.instructions.add(new VarInsnNode(ILOAD, 3));
        bs.instructions.add(new InsnNode(AALOAD));
        bs.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "contains", "(Ljava/lang/CharSequence;)Z", false));
        bs.instructions.add(new JumpInsnNode(IFEQ, bsNext));
        bs.instructions.add(new InsnNode(ICONST_1));
        bs.instructions.add(new InsnNode(IRETURN));
        bs.instructions.add(bsNext);
        bs.instructions.add(new FrameNode(F_FULL, 4, new Object[]{STR, STR, strArr, INTEGER}, 0, new Object[]{}));
        bs.instructions.add(new IincInsnNode(3, 1));
        bs.instructions.add(new JumpInsnNode(GOTO, bsLoop));
        bs.instructions.add(bsFalse);
        bs.instructions.add(new FrameNode(F_FULL, 4, new Object[]{STR, STR, strArr, INTEGER}, 0, new Object[]{}));
        bs.instructions.add(new InsnNode(ICONST_0));
        bs.instructions.add(new InsnNode(IRETURN));
        bs.instructions.add(bsEarlyFalse);
        bs.instructions.add(new FrameNode(F_FULL, 2, new Object[]{STR, STR}, 0, new Object[]{}));
        bs.instructions.add(new InsnNode(ICONST_0));
        bs.instructions.add(new InsnNode(IRETURN));

        return writeClass(raw, cn);
    }

    // =========================================================================
    // 2G. DH: BiomeWrapper lock-free broken set + single-lookup deserialize
    // =========================================================================
    private static byte[] patchDhBiomeWrapper(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasField(cn, "oalgo$brokenConcurrent")) return null;

        String owner = cn.name;
        String iBiome = "com/seibel/distanthorizons/core/wrapperInterfaces/world/IBiomeWrapper";
        String iLevel = "com/seibel/distanthorizons/core/wrapperInterfaces/world/ILevelWrapper";

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$brokenConcurrent", "L" + SET + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$hasBroken", "Z", null, null));

        InsnList cl = new InsnList();
        cl.add(new MethodInsnNode(INVOKESTATIC, CHM, "newKeySet", "()L" + CHM_KEYSET + ";", false));
        cl.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$brokenConcurrent", "L" + SET + ";"));
        insertBeforeClinitReturn(cn, cl);

        // Make oalgo$syncContains lock-free
        MethodNode sc = requireMethod(cn, "oalgo$syncContains", "(L" + HASHSET + ";L" + OBJ + ";)Z");
        sc.access &= ~ACC_SYNCHRONIZED;
        sc.instructions.clear();
        sc.tryCatchBlocks.clear();
        sc.localVariables = null;
        LabelNode scFalse = new LabelNode();
        sc.instructions.add(new VarInsnNode(ALOAD, 1));
        sc.instructions.add(new JumpInsnNode(IFNULL, scFalse));
        sc.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$hasBroken", "Z"));
        sc.instructions.add(new JumpInsnNode(IFEQ, scFalse));
        sc.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$brokenConcurrent", "L" + SET + ";"));
        sc.instructions.add(new VarInsnNode(ALOAD, 1));
        sc.instructions.add(new MethodInsnNode(INVOKEINTERFACE, SET, "contains", "(L" + OBJ + ";)Z", true));
        sc.instructions.add(new InsnNode(IRETURN));
        sc.instructions.add(scFalse);
        sc.instructions.add(new FrameNode(F_FULL, 2, new Object[]{HASHSET, OBJ}, 0, new Object[]{}));
        sc.instructions.add(new InsnNode(ICONST_0));
        sc.instructions.add(new InsnNode(IRETURN));

        // Make oalgo$syncAdd lock-free (add BEFORE volatile store!)
        MethodNode sa = requireMethod(cn, "oalgo$syncAdd", "(L" + HASHSET + ";L" + OBJ + ";)Z");
        sa.access &= ~ACC_SYNCHRONIZED;
        sa.instructions.clear();
        sa.tryCatchBlocks.clear();
        sa.localVariables = null;
        LabelNode saFalse = new LabelNode();
        sa.instructions.add(new VarInsnNode(ALOAD, 1));
        sa.instructions.add(new JumpInsnNode(IFNULL, saFalse));
        sa.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$brokenConcurrent", "L" + SET + ";"));
        sa.instructions.add(new VarInsnNode(ALOAD, 1));
        sa.instructions.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(L" + OBJ + ";)Z", true));
        sa.instructions.add(new InsnNode(ICONST_1));
        sa.instructions.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$hasBroken", "Z"));
        sa.instructions.add(new InsnNode(IRETURN));
        sa.instructions.add(saFalse);
        sa.instructions.add(new FrameNode(F_FULL, 2, new Object[]{HASHSET, OBJ}, 0, new Object[]{}));
        sa.instructions.add(new InsnNode(ICONST_0));
        sa.instructions.add(new InsnNode(IRETURN));

        // Fix TOCTOU double-lookup in deserialize: containsKey(k) + get(k) -> single get(k) + null check
        MethodNode des = requireMethod(cn, "deserialize", "(L" + STR + ";L" + iLevel + ";)L" + iBiome + ";");
        int fixed = 0;
        for (AbstractInsnNode n = des.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f0 && f0.getOpcode() == GETSTATIC && "WRAPPER_BY_RESOURCE_LOCATION".equals(f0.name)) {
                AbstractInsnNode n1 = nextReal(f0);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                AbstractInsnNode n5 = nextReal(n4);
                AbstractInsnNode n6 = nextReal(n5);
                AbstractInsnNode n7 = nextReal(n6);
                AbstractInsnNode n8 = nextReal(n7);
                if (n1 instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD && v1.var == 2
                        && n2 instanceof MethodInsnNode m2 && CHM.equals(m2.owner) && "containsKey".equals(m2.name)
                        && n3 instanceof JumpInsnNode j3 && j3.getOpcode() == IFEQ
                        && n4 instanceof FieldInsnNode f4 && f4.getOpcode() == GETSTATIC && "WRAPPER_BY_RESOURCE_LOCATION".equals(f4.name)
                        && n5 instanceof VarInsnNode v5 && v5.getOpcode() == ALOAD && v5.var == 2
                        && n6 instanceof MethodInsnNode m6 && CHM.equals(m6.owner) && "get".equals(m6.name)
                        && n7 instanceof TypeInsnNode t7 && t7.getOpcode() == CHECKCAST && iBiome.equals(t7.desc)
                        && n8 != null && n8.getOpcode() == ARETURN) {
                    LabelNode lPop = new LabelNode();
                    InsnList rep = new InsnList();
                    rep.add(new FieldInsnNode(GETSTATIC, owner, "WRAPPER_BY_RESOURCE_LOCATION", "L" + CHM + ";"));
                    rep.add(new VarInsnNode(ALOAD, 2));
                    rep.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
                    rep.add(new TypeInsnNode(CHECKCAST, iBiome));
                    rep.add(new InsnNode(DUP));
                    rep.add(new JumpInsnNode(IFNULL, lPop));
                    rep.add(new InsnNode(ARETURN));
                    rep.add(lPop);
                    rep.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{iBiome}));
                    rep.add(new InsnNode(POP));
                    des.instructions.insertBefore(f0, rep);
                    des.instructions.remove(f0);
                    des.instructions.remove(n1);
                    des.instructions.remove(n2);
                    des.instructions.remove(n3);
                    des.instructions.remove(n4);
                    des.instructions.remove(n5);
                    des.instructions.remove(n6);
                    des.instructions.remove(n7);
                    des.instructions.remove(n8);
                    fixed++;
                    break;
                }
            }
        }
        if (fixed != 1) {
            throw new IllegalStateException("Expected 1 containsKey+get in BiomeWrapper.deserialize, got " + fixed);
        }

        return writeClass(raw, cn);
    }

    // =========================================================================
    // 2H. DH: ServerPlayerStateManager.getReadyPlayers zero-stream reusable Iterable
    // =========================================================================
    private static byte[] patchDhServerPlayerStateManager(byte[] raw) {
        ClassNode cn = readClass(raw);
        String helperDesc = "(L" + COLLECTION + ";)L" + ITERABLE + ";";
        if (hasMethod(cn, "oalgo$collectReadyPlayers", helperDesc)) return null;

        String owner = cn.name;
        String sps = "com/seibel/distanthorizons/core/multiplayer/server/ServerPlayerState";

        MethodNode grp = requireMethod(cn, "getReadyPlayers", "()L" + ITERABLE + ";");
        grp.instructions.clear();
        grp.tryCatchBlocks.clear();
        grp.localVariables = null;
        grp.instructions.add(new VarInsnNode(ALOAD, 0));
        grp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "getConnectedPlayers", "()L" + COLLECTION + ";", false));
        grp.instructions.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$collectReadyPlayers", helperDesc, false));
        grp.instructions.add(new InsnNode(ARETURN));

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$collectReadyPlayers", helperDesc, null, null);
        LabelNode lEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lHaveList = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lRetList = new LabelNode();

        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new JumpInsnNode(IFNULL, lEmpty));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(IFNE, lEmpty));
        h.instructions.add(new InsnNode(ACONST_NULL));
        h.instructions.add(new VarInsnNode(ASTORE, 1)); // ArrayList out = null
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "iterator", "()L" + ITERATOR + ";", true));
        h.instructions.add(new VarInsnNode(ASTORE, 2));

        Object[] fLoop = new Object[]{COLLECTION, ARRAYLIST, ITERATOR};
        Object[] fHave = new Object[]{COLLECTION, ARRAYLIST, ITERATOR, sps};

        h.instructions.add(lLoop);
        h.instructions.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 2));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(IFEQ, lDone));
        h.instructions.add(new VarInsnNode(ALOAD, 2));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJ + ";", true));
        h.instructions.add(new TypeInsnNode(CHECKCAST, sps));
        h.instructions.add(new VarInsnNode(ASTORE, 3));
        h.instructions.add(new VarInsnNode(ALOAD, 3));
        h.instructions.add(new JumpInsnNode(IFNULL, lLoop));
        h.instructions.add(new VarInsnNode(ALOAD, 3));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, sps, "isReady", "()Z", false));
        h.instructions.add(new JumpInsnNode(IFEQ, lLoop));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new JumpInsnNode(IFNONNULL, lHaveList));
        h.instructions.add(new TypeInsnNode(NEW, ARRAYLIST));
        h.instructions.add(new InsnNode(DUP));
        h.instructions.add(new InsnNode(ICONST_4));
        h.instructions.add(new MethodInsnNode(INVOKESPECIAL, ARRAYLIST, "<init>", "(I)V", false));
        h.instructions.add(new VarInsnNode(ASTORE, 1));
        h.instructions.add(lHaveList);
        h.instructions.add(new FrameNode(F_FULL, fHave.length, fHave, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new VarInsnNode(ALOAD, 3));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAYLIST, "add", "(L" + OBJ + ";)Z", false));
        h.instructions.add(new InsnNode(POP));
        h.instructions.add(new JumpInsnNode(GOTO, lLoop));

        h.instructions.add(lDone);
        h.instructions.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new JumpInsnNode(IFNONNULL, lRetList));

        h.instructions.add(lEmpty);
        h.instructions.add(new FrameNode(F_FULL, 1, new Object[]{COLLECTION}, 0, new Object[]{}));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "emptyList", "()L" + LIST + ";", false));
        h.instructions.add(new InsnNode(ARETURN));

        h.instructions.add(lRetList);
        h.instructions.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        return writeClass(raw, cn);
    }

    // =========================================================================
    // 3. Lithium: ReflectionUtil.isBlockStateEntityTouchable CHM + MC 26.4 6-arg signature
    // =========================================================================
    private static byte[] patchLithiumReflectionUtil(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasField(cn, "oalgo$entityTouchableCache")) return null;

        String owner = cn.name;
        String blockState = "net/minecraft/world/level/block/state/BlockState";
        String block = "net/minecraft/world/level/block/Block";
        String blockBeh = "net/minecraft/world/level/block/state/BlockBehaviour";
        String level = "net/minecraft/world/level/Level";
        String blockPos = "net/minecraft/core/BlockPos";
        String entity = "net/minecraft/world/entity/Entity";
        String applier = "net/minecraft/world/entity/InsideBlockEffectApplier";

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$entityTouchableCache", "L" + CHM + ";", null, null));
        InsnList cl = new InsnList();
        cl.add(new TypeInsnNode(NEW, CHM));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$entityTouchableCache", "L" + CHM + ";"));
        insertBeforeClinitReturn(cn, cl);

        MethodNode m = requireMethod(cn, "isBlockStateEntityTouchable", "(L" + blockState + ";)Z");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        LabelNode lMiss = new LabelNode();
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, blockState, "getBlock", "()L" + block + ";", false));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, OBJ, "getClass", "()L" + CLS + ";", false));
        m.instructions.add(new VarInsnNode(ASTORE, 1));
        m.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$entityTouchableCache", "L" + CHM + ";"));
        m.instructions.add(new VarInsnNode(ALOAD, 1));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
        m.instructions.add(new TypeInsnNode(CHECKCAST, BOOL));
        m.instructions.add(new VarInsnNode(ASTORE, 2));
        m.instructions.add(new VarInsnNode(ALOAD, 2));
        m.instructions.add(new JumpInsnNode(IFNULL, lMiss));
        m.instructions.add(new VarInsnNode(ALOAD, 2));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BOOL, "booleanValue", "()Z", false));
        m.instructions.add(new InsnNode(IRETURN));

        m.instructions.add(lMiss);
        m.instructions.add(new FrameNode(F_FULL, 3, new Object[]{blockState, CLS, BOOL}, 0, new Object[]{}));
        m.instructions.add(new VarInsnNode(ALOAD, 1));
        m.instructions.add(new LdcInsnNode(Type.getObjectType(blockBeh)));
        m.instructions.add(new InsnNode(ICONST_1));
        m.instructions.add(new LdcInsnNode("entityInside"));
        m.instructions.add(new IntInsnNode(BIPUSH, 6));
        m.instructions.add(new TypeInsnNode(ANEWARRAY, CLS));
        m.instructions.add(new InsnNode(DUP));
        m.instructions.add(new InsnNode(ICONST_0));
        m.instructions.add(new LdcInsnNode(Type.getObjectType(blockState)));
        m.instructions.add(new InsnNode(AASTORE));
        m.instructions.add(new InsnNode(DUP));
        m.instructions.add(new InsnNode(ICONST_1));
        m.instructions.add(new LdcInsnNode(Type.getObjectType(level)));
        m.instructions.add(new InsnNode(AASTORE));
        m.instructions.add(new InsnNode(DUP));
        m.instructions.add(new InsnNode(ICONST_2));
        m.instructions.add(new LdcInsnNode(Type.getObjectType(blockPos)));
        m.instructions.add(new InsnNode(AASTORE));
        m.instructions.add(new InsnNode(DUP));
        m.instructions.add(new InsnNode(ICONST_3));
        m.instructions.add(new LdcInsnNode(Type.getObjectType(entity)));
        m.instructions.add(new InsnNode(AASTORE));
        m.instructions.add(new InsnNode(DUP));
        m.instructions.add(new InsnNode(ICONST_4));
        m.instructions.add(new LdcInsnNode(Type.getObjectType(applier)));
        m.instructions.add(new InsnNode(AASTORE));
        m.instructions.add(new InsnNode(DUP));
        m.instructions.add(new InsnNode(ICONST_5));
        m.instructions.add(new FieldInsnNode(GETSTATIC, BOOL, "TYPE", "L" + CLS + ";"));
        m.instructions.add(new InsnNode(AASTORE));
        m.instructions.add(new MethodInsnNode(INVOKESTATIC, owner, "hasMethodOverride",
            "(L" + CLS + ";L" + CLS + ";ZL" + STR + ";[L" + CLS + ";)Z", false));
        m.instructions.add(new VarInsnNode(ISTORE, 3));
        m.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$entityTouchableCache", "L" + CHM + ";"));
        m.instructions.add(new VarInsnNode(ALOAD, 1));
        m.instructions.add(new VarInsnNode(ILOAD, 3));
        m.instructions.add(new MethodInsnNode(INVOKESTATIC, BOOL, "valueOf", "(Z)L" + BOOL + ";", false));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "putIfAbsent", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
        m.instructions.add(new InsnNode(POP));
        m.instructions.add(new VarInsnNode(ILOAD, 3));
        m.instructions.add(new InsnNode(IRETURN));

        return writeClass(raw, cn);
    }

    // =========================================================================
    // 4. PerfUtils-Suite: SimpleBackups CompressionFileVisitor cached regex Pattern
    // =========================================================================
    private static byte[] patchSimpleBackupsRegexCache(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasField(cn, "oalgo$ignoredPattern")) return null;

        String owner = cn.name;
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$ignoredPattern", "L" + PAT + ";", null, null));

        String helperDesc = "(L" + STR + ";L" + owner + ";)Z";
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$matchesIgnoredRegex", helperDesc, null, null);
        LabelNode lReady = new LabelNode();
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new FieldInsnNode(GETFIELD, owner, "oalgo$ignoredPattern", "L" + PAT + ";"));
        h.instructions.add(new VarInsnNode(ASTORE, 2));
        h.instructions.add(new VarInsnNode(ALOAD, 2));
        h.instructions.add(new JumpInsnNode(IFNONNULL, lReady));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new FieldInsnNode(GETFIELD, owner, "ignoredFilesRegex", "L" + STR + ";"));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, PAT, "compile", "(L" + STR + ";)L" + PAT + ";", false));
        h.instructions.add(new VarInsnNode(ASTORE, 2));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new VarInsnNode(ALOAD, 2));
        h.instructions.add(new FieldInsnNode(PUTFIELD, owner, "oalgo$ignoredPattern", "L" + PAT + ";"));
        h.instructions.add(lReady);
        h.instructions.add(new FrameNode(F_FULL, 3, new Object[]{STR, owner, PAT}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 2));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, PAT, "matcher", "(Ljava/lang/CharSequence;)L" + MATCHER + ";", false));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MATCHER, "matches", "()Z", false));
        h.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(h);

        MethodNode skip = requireMethod(cn, "shouldSkipFile", "(Ljava/nio/file/Path;)Z");
        int rep = 0;
        for (AbstractInsnNode n = skip.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD && "ignoredFilesRegex".equals(fi.name)) {
                AbstractInsnNode n1 = nextReal(fi);
                if (n1 instanceof MethodInsnNode mi && STR.equals(mi.owner) && "matches".equals(mi.name) && ("(L" + STR + ";)Z").equals(mi.desc)) {
                    // Preceding ALOAD 0 stays on stack -> [normalizedPath, this]
                    skip.instructions.remove(fi);
                    skip.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$matchesIgnoredRegex", helperDesc, false));
                    rep++;
                    break;
                }
            }
        }
        if (rep != 1) {
            throw new IllegalStateException("Expected 1 ignoredFilesRegex matches() call in shouldSkipFile, got " + rep);
        }

        return writeClass(raw, cn);
    }

    // =========================================================================
    // 4B. PerfUtils-Suite: SimpleBackups BackupThread preload + shutdown LinkageError guard
    // =========================================================================
    private static byte[] patchSimpleBackupsBackupThread(byte[] raw) {
        ClassNode cn = readClass(raw);
        String owner = cn.name;
        String helperDesc = "(L" + owner + ";)V";
        if (hasMethod(cn, "oalgo$runWithShutdownGuard", helperDesc)) return null;

        // Verify expected upstream/prior-patcher contract
        requireMethod(cn, "oalgo$xhbhRunImpl", "()V");

        String srv = "net/minecraft/server/MinecraftServer";
        String ab = "java/util/concurrent/atomic/AtomicBoolean";
        String logger = "org/slf4j/Logger";
        String linkErr = "java/lang/LinkageError";
        String thr = "java/lang/Throwable";

        // 1. Eagerly preload completion/error classes in <clinit> while FML module is open
        InsnList preload = new InsnList();
        for (String preloadCls : new String[]{
            "de/melanx/simplebackups/BackupResult",
            "de/melanx/simplebackups/BackupThread$Timer",
            "de/melanx/simplebackups/BackupThread$LogSnapshot",
            "de/melanx/simplebackups/StorageSize",
            "de/melanx/simplebackups/exception/NotEnoughDiskSpaceException",
        }) {
            preload.add(new LdcInsnNode(Type.getObjectType(preloadCls)));
            preload.add(new MethodInsnNode(INVOKEVIRTUAL, CLS, "getName", "()L" + STR + ";", false));
            preload.add(new InsnNode(POP));
        }
        insertBeforeClinitReturn(cn, preload);

        // 2. Delegate run() -> oalgo$runWithShutdownGuard(this)
        MethodNode runM = requireMethod(cn, "run", "()V");
        runM.instructions.clear();
        runM.tryCatchBlocks.clear();
        runM.localVariables = null;
        runM.instructions.add(new VarInsnNode(ALOAD, 0));
        runM.instructions.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$runWithShutdownGuard", helperDesc, false));
        runM.instructions.add(new InsnNode(RETURN));

        // 3. oalgo$runWithShutdownGuard(BackupThread self)
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$runWithShutdownGuard", helperDesc, null, null);
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatchLinkage = new LabelNode();
        LabelNode lShutdownIgnore = new LabelNode();
        LabelNode lCatchAny = new LabelNode();
        LabelNode lNormalRet = new LabelNode();

        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchLinkage, linkErr));
        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchAny, null));

        h.instructions.add(lTryStart);
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new MethodInsnNode(INVOKESPECIAL, owner, "oalgo$xhbhRunImpl", "()V", false));
        h.instructions.add(lTryEnd);
        h.instructions.add(new JumpInsnNode(GOTO, lNormalRet));

        // catch (LinkageError err): always clear oalgo$xhbhRunning; ignore only during shutdown
        h.instructions.add(lCatchLinkage);
        h.instructions.add(new FrameNode(F_FULL, 1, new Object[]{owner}, 1, new Object[]{linkErr}));
        h.instructions.add(new VarInsnNode(ASTORE, 1));
        h.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$xhbhRunning", "L" + ab + ";"));
        h.instructions.add(new InsnNode(ICONST_0));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ab, "set", "(Z)V", false));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, owner, "server", "L" + srv + ";"));
        h.instructions.add(new VarInsnNode(ASTORE, 2));
        h.instructions.add(new VarInsnNode(ALOAD, 2));
        h.instructions.add(new JumpInsnNode(IFNULL, lShutdownIgnore));
        h.instructions.add(new VarInsnNode(ALOAD, 2));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, srv, "isRunning", "()Z", false));
        h.instructions.add(new JumpInsnNode(IFEQ, lShutdownIgnore));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new InsnNode(ATHROW));

        h.instructions.add(lShutdownIgnore);
        h.instructions.add(new FrameNode(F_FULL, 3, new Object[]{owner, linkErr, srv}, 0, new Object[]{}));
        h.instructions.add(new FieldInsnNode(GETSTATIC, owner, "LOGGER", "L" + logger + ";"));
        h.instructions.add(new LdcInsnNode("Ignoring SimpleBackups LinkageError during shutdown: {}"));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, thr, "toString", "()L" + STR + ";", false));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, logger, "debug", "(L" + STR + ";L" + OBJ + ";)V", true));
        h.instructions.add(new InsnNode(RETURN));

        // catch (Throwable t): clear oalgo$xhbhRunning and rethrow
        h.instructions.add(lCatchAny);
        h.instructions.add(new FrameNode(F_FULL, 1, new Object[]{owner}, 1, new Object[]{thr}));
        h.instructions.add(new VarInsnNode(ASTORE, 1));
        h.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$xhbhRunning", "L" + ab + ";"));
        h.instructions.add(new InsnNode(ICONST_0));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ab, "set", "(Z)V", false));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new InsnNode(ATHROW));

        // normal completion: clear oalgo$xhbhRunning and return
        h.instructions.add(lNormalRet);
        h.instructions.add(new FrameNode(F_FULL, 1, new Object[]{owner}, 0, new Object[]{}));
        h.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$xhbhRunning", "L" + ab + ";"));
        h.instructions.add(new InsnNode(ICONST_0));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ab, "set", "(Z)V", false));
        h.instructions.add(new InsnNode(RETURN));
        cn.methods.add(h);

        return writeClass(raw, cn);
    }

    // =========================================================================
    // 5. DistantHorizonsSeedGen: ExtendedLod.mark DH 3.4.1 LodBufferContainer API
    // =========================================================================
    private static byte[] patchSeedGenExtendedLod(byte[] raw) {
        ClassNode cn = readClass(raw);
        String owner = cn.name;
        String lbc = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/LodBufferContainer";
        String apiVbo = "com/seibel/distanthorizons/api/interfaces/render/renderDef/objects/IDhApiVertexBufferWrapper";
        String apiVboArr = "[L" + apiVbo + ";";
        String scaled = "mobius/seedrenderer/dh/ScaledLodBuffer";
        String oldVboArr = "[Lcom/seibel/distanthorizons/core/wrapperInterfaces/render/objects/IVertexBufferWrapper;";
        String helperDesc = "(" + apiVboArr + "F)V";

        if (hasMethod(cn, "oalgo$markBuffers", helperDesc)) return null;

        // Remove obsolete private mark(IVertexBufferWrapper[], float) referencing removed DH type
        cn.methods.removeIf(m -> "mark".equals(m.name) && ("(" + oldVboArr + "F)V").equals(m.desc));

        // Rewrite public static void mark(LodBufferContainer) to use DH 3.4.1 public getters
        MethodNode mark = requireMethod(cn, "mark", "(L" + lbc + ";)V");
        mark.instructions.clear();
        mark.tryCatchBlocks.clear();
        mark.localVariables = null;
        LabelNode lNonNull = new LabelNode();
        mark.instructions.add(new VarInsnNode(ALOAD, 0));
        mark.instructions.add(new JumpInsnNode(IFNONNULL, lNonNull));
        mark.instructions.add(new InsnNode(RETURN));
        mark.instructions.add(lNonNull);
        mark.instructions.add(new FrameNode(F_FULL, 1, new Object[]{lbc}, 0, new Object[]{}));
        mark.instructions.add(new VarInsnNode(ALOAD, 0));
        mark.instructions.add(new FieldInsnNode(GETFIELD, lbc, "pos", "J"));
        mark.instructions.add(new MethodInsnNode(INVOKESTATIC, owner, "scaleFor", "(J)F", false));
        mark.instructions.add(new VarInsnNode(FSTORE, 1));
        mark.instructions.add(new VarInsnNode(ALOAD, 0));
        mark.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, lbc, "getVboOpaqueWrappers", "()" + apiVboArr, false));
        mark.instructions.add(new VarInsnNode(FLOAD, 1));
        mark.instructions.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$markBuffers", helperDesc, false));
        mark.instructions.add(new VarInsnNode(ALOAD, 0));
        mark.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, lbc, "getVboTransparentWrappers", "()" + apiVboArr, false));
        mark.instructions.add(new VarInsnNode(FLOAD, 1));
        mark.instructions.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$markBuffers", helperDesc, false));
        mark.instructions.add(new VarInsnNode(ALOAD, 0));
        mark.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, lbc, "getVboWithoutSsaoWrappers", "()" + apiVboArr, false));
        mark.instructions.add(new VarInsnNode(FLOAD, 1));
        mark.instructions.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$markBuffers", helperDesc, false));
        mark.instructions.add(new InsnNode(RETURN));

        // Add helper: private static synthetic void oalgo$markBuffers(IDhApiVertexBufferWrapper[] arr, float scale)
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$markBuffers", helperDesc, null, null);
        LabelNode lHasArr = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new JumpInsnNode(IFNONNULL, lHasArr));
        h.instructions.add(new InsnNode(RETURN));
        h.instructions.add(lHasArr);
        h.instructions.add(new FrameNode(F_FULL, 2, new Object[]{apiVboArr, FLOAT}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new InsnNode(ARRAYLENGTH));
        h.instructions.add(new VarInsnNode(ISTORE, 2));
        h.instructions.add(new InsnNode(ICONST_0));
        h.instructions.add(new VarInsnNode(ISTORE, 3));
        Object[] fLoop = new Object[]{apiVboArr, FLOAT, INTEGER, INTEGER};
        h.instructions.add(lLoop);
        h.instructions.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ILOAD, 3));
        h.instructions.add(new VarInsnNode(ILOAD, 2));
        h.instructions.add(new JumpInsnNode(IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new VarInsnNode(ILOAD, 3));
        h.instructions.add(new InsnNode(AALOAD));
        h.instructions.add(new VarInsnNode(ASTORE, 4));
        h.instructions.add(new VarInsnNode(ALOAD, 4));
        h.instructions.add(new TypeInsnNode(INSTANCEOF, scaled));
        h.instructions.add(new JumpInsnNode(IFEQ, lNext));
        h.instructions.add(new VarInsnNode(ALOAD, 4));
        h.instructions.add(new TypeInsnNode(CHECKCAST, scaled));
        h.instructions.add(new VarInsnNode(FLOAD, 1));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, scaled, "seedgen$setLodScale", "(F)V", true));
        h.instructions.add(lNext);
        h.instructions.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
        h.instructions.add(new IincInsnNode(3, 1));
        h.instructions.add(new JumpInsnNode(GOTO, lLoop));
        h.instructions.add(lDone);
        h.instructions.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
        h.instructions.add(new InsnNode(RETURN));
        cn.methods.add(h);

        return writeClass(raw, cn);
    }
}
"""


def collect_target_jars(paths: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file():
            if p.name in TARGET_JARS:
                found[p.name] = p
            else:
                raise SystemExit(f"ERROR: unsupported JAR for patch_s50_jar_21_26_4.py: {p.name}")
        else:
            raise SystemExit(f"ERROR: path not found: {p}")
    return [found[name] for name in TARGET_JARS if name in found]


def run_java_patcher(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    if not jars:
        print("ERROR: no matching target JARs found", file=sys.stderr)
        return 2
    asm_cp = find_asm_classpath(asm_dir)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar21_") as td:
        tdir = Path(td)
        src = tdir / "PatchS50Jar21.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        cproc = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if cproc.returncode != 0:
            print(cproc.stdout, file=sys.stderr)
            print(cproc.stderr, file=sys.stderr)
            return 2
        rproc = subprocess.run(
            [java, "-cp", f"{tdir}{';' if sys.platform == 'win32' else ':'}{asm_cp}", "PatchS50Jar21", mode]
            + [str(j) for j in jars],
            capture_output=True,
            text=True,
        )
        if rproc.stdout:
            print(rproc.stdout, end="")
        if rproc.stderr:
            print(rproc.stderr, end="", file=sys.stderr)
        if rproc.returncode != 0:
            return rproc.returncode

    if mode == "apply":
        for j in jars:
            verify_zip_integrity(j)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 / Java 25 patcher for DH, Lithium, PerfUtils & Spark.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether patches are applied (exit 0=applied, 1=pending)")
    mode.add_argument("--apply", action="store_true", help="Apply patches in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 JARs")
    parser.add_argument("targets", nargs="+", help="Mods directory or one or more target JAR files")
    args = parser.parse_args()

    jars = collect_target_jars(args.targets)
    return run_java_patcher("apply" if args.apply else "check", jars, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
