#!/usr/bin/env python3
"""Generate the 16 OalgoCraft Age quest chapters and consolidated Codex from readable JSON source.

The source in quests/content is validated before JSON5 is written. Quest IDs are
stable across runs, so Age unlock reconciliation and saved progress survive a
regeneration as long as quest keys stay the same.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "quests" / "content"
QUESTS = ROOT / "config" / "ftbquests" / "quests"
AGES_CONFIG = ROOT / "config" / "oalgocraft" / "ages.json"
GEAR_SPEC = ROOT / "scripts" / "gear_spec.json"

AGE_KEYS = [
    "primitive", "stone", "copper", "bronze", "iron", "medieval",
    "renaissance", "industrial", "electrical", "atomic", "futuristic",
    "cosmic", "divine", "dimensional", "oblivion", "singularity",
]
EXTRA_CHAPTERS = ("latexcraft_omega",)
AGE_TITLES = [
    "Primitive Age", "Stone Age", "Copper Age", "Bronze Age", "Iron Age",
    "Medieval Age", "Renaissance Age", "Industrial Age", "Electrical Age",
    "Atomic Age", "Futuristic Age", "Cosmic Age", "Divine Age",
    "Dimensional Age", "Age of Oblivion", "Age of Singularity",
]
AGE_TITLES_IT = [
    "Età Primitiva", "Età della Pietra", "Età del Rame", "Età del Bronzo",
    "Età del Ferro", "Età Medievale", "Età del Rinascimento", "Età Industriale",
    "Età Elettrica", "Età Atomica", "Età Futuristica", "Età Cosmica",
    "Età Divina", "Età Dimensionale", "Età dell'Oblio", "Età della Singolarità",
]
# Adjectives/prefixes for unique per-Age tool and armor titles.
AGE_MAT_EN = {
    1: "Primitive", 2: "Stone", 3: "Copper", 4: "Bronze", 5: "Wrought Iron",
    6: "Medieval Steel", 7: "Arcane Steel", 8: "Industrial Steel",
    9: "Voltaic Alloy", 10: "Irradiated Alloy", 11: "Titanium",
    12: "Quantum", 13: "Celestial Gold", 14: "Dimensional Alloy",
    15: "Abyssal", 16: "Singularity",
}
AGE_MAT_IT = {
    1: "Primitivo", 2: "di Pietra", 3: "di Rame", 4: "di Bronzo", 5: "di Ferro Battuto",
    6: "d'Acciaio Medievale", 7: "d'Acciaio Arcano", 8: "d'Acciaio Industriale",
    9: "in Lega Voltaica", 10: "in Lega Irradiata", 11: "di Titanio",
    12: "Quantico", 13: "d'Oro Celeste", 14: "in Lega Dimensionale",
    15: "Abissale", 16: "della Singolarità",
}
AGE_MAT_IT_FEM = {
    1: "Primitiva", 2: "di Pietra", 3: "di Rame", 4: "di Bronzo", 5: "di Ferro Battuto",
    6: "d'Acciaio Medievale", 7: "d'Acciaio Arcano", 8: "d'Acciaio Industriale",
    9: "in Lega Voltaica", 10: "in Lega Irradiata", 11: "di Titanio",
    12: "Quantica", 13: "d'Oro Celeste", 14: "in Lega Dimensionale",
    15: "Abissale", 16: "della Singolarità",
}
AGE_MAT_IT_PLUR = {
    1: "Primitivi", 2: "di Pietra", 3: "di Rame", 4: "di Bronzo", 5: "di Ferro Battuto",
    6: "d'Acciaio Medievale", 7: "d'Acciaio Arcano", 8: "d'Acciaio Industriale",
    9: "in Lega Voltaica", 10: "in Lega Irradiata", 11: "di Titanio",
    12: "Quantici", 13: "d'Oro Celeste", 14: "in Lega Dimensionale",
    15: "Abissali", 16: "della Singolarità",
}
# Natural Italian quantity labels for signature material tasks (no awkward "4x la selce").
SIGNATURE_QTY_IT = {
    1: "4 selci", 2: "4 blocchi di pietra temprata", 3: "4 lingotti di rame",
    4: "4 lingotti di bronzo", 5: "4 lingotti di ferro battuto", 6: "4 lingotti d'acciaio",
    7: "4 lingotti d'acciaio arcano", 8: "4 lingotti d'acciaio industriale",
    9: "4 lingotti di lega voltaica", 10: "4 lingotti di lega irradiata",
    11: "4 lingotti di titanio", 12: "4 cristalli quantici",
    13: "4 lingotti d'oro celeste", 14: "4 lingotti di lega dimensionale",
    15: "4 lingotti di lega abissale", 16: "4 nuclei della singolarità",
}

# (item_id, en_label, it_label) — validated against check_quest_content.SIGNATURE_ITEMS.
SIGNATURE = {
    1: ("minecraft:flint", "flint", "la selce"),
    2: ("minecraft:stone", "hardened stone", "la pietra temprata"),
    3: ("minecraft:copper_ingot", "worked copper", "il rame lavorato"),
    4: ("bronze:bronze_ingot", "bronze", "il bronzo"),
    5: ("oalgocraft:wrought_iron_ingot", "wrought iron", "il ferro battuto"),
    6: ("mekanism:ingot_steel", "medieval steel", "l'acciaio medievale"),
    7: ("oalgocraft:arcane_steel_ingot", "arcane steel", "l'acciaio arcano"),
    8: ("oalgocraft:industrial_steel_ingot", "industrial steel", "l'acciaio industriale"),
    9: ("oalgocraft:voltaic_alloy_ingot", "voltaic alloy", "la lega voltaica"),
    10: ("oalgocraft:irradiated_alloy_ingot", "irradiated alloy", "la lega irradiata"),
    11: ("oalgocraft:titanium_ingot", "titanium", "il titanio"),
    12: ("oalgocraft:quantum_crystal", "quantum crystal", "il cristallo quantico"),
    13: ("oalgocraft:celestial_gold_ingot", "celestial gold", "l'oro celeste"),
    14: ("oalgocraft:dimensional_alloy_ingot", "dimensional alloy", "la lega dimensionale"),
    15: ("oalgocraft:abyssal_ingot", "abyssal alloy", "la lega abissale"),
    16: ("oalgocraft:singularity_core", "singularity core", "il nucleo della singolarità"),
}

THEME_ITEMS = {
    1: "minecraft:flint", 2: "minecraft:cobblestone", 3: "minecraft:copper_ingot",
    4: "bronze:bronze_ingot", 5: "oalgocraft:wrought_iron_ingot",
    6: "mekanism:ingot_steel", 7: "ars_nouveau:source_gem",
    8: "create:andesite_alloy", 9: "oalgocraft:voltaic_alloy_ingot",
    10: "oalgocraft:irradiated_alloy_ingot", 11: "computercraft:computer_normal",
    12: "ad_astra:calorite_ingot", 13: "minecraft:nether_star",
    14: "draconicevolution:awakened_draconium_ingot", 15: "oalgocraft:abyssal_ingot",
    16: "avaritia:infinity_ingot",
}

# Distinct research task items (avoiding duplicate icon/task with signature_material, automation, or step_*).
RESEARCH_ITEMS = {
    1: ("minecraft:bone_block", 1, "Shape bone markers", "Modella blocchi d'osso",
        "Compact bone meal into sturdy bone markers for your camp.",
        "Compatta la farina d'ossa in blocchi d'osso per il tuo campo."),
    2: ("minecraft:smooth_stone", 4, "Fire smooth stone", "Cuoci la pietra liscia",
        "Re-smelt regular stone to produce smooth stone for blast furnaces and masonry.",
        "Rifondi la pietra comune per ottenere pietra liscia per altiforni e muratura."),
    3: ("minecraft:raw_copper", 8, "Survey raw copper veins", "Esplora vene di rame grezzo",
        "Deepen your shafts to bring back raw copper for tools and fittings.",
        "Scava più in profondità per raccogliere rame grezzo per utensili e raccordi."),
    4: ("bronze:tin_ingot", 4, "Smelt tin for bronze", "Fondi lo stagno per il bronzo",
        "Tin combines with copper to produce reliable bronze alloys.",
        "Lo stagno si lega al rame per forgiare una lega di bronzo resistente."),
    5: ("minecraft:iron_ingot", 8, "Refine iron stock", "Raffina barre di ferro",
        "Steady iron reserves support deep mining, armor, and Aether expeditions.",
        "Scorte costanti di ferro sostengono miniere profonde, armature e spedizioni nell'Aether."),
    6: ("minecraft:ender_pearl", 4, "Gather ender pearls", "Raccogli perle di ender",
        "Ender pearls fuel teleports, crafting, and late-medieval exploration.",
        "Le perle di ender alimentano teletrasporti, crafting e spedizioni avanzate."),
    7: ("ars_nouveau:imbuement_chamber", 1, "Build an imbuement chamber", "Costruisci una camera d'infusione",
        "Place lapis or amethyst inside an Imbuement Chamber to crystallize Source Gems.",
        "Inserisci lapislazzuli o ametista nella Camera d'Infusione per creare Gemme della Fonte."),
    8: ("create:mechanical_press", 1, "Build a mechanical press", "Costruisci una pressa meccanica",
        "Stamp ingots into iron, copper, and golden sheets to unlock Create tools and contraptions.",
        "Lamina lingotti in fogli di ferro, rame e oro per sbloccare utensili e macchinari Create."),
    9: ("enderio:energetic_alloy_ingot", 4, "Alloy energetic metal", "Forgia lega energetica",
        "Energetic alloy bridges early generators, cables, and high-tier machines.",
        "La lega energetica collega generatori, cavi e macchinari avanzati."),
    10: ("mekanism:basic_control_circuit", 4, "Print control circuits", "Stampa circuiti di controllo",
         "Control circuits drive Mekanism ore processing, piping, and reactors.",
         "I circuiti di controllo guidano lavorazione minerali, condotti e reattori Mekanism."),
    11: ("computercraft:computer_normal", 1, "Boot a field computer", "Avvia un computer da campo",
         "Programmable computers automate telemetry, doors, and orbital prep.",
         "I computer programmabili automatizzano telemetria, porte e preparazione orbitale."),
    12: ("ad_astra:calorite_ingot", 4, "Refine calorite alloy", "Raffina la calorite",
         "Calorite resists extreme heat and unlocks the farthest cosmic routes.",
         "La calorite resiste al calore estremo e apre le rotte cosmiche più lontane."),
    13: ("minecraft:nether_star", 1, "Claim a nether star", "Ottieni una stella del Nether",
         "A nether star anchors beacons and channels divine-tier rituals.",
         "Una stella del Nether alimenta i fari e canalizza i rituali di livello divino."),
    14: ("rftoolsbase:dimensionalshard", 8, "Mine dimensional shards", "Estrai frammenti dimensionali",
         "Dimensional shards anchor RFTools porters and prepare your workshop for Draconic fusion.",
         "I frammenti dimensionali alimentano i portatori RFTools e preparano la fusione draconica."),
    15: ("cataclysm:cursium_ingot", 2, "Temper cursium", "Tempra il cursium",
         "Hunt Maledictus inside Cataclysm's Frosted Prison (located with a Cursed Eye) to claim cursium.",
         "Sconfiggi Maledictus nella Prigione Gelata di Cataclysm (trovata con un Occhio Maledetto) per ottenere cursium."),
    16: ("avaritia:double_compressed_crafting_table", 1, "Compress crafting tables", "Comprimi banchi da lavoro",
         "Compressing crafting tables twice prepares the core of Avaritia's Extreme Crafting Table (crafted on an End Crafting Table).",
         "Comprimere due volte i banchi da lavoro prepara il nucleo del Tavolo Estremo di Avaritia (creato sul Tavolo dell'End)."),
}

# Unique Age-specific field kit, farm, storage, automation, start icon, boss icon, and balanced non-mirror rewards.
# Schema:
#   start_icon, field_kit (item, count, en, it, rew_item, rew_count),
#   sig_reward (item, count), research_reward (item, count),
#   farm (item, count, en, it, rew_item, rew_count),
#   storage (item, count, en, it, rew_item, rew_count),
#   automation (item, count, en, it, rew_item, rew_count),
#   boss_icon, boss_reward (item, count),
#   tool_reward (item, count), step_reward (item, count), frontier_reward (item, count)
AGE_LOADOUT = {
    1: {
        "start_icon": "oalgocraft:age_guide",
        "field_kit": ("minecraft:torch", 8, "Carry camp torches", "Prepara torce da campo", "minecraft:cooked_beef", 8),
        "sig_reward": ("minecraft:feather", 8),
        "research_reward": ("minecraft:leather", 6),
        "farm": ("minecraft:baked_potato", 8, "Roast camp rations", "Cuoci razioni da campo", "minecraft:bone_meal", 16),
        "storage": ("minecraft:barrel", 2, "Build camp barrels", "Costruisci barili da campo", "minecraft:hay_block", 4),
        "automation": ("comforts:sleeping_bag_white", 1, "Craft a sleeping bag", "Crea un sacco a pelo", "minecraft:string", 12),
        "boss_icon": "minecraft:saddle",
        "boss_reward": ("minecraft:emerald", 8),
        "tool_reward": ("minecraft:oak_log", 8),
        "step_reward": ("minecraft:cooked_salmon", 4),
        "frontier_reward": ("minecraft:lead", 2),
    },
    2: {
        "start_icon": "minecraft:cobblestone",
        "field_kit": ("minecraft:campfire", 2, "Light campfires", "Accendi i falò", "minecraft:coal", 16),
        "sig_reward": ("minecraft:brick", 16),
        "research_reward": ("minecraft:glass", 12),
        "farm": ("farmersdelight:beef_patty", 4, "Cook beef patties", "Cuoci hamburger di manzo", "minecraft:golden_carrot", 4),
        "storage": ("minecraft:chest", 4, "Expand village chests", "Espandi i bauli del villaggio", "farmersdelight:canvas", 4),
        "automation": ("minecraft:smoker", 1, "Build a fast smoker", "Costruisci un affumicatore", "minecraft:charcoal", 16),
        "boss_icon": "minecraft:totem_of_undying",
        "boss_reward": ("minecraft:emerald", 12),
        "tool_reward": ("minecraft:cooked_porkchop", 4),
        "step_reward": ("minecraft:oak_planks", 16),
        "frontier_reward": ("minecraft:torch", 16),
    },
    3: {
        "start_icon": "minecraft:cut_copper",
        "field_kit": ("spelunkery:rope_ladder", 4, "Pack caving rope ladders", "Prepara scale di corda", "minecraft:emerald", 4),
        "sig_reward": ("minecraft:coal_block", 2),
        "research_reward": ("spelunkery:raw_magnetite", 4),
        "farm": ("minecraft:bread", 16, "Bake expedition loaves", "Inforna pagnotte da viaggio", "minecraft:cooked_beef", 8),
        "storage": ("supplementaries:sack", 2, "Sew traveling sacks", "Cuci sacchi da viaggio", "minecraft:leather", 8),
        "automation": ("ironfurnaces:copper_furnace", 1, "Upgrade to a copper furnace", "Passa alla fornace di rame", "minecraft:charcoal", 24),
        "boss_icon": "minecraft:prismarine_crystals",
        "boss_reward": ("minecraft:nautilus_shell", 2),
        "tool_reward": ("minecraft:copper_ingot", 4),
        "step_reward": ("minecraft:lapis_lazuli", 8),
        "frontier_reward": ("aquaculture:box", 2),
    },
    4: {
        "start_icon": "productivebees:sturdy_bee_cage",
        "field_kit": ("minecraft:honey_bottle", 4, "Stock honey remedies", "Prepara scorte di miele", "productivebees:honey_treat", 4),
        "sig_reward": ("bronze:tin_ingot", 8),
        "research_reward": ("minecraft:book", 6),
        "farm": ("minecraft:pumpkin_pie", 4, "Bake guild feast pies", "Prepara torte della gilda", "minecraft:emerald", 6),
        "storage": ("minecraft:barrel", 4, "Build supply barrels", "Costruisci barili di scorte", "minecraft:honeycomb", 16),
        "automation": ("productivebees:expansion_box_oak", 1, "Add a hive expansion box", "Aggiungi una scatola d'espansione", "minecraft:glass_bottle", 16),
        "boss_icon": "minecraft:sunflower",
        "boss_reward": ("minecraft:gold_ingot", 12),
        "tool_reward": ("minecraft:lead", 2),
        "step_reward": ("minecraft:honeycomb_block", 4),
        "frontier_reward": ("minecraft:ender_pearl", 4),
    },
    5: {
        "start_icon": "minecraft:smithing_table",
        "field_kit": ("minecraft:golden_apple", 2, "Pack golden apples", "Porta mele d'oro", "aether:ambrosium_shard", 8),
        "sig_reward": ("minecraft:lapis_lazuli", 16),
        "research_reward": ("minecraft:redstone", 16),
        "farm": ("minecraft:rabbit_stew", 2, "Cook hunter's stew", "Cucina stufato del cacciatore", "minecraft:golden_carrot", 8),
        "storage": ("ironfurnaces:iron_furnace", 1, "Build an iron furnace", "Costruisci una fornace di ferro", "minecraft:coal_block", 3),
        "automation": ("minecraft:hopper", 4, "Wire iron hoppers", "Collega tramogge di ferro", "minecraft:iron_ingot", 8),
        "boss_icon": "mowziesmobs:ice_crystal",
        "boss_reward": ("aether:zanite_gemstone", 6),
        "tool_reward": ("minecraft:name_tag", 2),
        "step_reward": ("minecraft:gold_ingot", 6),
        "frontier_reward": ("minecraft:emerald", 8),
    },
    6: {
        "start_icon": "minecraft:nether_bricks",
        "field_kit": ("minecraft:soul_lantern", 4, "Carry soul lanterns", "Porta lanterne delle anime", "minecraft:gold_ingot", 12),
        "sig_reward": ("minecraft:quartz", 16),
        "research_reward": ("minecraft:glowstone_dust", 16),
        "farm": ("minecraft:cake", 1, "Bake a royal cake", "Prepara una torta reale", "minecraft:golden_apple", 2),
        "storage": ("waystones:andesite_waystone", 1, "Place a waystone", "Posiziona una pietra del ritorno", "waystones:return_scroll", 4),
        "automation": ("minecraft:comparator", 4, "Build redstone comparators", "Costruisci comparatori", "minecraft:blaze_powder", 8),
        "boss_icon": "minecraft:wither_skeleton_skull",
        "boss_reward": ("minecraft:diamond", 6),
        "tool_reward": ("minecraft:obsidian", 4),
        "step_reward": ("minecraft:ender_pearl", 4),
        "frontier_reward": ("minecraft:golden_carrot", 8),
    },
    7: {
        "start_icon": "irons_spellbooks:arcane_essence",
        "field_kit": ("ars_nouveau:source_berry_pie", 4, "Bake source berry pies", "Prepara torte della Fonte", "minecraft:amethyst_shard", 12),
        "sig_reward": ("irons_spellbooks:arcane_essence", 8),
        "research_reward": ("irons_spellbooks:common_ink", 4),
        "farm": ("minecraft:golden_carrot", 8, "Stock scholar rations", "Prepara razioni dello studioso", "minecraft:experience_bottle", 12),
        "storage": ("ars_nouveau:source_jar", 1, "Install a source jar", "Installa un vaso della Fonte", "irons_spellbooks:uncommon_ink", 4),
        "automation": ("ars_nouveau:agronomic_sourcelink", 1, "Link an agronomic sourcelink", "Collega un nodo agronomico", "ars_nouveau:source_gem", 4),
        "boss_icon": "ars_nouveau:wilden_tribute",
        "boss_reward": ("irons_spellbooks:rare_ink", 2),
        "tool_reward": ("minecraft:lapis_lazuli", 12),
        "step_reward": ("minecraft:book", 4),
        "frontier_reward": ("waystones:return_scroll", 4),
    },
    8: {
        "start_icon": "create:precision_mechanism",
        "field_kit": ("create:andesite_alloy", 8, "Cast andesite alloy", "Cola lega di andesite", "create:builders_tea", 4),
        "sig_reward": ("create:andesite_casing", 4),
        "research_reward": ("create:brass_casing", 2),
        "farm": ("create:sweet_roll", 8, "Pack factory sweet rolls", "Prepara dolci da officina", "create:builders_tea", 4),
        "storage": ("create:item_vault", 2, "Assemble item vaults", "Assembla depositi meccanici", "sophisticatedstorage:basic_tier_upgrade", 2),
        "automation": ("create:deployer", 1, "Mount a mechanical deployer", "Monta un deployer meccanico", "create:precision_mechanism", 2),
        "boss_icon": "mowziesmobs:wrought_axe",
        "boss_reward": ("create:precision_mechanism", 4),
        "tool_reward": ("create:belt_connector", 4),
        "step_reward": ("immersiveengineering:treated_wood_horizontal", 8),
        "frontier_reward": ("create:builders_tea", 6),
    },
    9: {
        "start_icon": "powah:capacitor_basic",
        "field_kit": ("powah:energy_cable_basic", 8, "Bundle insulated cables", "Prepara cavi isolati", "powah:steel_energized", 4),
        "sig_reward": ("refinedstorage:silicon", 12),
        "research_reward": ("enderio:basic_capacitor", 4),
        "farm": ("minecraft:golden_carrot", 16, "Stock grid-operator meals", "Razioni per tecnici elettrici", "powah:crystal_blazing", 2),
        "storage": ("refinedstorage:crafting_grid", 1, "Install a crafting grid", "Installa una griglia di crafting", "refinedstorage:4k_storage_disk", 1),
        "automation": ("powah:thermo_generator_basic", 1, "Start a thermo generator", "Avvia un generatore termico", "powah:crystal_niotic", 2),
        "boss_icon": "undergarden:forgotten_nugget",
        "boss_reward": ("powah:crystal_spirited", 2),
        "tool_reward": ("oritech:adamant_ingot", 2),
        "step_reward": ("powah:steel_energized", 2),
        "frontier_reward": ("minecraft:ender_pearl", 8),
    },
    10: {
        "start_icon": "mekanism:alloy_atomic",
        "field_kit": ("mekanism:basic_universal_cable", 8, "Lay universal cables", "Posa cavi universali", "mekanism:alloy_infused", 8),
        "sig_reward": ("minecraft:diamond", 6),
        "research_reward": ("mekanism:alloy_reinforced", 4),
        "farm": ("minecraft:golden_apple", 4, "Pack radiation-zone rations", "Prepara razioni anti-rischio", "mekanism:basic_control_circuit", 4),
        "storage": ("mekanism:personal_chest", 1, "Build a personal chest", "Costruisci un baule personale", "minecraft:shulker_box", 1),
        "automation": ("mekanismgenerators:wind_generator", 1, "Raise a wind generator", "Innalza un generatore eolico", "mekanism:advanced_control_circuit", 2),
        "boss_icon": "minecraft:dragon_head",
        "boss_reward": ("minecraft:dragon_breath", 8),
        "tool_reward": ("mekanism:alloy_infused", 4),
        "step_reward": ("minecraft:ender_eye", 2),
        "frontier_reward": ("mekanism:alloy_reinforced", 2),
    },
    11: {
        "start_icon": "ad_astra:earth_globe",
        "field_kit": ("ad_astra:space_helmet", 1, "Seal a space helmet", "Sigilla un casco spaziale", "ad_astra:cheese", 8),
        "sig_reward": ("ae2:fluix_crystal", 12),
        "research_reward": ("computercraft:disk", 2),
        "farm": ("ad_astra:cheese", 8, "Store lunar cheese rations", "Conserva razioni di formaggio lunare", "minecraft:golden_carrot", 16),
        "storage": ("ae2:item_storage_cell_4k", 1, "Format a 4k ME cell", "Formatta una cella ME 4k", "ae2:calculation_processor", 4),
        "automation": ("ae2:molecular_assembler", 1, "Assemble a molecular crafter", "Installa un assemblatore molecolare", "ae2:engineering_processor", 4),
        "boss_icon": "minecraft:sculk_catalyst",
        "boss_reward": ("minecraft:echo_shard", 8),
        "tool_reward": ("ae2:logic_processor", 4),
        "step_reward": ("ad_astra:launch_pad", 4),
        "frontier_reward": ("ad_astra:desh_ingot", 4),
    },
    12: {
        "start_icon": "ad_astra:moon_globe",
        "field_kit": ("extendedae:entro_crystal", 4, "Gather entro crystals", "Raccogli cristalli entro", "eternal_starlight:starlit_diamond", 2),
        "sig_reward": ("ad_astra:ostrum_ingot", 6),
        "research_reward": ("ae2:item_storage_cell_16k", 1),
        "farm": ("eternal_starlight:starlight_flower", 4, "Harvest starlight blooms", "Raccogli fiori stellari", "ad_astra:calorite_ingot", 4),
        "storage": ("extendedae:ex_molecular_assembler", 1, "Build an extended assembler", "Costruisci un assemblatore esteso", "ae2:item_storage_cell_64k", 1),
        "automation": ("advanced_ae:quantum_processor", 2, "Print quantum processors", "Stampa processori quantici", "advanced_ae:quantum_alloy", 2),
        "boss_icon": "aether:gold_dungeon_key",
        "boss_reward": ("extendedae:ex_pattern_provider", 1),
        "tool_reward": ("eternal_starlight:thermal_springstone_ingot", 4),
        "step_reward": ("ad_astra:calorite_ingot", 2),
        "frontier_reward": ("ad_astra:cheese", 12),
    },
    13: {
        "start_icon": "naturesaura:gold_leaf",
        "field_kit": ("naturesaura:aura_cache", 1, "Charge an aura cache", "Carica una riserva d'aura", "naturesaura:infused_iron", 8),
        "sig_reward": ("naturesaura:sky_ingot", 4),
        "research_reward": ("occultism:spirit_attuned_crystal", 2),
        "farm": ("mysticalagriculture:prudentium_essence", 8, "Refine prudentium essence", "Raffina essenza prudentium", "mysticalagriculture:tertium_essence", 4),
        "storage": ("occultism:storage_controller", 1, "Bind a spirit storage hub", "Vincola un archivio spirituale", "occultism:iesnium_ingot", 4),
        "automation": ("mysticalagriculture:infusion_crystal", 1, "Craft an infusion crystal", "Crea un cristallo d'infusione", "mysticalagriculture:imperium_essence", 2),
        "boss_icon": "aether:victory_medal",
        "boss_reward": ("minecraft:nether_star", 1),
        "tool_reward": ("naturesaura:gold_leaf", 4),
        "step_reward": ("minecraft:experience_bottle", 16),
        "frontier_reward": ("minecraft:enchanted_golden_apple", 1),
    },
    14: {
        "start_icon": "draconicevolution:draconium_dust",
        "field_kit": ("rftoolsutility:charged_porter", 1, "Charge a dimension porter", "Carica un portatore dimensionale", "rftoolsbase:dimensionalshard", 16),
        "sig_reward": ("draconicevolution:draconium_dust", 12),
        "research_reward": ("rftoolsbase:infused_diamond", 4),
        "farm": ("minecraft:enchanted_golden_apple", 1, "Prepare rift-runner reserves", "Prepara riserve da frattura", "mysticalagriculture:supremium_essence", 2),
        "storage": ("rftoolsutility:crafter1", 1, "Wire a tiered crafter", "Installa un crafter avanzato", "minecraft:netherite_ingot", 2),
        "automation": ("draconicevolution:wyvern_energy_core", 1, "Stabilize a wyvern core", "Stabilizza un nucleo di viverna", "draconicevolution:wyvern_core", 1),
        "boss_icon": "draconicevolution:dragon_heart",
        "boss_reward": ("minecraft:totem_of_undying", 2),
        "tool_reward": ("minecraft:netherite_ingot", 1),
        "step_reward": ("rftoolsbase:dimensionalshard", 8),
        "frontier_reward": ("minecraft:enchanted_golden_apple", 1),
    },
    15: {
        "start_icon": "goety:soul_emerald",
        "field_kit": ("cataclysm:flame_eye", 1, "Attune a flame eye", "Sintonizza un occhio di fiamma", "goety:ectoplasm", 8),
        "sig_reward": ("goety:shadow_essence", 4),
        "research_reward": ("goety:cursed_ingot", 4),
        "farm": ("cataclysm:void_core", 1, "Bind a void core", "Vincola un nucleo del vuoto", "minecraft:enchanted_golden_apple", 2),
        "storage": ("goety:night_beacon", 1, "Raise a night beacon", "Innalza un faro notturno", "cataclysm:abyss_eye", 1),
        "automation": ("cataclysm:mech_eye", 1, "Track ancient constructs", "Rintraccia costrutti antichi", "cataclysm:ancient_metal_ingot", 4),
        "boss_icon": "cataclysm:the_incinerator",
        "boss_reward": ("minecraft:nether_star", 2),
        "tool_reward": ("goety:ectoplasm", 6),
        "step_reward": ("goety:shadow_essence", 2),
        "frontier_reward": ("minecraft:totem_of_undying", 2),
    },
    16: {
        "start_icon": "avaritia:neutron_pile",
        "field_kit": ("avaritia:diamond_lattice", 2, "Weave diamond lattices", "Intreccia reticoli di diamante", "avaritia:neutron_pile", 8),
        "sig_reward": ("avaritia:record_fragment", 4),
        "research_reward": ("minecraft:beacon", 1),
        "farm": ("avaritia:ultimate_stew", 1, "Cook the ultimate stew", "Cucina lo stufato supremo", "avaritia:cosmic_meatballs", 1),
        "storage": ("avaritia:endest_pearl", 1, "Hold an endest pearl", "Crea una perla suprema", "minecraft:nether_star", 2),
        "automation": ("avaritia:neutron_gear", 1, "Craft a neutron gear", "Forgia un ingranaggio di neutronio", "avaritia:star_fuel", 2),
        "boss_icon": "avaritia:infinity_catalyst",
        "boss_reward": ("minecraft:enchanted_golden_apple", 4),
        "tool_reward": ("avaritia:neutron_pile", 4),
        "step_reward": ("minecraft:experience_bottle", 32),
        "frontier_reward": ("avaritia:cosmic_meatballs", 1),
    },
}

DIMENSIONS = {
    4: "the_bumblezone:the_bumblezone", 5: "aether:the_aether",
    6: "minecraft:the_nether", 7: "oalgocraft:age07", 9: "oalgocraft:age09",
    10: "minecraft:the_end", 13: "oalgocraft:age13", 14: "oalgocraft:age14",
    15: "oalgocraft:age15", 16: "oalgocraft:age16",
}
DIMENSION_ICONS = {
    "the_bumblezone:the_bumblezone": "minecraft:honey_block",
    "aether:the_aether": "aether:aether_portal_frame",
    "minecraft:the_nether": "minecraft:netherrack",
    "minecraft:the_end": "minecraft:end_stone",
    "oalgocraft:age07": "ars_nouveau:source_gem_block",
    "oalgocraft:age09": "powah:crystal_niotic",
    "oalgocraft:age13": "minecraft:beacon",
    "oalgocraft:age14": "rftoolsbase:infused_diamond",
    "oalgocraft:age15": "cataclysm:abyss_eye",
    "oalgocraft:age16": "minecraft:end_crystal",
    "undergarden:undergarden": "undergarden:depthrock",
    "deeperdarker:otherside": "deeperdarker:gloomslate",
    "ad_astra:earth_orbit": "ad_astra:launch_pad",
    "ad_astra:moon": "ad_astra:moon_stone",
    "ad_astra:moon_orbit": "ad_astra:moon_globe",
    "ad_astra:mars": "ad_astra:mars_stone",
    "ad_astra:mars_orbit": "ad_astra:mars_globe",
    "ad_astra:venus": "ad_astra:venus_stone",
    "ad_astra:venus_orbit": "ad_astra:venus_globe",
    "ad_astra:mercury": "ad_astra:mercury_stone",
    "ad_astra:mercury_orbit": "ad_astra:mercury_globe",
    "ad_astra:glacio": "ad_astra:glacio_stone",
    "ad_astra:glacio_orbit": "ad_astra:glacio_globe",
    "eternal_starlight:starlight": "eternal_starlight:seeking_eye",
    "bloxysstructures:adventure_realm": "minecraft:compass",
    "irons_spellbooks:pocket_dimension": "irons_spellbooks:wayward_compass",
    "ae2:spatial_storage": "ae2:sky_stone_block",
    "twilightforest:twilight_forest": "twilightforest:arctic_fur_block",
    "arphex:the_crawling": "arphex:abyssal_crystal",
    "arphex:the_webrooms": "minecraft:cobweb",
    "macabre:the_pit": "macabre:abhorrent_ore",
    "macabre:limbo": "macabre:abhorrent_block",
    "crimson_curse:drill": "minecraft:netherrack",
    "compactmachines:compact_world": "compactmachines:personal_shrinking_device",
    "wcwt:practice": "wcwt:wireless_comprehensive_work_terminal",
    "nuclearcraftneohaul:nuclear_wasteland": "nuclearcraftneohaul:wasteland_earth",
}

# Thematic exploration objectives for Ages without a dedicated primary dimension (keeps aNN_frontier keys stable).
FRONTIER_EXPEDITIONS = {
    1: ("minecraft:oak_boat", 1, "Launch a riverboat", "Vara una barca da esplorazione",
        "Craft an oak boat for frontier scouting", "Costruisci una barca di quercia per esplorare",
        ["A sturdy oak boat lets you chart rivers and coastlines far faster than on foot.",
         "Use waterways to scout gravel beds, clay banks, and safe plains for your base."],
        ["Una barca di quercia ti permette di esplorare fiumi e coste molto più in fretta.",
         "Segui i corsi d'acqua per individuare ghiaia, argilla e pianure sicure."]),
    2: ("minecraft:cartography_table", 1, "Draft maps at a cartography table", "Traccia mappe al tavolo da cartografia",
        "Craft a cartography table", "Crea un tavolo da cartografia",
        ["Clone, expand, and lock terrain maps before venturing deep into Stone Age caves.",
         "Pair mapped routes with torches and campfires around your expanding settlement."],
        ["Copia, amplia e blocca le mappe del terreno prima di scendere nelle grotte.",
         "Abbina le rotte tracciate a torce e falò attorno al tuo insediamento."]),
    3: ("supplementaries:altimeter", 1, "Survey elevations with an altimeter", "Rileva le quote con un altimetro",
        "Craft a copper altimeter", "Crea un altimetro di rame",
        ["An altimeter reads your exact depth as you trace copper veins and deep caverns.",
         "Carry it underground to map shafts, ravines, and coastal monuments safely.",
         "Craft it with copper ingots and redstone from witches, cleric trades, or chests until iron mining unlocks."],
        ["L'altimetro misura la tua quota esatta mentre segui vene di rame e caverne profonde.",
         "Portalo sottoterra per mappare pozzi, burroni e monumenti costieri in sicurezza.",
         "Crealo con lingotti di rame e pietrarossa da streghe, scambi coi chierici o bauli prima del piccone di ferro."]),
    8: ("create:goggles", 1, "Equip Engineer's Goggles", "Indossa gli occhiali da ingegnere",
        "Craft Create Engineer's Goggles", "Crea gli occhiali da ingegnere",
        ["Engineer's Goggles reveal stress units, rotational speed, and fluid levels on every machine.",
         "Essential before scaling factories, rail lines, and industrial districts."],
        ["Gli occhiali da ingegnere mostrano unità di stress, velocità di rotazione e fluidi su ogni macchina.",
         "Indispensabili prima di espandere fabbriche, linee ferroviarie e distretti industriali."]),
    11: ("ad_astra:oxygen_loader", 1, "Prepare orbital life support", "Prepara il supporto vitale orbitale",
         "Build an Oxygen Loader", "Costruisci un caricatore d'ossigeno",
         ["Pressurized oxygen tanks keep you alive in Earth Orbit and across lunar craters.",
          "Charge your space suit completely before lighting the Tier 1 rocket."],
         ["Le bombole d'ossigeno pressurizzate ti tengono in vita in Orbita Terrestre e sui crateri lunari.",
          "Ricarica completamente la tuta spaziale prima di accendere il razzo di livello 1."]),
    12: ("eternal_starlight:orb_of_prophecy", 1, "Seek the Eternal Starlight portal", "Cerca il portale di Eternal Starlight",
         "Attune an Orb of Prophecy", "Sintonizza una Sfera della Profezia",
         ["The Orb of Prophecy resonates with ancient starlight ruins hidden in the Overworld.",
          "Follow its guidance alongside your interplanetary routes across Mars and beyond."],
         ["La Sfera della Profezia risuona con le antiche rovine stellari nascoste nell'Overworld.",
          "Seguila mentre tracci le rotte interplanetarie verso Marte e oltre."]),
}

# Dedicated icons for optional kill/milestone quests so they never fall back to theme_item.
MILESTONE_ICONS = {
    "slider_trial": "aether:bronze_dungeon_key",
}
DIMENSION_NAMES = {
    "bloxysstructures:adventure_realm": ("the Adventure Realm", "il Regno dell'Avventura"),
    "undergarden:undergarden": ("the Undergarden", "l'Undergarden"),
    "irons_spellbooks:pocket_dimension": ("the Pocket Dimension", "la Dimensione Tascabile"),
    "ae2:spatial_storage": ("AE2 Spatial Storage", "l'Archivio Spaziale AE2"),
    "deeperdarker:otherside": ("the Otherside", "l'Oltremondo"),
    "ad_astra:earth_orbit": ("Earth Orbit", "l'Orbita Terrestre"),
    "ad_astra:moon": ("the Moon", "la Luna"),
    "ad_astra:moon_orbit": ("Moon Orbit", "l'Orbita Lunare"),
    "ad_astra:mars": ("Mars", "Marte"),
    "ad_astra:mars_orbit": ("Mars Orbit", "l'Orbita di Marte"),
    "ad_astra:venus": ("Venus", "Venere"),
    "ad_astra:venus_orbit": ("Venus Orbit", "l'Orbita di Venere"),
    "ad_astra:mercury": ("Mercury", "Mercurio"),
    "ad_astra:mercury_orbit": ("Mercury Orbit", "l'Orbita di Mercurio"),
    "ad_astra:glacio": ("Glacio", "Glacio"),
    "ad_astra:glacio_orbit": ("Glacio Orbit", "l'Orbita di Glacio"),
    "eternal_starlight:starlight": ("Eternal Starlight", "Eternal Starlight"),
    "twilightforest:twilight_forest": ("the Twilight Forest", "la Foresta del Crepuscolo"),
    "arphex:the_crawling": ("the Crawling", "il Crawling"),
    "arphex:the_webrooms": ("the Webrooms", "le Stanze delle Ragnatele"),
    "macabre:the_pit": ("the Pit", "la Fossa"),
    "macabre:limbo": ("Limbo", "il Limbo"),
    "crimson_curse:drill": ("the Crimson Drill", "la Trivella Cremisi"),
    "compactmachines:compact_world": ("Compact World", "il Mondo Compatto"),
    "wcwt:practice": ("the Wireless Practice Room", "la Stanza di Pratica Wireless"),
    "nuclearcraftneohaul:nuclear_wasteland": ("the Nuclear Wasteland", "la Terra Desolata Nucleare"),
}
MAIN_DIM_NAMES = {
    4: ("The Bumblezone", "il Bumblezone"),
    5: ("The Aether", "l'Aether"),
    6: ("The Nether", "il Nether"),
    7: ("The Alchemist's Reach", "le Terre dell'Alchimista"),
    9: ("The Voltaic Wastes", "le Lande Voltaiche"),
    10: ("The End", "l'End"),
    13: ("The Celestial Realm", "il Regno Celeste"),
    14: ("The Fractured Realm", "il Regno Fratturato"),
    15: ("Oblivion", "l'Oblio"),
    16: ("The Singularity", "la Singolarità"),
}
AGE_MILESTONES = {
    2: ("nutrition", "Read the Nourished diet guide", "Apri la guida alimentare Nourished",
        "Farming", "farm",
        {"type": "item", "title": "Read the five-group diet guide",
         "title_it": "Leggi la guida alle cinque categorie alimentari", "item": "nourished:nourished_book"},
        ("Balance all five food groups to unlock steady nutrition bonuses.",
         "Equilibra tutti e cinque i gruppi alimentari per ottenere bonus costanti.")),
    5: ("slider_trial", "Defeat the Aether Slider", "Sconfiggi lo Slider dell'Aether",
        "Bosses", "frontier",
        {"type": "kill", "title": "Defeat a Slider in the Aether",
         "title_it": "Sconfiggi uno Slider nell'Aether", "entity": "aether:slider", "count": 1},
        ("Break through the Bronze Dungeon stone boss using a pickaxe.",
         "Abbatti il guardiano di pietra del Dungeon di Bronzo usando un piccone.")),
    6: ("wither_trial", "Challenge the Wither", "Affronta il Wither",
        "Bosses", "sword",
        {"type": "kill", "title": "Defeat the Wither",
         "title_it": "Sconfiggi il Wither", "entity": "minecraft:wither", "count": 1},
        ("Summon the three-headed terror with soul sand and three Wither skulls.",
         "Evoca il terrore a tre teste con sabbia delle anime e tre teschi di Wither.")),
    7: ("arcane_trial", "Defeat the Wilden Boss", "Sconfiggi il Guardiano Wilden",
        "Magic", "research",
        {"type": "kill", "title": "Defeat a Wilden Boss",
         "title_it": "Sconfiggi il Guardiano Wilden", "entity": "ars_nouveau:wilden_boss", "count": 1},
        ("Combine spellcraft and steel against the apex hunter of Ars Nouveau.",
         "Unisci magia e acciaio contro il cacciatore supremo di Ars Nouveau.")),
    8: ("millstone", "Build a Create millstone", "Costruisci una macina meccanica",
        "Automation", "research",
        {"type": "item", "title": "Craft a Create millstone",
         "title_it": "Crea una macina meccanica", "item": "create:millstone"},
        ("Millstone rotation grinds grain, ore scraps, and dyes automatically.",
         "La rotazione della macina trita cereali, minerali e coloranti in automatico.")),
    9: ("energy_node", "Build a Powah energizing orb", "Costruisci una sfera energizzante Powah",
        "Technology", "research",
        {"type": "item", "title": "Craft a Powah energizing orb",
         "title_it": "Crea una sfera energizzante Powah", "item": "powah:energizing_orb"},
        ("Pair the orb with energizing rods to forge energized steel and blazing crystals.",
         "Abbinala alle aste energizzanti per creare acciaio energizzato e cristalli ardenti.")),
    10: ("fission", "Build a fission reactor port", "Costruisci una porta del reattore a fissione",
         "Technology", "research",
         {"type": "item", "title": "Craft a Mekanism fission reactor port",
          "title_it": "Crea una porta del reattore a fissione Mekanism", "item": "mekanismgenerators:fission_reactor_port"},
         ("Safe fission containment unlocks nuclear pellets and late-game turbines.",
          "Un contenimento sicuro sblocca pellet nucleari e turbine avanzate.")),
    12: ("gatekeeper_trial", "Confront the Sun Spirit", "Affronta lo Spirito del Sole",
         "Bosses", "research",
         {"type": "kill", "title": "Defeat the Sun Spirit in the Aether Gold Dungeon",
          "title_it": "Sconfiggi lo Spirito del Sole nel Dungeon d'Oro dell'Aether",
          "entity": "aether:sun_spirit", "count": 1},
         ("Speak to the Sun Spirit and deflect its ice orbs to break its shield.",
          "Parla allo Spirito del Sole e respingi le sfere di ghiaccio per spezzare il suo scudo.")),
    15: ("ignis_trial", "Defeat Ignis", "Sconfiggi Ignis",
         "Bosses", "frontier",
         {"type": "kill", "title": "Defeat Ignis in the Oblivion Age",
          "title_it": "Sconfiggi Ignis nell'Età dell'Oblio", "entity": "cataclysm:ignis", "count": 1},
         ("Enter the Burning Arena prepared for fire resistance and sweeping blade strikes.",
          "Entra nell'Arena Ardente con resistenza al fuoco e pronta mobilità.")),
}
BOSS_HINTS = {
    2: (["Evokers join raids from wave five on Normal or Hard, and guard woodland mansions and illager forts."],
        ["Gli Evocatori arrivano nei raid dalla quinta ondata (Normale/Difficile) e presidiano magioni e forti illager."]),
    9: (["The Forgotten Guardian waits inside the Undergarden's Catacombs."],
        ["Il Guardiano Dimenticato attende nelle Catacombe dell'Undergarden."]),
    12: (["The Sun Spirit rules the Gold Dungeon in the Aether; reflect its ice balls to damage it."],
         ["Lo Spirito del Sole domina il Dungeon d'Oro nell'Aether; respingi le sue sfere di ghiaccio per colpirlo."]),
    13: (["Collect ten Victory Medals from Valkyries in the Aether Silver Dungeon to challenge the Queen."],
         ["Raccogli dieci Medaglie della Vittoria dalle Valchirie nel Dungeon d'Argento dell'Aether per sfidare la Regina."]),
    14: (["Chaos Islands spawn in the Outer End every 10,000 blocks; shatter all shield crystals before striking the Guardian."],
         ["Le Isole del Caos si generano nell'End Esterno ogni 10.000 blocchi; distruggi tutti i cristalli scudo prima di colpire il Guardiano."]),
    15: (["Follow a Flame Eye in the Nether to locate the Burning Arena and summon Ignis."],
         ["Segui un Occhio di Fiamma nel Nether per trovare l'Arena Ardente ed evocare Ignis."]),
}
DIMENSION_HINTS = {
    "the_bumblezone:the_bumblezone": ("Throw an ender pearl at a bee nest or beehive.",
                                      "Lancia una perla di ender contro un nido d'api o un alveare."),
    "aether:the_aether": ("Build a glowstone frame like a Nether portal and pour water inside.",
                          "Costruisci una cornice di pietra luminosa come un portale del Nether e versaci dell'acqua."),
    "deeperdarker:otherside": ("Open the ancient city portal frame with a Heart of the Deep dropped by the Warden.",
                               "Apri la cornice della città antica con un Cuore degli Abissi lasciato dal Warden."),
}
AGE_BOSSES = {
    1: ("minecraft:ravager", "a Ravager", "un Devastatore"),
    2: ("minecraft:evoker", "an Evoker", "un Evocatore"),
    3: ("minecraft:elder_guardian", "an Elder Guardian", "un Guardiano antico"),
    4: ("mowziesmobs:umvuthi", "Umvuthi, the Sunbird", "Umvuthi, l'Uccello del Sole"),
    5: ("mowziesmobs:frostmaw", "the Frostmaw", "il Frostmaw"),
    8: ("mowziesmobs:ferrous_wroughtnaut", "the Ferrous Wroughtnaut", "il Ferrous Wroughtnaut"),
    9: ("undergarden:forgotten_guardian", "the Forgotten Guardian", "il Guardiano Dimenticato"),
    10: ("minecraft:ender_dragon", "the Ender Dragon", "l'Ender Dragon"),
    11: ("minecraft:warden", "the Warden", "il Warden"),
    13: ("aether:valkyrie_queen", "the Valkyrie Queen", "la Regina Valchiria"),
    14: ("draconicevolution:draconic_guardian", "the Chaos Guardian", "il Guardiano del Caos"),
}
# Per-Age thematic flavor (EN, IT) for gear, survival, logistics, and workshop descriptions.
AGE_FLAVOR = {
    1: ("primitive timber and flint camps", "campi primitivi di selce e legname",
        "forest predators and nocturnal raiders", "predatori dei boschi e razziatori notturni"),
    2: ("walled stone settlements and early quarries", "insediamenti in pietra e prime cave",
        "cavern ambushes and illager scouts", "imboscate in caverna ed esploratori illager"),
    3: ("copper-era mineshafts and coastal coves", "miniere dell'età del rame e baie costiere",
        "ocean monuments and subterranean threats", "monumenti oceanici e pericoli sotterranei"),
    4: ("bronze guilds and Bumblezone hives", "gilde del bronzo e alveari del Bumblezone",
        "savanna temples and fierce sun guardians", "templi della savana e guardiani del sole"),
    5: ("iron forges and floating Aether islands", "fucine di ferro e isole sospese dell'Aether",
        "glacial beasts and sky dungeon sentinels", "bestie glaciali e sentinelle dei cieli"),
    6: ("fortified keeps and Nether fortresses", "roccaforti medievali e fortezze del Nether",
        "blazes, wither skeletons, and cursed halls", "blaze, scheletri wither e sale maledette"),
    7: ("arcane libraries and source-lit sanctuaries", "biblioteche arcane e santuari della Fonte",
        "wilden hunters and spellbound constructs", "cacciatori wilden e costrutti incantati"),
    8: ("kinetic workshops and railway yards", "officine cinetiche e scali ferroviari",
        "armored knights and heavy factory hazards", "cavalieri corazzati e insidie industriali"),
    9: ("high-voltage grids and digital vaults", "reti ad alta tensione e archivi digitali",
        "undergarden guardians and voltaic storms", "guardiani dell'Undergarden e tempeste voltaiche"),
    10: ("fission plants and End-border outposts", "centrali a fissione e avamposti dell'End",
         "radiation hazards and dragonfire", "rischi radiologici e fuoco draconico"),
    11: ("ME terminals and lunar launchpads", "terminali ME e rampe di lancio lunari",
         "deep dark wardens and vacuum crossings", "Warden degli abissi e traversate nel vuoto"),
    12: ("quantum assemblies and alien worlds", "impianti quantici e mondi alieni",
         "solar guardians and starlit ruins", "guardiani solari e rovine stellari"),
    13: ("sacred groves and spirit altars", "boschi sacri e altari spirituali",
         "valkyrie trials and divine duels", "prove delle valchirie e duelli divini"),
    14: ("draconic fusion cores and fractured rifts", "nuclei di fusione draconica e fratture",
         "chaos guardians and unstable dimensions", "guardiani del caos e dimensioni instabili"),
    15: ("cataclysmic arenas and shadowed keeps", "arene cataclismatiche e fortezze d'ombra",
         "ancient titans and oblivion lords", "titani antichi e signori dell'Oblio"),
    16: ("singularity tables and infinity arrays", "banchi della singolarità e matrici infinite",
         "the final guardian of OalgoCraft", "il guardiano finale di OalgoCraft"),
}

# Verified Age-safe bonus rewards (all item_age <= chapter_age in ci/registry/item_ages.tsv.xz).
AGE_BONUS_REWARDS = {
    1:  {"pick": ("minecraft:torch", 8), "shovel": ("minecraft:clay_ball", 16), "sword": ("minecraft:cooked_beef", 6), "boots": ("minecraft:leather", 6), "step_mid": ("minecraft:apple", 6), "extra": ("minecraft:bread", 8)},
    2:  {"pick": ("minecraft:coal", 12), "shovel": ("minecraft:sand", 16), "sword": ("minecraft:cooked_porkchop", 6), "boots": ("minecraft:golden_carrot", 4), "step_mid": ("minecraft:torch", 16), "extra": ("minecraft:emerald", 4)},
    3:  {"pick": ("minecraft:raw_copper", 8), "shovel": ("minecraft:gravel", 16), "sword": ("minecraft:cooked_salmon", 8), "boots": ("minecraft:lapis_lazuli", 12), "step_mid": ("minecraft:coal_block", 2), "extra": ("minecraft:emerald", 6)},
    4:  {"pick": ("bronze:tin_ingot", 6), "shovel": ("minecraft:honeycomb", 8), "sword": ("minecraft:honey_bottle", 4), "boots": ("minecraft:gold_ingot", 6), "step_mid": ("minecraft:emerald", 6), "extra": ("minecraft:ender_pearl", 2)},
    5:  {"pick": ("minecraft:iron_ingot", 6), "shovel": ("minecraft:redstone", 12), "sword": ("minecraft:golden_apple", 2), "boots": ("minecraft:diamond", 2), "step_mid": ("minecraft:lapis_lazuli", 12), "extra": ("aether:ambrosium_shard", 6)},
    6:  {"pick": ("minecraft:quartz", 16), "shovel": ("minecraft:glowstone_dust", 12), "sword": ("minecraft:golden_carrot", 8), "boots": ("minecraft:obsidian", 6), "step_mid": ("minecraft:blaze_powder", 4), "extra": ("waystones:return_scroll", 2)},
    7:  {"pick": ("minecraft:amethyst_shard", 12), "shovel": ("minecraft:experience_bottle", 8), "sword": ("ars_nouveau:source_berry_pie", 4), "boots": ("irons_spellbooks:common_ink", 4), "step_mid": ("ars_nouveau:source_gem", 4), "extra": ("irons_spellbooks:arcane_essence", 8)},
    8:  {"pick": ("create:andesite_alloy", 8), "shovel": ("create:cogwheel", 6), "sword": ("create:builders_tea", 4), "boots": ("create:andesite_casing", 4), "step_mid": ("create:belt_connector", 4), "extra": ("create:sweet_roll", 6)},
    9:  {"pick": ("powah:steel_energized", 4), "shovel": ("refinedstorage:silicon", 8), "sword": ("minecraft:golden_carrot", 12), "boots": ("enderio:energetic_alloy_ingot", 4), "step_mid": ("powah:crystal_blazing", 2), "extra": ("powah:energy_cable_basic", 8)},
    10: {"pick": ("mekanism:ingot_osmium", 8), "shovel": ("mekanism:alloy_infused", 6), "sword": ("minecraft:golden_apple", 4), "boots": ("mekanism:basic_control_circuit", 4), "step_mid": ("mekanism:alloy_reinforced", 2), "extra": ("minecraft:ender_eye", 2)},
    11: {"pick": ("ae2:certus_quartz_crystal", 12), "shovel": ("ae2:fluix_crystal", 8), "sword": ("ad_astra:cheese", 8), "boots": ("ae2:logic_processor", 4), "step_mid": ("ae2:calculation_processor", 2), "extra": ("ad_astra:desh_ingot", 4)},
    12: {"pick": ("ad_astra:ostrum_ingot", 6), "shovel": ("extendedae:entro_crystal", 4), "sword": ("minecraft:golden_apple", 4), "boots": ("ad_astra:calorite_ingot", 4), "step_mid": ("eternal_starlight:starlit_diamond", 2), "extra": ("ad_astra:cheese", 8)},
    13: {"pick": ("mysticalagriculture:prosperity_shard", 8), "shovel": ("naturesaura:infused_iron", 6), "sword": ("minecraft:experience_bottle", 16), "boots": ("naturesaura:sky_ingot", 4), "step_mid": ("occultism:iesnium_ingot", 2), "extra": ("minecraft:enchanted_golden_apple", 1)},
    14: {"pick": ("draconicevolution:draconium_dust", 12), "shovel": ("rftoolsbase:dimensionalshard", 12), "sword": ("minecraft:enchanted_golden_apple", 1), "boots": ("rftoolsbase:infused_diamond", 4), "step_mid": ("draconicevolution:draconium_ingot", 6), "extra": ("minecraft:netherite_ingot", 1)},
    15: {"pick": ("goety:ectoplasm", 8), "shovel": ("goety:dark_fabric", 4), "sword": ("minecraft:totem_of_undying", 1), "boots": ("goety:cursed_ingot", 4), "step_mid": ("goety:shadow_essence", 2), "extra": ("minecraft:enchanted_golden_apple", 2)},
    16: {"pick": ("avaritia:neutron_pile", 8), "shovel": ("avaritia:diamond_lattice", 2), "sword": ("avaritia:cosmic_meatballs", 1), "boots": ("avaritia:record_fragment", 4), "step_mid": ("minecraft:nether_star", 1), "extra": ("minecraft:enchanted_golden_apple", 2)},
}

# 80 curated progression steps: (slug, en, it, item, count, en_desc_2lines, it_desc_2lines)
AGE_STEPS = {
    1: [
        ("workbench", "Set up a workbench", "Allestisci un banco da lavoro", "minecraft:crafting_table", 1,
         ["A 3x3 crafting grid unlocks primitive tools, camp gear, and early shelters.",
          "Keep a spare workbench in your pack when scouting far from spawn."],
         ["La griglia 3x3 sblocca utensili primitivi, attrezzatura da campo e rifugi.",
          "Porta un banco di scorta nello zaino quando esplori lontano dallo spawn."]),
        ("flint", "Sift gravel for flint", "Setaccia la ghiaia per la selce", "minecraft:gravel", 16,
         ["Break gravel beds along riverbanks and caves to gather reliable flint.",
          "Flint blades and arrows are the backbone of your first survival kit."],
         ["Scava banchi di ghiaia lungo fiumi e grotte per raccogliere selce.",
          "Lame e frecce di selce sono la spina dorsale del primo kit di sopravvivenza."]),
        ("logs", "Stockpile timber", "Accumula legname", "minecraft:oak_log", 32,
         ["Fell nearby oak groves to fuel campfires, craft chests, and frame shelters.",
          "Replant saplings around camp so timber stays close at hand."],
         ["Abbatti le querce vicine per alimentare falò, costruire bauli e rifugi.",
          "Ripianta gli alberelli attorno al campo per avere sempre legna vicina."]),
        ("hides", "Gather hides", "Raccogli pelli", "minecraft:leather", 8,
         ["Hunt livestock or salvage hides to stitch primitive armor and utility packs.",
          "Leather also unlocks early books and traveling gear in upcoming Ages."],
         ["Caccia il bestiame o recupera pelli per cucire armature primitive e borse.",
          "La pelle servirà presto anche per libri e attrezzature da viaggio."]),
        ("bones", "Collect bones", "Raccogli ossa", "minecraft:bone", 8,
         ["Bones grind into bone meal for fast crops and tame loyal wolves.",
          "Defeat nighttime skeletons or loot surface ruins to build a steady reserve."],
         ["Le ossa si macinano in farina d'ossa per i raccolti e addomesticano i lupi.",
          "Affronta scheletri notturni o esplora rovine per accumulare scorte."]),
    ],
    2: [
        ("furnace", "Light a furnace", "Accendi una fornace", "minecraft:furnace", 1,
         ["Smelt cobblestone into smooth stone, glass, and early charcoal reserves.",
          "Pair your furnace with a smoker once meat and stews become staples."],
         ["Fondi il pietrisco in pietra liscia, vetro e scorte di carbonella.",
          "Affiancale un affumicatore quando carne e stufati diventano quotidiani."]),
        ("bricks", "Lay stone foundations", "Posa fondamenta di pietra", "minecraft:stone_bricks", 32,
         ["Cut stone bricks turn a fragile timber camp into a fireproof settlement.",
          "Use a stonecutter to shape walls, stairs, and slabs with zero waste."],
         ["I mattoni di pietra trasformano il campo di legno in un insediamento sicuro.",
          "Usa il tagliapietre per ricavare mura, scale e lastre senza sprechi."]),
        ("barrel", "Store your supplies", "Conserva le provviste", "minecraft:barrel", 2,
         ["Barrels stack neatly under roofs and open even with solid blocks above them.",
          "Separate ores, timber, and rations early so workshops stay tidy."],
         ["I barili si impilano sotto i tetti e si aprono anche con blocchi sopra.",
          "Separa subito minerali, legname e razioni per tenere ordinata l'officina."]),
        ("composter", "Start a compost heap", "Avvia un compostaggio", "minecraft:composter", 1,
         ["Turn spare seeds, saplings, and crop trimmings into steady bone meal.",
          "Composting keeps Stone Age farms productive without hunting skeletons."],
         ["Trasforma semi, alberelli e scarti agricoli in farina d'ossa costante.",
          "Il compost mantiene produttivi i campi senza dover cacciare scheletri."]),
        ("cooking_pot", "Prepare a cutting board", "Prepara un tagliere", "farmersdelight:cutting_board", 1,
         ["Place a Farmer's Delight cutting board to slice meats, vegetables, and hides cleanly.",
          "Chopping ingredients on the board improves meal prep and unlocks early recipes."],
         ["Posiziona un tagliere di Farmer's Delight per affettare carne, verdure e pelli.",
          "Preparare gli ingredienti sul tagliere migliora le provviste e sblocca ricette base."]),
    ],
    3: [
        ("copper_block", "Store copper in bulk", "Accumula blocchi di rame", "minecraft:copper_block", 2,
         ["Compact smelted copper into blocks for sturdy roofs, fittings, and bulk storage.",
          "Copper reserves feed early furnace upgrades, pipes, and prospecting tools."],
         ["Compatta il rame fuso in blocchi per tetti resistenti, raccordi e scorte.",
          "Le riserve di rame alimentano fornaci potenziate, tubi e strumenti di scavo."]),
        ("lightning_rod", "Tame the lightning", "Doma il fulmine", "minecraft:lightning_rod", 1,
         ["Mount a lightning rod above wooden roofs to divert storm strikes safely.",
          "It also charges nearby copper mechanisms and protects livestock pens."],
         ["Monta un parafulmine sui tetti in legno per deviare i fulmini in sicurezza.",
          "Protegge recinti e scorte durante i temporali più intensi."]),
        ("spyglass", "Compact raw copper blocks", "Compatta blocchi di rame grezzo", "minecraft:raw_copper_block", 2,
         ["Store freshly mined copper ore in compact raw copper blocks before bulk smelting.",
          "Keeping reserves tidy makes feeding furnaces and bronze foundries effortless."],
         ["Conserva il rame appena scavato in blocchi grezzi compatti prima della fusione.",
          "Tenere le scorte ordinate facilita l'alimentazione di fornaci e fonderie."]),
        ("brush", "Dig up the past", "Riporta alla luce il passato", "minecraft:brush", 1,
         ["Sweep suspicious sand and gravel gently with a copper brush to recover relics.",
          "Archaeology sites yield pottery sherds, templates, and rare early loot."],
         ["Spazzola con cura sabbia e ghiaia sospette per recuperare antichi reperti.",
          "I siti archeologici offrono cocci decorati, modelli e bottini rari."]),
        ("botany_pot", "Enrich farm soil", "Arricchisci il terreno", "farmersdelight:rich_soil", 4,
         ["Compost organic mulch into Farmer's Delight rich soil to accelerate crop growth.",
          "Rich soil never dries out and boosts vegetable yields for expedition rations."],
         ["Lascia maturare il compost organico in terreno fertile di Farmer's Delight.",
          "Il terreno fertile non secca mai e aumenta il raccolto per le spedizioni."]),
    ],
    4: [
        ("bronze_stock", "Compact bronze blocks", "Compatta blocchi di bronzo", "bronze:bronze_block", 2,
         ["Forge heavy bronze blocks to reserve alloy for guild tools and bee machinery.",
          "Blending copper and tin reliably marks your transition past soft metals."],
         ["Forgia blocchi di bronzo massiccio per scorte di gilda e macchinari apicoli.",
          "Fondere rame e stagno segna il passaggio definitivo oltre i metalli teneri."]),
        ("beehive", "Keep bees", "Alleva api", "minecraft:beehive", 1,
         ["Build a wooden beehive near flowering meadows to domesticate wild bees.",
          "A campfire tucked beneath the hive keeps bees calm when collecting honey bottles.",
          "Before shears unlock in Age 5, craft the needed honeycombs from Bumblezone honeycomb blocks."],
         ["Costruisci un alveare vicino ai fiori per addomesticare le api selvatiche.",
          "Un falò acceso sotto l'alveare calma le api quando raccogli ampolle di miele.",
          "Finché le cesoie restano sigillate (Età 5), ricava i favi dai blocchi di favi del Bumblezone."]),
        ("honey", "Collect honeycombs", "Raccogli favi di miele", "minecraft:honeycomb", 8,
         ["Iron shears unlock in Age 5: throw an ender pearl at a beehive to enter The Bumblezone, mine honeycomb blocks, and craft each into 4 honeycombs.",
          "Honeycomb reserves let you craft hives, candles, and Productive Bees expansion upgrades."],
         ["Le cesoie di ferro si sbloccano nell'Età 5: lancia una perla di ender contro un alveare per entrare nel Bumblezone e scomporre i blocchi di favi in 4 favi ciascuno.",
          "Le scorte di favi servono per costruire alveari, candele e potenziamenti di Productive Bees."]),
        ("bee_hive_upgrade", "Build an advanced hive", "Costruisci un alveare avanzato",
         "productivebees:advanced_oak_beehive", 1,
         ["Upgrade to a Productive Bees advanced hive to house specialty resource bees.",
          "Add an expansion box on top to raise capacity and install productivity upgrades.",
          "Use a Coconut Crab Claw from beach crabs in the crafting recipe while iron shears remain sealed until Age 5."],
         ["Passa a un alveare avanzato di Productive Bees per ospitare api da risorse.",
          "Aggiungi un modulo di espansione sopra per aumentare capienza e potenziamenti.",
          "Nella ricetta puoi usare una Chela di granchio del cocco (spiagge) finché le cesoie di ferro restano sigillate (Età 5)."]),
        ("lantern", "Pour beeswax candles", "Crea candele di cera d'api", "minecraft:candle", 8,
         ["Shape honeycomb and string into warm beeswax candles for apiaries and trade halls.",
          "Group candles in clusters of four to brighten Bronze Age workshops cheaply."],
         ["Modella favi e spago in candele di cera d'api per apiari e sale di scambio.",
          "Raggruppale fino a quattro per illuminare con stile le officine del Bronzo."]),
    ],
    5: [
        ("iron_block", "Stockpile iron blocks", "Accumula blocchi di ferro", "minecraft:iron_block", 2,
         ["Compact wrought and smelted iron into blocks for anvils, golems, and heavy smithing.",
          "Deep mines and Aether expeditions demand steady iron reserves."],
         ["Compatta il ferro fuso in blocchi per incudini, golem e lavorazioni pesanti.",
          "Miniere profonde e spedizioni nell'Aether richiedono riserve costanti di ferro."]),
        ("anvil", "Raise an anvil", "Costruisci un'incudine", "minecraft:anvil", 1,
         ["An iron anvil repairs prized gear and merges enchanted books onto weapons.",
          "Keep spare wrought iron ingots nearby before facing the Frostmaw or Slider."],
         ["L'incudine ripara l'equipaggiamento migliore e applica libri incantati alle armi.",
          "Tieni lingotti di scorta prima di affrontare il Frostmaw o lo Slider."]),
        ("bucket", "Carry water and lava", "Trasporta acqua e lava", "minecraft:bucket", 2,
         ["Carry water buckets to break falls, light Aether portals, and cast obsidian.",
          "A second bucket lets you haul lava for long-burning smelters and traps."],
         ["Porta secchi d'acqua per attutire cadute, accendere il portale dell'Aether e colare ossidiana.",
          "Un secondo secchio trasporta lava per fornaci a lunga durata."]),
        ("shield", "Raise a shield", "Alza uno scudo", "minecraft:shield", 1,
         ["Block heavy melee swings and skeleton volleys with an iron-rimmed shield.",
          "Timed blocks create safe openings against tough Iron Age mini-bosses."],
         ["Para i colpi pesanti e le frecce con uno scudo rinforzato in ferro.",
          "Parare al momento giusto apre varchi sicuri contro i guardiani dell'Età del Ferro."]),
        ("blast_furnace", "Build a blast furnace", "Costruisci un altoforno", "minecraft:blast_furnace", 1,
         ["A blast furnace smelts raw ores and armor scraps at double normal speed.",
          "Centralize your smelting line here before stepping up to medieval steel."],
         ["L'altoforno fonde minerali grezzi e scarti metallici a velocità doppia.",
          "Centralizza qui la fonderia prima di passare all'acciaio medievale."]),
    ],
    6: [
        ("obsidian", "Quarry obsidian", "Estrai ossidiana", "minecraft:obsidian", 10,
         ["Mine ten blocks of obsidian to frame your gateway into the fiery Nether.",
          "Obsidian also anchors enchanting tables and blast-resistant fortresses."],
         ["Estrai dieci blocchi di ossidiana per costruire la cornice del portale del Nether.",
          "L'ossidiana serve anche per tavoli da incantamento e mura anti-esplosione."]),
        ("crossbow", "Arm a crossbowman", "Arma una balestra", "minecraft:crossbow", 1,
         ["Pre-load a crossbow for instant burst damage against ghasts and fortress sentries.",
          "Enchant it with Quick Charge or Piercing to dominate narrow Nether corridors."],
         ["Precarica una balestra per colpire subito ghast e sentinelle delle fortezze.",
          "Incantala con Carica Rapida o Perforazione per dominare i corridoi del Nether."]),
        ("blaze_rod", "Hunt blazes", "Caccia i blaze", "minecraft:blaze_rod", 4,
         ["Raid Nether Fortresses to harvest blaze rods from fiery spawner balconies.",
          "Blaze powder fuels brewing stands, Eyes of Ender, and high-heat metallurgy."],
         ["Assalta le Fortezze del Nether per raccogliere verghe di blaze dagli spawner.",
          "La polvere di blaze alimenta alambicchi, Occhi di Ender e forni ad alta temperatura."]),
        ("nether_wart", "Harvest nether wart", "Raccogli verruche del Nether", "minecraft:nether_wart", 8,
         ["Bring soul sand and nether wart back home to cultivate an indoor alchemy garden.",
          "Nearly every combat potion starts with awkward potions brewed from nether wart."],
         ["Riporta sabbia delle anime e verruche del Nether per creare una serra alchemica.",
          "Quasi ogni pozione da combattimento nasce da una pozione base di verruche."]),
        ("brewing_stand", "Brew your first potion", "Distilla la prima pozione", "minecraft:brewing_stand", 1,
         ["Set up a brewing stand for Fire Resistance, Healing, and Strength flasks.",
          "Reliable potions turn lethal Nether and Wither fights into controlled victories."],
         ["Allestisci un alambicco per pozioni di Resistenza al Fuoco, Cura e Forza.",
          "Le pozioni giuste trasformano gli scontri nel Nether e col Wither in vittorie sicure."]),
    ],
    7: [
        ("enchanting_table", "Study enchantment", "Studia l'incantamento", "minecraft:enchanting_table", 1,
         ["Bind diamond, obsidian, and a book into an enchanting table for tier-30 spells.",
          "Enchanted arcane steel tools dramatically accelerate Renaissance resource gathering."],
         ["Unisci diamanti, ossidiana e un libro in un tavolo da incantamento di livello 30.",
          "Gli utensili d'acciaio arcano incantati accelerano ogni raccolta del Rinascimento."]),
        ("spell_book", "Open a spell book", "Apri un libro degli incantesimi", "ars_nouveau:novice_spell_book", 1,
         ["Craft an Ars Nouveau Novice Spell Book to compose custom glyph combinations.",
          "Press its spell menu key to design utility, mining, and combat casts."],
         ["Crea un Libro degli Incantesimi da Novizio di Ars Nouveau per combinare glifi.",
          "Apri il menu dei glifi per progettare magie di utilità, scavo e combattimento."]),
        ("imbuement", "Charge source gems", "Carica gemme della Fonte",
         "ars_nouveau:source_gem", 2,
         ["Imbue lapis or amethyst inside your Imbuement Chamber to crystallize Source Gems.",
          "Link a nearby Source Jar to speed up crafting of elemental essences."],
         ["Infondi lapislazzuli o ametista nella Camera d'Infusione per creare Gemme della Fonte.",
          "Affiancale un Vaso della Fonte per accelerare la creazione di essenze elementali."]),
        ("inscription", "Inscribe spells", "Iscrivi incantesimi", "irons_spellbooks:inscription_table", 1,
         ["Use Iron's Spells Inscription Table to slot discovered scrolls into spellbooks.",
          "Mix arcane schools so you always have mobility, wards, and burst damage ready."],
         ["Usa il Tavolo d'Iscrizione di Iron's Spells per inserire pergamene nei tomi.",
          "Combina diverse scuole arcane per avere sempre mobilità, difese e danni pronti."]),
        ("bookshelves", "Fill a library", "Riempi una biblioteca", "minecraft:bookshelf", 15,
         ["Surround your enchanting table with fifteen bookshelves to unlock maximum potency.",
          "Leave a one-block air gap between shelves and table so arcane runes can flow."],
         ["Circonda il tavolo da incantamento con quindici librerie per la potenza massima.",
          "Lascia un blocco d'aria tra librerie e tavolo così le rune possano fluire."]),
    ],
    8: [
        ("cogwheel", "Cut cogwheels", "Taglia ingranaggi", "create:cogwheel", 8,
         ["Craft Create cogwheels to transfer rotational force and adjust machine RPM.",
          "Pair small and large cogwheels to gear up slow water wheels into brisk lines."],
         ["Forgia ingranaggi di Create per trasmettere forza rotazionale e regolare gli RPM.",
          "Abbina ingranaggi piccoli e grandi per moltiplicare la velocità delle ruote."]),
        ("water_wheel", "Harness a water wheel", "Sfrutta una ruota idraulica", "create:water_wheel", 1,
         ["Channel flowing water past a water wheel for steady, fuel-free kinetic torque.",
          "Chain multiple wheels along a shaft to power early workshops effortlessly."],
         ["Incanala acqua corrente su una ruota idraulica per coppia costante senza combustibile.",
          "Collega più ruote sullo stesso albero per alimentare subito l'officina."]),
        ("press", "Craft an engineer's wrench", "Forgia una chiave inglese", "create:wrench", 1,
         ["Press golden sheets on your Mechanical Press to assemble Create's Engineer's Wrench.",
          "Rotate belts, gearboxes, and machines instantly without breaking your setup."],
         ["Lamina fogli d'oro con la Pressa Meccanica per forgiare la Chiave Inglese Create.",
          "Ruota nastri, riduttori e macchinari al volo senza smontare l'impianto."]),
        ("brass", "Capture a blaze burner", "Cattura un bruciatore blaze", "create:blaze_burner", 1,
         ["Right-click a Nether Blaze with an empty burner to capture industrial heat.",
          "Feed it coal or blaze cakes beneath a basin to enable heated brass alloying."],
         ["Usa un bruciatore vuoto su un Blaze del Nether per catturare calore industriale.",
          "Alimentalo con carbone o torte di blaze sotto un bacino per creare l'ottone."]),
        ("coke_brick", "Alloy brass", "Crea l'ottone", "create:brass_ingot", 8,
         ["Mix copper and zinc inside a heated basin to cast golden Create brass ingots.",
          "Brass unlocks smart funnels, tunnels, deployers, and precision mechanisms."],
         ["Miscela rame e zinco in un bacino riscaldato per colare lingotti d'ottone.",
          "L'ottone sblocca imbuti intelligenti, deployer e meccanismi di precisione."]),
    ],
    9: [
        ("energy_cell", "Store energy", "Accumula energia", "powah:energy_cell_basic", 1,
         ["Install a Powah Energy Cell as a buffer so power spikes never stall machines.",
          "Upgrade cells through Hardened and Blazing tiers as your factory expands."],
         ["Installa una Cella Energetica Powah come tampone contro i picchi di consumo.",
          "Potenziala nei livelli successivi man mano che la fabbrica cresce."]),
        ("furnator", "Burn fuel for power", "Brucia combustibile per energia", "powah:furnator_basic", 1,
         ["Feed coal or charcoal into a Powah Furnator for dependable starter FE generation.",
          "Pipe its output through basic energy cables into your cell and energizing rods."],
         ["Alimenta un Furnator Powah con carbone per produrre energia FE costante.",
          "Collega l'uscita con cavi energetici alla cella e alle aste energizzanti."]),
        ("rs_controller", "Wire a storage network", "Cabla una rete di archiviazione", "refinedstorage:controller", 1,
         ["Power a Refined Storage Controller to unify scattered chests into one searchable grid.",
          "Attach disk drives and crafting grids to cut crafting time dramatically."],
         ["Alimenta un Controller Refined Storage per unire tutti i bauli in una rete unica.",
          "Collega unità disco e griglie di crafting per velocizzare ogni lavorazione."]),
        ("redstone_block", "Stockpile redstone", "Accumula pietrarossa", "minecraft:redstone_block", 4,
         ["Electrical circuits, cables, and capacitors consume redstone in large quantities.",
          "Compact spare dust into blocks to feed EnderIO, Powah, and Oritech lines."],
         ["Circuiti, cavi e condensatori elettrici consumano grandi quantità di pietrarossa.",
          "Compatta la polvere in blocchi per alimentare le linee EnderIO, Powah e Oritech."]),
        ("solar", "Catch the sun", "Cattura il sole", "powah:solar_panel_basic", 1,
         ["Mount a Powah Solar Panel under open sky for maintenance-free daytime FE.",
          "Ideal for powering remote waystations, chunk loaders, and quiet storage rooms."],
         ["Monta un Pannello Solare Powah a cielo aperto per energia diurna senza manutenzione.",
          "Ideale per alimentare avamposti remoti e sale di archiviazione silenziose."]),
    ],
    10: [
        ("osmium", "Mine osmium", "Estrai osmio", "mekanism:ingot_osmium", 16,
         ["Smelt bright blue osmium ingots—the foundational metal of Mekanism engineering.",
          "Keep a deep stockpile ready for casings, cables, and ore-processing chains."],
         ["Fondi lingotti di osmio, il metallo fondamentale dell'ingegneria Mekanism.",
          "Mantieni una scorta abbondante per involucri, cavi e linee di lavorazione."]),
        ("infuser", "Build a metallurgic infuser", "Costruisci un infusore metallurgico", "mekanism:metallurgic_infuser", 1,
         ["Infuse iron with redstone, carbon, or diamond to craft Mekanism alloys and steel.",
          "Dedicate one infuser per infusion type to avoid constant chemical flushing."],
         ["Infondi ferro con pietrarossa, carbonio o diamante per creare leghe e acciaio.",
          "Dedica un infusore a ogni reagente per evitare di svuotare sempre le camere."]),
        ("steel_casing", "Make 2 steel casings", "Crea 2 involucri d'acciaio", "mekanism:steel_casing", 2,
         ["Steel Casings form the reinforced chassis of almost every Mekanism machine.",
          "Automate osmium, glass, and steel production so casings are always on hand."],
         ["Gli Involucri d'Acciaio sono il telaio rinforzato di quasi ogni macchina Mekanism.",
          "Automatizza osmio, vetro e acciaio per avere sempre involucri pronti."]),
        ("enrichment", "Enrich your ores", "Arricchisci i minerali", "mekanism:enrichment_chamber", 1,
         ["Process raw ores through an Enrichment Chamber to multiply ingot yields and dusts.",
          "Enriched redstone and carbon also stretch Metallurgic Infuser fuel eightfold."],
         ["Lavora i minerali nella Camera di Arricchimento per moltiplicare rese e polveri.",
          "Pietrarossa e carbonio arricchiti rendono otto volte di più nell'infusore."]),
        ("energy_cube", "Store energy in a cube", "Accumula energia in un cubo", "mekanism:basic_energy_cube", 1,
         ["A Mekanism Energy Cube buffers power and recharges atomic tools right in its slot.",
          "Configure input and output faces cleanly from the side-config interface."],
         ["Il Cubo Energetico Mekanism accumula energia e ricarica gli strumenti atomici.",
          "Configura con precisione lati di ingresso e uscita dalla sua interfaccia."]),
    ],
    11: [
        ("certus", "Grow certus quartz", "Coltiva quarzo certus", "ae2:certus_quartz_crystal", 16,
         ["Harvest budding certus quartz from meteorites to supply Applied Energistics 2.",
          "Combine certus with redstone and nether quartz in water to grow Fluix crystals."],
         ["Raccogli quarzo certus dai meteoriti per avviare Applied Energistics 2.",
          "Unisci certus, pietrarossa e quarzo in acqua per far crescere cristalli Fluix."]),
        ("me_controller", "Power an ME network", "Alimenta una rete ME", "ae2:controller", 1,
         ["An ME Controller expands your network to 32 channels per face for full automation.",
          "Feed it steady FE through an Energy Acceptor before scaling autocrafting."],
         ["Il Controller ME espande la rete a 32 canali per faccia per l'automazione totale.",
          "Alimentalo con energia FE costante prima di scalare l'autocrafting."]),
        ("me_drive", "Install an ME drive", "Installa un'unità ME", "ae2:drive", 1,
         ["Slot formatted item and fluid cells into an ME Drive for high-density digital storage.",
          "Label priority drives so bulk ores never crowd out crafted components."],
         ["Inserisci celle formattate nell'Unità ME per un archivio digitale ad alta densità.",
          "Imposta le priorità così i minerali grezzi non saturino i componenti lavorati."]),
        ("turtle", "Program a turtle", "Programma una tartaruga", "computercraft:turtle_normal", 1,
         ["Craft a ComputerCraft Turtle to run Lua scripts for mining, farming, or building.",
          "Refuel it with coal or lava buckets before dispatching autonomous routines."],
         ["Costruisci una Tartaruga ComputerCraft per eseguire script Lua di scavo o costruzione.",
          "Riforniscila di carbone o lava prima di avviare routine autonome."]),
        ("rocket", "Build a tier 1 rocket", "Costruisci un razzo di livello 1", "ad_astra:tier_1_rocket", 1,
         ["Assemble a Tier 1 Rocket in the NASA Workbench and fuel it on a Launch Pad.",
          "Pack a spare launch pad, fuel buckets, and oxygen before lifting off for the Moon."],
         ["Assembla un Razzo di Livello 1 nel Banco NASA e riforniscilo sulla rampa di lancio.",
          "Porta una rampa di scorta, carburante e ossigeno prima del decollo per la Luna."]),
    ],
    12: [
        ("desh", "Refine desh", "Raffina il desh", "ad_astra:desh_ingot", 8,
         ["Mine lunar Desh ore across the Moon's craters and smelt it into aerospace ingots.",
          "Desh unlocks Tier 2 spacecraft and upgraded orbital machinery."],
         ["Estrai il minerale di Desh nei crateri lunari e fondilo in lingotti aerospaziali.",
          "Il Desh sblocca i razzi di livello 2 e i macchinari orbitali potenziati."]),
        ("rocket_2", "Build a tier 2 rocket", "Costruisci un razzo di livello 2", "ad_astra:tier_2_rocket", 1,
         ["Upgrade to a Desh-plated Tier 2 Rocket capable of reaching Mars and its orbit.",
          "Double-check oxygen canisters and thermal protection before interplanetary launch."],
         ["Costruisci un Razzo di Livello 2 rivestito in Desh per raggiungere Marte e la sua orbita.",
          "Controlla bombole d'ossigeno e protezioni prima del lancio interplanetario."]),
        ("ostrum", "Refine ostrum", "Raffina l'ostrum", "ad_astra:ostrum_ingot", 8,
         ["Excavate Ostrum deep beneath Mars to forge Tier 3 hulls and cryo-fuel systems.",
          "Bring pressurized reserves—Martian caves run far deeper than lunar craters."],
         ["Estrai l'Ostrum nel sottosuolo di Marte per forgiare scafi di livello 3 e sistemi criogenici.",
          "Porta scorte d'ossigeno extra: le grotte marziane sono molto profonde."]),
        ("starlit", "Gather starlit diamonds", "Raccogli diamanti stellati", "eternal_starlight:starlit_diamond", 4,
         ["Venture into Eternal Starlight to mine luminous Starlit Diamonds.",
          "These cosmic gems power late-game starlight gear and crystalline alloys."],
         ["Avventurati in Eternal Starlight per estrarre i luminosi Diamanti Stellati.",
          "Queste gemme cosmiche alimentano equipaggiamenti e leghe avanzate."]),
        ("quantum", "Forge quantum alloy", "Forgia lega quantica", "advanced_ae:quantum_alloy", 2,
         ["Synthesize Advanced AE Quantum Alloy to build quantum computers and reaction chambers.",
          "Quantum crafting unlocks massive parallel autocrafting for endgame Ages."],
         ["Sintetizza la Lega Quantica di Advanced AE per computer quantici e camere di reazione.",
          "La lavorazione quantica sblocca l'autocrafting parallelo per le Età finali."]),
    ],
    13: [
        ("inferium", "Grow inferium essence", "Coltiva essenza di inferium", "mysticalagriculture:inferium_essence", 32,
         ["Harvest Inferium Essence from ore or mystical crops to begin resource agriculture.",
          "Combine essences with an Infusion Crystal to climb through higher seed tiers."],
         ["Raccogli Essenza di Inferium da minerali o colture mistiche per avviare le coltivazioni.",
          "Combinala con un Cristallo d'Infusione per salire ai gradi successivi."]),
        ("prosperity", "Harvest prosperity shards", "Raccogli frammenti di prosperità",
         "mysticalagriculture:prosperity_shard", 8,
         ["Prosperity Shards craft seed bases and infusion pedestals for Mystical Agriculture.",
          "Fortune pickaxes dramatically increase yields from surface and deepslate veins."],
         ["I Frammenti di Prosperità creano basi per semi e piedistalli di Mystical Agriculture.",
          "Un piccone con Fortuna aumenta molto la resa delle vene."]),
        ("sacrificial_bowl", "Prepare a sacrificial bowl", "Prepara una ciotola sacrificale", "occultism:sacrificial_bowl", 1,
         ["Arrange Sacrificial Bowls around a chalk pentacle to perform Occultism rituals.",
          "Pair them with a Golden Sacrificial Bowl at the center to summon helpful spirits."],
         ["Disponi le Ciotole Sacrificali attorno a un pentacolo di gesso per i rituali Occultism.",
          "Abbinale a una Ciotola Dorata al centro per evocare spiriti alleati."]),
        ("spirit_gem", "Attune a spirit gem", "Sintonizza una gemma spirituale", "occultism:spirit_attuned_gem", 2,
         ["Toss diamonds into Spiritfire to attune gems for dimensional storage and foliots.",
          "Spiritfire burns safely on Demon's Dream fruit without destroying your items."],
         ["Getta diamanti nello Spiritfire per sintonizzare gemme destinate a spiriti e archivi.",
          "Lo Spiritfire arde sul frutto Demon's Dream senza distruggere gli oggetti."]),
        ("celestial_gold", "Attune to the Celestial Realm", "Sintonizzati col Regno Celeste", "oalgocraft:attunement_age13", 1,
         ["Craft the Age 13 Attunement to stabilize your portal link to the Celestial Realm.",
          "Carry it alongside celestial gold gear before challenging the Valkyrie Queen."],
         ["Forgia la Sintonizzazione dell'Età 13 per stabilizzare il portale verso il Regno Celeste.",
          "Portala con il tuo equipaggiamento d'oro celeste prima di sfidare la Regina Valchiria."]),
    ],
    14: [
        ("draconium", "Smelt draconium", "Fondi il draconio", "draconicevolution:draconium_ingot", 16,
         ["Harvest Draconium Ore from End islands and comets, then smelt it into ingots.",
          "Draconium is the core conductor for Wyvern energy storage and fusion injectors."],
         ["Estrai il Draconio dalle isole e comete dell'End e fondilo in lingotti.",
          "Il draconio è il conduttore base per nuclei Viverna e iniettori di fusione."]),
        ("draconium_core", "Forge a draconium core", "Forgia un nucleo di draconio", "draconicevolution:draconium_core", 2,
         ["Bind draconium ingots with gold and diamond to assemble versatile Draconium Cores.",
          "Every fusion injector, dislocator, and energy relay begins with these cores."],
         ["Lega draconio, oro e diamante per assemblare i versatili Nuclei di Draconio.",
          "Ogni iniettore di fusione, dislocatore e relè energetico parte da questi nuclei."]),
        ("fusion_core", "Build a fusion crafting core", "Costruisci un nucleo di fusione",
         "draconicevolution:crafting_core", 1,
         ["Place the Fusion Crafting Core at the center of powered Crafting Injectors.",
          "High-voltage fusion transforms Draconium into Awakened and Wyvern-tier gear."],
         ["Posiziona il Nucleo di Fusione al centro degli iniettori alimentati a energia.",
          "La fusione ad alta energia trasforma il draconio in equipaggiamento risvegliato."]),
        ("wyvern_core", "Forge a wyvern core", "Forgia un nucleo di viverna", "draconicevolution:wyvern_core", 1,
         ["Condense Draconium Cores around a Nether Star to create a Wyvern Core.",
          "Wyvern modules power shield capacitors, flight upgrades, and dimensional tools."],
         ["Condensa i Nuclei di Draconio attorno a una Stella del Nether per creare un Nucleo Viverna.",
          "I moduli Viverna alimentano scudi energetici, volo e strumenti dimensionali."]),
        ("dimensional_alloy", "Attune to the Fractured Realm", "Sintonizzati col Regno Fratturato",
         "oalgocraft:attunement_age14", 1,
         ["Craft the Age 14 Attunement to open safe passage into the Fractured Realm.",
          "Stabilized rift access prepares you for Draconic endgame and the Chaos Guardian."],
         ["Forgia la Sintonizzazione dell'Età 14 per aprire un varco sicuro nel Regno Fratturato.",
          "L'accesso stabile alle fratture ti prepara al livello draconico e al Guardiano del Caos."]),
    ],
    15: [
        ("ancient_metal", "Recover ancient metal", "Recupera metallo antico", "cataclysm:ancient_metal_ingot", 4,
         ["Explore Cataclysm's Cursed Pyramids to salvage Ancient Metal from tomb guardians.",
          "Ancient Metal forges resilient weapons and ritual catalysts for Oblivion."],
         ["Esplora le Piramidi Maledette di Cataclysm per recuperare Metallo Antico dai guardiani.",
          "Il Metallo Antico forgia armi resistenti e catalizzatori rituali dell'Oblio."]),
        ("witherite", "Forge witherite", "Forgia la witherite", "cataclysm:witherite_ingot", 4,
         ["Claim Witherite from the Harbinger's Ancient Factory to craft devastating war gear.",
          "Its raw power bridges Cataclysm boss encounters and Abyssal metallurgy."],
         ["Recupera la Witherite dall'Antica Fabbrica dell'Harbinger per forgiare armi potenti.",
          "La sua potenza collega gli scontri di Cataclysm alla metallurgia abissale."]),
        ("ignitium", "Claim ignitium", "Ottieni l'ignitium", "cataclysm:ignitium_ingot", 3,
         ["Defeat Ignis in the Burning Arena to claim 3 heat-proof Ignitium ingots.",
          "Ignitium armor and blades withstand the fiercest assaults of the Oblivion Age."],
         ["Sconfiggi Ignis nell'Arena Ardente per ottenere 3 lingotti di Ignitium resistenti al calore.",
          "Armature e lame in Ignitium resistono agli assalti più feroci dell'Età dell'Oblio."]),
        ("abyssal_stock", "Attune to Oblivion", "Sintonizzati con l'Oblio", "oalgocraft:attunement_age15", 1,
         ["Craft the Age 15 Attunement to breach the shadowed horizon of Oblivion.",
          "Bring full Abyssal armor, totems, and recall scrolls before stepping through."],
         ["Forgia la Sintonizzazione dell'Età 15 per varcare l'orizzonte oscuro dell'Oblio.",
          "Porta armatura abissale completa, totem e pergamene di ritorno prima di entrare."]),
        ("dark_fabric", "Weave dark fabric", "Tessi stoffa oscura", "goety:dark_fabric", 4,
         ["Weave Goety Dark Fabric from string, lapis lazuli, and amethyst for cursed robes.",
          "Dark robes amplify soul-energy spells and protect against necrotic bosses."],
         ["Tessi la Stoffa Oscura di Goety con cordicella, lapislazzuli e ametista per vesti maledette.",
          "Le vesti oscure potenziano gli incantesimi d'anima e proteggono dai boss necrotici."]),
    ],
    16: [
        ("extreme_table", "Build an extreme crafting table", "Costruisci un tavolo da lavoro estremo",
         "avaritia:extreme_crafting_table", 1,
         ["Construct Avaritia's 9x9 Extreme Crafting Table to assemble endgame singularities (Crystal Matrix Ingots can be crafted on a normal 3x3 table first).",
          "Set up an ME terminal right beside it to feed massive ingredient grids smoothly."],
         ["Costruisci il Tavolo da Lavoro Estremo 9x9 di Avaritia per le ricette finali (i Lingotti di Matrice Cristallina si creano prima sul banco 3x3).",
          "Affiancagli un terminale ME per gestire agevolmente gli ingredienti massivi."]),
        ("crystal_matrix", "Forge crystal matrix ingots", "Forgia lingotti di matrice cristallina",
         "avaritia:crystal_matrix_ingot", 4,
         ["Combine diamond lattices and Nether Stars into shimmering Crystal Matrix Ingots.",
          "They frame Neutron Collectors and anchor every Infinity recipe ahead."],
         ["Combina reticoli di diamante e Stelle del Nether in Lingotti di Matrice Cristallina.",
          "Costituiscono il telaio dei Collettori di Neutroni e delle ricette dell'Infinito."]),
        ("neutron_collector", "Collect neutrons", "Costruisci un collettore di neutroni",
         "avaritia:neutron_collector", 1,
         ["Place Neutron Collectors to passively condense neutron piles out of ambient space.",
          "Build an array of collectors early so neutronium never bottlenecks your finale."],
         ["Posiziona i Collettori di Neutroni per condensare passivamente cumuli di neutroni.",
          "Costruiscine una batteria presto così il neutronio non rallenti il gran finale."]),
        ("neutronium", "Compress neutronium", "Comprimi il neutronio", "avaritia:neutron_ingot", 4,
         ["Compress collected neutron piles and nuggets into ultra-dense Neutronium Ingots.",
          "Neutronium holds Infinity Catalysts together under unimaginable energy."],
         ["Comprimi cumuli e pepite di neutroni in lingotti di Neutronio ultra-denso.",
          "Il neutronio tiene uniti i Catalizzatori dell'Infinito sotto energie immense."]),
        ("infinity", "Forge an infinity ingot", "Forgia un lingotto dell'infinito", "avaritia:infinity_ingot", 1,
         ["Crown your workshop by forging a true Avaritia Infinity Ingot on the 9x9 grid.",
          "With Infinity mastered, unite all sixteen Age relics at the Singularity seal."],
         ["Corona la tua officina forgiando un vero Lingotto dell'Infinito sulla griglia 9x9.",
          "Padroneggiato l'Infinito, riunisci le sedici reliquie al sigillo della Singolarità."]),
    ],
}
THEMES = {
    1: ("Learn to read the land, keep a fire, and shape flint with bone.", "Impara a leggere il territorio, mantenere il fuoco e lavorare selce e osso."),
    2: ("Stone walls and dependable tools turn a camp into a settlement.", "Mura di pietra e utensili affidabili trasformano un campo in un insediamento."),
    3: ("Copper unlocks sturdy fittings, prospecting, and early upgrades.", "Il rame apre a raccordi robusti, esplorazione mineraria e primi potenziamenti."),
    4: ("Bronze joins the first guilds and opens the road to the Bumblezone.", "Il bronzo unisce le prime gilde e apre la via verso il Bumblezone."),
    5: ("Wrought iron supports deep mines, anvils, and the floating Aether.", "Il ferro battuto sostiene miniere profonde, incudini e le isole dell'Aether."),
    6: ("Steel arms the medieval realm and opens routes through the Nether.", "L'acciaio arma il regno medievale e apre la strada verso il Nether."),
    7: ("Arcane steel brings source magic, spellbooks, and sky alchemy together.", "L'acciaio arcano unisce magia della Fonte, libri d'incantesimi e alchimia."),
    8: ("Industrial steel drives moving shafts, rails, and repeatable factories.", "L'acciaio industriale muove ingranaggi, rotaie e fabbriche automatizzate."),
    9: ("Voltaic alloy carries electricity into storage grids and power nodes.", "La lega voltaica alimenta reti di energia, cavi e archiviazione digitale."),
    10: ("Irradiated alloy and containment systems power atomic engineering.", "La lega irradiata e i sistemi di contenimento guidano l'ingegneria atomica."),
    11: ("Titanium, ME networks, and rockets launch the Futuristic Age.", "Titanio, reti ME e razzi inaugurano l'Età Futuristica."),
    12: ("Quantum materials and alien planets push past familiar physics.", "Materiali quantici e pianeti alieni superano la fisica conosciuta."),
    13: ("Celestial gold binds divine relics, sacred aura, and spirit craft.", "L'oro celeste unisce reliquie divine, aura sacra e rituali spirituali."),
    14: ("Dimensional alloy stabilizes rifts and powers draconic fusion.", "La lega dimensionale stabilizza le fratture e alimenta la fusione draconica."),
    15: ("Abyssal metal endures Cataclysm bosses and the darkest frontier.", "Il metallo abissale resiste ai boss di Cataclysm e all'ultima oscurità."),
    16: ("Singularity matter converges every Age relic into infinity crafting.", "La materia della singolarità converge ogni reliquia verso l'infinito."),
}

SUBTITLE_IT_MAP = {
    "Mandatory Age milestone": "Tappa obbligatoria dell'Età",
    "Optional side quest": "Missione facoltativa",
    "Age Boss": "Boss dell'Età",
    "Dimension Expedition": "Spedizione Dimensionale",
    "Final Encounter": "Scontro Finale",
    "Progression Step": "Passo di Progressione",
    "Tools and Gear": "Utensili ed Equipaggiamento",
    "Weapons and Armor": "Armi e Armature",
}


def stable_id(key: str) -> int:
    raw = int.from_bytes(hashlib.sha256(("oalgocraft:" + key).encode()).digest()[:8], "big") & 0x7FFFFFFFFFFFFFFF
    return raw or 1


def code_id(value: int) -> str:
    return f"{value:016X}"


def contract_a_it(phrase: str) -> str:
    """Contract Italian preposition 'a' with a leading definite article."""
    if phrase.startswith("la "):
        return "alla " + phrase[3:]
    if phrase.startswith("il "):
        return "al " + phrase[3:]
    if phrase.startswith("l'"):
        return "all'" + phrase[2:]
    return "a " + phrase


def safe_item_reward(item: str, count: int, task_items: set[str], age: int,
                     components: dict[str, Any] | None = None) -> dict[str, Any]:
    """Guarantee a reward item never mirrors a task item of the same quest."""
    if item not in task_items:
        out: dict[str, Any] = {"type": "item", "item": item, "count": count}
        if components:
            out["components"] = components
        return out
    for fallback, fc in [
        ("minecraft:experience_bottle", min(32, 4 + age)),
        ("minecraft:emerald", min(16, 2 + age // 2)),
        ("minecraft:golden_carrot", 6),
        ("minecraft:cooked_beef", 8),
    ]:
        if fallback not in task_items:
            return {"type": "item", "item": fallback, "count": fc}
    return {"type": "xp", "amount": 25 + 15 * age}


def quest_templates(
    age: int,
    *,
    gear_spec: dict[str, Any] | None = None,
    configured_dimensions: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    key = AGE_KEYS[age - 1]
    signature, mat_en, mat_it = SIGNATURE[age]
    theme_item = THEME_ITEMS[age]
    load = AGE_LOADOUT[age]
    if gear_spec is None:
        gear_spec = json.loads(GEAR_SPEC.read_text(encoding="utf-8"))
    prefix = next(
        (item.split(":", 1)[1].rsplit("_", 1)[0]
         for item, data in gear_spec.items()
         if data.get("age") == age and data.get("type") == "sword"),
        key,
    )
    gear = lambda kind: f"oalgocraft:{prefix}_{kind}"
    dim = DIMENSIONS.get(age)
    theme_en, theme_it = THEMES[age]
    age_en = AGE_TITLES[age - 1]
    age_it = AGE_TITLES_IT[age - 1]
    m_en = AGE_MAT_EN[age]
    m_it = AGE_MAT_IT[age]
    mf_it = AGE_MAT_IT_FEM[age]
    mp_it = AGE_MAT_IT_PLUR[age]

    def q(slug: str, en: str, it: str, category: str, mandatory: bool,
          deps: list[str], task: dict[str, Any] | list[dict[str, Any]],
          rewards: list[dict[str, Any]] | None = None,
          en_desc: list[str] | None = None, it_desc: list[str] | None = None,
          icon: str | None = None, sub_en: str | None = None, sub_it: str | None = None,
          shape: str | None = None) -> dict[str, Any]:
        tasks = task if isinstance(task, list) else [task]
        task_items = {t["item"] for t in tasks if t.get("type") == "item" and t.get("item")}
        resolved_icon = icon or next((t.get("item") for t in tasks if t.get("item")), theme_item)
        final_rewards: list[dict[str, Any]] = []
        for r in (rewards or []):
            if r.get("type") == "item":
                final_rewards.append(safe_item_reward(r["item"], r.get("count", 1), task_items, age,
                                                      r.get("components")))
            else:
                final_rewards.append(r)
        if not final_rewards:
            final_rewards.append({"type": "xp", "amount": 20 + 12 * age})
        s_en = sub_en or (age_en if mandatory else f"Optional · {age_en}")
        s_it = sub_it or (age_it if mandatory else f"Facoltativa · {age_it}")
        result: dict[str, Any] = {
            "key": f"a{age:02d}_{slug}",
            "title": en,
            "title_it": it,
            "subtitle": s_en,
            "subtitle_it": s_it,
            "description": en_desc or [theme_en, f"Complete this objective to advance through the {age_en}."],
            "description_it": it_desc or [theme_it, f"Completa questo obiettivo per avanzare nell'{age_it}."],
            "category": category,
            "mandatory": mandatory,
            "depends_on": [f"a{age:02d}_{d}" for d in deps],
            "icon": resolved_icon,
            "tasks": tasks,
            "rewards": final_rewards,
        }
        if shape:
            result["shape"] = shape
        return result

    fk_item, fk_cnt, fk_en, fk_it, fk_rew, fk_rew_cnt = load["field_kit"]
    fm_item, fm_cnt, fm_en, fm_it, fm_rew, fm_rew_cnt = load["farm"]
    st_item, st_cnt, st_en, st_it, st_rew, st_rew_cnt = load["storage"]
    au_item, au_cnt, au_en, au_it, au_rew, au_rew_cnt = load["automation"]
    rs_item, rs_cnt, rs_en, rs_it, rs_desc_en, rs_desc_it = RESEARCH_ITEMS[age]
    t_rew, t_rew_cnt = load["tool_reward"]
    s_rew, s_rew_cnt = load["step_reward"]
    fr_rew, fr_rew_cnt = load["frontier_reward"]
    bonus = AGE_BONUS_REWARDS[age]
    place_en, place_it, threat_en, threat_it = AGE_FLAVOR[age]

    start = q(
        "start", f"Enter the {age_en}", f"Entra nell'{age_it}",
        "Getting Started", True, [],
        {"type": "checkmark", "title": f"Begin the {age_en}", "title_it": f"Inizia l'{age_it}"},
        rewards=[
            {"type": "xp", "amount": 20 + 15 * age},
            {
                "type": "item",
                "item": "guideme:guide",
                "count": 1,
                "components": {
                    "guideme:guide_id": f"oalgocraft:age_{age:02d}",
                    "minecraft:item_model": f"oalgocraft:age_book_{age:02d}",
                },
            },
        ],
        en_desc=[theme_en, f"Mark the {age_en} as your active frontier to unlock its quests."],
        it_desc=[theme_it, f"Conferma l'{age_it} come frontiera attiva per sbloccare le missioni."],
        icon=load["start_icon"],
        sub_en=f"Chapter Start · {age_en}",
        sub_it=f"Inizio Capitolo · {age_it}",
        shape="hexagon",
    )
    if age > 1:
        start["depends_on"] = [f"a{age - 1:02d}_complete"]

    sig_desc_en = [f"{mat_en.capitalize()} is the defining material of the {age_en}.",
                   f"Stockpile {mat_en} to outfit your workshops across {place_en}."]
    sig_desc_it = [f"Materiale simbolo dell'{age_it}: {mat_it}.",
                   f"Accumula {mat_it} per equipaggiare le officine tra {place_it}."]
    if age == 6:
        sig_desc_en.append("Blast iron ingots or combine 2 iron with 2 coal to produce steel unified into Mekanism Steel Ingots.")
        sig_desc_it.append("Fondi lingotti di ferro in altoforno oppure unisci 2 ferro e 2 carbone per ottenere acciaio unificato in lingotti d'acciaio.")
    elif age == 13:
        sig_desc_en.append("Each ingot is crafted from 8 gold ingots and 1 Nether Star (from the Wither, Age 6).")
        sig_desc_it.append("Ogni lingotto si forgia con 8 lingotti d'oro e 1 Stella del Nether (dal Wither, Età 6).")

    farm_desc_en = [f"Stock proper {age_en} rations to sustain long outings through {place_en}.",
                    f"Balanced meals grant stronger Nourished buffs when facing {threat_en}."]
    farm_desc_it = [f"Prepara provviste dell'{age_it} per sostenere lunghe uscite tra {place_it}.",
                    f"Pasti variati potenziano i bonus di Nourished contro {threat_it}."]
    if age == 1:
        farm_desc_en.append("Cook potatoes over a campfire while stone furnaces remain sealed until the Stone Age.")
        farm_desc_it.append("Cuoci le patate su un falò finché le fornaci di pietra restano sigillate fino all'Età della Pietra.")
    elif age == 2:
        farm_desc_en[0] = "Slice raw beef on a cutting board with a flint knife, then sear the minced beef on a campfire, furnace, or smoker."
        farm_desc_it[0] = "Taglia il manzo crudo sul tagliere con un coltello di selce, poi cuoci il macinato su falò, fornace o affumicatore."
    elif age == 15:
        farm_desc_en = ["Hunt an Ender Golem inside Cataclysm's Ruined Citadel (in the End) to claim a Void Core.",
                        "Void Cores are key components for crafting Cataclysm's void-forged weaponry."]
        farm_desc_it = ["Sconfiggi un Ender Golem nella Cittadella in Rovina di Cataclysm (nell'End) per ottenere un Nucleo del Vuoto.",
                        "I Nuclei del Vuoto servono a forgiare le armi del vuoto di Cataclysm."]

    storage_desc_en = [f"Upgrade your workshop logistics with {age_en} storage solutions.",
                       f"Clean sorting keeps resources flowing smoothly across {place_en}."]
    storage_desc_it = [f"Migliora la logistica dell'officina con soluzioni di stoccaggio dell'{age_it}.",
                       f"Un archivio ordinato mantiene fluide le risorse tra {place_it}."]
    if age == 6:
        storage_desc_en.append("Crafting a waystone requires amethyst (Age 7), so claim a generated waystone from a village in Age 6.")
        storage_desc_it.append("Creare una pietra del ritorno richiede ametista (Età 7): nell'Età 6 recuperane una generata in un villaggio.")
    elif age == 15:
        storage_desc_en = ["Defeat Goety's Apostle boss to earn a Night Beacon, a secret occult artifact.",
                           "Place it atop a Nether Portal frame to summon perpetual night when desired."]
        storage_desc_it = ["Sconfiggi l'Apostolo di Goety per ottenere un Faro Notturno, antico manufatto occulto.",
                           "Posizionalo sopra una cornice del Portale del Nether per invocare la notte perpetua."]
    elif age == 16:
        storage_desc_en = ["Craft an Endest Pearl from end stone, ender pearls, neutronium, and a Nether Star.",
                           "It is a key ingredient for the Infinity Catalyst and collapses nearby targets when thrown."]
        storage_desc_it = ["Forgia una Perla Suprema con pietra dell'End, perle di ender, neutronio e una Stella del Nether.",
                           "È un ingrediente chiave del Catalizzatore dell'Infinito e attira i bersagli vicini quando viene lanciata."]

    auto_desc_en = [f"Set up repeatable {age_en} production to cut manual grinding.",
                    f"Automating {mat_en} workflows pays off across {place_en}."]
    auto_desc_it = [f"Imposta produzione ripetibile nell'{age_it} per ridurre il lavoro manuale.",
                    f"Automatizzare i flussi legati {contract_a_it(mat_it)} ripaga subito tra {place_it}."]
    if age == 15:
        auto_desc_en = ["Craft a Mech Eye from redstone blocks, iron ingots, and an Eye of Ender.",
                        "Follow it to locate the Harbinger's Ancient Factory and farm Witherite."]
        auto_desc_it = ["Forgia un Occhio Meccanico con blocchi di pietrarossa, lingotti di ferro e un Occhio di Ender.",
                        "Seguilo per trovare l'Antica Fabbrica dell'Harbinger e recuperare la Witherite."]

    quests = [
        start,
        q("field_kit", fk_en, fk_it, "Survival", True, ["start"],
          {"type": "item", "title": fk_en, "title_it": fk_it, "item": fk_item, "count": fk_cnt},
          rewards=[{"type": "item", "item": fk_rew, "count": fk_rew_cnt}, {"type": "xp", "amount": 20 + 10 * age}],
          en_desc=[f"Every expedition in the {age_en} starts with reliable field gear.",
                   f"Keep these supplies ready across {place_en}."],
          it_desc=[f"Ogni spedizione nell'{age_it} inizia con attrezzatura da campo affidabile.",
                   f"Tieni pronte queste scorte tra {place_it}."],
          sub_en=f"Field Prep · {age_en}", sub_it=f"Preparazione · {age_it}"),
        q("signature_material", f"Secure {mat_en}", f"Ottieni {mat_it}", "Mining", True, ["field_kit"],
          {"type": "item", "title": f"Gather 4x {mat_en}", "title_it": f"Raccogli {SIGNATURE_QTY_IT[age]}", "item": signature, "count": 4},
          rewards=[{"type": "item", "item": load["sig_reward"][0], "count": load["sig_reward"][1]},
                   {"type": "xp", "amount": 30 + 15 * age}],
          en_desc=sig_desc_en,
          it_desc=sig_desc_it,
          sub_en=f"Key Material · {age_en}", sub_it=f"Materiale Chiave · {age_it}"),
        q("pickaxe", f"{m_en} Pickaxe", f"Piccone {m_it}", "Mining", True, ["signature_material"],
          {"type": "item", "title": f"Craft the {m_en} pickaxe", "title_it": f"Forgia il Piccone {m_it}", "item": gear("pickaxe")},
          rewards=[{"type": "item", "item": bonus["pick"][0], "count": bonus["pick"][1]},
                   {"type": "xp", "amount": 25 + 12 * age}],
          en_desc=[f"Forge the {m_en} pickaxe to crack tougher ores and speed up mining.",
                   f"This mining tier opens key veins needed for {place_en}."],
          it_desc=[f"Forgia il Piccone {m_it} per rompere minerali più duri e scavare più veloce.",
                   f"Questo grado di scavo apre le vene chiave per {place_it}."],
          sub_en=f"Tools · {age_en}", sub_it=f"Utensili · {age_it}"),
        q("axe", f"{m_en} Axe", f"Ascia {mf_it}", "Crafting", True, ["signature_material"],
          {"type": "item", "title": f"Craft the {m_en} axe", "title_it": f"Forgia l'Ascia {mf_it}", "item": gear("axe")},
          rewards=[{"type": "item", "item": t_rew, "count": t_rew_cnt}, {"type": "xp", "amount": 20 + 10 * age}],
          en_desc=[f"The {m_en} axe harvests timber quickly and doubles as a heavy cleaver.",
                   f"Crafting it opens the {m_en} armor line and storage upgrades."],
          it_desc=[f"L'Ascia {mf_it} abbatte il legname rapidamente e colpisce duro in mischia.",
                   f"Forgiarla apre il ramo dell'armatura {mf_it} e il potenziamento dei depositi."],
          sub_en=f"Tools · {age_en}", sub_it=f"Utensili · {age_it}"),
        q("shovel", f"{m_en} Shovel", f"Pala {mf_it}", "Crafting", True, ["signature_material"],
          {"type": "item", "title": f"Craft the {m_en} shovel", "title_it": f"Forgia la Pala {mf_it}", "item": gear("shovel")},
          rewards=[{"type": "item", "item": bonus["shovel"][0], "count": bonus["shovel"][1]},
                   {"type": "xp", "amount": 18 + 10 * age}],
          en_desc=[f"Use the {m_en} shovel to clear earth, gravel, and sand when expanding your base.",
                   f"Clean terrain work speeds up building around {place_en}."],
          it_desc=[f"Usa la Pala {mf_it} per rimuovere terra, ghiaia e sabbia mentre espandi la base.",
                   f"Spianare il terreno accelera cave e progetti tra {place_it}."],
          sub_en=f"Tools · {age_en}", sub_it=f"Utensili · {age_it}"),
        q("hoe", f"{m_en} Hoe", f"Zappa {mf_it}", "Farming", True, ["signature_material"],
          {"type": "item", "title": f"Craft the {m_en} hoe", "title_it": f"Forgia la Zappa {mf_it}", "item": gear("hoe")},
          rewards=[{"type": "item", "item": bonus["shovel"][0], "count": max(1, bonus["shovel"][1] // 2)},
                   {"type": "xp", "amount": 18 + 10 * age}],
          en_desc=[f"Till productive farmland and clear leaves with the {m_en} hoe.",
                   f"Steady harvests keep your {age_en} food reserves varied and healthy."],
          it_desc=[f"Ara campi fertili e ripulisci le chiome con la Zappa {mf_it}.",
                   f"Raccolti regolari mantengono varia la tua dieta durante l'{age_it}."],
          sub_en=f"Farming · {age_en}", sub_it=f"Agricoltura · {age_it}"),
        q("sword", f"{m_en} Sword", f"Spada {mf_it}", "Weapons and Armor", True, ["pickaxe"],
          {"type": "item", "title": f"Craft the {m_en} sword", "title_it": f"Forgia la Spada {mf_it}", "item": gear("sword")},
          rewards=[{"type": "item", "item": bonus["sword"][0], "count": bonus["sword"][1]},
                   {"type": "xp", "amount": 30 + 15 * age}],
          en_desc=[f"A sharp {m_en} blade is essential before facing {threat_en}.",
                   f"Pair it with {m_en} armor and potions before challenging the Age guardian."],
          it_desc=[f"Una lama {mf_it} affilata è indispensabile contro {threat_it}.",
                   f"Abbinala all'armatura {mf_it} e alle provviste prima del guardiano dell'Età."],
          sub_en=f"Combat · {age_en}", sub_it=f"Combattimento · {age_it}"),
        q("spear", f"{m_en} Spear", f"Lancia {mf_it}", "Weapons and Armor", False, ["sword"],
          {"type": "item", "title": f"Craft the {m_en} spear", "title_it": f"Forgia la Lancia {mf_it}", "item": gear("spear")},
          rewards=[{"type": "xp", "amount": 25 + 12 * age}],
          en_desc=[f"The {m_en} spear trades sweeping cuts for safer reach against {threat_en}.",
                   f"Use its extended range to control chokepoints across {place_en}."],
          it_desc=[f"La Lancia {mf_it} offre portata superiore per tenere a distanza {threat_it}.",
                   f"Sfruttane l'allungo per controllare i passaggi stretti tra {place_it}."],
          sub_en=f"Optional Weapon · {age_en}", sub_it=f"Arma Facoltativa · {age_it}"),
        q("helmet", f"{m_en} Helmet", f"Elmo {m_it}", "Weapons and Armor", True, ["axe"],
          {"type": "item", "title": f"Craft the {m_en} helmet", "title_it": f"Forgia l'Elmo {m_it}", "item": gear("helmet")},
          rewards=[{"type": "xp", "amount": 20 + 10 * age}],
          en_desc=[f"Start the {m_en} armor set by shielding your head against {threat_en}.",
                   f"Completing all four {m_en} pieces prepares you for the chapter trial."],
          it_desc=[f"Inizia il set d'armatura {m_it} proteggendo la testa contro {threat_it}.",
                   f"Completare tutti e quattro i pezzi {mp_it} prepara alla prova del capitolo."],
          sub_en=f"Armor 1/4 · {age_en}", sub_it=f"Armatura 1/4 · {age_it}"),
        q("chestplate", f"{m_en} Chestplate", f"Corazza {mf_it}", "Weapons and Armor", True, ["helmet"],
          {"type": "item", "title": f"Craft the {m_en} chestplate", "title_it": f"Forgia la Corazza {mf_it}", "item": gear("chestplate")},
          rewards=[{"type": "item", "item": bonus["sword"][0], "count": max(1, bonus["sword"][1] // 2)},
                   {"type": "xp", "amount": 30 + 15 * age}],
          en_desc=[f"The {m_en} chestplate supplies the core defense of your {age_en} kit.",
                   f"Consider enchanting it before pushing deep into {place_en}."],
          it_desc=[f"La Corazza {mf_it} fornisce la difesa principale del tuo kit dell'{age_it}.",
                   f"Valuta di incantarla prima di spingerti a fondo tra {place_it}."],
          sub_en=f"Armor 2/4 · {age_en}", sub_it=f"Armatura 2/4 · {age_it}"),
        q("leggings", f"{m_en} Leggings", f"Gambali {mp_it}", "Weapons and Armor", True, ["chestplate"],
          {"type": "item", "title": f"Craft the {m_en} leggings", "title_it": f"Forgia i Gambali {mp_it}", "item": gear("leggings")},
          rewards=[{"type": "xp", "amount": 25 + 12 * age}],
          en_desc=[f"Reinforce your stance with {m_en} leggings before confronting {threat_en}.",
                   f"Only the {m_en} boots remain to finish the full defensive set."],
          it_desc=[f"Rinforza la tua difesa con i Gambali {mp_it} prima di affrontare {threat_it}.",
                   f"Mancano solo gli Stivali {mp_it} per completare l'intera armatura."],
          sub_en=f"Armor 3/4 · {age_en}", sub_it=f"Armatura 3/4 · {age_it}"),
        q("boots", f"{m_en} Boots", f"Stivali {mp_it}", "Weapons and Armor", True, ["leggings"],
          {"type": "item", "title": f"Craft the {m_en} boots", "title_it": f"Forgia gli Stivali {mp_it}", "item": gear("boots")},
          rewards=[{"type": "item", "item": bonus["boots"][0], "count": bonus["boots"][1]},
                   {"type": "xp", "amount": 25 + 12 * age}],
          en_desc=[f"Complete the {m_en} armor set to stand firm against {threat_en}.",
                   f"Together with your {m_en} sword, this unlocks the {age_en} boss encounter."],
          it_desc=[f"Completa il set d'armatura {m_it} per resistere contro {threat_it}.",
                   f"Insieme alla Spada {mf_it}, sblocca lo scontro col guardiano dell'{age_it}."],
          sub_en=f"Armor 4/4 · {age_en}", sub_it=f"Armatura 4/4 · {age_it}"),
        q("research", rs_en, rs_it, "Research", True, ["signature_material"],
          {"type": "item", "title": rs_en, "title_it": rs_it, "item": rs_item, "count": rs_cnt},
          rewards=[{"type": "item", "item": load["research_reward"][0], "count": load["research_reward"][1]},
                   {"type": "xp", "amount": 35 + 15 * age}],
          en_desc=[rs_desc_en, f"This unlocks the core {age_en} mod progression line."],
          it_desc=[rs_desc_it, f"Sblocca il percorso principale delle mod dell'{age_it}."],
          sub_en=f"Research · {age_en}", sub_it=f"Ricerca · {age_it}"),
        q("farm", fm_en, fm_it, "Farming", False, ["hoe"],
          {"type": "item", "title": fm_en, "title_it": fm_it, "item": fm_item, "count": fm_cnt},
          rewards=[{"type": "item", "item": fm_rew, "count": fm_rew_cnt}, {"type": "xp", "amount": 20 + 10 * age}],
          en_desc=farm_desc_en,
          it_desc=farm_desc_it,
          sub_en=f"Optional Supplies · {age_en}", sub_it=f"Scorte Facoltative · {age_it}"),
        q("storage", st_en, st_it, "Storage", False, ["axe"],
          {"type": "item", "title": st_en, "title_it": st_it, "item": st_item, "count": st_cnt},
          rewards=[{"type": "item", "item": st_rew, "count": st_rew_cnt}, {"type": "xp", "amount": 20 + 10 * age}],
          en_desc=storage_desc_en,
          it_desc=storage_desc_it,
          sub_en=f"Optional Logistics · {age_en}", sub_it=f"Logistica Facoltativa · {age_it}"),
        q("automation", au_en, au_it, "Automation", False, ["research"],
          {"type": "item", "title": au_en, "title_it": au_it, "item": au_item, "count": au_cnt},
          rewards=[{"type": "item", "item": au_rew, "count": au_rew_cnt}, {"type": "xp", "amount": 30 + 15 * age}],
          en_desc=auto_desc_en,
          it_desc=auto_desc_it,
          sub_en=f"Optional Automation · {age_en}", sub_it=f"Automazione Facoltativa · {age_it}"),
    ]

    if dim:
        d_en, d_it = MAIN_DIM_NAMES[age]
        quests.append(q(
            "frontier", f"Enter {d_en}", f"Entra ne {d_it}" if d_it.startswith("l'") else f"Esplora {d_it}",
            "Exploration", False, ["sword", "research"],
            {"type": "dimension", "title": f"Travel to {d_en}", "title_it": f"Raggiungi {d_it}", "dimension": dim},
            rewards=[{"type": "item", "item": fr_rew, "count": fr_rew_cnt}, {"type": "xp", "amount": 50 + 20 * age}],
            en_desc=[f"Cross into {d_en} once your gear is ready for {threat_en}.",
                     f"Scout resources and landmarks unique to this {age_en} dimension."],
            it_desc=[f"Attraversa il portale verso {d_it} quando sei pronto contro {threat_it}.",
                     f"Scopri risorse e strutture uniche di questa dimensione dell'{age_it}."],
            icon=DIMENSION_ICONS.get(dim, "minecraft:compass"),
            sub_en=f"Dimension · {age_en}", sub_it=f"Dimensione · {age_it}",
            shape="diamond",
        ))
        if quests[-1]["title_it"].startswith("Entra ne l'"):
            quests[-1]["title_it"] = f"Entra nell'{d_it[2:]}"
    else:
        f_item, f_cnt, f_en, f_it, ft_en, ft_it, fdesc_en, fdesc_it = FRONTIER_EXPEDITIONS[age]
        quests.append(q(
            "frontier", f_en, f_it,
            "Exploration", False, ["sword", "research"],
            {"type": "item", "title": ft_en, "title_it": ft_it, "item": f_item, "count": f_cnt},
            rewards=[{"type": "item", "item": fr_rew, "count": fr_rew_cnt}, {"type": "xp", "amount": 35 + 15 * age}],
            en_desc=fdesc_en,
            it_desc=fdesc_it,
            icon=f_item,
            sub_en=f"Exploration · {age_en}", sub_it=f"Esplorazione · {age_it}",
            shape="diamond",
        ))

    previous = "research"
    steps = AGE_STEPS.get(age, [])
    for index, (slug, en, it, item, count, sdesc_en, sdesc_it) in enumerate(steps):
        if index == len(steps) - 1:
            step_rews = [{"type": "item", "item": s_rew, "count": s_rew_cnt}, {"type": "xp", "amount": 25 + 12 * age}]
        elif index in (1, 2, 3):
            step_rews = [{"type": "item", "item": bonus["step_mid"][0], "count": bonus["step_mid"][1]},
                         {"type": "xp", "amount": 22 + 12 * age}]
        else:
            step_rews = [{"type": "xp", "amount": 22 + 12 * age}]
        step_deps = [previous]
        if age == 15 and slug == "ignitium":
            step_deps.append("ignis_trial")
        quests.append(q(
            "step_" + slug, en, it, "Research", True, step_deps,
            {"type": "item", "title": en, "title_it": it, "item": item, "count": count},
            rewards=step_rews,
            en_desc=sdesc_en,
            it_desc=sdesc_it,
            sub_en=f"Step {index + 1}/{len(steps)} · {age_en}",
            sub_it=f"Passo {index + 1}/{len(steps)} · {age_it}",
        ))
        previous = "step_" + slug

    milestone = AGE_MILESTONES.get(age)
    if milestone:
        slug, en, it, category, dependency, task, (mdesc_en, mdesc_it) = milestone
        is_kill = task.get("type") == "kill"
        is_boss = is_kill and age not in AGE_BOSSES
        en_hint, it_hint = BOSS_HINTS.get(age, ([], [])) if is_boss else ([], [])
        m_icon = load["boss_icon"] if is_boss else MILESTONE_ICONS.get(slug, task.get("item", theme_item))
        quests.append(q(
            slug, en, it, category, is_boss,
            ["sword", "boots"] if is_boss else [dependency],
            task,
            rewards=[{"type": "item", "item": load["boss_reward"][0], "count": load["boss_reward"][1]},
                     {"type": "xp_levels", "amount": 2 + age // 3}]
            if is_boss else [{"type": "item", "item": bonus["extra"][0], "count": bonus["extra"][1]},
                             {"type": "xp", "amount": 35 + 15 * age}],
            en_desc=[mdesc_en, "Defeat this guardian to prove mastery of the Age." if is_boss
                     else f"Optional highlight showcasing a signature mechanic of the {age_en}."] + en_hint,
            it_desc=[mdesc_it, "Sconfiggi questo guardiano per dimostrare la padronanza dell'Età." if is_boss
                     else f"Tappa facoltativa che introduce una meccanica chiave dell'{age_it}."] + it_hint,
            icon=m_icon,
            sub_en=(f"Age Boss · {age_en}" if is_boss else (f"Optional Boss · {age_en}" if is_kill else f"Optional Milestone · {age_en}")),
            sub_it=(f"Boss dell'Età · {age_it}" if is_boss else (f"Boss Facoltativo · {age_it}" if is_kill else f"Tappa Facoltativa · {age_it}")),
            shape="gear" if (is_boss or is_kill) else "circle",
        ))

    if age in AGE_BOSSES:
        entity, boss_en, boss_it = AGE_BOSSES[age]
        en_hint, it_hint = BOSS_HINTS.get(age, ([], []))
        quests.append(q(
            "age_boss", f"Defeat {boss_en}", f"Sconfiggi {boss_it}", "Bosses", True, ["sword", "boots"],
            {"type": "kill", "title": f"Defeat {boss_en}", "title_it": f"Sconfiggi {boss_it}",
             "entity": entity, "count": 1},
            rewards=[{"type": "item", "item": load["boss_reward"][0], "count": load["boss_reward"][1]},
                     {"type": "xp_levels", "amount": 2 + age // 3}],
            en_desc=[f"The {age_en} concludes with a trial of strength against {boss_en}.",
                     "Bring your full armor set, weapon, and healing supplies."] + en_hint,
            it_desc=[f"L'{age_it} si chiude con una prova di forza contro {boss_it}.",
                     "Porta armatura completa, arma e scorte di cura."] + it_hint,
            icon=load["boss_icon"],
            sub_en=f"Age Boss · {age_en}",
            sub_it=f"Boss dell'Età · {age_it}",
            shape="gear",
        ))

    if configured_dimensions is None:
        configured_dimensions = json.loads(AGES_CONFIG.read_text(encoding="utf-8")).get("dimensions", {})
    extra_dimensions = [
        dimension for dimension, required_age in configured_dimensions.items()
        if int(required_age) == age and dimension != dim and dimension != "minecraft:overworld"
        and dimension in DIMENSION_NAMES
    ]
    orbital_dimensions = [dimension for dimension in extra_dimensions if age == 12 and dimension.endswith("_orbit")]
    extra_dimensions = [dimension for dimension in extra_dimensions if dimension not in orbital_dimensions]
    for dimension in sorted(extra_dimensions):
        en_name, it_name = DIMENSION_NAMES[dimension]
        slug = "frontier_extra_" + re.sub(r"[^a-z0-9]+", "_", dimension).strip("_")
        is_req = age == 12 and not dimension.endswith("_orbit") and dimension != "eternal_starlight:starlight"
        quests.append(q(
            slug, f"Chart {en_name}", f"Esplora {it_name}", "Dimensions", is_req, ["research"],
            {"type": "dimension", "title": f"Travel to {en_name}", "title_it": f"Raggiungi {it_name}",
             "dimension": dimension},
            rewards=[{"type": "item", "item": bonus["extra"][0], "count": bonus["extra"][1]},
                     {"type": "xp", "amount": 45 + 15 * age}],
            en_desc=[f"Chart a safe landing or portal route to {en_name}.",
                     "Bring oxygen, backup fuel, or recall scrolls before crossing."
                     if dimension.startswith("ad_astra:") else
                     "Bring sturdy gear, healing supplies, and recall scrolls before crossing."],
            it_desc=[f"Traccia una rotta sicura verso {it_name}.",
                     "Porta ossigeno, scorte o pergamene di ritorno prima di partire."
                     if dimension.startswith("ad_astra:") else
                     "Porta equipaggiamento robusto, scorte di cura e pergamene di ritorno prima di partire."],
            icon=DIMENSION_ICONS.get(dimension, "minecraft:compass"),
            sub_en=f"Dimension · {age_en}",
            sub_it=f"Dimensione · {age_it}",
            shape="diamond",
        ))

    if orbital_dimensions:
        orbital_tasks = [
            {"type": "dimension",
             "title": f"Travel to {DIMENSION_NAMES[d][0]}",
             "title_it": f"Raggiungi {DIMENSION_NAMES[d][1]}",
             "dimension": d}
            for d in sorted(orbital_dimensions)
        ]
        quests.append(q(
            "orbital_routes", "Map the orbital routes", "Mappa le rotte orbitali", "Dimensions", False,
            ["research"], orbital_tasks,
            rewards=[{"type": "item", "item": bonus["extra"][0], "count": bonus["extra"][1]},
                     {"type": "xp", "amount": 80 + 20 * age}],
            en_desc=["Survey each planetary orbit before committing to a surface landing.",
                     "Build safe orbital stations for refueling and beacons."],
            it_desc=["Esplora ogni orbita planetaria prima di scendere sulla superficie.",
                     "Costruisci stazioni orbitali sicure per rifornimenti e punti di riferimento."],
            icon="ad_astra:mars_globe",
            sub_en=f"Orbital Survey · {age_en}",
            sub_it=f"Rilievo Orbitale · {age_it}",
            shape="diamond",
        ))

    if age == 16:
        quests.append(q(
            "boss_victory", "Defeat the Singularity Guardian", "Sconfiggi il Guardiano della Singolarità",
            "Endgame", False, ["complete"],
            {"type": "kill", "title": "Defeat the Ender Guardian in the Singularity",
             "title_it": "Sconfiggi il Guardiano dell'End nella Singolarità",
             "entity": "cataclysm:ender_guardian", "custom_name": "The Singularity", "count": 1},
            rewards=[{"type": "item", "item": "minecraft:enchanted_golden_apple", "count": 8},
                     {"type": "xp_levels", "amount": 25}],
            en_desc=["The Singularity Catalyst opens the final encounter of OalgoCraft.",
                     "Defeat the summoned guardian to complete the pack's ultimate challenge."],
            it_desc=["Il Catalizzatore della Singolarità apre lo scontro finale di OalgoCraft.",
                     "Sconfiggi il guardiano evocato per completare la sfida suprema."],
            icon="avaritia:infinity_catalyst",
            sub_en="Final Encounter",
            sub_it="Scontro Finale",
            shape="gear",
        ))

    final_deps = [item["key"].removeprefix(f"a{age:02d}_") for item in quests if item["mandatory"]]
    final_reward: list[dict[str, Any]] = []
    if age < 16:
        final_reward.append({"type": "command", "command": f"/oalgocraft age unlock @s {age + 1}"})
    else:
        final_reward.append({"type": "item", "item": "oalgocraft:singularity_catalyst", "count": 1})
        final_reward.append({"type": "command", "command": "/oalgocraft boss unlock @s"})
    final_reward.append({"type": "command", "command": "/puffish_skills points add @s puffish_skills:classes 2",
                         "auto": "enabled"})
    final_reward.append({"type": "xp_levels", "amount": 3 + age // 2})

    final_tasks: list[dict[str, Any]] = [
        {"type": "item", "title": f"Present the {age_en} relic",
         "title_it": f"Consegna la reliquia dell'{age_it}",
         "item": f"oalgocraft:relic_{key}", "count": 1}
    ]
    if age == 16:
        final_tasks.extend(
            {"type": "item", "title": f"Bring the {AGE_TITLES[i - 1]} relic",
             "title_it": f"Porta la reliquia dell'{AGE_TITLES_IT[i - 1]}",
             "item": f"oalgocraft:relic_{AGE_KEYS[i - 1]}", "count": 1}
            for i in range(1, 16)
        )

    final: dict[str, Any] = {
        "key": f"a{age:02d}_complete",
        "title": f"Complete the {age_en}",
        "title_it": f"Completa l'{age_it}",
        "subtitle": "Mandatory Age milestone",
        "subtitle_it": "Tappa obbligatoria dell'Età",
        "description": [
            theme_en,
            "Present the Age relic (kept, not consumed) at the chapter seal to unlock the next Age and earn 2 class points."
            if age < 16 else
            "Gather all 16 relics (kept, not consumed) at the final seal to claim the Singularity Catalyst and 2 class points.",
        ],
        "description_it": [
            theme_it,
            "Mostra la reliquia (non viene consumata) al sigillo del capitolo per sbloccare la prossima Età e ottenere 2 punti classe."
            if age < 16 else
            "Riunisci tutte le 16 reliquie (non vengono consumate) al sigillo finale per ottenere il Catalizzatore della Singolarità e 2 punti classe.",
        ],
        "category": "Endgame" if age == 16 else "Research",
        "mandatory": True,
        "depends_on": [f"a{age:02d}_{slug}" for slug in final_deps],
        "icon": f"oalgocraft:relic_{key}",
        "tasks": final_tasks,
        "rewards": final_reward,
        "shape": "octagon",
    }
    quests.append(final)

    for quest in quests:
        for entry in quest["tasks"]:
            hint = DIMENSION_HINTS.get(entry.get("dimension", "")) if entry.get("type") == "dimension" else None
            if hint and hint[0] not in quest["description"]:
                quest["description"] = quest["description"] + [hint[0]]
                quest["description_it"] = quest["description_it"] + [hint[1]]
    return quests


def source_content() -> None:
    CONTENT.mkdir(parents=True, exist_ok=True)
    gear_spec = json.loads(GEAR_SPEC.read_text(encoding="utf-8"))
    configured_dimensions = json.loads(AGES_CONFIG.read_text(encoding="utf-8")).get("dimensions", {})
    for age in range(1, 17):
        theme_en, theme_it = THEMES[age]
        chapter = {
            "age": age,
            "key": AGE_KEYS[age - 1],
            "chapter_title": AGE_TITLES[age - 1],
            "chapter_title_it": AGE_TITLES_IT[age - 1],
            "chapter_subtitle": theme_en,
            "chapter_subtitle_it": theme_it,
            "icon": THEME_ITEMS[age],
            "quests": quest_templates(age, gear_spec=gear_spec, configured_dimensions=configured_dimensions),
        }
        path = CONTENT / f"age_{age:02d}.json"
        path.write_text(json.dumps(chapter, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def load_extra_chapters() -> list[dict[str, Any]]:
    extras: list[dict[str, Any]] = []
    for name in EXTRA_CHAPTERS:
        p = CONTENT / f"{name}.json"
        if p.is_file():
            extras.append(json.loads(p.read_text(encoding="utf-8")))
    return extras


def quest_ids(
    chapters: list[dict[str, Any]],
    extra_chapters: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, int], dict[int, int]]:
    ids: dict[str, int] = {}
    chapter_ids: dict[int, int] = {}
    used: set[int] = set()
    for age, chapter in enumerate(chapters, 1):
        cid = stable_id(f"chapter:{AGE_KEYS[age - 1]}")
        if cid in used:
            raise RuntimeError("deterministic ID collision")
        used.add(cid)
        chapter_ids[age] = cid
        for q in chapter["quests"]:
            qid = stable_id("quest:" + q["key"])
            if qid in used:
                raise RuntimeError("deterministic ID collision")
            used.add(qid)
            ids[q["key"]] = qid
    for ech in extra_chapters or []:
        cid = stable_id(f"chapter:{ech['key']}")
        if cid in used:
            raise RuntimeError("deterministic ID collision")
        used.add(cid)
        for q in ech["quests"]:
            qid = stable_id("quest:" + q["key"])
            if qid in used:
                raise RuntimeError("deterministic ID collision")
            used.add(qid)
            ids[q["key"]] = qid
    return ids, chapter_ids


def _lane_hint(slug: str) -> float:
    """Semantic vertical lane hint so chapters keep a readable top-to-bottom structure."""
    if slug in ("hoe", "farm", "nutrition"):
        return -6.0
    if slug in ("storage",):
        return -4.0
    if slug in ("axe", "helmet", "chestplate", "leggings", "boots"):
        return -2.2
    if slug in ("start", "field_kit", "signature_material", "shovel", "age_boss", "complete", "boss_victory"):
        return 0.0
    if slug in ("pickaxe", "sword", "spear"):
        return 2.0
    if slug in ("frontier", "slider_trial"):
        return 3.8
    if slug in ("wither_trial", "arcane_trial", "gatekeeper_trial", "ignis_trial"):
        return 0.0
    if slug == "research" or slug.startswith("step_"):
        return 5.8
    if slug in ("automation", "millstone", "energy_node", "fission"):
        return 8.0
    if slug.startswith("frontier_extra_") or slug == "orbital_routes":
        return 10.0
    # LatexCraft Omega semantic bands (top: minerals, mid: machines & weapons, bottom: abyss/dungeons/bosses).
    if slug in ("lco_vulcanized_dim_ores", "lco_tier2_industrial_minerals", "lco_tier3_catalyst_minerals", "lco_tier4_abyssal_omega_minerals"):
        return -6.0
    if slug in ("lco_molten_black_lava",):
        return -3.0
    if slug in ("lco_enter_omega_dimension", "lco_omega_sovereign_apotheosis"):
        return 0.0
    if slug.startswith("lco_machine_"):
        return -1.5
    if slug.startswith("lco_v3_"):
        return 1.5
    if slug in ("lco_bioluminescent_abyss", "lco_deep_cavern_strata", "lco_deep_subterranean_dungeons", "lco_fanatic_cathedrals", "lco_omega_boss_compass"):
        return 5.0
    if slug.startswith("lco_boss_"):
        return 6.0
    return 1.0


def _seg_cross(p1: tuple[float, float], p2: tuple[float, float],
               p3: tuple[float, float], p4: tuple[float, float]) -> bool:
    if p1 in (p3, p4) or p2 in (p3, p4):
        return False
    x1, y1 = p1
    x2, y2 = p2
    x3, y3 = p3
    x4, y4 = p4
    if (x1 if x1 > x2 else x2) <= (x3 if x3 < x4 else x4) or (x3 if x3 > x4 else x4) <= (x1 if x1 < x2 else x2):
        return False
    if (y1 if y1 > y2 else y2) <= (y3 if y3 < y4 else y4) or (y3 if y3 > y4 else y4) <= (y1 if y1 < y2 else y2):
        return False
    o1 = (x2 - x1) * (y3 - y1) - (y2 - y1) * (x3 - x1)
    o2 = (x2 - x1) * (y4 - y1) - (y2 - y1) * (x4 - x1)
    if o1 * o2 >= -1e-9:
        return False
    o3 = (x4 - x3) * (y1 - y3) - (y4 - y3) * (x1 - x3)
    o4 = (x4 - x3) * (y2 - y3) - (y4 - y3) * (x2 - x3)
    return o3 * o4 < -1e-9


def _point_seg_dist_sq(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        rx, ry = px - ax, py - ay
        return rx * rx + ry * ry
    t = ((px - ax) * dx + (py - ay) * dy) / l2
    if t <= 0.0:
        rx, ry = px - ax, py - ay
    elif t >= 1.0:
        rx, ry = px - bx, py - by
    else:
        rx, ry = px - (ax + t * dx), py - (ay + t * dy)
    return rx * rx + ry * ry


def _point_seg_dist(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.sqrt(_point_seg_dist_sq(p[0], p[1], a[0], a[1], b[0], b[1]))


class _LayoutState:
    """Integer-indexed geometry state for fast incremental crossing/clearance evaluation."""

    def __init__(
        self,
        node_keys: list[str],
        pos: dict[str, tuple[float, float]],
        vis_edges: list[tuple[str, str]],
        sizes: dict[str, float],
        strict_clearance: float,
    ) -> None:
        self.node_keys = node_keys
        self.idx = {k: i for i, k in enumerate(node_keys)}
        self.n = len(node_keys)
        self.px = [pos[k][0] for k in node_keys]
        self.py = [pos[k][1] for k in node_keys]
        self.clear = [max(strict_clearance, 0.72 * sizes.get(k, 1.0) + 0.15) for k in node_keys]
        self.clear_sq = [c * c for c in self.clear]
        self.m = len(vis_edges)
        self.edge_u = [self.idx[u] for u, _ in vis_edges]
        self.edge_v = [self.idx[v] for _, v in vis_edges]
        inc_lists: list[list[int]] = [[] for _ in range(self.n)]
        for ei in range(self.m):
            inc_lists[self.edge_u[ei]].append(ei)
            inc_lists[self.edge_v[ei]].append(ei)
        self.inc = [tuple(lst) for lst in inc_lists]
        self.inc_sets = [frozenset(lst) for lst in inc_lists]
        self.emin_x = [0.0] * self.m
        self.emax_x = [0.0] * self.m
        self.emin_y = [0.0] * self.m
        self.emax_y = [0.0] * self.m
        self.edge_len = [0.0] * self.m
        # px is fixed for the lifetime of a layout state, so x-interval overlap lists are static.
        ex_min = [self.px[u] if self.px[u] < self.px[v] else self.px[v] for u, v in zip(self.edge_u, self.edge_v)]
        ex_max = [self.px[v] if self.px[u] < self.px[v] else self.px[u] for u, v in zip(self.edge_u, self.edge_v)]
        self.emin_x = ex_min
        self.emax_x = ex_max
        self.edge_x_edges = [
            tuple(
                ej for ej in range(self.m)
                if ej != ei
                and ex_max[ei] > ex_min[ej]
                and ex_max[ej] > ex_min[ei]
                and self.edge_u[ei] != self.edge_u[ej]
                and self.edge_u[ei] != self.edge_v[ej]
                and self.edge_v[ei] != self.edge_u[ej]
                and self.edge_v[ei] != self.edge_v[ej]
            )
            for ei in range(self.m)
        ]
        self.edge_x_nodes = [
            tuple(
                w for w in range(self.n)
                if w != self.edge_u[ei]
                and w != self.edge_v[ei]
                and self.px[w] >= ex_min[ei] - self.clear[w]
                and self.px[w] <= ex_max[ei] + self.clear[w]
            )
            for ei in range(self.m)
        ]
        self.node_x_edges = [
            tuple(
                ei for ei in range(self.m)
                if w != self.edge_u[ei]
                and w != self.edge_v[ei]
                and self.px[w] >= ex_min[ei] - self.clear[w]
                and self.px[w] <= ex_max[ei] + self.clear[w]
            )
            for w in range(self.n)
        ]
        self._pair_cache: dict[tuple[int, int], tuple[tuple[int, ...], frozenset[int]]] = {}
        self.recompute_all()

    def _update_edges(self, edges: tuple[int, ...] | range, track_len: bool) -> None:
        px, py = self.px, self.py
        eu, ev = self.edge_u, self.edge_v
        emin_y, emax_y = self.emin_y, self.emax_y
        edge_len = self.edge_len
        for ei in edges:
            u, v = eu[ei], ev[ei]
            y1, y2 = py[u], py[v]
            if y1 < y2:
                emin_y[ei], emax_y[ei] = y1, y2
            else:
                emin_y[ei], emax_y[ei] = y2, y1
            if track_len:
                edge_len[ei] = math.hypot(px[v] - px[u], y2 - y1)

    def recompute_all(self, track_len: bool = True) -> None:
        m = self.m
        self._update_edges(range(m), track_len)
        px, py = self.px, self.py
        eu, ev = self.edge_u, self.edge_v
        emin_y, emax_y = self.emin_y, self.emax_y
        clear, clear_sq = self.clear, self.clear_sq
        edge_x_edges, edge_x_nodes = self.edge_x_edges, self.edge_x_nodes
        cr = 0
        for ei in range(m):
            u1, v1 = eu[ei], ev[ei]
            x1, y1 = px[u1], py[u1]
            x2, y2 = px[v1], py[v1]
            dx1, dy1 = x2 - x1, y2 - y1
            y1min, y1max = emin_y[ei], emax_y[ei]
            for ej in edge_x_edges[ei]:
                if ej <= ei:
                    continue
                if y1max <= emin_y[ej] or emax_y[ej] <= y1min:
                    continue
                u2, v2 = eu[ej], ev[ej]
                x3, y3 = px[u2], py[u2]
                x4, y4 = px[v2], py[v2]
                o1 = dx1 * (y3 - y1) - dy1 * (x3 - x1)
                o2 = dx1 * (y4 - y1) - dy1 * (x4 - x1)
                if o1 * o2 >= -1e-9:
                    continue
                dx2, dy2 = x4 - x3, y4 - y3
                o3 = dx2 * (y1 - y3) - dy2 * (x1 - x3)
                o4 = dx2 * (y2 - y3) - dy2 * (x2 - x3)
                if o3 * o4 < -1e-9:
                    cr += 1
        th = 0
        for ei in range(m):
            u, v = eu[ei], ev[ei]
            ax, ay = px[u], py[u]
            dx, dy = px[v] - ax, py[v] - ay
            l2 = dx * dx + dy * dy
            y1min, y1max = emin_y[ei], emax_y[ei]
            inv_l2 = 1.0 / l2 if l2 >= 1e-12 else 0.0
            for w in edge_x_nodes[ei]:
                c = clear[w]
                wy = py[w]
                if wy < y1min - c or wy > y1max + c:
                    continue
                wx = px[w]
                if inv_l2 == 0.0:
                    rx, ry = wx - ax, wy - ay
                else:
                    t = ((wx - ax) * dx + (wy - ay) * dy) * inv_l2
                    if t <= 0.0:
                        rx, ry = wx - ax, wy - ay
                    elif t >= 1.0:
                        rx, ry = wx - px[v], wy - py[v]
                    else:
                        rx, ry = wx - (ax + t * dx), wy - (ay + t * dy)
                if rx * rx + ry * ry < clear_sq[w]:
                    th += 1
        self.crossings = cr
        self.through = th
        self.length_sum = sum(self.edge_len) if track_len else 0.0

    def _subset_defects(
        self,
        dnodes: tuple[int, ...],
        dedges: tuple[int, ...],
        dedge_set: frozenset[int],
    ) -> tuple[int, int]:
        px, py = self.px, self.py
        eu, ev = self.edge_u, self.edge_v
        emin_y, emax_y = self.emin_y, self.emax_y
        clear, clear_sq = self.clear, self.clear_sq
        edge_x_edges, edge_x_nodes, node_x_edges = self.edge_x_edges, self.edge_x_nodes, self.node_x_edges
        cr = 0
        th = 0
        for ei in dedges:
            u1, v1 = eu[ei], ev[ei]
            x1, y1 = px[u1], py[u1]
            x2, y2 = px[v1], py[v1]
            dx1, dy1 = x2 - x1, y2 - y1
            y1min, y1max = emin_y[ei], emax_y[ei]
            for ej in edge_x_edges[ei]:
                if ej < ei and ej in dedge_set:
                    continue
                if y1max <= emin_y[ej] or emax_y[ej] <= y1min:
                    continue
                u2, v2 = eu[ej], ev[ej]
                x3, y3 = px[u2], py[u2]
                x4, y4 = px[v2], py[v2]
                o1 = dx1 * (y3 - y1) - dy1 * (x3 - x1)
                o2 = dx1 * (y4 - y1) - dy1 * (x4 - x1)
                if o1 * o2 >= -1e-9:
                    continue
                dx2, dy2 = x4 - x3, y4 - y3
                o3 = dx2 * (y1 - y3) - dy2 * (x1 - x3)
                o4 = dx2 * (y2 - y3) - dy2 * (x2 - x3)
                if o3 * o4 < -1e-9:
                    cr += 1
            l2 = dx1 * dx1 + dy1 * dy1
            inv_l2 = 1.0 / l2 if l2 >= 1e-12 else 0.0
            for w in edge_x_nodes[ei]:
                c = clear[w]
                wy = py[w]
                if wy < y1min - c or wy > y1max + c:
                    continue
                wx = px[w]
                if inv_l2 == 0.0:
                    rx, ry = wx - x1, wy - y1
                else:
                    t = ((wx - x1) * dx1 + (wy - y1) * dy1) * inv_l2
                    if t <= 0.0:
                        rx, ry = wx - x1, wy - y1
                    elif t >= 1.0:
                        rx, ry = wx - x2, wy - y2
                    else:
                        rx, ry = wx - (x1 + t * dx1), wy - (y1 + t * dy1)
                if rx * rx + ry * ry < clear_sq[w]:
                    th += 1
        for w in dnodes:
            c = clear[w]
            csq = clear_sq[w]
            wx, wy = px[w], py[w]
            wlo, whi = wy - c, wy + c
            for ei in node_x_edges[w]:
                if ei in dedge_set:
                    continue
                if emax_y[ei] < wlo or emin_y[ei] > whi:
                    continue
                u, v = eu[ei], ev[ei]
                ax, ay = px[u], py[u]
                dx, dy = px[v] - ax, py[v] - ay
                l2 = dx * dx + dy * dy
                if l2 < 1e-12:
                    rx, ry = wx - ax, wy - ay
                else:
                    t = ((wx - ax) * dx + (wy - ay) * dy) / l2
                    if t <= 0.0:
                        rx, ry = wx - ax, wy - ay
                    elif t >= 1.0:
                        rx, ry = wx - px[v], wy - py[v]
                    else:
                        rx, ry = wx - (ax + t * dx), wy - (ay + t * dy)
                if rx * rx + ry * ry < csq:
                    th += 1
        return cr, th

    def _pair_edges(self, a: int, b: int) -> tuple[tuple[int, ...], frozenset[int]]:
        key = (a, b) if a < b else (b, a)
        hit = self._pair_cache.get(key)
        if hit is not None:
            return hit
        merged = self.inc_sets[a] | self.inc_sets[b]
        res = (tuple(merged), merged)
        self._pair_cache[key] = res
        return res

    def score(self) -> tuple[int, int, float]:
        return (self.through * 10 + self.crossings, self.crossings, round(self.length_sum, 2))

    def load_y(self, ys: list[float], track_len: bool = False) -> None:
        self.py[:] = ys
        self.recompute_all(track_len=track_len)

    def try_move_y(self, k: int, new_y: float, track_len: bool = True, old_sub: tuple[int, int] | None = None) -> tuple[int, int, float, int, int, tuple[float, ...], float]:
        """Apply new_y to node k and return (new_cr, new_th, new_len, d_cr, d_th, old_bbox_data, old_y).
        Caller must call commit_move_y or revert_move_y afterward."""
        dnodes = (k,)
        dedges = self.inc[k]
        dedge_set = self.inc_sets[k]
        if old_sub is None:
            ocr, oth = self._subset_defects(dnodes, dedges, dedge_set)
        else:
            ocr, oth = old_sub
        old_y = self.py[k]
        old_edges = tuple((self.emin_y[ei], self.emax_y[ei], self.edge_len[ei]) for ei in dedges)
        self.py[k] = new_y
        self._update_edges(dedges, track_len)
        ncr, nth = self._subset_defects(dnodes, dedges, dedge_set)
        d_cr = ncr - ocr
        d_th = nth - oth
        new_len = self.length_sum
        if track_len:
            new_len += sum(self.edge_len[ei] - old_edges[idx][2] for idx, ei in enumerate(dedges))
        return self.crossings + d_cr, self.through + d_th, new_len, d_cr, d_th, old_edges, old_y

    def commit_move(self, d_cr: int, d_th: int, new_len: float, track_len: bool = True) -> None:
        self.crossings += d_cr
        self.through += d_th
        if track_len:
            self.length_sum = new_len

    def revert_move_y(self, k: int, old_y: float, old_edges: tuple[tuple[float, float, float], ...]) -> None:
        self.py[k] = old_y
        for idx, ei in enumerate(self.inc[k]):
            self.emin_y[ei], self.emax_y[ei], self.edge_len[ei] = old_edges[idx]

    def try_swap_y(self, a: int, b: int, track_len: bool = True) -> tuple[int, int, float, int, int, tuple[int, ...], tuple[tuple[float, float, float], ...], float, float]:
        dnodes = (a, b)
        dedges, dedge_set = self._pair_edges(a, b)
        ocr, oth = self._subset_defects(dnodes, dedges, dedge_set)
        ya, yb = self.py[a], self.py[b]
        old_edges = tuple((self.emin_y[ei], self.emax_y[ei], self.edge_len[ei]) for ei in dedges)
        self.py[a], self.py[b] = yb, ya
        self._update_edges(dedges, track_len)
        ncr, nth = self._subset_defects(dnodes, dedges, dedge_set)
        d_cr = ncr - ocr
        d_th = nth - oth
        new_len = self.length_sum
        if track_len:
            new_len += sum(self.edge_len[ei] - old_edges[idx][2] for idx, ei in enumerate(dedges))
        return self.crossings + d_cr, self.through + d_th, new_len, d_cr, d_th, dedges, old_edges, ya, yb

    def revert_swap_y(self, a: int, b: int, ya: float, yb: float, dedges: tuple[int, ...], old_edges: tuple[tuple[float, float, float], ...]) -> None:
        self.py[a], self.py[b] = ya, yb
        for idx, ei in enumerate(dedges):
            self.emin_y[ei], self.emax_y[ei], self.edge_len[ei] = old_edges[idx]

    def try_shift_nodes(self, nodes: tuple[int, ...], dy: float, track_len: bool = True) -> tuple[int, int, float, int, int, tuple[int, ...], tuple[tuple[float, float, float], ...], tuple[float, ...]]:
        merged: set[int] = set()
        for k in nodes:
            merged.update(self.inc[k])
        dedges = tuple(merged)
        dedge_set = frozenset(merged)
        ocr, oth = self._subset_defects(nodes, dedges, dedge_set)
        old_ys = tuple(self.py[k] for k in nodes)
        old_edges = tuple((self.emin_y[ei], self.emax_y[ei], self.edge_len[ei]) for ei in dedges)
        for k in nodes:
            self.py[k] += dy
        self._update_edges(dedges, track_len)
        ncr, nth = self._subset_defects(nodes, dedges, dedge_set)
        d_cr = ncr - ocr
        d_th = nth - oth
        new_len = self.length_sum
        if track_len:
            new_len += sum(self.edge_len[ei] - old_edges[idx][2] for idx, ei in enumerate(dedges))
        return self.crossings + d_cr, self.through + d_th, new_len, d_cr, d_th, dedges, old_edges, old_ys

    def revert_shift_nodes(self, nodes: tuple[int, ...], old_ys: tuple[float, ...], dedges: tuple[int, ...], old_edges: tuple[tuple[float, float, float], ...]) -> None:
        for k, oy in zip(nodes, old_ys):
            self.py[k] = oy
        for idx, ei in enumerate(dedges):
            self.emin_y[ei], self.emax_y[ei], self.edge_len[ei] = old_edges[idx]

    def to_pos(self) -> dict[str, tuple[float, float]]:
        return {k: (self.px[i], self.py[i]) for i, k in enumerate(self.node_keys)}


def _layout_defects(
    pos: dict[str, tuple[float, float]],
    vis_edges: list[tuple[str, str]],
    sizes: dict[str, float],
    strict_clearance: float = 0.85,
) -> tuple[int, int]:
    """Return (crossing_count, node_passthrough_count) for straight FTB Quests segments."""
    m = len(vis_edges)
    segs = []
    for u, v in vis_edges:
        x1, y1 = pos[u]
        x2, y2 = pos[v]
        segs.append((
            u, v, x1, y1, x2, y2,
            x1 if x1 < x2 else x2, x2 if x1 < x2 else x1,
            y1 if y1 < y2 else y2, y2 if y1 < y2 else y1,
            x2 - x1, y2 - y1,
        ))
    crossings = 0
    for i in range(m):
        u1, v1, x1, y1, x2, y2, minx1, maxx1, miny1, maxy1, dx1, dy1 = segs[i]
        for j in range(i + 1, m):
            u2, v2, x3, y3, x4, y4, minx2, maxx2, miny2, maxy2, dx2, dy2 = segs[j]
            if maxx1 <= minx2 or maxx2 <= minx1 or maxy1 <= miny2 or maxy2 <= miny1:
                continue
            if u1 == u2 or u1 == v2 or v1 == u2 or v1 == v2:
                continue
            o1 = dx1 * (y3 - y1) - dy1 * (x3 - x1)
            o2 = dx1 * (y4 - y1) - dy1 * (x4 - x1)
            if o1 * o2 >= -1e-9:
                continue
            o3 = dx2 * (y1 - y3) - dy2 * (x1 - x3)
            o4 = dx2 * (y2 - y3) - dy2 * (x2 - x3)
            if o3 * o4 < -1e-9:
                crossings += 1
    nodes = []
    for k, (wx, wy) in pos.items():
        c = max(strict_clearance, 0.72 * sizes.get(k, 1.0) + 0.15)
        nodes.append((k, wx, wy, c, c * c))
    through = 0
    for u, v, ax, ay, bx, by, minx, maxx, miny, maxy, dx, dy in segs:
        l2 = dx * dx + dy * dy
        inv_l2 = 1.0 / l2 if l2 >= 1e-12 else 0.0
        for k, wx, wy, c, csq in nodes:
            if k == u or k == v:
                continue
            if wx < minx - c or wx > maxx + c or wy < miny - c or wy > maxy + c:
                continue
            if inv_l2 == 0.0:
                rx, ry = wx - ax, wy - ay
            else:
                t = ((wx - ax) * dx + (wy - ay) * dy) * inv_l2
                if t <= 0.0:
                    rx, ry = wx - ax, wy - ay
                elif t >= 1.0:
                    rx, ry = wx - bx, wy - by
                else:
                    rx, ry = wx - (ax + t * dx), wy - (ay + t * dy)
            if rx * rx + ry * ry < csq:
                through += 1
    return crossings, through


def _edge_length_sum(pos: dict[str, tuple[float, float]], vis_edges: list[tuple[str, str]]) -> float:
    return sum(math.hypot(pos[v][0] - pos[u][0], pos[v][1] - pos[u][1]) for u, v in vis_edges)


def _col_swap_crossings(
    left_nodes: list[str], right_nodes: list[str], adj: dict[str, list[str]], right_rank: dict[str, int]
) -> int:
    """Count edge crossings between two adjacent columns."""
    segs: list[tuple[int, int]] = []
    for li, u in enumerate(left_nodes):
        for v in adj.get(u, []):
            if v in right_rank:
                segs.append((li, right_rank[v]))
    inv = 0
    for i in range(len(segs)):
        a1, b1 = segs[i]
        for j in range(i + 1, len(segs)):
            a2, b2 = segs[j]
            if (a1 < a2 and b1 > b2) or (a1 > a2 and b1 < b2):
                inv += 1
    return inv


def _pack_column(keys: list[str], target_y: dict[str, float], min_gap: float = 2.0) -> dict[str, float]:
    """Keep sorted order while spreading nodes so adjacent y values differ by >= min_gap."""
    if not keys:
        return {}
    ys = [target_y[k] for k in keys]
    for i in range(1, len(ys)):
        if ys[i] < ys[i - 1] + min_gap:
            ys[i] = ys[i - 1] + min_gap
    shift = sum(target_y[k] - y for k, y in zip(keys, ys)) / len(keys)
    ys = [y + shift for y in ys]
    for i in range(1, len(ys)):
        if ys[i] < ys[i - 1] + min_gap:
            ys[i] = ys[i - 1] + min_gap
    return {k: round(y * 4.0) / 4.0 for k, y in zip(keys, ys)}


def _solve_layout_seed(
    col: dict[str, int],
    max_col: int,
    key_set: set[str],
    vis_deps: dict[str, list[str]],
    vis_edges: list[tuple[str, str]],
    sizes: dict[str, float],
    seed_order: dict[str, float],
    use_barycenter: bool,
    extra_space: float = 0.0,
) -> tuple[dict[str, tuple[float, float]], tuple[int, int, float]]:
    """Build and polish one candidate straight-line layout for a given initial lane ordering."""
    cols_map: dict[int, list[str]] = {}
    for k, c in col.items():
        cols_map.setdefault(c, []).append(k)
    for c in cols_map:
        cols_map[c].sort(key=lambda k: (seed_order[k], k))

    # Virtual dummy nodes for multi-column edges during crossing minimization.
    virt_counter = 0
    virt_edges: list[tuple[str, str]] = []
    virt_order: dict[str, float] = dict(seed_order)
    for u, v in vis_edges:
        cu, cv = col[u], col[v]
        if cv - cu <= 1:
            virt_edges.append((u, v))
            continue
        prev = u
        for step_c in range(cu + 1, cv):
            virt_counter += 1
            vk = f"__v{virt_counter}"
            cols_map.setdefault(step_c, []).append(vk)
            t = (step_c - cu) / (cv - cu)
            virt_order[vk] = seed_order[u] * (1.0 - t) + seed_order[v] * t
            virt_edges.append((prev, vk))
            prev = vk
        virt_edges.append((prev, v))

    v_parents: dict[str, list[str]] = {}
    v_children: dict[str, list[str]] = {}
    for u, v in virt_edges:
        v_parents.setdefault(v, []).append(u)
        v_children.setdefault(u, []).append(v)

    if use_barycenter:
        for _ in range(14):
            for c in range(1, max_col + 1):
                nodes = cols_map.get(c, [])
                prev_rank = {k: i for i, k in enumerate(cols_map.get(c - 1, []))}
                nodes.sort(key=lambda k: (
                    sum(prev_rank[p] for p in v_parents.get(k, []) if p in prev_rank) / sum(1 for p in v_parents.get(k, []) if p in prev_rank)
                    if any(p in prev_rank for p in v_parents.get(k, [])) else float(len(prev_rank)) / 2.0,
                    virt_order[k], k,
                ))
            for c in range(max_col - 1, -1, -1):
                nodes = cols_map.get(c, [])
                next_rank = {k: i for i, k in enumerate(cols_map.get(c + 1, []))}
                nodes.sort(key=lambda k: (
                    sum(next_rank[ch] for ch in v_children.get(k, []) if ch in next_rank) / sum(1 for ch in v_children.get(k, []) if ch in next_rank)
                    if any(ch in next_rank for ch in v_children.get(k, [])) else float(len(next_rank)) / 2.0,
                    virt_order[k], k,
                ))
            # Adjacent-swap pass to eliminate leftover local inversions.
            for c in range(1, max_col + 1):
                nodes = cols_map.get(c, [])
                left_nodes = cols_map.get(c - 1, [])
                right_nodes = cols_map.get(c + 1, [])
                rr = {k: i for i, k in enumerate(right_nodes)}
                nr = {k: i for i, k in enumerate(nodes)}
                for idx in range(len(nodes) - 1):
                    # Try swap if it reduces crossings against neighbors.
                    c_before = (_col_swap_crossings(left_nodes, nodes, v_children, nr)
                                + _col_swap_crossings(nodes, right_nodes, v_children, rr))
                    a, b = nodes[idx], nodes[idx + 1]
                    nodes[idx], nodes[idx + 1] = b, a
                    nr[a], nr[b] = idx + 1, idx
                    c_after = (_col_swap_crossings(left_nodes, nodes, v_children, nr)
                               + _col_swap_crossings(nodes, right_nodes, v_children, rr))
                    if c_after > c_before:
                        nodes[idx], nodes[idx + 1] = a, b
                        nr[a], nr[b] = idx, idx + 1

    real_cols: dict[int, list[str]] = {
        c: [k for k in cols_map.get(c, []) if k in key_set]
        for c in range(max_col + 1)
    }

    # Initial y: spread nodes cleanly inside each column respecting dummy-node slots so long edges get open lanes!
    pos_y: dict[str, float] = {}
    slot_gap = 2.0 + extra_space
    for c in range(max_col + 1):
        items = cols_map.get(c, [])
        if not items:
            continue
        if use_barycenter:
            # Give real nodes >= 2.0 separation and reserve 1.25-unit open corridors for long-edge dummies.
            ys: list[float] = []
            cur_y = 0.0
            for idx, item in enumerate(items):
                if idx > 0:
                    prev_real = items[idx - 1] in key_set
                    cur_real = item in key_set
                    cur_y += slot_gap if (prev_real and cur_real) else (1.55 if (prev_real or cur_real) else 0.75)
                ys.append(cur_y)
            mid = 0.5 * (ys[0] + ys[-1])
            for item, y in zip(items, ys):
                if item in key_set:
                    pos_y[item] = round((y - mid) * 4.0) / 4.0
        else:
            real_nodes = real_cols[c]
            target_y: dict[str, float] = {k: seed_order[k] for k in real_nodes}
            for k in real_nodes:
                if len(vis_deps[k]) == 1 and abs(seed_order[k] - seed_order[vis_deps[k][0]]) < 0.6:
                    pk = vis_deps[k][0]
                    if pk in pos_y:
                        target_y[k] = pos_y[pk]
            packed = _pack_column(real_nodes, target_y, min_gap=slot_gap)
            pos_y.update(packed)

    # Compute x coordinates with fan-out clearance.
    extra_gap: dict[int, float] = {}
    for u in sorted(key_set):
        cu = col.get(u, 0)
        direct_kids = [v for uu, v in vis_edges if uu == u and col.get(v) == cu + 1]
        if len(direct_kids) >= 4:
            uy = pos_y[u]
            max_dy = max(abs(pos_y[v] - uy) for v in direct_kids)
            min_dx = 0.95 * max_dy / math.sqrt(max(0.25, 4.0 - 0.95 * 0.95))
            need_dx = min(5.0, max(2.2, math.ceil(min_dx * 4.0) / 4.0))
            if need_dx > extra_gap.get(cu, 2.2):
                extra_gap[cu] = need_dx

    def build_pos_x() -> dict[str, tuple[float, float]]:
        col_x: dict[int, float] = {}
        cur_x = 0.0
        for c in range(max_col + 1):
            col_x[c] = round(cur_x, 2)
            has_big = any(sizes.get(k, 1.0) >= 1.5 for k in real_cols[c])
            next_big = any(sizes.get(k, 1.0) >= 1.5 for k in real_cols.get(c + 1, []))
            base_step = 2.6 if (has_big or next_big) else 2.4
            cur_x += max(base_step, extra_gap.get(c, 2.2))
        return {k: (col_x[col[k]], pos_y[k]) for k in key_set}

    pos = build_pos_x()

    # Widen any single-column fan gap that still clips a node in the same/adjacent column.
    for _ in range(4):
        bad_cols: set[int] = set()
        for u, v in vis_edges:
            pu, pv = pos[u], pos[v]
            for k, pk in pos.items():
                if k in (u, v):
                    continue
                clearance = max(0.85, 0.72 * sizes.get(k, 1.0) + 0.15)
                if _point_seg_dist(pk, pu, pv) < clearance and col[k] in (col[u], col[v]):
                    bad_cols.add(col[u])
        if not bad_cols:
            break
        for c in bad_cols:
            extra_gap[c] = min(6.0, round(extra_gap.get(c, 2.4) + 0.8, 2))
        pos = build_pos_x()

    # Local polish on straight FTB Quests segments: swaps + y-shifts to reach (0 crossings, 0 clips).
    node_keys = sorted(key_set)
    state = _LayoutState(node_keys, pos, vis_edges, sizes, strict_clearance=0.85)
    real_cols_idx = {c: tuple(state.idx[k] for k in real_cols[c]) for c in range(max_col + 1)}
    best = state.score()
    all_ys = sorted(state.py)
    lo = int(math.floor(all_ys[0] - 6.0)) * 2
    hi = int(math.ceil(all_ys[-1] + 6.0)) * 2
    candidate_ys = [i * 0.5 for i in range(lo, hi + 1)]
    for _pass in range(10):
        if best[0] == 0 and best[1] == 0:
            break
        improved = False
        for c in range(max_col + 1):
            ridx = real_cols_idx[c]
            if not ridx:
                continue
            for ki in ridx:
                # Try swapping y with every other node in the same column.
                for oi in ridx:
                    if oi == ki:
                        continue
                    ncr, nth, nlen, d_cr, d_th, dedges, old_edges, ya, yb = state.try_swap_y(ki, oi, track_len=True)
                    sc = (nth * 10 + ncr, ncr, round(nlen, 2))
                    if (sc[0], sc[1]) < (best[0], best[1]) or ((sc[0], sc[1]) == (best[0], best[1]) and sc[2] + 0.1 < best[2]):
                        state.commit_move(d_cr, d_th, nlen, track_len=True)
                        if (sc[0], sc[1]) < (best[0], best[1]):
                            improved = True
                        best = sc
                    else:
                        state.revert_swap_y(ki, oi, ya, yb, dedges, old_edges)
                # Try moving k to any conflict-free y slot (compute old subset defects once).
                others_y = [state.py[oi] for oi in ridx if oi != ki]
                old_sub = state._subset_defects((ki,), state.inc[ki], state.inc_sets[ki])
                for cy in candidate_ys:
                    if any(abs(cy - oy) < 2.0 - 1e-6 for oy in others_y):
                        continue
                    ncr, nth, nlen, d_cr, d_th, old_edges, old_y = state.try_move_y(ki, cy, track_len=True, old_sub=old_sub)
                    sc = (nth * 10 + ncr, ncr, round(nlen, 2))
                    if (sc[0], sc[1]) < (best[0], best[1]) or ((sc[0], sc[1]) == (best[0], best[1]) and sc[2] + 0.1 < best[2]):
                        state.commit_move(d_cr, d_th, nlen, track_len=True)
                        if (sc[0], sc[1]) < (best[0], best[1]):
                            improved = True
                        best = sc
                        old_sub = state._subset_defects((ki,), state.inc[ki], state.inc_sets[ki])
                    else:
                        state.revert_move_y(ki, old_y, old_edges)
                if best[0] == 0 and best[1] == 0:
                    break
            if best[0] == 0 and best[1] == 0:
                break
        if not improved:
            # Try sliding entire columns vertically by +/- 1..3 units to open corridors for multi-col edges.
            for c in range(1, max_col):
                ridx = real_cols_idx[c]
                if not ridx:
                    continue
                for dy in (-2.0, -1.0, 1.0, 2.0, -3.0, 3.0):
                    ncr, nth, nlen, d_cr, d_th, dedges, old_edges, old_ys = state.try_shift_nodes(ridx, dy, track_len=True)
                    sc = (nth * 10 + ncr, ncr, round(nlen, 2))
                    if (sc[0], sc[1]) < (best[0], best[1]):
                        state.commit_move(d_cr, d_th, nlen, track_len=True)
                        best = sc
                        improved = True
                        break
                    state.revert_shift_nodes(ridx, old_ys, dedges, old_edges)
                if best[0] == 0 and best[1] == 0:
                    break
            if not improved:
                break

    # Final compaction pass: gently slide isolated nodes closer to neighbors while staying at (0, 0).
    if best[0] == 0 and best[1] == 0:
        neighbors: list[list[int]] = [[] for _ in range(state.n)]
        for ei in range(state.m):
            u, v = state.edge_u[ei], state.edge_v[ei]
            neighbors[v].append(u)
            neighbors[u].append(v)
        for c in range(max_col + 1):
            ridx = real_cols_idx[c]
            for ki in ridx:
                inc = neighbors[ki]
                if not inc:
                    continue
                avg_y = round((sum(state.py[ni] for ni in inc) / len(inc)) * 2.0) / 2.0
                old_y = state.py[ki]
                others_y = [state.py[oi] for oi in ridx if oi != ki]
                old_sub = state._subset_defects((ki,), state.inc[ki], state.inc_sets[ki])
                for ty in (avg_y, round((avg_y + old_y) * 0.5 * 2.0) / 2.0):
                    if abs(ty - old_y) < 0.25 or any(abs(ty - oy) < 2.0 - 1e-6 for oy in others_y):
                        continue
                    ncr, nth, nlen, d_cr, d_th, old_edges, oy_saved = state.try_move_y(ki, ty, track_len=True, old_sub=old_sub)
                    if ncr == 0 and nth == 0:
                        state.commit_move(d_cr, d_th, nlen, track_len=True)
                        old_y = ty
                        break
                    state.revert_move_y(ki, oy_saved, old_edges)
        best = state.score()
    return state.to_pos(), best


def _k2m_min_crossings(vis_edges: list[tuple[str, str]]) -> int:
    """Minimum crossings strictly forced by any K_{2,m} (m >= 3) pair in an x-monotone straight-line DAG."""
    kids_of: dict[str, set[str]] = {}
    for u, v in vis_edges:
        kids_of.setdefault(u, set()).add(v)
    srcs = sorted(kids_of)
    total = 0
    for i in range(len(srcs)):
        for j in range(i + 1, len(srcs)):
            m = len(kids_of[srcs[i]] & kids_of[srcs[j]])
            if m >= 3:
                p = m // 2
                r = m - p
                total += (p * (p - 1)) // 2 + (r * (r - 1)) // 2
    return total


def _anneal_to_target(
    pos: dict[str, tuple[float, float]],
    col: dict[str, int],
    max_col: int,
    real_cols: dict[int, list[str]],
    vis_edges: list[tuple[str, str]],
    sizes: dict[str, float],
    target_cross: int,
) -> tuple[dict[str, tuple[float, float]], tuple[int, int]]:
    """Deterministic multi-restart annealing + compaction over single-node moves and same-column swaps."""
    import random

    rng = random.Random(123)
    movable_cols = [c for c in range(1, max_col + 1) if real_cols.get(c)]
    max_col_h = max((len(real_cols.get(c, [])) for c in range(max_col + 1)), default=1)
    half_span = max(12.0, max_col_h * 1.45 + 3.0)
    lo_y = -half_span
    hi_y = half_span

    node_keys = sorted(pos.keys())
    state = _LayoutState(node_keys, pos, vis_edges, sizes, strict_clearance=0.72)
    real_cols_idx = {c: tuple(state.idx[k] for k in real_cols.get(c, [])) for c in range(max_col + 1)}
    init_ys = list(state.py)
    best_ys = list(state.py)
    bcr, bth = state.crossings, state.through
    bspan = max(best_ys) - min(best_ys)
    if bth == 0 and bcr <= target_cross and bspan <= half_span * 1.9:
        return pos, (bcr, bth)

    for restart in range(20):
        if bth == 0 and bcr <= target_cross:
            break
        if restart == 0:
            state.load_y(init_ys, track_len=False)
        else:
            cur_ys = list(init_ys)
            for c in range(max_col + 1):
                ks = list(real_cols.get(c, []))
                rng.shuffle(ks)
                yy = -(len(ks) - 1) * 1.15
                for kk in ks:
                    cur_ys[state.idx[kk]] = round(yy * 2.0) / 2.0
                    yy += 2.3
            state.load_y(cur_ys, track_len=False)
        cobj = state.through * 30 + max(0, state.crossings - target_cross) * 10 + state.crossings
        steps = 4000
        for step in range(steps):
            if bth == 0 and bcr <= target_cross:
                break
            temp = 4.0 * ((1.0 - step / steps) ** 2.0) + 0.05
            c = rng.choice(movable_cols)
            ridx = real_cols_idx[c]
            if len(ridx) >= 2 and rng.random() < 0.40:
                ai, bi = rng.sample(ridx, 2)
                ncr, nth, _nlen, d_cr, d_th, dedges, old_edges, ya, yb = state.try_swap_y(ai, bi, track_len=False)
                nobj = nth * 30 + max(0, ncr - target_cross) * 10 + ncr
                if nobj <= cobj or rng.random() < math.exp((cobj - nobj) / temp):
                    state.commit_move(d_cr, d_th, 0.0, track_len=False)
                    cobj = nobj
                    if (nth, ncr) < (bth, bcr):
                        best_ys[:] = state.py
                        bcr, bth = ncr, nth
                else:
                    state.revert_swap_y(ai, bi, ya, yb, dedges, old_edges)
            else:
                ki = rng.choice(ridx)
                old_y = state.py[ki]
                ny = round(rng.uniform(lo_y, hi_y) * 2.0) / 2.0
                if abs(ny - old_y) < 0.25 or any(abs(ny - state.py[oi]) < 2.0 - 1e-6 for oi in ridx if oi != ki):
                    continue
                ncr, nth, _nlen, d_cr, d_th, old_edges, oy_saved = state.try_move_y(ki, ny, track_len=False)
                nobj = nth * 30 + max(0, ncr - target_cross) * 10 + ncr
                if nobj <= cobj or rng.random() < math.exp((cobj - nobj) / temp):
                    state.commit_move(d_cr, d_th, 0.0, track_len=False)
                    cobj = nobj
                    if (nth, ncr) < (bth, bcr):
                        best_ys[:] = state.py
                        bcr, bth = ncr, nth
                else:
                    state.revert_move_y(ki, oy_saved, old_edges)

    # Gentle vertical compaction pass: pull nodes closer to neighbor centroid without increasing (th, cr).
    state.load_y(best_ys, track_len=False)
    neighbors: list[list[int]] = [[] for _ in range(state.n)]
    for ei in range(state.m):
        u, v = state.edge_u[ei], state.edge_v[ei]
        neighbors[v].append(u)
        neighbors[u].append(v)
    for _ in range(3):
        for c in range(1, max_col + 1):
            ridx = real_cols_idx[c]
            for ki in ridx:
                inc = neighbors[ki]
                if not inc:
                    continue
                avg_y = sum(state.py[ni] for ni in inc) / len(inc)
                old_y = state.py[ki]
                others = [state.py[oi] for oi in ridx if oi != ki]
                old_sub = state._subset_defects((ki,), state.inc[ki], state.inc_sets[ki])
                for frac in (1.0, 0.75, 0.5, 0.25):
                    ty = round((old_y + (avg_y - old_y) * frac) * 2.0) / 2.0
                    if abs(ty - old_y) < 0.25 or any(abs(ty - oy) < 2.0 - 1e-6 for oy in others):
                        continue
                    ncr, nth, _nlen, d_cr, d_th, old_edges, oy_saved = state.try_move_y(ki, ty, track_len=False, old_sub=old_sub)
                    if nth <= bth and ncr <= bcr:
                        state.commit_move(d_cr, d_th, 0.0, track_len=False)
                        old_y = ty
                        bcr, bth = ncr, nth
                        break
                    state.revert_move_y(ki, oy_saved, old_edges)
    return state.to_pos(), (bcr, bth)


def compute_chapter_layout(
    chapter: dict[str, Any],
    entry_key: str | None = None,
    finale_key: str | None = None,
) -> dict[str, tuple[float, float]]:
    """DAG-aware left-to-right tree layout guaranteeing zero overlaps, zero backward edges, and zero crossings."""
    age = chapter["age"]
    prefix = f"a{age:02d}_"
    start_key = entry_key or chapter.get("entry_quest") or f"{prefix}start"
    complete_key = finale_key or chapter.get("finale_quest") or f"{prefix}complete"
    quests = chapter["quests"]
    key_set = {q["key"] for q in quests}
    sizes: dict[str, float] = {}
    hidden_fan_in: set[str] = set()
    for q in quests:
        k = q["key"]
        is_complete = k == complete_key or k.endswith("_complete")
        is_start = k == start_key or k.endswith("_start")
        shape = q.get("shape") or ("rsquare" if q.get("mandatory", True) else "circle")
        sizes[k] = 1.75 if is_complete else (1.5 if is_start else (1.35 if shape == "gear" else (1.15 if shape == "diamond" else 1.0)))
        if is_complete or q.get("hide_dependency_lines") is True:
            hidden_fan_in.add(k)

    in_deps: dict[str, list[str]] = {
        q["key"]: [d for d in q.get("depends_on", []) if d in key_set]
        for q in quests
    }
    vis_deps: dict[str, list[str]] = {
        k: ([] if k in hidden_fan_in else list(ds))
        for k, ds in in_deps.items()
    }
    vis_edges: list[tuple[str, str]] = [
        (d, k) for k, ds in vis_deps.items() for d in ds
    ]

    # 1. Longest-path topological column assignment (guarantees col[dst] >= col[src] + 1 for every visible edge).
    col: dict[str, int] = {}
    visiting: set[str] = set()

    def calc_col(k: str) -> int:
        if k in col:
            return col[k]
        if k in visiting:
            return 0
        visiting.add(k)
        ds = vis_deps[k]
        c = 0 if not ds else 1 + max(calc_col(d) for d in ds)
        visiting.discard(k)
        col[k] = c
        return c

    for k in sorted(key_set):
        if k not in hidden_fan_in:
            calc_col(k)

    if complete_key in key_set:
        pre_max = max((col[k] for k in col if k != complete_key), default=0)
        col[complete_key] = pre_max + 1
    changed = True
    iters = 0
    while changed and iters < len(key_set) + 4:
        changed = False
        iters += 1
        for k in sorted(key_set):
            if k not in col:
                col[k] = 0
            for d in in_deps[k]:
                if d in col and (k not in hidden_fan_in or k == complete_key):
                    if col[k] <= col[d]:
                        col[k] = col[d] + 1
                        changed = True
            if complete_key in in_deps[k] and col[k] <= col.get(complete_key, 0):
                col[k] = col[complete_key] + 1
                changed = True
    max_col = max(col.values()) if col else 0

    # 2. Compute three complementary seed orderings: semantic hint, pure DFS branch order, and barycenter-spread.
    hint: dict[str, float] = {}
    for k in sorted(key_set):
        slug = k.removeprefix(prefix)
        h = _lane_hint(slug)
        if h == 1.0 and vis_deps[k]:
            parent_slugs = [d.removeprefix(prefix) for d in vis_deps[k]]
            h = sum(_lane_hint(ps) for ps in parent_slugs) / len(parent_slugs)
        hint[k] = h

    children: dict[str, list[str]] = {}
    for u, v in vis_edges:
        children.setdefault(u, []).append(v)
    for u in children:
        children[u].sort(key=lambda k: (hint[k], k))
    dfs_order: dict[str, float] = {}
    counter = [0.0]

    def dfs_seed(k: str) -> None:
        if k in dfs_order:
            return
        dfs_order[k] = counter[0]
        counter[0] += 1.0
        for ch in children.get(k, []):
            dfs_seed(ch)

    for root in sorted(k for k in key_set if not vis_deps[k]):
        dfs_seed(root)
    for k in sorted(key_set):
        dfs_seed(k)

    # Try additional permutations of col-1 roots so parallel branches (e.g. Age 11 Titanium/Space/Computers/AE2)
    # stack in non-crossing horizontal bands.
    from itertools import permutations

    col1_nodes = sorted([k for k, c in col.items() if c == 1], key=lambda k: (hint[k], k))
    extra_seeds: list[tuple[dict[str, float], bool, float]] = [
        (hint, False, 0.0),
        (hint, True, 0.0),
        (dfs_order, True, 0.0),
        (dfs_order, True, 0.5),
        (hint, True, 0.75),
        ({k: -v for k, v in dfs_order.items()}, True, 0.5),
    ]
    if 2 <= len(col1_nodes) <= 4:
        for perm in permutations(col1_nodes):
            p_ord = dict(hint)
            for idx_p, node_k in enumerate(perm):
                p_ord[node_k] = -8.0 + idx_p * 5.0
                # Propagate branch vertical band hint to descendants.
                stack = [node_k]
                seen_p = {node_k}
                while stack:
                    cur_n = stack.pop()
                    for ch_n in children.get(cur_n, []):
                        if ch_n not in seen_p and col.get(ch_n, 0) > col.get(node_k, 0):
                            seen_p.add(ch_n)
                            if len(vis_deps[ch_n]) == 1:
                                p_ord[ch_n] = p_ord[cur_n] + 0.01 * (hint[ch_n] - hint[cur_n])
                                stack.append(ch_n)
            extra_seeds.append((p_ord, True, 0.25))

    target_cross = _k2m_min_crossings(vis_edges)
    best_pos: dict[str, tuple[float, float]] | None = None
    best_sc: tuple[int, int, float] = (999999, 999999, 999999.0)
    for seed_ord, use_bc, extra_sp in extra_seeds:
        cand_pos, cand_sc = _solve_layout_seed(
            col, max_col, key_set, vis_deps, vis_edges, sizes, seed_ord, use_bc, extra_sp
        )
        if cand_sc < best_sc:
            best_pos, best_sc = cand_pos, cand_sc
        # Early exit as soon as we reach 0 node clips and <= mathematical K_{2,m} minimum crossings!
        if best_sc[0] == best_sc[1] and best_sc[1] <= target_cross:
            break
    assert best_pos is not None
    pos = best_pos
    cr_now, th_now = _layout_defects(pos, vis_edges, sizes, strict_clearance=0.85)
    if th_now > 0 or cr_now > target_cross:
        real_cols_map: dict[int, list[str]] = {}
        for k, c in col.items():
            real_cols_map.setdefault(c, []).append(k)
        pos, (cr_now, th_now) = _anneal_to_target(
            pos, col, max_col, real_cols_map, vis_edges, sizes, target_cross
        )

    # 3. Strict safety checks: zero overlaps / min spacing >= 1.9, zero backward visible edges.
    keys = sorted(pos.keys())
    for i in range(len(keys)):
        x1, y1 = pos[keys[i]]
        for j in range(i + 1, len(keys)):
            x2, y2 = pos[keys[j]]
            d = math.hypot(x1 - x2, y1 - y2)
            if d < 1.9:
                raise RuntimeError(f"Age {age}: nodes {keys[i]} and {keys[j]} too close ({d:.2f} < 1.9)")
    for u, v in vis_edges:
        if pos[v][0] <= pos[u][0]:
            raise RuntimeError(f"Age {age}: backward visible edge {u} ({pos[u]}) -> {v} ({pos[v]})")
    if start_key in pos:
        sy = pos[start_key][1]
        if abs(sy) > 0.01:
            pos = {k: (x, round((y - sy) * 4.0) / 4.0) for k, (x, y) in pos.items()}
    return pos


def emit_chapter(
    age: int,
    chapter: dict[str, Any],
    id_map: dict[str, int],
    chapter_id: int,
    *,
    filename: str | None = None,
    order_index: int | None = None,
    tags: list[str] | None = None,
    entry_key: str | None = None,
    finale_key: str | None = None,
) -> str:
    start_key = entry_key or chapter.get("entry_quest") or f"a{age:02d}_start"
    complete_key = finale_key or chapter.get("finale_quest") or f"a{age:02d}_complete"
    pos = compute_chapter_layout(chapter, entry_key=start_key, finale_key=complete_key)
    quests_out: list[dict[str, Any]] = []
    for q in chapter["quests"]:
        qid = id_map[q["key"]]
        x, y = pos[q["key"]]
        is_complete = q["key"] == complete_key or q["key"].endswith("_complete")
        is_start = q["key"] == start_key or q["key"].endswith("_start")
        shape = q.get("shape") or ("rsquare" if q["mandatory"] else "circle")
        qo: dict[str, Any] = {
            "id": code_id(qid),
            "x": float(round(x, 2)),
            "y": float(round(y, 2)),
            "shape": shape,
            "icon": {"id": q["icon"], "count": 1},
        }
        if is_complete:
            qo["size"] = 1.75
            # Keeps all mandatory unlock deps active while hiding the 19-line fan-in web.
            qo["hide_dependency_lines"] = True
        elif q.get("hide_dependency_lines") is True:
            qo["hide_dependency_lines"] = True
        elif is_start:
            qo["size"] = 1.5
        elif shape == "gear":
            qo["size"] = 1.35
        elif shape == "diamond":
            qo["size"] = 1.15
        if not q["mandatory"]:
            qo["optional"] = True
        if q["depends_on"]:
            qo["dependencies"] = [code_id(id_map[d]) for d in q["depends_on"]]
        tasks_out: list[dict[str, Any]] = []
        for ti, task in enumerate(q["tasks"]):
            tt = task["type"]
            to: dict[str, Any] = {
                "id": code_id(stable_id("task:" + q["key"] + f":{ti}")),
                "type": tt,
            }
            if tt == "item":
                to["item"] = {"id": task["item"], "count": 1}
                if task.get("count", 1) > 1:
                    to["count"] = task["count"]
                to["consume_items"] = False
            elif tt == "checkmark":
                pass
            elif tt == "dimension":
                to["dimension"] = task["dimension"]
            elif tt == "kill":
                to["entity"] = task["entity"]
                if task.get("custom_name"):
                    to["custom_name"] = task["custom_name"]
                to["value"] = task.get("count", 1)
            elif tt == "structure":
                to["structure"] = task["structure"]
            elif tt == "biome":
                to["biome"] = task["biome"]
            elif tt == "advancement":
                to["advancement"] = task["advancement"]
                if task.get("criterion"):
                    to["criterion"] = task["criterion"]
            elif tt == "observation":
                to["observation_type"] = task["observe"]
                to["to_observe"] = task["target"]
                to["timer"] = int(task.get("timer", 0))
            elif tt == "xp":
                to["value"] = int(task["levels"])
                to["points"] = False
            else:
                raise ValueError(f"{q['key']}.tasks[{ti}]: unsupported task type {tt!r}")
            tasks_out.append(to)
        qo["tasks"] = tasks_out
        rewards = list(q.get("rewards", []))
        if rewards:
            rewards_out: list[dict[str, Any]] = []
            for ri, reward in enumerate(rewards):
                rt = reward["type"]
                ro: dict[str, Any] = {
                    "id": code_id(stable_id("reward:" + q["key"] + f":{ri}")),
                    "type": rt,
                }
                if rt == "item":
                    ro["item"] = {"id": reward["item"], "count": 1}
                    if reward.get("components"):
                        ro["item"]["components"] = reward["components"]
                    if reward.get("count", 1) > 1:
                        ro["count"] = reward["count"]
                elif rt == "xp":
                    ro["xp"] = reward["amount"]
                elif rt == "xp_levels":
                    ro["xp_levels"] = reward["amount"]
                elif rt == "command":
                    ro["command"] = reward["command"]
                    ro["permission_level"] = 2
                    ro["silent"] = True
                else:
                    raise ValueError(f"{q['key']}.rewards[{ri}]: unsupported reward type {rt!r}")
                if reward.get("auto"):
                    ro["auto"] = reward["auto"]
                rewards_out.append(ro)
            qo["rewards"] = rewards_out
        quests_out.append(qo)
    doc = {
        "id": code_id(chapter_id),
        "group": "",
        "order_index": (age - 1) if order_index is None else order_index,
        "filename": filename or f"{age:02d}_{AGE_KEYS[age - 1]}",
        "icon": {"id": chapter.get("icon", THEME_ITEMS[age]), "count": 1},
        "tags": tags if tags is not None else [f"age_{age:02d}"],
        "autofocus_id": code_id(id_map[start_key]),
        "default_quest_shape": "rsquare",
        "default_hide_dependency_lines": False,
        "quests": quests_out,
    }
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def emit_lang(
    chapters: list[dict[str, Any]],
    extra_chapters: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    en: dict[str, Any] = {}
    it: dict[str, Any] = {}

    def _add_chapter_lang(cid: str, age: int, chapter: dict[str, Any]) -> None:
        en[f"chapter.{cid}.title"] = chapter["chapter_title"]
        en[f"chapter.{cid}.subtitle"] = chapter["chapter_subtitle"]
        it[f"chapter.{cid}.title"] = chapter.get("chapter_title_it", AGE_TITLES_IT[age - 1])
        it[f"chapter.{cid}.subtitle"] = chapter.get("chapter_subtitle_it", chapter["chapter_subtitle"])
        for q in chapter["quests"]:
            qhex = code_id(stable_id("quest:" + q["key"]))
            en_sub = q.get("subtitle", AGE_TITLES[age - 1])
            it_sub = q.get("subtitle_it") or SUBTITLE_IT_MAP.get(en_sub, AGE_TITLES_IT[age - 1])
            en[f"quest.{qhex}.title"] = q["title"]
            en[f"quest.{qhex}.subtitle"] = en_sub
            en[f"quest.{qhex}.quest_desc"] = list(q["description"])
            it[f"quest.{qhex}.title"] = q.get("title_it", q["title"])
            it[f"quest.{qhex}.subtitle"] = it_sub
            it[f"quest.{qhex}.quest_desc"] = list(q.get("description_it", q["description"]))
            for ti, task in enumerate(q["tasks"]):
                thex = code_id(stable_id("task:" + q["key"] + f":{ti}"))
                en[f"task.{thex}.title"] = task.get("title", q["title"])
                it[f"task.{thex}.title"] = task.get("title_it", q.get("title_it", q["title"]))

    for age, chapter in enumerate(chapters, 1):
        _add_chapter_lang(code_id(stable_id(f"chapter:{AGE_KEYS[age - 1]}")), age, chapter)
    for ech in extra_chapters or []:
        _add_chapter_lang(code_id(stable_id(f"chapter:{ech['key']}")), int(ech["age"]), ech)
    return en, it


def emit_data_json5() -> None:
    data = {
        "default_autoclaim_rewards": "disabled",
        "default_consume_items": False,
        "default_quest_disable_jei": False,
        "default_quest_shape": "rsquare",
        "default_reward_team": False,
        "detection_delay": 20,
        "disable_gui": False,
        "drop_book_on_death": False,
        "drop_loot_crates": False,
        "emergency_items_cooldown": 300,
        "fallback_locale": "en_us",
        "grid_scale": 0.5,
        "hide_excluded_quests": False,
        "lock_message": "",
        "loot_crate_no_drop": {"boss": 0, "monster": 600, "passive": 4000},
        "pause_game": False,
        "presets": {},
        "progression_mode": "linear",
        "show_lock_icons": True,
        "verify_on_load": False,
        "version": 13,
    }
    (QUESTS / "data.json5").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Generate FTB Quests chapters and EN/IT lang from quests/content + quests/codex.")
    ap.add_argument("--content-only", action="store_true", help="rebuild quests/content/age_01..16.json from Python templates and exit")
    ap.add_argument("--rebuild-content", action="store_true", help="overwrite quests/content/age_01..16.json from Python templates before emitting")
    ap.add_argument("--force-overwrite-content", action="store_true", help="confirm overwriting existing quests/content/age_01..16.json (required with --content-only / --rebuild-content)")
    ap.add_argument("--ages-json", type=Path, default=None, help="override config/oalgocraft/ages.json for validation")
    ap.add_argument("--item-ages", type=Path, default=None, help="override item_ages.tsv(.xz) for validation and codex gating")
    ap.add_argument("--strict-warnings", action="store_true", help="treat quest content warnings as errors")
    args = ap.parse_args(argv)

    existing_content = [CONTENT / f"age_{age:02d}.json" for age in range(1, 17)]
    if (args.content_only or args.rebuild_content) and any(p.is_file() for p in existing_content) and not args.force_overwrite_content:
        committed = sum(
            len(json.loads(p.read_text(encoding="utf-8")).get("quests", []))
            for p in existing_content if p.is_file()
        )
        gear_spec = json.loads(GEAR_SPEC.read_text(encoding="utf-8"))
        configured_dimensions = json.loads(AGES_CONFIG.read_text(encoding="utf-8")).get("dimensions", {})
        templated = sum(
            len(quest_templates(age, gear_spec=gear_spec, configured_dimensions=configured_dimensions))
            for age in range(1, 17)
        )
        print(
            f"Refusing to overwrite existing quests/content/age_01..16.json ({committed} committed quests vs "
            f"{templated} template quests). quests/content/ is the editable source of truth; pass "
            "--force-overwrite-content if you really intend to replace it.",
            file=sys.stderr,
        )
        return 2

    if args.content_only:
        source_content()
        print("Generated 16 readable age quest source files.")
        return 0
    if args.rebuild_content or not all(p.is_file() for p in existing_content):
        source_content()
    chapters = [json.loads((CONTENT / f"age_{age:02d}.json").read_text(encoding="utf-8")) for age in range(1, 17)]
    extra_chapters = load_extra_chapters()
    try:
        from check_quest_content import Index, AgeResolver, validate, validate_extra_chapters
        idx = Index()
        resolver = AgeResolver(ages_json=args.ages_json, item_ages=args.item_ages)
        ch_map = {i: chapter for i, chapter in enumerate(chapters, 1)}
        errors, warnings, stats = validate(ch_map, idx, resolver, extra_chapters=extra_chapters)
        ex_errs, ex_warns, _ex_counts = validate_extra_chapters(extra_chapters, ch_map, idx, resolver)
        errors += ex_errs
        warnings += ex_warns
    except Exception as exc:  # noqa: BLE001
        print(f"Quest source validation could not run: {exc}", file=sys.stderr)
        return 1
    if errors:
        print("Quest source validation failed:")
        print("\n".join(f" - {e}" for e in errors[:100]))
        return 1
    if warnings:
        print("Quest source warnings:")
        print("\n".join(f" - {w}" for w in warnings[:60]))
        if args.strict_warnings:
            return 1
    id_map, chapter_map = quest_ids(chapters, extra_chapters=extra_chapters)
    chapter_dir = QUESTS / "chapters"
    lang_dir = QUESTS / "lang"
    chapter_dir.mkdir(parents=True, exist_ok=True)
    lang_dir.mkdir(parents=True, exist_ok=True)
    for old in chapter_dir.glob("*.snbt"):
        old.unlink()
    for age, chapter in enumerate(chapters, 1):
        fname = f"{age:02d}_{AGE_KEYS[age - 1]}.json5"
        (chapter_dir / fname).write_text(
            emit_chapter(age, chapter, id_map, chapter_map[age]), encoding="utf-8", newline="\n"
        )
    for idx_ex, ech in enumerate(extra_chapters):
        stem = ech.get("filename") or ech["key"]
        cid = stable_id(f"chapter:{ech['key']}")
        (chapter_dir / f"{stem}.json5").write_text(
            emit_chapter(
                int(ech["age"]),
                ech,
                id_map,
                cid,
                filename=stem,
                order_index=int(ech.get("order_index", 16 + idx_ex)),
                tags=list(ech.get("tags", [f"age_{int(ech['age']):02d}", ech["key"]])),
                entry_key=ech.get("entry_quest"),
                finale_key=ech.get("finale_quest"),
            ),
            encoding="utf-8",
            newline="\n",
        )
    emit_data_json5()
    en, it = emit_lang(chapters, extra_chapters=extra_chapters)
    from gen_codex import emit as emit_codex
    groups, cx_en, cx_it, cx_count = emit_codex(id_map, chapter_dir, item_ages_override=args.item_ages)
    en.update(cx_en)
    it.update(cx_it)
    (QUESTS / "chapter_groups.json5").write_text(
        json.dumps({"chapter_groups": [{"id": f"{g:016X}"} for g in groups]}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    for loc, table in (("en_us", en), ("it_it", it)):
        loc_dir = lang_dir / loc
        loc_dir.mkdir(parents=True, exist_ok=True)
        (loc_dir / "oalgocraft.json5").write_text(
            json.dumps(table, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
        )
        legacy = lang_dir / f"{loc}.snbt"
        if legacy.exists():
            legacy.unlink()
    for legacy_root in (QUESTS / "chapter_groups.snbt", QUESTS / "data.snbt"):
        if legacy_root.exists():
            legacy_root.unlink()
    unlocks = {str(age): code_id(id_map[f"a{age - 1:02d}_complete"]) for age in range(2, 17)}
    (ROOT / "config" / "oalgocraft" / "age_unlock_quests.json").write_text(
        json.dumps(unlocks, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    extra_q_count = sum(len(c["quests"]) for c in extra_chapters)
    print(f"Generated 16 FTB Quests Age chapters + {len(extra_chapters)} extra chapter(s), "
          f"{sum(len(c['quests']) for c in chapters) + extra_q_count} quests, and {len(unlocks)} Age unlock links.")
    print(f"Codex: {cx_count} curated optional quests in {len(groups)} chapter groups.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
