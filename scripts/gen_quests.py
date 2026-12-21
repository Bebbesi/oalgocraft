#!/usr/bin/env python3
"""Generate the 16 OalgoCraft quest chapters from readable JSON source.

The source in quests/content is validated before JSON5 is written. Quest IDs are
stable across runs, so Age unlock reconciliation and saved progress survive a
regeneration as long as quest keys stay the same.
"""
from __future__ import annotations

import hashlib
import json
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

SIGNATURE = {
    1: ("minecraft:flint", "flint and bone"),
    2: ("minecraft:stone", "hardened stone"),
    3: ("minecraft:copper_ingot", "worked copper"),
    4: ("mekanism:ingot_bronze", "bronze"),
    5: ("oalgocraft:wrought_iron_ingot", "wrought iron"),
    6: ("mekanism:ingot_steel", "medieval steel"),
    7: ("oalgocraft:arcane_steel_ingot", "arcane steel"),
    8: ("oalgocraft:industrial_steel_ingot", "industrial steel"),
    9: ("oalgocraft:voltaic_alloy_ingot", "voltaic alloy"),
    10: ("oalgocraft:irradiated_alloy_ingot", "irradiated alloy"),
    11: ("oalgocraft:titanium_ingot", "titanium"),
    12: ("oalgocraft:quantum_crystal", "quantum crystal"),
    13: ("oalgocraft:celestial_gold_ingot", "celestial gold"),
    14: ("oalgocraft:dimensional_alloy_ingot", "dimensional alloy"),
    15: ("oalgocraft:abyssal_ingot", "abyssal alloy"),
    16: ("oalgocraft:singularity_core", "singularity core"),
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
DIMENSIONS = {
    4: "the_bumblezone:the_bumblezone", 5: "aether:the_aether",
    6: "minecraft:the_nether", 7: "oalgocraft:age07", 9: "oalgocraft:age09",
    10: "minecraft:the_end", 13: "oalgocraft:age13", 14: "oalgocraft:age14",
    15: "oalgocraft:age15", 16: "oalgocraft:age16",
}
DIMENSION_NAMES = {
    "bloxysstructures:adventure_realm": ("the Adventure Realm", "il Regno dell'Avventura"),
    "undergarden:undergarden": ("the Undergarden", "l'Undergarden"),
    "irons_spellbooks:pocket_dimension": ("the Pocket Dimension", "la Dimensione Tascabile"),
    "ae2:spatial_storage": ("AE2 Spatial Storage", "Archivio Spaziale AE2"),
    "deeperdarker:otherside": ("the Otherside", "l'Oltremondo"),
    "ad_astra:earth_orbit": ("Earth orbit", "l'orbita terrestre"),
    "ad_astra:moon": ("the Moon", "la Luna"),
    "ad_astra:moon_orbit": ("the Moon's orbit", "l'orbita lunare"),
    "ad_astra:mars": ("Mars", "Marte"),
    "ad_astra:mars_orbit": ("Mars orbit", "l'orbita di Marte"),
    "ad_astra:venus": ("Venus", "Venere"),
    "ad_astra:venus_orbit": ("Venus orbit", "l'orbita di Venere"),
    "ad_astra:mercury": ("Mercury", "Mercurio"),
    "ad_astra:mercury_orbit": ("Mercury orbit", "l'orbita di Mercurio"),
    "ad_astra:glacio": ("Glacio", "Glacio"),
    "ad_astra:glacio_orbit": ("Glacio orbit", "l'orbita di Glacio"),
    "eternal_starlight:starlight": ("Eternal Starlight", "Eternal Starlight"),
}
AGE_MILESTONES = {
    2: ("nutrition", "Open the Nourished diet guide", "Apri la guida alimentare Nourished",
        "Farming", "farm", {"type": "item", "title": "Read the five-group diet guide", "item": "nourished:nourished_book"}),
    5: ("slider_trial", "Defeat the Aether Slider", "Sconfiggi lo Slider dell'Aether",
        "Bosses", "frontier", {"type": "kill", "title": "Defeat a Slider in the Aether", "entity": "aether:slider", "count": 1}),
    6: ("wither_trial", "Challenge the Wither", "Affronta il Wither",
        "Bosses", "sword", {"type": "kill", "title": "Defeat the Wither", "entity": "minecraft:wither", "count": 1}),
    7: ("arcane_trial", "Test your spellcraft", "Metti alla prova la tua magia",
        "Magic", "research", {"type": "kill", "title": "Defeat a Wilden Boss", "entity": "ars_nouveau:wilden_boss", "count": 1}),
    8: ("millstone", "Build a working millstone", "Costruisci una macina funzionante",
        "Automation", "research", {"type": "item", "title": "Build the Create millstone", "item": "create:millstone"}),
    9: ("energy_node", "Assemble an energy node", "Assembla un nodo energetico",
        "Technology", "research", {"type": "item", "title": "Build a Powah energizing orb", "item": "powah:energizing_orb"}),
    10: ("fission", "Contain a fission system", "Contieni un sistema a fissione",
         "Technology", "research", {"type": "item", "title": "Build a Mekanism fission reactor port", "item": "mekanismgenerators:fission_reactor_port"}),
    12: ("gatekeeper_trial", "Confront the Sun Spirit", "Affronta lo Spirito del Sole",
         "Bosses", "research", {"type": "kill", "title": "Defeat the Sun Spirit in the Aether Gold Dungeon",
                                "entity": "aether:sun_spirit", "count": 1}),
    15: ("ignis_trial", "Survive the Ignis encounter", "Sopravvivi allo scontro con Ignis",
         "Bosses", "frontier", {"type": "kill", "title": "Defeat Ignis in the Oblivion Age", "entity": "cataclysm:ignis", "count": 1}),
}
# Where to find or how to reach a boss, added to its quest. Only facts checked in the mods' code and data.
BOSS_HINTS = {
    2: (["Evokers join raids from the fifth wave, which only Normal and Hard difficulty have; they also guard woodland "
         "mansions and illager forts."],
        ["Gli Evocatori arrivano nei raid dalla quinta ondata, che c'è solo a difficoltà Normale e Difficile; "
         "sorvegliano anche le magioni e i forti degli illager."]),
    9: (["The Forgotten Guardian waits inside the Undergarden's Catacombs."],
        ["Il Guardiano Dimenticato attende nelle Catacombe dell'Undergarden."]),
    12: (["The Sun Spirit rules the Gold Dungeon in the Aether: speak to it to begin the fight and reflect its ice balls."],
         ["Lo Spirito del Sole domina il Dungeon d'Oro nell'Aether: parlagli per iniziare lo scontro e respingi le sue sfere di ghiaccio."]),
    13: (["The Valkyrie Queen presides over the Aether's Silver Dungeon: collect ten Victory Medals from Valkyries to challenge her."],
         ["La Regina Valchiria presiede il Dungeon d'Argento nell'Aether: raccogli dieci Medaglie della Vittoria dalle Valchirie per sfidarla."]),
}
# How to enter a dimension, added to every quest that asks to travel there.
DIMENSION_HINTS = {
    "the_bumblezone:the_bumblezone": ("Throw an ender pearl at a bee nest or a beehive.",
                                      "Lancia una perla di ender contro un nido d'api o un alveare."),
    "aether:the_aether": ("Build a glowstone frame like a Nether portal and pour a water bucket into it.",
                          "Costruisci una cornice di pietra luminosa come un portale del Nether e versaci un secchio d'acqua."),
    "deeperdarker:otherside": ("The portal in an ancient city opens with a Heart of the Deep, which every Warden drops.",
                               "Il portale di una città antica si apre con un Cuore degli Abissi, che ogni Warden lascia cadere."),
}
# Every Age 1-15 ends with a mandatory boss fight (the spec asks for a final boss per Age). Ages whose
# AGE_MILESTONES entry is already a kill task reuse it (made mandatory); the others get the boss below.
# Age 16's boss is the catalyst-summoned Singularity guardian (boss_victory), fought after the chapter seal.
AGE_BOSSES = {
    1: ("minecraft:ravager", "a Ravager", "un Devastatore"),
    2: ("minecraft:evoker", "an Evoker", "un Evocatore"),
    3: ("minecraft:elder_guardian", "an Elder Guardian", "un Guardiano Anziano"),
    4: ("mowziesmobs:umvuthi", "Umvuthi, the Sunbird", "Umvuthi, l'Uccello del Sole"),
    5: ("mowziesmobs:frostmaw", "the Frostmaw", "il Frostmaw"),  # the Aether Slider stays optional: its portal needs glowstone
    8: ("mowziesmobs:ferrous_wroughtnaut", "the Ferrous Wroughtnaut", "il Ferrous Wroughtnaut"),
    9: ("undergarden:forgotten_guardian", "the Forgotten Guardian", "il Guardiano Dimenticato"),
    10: ("minecraft:ender_dragon", "the Ender Dragon", "l'Ender Dragon"),
    11: ("minecraft:warden", "the Warden", "il Warden"),
    13: ("aether:valkyrie_queen", "the Valkyrie Queen", "la Regina Valchiria"),
    14: ("draconicevolution:draconic_guardian", "the Chaos Guardian", "il Guardiano del Caos"),
}
# Mandatory progression steps per Age, chained after the research quest: (slug, en, it, item, count).
# They make each Age a path through its mods instead of just its gear set. The validator rejects unknown
# items and items gated to a later Age.
AGE_STEPS = {
    1: [("workbench", "Set up a workbench", "Allestisci un banco da lavoro", "minecraft:crafting_table", 1),
        ("flint", "Knap flint", "Scheggia la selce", "minecraft:flint", 16),
        ("logs", "Stockpile timber", "Accumula legname", "minecraft:oak_log", 32),
        ("hides", "Gather hides", "Raccogli pelli", "minecraft:leather", 8),
        ("bones", "Collect bones", "Raccogli ossa", "minecraft:bone", 8)],
    2: [("furnace", "Light a furnace", "Accendi una fornace", "minecraft:furnace", 1),
        ("bricks", "Lay stone foundations", "Posa fondamenta di pietra", "minecraft:stone_bricks", 32),
        ("barrel", "Store your supplies", "Conserva le provviste", "minecraft:barrel", 2),
        ("composter", "Start a compost heap", "Avvia un compostaggio", "minecraft:composter", 1),
        ("cooking_pot", "Cook a proper meal", "Cucina un pasto vero", "farmersdelight:cooking_pot", 1)],
    3: [("copper_block", "Store copper in bulk", "Accumula rame", "minecraft:copper_block", 2),
        ("lightning_rod", "Tame the lightning", "Doma il fulmine", "minecraft:lightning_rod", 1),
        ("spyglass", "Survey from afar", "Osserva da lontano", "minecraft:spyglass", 1),
        ("brush", "Dig up the past", "Riporta alla luce il passato", "minecraft:brush", 1),
        ("botany_pot", "Enrich farm soil", "Arricchisci il terreno", "farmersdelight:rich_soil", 4)],
    4: [("bronze_stock", "Stockpile bronze", "Accumula bronzo", "mekanism:ingot_bronze", 16),
        ("beehive", "Keep bees", "Alleva api", "minecraft:beehive", 1),
        ("honey", "Bottle honey", "Imbottiglia il miele", "minecraft:honey_bottle", 4),
        ("bee_hive_upgrade", "Build an advanced hive", "Costruisci un alveare avanzato",
         "productivebees:advanced_oak_beehive", 1),
        ("lantern", "Light the trade road", "Illumina la via commerciale", "minecraft:lantern", 8)],
    5: [("iron_block", "Stockpile iron", "Accumula ferro", "minecraft:iron_block", 2),
        ("anvil", "Raise an anvil", "Costruisci un'incudine", "minecraft:anvil", 1),
        ("bucket", "Carry water and lava", "Trasporta acqua e lava", "minecraft:bucket", 2),
        ("shield", "Raise a shield", "Alza uno scudo", "minecraft:shield", 1),
        ("blast_furnace", "Build a blast furnace", "Costruisci un altoforno", "minecraft:blast_furnace", 1)],
    6: [("obsidian", "Quarry obsidian", "Estrai ossidiana", "minecraft:obsidian", 10),
        ("crossbow", "Arm a crossbowman", "Arma un balestriere", "minecraft:crossbow", 1),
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
         ("rocket", "Build a rocket", "Costruisci un razzo", "ad_astra:tier_1_rocket", 1)],
    12: [("desh", "Refine desh", "Raffina il desh", "ad_astra:desh_ingot", 8),
         ("rocket_2", "Build a tier 2 rocket", "Costruisci un razzo di livello 2", "ad_astra:tier_2_rocket", 1),
         ("ostrum", "Refine ostrum", "Raffina l'ostrum", "ad_astra:ostrum_ingot", 8),
         ("starlit", "Grow entro crystals", "Coltiva cristalli entro", "extendedae:entro_crystal", 4),
         ("quantum", "Stabilize quantum crystals", "Stabilizza cristalli quantici", "oalgocraft:quantum_crystal", 8)],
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
         ("crystal_matrix", "Forge crystal matrix", "Forgia matrice cristallina", "avaritia:crystal_matrix_ingot", 4),
         ("neutron_collector", "Collect neutrons", "Raccogli neutroni", "avaritia:neutron_collector", 1),
         ("neutronium", "Compress neutronium", "Comprimi il neutronio", "avaritia:neutron_ingot", 4),
         ("infinity", "Forge an infinity ingot", "Forgia un lingotto dell'infinito", "avaritia:infinity_ingot", 1)],
}
THEMES = {
    1: ("Learn to read the land, keep a fire, and shape flint with bone.", "Study a safe camp before you take the first step beyond it.", "Impara a leggere il territorio, mantenere il fuoco e lavorare selce e osso.", "Prepara un campo sicuro prima di esplorare il mondo."),
    2: ("Stone walls and dependable tools turn a camp into a settlement.", "Hardened stone is the first material that can support lasting work.", "Mura di pietra e utensili affidabili trasformano un accampamento in un insediamento.", "La pietra temprata sostiene i primi lavori duraturi."),
    3: ("Copper makes tools, fittings, and early electrical experiments possible.", "Survey a vein, refine the metal, and build a tool set that lasts.", "Il rame permette di creare utensili, raccordi e i primi esperimenti elettrici.", "Esplora una vena, raffina il metallo e crea utensili resistenti."),
    4: ("Bronze joins the first guilds and turns the frontier into a trade route.", "Learn the alloy, outfit a guard, and establish reliable supply lines.", "Il bronzo unisce le prime gilde e trasforma la frontiera in una via commerciale.", "Impara la lega, equipaggia una guardia e crea rifornimenti affidabili."),
    5: ("Wrought iron brings deep mining, stronger protection, and formal craft.", "A measured forge and a complete kit are required before the next frontier.", "Il ferro battuto permette miniere profonde, protezioni migliori e artigianato strutturato.", "Una forgia controllata e un equipaggiamento completo preparano la prossima frontiera."),
    6: ("Steel arms the medieval realm and opens routes through the Nether.", "Keep a shield ready and bring dependable gear into hostile territory.", "L'acciaio arma il regno medievale e apre la strada verso il Nether.", "Porta uno scudo e un equipaggiamento affidabile nelle terre ostili."),
    7: ("Arcane steel carries source magic into alchemy and sky-island travel.", "Study a source gem and prove that your tools can serve a careful mage.", "L'acciaio arcano porta la magia della Fonte nell'alchimia e nelle isole sospese.", "Studia una gemma della Fonte e dimostra di saperla usare con criterio."),
    8: ("Industrial steel powers moving machinery, rails, and repeatable production.", "A precision mechanism is the sign that craft has become industry.", "L'acciaio industriale alimenta macchine, rotaie e produzione ripetibile.", "Un meccanismo di precisione segna il passaggio dall'artigianato all'industria."),
    9: ("Voltaic alloy carries electricity into storage, motors, and automation.", "Balance charge and output before entering the storm country.", "La lega voltaica porta l'elettricità in accumulatori, motori e automazione.", "Bilancia carica e potenza prima di entrare nelle terre tempestose."),
    10: ("Irradiated alloy and containment systems make atomic engineering possible.", "Protect the operator, measure the hazard, and enter the End prepared.", "La lega irradiata e i sistemi di contenimento rendono possibile l'ingegneria atomica.", "Proteggi l'operatore, misura il rischio e affronta l'End con preparazione."),
    11: ("Titanium, computers, and orbital engineering define the Futuristic Age.", "Program a computer and prepare dependable equipment for space travel.", "Titanio, computer e ingegneria orbitale definiscono l'Età Futuristica.", "Programma un computer e prepara attrezzatura affidabile per lo spazio."),
    12: ("Quantum materials and alien worlds push engineering beyond familiar physics.", "Refine calorite and chart a route through the cosmic frontier.", "I materiali quantistici e i mondi alieni spingono l'ingegneria oltre la fisica nota.", "Raffina la calorite e traccia una rotta nella frontiera cosmica."),
    13: ("Celestial gold binds divine relics, sacred gardens, and powerful magic.", "The Celestial Realm is a test of preparation as much as strength.", "L'oro celeste unisce reliquie divine, giardini sacri e magia potente.", "Il Regno Celeste mette alla prova preparazione e forza."),
    14: ("Dimensional alloy stabilizes rifts and lets explorers cross broken worlds.", "Carry a complete kit through a realm where distance itself is unreliable.", "La lega dimensionale stabilizza le fratture e permette di attraversare mondi spezzati.", "Porta un equipaggiamento completo dove perfino la distanza è instabile."),
    15: ("Abyssal metal survives the last dark frontier and its corrupted guardians.", "Do not enter Oblivion without a full set and a tested route home.", "Il metallo abissale resiste all'ultima frontiera oscura e ai suoi guardiani corrotti.", "Non entrare nell'Oblio senza un set completo e una via di ritorno."),
    16: ("Singularity matter bends the final frontier around one decisive expedition.", "Bring every Age relic to the core and face the pack's final encounter.", "La materia della singolarità piega l'ultima frontiera attorno a una spedizione decisiva.", "Porta tutte le reliquie al nucleo e affronta lo scontro conclusivo."),
}


def stable_id(key: str) -> int:
    # Keep ids positive so the SNBT long representation is unambiguous.
    raw = int.from_bytes(hashlib.sha256(("oalgocraft:" + key).encode()).digest()[:8], "big") & 0x7FFFFFFFFFFFFFFF
    return raw or 1


def code_id(value: int) -> str:
    return f"{value:016X}"


def snbt_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def snbt_item(item: str) -> str:
    return "{id:" + snbt_string(item) + ",count:1}"


def quest_templates(age: int) -> list[dict[str, Any]]:
    key = AGE_KEYS[age - 1]
    signature, material_name = SIGNATURE[age]
    theme_item = THEME_ITEMS[age]
    prefix = next((item.split(":", 1)[1].rsplit("_", 1)[0]
                   for item, data in json.loads(GEAR_SPEC.read_text(encoding="utf-8")).items()
                   if data.get("age") == age and data.get("type") == "sword"), key)
    gear = lambda kind: f"oalgocraft:{prefix}_{kind}"
    dim = DIMENSIONS.get(age)
    title, line_a, line_it, line_it2 = THEMES[age]

    def q(slug: str, en: str, it: str, category: str, mandatory: bool,
          deps: list[str], task: dict[str, Any] | list[dict[str, Any]], reward: dict[str, Any] | None = None,
          en_desc: list[str] | None = None, it_desc: list[str] | None = None,
          position: tuple[int, int] | None = None) -> dict[str, Any]:
        tasks = task if isinstance(task, list) else [task]
        icon = next((entry.get("item") for entry in tasks if entry.get("item")), theme_item)
        result = {
            "key": f"a{age:02d}_{slug}", "title": en, "title_it": it,
            "subtitle": AGE_TITLES[age - 1], "description": en_desc or [line_a, title],
            "description_it": it_desc or [line_it, line_it2], "category": category,
            "mandatory": mandatory, "depends_on": [f"a{age:02d}_{d}" for d in deps],
            "icon": icon, "tasks": tasks,
            "rewards": [reward] if reward else [],
        }
        if position is not None:
            result["position"] = position
        return result

    start = q("start", f"Enter the {AGE_TITLES[age - 1]}", f"Entra nell'{AGE_TITLES_IT[age - 1]}",
              "Getting Started", True, [], {"type": "checkmark", "title": "Record your first field note"},
              en_desc=[title, "Confirm that this Age is now your active frontier."],
              it_desc=[line_it, "Conferma questa Età come frontiera attiva."])
    if age > 1:
        start["depends_on"] = [f"a{age - 1:02d}_complete"]
    quests = [start]
    quests.extend([
        q("field_kit", "Prepare a field kit", "Prepara un kit da campo", "Survival", True, ["start"],
          {"type": "item", "title": "Carry a dependable camp supply", "item": "minecraft:torch", "count": 8},
          {"type": "item", "item": "minecraft:torch", "count": 8}),
        q("signature_material", f"Secure {material_name}", f"Ottieni {material_name}", "Mining", True, ["field_kit"],
          {"type": "item", "title": f"Gather the signature material: {material_name}", "item": signature, "count": 4},
          {"type": "item", "item": signature, "count": 2}),
        q("pickaxe", "Make a mining tool", "Crea uno strumento da miniera", "Mining", True, ["signature_material"],
          {"type": "item", "title": "Craft the Age pickaxe", "item": gear("pickaxe")}),
        q("axe", "Equip for woodwork", "Preparati a lavorare il legno", "Crafting", True, ["signature_material"],
          {"type": "item", "title": "Craft the Age axe", "item": gear("axe")}),
        q("shovel", "Shape the terrain", "Modella il terreno", "Crafting", True, ["signature_material"],
          {"type": "item", "title": "Craft the Age shovel", "item": gear("shovel")}),
        q("hoe", "Secure a harvest", "Assicura un raccolto", "Farming", True, ["field_kit"],
          {"type": "item", "title": "Craft the Age hoe", "item": gear("hoe")}),
        q("sword", "Train with the new edge", "Addestrati con la nuova lama", "Weapons and Armor", True, ["pickaxe"],
          {"type": "item", "title": "Craft the Age sword", "item": gear("sword")}),
        q("spear", "Choose a reach weapon", "Scegli un'arma dalla lunga portata", "Weapons and Armor", False, ["sword"],
          {"type": "item", "title": "Craft the Age spear", "item": gear("spear")}),
        q("helmet", "Protect the head", "Proteggi la testa", "Weapons and Armor", True, ["axe"],
          {"type": "item", "title": "Craft the Age helmet", "item": gear("helmet")}),
        q("chestplate", "Build a strong cuirass", "Crea una corazza resistente", "Weapons and Armor", True, ["helmet"],
          {"type": "item", "title": "Craft the Age chestplate", "item": gear("chestplate")}),
        q("leggings", "Protect the legs", "Proteggi le gambe", "Weapons and Armor", True, ["chestplate"],
          {"type": "item", "title": "Craft the Age leggings", "item": gear("leggings")}),
        q("boots", "Finish the armor set", "Completa il set d'armatura", "Weapons and Armor", True, ["leggings"],
          {"type": "item", "title": "Craft the Age boots", "item": gear("boots")}),
        q("research", "Study the Age signature", "Studia la firma dell'Età", "Research", True, ["signature_material"],
          {"type": "item", "title": "Secure the Age research item", "item": theme_item},
          {"type": "item", "item": theme_item, "count": 1}),
        q("farm", "Improve the food supply", "Migliora le scorte di cibo", "Farming", False, ["hoe"],
          {"type": "item", "title": "Keep a nourishing meal in reserve", "item": "minecraft:bread", "count": 8}),
        q("storage", "Organize the workshop", "Organizza il laboratorio", "Storage", False, ["axe"],
          {"type": "item", "title": "Build a reliable storage chest", "item": "minecraft:chest", "count": 2}),
        q("frontier", "Scout the frontier", "Esplora la frontiera", "Exploration", False, ["sword", "research"],
          {"type": "dimension", "title": "Travel into the Age frontier", "dimension": dim} if dim else
          {"type": "item", "title": "Prepare a compass for a new expedition", "item": "minecraft:compass"}),
        q("automation", "Establish repeatable work", "Imposta un lavoro ripetibile", "Automation", False, ["research"],
          {"type": "item", "title": "Apply the Age signature to a working station", "item": theme_item}),
    ])

    previous = "research"
    for index, (slug, en, it, item, count) in enumerate(AGE_STEPS.get(age, [])):
        quests.append(q("step_" + slug, en, it, "Research", True, [previous],
                        {"type": "item", "title": en, "item": item, "count": count},
                        en_desc=[title, "A required step of this Age's progression."],
                        it_desc=[line_it, "Un passo obbligatorio della progressione di questa Età."],
                        position=(-10 - (index % 2) * 3, 2 + index * 2)))
        previous = "step_" + slug

    milestone = AGE_MILESTONES.get(age)
    if milestone:
        slug, en, it, category, dependency, task = milestone
        is_boss = (task.get("type") == "kill" or task.get("boss", False)) and age not in AGE_BOSSES
        en_hint, it_hint = BOSS_HINTS.get(age, ([], []))
        quests.append(q(slug, en, it, category, is_boss, ["sword", "boots"] if is_boss else [dependency], task,
                        en_desc=[title, "This trial of strength closes the Age." if is_boss
                                 else "This optional milestone introduces a signature system of the Age."] + en_hint,
                        it_desc=[line_it, "Questa prova di forza chiude l'Età." if is_boss
                                 else "Questa tappa facoltativa introduce un sistema caratteristico dell'Età."] + it_hint,
                        position=(15, 3)))

    if age in AGE_BOSSES:
        entity, boss_en, boss_it = AGE_BOSSES[age]
        en_hint, it_hint = BOSS_HINTS.get(age, ([], []))
        quests.append(q("age_boss", f"Defeat {boss_en}", f"Sconfiggi {boss_it}", "Bosses", True, ["sword", "boots"],
                        {"type": "kill", "title": f"Defeat {boss_en}", "entity": entity, "count": 1},
                        en_desc=[title, f"The {AGE_TITLES[age - 1]} ends with a trial of strength: defeat {boss_en}."] + en_hint,
                        it_desc=[line_it, f"L'{AGE_TITLES_IT[age - 1]} si chiude con una prova di forza: sconfiggi {boss_it}."] + it_hint,
                        position=(18, 3)))

    configured_dimensions = json.loads(AGES_CONFIG.read_text(encoding="utf-8")).get("dimensions", {})
    extra_dimensions = [dimension for dimension, required_age in configured_dimensions.items()
                        if int(required_age) == age and dimension != dim and dimension != "minecraft:overworld"
                        and dimension in DIMENSION_NAMES]
    orbital_dimensions = [dimension for dimension in extra_dimensions
                          if age == 12 and dimension.endswith("_orbit")]
    extra_dimensions = [dimension for dimension in extra_dimensions if dimension not in orbital_dimensions]
    for index, dimension in enumerate(sorted(extra_dimensions)):
        en_name, it_name = DIMENSION_NAMES.get(
            dimension, (dimension.split(":", 1)[-1].replace("_", " ").title(),
                        dimension.split(":", 1)[-1].replace("_", " ").title()))
        slug = "frontier_extra_" + re.sub(r"[^a-z0-9]+", "_", dimension).strip("_")
        quests.append(q(slug, f"Chart {en_name}", f"Esplora {it_name}", "Dimensions",
                        age == 12 and not dimension.endswith("_orbit") and dimension != "eternal_starlight:starlight",
                        ["research"], {"type": "dimension", "title": f"Travel to {en_name}", "dimension": dimension},
                        en_desc=[title, f"Record a safe route through {en_name}."],
                        it_desc=[line_it, f"Trova un percorso sicuro per {it_name}."],
                        position=(15 + (index % 4) * 3, 8 + (index // 4) * 3)))

    if orbital_dimensions:
        orbital_tasks = [{"type": "dimension", "title": f"Travel to {DIMENSION_NAMES.get(d, (d, d))[0]}",
                          "dimension": d} for d in sorted(orbital_dimensions)]
        quests.append(q("orbital_routes", "Map the orbital routes", "Mappa le rotte orbitali", "Dimensions", False,
                        ["research"], orbital_tasks,
                        en_desc=[title, "Survey each orbital approach before committing to a landing."],
                        it_desc=[line_it, "Esplora ogni orbita prima di atterrare."],
                        position=(15, 12)))

    if age == 16:
        quests.append(q("boss_victory", "Defeat the Singularity Guardian", "Sconfiggi il Guardiano della Singolarità",
                        "Endgame", False, ["complete"],
                        # custom_name: only the guardian the catalyst summons counts, not an Ender Guardian of a
                        # Ruined Citadel in the End (reachable from Age 10).
                        {"type": "kill", "title": "Defeat the Ender Guardian in the Singularity", "entity": "cataclysm:ender_guardian",
                         "custom_name": "The Singularity", "count": 1},
                        en_desc=["The catalyst has opened the final encounter.", "Return with proof that the guardian fell."],
                        it_desc=["Il catalizzatore ha aperto lo scontro conclusivo.", "Torna con la prova della sconfitta del guardiano."],
                        position=(15, 15)))

    final_deps = [item["key"].removeprefix(f"a{age:02d}_") for item in quests if item["mandatory"]]
    final_reward: list[dict[str, Any]] = []
    # The command reward executes as the claiming player; core progression is
    # server-authoritative and the command can only raise Age, never lower it.
    if age < 16:
        final_reward.append({"type": "command", "command": f"/oalgocraft age unlock @s {age + 1}"})
    else:
        final_reward.append({"type": "item", "item": "oalgocraft:singularity_catalyst", "count": 1})
        final_reward.append({"type": "command", "command": "/oalgocraft boss unlock @s"})
    # Every finished Age also grants 2 class points (Pufferfish's Skills, see documentation/CLASSES.md).
    # Auto-claimed, so the points arrive even if the player never opens the quest book to claim them.
    final_reward.append({"type": "command", "command": "/puffish_skills points add @s puffish_skills:classes 2",
                         "auto": "enabled"})
    final = {
        "key": f"a{age:02d}_complete",
        "title": f"Complete the {AGE_TITLES[age - 1]}",
        "title_it": f"Completa l'{AGE_TITLES_IT[age - 1]}",
        "subtitle": "Mandatory Age milestone",
        "description": [title, "Bring the Age relic to the chapter seal. The reward unlocks the next Age." if age < 16 else "Bring the final relic to the chapter seal and claim the Singularity catalyst."],
        "description_it": [line_it, "Consegna la reliquia al sigillo del capitolo: la ricompensa sblocca la prossima Età." if age < 16 else "Consegna l'ultima reliquia e ottieni il catalizzatore della Singolarità."],
        "category": "Endgame" if age == 16 else "Research",
        "mandatory": True, "depends_on": [f"a{age:02d}_{slug}" for slug in final_deps],
        "icon": f"oalgocraft:relic_{key}",
        "tasks": [{"type": "item", "title": "Present the Age relic", "item": f"oalgocraft:relic_{key}", "count": 1}],
        "rewards": final_reward,
    }
    if age == 16:
        final["tasks"].extend({"type": "item", "title": f"Bring the {AGE_TITLES[i - 1]} relic", "item": f"oalgocraft:relic_{AGE_KEYS[i - 1]}", "count": 1}
                              for i in range(1, 16))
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
        title, line_a, line_it, line_it2 = THEMES[age]
        chapter = {
            "age": age, "key": AGE_KEYS[age - 1], "chapter_title": AGE_TITLES[age - 1],
            "chapter_title_it": AGE_TITLES_IT[age - 1], "chapter_subtitle": title,
            "chapter_subtitle_it": line_it, "icon": THEME_ITEMS[age], "quests": quest_templates(age),
        }
        path = CONTENT / f"age_{age:02d}.json"
        path.write_text(json.dumps(chapter, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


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


def emit_chapter(age: int, chapter: dict[str, Any], id_map: dict[str, int], chapter_id: int) -> str:
    xy = {
        "start": (0, 0), "field_kit": (-2, 2), "signature_material": (0, 2),
        "pickaxe": (-6, 4), "axe": (-3, 4), "shovel": (0, 4), "hoe": (3, 4),
        "sword": (6, 4), "spear": (9, 6), "helmet": (-6, 6),
        "chestplate": (-3, 8), "leggings": (0, 10), "boots": (3, 12),
        "research": (6, 2), "farm": (-1, 6), "storage": (9, 3),
        "frontier": (12, 8), "automation": (9, 10), "complete": (0, 15),
    }
    quests_out: list[dict[str, Any]] = []
    for q in chapter["quests"]:
        qid = id_map[q["key"]]
        slug = q["key"].split("_", 1)[1]
        x, y = q.get("position", xy.get(slug, (0, 0)))
        qo: dict[str, Any] = {
            "id": code_id(qid),
            "x": float(x),
            "y": float(y),
            "icon": {"id": q["icon"], "count": 1},
        }
        if not q["mandatory"]:
            qo["optional"] = True
        if q["depends_on"]:
            # FTB Quests 2604 reads hex-string IDs via FTBQCodecs.QUEST_ID_CODEC.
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
                elif reward["type"] == "command":
                    ro["command"] = reward["command"]
                    # FTB Quests 2604 uses permission_level (0..4) instead of legacy elevate_perms.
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
        # the quest book theme (kubejs/assets/ftbquests/ftb_quests_theme.txt) styles each Age by this tag
        "tags": [f"age_{age:02d}"],
        "default_quest_shape": "",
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
            en[f"quest.{qhex}.title"] = q["title"]
            en[f"quest.{qhex}.subtitle"] = q.get("subtitle", "")
            en[f"quest.{qhex}.quest_desc"] = list(q["description"])
            it[f"quest.{qhex}.title"] = q.get("title_it", q["title"])
            it[f"quest.{qhex}.subtitle"] = q.get("subtitle", "")
            it[f"quest.{qhex}.quest_desc"] = list(q.get("description_it", q["description"]))
            for ti, task in enumerate(q["tasks"]):
                thex = code_id(stable_id("task:" + q["key"] + f":{ti}"))
                en[f"task.{thex}.title"] = task.get("title", q["title"])
                it[f"task.{thex}.title"] = task.get("title_it", task.get("title", q.get("title_it", q["title"])))
    return en, it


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
        (chapter_dir / fname).write_text(emit_chapter(age, chapter, id_map, chapter_map[age]), encoding="utf-8")
    en, it = emit_lang(chapters)
    # The Codex (scripts/gen_codex.py, optional quests generated from the game data) shares the lang files and
    # owns the chapter groups; its chapters depend on this file's aNN_start quests.
    from gen_codex import emit as emit_codex
    groups, cx_en, cx_it, cx_count = emit_codex(id_map, chapter_dir)
    en.update(cx_en)
    it.update(cx_it)
    (QUESTS / "chapter_groups.json5").write_text(
        json.dumps({"chapter_groups": [{"id": f"{g:016X}"} for g in groups]}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    # FTB Quests 2604 reads lang/<locale>/*.json5 directories, not lang/<locale>.snbt files.
    for loc, table in (("en_us", en), ("it_it", it)):
        loc_dir = lang_dir / loc
        loc_dir.mkdir(parents=True, exist_ok=True)
        (loc_dir / "oalgocraft.json5").write_text(
            json.dumps(table, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        legacy = lang_dir / f"{loc}.snbt"
        if legacy.exists():
            legacy.unlink()
    for legacy_root in (QUESTS / "chapter_groups.snbt", QUESTS / "data.snbt"):
        if legacy_root.exists():
            legacy_root.unlink()
    unlocks = {str(age): code_id(id_map[f"a{age - 1:02d}_complete"]) for age in range(2, 17)}
    (ROOT / "config" / "oalgocraft" / "age_unlock_quests.json").write_text(
        json.dumps(unlocks, indent=2) + "\n", encoding="utf-8")
    print(f"Generated 16 FTB Quests chapters, {sum(len(c['quests']) for c in chapters)} quests, and {len(unlocks)} Age unlock links.")
    print(f"Codex: {cx_count} optional quests in {len(groups)} chapter groups.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
