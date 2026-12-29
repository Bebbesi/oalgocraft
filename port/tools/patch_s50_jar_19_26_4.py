#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bug-fix & Java 25 optimization patcher
for OalgoCraft MC 26.4 JAR-19 (QoL-Bundle, Open Parties & Claims, FTB-Suite,
FTB-Ultimine, Compass-Suite, AntiqueAtlas-Suite, JourneyMap).

Fixes & Optimizations (7 JARs, 38 classes + 21 recipe JSONs + 27 active mixin configs):

1. QoL-Bundle-26.4.jar (+ nested ZIP_STORED META-INF/jarjar/awcapi-neoforge-26.4-1.0.2.jar):
   - A1-T2 (21 WARNs/boot): Replace 21 `data/minecraft/recipe/{*_planks,stone_*,wooden_*}.json`
     `minecraft:barrier` stubs with `"neoforge:conditions": [{"type": "neoforge:never"}]`
     (keeping `"type": "minecraft:crafting_shapeless"` so KubeJS skips cleanly with 0 WARNs
     while vanilla planks & wooden/stone tool recipes remain disabled).
   - Early ModConfigSpec load guards (prevents IllegalStateException during early tooltip /
     paperdoll rendering):
       * `com/autovw/advancednetherite/config/Config$Client` (`showTooltips` -> default true,
         `matchingDurabilityBars` -> default false when `!Config.CLIENT_SPEC.isLoaded()`).
       * `squeek/appleskin/client/TooltipOverlayHandler#shouldShowTooltip` (`!ModConfig.SPEC.isLoaded()` -> false).
       * `com/illusivesoulworks/charmofundying/client/TotemRenderer#render` (`!CharmOfUndyingConfig.SERVER_SPEC.isLoaded()` -> return).
   - Thread safety & zero-alloc cache hit in Iron Furnaces:
       * `ironfurnaces/init/ModSetup.<clinit>`: upgrade 4 shared static `HashMap` recipe/burn
         caches to `ConcurrentHashMap`.
       * `ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase#hasRecipe`: fast-path cache
         hit before allocating `new SingleRecipeInput(stack)` and capturing `computeIfAbsent` lambda.
   - Server tick / GC optimizations:
       * `de/maxhenkel/easyvillagers/blocks/tileentity/ConverterTileentity#tickServer`: throttle
         per-tick `setChanged()` after `timer++` to `timer <= 1L || timer % 20L == 0L` (95% fewer
         chunk-dirty updates; preserves immediate save on completion and villager removal).
       * `com/serilum/collective_common_neoforge/events/CollectiveEvents#onWorldTick` (A4-J19):
         fast early-return when `entitiesToSpawn.isEmpty()` and direct `get()`/`remove()` without
         allocating per-dimension `ArrayList`/`WeakHashMap` on empty ticks.
       * `de/markusbordihn/easymobfarm/client/renderer/manager/EntityScalingManager#getEntityScale`:
         `get()` fast-path before capturing-lambda `computeIfAbsent`.
       * `fr/rakambda/fallingtree/neoforge/common/FallingTreeCommonsImpl`: `get()` fast-paths in
         `isLeafBlock`, `isLogBlock`, `isNetherWartOrShroomlight` before 2-arg capturing lambdas.
   - Nested JiJ `awcapi-neoforge-26.4-1.0.2.jar` (preserved `ZIP_STORED`):
       * `com/nyfaria/awcapi/ClimberHelper#initClimber`: cache `Mob.{move,look,jump}Control`
         `Field`s lazily in static volatile fields instead of per-spider `getDeclaredField`.
       * `com/nyfaria/awcapi/entity/movement/AdvancedWalkNodeProcessor`: zero-alloc cache-hit
         fast-paths in `checkAabbCollision`, `openPoint` (direct get/put without 5-arg lambda),
         `getDirectionalPathNodeTypeCached`, and `getRawPathNodeTypeCached`.
   - Java 25 Mixin compatibility: bump active registered mixin configs `< JAVA_25` -> `JAVA_25`.

2. open-parties-and-claims-neoforge-26.4-0.34.1.jar:
   - Zero-alloc cache-hit fast-paths before capturing-lambda `computeIfAbsent` on server hot paths:
       * `xaero/pac/common/server/player/config/PlayerConfigManager#getConfig`
       * `xaero/pac/common/claims/ClaimsManager#ensureDimension`
       * `xaero/pac/common/claims/player/PlayerClaimInfo#ensureDimension`
       * `xaero/pac/common/server/player/data/ServerPlayerData#getPlayerConfigPermissionUpdateData`
   - Bump `"compatibilityLevel"` `"JAVA_17"` -> `"JAVA_25"` in active OPAC mixin configs (A3-22).

3. FTB-Suite-26.4.jar (preserving `ZIP_STORED` `META-INF/jarjar/json5-java-3.0.0.jar`):
   - A1-T5 / T2-13 (1 WARN/boot — JEI `QuestRecipeManagerPlugin` 25-44ms slow-plugin WARN):
       * `QuestRecipeManagerPlugin`: add `oalgo$s50$prewarm()` building `WrappedQuestCache` +
         `OalgoWrappedQuestIndex` when `ClientQuestFile` & real `selfTeamData` are loaded.
       * `FTBQuestsJEIIntegration#registerAdvanced`: invoke `oalgo$s50$prewarm()` outside JEI's
         per-query plugin timer.
       * `WrappedQuestCache#lambda$rebuildWrappedQuestCache$0`: replace per-quest reward
         `stream().filter().toList()` across 1,542 quests with zero-stream helper loop.
   - Server/client hot-path opts:
       * `dev/ftb/mods/ftbquests/quest/BaseQuestFile#getOrCreateTeamData`: `get()` fast-path.
       * `dev/ftb/mods/ftbquests/quest/ChapterGroup#hasUnclaimedRewardsRaw`: indexed loop (0 stream).
       * `dev/ftb/mods/ftbquests/quest/task/KillTask#getIconForEntityType`: `get()` fast-path.
       * `dev/ftb/mods/ftblibrary/icon/EntityIconLoader#getOrCreateIcon`: 2-level `get()` fast-path.
       * `dev/ftb/mods/ftblibrary/client/gui/widget/Panel#lambda$draw$0`: replace per-panel per-frame
         `stream().filter().collect(groupingBy(EnumMap, toList()))` + 2x 7-arg capturing lambdas
         with zero-alloc 2-pass indexed `for` loop (`BACKGROUND`, `drawOffsetBackground`, `FOREGROUND`).
       * `dev/ftb/mods/ftblibrary/util/TextComponentParser#parse`: zero-regex `replace("\\n", "\n")`.
   - Bump `"compatibilityLevel"` `"JAVA_8"` -> `"JAVA_25"` in FTB mixin configs.

4. ftb-ultimine-neoforge-26.4.0.6.jar:
   - `dev/ftb/mods/ftbultimine/client/FTBUltimineClient#renderGameOverlay`: replace per-frame
     `infoPanelList.stream().map(...).max(Integer::compareTo).orElse(100)` with zero-alloc
     primitive `int` loop helper `oalgo$s50$maxLineWidth(List, Font)I`.
   - Bump `"compatibilityLevel"` `"JAVA_8"` -> `"JAVA_25"` in `ftbultimine-common.mixins.json`.

5. Compass-Suite-26.4.jar:
   - Early config load guards in `ExplorersCompassOverlay#render` & `NaturesCompassOverlay#render`
     (`!ConfigHandler.CLIENT_SPEC.isLoaded()` -> return).
   - `StructureUtils#getXpLevelsForStructure` & `BiomeUtils#getXpLevelsForBiome`: reuse cached
     `Pattern` via `$oalgo$compilePat` (`oalgo$s50$matchesCached`) instead of `String.matches(...)`
     per override entry.

6. AntiqueAtlas-Suite-26.4.jar:
   - `hunternif/mc/impl/atlas/structure/StructureHandler#resolve(StructureStart, ServerLevel)`:
     fix check-then-act race on `VISITED_STRUCTURES` (`contains`+`add` -> atomic `!add`),
     collapse 3 `STRUCTURE_PIECE_TO_MARKER_MAP` lookups to 1, and cache `getCenter()` once
     instead of 4 `BlockPos` allocations.
   - `hunternif/mc/impl/atlas/core/AtlasData#getWorldData`: `get()` fast-path before 2-arg lambda.

7. journeymap-neoforge-26.4-6.0.12.jar (preserving `ZIP_STORED` nested JiJs):
   - A3-21 (Missing MC 26.4 shader path): `journeymap/client/render/Pipelines.<clinit>` remaps
     non-existent `"core/position_color_tex_lightmap"` vertex/fragment shader path in
     `POSITION_COLOR_TEX_LIGHTMAP_SHADER` to existing `"core/position_tex_color"`.
   - Bug fix + zero-regex in `journeymap/client/model/block/BlockMD#getBlockName`:
     fix dead `POP` -> `ASTORE 1` on `block.getName().getString()` in `getBlockName(BlockState)`
     and replace `.replaceAll("Block", "")` -> `.replace("Block", "")` in both overloads.
   - Zero-regex `DimensionHelper#getSafeDimName` (`replace(':', '~')`) and `RGB#hexToInt` /
     `Theme#getColor` (`oalgo$s50$stripFirstHash`).
   - Cache-hit fast-paths in `TileGrid#putIfAbsent` (`containsKey` before `boolean[1]` + lambda)
     and `FileHandler#{getDimPath,getDimNameForPath}` (`get` before 2-arg capturing lambda).
   - Bump `"compatibilityLevel"` `"JAVA_17"` -> `"JAVA_25"` in JourneyMap mixin configs (A3-22).

Invariants enforced:
  - Strictly `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (NEVER `COMPUTE_FRAMES`).
  - Explicit `F_FULL` / `F_SAME` / `F_SAME1` StackMapTable `FrameNode`s on all added branches.
  - `CheckClassAdapter` + `BasicVerifier` + duplicate `(name, desc)` member check + `max_major<=69`.
  - Preserves `ZIP_STORED` on all `META-INF/jarjar/*.jar` entries; strips `.SF/.RSA/.DSA/.EC`.
  - Deterministic, atomic replace, idempotent `--check` / `--apply`.

Usage:
  python -B port/tools/patch_s50_jar_19_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_s50_jar_19_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_classpath, find_java_tools, verify_zip_integrity

TARGET_JARS: tuple[str, ...] = (
    "QoL-Bundle-26.4.jar",
    "open-parties-and-claims-neoforge-26.4-0.34.1.jar",
    "FTB-Suite-26.4.jar",
    "ftb-ultimine-neoforge-26.4.0.6.jar",
    "Compass-Suite-26.4.jar",
    "AntiqueAtlas-Suite-26.4.jar",
    "journeymap-neoforge-26.4-6.0.12.jar",
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.regex.*;
import java.util.zip.*;

public final class PatchS50Jar19 {
    static final String QOL_JAR = "QoL-Bundle-26.4.jar";
    static final String OPAC_JAR = "open-parties-and-claims-neoforge-26.4-0.34.1.jar";
    static final String FTB_JAR = "FTB-Suite-26.4.jar";
    static final String ULT_JAR = "ftb-ultimine-neoforge-26.4.0.6.jar";
    static final String CMP_JAR = "Compass-Suite-26.4.jar";
    static final String AA_JAR = "AntiqueAtlas-Suite-26.4.jar";
    static final String JM_JAR = "journeymap-neoforge-26.4-6.0.12.jar";
    static final String AWCAPI_JIJ = "META-INF/jarjar/awcapi-neoforge-26.4-1.0.2.jar";

    static final Set<String> QOL_BARRIER_RECIPES = Set.of(
        "data/minecraft/recipe/acacia_planks.json",
        "data/minecraft/recipe/bamboo_planks.json",
        "data/minecraft/recipe/birch_planks.json",
        "data/minecraft/recipe/cherry_planks.json",
        "data/minecraft/recipe/crimson_planks.json",
        "data/minecraft/recipe/dark_oak_planks.json",
        "data/minecraft/recipe/jungle_planks.json",
        "data/minecraft/recipe/mangrove_planks.json",
        "data/minecraft/recipe/oak_planks.json",
        "data/minecraft/recipe/spruce_planks.json",
        "data/minecraft/recipe/warped_planks.json",
        "data/minecraft/recipe/stone_axe.json",
        "data/minecraft/recipe/stone_hoe.json",
        "data/minecraft/recipe/stone_pickaxe.json",
        "data/minecraft/recipe/stone_shovel.json",
        "data/minecraft/recipe/stone_sword.json",
        "data/minecraft/recipe/wooden_axe.json",
        "data/minecraft/recipe/wooden_hoe.json",
        "data/minecraft/recipe/wooden_pickaxe.json",
        "data/minecraft/recipe/wooden_shovel.json",
        "data/minecraft/recipe/wooden_sword.json"
    );

    static final String NEVER_RECIPE_JSON =
        "{\n" +
        "  \"neoforge:conditions\": [\n" +
        "    {\n" +
        "      \"type\": \"neoforge:never\"\n" +
        "    }\n" +
        "  ],\n" +
        "  \"type\": \"minecraft:crafting_shapeless\",\n" +
        "  \"category\": \"misc\",\n" +
        "  \"ingredients\": [],\n" +
        "  \"result\": {\n" +
        "    \"id\": \"minecraft:air\",\n" +
        "    \"count\": 1\n" +
        "  }\n" +
        "}\n";

    static final Pattern MIXIN_COMPAT_PAT = Pattern.compile(
        "(\"compatibilityLevel\"\\s*:\\s*\")(JAVA_(?:8|11|16|17|18|21))(\")"
    );

    static final Pattern MODS_TOML_MIXIN_PAT = Pattern.compile("config\\s*=\\s*\"([^\"]+)\"");

    @FunctionalInterface
    interface ClassPatcher {
        boolean patch(ClassNode cn);
    }

    public static void main(String[] args) {
        try {
            if (args.length < 2) {
                System.err.println("Usage: PatchS50Jar19 <check|apply> <jar1> [jar2 ...]");
                System.exit(2);
            }
            boolean apply = "apply".equals(args[0]);
            if (!apply && !"check".equals(args[0])) {
                throw new IllegalArgumentException("Invalid mode: " + args[0]);
            }
            boolean anyPending = false;
            for (int i = 1; i < args.length; i++) {
                Path jarPath = Path.of(args[i]);
                String jarName = jarPath.getFileName().toString();
                if (!Files.isRegularFile(jarPath)) {
                    throw new IllegalArgumentException("Missing JAR: " + jarPath);
                }
                boolean changed = processJar(jarPath, jarName, apply);
                if (changed) anyPending = true;
                System.out.printf("JAR=%s mode=%s changed=%s%n", jarName, args[0], changed);
            }
            if (!apply && anyPending) {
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
        Map<String, byte[]> dataMap = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(orig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (dataMap.containsKey(nm)) continue;
                entries.add(ze);
                dataMap.put(nm, zis.readAllBytes());
            }
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean anyChanged = false;

        switch (jarName) {
            case QOL_JAR -> {
                // 1. A1-T2: 21 barrier recipe stubs -> neoforge:never
                for (String rec : QOL_BARRIER_RECIPES) {
                    byte[] raw = dataMap.get(rec);
                    if (raw == null) continue;
                    String txt = new String(raw, StandardCharsets.UTF_8);
                    if (txt.contains("minecraft:barrier") || !txt.contains("neoforge:never")) {
                        anyChanged = true;
                        if (apply) {
                            replacements.put(rec, NEVER_RECIPE_JSON.getBytes(StandardCharsets.UTF_8));
                        }
                    }
                }
                // 2. Active mixin configs -> JAVA_25
                anyChanged |= bumpActiveMixins(dataMap, replacements, apply);
                // 3. Bytecode patches
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "com/autovw/advancednetherite/config/Config$Client.class",
                    PatchS50Jar19::patchAdvancedNetheriteClientConfig);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "squeek/appleskin/client/TooltipOverlayHandler.class",
                    PatchS50Jar19::patchAppleSkinTooltipGuard);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "com/illusivesoulworks/charmofundying/client/TotemRenderer.class",
                    PatchS50Jar19::patchCharmTotemGuard);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "ironfurnaces/init/ModSetup.class",
                    PatchS50Jar19::patchIronFurnacesModSetup);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase.class",
                    PatchS50Jar19::patchIronFurnacesHasRecipe);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "de/maxhenkel/easyvillagers/blocks/tileentity/ConverterTileentity.class",
                    PatchS50Jar19::patchEasyVillagersConverter);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "com/serilum/collective_common_neoforge/events/CollectiveEvents.class",
                    PatchS50Jar19::patchCollectiveOnWorldTick);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "de/markusbordihn/easymobfarm/client/renderer/manager/EntityScalingManager.class",
                    PatchS50Jar19::patchEntityScalingManager);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "fr/rakambda/fallingtree/neoforge/common/FallingTreeCommonsImpl.class",
                    PatchS50Jar19::patchFallingTreeCommons);
                // 4. Nested awcapi JiJ (preserved ZIP_STORED)
                byte[] awcBytes = dataMap.get(AWCAPI_JIJ);
                if (awcBytes != null) {
                    byte[] newAwc = processNestedAwcapi(awcBytes, apply);
                    if (newAwc != null) {
                        anyChanged = true;
                        if (apply) {
                            replacements.put(AWCAPI_JIJ, newAwc);
                        }
                    }
                }
            }
            case OPAC_JAR -> {
                anyChanged |= bumpActiveMixins(dataMap, replacements, apply);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "xaero/pac/common/server/player/config/PlayerConfigManager.class",
                    PatchS50Jar19::patchOpacPlayerConfigManager);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "xaero/pac/common/claims/ClaimsManager.class",
                    PatchS50Jar19::patchOpacClaimsManager);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "xaero/pac/common/claims/player/PlayerClaimInfo.class",
                    PatchS50Jar19::patchOpacPlayerClaimInfo);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "xaero/pac/common/server/player/data/ServerPlayerData.class",
                    PatchS50Jar19::patchOpacServerPlayerData);
            }
            case FTB_JAR -> {
                anyChanged |= bumpActiveMixins(dataMap, replacements, apply);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "dev/ftb/mods/ftbxmodcompat/ftbquests/jei/QuestRecipeManagerPlugin.class",
                    PatchS50Jar19::patchFtbQuestRecipePlugin);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "dev/ftb/mods/ftbxmodcompat/ftbquests/jei/FTBQuestsJEIIntegration.class",
                    PatchS50Jar19::patchFtbJeiIntegration);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "dev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/WrappedQuestCache.class",
                    PatchS50Jar19::patchFtbWrappedQuestCache);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "dev/ftb/mods/ftbquests/quest/BaseQuestFile.class",
                    PatchS50Jar19::patchFtbBaseQuestFile);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "dev/ftb/mods/ftbquests/quest/ChapterGroup.class",
                    PatchS50Jar19::patchFtbChapterGroup);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "dev/ftb/mods/ftbquests/quest/task/KillTask.class",
                    PatchS50Jar19::patchFtbKillTask);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "dev/ftb/mods/ftblibrary/icon/EntityIconLoader.class",
                    PatchS50Jar19::patchFtbEntityIconLoader);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "dev/ftb/mods/ftblibrary/client/gui/widget/Panel.class",
                    PatchS50Jar19::patchFtbPanelDraw);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "dev/ftb/mods/ftblibrary/util/TextComponentParser.class",
                    PatchS50Jar19::patchFtbTextComponentParser);
            }
            case ULT_JAR -> {
                anyChanged |= bumpActiveMixins(dataMap, replacements, apply);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "dev/ftb/mods/ftbultimine/client/FTBUltimineClient.class",
                    PatchS50Jar19::patchFtbUltimineOverlay);
            }
            case CMP_JAR -> {
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "com/chaosthedude/explorerscompass/client/ExplorersCompassOverlay.class",
                    cn -> patchCompassOverlayGuard(cn, "com/chaosthedude/explorerscompass/config/ConfigHandler"));
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "com/chaosthedude/naturescompass/client/NaturesCompassOverlay.class",
                    cn -> patchCompassOverlayGuard(cn, "com/chaosthedude/naturescompass/config/ConfigHandler"));
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "com/chaosthedude/explorerscompass/util/StructureUtils.class",
                    cn -> patchCompassXpLevels(cn, "getXpLevelsForStructure",
                        "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/resources/Identifier;)I", 1));
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "com/chaosthedude/naturescompass/util/BiomeUtils.class",
                    cn -> patchCompassXpLevels(cn, "getXpLevelsForBiome",
                        "(Lnet/minecraft/resources/Identifier;)I", 0));
            }
            case AA_JAR -> {
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "hunternif/mc/impl/atlas/structure/StructureHandler.class",
                    PatchS50Jar19::patchAntiqueAtlasStructureHandler);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "hunternif/mc/impl/atlas/core/AtlasData.class",
                    PatchS50Jar19::patchAntiqueAtlasData);
            }
            case JM_JAR -> {
                anyChanged |= bumpActiveMixins(dataMap, replacements, apply);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "journeymap/client/render/Pipelines.class",
                    PatchS50Jar19::patchJourneyMapPipelines);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "journeymap/client/model/block/BlockMD.class",
                    PatchS50Jar19::patchJourneyMapBlockMD);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "journeymap/common/helper/DimensionHelper.class",
                    PatchS50Jar19::patchJourneyMapDimensionHelper);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "journeymap/client/cartography/color/RGB.class",
                    cn -> patchStripFirstHash(cn, "hexToInt", "(Ljava/lang/String;)I"));
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "journeymap/client/ui/theme/Theme.class",
                    cn -> patchStripFirstHash(cn, "getColor", "(Ljava/lang/String;)I"));
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "journeymap/client/render/map/TileGrid.class",
                    PatchS50Jar19::patchJourneyMapTileGrid);
                anyChanged |= patchClass(dataMap, replacements, apply,
                    "journeymap/client/io/FileHandler.class",
                    PatchS50Jar19::patchJourneyMapFileHandler);
            }
            default -> throw new IllegalArgumentException("Unsupported JAR outside JAR-19 slice: " + jarName);
        }

        if (!anyChanged || !apply) return anyChanged;

        byte[] outBytes = writeZipBytes(entries, dataMap, replacements);
        writeAtomicVerified(jarPath, outBytes);
        return true;
    }

    private static byte[] processNestedAwcapi(byte[] jarBytes, boolean apply) throws Exception {
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> dataMap = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(jarBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (dataMap.containsKey(nm)) continue;
                entries.add(ze);
                dataMap.put(nm, zis.readAllBytes());
            }
        }
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean any = false;
        any |= bumpActiveMixins(dataMap, replacements, apply);
        any |= patchClass(dataMap, replacements, apply,
            "com/nyfaria/awcapi/ClimberHelper.class",
            PatchS50Jar19::patchAwcapiClimberHelper);
        any |= patchClass(dataMap, replacements, apply,
            "com/nyfaria/awcapi/entity/movement/AdvancedWalkNodeProcessor.class",
            PatchS50Jar19::patchAwcapiWalkNodeProcessor);
        if (!any) return null;
        if (!apply) return new byte[0];
        return writeZipBytes(entries, dataMap, replacements);
    }

    private static boolean bumpActiveMixins(Map<String, byte[]> dataMap, Map<String, byte[]> replacements, boolean apply) {
        byte[] tomlBytes = dataMap.get("META-INF/neoforge.mods.toml");
        if (tomlBytes == null) return false;
        String toml = new String(tomlBytes, StandardCharsets.UTF_8);
        Matcher m = MODS_TOML_MIXIN_PAT.matcher(toml);
        Set<String> active = new LinkedHashSet<>();
        while (m.find()) {
            active.add(m.group(1));
        }
        boolean any = false;
        for (String cfg : active) {
            byte[] raw = dataMap.get(cfg);
            if (raw == null) continue;
            String txt = new String(raw, StandardCharsets.UTF_8);
            Matcher cm = MIXIN_COMPAT_PAT.matcher(txt);
            if (cm.find()) {
                any = true;
                if (apply) {
                    String updated = cm.replaceAll("$1JAVA_25$3");
                    replacements.put(cfg, updated.getBytes(StandardCharsets.UTF_8));
                }
            }
        }
        return any;
    }

    private static boolean patchClass(
        Map<String, byte[]> dataMap,
        Map<String, byte[]> replacements,
        boolean apply,
        String entryName,
        ClassPatcher fn
    ) throws Exception {
        byte[] raw = dataMap.get(entryName);
        if (raw == null) {
            throw new IllegalStateException("Expected class not found: " + entryName);
        }
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        boolean changed = fn.patch(cn);
        if (!changed) return false;
        if (!apply) return true;

        // Hard invariant: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(entryName, out);
        replacements.put(entryName, out);
        return true;
    }

    private static void verifyClassBytes(String entryName, byte[] out) {
        ClassReader cr = new ClassReader(out);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        int major = cn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Class major > 69 in " + entryName + ": " + major);
        }
        // Binary duplicate (name, desc) check
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + entryName + ": " + f.name + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!methods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + entryName + ": " + m.name + m.desc);
            }
        }
        // CheckClassAdapter + BasicVerifier
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : cn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(cn.name, m);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + entryName + "#" + m.name + m.desc, ex);
            }
        }
    }

    private static boolean isSigEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String up = name.toUpperCase(Locale.ROOT);
        return up.endsWith(".SF") || up.endsWith(".RSA") || up.endsWith(".DSA") || up.endsWith(".EC");
    }

    private static byte[] writeZipBytes(
        List<ZipEntry> entries,
        Map<String, byte[]> dataMap,
        Map<String, byte[]> replacements
    ) throws Exception {
        ByteArrayOutputStream baos = new ByteArrayOutputStream(1 << 20);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry orig : entries) {
                String name = orig.getName();
                if (isSigEntry(name)) continue;
                byte[] data = replacements.getOrDefault(name, dataMap.get(name));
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
        }
        return baos.toByteArray();
    }

    private static void writeAtomicVerified(Path jarPath, byte[] outBytes) throws Exception {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s50tmp");
        Files.write(tmp, outBytes);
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
    }

    // ==================== HELPER UTILITIES ====================

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(owner) && mi.name.equals(name) && mi.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        for (AbstractInsnNode cur = n.getNext(); cur != null; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) return cur;
        }
        return null;
    }

    private static boolean hasMethodCallName(MethodNode mn, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals(name)) return true;
        }
        return false;
    }

    private static void prependSpecIsLoadedGuard(MethodNode mn, String cfgOwner, String specField, int returnOpcode, int constOpcode) {
        InsnList insns = new InsnList();
        LabelNode ok = new LabelNode();
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, cfgOwner, specField, "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, ok));
        if (constOpcode >= 0) {
            insns.add(new InsnNode(constOpcode));
        }
        insns.add(new InsnNode(returnOpcode));
        insns.add(ok);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insert(insns);
    }

    // Generic fast-path for simple 1-arg instance/static Map.computeIfAbsent methods that have NO existing frames
    // Prepends: Object v = map.get(key); if (v != null) return (Ret) v;
    private static boolean prependMapGetFastPath(
        MethodNode mn,
        boolean isStaticMap,
        String mapOwner,
        String mapField,
        String mapDesc,
        boolean mapIsInterface,
        int keyLocal,
        String castType,
        boolean unboxBoolean,
        boolean unboxFloat
    ) {
        // Check if already starts with GETFIELD/GETSTATIC + get
        if (hasMethodCall(mn, mapIsInterface ? "java/util/Map" : mapDesc.substring(1, mapDesc.length() - 1), "get", "(Ljava/lang/Object;)Ljava/lang/Object;")) {
            return false;
        }
        InsnList insns = new InsnList();
        LabelNode miss = new LabelNode();
        if (isStaticMap) {
            insns.add(new FieldInsnNode(Opcodes.GETSTATIC, mapOwner, mapField, mapDesc));
        } else {
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new FieldInsnNode(Opcodes.GETFIELD, mapOwner, mapField, mapDesc));
        }
        insns.add(new VarInsnNode(Opcodes.ALOAD, keyLocal));
        String callOwner = mapIsInterface ? "java/util/Map" : mapDesc.substring(1, mapDesc.length() - 1);
        insns.add(new MethodInsnNode(
            mapIsInterface ? Opcodes.INVOKEINTERFACE : Opcodes.INVOKEVIRTUAL,
            callOwner, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", mapIsInterface
        ));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, castType));
        if (unboxBoolean) {
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            insns.add(new InsnNode(Opcodes.IRETURN));
        } else if (unboxFloat) {
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
            insns.add(new InsnNode(Opcodes.FRETURN));
        } else {
            insns.add(new InsnNode(Opcodes.ARETURN));
        }
        insns.add(miss);
        insns.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Object"}));
        insns.add(new InsnNode(Opcodes.POP));
        mn.instructions.insert(insns);
        return true;
    }

    // ==================== 1. QoL-Bundle-26.4.jar ====================

    private static boolean patchAdvancedNetheriteClientConfig(ClassNode cn) {
        boolean changed = false;
        MethodNode m1 = findMethod(cn, "showTooltips", "()Z");
        if (m1 != null && !hasMethodCall(m1, "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z")) {
            prependSpecIsLoadedGuard(m1, "com/autovw/advancednetherite/config/Config", "CLIENT_SPEC", Opcodes.IRETURN, Opcodes.ICONST_1);
            changed = true;
        }
        MethodNode m2 = findMethod(cn, "matchingDurabilityBars", "()Z");
        if (m2 != null && !hasMethodCall(m2, "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z")) {
            prependSpecIsLoadedGuard(m2, "com/autovw/advancednetherite/config/Config", "CLIENT_SPEC", Opcodes.IRETURN, Opcodes.ICONST_0);
            changed = true;
        }
        return changed;
    }

    private static boolean patchAppleSkinTooltipGuard(ClassNode cn) {
        MethodNode mn = findMethod(cn, "shouldShowTooltip", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;)Z");
        if (mn == null || hasMethodCall(mn, "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z")) return false;
        prependSpecIsLoadedGuard(mn, "squeek/appleskin/ModConfig", "SPEC", Opcodes.IRETURN, Opcodes.ICONST_0);
        return true;
    }

    private static boolean patchCharmTotemGuard(ClassNode cn) {
        MethodNode mn = findMethod(cn, "render",
            "(Lnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;Lnet/minecraft/client/model/EntityModel;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;I)V");
        if (mn == null || hasMethodCall(mn, "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z")) return false;
        prependSpecIsLoadedGuard(mn, "com/illusivesoulworks/charmofundying/CharmOfUndyingConfig", "SERVER_SPEC", Opcodes.RETURN, -1);
        return true;
    }

    private static boolean patchIronFurnacesModSetup(ClassNode cn) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) return false;
        boolean changed = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/HashMap".equals(ti.desc)) {
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
                changed = true;
            } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && "java/util/HashMap".equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)) {
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
                changed = true;
            }
        }
        return changed;
    }

    private static boolean patchIronFurnacesHasRecipe(ClassNode cn) {
        String helperName = "oalgo$s50$tryCachedHasRecipe";
        String helperDesc = "(Lironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase;Lnet/minecraft/world/item/ItemStack;)I";
        MethodNode mn = findMethod(cn, "hasRecipe", "(Lnet/minecraft/world/item/ItemStack;)Z");
        if (mn == null) return false;
        if (findMethod(cn, helperName, helperDesc) != null && hasMethodCall(mn, cn.name, helperName, helperDesc)) {
            return false;
        }
        if (findMethod(cn, helperName, helperDesc) == null) {
            // returns 0 (false), 1 (true), or -1 (cache miss)
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helperName, helperDesc, null, null);
            LabelNode hasLevel = new LabelNode();
            LabelNode chkBlast = new LabelNode();
            LabelNode useDef = new LabelNode();
            LabelNode gotMap = new LabelNode();
            LabelNode miss = new LabelNode();
            Object[] locals0 = {cn.name, "net/minecraft/world/item/ItemStack"};
            Object[] localsMap = {cn.name, "net/minecraft/world/item/ItemStack", "java/util/Map"};

            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hasLevel));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));

            h.instructions.add(hasLevel);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locals0.length, locals0, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "recipeType", "Lnet/minecraft/world/item/crafting/RecipeType;"));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/crafting/RecipeType", "SMOKING", "Lnet/minecraft/world/item/crafting/RecipeType;"));
            h.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, chkBlast));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "ironfurnaces/init/ModSetup", "HAS_RECIPE_SMOKING", "Ljava/util/Map;"));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            h.instructions.add(new JumpInsnNode(Opcodes.GOTO, gotMap));

            h.instructions.add(chkBlast);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locals0.length, locals0, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "recipeType", "Lnet/minecraft/world/item/crafting/RecipeType;"));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/crafting/RecipeType", "BLASTING", "Lnet/minecraft/world/item/crafting/RecipeType;"));
            h.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, useDef));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "ironfurnaces/init/ModSetup", "HAS_RECIPE_BLASTING", "Ljava/util/Map;"));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            h.instructions.add(new JumpInsnNode(Opcodes.GOTO, gotMap));

            h.instructions.add(useDef);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locals0.length, locals0, 0, new Object[0]));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "ironfurnaces/init/ModSetup", "HAS_RECIPE", "Ljava/util/Map;"));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

            h.instructions.add(gotMap);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, localsMap.length, localsMap, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, miss));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));

            h.instructions.add(miss);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, localsMap.length, localsMap, 1, new Object[]{"java/lang/Object"}));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new InsnNode(Opcodes.ICONST_M1));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        if (!hasMethodCall(mn, cn.name, helperName, helperDesc)) {
            InsnList pre = new InsnList();
            LabelNode miss = new LabelNode();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
            pre.add(new InsnNode(Opcodes.DUP));
            pre.add(new JumpInsnNode(Opcodes.IFLT, miss));
            pre.add(new InsnNode(Opcodes.IRETURN));
            pre.add(miss);
            pre.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{Opcodes.INTEGER}));
            pre.add(new InsnNode(Opcodes.POP));
            mn.instructions.insert(pre);
        }
        return true;
    }

    private static boolean patchEasyVillagersConverter(ClassNode cn) {
        String helperName = "oalgo$s50$maybeDirty";
        String helperDesc = "(L" + cn.name + ";)V";
        MethodNode mn = findMethod(cn, "tickServer", "()V");
        if (mn == null) return false;
        if (findMethod(cn, helperName, helperDesc) != null && hasMethodCall(mn, cn.name, helperName, helperDesc)) {
            return false;
        }
        // Locate PUTFIELD timer immediately after LADD, followed by ALOAD 0 + INVOKEVIRTUAL setChanged()V
        MethodInsnNode targetCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InsnNode && n.getOpcode() == Opcodes.LADD) {
                AbstractInsnNode p1 = n.getNext();
                if (p1 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "timer".equals(fi.name)) {
                    AbstractInsnNode p2 = fi.getNext();
                    while (p2 != null && (p2 instanceof LineNumberNode || p2 instanceof LabelNode || p2 instanceof FrameNode)) {
                        p2 = p2.getNext();
                    }
                    if (p2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                        && p2.getNext() instanceof MethodInsnNode mi && "setChanged".equals(mi.name) && "()V".equals(mi.desc)) {
                        targetCall = mi;
                        break;
                    }
                }
            }
        }
        if (targetCall == null) return false;

        if (findMethod(cn, helperName, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helperName, helperDesc, null, null);
            LabelNode doDirty = new LabelNode();
            LabelNode done = new LabelNode();
            Object[] locals = {cn.name};
            // if (te.timer <= 1L || (te.timer % 20L) == 0L) te.setChanged();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "timer", "J"));
            h.instructions.add(new InsnNode(Opcodes.LCONST_1));
            h.instructions.add(new InsnNode(Opcodes.LCMP));
            h.instructions.add(new JumpInsnNode(Opcodes.IFLE, doDirty));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "timer", "J"));
            h.instructions.add(new LdcInsnNode(20L));
            h.instructions.add(new InsnNode(Opcodes.LREM));
            h.instructions.add(new InsnNode(Opcodes.LCONST_0));
            h.instructions.add(new InsnNode(Opcodes.LCMP));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, done));
            h.instructions.add(doDirty);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setChanged", "()V", false));
            h.instructions.add(done);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }
        mn.instructions.set(targetCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        return true;
    }

    private static boolean patchCollectiveOnWorldTick(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onWorldTick", "(Lnet/minecraft/server/level/ServerLevel;)V");
        if (mn == null) return false;
        if (hasMethodCall(mn, "java/util/WeakHashMap", "isEmpty", "()Z")) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode done = new LabelNode();
        LabelNode noRide = new LabelNode();
        Object[] loc0 = {"net/minecraft/server/level/ServerLevel"};
        Object[] loc1 = {"net/minecraft/server/level/ServerLevel", "java/util/List"};
        Object[] loc3 = {"net/minecraft/server/level/ServerLevel", "java/util/List", "net/minecraft/world/entity/Entity", "java/util/WeakHashMap"};

        // PlayerPlacedBlocksFeature.onWorldTick(level);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "com/serilum/collective_common_neoforge/features/PlayerPlacedBlocksFeature",
            "onWorldTick", "(Lnet/minecraft/server/level/ServerLevel;)V", false));
        // if (entitiesToSpawn.isEmpty()) return;
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "entitiesToSpawn", "Ljava/util/WeakHashMap;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/WeakHashMap", "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, done));
        // List list = (List) entitiesToSpawn.get(level);
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "entitiesToSpawn", "Ljava/util/WeakHashMap;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/WeakHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, done));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, done));
        // Entity entity = (Entity) list.getFirst();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "getFirst", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // level.addFreshEntityWithPassengers(entity);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "addFreshEntityWithPassengers", "(Lnet/minecraft/world/entity/Entity;)V", false));
        // WeakHashMap rideMap = (WeakHashMap) entitiesToRide.get(level);
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "entitiesToRide", "Ljava/util/WeakHashMap;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/WeakHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/WeakHashMap"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, noRide));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/WeakHashMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        LabelNode nullRider = new LabelNode();
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, nullRider));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "startRiding", "(Lnet/minecraft/world/entity/Entity;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, noRide));
        mn.instructions.add(nullRider);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, loc3.length, loc3, 1, new Object[]{"net/minecraft/world/entity/Entity"}));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(noRide);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, loc1.length, loc1, 0, new Object[0]));
        // list.removeFirst();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "removeFirst", "()Ljava/lang/Object;", true));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(done);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, loc0.length, loc0, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    private static boolean patchEntityScalingManager(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getEntityScale", "(Lnet/minecraft/world/entity/Entity;)F");
        if (mn == null || hasMethodCall(mn, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;")) return false;
        InsnList insns = new InsnList();
        LabelNode miss = new LabelNode();
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "entityScaleCache", "Ljava/util/Map;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Float"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
        insns.add(new InsnNode(Opcodes.FRETURN));
        insns.add(miss);
        insns.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Object"}));
        insns.add(new InsnNode(Opcodes.POP));
        mn.instructions.insert(insns);
        return true;
    }

    private static boolean patchFallingTreeCommons(ClassNode cn) {
        boolean changed = false;
        String[][] targets = {
            {"isLeafBlock", "isLeafBlockCache"},
            {"isLogBlock", "isLogBlockCache"},
            {"isNetherWartOrShroomlight", "isWartBlockCache"},
        };
        for (String[] t : targets) {
            MethodNode mn = findMethod(cn, t[0], "(Lfr/rakambda/fallingtree/common/wrapper/IBlock;)Z");
            if (mn != null) {
                changed |= prependMapGetFastPath(mn, false, cn.name, t[1], "Ljava/util/Map;", true, 1, "java/lang/Boolean", true, false);
            }
        }
        return changed;
    }

    // ==================== 1b. Nested awcapi JiJ ====================

    private static boolean patchAwcapiClimberHelper(ClassNode cn) {
        String fMove = "oalgo$s50$moveField";
        String fLook = "oalgo$s50$lookField";
        String fJump = "oalgo$s50$jumpField";
        String helper = "oalgo$s50$getMobField";
        String helperDesc = "(I)Ljava/lang/reflect/Field;";
        MethodNode mn = findMethod(cn, "initClimber", "(Lnet/minecraft/world/entity/Mob;)V");
        if (mn == null) return false;
        if (hasField(cn, fMove) && hasMethodCall(mn, cn.name, helper, helperDesc)) return false;

        if (!hasField(cn, fMove)) cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, fMove, "Ljava/lang/reflect/Field;", null, null));
        if (!hasField(cn, fLook)) cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, fLook, "Ljava/lang/reflect/Field;", null, null));
        if (!hasField(cn, fJump)) cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, fJump, "Ljava/lang/reflect/Field;", null, null));

        if (findMethod(cn, helper, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, helperDesc, null, new String[]{"java/lang/NoSuchFieldException"});
            LabelNode c1 = new LabelNode();
            LabelNode c2 = new LabelNode();
            LabelNode hit0 = new LabelNode();
            LabelNode hit1 = new LabelNode();
            LabelNode hit2 = new LabelNode();
            Object[] loc0 = {Opcodes.INTEGER};

            // idx == 0 -> moveControl
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, c1));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fMove, "Ljava/lang/reflect/Field;"));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hit0));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new LdcInsnNode(Type.getObjectType("net/minecraft/world/entity/Mob")));
            h.instructions.add(new LdcInsnNode("moveControl"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fMove, "Ljava/lang/reflect/Field;"));
            h.instructions.add(hit0);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, loc0.length, loc0, 1, new Object[]{"java/lang/reflect/Field"}));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));

            // idx == 1 -> lookControl
            h.instructions.add(c1);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, loc0.length, loc0, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, c2));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fLook, "Ljava/lang/reflect/Field;"));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hit1));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new LdcInsnNode(Type.getObjectType("net/minecraft/world/entity/Mob")));
            h.instructions.add(new LdcInsnNode("lookControl"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fLook, "Ljava/lang/reflect/Field;"));
            h.instructions.add(hit1);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, loc0.length, loc0, 1, new Object[]{"java/lang/reflect/Field"}));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));

            // else -> jumpControl
            h.instructions.add(c2);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, loc0.length, loc0, 0, new Object[0]));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fJump, "Ljava/lang/reflect/Field;"));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hit2));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new LdcInsnNode(Type.getObjectType("net/minecraft/world/entity/Mob")));
            h.instructions.add(new LdcInsnNode("jumpControl"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fJump, "Ljava/lang/reflect/Field;"));
            h.instructions.add(hit2);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, loc0.length, loc0, 1, new Object[]{"java/lang/reflect/Field"}));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Rewrite initClimber cleanly using oalgo$s50$getMobField(0/1/2)
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchLbl = new LabelNode();
        LabelNode afterTry = new LabelNode();
        LabelNode ret = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchLbl, "java/lang/ReflectiveOperationException"));
        Object[] loc0 = {"net/minecraft/world/entity/Mob"};

        mn.instructions.add(tryStart);
        // moveControl
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, helperDesc, false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/nyfaria/awcapi/entity/movement/ClimberMoveController"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/nyfaria/awcapi/entity/movement/ClimberMoveController", "<init>", "(Lnet/minecraft/world/entity/Mob;)V", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "set", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
        // lookControl
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, helperDesc, false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/nyfaria/awcapi/entity/movement/ClimberLookController"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/nyfaria/awcapi/entity/movement/ClimberLookController", "<init>", "(Lnet/minecraft/world/entity/Mob;)V", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "set", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
        // jumpControl
        mn.instructions.add(new InsnNode(Opcodes.ICONST_2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, helperDesc, false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/nyfaria/awcapi/entity/movement/ClimberJumpController"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/nyfaria/awcapi/entity/movement/ClimberJumpController", "<init>", "(Lnet/minecraft/world/entity/Mob;)V", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "set", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
        mn.instructions.add(tryEnd);
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, afterTry));

        mn.instructions.add(catchLbl);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, loc0.length, loc0, 1, new Object[]{"java/lang/ReflectiveOperationException"}));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/RuntimeException"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/RuntimeException", "<init>", "(Ljava/lang/Throwable;)V", false));
        mn.instructions.add(new InsnNode(Opcodes.ATHROW));

        mn.instructions.add(afterTry);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, loc0.length, loc0, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/ai/attributes/Attributes", "STEP_HEIGHT", "Lnet/minecraft/core/Holder;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "getAttribute", "(Lnet/minecraft/core/Holder;)Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new LdcInsnNode(0.1D));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance", "setBaseValue", "(D)V", false));
        mn.instructions.add(ret);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, loc0.length, loc0, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    private static boolean patchAwcapiWalkNodeProcessor(ClassNode cn) {
        boolean changed = false;
        // 1. checkAabbCollision(AABB)Z: fast-path containsKey + getBoolean
        MethodNode m1 = findMethod(cn, "checkAabbCollision", "(Lnet/minecraft/world/phys/AABB;)Z");
        if (m1 != null && !hasMethodCall(m1, "it/unimi/dsi/fastutil/objects/Object2BooleanMap", "containsKey", "(Ljava/lang/Object;)Z")) {
            InsnList pre = new InsnList();
            LabelNode miss = new LabelNode();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "aabbCollisionCache", "Lit/unimi/dsi/fastutil/objects/Object2BooleanMap;"));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
            pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Object2BooleanMap", "containsKey", "(Ljava/lang/Object;)Z", true));
            pre.add(new JumpInsnNode(Opcodes.IFEQ, miss));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "aabbCollisionCache", "Lit/unimi/dsi/fastutil/objects/Object2BooleanMap;"));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
            pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Object2BooleanMap", "getBoolean", "(Ljava/lang/Object;)Z", true));
            pre.add(new InsnNode(Opcodes.IRETURN));
            pre.add(miss);
            pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m1.instructions.insert(pre);
            changed = true;
        }
        // 2. openPoint(IIIJZ)DirectionalPathPoint: direct get/put without 5-arg capturing lambda!
        MethodNode m2 = findMethod(cn, "openPoint", "(IIIJZ)Lcom/nyfaria/awcapi/entity/movement/DirectionalPathPoint;");
        if (m2 != null && !hasMethodCall(m2, "it/unimi/dsi/fastutil/ints/Int2ObjectMap", "get", "(I)Ljava/lang/Object;")) {
            m2.instructions.clear();
            m2.tryCatchBlocks.clear();
            m2.localVariables = null;
            LabelNode haveNode = new LabelNode();
            LabelNode retNode = new LabelNode();
            Object[] loc = {cn.name, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/level/pathfinder/Node"};
            // int hash = Node.createHash(x, y, z);
            m2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m2.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/pathfinder/Node", "createHash", "(III)I", false));
            m2.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
            // Node n = (Node) this.nodes.get(hash);
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "nodes", "Lit/unimi/dsi/fastutil/ints/Int2ObjectMap;"));
            m2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
            m2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/ints/Int2ObjectMap", "get", "(I)Ljava/lang/Object;", true));
            m2.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/pathfinder/Node"));
            m2.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            m2.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, haveNode));
            // n = new DirectionalPathPoint(x, y, z, pathingMalus, isTarget); this.nodes.put(hash, n);
            m2.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/nyfaria/awcapi/entity/movement/DirectionalPathPoint"));
            m2.instructions.add(new InsnNode(Opcodes.DUP));
            m2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m2.instructions.add(new VarInsnNode(Opcodes.LLOAD, 4));
            m2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
            m2.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/nyfaria/awcapi/entity/movement/DirectionalPathPoint", "<init>", "(IIIJZ)V", false));
            m2.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "nodes", "Lit/unimi/dsi/fastutil/ints/Int2ObjectMap;"));
            m2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            m2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/ints/Int2ObjectMap", "put", "(ILjava/lang/Object;)Ljava/lang/Object;", true));
            m2.instructions.add(new InsnNode(Opcodes.POP));
            m2.instructions.add(new JumpInsnNode(Opcodes.GOTO, retNode));

            m2.instructions.add(haveNode);
            m2.instructions.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            m2.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "com/nyfaria/awcapi/entity/movement/DirectionalPathPoint"));
            m2.instructions.add(new JumpInsnNode(Opcodes.IFNE, retNode));
            m2.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/nyfaria/awcapi/entity/movement/DirectionalPathPoint"));
            m2.instructions.add(new InsnNode(Opcodes.DUP));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            m2.instructions.add(new VarInsnNode(Opcodes.LLOAD, 4));
            m2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
            m2.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/nyfaria/awcapi/entity/movement/DirectionalPathPoint", "<init>", "(Lnet/minecraft/world/level/pathfinder/Node;JZ)V", false));
            m2.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "nodes", "Lit/unimi/dsi/fastutil/ints/Int2ObjectMap;"));
            m2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            m2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/ints/Int2ObjectMap", "put", "(ILjava/lang/Object;)Ljava/lang/Object;", true));
            m2.instructions.add(new InsnNode(Opcodes.POP));

            m2.instructions.add(retNode);
            m2.instructions.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            m2.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/nyfaria/awcapi/entity/movement/DirectionalPathPoint"));
            m2.instructions.add(new InsnNode(Opcodes.ARETURN));
            changed = true;
        }
        // 3. getDirectionalPathNodeTypeCached(Mob, III)J: fast-path containsKey + get
        MethodNode m3 = findMethod(cn, "getDirectionalPathNodeTypeCached", "(Lnet/minecraft/world/entity/Mob;III)J");
        if (m3 != null && !hasMethodCall(m3, "it/unimi/dsi/fastutil/longs/Long2LongMap", "containsKey", "(J)Z")) {
            InsnList pre = new InsnList();
            LabelNode miss = new LabelNode();
            // long k = BlockPos.asLong(x, y, z); if (pathNodeTypeCache.containsKey(k)) return pathNodeTypeCache.get(k);
            pre.add(new VarInsnNode(Opcodes.ILOAD, 2));
            pre.add(new VarInsnNode(Opcodes.ILOAD, 3));
            pre.add(new VarInsnNode(Opcodes.ILOAD, 4));
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos", "asLong", "(III)J", false));
            pre.add(new VarInsnNode(Opcodes.LSTORE, 5));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pathNodeTypeCache", "Lit/unimi/dsi/fastutil/longs/Long2LongMap;"));
            pre.add(new VarInsnNode(Opcodes.LLOAD, 5));
            pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2LongMap", "containsKey", "(J)Z", true));
            pre.add(new JumpInsnNode(Opcodes.IFEQ, miss));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pathNodeTypeCache", "Lit/unimi/dsi/fastutil/longs/Long2LongMap;"));
            pre.add(new VarInsnNode(Opcodes.LLOAD, 5));
            pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2LongMap", "get", "(J)J", true));
            pre.add(new InsnNode(Opcodes.LRETURN));
            pre.add(miss);
            pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m3.instructions.insert(pre);
            changed = true;
        }
        // 4. getRawPathNodeTypeCached(Long2ObjectMap, PathfindingContext, MutableBlockPos)PathType
        MethodNode m4 = findMethod(cn, "getRawPathNodeTypeCached",
            "(Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;Lnet/minecraft/world/level/pathfinder/PathfindingContext;Lnet/minecraft/core/BlockPos$MutableBlockPos;)Lnet/minecraft/world/level/pathfinder/PathType;");
        if (m4 != null && !hasMethodCall(m4, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "get", "(J)Ljava/lang/Object;")) {
            InsnList pre = new InsnList();
            LabelNode miss = new LabelNode();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
            pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "getX", "()I", false));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
            pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "getY", "()I", false));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
            pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "getZ", "()I", false));
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos", "asLong", "(III)J", false));
            pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "get", "(J)Ljava/lang/Object;", true));
            pre.add(new InsnNode(Opcodes.DUP));
            pre.add(new JumpInsnNode(Opcodes.IFNULL, miss));
            pre.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/pathfinder/PathType"));
            pre.add(new InsnNode(Opcodes.ARETURN));
            pre.add(miss);
            pre.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Object"}));
            pre.add(new InsnNode(Opcodes.POP));
            m4.instructions.insert(pre);
            changed = true;
        }
        return changed;
    }

    // ==================== 2. open-parties-and-claims ====================

    private static boolean patchOpacPlayerConfigManager(ClassNode cn) {
        String helper = "oalgo$s50$getOrCreateConfig";
        String helperDesc = "(Ljava/util/UUID;)Lxaero/pac/common/server/player/config/PlayerConfig;";
        MethodNode mn = findMethod(cn, "getConfig", "(Ljava/util/UUID;)Lxaero/pac/common/server/player/config/PlayerConfig;");
        if (mn == null) return false;
        if (findMethod(cn, helper, helperDesc) != null && hasMethodCall(mn, cn.name, helper, helperDesc)) return false;

        // Find the InvokeDynamic + computeIfAbsent in getConfig
        InvokeDynamicInsnNode indy = null;
        MethodInsnNode cia = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "computeIfAbsent".equals(mi.name) && "java/util/Map".equals(mi.owner)) {
                if (mi.getPrevious() instanceof InvokeDynamicInsnNode id) {
                    indy = id;
                    cia = mi;
                    break;
                }
            }
        }
        if (indy == null || cia == null) return false;
        // Pattern: ALOAD 0; GETFIELD configs; ALOAD 1; ALOAD 0; INDY; computeIfAbsent; CHECKCAST PlayerConfig
        AbstractInsnNode aloadThis2 = indy.getPrevious();
        AbstractInsnNode aloadId = aloadThis2.getPrevious();
        AbstractInsnNode getConfigs = aloadId.getPrevious();
        AbstractInsnNode aloadThis1 = getConfigs.getPrevious();
        AbstractInsnNode checkCast = cia.getNext();
        if (!(aloadThis1 instanceof VarInsnNode && getConfigs instanceof FieldInsnNode && checkCast instanceof TypeInsnNode)) {
            return false;
        }

        if (findMethod(cn, helper, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, helper, helperDesc, null, null);
            LabelNode miss = new LabelNode();
            Object[] loc = {cn.name, "java/util/UUID"};
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "configs", "Ljava/util/Map;"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, miss));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "xaero/pac/common/server/player/config/PlayerConfig"));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(miss);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 1, new Object[]{"java/lang/Object"}));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "configs", "Ljava/util/Map;"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(indy.clone(Collections.emptyMap()));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "computeIfAbsent", "(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;", true));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "xaero/pac/common/server/player/config/PlayerConfig"));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Replace [aloadThis1..checkCast] with ALOAD 0; ALOAD 1; INVOKESPECIAL helper (zero new frames in getConfig!)
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, helper, helperDesc, false));
        mn.instructions.insertBefore(aloadThis1, rep);
        mn.instructions.remove(aloadThis1);
        mn.instructions.remove(getConfigs);
        mn.instructions.remove(aloadId);
        mn.instructions.remove(aloadThis2);
        mn.instructions.remove(indy);
        mn.instructions.remove(cia);
        mn.instructions.remove(checkCast);
        return true;
    }

    private static boolean patchOpacClaimsManager(ClassNode cn) {
        MethodNode mn = findMethod(cn, "ensureDimension", "(Lnet/minecraft/resources/Identifier;)Lxaero/pac/common/claims/DimensionClaimsManager;");
        if (mn == null) return false;
        return prependMapGetFastPath(mn, false, cn.name, "dimensions", "Ljava/util/Map;", true, 1,
            "xaero/pac/common/claims/DimensionClaimsManager", false, false);
    }

    private static boolean patchOpacPlayerClaimInfo(ClassNode cn) {
        MethodNode mn = findMethod(cn, "ensureDimension", "(Lnet/minecraft/resources/Identifier;)Lxaero/pac/common/claims/player/PlayerDimensionClaims;");
        if (mn == null) return false;
        return prependMapGetFastPath(mn, false, cn.name, "claims", "Ljava/util/Map;", true, 1,
            "xaero/pac/common/claims/player/PlayerDimensionClaims", false, false);
    }

    private static boolean patchOpacServerPlayerData(ClassNode cn) {
        String helper = "oalgo$s50$getPermUpdateData";
        String helperDesc = "(Lxaero/pac/common/server/player/config/api/PlayerConfigType;)Lxaero/pac/common/server/player/data/config/PlayerConfigPermissionUpdateData;";
        MethodNode mn = findMethod(cn, "getPlayerConfigPermissionUpdateData", helperDesc);
        if (mn == null) return false;
        if (findMethod(cn, helper, helperDesc) != null && hasMethodCall(mn, cn.name, helper, helperDesc)) return false;

        InvokeDynamicInsnNode indy = null;
        MethodInsnNode cia = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "computeIfAbsent".equals(mi.name) && "java/util/Map".equals(mi.owner)) {
                if (mi.getPrevious() instanceof InvokeDynamicInsnNode id) {
                    indy = id;
                    cia = mi;
                    break;
                }
            }
        }
        if (indy == null || cia == null) return false;
        AbstractInsnNode aloadThis2 = indy.getPrevious();
        AbstractInsnNode aloadKey = aloadThis2.getPrevious();
        AbstractInsnNode getMap = aloadKey.getPrevious();
        AbstractInsnNode aloadThis1 = getMap.getPrevious();
        AbstractInsnNode checkCast = cia.getNext();
        if (!(aloadThis1 instanceof VarInsnNode && getMap instanceof FieldInsnNode && checkCast instanceof TypeInsnNode)) return false;

        if (findMethod(cn, helper, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, helper, helperDesc, null, null);
            LabelNode miss = new LabelNode();
            Object[] loc = {cn.name, "xaero/pac/common/server/player/config/api/PlayerConfigType"};
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "playerConfigPermissionUpdateData", "Ljava/util/Map;"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, miss));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "xaero/pac/common/server/player/data/config/PlayerConfigPermissionUpdateData"));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(miss);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 1, new Object[]{"java/lang/Object"}));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "playerConfigPermissionUpdateData", "Ljava/util/Map;"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(indy.clone(Collections.emptyMap()));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "computeIfAbsent", "(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;", true));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "xaero/pac/common/server/player/data/config/PlayerConfigPermissionUpdateData"));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, helper, helperDesc, false));
        mn.instructions.insertBefore(aloadThis1, rep);
        mn.instructions.remove(aloadThis1);
        mn.instructions.remove(getMap);
        mn.instructions.remove(aloadKey);
        mn.instructions.remove(aloadThis2);
        mn.instructions.remove(indy);
        mn.instructions.remove(cia);
        mn.instructions.remove(checkCast);
        return true;
    }

    // ==================== 3. FTB-Suite-26.4.jar ====================

    private static boolean patchFtbQuestRecipePlugin(ClassNode cn) {
        String prewarm = "oalgo$s50$prewarm";
        if (findMethod(cn, prewarm, "()V") != null) return false;
        // public void oalgo$s50$prewarm() {
        //   try {
        //     if (ClientQuestFile.exists()) {
        //       TeamData td = ClientQuestFile.getInstance().selfTeamData;
        //       if (td != null && td != TeamData.NONE) this.cache.getCachedItems();
        //     }
        //   } catch (Throwable ignored) {}
        // }
        MethodNode h = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC, prewarm, "()V", null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchLbl = new LabelNode();
        LabelNode ret = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchLbl, "java/lang/Throwable"));
        Object[] loc = {cn.name};

        h.instructions.add(tryStart);
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/ftb/mods/ftbquests/client/ClientQuestFile", "exists", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, tryEnd));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/ftb/mods/ftbquests/client/ClientQuestFile", "getInstance", "()Ldev/ftb/mods/ftbquests/client/ClientQuestFile;", false));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "dev/ftb/mods/ftbquests/client/ClientQuestFile", "selfTeamData", "Ldev/ftb/mods/ftbquests/quest/TeamData;"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, tryEnd));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/ftb/mods/ftbquests/quest/TeamData", "NONE", "Ldev/ftb/mods/ftbquests/quest/TeamData;"));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, tryEnd));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cache", "Ldev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/WrappedQuestCache;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/WrappedQuestCache", "getCachedItems", "()Ljava/util/List;", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(tryEnd);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, ret));

        h.instructions.add(catchLbl);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 1, new Object[]{"java/lang/Throwable"}));
        h.instructions.add(new InsnNode(Opcodes.POP));

        h.instructions.add(ret);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return true;
    }

    private static boolean patchFtbJeiIntegration(ClassNode cn) {
        MethodNode mn = findMethod(cn, "registerAdvanced", "(Lmezz/jei/api/registration/IAdvancedRegistration;)V");
        if (mn == null) return false;
        if (hasMethodCall(mn, "dev/ftb/mods/ftbxmodcompat/ftbquests/jei/QuestRecipeManagerPlugin", "oalgo$s50$prewarm", "()V")) {
            return false;
        }
        // Insert QuestRecipeManagerPlugin.INSTANCE.oalgo$s50$prewarm(); right after addRecipeManagerPlugin(QuestRecipeManagerPlugin.INSTANCE)
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && "dev/ftb/mods/ftbxmodcompat/ftbquests/jei/QuestRecipeManagerPlugin".equals(fi.owner)
                && "INSTANCE".equals(fi.name)
                && fi.getNext() instanceof MethodInsnNode mi && "addRecipeManagerPlugin".equals(mi.name)) {
                InsnList add = new InsnList();
                add.add(new FieldInsnNode(Opcodes.GETSTATIC,
                    "dev/ftb/mods/ftbxmodcompat/ftbquests/jei/QuestRecipeManagerPlugin",
                    "INSTANCE",
                    "Ldev/ftb/mods/ftbxmodcompat/ftbquests/jei/QuestRecipeManagerPlugin;"));
                add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "dev/ftb/mods/ftbxmodcompat/ftbquests/jei/QuestRecipeManagerPlugin",
                    "oalgo$s50$prewarm", "()V", false));
                mn.instructions.insert(mi, add);
                return true;
            }
        }
        return false;
    }

    private static boolean patchFtbWrappedQuestCache(ClassNode cn) {
        String helper = "oalgo$s50$filterRewards";
        String helperDesc = "(Ljava/util/Collection;)Ljava/util/List;";
        MethodNode mn = findMethod(cn, "lambda$rebuildWrappedQuestCache$0",
            "(Ldev/ftb/mods/ftbquests/client/ClientQuestFile;Ldev/ftb/mods/ftbquests/quest/Quest;)V");
        if (mn == null) return false;
        if (findMethod(cn, helper, helperDesc) != null && hasMethodCall(mn, cn.name, helper, helperDesc)) return false;

        // Replace: INVOKEINTERFACE Collection.stream; INDY test(lambda$rebuildWrappedQuestCache$1); filter; toList
        MethodInsnNode streamCall = null;
        AbstractInsnNode indyNode = null;
        AbstractInsnNode filterNode = null;
        MethodInsnNode toListCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Collection".equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode a1 = nextReal(mi);
                AbstractInsnNode a2 = nextReal(a1);
                AbstractInsnNode a3 = nextReal(a2);
                if (a1 instanceof InvokeDynamicInsnNode
                    && a2 instanceof MethodInsnNode m2 && "filter".equals(m2.name)
                    && a3 instanceof MethodInsnNode m3 && "toList".equals(m3.name)) {
                    streamCall = mi;
                    indyNode = a1;
                    filterNode = a2;
                    toListCall = m3;
                    break;
                }
            }
        }
        if (streamCall == null || toListCall == null) return false;

        if (findMethod(cn, helper, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, helperDesc, null, null);
            LabelNode loop = new LabelNode();
            LabelNode next = new LabelNode();
            LabelNode end = new LabelNode();
            LabelNode retEmpty = new LabelNode();
            Object[] locIter = {"java/util/Collection", "java/util/ArrayList", "java/util/Iterator"};
            // ArrayList out = null; Iterator it = col.iterator(); while (it.hasNext()) { Reward r = ...; if (lambda$rebuildWrappedQuestCache$1(r)) { if (out == null) out = new ArrayList(col.size()); out.add(r); } } return out == null ? List.of() : out;
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            h.instructions.add(loop);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locIter.length, locIter, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, end));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/ftb/mods/ftbquests/quest/reward/Reward"));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$rebuildWrappedQuestCache$1",
                "(Ldev/ftb/mods/ftbquests/quest/reward/Reward;)Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, next));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            LabelNode haveList = new LabelNode();
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, haveList));
            h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.instructions.add(haveList);
            Object[] locR = {"java/util/Collection", "java/util/ArrayList", "java/util/Iterator", "dev/ftb/mods/ftbquests/quest/reward/Reward"};
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locR.length, locR, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(next);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locIter.length, locIter, 0, new Object[0]));
            h.instructions.add(new JumpInsnNode(Opcodes.GOTO, loop));

            h.instructions.add(end);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locIter.length, locIter, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retEmpty));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));

            h.instructions.add(retEmpty);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locIter.length, locIter, 0, new Object[0]));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        mn.instructions.set(streamCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, helperDesc, false));
        mn.instructions.remove(indyNode);
        mn.instructions.remove(filterNode);
        mn.instructions.remove(toListCall);
        return true;
    }

    private static boolean patchFtbBaseQuestFile(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getOrCreateTeamData", "(Ljava/util/UUID;)Ldev/ftb/mods/ftbquests/quest/TeamData;");
        if (mn == null) return false;
        return prependMapGetFastPath(mn, false, cn.name, "teamDataMap", "Ljava/util/Map;", true, 1,
            "dev/ftb/mods/ftbquests/quest/TeamData", false, false);
    }

    private static boolean patchFtbChapterGroup(ClassNode cn) {
        MethodNode mn = findMethod(cn, "hasUnclaimedRewardsRaw", "(Ldev/ftb/mods/ftbquests/quest/TeamData;Ljava/util/UUID;)Z");
        if (mn == null) return false;
        if (!hasMethodCall(mn, "java/util/List", "stream", "()Ljava/util/stream/Stream;")) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode end = new LabelNode();
        Object[] loc = {cn.name, "dev/ftb/mods/ftbquests/quest/TeamData", "java/util/UUID", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chapters", "Ljava/util/List;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
        mn.instructions.add(loop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, end));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/ftb/mods/ftbquests/quest/Chapter"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$hasUnclaimedRewardsRaw$0",
            "(Ldev/ftb/mods/ftbquests/quest/TeamData;Ljava/util/UUID;Ldev/ftb/mods/ftbquests/quest/Chapter;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, next));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.add(next);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
        mn.instructions.add(new IincInsnNode(4, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, loop));
        mn.instructions.add(end);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    private static boolean patchFtbKillTask(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getIconForEntityType", "(Lnet/minecraft/resources/Identifier;)Ldev/ftb/mods/ftblibrary/icon/Icon;");
        if (mn == null) return false;
        return prependMapGetFastPath(mn, true, cn.name, "entityIcons", "Ljava/util/Map;", true, 0,
            "dev/ftb/mods/ftblibrary/icon/Icon", false, false);
    }

    private static boolean patchFtbEntityIconLoader(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getOrCreateIcon",
            "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/resources/Identifier;Ldev/ftb/mods/ftblibrary/icon/EntityIconLoader$EntityIconSettings;)Ldev/ftb/mods/ftblibrary/icon/Icon;");
        if (mn == null || hasMethodCall(mn, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;")) return false;
        // Map inner = (Map) ICON_CACHE.get(type); if (inner != null) { Icon ic = (Icon) inner.get(id); if (ic != null) return ic; }
        InsnList pre = new InsnList();
        LabelNode miss = new LabelNode();
        LabelNode popMiss = new LabelNode();
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "ICON_CACHE", "Ljava/util/Map;"));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        pre.add(new InsnNode(Opcodes.DUP));
        pre.add(new JumpInsnNode(Opcodes.IFNULL, popMiss));
        pre.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        pre.add(new InsnNode(Opcodes.DUP));
        pre.add(new JumpInsnNode(Opcodes.IFNULL, popMiss));
        pre.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/ftb/mods/ftblibrary/icon/Icon"));
        pre.add(new InsnNode(Opcodes.ARETURN));
        pre.add(popMiss);
        pre.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Object"}));
        pre.add(new InsnNode(Opcodes.POP));
        pre.add(miss);
        pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insert(pre);
        return true;
    }

    private static boolean patchFtbPanelDraw(ClassNode cn) {
        String desc = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Ldev/ftb/mods/ftblibrary/client/gui/theme/Theme;IIII)V";
        MethodNode mn = findMethod(cn, "lambda$draw$0", desc);
        if (mn == null || !hasMethodCall(mn, "java/util/List", "stream", "()Ljava/util/stream/Stream;")) return false;
        // Zero-alloc 2-pass indexed loop:
        // int ox = x + this.offsetX, oy = y + this.offsetY;
        // Pass 1: draw widgets with shouldDraw() && getDrawLayer() == BACKGROUND
        // drawOffsetBackground(graphics, theme, ox, oy, w, h)
        // Pass 2: draw widgets with shouldDraw() && getDrawLayer() == FOREGROUND
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode loop1 = new LabelNode();
        LabelNode next1 = new LabelNode();
        LabelNode after1 = new LabelNode();
        LabelNode loop2 = new LabelNode();
        LabelNode next2 = new LabelNode();
        LabelNode end = new LabelNode();

        // locals: 0=this, 1=graphics, 2=theme, 3=x, 4=y, 5=w, 6=h, 7=ox, 8=oy, 9=widgets, 10=i, 11=n, 12=widget
        Object[] locLoop = {
            cn.name,
            "net/minecraft/client/gui/GuiGraphicsExtractor",
            "dev/ftb/mods/ftblibrary/client/gui/theme/Theme",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        };

        // ox = x + offsetX; oy = y + offsetY;
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "offsetX", "I"));
        mn.instructions.add(new InsnNode(Opcodes.IADD));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));

        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "offsetY", "I"));
        mn.instructions.add(new InsnNode(Opcodes.IADD));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 8));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "widgets", "Ljava/util/List;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 11));

        // Pass 1: BACKGROUND
        mn.instructions.add(loop1);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, locLoop.length, locLoop, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, after1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/ftb/mods/ftblibrary/client/gui/widget/Widget"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 12));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ftb/mods/ftblibrary/client/gui/widget/Widget", "shouldDraw", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, next1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ftb/mods/ftblibrary/client/gui/widget/Widget", "getDrawLayer", "()Ldev/ftb/mods/ftblibrary/client/gui/widget/Widget$DrawLayer;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/ftb/mods/ftblibrary/client/gui/widget/Widget$DrawLayer", "BACKGROUND", "Ldev/ftb/mods/ftblibrary/client/gui/widget/Widget$DrawLayer;"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, next1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "drawWidget",
            "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Ldev/ftb/mods/ftblibrary/client/gui/theme/Theme;Ldev/ftb/mods/ftblibrary/client/gui/widget/Widget;IIII)V", false));
        mn.instructions.add(next1);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, locLoop.length, locLoop, 0, new Object[0]));
        mn.instructions.add(new IincInsnNode(10, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, loop1));

        // drawOffsetBackground(graphics, theme, ox, oy, w, h)
        mn.instructions.add(after1);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, locLoop.length, locLoop, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "drawOffsetBackground", desc, false));

        // Recompute ox/oy in case drawOffsetBackground adjusted offsets, and re-read size
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "offsetX", "I"));
        mn.instructions.add(new InsnNode(Opcodes.IADD));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "offsetY", "I"));
        mn.instructions.add(new InsnNode(Opcodes.IADD));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 8));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 11));

        // Pass 2: FOREGROUND
        mn.instructions.add(loop2);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, locLoop.length, locLoop, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, end));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/ftb/mods/ftblibrary/client/gui/widget/Widget"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 12));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ftb/mods/ftblibrary/client/gui/widget/Widget", "shouldDraw", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, next2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ftb/mods/ftblibrary/client/gui/widget/Widget", "getDrawLayer", "()Ldev/ftb/mods/ftblibrary/client/gui/widget/Widget$DrawLayer;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/ftb/mods/ftblibrary/client/gui/widget/Widget$DrawLayer", "FOREGROUND", "Ldev/ftb/mods/ftblibrary/client/gui/widget/Widget$DrawLayer;"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, next2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "drawWidget",
            "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Ldev/ftb/mods/ftblibrary/client/gui/theme/Theme;Ldev/ftb/mods/ftblibrary/client/gui/widget/Widget;IIII)V", false));
        mn.instructions.add(next2);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, locLoop.length, locLoop, 0, new Object[0]));
        mn.instructions.add(new IincInsnNode(10, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, loop2));

        mn.instructions.add(end);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, locLoop.length, locLoop, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    private static boolean patchFtbTextComponentParser(ClassNode cn) {
        MethodNode mn = findMethod(cn, "parse", "()Lnet/minecraft/network/chat/Component;");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/String".equals(mi.owner)
                && "replaceAll".equals(mi.name) && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                AbstractInsnNode p2 = mi.getPrevious();
                AbstractInsnNode p1 = p2 != null ? p2.getPrevious() : null;
                if (p1 instanceof LdcInsnNode l1 && "\\\\n".equals(l1.cst) && p2 instanceof LdcInsnNode l2 && "\n".equals(l2.cst)) {
                    l1.cst = "\\n";
                    mi.name = "replace";
                    mi.desc = "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;";
                    return true;
                }
            }
        }
        return false;
    }

    // ==================== 4. ftb-ultimine ====================

    private static boolean patchFtbUltimineOverlay(ClassNode cn) {
        String helper = "oalgo$s50$maxLineWidth";
        String helperDesc = "(Ljava/util/List;Lnet/minecraft/client/gui/Font;)I";
        MethodNode mn = findMethod(cn, "renderGameOverlay", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/client/DeltaTracker;)V");
        if (mn == null) return false;
        if (findMethod(cn, helper, helperDesc) != null && hasMethodCall(mn, cn.name, helper, helperDesc)) return false;

        // Pattern:
        //   ALOAD 0; GETFIELD infoPanelList; INVOKEINTERFACE List.stream; ALOAD 5; INDY apply;
        //   INVOKEINTERFACE Stream.map; INDY compare; INVOKEINTERFACE Stream.max;
        //   BIPUSH 100; INVOKESTATIC Integer.valueOf; INVOKEVIRTUAL Optional.orElse; CHECKCAST Integer; INVOKEVIRTUAL intValue
        MethodInsnNode streamCall = null;
        MethodInsnNode intValCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode cur = mi;
                int steps = 0;
                while (cur != null && steps < 14) {
                    if (cur instanceof MethodInsnNode mEnd && "java/lang/Integer".equals(mEnd.owner) && "intValue".equals(mEnd.name)) {
                        streamCall = mi;
                        intValCall = mEnd;
                        break;
                    }
                    cur = cur.getNext();
                    steps++;
                }
                if (streamCall != null) break;
            }
        }
        if (streamCall == null || intValCall == null) return false;

        if (findMethod(cn, helper, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, helperDesc, null, null);
            LabelNode loop = new LabelNode();
            LabelNode notBetter = new LabelNode();
            LabelNode done = new LabelNode();
            // int n = list.size(); if (n == 0) return 100;
            // int best = Integer.MIN_VALUE;
            // for (int i = 0; i < n; i++) { int w = font.width(list.get(i).text); if (w > best) best = w; }
            // return best;
            Object[] locLoop = {"java/util/List", "net/minecraft/client/gui/Font", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            LabelNode nonEmpty = new LabelNode();
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, nonEmpty));
            h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 100));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));

            h.instructions.add(nonEmpty);
            Object[] locNE = {"java/util/List", "net/minecraft/client/gui/Font", Opcodes.INTEGER};
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locNE.length, locNE, 0, new Object[0]));
            h.instructions.add(new LdcInsnNode(Integer.MIN_VALUE));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));

            h.instructions.add(loop);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locLoop.length, locLoop, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/ftb/mods/ftbultimine/client/FTBUltimineClient$IndentedLine"));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "dev/ftb/mods/ftbultimine/client/FTBUltimineClient$IndentedLine", "text", "Lnet/minecraft/network/chat/Component;"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Font", "width", "(Lnet/minecraft/network/chat/FormattedText;)I", false));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, notBetter));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            h.instructions.add(notBetter);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locLoop.length, locLoop, 0, new Object[0]));
            h.instructions.add(new IincInsnNode(4, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.GOTO, loop));

            h.instructions.add(done);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, locLoop.length, locLoop, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        // At streamCall, stack already has [maxPanelWidth, 10, infoPanelList].
        // Replace [streamCall .. intValCall] with ALOAD 5; INVOKESTATIC oalgo$s50$maxLineWidth(List, Font)I!
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, helperDesc, false));
        mn.instructions.insertBefore(streamCall, rep);
        AbstractInsnNode cur = streamCall;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == intValCall) break;
            cur = nxt;
        }
        return true;
    }

    // ==================== 5. Compass-Suite-26.4.jar ====================

    private static boolean patchCompassOverlayGuard(ClassNode cn, String cfgOwner) {
        MethodNode mn = findMethod(cn, "render", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (mn == null || hasMethodCall(mn, "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z")) return false;
        prependSpecIsLoadedGuard(mn, cfgOwner, "CLIENT_SPEC", Opcodes.RETURN, -1);
        return true;
    }

    private static boolean patchCompassXpLevels(ClassNode cn, String methodName, String methodDesc, int idLocal) {
        String helper = "oalgo$s50$matchesCached";
        String helperDesc = "(Ljava/lang/String;Ljava/lang/String;)Z";
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) return false;
        if (findMethod(cn, helper, helperDesc) != null && hasMethodCall(mn, cn.name, helper, helperDesc)) return false;
        if (findMethod(cn, "$oalgo$compilePat", "(Ljava/lang/String;)Ljava/util/regex/Pattern;") == null) return false;

        // Add tiny helper oalgo$s50$matchesCached(String text, String globKey)Z to avoid touching loop locals/frames!
        // Find: ALOAD idLocal; INVOKEVIRTUAL Identifier.toString; ALOAD keyLocal; INVOKESTATIC convertToRegex; INVOKEVIRTUAL String.matches
        MethodInsnNode matchesCall = null;
        MethodInsnNode convertCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/String".equals(mi.owner) && "matches".equals(mi.name)
                && mi.getPrevious() instanceof MethodInsnNode conv && "convertToRegex".equals(conv.name)) {
                matchesCall = mi;
                convertCall = conv;
                break;
            }
        }
        if (matchesCall == null) return false;

        if (findMethod(cn, helper, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, helperDesc, null, null);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "convertToRegex", "(Ljava/lang/String;)Ljava/lang/String;", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "$oalgo$compilePat", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern", "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "matches", "()Z", false));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        // Replace convertToRegex + String.matches with INVOKESTATIC oalgo$s50$matchesCached (zero frame edits!)
        mn.instructions.remove(convertCall);
        mn.instructions.set(matchesCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, helperDesc, false));
        // Also ensure check detects our helper directly
        return true;
    }

    // ==================== 6. AntiqueAtlas-Suite-26.4.jar ====================

    private static boolean patchAntiqueAtlasStructureHandler(ClassNode cn) {
        MethodNode mn = findMethod(cn, "resolve",
            "(Lnet/minecraft/world/level/levelgen/structure/StructureStart;Lnet/minecraft/server/level/ServerLevel;)V");
        if (mn == null) return false;
        if (!hasMethodCall(mn, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z")) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode ret = new LabelNode();
        Object[] loc0 = {"net/minecraft/world/level/levelgen/structure/StructureStart", "net/minecraft/server/level/ServerLevel"};

        // Identifier id = level.registryAccess().lookupOrThrow(Registries.STRUCTURE).getKey(start.getStructure());
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "STRUCTURE", "Lnet/minecraft/resources/ResourceKey;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/RegistryAccess", "lookupOrThrow", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Registry;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/StructureStart", "getStructure", "()Lnet/minecraft/world/level/levelgen/structure/Structure;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // Pair pair = (Pair) STRUCTURE_PIECE_TO_MARKER_MAP.get(id); if (pair == null) return;
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "STRUCTURE_PIECE_TO_MARKER_MAP", "Ljava/util/Map;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/datafixers/util/Pair"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, ret));

        // BlockPos center = start.getBoundingBox().getCenter();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/StructureStart", "getBoundingBox", "()Lnet/minecraft/world/level/levelgen/structure/BoundingBox;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/BoundingBox", "getCenter", "()Lnet/minecraft/core/BlockPos;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // Triple triple = Triple.of(center.getX(), center.getY(), id);
        // if (!VISITED_STRUCTURES.add(triple)) return;
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "VISITED_STRUCTURES", "Ljava/util/Set;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/apache/commons/lang3/tuple/Triple", "of",
            "(Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)Lorg/apache/commons/lang3/tuple/Triple;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, ret));

        // AtlasAPI.getMarkerAPI().putGlobalMarker(level, false, pair.getFirst(), pair.getSecond(), center.getX(), center.getZ());
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "hunternif/mc/api/AtlasAPI", "getMarkerAPI", "()Lhunternif/mc/api/MarkerAPI;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getFirst", "()Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/Identifier"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getSecond", "()Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/network/chat/Component"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "hunternif/mc/api/MarkerAPI", "putGlobalMarker",
            "(Lnet/minecraft/world/level/Level;ZLnet/minecraft/resources/Identifier;Lnet/minecraft/network/chat/Component;II)Lhunternif/mc/impl/atlas/marker/Marker;", true));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        mn.instructions.add(ret);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, loc0.length, loc0, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    private static boolean patchAntiqueAtlasData(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getWorldData", "(Lnet/minecraft/resources/ResourceKey;)Lhunternif/mc/impl/atlas/core/WorldData;");
        if (mn == null) return false;
        return prependMapGetFastPath(mn, false, cn.name, "worldMap", "Ljava/util/Map;", true, 1,
            "hunternif/mc/impl/atlas/core/WorldData", false, false);
    }

    // ==================== 7. journeymap-neoforge ====================

    private static boolean patchJourneyMapPipelines(ClassNode cn) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) return false;
        boolean changed = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "core/position_color_tex_lightmap".equals(ldc.cst)) {
                ldc.cst = "core/position_tex_color";
                changed = true;
            }
        }
        return changed;
    }

    private static boolean patchJourneyMapBlockMD(ClassNode cn) {
        boolean changed = false;
        MethodNode m1 = findMethod(cn, "getBlockName", "(Lnet/minecraft/world/level/block/state/BlockState;)Ljava/lang/String;");
        if (m1 != null) {
            for (AbstractInsnNode n = m1.instructions.getFirst(); n != null; n = n.getNext()) {
                // Fix dead POP after MutableComponent.getString() -> ASTORE 1
                if (n instanceof MethodInsnNode mi && "net/minecraft/network/chat/MutableComponent".equals(mi.owner)
                    && "getString".equals(mi.name) && "()Ljava/lang/String;".equals(mi.desc)
                    && mi.getNext() instanceof InsnNode nxt && nxt.getOpcode() == Opcodes.POP) {
                    m1.instructions.set(nxt, new VarInsnNode(Opcodes.ASTORE, 1));
                    changed = true;
                }
                // Replace replaceAll("Block", "") -> replace("Block", "")
                if (n instanceof MethodInsnNode mi && "java/lang/String".equals(mi.owner)
                    && "replaceAll".equals(mi.name) && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                    AbstractInsnNode p2 = mi.getPrevious();
                    AbstractInsnNode p1 = p2 != null ? p2.getPrevious() : null;
                    if (p1 instanceof LdcInsnNode l1 && "Block".equals(l1.cst) && p2 instanceof LdcInsnNode l2 && "".equals(l2.cst)) {
                        mi.name = "replace";
                        mi.desc = "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;";
                        changed = true;
                    }
                }
            }
        }
        MethodNode m2 = findMethod(cn, "getBlockName", "(Lnet/minecraft/world/level/block/Block;)Ljava/lang/String;");
        if (m2 != null) {
            for (AbstractInsnNode n = m2.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/lang/String".equals(mi.owner)
                    && "replaceAll".equals(mi.name) && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                    AbstractInsnNode p2 = mi.getPrevious();
                    AbstractInsnNode p1 = p2 != null ? p2.getPrevious() : null;
                    if (p1 instanceof LdcInsnNode l1 && "Block".equals(l1.cst) && p2 instanceof LdcInsnNode l2 && "".equals(l2.cst)) {
                        mi.name = "replace";
                        mi.desc = "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;";
                        changed = true;
                    }
                }
            }
        }
        return changed;
    }

    private static boolean patchJourneyMapDimensionHelper(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getSafeDimName", "(Lnet/minecraft/resources/ResourceKey;)Ljava/lang/String;");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/String".equals(mi.owner)
                && "replaceAll".equals(mi.name) && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                AbstractInsnNode p2 = mi.getPrevious();
                AbstractInsnNode p1 = p2 != null ? p2.getPrevious() : null;
                if (p1 instanceof LdcInsnNode l1 && ":".equals(l1.cst) && p2 instanceof LdcInsnNode l2 && "~".equals(l2.cst)) {
                    mn.instructions.set(p1, new IntInsnNode(Opcodes.BIPUSH, ':'));
                    mn.instructions.set(p2, new IntInsnNode(Opcodes.BIPUSH, '~'));
                    mi.name = "replace";
                    mi.desc = "(CC)Ljava/lang/String;";
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean patchStripFirstHash(ClassNode cn, String methodName, String methodDesc) {
        String helper = "oalgo$s50$stripFirstHash";
        String helperDesc = "(Ljava/lang/String;)Ljava/lang/String;";
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) return false;
        if (findMethod(cn, helper, helperDesc) != null && hasMethodCall(mn, cn.name, helper, helperDesc)) return false;

        MethodInsnNode target = null;
        AbstractInsnNode p1 = null, p2 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/String".equals(mi.owner) && "replaceFirst".equals(mi.name)) {
                AbstractInsnNode a2 = mi.getPrevious();
                AbstractInsnNode a1 = a2 != null ? a2.getPrevious() : null;
                if (a1 instanceof LdcInsnNode l1 && "#".equals(l1.cst) && a2 instanceof LdcInsnNode l2 && "".equals(l2.cst)) {
                    target = mi;
                    p1 = a1;
                    p2 = a2;
                    break;
                }
            }
        }
        if (target == null) return false;

        if (findMethod(cn, helper, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, helperDesc, null, null);
            LabelNode hasHash = new LabelNode();
            LabelNode midHash = new LabelNode();
            Object[] loc1 = {"java/lang/String", Opcodes.INTEGER};
            // int idx = s.indexOf('#'); if (idx < 0) return s; if (idx == 0) return s.substring(1); return s.substring(0, idx) + s.substring(idx + 1);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, '#'));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFGE, hasHash));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));

            h.instructions.add(hasHash);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, loc1.length, loc1, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, midHash));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));

            h.instructions.add(midHash);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, loc1.length, loc1, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new InsnNode(Opcodes.IADD));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        mn.instructions.remove(p1);
        mn.instructions.remove(p2);
        mn.instructions.set(target, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, helperDesc, false));
        return true;
    }

    private static boolean patchJourneyMapTileGrid(ClassNode cn) {
        MethodNode mn = findMethod(cn, "putIfAbsent", "(JLjava/lang/Object;Ljava/util/function/Supplier;)Ljava/lang/Object;");
        if (mn == null || hasMethodCall(mn, "java/util/concurrent/ConcurrentHashMap", "containsKey", "(Ljava/lang/Object;)Z")) return false;
        // Prepend BEFORE L0 (at method entry, zero impact on downstream frames):
        // if (this.tiles.containsKey(key)) return null;
        // Note: if !isCurrent(epoch) original ALSO returns null, so checking containsKey first or after isCurrent both return null!
        InsnList pre = new InsnList();
        LabelNode notPresent = new LabelNode();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tiles", "Ljava/util/concurrent/ConcurrentHashMap;"));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "containsKey", "(Ljava/lang/Object;)Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, notPresent));
        pre.add(new InsnNode(Opcodes.ACONST_NULL));
        pre.add(new InsnNode(Opcodes.ARETURN));
        pre.add(notPresent);
        pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insert(pre);
        return true;
    }

    private static boolean patchJourneyMapFileHandler(ClassNode cn) {
        boolean changed = false;
        // 1. getDimPath(File, ResourceKey)Path
        String h1 = "oalgo$s50$getOrComputeDimPath";
        String h1Desc = "(Ljava/io/File;Lnet/minecraft/resources/ResourceKey;)Ljava/nio/file/Path;";
        MethodNode m1 = findMethod(cn, "getDimPath", h1Desc);
        if (m1 != null && !hasMethodCall(m1, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;")) {
            InvokeDynamicInsnNode indy = null;
            for (AbstractInsnNode n = m1.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof InvokeDynamicInsnNode id) { indy = id; break; }
            }
            if (indy != null) {
                m1.instructions.clear();
                m1.tryCatchBlocks.clear();
                m1.localVariables = null;
                LabelNode miss = new LabelNode();
                Object[] loc = {"java/io/File", "net/minecraft/resources/ResourceKey", "journeymap/client/io/FileHandler$DimPathCacheKey"};
                m1.instructions.add(new TypeInsnNode(Opcodes.NEW, "journeymap/client/io/FileHandler$DimPathCacheKey"));
                m1.instructions.add(new InsnNode(Opcodes.DUP));
                m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                m1.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "journeymap/client/io/FileHandler$DimPathCacheKey", "<init>",
                    "(Ljava/io/File;Lnet/minecraft/resources/ResourceKey;)V", false));
                m1.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                m1.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "DIM_PATH_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
                m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                m1.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                m1.instructions.add(new InsnNode(Opcodes.DUP));
                m1.instructions.add(new JumpInsnNode(Opcodes.IFNULL, miss));
                m1.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/nio/file/Path"));
                m1.instructions.add(new InsnNode(Opcodes.ARETURN));
                m1.instructions.add(miss);
                m1.instructions.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 1, new Object[]{"java/lang/Object"}));
                m1.instructions.add(new InsnNode(Opcodes.POP));
                m1.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "DIM_PATH_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
                m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                m1.instructions.add(indy.clone(Collections.emptyMap()));
                m1.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "computeIfAbsent",
                    "(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;", false));
                m1.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/nio/file/Path"));
                m1.instructions.add(new InsnNode(Opcodes.ARETURN));
                changed = true;
            }
        }
        // 2. getDimNameForPath(File, ResourceKey)String
        MethodNode m2 = findMethod(cn, "getDimNameForPath", "(Ljava/io/File;Lnet/minecraft/resources/ResourceKey;)Ljava/lang/String;");
        if (m2 != null && !hasMethodCall(m2, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;")) {
            InvokeDynamicInsnNode indy = null;
            for (AbstractInsnNode n = m2.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof InvokeDynamicInsnNode id) { indy = id; break; }
            }
            if (indy != null) {
                m2.instructions.clear();
                m2.tryCatchBlocks.clear();
                m2.localVariables = null;
                LabelNode nonNull = new LabelNode();
                LabelNode miss = new LabelNode();
                Object[] loc0 = {"java/io/File", "net/minecraft/resources/ResourceKey"};
                Object[] loc2 = {"java/io/File", "net/minecraft/resources/ResourceKey", "journeymap/client/io/FileHandler$DimNameCacheKey"};
                m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m2.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
                m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                m2.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getPathDimensionName", "(Lnet/minecraft/resources/ResourceKey;)Ljava/lang/String;", false));
                m2.instructions.add(new InsnNode(Opcodes.ARETURN));
                m2.instructions.add(nonNull);
                m2.instructions.add(new FrameNode(Opcodes.F_FULL, loc0.length, loc0, 0, new Object[0]));
                m2.instructions.add(new TypeInsnNode(Opcodes.NEW, "journeymap/client/io/FileHandler$DimNameCacheKey"));
                m2.instructions.add(new InsnNode(Opcodes.DUP));
                m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/File", "getAbsolutePath", "()Ljava/lang/String;", false));
                m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                m2.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "journeymap/client/io/FileHandler$DimNameCacheKey", "<init>",
                    "(Ljava/lang/String;Lnet/minecraft/resources/ResourceKey;)V", false));
                m2.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                m2.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "DIM_NAME_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
                m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                m2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                m2.instructions.add(new InsnNode(Opcodes.DUP));
                m2.instructions.add(new JumpInsnNode(Opcodes.IFNULL, miss));
                m2.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
                m2.instructions.add(new InsnNode(Opcodes.ARETURN));
                m2.instructions.add(miss);
                m2.instructions.add(new FrameNode(Opcodes.F_FULL, loc2.length, loc2, 1, new Object[]{"java/lang/Object"}));
                m2.instructions.add(new InsnNode(Opcodes.POP));
                m2.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "DIM_NAME_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
                m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                m2.instructions.add(indy.clone(Collections.emptyMap()));
                m2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "computeIfAbsent",
                    "(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;", false));
                m2.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
                m2.instructions.add(new InsnNode(Opcodes.ARETURN));
                changed = true;
            }
        }
        return changed;
    }
}
"""


def resolve_targets(raw_targets: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for t in raw_targets:
        p = Path(t)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    rp = cand.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        jars.append(cand)
        elif p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                jars.append(p)
        else:
            raise FileNotFoundError(f"Target not found: {t}")
    if not jars:
        raise FileNotFoundError(f"No JAR-19 target JARs found in: {raw_targets}")
    return jars


def run_java_patcher(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(Path(asm_dir) if asm_dir else None)
    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar19_") as td:
        tdir = Path(td)
        src = tdir / "PatchS50Jar19.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)
        cp = f"{tdir}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
        res = subprocess.run([java, "-cp", cp, "PatchS50Jar19", mode, *(str(j) for j in jars)])
        if res.returncode == 0 and mode == "apply":
            for j in jars:
                verify_zip_integrity(j)
        return res.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 JAR-19 bug-fix & Java 25 optimization patcher.")
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", nargs="+", metavar="PATH", help="Check if JAR-19 patches are applied (exit 0 if up to date)")
    grp.add_argument("--apply", nargs="+", metavar="PATH", help="Apply JAR-19 patches in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    args = parser.parse_args()

    mode = "check" if args.check else "apply"
    raw = args.check if args.check else args.apply
    try:
        jars = resolve_targets(raw)
        return run_java_patcher(mode, jars, args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
