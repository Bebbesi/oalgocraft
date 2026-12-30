#!/usr/bin/env python3
"""Deterministic, idempotent Wave-2 OPT-4 rapid-response patcher for Mod JARs N-Z (MC 26.4 / Java 25).

Applies surgical, bytecode-verified P0/P1/P2 fixes across 21 N-Z mod JARs covering
dedicated-server client-class crashes, memory leaks across disconnect/server-stop,
corrupt-NBT/packet crashes, concurrency races, Mixin compat/target bugs, and broken
worldgen biome/template-pool/structure-NBT datapacks:

  1. Nourished-Suite-26.4.jar
     - DeficiencyTracker.onDatapackSync: guard event.getPlayer() != null so
       per-player login sync does not broadcast/re-sync globally.
  2. ntgl-26.4-3.1.8.jar
     - S2CInventoryPacket.decode: null-guard readNbt() and use getListOrEmpty("inventory").
     - WeaponItemTooltips: thread-local DecimalFormat helper (replaces shared
       static ATTRIBUTE_MODIFIER_FORMAT calls while keeping field for binary compat).
     - ClientShootingHandler, ClientReloadHandler, RecoilHandler + AimingHandler:
       clear SHOOTING_TRACKERS, RELOAD_DATA, weaponData, PlayerAnimationHelper.speedModifiers,
       and chassis_core.Global.referenceMob on ClientPlayerNetworkEvent$LoggingOut.
  3. Occultism-Suite-26.4.jar
     - MessageUpdateStacks.uncompress: narrow catch (Exception) -> catch (DataFormatException)
       so the 32 MiB zip-bomb IllegalArgumentException guard propagates instead of being swallowed.
     - MessageUpdateStacks.decode: validate compressedSize in [0, 8_388_608] and <= readableBytes()
       and advance payload writerIndex(compressedSize) after readBytes.
     - ThirdEyeEffectRenderer + OccultismRecipeManagerClient: clear lastLevel, lastOrigin,
       and uncoveredBlocks on ClientPlayerNetworkEvent$LoggingOut.
  4. open-parties-and-claims-neoforge-26.4-0.34.1.jar
     - CommonEventsNeoForge: add @SubscribeEvent ServerStoppedEvent handler nulling
       CommonEvents.lastServerStarted.
  5. oritech-2.0.0-exp18.jar
     - Oritech.onServerStopped: clear all 5 static pipe/pole SavedData maps
       (ENERGY_PIPE_DATA, FLUID_PIPE_DATA, ITEM_PIPE_DATA, SUPERCONDUCTOR_DATA, POLE_NETWORK_DATA).
  6. pneumaticcraft-repressurized-8.2.25+mc26.4.jar
     - AmadroneEntity.addAdditionalSaveData: null-guard buyingPlayer -> "" before putString.
     - AmadronPlayerOffer.write: clamp and bound writeUtf to 100 matching readUtf(100).
  7. pointblank-neoforge-26.4-2.2.0.jar
     - MinecraftDualSwapMixin: convert both @Redirect handlers to MixinExtras @WrapOperation.
  8. productivebees-26.4-13.13.0.jar
     - AmberBlockEntity.getCachedEntity: store WeakReference<Entity> values inside
       oalgo$s50LevelCache (breaks Entity.level -> Level WeakHashMap retention cycle,
       preserving prior oalgo$s50Jar8 marker).
     - ClientModEventHandler: add @SubscribeEvent LoggingOut handler clearing
       JarBlockItemRenderer.beeEntities.
  9. QoL-Bundle-26.4.jar
     - BuildingGadgets2 StatePos: out-of-line getItemList body into StatePos$OalgoClient
       so StatePos has zero client class references on dedicated servers.
     - Wands ClientRender.resetOnLevelChange: clear wand.player = null on level change.
     - EasyMobFarm LootManager + ServerEventHandler: clear fakePlayer on ServerStoppedEvent.
     - EasyMobFarm RendererManager + ClientEventHandler: clear entityMap and
       unusableCapturedMobs on LoggingOut.
     - CarryOn CarryRenderHelper + ClientEvents: clear RENDER_ENTITY_CACHE on LoggingOut.
 10. Quark-Suite-26.4.jar
     - EnderWatcherBlockEntity.oalgo$getFake: store WeakReference<Enderman> values inside
       oalgo$FAKE_ENDERMEN (breaks Enderman.level -> Level WeakHashMap retention cycle).
     - Biolith DimensionBiomePlacement.{getReplacement,getBiomeData}: wrap in try/finally
       removing EVALUATING_WORLD and EVALUATING_BIOME_POS ThreadLocals.
     - Biolith MixinFeatureSorter.biolith$wrapFeatureIndexer: reset BIOLITH_RECURSION
       in finally on all exceptional exits.
     - FeedingTroughModule + BiolithInit: clear FREE_FAKE_PLAYERS and NEARBY_TROUGH_CACHE
       on ServerStoppedEvent.
     - EmoteHandler + EnchantedBookTooltips$LevelLifecycle: clear playerEmotes (preserving
       registered emoteMap) on LoggingOut.
 11. RefinedStorage-Suite-26.4.jar
     - FilterSlotChangePacket: use ItemStack.OPTIONAL_STREAM_CODEC.
 12. Sophisticated-Suite-26.4.jar
     - SetGhostSlotPayload & SetMemorySlotPayload: use ItemStack.OPTIONAL_STREAM_CODEC.
 13. Storage-Addons-Suite-26.4.jar
     - Tom's Storage ServerEvents: call WorldStates.clearWorldStates() on ServerStoppedEvent
       and remove unloaded levels from WorldStates.cableNetworks on LevelEvent$Unload.
     - ModularRouters FilterUpdateMessage, GuiSyncMessage, ModuleFilterMessage:
       use ItemStack.OPTIONAL_STREAM_CODEC.
 14. Super Factory Manager (SFM)-MC26.4-4.34.0.jar
     - FacadeData.load: guard child/block_state/direction/texture_mode Optionals with
       orElse(null) returning null instead of throwing NoSuchElementException.
 15. Supplementaries-Suite-26.4.jar
     - Moonlight WoodTypeRegistry.getFromVanilla: mark ACC_SYNCHRONIZED.
     - Moonlight InMemoryPackResources & AbstractCachedEditableResources: back namespaces
       with ConcurrentHashMap.newKeySet(), preserve volatile cachedResources, and capture
       cachedResources into a single local variable in listResources/getResource/close.
     - Moonlight MergedDynamicClientResourcesProvider: back providers/modNamespaces with
       ConcurrentHashMap.newKeySet(), packResourcesStack with CopyOnWriteArrayList, and
       mark metadata and packIcon ACC_VOLATILE.
     - ServerBoundSetPresentPacket & ServerBoundSetTextHolderPacket: clamp and bound
       writeUtf to 64/512 and 384 matching constructor readUtf bounds.
 16. tacz-neoforge-26.4-1.2.0-hotfix2.jar
     - ServerMessageSyncedEntityDataMapping: bound latch.await(15, SECONDS) in handle()
       and wrap lambda$handle$0 in try/finally { latch.countDown(); }.
     - SyncedEntityData & SyncedEntityDataEvent: volatile INSTANCE + double-checked locking
       in instance(), volatile dirty, synchronized updateMappings, Int2ReferenceMaps.synchronize
       for syncedIdToKey, Collections.synchronizedList for dirtyEntities + atomic drain on tick.
     - 6 ServerMessageGun* / ServerMessageLevelUp packets: use ItemStack.OPTIONAL_STREAM_CODEC.
 17. the_bumblezone-26.4.jar
     - QueenRandomizerTradesSyncPacket$Handler.decode: use getListOrEmpty("randomize_trades").
     - NonOpCommands + ThreadExecutor.handleServerStoppingEvent: clear currentMinecraftServer
       and cachedSuggestion on BzServerGoingToStopEvent.
     - FishingHookMixin.bumblezone$showSplashInSugarWater: retarget @ModifyReceiver to
       FluidState.is(Object)Z with Fluids.WATER and BzFluids.SUGAR_WATER_FLUID.
       The handler calls FluidState.is(Object)Z as well: is(Fluid)Z does not exist in MC 26.4.
 18. Tinkers-Suite-26.4.jar
     - NoMilkEffectMixin, LootCountMixin, LootChanceMixin (+ ModifierLootingHandler):
       convert @Redirect handlers to MixinExtras @WrapOperation.
     - Mantle Update{Held,Inventory,Lectern}PagePacket.encode: clamp/bound writeUtf to 100.
 19. Titanium-Suite-26.4.jar
     - FunctionalStorage & IndustrialForegoing NumberUtils: ThreadLocal<DecimalFormat> helpers.
 20. Worldgen-Suite-26.4.jar
     - StructureLayoutOptimizer JigsawPlacementPlacerMixin: convert @Redirect on
       StructureTemplatePool.getShuffledTemplates to @WrapOperation (restores Goety compat).
     - 4 biome decoration step/order JSON fixes (terralith fractured_savanna, incendium
       quartz_flats, nullscape infestation, bloxysstructures adventure_realm_plains).
     - Reachable template_pool missing-NBT renames/prunes (ctov, kaisyn, dungeons_arise,
       seafaring, incendium, philipsruins).
     - Reachable structure .nbt broken jigsaw pool and loot table fixes + strip blank
       dungeons_arise LootTable: "minecraft:" tags.
     - Merge legacy bloxysstructures/tags/items/giant_wolf_food.json into tags/item/.
 21. Yungs-Suite-26.4.jar
     - IncreaseStructureWeightLimitMixinNeoForge: retarget lambda$static$1 -> lambda$static$0.
     - betterstrongholds/structure/terminators/spiral_stairs_terminator.nbt: fix nonexistent
       jigsaw pool betterstrongholds:spiral_stairs -> minecraft:empty.

Usage:
  python port/tools/patch_w2_opt4_nz_hotfixes_26_4.py --check <jar_or_mods_dir> [--asm-dir <path>]
  python port/tools/patch_w2_opt4_nz_hotfixes_26_4.py --apply <jar_or_mods_dir> [--asm-dir <path>]
Exit code: 0 up-to-date or patched, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import gzip
import json
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JARS = (
    "Nourished-Suite-26.4.jar",
    "ntgl-26.4-3.1.8.jar",
    "Occultism-Suite-26.4.jar",
    "open-parties-and-claims-neoforge-26.4-0.34.1.jar",
    "oritech-2.0.0-exp18.jar",
    "pneumaticcraft-repressurized-8.2.25+mc26.4.jar",
    "pointblank-neoforge-26.4-2.2.0.jar",
    "productivebees-26.4-13.13.0.jar",
    "QoL-Bundle-26.4.jar",
    "Quark-Suite-26.4.jar",
    "RefinedStorage-Suite-26.4.jar",
    "Sophisticated-Suite-26.4.jar",
    "Storage-Addons-Suite-26.4.jar",
    "Super Factory Manager (SFM)-MC26.4-4.34.0.jar",
    "Supplementaries-Suite-26.4.jar",
    "tacz-neoforge-26.4-1.2.0-hotfix2.jar",
    "the_bumblezone-26.4.jar",
    "Tinkers-Suite-26.4.jar",
    "Titanium-Suite-26.4.jar",
    "Worldgen-Suite-26.4.jar",
    "Yungs-Suite-26.4.jar",
)

DETERMINISTIC_DT = (2026, 1, 1, 0, 0, 0)

# ---------------------------------------------------------------------------
# Spec-compliant Minecraft binary NBT patcher (supports string replace + drop)
# ---------------------------------------------------------------------------

def _nbt_read_str(buf: memoryview, pos: int) -> tuple[str, int]:
    (n,) = struct.unpack_from(">H", buf, pos)
    pos += 2
    s = bytes(buf[pos:pos + n]).decode("utf-8")
    return s, pos + n


def _nbt_write_str(out: bytearray, s: str) -> None:
    b = s.encode("utf-8")
    out.extend(struct.pack(">H", len(b)))
    out.extend(b)


def _nbt_patch_payload(
    tag_type: int,
    buf: memoryview,
    pos: int,
    out: bytearray,
    str_replacements: dict[str, str],
    drop_blank_loot: bool,
    count: list[int],
) -> int:
    if tag_type == 1:  # Byte
        out.extend(buf[pos:pos + 1]); return pos + 1
    if tag_type == 2:  # Short
        out.extend(buf[pos:pos + 2]); return pos + 2
    if tag_type == 3:  # Int
        out.extend(buf[pos:pos + 4]); return pos + 4
    if tag_type == 4:  # Long
        out.extend(buf[pos:pos + 8]); return pos + 8
    if tag_type == 5:  # Float
        out.extend(buf[pos:pos + 4]); return pos + 4
    if tag_type == 6:  # Double
        out.extend(buf[pos:pos + 8]); return pos + 8
    if tag_type == 7:  # Byte_Array
        (n,) = struct.unpack_from(">i", buf, pos)
        end = pos + 4 + n
        out.extend(buf[pos:end]); return end
    if tag_type == 8:  # String
        s, pos = _nbt_read_str(buf, pos)
        rep = str_replacements.get(s)
        if rep is not None and rep != s:
            s = rep
            count[0] += 1
        _nbt_write_str(out, s)
        return pos
    if tag_type == 9:  # List
        elem_type = buf[pos]
        (n,) = struct.unpack_from(">i", buf, pos + 1)
        out.extend(buf[pos:pos + 5])
        pos += 5
        for _ in range(n):
            pos = _nbt_patch_payload(elem_type, buf, pos, out, str_replacements, drop_blank_loot, count)
        return pos
    if tag_type == 10:  # Compound
        while True:
            t = buf[pos]
            pos += 1
            if t == 0:
                out.append(0)
                return pos
            name, pos = _nbt_read_str(buf, pos)
            if drop_blank_loot and t == 8 and name == "LootTable":
                val, next_pos = _nbt_read_str(buf, pos)
                if val in ("minecraft:", ""):
                    count[0] += 1
                    pos = next_pos
                    continue
                rep = str_replacements.get(val)
                if rep is not None and rep != val:
                    val = rep
                    count[0] += 1
                out.append(t)
                _nbt_write_str(out, name)
                _nbt_write_str(out, val)
                pos = next_pos
                continue
            out.append(t)
            _nbt_write_str(out, name)
            pos = _nbt_patch_payload(t, buf, pos, out, str_replacements, drop_blank_loot, count)
    if tag_type == 11:  # Int_Array
        (n,) = struct.unpack_from(">i", buf, pos)
        end = pos + 4 + n * 4
        out.extend(buf[pos:end]); return end
    if tag_type == 12:  # Long_Array
        (n,) = struct.unpack_from(">i", buf, pos)
        end = pos + 4 + n * 8
        out.extend(buf[pos:end]); return end
    raise ValueError(f"Unknown NBT tag type {tag_type} at offset {pos}")


def patch_nbt_bytes(
    raw_bytes: bytes,
    str_replacements: dict[str, str],
    drop_blank_loot: bool = False,
) -> tuple[bytes, int]:
    is_gzip = len(raw_bytes) >= 2 and raw_bytes[0] == 0x1F and raw_bytes[1] == 0x8B
    data = gzip.decompress(raw_bytes) if is_gzip else raw_bytes
    buf = memoryview(data)
    if len(buf) < 3 or buf[0] != 10:
        raise ValueError("Invalid NBT root (expected TAG_Compound)")
    out = bytearray()
    out.append(10)
    root_name, pos = _nbt_read_str(buf, 1)
    _nbt_write_str(out, root_name)
    count = [0]
    pos = _nbt_patch_payload(10, buf, pos, out, str_replacements, drop_blank_loot, count)
    if pos != len(buf):
        raise ValueError(f"Trailing NBT bytes: {pos} != {len(buf)}")
    if count[0] == 0:
        return raw_bytes, 0
    result = bytes(out)
    if is_gzip:
        result = gzip.compress(result, compresslevel=6, mtime=0)
    return result, count[0]


# ---------------------------------------------------------------------------
# Worldgen-Suite & Yungs-Suite resource patches
# ---------------------------------------------------------------------------

WORLDGEN_NBT_EXACT_REPLACEMENTS: dict[str, dict[str, str]] = {
    "data/trek/structure/village/mushroom/town_centers/center_1_up.nbt": {
        "minecraft:village/mushroom/streets": "trek:village/mushroom/streets",
        "minecraft:village/mushroom/center_1/down": "trek:village/mushroom/center_1/down",
        "minecraft:village/mushroom/cats": "minecraft:village/common/cats",
        "minecraft:village/mushroom/golem": "minecraft:village/common/iron_golem",
    },
    "data/trek/structure/village/mushroom/town_centers/center_2.nbt": {
        "minecraft:village/mushroom/streets": "trek:village/mushroom/streets",
        "minecraft:village/mushroom/cats": "minecraft:village/common/cats",
        "minecraft:village/mushroom/golem": "minecraft:village/common/iron_golem",
    },
    "data/trek/structure/end/medium/end_city/end_ship.nbt": {
        "vsrevamped:end_city/ship": "minecraft:empty",
    },
    "data/adorabuild_structures/structure/basalt_chambers/dummy_side.nbt": {
        "minecraft:basalt_chambers/chambers": "adorabuild_structures:basalt_chambers/chambers",
    },
    "data/structory/structure/harvest/camp/well_bottom.nbt": {
        "structory:harvest/well_bottom": "structory:harvest/well_bottoms",
    },
    "data/mansions/structure/mansion/bottom_back_left.nbt": {
        "mansions:mansion/bottom_back_left": "minecraft:empty",
    },
    "data/mansions/structure/mansion/bottom_front_left.nbt": {
        "mansions:mansion/bottom_back_left": "minecraft:empty",
    },
    "data/kaisyn/structure/village/exclusives/mediterranean/town_centers/med_meeting_point_1.nbt": {
        "kaisyn:village/exclusives/mediterranean/villager_bishop": "minecraft:empty",
    },
    "data/kaisyn/structure/village/sparse_jungle_polynesian/town_centers/sparse_jungle_meeting_point_1.nbt": {
        "kaisyn:village/sparse_jungle_polynesian/villager_village_chief": "minecraft:empty",
    },
    "data/dungeons_arise/structure/mushroom_house/mushroom_house_bottom_3.nbt": {
        "dungeons_arise:chests/mushroom_house/mushroom_house_barrel": "dungeons_arise:chests/mushroom_house/mushroom_house_barrels",
        "dungeons_arise:chests/mushroom_village/mushroom_village_weaponry": "dungeons_arise:chests/mushroom_village/mushroom_village_treasure",
    },
    "data/dungeons_arise/structure/illager_fort/illager_fort_part_0.nbt": {
        "dungeons_arise:chests/illager_fortress_small": "dungeons_arise:chests/illager_fort/illager_fort_normal",
    },
    "data/dungeons_arise/structure/illager_fort/illager_fort_part_1.nbt": {
        "dungeons_arise:chests/illager_fortress_small": "dungeons_arise:chests/illager_fort/illager_fort_normal",
    },
    "data/dungeons_arise/structure/giant_mushroom/twin_giant_mushroom_part_0.nbt": {
        "dungeons_arise:chests/giant_mushroom/twin_giant_mushroom": "dungeons_arise:chests/mushroom_house/mushroom_house_normal",
    },
    "data/dungeons_arise/structure/giant_mushroom/twin_giant_mushroom_part_4.nbt": {
        "dungeons_arise:chests/giant_mushroom/twin_giant_mushroom": "dungeons_arise:chests/mushroom_house/mushroom_house_normal",
    },
    "data/dungeons_arise/structure/giant_mushroom/red_giant_mushroom_part_1.nbt": {
        "dungeons_arise:chests/giant_mushroom/red_giant_mushroom": "dungeons_arise:chests/mushroom_house/mushroom_house_normal",
    },
    "data/philipsruins/structure/field_stone_ruins12.nbt": {
        "philipsruins:chest/desert_pyramid_loot": "philipsruins:chest/ruin_loot",
    },
    "data/philipsruins/structure/field_stone_ruins13.nbt": {
        "philipsruins:chest/desert_pyramid_loot": "philipsruins:chest/ruin_loot",
    },
    "data/philipsruins/structure/level_two_ruins6.nbt": {
        "philipsruins:chest/bone_dungeon_loot": "philipsruins:chest/ruin_loot",
    },
    "data/tlc/structure/lost_castle/castle_bl.nbt": {
        "lostcastle:chests/food": "tlc:chests/food",
        "lostcastle:chests/house": "tlc:chests/house",
    },
    "data/tlc/structure/lost_castle/castle_ml.nbt": {
        "lostcastle:chests/food": "tlc:chests/food",
        "lostcastle:chests/house": "tlc:chests/house",
    },
    "data/tlc/structure/lost_castle/castle_mr.nbt": {
        "lostcastle:chests/house": "tlc:chests/house",
    },
    "data/tlc/structure/lost_castle/castle_tm.nbt": {
        "lostcastle:chests/house": "tlc:chests/house",
    },
}

WORLDGEN_POOL_LOCATION_RENAMES: dict[str, dict[str, str]] = {
    "data/ctov/worldgen/template_pool/pillager_outpost/dark_forest/features.json": {
        "ctov:pillager_outpost/dark_forest/allays_cage": "ctov:pillager_outpost/dark_forest/allay_cage",
        "ctov:pillager_outpost/dark_forest/targets": "ctov:pillager_outpost/dark_forest/target",
    },
    "data/ctov/worldgen/template_pool/pillager_outpost/jungle/features.json": {
        "ctov:pillager_outpost/jungle/allays_cage": "ctov:pillager_outpost/jungle/allay_cage",
    },
    "data/ctov/worldgen/template_pool/pillager_outpost/mountain/features.json": {
        "ctov:pillager_outpost/mountain/allays_cage": "ctov:pillager_outpost/mountain/allay_cage",
    },
    "data/ctov/worldgen/template_pool/pillager_outpost/plains/features.json": {
        "ctov:pillager_outpost/plains/allays_cage": "ctov:pillager_outpost/plains/allay_cage",
    },
    "data/ctov/worldgen/template_pool/pillager_outpost/savanna/features.json": {
        "ctov:pillager_outpost/savanna/allays_cage": "ctov:pillager_outpost/savanna/allay_cage",
    },
    "data/ctov/worldgen/template_pool/pillager_outpost/snowy/features.json": {
        "ctov:pillager_outpost/snowy/allays_cage": "ctov:pillager_outpost/snowy/allay_cage",
    },
    "data/ctov/worldgen/template_pool/pillager_outpost/swamp/features.json": {
        "ctov:pillager_outpost/swamp/allays_cage": "ctov:pillager_outpost/swamp/allay_cage",
    },
    "data/ctov/worldgen/template_pool/pillager_outpost/taiga/features.json": {
        "ctov:pillager_outpost/taiga/allays_cage": "ctov:pillager_outpost/taiga/allay_cage",
    },
    "data/kaisyn/worldgen/template_pool/village/swamp_boat/streets.json": {
        "kaisyn:village/swamp_boat/streets/crossroad_03": "kaisyn:village/swamp_boat/streets/corssroad_03",
        "kaisyn:village/swamp_boat/streets/crossroad_05": "kaisyn:village/swamp_boat/streets/corssroad_05",
    },
    "data/kaisyn/worldgen/template_pool/village/exclusives/nilotic/houses.json": {
        "kaisyn:village/exclusives/nilotic/houses/nilotic_big_house_1": "kaisyn:village/exclusives/nilotic/houses/nilotic_large_house_1",
        "kaisyn:village/exclusives/nilotic/houses/nilotic_letherworker_and_shepherd_1": "kaisyn:village/exclusives/nilotic/houses/nilotic_leatherworker_and_shepherd_1",
        "kaisyn:village/exclusives/nilotic/houses/nilotic_masons_1": "kaisyn:village/exclusives/nilotic/houses/nilotic_mason_1",
    },
}

WORLDGEN_POOL_PRUNE_FILES = (
    "data/ctov/worldgen/template_pool/pillager_outpost/badlands/features.json",
    "data/ctov/worldgen/template_pool/pillager_outpost/beach/features.json",
    "data/ctov/worldgen/template_pool/pillager_outpost/dark_forest/features.json",
    "data/ctov/worldgen/template_pool/pillager_outpost/desert/features.json",
    "data/ctov/worldgen/template_pool/pillager_outpost/jungle/features.json",
    "data/ctov/worldgen/template_pool/pillager_outpost/mountain/features.json",
    "data/ctov/worldgen/template_pool/pillager_outpost/plains/features.json",
    "data/ctov/worldgen/template_pool/pillager_outpost/savanna/features.json",
    "data/ctov/worldgen/template_pool/pillager_outpost/snowy/features.json",
    "data/ctov/worldgen/template_pool/pillager_outpost/swamp/features.json",
    "data/ctov/worldgen/template_pool/pillager_outpost/taiga/features.json",
    "data/ctov/worldgen/template_pool/village/underground/house.json",
    "data/dungeons_arise/worldgen/template_pool/bandit/bandit_village/bandit_village_houses.json",
    "data/incendium/worldgen/template_pool/castle/house_2x1.json",
    "data/incendium/worldgen/template_pool/church/glass.json",
    "data/kaisyn/worldgen/template_pool/outpost/camps/savanna_plateau/side/tent_savanna_plateau.json",
    "data/philipsruins/worldgen/template_pool/ruins_1_21_4/ruins.json",
    "data/seafaring/worldgen/template_pool/oceandungeon/start/mossy/b1.json",
    "data/seafaring/worldgen/template_pool/oceandungeon/start/mossy/b2.json",
    "data/seafaring/worldgen/template_pool/oceandungeon/start/mossy/d5.json",
    "data/seafaring/worldgen/template_pool/oceandungeon/start/mossy/d5_1.json",
    "data/seafaring/worldgen/template_pool/oceandungeon/start/sandstone/b1.json",
    "data/seafaring/worldgen/template_pool/oceandungeon/start/sandstone/b2.json",
    "data/seafaring/worldgen/template_pool/oceandungeon/start/sandstone/d5.json",
    "data/seafaring/worldgen/template_pool/oceandungeon/start/sandstone/d5_1.json",
)


def _dump_json(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _compute_worldgen_resource_patches(zf: zipfile.ZipFile) -> dict[str, bytes]:
    names = set(zf.namelist())
    out: dict[str, bytes] = {}

    # 1. Biome decoration step/order fixes (4 biomes)
    p1 = "data/terralith/worldgen/biome/fractured_savanna.json"
    if p1 in names:
        data = json.loads(zf.read(p1).decode("utf-8"))
        feats = data.get("features", [])
        changed = False
        if len(feats) > 3 and "minecraft:amethyst_geode" in feats[3]:
            feats[3] = [x for x in feats[3] if x != "minecraft:amethyst_geode"]
            if "minecraft:amethyst_geode" not in feats[2]:
                feats[2].append("minecraft:amethyst_geode")
            changed = True
        if len(feats) == 10 and feats[9] == ["minecraft:freeze_top_layer"]:
            feats.insert(8, [])
            changed = True
        if changed:
            data["features"] = feats
            out[p1] = _dump_json(data)

    p2 = "data/incendium/worldgen/biome/quartz_flats.json"
    if p2 in names:
        data = json.loads(zf.read(p2).decode("utf-8"))
        feats = data.get("features", [])
        mushrooms = ("minecraft:brown_mushroom_normal", "minecraft:red_mushroom_normal")
        if len(feats) >= 10 and any(m in feats[8] for m in mushrooms):
            moved = [m for m in mushrooms if m in feats[8]]
            feats[8] = [x for x in feats[8] if x not in moved]
            for m in moved:
                if m not in feats[9]:
                    feats[9].append(m)
            data["features"] = feats
            out[p2] = _dump_json(data)

    p3 = "data/nullscape/worldgen/biome/infestation.json"
    if p3 in names:
        data = json.loads(zf.read(p3).decode("utf-8"))
        feats = data.get("features", [])
        if len(feats) >= 5 and "minecraft:end_gateway_return" in feats[1]:
            feats[1] = [x for x in feats[1] if x != "minecraft:end_gateway_return"]
            if "minecraft:end_gateway_return" not in feats[4]:
                feats[4].insert(0, "minecraft:end_gateway_return")
            data["features"] = feats
            out[p3] = _dump_json(data)

    p4 = "data/bloxysstructures/worldgen/biome/adventure_realm_plains.json"
    if p4 in names:
        data = json.loads(zf.read(p4).decode("utf-8"))
        feats = data.get("features", [])
        if len(feats) > 9:
            s9 = feats[9]
            if "minecraft:forest_flowers" in s9 and "minecraft:patch_tall_grass" in s9:
                i_ff = s9.index("minecraft:forest_flowers")
                i_tg = s9.index("minecraft:patch_tall_grass")
                if i_ff < i_tg:
                    s9.pop(i_tg)
                    s9.insert(i_ff, "minecraft:patch_tall_grass")
                    data["features"] = feats
                    out[p4] = _dump_json(data)

    # 2. Template pool renames & missing-NBT pruning
    pool_targets = sorted(set(WORLDGEN_POOL_LOCATION_RENAMES.keys()) | set(WORLDGEN_POOL_PRUNE_FILES))
    for tp in pool_targets:
        if tp not in names:
            continue
        data = json.loads(zf.read(tp).decode("utf-8"))
        elems = data.get("elements")
        if not isinstance(elems, list):
            continue
        renames = WORLDGEN_POOL_LOCATION_RENAMES.get(tp, {})
        do_prune = tp in WORLDGEN_POOL_PRUNE_FILES
        changed = False
        new_elems = []
        for entry in elems:
            eobj = entry.get("element") if isinstance(entry, dict) else None
            loc = eobj.get("location") if isinstance(eobj, dict) else None
            if isinstance(loc, str):
                if loc in renames:
                    eobj["location"] = renames[loc]
                    loc = eobj["location"]
                    changed = True
                if do_prune and ":" in loc:
                    ns, rel = loc.split(":", 1)
                    if ns != "minecraft":
                        nbt_path = f"data/{ns}/structure/{rel}.nbt"
                        if nbt_path not in names:
                            changed = True
                            continue
            new_elems.append(entry)
        if changed:
            if not new_elems:
                new_elems = [{"weight": 1, "element": {"element_type": "minecraft:empty_pool_element"}}]
            data["elements"] = new_elems
            out[tp] = _dump_json(data)

    # 3. BloxysStructures legacy plural tag merge (items/giant_wolf_food -> item/giant_wolf_food)
    legacy_wolf = "data/bloxysstructures/tags/items/giant_wolf_food.json"
    modern_wolf = "data/bloxysstructures/tags/item/giant_wolf_food.json"
    if legacy_wolf in names and modern_wolf in names:
        leg_vals = json.loads(zf.read(legacy_wolf).decode("utf-8")).get("values", [])
        mod_obj = json.loads(zf.read(modern_wolf).decode("utf-8"))
        mod_vals = list(mod_obj.get("values", []))
        added = False
        for v in leg_vals:
            if v not in mod_vals:
                mod_vals.append(v)
                added = True
        if added:
            mod_obj["values"] = mod_vals
            out[modern_wolf] = _dump_json(mod_obj)

    # 4. Structure .nbt jigsaw pool / loot table fixes + strip blank dungeons_arise LootTable: "minecraft:"
    nbt_targets = set(WORLDGEN_NBT_EXACT_REPLACEMENTS.keys())
    for n in names:
        if n.startswith("data/dungeons_arise/") and n.endswith(".nbt"):
            nbt_targets.add(n)
    for nbt_path in sorted(nbt_targets):
        if nbt_path not in names:
            continue
        raw = zf.read(nbt_path)
        reps = WORLDGEN_NBT_EXACT_REPLACEMENTS.get(nbt_path, {})
        drop_blank = nbt_path.startswith("data/dungeons_arise/")
        # Quick pre-filter for dungeons_arise files without explicit replacements
        if drop_blank and not reps:
            dec = gzip.decompress(raw) if (len(raw) >= 2 and raw[0] == 0x1F and raw[1] == 0x8B) else raw
            if b"LootTable\x00\x0aminecraft:" not in dec and b"LootTable\x00\x00" not in dec:
                continue
        patched, cnt = patch_nbt_bytes(raw, reps, drop_blank_loot=drop_blank)
        if cnt > 0:
            out[nbt_path] = patched

    return out


def _compute_yungs_resource_patches(zf: zipfile.ZipFile) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    p = "data/betterstrongholds/structure/terminators/spiral_stairs_terminator.nbt"
    if p in zf.namelist():
        patched, cnt = patch_nbt_bytes(
            zf.read(p),
            {"betterstrongholds:spiral_stairs": "minecraft:empty"},
            drop_blank_loot=False,
        )
        if cnt > 0:
            out[p] = patched
    return out


# ---------------------------------------------------------------------------
# Embedded Java ASM 9 bytecode patcher (COMPUTE_MAXS only, explicit F_FULL)
# ---------------------------------------------------------------------------

JAVA_PATCHER_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class W2Opt4NzPatcher {
    private static final String OP_DESC = "Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;";
    private static final String OP_INTERNAL = "com/llamalad7/mixinextras/injector/wrapoperation/Operation";
    private static final String WRAP_OP_DESC = "Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;";
    private static final String REDIRECT_DESC = "Lorg/spongepowered/asm/mixin/injection/Redirect;";
    private static final String SUB_EVENT_DESC = "Lnet/neoforged/bus/api/SubscribeEvent;";
    private static final String LOGGING_OUT_DESC = "(Lnet/neoforged/neoforge/client/event/ClientPlayerNetworkEvent$LoggingOut;)V";
    private static final String SERVER_STOPPED_DESC = "(Lnet/neoforged/neoforge/event/server/ServerStoppedEvent;)V";
    private static final String LEVEL_UNLOAD_DESC = "(Lnet/neoforged/neoforge/event/level/LevelEvent$Unload;)V";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return m;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + (desc != null ? desc : ""));
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return f;
        }
        throw new IllegalStateException("Field not found: " + cn.name + "." + name);
    }

    private static byte[] writeAndCheck(ClassNode cn, byte[] original) {
        ClassReader cr = original != null ? new ClassReader(original) : null;
        if (cn.version > Opcodes.V25) cn.version = Opcodes.V25;
        ClassWriter cw = cr != null
            ? new ClassWriter(cr, ClassWriter.COMPUTE_MAXS)
            : new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        return out;
    }

    private static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    private static void addSubscribeAnnotation(MethodNode mn) {
        if (mn.visibleAnnotations == null) mn.visibleAnnotations = new ArrayList<>();
        mn.visibleAnnotations.add(new AnnotationNode(SUB_EVENT_DESC));
    }

    private static boolean callsStatic(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && owner.equals(mi.owner) && name.equals(mi.name) && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean insertBeforeAllReturns(MethodNode mn, InsnList snippetFactory) {
        List<AbstractInsnNode> rets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) rets.add(n);
        }
        if (rets.isEmpty()) throw new IllegalStateException("No RETURN in " + mn.name);
        for (AbstractInsnNode r : rets) {
            InsnList clone = new InsnList();
            Map<LabelNode, LabelNode> lm = new HashMap<>();
            for (AbstractInsnNode x = snippetFactory.getFirst(); x != null; x = x.getNext()) {
                if (x instanceof LabelNode ln) lm.put(ln, new LabelNode());
            }
            for (AbstractInsnNode x = snippetFactory.getFirst(); x != null; x = x.getNext()) {
                clone.add(x.clone(lm));
            }
            mn.instructions.insertBefore(r, clone);
        }
        return true;
    }

    private static void ensureClampUtfHelper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$clampUtf", "(Ljava/lang/String;I)Ljava/lang/String;")) return;
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$clampUtf",
            "(Ljava/lang/String;I)Ljava/lang/String;",
            null,
            null
        );
        LabelNode lNotNull = new LabelNode();
        LabelNode lRetOrig = new LabelNode();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        m.instructions.add(new LdcInsnNode(""));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        m.instructions.add(lNotNull);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/String", Opcodes.INTEGER}, 0, new Object[]{}));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lRetOrig));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        m.instructions.add(lRetOrig);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/String", Opcodes.INTEGER}, 0, new Object[]{}));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(m);
    }

    private static boolean patchWriteUtfCalls(ClassNode cn, MethodNode mn, int[] limits) {
        List<MethodInsnNode> targets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "writeUtf".equals(mi.name)
                    && "(Ljava/lang/String;)Lnet/minecraft/network/FriendlyByteBuf;".equals(mi.desc)) {
                targets.add(mi);
            }
        }
        if (targets.isEmpty()) {
            // Check already patched
            if (hasMethod(cn, "oalgo$clampUtf", "(Ljava/lang/String;I)Ljava/lang/String;")) return false;
            throw new IllegalStateException("No writeUtf(String) found in " + cn.name + "." + mn.name);
        }
        if (targets.size() != limits.length) {
            throw new IllegalStateException("Expected " + limits.length + " writeUtf calls in " + cn.name + "." + mn.name + ", got " + targets.size());
        }
        ensureClampUtfHelper(cn);
        for (int i = 0; i < targets.size(); i++) {
            MethodInsnNode mi = targets.get(i);
            int max = limits[i];
            InsnList pre = new InsnList();
            pre.add(new IntInsnNode(Opcodes.SIPUSH, max));
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$clampUtf", "(Ljava/lang/String;I)Ljava/lang/String;", false));
            pre.add(new IntInsnNode(Opcodes.SIPUSH, max));
            mn.instructions.insertBefore(mi, pre);
            mi.desc = "(Ljava/lang/String;I)Lnet/minecraft/network/FriendlyByteBuf;";
        }
        return true;
    }

    private static boolean patchItemStackStreamCodec(ClassNode cn) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        boolean changed = false;
        boolean foundAny = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && "net/minecraft/world/item/ItemStack".equals(fi.owner)
                    && "Lnet/minecraft/network/codec/StreamCodec;".equals(fi.desc)) {
                if ("STREAM_CODEC".equals(fi.name)) {
                    fi.name = "OPTIONAL_STREAM_CODEC";
                    changed = true;
                    foundAny = true;
                } else if ("OPTIONAL_STREAM_CODEC".equals(fi.name)) {
                    foundAny = true;
                }
            }
        }
        if (!foundAny) throw new IllegalStateException("ItemStack.*STREAM_CODEC not found in " + cn.name);
        return changed;
    }

    private static boolean convertRedirectAnnotationToWrapOp(MethodNode mn) {
        if (mn.visibleAnnotations == null) return false;
        for (AnnotationNode an : mn.visibleAnnotations) {
            if (REDIRECT_DESC.equals(an.desc)) {
                an.desc = WRAP_OP_DESC;
                if (an.values != null) {
                    for (int i = 0; i < an.values.size(); i += 2) {
                        if ("at".equals(an.values.get(i))) {
                            Object v = an.values.get(i + 1);
                            if (v instanceof AnnotationNode) {
                                List<Object> arr = new ArrayList<>();
                                arr.add(v);
                                an.values.set(i + 1, arr);
                            }
                        }
                    }
                }
                return true;
            }
            if (WRAP_OP_DESC.equals(an.desc)) {
                return false;
            }
        }
        throw new IllegalStateException("Neither @Redirect nor @WrapOperation on " + mn.name);
    }

    private static boolean replaceNewHashSetWithConcurrentKeySet(MethodNode mn, String fieldName) {
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fieldName.equals(fi.name)) {
                AbstractInsnNode p1 = prevReal(fi.getPrevious());
                if (p1 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && "java/util/HashSet".equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)) {
                    AbstractInsnNode p2 = prevReal(p1.getPrevious());
                    AbstractInsnNode p3 = p2 != null ? prevReal(p2.getPrevious()) : null;
                    if (p2 != null && p2.getOpcode() == Opcodes.DUP
                            && p3 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/HashSet".equals(ti.desc)) {
                        mn.instructions.insertBefore(p3, new MethodInsnNode(
                            Opcodes.INVOKESTATIC,
                            "java/util/concurrent/ConcurrentHashMap",
                            "newKeySet",
                            "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;",
                            false
                        ));
                        mn.instructions.remove(p3);
                        mn.instructions.remove(p2);
                        mn.instructions.remove(p1);
                        changed = true;
                    }
                }
            }
        }
        return changed;
    }

    // -----------------------------------------------------------------------
    // 1. Nourished-Suite: DeficiencyTracker.onDatapackSync
    // -----------------------------------------------------------------------
    private static boolean patchNourishedDeficiency(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onDatapackSync", "(Lnet/neoforged/neoforge/event/OnDatapackSyncEvent;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getPlayer".equals(mi.name)) return false;
        }
        LabelNode lContinue = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/OnDatapackSyncEvent", "getPlayer", "()Lnet/minecraft/server/level/ServerPlayer;", false));
        pre.add(new JumpInsnNode(Opcodes.IFNULL, lContinue));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lContinue);
        pre.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[]{cn.name, "net/neoforged/neoforge/event/OnDatapackSyncEvent"},
            0,
            new Object[]{}
        ));
        mn.instructions.insert(pre);
        return true;
    }

    // -----------------------------------------------------------------------
    // 2. ntgl: S2CInventoryPacket, WeaponItemTooltips, Logout cleanup
    // -----------------------------------------------------------------------
    private static boolean patchNtglS2CInventory(ClassNode cn) {
        MethodNode mn = findMethod(cn, "decode", "(Lnet/minecraft/network/FriendlyByteBuf;)Lcom/nukateam/ntgl/common/network/message/chassis/S2CInventoryPacket;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getListOrEmpty".equals(mi.name)) return false;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lNull = new LabelNode();
        LabelNode lDone = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/FriendlyByteBuf", "readInt", "()I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/FriendlyByteBuf", "readNbt", "()Lnet/minecraft/nbt/CompoundTag;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new LdcInsnNode("inventory"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getListOrEmpty", "(Ljava/lang/String;)Lnet/minecraft/nbt/ListTag;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lDone));
        mn.instructions.add(lNull);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"net/minecraft/network/FriendlyByteBuf", Opcodes.INTEGER, "net/minecraft/nbt/CompoundTag"}, 0, new Object[]{}));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/nbt/ListTag"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/nbt/ListTag", "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(lDone);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"net/minecraft/network/FriendlyByteBuf", Opcodes.INTEGER, "net/minecraft/nbt/CompoundTag", "net/minecraft/nbt/ListTag"}, 0, new Object[]{}));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, cn.name));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "<init>", "(ILnet/minecraft/nbt/ListTag;)V", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    private static boolean patchDecimalFormatThreadLocal(ClassNode cn, String fieldName, String tlFieldName, String helperName, String pattern, boolean rootLocale) {
        if (hasField(cn, tlFieldName)) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, tlFieldName, "Ljava/lang/ThreadLocal;", null, null));
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        InsnList initTl = new InsnList();
        initTl.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        initTl.add(new InsnNode(Opcodes.DUP));
        initTl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        initTl.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, tlFieldName, "Ljava/lang/ThreadLocal;"));
        clinit.instructions.insert(initTl);

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, "()Ljava/text/DecimalFormat;", null, null);
        LabelNode lRet = new LabelNode();
        helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, tlFieldName, "Ljava/lang/ThreadLocal;"));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        helper.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/text/DecimalFormat"));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        helper.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/text/DecimalFormat"));
        helper.instructions.add(new InsnNode(Opcodes.DUP));
        if (pattern != null) {
            helper.instructions.add(new LdcInsnNode(pattern));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/text/DecimalFormat", "<init>", "(Ljava/lang/String;)V", false));
        } else {
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/text/DecimalFormat", "<init>", "()V", false));
        }
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        if (rootLocale) {
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/text/DecimalFormatSymbols", "getInstance", "(Ljava/util/Locale;)Ljava/text/DecimalFormatSymbols;", false));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/text/DecimalFormat", "setDecimalFormatSymbols", "(Ljava/text/DecimalFormatSymbols;)V", false));
        }
        helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, tlFieldName, "Ljava/lang/ThreadLocal;"));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        helper.instructions.add(lRet);
        helper.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/text/DecimalFormat"}, 0, new Object[]{}));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        int rewritten = 0;
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name) || helperName.equals(m.name)) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && cn.name.equals(fi.owner) && fieldName.equals(fi.name) && "Ljava/text/DecimalFormat;".equals(fi.desc)) {
                    AbstractInsnNode repl = new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, "()Ljava/text/DecimalFormat;", false);
                    m.instructions.set(fi, repl);
                    n = repl;
                    rewritten++;
                }
            }
        }
        if (rewritten == 0) throw new IllegalStateException("No reads of " + cn.name + "." + fieldName + " found");
        return true;
    }

    private static boolean patchNtglClearHelper(ClassNode cn, String mapField, String mapDesc, boolean isStaticField, String instField) {
        if (hasMethod(cn, "oalgo$clearCache", "()V")) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clearCache", "()V", null, null);
        if (isStaticField) {
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, mapField, mapDesc));
            boolean isIface = "Ljava/util/Map;".equals(mapDesc);
            m.instructions.add(new MethodInsnNode(isIface ? Opcodes.INVOKEINTERFACE : Opcodes.INVOKEVIRTUAL, isIface ? "java/util/Map" : mapDesc.substring(1, mapDesc.length() - 1), "clear", "()V", isIface));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
        } else {
            LabelNode lDone = new LabelNode();
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, instField, "L" + cn.name + ";"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, mapField, mapDesc));
            boolean isIface = "Ljava/util/Map;".equals(mapDesc);
            m.instructions.add(new MethodInsnNode(isIface ? Opcodes.INVOKEINTERFACE : Opcodes.INVOKEVIRTUAL, isIface ? "java/util/Map" : mapDesc.substring(1, mapDesc.length() - 1), "clear", "()V", isIface));
            m.instructions.add(lDone);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(m);
        return true;
    }

    private static boolean patchNtglAimingLogout(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onClientTick", LOGGING_OUT_DESC);
        if (callsStatic(mn, "com/nukateam/ntgl/client/util/handler/ClientShootingHandler", "oalgo$clearCache", "()V")) return false;
        InsnList add = new InsnList();
        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new InsnNode(Opcodes.ACONST_NULL));
        add.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "weaponData", "Lcom/nukateam/ntgl/common/data/WeaponData;"));
        add.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/nukateam/ntgl/common/util/helpers/compatibility/PlayerAnimationHelper", "speedModifiers", "Ljava/util/HashMap;"));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "clear", "()V", false));
        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/nukateam/ntgl/client/util/handler/ClientShootingHandler", "oalgo$clearCache", "()V", false));
        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/nukateam/ntgl/client/util/handler/ClientReloadHandler", "oalgo$clearCache", "()V", false));
        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/nukateam/ntgl/client/util/handler/RecoilHandler", "oalgo$clearCache", "()V", false));
        add.add(new InsnNode(Opcodes.ACONST_NULL));
        add.add(new FieldInsnNode(Opcodes.PUTSTATIC, "com/nukateam/chassis_core/Global", "referenceMob", "Lnet/minecraft/world/entity/Entity;"));
        return insertBeforeAllReturns(mn, add);
    }

    // -----------------------------------------------------------------------
    // 3. Occultism-Suite: MessageUpdateStacks + ThirdEyeEffectRenderer logout
    // -----------------------------------------------------------------------
    private static boolean patchOccultismMessageUpdateStacks(ClassNode cn) {
        boolean changed = false;
        // 3a. uncompress: narrow catch(Exception) -> catch(DataFormatException)
        MethodNode unc = findMethod(cn, "uncompress", "(Lnet/minecraft/core/RegistryAccess;)V");
        Set<LabelNode> dfeHandlers = new HashSet<>();
        for (TryCatchBlockNode tcb : unc.tryCatchBlocks) {
            if ("java/lang/Exception".equals(tcb.type)) {
                tcb.type = "java/util/zip/DataFormatException";
                dfeHandlers.add(tcb.handler);
                changed = true;
            }
        }
        if (!dfeHandlers.isEmpty()) {
            for (LabelNode h : dfeHandlers) {
                for (AbstractInsnNode n = h.getNext(); n != null; n = n.getNext()) {
                    if (n instanceof FrameNode fn) {
                        if (fn.stack != null) {
                            for (int i = 0; i < fn.stack.size(); i++) {
                                if ("java/lang/Exception".equals(fn.stack.get(i))) {
                                    fn.stack.set(i, "java/util/zip/DataFormatException");
                                }
                            }
                        }
                        break;
                    }
                    if (!(n instanceof LineNumberNode) && !(n instanceof LabelNode)) break;
                }
            }
        }
        // 3b. decode: validate compressedSize in [0, 8_388_608] and <= readableBytes(), set writerIndex(compressedSize)
        MethodNode dec = findMethod(cn, "decode", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)V");
        boolean decPatched = false;
        for (AbstractInsnNode n = dec.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "writerIndex".equals(mi.name)) {
                decPatched = true;
                break;
            }
        }
        if (!decPatched) {
            dec.instructions.clear();
            dec.tryCatchBlocks.clear();
            dec.localVariables = null;
            LabelNode lThrow = new LabelNode();
            LabelNode lOk = new LabelNode();
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dec.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf", "readVarInt", "()I", false));
            dec.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "usedItemTypes", "I"));
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dec.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf", "readVarLong", "()J", false));
            dec.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "usedTotalItemCount", "J"));
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dec.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf", "readVarInt", "()I", false));
            dec.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "maxItemTypes", "I"));
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dec.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf", "readVarLong", "()J", false));
            dec.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "maxTotalItemCount", "J"));
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dec.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf", "readVarInt", "()I", false));
            dec.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            // bounds check: 0 <= size <= 8_388_608 && size <= buf.readableBytes()
            dec.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            dec.instructions.add(new JumpInsnNode(Opcodes.IFLT, lThrow));
            dec.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            dec.instructions.add(new LdcInsnNode(8388608));
            dec.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lThrow));
            dec.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dec.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf", "readableBytes", "()I", false));
            dec.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lOk));
            dec.instructions.add(lThrow);
            dec.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "net/minecraft/network/RegistryFriendlyByteBuf", Opcodes.INTEGER}, 0, new Object[]{}));
            dec.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalArgumentException"));
            dec.instructions.add(new InsnNode(Opcodes.DUP));
            dec.instructions.add(new LdcInsnNode("Invalid compressed stack payload size"));
            dec.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "(Ljava/lang/String;)V", false));
            dec.instructions.add(new InsnNode(Opcodes.ATHROW));
            dec.instructions.add(lOk);
            dec.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "net/minecraft/network/RegistryFriendlyByteBuf", Opcodes.INTEGER}, 0, new Object[]{}));
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            dec.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            dec.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/netty/buffer/Unpooled", "buffer", "(I)Lio/netty/buffer/ByteBuf;", false));
            dec.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "payload", "Lio/netty/buffer/ByteBuf;"));
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            dec.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "payload", "Lio/netty/buffer/ByteBuf;"));
            dec.instructions.add(new InsnNode(Opcodes.ICONST_0));
            dec.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            dec.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf", "readBytes", "(Lio/netty/buffer/ByteBuf;II)Lnet/minecraft/network/FriendlyByteBuf;", false));
            dec.instructions.add(new InsnNode(Opcodes.POP));
            dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            dec.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "payload", "Lio/netty/buffer/ByteBuf;"));
            dec.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            dec.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "io/netty/buffer/ByteBuf", "writerIndex", "(I)Lio/netty/buffer/ByteBuf;", false));
            dec.instructions.add(new InsnNode(Opcodes.POP));
            dec.instructions.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        }
        return changed;
    }

    private static boolean patchOccultismThirdEye(ClassNode cn) {
        if (hasMethod(cn, "oalgo$clearLevelRef", "()V")) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$clearLevelRef", "()V", null, null);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "lastLevel", "Lnet/minecraft/world/level/Level;"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "lastOrigin", "Lnet/minecraft/core/BlockPos;"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "uncoveredBlocks", "Ljava/util/Set;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "clear", "()V", true));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return true;
    }

    private static boolean patchOccultismLogout(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onClientLogout", LOGGING_OUT_DESC);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "oalgo$clearLevelRef".equals(mi.name)) return false;
        }
        InsnList add = new InsnList();
        add.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/klikli_dev/occultism/Occultism", "THIRD_EYE_EFFECT_RENDERER", "Lcom/klikli_dev/occultism/client/render/ThirdEyeEffectRenderer;"));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/client/render/ThirdEyeEffectRenderer", "oalgo$clearLevelRef", "()V", false));
        return insertBeforeAllReturns(mn, add);
    }

    // -----------------------------------------------------------------------
    // 4. OPAC: CommonEventsNeoForge.oalgo$onServerStopped
    // -----------------------------------------------------------------------
    private static boolean patchOpacServerStopped(ClassNode cn) {
        if (hasMethod(cn, "oalgo$onServerStopped", SERVER_STOPPED_DESC)) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$onServerStopped", SERVER_STOPPED_DESC, null, null);
        addSubscribeAnnotation(m);
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, "xaero/pac/common/event/CommonEvents", "lastServerStarted", "Lnet/minecraft/server/MinecraftServer;"));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return true;
    }

    // -----------------------------------------------------------------------
    // 5. Oritech: Oritech.onServerStopped clear 5 static SavedData maps
    // -----------------------------------------------------------------------
    private static boolean patchOritechServerStopped(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onServerStopped", SERVER_STOPPED_DESC);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "ENERGY_PIPE_DATA".equals(fi.name)) return false;
        }
        String[][] maps = {
            {"rearth/oritech/block/blocks/pipes/energy/EnergyPipeBlock", "ENERGY_PIPE_DATA"},
            {"rearth/oritech/block/blocks/pipes/fluid/FluidPipeBlock", "FLUID_PIPE_DATA"},
            {"rearth/oritech/block/blocks/pipes/item/ItemPipeBlock", "ITEM_PIPE_DATA"},
            {"rearth/oritech/block/blocks/pipes/energy/SuperConductorBlock", "SUPERCONDUCTOR_DATA"},
            {"rearth/oritech/block/entity/interaction/EnergyTransmissionPoleEntity", "POLE_NETWORK_DATA"},
        };
        InsnList add = new InsnList();
        for (String[] pair : maps) {
            add.add(new FieldInsnNode(Opcodes.GETSTATIC, pair[0], pair[1], "Ljava/util/HashMap;"));
            add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "clear", "()V", false));
        }
        return insertBeforeAllReturns(mn, add);
    }

    // -----------------------------------------------------------------------
    // 6. PneumaticCraft: AmadroneEntity null-guard + AmadronPlayerOffer UTF
    // -----------------------------------------------------------------------
    private static boolean patchPncAmadrone(ClassNode cn) {
        MethodNode mn = findMethod(cn, "addAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueOutput;)V");
        if (hasMethod(cn, "oalgo$nonNullStr", "(Ljava/lang/String;)Ljava/lang/String;")) return false;
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$nonNullStr", "(Ljava/lang/String;)Ljava/lang/String;", null, null);
        LabelNode lOk = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        helper.instructions.add(new LdcInsnNode(""));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        helper.instructions.add(lOk);
        helper.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"}, 0, new Object[]{}));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && "buyingPlayer".equals(fi.name)) {
                mn.instructions.insert(fi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$nonNullStr", "(Ljava/lang/String;)Ljava/lang/String;", false));
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException("buyingPlayer GETFIELD not found in AmadroneEntity.addAdditionalSaveData");
        return true;
    }

    private static boolean patchPncAmadronOffer(ClassNode cn) {
        MethodNode mn = findMethod(cn, "write", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)V");
        return patchWriteUtfCalls(cn, mn, new int[]{100});
    }

    // -----------------------------------------------------------------------
    // 7. PointBlank: MinecraftDualSwapMixin @Redirect -> @WrapOperation
    // -----------------------------------------------------------------------
    private static boolean patchPointBlankMixin(ClassNode cn) {
        boolean changed = false;
        MethodNode m1 = findMethod(cn, "pointblank$queueDeferredMainHandSlotChange", null);
        if (convertRedirectAnnotationToWrapOp(m1)) {
            m1.desc = "(Lnet/minecraft/world/entity/player/Inventory;I" + OP_DESC + ")V";
            m1.signature = null;
            m1.localVariables = null;
            m1.parameters = null;
            // Shift local vars >= 3 by +1 (since Operation is slot 3)
            for (AbstractInsnNode n = m1.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode vi && vi.var >= 3) vi.var += 1;
                if (n instanceof IincInsnNode ii && ii.var >= 3) ii.var += 1;
                if (n instanceof FrameNode fn) {
                    if (fn.type == Opcodes.F_FULL || fn.type == Opcodes.F_NEW) {
                        if (fn.local != null && fn.local.size() >= 3) {
                            List<Object> nl = new ArrayList<>(fn.local);
                            nl.add(3, OP_INTERNAL);
                            fn.local = nl;
                        }
                    } else if (fn.type == Opcodes.F_APPEND && fn.local != null) {
                        // Convert to F_FULL cleanly by rebuilding method body below
                    }
                }
            }
            // Rebuild clean body with explicit F_FULL frames (only 32 bytes!)
            m1.instructions.clear();
            m1.tryCatchBlocks.clear();
            LabelNode lCall = new LabelNode();
            LabelNode lEnd = new LabelNode();
            m1.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
            m1.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
            m1.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            m1.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/vicmatskiv/pointblank/client/ClientEventHandler", "getInstance", "()Lcom/vicmatskiv/pointblank/client/ClientEventHandler;", false));
            m1.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m1.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lCall));
            m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m1.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m1.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/vicmatskiv/pointblank/client/ClientEventHandler", "tryQueueDeferredMainHandSlotChange", "(Lnet/minecraft/client/player/LocalPlayer;I)Z", false));
            m1.instructions.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
            m1.instructions.add(lCall);
            m1.instructions.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{cn.name, "net/minecraft/world/entity/player/Inventory", Opcodes.INTEGER, OP_INTERNAL, "net/minecraft/client/player/LocalPlayer", "com/vicmatskiv/pointblank/client/ClientEventHandler"}, 0, new Object[]{}));
            m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m1.instructions.add(new InsnNode(Opcodes.ICONST_2));
            m1.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            m1.instructions.add(new InsnNode(Opcodes.DUP));
            m1.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m1.instructions.add(new InsnNode(Opcodes.AASTORE));
            m1.instructions.add(new InsnNode(Opcodes.DUP));
            m1.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m1.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m1.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            m1.instructions.add(new InsnNode(Opcodes.AASTORE));
            m1.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OP_INTERNAL, "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
            m1.instructions.add(new InsnNode(Opcodes.POP));
            m1.instructions.add(lEnd);
            m1.instructions.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{cn.name, "net/minecraft/world/entity/player/Inventory", Opcodes.INTEGER, OP_INTERNAL, "net/minecraft/client/player/LocalPlayer", "com/vicmatskiv/pointblank/client/ClientEventHandler"}, 0, new Object[]{}));
            m1.instructions.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        }
        MethodNode m2 = findMethod(cn, "pointblank$delayDualWieldSwap", null);
        if (convertRedirectAnnotationToWrapOp(m2)) {
            m2.desc = "(Lnet/minecraft/client/multiplayer/ClientPacketListener;Lnet/minecraft/network/protocol/Packet;" + OP_DESC + ")V";
            m2.signature = null;
            m2.localVariables = null;
            m2.parameters = null;
            m2.instructions.clear();
            m2.tryCatchBlocks.clear();
            LabelNode lSend = new LabelNode();
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m2.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/network/protocol/game/ServerboundPlayerActionPacket"));
            m2.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSend));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m2.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/network/protocol/game/ServerboundPlayerActionPacket"));
            m2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/protocol/game/ServerboundPlayerActionPacket", "getAction", "()Lnet/minecraft/network/protocol/game/ServerboundPlayerActionPacket$Action;", false));
            m2.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/network/protocol/game/ServerboundPlayerActionPacket$Action", "SWAP_ITEM_WITH_OFFHAND", "Lnet/minecraft/network/protocol/game/ServerboundPlayerActionPacket$Action;"));
            m2.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lSend));
            m2.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
            m2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
            m2.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            m2.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/vicmatskiv/pointblank/client/ClientEventHandler", "getInstance", "()Lcom/vicmatskiv/pointblank/client/ClientEventHandler;", false));
            m2.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m2.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSend));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/vicmatskiv/pointblank/client/ClientEventHandler", "tryHandleOffhandSwap", "(Lnet/minecraft/client/player/LocalPlayer;)Z", false));
            m2.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSend));
            m2.instructions.add(new InsnNode(Opcodes.RETURN));
            m2.instructions.add(lSend);
            m2.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{cn.name, "net/minecraft/client/multiplayer/ClientPacketListener", "net/minecraft/network/protocol/Packet", OP_INTERNAL}, 0, new Object[]{}));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m2.instructions.add(new InsnNode(Opcodes.ICONST_2));
            m2.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            m2.instructions.add(new InsnNode(Opcodes.DUP));
            m2.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m2.instructions.add(new InsnNode(Opcodes.AASTORE));
            m2.instructions.add(new InsnNode(Opcodes.DUP));
            m2.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m2.instructions.add(new InsnNode(Opcodes.AASTORE));
            m2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OP_INTERNAL, "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
            m2.instructions.add(new InsnNode(Opcodes.POP));
            m2.instructions.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        }
        return changed;
    }

    // -----------------------------------------------------------------------
    // 8. ProductiveBees: AmberBlockEntity WeakReference + ClientModEventHandler
    // -----------------------------------------------------------------------
    private static boolean patchProductiveBeesAmber(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getCachedEntity", "()Lnet/minecraft/world/entity/Entity;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && "java/lang/ref/WeakReference".equals(ti.desc)) return false;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lRetNull = new LabelNode();
        LabelNode lUnwrappedNull = new LabelNode();
        LabelNode lPutCheck = new LabelNode();
        LabelNode lRetEnt = new LabelNode();
        // CompoundTag tag = this.entityTag; Level lvl = this.level;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entityTag", "Lnet/minecraft/nbt/CompoundTag;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$s50GetLevelMap", "(Lnet/minecraft/world/level/Level;)Ljava/util/Map;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "hashCode", "()I", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/ref/WeakReference"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lUnwrappedNull));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRetEnt));
        mn.instructions.add(lUnwrappedNull);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{cn.name, "net/minecraft/nbt/CompoundTag", "net/minecraft/world/level/Level", "java/util/Map", "java/lang/Integer"}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "createEntity", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/nbt/CompoundTag;)Lnet/minecraft/world/entity/Entity;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetEnt));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        mn.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lPutCheck));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        mn.instructions.add(lPutCheck);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{cn.name, "net/minecraft/nbt/CompoundTag", "net/minecraft/world/level/Level", "java/util/Map", "java/lang/Integer", Opcodes.TOP, "net/minecraft/world/entity/Entity"}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ref/WeakReference"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(lRetEnt);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{cn.name, "net/minecraft/nbt/CompoundTag", "net/minecraft/world/level/Level", "java/util/Map", "java/lang/Integer", Opcodes.TOP, "net/minecraft/world/entity/Entity"}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.add(lRetNull);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "net/minecraft/nbt/CompoundTag", "net/minecraft/world/level/Level"}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    private static boolean patchProductiveBeesLogout(ClassNode cn) {
        if (hasMethod(cn, "oalgo$onClientLogout", LOGGING_OUT_DESC)) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$onClientLogout", LOGGING_OUT_DESC, null, null);
        addSubscribeAnnotation(m);
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "cy/jdkdigital/productivebees/client/render/item/JarBlockItemRenderer", "beeEntities", "Ljava/util/concurrent/ConcurrentHashMap;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "clear", "()V", false));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return true;
    }

    // -----------------------------------------------------------------------
    // 9. QoL-Bundle: StatePos$OalgoClient, Wands, EasyMobFarm, CarryOn
    // -----------------------------------------------------------------------
    private static byte[] buildStatePosOalgoClient(ClassNode statePosCn) {
        MethodNode orig = findMethod(statePosCn, "getItemList", "(Ljava/util/ArrayList;)Ljava/util/Map;");
        ClassNode helper = new ClassNode();
        helper.version = Math.min(statePosCn.version, Opcodes.V25);
        helper.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        helper.name = "com/direwolf20/buildinggadgets2/util/datatypes/StatePos$OalgoClient";
        helper.superName = "java/lang/Object";

        MethodNode ctor = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        helper.methods.add(ctor);

        MethodNode m = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "getItemList",
            "(Ljava/util/ArrayList;)Ljava/util/Map;",
            null,
            null
        );
        // Copy instructions verbatim
        Map<LabelNode, LabelNode> lm = new HashMap<>();
        for (AbstractInsnNode n = orig.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode ln) lm.put(ln, new LabelNode());
        }
        for (AbstractInsnNode n = orig.instructions.getFirst(); n != null; n = n.getNext()) {
            m.instructions.add(n.clone(lm));
        }
        helper.methods.add(m);
        return writeAndCheck(helper, null);
    }

    private static boolean patchStatePosDelegate(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getItemList", "(Ljava/util/ArrayList;)Ljava/util/Map;");
        if (callsStatic(mn, "com/direwolf20/buildinggadgets2/util/datatypes/StatePos$OalgoClient", "getItemList", "(Ljava/util/ArrayList;)Ljava/util/Map;")) {
            return false;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            "com/direwolf20/buildinggadgets2/util/datatypes/StatePos$OalgoClient",
            "getItemList",
            "(Ljava/util/ArrayList;)Ljava/util/Map;",
            false
        ));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    private static boolean patchWandsResetOnLevelChange(ClassNode cn) {
        MethodNode mn = findMethod(cn, "resetOnLevelChange", "(Lnet/minecraft/world/level/Level;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "player".equals(fi.name)) return false;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                    && "net/nicguzzo/wands/wand/Wand".equals(fi.owner) && "level".equals(fi.name)) {
                InsnList extra = new InsnList();
                extra.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "wand", "Lnet/nicguzzo/wands/wand/Wand;"));
                extra.add(new InsnNode(Opcodes.ACONST_NULL));
                extra.add(new FieldInsnNode(Opcodes.PUTFIELD, "net/nicguzzo/wands/wand/Wand", "player", "Lnet/minecraft/world/entity/player/Player;"));
                mn.instructions.insert(fi, extra);
                return true;
            }
        }
        throw new IllegalStateException("Wand.level PUTFIELD not found in ClientRender.resetOnLevelChange");
    }

    private static boolean patchEasyMobFarmLootManager(ClassNode cn) {
        if (hasMethod(cn, "oalgo$clearFakePlayer", "()V")) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clearFakePlayer", "()V", null, null);
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "fakePlayer", "Lde/markusbordihn/easymobfarm/server/player/FakePlayer;"));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return true;
    }

    private static boolean patchEasyMobFarmServerStopped(ClassNode cn) {
        if (hasMethod(cn, "oalgo$onServerStopped", SERVER_STOPPED_DESC)) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$onServerStopped", SERVER_STOPPED_DESC, null, null);
        addSubscribeAnnotation(m);
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "de/markusbordihn/easymobfarm/loot/LootManager", "oalgo$clearFakePlayer", "()V", false));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return true;
    }

    private static boolean patchEasyMobFarmRendererManager(ClassNode cn) {
        if (hasMethod(cn, "oalgo$clearCache", "()V")) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clearCache", "()V", null, null);
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "entityMap", "Ljava/util/Map;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "unusableCapturedMobs", "Ljava/util/Map;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return true;
    }

    private static boolean patchEasyMobFarmClientLogout(ClassNode cn) {
        if (hasMethod(cn, "oalgo$onClientLogout", LOGGING_OUT_DESC)) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$onClientLogout", LOGGING_OUT_DESC, null, null);
        addSubscribeAnnotation(m);
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "de/markusbordihn/easymobfarm/client/renderer/manager/RendererManager", "oalgo$clearCache", "()V", false));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return true;
    }

    private static boolean patchCarryRenderHelper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$clearAllRenderEntities", "()V")) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clearAllRenderEntities", "()V", null, null);
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "RENDER_ENTITY_CACHE", "Ljava/util/Map;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return true;
    }

    private static boolean patchCarryOnClientLogout(ClassNode cn) {
        if (hasMethod(cn, "oalgo$onClientLogout", LOGGING_OUT_DESC)) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$onClientLogout", LOGGING_OUT_DESC, null, null);
        addSubscribeAnnotation(m);
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "tschipp/carryon/client/render/CarryRenderHelper", "oalgo$clearAllRenderEntities", "()V", false));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return true;
    }

    // -----------------------------------------------------------------------
    // 10. Quark-Suite: EnderWatcher, Biolith ThreadLocals, FeedingTrough, Emote
    // -----------------------------------------------------------------------
    private static boolean patchQuarkEnderWatcher(ClassNode cn) {
        MethodNode mn = findMethod(cn, "oalgo$getFake", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/entity/monster/Enderman;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && "java/lang/ref/WeakReference".equals(ti.desc)) return false;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lCreate = new LabelNode();
        LabelNode lPos = new LabelNode();
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$FAKE_ENDERMEN", "Ljava/util/Map;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/ref/WeakReference"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/monster/Enderman"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lPos));
        mn.instructions.add(lCreate);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "java/lang/ref/WeakReference"}, 0, new Object[]{}));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/entity/monster/Enderman"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntityTypes", "ENDERMAN", "Lnet/minecraft/world/entity/EntityType;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/monster/Enderman", "<init>", "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/world/level/Level;)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$FAKE_ENDERMEN", "Ljava/util/Map;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ref/WeakReference"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(lPos);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "java/lang/ref/WeakReference", "net/minecraft/world/entity/monster/Enderman"}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new LdcInsnNode(0.5d));
        mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new LdcInsnNode(0.5d));
        mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/monster/Enderman", "getEyeHeight", "()F", false));
        mn.instructions.add(new InsnNode(Opcodes.F2D));
        mn.instructions.add(new InsnNode(Opcodes.DSUB));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new LdcInsnNode(0.5d));
        mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/monster/Enderman", "setPos", "(DDD)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    private static boolean patchBiolithDimensionBiomePlacement(ClassNode cn) {
        if (hasMethod(cn, "oalgo$clearEvalThreadLocals", "()V")) return false;
        MethodNode clr = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$clearEvalThreadLocals", "()V", null, null);
        clr.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "EVALUATING_WORLD", "Ljava/lang/ThreadLocal;"));
        clr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
        clr.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "EVALUATING_BIOME_POS", "Ljava/lang/ThreadLocal;"));
        clr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
        clr.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clr);

        String[] names = {"getReplacement", "getBiomeData"};
        for (String mname : names) {
            MethodNode orig = findMethod(cn, mname, null);
            String desc = orig.desc;
            String origHelper = "oalgo$orig_" + mname;
            int origAccess = orig.access;
            String origSig = orig.signature;
            orig.name = origHelper;
            orig.access = Opcodes.ACC_PRIVATE;

            MethodNode wrap = new MethodNode(origAccess, mname, desc, origSig, null);
            LabelNode lTry = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            wrap.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, null));
            wrap.instructions.add(lTry);
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            wrap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            wrap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            wrap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, origHelper, desc, false));
            wrap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
            wrap.instructions.add(lEnd);
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$clearEvalThreadLocals", "()V", false));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            wrap.instructions.add(new InsnNode(Opcodes.ARETURN));
            wrap.instructions.add(lCatch);
            wrap.instructions.add(new FrameNode(
                Opcodes.F_FULL,
                6,
                new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/level/biome/Climate$TargetPoint", "com/terraformersmc/biolith/api/biome/BiolithFittestNodes"},
                1,
                new Object[]{"java/lang/Throwable"}
            ));
            wrap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$clearEvalThreadLocals", "()V", false));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
            wrap.instructions.add(new InsnNode(Opcodes.ATHROW));
            cn.methods.add(wrap);
        }
        return true;
    }

    private static boolean patchBiolithFeatureSorter(ClassNode cn) {
        MethodNode mn = findMethod(cn, "biolith$wrapFeatureIndexer", null);
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if (tcb.type == null) return false; // already has finally handler
        }
        // Rebuild clean method preserving exact annotations & signature
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lNotForced = new LabelNode();
        LabelNode lNotRec = new LabelNode();
        LabelNode lTry = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatchIse = new LabelNode();
        LabelNode lAfterCatch = new LabelNode();
        LabelNode lCatchAny = new LabelNode();
        LabelNode lRet = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lTryEnd, lCatchIse, "java/lang/IllegalStateException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lAfterCatch, lCatchAny, null));

        Object[] baseLocals = new Object[]{"java/util/List", "java/util/function/Function", Opcodes.INTEGER, OP_INTERNAL};

        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/terraformersmc/biolith/impl/Biolith", "getConfigManager", "()Lcom/terraformersmc/biolith/impl/config/BiolithConfigManager;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/terraformersmc/biolith/impl/config/BiolithConfigManager", "getGeneralConfig", "()Lcom/terraformersmc/biolith/impl/config/BiolithGeneralConfig;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/terraformersmc/biolith/impl/config/BiolithGeneralConfig", "forceResilientFeatureIndexer", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotForced));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/terraformersmc/biolith/impl/Biolith", "LOGGER", "Lorg/slf4j/Logger;"));
        mn.instructions.add(new LdcInsnNode("Using Biolith's resilient feature indexer (force_resilient_feature_indexer = true)."));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "info", "(Ljava/lang/String;)V", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/terraformersmc/biolith/impl/feature/ResilientPlacedFeatureIndexer", "collectIndexedFeatures", "(Ljava/util/List;Ljava/util/function/Function;)Ljava/util/List;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        mn.instructions.add(lNotForced);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, baseLocals, 0, new Object[]{}));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "BIOLITH_RECURSION", "Ljava/lang/ThreadLocal;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotRec));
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
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OP_INTERNAL, "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        mn.instructions.add(lNotRec);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, baseLocals, 0, new Object[]{}));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "BIOLITH_RECURSION", "Ljava/lang/ThreadLocal;"));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));

        mn.instructions.add(lTry);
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
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OP_INTERNAL, "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(lTryEnd);
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lAfterCatch));

        mn.instructions.add(lCatchIse);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, baseLocals, 1, new Object[]{"java/lang/IllegalStateException"}));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/terraformersmc/biolith/impl/Biolith", "LOGGER", "Lorg/slf4j/Logger;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/IllegalStateException", "getMessage", "()Ljava/lang/String;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;)V", true));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/terraformersmc/biolith/impl/Biolith", "LOGGER", "Lorg/slf4j/Logger;"));
        mn.instructions.add(new LdcInsnNode("Vanilla feature indexer failed; retrying with Biolith's resilient feature indexer..."));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;)V", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/terraformersmc/biolith/impl/feature/ResilientPlacedFeatureIndexer", "collectIndexedFeatures", "(Ljava/util/List;Ljava/util/function/Function;)Ljava/util/List;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

        mn.instructions.add(lAfterCatch);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"java/util/List", "java/util/function/Function", Opcodes.INTEGER, OP_INTERNAL, "java/util/List"}, 0, new Object[]{}));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "BIOLITH_RECURSION", "Ljava/lang/ThreadLocal;"));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        mn.instructions.add(lCatchAny);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, baseLocals, 1, new Object[]{"java/lang/Throwable"}));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "BIOLITH_RECURSION", "Ljava/lang/ThreadLocal;"));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new InsnNode(Opcodes.ATHROW));

        mn.instructions.add(lRet);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"java/util/List", "java/util/function/Function", Opcodes.INTEGER, OP_INTERNAL, "java/util/List"}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    private static boolean patchQuarkFeedingTrough(ClassNode cn) {
        if (hasMethod(cn, "oalgo$clearServerCaches", "()V")) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clearServerCaches", "()V", null, null);
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FREE_FAKE_PLAYERS", "Ljava/util/Set;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "clear", "()V", true));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "NEARBY_TROUGH_CACHE", "Ljava/util/WeakHashMap;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/WeakHashMap", "clear", "()V", false));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "fakePlayersCount", "I"));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return true;
    }

    private static boolean patchQuarkBiolithInitStop(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$new$1", SERVER_STOPPED_DESC);
        if (callsStatic(mn, "org/violetmoon/quark/content/automation/module/FeedingTroughModule", "oalgo$clearServerCaches", "()V")) return false;
        InsnList add = new InsnList();
        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/violetmoon/quark/content/automation/module/FeedingTroughModule", "oalgo$clearServerCaches", "()V", false));
        return insertBeforeAllReturns(mn, add);
    }

    private static boolean patchQuarkEmoteHandler(ClassNode cn) {
        if (hasMethod(cn, "oalgo$clearPlayerEmotes", "()V")) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clearPlayerEmotes", "()V", null, null);
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "playerEmotes", "Ljava/util/Map;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return true;
    }

    private static boolean patchQuarkClientLogout(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onLoggingOut", LOGGING_OUT_DESC);
        if (callsStatic(mn, "org/violetmoon/quark/content/tweaks/client/emote/EmoteHandler", "oalgo$clearPlayerEmotes", "()V")) return false;
        InsnList add = new InsnList();
        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/violetmoon/quark/content/tweaks/client/emote/EmoteHandler", "oalgo$clearPlayerEmotes", "()V", false));
        return insertBeforeAllReturns(mn, add);
    }

    // -----------------------------------------------------------------------
    // 13. Storage-Addons: Tom's Storage ServerEvents
    // -----------------------------------------------------------------------
    private static boolean patchTomsStorageServerEvents(ClassNode cn) {
        boolean changed = false;
        if (!hasMethod(cn, "oalgo$onServerStopped", SERVER_STOPPED_DESC)) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$onServerStopped", SERVER_STOPPED_DESC, null, null);
            addSubscribeAnnotation(m);
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/tom/storagemod/util/WorldStates", "clearWorldStates", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
            changed = true;
        }
        if (!hasMethod(cn, "oalgo$onLevelUnload", LEVEL_UNLOAD_DESC)) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$onLevelUnload", LEVEL_UNLOAD_DESC, null, null);
            addSubscribeAnnotation(m);
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/tom/storagemod/util/WorldStates", "cableNetworks", "Ljava/util/Map;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/level/LevelEvent$Unload", "getLevel", "()Lnet/minecraft/world/level/LevelAccessor;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
            changed = true;
        }
        return changed;
    }

    // -----------------------------------------------------------------------
    // 14. SFM: FacadeData.load null-safe Optional reads
    // -----------------------------------------------------------------------
    private static boolean patchSfmFacadeData(ClassNode cn) {
        MethodNode mn = findMethod(cn, "load", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/storage/ValueInput;)Lca/teamdman/sfm/common/facade/FacadeData;");
        boolean hasOrElse = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "orElse".equals(mi.name)) {
                hasOrElse = true;
                break;
            }
        }
        if (hasOrElse) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lRetNull = new LabelNode();

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new LdcInsnNode("sfm:facade"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput", "child", "(Ljava/lang/String;)Ljava/util/Optional;", true));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/storage/ValueInput"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new LdcInsnNode("block_state"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/state/BlockState", "CODEC", "Lcom/mojang/serialization/Codec;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput", "read", "(Ljava/lang/String;Lcom/mojang/serialization/Codec;)Ljava/util/Optional;", true));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/state/BlockState"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new LdcInsnNode("direction"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction", "CODEC", "Lnet/minecraft/util/StringRepresentable$EnumCodec;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput", "read", "(Ljava/lang/String;Lcom/mojang/serialization/Codec;)Ljava/util/Optional;", true));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Direction"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new LdcInsnNode("texture_mode"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "ca/teamdman/sfm/common/facade/FacadeTextureMode", "CODEC", "Lnet/minecraft/util/StringRepresentable$EnumCodec;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput", "read", "(Ljava/lang/String;Lcom/mojang/serialization/Codec;)Ljava/util/Optional;", true));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "ca/teamdman/sfm/common/facade/FacadeTextureMode"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, cn.name));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "<init>", "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/Direction;Lca/teamdman/sfm/common/facade/FacadeTextureMode;)V", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lRetNull);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/level/storage/ValueInput"}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // -----------------------------------------------------------------------
    // 15. Supplementaries-Suite: Moonlight concurrency + UTF bounds
    // -----------------------------------------------------------------------
    private static boolean patchMoonlightWoodTypeRegistry(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getFromVanilla", "(Lnet/minecraft/world/level/block/state/properties/WoodType;)Lnet/mehvahdjukaar/moonlight/api/set/wood/WoodType;");
        if ((mn.access & Opcodes.ACC_SYNCHRONIZED) != 0) return false;
        mn.access |= Opcodes.ACC_SYNCHRONIZED;
        return true;
    }

    private static boolean patchMoonlightInMemoryPack(ClassNode cn) {
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            if ("<init>".equals(m.name)) {
                if (replaceNewHashSetWithConcurrentKeySet(m, "namespaces")) changed = true;
            }
        }
        return changed;
    }

    private static boolean patchMoonlightAbstractCached(ClassNode cn) {
        boolean changed = false;
        FieldNode crField = findField(cn, "cachedResources");
        if ((crField.access & Opcodes.ACC_VOLATILE) == 0) {
            crField.access |= Opcodes.ACC_VOLATILE;
            changed = true;
        }
        for (MethodNode m : cn.methods) {
            if ("<init>".equals(m.name)) {
                if (replaceNewHashSetWithConcurrentKeySet(m, "namespaces")) changed = true;
            }
        }
        // Single volatile capture in listResources
        MethodNode listRes = findMethod(cn, "listResources", "(Lnet/minecraft/server/packs/PackType;Ljava/lang/String;Ljava/lang/String;Lnet/minecraft/server/packs/PackResources$ResourceOutput;)V");
        if (countFieldReads(listRes, "cachedResources") > 1) {
            listRes.instructions.clear();
            listRes.tryCatchBlocks.clear();
            listRes.localVariables = null;
            LabelNode lOk = new LabelNode();
            LabelNode lDo = new LabelNode();
            listRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            listRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            listRes.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "packType", "Lnet/minecraft/server/packs/PackType;"));
            listRes.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lOk));
            listRes.instructions.add(new InsnNode(Opcodes.RETURN));
            listRes.instructions.add(lOk);
            listRes.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{cn.name, "net/minecraft/server/packs/PackType", "java/lang/String", "java/lang/String", "net/minecraft/server/packs/PackResources$ResourceOutput"}, 0, new Object[]{}));
            listRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            listRes.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cachedResources", "Lnet/minecraft/server/packs/PackResources;"));
            listRes.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            listRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            listRes.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lDo));
            listRes.instructions.add(new InsnNode(Opcodes.RETURN));
            listRes.instructions.add(lDo);
            listRes.instructions.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{cn.name, "net/minecraft/server/packs/PackType", "java/lang/String", "java/lang/String", "net/minecraft/server/packs/PackResources$ResourceOutput", "net/minecraft/server/packs/PackResources"}, 0, new Object[]{}));
            listRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            listRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            listRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            listRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            listRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            listRes.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/PackResources", "listResources", "(Lnet/minecraft/server/packs/PackType;Ljava/lang/String;Ljava/lang/String;Lnet/minecraft/server/packs/PackResources$ResourceOutput;)V", true));
            listRes.instructions.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        }
        // Single volatile capture in getResource
        MethodNode getRes = findMethod(cn, "getResource", "(Lnet/minecraft/server/packs/PackType;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/server/packs/resources/IoSupplier;");
        if (countFieldReads(getRes, "cachedResources") > 1) {
            getRes.instructions.clear();
            getRes.tryCatchBlocks.clear();
            getRes.localVariables = null;
            LabelNode lOk = new LabelNode();
            LabelNode lDo = new LabelNode();
            getRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            getRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            getRes.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "packType", "Lnet/minecraft/server/packs/PackType;"));
            getRes.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lOk));
            getRes.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            getRes.instructions.add(new InsnNode(Opcodes.ARETURN));
            getRes.instructions.add(lOk);
            getRes.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "net/minecraft/server/packs/PackType", "net/minecraft/resources/Identifier"}, 0, new Object[]{}));
            getRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            getRes.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cachedResources", "Lnet/minecraft/server/packs/PackResources;"));
            getRes.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            getRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            getRes.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lDo));
            getRes.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            getRes.instructions.add(new InsnNode(Opcodes.ARETURN));
            getRes.instructions.add(lDo);
            getRes.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{cn.name, "net/minecraft/server/packs/PackType", "net/minecraft/resources/Identifier", "net/minecraft/server/packs/PackResources"}, 0, new Object[]{}));
            getRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            getRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            getRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            getRes.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/PackResources", "getResource", "(Lnet/minecraft/server/packs/PackType;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/server/packs/resources/IoSupplier;", true));
            getRes.instructions.add(new InsnNode(Opcodes.ARETURN));
            changed = true;
        }
        // Single volatile capture in close
        MethodNode closeM = findMethod(cn, "close", "()V");
        if (countFieldReads(closeM, "cachedResources") > 1) {
            closeM.instructions.clear();
            closeM.tryCatchBlocks.clear();
            closeM.localVariables = null;
            LabelNode lDone = new LabelNode();
            closeM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            closeM.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cachedResources", "Lnet/minecraft/server/packs/PackResources;"));
            closeM.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            closeM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            closeM.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            closeM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            closeM.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/PackResources", "close", "()V", true));
            closeM.instructions.add(lDone);
            closeM.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "net/minecraft/server/packs/PackResources"}, 0, new Object[]{}));
            closeM.instructions.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        }
        return changed;
    }

    private static int countFieldReads(MethodNode mn, String fieldName) {
        int c = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fieldName.equals(fi.name)) c++;
        }
        return c;
    }

    private static boolean patchMoonlightMergedProvider(ClassNode cn) {
        boolean changed = false;
        for (String fn : new String[]{"metadata", "packIcon"}) {
            FieldNode f = findField(cn, fn);
            if ((f.access & Opcodes.ACC_VOLATILE) == 0) {
                f.access |= Opcodes.ACC_VOLATILE;
                changed = true;
            }
        }
        MethodNode ctor = findMethod(cn, "<init>", null);
        if (replaceNewHashSetWithConcurrentKeySet(ctor, "providers")) changed = true;
        if (replaceNewHashSetWithConcurrentKeySet(ctor, "modNamespaces")) changed = true;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "packResourcesStack".equals(fi.name)) {
                AbstractInsnNode p1 = prevReal(fi.getPrevious());
                if (p1 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && "java/util/ArrayList".equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)) {
                    AbstractInsnNode p2 = prevReal(p1.getPrevious());
                    AbstractInsnNode p3 = p2 != null ? prevReal(p2.getPrevious()) : null;
                    if (p2 != null && p2.getOpcode() == Opcodes.DUP
                            && p3 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/ArrayList".equals(ti.desc)) {
                        ti.desc = "java/util/concurrent/CopyOnWriteArrayList";
                        mi.owner = "java/util/concurrent/CopyOnWriteArrayList";
                        changed = true;
                    }
                }
            }
        }
        return changed;
    }

    // -----------------------------------------------------------------------
    // 16. tacz: Mapping latch timeout/finally + SyncedEntityData concurrency
    // -----------------------------------------------------------------------
    private static boolean patchTaczMappingLatch(ClassNode cn) {
        boolean changed = false;
        MethodNode handle = findMethod(cn, "handle", "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V");
        for (AbstractInsnNode n = handle.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "java/util/concurrent/CountDownLatch".equals(mi.owner)
                    && "await".equals(mi.name) && "()V".equals(mi.desc)) {
                InsnList pre = new InsnList();
                pre.add(new LdcInsnNode(15L));
                pre.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/concurrent/TimeUnit", "SECONDS", "Ljava/util/concurrent/TimeUnit;"));
                handle.instructions.insertBefore(mi, pre);
                mi.desc = "(JLjava/util/concurrent/TimeUnit;)Z";
                handle.instructions.insert(mi, new InsnNode(Opcodes.POP));
                changed = true;
                break;
            }
        }
        MethodNode lam = findMethod(cn, "lambda$handle$0", "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;Ljava/util/concurrent/CountDownLatch;)V");
        if (lam.tryCatchBlocks.isEmpty()) {
            lam.instructions.clear();
            lam.localVariables = null;
            LabelNode lTry = new LabelNode();
            LabelNode lOk = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            lam.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, null));
            lam.instructions.add(lTry);
            lam.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/tacz/guns/entity/sync/core/SyncedEntityData", "instance", "()Lcom/tacz/guns/entity/sync/core/SyncedEntityData;", false));
            lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tacz/guns/entity/sync/core/SyncedEntityData", "updateMappings", "(Lcom/tacz/guns/network/message/handshake/ServerMessageSyncedEntityDataMapping;)Z", false));
            lam.instructions.add(new JumpInsnNode(Opcodes.IFNE, lOk));
            lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/network/handling/IPayloadContext", "connection", "()Lnet/minecraft/network/Connection;", true));
            lam.instructions.add(new LdcInsnNode("Connection closed - [TacZ] Received unknown synced data keys."));
            lam.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "literal", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
            lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/Connection", "disconnect", "(Lnet/minecraft/network/chat/Component;)V", false));
            lam.instructions.add(lOk);
            lam.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "net/neoforged/neoforge/network/handling/IPayloadContext", "java/util/concurrent/CountDownLatch"}, 0, new Object[]{}));
            lam.instructions.add(lEnd);
            lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/CountDownLatch", "countDown", "()V", false));
            lam.instructions.add(new InsnNode(Opcodes.RETURN));
            lam.instructions.add(lCatch);
            lam.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "net/neoforged/neoforge/network/handling/IPayloadContext", "java/util/concurrent/CountDownLatch"}, 1, new Object[]{"java/lang/Throwable"}));
            lam.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/CountDownLatch", "countDown", "()V", false));
            lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            lam.instructions.add(new InsnNode(Opcodes.ATHROW));
            changed = true;
        }
        return changed;
    }

    private static boolean patchTaczSyncedEntityData(ClassNode cn) {
        boolean changed = false;
        FieldNode fInst = findField(cn, "INSTANCE");
        if ((fInst.access & Opcodes.ACC_VOLATILE) == 0) {
            fInst.access |= Opcodes.ACC_VOLATILE;
            changed = true;
        }
        FieldNode fDirty = findField(cn, "dirty");
        if ((fDirty.access & Opcodes.ACC_VOLATILE) == 0) {
            fDirty.access |= Opcodes.ACC_VOLATILE;
            changed = true;
        }
        MethodNode upd = findMethod(cn, "updateMappings", "(Lcom/tacz/guns/network/message/handshake/ServerMessageSyncedEntityDataMapping;)Z");
        if ((upd.access & Opcodes.ACC_SYNCHRONIZED) == 0) {
            upd.access |= Opcodes.ACC_SYNCHRONIZED;
            changed = true;
        }
        // Double-checked locking in instance()
        MethodNode instM = findMethod(cn, "instance", "()Lcom/tacz/guns/entity/sync/core/SyncedEntityData;");
        boolean hasMon = false;
        for (AbstractInsnNode n = instM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.MONITORENTER) { hasMon = true; break; }
        }
        if (!hasMon) {
            instM.instructions.clear();
            instM.tryCatchBlocks.clear();
            instM.localVariables = null;
            LabelNode lRet = new LabelNode();
            LabelNode lTry = new LabelNode();
            LabelNode lInnerOk = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            instM.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, null));
            instM.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "INSTANCE", "L" + cn.name + ";"));
            instM.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
            instM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            instM.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            instM.instructions.add(new LdcInsnNode(Type.getObjectType(cn.name)));
            instM.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            instM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            instM.instructions.add(new InsnNode(Opcodes.MONITORENTER));
            instM.instructions.add(lTry);
            instM.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "INSTANCE", "L" + cn.name + ";"));
            instM.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
            instM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            instM.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lInnerOk));
            instM.instructions.add(new TypeInsnNode(Opcodes.NEW, cn.name));
            instM.instructions.add(new InsnNode(Opcodes.DUP));
            instM.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "<init>", "()V", false));
            instM.instructions.add(new InsnNode(Opcodes.DUP));
            instM.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
            instM.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "INSTANCE", "L" + cn.name + ";"));
            instM.instructions.add(lInnerOk);
            instM.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "java/lang/Object"}, 0, new Object[]{}));
            instM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            instM.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            instM.instructions.add(lEnd);
            instM.instructions.add(new JumpInsnNode(Opcodes.GOTO, lRet));
            instM.instructions.add(lCatch);
            instM.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
            instM.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            instM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            instM.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            instM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            instM.instructions.add(new InsnNode(Opcodes.ATHROW));
            instM.instructions.add(lRet);
            instM.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
            instM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            instM.instructions.add(new InsnNode(Opcodes.ARETURN));
            changed = true;
        }
        // Wrap syncedIdToKey & dirtyEntities in <init>
        MethodNode ctor = findMethod(cn, "<init>", "()V");
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "syncedIdToKey".equals(fi.name)) {
                AbstractInsnNode prev = prevReal(fi.getPrevious());
                if (!(prev instanceof MethodInsnNode mi && "synchronize".equals(mi.name))) {
                    ctor.instructions.insertBefore(fi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "it/unimi/dsi/fastutil/ints/Int2ReferenceMaps",
                        "synchronize",
                        "(Lit/unimi/dsi/fastutil/ints/Int2ReferenceMap;)Lit/unimi/dsi/fastutil/ints/Int2ReferenceMap;",
                        false
                    ));
                    changed = true;
                }
            } else if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "dirtyEntities".equals(fi.name)) {
                AbstractInsnNode prev = prevReal(fi.getPrevious());
                if (!(prev instanceof MethodInsnNode mi && "synchronizedList".equals(mi.name))) {
                    ctor.instructions.insertBefore(fi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "java/util/Collections",
                        "synchronizedList",
                        "(Ljava/util/List;)Ljava/util/List;",
                        false
                    ));
                    changed = true;
                }
            }
        }
        // Add atomic drain helper oalgo$drainDirtyEntities()
        if (!hasMethod(cn, "oalgo$drainDirtyEntities", "()Ljava/util/List;")) {
            MethodNode dr = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$drainDirtyEntities", "()Ljava/util/List;", null, null);
            LabelNode lTry = new LabelNode();
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lEnd1 = new LabelNode();
            LabelNode lEnd2 = new LabelNode();
            LabelNode lCatch = new LabelNode();
            dr.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd1, lCatch, null));
            dr.tryCatchBlocks.add(new TryCatchBlockNode(lNonEmpty, lEnd2, lCatch, null));

            dr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            dr.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "dirtyEntities", "Ljava/util/List;"));
            dr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            dr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dr.instructions.add(new InsnNode(Opcodes.MONITORENTER));
            dr.instructions.add(lTry);
            dr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            dr.instructions.add(new InsnNode(Opcodes.ICONST_0));
            dr.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "dirty", "Z"));
            dr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dr.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            dr.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
            dr.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            dr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            dr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dr.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            dr.instructions.add(lEnd1);
            dr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            dr.instructions.add(new InsnNode(Opcodes.ARETURN));

            dr.instructions.add(lNonEmpty);
            dr.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "java/util/List"}, 0, new Object[]{}));
            dr.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            dr.instructions.add(new InsnNode(Opcodes.DUP));
            dr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dr.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
            dr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            dr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dr.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
            dr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dr.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            dr.instructions.add(lEnd2);
            dr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            dr.instructions.add(new InsnNode(Opcodes.ARETURN));

            dr.instructions.add(lCatch);
            dr.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "java/util/List"}, 1, new Object[]{"java/lang/Throwable"}));
            dr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            dr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            dr.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
            dr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            dr.instructions.add(new InsnNode(Opcodes.ATHROW));
            cn.methods.add(dr);
            changed = true;
        }
        return changed;
    }

    private static boolean patchTaczSyncedEntityDataEvent(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onServerTick", "(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Post;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "oalgo$drainDirtyEntities".equals(mi.name)) return false;
        }
        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "com/tacz/guns/entity/sync/core/SyncedEntityData".equals(mi.owner)
                    && "getDirtyEntities".equals(mi.name)) {
                mi.name = "oalgo$drainDirtyEntities";
                replaced = true;
            }
        }
        if (!replaced) throw new IllegalStateException("getDirtyEntities call not found in SyncedEntityDataEvent.onServerTick");
        // Remove trailing aload_1; iconst_0; invokevirtual setDirty(Z)V (already cleared atomically inside drain)
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "com/tacz/guns/entity/sync/core/SyncedEntityData".equals(mi.owner)
                    && "setDirty".equals(mi.name)) {
                AbstractInsnNode p1 = prevReal(mi.getPrevious());
                AbstractInsnNode p2 = p1 != null ? prevReal(p1.getPrevious()) : null;
                if (p1 != null && p1.getOpcode() == Opcodes.ICONST_0 && p2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                    mn.instructions.remove(p2);
                    mn.instructions.remove(p1);
                    AbstractInsnNode prev = mi.getPrevious();
                    mn.instructions.remove(mi);
                    n = prev != null ? prev : mn.instructions.getFirst();
                }
            }
        }
        return true;
    }

    // -----------------------------------------------------------------------
    // 17. the_bumblezone: QueenRandomizerTradesSyncPacket, NonOpCommands, FishingHookMixin
    // -----------------------------------------------------------------------
    private static boolean patchBumblezoneQueenPacket(ClassNode cn) {
        MethodNode mn = findMethod(cn, "decode", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)Lcom/telepathicgrunt/the_bumblezone/packets/QueenRandomizerTradesSyncPacket;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getListOrEmpty".equals(mi.name)) return false;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/nbt/CompoundTag".equals(mi.owner)
                    && "getList".equals(mi.name) && "(Ljava/lang/String;)Ljava/util/Optional;".equals(mi.desc)) {
                AbstractInsnNode n1 = nextReal(mi.getNext());
                AbstractInsnNode n2 = n1 != null ? nextReal(n1.getNext()) : null;
                if (n1 instanceof MethodInsnNode mGet && "java/util/Optional".equals(mGet.owner) && "get".equals(mGet.name)
                        && n2 instanceof TypeInsnNode tc && tc.getOpcode() == Opcodes.CHECKCAST && "net/minecraft/nbt/ListTag".equals(tc.desc)) {
                    mi.name = "getListOrEmpty";
                    mi.desc = "(Ljava/lang/String;)Lnet/minecraft/nbt/ListTag;";
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    return true;
                }
            }
        }
        throw new IllegalStateException("CompoundTag.getList().get() not found in QueenRandomizerTradesSyncPacket$Handler.decode");
    }

    private static boolean patchBumblezoneNonOpCommands(ClassNode cn) {
        if (hasMethod(cn, "oalgo$clearServerRef", "()V")) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clearServerRef", "()V", null, null);
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "currentMinecraftServer", "Lnet/minecraft/server/MinecraftServer;"));
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "cachedSuggestion", "Ljava/util/Set;"));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return true;
    }

    private static boolean patchBumblezoneThreadExecutorStop(ClassNode cn) {
        MethodNode mn = findMethod(cn, "handleServerStoppingEvent", "(Lcom/telepathicgrunt/the_bumblezone/events/lifecycle/BzServerGoingToStopEvent;)V");
        if (callsStatic(mn, "com/telepathicgrunt/the_bumblezone/commands/NonOpCommands", "oalgo$clearServerRef", "()V")) return false;
        InsnList add = new InsnList();
        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/telepathicgrunt/the_bumblezone/commands/NonOpCommands", "oalgo$clearServerRef", "()V", false));
        return insertBeforeAllReturns(mn, add);
    }

    private static boolean patchBumblezoneFishingHookMixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "bumblezone$showSplashInSugarWater", null);
        if ("(Lnet/minecraft/world/level/material/FluidState;Ljava/lang/Object;)Lnet/minecraft/world/level/material/FluidState;".equals(mn.desc)) {
            // An earlier run of this script called FluidState.is(Fluid), which MC 26.4 does not have: every fish crashed the game.
            boolean repaired = false;
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof MethodInsnNode call && call.name.equals("is") && call.desc.equals("(Lnet/minecraft/world/level/material/Fluid;)Z")) {
                    call.desc = "(Ljava/lang/Object;)Z";
                    repaired = true;
                }
            }
            return repaired;
        }
        // Retarget @ModifyReceiver at target
        boolean retargeted = false;
        if (mn.visibleAnnotations != null) {
            for (AnnotationNode an : mn.visibleAnnotations) {
                if ("Lcom/llamalad7/mixinextras/injector/ModifyReceiver;".equals(an.desc) && an.values != null) {
                    for (int i = 0; i < an.values.size(); i += 2) {
                        if ("at".equals(an.values.get(i)) && an.values.get(i + 1) instanceof List<?> atList) {
                            for (Object o : atList) {
                                if (o instanceof AnnotationNode atAn && atAn.values != null) {
                                    for (int j = 0; j < atAn.values.size(); j += 2) {
                                        if ("target".equals(atAn.values.get(j))) {
                                            atAn.values.set(j + 1, "Lnet/minecraft/world/level/material/FluidState;is(Ljava/lang/Object;)Z");
                                            retargeted = true;
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        if (!retargeted) throw new IllegalStateException("@ModifyReceiver target not found in FishingHookMixin");
        mn.desc = "(Lnet/minecraft/world/level/material/FluidState;Ljava/lang/Object;)Lnet/minecraft/world/level/material/FluidState;";
        mn.signature = null;
        mn.localVariables = null;
        mn.parameters = null;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        LabelNode lRetOrig = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/material/Fluids", "WATER", "Lnet/minecraft/world/level/material/FlowingFluid;"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRetOrig));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/telepathicgrunt/the_bumblezone/modinit/BzFluids", "SUGAR_WATER_FLUID", "Lcom/teamresourceful/resourcefullib/common/registry/RegistryEntry;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/teamresourceful/resourcefullib/common/registry/RegistryEntry", "get", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/material/Fluid"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/material/FluidState", "is", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRetOrig));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/material/Fluids", "WATER", "Lnet/minecraft/world/level/material/FlowingFluid;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/material/FlowingFluid", "defaultFluidState", "()Lnet/minecraft/world/level/material/FluidState;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.add(lRetOrig);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "net/minecraft/world/level/material/FluidState", "java/lang/Object"}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // -----------------------------------------------------------------------
    // 18. Tinkers-Suite: NoMilkEffectMixin, LootCountMixin, LootChanceMixin,
    //                    ModifierLootingHandler, Mantle Update*PagePacket
    // -----------------------------------------------------------------------
    private static boolean patchTinkersNoMilkMixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tconstruct$preserveNoMilkEffects", null);
        if (!convertRedirectAnnotationToWrapOp(mn)) return false;
        mn.desc = "(Lnet/minecraft/world/entity/LivingEntity;" + OP_DESC + "Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/LivingEntity;)Z";
        mn.signature = null;
        mn.localVariables = null;
        mn.parameters = null;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        LabelNode lNotClient = new LabelNode();
        LabelNode lLoop1 = new LabelNode();
        LabelNode lLoop1Next = new LabelNode();
        LabelNode lAfterLoop1 = new LabelNode();
        LabelNode lLoop2 = new LabelNode();
        LabelNode lAfterLoop2 = new LabelNode();
        LabelNode lRetFalse = new LabelNode();

        Object[] base5 = new Object[]{cn.name, "net/minecraft/world/entity/LivingEntity", OP_INTERNAL, "net/minecraft/world/level/Level", "net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/LivingEntity"};
        // if (level.isClientSide()) return false;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotClient));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lNotClient);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 6, base5, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "getActiveEffects", "()Ljava/util/Collection;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));

        mn.instructions.add(lLoop1);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{
            cn.name, "net/minecraft/world/entity/LivingEntity", OP_INTERNAL, "net/minecraft/world/level/Level",
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/LivingEntity",
            "java/util/Collection", Opcodes.INTEGER, "java/util/ArrayList", "java/util/Iterator"
        }, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lAfterLoop1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/effect/MobEffectInstance"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/effect/MobEffectInstance", "getEffect", "()Lnet/minecraft/core/Holder;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "slimeknights/tconstruct/tools/modifiers/effect/NoMilkEffect"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop1Next));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/effect/MobEffectInstance"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/effect/MobEffectInstance", "<init>", "(Lnet/minecraft/world/effect/MobEffectInstance;)V", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(lLoop1Next);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{
            cn.name, "net/minecraft/world/entity/LivingEntity", OP_INTERNAL, "net/minecraft/world/level/Level",
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/LivingEntity",
            "java/util/Collection", Opcodes.INTEGER, "java/util/ArrayList", "java/util/Iterator"
        }, 0, new Object[]{}));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop1));

        mn.instructions.add(lAfterLoop1);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
            cn.name, "net/minecraft/world/entity/LivingEntity", OP_INTERNAL, "net/minecraft/world/level/Level",
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/LivingEntity",
            "java/util/Collection", Opcodes.INTEGER, "java/util/ArrayList"
        }, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRetFalse));
        // boolean removed = ((Boolean) original.call(instance)).booleanValue();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OP_INTERNAL, "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "iterator", "()Ljava/util/Iterator;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 10));

        mn.instructions.add(lLoop2);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            cn.name, "net/minecraft/world/entity/LivingEntity", OP_INTERNAL, "net/minecraft/world/level/Level",
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/LivingEntity",
            "java/util/Collection", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER, "java/util/Iterator"
        }, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lAfterLoop2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/effect/MobEffectInstance"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 11));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "addEffect", "(Lnet/minecraft/world/effect/MobEffectInstance;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop2));

        mn.instructions.add(lAfterLoop2);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{
            cn.name, "net/minecraft/world/entity/LivingEntity", OP_INTERNAL, "net/minecraft/world/level/Level",
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/LivingEntity",
            "java/util/Collection", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER
        }, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lRetFalse);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 6, base5, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    private static boolean patchTinkersModifierLootingHandler(ClassNode cn) {
        boolean changed = false;
        // oalgo$getLootingQueryEntity(LootContext, ContextKey, Holder, Object orig) -> Object
        if (!hasMethod(cn, "oalgo$getLootingQueryEntity", "(Lnet/minecraft/world/level/storage/loot/LootContext;Lnet/minecraft/util/context/ContextKey;Lnet/minecraft/core/Holder;Ljava/lang/Object;)Ljava/lang/Object;")) {
            MethodNode m = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "oalgo$getLootingQueryEntity",
                "(Lnet/minecraft/world/level/storage/loot/LootContext;Lnet/minecraft/util/context/ContextKey;Lnet/minecraft/core/Holder;Ljava/lang/Object;)Ljava/lang/Object;",
                null,
                null
            );
            LabelNode lRetOrig = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRetOrig));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/storage/loot/parameters/LootContextParams", "ATTACKING_ENTITY", "Lnet/minecraft/util/context/ContextKey;"));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRetOrig));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/enchantment/Enchantments", "LOOTING", "Lnet/minecraft/resources/ResourceKey;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "is", "(Lnet/minecraft/resources/ResourceKey;)Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRetOrig));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/storage/loot/parameters/LootContextParams", "DAMAGE_SOURCE", "Lnet/minecraft/util/context/ContextKey;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/storage/loot/LootContext", "getOptional", "(Lnet/minecraft/util/context/ContextKey;)Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/damagesource/DamageSource"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/storage/loot/parameters/LootContextParams", "THIS_ENTITY", "Lnet/minecraft/util/context/ContextKey;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/storage/loot/LootContext", "getOptional", "(Lnet/minecraft/util/context/ContextKey;)Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetOrig));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "slimeknights/tconstruct/common/TinkerDamageTypes", "BLEEDING", "Lnet/minecraft/resources/ResourceKey;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/damagesource/DamageSource", "is", "(Lnet/minecraft/resources/ResourceKey;)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRetOrig));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRetOrig));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lRetOrig);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"net/minecraft/world/level/storage/loot/LootContext", "net/minecraft/util/context/ContextKey", "net/minecraft/core/Holder", "java/lang/Object"}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
            changed = true;
        }
        // oalgo$getEnchantmentLooting(Holder, LivingEntity, LootContext, Operation<Integer>) -> int
        if (!hasMethod(cn, "oalgo$getEnchantmentLooting", "(Lnet/minecraft/core/Holder;Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/level/storage/loot/LootContext;" + OP_DESC + ")I")) {
            MethodNode orig = findMethod(cn, "getEnchantmentLooting", "(Lnet/minecraft/core/Holder;Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/level/storage/loot/LootContext;)I");
            MethodNode m = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "oalgo$getEnchantmentLooting",
                "(Lnet/minecraft/core/Holder;Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/level/storage/loot/LootContext;" + OP_DESC + ")I",
                null,
                null
            );
            // Clone orig, shifting local vars >= 3 by +1 so param 3 is Operation
            Map<LabelNode, LabelNode> lm = new HashMap<>();
            for (AbstractInsnNode n = orig.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LabelNode ln) lm.put(ln, new LabelNode());
            }
            for (AbstractInsnNode n = orig.instructions.getFirst(); n != null; n = n.getNext()) {
                m.instructions.add(n.clone(lm));
            }
            // Shift locals >= 3 in instructions & frames (convert frames to F_FULL by walking)
            // Note: orig uses standard javac F_APPEND/F_SAME frames; easier & 100% exact to emit explicit clean method directly!
            m.instructions.clear();
            LabelNode lNormal = new LabelNode();
            LabelNode lRetBase = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lAfterLoop = new LabelNode();

            Object[] locals6 = new Object[]{
                "net/minecraft/core/Holder", "net/minecraft/world/entity/LivingEntity",
                "net/minecraft/world/level/storage/loot/LootContext", OP_INTERNAL,
                "net/minecraft/world/entity/Entity", "net/minecraft/world/entity/Entity",
                "net/minecraft/world/damagesource/DamageSource"
            };
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/storage/loot/parameters/LootContextParams", "ATTACKING_ENTITY", "Lnet/minecraft/util/context/ContextKey;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/storage/loot/LootContext", "getOptional", "(Lnet/minecraft/util/context/ContextKey;)Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/storage/loot/parameters/LootContextParams", "THIS_ENTITY", "Lnet/minecraft/util/context/ContextKey;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/storage/loot/LootContext", "getOptional", "(Lnet/minecraft/util/context/ContextKey;)Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));

            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/storage/loot/parameters/LootContextParams", "DAMAGE_SOURCE", "Lnet/minecraft/util/context/ContextKey;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/storage/loot/LootContext", "getOptional", "(Lnet/minecraft/util/context/ContextKey;)Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/damagesource/DamageSource"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));

            // Bleeding branch
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/enchantment/Enchantments", "LOOTING", "Lnet/minecraft/resources/ResourceKey;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "is", "(Lnet/minecraft/resources/ResourceKey;)Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNormal));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNormal));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNormal));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "slimeknights/tconstruct/common/TinkerDamageTypes", "BLEEDING", "Lnet/minecraft/resources/ResourceKey;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/damagesource/DamageSource", "is", "(Lnet/minecraft/resources/ResourceKey;)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNormal));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNormal));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getLooting", "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/damagesource/DamageSource;I)I", false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));

            // Normal branch: int level = ((Integer) original.call(enchantment, entity)).intValue();
            m.instructions.add(lNormal);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 7, locals6, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new InsnNode(Opcodes.ICONST_2));
            m.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new InsnNode(Opcodes.AASTORE));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.AASTORE));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OP_INTERNAL, "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));

            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/enchantment/Enchantments", "LOOTING", "Lnet/minecraft/resources/ResourceKey;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "is", "(Lnet/minecraft/resources/ResourceKey;)Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRetBase));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRetBase));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetBase));

            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 9));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/enchantment/Enchantment"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/enchantment/Enchantment", "getSlotItems", "(Lnet/minecraft/world/entity/LivingEntity;)Ljava/util/Map;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 10));

            m.instructions.add(lLoop);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
                "net/minecraft/core/Holder", "net/minecraft/world/entity/LivingEntity",
                "net/minecraft/world/level/storage/loot/LootContext", OP_INTERNAL,
                "net/minecraft/world/entity/Entity", "net/minecraft/world/entity/Entity",
                "net/minecraft/world/damagesource/DamageSource", Opcodes.INTEGER,
                "net/minecraft/world/entity/LivingEntity", Opcodes.INTEGER, "java/util/Iterator"
            }, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lAfterLoop));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 11));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getEnchantments", "()Lnet/minecraft/world/item/enchantment/ItemEnchantments;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/enchantment/ItemEnchantments", "getLevel", "(Lnet/minecraft/core/Holder;)I", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 9));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            m.instructions.add(lAfterLoop);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{
                "net/minecraft/core/Holder", "net/minecraft/world/entity/LivingEntity",
                "net/minecraft/world/level/storage/loot/LootContext", OP_INTERNAL,
                "net/minecraft/world/entity/Entity", "net/minecraft/world/entity/Entity",
                "net/minecraft/world/damagesource/DamageSource", Opcodes.INTEGER,
                "net/minecraft/world/entity/LivingEntity", Opcodes.INTEGER
            }, 0, new Object[]{}));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getLooting", "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/damagesource/DamageSource;I)I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
            m.instructions.add(new InsnNode(Opcodes.IADD));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
            m.instructions.add(new InsnNode(Opcodes.ISUB));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));

            m.instructions.add(lRetBase);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
                "net/minecraft/core/Holder", "net/minecraft/world/entity/LivingEntity",
                "net/minecraft/world/level/storage/loot/LootContext", OP_INTERNAL,
                "net/minecraft/world/entity/Entity", "net/minecraft/world/entity/Entity",
                "net/minecraft/world/damagesource/DamageSource", Opcodes.INTEGER
            }, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
            changed = true;
        }
        return changed;
    }

    private static boolean patchTinkersLootMixin(ClassNode cn, boolean isLootCount) {
        boolean changed = false;
        MethodNode mQuery = findMethod(cn, "tconstruct$queryEntity", null);
        if (convertRedirectAnnotationToWrapOp(mQuery)) {
            mQuery.desc = "(Lnet/minecraft/world/level/storage/loot/LootContext;Lnet/minecraft/util/context/ContextKey;" + OP_DESC + ")Ljava/lang/Object;";
            mQuery.signature = null;
            mQuery.localVariables = null;
            mQuery.parameters = null;
            mQuery.instructions.clear();
            mQuery.tryCatchBlocks.clear();
            mQuery.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mQuery.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mQuery.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mQuery.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "enchantment", "Lnet/minecraft/core/Holder;"));
            mQuery.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mQuery.instructions.add(new InsnNode(Opcodes.ICONST_2));
            mQuery.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            mQuery.instructions.add(new InsnNode(Opcodes.DUP));
            mQuery.instructions.add(new InsnNode(Opcodes.ICONST_0));
            mQuery.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mQuery.instructions.add(new InsnNode(Opcodes.AASTORE));
            mQuery.instructions.add(new InsnNode(Opcodes.DUP));
            mQuery.instructions.add(new InsnNode(Opcodes.ICONST_1));
            mQuery.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mQuery.instructions.add(new InsnNode(Opcodes.AASTORE));
            mQuery.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OP_INTERNAL, "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
            mQuery.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "slimeknights/tconstruct/library/tools/helper/ModifierLootingHandler", "oalgo$getLootingQueryEntity", "(Lnet/minecraft/world/level/storage/loot/LootContext;Lnet/minecraft/util/context/ContextKey;Lnet/minecraft/core/Holder;Ljava/lang/Object;)Ljava/lang/Object;", false));
            mQuery.instructions.add(new InsnNode(Opcodes.ARETURN));
            changed = true;
        }
        MethodNode mLoot = findMethod(cn, "tconstruct$looting", null);
        if (convertRedirectAnnotationToWrapOp(mLoot)) {
            if (isLootCount) {
                mLoot.desc = "(Lnet/minecraft/core/Holder;Lnet/minecraft/world/entity/LivingEntity;" + OP_DESC + "Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/storage/loot/LootContext;)I";
            } else {
                mLoot.desc = "(Lnet/minecraft/core/Holder;Lnet/minecraft/world/entity/LivingEntity;" + OP_DESC + "Lnet/minecraft/world/level/storage/loot/LootContext;)I";
            }
            mLoot.signature = null;
            mLoot.localVariables = null;
            mLoot.parameters = null;
            mLoot.instructions.clear();
            mLoot.tryCatchBlocks.clear();
            mLoot.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mLoot.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mLoot.instructions.add(new VarInsnNode(Opcodes.ALOAD, isLootCount ? 5 : 4));
            mLoot.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mLoot.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "slimeknights/tconstruct/library/tools/helper/ModifierLootingHandler", "oalgo$getEnchantmentLooting", "(Lnet/minecraft/core/Holder;Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/level/storage/loot/LootContext;" + OP_DESC + ")I", false));
            mLoot.instructions.add(new InsnNode(Opcodes.IRETURN));
            changed = true;
        }
        return changed;
    }

    // -----------------------------------------------------------------------
    // 20. Worldgen-Suite: SLO JigsawPlacementPlacerMixin @Redirect -> @WrapOperation
    // -----------------------------------------------------------------------
    private static boolean patchSloJigsawPlacerMixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "structureLayoutOptimizer$removeDuplicateTemplatePoolElementLists", null);
        if (!convertRedirectAnnotationToWrapOp(mn)) return false;
        mn.desc = "(Lnet/minecraft/world/level/levelgen/structure/pools/StructureTemplatePool;Lnet/minecraft/util/RandomSource;" + OP_DESC + ")Ljava/util/List;";
        mn.signature = null;
        mn.localVariables = null;
        mn.parameters = null;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();

        LabelNode lDedup = new LabelNode();
        LabelNode lIter1 = new LabelNode();
        LabelNode lAfterIter1 = new LabelNode();
        LabelNode lLoop2 = new LabelNode();
        LabelNode lAfterLoop2 = new LabelNode();

        Object[] base4 = new Object[]{cn.name, "net/minecraft/world/level/levelgen/structure/pools/StructureTemplatePool", "net/minecraft/util/RandomSource", OP_INTERNAL};

        // if (!SloConfig.deduplicateShuffledTemplatePoolElementList) return (List) original.call(pool, random);
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "telepathicgrunt/structure_layout_optimizer/SloConfig", "deduplicateShuffledTemplatePoolElementList", "Z"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDedup));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_2));
        mn.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OP_INTERNAL, "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lDedup);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, base4, 0, new Object[]{}));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashSet"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "telepathicgrunt/structure_layout_optimizer/mixins/StructureTemplatePoolAccessor"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "telepathicgrunt/structure_layout_optimizer/mixins/StructureTemplatePoolAccessor", "getRawTemplates", "()Ljava/util/List;", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashSet", "<init>", "(I)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // ((List) original.call(pool, random)).iterator()
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_2));
        mn.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OP_INTERNAL, "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));

        mn.instructions.add(lIter1);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            cn.name, "net/minecraft/world/level/levelgen/structure/pools/StructureTemplatePool",
            "net/minecraft/util/RandomSource", OP_INTERNAL, "java/util/LinkedHashSet", "java/util/Iterator"
        }, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lAfterIter1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/levelgen/structure/pools/StructurePoolElement"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashSet", "add", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lIter1));

        mn.instructions.add(lAfterIter1);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            cn.name, "net/minecraft/world/level/levelgen/structure/pools/StructureTemplatePool",
            "net/minecraft/util/RandomSource", OP_INTERNAL, "java/util/LinkedHashSet"
        }, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashSet", "size", "()I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));

        mn.instructions.add(lLoop2);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            cn.name, "net/minecraft/world/level/levelgen/structure/pools/StructureTemplatePool",
            "net/minecraft/util/RandomSource", OP_INTERNAL, "java/util/LinkedHashSet",
            Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER
        }, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfterLoop2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashSet", "removeFirst", "()Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/levelgen/structure/pools/StructurePoolElement"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new IincInsnNode(7, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop2));

        mn.instructions.add(lAfterLoop2);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
            cn.name, "net/minecraft/world/level/levelgen/structure/pools/StructureTemplatePool",
            "net/minecraft/util/RandomSource", OP_INTERNAL, "java/util/LinkedHashSet",
            Opcodes.INTEGER, "java/util/ArrayList"
        }, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // -----------------------------------------------------------------------
    // 21. Yungs-Suite: IncreaseStructureWeightLimitMixinNeoForge
    // -----------------------------------------------------------------------
    private static boolean patchYungsWeightLimitMixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "yungsapi_increaseWeightLimit", null);
        boolean changed = false;
        boolean foundTarget = false;
        if (mn.visibleAnnotations != null) {
            for (AnnotationNode an : mn.visibleAnnotations) {
                if (WRAP_OP_DESC.equals(an.desc) && an.values != null) {
                    for (int i = 0; i < an.values.size(); i += 2) {
                        if ("method".equals(an.values.get(i)) && an.values.get(i + 1) instanceof List<?> rawList) {
                            @SuppressWarnings("unchecked")
                            List<Object> list = (List<Object>) rawList;
                            for (int j = 0; j < list.size(); j++) {
                                if ("lambda$static$1".equals(list.get(j))) {
                                    list.set(j, "lambda$static$0");
                                    changed = true;
                                    foundTarget = true;
                                } else if ("lambda$static$0".equals(list.get(j))) {
                                    foundTarget = true;
                                }
                            }
                        }
                    }
                }
            }
        }
        if (!foundTarget) throw new IllegalStateException("lambda$static$* not found in IncreaseStructureWeightLimitMixinNeoForge");
        return changed;
    }

    // -----------------------------------------------------------------------
    // Dispatcher
    // -----------------------------------------------------------------------
    public static void main(String[] args) throws Exception {
        // Usage: W2Opt4NzPatcher <manifest_tsv> <apply|check>
        // Manifest rows: action<TAB>inClassPath<TAB>outClassPath<TAB>extraOutPath
        Path manifest = Path.of(args[0]);
        boolean apply = "apply".equals(args[1]);
        List<String> lines = Files.readAllLines(manifest);
        for (String line : lines) {
            if (line.isBlank()) continue;
            String[] parts = line.split("\t", -1);
            String action = parts[0];
            Path inPath = Path.of(parts[1]);
            Path outPath = Path.of(parts[2]);
            String extraOut = parts.length > 3 ? parts[3] : "";
            byte[] raw = Files.readAllBytes(inPath);
            ClassNode cn = readClass(raw);
            boolean changed = false;
            byte[] extraBytes = null;

            switch (action) {
                case "nourished_deficiency" -> changed = patchNourishedDeficiency(cn);
                case "ntgl_s2c_inv" -> changed = patchNtglS2CInventory(cn);
                case "ntgl_weapon_tooltips" -> changed = patchDecimalFormatThreadLocal(cn, "ATTRIBUTE_MODIFIER_FORMAT", "oalgo$FMT_TL", "oalgo$fmt", "#.##", true);
                case "ntgl_shooting_clear" -> changed = patchNtglClearHelper(cn, "SHOOTING_TRACKERS", "Ljava/util/Map;", false, "instance");
                case "ntgl_reload_clear" -> changed = patchNtglClearHelper(cn, "RELOAD_DATA", "Ljava/util/HashMap;", true, null);
                case "ntgl_recoil_clear" -> changed = patchNtglClearHelper(cn, "weaponData", "Ljava/util/Map;", false, "instance");
                case "ntgl_aiming_logout" -> changed = patchNtglAimingLogout(cn);
                case "occultism_msg_stacks" -> changed = patchOccultismMessageUpdateStacks(cn);
                case "occultism_third_eye" -> changed = patchOccultismThirdEye(cn);
                case "occultism_logout" -> changed = patchOccultismLogout(cn);
                case "opac_server_stopped" -> changed = patchOpacServerStopped(cn);
                case "oritech_server_stopped" -> changed = patchOritechServerStopped(cn);
                case "pnc_amadrone" -> changed = patchPncAmadrone(cn);
                case "pnc_amadron_offer" -> changed = patchPncAmadronOffer(cn);
                case "pointblank_mixin" -> changed = patchPointBlankMixin(cn);
                case "pbees_amber" -> changed = patchProductiveBeesAmber(cn);
                case "pbees_logout" -> changed = patchProductiveBeesLogout(cn);
                case "qol_statepos" -> {
                    if (!callsStatic(findMethod(cn, "getItemList", "(Ljava/util/ArrayList;)Ljava/util/Map;"),
                            "com/direwolf20/buildinggadgets2/util/datatypes/StatePos$OalgoClient",
                            "getItemList", "(Ljava/util/ArrayList;)Ljava/util/Map;")) {
                        extraBytes = buildStatePosOalgoClient(cn);
                        changed = patchStatePosDelegate(cn);
                    }
                }
                case "qol_wands_reset" -> changed = patchWandsResetOnLevelChange(cn);
                case "qol_emf_loot" -> changed = patchEasyMobFarmLootManager(cn);
                case "qol_emf_server_stop" -> changed = patchEasyMobFarmServerStopped(cn);
                case "qol_emf_renderer" -> changed = patchEasyMobFarmRendererManager(cn);
                case "qol_emf_client_logout" -> changed = patchEasyMobFarmClientLogout(cn);
                case "qol_carry_helper" -> changed = patchCarryRenderHelper(cn);
                case "qol_carry_logout" -> changed = patchCarryOnClientLogout(cn);
                case "quark_ender_watcher" -> changed = patchQuarkEnderWatcher(cn);
                case "quark_biolith_placement" -> changed = patchBiolithDimensionBiomePlacement(cn);
                case "quark_biolith_sorter" -> changed = patchBiolithFeatureSorter(cn);
                case "quark_feeding_trough" -> changed = patchQuarkFeedingTrough(cn);
                case "quark_biolith_stop" -> changed = patchQuarkBiolithInitStop(cn);
                case "quark_emote_handler" -> changed = patchQuarkEmoteHandler(cn);
                case "quark_client_logout" -> changed = patchQuarkClientLogout(cn);
                case "optional_itemstack_codec" -> changed = patchItemStackStreamCodec(cn);
                case "toms_server_events" -> changed = patchTomsStorageServerEvents(cn);
                case "sfm_facade_data" -> changed = patchSfmFacadeData(cn);
                case "ml_wood_type" -> changed = patchMoonlightWoodTypeRegistry(cn);
                case "ml_in_memory_pack" -> changed = patchMoonlightInMemoryPack(cn);
                case "ml_abstract_cached" -> changed = patchMoonlightAbstractCached(cn);
                case "ml_merged_provider" -> changed = patchMoonlightMergedProvider(cn);
                case "supp_present_utf" -> changed = patchWriteUtfCalls(cn, findMethod(cn, "write", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)V"), new int[]{64, 512});
                case "supp_textholder_utf" -> changed = patchWriteUtfCalls(cn, findMethod(cn, "write", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)V"), new int[]{384});
                case "tacz_mapping_latch" -> changed = patchTaczMappingLatch(cn);
                case "tacz_synced_data" -> changed = patchTaczSyncedEntityData(cn);
                case "tacz_synced_event" -> changed = patchTaczSyncedEntityDataEvent(cn);
                case "bz_queen_packet" -> changed = patchBumblezoneQueenPacket(cn);
                case "bz_nonop_cmds" -> changed = patchBumblezoneNonOpCommands(cn);
                case "bz_thread_exec_stop" -> changed = patchBumblezoneThreadExecutorStop(cn);
                case "bz_fishing_mixin" -> changed = patchBumblezoneFishingHookMixin(cn);
                case "tinkers_no_milk" -> changed = patchTinkersNoMilkMixin(cn);
                case "tinkers_looting_handler" -> changed = patchTinkersModifierLootingHandler(cn);
                case "tinkers_loot_count" -> changed = patchTinkersLootMixin(cn, true);
                case "tinkers_loot_chance" -> changed = patchTinkersLootMixin(cn, false);
                case "tinkers_page_utf" -> changed = patchWriteUtfCalls(cn, findMethod(cn, "encode", "(Lnet/minecraft/network/FriendlyByteBuf;)V"), new int[]{100});
                case "ti_fs_number_utils" -> {
                    boolean c1 = patchDecimalFormatThreadLocal(cn, "formatterWithUnits", "oalgo$UNITS_TL", "oalgo$unitsFmt", "####0.#", false);
                    boolean c2 = patchDecimalFormatThreadLocal(cn, "blankFormatter", "oalgo$BLANK_TL", "oalgo$blankFmt", null, false);
                    changed = c1 || c2;
                }
                case "ti_if_number_utils" -> changed = patchDecimalFormatThreadLocal(cn, "formatterWithUnits", "oalgo$UNITS_TL", "oalgo$unitsFmt", "####0.#", false);
                case "wg_slo_mixin" -> changed = patchSloJigsawPlacerMixin(cn);
                case "yungs_weight_mixin" -> changed = patchYungsWeightLimitMixin(cn);
                default -> throw new IllegalArgumentException("Unknown action: " + action);
            }

            if (changed) {
                byte[] patched = writeAndCheck(cn, "qol_statepos".equals(action) ? null : raw);
                if (apply) {
                    Files.write(outPath, patched);
                    if (extraBytes != null && !extraOut.isEmpty()) {
                        Files.write(Path.of(extraOut), extraBytes);
                    }
                }
                System.out.println("CHANGED\t" + action + "\t" + inPath.getFileName());
            } else {
                System.out.println("CLEAN\t" + action + "\t" + inPath.getFileName());
            }
        }
    }
}
"""

# Mapping: jar_name -> list of (action, class_entry, extra_new_class_entry_or_None)
CLASS_SPECS: dict[str, list[tuple[str, str, str | None]]] = {
    "Nourished-Suite-26.4.jar": [
        ("nourished_deficiency", "dev/maire/nourished/core/deficiency/DeficiencyTracker.class", None),
    ],
    "ntgl-26.4-3.1.8.jar": [
        ("ntgl_s2c_inv", "com/nukateam/ntgl/common/network/message/chassis/S2CInventoryPacket.class", None),
        ("ntgl_weapon_tooltips", "com/nukateam/ntgl/common/util/util/WeaponItemTooltips.class", None),
        ("ntgl_shooting_clear", "com/nukateam/ntgl/client/util/handler/ClientShootingHandler.class", None),
        ("ntgl_reload_clear", "com/nukateam/ntgl/client/util/handler/ClientReloadHandler.class", None),
        ("ntgl_recoil_clear", "com/nukateam/ntgl/client/util/handler/RecoilHandler.class", None),
        ("ntgl_aiming_logout", "com/nukateam/ntgl/client/util/handler/AimingHandler.class", None),
    ],
    "Occultism-Suite-26.4.jar": [
        ("occultism_msg_stacks", "com/klikli_dev/occultism/network/messages/MessageUpdateStacks.class", None),
        ("occultism_third_eye", "com/klikli_dev/occultism/client/render/ThirdEyeEffectRenderer.class", None),
        ("occultism_logout", "com/klikli_dev/occultism/crafting/recipe/OccultismRecipeManagerClient.class", None),
    ],
    "open-parties-and-claims-neoforge-26.4-0.34.1.jar": [
        ("opac_server_stopped", "xaero/pac/common/event/CommonEventsNeoForge.class", None),
    ],
    "oritech-2.0.0-exp18.jar": [
        ("oritech_server_stopped", "rearth/oritech/Oritech.class", None),
    ],
    "pneumaticcraft-repressurized-8.2.25+mc26.4.jar": [
        ("pnc_amadrone", "me/desht/pneumaticcraft/common/entity/drone/AmadroneEntity.class", None),
        ("pnc_amadron_offer", "me/desht/pneumaticcraft/common/recipes/amadron/AmadronPlayerOffer.class", None),
    ],
    "pointblank-neoforge-26.4-2.2.0.jar": [
        ("pointblank_mixin", "com/vicmatskiv/pointblank/mixin/MinecraftDualSwapMixin.class", None),
    ],
    "productivebees-26.4-13.13.0.jar": [
        ("pbees_amber", "cy/jdkdigital/productivebees/common/block/entity/AmberBlockEntity.class", None),
        ("pbees_logout", "cy/jdkdigital/productivebees/event/ClientModEventHandler.class", None),
    ],
    "QoL-Bundle-26.4.jar": [
        (
            "qol_statepos",
            "com/direwolf20/buildinggadgets2/util/datatypes/StatePos.class",
            "com/direwolf20/buildinggadgets2/util/datatypes/StatePos$OalgoClient.class",
        ),
        ("qol_wands_reset", "net/nicguzzo/wands/client/render/ClientRender.class", None),
        ("qol_emf_loot", "de/markusbordihn/easymobfarm/loot/LootManager.class", None),
        ("qol_emf_server_stop", "de/markusbordihn/easymobfarm/server/ServerEventHandler.class", None),
        ("qol_emf_renderer", "de/markusbordihn/easymobfarm/client/renderer/manager/RendererManager.class", None),
        ("qol_emf_client_logout", "de/markusbordihn/easymobfarm/client/ClientEventHandler.class", None),
        ("qol_carry_helper", "tschipp/carryon/client/render/CarryRenderHelper.class", None),
        ("qol_carry_logout", "tschipp/carryon/events/ClientEvents.class", None),
    ],
    "Quark-Suite-26.4.jar": [
        ("quark_ender_watcher", "org/violetmoon/quark/content/automation/block/be/EnderWatcherBlockEntity.class", None),
        ("quark_biolith_placement", "com/terraformersmc/biolith/impl/biome/DimensionBiomePlacement.class", None),
        ("quark_biolith_sorter", "com/terraformersmc/biolith/impl/mixin/MixinFeatureSorter.class", None),
        ("quark_feeding_trough", "org/violetmoon/quark/content/automation/module/FeedingTroughModule.class", None),
        ("quark_biolith_stop", "com/terraformersmc/biolith/impl/BiolithInit.class", None),
        ("quark_emote_handler", "org/violetmoon/quark/content/tweaks/client/emote/EmoteHandler.class", None),
        ("quark_client_logout", "org/violetmoon/quark/content/client/tooltip/EnchantedBookTooltips$LevelLifecycle.class", None),
    ],
    "RefinedStorage-Suite-26.4.jar": [
        ("optional_itemstack_codec", "com/refinedmods/refinedstorage/common/support/packet/c2s/FilterSlotChangePacket.class", None),
    ],
    "Sophisticated-Suite-26.4.jar": [
        ("optional_itemstack_codec", "net/p3pp3rf1y/sophisticatedcore/compat/recipeviewers/common/SetGhostSlotPayload.class", None),
        ("optional_itemstack_codec", "net/p3pp3rf1y/sophisticatedcore/compat/recipeviewers/common/SetMemorySlotPayload.class", None),
    ],
    "Storage-Addons-Suite-26.4.jar": [
        ("toms_server_events", "com/tom/storagemod/ServerEvents.class", None),
        ("optional_itemstack_codec", "me/desht/modularrouters/network/messages/FilterUpdateMessage.class", None),
        ("optional_itemstack_codec", "me/desht/modularrouters/network/messages/GuiSyncMessage.class", None),
        ("optional_itemstack_codec", "me/desht/modularrouters/network/messages/ModuleFilterMessage.class", None),
    ],
    "Super Factory Manager (SFM)-MC26.4-4.34.0.jar": [
        ("sfm_facade_data", "ca/teamdman/sfm/common/facade/FacadeData.class", None),
    ],
    "Supplementaries-Suite-26.4.jar": [
        ("ml_wood_type", "net/mehvahdjukaar/moonlight/api/set/wood/WoodTypeRegistry.class", None),
        ("ml_in_memory_pack", "net/mehvahdjukaar/moonlight/api/resources/pack/InMemoryPackResources.class", None),
        ("ml_abstract_cached", "net/mehvahdjukaar/moonlight/api/resources/pack/AbstractCachedEditableResources.class", None),
        ("ml_merged_provider", "net/mehvahdjukaar/moonlight/core/pack/MergedDynamicClientResourcesProvider.class", None),
        ("supp_present_utf", "net/mehvahdjukaar/supplementaries/common/network/ServerBoundSetPresentPacket.class", None),
        ("supp_textholder_utf", "net/mehvahdjukaar/supplementaries/common/network/ServerBoundSetTextHolderPacket.class", None),
    ],
    "tacz-neoforge-26.4-1.2.0-hotfix2.jar": [
        ("tacz_mapping_latch", "com/tacz/guns/network/message/handshake/ServerMessageSyncedEntityDataMapping.class", None),
        ("tacz_synced_data", "com/tacz/guns/entity/sync/core/SyncedEntityData.class", None),
        ("tacz_synced_event", "com/tacz/guns/event/SyncedEntityDataEvent.class", None),
        ("optional_itemstack_codec", "com/tacz/guns/network/message/ServerMessageLevelUp.class", None),
        ("optional_itemstack_codec", "com/tacz/guns/network/message/event/ServerMessageGunFire.class", None),
        ("optional_itemstack_codec", "com/tacz/guns/network/message/event/ServerMessageGunFireSelect.class", None),
        ("optional_itemstack_codec", "com/tacz/guns/network/message/event/ServerMessageGunMelee.class", None),
        ("optional_itemstack_codec", "com/tacz/guns/network/message/event/ServerMessageGunReload.class", None),
        ("optional_itemstack_codec", "com/tacz/guns/network/message/event/ServerMessageGunShoot.class", None),
    ],
    "the_bumblezone-26.4.jar": [
        ("bz_queen_packet", "com/telepathicgrunt/the_bumblezone/packets/QueenRandomizerTradesSyncPacket$Handler.class", None),
        ("bz_nonop_cmds", "com/telepathicgrunt/the_bumblezone/commands/NonOpCommands.class", None),
        ("bz_thread_exec_stop", "com/telepathicgrunt/the_bumblezone/utils/ThreadExecutor.class", None),
        ("bz_fishing_mixin", "com/telepathicgrunt/the_bumblezone/mixin/entities/FishingHookMixin.class", None),
    ],
    "Tinkers-Suite-26.4.jar": [
        ("tinkers_no_milk", "slimeknights/tconstruct/mixin/NoMilkEffectMixin.class", None),
        ("tinkers_looting_handler", "slimeknights/tconstruct/library/tools/helper/ModifierLootingHandler.class", None),
        ("tinkers_loot_count", "slimeknights/tconstruct/mixin/LootCountMixin.class", None),
        ("tinkers_loot_chance", "slimeknights/tconstruct/mixin/LootChanceMixin.class", None),
        ("tinkers_page_utf", "slimeknights/mantle/network/packet/UpdateHeldPagePacket.class", None),
        ("tinkers_page_utf", "slimeknights/mantle/network/packet/UpdateInventoryPagePacket.class", None),
        ("tinkers_page_utf", "slimeknights/mantle/network/packet/UpdateLecternPagePacket.class", None),
    ],
    "Titanium-Suite-26.4.jar": [
        ("ti_fs_number_utils", "com/buuz135/functionalstorage/util/NumberUtils.class", None),
        ("ti_if_number_utils", "com/buuz135/industrial/utils/NumberUtils.class", None),
    ],
    "Worldgen-Suite-26.4.jar": [
        ("wg_slo_mixin", "telepathicgrunt/structure_layout_optimizer/mixins/JigsawPlacementPlacerMixin.class", None),
    ],
    "Yungs-Suite-26.4.jar": [
        ("yungs_weight_mixin", "com/yungnickyoung/minecraft/yungsapi/mixin/IncreaseStructureWeightLimitMixinNeoForge.class", None),
    ],
}


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".w2opt4tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name) or name in seen:
                    continue
                seen.add(name)
                data = replacements.get(name)
                if data is None:
                    data = zin.read(name)
                if name.startswith("META-INF/jarjar/") or info.is_dir():
                    out_zi = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_zi.compress_type = zipfile.ZIP_STORED
                    out_zi.external_attr = info.external_attr
                    out_zi.create_system = info.create_system
                    out_zi.comment = info.comment
                    write_zip_entry(zout, out_zi, data)
                else:
                    write_zip_entry(zout, info, data)
            for name in sorted(additions.keys()):
                if name in seen:
                    continue
                seen.add(name)
                out_zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_DT)
                out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, additions[name])
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def resolve_targets(target: Path) -> list[tuple[str, Path]]:
    if target.is_file():
        name = target.name
        if name not in CLASS_SPECS:
            raise ValueError(f"Unsupported JAR for OPT-4 N-Z patcher: {name}")
        return [(name, target)]
    if target.is_dir():
        found: list[tuple[str, Path]] = []
        missing: list[str] = []
        for name in TARGET_JARS:
            p = target / name
            if p.is_file():
                found.append((name, p))
            else:
                missing.append(name)
        if missing:
            raise FileNotFoundError(f"Missing target JAR(s) in {target}: {', '.join(missing)}")
        return found
    raise FileNotFoundError(f"Target path not found: {target}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if all targets are up-to-date, 1 if pending")
    mode.add_argument("--apply", action="store_true", help="Apply all pending bytecode and resource patches")
    parser.add_argument("target", help="Path to mods directory or a single supported N-Z JAR")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 JARs")
    args = parser.parse_args()

    try:
        targets = resolve_targets(Path(args.target))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    javac_bin, java_bin = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    with tempfile.TemporaryDirectory(prefix="w2_opt4_nz_") as td:
        tmp = Path(td)
        java_src = tmp / "W2Opt4NzPatcher.java"
        java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
        subprocess.run([javac_bin, "--release", "21", "-cp", asm_cp, str(java_src)], check=True)
        cp = f"{tmp}{';' if sys.platform == 'win32' else ':'}{asm_cp}"

        # Stage all input class files in a single batched JVM pass
        manifest_rows: list[str] = []
        # Map index -> (jar_name, class_entry, out_path, extra_entry, extra_out_path)
        job_meta: list[tuple[str, str, Path, str | None, Path | None]] = []
        res_patches_by_jar: dict[str, dict[str, bytes]] = {}
        jar_paths = dict(targets)

        idx = 0
        for jar_name, jar_path in targets:
            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                for action, cls_entry, extra_entry in CLASS_SPECS[jar_name]:
                    if cls_entry not in names:
                        print(f"ERROR: Missing class {cls_entry} in {jar_name}", file=sys.stderr)
                        return 2
                    in_p = tmp / f"c{idx}.in.class"
                    out_p = tmp / f"c{idx}.out.class"
                    extra_p = tmp / f"c{idx}.extra.class" if extra_entry else None
                    in_p.write_bytes(zf.read(cls_entry))
                    manifest_rows.append(
                        f"{action}\t{in_p}\t{out_p}\t{extra_p if extra_p else ''}"
                    )
                    job_meta.append((jar_name, cls_entry, out_p, extra_entry, extra_p))
                    idx += 1
                if jar_name == "Worldgen-Suite-26.4.jar":
                    res_patches_by_jar[jar_name] = _compute_worldgen_resource_patches(zf)
                elif jar_name == "Yungs-Suite-26.4.jar":
                    res_patches_by_jar[jar_name] = _compute_yungs_resource_patches(zf)

        manifest_path = tmp / "manifest.tsv"
        manifest_path.write_text("\n".join(manifest_rows) + "\n", encoding="utf-8")

        res = subprocess.run(
            [java_bin, "-cp", cp, "W2Opt4NzPatcher", str(manifest_path), "apply" if args.apply else "check"],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            print(res.stdout, file=sys.stderr)
            print(res.stderr, file=sys.stderr)
            return 2

        status_lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
        if len(status_lines) != len(job_meta):
            print(f"ERROR: Expected {len(job_meta)} status lines, got {len(status_lines)}", file=sys.stderr)
            return 2

        replacements_by_jar: dict[str, dict[str, bytes]] = {}
        additions_by_jar: dict[str, dict[str, bytes]] = {}
        pending_jars: set[str] = set()

        for line, (jar_name, cls_entry, out_p, extra_entry, extra_p) in zip(status_lines, job_meta):
            status = line.split("\t", 1)[0]
            if status == "CHANGED":
                pending_jars.add(jar_name)
                if args.apply:
                    replacements_by_jar.setdefault(jar_name, {})[cls_entry] = out_p.read_bytes()
                    if extra_entry and extra_p and extra_p.is_file():
                        additions_by_jar.setdefault(jar_name, {})[extra_entry] = extra_p.read_bytes()
            elif status != "CLEAN":
                print(f"ERROR: Unexpected status line: {line!r}", file=sys.stderr)
                return 2

        for jar_name, rmap in res_patches_by_jar.items():
            if rmap:
                pending_jars.add(jar_name)
                if args.apply:
                    replacements_by_jar.setdefault(jar_name, {}).update(rmap)

        if args.check:
            for jar_name, _ in targets:
                state = "NEEDS_PATCH" if jar_name in pending_jars else "CLEAN"
                print(f"{state}: {jar_name}")
            return 1 if pending_jars else 0

        for jar_name, jar_path in targets:
            reps = replacements_by_jar.get(jar_name, {})
            adds = additions_by_jar.get(jar_name, {})
            if reps or adds:
                rewrite_jar(jar_path, reps, adds)
                print(f"PATCHED: {jar_name} (replaced={len(reps)}, added={len(adds)})")
            else:
                print(f"CLEAN: {jar_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
