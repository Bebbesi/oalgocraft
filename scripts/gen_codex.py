#!/usr/bin/env python3
"""Generate the OalgoCraft Codex: thousands of optional FTB quests built from the live game data.

  python scripts/gen_codex.py            # build quests/codex/*.json (readable source) and validate it
  python scripts/gen_codex.py --reage-landmarks   # only move Landmarks quests to their ages.json structure Age
  python scripts/gen_codex.py --unify [--dump DIR]  # only drop the quests for items Almost Unified replaces
  (gen_quests.py then emits the Codex chapters, chapter groups and EN/IT text together with the Age chapters)

Inputs (all produced by the game itself, never hand-written):
  _build/registry/  item_ages.tsv recipes.tsv item_tags.tsv entity_types.tsv dimension_biomes.tsv structures.txt
                    (from `/oalgocraft dump`), names_en_us.json / names_it_it.json (scripts/lang_names.py)
  config/oalgocraft/ages.json (dimension and namespace Ages)

What a Codex quest is:
  Workshop  craft an item. Its Age is the earliest Age in which the item AND every ingredient of its cheapest recipe
            are unlocked; it depends on the Codex quests of its ingredients (crafting tree), else on the chapter entry.
  Resources gather a raw material, gem, ingot or dust.
  Bestiary  defeat hostile creatures (bosses once, others five times).
  Atlas     discover a biome that the dimension's generator can really place.
  Landmarks locate a structure.
Every Codex quest is optional and every chapter entry depends on the Age's entry quest (aNN_start), so the Codex
never blocks or bypasses Age progression and stays hidden until that Age begins. Decorative variants (colours, wood
types, stairs/slabs/walls...) are collapsed to one quest per family; technical, creative-only and hidden items are
dropped. Dependencies only point from a lower crafting depth to a higher one, so the graph is acyclic.
"""
from __future__ import annotations

import collections
import glob
import hashlib
import json
import lzma
import re
from collections import defaultdict
import sys
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "_build" / "registry"
OUT = ROOT / "quests" / "codex"
AGES_JSON = ROOT / "config" / "oalgocraft" / "ages.json"
sys.path.insert(0, str(ROOT / "scripts"))
from gen_quests import AGE_TITLES, AGE_TITLES_IT  # noqa: E402
import structure_ages  # noqa: E402

COLORS = ["light_blue", "light_gray", "white", "orange", "magenta", "yellow", "lime", "pink", "gray", "cyan",
          "purple", "blue", "brown", "green", "red", "black"]
WOODS = ["dark_oak", "oak", "spruce", "birch", "jungle", "acacia", "mangrove", "cherry", "bamboo", "crimson", "warped",
         "pale_oak"]
SHAPES = ["_stairs", "_slab", "_vertical_slab", "_wall", "_fence_gate", "_fence", "_button", "_pressure_plate",
          "_door", "_trapdoor", "_hanging_sign", "_wall_sign", "_sign", "_carpet", "_pane", "_banner", "_bed",
          "_candle", "_shulker_box", "_concrete_powder", "_concrete", "_terracotta", "_glazed_terracotta", "_wool",
          "_stained_glass", "_dye", "_bricks", "_tiles", "_pillar", "_chiseled", "_polished", "_smooth", "_cut",
          "_mosaic", "_post", "_beam", "_boards", "_shingles", "_planks", "_log", "_wood", "_leaves", "_sapling"]
TECHNICAL = re.compile(r"(spawn_egg|debug|creative|_test|test_|dummy|placeholder|technical|command_block|"
                       r"structure_block|structure_void|jigsaw|barrier|knowledge_book|_fake|^fake_|missing|"
                       r"guide_book|manual$|_icon$|^icon_|filled_map|written_book|empty_map|potion$|tipped_arrow|"
                       r"enchanted_book|light$|petrified_oak_slab)")
HIDDEN_TAGS = {"c:hidden_from_recipe_viewers", "minecraft:creative_only",
               "almostunified:hide"}   # items Almost Unified replaces by its target (scripts/gen_unify.py)
MAX_DEPS = 3
WORKSHOP_CHAPTER = 90      # quests per Workshop chapter before it is split
OWN_CHAPTER_MIN = 18       # a mod with at least this many Workshop quests in an Age gets its own chapter


def stable_id(key: str) -> int:
    raw = int.from_bytes(hashlib.sha256(("oalgocraft:" + key).encode()).digest()[:8], "big") & 0x7FFFFFFFFFFFFFFF
    return raw or 1


def _read_reg_text(name: str, root: Path = REG) -> str | None:
    p = root / name
    if p.is_file():
        return p.read_text(encoding="utf-8")
    xz = ROOT / "ci" / "registry" / (name + ".xz")
    if xz.is_file():
        with lzma.open(xz, "rt", encoding="utf-8") as fh:
            return fh.read()
    return None


def tsv(name):
    text = _read_reg_text(name)
    if text is None:
        raise SystemExit(f"missing {REG / name} and ci/registry/{name}.xz - run /oalgocraft dump")
    rows = text.splitlines()
    head = rows[0].split("\t")
    return [dict(zip(head, r.split("\t"))) for r in rows[1:] if r]


def clean(s: str) -> str:
    s = re.sub(r"§.", "", s).replace("&", " and ").replace("{", "(").replace("}", ")")
    return re.sub(r"\s+", " ", s).strip()


class Data:
    def __init__(self):
        self.age = {r["item"]: int(r["age"]) for r in tsv("item_ages.tsv")}
        self.tags = {r["item"]: set(filter(None, r.get("tags", "").split(","))) for r in tsv("item_tags.tsv")}
        self.recipes = collections.defaultdict(list)
        self.uses = collections.Counter()
        for r in tsv("recipes.tsv"):
            ing = [i for i in r.get("ingredients", "").split(",") if i and i != "minecraft:air"]
            self.recipes[r["result"]].append((r["type"], ing))
            for i in set(ing):
                self.uses[i] += 1
        self.entities = tsv("entity_types.tsv")
        self.dim_biomes = collections.defaultdict(set)
        for r in tsv("dimension_biomes.tsv"):
            self.dim_biomes[r["dimension"]].add(r["biome"])
        self.structures = [l.strip() for l in (_read_reg_text("structures.txt") or "").splitlines() if l.strip()]
        self.structure_dims = structure_ages.load_registry() or {}
        self.structure_rules = structure_ages.StructureRules()
        en_text = _read_reg_text("names_en_us.json")
        it_text = _read_reg_text("names_it_it.json")
        if en_text is None or it_text is None:
            raise SystemExit(f"missing {REG / 'names_en_us.json'} / names_it_it.json - run python scripts/lang_names.py")
        self.en = json.loads(en_text)
        self.it = json.loads(it_text)
        cfg = json.loads(AGES_JSON.read_text(encoding="utf-8"))
        self.ns_age = cfg.get("namespaces", {})
        self.dim_age = {d: int(a) for d, a in cfg.get("dimensions", {}).items()}
        self.dim_age.setdefault("minecraft:overworld", 1)
        self.ns_dim_age = {}
        for d, a in self.dim_age.items():
            ns = d.split(":")[0]
            if ns != "minecraft":
                self.ns_dim_age[ns] = min(a, self.ns_dim_age.get(ns, 99))
        self.mod_names = mod_display_names()

    def name(self, kind, rid):
        ns, path = rid.split(":", 1)
        keys = [f"{k}.{ns}.{path.replace('/', '.')}" for k in kind]
        en = next((self.en[k] for k in keys if k in self.en), None)
        if not en:
            return None, None
        it = next((self.it[k] for k in keys if k in self.it), en)
        return clean(en), clean(it)


def mod_display_names():
    out = {"minecraft": "Minecraft", "c": "Common"}
    for jar in glob.glob(str(ROOT / "mods" / "*.jar")):
        try:
            with zipfile.ZipFile(jar) as z:
                toml = z.read("META-INF/neoforge.mods.toml").decode("utf-8", "replace")
        except (KeyError, zipfile.BadZipFile, OSError):
            continue
        for block in re.split(r"\[\[mods\]\]", toml)[1:]:
            mid = re.search(r'modId\s*=\s*"([^"]+)"', block)
            name = re.search(r'displayName\s*=\s*"([^"]+)"', block)
            if mid and name and "${" not in name.group(1):
                out.setdefault(mid.group(1), clean(name.group(1)))
    out.update(MOD_DISPLAY_OVERRIDES)
    return out


def family(item: str) -> str:
    ns, path = item.split(":", 1)
    p = path
    for c in COLORS:
        p = re.sub(rf"(^|_){c}(_|$)", r"\1\2", p)
    for w in WOODS:
        p = re.sub(rf"(^|_){w}(_|$)", r"\1\2", p)
    return ns + ":" + re.sub(r"_+", "_", p).strip("_")


def is_shape_variant(path: str) -> bool:
    return any(path.endswith(s) for s in ("_stairs", "_slab", "_vertical_slab", "_wall", "_fence_gate", "_fence",
                                          "_button", "_pressure_plate", "_carpet", "_pane", "_wall_sign",
                                          "_hanging_sign", "_post", "_beam"))


# Workshop selection ----------------------------------------------------------------------------------------------
# A Codex quest is worth having when the item matters to play: other recipes use it, or it is gear, food or a machine.
# Furniture and building-block mods add hundreds of look-alike items; each keeps a small showcase per Age.
DECOR_MODS = re.compile(r"^(cluttered|mcw[a-z]*|dramaticdoors|createdeco|framedblocks|chipped|rechiseled|handcrafted|"
                        r"another_furniture|macaw[a-z_]*|furniture|decorative_blocks|connectedglass|everycomp|"
                        r"create_things_and_misc|beautify|supplementaries_squared|twigs|buildersaddition|"
                        r"absentbydesign|blockus|create_connected_deco)$")
GEAR_TAGS = {"c:tools", "c:armors", "c:foods", "c:tools/melee_weapon", "c:tools/ranged_weapon", "c:tools/shield",
             "minecraft:swords", "minecraft:axes", "minecraft:pickaxes", "minecraft:shovels", "minecraft:hoes",
             "minecraft:head_armor", "minecraft:chest_armor", "minecraft:leg_armor", "minecraft:foot_armor",
             "curios:ring", "curios:necklace", "curios:charm", "curios:belt", "curios:back", "curios:hands",
             "c:tools/wrench", "c:tools/bow", "c:tools/crossbow", "c:tools/fishing_rod", "c:tools/brush"}
MACHINE_WORDS = re.compile(r"(machine|generator|furnace|smelter|crusher|press|mixer|assembler|factory|reactor|"
                           r"turbine|engine|altar|pedestal|infuser|enchanter|cauldron|forge|anvil|grinder|"
                           r"pump|tank|battery|cell|drive|controller|terminal|interface|crafter|workbench|table|"
                           r"wand|staff|spell|focus|ring|amulet|charm|backpack|jetpack|upgrade|module|core|"
                           r"circuit|processor|capacitor|motor|drill|saw|deployer|centrifuge|separator)")
NATURAL_TAGS = {"minecraft:logs", "minecraft:saplings", "minecraft:leaves", "minecraft:flowers", "c:crops",
                "c:seeds", "c:eggs", "c:mushrooms", "c:ores", "c:raw_materials", "minecraft:sand", "c:sands",
                "c:gravels", "c:stones", "c:cobblestones", "minecraft:dirt", "c:fruits", "c:vegetables",
                "c:bones", "c:feathers", "c:leathers", "c:strings", "c:slime_balls", "c:ender_pearls"}
MOD_SHARE = 0.40      # each mod keeps this share of its Workshop items per Age ...
MOD_FLOOR = 10        # ... but at least this many ...
MOD_CEIL = 70         # ... and at most this many
DECOR_PER_AGE = 6
CORE_USES = 4         # an item used by this many recipes is always kept: it is a real intermediate


def item_score(item: str, d) -> float:
    path = item.split(":", 1)[1]
    tags = d.tags.get(item, set())
    s = min(d.uses[item], 40) * 2.0
    if tags & GEAR_TAGS or any(t.startswith(("c:tools", "c:armors", "curios:")) for t in tags):
        s += 12
    if MACHINE_WORDS.search(path):
        s += 8
    if "c:foods" in tags or any(t.startswith("c:foods") for t in tags):
        s += 5
    return s - len(path) / 100.0     # ties: shorter, more generic ids first


def select_workshop(workshop: set[str], craft_age: dict, d) -> set[str]:
    groups = defaultdict(list)
    for item in workshop:
        groups[(craft_age[item], item.split(":", 1)[0])].append(item)
    keep = set()
    for (age, ns), items in groups.items():
        items.sort(key=lambda i: (-item_score(i, d), i))
        if DECOR_MODS.match(ns):
            cap = DECOR_PER_AGE
        else:
            cap = max(MOD_FLOOR, min(MOD_CEIL, round(len(items) * MOD_SHARE)))
        keep.update(items[:cap])
        keep.update(i for i in items[cap:] if d.uses[i] >= CORE_USES and not DECOR_MODS.match(ns))
    return keep


# Landmarks: structure sets register one id per size, biome and numbered variant; one quest per family is enough.
MINOR_STRUCTURE = re.compile(r"(^|_)(rock|rocks|boulder|road_sign|sign|lamp_?post|patch|pile|bush|log|stump|"
                             r"pillar|obelisk|well|grave|tombstone|campfire|haybale|cart|tent|fossil|geode|"
                             r"spike|stone|debris|crater)(_|$)")
LANDMARK_NOISE = re.compile(r"(^|_)(small|medium|large|big|huge|tiny|mini|normal|overworld|nether|end|"
                            r"plains|desert|savanna|taiga|snowy|snow|ice|icy|jungle|swamp|mangrove|badlands|"
                            r"mesa|mushroom|mushroom_fields|beach|ocean|deep|warm|cold|lukewarm|frozen|forest|"
                            r"dark|birch|oak|spruce|acacia|cherry|bamboo|mountain|hills|river|meadow|grove|"
                            r"crimson|warped|basalt|soul|sand|red|variant|var|v|alt|type|style|ruined)(?=_|$)")


# Creatures that only exist as someone's summon, clone, sub-part, or technical variant cannot be hunted normally.
SUMMONED = re.compile(r"(servant|lackey|controlled|summoned|minion|_ally|^ally_|familiar|clone|illusion|"
                      r"phantom_?spirit|spectral|_projectile|_bolt|_spell|tamed|companion|decoy|totem_|"
                      r"totemic_wall|totemic_bomb|guardian_wither|pile_of_bones|riding_felsteed|"
                      r"lord_pumpkinhead_head|missionary_raider|_not_despawn|_copy$|_withouta?_horse|"
                      r"_stage_2$|_head$|_part$|_tentacle$|_fireball$|_left$|_right$)")
BESTIARY_EXCLUDE_EXACT = {
    "goety:black_wolf",        # duplicate of goety:hostile_black_wolf
    "goety:redstone_golem",    # duplicate of goety:hostile_redstone_golem
}
KNOWN_BOSSES = {
    "draconicevolution:draconic_guardian",
    "aquamirae:captain_cornelia",
    "legendary_monsters:overgrown_colossus",
    "legendary_monsters:ancient_guardian",
    "legendary_monsters:withered_abomination",
    "legendary_monsters:frostbitten_golem",
    "bloxysstructures:inferno_hydra",
    "bloxysstructures:mushroom_king",
    "bloxysstructures:quantum_guardian",
}
ENTITY_AGE_OVERRIDES = {
    "legendary_monsters:overgrown_colossus": 9,
}
MOD_DISPLAY_OVERRIDES = {
    "cataclysm": "Cataclysm",
    "mes": "Moog's End Structures",
    "mvs": "Moog's Voyager Structures",
    "trek": "Trek",
    "nova_structures": "Nova Structures",
    "towns_and_towers": "Towns and Towers",
    "legendary_monsters": "Legendary Monsters",
    "battle_towers": "Battle Towers",
    "nuclearcraftneohaul": "NuclearCraft: Neohaul",
    "celestech": "CelesTech",
}
UNPACK_SUFFIXES = ("_block", "_sack", "_crate", "_slab", "_wall", "_stairs", "_gear", "_bale")


def _recipe_penalty(item: str, rtype: str, ing: list[str]) -> int:
    """Penalize reverse block/slab/sack->base unpack recipes so forward crafting/smelting routes win."""
    if len(ing) == 1:
        src = ing[0].split(":", 1)[-1]
        dst = item.split(":", 1)[-1]
        if any(src.endswith(s) for s in UNPACK_SUFFIXES) and not any(dst.endswith(s) for s in UNPACK_SUFFIXES):
            return 1
    return 0


def _age_chapter_icon(kind: str, age: int, default_icon: str) -> str:
    if kind == "resources" and age < 5:
        return {1: "minecraft:flint", 2: "minecraft:coal", 3: "minecraft:copper_ingot", 4: "bronze:bronze_ingot"}[age]
    if kind == "bestiary" and age < 5:
        return "minecraft:wooden_sword" if age == 1 else "minecraft:stone_sword"
    return default_icon
DUNGEON_WORDS = re.compile(r"(dungeon|castle|fortress|keep|citadel|stronghold|catacomb|crypt|tomb|lair|sanctum|"
                           r"arena|labyrinth|maze|temple|monastery|cathedral|ziggurat|pyramid|mineshaft|prison|"
                           r"vault|bastion|outpost|fort|tower|blimp|airship)")


def landmark_family(s: str) -> str:
    ns, path = s.split(":", 1)
    p = re.sub(r"(_?\d+)+$", "", path.replace("/", "_"))
    q = LANDMARK_NOISE.sub("", p)
    q = re.sub(r"_+", "_", q).strip("_")
    return ns + ":" + (q or p)


def landmark_age(s: str, rules, dims, dim_age) -> int:
    """A Landmarks quest sits in the Age the player can first locate and enter the structure: its Age in ages.json
    "structures" (enforced in game by the core mod's StructureGate), and no earlier than the dimension it generates
    in. Without a registry dump of the dimensions, the dimension is guessed from the id."""
    if dims is None or not dims:
        ns, path = s.split(":", 1)
        dims = []
        if re.search(r"nether|bastion|fortress|crimson|warped|basalt", path):
            dims.append("minecraft:the_nether")
        elif re.search(r"(^|_|/)end(_|/|$)|end_city", path):
            dims.append("minecraft:the_end")
        else:
            own = [dm for dm in dim_age if dm.split(":")[0] == ns]
            dims = own or ["minecraft:overworld"]
    return min(rules.effective_age(s, dims), 16)


def _hidden_duplicate_gear() -> set[str]:
    """Return duplicate tool/armor/weapon IDs disabled and hidden in kubejs/client_scripts/jei_cleanup.js."""
    p = ROOT / "kubejs" / "client_scripts" / "jei_cleanup.js"
    if not p.is_file():
        return set()
    m = re.search(r"var\s+hiddenDuplicateGear\s*=\s*\[(.*?)\];", p.read_text(encoding="utf-8"), re.S)
    if not m:
        return set()
    return set(re.findall(r"['\"]([a-z0-9_]+:[a-z0-9_/.]+)['\"]", m.group(1)))


# ----------------------------------------------------------------------------------------------------------------
def build(d: Data):
    hidden_gear = _hidden_duplicate_gear()
    items_ok = {}
    for item, age in d.age.items():
        if age < 1 or ":" not in item:
            continue
        ns, path = item.split(":", 1)
        if item in hidden_gear or TECHNICAL.search(path) or d.tags.get(item, set()) & HIDDEN_TAGS:
            continue
        en, it = d.name(("item", "block"), item)
        if not en:
            continue
        items_ok[item] = (en, it)

    # cheapest recipe per craftable item and the Age at which it can really be made
    craft_age, chosen = {}, {}
    for item in items_ok:
        best = None
        for rtype, ing in d.recipes.get(item, []):
            if not ing or item in ing or "minecraft:barrier" in ing:
                continue
            m_age = recipe_machine_age(rtype, d.ns_age)
            a = max([d.age.get(item, 16), m_age] + [d.age.get(i, 16) for i in ing])
            pen = _recipe_penalty(item, rtype, ing)
            if best is None or (a, pen, len(ing)) < (best[0], best[3], len(best[2])):
                best = (a, rtype, ing, pen)
        if best and best[0] <= 16:
            craft_age[item], chosen[item] = best[0], (best[1], best[2])

    # crafting depth (memoised DFS over the chosen recipes; a cycle counts as depth 0)
    depth, state = {}, {}

    def dep(item):
        if item in depth:
            return depth[item]
        if state.get(item) == 1 or item not in chosen:
            return 0
        state[item] = 1
        v = 1 + max((dep(i) for i in chosen[item][1]), default=0)
        state[item] = 2
        depth[item] = min(v, 60)
        return depth[item]

    for item in chosen:
        dep(item)

    # one quest per decorative family; shape variants dropped; score = how often other recipes use the item
    fam_best = {}
    for item in chosen:
        ns, path = item.split(":", 1)
        if is_shape_variant(path):
            continue
        f = family(item)
        score = (d.uses[item], -len(path))
        if f not in fam_best or score > fam_best[f][0]:
            fam_best[f] = (score, item)
    workshop = {it for _, it in fam_best.values()}

    gather = {}
    for item, (en, it) in items_ok.items():
        t = d.tags.get(item, set())
        kind = ("c:raw_materials" in t and 8) or ("c:gems" in t and 4) or ("c:ingots" in t and 8) or ("c:dusts" in t and 8)
        if kind and not is_shape_variant(item.split(":", 1)[1]):
            gather[item] = (d.age[item], kind)

    workshop -= set(gather)   # raw materials are gathered, not "crafted" from nuggets or blocks
    # Items unlocked Ages before any recipe can make them are found, not crafted (logs, mob drops, crops):
    # a "Craft" quest for them would sit in the wrong Age and teach the wrong route.
    workshop = {i for i in workshop if craft_age[i] - d.age.get(i, craft_age[i]) < 3
                and not d.tags.get(i, set()) & NATURAL_TAGS}
    workshop = select_workshop(workshop, craft_age, d)
    quests = []

    def add(q):
        quests.append(q)

    for item in sorted(workshop):
        en, it = items_ok[item]
        rtype, ing = chosen[item]
        ing_names = []
        for i in dict.fromkeys(ing):
            n = items_ok.get(i) or d.name(("item", "block"), i)
            if n and n[0]:
                ing_names.append(n)
        station = rtype.split(":")[-1].replace("_", " ")
        station_it = translate_station_it(station)
        it_label = localize_noun_it(it, "workshop") if it == en else it
        en_d = [f"Make {en} ({station}).",
                ("From: " + ", ".join(n[0] for n in ing_names[:6])) if ing_names else "Check the recipe viewer for the recipe."]
        it_d = [f"Crea {it_label} ({station_it}).",
                ("Ingredienti: " + ", ".join((localize_noun_it(n[1], "workshop") if n[1] == n[0] else n[1]) for n in ing_names[:6])) if ing_names else "Controlla la ricetta nel visualizzatore."]
        add({"kind": "workshop", "key": "cx_w_" + re.sub(r"[^a-z0-9]+", "_", item), "age": craft_age[item],
             "ns": item.split(":")[0], "item": item, "title": f"Craft: {en}", "title_it": f"Crea: {it_label}",
             "description": en_d, "description_it": it_d, "depth": depth.get(item, 1),
             "ingredients": list(dict.fromkeys(ing)), "tasks": [{"type": "item", "item": item, "count": 1}],
             "rewards": [{"type": "xp", "amount": 4 + 2 * craft_age[item]}]})
    for item, (age, count) in sorted(gather.items()):
        en, it = items_ok[item]
        it_label = localize_noun_it(it, "resources") if it == en else it
        add({"kind": "resources", "key": "cx_g_" + re.sub(r"[^a-z0-9]+", "_", item), "age": age,
             "ns": item.split(":")[0], "item": item, "title": f"Gather: {en}", "title_it": f"Raccogli: {it_label}",
             "description": [f"Collect {count} {en}.", "Raw materials feed every recipe of this Age."],
             "description_it": [f"Raccogli {count} {it_label}.", "Le materie prime alimentano le ricette di questa Età."],
             "depth": 0, "ingredients": [], "tasks": [{"type": "item", "item": item, "count": count}],
             "rewards": [{"type": "xp", "amount": 5 + 2 * age}]})

    MC_ENTITY_AGE = {"blaze": 6, "ghast": 6, "wither_skeleton": 6, "piglin_brute": 6, "hoglin": 6, "zoglin": 6,
                     "magma_cube": 6, "piglin": 6, "zombified_piglin": 6, "wither": 6, "shulker": 10,
                     "endermite": 10, "ender_dragon": 10, "warden": 11, "elder_guardian": 3, "evoker": 2,
                     "ravager": 1, "vindicator": 2, "pillager": 2, "vex": 2, "breeze": 5, "bogged": 2}
    for e in d.entities:
        eid = e["entity"]
        ns, path = eid.split(":", 1)
        if e.get("category") != "monster" or e.get("summonable") != "true":
            continue
        en, it = d.name(("entity",), eid)
        if not en or TECHNICAL.search(path) or SUMMONED.search(path) or eid in BESTIARY_EXCLUDE_EXACT:
            continue
        tags = set(filter(None, e.get("tags", "").split(",")))
        boss = (
            eid in KNOWN_BOSSES
            or "c:bosses" in tags
            or "forge:bosses" in tags
            or path in ("wither", "ender_dragon", "warden", "elder_guardian")
        )
        if eid in ENTITY_AGE_OVERRIDES:
            age = ENTITY_AGE_OVERRIDES[eid]
        elif ns == "minecraft":
            age = MC_ENTITY_AGE.get(path, 1)
        else:
            age = max(int(d.ns_age.get(ns, 16)), d.ns_dim_age.get(ns, 0))
        age = max(1, min(age, 16))
        count = 1 if boss else 5
        it_label = localize_noun_it(it, "bestiary") if it == en else it
        add({"kind": "bestiary", "key": "cx_k_" + re.sub(r"[^a-z0-9]+", "_", eid), "age": age, "ns": ns,
             "entity": eid, "boss": boss,
             "title": (f"Defeat {en}" if boss else f"Hunt: {en}"), "title_it": (f"Sconfiggi {it_label}" if boss else f"Caccia: {it_label}"),
             "description": [(f"Defeat {en}." if boss else f"Defeat {count} {en}."),
                             "Prepare armor and food before you go." if boss else "Hostile creatures guard the best resources."],
             "description_it": [(f"Sconfiggi {it_label}." if boss else f"Sconfiggi {count} {it_label}."),
                                "Prepara armatura e cibo prima di partire." if boss else "Le creature ostili sorvegliano le risorse migliori."],
             "depth": 0, "ingredients": [], "tasks": [{"type": "kill", "entity": eid, "count": count}],
             "rewards": [{"type": "xp", "amount": (60 + 10 * age) if boss else (8 + 3 * age)}]})

    for dim, biomes in sorted(d.dim_biomes.items()):
        if dim not in d.dim_age:
            continue
        age = d.dim_age[dim]
        dim_en = dim.split(":")[1].replace("_", " ").title()
        dim_it = DIM_IT.get(dim_en.lower(), dim_en)
        for b in sorted(biomes):
            en, it = d.name(("biome",), b)
            if not en:
                continue
            it_label = localize_noun_it(it, "atlas") if it == en else it
            add({"kind": "atlas", "key": "cx_b_" + re.sub(r"[^a-z0-9]+", "_", dim + "_" + b), "age": age,
                 "ns": b.split(":")[0], "biome": b, "dimension": dim,
                 "title": f"Discover: {en}", "title_it": f"Scopri: {it_label}",
                 "description": [f"Find the {en} biome ({dim_en}).", "Nature's Compass can point the way."],
                 "description_it": [f"Trova il bioma {it_label} ({dim_it}).", "La Bussola della Natura può indicarti la strada."],
                 "depth": 0, "ingredients": [], "tasks": [{"type": "biome", "biome": b}],
                 "rewards": [{"type": "xp", "amount": 15 + 3 * age}]})

    seen_landmark = set()
    for s in sorted(d.structures, key=lambda x: (len(x), x)):
        ns, path = s.split(":", 1)
        if TECHNICAL.search(path) or MINOR_STRUCTURE.search(path.split("/")[-1]):
            continue
        lkey = landmark_family(s)
        if lkey in seen_landmark:
            continue
        seen_landmark.add(lkey)
        age = landmark_age(s, d.structure_rules, d.structure_dims.get(s), d.dim_age)
        words = lkey.split(":", 1)[1].split("_")
        en = clean(" ".join(w for i, w in enumerate(words) if i == 0 or w != words[i - 1]).title())
        it_label = localize_noun_it(en, "landmarks")
        mod = d.mod_names.get(ns, ns)
        add({"kind": "landmarks", "key": "cx_s_" + re.sub(r"[^a-z0-9]+", "_", s), "age": age, "ns": ns, "structure": s,
             "title": f"Locate: {en}", "title_it": f"Trova: {it_label}",
             "description": [f"Find a {en} ({mod}).", "Explorer's Compass can locate structures."],
             "description_it": [f"Trova la struttura {it_label} ({mod}).", "La Bussola dell'Esploratore può localizzarla."],
             "depth": 0, "ingredients": [], "tasks": [{"type": "structure", "structure": s}],
             "rewards": [{"type": "xp", "amount": 25 + 4 * age}]})
    titles = collections.Counter(q["title"] for q in quests)
    for q in quests:
        if titles[q["title"]] > 1:
            mod = d.mod_names.get(q["ns"], q["ns"])
            q["title"] += f" ({mod})"
            q["title_it"] += f" ({mod})"
    return quests


def organise(quests, d: Data):
    """Split quests into chapters per Age and wire dependencies; returns {age: [chapter dict]}."""
    by_item = {q["item"]: q for q in quests if q["kind"] in ("workshop", "resources")}
    ages = collections.defaultdict(list)
    for q in quests:
        ages[q["age"]].append(q)
    out = {}
    for age in range(1, 17):
        qs = ages.get(age, [])
        chapters = []
        work = [q for q in qs if q["kind"] == "workshop"]
        per_ns = collections.defaultdict(list)
        for q in work:
            per_ns[q["ns"]].append(q)
        small = []
        for ns in sorted(per_ns, key=lambda n: (-len(per_ns[n]), n)):
            if len(per_ns[ns]) >= OWN_CHAPTER_MIN:
                lst = sorted(per_ns[ns], key=lambda q: (q["depth"], q["key"]))
                for part in range(0, len(lst), WORKSHOP_CHAPTER):
                    chunk = lst[part:part + WORKSHOP_CHAPTER]
                    suffix = f" {part // WORKSHOP_CHAPTER + 1}" if len(lst) > WORKSHOP_CHAPTER else ""
                    name = d.mod_names.get(ns, ns)
                    chapters.append({"slug": f"w_{ns}_{part // WORKSHOP_CHAPTER}", "title": f"Workshop: {name}{suffix}",
                                     "title_it": f"Officina: {name}{suffix}", "icon": chunk[-1]["item"], "quests": chunk})
            else:
                small += per_ns[ns]
        small.sort(key=lambda q: (q["ns"], q["depth"], q["key"]))
        for part in range(0, len(small), WORKSHOP_CHAPTER):
            chunk = small[part:part + WORKSHOP_CHAPTER]
            n = part // WORKSHOP_CHAPTER + 1
            chapters.append({"slug": f"w_misc_{n}", "title": f"Workshop: Miscellany {n}", "title_it": f"Officina: Varie {n}",
                             "icon": chunk[0]["item"], "quests": chunk})
        for kind in KIND_CHAPTERS:
            chapters += kind_chapters(kind, [q for q in qs if q["kind"] == kind], age=age)
        for ch in chapters:
            wire(age, ch, by_item)
        out[age] = chapters
    return out


KIND_CHAPTERS = {"resources": ("Resources", "Risorse", "minecraft:raw_iron"),
                 "bestiary": ("Bestiary", "Bestiario", "minecraft:iron_sword"),
                 "atlas": ("Atlas", "Atlante", "minecraft:compass"),
                 "landmarks": ("Landmarks", "Luoghi notevoli", "minecraft:map")}


def kind_chapters(kind, quests, age: int = 5):
    """One Age's Resources/Bestiary/Atlas/Landmarks quests in chapters of at most WORKSHOP_CHAPTER."""
    en, it, icon = KIND_CHAPTERS[kind]
    icon = _age_chapter_icon(kind, age, icon)
    lst = sorted(quests, key=lambda q: (q["ns"], q["key"]))
    chapters = []
    for part in range(0, len(lst), WORKSHOP_CHAPTER):
        chunk = lst[part:part + WORKSHOP_CHAPTER]
        suffix = f" {part // WORKSHOP_CHAPTER + 1}" if len(lst) > WORKSHOP_CHAPTER else ""
        chapters.append({"slug": f"{kind}_{part // WORKSHOP_CHAPTER}", "title": en + suffix, "title_it": it + suffix,
                         "icon": icon, "quests": chunk})
    return chapters


def wire(age, ch, by_item):
    """Add the chapter's entry quest and every quest's dependencies (ingredients, else the entry)."""
    root_key = f"cx_a{age:02d}_{ch['slug']}_entry"
    root = {"kind": "entry", "key": root_key, "age": age, "title": f"{ch['title']}",
            "title_it": ch["title_it"], "description": [f"{AGE_TITLES[age - 1]} Codex: {ch['title']}.",
                                                        "Every quest here is optional and gives experience."],
            "description_it": [f"Codice dell'{AGE_TITLES_IT[age - 1]}: {ch['title_it']}.",
                               "Ogni missione qui è facoltativa e dà esperienza."],
            "tasks": [{"type": "checkmark"}], "rewards": [], "depends_on": [f"a{age:02d}_start"],
            "icon": ch["icon"], "depth": -1}
    in_chapter = {q["key"] for q in ch["quests"]}
    for q in ch["quests"]:
        deps = []
        for i in q.get("ingredients", []):
            dq = by_item.get(i)
            if dq and dq["age"] <= age and dq["key"] != q["key"] and dq["depth"] < q["depth"] and dq["key"] not in deps:
                deps.append(dq["key"])
        deps = sorted(deps, key=lambda k: (k not in in_chapter, k))[:MAX_DEPS]
        q["depends_on"] = deps or [root_key]
        q["icon"] = q.get("item") or {"bestiary": "minecraft:iron_sword", "atlas": "minecraft:compass",
                                      "landmarks": "minecraft:map"}.get(q["kind"], "minecraft:book")
    ch["quests"] = [root] + ch["quests"]


# ----------------------------------------------------------------------------------------------------------------
# Machine-Age gating, Italian station & noun localization, and Age-safe Codex bonus rewards
CREATE_MECHANICAL_STATIONS = {
    "haunting", "splashing", "seething", "sanding", "sandpaper_polishing", "crushing", "milling",
    "pressing", "deploying", "compacting", "hydraulic_compacting", "filling", "emptying",
    "mechanical_crafting", "sequenced_assembly", "basin_fermenting", "item_application",
}
CREATE_NAMESPACES = {
    "create", "createaddition", "dndesires", "createmetallurgy", "create_central_kitchen",
    "createbigcannons", "create_connected", "vintageimprovements",
}


def recipe_machine_age(rtype: str, ns_age: dict[str, int]) -> int:
    """Earliest Age at which the crafting station/machine for `rtype` is actually available."""
    ns, rpath = rtype.split(":", 1) if ":" in rtype else ("minecraft", rtype)
    if ns == "minecraft":
        if rpath in ("smithing", "smithing_transform", "smithing_trim"):
            return 4
        if rpath in ("blasting", "smoking"):
            return 2
        return 1
    base = int(ns_age.get(ns, 1))
    if ns in CREATE_NAMESPACES or (rpath in CREATE_MECHANICAL_STATIONS and ns != "farmersdelight"):
        base = max(base, 8)
    return max(1, min(base, 16))


STATION_IT = {
    "crafting": "fabbricazione",
    "crafting shaped": "fabbricazione",
    "crafting shapeless": "fabbricazione",
    "crafting table recipe": "banco da lavoro",
    "smelting": "fusione",
    "blasting": "fusione in altoforno",
    "smoking": "affumicatura",
    "campfire cooking": "cottura sul falò",
    "stonecutting": "tagliapietre",
    "smithing": "forgiatura",
    "smithing transform": "forgiatura",
    "extreme smithing recipe": "forgiatura estrema",
    "haunting": "infestazione",
    "pressing": "pressatura",
    "mixing": "miscelazione",
    "compacting": "compattazione",
    "hydraulic compacting": "compattazione idraulica",
    "crushing": "frantumazione",
    "milling": "macinazione",
    "splashing": "lavaggio",
    "deploying": "assemblaggio",
    "cutting": "taglio",
    "cutting board": "tagliere",
    "woodcutting": "falegnameria",
    "wire cutting": "taglio cavi",
    "filling": "riempimento",
    "emptying": "svuotamento",
    "sequenced assembly": "assemblaggio sequenziale",
    "mechanical crafting": "fabbricazione meccanica",
    "sandpaper polishing": "levigatura",
    "item application": "applicazione",
    "metallurgic infusing": "infusione metallurgica",
    "enriching": "arricchimento",
    "compressing": "compressione",
    "compressor recipe": "compressore",
    "combining": "combinazione",
    "infusion": "infusione",
    "alloy smelting": "fusione lega",
    "energizing": "energizzazione",
    "cooking": "cottura",
    "pot cooking": "cottura in pentola",
    "stove": "fornello",
    "roaster": "tostatore",
    "enchanting apparatus": "apparato di incantamento",
    "enchanting": "incantamento",
    "imbuement": "impregnazione",
    "ritual": "rituale",
    "fusion crafting": "fabbricazione a fusione",
    "worktable": "tavolo da lavoro",
    "mixingcauldron": "calderone alchemico",
    "cauldron": "calderone",
    "cauldron brewing": "distillazione in calderone",
    "crucible": "crogiolo",
    "cursed infuser": "infusore maledetto",
    "freezing": "congelamento",
    "inscriber": "incisore",
    "wine fermentation": "fermentazione del vino",
    "apple fermenting": "fermentazione delle mele",
    "fermenting": "fermentazione",
    "basin fermenting": "fermentazione in vasca",
    "apple mashing": "pigiatura delle mele",
    "keg pouring": "spillatura",
    "cheese": "caseificazione",
    "charging": "carica",
    "sanding": "sabbiatura",
    "hammering": "martellatura",
    "rolling": "laminazione",
    "vat": "vasca di reazione",
    "spirit fire": "fuoco spirituale",
    "spirit trade": "scambio spirituale",
    "seething": "ebollizione",
    "mincer": "tritacarne",
    "poison recipe": "ricetta alchemica",
    "crafting bowl": "ciotola da cucina",
    "drying rack": "essiccatoio",
    "pulverize": "polverizzazione",
    "dragon breathing": "soffio di drago",
    "ending": "infusione dell'End",
    "palm bar mixing": "miscelazione",
    "clibano combustion": "combustione nel Clibano",
    "compression molding": "stampaggio a compressione",
    "winding": "avvolgimento",
    "painting": "verniciatura",
    "magnetization": "magnetizzazione",
    "reprocessor": "riprocessatore",
    "soul extraction": "estrazione d'anima",
    "awakening": "risveglio",
    "amethyst bless": "benedizione d'ametista",
    "miner": "estrazione",
    "red dye blowing": "soffiatura colorata",
    "blue dye blowing": "soffiatura colorata",
    "light blue dye blowing": "soffiatura colorata",
    "magenta dye blowing": "soffiatura colorata",
}

DIM_EN = {
    "age07": "Arcane Realm",
    "age09": "Voltaic Realm",
    "age13": "Celestial Realm",
    "age14": "Fractured Realm",
    "age15": "Oblivion",
    "age16": "Singularity",
    "earth orbit": "Earth Orbit",
    "moon orbit": "Moon Orbit",
    "mars orbit": "Mars Orbit",
    "venus orbit": "Venus Orbit",
    "mercury orbit": "Mercury Orbit",
    "glacio orbit": "Glacio Orbit",
}

DIM_IT = {
    "overworld": "Overworld",
    "the nether": "Nether",
    "the end": "End",
    "the aether": "Aether",
    "the bumblezone": "Bumblezone",
    "twilight forest": "Foresta del Crepuscolo",
    "undergarden": "Undergarden",
    "otherside": "Otherside",
    "starlight": "Starlight",
    "moon": "Luna",
    "mars": "Marte",
    "venus": "Venere",
    "mercury": "Mercurio",
    "glacio": "Glacio",
    "adventure realm": "Reame dell'Avventura",
    "pocket dimension": "Dimensione Tascabile",
    "age07": "Regno Arcano",
    "age09": "Regno Voltaico",
    "age13": "Regno Celeste",
    "age14": "Regno Fratturato",
    "age15": "Oblio",
    "age16": "Singolarità",
    "earth orbit": "Orbita Terrestre",
    "moon orbit": "Orbita Lunare",
    "mars orbit": "Orbita di Marte",
    "venus orbit": "Orbita di Venere",
    "mercury orbit": "Orbita di Mercurio",
    "glacio orbit": "Orbita di Glacio",
}

# Clean Italian noun glossary for common modded structure, biome, mob/boss, and material words
# when a mod lacks an it_it translation (applied case-preserving on whole words outside parenthetical mod tags).
IT_PHRASES = [
    ("ancient city", "Città Antica"),
    ("dark forest", "Foresta Oscura"),
    ("flower forest", "Foresta Fiorita"),
    ("bamboo jungle", "Giungla di Bambù"),
    ("ice spikes", "Picchi di Ghiaccio"),
    ("mushroom fields", "Campi di Funghi"),
    ("soul sand valley", "Valle di Sabbia delle Anime"),
    ("crimson forest", "Foresta Cremisi"),
    ("warped forest", "Foresta Distorta"),
    ("basalt deltas", "Delta di Basalto"),
    ("end city", "Città dell'End"),
    ("nether fortress", "Fortezza del Nether"),
    ("bastion remnant", "Resti di Bastione"),
    ("ocean monument", "Monumento Oceanico"),
    ("woodland mansion", "Magione della Foresta"),
    ("pillager outpost", "Avamposto dei Saccheggiatori"),
    ("trial chambers", "Camere della Prova"),
    ("desert pyramid", "Piramide del Deserto"),
    ("jungle temple", "Tempio della Giungla"),
    ("abandoned mineshaft", "Miniera Abbandonata"),
    ("ruined portal", "Portale in Rovina"),
    ("shipwreck", "Relitto"),
    ("watch tower", "Torre di Guardia"),
    ("watchtower", "Torre di Guardia"),
    ("wizard tower", "Torre del Mago"),
    ("mage tower", "Torre del Mago"),
    ("battle tower", "Torre da Battaglia"),
    ("lighthouse", "Faro"),
    ("blacksmith", "Fucina"),
    ("windmill", "Mulino a Vento"),
    ("watermill", "Mulino ad Acqua"),
    ("graveyard", "Cimitero"),
    ("catacombs", "Catacombe"),
    ("stronghold", "Roccaforte"),
    ("mineshaft", "Miniera"),
    ("wither skeleton", "Scheletro Wither"),
    ("elder guardian", "Guardiano Antico"),
    ("ender dragon", "Drago dell'End"),
    ("iron golem", "Golem di Ferro"),
    ("ice dragon", "Drago di Ghiaccio"),
    ("fire dragon", "Drago di Fuoco"),
    ("lightning dragon", "Drago del Fulmine"),
    ("sea serpent", "Serpente Marino"),
    ("dread knight", "Cavaliere del Terrore"),
    ("raw ore", "Minerale Grezzo"),
    ("cooked meat", "Carne Cotta"),
]

IT_WORDS = {
    # Structures / landmarks
    "village": "Villaggio", "town": "Cittadina", "city": "Città", "hamlet": "Borgo",
    "castle": "Castello", "fortress": "Fortezza", "fort": "Forte", "keep": "Mastio",
    "citadel": "Cittadella", "tower": "Torre", "dungeon": "Dungeon", "crypt": "Cripta",
    "tomb": "Tomba", "temple": "Tempio", "shrine": "Santuario", "sanctuary": "Santuario",
    "sanctum": "Sacrario", "monastery": "Monastero", "cathedral": "Cattedrale",
    "abbey": "Abbazia", "church": "Chiesa", "chapel": "Cappella", "ruin": "Rovina",
    "ruins": "Rovine", "pyramid": "Piramide", "ziggurat": "Ziggurat", "labyrinth": "Labirinto",
    "maze": "Labirinto", "mansion": "Magione", "manor": "Maniero", "palace": "Palazzo",
    "house": "Casa", "cabin": "Baita", "hut": "Capanna", "cottage": "Casetta",
    "tavern": "Taverna", "inn": "Locanda", "market": "Mercato", "harbor": "Porto",
    "port": "Porto", "dock": "Molo", "bridge": "Ponte", "camp": "Accampamento",
    "outpost": "Avamposto", "bastion": "Bastione", "vault": "Camera Blindata",
    "prison": "Prigione", "arena": "Arena", "lair": "Tana", "den": "Tana", "nest": "Nido",
    "cave": "Grotta", "cavern": "Caverna", "grotto": "Grotta", "mine": "Miniera",
    "quarry": "Cava", "foundry": "Fonderia", "forge": "Fucina", "library": "Biblioteca",
    "observatory": "Osservatorio", "laboratory": "Laboratorio", "workshop": "Officina",
    "factory": "Fabbrica", "ship": "Nave", "airship": "Dirigibile", "blimp": "Dirigibile",
    "altar": "Altare", "statue": "Statua", "monument": "Monumento", "portal": "Portale",
    "well": "Pozzo", "fountain": "Fontana", "garden": "Giardino", "greenhouse": "Serra",
    "farm": "Fattoria", "barn": "Fienile", "mill": "Mulino", "bakery": "Panificio",
    # Biomes / terrain
    "forest": "Foresta", "woods": "Bosco", "woodland": "Bosco", "grove": "Boschetto",
    "jungle": "Giungla", "plains": "Pianure", "meadow": "Prato", "field": "Campo",
    "fields": "Campi", "valley": "Valle", "vale": "Valle", "canyon": "Canyon",
    "gorge": "Gola", "mountain": "Montagna", "mountains": "Montagne", "peak": "Picco",
    "peaks": "Picchi", "ridge": "Crinale", "cliff": "Scogliera", "cliffs": "Scogliere",
    "hills": "Colline", "highlands": "Altopiani", "plateau": "Altopiano",
    "desert": "Deserto", "dunes": "Dune", "oasis": "Oasi", "badlands": "Calanchi",
    "wasteland": "Landa Desolata", "wastes": "Lande", "tundra": "Tundra",
    "glacier": "Ghiacciaio", "swamp": "Palude", "marsh": "Acquitrino", "bog": "Torbiera",
    "bayou": "Palude", "wetlands": "Zone Umide", "ocean": "Oceano", "sea": "Mare",
    "river": "Fiume", "lake": "Lago", "lagoon": "Laguna", "beach": "Spiaggia",
    "coast": "Costa", "shore": "Riva", "island": "Isola", "islands": "Isole",
    "archipelago": "Arcipelago", "reef": "Barriera Corallina", "volcano": "Vulcano",
    "crater": "Cratere", "orchard": "Frutteto", "steppe": "Steppa", "savanna": "Savana",
    "prairie": "Prateria", "shrubland": "Boscaglia", "heath": "Brughiera", "moor": "Brughiera",
    # Adjectives / themes
    "ancient": "Antico", "abyssal": "Abissale", "arcane": "Arcano", "astral": "Astrale",
    "frozen": "Ghiacciato", "icy": "Ghiacciato", "snowy": "Innevato", "frost": "Gelo",
    "alpine": "Alpino", "volcanic": "Vulcanico", "molten": "Fuso", "burning": "Ardente",
    "blazing": "Fiammeggiante", "scorched": "Bruciato", "ashen": "Cinerino",
    "cursed": "Maledetto", "haunted": "Infestato", "corrupted": "Corrotto",
    "withered": "Avvizzito", "decayed": "Decaduto", "rotten": "Marcio",
    "sunken": "Sommerso", "submerged": "Sommerso", "flooded": "Allagato",
    "floating": "Fluttuante", "sky": "Celeste", "celestial": "Celeste", "lunar": "Lunare",
    "solar": "Solare", "stellar": "Stellare", "cosmic": "Cosmico", "void": "Vuoto",
    "shadow": "Ombra", "dark": "Oscuro", "deep": "Profondo", "forgotten": "Dimenticato",
    "lost": "Perduto", "hidden": "Nascosto", "secret": "Segreto", "sacred": "Sacro",
    "holy": "Sacro", "golden": "Dorato", "crystal": "Cristallo", "crystalline": "Cristallino",
    "emerald": "Smeraldo", "obsidian": "Ossidiana", "iron": "Ferro", "steel": "Acciaio",
    "bronze": "Bronzo", "copper": "Rame", "silver": "Argento", "gold": "Oro",
    "stone": "Pietra", "sand": "Sabbia", "snow": "Neve", "ice": "Ghiaccio",
    "crimson": "Cremisi", "scarlet": "Scarlatto", "azure": "Azzurro", "verdant": "Verdeggiante",
    "lush": "Rigoglioso", "wild": "Selvaggio", "toxic": "Tossico", "fungal": "Fungino",
    "mystic": "Mistico", "enchanted": "Incantato", "magical": "Magico", "eternal": "Eterno",
    "crimsonified": "Cremisi", "infested": "Infestato", "overgrown": "Invadente",
    # Mobs / bosses
    "knight": "Cavaliere", "warrior": "Guerriero", "guard": "Guardia", "guardian": "Guardiano",
    "sentinel": "Sentinella", "warden": "Custode", "watcher": "Osservatore", "hunter": "Cacciatore",
    "archer": "Arciere", "mage": "Mago", "wizard": "Mago", "warlock": "Stregone",
    "necromancer": "Negromante", "cultist": "Cultista", "priest": "Sacerdote", "shaman": "Sciamano",
    "king": "Re", "queen": "Regina", "lord": "Signore", "emperor": "Imperatore",
    "champion": "Campione", "captain": "Capitano", "chief": "Capo", "brute": "Bruto",
    "giant": "Gigante", "titan": "Titano", "colossus": "Colosso", "golem": "Golem",
    "dragon": "Drago", "wyvern": "Viverna", "hydra": "Idra", "serpent": "Serpente",
    "demon": "Demone", "fiend": "Demone", "devil": "Diavolo", "angel": "Angelo",
    "spirit": "Spirito", "ghost": "Fantasma", "wraith": "Spettro", "specter": "Spettro",
    "phantom": "Fantasma", "skeleton": "Scheletro", "zombie": "Zombi", "ghoul": "Ghoul",
    "vampire": "Vampiro", "lich": "Lich", "mummy": "Mummia", "spider": "Ragno",
    "scorpion": "Scorpione", "beetle": "Scarabeo", "wasp": "Vespa", "hornet": "Calabrone",
    "worm": "Verme", "slime": "Slime", "troll": "Troll", "ogre": "Orco", "goblin": "Goblin",
    "orc": "Orco", "cyclops": "Ciclope", "minotaur": "Minotauro", "gorgon": "Gorgone",
    "harpy": "Arpia", "siren": "Sirena", "griffin": "Grifone", "wolf": "Lupo", "bear": "Orso",
    "hound": "Segugio", "beast": "Bestia", "monster": "Mostro", "stalker": "Inseguitore",
    "crawler": "Strisciante", "lurker": "Agguatatore", "reaper": "Mietitore", "slayer": "Cacciatore",
    # Items / materials
    "ingot": "Lingotto", "nugget": "Pepita", "ore": "Minerale", "dust": "Polvere",
    "gem": "Gemma", "gemstone": "Gemma", "shard": "Frammento", "plate": "Piastra",
    "rod": "Barra", "gear": "Ingranaggio", "wire": "Filo", "cable": "Cavo",
    "block": "Blocco", "brick": "Mattone", "bricks": "Mattoni", "planks": "Assi",
    "sword": "Spada", "axe": "Ascia", "pickaxe": "Piccone", "shovel": "Pala", "hoe": "Zappa",
    "bow": "Arco", "crossbow": "Balestra", "shield": "Scudo", "helmet": "Elmo",
    "chestplate": "Corazza", "leggings": "Gambali", "boots": "Stivali", "armor": "Armatura",
    "ring": "Anello", "amulet": "Amuleto", "necklace": "Collana", "charm": "Talismano",
    "belt": "Cintura", "cloak": "Mantello", "cape": "Mantello", "staff": "Bastone",
    "wand": "Bacchetta", "book": "Libro", "scroll": "Pergamena", "potion": "Pozione",
    "elixir": "Elisir", "core": "Nucleo", "engine": "Motore", "generator": "Generatore",
    "furnace": "Fornace", "battery": "Batteria", "tank": "Serbatoio", "pump": "Pompa",
    "drill": "Trivella", "hammer": "Martello", "wrench": "Chiave Inglese", "compass": "Bussola",
    "cooked": "Cotto", "roasted": "Arrostito", "baked": "Al Forno", "raw": "Grezzo",
    "meat": "Carne", "stew": "Stufato", "soup": "Zuppa", "pie": "Torta", "cake": "Torta",
    "bread": "Pane", "cheese": "Formaggio", "wine": "Vino", "juice": "Succo", "tea": "Tè",
    "seed": "Seme", "seeds": "Semi", "flower": "Fiore", "sapling": "Arboscello",
}


def translate_station_it(station: str) -> str:
    s = station.strip().lower().replace("_", " ")
    if s in STATION_IT:
        return STATION_IT[s]
    if s.endswith("dye blowing"):
        return "soffiatura colorata"
    return s


_MOD_SUFFIX_RE = re.compile(r"(\s*\([^)]+\))$")
_WORD_RE = re.compile(r"\b[A-Za-z]+\b")
_IT_PHRASE_MAP = {eng.lower(): ita for eng, ita in IT_PHRASES}
_IT_PHRASE_RE = re.compile(
    r"\b(" + "|".join(re.escape(eng) for eng, _ in sorted(IT_PHRASES, key=lambda kv: -len(kv[0]))) + r")\b",
    re.IGNORECASE,
)


def _repl_it_phrase(match: re.Match) -> str:
    return _IT_PHRASE_MAP[match.group(0).lower()]


def _repl_it_word(match: re.Match) -> str:
    w = match.group(0)
    ita = IT_WORDS.get(w.lower())
    if not ita:
        return w
    if w.isupper():
        return ita.upper()
    if w[0].isupper():
        return ita[0].upper() + ita[1:]
    return ita.lower()


def localize_noun_it(text: str, kind: str = "") -> str:
    """Apply clean Italian glossary translations to untranslated English nouns (preserving parenthetical mod tags)."""
    if not text:
        return text
    # Separate optional trailing " (ModName)" suffix so mod names stay untouched.
    suffix = ""
    m = _MOD_SUFFIX_RE.search(text)
    body = text
    if m:
        suffix = m.group(1)
        body = text[:m.start()]
    out = _IT_PHRASE_RE.sub(_repl_it_phrase, body)
    out = _WORD_RE.sub(_repl_it_word, out)
    return _safe_text(out + suffix)


# Curated Age-safe bonus item rewards per Age (every item verified in ci/registry/items.txt.xz with item_age <= age).
# Format: {age: [(item_id, count), ...]}
AGE_BONUS_REWARDS: dict[int, list[tuple[str, int]]] = {
    1: [("minecraft:cooked_beef", 4), ("minecraft:torch", 8), ("minecraft:bread", 6), ("minecraft:coal", 6), ("minecraft:leather", 4)],
    2: [("minecraft:golden_carrot", 4), ("minecraft:coal", 8), ("minecraft:cooked_beef", 6), ("minecraft:honey_bottle", 2), ("minecraft:emerald", 2)],
    3: [("minecraft:copper_ingot", 6), ("minecraft:golden_carrot", 6), ("minecraft:prismarine_crystals", 4), ("minecraft:lapis_lazuli", 6), ("minecraft:emerald", 2)],
    4: [("bronze:bronze_ingot", 4), ("minecraft:ender_pearl", 2), ("minecraft:golden_apple", 1), ("minecraft:redstone", 8), ("minecraft:emerald", 3)],
    5: [("minecraft:iron_ingot", 6), ("aether:ambrosium_shard", 6), ("oalgocraft:wrought_iron_ingot", 4), ("minecraft:diamond", 2), ("aether:zanite_gemstone", 2)],
    6: [("minecraft:quartz", 8), ("minecraft:blaze_powder", 3), ("mekanism:ingot_steel", 4), ("minecraft:glowstone_dust", 8), ("minecraft:netherite_scrap", 1)],
    7: [("ars_nouveau:source_gem", 4), ("minecraft:amethyst_shard", 6), ("minecraft:experience_bottle", 6), ("minecraft:golden_apple", 2), ("minecraft:emerald", 4)],
    8: [("create:andesite_alloy", 6), ("create:brass_ingot", 4), ("mekanism:ingot_steel", 4), ("minecraft:redstone", 12), ("minecraft:golden_carrot", 8)],
    9: [("mekanism:ingot_steel", 6), ("minecraft:redstone", 16), ("minecraft:diamond", 3), ("minecraft:experience_bottle", 8), ("minecraft:golden_apple", 2)],
    10: [("mekanism:ingot_osmium", 6), ("mekanism:alloy_infused", 4), ("mekanism:alloy_reinforced", 2), ("minecraft:chorus_fruit", 8), ("minecraft:shulker_shell", 1)],
    11: [("ae2:certus_quartz_crystal", 6), ("ad_astra:desh_ingot", 4), ("oalgocraft:titanium_ingot", 3), ("minecraft:diamond", 4), ("minecraft:experience_bottle", 10)],
    12: [("ad_astra:calorite_ingot", 4), ("ae2:certus_quartz_crystal", 8), ("mekanism:alloy_infused", 6), ("minecraft:netherite_scrap", 2), ("minecraft:enchanted_golden_apple", 1)],
    13: [("oalgocraft:celestial_gold_ingot", 3), ("minecraft:nether_star", 1), ("minecraft:diamond", 6), ("minecraft:experience_bottle", 12), ("minecraft:enchanted_golden_apple", 1)],
    14: [("oalgocraft:dimensional_alloy_ingot", 3), ("minecraft:nether_star", 1), ("minecraft:netherite_scrap", 3), ("minecraft:experience_bottle", 16), ("minecraft:enchanted_golden_apple", 1)],
    15: [("oalgocraft:abyssal_ingot", 3), ("minecraft:nether_star", 1), ("minecraft:echo_shard", 4), ("minecraft:experience_bottle", 16), ("minecraft:enchanted_golden_apple", 1)],
    16: [("oalgocraft:abyssal_ingot", 4), ("minecraft:nether_star", 2), ("minecraft:enchanted_golden_apple", 2), ("minecraft:experience_bottle", 24), ("minecraft:diamond", 8)],
}


def _codex_bonus_reward(q: dict[str, Any], idx: int, valid_items: set[str], ages_map: dict[str, int]) -> tuple[str, int] | None:
    """Return a deterministic Age-safe bonus item reward for Codex milestones, bosses, exploration & resources."""
    kind = q["kind"]
    age = max(1, min(int(q["age"]), 16))
    is_boss = kind == "bestiary" and bool(q.get("boss"))
    qualifies = (
        is_boss
        or kind in ("landmarks", "atlas", "resources")
        or (kind == "bestiary" and idx % 2 == 0)
        or (kind == "workshop" and (int(q.get("depth", 0)) >= 2 or MACHINE_WORDS.search(q.get("item", "")) or idx % 2 == 0))
    )
    if not qualifies:
        return None
    task_items = {t.get("item") for t in q.get("tasks", []) if t.get("type") == "item" and t.get("item")}
    pool = AGE_BONUS_REWARDS.get(age, AGE_BONUS_REWARDS[1])
    h = stable_id("bonus:" + q["key"])
    for offset in range(len(pool)):
        item, cnt = pool[(h + offset) % len(pool)]
        if item in task_items:
            continue
        if item in valid_items and ages_map.get(item, 99) <= age:
            if is_boss:
                cnt = max(cnt, min(cnt * 2, 16))
            return item, cnt
    return None

CODEX_GROUPS = [
    ("compendium", "Mod Compendium", "Compendio delle Mod"),
    ("resources", "Resources and Materials", "Risorse e Materiali"),
    ("bestiary", "Bestiary", "Bestiario"),
    ("exploration", "Exploration and Atlas", "Esplorazione e Atlante"),
]

# (slug, group_key, kind, age_min, age_max, cap, icon, title_en, title_it, sub_en, sub_it)
CODEX_SPECS = [
    ("cx_w_01_survival", "compendium", "workshop", 1, 2, 50, "farmersdelight:cooking_pot",
     "Survival and Hearth", "Sopravvivenza e Cucina",
     "Key crafting highlights from Ages 1–2", "Oggetti chiave dalle Età 1–2"),
    ("cx_w_02_nature", "compendium", "workshop", 3, 4, 50, "productivebees:advanced_oak_beehive",
     "Nature and Craft", "Natura e Artigianato",
     "Key crafting highlights from Ages 3–4", "Oggetti chiave dalle Età 3–4"),
    ("cx_w_03_realms", "compendium", "workshop", 5, 6, 50, "aether:zanite_gemstone",
     "Iron, Aether and Nether", "Ferro, Aether e Nether",
     "Key crafting highlights from Ages 5–6", "Oggetti chiave dalle Età 5–6"),
    ("cx_w_04_magic", "compendium", "workshop", 7, 7, 50, "ars_nouveau:novice_spell_book",
     "Arcane and Alchemy", "Magia e Alchimia",
     "Signature magic gear from Age 7", "Strumenti magici chiave dell'Età 7"),
    ("cx_w_05_industry", "compendium", "workshop", 8, 8, 50, "create:precision_mechanism",
     "Industry and Create", "Industria e Create",
     "Core industrial machinery from Age 8", "Macchinari industriali chiave dell'Età 8"),
    ("cx_w_06_energy", "compendium", "workshop", 9, 10, 50, "mekanism:metallurgic_infuser",
     "Power and Atomic", "Energia e Atomo",
     "Electrical and nuclear highlights from Ages 9–10", "Sistemi elettrici e nucleari dalle Età 9–10"),
    ("cx_w_07_cosmos", "compendium", "workshop", 11, 12, 50, "ad_astra:tier_1_rocket",
     "AE2, Space and Cosmos", "AE2, Spazio e Cosmo",
     "Orbital, ME, and cosmic gear from Ages 11–12", "Tecnologia orbitale, ME e cosmica dalle Età 11–12"),
    ("cx_w_08_endgame", "compendium", "workshop", 13, 16, 56, "avaritia:infinity_ingot",
     "Divine, Oblivion and Singularity", "Divino, Oblio e Singolarità",
     "Late-game relics and machines from Ages 13–16", "Reliquie e macchinari finali dalle Età 13–16"),
    ("cx_r_01_early", "resources", "resources", 1, 8, 64, "minecraft:raw_copper",
     "Resources I (Ages 1–8)", "Risorse I (Età 1–8)",
     "Essential ores, ingots, and gems", "Minerali, lingotti e gemme essenziali"),
    ("cx_r_02_late", "resources", "resources", 9, 16, 64, "mekanism:ingot_osmium",
     "Resources II (Ages 9–16)", "Risorse II (Età 9–16)",
     "High-tier alloys, crystals, and dusts", "Leghe avanzate, cristalli e polveri"),
    ("cx_b_01_early", "bestiary", "bestiary", 1, 8, 64, "minecraft:wither_skeleton_skull",
     "Bestiary I (Ages 1–8)", "Bestiario I (Età 1–8)",
     "Bosses and hostile creatures of Ages 1–8", "Boss e creature ostili delle Età 1–8"),
    ("cx_b_02_late", "bestiary", "bestiary", 9, 16, 64, "minecraft:dragon_head",
     "Bestiary II (Ages 9–16)", "Bestiario II (Età 9–16)",
     "Bosses and hostile creatures of Ages 9–16", "Boss e creature ostili delle Età 9–16"),
    ("cx_a_01_early", "exploration", "atlas", 1, 5, 56, "minecraft:oak_sapling",
     "Atlas: Biomes I (Ages 1–5)", "Atlante: Biomi I (Età 1–5)",
     "Overworld, Bumblezone, and Aether biomes", "Biomi di Overworld, Bumblezone e Aether"),
    ("cx_a_02_late", "exploration", "atlas", 6, 16, 56, "minecraft:chorus_fruit",
     "Atlas: Biomes II (Ages 6–16)", "Atlante: Biomi II (Età 6–16)",
     "Nether, Undergarden, End, and cosmic biomes", "Biomi di Nether, Undergarden, End e cosmo"),
    ("cx_l_01_early", "exploration", "landmarks", 1, 5, 56, "minecraft:mossy_cobblestone",
     "Landmarks I (Ages 1–5)", "Luoghi Notevoli I (Età 1–5)",
     "Dungeons, ruins, and strongholds of Ages 1–5", "Dungeon, rovine e fortezze delle Età 1–5"),
    ("cx_l_02_late", "exploration", "landmarks", 6, 16, 56, "minecraft:nether_bricks",
     "Landmarks II (Ages 6–16)", "Luoghi Notevoli II (Età 6–16)",
     "Dimensional citadels and raids of Ages 6–16", "Cittadelle e dungeon dimensionali delle Età 6–16"),
]


def _read_item_ages_file(path: Path) -> dict[str, int]:
    if path.suffix == ".xz":
        with lzma.open(path, "rt", encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    else:
        lines = path.read_text(encoding="utf-8").splitlines()
    ages_map: dict[str, int] = {}
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) >= 2 and parts[1].lstrip("-").isdigit():
            ages_map[parts[0]] = int(parts[1])
    return ages_map


def _registry_sets(item_ages_override: Path | None = None) -> tuple[set[str], dict[str, int], set[str], set[str], set[str]]:
    def rlines(name: str) -> set[str]:
        text = _read_reg_text(name)
        return {l.strip() for l in text.splitlines() if l.strip()} if text else set()
    ages_map: dict[str, int] = {}
    if item_ages_override is not None and item_ages_override.is_file():
        ages_map = _read_item_ages_file(item_ages_override)
    else:
        ages_text = _read_reg_text("item_ages.tsv")
        if ages_text:
            for line in ages_text.splitlines()[1:]:
                parts = line.split("\t")
                if len(parts) >= 2 and parts[1].lstrip("-").isdigit():
                    ages_map[parts[0]] = int(parts[1])
    return rlines("items.txt"), ages_map, rlines("entities.txt"), rlines("biomes.txt"), rlines("structures.txt")


def _biome_icon(biome_id: str, age: int) -> str:
    b = biome_id.lower()
    if "aether" in b:
        return "aether:holystone" if age >= 5 else "minecraft:oak_sapling"
    if "undergarden" in b:
        return "undergarden:depthrock" if age >= 6 else "minecraft:moss_block"
    if "starlight" in b:
        return "eternal_starlight:starlight_flower" if age >= 12 else "minecraft:amethyst_cluster"
    if "moon" in b:
        return "ad_astra:moon_stone" if age >= 11 else "minecraft:stone"
    if "mars" in b:
        return "ad_astra:mars_stone" if age >= 11 else "minecraft:sandstone"
    if "venus" in b:
        return "ad_astra:venus_stone" if age >= 11 else "minecraft:netherrack"
    if "mercury" in b:
        return "ad_astra:mercury_stone" if age >= 11 else "minecraft:stone"
    if "glacio" in b:
        return "ad_astra:glacio_stone" if age >= 11 else "minecraft:snowball"
    if "crimson" in b:
        return "minecraft:crimson_fungus"
    if "warped" in b:
        return "minecraft:warped_fungus"
    if "nether" in b or "basalt" in b or "soul" in b or "volcan" in b:
        return "minecraft:netherrack"
    if "end" in b or "chorus" in b:
        return "minecraft:end_stone"
    if "sculk" in b or "deep" in b or "otherside" in b:
        return "minecraft:sculk"
    if "desert" in b or "dune" in b or "badlands" in b or "mesa" in b or "arid" in b:
        return "minecraft:cactus"
    if "snow" in b or "ice" in b or "frozen" in b or "tundra" in b or "glacial" in b or "alpine" in b:
        return "minecraft:snowball"
    if "cherry" in b or "blossom" in b or "sakura" in b:
        return "minecraft:cherry_sapling"
    if "taiga" in b or "spruce" in b or "pine" in b:
        return "minecraft:spruce_sapling"
    if "swamp" in b or "bog" in b or "marsh" in b or "mangrove" in b or "bayou" in b:
        return "minecraft:lily_pad"
    if "ocean" in b or "river" in b or "sea" in b or "coral" in b or "beach" in b or "coast" in b:
        return "minecraft:prismarine"
    if "honey" in b or "bumble" in b:
        return "minecraft:honey_block"
    if "mushroom" in b:
        return "minecraft:red_mushroom"
    return "minecraft:oak_sapling"


def _landmark_icon(struct_id: str, age: int) -> str:
    s = struct_id.lower()
    if "nether" in s or "bastion" in s or "fortress" in s or "piglin" in s:
        return "minecraft:nether_bricks"
    if "end_city" in s or "citadel" in s or "purpur" in s or "enderscape" in s:
        return "minecraft:purpur_block"
    if "pyramid" in s or "desert" in s or "sand" in s:
        return "minecraft:chiseled_sandstone"
    if "ocean" in s or "monument" in s or "ship" in s or "aquatic" in s:
        return "minecraft:prismarine"
    if "ancient" in s or "deep" in s or "sculk" in s or "deeperdarker" in s:
        return "minecraft:cracked_deepslate_bricks"
    if "village" in s or "town" in s or "hamlet" in s or "market" in s:
        return "minecraft:bell"
    if "mine" in s or "rail" in s or "quarry" in s:
        return "minecraft:rail"
    if "castle" in s or "keep" in s or "tower" in s or "fort" in s:
        return "minecraft:stone_bricks" if age >= 2 else "minecraft:mossy_cobblestone"
    if "aether" in s:
        return "aether:holystone" if age >= 5 else "minecraft:mossy_cobblestone"
    return "minecraft:mossy_cobblestone"


def _bestiary_icon(eid: str, boss: bool, age: int) -> str:
    e = eid.lower()
    if boss:
        if "dragon" in e and age >= 10:
            return "minecraft:dragon_head"
        if "wither" in e:
            return "minecraft:wither_skeleton_skull"
        if "guardian" in e or "kraken" in e:
            return "minecraft:prismarine_crystals"
        if "warden" in e:
            return "minecraft:sculk"
        if "nether" in e or "ignis" in e or "flame" in e:
            return "minecraft:blaze_rod" if age >= 6 else "minecraft:wither_skeleton_skull"
        if age >= 13:
            return "minecraft:nether_star"
        if age >= 6:
            return "minecraft:wither_skeleton_skull"
        return "minecraft:iron_sword" if age >= 5 else ("minecraft:stone_sword" if age >= 2 else "minecraft:wooden_sword")
    if "skeleton" in e or "bone" in e or "stray" in e:
        return "minecraft:bone"
    if "zombie" in e or "husk" in e or "drowned" in e or "ghoul" in e:
        return "minecraft:rotten_flesh"
    if "spider" in e or "arachn" in e or "web" in e or "scorpion" in e:
        return "minecraft:spider_eye"
    if "creeper" in e:
        return "minecraft:gunpowder"
    if "enderman" in e or "ender" in e:
        return "minecraft:ender_pearl" if age >= 4 else "minecraft:ender_eye"
    if "blaze" in e or "fire" in e or "magma" in e or "ember" in e:
        return "minecraft:magma_cream"
    if "ghast" in e or "wraith" in e or "ghost" in e or "phantom" in e:
        return "minecraft:phantom_membrane"
    if "slime" in e:
        return "minecraft:slime_ball"
    if "witch" in e or "cultist" in e or "mage" in e or "warlock" in e:
        return "minecraft:emerald"
    return "minecraft:iron_sword" if age >= 5 else ("minecraft:stone_sword" if age >= 2 else "minecraft:wooden_sword")


def _score_codex_item(q: dict[str, Any]) -> tuple:
    kind = q["kind"]
    path = (q.get("item") or q.get("entity") or q.get("biome") or q.get("structure") or "").split(":")[-1]
    if kind == "bestiary":
        return (0 if q.get("boss") else 1, -int(q.get("depth", 0)), q["key"])
    if kind == "workshop":
        boost = 0 if MACHINE_WORDS.search(path) else 1
        # Prefer multi-ingredient recipes (deeper tech items) and real machines over basic trinkets.
        return (boost, -int(q.get("depth", 0)), -len(q.get("ingredients", [])), q["key"])
    if kind == "resources":
        prio = 0 if ("ingot" in path or "raw_" in path or "gem" in path or "crystal" in path) else (
            1 if ("ore" in path or "dust" in path) else 2)
        return (prio, q["ns"], q["key"])
    if kind == "landmarks":
        prio = 0 if DUNGEON_WORDS.search(path) else 1
        return (prio, q["ns"], q["key"])
    # atlas
    prio = 0 if ("overworld" not in q.get("dimension", "minecraft:overworld")) else 1
    return (prio, q["ns"], q["key"])


def _select_diverse(pool: list[dict[str, Any]], cap: int) -> list[dict[str, Any]]:
    """Round-robin across namespaces within each Age so no single mod dominates a consolidated chapter."""
    if len(pool) <= cap:
        return sorted(pool, key=lambda q: (q["age"], q["ns"], q["key"]))
    # Always keep every boss in bestiary.
    pinned = [q for q in pool if q["kind"] == "bestiary" and q.get("boss")]
    pinned_keys = {q["key"] for q in pinned}
    rest = [q for q in pool if q["key"] not in pinned_keys]
    if len(pinned) >= cap:
        return sorted(pinned[:cap], key=lambda q: (q["age"], q["ns"], q["key"]))
    budget = cap - len(pinned)
    by_age_ns: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    for q in rest:
        by_age_ns[(q["age"], q["ns"])].append(q)
    for k in by_age_ns:
        by_age_ns[k].sort(key=_score_codex_item)
    ages = sorted({a for a, _ in by_age_ns})
    per_age = max(1, budget // max(1, len(ages)))
    chosen: list[dict[str, Any]] = list(pinned)
    leftovers: list[dict[str, Any]] = []
    for age in ages:
        buckets = [by_age_ns[(age, ns)] for ns in sorted({ns for a, ns in by_age_ns if a == age})]
        picked_age = 0
        idx = 0
        while picked_age < per_age and any(idx < len(b) for b in buckets):
            for b in buckets:
                if idx < len(b):
                    if picked_age < per_age:
                        chosen.append(b[idx])
                        picked_age += 1
                    else:
                        leftovers.append(b[idx])
            idx += 1
        for b in buckets:
            leftovers.extend(b[idx:])
    if len(chosen) < cap and leftovers:
        leftovers.sort(key=_score_codex_item)
        chosen.extend(leftovers[: cap - len(chosen)])
    return sorted(chosen[:cap], key=lambda q: (q["age"], q["ns"], q["key"]))


def _safe_text(s: str) -> str:
    s = s.replace("&", " and ").replace("{", "(").replace("}", ")")
    return re.sub(r"\s+", " ", s).strip()


def _clean_labels(s: str, italian: bool = False) -> str:
    s = s.replace("L_Ender's Cataclysm 1.21.1", "Cataclysm")
    s = s.replace("Smithing_Template", "Modello di Forgiatura" if italian else "Smithing Template")
    for raw, pretty in MOD_DISPLAY_OVERRIDES.items():
        s = s.replace(f"({raw})", f"({pretty})")
    dim_map = DIM_IT if italian else DIM_EN
    for raw_d, pretty_d in dim_map.items():
        s = re.sub(rf"\({re.escape(raw_d)}\)", f"({pretty_d})", s, flags=re.IGNORECASE)
    return _safe_text(s)


def _localize_desc_it(q: dict[str, Any]) -> list[str]:
    lines = [_clean_labels(x, italian=True) for x in q.get("description_it", q.get("description", []))]
    if q["kind"] == "workshop" and lines:
        m = re.search(r"\(([^)]+)\)(\.?)$", lines[0])
        if m:
            st = m.group(1)
            ita = translate_station_it(st)
            lines[0] = lines[0][:m.start()] + f"({ita}){m.group(2)}"
    return lines or [f"Missione facoltativa del Codice ({AGE_TITLES_IT[q['age'] - 1]})."]


def _localized_title_it(q: dict[str, Any]) -> str:
    en_t = _safe_text(q["title"])
    it_t = _safe_text(q.get("title_it", en_t))
    for p_en, p_it in (("Craft: ", "Crea: "), ("Gather: ", "Raccogli: "), ("Hunt: ", "Caccia: "),
                       ("Defeat ", "Sconfiggi "), ("Discover: ", "Scopri: "), ("Locate: ", "Trova: ")):
        if en_t.startswith(p_en) and it_t.startswith(p_it):
            en_body = en_t[len(p_en):]
            it_body = it_t[len(p_it):]
            if it_body == en_body:
                return p_it + localize_noun_it(it_body, q.get("kind", ""))
    return it_t


def _task_titles(q: dict[str, Any]) -> tuple[str, str]:
    en_t = _safe_text(q["title"])
    it_t = _localized_title_it(q)
    t0 = q["tasks"][0]
    cnt = t0.get("count", 1)
    if q["kind"] == "resources" and cnt > 1:
        name_en = en_t.removeprefix("Gather: ")
        name_it = it_t.removeprefix("Raccogli: ")
        return f"Gather {cnt}x {name_en}", f"Raccogli {cnt}x {name_it}"
    if q["kind"] == "bestiary" and cnt > 1:
        name_en = en_t.removeprefix("Hunt: ")
        name_it = it_t.removeprefix("Caccia: ")
        return f"Defeat {cnt}x {name_en}", f"Sconfiggi {cnt}x {name_it}"
    return en_t, it_t


def _resolve_codex_icon(q: dict[str, Any], valid_items: set[str], ages_map: dict[str, int]) -> str:
    age = q["age"]
    if q["kind"] in ("workshop", "resources"):
        ic = q.get("item") or q.get("icon") or "minecraft:book"
        if ic in valid_items and ages_map.get(ic, 0) <= age:
            return ic
    elif q["kind"] == "bestiary":
        cand = _bestiary_icon(q.get("entity", ""), bool(q.get("boss")), age)
        if cand in valid_items and ages_map.get(cand, 0) <= age:
            return cand
    elif q["kind"] == "atlas":
        cand = _biome_icon(q.get("biome", ""), age)
        if cand in valid_items and ages_map.get(cand, 0) <= age:
            return cand
    elif q["kind"] == "landmarks":
        cand = _landmark_icon(q.get("structure", ""), age)
        if cand in valid_items and ages_map.get(cand, 0) <= age:
            return cand
    for fb in ("minecraft:book", "minecraft:compass", "minecraft:map", "minecraft:paper"):
        if fb in valid_items and ages_map.get(fb, 0) <= age:
            return fb
    return "minecraft:book"


def load_codex():
    out = {}
    for f in sorted(OUT.glob("codex_*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        out[data["age"]] = data["chapters"]
    return out


def emit(main_ids: dict[str, int], chapter_dir: Path, item_ages_override: Path | None = None):
    """Write 16 consolidated Codex chapters across 4 Chapter Groups; return (group_ids, en, it, quest_count)."""
    codex = load_codex()
    for old in list(chapter_dir.glob("cx_*.snbt")) + list(chapter_dir.glob("cx_*.json5")):
        old.unlink()
    if not codex:
        return [], {}, {}, 0
    valid_items, ages_map, valid_entities, valid_biomes, valid_structs = _registry_sets(item_ages_override)
    hidden_gear = _hidden_duplicate_gear()

    # Flatten valid non-entry quests from codex_01..16.json.
    all_by_kind: dict[str, list[dict[str, Any]]] = defaultdict(list)
    skipped_reasons: collections.Counter[str] = collections.Counter()
    for age, chapters in codex.items():
        for ch in chapters:
            for q in ch["quests"]:
                if q["kind"] == "entry":
                    continue
                t0 = q["tasks"][0]
                tt = t0["type"]
                if tt == "item" and t0["item"] in hidden_gear:
                    skipped_reasons["hidden_duplicate_gear"] += 1
                    continue
                if tt == "item" and t0["item"] not in valid_items:
                    skipped_reasons["unknown_item"] += 1
                    continue
                if tt == "item" and ages_map.get(t0["item"], 0) > q["age"]:
                    skipped_reasons["over_age_item"] += 1
                    continue
                if tt == "kill" and valid_entities and t0["entity"] not in valid_entities:
                    skipped_reasons["unknown_entity"] += 1
                    continue
                if tt == "biome" and valid_biomes and not t0["biome"].startswith("#") and t0["biome"] not in valid_biomes:
                    skipped_reasons["unknown_biome"] += 1
                    continue
                if tt == "structure" and valid_structs and t0["structure"] not in valid_structs:
                    skipped_reasons["unknown_structure"] += 1
                    continue
                all_by_kind[q["kind"]].append(q)
    if skipped_reasons:
        print(f"Codex emit filtered {sum(skipped_reasons.values())} source quest(s): {dict(skipped_reasons)}")

    hexid = lambda v: f"{v:016X}"
    group_ids: list[int] = []
    group_map: dict[str, str] = {}
    en: dict[str, object] = {}
    it: dict[str, object] = {}
    for gkey, gen, git in CODEX_GROUPS:
        gid = stable_id(f"chapter_group:v2:{gkey}")
        group_ids.append(gid)
        group_map[gkey] = hexid(gid)
        en[f"chapter_group.{hexid(gid)}.title"] = _safe_text(gen)
        it[f"chapter_group.{hexid(gid)}.title"] = _safe_text(git)

    total_count = 0
    order = 100
    for slug, gkey, kind, a_min, a_max, cap, ch_icon, t_en, t_it, s_en, s_it in CODEX_SPECS:
        t_en, t_it = _safe_text(t_en), _safe_text(t_it)
        s_en, s_it = _safe_text(s_en), _safe_text(s_it)
        pool = [q for q in all_by_kind.get(kind, []) if a_min <= q["age"] <= a_max]
        picked = _select_diverse(pool, cap)
        if not picked:
            continue
        cid = stable_id(f"chapter:v2:{slug}")
        en[f"chapter.{hexid(cid)}.title"] = t_en
        en[f"chapter.{hexid(cid)}.subtitle"] = s_en
        it[f"chapter.{hexid(cid)}.title"] = t_it
        it[f"chapter.{hexid(cid)}.subtitle"] = s_it

        by_age: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for q in picked:
            by_age[q["age"]].append(q)

        quests_out: list[dict[str, Any]] = []
        row_y = 0.0
        first_anchor_hex: str | None = None
        for age in sorted(by_age):
            aq = by_age[age]
            anchor_key = f"cx_v2_{slug}_a{age:02d}"
            anchor_id = stable_id("quest:" + anchor_key)
            anchor_hex = hexid(anchor_id)
            if first_anchor_hex is None:
                first_anchor_hex = anchor_hex
            age_en = AGE_TITLES[age - 1]
            age_it = AGE_TITLES_IT[age - 1]
            anchor_icon = _resolve_codex_icon(aq[0], valid_items, ages_map)
            total_count += 1
            quests_out.append({
                "id": anchor_hex,
                "x": 0.0,
                "y": float(round(row_y, 2)),
                "shape": "hexagon",
                "size": 1.25,
                "icon": {"id": anchor_icon, "count": 1},
                "dependencies": [hexid(main_ids[f"a{age:02d}_start"])],
                "tasks": [{"id": hexid(stable_id("task:" + anchor_key + ":0")), "type": "checkmark"}],
            })
            en[f"quest.{anchor_hex}.title"] = f"{age_en}"
            en[f"quest.{anchor_hex}.subtitle"] = t_en
            en[f"quest.{anchor_hex}.quest_desc"] = [
                f"{t_en}: {len(aq)} curated optional quests unlocked in the {age_en}.",
                "Every quest below grants bonus experience without blocking main progression.",
            ]
            it[f"quest.{anchor_hex}.title"] = f"{age_it}"
            it[f"quest.{anchor_hex}.subtitle"] = t_it
            it[f"quest.{anchor_hex}.quest_desc"] = [
                f"{t_it}: {len(aq)} missioni facoltative sbloccate nell'{age_it}.",
                "Ogni missione assegna esperienza bonus senza bloccare la progressione principale.",
            ]
            en[f"task.{hexid(stable_id('task:' + anchor_key + ':0'))}.title"] = f"Open {age_en} section"
            it[f"task.{hexid(stable_id('task:' + anchor_key + ':0'))}.title"] = f"Apri la sezione {age_it}"

            shape_default = {"workshop": "rsquare", "resources": "circle", "atlas": "diamond", "landmarks": "diamond"}.get(kind, "rsquare")
            cols = 10
            for idx, q in enumerate(aq):
                total_count += 1
                qid = stable_id("quest:" + q["key"])
                qhex = hexid(qid)
                cx = 2.0 + (idx % cols) * 2.0
                cy = row_y + (idx // cols) * 2.0
                is_boss = kind == "bestiary" and bool(q.get("boss"))
                icon_id = _resolve_codex_icon(q, valid_items, ages_map)
                qo: dict[str, Any] = {
                    "id": qhex,
                    "x": float(round(cx, 2)),
                    "y": float(round(cy, 2)),
                    "shape": "gear" if is_boss else shape_default,
                    "icon": {"id": icon_id, "count": 1},
                    "optional": True,
                    # Keeps Age-gating active via anchor without creating fan-out spaghetti lines.
                    "hide_dependency_lines": True,
                    "dependencies": [anchor_hex],
                }
                if is_boss:
                    qo["size"] = 1.2
                tasks_out = []
                t_en_lbl, t_it_lbl = _task_titles(q)
                for ti, t in enumerate(q["tasks"]):
                    th = hexid(stable_id("task:" + q["key"] + f":{ti}"))
                    to: dict[str, Any] = {"id": th, "type": t["type"]}
                    if t["type"] == "item":
                        to["item"] = {"id": t["item"], "count": 1}
                        if t.get("count", 1) > 1:
                            to["count"] = t["count"]
                        to["consume_items"] = False
                    elif t["type"] == "kill":
                        to["entity"] = t["entity"]
                        to["value"] = t["count"]
                    elif t["type"] == "biome":
                        to["biome"] = t["biome"]
                    elif t["type"] == "structure":
                        to["structure"] = t["structure"]
                    tasks_out.append(to)
                    en[f"task.{th}.title"] = t_en_lbl
                    it[f"task.{th}.title"] = t_it_lbl
                qo["tasks"] = tasks_out
                if q.get("rewards"):
                    rewards_out = []
                    for ri, r in enumerate(q["rewards"]):
                        rid = hexid(stable_id("reward:" + q["key"] + f":{ri}"))
                        if is_boss:
                            rewards_out.append({"id": rid, "type": "xp_levels", "xp_levels": max(2, 1 + age // 4)})
                        else:
                            rewards_out.append({"id": rid, "type": "xp", "xp": int(r.get("amount", 10 + 4 * age))})
                else:
                    rid = hexid(stable_id("reward:" + q["key"] + ":0"))
                    rewards_out = [{"id": rid, "type": "xp", "xp": 10 + 4 * age}]
                bonus = _codex_bonus_reward(q, idx, valid_items, ages_map)
                if bonus is not None:
                    b_item, b_cnt = bonus
                    brid = hexid(stable_id("reward:" + q["key"] + f":{len(rewards_out)}"))
                    ro: dict[str, Any] = {"id": brid, "type": "item", "item": {"id": b_item, "count": 1}}
                    if b_cnt > 1:
                        ro["count"] = b_cnt
                    rewards_out.append(ro)
                qo["rewards"] = rewards_out
                quests_out.append(qo)
                en[f"quest.{qhex}.title"] = _safe_text(q["title"])
                en[f"quest.{qhex}.subtitle"] = f"{t_en} · {age_en}"
                en[f"quest.{qhex}.quest_desc"] = [_safe_text(x) for x in q.get("description", [])] or [f"Optional {age_en} Codex objective."]
                it[f"quest.{qhex}.title"] = _localized_title_it(q)
                it[f"quest.{qhex}.subtitle"] = f"{t_it} · {age_it}"
                it[f"quest.{qhex}.quest_desc"] = _localize_desc_it(q)

            rows_used = (len(aq) + cols - 1) // cols
            row_y += rows_used * 2.0 + 1.0

        doc = {
            "id": hexid(cid),
            "group": group_map[gkey],
            "order_index": order,
            "filename": slug,
            "icon": {"id": ch_icon, "count": 1},
            "autofocus_id": first_anchor_hex or "",
            "default_quest_shape": "rsquare",
            "default_hide_dependency_lines": True,
            "quests": quests_out,
        }
        order += 1
        (chapter_dir / (slug + ".json5")).write_text(
            json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
        )
    return group_ids, en, it, total_count


def validate(codex, d: Data):
    from check_quest_content import Index, text_problems
    idx = Index()
    known_struct = set(d.structures)
    errors, keys = [], {}
    for age, chapters in codex.items():
        for ch in chapters:
            for q in ch["quests"]:
                if q["key"] in keys:
                    errors.append(f"duplicate key {q['key']}")
                keys[q["key"]] = (age, q)
    main_keys = {f"a{a:02d}_start" for a in range(1, 17)}
    entity_ids = {e["entity"] for e in d.entities}
    all_dim_biomes = set().union(*d.dim_biomes.values()) if d.dim_biomes else set()
    for key, (age, q) in keys.items():
        for t in q["tasks"]:
            if t["type"] == "item":
                if not idx.item_known(t["item"]):
                    errors.append(f"{key}: unknown item {t['item']}")
                elif d.age.get(t["item"], 16) > age:
                    errors.append(f"{key}: item {t['item']} is Age {d.age.get(t['item'])} > {age}")
            elif t["type"] == "kill" and t["entity"] not in idx.entities and t["entity"] not in entity_ids:
                errors.append(f"{key}: unknown entity {t['entity']}")
            elif t["type"] == "biome" and t["biome"] not in idx.biomes and t["biome"] not in all_dim_biomes:
                errors.append(f"{key}: unknown biome {t['biome']}")
            elif t["type"] == "structure" and t["structure"] not in known_struct:
                errors.append(f"{key}: unknown structure {t['structure']}")
        for dep in q["depends_on"]:
            if dep in main_keys:
                if int(dep[1:3]) != age:
                    errors.append(f"{key}: entry depends on another Age's start {dep}")
            elif dep not in keys:
                errors.append(f"{key}: unknown dependency {dep}")
            elif keys[dep][0] > age:
                errors.append(f"{key}: depends on later-Age quest {dep}")
        for s in [q["title"], q["title_it"], *q["description"], *q["description_it"]]:
            for p in text_problems(s):
                errors.append(f"{key}: {p}")
    # acyclic + depth limit
    graph = {k: [x for x in q["depends_on"] if x in keys] for k, (_, q) in keys.items()}
    memo, onstack = {}, set()

    def longest(k):
        if k in memo:
            return memo[k]
        if k in onstack:
            errors.append(f"dependency cycle through {k}")
            return 0
        onstack.add(k)
        v = 1 + max((longest(x) for x in graph[k]), default=0)
        onstack.discard(k)
        memo[k] = v
        return v

    sys.setrecursionlimit(20000)
    deepest = max((longest(k) for k in graph), default=0)
    if deepest >= 1000:
        errors.append(f"dependency chain {deepest} >= 1000")
    return errors, deepest


def write_codex(codex):
    OUT.mkdir(parents=True, exist_ok=True)
    written: set[str] = set()
    for age, chapters in sorted(codex.items()):
        name = f"codex_{age:02d}.json"
        dest = OUT / name
        tmp = OUT / f".{name}.tmp"
        payload = json.dumps({"age": age, "chapters": chapters}, indent=1, ensure_ascii=False) + "\n"
        tmp.write_text(payload, encoding="utf-8", newline="\n")
        tmp.replace(dest)
        written.add(name)
    for old in OUT.glob("codex_*.json"):
        if old.name not in written:
            old.unlink()


def reage_landmarks():
    """Move the Landmarks quests of the existing Codex to the Age ages.json "structures" now gives them, without the
    full registry dump a rebuild needs. Quest keys (and so FTB quest ids and saved progress) stay the same."""
    rules = structure_ages.StructureRules()
    dims = structure_ages.load_registry() or {}
    dim_age = dict(rules.dim_age)
    dim_age.setdefault("minecraft:overworld", 1)
    codex = load_codex()
    landmarks = []
    for age, chapters in codex.items():
        landmarks += [q for ch in chapters if ch["slug"].startswith("landmarks_") for q in ch["quests"]
                      if q["kind"] == "landmarks"]
        codex[age] = [ch for ch in chapters if not ch["slug"].startswith("landmarks_")]
    moved = collections.Counter()
    for q in landmarks:
        new = landmark_age(q["structure"], rules, dims.get(q["structure"]), dim_age)
        if new != q["age"]:
            moved[(q["age"], new)] += 1
        q["age"] = new
        q["rewards"] = [{"type": "xp", "amount": 25 + 4 * new}]
    for age in range(1, 17):
        chapters = kind_chapters("landmarks", [q for q in landmarks if q["age"] == age], age=age)
        for ch in chapters:
            wire(age, ch, {})
        codex.setdefault(age, []).extend(chapters)
    write_codex(codex)
    print(f"Landmarks: {len(landmarks)} quests, {sum(moved.values())} moved to another Age"
          + (" (" + ", ".join(f"{a}->{b}: {n}" for (a, b), n in sorted(moved.items())) + ")" if moved else ""))
    for age in range(1, 17):
        n = sum(1 for q in landmarks if q["age"] == age)
        if n:
            print(f"  Age {age:2d}: {n} landmarks")
    return 0


def unify_codex():
    """Fit the existing Codex to Almost Unified without a full rebuild: a Workshop or Resources quest for an item that
    Almost Unified replaces by its target can't be done any more (no recipe or loot gives that item), so it is removed.
    Quests that depended on it depend on the target item's quest instead when that one comes earlier in the tree;
    icons and ingredient lists name the target. Keys of the other quests stay the same, so saved progress is kept."""
    import gen_unify
    src = Path(sys.argv[sys.argv.index("--dump") + 1]) if "--dump" in sys.argv else REG
    ages, tags = gen_unify.load(src)
    rep = {m: t for t, ms, _ in gen_unify.pick_targets(ages, tags).values() for m in ms if m != t}
    codex = load_codex()
    every = [q for chapters in codex.values() for ch in chapters for q in ch["quests"]]
    by_item = {}
    for q in every:
        if q.get("item") and q["kind"] in ("workshop", "resources"):
            by_item.setdefault(q["item"], q)

    def gone(q):
        return q.get("item") in rep or any(t.get("item") in rep for t in q.get("tasks", []))

    removed = {q["key"]: q for q in every if q["kind"] != "entry" and gone(q)}
    rewired = dropped_chapters = 0
    for age, chapters in codex.items():
        keep = []
        for ch in chapters:
            entry = next((q["key"] for q in ch["quests"] if q["kind"] == "entry"), f"a{age:02d}_start")
            ch["quests"] = [q for q in ch["quests"] if q["key"] not in removed]
            ch["icon"] = rep.get(ch.get("icon"), ch.get("icon"))
            for q in ch["quests"]:
                q["icon"] = rep.get(q.get("icon"), q.get("icon"))
                if "ingredients" in q:
                    q["ingredients"] = list(dict.fromkeys(rep.get(i, i) for i in q["ingredients"]))
                if not any(d in removed for d in q.get("depends_on", [])):
                    continue
                deps = []
                for d in q["depends_on"]:
                    if d in removed:
                        t = by_item.get(rep.get(removed[d].get("item"), ""))
                        if not t or t["key"] in removed or t["age"] > q["age"] or t["depth"] >= q["depth"]:
                            continue
                        d = t["key"]
                    if d not in deps:
                        deps.append(d)
                q["depends_on"] = deps[:MAX_DEPS] or [entry]
                rewired += 1
            if any(q["kind"] != "entry" for q in ch["quests"]):
                keep.append(ch)
            else:
                dropped_chapters += 1
        codex[age] = keep
    write_codex(codex)
    kinds = collections.Counter(q["kind"] for q in removed.values())
    print(f"Codex: removed {len(removed)} quests for replaced items ({dict(kinds)}), rewired {rewired} dependants, "
          f"dropped {dropped_chapters} empty chapters")
    return 0


def _reage_over_age_items(codex: dict[int, list[dict[str, Any]]], ages_map: dict[str, int]) -> tuple[int, int]:
    """Relocate Codex workshop/resources quests whose item Age (or dependency Age) exceeds their chapter Age.

    Preserves quest keys and chapter entry invariants while ensuring `emit()` never silently drops valid quests
    after `config/oalgocraft/ages.json` raises an item's Age. Returns `(moved_count, dropped_chapters)`.
    """
    orig_age: dict[str, int] = {}
    target_age: dict[str, int] = {}
    entry_keys: set[str] = set()
    by_key: dict[str, dict[str, Any]] = {}
    for age, chapters in codex.items():
        for ch in chapters:
            for q in ch["quests"]:
                k = q["key"]
                by_key[k] = q
                if q["kind"] == "entry":
                    entry_keys.add(k)
                    continue
                orig_age[k] = age
                t_age = age
                item_id = q.get("item")
                if not item_id:
                    for t in q.get("tasks", []):
                        if t.get("type") == "item" and t.get("item"):
                            item_id = t["item"]
                            break
                if item_id and item_id in ages_map and ages_map[item_id] > t_age:
                    t_age = min(16, ages_map[item_id])
                target_age[k] = t_age

    # Transitive closure (O(V+E)): if quest B depends on quest A and A moved to a later Age, raise B too.
    dependents: dict[str, list[str]] = defaultdict(list)
    for k, q in by_key.items():
        if k in entry_keys:
            continue
        for dep in q.get("depends_on", []):
            if dep in target_age:
                dependents[dep].append(k)
    queue = collections.deque(k for k in target_age if dependents.get(k))
    in_queue = set(queue)
    while queue:
        dep = queue.popleft()
        in_queue.discard(dep)
        dep_age = target_age[dep]
        for child in dependents[dep]:
            if dep_age > target_age[child]:
                target_age[child] = dep_age
                if child not in in_queue and dependents.get(child):
                    queue.append(child)
                    in_queue.add(child)

    moved_keys = {k for k, a in target_age.items() if a > orig_age[k]}
    if not moved_keys:
        return 0, 0

    relocated: dict[int, list[dict[str, Any]]] = defaultdict(list)
    dropped_chapters = 0
    for age in sorted(codex):
        keep_chapters = []
        for ch in codex[age]:
            kept_qs = []
            for q in ch["quests"]:
                if q["key"] in moved_keys:
                    new_age = target_age[q["key"]]
                    q["age"] = new_age
                    if q["kind"] == "workshop":
                        q["rewards"] = [{"type": "xp", "amount": 4 + 2 * new_age}]
                    elif q["kind"] == "resources":
                        q["rewards"] = [{"type": "xp", "amount": 5 + 2 * new_age}]
                    relocated[new_age].append(q)
                else:
                    kept_qs.append(q)
            if not any(q["kind"] != "entry" for q in kept_qs):
                dropped_chapters += 1
                continue
            ch["quests"] = kept_qs
            ch_icon = ch.get("icon", "")
            if ch_icon in ages_map and ages_map[ch_icon] > age:
                safe_icon = next(
                    (q.get("item") for q in kept_qs
                     if q["kind"] != "entry" and q.get("item") and ages_map.get(q["item"], 99) <= age),
                    "minecraft:book",
                )
                ch["icon"] = safe_icon
                for q in kept_qs:
                    if q["kind"] == "entry":
                        q["icon"] = safe_icon
            keep_chapters.append(ch)
        codex[age] = keep_chapters

    mod_names: dict[str, str] | None = None
    for new_age, qs in sorted(relocated.items()):
        chapters = codex.setdefault(new_age, [])
        res_qs = [q for q in qs if q["kind"] == "resources"]
        work_qs = [q for q in qs if q["kind"] == "workshop"]
        other_qs = [q for q in qs if q["kind"] not in ("resources", "workshop")]

        def _append_to_chapter(ch: dict[str, Any], batch: list[dict[str, Any]]) -> None:
            root_key = next((x["key"] for x in ch["quests"] if x["kind"] == "entry"), f"a{new_age:02d}_start")
            existing = {x["key"] for x in ch["quests"]}
            for q in sorted(batch, key=lambda x: (x.get("depth", 0), x["key"])):
                if q["key"] in existing:
                    continue
                valid_deps = [
                    d for d in q.get("depends_on", [])
                    if d not in entry_keys and d in target_age and target_age[d] <= new_age
                ]
                q["depends_on"] = valid_deps[:MAX_DEPS] or [root_key]
                ch["quests"].append(q)
                existing.add(q["key"])

        if res_qs:
            rch = next((c for c in chapters if c.get("slug", "").startswith("resources_")), None)
            if rch is None:
                rch = kind_chapters("resources", res_qs, age=new_age)[0]
                wire(new_age, rch, {})
                chapters.append(rch)
            else:
                _append_to_chapter(rch, res_qs)

        if work_qs:
            by_ns: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for q in work_qs:
                by_ns[q.get("ns") or q.get("item", "").split(":", 1)[0]].append(q)
            misc_batch: list[dict[str, Any]] = []
            for ns, batch in sorted(by_ns.items()):
                existing_ns = next((c for c in chapters if c.get("slug", "").startswith(f"w_{ns}_")), None)
                if existing_ns is not None:
                    _append_to_chapter(existing_ns, batch)
                elif len(batch) >= OWN_CHAPTER_MIN:
                    lst = sorted(batch, key=lambda q: (q.get("depth", 0), q["key"]))
                    if mod_names is None:
                        mod_names = mod_display_names()
                    name = mod_names.get(ns, ns)
                    new_ch = {
                        "slug": f"w_{ns}_0",
                        "title": f"Workshop: {name}",
                        "title_it": f"Officina: {name}",
                        "icon": lst[-1].get("item", "minecraft:book"),
                        "quests": [],
                    }
                    wire(new_age, new_ch, {})
                    _append_to_chapter(new_ch, lst)
                    chapters.append(new_ch)
                else:
                    misc_batch.extend(batch)
            if misc_batch:
                mch = next((c for c in chapters if c.get("slug", "").startswith("w_misc_")), None)
                if mch is None:
                    lst = sorted(misc_batch, key=lambda q: (q.get("ns", ""), q.get("depth", 0), q["key"]))
                    mch = {
                        "slug": "w_misc_1",
                        "title": "Workshop: Miscellany 1",
                        "title_it": "Officina: Varie 1",
                        "icon": lst[0].get("item", "minecraft:book"),
                        "quests": [],
                    }
                    wire(new_age, mch, {})
                    _append_to_chapter(mch, lst)
                    chapters.append(mch)
                else:
                    _append_to_chapter(mch, misc_batch)

        if other_qs:
            for q in other_qs:
                kind = q["kind"]
                kch = next((c for c in chapters if c.get("slug", "").startswith(f"{kind}_")), None)
                if kch is None:
                    kch = kind_chapters(kind, [q], age=new_age)[0]
                    wire(new_age, kch, {})
                    chapters.append(kch)
                else:
                    _append_to_chapter(kch, [q])

    return len(moved_keys), dropped_chapters


def reage_items() -> int:
    """Move over-age Codex workshop/resources quests to their actual ages.json Age in-place."""
    codex = load_codex()
    if not codex:
        raise SystemExit("no quests/codex/codex_*.json found to reage")
    _, ages_map, _, _, _ = _registry_sets()
    moved, dropped = _reage_over_age_items(codex, ages_map)
    if moved or dropped:
        write_codex(codex)
    print(f"Codex reage-items: moved={moved}, dropped_chapters={dropped}")
    return 0


def polish_codex():
    """Polish existing quests/codex/codex_01..16.json in-place:
    1. Fix misclassified bosses (Chaos Guardian, Cataclysm/Aquamirae/LegendaryMonsters/Bloxys) & move Overgrown Colossus -> Age 9.
    2. Prune sub-entity/technical/duplicate bestiary quests matching SUMMONED / BESTIARY_EXCLUDE_EXACT.
    3. Gate workshop recipe citations by machine Age & penalize reverse block/slab/sack unpack recipes.
    4. Translate 100% of recipe stations in description_it, localize nouns/dims/mod labels, and fix Age 1-4 chapter icons.
    """
    codex = load_codex()
    if not codex:
        raise SystemExit("no quests/codex/codex_*.json found to polish")
    cfg = json.loads(AGES_JSON.read_text(encoding="utf-8"))
    ns_age = {k: int(v) for k, v in cfg.get("namespaces", {}).items()}
    valid_items, ages_map, _, _, _ = _registry_sets()
    recipes: dict[str, list[tuple[str, list[str]]]] = defaultdict(list)
    rec_text = _read_reg_text("recipes.tsv")
    if rec_text:
        for line in rec_text.splitlines()[1:]:
            parts = line.split("\t")
            if len(parts) >= 5:
                ing = [i for i in parts[4].split(",") if i and i != "minecraft:air"]
                recipes[parts[2]].append((parts[1], ing))

    gated = stations_fixed = titles_localized = bosses_fixed = pruned = icons_fixed = moved_entities = 0
    relocated: dict[int, list[dict[str, Any]]] = defaultdict(list)

    for age, chapters in sorted(codex.items()):
        age_it = AGE_TITLES_IT[age - 1]
        for ch in chapters:
            # Fix Age-unsafe chapter icons (e.g. raw_iron / iron_sword / void_worm_effigy on Ages 1-4)
            slug = ch.get("slug", "")
            ch_kind = slug.split("_")[0]
            ch_icon = ch.get("icon", "")
            new_ch_icon = _age_chapter_icon(ch_kind, age, ch_icon)
            if new_ch_icon == ch_icon and (ch_icon == "alexsmobs:void_worm_effigy" or (ch_icon in ages_map and ages_map[ch_icon] > age)):
                safe_q = next(
                    (q.get("item") for q in ch["quests"]
                     if q.get("item") and q["item"] != "alexsmobs:void_worm_effigy" and ages_map.get(q["item"], 99) <= age),
                    None,
                )
                new_ch_icon = safe_q or "minecraft:book"
            if new_ch_icon != ch_icon:
                ch["icon"] = new_ch_icon
                icons_fixed += 1
            ch["title"] = _clean_labels(ch.get("title", ""), italian=False)
            ch["title_it"] = _clean_labels(ch.get("title_it", ch.get("title", "")), italian=True)
            for raw_m, pretty_m in MOD_DISPLAY_OVERRIDES.items():
                if ch["title"].endswith(f": {raw_m}"):
                    ch["title"] = ch["title"][:-len(raw_m)] + pretty_m
                if ch["title_it"].endswith(f": {raw_m}"):
                    ch["title_it"] = ch["title_it"][:-len(raw_m)] + pretty_m

            kept_quests = []
            for q in ch["quests"]:
                if q["kind"] == "entry":
                    q["icon"] = ch["icon"]
                    q["title"] = ch["title"]
                    q["title_it"] = ch["title_it"]
                    q["description"] = [_clean_labels(x, italian=False) for x in q.get("description", [])]
                    q["description_it"] = [_clean_labels(x, italian=True) for x in q.get("description_it", [])]
                    kept_quests.append(q)
                    continue

                # 1. Bestiary: prune sub-entities/dupes, fix misclassified bosses & entity Age overrides
                if q["kind"] == "bestiary":
                    eid = q.get("entity", "")
                    epath = eid.split(":", 1)[-1]
                    if eid in BESTIARY_EXCLUDE_EXACT or SUMMONED.search(epath) or TECHNICAL.search(epath):
                        pruned += 1
                        continue
                    target_age = ENTITY_AGE_OVERRIDES.get(eid, age)
                    if eid in KNOWN_BOSSES and not q.get("boss"):
                        q["boss"] = True
                        if q.get("tasks"):
                            q["tasks"][0]["count"] = 1
                        q["rewards"] = [{"type": "xp", "amount": 60 + 10 * target_age}]
                        en_n = _clean_labels(q["title"].removeprefix("Hunt: ").removeprefix("Defeat "), italian=False)
                        it_n = _clean_labels(q.get("title_it", en_n).removeprefix("Caccia: ").removeprefix("Sconfiggi "), italian=True)
                        q["title"] = f"Defeat {en_n}"
                        q["title_it"] = f"Sconfiggi {it_n}"
                        q["description"] = [f"Defeat {en_n}.", "Prepare armor and food before you go."]
                        q["description_it"] = [f"Sconfiggi {it_n}.", "Prepara armatura e cibo prima di partire."]
                        bosses_fixed += 1
                    if target_age != age:
                        q["age"] = target_age
                        q["rewards"] = [{"type": "xp", "amount": (60 + 10 * target_age) if q.get("boss") else (8 + 3 * target_age)}]
                        relocated[target_age].append(q)
                        moved_entities += 1
                        continue

                # 2. Machine-Age gating + unpack penalty on workshop quests
                if q["kind"] == "workshop" and q.get("description"):
                    m = re.search(r"\(([^)]+)\)\.?$", q["description"][0])
                    item = q.get("item", "")
                    if m and item and item in recipes:
                        st = m.group(1)
                        matching = [rt for rt, _ in recipes[item] if rt.split(":")[-1].replace("_", " ") == st]
                        needs_machine_fix = bool(matching and min(recipe_machine_age(rt, ns_age) for rt in matching) > age)
                        needs_unpack_fix = bool(len(q.get("ingredients", [])) == 1 and _recipe_penalty(item, st, q["ingredients"]) > 0)
                        if needs_machine_fix or needs_unpack_fix:
                            best = None
                            for rt, ing in recipes[item]:
                                if not ing or item in ing:
                                    continue
                                if recipe_machine_age(rt, ns_age) > age:
                                    continue
                                if any(ages_map.get(i, 16) > age for i in ing):
                                    continue
                                pen = _recipe_penalty(item, rt, ing)
                                if best is None or (pen, len(ing)) < (best[2], len(best[1])):
                                    best = (rt, ing, pen)
                            en_name = _clean_labels(q["title"], italian=False).removeprefix("Craft: ")
                            it_name = _localized_title_it(q).removeprefix("Crea: ")
                            if best is not None and (needs_machine_fix or best[2] == 0):
                                new_st = best[0].split(":")[-1].replace("_", " ")
                                new_st_it = translate_station_it(new_st)
                                new_d0 = f"Make {en_name} ({new_st})."
                                new_d0_it = f"Crea {it_name} ({new_st_it})."
                                new_ings = list(dict.fromkeys(best[1]))
                                if new_d0 != q["description"][0] or new_ings != q.get("ingredients", []):
                                    q["description"][0] = new_d0
                                    q["description_it"][0] = new_d0_it
                                    q["ingredients"] = new_ings
                                    gated += 1
                            elif needs_machine_fix:
                                q["description"] = [
                                    f"Obtain {en_name} for your Age {age} workshop.",
                                    "Explore the world or check the recipe viewer for available routes.",
                                ]
                                q["description_it"] = [
                                    f"Ottieni {it_name} per la tua officina dell'{age_it}.",
                                    "Esplora il mondo o controlla il visualizzatore ricette per i metodi disponibili.",
                                ]
                                gated += 1

                # 3. Disambiguate Ad Astra "Space" biome titles with planet orbit name
                if q["kind"] == "atlas" and q.get("dimension") and (
                    q.get("biome") in ("ad_astra:space", "ad_astra:orbit")
                    or q.get("title", "").startswith("Discover: Space")
                ):
                    dim_slug = q["dimension"].split(":", 1)[-1].replace("_", " ")
                    dim_en = DIM_EN.get(dim_slug.lower(), dim_slug.title())
                    dim_it = DIM_IT.get(dim_slug.lower(), dim_en)
                    q["title"] = f"Discover: Space ({dim_en})"
                    q["title_it"] = f"Scopri: Spazio ({dim_it})"

                # 4. Clean mod/dim labels & translate recipe stations in description_it
                q["title"] = _clean_labels(q["title"], italian=False)
                q["description"] = [_clean_labels(x, italian=False) for x in q.get("description", [])]
                old_desc_it = list(q.get("description_it", []))
                new_desc_it = _localize_desc_it(q)
                if new_desc_it != old_desc_it:
                    q["description_it"] = new_desc_it
                    stations_fixed += 1

                # 5. Localize untranslated English nouns in title_it
                old_t_it = q.get("title_it", "")
                new_t_it = _clean_labels(_localized_title_it(q), italian=True)
                if new_t_it != old_t_it:
                    q["title_it"] = new_t_it
                    titles_localized += 1

                # Fix Age-unsafe quest icon on non-item quests (e.g. iron_sword on Ages 1-4)
                if q["kind"] in ("bestiary", "resources") and q.get("icon"):
                    new_qi = _age_chapter_icon(q["kind"], age, q["icon"])
                    if new_qi != q["icon"]:
                        q["icon"] = new_qi
                        icons_fixed += 1
                kept_quests.append(q)
            ch["quests"] = kept_quests

    # Place relocated bestiary bosses into their target Age's bestiary chapter
    for target_age, qs in relocated.items():
        chapters = codex.setdefault(target_age, [])
        bch = next((c for c in chapters if c.get("slug", "").startswith("bestiary_")), None)
        if bch is None:
            bch = kind_chapters("bestiary", qs, age=target_age)[0]
            wire(target_age, bch, {})
            chapters.append(bch)
        else:
            root_key = next((x["key"] for x in bch["quests"] if x["kind"] == "entry"), f"a{target_age:02d}_start")
            existing = {x["key"] for x in bch["quests"]}
            for q in qs:
                if q["key"] not in existing:
                    q["depends_on"] = [root_key]
                    bch["quests"].append(q)

    moved_items, dropped_chapters = _reage_over_age_items(codex, ages_map)
    write_codex(codex)
    print(f"Codex polish: bosses={bosses_fixed}, moved={moved_entities}, reaged_items={moved_items}, "
          f"dropped_chapters={dropped_chapters}, pruned={pruned}, icons={icons_fixed}, "
          f"machine/unpack={gated}, descriptions={stations_fixed}, titles={titles_localized}")
    return 0


def main():
    if "--reage-landmarks" in sys.argv[1:]:
        return reage_landmarks()
    if "--reage-items" in sys.argv[1:]:
        return reage_items()
    if "--unify" in sys.argv[1:]:
        return unify_codex()
    if "--polish" in sys.argv[1:]:
        return polish_codex()
    if not (REG / "names_en_us.json").is_file():
        print(
            f"missing {REG / 'names_en_us.json'} - run python scripts/lang_names.py to rebuild, "
            "or pass --polish explicitly to polish quests/codex/*.json in-place",
            file=sys.stderr,
        )
        return 1
    d = Data()
    quests = build(d)
    codex = organise(quests, d)
    errors, deepest = validate(codex, d)
    if errors:
        print("Codex validation failed:")
        print("\n".join(" - " + e for e in errors[:80]))
        return 1
    write_codex(codex)
    total = 0
    kinds = collections.Counter()
    for age, chapters in codex.items():
        for ch in chapters:
            total += len(ch["quests"])
            kinds.update(q["kind"] for q in ch["quests"])
    print(f"Codex: {total} quests in {sum(len(c) for c in codex.values())} chapters, longest chain {deepest}; "
          + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items())))
    for age in range(1, 17):
        print(f"  Age {age:2d}: {sum(len(c['quests']) for c in codex.get(age, []))} quests, {len(codex.get(age, []))} chapters")
    return 0


if __name__ == "__main__":
    sys.exit(main())
