#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.11 bugfix & Java 25 optimizer for
OalgoCraft 26.4 Slice 1 (Create, Sable, Logistics & Storage suites — 11 JARs).

Fixes & optimizations by JAR (zero <clinit> side effects, COMPUTE_MAXS only,
explicit StackMapTable frames on new methods/rewrites, CheckClassAdapter +
BasicVerifier verified, ZIP_STORED preserved for META-INF/jarjar/*.jar):

1. `Create-Suite-26.4.jar`:
   - Data fix (live server WARN x5): adds missing
     `data/create_easy_structures/worldgen/template_pool/undergroundtrain_station.json`
     pointing to `create_easy_structures:station_underground` (referenced by
     `structure/gross_tkreuzung.nbt`).
   - Nested transaction fix: converts production NeoForge
     `Transaction.openRoot()` call sites (63 calls across Create, Create
     Addition, Create Atomic, Creating Space, Fluidic Tanks, More Propulsion,
     ElectroEnergetics, Create Train Parts, Create New Age Accumulators, etc.)
     to `Transaction.open(Transaction.getCurrentOpenedTransaction())`.
   - Cross-thread safety: wraps unsynchronized static `HashMap`/`WeakHashMap`
     caches (`BeltShapes`, `ChuteShapes`, `StatorBlock.SHAPES`,
     `TorquePropagator.networks`, `ChunkLoadManager.{savedForcedChunks,allLoaders}`,
     `ShieldRegistry.*`, `WireSync.loadedChunks`, `WireGraph.GRAPHS`) with
     `Collections.synchronizedMap(...)`.
   - Zero-alloc `ChunkPos.unpack(long)` -> `ChunkPos.getX(long)`/`getZ(long)`
     in `rbasamoyai/ritchiesprojectilelib/chunkloading/ChunkManager.tick`.
   - Kinetic Z-fighting fix (#6293): restores `hasBackFaceCulling = true` on
     all Create moving-block renders by switching
     `RenderTypes.entityCutout(Identifier)` -> `entityCutoutCull(Identifier)`
     and `entityTranslucent(Identifier)` -> `entityTranslucentCull(Identifier)`
     in `CreateSubmitNodeBufferSource.oalgo$resolveRenderType`,
     `SchematicRenderer.oalgo$resolveRenderType`, and
     `RenderHelper.convertLayerToType`. Eliminates Z-fighting on the 123
     zero-thickness opposing-face block models (incl. `mechanical_saw` blades
     and `mechanical_mixer` whisk). Ponder Y-flip (`det < 0`) remains protected
     by `ShadeSeparatingSuperByteBuffer.oalgo$prepareWinding`; Iris maps both
     `CUTOUT_CULL` and `TRANSLUCENT_CULL` in main & shadow passes.
   - Note: `j25_opt_core` already 0 pending on this JAR.

2. `sable-neoforge-26.4-2.0.7.jar`:
   - Based on canonical `kay` build (preserves Veil `NativeRenderTypeDraws`
     fastpath in `META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar`).
   - Cross-thread safety: wraps `SubLevelLoadingTicketType.REGISTRY` with
     `Collections.synchronizedMap`. (`FloatingBlockMaterialDataHandler.allMaterials`
     is typed `HashMap`, left untouched to preserve descriptor ABI.)
   - Note: `patch_srvhh_03_create_sable_26_4.py` & `j25_opt_core` already applied.

3. `AE2-Suite-26.4.jar`:
   - Nested transaction fix: converts `Transaction.openRoot()` ->
     `Transaction.open(Transaction.getCurrentOpenedTransaction())` in
     `IUpgradeableItem.consumeEnergy`, `CExperienceButtonClickedPacket.handle`,
     and nested JiJ `ae2addonlib-26.4.0.jar!IFluidTankHandler.onItemUse` (2 calls).
   - Cross-thread safety: wraps 9 shared static `Map` caches
     (`SuperCircuitCutterRecipeManager.CACHE`, `SuperCrystalAssemblerRecipeManager.CACHE`,
     `LargeFactoryRecipes.CACHE`, `OverloadProcessingRecipeCatalog.CACHE`,
     `JeiSyncManager.PLAYER_STATES`, `WirelessMasterRegistry.MASTERS`,
     `WcwtRemoteMenuAccess.SESSIONS`, `WcwtPacketThrottle.BUDGETS`,
     `EnderEmitterBlockEntity.EMITTER_CHUNK_POSITIONS`).
     (`OalgoJeiSyncOpt.STATES`, `WcwtWirelessFeatures.{FILTER_CACHE,OALGO_EMPTY_RESTOCK}`
     are typed `HashMap`/`WeakHashMap`, left untouched for descriptor safety.)
   - Regex hoisting: hoists all 5 `String.replaceAll(...)` patterns in
     `ExtendedAEPatternUploadUtil.toSearchToken(String)` into lazy `Pattern`
     helpers (`$j25$pat$*` / `$j25$laz$pat$*`, matching `j25_opt_core`).
   - Boxing removal: switches `LongSet.iterator()` iteration in
     `ChunkLoadingService.lambda$validateTickets$0` from boxed `Iterator.next()`
     to primitive `LongIterator.nextLong()`.

4. `RefinedStorage-Suite-26.4.jar`:
   - Runs `j25_opt_core` (12 classes: 16 Enum.values(), 1 StringBuffer->StringBuilder).
   - Cross-thread safety: wraps `PatternItem.*_PATTERN_CACHE` (4 maps) and
     `PatternTooltipCache.CACHE` with `Collections.synchronizedMap`.
   - Stream elimination: rewrites `RelayOutputStorage.getAll()` and
     `StorageTransferNetworkNode.hasNoExtractableResources(Storage)` to direct
     zero-stream loops.

5. `Storage-Addons-Suite-26.4.jar`:
   - Runs `j25_opt_core` (15 classes: 24 Enum.values(), 3 Math.random()).
   - Cross-thread safety: wraps `ItemPriorityKey.priorityLookup`,
     `DrawerModelStore.{modelStore,replacementStore,locationStore}`,
     `ItemModelStore.models`, `MaterialModelDecorator.replacementCache`, and
     `OBJLoader.modelCache`.
   - Stream elimination: rewrites Pipez `ItemPipeType.canInsert`,
     `FluidPipeType.canInsert`, and `GasPipeType.canInsert` from double-stream
     identity-map pipelines to single-pass zero-alloc indexed `for` loops.
   - Render `String.format` elimination: replaces 4x `String.format` calls in
     Storage Drawers `DrawerScreen.renderDrawerCount` with pure integer
     `oalgo$formatCount(int)`.

6. `StorageNetwork-Suite-26.4.jar`:
   - Runs `j25_opt_core` (7 classes: 7 Enum.values()).
   - Cross-thread safety: wraps `CacheModName.ITEM_TO_MOD_NAME` and
     `RecipeCompostFactory.CUSTOM_COMPOSTABLES`.
   - Stream elimination: replaces stream/ArrayList/Joiner allocations in
     `DefaultNetworkWidget.doesStackMatchSearch(ItemStack)` with zero-stream
     loops (fast-pathing single-token tooltip/tag queries, fallback join only
     when query contains spaces).

7. `Sophisticated-Suite-26.4.jar`:
   - Runs `j25_opt_core` (22 classes: 23 Enum.values(), 3 Pattern, 1 Math.random()).
   - Cross-thread safety: wraps `ServerStorageSoundHandler.{lastWorldCheck,
     worldStorageSoundInfos}`, `EnderLinkerEndpointRecipe.{IN_FLIGHT_CLAIMS,
     LATEST_IN_FLIGHT_CLAIMS}`, `CoreFakePlayer.fakePlayers`,
     `BackpackAccessLogger.playerLogCache`, and
     `BlockHighlightRenderer.{highlightedPositions,cachedHighlightedBlocks}`.

8. `Super Factory Manager (SFM)-MC26.4-4.34.0.jar`:
   - Runs `j25_opt_core` (3 classes: 3 Enum.values(), 1 Pattern).
   - Nested transaction fix: converts all 11 `Transaction.openRoot()` calls
     (`Item/Fluid/ForgeEnergy/ChemicalResourceType.{insert,extract}`,
     `PrintingPressBlockEntity` x3) to
     `Transaction.open(Transaction.getCurrentOpenedTransaction())`.
   - Cross-thread safety: wraps `OpenContainerTracker.OPEN_CONTAINERS` and
     `CodeCompletionCore.followSetsByATN`. (`ProgramBuilder.cache` is typed
     `WeakHashMap`, left untouched for descriptor safety.)

9. `compactmachines-neoforge-7.0.89.jar`:
   - Runs `j25_opt_core` (1 class: 1 Enum.values()).
   - Nested transaction fix: converts all 4 `Transaction.openRoot()` calls
     (`RoomUpgradeMenu.quickMoveStack`, `TreeCutterUpgradeComponent.onTick`,
     `ItemHandlerScan.scanInventory`, `ItemHandlerUtil.insertMultipleStacks`).

10. `JustHammers-Suite-26.4.jar`:
    - Stream elimination + loop hoisting in
      `pro/mikey/justhammers/HammerItem.findAndBreakNearBlocks`: switches
      `BlockPos.betweenClosedStream(BoundingBox)` to
      `BlockPos.betweenClosed(minX, minY, minZ, maxX, maxY, maxZ)` (zero Stream)
      and hoists `ALLOW_HAMMER_BREAKING.get()` + `getMaxDamage()`.

11. `lootr-neoforge-26.4-1.26.43.126.jar` (#1 live Spark hotspot: 664ms / 7.16% tick!):
    - Runs `j25_opt_core` (2 classes: 3 Enum.values()).
    - Cross-thread safety: wraps `DataStorage.SECTION_SAVED_DATA` with
      `Collections.synchronizedMap`.
    - `LootrInventoryStore.update(ILootrData)`: short-circuits with zero-alloc
      10-field comparison against `BaseLootrData` before calling
      `BaseLootrData.copy(data)`, and stores the canonical `BaseLootrData`
      snapshot on change (fixes the record-vs-wrapper `equals()` bug that kept
      calling `markInstanceChanged()` -> disk saves every tick, causing D11).
    - `ILootrAPI.handleInstanceTick(ILootrContainerInstance)`: short-circuits
      before `LootrAPI.getData(instance)` (`SavedDataStorage.computeIfAbsent` +
      `Section.getStore`) when `!isAnythingDecaying() && !isAnythingRefreshing()`,
      `!hasBeenOpened()`, or `currentTicks % (tickDelay + randomOffset) != 0`.

Usage:
  py -B port/tools/patch_mega_create_26_4.py --check <jar_or_mods_dir>... [--asm-dir <path>]
  py -B port/tools/patch_mega_create_26_4.py --apply <jar_or_mods_dir>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import j25_opt_core
from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    verify_zip_integrity,
)

SLICE1_JARS = (
    "Create-Suite-26.4.jar",
    "sable-neoforge-26.4-2.0.7.jar",
    "AE2-Suite-26.4.jar",
    "RefinedStorage-Suite-26.4.jar",
    "Storage-Addons-Suite-26.4.jar",
    "StorageNetwork-Suite-26.4.jar",
    "Sophisticated-Suite-26.4.jar",
    "Super Factory Manager (SFM)-MC26.4-4.34.0.jar",
    "compactmachines-neoforge-7.0.89.jar",
    "JustHammers-Suite-26.4.jar",
    "lootr-neoforge-26.4-1.26.43.126.jar",
)

UNDERGROUND_STATION_POOL_PATH = (
    "data/create_easy_structures/worldgen/template_pool/undergroundtrain_station.json"
)
UNDERGROUND_STATION_POOL_JSON = """{
  "name": "create_easy_structures:undergroundtrain_station",
  "fallback": "minecraft:empty",
  "elements": [
    {
      "weight": 1,
      "element": {
        "element_type": "minecraft:single_pool_element",
        "location": "create_easy_structures:station_underground",
        "projection": "rigid",
        "processors": {
          "processors": [
            {
              "processor_type": "minecraft:block_ignore",
              "blocks": [
                "minecraft:structure_block",
                "minecraft:jigsaw"
              ]
            }
          ]
        }
      }
    }
  ]
}
"""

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

public final class MegaCreatePatcher {
    private static final String TX_OWNER = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX = "Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;";
    private static final String TX_DESC = "Lnet/neoforged/neoforge/transfer/transaction/Transaction;";
    private static final String OPEN_ROOT_DESC = "()" + TX_DESC;
    private static final String OPEN_DESC = "(" + TX_CTX + ")" + TX_DESC;
    private static final String CURRENT_TX_DESC = "()" + TX_CTX;
    private static final Set<String> CLOSE_HOOKS = Set.of(
        "onClose", "releaseSnapshot", "revertToSnapshot", "onRootCommit"
    );

    private static final String POOL_PATH =
        "data/create_easy_structures/worldgen/template_pool/undergroundtrain_station.json";
    private static final String POOL_JSON =
        "{\n"
        + "  \"name\": \"create_easy_structures:undergroundtrain_station\",\n"
        + "  \"fallback\": \"minecraft:empty\",\n"
        + "  \"elements\": [\n"
        + "    {\n"
        + "      \"weight\": 1,\n"
        + "      \"element\": {\n"
        + "        \"element_type\": \"minecraft:single_pool_element\",\n"
        + "        \"location\": \"create_easy_structures:station_underground\",\n"
        + "        \"projection\": \"rigid\",\n"
        + "        \"processors\": {\n"
        + "          \"processors\": [\n"
        + "            {\n"
        + "              \"processor_type\": \"minecraft:block_ignore\",\n"
        + "              \"blocks\": [\n"
        + "                \"minecraft:structure_block\",\n"
        + "                \"minecraft:jigsaw\"\n"
        + "              ]\n"
        + "            }\n"
        + "          ]\n"
        + "        }\n"
        + "      }\n"
        + "    }\n"
        + "  ]\n"
        + "}\n";

    static final Set<String> TX_JARS = Set.of(
        "Create-Suite-26.4.jar",
        "AE2-Suite-26.4.jar",
        "Super Factory Manager (SFM)-MC26.4-4.34.0.jar",
        "compactmachines-neoforge-7.0.89.jar"
    );

    // classInternalName -> fieldName -> "map" or "set"
    static final Map<String, Map<String, String>> SYNC_FIELDS = new HashMap<>();
    static {
        // Create-Suite-26.4.jar
        sync("com/simibubi/create/content/kinetics/belt/BeltShapes", "cache", "map");
        sync("com/simibubi/create/content/kinetics/belt/BeltShapes", "collisionCache", "map");
        sync("com/simibubi/create/content/logistics/chute/ChuteShapes", "cache", "map");
        sync("com/simibubi/create/content/logistics/chute/ChuteShapes", "collisionCache", "map");
        sync("com/mrh0/createaddition/blocks/stator/StatorBlock", "SHAPES", "map");
        sync("com/simibubi/create/content/kinetics/TorquePropagator", "networks", "map");
        sync("com/hlysine/create_power_loader/content/ChunkLoadManager", "savedForcedChunks", "map");
        sync("com/hlysine/create_power_loader/content/ChunkLoadManager", "allLoaders", "map");
        sync("com/anton/shieldgenerators/ShieldRegistry", "SHIELDS", "map");
        sync("com/anton/shieldgenerators/ShieldRegistry", "QUEUED_IMPACT_SOUNDS", "map");
        sync("com/anton/shieldgenerators/ShieldRegistry", "RECENT_IMPACT_SOUND_TICKS", "map");
        sync("com/george_vi/electroenergetics/content/wire/WireSync", "loadedChunks", "map");
        sync("com/mrh0/createaddition/energy/network/WireGraph", "GRAPHS", "map");

        // sable-neoforge-26.4-2.0.7.jar (only Map-typed fields; HashMap fields skipped for JVM verifier safety)
        sync("dev/ryanhcode/sable/api/sublevel/ticket/SubLevelLoadingTicketType", "REGISTRY", "map");

        // AE2-Suite-26.4.jar (only Map-typed fields; HashMap/WeakHashMap fields skipped for JVM verifier safety)
        sync("com/extendedae_plus/recipe/SuperCircuitCutterRecipeManager", "CACHE", "map");
        sync("com/extendedae_plus/recipe/SuperCrystalAssemblerRecipeManager", "CACHE", "map");
        sync("com/moakiee/ae2lt/machine/largeoverload/LargeFactoryRecipes", "CACHE", "map");
        sync("com/moakiee/ae2lt/machine/overloadfactory/recipe/OverloadProcessingRecipeCatalog", "CACHE", "map");
        sync("com/extendedae_plus/server/JeiSyncManager", "PLAYER_STATES", "map");
        sync("com/extendedae_plus/ae/wireless/WirelessMasterRegistry", "MASTERS", "map");
        sync("com/lhy/wcwt/helpers/WcwtRemoteMenuAccess", "SESSIONS", "map");
        sync("com/lhy/wcwt/network/WcwtPacketThrottle", "BUDGETS", "map");
        sync("io/github/lounode/ae2cs/common/block/entity/EnderEmitterBlockEntity", "EMITTER_CHUNK_POSITIONS", "map");

        // RefinedStorage-Suite-26.4.jar
        sync("com/refinedmods/refinedstorage/common/autocrafting/PatternItem", "CRAFTING_PATTERN_CACHE", "map");
        sync("com/refinedmods/refinedstorage/common/autocrafting/PatternItem", "PROCESSING_PATTERN_CACHE", "map");
        sync("com/refinedmods/refinedstorage/common/autocrafting/PatternItem", "SMITHING_TABLE_PATTERN_CACHE", "map");
        sync("com/refinedmods/refinedstorage/common/autocrafting/PatternItem", "STONE_CUTTER_PATTERN_CACHE", "map");
        sync("com/refinedmods/refinedstorage/common/autocrafting/PatternTooltipCache", "CACHE", "map");

        // Storage-Addons-Suite-26.4.jar
        sync("com/jaquadro/minecraft/storagedrawers/item/ItemPriorityKey", "priorityLookup", "map");
        sync("com/jaquadro/minecraft/storagedrawers/client/model/DrawerModelStore", "modelStore", "map");
        sync("com/jaquadro/minecraft/storagedrawers/client/model/DrawerModelStore", "replacementStore", "map");
        sync("com/jaquadro/minecraft/storagedrawers/client/model/DrawerModelStore", "locationStore", "set");
        sync("com/jaquadro/minecraft/storagedrawers/client/model/ItemModelStore", "models", "map");
        sync("com/jaquadro/minecraft/storagedrawers/client/model/decorator/MaterialModelDecorator", "replacementCache", "map");
        sync("de/maxhenkel/pipez/corelib/client/obj/OBJLoader", "modelCache", "map");

        // StorageNetwork-Suite-26.4.jar
        sync("com/lothrazar/storagenetwork/api/util/CacheModName", "ITEM_TO_MOD_NAME", "map");
        sync("com/lothrazar/library/registry/RecipeCompostFactory", "CUSTOM_COMPOSTABLES", "map");

        // Sophisticated-Suite-26.4.jar
        sync("net/p3pp3rf1y/sophisticatedcore/upgrades/jukebox/ServerStorageSoundHandler", "lastWorldCheck", "map");
        sync("net/p3pp3rf1y/sophisticatedcore/upgrades/jukebox/ServerStorageSoundHandler", "worldStorageSoundInfos", "map");
        sync("net/p3pp3rf1y/sophisticatedcore/crafting/EnderLinkerEndpointRecipe", "IN_FLIGHT_CLAIMS", "map");
        sync("net/p3pp3rf1y/sophisticatedcore/crafting/EnderLinkerEndpointRecipe", "LATEST_IN_FLIGHT_CLAIMS", "map");
        sync("net/p3pp3rf1y/sophisticatedcore/util/CoreFakePlayer", "fakePlayers", "map");
        sync("net/p3pp3rf1y/sophisticatedbackpacks/backpack/BackpackAccessLogger", "playerLogCache", "map");
        sync("net/p3pp3rf1y/sophisticatedcore/client/render/BlockHighlightRenderer", "highlightedPositions", "map");
        sync("net/p3pp3rf1y/sophisticatedcore/client/render/BlockHighlightRenderer", "cachedHighlightedBlocks", "map");

        // Super Factory Manager (SFM)-MC26.4-4.34.0.jar (only Map-typed fields)
        sync("ca/teamdman/sfm/common/handler/OpenContainerTracker", "OPEN_CONTAINERS", "map");
        sync("ca/teamdman/sfml/ext_antlr4c3/CodeCompletionCore", "followSetsByATN", "map");

        // lootr-neoforge-26.4-1.26.43.126.jar
        sync("noobanidus/mods/lootr/common/data/DataStorage", "SECTION_SAVED_DATA", "map");
    }

    static void sync(String cls, String field, String kind) {
        SYNC_FIELDS.computeIfAbsent(cls, k -> new HashMap<>()).put(field, kind);
    }

    static final class Stats {
        int txFixed;
        int syncWrapped;
        int dataAdded;
        int customOpt;
        int classesPatched;
        int rejected;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: MegaCreatePatcher <check|apply> <jar1> [jar2 ...]");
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
            String jarName = jarPath.getFileName().toString();
            Stats st = new Stats();
            byte[] orig = Files.readAllBytes(jarPath);
            byte[] out = processJar(jarName, orig, apply, st, true);
            boolean changed = out != null;
            if (changed) anyPending = true;
            System.out.printf(
                "MEGA_CREATE jar=%s mode=%s changed=%s classes=%d tx=%d sync=%d data=%d opt=%d rejected=%d%n",
                jarName, mode, changed, st.classesPatched, st.txFixed, st.syncWrapped,
                st.dataAdded, st.customOpt, st.rejected
            );
            if (changed && apply) {
                Path tmp = jarPath.resolveSibling(jarName + ".megatmp");
                Files.write(tmp, out);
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
                for (int a = 0; a < 8; a++) {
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
            if (st.rejected > 0) {
                System.err.println("VERIFIER_REJECTED=" + st.rejected + " in " + jarName);
                System.exit(2);
            }
        }
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    static byte[] processJar(String jarName, byte[] jarBytes, boolean apply, Stats st, boolean isTop) throws Exception {
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(jarBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                if (entryData.containsKey(name)) continue;
                entries.add(ze);
                entryData.put(name, zis.readAllBytes());
            }
        }

        boolean doTx = TX_JARS.contains(jarName);
        boolean anyChanged = false;
        Map<String, byte[]> replacements = new HashMap<>();
        Map<String, byte[]> additions = new LinkedHashMap<>();

        if (isTop && "Create-Suite-26.4.jar".equals(jarName) && !entryData.containsKey(POOL_PATH)) {
            anyChanged = true;
            st.dataAdded++;
            if (apply) {
                additions.put(POOL_PATH, POOL_JSON.getBytes(StandardCharsets.UTF_8));
            }
        }

        for (ZipEntry ze : entries) {
            String name = ze.getName();
            byte[] data = entryData.get(name);
            if (name.endsWith(".class") && !name.equals("module-info.class") && !name.startsWith("META-INF/versions/")) {
                String clsName = name.substring(0, name.length() - 6);
                boolean mayHaveSync = SYNC_FIELDS.containsKey(clsName);
                boolean mayHaveTx = doTx && containsAscii(data, "openRoot");
                boolean mayHaveCustom = isCustomTarget(clsName);
                if (!mayHaveSync && !mayHaveTx && !mayHaveCustom) continue;
                byte[] patched = transformClass(jarName, clsName, data, doTx, st);
                if (patched != null) {
                    anyChanged = true;
                    st.classesPatched++;
                    if (apply) replacements.put(name, patched);
                }
            } else if (isTop && name.startsWith("META-INF/jarjar/") && name.endsWith(".jar")) {
                // Recurse into ae2addonlib only for AE2-Suite (skip esl-neoforge's own Transaction type)
                if ("AE2-Suite-26.4.jar".equals(jarName) && name.contains("ae2addonlib")) {
                    byte[] nested = processJar(jarName, data, apply, st, false);
                    if (nested != null) {
                        anyChanged = true;
                        if (apply) replacements.put(name, nested);
                    }
                }
            }
        }

        if (!anyChanged) return null;
        if (!apply) return new byte[0];

        ByteArrayOutputStream baos = new ByteArrayOutputStream(jarBytes.length + 65536);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry orig : entries) {
                String name = orig.getName();
                if (isSig(name)) continue;
                byte[] data = replacements.getOrDefault(name, entryData.get(name));
                ZipEntry out = new ZipEntry(name);
                if (orig.getLastModifiedTime() != null) out.setLastModifiedTime(orig.getLastModifiedTime());
                int method = (orig.isDirectory() || orig.getMethod() == ZipEntry.STORED || name.startsWith("META-INF/jarjar/"))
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
            for (Map.Entry<String, byte[]> add : additions.entrySet()) {
                ZipEntry out = new ZipEntry(add.getKey());
                out.setMethod(ZipEntry.DEFLATED);
                out.setTime(1767225600000L); // fixed deterministic timestamp
                zos.putNextEntry(out);
                zos.write(add.getValue());
                zos.closeEntry();
            }
        }
        return baos.toByteArray();
    }

    static boolean isSig(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    static boolean containsAscii(byte[] haystack, String needle) {
        byte[] nb = needle.getBytes(StandardCharsets.ISO_8859_1);
        outer:
        for (int i = 0, lim = haystack.length - nb.length; i <= lim; i++) {
            for (int j = 0; j < nb.length; j++) {
                if (haystack[i + j] != nb[j]) continue outer;
            }
            return true;
        }
        return false;
    }

    static boolean isCustomTarget(String clsName) {
        return switch (clsName) {
            case "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource",
                 "com/simibubi/create/content/schematics/client/SchematicRenderer",
                 "net/createmod/catnip/api/client/render/RenderHelper",
                 "rbasamoyai/ritchiesprojectilelib/chunkloading/ChunkManager",
                 "com/extendedae_plus/util/uploadPattern/ExtendedAEPatternUploadUtil",
                 "appeng/server/services/ChunkLoadingService",
                 "com/refinedmods/refinedstorage/api/network/impl/node/relay/RelayOutputStorage",
                 "com/refinedmods/refinedstorage/api/network/impl/node/storagetransfer/StorageTransferNetworkNode",
                 "de/maxhenkel/pipez/blocks/tileentity/types/ItemPipeType",
                 "de/maxhenkel/pipez/blocks/tileentity/types/FluidPipeType",
                 "de/maxhenkel/pipez/blocks/tileentity/types/GasPipeType",
                 "com/jaquadro/minecraft/storagedrawers/inventory/DrawerScreen",
                 "com/lothrazar/storagenetwork/gui/DefaultNetworkWidget",
                 "pro/mikey/justhammers/HammerItem",
                 "noobanidus/mods/lootr/common/data/LootrInventoryStore",
                 "noobanidus/mods/lootr/common/api/interfaces/lootr/ILootrAPI" -> true;
            default -> false;
        };
    }

    static byte[] transformClass(String jarName, String clsName, byte[] classBytes, boolean doTx, Stats st) {
        ClassReader cr = new ClassReader(classBytes);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        if ((cn.version & 0xFFFF) > 69) return null;

        boolean modified = false;
        boolean emitFrames = (cn.version & 0xFFFF) >= Opcodes.V1_6;

        // 1. Nested Transaction.openRoot() -> Transaction.open(Transaction.getCurrentOpenedTransaction())
        if (doTx) {
            for (MethodNode mn : cn.methods) {
                if (CLOSE_HOOKS.contains(mn.name) || mn.instructions == null) continue;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode next = n.getNext();
                    if (n.getOpcode() == Opcodes.INVOKESTATIC && n instanceof MethodInsnNode mi
                        && TX_OWNER.equals(mi.owner)
                        && "openRoot".equals(mi.name)
                        && OPEN_ROOT_DESC.equals(mi.desc)) {
                        mn.instructions.insertBefore(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, TX_OWNER, "getCurrentOpenedTransaction", CURRENT_TX_DESC, false));
                        mn.instructions.set(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, TX_OWNER, "open", OPEN_DESC, false));
                        modified = true;
                        st.txFixed++;
                    }
                    n = next;
                }
            }
        }

        // 2. Wrap unsynchronized static HashMap / WeakHashMap / HashSet fields in <clinit>
        Map<String, String> syncFields = SYNC_FIELDS.get(clsName);
        if (syncFields != null) {
            for (MethodNode mn : cn.methods) {
                if (!"<clinit>".equals(mn.name)) continue;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.PUTSTATIC && n instanceof FieldInsnNode fi
                        && fi.owner.equals(clsName) && syncFields.containsKey(fi.name)) {
                        AbstractInsnNode prev = prevReal(fi);
                        String kind = syncFields.get(fi.name);
                        String expectedDesc = "set".equals(kind) ? "Ljava/util/Set;" : "Ljava/util/Map;";
                        if (!expectedDesc.equals(fi.desc)) continue;
                        if (prev instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESPECIAL
                            && "<init>".equals(mi.name)
                            && "()V".equals(mi.desc)
                            && ("java/util/HashMap".equals(mi.owner)
                                || "java/util/WeakHashMap".equals(mi.owner)
                                || "java/util/HashSet".equals(mi.owner))) {
                            if ("set".equals(kind)) {
                                mn.instructions.insertBefore(fi, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, "java/util/Collections",
                                    "synchronizedSet", "(Ljava/util/Set;)Ljava/util/Set;", false));
                            } else {
                                mn.instructions.insertBefore(fi, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, "java/util/Collections",
                                    "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                            }
                            modified = true;
                            st.syncWrapped++;
                        }
                    }
                }
            }
        }

        // 3. Targeted per-class optimizations
        switch (clsName) {
            case "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource",
                 "com/simibubi/create/content/schematics/client/SchematicRenderer" -> {
                if (optCreateRestoreBackfaceCull(cn, "oalgo$resolveRenderType")) { modified = true; st.customOpt++; }
            }
            case "net/createmod/catnip/api/client/render/RenderHelper" -> {
                if (optCreateRestoreBackfaceCull(cn, "convertLayerToType")) { modified = true; st.customOpt++; }
            }
            case "rbasamoyai/ritchiesprojectilelib/chunkloading/ChunkManager" -> {
                if (optRplChunkManager(cn)) { modified = true; st.customOpt++; }
            }
            case "com/extendedae_plus/util/uploadPattern/ExtendedAEPatternUploadUtil" -> {
                if (optEaepToSearchToken(cn, emitFrames)) { modified = true; st.customOpt++; }
            }
            case "appeng/server/services/ChunkLoadingService" -> {
                if (optAe2ChunkLoadingLongIter(cn)) { modified = true; st.customOpt++; }
            }
            case "com/refinedmods/refinedstorage/api/network/impl/node/relay/RelayOutputStorage" -> {
                if (optRsRelayGetAll(cn, emitFrames)) { modified = true; st.customOpt++; }
            }
            case "com/refinedmods/refinedstorage/api/network/impl/node/storagetransfer/StorageTransferNetworkNode" -> {
                if (optRsStorageTransferNoneMatch(cn, emitFrames)) { modified = true; st.customOpt++; }
            }
            case "de/maxhenkel/pipez/blocks/tileentity/types/ItemPipeType",
                 "de/maxhenkel/pipez/blocks/tileentity/types/FluidPipeType",
                 "de/maxhenkel/pipez/blocks/tileentity/types/GasPipeType" -> {
                if (optPipezCanInsert(cn, emitFrames)) { modified = true; st.customOpt++; }
            }
            case "com/jaquadro/minecraft/storagedrawers/inventory/DrawerScreen" -> {
                if (optDrawerFormatCount(cn, emitFrames)) { modified = true; st.customOpt++; }
            }
            case "com/lothrazar/storagenetwork/gui/DefaultNetworkWidget" -> {
                if (optSsnSearch(cn, emitFrames)) { modified = true; st.customOpt++; }
            }
            case "pro/mikey/justhammers/HammerItem" -> {
                if (optJustHammersLoop(cn)) { modified = true; st.customOpt++; }
            }
            case "noobanidus/mods/lootr/common/data/LootrInventoryStore" -> {
                if (optLootrInventoryUpdate(cn, emitFrames)) { modified = true; st.customOpt++; }
            }
            case "noobanidus/mods/lootr/common/api/interfaces/lootr/ILootrAPI" -> {
                if (optLootrHandleInstanceTick(cn, emitFrames)) { modified = true; st.customOpt++; }
            }
            default -> {}
        }

        if (!modified) return null;

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();

        try {
            ClassNode chk = new ClassNode(Opcodes.ASM9);
            new ClassReader(outBytes).accept(new CheckClassAdapter(chk, false), 0);
            Set<String> seenFields = new HashSet<>();
            for (FieldNode fn : chk.fields) {
                if (!seenFields.add(fn.name + ":" + fn.desc)) {
                    throw new IllegalStateException("Duplicate field " + fn.name + ":" + fn.desc);
                }
            }
            Set<String> seenMethods = new HashSet<>();
            for (MethodNode mn : chk.methods) {
                if (!seenMethods.add(mn.name + ":" + mn.desc)) {
                    throw new IllegalStateException("Duplicate method " + mn.name + ":" + mn.desc);
                }
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            for (MethodNode mn : chk.methods) {
                if (mn.instructions != null && mn.instructions.size() > 0) {
                    analyzer.analyze(chk.name, mn);
                }
            }
        } catch (Throwable t) {
            st.rejected++;
            System.err.println("REJECTED " + jarName + "!" + clsName + ": " + t);
            t.printStackTrace(System.err);
            return null;
        }
        return outBytes;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode p = insn.getPrevious();
        while (p != null && (p instanceof LineNumberNode || p instanceof LabelNode || p instanceof FrameNode)) {
            p = p.getPrevious();
        }
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode n = insn.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    // Create (#6293): restore backface culling on moving-block RenderTypes (entityCutout -> entityCutoutCull, entityTranslucent -> entityTranslucentCull)
    static boolean optCreateRestoreBackfaceCull(ClassNode cn, String methodName) {
        MethodNode mn = findMethod(cn, methodName, null);
        if (mn == null || mn.instructions == null) return false;
        boolean changed = false;
        String rts = "net/minecraft/client/renderer/rendertype/RenderTypes";
        String desc = "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/client/renderer/rendertype/RenderType;";
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INVOKESTATIC && n instanceof MethodInsnNode mi
                && rts.equals(mi.owner) && desc.equals(mi.desc)) {
                if ("entityCutout".equals(mi.name)) {
                    mi.name = "entityCutoutCull";
                    changed = true;
                } else if ("entityTranslucent".equals(mi.name)) {
                    mi.name = "entityTranslucentCull";
                    changed = true;
                }
            }
        }
        return changed;
    }

    // Create: RPL ChunkManager.tick — replace ChunkPos.unpack(long) + cp.x()/cp.z() with ChunkPos.getX(long)/getZ(long)
    static boolean optRplChunkManager(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "(Lnet/minecraft/server/level/ServerLevel;)V");
        if (mn == null) return false;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n.getOpcode() == Opcodes.INVOKESTATIC && n instanceof MethodInsnNode mi
                && "net/minecraft/world/level/ChunkPos".equals(mi.owner)
                && "unpack".equals(mi.name) && "(J)Lnet/minecraft/world/level/ChunkPos;".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                AbstractInsnNode astore = nextReal(mi);
                AbstractInsnNode newBp = astore != null ? nextReal(astore) : null;
                AbstractInsnNode dup = newBp != null ? nextReal(newBp) : null;
                AbstractInsnNode aloadX = dup != null ? nextReal(dup) : null;
                AbstractInsnNode getX = aloadX != null ? nextReal(aloadX) : null;
                AbstractInsnNode secX = getX != null ? nextReal(getX) : null;
                AbstractInsnNode iconst0 = secX != null ? nextReal(secX) : null;
                AbstractInsnNode aloadZ = iconst0 != null ? nextReal(iconst0) : null;
                AbstractInsnNode getZ = aloadZ != null ? nextReal(aloadZ) : null;
                if (prev instanceof VarInsnNode lload && lload.getOpcode() == Opcodes.LLOAD
                    && astore instanceof VarInsnNode stVar && stVar.getOpcode() == Opcodes.ASTORE
                    && aloadX instanceof VarInsnNode lx && lx.getOpcode() == Opcodes.ALOAD && lx.var == stVar.var
                    && getX instanceof MethodInsnNode mx && "net/minecraft/world/level/ChunkPos".equals(mx.owner) && "x".equals(mx.name)
                    && aloadZ instanceof VarInsnNode lz && lz.getOpcode() == Opcodes.ALOAD && lz.var == stVar.var
                    && getZ instanceof MethodInsnNode mz && "net/minecraft/world/level/ChunkPos".equals(mz.owner) && "z".equals(mz.name)) {
                    int longVar = lload.var;
                    mn.instructions.remove(prev);
                    mn.instructions.remove(mi);
                    mn.instructions.remove(astore);
                    mn.instructions.set(aloadX, new VarInsnNode(Opcodes.LLOAD, longVar));
                    mn.instructions.set(getX, new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "getX", "(J)I", false));
                    mn.instructions.set(aloadZ, new VarInsnNode(Opcodes.LLOAD, longVar));
                    mn.instructions.set(getZ, new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "getZ", "(J)I", false));
                    changed = true;
                    break;
                }
            }
            n = next;
        }
        return changed;
    }

    // AE2: ExtendedAEPatternUploadUtil.toSearchToken — hoist 5 regex replaceAll() calls into lazy Pattern helpers
    static boolean optEaepToSearchToken(ClassNode cn, boolean emitFrames) {
        MethodNode mn = findMethod(cn, "toSearchToken", "(Ljava/lang/String;)Ljava/lang/String;");
        if (mn == null) return false;
        int replaced = 0;
        Map<String, String> patHelpers = new LinkedHashMap<>();
        int idx = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n.getOpcode() == Opcodes.INVOKEVIRTUAL && n instanceof MethodInsnNode mi
                && "java/lang/String".equals(mi.owner)
                && "replaceAll".equals(mi.name)
                && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                AbstractInsnNode ldcRepl = prevReal(mi);
                AbstractInsnNode ldcPat = ldcRepl != null ? prevReal(ldcRepl) : null;
                if (ldcPat instanceof LdcInsnNode pat && pat.cst instanceof String regex
                    && ldcRepl instanceof LdcInsnNode repl && repl.cst instanceof String replacement) {
                    String helper = patHelpers.get(regex);
                    if (helper == null) {
                        helper = "$j25$pat$" + (idx++);
                        patHelpers.put(regex, helper);
                    }
                    // Stack before: [targetStr, regex, repl]
                    // Remove regex LDC, replace with helper call on targetStr: helper().matcher(targetStr).replaceAll(repl)
                    mn.instructions.remove(ldcPat);
                    mn.instructions.remove(ldcRepl);
                    // Stack: [targetStr]
                    InsnList seq = new InsnList();
                    seq.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, "()Ljava/util/regex/Pattern;", false));
                    seq.add(new InsnNode(Opcodes.SWAP));
                    seq.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern", "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false));
                    seq.add(new LdcInsnNode(replacement));
                    seq.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "replaceAll", "(Ljava/lang/String;)Ljava/lang/String;", false));
                    mn.instructions.insertBefore(mi, seq);
                    mn.instructions.remove(mi);
                    replaced++;
                }
            }
            n = next;
        }
        if (replaced == 0) return false;
        for (Map.Entry<String, String> e : patHelpers.entrySet()) {
            String regex = e.getKey();
            String helper = e.getValue();
            String fieldName = "$j25$laz$pat$" + helper.substring("$j25$pat$".length());
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                fieldName, "Ljava/util/regex/Pattern;", null, null));
            MethodNode hm = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helper, "()Ljava/util/regex/Pattern;", null, null);
            LabelNode lRet = new LabelNode();
            hm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, "Ljava/util/regex/Pattern;"));
            hm.instructions.add(new InsnNode(Opcodes.DUP));
            hm.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            hm.instructions.add(new InsnNode(Opcodes.POP));
            hm.instructions.add(new LdcInsnNode(regex));
            hm.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile",
                "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
            hm.instructions.add(new InsnNode(Opcodes.DUP));
            hm.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "Ljava/util/regex/Pattern;"));
            hm.instructions.add(lRet);
            if (emitFrames) {
                hm.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/util/regex/Pattern"}));
            }
            hm.instructions.add(new InsnNode(Opcodes.ARETURN));
            hm.maxStack = 2;
            hm.maxLocals = 0;
            cn.methods.add(hm);
        }
        return true;
    }

    // AE2: ChunkLoadingService.lambda$validateTickets$0 — boxed Iterator.next()->Long.longValue() -> LongIterator.nextLong()
    static boolean optAe2ChunkLoadingLongIter(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$validateTickets$0",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/neoforged/neoforge/common/world/chunk/TicketHelper;Lnet/minecraft/core/BlockPos;Lnet/neoforged/neoforge/common/world/chunk/TicketSet;)V");
        if (mn == null) return false;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n.getOpcode() == Opcodes.INVOKEINTERFACE && n instanceof MethodInsnNode mi
                && "java/util/Iterator".equals(mi.owner)
                && "next".equals(mi.name) && "()Ljava/lang/Object;".equals(mi.desc)) {
                AbstractInsnNode cc = nextReal(mi);
                AbstractInsnNode st = cc != null ? nextReal(cc) : null;
                AbstractInsnNode ld = st != null ? nextReal(st) : null;
                AbstractInsnNode lv = ld != null ? nextReal(ld) : null;
                if (cc instanceof TypeInsnNode t && t.getOpcode() == Opcodes.CHECKCAST && "java/lang/Long".equals(t.desc)
                    && st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE
                    && ld instanceof VarInsnNode ldv && ldv.getOpcode() == Opcodes.ALOAD && ldv.var == sv.var
                    && lv instanceof MethodInsnNode lvm && "java/lang/Long".equals(lvm.owner) && "longValue".equals(lvm.name)) {
                    // Use CHECKCAST LongIterator on top of stack? Wait: local 6 already holds LongIterator at runtime!
                    // Keep verifier-clean by checking via LongIterator.nextLong() after CHECKCAST
                    mn.instructions.insertBefore(mi, new TypeInsnNode(Opcodes.CHECKCAST, "it/unimi/dsi/fastutil/longs/LongIterator"));
                    mn.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/LongIterator", "nextLong", "()J", true));
                    mn.instructions.remove(cc);
                    mn.instructions.remove(st);
                    mn.instructions.remove(ld);
                    mn.instructions.remove(lv);
                    changed = true;
                }
            }
            n = next;
        }
        return changed;
    }

    // RefinedStorage: RelayOutputStorage.getAll() — replace stream().filter().toList() with direct loop
    static boolean optRsRelayGetAll(ClassNode cn, boolean emitFrames) {
        MethodNode mn = findMethod(cn, "getAll", "()Ljava/util/Collection;");
        if (mn == null || findMethod(cn, "oalgo$filterAll", "(Ljava/util/Collection;)Ljava/util/List;") != null) {
            return false;
        }
        // Only patch if method contains stream()
        boolean hasStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "stream".equals(mi.name) && "java/util/Collection".equals(mi.owner)) {
                hasStream = true;
                break;
            }
        }
        if (!hasStream) return false;

        // Replace from getAll() stream sequence onward with oalgo$filterAll(col)
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "stream".equals(mi.name) && "java/util/Collection".equals(mi.owner)) {
                AbstractInsnNode indy = nextReal(mi);
                AbstractInsnNode flt = indy != null ? nextReal(indy) : null;
                AbstractInsnNode tol = flt != null ? nextReal(flt) : null;
                // Wait: indy pushes `this`, so ALOAD 0 is right before indy!
                AbstractInsnNode aload0 = nextReal(mi);
                indy = aload0 != null ? nextReal(aload0) : null;
                flt = indy != null ? nextReal(indy) : null;
                tol = flt != null ? nextReal(flt) : null;
                if (aload0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                    && indy instanceof InvokeDynamicInsnNode
                    && flt instanceof MethodInsnNode fmi && "filter".equals(fmi.name)
                    && tol instanceof MethodInsnNode tmi && "toList".equals(tmi.name)) {
                    // Stack at mi: [Collection] -> call ALOAD 0; SWAP; INVOKEVIRTUAL oalgo$filterAll(Collection)List
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    repl.add(new InsnNode(Opcodes.SWAP));
                    repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$filterAll", "(Ljava/util/Collection;)Ljava/util/List;", false));
                    mn.instructions.insertBefore(mi, repl);
                    mn.instructions.remove(mi);
                    mn.instructions.remove(aload0);
                    mn.instructions.remove(indy);
                    mn.instructions.remove(flt);
                    mn.instructions.remove(tol);

                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                        "oalgo$filterAll", "(Ljava/util/Collection;)Ljava/util/List;", null, null);
                    LabelNode lLoop = new LabelNode();
                    LabelNode lSkip = new LabelNode();
                    LabelNode lEnd = new LabelNode();
                    h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                    h.instructions.add(new InsnNode(Opcodes.DUP));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
                    h.instructions.add(lLoop);
                    if (emitFrames) {
                        h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/util/ArrayList", "java/util/Iterator"}, 0, null));
                    }
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/refinedmods/refinedstorage/api/resource/ResourceAmount"));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "filter", "Lcom/refinedmods/refinedstorage/api/resource/filter/Filter;"));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/refinedmods/refinedstorage/api/resource/ResourceAmount", "resource", "()Lcom/refinedmods/refinedstorage/api/resource/ResourceKey;", false));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/refinedmods/refinedstorage/api/resource/filter/Filter", "isAllowed", "(Lcom/refinedmods/refinedstorage/api/resource/ResourceKey;)Z", false));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
                    h.instructions.add(new InsnNode(Opcodes.POP));
                    h.instructions.add(lSkip);
                    if (emitFrames) {
                        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    }
                    h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                    h.instructions.add(lEnd);
                    if (emitFrames) {
                        h.instructions.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                    }
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.maxStack = 3;
                    h.maxLocals = 5;
                    cn.methods.add(h);
                    return true;
                }
            }
        }
        return false;
    }

    // RefinedStorage: StorageTransferNetworkNode.hasNoExtractableResources(Storage) — replace stream().noneMatch()
    static boolean optRsStorageTransferNoneMatch(ClassNode cn, boolean emitFrames) {
        MethodNode mn = findMethod(cn, "hasNoExtractableResources", "(Lcom/refinedmods/refinedstorage/api/storage/Storage;)Z");
        if (mn == null) return false;
        boolean hasStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "stream".equals(mi.name)) { hasStream = true; break; }
        }
        if (!hasStream) return false;

        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/refinedmods/refinedstorage/api/storage/Storage", "getAll", "()Ljava/util/Collection;", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(lLoop);
        if (emitFrames) {
            mn.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/Iterator"}, 0, null));
        }
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/refinedmods/refinedstorage/api/resource/ResourceAmount"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "lambda$hasNoExtractableResources$0",
            "(Lcom/refinedmods/refinedstorage/api/resource/ResourceAmount;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.add(lEnd);
        if (emitFrames) {
            mn.instructions.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        }
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 2;
        mn.maxLocals = 4;
        return true;
    }

    // Storage-Addons: Pipez ItemPipeType / FluidPipeType / GasPipeType canInsert() — double Stream -> single indexed loop
    static boolean optPipezCanInsert(ClassNode cn, boolean emitFrames) {
        MethodNode mn = findMethod(cn, "canInsert", null);
        if (mn == null) return false;
        boolean hasStream = false;
        MethodInsnNode matchesCall = null;
        MethodInsnNode matchesConnCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if ("stream".equals(mi.name) && "java/util/List".equals(mi.owner)) hasStream = true;
                if ("matches".equals(mi.name) && cn.name.equals(mi.owner)) matchesCall = mi;
                if ("matchesConnection".equals(mi.name) && cn.name.equals(mi.owner)) matchesConnCall = mi;
            }
        }
        if (!hasStream || matchesCall == null) return false;
        Type[] args = Type.getArgumentTypes(mn.desc);
        // Either (Provider, Connection, Val, List) [4 args] or (Connection, Val, List) [3 args]
        boolean hasProvider = args.length == 4;
        if (!hasProvider && args.length != 3) return false;
        int connIdx = hasProvider ? 2 : 1;
        int valIdx = hasProvider ? 3 : 2;
        int listIdx = hasProvider ? 4 : 3;
        int nextLocal = listIdx + 1;

        String matchDesc = matchesCall.desc;
        String connDesc = matchesConnCall != null ? matchesConnCall.desc
            : "(Lde/maxhenkel/pipez/blocks/tileentity/PipeTileEntity$Connection;Lde/maxhenkel/pipez/Filter;)Z";

        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        int vHasNon = nextLocal;      // I
        int vMatchedNon = nextLocal + 1; // I
        int vSize = nextLocal + 2;    // I
        int vI = nextLocal + 3;       // I
        int vF = nextLocal + 4;       // Filter

        LabelNode lLoop = new LabelNode();
        LabelNode lNonInvert = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lRetFalse = new LabelNode();
        LabelNode lRetTrue = new LabelNode();

        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, vHasNon));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, vMatchedNon));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, listIdx));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, vSize));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, vI));

        mn.instructions.add(lLoop);
        if (emitFrames) {
            mn.instructions.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
            // Wait: we appended 4 ints (vHasNon, vMatchedNon, vSize, vI) — use F_FULL to be exact!
            mn.instructions.remove(mn.instructions.getLast());
            Object[] locals = hasProvider
                ? new Object[]{cn.name, args[0].getInternalName(), args[1].getInternalName(), args[2].getInternalName(), args[3].getInternalName(), Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}
                : new Object[]{cn.name, args[0].getInternalName(), args[1].getInternalName(), args[2].getInternalName(), Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            mn.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
        }
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, vI));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, vSize));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, listIdx));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, vI));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "de/maxhenkel/pipez/Filter"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, vF));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, vF));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/maxhenkel/pipez/Filter", "isInvert", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNonInvert));

        // Invert filter: if matchesConnection(conn, f) && matches([prov,] f, val) return false
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, connIdx));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, vF));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "matchesConnection", connDesc, false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        if (hasProvider) mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, vF));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, valIdx));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "matches", matchDesc, false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        // Non-invert filter: if !matchedNon && matchesConnection(conn, f) { hasNon = 1; if matches([prov,] f, val) matchedNon = 1; }
        mn.instructions.add(lNonInvert);
        if (emitFrames) {
            mn.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"de/maxhenkel/pipez/Filter"}, 0, null));
        }
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, vMatchedNon));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, connIdx));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, vF));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "matchesConnection", connDesc, false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, vHasNon));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        if (hasProvider) mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, vF));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, valIdx));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "matches", matchDesc, false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, vMatchedNon));

        mn.instructions.add(lNext);
        if (emitFrames) {
            mn.instructions.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        }
        mn.instructions.add(new IincInsnNode(vI, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        mn.instructions.add(lEnd);
        if (emitFrames) {
            mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        }
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, vHasNon));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRetTrue));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, vMatchedNon));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRetTrue));
        mn.instructions.add(lRetFalse);
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.add(lRetTrue);
        if (emitFrames) {
            mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        }
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.maxStack = 5;
        mn.maxLocals = vF + 1;
        return true;
    }

    // StorageDrawers: DrawerScreen.renderDrawerCount — replace 4x String.format with pure integer oalgo$formatCount(int)
    static boolean optDrawerFormatCount(ClassNode cn, boolean emitFrames) {
        MethodNode mn = findMethod(cn, "renderDrawerCount",
            "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/client/gui/Font;Lnet/minecraft/world/item/ItemStack;II)V");
        if (mn == null || findMethod(cn, "oalgo$formatCount", "(I)Ljava/lang/String;") != null) return false;
        // Locate `ILOAD 6; LDC 100000000; IF_ICMPLT ...` through `ASTORE 8`
        AbstractInsnNode start = null;
        AbstractInsnNode endLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ILOAD && n instanceof VarInsnNode v && v.var == 6) {
                AbstractInsnNode n1 = nextReal(v);
                if (n1 instanceof LdcInsnNode l && Integer.valueOf(100000000).equals(l.cst)) {
                    start = v;
                }
            }
            if (start != null && n.getOpcode() == Opcodes.INVOKESTATIC && n instanceof MethodInsnNode mi
                && "java/lang/String".equals(mi.owner) && "valueOf".equals(mi.name) && "(I)Ljava/lang/String;".equals(mi.desc)) {
                AbstractInsnNode astore = nextReal(mi);
                if (astore instanceof VarInsnNode av && av.getOpcode() == Opcodes.ASTORE && av.var == 8) {
                    endLabel = nextReal(astore);
                    break;
                }
            }
        }
        if (start == null || endLabel == null) return false;
        // Replace range [start, endLabel) — keeping endLabel intact (we also must NOT remove any frame/label that endLabel is)
        // Verify no jump outside enters middle of range!
        Set<AbstractInsnNode> range = new HashSet<>();
        for (AbstractInsnNode cur = start; cur != endLabel; cur = cur.getNext()) {
            range.add(cur);
        }
        // Keep labels that are jumped to from outside (there are none here; range is single if/else chain)
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ILOAD, 6));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$formatCount", "(I)Ljava/lang/String;", false));
        call.add(new VarInsnNode(Opcodes.ASTORE, 8));
        AbstractInsnNode cur = start;
        mn.instructions.insertBefore(start, call);
        while (cur != endLabel) {
            AbstractInsnNode nx = cur.getNext();
            mn.instructions.remove(cur);
            cur = nx;
        }
        // Clear LocalVariableTable entries whose labels were inside the replaced [start, endLabel) range
        // (avoids ClassFormatError: Duplicated LocalVariableTable attribute entry for 'text').
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
        // Removing [start, endLabel) removed the intermediate F_APPEND frames that established
        // locals[6..8] = (int, float, String). Convert the first remaining FrameNode (at color branch @226)
        // to an explicit F_FULL with all 12 locals so HotSpot StackMapTable verification passes.
        if (emitFrames) {
            for (AbstractInsnNode fn = endLabel; fn != null; fn = fn.getNext()) {
                if (fn instanceof FrameNode f) {
                    if (f.type == Opcodes.F_APPEND && f.local != null && f.local.size() == 3) {
                        mn.instructions.set(f, new FrameNode(
                            Opcodes.F_FULL, 12,
                            new Object[]{
                                cn.name,
                                "net/minecraft/client/gui/GuiGraphicsExtractor",
                                "net/minecraft/client/gui/Font",
                                "net/minecraft/world/item/ItemStack",
                                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                                Opcodes.FLOAT, "java/lang/String",
                                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
                            },
                            0, new Object[0]
                        ));
                    }
                    break;
                }
            }
        }
        // Clean frame right at endLabel: it originally expected `FRAME APPEND [String]` after the branches,
        // which still matches ASTORE 8! Wait — no branch now targets endLabel, so removing FrameNode right after endLabel isn't needed (CheckClassAdapter accepts unreachable frames? Wait: ASM BasicVerifier is fine if endLabel is a fallthrough label, and FrameNode matches [..., String]!).

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$formatCount", "(I)Ljava/lang/String;", null, null);
        LabelNode l1M = new LabelNode();
        LabelNode l100K = new LabelNode();
        LabelNode l10K = new LabelNode();
        LabelNode lPlain = new LabelNode();
        // if (c >= 100_000_000) return ((c + 500_000) / 1_000_000) + "M";
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        h.instructions.add(new LdcInsnNode(100000000));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, l1M));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.I2L));
        h.instructions.add(new LdcInsnNode(500000L));
        h.instructions.add(new InsnNode(Opcodes.LADD));
        h.instructions.add(new LdcInsnNode(1000000L));
        h.instructions.add(new InsnNode(Opcodes.LDIV));
        h.instructions.add(new InsnNode(Opcodes.L2I));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "toString", "(I)Ljava/lang/String;", false));
        h.instructions.add(new LdcInsnNode("M"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        // if (c >= 1_000_000) { int t = (int)((c + 50_000L) / 100_000L); return new StringBuilder(8).append(t/10).append('.').append(t%10).append('M').toString(); }
        h.instructions.add(l1M);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        h.instructions.add(new LdcInsnNode(1000000));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, l100K));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.I2L));
        h.instructions.add(new LdcInsnNode(50000L));
        h.instructions.add(new InsnNode(Opcodes.LADD));
        h.instructions.add(new LdcInsnNode(100000L));
        h.instructions.add(new InsnNode(Opcodes.LDIV));
        h.instructions.add(new InsnNode(Opcodes.L2I));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        emitDecimalSuffix(h, 1, 'M');
        // if (c >= 100_000) return ((c + 500) / 1_000) + "K";
        h.instructions.add(l100K);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        h.instructions.add(new LdcInsnNode(100000));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, l10K));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        h.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 500));
        h.instructions.add(new InsnNode(Opcodes.IADD));
        h.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
        h.instructions.add(new InsnNode(Opcodes.IDIV));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "toString", "(I)Ljava/lang/String;", false));
        h.instructions.add(new LdcInsnNode("K"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        // if (c >= 10_000) { int t = (c + 50) / 100; return t/10 + "." + t%10 + "K"; }
        h.instructions.add(l10K);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        h.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 10000));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lPlain));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 50));
        h.instructions.add(new InsnNode(Opcodes.IADD));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 100));
        h.instructions.add(new InsnNode(Opcodes.IDIV));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        emitDecimalSuffix(h, 1, 'K');
        // return Integer.toString(c);
        h.instructions.add(lPlain);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "toString", "(I)Ljava/lang/String;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 5;
        h.maxLocals = 2;
        cn.methods.add(h);
        return true;
    }

    static void emitDecimalSuffix(MethodNode h, int tVar, char suffix) {
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, tVar));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        h.instructions.add(new InsnNode(Opcodes.IDIV));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, '.'));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, tVar));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        h.instructions.add(new InsnNode(Opcodes.IREM));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, suffix));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
    }

    // StorageNetwork: DefaultNetworkWidget.doesStackMatchSearch — eliminate stream().map().collect() + ArrayList + Joiner
    static boolean optSsnSearch(ClassNode cn, boolean emitFrames) {
        MethodNode mn = findMethod(cn, "doesStackMatchSearch", "(Lnet/minecraft/world/item/ItemStack;)Z");
        if (mn == null || findMethod(cn, "oalgo$matchesTags", "(Lnet/minecraft/world/item/ItemStack;Ljava/lang/String;)Z") != null) {
            return false;
        }
        boolean hasStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "tags".equals(mi.name) && "net/minecraft/core/Holder".equals(mi.owner)) {
                hasStream = true;
                break;
            }
        }
        if (!hasStream) return false;

        // Replace whole method cleanly delegating to oalgo$matchesTooltip / oalgo$matchesTags
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lNotMod = new LabelNode();
        LabelNode lNotTip = new LabelNode();
        LabelNode lNotTag = new LabelNode();

        // String q = this.searchBar.getValue();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "searchBar", "Lnet/minecraft/client/gui/components/EditBox;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/components/EditBox", "getValue", "()Ljava/lang/String;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // if (q.startsWith(EnumSearchPrefix.MOD.getPrefix())) ...
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/lothrazar/storagenetwork/api/EnumSearchPrefix", "MOD", "Lcom/lothrazar/storagenetwork/api/EnumSearchPrefix;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/lothrazar/storagenetwork/api/EnumSearchPrefix", "getPrefix", "()Ljava/lang/String;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotMod));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/lothrazar/storagenetwork/api/util/CacheModName", "getModNameForItem", "(Lnet/minecraft/world/item/Item;)Ljava/lang/String;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        // if (q.startsWith(EnumSearchPrefix.TOOLTIP.getPrefix())) return oalgo$matchesTooltip(stack, q.substring(1).toLowerCase(ROOT));
        mn.instructions.add(lNotMod);
        if (emitFrames) mn.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/String"}, 0, null));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/lothrazar/storagenetwork/api/EnumSearchPrefix", "TOOLTIP", "Lcom/lothrazar/storagenetwork/api/EnumSearchPrefix;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/lothrazar/storagenetwork/api/EnumSearchPrefix", "getPrefix", "()Ljava/lang/String;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotTip));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$matchesTooltip", "(Lnet/minecraft/world/item/ItemStack;Ljava/lang/String;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        // if (q.startsWith(EnumSearchPrefix.TAG.getPrefix())) return oalgo$matchesTags(stack, q.substring(1).toLowerCase(ROOT));
        mn.instructions.add(lNotTip);
        if (emitFrames) mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/lothrazar/storagenetwork/api/EnumSearchPrefix", "TAG", "Lcom/lothrazar/storagenetwork/api/EnumSearchPrefix;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/lothrazar/storagenetwork/api/EnumSearchPrefix", "getPrefix", "()Ljava/lang/String;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotTag));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$matchesTags", "(Lnet/minecraft/world/item/ItemStack;Ljava/lang/String;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        // Plain hover name match
        mn.instructions.add(lNotTag);
        if (emitFrames) mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getHoverName", "()Lnet/minecraft/network/chat/Component;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/chat/Component", "getString", "()Ljava/lang/String;", true));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 3;
        mn.maxLocals = 3;

        // Helper: oalgo$matchesTooltip(ItemStack, String needle)
        MethodNode tip = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$matchesTooltip", "(Lnet/minecraft/world/item/ItemStack;Ljava/lang/String;)Z", null, null);
        LabelNode tLoop = new LabelNode();
        LabelNode tJoin = new LabelNode();
        LabelNode tNext = new LabelNode();
        LabelNode tEnd = new LabelNode();
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        tip.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        tip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        tip.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/Item$TooltipContext", "of", "(Lnet/minecraft/world/level/Level;)Lnet/minecraft/world/item/Item$TooltipContext;", true));
        tip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        tip.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        tip.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/TooltipFlag$Default", "NORMAL", "Lnet/minecraft/world/item/TooltipFlag$Default;"));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getTooltipLines",
            "(Lnet/minecraft/world/item/Item$TooltipContext;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/TooltipFlag;)Ljava/util/List;", false));
        tip.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // boolean hasSpace = needle.indexOf(' ') >= 0; StringBuilder sb = hasSpace ? new StringBuilder() : null;
        tip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tip.instructions.add(new IntInsnNode(Opcodes.BIPUSH, ' '));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
        tip.instructions.add(new JumpInsnNode(Opcodes.IFGE, tJoin));
        // Fast single-token path: loop lines directly, zero StringBuilder!
        tip.instructions.add(new InsnNode(Opcodes.ICONST_0));
        tip.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        tip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        tip.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
        tip.instructions.add(tLoop);
        if (emitFrames) {
            tip.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
                new Object[]{"net/minecraft/world/item/ItemStack", "java/lang/String", "net/minecraft/client/Minecraft", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[0]));
        }
        tip.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        tip.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        tip.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, tEnd));
        tip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tip.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        tip.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/network/chat/Component"));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/chat/Component", "getString", "()Ljava/lang/String;", true));
        tip.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        tip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        tip.instructions.add(new JumpInsnNode(Opcodes.IFEQ, tNext));
        tip.instructions.add(new InsnNode(Opcodes.ICONST_1));
        tip.instructions.add(new InsnNode(Opcodes.IRETURN));
        tip.instructions.add(tNext);
        if (emitFrames) tip.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        tip.instructions.add(new IincInsnNode(4, 1));
        tip.instructions.add(new JumpInsnNode(Opcodes.GOTO, tLoop));
        tip.instructions.add(tEnd);
        if (emitFrames) tip.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        tip.instructions.add(new InsnNode(Opcodes.ICONST_0));
        tip.instructions.add(new InsnNode(Opcodes.IRETURN));
        // Multi-word fallback joining lines with ' ' via StringBuilder
        tip.instructions.add(tJoin);
        if (emitFrames) {
            tip.instructions.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[]{"net/minecraft/world/item/ItemStack", "java/lang/String", "net/minecraft/client/Minecraft", "java/util/List"},
                0, new Object[0]));
        }
        LabelNode tjLoop = new LabelNode();
        LabelNode tjNoSp = new LabelNode();
        LabelNode tjEnd = new LabelNode();
        tip.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        tip.instructions.add(new InsnNode(Opcodes.DUP));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
        tip.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        tip.instructions.add(new InsnNode(Opcodes.ICONST_0));
        tip.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
        tip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        tip.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
        tip.instructions.add(tjLoop);
        if (emitFrames) {
            tip.instructions.add(new FrameNode(Opcodes.F_FULL, 7,
                new Object[]{"net/minecraft/world/item/ItemStack", "java/lang/String", "net/minecraft/client/Minecraft", "java/util/List", "java/lang/StringBuilder", Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[0]));
        }
        tip.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        tip.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        tip.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, tjEnd));
        tip.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        tip.instructions.add(new JumpInsnNode(Opcodes.IFEQ, tjNoSp));
        tip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        tip.instructions.add(new IntInsnNode(Opcodes.BIPUSH, ' '));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        tip.instructions.add(new InsnNode(Opcodes.POP));
        tip.instructions.add(tjNoSp);
        if (emitFrames) tip.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        tip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        tip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tip.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        tip.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/network/chat/Component"));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/chat/Component", "getString", "()Ljava/lang/String;", true));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        tip.instructions.add(new InsnNode(Opcodes.POP));
        tip.instructions.add(new IincInsnNode(5, 1));
        tip.instructions.add(new JumpInsnNode(Opcodes.GOTO, tjLoop));
        tip.instructions.add(tjEnd);
        if (emitFrames) tip.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        tip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        tip.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        tip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tip.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        tip.instructions.add(new InsnNode(Opcodes.IRETURN));
        tip.maxStack = 4;
        tip.maxLocals = 7;
        cn.methods.add(tip);

        // Helper: oalgo$matchesTags(ItemStack, String needle) — iterates tags() iterator directly, zero ArrayList/toList/Joiner!
        MethodNode tg = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$matchesTags", "(Lnet/minecraft/world/item/ItemStack;Ljava/lang/String;)Z", null, null);
        LabelNode gLoop = new LabelNode();
        LabelNode gEnd = new LabelNode();
        LabelNode gJoin = new LabelNode();
        tg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "typeHolder", "()Lnet/minecraft/core/Holder;", false));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "tags", "()Ljava/util/stream/Stream;", true));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
        tg.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        tg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tg.instructions.add(new IntInsnNode(Opcodes.BIPUSH, ' '));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
        tg.instructions.add(new JumpInsnNode(Opcodes.IFGE, gJoin));
        tg.instructions.add(gLoop);
        if (emitFrames) {
            tg.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/Iterator"}, 0, null));
        }
        tg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        tg.instructions.add(new JumpInsnNode(Opcodes.IFEQ, gEnd));
        tg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        tg.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/tags/TagKey"));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/tags/TagKey", "location", "()Lnet/minecraft/resources/Identifier;", false));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
        tg.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        tg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        tg.instructions.add(new JumpInsnNode(Opcodes.IFEQ, gLoop));
        tg.instructions.add(new InsnNode(Opcodes.ICONST_1));
        tg.instructions.add(new InsnNode(Opcodes.IRETURN));
        tg.instructions.add(gEnd);
        if (emitFrames) tg.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        tg.instructions.add(new InsnNode(Opcodes.ICONST_0));
        tg.instructions.add(new InsnNode(Opcodes.IRETURN));
        // Space-containing fallback
        tg.instructions.add(gJoin);
        if (emitFrames) tg.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        LabelNode gjLoop = new LabelNode();
        LabelNode gjNoSp = new LabelNode();
        LabelNode gjEnd = new LabelNode();
        tg.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        tg.instructions.add(new InsnNode(Opcodes.DUP));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
        tg.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        tg.instructions.add(gjLoop);
        if (emitFrames) tg.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/StringBuilder"}, 0, null));
        tg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        tg.instructions.add(new JumpInsnNode(Opcodes.IFEQ, gjEnd));
        tg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "length", "()I", false));
        tg.instructions.add(new JumpInsnNode(Opcodes.IFEQ, gjNoSp));
        tg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tg.instructions.add(new IntInsnNode(Opcodes.BIPUSH, ' '));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        tg.instructions.add(new InsnNode(Opcodes.POP));
        tg.instructions.add(gjNoSp);
        if (emitFrames) tg.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        tg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        tg.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/tags/TagKey"));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/tags/TagKey", "location", "()Lnet/minecraft/resources/Identifier;", false));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        tg.instructions.add(new InsnNode(Opcodes.POP));
        tg.instructions.add(new JumpInsnNode(Opcodes.GOTO, gjLoop));
        tg.instructions.add(gjEnd);
        if (emitFrames) tg.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        tg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        tg.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        tg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        tg.instructions.add(new InsnNode(Opcodes.IRETURN));
        tg.maxStack = 3;
        tg.maxLocals = 4;
        cn.methods.add(tg);
        return true;
    }

    // JustHammers: HammerItem.findAndBreakNearBlocks — replace BlockPos.betweenClosedStream(bbox) with BlockPos.betweenClosed(minX..maxZ)
    static boolean optJustHammersLoop(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findAndBreakNearBlocks",
            "(Lnet/minecraft/world/phys/BlockHitResult;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/LivingEntity;)V");
        if (mn == null) return false;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n.getOpcode() == Opcodes.INVOKESTATIC && n instanceof MethodInsnNode mi
                && "net/minecraft/core/BlockPos".equals(mi.owner)
                && "betweenClosedStream".equals(mi.name)
                && "(Lnet/minecraft/world/level/levelgen/structure/BoundingBox;)Ljava/util/stream/Stream;".equals(mi.desc)) {
                AbstractInsnNode itCall = nextReal(mi);
                if (itCall instanceof MethodInsnNode it && "java/util/stream/Stream".equals(it.owner) && "iterator".equals(it.name)) {
                    // Stack before mi: [BoundingBox]
                    // Expand via helper call oalgo$iterBox(BoundingBox)Iterator (keeps stackmap clean)
                    if (findMethod(cn, "oalgo$iterBox", "(Lnet/minecraft/world/level/levelgen/structure/BoundingBox;)Ljava/util/Iterator;") == null) {
                        MethodNode hb = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                            "oalgo$iterBox", "(Lnet/minecraft/world/level/levelgen/structure/BoundingBox;)Ljava/util/Iterator;", null, null);
                        String bb = "net/minecraft/world/level/levelgen/structure/BoundingBox";
                        hb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        hb.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bb, "minX", "()I", false));
                        hb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        hb.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bb, "minY", "()I", false));
                        hb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        hb.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bb, "minZ", "()I", false));
                        hb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        hb.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bb, "maxX", "()I", false));
                        hb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        hb.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bb, "maxY", "()I", false));
                        hb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        hb.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bb, "maxZ", "()I", false));
                        hb.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos", "betweenClosed", "(IIIIII)Ljava/lang/Iterable;", false));
                        hb.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
                        hb.instructions.add(new InsnNode(Opcodes.ARETURN));
                        hb.maxStack = 6;
                        hb.maxLocals = 1;
                        cn.methods.add(hb);
                    }
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                        "oalgo$iterBox", "(Lnet/minecraft/world/level/levelgen/structure/BoundingBox;)Ljava/util/Iterator;", false));
                    mn.instructions.remove(itCall);
                    changed = true;
                }
            }
            n = next;
        }
        return changed;
    }

    // Lootr: LootrInventoryStore.update(ILootrData) — zero-alloc field equality check + store canonical BaseLootrData snapshot
    static boolean optLootrInventoryUpdate(ClassNode cn, boolean emitFrames) {
        MethodNode mn = findMethod(cn, "update", "(Lnoobanidus/mods/lootr/common/api/data/ILootrData;)V");
        if (mn == null || findMethod(cn, "oalgo$sameData",
            "(Lnoobanidus/mods/lootr/common/api/data/base/BaseLootrData;Lnoobanidus/mods/lootr/common/api/data/ILootrData;)Z") != null) {
            return false;
        }
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        String store = cn.name;
        String iData = "noobanidus/mods/lootr/common/api/data/ILootrData";
        String iDataDesc = "L" + iData + ";";
        String base = "noobanidus/mods/lootr/common/api/data/base/BaseLootrData";
        String baseDesc = "L" + base + ";";

        LabelNode lCheckCur = new LabelNode();
        LabelNode lChanged = new LabelNode();
        // ILootrData cur = this.info;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, store, "info", iDataDesc));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // if (data == cur) return;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCheckCur));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        // if (cur instanceof BaseLootrData b && oalgo$sameData(b, data)) return;
        mn.instructions.add(lCheckCur);
        if (emitFrames) mn.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{iData}, 0, null));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, base));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lChanged));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, base));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, store, "oalgo$sameData", "(" + baseDesc + iDataDesc + ")Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lChanged));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        // this.markInstanceChanged(); this.info = BaseLootrData.copy(data);
        mn.instructions.add(lChanged);
        if (emitFrames) mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, store, "markInstanceChanged", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, base, "copy", "(" + iDataDesc + ")" + baseDesc, false));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, store, "info", iDataDesc));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 2;
        mn.maxLocals = 3;

        // private static boolean oalgo$sameData(BaseLootrData b, ILootrData d)
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$sameData", "(" + baseDesc + iDataDesc + ")Z", null, null);
        LabelNode lFalse = new LabelNode();
        // Compare primitives first (cheapest!), then reference fields via Objects.equals
        emitFieldEqLong(h, base, iData, "seed", "getDataLootSeed", lFalse);
        emitFieldEqInt(h, base, iData, "containerSize", "getDataContainerSize", lFalse);
        emitFieldEqObj(h, base, iData, "pos", "Lnet/minecraft/core/BlockPos;", "getDataPos", "()Lnet/minecraft/core/BlockPos;", lFalse);
        emitFieldEqObj(h, base, iData, "uuid", "Ljava/util/UUID;", "getDataId", "()Ljava/util/UUID;", lFalse);
        emitFieldEqObj(h, base, iData, "type", "Lnoobanidus/mods/lootr/common/api/interfaces/type/ILootrType;", "getDataType", "()Lnoobanidus/mods/lootr/common/api/interfaces/type/ILootrType;", lFalse);
        emitFieldEqObj(h, base, iData, "identifier", "Lnet/minecraft/resources/Identifier;", "getDataIdentifier", "()Lnet/minecraft/resources/Identifier;", lFalse);
        emitFieldEqObj(h, base, iData, "dimension", "Lnet/minecraft/resources/ResourceKey;", "getDataDimension", "()Lnet/minecraft/resources/ResourceKey;", lFalse);
        emitFieldEqObj(h, base, iData, "table", "Lnet/minecraft/resources/ResourceKey;", "getDataLootTable", "()Lnet/minecraft/resources/ResourceKey;", lFalse);
        emitFieldEqObj(h, base, iData, "getDataDisplayName", "Lnet/minecraft/network/chat/Component;", "getDataDisplayName", "()Lnet/minecraft/network/chat/Component;", lFalse);
        emitFieldEqObj(h, base, iData, "customInventory", "Lnet/minecraft/core/NonNullList;", "getDataReferenceInventory", "()Lnet/minecraft/core/NonNullList;", lFalse);
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lFalse);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 4;
        h.maxLocals = 2;
        cn.methods.add(h);
        return true;
    }

    static void emitFieldEqLong(MethodNode h, String base, String iData, String fName, String getter, LabelNode lFalse) {
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, base, fName, "()J", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, iData, getter, "()J", true));
        h.instructions.add(new InsnNode(Opcodes.LCMP));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
    }

    static void emitFieldEqInt(MethodNode h, String base, String iData, String fName, String getter, LabelNode lFalse) {
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, base, fName, "()I", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, iData, getter, "()I", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));
    }

    static void emitFieldEqObj(MethodNode h, String base, String iData, String fName, String fDesc, String getter, String gDesc, LabelNode lFalse) {
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, base, fName, "()" + fDesc, false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, iData, getter, gDesc, true));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
    }

    // Lootr: ILootrAPI.handleInstanceTick — early-out BEFORE LootrAPI.getData() (SavedDataStorage + Section.getStore + copy)
    static boolean optLootrHandleInstanceTick(ClassNode cn, boolean emitFrames) {
        MethodNode mn = findMethod(cn, "handleInstanceTick", "(Lnoobanidus/mods/lootr/common/api/data/ILootrContainerInstance;)V");
        if (mn == null) return false;
        // Guard idempotency: check if isAnythingDecaying already appears before getData
        int decayIdx = -1, getDataIdx = -1, idx = 0;
        AbstractInsnNode getDataInsn = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext(), idx++) {
            if (n instanceof MethodInsnNode mi && "noobanidus/mods/lootr/common/api/LootrAPI".equals(mi.owner)) {
                if ("isAnythingDecaying".equals(mi.name) && decayIdx < 0) decayIdx = idx;
                if ("getData".equals(mi.name) && getDataIdx < 0) {
                    getDataIdx = idx;
                    getDataInsn = mi;
                }
            }
        }
        if (getDataInsn == null || (decayIdx >= 0 && decayIdx < getDataIdx)) return false;
        // Insert right before `ALOAD 1; INVOKESTATIC LootrAPI.getData(...)`:
        AbstractInsnNode insertAt = prevReal(getDataInsn);
        if (!(insertAt instanceof VarInsnNode v1) || v1.getOpcode() != Opcodes.ALOAD || v1.var != 1) {
            return false;
        }
        String api = "noobanidus/mods/lootr/common/api/LootrAPI";
        String inst = "noobanidus/mods/lootr/common/api/data/ILootrContainerInstance";
        LabelNode lCheckRefresh = new LabelNode();
        LabelNode lProceed = new LabelNode();
        LabelNode lDivCheck = new LabelNode();
        InsnList guard = new InsnList();
        // if (!isAnythingDecaying() && !isAnythingRefreshing()) return;
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, api, "isAnythingDecaying", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lCheckRefresh));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, api, "isAnythingRefreshing", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lCheckRefresh));
        guard.add(new InsnNode(Opcodes.RETURN));
        // if (!instance.hasBeenOpened()) return;
        guard.add(lCheckRefresh);
        if (emitFrames) guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, inst, "hasBeenOpened", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lDivCheck));
        guard.add(new InsnNode(Opcodes.RETURN));
        // int d = getTickDelay() + instance.getRandomOffset(); if (d != 0 && getCurrentTicks() % d != 0) return;
        guard.add(lDivCheck);
        if (emitFrames) guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, new Object[0]));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, api, "getTickDelay", "()I", false));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, inst, "getRandomOffset", "()I", true));
        guard.add(new InsnNode(Opcodes.IADD));
        guard.add(new VarInsnNode(Opcodes.ISTORE, 3));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 3));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lProceed));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, api, "getCurrentTicks", "()I", false));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 3));
        guard.add(new InsnNode(Opcodes.IREM));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lProceed));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lProceed);
        if (emitFrames) guard.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
        // Note: L3 frame later in handleInstanceTick is `FRAME APPEND [ILootrInventoryStore]`!
        // Since we wrote `ISTORE 3` (NOT slot 2), the original bytecode expects locals [this, inst, store] at L3,
        // wait: F_APPEND with slot 3 at lProceed would make slot 2=TOP, slot 3=INT! Fix by resetting with F_FULL right before insertAt or putting d on stack (no local slot)!
        mn.instructions.insertBefore(insertAt, guard);
        // Replace ISTORE 3 / ILOAD 3 approach cleanly by redoing with DUP on stack or F_FULL?
        // Actually, slot 3 is `int` later in handleInstanceTick ONLY inside L7/L9, NOT live at insertAt.
        // Using `F_FULL` at lProceed to declare [cn.name, inst] (2 locals) keeps L3's original F_APPEND valid!
        if (emitFrames) {
            AbstractInsnNode last = lProceed.getNext();
            mn.instructions.set(last, new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, inst}, 0, new Object[0]));
        }
        return true;
    }
}
"""


def collect_target_jars(inputs: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for p in inputs:
        rp = p.resolve()
        if rp.is_dir():
            for name in SLICE1_JARS:
                cand = rp / name
                if cand.is_file() and cand not in seen:
                    found.append(cand)
                    seen.add(cand)
        elif rp.is_file():
            if rp not in seen:
                found.append(rp)
                seen.add(rp)
        else:
            raise FileNotFoundError(f"Missing path: {p}")
    return found


def run_mega_engine(mode: str, jars: list[Path], asm_dir: str | None = None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_mega_create_") as tmpdir:
        src = Path(tmpdir) / "MegaCreatePatcher.java"
        src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
        cp_sep = ";" if sys.platform == "win32" else ":"
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(src)],
            cwd=tmpdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout)
            return 2

        cmd = [java, "-cp", f"{tmpdir}{cp_sep}{asm_cp}", "MegaCreatePatcher", mode, *[str(j) for j in jars]]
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
    parser = argparse.ArgumentParser(description="OalgoCraft 26.4 Slice 1 bugfix & Java 25 optimizer")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up to date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply all Slice 1 fixes & optimizations idempotently")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("targets", nargs="+", type=Path, help="Target JAR file(s) or mods directory")
    args = parser.parse_args(argv)

    jars = collect_target_jars(args.targets)
    if not jars:
        sys.stderr.write("No Slice 1 JARs found in targets.\n")
        return 2

    mode = "apply" if args.apply else "check"
    rc_mega = run_mega_engine(mode, jars, asm_dir=args.asm_dir)
    if rc_mega == 2:
        return 2

    rc_j25 = j25_opt_core.run_engine(mode, jars, asm_dir=args.asm_dir)
    if rc_j25 == 2:
        return 2

    if mode == "check":
        return 1 if (rc_mega == 1 or rc_j25 == 1) else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
