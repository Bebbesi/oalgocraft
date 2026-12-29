#!/usr/bin/env python3
"""
S50 JAR-17 (Vehicles & Food) bytecode & asset patcher for MC 26.4 / Java 25.

Targets (exclusive slice):
  1. Immersive-Suite-26.4.jar
     - CapePiece: bound static capeAngles map (512 cap, fixes client memory leak) + get() fast-path
     - InventoryVehicleRenderer.renderSails: replace per-frame List.stream().findFirst() with indexed helper
     - OverlayRenderer.renderLine: replace per-frame IntStream.range().iterator() with primitive loops
     - TickScheduler.tickLevel: get() fast-path for levelData + zero-alloc active-entity loop
     - RedstoneSheep.tick: replace List.stream().map(ItemStack::copy).toList() with pre-sized ArrayList loop
  2. Immersive-Vehicles-26.4-24.0.0.jar
     - InterfaceRender.renderVertices: eliminate 3 per-draw-call computeIfAbsent capturing-lambda allocs
  3. FarmersDelight-Suite-26.4.jar
     - Mixin configs (expandeddelight, farmersdelight): bump compatibilityLevel JAVA_21 -> JAVA_25
     - Lang (mynethersdelight, expandeddelight): fill 6 missing en_us.json keys
     - Diet tags: merge legacy plural data/diet/tags/items/*.json into singular data/diet/tags/item/*.json
       and normalize "replace": false boolean
     - Configuration.isFoodEffectTooltip: guard CLIENT_SPEC.isLoaded() before .get()
     - MonsterYamEntity$RotCropGoal, OrganicCompostBlock, LetiosCompostBlock, MilkCaskBlock,
       RottenMonsterRoomFeature: guard getBlockState / getBrightness with isLoaded / hasChunkAt
     - BlazierBlockEntity.cookTick: throttle setChanged() to every 20 ticks + immediate on completion
     - Uncached getShape() caches: SpiderDonutBlock, VoidPepperBush, FishRollMedley{,1..7}Block,
       CounterBlock, RusticLoafBlock, PineappleRiceBlock
  4. LetsDo-Suite-26.4.jar
     - 5 broken texture-typo block models (beachparty sandcastle/petrified_sandcastle, farm_and_charm
       crafting_bowl_finished, bloomingnature larch_slab_double)
     - StorageBlockEntityRenderer.STORAGE_TYPES: HashMap -> ConcurrentHashMap (fixes parallel client setup race)
     - herbalbrews PlatformHelperImpl: guard all 7 config getters with COMMON_CONFIG.isLoaded()
     - BegAtBowlGoal, ScarecrowBlockEntity: guard ServerLevel.getBlockState with isLoaded()
     - RedWolfTrophyBlock.useWithoutItem & FertilizedSoilBlock.applyBoneMealEffect: replace
       BlockPos.betweenClosedStream with isLoaded-guarded BlockPos.betweenClosed loops
     - RottenLogBlockEntity.tick: throttle spreadCooldown setChanged() to every 20 ticks
     - StoveBlockRenderer.renderSlots, BottleRenderer.render: eliminate per-frame stream/lambda allocs
     - herbalbrews BondingEffect, DeeprushEffect, LifeleechEffect: eliminate 20Hz stream/lambda allocs
     - Uncached getShape()/getCollisionShape() caches: BeachParasolBlock, ChickenCoopBlock,
       CraftingBowlBlock, FertilizedSoilBlock, PenBlock, RopeBlock, RopeKnotBlock, PalmTableBlock,
       vinery TableBlock, SandCastleBlock, SliceableCakeBlock, SeatBenchBlock
  5. Nourished-Suite-26.4.jar
     - NourishedConfig.enableFoodTooltips: guard SPEC != null && SPEC.isLoaded()
     - MarieTooltipHelper.getTooltipLines: replace entrySet().stream().max(...) with direct loop
     - RecentMealsComponent.render: cache Identifier.tryParse (bounded 512) + replace entrySet().stream().max(...)

Usage:
  python port/tools/patch_s50_jar_17_26_4.py --check <mods_dir_or_jar> [...]
  python port/tools/patch_s50_jar_17_26_4.py --apply <mods_dir_or_jar> [...]
"""

from __future__ import annotations

import argparse
import json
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
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

SLICE_JARS = (
    "Immersive-Suite-26.4.jar",
    "Immersive-Vehicles-26.4-24.0.0.jar",
    "FarmersDelight-Suite-26.4.jar",
    "LetsDo-Suite-26.4.jar",
    "Nourished-Suite-26.4.jar",
)

# ---------------------------------------------------------------------------
# JSON / Asset / Mixin / Lang / Diet-Tag patches (pure Python, strictly idempotent)
# ---------------------------------------------------------------------------

FD_MIXIN_CONFIGS = (
    "expandeddelight.mixins.json",
    "farmersdelight.mixins.json",
)

FD_LANG_ADDITIONS: dict[str, dict[str, str]] = {
    "assets/mynethersdelight/lang/en_us.json": {
        "block.mynethersdelight.nether_bricks_stove": "Nether Bricks Stove",
        "item.mynethersdelight.nether_bricks_stove": "Nether Bricks Stove",
        "block.mynethersdelight.nether_bricks_soul_stove": "Soul Nether Bricks Stove",
        "item.mynethersdelight.nether_bricks_soul_stove": "Soul Nether Bricks Stove",
        "block.mynethersdelight.powder_cannon": "Powdery Cannon",
        "item.mynethersdelight.powder_cannon": "Powdery Cannon",
        "block.mynethersdelight.roast_stuffed_hoglin": "Roast Stuffed Hoglin",
        "item.mynethersdelight.roast_stuffed_hoglin": "Roast Stuffed Hoglin",
    },
    "assets/expandeddelight/lang/en_us.json": {
        "block.expandeddelight.cinnamon_hanging_sign": "Cinnamon Hanging Sign",
        "item.expandeddelight.cinnamon_hanging_sign": "Cinnamon Hanging Sign",
        "item.expandeddelight.cranberry_jelly_sandwich": "Peanut Butter and Cranberry Jelly Sandwich",
    },
}

FD_DIET_TAG_NAMES = ("grains.json", "proteins.json", "sugars.json", "vegetables.json")

LD_MODEL_FIXES: dict[str, tuple[str, str]] = {
    "assets/beachparty/models/block/petrified_sandcastle_base.json": (
        "beachparty:block/petrified_sand_castle_",
        "beachparty:block/petrified_sandcastle",
    ),
    "assets/beachparty/models/block/petrified_sandcastle.json": (
        "beachparty:block/petrified_sand_castle_",
        "beachparty:block/petrified_sandcastle",
    ),
    "assets/beachparty/models/block/sandcastle.json": (
        "beachparty:block/sand_castle",
        "beachparty:block/sandcastle",
    ),
    "assets/farm_and_charm/models/block/crafting_bowl_finished.json": (
        "farm_and_charm:block/crafting_bowl_full",
        "farm_and_charm:block/crafting_bowl",
    ),
    "assets/bloomingnature/models/block/larch_slab_double.json": (
        "bloomingnature:block/larch_slab_double",
        "bloomingnature:block/larch_planks",
    ),
}


def compute_json_replacements(jar_path: Path) -> tuple[dict[str, bytes], list[str]]:
    """Return ({entry_name: new_bytes}, [pending_descriptions]) for non-class entries."""
    jar_name = jar_path.name
    replacements: dict[str, bytes] = {}
    pending: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        if jar_name == "FarmersDelight-Suite-26.4.jar":
            # 1. Mixin compatibilityLevel JAVA_21 -> JAVA_25
            for mcfg in FD_MIXIN_CONFIGS:
                if mcfg in names:
                    raw = zf.read(mcfg).decode("utf-8")
                    obj = json.loads(raw)
                    if obj.get("compatibilityLevel") != "JAVA_25":
                        obj["compatibilityLevel"] = "JAVA_25"
                        replacements[mcfg] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                        pending.append(f"{mcfg}:compatibilityLevel")

            # 2. Missing en_us.json lang keys
            for lpath, additions in FD_LANG_ADDITIONS.items():
                if lpath in names:
                    obj = json.loads(zf.read(lpath).decode("utf-8"))
                    missing_keys = [k for k in additions if k not in obj]
                    if missing_keys:
                        for k in missing_keys:
                            obj[k] = additions[k]
                        replacements[lpath] = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                        pending.append(f"{lpath}:+{len(missing_keys)}")

            # 3. Legacy plural data/diet/tags/items/*.json -> singular data/diet/tags/item/*.json
            for fname in FD_DIET_TAG_NAMES:
                plural = f"data/diet/tags/items/{fname}"
                singular = f"data/diet/tags/item/{fname}"
                if plural in names:
                    p_obj = json.loads(zf.read(plural).decode("utf-8"))
                    p_vals = p_obj.get("values", [])
                    if isinstance(p_obj.get("replace"), str):
                        p_obj["replace"] = p_obj["replace"].lower() == "true"
                        replacements[plural] = (json.dumps(p_obj, indent=2) + "\n").encode("utf-8")
                        pending.append(f"{plural}:replace_bool")
                    if singular in names:
                        s_obj = json.loads(zf.read(singular).decode("utf-8"))
                        s_vals = list(s_obj.get("values", []))
                        to_add = [v for v in p_vals if v not in s_vals]
                        if to_add:
                            s_vals.extend(to_add)
                            s_obj["values"] = s_vals
                            replacements[singular] = (json.dumps(s_obj, indent=2) + "\n").encode("utf-8")
                            pending.append(f"{singular}:+{len(to_add)}")

        elif jar_name == "LetsDo-Suite-26.4.jar":
            for mpath, (old_tex, new_tex) in LD_MODEL_FIXES.items():
                if mpath in names:
                    raw = zf.read(mpath).decode("utf-8")
                    if old_tex in raw:
                        updated = raw.replace(old_tex, new_tex)
                        json.loads(updated)  # validate JSON syntax
                        replacements[mpath] = updated.encode("utf-8")
                        pending.append(f"{mpath}:tex_fix")

    return replacements, pending


# ---------------------------------------------------------------------------
# Embedded OW2 ASM 9.x Java 25 bytecode patcher (COMPUTE_MAXS ONLY!)
# ---------------------------------------------------------------------------

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchS50Jar17 {
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK_GETTER = "net/minecraft/world/level/BlockGetter";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String COLLISION_CTX = "net/minecraft/world/phys/shapes/CollisionContext";
    private static final String VOXEL_SHAPE = "net/minecraft/world/phys/shapes/VoxelShape";
    private static final String VOXEL_SHAPE_ARR = "[Lnet/minecraft/world/phys/shapes/VoxelShape;";
    private static final String SHAPE_DESC =
        "(L" + BLOCK_STATE + ";L" + BLOCK_GETTER + ";L" + BLOCK_POS + ";L" + COLLISION_CTX + ";)L" + VOXEL_SHAPE + ";";
    private static final String PROP_DESC = "Lnet/minecraft/world/level/block/state/properties/Property;";
    private static final String BOOL_PROP_DESC = "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;";
    private static final String INT_PROP_DESC = "Lnet/minecraft/world/level/block/state/properties/IntegerProperty;";
    private static final String ENUM_PROP_DESC = "Lnet/minecraft/world/level/block/state/properties/EnumProperty;";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchS50Jar17 <check|apply> <jarPath> <outDir>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        Path jarPath = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        String jarName = jarPath.getFileName().toString();

        List<String> targets = targetsForJar(jarName);
        List<String> alreadyPatched = new ArrayList<>();
        List<String> pending = new ArrayList<>();
        List<String> written = new ArrayList<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entryName : targets) {
                ZipEntry ze = zf.getEntry(entryName);
                if (ze == null) {
                    throw new IllegalStateException("Missing expected class " + entryName + " in " + jarName);
                }
                byte[] raw;
                try (InputStream in = zf.getInputStream(ze)) {
                    raw = in.readAllBytes();
                }
                ClassReader cr = new ClassReader(raw);
                ClassNode cn = new ClassNode();
                cr.accept(cn, 0);

                boolean changed = patchClass(jarName, entryName, cn);
                if (!changed) {
                    alreadyPatched.add(entryName);
                    continue;
                }
                pending.add(entryName);
                if (apply) {
                    ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] outBytes = cw.toByteArray();
                    verifyClass(entryName, outBytes);
                    Path outFile = outDir.resolve(entryName);
                    Files.createDirectories(outFile.getParent());
                    Files.write(outFile, outBytes);
                    written.add(entryName);
                }
            }
        }

        // Emit compact JSON report on stdout
        StringBuilder sb = new StringBuilder();
        sb.append("{\"jar\":").append(jstr(jarName));
        sb.append(",\"already\":").append(jarr(alreadyPatched));
        sb.append(",\"pending\":").append(jarr(pending));
        sb.append(",\"written\":").append(jarr(written));
        sb.append("}");
        System.out.println(sb.toString());
    }

    private static List<String> targetsForJar(String jarName) {
        switch (jarName) {
            case "Immersive-Suite-26.4.jar":
                return Arrays.asList(
                    "immersive_armors/client/render/entity/piece/CapePiece.class",
                    "immersive_aircraft/client/render/entity/renderer/InventoryVehicleRenderer.class",
                    "immersive_aircraft/client/OverlayRenderer.class",
                    "net/conczin/immersive_optimization/TickScheduler.class",
                    "immersive_machinery/entity/RedstoneSheep.class"
                );
            case "Immersive-Vehicles-26.4-24.0.0.jar":
                return Collections.singletonList(
                    "mcinterface261/InterfaceRender.class"
                );
            case "FarmersDelight-Suite-26.4.jar":
                return Arrays.asList(
                    "chefmooon/ubesdelight/common/Configuration.class",
                    "net/yirmiri/dungeonsdelight/common/entity/monster_yam/MonsterYamEntity$RotCropGoal.class",
                    "vectorwing/farmersdelight/common/block/OrganicCompostBlock.class",
                    "com/soytutta/mynethersdelight/common/block/LetiosCompostBlock.class",
                    "ianm1647/expandeddelight/common/block/MilkCaskBlock.class",
                    "net/yirmiri/dungeonsdelight/common/worldgen/feature/rotten_monster_room/RottenMonsterRoomFeature.class",
                    "com/soytutta/mynethersdelight/common/block/entity/BlazierBlockEntity.class",
                    "net/yirmiri/dungeonsdelight/common/block/food/SpiderDonutBlock.class",
                    "com/axedgaming/endersdelight/Common/Blocks/Bush/VoidPepperBush.class",
                    "net/mcreator/aquaculturedelight/block/FishRollMedleyBlock.class",
                    "net/mcreator/aquaculturedelight/block/FishRollMedley1Block.class",
                    "net/mcreator/aquaculturedelight/block/FishRollMedley2Block.class",
                    "net/mcreator/aquaculturedelight/block/FishRollMedley3Block.class",
                    "net/mcreator/aquaculturedelight/block/FishRollMedley4Block.class",
                    "net/mcreator/aquaculturedelight/block/FishRollMedley5Block.class",
                    "net/mcreator/aquaculturedelight/block/FishRollMedley6Block.class",
                    "net/mcreator/aquaculturedelight/block/FishRollMedley7Block.class",
                    "com/baisylia/culturaldelights/block/custom/CounterBlock.class",
                    "com/baisylia/culturaldelights/block/custom/RusticLoafBlock.class",
                    "dev/xkmc/fruitsdelight/content/block/PineappleRiceBlock.class"
                );
            case "LetsDo-Suite-26.4.jar":
                return Arrays.asList(
                    "net/satisfy/foundation/storage/StorageBlockEntityRenderer.class",
                    "net/satisfy/herbalbrews/platform/neoforge/PlatformHelperImpl.class",
                    "net/satisfy/farm_and_charm/core/entity/ai/BegAtBowlGoal.class",
                    "net/satisfy/farm_and_charm/core/block/entity/ScarecrowBlockEntity.class",
                    "net/satisfy/wildernature/core/block/RedWolfTrophyBlock.class",
                    "net/satisfy/wildernature/core/block/entity/RottenLogBlockEntity.class",
                    "net/satisfy/farm_and_charm/client/renderer/block/StoveBlockRenderer.class",
                    "net/satisfy/vinery/client/render/block/storage/BottleRenderer.class",
                    "net/satisfy/herbalbrews/core/effects/BondingEffect.class",
                    "net/satisfy/herbalbrews/core/effects/DeeprushEffect.class",
                    "net/satisfy/herbalbrews/core/effects/LifeleechEffect.class",
                    "net/satisfy/beachparty/core/block/BeachParasolBlock.class",
                    "net/satisfy/farm_and_charm/core/block/ChickenCoopBlock.class",
                    "net/satisfy/farm_and_charm/core/block/CraftingBowlBlock.class",
                    "net/satisfy/farm_and_charm/core/block/FertilizedSoilBlock.class",
                    "net/satisfy/farm_and_charm/core/block/PenBlock.class",
                    "net/satisfy/farm_and_charm/core/block/RopeBlock.class",
                    "net/satisfy/farm_and_charm/core/block/RopeKnotBlock.class",
                    "net/satisfy/beachparty/core/block/PalmTableBlock.class",
                    "net/satisfy/vinery/core/block/TableBlock.class",
                    "net/satisfy/beachparty/core/block/SandBucketBlock$SandCastleBlock.class",
                    "net/satisfy/foundation/block/SliceableCakeBlock.class",
                    "net/satisfy/meadow/core/block/SeatBenchBlock.class"
                );
            case "Nourished-Suite-26.4.jar":
                return Arrays.asList(
                    "dev/maire/nourished/config/NourishedConfig.class",
                    "dev/marie/framework/tooltips/MarieTooltipHelper.class",
                    "dev/maire/nourished/client/screen/diet/dynamic/modules/RecentMealsComponent.class"
                );
            default:
                return Collections.emptyList();
        }
    }

    private static boolean patchClass(String jarName, String entry, ClassNode cn) {
        switch (entry) {
            // --- Immersive-Suite ---
            case "immersive_armors/client/render/entity/piece/CapePiece.class":
                return patchCapePiece(cn);
            case "immersive_aircraft/client/render/entity/renderer/InventoryVehicleRenderer.class":
                return patchInventoryVehicleRenderer(cn);
            case "immersive_aircraft/client/OverlayRenderer.class":
                return patchOverlayRenderer(cn);
            case "net/conczin/immersive_optimization/TickScheduler.class":
                return patchTickScheduler(cn);
            case "immersive_machinery/entity/RedstoneSheep.class":
                return patchRedstoneSheep(cn);

            // --- Immersive-Vehicles ---
            case "mcinterface261/InterfaceRender.class":
                return patchInterfaceRender(cn);

            // --- FarmersDelight-Suite ---
            case "chefmooon/ubesdelight/common/Configuration.class":
                return patchUbesConfiguration(cn);
            case "net/yirmiri/dungeonsdelight/common/entity/monster_yam/MonsterYamEntity$RotCropGoal.class":
                return patchLoadedGetBlockState(cn, "canUse", "()Z", "net/minecraft/world/level/Level", "isLoaded", false);
            case "vectorwing/farmersdelight/common/block/OrganicCompostBlock.class":
                return patchOrganicCompost(cn);
            case "com/soytutta/mynethersdelight/common/block/LetiosCompostBlock.class":
                return patchLoadedGetBlockState(cn, "randomTick", null, "net/minecraft/server/level/ServerLevel", "isLoaded", false);
            case "ianm1647/expandeddelight/common/block/MilkCaskBlock.class":
                return patchLoadedGetBlockState(cn, "randomTick", null, "net/minecraft/server/level/ServerLevel", "isLoaded", false);
            case "net/yirmiri/dungeonsdelight/common/worldgen/feature/rotten_monster_room/RottenMonsterRoomFeature.class":
                return patchLoadedGetBlockState(cn, "place", null, "net/minecraft/world/level/WorldGenLevel", "hasChunkAt", true);
            case "com/soytutta/mynethersdelight/common/block/entity/BlazierBlockEntity.class":
                return patchBlazierBlockEntity(cn);
            case "net/yirmiri/dungeonsdelight/common/block/food/SpiderDonutBlock.class":
                return patchShapeBoolPlusInt(cn, "getShape", "HANGING", "DONUTS", 8, 16);
            case "com/axedgaming/endersdelight/Common/Blocks/Bush/VoidPepperBush.class":
                return patchShapeBoolMask(cn, "getShape", "oalgo$shapeCache",
                    new String[]{"UP", "DOWN", "NORTH", "SOUTH", "EAST", "WEST"});
            case "net/mcreator/aquaculturedelight/block/FishRollMedleyBlock.class":
            case "net/mcreator/aquaculturedelight/block/FishRollMedley1Block.class":
            case "net/mcreator/aquaculturedelight/block/FishRollMedley2Block.class":
            case "net/mcreator/aquaculturedelight/block/FishRollMedley3Block.class":
            case "net/mcreator/aquaculturedelight/block/FishRollMedley4Block.class":
            case "net/mcreator/aquaculturedelight/block/FishRollMedley5Block.class":
            case "net/mcreator/aquaculturedelight/block/FishRollMedley6Block.class":
            case "net/mcreator/aquaculturedelight/block/FishRollMedley7Block.class":
                return patchShapeSingleDir(cn, "getShape", "FACING", true);
            case "com/baisylia/culturaldelights/block/custom/CounterBlock.class":
                return patchCounterBlock(cn);
            case "com/baisylia/culturaldelights/block/custom/RusticLoafBlock.class":
                return patchShapeSingleDir(cn, "getShape", "FACING", false);
            case "dev/xkmc/fruitsdelight/content/block/PineappleRiceBlock.class":
                return patchShapeDir2DPlusInt(cn, "getShape", "FACING", "SERVINGS", 16, 64);

            // --- LetsDo-Suite ---
            case "net/satisfy/foundation/storage/StorageBlockEntityRenderer.class":
                return patchStorageBlockEntityRenderer(cn);
            case "net/satisfy/herbalbrews/platform/neoforge/PlatformHelperImpl.class":
                return patchHerbalBrewsPlatform(cn);
            case "net/satisfy/farm_and_charm/core/entity/ai/BegAtBowlGoal.class":
                return patchLoadedGetBlockState(cn, "canUse", "()Z", "net/minecraft/server/level/ServerLevel", "isLoaded", false);
            case "net/satisfy/farm_and_charm/core/block/entity/ScarecrowBlockEntity.class":
                return patchLoadedGetBlockState(cn, "lambda$tick$0", null, "net/minecraft/server/level/ServerLevel", "isLoaded", false);
            case "net/satisfy/wildernature/core/block/RedWolfTrophyBlock.class":
                return patchRedWolfTrophy(cn);
            case "net/satisfy/wildernature/core/block/entity/RottenLogBlockEntity.class":
                return patchRottenLog(cn);
            case "net/satisfy/farm_and_charm/client/renderer/block/StoveBlockRenderer.class":
                return patchStoveBlockRenderer(cn);
            case "net/satisfy/vinery/client/render/block/storage/BottleRenderer.class":
                return patchBottleRenderer(cn);
            case "net/satisfy/herbalbrews/core/effects/BondingEffect.class":
                return patchHerbalEffect(cn, true);
            case "net/satisfy/herbalbrews/core/effects/DeeprushEffect.class":
            case "net/satisfy/herbalbrews/core/effects/LifeleechEffect.class":
                return patchHerbalEffect(cn, false);
            case "net/satisfy/beachparty/core/block/BeachParasolBlock.class":
            case "net/satisfy/farm_and_charm/core/block/ChickenCoopBlock.class":
                return patchShapeConstant(cn, "getShape");
            case "net/satisfy/farm_and_charm/core/block/CraftingBowlBlock.class":
                return patchCraftingBowlBlock(cn);
            case "net/satisfy/farm_and_charm/core/block/FertilizedSoilBlock.class":
                return patchFertilizedSoilBlock(cn);
            case "net/satisfy/farm_and_charm/core/block/PenBlock.class":
                return patchShapeBoolMask(cn, "getCollisionShape", "oalgo$colCache",
                    new String[]{"NORTH", "SOUTH", "WEST", "EAST"});
            case "net/satisfy/farm_and_charm/core/block/RopeBlock.class":
                return patchRopeBlock(cn);
            case "net/satisfy/farm_and_charm/core/block/RopeKnotBlock.class":
                return patchShapeBoolMask(cn, "getShape", "oalgo$shapeCache",
                    new String[]{"NORTH", "SOUTH", "WEST", "EAST"});
            case "net/satisfy/beachparty/core/block/PalmTableBlock.class":
            case "net/satisfy/vinery/core/block/TableBlock.class":
            case "net/satisfy/meadow/core/block/SeatBenchBlock.class":
                return patchShapeDirPlusEnum(cn, "getShape", "FACING", "TYPE",
                    "net/satisfy/foundation/block/LineConnectingType", 4, 24);
            case "net/satisfy/beachparty/core/block/SandBucketBlock$SandCastleBlock.class":
                return patchShapeBoolMask(cn, "getShape", "oalgo$shapeCache",
                    new String[]{"TALL_TOWER", "RIGHT_TOWER", "LEFT_TOWER", "TOP_TOWER"});
            case "net/satisfy/foundation/block/SliceableCakeBlock.class":
                return patchShapeDirOrdPlusInt(cn, "getShape", "FACING", "CUTS", 4, 24);

            // --- Nourished-Suite ---
            case "dev/maire/nourished/config/NourishedConfig.class":
                return patchNourishedConfig(cn);
            case "dev/marie/framework/tooltips/MarieTooltipHelper.class":
                return patchMarieTooltipHelper(cn);
            case "dev/maire/nourished/client/screen/diet/dynamic/modules/RecentMealsComponent.class":
                return patchRecentMealsComponent(cn);

            default:
                throw new IllegalArgumentException("Unknown target class: " + entry);
        }
    }

    // -----------------------------------------------------------------------
    // Verification gate (major<=69, 0 dup members, CheckClassAdapter + BasicVerifier)
    // -----------------------------------------------------------------------

    private static void verifyClass(String entry, byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        int major = cn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Class major > 69 (" + major + ") in " + entry);
        }
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            if (!fieldKeys.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field " + fn.name + ":" + fn.desc + " in " + entry);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!methodKeys.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method " + mn.name + mn.desc + " in " + entry);
            }
        }
        // CheckClassAdapter structural check
        ClassWriter cw = new ClassWriter(0);
        CheckClassAdapter cca = new CheckClassAdapter(cw, true);
        cr.accept(cca, ClassReader.EXPAND_FRAMES);

        // BasicVerifier dataflow check on every method with code
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    // -----------------------------------------------------------------------
    // Helpers
    // -----------------------------------------------------------------------

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return true;
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getNext();
        while (c != null && (c instanceof LineNumberNode || c instanceof FrameNode || c instanceof LabelNode)) {
            c = c.getNext();
        }
        return c;
    }

    private static void removeRange(InsnList insns, AbstractInsnNode first, AbstractInsnNode last) {
        AbstractInsnNode cur = first;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            if (!(cur instanceof LabelNode) && !(cur instanceof LineNumberNode) && !(cur instanceof FrameNode)) {
                insns.remove(cur);
            }
            if (cur == last) break;
            cur = nxt;
        }
    }

    private static String findStaticPropOwner(MethodNode mn, String fieldName, String fieldDesc, String fallbackOwner) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.name.equals(fieldName) && fi.desc.equals(fieldDesc)) {
                return fi.owner;
            }
        }
        return fallbackOwner;
    }

    // -----------------------------------------------------------------------
    // 1. Immersive-Suite-26.4.jar
    // -----------------------------------------------------------------------

    // 1a. CapePiece: bound capeAngles map (max 512) + get() fast-path
    private static boolean patchCapePiece(ClassNode cn) {
        if (hasMethod(cn, "oalgo$getCapeAngles")) return false;
        MethodNode render = findMethod(cn, "render", null);
        if (render == null) throw new IllegalStateException("CapePiece.render not found");

        final String anglesType = "immersive_armors/client/render/entity/piece/CapePiece$CapeAngles";
        boolean replaced = false;
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy && indy.name.equals("apply")
                && indy.desc.equals("()Ljava/util/function/Function;")) {
                AbstractInsnNode n1 = nextReal(indy);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("computeIfAbsent")
                    && n2 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(anglesType)) {
                    render.instructions.insertBefore(indy, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$getCapeAngles",
                        "(Ljava/util/Map;Ljava/util/UUID;)L" + anglesType + ";", false));
                    removeRange(render.instructions, indy, n2);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) throw new IllegalStateException("CapePiece.render computeIfAbsent pattern not found");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getCapeAngles", "(Ljava/util/Map;Ljava/util/UUID;)L" + anglesType + ";", null, null);
        InsnList il = h.instructions;
        LabelNode lPut = new LabelNode();
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, anglesType));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 512));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lPut));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        il.add(lPut);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Map", "java/util/UUID", anglesType}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$render$0", "(Ljava/util/UUID;)L" + anglesType + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Map", "java/util/UUID", anglesType}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    // 1b. InventoryVehicleRenderer.renderSails: slots.stream().findFirst().orElse(ItemStack.EMPTY)
    private static boolean patchInventoryVehicleRenderer(ClassNode cn) {
        if (hasMethod(cn, "oalgo$firstStack")) return false;
        MethodNode mn = findMethod(cn, "renderSails", null);
        if (mn == null) throw new IllegalStateException("InventoryVehicleRenderer.renderSails not found");

        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m0 && m0.owner.equals("java/util/List") && m0.name.equals("stream")) {
                AbstractInsnNode n1 = nextReal(m0);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null;
                if (n1 instanceof MethodInsnNode m1 && m1.name.equals("findFirst")
                    && n2 instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/world/item/ItemStack") && fi.name.equals("EMPTY")
                    && n3 instanceof MethodInsnNode m3 && m3.owner.equals("java/util/Optional") && m3.name.equals("orElse")
                    && n4 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("net/minecraft/world/item/ItemStack")) {
                    mn.instructions.insertBefore(m0, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$firstStack",
                        "(Ljava/util/List;)Lnet/minecraft/world/item/ItemStack;", false));
                    removeRange(mn.instructions, m0, n4);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) throw new IllegalStateException("InventoryVehicleRenderer.renderSails stream pattern not found");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$firstStack", "(Ljava/util/List;)Lnet/minecraft/world/item/ItemStack;", null, null);
        InsnList il = h.instructions;
        LabelNode lEmpty = new LabelNode();
        LabelNode lOk = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/List"}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lOk);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/List"}, 1, new Object[]{"net/minecraft/world/item/ItemStack"}));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    // 1c. OverlayRenderer.renderLine: replace IntStream.range().iterator() with plain primitive loops
    private static boolean patchOverlayRenderer(ClassNode cn) {
        final String desc = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIIIIZZ)V";
        MethodNode mn = findMethod(cn, "renderLine", desc);
        if (mn == null) throw new IllegalStateException("OverlayRenderer.renderLine not found");

        boolean hasIntStream = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/stream/IntStream")) {
                hasIntStream = true;
                break;
            }
        }
        if (!hasIntStream) return false;

        final String gg = "net/minecraft/client/gui/GuiGraphicsExtractor";
        final Object[] fBase = new Object[]{gg, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        final Object[] f10 = new Object[]{gg, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        final Object[] f11 = new Object[]{gg, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        final Object[] f12 = new Object[]{gg, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        final Object[] f13 = new Object[]{gg, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        final Object[] f14 = new Object[]{gg, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;

        LabelNode lHoriz = new LabelNode();
        LabelNode lEnd = new LabelNode();

        // if (Math.abs(y2 - y1) > Math.abs(x2 - x1))
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lHoriz));

        // --- Vertical-major branch ---
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        LabelNode lvS1 = new LabelNode(), lvS2 = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lvS1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lvS2));
        il.add(lvS1);
        il.add(new FrameNode(Opcodes.F_FULL, 10, f10, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(lvS2);
        il.add(new FrameNode(Opcodes.F_FULL, 10, f10, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        LabelNode lvE1 = new LabelNode(), lvE2 = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lvE1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.GOTO, lvE2));
        il.add(lvE1);
        il.add(new FrameNode(Opcodes.F_FULL, 11, f11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(lvE2);
        il.add(new FrameNode(Opcodes.F_FULL, 11, f11, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));

        // Fast path: if (start == end && !dashed)
        LabelNode lvLoopInit = new LabelNode(), lvFastNoShadow = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lvLoopInit));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNE, lvLoopInit));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lvFastNoShadow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 127)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/ARGB", "color", "(IIII)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gg, "fill", "(IIIII)V", false));
        il.add(lvFastNoShadow);
        il.add(new FrameNode(Opcodes.F_FULL, 12, f12, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gg, "fill", "(IIIII)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        // Vertical primitive loop: for (int y = min; y <= max; y++)
        LabelNode lvCond = new LabelNode(), lvDraw = new LabelNode(), lvNoShadow = new LabelNode(), lvStep = new LabelNode();
        il.add(lvLoopInit);
        il.add(new FrameNode(Opcodes.F_FULL, 12, f12, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(lvCond);
        il.add(new FrameNode(Opcodes.F_FULL, 13, f13, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEnd));
        // x = start + (int)((float)(end - start) * ((float)(y - min) / (float)(max - min)))
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11)); il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new InsnNode(Opcodes.I2F));
        il.add(new InsnNode(Opcodes.FDIV));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new InsnNode(Opcodes.F2I));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lvDraw));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lvStep));
        il.add(lvDraw);
        il.add(new FrameNode(Opcodes.F_FULL, 14, f14, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lvNoShadow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 127)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/ARGB", "color", "(IIII)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gg, "fill", "(IIIII)V", false));
        il.add(lvNoShadow);
        il.add(new FrameNode(Opcodes.F_FULL, 14, f14, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gg, "fill", "(IIIII)V", false));
        il.add(lvStep);
        il.add(new FrameNode(Opcodes.F_FULL, 13, f13, 0, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lvCond));

        // --- Horizontal-major branch ---
        il.add(lHoriz);
        il.add(new FrameNode(Opcodes.F_FULL, 8, fBase, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        LabelNode lhS1 = new LabelNode(), lhS2 = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lhS1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.GOTO, lhS2));
        il.add(lhS1);
        il.add(new FrameNode(Opcodes.F_FULL, 10, f10, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(lhS2);
        il.add(new FrameNode(Opcodes.F_FULL, 10, f10, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        LabelNode lhE1 = new LabelNode(), lhE2 = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lhE1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, lhE2));
        il.add(lhE1);
        il.add(new FrameNode(Opcodes.F_FULL, 11, f11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(lhE2);
        il.add(new FrameNode(Opcodes.F_FULL, 11, f11, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));

        // Fast path: if (start == end && !dashed)
        LabelNode lhLoopInit = new LabelNode(), lhFastNoShadow = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lhLoopInit));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNE, lhLoopInit));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lhFastNoShadow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 127)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/ARGB", "color", "(IIII)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gg, "fill", "(IIIII)V", false));
        il.add(lhFastNoShadow);
        il.add(new FrameNode(Opcodes.F_FULL, 12, f12, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gg, "fill", "(IIIII)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        // Horizontal primitive loop: for (int x = min; x <= max; x++)
        LabelNode lhCond = new LabelNode(), lhDraw = new LabelNode(), lhNoShadow = new LabelNode(), lhStep = new LabelNode();
        il.add(lhLoopInit);
        il.add(new FrameNode(Opcodes.F_FULL, 12, f12, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(lhCond);
        il.add(new FrameNode(Opcodes.F_FULL, 13, f13, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEnd));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11)); il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new InsnNode(Opcodes.I2F));
        il.add(new InsnNode(Opcodes.FDIV));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new InsnNode(Opcodes.F2I));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lhDraw));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lhStep));
        il.add(lhDraw);
        il.add(new FrameNode(Opcodes.F_FULL, 14, f14, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lhNoShadow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 127)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/ARGB", "color", "(IIII)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gg, "fill", "(IIIII)V", false));
        il.add(lhNoShadow);
        il.add(new FrameNode(Opcodes.F_FULL, 14, f14, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gg, "fill", "(IIIII)V", false));
        il.add(lhStep);
        il.add(new FrameNode(Opcodes.F_FULL, 13, f13, 0, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lhCond));

        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_FULL, 8, fBase, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // 1d. TickScheduler.tickLevel: get() fast-path + zero-alloc active-entity loop
    private static boolean patchTickScheduler(ClassNode cn) {
        if (hasMethod(cn, "oalgo$getOrCreateLevelData")) return false;
        MethodNode mn = findMethod(cn, "tickLevel", "(Lnet/minecraft/server/level/ServerLevel;)V");
        if (mn == null) throw new IllegalStateException("TickScheduler.tickLevel not found");

        final String ldType = "net/conczin/immersive_optimization/TickScheduler$LevelData";
        final String idType = "net/minecraft/resources/Identifier";
        boolean rA = false, rB = false;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (!rA && n instanceof InvokeDynamicInsnNode indy && indy.name.equals("apply")
                && indy.desc.equals("()Ljava/util/function/Function;")) {
                AbstractInsnNode n1 = nextReal(indy);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("computeIfAbsent")
                    && n2 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(ldType)) {
                    next = n2.getNext();
                    mn.instructions.insertBefore(indy, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$getOrCreateLevelData",
                        "(Ljava/util/Map;L" + idType + ";)L" + ldType + ";", false));
                    removeRange(mn.instructions, indy, n2);
                    rA = true;
                }
            } else if (!rB && n instanceof InvokeDynamicInsnNode indy && indy.name.equals("accept")
                && indy.desc.contains("TickScheduler$LevelData")) {
                AbstractInsnNode n1 = nextReal(indy);
                if (n1 instanceof MethodInsnNode mi && mi.owner.equals("it/unimi/dsi/fastutil/objects/ObjectCollection")
                    && mi.name.equals("forEach")) {
                    next = n1.getNext();
                    mn.instructions.insertBefore(indy, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$forEachActive",
                        "(Lit/unimi/dsi/fastutil/objects/ObjectCollection;L" + cn.name + ";L" + ldType
                        + ";Lnet/minecraft/server/level/ServerLevel;Lit/unimi/dsi/fastutil/ints/Int2IntOpenHashMap;)V",
                        false));
                    removeRange(mn.instructions, indy, n1);
                    rB = true;
                }
            }
            n = next;
        }
        if (!rA || !rB) {
            throw new IllegalStateException("TickScheduler.tickLevel patterns not found: rA=" + rA + " rB=" + rB);
        }

        // Helper A: oalgo$getOrCreateLevelData(Map, Identifier)LevelData
        MethodNode hA = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getOrCreateLevelData", "(Ljava/util/Map;L" + idType + ";)L" + ldType + ";", null, null);
        InsnList ilA = hA.instructions;
        LabelNode lRet = new LabelNode();
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilA.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        ilA.add(new TypeInsnNode(Opcodes.CHECKCAST, ldType));
        ilA.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ilA.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        ilA.add(new TypeInsnNode(Opcodes.NEW, ldType));
        ilA.add(new InsnNode(Opcodes.DUP));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilA.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ldType, "<init>", "(L" + idType + ";)V", false));
        ilA.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ilA.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        ilA.add(new TypeInsnNode(Opcodes.CHECKCAST, ldType));
        ilA.add(new InsnNode(Opcodes.DUP));
        LabelNode lKeep = new LabelNode();
        ilA.add(new JumpInsnNode(Opcodes.IFNULL, lKeep));
        ilA.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ilA.add(new JumpInsnNode(Opcodes.GOTO, lRet));
        ilA.add(lKeep);
        ilA.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Map", idType, ldType}, 1, new Object[]{ldType}));
        ilA.add(new InsnNode(Opcodes.POP));
        ilA.add(lRet);
        ilA.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Map", idType, ldType}, 0, new Object[]{}));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ilA.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hA);

        // Helper B: oalgo$forEachActive(ObjectCollection, TickScheduler, LevelData, ServerLevel, Int2IntOpenHashMap)V
        MethodNode hB = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$forEachActive",
            "(Lit/unimi/dsi/fastutil/objects/ObjectCollection;L" + cn.name + ";L" + ldType
            + ";Lnet/minecraft/server/level/ServerLevel;Lit/unimi/dsi/fastutil/ints/Int2IntOpenHashMap;)V",
            null, null);
        InsnList ilB = hB.instructions;
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        Object[] fB = new Object[]{
            "it/unimi/dsi/fastutil/objects/ObjectCollection",
            cn.name, ldType,
            "net/minecraft/server/level/ServerLevel",
            "it/unimi/dsi/fastutil/ints/Int2IntOpenHashMap",
            "java/util/Iterator"
        };
        ilB.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilB.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/ObjectCollection", "iterator", "()Lit/unimi/dsi/fastutil/objects/ObjectIterator;", true));
        ilB.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ilB.add(lLoop);
        ilB.add(new FrameNode(Opcodes.F_FULL, 6, fB, 0, new Object[]{}));
        ilB.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ilB.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ilB.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        ilB.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilB.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ilB.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ilB.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ilB.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ilB.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ilB.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
        ilB.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "lambda$tickLevel$0",
            "(L" + ldType + ";Lnet/minecraft/server/level/ServerLevel;Lit/unimi/dsi/fastutil/ints/Int2IntOpenHashMap;Lnet/minecraft/world/entity/Entity;)V", false));
        ilB.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        ilB.add(lDone);
        ilB.add(new FrameNode(Opcodes.F_FULL, 6, fB, 0, new Object[]{}));
        ilB.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(hB);
        return true;
    }

    // 1e. RedstoneSheep.tick: items.stream().map(ItemStack::copy).toList()
    private static boolean patchRedstoneSheep(ClassNode cn) {
        if (hasMethod(cn, "oalgo$s50CopyStacks")) return false;
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("RedstoneSheep.tick not found");

        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m0 && m0.owner.equals("java/util/List") && m0.name.equals("stream")) {
                AbstractInsnNode n1 = nextReal(m0);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                if (n1 instanceof InvokeDynamicInsnNode indy && indy.name.equals("apply")
                    && n2 instanceof MethodInsnNode m2 && m2.owner.equals("java/util/stream/Stream") && m2.name.equals("map")
                    && n3 instanceof MethodInsnNode m3 && m3.owner.equals("java/util/stream/Stream") && m3.name.equals("toList")) {
                    mn.instructions.insertBefore(m0, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$s50CopyStacks", "(Ljava/util/List;)Ljava/util/List;", false));
                    removeRange(mn.instructions, m0, n3);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) throw new IllegalStateException("RedstoneSheep.tick stream copy pattern not found");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$s50CopyStacks", "(Ljava/util/List;)Ljava/util/List;", null, null);
        InsnList il = h.instructions;
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        Object[] f = new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER};
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 4, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 4, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    // -----------------------------------------------------------------------
    // 2. Immersive-Vehicles-26.4-24.0.0.jar
    // -----------------------------------------------------------------------

    private static boolean patchInterfaceRender(ClassNode cn) {
        if (hasMethod(cn, "oalgo$getOrCreateRenderType")) return false;
        MethodNode mn = findMethod(cn, "renderVertices", "(Lminecrafttransportsimulator/rendering/RenderableData;Z)V");
        if (mn == null) throw new IllegalStateException("InterfaceRender.renderVertices not found");

        final String rtType = "net/minecraft/client/renderer/rendertype/RenderType";
        final String rdType = "minecrafttransportsimulator/rendering/RenderableData";
        final String chmType = "java/util/concurrent/ConcurrentHashMap";
        final String seqMapType = "java/util/SequencedMap";
        final String bbbType = "com/mojang/blaze3d/vertex/ByteBufferBuilder";

        boolean rA = false, rB = false, rC = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (!rA && n instanceof InvokeDynamicInsnNode indy && indy.name.equals("apply")
                && indy.desc.equals("(Ljava/lang/String;L" + rdType + ";)Ljava/util/function/Function;")) {
                AbstractInsnNode n1 = nextReal(indy);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 instanceof MethodInsnNode mi && mi.owner.equals(chmType) && mi.name.equals("computeIfAbsent")
                    && n2 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(rtType)) {
                    next = n2.getNext();
                    mn.instructions.insertBefore(indy, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$getOrCreateRenderType",
                        "(L" + chmType + ";Ljava/lang/String;Ljava/lang/String;L" + rdType + ";)L" + rtType + ";", false));
                    removeRange(mn.instructions, indy, n2);
                    rA = true;
                }
            } else if (n instanceof InvokeDynamicInsnNode indy && indy.name.equals("apply")
                && indy.desc.equals("()Ljava/util/function/Function;")) {
                AbstractInsnNode n1 = nextReal(indy);
                if (n1 instanceof MethodInsnNode mi && mi.owner.equals(seqMapType) && mi.name.equals("computeIfAbsent")) {
                    // Check which lambda it targets via bsmArgs[1]
                    if (indy.bsmArgs != null && indy.bsmArgs.length >= 2 && indy.bsmArgs[1] instanceof Handle h) {
                        if (!rB && h.getName().equals("lambda$renderVertices$1")) {
                            next = n1.getNext();
                            mn.instructions.insertBefore(indy, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, cn.name, "oalgo$ensureGuiBuffer",
                                "(L" + seqMapType + ";L" + rtType + ";)Ljava/lang/Object;", false));
                            removeRange(mn.instructions, indy, n1);
                            rB = true;
                        } else if (!rC && h.getName().equals("lambda$renderVertices$2")) {
                            next = n1.getNext();
                            mn.instructions.insertBefore(indy, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, cn.name, "oalgo$ensureFastBuffer",
                                "(L" + seqMapType + ";L" + rtType + ";)Ljava/lang/Object;", false));
                            removeRange(mn.instructions, indy, n1);
                            rC = true;
                        }
                    }
                }
            }
            n = next;
        }
        if (!rA || !rB || !rC) {
            throw new IllegalStateException("InterfaceRender patterns missing: rA=" + rA + " rB=" + rB + " rC=" + rC);
        }

        // Helper A: oalgo$getOrCreateRenderType(CHM, cacheKey, baseKey, data)RenderType
        MethodNode hA = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getOrCreateRenderType",
            "(L" + chmType + ";Ljava/lang/String;Ljava/lang/String;L" + rdType + ";)L" + rtType + ";", null, null);
        InsnList ilA = hA.instructions;
        LabelNode lHit = new LabelNode(), lKeep = new LabelNode();
        Object[] fA = new Object[]{chmType, "java/lang/String", "java/lang/String", rdType, rtType};
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilA.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chmType, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ilA.add(new TypeInsnNode(Opcodes.CHECKCAST, rtType));
        ilA.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ilA.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilA.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$renderVertices$0",
            "(Ljava/lang/String;L" + rdType + ";Ljava/lang/String;)L" + rtType + ";", false));
        ilA.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ilA.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chmType, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        ilA.add(new TypeInsnNode(Opcodes.CHECKCAST, rtType));
        ilA.add(new InsnNode(Opcodes.DUP));
        ilA.add(new JumpInsnNode(Opcodes.IFNULL, lKeep));
        ilA.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ilA.add(new JumpInsnNode(Opcodes.GOTO, lHit));
        ilA.add(lKeep);
        ilA.add(new FrameNode(Opcodes.F_FULL, 5, fA, 1, new Object[]{rtType}));
        ilA.add(new InsnNode(Opcodes.POP));
        ilA.add(lHit);
        ilA.add(new FrameNode(Opcodes.F_FULL, 5, fA, 0, new Object[]{}));
        ilA.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ilA.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hA);

        // Helpers B & C: oalgo$ensureGuiBuffer & oalgo$ensureFastBuffer
        addEnsureBufferHelper(cn, "oalgo$ensureGuiBuffer", "lambda$renderVertices$1", seqMapType, rtType, bbbType);
        addEnsureBufferHelper(cn, "oalgo$ensureFastBuffer", "lambda$renderVertices$2", seqMapType, rtType, bbbType);
        return true;
    }

    private static void addEnsureBufferHelper(ClassNode cn, String name, String targetLambda,
                                              String seqMapType, String rtType, String bbbType) {
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            name, "(L" + seqMapType + ";L" + rtType + ";)Ljava/lang/Object;", null, null);
        InsnList il = h.instructions;
        LabelNode lHit = new LabelNode();
        Object[] f = new Object[]{seqMapType, rtType, "java/lang/Object"};
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, seqMapType, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, targetLambda, "(L" + rtType + ";)L" + bbbType + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, seqMapType, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lHit);
        il.add(new FrameNode(Opcodes.F_FULL, 3, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
    }

    // -----------------------------------------------------------------------
    // 3. FarmersDelight-Suite-26.4.jar
    // -----------------------------------------------------------------------

    // 3a. UbesDelight Configuration.isFoodEffectTooltip: guard CLIENT_SPEC.isLoaded()
    private static boolean patchUbesConfiguration(ClassNode cn) {
        MethodNode mn = findMethod(cn, "isFoodEffectTooltip", "()Z");
        if (mn == null) throw new IllegalStateException("Configuration.isFoodEffectTooltip not found");
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isLoaded")) return false;
        }
        final String specType = "net/neoforged/neoforge/common/ModConfigSpec";
        final String bvType = "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue";
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lDef = new LabelNode(), lEnd = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "CLIENT_SPEC", "L" + specType + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, specType, "isLoaded", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDef));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "IS_FOOD_EFFECT_TOOLTIP", "L" + bvType + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bvType, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lEnd));
        il.add(lDef);
        il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "IS_FOOD_EFFECT_TOOLTIP", "L" + bvType + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bvType, "getDefault", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Boolean"}));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // Generic isLoaded/hasChunkAt guard for getBlockState calls in a method
    private static boolean patchLoadedGetBlockState(ClassNode cn, String methodName, String methodDesc,
                                                    String levelType, String checkMethod, boolean isInterface) {
        if (hasMethod(cn, "oalgo$getLoadedState")) return false;
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) throw new IllegalStateException(cn.name + "." + methodName + " not found");

        String getStateDesc = "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";";
        String helperDesc = "(L" + levelType + ";L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";";
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(levelType)
                && mi.name.equals("getBlockState") && mi.desc.equals(getStateDesc)) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$getLoadedState";
                mi.desc = helperDesc;
                mi.itf = false;
                count++;
            }
        }
        if (count == 0) throw new IllegalStateException("No " + levelType + ".getBlockState in " + cn.name + "." + methodName);

        addLoadedStateHelper(cn, levelType, checkMethod, isInterface);
        return true;
    }

    private static void addLoadedStateHelper(ClassNode cn, String levelType, String checkMethod, boolean isInterface) {
        String getStateDesc = "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";";
        String helperDesc = "(L" + levelType + ";L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";";
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getLoadedState", helperDesc, null, null);
        InsnList il = h.instructions;
        LabelNode lUnloaded = new LabelNode();
        int invokeOp = isInterface ? Opcodes.INVOKEINTERFACE : Opcodes.INVOKEVIRTUAL;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(invokeOp, levelType, checkMethod, "(L" + BLOCK_POS + ";)Z", isInterface));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUnloaded));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(invokeOp, levelType, "getBlockState", getStateDesc, isInterface));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lUnloaded);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{levelType, BLOCK_POS}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "Lnet/minecraft/world/level/block/Block;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()L" + BLOCK_STATE + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
    }

    // 3b. OrganicCompostBlock: guard both ServerLevel.getBlockState AND ServerLevel.getBrightness
    private static boolean patchOrganicCompost(ClassNode cn) {
        if (hasMethod(cn, "oalgo$getLoadedState")) return false;
        MethodNode mn = findMethod(cn, "randomTick", null);
        if (mn == null) throw new IllegalStateException("OrganicCompostBlock.randomTick not found");

        final String sl = "net/minecraft/server/level/ServerLevel";
        final String ll = "net/minecraft/world/level/LightLayer";
        int gs = 0, gb = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(sl)) {
                if (mi.name.equals("getBlockState") && mi.desc.equals("(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";")) {
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$getLoadedState";
                    mi.desc = "(L" + sl + ";L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";";
                    mi.itf = false;
                    gs++;
                } else if (mi.name.equals("getBrightness") && mi.desc.equals("(L" + ll + ";L" + BLOCK_POS + ";)I")) {
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$getLoadedBrightness";
                    mi.desc = "(L" + sl + ";L" + ll + ";L" + BLOCK_POS + ";)I";
                    mi.itf = false;
                    gb++;
                }
            }
        }
        if (gs == 0 || gb == 0) {
            throw new IllegalStateException("OrganicCompostBlock calls missing: gs=" + gs + " gb=" + gb);
        }
        addLoadedStateHelper(cn, sl, "isLoaded", false);

        MethodNode hb = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getLoadedBrightness", "(L" + sl + ";L" + ll + ";L" + BLOCK_POS + ";)I", null, null);
        InsnList il = hb.instructions;
        LabelNode lUnloaded = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, sl, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUnloaded));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, sl, "getBrightness", "(L" + ll + ";L" + BLOCK_POS + ";)I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lUnloaded);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{sl, ll, BLOCK_POS}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hb);
        return true;
    }

    // 3c. BlazierBlockEntity.cookTick: throttle setChanged to 1Hz + immediate on finish
    private static boolean patchBlazierBlockEntity(ClassNode cn) {
        if (hasMethod(cn, "oalgo$onCookProgress")) return false;
        MethodNode mn = findMethod(cn, "cookTick", null);
        if (mn == null) throw new IllegalStateException("BlazierBlockEntity.cookTick not found");

        boolean removedUncond = false;
        boolean addedProgress = false;
        boolean addedFinish = false;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            // 1. Remove unconditional ICONST_1; ISTORE 6 immediately after ASTORE 9 (ServerLevel)
            if (!removedUncond && n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 9) {
                AbstractInsnNode n1 = nextReal(v);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1
                    && n2 instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ISTORE && vs.var == 6) {
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    removedUncond = true;
                }
            }
            // 2. After IADD; IASTORE (cookingProgress[slot]++), update changed = oalgo$onCookProgress(changed, cookingProgress[slot])
            if (!addedProgress && n.getOpcode() == Opcodes.IASTORE) {
                AbstractInsnNode prev = n.getPrevious();
                if (prev != null && prev.getOpcode() == Opcodes.IADD) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cookingProgress", "[I"));
                    ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
                    ins.add(new InsnNode(Opcodes.IALOAD));
                    ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$onCookProgress", "(ZI)Z", false));
                    ins.add(new VarInsnNode(Opcodes.ISTORE, 6));
                    mn.instructions.insert(n, ins);
                    addedProgress = true;
                }
            }
            // 3. Right before Level.sendBlockUpdated on finish, set changed = true
            if (!addedFinish && n instanceof MethodInsnNode mi && mi.name.equals("sendBlockUpdated")) {
                InsnList ins = new InsnList();
                ins.add(new InsnNode(Opcodes.ICONST_1));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 6));
                mn.instructions.insert(mi, ins);
                addedFinish = true;
            }
        }
        if (!removedUncond || !addedProgress || !addedFinish) {
            throw new IllegalStateException("BlazierBlockEntity.cookTick patch incomplete: "
                + removedUncond + "/" + addedProgress + "/" + addedFinish);
        }

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$onCookProgress", "(ZI)Z", null, null);
        InsnList il = h.instructions;
        LabelNode lTrue = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        il.add(new InsnNode(Opcodes.IREM));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTrue));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lTrue);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return true;
    }

    // 3d. CounterBlock: cache the 2 uncached Block.box calls in getShape
    private static boolean patchCounterBlock(ClassNode cn) {
        if (hasMethod(cn, "oalgo$upShape")) return false;
        MethodNode mn = findMethod(cn, "getShape", SHAPE_DESC);
        if (mn == null) throw new IllegalStateException("CounterBlock.getShape not found");

        int idx = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && mi.name.equals("box") && mi.desc.equals("(DDDDDD)L" + VOXEL_SHAPE + ";")) {
                mi.owner = cn.name;
                mi.name = (idx == 0) ? "oalgo$upShape" : "oalgo$fullShape";
                mi.itf = false;
                idx++;
            }
        }
        if (idx != 2) throw new IllegalStateException("CounterBlock.getShape expected 2 Block.box calls, got " + idx);

        addCachedBoxHelper(cn, "oalgo$upShape", "oalgo$upShapeCache");
        addCachedBoxHelper(cn, "oalgo$fullShape", "oalgo$fullShapeCache");
        return true;
    }

    private static void addCachedBoxHelper(ClassNode cn, String methodName, String fieldName) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            fieldName, "L" + VOXEL_SHAPE + ";", null, null));
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            methodName, "(DDDDDD)L" + VOXEL_SHAPE + ";", null, null);
        InsnList il = h.instructions;
        LabelNode lRet = new LabelNode();
        Object[] f = new Object[]{Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, VOXEL_SHAPE};
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, "L" + VOXEL_SHAPE + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        il.add(new VarInsnNode(Opcodes.DLOAD, 0));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new VarInsnNode(Opcodes.DLOAD, 4));
        il.add(new VarInsnNode(Opcodes.DLOAD, 6));
        il.add(new VarInsnNode(Opcodes.DLOAD, 8));
        il.add(new VarInsnNode(Opcodes.DLOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Block", "box",
            "(DDDDDD)L" + VOXEL_SHAPE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "L" + VOXEL_SHAPE + ";"));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 7, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
    }

    // -----------------------------------------------------------------------
    // 4. LetsDo-Suite-26.4.jar
    // -----------------------------------------------------------------------

    // 4a. StorageBlockEntityRenderer: HashMap -> ConcurrentHashMap
    private static boolean patchStorageBlockEntityRenderer(ClassNode cn) {
        FieldNode target = null;
        for (FieldNode f : cn.fields) {
            if (f.name.equals("STORAGE_TYPES")) {
                target = f;
                break;
            }
        }
        if (target == null) throw new IllegalStateException("STORAGE_TYPES field not found");
        if (target.desc.equals("Ljava/util/concurrent/ConcurrentHashMap;")) return false;

        target.desc = "Ljava/util/concurrent/ConcurrentHashMap;";
        if (target.signature != null) {
            target.signature = target.signature.replace("Ljava/util/HashMap<", "Ljava/util/concurrent/ConcurrentHashMap<");
        }
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof FieldInsnNode fi && fi.name.equals("STORAGE_TYPES") && fi.owner.equals(cn.name)) {
                    fi.desc = "Ljava/util/concurrent/ConcurrentHashMap;";
                } else if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")) {
                    ti.desc = "java/util/concurrent/ConcurrentHashMap";
                } else if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/HashMap")) {
                    mi.owner = "java/util/concurrent/ConcurrentHashMap";
                } else if (n instanceof FrameNode fn) {
                    replaceFrameType(fn.local, "java/util/HashMap", "java/util/concurrent/ConcurrentHashMap");
                    replaceFrameType(fn.stack, "java/util/HashMap", "java/util/concurrent/ConcurrentHashMap");
                }
            }
        }
        return true;
    }

    private static void replaceFrameType(List<Object> list, String from, String to) {
        if (list == null) return;
        for (int i = 0; i < list.size(); i++) {
            if (from.equals(list.get(i))) list.set(i, to);
        }
    }

    // 4b. herbalbrews PlatformHelperImpl: guard all 7 config getters with COMMON_CONFIG.isLoaded()
    private static boolean patchHerbalBrewsPlatform(ClassNode cn) {
        if (hasMethod(cn, "oalgo$getBool")) return false;
        final String cfgClass = "net/satisfy/herbalbrews/neoforge/config/HerbalBrewsNeoForgeConfig";
        final String specType = "net/neoforged/neoforge/common/ModConfigSpec";
        final String bvType = "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue";
        final String ivType = "net/neoforged/neoforge/common/ModConfigSpec$IntValue";

        int patched = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("<init>") || mn.name.equals("<clinit>")) continue;
            if (mn.desc.equals("()Z") || mn.desc.equals("()I")) {
                FieldInsnNode cfgField = null;
                for (AbstractInsnNode n : mn.instructions) {
                    if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.owner.equals(cfgClass)) {
                        cfgField = fi;
                        break;
                    }
                }
                if (cfgField != null) {
                    mn.instructions.clear();
                    mn.tryCatchBlocks.clear();
                    mn.localVariables = null;
                    mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cfgClass, cfgField.name, cfgField.desc));
                    if (mn.desc.equals("()Z")) {
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getBool", "(L" + bvType + ";)Z", false));
                        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
                    } else {
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getInt", "(L" + ivType + ";)I", false));
                        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
                    }
                    patched++;
                }
            }
        }
        if (patched != 7) throw new IllegalStateException("PlatformHelperImpl expected 7 config getters, patched " + patched);

        // oalgo$getBool
        MethodNode hb = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getBool", "(L" + bvType + ";)Z", null, null);
        InsnList ilB = hb.instructions;
        LabelNode lbDef = new LabelNode(), lbEnd = new LabelNode();
        ilB.add(new FieldInsnNode(Opcodes.GETSTATIC, cfgClass, "COMMON_CONFIG", "L" + specType + ";"));
        ilB.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, specType, "isLoaded", "()Z", false));
        ilB.add(new JumpInsnNode(Opcodes.IFEQ, lbDef));
        ilB.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilB.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bvType, "get", "()Ljava/lang/Object;", false));
        ilB.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        ilB.add(new JumpInsnNode(Opcodes.GOTO, lbEnd));
        ilB.add(lbDef);
        ilB.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{bvType}, 0, new Object[]{}));
        ilB.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilB.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bvType, "getDefault", "()Ljava/lang/Object;", false));
        ilB.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        ilB.add(lbEnd);
        ilB.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{bvType}, 1, new Object[]{"java/lang/Boolean"}));
        ilB.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        ilB.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hb);

        // oalgo$getInt
        MethodNode hi = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getInt", "(L" + ivType + ";)I", null, null);
        InsnList ilI = hi.instructions;
        LabelNode liDef = new LabelNode(), liEnd = new LabelNode();
        ilI.add(new FieldInsnNode(Opcodes.GETSTATIC, cfgClass, "COMMON_CONFIG", "L" + specType + ";"));
        ilI.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, specType, "isLoaded", "()Z", false));
        ilI.add(new JumpInsnNode(Opcodes.IFEQ, liDef));
        ilI.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilI.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ivType, "get", "()Ljava/lang/Object;", false));
        ilI.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        ilI.add(new JumpInsnNode(Opcodes.GOTO, liEnd));
        ilI.add(liDef);
        ilI.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ivType}, 0, new Object[]{}));
        ilI.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilI.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ivType, "getDefault", "()Ljava/lang/Object;", false));
        ilI.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        ilI.add(liEnd);
        ilI.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ivType}, 1, new Object[]{"java/lang/Integer"}));
        ilI.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        ilI.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hi);
        return true;
    }

    // 4c. RedWolfTrophyBlock.useWithoutItem: replace 274k-block betweenClosedStream with isLoaded loop
    private static boolean patchRedWolfTrophy(ClassNode cn) {
        if (hasMethod(cn, "oalgo$findGlowingPositions")) return false;
        MethodNode mn = findMethod(cn, "useWithoutItem", null);
        if (mn == null) throw new IllegalStateException("RedWolfTrophyBlock.useWithoutItem not found");

        final String aabb = "net/minecraft/world/phys/AABB";
        final String level = "net/minecraft/world/level/Level";
        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m0 && m0.owner.equals(BLOCK_POS) && m0.name.equals("betweenClosedStream")
                && m0.desc.equals("(L" + aabb + ";)Ljava/util/stream/Stream;")) {
                AbstractInsnNode n1 = nextReal(m0); // invokedynamic map
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null; // Stream.map
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // ALOAD 2 (level)
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null; // invokedynamic filter
                AbstractInsnNode n5 = n4 != null ? nextReal(n4) : null; // Stream.filter
                AbstractInsnNode n6 = n5 != null ? nextReal(n5) : null; // Stream.toList
                if (n1 instanceof InvokeDynamicInsnNode
                    && n2 instanceof MethodInsnNode m2 && m2.name.equals("map")
                    && n3 instanceof VarInsnNode vl && vl.getOpcode() == Opcodes.ALOAD
                    && n4 instanceof InvokeDynamicInsnNode
                    && n5 instanceof MethodInsnNode m5 && m5.name.equals("filter")
                    && n6 instanceof MethodInsnNode m6 && m6.name.equals("toList")) {
                    // Stack at m0 has [AABB]; push Level (vl.var) and call oalgo$findGlowingPositions(AABB, Level)List
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, vl.var));
                    ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$findGlowingPositions",
                        "(L" + aabb + ";L" + level + ";)Ljava/util/List;", false));
                    mn.instructions.insertBefore(m0, ins);
                    removeRange(mn.instructions, m0, n6);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) throw new IllegalStateException("RedWolfTrophyBlock betweenClosedStream pattern not found");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$findGlowingPositions", "(L" + aabb + ";L" + level + ";)Ljava/util/List;", null, null);
        InsnList il = h.instructions;
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        Object[] f = new Object[]{aabb, level, "java/util/ArrayList", "java/util/Iterator"};
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_POS, "betweenClosed", "(L" + aabb + ";)Ljava/lang/Iterable;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 4, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, level, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$useWithoutItem$0", "(L" + level + ";L" + BLOCK_POS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "immutable", "()L" + BLOCK_POS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 4, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    // 4d. RottenLogBlockEntity.tick: throttle spreadCooldown setChanged() to every 20 ticks
    private static boolean patchRottenLog(ClassNode cn) {
        if (hasMethod(cn, "oalgo$setChangedThrottled")) return false;
        MethodNode mn = findMethod(cn, "tick", null);
        if (mn == null) throw new IllegalStateException("RottenLogBlockEntity.tick not found");

        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("spreadCooldown")) {
                // Only the decrement branch (followed by ALOAD 3; INVOKEVIRTUAL setChanged; RETURN)
                AbstractInsnNode n1 = nextReal(fi);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                if (n1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD
                    && n2 instanceof MethodInsnNode mi && mi.name.equals("setChanged") && mi.desc.equals("()V")
                    && n3 != null && n3.getOpcode() == Opcodes.RETURN) {
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$setChangedThrottled";
                    mi.desc = "(L" + cn.name + ";)V";
                    mi.itf = false;
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) throw new IllegalStateException("RottenLogBlockEntity.tick spreadCooldown setChanged not found");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$setChangedThrottled", "(L" + cn.name + ";)V", null, null);
        InsnList il = h.instructions;
        LabelNode lSkip = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "spreadCooldown", "I"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        il.add(new InsnNode(Opcodes.IREM));
        il.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setChanged", "()V", false));
        il.add(lSkip);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return true;
    }

    // 4e. StoveBlockRenderer.renderSlots: Arrays.stream(slots).filter(...).count() -> oalgo$countNonEmpty
    private static boolean patchStoveBlockRenderer(ClassNode cn) {
        if (hasMethod(cn, "oalgo$countNonEmpty")) return false;
        MethodNode mn = findMethod(cn, "renderSlots", null);
        if (mn == null) throw new IllegalStateException("StoveBlockRenderer.renderSlots not found");

        final String beType = "net/satisfy/farm_and_charm/core/block/entity/StoveBlockEntity";
        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m0 && m0.owner.equals("java/util/Arrays") && m0.name.equals("stream")
                && m0.desc.equals("([I)Ljava/util/stream/IntStream;")) {
                AbstractInsnNode n1 = nextReal(m0); // ALOAD 1 (be)
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null; // invokedynamic
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // filter
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null; // count
                AbstractInsnNode n5 = n4 != null ? nextReal(n4) : null; // L2I
                if (n1 instanceof VarInsnNode vbe && vbe.getOpcode() == Opcodes.ALOAD
                    && n2 instanceof InvokeDynamicInsnNode
                    && n3 instanceof MethodInsnNode m3 && m3.name.equals("filter")
                    && n4 instanceof MethodInsnNode m4 && m4.name.equals("count")
                    && n5 != null && n5.getOpcode() == Opcodes.L2I) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, vbe.var));
                    ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$countNonEmpty", "([IL" + beType + ";)I", false));
                    mn.instructions.insertBefore(m0, ins);
                    removeRange(mn.instructions, m0, n5);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) throw new IllegalStateException("StoveBlockRenderer.renderSlots stream pattern not found");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$countNonEmpty", "([IL" + beType + ";)I", null, null);
        InsnList il = h.instructions;
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        Object[] f = new Object[]{"[I", beType, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2)); // count
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // i
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 4, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, beType, "getItem", "(I)Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        il.add(new IincInsnNode(2, 1));
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_FULL, 4, f, 0, new Object[]{}));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 4, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return true;
    }

    // 4f. BottleRenderer.render: insertTimes.computeIfAbsent(be, this::lambda$render$0) -> get() fast-path
    private static boolean patchBottleRenderer(ClassNode cn) {
        if (hasMethod(cn, "oalgo$getOrCreateTimes")) return false;
        MethodNode mn = findMethod(cn, "render", null);
        if (mn == null) throw new IllegalStateException("BottleRenderer.render not found");

        final String sbeType = "net/satisfy/foundation/storage/StorageBlockEntity";
        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy && indy.name.equals("apply")
                && indy.desc.equals("(L" + cn.name + ";)Ljava/util/function/Function;")) {
                AbstractInsnNode n1 = nextReal(indy);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("computeIfAbsent")
                    && n2 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("[J")) {
                    // Stack before indy: [Map(insertTimes), StorageBlockEntity(be), BottleRenderer(this)]
                    mn.instructions.insertBefore(indy, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$getOrCreateTimes",
                        "(Ljava/util/Map;L" + sbeType + ";L" + cn.name + ";)[J", false));
                    removeRange(mn.instructions, indy, n2);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) throw new IllegalStateException("BottleRenderer.render computeIfAbsent not found");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getOrCreateTimes", "(Ljava/util/Map;L" + sbeType + ";L" + cn.name + ";)[J", null, null);
        InsnList il = h.instructions;
        LabelNode lHit = new LabelNode();
        Object[] f = new Object[]{"java/util/Map", sbeType, cn.name, "[J"};
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[J"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "offsets", "[[F"));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_LONG));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lHit);
        il.add(new FrameNode(Opcodes.F_FULL, 4, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    // 4g. BondingEffect / DeeprushEffect / LifeleechEffect: eliminate 20Hz stream().filter().forEach()
    private static boolean patchHerbalEffect(ClassNode cn, boolean staticConsumer) {
        if (hasMethod(cn, "oalgo$applyToNearby")) return false;
        MethodNode mn = findMethod(cn, "applyEffectTick", null);
        if (mn == null) throw new IllegalStateException(cn.name + ".applyEffectTick not found");

        final String player = "net/minecraft/world/entity/player/Player";
        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m0 && m0.owner.equals("java/util/List") && m0.name.equals("stream")) {
                // Static consumer (BondingEffect):
                //   List.stream -> ALOAD player -> indy(filter) -> Stream.filter -> ILOAD amp -> indy(forEach) -> Stream.forEach
                // Instance consumer (DeeprushEffect, LifeleechEffect):
                //   List.stream -> ALOAD player -> indy(filter) -> Stream.filter -> ALOAD 0 -> ILOAD amp -> indy(forEach) -> Stream.forEach
                AbstractInsnNode n1 = nextReal(m0); // ALOAD player
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null; // indy filter
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // Stream.filter
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null; // ILOAD amp (static) or ALOAD 0 (instance)
                if (!(n1 instanceof VarInsnNode vPlayer && vPlayer.getOpcode() == Opcodes.ALOAD
                    && n2 instanceof InvokeDynamicInsnNode
                    && n3 instanceof MethodInsnNode mf && mf.name.equals("filter")
                    && n4 != null)) continue;

                if (staticConsumer) {
                    AbstractInsnNode n5 = nextReal(n4); // indy forEach
                    AbstractInsnNode n6 = n5 != null ? nextReal(n5) : null; // Stream.forEach
                    if (n4 instanceof VarInsnNode vAmp && vAmp.getOpcode() == Opcodes.ILOAD
                        && n5 instanceof InvokeDynamicInsnNode
                        && n6 instanceof MethodInsnNode mfe && mfe.name.equals("forEach")) {
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, vPlayer.var));
                        ins.add(new VarInsnNode(Opcodes.ILOAD, vAmp.var));
                        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$applyToNearby",
                            "(Ljava/util/List;L" + player + ";I)V", false));
                        mn.instructions.insertBefore(m0, ins);
                        removeRange(mn.instructions, m0, n6);
                        replaced = true;
                        break;
                    }
                } else {
                    AbstractInsnNode n5 = nextReal(n4); // ILOAD amp
                    AbstractInsnNode n6 = n5 != null ? nextReal(n5) : null; // indy forEach
                    AbstractInsnNode n7 = n6 != null ? nextReal(n6) : null; // Stream.forEach
                    if (n4 instanceof VarInsnNode vSelf && vSelf.getOpcode() == Opcodes.ALOAD && vSelf.var == 0
                        && n5 instanceof VarInsnNode vAmp && vAmp.getOpcode() == Opcodes.ILOAD
                        && n6 instanceof InvokeDynamicInsnNode
                        && n7 instanceof MethodInsnNode mfe && mfe.name.equals("forEach")) {
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        ins.add(new VarInsnNode(Opcodes.ALOAD, vPlayer.var));
                        ins.add(new VarInsnNode(Opcodes.ILOAD, vAmp.var));
                        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$applyToNearby",
                            "(Ljava/util/List;L" + cn.name + ";L" + player + ";I)V", false));
                        mn.instructions.insertBefore(m0, ins);
                        removeRange(mn.instructions, m0, n7);
                        replaced = true;
                        break;
                    }
                }
            }
        }
        if (!replaced) throw new IllegalStateException(cn.name + ".applyEffectTick stream pattern not found");

        if (staticConsumer) {
            // (List list, Player self, int amp)
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$applyToNearby", "(Ljava/util/List;L" + player + ";I)V", null, null);
            InsnList il = h.instructions;
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            Object[] f = new Object[]{"java/util/List", player, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 5, f, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, player));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$applyEffectTick$0",
                "(L" + player + ";L" + player + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$applyEffectTick$1",
                "(IL" + player + ";)V", false));
            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_FULL, 5, f, 0, new Object[]{}));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_FULL, 5, f, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        } else {
            // (List list, Effect eff, Player self, int amp)
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$applyToNearby", "(Ljava/util/List;L" + cn.name + ";L" + player + ";I)V", null, null);
            InsnList il = h.instructions;
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            Object[] f = new Object[]{"java/util/List", cn.name, player, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 6, f, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, player));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$applyEffectTick$0",
                "(L" + player + ";L" + player + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "lambda$applyEffectTick$1",
                "(IL" + player + ";)V", false));
            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_FULL, 6, f, 0, new Object[]{}));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_FULL, 6, f, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }
        return true;
    }

    // 4h. CraftingBowlBlock.getShape: cache constant base Shapes.or(...) + fast-return on zero offset
    private static boolean patchCraftingBowlBlock(ClassNode cn) {
        if (hasField(cn, "oalgo$baseShape")) return false;
        MethodNode mn = findMethod(cn, "getShape", SHAPE_DESC);
        if (mn == null) throw new IllegalStateException("CraftingBowlBlock.getShape not found");

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$baseShape", "L" + VOXEL_SHAPE + ";", null, null));

        final String vec3 = "net/minecraft/world/phys/Vec3";
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lHave = new LabelNode(), lMove = new LabelNode();
        Object[] f = new Object[]{cn.name, BLOCK_STATE, BLOCK_GETTER, BLOCK_POS, COLLISION_CTX, vec3, VOXEL_SHAPE};

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getOffset", "(L" + BLOCK_POS + ";)L" + vec3 + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$baseShape", "L" + VOXEL_SHAPE + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
        il.add(new LdcInsnNode(3.0d)); il.add(new InsnNode(Opcodes.DCONST_0)); il.add(new LdcInsnNode(3.0d));
        il.add(new LdcInsnNode(13.0d)); il.add(new LdcInsnNode(8.0d)); il.add(new LdcInsnNode(13.0d));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Block", "box", "(DDDDDD)L" + VOXEL_SHAPE + ";", false));
        il.add(new LdcInsnNode(4.0d)); il.add(new LdcInsnNode(3.0d)); il.add(new LdcInsnNode(4.0d));
        il.add(new LdcInsnNode(12.0d)); il.add(new LdcInsnNode(8.0d)); il.add(new LdcInsnNode(12.0d));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Block", "box", "(DDDDDD)L" + VOXEL_SHAPE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "or",
            "(L" + VOXEL_SHAPE + ";L" + VOXEL_SHAPE + ";)L" + VOXEL_SHAPE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$baseShape", "L" + VOXEL_SHAPE + ";"));
        il.add(lHave);
        il.add(new FrameNode(Opcodes.F_FULL, 7, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, vec3, "x", "D"));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFNE, lMove));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, vec3, "y", "D"));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFNE, lMove));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, vec3, "z", "D"));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFNE, lMove));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lMove);
        il.add(new FrameNode(Opcodes.F_FULL, 7, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, vec3, "x", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, vec3, "y", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, vec3, "z", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VOXEL_SHAPE, "move", "(DDD)L" + VOXEL_SHAPE + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // 4i. FertilizedSoilBlock: cache getShape[4] AND replace betweenClosedStream in applyBoneMealEffect
    private static boolean patchFertilizedSoilBlock(ClassNode cn) {
        boolean c1 = patchShapeSingleInt(cn, "getShape", "SIZE", 4);
        boolean c2 = false;
        if (!hasMethod(cn, "oalgo$applyBonemealLoop")) {
            MethodNode mn = findMethod(cn, "applyBoneMealEffect", null);
            if (mn == null) throw new IllegalStateException("FertilizedSoilBlock.applyBoneMealEffect not found");
            final String sl = "net/minecraft/server/level/ServerLevel";
            boolean replaced = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m0 && m0.owner.equals(BLOCK_POS) && m0.name.equals("betweenClosedStream")
                    && m0.desc.equals("(L" + BLOCK_POS + ";L" + BLOCK_POS + ";)Ljava/util/stream/Stream;")) {
                    AbstractInsnNode n1 = nextReal(m0); // ALOAD 3 (ServerLevel)
                    AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null; // invokedynamic
                    AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // Stream.forEach
                    if (n1 instanceof VarInsnNode vsl && vsl.getOpcode() == Opcodes.ALOAD
                        && n2 instanceof InvokeDynamicInsnNode
                        && n3 instanceof MethodInsnNode m3 && m3.name.equals("forEach")) {
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, vsl.var));
                        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$applyBonemealLoop",
                            "(L" + BLOCK_POS + ";L" + BLOCK_POS + ";L" + sl + ";)V", false));
                        mn.instructions.insertBefore(m0, ins);
                        removeRange(mn.instructions, m0, n3);
                        replaced = true;
                        break;
                    }
                }
            }
            if (!replaced) throw new IllegalStateException("FertilizedSoilBlock betweenClosedStream pattern not found");

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$applyBonemealLoop", "(L" + BLOCK_POS + ";L" + BLOCK_POS + ";L" + sl + ";)V", null, null);
            InsnList il = h.instructions;
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            Object[] f = new Object[]{BLOCK_POS, BLOCK_POS, sl, "java/util/Iterator"};
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_POS, "betweenClosed",
                "(L" + BLOCK_POS + ";L" + BLOCK_POS + ";)Ljava/lang/Iterable;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 4, f, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, sl, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$applyBoneMealEffect$0",
                "(L" + sl + ";L" + BLOCK_POS + ";)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_FULL, 4, f, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
            c2 = true;
        }
        return c1 || c2;
    }

    // 4j. RopeBlock: 256-slot cache for getShape + delegate getCollisionShape -> getShape
    private static boolean patchRopeBlock(ClassNode cn) {
        if (hasField(cn, "oalgo$shapeCache")) return false;
        boolean c1 = patchShapeBoolMask(cn, "getShape", "oalgo$shapeCache",
            new String[]{"NORTH", "SOUTH", "WEST", "EAST", "UP", "DOWN", "ROPE_KNOT", "SUPPORTING_ROPE_KNOT"});
        MethodNode col = findMethod(cn, "getCollisionShape", SHAPE_DESC);
        if (col == null) throw new IllegalStateException("RopeBlock.getCollisionShape not found");
        col.instructions.clear();
        col.tryCatchBlocks.clear();
        col.localVariables = null;
        col.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        col.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        col.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        col.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        col.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        col.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getShape", SHAPE_DESC, false));
        col.instructions.add(new InsnNode(Opcodes.ARETURN));
        return c1;
    }

    // -----------------------------------------------------------------------
    // Generic getShape()/getCollisionShape() caching builders
    // (rename original -> private oalgo$orig<Method>, wrap with O(1) cache)
    // -----------------------------------------------------------------------

    private static boolean patchShapeConstant(ClassNode cn, String methodName) {
        String fieldName = "oalgo$shapeCache";
        if (hasField(cn, fieldName)) return false;
        MethodNode orig = findMethod(cn, methodName, SHAPE_DESC);
        if (orig == null) throw new IllegalStateException(cn.name + "." + methodName + " not found");
        int origAccess = orig.access;
        List<String> origEx = orig.exceptions != null ? new ArrayList<>(orig.exceptions) : null;
        String origRename = "oalgo$orig" + Character.toUpperCase(methodName.charAt(0)) + methodName.substring(1);
        orig.name = origRename;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            fieldName, "L" + VOXEL_SHAPE + ";", null, null));

        MethodNode wrap = new MethodNode(origAccess, methodName, SHAPE_DESC, null,
            origEx != null ? origEx.toArray(new String[0]) : null);
        InsnList il = wrap.instructions;
        LabelNode lRet = new LabelNode();
        Object[] f = new Object[]{cn.name, BLOCK_STATE, BLOCK_GETTER, BLOCK_POS, COLLISION_CTX, VOXEL_SHAPE};
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, "L" + VOXEL_SHAPE + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, origRename, SHAPE_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "L" + VOXEL_SHAPE + ";"));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 6, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(wrap);
        return true;
    }

    private static void emitIndexedShapeCacheTail(ClassNode cn, InsnList il, String fieldName, String origRename, int size) {
        // Precondition: local 5 holds int idx
        LabelNode lInBounds = new LabelNode(), lHaveCache = new LabelNode(), lRet = new LabelNode();
        Object[] fIdx = new Object[]{cn.name, BLOCK_STATE, BLOCK_GETTER, BLOCK_POS, COLLISION_CTX, Opcodes.INTEGER};
        Object[] fCache = new Object[]{cn.name, BLOCK_STATE, BLOCK_GETTER, BLOCK_POS, COLLISION_CTX, Opcodes.INTEGER, VOXEL_SHAPE_ARR};
        Object[] fRet = new Object[]{cn.name, BLOCK_STATE, BLOCK_GETTER, BLOCK_POS, COLLISION_CTX, Opcodes.INTEGER, VOXEL_SHAPE_ARR, VOXEL_SHAPE};

        LabelNode lFallback = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFLT, lFallback));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(pushInt(size));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lInBounds));
        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_FULL, 6, fIdx, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, origRename, SHAPE_DESC, false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lInBounds);
        il.add(new FrameNode(Opcodes.F_FULL, 6, fIdx, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, VOXEL_SHAPE_ARR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveCache));
        il.add(pushInt(size));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, VOXEL_SHAPE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, VOXEL_SHAPE_ARR));
        il.add(lHaveCache);
        il.add(new FrameNode(Opcodes.F_FULL, 7, fCache, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, origRename, SHAPE_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 8, fRet, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    private static AbstractInsnNode pushInt(int v) {
        if (v >= -1 && v <= 5) return new InsnNode(Opcodes.ICONST_0 + v);
        if (v >= -128 && v <= 127) return new IntInsnNode(Opcodes.BIPUSH, v);
        return new IntInsnNode(Opcodes.SIPUSH, v);
    }

    private static void emitReadBoolProp(InsnList il, String owner, String propName) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, propName, BOOL_PROP_DESC));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(" + PROP_DESC + ")Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
    }

    private static void emitReadIntProp(InsnList il, String owner, String propName) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, propName, INT_PROP_DESC));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(" + PROP_DESC + ")Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
    }

    private static void emitReadEnumProp(InsnList il, String owner, String propName, String enumType, String methodName) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, propName, ENUM_PROP_DESC));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(" + PROP_DESC + ")Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, enumType));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, enumType, methodName, "()I", false));
    }

    private static boolean patchShapeBoolMask(ClassNode cn, String methodName, String fieldName, String[] props) {
        if (hasField(cn, fieldName)) return false;
        MethodNode orig = findMethod(cn, methodName, SHAPE_DESC);
        if (orig == null) throw new IllegalStateException(cn.name + "." + methodName + " not found");
        String[] owners = new String[props.length];
        for (int i = 0; i < props.length; i++) {
            owners[i] = findStaticPropOwner(orig, props[i], BOOL_PROP_DESC, cn.name);
        }
        int origAccess = orig.access;
        List<String> origEx = orig.exceptions != null ? new ArrayList<>(orig.exceptions) : null;
        String origRename = "oalgo$orig" + Character.toUpperCase(methodName.charAt(0)) + methodName.substring(1);
        orig.name = origRename;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            fieldName, VOXEL_SHAPE_ARR, null, null));

        MethodNode wrap = new MethodNode(origAccess, methodName, SHAPE_DESC, null,
            origEx != null ? origEx.toArray(new String[0]) : null);
        InsnList il = wrap.instructions;
        for (int k = 0; k < props.length; k++) {
            emitReadBoolProp(il, owners[k], props[k]);
            if (k == 0) {
                il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            } else {
                il.add(pushInt(k));
                il.add(new InsnNode(Opcodes.ISHL));
                il.add(new VarInsnNode(Opcodes.ILOAD, 5));
                il.add(new InsnNode(Opcodes.IOR));
                il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            }
        }
        emitIndexedShapeCacheTail(cn, il, fieldName, origRename, 1 << props.length);
        cn.methods.add(wrap);
        return true;
    }

    private static boolean patchShapeSingleInt(ClassNode cn, String methodName, String propName, int size) {
        String fieldName = "oalgo$shapeCache";
        if (hasField(cn, fieldName)) return false;
        MethodNode orig = findMethod(cn, methodName, SHAPE_DESC);
        if (orig == null) throw new IllegalStateException(cn.name + "." + methodName + " not found");
        String owner = findStaticPropOwner(orig, propName, INT_PROP_DESC, cn.name);
        int origAccess = orig.access;
        List<String> origEx = orig.exceptions != null ? new ArrayList<>(orig.exceptions) : null;
        String origRename = "oalgo$orig" + Character.toUpperCase(methodName.charAt(0)) + methodName.substring(1);
        orig.name = origRename;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            fieldName, VOXEL_SHAPE_ARR, null, null));

        MethodNode wrap = new MethodNode(origAccess, methodName, SHAPE_DESC, null,
            origEx != null ? origEx.toArray(new String[0]) : null);
        InsnList il = wrap.instructions;
        emitReadIntProp(il, owner, propName);
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        emitIndexedShapeCacheTail(cn, il, fieldName, origRename, size);
        cn.methods.add(wrap);
        return true;
    }

    private static boolean patchShapeSingleDir(ClassNode cn, String methodName, String propName, boolean use2D) {
        String fieldName = "oalgo$shapeCache";
        if (hasField(cn, fieldName)) return false;
        MethodNode orig = findMethod(cn, methodName, SHAPE_DESC);
        if (orig == null) throw new IllegalStateException(cn.name + "." + methodName + " not found");
        String owner = findStaticPropOwner(orig, propName, ENUM_PROP_DESC, cn.name);
        int origAccess = orig.access;
        List<String> origEx = orig.exceptions != null ? new ArrayList<>(orig.exceptions) : null;
        String origRename = "oalgo$orig" + Character.toUpperCase(methodName.charAt(0)) + methodName.substring(1);
        orig.name = origRename;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            fieldName, VOXEL_SHAPE_ARR, null, null));

        MethodNode wrap = new MethodNode(origAccess, methodName, SHAPE_DESC, null,
            origEx != null ? origEx.toArray(new String[0]) : null);
        InsnList il = wrap.instructions;
        emitReadEnumProp(il, owner, propName, "net/minecraft/core/Direction", use2D ? "get2DDataValue" : "ordinal");
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        emitIndexedShapeCacheTail(cn, il, fieldName, origRename, use2D ? 4 : 6);
        cn.methods.add(wrap);
        return true;
    }

    private static boolean patchShapeDirPlusEnum(ClassNode cn, String methodName, String dirProp, String enumProp,
                                                 String enumType, int stride, int size) {
        String fieldName = "oalgo$shapeCache";
        if (hasField(cn, fieldName)) return false;
        MethodNode orig = findMethod(cn, methodName, SHAPE_DESC);
        if (orig == null) throw new IllegalStateException(cn.name + "." + methodName + " not found");
        String dirOwner = findStaticPropOwner(orig, dirProp, ENUM_PROP_DESC, cn.name);
        String enumOwner = findStaticPropOwner(orig, enumProp, ENUM_PROP_DESC, cn.name);
        int origAccess = orig.access;
        List<String> origEx = orig.exceptions != null ? new ArrayList<>(orig.exceptions) : null;
        String origRename = "oalgo$orig" + Character.toUpperCase(methodName.charAt(0)) + methodName.substring(1);
        orig.name = origRename;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            fieldName, VOXEL_SHAPE_ARR, null, null));

        MethodNode wrap = new MethodNode(origAccess, methodName, SHAPE_DESC, null,
            origEx != null ? origEx.toArray(new String[0]) : null);
        InsnList il = wrap.instructions;
        emitReadEnumProp(il, dirOwner, dirProp, "net/minecraft/core/Direction", "ordinal");
        il.add(pushInt(stride));
        il.add(new InsnNode(Opcodes.IMUL));
        emitReadEnumProp(il, enumOwner, enumProp, enumType, "ordinal");
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        emitIndexedShapeCacheTail(cn, il, fieldName, origRename, size);
        cn.methods.add(wrap);
        return true;
    }

    private static boolean patchShapeDirOrdPlusInt(ClassNode cn, String methodName, String dirProp, String intProp,
                                                   int stride, int size) {
        String fieldName = "oalgo$shapeCache";
        if (hasField(cn, fieldName)) return false;
        MethodNode orig = findMethod(cn, methodName, SHAPE_DESC);
        if (orig == null) throw new IllegalStateException(cn.name + "." + methodName + " not found");
        String dirOwner = findStaticPropOwner(orig, dirProp, ENUM_PROP_DESC, cn.name);
        String intOwner = findStaticPropOwner(orig, intProp, INT_PROP_DESC, cn.name);
        int origAccess = orig.access;
        List<String> origEx = orig.exceptions != null ? new ArrayList<>(orig.exceptions) : null;
        String origRename = "oalgo$orig" + Character.toUpperCase(methodName.charAt(0)) + methodName.substring(1);
        orig.name = origRename;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            fieldName, VOXEL_SHAPE_ARR, null, null));

        MethodNode wrap = new MethodNode(origAccess, methodName, SHAPE_DESC, null,
            origEx != null ? origEx.toArray(new String[0]) : null);
        InsnList il = wrap.instructions;
        emitReadEnumProp(il, dirOwner, dirProp, "net/minecraft/core/Direction", "ordinal");
        il.add(pushInt(stride));
        il.add(new InsnNode(Opcodes.IMUL));
        emitReadIntProp(il, intOwner, intProp);
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        emitIndexedShapeCacheTail(cn, il, fieldName, origRename, size);
        cn.methods.add(wrap);
        return true;
    }

    private static boolean patchShapeDir2DPlusInt(ClassNode cn, String methodName, String dirProp, String intProp,
                                                  int stride, int size) {
        String fieldName = "oalgo$shapeCache";
        if (hasField(cn, fieldName)) return false;
        MethodNode orig = findMethod(cn, methodName, SHAPE_DESC);
        if (orig == null) throw new IllegalStateException(cn.name + "." + methodName + " not found");
        String dirOwner = findStaticPropOwner(orig, dirProp, ENUM_PROP_DESC, cn.name);
        String intOwner = findStaticPropOwner(orig, intProp, INT_PROP_DESC, cn.name);
        int origAccess = orig.access;
        List<String> origEx = orig.exceptions != null ? new ArrayList<>(orig.exceptions) : null;
        String origRename = "oalgo$orig" + Character.toUpperCase(methodName.charAt(0)) + methodName.substring(1);
        orig.name = origRename;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            fieldName, VOXEL_SHAPE_ARR, null, null));

        MethodNode wrap = new MethodNode(origAccess, methodName, SHAPE_DESC, null,
            origEx != null ? origEx.toArray(new String[0]) : null);
        InsnList il = wrap.instructions;
        emitReadEnumProp(il, dirOwner, dirProp, "net/minecraft/core/Direction", "get2DDataValue");
        il.add(pushInt(stride));
        il.add(new InsnNode(Opcodes.IMUL));
        emitReadIntProp(il, intOwner, intProp);
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        emitIndexedShapeCacheTail(cn, il, fieldName, origRename, size);
        cn.methods.add(wrap);
        return true;
    }

    private static boolean patchShapeBoolPlusInt(ClassNode cn, String methodName, String boolProp, String intProp,
                                                 int stride, int size) {
        String fieldName = "oalgo$shapeCache";
        if (hasField(cn, fieldName)) return false;
        MethodNode orig = findMethod(cn, methodName, SHAPE_DESC);
        if (orig == null) throw new IllegalStateException(cn.name + "." + methodName + " not found");
        String boolOwner = findStaticPropOwner(orig, boolProp, BOOL_PROP_DESC, cn.name);
        String intOwner = findStaticPropOwner(orig, intProp, INT_PROP_DESC, cn.name);
        int origAccess = orig.access;
        List<String> origEx = orig.exceptions != null ? new ArrayList<>(orig.exceptions) : null;
        String origRename = "oalgo$orig" + Character.toUpperCase(methodName.charAt(0)) + methodName.substring(1);
        orig.name = origRename;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            fieldName, VOXEL_SHAPE_ARR, null, null));

        MethodNode wrap = new MethodNode(origAccess, methodName, SHAPE_DESC, null,
            origEx != null ? origEx.toArray(new String[0]) : null);
        InsnList il = wrap.instructions;
        emitReadBoolProp(il, boolOwner, boolProp);
        il.add(pushInt(stride));
        il.add(new InsnNode(Opcodes.IMUL));
        emitReadIntProp(il, intOwner, intProp);
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        emitIndexedShapeCacheTail(cn, il, fieldName, origRename, size);
        cn.methods.add(wrap);
        return true;
    }

    // -----------------------------------------------------------------------
    // 5. Nourished-Suite-26.4.jar
    // -----------------------------------------------------------------------

    // 5a. NourishedConfig.enableFoodTooltips: guard SPEC != null && SPEC.isLoaded()
    private static boolean patchNourishedConfig(ClassNode cn) {
        MethodNode mn = findMethod(cn, "enableFoodTooltips", "()Z");
        if (mn == null) throw new IllegalStateException("NourishedConfig.enableFoodTooltips not found");
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isLoaded")) return false;
        }
        final String specType = "net/neoforged/neoforge/common/ModConfigSpec";
        final String bvType = "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue";
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lDef = new LabelNode(), lEnd = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SPEC", "L" + specType + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDef));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SPEC", "L" + specType + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, specType, "isLoaded", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDef));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "enableFoodTooltips", "L" + bvType + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bvType, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lEnd));
        il.add(lDef);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "enableFoodTooltips", "L" + bvType + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bvType, "getDefault", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 1, new Object[]{"java/lang/Boolean"}));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // 5b. MarieTooltipHelper.getTooltipLines: entrySet().stream().max(comparingByValue()).map(getKey).orElse(null)
    private static boolean patchMarieTooltipHelper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$maxValueKey")) return false;
        MethodNode mn = findMethod(cn, "getTooltipLines", null);
        if (mn == null) throw new IllegalStateException("MarieTooltipHelper.getTooltipLines not found");

        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m0 && m0.owner.equals("java/util/Map") && m0.name.equals("entrySet")) {
                AbstractInsnNode n1 = nextReal(m0); // Set.stream
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null; // Map$Entry.comparingByValue
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // Stream.max
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null; // indy getKey
                AbstractInsnNode n5 = n4 != null ? nextReal(n4) : null; // Optional.map
                AbstractInsnNode n6 = n5 != null ? nextReal(n5) : null; // ACONST_NULL
                AbstractInsnNode n7 = n6 != null ? nextReal(n6) : null; // Optional.orElse
                AbstractInsnNode n8 = n7 != null ? nextReal(n7) : null; // CHECKCAST String
                if (n1 instanceof MethodInsnNode m1 && m1.name.equals("stream")
                    && n2 instanceof MethodInsnNode m2 && m2.name.equals("comparingByValue")
                    && n3 instanceof MethodInsnNode m3 && m3.name.equals("max")
                    && n4 instanceof InvokeDynamicInsnNode
                    && n5 instanceof MethodInsnNode m5 && m5.name.equals("map")
                    && n6 != null && n6.getOpcode() == Opcodes.ACONST_NULL
                    && n7 instanceof MethodInsnNode m7 && m7.name.equals("orElse")
                    && n8 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("java/lang/String")) {
                    mn.instructions.insertBefore(m0, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$maxValueKey", "(Ljava/util/Map;)Ljava/lang/String;", false));
                    removeRange(mn.instructions, m0, n8);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) throw new IllegalStateException("MarieTooltipHelper stream.max pattern not found");

        addMaxComparableKeyHelper(cn, "oalgo$maxValueKey");
        return true;
    }

    private static void addMaxComparableKeyHelper(ClassNode cn, String name) {
        // Iterates Map<String, Comparable> and returns key with max value (ties keep first, identical to Stream.max)
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            name, "(Ljava/util/Map;)Ljava/lang/String;", null, null);
        InsnList il = h.instructions;
        LabelNode lLoop = new LabelNode(), lSet = new LabelNode(), lDone = new LabelNode();
        Object[] fLoop = new Object[]{"java/util/Map", "java/lang/String", "java/lang/Comparable", "java/util/Iterator"};
        Object[] fSet = new Object[]{"java/util/Map", "java/lang/String", "java/lang/Comparable", "java/util/Iterator", "java/util/Map$Entry", "java/lang/Comparable"};

        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1)); // bestKey
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // bestVal
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 4, fLoop, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Comparable"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Comparable", "compareTo", "(Ljava/lang/Object;)I", true));
        il.add(new JumpInsnNode(Opcodes.IFLE, lLoop));
        il.add(lSet);
        il.add(new FrameNode(Opcodes.F_FULL, 6, fSet, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 4, fLoop, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
    }

    // 5c. RecentMealsComponent.render: cache Identifier.tryParse (bounded 512) + replace entrySet().stream().max(...)
    private static boolean patchRecentMealsComponent(ClassNode cn) {
        if (hasMethod(cn, "oalgo$maxFloatKey")) return false;
        MethodNode mn = findMethod(cn, "render", null);
        if (mn == null) throw new IllegalStateException("RecentMealsComponent.render not found");

        final String idType = "net/minecraft/resources/Identifier";
        final String chmType = "java/util/concurrent/ConcurrentHashMap";
        boolean rId = false, rMax = false;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && mi.owner.equals(idType) && mi.name.equals("tryParse")
                && mi.desc.equals("(Ljava/lang/String;)L" + idType + ";")) {
                mi.owner = cn.name;
                mi.name = "oalgo$parseId";
                rId = true;
            } else if (!rMax && n instanceof MethodInsnNode m0 && m0.owner.equals("java/util/Map") && m0.name.equals("entrySet")) {
                AbstractInsnNode n1 = nextReal(m0); // Set.stream
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null; // indy applyAsDouble
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // Comparator.comparingDouble
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null; // Stream.max
                AbstractInsnNode n5 = n4 != null ? nextReal(n4) : null; // indy getKey
                AbstractInsnNode n6 = n5 != null ? nextReal(n5) : null; // Optional.map
                AbstractInsnNode n7 = n6 != null ? nextReal(n6) : null; // ACONST_NULL
                AbstractInsnNode n8 = n7 != null ? nextReal(n7) : null; // Optional.orElse
                if (n1 instanceof MethodInsnNode m1 && m1.name.equals("stream")
                    && n2 instanceof InvokeDynamicInsnNode
                    && n3 instanceof MethodInsnNode m3 && m3.name.equals("comparingDouble")
                    && n4 instanceof MethodInsnNode m4 && m4.name.equals("max")
                    && n5 instanceof InvokeDynamicInsnNode
                    && n6 instanceof MethodInsnNode m6 && m6.name.equals("map")
                    && n7 != null && n7.getOpcode() == Opcodes.ACONST_NULL
                    && n8 instanceof MethodInsnNode m8 && m8.name.equals("orElse")) {
                    // Note: optional trailing CHECKCAST String may or may not follow
                    AbstractInsnNode last = n8;
                    AbstractInsnNode n9 = nextReal(n8);
                    if (n9 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("java/lang/String")) {
                        last = n9;
                    }
                    next = last.getNext();
                    mn.instructions.insertBefore(m0, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$maxFloatKey", "(Ljava/util/Map;)Ljava/lang/String;", false));
                    removeRange(mn.instructions, m0, last);
                    rMax = true;
                }
            }
            n = next;
        }
        if (!rId || !rMax) {
            throw new IllegalStateException("RecentMealsComponent.render patterns missing: rId=" + rId + " rMax=" + rMax);
        }

        // Bounded ConcurrentHashMap cache for Identifier.tryParse (uses map itself as null sentinel)
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$idCache", "L" + chmType + ";", null, null));

        MethodNode hp = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$parseId", "(Ljava/lang/String;)L" + idType + ";", null, null);
        InsnList ilp = hp.instructions;
        LabelNode lNonNullStr = new LabelNode(), lHaveMap = new LabelNode(), lMiss = new LabelNode(),
                  lHitNonNull = new LabelNode(), lNoClear = new LabelNode(), lPutVal = new LabelNode(), lPutDo = new LabelNode();
        Object[] fMap = new Object[]{"java/lang/String", chmType};
        Object[] fVal = new Object[]{"java/lang/String", chmType, "java/lang/Object"};
        Object[] fId = new Object[]{"java/lang/String", chmType, "java/lang/Object", idType};

        ilp.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilp.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNullStr));
        ilp.add(new InsnNode(Opcodes.ACONST_NULL));
        ilp.add(new InsnNode(Opcodes.ARETURN));
        ilp.add(lNonNullStr);
        ilp.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"}, 0, new Object[]{}));
        ilp.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$idCache", "L" + chmType + ";"));
        ilp.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilp.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveMap));
        ilp.add(new TypeInsnNode(Opcodes.NEW, chmType));
        ilp.add(new InsnNode(Opcodes.DUP));
        ilp.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, chmType, "<init>", "()V", false));
        ilp.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilp.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$idCache", "L" + chmType + ";"));
        ilp.add(lHaveMap);
        ilp.add(new FrameNode(Opcodes.F_FULL, 2, fMap, 0, new Object[]{}));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chmType, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ilp.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ilp.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilp.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lHitNonNull));
        ilp.add(new InsnNode(Opcodes.ACONST_NULL));
        ilp.add(new InsnNode(Opcodes.ARETURN));
        ilp.add(lHitNonNull);
        ilp.add(new FrameNode(Opcodes.F_FULL, 3, fVal, 0, new Object[]{}));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ilp.add(new TypeInsnNode(Opcodes.CHECKCAST, idType));
        ilp.add(new InsnNode(Opcodes.ARETURN));
        ilp.add(lMiss);
        ilp.add(new FrameNode(Opcodes.F_FULL, 3, fVal, 0, new Object[]{}));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, idType, "tryParse", "(Ljava/lang/String;)L" + idType + ";", false));
        ilp.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chmType, "size", "()I", false));
        ilp.add(new IntInsnNode(Opcodes.SIPUSH, 512));
        ilp.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNoClear));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chmType, "clear", "()V", false));
        ilp.add(lNoClear);
        ilp.add(new FrameNode(Opcodes.F_FULL, 4, fId, 0, new Object[]{}));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ilp.add(new JumpInsnNode(Opcodes.IFNULL, lPutVal));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ilp.add(new JumpInsnNode(Opcodes.GOTO, lPutDo));
        ilp.add(lPutVal);
        ilp.add(new FrameNode(Opcodes.F_FULL, 4, fId, 2, new Object[]{chmType, "java/lang/String"}));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilp.add(lPutDo);
        ilp.add(new FrameNode(Opcodes.F_FULL, 4, fId, 3, new Object[]{chmType, "java/lang/String", "java/lang/Object"}));
        ilp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chmType, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        ilp.add(new InsnNode(Opcodes.POP));
        ilp.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ilp.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hp);

        // oalgo$maxFloatKey(Map<String, Number>)String using Double.compare (matches Comparator.comparingDouble)
        MethodNode hm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$maxFloatKey", "(Ljava/util/Map;)Ljava/lang/String;", null, null);
        InsnList ilm = hm.instructions;
        LabelNode lLoop = new LabelNode(), lSet = new LabelNode(), lDone = new LabelNode();
        Object[] fmLoop = new Object[]{"java/util/Map", "java/lang/String", Opcodes.INTEGER, Opcodes.DOUBLE, "java/util/Iterator"};
        Object[] fmSet = new Object[]{"java/util/Map", "java/lang/String", Opcodes.INTEGER, Opcodes.DOUBLE, "java/util/Iterator", "java/util/Map$Entry", Opcodes.DOUBLE};

        ilm.add(new InsnNode(Opcodes.ACONST_NULL));
        ilm.add(new VarInsnNode(Opcodes.ASTORE, 1)); // bestKey
        ilm.add(new InsnNode(Opcodes.ICONST_0));
        ilm.add(new VarInsnNode(Opcodes.ISTORE, 2)); // hasBest
        ilm.add(new InsnNode(Opcodes.DCONST_0));
        ilm.add(new VarInsnNode(Opcodes.DSTORE, 3)); // bestVal (slots 3-4)
        ilm.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ilm.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        ilm.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        ilm.add(new VarInsnNode(Opcodes.ASTORE, 5)); // it
        ilm.add(lLoop);
        ilm.add(new FrameNode(Opcodes.F_FULL, 5, fmLoop, 0, new Object[]{}));
        ilm.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ilm.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ilm.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        ilm.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ilm.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ilm.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        ilm.add(new VarInsnNode(Opcodes.ASTORE, 6)); // entry
        ilm.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ilm.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        ilm.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Number"));
        ilm.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Number", "doubleValue", "()D", false));
        ilm.add(new VarInsnNode(Opcodes.DSTORE, 7)); // cur (slots 7-8)
        ilm.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ilm.add(new JumpInsnNode(Opcodes.IFEQ, lSet));
        ilm.add(new VarInsnNode(Opcodes.DLOAD, 7));
        ilm.add(new VarInsnNode(Opcodes.DLOAD, 3));
        ilm.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "compare", "(DD)I", false));
        ilm.add(new JumpInsnNode(Opcodes.IFLE, lLoop));
        ilm.add(lSet);
        ilm.add(new FrameNode(Opcodes.F_FULL, 7, fmSet, 0, new Object[]{}));
        ilm.add(new InsnNode(Opcodes.ICONST_1));
        ilm.add(new VarInsnNode(Opcodes.ISTORE, 2));
        ilm.add(new VarInsnNode(Opcodes.DLOAD, 7));
        ilm.add(new VarInsnNode(Opcodes.DSTORE, 3));
        ilm.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ilm.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        ilm.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        ilm.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ilm.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        ilm.add(lDone);
        ilm.add(new FrameNode(Opcodes.F_FULL, 5, fmLoop, 0, new Object[]{}));
        ilm.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ilm.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);
        return true;
    }

    // -----------------------------------------------------------------------
    // Tiny JSON stringifiers
    // -----------------------------------------------------------------------

    private static String jstr(String s) {
        return "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"") + "\"";
    }

    private static String jarr(List<String> items) {
        StringBuilder sb = new StringBuilder("[");
        for (int i = 0; i < items.size(); i++) {
            if (i > 0) sb.append(',');
            sb.append(jstr(items.get(i)));
        }
        return sb.append(']').toString();
    }
}
"""


def repack_jar_preserving_jij(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Atomically rewrite jar_path with replacements, stripping signatures and keeping JarJar STORED."""
    if not replacements:
        return
    tmp_path = jar_path.with_name(jar_path.name + ".s50tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    if zi.filename in seen:
                        raise ValueError(f"Duplicate ZIP entry in {jar_path.name}: {zi.filename}")
                    seen.add(zi.filename)
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                    out_zi.external_attr = zi.external_attr
                    out_zi.create_system = zi.create_system
                    out_zi.comment = zi.comment
                    if zi.is_dir() or zi.compress_type == zipfile.ZIP_STORED or (
                        zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar")
                    ):
                        out_zi.compress_type = zipfile.ZIP_STORED
                    else:
                        out_zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def resolve_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in SLICE_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        jars.append(cand)
        elif p.is_file():
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
        else:
            raise FileNotFoundError(f"Target path not found: {p}")
    return jars


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="S50 JAR-17 (Vehicles & Food) bytecode & asset patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check; exit 0 if all items patched, 1 if pending.")
    mode.add_argument("--apply", action="store_true", help="Idempotently apply all patches to target JAR(s).")
    parser.add_argument("--jar", action="append", default=[], help="Target JAR or mods directory (repeatable).")
    parser.add_argument("targets", nargs="*", help="Target JAR(s) or mods directory.")
    args = parser.parse_args(argv)

    raw_paths = list(args.jar) + list(args.targets)
    if not raw_paths:
        parser.error("Provide at least one mods directory or JAR path.")

    target_jars = resolve_target_jars(raw_paths)
    if not target_jars:
        print("No JAR-17 slice JARs found in target path(s).", file=sys.stderr)
        return 1

    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath()

    total_pending = 0
    with tempfile.TemporaryDirectory(prefix="s50_jar17_") as tmp:
        tmp_dir = Path(tmp)
        java_file = tmp_dir / "PatchS50Jar17.java"
        java_file.write_text(JAVA_SOURCE, encoding="utf-8")

        comp = subprocess.run(
            [javac_exe, "--release", "25", "-cp", asm_cp, "-d", str(tmp_dir), str(java_file)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            print(comp.stdout, file=sys.stderr)
            print(comp.stderr, file=sys.stderr)
            return 2

        run_cp = f"{tmp_dir}{os.pathsep}{asm_cp}"
        mode_arg = "apply" if args.apply else "check"

        for jar_path in target_jars:
            if jar_path.name not in SLICE_JARS:
                print(f"[SKIP] {jar_path.name} (not in JAR-17 slice)")
                continue

            out_dir = tmp_dir / ("out_" + jar_path.stem)
            out_dir.mkdir(parents=True, exist_ok=True)

            proc = subprocess.run(
                [java_exe, "-cp", run_cp, "PatchS50Jar17", mode_arg, str(jar_path), str(out_dir)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if proc.returncode != 0:
                print(f"[ERROR] ASM worker failed on {jar_path.name}:", file=sys.stderr)
                print(proc.stdout, file=sys.stderr)
                print(proc.stderr, file=sys.stderr)
                return 2

            asm_report = json.loads(proc.stdout.strip().splitlines()[-1])
            json_repls, json_pending = compute_json_replacements(jar_path)

            pending_count = len(asm_report["pending"]) + len(json_pending)
            total_pending += pending_count

            if args.check:
                status = "OK" if pending_count == 0 else f"PENDING({pending_count})"
                print(
                    f"[CHECK] {jar_path.name}: {status} "
                    f"(classes already={len(asm_report['already'])}, pending={len(asm_report['pending'])}; "
                    f"assets pending={len(json_pending)})"
                )
            else:
                replacements: dict[str, bytes] = dict(json_repls)
                for entry_name in asm_report["written"]:
                    replacements[entry_name] = (out_dir / entry_name).read_bytes()

                if replacements:
                    repack_jar_preserving_jij(jar_path, replacements)
                    print(
                        f"[APPLY] {jar_path.name}: patched {len(asm_report['written'])} class(es) + "
                        f"{len(json_repls)} asset(s) -> sha256={sha256_file(jar_path)}"
                    )
                else:
                    print(f"[APPLY] {jar_path.name}: already patched (no-op) -> sha256={sha256_file(jar_path)}")

    if args.check:
        return 0 if total_pending == 0 else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
