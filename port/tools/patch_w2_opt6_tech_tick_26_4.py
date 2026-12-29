#!/usr/bin/env python3
"""Wave-2 OPT-6 deep tick & allocation optimizer for Tech/Automation suites (MC 26.4 / Java 25).

Targets 7 Tech/Automation & Physics/Storage mod JARs (composable atop Wave-1 patches and peer Wave-2 hotfixes):
  1. Create-Suite-26.4.jar (16 classes)
     - CreateNuclear RadiationCapability + RadiationRegistry:
       * Guard LivingEntity.removeEffect(CNEffects.RADIATION) with hasEffect() when radiation <= 0
         (eliminates MobEffectEvent.Remove bus dispatch on every living entity every tick)
       * Cache 4x4x4 quart biome key + ResourceKey<Level> dimension on RadiationCapability
       * Dirty-tracked Player.syncData(RADIATION) instead of unconditional 20 Hz packet storm
       * Static cached EquipmentSlot[4] in computeItemRadiation + ItemStack.isEmpty() fast-return
         in getStackRadiation & RadiationRegistry.get + skip second resistance lookup when rad <= 0
     - Railways DataFixesInternalsImpl:
       * Check dataFixer == null and version >= currentVersion BEFORE new Dynamic(NbtOps, tag)
       * Fast recursive Tag scan oalgo$opt6HasRailwaysId() skipping DFU on non-"railways:" NBT
         (eliminates ~99.99% of Railways worker-thread DFU CPU & NbtOps allocations)
     - ElectroEnergetics (SimulationTicker, SimulatorProfiler, SimulatorProfiler$ResultEntry,
       InfrastructureSavedData, DevicesSavedData, GameEvents):
       * Early-return in SimulationTicker.tick() when ALL_NODES & TICKING_ELECTRICAL are empty
         BEFORE config read, Identifier.toString(), profiler.push/pop, and ArrayList copies
       * WeakReference-valued per-ServerLevel caches in InfrastructureSavedData.load &
         DevicesSavedData.load (zero ServerLevel pinning)
       * Lambda-free getOrCreateChild() fast-path & empty-guard childrenClear()/clear() in
         SimulatorProfiler
       * Empty player-list guard in GameEvents.serverLevelTickEvent
     - Simulated PhysicsStaffSubLevelObserver + PhysicsStaffServerHandler:
       * Cache PhysicsStaffServerHandler per observer (eliminates 840x/sec SavedDataType + Codec allocs)
       * Idle fast-return in PhysicsStaffServerHandler.tick()
     - CreateAddition WireGraph + WireGraphVerifier:
       * Idle fast-return in WireGraph.tick() when networks/dirtyPorts/dangling/bridges/verifier empty
     - CreateTrainParts CatenaryNetwork:
       * WeakReference-valued per-ServerLevel cache in get() + empty-nodes guard in tickForeign()
     - CreateRailwaysNavigator ModUtils + TrainManager:
       * Identity fast-path in ModUtils.transformWorldTime() for VanillaTimeSystem.INSTANCE
       * Empty-trains guard in TrainManager.tickLive()
  2. Mekanism-Suite-26.4.jar (3 classes)
     - PlayerExposure.updateEntityRadiation:
       * Fast-return when !entity.hasData(RADIATION) and level RadiationLevelData is null/empty
         (eliminates ~100% of 168 MB/s Entity.getCapability allocation storm in clean dimensions)
     - RadiationEntity:
       * Fast-return in update() & decay() when !entity.hasData(RADIATION) or at baseline
         (eliminates setData/syncData storm even in irradiated dimensions)
     - MultiblockManager:
       * O(active) ConcurrentLinkedQueue dirty-manager drain in endOfTickEvent instead of scanning
         all dimensions x all MultiblockTypes every server tick
  3. AE2-Suite-26.4.jar (3 classes)
     - ServerGridRepo + TickHandler:
       * Cache Collections.unmodifiableSet(networks) in ServerGridRepo.<init>
       * Lock-free volatile dirty check oalgo$opt6UpdateIfDirty() + empty-set zero-alloc
         oalgo$opt6Iterator() in TickHandler tick listeners
     - AE2LT OwnedEntityArmorHandler:
       * Indexed loop over static EquipmentSlot[4] + direct getItemBySlot fast-path for non-players
  4. RefinedStorage-Suite-26.4.jar (1 class)
     - SecurityNetworkComponentImpl.isAllowed:
       * Zero-alloc single-pass (+ fallback pass) replacing 4-7 Stream pipelines & 2-3 HashSets
  5. ImmersiveEngineering-Suite-26.4.jar (3 classes)
     - GlobalWireNetwork:
       * Multi-dimension WeakReference-valued ServerLevel cache in getNetwork() + onWorldUnload eviction
     - LocalWireNetwork:
       * Guard runNextTick swap & iteration when runNextTick.isEmpty()
     - ImmersivePetroleum CommonEventHandler:
       * Early-return in handleNapalm() when napalmPositions & toRemove are empty
  6. sable-neoforge-26.4-2.0.7.jar (2 outer classes; 0 overlap with nested Veil JiJ or Wave-1 jar-2)
     - SubLevelHoldingChunkMap:
       * Idle early-return in processChanges() when chunksToUnload/chunksToLoad/loadedHoldingChunks
         are empty, plus post-processUnloads() empty loadedHoldingChunks guard before allocating
         Object2ObjectOpenHashMap (eliminates 36.9-44.5 MB/60s Server-thread alloc across 42 dims)
       * Skip collectForceLoadedSubLevels() & iterators in processUnloads() when queues are empty
     - SubLevelContainer:
       * Replace observers.forEach(lambda) in tick() with zero-alloc indexed loop helper
         oalgo$opt6TickObservers() (eliminates 5.0 MB/60s capturing lambda alloc & 1.46% CPU)
  7. Sophisticated-Suite-26.4.jar (1 class; 0 overlap with Wave-1 jar-4)
     - EntityBackpackAdditionHandler:
       * Zero-alloc oalgo$opt6GetBool() for hasSpawnedBackpack, hasSpawnedJukeboxUpgrade,
         hasPendingBackpackAddition, isConverting + non-allocating setPendingBackpackAddition(false)
         (eliminates 48.12 MB/60s #1 Server-thread mod CompoundTag/Optional allocation storm)

Invariants:
  - Strict `--check <jar-or-dir>` (read-only, exit 0 iff patched) & `--apply <jar-or-dir>` (idempotent)
  - ASM `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (NEVER `COMPUTE_FRAMES` or `EXPAND_FRAMES`)
  - Explicit `F_FULL` / `F_SAME` `FrameNode`s; classfile major <= 69 (original version preserved)
  - Built-in CheckClassAdapter + BasicVerifier + binary duplicate (name, desc) member check
  - Strips `.SF/.RSA/.DSA/.EC` signatures and preserves `ZIP_STORED` for `META-INF/jarjar/*.jar`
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
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

MARKER_BYTES = b"oalgo$w2Opt6Patched"

TARGET_SPECS: dict[str, tuple[str, tuple[str, ...]]] = {
    "Create-Suite-26.4.jar": (
        "create",
        (
            "net/nuclearteam/createnuclear/content/radiation/capability/RadiationCapability.class",
            "net/nuclearteam/createnuclear/api/radiation/RadiationRegistry.class",
            "com/railwayteam/railways/base/datafixerapi/DataFixesInternalsImpl.class",
            "com/george_vi/electroenergetics/devices/device/DevicesSavedData.class",
            "com/george_vi/electroenergetics/simulation/infrastructure/InfrastructureSavedData.class",
            "com/george_vi/electroenergetics/simulation/simulator/SimulationTicker.class",
            "com/george_vi/electroenergetics/simulation/util/SimulatorProfiler.class",
            "com/george_vi/electroenergetics/simulation/util/SimulatorProfiler$ResultEntry.class",
            "com/george_vi/electroenergetics/events/GameEvents.class",
            "dev/simulated_team/simulated/content/physics_staff/PhysicsStaffSubLevelObserver.class",
            "dev/simulated_team/simulated/content/physics_staff/PhysicsStaffServerHandler.class",
            "com/mrh0/createaddition/energy/network/WireGraphVerifier.class",
            "com/mrh0/createaddition/energy/network/WireGraph.class",
            "com/tiestoettoet/create_train_parts/content/trains/catenary/CatenaryNetwork.class",
            "de/mrjulsen/crn/util/ModUtils.class",
            "de/mrjulsen/crn/core/TrainManager.class",
        ),
    ),
    "Mekanism-Suite-26.4.jar": (
        "mekanism",
        (
            "mekanism/common/lib/radiation/PlayerExposure.class",
            "mekanism/common/lib/radiation/capability/RadiationEntity.class",
            "mekanism/common/lib/multiblock/MultiblockManager.class",
        ),
    ),
    "AE2-Suite-26.4.jar": (
        "ae2",
        (
            "appeng/hooks/ticking/ServerGridRepo.class",
            "appeng/hooks/ticking/TickHandler.class",
            "com/moakiee/ae2lt/celestweave/OwnedEntityArmorHandler.class",
        ),
    ),
    "RefinedStorage-Suite-26.4.jar": (
        "rs",
        (
            "com/refinedmods/refinedstorage/api/network/impl/security/SecurityNetworkComponentImpl.class",
        ),
    ),
    "ImmersiveEngineering-Suite-26.4.jar": (
        "ie",
        (
            "blusunrize/immersiveengineering/api/wires/GlobalWireNetwork.class",
            "blusunrize/immersiveengineering/api/wires/LocalWireNetwork.class",
            "flaxbeard/immersivepetroleum/common/CommonEventHandler.class",
        ),
    ),
    "sable-neoforge-26.4-2.0.7.jar": (
        "sable",
        (
            "dev/ryanhcode/sable/sublevel/storage/holding/SubLevelHoldingChunkMap.class",
            "dev/ryanhcode/sable/api/sublevel/SubLevelContainer.class",
        ),
    ),
    "Sophisticated-Suite-26.4.jar": (
        "sophisticated",
        (
            "net/p3pp3rf1y/sophisticatedbackpacks/common/EntityBackpackAdditionHandler.class",
        ),
    ),
}


OPT6_PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class Opt6Patcher {
    private static final String MARKER = "oalgo$w2Opt6Patched";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: Opt6Patcher <check|apply> <kind> <jar>");
            System.exit(2);
        }
        String mode = args[0];
        String kind = args[1];
        Path jarPath = Path.of(args[2]);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("JAR not found: " + jarPath);
            System.exit(2);
        }

        if ("check".equals(mode)) {
            boolean ok = checkJar(kind, jarPath);
            System.out.println("CHECK " + jarPath.getFileName() + " [" + kind + "]: " + (ok ? "APPLIED" : "MISSING"));
            System.exit(ok ? 0 : 1);
            return;
        }
        if ("apply".equals(mode)) {
            boolean changed = applyJar(kind, jarPath);
            System.out.println("APPLY " + jarPath.getFileName() + " [" + kind + "]: " + (changed ? "PATCHED" : "ALREADY_APPLIED"));
            System.exit(0);
            return;
        }
        System.err.println("Unknown mode: " + mode);
        System.exit(2);
    }

    private static List<String> targetsFor(String kind) {
        return switch (kind) {
            case "create" -> List.of(
                "net/nuclearteam/createnuclear/content/radiation/capability/RadiationCapability.class",
                "net/nuclearteam/createnuclear/api/radiation/RadiationRegistry.class",
                "com/railwayteam/railways/base/datafixerapi/DataFixesInternalsImpl.class",
                "com/george_vi/electroenergetics/devices/device/DevicesSavedData.class",
                "com/george_vi/electroenergetics/simulation/infrastructure/InfrastructureSavedData.class",
                "com/george_vi/electroenergetics/simulation/simulator/SimulationTicker.class",
                "com/george_vi/electroenergetics/simulation/util/SimulatorProfiler.class",
                "com/george_vi/electroenergetics/simulation/util/SimulatorProfiler$ResultEntry.class",
                "com/george_vi/electroenergetics/events/GameEvents.class",
                "dev/simulated_team/simulated/content/physics_staff/PhysicsStaffSubLevelObserver.class",
                "dev/simulated_team/simulated/content/physics_staff/PhysicsStaffServerHandler.class",
                "com/mrh0/createaddition/energy/network/WireGraphVerifier.class",
                "com/mrh0/createaddition/energy/network/WireGraph.class",
                "com/tiestoettoet/create_train_parts/content/trains/catenary/CatenaryNetwork.class",
                "de/mrjulsen/crn/util/ModUtils.class",
                "de/mrjulsen/crn/core/TrainManager.class"
            );
            case "mekanism" -> List.of(
                "mekanism/common/lib/radiation/PlayerExposure.class",
                "mekanism/common/lib/radiation/capability/RadiationEntity.class",
                "mekanism/common/lib/multiblock/MultiblockManager.class"
            );
            case "ae2" -> List.of(
                "appeng/hooks/ticking/ServerGridRepo.class",
                "appeng/hooks/ticking/TickHandler.class",
                "com/moakiee/ae2lt/celestweave/OwnedEntityArmorHandler.class"
            );
            case "rs" -> List.of(
                "com/refinedmods/refinedstorage/api/network/impl/security/SecurityNetworkComponentImpl.class"
            );
            case "ie" -> List.of(
                "blusunrize/immersiveengineering/api/wires/GlobalWireNetwork.class",
                "blusunrize/immersiveengineering/api/wires/LocalWireNetwork.class",
                "flaxbeard/immersivepetroleum/common/CommonEventHandler.class"
            );
            case "sable" -> List.of(
                "dev/ryanhcode/sable/sublevel/storage/holding/SubLevelHoldingChunkMap.class",
                "dev/ryanhcode/sable/api/sublevel/SubLevelContainer.class"
            );
            case "sophisticated" -> List.of(
                "net/p3pp3rf1y/sophisticatedbackpacks/common/EntityBackpackAdditionHandler.class"
            );
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };
    }

    private static boolean hasMarkerField(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
        for (FieldNode fn : cn.fields) {
            if (MARKER.equals(fn.name)) return true;
        }
        return false;
    }

    private static boolean checkJar(String kind, Path jarPath) throws Exception {
        List<String> targets = targetsFor(kind);
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String cls : targets) {
                ZipEntry ze = zf.getEntry(cls);
                if (ze == null) return false;
                try (InputStream in = zf.getInputStream(ze)) {
                    if (!hasMarkerField(in.readAllBytes())) return false;
                }
            }
        }
        return true;
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static boolean applyJar(String kind, Path jarPath) throws Exception {
        if (checkJar(kind, jarPath)) {
            return false;
        }
        Set<String> targetSet = new LinkedHashSet<>(targetsFor(kind));
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String cls : targetSet) {
                ZipEntry ze = zf.getEntry(cls);
                if (ze == null) {
                    throw new IllegalStateException("Missing target class " + cls + " in " + jarPath.getFileName());
                }
                byte[] orig;
                try (InputStream in = zf.getInputStream(ze)) {
                    orig = in.readAllBytes();
                }
                if (hasMarkerField(orig)) {
                    continue;
                }
                byte[] patched = transformClass(cls, orig);
                verifyClassBytes(cls, patched);
                replacements.put(cls, patched);
            }
        }

        if (replacements.isEmpty()) {
            return false;
        }

        Path tmpJar = jarPath.resolveSibling(jarPath.getFileName().toString() + ".oalgo_tmp");
        Files.deleteIfExists(tmpJar);
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zout = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpJar)))) {
                zout.setLevel(6);
                Set<String> seen = new HashSet<>();
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry inEntry = entries.nextElement();
                    String name = inEntry.getName();
                    if (isSignatureEntry(name)) {
                        continue;
                    }
                    if (!seen.add(name)) {
                        throw new IllegalStateException("Duplicate ZIP entry in " + jarPath.getFileName() + ": " + name);
                    }
                    byte[] data = replacements.get(name);
                    if (data == null) {
                        try (InputStream in = zf.getInputStream(inEntry)) {
                            data = in.readAllBytes();
                        }
                    }
                    ZipEntry outEntry = new ZipEntry(name);
                    outEntry.setTime(inEntry.getTime());
                    if (inEntry.getComment() != null) outEntry.setComment(inEntry.getComment());
                    String low = name.toLowerCase(Locale.ROOT);
                    boolean mustStore = inEntry.isDirectory()
                        || inEntry.getMethod() == ZipEntry.STORED
                        || ((low.startsWith("meta-inf/jarjar/") || low.startsWith("meta-inf/jars/")) && low.endsWith(".jar"));
                    if (mustStore) {
                        outEntry.setMethod(ZipEntry.STORED);
                        outEntry.setSize(data.length);
                        outEntry.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        outEntry.setCrc(crc.getValue());
                    } else {
                        outEntry.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outEntry);
                    if (!inEntry.isDirectory()) {
                        zout.write(data);
                    }
                    zout.closeEntry();
                }
            }
            Files.move(tmpJar, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } finally {
            Files.deleteIfExists(tmpJar);
        }
        return true;
    }

    // =========================================================================
    // Bytecode verification helpers
    // =========================================================================
    private static void verifyClassBytes(String entryName, byte[] bytes) throws Exception {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Class major > 69 (" + major + ") in " + entryName);
        }
        ClassReader cr = new ClassReader(bytes);
        // Binary duplicate (name, desc) check on fields & methods
        Set<String> fieldKeys = new HashSet<>();
        Set<String> methodKeys = new HashSet<>();
        cr.accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public FieldVisitor visitField(int access, String name, String desc, String sig, Object val) {
                String k = name + ":" + desc;
                if (!fieldKeys.add(k)) {
                    throw new IllegalStateException("Duplicate field " + k + " in " + entryName);
                }
                return null;
            }
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                String k = name + desc;
                if (!methodKeys.add(k)) {
                    throw new IllegalStateException("Duplicate method " + k + " in " + entryName);
                }
                return null;
            }
        }, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);

        // CheckClassAdapter structural check
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);

        // BasicVerifier stack/type check on every method
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + entryName + " :: " + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    private static void addFieldIfMissing(ClassNode cn, int access, String name, String desc, Object value) {
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(access, name, desc, null, value));
        }
    }

    private static void addMarker(ClassNode cn) {
        addFieldIfMissing(cn,
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER, "Z", 1);
    }

    private static void resetMethodBody(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
    }

    private static void appendToClinit(ClassNode cn, InsnList initInsns) {
        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                clinit = mn;
                break;
            }
        }
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(initInsns);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
            return;
        }
        List<AbstractInsnNode> rets = new ArrayList<>();
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) rets.add(n);
        }
        if (rets.size() != 1) {
            throw new IllegalStateException("Expected 1 RETURN in <clinit> of " + cn.name + ", found " + rets.size());
        }
        clinit.instructions.insertBefore(rets.get(0), initInsns);
    }

    private static void appendBeforeReturn(MethodNode mn, InsnList insns) {
        List<AbstractInsnNode> rets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) rets.add(n);
        }
        if (rets.isEmpty()) {
            throw new IllegalStateException("No RETURN in " + mn.name + mn.desc);
        }
        if (rets.size() == 1) {
            mn.instructions.insertBefore(rets.get(0), insns);
            return;
        }
        // Multiple returns: only called on single-return methods
        throw new IllegalStateException("Multiple RETURNs in " + mn.name + mn.desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static void addWeakCacheFieldAndClinit(ClassNode cn, String fieldName) {
        addFieldIfMissing(cn,
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            fieldName, "Ljava/util/Map;", null);
        InsnList cl = new InsnList();
        cl.add(new TypeInsnNode(Opcodes.NEW, "java/util/WeakHashMap"));
        cl.add(new InsnNode(Opcodes.DUP));
        cl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false));
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap",
            "(Ljava/util/Map;)Ljava/util/Map;", false));
        cl.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "Ljava/util/Map;"));
        appendToClinit(cn, cl);
    }

    private static byte[] transformClass(String entry, byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        // HARD INVARIANT: read with flag 0 (NEVER EXPAND_FRAMES)
        cr.accept(cn, 0);

        switch (entry) {
            // ===== Create-Suite =====
            case "net/nuclearteam/createnuclear/content/radiation/capability/RadiationCapability.class" ->
                patchRadiationCapability(cn);
            case "net/nuclearteam/createnuclear/api/radiation/RadiationRegistry.class" ->
                patchRadiationRegistry(cn);
            case "com/railwayteam/railways/base/datafixerapi/DataFixesInternalsImpl.class" ->
                patchRailwaysDfu(cn);
            case "com/george_vi/electroenergetics/devices/device/DevicesSavedData.class" ->
                patchDevicesSavedData(cn);
            case "com/george_vi/electroenergetics/simulation/infrastructure/InfrastructureSavedData.class" ->
                patchInfrastructureSavedData(cn);
            case "com/george_vi/electroenergetics/simulation/simulator/SimulationTicker.class" ->
                patchSimulationTicker(cn);
            case "com/george_vi/electroenergetics/simulation/util/SimulatorProfiler.class" ->
                patchSimulatorProfiler(cn);
            case "com/george_vi/electroenergetics/simulation/util/SimulatorProfiler$ResultEntry.class" ->
                patchSimulatorProfilerResultEntry(cn);
            case "com/george_vi/electroenergetics/events/GameEvents.class" ->
                patchElectroGameEvents(cn);
            case "dev/simulated_team/simulated/content/physics_staff/PhysicsStaffSubLevelObserver.class" ->
                patchPhysicsStaffObserver(cn);
            case "dev/simulated_team/simulated/content/physics_staff/PhysicsStaffServerHandler.class" ->
                patchPhysicsStaffHandler(cn);
            case "com/mrh0/createaddition/energy/network/WireGraphVerifier.class" ->
                patchWireGraphVerifier(cn);
            case "com/mrh0/createaddition/energy/network/WireGraph.class" ->
                patchWireGraph(cn);
            case "com/tiestoettoet/create_train_parts/content/trains/catenary/CatenaryNetwork.class" ->
                patchCatenaryNetwork(cn);
            case "de/mrjulsen/crn/util/ModUtils.class" ->
                patchCrnModUtils(cn);
            case "de/mrjulsen/crn/core/TrainManager.class" ->
                patchCrnTrainManager(cn);

            // ===== Mekanism-Suite =====
            case "mekanism/common/lib/radiation/PlayerExposure.class" ->
                patchMekPlayerExposure(cn);
            case "mekanism/common/lib/radiation/capability/RadiationEntity.class" ->
                patchMekRadiationEntity(cn);
            case "mekanism/common/lib/multiblock/MultiblockManager.class" ->
                patchMekMultiblockManager(cn);

            // ===== AE2-Suite =====
            case "appeng/hooks/ticking/ServerGridRepo.class" ->
                patchAe2ServerGridRepo(cn);
            case "appeng/hooks/ticking/TickHandler.class" ->
                patchAe2TickHandler(cn);
            case "com/moakiee/ae2lt/celestweave/OwnedEntityArmorHandler.class" ->
                patchAe2OwnedEntityArmorHandler(cn);

            // ===== RefinedStorage-Suite =====
            case "com/refinedmods/refinedstorage/api/network/impl/security/SecurityNetworkComponentImpl.class" ->
                patchRsSecurityNetwork(cn);

            // ===== ImmersiveEngineering-Suite =====
            case "blusunrize/immersiveengineering/api/wires/GlobalWireNetwork.class" ->
                patchIeGlobalWireNetwork(cn);
            case "blusunrize/immersiveengineering/api/wires/LocalWireNetwork.class" ->
                patchIeLocalWireNetwork(cn);
            case "flaxbeard/immersivepetroleum/common/CommonEventHandler.class" ->
                patchIpCommonEventHandler(cn);

            // ===== Sable =====
            case "dev/ryanhcode/sable/sublevel/storage/holding/SubLevelHoldingChunkMap.class" ->
                patchSableHoldingChunkMap(cn);
            case "dev/ryanhcode/sable/api/sublevel/SubLevelContainer.class" ->
                patchSableSubLevelContainer(cn);

            // ===== Sophisticated-Suite =====
            case "net/p3pp3rf1y/sophisticatedbackpacks/common/EntityBackpackAdditionHandler.class" ->
                patchSophisticatedEntityBackpack(cn);

            default -> throw new IllegalStateException("Unhandled class: " + entry);
        }

        addMarker(cn);
        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY — NEVER COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // =========================================================================
    // 1. Create-Suite :: CreateNuclear RadiationCapability
    // =========================================================================
    private static void patchRadiationCapability(ClassNode cn) {
        final String OWNER = cn.name;
        final String EQ_SLOT = "net/minecraft/world/entity/EquipmentSlot";
        final String LIVING = "net/minecraft/world/entity/LivingEntity";
        final String PLAYER = "net/minecraft/world/entity/player/Player";
        final String LEVEL = "net/minecraft/world/level/Level";
        final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
        final String RES_KEY = "net/minecraft/resources/ResourceKey";
        final String IDENT = "net/minecraft/resources/Identifier";
        final String BLOCK_POS = "net/minecraft/core/BlockPos";
        final String HOLDER = "net/minecraft/core/Holder";
        final String ATT = "net/nuclearteam/createnuclear/CNAttachmentTypes";

        // Static cached EquipmentSlot[4]
        addFieldIfMissing(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt6ArmorSlots", "[L" + EQ_SLOT + ";", null);
        // Transient biome quart cache + player initial sync flag
        addFieldIfMissing(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt6LastDim", "L" + RES_KEY + ";", null);
        addFieldIfMissing(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt6LastQX", "I", null);
        addFieldIfMissing(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt6LastQY", "I", null);
        addFieldIfMissing(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt6LastQZ", "I", null);
        addFieldIfMissing(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt6LastBiomeKey", "L" + RES_KEY + ";", null);
        addFieldIfMissing(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt6Synced", "Z", null);

        // Initialize oalgo$opt6LastQY = Integer.MIN_VALUE in <init>()V
        MethodNode init = findMethod(cn, "<init>", "()V");
        InsnList initAdd = new InsnList();
        initAdd.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initAdd.add(new LdcInsnNode(Integer.MIN_VALUE));
        initAdd.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6LastQY", "I"));
        appendBeforeReturn(init, initAdd);

        // Initialize oalgo$opt6ArmorSlots in <clinit>()V
        InsnList clAdd = new InsnList();
        clAdd.add(new InsnNode(Opcodes.ICONST_4));
        clAdd.add(new TypeInsnNode(Opcodes.ANEWARRAY, EQ_SLOT));
        String[] slots = {"HEAD", "CHEST", "LEGS", "FEET"};
        for (int i = 0; i < 4; i++) {
            clAdd.add(new InsnNode(Opcodes.DUP));
            clAdd.add(new InsnNode(Opcodes.ICONST_0 + i));
            clAdd.add(new FieldInsnNode(Opcodes.GETSTATIC, EQ_SLOT, slots[i], "L" + EQ_SLOT + ";"));
            clAdd.add(new InsnNode(Opcodes.AASTORE));
        }
        clAdd.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "oalgo$opt6ArmorSlots", "[L" + EQ_SLOT + ";"));
        appendToClinit(cn, clAdd);

        // 1a. applyEffects(LivingEntity, double): guard removeEffect with hasEffect when rad <= 0.0
        MethodNode applyEffects = findMethod(cn, "applyEffects", "(L" + LIVING + ";D)V");
        MethodInsnNode removeCall = null;
        for (AbstractInsnNode n = applyEffects.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "removeEffect".equals(mi.name) && LIVING.equals(mi.owner)) {
                removeCall = mi;
                break;
            }
        }
        if (removeCall == null) {
            throw new IllegalStateException("removeEffect not found in RadiationCapability.applyEffects");
        }
        // Pattern at bci 6..14: aload_0; getstatic CNEffects.RADIATION; invokevirtual removeEffect; pop; return
        AbstractInsnNode getStaticRad = removeCall.getPrevious();
        AbstractInsnNode aload0 = getStaticRad != null ? getStaticRad.getPrevious() : null;
        AbstractInsnNode popNode = removeCall.getNext();
        if (!(aload0 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0)
                || !(getStaticRad instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC)
                || !(popNode != null && popNode.getOpcode() == Opcodes.POP)) {
            throw new IllegalStateException("Unexpected removeEffect sequence in applyEffects");
        }
        LabelNode lSkipRemove = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, fi.owner, fi.name, fi.desc));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "hasEffect", "(L" + HOLDER + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lSkipRemove));
        applyEffects.instructions.insertBefore(aload0, guard);
        InsnList afterPop = new InsnList();
        afterPop.add(lSkipRemove);
        afterPop.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        applyEffects.instructions.insert(popNode, afterPop);

        // 1b. getStackRadiation(ItemStack, LivingEntity)D: early return 0.0 when stack.isEmpty()
        MethodNode getStackRad = findMethod(cn, "getStackRadiation", "(L" + ITEM_STACK + ";L" + LIVING + ";)D");
        LabelNode lNotEmpty = new LabelNode();
        InsnList emptyGuard = new InsnList();
        emptyGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        emptyGuard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        emptyGuard.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
        emptyGuard.add(new InsnNode(Opcodes.DCONST_0));
        emptyGuard.add(new InsnNode(Opcodes.DRETURN));
        emptyGuard.add(lNotEmpty);
        emptyGuard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        getStackRad.instructions.insert(emptyGuard);

        // 1c. computeItemRadiation(LivingEntity)D: replace new EquipmentSlot[4] with cached static array
        MethodNode compLiving = findMethod(cn, "computeItemRadiation", "(L" + LIVING + ";)D");
        AbstractInsnNode iconst4 = null;
        AbstractInsnNode astore3 = null;
        for (AbstractInsnNode n = compLiving.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ICONST_4 && n.getNext() instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.ANEWARRAY && EQ_SLOT.equals(ti.desc)) {
                iconst4 = n;
                AbstractInsnNode cur = ti;
                while (cur != null) {
                    if (cur instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 3) {
                        astore3 = cur;
                        break;
                    }
                    cur = cur.getNext();
                }
                break;
            }
        }
        if (iconst4 == null || astore3 == null) {
            throw new IllegalStateException("Expected EquipmentSlot[4] allocation in computeItemRadiation(LivingEntity)");
        }
        AbstractInsnNode cur = iconst4;
        while (cur != astore3) {
            AbstractInsnNode nxt = cur.getNext();
            compLiving.instructions.remove(cur);
            cur = nxt;
        }
        compLiving.instructions.insertBefore(astore3,
            new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$opt6ArmorSlots", "[L" + EQ_SLOT + ";"));

        // 1d. tickRadiation(LivingEntity)V: cached quart biome + dirty player sync + skip 2nd resistance if total <= 0
        MethodNode tickRad = findMethod(cn, "tickRadiation", "(L" + LIVING + ";)V");
        resetMethodBody(tickRad);
        InsnList il = tickRad.instructions;

        // Locals:
        // 0: LivingEntity entity
        // 1: Level level
        // 2: RadiationCapability cap
        // 3: boolean dirty (int)
        // 4: BlockPos pos / Player player (temp) -> keep clean:
        //    4: BlockPos pos
        //    5: int qx
        //    6: int qy
        //    7: int qz
        //    8: ResourceKey dim
        //    9: ResourceKey biomeKey
        //   10: int cTicks
        //   11-12: double total
        //   13-14: double effective
        //   15-16: long hash (only inside player branch)
        LabelNode lClientRet = new LabelNode();
        LabelNode lCanIrrad = new LabelNode();
        LabelNode lNotPlayer = new LabelNode();
        LabelNode lAfterItem = new LabelNode();
        LabelNode lBiomeMiss = new LabelNode();
        LabelNode lBiomeIdNull = new LabelNode();
        LabelNode lBiomeIdDone = new LabelNode();
        LabelNode lAfterBiome = new LabelNode();
        LabelNode lAfterContagionDec = new LabelNode();
        LabelNode lAfterPlayerSync = new LabelNode();
        LabelNode lContagionZero = new LabelNode();
        LabelNode lAfterContagionDose = new LabelNode();
        LabelNode lTotalPos = new LabelNode();
        LabelNode lApply = new LabelNode();

        // Level level = entity.level(); if (level.isClientSide()) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCanIrrad));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lCanIrrad);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LIVING, LEVEL}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "canBeIrradiated", "(L" + LIVING + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lClientRet));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lClientRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LIVING, LEVEL}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ATT, "RADIATION", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getData", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // dirty = false

        // if (entity instanceof Player)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, PLAYER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotPlayer));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLAYER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "net/nuclearteam/createnuclear/foundation/utility/InventoryHashUtil", "compute", "(L" + PLAYER + ";)J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 15));
        il.add(new VarInsnNode(Opcodes.LLOAD, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getInventoryHash", "()J", false));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterItem));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.LLOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "setInventoryHash", "(J)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "computeItemRadiation", "(L" + PLAYER + ";)D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "setRadiation", "(D)V", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // dirty = true
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterItem));

        il.add(lNotPlayer);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "computeItemRadiation", "(L" + LIVING + ";)D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "setRadiation", "(D)V", false));

        // Cached 4x4x4 quart biome lookup
        il.add(lAfterItem);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "blockPosition", "()L" + BLOCK_POS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "dimension", "()L" + RES_KEY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // Hit check: qy == lastQY && qx == lastQX && qz == lastQZ && dim == lastDim
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "oalgo$opt6LastQY", "I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lBiomeMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "oalgo$opt6LastQX", "I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lBiomeMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "oalgo$opt6LastQZ", "I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lBiomeMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "oalgo$opt6LastDim", "L" + RES_KEY + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lBiomeMiss));

        // Cache hit
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "oalgo$opt6LastBiomeKey", "L" + RES_KEY + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterBiome));

        // Cache miss
        il.add(lBiomeMiss);
        il.add(new FrameNode(Opcodes.F_FULL, 9,
            new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RES_KEY},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBiome", "(L" + BLOCK_POS + ";)L" + HOLDER + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "unwrapKey", "()Ljava/util/Optional;", true));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RES_KEY));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6LastDim", "L" + RES_KEY + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6LastQX", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6LastQY", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6LastQZ", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6LastBiomeKey", "L" + RES_KEY + ";"));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lBiomeIdNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RES_KEY, "identifier", "()L" + IDENT + ";", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lBiomeIdDone));
        il.add(lBiomeIdNull);
        il.add(new FrameNode(Opcodes.F_FULL, 10,
            new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RES_KEY, RES_KEY},
            0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(lBiomeIdDone);
        il.add(new FrameNode(Opcodes.F_FULL, 10,
            new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RES_KEY, RES_KEY},
            1, new Object[]{IDENT}));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getLastBiomeLocation", "()L" + IDENT + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        LabelNode lBiomeEq = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, lBiomeEq));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "setLastBiomeLocation", "(L" + IDENT + ";)V", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // dirty = true
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterBiome));
        il.add(lBiomeEq);
        il.add(new FrameNode(Opcodes.F_FULL, 10,
            new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RES_KEY, RES_KEY},
            1, new Object[]{IDENT}));
        il.add(new InsnNode(Opcodes.POP));

        // Contagion ticks decrement
        il.add(lAfterBiome);
        il.add(new FrameNode(Opcodes.F_FULL, 10,
            new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RES_KEY, RES_KEY},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getContagionTicks", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFLE, lAfterContagionDec));
        il.add(new IincInsnNode(10, -1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "setContagionTicks", "(I)V", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // dirty = true

        // Player sync ONLY when dirty or initial sync
        il.add(lAfterContagionDec);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
            new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RES_KEY, RES_KEY, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, PLAYER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterPlayerSync));
        LabelNode lDoSync = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDoSync));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "oalgo$opt6Synced", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lAfterPlayerSync));
        il.add(lDoSync);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
            new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RES_KEY, RES_KEY, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6Synced", "Z"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLAYER));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ATT, "RADIATION", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "syncData", "(Ljava/util/function/Supplier;)V", false));

        // total = cap.getRadiation() + getRawBiomeRadiation(biomeKey) + (cTicks > 0 ? cap.getContagionDose() : 0.0)
        il.add(lAfterPlayerSync);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
            new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RES_KEY, RES_KEY, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getRadiation", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "getRawBiomeRadiation", "(L" + RES_KEY + ";)D", false));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFLE, lContagionZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getContagionDose", "()D", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterContagionDose));
        il.add(lContagionZero);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
            new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RES_KEY, RES_KEY, Opcodes.INTEGER},
            1, new Object[]{Opcodes.DOUBLE}));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(lAfterContagionDose);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
            new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RES_KEY, RES_KEY, Opcodes.INTEGER},
            2, new Object[]{Opcodes.DOUBLE, Opcodes.DOUBLE}));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 11));

        // Skip duplicate getRadiationResistance(entity) when total <= 0.0
        il.add(new VarInsnNode(Opcodes.DLOAD, 11));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGT, lTotalPos));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new VarInsnNode(Opcodes.DSTORE, 13));
        il.add(new JumpInsnNode(Opcodes.GOTO, lApply));

        il.add(lTotalPos);
        il.add(new FrameNode(Opcodes.F_FULL, 12,
            new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RES_KEY, RES_KEY, Opcodes.INTEGER, Opcodes.DOUBLE},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.DLOAD, 11));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "getRadiationResistance", "(L" + LIVING + ";)D", false));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new VarInsnNode(Opcodes.DSTORE, 13));

        il.add(lApply);
        il.add(new FrameNode(Opcodes.F_FULL, 13,
            new Object[]{LIVING, LEVEL, OWNER, Opcodes.INTEGER, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RES_KEY, RES_KEY, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.DLOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "applyEffects", "(L" + LIVING + ";D)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // =========================================================================
    // 2. Create-Suite :: CreateNuclear RadiationRegistry
    // =========================================================================
    private static void patchRadiationRegistry(ClassNode cn) {
        final String OWNER = cn.name;
        final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
        MethodNode get = findMethod(cn, "get", "(L" + ITEM_STACK + ";)D");
        resetMethodBody(get);
        InsnList il = get.instructions;

        LabelNode lNotEmpty = new LabelNode();
        LabelNode lCheckTags = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lZero = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DRETURN));

        il.add(lNotEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ITEM_STACK}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "ITEM_VALUE", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckTags));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        il.add(new InsnNode(Opcodes.DRETURN));

        il.add(lCheckTags);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ITEM_STACK}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "TAG_VALUE", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lZero));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "TAG_VALUE", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{ITEM_STACK, Opcodes.TOP, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/tags/TagKey"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        il.add(new InsnNode(Opcodes.DRETURN));

        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{ITEM_STACK, Opcodes.TOP, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lZero);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ITEM_STACK}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DRETURN));
    }

    // =========================================================================
    // 3. Create-Suite :: Railways DataFixesInternalsImpl
    // =========================================================================
    private static void patchRailwaysDfu(ClassNode cn) {
        final String OWNER = cn.name;
        final String TAG = "net/minecraft/nbt/Tag";
        final String COMPOUND = "net/minecraft/nbt/CompoundTag";
        final String LIST_TAG = "net/minecraft/nbt/ListTag";
        final String STR_TAG = "net/minecraft/nbt/StringTag";
        final String DFT = "net/minecraft/util/datafix/DataFixTypes";
        final String ENTRY = "com/railwayteam/railways/base/datafixerapi/DataFixesInternals$DataFixerEntry";

        // Helper: private static boolean oalgo$opt6HasRailwaysId(Tag tag)
        if (!hasMethod(cn, "oalgo$opt6HasRailwaysId", "(L" + TAG + ";)Z")) {
            MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$opt6HasRailwaysId", "(L" + TAG + ";)Z", null, null);
            InsnList h = helper.instructions;
            LabelNode lNotStr = new LabelNode();
            LabelNode lNotCompound = new LabelNode();
            LabelNode lCompLoop = new LabelNode();
            LabelNode lNotList = new LabelNode();
            LabelNode lListLoop = new LabelNode();
            LabelNode lRetFalse = new LabelNode();

            // if (tag instanceof StringTag st) return st.value().startsWith("railways:");
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new TypeInsnNode(Opcodes.INSTANCEOF, STR_TAG));
            h.add(new JumpInsnNode(Opcodes.IFEQ, lNotStr));
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new TypeInsnNode(Opcodes.CHECKCAST, STR_TAG));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR_TAG, "value", "()Ljava/lang/String;", false));
            h.add(new LdcInsnNode("railways:"));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
            h.add(new InsnNode(Opcodes.IRETURN));

            // if (tag instanceof CompoundTag ct)
            h.add(lNotStr);
            h.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{TAG}, 0, new Object[]{}));
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new TypeInsnNode(Opcodes.INSTANCEOF, COMPOUND));
            h.add(new JumpInsnNode(Opcodes.IFEQ, lNotCompound));
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new TypeInsnNode(Opcodes.CHECKCAST, COMPOUND));
            h.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "isEmpty", "()Z", false));
            h.add(new JumpInsnNode(Opcodes.IFNE, lRetFalse));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "values", "()Ljava/util/Collection;", false));
            h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            h.add(new VarInsnNode(Opcodes.ASTORE, 2));

            h.add(lCompLoop);
            h.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{TAG, COMPOUND, "java/util/Iterator"}, 0, new Object[]{}));
            h.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            h.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
            h.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            h.add(new TypeInsnNode(Opcodes.CHECKCAST, TAG));
            h.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$opt6HasRailwaysId", "(L" + TAG + ";)Z", false));
            h.add(new JumpInsnNode(Opcodes.IFEQ, lCompLoop));
            h.add(new InsnNode(Opcodes.ICONST_1));
            h.add(new InsnNode(Opcodes.IRETURN));

            // if (tag instanceof ListTag lt)
            h.add(lNotCompound);
            h.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{TAG}, 0, new Object[]{}));
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new TypeInsnNode(Opcodes.INSTANCEOF, LIST_TAG));
            h.add(new JumpInsnNode(Opcodes.IFEQ, lNotList));
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST_TAG));
            h.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIST_TAG, "size", "()I", false));
            h.add(new VarInsnNode(Opcodes.ISTORE, 2));
            h.add(new InsnNode(Opcodes.ICONST_0));
            h.add(new VarInsnNode(Opcodes.ISTORE, 3));

            h.add(lListLoop);
            h.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{TAG, LIST_TAG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            h.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.add(new VarInsnNode(Opcodes.ILOAD, 2));
            h.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRetFalse));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIST_TAG, "get", "(I)L" + TAG + ";", false));
            h.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$opt6HasRailwaysId", "(L" + TAG + ";)Z", false));
            LabelNode lListInc = new LabelNode();
            h.add(new JumpInsnNode(Opcodes.IFEQ, lListInc));
            h.add(new InsnNode(Opcodes.ICONST_1));
            h.add(new InsnNode(Opcodes.IRETURN));
            h.add(lListInc);
            h.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{TAG, LIST_TAG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            h.add(new IincInsnNode(3, 1));
            h.add(new JumpInsnNode(Opcodes.GOTO, lListLoop));

            h.add(lNotList);
            h.add(lRetFalse);
            h.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{TAG}, 0, new Object[]{}));
            h.add(new InsnNode(Opcodes.ICONST_0));
            h.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(helper);
        }

        // Rewrite updateWithAllFixers(DataFixTypes, CompoundTag)CompoundTag
        MethodNode m = findMethod(cn, "updateWithAllFixers", "(L" + DFT + ";L" + COMPOUND + ";)L" + COMPOUND + ";");
        resetMethodBody(m);
        InsnList il = m.instructions;
        LabelNode lRetOrig = new LabelNode();
        LabelNode lHasFixer = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "dataFixer", "L" + ENTRY + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetOrig));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetOrig));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTRY, "currentVersion", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "com/railwayteam/railways/base/datafixerapi/DataFixesInternals",
            "getModDataVersion", "(L" + COMPOUND + ";)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRetOrig));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$opt6HasRailwaysId", "(L" + TAG + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetOrig));

        il.add(lHasFixer);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTRY, "dataFixer", "()Lcom/mojang/datafixers/DataFixer;", false));
        il.add(new TypeInsnNode(Opcodes.NEW, "com/mojang/serialization/Dynamic"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/nbt/NbtOps", "INSTANCE", "Lnet/minecraft/nbt/NbtOps;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/mojang/serialization/Dynamic", "<init>",
            "(Lcom/mojang/serialization/DynamicOps;Ljava/lang/Object;)V", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DFT, "update",
            "(Lcom/mojang/datafixers/DataFixer;Lcom/mojang/serialization/Dynamic;II)Lcom/mojang/serialization/Dynamic;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/serialization/Dynamic", "getValue", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, COMPOUND));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lRetOrig);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{OWNER, DFT, COMPOUND}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    // =========================================================================
    // 4. Create-Suite :: ElectroEnergetics DevicesSavedData
    // =========================================================================
    private static void patchDevicesSavedData(ClassNode cn) {
        final String OWNER = cn.name;
        final String SL = "net/minecraft/server/level/ServerLevel";
        final String DFT = "com/george_vi/electroenergetics/devices/device/DeviceFeatureType";
        final String WREF = "java/lang/ref/WeakReference";

        addWeakCacheFieldAndClinit(cn, "oalgo$opt6Cache");

        // public boolean oalgo$opt6HasNoDevices(DeviceFeatureType)
        if (!hasMethod(cn, "oalgo$opt6HasNoDevices", "(L" + DFT + ";)Z")) {
            MethodNode hm = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$opt6HasNoDevices", "(L" + DFT + ";)Z", null, null);
            InsnList h = hm.instructions;
            LabelNode lTrue = new LabelNode();
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "DEVICES_BY_FEATURE_TYPE", "[Ljava/util/List;"));
            h.add(new VarInsnNode(Opcodes.ASTORE, 2));
            h.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, DFT, "id", "I"));
            h.add(new VarInsnNode(Opcodes.ISTORE, 3));
            h.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.add(new JumpInsnNode(Opcodes.IFLT, lTrue));
            h.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.add(new InsnNode(Opcodes.ARRAYLENGTH));
            h.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lTrue));
            h.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.add(new InsnNode(Opcodes.AALOAD));
            h.add(new VarInsnNode(Opcodes.ASTORE, 4));
            h.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));
            h.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            h.add(new InsnNode(Opcodes.IRETURN));
            h.add(lTrue);
            h.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{OWNER, DFT}, 0, new Object[]{}));
            h.add(new InsnNode(Opcodes.ICONST_1));
            h.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(hm);
        }

        // Rewrite load(ServerLevel)DevicesSavedData with WeakReference cache
        MethodNode load = findMethod(cn, "load", "(L" + SL + ";)L" + OWNER + ";");
        resetMethodBody(load);
        InsnList il = load.instructions;
        LabelNode lMiss = new LabelNode();
        LabelNode lRet = new LabelNode();

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$opt6Cache", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, WREF));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WREF, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "pendingTag", "Lnet/minecraft/nbt/CompoundTag;"));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lMiss);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{SL}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getDataStorage",
            "()Lnet/minecraft/world/level/storage/SavedDataStorage;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "TYPE", "Lnet/minecraft/world/level/saveddata/SavedDataType;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/storage/SavedDataStorage",
            "computeIfAbsent", "(Lnet/minecraft/world/level/saveddata/SavedDataType;)Lnet/minecraft/world/level/saveddata/SavedData;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "loadPending", "(L" + SL + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "pendingTag", "Lnet/minecraft/nbt/CompoundTag;"));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$opt6Cache", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, WREF));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WREF, "<init>", "(Ljava/lang/Object;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{SL, Opcodes.TOP, OWNER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    // =========================================================================
    // 5. Create-Suite :: ElectroEnergetics InfrastructureSavedData
    // =========================================================================
    private static void patchInfrastructureSavedData(ClassNode cn) {
        final String OWNER = cn.name;
        final String SL = "net/minecraft/server/level/ServerLevel";
        final String DSD = "com/george_vi/electroenergetics/devices/device/DevicesSavedData";
        final String DFT = "com/george_vi/electroenergetics/devices/device/DeviceFeatureType";
        final String WREF = "java/lang/ref/WeakReference";

        addWeakCacheFieldAndClinit(cn, "oalgo$opt6Cache");

        // public boolean oalgo$opt6HasNoActiveSimulation()
        if (!hasMethod(cn, "oalgo$opt6HasNoActiveSimulation", "()Z")) {
            MethodNode hm = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$opt6HasNoActiveSimulation", "()Z", null, null);
            InsnList h = hm.instructions;
            LabelNode lFalse = new LabelNode();
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "ALL_NODES", "Ljava/util/Map;"));
            h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            h.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "deviceSD", "L" + DSD + ";"));
            h.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "com/george_vi/electroenergetics/CEESimulatedDeviceFeatureTypes",
                "TICKING_ELECTRICAL", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder",
                "get", "()Ljava/lang/Object;", false));
            h.add(new TypeInsnNode(Opcodes.CHECKCAST, DFT));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DSD, "oalgo$opt6HasNoDevices", "(L" + DFT + ";)Z", false));
            h.add(new InsnNode(Opcodes.IRETURN));
            h.add(lFalse);
            h.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[]{}));
            h.add(new InsnNode(Opcodes.ICONST_0));
            h.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(hm);
        }

        // Helper: private static InfrastructureSavedData oalgo$opt6CacheGet(ServerLevel)
        if (!hasMethod(cn, "oalgo$opt6CacheGet", "(L" + SL + ";)L" + OWNER + ";")) {
            MethodNode mg = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$opt6CacheGet", "(L" + SL + ";)L" + OWNER + ";", null, null);
            InsnList h = mg.instructions;
            LabelNode lNull = new LabelNode();
            h.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$opt6Cache", "Ljava/util/Map;"));
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            h.add(new TypeInsnNode(Opcodes.CHECKCAST, WREF));
            h.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WREF, "get", "()Ljava/lang/Object;", false));
            h.add(new TypeInsnNode(Opcodes.CHECKCAST, OWNER));
            h.add(new VarInsnNode(Opcodes.ASTORE, 2));
            h.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            h.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "modulesInitialized", "Z"));
            h.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
            h.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "pendingTag", "Lnet/minecraft/nbt/CompoundTag;"));
            h.add(new JumpInsnNode(Opcodes.IFNONNULL, lNull));
            h.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "simulationInitialized", "Z"));
            h.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
            h.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.add(new InsnNode(Opcodes.ARETURN));
            h.add(lNull);
            h.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{SL}, 0, new Object[]{}));
            h.add(new InsnNode(Opcodes.ACONST_NULL));
            h.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mg);
        }

        // Helper: private static InfrastructureSavedData oalgo$opt6CachePut(ServerLevel, InfrastructureSavedData)
        if (!hasMethod(cn, "oalgo$opt6CachePut", "(L" + SL + ";L" + OWNER + ";)L" + OWNER + ";")) {
            MethodNode mp = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$opt6CachePut", "(L" + SL + ";L" + OWNER + ";)L" + OWNER + ";", null, null);
            InsnList h = mp.instructions;
            LabelNode lRet = new LabelNode();
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "modulesInitialized", "Z"));
            h.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "pendingTag", "Lnet/minecraft/nbt/CompoundTag;"));
            h.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "simulationInitialized", "Z"));
            h.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            h.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$opt6Cache", "Ljava/util/Map;"));
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new TypeInsnNode(Opcodes.NEW, WREF));
            h.add(new InsnNode(Opcodes.DUP));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WREF, "<init>", "(Ljava/lang/Object;)V", false));
            h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            h.add(new InsnNode(Opcodes.POP));
            h.add(lRet);
            h.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{SL, OWNER}, 0, new Object[]{}));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mp);
        }

        // Splice into load(ServerLevel) using stack-only entry check + ARETURN wrapper (preserves all relative frames)
        MethodNode load = findMethod(cn, "load", "(L" + SL + ";)L" + OWNER + ";");
        LabelNode lMiss = new LabelNode();
        InsnList head = new InsnList();
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        head.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$opt6CacheGet", "(L" + SL + ";)L" + OWNER + ";", false));
        head.add(new InsnNode(Opcodes.DUP));
        head.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        head.add(new InsnNode(Opcodes.ARETURN));
        head.add(lMiss);
        head.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{OWNER}));
        head.add(new InsnNode(Opcodes.POP));
        load.instructions.insert(head);

        // Wrap final ARETURN (skip the one we just inserted at index < 10)
        AbstractInsnNode lastRet = null;
        for (AbstractInsnNode n = load.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.ARETURN) {
                lastRet = n;
                break;
            }
        }
        if (lastRet == null) {
            throw new IllegalStateException("ARETURN not found in InfrastructureSavedData.load");
        }
        InsnList tail = new InsnList();
        tail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tail.add(new InsnNode(Opcodes.SWAP));
        tail.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$opt6CachePut", "(L" + SL + ";L" + OWNER + ";)L" + OWNER + ";", false));
        load.instructions.insertBefore(lastRet, tail);
    }

    // =========================================================================
    // 6. Create-Suite :: ElectroEnergetics SimulationTicker
    // =========================================================================
    private static void patchSimulationTicker(ClassNode cn) {
        final String ISD = "com/george_vi/electroenergetics/simulation/infrastructure/InfrastructureSavedData";
        MethodNode tick = findMethod(cn, "tick", "()V");
        // Find the first RETURN (right after isFrozen() check at bci 13)
        AbstractInsnNode firstRet = null;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                firstRet = n;
                break;
            }
        }
        if (firstRet == null) {
            throw new IllegalStateException("isFrozen RETURN not found in SimulationTicker.tick");
        }
        // Advance past the label/frame immediately after firstRet (bci 14 has F_SAME [this])
        AbstractInsnNode insertBefore = nextReal(firstRet.getNext());
        if (insertBefore == null) {
            throw new IllegalStateException("No instruction after isFrozen RETURN in SimulationTicker.tick");
        }
        LabelNode lActive = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sd", "L" + ISD + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISD, "oalgo$opt6HasNoActiveSimulation", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lActive));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lActive);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        tick.instructions.insertBefore(insertBefore, guard);
    }

    // =========================================================================
    // 7. Create-Suite :: ElectroEnergetics SimulatorProfiler + ResultEntry
    // =========================================================================
    private static void patchSimulatorProfiler(ClassNode cn) {
        final String OWNER = cn.name;
        final String RE = "com/george_vi/electroenergetics/simulation/util/SimulatorProfiler$ResultEntry";
        MethodNode clear = findMethod(cn, "clear", "()V");
        resetMethodBody(clear);
        InsnList il = clear.instructions;
        LabelNode lCheckTimes = new LabelNode();
        LabelNode lZero = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "root", "L" + RE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RE, "childrenClear", "()V", false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "entryStack", "Ljava/util/Deque;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Deque", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCheckTimes));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "entryStack", "Ljava/util/Deque;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Deque", "clear", "()V", true));

        il.add(lCheckTimes);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "startTimes", "Ljava/util/Deque;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Deque", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "startTimes", "Ljava/util/Deque;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Deque", "clear", "()V", true));

        il.add(lZero);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "profilerOverheadNanos", "J"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "threadedNanos", "J"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "solverNanos", "J"));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    private static void patchSimulatorProfilerResultEntry(ClassNode cn) {
        final String OWNER = cn.name;
        // getOrCreateChild(String)ResultEntry: direct get() before allocate + put()
        MethodNode goc = findMethod(cn, "getOrCreateChild", "(Ljava/lang/String;)L" + OWNER + ";");
        resetMethodBody(goc);
        InsnList il = goc.instructions;
        LabelNode lMiss = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "childrenMap", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lMiss);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{OWNER, "java/lang/String"}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, OWNER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OWNER, "<init>", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "children", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "childrenMap", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        // childrenClear()V: skip clearing empty collections
        MethodNode cc = findMethod(cn, "childrenClear", "()V");
        resetMethodBody(cc);
        InsnList c = cc.instructions;
        LabelNode lZero = new LabelNode();
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "children", "Ljava/util/List;"));
        c.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        c.add(new JumpInsnNode(Opcodes.IFNE, lZero));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "children", "Ljava/util/List;"));
        c.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "childrenMap", "Ljava/util/Map;"));
        c.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        c.add(lZero);
        c.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[]{}));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new InsnNode(Opcodes.LCONST_0));
        c.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "timeTookNanos", "J"));
        c.add(new InsnNode(Opcodes.RETURN));
    }

    // =========================================================================
    // 8. Create-Suite :: ElectroEnergetics GameEvents
    // =========================================================================
    private static void patchElectroGameEvents(ClassNode cn) {
        final String EVT = "net/neoforged/neoforge/event/tick/LevelTickEvent$Post";
        final String SL = "net/minecraft/server/level/ServerLevel";
        final String SP = "net/minecraft/server/level/ServerPlayer";
        final String ISD = "com/george_vi/electroenergetics/simulation/infrastructure/InfrastructureSavedData";
        final String WSYNC = "com/george_vi/electroenergetics/content/wire/WireSync";
        final String VEC3 = "net/minecraft/world/phys/Vec3";

        MethodNode m = findMethod(cn, "serverLevelTickEvent", "(L" + EVT + ";)V");
        resetMethodBody(m);
        InsnList il = m.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lLoop = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVT, "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ISD, "load", "(L" + SL + ";)L" + ISD + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISD, "tick", "()V", false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "players", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 7,
            new Object[]{EVT, "net/minecraft/world/level/Level", SL, ISD, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SP, "position", "()L" + VEC3 + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ISD, "wireSync", "L" + WSYNC + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "pack", "(II)J", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WSYNC, "handlePlayerEnterNewSection", "(L" + SP + ";J)V", false));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{EVT}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // =========================================================================
    // 9. Create-Suite :: Simulated PhysicsStaffSubLevelObserver + Handler
    // =========================================================================
    private static void patchPhysicsStaffObserver(ClassNode cn) {
        final String OWNER = cn.name;
        final String HANDLER = "dev/simulated_team/simulated/content/physics_staff/PhysicsStaffServerHandler";
        final String SL = "net/minecraft/server/level/ServerLevel";

        addFieldIfMissing(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt6CachedHandler", "L" + HANDLER + ";", null);

        MethodNode get = findMethod(cn, "getPhysicsHandler", "()L" + HANDLER + ";");
        resetMethodBody(get);
        InsnList il = get.instructions;
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "oalgo$opt6CachedHandler", "L" + HANDLER + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "level", "L" + SL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HANDLER, "get", "(L" + SL + ";)L" + HANDLER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6CachedHandler", "L" + HANDLER + ";"));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{OWNER, HANDLER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    private static void patchPhysicsStaffHandler(ClassNode cn) {
        MethodNode tick = findMethod(cn, "tick", "()V");
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "draggingSessions", "Ljava/util/Map;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "draggingSessionsDirty", "Z"));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        tick.instructions.insert(guard);
    }

    // =========================================================================
    // 10. Create-Suite :: CreateAddition WireGraphVerifier + WireGraph
    // =========================================================================
    private static void patchWireGraphVerifier(ClassNode cn) {
        if (!hasMethod(cn, "oalgo$opt6IsIdle", "()Z")) {
            MethodNode hm = new MethodNode(Opcodes.ACC_SYNTHETIC, "oalgo$opt6IsIdle", "()Z", null, null);
            InsnList h = hm.instructions;
            LabelNode lFalse = new LabelNode();
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "queued", "Lit/unimi/dsi/fastutil/longs/LongOpenHashSet;"));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/longs/LongOpenHashSet", "isEmpty", "()Z", false));
            h.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "readQueue", "Lit/unimi/dsi/fastutil/longs/LongArrayFIFOQueue;"));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/longs/LongArrayFIFOQueue", "isEmpty", "()Z", false));
            h.add(new InsnNode(Opcodes.IRETURN));
            h.add(lFalse);
            h.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
            h.add(new InsnNode(Opcodes.ICONST_0));
            h.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(hm);
        }
    }

    private static void patchWireGraph(ClassNode cn) {
        final String OWNER = cn.name;
        final String VER = "com/mrh0/createaddition/energy/network/WireGraphVerifier";
        MethodNode tick = findMethod(cn, "tick", "()V");
        AbstractInsnNode firstRet = null;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                firstRet = n;
                break;
            }
        }
        if (firstRet == null) {
            throw new IllegalStateException("closed RETURN not found in WireGraph.tick");
        }
        AbstractInsnNode insertBefore = nextReal(firstRet.getNext());
        if (insertBefore == null) {
            throw new IllegalStateException("No instruction after closed RETURN in WireGraph.tick");
        }
        LabelNode lActive = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "networks", "Ljava/util/Set;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lActive));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "dirtyPorts", "Ljava/util/Set;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lActive));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "danglingCandidates", "Ljava/util/Set;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lActive));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "bridges", "Lit/unimi/dsi/fastutil/longs/LongOpenHashSet;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/longs/LongOpenHashSet", "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lActive));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "verifier", "L" + VER + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VER, "oalgo$opt6IsIdle", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lActive));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lActive);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        tick.instructions.insertBefore(insertBefore, guard);
    }

    // =========================================================================
    // 11. Create-Suite :: CreateTrainParts CatenaryNetwork
    // =========================================================================
    private static void patchCatenaryNetwork(ClassNode cn) {
        final String OWNER = cn.name;
        final String SL = "net/minecraft/server/level/ServerLevel";
        final String WREF = "java/lang/ref/WeakReference";

        addWeakCacheFieldAndClinit(cn, "oalgo$opt6Cache");

        // Rewrite get(ServerLevel)CatenaryNetwork with WeakReference cache
        MethodNode get = findMethod(cn, "get", "(L" + SL + ";)L" + OWNER + ";");
        resetMethodBody(get);
        InsnList il = get.instructions;
        LabelNode lMiss = new LabelNode();

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$opt6Cache", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, WREF));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WREF, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "level", "L" + SL + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lMiss);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{SL}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getDataStorage",
            "()Lnet/minecraft/world/level/storage/SavedDataStorage;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "TYPE", "Lnet/minecraft/world/level/saveddata/SavedDataType;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/storage/SavedDataStorage",
            "computeIfAbsent", "(Lnet/minecraft/world/level/saveddata/SavedDataType;)Lnet/minecraft/world/level/saveddata/SavedData;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "level", "L" + SL + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$opt6Cache", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, WREF));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WREF, "<init>", "(Ljava/lang/Object;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Guard tickForeign()V when nodes.isEmpty() right after level == null return
        MethodNode tf = findMethod(cn, "tickForeign", "()V");
        AbstractInsnNode firstRet = null;
        for (AbstractInsnNode n = tf.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                firstRet = n;
                break;
            }
        }
        if (firstRet == null) {
            throw new IllegalStateException("level==null RETURN not found in CatenaryNetwork.tickForeign");
        }
        AbstractInsnNode insertBefore = nextReal(firstRet.getNext());
        if (insertBefore == null) {
            throw new IllegalStateException("No instruction after level==null RETURN in CatenaryNetwork.tickForeign");
        }
        LabelNode lHasNodes = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "nodes", "Ljava/util/Map;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lHasNodes));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lHasNodes);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        tf.instructions.insertBefore(insertBefore, guard);
    }

    // =========================================================================
    // 12. Create-Suite :: CRN ModUtils + TrainManager
    // =========================================================================
    private static void patchCrnModUtils(ClassNode cn) {
        MethodNode twt = findMethod(cn, "transformWorldTime", "(J)J");
        LabelNode lFallback = new LabelNode();
        InsnList fast = new InsnList();
        fast.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "de/mrjulsen/mcdragonlib/util/time/DLTime", "defaultTimeSystem",
            "()Lde/mrjulsen/mcdragonlib/util/time/ITimeSystem;", false));
        fast.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "de/mrjulsen/mcdragonlib/util/time/VanillaTimeSystem", "INSTANCE",
            "Lde/mrjulsen/mcdragonlib/util/time/VanillaTimeSystem;"));
        fast.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFallback));
        fast.add(new VarInsnNode(Opcodes.LLOAD, 0));
        fast.add(new InsnNode(Opcodes.LRETURN));
        fast.add(lFallback);
        fast.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        twt.instructions.insert(fast);
    }

    private static void patchCrnTrainManager(ClassNode cn) {
        MethodNode tl = findMethod(cn, "tickLive", "(J)V");
        LabelNode lHasTrains = new LabelNode();
        InsnList fast = new InsnList();
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "trains", "Ljava/util/Map;"));
        fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        fast.add(new JumpInsnNode(Opcodes.IFEQ, lHasTrains));
        fast.add(new InsnNode(Opcodes.RETURN));
        fast.add(lHasTrains);
        fast.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        tl.instructions.insert(fast);
    }

    // =========================================================================
    // 13. Mekanism-Suite :: PlayerExposure
    // =========================================================================
    private static void patchMekPlayerExposure(ClassNode cn) {
        final String LIVING = "net/minecraft/world/entity/LivingEntity";
        final String LEVEL = "net/minecraft/world/level/Level";
        final String MAT = "mekanism/common/registries/MekanismAttachmentTypes";
        final String RLD = "mekanism/common/lib/radiation/RadiationLevelData";
        final String DH = "Lnet/neoforged/neoforge/registries/DeferredHolder;";

        MethodNode m = findMethod(cn, "updateEntityRadiation", "(L" + LIVING + ";)V");
        AbstractInsnNode firstRet = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                firstRet = n;
                break;
            }
        }
        if (firstRet == null) {
            throw new IllegalStateException("isGlobalRadiationEnabled RETURN not found in PlayerExposure.updateEntityRadiation");
        }
        AbstractInsnNode insertBefore = nextReal(firstRet.getNext());
        if (insertBefore == null) {
            throw new IllegalStateException("No instruction after RETURN in PlayerExposure.updateEntityRadiation");
        }

        // Stack-only guard (0 extra locals so all downstream frames stay identical!):
        // if (!entity.hasData(RADIATION)) {
        //     RadiationLevelData rld = (RadiationLevelData) entity.level().getExistingDataOrNull(RADIATION_LEVEL_DATA);
        //     if (rld == null || rld.isEmpty()) return;
        // }
        LabelNode lCont = new LabelNode();
        LabelNode lPopRet = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, MAT, "RADIATION", DH));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "hasData", "(Ljava/util/function/Supplier;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "level", "()L" + LEVEL + ";", false));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, MAT, "RADIATION_LEVEL_DATA", DH));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getExistingDataOrNull",
            "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        guard.add(new TypeInsnNode(Opcodes.CHECKCAST, RLD));
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lPopRet));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RLD, "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lPopRet);
        guard.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{RLD}));
        guard.add(new InsnNode(Opcodes.POP));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.insertBefore(insertBefore, guard);
    }

    // =========================================================================
    // 14. Mekanism-Suite :: RadiationEntity
    // =========================================================================
    private static void patchMekRadiationEntity(ClassNode cn) {
        final String OWNER = cn.name;
        final String LIVING = "net/minecraft/world/entity/LivingEntity";
        final String MAT = "mekanism/common/registries/MekanismAttachmentTypes";
        final String DH = "Lnet/neoforged/neoforge/registries/DeferredHolder;";

        // 14a. update()V: right after first RETURN (bci 34 -> bci 35 F_SAME [this]), guard !entity.hasData(RADIATION)
        MethodNode update = findMethod(cn, "update", "()V");
        AbstractInsnNode firstRet = null;
        for (AbstractInsnNode n = update.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                firstRet = n;
                break;
            }
        }
        if (firstRet == null) {
            throw new IllegalStateException("first RETURN not found in RadiationEntity.update");
        }
        AbstractInsnNode insertBefore = nextReal(firstRet.getNext());
        if (insertBefore == null) {
            throw new IllegalStateException("No instruction after first RETURN in RadiationEntity.update");
        }
        LabelNode lHasData = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "entity", "L" + LIVING + ";"));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, MAT, "RADIATION", DH));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "hasData", "(Ljava/util/function/Supplier;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lHasData));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lHasData);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        update.instructions.insertBefore(insertBefore, guard);

        // 14b. decay()V: skip if !hasData or getRadiation() <= baselineRadiation()
        MethodNode decay = findMethod(cn, "decay", "()V");
        resetMethodBody(decay);
        InsnList il = decay.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "entity", "L" + LIVING + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MAT, "RADIATION", DH));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "hasData", "(Ljava/util/function/Supplier;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getRadiation", "()D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 1));
        il.add(new VarInsnNode(Opcodes.DLOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "mekanism/api/radiation/IRadiationManager", "INSTANCE",
            "Lmekanism/api/radiation/IRadiationManager;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mekanism/api/radiation/IRadiationManager",
            "baselineRadiation", "()D", true));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFLE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.DLOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "mekanism/common/config/MekanismConfig", "general",
            "Lmekanism/common/config/GeneralConfig;"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "mekanism/common/config/GeneralConfig",
            "radiationTargetDecayRate", "Lmekanism/common/config/value/CachedDoubleValue;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mekanism/common/config/value/CachedDoubleValue",
            "get", "()D", false));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "set", "(D)V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // =========================================================================
    // 15. Mekanism-Suite :: MultiblockManager
    // =========================================================================
    private static void patchMekMultiblockManager(ClassNode cn) {
        final String OWNER = cn.name;
        final String CLQ = "java/util/concurrent/ConcurrentLinkedQueue";

        addFieldIfMissing(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt6Dirty", "L" + CLQ + ";", null);
        addFieldIfMissing(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt6Queued", "Z", null);

        InsnList cl = new InsnList();
        cl.add(new TypeInsnNode(Opcodes.NEW, CLQ));
        cl.add(new InsnNode(Opcodes.DUP));
        cl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CLQ, "<init>", "()V", false));
        cl.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "oalgo$opt6Dirty", "L" + CLQ + ";"));
        appendToClinit(cn, cl);

        // markTicked(MultiblockData)V: enqueue this into oalgo$opt6Dirty if !oalgo$opt6Queued
        MethodNode mt = findMethod(cn, "markTicked", "(Lmekanism/common/lib/multiblock/MultiblockData;)V");
        LabelNode lRet = new LabelNode();
        InsnList enq = new InsnList();
        enq.add(new VarInsnNode(Opcodes.ALOAD, 0));
        enq.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "oalgo$opt6Queued", "Z"));
        enq.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        enq.add(new VarInsnNode(Opcodes.ALOAD, 0));
        enq.add(new InsnNode(Opcodes.ICONST_1));
        enq.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6Queued", "Z"));
        enq.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$opt6Dirty", "L" + CLQ + ";"));
        enq.add(new VarInsnNode(Opcodes.ALOAD, 0));
        enq.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLQ, "add", "(Ljava/lang/Object;)Z", false));
        enq.add(new InsnNode(Opcodes.POP));
        enq.add(lRet);
        enq.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{OWNER, "mekanism/common/lib/multiblock/MultiblockData"}, 0, new Object[]{}));
        appendBeforeReturn(mt, enq);

        // endOfTickEvent(ServerTickEvent$Post)V: drain oalgo$opt6Dirty in O(active)
        MethodNode eot = findMethod(cn, "endOfTickEvent", "(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Post;)V");
        resetMethodBody(eot);
        InsnList il = eot.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"net/neoforged/neoforge/event/tick/ServerTickEvent$Post"}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$opt6Dirty", "L" + CLQ + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLQ, "poll", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6Queued", "Z"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OWNER, "endOfTick", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"net/neoforged/neoforge/event/tick/ServerTickEvent$Post"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // =========================================================================
    // 16. AE2-Suite :: ServerGridRepo
    // =========================================================================
    private static void patchAe2ServerGridRepo(ClassNode cn) {
        final String OWNER = cn.name;
        final String GRID = "appeng/me/Grid";
        final String OSET = "Lit/unimi/dsi/fastutil/objects/ObjectSet;";

        addFieldIfMissing(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt6Unmodifiable", "Ljava/util/Set;", null);
        addFieldIfMissing(cn, Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt6Dirty", "Z", null);

        // <init>()V: cache Collections.unmodifiableSet(this.networks)
        MethodNode init = findMethod(cn, "<init>", "()V");
        InsnList initAdd = new InsnList();
        initAdd.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initAdd.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initAdd.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "networks", OSET));
        initAdd.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "unmodifiableSet",
            "(Ljava/util/Set;)Ljava/util/Set;", false));
        initAdd.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6Unmodifiable", "Ljava/util/Set;"));
        appendBeforeReturn(init, initAdd);

        // getNetworks()Set: return cached view
        MethodNode gn = findMethod(cn, "getNetworks", "()Ljava/util/Set;");
        resetMethodBody(gn);
        gn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "oalgo$opt6Unmodifiable", "Ljava/util/Set;"));
        gn.instructions.add(new InsnNode(Opcodes.ARETURN));

        // addNetwork / removeNetwork -> oalgo$opt6Dirty = true
        for (String mname : new String[]{"addNetwork", "removeNetwork"}) {
            MethodNode m = findMethod(cn, mname, "(L" + GRID + ";)V");
            InsnList d = new InsnList();
            d.add(new VarInsnNode(Opcodes.ALOAD, 0));
            d.add(new InsnNode(Opcodes.ICONST_1));
            d.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6Dirty", "Z"));
            appendBeforeReturn(m, d);
        }

        // clear -> oalgo$opt6Dirty = false
        MethodNode clr = findMethod(cn, "clear", "()V");
        InsnList c = new InsnList();
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new InsnNode(Opcodes.ICONST_0));
        c.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6Dirty", "Z"));
        appendBeforeReturn(clr, c);

        // updateNetworks -> short-circuit if toRemove & toAdd both empty; clear dirty flag
        MethodNode un = findMethod(cn, "updateNetworks", "()V");
        LabelNode lDoUpdate = new LabelNode();
        InsnList fast = new InsnList();
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "toRemove", OSET));
        fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/ObjectSet", "isEmpty", "()Z", true));
        fast.add(new JumpInsnNode(Opcodes.IFEQ, lDoUpdate));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "toAdd", OSET));
        fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/ObjectSet", "isEmpty", "()Z", true));
        fast.add(new JumpInsnNode(Opcodes.IFEQ, lDoUpdate));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new InsnNode(Opcodes.ICONST_0));
        fast.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6Dirty", "Z"));
        fast.add(new InsnNode(Opcodes.RETURN));
        fast.add(lDoUpdate);
        fast.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        un.instructions.insert(fast);

        AbstractInsnNode lastRet = null;
        for (AbstractInsnNode n = un.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) { lastRet = n; break; }
        }
        InsnList clrDirty = new InsnList();
        clrDirty.add(new VarInsnNode(Opcodes.ALOAD, 0));
        clrDirty.add(new InsnNode(Opcodes.ICONST_0));
        clrDirty.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$opt6Dirty", "Z"));
        un.instructions.insertBefore(lastRet, clrDirty);

        // Package-private helper: final void oalgo$opt6UpdateIfDirty()
        if (!hasMethod(cn, "oalgo$opt6UpdateIfDirty", "()V")) {
            MethodNode hm = new MethodNode(Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "oalgo$opt6UpdateIfDirty", "()V", null, null);
            LabelNode lRet = new LabelNode();
            hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hm.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "oalgo$opt6Dirty", "Z"));
            hm.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "updateNetworks", "()V", false));
            hm.instructions.add(lRet);
            hm.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[]{}));
            hm.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(hm);
        }

        // Package-private helper: static Iterator oalgo$opt6Iterator(Set)
        if (!hasMethod(cn, "oalgo$opt6Iterator", "(Ljava/util/Set;)Ljava/util/Iterator;")) {
            MethodNode hm = new MethodNode(Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$opt6Iterator", "(Ljava/util/Set;)Ljava/util/Iterator;", null, null);
            LabelNode lNonEmpty = new LabelNode();
            hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
            hm.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
            hm.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections",
                "emptyIterator", "()Ljava/util/Iterator;", false));
            hm.instructions.add(new InsnNode(Opcodes.ARETURN));
            hm.instructions.add(lNonEmpty);
            hm.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/Set"}, 0, new Object[]{}));
            hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            hm.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(hm);
        }
    }

    // =========================================================================
    // 17. AE2-Suite :: TickHandler (zero new branches/frames!)
    // =========================================================================
    private static void patchAe2TickHandler(ClassNode cn) {
        final String REPO = "appeng/hooks/ticking/ServerGridRepo";
        int updateReplaced = 0;
        int iterReplaced = 0;

        for (String mname : new String[]{"onServerLevelTickStart", "onServerLevelTickEnd", "onServerTickEnd"}) {
            MethodNode target = null;
            for (MethodNode mn : cn.methods) {
                if (mname.equals(mn.name)) { target = mn; break; }
            }
            if (target == null) {
                throw new IllegalStateException("Missing TickHandler." + mname);
            }
            for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi) {
                    if (REPO.equals(mi.owner) && "updateNetworks".equals(mi.name) && "()V".equals(mi.desc)) {
                        mi.name = "oalgo$opt6UpdateIfDirty";
                        updateReplaced++;
                    } else if (REPO.equals(mi.owner) && "getNetworks".equals(mi.name) && "()Ljava/util/Set;".equals(mi.desc)) {
                        AbstractInsnNode nxt = nextReal(n.getNext());
                        if (nxt instanceof MethodInsnNode mi2 && "java/util/Set".equals(mi2.owner)
                                && "iterator".equals(mi2.name) && "()Ljava/util/Iterator;".equals(mi2.desc)) {
                            MethodInsnNode rep = new MethodInsnNode(Opcodes.INVOKESTATIC, REPO,
                                "oalgo$opt6Iterator", "(Ljava/util/Set;)Ljava/util/Iterator;", false);
                            target.instructions.set(mi2, rep);
                            iterReplaced++;
                        }
                    }
                }
            }
        }
        if (updateReplaced != 1 || iterReplaced != 3) {
            throw new IllegalStateException("Unexpected TickHandler replacements: update=" + updateReplaced + ", iter=" + iterReplaced);
        }
    }

    // =========================================================================
    // 18. AE2-Suite :: AE2LT OwnedEntityArmorHandler
    // =========================================================================
    private static void patchAe2OwnedEntityArmorHandler(ClassNode cn) {
        final String OWNER = cn.name;
        final String EQ = "net/minecraft/world/entity/EquipmentSlot";
        final String LIVING = "net/minecraft/world/entity/LivingEntity";
        final String SP = "net/minecraft/server/level/ServerPlayer";
        final String STACK = "net/minecraft/world/item/ItemStack";
        final String BASE_ARMOR = "com/moakiee/ae2lt/celestweave/BaseCelestweaveArmorItem";

        addFieldIfMissing(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt6Slots", "[L" + EQ + ";", null);
        InsnList cl = new InsnList();
        cl.add(new InsnNode(Opcodes.ICONST_4));
        cl.add(new TypeInsnNode(Opcodes.ANEWARRAY, EQ));
        String[] slots = {"HEAD", "CHEST", "LEGS", "FEET"};
        for (int i = 0; i < 4; i++) {
            cl.add(new InsnNode(Opcodes.DUP));
            cl.add(new InsnNode(Opcodes.ICONST_0 + i));
            cl.add(new FieldInsnNode(Opcodes.GETSTATIC, EQ, slots[i], "L" + EQ + ";"));
            cl.add(new InsnNode(Opcodes.AASTORE));
        }
        cl.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "oalgo$opt6Slots", "[L" + EQ + ";"));
        appendToClinit(cn, cl);

        MethodNode m = findMethod(cn, "tickArmor", "(L" + LIVING + ";)V");
        resetMethodBody(m);
        InsnList il = m.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDirect = new LabelNode();
        LabelNode lTickStack = new LabelNode();
        LabelNode lContinue = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();
        LabelNode lRet = new LabelNode();

        // locals: 0=entity, 1=hasAny(int), 2=isServerPlayer(int), 3=slots[], 4=i(int), 5=stack
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SP));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$opt6Slots", "[L" + EQ + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{LIVING, Opcodes.INTEGER, Opcodes.INTEGER, "[L" + EQ + ";", Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfterLoop));

        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDirect));
        // ServerPlayer path: exact CelestweaveEquipmentAccess.findArmor
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "com/moakiee/ae2lt/celestweave/phase/CelestweaveEquipmentAccess", "findArmor",
            "(L" + LIVING + ";L" + EQ + ";)L" + STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lContinue));
        il.add(new JumpInsnNode(Opcodes.GOTO, lTickStack));

        // Non-player direct fast-path (100% identical to findArmor when !(entity instanceof ServerPlayer))
        il.add(lDirect);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{LIVING, Opcodes.INTEGER, Opcodes.INTEGER, "[L" + EQ + ";", Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getItemBySlot", "(L" + EQ + ";)L" + STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lContinue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lContinue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, BASE_ARMOR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));

        il.add(lTickStack);
        il.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{LIVING, Opcodes.INTEGER, Opcodes.INTEGER, "[L" + EQ + ";", Opcodes.INTEGER, STACK},
            0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/api/distmarker/Dist", "DEDICATED_SERVER",
            "Lnet/neoforged/api/distmarker/Dist;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "com/moakiee/ae2lt/celestweave/service/ArmorTickService", "tickEquipped",
            "(L" + LIVING + ";L" + STACK + ";ZLnet/minecraft/core/HolderGetter$Provider;Lnet/neoforged/api/distmarker/Dist;)V", false));

        il.add(lContinue);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{LIVING, Opcodes.INTEGER, Opcodes.INTEGER, "[L" + EQ + ";", Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lAfterLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LIVING, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "com/moakiee/ae2lt/celestweave/service/ArmorCapabilityCollector", "clearCache", "(L" + LIVING + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "com/moakiee/ae2lt/celestweave/CelestweaveArmorUtilityHandler", "tickEntityUtilities", "(L" + LIVING + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "com/moakiee/ae2lt/celestweave/CelestweaveArmorUndyingHandler", "tryProtectDeadOrDying", "(L" + LIVING + ";)V", false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{LIVING}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // =========================================================================
    // 19. RefinedStorage-Suite :: SecurityNetworkComponentImpl
    // =========================================================================
    private static void patchRsSecurityNetwork(ClassNode cn) {
        final String OWNER = cn.name;
        final String PERM = "com/refinedmods/refinedstorage/api/network/security/Permission";
        final String ACTOR = "com/refinedmods/refinedstorage/api/network/security/SecurityActor";
        final String POLICY = "com/refinedmods/refinedstorage/api/network/security/SecurityPolicy";
        final String PROV = "com/refinedmods/refinedstorage/api/network/security/SecurityDecisionProvider";
        final String DEC = "com/refinedmods/refinedstorage/api/network/security/SecurityDecision";
        final String VAL = "com/refinedmods/refinedstorage/api/core/CoreValidations";

        MethodNode m = findMethod(cn, "isAllowed", "(L" + PERM + ";L" + ACTOR + ";)Z");
        resetMethodBody(m);
        InsnList il = m.instructions;

        // locals: 0=this, 1=perm, 2=actor, 3=hasActive, 4=hasDeny, 5=hasAllow, 6=it, 7=prov, 8=dec
        LabelNode lDefault = new LabelNode();
        LabelNode lLoop1 = new LabelNode();
        LabelNode lAfterLoop1 = new LabelNode();
        LabelNode lCheckAllow1 = new LabelNode();
        LabelNode lLoop2 = new LabelNode();
        LabelNode lAfterLoop2 = new LabelNode();
        LabelNode lCheckAllow2 = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "providers", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDefault));

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // hasActive
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // hasDeny
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // hasAllow
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "providers", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lLoop1);
        il.add(new FrameNode(Opcodes.F_FULL, 7,
            new Object[]{OWNER, PERM, ACTOR, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator"},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterLoop1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PROV));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PROV, "isProviderActive", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop1));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PROV, "isAllowed", "(L" + PERM + ";L" + ACTOR + ";)L" + DEC + ";", true));
        il.add(new LdcInsnNode("Decision cannot be null"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VAL, "validateNotNull",
            "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, DEC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DEC, "DENY", "L" + DEC + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCheckAllow1));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop1));

        il.add(lCheckAllow1);
        il.add(new FrameNode(Opcodes.F_FULL, 9,
            new Object[]{OWNER, PERM, ACTOR, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator", PROV, DEC},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DEC, "ALLOW", "L" + DEC + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lLoop1));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop1));

        il.add(lAfterLoop1);
        il.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{OWNER, PERM, ACTOR, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDefault));
        LabelNode lNotDeny1 = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotDeny1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lNotDeny1);
        il.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{OWNER, PERM, ACTOR, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        LabelNode lFallback = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Fallback pass: reuse local 4=fbDeny, 5=fbAllow
        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{OWNER, PERM, ACTOR}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "providers", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lLoop2);
        il.add(new FrameNode(Opcodes.F_FULL, 7,
            new Object[]{OWNER, PERM, ACTOR, Opcodes.TOP, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator"},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterLoop2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PROV));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PROV, "isProviderActive", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PROV, "isAllowed", "(L" + PERM + ";)L" + DEC + ";", true));
        il.add(new LdcInsnNode("Decision cannot be null"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VAL, "validateNotNull",
            "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, DEC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DEC, "DENY", "L" + DEC + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCheckAllow2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop2));

        il.add(lCheckAllow2);
        il.add(new FrameNode(Opcodes.F_FULL, 9,
            new Object[]{OWNER, PERM, ACTOR, Opcodes.TOP, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator", PROV, DEC},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DEC, "ALLOW", "L" + DEC + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lLoop2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop2));

        il.add(lAfterLoop2);
        il.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{OWNER, PERM, ACTOR, Opcodes.TOP, Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        LabelNode lFbFalse = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFbFalse));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFbFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{OWNER, PERM, ACTOR}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lDefault);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{OWNER, PERM, ACTOR}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "defaultPolicy", "L" + POLICY + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POLICY, "isAllowed", "(L" + PERM + ";)Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
    }

    // =========================================================================
    // 20. ImmersiveEngineering-Suite :: GlobalWireNetwork
    // =========================================================================
    private static void patchIeGlobalWireNetwork(ClassNode cn) {
        final String OWNER = cn.name;
        final String LEVEL = "net/minecraft/world/level/Level";
        final String SL = "net/minecraft/server/level/ServerLevel";
        final String WREF = "java/lang/ref/WeakReference";
        final String SRF = "blusunrize/immersiveengineering/api/utils/SetRestrictedField";
        final String UNLOAD = "net/neoforged/neoforge/event/level/LevelEvent$Unload";

        addWeakCacheFieldAndClinit(cn, "oalgo$opt6ServerNets");

        // Rewrite getNetwork(Level)GlobalWireNetwork
        MethodNode gn = findMethod(cn, "getNetwork", "(L" + LEVEL + ";)L" + OWNER + ";");
        resetMethodBody(gn);
        InsnList il = gn.instructions;
        LabelNode lSrvMiss = new LabelNode();
        LabelNode lClient = new LabelNode();
        LabelNode lCliCompute = new LabelNode();
        LabelNode lCliRet = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lClient));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$opt6ServerNets", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, WREF));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSrvMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WREF, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSrvMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lSrvMiss);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LEVEL, SL}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "GET_NET_UNCACHED", "L" + SRF + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRF, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Function"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Function", "apply",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$opt6ServerNets", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, WREF));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WREF, "<init>", "(Ljava/lang/Object;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Client path preserved verbatim
        il.add(lClient);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{LEVEL}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "lastClientWorld", "L" + WREF + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WREF, "get", "()Ljava/lang/Object;", false));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCliCompute));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "lastClientNet", "L" + OWNER + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCliRet));

        il.add(lCliCompute);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{LEVEL}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, WREF));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WREF, "<init>", "(Ljava/lang/Object;)V", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "lastClientWorld", "L" + WREF + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "GET_NET_UNCACHED", "L" + SRF + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRF, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Function"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Function", "apply",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, OWNER));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "lastClientNet", "L" + OWNER + ";"));

        il.add(lCliRet);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{LEVEL}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "lastClientNet", "L" + OWNER + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Rewrite onWorldUnload to evict oalgo$opt6ServerNets too
        MethodNode ul = findMethod(cn, "onWorldUnload", "(L" + UNLOAD + ";)V");
        resetMethodBody(ul);
        InsnList u = ul.instructions;
        LabelNode lCheckLegacy = new LabelNode();
        LabelNode lDone = new LabelNode();

        u.add(new VarInsnNode(Opcodes.ALOAD, 0));
        u.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UNLOAD, "getLevel", "()Lnet/minecraft/world/level/LevelAccessor;", false));
        u.add(new VarInsnNode(Opcodes.ASTORE, 1));
        u.add(new VarInsnNode(Opcodes.ALOAD, 1));
        u.add(new TypeInsnNode(Opcodes.INSTANCEOF, SL));
        u.add(new JumpInsnNode(Opcodes.IFEQ, lCheckLegacy));
        u.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$opt6ServerNets", "Ljava/util/Map;"));
        u.add(new VarInsnNode(Opcodes.ALOAD, 1));
        u.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        u.add(new InsnNode(Opcodes.POP));

        u.add(lCheckLegacy);
        u.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{UNLOAD, "net/minecraft/world/level/LevelAccessor"}, 0, new Object[]{}));
        u.add(new VarInsnNode(Opcodes.ALOAD, 1));
        u.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "lastServerWorld", "L" + WREF + ";"));
        u.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WREF, "get", "()Ljava/lang/Object;", false));
        u.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lDone));
        u.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "lastServerWorld", "L" + WREF + ";"));
        u.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WREF, "clear", "()V", false));
        u.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "lastServerNet", "L" + WREF + ";"));
        u.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WREF, "clear", "()V", false));

        u.add(lDone);
        u.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{UNLOAD}, 0, new Object[]{}));
        u.add(new InsnNode(Opcodes.RETURN));
    }

    // =========================================================================
    // 21. ImmersiveEngineering-Suite :: LocalWireNetwork
    // =========================================================================
    private static void patchIeLocalWireNetwork(ClassNode cn) {
        MethodNode upd = findMethod(cn, "update", "(Lnet/minecraft/world/level/Level;)V");
        // Find `getfield runNextTick` right after bci 54's chop frame
        AbstractInsnNode getRunNext = null;
        for (AbstractInsnNode n = upd.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && "runNextTick".equals(fi.name)) {
                getRunNext = fi;
                break;
            }
        }
        if (getRunNext == null || !(getRunNext.getPrevious() instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0)) {
            throw new IllegalStateException("Expected aload_0; getfield runNextTick in LocalWireNetwork.update");
        }
        LabelNode lRun = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "runNextTick", "Ljava/util/List;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lRun));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lRun);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        upd.instructions.insertBefore(vi, guard);
    }

    // =========================================================================
    // 22. ImmersiveEngineering-Suite :: ImmersivePetroleum CommonEventHandler
    // =========================================================================
    private static void patchIpCommonEventHandler(ClassNode cn) {
        MethodNode hn = findMethod(cn, "handleNapalm", "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent;)V");
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "napalmPositions", "Ljava/util/Map;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "toRemove", "Ljava/util/Map;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hn.instructions.insert(guard);
    }

    // =========================================================================
    // 23. Sable :: SubLevelHoldingChunkMap
    // =========================================================================
    private static void patchSableHoldingChunkMap(ClassNode cn) {
        final String OWNER = cn.name;
        final String LONG_SET = "it/unimi/dsi/fastutil/longs/LongSet";
        final String LONG_MAP = "it/unimi/dsi/fastutil/longs/Long2ObjectMap";
        final String SSC = "dev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer";

        // 23a. processChanges()V:
        //  (1) entry guard if chunksToUnload, chunksToLoad, loadedHoldingChunks are all empty
        //  (2) right after processUnloads() (before new Object2ObjectOpenHashMap), return if loadedHoldingChunks.isEmpty()
        MethodNode pc = findMethod(cn, "processChanges", "()V");
        MethodInsnNode callUnloads = null;
        for (AbstractInsnNode n = pc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && OWNER.equals(mi.owner) && "processUnloads".equals(mi.name) && "()V".equals(mi.desc)) {
                callUnloads = mi;
                break;
            }
        }
        if (callUnloads == null) {
            throw new IllegalStateException("processUnloads call not found in SubLevelHoldingChunkMap.processChanges");
        }
        LabelNode lHasChunks = new LabelNode();
        InsnList afterUnloads = new InsnList();
        afterUnloads.add(new VarInsnNode(Opcodes.ALOAD, 0));
        afterUnloads.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "loadedHoldingChunks", "L" + LONG_MAP + ";"));
        afterUnloads.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LONG_MAP, "isEmpty", "()Z", true));
        afterUnloads.add(new JumpInsnNode(Opcodes.IFEQ, lHasChunks));
        afterUnloads.add(new InsnNode(Opcodes.RETURN));
        afterUnloads.add(lHasChunks);
        afterUnloads.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        pc.instructions.insert(callUnloads, afterUnloads);

        LabelNode lNeedRun = new LabelNode();
        InsnList entryGuard = new InsnList();
        entryGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        entryGuard.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "chunksToUnload", "L" + LONG_SET + ";"));
        entryGuard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LONG_SET, "isEmpty", "()Z", true));
        entryGuard.add(new JumpInsnNode(Opcodes.IFEQ, lNeedRun));
        entryGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        entryGuard.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "chunksToLoad", "L" + LONG_SET + ";"));
        entryGuard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LONG_SET, "isEmpty", "()Z", true));
        entryGuard.add(new JumpInsnNode(Opcodes.IFEQ, lNeedRun));
        entryGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        entryGuard.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "loadedHoldingChunks", "L" + LONG_MAP + ";"));
        entryGuard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LONG_MAP, "isEmpty", "()Z", true));
        entryGuard.add(new JumpInsnNode(Opcodes.IFEQ, lNeedRun));
        entryGuard.add(new InsnNode(Opcodes.RETURN));
        entryGuard.add(lNeedRun);
        entryGuard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        pc.instructions.insert(entryGuard);

        // 23b. processUnloads()V: skip collectForceLoadedSubLevels() & iterators/clears on empty sets
        MethodNode pu = findMethod(cn, "processUnloads", "()V");
        resetMethodBody(pu);
        InsnList il = pu.instructions;
        LabelNode lUnloadLoop = new LabelNode();
        LabelNode lUnloadDone = new LabelNode();
        LabelNode lCheckLoads = new LabelNode();
        LabelNode lLoadLoop = new LabelNode();
        LabelNode lLoadDone = new LabelNode();
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "chunksToUnload", "L" + LONG_SET + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LONG_SET, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCheckLoads));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "container", "L" + SSC + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SSC, "collectForceLoadedSubLevels", "()Ljava/util/Collection;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "chunksToUnload", "L" + LONG_SET + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LONG_SET, "iterator", "()Lit/unimi/dsi/fastutil/longs/LongIterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lUnloadLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{OWNER, "java/util/Collection", "it/unimi/dsi/fastutil/longs/LongIterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/LongIterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUnloadDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/LongIterator", "nextLong", "()J", true));
        il.add(new VarInsnNode(Opcodes.LSTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "unpack",
            "(J)Lnet/minecraft/world/level/ChunkPos;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OWNER, "processUnload",
            "(Lnet/minecraft/world/level/ChunkPos;Ljava/util/Collection;)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lUnloadLoop));

        il.add(lUnloadDone);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "chunksToUnload", "L" + LONG_SET + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LONG_SET, "clear", "()V", true));

        il.add(lCheckLoads);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "chunksToLoad", "L" + LONG_SET + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LONG_SET, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "chunksToLoad", "L" + LONG_SET + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LONG_SET, "iterator", "()Lit/unimi/dsi/fastutil/longs/LongIterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lLoadLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{OWNER, Opcodes.TOP, "it/unimi/dsi/fastutil/longs/LongIterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/LongIterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoadDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/LongIterator", "nextLong", "()J", true));
        il.add(new VarInsnNode(Opcodes.LSTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "unpack",
            "(J)Lnet/minecraft/world/level/ChunkPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OWNER, "processLoad",
            "(Lnet/minecraft/world/level/ChunkPos;)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoadLoop));

        il.add(lLoadDone);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "chunksToLoad", "L" + LONG_SET + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LONG_SET, "clear", "()V", true));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // =========================================================================
    // 24. Sable :: SubLevelContainer (zero-alloc indexed observer loop)
    // =========================================================================
    private static void patchSableSubLevelContainer(ClassNode cn) {
        final String OWNER = cn.name;
        final String OBS = "dev/ryanhcode/sable/api/sublevel/SubLevelObserver";

        if (!hasMethod(cn, "oalgo$opt6TickObservers", "()V")) {
            MethodNode hm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$opt6TickObservers", "()V", null, null);
            InsnList h = hm.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lRet = new LabelNode();

            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "observers", "Ljava/util/List;"));
            h.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            h.add(new VarInsnNode(Opcodes.ISTORE, 2));
            h.add(new InsnNode(Opcodes.ICONST_0));
            h.add(new VarInsnNode(Opcodes.ISTORE, 3));

            h.add(lLoop);
            h.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[]{OWNER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            h.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.add(new VarInsnNode(Opcodes.ILOAD, 2));
            h.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            h.add(new TypeInsnNode(Opcodes.CHECKCAST, OBS));
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OBS, "tick", "(L" + OWNER + ";)V", true));
            h.add(new IincInsnNode(3, 1));
            h.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            h.add(lRet);
            h.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[]{}));
            h.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(hm);
        }

        // Replace `aload_0; getfield observers; aload_0; invokedynamic accept; invokeinterface List.forEach` with `aload_0; invokespecial oalgo$opt6TickObservers`
        MethodNode tick = findMethod(cn, "tick", "()V");
        AbstractInsnNode getObs = null;
        AbstractInsnNode forEach = null;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && "observers".equals(fi.name)) {
                AbstractInsnNode n1 = nextReal(fi.getNext());
                AbstractInsnNode n2 = n1 != null ? nextReal(n1.getNext()) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2.getNext()) : null;
                if (n1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                        && n2 instanceof InvokeDynamicInsnNode
                        && n3 instanceof MethodInsnNode mi && "forEach".equals(mi.name)) {
                    getObs = fi;
                    forEach = mi;
                    break;
                }
            }
        }
        if (getObs == null || forEach == null) {
            throw new IllegalStateException("Expected observers.forEach(lambda) in SubLevelContainer.tick");
        }
        // Keep the preceding aload_0; replace getObs..forEach with invokespecial oalgo$opt6TickObservers
        AbstractInsnNode cur = getObs;
        while (cur != forEach) {
            AbstractInsnNode nxt = cur.getNext();
            tick.instructions.remove(cur);
            cur = nxt;
        }
        tick.instructions.set(forEach, new MethodInsnNode(Opcodes.INVOKESPECIAL, OWNER, "oalgo$opt6TickObservers", "()V", false));
    }

    // =========================================================================
    // 25. Sophisticated-Suite :: EntityBackpackAdditionHandler
    // =========================================================================
    private static void patchSophisticatedEntityBackpack(ClassNode cn) {
        final String OWNER = cn.name;
        final String LIVING = "net/minecraft/world/entity/LivingEntity";
        final String COMPOUND = "net/minecraft/nbt/CompoundTag";
        final String TAG = "net/minecraft/nbt/Tag";

        // private static boolean oalgo$opt6GetBool(LivingEntity, String)
        if (!hasMethod(cn, "oalgo$opt6GetBool", "(L" + LIVING + ";Ljava/lang/String;)Z")) {
            MethodNode hm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$opt6GetBool", "(L" + LIVING + ";Ljava/lang/String;)Z", null, null);
            InsnList h = hm.instructions;
            LabelNode lFalse = new LabelNode();

            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getPersistentData", "()L" + COMPOUND + ";", false));
            h.add(new LdcInsnNode("sophisticatedbackpacks"));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "get", "(Ljava/lang/String;)L" + TAG + ";", false));
            h.add(new VarInsnNode(Opcodes.ASTORE, 2));
            h.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.add(new TypeInsnNode(Opcodes.INSTANCEOF, COMPOUND));
            h.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            h.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.add(new TypeInsnNode(Opcodes.CHECKCAST, COMPOUND));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new InsnNode(Opcodes.ICONST_0));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "getBooleanOr", "(Ljava/lang/String;Z)Z", false));
            h.add(new InsnNode(Opcodes.IRETURN));

            h.add(lFalse);
            h.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LIVING, "java/lang/String"}, 0, new Object[]{}));
            h.add(new InsnNode(Opcodes.ICONST_0));
            h.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(hm);
        }

        String[][] boolGetters = {
            {"hasSpawnedBackpack", "spawnedWithBackpack"},
            {"hasSpawnedJukeboxUpgrade", "spawnedWithJukeboxUpgrade"},
            {"hasPendingBackpackAddition", "pendingBackpackAddition"},
            {"isConverting", "converting"},
        };
        for (String[] pair : boolGetters) {
            MethodNode m = findMethod(cn, pair[0], "(L" + LIVING + ";)Z");
            resetMethodBody(m);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new LdcInsnNode(pair[1]));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$opt6GetBool",
                "(L" + LIVING + ";Ljava/lang/String;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
        }

        // setPendingBackpackAddition(LivingEntity, boolean): avoid allocating CompoundTag on false
        MethodNode sp = findMethod(cn, "setPendingBackpackAddition", "(L" + LIVING + ";Z)V");
        resetMethodBody(sp);
        InsnList il = sp.instructions;
        LabelNode lFalseBranch = new LabelNode();
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalseBranch));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "getOrCreateBackpackEntityData",
            "(L" + LIVING + ";)L" + COMPOUND + ";", false));
        il.add(new LdcInsnNode("pendingBackpackAddition"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "putBoolean", "(Ljava/lang/String;Z)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lFalseBranch);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LIVING, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getPersistentData", "()L" + COMPOUND + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("sophisticatedbackpacks"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "get", "(Ljava/lang/String;)L" + TAG + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, COMPOUND));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, COMPOUND));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new LdcInsnNode("pendingBackpackAddition"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "remove", "(Ljava/lang/String;)L" + TAG + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("sophisticatedbackpacks"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "remove", "(Ljava/lang/String;)L" + TAG + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LIVING, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
    }
}
"""


def resolve_targets(path: Path) -> list[tuple[str, Path]]:
    if path.is_file():
        spec = TARGET_SPECS.get(path.name)
        if spec is None:
            raise SystemExit(f"Unsupported target JAR: {path.name} (expected one of {sorted(TARGET_SPECS)})")
        return [(spec[0], path)]
    if path.is_dir():
        found: list[tuple[str, Path]] = []
        for jar_name, (kind, _) in TARGET_SPECS.items():
            cand = path / jar_name
            if cand.is_file():
                found.append((kind, cand))
        if not found:
            raise SystemExit(f"No OPT-6 target JARs found in {path}")
        return found
    raise SystemExit(f"Path not found: {path}")


def quick_check_jar(kind: str, jar_path: Path) -> bool:
    expected = TARGET_SPECS[jar_path.name][1]
    if not jar_path.is_file():
        return False
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for cls in expected:
            if cls not in names:
                return False
            if MARKER_BYTES not in zf.read(cls):
                return False
    return True


def run_java_patcher(mode: str, targets: list[tuple[str, Path]], asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_w2_opt6_") as td:
        tdir = Path(td)
        src = tdir / "Opt6Patcher.java"
        src.write_text(OPT6_PATCHER_JAVA, encoding="utf-8")
        subprocess.run([javac, "--release", "25", "-cp", asm_cp, str(src)], check=True)
        cp = f"{tdir}{os.pathsep}{asm_cp}"
        all_ok = True
        for kind, jar_path in targets:
            res = subprocess.run([java, "-cp", cp, "Opt6Patcher", mode, kind, str(jar_path)])
            if mode == "check":
                if res.returncode != 0:
                    all_ok = False
            else:
                if res.returncode != 0:
                    return res.returncode
                verify_zip_integrity(jar_path)
                with zipfile.ZipFile(jar_path, "r") as zf:
                    for info in zf.infolist():
                        if is_signature_entry(info.filename):
                            raise RuntimeError(f"Signature left in {jar_path.name}: {info.filename}")
                        low = info.filename.lower()
                        if (low.startswith("meta-inf/jarjar/") or low.startswith("meta-inf/jars/")) and low.endswith(".jar"):
                            if info.compress_type != zipfile.ZIP_STORED:
                                raise RuntimeError(f"JiJ not ZIP_STORED in {jar_path.name}: {info.filename}")
        return 0 if all_ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Wave-2 OPT-6 deep tick & allocation optimizer for Tech/Automation suites (MC 26.4 / Java 25)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="PATH", help="Check if patch is already applied (exit 0 if present)")
    mode.add_argument("--apply", metavar="PATH", help="Apply patch in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 JARs")
    args = parser.parse_args()

    if args.check:
        targets = resolve_targets(Path(args.check))
        all_ok = True
        for kind, jar_path in targets:
            ok = quick_check_jar(kind, jar_path)
            print(f"CHECK {jar_path.name} [{kind}]: {'APPLIED' if ok else 'MISSING'}")
            if not ok:
                all_ok = False
        return 0 if all_ok else 1

    targets = resolve_targets(Path(args.apply))
    return run_java_patcher("apply", targets, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
