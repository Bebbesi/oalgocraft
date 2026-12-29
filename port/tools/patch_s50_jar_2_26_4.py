#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bugfix & Java 25 optimizer for
OalgoCraft MC 26.4 Slice 2 (Sable + nested Veil JiJ, Compact Machines, Lootr).

Safety invariants:
  - Strictly uses ClassReader.accept(cn, 0) + ClassWriter(cr, ClassWriter.COMPUTE_MAXS)
    ONLY (never COMPUTE_FRAMES, never EXPAND_FRAMES).
  - Explicit F_FULL FrameNodes on all injected branches and generated helpers.
  - Every transformed class verified with CheckClassAdapter + BasicVerifier +
    binary duplicate (name, desc) check and max_major <= 69.
  - Preserves ZIP_STORED for all nested META-INF/jarjar/*.jar entries and strips
    stale JAR signature files (.SF/.RSA/.DSA/.EC).
  - Preserves Veil's NativeRenderTypeDraws lock-free oalgo$hasPrepared fastpath.
  - Supports strict read-only --check (exit 0 iff fully patched, 1 if pending)
    and idempotent atomic --apply.

Target JARs (3):
  1. sable-neoforge-26.4-2.0.7.jar (+ nested META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar):
     - ProgramMixin.sable$captureSource: replace unbounded ShadercIncludeResult.contentString()
       (strlenNT1 OOB segfault on non-NUL-terminated MC 26.4 CachedIncludeSource buffers) with
       bounded MemoryUtil.memUTF8(contentPtr, (int) contentLen) read.
     - SableNeoForgeClient.<init>: demote expected Flywheel compat banner WARN -> INFO.
     - ClientSubLevel.onRemove: null-guard renderData.close() to prevent early-removal NPE.
     - ClientSubLevelContainer.freeLightingScene: bounds-check > 0 & synchronize on lightingSceneIds.
     - SubLevelContainer: add public static oalgo$isEmpty(Level) and fast-path
       queryIntersecting(BoundingBox3dc) to return List.of() when allSubLevels.isEmpty().
     - ActiveSableCompanion: zero-alloc fast paths for all 5 distanceSquaredWithSubLevels
       and all 5 rectilinearDistanceWithSubLevels overloads + empty-sublevel fast path
       in runIncludingSubLevels(Level, Position, boolean, SubLevelAccess, BiFunction).
     - SubLevelEntityCollision.collide: fast-path when non-ServerPlayer has no tracking
       sublevel and dimension has 0 sublevels (eliminates AABB/LevelAccelerator/HashSet/Vec3
       allocations on every Entity.move()).
     - SubLevelInclusiveLevelEntityGetter: fast-path both get(AABB, ...) overloads when
       dimension has 0 sublevels (eliminates Vec3/2x BoundingBox3d/Matrix4d per entity query).
     - SubLevelEntityShadowRenderer.extract: return List.of() immediately when 0 sublevels.
     - SubLevelWeatherHeight.getSubLevelHeight: return Integer.MIN_VALUE immediately when 0 sublevels.
     - ChunkMapMixin: zero-stream sable$hasWork + zero-alloc getPlot(x, z) in sable$isChunkTracked.
     - BlockGetterMixin.clip: fast-path directly to originalClip when 0 sublevels & not ignoring main level.
     - EntityMixin.checkInsideBlocks, EntityRendererMixin.getPackedLightCoords,
       ParticleMixin.{sable$moveWithSubLevels, sable$checkSubLevelLightColor},
       effects/EntityMixin.sable$preGetOnPos, BiomeMixin.sable$preventFreezing
       (plus zero-Stream betweenClosed replacement), GameEventDispatcherMixin.sable$visitShipListeners,
       entity_sublevel_collision/EntityMixin.getInBlockState: empty-sublevel fast paths.
     - Nested Veil JiJ:
       * GpuShaderSource.<init>(ResourceManager): default programFolder to "shaders" instead of
         null so 1-arg callers (SableSkyLightShadows, WaterOcclusionRenderer, NativeFeatureScene)
         resolve shaders/ paths cleanly without requiring external mixins (A3-3).
       * NativePipelineBridge.compile: call registerWithIris(actual) when extensions/bindings
         produce a distinct RenderPipeline (fixes veil:dynamic/8233ad10 End Sea Iris mapping),
         and replace flush() Stream with direct loop + isEmpty() short-circuit.
       * VeilRenderProfilerImpl.endFrame: only allocate new Frame() when current was queued.

  2. compactmachines-neoforge-7.0.89.jar (+ nested levels-0.2.33.jar & rendering-0.2.33.jar):
     - Upgrade mixin compatibilityLevel JAVA_21 -> JAVA_25 in compactmachines.mixins.json,
       gander_levels.mixins.json, and gander_render.mixins.json.
     - ItemBlockWall.appendHoverText & PersonalShrinkingDevice.appendHoverText: guard
       Minecraft.getInstance().hasShiftDown() behind FMLEnvironment.getDist().isClient().
     - PersonalShrinkingDevice.use: null-guard findRoomByChunk().orElse(null) on sneak-use
       outside registered room chunks (prevents NoSuchElementException crash).
     - CompactMachinesServer.serverStopping: clear CURRENT_SERVER = null after saveAll().
     - RoomEventHandler.checkSpawn: check CompactDimension.isLevelCompact before allocating Vec3.
     - GraphChunkManager: O(1) chunk-to-roomCode cache replacing 5-stage Stream in findRoomByChunk.
     - TreeCutterUpgradeComponent.onTick: replace betweenClosedStream pre-filter mapping with
       zero-Stream loop checking maxAllowed, isLoaded, and LOGS/LEAVES before allocating BlockPos/Pair.

  3. lootr-neoforge-26.4-1.26.43.126.jar:
     - ILootrAPI.handleInstanceClientTick: defer ClientHooks.getPlayerContext() until refresh
       particles are active & check context.hasPlayer() before context.player() (fixes NPE & allocs).
     - ILootrAPI.handleInstanceTick: guard secondary modulo against tickDelay + randomOffset == 0.
     - ClientHooks.testFrustumContainsPoint: null-guard frustum before FrustumExtension cast.
     - MixinHopperBlockEntity.lootr$preventHopperBlockInteraction: guard state.hasBlockEntity()
       before level.getBlockEntity(pos).
     - BlockEntityTicker & HandleChunk: return List.of() in oalgo$snapshotTickers when empty,
       skip LoadedChunks.getLoadedChunks & empty map iterators in onServerLevelTick, and clear
       TICKERS on ServerAboutToStartEvent / ServerStoppedEvent.

Usage:
  python port/tools/patch_s50_jar_2_26_4.py --check <jar_or_mods_dir>... [--asm-dir <path>]
  python port/tools/patch_s50_jar_2_26_4.py --apply <jar_or_mods_dir>... [--asm-dir <path>]
Exit code: 0 patched/up to date, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    verify_zip_integrity,
)

SLICE2_JARS = (
    "sable-neoforge-26.4-2.0.7.jar",
    "compactmachines-neoforge-7.0.89.jar",
    "lootr-neoforge-26.4-1.26.43.126.jar",
)

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchS50Jar2 {

    private static final String SABLE_JAR = "sable-neoforge-26.4-2.0.7.jar";
    private static final String CM_JAR = "compactmachines-neoforge-7.0.89.jar";
    private static final String LOOTR_JAR = "lootr-neoforge-26.4-1.26.43.126.jar";

    private static final String VEIL_JIJ = "META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar";
    private static final String GANDER_LEVELS_JIJ = "META-INF/jarjar/levels-0.2.33.jar";
    private static final String GANDER_RENDER_JIJ = "META-INF/jarjar/rendering-0.2.33.jar";

    private static final String SLC = "dev/ryanhcode/sable/api/sublevel/SubLevelContainer";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String AABB = "net/minecraft/world/phys/AABB";
    private static final String POSITION = "net/minecraft/core/Position";
    private static final String VECTOR3DC = "org/joml/Vector3dc";
    private static final String BOUNDING_BOX_3D = "dev/ryanhcode/sable/companion/math/BoundingBox3d";
    private static final String SUBLEVEL = "dev/ryanhcode/sable/sublevel/SubLevel";
    private static final String RENDER_PIPELINE = "com/mojang/blaze3d/pipeline/RenderPipeline";

    static final class Counter {
        int changedClasses = 0;
        int changedResources = 0;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchS50Jar2 <check|apply> <jar1> [jar2 ...]");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }

        boolean anyPending = false;
        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            if (!Files.isRegularFile(jarPath)) {
                System.err.println("MISSING_JAR: " + jarPath);
                System.exit(2);
            }
            String name = jarPath.getFileName().toString();
            Counter counter = new Counter();
            boolean changed = processJar(jarPath, name, apply, counter);
            if (changed) anyPending = true;
            System.out.printf("JAR=%s mode=%s changed=%s classes=%d resources=%d%n",
                    name, mode, changed, counter.changedClasses, counter.changedResources);
        }
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    private static boolean processJar(Path jarPath, String jarName, boolean apply, Counter counter) throws Exception {
        byte[] orig = Files.readAllBytes(jarPath);
        byte[] out = transformOuterJar(jarName, orig, apply, counter);
        if (out == null) {
            return false;
        }
        if (apply) {
            Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s50tmp");
            Files.write(tmp, out);
            validateZipBytes(tmp);
            IOException last = null;
            for (int attempt = 0; attempt < 8; attempt++) {
                try {
                    Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                    last = null;
                    break;
                } catch (IOException ex) {
                    last = ex;
                    Thread.sleep(400);
                }
            }
            if (last != null) {
                Files.deleteIfExists(tmp);
                throw last;
            }
        }
        return true;
    }

    private static void validateZipBytes(Path path) throws Exception {
        try (ZipFile zf = new ZipFile(path.toFile())) {
            Set<String> seen = new HashSet<>();
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                if (!seen.add(ze.getName())) {
                    throw new IllegalStateException("Duplicate ZIP entry: " + ze.getName());
                }
                String low = ze.getName().toLowerCase(Locale.ROOT);
                if (low.startsWith("meta-inf/jarjar/") && low.endsWith(".jar") && ze.getMethod() != ZipEntry.STORED) {
                    throw new IllegalStateException("Nested JiJ JAR is not ZIP_STORED: " + ze.getName());
                }
                try (InputStream is = zf.getInputStream(ze)) {
                    is.readAllBytes();
                }
            }
        }
    }

    private static boolean isSignatureEntry(String name) {
        String up = name.toUpperCase(Locale.ROOT);
        return up.startsWith("META-INF/")
                && (up.endsWith(".SF") || up.endsWith(".RSA") || up.endsWith(".DSA") || up.endsWith(".EC"));
    }

    private static byte[] rewriteJarEntries(byte[] jarBytes, Map<String, byte[]> replacements) throws Exception {
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> dataMap = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(jarBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String n = ze.getName();
                if (isSignatureEntry(n)) continue;
                if (dataMap.containsKey(n)) continue;
                entries.add(ze);
                dataMap.put(n, zis.readAllBytes());
            }
        }
        ByteArrayOutputStream baos = new ByteArrayOutputStream(jarBytes.length + 4096);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry old : entries) {
                String n = old.getName();
                byte[] d = replacements.getOrDefault(n, dataMap.get(n));
                ZipEntry outZe = new ZipEntry(n);
                if (old.getTime() != -1L) outZe.setTime(old.getTime());
                String low = n.toLowerCase(Locale.ROOT);
                boolean store = old.isDirectory()
                        || old.getMethod() == ZipEntry.STORED
                        || (low.startsWith("meta-inf/jarjar/") && low.endsWith(".jar"));
                if (store) {
                    outZe.setMethod(ZipEntry.STORED);
                    outZe.setSize(d.length);
                    outZe.setCompressedSize(d.length);
                    CRC32 crc = new CRC32();
                    crc.update(d);
                    outZe.setCrc(crc.getValue());
                } else {
                    outZe.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(outZe);
                if (!old.isDirectory()) {
                    zos.write(d);
                }
                zos.closeEntry();
            }
        }
        return baos.toByteArray();
    }

    private static Map<String, byte[]> readJarMap(byte[] jarBytes) throws Exception {
        Map<String, byte[]> map = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(jarBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                if (!map.containsKey(ze.getName())) {
                    map.put(ze.getName(), zis.readAllBytes());
                }
            }
        }
        return map;
    }

    private static byte[] transformOuterJar(String jarName, byte[] raw, boolean apply, Counter counter) throws Exception {
        Map<String, byte[]> entries = readJarMap(raw);
        Map<String, byte[]> replacements = new HashMap<>();

        if (SABLE_JAR.equals(jarName)) {
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/mixin/sublevel_render/fancy/ProgramMixin.class", PatchS50Jar2::patchSableProgramMixin, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/neoforge/SableNeoForgeClient.class", PatchS50Jar2::patchSableFlywheelWarn, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/sublevel/ClientSubLevel.class", PatchS50Jar2::patchClientSubLevel, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/api/sublevel/ClientSubLevelContainer.class", PatchS50Jar2::patchClientSubLevelContainer, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/api/sublevel/SubLevelContainer.class", PatchS50Jar2::patchSubLevelContainer, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/ActiveSableCompanion.class", PatchS50Jar2::patchActiveSableCompanion, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/sublevel/entity_collision/SubLevelEntityCollision.class", PatchS50Jar2::patchSubLevelEntityCollision, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/util/SubLevelInclusiveLevelEntityGetter.class", PatchS50Jar2::patchInclusiveEntityGetter, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/mixinhelpers/entity/entity_rendering/shadows/SubLevelEntityShadowRenderer.class", PatchS50Jar2::patchShadowRenderer, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/mixinhelpers/stop_rain/SubLevelWeatherHeight.class", PatchS50Jar2::patchWeatherHeight, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/mixin/plot/ChunkMapMixin.class", PatchS50Jar2::patchChunkMapMixin, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/mixin/clip_overwrite/BlockGetterMixin.class", PatchS50Jar2::patchBlockGetterMixin, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/mixin/entity/entities_in_blocks/EntityMixin.class", PatchS50Jar2::patchEntitiesInBlocksMixin, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/mixin/entity/entity_rendering/EntityRendererMixin.class", PatchS50Jar2::patchEntityRendererMixin, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/mixin/particle/ParticleMixin.class", PatchS50Jar2::patchParticleMixin, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/mixin/entity/entities_stick_sublevels/effects/EntityMixin.class", PatchS50Jar2::patchEffectsEntityMixin, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/mixin/prevent_freezing/BiomeMixin.class", PatchS50Jar2::patchBiomeMixin, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/mixin/sculk_vibrations/GameEventDispatcherMixin.class", PatchS50Jar2::patchGameEventDispatcherMixin, counter);
            patchClassEntry(entries, replacements, "dev/ryanhcode/sable/mixin/entity/entity_sublevel_collision/EntityMixin.class", PatchS50Jar2::patchSubLevelCollisionEntityMixin, counter);

            // Nested Veil JiJ (preserve NativeRenderTypeDraws fastpath!)
            byte[] veilRaw = entries.get(VEIL_JIJ);
            if (veilRaw == null) {
                throw new IllegalStateException("Missing nested Veil JiJ: " + VEIL_JIJ);
            }
            Map<String, byte[]> veilEntries = readJarMap(veilRaw);
            // Sanity check: confirm NativeRenderTypeDraws fastpath is intact
            byte[] nrt = veilEntries.get("foundry/veil/impl/client/render/rendertype/NativeRenderTypeDraws.class");
            if (nrt == null || !containsAscii(nrt, "oalgo$hasPrepared")) {
                throw new IllegalStateException("Precondition failed: NativeRenderTypeDraws oalgo$hasPrepared fastpath missing!");
            }
            Map<String, byte[]> veilReps = new HashMap<>();
            patchClassEntry(veilEntries, veilReps, "foundry/veil/api/client/render/gpu/GpuShaderSource.class", PatchS50Jar2::patchVeilGpuShaderSource, counter);
            patchClassEntry(veilEntries, veilReps, "foundry/veil/api/client/render/shader/NativePipelineBridge.class", PatchS50Jar2::patchNativePipelineBridge, counter);
            patchClassEntry(veilEntries, veilReps, "foundry/veil/impl/client/render/profiler/VeilRenderProfilerImpl.class", PatchS50Jar2::patchVeilProfiler, counter);
            if (!veilReps.isEmpty()) {
                replacements.put(VEIL_JIJ, rewriteJarEntries(veilRaw, veilReps));
            }
        } else if (CM_JAR.equals(jarName)) {
            patchMixinCompatJson(entries, replacements, "compactmachines.mixins.json", counter);
            patchJijMixinCompatJson(entries, replacements, GANDER_LEVELS_JIJ, "gander_levels.mixins.json", counter);
            patchJijMixinCompatJson(entries, replacements, GANDER_RENDER_JIJ, "gander_render.mixins.json", counter);

            patchClassEntry(entries, replacements, "dev/compactmods/machines/room/wall/ItemBlockWall.class", PatchS50Jar2::patchTooltipShiftDistGuard, counter);
            patchClassEntry(entries, replacements, "dev/compactmods/machines/shrinking/PersonalShrinkingDevice.class", PatchS50Jar2::patchPersonalShrinkingDevice, counter);
            patchClassEntry(entries, replacements, "dev/compactmods/machines/server/CompactMachinesServer.class", PatchS50Jar2::patchCompactMachinesServer, counter);
            patchClassEntry(entries, replacements, "dev/compactmods/machines/room/RoomEventHandler.class", PatchS50Jar2::patchRoomEventHandler, counter);
            patchClassEntry(entries, replacements, "dev/compactmods/machines/room/spatial/GraphChunkManager.class", PatchS50Jar2::patchGraphChunkManager, counter);
            patchClassEntry(entries, replacements, "dev/compactmods/machines/room/upgrade/example/TreeCutterUpgradeComponent.class", PatchS50Jar2::patchTreeCutter, counter);
        } else if (LOOTR_JAR.equals(jarName)) {
            patchClassEntry(entries, replacements, "noobanidus/mods/lootr/common/api/interfaces/lootr/ILootrAPI.class", PatchS50Jar2::patchLootrAPI, counter);
            patchClassEntry(entries, replacements, "noobanidus/mods/lootr/common/client/ClientHooks.class", PatchS50Jar2::patchLootrClientHooks, counter);
            patchClassEntry(entries, replacements, "noobanidus/mods/lootr/common/mixin/hopper/MixinHopperBlockEntity.class", PatchS50Jar2::patchLootrHopperMixin, counter);
            patchClassEntry(entries, replacements, "noobanidus/mods/lootr/common/block/entity/BlockEntityTicker.class", PatchS50Jar2::patchLootrBlockEntityTicker, counter);
            patchClassEntry(entries, replacements, "noobanidus/mods/lootr/neoforge/event/HandleChunk.class", PatchS50Jar2::patchLootrHandleChunk, counter);
        } else {
            return null;
        }

        if (replacements.isEmpty()) {
            return null;
        }
        return apply ? rewriteJarEntries(raw, replacements) : new byte[0];
    }

    private static boolean containsAscii(byte[] data, String needle) {
        byte[] pat = needle.getBytes(StandardCharsets.US_ASCII);
        outer:
        for (int i = 0; i <= data.length - pat.length; i++) {
            for (int j = 0; j < pat.length; j++) {
                if (data[i + j] != pat[j]) continue outer;
            }
            return true;
        }
        return false;
    }

    @FunctionalInterface
    interface ClassPatcher {
        boolean patch(ClassNode cn);
    }

    private static void patchClassEntry(
            Map<String, byte[]> entries,
            Map<String, byte[]> replacements,
            String classEntry,
            ClassPatcher patcher,
            Counter counter
    ) throws Exception {
        byte[] raw = entries.get(classEntry);
        if (raw == null) {
            throw new IllegalStateException("Missing expected class entry: " + classEntry);
        }
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        // HARD INVARIANT: flag 0 only — NEVER EXPAND_FRAMES!
        cr.accept(cn, 0);
        if (!patcher.patch(cn)) {
            return;
        }
        checkNoDuplicateMembers(cn);
        // HARD INVARIANT: COMPUTE_MAXS ONLY — NEVER COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(classEntry, out);
        replacements.put(classEntry, out);
        counter.changedClasses++;
    }

    private static void checkNoDuplicateMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            if (!fields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + fn.name + ":" + fn.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!methods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + mn.name + mn.desc);
            }
        }
    }

    private static void verifyClassBytes(String entry, byte[] bytes) throws Exception {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Classfile major > 69 (" + major + ") in " + entry);
        }
        // CheckClassAdapter structural check
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        ClassReader vcr = new ClassReader(bytes);
        ClassNode vcn = new ClassNode();
        vcr.accept(new CheckClassAdapter(vcn, false), 0);
        // BasicVerifier on every non-abstract method
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    // ==================== Utility helpers ====================

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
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

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals(owner)
                    && mi.name.equals(name)
                    && (desc == null || mi.desc.equals(desc))) {
                return true;
            }
        }
        return false;
    }

    private static Object[] initialLocals(ClassNode cn, MethodNode mn) {
        List<Object> locals = new ArrayList<>();
        if ((mn.access & Opcodes.ACC_STATIC) == 0) {
            locals.add(cn.name);
        }
        for (Type t : Type.getArgumentTypes(mn.desc)) {
            locals.add(toFrameType(t));
        }
        return locals.toArray();
    }

    private static Object toFrameType(Type t) {
        return switch (t.getSort()) {
            case Type.BOOLEAN, Type.CHAR, Type.BYTE, Type.SHORT, Type.INT -> Opcodes.INTEGER;
            case Type.FLOAT -> Opcodes.FLOAT;
            case Type.LONG -> Opcodes.LONG;
            case Type.DOUBLE -> Opcodes.DOUBLE;
            case Type.ARRAY -> t.getDescriptor();
            case Type.OBJECT -> t.getInternalName();
            default -> throw new IllegalArgumentException("Unexpected type: " + t);
        };
    }

    private static boolean firstRealIsFrame(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode) return true;
            if (n.getOpcode() >= 0) return false;
        }
        return false;
    }

    /** Inserts `guard` at method HEAD jumping to `cont` right before original instructions with exact F_FULL frame. */
    private static void insertHeadGuard(ClassNode cn, MethodNode mn, InsnList guard, LabelNode cont) {
        if (!firstRealIsFrame(mn)) {
            Object[] locals = initialLocals(cn, mn);
            guard.add(cont);
            guard.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
        } else {
            guard.add(cont);
        }
        mn.instructions.insertBefore(mn.instructions.getFirst(), guard);
    }

    /** Rename an existing method to `private [static] synthetic implName` and return a fresh wrapper MethodNode. */
    private static MethodNode wrapMethod(ClassNode cn, MethodNode orig, String implName) {
        if (findMethod(cn, implName, orig.desc) != null) {
            return null;
        }
        int origAccess = orig.access;
        List<AnnotationNode> vis = orig.visibleAnnotations;
        List<AnnotationNode> invis = orig.invisibleAnnotations;
        List<TypeAnnotationNode> tvis = orig.visibleTypeAnnotations;
        List<TypeAnnotationNode> tinvis = orig.invisibleTypeAnnotations;
        List<AnnotationNode>[] pvis = orig.visibleParameterAnnotations;
        List<AnnotationNode>[] pinvis = orig.invisibleParameterAnnotations;
        String sig = orig.signature;
        String[] excs = orig.exceptions == null ? null : orig.exceptions.toArray(new String[0]);

        MethodNode wrapper = new MethodNode(origAccess, orig.name, orig.desc, sig, excs);
        wrapper.visibleAnnotations = vis;
        wrapper.invisibleAnnotations = invis;
        wrapper.visibleTypeAnnotations = tvis;
        wrapper.invisibleTypeAnnotations = tinvis;
        wrapper.visibleParameterAnnotations = pvis;
        wrapper.invisibleParameterAnnotations = pinvis;
        wrapper.visibleAnnotableParameterCount = orig.visibleAnnotableParameterCount;
        wrapper.invisibleAnnotableParameterCount = orig.invisibleAnnotableParameterCount;

        orig.name = implName;
        orig.access = (origAccess & Opcodes.ACC_STATIC) | Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        orig.visibleAnnotations = null;
        orig.invisibleAnnotations = null;
        orig.visibleTypeAnnotations = null;
        orig.invisibleTypeAnnotations = null;
        orig.visibleParameterAnnotations = null;
        orig.invisibleParameterAnnotations = null;

        cn.methods.add(wrapper);
        return wrapper;
    }

    private static void emitDelegateCall(ClassNode cn, MethodNode wrapper, String implName) {
        boolean isStatic = (wrapper.access & Opcodes.ACC_STATIC) != 0;
        int slot = 0;
        if (!isStatic) {
            wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            slot = 1;
        }
        for (Type arg : Type.getArgumentTypes(wrapper.desc)) {
            wrapper.instructions.add(new VarInsnNode(arg.getOpcode(Opcodes.ILOAD), slot));
            slot += arg.getSize();
        }
        boolean isIface = (cn.access & Opcodes.ACC_INTERFACE) != 0;
        int op = isStatic ? Opcodes.INVOKESTATIC : Opcodes.INVOKESPECIAL;
        wrapper.instructions.add(new MethodInsnNode(op, cn.name, implName, wrapper.desc, isIface));
        Type ret = Type.getReturnType(wrapper.desc);
        wrapper.instructions.add(new InsnNode(ret.getOpcode(Opcodes.IRETURN)));
    }

    // ==================== 1. SABLE PATCHES ====================

    // 1.0 ProgramMixin.sable$captureSource: fix P0 native 0xC0000005 segfault by replacing
    //     ShadercIncludeResult.create(ptr).contentString() (unbounded strlenNT1 on non-NUL-terminated
    //     CachedIncludeSource buffer) with length-bounded MemoryUtil.memUTF8(contentPtr, (int) contentLen).
    private static boolean patchSableProgramMixin(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "sable$captureSource", "(JLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (hasMethodCall(mn, "org/lwjgl/system/MemoryUtil", "memUTF8", "(JI)Ljava/lang/String;")) {
            return false;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode setEmpty = new LabelNode();
        Object[] baseLocals = new Object[]{
                cn.name,
                Opcodes.LONG,
                "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"
        };

        // if (includeResultPtr == 0L) goto setEmpty;
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.LCONST_0));
        mn.instructions.add(new InsnNode(Opcodes.LCMP));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, setEmpty));

        // long contentPtr = MemoryUtil.memGetAddress(includeResultPtr + (long) ShadercIncludeResult.CONTENT);
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "org/lwjgl/util/shaderc/ShadercIncludeResult", "CONTENT", "I"));
        mn.instructions.add(new InsnNode(Opcodes.I2L));
        mn.instructions.add(new InsnNode(Opcodes.LADD));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/lwjgl/system/MemoryUtil", "memGetAddress", "(J)J", false));
        mn.instructions.add(new VarInsnNode(Opcodes.LSTORE, 4));

        // if (contentPtr == 0L) goto setEmpty;
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 4));
        mn.instructions.add(new InsnNode(Opcodes.LCONST_0));
        mn.instructions.add(new InsnNode(Opcodes.LCMP));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, setEmpty));

        // long contentLen = ShadercIncludeResult.ncontent_length(includeResultPtr);
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/lwjgl/util/shaderc/ShadercIncludeResult", "ncontent_length", "(J)J", false));
        mn.instructions.add(new VarInsnNode(Opcodes.LSTORE, 6));

        // if (contentLen <= 0L) goto setEmpty;
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 6));
        mn.instructions.add(new InsnNode(Opcodes.LCONST_0));
        mn.instructions.add(new InsnNode(Opcodes.LCMP));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFLE, setEmpty));

        // if (contentLen > Integer.MAX_VALUE) goto setEmpty;
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 6));
        mn.instructions.add(new LdcInsnNode((long) Integer.MAX_VALUE));
        mn.instructions.add(new InsnNode(Opcodes.LCMP));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFGT, setEmpty));

        // this.sable$source = MemoryUtil.memUTF8(contentPtr, (int) contentLen);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 6));
        mn.instructions.add(new InsnNode(Opcodes.L2I));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/lwjgl/system/MemoryUtil", "memUTF8", "(JI)Ljava/lang/String;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "sable$source", "Ljava/lang/String;"));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        mn.instructions.add(setEmpty);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new LdcInsnNode(""));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "sable$source", "Ljava/lang/String;"));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // 1.1 SableNeoForgeClient: demote Flywheel banner WARN -> INFO (T2-5 / A1-T7)
    private static boolean patchSableFlywheelWarn(ClassNode cn) {
        MethodNode init = requireMethod(cn, "<init>", "(Lnet/neoforged/fml/ModContainer;Lnet/neoforged/bus/api/IEventBus;)V");
        boolean changed = false;
        for (AbstractInsnNode insn : init.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("org/slf4j/Logger")
                    && mi.name.equals("warn")
                    && mi.desc.equals("(Ljava/lang/String;Ljava/lang/Object;)V")) {
                // Verify preceding LDC mentions Flywheel
                AbstractInsnNode p = insn.getPrevious();
                boolean isFlywheel = false;
                for (int k = 0; k < 5 && p != null; k++, p = p.getPrevious()) {
                    if (p instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.contains("Sable is loaded with Flywheel")) {
                        isFlywheel = true;
                        break;
                    }
                }
                if (isFlywheel) {
                    mi.name = "info";
                    changed = true;
                }
            }
        }
        return changed;
    }

    // 1.2 ClientSubLevel.onRemove: null-guard renderData.close() via zero-frame helper
    private static boolean patchClientSubLevel(ClassNode cn) {
        String helperName = "oalgo$safeCloseRenderData";
        String helperDesc = "(Ldev/ryanhcode/sable/sublevel/render/SubLevelRenderData;)V";
        if (findMethod(cn, helperName, helperDesc) != null) return false;

        MethodNode onRemove = requireMethod(cn, "onRemove", "()V");
        boolean replaced = false;
        for (AbstractInsnNode insn : onRemove.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("dev/ryanhcode/sable/sublevel/render/SubLevelRenderData")
                    && mi.name.equals("close")
                    && mi.desc.equals("()V")) {
                onRemove.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
                replaced = true;
                break;
            }
        }
        if (!replaced) {
            throw new IllegalStateException("Could not find renderData.close() in ClientSubLevel.onRemove");
        }

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helperName, helperDesc, null, null);
        LabelNode done = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, done));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "dev/ryanhcode/sable/sublevel/render/SubLevelRenderData", "close", "()V", true));
        h.instructions.add(done);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"dev/ryanhcode/sable/sublevel/render/SubLevelRenderData"}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return true;
    }

    // 1.3 ClientSubLevelContainer.freeLightingScene: bounds guard + synchronized(lightingSceneIds)
    private static boolean patchClientSubLevelContainer(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "freeLightingScene", "(I)V");
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn.getOpcode() == Opcodes.MONITORENTER) return false;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode ok = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, null));

        // if (lightingSceneId <= 0) return;
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFGT, ok));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        mn.instructions.add(ok);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lightingSceneIds", "Ljava/util/BitSet;"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new InsnNode(Opcodes.MONITORENTER));

        mn.instructions.add(tryStart);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.ISUB));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/BitSet", "clear", "(I)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        mn.instructions.add(tryEnd);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        mn.instructions.add(catchHandler);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, Opcodes.INTEGER, "java/util/BitSet"}, 1, new Object[]{"java/lang/Throwable"}));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new InsnNode(Opcodes.ATHROW));
        return true;
    }

    // 1.4 SubLevelContainer: add public static oalgo$isEmpty(Level) & fast-path queryIntersecting
    private static boolean patchSubLevelContainer(ClassNode cn) {
        boolean changed = false;
        String helperDesc = "(L" + LEVEL + ";)Z";
        if (findMethod(cn, "oalgo$isEmpty", helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$isEmpty", helperDesc, null, null);
            LabelNode retTrue = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "getContainer", "(L" + LEVEL + ";)L" + SLC + ";", false));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retTrue));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SLC, "allSubLevels", "Ljava/util/List;"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(retTrue);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{LEVEL}, 1, new Object[]{SLC}));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
            changed = true;
        }

        MethodNode qi = requireMethod(cn, "queryIntersecting", "(Ldev/ryanhcode/sable/companion/math/BoundingBox3dc;)Ljava/lang/Iterable;");
        if (!hasMethodCall(qi, "java/util/List", "isEmpty", "()Z")) {
            InsnList guard = new InsnList();
            LabelNode cont = new LabelNode();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, SLC, "allSubLevels", "Ljava/util/List;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            guard.add(new InsnNode(Opcodes.ARETURN));
            insertHeadGuard(cn, qi, guard, cont);
            changed = true;
        }
        return changed;
    }

    // 1.5 ActiveSableCompanion: zero-alloc distanceSquaredWithSubLevels (5x),
    //     rectilinearDistanceWithSubLevels (5x), and runIncludingSubLevels empty fast-path.
    private static boolean patchActiveSableCompanion(ClassNode cn) {
        boolean changed = false;

        // Helper: private static boolean oalgo$needsProjection(Level level, double x, double z)
        String npName = "oalgo$needsProjection";
        String npDesc = "(L" + LEVEL + ";DD)Z";
        if (findMethod(cn, npName, npDesc) == null) {
            MethodNode np = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, npName, npDesc, null, null);
            LabelNode retFalse = new LabelNode();
            np.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            np.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "getContainer", "(L" + LEVEL + ";)L" + SLC + ";", false));
            np.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            np.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            np.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            np.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            np.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLC, "getAllSubLevels", "()Ljava/util/List;", false));
            np.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            np.instructions.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
            np.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            np.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
            np.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
            np.instructions.add(new InsnNode(Opcodes.ICONST_4));
            np.instructions.add(new InsnNode(Opcodes.ISHR));
            np.instructions.add(new VarInsnNode(Opcodes.DLOAD, 3));
            np.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
            np.instructions.add(new InsnNode(Opcodes.ICONST_4));
            np.instructions.add(new InsnNode(Opcodes.ISHR));
            np.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLC, "inBounds", "(II)Z", false));
            np.instructions.add(new InsnNode(Opcodes.IRETURN));
            np.instructions.add(retFalse);
            np.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{LEVEL, Opcodes.DOUBLE, Opcodes.DOUBLE, SLC}, 0, new Object[0]));
            np.instructions.add(new InsnNode(Opcodes.ICONST_0));
            np.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(np);
            changed = true;
        }

        // Helper: private static double oalgo$distSq(double ax, double ay, double az, double bx, double by, double bz)
        if (findMethod(cn, "oalgo$distSq", "(DDDDDD)D") == null) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$distSq", "(DDDDDD)D", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 6));
            m.instructions.add(new InsnNode(Opcodes.DSUB));
            m.instructions.add(new InsnNode(Opcodes.DUP2));
            m.instructions.add(new InsnNode(Opcodes.DMUL));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 8));
            m.instructions.add(new InsnNode(Opcodes.DSUB));
            m.instructions.add(new InsnNode(Opcodes.DUP2));
            m.instructions.add(new InsnNode(Opcodes.DMUL));
            m.instructions.add(new InsnNode(Opcodes.DADD));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 4));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 10));
            m.instructions.add(new InsnNode(Opcodes.DSUB));
            m.instructions.add(new InsnNode(Opcodes.DUP2));
            m.instructions.add(new InsnNode(Opcodes.DMUL));
            m.instructions.add(new InsnNode(Opcodes.DADD));
            m.instructions.add(new InsnNode(Opcodes.DRETURN));
            cn.methods.add(m);
            changed = true;
        }

        // Helper: private static double oalgo$rectDist(double ax, double ay, double az, double bx, double by, double bz)
        if (findMethod(cn, "oalgo$rectDist", "(DDDDDD)D") == null) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$rectDist", "(DDDDDD)D", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 6));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
            m.instructions.add(new InsnNode(Opcodes.DSUB));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 8));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
            m.instructions.add(new InsnNode(Opcodes.DSUB));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 10));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 4));
            m.instructions.add(new InsnNode(Opcodes.DSUB));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
            m.instructions.add(new InsnNode(Opcodes.DRETURN));
            cn.methods.add(m);
            changed = true;
        }

        // Wrap all 5 distanceSquaredWithSubLevels + 5 rectilinearDistanceWithSubLevels overloads
        String[][] specs = new String[][]{
            {"distanceSquaredWithSubLevels", "(L" + LEVEL + ";L" + VECTOR3DC + ";L" + VECTOR3DC + ";)D", "oalgo$distSq", "VV"},
            {"distanceSquaredWithSubLevels", "(L" + LEVEL + ";L" + POSITION + ";L" + POSITION + ";)D", "oalgo$distSq", "PP"},
            {"distanceSquaredWithSubLevels", "(L" + LEVEL + ";L" + VECTOR3DC + ";DDD)D", "oalgo$distSq", "VD"},
            {"distanceSquaredWithSubLevels", "(L" + LEVEL + ";L" + POSITION + ";DDD)D", "oalgo$distSq", "PD"},
            {"distanceSquaredWithSubLevels", "(L" + LEVEL + ";DDDDDD)D", "oalgo$distSq", "DD"},
            {"rectilinearDistanceWithSubLevels", "(L" + LEVEL + ";L" + VECTOR3DC + ";L" + VECTOR3DC + ";)D", "oalgo$rectDist", "VV"},
            {"rectilinearDistanceWithSubLevels", "(L" + LEVEL + ";L" + POSITION + ";L" + POSITION + ";)D", "oalgo$rectDist", "PP"},
            {"rectilinearDistanceWithSubLevels", "(L" + LEVEL + ";L" + VECTOR3DC + ";DDD)D", "oalgo$rectDist", "VD"},
            {"rectilinearDistanceWithSubLevels", "(L" + LEVEL + ";L" + POSITION + ";DDD)D", "oalgo$rectDist", "PD"},
            {"rectilinearDistanceWithSubLevels", "(L" + LEVEL + ";DDDDDD)D", "oalgo$rectDist", "DD"},
        };

        for (int idx = 0; idx < specs.length; idx++) {
            String mname = specs[idx][0];
            String mdesc = specs[idx][1];
            String calc = specs[idx][2];
            String kind = specs[idx][3];
            String impl = "oalgo$" + mname + "Impl" + idx;
            MethodNode orig = requireMethod(cn, mname, mdesc);
            MethodNode w = wrapMethod(cn, orig, impl);
            if (w == null) continue;

            LabelNode slow = new LabelNode();
            Object[] locals = initialLocals(cn, w);

            // Check endpoint A
            w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            emitLoadCoord(w.instructions, kind.charAt(0), 2, "x");
            emitLoadCoord(w.instructions, kind.charAt(0), 2, "z");
            w.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, npName, npDesc, false));
            w.instructions.add(new JumpInsnNode(Opcodes.IFNE, slow));

            // Check endpoint B
            int bBase = kind.charAt(0) == 'D' ? 8 : 3;
            w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            emitLoadCoord(w.instructions, kind.charAt(1), bBase, "x");
            emitLoadCoord(w.instructions, kind.charAt(1), bBase, "z");
            w.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, npName, npDesc, false));
            w.instructions.add(new JumpInsnNode(Opcodes.IFNE, slow));

            // Fast zero-alloc math
            emitLoadCoord(w.instructions, kind.charAt(0), 2, "x");
            emitLoadCoord(w.instructions, kind.charAt(0), 2, "y");
            emitLoadCoord(w.instructions, kind.charAt(0), 2, "z");
            emitLoadCoord(w.instructions, kind.charAt(1), bBase, "x");
            emitLoadCoord(w.instructions, kind.charAt(1), bBase, "y");
            emitLoadCoord(w.instructions, kind.charAt(1), bBase, "z");
            w.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, calc, "(DDDDDD)D", false));
            w.instructions.add(new InsnNode(Opcodes.DRETURN));

            w.instructions.add(slow);
            w.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
            emitDelegateCall(cn, w, impl);
            changed = true;
        }

        // Fast-path runIncludingSubLevels(Level, Position, boolean, SubLevelAccess, BiFunction)
        String risDesc = "(L" + LEVEL + ";L" + POSITION + ";ZLdev/ryanhcode/sable/companion/SubLevelAccess;Ljava/util/function/BiFunction;)Ljava/lang/Object;";
        MethodNode risOrig = requireMethod(cn, "runIncludingSubLevels", risDesc);
        MethodNode risWrap = wrapMethod(cn, risOrig, "oalgo$runIncludingSubLevelsImpl");
        if (risWrap != null) {
            LabelNode slow = new LabelNode();
            LabelNode retNull = new LabelNode();
            Object[] locals = initialLocals(cn, risWrap);

            // if (subLevel == null && SubLevelContainer.oalgo$isEmpty(level))
            risWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            risWrap.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, slow));
            risWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            risWrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            risWrap.instructions.add(new JumpInsnNode(Opcodes.IFEQ, slow));
            // if (!shouldCheckOrigin) return null;
            risWrap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            risWrap.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retNull));
            // return converter.apply(null, BlockPos.containing(origin));
            risWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            risWrap.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            risWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            risWrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_POS, "containing", "(L" + POSITION + ";)L" + BLOCK_POS + ";", false));
            risWrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/BiFunction", "apply", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            risWrap.instructions.add(new InsnNode(Opcodes.ARETURN));

            risWrap.instructions.add(retNull);
            risWrap.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
            risWrap.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            risWrap.instructions.add(new InsnNode(Opcodes.ARETURN));

            risWrap.instructions.add(slow);
            risWrap.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
            emitDelegateCall(cn, risWrap, "oalgo$runIncludingSubLevelsImpl");
            changed = true;
        }
        return changed;
    }

    private static void emitLoadCoord(InsnList out, char kind, int baseSlot, String axis) {
        if (kind == 'V') {
            out.add(new VarInsnNode(Opcodes.ALOAD, baseSlot));
            out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VECTOR3DC, axis, "()D", true));
        } else if (kind == 'P') {
            out.add(new VarInsnNode(Opcodes.ALOAD, baseSlot));
            out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, POSITION, axis, "()D", true));
        } else {
            int offset = axis.equals("x") ? 0 : (axis.equals("y") ? 2 : 4);
            out.add(new VarInsnNode(Opcodes.DLOAD, baseSlot + offset));
        }
    }

    // 1.6 SubLevelEntityCollision.collide: zero-sublevel fast path
    private static boolean patchSubLevelEntityCollision(ClassNode cn) {
        String desc = "(Lnet/minecraft/world/entity/Entity;L" + VEC3 + ";L" + VEC3
                + ";Ldev/ryanhcode/sable/api/math/LevelReusedVectors;)Ldev/ryanhcode/sable/sublevel/entity_collision/SubLevelEntityCollision$CollisionInfo;";
        MethodNode orig = requireMethod(cn, "collide", desc);
        MethodNode w = wrapMethod(cn, orig, "oalgo$collideImpl");
        if (w == null) return false;

        String infoCls = "dev/ryanhcode/sable/sublevel/entity_collision/SubLevelEntityCollision$CollisionInfo";
        Object[] locals = initialLocals(cn, w);
        LabelNode slow = new LabelNode();
        LabelNode doAdd = new LabelNode();
        LabelNode setMotion = new LabelNode();

        // if (entity instanceof ServerPlayer) goto slow
        w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        w.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer"));
        w.instructions.add(new JumpInsnNode(Opcodes.IFNE, slow));
        // if (Sable.HELPER.getTrackingSubLevel(entity) != null) goto slow
        w.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/ryanhcode/sable/Sable", "HELPER", "Ldev/ryanhcode/sable/ActiveSableCompanion;"));
        w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        w.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ryanhcode/sable/ActiveSableCompanion", "getTrackingSubLevel", "(Lnet/minecraft/world/entity/Entity;)L" + SUBLEVEL + ";", false));
        w.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, slow));
        // if (!SubLevelContainer.oalgo$isEmpty(entity.level())) goto slow
        w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        w.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level", "()L" + LEVEL + ";", false));
        w.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        w.instructions.add(new JumpInsnNode(Opcodes.IFEQ, slow));

        // Fast path: info = new CollisionInfo(); info.motion = (vel == Vec3.ZERO) ? col : col.add(vel); return info;
        w.instructions.add(new TypeInsnNode(Opcodes.NEW, infoCls));
        w.instructions.add(new InsnNode(Opcodes.DUP));
        w.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, infoCls, "<init>", "()V", false));
        w.instructions.add(new InsnNode(Opcodes.DUP));
        w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        w.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, VEC3, "ZERO", "L" + VEC3 + ";"));
        w.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, doAdd));
        w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        w.instructions.add(new JumpInsnNode(Opcodes.GOTO, setMotion));

        w.instructions.add(doAdd);
        w.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 2, new Object[]{infoCls, infoCls}));
        w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        w.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "add", "(L" + VEC3 + ";)L" + VEC3 + ";", false));

        w.instructions.add(setMotion);
        w.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 3, new Object[]{infoCls, infoCls, VEC3}));
        w.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, infoCls, "motion", "L" + VEC3 + ";"));
        w.instructions.add(new InsnNode(Opcodes.ARETURN));

        w.instructions.add(slow);
        w.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
        emitDelegateCall(cn, w, "oalgo$collideImpl");
        return true;
    }

    // 1.7 SubLevelInclusiveLevelEntityGetter: fast-path both AABB get() overloads when 0 sublevels
    private static boolean patchInclusiveEntityGetter(ClassNode cn) {
        boolean changed = false;
        // get(AABB, Consumer)
        String d1 = "(L" + AABB + ";Ljava/util/function/Consumer;)V";
        MethodNode m1 = requireMethod(cn, "get", d1);
        MethodNode w1 = wrapMethod(cn, m1, "oalgo$getConsumerImpl");
        if (w1 != null) {
            Object[] locals = initialLocals(cn, w1);
            LabelNode slow = new LabelNode();
            // if (aABB.getSize() <= 100000.0 && SubLevelContainer.oalgo$isEmpty(this.level)) { delegate.get(aABB, consumer); return; }
            w1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            w1.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "getSize", "()D", false));
            w1.instructions.add(new LdcInsnNode(100000.0));
            w1.instructions.add(new InsnNode(Opcodes.DCMPL));
            w1.instructions.add(new JumpInsnNode(Opcodes.IFGT, slow));
            w1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            w1.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
            w1.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            w1.instructions.add(new JumpInsnNode(Opcodes.IFEQ, slow));
            w1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            w1.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "delegate", "Lnet/minecraft/world/level/entity/LevelEntityGetter;"));
            w1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            w1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            w1.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/entity/LevelEntityGetter", "get", d1, true));
            w1.instructions.add(new InsnNode(Opcodes.RETURN));
            w1.instructions.add(slow);
            w1.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
            emitDelegateCall(cn, w1, "oalgo$getConsumerImpl");
            changed = true;
        }

        // get(EntityTypeTest, AABB, AbortableIterationConsumer)
        String d2 = "(Lnet/minecraft/world/level/entity/EntityTypeTest;L" + AABB + ";Lnet/minecraft/util/AbortableIterationConsumer;)V";
        MethodNode m2 = requireMethod(cn, "get", d2);
        MethodNode w2 = wrapMethod(cn, m2, "oalgo$getTypeTestImpl");
        if (w2 != null) {
            Object[] locals = initialLocals(cn, w2);
            LabelNode slow = new LabelNode();
            w2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            w2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "getSize", "()D", false));
            w2.instructions.add(new LdcInsnNode(100000.0));
            w2.instructions.add(new InsnNode(Opcodes.DCMPL));
            w2.instructions.add(new JumpInsnNode(Opcodes.IFGT, slow));
            w2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            w2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
            w2.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            w2.instructions.add(new JumpInsnNode(Opcodes.IFEQ, slow));
            w2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            w2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "delegate", "Lnet/minecraft/world/level/entity/LevelEntityGetter;"));
            w2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            w2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            w2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            w2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/entity/LevelEntityGetter", "get", d2, true));
            w2.instructions.add(new InsnNode(Opcodes.RETURN));
            w2.instructions.add(slow);
            w2.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
            emitDelegateCall(cn, w2, "oalgo$getTypeTestImpl");
            changed = true;
        }
        return changed;
    }

    // 1.8 SubLevelEntityShadowRenderer.extract: return List.of() when 0 sublevels
    private static boolean patchShadowRenderer(ClassNode cn) {
        String desc = "(Lnet/minecraft/world/entity/Entity;L" + VEC3 + ";FFF)Ljava/util/List;";
        MethodNode mn = requireMethod(cn, "extract", desc);
        if (hasMethodCall(mn, SLC, "oalgo$isEmpty", null)) return false;

        InsnList guard = new InsnList();
        LabelNode cont = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level", "()L" + LEVEL + ";", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        guard.add(new InsnNode(Opcodes.ARETURN));
        insertHeadGuard(cn, mn, guard, cont);
        return true;
    }

    // 1.9 SubLevelWeatherHeight.getSubLevelHeight: return Integer.MIN_VALUE when 0 sublevels
    private static boolean patchWeatherHeight(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getSubLevelHeight", "(L" + LEVEL + ";III)I");
        if (hasMethodCall(mn, SLC, "oalgo$isEmpty", null)) return false;

        InsnList guard = new InsnList();
        LabelNode cont = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        guard.add(new LdcInsnNode(Integer.MIN_VALUE));
        guard.add(new InsnNode(Opcodes.IRETURN));
        insertHeadGuard(cn, mn, guard, cont);
        return true;
    }

    // 1.10 ChunkMapMixin: zero-stream sable$hasWork + zero-alloc getPlot(x, z) in sable$isChunkTracked
    private static boolean patchChunkMapMixin(ClassNode cn) {
        boolean changed = false;

        MethodNode hw = requireMethod(cn, "sable$hasWork", "(Lit/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap;)Z");
        if (hasMethodCall(hw, "java/util/stream/Stream", "anyMatch", null)) {
            hw.instructions.clear();
            hw.tryCatchBlocks.clear();
            hw.localVariables = null;

            LabelNode notEmpty = new LabelNode();
            LabelNode loop = new LabelNode();
            LabelNode retTrue = new LabelNode();

            // if (map.isEmpty()) return true;
            hw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hw.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap", "isEmpty", "()Z", false));
            hw.instructions.add(new JumpInsnNode(Opcodes.IFEQ, notEmpty));
            hw.instructions.add(new InsnNode(Opcodes.ICONST_1));
            hw.instructions.add(new InsnNode(Opcodes.IRETURN));

            hw.instructions.add(notEmpty);
            hw.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "it/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap"}, 0, new Object[0]));
            hw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hw.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap", "values", "()Lit/unimi/dsi/fastutil/objects/ObjectCollection;", false));
            hw.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/ObjectCollection", "iterator", "()Lit/unimi/dsi/fastutil/objects/ObjectIterator;", true));
            hw.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

            hw.instructions.add(loop);
            hw.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "it/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap", "java/util/Iterator"}, 0, new Object[0]));
            hw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hw.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            hw.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
            hw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hw.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            hw.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "dev/ryanhcode/sable/sublevel/plot/PlotChunkHolder"));
            hw.instructions.add(new JumpInsnNode(Opcodes.IFNE, loop));
            // Found non-PlotChunkHolder -> hasWork = !anyMatch(...) = false
            hw.instructions.add(new InsnNode(Opcodes.ICONST_0));
            hw.instructions.add(new InsnNode(Opcodes.IRETURN));

            hw.instructions.add(retTrue);
            hw.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "it/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap", "java/util/Iterator"}, 0, new Object[0]));
            hw.instructions.add(new InsnNode(Opcodes.ICONST_1));
            hw.instructions.add(new InsnNode(Opcodes.IRETURN));
            changed = true;
        }

        // Replace `new ChunkPos(x, z); getPlot(ChunkPos)` with `getPlot(x, z)` (zero new frames!)
        MethodNode ct = requireMethod(cn, "sable$isChunkTracked", "(ZLnet/minecraft/server/level/ServerPlayer;II)Z");
        for (AbstractInsnNode insn = ct.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(CHUNK_POS)) {
                AbstractInsnNode n1 = ti.getNext(); // DUP
                AbstractInsnNode n2 = n1 != null ? n1.getNext() : null; // ILOAD 3
                AbstractInsnNode n3 = n2 != null ? n2.getNext() : null; // ILOAD 4
                AbstractInsnNode n4 = n3 != null ? n3.getNext() : null; // INVOKESPECIAL ChunkPos.<init>(II)V
                AbstractInsnNode n5 = n4 != null ? n4.getNext() : null; // INVOKEVIRTUAL getPlot(ChunkPos)
                if (n1 != null && n1.getOpcode() == Opcodes.DUP
                        && n2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD
                        && n3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ILOAD
                        && n4 instanceof MethodInsnNode m4 && m4.owner.equals(CHUNK_POS) && m4.name.equals("<init>") && m4.desc.equals("(II)V")
                        && n5 instanceof MethodInsnNode m5 && m5.owner.equals(SLC) && m5.name.equals("getPlot") && m5.desc.equals("(L" + CHUNK_POS + ";)Ldev/ryanhcode/sable/sublevel/plot/LevelPlot;")) {
                    ct.instructions.remove(ti);
                    ct.instructions.remove(n1);
                    ct.instructions.remove(n4);
                    m5.desc = "(II)Ldev/ryanhcode/sable/sublevel/plot/LevelPlot;";
                    changed = true;
                    break;
                }
            }
        }
        return changed;
    }

    // 1.11 BlockGetterMixin.clip (interface mixin): fast-path to originalClip when 0 sublevels & not ignoreMainLevel
    private static boolean patchBlockGetterMixin(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "clip", "(Lnet/minecraft/world/level/ClipContext;)Lnet/minecraft/world/phys/BlockHitResult;");
        if (hasMethodCall(mn, SLC, "oalgo$isEmpty", null)) return false;

        String ext = "dev/ryanhcode/sable/mixinterface/clip_overwrite/ClipContextExtension";
        InsnList guard = new InsnList();
        LabelNode cont = new LabelNode();
        LabelNode doFast = new LabelNode();

        // if (!(this instanceof Level)) goto cont (original handles non-Level immediately too)
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, LEVEL));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        // if (!SubLevelContainer.oalgo$isEmpty((Level)this)) goto cont
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        // if (clipContext instanceof ClipContextExtension && ext.sable$isIgnoreMainLevel()) goto cont
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, ext));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, doFast));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new TypeInsnNode(Opcodes.CHECKCAST, ext));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ext, "sable$isIgnoreMainLevel", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFNE, cont));

        Object[] locals = initialLocals(cn, mn);
        guard.add(doFast);
        guard.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/BlockGetter"));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "originalClip",
                "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/world/level/ClipContext;)Lnet/minecraft/world/phys/BlockHitResult;", true));
        guard.add(new InsnNode(Opcodes.ARETURN));

        insertHeadGuard(cn, mn, guard, cont);
        return true;
    }

    // 1.12 entities_in_blocks/EntityMixin.checkInsideBlocks: return immediately when 0 sublevels
    private static boolean patchEntitiesInBlocksMixin(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "checkInsideBlocks",
                "(Ljava/util/List;Lnet/minecraft/world/entity/InsideBlockEffectApplier$StepBasedCollector;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (hasMethodCall(mn, SLC, "oalgo$isEmpty", null)) return false;

        InsnList guard = new InsnList();
        LabelNode cont = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        guard.add(new InsnNode(Opcodes.RETURN));
        insertHeadGuard(cn, mn, guard, cont);
        return true;
    }

    // 1.13 EntityRendererMixin.getPackedLightCoords: return original when 0 sublevels
    private static boolean patchEntityRendererMixin(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getPackedLightCoords", "(ILnet/minecraft/world/entity/Entity;F)I");
        if (hasMethodCall(mn, SLC, "oalgo$isEmpty", null)) return false;

        InsnList guard = new InsnList();
        LabelNode cont = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level", "()L" + LEVEL + ";", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 1));
        guard.add(new InsnNode(Opcodes.IRETURN));
        insertHeadGuard(cn, mn, guard, cont);
        return true;
    }

    // 1.14 ParticleMixin: fast-path sable$moveWithSubLevels and sable$checkSubLevelLightColor when 0 sublevels
    private static boolean patchParticleMixin(ClassNode cn) {
        boolean changed = false;

        MethodNode move = requireMethod(cn, "sable$moveWithSubLevels",
                "(DDDLcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)V");
        if (!hasMethodCall(move, SLC, "oalgo$isEmpty", null)) {
            InsnList guard = new InsnList();
            LabelNode cont = new LabelNode();
            // if (this.sable$trackingSubLevel == null && this.sable$inheritedVelocity.lengthSquared() == 0.0 && SubLevelContainer.oalgo$isEmpty(this.level))
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sable$trackingSubLevel", "Ldev/ryanhcode/sable/sublevel/ClientSubLevel;"));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sable$inheritedVelocity", "Lorg/joml/Vector3d;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3d", "lengthSquared", "()D", false));
            guard.add(new InsnNode(Opcodes.DCONST_0));
            guard.add(new InsnNode(Opcodes.DCMPL));
            guard.add(new JumpInsnNode(Opcodes.IFNE, cont));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + CLIENT_LEVEL + ";"));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));

            // original.call(new Object[]{Double.valueOf(motionX), Double.valueOf(motionY), Double.valueOf(motionZ)}); return;
            guard.add(new VarInsnNode(Opcodes.ALOAD, 7));
            guard.add(new InsnNode(Opcodes.ICONST_3));
            guard.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            guard.add(new InsnNode(Opcodes.DUP));
            guard.add(new InsnNode(Opcodes.ICONST_0));
            guard.add(new VarInsnNode(Opcodes.DLOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "valueOf", "(D)Ljava/lang/Double;", false));
            guard.add(new InsnNode(Opcodes.AASTORE));
            guard.add(new InsnNode(Opcodes.DUP));
            guard.add(new InsnNode(Opcodes.ICONST_1));
            guard.add(new VarInsnNode(Opcodes.DLOAD, 3));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "valueOf", "(D)Ljava/lang/Double;", false));
            guard.add(new InsnNode(Opcodes.AASTORE));
            guard.add(new InsnNode(Opcodes.DUP));
            guard.add(new InsnNode(Opcodes.ICONST_2));
            guard.add(new VarInsnNode(Opcodes.DLOAD, 5));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "valueOf", "(D)Ljava/lang/Double;", false));
            guard.add(new InsnNode(Opcodes.AASTORE));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/llamalad7/mixinextras/injector/wrapoperation/Operation", "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
            guard.add(new InsnNode(Opcodes.POP));
            guard.add(new InsnNode(Opcodes.RETURN));
            insertHeadGuard(cn, move, guard, cont);
            changed = true;
        }

        MethodNode light = requireMethod(cn, "sable$checkSubLevelLightColor", "(FLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (!hasMethodCall(light, SLC, "oalgo$isEmpty", null)) {
            InsnList guard = new InsnList();
            LabelNode cont = new LabelNode();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sable$trackingSubLevel", "Ldev/ryanhcode/sable/sublevel/ClientSubLevel;"));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + CLIENT_LEVEL + ";"));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            guard.add(new InsnNode(Opcodes.RETURN));
            insertHeadGuard(cn, light, guard, cont);
            changed = true;
        }
        return changed;
    }

    // 1.15 entities_stick_sublevels/effects/EntityMixin.sable$preGetOnPos: return when no tracking sublevel & 0 sublevels
    private static boolean patchEffectsEntityMixin(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "sable$preGetOnPos", "(FLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (hasMethodCall(mn, SLC, "oalgo$isEmpty", null)) return false;

        InsnList guard = new InsnList();
        LabelNode cont = new LabelNode();
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/ryanhcode/sable/Sable", "HELPER", "Ldev/ryanhcode/sable/ActiveSableCompanion;"));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ryanhcode/sable/ActiveSableCompanion", "getTrackingSubLevel", "(Lnet/minecraft/world/entity/Entity;)L" + SUBLEVEL + ";", false));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        guard.add(new InsnNode(Opcodes.RETURN));
        insertHeadGuard(cn, mn, guard, cont);
        return true;
    }

    // 1.16 BiomeMixin.sable$preventFreezing (A4-J2): empty-sublevel fast path + replace betweenClosedStream with zero-Stream loop
    private static boolean patchBiomeMixin(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "sable$preventFreezing",
                "(Lnet/minecraft/world/level/LevelReader;L" + BLOCK_POS + ";ZLcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Z");
        if (hasMethodCall(mn, SLC, "oalgo$isEmpty", null)) return false;

        // Clean full rewrite of this small 30-line method (preserving annotations, zero Stream!)
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        Object[] baseLocals = new Object[]{
                cn.name,
                "net/minecraft/world/level/LevelReader",
                BLOCK_POS,
                Opcodes.INTEGER,
                "com/llamalad7/mixinextras/injector/wrapoperation/Operation"
        };

        LabelNode origTrue = new LabelNode();
        LabelNode retTrue = new LabelNode();
        LabelNode noParent = new LabelNode();
        LabelNode subLoop = new LabelNode();
        LabelNode blockLoop = new LabelNode();

        // if (!(Boolean)original.call(new Object[]{levelReader, blockPos, Boolean.valueOf(bl)})) return false;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_3));
        mn.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/llamalad7/mixinextras/injector/wrapoperation/Operation", "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, origTrue));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(origTrue);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
        // if (!(levelReader instanceof Level level)) return true;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, LEVEL));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5)); // local 5: Level
        // Fast path: if (SubLevelContainer.oalgo$isEmpty(level)) return true;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, retTrue));

        // ActiveSableCompanion helper = Sable.HELPER; (local 6)
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/ryanhcode/sable/Sable", "HELPER", "Ldev/ryanhcode/sable/ActiveSableCompanion;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        // SubLevel parent = helper.getContaining(level, (Vec3i)blockPos); (local 7)
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ryanhcode/sable/ActiveSableCompanion", "getContaining", "(L" + LEVEL + ";Lnet/minecraft/core/Vec3i;)L" + SUBLEVEL + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        // BlockPos projectedPos = blockPos; (local 8)
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, noParent));
        // projectedPos = BlockPos.containing(parent.logicalPose().transformPosition(Vec3.atCenterOf(blockPos)));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SUBLEVEL, "logicalPose", "()Ldev/ryanhcode/sable/companion/math/Pose3d;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEC3, "atCenterOf", "(Lnet/minecraft/core/Vec3i;)L" + VEC3 + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ryanhcode/sable/companion/math/Pose3d", "transformPosition", "(L" + VEC3 + ";)L" + VEC3 + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_POS, "containing", "(L" + POSITION + ";)L" + BLOCK_POS + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));

        Object[] midLocals = new Object[]{
                cn.name, "net/minecraft/world/level/LevelReader", BLOCK_POS, Opcodes.INTEGER,
                "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                LEVEL, "dev/ryanhcode/sable/ActiveSableCompanion", SUBLEVEL, BLOCK_POS
        };
        mn.instructions.add(noParent);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, midLocals.length, midLocals, 0, new Object[0]));

        // BoundingBox3d bb3d = new BoundingBox3d(projectedPos); (local 9)
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, BOUNDING_BOX_3D));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BOUNDING_BOX_3D, "<init>", "(L" + BLOCK_POS + ";)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));

        // Iterator<SubLevel> it = helper.getAllIntersecting(level, bb3d).iterator(); (local 10)
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ryanhcode/sable/ActiveSableCompanion", "getAllIntersecting",
                "(L" + LEVEL + ";Ldev/ryanhcode/sable/companion/math/BoundingBox3dc;)Ljava/lang/Iterable;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 10));

        Object[] subLoopLocals = new Object[]{
                cn.name, "net/minecraft/world/level/LevelReader", BLOCK_POS, Opcodes.INTEGER,
                "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                LEVEL, "dev/ryanhcode/sable/ActiveSableCompanion", SUBLEVEL, BLOCK_POS,
                BOUNDING_BOX_3D, "java/util/Iterator"
        };
        mn.instructions.add(subLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, subLoopLocals.length, subLoopLocals, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SUBLEVEL));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 11)); // local 11: subLevel
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, subLoop));

        // bb3d.set(px, py, pz, px+1, py+1, pz+1); bb3d.transformInverse(subLevel.logicalPose());
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IADD));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IADD));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IADD));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOUNDING_BOX_3D, "set", "(DDDDDD)L" + BOUNDING_BOX_3D + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SUBLEVEL, "logicalPose", "()Ldev/ryanhcode/sable/companion/math/Pose3d;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOUNDING_BOX_3D, "transformInverse", "(Ldev/ryanhcode/sable/companion/math/Pose3dc;)L" + BOUNDING_BOX_3D + ";", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        // Zero-Stream replacement for BlockPos.betweenClosedStream(bb3d.toMojang()):
        // Iterator<BlockPos> bit = BlockPos.betweenClosed(floor(minX), floor(minY), floor(minZ), floor(maxX), floor(maxY), floor(maxZ)).iterator();
        for (String field : new String[]{"minX", "minY", "minZ", "maxX", "maxY", "maxZ"}) {
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
            mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, BOUNDING_BOX_3D, field, "D"));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        }
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_POS, "betweenClosed", "(IIIIII)Ljava/lang/Iterable;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 12));

        Object[] blockLoopLocals = new Object[]{
                cn.name, "net/minecraft/world/level/LevelReader", BLOCK_POS, Opcodes.INTEGER,
                "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                LEVEL, "dev/ryanhcode/sable/ActiveSableCompanion", SUBLEVEL, BLOCK_POS,
                BOUNDING_BOX_3D, "java/util/Iterator", SUBLEVEL, "java/util/Iterator"
        };
        mn.instructions.add(blockLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, blockLoopLocals.length, blockLoopLocals, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, subLoop));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)Lnet/minecraft/world/level/block/state/BlockState;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "canBeReplaced", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, blockLoop));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(retTrue);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // 1.17 GameEventDispatcherMixin.sable$visitShipListeners: skip BB/stream allocs when 0 sublevels
    private static boolean patchGameEventDispatcherMixin(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "sable$visitShipListeners",
                "(Lnet/minecraft/core/Holder;L" + VEC3 + ";Lnet/minecraft/world/level/gameevent/GameEvent$Context;Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;Lcom/llamalad7/mixinextras/sugar/ref/LocalRef;)V");
        if (hasMethodCall(mn, SLC, "oalgo$isEmpty", null)) return false;

        InsnList guard = new InsnList();
        LabelNode cont = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + SERVER_LEVEL + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));

        // Fast path: original.call(new Object[]{gameEvent, pos, context}); return;
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new InsnNode(Opcodes.ICONST_3));
        guard.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new InsnNode(Opcodes.AASTORE));
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new InsnNode(Opcodes.ICONST_1));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new InsnNode(Opcodes.AASTORE));
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new InsnNode(Opcodes.ICONST_2));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new InsnNode(Opcodes.AASTORE));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/llamalad7/mixinextras/injector/wrapoperation/Operation", "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        guard.add(new InsnNode(Opcodes.POP));
        guard.add(new InsnNode(Opcodes.RETURN));
        insertHeadGuard(cn, mn, guard, cont);
        return true;
    }

    // 1.18 entity_sublevel_collision/EntityMixin.getInBlockState: skip BoundingBox3d & getAllIntersecting when !isAir or 0 sublevels
    private static boolean patchSubLevelCollisionEntityMixin(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getInBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;");
        if (hasMethodCall(mn, SLC, "oalgo$isEmpty", null)) return false;

        // Clean full rewrite preserving exact @Overwrite semantics & annotations
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode needQuery = new LabelNode();
        LabelNode done = new LabelNode();
        LabelNode loop = new LabelNode();

        // Level level = this.level(); (local 1)
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()L" + LEVEL + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        // if (this.inBlockState == null || this.sable$trackingSubLevel != null)
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "inBlockState", "Lnet/minecraft/world/level/block/state/BlockState;"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, needQuery));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sable$trackingSubLevel", "L" + SUBLEVEL + ";"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, done));

        mn.instructions.add(needQuery);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, LEVEL}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockPosition", "L" + BLOCK_POS + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)Lnet/minecraft/world/level/block/state/BlockState;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "inBlockState", "Lnet/minecraft/world/level/block/state/BlockState;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockPosition", "L" + BLOCK_POS + ";"));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "sable$inBlockStatePos", "L" + BLOCK_POS + ";"));

        // Fast-path: only allocate BoundingBox3d if inBlockState.isAir() && !SubLevelContainer.oalgo$isEmpty(this.level)
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "inBlockState", "Lnet/minecraft/world/level/block/state/BlockState;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "isAir", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, done));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, done));

        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/ryanhcode/sable/Sable", "HELPER", "Ldev/ryanhcode/sable/ActiveSableCompanion;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, BOUNDING_BOX_3D));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockPosition", "L" + BLOCK_POS + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BOUNDING_BOX_3D, "<init>", "(L" + BLOCK_POS + ";)V", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ryanhcode/sable/ActiveSableCompanion", "getAllIntersecting",
                "(L" + LEVEL + ";Ldev/ryanhcode/sable/companion/math/BoundingBox3dc;)Ljava/lang/Iterable;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

        mn.instructions.add(loop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, LEVEL, "java/util/Iterator"}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "inBlockState", "Lnet/minecraft/world/level/block/state/BlockState;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "isAir", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, done));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, done));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SUBLEVEL));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SUBLEVEL, "logicalPose", "()Ldev/ryanhcode/sable/companion/math/Pose3d;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "position", "L" + VEC3 + ";"));
        mn.instructions.add(new InsnNode(Opcodes.DCONST_0));
        mn.instructions.add(new LdcInsnNode(0.001));
        mn.instructions.add(new InsnNode(Opcodes.DCONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "add", "(DDD)L" + VEC3 + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ryanhcode/sable/companion/math/Pose3d", "transformPositionInverse", "(L" + VEC3 + ";)L" + VEC3 + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_POS, "containing", "(L" + POSITION + ";)L" + BLOCK_POS + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)Lnet/minecraft/world/level/block/state/BlockState;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "inBlockState", "Lnet/minecraft/world/level/block/state/BlockState;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "sable$inBlockStatePos", "L" + BLOCK_POS + ";"));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, loop));

        mn.instructions.add(done);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, LEVEL}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "inBlockState", "Lnet/minecraft/world/level/block/state/BlockState;"));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // ==================== 2. NESTED VEIL JIJ PATCHES ====================

    // 2.0 GpuShaderSource.<init>(ResourceManager): default programFolder = "shaders" instead of null (A3-3)
    private static boolean patchVeilGpuShaderSource(ClassNode cn) {
        MethodNode init = requireMethod(cn, "<init>", "(Lnet/minecraft/server/packs/resources/ResourceManager;)V");
        boolean changed = false;
        for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.ACONST_NULL) {
                init.instructions.set(insn, new LdcInsnNode("shaders"));
                changed = true;
                break;
            }
        }
        return changed;
    }

    // 2.1 NativePipelineBridge: register `actual` RenderPipeline with Iris after generatedBindings (T2-6)
    //     + zero-stream flush() (A4-J2)
    private static boolean patchNativePipelineBridge(ClassNode cn) {
        boolean changed = false;

        String helperName = "oalgo$registerActualWithIris";
        String helperDesc = "(L" + RENDER_PIPELINE + ";L" + RENDER_PIPELINE + ";)L" + RENDER_PIPELINE + ";";
        if (findMethod(cn, helperName, helperDesc) == null) {
            MethodNode compile = requireMethod(cn, "compile",
                    "(Lcom/mojang/renderpearl/api/device/GpuDevice;L" + RENDER_PIPELINE
                    + ";Lcom/mojang/renderpearl/api/pipeline/RenderPassLayout$Subpass;Lcom/mojang/blaze3d/pipeline/ShaderSource;Ljava/util/concurrent/Executor;Lfoundry/veil/api/client/render/shader/NativePipelineBridge$Compiler;)Ljava/util/concurrent/CompletableFuture;");
            boolean hooked = false;
            for (AbstractInsnNode insn = compile.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.owner.equals(cn.name)
                        && mi.name.equals("generatedBindings")) {
                    // Insert right after generatedBindings(modified, processor):
                    // stack has [actual]; push original (slot 1), call helper -> returns actual (ZERO frames changed!)
                    InsnList add = new InsnList();
                    add.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
                    compile.instructions.insert(mi, add);
                    hooked = true;
                    break;
                }
            }
            if (!hooked) {
                throw new IllegalStateException("Could not find generatedBindings call in NativePipelineBridge.compile");
            }

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helperName, helperDesc, null, null);
            LabelNode done = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, done));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "registerWithIris", "(L" + RENDER_PIPELINE + ";)V", false));
            h.instructions.add(done);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{RENDER_PIPELINE, RENDER_PIPELINE}, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
            changed = true;
        }

        // Zero-stream flush() with SUBMISSIONS.isEmpty() short-circuit
        MethodNode flush = requireMethod(cn, "flush", "()V");
        if (hasMethodCall(flush, "java/util/stream/Stream", "anyMatch", null)) {
            flush.instructions.clear();
            flush.tryCatchBlocks.clear();
            flush.localVariables = null;

            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchHandler = new LabelNode();
            LabelNode notEmpty = new LabelNode();
            LabelNode checkLoop = new LabelNode();
            LabelNode afterCheck = new LabelNode();
            LabelNode submitLoop = new LabelNode();
            LabelNode submitDone = new LabelNode();
            flush.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, null));

            flush.instructions.add(new LdcInsnNode(Type.getObjectType(cn.name)));
            flush.instructions.add(new InsnNode(Opcodes.DUP));
            flush.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
            flush.instructions.add(new InsnNode(Opcodes.MONITORENTER));

            flush.instructions.add(tryStart);
            flush.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SUBMISSIONS", "Ljava/util/Map;"));
            flush.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            flush.instructions.add(new JumpInsnNode(Opcodes.IFEQ, notEmpty));
            flush.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            flush.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            flush.instructions.add(new InsnNode(Opcodes.RETURN));

            flush.instructions.add(notEmpty);
            flush.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/Object"}, 0, new Object[0]));
            flush.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SUBMISSIONS", "Ljava/util/Map;"));
            flush.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
            flush.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
            flush.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));

            // Check PASSES.values() against SUBMISSIONS.containsKey
            flush.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "PASSES", "Ljava/util/Map;"));
            flush.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            flush.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            flush.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

            flush.instructions.add(checkLoop);
            flush.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/lang/Object", "java/util/List", "java/util/Iterator"}, 0, new Object[0]));
            flush.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            flush.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            flush.instructions.add(new JumpInsnNode(Opcodes.IFEQ, afterCheck));
            flush.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SUBMISSIONS", "Ljava/util/Map;"));
            flush.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            flush.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            flush.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
            flush.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkLoop));
            flush.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
            flush.instructions.add(new InsnNode(Opcodes.DUP));
            flush.instructions.add(new LdcInsnNode("Close native shader passes before shutting down their resource frames"));
            flush.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
            flush.instructions.add(new InsnNode(Opcodes.ATHROW));

            flush.instructions.add(afterCheck);
            flush.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/lang/Object", "java/util/List", "java/util/Iterator"}, 0, new Object[0]));
            flush.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            flush.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            flush.instructions.add(tryEnd);

            // Submit all encoders via indexed loop
            flush.instructions.add(new InsnNode(Opcodes.ICONST_0));
            flush.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            flush.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            flush.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            flush.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));

            flush.instructions.add(submitLoop);
            flush.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"java/lang/Object", "java/util/List", "java/util/Iterator", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
            flush.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            flush.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            flush.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, submitDone));
            flush.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            flush.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            flush.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            flush.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/renderpearl/api/commands/CommandEncoder"));
            flush.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/renderpearl/api/commands/CommandEncoder", "submit", "()V", true));
            flush.instructions.add(new IincInsnNode(3, 1));
            flush.instructions.add(new JumpInsnNode(Opcodes.GOTO, submitLoop));

            flush.instructions.add(submitDone);
            flush.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"java/lang/Object", "java/util/List", "java/util/Iterator", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
            flush.instructions.add(new InsnNode(Opcodes.RETURN));

            flush.instructions.add(catchHandler);
            flush.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
            flush.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            flush.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            flush.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            flush.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            flush.instructions.add(new InsnNode(Opcodes.ATHROW));
            changed = true;
        }
        return changed;
    }

    // 2.2 VeilRenderProfilerImpl.endFrame: only allocate new Frame() when current was queued into PENDING
    private static boolean patchVeilProfiler(ClassNode cn) {
        String marker = "oalgo$profilerFrameReused";
        if (hasField(cn, marker)) return false;

        MethodNode mn = requireMethod(cn, "endFrame", "()V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        String frameCls = "foundry/veil/impl/client/render/profiler/VeilRenderProfilerImpl$Frame";
        LabelNode passesOk = new LabelNode();
        LabelNode pathsOk = new LabelNode();
        LabelNode queueCurrent = new LabelNode();
        LabelNode doPoll = new LabelNode();

        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mojang/blaze3d/systems/RenderSystem", "assertOnRenderThread", "()V", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "PASSES", "Ljava/util/Map;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, passesOk));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new LdcInsnNode("End the native render passes before ending the profiler frame"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
        mn.instructions.add(new InsnNode(Opcodes.ATHROW));

        mn.instructions.add(passesOk);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "PATHS", "Ljava/util/List;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, pathsOk));
        mn.instructions.add(new LdcInsnNode("Veil"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/slf4j/LoggerFactory", "getLogger", "(Ljava/lang/String;)Lorg/slf4j/Logger;", false));
        mn.instructions.add(new LdcInsnNode("Mismatched GPU profiler push/pop; clearing the CPU path stack"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "error", "(Ljava/lang/String;)V", true));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "PATHS", "Ljava/util/List;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));

        mn.instructions.add(pathsOk);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "current", "L" + frameCls + ";"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, frameCls, "paths", "Ljava/util/Set;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, queueCurrent));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "current", "L" + frameCls + ";"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, frameCls, "pools", "Ljava/util/List;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, doPoll));

        mn.instructions.add(queueCurrent);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "PENDING", "Ljava/util/List;"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "current", "L" + frameCls + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, frameCls));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, frameCls, "<init>", "()V", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "current", "L" + frameCls + ";"));

        mn.instructions.add(doPoll);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "poll", "()V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, marker, "Z", null, 1));
        return true;
    }

    // ==================== 3. COMPACT MACHINES PATCHES ====================

    private static void patchMixinCompatJson(Map<String, byte[]> entries, Map<String, byte[]> reps, String entryName, Counter counter) {
        byte[] raw = entries.get(entryName);
        if (raw == null) throw new IllegalStateException("Missing mixin config: " + entryName);
        String text = new String(raw, StandardCharsets.UTF_8);
        if (!text.contains("\"JAVA_21\"")) return;
        String updated = text.replace("\"JAVA_21\"", "\"JAVA_25\"");
        reps.put(entryName, updated.getBytes(StandardCharsets.UTF_8));
        counter.changedResources++;
    }

    private static void patchJijMixinCompatJson(Map<String, byte[]> outerEntries, Map<String, byte[]> outerReps, String jijEntry, String jsonEntry, Counter counter) throws Exception {
        byte[] jijRaw = outerEntries.get(jijEntry);
        if (jijRaw == null) throw new IllegalStateException("Missing nested JiJ: " + jijEntry);
        Map<String, byte[]> inner = readJarMap(jijRaw);
        Map<String, byte[]> innerReps = new HashMap<>();
        patchMixinCompatJson(inner, innerReps, jsonEntry, counter);
        if (!innerReps.isEmpty()) {
            outerReps.put(jijEntry, rewriteJarEntries(jijRaw, innerReps));
        }
    }

    // 3.1 ItemBlockWall & PersonalShrinkingDevice: guard Minecraft.getInstance().hasShiftDown() behind FMLEnvironment.getDist().isClient()
    private static boolean patchTooltipShiftDistGuard(ClassNode cn) {
        String helper = "oalgo$hasShiftDown";
        if (findMethod(cn, helper, "()Z") != null) return false;

        MethodNode mn = requireMethod(cn, "appendHoverText",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/Item$TooltipContext;Lnet/minecraft/world/item/component/TooltipDisplay;Ljava/util/function/Consumer;Lnet/minecraft/world/item/TooltipFlag;)V");
        boolean replaced = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m1
                    && m1.owner.equals("net/minecraft/client/Minecraft")
                    && m1.name.equals("getInstance")
                    && m1.desc.equals("()Lnet/minecraft/client/Minecraft;")) {
                AbstractInsnNode nxt = m1.getNext();
                if (nxt instanceof MethodInsnNode m2
                        && m2.owner.equals("net/minecraft/client/Minecraft")
                        && m2.name.equals("hasShiftDown")
                        && m2.desc.equals("()Z")) {
                    mn.instructions.set(m1, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, "()Z", false));
                    mn.instructions.remove(m2);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) return false;

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, "()Z", null, null);
        LabelNode retFalse = new LabelNode();
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/loading/FMLEnvironment", "getDist", "()Lnet/neoforged/api/distmarker/Dist;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/api/distmarker/Dist", "isClient", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "hasShiftDown", "()Z", false));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(retFalse);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return true;
    }

    // 3.2 PersonalShrinkingDevice: tooltip dist guard + guard sneak-use findRoomByChunk().orElseThrow() NPE/NoSuchElementException
    private static boolean patchPersonalShrinkingDevice(ClassNode cn) {
        boolean changed = patchTooltipShiftDistGuard(cn);

        String helper = "oalgo$setSpawnInCurrentRoom";
        String helperDesc = "(Lnet/minecraft/server/level/ServerPlayer;)V";
        if (findMethod(cn, helper, helperDesc) == null) {
            MethodNode use = requireMethod(cn, "use", "(L" + LEVEL + ";Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;");
            // Locate: invokestatic CompactMachines.chunkManager() ... invokevirtual Optional.orElseThrow() ... sendOverlayMessage
            AbstractInsnNode startNode = null;
            AbstractInsnNode endNode = null;
            for (AbstractInsnNode insn = use.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (startNode == null && insn instanceof MethodInsnNode mi
                        && mi.owner.equals("dev/compactmods/machines/api/CompactMachines")
                        && mi.name.equals("chunkManager")) {
                    startNode = insn;
                } else if (startNode != null && insn instanceof MethodInsnNode mi
                        && mi.name.equals("sendOverlayMessage")) {
                    endNode = insn;
                    break;
                }
            }
            if (startNode == null || endNode == null) {
                throw new IllegalStateException("Could not locate sneak-use room spawn block in PersonalShrinkingDevice.use");
            }
            // Replace startNode..endNode inclusive with: aload 6 (serverPlayer); invokestatic oalgo$setSpawnInCurrentRoom
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 6));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, helperDesc, false));
            use.instructions.insertBefore(startNode, repl);
            AbstractInsnNode cur = startNode;
            while (cur != null) {
                AbstractInsnNode nxt = cur.getNext();
                use.instructions.remove(cur);
                if (cur == endNode) break;
                cur = nxt;
            }

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, helperDesc, null, null);
            LabelNode done = new LabelNode();
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/compactmods/machines/api/CompactMachines", "chunkManager", "()Ldev/compactmods/machines/api/room/spatial/IRoomChunkManager;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "chunkPosition", "()L" + CHUNK_POS + ";", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "dev/compactmods/machines/api/room/spatial/IRoomChunkManager", "findRoomByChunk", "(L" + CHUNK_POS + ";)Ljava/util/Optional;", true));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, done));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/compactmods/machines/api/CompactMachines", "spawnManagers", "()Ldev/compactmods/machines/api/room/spawn/IRoomSpawnManagers;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "dev/compactmods/machines/api/room/spawn/IRoomSpawnManagers", "get", "(Ljava/lang/String;)Ldev/compactmods/machines/api/room/spawn/IRoomSpawnManager;", true));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, done));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "dev/compactmods/machines/api/room/spawn/IRoomSpawnManager", "setPlayerSpawn", "(Lnet/minecraft/server/level/ServerPlayer;)V", true));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/compactmods/machines/i18n/RoomTranslations", "ROOM_SPAWNPOINT_SET", "Ldev/compactmods/machines/api/room/function/PlayerAndRoomCodeFunction;"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "dev/compactmods/machines/api/room/function/PlayerAndRoomCodeFunction", "apply", "(Lnet/minecraft/world/entity/player/Player;Ljava/lang/String;)Ljava/lang/Object;", true));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/network/chat/Component"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "sendOverlayMessage", "(Lnet/minecraft/network/chat/Component;)V", false));
            h.instructions.add(done);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/server/level/ServerPlayer"}, 0, new Object[0]));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
            changed = true;
        }
        return changed;
    }

    // 3.3 CompactMachinesServer.serverStopping: clear CURRENT_SERVER = null after saveAll()
    private static boolean patchCompactMachinesServer(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "serverStopping", "(Lnet/neoforged/neoforge/event/server/ServerStoppingEvent;)V");
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC && fi.name.equals("CURRENT_SERVER")) {
                return false;
            }
        }
        mn.instructions.clear();
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "saveAll", "()V", false));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "CURRENT_SERVER", "Lnet/minecraft/server/MinecraftServer;"));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // 3.4 RoomEventHandler.checkSpawn: check CompactDimension.isLevelCompact BEFORE allocating Vec3
    private static boolean patchRoomEventHandler(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "checkSpawn", "(Lnet/neoforged/neoforge/event/entity/living/FinalizeSpawnEvent;)V");
        // Check if first NEW is Vec3 before isLevelCompact
        boolean seesNewBeforeCheck = false;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(VEC3)) {
                seesNewBeforeCheck = true;
                break;
            }
            if (insn instanceof MethodInsnNode mi && mi.name.equals("isLevelCompact")) {
                break;
            }
        }
        if (!seesNewBeforeCheck) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode inCompact = new LabelNode();
        LabelNode done = new LabelNode();
        String evtCls = "net/neoforged/neoforge/event/entity/living/FinalizeSpawnEvent";

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, evtCls, "getEntity", "()Lnet/minecraft/world/entity/Mob;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level", "()L" + LEVEL + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/compactmods/machines/api/dimension/CompactDimension", "isLevelCompact", "(L" + LEVEL + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, inCompact));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        mn.instructions.add(inCompact);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{evtCls, "net/minecraft/world/entity/Entity"}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, VEC3));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, evtCls, "getX", "()D", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, evtCls, "getY", "()D", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, evtCls, "getZ", "()D", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VEC3, "<init>", "(DDD)V", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "positionInsideRoom",
                "(Lnet/minecraft/world/entity/Entity;L" + VEC3 + ";)Ldev/compactmods/machines/room/RoomEventHandler$RoomPositionCheck;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/compactmods/machines/room/RoomEventHandler$RoomPositionCheck", "inside", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, done));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, evtCls, "setSpawnCancelled", "(Z)V", false));

        mn.instructions.add(done);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{evtCls, "net/minecraft/world/entity/Entity"}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // 3.5 GraphChunkManager: O(1) oalgo$chunkToRoom cache eliminating 5-stage Stream in findRoomByChunk
    private static boolean patchGraphChunkManager(ClassNode cn) {
        String field = "oalgo$chunkToRoom";
        if (hasField(cn, field)) return false;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, field, "Ljava/util/Map;", null, null));

        // Init field in <init> right after `this.chunks = new HashMap<>()`
        MethodNode init = requireMethod(cn, "<init>", "(Lnet/minecraft/server/MinecraftServer;)V");
        boolean inited = false;
        for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("chunks")) {
                InsnList add = new InsnList();
                add.add(new VarInsnNode(Opcodes.ALOAD, 0));
                add.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
                add.add(new InsnNode(Opcodes.DUP));
                add.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
                add.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, field, "Ljava/util/Map;"));
                init.instructions.insert(fi, add);
                inited = true;
                break;
            }
        }
        if (!inited) throw new IllegalStateException("Could not find chunks field init in GraphChunkManager.<init>");

        // Populate oalgo$chunkToRoom in calculateChunks right after `this.chunks.put(c, chunk)`
        MethodNode calc = requireMethod(cn, "calculateChunks", "(Ljava/lang/String;Ldev/compactmods/machines/api/room/spatial/IRoomBoundaries;)V");
        boolean hookedCalc = false;
        for (AbstractInsnNode insn = calc.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("put")) {
                // Right before `invokeinterface Map.put(Object, Object)` stack is [map, key(ChunkPos), val(RoomChunkNode)].
                // Capture (c, chunk, roomCode) via zero-frame helper oalgo$putChunk.
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
                pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$putChunk",
                        "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;L" + cn.name + ";Ljava/lang/String;)Ljava/lang/Object;", false));
                calc.instructions.insertBefore(mi, pre);
                calc.instructions.remove(mi);
                hookedCalc = true;
                break;
            }
        }
        if (!hookedCalc) throw new IllegalStateException("Could not find chunks.put in GraphChunkManager.calculateChunks");

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$putChunk",
                "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;L" + cn.name + ";Ljava/lang/String;)Ljava/lang/Object;", null, null);
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, field, "Ljava/util/Map;"));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        helper.instructions.add(new InsnNode(Opcodes.POP));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        // Rewrite findRoomByChunk(ChunkPos) to O(1) lookup with fallback to original if cache miss while chunks contains key
        MethodNode find = requireMethod(cn, "findRoomByChunk", "(L" + CHUNK_POS + ";)Ljava/util/Optional;");
        MethodNode wrap = wrapMethod(cn, find, "oalgo$findRoomByChunkImpl");
        if (wrap != null) {
            LabelNode miss = new LabelNode();
            Object[] locals = initialLocals(cn, wrap);
            // String cached = (String) this.oalgo$chunkToRoom.get(chunk);
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            wrap.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, field, "Ljava/util/Map;"));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            wrap.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            wrap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            wrap.instructions.add(new JumpInsnNode(Opcodes.IFNULL, miss));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
            wrap.instructions.add(new InsnNode(Opcodes.ARETURN));

            wrap.instructions.add(miss);
            wrap.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, CHUNK_POS, "java/lang/String"}, 0, new Object[0]));
            // If chunks doesn't contain key either, fast Optional.empty(); else delegate to graph fallback
            LabelNode slow = new LabelNode();
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            wrap.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chunks", "Ljava/util/Map;"));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
            wrap.instructions.add(new JumpInsnNode(Opcodes.IFNE, slow));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
            wrap.instructions.add(new InsnNode(Opcodes.ARETURN));

            wrap.instructions.add(slow);
            wrap.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, CHUNK_POS, "java/lang/String"}, 0, new Object[0]));
            emitDelegateCall(cn, wrap, "oalgo$findRoomByChunkImpl");
        }
        return true;
    }

    // 3.6 TreeCutterUpgradeComponent.onTick (A4-J2): replace betweenClosedStream pre-filter mapping with zero-Stream loop
    private static boolean patchTreeCutter(ClassNode cn) {
        String helper = "oalgo$collectTreeBlocks";
        String helperDesc = "(L" + SERVER_LEVEL + ";L" + AABB + ";I)Ljava/util/Set;";
        if (findMethod(cn, helper, helperDesc) != null) return false;

        MethodNode onTick = requireMethod(cn, "onTick", "(Ldev/compactmods/machines/api/room/upgrade/RoomUpgradeInstance;)V");
        AbstractInsnNode startNode = null;
        AbstractInsnNode endNode = null;
        for (AbstractInsnNode insn = onTick.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals(BLOCK_POS)
                    && mi.name.equals("betweenClosedStream")) {
                // Preceding instruction is `aload 5` (innerBounds)
                AbstractInsnNode prev = insn.getPrevious();
                while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 5) {
                    startNode = prev;
                }
            } else if (startNode != null && insn instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("java/util/Set")) {
                endNode = ti;
                break;
            }
        }
        if (startNode == null || endNode == null) {
            throw new IllegalStateException("Could not locate betweenClosedStream pipeline in TreeCutterUpgradeComponent.onTick");
        }

        // Replace `aload 5 .. checkcast java/util/Set` with `aload 3; aload 5; iload 10; invokestatic oalgo$collectTreeBlocks` (ZERO frames changed!)
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 3));  // ServerLevel level
        repl.add(new VarInsnNode(Opcodes.ALOAD, 5));  // AABB innerBounds
        repl.add(new VarInsnNode(Opcodes.ILOAD, 10)); // int maxAllowed
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, helperDesc, false));
        onTick.instructions.insertBefore(startNode, repl);
        AbstractInsnNode cur = startNode;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            onTick.instructions.remove(cur);
            if (cur == endNode) break;
            cur = nxt;
        }

        // Build zero-Stream helper:
        //   if (maxAllowed <= 0) return Set.of();
        //   Set<Pair<BlockPos, BlockState>> out = null;
        //   for (BlockPos p : BlockPos.betweenClosed(floor(minX)...floor(maxZ))) {
        //       if (!level.isLoaded(p)) continue;
        //       BlockState st = level.getBlockState(p);
        //       if (st.is(BlockTags.LOGS) || (st.is(BlockTags.LEAVES) && (!st.hasProperty(LeavesBlock.PERSISTENT) || !(Boolean)st.getValue(LeavesBlock.PERSISTENT)))) {
        //           if (out == null) out = new HashSet<>();
        //           out.add(Pair.of(p.immutable(), st));
        //           if (out.size() >= maxAllowed) break;
        //       }
        //   }
        //   return out == null ? Set.of() : out;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, helperDesc, null, null);
        LabelNode hasBudget = new LabelNode();
        LabelNode loop = new LabelNode();
        LabelNode checkLeaves = new LabelNode();
        LabelNode matched = new LabelNode();
        LabelNode haveSet = new LabelNode();
        LabelNode finish = new LabelNode();
        LabelNode retEmpty = new LabelNode();

        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IFGT, hasBudget));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "of", "()Ljava/util/Set;", true));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));

        h.instructions.add(hasBudget);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{SERVER_LEVEL, AABB, Opcodes.INTEGER}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3)); // local 3: HashSet out

        for (String field : new String[]{"minX", "minY", "minZ", "maxX", "maxY", "maxZ"}) {
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, field, "D"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        }
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_POS, "betweenClosed", "(IIIIII)Ljava/lang/Iterable;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4)); // local 4: Iterator

        Object[] loopLocals = new Object[]{SERVER_LEVEL, AABB, Opcodes.INTEGER, "java/util/HashSet", "java/util/Iterator"};
        h.instructions.add(loop);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, finish));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5)); // local 5: BlockPos p

        // if (!level.isLoaded(p)) continue;
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, loop));

        // BlockState st = level.getBlockState(p); (local 6)
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)Lnet/minecraft/world/level/block/state/BlockState;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // if (st.is(BlockTags.LOGS)) goto matched;
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/tags/BlockTags", "LOGS", "Lnet/minecraft/tags/TagKey;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, matched));

        // else if (st.is(BlockTags.LEAVES)) { if (!st.hasProperty(PERSISTENT) || !(Boolean)st.getValue(PERSISTENT)) goto matched; }
        h.instructions.add(checkLeaves);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/tags/BlockTags", "LEAVES", "Lnet/minecraft/tags/TagKey;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, loop));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/LeavesBlock", "PERSISTENT", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "hasProperty", "(Lnet/minecraft/world/level/block/state/properties/Property;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, matched));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/LeavesBlock", "PERSISTENT", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, loop));

        Object[] matchLocals = new Object[]{SERVER_LEVEL, AABB, Opcodes.INTEGER, "java/util/HashSet", "java/util/Iterator", BLOCK_POS, "net/minecraft/world/level/block/state/BlockState"};
        h.instructions.add(matched);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, matchLocals.length, matchLocals, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, haveSet));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));

        h.instructions.add(haveSet);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, matchLocals.length, matchLocals, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "immutable", "()L" + BLOCK_POS + ";", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "it/unimi/dsi/fastutil/Pair", "of", "(Ljava/lang/Object;Ljava/lang/Object;)Lit/unimi/dsi/fastutil/Pair;", true));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "size", "()I", false));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, loop));

        h.instructions.add(finish);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retEmpty));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));

        h.instructions.add(retEmpty);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "of", "()Ljava/util/Set;", true));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    // ==================== 4. LOOTR PATCHES ====================

    // 4.1 ILootrAPI: fix handleInstanceClientTick NPE + per-tick PlayerContext alloc;
    //     fix handleInstanceTick secondary modulo divide-by-zero guard
    private static boolean patchLootrAPI(ClassNode cn) {
        boolean changed = false;

        // handleInstanceClientTick
        MethodNode ctick = requireMethod(cn, "handleInstanceClientTick", "(Lnoobanidus/mods/lootr/common/api/data/ILootrContainerInstance;)V");
        if (!hasMethodCall(ctick, "noobanidus/mods/lootr/common/api/PlayerContext", "hasPlayer", "()Z")) {
            ctick.instructions.clear();
            ctick.tryCatchBlocks.clear();
            ctick.localVariables = null;

            String instCls = "noobanidus/mods/lootr/common/api/data/ILootrContainerInstance";
            String typeCls = "noobanidus/mods/lootr/common/api/interfaces/type/ILootrType";
            String apiCls = "noobanidus/mods/lootr/common/api/LootrAPI";
            String hooksCls = "noobanidus/mods/lootr/common/client/ClientHooks";
            String ctxCls = "noobanidus/mods/lootr/common/api/PlayerContext";

            LabelNode nonNull = new LabelNode();
            LabelNode isClient = new LabelNode();
            LabelNode checkRefresh = new LabelNode();
            LabelNode checkDecay = new LabelNode();
            LabelNode done = new LabelNode();

            Object[] pLocals = new Object[]{cn.name, instCls};
            Object[] tLocals = new Object[]{cn.name, instCls, typeCls};

            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ctick.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
            ctick.instructions.add(new InsnNode(Opcodes.RETURN));

            ctick.instructions.add(nonNull);
            ctick.instructions.add(new FrameNode(Opcodes.F_FULL, pLocals.length, pLocals, 0, new Object[0]));
            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, instCls, "getDataLevel", "()L" + LEVEL + ";", true));
            ctick.instructions.add(new InsnNode(Opcodes.DUP));
            ctick.instructions.add(new JumpInsnNode(Opcodes.IFNULL, done));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            ctick.instructions.add(new JumpInsnNode(Opcodes.IFNE, isClient));
            ctick.instructions.add(new InsnNode(Opcodes.RETURN));

            ctick.instructions.add(done);
            ctick.instructions.add(new FrameNode(Opcodes.F_FULL, pLocals.length, pLocals, 1, new Object[]{LEVEL}));
            ctick.instructions.add(new InsnNode(Opcodes.POP));
            ctick.instructions.add(new InsnNode(Opcodes.RETURN));

            ctick.instructions.add(isClient);
            ctick.instructions.add(new FrameNode(Opcodes.F_FULL, pLocals.length, pLocals, 0, new Object[0]));
            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, instCls, "getDataType", "()L" + typeCls + ";", true));
            ctick.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

            // Unopened particles
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, apiCls, "shouldDisplayUnopenedParticles", "()Z", false));
            ctick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkRefresh));
            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, typeCls, "displaysUnopenedParticle", "()Z", true));
            ctick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkRefresh));
            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, hooksCls, "performUnopenedParticles", "(L" + instCls + ";)V", false));

            // Refresh particles (ONLY allocate PlayerContext if refreshing & enabled, and check hasPlayer()!)
            ctick.instructions.add(checkRefresh);
            ctick.instructions.add(new FrameNode(Opcodes.F_FULL, tLocals.length, tLocals, 0, new Object[0]));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, apiCls, "shouldDisplayRefreshParticles", "()Z", false));
            ctick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkDecay));
            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, typeCls, "canRefresh", "()Z", true));
            ctick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkDecay));
            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, instCls, "isClientRefreshing", "()Z", true));
            ctick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkDecay));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, hooksCls, "getPlayerContext", "()L" + ctxCls + ";", false));
            ctick.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ctxCls, "hasPlayer", "()Z", false));
            ctick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkDecay));
            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ctxCls, "player", "()Lnet/minecraft/world/entity/player/Player;", false));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, instCls, "hasVisualOpened", "(Lnet/minecraft/world/entity/player/Player;)Z", true));
            ctick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkDecay));
            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, hooksCls, "performRefreshParticles", "(L" + instCls + ";)V", false));

            // Decay particles
            ctick.instructions.add(checkDecay);
            ctick.instructions.add(new FrameNode(Opcodes.F_FULL, tLocals.length, tLocals, 0, new Object[0]));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, apiCls, "shouldDisplayDecayParticles", "()Z", false));
            LabelNode exit = new LabelNode();
            ctick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, exit));
            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, typeCls, "canDecay", "()Z", true));
            ctick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, exit));
            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, instCls, "isClientDecaying", "()Z", true));
            ctick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, exit));
            ctick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ctick.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, hooksCls, "performDecayParticles", "(L" + instCls + ";)V", false));

            ctick.instructions.add(exit);
            ctick.instructions.add(new FrameNode(Opcodes.F_FULL, tLocals.length, tLocals, 0, new Object[0]));
            ctick.instructions.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        }

        // handleInstanceTick: guard BOTH modulo ops against (getTickDelay() + randomOffset) == 0 via zero-frame helper
        String modHelper = "oalgo$safeTickMod";
        MethodNode stick = requireMethod(cn, "handleInstanceTick", "(Lnoobanidus/mods/lootr/common/api/data/ILootrContainerInstance;)V");
        // Replace ALL `IREM` in handleInstanceTick with `invokestatic ILootrAPI.oalgo$safeTickMod(II)I` (itf=true, ZERO frames changed!)
        int count = 0;
        for (AbstractInsnNode insn = stick.instructions.getFirst(); insn != null; ) {
            AbstractInsnNode nxt = insn.getNext();
            if (insn.getOpcode() == Opcodes.IREM) {
                stick.instructions.set(insn, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, modHelper, "(II)I", true));
                count++;
            }
            insn = nxt;
        }
        if (count > 0) {
            if (findMethod(cn, modHelper, "(II)I") == null) {
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, modHelper, "(II)I", null, null);
                LabelNode nz = new LabelNode();
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNE, nz));
                h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                h.instructions.add(nz);
                h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                h.instructions.add(new InsnNode(Opcodes.IREM));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(h);
            }
            changed = true;
        }
        return changed;
    }

    // 4.2 ClientHooks.testFrustumContainsPoint: null-guard frustum before FrustumExtension cast
    private static boolean patchLootrClientHooks(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "testFrustumContainsPoint", "(L" + VEC3 + ";)Z");
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn.getOpcode() == Opcodes.IFNONNULL || insn.getOpcode() == Opcodes.IFNULL) return false;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode ok = new LabelNode();
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getFrustum", "()Lnet/minecraft/client/renderer/culling/Frustum;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(ok);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{VEC3, "net/minecraft/client/renderer/culling/Frustum"}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "noobanidus/mods/lootr/common/api/client/FrustumExtension"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "noobanidus/mods/lootr/common/api/client/FrustumExtension", "lootr$isVisible", "(L" + VEC3 + ";)Z", true));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // 4.3 MixinHopperBlockEntity.lootr$preventHopperBlockInteraction: check state.hasBlockEntity() before getBlockEntity(pos)
    private static boolean patchLootrHopperMixin(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "lootr$preventHopperBlockInteraction",
                "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Lnet/minecraft/world/Container;");
        if (hasMethodCall(mn, "net/minecraft/world/level/block/state/BlockState", "hasBlockEntity", "()Z")) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        Object[] locals = new Object[]{
                LEVEL, BLOCK_POS, "net/minecraft/world/level/block/state/BlockState",
                "com/llamalad7/mixinextras/injector/wrapoperation/Operation"
        };
        LabelNode notTag = new LabelNode();
        LabelNode callOrig = new LabelNode();

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "noobanidus/mods/lootr/common/api/LootrTags$Blocks", "CONTAINERS", "Lnet/minecraft/tags/TagKey;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, notTag));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(notTag);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "hasBlockEntity", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, callOrig));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "noobanidus/mods/lootr/common/api/LootrAPI", "wrapBlockEntity",
                "(Lnet/minecraft/world/level/block/entity/BlockEntity;)Lnoobanidus/mods/lootr/common/api/data/blockentity/ILootrBlockEntity;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "noobanidus/mods/lootr/common/api/data/blockentity/ILootrBlockEntity"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, callOrig));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(callOrig);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_3));
        mn.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/llamalad7/mixinextras/injector/wrapoperation/Operation", "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/Container"));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // 4.4 BlockEntityTicker: List.of() when TICKERS empty, skip LoadedChunks & empty map iterators on idle ticks,
    //     and expose oalgo$clearTickers() for HandleChunk lifecycle cleanup
    private static boolean patchLootrBlockEntityTicker(ClassNode cn) {
        boolean changed = false;

        // 4.4a Add public static void oalgo$clearTickers()
        if (findMethod(cn, "oalgo$clearTickers", "()V") == null) {
            MethodNode clr = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$clearTickers", "()V", null, null);
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchH = new LabelNode();
            clr.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchH, null));

            clr.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "TICKERS", "Ljava/util/Map;"));
            clr.instructions.add(new InsnNode(Opcodes.DUP));
            clr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
            clr.instructions.add(new InsnNode(Opcodes.MONITORENTER));
            clr.instructions.add(tryStart);
            clr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            clr.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            clr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            clr.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            clr.instructions.add(tryEnd);
            clr.instructions.add(new InsnNode(Opcodes.RETURN));

            clr.instructions.add(catchH);
            clr.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/Map"}, 1, new Object[]{"java/lang/Throwable"}));
            clr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            clr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            clr.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            clr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            clr.instructions.add(new InsnNode(Opcodes.ATHROW));
            cn.methods.add(clr);
            changed = true;
        }

        // 4.4b oalgo$snapshotTickers: return List.of() when TICKERS.isEmpty()
        MethodNode snap = findMethod(cn, "oalgo$snapshotTickers", "()Ljava/util/List;");
        if (snap != null && !hasMethodCall(snap, "java/util/List", "of", "()Ljava/util/List;")) {
            snap.instructions.clear();
            snap.tryCatchBlocks.clear();
            snap.localVariables = null;

            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchH = new LabelNode();
            LabelNode notEmpty = new LabelNode();
            snap.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchH, null));

            snap.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "TICKERS", "Ljava/util/Map;"));
            snap.instructions.add(new InsnNode(Opcodes.DUP));
            snap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
            snap.instructions.add(new InsnNode(Opcodes.MONITORENTER));
            snap.instructions.add(tryStart);
            snap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            snap.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            snap.instructions.add(new JumpInsnNode(Opcodes.IFEQ, notEmpty));
            snap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            snap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            snap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            snap.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            snap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            snap.instructions.add(new InsnNode(Opcodes.ARETURN));

            snap.instructions.add(notEmpty);
            snap.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/Map"}, 0, new Object[0]));
            snap.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            snap.instructions.add(new InsnNode(Opcodes.DUP));
            snap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            snap.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            snap.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
            snap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            snap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            snap.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            snap.instructions.add(tryEnd);
            snap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            snap.instructions.add(new InsnNode(Opcodes.ARETURN));

            snap.instructions.add(catchH);
            snap.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/Map"}, 1, new Object[]{"java/lang/Throwable"}));
            snap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            snap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            snap.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            snap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            snap.instructions.add(new InsnNode(Opcodes.ATHROW));
            changed = true;
        }

        // 4.4c onServerLevelTick: zero-alloc fast exit when both blockEntityEntries and pendingEntries are empty
        MethodNode lt = requireMethod(cn, "onServerLevelTick", "(L" + SERVER_LEVEL + ";)V");
        MethodNode ltWrap = wrapMethod(cn, lt, "oalgo$onServerLevelTickImpl");
        if (ltWrap != null) {
            LabelNode slow = new LabelNode();
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchH = new LabelNode();
            ltWrap.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchH, null));

            Object[] locals = initialLocals(cn, ltWrap);
            // if (!this.blockEntityEntries.isEmpty()) goto slow;
            ltWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ltWrap.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockEntityEntries", "Ljava/util/Map;"));
            ltWrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            ltWrap.instructions.add(new JumpInsnNode(Opcodes.IFEQ, slow));

            // synchronized (this.pendingEntries) { if (this.pendingEntries.isEmpty()) return; }
            ltWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ltWrap.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pendingEntries", "Ljava/util/Map;"));
            ltWrap.instructions.add(new InsnNode(Opcodes.DUP));
            ltWrap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            ltWrap.instructions.add(new InsnNode(Opcodes.MONITORENTER));
            ltWrap.instructions.add(tryStart);
            ltWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ltWrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            LabelNode notPendingEmpty = new LabelNode();
            ltWrap.instructions.add(new JumpInsnNode(Opcodes.IFEQ, notPendingEmpty));
            ltWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ltWrap.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            ltWrap.instructions.add(new InsnNode(Opcodes.RETURN));

            ltWrap.instructions.add(notPendingEmpty);
            ltWrap.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, SERVER_LEVEL, "java/util/Map"}, 0, new Object[0]));
            ltWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ltWrap.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            ltWrap.instructions.add(tryEnd);
            ltWrap.instructions.add(new JumpInsnNode(Opcodes.GOTO, slow));

            ltWrap.instructions.add(catchH);
            ltWrap.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, SERVER_LEVEL, "java/util/Map"}, 1, new Object[]{"java/lang/Throwable"}));
            ltWrap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            ltWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ltWrap.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            ltWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            ltWrap.instructions.add(new InsnNode(Opcodes.ATHROW));

            ltWrap.instructions.add(slow);
            ltWrap.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
            emitDelegateCall(cn, ltWrap, "oalgo$onServerLevelTickImpl");
            changed = true;
        }
        return changed;
    }

    // 4.5 HandleChunk: also call BlockEntityTicker.oalgo$clearTickers() on server start/stop
    private static boolean patchLootrHandleChunk(ClassNode cn) {
        boolean changed = false;
        String ticker = "noobanidus/mods/lootr/common/block/entity/BlockEntityTicker";
        for (String[] spec : new String[][]{
            {"onServerStarted", "(Lnet/neoforged/neoforge/event/server/ServerAboutToStartEvent;)V"},
            {"onServerStopped", "(Lnet/neoforged/neoforge/event/server/ServerStoppedEvent;)V"},
        }) {
            MethodNode mn = requireMethod(cn, spec[0], spec[1]);
            if (!hasMethodCall(mn, ticker, "oalgo$clearTickers", "()V")) {
                mn.instructions.clear();
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "noobanidus/mods/lootr/common/chunk/LoadedChunks", "clear", "()V", false));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ticker, "oalgo$clearTickers", "()V", false));
                mn.instructions.add(new InsnNode(Opcodes.RETURN));
                changed = true;
            }
        }
        return changed;
    }
}
"""


def collect_target_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in SLICE2_JARS:
                cand = p / name
                if cand.is_file():
                    rp = cand.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        found.append(cand)
        elif p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(p)
        else:
            print(f"ERROR: path not found: {p}", file=sys.stderr)
            sys.exit(2)
    if not found:
        print("ERROR: no Slice 2 target JARs found in arguments.", file=sys.stderr)
        sys.exit(2)
    return found


def main() -> int:
    parser = argparse.ArgumentParser(
        description="OalgoCraft MC 26.4 Slice 2 (Sable/Veil, Compact Machines, Lootr) ASM patcher."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check if patches are already applied (read-only)")
    mode.add_argument("--apply", action="store_true", help="Apply patches in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("targets", nargs="+", help="One or more JAR files or a mods directory")
    args = parser.parse_args()

    jars = collect_target_jars(args.targets)
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar2_") as td:
        tdir = Path(td)
        src = tdir / "PatchS50Jar2.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)
        cmd = [java, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "PatchS50Jar2", "apply" if args.apply else "check"]
        cmd.extend(str(j) for j in jars)
        proc = subprocess.run(cmd)
        if proc.returncode != 0:
            return proc.returncode

    if args.apply:
        for j in jars:
            verify_zip_integrity(j)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
