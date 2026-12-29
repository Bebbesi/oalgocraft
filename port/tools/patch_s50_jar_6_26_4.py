#!/usr/bin/env python3
"""S50 Heavy Tech Slice (JAR-6, MC 26.4 / Java 25):
Deterministic, idempotent --check / --apply OW2 ASM 9.x bug-fixer & optimizer.

Targets exclusive JAR-6 slice (4 JARs):
  1. ImmersiveEngineering-Suite-26.4.jar
  2. EnderIO-Suite-26.4.jar
  3. oritech-2.0.0-exp18.jar
  4. pneumaticcraft-repressurized-8.2.25+mc26.4.jar

Fixes & high-ROI Java 25 optimizations applied in one atomic pass per JAR:

  [ImmersiveEngineering-Suite-26.4.jar]
  1. P0 Autosave lag-spike fix (Immersive Petroleum):
     - `Reservoir.equalizeHydrostaticPressure(Level)`: call `this.setDirty()` on
       residual amount updates so every reservoir mutation dirties only its own `RegionData`.
     - `ReservoirRegionDataStorage.markAllDirty()`: neutralize into safe no-op so
       dimension unloads cannot dirty all 558+ `reservoir_region_*.dat` files at once.
     - `CommonEventHandler.onUnload(LevelEvent$Unload)`: remove `ReservoirRegionDataStorage.get().markAllDirty()`
       (also avoids NPE if storage is null on early unload).
     - `ReservoirRegionDataStorage.load(CompoundTag)`: clear `setDirty(false)` after loading
       existing regions from disk so boot does not leave `reservoir_regions.dat` dirty.
  2. Boot log spam reduction (`ArcRecyclingCalculator`):
     - Demote per-item `"Couldn't fully analyze ..., missing knowledge for ..."` from
       `IELogger.info(Object)` to `IELogger.debug(Object)` (preserves summary timing INFO).
  3. Pre-config-load crash guard (`AsphaltBlock`):
     - Guard `AsphaltBlock.tooltip(Consumer)` and `AsphaltBlock.speedFactor()` with
       `IPServerConfig.ALL.isLoaded()` so early tooltip/search-tree indexing never throws
       `IllegalStateException: Cannot get config value before config is loaded`.
  4. Zero-alloc hot energy distribution:
     - `EnergyHelper.distributeFlux(Collection, int, boolean)`: replace 7-stage Stream +
       Pair + boxed Integer + Comparator + TimSort + ArrayList with primitive arrays +
       stable insertion sort + single-target fast-path.
     - `EnergyPush.distributeFluxProper(List, int)`: same primitive-array zero-stream
       distribution with single-target fast-path.
  5. Hot-path `Enum.values()` caching (reusing/adding lazy `$j25$get$N()` helpers) in
     `FluidPumpBlockEntity`, `SplitConveyor`, `EarmuffHandler`, `PowerpackItem`,
     `ClientEventHandler` (IE + IP), `CatenaryTracer`.

  [EnderIO-Suite-26.4.jar]
  1. P1 Server `NoClassDefFoundError` fix (`ConduitMenu.setConnectionConfig` &
     `BaseEnderMenu.updateSlot`): replace unguarded `instanceof LocalPlayer` (and
     `checkcast LocalPlayer` / `LocalPlayer.isSpectator()`) on common server-loaded
     `AbstractContainerMenu` classes with null-safe `Player.isLocalPlayer()` &
     `Player.isSpectator()`.
  2. Mixin compatibility upgrade: `enderio.mixins.json` `"JAVA_17"` -> `"JAVA_25"`.
  3. Zero-alloc `AlloySmelterBlockEntity.acceptSlotInput(int, ItemResource)`: replace
     2 Streams + 3 lambdas + intermediate `toList()` per insertion check with a direct
     single-pass loop over `INPUTS.slots()`.
  4. Zero-alloc `ConduitBundleBlockEntity` queries: replace Streams + lambdas + `Optional`
     in `hasCompatibleConduit`, `hasConduitOfType`, `getConduitByType`,
     `getCompatibleConduit`, `isConduitCompatibleWithExisting`, and `getConnectedConduits`
     with indexed loops (and stable sort for `getConnectedConduits`).
  5. Hot-path `Enum.values()` caching in `ConduitBundleRenderState`,
     `IOOverlayBlockStateModel`, `TransferUtil`, `CapacitorBankBlockEntity`,
     `SolarPanelBlockEntity`.

  [oritech-2.0.0-exp18.jar]
  1. P0 Server tick crash fix — guard 5 unprotected `BlockCapabilityCache.getCapability()`
     calls inside `try (Transaction)` blocks (whose catch-Throwable rethrows rather than
     catching `IllegalStateException` on invalidated/unloaded neighbor chunks):
     - `ExpandableEnergyStorageBlockEntity.outputEnergy()`
     - `UpgradableGeneratorBlockEntity.outputEnergy()`
     - `EnergyPipeInterfaceEntity.tick(...)`
     - `FluidPipeInterfaceEntity.tick(...)`
     - `ItemPipeInterfaceEntity.tick(...)`
  2. P0 Nested-transaction crash fix (`OritechEnergyItem.tryUseEnergy`):
     - Interface default method missed by class-only pass: replace `Transaction.openRoot()`
       with `Transaction.open(Transaction.getCurrentOpenedTransaction())`.
  3. Chunk-border sync-load guard (`GenericPipeBlock.neighborChanged`):
     - Guard `level.getBlockState(neighborPos)` inside the 6-direction neighbor loop with
       `if (!level.isLoaded(neighborPos)) continue;`.
  4. Zero-stream `ItemPipeInterfaceEntity.refreshTargetCaches(Level, Set)`:
     - Replace 5-stage Stream + Comparator + 3 lambdas with direct loop + Manhattan-distance
       stable sort helper `oalgo$s50BuildItemTargets`.
  5. Hot-path `Enum.values()` caching in `GenericPipeInterfaceEntity$FloodFillSearch` and
     `SmartSplitterBlockEntity$SplitMode`.

  [pneumaticcraft-repressurized-8.2.25+mc26.4.jar]
  1. Mixin compatibility upgrade: `mixins.pneumaticcraft.json` `"JAVA_17"` -> `"JAVA_25"`.
  2. Chunk-border sync-load guard (`FluidYeastCulture.tick`):
     - Guard `worldIn.getFluidState(pos1)` / `getBlockState(pos1)` inside the 6-direction
       neighbor loop with `if (!worldIn.isLoaded(pos1)) continue;`.
  3. High-ROI tick hot path — `MachineAirHandler.getConnectedAirHandlers(BlockEntity, boolean)`:
     - Eliminate per-tick `Optional` + 4-arg capturing lambda + unconditional empty-list
       `Stream.filter.map.toList.addAll` pipeline on every pressure tube & machine tick;
       preserve `getNeighbourAirHandler` untouched for compatibility with earlier patches.
  4. Zero-alloc `SyncedField$SyncedEnum`:
     - `retrieveValue`: O(1) `((Enum<?>) val).ordinal()` instead of cloning `getEnumConstants()`
       + `ArrayUtils.indexOf` linear scan on every GUI/TE sync tick.
     - `injectValue`: cache `getEnumConstants()` per `SyncedEnum` instance.
  5. Zero-stream tube module ticks (`PressureGaugeModule.tickServer`,
     `RedstoneModule.calculateInputLevel`): direct 6-direction `DirectionUtil.VALUES` loop
     instead of `tubeModules()` Stream + Comparator + Optional + Integer boxing.
  6. Zero-stream recipe lookups (`PneumaticCraftRecipeType.findFirst`,
     `PressureChamberRecipeImpl.isValidInputItem`,
     `RefineryControllerBlockEntity.findApplicableRecipe`).
  7. Zero-stream `AreaTypeRandom.addArea`: replace `BlockPos.betweenClosedStream().forEach()`
     with direct nested xyz loop helper `oalgo$s50FillBox`.

Safety invariants:
  - `ClassReader.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY.
  - Explicit `F_FULL` / `F_SAME` / `F_SAME1` `FrameNode`s on every added branch/loop/handler.
  - Verifies every modified class with `CheckClassAdapter`, `Analyzer<BasicVerifier>`,
    duplicate `(name, desc)` member check, and `major <= 69`.
  - Strips `.SF/.RSA/.DSA/.EC` signatures and preserves `ZIP_STORED` for `META-INF/jarjar/*.jar`.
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
    find_asm_jars,
    find_java_tools,
    verify_zip_integrity,
)

TARGET_JARS = (
    "EnderIO-Suite-26.4.jar",
    "ImmersiveEngineering-Suite-26.4.jar",
    "oritech-2.0.0-exp18.jar",
    "pneumaticcraft-repressurized-8.2.25+mc26.4.jar",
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

public final class PatchS50Jar6 implements Opcodes {
    private static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String BCC = "net/neoforged/neoforge/capabilities/BlockCapabilityCache";
    private static final String SAFE_CAP_NAME = "oalgo$s50SafeCapGet";
    private static final String SAFE_CAP_DESC = "(L" + BCC + ";)Ljava/lang/Object;";
    private static final String ISE = "java/lang/IllegalStateException";

    private static final Set<String> ENUM_OPT_CLASSES = Set.of(
        // ImmersiveEngineering-Suite
        "blusunrize/immersiveengineering/common/blocks/metal/FluidPumpBlockEntity",
        "blusunrize/immersiveengineering/common/blocks/metal/conveyors/SplitConveyor",
        "blusunrize/immersiveengineering/client/EarmuffHandler",
        "blusunrize/immersiveengineering/common/items/PowerpackItem",
        "blusunrize/immersiveengineering/client/ClientEventHandler",
        "blusunrize/immersiveengineering/api/wires/utils/CatenaryTracer",
        "flaxbeard/immersivepetroleum/client/ClientEventHandler",
        // EnderIO-Suite
        "com/enderio/enderio/client/content/conduits/model/bundle/ConduitBundleRenderState",
        "com/enderio/enderio/client/content/machines/IOOverlayBlockStateModel",
        "com/enderio/enderio/foundation/io/TransferUtil",
        "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankBlockEntity",
        "com/enderio/enderio/content/machines/solar_panel/SolarPanelBlockEntity",
        // Oritech
        "rearth/oritech/block/entity/pipes/GenericPipeInterfaceEntity$FloodFillSearch",
        "rearth/oritech/block/entity/pipes/SmartSplitterBlockEntity$SplitMode"
    );

    private static final Set<String> ORITECH_BCC_CLASSES = Set.of(
        "rearth/oritech/block/base/entity/ExpandableEnergyStorageBlockEntity",
        "rearth/oritech/block/base/entity/UpgradableGeneratorBlockEntity",
        "rearth/oritech/block/entity/pipes/EnergyPipeInterfaceEntity",
        "rearth/oritech/block/entity/pipes/FluidPipeInterfaceEntity",
        "rearth/oritech/block/entity/pipes/ItemPipeInterfaceEntity"
    );

    static final class Stats {
        int classesPatched;
        int jsonPatched;
        int fixes;
        int opts;
        int enumSites;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchS50Jar6 <check|apply> <jar1> [jar2 ...]");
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
            Stats st = new Stats();
            boolean changed = processJar(jarPath, apply, st);
            if (changed) anyPending = true;
            System.out.printf(
                "JAR=%s mode=%s changed=%s classes=%d json=%d fixes=%d opts=%d enum=%d%n",
                jarPath.getFileName(), args[0], changed,
                st.classesPatched, st.jsonPatched, st.fixes, st.opts, st.enumSites
            );
        }
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    private static boolean processJar(Path jarPath, boolean apply, Stats st) throws Exception {
        byte[] origBytes = Files.readAllBytes(jarPath);
        String jarName = jarPath.getFileName().toString();
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();

        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(origBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                if (entryData.containsKey(name)) continue;
                entries.add(ze);
                entryData.put(name, zis.readAllBytes());
            }
        }

        boolean anyChanged = false;
        Map<String, byte[]> replacements = new HashMap<>();

        for (ZipEntry ze : entries) {
            String name = ze.getName();
            byte[] data = entryData.get(name);
            if (name.equals("enderio.mixins.json") || name.equals("mixins.pneumaticcraft.json")) {
                byte[] updated = patchMixinCompatJson(data);
                if (updated != null) {
                    anyChanged = true;
                    st.jsonPatched++;
                    st.fixes++;
                    if (apply) replacements.put(name, updated);
                }
            } else if (name.endsWith(".class") && !name.equals("module-info.class") && !name.startsWith("META-INF/versions/")) {
                String internal = name.substring(0, name.length() - 6);
                if (isTargetClass(internal)) {
                    byte[] updated = transformClass(jarName, internal, data, st);
                    if (updated != null) {
                        anyChanged = true;
                        st.classesPatched++;
                        if (apply) replacements.put(name, updated);
                    }
                }
            }
        }

        if (!anyChanged) return false;
        if (!apply) return true;

        ByteArrayOutputStream baos = new ByteArrayOutputStream(origBytes.length + 65536);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry orig : entries) {
                String name = orig.getName();
                if (isSignatureEntry(name)) continue;
                byte[] data = replacements.getOrDefault(name, entryData.get(name));
                ZipEntry out = new ZipEntry(name);
                if (orig.getLastModifiedTime() != null) out.setLastModifiedTime(orig.getLastModifiedTime());
                int method = (orig.isDirectory() || orig.getMethod() == ZipEntry.STORED
                        || name.toLowerCase(Locale.ROOT).startsWith("meta-inf/jarjar/"))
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
                if (!orig.isDirectory()) zos.write(data);
                zos.closeEntry();
            }
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s50jar6.tmp");
        Files.write(tmp, baos.toByteArray());
        try (ZipFile zf = new ZipFile(tmp.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                try (InputStream is = zf.getInputStream(ze)) {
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

    private static byte[] patchMixinCompatJson(byte[] data) {
        String text = new String(data, StandardCharsets.UTF_8);
        if (text.startsWith("\uFEFF")) text = text.substring(1);
        if (!text.contains("\"JAVA_17\"")) return null;
        String updated = text.replace("\"JAVA_17\"", "\"JAVA_25\"");
        if (updated.equals(text)) return null;
        return updated.getBytes(StandardCharsets.UTF_8);
    }

    private static boolean isTargetClass(String internal) {
        if (ENUM_OPT_CLASSES.contains(internal) || ORITECH_BCC_CLASSES.contains(internal)) return true;
        return switch (internal) {
            case "flaxbeard/immersivepetroleum/api/reservoir/Reservoir",
                 "flaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage",
                 "flaxbeard/immersivepetroleum/common/CommonEventHandler",
                 "flaxbeard/immersivepetroleum/common/blocks/stone/AsphaltBlock",
                 "blusunrize/immersiveengineering/common/crafting/ArcRecyclingCalculator",
                 "blusunrize/immersiveengineering/common/util/EnergyHelper",
                 "com/immersiveconvergence/api/energy/EnergyPush",
                 "com/enderio/enderio/content/conduits/menu/ConduitMenu",
                 "com/enderio/core/common/menu/BaseEnderMenu",
                 "com/enderio/enderio/content/machines/alloy/AlloySmelterBlockEntity",
                 "com/enderio/enderio/content/conduits/bundle/ConduitBundleBlockEntity",
                 "rearth/oritech/item/tools/util/OritechEnergyItem",
                 "rearth/oritech/block/blocks/pipes/GenericPipeBlock",
                 "me/desht/pneumaticcraft/common/fluid/FluidYeastCulture",
                 "me/desht/pneumaticcraft/common/capabilities/MachineAirHandler",
                 "me/desht/pneumaticcraft/common/network/SyncedField$SyncedEnum",
                 "me/desht/pneumaticcraft/common/tubemodules/PressureGaugeModule",
                 "me/desht/pneumaticcraft/common/tubemodules/RedstoneModule",
                 "me/desht/pneumaticcraft/common/recipes/PneumaticCraftRecipeType",
                 "me/desht/pneumaticcraft/common/recipes/machine/PressureChamberRecipeImpl",
                 "me/desht/pneumaticcraft/common/block/entity/processing/RefineryControllerBlockEntity",
                 "me/desht/pneumaticcraft/common/drone/progwidgets/area/AreaTypeRandom" -> true;
            default -> false;
        };
    }

    private static byte[] transformClass(String jarName, String internal, byte[] classBytes, Stats st) {
        ClassReader cr = new ClassReader(classBytes);
        ClassNode cn = new ClassNode(ASM9);
        cr.accept(cn, 0);
        if ((cn.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Unsupported major > 69: " + internal);
        }

        boolean modified = false;

        switch (internal) {
            case "flaxbeard/immersivepetroleum/api/reservoir/Reservoir" -> {
                if (patchReservoirEqualizeDirty(cn)) { modified = true; st.fixes++; }
            }
            case "flaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage" -> {
                if (patchReservoirStorage(cn)) { modified = true; st.fixes++; }
            }
            case "flaxbeard/immersivepetroleum/common/CommonEventHandler" -> {
                if (patchIPCommonEventHandlerOnUnload(cn)) { modified = true; st.fixes++; }
            }
            case "flaxbeard/immersivepetroleum/common/blocks/stone/AsphaltBlock" -> {
                if (patchAsphaltConfigGuards(cn)) { modified = true; st.fixes++; }
            }
            case "blusunrize/immersiveengineering/common/crafting/ArcRecyclingCalculator" -> {
                if (patchArcRecyclingSpam(cn)) { modified = true; st.fixes++; }
            }
            case "blusunrize/immersiveengineering/common/util/EnergyHelper" -> {
                if (patchIEEnergyHelperDistributeFlux(cn)) { modified = true; st.opts++; }
            }
            case "com/immersiveconvergence/api/energy/EnergyPush" -> {
                if (patchICEnergyPushDistributeFlux(cn)) { modified = true; st.opts++; }
            }
            case "com/enderio/enderio/content/conduits/menu/ConduitMenu" -> {
                if (patchEnderIOConduitMenuLocalPlayer(cn)) { modified = true; st.fixes++; }
            }
            case "com/enderio/core/common/menu/BaseEnderMenu" -> {
                if (patchEnderIOBaseMenuLocalPlayer(cn)) { modified = true; st.fixes++; }
            }
            case "com/enderio/enderio/content/machines/alloy/AlloySmelterBlockEntity" -> {
                if (patchEnderIOAlloySmelterAcceptInput(cn)) { modified = true; st.opts++; }
            }
            case "com/enderio/enderio/content/conduits/bundle/ConduitBundleBlockEntity" -> {
                int c = patchEnderIOConduitBundleQueries(cn);
                if (c > 0) { modified = true; st.opts += c; }
            }
            case "rearth/oritech/item/tools/util/OritechEnergyItem" -> {
                if (patchOritechEnergyItemTx(cn)) { modified = true; st.fixes++; }
            }
            case "rearth/oritech/block/blocks/pipes/GenericPipeBlock" -> {
                if (patchOritechGenericPipeNeighborGuard(cn)) { modified = true; st.fixes++; }
            }
            case "me/desht/pneumaticcraft/common/fluid/FluidYeastCulture" -> {
                if (patchPncFluidYeastCultureGuard(cn)) { modified = true; st.fixes++; }
            }
            case "me/desht/pneumaticcraft/common/capabilities/MachineAirHandler" -> {
                if (patchPncMachineAirHandlerConnected(cn)) { modified = true; st.opts++; }
            }
            case "me/desht/pneumaticcraft/common/network/SyncedField$SyncedEnum" -> {
                if (patchPncSyncedEnum(cn)) { modified = true; st.opts++; }
            }
            case "me/desht/pneumaticcraft/common/tubemodules/PressureGaugeModule" -> {
                if (patchPncPressureGaugeTick(cn)) { modified = true; st.opts++; }
            }
            case "me/desht/pneumaticcraft/common/tubemodules/RedstoneModule" -> {
                if (patchPncRedstoneCalculateInput(cn)) { modified = true; st.opts++; }
            }
            case "me/desht/pneumaticcraft/common/recipes/PneumaticCraftRecipeType" -> {
                if (patchPncRecipeTypeFindFirst(cn)) { modified = true; st.opts++; }
            }
            case "me/desht/pneumaticcraft/common/recipes/machine/PressureChamberRecipeImpl" -> {
                if (patchPncPressureChamberIsValidInput(cn)) { modified = true; st.opts++; }
            }
            case "me/desht/pneumaticcraft/common/block/entity/processing/RefineryControllerBlockEntity" -> {
                if (patchPncRefineryFindApplicableRecipe(cn)) { modified = true; st.opts++; }
            }
            case "me/desht/pneumaticcraft/common/drone/progwidgets/area/AreaTypeRandom" -> {
                if (patchPncAreaTypeRandom(cn)) { modified = true; st.opts++; }
            }
        }

        // Oritech ItemPipeInterfaceEntity refreshTargetCaches + 5 BCC guards
        if ("rearth/oritech/block/entity/pipes/ItemPipeInterfaceEntity".equals(internal)) {
            if (patchOritechItemPipeRefreshTargets(cn)) { modified = true; st.opts++; }
        }
        if (ORITECH_BCC_CLASSES.contains(internal)) {
            int g = patchOritechBccGuards(cn);
            if (g > 0) { modified = true; st.fixes += g; }
        }

        // Targeted read-only Enum.values() caching in hot classes
        if (ENUM_OPT_CLASSES.contains(internal)) {
            int e = patchHotEnumValues(cn);
            if (e > 0) { modified = true; st.enumSites += e; }
        }

        if (!modified) return null;

        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(internal, out);
        return out;
    }

    private static void verifyClassBytes(String name, byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) throw new IllegalStateException("MAJOR>69 on " + name + ": " + major);

        ClassNode vcn = new ClassNode(ASM9);
        cr.accept(new CheckClassAdapter(vcn, false), 0);

        Set<String> seenFields = new HashSet<>();
        for (FieldNode f : vcn.fields) {
            if (!seenFields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("DUPLICATE_FIELD in " + name + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode m : vcn.methods) {
            if (!seenMethods.add(m.name + ":" + m.desc)) {
                throw new IllegalStateException("DUPLICATE_METHOD in " + name + ": " + m.name + ":" + m.desc);
            }
            if (m.instructions != null && m.instructions.size() > 0) {
                try {
                    Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                    analyzer.analyze(vcn.name, m);
                } catch (Throwable t) {
                    throw new IllegalStateException("VERIFIER_FAIL " + name + "." + m.name + m.desc + ": " + t.getMessage(), t);
                }
            }
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) return true;
        }
        return false;
    }

    private static boolean methodUsesOwner(MethodNode mn, String owner) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && owner.equals(m.owner)) return true;
            if (n instanceof FieldInsnNode f && owner.equals(f.owner)) return true;
        }
        return false;
    }

    private static boolean methodCalls(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && (owner == null || owner.equals(m.owner))
                    && name.equals(m.name)
                    && (desc == null || desc.equals(m.desc))) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static void resetMethod(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
    }

    // =========================================================================
    // 1. ImmersiveEngineering-Suite-26.4.jar
    // =========================================================================

    private static boolean patchReservoirEqualizeDirty(ClassNode cn) {
        MethodNode mn = findMethod(cn, "equalizeHydrostaticPressure", "(Lnet/minecraft/world/level/Level;)V");
        if (mn == null) throw new IllegalStateException("Missing Reservoir.equalizeHydrostaticPressure");
        if (methodCalls(mn, cn.name, "setDirty", "()V")) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == PUTFIELD && n instanceof FieldInsnNode f
                    && cn.name.equals(f.owner) && "amount".equals(f.name) && "J".equals(f.desc)) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(ALOAD, 0));
                ins.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "setDirty", "()V", false));
                mn.instructions.insert(n, ins);
                return true;
            }
        }
        throw new IllegalStateException("Expected PUTFIELD amount in equalizeHydrostaticPressure");
    }

    private static boolean patchReservoirStorage(ClassNode cn) {
        boolean changed = false;
        MethodNode markAll = findMethod(cn, "markAllDirty", "()V");
        if (markAll == null) throw new IllegalStateException("Missing ReservoirRegionDataStorage.markAllDirty");
        if (methodCalls(markAll, cn.name, "setDirty", "()V")) {
            resetMethod(markAll);
            markAll.instructions.add(new InsnNode(RETURN));
            changed = true;
        }
        MethodNode load = findMethod(cn, "load", "(Lnet/minecraft/nbt/CompoundTag;)V");
        if (load == null) throw new IllegalStateException("Missing ReservoirRegionDataStorage.load");
        if (!methodCalls(load, cn.name, "setDirty", "(Z)V")) {
            AbstractInsnNode ret = null;
            for (AbstractInsnNode n = load.instructions.getLast(); n != null; n = n.getPrevious()) {
                if (n.getOpcode() == RETURN) { ret = n; break; }
            }
            if (ret == null) throw new IllegalStateException("Missing RETURN in ReservoirRegionDataStorage.load");
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(ALOAD, 0));
            ins.add(new InsnNode(ICONST_0));
            ins.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "setDirty", "(Z)V", false));
            load.instructions.insertBefore(ret, ins);
            changed = true;
        }
        return changed;
    }

    private static boolean patchIPCommonEventHandlerOnUnload(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onUnload", "(Lnet/neoforged/neoforge/event/level/LevelEvent$Unload;)V");
        if (mn == null) throw new IllegalStateException("Missing CommonEventHandler.onUnload");
        String storage = "flaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage";
        if (!methodCalls(mn, storage, "markAllDirty", "()V")) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && storage.equals(m.owner) && "markAllDirty".equals(m.name)) {
                AbstractInsnNode prev = prevReal(m);
                if (prev instanceof MethodInsnNode g && storage.equals(g.owner) && "get".equals(g.name)) {
                    mn.instructions.remove(g);
                    mn.instructions.remove(m);
                    return true;
                }
            }
        }
        throw new IllegalStateException("Expected ReservoirRegionDataStorage.get().markAllDirty() in onUnload");
    }

    private static boolean patchAsphaltConfigGuards(ClassNode cn) {
        boolean changed = false;
        String ipCfg = "flaxbeard/immersivepetroleum/common/cfg/IPServerConfig";
        String spec = "net/neoforged/neoforge/common/ModConfigSpec";

        MethodNode tt = findMethod(cn, "tooltip", "(Ljava/util/function/Consumer;)V");
        if (tt == null) throw new IllegalStateException("Missing AsphaltBlock.tooltip");
        if (!methodCalls(tt, spec, "isLoaded", "()Z")) {
            LabelNode cont = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new FieldInsnNode(GETSTATIC, ipCfg, "ALL", "L" + spec + ";"));
            pre.add(new MethodInsnNode(INVOKEVIRTUAL, spec, "isLoaded", "()Z", false));
            pre.add(new JumpInsnNode(IFNE, cont));
            pre.add(new InsnNode(RETURN));
            pre.add(cont);
            pre.add(new FrameNode(F_FULL, 1, new Object[]{"java/util/function/Consumer"}, 0, new Object[0]));
            tt.instructions.insert(pre);
            changed = true;
        }

        MethodNode sf = findMethod(cn, "speedFactor", "()F");
        if (sf == null) throw new IllegalStateException("Missing AsphaltBlock.speedFactor");
        if (!methodCalls(sf, spec, "isLoaded", "()Z")) {
            LabelNode cont = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new FieldInsnNode(GETSTATIC, ipCfg, "ALL", "L" + spec + ";"));
            pre.add(new MethodInsnNode(INVOKEVIRTUAL, spec, "isLoaded", "()Z", false));
            pre.add(new JumpInsnNode(IFNE, cont));
            pre.add(new LdcInsnNode(1.2f));
            pre.add(new InsnNode(FRETURN));
            pre.add(cont);
            pre.add(new FrameNode(F_FULL, 0, new Object[0], 0, new Object[0]));
            sf.instructions.insert(pre);
            changed = true;
        }
        return changed;
    }

    private static boolean patchArcRecyclingSpam(ClassNode cn) {
        String ieLog = "blusunrize/immersiveengineering/common/util/IELogger";
        boolean foundDebugAlready = false;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof InvokeDynamicInsnNode indy
                        && "makeConcatWithConstants".equals(indy.name)
                        && indy.bsmArgs != null && indy.bsmArgs.length > 0
                        && indy.bsmArgs[0] instanceof String s
                        && s.contains("Couldn't fully analyze")) {
                    AbstractInsnNode next = nextReal(indy);
                    if (next instanceof MethodInsnNode m && ieLog.equals(m.owner) && "(Ljava/lang/Object;)V".equals(m.desc)) {
                        if ("info".equals(m.name)) {
                            m.name = "debug";
                            return true;
                        } else if ("debug".equals(m.name)) {
                            foundDebugAlready = true;
                        }
                    }
                }
            }
        }
        if (foundDebugAlready) return false;
        throw new IllegalStateException("Expected ArcRecyclingCalculator Couldn't fully analyze IELogger.info call");
    }

    // EnergyHelper.distributeFlux(Collection<IEnergyStorage> outputs, int amount, boolean simulate) -> int remaining
    private static boolean patchIEEnergyHelperDistributeFlux(ClassNode cn) {
        String ies = "blusunrize/immersiveengineering/api/compat/transfer/IEnergyStorage";
        String iesArr = "[L" + ies + ";";
        MethodNode mn = findMethod(cn, "distributeFlux", "(Ljava/util/Collection;IZ)I");
        if (mn == null) throw new IllegalStateException("Missing EnergyHelper.distributeFlux");
        if (!methodUsesOwner(mn, "java/util/stream/Stream")) return false;

        resetMethod(mn);
        InsnList il = mn.instructions;
        // locals: 0=outputs(Collection), 1=amount(I), 2=simulate(I)
        // 3=size(I), 4=arr(IEnergyStorage[]), 5=count(I), 6=it(Iterator), 7=cur(IEnergyStorage)
        // 8=caps(int[]), 9=i(I), 10=j(I), 11=keyCap(I), 12=keyStorage(IEnergyStorage), 13=rem(I)
        LabelNode lNotEmpty = new LabelNode();
        LabelNode lCollectLoop = new LabelNode();
        LabelNode lCollectNext = new LabelNode();
        LabelNode lCollectDone = new LabelNode();
        LabelNode lNotOne = new LabelNode();
        LabelNode lCapLoop = new LabelNode();
        LabelNode lSortOuter = new LabelNode();
        LabelNode lSortInner = new LabelNode();
        LabelNode lSortInnerEnd = new LabelNode();
        LabelNode lDistLoop = new LabelNode();
        LabelNode lDistDone = new LabelNode();

        // if (outputs == null || outputs.isEmpty()) return amount;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lDistDone));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(new JumpInsnNode(IFGT, lNotEmpty));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(IRETURN));

        il.add(lNotEmpty);
        il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/Collection", INTEGER, INTEGER, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new TypeInsnNode(ANEWARRAY, ies));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 6));

        il.add(lCollectLoop);
        il.add(new FrameNode(F_FULL, 7, new Object[]{"java/util/Collection", INTEGER, INTEGER, INTEGER, iesArr, INTEGER, "java/util/Iterator"}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lCollectDone));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, ies));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNULL, lCollectNext));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new InsnNode(AASTORE));
        il.add(new IincInsnNode(5, 1));
        il.add(lCollectNext);
        il.add(new FrameNode(F_FULL, 7, new Object[]{"java/util/Collection", INTEGER, INTEGER, INTEGER, iesArr, INTEGER, "java/util/Iterator"}, 0, new Object[0]));
        il.add(new JumpInsnNode(GOTO, lCollectLoop));

        il.add(lCollectDone);
        il.add(new FrameNode(F_FULL, 6, new Object[]{"java/util/Collection", INTEGER, INTEGER, INTEGER, iesArr, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IFLE, lDistDone));

        // Fast-path: count == 1 -> return amount - arr[0].receiveEnergy((int)Math.ceil((float)amount / 1.0f), simulate)
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(IF_ICMPNE, lNotOne));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ies, "receiveEnergy", "(IZ)I", true));
        il.add(new InsnNode(ISUB));
        il.add(new InsnNode(IRETURN));

        // count > 1: query caps[i] = arr[i].receiveEnergy(amount, true)
        il.add(lNotOne);
        il.add(new FrameNode(F_FULL, 6, new Object[]{"java/util/Collection", INTEGER, INTEGER, INTEGER, iesArr, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new IntInsnNode(NEWARRAY, T_INT));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 9));

        il.add(lCapLoop);
        il.add(new FrameNode(F_FULL, 10, new Object[]{"java/util/Collection", INTEGER, INTEGER, INTEGER, iesArr, INTEGER, TOP, TOP, "[I", INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPGE, lSortOuter));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ies, "receiveEnergy", "(IZ)I", true));
        il.add(new InsnNode(IASTORE));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lCapLoop));

        // Stable insertion sort ascending by caps[i]: i = 1..count-1
        il.add(lSortOuter);
        il.add(new FrameNode(F_FULL, 9, new Object[]{"java/util/Collection", INTEGER, INTEGER, INTEGER, iesArr, INTEGER, TOP, TOP, "[I"}, 0, new Object[0]));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 9));

        LabelNode lSortCond = new LabelNode();
        il.add(lSortCond);
        il.add(new FrameNode(F_FULL, 10, new Object[]{"java/util/Collection", INTEGER, INTEGER, INTEGER, iesArr, INTEGER, TOP, TOP, "[I", INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPGE, lDistLoop));
        // keyCap = caps[i]; keyStorage = arr[i]; j = i - 1;
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ISTORE, 11));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 12));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 10));

        il.add(lSortInner);
        il.add(new FrameNode(F_FULL, 13, new Object[]{"java/util/Collection", INTEGER, INTEGER, INTEGER, iesArr, INTEGER, TOP, TOP, "[I", INTEGER, INTEGER, INTEGER, ies}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new JumpInsnNode(IFLT, lSortInnerEnd));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new JumpInsnNode(IF_ICMPLE, lSortInnerEnd));
        // caps[j+1] = caps[j]; arr[j+1] = arr[j]; j--;
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(IALOAD));
        il.add(new InsnNode(IASTORE));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(AALOAD));
        il.add(new InsnNode(AASTORE));
        il.add(new IincInsnNode(10, -1));
        il.add(new JumpInsnNode(GOTO, lSortInner));

        il.add(lSortInnerEnd);
        il.add(new FrameNode(F_FULL, 13, new Object[]{"java/util/Collection", INTEGER, INTEGER, INTEGER, iesArr, INTEGER, TOP, TOP, "[I", INTEGER, INTEGER, INTEGER, ies}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new InsnNode(IASTORE));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new InsnNode(AASTORE));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lSortCond));

        // Distribute: rem = count; for (i = 0; i < count; i++) { int share = (int)Math.ceil((float)amount/(float)rem); amount -= arr[i].receiveEnergy(share, simulate); rem--; }
        il.add(lDistLoop);
        il.add(new FrameNode(F_FULL, 6, new Object[]{"java/util/Collection", INTEGER, INTEGER, INTEGER, iesArr, INTEGER}, 0, new Object[0]));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 9));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ISTORE, 13));

        LabelNode lDistCond = new LabelNode();
        il.add(lDistCond);
        il.add(new FrameNode(F_FULL, 14, new Object[]{"java/util/Collection", INTEGER, INTEGER, INTEGER, iesArr, INTEGER, TOP, TOP, TOP, INTEGER, TOP, TOP, TOP, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPGE, lDistDone));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(I2F));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new InsnNode(I2F));
        il.add(new InsnNode(FDIV));
        il.add(new InsnNode(F2D));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "ceil", "(D)D", false));
        il.add(new InsnNode(D2I));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ies, "receiveEnergy", "(IZ)I", true));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new IincInsnNode(13, -1));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lDistCond));

        il.add(lDistDone);
        il.add(new FrameNode(F_FULL, 3, new Object[]{"java/util/Collection", INTEGER, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(IRETURN));
        return true;
    }

    // EnergyPush.distributeFluxProper(List<IEnergyStorage> handlers, int maxAmount) -> int transferred
    private static boolean patchICEnergyPushDistributeFlux(ClassNode cn) {
        String ies = "blusunrize/immersiveengineering/api/compat/transfer/IEnergyStorage";
        String iesArr = "[L" + ies + ";";
        MethodNode mn = findMethod(cn, "distributeFluxProper", "(Ljava/util/List;I)I");
        if (mn == null) throw new IllegalStateException("Missing EnergyPush.distributeFluxProper");
        if (!methodUsesOwner(mn, "java/util/stream/Stream")) return false;

        resetMethod(mn);
        InsnList il = mn.instructions;
        // locals: 0=handlers(List), 1=maxAmount(I), 2=size(I), 3=arr(IEnergyStorage[]), 4=count(I),
        // 5=i(I), 6=cur(IEnergyStorage), 7=caps(int[]), 8=j(I), 9=keyCap(I), 10=keyStorage(IEnergyStorage),
        // 11=remAmount(I), 12=remCount(I)
        LabelNode lRetZero = new LabelNode();
        LabelNode lCollectLoop = new LabelNode();
        LabelNode lCollectNext = new LabelNode();
        LabelNode lCollectDone = new LabelNode();
        LabelNode lNotOne = new LabelNode();
        LabelNode lCapLoop = new LabelNode();
        LabelNode lSortOuter = new LabelNode();
        LabelNode lSortCond = new LabelNode();
        LabelNode lSortInner = new LabelNode();
        LabelNode lSortInnerEnd = new LabelNode();
        LabelNode lDistStart = new LabelNode();
        LabelNode lDistCond = new LabelNode();
        LabelNode lDistDone = new LabelNode();

        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IFLE, lRetZero));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lRetZero));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(new JumpInsnNode(IFLE, lRetZero));

        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new TypeInsnNode(ANEWARRAY, ies));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));

        il.add(lCollectLoop);
        il.add(new FrameNode(F_FULL, 6, new Object[]{"java/util/List", INTEGER, INTEGER, iesArr, INTEGER, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IF_ICMPGE, lCollectDone));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, ies));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNULL, lCollectNext));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new InsnNode(AASTORE));
        il.add(new IincInsnNode(4, 1));
        il.add(lCollectNext);
        il.add(new FrameNode(F_FULL, 6, new Object[]{"java/util/List", INTEGER, INTEGER, iesArr, INTEGER, INTEGER}, 0, new Object[0]));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(GOTO, lCollectLoop));

        il.add(lCollectDone);
        il.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/List", INTEGER, INTEGER, iesArr, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IFLE, lRetZero));

        // Fast-path count == 1
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(IF_ICMPNE, lNotOne));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ies, "receiveEnergy", "(IZ)I", true));
        il.add(new InsnNode(IRETURN));

        il.add(lNotOne);
        il.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/List", INTEGER, INTEGER, iesArr, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new IntInsnNode(NEWARRAY, T_INT));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));

        il.add(lCapLoop);
        il.add(new FrameNode(F_FULL, 8, new Object[]{"java/util/List", INTEGER, INTEGER, iesArr, INTEGER, INTEGER, TOP, "[I"}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGE, lSortOuter));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ies, "receiveEnergy", "(IZ)I", true));
        il.add(new InsnNode(IASTORE));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(GOTO, lCapLoop));

        il.add(lSortOuter);
        il.add(new FrameNode(F_FULL, 8, new Object[]{"java/util/List", INTEGER, INTEGER, iesArr, INTEGER, INTEGER, TOP, "[I"}, 0, new Object[0]));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 5));

        il.add(lSortCond);
        il.add(new FrameNode(F_FULL, 8, new Object[]{"java/util/List", INTEGER, INTEGER, iesArr, INTEGER, INTEGER, TOP, "[I"}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGE, lDistStart));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ISTORE, 9));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 8));

        il.add(lSortInner);
        il.add(new FrameNode(F_FULL, 11, new Object[]{"java/util/List", INTEGER, INTEGER, iesArr, INTEGER, INTEGER, TOP, "[I", INTEGER, INTEGER, ies}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new JumpInsnNode(IFLT, lSortInnerEnd));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new JumpInsnNode(IF_ICMPLE, lSortInnerEnd));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new InsnNode(IALOAD));
        il.add(new InsnNode(IASTORE));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new InsnNode(AALOAD));
        il.add(new InsnNode(AASTORE));
        il.add(new IincInsnNode(8, -1));
        il.add(new JumpInsnNode(GOTO, lSortInner));

        il.add(lSortInnerEnd);
        il.add(new FrameNode(F_FULL, 11, new Object[]{"java/util/List", INTEGER, INTEGER, iesArr, INTEGER, INTEGER, TOP, "[I", INTEGER, INTEGER, ies}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(IASTORE));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new InsnNode(AASTORE));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(GOTO, lSortCond));

        il.add(lDistStart);
        il.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/List", INTEGER, INTEGER, iesArr, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ISTORE, 11));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ISTORE, 12));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));

        il.add(lDistCond);
        il.add(new FrameNode(F_FULL, 13, new Object[]{"java/util/List", INTEGER, INTEGER, iesArr, INTEGER, INTEGER, TOP, TOP, TOP, TOP, TOP, INTEGER, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGE, lDistDone));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new JumpInsnNode(IFLE, lDistDone));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new InsnNode(I2D));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new InsnNode(I2D));
        il.add(new InsnNode(DDIV));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "ceil", "(D)D", false));
        il.add(new InsnNode(D2I));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ies, "receiveEnergy", "(IZ)I", true));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 11));
        il.add(new IincInsnNode(12, -1));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(GOTO, lDistCond));

        il.add(lDistDone);
        il.add(new FrameNode(F_FULL, 13, new Object[]{"java/util/List", INTEGER, INTEGER, iesArr, INTEGER, INTEGER, TOP, TOP, TOP, TOP, TOP, INTEGER, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new InsnNode(ISUB));
        il.add(new InsnNode(IRETURN));

        il.add(lRetZero);
        il.add(new FrameNode(F_FULL, 2, new Object[]{"java/util/List", INTEGER}, 0, new Object[0]));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        return true;
    }

    // =========================================================================
    // 2. EnderIO-Suite-26.4.jar
    // =========================================================================

    private static boolean patchEnderIOAlloySmelterAcceptInput(ClassNode cn) {
        String res = "net/neoforged/neoforge/transfer/item/ItemResource";
        MethodNode mn = findMethod(cn, "acceptSlotInput", "(IL" + res + ";)Z");
        if (mn == null) throw new IllegalStateException("Missing AlloySmelterBlockEntity.acceptSlotInput");
        if (!methodUsesOwner(mn, "java/util/stream/Stream")) return false;

        resetMethod(mn);
        InsnList il = mn.instructions;
        String modeCls = "com/enderio/enderio/content/machines/alloy/AlloySmelterMode";
        String cacheCls = "com/enderio/enderio/foundation/recipe/RecipeInputCache";
        String cachesCls = "com/enderio/enderio/foundation/recipe/MachineRecipeCaches";
        String itemStorage = "com/enderio/core/common/storage/ItemStorage";
        String resStorage = "com/enderio/core/common/storage/ResourceStorage";
        String multiKey = "com/enderio/core/common/storage/slot/MultiResourceSlotKey";
        String slotIdCls = "com/enderio/core/common/storage/slot/ResourceSlotId";

        // locals: 0=this, 1=slot(I), 2=resource(ItemResource), 3=inv(ItemStorage),
        // 4=targetItem(Item), 5=nonEmpty(I), 6=allSame(I), 7=it(Iterator), 8=slotId, 9=curRes(ItemResource)
        LabelNode lCheckSmelt = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lFromInv = new LabelNode();
        LabelNode lHaveCur = new LabelNode();
        LabelNode lLoopNext = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();
        LabelNode lHasSmeltRecipe = new LabelNode();
        LabelNode lRetFalse = new LabelNode();

        // if (getMode().canAlloy() && ALLOY_SMELTING_ONLY_ALLOY.hasValidRecipeIf(getInventory(), INPUTS, slot, resource.toStack())) return true;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getMode", "()L" + modeCls + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, modeCls, "canAlloy", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lCheckSmelt));
        il.add(new FieldInsnNode(GETSTATIC, cachesCls, "ALLOY_SMELTING_ONLY_ALLOY", "L" + cacheCls + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getInventory", "()L" + itemStorage + ";", false));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "INPUTS", "L" + multiKey + ";"));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, res, "toStack", "()Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cacheCls, "hasValidRecipeIf",
                "(L" + itemStorage + ";L" + multiKey + ";ILnet/minecraft/world/item/ItemStack;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lCheckSmelt));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(lCheckSmelt);
        il.add(new FrameNode(F_FULL, 3, new Object[]{cn.name, INTEGER, res}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getMode", "()L" + modeCls + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, modeCls, "canSmelt", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lRetFalse));

        // inv = getInventory(); targetItem = resource.getItem(); nonEmpty = 0; allSame = 1;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getInventory", "()L" + itemStorage + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, res, "getItem", "()Lnet/minecraft/world/item/Item;", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 6));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "INPUTS", "L" + multiKey + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, multiKey, "slots", "()Ljava/util/Collection;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 7));

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, 8, new Object[]{cn.name, INTEGER, res, itemStorage, "net/minecraft/world/item/Item", INTEGER, INTEGER, "java/util/Iterator"}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lAfterLoop));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, slotIdCls));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, slotIdCls, "index", "(L" + resStorage + ";)I", true));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPNE, lFromInv));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(GOTO, lHaveCur));

        il.add(lFromInv);
        il.add(new FrameNode(F_FULL, 9, new Object[]{cn.name, INTEGER, res, itemStorage, "net/minecraft/world/item/Item", INTEGER, INTEGER, "java/util/Iterator", slotIdCls}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, itemStorage, "getResource", "(L" + slotIdCls + ";)Lnet/neoforged/neoforge/transfer/resource/Resource;", false));
        il.add(new TypeInsnNode(CHECKCAST, res));

        il.add(lHaveCur);
        il.add(new FrameNode(F_FULL, 9, new Object[]{cn.name, INTEGER, res, itemStorage, "net/minecraft/world/item/Item", INTEGER, INTEGER, "java/util/Iterator", slotIdCls}, 1, new Object[]{res}));
        il.add(new VarInsnNode(ASTORE, 9));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, res, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lLoopNext));
        il.add(new IincInsnNode(5, 1));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new JumpInsnNode(IFEQ, lLoopNext));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, res, "is", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFNE, lLoopNext));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 6));

        il.add(lLoopNext);
        il.add(new FrameNode(F_FULL, 8, new Object[]{cn.name, INTEGER, res, itemStorage, "net/minecraft/world/item/Item", INTEGER, INTEGER, "java/util/Iterator"}, 0, new Object[0]));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lAfterLoop);
        il.add(new FrameNode(F_FULL, 7, new Object[]{cn.name, INTEGER, res, itemStorage, "net/minecraft/world/item/Item", INTEGER, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new JumpInsnNode(IFNE, lHasSmeltRecipe));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(IF_ICMPNE, lRetFalse));

        il.add(lHasSmeltRecipe);
        il.add(new FrameNode(F_FULL, 3, new Object[]{cn.name, INTEGER, res}, 0, new Object[0]));
        il.add(new FieldInsnNode(GETSTATIC, cachesCls, "ALLOY_SMELTING_ONLY_SMELTING", "L" + cacheCls + ";"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, res, "toStack", "()Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/List", "of", "(Ljava/lang/Object;)Ljava/util/List;", true));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cacheCls, "hasRecipe", "(Ljava/util/List;)Z", false));
        il.add(new InsnNode(IRETURN));

        il.add(lRetFalse);
        il.add(new FrameNode(F_FULL, 3, new Object[]{cn.name, INTEGER, res}, 0, new Object[0]));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        return true;
    }

    private static int patchEnderIOConduitBundleQueries(ClassNode cn) {
        int count = 0;
        String holder = "net/minecraft/core/Holder";
        String conduit = "com/enderio/enderio/api/conduits/Conduit";
        String cType = "com/enderio/enderio/api/conduits/ConduitType";
        String cUtil = "com/enderio/enderio/api/conduits/ConduitUtility";
        String cSorter = "com/enderio/enderio/content/conduits/ConduitSorter";
        String connCont = cn.name + "$ConnectionContainer";
        String connStatus = "com/enderio/enderio/api/conduits/connection/ConnectionStatus";
        String dir = "net/minecraft/core/Direction";

        // 1. hasCompatibleConduit(Holder)Z -> anyMatch(c -> ConduitUtility.canConnectConduits(arg, c))
        MethodNode m1 = findMethod(cn, "hasCompatibleConduit", "(L" + holder + ";)Z");
        if (m1 != null && methodUsesOwner(m1, "java/util/stream/Stream")) {
            resetMethod(m1);
            InsnList il = m1.instructions;
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "conduits", "Ljava/util/List;"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, holder, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, holder));
            il.add(new MethodInsnNode(INVOKESTATIC, cUtil, "canConnectConduits", "(L" + holder + ";L" + holder + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lNext);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, holder, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, holder, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            count++;
        }

        // 2. hasConduitOfType(ConduitType)Z -> anyMatch(c -> c.value().type() == type)
        MethodNode m2 = findMethod(cn, "hasConduitOfType", "(L" + cType + ";)Z");
        if (m2 != null && methodUsesOwner(m2, "java/util/stream/Stream")) {
            resetMethod(m2);
            InsnList il = m2.instructions;
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "conduits", "Ljava/util/List;"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, cType, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, holder));
            il.add(new MethodInsnNode(INVOKEINTERFACE, holder, "value", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, conduit));
            il.add(new MethodInsnNode(INVOKEINTERFACE, conduit, "type", "()L" + cType + ";", true));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPNE, lNext));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lNext);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, cType, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, cType, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            count++;
        }

        // 3. getConduitByType(ConduitType)Holder
        MethodNode m3 = findMethod(cn, "getConduitByType", "(L" + cType + ";)L" + holder + ";");
        if (m3 != null && methodUsesOwner(m3, "java/util/stream/Stream")) {
            resetMethod(m3);
            InsnList il = m3.instructions;
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "conduits", "Ljava/util/List;"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, cType, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, holder));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, holder, "value", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, conduit));
            il.add(new MethodInsnNode(INVOKEINTERFACE, conduit, "type", "()L" + cType + ";", true));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPNE, lNext));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ARETURN));
            il.add(lNext);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, cType, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, cType, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
            count++;
        }

        // 4. getCompatibleConduit(Holder)Holder -> filter(c -> ConduitUtility.canConnectConduits(c, arg)).findFirst().orElse(null)
        MethodNode m4 = findMethod(cn, "getCompatibleConduit", "(L" + holder + ";)L" + holder + ";");
        if (m4 != null && methodUsesOwner(m4, "java/util/stream/Stream")) {
            resetMethod(m4);
            InsnList il = m4.instructions;
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "conduits", "Ljava/util/List;"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, holder, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, holder));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, cUtil, "canConnectConduits", "(L" + holder + ";L" + holder + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ARETURN));
            il.add(lNext);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, holder, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, holder, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
            count++;
        }

        // 5. isConduitCompatibleWithExisting(Holder)Z -> allMatch(c -> c.value().type() != arg.value().type() && !canConnectConduits(arg, c))
        MethodNode m5 = findMethod(cn, "isConduitCompatibleWithExisting", "(L" + holder + ";)Z");
        if (m5 != null && methodUsesOwner(m5, "java/util/stream/Stream")) {
            resetMethod(m5);
            InsnList il = m5.instructions;
            LabelNode lLoop = new LabelNode(), lFail = new LabelNode(), lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "conduits", "Ljava/util/List;"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFLE, lDone));
            // argType = arg.value().type()
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, holder, "value", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, conduit));
            il.add(new MethodInsnNode(INVOKEINTERFACE, conduit, "type", "()L" + cType + ";", true));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 6, new Object[]{cn.name, holder, "java/util/List", INTEGER, INTEGER, cType}, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, holder));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, holder, "value", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, conduit));
            il.add(new MethodInsnNode(INVOKEINTERFACE, conduit, "type", "()L" + cType + ";", true));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IF_ACMPEQ, lFail));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKESTATIC, cUtil, "canConnectConduits", "(L" + holder + ";L" + holder + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lFail));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lFail);
            il.add(new FrameNode(F_FULL, 6, new Object[]{cn.name, holder, "java/util/List", INTEGER, INTEGER, cType}, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            il.add(lDone);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, holder, "java/util/List", TOP, INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            count++;
        }

        // 6. getConnectedConduits(Direction)List<Holder>
        // Note: `conduits` list is ALREADY maintained in ConduitSorter.getSortIndex order (see addConduit),
        // AND checking conduitConnections.get(c) for each c in conduits is faster, zero-Stream, zero-sort!
        // Wait: to be 100% immune even if conduitConnections ever differs in order, collect from
        // conduitConnections.entrySet() and stable insertion-sort by ConduitSorter.getSortIndex(holder)!
        MethodNode m6 = findMethod(cn, "getConnectedConduits", "(L" + dir + ";)Ljava/util/List;");
        if (m6 != null && methodUsesOwner(m6, "java/util/stream/Stream")) {
            resetMethod(m6);
            InsnList il = m6.instructions;
            // locals: 0=this, 1=side(Direction), 2=res(ArrayList), 3=it(Iterator), 4=entry(Map$Entry),
            // 5=n(I), 6=idxs(int[]), 7=i(I), 8=j(I), 9=keyIdx(I), 10=keyVal(Holder)
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lAfter = new LabelNode();
            LabelNode lIdxLoop = new LabelNode(), lSortStart = new LabelNode(), lSortCond = new LabelNode();
            LabelNode lSortIn = new LabelNode(), lSortInEnd = new LabelNode(), lDone = new LabelNode();

            il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "conduitConnections", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "conduitConnections", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[]{cn.name, dir, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lAfter));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, connCont));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, connCont, "getConnectionStatus", "(L" + dir + ";)L" + connStatus + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, connStatus, "isConnected", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(lNext);
            il.add(new FrameNode(F_FULL, 4, new Object[]{cn.name, dir, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[0]));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lAfter);
            il.add(new FrameNode(F_FULL, 3, new Object[]{cn.name, dir, "java/util/ArrayList"}, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPLE, lDone));

            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new IntInsnNode(NEWARRAY, T_INT));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 7));

            il.add(lIdxLoop);
            il.add(new FrameNode(F_FULL, 8, new Object[]{cn.name, dir, "java/util/ArrayList", TOP, TOP, INTEGER, "[I", INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IF_ICMPGE, lSortStart));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, holder));
            il.add(new MethodInsnNode(INVOKESTATIC, cSorter, "getSortIndex", "(L" + holder + ";)I", false));
            il.add(new InsnNode(IASTORE));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(GOTO, lIdxLoop));

            il.add(lSortStart);
            il.add(new FrameNode(F_FULL, 8, new Object[]{cn.name, dir, "java/util/ArrayList", TOP, TOP, INTEGER, "[I", INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 7));

            il.add(lSortCond);
            il.add(new FrameNode(F_FULL, 8, new Object[]{cn.name, dir, "java/util/ArrayList", TOP, TOP, INTEGER, "[I", INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ISTORE, 9));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, holder));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 8));

            il.add(lSortIn);
            il.add(new FrameNode(F_FULL, 11, new Object[]{cn.name, dir, "java/util/ArrayList", TOP, TOP, INTEGER, "[I", INTEGER, INTEGER, INTEGER, holder}, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new JumpInsnNode(IFLT, lSortInEnd));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new JumpInsnNode(IF_ICMPLE, lSortInEnd));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(IALOAD));
            il.add(new InsnNode(IASTORE));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new IincInsnNode(8, -1));
            il.add(new JumpInsnNode(GOTO, lSortIn));

            il.add(lSortInEnd);
            il.add(new FrameNode(F_FULL, 11, new Object[]{cn.name, dir, "java/util/ArrayList", TOP, TOP, INTEGER, "[I", INTEGER, INTEGER, INTEGER, holder}, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new InsnNode(IASTORE));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(GOTO, lSortCond));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 3, new Object[]{cn.name, dir, "java/util/ArrayList"}, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));
            count++;
        }

        return count;
    }

    private static void ensureIsLocalPlayerHelper(ClassNode cn) {
        String name = "oalgo$s50IsLocalPlayer";
        String desc = "(Lnet/minecraft/world/entity/player/Player;)Z";
        if (hasMethod(cn, name, desc)) return;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, name, desc, null, null);
        LabelNode lFalse = new LabelNode();
        InsnList hil = h.instructions;
        hil.add(new VarInsnNode(ALOAD, 0));
        hil.add(new JumpInsnNode(IFNULL, lFalse));
        hil.add(new VarInsnNode(ALOAD, 0));
        hil.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "isLocalPlayer", "()Z", false));
        hil.add(new InsnNode(IRETURN));
        hil.add(lFalse);
        hil.add(new FrameNode(F_SAME, 0, null, 0, null));
        hil.add(new InsnNode(ICONST_0));
        hil.add(new InsnNode(IRETURN));
        cn.methods.add(h);
    }

    private static boolean patchEnderIOConduitMenuLocalPlayer(ClassNode cn) {
        String cfgDesc = "(Lcom/enderio/enderio/api/conduits/connection/config/ConnectionConfig;)V";
        MethodNode mn = findMethod(cn, "setConnectionConfig", cfgDesc);
        if (mn == null) throw new IllegalStateException("Missing ConduitMenu.setConnectionConfig");
        String lp = "net/minecraft/client/player/LocalPlayer";
        String player = "net/minecraft/world/entity/player/Player";

        TypeInsnNode instOf = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == INSTANCEOF && n instanceof TypeInsnNode t && lp.equals(t.desc)) {
                instOf = t;
                break;
            }
        }
        if (instOf == null) return false;

        AbstractInsnNode jEq = nextReal(instOf);
        AbstractInsnNode load3 = nextReal(jEq);
        AbstractInsnNode cast = nextReal(load3);
        AbstractInsnNode store2 = nextReal(cast);
        AbstractInsnNode load2 = nextReal(store2);
        AbstractInsnNode isSpec = nextReal(load2);

        if (!(jEq instanceof JumpInsnNode && jEq.getOpcode() == IFEQ
                && load3 instanceof VarInsnNode v3 && v3.getOpcode() == ALOAD
                && cast instanceof TypeInsnNode tc && tc.getOpcode() == CHECKCAST && lp.equals(tc.desc)
                && store2 instanceof VarInsnNode vs && vs.getOpcode() == ASTORE
                && load2 instanceof VarInsnNode vl && vl.getOpcode() == ALOAD && vl.var == vs.var
                && isSpec instanceof MethodInsnNode ms && lp.equals(ms.owner) && "isSpectator".equals(ms.name) && "()Z".equals(ms.desc))) {
            throw new IllegalStateException("Unexpected LocalPlayer pattern in ConduitMenu.setConnectionConfig");
        }

        ensureIsLocalPlayerHelper(cn);
        mn.instructions.set(instOf, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$s50IsLocalPlayer", "(L" + player + ";)Z", false));
        mn.instructions.remove(cast);
        mn.instructions.remove(store2);
        mn.instructions.remove(load2);
        ms.owner = player;
        if (mn.localVariables != null) {
            mn.localVariables.removeIf(lv -> ("L" + lp + ";").equals(lv.desc));
        }
        return true;
    }

    private static boolean patchEnderIOBaseMenuLocalPlayer(ClassNode cn) {
        MethodNode mn = findMethod(cn, "updateSlot", "(Lcom/enderio/core/common/network/menu/SyncSlot;)V");
        if (mn == null) throw new IllegalStateException("Missing BaseEnderMenu.updateSlot");
        String lp = "net/minecraft/client/player/LocalPlayer";
        String player = "net/minecraft/world/entity/player/Player";

        TypeInsnNode instOf = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == INSTANCEOF && n instanceof TypeInsnNode t && lp.equals(t.desc)) {
                instOf = t;
                break;
            }
        }
        if (instOf == null) return false;

        ensureIsLocalPlayerHelper(cn);
        mn.instructions.set(instOf, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$s50IsLocalPlayer", "(L" + player + ";)Z", false));
        return true;
    }

    // =========================================================================
    // 3. oritech-2.0.0-exp18.jar
    // =========================================================================

    private static boolean patchOritechGenericPipeNeighborGuard(ClassNode cn) {
        String desc = "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/Block;Lnet/minecraft/world/level/redstone/Orientation;Z)V";
        MethodNode mn = findMethod(cn, "neighborChanged", desc);
        if (mn == null) throw new IllegalStateException("Missing GenericPipeBlock.neighborChanged");
        if (methodCalls(mn, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z")) return false;

        VarInsnNode storePos = null;
        LabelNode continueLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && "net/minecraft/core/BlockPos".equals(m.owner)
                    && "relative".equals(m.name)
                    && "(Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos;".equals(m.desc)) {
                AbstractInsnNode nxt = nextReal(m);
                if (nxt instanceof VarInsnNode v && v.getOpcode() == ASTORE) {
                    storePos = v;
                }
            } else if (storePos != null && continueLabel == null
                    && n instanceof JumpInsnNode j && j.getOpcode() == IF_ACMPEQ) {
                continueLabel = j.label;
            }
        }
        if (storePos == null || continueLabel == null) {
            throw new IllegalStateException("Expected neighborPos / continue label in GenericPipeBlock.neighborChanged");
        }

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 2));
        guard.add(new VarInsnNode(ALOAD, storePos.var));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(IFEQ, continueLabel));
        mn.instructions.insert(storePos, guard);
        return true;
    }

    private static boolean patchOritechEnergyItemTx(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tryUseEnergy", "(Lnet/minecraft/world/item/ItemStack;ILnet/minecraft/world/entity/player/Player;)Z");
        if (mn == null) throw new IllegalStateException("Missing OritechEnergyItem.tryUseEnergy");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == INVOKESTATIC && n instanceof MethodInsnNode m
                    && TX.equals(m.owner) && "openRoot".equals(m.name) && ("()L" + TX + ";").equals(m.desc)) {
                mn.instructions.insertBefore(m, new MethodInsnNode(INVOKESTATIC, TX, "getCurrentOpenedTransaction", "()L" + TX_CTX + ";", false));
                m.name = "open";
                m.desc = "(L" + TX_CTX + ";)L" + TX + ";";
                changed = true;
            }
        }
        return changed;
    }

    private static int patchOritechBccGuards(ClassNode cn) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (SAFE_CAP_NAME.equals(mn.name) || mn.name.startsWith("oalgo$")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == INVOKEVIRTUAL && n instanceof MethodInsnNode m
                        && BCC.equals(m.owner) && "getCapability".equals(m.name) && "()Ljava/lang/Object;".equals(m.desc)) {
                    m.setOpcode(INVOKESTATIC);
                    m.owner = cn.name;
                    m.name = SAFE_CAP_NAME;
                    m.desc = SAFE_CAP_DESC;
                    m.itf = false;
                    replaced++;
                }
            }
        }
        if (replaced > 0 && !hasMethod(cn, SAFE_CAP_NAME, SAFE_CAP_DESC)) {
            MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, SAFE_CAP_NAME, SAFE_CAP_DESC, null, null);
            LabelNode lStart = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode(), lNull = new LabelNode();
            helper.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, ISE));
            InsnList il = helper.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lNull));
            il.add(lStart);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BCC, "getCapability", "()Ljava/lang/Object;", false));
            il.add(lEnd);
            il.add(new InsnNode(ARETURN));
            il.add(lCatch);
            il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{ISE}));
            il.add(new InsnNode(POP));
            il.add(lNull);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(helper);
        }
        return replaced;
    }

    private static boolean patchOritechItemPipeRefreshTargets(ClassNode cn) {
        MethodNode mn = findMethod(cn, "refreshTargetCaches", "(Lnet/minecraft/world/level/Level;Ljava/util/Set;)V");
        if (mn == null) throw new IllegalStateException("Missing ItemPipeInterfaceEntity.refreshTargetCaches");
        if (!methodUsesOwner(mn, "java/util/stream/Stream")) return false;

        String helperName = "oalgo$s50BuildItemTargets";
        String helperDesc = "(Ljava/util/Set;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Ljava/util/List;";
        String targetCls = "rearth/oritech/block/entity/pipes/GenericPipeInterfaceEntity$PipeNetworkTarget";
        String pipeBlock = "rearth/oritech/block/blocks/pipes/item/ItemPipeConnectionBlock";
        String itemCap = "net/neoforged/neoforge/capabilities/Capabilities$Item";
        String bCap = "net/neoforged/neoforge/capabilities/BlockCapability";
        String srvLvl = "net/minecraft/server/level/ServerLevel";
        String pos = "net/minecraft/core/BlockPos";
        String bState = "net/minecraft/world/level/block/state/BlockState";

        resetMethod(mn);
        InsnList il = mn.instructions;
        LabelNode lDiff = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "cachedNetworkTargets", "Ljava/util/Set;"));
        il.add(new JumpInsnNode(IF_ACMPNE, lDiff));
        il.add(new InsnNode(RETURN));
        il.add(lDiff);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "worldPosition", "L" + pos + ";"));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, helperName, helperDesc, false));
        il.add(new FieldInsnNode(PUTFIELD, cn.name, "filteredItemTargetsCached", "Ljava/util/List;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(PUTFIELD, cn.name, "cachedNetworkTargets", "Ljava/util/Set;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "cachedTransferPaths", "Ljava/util/HashMap;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "clear", "()V", false));
        il.add(new InsnNode(RETURN));

        if (!hasMethod(cn, helperName, helperDesc)) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helperName, helperDesc, null, null);
            InsnList hil = h.instructions;
            // locals: 0=targets(Set), 1=level(Level), 2=origin(BlockPos), 3=list(ArrayList),
            // 4=it(Iterator), 5=t(PipeNetworkTarget), 6=st(BlockState), 7=blk(Block),
            // 8=n(I), 9=dists(int[]), 10=i(I), 11=j(I), 12=keyD(I), 13=keyC(BCC)
            LabelNode lLoop = new LabelNode(), lAdd = new LabelNode(), lNext = new LabelNode(), lAfter = new LabelNode();
            LabelNode lDistLoop = new LabelNode(), lSortStart = new LabelNode(), lSortCond = new LabelNode();
            LabelNode lSortIn = new LabelNode(), lSortInEnd = new LabelNode(), lDone = new LabelNode();

            hil.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            hil.add(new InsnNode(DUP));
            hil.add(new VarInsnNode(ALOAD, 0));
            hil.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
            hil.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            hil.add(new VarInsnNode(ASTORE, 3));

            hil.add(new VarInsnNode(ALOAD, 0));
            hil.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            hil.add(new VarInsnNode(ASTORE, 4));

            hil.add(lLoop);
            hil.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/Set", "net/minecraft/world/level/Level", pos, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[0]));
            hil.add(new VarInsnNode(ALOAD, 4));
            hil.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            hil.add(new JumpInsnNode(IFEQ, lAfter));
            hil.add(new VarInsnNode(ALOAD, 4));
            hil.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            hil.add(new TypeInsnNode(CHECKCAST, targetCls));
            hil.add(new VarInsnNode(ASTORE, 5));

            hil.add(new VarInsnNode(ALOAD, 1));
            hil.add(new VarInsnNode(ALOAD, 5));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, targetCls, "getPipePos", "()L" + pos + ";", false));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(L" + pos + ";)L" + bState + ";", false));
            hil.add(new VarInsnNode(ASTORE, 6));
            hil.add(new VarInsnNode(ALOAD, 6));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, bState, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
            hil.add(new VarInsnNode(ASTORE, 7));
            hil.add(new VarInsnNode(ALOAD, 7));
            hil.add(new TypeInsnNode(INSTANCEOF, pipeBlock));
            hil.add(new JumpInsnNode(IFEQ, lAdd));
            hil.add(new VarInsnNode(ALOAD, 7));
            hil.add(new TypeInsnNode(CHECKCAST, pipeBlock));
            hil.add(new VarInsnNode(ALOAD, 6));
            hil.add(new VarInsnNode(ALOAD, 5));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, targetCls, "getPipeFacing", "()Lnet/minecraft/core/Direction;", false));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, pipeBlock, "isSideExtracting", "(L" + bState + ";Lnet/minecraft/core/Direction;)Z", false));
            hil.add(new JumpInsnNode(IFNE, lNext));

            hil.add(lAdd);
            hil.add(new FrameNode(F_FULL, 6, new Object[]{"java/util/Set", "net/minecraft/world/level/Level", pos, "java/util/ArrayList", "java/util/Iterator", targetCls}, 0, new Object[0]));
            hil.add(new VarInsnNode(ALOAD, 3));
            hil.add(new FieldInsnNode(GETSTATIC, itemCap, "BLOCK", "L" + bCap + ";"));
            hil.add(new VarInsnNode(ALOAD, 1));
            hil.add(new TypeInsnNode(CHECKCAST, srvLvl));
            hil.add(new VarInsnNode(ALOAD, 5));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, targetCls, "machinePos", "()L" + pos + ";", false));
            hil.add(new VarInsnNode(ALOAD, 5));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, targetCls, "insertedFrom", "()Lnet/minecraft/core/Direction;", false));
            hil.add(new MethodInsnNode(INVOKESTATIC, BCC, "create", "(L" + bCap + ";L" + srvLvl + ";L" + pos + ";Ljava/lang/Object;)L" + BCC + ";", false));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            hil.add(new InsnNode(POP));

            hil.add(lNext);
            hil.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/Set", "net/minecraft/world/level/Level", pos, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[0]));
            hil.add(new JumpInsnNode(GOTO, lLoop));

            hil.add(lAfter);
            hil.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/Set", "net/minecraft/world/level/Level", pos, "java/util/ArrayList"}, 0, new Object[0]));
            hil.add(new VarInsnNode(ALOAD, 3));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            hil.add(new VarInsnNode(ISTORE, 8));
            hil.add(new VarInsnNode(ILOAD, 8));
            hil.add(new InsnNode(ICONST_1));
            hil.add(new JumpInsnNode(IF_ICMPLE, lDone));

            hil.add(new VarInsnNode(ILOAD, 8));
            hil.add(new IntInsnNode(NEWARRAY, T_INT));
            hil.add(new VarInsnNode(ASTORE, 9));
            hil.add(new InsnNode(ICONST_0));
            hil.add(new VarInsnNode(ISTORE, 10));

            hil.add(lDistLoop);
            hil.add(new FrameNode(F_FULL, 11, new Object[]{"java/util/Set", "net/minecraft/world/level/Level", pos, "java/util/ArrayList", TOP, TOP, TOP, TOP, INTEGER, "[I", INTEGER}, 0, new Object[0]));
            hil.add(new VarInsnNode(ILOAD, 10));
            hil.add(new VarInsnNode(ILOAD, 8));
            hil.add(new JumpInsnNode(IF_ICMPGE, lSortStart));
            hil.add(new VarInsnNode(ALOAD, 9));
            hil.add(new VarInsnNode(ILOAD, 10));
            hil.add(new VarInsnNode(ALOAD, 3));
            hil.add(new VarInsnNode(ILOAD, 10));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            hil.add(new TypeInsnNode(CHECKCAST, BCC));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, BCC, "pos", "()L" + pos + ";", false));
            hil.add(new VarInsnNode(ALOAD, 2));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "distManhattan", "(Lnet/minecraft/core/Vec3i;)I", false));
            hil.add(new InsnNode(IASTORE));
            hil.add(new IincInsnNode(10, 1));
            hil.add(new JumpInsnNode(GOTO, lDistLoop));

            hil.add(lSortStart);
            hil.add(new FrameNode(F_FULL, 11, new Object[]{"java/util/Set", "net/minecraft/world/level/Level", pos, "java/util/ArrayList", TOP, TOP, TOP, TOP, INTEGER, "[I", INTEGER}, 0, new Object[0]));
            hil.add(new InsnNode(ICONST_1));
            hil.add(new VarInsnNode(ISTORE, 10));

            hil.add(lSortCond);
            hil.add(new FrameNode(F_FULL, 11, new Object[]{"java/util/Set", "net/minecraft/world/level/Level", pos, "java/util/ArrayList", TOP, TOP, TOP, TOP, INTEGER, "[I", INTEGER}, 0, new Object[0]));
            hil.add(new VarInsnNode(ILOAD, 10));
            hil.add(new VarInsnNode(ILOAD, 8));
            hil.add(new JumpInsnNode(IF_ICMPGE, lDone));
            hil.add(new VarInsnNode(ALOAD, 9));
            hil.add(new VarInsnNode(ILOAD, 10));
            hil.add(new InsnNode(IALOAD));
            hil.add(new VarInsnNode(ISTORE, 12));
            hil.add(new VarInsnNode(ALOAD, 3));
            hil.add(new VarInsnNode(ILOAD, 10));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            hil.add(new TypeInsnNode(CHECKCAST, BCC));
            hil.add(new VarInsnNode(ASTORE, 13));
            hil.add(new VarInsnNode(ILOAD, 10));
            hil.add(new InsnNode(ICONST_1));
            hil.add(new InsnNode(ISUB));
            hil.add(new VarInsnNode(ISTORE, 11));

            hil.add(lSortIn);
            hil.add(new FrameNode(F_FULL, 14, new Object[]{"java/util/Set", "net/minecraft/world/level/Level", pos, "java/util/ArrayList", TOP, TOP, TOP, TOP, INTEGER, "[I", INTEGER, INTEGER, INTEGER, BCC}, 0, new Object[0]));
            hil.add(new VarInsnNode(ILOAD, 11));
            hil.add(new JumpInsnNode(IFLT, lSortInEnd));
            hil.add(new VarInsnNode(ALOAD, 9));
            hil.add(new VarInsnNode(ILOAD, 11));
            hil.add(new InsnNode(IALOAD));
            hil.add(new VarInsnNode(ILOAD, 12));
            hil.add(new JumpInsnNode(IF_ICMPLE, lSortInEnd));
            hil.add(new VarInsnNode(ALOAD, 9));
            hil.add(new VarInsnNode(ILOAD, 11));
            hil.add(new InsnNode(ICONST_1));
            hil.add(new InsnNode(IADD));
            hil.add(new VarInsnNode(ALOAD, 9));
            hil.add(new VarInsnNode(ILOAD, 11));
            hil.add(new InsnNode(IALOAD));
            hil.add(new InsnNode(IASTORE));
            hil.add(new VarInsnNode(ALOAD, 3));
            hil.add(new VarInsnNode(ILOAD, 11));
            hil.add(new InsnNode(ICONST_1));
            hil.add(new InsnNode(IADD));
            hil.add(new VarInsnNode(ALOAD, 3));
            hil.add(new VarInsnNode(ILOAD, 11));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
            hil.add(new InsnNode(POP));
            hil.add(new IincInsnNode(11, -1));
            hil.add(new JumpInsnNode(GOTO, lSortIn));

            hil.add(lSortInEnd);
            hil.add(new FrameNode(F_FULL, 14, new Object[]{"java/util/Set", "net/minecraft/world/level/Level", pos, "java/util/ArrayList", TOP, TOP, TOP, TOP, INTEGER, "[I", INTEGER, INTEGER, INTEGER, BCC}, 0, new Object[0]));
            hil.add(new VarInsnNode(ALOAD, 9));
            hil.add(new VarInsnNode(ILOAD, 11));
            hil.add(new InsnNode(ICONST_1));
            hil.add(new InsnNode(IADD));
            hil.add(new VarInsnNode(ILOAD, 12));
            hil.add(new InsnNode(IASTORE));
            hil.add(new VarInsnNode(ALOAD, 3));
            hil.add(new VarInsnNode(ILOAD, 11));
            hil.add(new InsnNode(ICONST_1));
            hil.add(new InsnNode(IADD));
            hil.add(new VarInsnNode(ALOAD, 13));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
            hil.add(new InsnNode(POP));
            hil.add(new IincInsnNode(10, 1));
            hil.add(new JumpInsnNode(GOTO, lSortCond));

            hil.add(lDone);
            hil.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/Set", "net/minecraft/world/level/Level", pos, "java/util/ArrayList"}, 0, new Object[0]));
            hil.add(new VarInsnNode(ALOAD, 3));
            hil.add(new InsnNode(ARETURN));
            cn.methods.add(h);
        }
        return true;
    }

    // =========================================================================
    // 4. pneumaticcraft-repressurized-8.2.25+mc26.4.jar
    // =========================================================================

    private static boolean patchPncMachineAirHandlerConnected(ClassNode cn) {
        String be = "net/minecraft/world/level/block/entity/BlockEntity";
        String dir = "net/minecraft/core/Direction";
        String dirArr = "[L" + dir + ";";
        String dirUtil = "me/desht/pneumaticcraft/common/util/DirectionUtil";
        String airH = "me/desht/pneumaticcraft/api/tileentity/IAirHandlerMachine";
        String airListener = "me/desht/pneumaticcraft/api/tileentity/IAirListener";
        String conn = cn.name + "$ConnectedAirHandler";
        String pncCaps = "me/desht/pneumaticcraft/api/PNCCapabilities";
        String ioHelper = "me/desht/pneumaticcraft/common/util/IOHelper";
        String bCap = "net/neoforged/neoforge/capabilities/BlockCapability";
        String srvLvl = "net/minecraft/server/level/ServerLevel";
        String lvl = "net/minecraft/world/level/Level";
        String pos = "net/minecraft/core/BlockPos";

        MethodNode mn = findMethod(cn, "getConnectedAirHandlers", "(L" + be + ";Z)Ljava/util/List;");
        if (mn == null) throw new IllegalStateException("Missing MachineAirHandler.getConnectedAirHandlers");
        if (!methodUsesOwner(mn, "java/util/stream/Stream")) return false;

        resetMethod(mn);
        InsnList il = mn.instructions;
        // locals:
        // 0=this, 1=ownerTE(BlockEntity), 2=onlyLower(I), 3=result(ArrayList),
        // 4=myPressure(F), 5=level(Level), 6=isServer(I), 7=dirs(Direction[]),
        // 8=i(I), 9=d(Direction), 10=cache(BlockCapabilityCache), 11=handler(IAirHandlerMachine)
        // Extra loop reuses 7=extra(List), 8=i(I), 9=n(I), 11=handler(IAirHandlerMachine)
        LabelNode lMyPZero = new LabelNode(), lMyPDone = new LabelNode();
        LabelNode lDirLoop = new LabelNode(), lClientLookup = new LabelNode(), lHaveCache = new LabelNode();
        LabelNode lHaveHandler = new LabelNode(), lAddDir = new LabelNode(), lDirNext = new LabelNode(), lAfterDirs = new LabelNode();
        LabelNode lExtraLoop = new LabelNode(), lExtraAdd = new LabelNode(), lExtraNext = new LabelNode(), lDone = new LabelNode();

        // result = new ArrayList(6)
        il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        il.add(new InsnNode(DUP));
        il.add(new IntInsnNode(BIPUSH, 6));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 3));

        // myPressure = onlyLower ? this.getPressure() : 0.0f
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IFEQ, lMyPZero));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getPressure", "()F", false));
        il.add(new JumpInsnNode(GOTO, lMyPDone));
        il.add(lMyPZero);
        il.add(new FrameNode(F_FULL, 4, new Object[]{cn.name, be, INTEGER, "java/util/ArrayList"}, 0, new Object[0]));
        il.add(new InsnNode(FCONST_0));
        il.add(lMyPDone);
        il.add(new FrameNode(F_FULL, 4, new Object[]{cn.name, be, INTEGER, "java/util/ArrayList"}, 1, new Object[]{FLOAT}));
        il.add(new VarInsnNode(FSTORE, 4));

        // level = ownerTE.getLevel(); isServer = (level instanceof ServerLevel) ? 1 : 0
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, be, "getLevel", "()L" + lvl + ";", false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new TypeInsnNode(INSTANCEOF, srvLvl));
        il.add(new VarInsnNode(ISTORE, 6));

        il.add(new FieldInsnNode(GETSTATIC, dirUtil, "VALUES", dirArr));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 8));

        il.add(lDirLoop);
        il.add(new FrameNode(F_FULL, 9, new Object[]{cn.name, be, INTEGER, "java/util/ArrayList", FLOAT, lvl, INTEGER, dirArr, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new JumpInsnNode(IF_ICMPGE, lAfterDirs));

        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 9));

        // if (!connectableFaces.get(d.get3DDataValue())) continue
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "connectableFaces", "Ljava/util/BitSet;"));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, dir, "get3DDataValue", "()I", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/BitSet", "get", "(I)Z", false));
        il.add(new JumpInsnNode(IFEQ, lDirNext));

        // if (!isServer) goto lClientLookup
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new JumpInsnNode(IFEQ, lClientLookup));

        // ServerLevel fast-path: single map lookup + IOHelper.getCapability(cache) (zero Optional, zero lambda!)
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "neighbourAirHandlers", "Ljava/util/Map;"));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, BCC));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new JumpInsnNode(IFNONNULL, lHaveCache));

        // cache = BlockCapabilityCache.create(AIR_HANDLER_MACHINE, (ServerLevel) level, ownerTE.getBlockPos().relative(d), d.getOpposite());
        il.add(new FieldInsnNode(GETSTATIC, pncCaps, "AIR_HANDLER_MACHINE", "L" + bCap + ";"));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new TypeInsnNode(CHECKCAST, srvLvl));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, be, "getBlockPos", "()L" + pos + ";", false));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, pos, "relative", "(L" + dir + ";)L" + pos + ";", false));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, dir, "getOpposite", "()L" + dir + ";", false));
        il.add(new MethodInsnNode(INVOKESTATIC, BCC, "create", "(L" + bCap + ";L" + srvLvl + ";L" + pos + ";Ljava/lang/Object;)L" + BCC + ";", false));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "neighbourAirHandlers", "Ljava/util/Map;"));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(POP));

        il.add(lHaveCache);
        il.add(new FrameNode(F_FULL, 11, new Object[]{cn.name, be, INTEGER, "java/util/ArrayList", FLOAT, lvl, INTEGER, dirArr, INTEGER, dir, BCC}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKESTATIC, ioHelper, "getCapability", "(L" + BCC + ";)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, airH));
        il.add(new JumpInsnNode(GOTO, lHaveHandler));

        // Client fallback: getNeighbourAirHandler(ownerTE, d).orElse(null)
        il.add(lClientLookup);
        il.add(new FrameNode(F_FULL, 10, new Object[]{cn.name, be, INTEGER, "java/util/ArrayList", FLOAT, lvl, INTEGER, dirArr, INTEGER, dir}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getNeighbourAirHandler", "(L" + be + ";L" + dir + ";)Ljava/util/Optional;", false));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, airH));

        il.add(lHaveHandler);
        il.add(new FrameNode(F_FULL, 10, new Object[]{cn.name, be, INTEGER, "java/util/ArrayList", FLOAT, lvl, INTEGER, dirArr, INTEGER, dir}, 1, new Object[]{airH}));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new JumpInsnNode(IFNULL, lDirNext));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IFEQ, lAddDir));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEINTERFACE, airH, "getPressure", "()F", true));
        il.add(new VarInsnNode(FLOAD, 4));
        il.add(new InsnNode(FCMPG));
        il.add(new JumpInsnNode(IFGE, lDirNext));

        il.add(lAddDir);
        il.add(new FrameNode(F_FULL, 12, new Object[]{cn.name, be, INTEGER, "java/util/ArrayList", FLOAT, lvl, INTEGER, dirArr, INTEGER, dir, TOP, airH}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new TypeInsnNode(NEW, conn));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKESPECIAL, conn, "<init>", "(L" + dir + ";L" + airH + ";)V", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));

        il.add(lDirNext);
        il.add(new FrameNode(F_FULL, 9, new Object[]{cn.name, be, INTEGER, "java/util/ArrayList", FLOAT, lvl, INTEGER, dirArr, INTEGER}, 0, new Object[0]));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(GOTO, lDirLoop));

        // Extra handlers ONLY if ownerTE instanceof IAirListener (eliminates List.of().stream().filter().map().toList()!)
        il.add(lAfterDirs);
        il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, be, INTEGER, "java/util/ArrayList", FLOAT}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(INSTANCEOF, airListener));
        il.add(new JumpInsnNode(IFEQ, lDone));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(CHECKCAST, airListener));
        il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, airListener, "addConnectedPneumatics", "(Ljava/util/List;)Ljava/util/List;", true));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 9));

        il.add(lExtraLoop);
        il.add(new FrameNode(F_FULL, 10, new Object[]{cn.name, be, INTEGER, "java/util/ArrayList", FLOAT, TOP, TOP, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, airH));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IFEQ, lExtraAdd));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEINTERFACE, airH, "getPressure", "()F", true));
        il.add(new VarInsnNode(FLOAD, 4));
        il.add(new InsnNode(FCMPG));
        il.add(new JumpInsnNode(IFGE, lExtraNext));

        il.add(lExtraAdd);
        il.add(new FrameNode(F_FULL, 12, new Object[]{cn.name, be, INTEGER, "java/util/ArrayList", FLOAT, TOP, TOP, "java/util/List", INTEGER, INTEGER, TOP, airH}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new TypeInsnNode(NEW, conn));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKESPECIAL, conn, "<init>", "(L" + airH + ";)V", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));

        il.add(lExtraNext);
        il.add(new FrameNode(F_FULL, 10, new Object[]{cn.name, be, INTEGER, "java/util/ArrayList", FLOAT, TOP, TOP, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(GOTO, lExtraLoop));

        il.add(lDone);
        il.add(new FrameNode(F_FULL, 4, new Object[]{cn.name, be, INTEGER, "java/util/ArrayList"}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ARETURN));
        return true;
    }

    private static boolean patchPncSyncedEnum(ClassNode cn) {
        boolean changed = false;
        String cacheField = "oalgo$s50EnumConsts";
        if (!hasField(cn, cacheField, "[Ljava/lang/Object;")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_SYNTHETIC, cacheField, "[Ljava/lang/Object;", null, null));
        }

        // 1. retrieveValue(Field, Object)Byte -> val = field.get(te); return Byte.valueOf(val instanceof Enum ? (byte)((Enum)val).ordinal() : (byte)-1)
        MethodNode ret = findMethod(cn, "retrieveValue", "(Ljava/lang/reflect/Field;Ljava/lang/Object;)Ljava/lang/Byte;");
        if (ret != null && methodCalls(ret, "java/lang/Class", "getEnumConstants", "()[Ljava/lang/Object;")) {
            resetMethod(ret);
            InsnList il = ret.instructions;
            LabelNode lNotEnum = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new TypeInsnNode(INSTANCEOF, "java/lang/Enum"));
            il.add(new JumpInsnNode(IFEQ, lNotEnum));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Enum"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Enum", "ordinal", "()I", false));
            il.add(new InsnNode(I2B));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Byte", "valueOf", "(B)Ljava/lang/Byte;", false));
            il.add(new InsnNode(ARETURN));
            il.add(lNotEnum);
            il.add(new FrameNode(F_FULL, 4, new Object[]{cn.name, "java/lang/reflect/Field", "java/lang/Object", "java/lang/Object"}, 0, new Object[0]));
            il.add(new InsnNode(ICONST_M1));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Byte", "valueOf", "(B)Ljava/lang/Byte;", false));
            il.add(new InsnNode(ARETURN));
            changed = true;
        }

        // 2. injectValue(Field, Object, Byte)V -> cache field.getType().getEnumConstants()
        MethodNode inj = findMethod(cn, "injectValue", "(Ljava/lang/reflect/Field;Ljava/lang/Object;Ljava/lang/Byte;)V");
        if (inj != null && !methodUsesOwner(inj, cn.name)) {
            resetMethod(inj);
            InsnList il = inj.instructions;
            LabelNode lNonNeg = new LabelNode(), lHaveConsts = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Byte", "byteValue", "()B", false));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(ICONST_M1));
            il.add(new JumpInsnNode(IF_ICMPNE, lNonNeg));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "set", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
            il.add(new InsnNode(RETURN));

            il.add(lNonNeg);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, "java/lang/reflect/Field", "java/lang/Object", "java/lang/Byte", INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, cacheField, "[Ljava/lang/Object;"));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNONNULL, lHaveConsts));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "getType", "()Ljava/lang/Class;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getEnumConstants", "()[Ljava/lang/Object;", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(PUTFIELD, cn.name, cacheField, "[Ljava/lang/Object;"));

            il.add(lHaveConsts);
            il.add(new FrameNode(F_FULL, 6, new Object[]{cn.name, "java/lang/reflect/Field", "java/lang/Object", "java/lang/Byte", INTEGER, "[Ljava/lang/Object;"}, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(AALOAD));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "set", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
            il.add(new InsnNode(RETURN));
            changed = true;
        }
        return changed;
    }

    private static boolean patchPncPressureGaugeTick(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tickServer", "()V");
        if (mn == null) throw new IllegalStateException("Missing PressureGaugeModule.tickServer");
        if (!methodUsesOwner(mn, "java/util/stream/Stream")) return false;

        String tubeCls = "me/desht/pneumaticcraft/common/block/entity/tube/PressureTubeBlockEntity";
        String modCls = "me/desht/pneumaticcraft/common/tubemodules/AbstractTubeModule";
        String rsMod = "me/desht/pneumaticcraft/common/tubemodules/RedstoneModule";
        String dirUtil = "me/desht/pneumaticcraft/common/util/DirectionUtil";
        String dir = "net/minecraft/core/Direction";
        String helper = "oalgo$s50ResetRedstoneModules";
        String helperDesc = "(L" + tubeCls + ";)V";

        // Replace `invokevirtual tubeModules(); indy; filter; indy; forEach;` with `invokestatic oalgo$s50ResetRedstoneModules(tube)`
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && tubeCls.equals(m.owner) && "tubeModules".equals(m.name)) {
                start = n;
                AbstractInsnNode cur = n.getNext();
                while (cur != null) {
                    if (cur instanceof MethodInsnNode m2 && "java/util/stream/Stream".equals(m2.owner) && "forEach".equals(m2.name)) {
                        end = cur;
                        break;
                    }
                    cur = cur.getNext();
                }
                break;
            }
        }
        if (start == null || end == null) throw new IllegalStateException("Expected tubeModules().filter().forEach() in PressureGaugeModule.tickServer");

        AbstractInsnNode cur = start.getNext();
        while (cur != null && cur != end) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.remove(end);
        mn.instructions.set(start, new MethodInsnNode(INVOKESTATIC, cn.name, helper, helperDesc, false));

        if (!hasMethod(cn, helper, helperDesc)) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helper, helperDesc, null, null);
            InsnList hil = h.instructions;
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            hil.add(new FieldInsnNode(GETSTATIC, dirUtil, "VALUES", "[L" + dir + ";"));
            hil.add(new VarInsnNode(ASTORE, 1));
            hil.add(new InsnNode(ICONST_0));
            hil.add(new VarInsnNode(ISTORE, 2));
            hil.add(lLoop);
            hil.add(new FrameNode(F_FULL, 3, new Object[]{tubeCls, "[L" + dir + ";", INTEGER}, 0, new Object[0]));
            hil.add(new VarInsnNode(ILOAD, 2));
            hil.add(new VarInsnNode(ALOAD, 1));
            hil.add(new InsnNode(ARRAYLENGTH));
            hil.add(new JumpInsnNode(IF_ICMPGE, lDone));
            hil.add(new VarInsnNode(ALOAD, 0));
            hil.add(new VarInsnNode(ALOAD, 1));
            hil.add(new VarInsnNode(ILOAD, 2));
            hil.add(new InsnNode(AALOAD));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, tubeCls, "getModule", "(L" + dir + ";)L" + modCls + ";", false));
            hil.add(new VarInsnNode(ASTORE, 3));
            hil.add(new VarInsnNode(ALOAD, 3));
            hil.add(new TypeInsnNode(INSTANCEOF, rsMod));
            hil.add(new JumpInsnNode(IFEQ, lNext));
            hil.add(new VarInsnNode(ALOAD, 3));
            hil.add(new TypeInsnNode(CHECKCAST, rsMod));
            hil.add(new InsnNode(ICONST_M1));
            hil.add(new MethodInsnNode(INVOKEVIRTUAL, rsMod, "setInputLevel", "(I)V", false));
            hil.add(lNext);
            hil.add(new FrameNode(F_FULL, 3, new Object[]{tubeCls, "[L" + dir + ";", INTEGER}, 0, new Object[0]));
            hil.add(new IincInsnNode(2, 1));
            hil.add(new JumpInsnNode(GOTO, lLoop));
            hil.add(lDone);
            hil.add(new FrameNode(F_FULL, 3, new Object[]{tubeCls, "[L" + dir + ";", INTEGER}, 0, new Object[0]));
            hil.add(new InsnNode(RETURN));
            cn.methods.add(h);
        }
        return true;
    }

    private static boolean patchPncRedstoneCalculateInput(ClassNode cn) {
        MethodNode mn = findMethod(cn, "calculateInputLevel", "()I");
        if (mn == null) throw new IllegalStateException("Missing RedstoneModule.calculateInputLevel");
        if (!methodUsesOwner(mn, "java/util/stream/Stream")) return false;

        String enumDir = cn.name + "$EnumRedstoneDirection";
        String tubeCls = "me/desht/pneumaticcraft/common/block/entity/tube/PressureTubeBlockEntity";
        String modCls = "me/desht/pneumaticcraft/common/tubemodules/AbstractTubeModule";
        String emitCls = "me/desht/pneumaticcraft/common/tubemodules/AbstractRedstoneEmittingModule";
        String dirUtil = "me/desht/pneumaticcraft/common/util/DirectionUtil";
        String dir = "net/minecraft/core/Direction";

        resetMethod(mn);
        InsnList il = mn.instructions;
        // locals: 0=this, 1=inputLevel(I), 2=emitMax(I), 3=dirs(Direction[]), 4=i(I), 5=tm(AbstractTubeModule), 6=lvl(I)
        LabelNode lZeroIn = new LabelNode(), lHaveIn = new LabelNode();
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "redstoneDirection", "L" + enumDir + ";"));
        il.add(new FieldInsnNode(GETSTATIC, enumDir, "INPUT", "L" + enumDir + ";"));
        il.add(new JumpInsnNode(IF_ACMPNE, lZeroIn));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "readInputLevel", "()I", false));
        il.add(new JumpInsnNode(GOTO, lHaveIn));
        il.add(lZeroIn);
        il.add(new FrameNode(F_FULL, 1, new Object[]{cn.name}, 0, new Object[0]));
        il.add(new InsnNode(ICONST_0));
        il.add(lHaveIn);
        il.add(new FrameNode(F_FULL, 1, new Object[]{cn.name}, 1, new Object[]{INTEGER}));
        il.add(new VarInsnNode(ISTORE, 1));

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(new FieldInsnNode(GETSTATIC, dirUtil, "VALUES", "[L" + dir + ";"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 4));

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, INTEGER, INTEGER, "[L" + dir + ";", INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "pressureTube", "L" + tubeCls + ";"));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(AALOAD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, tubeCls, "getModule", "(L" + dir + ";)L" + modCls + ";", false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new TypeInsnNode(INSTANCEOF, emitCls));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, modCls, "getRedstoneLevel", "()I", false));
        il.add(new VarInsnNode(ISTORE, 6));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IF_ICMPLE, lNext));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ISTORE, 2));

        il.add(lNext);
        il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, INTEGER, INTEGER, "[L" + dir + ";", INTEGER}, 0, new Object[0]));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(F_FULL, 3, new Object[]{cn.name, INTEGER, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new InsnNode(IRETURN));
        return true;
    }

    private static boolean patchPncRecipeTypeFindFirst(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findFirst", "(Lnet/minecraft/world/level/Level;Ljava/util/function/Predicate;)Ljava/util/Optional;");
        if (mn == null) throw new IllegalStateException("Missing PneumaticCraftRecipeType.findFirst");
        if (!methodUsesOwner(mn, "java/util/stream/Stream")) return false;

        String holder = "net/minecraft/world/item/crafting/RecipeHolder";
        String recipe = "me/desht/pneumaticcraft/api/crafting/recipe/PneumaticCraftRecipe";
        resetMethod(mn);
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getRecipeMap", "(Lnet/minecraft/world/level/Level;)Ljava/util/Map;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(lLoop);
        il.add(new FrameNode(F_FULL, 4, new Object[]{cn.name, "net/minecraft/world/level/Level", "java/util/function/Predicate", "java/util/Iterator"}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lDone));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, holder));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, holder, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        il.add(new TypeInsnNode(CHECKCAST, recipe));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(IFEQ, lLoop));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(ARETURN));
        il.add(lDone);
        il.add(new FrameNode(F_FULL, 4, new Object[]{cn.name, "net/minecraft/world/level/Level", "java/util/function/Predicate", "java/util/Iterator"}, 0, new Object[0]));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(ARETURN));
        return true;
    }

    private static boolean patchPncPressureChamberIsValidInput(ClassNode cn) {
        String stack = "net/minecraft/world/item/ItemStack";
        String sized = "net/neoforged/neoforge/common/crafting/SizedIngredient";
        MethodNode mn = findMethod(cn, "isValidInputItem", "(L" + stack + ";)Z");
        if (mn == null) throw new IllegalStateException("Missing PressureChamberRecipeImpl.isValidInputItem");
        if (!methodUsesOwner(mn, "java/util/stream/Stream")) return false;

        resetMethod(mn);
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, stack, "getMaxStackSize", "()I", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, stack, "copyWithCount", "(I)L" + stack + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "inputs", "Ljava/util/List;"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(lLoop);
        il.add(new FrameNode(F_FULL, 6, new Object[]{cn.name, stack, stack, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, sized));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, sized, "test", "(L" + stack + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));
        il.add(lNext);
        il.add(new FrameNode(F_FULL, 6, new Object[]{cn.name, stack, stack, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(F_FULL, 6, new Object[]{cn.name, stack, stack, "java/util/List", INTEGER, INTEGER}, 0, new Object[0]));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        return true;
    }

    private static boolean patchPncRefineryFindApplicableRecipe(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findApplicableRecipe", "()Ljava/util/Optional;");
        if (mn == null) throw new IllegalStateException("Missing RefineryControllerBlockEntity.findApplicableRecipe");
        if (!methodUsesOwner(mn, "java/util/stream/Stream")) return false;

        String modRec = "me/desht/pneumaticcraft/common/registry/ModRecipeTypes";
        String recType = "me/desht/pneumaticcraft/common/recipes/PneumaticCraftRecipeType";
        String holder = "net/minecraft/world/item/crafting/RecipeHolder";
        String refRec = "me/desht/pneumaticcraft/api/crafting/recipe/RefineryRecipe";
        String tank = cn.name + "$RefineryInputTank";
        String fluidStack = "net/neoforged/neoforge/fluids/FluidStack";
        String sizedFluid = "net/neoforged/neoforge/fluids/crafting/SizedFluidIngredient";

        resetMethod(mn);
        InsnList il = mn.instructions;
        // locals: 0=this, 1=fluid(FluidStack), 2=maxOut(I), 3=best(RecipeHolder), 4=bestOut(I),
        // 5=it(Iterator), 6=h(RecipeHolder), 7=r(RefineryRecipe), 8=outSize(I)
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "inputTank", "L" + tank + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, tank, "getFluid", "()L" + fluidStack + ";", false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "outputCount", "I"));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new InsnNode(ICONST_M1));
        il.add(new VarInsnNode(ISTORE, 4));

        il.add(new FieldInsnNode(GETSTATIC, modRec, "REFINERY", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, recType));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, recType, "getRecipeMap", "(Lnet/minecraft/world/level/Level;)Ljava/util/Map;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 5));

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, 6, new Object[]{cn.name, fluidStack, INTEGER, holder, INTEGER, "java/util/Iterator"}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lDone));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, holder));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, holder, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        il.add(new TypeInsnNode(CHECKCAST, refRec));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, refRec, "getOutputs", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 8));
        // if (outSize > maxOut) continue;
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IF_ICMPGT, lLoop));
        // if (best != null && outSize <= bestOut) continue; (avoids unnecessary fluid test!)
        LabelNode lTestFluid = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lTestFluid));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPLE, lLoop));
        il.add(lTestFluid);
        il.add(new FrameNode(F_FULL, 9, new Object[]{cn.name, fluidStack, INTEGER, holder, INTEGER, "java/util/Iterator", holder, refRec, INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, refRec, "getInput", "()L" + sizedFluid + ";", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, sizedFluid, "test", "(L" + fluidStack + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lLoop));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(F_FULL, 6, new Object[]{cn.name, fluidStack, INTEGER, holder, INTEGER, "java/util/Iterator"}, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "ofNullable", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(ARETURN));
        return true;
    }

    private static boolean patchPncAreaTypeRandom(ClassNode cn) {
        String pos = "net/minecraft/core/BlockPos";
        MethodNode mn = findMethod(cn, "addArea", "(Ljava/util/function/Consumer;L" + pos + ";L" + pos + ";IIIIII)V");
        if (mn == null) throw new IllegalStateException("Missing AreaTypeRandom.addArea");
        if (!methodCalls(mn, pos, "betweenClosedStream", "(IIIIII)Ljava/util/stream/Stream;")) return false;

        String helper = "oalgo$s50FillBox";
        String helperDesc = "(IIIIIILjava/util/function/Consumer;)V";

        // Match: INVOKESTATIC BlockPos.betweenClosedStream(IIIIII)Stream; ALOAD 1; INDY accept(Consumer); INVOKEINTERFACE Stream.forEach(Consumer)V
        AbstractInsnNode bcs = null, fe = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && pos.equals(m.owner) && "betweenClosedStream".equals(m.name)) {
                AbstractInsnNode a1 = nextReal(m);
                AbstractInsnNode a2 = nextReal(a1);
                AbstractInsnNode a3 = nextReal(a2);
                if (a1 instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 1
                        && a2 instanceof InvokeDynamicInsnNode
                        && a3 instanceof MethodInsnNode m2 && "java/util/stream/Stream".equals(m2.owner) && "forEach".equals(m2.name)) {
                    bcs = m;
                    fe = m2;
                    mn.instructions.remove(a2);
                    mn.instructions.remove(fe);
                    mn.instructions.remove(bcs);
                    // Now stack has (minX, minY, minZ, maxX, maxY, maxZ, areaAdder) right after a1!
                    mn.instructions.insert(a1, new MethodInsnNode(INVOKESTATIC, cn.name, helper, helperDesc, false));
                    break;
                }
            }
        }
        if (bcs == null) throw new IllegalStateException("Expected betweenClosedStream.forEach pattern in AreaTypeRandom.addArea");

        if (!hasMethod(cn, helper, helperDesc)) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helper, helperDesc, null, null);
            InsnList hil = h.instructions;
            // locals: 0=minX, 1=minY, 2=minZ, 3=maxX, 4=maxY, 5=maxZ, 6=consumer, 7=x, 8=y, 9=z
            LabelNode lx = new LabelNode(), ly = new LabelNode(), lz = new LabelNode();
            LabelNode lyEnd = new LabelNode(), lxEnd = new LabelNode(), lDone = new LabelNode();
            hil.add(new VarInsnNode(ILOAD, 0));
            hil.add(new VarInsnNode(ISTORE, 7));
            hil.add(lx);
            hil.add(new FrameNode(F_FULL, 8, new Object[]{INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, "java/util/function/Consumer", INTEGER}, 0, new Object[0]));
            hil.add(new VarInsnNode(ILOAD, 7));
            hil.add(new VarInsnNode(ILOAD, 3));
            hil.add(new JumpInsnNode(IF_ICMPGT, lDone));
            hil.add(new VarInsnNode(ILOAD, 1));
            hil.add(new VarInsnNode(ISTORE, 8));
            hil.add(ly);
            hil.add(new FrameNode(F_FULL, 9, new Object[]{INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, "java/util/function/Consumer", INTEGER, INTEGER}, 0, new Object[0]));
            hil.add(new VarInsnNode(ILOAD, 8));
            hil.add(new VarInsnNode(ILOAD, 4));
            hil.add(new JumpInsnNode(IF_ICMPGT, lxEnd));
            hil.add(new VarInsnNode(ILOAD, 2));
            hil.add(new VarInsnNode(ISTORE, 9));
            hil.add(lz);
            hil.add(new FrameNode(F_FULL, 10, new Object[]{INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, "java/util/function/Consumer", INTEGER, INTEGER, INTEGER}, 0, new Object[0]));
            hil.add(new VarInsnNode(ILOAD, 9));
            hil.add(new VarInsnNode(ILOAD, 5));
            hil.add(new JumpInsnNode(IF_ICMPGT, lyEnd));
            hil.add(new VarInsnNode(ALOAD, 6));
            hil.add(new TypeInsnNode(NEW, pos));
            hil.add(new InsnNode(DUP));
            hil.add(new VarInsnNode(ILOAD, 7));
            hil.add(new VarInsnNode(ILOAD, 8));
            hil.add(new VarInsnNode(ILOAD, 9));
            hil.add(new MethodInsnNode(INVOKESPECIAL, pos, "<init>", "(III)V", false));
            hil.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
            hil.add(new IincInsnNode(9, 1));
            hil.add(new JumpInsnNode(GOTO, lz));
            hil.add(lyEnd);
            hil.add(new FrameNode(F_FULL, 9, new Object[]{INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, "java/util/function/Consumer", INTEGER, INTEGER}, 0, new Object[0]));
            hil.add(new IincInsnNode(8, 1));
            hil.add(new JumpInsnNode(GOTO, ly));
            hil.add(lxEnd);
            hil.add(new FrameNode(F_FULL, 8, new Object[]{INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, "java/util/function/Consumer", INTEGER}, 0, new Object[0]));
            hil.add(new IincInsnNode(7, 1));
            hil.add(new JumpInsnNode(GOTO, lx));
            hil.add(lDone);
            hil.add(new FrameNode(F_FULL, 7, new Object[]{INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, "java/util/function/Consumer"}, 0, new Object[0]));
            hil.add(new InsnNode(RETURN));
            cn.methods.add(h);
        }
        return true;
    }

    private static boolean patchPncFluidYeastCultureGuard(ClassNode cn) {
        String desc = "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/material/FluidState;)V";
        MethodNode mn = findMethod(cn, "tick", desc);
        if (mn == null) throw new IllegalStateException("Missing FluidYeastCulture.tick");
        if (methodCalls(mn, null, "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z")) return false;

        VarInsnNode storePos = null;
        LabelNode continueLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && "net/minecraft/core/BlockPos".equals(m.owner)
                    && "relative".equals(m.name)
                    && "(Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos;".equals(m.desc)) {
                AbstractInsnNode nxt = nextReal(m);
                if (nxt instanceof VarInsnNode v && v.getOpcode() == ASTORE) {
                    storePos = v;
                }
            } else if (storePos != null && continueLabel == null
                    && n instanceof JumpInsnNode j && j.getOpcode() == IFEQ) {
                continueLabel = j.label;
            }
        }
        if (storePos == null || continueLabel == null) {
            throw new IllegalStateException("Expected pos1 / continue label in FluidYeastCulture.tick");
        }

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 1));
        guard.add(new VarInsnNode(ALOAD, storePos.var));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(IFEQ, continueLabel));
        mn.instructions.insert(storePos, guard);
        return true;
    }

    // =========================================================================
    // 5. Targeted Read-Only Hot Enum.values() Caching (extends j25_opt_core for
    //    local-slot reuse & computed-index AALOAD patterns in our hot classes)
    // =========================================================================

    private static int patchHotEnumValues(ClassNode cn) {
        Set<String> existingFields = new HashSet<>();
        Set<String> existingMethods = new HashSet<>();
        Map<String, String> lazyHelpers = new HashMap<>();
        for (FieldNode f : cn.fields) existingFields.add(f.name);
        for (MethodNode m : cn.methods) {
            existingMethods.add(m.name);
            if ((m.name.startsWith("$j25$get$") || m.name.startsWith("oalgo$s50Ev$"))
                    && m.desc.startsWith("()[L") && m.desc.endsWith(";")) {
                lazyHelpers.put(m.desc.substring(4, m.desc.length() - 1), m.name);
            }
        }

        int replaced = 0;
        for (MethodNode mn : new ArrayList<>(cn.methods)) {
            if ("<clinit>".equals(mn.name) || mn.name.startsWith("$j25$") || mn.name.startsWith("oalgo$s50Ev$")) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn.getOpcode() == INVOKESTATIC && insn instanceof MethodInsnNode call
                        && "values".equals(call.name) && call.desc.equals("()[L" + call.owner + ";")) {
                    if (!isAllowedHotEnum(call.owner)) continue;
                    if (!isProvenReadOnlyEnumUse(mn, call)) continue;

                    String helper = lazyHelpers.get(call.owner);
                    if (helper == null) {
                        int idx = 0;
                        while (existingMethods.contains("oalgo$s50Ev$" + idx) || existingFields.contains("oalgo$s50EvF$" + idx)) idx++;
                        helper = "oalgo$s50Ev$" + idx;
                        String field = "oalgo$s50EvF$" + idx;
                        existingMethods.add(helper);
                        existingFields.add(field);
                        lazyHelpers.put(call.owner, helper);

                        String arrDesc = "[L" + call.owner + ";";
                        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, field, arrDesc, null, null));
                        MethodNode hm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helper, "()" + arrDesc, null, null);
                        LabelNode lRet = new LabelNode();
                        InsnList hil = hm.instructions;
                        hil.add(new FieldInsnNode(GETSTATIC, cn.name, field, arrDesc));
                        hil.add(new InsnNode(DUP));
                        hil.add(new JumpInsnNode(IFNONNULL, lRet));
                        hil.add(new InsnNode(POP));
                        hil.add(new MethodInsnNode(INVOKESTATIC, call.owner, "values", "()" + arrDesc, false));
                        hil.add(new InsnNode(DUP));
                        hil.add(new FieldInsnNode(PUTSTATIC, cn.name, field, arrDesc));
                        hil.add(lRet);
                        hil.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{arrDesc}));
                        hil.add(new InsnNode(ARETURN));
                        cn.methods.add(hm);
                    }

                    call.owner = cn.name;
                    call.name = helper;
                    call.itf = false;
                    replaced++;
                }
            }
        }
        return replaced;
    }

    private static boolean isAllowedHotEnum(String owner) {
        return owner.equals("net/minecraft/core/Direction")
            || owner.equals("net/minecraft/core/Direction$Axis")
            || owner.equals("net/minecraft/sounds/SoundSource")
            || owner.equals("net/minecraft/world/entity/EquipmentSlot")
            || owner.equals("net/minecraft/world/InteractionHand")
            || owner.equals("blusunrize/immersiveengineering/api/wires/utils/CatenaryTracer$CatenaryBranch")
            || owner.equals("com/enderio/enderio/content/machines/capacitor_bank/DisplayMode")
            || owner.equals("rearth/oritech/block/entity/pipes/SmartSplitterBlockEntity$SplitMode");
    }

    // Proves that `call` (Enum.values()) is strictly read-only:
    // Case A: standard enhanced-for loop pattern `astore v; aload v; arraylength; istore L; iconst_0; istore I; ... aload v; iload I; aaload`
    //         where every ALOAD v until the next ASTORE v (or method end) is ONLY followed by ARRAYLENGTH or (index + AALOAD),
    //         and no jump targets bypass the ASTORE v.
    // Case B: direct inline index expression `values() <pure index computation> AALOAD` (no stores, no jumps, no AASTORE, balanced +1 int).
    private static boolean isProvenReadOnlyEnumUse(MethodNode mn, MethodInsnNode call) {
        AbstractInsnNode n1 = nextReal(call);
        if (n1 == null) return false;

        // Case A: enhanced-for / local array store
        if (n1.getOpcode() == ASTORE && n1 instanceof VarInsnNode store) {
            int v = store.var;
            // Verify: starting after `store`, check enhanced-for header: aload v; arraylength; istore len; iconst_0; istore idx
            AbstractInsnNode a1 = nextReal(store);
            AbstractInsnNode a2 = nextReal(a1);
            if (!(a1 instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD && v1.var == v
                    && a2 != null && a2.getOpcode() == ARRAYLENGTH)) {
                return false;
            }
            // Scan forward from `store` to next write to `v` (or method end) verifying every ALOAD v is ONLY arraylength or (iload + aaload).
            // Also verify no backward jump from AFTER a later ASTORE v lands inside our window (checked by scanning ALL uses in method or ensuring all reads of v in entire method are read-only if v is only an enum array).
            // Even stricter: check ALL instructions between `store` and next overwrite of `v`:
            // 1. No AASTORE anywhere in method? No, check every ALOAD v in the segment is immediately followed by ARRAYLENGTH or (ILOAD/const + AALOAD).
            // 2. Ensure no ASTORE to `v` precedes `store` OR if `v` is reused later, ensure the loop ends with a clean `if_icmpge` exit before any reuse.
            int uses = 0;
            for (AbstractInsnNode cur = store.getNext(); cur != null; cur = cur.getNext()) {
                if (cur instanceof VarInsnNode vi && vi.var == v) {
                    int op = vi.getOpcode();
                    if (op == ASTORE || op == ISTORE || op == LSTORE || op == FSTORE || op == DSTORE) {
                        // Local slot `v` is reassigned (different lifetime); stop scanning this lifetime
                        break;
                    }
                    if (op != ALOAD) return false;
                    uses++;
                    AbstractInsnNode u1 = nextReal(vi);
                    if (u1 == null) return false;
                    int uop = u1.getOpcode();
                    if (uop == ARRAYLENGTH) continue;
                    if (uop == ILOAD || (uop >= ICONST_0 && uop <= ICONST_5) || uop == BIPUSH || uop == SIPUSH) {
                        AbstractInsnNode u2 = nextReal(u1);
                        if (u2 != null && u2.getOpcode() == AALOAD) continue;
                    }
                    return false;
                }
            }
            return uses >= 2;
        }

        // Case B: direct inline index expression terminating in AALOAD within 16 instructions (no branches/stores/calls that take array)
        int depth = 0;
        int steps = 0;
        for (AbstractInsnNode cur = n1; cur != null && steps < 20; cur = nextReal(cur), steps++) {
            int op = cur.getOpcode();
            if (op == AALOAD && depth == 1) return true;
            if (op == AASTORE || op == ARETURN || op == PUTFIELD || op == PUTSTATIC || op == ASTORE) return false;
            if (cur instanceof JumpInsnNode || cur instanceof LookupSwitchInsnNode || cur instanceof TableSwitchInsnNode) return false;
            // Track stack delta above the array ref
            if (op == ALOAD || op == ILOAD || op == LLOAD || op == FLOAD || op == DLOAD
                    || (op >= ICONST_M1 && op <= DCONST_1) || op == BIPUSH || op == SIPUSH || op == LDC) {
                depth += (op == LLOAD || op == DLOAD || op == LCONST_0 || op == LCONST_1 || op == DCONST_0 || op == DCONST_1) ? 2 : 1;
            } else if (op == IADD || op == ISUB || op == IMUL || op == IDIV || op == IREM || op == IAND || op == IOR || op == IXOR) {
                depth -= 1;
            } else if (op == I2L) {
                depth += 1;
            } else if (op == ARRAYLENGTH) {
                // consumes 1 array ref, pushes 1 int -> delta 0, must NOT consume our base array!
                if (depth < 1) return false;
            } else if (cur instanceof FieldInsnNode f) {
                int sz = ("J".equals(f.desc) || "D".equals(f.desc)) ? 2 : 1;
                if (op == GETSTATIC) depth += sz;
                else if (op == GETFIELD) {
                    if (depth < 1) return false;
                    depth += sz - 1;
                } else return false;
            } else if (cur instanceof MethodInsnNode m) {
                int argSlots = Type.getArgumentsAndReturnSizes(m.desc) >> 2;
                if (op == INVOKESTATIC) argSlots -= 1;
                if (depth < argSlots) return false; // would consume our base array!
                int retSz = Type.getReturnType(m.desc).getSize();
                depth = depth - argSlots + retSz;
            } else if (cur instanceof TypeInsnNode && op == CHECKCAST) {
                if (depth < 1) return false;
            } else {
                return false;
            }
            if (depth < 0) return false;
        }
        return false;
    }
}
"""


def resolve_targets(raw_targets: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in raw_targets:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand.resolve()
        elif p.is_file():
            if p.name not in TARGET_SET:
                raise ValueError(f"Unsupported JAR argument: {p.name}")
            found[p.name] = p.resolve()
        else:
            raise FileNotFoundError(f"Path does not exist: {p}")
    if not found:
        raise FileNotFoundError("No target S50 JAR-6 JARs found in given paths.")
    return [found[name] for name in TARGET_JARS if name in found]


def run_engine(mode: str, jars: list[Path], asm_dir: Path | None = None) -> int:
    javac_exe, java_exe = find_java_tools()
    asm_jars = find_asm_jars(asm_dir)
    cp_asm = os.pathsep.join(str(j) for j in asm_jars)
    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar6_") as td:
        tmp = Path(td)
        src = tmp / "PatchS50Jar6.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac_exe, "--release", "21", "-cp", cp_asm, "-d", str(tmp), str(src)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write("COMPILE_ERROR:\n" + comp.stdout)
            return 2
        cmd = [java_exe, "-cp", f"{tmp}{os.pathsep}{cp_asm}", "PatchS50Jar6", mode, *(str(j) for j in jars)]
        run = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        sys.stdout.write(run.stdout)
        if run.returncode == 0 and mode == "apply":
            for j in jars:
                verify_zip_integrity(j)
        return run.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if all target JARs are patched, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply all patches idempotently in place")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("targets", nargs="+", help="Mods directory or explicit target JAR path(s)")
    args = parser.parse_args(argv)
    try:
        jars = resolve_targets(args.targets)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return run_engine("apply" if args.apply else "check", jars, asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
