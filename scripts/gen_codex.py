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
import re
from collections import defaultdict
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "_build" / "registry"
OUT = ROOT / "quests" / "codex"
AGES_JSON = ROOT / "config" / "oalgocraft" / "ages.json"
sys.path.insert(0, str(ROOT / "scripts"))
from gen_quests import AGE_KEYS, AGE_TITLES, AGE_TITLES_IT  # noqa: E402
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


def tsv(name):
    p = REG / name
    if not p.exists():
        raise SystemExit(f"missing {p} - run /oalgocraft dump on a server with the current pack")
    rows = p.read_text(encoding="utf-8").splitlines()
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
        self.structures = [l.strip() for l in (REG / "structures.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
        self.structure_dims = structure_ages.load_registry() or {}
        self.structure_rules = structure_ages.StructureRules()
        self.en = json.loads((REG / "names_en_us.json").read_text(encoding="utf-8"))
        self.it = json.loads((REG / "names_it_it.json").read_text(encoding="utf-8"))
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


# Creatures that only exist as someone's summon, clone or projectile cannot be hunted in the wild.
SUMMONED = re.compile(r"(servant|lackey|controlled|summoned|minion|_ally|^ally_|familiar|clone|illusion|"
                      r"phantom_?spirit|spectral|_projectile|_bolt|_spell|tamed|companion|decoy|totem_)")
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


# ----------------------------------------------------------------------------------------------------------------
def build(d: Data):
    items_ok = {}
    for item, age in d.age.items():
        if age < 1 or ":" not in item:
            continue
        ns, path = item.split(":", 1)
        if TECHNICAL.search(path) or d.tags.get(item, set()) & HIDDEN_TAGS:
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
            if not ing or item in ing:
                continue
            a = max([d.age.get(item, 16)] + [d.age.get(i, 16) for i in ing])
            if best is None or a < best[0] or (a == best[0] and len(ing) < len(best[2])):
                best = (a, rtype, ing)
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
        en_d = [f"Make {en} ({station}).",
                ("From: " + ", ".join(n[0] for n in ing_names[:6])) if ing_names else "Check the recipe viewer for the recipe."]
        it_d = [f"Crea {it} ({station}).",
                ("Ingredienti: " + ", ".join(n[1] for n in ing_names[:6])) if ing_names else "Controlla la ricetta nel visualizzatore."]
        add({"kind": "workshop", "key": "cx_w_" + re.sub(r"[^a-z0-9]+", "_", item), "age": craft_age[item],
             "ns": item.split(":")[0], "item": item, "title": f"Craft: {en}", "title_it": f"Crea: {it}",
             "description": en_d, "description_it": it_d, "depth": depth.get(item, 1),
             "ingredients": list(dict.fromkeys(ing)), "tasks": [{"type": "item", "item": item, "count": 1}],
             "rewards": [{"type": "xp", "amount": 4 + 2 * craft_age[item]}]})
    for item, (age, count) in sorted(gather.items()):
        en, it = items_ok[item]
        add({"kind": "resources", "key": "cx_g_" + re.sub(r"[^a-z0-9]+", "_", item), "age": age,
             "ns": item.split(":")[0], "item": item, "title": f"Gather: {en}", "title_it": f"Raccogli: {it}",
             "description": [f"Collect {count} {en}.", "Raw materials feed every recipe of this Age."],
             "description_it": [f"Raccogli {count} {it}.", "Le materie prime alimentano le ricette di questa Età."],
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
        if not en or TECHNICAL.search(path) or SUMMONED.search(path):
            continue
        tags = set(filter(None, e.get("tags", "").split(",")))
        boss = "c:bosses" in tags or "forge:bosses" in tags or path in ("wither", "ender_dragon", "warden", "elder_guardian")
        if ns == "minecraft":
            age = MC_ENTITY_AGE.get(path, 1)
        else:
            age = max(int(d.ns_age.get(ns, 16)), d.ns_dim_age.get(ns, 0))
        age = max(1, min(age, 16))
        count = 1 if boss else 5
        add({"kind": "bestiary", "key": "cx_k_" + re.sub(r"[^a-z0-9]+", "_", eid), "age": age, "ns": ns,
             "entity": eid, "boss": boss,
             "title": (f"Defeat {en}" if boss else f"Hunt: {en}"), "title_it": (f"Sconfiggi {it}" if boss else f"Caccia: {it}"),
             "description": [(f"Defeat {en}." if boss else f"Defeat {count} {en}."),
                             "Prepare armor and food before you go." if boss else "Hostile creatures guard the best resources."],
             "description_it": [(f"Sconfiggi {it}." if boss else f"Sconfiggi {count} {it}."),
                                "Prepara armatura e cibo prima di partire." if boss else "Le creature ostili sorvegliano le risorse migliori."],
             "depth": 0, "ingredients": [], "tasks": [{"type": "kill", "entity": eid, "count": count}],
             "rewards": [{"type": "xp", "amount": (60 + 10 * age) if boss else (8 + 3 * age)}]})

    for dim, biomes in sorted(d.dim_biomes.items()):
        if dim not in d.dim_age:
            continue
        age = d.dim_age[dim]
        dim_en = dim.split(":")[1].replace("_", " ").title()
        for b in sorted(biomes):
            en, it = d.name(("biome",), b)
            if not en:
                continue
            add({"kind": "atlas", "key": "cx_b_" + re.sub(r"[^a-z0-9]+", "_", dim + "_" + b), "age": age,
                 "ns": b.split(":")[0], "biome": b, "dimension": dim,
                 "title": f"Discover: {en}", "title_it": f"Scopri: {it}",
                 "description": [f"Find the {en} biome ({dim_en}).", "Nature's Compass can point the way."],
                 "description_it": [f"Trova il bioma {it} ({dim_en}).", "La Bussola della Natura può indicarti la strada."],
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
        mod = d.mod_names.get(ns, ns)
        add({"kind": "landmarks", "key": "cx_s_" + re.sub(r"[^a-z0-9]+", "_", s), "age": age, "ns": ns, "structure": s,
             "title": f"Locate: {en}", "title_it": f"Trova: {en}",
             "description": [f"Find a {en} ({mod}).", "Explorer's Compass can locate structures."],
             "description_it": [f"Trova la struttura {en} ({mod}).", "La Bussola dell'Esploratore può localizzarla."],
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
            chapters += kind_chapters(kind, [q for q in qs if q["kind"] == kind])
        for ch in chapters:
            wire(age, ch, by_item)
        out[age] = chapters
    return out


KIND_CHAPTERS = {"resources": ("Resources", "Risorse", "minecraft:raw_iron"),
                 "bestiary": ("Bestiary", "Bestiario", "minecraft:iron_sword"),
                 "atlas": ("Atlas", "Atlante", "minecraft:compass"),
                 "landmarks": ("Landmarks", "Luoghi notevoli", "minecraft:map")}


def kind_chapters(kind, quests):
    """One Age's Resources/Bestiary/Atlas/Landmarks quests in chapters of at most WORKSHOP_CHAPTER."""
    en, it, icon = KIND_CHAPTERS[kind]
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
# JSON5 emission (called by gen_quests.py so the Age chapters and the Codex always share one lang file)
def load_codex():
    files = sorted(OUT.glob("codex_*.json"))
    return {json.loads(f.read_text(encoding="utf-8"))["age"]: json.loads(f.read_text(encoding="utf-8"))["chapters"]
            for f in files}


def emit(main_ids: dict[str, int], chapter_dir: Path):
    """Write the Codex chapter JSON5 files; return (chapter_group_ids, en_dict, it_dict, quest_count)."""
    codex = load_codex()
    for old in list(chapter_dir.glob("cx_*.snbt")) + list(chapter_dir.glob("cx_*.json5")):
        old.unlink()
    if not codex:
        return [], {}, {}, 0
    ids = dict(main_ids)
    for age, chapters in codex.items():
        for ch in chapters:
            for q in ch["quests"]:
                ids[q["key"]] = stable_id("quest:" + q["key"])
    hexid = lambda v: f"{v:016X}"
    groups: list[int] = []
    en: dict[str, object] = {}
    it: dict[str, object] = {}
    count = 0
    order = 100
    for age in sorted(codex):
        gid = stable_id(f"chapter_group:codex:{age}")
        groups.append(gid)
        en[f"chapter_group.{hexid(gid)}.title"] = f"Codex - {AGE_TITLES[age - 1]}"
        it[f"chapter_group.{hexid(gid)}.title"] = f"Codice - {AGE_TITLES_IT[age - 1]}"
        for ch in codex[age]:
            cid = stable_id(f"chapter:codex:{age}:{ch['slug']}")
            fname = f"cx_{age:02d}_{re.sub(r'[^a-z0-9_]+', '_', ch['slug'])}"
            en[f"chapter.{hexid(cid)}.title"] = ch["title"]
            it[f"chapter.{hexid(cid)}.title"] = ch["title_it"]
            # layout: columns by crafting depth, 10 rows per column block
            cols = collections.defaultdict(list)
            for q in ch["quests"]:
                cols[max(q.get("depth", 0), -1)].append(q)
            pos, x = {}, 0
            for dpt in sorted(cols):
                col = cols[dpt]
                for i in range(0, len(col), 10):
                    for j, q in enumerate(col[i:i + 10]):
                        pos[q["key"]] = (x * 1.5, j * 1.5 - 6.75)
                    x += 1
            quests_out = []
            for q in ch["quests"]:
                count += 1
                qid = ids[q["key"]]
                qx, qy = pos[q["key"]]
                qo = {
                    "id": hexid(qid),
                    "x": float(qx),
                    "y": float(qy),
                    "icon": {"id": q["icon"], "count": 1},
                }
                if q["kind"] != "entry":
                    qo["optional"] = True
                if q["kind"] == "bestiary" and q.get("boss"):
                    qo["shape"] = "gear"
                if q["depends_on"]:
                    qo["dependencies"] = [hexid(ids[dep]) for dep in q["depends_on"]]
                tasks_out = []
                for ti, t in enumerate(q["tasks"]):
                    to = {
                        "id": hexid(stable_id("task:" + q["key"] + f":{ti}")),
                        "type": t["type"],
                    }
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
                qo["tasks"] = tasks_out
                if q["rewards"]:
                    rewards_out = []
                    for ri, r in enumerate(q["rewards"]):
                        rewards_out.append({
                            "id": hexid(stable_id("reward:" + q["key"] + f":{ri}")),
                            "type": r["type"],
                            "xp": r["amount"],
                        })
                    qo["rewards"] = rewards_out
                quests_out.append(qo)
                qh = hexid(qid)
                en[f"quest.{qh}.title"] = q["title"]
                en[f"quest.{qh}.quest_desc"] = list(q["description"])
                it[f"quest.{qh}.title"] = q["title_it"]
                it[f"quest.{qh}.quest_desc"] = list(q["description_it"])
            doc = {
                "id": hexid(cid),
                "group": hexid(gid),
                "order_index": order,
                "filename": fname,
                "icon": {"id": ch["icon"], "count": 1},
                "default_quest_shape": "",
                "default_hide_dependency_lines": False,
                "quests": quests_out,
            }
            order += 1
            (chapter_dir / (fname + ".json5")).write_text(
                json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return groups, en, it, count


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
    for key, (age, q) in keys.items():
        for t in q["tasks"]:
            if t["type"] == "item":
                if not idx.item_known(t["item"]):
                    errors.append(f"{key}: unknown item {t['item']}")
                elif d.age.get(t["item"], 16) > age:
                    errors.append(f"{key}: item {t['item']} is Age {d.age.get(t['item'])} > {age}")
            elif t["type"] == "kill" and t["entity"] not in idx.entities and t["entity"] not in {e["entity"] for e in d.entities}:
                errors.append(f"{key}: unknown entity {t['entity']}")
            elif t["type"] == "biome" and t["biome"] not in idx.biomes and not any(t["biome"] in b for b in d.dim_biomes.values()):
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
    for old in OUT.glob("codex_*.json"):
        old.unlink()
    for age, chapters in sorted(codex.items()):
        (OUT / f"codex_{age:02d}.json").write_text(json.dumps({"age": age, "chapters": chapters}, indent=1,
                                                              ensure_ascii=False) + "\n", encoding="utf-8")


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
        chapters = kind_chapters("landmarks", [q for q in landmarks if q["age"] == age])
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


def main():
    if "--reage-landmarks" in sys.argv[1:]:
        return reage_landmarks()
    if "--unify" in sys.argv[1:]:
        return unify_codex()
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
