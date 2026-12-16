#!/usr/bin/env python3
"""Populate the OalgoCraft item-age table from the pack registry and gear spec.

Run after refreshing _build/registry/items.txt. Existing dimension and exemption
configuration is preserved; every registered namespace gets an explicit age.
Unknown/new namespaces fail closed to Age 16 until they are reviewed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGES_FILE = ROOT / "config" / "oalgocraft" / "ages.json"
REGISTRY_FILE = ROOT / "_build" / "registry" / "items.txt"
GEAR_FILE = ROOT / "scripts" / "gear_spec.json"

AGE_KEYS = [
    "primitive", "stone", "copper", "bronze", "iron", "medieval",
    "renaissance", "industrial", "electrical", "atomic", "futuristic",
    "cosmic", "divine", "dimensional", "oblivion", "singularity",
]

# The age of the main progression content from each mod. Dependencies and
# decorative mods are placed in the earliest age where their content is useful.
# Anything absent here is still explicitly assigned by the fail-closed default.
NAMESPACE_AGE = {
    "minecraft": 1, "oalgocraft": 16, "kubejs": 16,
    "ftbquests": 1, "ftblibrary": 1, "ftbteams": 1, "ftbxmodcompat": 1,
    "patchouli": 1, "guideme": 1, "jei": 1, "jade": 1, "antiqueatlas": 1,
    "twigs": 1, "spearsmod": 1, "simple_flint_tools": 1,
    "notreepunchingremastered": 1, "primity": 1, "naturalist": 1,
    "wildernature": 1, "toughasnails": 1, "comforts": 1,
    "ecologics": 1, "autumnity": 1, "buzzier_bees": 1,
    "crittersandcompanions": 1, "species": 1, "rottencreatures": 1,
    "alexsmobs": 2, "cluttered": 1, "beachparty": 1,
    "bloomingnature": 1, "environmental": 2, "meadow": 2,
    "farm_and_charm": 2, "farmersdelight": 2, "brewinandchewin": 2,
    "corn_delight": 2, "minersdelight": 2, "neapolitan": 2,
    "rusticdelight": 2, "fruitsdelight": 2, "aquaculture": 2,
    "aquaculturedelight": 2, "oceansdelight": 2, "ends_delight": 6,
    "nourished": 1, "spelunkery": 3, "ironfurnaces": 3,
    "justhammers": 2, "supplementaries": 2, "suppsquared": 2,
    "handcrafted": 2, "another_furniture": 2, "quark": 2,
    "chipped": 2, "rechiseled": 2, "framedblocks": 2,
    "dramaticdoors": 2, "connectedglass": 2, "interiors": 2,
    "mcwbridges": 2, "mcwdoors": 2, "mcwfences": 2,
    "mcwfurnitures": 2, "mcwlights": 2, "mcwpaths": 2,
    "mcwroofs": 2, "mcwstairs": 2, "mcwtrpdoors": 2,
    "mcwwindows": 2, "constructionstick": 2, "copycats": 8,
    "farmingforblockheads": 2, "botanypots": 3, "botanypotstiers": 3,
    "torchmaster": 3, "trashcans": 3, "gravestone": 1,
    "lootr": 1, "waystones": 6, "the_bumblezone": 4,
    "productivebees": 4, "magistuarmory": 6, "block_factorys_bosses": 4,
    "aether": 5, "deep_aether": 5, "artifacts": 5,
    "mowziesmobs": 5, "guardvillagers": 6, "simplyswords": 6,
    "immersive_armors": 6, "armoroftheages": 6, "undergarden": 6,
    "bloxysstructures": 5, "battletowers": 5,
    "ars_nouveau": 7, "ars_additions": 7, "ars_ocultas": 7,
    "arseng": 7, "irons_spellbooks": 7, "voicespells": 7, "eidolon_repraised": 7,
    "hexerei": 7, "forbidden_arcanus": 7, "malum": 7,
    "wands": 7, "occultism": 13, "goety": 15,
    "create": 8, "railways": 8, "createbigcannons": 8,
    "tfmg": 8, "immersiveengineering": 8, "pneumaticcraft": 8,
    "sophisticatedstorage": 8, "sophisticatedbackpacks": 8,
    "sophisticatedcore": 8, "storagedrawers": 8, "storagenetwork": 8,
    "immersive_aircraft": 8, "pointblank": 8,
    "create_enchantment_industry": 8, "createdieselgenerators": 8,
    "createdeco": 8, "bellsandwhistles": 8, "create_connected": 8,
    "create_dragons_plus": 8, "create_jetpack": 8,
    "create_mechanical_extruder": 8, "create_power_loader": 8,
    "create_things_and_misc": 8, "create_train_parts": 8,
    "createoreexcavation": 8, "createrailwaysnavigator": 8,
    "createsifter": 8, "mechanicals": 8, "immersive_machinery": 8,
    "createaddition": 9, "powah": 9, "enderio": 9,
    "powergrid": 9, "chemica": 9,   # Create: Power Grid; Chemica (chemistry on top of TFMG's Age 8 oil and steel)
    "refinedstorage": 9, "oritech": 9,
    "functionalstorage": 9, "toms_storage": 9, "merequester": 9,
    "simplemagnets": 9, "chunkloaders": 9,
    "mekanism": 10, "mekanismgenerators": 10, "mekanismtools": 10,
    "mekanismadditions": 10, "createnuclear": 10,
    # Mekanism addons (pass 5): storage and processing follow Mekanism; the Ad Astra ores need the rockets of Age 11;
    # Mekanism Extras' Absolute to Infinite tiers sit above Mekanism's Ultimate tier
    "refinedstorage_mekanism_integration": 10, "moremekanismprocessing": 10, "toughasmekanism": 10,
    "mekanismaaa": 11, "mekanism_extras": 12,
    # pass 5 (from the mod research): Bronze is the Bronze Age's own bronze, Create: Bionics are Create-built robots
    # of the Futuristic Age, Nature's Aura is the Divine Age's nature magic
    "bronze": 4, "createbionics": 11, "naturesaura": 13,
    # Create add-ons (Create Aeronautics and the add-on batches): Create's Age 8; electric ones 9, nuclear and ender 10
    "aeroencasedpipe": 8, "aeronautics": 8, "aeronautics_dyeable_components": 8, "aeronautics_utility_objects": 8,
    "aeroworks": 8, "azimuth": 8, "ballastmod": 8, "bits_n_bobs": 8, "cgs": 8, "cmpackagecouriers": 8, "cms": 8,
    "create_aeronautics_automated_logistics": 8, "create_aeronautics_throwable_rope_connector": 8,
    "create_aeronautics_toolgun": 8, "create_better_motors": 9, "create_connected_encased": 8,
    "create_flight_control": 8, "create_hypertube": 8, "create_integrated_farming": 8,
    "create_mechanical_chicken": 8, "create_mechanical_spawner": 8, "create_mixed_casing": 8,
    "create_mobile_packages": 8, "create_new_age": 9, "create_radar": 8, "create_sa": 8, "create_security": 8,
    "create_simulated_additions": 8, "create_tweaked_controllers": 8, "createadditionallogistics": 8,
    "createaerophysicsgantry": 8, "createatomic": 10, "createcasing": 8, "createcobblestone": 8,
    "createcopycatcasing": 8, "createendergateway": 10, "createendertransmission": 9, "createfactorycontroller": 8,
    "createfood": 8, "createframed": 8, "createlazytick": 8, "createlogisticscontrol": 8, "createmetallurgy": 8,
    "createmetalogistics": 8, "createmoregirder": 8, "createphotomovement": 9, "createprism": 8,
    "createpropulsion": 8, "createshufflefilter": 8, "createsolar": 9, "createstockbridge": 11, "createterminal": 9,
    "createthrusters": 8, "createutilities": 8, "crowns": 10, "ctl": 8, "deployer": 8, "direct_chute": 8,
    "dndecor": 8, "dyeable_ropes": 8, "electroenergetics": 9, "extendedwrenches": 8, "extra_gauges": 8,
    "fluidlogistics": 8, "garnished_additions": 8, "linearbearing": 8, "mechanical_botany": 8, "ntgl": 8,
    "numismatics": 8, "offroad": 8, "pantographsandwires": 9, "pretty_in_pink": 8, "ratatouille": 8,
    "rechiseledcreate": 8, "s_a_b": 8, "sim_copycats": 8, "simulated": 8, "sliceanddice": 8, "solarpunk": 8,
    "steampowered": 8, "tracksta": 8, "trading_floor": 8, "trainutilities": 8, "turbines": 8, "unionlib": 5,
    "vintage": 8,
    "industrialforegoing": 10, "deeperdarker": 10, "enderscape": 10,
    "ad_astra": 11, "computercraft": 11, "advancedperipherals": 11,
    "ae2": 11, "ironjetpacks": 11, "cccbridge": 11,
    "ae2wtlib": 11, "sfm": 11, "extendedae": 12,
    "advanced_ae": 12, "appmek": 12, "eternal_starlight": 12,
    "draconicevolution": 14, "rftoolsbase": 14,
    "rftoolsutility": 14, "xnet": 14,
    "mysticalagriculture": 13, "mysticalagradditions": 13,
    "relics": 13, "cataclysm": 15, "cataclysm_spellbooks": 15,
    "avaritia": 16, "bosses_of_mass_destruction": 12,
    "mutantmonsters": 6, "weeping_angels": 15,
    "biomesoplenty": 4, "atmospheric": 4, "upgrade_aquatic": 3,
    "galosphere": 3, "hybrid_aquatic": 3, "garnished": 5,
    "fruitsdelight": 2, "summoningrituals": 13,
    "productivelib": 4, "libraryferret": 7, "hapi": 2,
    "moonlight": 2, "dragonlib": 4, "irons_lib": 7,
    "aces_spell_utils": 15, "modonomicon": 7,
    "cookingforblockheads": 2, "botanypotstiers": 3,
    "effortlessbuilding": 2, "itemcollectors": 3,
    "advancednetherite": 14, "amendments": 2, "aquamirae": 6,
    "born_in_chaos_v1": 10, "creeperoverhaul": 2, "dndesires": 2,
    "endermanoverhaul": 10, "expandeddelight": 2, "friendsandfoes": 2,
    "herbalbrews": 2, "legendary_monsters": 6, "mynethersdelight": 6,
    "sereneseasons": 2, "vinery": 2,
    # QoL / class / performance mods added in the 2026-12 pass
    "naturescompass": 3, "explorerscompass": 5, "pingwheel": 1, "puffish_skills": 1,
    "puffish_attributes": 1, "almanac": 1, "letmedespawn": 1, "particle_core": 1,
    "smartbounds": 1, "enchdesc": 1, "overflowingbars": 1, "leavesbegone": 1,
    "alternate_current": 1,
    # Tinkers' Construct 1.21.1 unofficial port (modernfoundry): Ages 3-16
    "modernfoundry": 3,
}

# Backpacks are a core QoL item: the basic one comes early and every tier follows the metal of its Age.
# Upgrades follow the same ladder (basic -> advanced -> automation). Anything not listed keeps the
# namespace age (8). The infinity/omega items are creative-only and stay at 16.
BACKPACK = "sophisticatedbackpacks:"
BACKPACK_AGES = {
    2: ["backpack", "upgrade_base", "pickup_upgrade", "filter_upgrade", "crafting_upgrade", "feeding_upgrade",
        "sleeping_upgrade", "stack_upgrade_starter_tier", "deposit_upgrade", "restock_upgrade", "refill_upgrade",
        "jukebox_upgrade", "stack_downgrade_tier_1", "stack_downgrade_tier_2", "stack_downgrade_tier_3"],
    3: ["copper_backpack", "magnet_upgrade", "compacting_upgrade", "void_upgrade", "smelting_upgrade",
        "smoking_upgrade", "blasting_upgrade", "stack_upgrade_tier_1", "anvil_upgrade", "tool_swapper_upgrade",
        "stonecutter_upgrade", "chipped/alchemy_bench_upgrade", "chipped/botanist_workbench_upgrade",
        "chipped/carpenters_table_upgrade", "chipped/glassblower_upgrade", "chipped/loom_table_upgrade",
        "chipped/mason_table_upgrade", "chipped/tinkering_table_upgrade",
        "stack_upgrade_starter_tier_to_tier_1_conversion"],
    5: ["iron_backpack", "stack_upgrade_tier_2", "advanced_pickup_upgrade", "advanced_filter_upgrade",
        "advanced_magnet_upgrade", "advanced_feeding_upgrade", "advanced_compacting_upgrade", "advanced_void_upgrade",
        "advanced_refill_upgrade", "advanced_restock_upgrade", "advanced_deposit_upgrade",
        "advanced_tool_swapper_upgrade", "advanced_jukebox_upgrade", "auto_smelting_upgrade", "auto_smoking_upgrade",
        "auto_blasting_upgrade", "pump_upgrade", "alchemy_upgrade", "smithing_upgrade", "tank_upgrade",
        "stack_upgrade_tier_1_to_tier_2_conversion", "stack_upgrade_starter_tier_to_tier_2_conversion"],
    6: ["gold_backpack", "stack_upgrade_tier_3", "advanced_pump_upgrade", "advanced_alchemy_upgrade",
        "mob_catcher_upgrade", "xp_pump_upgrade", "stack_upgrade_tier_2_to_tier_3_conversion",
        "stack_upgrade_starter_tier_to_tier_3_conversion"],
    7: ["diamond_backpack", "stack_upgrade_tier_4", "inception_upgrade", "everlasting_upgrade",
        "advanced_mob_catcher_upgrade", "stack_upgrade_tier_3_to_tier_4_conversion",
        "stack_upgrade_starter_tier_to_tier_4_conversion"],
    9: ["netherite_backpack"],
    16: ["infinity_upgrade", "stack_upgrade_omega_tier", "survival_infinity_upgrade"],
}

MODERNFOUNDRY = "modernfoundry:"
MODERNFOUNDRY_AGES: dict[int, list[str]] = {
    3: [
        "materials_and_you", "puny_smelting", "tinkers_gadgetry", "crafting_station",
        "part_builder", "tinker_station", "seared_melter", "seared_heater",
    ],
    4: [
        "mighty_smelting", "smeltery_controller", "seared_drain", "seared_chute",
        "seared_duct", "seared_channel", "seared_fluid_cannon", "blank_cast",
        "necrotic_bone", "necrotic_bone_armor_stand", "gold_reinforcement",
        "potion_bucket", "splash_bottle", "lingering_bottle", "venom_bottle",
        "venom_bucket", "venombone",
    ],
    5: [
        "iron_reinforcement", "slimesteel_reinforcement", "seared_reinforcement",
        "emerald_reinforcement", "obsidian_reinforcement", "modifier_crystal",
        "jeweled_apple", "quartz_shuriken", "shuriken", "crystalshot",
        "earth_staff", "sky_staff", "slime_helmet", "slimy_chestplate",
        "slime_leggings", "slime_boots", "slime_wings", "obsidian_pane",
        "obsidian_gauge", "diamond_item_frame",
    ],
    6: [
        "fantastic_foundry", "encyclopedia", "tinkers_anvil", "scorched_anvil",
        "tool_forge", "modifier_worktable", "foundry_controller", "nether_grout",
        "scorched_brick", "chiseled_scorched_bricks", "polished_scorched_stone",
        "broad_axe", "sledge_hammer", "vein_hammer", "excavator", "scythe",
        "cleaver", "minotaur_axe", "broad_axe_head", "broad_blade", "hammer_head",
        "tough_handle", "tough_binding", "large_plate", "maille", "blazing_bone",
        "blazing_blood_bucket", "liquid_soul_bucket", "debris_nugget",
        "netherite_nugget", "netherite_item_frame", "necronium_bone",
        "blaze_head", "piglin_brute_head", "zombified_piglin_head", "enderman_head",
    ],
    10: ["end_fluid_cannon", "ender_staff", "dragon_scale"],
    16: ["creative_slot"],
}

SIGNATURE_ITEMS = {
    1: "minecraft:flint", 2: "minecraft:stone", 3: "minecraft:copper_ingot",
    4: "mekanism:ingot_bronze", 5: "oalgocraft:wrought_iron_ingot",
    6: "immersiveengineering:ingot_steel", 7: "oalgocraft:arcane_steel_ingot",
    8: "oalgocraft:industrial_steel_ingot", 9: "oalgocraft:voltaic_alloy_ingot",
    10: "oalgocraft:irradiated_alloy_ingot", 11: "oalgocraft:titanium_ingot",
    12: "oalgocraft:quantum_crystal", 13: "oalgocraft:celestial_gold_ingot",
    14: "oalgocraft:dimensional_alloy_ingot", 15: "oalgocraft:abyssal_ingot",
    16: "oalgocraft:singularity_core",
}

# First match wins. More specific resource families precede broader families.
VANILLA_PATTERNS = [
    # More Mekanism Processing's chains for Ad Astra's metals: only useful once those planets are reachable
    {"pattern": "moremekanismprocessing:*desh*", "age": 11},
    {"pattern": "moremekanismprocessing:*ostrum*", "age": 11},
    {"pattern": "moremekanismprocessing:*calorite*", "age": 11},
    {"pattern": "moremekanismprocessing:*titanium*", "age": 11},     # titanium comes from Ad Astra planets
    {"pattern": "moremekanismprocessing:*draconium*", "age": 14},    # Draconic Evolution is Age 14
    {"pattern": "bronze:*tin*", "age": 3},   # tin is mined in the Copper Age so bronze can be made on entering Age 4
    {"pattern": "minecraft:stone_*", "age": 2},
    {"pattern": "minecraft:cobblestone_*", "age": 2},
    {"pattern": "minecraft:stone", "age": 2},
    {"pattern": "minecraft:cobblestone", "age": 2},
    {"pattern": "minecraft:raw_copper", "age": 3},
    {"pattern": "minecraft:copper_*", "age": 3},
    {"pattern": "minecraft:lightning_rod", "age": 3},
    {"pattern": "minecraft:spyglass", "age": 3},
    {"pattern": "minecraft:iron_*", "age": 5},
    {"pattern": "minecraft:raw_iron", "age": 5},
    {"pattern": "minecraft:iron_ingot", "age": 5},
    {"pattern": "minecraft:diamond_*", "age": 5},
    {"pattern": "minecraft:diamond", "age": 5},
    {"pattern": "minecraft:bucket", "age": 5},
    {"pattern": "minecraft:shears", "age": 5},
    {"pattern": "minecraft:anvil", "age": 5},
    {"pattern": "minecraft:shield", "age": 5},
    {"pattern": "minecraft:crossbow", "age": 5},
    {"pattern": "minecraft:netherite_*", "age": 6},
    {"pattern": "minecraft:ancient_debris", "age": 6},
    {"pattern": "minecraft:blaze_*", "age": 6},
    {"pattern": "minecraft:nether_wart", "age": 6},
    {"pattern": "minecraft:quartz", "age": 6},
    # Age 5's Aether portal is a glowstone frame: the dust (from witches, or a cleric's glowstone) must be usable then.
    {"pattern": "minecraft:glowstone_dust", "age": 5},
    {"pattern": "minecraft:glowstone_*", "age": 6},
    {"pattern": "minecraft:amethyst_*", "age": 7},
    {"pattern": "minecraft:enchanted_book", "age": 7},
    # The Bumblezone (Age 4) is entered by throwing an ender pearl at a bee nest; endermen roam from Age 1.
    # Eyes, chests and the End stay at Age 10.
    {"pattern": "minecraft:ender_pearl", "age": 4},
    {"pattern": "minecraft:ender_*", "age": 10},
    {"pattern": "minecraft:echo_shard", "age": 10},
    {"pattern": "minecraft:sculk_*", "age": 10},
    {"pattern": "minecraft:elytra", "age": 10},
    {"pattern": "minecraft:dragon_*", "age": 10},
    {"pattern": "minecraft:nether_star", "age": 13},
    {"pattern": "minecraft:beacon", "age": 13},
]

MODERNFOUNDRY_PATTERNS: list[dict] = [
    {"pattern": "modernfoundry:*_sand_cast", "age": 3},
    {"pattern": "modernfoundry:*_red_sand_cast", "age": 3},
    {"pattern": "modernfoundry:*_cast", "age": 4},
    {"pattern": "modernfoundry:molten_bronze_*", "age": 4},
    {"pattern": "modernfoundry:molten_tin_*", "age": 4},
    {"pattern": "modernfoundry:molten_lead_*", "age": 4},
    {"pattern": "modernfoundry:molten_silver_*", "age": 4},
    {"pattern": "modernfoundry:molten_brass_*", "age": 4},
    {"pattern": "modernfoundry:molten_copper_*", "age": 4},
    {"pattern": "modernfoundry:molten_gold_*", "age": 4},
    {"pattern": "modernfoundry:molten_clay_*", "age": 4},
    {"pattern": "modernfoundry:molten_glass_*", "age": 4},
    {"pattern": "modernfoundry:molten_porcelain_*", "age": 4},
    {"pattern": "modernfoundry:seared_stone_bucket", "age": 4},
    {"pattern": "modernfoundry:molten_zinc_*", "age": 4},
    {"pattern": "modernfoundry:molten_nickel_*", "age": 4},
    {"pattern": "modernfoundry:molten_aluminum_*", "age": 4},
    {"pattern": "modernfoundry:molten_pewter_*", "age": 4},
    {"pattern": "modernfoundry:molten_invar_*", "age": 4},
    {"pattern": "modernfoundry:molten_electrum_*", "age": 4},
    {"pattern": "modernfoundry:molten_constantan_*", "age": 4},
    {"pattern": "modernfoundry:pig_iron_*", "age": 5},
    {"pattern": "modernfoundry:molten_pig_iron_*", "age": 5},
    {"pattern": "modernfoundry:rose_gold_*", "age": 5},
    {"pattern": "modernfoundry:molten_rose_gold_*", "age": 5},
    {"pattern": "modernfoundry:slimesteel_*", "age": 5},
    {"pattern": "modernfoundry:molten_slimesteel_*", "age": 5},
    {"pattern": "modernfoundry:amethyst_bronze_*", "age": 5},
    {"pattern": "modernfoundry:molten_amethyst*", "age": 5},
    {"pattern": "modernfoundry:molten_iron_*", "age": 5},
    {"pattern": "modernfoundry:molten_diamond_*", "age": 5},
    {"pattern": "modernfoundry:molten_emerald_*", "age": 5},
    {"pattern": "modernfoundry:molten_obsidian_*", "age": 5},
    {"pattern": "modernfoundry:nahuatl*", "age": 5},
    {"pattern": "modernfoundry:scorched_*", "age": 6},
    {"pattern": "modernfoundry:plate_*", "age": 6},
    {"pattern": "modernfoundry:*_plating*", "age": 6},
    {"pattern": "modernfoundry:cobalt_*", "age": 6},
    {"pattern": "modernfoundry:raw_cobalt*", "age": 6},
    {"pattern": "modernfoundry:molten_cobalt_*", "age": 6},
    {"pattern": "modernfoundry:manyullyn_*", "age": 6},
    {"pattern": "modernfoundry:molten_manyullyn_*", "age": 6},
    {"pattern": "modernfoundry:hepatizon_*", "age": 6},
    {"pattern": "modernfoundry:molten_hepatizon_*", "age": 6},
    {"pattern": "modernfoundry:queens_slime_*", "age": 6},
    {"pattern": "modernfoundry:molten_queens_slime_*", "age": 6},
    {"pattern": "modernfoundry:cinderslime_*", "age": 6},
    {"pattern": "modernfoundry:molten_cinderslime_*", "age": 6},
    {"pattern": "modernfoundry:steel_*", "age": 6},
    {"pattern": "modernfoundry:molten_steel_*", "age": 6},
    {"pattern": "modernfoundry:molten_debris_*", "age": 6},
    {"pattern": "modernfoundry:molten_netherite_*", "age": 6},
    {"pattern": "modernfoundry:molten_quartz_*", "age": 6},
    {"pattern": "modernfoundry:blazewood*", "age": 6},
    {"pattern": "modernfoundry:magma_*", "age": 6},
    {"pattern": "modernfoundry:fiery_liquid*", "age": 6},
    {"pattern": "modernfoundry:seared_soul_glass*", "age": 6},
    {"pattern": "modernfoundry:soul_glass*", "age": 6},
    {"pattern": "modernfoundry:ichor_*", "age": 6},
    {"pattern": "modernfoundry:*_ichor_*", "age": 6},
    {"pattern": "modernfoundry:blood_*", "age": 6},
    {"pattern": "modernfoundry:bloodshroom_*", "age": 6},
    {"pattern": "modernfoundry:stripped_bloodshroom_*", "age": 6},
    {"pattern": "modernfoundry:knightmetal_*", "age": 7},
    {"pattern": "modernfoundry:molten_knightmetal_*", "age": 7},
    {"pattern": "modernfoundry:molten_steeleaf*", "age": 7},
    {"pattern": "modernfoundry:soulsteel_*", "age": 7},
    {"pattern": "modernfoundry:molten_soulsteel_*", "age": 7},
    {"pattern": "modernfoundry:knightslime_*", "age": 7},
    {"pattern": "modernfoundry:molten_knightslime_*", "age": 7},
    {"pattern": "modernfoundry:molten_chromium_*", "age": 8},
    {"pattern": "modernfoundry:molten_duralumin_*", "age": 8},
    {"pattern": "modernfoundry:molten_nicrosil_*", "age": 8},
    {"pattern": "modernfoundry:molten_bendalloy_*", "age": 8},
    {"pattern": "modernfoundry:molten_cadmium_*", "age": 8},
    {"pattern": "modernfoundry:molten_osmium_*", "age": 9},
    {"pattern": "modernfoundry:molten_platinum_*", "age": 9},
    {"pattern": "modernfoundry:molten_signalum_*", "age": 9},
    {"pattern": "modernfoundry:molten_lumium_*", "age": 9},
    {"pattern": "modernfoundry:molten_refined_glowstone_*", "age": 9},
    {"pattern": "modernfoundry:ender_*", "age": 10},
    {"pattern": "modernfoundry:*_ender_*", "age": 10},
    {"pattern": "modernfoundry:enderbark_*", "age": 10},
    {"pattern": "modernfoundry:stripped_enderbark_*", "age": 10},
    {"pattern": "modernfoundry:molten_ender*", "age": 10},
    {"pattern": "modernfoundry:molten_uranium_*", "age": 10},
    {"pattern": "modernfoundry:molten_refined_obsidian_*", "age": 10},
    {"pattern": "modernfoundry:molten_certus_quartz_*", "age": 11},
    {"pattern": "modernfoundry:molten_fluix_*", "age": 11},
    {"pattern": "modernfoundry:molten_tungsten_*", "age": 11},
    {"pattern": "modernfoundry:*_dragon_blood_*", "age": 13},
    {"pattern": "modernfoundry:molten_*_dragonsteel_*", "age": 14},
]


def item_ids() -> set[str]:
    ids = set()
    if REGISTRY_FILE.is_file():
        ids.update(line.strip() for line in REGISTRY_FILE.read_text(encoding="utf-8").splitlines()
                   if line.strip() and ":" in line)
    if GEAR_FILE.is_file():
        ids.update(json.loads(GEAR_FILE.read_text(encoding="utf-8")))
    for key in AGE_KEYS:
        ids.add(f"oalgocraft:relic_{key}")
    for age in (7, 9, 13, 14, 15, 16):
        ids.add(f"oalgocraft:attunement_age{age:02d}")
    ids.update({"oalgocraft:age_guide", "oalgocraft:singularity_catalyst"})
    return ids


DUMP = ROOT / "_build" / "registry"


def compat_variant_ages() -> dict[str, int]:
    """Compat variants such as `suppsquared:goety/item_shelf_windswept` or `dramaticdoors:tall_create_..._door` are
    built from another mod's materials, and their own namespace would unlock them Ages too early (they show up in
    JEI long before they can be made). When an item's id names another mod as a path segment and every recipe for it
    needs that mod's items, the item takes the Age of its cheapest recipe. Ages come from the ingredients only, so
    the result does not change when this rule's own output is dumped again. Needs `/oalgocraft dump` output."""
    ages_tsv, recipes_tsv = DUMP / "item_ages.tsv", DUMP / "recipes.tsv"
    if not (ages_tsv.is_file() and recipes_tsv.is_file()):
        print("compat variants skipped: no dump in _build/registry")
        return {}

    def rows(path):
        lines = path.read_text(encoding="utf-8").splitlines()
        head = lines[0].split("\t")
        return [dict(zip(head, line.split("\t"))) for line in lines[1:] if line]

    age = {r["item"]: int(r["age"]) for r in rows(ages_tsv)}
    recipes: dict[str, list[list[str]]] = {}
    for r in rows(recipes_tsv):
        recipes.setdefault(r["result"], []).append([i for i in r.get("ingredients", "").split(",") if i])
    out = {}
    for item, rs in recipes.items():
        ns, path = item.split(":", 1)
        named = {seg for seg in re.split(r"[/_]", path) if seg in NAMESPACE_AGE and seg != ns}
        named |= {n for n in NAMESPACE_AGE if n != ns and "_" in n and re.search(rf"(^|[/_]){re.escape(n)}([/_]|$)", path)}
        rs = [ing for ing in rs if ing]
        if not named or not rs or not all(any(i.split(":", 1)[0] in named for i in ing) for ing in rs):
            continue
        craft = min(max([0] + [age.get(i, 16) for i in ing if i.split(":", 1)[0] != ns]) for ing in rs)
        if craft > NAMESPACE_AGE.get(ns, 16):
            out[item] = craft
    return out


def main() -> None:
    if not AGES_FILE.is_file():
        raise SystemExit(f"missing {AGES_FILE}")
    config = json.loads(AGES_FILE.read_text(encoding="utf-8"))
    registered = item_ids()
    namespaces = sorted({item.split(":", 1)[0] for item in registered})
    config["fallback_age"] = 16
    config["exempt_creative"] = True
    config["items"] = {item: data["age"] for item, data in json.loads(GEAR_FILE.read_text(encoding="utf-8")).items()}
    config["items"].update({item: 1 for item in ("oalgocraft:age_guide",)})
    config["items"].update({f"oalgocraft:relic_{key}": age for age, key in enumerate(AGE_KEYS, 1)})
    config["items"].update({f"oalgocraft:attunement_age{age:02d}": age for age in (7, 9, 13, 14, 15, 16)})
    config["items"]["oalgocraft:singularity_catalyst"] = 16
    config["items"]["oalgocraft:singularity_core"] = 16
    config["items"].update({
        "mekanism:ingot_bronze": 4,
        "immersiveengineering:ingot_steel": 6,
        "ars_nouveau:source_gem": 7,
        "create:andesite_alloy": 8,
        "computercraft:computer_normal": 11,
        "eternal_starlight:starlit_diamond": 12,
        "draconicevolution:awakened_draconium_ingot": 14,
        "avaritia:infinity_ingot": 16,
    })
    for age, names in BACKPACK_AGES.items():
        for name in names:
            if BACKPACK + name in registered:   # ids that do not exist in this version are skipped
                config["items"][BACKPACK + name] = age
    for age, names in MODERNFOUNDRY_AGES.items():
        for name in names:
            if MODERNFOUNDRY + name in registered:
                config["items"][MODERNFOUNDRY + name] = age
    compat = {i: a for i, a in compat_variant_ages().items() if i not in config["items"]}
    config["items"].update(compat)
    print(f"compat variants raised to their craft Age: {len(compat)}")
    config["patterns"] = VANILLA_PATTERNS + MODERNFOUNDRY_PATTERNS
    config["tags"] = {
        "c:ingots/copper": 3, "c:ingots/bronze": 4, "c:ingots/iron": 5,
        "c:ingots/steel": 6, "c:ingots/tin": 3, "c:ingots/lead": 10,
        "c:ingots/uranium": 10, "c:ingots/titanium": 11,
    }
    config["namespaces"] = {ns: NAMESPACE_AGE.get(ns, 16) for ns in namespaces}
    config.setdefault("_comment", "Age locks resolve exempt_items -> exact item -> ordered patterns -> tags -> namespace -> fallback. Unknown namespaces default to Age 16 until mapped.")
    AGES_FILE.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    unknown = [ns for ns in namespaces if ns not in NAMESPACE_AGE]
    print(f"Wrote {AGES_FILE.relative_to(ROOT)}: {len(registered)} known items, {len(namespaces)} explicit namespaces, {len(unknown)} fail-closed namespace defaults, 16 Ages.")
    if unknown:
        print("Review fail-closed namespaces: " + ", ".join(unknown))


if __name__ == "__main__":
    main()
