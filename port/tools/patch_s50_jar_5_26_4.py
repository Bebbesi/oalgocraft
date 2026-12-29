#!/usr/bin/env python3
"""MC 26.4 / Java 25 bytecode bug-fix & hot-path optimization patcher for Power & Mekanism suites.

Deterministic, idempotent `--check` / `--apply` OW2 ASM 9.x patcher targeting:
  1. `Mekanism-Suite-26.4.jar` (10 classes + 8 Mixin JSONs):
     - `mekanism/common/tile/TileEntityBin` &
       `com/jerry/mekextras/common/tile/machine/TileEntityAdvancedElectricPump`:
       Guard `BlockCapabilityCache.getCapability()` inside try-with-resources
       `Transaction` blocks via `oalgo$s50SafeCapGet` (prevents NeoForge 26.4
       invalid-cache `IllegalStateException` server tick crashes).
     - `mekanism/common/registries/MekanismDataComponents`,
       `mekanism/tools/common/registries/ToolsDataComponents`,
       `mekanism/additions/common/item/ItemWalkieTalkie$WalkieData`:
       Switch `Cached{Boolean,Int,Long}Value.get()` -> `.getOrDefault()` in item
       tooltip appenders so early tooltip indexing before SYNCED config load
       never throws `IllegalStateException`.
     - `com/github/x3r/mekanism_turrets/common/packet/ModifyTurretTargetPayload`:
       Enforce `index` bounds (`0..3`, eliminating server-thread IAE crash),
       player reach (`isWithinBlockInteractionRange(pos, 4.0)`), and Mekanism
       block security (`IBlockSecurityUtils.INSTANCE.canAccess`) on C2S turret
       target updates.
     - `com/github/x3r/mekanism_turrets/common/block/LaserTurretBlock`:
       Mark lazy cached `SHAPE_*` static fields `volatile` for safe concurrent
       publication across parallel block init, server, and render threads.
     - `it/hurts/shatterbyte/shatterlib/module/particle/ShatterRenderManager` &
       `it/hurts/shatterbyte/shatterlib/client/particle/ParticleSystem`:
       Eliminate `WeakHashMap.containsKey` + `.get` GC race NPEs, guard
       `getUpdateFrequency() > 0` against division by zero, and avoid per-frame
       lambda allocation in `renderScreenParticles`.
     - `meranha/mekaweapons/items/ItemMagnetizer`:
       Fix signed `long` multiplication overflow in proportional share
       calculation (`maxRate * wanted / totalWanted`), lazy-cache
       `EquipmentSlot.values()`, and skip empty inventory slots before
       allocating `ItemAccess.forPlayerSlot`.
     - `mekanism/common/tile/qio/TileEntityQIORedstoneAdapter`:
       Replace per-tick `Stream.mapToLong.sum()` in fuzzy `getStored` with a
       zero-Stream loop.
     - `mekanism/common/tile/component/TileComponentEjector`:
       Replace per-tick `TransmissionType.VALUES.iterator()` allocation in
       `tickServer` with an indexed loop.
     - Update 8 outdated Mixin JSON `compatibilityLevel` declarations
       (`JAVA_17` / `JAVA_21`) to `JAVA_25`.

  2. `ExtremeReactors-Suite-26.4.jar` (3 classes + 2 lang JSONs):
     - `it/zerono/mods/extremereactors/proxy/ClientProxy`:
       Short-circuit `onItemTooltip` on `!event.getFlags().isAdvanced()` first
       and guard `Config.CLIENT.disableApiTooltips.get()` against early-boot
       `IllegalStateException`.
     - `it/zerono/mods/extremereactors/gamecontent/multiblock/common/AbstractFluidGeneratorMultiblockController`:
       Replace per-tick 6-stage Java Stream pipelines in `distributeFluidEqually`
       and `acquireFluidEqually` with zero-Stream loops.
     - `it/zerono/mods/zerocore/lib/multiblock/AbstractMultiblockController`:
       Replace `Lists.newLinkedList()` BFS queue and `List.iterator()` in
       `visitLoadedNeighboringParts` with `ArrayDeque(64)` + indexed loop.
     - `assets/bigreactors/lang/{en_us,it_it}.json`:
       Add missing `energizerchargingport_fe`, `energizerpowerport_fe`, and
       `energizerpowerport_fe_active` item/block lang keys matching registered
       `Content$Items` IDs (fixes raw translation keys).

  3. `Powah-26.4.0-alpha.jar` (10 classes):
     - `owmii/powah/network/packet/{NextEnergyConfigPacket,NextRedstoneModePacket,
       SetChannelPacket,SwitchGenModePacket}`:
       Enforce `player.isWithinBlockInteractionRange(pos, 4.0)` alongside the
       loaded-chunk guard in C2S `handleOnServer`.
     - `owmii/powah/block/cable/CableBlock`:
       Cache `getShape` 6-direction `Shapes.or()` unions in a lazy 64-entry
       `VoxelShape[64]` table (`O(1)`, zero per-call shape allocations).
     - `owmii/powah/block/energizing/EnergizingRodBlock` &
       `owmii/powah/block/energizing/EnergizingOrbBlockEntity`:
       Replace `BlockPos.betweenClosedStream().map(immutable).collect(toList())`
       and unguarded cross-chunk `getBlockEntity`/`getBlockState` calls with
       `MutableBlockPos` triple loops guarded by `level.isLoaded`.
     - `owmii/powah/client/render/tile/EnergizingRodRenderer`:
       Lazy-cache `InteractionHand.values()` and reuse local `LocalPlayer` in
       `extractRenderState`.
     - `owmii/powah/util/EnergyUtil`:
       Short-circuit `pushEnergy` immediately when `amount <= 0L` or `level == null`.
     - `owmii/powah/block/cable/CableBlockEntity`:
       Hoist `tickCount`/`maxExtract`/coordinates out of `pushEnergy`'s 6-side
       loop and lazily allocate `worldPosition.relative(side)` only on
       `BlockCapabilityCache` miss.

  4. `FluxNetworks-26.4-8.1.0-SNAPSHOT.jar` (2 classes):
     - `sonar/fluxnetworks/common/block/FluxPlugBlock` &
       `sonar/fluxnetworks/common/block/FluxPointBlock`:
       Cache `getShape` 6-direction `Shapes.or()` unions in lazy 64-entry
       `VoxelShape[64]` tables (`O(1)`, zero per-call shape allocations).

Safety invariants:
  - `ClassReader.accept(cn, 0)` (NEVER `EXPAND_FRAMES`) and
    `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (NEVER `COMPUTE_FRAMES`).
  - Explicit `F_FULL` / `F_SAME1` StackMapTable frames on every rewritten or
    synthetic helper method.
  - Enforces classfile major version <= 69 (Java 25), verifies every modified
    class with `CheckClassAdapter` + `Analyzer<BasicVerifier>`, guards against
    duplicate `(name, desc)` members, strips JAR signatures, preserves
    `ZIP_STORED` (including `META-INF/jarjar/*.jar`), and writes atomically.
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
)

TARGET_JARS = (
    "Mekanism-Suite-26.4.jar",
    "ExtremeReactors-Suite-26.4.jar",
    "Powah-26.4.0-alpha.jar",
    "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar",
)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchS50Jar5 implements Opcodes {
    private static final String MARKER = "oalgo$s50Jar5Patched";
    private static final String ISE = "java/lang/IllegalStateException";
    private static final String BCC = "net/neoforged/neoforge/capabilities/BlockCapabilityCache";
    private static final String SAFE_CAP_NAME = "oalgo$s50SafeCapGet";
    private static final String SAFE_CAP_DESC = "(L" + BCC + ";)Ljava/lang/Object;";

    private static final Set<String> MEK_MIXIN_JSONS = Set.of(
        "compactmekanismmachinesplus.mixins.json",
        "mekanism_unleashed.mixins.json",
        "mekanismaaa.mixins.json",
        "mekanismcurios.mixins.json",
        "mekanisticrouters.mixins.json",
        "mekextra.mixins.json",
        "mixins.mekanism_turrets.json",
        "shatterlib-common.mixins.json"
    );

    private static final Set<String> POWAH_PACKETS = Set.of(
        "owmii/powah/network/packet/NextEnergyConfigPacket.class",
        "owmii/powah/network/packet/NextRedstoneModePacket.class",
        "owmii/powah/network/packet/SetChannelPacket.class",
        "owmii/powah/network/packet/SwitchGenModePacket.class"
    );

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchS50Jar5 <check|apply> <jar1> [jar2 ...]");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
        }
        boolean anyPending = false;
        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            if (!Files.isRegularFile(jarPath)) {
                System.err.println("MISSING_JAR: " + jarPath);
                System.exit(2);
            }
            boolean changed = processJar(jarPath, apply);
            if (changed) anyPending = true;
        }
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    private static boolean processJar(Path jarPath, boolean apply) throws Exception {
        String jarName = jarPath.getFileName().toString();
        byte[] origBytes = Files.readAllBytes(jarPath);
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();

        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(origBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                if (entryData.containsKey(name)) {
                    throw new IllegalStateException("Duplicate entry in source JAR: " + name);
                }
                entries.add(ze);
                entryData.put(name, zis.readAllBytes());
            }
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        int patchedClasses = 0;
        int patchedJsons = 0;

        for (ZipEntry ze : entries) {
            String name = ze.getName();
            byte[] raw = entryData.get(name);
            if (jarName.equals("Mekanism-Suite-26.4.jar") && MEK_MIXIN_JSONS.contains(name)) {
                byte[] updated = patchMixinCompatJson(raw);
                if (updated != null) {
                    patchedJsons++;
                    replacements.put(name, updated);
                }
                continue;
            }
            if (jarName.equals("ExtremeReactors-Suite-26.4.jar")
                    && (name.equals("assets/bigreactors/lang/en_us.json")
                        || name.equals("assets/bigreactors/lang/it_it.json"))) {
                byte[] updated = patchErLangJson(name, raw);
                if (updated != null) {
                    patchedJsons++;
                    replacements.put(name, updated);
                }
                continue;
            }
            if (!name.endsWith(".class") || name.equals("module-info.class") || name.startsWith("META-INF/")) {
                continue;
            }
            byte[] patched = maybePatchClass(jarName, name, raw);
            if (patched != null) {
                verifyClass(name, patched);
                patchedClasses++;
                replacements.put(name, patched);
            }
        }

        boolean changed = !replacements.isEmpty();
        System.out.printf("JAR=%s mode=%s changed=%s classes=%d jsons=%d%n",
                jarName, apply ? "apply" : "check", changed, patchedClasses, patchedJsons);

        if (!changed || !apply) {
            return changed;
        }

        ByteArrayOutputStream baos = new ByteArrayOutputStream(origBytes.length + 65536);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry orig : entries) {
                String name = orig.getName();
                if (isSignatureEntry(name)) continue;
                byte[] data = replacements.getOrDefault(name, entryData.get(name));
                ZipEntry out = new ZipEntry(name);
                if (orig.getLastModifiedTime() != null) {
                    out.setLastModifiedTime(orig.getLastModifiedTime());
                }
                int method = (orig.isDirectory() || orig.getMethod() == ZipEntry.STORED
                        || name.startsWith("META-INF/jarjar/"))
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
                if (!orig.isDirectory()) {
                    zos.write(data);
                }
                zos.closeEntry();
            }
        }

        byte[] outBytes = baos.toByteArray();
        Path tmp = jarPath.resolveSibling(jarName + ".s50jar5.tmp");
        Files.write(tmp, outBytes);
        try (ZipFile zf = new ZipFile(tmp.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry checkEntry = en.nextElement();
                try (InputStream is = zf.getInputStream(checkEntry)) {
                    is.readAllBytes();
                }
            }
        }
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
        return true;
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static byte[] patchMixinCompatJson(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8);
        String updated = text
                .replace("\"compatibilityLevel\": \"JAVA_17\"", "\"compatibilityLevel\": \"JAVA_25\"")
                .replace("\"compatibilityLevel\": \"JAVA_21\"", "\"compatibilityLevel\": \"JAVA_25\"")
                .replace("\"compatibilityLevel\":\"JAVA_17\"", "\"compatibilityLevel\":\"JAVA_25\"")
                .replace("\"compatibilityLevel\":\"JAVA_21\"", "\"compatibilityLevel\":\"JAVA_25\"");
        if (updated.equals(text)) return null;
        return updated.getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] patchErLangJson(String entryName, byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8);
        if (text.contains("\"item.bigreactors.energizerpowerport_fe\"")
                && text.contains("\"block.bigreactors.energizerpowerport_fe\"")) {
            return null;
        }
        int closeIdx = text.lastIndexOf('}');
        if (closeIdx < 0) return null;
        String before = text.substring(0, closeIdx).stripTrailing();
        String after = text.substring(closeIdx);
        boolean needsComma = !before.endsWith(",") && !before.endsWith("{");
        boolean isIt = entryName.endsWith("it_it.json");
        StringBuilder sb = new StringBuilder(before);
        if (needsComma) sb.append(',');
        sb.append('\n');
        if (isIt) {
            sb.append("  \"block.bigreactors.energizerchargingport_fe\": \"Porta di ricarica FE dell'Energizer\",\n");
            sb.append("  \"block.bigreactors.energizerpowerport_fe\": \"Porta passiva di energia FE dell'Energizer\",\n");
            sb.append("  \"block.bigreactors.energizerpowerport_fe_active\": \"Porta attiva di energia FE dell'Energizer\",\n");
            sb.append("  \"item.bigreactors.energizerchargingport_fe\": \"Porta di ricarica FE dell'Energizer\",\n");
            sb.append("  \"item.bigreactors.energizerpowerport_fe\": \"Porta passiva di energia FE dell'Energizer\",\n");
            sb.append("  \"item.bigreactors.energizerpowerport_fe_active\": \"Porta attiva di energia FE dell'Energizer\"\n");
        } else {
            sb.append("  \"block.bigreactors.energizerchargingport_fe\": \"Energizer FE Charging Port\",\n");
            sb.append("  \"block.bigreactors.energizerpowerport_fe\": \"Energizer Passive FE Power Port\",\n");
            sb.append("  \"block.bigreactors.energizerpowerport_fe_active\": \"Energizer Active FE Power Port\",\n");
            sb.append("  \"item.bigreactors.energizerchargingport_fe\": \"Energizer FE Charging Port\",\n");
            sb.append("  \"item.bigreactors.energizerpowerport_fe\": \"Energizer Passive FE Power Port\",\n");
            sb.append("  \"item.bigreactors.energizerpowerport_fe_active\": \"Energizer Active FE Power Port\"\n");
        }
        sb.append(after);
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] maybePatchClass(String jarName, String entryName, byte[] raw) {
        boolean targeted = false;
        if (jarName.equals("Mekanism-Suite-26.4.jar")) {
            targeted = entryName.equals("mekanism/common/tile/TileEntityBin.class")
                    || entryName.equals("com/jerry/mekextras/common/tile/machine/TileEntityAdvancedElectricPump.class")
                    || entryName.equals("mekanism/common/registries/MekanismDataComponents.class")
                    || entryName.equals("mekanism/tools/common/registries/ToolsDataComponents.class")
                    || entryName.equals("mekanism/additions/common/item/ItemWalkieTalkie$WalkieData.class")
                    || entryName.equals("com/github/x3r/mekanism_turrets/common/packet/ModifyTurretTargetPayload.class")
                    || entryName.equals("com/github/x3r/mekanism_turrets/common/block/LaserTurretBlock.class")
                    || entryName.equals("it/hurts/shatterbyte/shatterlib/module/particle/ShatterRenderManager.class")
                    || entryName.equals("it/hurts/shatterbyte/shatterlib/client/particle/ParticleSystem.class")
                    || entryName.equals("meranha/mekaweapons/items/ItemMagnetizer.class")
                    || entryName.equals("mekanism/common/tile/qio/TileEntityQIORedstoneAdapter.class")
                    || entryName.equals("mekanism/common/tile/component/TileComponentEjector.class");
        } else if (jarName.equals("ExtremeReactors-Suite-26.4.jar")) {
            targeted = entryName.equals("it/zerono/mods/extremereactors/proxy/ClientProxy.class")
                    || entryName.equals("it/zerono/mods/extremereactors/gamecontent/multiblock/common/AbstractFluidGeneratorMultiblockController.class")
                    || entryName.equals("it/zerono/mods/zerocore/lib/multiblock/AbstractMultiblockController.class");
        } else if (jarName.equals("Powah-26.4.0-alpha.jar")) {
            targeted = POWAH_PACKETS.contains(entryName)
                    || entryName.equals("owmii/powah/block/cable/CableBlock.class")
                    || entryName.equals("owmii/powah/block/energizing/EnergizingRodBlock.class")
                    || entryName.equals("owmii/powah/block/energizing/EnergizingOrbBlockEntity.class")
                    || entryName.equals("owmii/powah/client/render/tile/EnergizingRodRenderer.class")
                    || entryName.equals("owmii/powah/util/EnergyUtil.class")
                    || entryName.equals("owmii/powah/block/cable/CableBlockEntity.class");
        } else if (jarName.equals("FluxNetworks-26.4-8.1.0-SNAPSHOT.jar")) {
            targeted = entryName.equals("sonar/fluxnetworks/common/block/FluxPlugBlock.class")
                    || entryName.equals("sonar/fluxnetworks/common/block/FluxPointBlock.class");
        }
        if (!targeted) return null;

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM9);
        // HARD INVARIANT: read with 0 (NEVER EXPAND_FRAMES)
        cr.accept(cn, 0);

        if (hasMarker(cn)) return null;

        boolean modified = false;
        switch (entryName) {
            case "mekanism/common/tile/TileEntityBin.class":
            case "com/jerry/mekextras/common/tile/machine/TileEntityAdvancedElectricPump.class":
                modified = patchBccInOnUpdateServer(cn);
                break;
            case "mekanism/common/registries/MekanismDataComponents.class":
                modified = patchCachedConfigGetToOrDefault(cn, Set.of(
                        "lambda$registerTooltipAppenders$3",
                        "lambda$registerTooltipAppenders$9"));
                break;
            case "mekanism/tools/common/registries/ToolsDataComponents.class":
                modified = patchCachedConfigGetToOrDefault(cn, Set.of("lambda$registerTooltipAppenders$0"));
                break;
            case "mekanism/additions/common/item/ItemWalkieTalkie$WalkieData.class":
                modified = patchCachedConfigGetToOrDefault(cn, Set.of("addToTooltip"));
                break;
            case "com/github/x3r/mekanism_turrets/common/packet/ModifyTurretTargetPayload.class":
                modified = patchModifyTurretTargetPayload(cn);
                break;
            case "com/github/x3r/mekanism_turrets/common/block/LaserTurretBlock.class":
                modified = patchLaserTurretBlockVolatile(cn);
                break;
            case "it/hurts/shatterbyte/shatterlib/module/particle/ShatterRenderManager.class":
                modified = patchShatterRenderManager(cn);
                break;
            case "it/hurts/shatterbyte/shatterlib/client/particle/ParticleSystem.class":
                modified = patchParticleSystem(cn);
                break;
            case "meranha/mekaweapons/items/ItemMagnetizer.class":
                modified = patchItemMagnetizer(cn);
                break;
            case "mekanism/common/tile/qio/TileEntityQIORedstoneAdapter.class":
                modified = patchQioRedstoneAdapter(cn);
                break;
            case "mekanism/common/tile/component/TileComponentEjector.class":
                modified = patchTileComponentEjector(cn);
                break;
            case "it/zerono/mods/extremereactors/proxy/ClientProxy.class":
                modified = patchErClientProxyTooltip(cn);
                break;
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/common/AbstractFluidGeneratorMultiblockController.class":
                modified = patchErFluidGeneratorLoops(cn);
                break;
            case "it/zerono/mods/zerocore/lib/multiblock/AbstractMultiblockController.class":
                modified = patchZeroCoreBfsArrayDeque(cn);
                break;
            case "owmii/powah/network/packet/NextEnergyConfigPacket.class":
            case "owmii/powah/network/packet/NextRedstoneModePacket.class":
            case "owmii/powah/network/packet/SetChannelPacket.class":
            case "owmii/powah/network/packet/SwitchGenModePacket.class":
                modified = patchPowahPacketReach(cn);
                break;
            case "owmii/powah/block/cable/CableBlock.class":
                modified = patchPowahCableGetShape(cn);
                break;
            case "owmii/powah/block/energizing/EnergizingRodBlock.class":
                modified = patchPowahRodSetOrbPos(cn);
                break;
            case "owmii/powah/block/energizing/EnergizingOrbBlockEntity.class":
                modified = patchPowahOrbPreRemove(cn);
                break;
            case "owmii/powah/client/render/tile/EnergizingRodRenderer.class":
                modified = patchPowahRodRenderer(cn);
                break;
            case "owmii/powah/util/EnergyUtil.class":
                modified = patchPowahEnergyUtil(cn);
                break;
            case "owmii/powah/block/cable/CableBlockEntity.class":
                modified = patchPowahCablePushEnergy(cn);
                break;
            case "sonar/fluxnetworks/common/block/FluxPlugBlock.class":
                modified = patchFluxConnectorGetShape(cn, "FLUX_PLUG_CENTRE_VOXEL");
                break;
            case "sonar/fluxnetworks/common/block/FluxPointBlock.class":
                modified = patchFluxConnectorGetShape(cn, "FLUX_POINT_CENTRE_VOXEL");
                break;
            default:
                break;
        }

        if (!modified) {
            throw new IllegalStateException("Expected patch did not match target class: " + entryName);
        }

        addMarker(cn);
        if ((cn.version & 0xFFFF) > V25) {
            throw new IllegalStateException("Class major > 69: " + entryName);
        }
        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY (NEVER COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // ==================== Utility Helpers ====================

    private static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        if (!hasMarker(cn)) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER, "Z", null, Boolean.TRUE));
        }
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static void addSafeCapHelper(ClassNode cn) {
        if (hasMethod(cn, SAFE_CAP_NAME, SAFE_CAP_DESC)) return;
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                SAFE_CAP_NAME, SAFE_CAP_DESC, null, null);
        LabelNode lNotNull = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        helper.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, ISE));

        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new JumpInsnNode(IFNONNULL, lNotNull));
        helper.instructions.add(new InsnNode(ACONST_NULL));
        helper.instructions.add(new InsnNode(ARETURN));

        helper.instructions.add(lNotNull);
        helper.instructions.add(new FrameNode(F_FULL, 1, new Object[]{BCC}, 0, new Object[0]));
        helper.instructions.add(lTryStart);
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BCC, "getCapability", "()Ljava/lang/Object;", false));
        helper.instructions.add(lTryEnd);
        helper.instructions.add(new InsnNode(ARETURN));

        helper.instructions.add(lCatch);
        helper.instructions.add(new FrameNode(F_FULL, 1, new Object[]{BCC}, 1, new Object[]{ISE}));
        helper.instructions.add(new InsnNode(POP));
        helper.instructions.add(new InsnNode(ACONST_NULL));
        helper.instructions.add(new InsnNode(ARETURN));

        cn.methods.add(helper);
    }

    private static void addLazyEnumHelper(ClassNode cn, String fieldName, String helperName, String enumInternal) {
        String arrDesc = "[L" + enumInternal + ";";
        if (!hasField(cn, fieldName, arrDesc)) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                    fieldName, arrDesc, null, null));
        }
        String helperDesc = "()" + arrDesc;
        if (!hasMethod(cn, helperName, helperDesc)) {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    helperName, helperDesc, null, null);
            LabelNode lRet = new LabelNode();
            m.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, fieldName, arrDesc));
            m.instructions.add(new InsnNode(DUP));
            m.instructions.add(new JumpInsnNode(IFNONNULL, lRet));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, enumInternal, "values", helperDesc, false));
            m.instructions.add(new InsnNode(DUP));
            m.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, fieldName, arrDesc));
            m.instructions.add(lRet);
            m.instructions.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{arrDesc}));
            m.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }
    }

    // ==================== 1. Mekanism Patches ====================

    private static boolean patchBccInOnUpdateServer(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "onUpdateServer", "(Lnet/minecraft/server/level/ServerLevel;)Z");
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && BCC.equals(mi.owner)
                    && "getCapability".equals(mi.name)
                    && "()Ljava/lang/Object;".equals(mi.desc)) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = SAFE_CAP_NAME;
                mi.desc = SAFE_CAP_DESC;
                mi.itf = false;
                count++;
            }
        }
        if (count > 0) {
            addSafeCapHelper(cn);
            return true;
        }
        return false;
    }

    private static boolean patchCachedConfigGetToOrDefault(ClassNode cn, Set<String> targetMethods) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            if (!targetMethods.contains(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKEVIRTUAL
                        && "get".equals(mi.name)
                        && (mi.owner.equals("mekanism/common/config/value/CachedBooleanValue")
                            || mi.owner.equals("mekanism/common/config/value/CachedIntValue")
                            || mi.owner.equals("mekanism/common/config/value/CachedLongValue"))) {
                    mi.name = "getOrDefault";
                    count++;
                }
            }
        }
        return count > 0;
    }

    private static boolean patchModifyTurretTargetPayload(ClassNode cn) {
        String payload = "com/github/x3r/mekanism_turrets/common/packet/ModifyTurretTargetPayload";
        String ctx = "net/neoforged/neoforge/network/handling/IPayloadContext";
        String player = "net/minecraft/world/entity/player/Player";
        String level = "net/minecraft/world/level/Level";
        String pos = "net/minecraft/core/BlockPos";
        String be = "net/minecraft/world/level/block/entity/BlockEntity";
        String turret = "com/github/x3r/mekanism_turrets/common/block_entity/LaserTurretBlockEntity";
        String sec = "mekanism/api/security/IBlockSecurityUtils";

        MethodNode mn = reqMethod(cn, "lambda$handleServer$0",
                "(L" + ctx + ";L" + payload + ";)V");

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lCase0 = new LabelNode();
        LabelNode lCase1 = new LabelNode();
        LabelNode lCase2 = new LabelNode();
        LabelNode lCase3 = new LabelNode();
        LabelNode lAfterSwitch = new LabelNode();

        // if (ctx == null || payload == null) return;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lRet));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lRet));

        // Player player = ctx.player(); if (player == null) return;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ctx, "player", "()L" + player + ";", true));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lRet));

        // Level level = player.level(); BlockPos pos = payload.blockEntityPos;
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, player, "level", "()L" + level + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lRet));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, payload, "blockEntityPos", "L" + pos + ";"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, lRet));

        // int idx = payload.index; if (idx < 0 || idx > 3) return;
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, payload, "index", "B"));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IFLT, lRet));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ICONST_3));
        il.add(new JumpInsnNode(IF_ICMPGT, lRet));

        // if (!player.isWithinBlockInteractionRange(pos, 4.0d)) return;
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new LdcInsnNode(4.0d));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, player, "isWithinBlockInteractionRange", "(L" + pos + ";D)Z", false));
        il.add(new JumpInsnNode(IFEQ, lRet));

        // if (!level.isLoaded(pos)) return;
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, level, "isLoaded", "(L" + pos + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lRet));

        // BlockEntity be = level.getBlockEntity(pos); if (!(be instanceof LaserTurretBlockEntity)) return;
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, level, "getBlockEntity", "(L" + pos + ";)L" + be + ";", false));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new TypeInsnNode(INSTANCEOF, turret));
        il.add(new JumpInsnNode(IFEQ, lRet));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new TypeInsnNode(CHECKCAST, turret));
        il.add(new VarInsnNode(ASTORE, 7));

        // if (!IBlockSecurityUtils.INSTANCE.canAccess(player, level, pos, turret)) return;
        il.add(new FieldInsnNode(GETSTATIC, sec, "INSTANCE", "L" + sec + ";"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, sec, "canAccess",
                "(L" + player + ";L" + level + ";L" + pos + ";L" + be + ";)Z", true));
        il.add(new JumpInsnNode(IFEQ, lRet));

        Object[] fullLocals = new Object[]{ctx, payload, player, level, pos, INTEGER, be, turret};

        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new TableSwitchInsnNode(0, 3, lRet, lCase0, lCase1, lCase2, lCase3));

        il.add(lCase0);
        il.add(new FrameNode(F_FULL, 8, fullLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, payload, "value", "Z"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, turret, "setTargetsHostile", "(Z)V", false));
        il.add(new JumpInsnNode(GOTO, lAfterSwitch));

        il.add(lCase1);
        il.add(new FrameNode(F_FULL, 8, fullLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, payload, "value", "Z"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, turret, "setTargetsPassive", "(Z)V", false));
        il.add(new JumpInsnNode(GOTO, lAfterSwitch));

        il.add(lCase2);
        il.add(new FrameNode(F_FULL, 8, fullLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, payload, "value", "Z"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, turret, "setTargetsPlayers", "(Z)V", false));
        il.add(new JumpInsnNode(GOTO, lAfterSwitch));

        il.add(lCase3);
        il.add(new FrameNode(F_FULL, 8, fullLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, payload, "value", "Z"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, turret, "setTargetsTrusted", "(Z)V", false));

        il.add(lAfterSwitch);
        il.add(new FrameNode(F_FULL, 8, fullLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, turret, "markUpdated", "()V", false));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, turret, "tryInvalidateTarget", "()V", false));

        il.add(lRet);
        il.add(new FrameNode(F_FULL, 2, new Object[]{ctx, payload}, 0, new Object[0]));
        il.add(new InsnNode(RETURN));
        return true;
    }

    private static boolean patchLaserTurretBlockVolatile(ClassNode cn) {
        Set<String> names = Set.of("SHAPE_NORTH", "SHAPE_EAST", "SHAPE_SOUTH", "SHAPE_WEST", "SHAPE_UP", "SHAPE_DOWN");
        int count = 0;
        for (FieldNode fn : cn.fields) {
            if (names.contains(fn.name) && (fn.access & ACC_VOLATILE) == 0) {
                fn.access |= ACC_VOLATILE;
                count++;
            }
        }
        return count > 0;
    }

    private static boolean patchShatterRenderManager(ClassNode cn) {
        String mgr = "it/hurts/shatterbyte/shatterlib/module/particle/ShatterRenderManager";
        String prov = "it/hurts/shatterbyte/shatterlib/module/particle/RenderProvider";
        String buf = "it/hurts/shatterbyte/shatterlib/module/particle/RenderBuffer";
        String clvl = "net/minecraft/client/multiplayer/ClientLevel";

        // 1. Rewrite getOrCreateBuffer (single map.get -> eliminates WeakHashMap GC race NPE)
        MethodNode getOrCreate = reqMethod(cn, "getOrCreateBuffer", "(L" + prov + ";)L" + buf + ";");
        getOrCreate.instructions.clear();
        getOrCreate.tryCatchBlocks.clear();
        getOrCreate.localVariables = null;
        {
            InsnList il = getOrCreate.instructions;
            LabelNode lCreate = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, mgr, "map", "Ljava/util/WeakHashMap;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/WeakHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, buf));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lCreate));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
            il.add(lCreate);
            il.add(new FrameNode(F_FULL, 2, new Object[]{prov, buf}, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, prov, "createBuffer", "()L" + buf + ";", true));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new FieldInsnNode(GETSTATIC, mgr, "map", "Ljava/util/WeakHashMap;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/WeakHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }

        // 2. Rewrite clientTick (guards null buffer & updateFrequency <= 0)
        MethodNode tick = reqMethod(cn, "clientTick", "(L" + clvl + ";)V");
        tick.instructions.clear();
        tick.tryCatchBlocks.clear();
        tick.localVariables = null;
        {
            InsnList il = tick.instructions;
            LabelNode lProceed = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lKeep = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lEnd = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, clvl, "getGameTime", "()J", false));
            il.add(new VarInsnNode(LSTORE, 1));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new FieldInsnNode(GETSTATIC, mgr, "lastTick", "J"));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFNE, lProceed));
            il.add(new InsnNode(RETURN));

            il.add(lProceed);
            il.add(new FrameNode(F_FULL, 2, new Object[]{clvl, LONG}, 0, new Object[0]));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new FieldInsnNode(PUTSTATIC, mgr, "lastTick", "J"));
            il.add(new FieldInsnNode(GETSTATIC, mgr, "providers", "Ljava/util/Queue;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Queue", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 3));

            Object[] loopLocals = new Object[]{clvl, LONG, "java/util/Iterator"};
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 3, loopLocals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lEnd));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, prov));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, mgr, "getOrCreateBuffer", "(L" + prov + ";)L" + buf + ";", false));
            il.add(new VarInsnNode(ASTORE, 5));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lNext));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, prov, "shouldRender", "(L" + buf + ";)Z", true));
            il.add(new JumpInsnNode(IFNE, lKeep));

            il.add(new FieldInsnNode(GETSTATIC, mgr, "map", "Ljava/util/WeakHashMap;"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/WeakHashMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lKeep);
            il.add(new FrameNode(F_FULL, 5, new Object[]{clvl, LONG, "java/util/Iterator", prov, buf}, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, prov, "getUpdateFrequency", "()I", true));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new JumpInsnNode(IFLE, lNext));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new InsnNode(I2L));
            il.add(new InsnNode(LREM));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFNE, lNext));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, buf, "tick", "(L" + prov + ";)V", true));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, 3, loopLocals, 0, new Object[0]));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lEnd);
            il.add(new FrameNode(F_FULL, 3, loopLocals, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }
        return true;
    }

    private static boolean patchParticleSystem(ClassNode cn) {
        String ps = "it/hurts/shatterbyte/shatterlib/client/particle/ParticleSystem";
        String screen = "net/minecraft/client/gui/screens/Screen";
        String gfx = "net/minecraft/client/gui/GuiGraphicsExtractor";
        String uiPart = "it/hurts/shatterbyte/shatterlib/client/particle/UIParticle";

        MethodNode mn = reqMethod(cn, "renderScreenParticles",
                "(L" + screen + ";L" + gfx + ";F)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, ps, "SCREEN_PARTICLES", "Ljava/util/Map;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lEnd));

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 5));

        Object[] loopLocals = new Object[]{screen, gfx, FLOAT, "java/util/List", INTEGER, INTEGER};
        il.add(lLoop);
        il.add(new FrameNode(F_FULL, 6, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, uiPart));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(FLOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, uiPart, "render", "(L" + gfx + ";F)V", false));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lEnd);
        il.add(new FrameNode(F_FULL, 3, new Object[]{screen, gfx, FLOAT}, 0, new Object[0]));
        il.add(new InsnNode(RETURN));
        return true;
    }

    private static boolean patchItemMagnetizer(ClassNode cn) {
        String self = "meranha/mekaweapons/items/ItemMagnetizer";
        String target = "meranha/mekaweapons/items/ItemMagnetizer$ChargeTarget";
        String player = "net/minecraft/world/entity/player/Player";
        String inv = "net/minecraft/world/entity/player/Inventory";
        String nnl = "net/minecraft/core/NonNullList";
        String stack = "net/minecraft/world/item/ItemStack";
        String ia = "net/neoforged/neoforge/transfer/access/ItemAccess";
        String equip = "net/minecraft/world/entity/EquipmentSlot";

        MethodNode mn = reqMethod(cn, "inventoryTick",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/EquipmentSlot;)V");

        int patched = 0;

        // A. Lazy-cache EquipmentSlot.values()
        addLazyEnumHelper(cn, "oalgo$s50EquipSlots", "oalgo$s50GetEquipSlots", equip);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && equip.equals(mi.owner)
                    && "values".equals(mi.name)
                    && ("()[L" + equip + ";").equals(mi.desc)) {
                mi.owner = self;
                mi.name = "oalgo$s50GetEquipSlots";
                patched++;
            }
        }

        // B. Skip empty player slots before allocating ItemAccess.forPlayerSlot
        // Pattern: invokestatic ItemAccess.forPlayerSlot(Player, int), lload 9, invokevirtual collectChargeTarget
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && ia.equals(mi.owner)
                    && "forPlayerSlot".equals(mi.name)) {
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 instanceof VarInsnNode vi && vi.getOpcode() == LLOAD
                        && n2 instanceof MethodInsnNode mi2 && "collectChargeTarget".equals(mi2.name)) {
                    // Remove forPlayerSlot and redirect collectChargeTarget to oalgo$s50CollectPlayerSlot
                    // Stack before forPlayerSlot: [self, list, player, slotIdx]
                    // After removing forPlayerSlot & running lload: [self, list, player, slotIdx, maxRate]
                    mn.instructions.remove(mi);
                    mi2.setOpcode(INVOKESTATIC);
                    mi2.owner = self;
                    mi2.name = "oalgo$s50CollectPlayerSlot";
                    mi2.desc = "(L" + self + ";Ljava/util/List;L" + player + ";IJ)V";
                    mi2.itf = false;
                    patched++;
                    break;
                }
            }
        }

        // Add helper oalgo$s50CollectPlayerSlot
        String collectDesc = "(L" + self + ";Ljava/util/List;L" + player + ";IJ)V";
        if (!hasMethod(cn, "oalgo$s50CollectPlayerSlot", collectDesc)) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$s50CollectPlayerSlot", collectDesc, null, null);
            LabelNode lRet = new LabelNode();
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, player, "getInventory", "()L" + inv + ";", false));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, inv, "getNonEquipmentItems", "()L" + nnl + ";", false));
            h.instructions.add(new VarInsnNode(ILOAD, 3));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, nnl, "get", "(I)Ljava/lang/Object;", false));
            h.instructions.add(new TypeInsnNode(CHECKCAST, stack));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, stack, "isEmpty", "()Z", false));
            h.instructions.add(new JumpInsnNode(IFNE, lRet));
            h.instructions.add(new VarInsnNode(ALOAD, 0));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new VarInsnNode(ILOAD, 3));
            h.instructions.add(new MethodInsnNode(INVOKESTATIC, ia, "forPlayerSlot", "(L" + player + ";I)L" + ia + ";", true));
            h.instructions.add(new VarInsnNode(LLOAD, 4));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, self, "collectChargeTarget",
                    "(Ljava/util/List;L" + ia + ";J)V", false));
            h.instructions.add(lRet);
            h.instructions.add(new FrameNode(F_FULL, 5,
                    new Object[]{self, "java/util/List", player, INTEGER, LONG}, 0, new Object[0]));
            h.instructions.add(new InsnNode(RETURN));
            cn.methods.add(h);
        }

        // C. Fix signed long overflow in (maxRate * wanted) / totalWanted
        // Pattern: aload 18; invokevirtual wanted; lload 9; aload 18; invokevirtual wanted; lmul; lload 13; ldiv; invokestatic Math.min(JJ)J
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m1 && target.equals(m1.owner) && "wanted".equals(m1.name)) {
                AbstractInsnNode a2 = nextReal(m1);
                AbstractInsnNode a3 = a2 != null ? nextReal(a2) : null;
                AbstractInsnNode a4 = a3 != null ? nextReal(a3) : null;
                AbstractInsnNode a5 = a4 != null ? nextReal(a4) : null;
                AbstractInsnNode a6 = a5 != null ? nextReal(a5) : null;
                AbstractInsnNode a7 = a6 != null ? nextReal(a6) : null;
                AbstractInsnNode a8 = a7 != null ? nextReal(a7) : null;
                if (a2 instanceof VarInsnNode vMax && vMax.getOpcode() == LLOAD
                        && a3 instanceof VarInsnNode vTgt && vTgt.getOpcode() == ALOAD
                        && a4 instanceof MethodInsnNode m2 && target.equals(m2.owner) && "wanted".equals(m2.name)
                        && a5 != null && a5.getOpcode() == LMUL
                        && a6 instanceof VarInsnNode vTot && vTot.getOpcode() == LLOAD
                        && a7 != null && a7.getOpcode() == LDIV
                        && a8 instanceof MethodInsnNode mMin && "java/lang/Math".equals(mMin.owner) && "min".equals(mMin.name) && "(JJ)J".equals(mMin.desc)) {
                    // Keep m1 (pushes wanted), keep vMax (pushes maxRate), remove vTgt, m2, lmul, keep vTot (pushes totalWanted), remove ldiv, redirect Math.min -> oalgo$s50ComputeShare(JJJ)J
                    mn.instructions.remove(a3);
                    mn.instructions.remove(a4);
                    mn.instructions.remove(a5);
                    mn.instructions.remove(a7);
                    mMin.owner = self;
                    mMin.name = "oalgo$s50ComputeShare";
                    mMin.desc = "(JJJ)J";
                    patched++;
                    break;
                }
            }
        }

        if (!hasMethod(cn, "oalgo$s50ComputeShare", "(JJJ)J")) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$s50ComputeShare", "(JJJ)J", null, null);
            LabelNode lZero = new LabelNode();
            LabelNode lSplit = new LabelNode();
            LabelNode lClamp = new LabelNode();
            // params: 0=wanted(J), 2=maxRate(J), 4=totalWanted(J)
            h.instructions.add(new VarInsnNode(LLOAD, 0));
            h.instructions.add(new InsnNode(LCONST_0));
            h.instructions.add(new InsnNode(LCMP));
            h.instructions.add(new JumpInsnNode(IFLE, lZero));
            h.instructions.add(new VarInsnNode(LLOAD, 2));
            h.instructions.add(new InsnNode(LCONST_0));
            h.instructions.add(new InsnNode(LCMP));
            h.instructions.add(new JumpInsnNode(IFLE, lZero));
            h.instructions.add(new VarInsnNode(LLOAD, 4));
            h.instructions.add(new InsnNode(LCONST_0));
            h.instructions.add(new InsnNode(LCMP));
            h.instructions.add(new JumpInsnNode(IFLE, lZero));

            // if (totalWanted <= maxRate) return wanted;
            h.instructions.add(new VarInsnNode(LLOAD, 4));
            h.instructions.add(new VarInsnNode(LLOAD, 2));
            h.instructions.add(new InsnNode(LCMP));
            h.instructions.add(new JumpInsnNode(IFGT, lSplit));
            h.instructions.add(new VarInsnNode(LLOAD, 0));
            h.instructions.add(new InsnNode(LRETURN));

            // long share = (long)((double)maxRate * ((double)wanted / (double)totalWanted));
            h.instructions.add(lSplit);
            h.instructions.add(new FrameNode(F_FULL, 3, new Object[]{LONG, LONG, LONG}, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(LLOAD, 2));
            h.instructions.add(new InsnNode(L2D));
            h.instructions.add(new VarInsnNode(LLOAD, 0));
            h.instructions.add(new InsnNode(L2D));
            h.instructions.add(new VarInsnNode(LLOAD, 4));
            h.instructions.add(new InsnNode(L2D));
            h.instructions.add(new InsnNode(DDIV));
            h.instructions.add(new InsnNode(DMUL));
            h.instructions.add(new InsnNode(D2L));
            h.instructions.add(new VarInsnNode(LSTORE, 6));
            h.instructions.add(new VarInsnNode(LLOAD, 6));
            h.instructions.add(new InsnNode(LCONST_0));
            h.instructions.add(new InsnNode(LCMP));
            h.instructions.add(new JumpInsnNode(IFGE, lClamp));
            h.instructions.add(new InsnNode(LCONST_0));
            h.instructions.add(new InsnNode(LRETURN));

            h.instructions.add(lClamp);
            h.instructions.add(new FrameNode(F_FULL, 4, new Object[]{LONG, LONG, LONG, LONG}, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(LLOAD, 0));
            h.instructions.add(new VarInsnNode(LLOAD, 6));
            h.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(JJ)J", false));
            h.instructions.add(new InsnNode(LRETURN));

            h.instructions.add(lZero);
            h.instructions.add(new FrameNode(F_FULL, 3, new Object[]{LONG, LONG, LONG}, 0, new Object[0]));
            h.instructions.add(new InsnNode(LCONST_0));
            h.instructions.add(new InsnNode(LRETURN));
            cn.methods.add(h);
        }

        return patched == 3;
    }

    private static boolean patchQioRedstoneAdapter(ClassNode cn) {
        String self = "mekanism/common/tile/qio/TileEntityQIORedstoneAdapter";
        String freq = "mekanism/common/content/qio/QIOFrequency";
        String itemRes = "net/neoforged/neoforge/transfer/item/ItemResource";
        String item = "net/minecraft/world/item/Item";

        MethodNode mn = reqMethod(cn, "getStored", "(L" + freq + ";)J");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lZero = new LabelNode();
        LabelNode lCheckFuzzy = new LabelNode();
        LabelNode lExact = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDoneLoop = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lZero));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "itemType", "L" + itemRes + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, itemRes, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lCheckFuzzy));

        il.add(lZero);
        il.add(new FrameNode(F_FULL, 2, new Object[]{self, freq}, 0, new Object[0]));
        il.add(new InsnNode(LCONST_0));
        il.add(new InsnNode(LRETURN));

        il.add(lCheckFuzzy);
        il.add(new FrameNode(F_FULL, 2, new Object[]{self, freq}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "fuzzy", "Z"));
        il.add(new JumpInsnNode(IFEQ, lExact));

        // long sum = 0L; for (ItemResource r : freq.getTypesForItem(this.itemType.getItem())) sum += freq.getStored(r);
        il.add(new InsnNode(LCONST_0));
        il.add(new VarInsnNode(LSTORE, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "itemType", "L" + itemRes + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, itemRes, "getItem", "()L" + item + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, freq, "getTypesForItem", "(L" + item + ";)Ljava/util/Set;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 4));

        Object[] loopLocals = new Object[]{self, freq, LONG, "java/util/Iterator"};
        il.add(lLoop);
        il.add(new FrameNode(F_FULL, 4, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lDoneLoop));
        il.add(new VarInsnNode(LLOAD, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, itemRes));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, freq, "getStored", "(L" + itemRes + ";)J", false));
        il.add(new InsnNode(LADD));
        il.add(new VarInsnNode(LSTORE, 2));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lDoneLoop);
        il.add(new FrameNode(F_FULL, 4, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(LLOAD, 2));
        il.add(new InsnNode(LRETURN));

        il.add(lExact);
        il.add(new FrameNode(F_FULL, 2, new Object[]{self, freq}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "itemType", "L" + itemRes + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, freq, "getStored", "(L" + itemRes + ";)J", false));
        il.add(new InsnNode(LRETURN));
        return true;
    }

    private static boolean patchTileComponentEjector(ClassNode cn) {
        String self = "mekanism/common/tile/component/TileComponentEjector";
        String slvl = "net/minecraft/server/level/ServerLevel";
        String tx = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
        String tt = "mekanism/common/lib/transmitter/TransmissionType";
        String cfg = "mekanism/common/tile/component/config/ConfigInfo";
        String tile = "mekanism/common/tile/base/TileEntityMekanism";
        String dir = "net/minecraft/core/Direction";

        MethodNode mn = reqMethod(cn, "tickServer", "(L" + slvl + ";L" + tx + ";)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDelay = new LabelNode();
        LabelNode lNotItem = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lEnd = new LabelNode();

        // List<TransmissionType> vals = TransmissionType.VALUES;
        il.add(new FieldInsnNode(GETSTATIC, tt, "VALUES", "Ljava/util/List;"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 5));

        Object[] loopLocals = new Object[]{self, slvl, tx, "java/util/List", INTEGER, INTEGER};
        Object[] innerLocals = new Object[]{self, slvl, tx, "java/util/List", INTEGER, INTEGER, tt, cfg};

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, 6, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, tt));
        il.add(new VarInsnNode(ASTORE, 6));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "configInfo", "Ljava/util/Map;"));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, cfg));
        il.add(new VarInsnNode(ASTORE, 7));

        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNULL, lNext));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, self, "isEjecting", "(L" + cfg + ";L" + tt + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));

        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new FieldInsnNode(GETSTATIC, tt, "ITEM", "L" + tt + ";"));
        il.add(new JumpInsnNode(IF_ACMPNE, lNotItem));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "tickDelay", "I"));
        il.add(new JumpInsnNode(IFNE, lDelay));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "tile", "L" + tile + ";"));
        il.add(new FieldInsnNode(GETFIELD, tile, "facingSupplier", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, dir));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, self, "outputItems",
                "(L" + slvl + ";L" + dir + ";L" + cfg + ";L" + tx + ";)V", false));
        il.add(new JumpInsnNode(GOTO, lNext));

        il.add(lDelay);
        il.add(new FrameNode(F_FULL, 8, innerLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(DUP));
        il.add(new FieldInsnNode(GETFIELD, self, "tickDelay", "I"));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new FieldInsnNode(PUTFIELD, self, "tickDelay", "I"));
        il.add(new JumpInsnNode(GOTO, lNext));

        il.add(lNotItem);
        il.add(new FrameNode(F_FULL, 8, innerLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new FieldInsnNode(GETSTATIC, tt, "HEAT", "L" + tt + ";"));
        il.add(new JumpInsnNode(IF_ACMPEQ, lNext));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "tile", "L" + tile + ";"));
        il.add(new FieldInsnNode(GETFIELD, tile, "facingSupplier", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, dir));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, self, "eject",
                "(L" + tt + ";L" + slvl + ";L" + dir + ";L" + cfg + ";L" + tx + ";)V", false));

        il.add(lNext);
        il.add(new FrameNode(F_FULL, 6, loopLocals, 0, new Object[0]));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lEnd);
        il.add(new FrameNode(F_FULL, 6, loopLocals, 0, new Object[0]));
        il.add(new InsnNode(RETURN));
        return true;
    }

    // ==================== 2. ExtremeReactors Patches ====================

    private static boolean patchErClientProxyTooltip(ClassNode cn) {
        String self = "it/zerono/mods/extremereactors/proxy/ClientProxy";
        String evt = "net/neoforged/neoforge/event/entity/player/ItemTooltipEvent";
        String flag = "net/minecraft/world/item/TooltipFlag";
        String stack = "net/minecraft/world/item/ItemStack";
        String item = "net/minecraft/world/item/Item";
        String cfg = "it/zerono/mods/extremereactors/config/Config";
        String cliCfg = "it/zerono/mods/extremereactors/config/Client";
        String boolVal = "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue";

        // Add safe config reader helper
        if (!hasMethod(cn, "oalgo$s50IsApiTooltipDisabled", "()Z")) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$s50IsApiTooltipDisabled", "()Z", null, null);
            LabelNode lTryS = new LabelNode();
            LabelNode lTryE = new LabelNode();
            LabelNode lCatch = new LabelNode();
            h.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, ISE));
            h.instructions.add(lTryS);
            h.instructions.add(new FieldInsnNode(GETSTATIC, cfg, "CLIENT", "L" + cliCfg + ";"));
            h.instructions.add(new FieldInsnNode(GETFIELD, cliCfg, "disableApiTooltips", "L" + boolVal + ";"));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, boolVal, "get", "()Ljava/lang/Object;", false));
            h.instructions.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            h.instructions.add(lTryE);
            h.instructions.add(new InsnNode(IRETURN));
            h.instructions.add(lCatch);
            h.instructions.add(new FrameNode(F_FULL, 0, new Object[0], 1, new Object[]{ISE}));
            h.instructions.add(new InsnNode(POP));
            h.instructions.add(new InsnNode(ICONST_1));
            h.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(h);
        }

        MethodNode mn = reqMethod(cn, "onItemTooltip", "(L" + evt + ";)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        // Check isAdvanced() FIRST so normal tooltips never touch config!
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, evt, "getFlags", "()L" + flag + ";", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, flag, "isAdvanced", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lRet));
        il.add(new MethodInsnNode(INVOKESTATIC, self, "oalgo$s50IsApiTooltipDisabled", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lRet));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, evt, "getToolTip", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, self, "getApiTooltipCache", "()Ljava/util/Map;", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, evt, "getItemStack", "()L" + stack + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, stack, "getItem", "()L" + item + ";", false));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptySet", "()Ljava/util/Set;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "getOrDefault", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/util/Collection"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "addAll", "(Ljava/util/Collection;)Z", true));
        il.add(new InsnNode(POP));

        il.add(lRet);
        il.add(new FrameNode(F_FULL, 2, new Object[]{self, evt}, 0, new Object[0]));
        il.add(new InsnNode(RETURN));
        return true;
    }

    private static boolean patchErFluidGeneratorLoops(ClassNode cn) {
        String fs = "net/neoforged/neoforge/fluids/FluidStack";
        String rh = "net/neoforged/neoforge/transfer/ResourceHandler";
        String port = "it/zerono/mods/zerocore/base/multiblock/part/io/fluid/IFluidPort";
        String handler = "it/zerono/mods/zerocore/base/multiblock/part/io/fluid/IFluidPortHandler";
        String ioDir = "it/zerono/mods/zerocore/lib/data/IoDirection";

        // 1. distributeFluidEqually(FluidStack, Collection)I
        MethodNode dist = reqMethod(cn, "distributeFluidEqually", "(L" + fs + ";Ljava/util/Collection;)I");
        dist.instructions.clear();
        dist.tryCatchBlocks.clear();
        dist.localVariables = null;
        {
            InsnList il = dist.instructions;
            LabelNode lZero = new LabelNode();
            LabelNode lStart = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, fs, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lZero));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lStart));

            il.add(lZero);
            il.add(new FrameNode(F_FULL, 2, new Object[]{fs, "java/util/Collection"}, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            il.add(lStart);
            il.add(new FrameNode(F_FULL, 2, new Object[]{fs, "java/util/Collection"}, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, fs, "getAmount", "()I", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
            il.add(new InsnNode(IDIV));
            il.add(new VarInsnNode(ISTORE, 2)); // perPort
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3)); // total
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 4));

            Object[] loopLocals = new Object[]{fs, "java/util/Collection", INTEGER, INTEGER, "java/util/Iterator"};
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 5, loopLocals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lEnd));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, port));
            il.add(new VarInsnNode(ASTORE, 5));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, port, "getIoDirection", "()L" + ioDir + ";", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ioDir, "isOutput", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoop));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, port, "getFluidPortHandler", "()L" + handler + ";", true));
            il.add(new VarInsnNode(ASTORE, 6));

            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, handler, "isConnected", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, handler, "isActive", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoop));

            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, fs, "copyWithAmount", "(I)L" + fs + ";", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, handler, "outputFluid", "(L" + fs + ";)I", true));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lEnd);
            il.add(new FrameNode(F_FULL, 5, loopLocals, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(IRETURN));
        }

        // 2. acquireFluidEqually(ResourceHandler, int, Collection)I
        MethodNode acq = reqMethod(cn, "acquireFluidEqually", "(L" + rh + ";ILjava/util/Collection;)I");
        acq.instructions.clear();
        acq.tryCatchBlocks.clear();
        acq.localVariables = null;
        {
            InsnList il = acq.instructions;
            LabelNode lZero = new LabelNode();
            LabelNode lStart = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();

            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFLE, lZero));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lStart));

            il.add(lZero);
            il.add(new FrameNode(F_FULL, 3, new Object[]{rh, INTEGER, "java/util/Collection"}, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            il.add(lStart);
            il.add(new FrameNode(F_FULL, 3, new Object[]{rh, INTEGER, "java/util/Collection"}, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
            il.add(new InsnNode(IDIV));
            il.add(new VarInsnNode(ISTORE, 3)); // perPort
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 4)); // total
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 5));

            Object[] loopLocals = new Object[]{rh, INTEGER, "java/util/Collection", INTEGER, INTEGER, "java/util/Iterator"};
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 6, loopLocals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lEnd));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, port));
            il.add(new VarInsnNode(ASTORE, 6));

            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, port, "getIoDirection", "()L" + ioDir + ";", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ioDir, "isInput", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoop));

            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, port, "getFluidPortHandler", "()L" + handler + ";", true));
            il.add(new VarInsnNode(ASTORE, 7));

            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, handler, "isConnected", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, handler, "isActive", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoop));

            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, handler, "inputFluid", "(L" + rh + ";I)I", true));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lEnd);
            il.add(new FrameNode(F_FULL, 6, loopLocals, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(IRETURN));
        }
        return true;
    }

    private static boolean patchZeroCoreBfsArrayDeque(ClassNode cn) {
        String self = "it/zerono/mods/zerocore/lib/multiblock/AbstractMultiblockController";
        String part = "it/zerono/mods/zerocore/lib/multiblock/IMultiblockPart";
        String npos = "it/zerono/mods/zerocore/lib/world/NeighboringPositions";
        String refList = "it/unimi/dsi/fastutil/objects/ReferenceArrayList";
        String storage = "it/zerono/mods/zerocore/lib/multiblock/storage/IPartStorage";
        String deque = "java/util/ArrayDeque";

        MethodNode mn = reqMethod(cn, "visitLoadedNeighboringParts", "(L" + part + ";)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lOuter = new LabelNode();
        LabelNode lInner = new LabelNode();
        LabelNode lSkip = new LabelNode();
        LabelNode lAfterInner = new LabelNode();

        // ArrayDeque queue = new ArrayDeque(64);
        il.add(new TypeInsnNode(NEW, deque));
        il.add(new InsnNode(DUP));
        il.add(new IntInsnNode(BIPUSH, 64));
        il.add(new MethodInsnNode(INVOKESPECIAL, deque, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 2));

        // NeighboringPositions positions = this.getNeighboringPositionsToVisit();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, self, "getNeighboringPositionsToVisit", "()L" + npos + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));

        // List neighbors = new ReferenceArrayList(positions.size());
        il.add(new TypeInsnNode(NEW, refList));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, npos, "size", "()I", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, refList, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 4));

        // queue.add(root);
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, deque, "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));

        Object[] outerLocals = new Object[]{self, part, deque, npos, "java/util/List"};
        Object[] innerLocals = new Object[]{self, part, deque, npos, "java/util/List", part, INTEGER, INTEGER};

        il.add(lOuter);
        il.add(new FrameNode(F_FULL, 5, outerLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, deque, "removeFirst", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, part));
        il.add(new VarInsnNode(ASTORE, 5));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, part, "setVisited", "()V", true));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, part, "getWorldPosition", "()Lnet/minecraft/core/BlockPos;", true));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, npos, "setTo", "(Lnet/minecraft/core/BlockPos;)V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "_connectedParts", "L" + storage + ";"));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, storage, "get", "(L" + npos + ";Ljava/util/List;)V", true));

        // Indexed loop over ReferenceArrayList (0 Iterator alloc!)
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 6));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 7));

        il.add(lInner);
        il.add(new FrameNode(F_FULL, 8, innerLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new JumpInsnNode(IF_ICMPGE, lAfterInner));

        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, part));
        il.add(new VarInsnNode(ASTORE, 8));

        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEINTERFACE, part, "isNotVisited", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lSkip));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEINTERFACE, part, "setVisited", "()V", true));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, deque, "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));

        il.add(lSkip);
        il.add(new FrameNode(F_FULL, 8, innerLocals, 0, new Object[0]));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(GOTO, lInner));

        il.add(lAfterInner);
        il.add(new FrameNode(F_FULL, 5, outerLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, deque, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lOuter));
        il.add(new InsnNode(RETURN));
        return true;
    }

    // ==================== 3. Powah Patches ====================

    private static boolean patchPowahPacketReach(ClassNode cn) {
        String sp = "net/minecraft/server/level/ServerPlayer";
        String slvl = "net/minecraft/server/level/ServerLevel";
        String lvl = "net/minecraft/world/level/Level";
        String pos = "net/minecraft/core/BlockPos";
        String be = "net/minecraft/world/level/block/entity/BlockEntity";
        String helperName = "oalgo$s50GetReachableBlockEntity";
        String helperDesc = "(L" + sp + ";L" + pos + ";)L" + be + ";";

        MethodNode mn = reqMethod(cn, "handleOnServer", "(L" + sp + ";)V");

        // Pattern: aload 1; invokevirtual ServerPlayer.level()ServerLevel; aload 0; getfield pos; invokestatic oalgo$getLoadedBlockEntity
        boolean found = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mLvl
                    && mLvl.getOpcode() == INVOKEVIRTUAL
                    && sp.equals(mLvl.owner)
                    && "level".equals(mLvl.name)) {
                AbstractInsnNode a1 = nextReal(mLvl);
                AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                AbstractInsnNode a3 = a2 != null ? nextReal(a2) : null;
                if (a1 instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0
                        && a2 instanceof FieldInsnNode fPos && fPos.getOpcode() == GETFIELD && "pos".equals(fPos.name)
                        && a3 instanceof MethodInsnNode mGet && mGet.getOpcode() == INVOKESTATIC
                        && "oalgo$getLoadedBlockEntity".equals(mGet.name)) {
                    mn.instructions.remove(mLvl);
                    mGet.owner = cn.name;
                    mGet.name = helperName;
                    mGet.desc = helperDesc;
                    found = true;
                    break;
                }
            }
        }
        if (!found) return false;

        if (!hasMethod(cn, helperName, helperDesc)) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    helperName, helperDesc, null, null);
            LabelNode lNull = new LabelNode();
            h.instructions.add(new VarInsnNode(ALOAD, 0));
            h.instructions.add(new JumpInsnNode(IFNULL, lNull));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new JumpInsnNode(IFNULL, lNull));
            h.instructions.add(new VarInsnNode(ALOAD, 0));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new LdcInsnNode(4.0d));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, sp, "isWithinBlockInteractionRange",
                    "(L" + pos + ";D)Z", false));
            h.instructions.add(new JumpInsnNode(IFEQ, lNull));
            h.instructions.add(new VarInsnNode(ALOAD, 0));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, sp, "level", "()L" + slvl + ";", false));
            h.instructions.add(new VarInsnNode(ASTORE, 2));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new JumpInsnNode(IFNULL, lNull));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, lvl, "isLoaded", "(L" + pos + ";)Z", false));
            h.instructions.add(new JumpInsnNode(IFEQ, lNull));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, lvl, "getBlockEntity", "(L" + pos + ";)L" + be + ";", false));
            h.instructions.add(new InsnNode(ARETURN));
            h.instructions.add(lNull);
            h.instructions.add(new FrameNode(F_FULL, 2, new Object[]{sp, pos}, 0, new Object[0]));
            h.instructions.add(new InsnNode(ACONST_NULL));
            h.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(h);
        }
        return true;
    }

    private static boolean patchPowahRodSetOrbPos(ClassNode cn) {
        String self = "owmii/powah/block/energizing/EnergizingRodBlock";
        String rod = "owmii/powah/block/energizing/EnergizingRodBlockEntity";
        String orb = "owmii/powah/block/energizing/EnergizingOrbBlockEntity";
        String lvl = "net/minecraft/world/level/Level";
        String pos = "net/minecraft/core/BlockPos";
        String mut = "net/minecraft/core/BlockPos$MutableBlockPos";
        String be = "net/minecraft/world/level/block/entity/BlockEntity";

        MethodNode mn = reqMethod(cn, "setOrbPos", "(L" + lvl + ";L" + pos + ";L" + rod + ";)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lDx = new LabelNode();
        LabelNode lDy = new LabelNode();
        LabelNode lDz = new LabelNode();
        LabelNode lNextZ = new LabelNode();
        LabelNode lNextY = new LabelNode();

        // if (level == null || pos == null || rod == null) return;
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lRet));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lRet));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lRet));

        // int r = Powah.config().general.energizing_range;
        il.add(new MethodInsnNode(INVOKESTATIC, "owmii/powah/Powah", "config", "()Lowmii/powah/config/v2/PowahConfig;", false));
        il.add(new FieldInsnNode(GETFIELD, "owmii/powah/config/v2/PowahConfig", "general", "Lowmii/powah/config/v2/PowahConfig$General;"));
        il.add(new FieldInsnNode(GETFIELD, "owmii/powah/config/v2/PowahConfig$General", "energizing_range", "I"));
        il.add(new VarInsnNode(ISTORE, 4)); // r

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getX", "()I", false));
        il.add(new VarInsnNode(ISTORE, 5)); // cx
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getY", "()I", false));
        il.add(new VarInsnNode(ISTORE, 6)); // cy
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getZ", "()I", false));
        il.add(new VarInsnNode(ISTORE, 7)); // cz

        il.add(new TypeInsnNode(NEW, mut));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, mut, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 8)); // mut

        Object[] dxLocals = new Object[]{self, lvl, pos, rod, INTEGER, INTEGER, INTEGER, INTEGER, mut, INTEGER};
        Object[] dyLocals = new Object[]{self, lvl, pos, rod, INTEGER, INTEGER, INTEGER, INTEGER, mut, INTEGER, INTEGER};
        Object[] dzLocals = new Object[]{self, lvl, pos, rod, INTEGER, INTEGER, INTEGER, INTEGER, mut, INTEGER, INTEGER, INTEGER};

        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 9)); // dx

        il.add(lDx);
        il.add(new FrameNode(F_FULL, 10, dxLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGT, lRet));

        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 10)); // dy

        il.add(lDy);
        il.add(new FrameNode(F_FULL, 11, dyLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGT, lNextY));

        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 11)); // dz

        il.add(lDz);
        il.add(new FrameNode(F_FULL, 12, dzLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGT, lNextZ));

        // mut.set(cx+dx, cy+dy, cz+dz)
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new InsnNode(IADD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, mut, "set", "(III)L" + mut + ";", false));
        il.add(new InsnNode(POP));

        // skip BlockPos.ZERO (matches original behavior)
        LabelNode lCheckLoaded = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getX", "()I", false));
        il.add(new JumpInsnNode(IFNE, lCheckLoaded));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getY", "()I", false));
        il.add(new JumpInsnNode(IFNE, lCheckLoaded));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getZ", "()I", false));
        il.add(new JumpInsnNode(IFEQ, lNextZ)); // Wait: jump to dz++ not lNextZ!

        // Let's use explicit lStepZ label!
        LabelNode lStepZ = new LabelNode();
        // Fix the previous jump target to lStepZ:
        ((JumpInsnNode) il.getLast()).label = lStepZ;

        il.add(lCheckLoaded);
        il.add(new FrameNode(F_FULL, 12, dzLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lvl, "isLoaded", "(L" + pos + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lStepZ));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lvl, "getBlockEntity", "(L" + pos + ";)L" + be + ";", false));
        il.add(new TypeInsnNode(INSTANCEOF, orb));
        il.add(new JumpInsnNode(IFEQ, lStepZ));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, mut, "immutable", "()L" + pos + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, rod, "setOrbPos", "(L" + pos + ";)V", false));
        il.add(new InsnNode(RETURN));

        il.add(lStepZ);
        il.add(new FrameNode(F_FULL, 12, dzLocals, 0, new Object[0]));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(GOTO, lDz));

        il.add(lNextZ);
        il.add(new FrameNode(F_FULL, 11, dyLocals, 0, new Object[0]));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(GOTO, lDy));

        il.add(lNextY);
        il.add(new FrameNode(F_FULL, 10, dxLocals, 0, new Object[0]));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lDx));

        il.add(lRet);
        il.add(new FrameNode(F_FULL, 4, new Object[]{self, lvl, pos, rod}, 0, new Object[0]));
        il.add(new InsnNode(RETURN));
        return true;
    }

    private static boolean patchPowahOrbPreRemove(ClassNode cn) {
        String self = "owmii/powah/block/energizing/EnergizingOrbBlockEntity";
        String sup = "owmii/powah/lib/block/PowahBaseTickingBlockEntity";
        String rod = "owmii/powah/block/energizing/EnergizingRodBlockEntity";
        String orbBlk = "owmii/powah/block/energizing/EnergizingOrbBlock";
        String lvl = "net/minecraft/world/level/Level";
        String pos = "net/minecraft/core/BlockPos";
        String mut = "net/minecraft/core/BlockPos$MutableBlockPos";
        String bs = "net/minecraft/world/level/block/state/BlockState";
        String be = "net/minecraft/world/level/block/entity/BlockEntity";

        MethodNode mn = reqMethod(cn, "preRemoveSideEffects", "(L" + pos + ";L" + bs + ";)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();

        // super.preRemoveSideEffects(pos, state);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, sup, "preRemoveSideEffects", "(L" + pos + ";L" + bs + ";)V", false));

        // Level level = this.getLevel(); if (level == null) return;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, self, "getLevel", "()L" + lvl + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lRet));

        // int r = Powah.config().general.energizing_range;
        il.add(new MethodInsnNode(INVOKESTATIC, "owmii/powah/Powah", "config", "()Lowmii/powah/config/v2/PowahConfig;", false));
        il.add(new FieldInsnNode(GETFIELD, "owmii/powah/config/v2/PowahConfig", "general", "Lowmii/powah/config/v2/PowahConfig$General;"));
        il.add(new FieldInsnNode(GETFIELD, "owmii/powah/config/v2/PowahConfig$General", "energizing_range", "I"));
        il.add(new VarInsnNode(ISTORE, 4)); // r

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getX", "()I", false));
        il.add(new VarInsnNode(ISTORE, 5)); // cx
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getY", "()I", false));
        il.add(new VarInsnNode(ISTORE, 6)); // cy
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getZ", "()I", false));
        il.add(new VarInsnNode(ISTORE, 7)); // cz

        il.add(new TypeInsnNode(NEW, mut));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, mut, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 8)); // mut

        // Helper for 2 passes (pass=0 detach rods, pass=1 trigger nearby orb search)
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 9)); // pass

        Object[] passLocals = new Object[]{self, pos, bs, lvl, INTEGER, INTEGER, INTEGER, INTEGER, mut, INTEGER};
        Object[] dxLocals = new Object[]{self, pos, bs, lvl, INTEGER, INTEGER, INTEGER, INTEGER, mut, INTEGER, INTEGER};
        Object[] dyLocals = new Object[]{self, pos, bs, lvl, INTEGER, INTEGER, INTEGER, INTEGER, mut, INTEGER, INTEGER, INTEGER};
        Object[] dzLocals = new Object[]{self, pos, bs, lvl, INTEGER, INTEGER, INTEGER, INTEGER, mut, INTEGER, INTEGER, INTEGER, INTEGER};

        LabelNode lPass = new LabelNode();
        LabelNode lDx = new LabelNode();
        LabelNode lDy = new LabelNode();
        LabelNode lDz = new LabelNode();
        LabelNode lBody = new LabelNode();
        LabelNode lPass1 = new LabelNode();
        LabelNode lStepZ = new LabelNode();
        LabelNode lStepY = new LabelNode();
        LabelNode lStepX = new LabelNode();

        il.add(lPass);
        il.add(new FrameNode(F_FULL, 10, passLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(ICONST_2));
        il.add(new JumpInsnNode(IF_ICMPGE, lRet));

        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 10)); // dx

        il.add(lDx);
        il.add(new FrameNode(F_FULL, 11, dxLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGT, lStepX));

        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 11)); // dy

        il.add(lDy);
        il.add(new FrameNode(F_FULL, 12, dyLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGT, lStepY));

        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 12)); // dz

        il.add(lDz);
        il.add(new FrameNode(F_FULL, 13, dzLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGT, lStepZ));

        // skip (0,0,0) offset (self)
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new JumpInsnNode(IFNE, lBody));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new JumpInsnNode(IFNE, lBody));
        il.add(new VarInsnNode(ILOAD, 12));
        LabelNode lIncZ = new LabelNode();
        il.add(new JumpInsnNode(IFEQ, lIncZ));

        il.add(lBody);
        il.add(new FrameNode(F_FULL, 13, dzLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new InsnNode(IADD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, mut, "set", "(III)L" + mut + ";", false));
        il.add(new InsnNode(POP));

        // if (!level.isLoaded(mut)) continue;
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lvl, "isLoaded", "(L" + pos + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lIncZ));

        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new JumpInsnNode(IFNE, lPass1));

        // Pass 0: detach rods linked to pos
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lvl, "getBlockEntity", "(L" + pos + ";)L" + be + ";", false));
        il.add(new VarInsnNode(ASTORE, 13));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new TypeInsnNode(INSTANCEOF, rod));
        il.add(new JumpInsnNode(IFEQ, lIncZ));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new TypeInsnNode(CHECKCAST, rod));
        il.add(new VarInsnNode(ASTORE, 14));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 14));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, rod, "getOrbPos", "()L" + pos + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lIncZ));
        il.add(new VarInsnNode(ALOAD, 14));
        il.add(new FieldInsnNode(GETSTATIC, pos, "ZERO", "L" + pos + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, rod, "setOrbPos", "(L" + pos + ";)V", false));
        il.add(new JumpInsnNode(GOTO, lIncZ));

        // Pass 1: trigger nearby orb.search(level, mut.immutable())
        il.add(lPass1);
        il.add(new FrameNode(F_FULL, 13, dzLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lvl, "getBlockState", "(L" + pos + ";)L" + bs + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bs, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new VarInsnNode(ASTORE, 13));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new TypeInsnNode(INSTANCEOF, orbBlk));
        il.add(new JumpInsnNode(IFEQ, lIncZ));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new TypeInsnNode(CHECKCAST, orbBlk));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, mut, "immutable", "()L" + pos + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, orbBlk, "search", "(L" + lvl + ";L" + pos + ";)V", false));

        il.add(lIncZ);
        il.add(new FrameNode(F_FULL, 13, dzLocals, 0, new Object[0]));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(GOTO, lDz));

        il.add(lStepZ);
        il.add(new FrameNode(F_FULL, 12, dyLocals, 0, new Object[0]));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(GOTO, lDy));

        il.add(lStepY);
        il.add(new FrameNode(F_FULL, 11, dxLocals, 0, new Object[0]));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(GOTO, lDx));

        il.add(lStepX);
        il.add(new FrameNode(F_FULL, 10, passLocals, 0, new Object[0]));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lPass));

        il.add(lRet);
        il.add(new FrameNode(F_FULL, 3, new Object[]{self, pos, bs}, 0, new Object[0]));
        il.add(new InsnNode(RETURN));
        return true;
    }

    private static boolean patchPowahRodRenderer(ClassNode cn) {
        String hand = "net/minecraft/world/InteractionHand";
        MethodNode mn = reqMethod(cn, "extractRenderState",
                "(Lowmii/powah/block/energizing/EnergizingRodBlockEntity;Lowmii/powah/client/render/tile/EnergizingRodRendererState;FLnet/minecraft/world/phys/Vec3;Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V");

        addLazyEnumHelper(cn, "oalgo$s50Hands", "oalgo$s50GetHands", hand);

        int count = 0;
        boolean pastFirstPlayerLoad = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && hand.equals(mi.owner)
                    && "values".equals(mi.name)
                    && ("()[L" + hand + ";").equals(mi.desc)) {
                mi.owner = cn.name;
                mi.name = "oalgo$s50GetHands";
                count++;
                pastFirstPlayerLoad = true;
            } else if (pastFirstPlayerLoad
                    && n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && "net/minecraft/client/Minecraft".equals(mi.owner)
                    && "getInstance".equals(mi.name)) {
                AbstractInsnNode f = nextReal(mi);
                if (f instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD && "player".equals(fi.name)) {
                    next = f.getNext();
                    mn.instructions.insertBefore(mi, new VarInsnNode(ALOAD, 7));
                    mn.instructions.remove(mi);
                    mn.instructions.remove(fi);
                    count++;
                }
            }
            n = next;
        }
        return count >= 1;
    }

    private static boolean patchPowahEnergyUtil(ClassNode cn) {
        String lvl = "net/minecraft/world/level/Level";
        String pos = "net/minecraft/core/BlockPos";
        String dir = "net/minecraft/core/Direction";
        String tx = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
        String cap = "net/neoforged/neoforge/capabilities/Capabilities$Energy";
        String bcap = "net/neoforged/neoforge/capabilities/BlockCapability";
        String eh = "net/neoforged/neoforge/transfer/energy/EnergyHandler";

        MethodNode mn = reqMethod(cn, "pushEnergy",
                "(L" + lvl + ";L" + pos + ";L" + dir + ";JL" + tx + ";)J");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lZero = new LabelNode();

        // if (level == null || amount <= 0L) return 0L;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lZero));
        il.add(new VarInsnNode(LLOAD, 3));
        il.add(new InsnNode(LCONST_0));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFLE, lZero));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETSTATIC, cap, "BLOCK", "L" + bcap + ";"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lvl, "getCapability",
                "(L" + bcap + ";L" + pos + ";Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, eh));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNULL, lZero));

        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(LLOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, "com/google/common/primitives/Ints", "saturatedCast", "(J)I", false));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, eh, "insert", "(IL" + tx + ";)I", true));
        il.add(new InsnNode(I2L));
        il.add(new InsnNode(LRETURN));

        il.add(lZero);
        il.add(new FrameNode(F_FULL, 5, new Object[]{lvl, pos, dir, LONG, tx}, 0, new Object[0]));
        il.add(new InsnNode(LCONST_0));
        il.add(new InsnNode(LRETURN));
        return true;
    }

    private static boolean patchPowahCablePushEnergy(ClassNode cn) {
        String self = "owmii/powah/block/cable/CableBlockEntity";
        String slvl = "net/minecraft/server/level/ServerLevel";
        String tx = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
        String dir = "net/minecraft/core/Direction";
        String pos = "net/minecraft/core/BlockPos";
        String cap = "net/neoforged/neoforge/capabilities/Capabilities$Energy";
        String bcap = "net/neoforged/neoforge/capabilities/BlockCapability";
        String eh = "net/neoforged/neoforge/transfer/energy/EnergyHandler";
        String energy = "owmii/powah/lib/logistics/energy/Energy";

        // Add zero-alloc steady-state helper oalgo$s50ReceiveSide(ServerLevel, Direction, long, TransactionContext)J
        String recName = "oalgo$s50ReceiveSide";
        String recDesc = "(L" + slvl + ";L" + dir + ";JL" + tx + ";)J";
        if (!hasMethod(cn, recName, recDesc)) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, recName, recDesc, null, null);
            LabelNode lHaveCache = new LabelNode();
            LabelNode lZero = new LabelNode();
            // locals: 0=this, 1=level, 2=side, 3=amount(J), 5=tx, 6=opp(Direction), 7=idx(I), 8=cache(BCC), 9=eh
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dir, "getOpposite", "()L" + dir + ";", false));
            h.instructions.add(new VarInsnNode(ASTORE, 6));
            h.instructions.add(new VarInsnNode(ALOAD, 6));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dir, "ordinal", "()I", false));
            h.instructions.add(new VarInsnNode(ISTORE, 7));

            h.instructions.add(new VarInsnNode(ALOAD, 0));
            h.instructions.add(new FieldInsnNode(GETFIELD, self, "capabilityCaches", "[L" + BCC + ";"));
            h.instructions.add(new VarInsnNode(ILOAD, 7));
            h.instructions.add(new InsnNode(AALOAD));
            h.instructions.add(new VarInsnNode(ASTORE, 8));
            h.instructions.add(new VarInsnNode(ALOAD, 8));
            h.instructions.add(new JumpInsnNode(IFNONNULL, lHaveCache));

            // Cache miss: compute worldPosition.relative(side) ONCE and store cache
            h.instructions.add(new FieldInsnNode(GETSTATIC, cap, "BLOCK", "L" + bcap + ";"));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new VarInsnNode(ALOAD, 0));
            h.instructions.add(new FieldInsnNode(GETFIELD, self, "worldPosition", "L" + pos + ";"));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "relative", "(L" + dir + ";)L" + pos + ";", false));
            h.instructions.add(new VarInsnNode(ALOAD, 6));
            h.instructions.add(new MethodInsnNode(INVOKESTATIC, BCC, "create",
                    "(L" + bcap + ";L" + slvl + ";L" + pos + ";Ljava/lang/Object;)L" + BCC + ";", false));
            h.instructions.add(new VarInsnNode(ASTORE, 8));
            h.instructions.add(new VarInsnNode(ALOAD, 0));
            h.instructions.add(new FieldInsnNode(GETFIELD, self, "capabilityCaches", "[L" + BCC + ";"));
            h.instructions.add(new VarInsnNode(ILOAD, 7));
            h.instructions.add(new VarInsnNode(ALOAD, 8));
            h.instructions.add(new InsnNode(AASTORE));

            h.instructions.add(lHaveCache);
            h.instructions.add(new FrameNode(F_FULL, 8,
                    new Object[]{self, slvl, dir, LONG, tx, dir, INTEGER, BCC}, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(ALOAD, 8));
            h.instructions.add(new MethodInsnNode(INVOKESTATIC, self, "oalgo$srvhh04SafeCapGet",
                    "(L" + BCC + ";)Ljava/lang/Object;", false));
            h.instructions.add(new TypeInsnNode(CHECKCAST, eh));
            h.instructions.add(new VarInsnNode(ASTORE, 9));
            h.instructions.add(new VarInsnNode(ALOAD, 9));
            h.instructions.add(new JumpInsnNode(IFNULL, lZero));
            h.instructions.add(new VarInsnNode(ALOAD, 9));
            h.instructions.add(new VarInsnNode(LLOAD, 3));
            h.instructions.add(new MethodInsnNode(INVOKESTATIC, "com/google/common/primitives/Ints", "saturatedCast", "(J)I", false));
            h.instructions.add(new VarInsnNode(ALOAD, 5));
            h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, eh, "insert", "(IL" + tx + ";)I", true));
            h.instructions.add(new InsnNode(I2L));
            h.instructions.add(new InsnNode(LRETURN));

            h.instructions.add(lZero);
            h.instructions.add(new FrameNode(F_FULL, 8,
                    new Object[]{self, slvl, dir, LONG, tx, dir, INTEGER, BCC}, 0, new Object[0]));
            h.instructions.add(new InsnNode(LCONST_0));
            h.instructions.add(new InsnNode(LRETURN));
            cn.methods.add(h);
        }

        // Rewrite pushEnergy(ServerLevel, long, TransactionContext, Direction, CableBlockEntity)J
        MethodNode mn = reqMethod(cn, "pushEnergy",
                "(L" + slvl + ";JL" + tx + ";L" + dir + ";L" + self + ";)J");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lHasSrc = new LabelNode();
        LabelNode lInitLoop = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lCheckSrc = new LabelNode();
        LabelNode lDoReceive = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lEnd = new LabelNode();

        // params: 0=this, 1=level, 2=maxReceive(J), 4=tx, 5=direction, 6=sourceCable
        // locals: 7=transferred(J), 9=tickCount(I), 10=maxExtract(J), 12=selfX(I), 13=selfY(I), 14=selfZ(I),
        //         15=srcX(I), 16=srcY(I), 17=srcZ(I), 18=i(I), 19=side(Direction), 20=amount(J)
        il.add(new InsnNode(LCONST_0));
        il.add(new VarInsnNode(LSTORE, 7));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, slvl, "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "getTickCount", "()I", false));
        il.add(new VarInsnNode(ISTORE, 9));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, self, "getEnergy", "()L" + energy + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, energy, "getMaxExtract", "()J", false));
        il.add(new VarInsnNode(LSTORE, 10));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "worldPosition", "L" + pos + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getX", "()I", false));
        il.add(new VarInsnNode(ISTORE, 12));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "worldPosition", "L" + pos + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getY", "()I", false));
        il.add(new VarInsnNode(ISTORE, 13));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "worldPosition", "L" + pos + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getZ", "()I", false));
        il.add(new VarInsnNode(ISTORE, 14));

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 15));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 16));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 17));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, lInitLoop));

        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, self, "getBlockPos", "()L" + pos + ";", false));
        il.add(new VarInsnNode(ASTORE, 19)); // temp BlockPos
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getX", "()I", false));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, dir, "getStepX", "()I", false));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 15));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getY", "()I", false));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, dir, "getStepY", "()I", false));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 16));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "getZ", "()I", false));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, dir, "getStepZ", "()I", false));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 17));

        Object[] preLoopLocals = new Object[]{
            self, slvl, LONG, tx, dir, self, LONG, INTEGER, LONG,
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        };
        Object[] loopLocals = new Object[]{
            self, slvl, LONG, tx, dir, self, LONG, INTEGER, LONG,
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        };
        Object[] bodyLocals = new Object[]{
            self, slvl, LONG, tx, dir, self, LONG, INTEGER, LONG,
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, dir, LONG
        };

        il.add(lInitLoop);
        il.add(new FrameNode(F_FULL, 15, preLoopLocals, 0, new Object[0]));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 18));

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, 16, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new IntInsnNode(BIPUSH, 6));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));

        // Direction side = Direction.from3DDataValue((i + tickCount) % 6);
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(IADD));
        il.add(new IntInsnNode(BIPUSH, 6));
        il.add(new InsnNode(IREM));
        il.add(new MethodInsnNode(INVOKESTATIC, dir, "from3DDataValue", "(I)L" + dir + ";", false));
        il.add(new VarInsnNode(ASTORE, 19));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "energySides", "Ljava/util/EnumSet;"));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/EnumSet", "contains", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));

        // long amount = Math.min(maxReceive - transferred, maxExtract);
        il.add(new VarInsnNode(LLOAD, 2));
        il.add(new VarInsnNode(LLOAD, 7));
        il.add(new InsnNode(LSUB));
        il.add(new VarInsnNode(LLOAD, 10));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(JJ)J", false));
        il.add(new VarInsnNode(LSTORE, 20));
        il.add(new VarInsnNode(LLOAD, 20));
        il.add(new InsnNode(LCONST_0));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFLE, lEnd));

        // if (sourceCable.equals(this) && side.equals(direction)) continue;
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lCheckSrc));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, dir, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFNE, lNext));

        il.add(lCheckSrc);
        il.add(new FrameNode(F_FULL, 18, bodyLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, self, "canExtractEnergy", "(L" + dir + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));

        // Zero-alloc coordinate comparison instead of BlockPos.relative().equals(BlockPos.relative())
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, lDoReceive));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, dir, "getStepX", "()I", false));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new JumpInsnNode(IF_ICMPNE, lDoReceive));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, dir, "getStepY", "()I", false));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new JumpInsnNode(IF_ICMPNE, lDoReceive));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, dir, "getStepZ", "()I", false));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 17));
        il.add(new JumpInsnNode(IF_ICMPEQ, lNext));

        il.add(lDoReceive);
        il.add(new FrameNode(F_FULL, 18, bodyLocals, 0, new Object[0]));
        il.add(new VarInsnNode(LLOAD, 7));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(LLOAD, 20));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, self, recName, recDesc, false));
        il.add(new InsnNode(LADD));
        il.add(new VarInsnNode(LSTORE, 7));

        il.add(lNext);
        il.add(new FrameNode(F_FULL, 16, loopLocals, 0, new Object[0]));
        il.add(new IincInsnNode(18, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lEnd);
        il.add(new FrameNode(F_FULL, 16, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(LLOAD, 7));
        il.add(new InsnNode(LRETURN));
        return true;
    }

    private static boolean patchPowahCableGetShape(ClassNode cn) {
        String self = "owmii/powah/block/cable/CableBlock";
        String bs = "net/minecraft/world/level/block/state/BlockState";
        String bg = "net/minecraft/world/level/BlockGetter";
        String lvl = "net/minecraft/world/level/Level";
        String pos = "net/minecraft/core/BlockPos";
        String ctx = "net/minecraft/world/phys/shapes/CollisionContext";
        String vs = "net/minecraft/world/phys/shapes/VoxelShape";
        String vsArr = "[L" + vs + ";";
        String shapes = "net/minecraft/world/phys/shapes/Shapes";
        String prop = "net/minecraft/world/level/block/state/properties/Property";
        String bprop = "net/minecraft/world/level/block/state/properties/BooleanProperty";
        String dir = "net/minecraft/core/Direction";

        String cacheField = "oalgo$s50ShapeCache";
        if (!hasField(cn, cacheField, vsArr)) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                    cacheField, vsArr, null, null));
        }

        // Helper: private static VoxelShape oalgo$s50GetCableShape(int mask)
        String helperName = "oalgo$s50GetCableShape";
        String helperDesc = "(I)L" + vs + ";";
        if (!hasMethod(cn, helperName, helperDesc)) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    helperName, helperDesc, null, null);
            LabelNode lHaveArr = new LabelNode();
            LabelNode lMiss = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lSkip = new LabelNode();
            LabelNode lDone = new LabelNode();

            h.instructions.add(new FieldInsnNode(GETSTATIC, self, cacheField, vsArr));
            h.instructions.add(new VarInsnNode(ASTORE, 1));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new JumpInsnNode(IFNONNULL, lHaveArr));
            h.instructions.add(new IntInsnNode(BIPUSH, 64));
            h.instructions.add(new TypeInsnNode(ANEWARRAY, vs));
            h.instructions.add(new VarInsnNode(ASTORE, 1));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new FieldInsnNode(PUTSTATIC, self, cacheField, vsArr));

            h.instructions.add(lHaveArr);
            h.instructions.add(new FrameNode(F_FULL, 2, new Object[]{INTEGER, vsArr}, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new VarInsnNode(ILOAD, 0));
            h.instructions.add(new InsnNode(AALOAD));
            h.instructions.add(new VarInsnNode(ASTORE, 2));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new JumpInsnNode(IFNULL, lMiss));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new InsnNode(ARETURN));

            h.instructions.add(lMiss);
            h.instructions.add(new FrameNode(F_FULL, 3, new Object[]{INTEGER, vsArr, vs}, 0, new Object[0]));
            h.instructions.add(new FieldInsnNode(GETSTATIC, self, "CABLE", "L" + vs + ";"));
            h.instructions.add(new VarInsnNode(ASTORE, 2));
            h.instructions.add(new InsnNode(ICONST_0));
            h.instructions.add(new VarInsnNode(ISTORE, 3));

            Object[] loopLocals = new Object[]{INTEGER, vsArr, vs, INTEGER};
            h.instructions.add(lLoop);
            h.instructions.add(new FrameNode(F_FULL, 4, loopLocals, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(ILOAD, 3));
            h.instructions.add(new IntInsnNode(BIPUSH, 6));
            h.instructions.add(new JumpInsnNode(IF_ICMPGE, lDone));
            h.instructions.add(new VarInsnNode(ILOAD, 0));
            h.instructions.add(new InsnNode(ICONST_1));
            h.instructions.add(new VarInsnNode(ILOAD, 3));
            h.instructions.add(new InsnNode(ISHL));
            h.instructions.add(new InsnNode(IAND));
            h.instructions.add(new JumpInsnNode(IFEQ, lSkip));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new FieldInsnNode(GETSTATIC, self, "MULTIPART", vsArr));
            h.instructions.add(new VarInsnNode(ILOAD, 3));
            h.instructions.add(new InsnNode(AALOAD));
            h.instructions.add(new MethodInsnNode(INVOKESTATIC, shapes, "or", "(L" + vs + ";L" + vs + ";)L" + vs + ";", false));
            h.instructions.add(new VarInsnNode(ASTORE, 2));
            h.instructions.add(lSkip);
            h.instructions.add(new FrameNode(F_FULL, 4, loopLocals, 0, new Object[0]));
            h.instructions.add(new IincInsnNode(3, 1));
            h.instructions.add(new JumpInsnNode(GOTO, lLoop));

            h.instructions.add(lDone);
            h.instructions.add(new FrameNode(F_FULL, 4, loopLocals, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new VarInsnNode(ILOAD, 0));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new InsnNode(AASTORE));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(h);
        }

        MethodNode mn = reqMethod(cn, "getShape", "(L" + bs + ";L" + bg + ";L" + pos + ";L" + ctx + ";)L" + vs + ";");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lNotLevel = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new TypeInsnNode(INSTANCEOF, lvl));
        il.add(new JumpInsnNode(IFEQ, lNotLevel));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new TypeInsnNode(CHECKCAST, lvl));
        il.add(new VarInsnNode(ASTORE, 5)); // Level
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 6)); // mask

        String[] props = {"NORTH", "EAST", "SOUTH", "WEST", "UP", "DOWN"};
        Object[] maskLocals = new Object[]{self, bs, bg, pos, ctx, lvl, INTEGER};
        for (int bit = 0; bit < 6; bit++) {
            LabelNode lSet = new LabelNode();
            LabelNode lNextBit = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETSTATIC, self, props[bit], "L" + bprop + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, bs, "getValue", "(L" + prop + ";)Ljava/lang/Comparable;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lSet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(GETSTATIC, dir, props[bit], "L" + dir + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, self, "canConnectEnergy", "(L" + lvl + ";L" + pos + ";L" + dir + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lNextBit));

            il.add(lSet);
            il.add(new FrameNode(F_FULL, 7, maskLocals, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new IntInsnNode(BIPUSH, 1 << bit));
            il.add(new InsnNode(IOR));
            il.add(new VarInsnNode(ISTORE, 6));

            il.add(lNextBit);
            il.add(new FrameNode(F_FULL, 7, maskLocals, 0, new Object[0]));
        }

        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new MethodInsnNode(INVOKESTATIC, self, helperName, helperDesc, false));
        il.add(new InsnNode(ARETURN));

        il.add(lNotLevel);
        il.add(new FrameNode(F_FULL, 5, new Object[]{self, bs, bg, pos, ctx}, 0, new Object[0]));
        il.add(new FieldInsnNode(GETSTATIC, self, "CABLE", "L" + vs + ";"));
        il.add(new InsnNode(ARETURN));
        return true;
    }

    // ==================== 4. FluxNetworks Patches ====================

    private static boolean patchFluxConnectorGetShape(ClassNode cn, String centerFieldName) {
        String self = cn.name;
        String bs = "net/minecraft/world/level/block/state/BlockState";
        String bg = "net/minecraft/world/level/BlockGetter";
        String pos = "net/minecraft/core/BlockPos";
        String ctx = "net/minecraft/world/phys/shapes/CollisionContext";
        String vs = "net/minecraft/world/phys/shapes/VoxelShape";
        String vsArr = "[L" + vs + ";";
        String shapes = "net/minecraft/world/phys/shapes/Shapes";
        String fshapes = "sonar/fluxnetworks/common/util/FluxShapes";
        String prop = "net/minecraft/world/level/block/state/properties/Property";
        String bpropArr = "[Lnet/minecraft/world/level/block/state/properties/BooleanProperty;";

        String cacheField = "oalgo$s50ShapeCache";
        if (!hasField(cn, cacheField, vsArr)) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                    cacheField, vsArr, null, null));
        }

        String helperName = "oalgo$s50GetCachedShape";
        String helperDesc = "(I)L" + vs + ";";
        if (!hasMethod(cn, helperName, helperDesc)) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    helperName, helperDesc, null, null);
            LabelNode lHaveArr = new LabelNode();
            LabelNode lMiss = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lSkip = new LabelNode();
            LabelNode lDone = new LabelNode();

            h.instructions.add(new FieldInsnNode(GETSTATIC, self, cacheField, vsArr));
            h.instructions.add(new VarInsnNode(ASTORE, 1));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new JumpInsnNode(IFNONNULL, lHaveArr));
            h.instructions.add(new IntInsnNode(BIPUSH, 64));
            h.instructions.add(new TypeInsnNode(ANEWARRAY, vs));
            h.instructions.add(new VarInsnNode(ASTORE, 1));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new FieldInsnNode(PUTSTATIC, self, cacheField, vsArr));

            h.instructions.add(lHaveArr);
            h.instructions.add(new FrameNode(F_FULL, 2, new Object[]{INTEGER, vsArr}, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new VarInsnNode(ILOAD, 0));
            h.instructions.add(new InsnNode(AALOAD));
            h.instructions.add(new VarInsnNode(ASTORE, 2));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new JumpInsnNode(IFNULL, lMiss));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new InsnNode(ARETURN));

            h.instructions.add(lMiss);
            h.instructions.add(new FrameNode(F_FULL, 3, new Object[]{INTEGER, vsArr, vs}, 0, new Object[0]));
            h.instructions.add(new FieldInsnNode(GETSTATIC, fshapes, centerFieldName, "L" + vs + ";"));
            h.instructions.add(new VarInsnNode(ASTORE, 2));
            h.instructions.add(new InsnNode(ICONST_0));
            h.instructions.add(new VarInsnNode(ISTORE, 3));

            Object[] loopLocals = new Object[]{INTEGER, vsArr, vs, INTEGER};
            h.instructions.add(lLoop);
            h.instructions.add(new FrameNode(F_FULL, 4, loopLocals, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(ILOAD, 3));
            h.instructions.add(new IntInsnNode(BIPUSH, 6));
            h.instructions.add(new JumpInsnNode(IF_ICMPGE, lDone));
            h.instructions.add(new VarInsnNode(ILOAD, 0));
            h.instructions.add(new InsnNode(ICONST_1));
            h.instructions.add(new VarInsnNode(ILOAD, 3));
            h.instructions.add(new InsnNode(ISHL));
            h.instructions.add(new InsnNode(IAND));
            h.instructions.add(new JumpInsnNode(IFEQ, lSkip));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new FieldInsnNode(GETSTATIC, fshapes, "CONNECTORS_ROTATED_VOXELS", vsArr));
            h.instructions.add(new VarInsnNode(ILOAD, 3));
            h.instructions.add(new InsnNode(AALOAD));
            h.instructions.add(new MethodInsnNode(INVOKESTATIC, shapes, "or", "(L" + vs + ";L" + vs + ";)L" + vs + ";", false));
            h.instructions.add(new VarInsnNode(ASTORE, 2));
            h.instructions.add(lSkip);
            h.instructions.add(new FrameNode(F_FULL, 4, loopLocals, 0, new Object[0]));
            h.instructions.add(new IincInsnNode(3, 1));
            h.instructions.add(new JumpInsnNode(GOTO, lLoop));

            h.instructions.add(lDone);
            h.instructions.add(new FrameNode(F_FULL, 4, loopLocals, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new VarInsnNode(ILOAD, 0));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new InsnNode(AASTORE));
            h.instructions.add(new VarInsnNode(ALOAD, 2));
            h.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(h);
        }

        MethodNode mn = reqMethod(cn, "getShape", "(L" + bs + ";L" + bg + ";L" + pos + ";L" + ctx + ";)L" + vs + ";");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5)); // mask
        il.add(new FieldInsnNode(GETSTATIC, self, "SIDES_CONNECTED", bpropArr));
        il.add(new VarInsnNode(ASTORE, 6)); // props
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 7)); // i

        Object[] loopLocals = new Object[]{self, bs, bg, pos, ctx, INTEGER, bpropArr, INTEGER};
        il.add(lLoop);
        il.add(new FrameNode(F_FULL, 8, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new IntInsnNode(BIPUSH, 6));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new InsnNode(AALOAD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bs, "getValue", "(L" + prop + ";)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new InsnNode(ISHL));
        il.add(new InsnNode(IOR));
        il.add(new VarInsnNode(ISTORE, 5));

        il.add(lNext);
        il.add(new FrameNode(F_FULL, 8, loopLocals, 0, new Object[0]));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(F_FULL, 8, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, self, helperName, helperDesc, false));
        il.add(new InsnNode(ARETURN));
        return true;
    }

    // ==================== Verification Gate ====================

    private static void verifyClass(String entryName, byte[] classBytes) throws Exception {
        ClassReader cr = new ClassReader(classBytes);
        ClassNode cn = new ClassNode(ASM9);
        cr.accept(new CheckClassAdapter(cn, false), 0);
        if ((cn.version & 0xFFFF) > V25) {
            throw new IllegalStateException("Major version > 69 in " + entryName + ": " + (cn.version & 0xFFFF));
        }
        Set<String> seenFields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!seenFields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + entryName + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!seenMethods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + entryName + ": " + m.name + m.desc);
            }
            if (m.instructions != null && m.instructions.size() > 0) {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(cn.name, m);
            }
        }
    }
}
"""


def collect_target_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    found.append(cand)
        elif p.is_file():
            if p.name in TARGET_SET and p.resolve() not in seen:
                seen.add(p.resolve())
                found.append(p)
        else:
            print(f"ERROR: path not found: {p}", file=sys.stderr)
            raise SystemExit(2)
    return found


def main() -> int:
    parser = argparse.ArgumentParser(
        description="MC 26.4 / Java 25 bug-fix & hot-path patcher for Mekanism, ExtremeReactors, and Powah."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff all targeted JARs are already patched")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically and idempotently")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars")
    parser.add_argument("targets", nargs="+", help="One or more target JARs or a mods directory")
    args = parser.parse_args()

    jars = collect_target_jars(args.targets)
    if not jars:
        print("ERROR: no matching Slice 5 target JARs found in arguments", file=sys.stderr)
        return 2

    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar5_") as td:
        tdir = Path(td)
        src = tdir / "PatchS50Jar5.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")

        comp = subprocess.run(
            [javac_exe, "--release", "25", "-cp", asm_cp, str(src)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            print(comp.stdout, file=sys.stderr)
            return 2

        run_mode = "apply" if args.apply else "check"
        run = subprocess.run(
            [java_exe, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "PatchS50Jar5", run_mode, *(str(j) for j in jars)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if run.stdout:
            print(run.stdout, end="")
        return run.returncode


if __name__ == "__main__":
    raise SystemExit(main())
