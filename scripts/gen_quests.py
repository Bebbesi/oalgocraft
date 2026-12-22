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

# (item_id, en_label, it_label) — validated against check_quest_content.SIGNATURE_ITEMS.
SIGNATURE = {
    1: ("minecraft:flint", "flint", "la selce"),
    2: ("minecraft:stone", "hardened stone", "la pietra temprata"),
    3: ("minecraft:copper_ingot", "worked copper", "il rame lavorato"),
    4: ("mekanism:ingot_bronze", "bronze", "il bronzo"),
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
    4: "mekanism:ingot_bronze", 5: "oalgocraft:wrought_iron_ingot",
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
    2: ("minecraft:stonecutter", 1, "Set up a stonecutter", "Prepara un tagliapietre",
        "A stonecutter carves stone walls, pillars, and masonry with zero waste.",
        "Il tagliapietre scolpisce mura, pilastri e blocchi senza sprecare pietra."),
    3: ("minecraft:raw_copper", 8, "Survey raw copper veins", "Esplora vene di rame grezzo",
        "Deepen your shafts to bring back raw copper for tools and fittings.",
        "Scava più in profondità per raccogliere rame grezzo per utensili e raccordi."),
    4: ("bronze:tin_ingot", 4, "Smelt tin for bronze", "Fondi lo stagno per il bronzo",
        "Tin combines with copper to produce reliable bronze alloys.",
        "Lo stagno si lega al rame per forgiare una lega di bronzo resistente."),
    5: ("minecraft:iron_ingot", 8, "Refine wrought iron stock", "Raffina barre di ferro",
        "Steady iron reserves support deep mining, armor, and Aether expeditions.",
        "Scorte costanti di ferro sostengono miniere profonde, armature e spedizioni nell'Aether."),
    6: ("minecraft:ender_pearl", 4, "Gather ender pearls", "Raccogli perle di ender",
        "Ender pearls fuel teleports, crafting, and late-medieval exploration.",
        "Le perle di ender alimentano teletrasporti, crafting e spedizioni avanzate."),
    7: ("ars_nouveau:source_gem", 2, "Charge source gems", "Carica gemme della Fonte",
        "Source gems crystallize ambient magic and anchor Ars Nouveau stations.",
        "Le gemme della Fonte cristallizzano la magia e alimentano le stazioni di Ars Nouveau."),
    8: ("create:andesite_alloy", 8, "Cast andesite alloy", "Cola lega di andesite",
        "Andesite alloy is the backbone of Create shafts, gears, and factories.",
        "La lega di andesite è la base degli alberi, ingranaggi e fabbriche Create."),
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
    14: ("draconicevolution:awakened_draconium_ingot", 4, "Awaken draconium", "Risveglia il draconio",
         "Awakened draconium powers fusion tiers and stabilizes dimensional rifts.",
         "Il draconio risvegliato alimenta la fusione avanzata e stabilizza le fratture dimensionali."),
    15: ("cataclysm:cursium_ingot", 2, "Temper cursium", "Tempra il cursium",
         "Cursium endures the crushing battles of the Oblivion frontier.",
         "Il cursium resiste agli scontri più duri della frontiera dell'Oblio."),
    16: ("avaritia:crystal_matrix", 1, "Condense crystal matrix", "Condensa la matrice cristallina",
         "Crystal matrix patterns prepare your workshop for true infinity crafting.",
         "La matrice cristallina prepara l'officina alla forgiatura dell'infinito."),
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
        "field_kit": ("minecraft:lantern", 4, "Light the settlement", "Illumina l'insediamento", "minecraft:coal", 16),
        "sig_reward": ("minecraft:brick", 16),
        "research_reward": ("minecraft:glass", 12),
        "farm": ("farmersdelight:beef_stew", 4, "Simmer hearty stew", "Cucina stufato sostanzioso", "minecraft:golden_carrot", 4),
        "storage": ("minecraft:chest", 4, "Expand village chests", "Espandi i bauli del villaggio", "farmersdelight:cutting_board", 1),
        "automation": ("minecraft:smoker", 1, "Build a fast smoker", "Costruisci un affumicatore", "minecraft:charcoal", 16),
        "boss_icon": "minecraft:totem_of_undying",
        "boss_reward": ("minecraft:emerald", 12),
        "tool_reward": ("minecraft:cooked_porkchop", 4),
        "step_reward": ("minecraft:oak_planks", 16),
        "frontier_reward": ("minecraft:torch", 16),
    },
    3: {
        "start_icon": "minecraft:cut_copper",
        "field_kit": ("minecraft:spyglass", 1, "Craft a scout spyglass", "Crea un cannocchiale", "minecraft:emerald", 4),
        "sig_reward": ("minecraft:coal_block", 2),
        "research_reward": ("spelunkery:raw_magnetite", 4),
        "farm": ("minecraft:bread", 16, "Bake expedition loaves", "Inforna pagnotte da viaggio", "minecraft:cooked_beef", 8),
        "storage": ("supplementaries:sack", 2, "Sew traveling sacks", "Cuci sacchi da viaggio", "minecraft:leather", 8),
        "automation": ("ironfurnaces:copper_furnace", 1, "Upgrade to a copper furnace", "Passa alla fornace di rame", "minecraft:charcoal", 24),
        "boss_icon": "minecraft:prismarine_crystals",
        "boss_reward": ("minecraft:nautilus_shell", 2),
        "tool_reward": ("minecraft:copper_ingot", 4),
        "step_reward": ("minecraft:lapis_lazuli", 8),
        "frontier_reward": ("aquaculture:iron_fishing_rod", 1),
    },
    4: {
        "start_icon": "productivebees:sturdy_bee_cage",
        "field_kit": ("minecraft:honey_bottle", 4, "Stock honey remedies", "Prepara scorte di miele", "productivebees:honey_treat", 4),
        "sig_reward": ("mekanism:ingot_tin", 8),
        "research_reward": ("minecraft:book", 6),
        "farm": ("minecraft:pumpkin_pie", 4, "Bake guild feast pies", "Prepara torte della gilda", "minecraft:emerald", 6),
        "storage": ("minecraft:barrel", 4, "Build supply barrels", "Costruisci barili di scorte", "minecraft:honeycomb", 16),
        "automation": ("productivebees:centrifuge", 1, "Build a bee centrifuge", "Costruisci una centrifuga per api", "minecraft:glass_bottle", 16),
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
        "storage": ("waystones:waystone", 1, "Place a waystone", "Posiziona una pietra del ritorno", "waystones:return_scroll", 4),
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
        "field_kit": ("create:wrench", 1, "Carry an engineer's wrench", "Porta una chiave inglese", "create:builders_tea", 4),
        "sig_reward": ("create:andesite_casing", 4),
        "research_reward": ("create:brass_casing", 2),
        "farm": ("create:sweet_roll", 8, "Pack factory sweet rolls", "Prepara dolci da officina", "create:brass_ingot", 8),
        "storage": ("create:item_vault", 2, "Assemble item vaults", "Assembla depositi Create", "sophisticatedstorage:basic_tier_upgrade", 2),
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
        "frontier_reward": ("minecraft:echo_shard", 4),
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
        "automation": ("draconicevolution:wyvern_energy_core", 1, "Stabilize a wyvern core", "Stabilizza un nucleo di viverna", "draconicevolution:awakened_core", 1),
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
        "automation": ("cataclysm:mech_eye", 1, "Track ancient constructs", "Rintraccia costrutti antichi", "cataclysm:ignitium_block", 1),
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
    "eternal_starlight:starlight": "eternal_starlight:starlit_diamond",
    "bloxysstructures:adventure_realm": "minecraft:compass",
    "irons_spellbooks:pocket_dimension": "irons_spellbooks:arcane_essence",
    "ae2:spatial_storage": "ae2:sky_stone_block",
}
DIMENSION_NAMES = {
    "bloxysstructures:adventure_realm": ("the Adventure Realm", "il Regno dell'Avventura"),
    "undergarden:undergarden": ("the Undergarden", "l'Undergarden"),
    "irons_spellbooks:pocket_dimension": ("the Pocket Dimension", "la Dimensione Tascabile"),
    "ae2:spatial_storage": ("AE2 Spatial Storage", "Archivio Spaziale AE2"),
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
    7: ("arcane_trial", "Defeat the Wilden Boss", "Sconfiggi il Boss Wilden",
        "Magic", "research",
        {"type": "kill", "title": "Defeat a Wilden Boss",
         "title_it": "Sconfiggi il Boss Wilden", "entity": "ars_nouveau:wilden_boss", "count": 1},
        ("Combine spellcraft and steel against the apex hunter of Ars Nouveau.",
         "Unisci magia e acciaio contro il cacciatore supremo di Ars Nouveau.")),
    8: ("millstone", "Build a Create millstone", "Costruisci una macina Create",
        "Automation", "research",
        {"type": "item", "title": "Craft a Create millstone",
         "title_it": "Crea una macina Create", "item": "create:millstone"},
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
    3: ("minecraft:elder_guardian", "an Elder Guardian", "un Guardiano Anziano"),
    4: ("mowziesmobs:umvuthi", "Umvuthi, the Sunbird", "Umvuthi, l'Uccello del Sole"),
    5: ("mowziesmobs:frostmaw", "the Frostmaw", "il Frostmaw"),
    8: ("mowziesmobs:ferrous_wroughtnaut", "the Ferrous Wroughtnaut", "il Ferrous Wroughtnaut"),
    9: ("undergarden:forgotten_guardian", "the Forgotten Guardian", "il Guardiano Dimenticato"),
    10: ("minecraft:ender_dragon", "the Ender Dragon", "l'Ender Dragon"),
    11: ("minecraft:warden", "the Warden", "il Warden"),
    13: ("aether:valkyrie_queen", "the Valkyrie Queen", "la Regina Valchiria"),
    14: ("draconicevolution:draconic_guardian", "the Chaos Guardian", "il Guardiano del Caos"),
}
AGE_STEPS = {
    1: [("workbench", "Set up a workbench", "Allestisci un banco da lavoro", "minecraft:crafting_table", 1),
        ("flint", "Sift gravel for flint", "Setaccia la ghiaia", "minecraft:gravel", 16),
        ("logs", "Stockpile timber", "Accumula legname", "minecraft:oak_log", 32),
        ("hides", "Gather hides", "Raccogli pelli", "minecraft:leather", 8),
        ("bones", "Collect bones", "Raccogli ossa", "minecraft:bone", 8)],
    2: [("furnace", "Light a furnace", "Accendi una fornace", "minecraft:furnace", 1),
        ("bricks", "Lay stone foundations", "Posa fondamenta di pietra", "minecraft:stone_bricks", 32),
        ("barrel", "Store your supplies", "Conserva le provviste", "minecraft:barrel", 2),
        ("composter", "Start a compost heap", "Avvia un compostaggio", "minecraft:composter", 1),
        ("cooking_pot", "Cook a proper meal", "Cucina un pasto caldo", "farmersdelight:cooking_pot", 1)],
    3: [("copper_block", "Store copper in bulk", "Accumula blocchi di rame", "minecraft:copper_block", 2),
        ("lightning_rod", "Tame the lightning", "Doma il fulmine", "minecraft:lightning_rod", 1),
        ("spyglass", "Mark a survey point", "Costruisci una bussola da rilevamento", "minecraft:compass", 1),
        ("brush", "Dig up the past", "Riporta alla luce il passato", "minecraft:brush", 1),
        ("botany_pot", "Enrich farm soil", "Arricchisci il terreno", "farmersdelight:rich_soil", 4)],
    4: [("bronze_stock", "Stockpile bronze", "Accumula bronzo", "mekanism:ingot_bronze", 16),
        ("beehive", "Keep bees", "Alleva api", "minecraft:beehive", 1),
        ("honey", "Collect honeycombs", "Raccogli favi di miele", "minecraft:honeycomb", 8),
        ("bee_hive_upgrade", "Build an advanced hive", "Costruisci un alveare avanzato",
         "productivebees:advanced_oak_beehive", 1),
        ("lantern", "Light the trade road", "Illumina la via commerciale", "minecraft:lantern", 8)],
    5: [("iron_block", "Stockpile iron blocks", "Accumula blocchi di ferro", "minecraft:iron_block", 2),
        ("anvil", "Raise an anvil", "Costruisci un'incudine", "minecraft:anvil", 1),
        ("bucket", "Carry water and lava", "Trasporta acqua e lava", "minecraft:bucket", 2),
        ("shield", "Raise a shield", "Alza uno scudo", "minecraft:shield", 1),
        ("blast_furnace", "Build a blast furnace", "Costruisci un altoforno", "minecraft:blast_furnace", 1)],
    6: [("obsidian", "Quarry obsidian", "Estrai ossidiana", "minecraft:obsidian", 10),
        ("crossbow", "Arm a crossbowman", "Arma una balestra", "minecraft:crossbow", 1),
        ("blaze_rod", "Hunt blazes", "Caccia i blaze", "minecraft:blaze_rod", 4),
        ("nether_wart", "Harvest nether wart", "Raccogli verruche del Nether", "minecraft:nether_wart", 8),
        ("brewing_stand", "Brew your first potion", "Distilla la prima pozione", "minecraft:brewing_stand", 1)],
    7: [("enchanting_table", "Study enchantment", "Studia l'incantamento", "minecraft:enchanting_table", 1),
        ("spell_book", "Open a spell book", "Apri un libro degli incantesimi", "ars_nouveau:novice_spell_book", 1),
        ("imbuement", "Build an imbuement chamber", "Costruisci una camera d'infusione",
         "ars_nouveau:imbuement_chamber", 1),
        ("inscription", "Inscribe spells", "Iscrivi incantesimi", "irons_spellbooks:inscription_table", 1),
        ("bookshelves", "Fill a library", "Riempi una biblioteca", "minecraft:bookshelf", 15)],
    8: [("cogwheel", "Cut cogwheels", "Taglia ingranaggi", "create:cogwheel", 8),
        ("water_wheel", "Harness a water wheel", "Sfrutta una ruota idraulica", "create:water_wheel", 1),
        ("press", "Build a mechanical press", "Costruisci una pressa meccanica", "create:mechanical_press", 1),
        ("brass", "Alloy brass", "Crea l'ottone", "create:brass_ingot", 8),
        ("coke_brick", "Capture a blaze burner", "Cattura un bruciatore blaze", "create:blaze_burner", 1)],
    9: [("energy_cell", "Store energy", "Accumula energia", "powah:energy_cell_basic", 1),
        ("furnator", "Burn fuel for power", "Brucia combustibile per energia", "powah:furnator_basic", 1),
        ("rs_controller", "Wire a storage network", "Cabla una rete di archiviazione", "refinedstorage:controller", 1),
        ("redstone_block", "Stockpile redstone", "Accumula pietrarossa", "minecraft:redstone_block", 4),
        ("solar", "Catch the sun", "Cattura il sole", "powah:solar_panel_basic", 1)],
    10: [("osmium", "Mine osmium", "Estrai osmio", "mekanism:ingot_osmium", 16),
         ("infuser", "Build a metallurgic infuser", "Costruisci un infusore metallurgico", "mekanism:metallurgic_infuser", 1),
         ("steel_casing", "Make a steel casing", "Crea un involucro d'acciaio", "mekanism:steel_casing", 2),
         ("enrichment", "Enrich your ores", "Arricchisci i minerali", "mekanism:enrichment_chamber", 1),
         ("energy_cube", "Store energy in a cube", "Accumula energia in un cubo", "mekanism:basic_energy_cube", 1)],
    11: [("certus", "Grow certus quartz", "Coltiva quarzo certus", "ae2:certus_quartz_crystal", 16),
         ("me_controller", "Power an ME network", "Alimenta una rete ME", "ae2:controller", 1),
         ("me_drive", "Install an ME drive", "Installa un'unità ME", "ae2:drive", 1),
         ("turtle", "Program a turtle", "Programma una tartaruga", "computercraft:turtle_normal", 1),
         ("rocket", "Build a tier 1 rocket", "Costruisci un razzo di livello 1", "ad_astra:tier_1_rocket", 1)],
    12: [("desh", "Refine desh", "Raffina il desh", "ad_astra:desh_ingot", 8),
         ("rocket_2", "Build a tier 2 rocket", "Costruisci un razzo di livello 2", "ad_astra:tier_2_rocket", 1),
         ("ostrum", "Refine ostrum", "Raffina l'ostrum", "ad_astra:ostrum_ingot", 8),
         ("starlit", "Gather starlit diamonds", "Raccogli diamanti starlit", "eternal_starlight:starlit_diamond", 4),
         ("quantum", "Forge quantum alloy", "Forgia lega quantica", "advanced_ae:quantum_alloy", 2)],
    13: [("inferium", "Grow inferium essence", "Coltiva essenza di inferium", "mysticalagriculture:inferium_essence", 32),
         ("prosperity", "Harvest prosperity shards", "Raccogli frammenti di prosperità",
          "mysticalagriculture:prosperity_shard", 8),
         ("sacrificial_bowl", "Prepare a sacrificial bowl", "Prepara una ciotola sacrificale", "occultism:sacrificial_bowl", 1),
         ("spirit_gem", "Attune a spirit gem", "Sintonizza una gemma spirituale", "occultism:spirit_attuned_gem", 2),
         ("celestial_gold", "Stockpile celestial gold", "Accumula oro celeste", "oalgocraft:celestial_gold_ingot", 8)],
    14: [("draconium", "Smelt draconium", "Fondi il draconio", "draconicevolution:draconium_ingot", 16),
         ("draconium_core", "Forge a draconium core", "Forgia un nucleo di draconio", "draconicevolution:draconium_core", 2),
         ("fusion_core", "Build a fusion crafting core", "Costruisci un nucleo di fusione",
          "draconicevolution:crafting_core", 1),
         ("wyvern_core", "Forge a wyvern core", "Forgia un nucleo di viverna", "draconicevolution:wyvern_core", 1),
         ("dimensional_alloy", "Stockpile dimensional alloy", "Accumula lega dimensionale",
          "oalgocraft:dimensional_alloy_ingot", 8)],
    15: [("ancient_metal", "Recover ancient metal", "Recupera metallo antico", "cataclysm:ancient_metal_ingot", 4),
         ("witherite", "Forge witherite", "Forgia la witherite", "cataclysm:witherite_ingot", 4),
         ("ignitium", "Forge ignitium", "Forgia l'ignitium", "cataclysm:ignitium_ingot", 4),
         ("abyssal_stock", "Stockpile abyssal alloy", "Accumula lega abissale", "oalgocraft:abyssal_ingot", 8),
         ("dark_fabric", "Weave dark fabric", "Tessi stoffa oscura", "goety:dark_fabric", 4)],
    16: [("extreme_table", "Build an extreme crafting table", "Costruisci un tavolo da lavoro estremo",
          "avaritia:extreme_crafting_table", 1),
         ("crystal_matrix", "Forge crystal matrix ingots", "Forgia lingotti di matrice cristallina", "avaritia:crystal_matrix_ingot", 4),
         ("neutron_collector", "Collect neutrons", "Costruisci un collettore di neutroni", "avaritia:neutron_collector", 1),
         ("neutronium", "Compress neutronium", "Comprimi il neutronio", "avaritia:neutron_ingot", 4),
         ("infinity", "Forge an infinity ingot", "Forgia un lingotto dell'infinito", "avaritia:infinity_ingot", 1)],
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


def safe_item_reward(item: str, count: int, task_items: set[str], age: int) -> dict[str, Any]:
    """Guarantee a reward item never mirrors a task item of the same quest."""
    if item not in task_items:
        return {"type": "item", "item": item, "count": count}
    for fallback, fc in [
        ("minecraft:experience_bottle", min(32, 4 + age)),
        ("minecraft:emerald", min(16, 2 + age // 2)),
        ("minecraft:golden_carrot", 6),
        ("minecraft:cooked_beef", 8),
    ]:
        if fallback not in task_items:
            return {"type": "item", "item": fallback, "count": fc}
    return {"type": "xp", "amount": 25 + 15 * age}


def quest_templates(age: int) -> list[dict[str, Any]]:
    key = AGE_KEYS[age - 1]
    signature, mat_en, mat_it = SIGNATURE[age]
    theme_item = THEME_ITEMS[age]
    load = AGE_LOADOUT[age]
    prefix = next(
        (item.split(":", 1)[1].rsplit("_", 1)[0]
         for item, data in json.loads(GEAR_SPEC.read_text(encoding="utf-8")).items()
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
                final_rewards.append(safe_item_reward(r["item"], r.get("count", 1), task_items, age))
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

    start = q(
        "start", f"Enter the {age_en}", f"Entra nell'{age_it}",
        "Getting Started", True, [],
        {"type": "checkmark", "title": f"Begin the {age_en}", "title_it": f"Inizia l'{age_it}"},
        rewards=[{"type": "xp", "amount": 20 + 15 * age}],
        en_desc=[theme_en, f"Mark the {age_en} as your active frontier to unlock its quests."],
        it_desc=[theme_it, f"Conferma l'{age_it} come frontiera attiva per sbloccare le missioni."],
        icon=load["start_icon"],
        sub_en=f"Chapter Start · {age_en}",
        sub_it=f"Inizio Capitolo · {age_it}",
        shape="hexagon",
    )
    if age > 1:
        start["depends_on"] = [f"a{age - 1:02d}_complete"]

    quests = [
        start,
        q("field_kit", fk_en, fk_it, "Survival", True, ["start"],
          {"type": "item", "title": f"Prepare {fk_en.lower()}", "title_it": fk_it, "item": fk_item, "count": fk_cnt},
          rewards=[{"type": "item", "item": fk_rew, "count": fk_rew_cnt}, {"type": "xp", "amount": 20 + 10 * age}],
          en_desc=[f"Every expedition in the {age_en} starts with reliable field gear.",
                   "Keep these supplies ready before heading underground or into new biomes."],
          it_desc=[f"Ogni spedizione nell'{age_it} inizia con attrezzatura da campo affidabile.",
                   "Tieni pronte queste scorte prima di scendere in miniera o esplorare."],
          sub_en=f"Field Prep · {age_en}", sub_it=f"Preparazione · {age_it}"),
        q("signature_material", f"Secure {mat_en}", f"Ottieni {mat_it}", "Mining", True, ["field_kit"],
          {"type": "item", "title": f"Gather 4x {mat_en}", "title_it": f"Raccogli 4x {mat_it}", "item": signature, "count": 4},
          rewards=[{"type": "item", "item": load["sig_reward"][0], "count": load["sig_reward"][1]},
                   {"type": "xp", "amount": 30 + 15 * age}],
          en_desc=[f"{mat_en.capitalize()} is the defining material of the {age_en}.",
                   "You need a steady supply to forge this tier's tools, weapons, and armor."],
          it_desc=[f"Materiale simbolo dell'{age_it}: {mat_it}.",
                   "Ti servirà in quantità costante per forgiare utensili, armi e armature."],
          sub_en=f"Key Material · {age_en}", sub_it=f"Materiale Chiave · {age_it}"),
        q("pickaxe", f"{m_en} Pickaxe", f"Piccone {m_it}", "Mining", True, ["signature_material"],
          {"type": "item", "title": f"Craft the {m_en} pickaxe", "title_it": f"Forgia il Piccone {m_it}", "item": gear("pickaxe")},
          rewards=[{"type": "xp", "amount": 25 + 12 * age}],
          en_desc=[f"Forge the {m_en} pickaxe to crack tougher ores and speed up mining.",
                   "Stronger mining tiers unlock essential resources for later branches."],
          it_desc=[f"Forgia il Piccone {m_it} per rompere minerali più duri e scavare più veloce.",
                   "Un grado superiore apre l'accesso alle risorse dei rami successivi."],
          sub_en=f"Tools · {age_en}", sub_it=f"Utensili · {age_it}"),
        q("axe", f"{m_en} Axe", f"Ascia {mf_it}", "Crafting", True, ["signature_material"],
          {"type": "item", "title": f"Craft the {m_en} axe", "title_it": f"Forgia l'Ascia {mf_it}", "item": gear("axe")},
          rewards=[{"type": "item", "item": t_rew, "count": t_rew_cnt}, {"type": "xp", "amount": 20 + 10 * age}],
          en_desc=[f"The {m_en} axe harvests timber quickly and doubles as a heavy cleaver.",
                   "This node opens the armor crafting chain and storage upgrades."],
          it_desc=[f"L'Ascia {mf_it} abbatte il legname rapidamente e colpisce duro in mischia.",
                   "Questo nodo sblocca il ramo dell'armatura e il potenziamento dei depositi."],
          sub_en=f"Tools · {age_en}", sub_it=f"Utensili · {age_it}"),
        q("shovel", f"{m_en} Shovel", f"Pala {mf_it}", "Crafting", True, ["signature_material"],
          {"type": "item", "title": f"Craft the {m_en} shovel", "title_it": f"Forgia la Pala {mf_it}", "item": gear("shovel")},
          rewards=[{"type": "xp", "amount": 18 + 10 * age}],
          en_desc=[f"Use the {m_en} shovel to clear earth, gravel, and sand when expanding your base.",
                   "Fast terrain clearing saves time during quarry and build projects."],
          it_desc=[f"Usa la Pala {mf_it} per rimuovere terra, ghiaia e sabbia mentre espandi la base.",
                   "Spianare rapidamente il terreno velocizza cave e costruzioni."],
          sub_en=f"Tools · {age_en}", sub_it=f"Utensili · {age_it}"),
        q("hoe", f"{m_en} Hoe", f"Zappa {mf_it}", "Farming", True, ["field_kit"],
          {"type": "item", "title": f"Craft the {m_en} hoe", "title_it": f"Forgia la Zappa {mf_it}", "item": gear("hoe")},
          rewards=[{"type": "xp", "amount": 18 + 10 * age}],
          en_desc=[f"Till productive farmland and clear leaves with the {m_en} hoe.",
                   "Reliable harvests keep your food diversity high throughout the Age."],
          it_desc=[f"Ara campi fertili e ripulisci le chiome con la Zappa {mf_it}.",
                   "Un buon raccolto mantiene alta la varietà alimentare per tutta l'Età."],
          sub_en=f"Farming · {age_en}", sub_it=f"Agricoltura · {age_it}"),
        q("sword", f"{m_en} Sword", f"Spada {mf_it}", "Weapons and Armor", True, ["pickaxe"],
          {"type": "item", "title": f"Craft the {m_en} sword", "title_it": f"Forgia la Spada {mf_it}", "item": gear("sword")},
          rewards=[{"type": "xp", "amount": 30 + 15 * age}],
          en_desc=[f"A sharp {m_en} blade is essential before facing this Age's guardian.",
                   "Pair it with armor and food before venturing into hostile territory."],
          it_desc=[f"Una lama {mf_it} affilata è indispensabile contro il guardiano dell'Età.",
                   "Abbinala a un'armatura completa e provviste prima di uscire."],
          sub_en=f"Combat · {age_en}", sub_it=f"Combattimento · {age_it}"),
        q("spear", f"{m_en} Spear", f"Lancia {mf_it}", "Weapons and Armor", False, ["sword"],
          {"type": "item", "title": f"Craft the {m_en} spear", "title_it": f"Forgia la Lancia {mf_it}", "item": gear("spear")},
          rewards=[{"type": "xp", "amount": 25 + 12 * age}],
          en_desc=[f"The {m_en} spear trades sweeping cuts for safer reach against charging foes.",
                   "Ideal for holding narrow dungeon corridors and mounted duels."],
          it_desc=[f"La Lancia {mf_it} offre portata superiore per tenere a distanza i nemici.",
                   "Ideale nei corridoi stretti dei dungeon e negli scontri veloci."],
          sub_en=f"Optional Weapon · {age_en}", sub_it=f"Arma Facoltativa · {age_it}"),
        q("helmet", f"{m_en} Helmet", f"Elmo {m_it}", "Weapons and Armor", True, ["axe"],
          {"type": "item", "title": f"Craft the {m_en} helmet", "title_it": f"Forgia l'Elmo {m_it}", "item": gear("helmet")},
          rewards=[{"type": "xp", "amount": 20 + 10 * age}],
          en_desc=[f"Start the {m_en} armor set by shielding your head against ambush hits.",
                   "Completing the full set dramatically improves boss survivability."],
          it_desc=[f"Inizia il set d'armatura {m_it} proteggendo la testa dagli agguati.",
                   "Completare il set aumenta drasticamente la resistenza contro i boss."],
          sub_en=f"Armor 1/4 · {age_en}", sub_it=f"Armatura 1/4 · {age_it}"),
        q("chestplate", f"{m_en} Chestplate", f"Corazza {mf_it}", "Weapons and Armor", True, ["helmet"],
          {"type": "item", "title": f"Craft the {m_en} chestplate", "title_it": f"Forgia la Corazza {mf_it}", "item": gear("chestplate")},
          rewards=[{"type": "xp", "amount": 30 + 15 * age}],
          en_desc=[f"The {m_en} chestplate supplies the bulk of your armor rating.",
                   "Enchant it early if you plan to explore dangerous structures."],
          it_desc=[f"La Corazza {mf_it} garantisce la parte principale della tua difesa.",
                   "Valuta di incantarla presto prima di entrare in strutture pericolose."],
          sub_en=f"Armor 2/4 · {age_en}", sub_it=f"Armatura 2/4 · {age_it}"),
        q("leggings", f"{m_en} Leggings", f"Gambali {m_it}", "Weapons and Armor", True, ["chestplate"],
          {"type": "item", "title": f"Craft the {m_en} leggings", "title_it": f"Forgia i Gambali {m_it}", "item": gear("leggings")},
          rewards=[{"type": "xp", "amount": 25 + 12 * age}],
          en_desc=[f"Reinforce your stance with {m_en} leggings before the final push.",
                   "Three-quarters of the armor set is now ready for heavy combat."],
          it_desc=[f"Rinforza la tua difesa con i Gambali {m_it} prima dello scontro.",
                   "Tre quarti del set d'armatura sono ora pronti per il combattimento."],
          sub_en=f"Armor 3/4 · {age_en}", sub_it=f"Armatura 3/4 · {age_it}"),
        q("boots", f"{m_en} Boots", f"Stivali {m_it}", "Weapons and Armor", True, ["leggings"],
          {"type": "item", "title": f"Craft the {m_en} boots", "title_it": f"Forgia gli Stivali {m_it}", "item": gear("boots")},
          rewards=[{"type": "xp", "amount": 25 + 12 * age}],
          en_desc=[f"Complete the {m_en} armor set and prepare to challenge the Age boss.",
                   "Together with your sword, this unlocks the chapter's trial of strength."],
          it_desc=[f"Completa il set d'armatura {m_it} e preparati a sfidare il boss dell'Età.",
                   "Insieme alla spada, apre la prova di forza conclusiva del capitolo."],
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
          en_desc=[f"Stock proper {age_en} rations to sustain exploration and combat healing.",
                   "Varied diets grant stronger buffs through Nourished."],
          it_desc=[f"Prepara provviste adatte all'{age_it} per sostenere esplorazioni e battaglie.",
                   "Una dieta varia offre bonus migliori tramite Nourished."],
          sub_en=f"Optional Supplies · {age_en}", sub_it=f"Scorte Facoltative · {age_it}"),
        q("storage", st_en, st_it, "Storage", False, ["axe"],
          {"type": "item", "title": st_en, "title_it": st_it, "item": st_item, "count": st_cnt},
          rewards=[{"type": "item", "item": st_rew, "count": st_rew_cnt}, {"type": "xp", "amount": 20 + 10 * age}],
          en_desc=[f"Upgrade your workshop logistics with {age_en} storage solutions.",
                   "Organized chests and networks save hours of sorting late-game loot."],
          it_desc=[f"Migliora la logistica dell'officina con soluzioni di stoccaggio dell'{age_it}.",
                   "Un magazzino ordinato risparmia ore nella gestione del bottino."],
          sub_en=f"Optional Logistics · {age_en}", sub_it=f"Logistica Facoltativa · {age_it}"),
        q("automation", au_en, au_it, "Automation", False, ["research"],
          {"type": "item", "title": au_en, "title_it": au_it, "item": au_item, "count": au_cnt},
          rewards=[{"type": "item", "item": au_rew, "count": au_rew_cnt}, {"type": "xp", "amount": 30 + 15 * age}],
          en_desc=[f"Set up repeatable {age_en} production to cut manual grinding.",
                   "Each Age rewards players who automate common crafting bottlenecks."],
          it_desc=[f"Imposta produzione ripetibile nell'{age_it} per ridurre il lavoro manuale.",
                   "Ogni Età premia chi automatizza i colli di bottiglia più frequenti."],
          sub_en=f"Optional Automation · {age_en}", sub_it=f"Automazione Facoltativa · {age_it}"),
    ]

    if dim:
        d_en, d_it = MAIN_DIM_NAMES[age]
        quests.append(q(
            "frontier", f"Enter {d_en}", f"Entra ne {d_it}" if d_it.startswith("l'") else f"Esplora {d_it}",
            "Exploration", False, ["sword", "research"],
            {"type": "dimension", "title": f"Travel to {d_en}", "title_it": f"Raggiungi {d_it}", "dimension": dim},
            rewards=[{"type": "item", "item": fr_rew, "count": fr_rew_cnt}, {"type": "xp", "amount": 50 + 20 * age}],
            en_desc=[f"Cross into {d_en} once your gear is ready for tougher encounters.",
                     f"Scout resources and landmarks unique to this {age_en} dimension."],
            it_desc=[f"Attraversa il portale verso {d_it} quando il tuo equipaggiamento è pronto.",
                     f"Scopri risorse e strutture uniche di questa dimensione dell'{age_it}."],
            icon=DIMENSION_ICONS.get(dim, "minecraft:compass"),
            sub_en=f"Dimension · {age_en}", sub_it=f"Dimensione · {age_it}",
            shape="diamond",
        ))
        if quests[-1]["title_it"].startswith("Entra ne l'"):
            quests[-1]["title_it"] = f"Entra nell'{d_it[2:]}"
    else:
        quests.append(q(
            "frontier", f"Scout the {age_en} frontier", f"Esplora la frontiera ({age_it})",
            "Exploration", False, ["sword", "research"],
            {"type": "item", "title": "Carry a compass on expedition",
             "title_it": "Porta una bussola in spedizione", "item": "minecraft:compass"},
            rewards=[{"type": "item", "item": fr_rew, "count": fr_rew_cnt}, {"type": "xp", "amount": 35 + 15 * age}],
            en_desc=[f"Survey biomes and structures across the Overworld during the {age_en}.",
                     "A compass anchors your route back to base after long expeditions."],
            it_desc=[f"Esplora biomi e strutture dell'Overworld durante l'{age_it}.",
                     "Una bussola garantisce sempre la via del ritorno verso la base."],
            icon="minecraft:map",
            sub_en=f"Exploration · {age_en}", sub_it=f"Esplorazione · {age_it}",
            shape="diamond",
        ))

    previous = "research"
    steps = AGE_STEPS.get(age, [])
    for index, (slug, en, it, item, count) in enumerate(steps):
        quests.append(q(
            "step_" + slug, en, it, "Research", True, [previous],
            {"type": "item", "title": en, "title_it": it, "item": item, "count": count},
            rewards=([{"type": "item", "item": s_rew, "count": s_rew_cnt}, {"type": "xp", "amount": 25 + 12 * age}]
                     if index == len(steps) - 1 else [{"type": "xp", "amount": 22 + 12 * age}]),
            en_desc=[f"Step {index + 1} of {len(steps)} along the {age_en} progression path.",
                     "Complete this milestone to unlock the next station or tier resource."],
            it_desc=[f"Passo {index + 1} di {len(steps)} nel percorso dell'{age_it}.",
                     "Completa questa tappa per sbloccare la stazione o risorsa successiva."],
            sub_en=f"Step {index + 1}/{len(steps)} · {age_en}",
            sub_it=f"Passo {index + 1}/{len(steps)} · {age_it}",
        ))
        previous = "step_" + slug

    milestone = AGE_MILESTONES.get(age)
    if milestone:
        slug, en, it, category, dependency, task, (mdesc_en, mdesc_it) = milestone
        is_boss = (task.get("type") == "kill") and age not in AGE_BOSSES
        en_hint, it_hint = BOSS_HINTS.get(age, ([], []))
        quests.append(q(
            slug, en, it, category, is_boss,
            ["sword", "boots"] if is_boss else [dependency],
            task,
            rewards=[{"type": "item", "item": load["boss_reward"][0], "count": load["boss_reward"][1]},
                     {"type": "xp_levels", "amount": 2 + age // 3}]
            if is_boss else [{"type": "xp", "amount": 35 + 15 * age}],
            en_desc=[mdesc_en, "Defeat this guardian to prove mastery of the Age." if is_boss
                     else f"Optional highlight showcasing a signature mechanic of the {age_en}."] + en_hint,
            it_desc=[mdesc_it, "Sconfiggi questo guardiano per dimostrare la padronanza dell'Età." if is_boss
                     else f"Tappa facoltativa che introduce una meccanica chiave dell'{age_it}."] + it_hint,
            icon=load["boss_icon"] if is_boss else task.get("item", theme_item),
            sub_en=(f"Age Boss · {age_en}" if is_boss else f"Optional Milestone · {age_en}"),
            sub_it=(f"Boss dell'Età · {age_it}" if is_boss else f"Tappa Facoltativa · {age_it}"),
            shape="gear" if is_boss else "circle",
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
            rewards=[{"type": "xp", "amount": 45 + 15 * age}],
            en_desc=[f"Chart a safe landing or portal route to {en_name}.",
                     "Bring oxygen, backup fuel, or recall scrolls before crossing."],
            it_desc=[f"Traccia una rotta sicura verso {it_name}.",
                     "Porta ossigeno, scorte o pergamene di ritorno prima di partire."],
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
            rewards=[{"type": "xp", "amount": 80 + 20 * age}],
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
             "title_it": "Sconfiggi l'Ender Guardian nella Singolarità",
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
            "Bring the Age relic to the chapter seal to unlock the next Age and earn 2 class points."
            if age < 16 else
            "Gather all 16 relics at the final seal to claim the Singularity Catalyst and 2 class points.",
        ],
        "description_it": [
            theme_it,
            "Consegna la reliquia al sigillo del capitolo per sbloccare la prossima Età e ottenere 2 punti classe."
            if age < 16 else
            "Riunisci tutte le 16 reliquie al sigillo finale per ottenere il Catalizzatore della Singolarità e 2 punti classe.",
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
            "quests": quest_templates(age),
        }
        path = CONTENT / f"age_{age:02d}.json"
        path.write_text(json.dumps(chapter, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def quest_ids(chapters: list[dict[str, Any]]) -> tuple[dict[str, int], dict[int, int]]:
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
    return ids, chapter_ids


def compute_chapter_layout(chapter: dict[str, Any]) -> dict[str, tuple[float, float]]:
    """Planar left-to-right tree layout with >= 2.0 spacing and zero crossing visible edges."""
    age = chapter["age"]
    # Core lanes spaced cleanly horizontally by 2.2 and vertically by >= 2.0.
    base: dict[str, tuple[float, float]] = {
        "start": (0.0, 0.0),
        "field_kit": (2.2, 0.0),
        "hoe": (4.4, -6.0),
        "farm": (6.6, -6.0),
        "signature_material": (4.4, 0.0),
        "axe": (6.6, -3.0),
        "storage": (8.8, -4.0),
        "helmet": (8.8, -2.0),
        "chestplate": (11.0, -2.0),
        "leggings": (13.2, -2.0),
        "boots": (15.4, -2.0),
        "shovel": (6.6, 0.0),
        "pickaxe": (6.6, 2.0),
        "sword": (8.8, 2.0),
        "spear": (11.0, 0.0),
        "research": (6.6, 5.5),
        "frontier": (11.0, 3.2),
        "automation": (8.8, 8.2),
        "complete": (20.2, 0.5),
        "boss_victory": (22.8, 0.5),
    }
    pos: dict[str, tuple[float, float]] = {}
    prefix = f"a{age:02d}_"
    extra_dims: list[str] = []
    step_keys: list[str] = []
    boss_key: str | None = None
    milestone_key: str | None = None
    orbital_key: str | None = None

    for q in chapter["quests"]:
        slug = q["key"].removeprefix(prefix)
        if slug in base:
            pos[q["key"]] = base[slug]
        elif slug.startswith("step_"):
            step_keys.append(q["key"])
        elif slug == "age_boss":
            boss_key = q["key"]
        elif slug == "orbital_routes":
            orbital_key = q["key"]
        elif slug.startswith("frontier_extra_"):
            extra_dims.append(q["key"])
        else:
            milestone_key = q["key"]

    # Place mandatory progression steps in a clean straight horizontal row right of research.
    for idx, sk in enumerate(step_keys):
        pos[sk] = (8.8 + idx * 2.2, 5.8)

    # Boss sits directly right of boots and sword so both incoming edges converge cleanly.
    if boss_key:
        pos[boss_key] = (17.6, 0.0)

    # Age-specific milestone sits adjacent to its exact parent with zero crossings.
    if milestone_key:
        mslug = milestone_key.removeprefix(prefix)
        if mslug == "nutrition":
            pos[milestone_key] = (8.8, -6.0)
        elif mslug == "slider_trial":
            pos[milestone_key] = (13.2, 3.2)
        elif mslug in ("wither_trial", "arcane_trial", "gatekeeper_trial", "ignis_trial"):
            pos[milestone_key] = (17.6, 0.0)
        elif mslug in ("millstone", "energy_node", "fission"):
            pos[milestone_key] = (6.6, 8.2)
        else:
            pos[milestone_key] = (8.8, 10.4)

    # Extra dimensions and orbital survey fan cleanly in a bottom row beneath automation.
    extras = sorted(extra_dims) + ([orbital_key] if orbital_key else [])
    for idx, ek in enumerate(extras):
        col = idx % 5
        row = idx // 5
        pos[ek] = (11.0 + col * 2.2, 8.2 + row * 2.2)

    # Verify minimum pairwise spacing >= 1.9 across the entire chapter.
    keys = list(pos.keys())
    for i in range(len(keys)):
        x1, y1 = pos[keys[i]]
        for j in range(i + 1, len(keys)):
            x2, y2 = pos[keys[j]]
            d = math.hypot(x1 - x2, y1 - y2)
            if d < 1.9:
                raise RuntimeError(f"Age {age}: nodes {keys[i]} and {keys[j]} too close ({d:.2f} < 1.9)")
    return pos


def emit_chapter(age: int, chapter: dict[str, Any], id_map: dict[str, int], chapter_id: int) -> str:
    pos = compute_chapter_layout(chapter)
    quests_out: list[dict[str, Any]] = []
    for q in chapter["quests"]:
        qid = id_map[q["key"]]
        x, y = pos[q["key"]]
        is_complete = q["key"].endswith("_complete")
        is_start = q["key"].endswith("_start")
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
            to: dict[str, Any] = {
                "id": code_id(stable_id("task:" + q["key"] + f":{ti}")),
                "type": task["type"],
            }
            if task["type"] == "item":
                to["item"] = {"id": task["item"], "count": 1}
                if task.get("count", 1) > 1:
                    to["count"] = task["count"]
                to["consume_items"] = False
            elif task["type"] == "dimension":
                to["dimension"] = task["dimension"]
            elif task["type"] == "kill":
                to["entity"] = task["entity"]
                if task.get("custom_name"):
                    to["custom_name"] = task["custom_name"]
                to["value"] = task.get("count", 1)
            tasks_out.append(to)
        qo["tasks"] = tasks_out
        rewards = list(q.get("rewards", []))
        if rewards:
            rewards_out: list[dict[str, Any]] = []
            for ri, reward in enumerate(rewards):
                ro: dict[str, Any] = {
                    "id": code_id(stable_id("reward:" + q["key"] + f":{ri}")),
                    "type": reward["type"],
                }
                if reward["type"] == "item":
                    ro["item"] = {"id": reward["item"], "count": 1}
                    if reward.get("count", 1) > 1:
                        ro["count"] = reward["count"]
                elif reward["type"] == "xp":
                    ro["xp"] = reward["amount"]
                elif reward["type"] == "xp_levels":
                    ro["xp_levels"] = reward["amount"]
                elif reward["type"] == "command":
                    ro["command"] = reward["command"]
                    ro["permission_level"] = 2
                    ro["silent"] = True
                if reward.get("auto"):
                    ro["auto"] = reward["auto"]
                rewards_out.append(ro)
            qo["rewards"] = rewards_out
        quests_out.append(qo)
    doc = {
        "id": code_id(chapter_id),
        "group": "",
        "order_index": age - 1,
        "filename": f"{age:02d}_{AGE_KEYS[age - 1]}",
        "icon": {"id": THEME_ITEMS[age], "count": 1},
        "tags": [f"age_{age:02d}"],
        "autofocus_id": code_id(id_map[f"a{age:02d}_pickaxe"]),
        "default_quest_shape": "rsquare",
        "default_hide_dependency_lines": False,
        "quests": quests_out,
    }
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def emit_lang(chapters: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    en: dict[str, Any] = {}
    it: dict[str, Any] = {}
    for age, chapter in enumerate(chapters, 1):
        cid = code_id(stable_id(f"chapter:{AGE_KEYS[age - 1]}"))
        en[f"chapter.{cid}.title"] = chapter["chapter_title"]
        en[f"chapter.{cid}.subtitle"] = chapter["chapter_subtitle"]
        it[f"chapter.{cid}.title"] = chapter["chapter_title_it"]
        it[f"chapter.{cid}.subtitle"] = chapter["chapter_subtitle_it"]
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


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--content-only":
        source_content()
        print("Generated 16 readable age quest source files.")
        return 0
    source_content()
    chapters = [json.loads((CONTENT / f"age_{age:02d}.json").read_text(encoding="utf-8")) for age in range(1, 17)]
    try:
        from check_quest_content import Index, AgeResolver, validate
        idx = Index()
        resolver = AgeResolver()
        errors, warnings, stats = validate({i: chapter for i, chapter in enumerate(chapters, 1)}, idx, resolver)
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
    id_map, chapter_map = quest_ids(chapters)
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
    emit_data_json5()
    en, it = emit_lang(chapters)
    from gen_codex import emit as emit_codex
    groups, cx_en, cx_it, cx_count = emit_codex(id_map, chapter_dir)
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
    print(f"Generated 16 FTB Quests chapters, {sum(len(c['quests']) for c in chapters)} quests, and {len(unlocks)} Age unlock links.")
    print(f"Codex: {cx_count} curated optional quests in {len(groups)} chapter groups.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
