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
    "bloomingnature": 1, "environmental": 1, "meadow": 1,
    "farm_and_charm": 2, "farmersdelight": 2, "brewinandchewin": 2,
    "corn_delight": 1, "minersdelight": 1, "neapolitan": 1,
    "rusticdelight": 1, "fruitsdelight": 1, "aquaculture": 2,
    "aquaculturedelight": 1, "oceansdelight": 1, "ends_delight": 6,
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
    "ars_nouveau": 7, "ars_additions": 7, "ars_ocultas": 13,
    "arseng": 11, "irons_spellbooks": 7, "voicespells": 7, "eidolon_repraised": 7,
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
    "functionalstorage": 9, "toms_storage": 9, "merequester": 11,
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
    "industrialforegoing": 10, "deeperdarker": 11, "enderscape": 10,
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
    "biomesoplenty": 1, "atmospheric": 1, "upgrade_aquatic": 1,
    "galosphere": 3, "hybrid_aquatic": 3, "garnished": 5,
    "summoningrituals": 13,
    "productivelib": 4, "libraryferret": 7, "hapi": 2,
    "moonlight": 2, "dragonlib": 4, "irons_lib": 7,
    "aces_spell_utils": 15, "modonomicon": 7,
    "cookingforblockheads": 2,
    "effortlessbuilding": 2, "itemcollectors": 3,
    "advancednetherite": 14, "amendments": 2, "aquamirae": 6,
    "born_in_chaos_v1": 10, "creeperoverhaul": 2, "dndesires": 8,
    "endermanoverhaul": 10, "expandeddelight": 1, "friendsandfoes": 2,
    "herbalbrews": 2, "legendary_monsters": 6, "mynethersdelight": 6,
    "sereneseasons": 2, "vinery": 1,
    # QoL / class / performance mods added in the 2026-12 pass
    "naturescompass": 2, "explorerscompass": 3, "pingwheel": 1, "puffish_skills": 1,
    "puffish_attributes": 1, "almanac": 1, "letmedespawn": 1, "particle_core": 1,
    "smartbounds": 1, "enchdesc": 1, "overflowingbars": 1, "leavesbegone": 1,
    "alternate_current": 1,
    # 2026-12-20: 43 namespaces of the MC 26.4 pack (eliminates all fallback_age=16 defaults)
    "twilightforest": 5, "alexscaves": 5, "tconstruct": 5, "citadel": 2, "xpbook": 3, "delightful": 2,
    "storagedelight": 2, "culturaldelights": 1, "ubesdelight": 1, "veggiesdelight": 1, "moredelight": 1,
    "barbequesdelight": 1, "cratedelight": 1, "cuisinedelight": 1, "dungeonsdelight": 2, "endersdelight": 6,
    "easy_villagers": 5, "jeg": 8, "tacz": 8, "mts": 8, "valkyrienskies": 8, "vs_eureka": 8,
    "man_of_many_planes": 8, "easy_mob_farm": 9, "modularrouters": 9, "pipez": 9, "buildinggadgets2": 9,
    "bigreactors": 10, "zerocore": 10, "mekanism_lasers": 10, "mekaweapons": 10, "mekanism_turrets": 10,
    "compactmekanismmachinesplus": 10, "mekanisticrouters": 10, "megacells": 11, "appflux": 11,
    "ae2netanalyser": 11, "aeinfinitybooster": 11, "fluxnetworks": 11, "compactmachines": 11,
    "extendedcrafting": 11, "codedefinedgui": 13, "rftoolsbuilder": 14,
    # 2026-12-21: 14 new AE2 addon namespaces (createstockbridge: 11 already mapped above)
    "ae2_auto_pattern_upload": 11, "ae2_toggleable_view_cell": 11, "ae2helpers": 11,
    "ae2cs": 11, "fulleng": 11, "schematicenergistics": 11, "appliedtacz": 11,
    "experiencelib": 11, "appex": 11, "wcwt": 11,
    "ae2omnicells": 12, "extendedae_plus": 12, "thunderbolt": 12, "ae2lt": 12,
    # 2026-12-21: 14 new IE addon namespaces (immersiveengineering: 8 already mapped above)
    "immersiveconvergence": 8, "immersivepetroleum": 8, "immersivegeology": 8,
    "immersiveposts": 8, "engineered_schematics": 8, "jeimultiblocks": 8,
    "almostunified_ie": 8, "tmted": 8, "iaie": 8, "ie_pb_processing": 8,
    "immersivetechnology": 9, "more_immersive_wires": 9,
    "immeng": 11, "mystical_garden_cloches": 13,
    # Ceramics: clay buckets, cisterns, channels, plate armour and the kiln need only clay, brick and a furnace.
    # Its porcelain, lava and dragon bricks are later, see VANILLA_PATTERNS
    "ceramics": 2,
    # 2026-12-22: v1.0.16 Wave 1, Wave 2, and user extra mod namespaces
    "polymorph": 1, "lootjs": 1, "jeed": 1, "jeresources": 1, "blueprint": 1,
    "justenoughbreeding": 1, "justenoughprofessions": 1, "travelerstitles": 1,
    "nyfsspiders": 1, "fastfurnace": 1, "fastsuite": 1, "placebo": 1,
    "bookshelf": 1, "prickle": 1, "attributefix": 1, "tipsmod": 1,
    "shatterlib": 1, "flib": 1, "glodium": 1, "catnip": 1, "ponder": 1,
    "smart_bounds": 1, "unionlib_potionfluid": 1,
    "lithostitched": 1, "sparsestructures": 1, "tectonic": 1,
    "improved_village_placement": 1, "t_and_t": 1, "ctov": 1, "explorify": 1,
    "structory": 1, "repurposed_structures": 1, "mr_trek": 1,
    "terralith": 1, "philipsruins": 1, "additionalstructures": 1,
    "adorabuild_structures": 1, "mr_lukis_grandcapitals": 1,
    "mr_lukis_crazychambers": 1, "mr_lukis_woodlandmansions": 1,
    "mr_lukis_strongholds": 1, "crazy_chambers": 1, "mansions": 1, "strongholds": 1,
    "botanytrees": 3, "awesomedungeonocean": 3, "lios_seafaring_dungeons": 3,
    "dungeons_arise": 4, "integrated_dungeons_arise": 4,
    "tlc": 5, "mantle": 5,
    "dungeons_arise_seven_seas": 6, "incendium": 6, "medieval_nether": 6,
    "iceandfire": 6, "rampart": 6,
    "arphex": 14, "macabre": 13, "mr_crimson_curse": 7, "crimson_curse": 7,
    "create_bb": 8, "create_central_kitchen": 8, "create_access_denied": 8,
    "createthreadedtrains": 8, "sophisticatedbackpackscreateintegration": 8,
    "medieval_end": 10, "nullscape": 10,
    "jei_mekanism_multiblocks": 10, "mekagenjei": 10, "mekajadeupgrade": 10,
    "mekanism_unleashed": 10, "mekanismcurios": 10, "morenucleosynthesizerrecipes": 10,
    "ae2importexportcard": 11, "ae2tb": 11, "aeqc": 11,
}

# Backpacks are a core QoL item: the basic one comes early and every tier follows the metal of its Age.
# Upgrades follow the same ladder (basic -> advanced -> automation). Anything not listed keeps the
# namespace age (8). The infinity/omega items are creative-only and stay at 16.
BACKPACK = "sophisticatedbackpacks:"
BACKPACK_AGES = {
    2: ["backpack", "stack_downgrade_tier_1", "stack_downgrade_tier_2", "stack_downgrade_tier_3"],
    3: ["copper_backpack"],
    5: ["iron_backpack", "upgrade_base", "pickup_upgrade", "filter_upgrade", "crafting_upgrade",
        "feeding_upgrade", "sleeping_upgrade", "deposit_upgrade", "restock_upgrade", "refill_upgrade",
        "jukebox_upgrade", "magnet_upgrade", "compacting_upgrade", "smelting_upgrade", "smoking_upgrade",
        "blasting_upgrade", "anvil_upgrade", "tool_swapper_upgrade", "stonecutter_upgrade",
        "stack_upgrade_starter_tier", "stack_upgrade_starter_tier_to_tier_1_conversion",
        "stack_upgrade_tier_1", "stack_upgrade_tier_2", "advanced_pickup_upgrade", "advanced_filter_upgrade",
        "advanced_magnet_upgrade", "advanced_feeding_upgrade", "advanced_compacting_upgrade",
        "advanced_refill_upgrade", "advanced_restock_upgrade", "advanced_deposit_upgrade",
        "advanced_tool_swapper_upgrade", "advanced_jukebox_upgrade", "auto_smelting_upgrade",
        "auto_smoking_upgrade", "auto_blasting_upgrade", "pump_upgrade", "smithing_upgrade", "tank_upgrade",
        "stack_upgrade_tier_1_to_tier_2_conversion", "stack_upgrade_starter_tier_to_tier_2_conversion"],
    6: ["gold_backpack", "void_upgrade", "advanced_void_upgrade", "alchemy_upgrade", "stack_upgrade_tier_3",
        "advanced_pump_upgrade", "advanced_alchemy_upgrade", "mob_catcher_upgrade",
        "stack_upgrade_tier_2_to_tier_3_conversion", "stack_upgrade_starter_tier_to_tier_3_conversion"],
    7: ["diamond_backpack", "stack_upgrade_tier_4", "inception_upgrade", "everlasting_upgrade",
        "stack_upgrade_tier_3_to_tier_4_conversion", "stack_upgrade_starter_tier_to_tier_4_conversion"],
    9: ["netherite_backpack"],
    10: ["xp_pump_upgrade", "advanced_mob_catcher_upgrade"],
    16: ["infinity_upgrade", "stack_upgrade_omega_tier", "survival_infinity_upgrade"],
}

SIGNATURE_ITEMS = {
    1: "minecraft:flint", 2: "minecraft:stone", 3: "minecraft:copper_ingot",
    4: "bronze:bronze_ingot", 5: "oalgocraft:wrought_iron_ingot",
    6: "mekanism:ingot_steel", 7: "oalgocraft:arcane_steel_ingot",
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
    {"pattern": "moremekanismprocessing:*ostrum*", "age": 12},
    {"pattern": "moremekanismprocessing:*calorite*", "age": 12},
    {"pattern": "moremekanismprocessing:*titanium*", "age": 11},     # titanium comes from Ad Astra planets
    {"pattern": "moremekanismprocessing:*draconium*", "age": 14},    # Draconic Evolution is Age 14
    {"pattern": "ad_astra:*ostrum*", "age": 12},
    {"pattern": "ad_astra:*calorite*", "age": 12},
    {"pattern": "ad_astra:*mars*", "age": 12},
    {"pattern": "ad_astra:*venus*", "age": 12},
    {"pattern": "ad_astra:*mercury*", "age": 12},
    {"pattern": "ad_astra:*glacio*", "age": 12},
    {"pattern": "ad_astra:tier_2_rocket", "age": 12},
    {"pattern": "ad_astra:tier_3_rocket", "age": 12},
    {"pattern": "ad_astra:tier_4_rocket", "age": 12},
    {"pattern": "ad_astra:netherite_space_*", "age": 12},
    {"pattern": "ad_astra:jet_suit*", "age": 12},
    {"pattern": "primity:cast_iron_*", "age": 5},
    {"pattern": "tconstruct:steel_*", "age": 6},
    {"pattern": "tconstruct:netherite_*", "age": 6},
    {"pattern": "spelunkery:rough_quartz_*", "age": 6},
    {"pattern": "botanypotstiers:elite_*", "age": 5},
    {"pattern": "botanypotstiers:mega_*", "age": 6},
    {"pattern": "botanypotstiers:ultra_*", "age": 6},
    {"pattern": "ironfurnaces:iron_furnace", "age": 5},
    {"pattern": "ironfurnaces:gold_furnace", "age": 5},
    {"pattern": "ironfurnaces:diamond_furnace", "age": 5},
    {"pattern": "ironfurnaces:emerald_furnace", "age": 5},
    {"pattern": "ironfurnaces:upgrade_iron*", "age": 5},
    {"pattern": "ironfurnaces:upgrade_gold*", "age": 5},
    {"pattern": "ironfurnaces:upgrade_diamond", "age": 5},
    {"pattern": "ironfurnaces:upgrade_emerald", "age": 5},
    {"pattern": "ironfurnaces:silver_furnace", "age": 6},
    {"pattern": "ironfurnaces:obsidian_furnace", "age": 6},
    {"pattern": "ironfurnaces:netherite_furnace", "age": 6},
    {"pattern": "ironfurnaces:upgrade_silver*", "age": 6},
    {"pattern": "ironfurnaces:upgrade_obsidian*", "age": 6},
    {"pattern": "ironfurnaces:upgrade_netherite", "age": 6},
    {"pattern": "ironfurnaces:crystal_furnace", "age": 10},
    {"pattern": "ironfurnaces:upgrade_crystal", "age": 10},
    {"pattern": "notreepunchingremastered:copper_*", "age": 3},
    {"pattern": "notreepunchingremastered:iron_*", "age": 5},
    {"pattern": "notreepunchingremastered:golden_*", "age": 5},
    {"pattern": "notreepunchingremastered:diamond_*", "age": 5},
    {"pattern": "notreepunchingremastered:steel_*", "age": 6},
    {"pattern": "spearsmod:iron_spear", "age": 5},
    {"pattern": "spearsmod:golden_spear", "age": 5},
    {"pattern": "spearsmod:diamond_spear", "age": 5},
    {"pattern": "justhammers:iron_*", "age": 5},
    {"pattern": "justhammers:gold_*", "age": 5},
    {"pattern": "justhammers:diamond_*", "age": 5},
    {"pattern": "constructionstick:copper_stick", "age": 3},
    {"pattern": "constructionstick:iron_stick", "age": 5},
    {"pattern": "constructionstick:diamond_stick", "age": 5},
    {"pattern": "aquaculture:iron_*", "age": 5},
    {"pattern": "aquaculture:diamond_*", "age": 5},
    {"pattern": "aquaculture:gold_fillet_knife", "age": 5},
    {"pattern": "aquaculture:neptunium_*", "age": 5},
    {"pattern": "aquaculture:neptunes_bounty", "age": 5},
    {"pattern": "aquaculturedelight:neptunium_knife", "age": 5},
    {"pattern": "farmingforblockheads:iron_scythe", "age": 5},
    {"pattern": "moredelight:stone_knife", "age": 2},
    {"pattern": "farmersdelight:wild_*", "age": 1},
    {"pattern": "farmersdelight:*_seeds", "age": 1},
    {"pattern": "farmersdelight:copper_knife", "age": 3},
    {"pattern": "farmersdelight:golden_knife", "age": 5},
    {"pattern": "farmersdelight:iron_knife", "age": 5},
    {"pattern": "farmersdelight:diamond_knife", "age": 5},
    {"pattern": "farmersdelight:crimson_cabinet", "age": 6},
    {"pattern": "farmersdelight:warped_cabinet", "age": 6},
    {"pattern": "farmersdelight:nether_salad", "age": 6},
    {"pattern": "farm_and_charm:wild_*", "age": 1},
    {"pattern": "farm_and_charm:*_seeds", "age": 1},
    {"pattern": "farm_and_charm:silo_copper", "age": 3},
    {"pattern": "farm_and_charm:iron_cleaver", "age": 5},
    {"pattern": "farm_and_charm:diamond_cleaver", "age": 5},
    {"pattern": "herbalbrews:wild_*", "age": 1},
    {"pattern": "herbalbrews:copper_tea_kettle", "age": 3},
    {"pattern": "ubesdelight:kalan", "age": 2},
    {"pattern": "ubesdelight:rolling_pin_gold", "age": 5},
    {"pattern": "ubesdelight:rolling_pin_iron", "age": 5},
    {"pattern": "ubesdelight:rolling_pin_diamond", "age": 5},
    {"pattern": "ubesdelight:rolling_pin_netherite", "age": 6},
    # Overworld natural food/flora/wood mods moved to Age 1: keep stations (Age 2) and dim/metal/end exclusions
    {"pattern": "fruitsdelight:chorus_*", "age": 10},
    {"pattern": "fruitsdelight:*_cauldron", "age": 2},
    {"pattern": "neapolitan:chillbox", "age": 2},
    {"pattern": "neapolitan:primal_armor_trim_smithing_template", "age": 5},
    {"pattern": "culturaldelights:oven", "age": 2},
    {"pattern": "culturaldelights:vat", "age": 2},
    {"pattern": "culturaldelights:brick_counter", "age": 2},
    {"pattern": "culturaldelights:ash_brick_counter", "age": 2},
    {"pattern": "culturaldelights:acid", "age": 6},
    {"pattern": "culturaldelights:bloody_mary", "age": 6},
    {"pattern": "expandeddelight:juicer", "age": 2},
    {"pattern": "expandeddelight:cask", "age": 2},
    {"pattern": "expandeddelight:cinnamon_hanging_sign", "age": 3},
    {"pattern": "oceansdelight:*guardian*", "age": 3},
    {"pattern": "minersdelight:copper_pot", "age": 3},
    {"pattern": "minersdelight:copper_cup", "age": 3},
    {"pattern": "minersdelight:copper_carrot", "age": 3},
    {"pattern": "minersdelight:milk_cup", "age": 3},
    {"pattern": "minersdelight:water_cup", "age": 3},
    {"pattern": "barbequesdelight:grill", "age": 2},
    {"pattern": "barbequesdelight:basin", "age": 2},
    {"pattern": "barbequesdelight:tray", "age": 2},
    {"pattern": "cuisinedelight:cuisine_skillet", "age": 2},
    {"pattern": "cuisinedelight:spatula", "age": 2},
    {"pattern": "vinery:chorus_wine", "age": 10},
    {"pattern": "vinery:vinery_standard", "age": 6},
    {"pattern": "vinery:fermentation_barrel", "age": 2},
    {"pattern": "vinery:apple_press", "age": 2},
    {"pattern": "vinery:grapevine_pot", "age": 2},
    {"pattern": "vinery:storage_pot", "age": 2},
    {"pattern": "vinery:*_wine_rack_*", "age": 2},
    {"pattern": "vinery:wine_box", "age": 2},
    {"pattern": "storagedelight:*crimson*", "age": 6},
    {"pattern": "storagedelight:*warped*", "age": 6},
    {"pattern": "storagedelight:*polished_blackstone*", "age": 6},
    {"pattern": "delightful:chorus_*", "age": 10},
    {"pattern": "delightful:ender_nectar", "age": 10},
    {"pattern": "delightful:basalt_cabinet", "age": 6},
    {"pattern": "delightful:quartz_cabinet", "age": 6},
    {"pattern": "dungeonsdelight:breeze_cream_cone", "age": 3},
    {"pattern": "dungeonsdelight:aurora_ice_cream", "age": 5},
    {"pattern": "dungeonsdelight:polterghast_pizza*", "age": 11},
    {"pattern": "dungeonsdelight:sculk_*", "age": 11},
    {"pattern": "dungeonsdelight:wardenzola*", "age": 11},
    {"pattern": "dungeonsdelight:au_rotten_potatoes", "age": 11},
    {"pattern": "dungeonsdelight:bloated_baked_potato", "age": 11},
    {"pattern": "dungeonsdelight:croak_monster", "age": 11},
    {"pattern": "dungeonsdelight:devilish_eggs", "age": 11},
    {"pattern": "dungeonsdelight:embedded_eggs", "age": 11},
    {"pattern": "dungeonsdelight:gyudon", "age": 11},
    {"pattern": "dungeonsdelight:malicious_sandwich", "age": 11},
    {"pattern": "dungeonsdelight:monster_burger", "age": 11},
    {"pattern": "dungeonsdelight:poisonous_poutine", "age": 11},
    {"pattern": "dungeonsdelight:takoyaki", "age": 11},
    {"pattern": "dungeonsdelight:*ghast*", "age": 6},
    {"pattern": "dungeonsdelight:shiokara", "age": 6},
    {"pattern": "dungeonsdelight:blazing_blood_sausage", "age": 6},
    {"pattern": "dungeonsdelight:hydra_fricassee", "age": 6},
    {"pattern": "dungeonsdelight:amethyst_rock_candy", "age": 7},
    # Biomes O' Plenty Nether (5 biomes -> Age 6) & End (4 biomes -> Age 10) exclusions
    {"pattern": "biomesoplenty:*hellbark*", "age": 6},
    {"pattern": "biomesoplenty:*orpiment*", "age": 6},
    {"pattern": "biomesoplenty:*sphalerite*", "age": 6},
    {"pattern": "biomesoplenty:*flesh*", "age": 6},
    {"pattern": "biomesoplenty:*burning_blossom", "age": 6},
    {"pattern": "biomesoplenty:*rose_quartz*", "age": 6},
    {"pattern": "biomesoplenty:pus_bubble", "age": 6},
    {"pattern": "biomesoplenty:eyebulb", "age": 6},
    {"pattern": "biomesoplenty:hair", "age": 6},
    {"pattern": "biomesoplenty:blood", "age": 6},
    {"pattern": "biomesoplenty:blood_bucket", "age": 6},
    {"pattern": "biomesoplenty:blackstone_bulb", "age": 6},
    {"pattern": "biomesoplenty:blackstone_spines", "age": 6},
    {"pattern": "biomesoplenty:*empyreal*", "age": 10},
    {"pattern": "biomesoplenty:*end_stone", "age": 10},
    {"pattern": "biomesoplenty:*endbloom", "age": 10},
    {"pattern": "biomesoplenty:enderphyte", "age": 10},
    {"pattern": "biomesoplenty:null_*", "age": 10},
    {"pattern": "biomesoplenty:liquid_null*", "age": 10},
    {"pattern": "biomesoplenty:anomaly", "age": 10},
    {"pattern": "biomesoplenty:lumaloop*", "age": 10},
    {"pattern": "biomesoplenty:wispjelly", "age": 10},
    {"pattern": "biomesoplenty:*_hanging_sign", "age": 5},
    {"pattern": "supplementaries:biomesoplenty/*hellbark*", "age": 6},
    {"pattern": "supplementaries:biomesoplenty/*empyreal*", "age": 10},
    {"pattern": "dramaticdoors:*_bop_hellbark_door", "age": 6},
    {"pattern": "dramaticdoors:*_bop_empyreal_door", "age": 10},
    # Atmospheric, Environmental, Upgrade Aquatic, and Meadow higher-Age exclusions
    {"pattern": "atmospheric:ender_dragon_fruit", "age": 10},
    {"pattern": "atmospheric:*_armor_trim_smithing_template", "age": 5},
    {"pattern": "atmospheric:*_hanging_sign", "age": 5},
    {"pattern": "environmental:bog_iron*", "age": 5},
    {"pattern": "environmental:keeper_armor_trim_smithing_template", "age": 5},
    {"pattern": "upgrade_aquatic:*prismarine*", "age": 3},
    {"pattern": "upgrade_aquatic:elder_eye", "age": 3},
    {"pattern": "upgrade_aquatic:*tooth*", "age": 3},
    {"pattern": "meadow:alpine_diamond_ore", "age": 5},
    {"pattern": "meadow:alpine_emerald_ore", "age": 5},
    {"pattern": "meadow:*warped*", "age": 6},
    {"pattern": "meadow:*amethyst*", "age": 7},
    {"pattern": "dramaticdoors:*_aa_steel_door", "age": 11},
    {"pattern": "dramaticdoors:*_aeronos_door", "age": 11},
    {"pattern": "dramaticdoors:*_glacian_door", "age": 11},
    {"pattern": "dramaticdoors:*_strophar_door", "age": 11},
    {"pattern": "more_immersive_wires:ae_*", "age": 11},
    {"pattern": "more_immersive_wires:cc_*", "age": 11},
    {"pattern": "mysticalagriculture:*draconium*", "age": 14},
    {"pattern": "mysticalagradditions:awakened_draconium_crux", "age": 14},
    {"pattern": "mysticalagriculture:*neutronium*", "age": 16},
    {"pattern": "mysticalagradditions:neutronium_crux", "age": 16},
    {"pattern": "bronze:*tin*", "age": 3},   # tin is mined in the Copper Age so bronze can be made on entering Age 4
    # Alex's Caves' Toxic Caves are its nuclear content: same Age as Mekanism's uranium
    {"pattern": "alexscaves:*nuclear*", "age": 10},
    {"pattern": "alexscaves:*uranium*", "age": 10},
    {"pattern": "alexscaves:*fissile*", "age": 10},
    {"pattern": "alexscaves:*radon*", "age": 10},
    {"pattern": "alexscaves:*hazmat*", "age": 10},
    {"pattern": "alexscaves:*waste*", "age": 10},
    {"pattern": "alexscaves:*tremorzilla*", "age": 10},
    {"pattern": "alexscaves:raygun", "age": 10},
    {"pattern": "extendedcrafting:*singularity*", "age": 16},        # singularities are endgame Age 16 items
    # Ceramics is Age 2 (namespace); these follow the Age of the ingredient they cannot be made without
    {"pattern": "ceramics:lava_bricks*", "age": 5},          # an iron bucket of lava
    {"pattern": "ceramics:*porcelain*", "age": 6},           # quartz
    {"pattern": "ceramics:unfired_cistern", "age": 6},       # unfired porcelain, unlike the clay_* parts
    {"pattern": "ceramics:unfired_faucet", "age": 6},
    {"pattern": "ceramics:unfired_channel", "age": 6},
    {"pattern": "ceramics:golden_bricks*", "age": 6},        # porcelain bricks
    {"pattern": "ceramics:marine_bricks*", "age": 6},
    {"pattern": "ceramics:monochrome_bricks*", "age": 6},
    {"pattern": "ceramics:rainbow_bricks*", "age": 6},
    {"pattern": "ceramics:dragon_bricks*", "age": 10},       # dragon's breath
    {"pattern": "minecraft:stone_*", "age": 2},
    {"pattern": "minecraft:cobblestone_*", "age": 2},
    {"pattern": "minecraft:stone", "age": 2},
    {"pattern": "minecraft:cobblestone", "age": 2},
    {"pattern": "minecraft:raw_copper", "age": 3},
    {"pattern": "minecraft:raw_copper_block", "age": 3},
    {"pattern": "minecraft:deepslate_copper_ore", "age": 3},
    {"pattern": "minecraft:copper_*", "age": 3},
    {"pattern": "minecraft:cut_copper*", "age": 3},
    {"pattern": "minecraft:chiseled_copper", "age": 3},
    {"pattern": "minecraft:exposed_*copper*", "age": 3},
    {"pattern": "minecraft:weathered_*copper*", "age": 3},
    {"pattern": "minecraft:oxidized_*copper*", "age": 3},
    {"pattern": "minecraft:waxed_*copper*", "age": 3},
    {"pattern": "minecraft:waxed_lightning_rod", "age": 3},
    {"pattern": "minecraft:lightning_rod", "age": 3},
    {"pattern": "minecraft:brush", "age": 3},
    {"pattern": "minecraft:spyglass", "age": 7},
    {"pattern": "minecraft:iron_*", "age": 5},
    {"pattern": "minecraft:raw_iron", "age": 5},
    {"pattern": "minecraft:raw_iron_block", "age": 5},
    {"pattern": "minecraft:deepslate_iron_ore", "age": 5},
    {"pattern": "minecraft:iron_ingot", "age": 5},
    {"pattern": "minecraft:compass", "age": 5},
    {"pattern": "minecraft:diamond_*", "age": 5},
    {"pattern": "minecraft:diamond", "age": 5},
    {"pattern": "minecraft:deepslate_diamond_ore", "age": 5},
    {"pattern": "minecraft:trident", "age": 3},
    {"pattern": "minecraft:breeze_rod", "age": 3},
    {"pattern": "minecraft:wind_charge", "age": 3},
    {"pattern": "minecraft:trial_key", "age": 3},
    {"pattern": "minecraft:ominous_trial_key", "age": 3},
    {"pattern": "minecraft:ominous_bottle", "age": 1},
    {"pattern": "minecraft:bucket", "age": 5},
    {"pattern": "minecraft:shears", "age": 5},
    {"pattern": "minecraft:*anvil", "age": 5},
    {"pattern": "minecraft:shield", "age": 5},
    {"pattern": "minecraft:crossbow", "age": 5},
    {"pattern": "minecraft:netherite_*", "age": 6},
    {"pattern": "justhammers:netherite_*", "age": 6},
    {"pattern": "toughasnails:*netherite*", "age": 6},
    {"pattern": "notreepunchingremastered:netherite_*", "age": 6},
    {"pattern": "spearsmod:netherite_spear", "age": 6},
    {"pattern": "farmersdelight:netherite_knife", "age": 6},
    {"pattern": "farm_and_charm:netherite_cleaver", "age": 6},
    {"pattern": "constructionstick:netherite_stick", "age": 6},
    {"pattern": "crittersandcompanions:netherite_dragonfly_armor", "age": 6},
    {"pattern": "minecraft:ancient_debris", "age": 6},
    {"pattern": "minecraft:blaze_*", "age": 6},
    {"pattern": "minecraft:nether_wart", "age": 6},
    {"pattern": "minecraft:quartz", "age": 6},
    {"pattern": "minecraft:wither_skeleton_skull", "age": 6},
    {"pattern": "minecraft:wither_rose", "age": 6},
    {"pattern": "minecraft:totem_of_undying", "age": 2},
    {"pattern": "minecraft:enchanted_golden_apple", "age": 6},
    {"pattern": "minecraft:mace", "age": 6},
    {"pattern": "minecraft:heavy_core", "age": 6},
    {"pattern": "friendsandfoes:totem_of_*", "age": 6},
    # Age 5's Aether portal is a glowstone frame: dust and block must be usable then.
    {"pattern": "minecraft:glowstone_dust", "age": 5},
    {"pattern": "minecraft:glowstone", "age": 5},
    {"pattern": "minecraft:glowstone_*", "age": 6},
    {"pattern": "minecraft:amethyst_*", "age": 7},
    {"pattern": "minecraft:enchanted_book", "age": 7},
    # The Bumblezone (Age 4) is entered by throwing an ender pearl at a bee nest; endermen roam from Age 1.
    # Eyes, chests and the End stay at Age 10.
    {"pattern": "minecraft:ender_pearl", "age": 4},
    {"pattern": "minecraft:ender_*", "age": 10},
    {"pattern": "minecraft:echo_shard", "age": 11},
    {"pattern": "minecraft:sculk_*", "age": 11},
    {"pattern": "minecraft:elytra", "age": 10},
    {"pattern": "minecraft:dragon_*", "age": 10},
    {"pattern": "minecraft:*shulker_box", "age": 10},
    {"pattern": "minecraft:shulker_shell", "age": 10},
    {"pattern": "minecraft:end_crystal", "age": 10},
    {"pattern": "amendments:dragon_charge", "age": 10},
    {"pattern": "quark:dragon_scale", "age": 10},
    # Wither is a mandatory Age 6 boss; keep beacon gated at Age 13.
    {"pattern": "minecraft:nether_star", "age": 6},
    {"pattern": "minecraft:beacon", "age": 13},
    # Creative, debug, and admin items stay locked at Age 16.
    {"pattern": "*:creative_*", "age": 16},
    {"pattern": "*:*_creative", "age": 16},
    {"pattern": "*:*_creative_controller", "age": 16},
    {"pattern": "*:debug_*", "age": 16},
    {"pattern": "*:debug", "age": 16},
    {"pattern": "*:*_debug_stick", "age": 16},
    {"pattern": "*:admin_configurator", "age": 16},
    {"pattern": "*:vertical_creative_gearbox", "age": 16},
    {"pattern": "*:module_creative_flight", "age": 16},
    {"pattern": "occultism:miner_debug_unspecialized", "age": 16},
    {"pattern": "bigreactors:basic_turbinecreativesteamgenerator", "age": 16},
    {"pattern": "bigreactors:reinforced_reactorcreativewatergenerator", "age": 16},
    {"pattern": "bigreactors:reinforced_turbinecreativesteamgenerator", "age": 16},
    {"pattern": "pointblank:ammocreative", "age": 16},
    {"pattern": "zerocore:debugtool", "age": 16},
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
        "bronze:bronze_ingot": 4,
        "mekanism:ingot_bronze": 4,
        "mekanism:ingot_steel": 6,
        "immersiveengineering:ingot_steel": 6,
        "ars_nouveau:source_gem": 7,
        "create:andesite_alloy": 8,
        "computercraft:computer_normal": 11,
        "eternal_starlight:starlit_diamond": 12,
        "draconicevolution:awakened_draconium_ingot": 14,
        "avaritia:infinity_ingot": 16,
        # Re-tier early-locked niche/OP items needing Nether Star (now Age 6) or higher-Age materials
        "alexsmobs:transmutation_table": 6,
        "aquaculture:nether_star_hook": 6,
        "constructionstick:template_unbreakable": 6,
        "productivelib:upgrade_productivity_2": 6,
        "productivelib:upgrade_time_2": 6,
        "meadow:alpine_copper_ore": 3,
        "meadow:alpine_iron_ore": 5,
        "comforts:rope_and_nail": 5,
        "sereneseasons:season_sensor": 6,
        "beachparty:beachparty_banner": 6,
        "xpbook:xp_tome": 4,
        "torchmaster:megatorch": 5,
        "torchmaster:feral_flare_lantern": 5,
        "trashcans:liquid_trash_can": 5,
        "itemcollectors:basic_collector": 4,
        "itemcollectors:advanced_collector": 10,
        "the_bumblezone:honey_bucket": 5,
        "the_bumblezone:royal_jelly_bucket": 5,
        "spelunkery:sluice_grate": 5,
        "spelunkery:salt_lamp": 5,
        "spelunkery:raw_iron_nugget": 5,
        "spelunkery:diamond_shard": 5,
        "spelunkery:compression_blast_miner": 6,
        "spelunkery:tuning_fork": 7,
        "spelunkery:raw_zinc_nugget": 8,
        "spelunkery:echo_fork": 11,
        "twilightforest:fiery_pickaxe": 6,
        "twilightforest:fiery_sword": 6,
        "tconstruct:slime_wings": 10,
        "tconstruct:end_fluid_cannon": 10,
        "tconstruct:creative_slot": 16,
        "alexsmobs:tarantula_hawk_elytra": 10,
        "alexscaves:siren_light": 10,
        "alexscaves:remote_detonator": 10,
        "alexscaves:polymer_plate": 10,
        "easy_villagers:auto_trader": 6,
        "garnished:shelled_dumpling": 10,
        "garnished:farseer_brew": 10,
        "garnished:ender_egg_shell": 10,
        "garnished:certus_quartz_hatchet": 11,
        "garnished:fluix_hatchet": 11,
        "garnished:warden_hatchet": 11,
        "delightful:certus_quartz_knife": 11,
        "delightful:fluix_knife": 11,
        "dungeonsdelight:echo_rock_candy": 11,
        "productivebees:powered_centrifuge": 10,
        "productivebees:dragon_egg_hive": 10,
        "productivelib:upgrade_productivity_3": 11,
        "jeg:hypersonic_cannon": 11,
        "jeg:subsonic_rifle": 11,
        "jeg:supersonic_shotgun": 11,
        "ars_nouveau:lingering_flask_cannon": 10,
        "ars_nouveau:scryers_crystal": 10,
        "ars_nouveau:scryers_oculus": 10,
        "ars_nouveau:thread_gliding": 10,
        "ars_nouveau:spell_sensor": 11,
        "ars_nouveau:thread_life_drain": 11,
        "ars_additions:stabilized_warp_index": 10,
        "irons_spellbooks:cinderous_soulcaller": 11,
        "irons_spellbooks:eldritch_manuscript": 11,
        "hexerei:ender_satchel": 10,
        "forbidden_arcanus:arcane_dragon_egg": 10,
        "forbidden_arcanus:draco_arcanus_arrow": 10,
        "forbidden_arcanus:spectral_eye_amulet": 10,
        "wands:magic_bag_2": 10,
        "dndesires:dragon_breathing_sail": 10,
        "railways:remote_lens": 10,
        "createrailwaysnavigator:penalty_anchor": 10,
        "createoreexcavation:vein_finder": 10,
        "create_connected:fan_ending_catalyst_dragon_head": 10,
        "create_connected:fan_enriched_catalyst": 10,
        "createaddition:digital_adapter": 11,
        "pneumaticcraft:chunkloader_upgrade": 10,
        "pneumaticcraft:elytra_upgrade": 10,
        "pneumaticcraft:jet_boots_upgrade_5": 10,
        "pneumaticcraft:search_upgrade": 10,
        "pneumaticcraft:vacuum_trap": 10,
        "immersiveengineering:resonanz_engineering": 11,
        "immersiveposts:fence_lead": 10,
        "immersiveposts:fence_uranium": 10,
        "immersivegeology:drill_head_titanium": 11,
        "immersivegeology:fence_titanium": 11,
        "immersivetechnology:nuclear_engineering": 10,
        "pipez:gas_pipe": 10,
        "powah:ender_core": 10,
        "enderio:big_advanced_item_filter": 10,
        "modularrouters:vacuum_module": 10,
        "modularrouters:sender_module_3": 10,
        "chunkloaders:ultimate_chunk_loader": 10,
        "functionalstorage:ender_drawer": 10,
        "simplemagnets:advancedmagnet": 10,
        "easy_mob_farm:void_binding_chain": 10,
        "oritech:biosteel_ingot": 9,
        "oritech:arcane_augment_station": 10,
        "oritech:jetpack_elytra": 10,
        "ae2cs:ender_blank_print_press": 12,
        "fulleng:extended_pattern_access_terminal": 12,
        "ae2lt:module_dig_affinity": 13,
        "advanced_ae:night_vision_card": 13,
        "malum:uranium_node": 10,
        "ad_astra:cryo_freezer": 12,
        "ad_astra:energizer": 12,
        "ad_astra:oxygen_sensor": 12,
        "ad_astra:sky_stone": 12,
        "immersiveengineering:slab_storage_uranium": 10,
        "oritech:jetpack_exo_elytra": 10,
    })
    # Explicit Age 1 natural overworld foods, crops, fruits, fish, bananas, wild flora, and Quark woods
    # (never using broad #c:seeds / #c:foods/* / #minecraft:logs tags, which leak dim/endgame items).
    natural_age1 = {
        "farmersdelight": (
            "tomato", "cabbage", "cabbage_leaf", "onion", "rice", "rice_panicle", "rotten_tomato",
            "pumpkin_slice", "straw", "rope", "canvas", "minced_beef", "bacon", "cooked_bacon",
            "chicken_cuts", "cooked_chicken_cuts", "cod_slice", "cooked_cod_slice",
            "salmon_slice", "cooked_salmon_slice", "mutton_chops", "cooked_mutton_chops",
            "ham", "smoked_ham", "fried_egg", "melon_popsicle", "fruit_salad", "milk_bottle",
        ),
        "farm_and_charm": (
            "barley", "corn", "kernels", "lettuce", "oat", "onion", "strawberry", "tomato",
            "bacon", "chicken_parts", "lamb_ham", "minced_beef",
        ),
        "delightful": (
            "acorn", "roasted_acorn", "cantaloupe", "cantaloupe_slice", "cantaloupe_seeds",
            "cantaloupe_popsicle", "mini_melon", "salmonberries", "salmonberry_pips",
            "wild_salmonberries", "cactus_flesh", "cactus_steak", "chopped_clover",
            "green_tea_leaf", "raw_goat", "cooked_goat", "venison_chops", "cooked_venison_chops",
            "animal_fat", "sturgeon_roe", "aged_roe", "caviar",
            "marshmallow_stick", "cooked_marshmallow_stick",
        ),
        "alexsmobs": (
            "banana", "banana_peel", "acacia_blossom", "maggot", "raw_catfish", "cooked_catfish",
            "lobster_tail", "cooked_lobster_tail", "flying_fish", "blobfish",
        ),
        "aquaculture": (
            "algae", "arapaima", "atlantic_cod", "atlantic_halibut", "atlantic_herring",
            "bayad", "blackfish", "bluegill", "boulti", "brown_shrooma", "brown_trout",
            "capitaine", "carp", "catfish", "fish_fillet_cooked", "fish_fillet_raw", "gar",
            "goldfish", "largemouth_bass", "muskellunge", "pacific_halibut", "perch",
            "pink_salmon", "piranha", "pollock", "rainbow_trout", "red_grouper", "red_shrooma",
            "smallmouth_bass", "sushi", "synodontis", "tambaqui", "tuna", "turtle_soup",
        ),
        "herbalbrews": (
            "coffee_beans", "green_tea_leaf", "rooibos_leaf", "yerba_mate_leaf",
            "tea_blossom", "hibiscus", "lavender", "lavender_blossom",
        ),
        "quark": (
            "ancient_boat", "ancient_bookshelf", "ancient_button", "ancient_chest",
            "ancient_chest_boat", "ancient_door", "ancient_fence", "ancient_fence_gate",
            "ancient_fruit", "ancient_hanging_sign", "ancient_hedge", "ancient_ladder",
            "ancient_leaf_carpet", "ancient_leaves", "ancient_log", "ancient_planks",
            "ancient_planks_slab", "ancient_planks_stairs", "ancient_planks_vertical_slab",
            "ancient_post", "ancient_pressure_plate", "ancient_sapling", "ancient_sign",
            "ancient_trapdoor", "ancient_wood", "hollow_ancient_log",
            "stripped_ancient_log", "stripped_ancient_post", "stripped_ancient_wood",
            "azalea_boat", "azalea_bookshelf", "azalea_button", "azalea_chest",
            "azalea_chest_boat", "azalea_door", "azalea_fence", "azalea_fence_gate",
            "azalea_hanging_sign", "azalea_hedge", "azalea_ladder", "azalea_leaf_carpet",
            "azalea_leaves", "azalea_log", "azalea_planks", "azalea_planks_slab",
            "azalea_planks_stairs", "azalea_planks_vertical_slab", "azalea_post",
            "azalea_pressure_plate", "azalea_sign", "azalea_trapdoor", "azalea_wood",
            "hollow_azalea_log", "stripped_azalea_log", "stripped_azalea_post",
            "stripped_azalea_wood",
            "blossom_boat", "blossom_bookshelf", "blossom_button", "blossom_chest",
            "blossom_chest_boat", "blossom_door", "blossom_fence", "blossom_fence_gate",
            "blossom_hanging_sign", "blossom_ladder", "blossom_log", "blossom_planks",
            "blossom_planks_slab", "blossom_planks_stairs", "blossom_planks_vertical_slab",
            "blossom_post", "blossom_pressure_plate", "blossom_sign", "blossom_trapdoor",
            "blossom_wood", "hollow_blossom_log", "stripped_blossom_log",
            "stripped_blossom_post", "stripped_blossom_wood",
            "blue_blossom_hedge", "blue_blossom_leaf_carpet", "blue_blossom_leaves", "blue_blossom_sapling",
            "lavender_blossom_hedge", "lavender_blossom_leaf_carpet", "lavender_blossom_leaves", "lavender_blossom_sapling",
            "orange_blossom_hedge", "orange_blossom_leaf_carpet", "orange_blossom_leaves", "orange_blossom_sapling",
            "red_blossom_hedge", "red_blossom_leaf_carpet", "red_blossom_leaves", "red_blossom_sapling",
            "yellow_blossom_hedge", "yellow_blossom_leaf_carpet", "yellow_blossom_leaves", "yellow_blossom_sapling",
        ),
    }
    for ns, names in natural_age1.items():
        for name in names:
            item_id = f"{ns}:{name}"
            if item_id in registered:
                config["items"][item_id] = 1
    # Properly tier metal/mod knives & cleavers from delightful and dungeonsdelight (formerly Age 2).
    knife_tiers = {
        3: {
            "delightful": ("copper_knife", "tin_knife"),
        },
        5: {
            "dungeonsdelight": (
                "iron_cleaver", "golden_cleaver", "diamond_cleaver", "ironwood_cleaver",
                "knightmetal_cleaver", "steeleaf_cleaver", "zanite_cleaver", "gravitite_cleaver",
                "ironwood_knife", "knightmetal_knife", "steeleaf_knife", "zanite_knife", "gravitite_knife",
            ),
            "delightful": (
                "holystone_knife", "skyroot_knife", "zanite_knife", "gravitite_knife",
                "skyjade_knife", "stratus_knife", "ironwood_knife", "knightmetal_knife",
                "steeleaf_knife", "emerald_knife", "lapis_lazuli_knife",
            ),
        },
        6: {
            "dungeonsdelight": ("netherite_cleaver", "steel_cleaver", "fiery_cleaver", "fiery_knife"),
            "delightful": (
                "steel_knife", "silver_knife", "cloggrum_knife", "froststeel_knife",
                "utherium_knife", "forgotten_knife", "gilded_netherite_knife",
                "netherite_opal_knife", "nether_quartz_knife", "gilded_quartz_knife",
                "soul_steel_knife", "blazing_knife",
            ),
        },
        7: {
            "delightful": ("amethyst_knife", "large_amethyst_knife", "draco_arcanus_knife"),
        },
        8: {
            "delightful": (
                "brass_knife", "zinc_knife", "aluminum_knife", "constantan_knife",
                "electrum_knife", "lead_knife", "nickel_knife", "invar_knife", "rose_gold_knife",
            ),
        },
        10: {
            "delightful": ("osmium_knife", "refined_glowstone_knife", "refined_obsidian_knife"),
        },
        11: {
            "delightful": ("warden_knife", "resonarium_knife"),
        },
    }
    for age, by_ns in knife_tiers.items():
        for ns, names in by_ns.items():
            for name in names:
                item_id = f"{ns}:{name}"
                if item_id in registered:
                    config["items"][item_id] = age
    for creative_item in (
        "storagedrawers:creative_storage_upgrade",
        "enderio:creative_power",
        "refinedstorage:creative_controller",
        "refinedstorage:creative_fluid_storage_disk",
        "refinedstorage:creative_storage_disk",
        "refinedstorage:creative_wireless_grid",
        "mekanism:creative_bin",
        "mekanism:creative_chemical_tank",
        "mekanism:creative_energy_cube",
        "mekanism:creative_fluid_tank",
        "ae2:creative_energy_cell",
        "draconicevolution:creative_capacitor",
        "draconicevolution:creative_op_capacitor",
    ):
        if creative_item in registered:
            config["items"][creative_item] = 16
    for age, names in BACKPACK_AGES.items():
        for name in names:
            if BACKPACK + name in registered:   # ids that do not exist in this version are skipped
                config["items"][BACKPACK + name] = age
    compat = {i: a for i, a in compat_variant_ages().items() if i not in config["items"]}
    config["items"].update(compat)
    print(f"compat variants raised to their craft Age: {len(compat)}")
    config["patterns"] = VANILLA_PATTERNS
    config["tags"] = {
        "c:dusts/aluminum": 8,
        "c:dusts/bronze": 4,
        "c:dusts/cobalt": 5,
        "c:dusts/copper": 8,
        "c:dusts/electrum": 8,
        "c:dusts/gold": 8,
        "c:dusts/iron": 8,
        "c:dusts/lead": 7,
        "c:dusts/magnesium": 9,
        "c:dusts/nickel": 8,
        "c:dusts/osmium": 10,
        "c:dusts/platinum": 9,
        "c:dusts/salt": 1,
        "c:dusts/saltpeter": 3,
        "c:dusts/silver": 6,
        "c:dusts/steel": 6,
        "c:dusts/sulfur": 3,
        "c:dusts/thorium": 10,
        "c:dusts/tin": 3,
        "c:dusts/uranium": 10,
        "c:dusts/zinc": 8,
        "c:gears/copper": 8,
        "c:gears/gold": 8,
        "c:gears/iron": 8,
        "c:ingots/aluminum": 8,
        "c:ingots/bronze": 4,
        "c:ingots/cobalt": 5,
        "c:ingots/copper": 3,
        "c:ingots/electrum": 8,
        "c:ingots/iron": 5,
        "c:ingots/lead": 7,
        "c:ingots/magnesium": 9,
        "c:ingots/nickel": 8,
        "c:ingots/osmium": 10,
        "c:ingots/platinum": 9,
        "c:ingots/silver": 6,
        "c:ingots/steel": 6,
        "c:ingots/thorium": 10,
        "c:ingots/tin": 3,
        "c:ingots/titanium": 11,
        "c:ingots/uranium": 10,
        "c:ingots/zinc": 8,
        "c:nuggets/aluminum": 8,
        "c:nuggets/bronze": 4,
        "c:nuggets/cobalt": 5,
        "c:nuggets/copper": 3,
        "c:nuggets/electrum": 8,
        "c:nuggets/gold": 1,
        "c:nuggets/iron": 5,
        "c:nuggets/lead": 7,
        "c:nuggets/magnesium": 9,
        "c:nuggets/nickel": 8,
        "c:nuggets/osmium": 10,
        "c:nuggets/platinum": 9,
        "c:nuggets/silver": 6,
        "c:nuggets/steel": 6,
        "c:nuggets/thorium": 10,
        "c:nuggets/tin": 3,
        "c:nuggets/titanium": 11,
        "c:nuggets/uranium": 10,
        "c:nuggets/zinc": 8,
        "c:ores/aluminum": 8,
        "c:ores/cobalt": 5,
        "c:ores/lead": 7,
        "c:ores/magnesium": 9,
        "c:ores/nickel": 8,
        "c:ores/osmium": 10,
        "c:ores/platinum": 9,
        "c:ores/silver": 6,
        "c:ores/thorium": 10,
        "c:ores/tin": 3,
        "c:ores/uranium": 10,
        "c:ores/zinc": 8,
        "c:plates/aluminum": 8,
        "c:plates/copper": 8,
        "c:plates/electrum": 8,
        "c:plates/gold": 8,
        "c:plates/iron": 8,
        "c:plates/lead": 7,
        "c:plates/nickel": 8,
        "c:plates/silver": 6,
        "c:plates/steel": 6,
        "c:plates/uranium": 10,
        "c:plates/zinc": 8,
        "c:raw_materials/aluminum": 8,
        "c:raw_materials/bronze": 4,
        "c:raw_materials/cobalt": 5,
        "c:raw_materials/lead": 7,
        "c:raw_materials/magnesium": 9,
        "c:raw_materials/nickel": 8,
        "c:raw_materials/osmium": 10,
        "c:raw_materials/platinum": 9,
        "c:raw_materials/silver": 6,
        "c:raw_materials/thorium": 10,
        "c:raw_materials/tin": 3,
        "c:raw_materials/uranium": 10,
        "c:raw_materials/zinc": 8,
        "c:rods/aluminum": 8,
        "c:rods/copper": 8,
        "c:rods/electrum": 8,
        "c:rods/gold": 8,
        "c:rods/iron": 8,
        "c:rods/lead": 7,
        "c:rods/nickel": 8,
        "c:rods/silver": 6,
        "c:rods/steel": 6,
        "c:rods/uranium": 10,
        "c:storage_blocks/aluminum": 8,
        "c:storage_blocks/bronze": 4,
        "c:storage_blocks/cobalt": 5,
        "c:storage_blocks/electrum": 8,
        "c:storage_blocks/lead": 7,
        "c:storage_blocks/magnesium": 9,
        "c:storage_blocks/nickel": 8,
        "c:storage_blocks/osmium": 10,
        "c:storage_blocks/platinum": 9,
        "c:storage_blocks/raw_aluminum": 8,
        "c:storage_blocks/raw_bronze": 4,
        "c:storage_blocks/raw_cobalt": 5,
        "c:storage_blocks/raw_lead": 7,
        "c:storage_blocks/raw_nickel": 8,
        "c:storage_blocks/raw_osmium": 10,
        "c:storage_blocks/raw_platinum": 9,
        "c:storage_blocks/raw_silver": 6,
        "c:storage_blocks/raw_thorium": 10,
        "c:storage_blocks/raw_tin": 3,
        "c:storage_blocks/raw_uranium": 10,
        "c:storage_blocks/raw_zinc": 8,
        "c:storage_blocks/saltpeter": 3,
        "c:storage_blocks/silver": 6,
        "c:storage_blocks/steel": 6,
        "c:storage_blocks/thorium": 10,
        "c:storage_blocks/tin": 3,
        "c:storage_blocks/uranium": 10,
        "c:storage_blocks/zinc": 8,
        "c:wires/copper": 8,
        "c:wires/electrum": 8,
        "c:wires/gold": 8,
        "c:wires/iron": 8,
    }
    all_namespaces = sorted(set(namespaces) | set(NAMESPACE_AGE))
    config["namespaces"] = {ns: NAMESPACE_AGE.get(ns, 16) for ns in all_namespaces}
    config.setdefault("_comment", "Age locks resolve exempt_items -> exact item -> ordered patterns -> tags -> namespace -> fallback. Unknown namespaces default to Age 16 until mapped.")
    AGES_FILE.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    unknown = [ns for ns in namespaces if ns not in NAMESPACE_AGE]
    print(f"Wrote {AGES_FILE.relative_to(ROOT)}: {len(registered)} known items, {len(all_namespaces)} explicit namespaces, {len(unknown)} fail-closed namespace defaults, 16 Ages.")
    if unknown:
        print("Review fail-closed namespaces: " + ", ".join(unknown))


if __name__ == "__main__":
    main()
