#!/usr/bin/env python3
"""v1.0.18 Patcher 2: AntiqueAtlas 186 biomes, Mekanism bucket/models, Hexerei font & MaterialBaker cleanup (MC 26.4).

Idempotent, deterministic, stdlib-only Python 3.12+ patcher covering ONLY resource/asset
entries (zero `.class` or `data/` edits, safe to compose with bytecode patchers):

  1. AntiqueAtlas-Suite-26.4.jar (186 biome auto-registration ERRORs -> 0):
     - Add explicit `assets/<ns>/atlas/tiles/<path>.json` (version 1) mappings for all 186
       modded/cave biomes that previously failed `TileTextureMap.autoRegister()`, mapped to
       appropriate existing `antiqueatlas:*` texture sets.

  2. Mekanism-Suite-26.4.jar (1 ClientItemInfoLoader ERROR + 16 missing models + 11 missing tex + 10 unresolved -> 0):
     - Fix `assets/mekanism_extras/items/rich_uranium_fuel_bucket.json`: typo
       `mekanism_extras:silicon_uranium_fuel` -> `mekanism_extras:rich_uranium_fuel`.
     - Fix `6x` `assets/mekanism_extras/models/block/*.json`: `mekanism:liquid/liquid` ->
       `mekanism:mek_liquid/liquid`.
     - Fix `5x` `assets/mekanism_extras/models/block/induction/{cell,provider}/*.json`:
       missing parent `mekanism:block/induction/{cell,provider}/base` ->
       `mekanism:block/template/cube_all_led_glow`.
     - Fix `assets/mekanism_extras/models/block/radioactive_waste_barrel/base.json`:
       `block/cube_all` -> `minecraft:block/block` and drop self-referential `#particle`/`#barrel`.
     - Fix `assets/mekanism_extras/models/item/supreme_electrolysis_core.json`:
       missing sprite -> `mekanism:item/electrolytic_core`.
     - Remap optional uninstalled `mekmm:block/factory/*/base` parents and front texture in
       `assets/mekanism_extras/models/block/factory/**/*.json` to existing Mekanism factory
       equivalents (`mekanism:block/factory/combining/base`, `mekanism:block/factory/factory_front_back`).

  3. hexerei-26.4.jar (FontManager ERROR + 21 unresolved + 13 missing particle -> 0):
     - Rename `assets/hexerei/font/Feltpen.ttf` -> `assets/hexerei/font/feltpen.ttf` to match
       `assets/hexerei/font/fancy.json` (case-sensitive ZIP / lowercase Identifier).
     - Fix `21x` unresolved texture refs (`block/cube_all` / `block/cube_column` ->
       `minecraft:block/block` on custom-element/composite models).
     - Add missing `particle` texture slots on models that omit it.

  4. Create-Suite-26.4.jar (MaterialBaker missing/unresolved refs, missing models, NPE, invalid path):
     - `pretty_in_pink`: `models/block/hull/steel_hull.json` `block/cube_all` ->
       `minecraft:block/block` (144 unresolved -> 0).
     - `interiors`: replace `"#missing"` face refs in the 16 chair/floor_chair models with `"#0"`
       (306 missing refs -> 0).
     - `create_train_parts`: add `map_Kd #0` to empty `newmtl none` in
       `models/block/jacobs_bogey/{frame,frame_wide}.mtl` (2 standalone model NPEs -> 0);
       replace `"#missing"` face refs (31) and add missing `particle` (33).
     - `createfood`: replace `"#missing"` face refs (55) and add missing `particle` (49).
     - `createnuclear`: add missing `particle` on anti-radiation armor models (49).
     - `createbionics`: remove accidental `assets/createbionics/misc/Screenshot 2026-07-08 162944.png`;
       fix texture typos (`anole_`, `seeker_`, `matchbox_glow1..3`, `preview_torch`, `organ_4`,
       `anole_items_0`, `matchbox_items_0`, `sheet_music`), add missing `particle`, add
       missing `depth_bell/extension_1..5` & `anole_item_*_7` models.
     - `createsifter`: replace `"#missing"` face refs in `brass_sifter/{block,item}.json` (3).
     - `dndesires`: add 16 missing `models/block/<color>_propeller.json` + missing `particle` (8).
     - `create_central_kitchen` (12), `deployer` (6), `numismatics` (3 `#missing`),
       `create_hypertube` (1), `create_mechanical_extruder` (1), `createutilities` (1):
       fix missing `particle` / `#missing`.

  5. ImmersiveEngineering-Suite-26.4.jar (767 IG TFC + 57 IE wall + 3 faraday + OBJ refs -> 0):
     - `wall_side_tall_topped.json`: `"particle": "#wall"` -> `"#wall_side"` (57 unresolved -> 0).
     - `armor_faraday_{helm,chest,legs}` -> `{helmet,chestplate,leggings}` (3 missing tex -> 0).
     - `immersivegeology` `drum.mtl`: fix hardcoded `C:/Users/Casper Areskoug/.../drum.png` ->
       `immersivegeology:block/multiblock/ballmill/drum`.
     - `immersivegeology` `tfc_*` compat models (762): remap uninstalled `tfc:block/rock/raw/*`
       textures to matching vanilla rock textures (767 missing tex -> 0).
     - `immersivetechnology` `models/block/empty.json`: `#missingno` -> `minecraft:block/iron_block`.
     - `immersivepetroleum` `item/projector_{front,side,top}` -> `immersivepetroleum:projectors/projector`.
     - Populate `"textures"` (`particle` + `map_Kd` slot mappings) on `neoforge:obj` JSON models
       in `immersiveengineering`, `immersivetechnology`, `immersivegeology`,
       `immersivepetroleum`, `immersiveconvergence`, `engineered_schematics` plus missing
       `particle` in `more_immersive_wires`, `immersiveposts`, and IE non-OBJ models.

  6. dramaticdoors-26.4.jar (90 missing item textures -> 0):
     - Point missing `dramaticdoors:item/short_*` to existing `tall_*` (or vice versa, else
       `minecraft:item/oak_door`).

  7. arphex-26.4.jar (19 missing spawn egg models + 10 unused anim frames -> 0):
     - Add 19 missing `models/item/*_spawn_egg.json` (`parent: minecraft:item/template_spawn_egg`).
     - Remove truncated `"frames"` list from the 5 `*_anim.png.mcmeta` files so all 15 frames play.

  8. epic-knights-26.4.jar (2 antiquelegacy missing sprites + cat_ears + dark_plackart + 3 particle -> 0):
     - Remove uninstalled `antiquelegacy:entity/bronze_republic_scutum_*` singles from
       `assets/minecraft/atlases/shield_patterns.json`.
     - Fix `dark_plackart_decoration.json`, add `items/cat_ears_decoration.json`, add `particle`
       to models missing it.

  9. cluttered-26.4.jar, macabre-26.4.jar, forbidden_arcanus-26.4.jar, spelunkery-26.4.jar,
     AE2-Suite-26.4.jar, StorageNetwork-Suite-26.4.jar, IceAndFire-Suite-26.4.jar,
     CC-Suite-26.4.jar, FarmersDelight-Suite-26.4.jar, Worldgen-Suite-26.4.jar:
     - Clean targeted fixes for all remaining MaterialBaker missing textures, unresolved refs,
       missing `particle`, and missing block/item models.

Usage:
  python -B patch_swarm_v18_models_textures_biomes_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_v18_models_textures_biomes_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import atomic_replace

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

# 186 biomes missing from Antique Atlas -> thematic existing antiqueatlas:* texture_set
ANTIQUE_ATLAS_BIOME_MAP: dict[str, str] = {
    # ad_astra
    "ad_astra:glacio_ice_peaks": "mountains_snow_caps",
    "ad_astra:glacio_snowy_barrens": "snow",
    "ad_astra:infernal_venus_barrens": "basalt_deltas",
    "ad_astra:lunar_wastelands": "mountains_naked",
    "ad_astra:martian_canyon_creek": "bryce",
    "ad_astra:martian_polar_caps": "ice",
    "ad_astra:martian_wastelands": "mesa",
    "ad_astra:mercury_deltas": "basalt_deltas",
    "ad_astra:orbit": "end_void",
    "ad_astra:venus_wastelands": "mesa",
    # ae2
    "ae2:spatial_storage": "end_void",
    # aether
    "aether:skyroot_forest": "forest",
    "aether:skyroot_grove": "sparse_forest",
    "aether:skyroot_meadow": "plains",
    "aether:skyroot_woodland": "dense_forest",
    # alexscaves
    "alexscaves:candy_cavity": "forest_flowers",
    "alexscaves:forlorn_hollows": "cave_walls",
    "alexscaves:magnetic_caves": "cave_walls",
    "alexscaves:primordial_caves": "jungle",
    "alexscaves:toxic_caves": "swamp",
    # arphex
    "arphex:crawling_canopy": "dense_forest",
    "arphex:cryptic_complex": "cave_walls",
    "arphex:decadent_desert": "desert",
    "arphex:tormented_tunnels": "cave_walls",
    "arphex:webbed_wasteland": "soul_sand_valley",
    # ars_nouveau
    "ars_nouveau:jar": "plains",
    # atmospheric
    "atmospheric:hot_springs": "water",
    # biomesoplenty
    "biomesoplenty:origin_valley": "plains",
    "biomesoplenty:spider_nest": "cave_walls",
    "biomesoplenty:tropics": "jungle",
    "biomesoplenty:wintry_origin_valley": "snow",
    # bloxysstructures
    "bloxysstructures:adventure_realm_plains": "plains",
    # blueprint
    "blueprint:original_source_marker": "plains",
    # compactmachines
    "compactmachines:machine": "end_void",
    # createnuclear
    "createnuclear:irradiated_land": "soul_sand_valley",
    # creatingspace
    "creatingspace:mars_cave": "cave_walls",
    "creatingspace:mars_plains": "mesa",
    "creatingspace:moon_cave": "cave_walls",
    "creatingspace:moon_plains": "mountains_naked",
    "creatingspace:space": "end_void",
    "creatingspace:venus": "mesa",
    "creatingspace:venus_hellground": "basalt_deltas",
    # crimson_curse
    "crimson_curse:crimson_decay": "soul_sand_valley",
    "crimson_curse:crimson_infection": "basalt_deltas",
    "crimson_curse:purified_plains": "plains",
    # deep_aether
    "deep_aether:aerglow_forest": "forest",
    "deep_aether:aerlavender_fields": "forest_flowers",
    "deep_aether:blue_aerglow_forest": "forest",
    "deep_aether:cloud": "snow",
    "deep_aether:golden_grove": "birch",
    "deep_aether:golden_heights": "birch_hills",
    "deep_aether:luminescent_forest": "forest_flowers",
    "deep_aether:mystic_aerglow_forest": "dense_forest",
    "deep_aether:overgrown_cloud": "plains",
    "deep_aether:sacred_lands": "plains",
    "deep_aether:yagroot_swamp": "swamp",
    # deeperdarker
    "deeperdarker:blooming_caverns": "cave_walls",
    "deeperdarker:deeplands": "cave_walls",
    "deeperdarker:echoing_forest": "dense_forest",
    "deeperdarker:overcast_columns": "basalt_deltas",
    # eternal_starlight
    "eternal_starlight:crystallized_desert": "desert",
    "eternal_starlight:dark_swamp": "swamp",
    "eternal_starlight:ether_river": "water",
    "eternal_starlight:glimmer_scrubland": "savanna",
    "eternal_starlight:grim_shore": "rock_shore",
    "eternal_starlight:icy_sea": "ice",
    "eternal_starlight:lucent_mycelium_isle": "mushroom",
    "eternal_starlight:lush_shallow_sea": "water",
    "eternal_starlight:permafrost_peaks": "mountains_snow_caps",
    "eternal_starlight:scarlet_forest": "forest",
    "eternal_starlight:shimmer_river": "water",
    "eternal_starlight:solaris_isles": "plains",
    "eternal_starlight:spiral_kelp_forest": "water",
    "eternal_starlight:starlight_dense_forest": "dense_forest",
    "eternal_starlight:starlight_forest": "forest",
    "eternal_starlight:starlight_permafrost_forest": "snow_pines",
    "eternal_starlight:starlight_taiga": "pines",
    "eternal_starlight:starlit_sea": "water",
    "eternal_starlight:starlit_sky": "end_void",
    "eternal_starlight:the_abyss": "water",
    "eternal_starlight:torreya_forest": "mega_taiga",
    "eternal_starlight:umbral_plains": "plains",
    "eternal_starlight:warm_shore": "shore",
    # hexerei
    "hexerei:willow_swamp": "swamp",
    # immersivegeology
    "immersivegeology:salt_flat": "desert",
    # macabre
    "macabre:breathing_meadow": "plains",
    "macabre:cortex_core": "cave_walls",
    "macabre:cracked_cliffs": "mountains_naked",
    "macabre:crawling_field": "plains",
    "macabre:deathless_valley": "soul_sand_valley",
    "macabre:decaying_meadow": "plains",
    "macabre:gloom_forest": "dense_forest",
    "macabre:lifeless_pits": "ravine",
    "macabre:limbo_void": "end_void",
    "macabre:mortem_marsh": "swamp",
    "macabre:mortem_swamp": "swamp",
    "macabre:mountain_maw": "mountains",
    "macabre:rotting_field": "swamp",
    "macabre:teething_forest": "dense_forest",
    "macabre:tumor_peaks": "mountains_naked",
    "macabre:valley_of_eyes": "soul_sand_valley",
    "macabre:voidfield": "end_void",
    # minecraft caves
    "minecraft:deep_dark": "cave_walls",
    "minecraft:dripstone_caves": "cave_walls",
    "minecraft:lush_caves": "cave_walls",
    "minecraft:sulfur_caves": "cave_walls",
    # oalgocraft
    "oalgocraft:age07_arcane_groves": "forest_flowers",
    "oalgocraft:age07_crystal_spires": "ice_spikes",
    "oalgocraft:age09_copper_badlands": "mesa",
    "oalgocraft:age09_fulgurite_crags": "mountains_naked",
    "oalgocraft:age13_radiant_sanctum": "plains",
    "oalgocraft:age13_sunlit_archipelago": "water",
    "oalgocraft:age14_prismatic_chaos": "end_island_plants",
    "oalgocraft:age14_shattered_rifts": "end_island",
    "oalgocraft:age15_abyssal_wastes": "basalt_deltas",
    "oalgocraft:age15_void_corruption": "end_void",
    "oalgocraft:age16_singularity_core": "end_void",
    # terrablender
    "terrablender:deferred_placeholder": "plains",
    # terralith
    "terralith:alpha_islands": "plains",
    "terralith:alpha_islands_winter": "snow",
    "terralith:basalt_cliffs": "basalt_deltas",
    "terralith:blooming_plateau": "forest_flowers",
    "terralith:cave/andesite_caves": "cave_walls",
    "terralith:cave/deep_caves": "cave_walls",
    "terralith:cave/diorite_caves": "cave_walls",
    "terralith:cave/frostfire_caves": "cave_walls",
    "terralith:cave/granite_caves": "cave_walls",
    "terralith:cave/infested_caves": "cave_walls",
    "terralith:cave/mantle_caves": "lava",
    "terralith:cave/thermal_caves": "lava",
    "terralith:cave/tuff_caves": "cave_walls",
    "terralith:cave/underground_jungle": "jungle",
    "terralith:granite_cliffs": "mountains_naked",
    "terralith:haze_mountain": "mountains",
    "terralith:skylands_autumn": "forest",
    "terralith:skylands_spring": "forest_flowers",
    "terralith:skylands_summer": "jungle",
    "terralith:skylands_winter": "snow_pines",
    "terralith:stony_spires": "mountains_naked",
    "terralith:valley_clearing": "plains",
    "terralith:warped_mesa": "mesa",
    "terralith:windswept_spires": "mountains",
    # the_bumblezone
    "the_bumblezone:bumbling_beepartments": "hills",
    "the_bumblezone:crystal_canyon": "bryce",
    "the_bumblezone:floral_meadow": "forest_flowers",
    "the_bumblezone:hive_pillar": "mountains",
    "the_bumblezone:hive_wall": "mountains_naked",
    "the_bumblezone:howling_constructs": "mountains",
    "the_bumblezone:pollinated_fields": "sunflowers",
    "the_bumblezone:pollinated_pillar": "hills",
    "the_bumblezone:sugar_water_floor": "water",
    # twilightforest
    "twilightforest:clearing": "plains",
    "twilightforest:dark_forest": "dense_forest",
    "twilightforest:dark_forest_center": "dense_forest",
    "twilightforest:dense_forest": "dense_forest",
    "twilightforest:dense_mushroom_forest": "mushroom",
    "twilightforest:enchanted_forest": "forest_flowers",
    "twilightforest:final_plateau": "plateau_mesa",
    "twilightforest:fire_swamp": "lava_shore",
    "twilightforest:firefly_forest": "forest",
    "twilightforest:forest": "forest",
    "twilightforest:glacier": "ice_spikes",
    "twilightforest:highlands": "hills",
    "twilightforest:highlands_underground": "cave_walls",
    "twilightforest:lake": "water",
    "twilightforest:mushroom_forest": "mushroom",
    "twilightforest:oak_savannah": "savanna",
    "twilightforest:snowy_forest": "snow_pines",
    "twilightforest:spooky_forest": "dense_forest",
    "twilightforest:stream": "water",
    "twilightforest:swamp": "swamp",
    "twilightforest:thornlands": "mesa",
    "twilightforest:underground": "cave_walls",
    # undergarden
    "undergarden:ancient_sea": "water",
    "undergarden:barren_abyss": "basalt_deltas",
    "undergarden:blood_mushroom_bog": "mushroom",
    "undergarden:dead_sea": "water",
    "undergarden:dense_forest": "dense_forest",
    "undergarden:depths": "cave_walls",
    "undergarden:forgotten_field": "plains",
    "undergarden:frostfields": "snow",
    "undergarden:frosty_smogstem_forest": "snow_pines",
    "undergarden:gronglegrowth": "forest",
    "undergarden:icy_sea": "ice",
    "undergarden:indigo_mushroom_bog": "mushroom",
    "undergarden:infected_depths": "cave_walls",
    "undergarden:ink_mushroom_bog": "mushroom",
    "undergarden:puff_mushroom_forest": "mushroom",
    "undergarden:rogdorium_grove": "sparse_forest",
    "undergarden:smog_spires": "mountains_naked",
    "undergarden:smogstem_forest": "forest",
    "undergarden:veil_mushroom_bog": "mushroom",
    "undergarden:wigglewood_forest": "forest",
}

TFC_ROCK_TO_VANILLA: dict[str, str] = {
    "tfc:block/rock/raw/andesite": "minecraft:block/andesite",
    "tfc:block/rock/raw/basalt": "minecraft:block/basalt_side",
    "tfc:block/rock/raw/chalk": "minecraft:block/calcite",
    "tfc:block/rock/raw/chert": "minecraft:block/tuff",
    "tfc:block/rock/raw/claystone": "minecraft:block/terracotta",
    "tfc:block/rock/raw/claystone_top": "minecraft:block/terracotta",
    "tfc:block/rock/raw/conglomerate": "minecraft:block/cobblestone",
    "tfc:block/rock/raw/dacite": "minecraft:block/stone",
    "tfc:block/rock/raw/diorite": "minecraft:block/diorite",
    "tfc:block/rock/raw/dolomite": "minecraft:block/deepslate",
    "tfc:block/rock/raw/gabbro": "minecraft:block/deepslate",
    "tfc:block/rock/raw/gneiss": "minecraft:block/tuff",
    "tfc:block/rock/raw/granite": "minecraft:block/granite",
    "tfc:block/rock/raw/limestone": "minecraft:block/sandstone_top",
    "minecraft:block/smooth_sandstone": "minecraft:block/sandstone_top",
    "tfc:block/rock/raw/marble": "minecraft:block/calcite",
    "tfc:block/rock/raw/phyllite": "minecraft:block/deepslate",
    "tfc:block/rock/raw/quartzite": "minecraft:block/quartz_block_side",
    "tfc:block/rock/raw/rhyolite": "minecraft:block/granite",
    "tfc:block/rock/raw/schist": "minecraft:block/stone",
    "tfc:block/rock/raw/shale": "minecraft:block/deepslate",
    "tfc:block/rock/raw/shale_top": "minecraft:block/deepslate_top",
    "tfc:block/rock/raw/slate": "minecraft:block/deepslate",
    "tfc:block/rock/raw/slate_top": "minecraft:block/deepslate_top",
}

DYE_COLORS = (
    "black", "blue", "brown", "cyan", "gray", "green", "light_blue", "light_gray",
    "lime", "magenta", "orange", "pink", "purple", "red", "white", "yellow",
)

ARPHEX_MISSING_SPAWN_EGGS = (
    "any_dimension_spawner_spawn_egg",
    "arphex_display_entity_spawn_egg",
    "ascend_sphere_anim_spawn_egg",
    "block_test_spawn_egg",
    "crawling_random_spawn_egg",
    "dungeon_trigger_spawn_egg",
    "entangle_anchor_spawn_egg",
    "insane_mode_spawns_spawn_egg",
    "random_termite_spawn_egg",
    "repellant_spawn_egg",
    "sinkhole_portal_spawn_egg",
    "sphere_anim_spawn_egg",
    "teleport_ghost_spawn_egg",
    "time_distortion_wave_spawn_egg",
    "tormentor_hitbox_spawn_egg",
    "tormentor_tendril_spawn_egg",
    "warp_staff_direction_spawn_egg",
    "web_harness_down_spawn_egg",
    "web_harness_spawn_egg",
)

BLOXYS_MISSING_SPAWN_EGGS = (
    "igris_shockwave_spawn_egg",
    "igris_spawn_egg",
    "purple_lightning_shockwave_spawn_egg",
    "runic_circle_visual_spawn_egg",
)

MACABRE_DELETED_ITEMS = (
    "deleted_mod_element",
    "deleted_mod_element_helmet",
    "deleted_mod_element_chestplate",
    "deleted_mod_element_leggings",
    "deleted_mod_element_boots",
)

CREATEBIONICS_TEX_FIXES = {
    "createbionics:item/entity/anole/anole_": "createbionics:item/entity/anole/anole_0",
    "createbionics:item/entity/anole/anole_items_0": "createbionics:item/entity/anole/anole_0",
    "createbionics:item/entity/seeker/seeker_": "createbionics:item/entity/seeker/seeker_0",
    "createbionics:item/entity/seeker_": "createbionics:item/entity/seeker/seeker_0",
    "createbionics:item/entity/matchbox/matchbox_items_0": "createbionics:item/entity/matchbox/matchbox_0",
    "createbionics:item/entity/matchbox/matchbox_glow1": "createbionics:item/entity/matchbox/matchbox_glow_1",
    "createbionics:item/entity/matchbox/matchbox_glow2": "createbionics:item/entity/matchbox/matchbox_glow_2",
    "createbionics:item/entity/matchbox/matchbox_glow3": "createbionics:item/entity/matchbox/matchbox_glow_3",
    "createbionics.item/entity/matchbox/matchbox_glow1": "createbionics:item/entity/matchbox/matchbox_glow_1",
    "minecraft:createbionics.item/entity/matchbox/matchbox_glow1": "createbionics:item/entity/matchbox/matchbox_glow_1",
    "block/preview_torch": "createbionics:block/item_ref/entity/matchbox/preview_torch",
    "minecraft:block/preview_torch": "createbionics:block/item_ref/entity/matchbox/preview_torch",
    "createbionics:item/entity/organ/organ_4": "createbionics:block/item_ref/entity/organ/organ_3",
    "createbionics:block/item_ref/entity/organ/organ_4": "createbionics:block/item_ref/entity/organ/organ_3",
    "createbionics:item/sheet_music": "minecraft:item/paper",
}

# Models that need a particle slot added if absent (when textures dict exists and has concrete entries)
NEED_PARTICLE_PREFIXES_CREATE = (
    "assets/createfood/models/",
    "assets/createnuclear/models/item/",
    "assets/create_train_parts/models/",
    "assets/createbionics/models/",
    "assets/create_central_kitchen/models/block/blaze_burner/",
    "assets/dndesires/models/block/",
    "assets/deployer/models/block/panel_connection_highlights/",
    "assets/create_hypertube/models/block/",
    "assets/create_mechanical_extruder/models/block/",
    "assets/createutilities/models/block/",
)


def dump_json(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def parse_json_bytes(raw: bytes) -> object:
    return json.loads(raw.decode("utf-8-sig"))


def rewrite_jar(
    jar_path: Path,
    replacements: dict[str, bytes] | None = None,
    additions: dict[str, bytes] | None = None,
    removals: set[str] | None = None,
) -> None:
    replacements = replacements or {}
    additions = additions or {}
    removals = removals or set()
    out_fd, out_name = tempfile.mkstemp(prefix=".v18_res_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            def put(name: str, data: bytes, date_time: tuple[int, ...], attr: int, stored: bool) -> None:
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))

            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in removals or info.filename in seen:
                    continue
                seen.add(info.filename)
                if info.is_dir():
                    put(info.filename, b"", ENTRY_TIME, info.external_attr, True)
                    continue
                if info.filename in replacements:
                    data = replacements[info.filename]
                else:
                    data = zin.read(info.filename)
                stored = info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                dt = ENTRY_TIME if info.filename in replacements else (info.date_time or ENTRY_TIME)
                put(info.filename, data, dt, info.external_attr, stored)

            for name in sorted(additions):
                if name in seen:
                    continue
                seen.add(name)
                put(name, additions[name], ENTRY_TIME, 0o100644 << 16, False)

        with zipfile.ZipFile(out_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError(f"testzip failed on {out_path}")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError(f"archive entry verification mismatch on {out_path}")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def first_concrete_tex(texs: dict) -> tuple[str | None, str | None]:
    for k, v in texs.items():
        if k != "particle" and isinstance(v, str) and not v.startswith("#"):
            return k, v
    for k, v in texs.items():
        if isinstance(v, str) and not v.startswith("#"):
            return k, v
    return None, None


def fix_missing_face_refs_and_particle(obj: dict, add_particle: bool = False, default_particle: str | None = None) -> bool:
    changed = False
    texs = obj.get("textures")
    if isinstance(texs, dict):
        fk, fv = first_concrete_tex(texs)
        if add_particle and "particle" not in texs:
            pval = fv or default_particle
            if pval:
                texs["particle"] = pval
                changed = True
        if isinstance(obj.get("elements"), list):
            fallback_key = fk or ("particle" if "particle" in texs else None)
            if fallback_key:
                for el in obj["elements"]:
                    if not isinstance(el, dict):
                        continue
                    for fobj in (el.get("faces") or {}).values():
                        if isinstance(fobj, dict) and fobj.get("texture") == "#missing":
                            fobj["texture"] = f"#{fallback_key}"
                            changed = True
    elif add_particle and default_particle and isinstance(obj.get("elements"), list):
        obj["textures"] = {"particle": default_particle}
        changed = True
    return changed


def patch_antique_atlas(jar_path: Path, apply: bool) -> bool:
    adds: dict[str, bytes] = {}
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for biome_id, tset in sorted(ANTIQUE_ATLAS_BIOME_MAP.items()):
            ns, bpath = biome_id.split(":", 1)
            entry = f"assets/{ns}/atlas/tiles/{bpath}.json"
            payload = dump_json({"version": 1, "texture_set": f"antiqueatlas:{tset}"})
            if entry not in names:
                adds[entry] = payload
            else:
                if zf.read(entry) != payload:
                    repls[entry] = payload
    if not adds and not repls:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} (+{len(adds)} biome tiles, {len(repls)} mod)")
    return True


def patch_mekanism_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # 1. rich_uranium_fuel_bucket typo
        bucket = "assets/mekanism_extras/items/rich_uranium_fuel_bucket.json"
        if bucket in names:
            obj = parse_json_bytes(zf.read(bucket))
            if isinstance(obj, dict) and isinstance(obj.get("model"), dict):
                if obj["model"].get("fluid") == "mekanism_extras:silicon_uranium_fuel":
                    obj["model"]["fluid"] = "mekanism_extras:rich_uranium_fuel"
                    repls[bucket] = dump_json(obj)

        # 2. radioactive_waste_barrel/base.json
        rwb = "assets/mekanism_extras/models/block/radioactive_waste_barrel/base.json"
        if rwb in names:
            obj = parse_json_bytes(zf.read(rwb))
            if isinstance(obj, dict):
                changed = False
                if obj.get("parent") in ("block/cube_all", "minecraft:block/cube_all"):
                    obj["parent"] = "minecraft:block/block"
                    changed = True
                texs = obj.get("textures")
                if isinstance(texs, dict):
                    for bad_k in ("#particle", "#barrel"):
                        if bad_k in texs:
                            del texs[bad_k]
                            changed = True
                    if not texs:
                        del obj["textures"]
                        changed = True
                if changed:
                    repls[rwb] = dump_json(obj)

        # 2b. advanced_electric_pump (block/cube_all -> minecraft:block/block)
        aep = "assets/mekanism_extras/models/block/advanced_electric_pump.json"
        if aep in names:
            obj = parse_json_bytes(zf.read(aep))
            if isinstance(obj, dict) and obj.get("parent") in ("block/cube_all", "minecraft:block/cube_all"):
                obj["parent"] = "minecraft:block/block"
                repls[aep] = dump_json(obj)

        # 3. supreme_electrolysis_core
        sec = "assets/mekanism_extras/models/item/supreme_electrolysis_core.json"
        if sec in names:
            obj = parse_json_bytes(zf.read(sec))
            if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                if obj["textures"].get("layer0") == "mekanism_extras:item/supreme_electrolysis_core":
                    obj["textures"]["layer0"] = "mekanism:item/electrolytic_core"
                    repls[sec] = dump_json(obj)

        # 4. mekanism:liquid/liquid, induction/{cell,provider}/base, mekmm:* factory compat
        mekmm_parent_re = re.compile(r"^mekmm:block/factory/[^/]+/base$")
        for n in sorted(names):
            if not n.startswith("assets/mekanism_extras/") or not n.endswith(".json"):
                continue
            if n in repls:
                continue
            raw = zf.read(n)
            if not any(tok in raw for tok in (b"mekanism:liquid/liquid", b"induction/cell/base", b"induction/provider/base", b"mekmm:")):
                continue
            obj = parse_json_bytes(raw)
            if not isinstance(obj, dict):
                continue
            changed = False

            def walk(node: object) -> None:
                nonlocal changed
                if isinstance(node, dict):
                    p = node.get("parent")
                    if p in ("mekanism:block/induction/cell/base", "mekanism:block/induction/provider/base"):
                        node["parent"] = "mekanism:block/template/cube_all_led_glow"
                        changed = True
                    elif isinstance(p, str) and mekmm_parent_re.match(p):
                        node["parent"] = "mekanism:block/factory/combining/base"
                        changed = True
                    m = node.get("model")
                    if m == "mekmm:block/wireless_charging_station":
                        node["model"] = "mekanism:block/chargepad"
                        changed = True
                    texs = node.get("textures")
                    if isinstance(texs, dict):
                        for k, v in list(texs.items()):
                            if v == "mekanism:liquid/liquid":
                                texs[k] = "mekanism:mek_liquid/liquid"
                                changed = True
                            elif isinstance(v, str) and v.startswith("mekmm:"):
                                texs[k] = "mekanism:block/factory/factory_front_back"
                                changed = True
                    for v in node.values():
                        walk(v)
                elif isinstance(node, list):
                    for item in node:
                        walk(item)

            walk(obj)
            if changed:
                repls[n] = dump_json(obj)

    if not repls:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def patch_hexerei(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    removals: set[str] = set()
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # 1. Rename Feltpen.ttf -> feltpen.ttf (case-sensitive ZIP / FontManager)
        old_font = "assets/hexerei/font/Feltpen.ttf"
        new_font = "assets/hexerei/font/feltpen.ttf"
        if old_font in names and new_font not in names:
            adds[new_font] = zf.read(old_font)
            removals.add(old_font)

        # 2. Fix unresolved block/cube_all & block/cube_column parents + missing particle
        for n in sorted(names):
            if not n.startswith("assets/hexerei/models/") or not n.endswith(".json"):
                continue
            obj = parse_json_bytes(zf.read(n))
            if not isinstance(obj, dict):
                continue
            changed = False
            parent = obj.get("parent")
            texs = obj.get("textures")
            if parent in ("block/cube_all", "minecraft:block/cube_all"):
                if "elements" in obj and (not isinstance(texs, dict) or "all" not in texs):
                    obj["parent"] = "minecraft:block/block"
                    changed = True
            elif parent in ("block/cube_column", "minecraft:block/cube_column"):
                if ("children" in obj or "elements" in obj) and (not isinstance(texs, dict) or "end" not in texs or "side" not in texs):
                    obj["parent"] = "minecraft:block/block"
                    changed = True
            if n == "assets/hexerei/models/block/crystal_ball.json":
                if not isinstance(texs, dict):
                    obj["textures"] = {"particle": "hexerei:block/crystal_ball"}
                    changed = True
                elif "particle" not in texs:
                    texs["particle"] = "hexerei:block/crystal_ball"
                    changed = True
            elif isinstance(texs, dict) and texs and "particle" not in texs and ("elements" in obj or "children" in obj):
                _, fv = first_concrete_tex(texs)
                if fv:
                    texs["particle"] = fv
                    changed = True
            if changed:
                repls[n] = dump_json(obj)

    if not repls and not adds and not removals:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds, removals)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} mod, +{len(adds)}/-{len(removals)})")
    return True


def patch_create_suite_res(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    removals: set[str] = set()
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # 1. pretty_in_pink steel_hull parent (144 unresolved -> 0)
        pip = "assets/pretty_in_pink/models/block/hull/steel_hull.json"
        if pip in names:
            obj = parse_json_bytes(zf.read(pip))
            if isinstance(obj, dict) and obj.get("parent") in ("block/cube_all", "minecraft:block/cube_all"):
                obj["parent"] = "minecraft:block/block"
                repls[pip] = dump_json(obj)

        # 2. createbionics accidental Screenshot with spaces
        bad_shot = "assets/createbionics/misc/Screenshot 2026-07-08 162944.png"
        if bad_shot in names:
            removals.add(bad_shot)

        # 3. create_train_parts jacobs_bogey empty `newmtl none` -> add `map_Kd #0`
        for mtl_path in (
            "assets/create_train_parts/models/block/jacobs_bogey/frame.mtl",
            "assets/create_train_parts/models/block/jacobs_bogey/frame_wide.mtl",
        ):
            if mtl_path in names:
                txt = zf.read(mtl_path).decode("utf-8", "replace")
                new_txt = re.sub(
                    r"(?m)^(newmtl none(?:\.\d+)?)\r?$(?!\r?\n(?:[^\r\n]*\r?\n)*?map_Kd )",
                    r"\1\nmap_Kd #0",
                    txt,
                )
                if new_txt != txt:
                    repls[mtl_path] = new_txt.encode("utf-8")

        # 4. dndesires 16 missing <color>_propeller block models
        prop_parent = "dndesires:block/industrial_fan/propeller"
        for col in DYE_COLORS:
            p = f"assets/dndesires/models/block/{col}_propeller.json"
            if p not in names:
                adds[p] = dump_json({"parent": prop_parent})

        # 5. createbionics missing depth_bell/extension_1..5 & anole_item_*_7
        for i in range(1, 6):
            target = f"assets/createbionics/models/block/depth_bell/extension_{i}.json"
            src = f"assets/createbionics/models/block/depth_bell/extension_{i}_1.json"
            if target not in names and src in names:
                adds[target] = dump_json({"parent": f"createbionics:block/depth_bell/extension_{i}_1"})
        for part in ("chest", "head", "neck", "tail1", "tail2"):
            target = f"assets/createbionics/models/item/anole_item_{part}_7.json"
            src = f"assets/createbionics/models/item/anole_item_{part}_6.json"
            if target not in names and src in names:
                adds[target] = zf.read(src)

        # 6. interiors, create_train_parts, createfood, createsifter, numismatics, createbionics,
        #    createnuclear, create_central_kitchen, dndesires, deployer, hypertube, extruder, createutilities
        for n in sorted(names):
            if not n.endswith(".json") or n in repls:
                continue
            if n.startswith("assets/interiors/models/"):
                raw = zf.read(n)
                if b'"#missing"' not in raw:
                    continue
                obj = parse_json_bytes(raw)
                if isinstance(obj, dict) and fix_missing_face_refs_and_particle(obj, add_particle=False):
                    repls[n] = dump_json(obj)
            elif n.startswith(("assets/createsifter/models/block/brass_sifter/", "assets/numismatics/models/")):
                raw = zf.read(n)
                if b'"#missing"' not in raw:
                    continue
                obj = parse_json_bytes(raw)
                if isinstance(obj, dict) and fix_missing_face_refs_and_particle(obj, add_particle=False):
                    repls[n] = dump_json(obj)
            elif n.startswith("assets/createbionics/models/"):
                obj = parse_json_bytes(zf.read(n))
                if not isinstance(obj, dict):
                    continue
                changed = False
                texs = obj.get("textures")
                if isinstance(texs, dict):
                    for k, v in list(texs.items()):
                        if isinstance(v, str) and v in CREATEBIONICS_TEX_FIXES:
                            texs[k] = CREATEBIONICS_TEX_FIXES[v]
                            changed = True
                    # Fix stray #1 face ref when key "1" not in textures
                    fk, fv = first_concrete_tex(texs)
                    if fk and isinstance(obj.get("elements"), list):
                        for el in obj["elements"]:
                            for fobj in (el.get("faces") or {}).values():
                                if isinstance(fobj, dict):
                                    tref = fobj.get("texture")
                                    if isinstance(tref, str) and tref.startswith("#") and tref[1:] not in texs:
                                        fobj["texture"] = f"#{fk}"
                                        changed = True
                if fix_missing_face_refs_and_particle(obj, add_particle=True):
                    changed = True
                if changed:
                    repls[n] = dump_json(obj)
            elif n.startswith("assets/createnuclear/models/"):
                if n.startswith("assets/createnuclear/models/item/") or n == "assets/createnuclear/models/block/reactor/output/item.json":
                    obj = parse_json_bytes(zf.read(n))
                    if isinstance(obj, dict) and ("elements" in obj or "default_anti_radiation" in n or n.endswith("output/item.json")):
                        if fix_missing_face_refs_and_particle(obj, add_particle=True, default_particle="createnuclear:block/reactor/casing"):
                            repls[n] = dump_json(obj)
            elif n.startswith(NEED_PARTICLE_PREFIXES_CREATE):
                raw = zf.read(n)
                obj = parse_json_bytes(raw)
                if not isinstance(obj, dict):
                    continue
                want_part = ("elements" in obj) or (obj.get("loader") == "neoforge:obj") or (b'"#missing"' in raw)
                if want_part and fix_missing_face_refs_and_particle(obj, add_particle=True):
                    repls[n] = dump_json(obj)

    if not repls and not adds and not removals:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds, removals)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} mod, +{len(adds)}/-{len(removals)})")
    return True


def parse_obj_mtl_textures(
    zf: zipfile.ZipFile,
    names: set[str],
    model_id: str,
    repls: dict[str, bytes] | None = None,
) -> list[str]:
    """Read an OBJ's mtllib(s) and return all concrete map_Kd texture IDs."""
    if ":" in model_id:
        ns, rel = model_id.split(":", 1)
    else:
        ns, rel = "minecraft", model_id
    obj_entry = f"assets/{ns}/{rel}"
    if obj_entry not in names:
        return []
    obj_dir = obj_entry.rsplit("/", 1)[0]
    obj_raw = (repls or {}).get(obj_entry) or zf.read(obj_entry)
    obj_txt = obj_raw.decode("utf-8", "replace")
    mtllibs = re.findall(r"(?m)^\s*mtllib\s+(\S+)", obj_txt)
    found: list[str] = []
    seen: set[str] = set()
    for ml in mtllibs:
        mtl_entry = f"{obj_dir}/{ml}"
        if mtl_entry not in names:
            continue
        mtl_raw = (repls or {}).get(mtl_entry) or zf.read(mtl_entry)
        mtl_txt = mtl_raw.decode("utf-8", "replace")
        for m in re.finditer(r"(?m)^\s*map_Kd\s+(.+?)\s*$", mtl_txt):
            val = m.group(1).strip()
            if not val or val.startswith("#") or ":/" in val or ":\\" in val or " " in val:
                continue
            if val not in seen:
                seen.add(val)
                found.append(val)
    return found


def patch_ie_suite_res(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # 1. wall_side_tall_topped.json (#wall -> #wall_side, 57 unresolved -> 0)
        wall = "assets/immersiveengineering/models/block/wall_side_tall_topped.json"
        if wall in names:
            obj = parse_json_bytes(zf.read(wall))
            if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                if obj["textures"].get("particle") == "#wall":
                    obj["textures"]["particle"] = "#wall_side"
                    repls[wall] = dump_json(obj)

        # 2. faraday armor item textures
        faraday_map = {
            "assets/immersiveengineering/models/item/faraday_suit_head.json": (
                "immersiveengineering:item/armor_faraday_helm",
                "immersiveengineering:item/armor_faraday_helmet",
            ),
            "assets/immersiveengineering/models/item/faraday_suit_chest.json": (
                "immersiveengineering:item/armor_faraday_chest",
                "immersiveengineering:item/armor_faraday_chestplate",
            ),
            "assets/immersiveengineering/models/item/faraday_suit_legs.json": (
                "immersiveengineering:item/armor_faraday_legs",
                "immersiveengineering:item/armor_faraday_leggings",
            ),
        }
        for p, (old_t, new_t) in faraday_map.items():
            if p in names:
                obj = parse_json_bytes(zf.read(p))
                if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                    if obj["textures"].get("layer0") == old_t:
                        obj["textures"]["layer0"] = new_t
                        repls[p] = dump_json(obj)

        # 3. IG drum.mtl hardcoded local Windows path
        drum_mtl = "assets/immersivegeology/models/block/multiblock/obj/ballmill/drum.mtl"
        if drum_mtl in names:
            txt = zf.read(drum_mtl).decode("utf-8", "replace")
            new_txt = re.sub(
                r"map_Kd\s+C:/Users/Casper Areskoug/[^\r\n]+",
                "map_Kd immersivegeology:block/multiblock/ballmill/drum",
                txt,
            )
            if new_txt != txt:
                repls[drum_mtl] = new_txt.encode("utf-8")

        # 4. immersivetechnology block/empty.json (#missingno -> iron_block)
        it_empty = "assets/immersivetechnology/models/block/empty.json"
        if it_empty in names:
            obj = parse_json_bytes(zf.read(it_empty))
            if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                if obj["textures"].get("particle") == "#missingno":
                    obj["textures"]["particle"] = "minecraft:block/iron_block"
                    repls[it_empty] = dump_json(obj)

        # 5. immersiveposts block/empty.json missing particle
        ip_empty = "assets/immersiveposts/models/block/empty.json"
        if ip_empty in names:
            obj = parse_json_bytes(zf.read(ip_empty))
            if isinstance(obj, dict):
                texs = obj.setdefault("textures", {})
                if isinstance(texs, dict) and "particle" not in texs:
                    texs["particle"] = "minecraft:block/iron_block"
                    repls[ip_empty] = dump_json(obj)

        # 6. immersivegeology ig_base_item / ig_tool_item + missing toolkit/misc item textures
        for ig_base, def_tex in (
            ("assets/immersivegeology/models/item/base/ig_base_item.json", "minecraft:item/iron_ingot"),
            ("assets/immersivegeology/models/item/base/ig_tool_item.json", "minecraft:item/iron_pickaxe"),
        ):
            if ig_base in names:
                obj = parse_json_bytes(zf.read(ig_base))
                if isinstance(obj, dict):
                    texs = obj.setdefault("textures", {})
                    changed_ig = False
                    if isinstance(texs, dict):
                        if "layer0" not in texs:
                            texs["layer0"] = def_tex
                            changed_ig = True
                        if "particle" not in texs:
                            texs["particle"] = def_tex
                            changed_ig = True
                    if changed_ig:
                        repls[ig_base] = dump_json(obj)

        ig_item_tex_fix = {
            "immersivegeology:item/colored/misc/toolkit_0": "immersivegeology:item/colored/misc/geologist_pick",
            "immersivegeology:item/colored/misc/toolkit_1": "immersivegeology:item/colored/misc/geologist_pick",
            "immersivegeology:item/colored/misc/toolkit_2": "immersivegeology:item/colored/misc/steel_geologist_pick",
            "immersivegeology:item/greyscale/misc": "minecraft:item/iron_ingot",
        }
        for n in sorted(names):
            if n.startswith("assets/immersivegeology/models/item/") and n.endswith(".json") and n not in repls:
                raw = zf.read(n)
                if b"colored/misc/toolkit_" in raw or b"greyscale/misc" in raw:
                    obj = parse_json_bytes(raw)
                    if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                        ch = False
                        for k, v in list(obj["textures"].items()):
                            if v in ig_item_tex_fix:
                                obj["textures"][k] = ig_item_tex_fix[v]
                                ch = True
                        if ch:
                            repls[n] = dump_json(obj)

        # 6b. IE powerpack.mtl: replace shield_patterns-sheet texture with powerpack sprite
        pp_mtl = "assets/immersiveengineering/models/item/powerpack.mtl"
        if pp_mtl in names:
            txt = zf.read(pp_mtl).decode("utf-8", "replace")
            new_txt = txt.replace("map_Kd minecraft:entity/shield/base", "map_Kd immersiveengineering:item/powerpack")
            if new_txt != txt:
                repls[pp_mtl] = new_txt.encode("utf-8")

        # 7. immersivepetroleum projector item textures + alias models/lubricator & pumpjack_armature under block/
        ip_atlas_aliases = {
            "immersivepetroleum:models/lubricator": "immersivepetroleum:block/ip_models/lubricator",
            "immersivepetroleum:models/pumpjack_armature": "immersivepetroleum:block/ip_models/pumpjack_armature",
        }
        if "assets/minecraft/atlases/blocks.json" in names:
            ba_obj = parse_json_bytes(zf.read("assets/minecraft/atlases/blocks.json"))
            if isinstance(ba_obj, dict):
                ba_changed = False
                srcs = ba_obj.setdefault("sources", [])
                ex_pairs = {(s.get("resource"), s.get("sprite")) for s in srcs if isinstance(s, dict) and s.get("type") in ("single", "minecraft:single")}
                for res_id, spr_id in sorted(ip_atlas_aliases.items()):
                    if (res_id, spr_id) not in ex_pairs:
                        srcs.append({"type": "minecraft:single", "resource": res_id, "sprite": spr_id})
                        ba_changed = True
                if ba_changed:
                    repls["assets/minecraft/atlases/blocks.json"] = dump_json(ba_obj)

        for n in sorted(names):
            if not n.startswith("assets/immersivepetroleum/models/") or not n.endswith(".json"):
                continue
            raw = zf.read(n)
            if any(k in raw for k in (b"immersivepetroleum:item/projector_", b"immersivepetroleum:models/lubricator", b"immersivepetroleum:models/pumpjack_armature")):
                obj = parse_json_bytes(raw)
                if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                    changed = False
                    for k, v in list(obj["textures"].items()):
                        if isinstance(v, str) and v.startswith("immersivepetroleum:item/projector_"):
                            obj["textures"][k] = "immersivepetroleum:projectors/projector"
                            changed = True
                        elif isinstance(v, str) and v in ip_atlas_aliases:
                            obj["textures"][k] = ip_atlas_aliases[v]
                            changed = True
                    if changed:
                        repls[n] = dump_json(obj)

        # 8. IG 762 tfc_* compat models: remap uninstalled tfc:block/rock/raw/* & smooth_sandstone -> vanilla stones
        for n in sorted(names):
            if not n.startswith("assets/immersivegeology/models/") or not n.endswith(".json") or n in repls:
                continue
            raw = zf.read(n)
            if b"tfc:block/rock/raw/" not in raw and b"minecraft:block/smooth_sandstone" not in raw:
                continue
            obj = parse_json_bytes(raw)
            if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                changed = False
                for k, v in list(obj["textures"].items()):
                    if isinstance(v, str) and v in TFC_ROCK_TO_VANILLA:
                        obj["textures"][k] = TFC_ROCK_TO_VANILLA[v]
                        changed = True
                if changed:
                    repls[n] = dump_json(obj)

        # 9. neoforge:obj JSON models (including nested inner_model split/mirrored wrappers) + missing particle
        atlas_sprites: set[str] = set()
        if "assets/minecraft/atlases/blocks.json" in names:
            ba_raw = repls.get("assets/minecraft/atlases/blocks.json") or zf.read("assets/minecraft/atlases/blocks.json")
            ba = parse_json_bytes(ba_raw)
            if isinstance(ba, dict):
                for s in ba.get("sources", []):
                    if isinstance(s, dict) and s.get("type") in ("single", "minecraft:single"):
                        sp = s.get("sprite") or s.get("resource")
                        if isinstance(sp, str):
                            atlas_sprites.add(sp)
        obj_namespaces = (
            "assets/immersiveengineering/models/",
            "assets/immersivetechnology/models/",
            "assets/immersivegeology/models/",
            "assets/immersivepetroleum/models/",
            "assets/immersiveconvergence/models/",
            "assets/engineered_schematics/models/",
            "assets/more_immersive_wires/models/",
        )

        def populate_obj_node(node: dict) -> tuple[bool, str | None]:
            """Populate OBJ map_Kd textures + particle recursively (handles inner_model split/mirror)."""
            ch = False
            first_tex: str | None = None
            inner = node.get("inner_model")
            if isinstance(inner, dict):
                ich, ift = populate_obj_node(inner)
                ch |= ich
                if ift and not first_tex:
                    first_tex = ift
            loader = node.get("loader")
            if loader in ("neoforge:obj", "immersiveengineering:ie_obj"):
                mdl_ref = node.get("model")
                if isinstance(mdl_ref, str):
                    mtl_texs = parse_obj_mtl_textures(zf, names, mdl_ref, repls)
                    if mtl_texs:
                        texs = node.get("textures")
                        if not isinstance(texs, dict):
                            texs = {}
                            node["textures"] = texs
                        for mt in mtl_texs:
                            if ":" in mt:
                                mns, mpath = mt.split(":", 1)
                            else:
                                mns, mpath = "minecraft", mt
                            if mns == "minecraft" or mt in atlas_sprites or f"assets/{mns}/textures/{mpath}.png" in names:
                                if mt not in texs:
                                    texs[mt] = mt
                                    ch = True
                                if not first_tex:
                                    first_tex = mt
            elif loader == "immersiveengineering:models/conveyor":
                texs = node.get("textures")
                if not isinstance(texs, dict):
                    texs = {}
                    node["textures"] = texs
                if "particle" not in texs:
                    texs["particle"] = "immersiveengineering:block/conveyor/conveyor"
                    ch = True
                first_tex = first_tex or "immersiveengineering:block/conveyor/conveyor"
            elif loader == "immersiveconvergence:conf_sides":
                base_name = node.get("base_name")
                if isinstance(base_name, str):
                    texs = node.get("textures")
                    if not isinstance(texs, dict):
                        texs = {}
                        node["textures"] = texs
                    if "particle" not in texs:
                        cand = f"{base_name}_side"
                        mns, mpath = cand.split(":", 1) if ":" in cand else ("minecraft", cand)
                        texs["particle"] = cand if f"assets/{mns}/textures/{mpath}.png" in names else "minecraft:block/iron_block"
                        ch = True
                    first_tex = first_tex or texs.get("particle")
            texs = node.get("textures")
            if isinstance(texs, dict):
                _, fv = first_concrete_tex(texs)
                if fv and not first_tex:
                    first_tex = fv
                if "particle" not in texs and first_tex and (
                    "elements" in node or loader in ("neoforge:obj", "immersiveengineering:ie_obj") or isinstance(inner, dict)
                ):
                    texs["particle"] = first_tex
                    ch = True
            elif first_tex and isinstance(inner, dict):
                node["textures"] = {"particle": first_tex}
                ch = True
            return ch, first_tex

        for n in sorted(names):
            if not n.startswith(obj_namespaces) or not n.endswith(".json"):
                continue
            raw = repls.get(n) or zf.read(n)
            obj = parse_json_bytes(raw)
            if not isinstance(obj, dict):
                continue
            changed, _ = populate_obj_node(obj)
            if n.startswith("assets/more_immersive_wires/models/item/"):
                texs = obj.get("textures")
                if not isinstance(texs, dict):
                    if obj.get("parent") or obj.get("loader"):
                        obj["textures"] = {"particle": "minecraft:block/iron_block"}
                        changed = True
                elif "particle" not in texs:
                    _, fv = first_concrete_tex(texs)
                    texs["particle"] = fv or "minecraft:block/iron_block"
                    changed = True
            if changed:
                repls[n] = dump_json(obj)

    if not repls:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def patch_dramaticdoors(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for n in sorted(names):
            if not n.startswith("assets/dramaticdoors/models/item/") or not n.endswith(".json"):
                continue
            obj = parse_json_bytes(zf.read(n))
            if not isinstance(obj, dict):
                continue
            texs = obj.get("textures")
            if not isinstance(texs, dict):
                continue
            changed = False
            for k, v in list(texs.items()):
                if not isinstance(v, str) or not v.startswith("dramaticdoors:item/"):
                    continue
                rel = v.split(":", 1)[1]
                if f"assets/dramaticdoors/textures/{rel}.png" in names:
                    continue
                # Try swapping short_ <-> tall_
                base = rel.rsplit("/", 1)[-1]
                parent_dir = rel.rsplit("/", 1)[0] + "/" if "/" in rel else ""
                cand = None
                if base.startswith("short_"):
                    alt = f"{parent_dir}tall_{base[6:]}"
                    if f"assets/dramaticdoors/textures/{alt}.png" in names:
                        cand = f"dramaticdoors:{alt}"
                elif base.startswith("tall_"):
                    alt = f"{parent_dir}short_{base[5:]}"
                    if f"assets/dramaticdoors/textures/{alt}.png" in names:
                        cand = f"dramaticdoors:{alt}"
                texs[k] = cand or "minecraft:item/oak_door"
                changed = True
            if changed:
                repls[n] = dump_json(obj)
    if not repls:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} door item models)")
    return True


def patch_arphex(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        egg_payload = dump_json({"parent": "minecraft:item/template_spawn_egg"})
        for egg in ARPHEX_MISSING_SPAWN_EGGS:
            p = f"assets/arphex/models/item/{egg}.json"
            if p not in names:
                adds[p] = egg_payload
        for n in sorted(names):
            if n.startswith("assets/arphex/textures/item/") and n.endswith("_anim.png.mcmeta"):
                obj = parse_json_bytes(zf.read(n))
                if isinstance(obj, dict) and isinstance(obj.get("animation"), dict):
                    anim = obj["animation"]
                    if anim.get("frames") == [0, 1, 2, 3, 4]:
                        del anim["frames"]
                        repls[n] = dump_json(obj)
    if not repls and not adds:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} mcmeta, +{len(adds)} spawn eggs)")
    return True


def patch_epic_knights(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # 1. Remove missing antiquelegacy singles from shield_patterns.json
        sp = "assets/minecraft/atlases/shield_patterns.json"
        if sp in names:
            obj = parse_json_bytes(zf.read(sp))
            if isinstance(obj, dict) and isinstance(obj.get("sources"), list):
                new_src = [
                    s for s in obj["sources"]
                    if not (isinstance(s, dict) and str(s.get("resource", "")).startswith("antiquelegacy:"))
                ]
                if len(new_src) != len(obj["sources"]):
                    obj["sources"] = new_src
                    repls[sp] = dump_json(obj)

        # 2. dark_plackart_decoration missing magistuarmoryaddon texture
        dp = "assets/magistuarmory/models/item/dark_plackart_decoration.json"
        if dp in names:
            obj = parse_json_bytes(zf.read(dp))
            if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                if obj["textures"].get("layer0") == "magistuarmoryaddon:item/dark_plackart_decoration":
                    obj["textures"]["layer0"] = "minecraft:item/iron_chestplate"
                    repls[dp] = dump_json(obj)

        # 3. cat_ears_decoration missing item def
        ce = "assets/magistuarmory/items/cat_ears_decoration.json"
        if ce not in names:
            adds[ce] = dump_json({"model": {"type": "minecraft:model", "model": "minecraft:item/leather_helmet"}})

        # 4. Missing particle on club, barbedclub, standard
        for n in sorted(names):
            if n.startswith("assets/magistuarmory/models/item/") and n.endswith(".json") and n not in repls:
                obj = parse_json_bytes(zf.read(n))
                if not isinstance(obj, dict):
                    continue
                if n == "assets/magistuarmory/models/item/standard.json":
                    texs = obj.get("textures")
                    if not isinstance(texs, dict):
                        obj["textures"] = {"particle": "minecraft:item/stick"}
                        repls[n] = dump_json(obj)
                    elif "particle" not in texs:
                        texs["particle"] = "minecraft:item/stick"
                        repls[n] = dump_json(obj)
                elif "elements" in obj:
                    if fix_missing_face_refs_and_particle(obj, add_particle=True, default_particle="minecraft:item/stick"):
                        repls[n] = dump_json(obj)

    if not repls and not adds:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} mod, +{len(adds)} add)")
    return True


def patch_cluttered_res(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for n in sorted(zf.namelist()):
            if not n.startswith("assets/cluttered/models/") or not n.endswith(".json"):
                continue
            obj = parse_json_bytes(zf.read(n))
            if isinstance(obj, dict) and "elements" in obj:
                if fix_missing_face_refs_and_particle(obj, add_particle=True):
                    repls[n] = dump_json(obj)
    if not repls:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} particle fixes)")
    return True


def patch_macabre(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    tex_remaps = {
        "macabre:entities/grafted_catalyst": "macabre:block/1",
        "macabre:entities/altar_messiah": "macabre:block/1",
        "macabre:entities/prayer_altar": "macabre:block/1",
        "item/gomoriahandsitem": "macabre:item/gomoriahandsitem",
        "minecraft:item/gomoriahandsitem": "macabre:item/gomoriahandsitem",
        "item/valamongutwhip": "macabre:item/valamongutwhip",
        "minecraft:item/valamongutwhip": "macabre:item/valamongutwhip",
        "valamonsickle:item/valamon": "macabre:item/valamonsickle",
        "item/morphegor": "macabre:item/valamonaxe",
        "minecraft:item/morphegor": "macabre:item/valamonaxe",
        "item/grossbow": "macabre:item/valamonaxe",
        "minecraft:item/grossbow": "macabre:item/valamonaxe",
        "item/gargamawshield": "macabre:item/valamonaxe",
        "minecraft:item/gargamawshield": "macabre:item/valamonaxe",
        "item/shotorgan": "macabre:item/valamonheart",
        "minecraft:item/shotorgan": "macabre:item/valamonheart",
        "item/morphegorspear": "macabre:item/valamonaxe",
        "minecraft:item/morphegorspear": "macabre:item/valamonaxe",
        "item/cursedwings": "macabre:item/valamonarmor",
        "minecraft:item/cursedwings": "macabre:item/valamonarmor",
    }
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for item_id in MACABRE_DELETED_ITEMS:
            p = f"assets/macabre/items/{item_id}.json"
            if p not in names:
                adds[p] = dump_json({"model": {"type": "minecraft:model", "model": "minecraft:item/barrier"}})
        for n in sorted(names):
            if not n.startswith("assets/macabre/models/") or not n.endswith(".json"):
                continue
            obj = parse_json_bytes(zf.read(n))
            if not isinstance(obj, dict):
                continue
            changed = False
            texs = obj.get("textures")
            if isinstance(texs, dict):
                for k, v in list(texs.items()):
                    if isinstance(v, str) and v in tex_remaps:
                        texs[k] = tex_remaps[v]
                        changed = True
                if ("elements" in obj or "/displaysettings/" in n) and texs and "particle" not in texs:
                    _, fv = first_concrete_tex(texs)
                    if fv:
                        texs["particle"] = fv
                        changed = True
            elif "/displaysettings/" in n and "textures" not in obj:
                obj["textures"] = {"particle": "macabre:block/1"}
                changed = True
            if changed:
                repls[n] = dump_json(obj)
    if not repls and not adds:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} mod, +{len(adds)} add)")
    return True


def patch_forbidden_arcanus(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for p, repl_tex in (
            ("assets/forbidden_arcanus/models/block/black_hole.json", "minecraft:block/obsidian"),
            ("assets/forbidden_arcanus/models/block/clibano_main_part.json", "forbidden_arcanus:block/darkstone"),
            ("assets/forbidden_arcanus/models/block/upwind.json", "minecraft:block/white_wool"),
        ):
            if p in names:
                obj = parse_json_bytes(zf.read(p))
                if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                    cur = obj["textures"].get("particle")
                    if isinstance(cur, str) and cur.startswith("forbidden_arcanus:block/") and f"assets/forbidden_arcanus/textures/{cur.split(':',1)[1]}.png" not in names:
                        obj["textures"]["particle"] = repl_tex
                        repls[p] = dump_json(obj)
        for n in sorted(names):
            if n.startswith("assets/forbidden_arcanus/models/block/arcane_polished_darkstone_pillar") and n.endswith(".json"):
                obj = parse_json_bytes(zf.read(n))
                if isinstance(obj, dict) and obj.get("parent") in ("block/cube_all", "minecraft:block/cube_all"):
                    if "elements" in obj and (not isinstance(obj.get("textures"), dict) or "all" not in obj["textures"]):
                        obj["parent"] = "minecraft:block/block"
                        repls[n] = dump_json(obj)
    if not repls:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def patch_spelunkery_res(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for n in sorted(zf.namelist()):
            if not n.startswith("assets/spelunkery/models/") or not n.endswith(".json"):
                continue
            obj = parse_json_bytes(zf.read(n))
            if not isinstance(obj, dict):
                continue
            changed = False
            if obj.get("parent") in ("block/cube_all", "minecraft:block/cube_all"):
                texs = obj.get("textures")
                if "elements" in obj and (not isinstance(texs, dict) or "all" not in texs):
                    obj["parent"] = "minecraft:block/block"
                    changed = True
            if "elements" in obj and fix_missing_face_refs_and_particle(obj, add_particle=True):
                changed = True
            if changed:
                repls[n] = dump_json(obj)
    if not repls:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def patch_ae2_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        p1 = "assets/appex/models/item/experience_access_terminal.json"
        if p1 in names:
            obj = parse_json_bytes(zf.read(p1))
            if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                changed = False
                for k, v in list(obj["textures"].items()):
                    if v == "appex:itemexperience_access_terminal":
                        obj["textures"][k] = "appex:part/experience_access_terminal_dark"
                        changed = True
                if changed:
                    repls[p1] = dump_json(obj)
        p2 = "assets/appex/models/item/experience_converter.json"
        if p2 in names:
            obj = parse_json_bytes(zf.read(p2))
            if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                if obj["textures"].get("particle") == "appex:block/experience_converter":
                    obj["textures"]["particle"] = "appex:block/experience_converter_cup"
                    repls[p2] = dump_json(obj)
        p3 = "assets/experiencelib/models/block/experience.json"
        if p3 in names:
            obj = parse_json_bytes(zf.read(p3))
            if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                if obj["textures"].get("particle") == "experiencelib:block/experience_still":
                    obj["textures"]["particle"] = "minecraft:block/water_still"
                    repls[p3] = dump_json(obj)
        for n in sorted(names):
            if n.startswith("assets/schematicenergistics/models/") and n.endswith(".json"):
                obj = parse_json_bytes(zf.read(n))
                if isinstance(obj, dict) and "elements" in obj:
                    if fix_missing_face_refs_and_particle(obj, add_particle=True):
                        repls[n] = dump_json(obj)
    if not repls:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def patch_storagenetwork(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    p = "assets/storagenetwork/models/item/network_book.json"
    with zipfile.ZipFile(jar_path, "r") as zf:
        if p in zf.namelist():
            obj = parse_json_bytes(zf.read(p))
            if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                if obj["textures"].get("layer0") == "storagenetwork:items/network_book":
                    obj["textures"]["layer0"] = "minecraft:item/book"
                    repls[p] = dump_json(obj)
    if not repls:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def patch_iceandfire(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        p1 = "assets/iceandfire/models/item/pixie_jar_5.json"
        if p1 in names:
            obj = parse_json_bytes(zf.read(p1))
            if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                if obj["textures"].get("layer0") == "iceandfire:item/jar_5":
                    cand = "iceandfire:item/pixie_jar_empty" if "assets/iceandfire/textures/item/pixie_jar_empty.png" in names else "minecraft:item/glass_bottle"
                    obj["textures"]["layer0"] = cand
                    repls[p1] = dump_json(obj)
        for blk in ("copper_block", "copper_ore"):
            p = f"assets/iceandfire/models/item/{blk}.json"
            if p in names:
                obj = parse_json_bytes(zf.read(p))
                if isinstance(obj, dict) and obj.get("parent") == f"iceandfire:block/{blk}":
                    obj["parent"] = f"minecraft:block/{blk}"
                    repls[p] = dump_json(obj)
    if not repls:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def patch_cc_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        goggles = "assets/advancedperipherals/models/item/ar_goggles.json"
        if goggles in names:
            obj = parse_json_bytes(zf.read(goggles))
            if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                if obj["textures"].get("layer0") == "advancedperipherals:item/ar_goggles":
                    obj["textures"]["layer0"] = "minecraft:item/spyglass"
                    repls[goggles] = dump_json(obj)
        ri_blk = "assets/advancedperipherals/models/block/redstone_integrator.json"
        if ri_blk not in names and "assets/advancedperipherals/textures/block/redstone_integrator_front.png" in names:
            adds[ri_blk] = dump_json({
                "parent": "minecraft:block/cube",
                "textures": {
                    "particle": "advancedperipherals:block/redstone_integrator_side",
                    "down": "advancedperipherals:block/redstone_integrator_bottom",
                    "up": "advancedperipherals:block/redstone_integrator_top",
                    "north": "advancedperipherals:block/redstone_integrator_front",
                    "south": "advancedperipherals:block/redstone_integrator_side",
                    "east": "advancedperipherals:block/redstone_integrator_side",
                    "west": "advancedperipherals:block/redstone_integrator_side",
                },
            })
        ar_blk = "assets/advancedperipherals/models/block/ar_controller.json"
        if ar_blk not in names:
            adds[ar_blk] = dump_json({
                "parent": "minecraft:block/cube_all",
                "textures": {"all": "advancedperipherals:block/redstone_integrator_side"},
            })
    if not repls and not adds:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls, adds)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} mod, +{len(adds)} add)")
    return True


def patch_farmersdelight(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for n in sorted(zf.namelist()):
            if n.startswith("assets/mynethersdelight/models/block/powdery_fence_") and n.endswith(".json"):
                obj = parse_json_bytes(zf.read(n))
                if isinstance(obj, dict) and isinstance(obj.get("textures"), dict):
                    if "particle" not in obj["textures"] and isinstance(obj["textures"].get("texture"), str):
                        obj["textures"]["particle"] = obj["textures"]["texture"]
                        repls[n] = dump_json(obj)
    if not repls:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} ({len(repls)} files)")
    return True


def patch_worldgen_suite(jar_path: Path, apply: bool) -> bool:
    adds: dict[str, bytes] = {}
    egg_payload = dump_json({"parent": "minecraft:item/template_spawn_egg"})
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for egg in BLOXYS_MISSING_SPAWN_EGGS:
            p = f"assets/bloxysstructures/models/item/{egg}.json"
            if p not in names:
                adds[p] = egg_payload
    if not adds:
        print(f"[v18-res] {jar_path.name}: OK")
        return False
    if apply:
        rewrite_jar(jar_path, {}, adds)
    print(f"[v18-res] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} (+{len(adds)} spawn eggs)")
    return True


DISPATCH = {
    "AntiqueAtlas-Suite-26.4.jar": patch_antique_atlas,
    "Mekanism-Suite-26.4.jar": patch_mekanism_suite,
    "hexerei-26.4.jar": patch_hexerei,
    "Create-Suite-26.4.jar": patch_create_suite_res,
    "ImmersiveEngineering-Suite-26.4.jar": patch_ie_suite_res,
    "dramaticdoors-26.4.jar": patch_dramaticdoors,
    "arphex-26.4.jar": patch_arphex,
    "epic-knights-26.4.jar": patch_epic_knights,
    "cluttered-26.4.jar": patch_cluttered_res,
    "macabre-26.4.jar": patch_macabre,
    "forbidden_arcanus-26.4.jar": patch_forbidden_arcanus,
    "spelunkery-26.4.jar": patch_spelunkery_res,
    "AE2-Suite-26.4.jar": patch_ae2_suite,
    "StorageNetwork-Suite-26.4.jar": patch_storagenetwork,
    "IceAndFire-Suite-26.4.jar": patch_iceandfire,
    "CC-Suite-26.4.jar": patch_cc_suite,
    "FarmersDelight-Suite-26.4.jar": patch_farmersdelight,
    "Worldgen-Suite-26.4.jar": patch_worldgen_suite,
}


def collect_targets(paths: list[str]) -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name in DISPATCH:
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append((p.name, p))
        elif p.is_dir():
            for name in DISPATCH:
                cand = p / name
                if cand.is_file():
                    rp = cand.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        found.append((name, cand))
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("--asm-dir", default=None, help="Accepted as a no-op for CLI parity")
    ap.add_argument("targets", nargs="+")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print("[v18-res] ERROR: no matching target JARs found", file=sys.stderr)
        return 2

    pending = False
    try:
        for name, path in targets:
            pending |= DISPATCH[name](path, args.apply)
    except Exception as exc:
        print(f"[v18-res] ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check and pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
