#!/usr/bin/env python3
"""Swarm Run 11 (MC 26.4) worldgen bounds patcher & verifier (N19).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves ZipEntry STORED + CRC32 + size on nested .jar and originally-STORED entries,
and atomically replaces jars with cleanup of temporary files.

Root causes fixed (204x non-fatal DevUtil ERROR: "Detected unsafe terrain read during worldgen"):
  1. `Yungs-Suite-26.4.jar` — `yungsbridges:bridge_list` (197x, distance 2, write radius 1):
     - `BridgePlacement.modify` scans bridge spans of length 15..31 starting at any offset 0..15
       in the center chunk, probing `pos2` up to offset 47 (distance 2 chunk) via
       `PlacementContext.getBlockState` (5 calls) and `PlacementContext.getHeight` (4 calls).
       In MC 26.4 `WorldGenRegion` flags reads outside `writeRadius = 1` via
       `warnIfReadOutsideWriteZone` (and `setBlock` already rejects writes there).
       Fix: route `PlacementContext.getBlockState` -> `oalgo$safeGetBlockState` (returns
       `Blocks.AIR.defaultBlockState()` outside `isWithinWriteZone`, failing `canOcclude()` /
       `liquid()`) and `PlacementContext.getHeight` -> `oalgo$safeGetHeight` (returns
       `Integer.MAX_VALUE` outside `isWithinWriteZone`, failing `height <= seaLevel + 1`),
       cleanly skipping candidate bridges whose support crosses out of the write zone instead
       of triggering unsafe reads or truncated bridges.
     - `AbstractTemplateFeature.createTemplateWithPlacement`: clamp null
       `StructurePlaceSettings.boundingBox` to the `WorldGenRegion` write zone (probed via
       `isWithinWriteZone` around `getCenter()`) so both `StructureTemplate.placeInWorld` and
       `StructureTemplate.filterBlocks` (used by all 11 processors) stay inside the write zone.
     - `FenceBiomeProcessor.processTemplate`: guard its 9 `WorldGenLevel.getBlockState` and
       4 `WorldGenLevel.setBlock` neighbor checks against `isWithinWriteZone` so a fence sitting
       on the write-zone edge cannot probe or mutate an adjacent distance-2 chunk.
     - `ITemplateFeatureProcessor.generatePillarDown`: early-return when `pos` is outside
       `isWithinWriteZone` (the method only descends vertically along the same x/z column).
  2. `Quark-Suite-26.4.jar` — `org.violetmoon.zeta.world.DeferredFeature` (7x, distance 3,
     write radius 1; also prevents future distance 2..6 reads from Quark Corundum/Permafrost):
     - `MultiChunkFeatureGenerator.generateChunk` calls `getSourcesInChunk` for every chunk
       within `ceil(getFeatureRadius() / 16.0)` (e.g. Corundum radius 44 -> 3, Permafrost
       radius 94 -> 6). Quark's `UndergroundStyleGenerator.getSourcesInChunk` calls
       `world.getHeight(Heightmap.Types.WORLD_SURFACE_WG, x, z)` on those distant chunks.
       (Its biome lookup already uses `getUncachedBiome`, which is pure noise and does not read
       chunks.)
     - Fix (without globally suppressing `DevUtil` and without slicing multi-chunk caves flat at
       the 3x3 chunk boundary):
       * `MultiChunkFeatureGenerator`: add `public static final ThreadLocal<ChunkGenerator>
         OALGO$ACTIVE_GEN` and wrap the `getSourcesInChunk` call via
         `oalgo$getSourcesInChunkSafe` — only activating the thread-local `ChunkGenerator` when
         `!world.isWithinWriteZone(chunkPos)` and always restoring/removing it in `finally`.
       * Add `org/violetmoon/zeta/mixin/mixins/OalgoWorldGenRegionMixin` (registered in
         `zeta.mixins.json`): `@Inject(HEAD, cancellable = true)` on `WorldGenRegion.getHeight`,
         `getBlockState`, and `getFluidState`. When `OALGO$ACTIVE_GEN.get()` is non-null on the
         current worker thread and the target `(x, z)` / `pos` is outside `isWithinWriteZone`:
         - `getHeight` delegates to `ChunkGenerator.getFirstFreeHeight(x, z, type, world,
           world.getLevel().getChunkSource().randomState())` (pure noise, zero chunk reads).
         - `getBlockState` returns `Blocks.AIR.defaultBlockState()`.
         - `getFluidState` returns `Fluids.EMPTY.defaultFluidState()`.
         All other callers (`OALGO$ACTIVE_GEN.get() == null`) and all in-zone reads are untouched.

Target jars (2 ONLY):
  - `Yungs-Suite-26.4.jar` (4 modified classes)
  - `Quark-Suite-26.4.jar` (1 modified class + 1 added mixin class + `zeta.mixins.json`)

Usage:
    python port/tools/patch_swarm_run11_worldgen_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_run11_worldgen_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

YUNGS_JAR = "Yungs-Suite-26.4.jar"
ZETA_JAR = "Quark-Suite-26.4.jar"

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.regex.*;
import java.util.zip.*;

public final class SwarmRun11WorldgenPatcher {
    private static final String WGR = "net/minecraft/server/level/WorldGenRegion";
    private static final String WGL = "net/minecraft/world/level/WorldGenLevel";
    private static final String PC = "net/minecraft/world/level/levelgen/placement/PlacementContext";
    private static final String BP = "net/minecraft/core/BlockPos";
    private static final String CP = "net/minecraft/world/level/ChunkPos";
    private static final String BB = "net/minecraft/world/level/levelgen/structure/BoundingBox";
    private static final String SPS = "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings";
    private static final String HMT = "net/minecraft/world/level/levelgen/Heightmap$Types";
    private static final String HM = "net/minecraft/world/level/levelgen/Heightmap";
    private static final String BS = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLK = "net/minecraft/world/level/block/Block";
    private static final String BLKS = "net/minecraft/world/level/block/Blocks";
    private static final String FS = "net/minecraft/world/level/material/FluidState";
    private static final String FLD = "net/minecraft/world/level/material/Fluid";
    private static final String FLDS = "net/minecraft/world/level/material/Fluids";
    private static final String CG = "net/minecraft/world/level/chunk/ChunkGenerator";
    private static final String SL = "net/minecraft/server/level/ServerLevel";
    private static final String SCC = "net/minecraft/server/level/ServerChunkCache";
    private static final String LHA = "net/minecraft/world/level/LevelHeightAccessor";
    private static final String RS = "net/minecraft/world/level/levelgen/RandomState";
    private static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";

    private static final String YB_BRIDGE_PLACEMENT =
            "com/yungnickyoung/minecraft/yungsbridges/world/placement/BridgePlacement";
    private static final String YB_ABSTRACT_TEMPLATE =
            "com/yungnickyoung/minecraft/yungsbridges/world/feature/AbstractTemplateFeature";
    private static final String YB_FENCE_PROC =
            "com/yungnickyoung/minecraft/yungsbridges/world/processor/FenceBiomeProcessor";
    private static final String YB_ITF_PROC =
            "com/yungnickyoung/minecraft/yungsbridges/world/processor/ITemplateFeatureProcessor";

    private static final String ZETA_MCFG =
            "org/violetmoon/zeta/world/generator/multichunk/MultiChunkFeatureGenerator";
    private static final String ZETA_MIXIN_CLS =
            "org/violetmoon/zeta/mixin/mixins/OalgoWorldGenRegionMixin";
    private static final String ZETA_MIXIN_SIMPLE = "OalgoWorldGenRegionMixin";
    private static final String ZETA_MIXINS_JSON = "zeta.mixins.json";

    private static final long FIXED_ENTRY_TIME_MS = 1704067200000L; // 2024-01-01T00:00:00Z

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: SwarmRun11WorldgenPatcher <apply|check> <yungs_jar> <zeta_jar>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
        }
        Path yungsJar = Paths.get(args[1]);
        Path zetaJar = Paths.get(args[2]);

        boolean pending = false;
        pending |= processYungs(yungsJar, apply);
        pending |= processZeta(zetaJar, apply);
        System.exit((!apply && pending) ? 1 : 0);
    }

    private static boolean processYungs(Path jarPath, boolean apply) throws Exception {
        Map<String, byte[]> updates = new LinkedHashMap<>();
        List<String> notes = new ArrayList<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            patchClassEntry(zf, YB_BRIDGE_PLACEMENT + ".class", SwarmRun11WorldgenPatcher::patchBridgePlacement, updates, notes);
            patchClassEntry(zf, YB_ABSTRACT_TEMPLATE + ".class", SwarmRun11WorldgenPatcher::patchAbstractTemplate, updates, notes);
            patchClassEntry(zf, YB_FENCE_PROC + ".class", SwarmRun11WorldgenPatcher::patchFenceProcessor, updates, notes);
            patchClassEntry(zf, YB_ITF_PROC + ".class", SwarmRun11WorldgenPatcher::patchITemplateProcessor, updates, notes);
        }
        return finishJar(jarPath, updates, notes, apply);
    }

    private static boolean processZeta(Path jarPath, boolean apply) throws Exception {
        Map<String, byte[]> updates = new LinkedHashMap<>();
        List<String> notes = new ArrayList<>();
        byte[] expectedMixin = buildOalgoWorldGenRegionMixin();
        verifyClassBytes(expectedMixin, ZETA_MIXIN_CLS);
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            patchClassEntry(zf, ZETA_MCFG + ".class", SwarmRun11WorldgenPatcher::patchMultiChunkGen, updates, notes);

            String mixinEntry = ZETA_MIXIN_CLS + ".class";
            ZipEntry existingMixin = zf.getEntry(mixinEntry);
            if (existingMixin == null) {
                updates.put(mixinEntry, expectedMixin);
                notes.add(mixinEntry + ": add (" + expectedMixin.length + " B)");
            } else {
                byte[] cur = readAll(zf, existingMixin);
                if (!Arrays.equals(cur, expectedMixin)) {
                    updates.put(mixinEntry, expectedMixin);
                    notes.add(mixinEntry + ": update (" + expectedMixin.length + " B)");
                }
            }

            ZipEntry jsonEntry = zf.getEntry(ZETA_MIXINS_JSON);
            if (jsonEntry == null) {
                throw new IllegalStateException("Missing " + ZETA_MIXINS_JSON + " in " + jarPath.getFileName());
            }
            byte[] jsonRaw = readAll(zf, jsonEntry);
            String jsonText = new String(jsonRaw, StandardCharsets.UTF_8);
            String patchedJson = patchZetaMixinsJson(jsonText);
            if (!patchedJson.equals(jsonText)) {
                updates.put(ZETA_MIXINS_JSON, patchedJson.getBytes(StandardCharsets.UTF_8));
                notes.add(ZETA_MIXINS_JSON + ": register " + ZETA_MIXIN_SIMPLE);
            }
        }
        return finishJar(jarPath, updates, notes, apply);
    }

    private static boolean finishJar(Path jarPath, Map<String, byte[]> updates, List<String> notes, boolean apply) throws Exception {
        String label = jarPath.getFileName().toString();
        if (updates.isEmpty()) {
            System.out.println("[OK] " + label + ": up to date");
            return false;
        }
        for (String n : notes) {
            System.out.println("[" + (apply ? "PATCH" : "PENDING") + "] " + label + " :: " + n);
        }
        if (apply) {
            rewriteJar(jarPath, updates);
        }
        return true;
    }

    @FunctionalInterface
    private interface ClassPatcher {
        String patch(ClassNode cn);
    }

    private static void patchClassEntry(
            ZipFile zf,
            String entryName,
            ClassPatcher patcher,
            Map<String, byte[]> updates,
            List<String> notes
    ) throws Exception {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            throw new IllegalStateException("Missing entry: " + entryName);
        }
        byte[] raw = readAll(zf, ze);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        String detail = patcher.patch(cn);
        if (detail != null) {
            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClassBytes(out, cn.name);
            updates.put(entryName, out);
            notes.add(entryName + ": " + detail);
        }
    }

    private static void verifyClassBytes(byte[] bytes, String name) {
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        try {
            ClassReader cr = new ClassReader(bytes);
            CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
            cr.accept(cca, 0);
        } catch (Throwable t) {
            t.printStackTrace(pw);
            throw new IllegalStateException("CheckClassAdapter failed for " + name + ":\n" + sw, t);
        }
    }

    // -------------------------------------------------------------------------
    // 1a. BridgePlacement
    // -------------------------------------------------------------------------
    private static String patchBridgePlacement(ClassNode cn) {
        String safeBsDesc = "(L" + PC + ";L" + BP + ";)L" + BS + ";";
        String safeHtDesc = "(L" + PC + ";L" + HMT + ";II)I";
        String origBsDesc = "(L" + BP + ";)L" + BS + ";";
        String origHtDesc = "(L" + HMT + ";II)I";

        boolean hasBsHelper = hasMethod(cn, "oalgo$safeGetBlockState", safeBsDesc);
        boolean hasHtHelper = hasMethod(cn, "oalgo$safeGetHeight", safeHtDesc);
        int bsRewritten = 0;
        int htRewritten = 0;
        int bsAlready = 0;
        int htAlready = 0;

        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("oalgo$")) {
                continue;
            }
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL && insn instanceof MethodInsnNode min) {
                    if (PC.equals(min.owner) && "getBlockState".equals(min.name) && origBsDesc.equals(min.desc)) {
                        mn.instructions.set(min, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, YB_BRIDGE_PLACEMENT, "oalgo$safeGetBlockState", safeBsDesc, false));
                        bsRewritten++;
                    } else if (PC.equals(min.owner) && "getHeight".equals(min.name) && origHtDesc.equals(min.desc)) {
                        mn.instructions.set(min, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, YB_BRIDGE_PLACEMENT, "oalgo$safeGetHeight", safeHtDesc, false));
                        htRewritten++;
                    }
                } else if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode min) {
                    if (YB_BRIDGE_PLACEMENT.equals(min.owner) && "oalgo$safeGetBlockState".equals(min.name)) {
                        bsAlready++;
                    } else if (YB_BRIDGE_PLACEMENT.equals(min.owner) && "oalgo$safeGetHeight".equals(min.name)) {
                        htAlready++;
                    }
                }
            }
        }

        if (bsRewritten + bsAlready == 0 || htRewritten + htAlready == 0) {
            throw new IllegalStateException("Unexpected BridgePlacement calls: bs=" + (bsRewritten + bsAlready)
                    + ", ht=" + (htRewritten + htAlready));
        }

        boolean changed = bsRewritten > 0 || htRewritten > 0;
        if (!hasBsHelper) {
            cn.methods.add(buildBridgeSafeGetBlockState(safeBsDesc));
            changed = true;
        }
        if (!hasHtHelper) {
            cn.methods.add(buildBridgeSafeGetHeight(safeHtDesc));
            changed = true;
        }
        if (!changed) {
            return null;
        }
        return "rewrote getBlockState=" + bsRewritten + ", getHeight=" + htRewritten;
    }

    private static MethodNode buildBridgeSafeGetBlockState(String desc) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$safeGetBlockState", desc, null, null);
        LabelNode lCall = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PC, "level", "()L" + WGL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCall));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCall));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLKS, "AIR", "L" + BLK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLK, "defaultBlockState", "()L" + BS + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCall);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{PC, BP}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PC, "getBlockState", "(L" + BP + ";)L" + BS + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 3;
        return mn;
    }

    private static MethodNode buildBridgeSafeGetHeight(String desc) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$safeGetHeight", desc, null, null);
        LabelNode lCall = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PC, "level", "()L" + WGL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCall));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
        il.add(new TypeInsnNode(Opcodes.NEW, BP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BP, "<init>", "(III)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCall));
        il.add(new LdcInsnNode(Integer.valueOf(Integer.MAX_VALUE)));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lCall);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{PC, HMT, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PC, "getHeight", "(L" + HMT + ";II)I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 6;
        mn.maxLocals = 5;
        return mn;
    }

    // -------------------------------------------------------------------------
    // 1b. AbstractTemplateFeature
    // -------------------------------------------------------------------------
    private static String patchAbstractTemplate(ClassNode cn) {
        String targetDesc = "(Lnet/minecraft/resources/Identifier;L" + WGL
                + ";Lnet/minecraft/util/RandomSource;L" + BP + ";L" + SPS
                + ";)Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate;";
        String helperDesc = "(L" + WGL + ";L" + SPS + ";)V";

        MethodNode target = findMethod(cn, "createTemplateWithPlacement", targetDesc);
        if (target == null) {
            throw new IllegalStateException("Missing AbstractTemplateFeature.createTemplateWithPlacement");
        }
        boolean hasCall = containsInvoke(target, Opcodes.INVOKESTATIC, YB_ABSTRACT_TEMPLATE, "oalgo$clampSettings", helperDesc);
        boolean hasHelper = hasMethod(cn, "oalgo$clampSettings", helperDesc);
        if (hasCall && hasHelper) {
            return null;
        }
        if (!hasCall) {
            AbstractInsnNode first = firstRealInsn(target.instructions);
            InsnList inject = new InsnList();
            inject.add(new VarInsnNode(Opcodes.ALOAD, 2));
            inject.add(new VarInsnNode(Opcodes.ALOAD, 5));
            inject.add(new MethodInsnNode(Opcodes.INVOKESTATIC, YB_ABSTRACT_TEMPLATE, "oalgo$clampSettings", helperDesc, false));
            target.instructions.insertBefore(first, inject);
        }
        if (!hasHelper) {
            cn.methods.add(buildClampSettings(helperDesc));
        }
        return "clamped StructurePlaceSettings boundingBox to write zone";
    }

    private static MethodNode buildClampSettings(String desc) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$clampSettings", desc, null, null);
        LabelNode lRet = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lAfter = new LabelNode();
        InsnList il = mn.instructions;

        // if (settings == null || settings.getBoundingBox() != null || !(level instanceof WorldGenRegion)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPS, "getBoundingBox", "()L" + BB + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // WorldGenRegion wgr = (WorldGenRegion) level;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // ChunkPos c = wgr.getCenter(); int cx = c.x(); int cz = c.z(); int r = 0;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "getCenter", "()L" + CP + ";", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CP, "x", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CP, "z", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        Object[] loopLocals = new Object[]{WGL, SPS, WGR, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfter));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.NEW, BP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BP, "<init>", "(III)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfter));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lAfter);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "getMinY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, BB));
        il.add(new InsnNode(Opcodes.DUP));
        // minX = (cx - r) << 4
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        // minY
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        // minZ = (cz - r) << 4
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        // maxX = ((cx + r) << 4) + 15
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        il.add(new InsnNode(Opcodes.IADD));
        // maxY = minY + wgr.getHeight() - 1
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "getHeight", "()I", false));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        // maxZ = ((cz + r) << 4) + 15
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BB, "<init>", "(IIIIII)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPS, "setBoundingBox", "(L" + BB + ";)L" + SPS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{WGL, SPS}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 10;
        mn.maxLocals = 7;
        return mn;
    }

    // -------------------------------------------------------------------------
    // 1c. FenceBiomeProcessor
    // -------------------------------------------------------------------------
    private static String patchFenceProcessor(ClassNode cn) {
        String safeBsDesc = "(L" + WGL + ";L" + BP + ";)L" + BS + ";";
        String safeSetDesc = "(L" + WGL + ";L" + BP + ";L" + BS + ";I)Z";
        String origBsDesc = "(L" + BP + ";)L" + BS + ";";
        String origSetDesc = "(L" + BP + ";L" + BS + ";I)Z";

        boolean hasBsHelper = hasMethod(cn, "oalgo$safeGetBlockState", safeBsDesc);
        boolean hasSetHelper = hasMethod(cn, "oalgo$safeSetBlock", safeSetDesc);
        int bsRewritten = 0;
        int setRewritten = 0;
        int bsAlready = 0;
        int setAlready = 0;

        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("oalgo$")) {
                continue;
            }
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.INVOKEINTERFACE && insn instanceof MethodInsnNode min) {
                    if (WGL.equals(min.owner) && "getBlockState".equals(min.name) && origBsDesc.equals(min.desc)) {
                        mn.instructions.set(min, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, YB_FENCE_PROC, "oalgo$safeGetBlockState", safeBsDesc, false));
                        bsRewritten++;
                    } else if (WGL.equals(min.owner) && "setBlock".equals(min.name) && origSetDesc.equals(min.desc)) {
                        mn.instructions.set(min, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, YB_FENCE_PROC, "oalgo$safeSetBlock", safeSetDesc, false));
                        setRewritten++;
                    }
                } else if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode min) {
                    if (YB_FENCE_PROC.equals(min.owner) && "oalgo$safeGetBlockState".equals(min.name)) {
                        bsAlready++;
                    } else if (YB_FENCE_PROC.equals(min.owner) && "oalgo$safeSetBlock".equals(min.name)) {
                        setAlready++;
                    }
                }
            }
        }

        if (bsRewritten + bsAlready == 0 || setRewritten + setAlready == 0) {
            throw new IllegalStateException("Unexpected FenceBiomeProcessor calls: bs=" + (bsRewritten + bsAlready)
                    + ", set=" + (setRewritten + setAlready));
        }

        boolean changed = bsRewritten > 0 || setRewritten > 0;
        if (!hasBsHelper) {
            cn.methods.add(buildWglSafeGetBlockState(safeBsDesc));
            changed = true;
        }
        if (!hasSetHelper) {
            cn.methods.add(buildWglSafeSetBlock(safeSetDesc));
            changed = true;
        }
        if (!changed) {
            return null;
        }
        return "rewrote getBlockState=" + bsRewritten + ", setBlock=" + setRewritten;
    }

    private static MethodNode buildWglSafeGetBlockState(String desc) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$safeGetBlockState", desc, null, null);
        LabelNode lCall = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCall));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCall));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLKS, "AIR", "L" + BLK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLK, "defaultBlockState", "()L" + BS + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCall);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{WGL, BP}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "getBlockState", "(L" + BP + ";)L" + BS + ";", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 2;
        return mn;
    }

    private static MethodNode buildWglSafeSetBlock(String desc) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$safeSetBlock", desc, null, null);
        LabelNode lCall = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCall));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCall));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lCall);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{WGL, BP, BS, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "setBlock", "(L" + BP + ";L" + BS + ";I)Z", true));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 4;
        mn.maxLocals = 4;
        return mn;
    }

    // -------------------------------------------------------------------------
    // 1d. ITemplateFeatureProcessor (interface)
    // -------------------------------------------------------------------------
    private static String patchITemplateProcessor(ClassNode cn) {
        String targetDesc = "(L" + WGL + ";L" + BP + ";Ljava/util/function/Supplier;Ljava/util/function/Supplier;)V";
        String helperDesc = "(L" + WGL + ";L" + BP + ";)Z";
        MethodNode target = findMethod(cn, "generatePillarDown", targetDesc);
        if (target == null) {
            throw new IllegalStateException("Missing ITemplateFeatureProcessor.generatePillarDown");
        }
        boolean hasCall = containsInvoke(target, Opcodes.INVOKESTATIC, YB_ITF_PROC, "oalgo$isOutsideWriteZone", helperDesc);
        boolean hasHelper = hasMethod(cn, "oalgo$isOutsideWriteZone", helperDesc);
        if (hasCall && hasHelper) {
            return null;
        }
        if (!hasCall) {
            AbstractInsnNode first = firstRealInsn(target.instructions);
            LabelNode lOk = new LabelNode();
            InsnList inject = new InsnList();
            inject.add(new VarInsnNode(Opcodes.ALOAD, 1));
            inject.add(new VarInsnNode(Opcodes.ALOAD, 2));
            inject.add(new MethodInsnNode(Opcodes.INVOKESTATIC, YB_ITF_PROC, "oalgo$isOutsideWriteZone", helperDesc, true));
            inject.add(new JumpInsnNode(Opcodes.IFEQ, lOk));
            inject.add(new InsnNode(Opcodes.RETURN));
            inject.add(lOk);
            inject.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            target.instructions.insertBefore(first, inject);
        }
        if (!hasHelper) {
            MethodNode mn = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$isOutsideWriteZone", helperDesc, null, null);
            LabelNode lFalse = new LabelNode();
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{WGL, BP}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            mn.maxStack = 2;
            mn.maxLocals = 2;
            cn.methods.add(mn);
        }
        return "guarded generatePillarDown entry with isWithinWriteZone";
    }

    // -------------------------------------------------------------------------
    // 2a. Zeta MultiChunkFeatureGenerator
    // -------------------------------------------------------------------------
    private static String patchMultiChunkGen(ClassNode cn) {
        String fieldName = "OALGO$ACTIVE_GEN";
        String fieldDesc = "Ljava/lang/ThreadLocal;";
        String fieldSig = "Ljava/lang/ThreadLocal<L" + CG + ";>;";

        String origSourcesDesc = "(L" + WGR + ";Ljava/util/Random;L" + CG + ";L" + BP + ";)[L" + BP + ";";
        String safeSourcesDesc = "(L" + ZETA_MCFG + ";L" + WGR + ";Ljava/util/Random;L" + CG + ";L" + BP + ";)[L" + BP + ";";
        String heightHelperDesc = "(L" + WGR + ";L" + HMT + ";II)Ljava/lang/Integer;";
        String blockedHelperDesc = "(L" + WGR + ";L" + BP + ";)Z";

        boolean changed = false;

        boolean hasField = false;
        for (FieldNode fn : cn.fields) {
            if (fieldName.equals(fn.name) && fieldDesc.equals(fn.desc)) {
                hasField = true;
                break;
            }
        }
        if (!hasField) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    fieldName, fieldDesc, fieldSig, null));
            changed = true;
        }

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
            clinit.instructions.add(new InsnNode(Opcodes.DUP));
            clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, ZETA_MCFG, fieldName, fieldDesc));
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            clinit.maxStack = 2;
            clinit.maxLocals = 0;
            cn.methods.add(clinit);
            changed = true;
        } else {
            boolean initPresent = false;
            for (AbstractInsnNode insn : clinit.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.PUTSTATIC && insn instanceof FieldInsnNode fin
                        && ZETA_MCFG.equals(fin.owner) && fieldName.equals(fin.name)) {
                    initPresent = true;
                    break;
                }
            }
            if (!initPresent) {
                AbstractInsnNode first = firstRealInsn(clinit.instructions);
                InsnList inject = new InsnList();
                inject.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
                inject.add(new InsnNode(Opcodes.DUP));
                inject.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
                inject.add(new FieldInsnNode(Opcodes.PUTSTATIC, ZETA_MCFG, fieldName, fieldDesc));
                clinit.instructions.insertBefore(first, inject);
                changed = true;
            }
        }

        String genDesc = "(L" + WGR + ";L" + CG + ";Lnet/minecraft/util/RandomSource;L" + BP + ";)V";
        MethodNode genChunk = findMethod(cn, "generateChunk", genDesc);
        if (genChunk == null) {
            throw new IllegalStateException("Missing MultiChunkFeatureGenerator.generateChunk");
        }
        int rewritten = 0;
        int already = 0;
        for (AbstractInsnNode insn : genChunk.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL && insn instanceof MethodInsnNode min
                    && ZETA_MCFG.equals(min.owner) && "getSourcesInChunk".equals(min.name)
                    && origSourcesDesc.equals(min.desc)) {
                genChunk.instructions.set(min, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, ZETA_MCFG, "oalgo$getSourcesInChunkSafe", safeSourcesDesc, false));
                rewritten++;
            } else if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode min
                    && ZETA_MCFG.equals(min.owner) && "oalgo$getSourcesInChunkSafe".equals(min.name)
                    && safeSourcesDesc.equals(min.desc)) {
                already++;
            }
        }
        if (rewritten + already != 1) {
            throw new IllegalStateException("Unexpected getSourcesInChunk call count: " + (rewritten + already));
        }
        if (rewritten > 0) {
            changed = true;
        }

        if (!hasMethod(cn, "oalgo$getSourcesInChunkSafe", safeSourcesDesc)) {
            cn.methods.add(buildGetSourcesInChunkSafe(safeSourcesDesc, origSourcesDesc, fieldName, fieldDesc));
            changed = true;
        }
        if (!hasMethod(cn, "oalgo$safeExternalHeight", heightHelperDesc)) {
            cn.methods.add(buildSafeExternalHeight(heightHelperDesc, fieldName, fieldDesc));
            changed = true;
        }
        if (!hasMethod(cn, "oalgo$isExternalBlocked", blockedHelperDesc)) {
            cn.methods.add(buildIsExternalBlocked(blockedHelperDesc, fieldName, fieldDesc));
            changed = true;
        }

        if (!changed) {
            return null;
        }
        return "added OALGO$ACTIVE_GEN ThreadLocal + wrapped getSourcesInChunk (" + rewritten + ")";
    }

    private static MethodNode buildGetSourcesInChunkSafe(
            String desc, String origDesc, String fieldName, String fieldDesc) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$getSourcesInChunkSafe", desc, null, null);
        LabelNode lTry = new LabelNode();
        LabelNode lEndTry = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lOkRestore = new LabelNode();
        LabelNode lOkRet = new LabelNode();
        LabelNode lExRestore = new LabelNode();
        LabelNode lExThrow = new LabelNode();
        LabelNode lDirect = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEndTry, lCatch, null));

        String bpArr = "[L" + BP + ";";
        Object[] baseLocals = new Object[]{ZETA_MCFG, WGR, "java/util/Random", CG, BP};
        Object[] prevLocals = new Object[]{ZETA_MCFG, WGR, "java/util/Random", CG, BP, "java/lang/Object"};
        Object[] okLocals = new Object[]{ZETA_MCFG, WGR, "java/util/Random", CG, BP, "java/lang/Object", bpArr};
        Object[] exLocals = new Object[]{ZETA_MCFG, WGR, "java/util/Random", CG, BP, "java/lang/Object", "java/lang/Throwable"};

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDirect));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDirect));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ZETA_MCFG, fieldName, fieldDesc));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ZETA_MCFG, fieldName, fieldDesc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));

        il.add(lTry);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ZETA_MCFG, "getSourcesInChunk", origDesc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(lEndTry);

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOkRestore));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ZETA_MCFG, fieldName, fieldDesc));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lOkRet));
        il.add(lOkRestore);
        il.add(new FrameNode(Opcodes.F_FULL, okLocals.length, okLocals, 0, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ZETA_MCFG, fieldName, fieldDesc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        il.add(lOkRet);
        il.add(new FrameNode(Opcodes.F_FULL, okLocals.length, okLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, prevLocals.length, prevLocals, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lExRestore));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ZETA_MCFG, fieldName, fieldDesc));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lExThrow));
        il.add(lExRestore);
        il.add(new FrameNode(Opcodes.F_FULL, exLocals.length, exLocals, 0, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ZETA_MCFG, fieldName, fieldDesc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        il.add(lExThrow);
        il.add(new FrameNode(Opcodes.F_FULL, exLocals.length, exLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lDirect);
        il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ZETA_MCFG, "getSourcesInChunk", origDesc, false));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.maxStack = 5;
        mn.maxLocals = 7;
        return mn;
    }

    private static MethodNode buildSafeExternalHeight(String desc, String fieldName, String fieldDesc) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$safeExternalHeight", desc, null, null);
        LabelNode lNull = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ZETA_MCFG, fieldName, fieldDesc));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CG));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, BP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BP, "<init>", "(III)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "getLevel", "()L" + SL + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getChunkSource", "()L" + SCC + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCC, "randomState", "()L" + RS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CG, "getFirstFreeHeight",
                "(IIL" + HMT + ";L" + LHA + ";L" + RS + ";)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNull);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{WGR, HMT, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 6;
        mn.maxLocals = 5;
        return mn;
    }

    private static MethodNode buildIsExternalBlocked(String desc, String fieldName, String fieldDesc) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$isExternalBlocked", desc, null, null);
        LabelNode lFalse = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ZETA_MCFG, fieldName, fieldDesc));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{WGR, BP}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 2;
        mn.maxLocals = 2;
        return mn;
    }

    // -------------------------------------------------------------------------
    // 2b. OalgoWorldGenRegionMixin (generated deterministically)
    // -------------------------------------------------------------------------
    private static byte[] buildOalgoWorldGenRegionMixin() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_SUPER, ZETA_MIXIN_CLS, null, "java/lang/Object", null);
        cw.visitSource("OalgoWorldGenRegionMixin.java", null);
        cw.visitInnerClass(HMT, HM, "Types", Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_STATIC | Opcodes.ACC_ENUM);

        AnnotationVisitor mixinAv = cw.visitAnnotation("Lorg/spongepowered/asm/mixin/Mixin;", false);
        AnnotationVisitor valArr = mixinAv.visitArray("value");
        valArr.visit(null, Type.getObjectType(WGR));
        valArr.visitEnd();
        mixinAv.visitEnd();

        // Default constructor
        MethodVisitor ctor = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        ctor.visitInsn(Opcodes.RETURN);
        ctor.visitMaxs(1, 1);
        ctor.visitEnd();

        // getHeight(Heightmap.Types, int, int)I
        {
            String mDesc = "(L" + HMT + ";IIL" + CIR + ";)V";
            String mSig = "(L" + HMT + ";IIL" + CIR + "<Ljava/lang/Integer;>;)V";
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE, "oalgo$getHeight", mDesc, mSig, null);
            addInjectHeadCancellable(mv, "getHeight(L" + HMT + ";II)I");
            mv.visitCode();
            Label lEnd = new Label();
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitTypeInsn(Opcodes.CHECKCAST, WGR);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitVarInsn(Opcodes.ILOAD, 2);
            mv.visitVarInsn(Opcodes.ILOAD, 3);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, ZETA_MCFG, "oalgo$safeExternalHeight",
                    "(L" + WGR + ";L" + HMT + ";II)Ljava/lang/Integer;", false);
            mv.visitVarInsn(Opcodes.ASTORE, 5);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitJumpInsn(Opcodes.IFNULL, lEnd);
            mv.visitVarInsn(Opcodes.ALOAD, 4);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false);
            mv.visitLabel(lEnd);
            mv.visitFrame(Opcodes.F_FULL, 5,
                    new Object[]{ZETA_MIXIN_CLS, HMT, Opcodes.INTEGER, Opcodes.INTEGER, CIR}, 0, new Object[0]);
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(4, 6);
            mv.visitEnd();
        }

        // getBlockState(BlockPos)BlockState
        {
            String mDesc = "(L" + BP + ";L" + CIR + ";)V";
            String mSig = "(L" + BP + ";L" + CIR + "<L" + BS + ";>;)V";
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE, "oalgo$getBlockState", mDesc, mSig, null);
            addInjectHeadCancellable(mv, "getBlockState(L" + BP + ";)L" + BS + ";");
            mv.visitCode();
            Label lEnd = new Label();
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitTypeInsn(Opcodes.CHECKCAST, WGR);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, ZETA_MCFG, "oalgo$isExternalBlocked",
                    "(L" + WGR + ";L" + BP + ";)Z", false);
            mv.visitJumpInsn(Opcodes.IFEQ, lEnd);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitFieldInsn(Opcodes.GETSTATIC, BLKS, "AIR", "L" + BLK + ";");
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLK, "defaultBlockState", "()L" + BS + ";", false);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false);
            mv.visitLabel(lEnd);
            mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{ZETA_MIXIN_CLS, BP, CIR}, 0, new Object[0]);
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(2, 3);
            mv.visitEnd();
        }

        // getFluidState(BlockPos)FluidState
        {
            String mDesc = "(L" + BP + ";L" + CIR + ";)V";
            String mSig = "(L" + BP + ";L" + CIR + "<L" + FS + ";>;)V";
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE, "oalgo$getFluidState", mDesc, mSig, null);
            addInjectHeadCancellable(mv, "getFluidState(L" + BP + ";)L" + FS + ";");
            mv.visitCode();
            Label lEnd = new Label();
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitTypeInsn(Opcodes.CHECKCAST, WGR);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, ZETA_MCFG, "oalgo$isExternalBlocked",
                    "(L" + WGR + ";L" + BP + ";)Z", false);
            mv.visitJumpInsn(Opcodes.IFEQ, lEnd);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitFieldInsn(Opcodes.GETSTATIC, FLDS, "EMPTY", "L" + FLD + ";");
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, FLD, "defaultFluidState", "()L" + FS + ";", false);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false);
            mv.visitLabel(lEnd);
            mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{ZETA_MIXIN_CLS, BP, CIR}, 0, new Object[0]);
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(2, 3);
            mv.visitEnd();
        }

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static void addInjectHeadCancellable(MethodVisitor mv, String targetMethod) {
        AnnotationVisitor av = mv.visitAnnotation("Lorg/spongepowered/asm/mixin/injection/Inject;", true);
        AnnotationVisitor mArr = av.visitArray("method");
        mArr.visit(null, targetMethod);
        mArr.visitEnd();
        AnnotationVisitor atArr = av.visitArray("at");
        AnnotationVisitor atAv = atArr.visitAnnotation(null, "Lorg/spongepowered/asm/mixin/injection/At;");
        atAv.visit("value", "HEAD");
        atAv.visitEnd();
        atArr.visitEnd();
        av.visit("cancellable", Boolean.TRUE);
        av.visitEnd();
    }

    private static String patchZetaMixinsJson(String json) {
        Pattern p = Pattern.compile("(\"mixins\"\\s*:\\s*\\[)([^\\]]*)(\\])");
        Matcher m = p.matcher(json);
        if (!m.find()) {
            throw new IllegalStateException("Could not find \"mixins\" array in " + ZETA_MIXINS_JSON);
        }
        String body = m.group(2);
        if (body.contains("\"" + ZETA_MIXIN_SIMPLE + "\"")) {
            return json;
        }
        String eol = json.contains("\r\n") ? "\r\n" : "\n";
        int lastQuote = body.lastIndexOf('"');
        String newBody;
        if (lastQuote < 0) {
            newBody = eol + "    \"" + ZETA_MIXIN_SIMPLE + "\"" + eol + "  ";
        } else {
            newBody = body.substring(0, lastQuote + 1) + "," + eol + "    \"" + ZETA_MIXIN_SIMPLE + "\""
                    + body.substring(lastQuote + 1);
        }
        return json.substring(0, m.start(2)) + newBody + json.substring(m.end(2));
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------
    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    private static boolean containsInvoke(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == opcode && insn instanceof MethodInsnNode min
                    && owner.equals(min.owner) && name.equals(min.name) && desc.equals(min.desc)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode firstRealInsn(InsnList il) {
        for (AbstractInsnNode n = il.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                return n;
            }
        }
        throw new IllegalStateException("Empty method instruction list");
    }

    private static byte[] readAll(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze)) {
            return is.readAllBytes();
        }
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> updates) throws IOException {
        Path tmpPath = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun11wg.tmp");
        Set<String> remaining = new LinkedHashSet<>(updates.keySet());
        try {
            try (ZipFile inZip = new ZipFile(jarPath.toFile());
                 ZipOutputStream outZip = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpPath)))) {
                Enumeration<? extends ZipEntry> entries = inZip.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    byte[] replacement = updates.get(name);
                    byte[] raw;
                    ZipEntry outEntry = new ZipEntry(name);
                    if (replacement != null) {
                        raw = replacement;
                        remaining.remove(name);
                        outEntry.setTime(FIXED_ENTRY_TIME_MS);
                    } else {
                        raw = readAll(inZip, ze);
                        if (ze.getLastModifiedTime() != null) {
                            outEntry.setLastModifiedTime(ze.getLastModifiedTime());
                        }
                        if (ze.getExtra() != null) {
                            outEntry.setExtra(ze.getExtra());
                        }
                        if (ze.getComment() != null) {
                            outEntry.setComment(ze.getComment());
                        }
                    }
                    boolean keepStored = ze.isDirectory()
                            || ze.getMethod() == ZipEntry.STORED
                            || name.toLowerCase(Locale.ROOT).endsWith(".jar");
                    if (keepStored) {
                        CRC32 crc = new CRC32();
                        crc.update(raw);
                        outEntry.setMethod(ZipEntry.STORED);
                        outEntry.setSize(raw.length);
                        outEntry.setCompressedSize(raw.length);
                        outEntry.setCrc(crc.getValue());
                    } else {
                        outEntry.setMethod(ZipEntry.DEFLATED);
                    }
                    outZip.putNextEntry(outEntry);
                    if (raw.length > 0) {
                        outZip.write(raw);
                    }
                    outZip.closeEntry();
                }
                List<String> newNames = new ArrayList<>(remaining);
                Collections.sort(newNames);
                for (String name : newNames) {
                    byte[] raw = updates.get(name);
                    ZipEntry outEntry = new ZipEntry(name);
                    outEntry.setTime(FIXED_ENTRY_TIME_MS);
                    if (name.toLowerCase(Locale.ROOT).endsWith(".jar")) {
                        CRC32 crc = new CRC32();
                        crc.update(raw);
                        outEntry.setMethod(ZipEntry.STORED);
                        outEntry.setSize(raw.length);
                        outEntry.setCompressedSize(raw.length);
                        outEntry.setCrc(crc.getValue());
                    } else {
                        outEntry.setMethod(ZipEntry.DEFLATED);
                    }
                    outZip.putNextEntry(outEntry);
                    outZip.write(raw);
                    outZip.closeEntry();
                }
            }
            Files.move(tmpPath, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } catch (Throwable t) {
            Files.deleteIfExists(tmpPath);
            throw t;
        }
    }
}
"""


def _find_exe(candidates: tuple[str, ...], fallback: str) -> str:
    for c in candidates:
        if os.path.isfile(c):
            return c
    return fallback


def _find_asm_jars(asm_dir: str | None) -> list[Path]:
    roots = [Path(asm_dir)] if asm_dir else [Path(r) for r in DEFAULT_ASM_ROOTS]
    for root in roots:
        if not root.exists():
            continue
        jars = sorted(
            p for p in root.rglob("*.jar") if "-sources" not in p.name and "-javadoc" not in p.name
        )
        if jars:
            return jars
    raise FileNotFoundError(f"No OW2 ASM jars found under: {roots}")


def run_asm(mods_dir: Path, apply: bool, asm_dir: str | None) -> int:
    jars = [mods_dir / YUNGS_JAR, mods_dir / ZETA_JAR]
    for jar in jars:
        if not jar.is_file():
            print(f"ERROR: missing jar: {jar}", file=sys.stderr)
            return 2
    asm_jars = _find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = _find_exe(DEFAULT_JAVAC_CANDIDATES, "javac")
    java = _find_exe(DEFAULT_JAVA_CANDIDATES, "java")
    with tempfile.TemporaryDirectory(prefix="swarm_run11_wg_asm_") as td:
        td_path = Path(td)
        src = td_path / "SwarmRun11WorldgenPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        c_res = subprocess.run(
            [javac, "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
        )
        if c_res.returncode != 0:
            out = c_res.stdout.decode("utf-8", errors="replace")
            err = c_res.stderr.decode("utf-8", errors="replace")
            print(f"ERROR: javac failed:\n{out}{err}", file=sys.stderr)
            return 2
        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [
                java,
                "-cp",
                f"{td_path}{os.pathsep}{cp}",
                "SwarmRun11WorldgenPatcher",
                mode,
                *(str(j) for j in jars),
            ],
            capture_output=True,
        )
        out = r_res.stdout.decode("utf-8", errors="replace").strip()
        err = r_res.stderr.decode("utf-8", errors="replace").strip()
        if out:
            print(out)
        if err:
            print(err, file=sys.stderr)
        return r_res.returncode


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply or check Swarm Run 11 worldgen bounds fixes (YungsBridges + Zeta)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply Run 11 worldgen fixes in MODS_DIR.")
    mode.add_argument("--check", metavar="MODS_DIR", help="Check Run 11 worldgen fixes in MODS_DIR.")
    parser.add_argument("--asm-dir", default=None, help="Optional path to OW2 ASM jars directory.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    apply = args.apply is not None
    mods_dir = Path(args.apply if apply else args.check)
    if not mods_dir.is_dir():
        print(f"ERROR: mods directory not found: {mods_dir}", file=sys.stderr)
        return 2

    rc = run_asm(mods_dir, apply=apply, asm_dir=args.asm_dir)
    if rc == 0:
        print(f"Run11-Worldgen {'apply' if apply else 'check'}: OK (2 jars)")
    elif rc == 1 and not apply:
        print("Run11-Worldgen check: pending change(s) found")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
