#!/usr/bin/env python3
"""Almost Unified configuration for OalgoCraft, generated from the game's own tag and Age dumps.

  python scripts/gen_unify.py [--dump DIR]   # write config/almostunified/{placeholders,unification/*}.json, print targets
  python scripts/gen_unify.py --check [--dump DIR]   # only check: fail if a target is not its tag's lowest-Age item
                                         # (DIR: a `/oalgocraft dump` folder; default _build/registry)
  python scripts/gen_unify.py --compare _build/au_off_dump _build/au_on_dump [--duplicates FILE]
                                         # compare two `/oalgocraft dump`s (without / with Almost Unified); FILE is
                                         # Almost Unified's debug duplicates.txt (debug.json "dump_duplicates": true)

Why a generator: Almost Unified picks one target item per tag and makes recipes and loot output it. In this pack an
item's Age comes from config/oalgocraft/ages.json, so two items of the same tag can unlock in different Ages (for
example silver: Eidolon Age 7, Immersive Engineering Age 8, Occultism Age 13). If the target were a later-Age item, a
recipe a player could use would start to output an item that player can't hold yet. So every tag gets an explicit
priority override: the lowest-Age member, ties broken by the items the Age quests and gear use, then by MOD_ORDER.
Recipe outputs therefore only ever move to the same or an earlier Age (checked by --compare).

Only plain materials are unified (ingots, nuggets, raw materials and their blocks, dusts, plates, rods, gears). Ores,
gems and wires are left alone: ore blocks exist in the world (world generation unification stays off), gems are mostly
vanilla, and wire items are placed in the world by several mods (Power Grid's wire connects machines).
Items that only share a tag with a material but are something else are listed in IGNORED_ITEMS.

Input: _build/registry/item_tags.tsv and item_ages.tsv (from `/oalgocraft dump`; Almost Unified does not change tags
apart from its own hide tag) and the item ids used by quests/content and kubejs.
"""
from __future__ import annotations

import collections
import glob
import json
import lzma
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "_build" / "registry"
OUT = ROOT / "config" / "almostunified" / "unification"

# Metals: every form below is unified.
METALS = ["aluminum", "bismuth", "boron", "bronze", "cast_iron", "chromium", "cobalt", "constantan", "copper", "draconium",
          "electrum", "gold", "invar", "iridium", "iron", "knightmetal", "lead", "lithium", "magnesium", "netherite",
          "nickel", "osmium", "palladium", "platinum", "plutonium", "silicon", "silver", "stainless_steel", "steel", "thorium",
          "tin", "titanium", "tungsten", "uranium", "zinc", "brass", "desh", "ostrum", "calorite"]
METAL_FORMS = ["c:ingots/{material}", "c:nuggets/{material}", "c:raw_materials/{material}",
               "c:storage_blocks/{material}", "c:storage_blocks/raw_{material}", "c:dusts/{material}",
               "c:plates/{material}", "c:rods/{material}"]
# Only iron has multiple gear items in the pack; avoid expanding 41 empty/single c:gears/{metal} lookups.
METAL_EXTRA_TAGS = ["c:gears/iron"]
METAL_TAGS = frozenset(f.replace("{material}", m) for f in METAL_FORMS for m in METALS) | frozenset(METAL_EXTRA_TAGS)
# Minerals: only their dusts (the gems, crystals and blocks themselves stay as they are).
MINERALS = ["coal", "charcoal", "diamond", "emerald", "lapis", "quartz", "obsidian", "sulfur", "saltpeter", "salt",
            "fluorite", "amethyst"]
MINERAL_FORMS = ["c:dusts/{material}"]
# Extra mineral tags unified explicitly (same 9:1 compacting ratio across all members; avoids unsafe tags like
# c:storage_blocks/salt (4:1 vs 9:1), c:storage_blocks/emerald (Goety awakened), and c:storage_blocks/quartz (rough)).
MINERAL_EXTRA_TAGS = ["c:storage_blocks/charcoal", "c:storage_blocks/saltpeter"]

# Items that carry a unified tag but are a different thing: never a target, never replaced.
IGNORED_ITEMS = [
    "spelunkery:raw_magnetite", "spelunkery:raw_magnetite_block",   # magnetite, tagged as raw iron
    "magistuarmory:steel_plate",                                      # Epic Knights armour part, tagged as steel plate
    "oritech:biosteel_ingot",                                         # Oritech biosteel, its own material
    "cluttered:chiseled_gold_block",                                  # decorative block, tagged as gold storage
    "nuclearcraftneohaul:fertile_isotope_uranium_block",              # NC fertile isotope block, not plain uranium storage
    "nuclearcraftneohaul:fertile_isotope_plutonium_block",            # NC fertile isotope block, not plain plutonium storage
    "nuclearcraftneohaul:fertile_isotope_neptunium_block",            # NC fertile isotope block, not plain neptunium storage
    "latexcraft:molten_foundry_steel_ingot",                          # LatexCraft molten-latex steel alloy, required by Foundry/Laminator recipes
    "latexcraft:molten_foundry_tempered_plate",                       # LatexCraft tempered crucible plate, required by Laminator recipes
    "latexcraft:steel_laminator_armored_plate",                       # LatexCraft armored rubber-steel plate, required by V3 weapons/Laminator
]
IGNORED_ITEMS_SET = frozenset(IGNORED_ITEMS)
ITEM_ID_RE = re.compile(r"['\"]([a-z0-9_.-]+:[a-z0-9_/.-]+)['\"]")

# Recipe types Almost Unified must leave alone. Create Metallurgy's casting recipes only accept a tag as their result;
# unified, all 51 of them failed to load ("No key tag"), so they keep their tag results.
IGNORED_RECIPE_TYPES = ["cucumber:shaped_tag", "createmetallurgy:casting_in_table", "createmetallurgy:casting_in_basin"]

# Tie-break among the lowest-Age members (earlier = preferred). Items used by the Age quests/gear win before this.
REMOVED_MODS = {"immersivegeology"}

MOD_ORDER = ["minecraft", "create", "bronze", "mekanism", "immersiveengineering",
             "immersivetechnology", "immersiveposts", "createaddition", "tconstruct", "iceandfire", "twilightforest",
             "oritech", "createnuclear", "bigreactors", "nuclearcraftneohaul", "ad_astra", "enderio",
             "industrialforegoing", "celestech", "draconicevolution", "moremekanismprocessing", "eidolon_repraised", "occultism", "magistuarmory",
             "primity", "spelunkery", "expandeddelight", "creatingspace", "createatomic", "quark"]
MOD_RANK = {m: i for i, m in enumerate(MOD_ORDER)}

CANONICAL_MOD_OVERRIDES = {
    "c:dusts/aluminum": "immersiveengineering",
    "c:dusts/amethyst": "moremekanismprocessing",
    "c:dusts/bismuth": "nuclearcraftneohaul",
    "c:dusts/boron": "nuclearcraftneohaul",
    "c:dusts/coal": "oritech",
    "c:dusts/copper": "immersiveengineering",
    "c:dusts/diamond": "createaddition",
    "c:dusts/draconium": "draconicevolution",
    "c:dusts/electrum": "immersiveengineering",
    "c:dusts/emerald": "mekanism",
    "c:dusts/fluorite": "mekanism",
    "c:dusts/gold": "immersiveengineering",
    "c:dusts/iron": "immersiveengineering",
    "c:dusts/lapis": "enderio",
    "c:dusts/lead": "mekanism",
    "c:dusts/lithium": "mekanism",
    "c:dusts/magnesium": "immersivetechnology",
    "c:dusts/netherite": "mekanism",
    "c:dusts/nickel": "immersiveengineering",
    "c:dusts/obsidian": "create",
    "c:dusts/palladium": "nuclearcraftneohaul",
    "c:dusts/platinum": "oritech",
    "c:dusts/quartz": "oritech",
    "c:dusts/salt": "expandeddelight",
    "c:dusts/saltpeter": "spelunkery",
    "c:dusts/silver": "immersiveengineering",
    "c:dusts/steel": "mekanism",
    "c:dusts/sulfur": "spelunkery",
    "c:dusts/thorium": "createnuclear",
    "c:dusts/tin": "mekanism",
    "c:dusts/uranium": "mekanism",
    "c:gears/iron": "industrialforegoing",
    "c:ingots/aluminum": "immersiveengineering",
    "c:ingots/boron": "nuclearcraftneohaul",
    "c:ingots/bronze": "bronze",
    "c:ingots/calorite": "ad_astra",
    "c:ingots/cobalt": "tconstruct",
    "c:ingots/desh": "ad_astra",
    "c:ingots/draconium": "draconicevolution",
    "c:ingots/electrum": "immersiveengineering",
    "c:ingots/knightmetal": "twilightforest",
    "c:ingots/lead": "mekanism",
    "c:ingots/lithium": "nuclearcraftneohaul",
    "c:ingots/magnesium": "immersivetechnology",
    "c:ingots/nickel": "immersiveengineering",
    "c:ingots/ostrum": "ad_astra",
    "c:ingots/palladium": "nuclearcraftneohaul",
    "c:ingots/platinum": "oritech",
    "c:ingots/plutonium": "immersivetechnology",
    "c:ingots/silver": "iceandfire",
    "c:ingots/steel": "mekanism",
    "c:ingots/thorium": "createnuclear",
    "c:ingots/tin": "bronze",
    "c:ingots/titanium": "celestech",
    "c:ingots/uranium": "mekanism",
    "c:ingots/zinc": "create",
    "c:nuggets/aluminum": "immersiveengineering",
    "c:nuggets/bismuth": "spelunkery",
    "c:nuggets/boron": "nuclearcraftneohaul",
    "c:nuggets/bronze": "bronze",
    "c:nuggets/calorite": "ad_astra",
    "c:nuggets/cobalt": "tconstruct",
    "c:nuggets/copper": "minecraft",
    "c:nuggets/desh": "ad_astra",
    "c:nuggets/draconium": "draconicevolution",
    "c:nuggets/electrum": "immersiveengineering",
    "c:nuggets/lead": "mekanism",
    "c:nuggets/lithium": "nuclearcraftneohaul",
    "c:nuggets/magnesium": "nuclearcraftneohaul",
    "c:nuggets/netherite": "tconstruct",
    "c:nuggets/nickel": "immersiveengineering",
    "c:nuggets/ostrum": "ad_astra",
    "c:nuggets/platinum": "oritech",
    "c:nuggets/silver": "iceandfire",
    "c:nuggets/steel": "mekanism",
    "c:nuggets/thorium": "createnuclear",
    "c:nuggets/tin": "bronze",
    "c:nuggets/uranium": "mekanism",
    "c:nuggets/zinc": "create",
    "c:plates/aluminum": "immersiveengineering",
    "c:plates/copper": "create",
    "c:plates/electrum": "immersiveengineering",
    "c:plates/gold": "create",
    "c:plates/iron": "create",
    "c:plates/nickel": "immersiveengineering",
    "c:plates/steel": "immersiveengineering",
    "c:plates/zinc": "createaddition",
    "c:raw_materials/aluminum": "immersiveengineering",
    "c:raw_materials/cobalt": "tconstruct",
    "c:raw_materials/lead": "mekanism",
    "c:raw_materials/lithium": "nuclearcraftneohaul",
    "c:raw_materials/magnesium": "immersivetechnology",
    "c:raw_materials/nickel": "immersiveengineering",
    "c:raw_materials/silver": "iceandfire",
    "c:raw_materials/thorium": "createnuclear",
    "c:raw_materials/tin": "bronze",
    "c:raw_materials/uranium": "mekanism",
    "c:rods/copper": "immersiveposts",
    "c:rods/electrum": "immersiveposts",
    "c:rods/gold": "immersiveposts",
    "c:rods/iron": "immersiveengineering",
    "c:rods/steel": "immersiveengineering",
    "c:storage_blocks/aluminum": "immersiveengineering",
    "c:storage_blocks/bronze": "bronze",
    "c:storage_blocks/charcoal": "quark",
    "c:storage_blocks/cobalt": "tconstruct",
    "c:storage_blocks/electrum": "immersiveengineering",
    "c:storage_blocks/knightmetal": "twilightforest",
    "c:storage_blocks/lead": "mekanism",
    "c:storage_blocks/magnesium": "immersivetechnology",
    "c:storage_blocks/nickel": "immersiveengineering",
    "c:storage_blocks/platinum": "oritech",
    "c:storage_blocks/raw_aluminum": "immersiveengineering",
    "c:storage_blocks/raw_cobalt": "tconstruct",
    "c:storage_blocks/raw_lead": "mekanism",
    "c:storage_blocks/raw_nickel": "immersiveengineering",
    "c:storage_blocks/raw_silver": "iceandfire",
    "c:storage_blocks/raw_thorium": "createnuclear",
    "c:storage_blocks/raw_tin": "bronze",
    "c:storage_blocks/raw_uranium": "mekanism",
    "c:storage_blocks/saltpeter": "spelunkery",
    "c:storage_blocks/silicon": "oritech",
    "c:storage_blocks/silver": "iceandfire",
    "c:storage_blocks/steel": "mekanism",
    "c:storage_blocks/thorium": "createnuclear",
    "c:storage_blocks/tin": "bronze",
    "c:storage_blocks/uranium": "mekanism",
}


def read_tsv(name: str, root: Path = REG):
    p = root / name
    if p.is_file():
        rows = p.read_text(encoding="utf-8").splitlines()
    else:
        xz = ROOT / "ci" / "registry" / (name + ".xz")
        if not xz.is_file():
            raise FileNotFoundError(f"missing {p} and fallback {xz}")
        with lzma.open(xz, "rt", encoding="utf-8") as fh:
            rows = fh.read().splitlines()
    return [r.split("\t") for r in rows[1:] if r]


def load(root: Path = REG):
    ages = {r[0]: int(r[1]) for r in read_tsv("item_ages.tsv", root)}
    tags = collections.defaultdict(list)
    for r in read_tsv("item_tags.tsv", root):
        if len(r) > 1:
            for t in r[1].split(","):
                if t:
                    tags[t].append(r[0])
    ages_json = ROOT / "config" / "oalgocraft" / "ages.json"
    if ages_json.is_file():
        ages_cfg = json.loads(ages_json.read_text(encoding="utf-8"))
        tag_ages = ages_cfg.get("tags", {})
        exact_map = ages_cfg.get("items", {})
        exempt_set = set(ages_cfg.get("exempt_items", []))
        for item in exempt_set:
            if item in ages:
                ages[item] = 0
        for item, age in exact_map.items():
            if item in ages and item not in exempt_set:
                ages[item] = int(age)
        exact_items = set(exact_map) | exempt_set
        item_tag_min = {}
        for t, age in tag_ages.items():
            for item in tags.get(t.lstrip("#"), []):
                if item not in exact_items and item in ages:
                    prev = item_tag_min.get(item)
                    if prev is None or age < prev:
                        item_tag_min[item] = age
        for item, age in item_tag_min.items():
            ages[item] = age
    return ages, tags


def preferred_items() -> set[str]:
    """Item ids the hand-written content names: Age quests and KubeJS scripts."""
    ids = set()
    files = glob.glob(str(ROOT / "quests" / "content" / "*.json")) + glob.glob(str(ROOT / "kubejs" / "**" / "*.js"),
                                                                                recursive=True)
    for f in files:
        if Path(f).name in ("unify_recipes.js", "unify_loot.js"):
            continue
        ids.update(ITEM_ID_RE.findall(Path(f).read_text(encoding="utf-8", errors="replace")))
    return ids


def unify_tags(tags) -> dict[str, list[str]]:
    """Every concrete unified tag (placeholders filled) that has 2+ members after IGNORED_ITEMS."""
    wanted = {}
    for forms, materials in ((METAL_FORMS, METALS), (MINERAL_FORMS, MINERALS)):
        for form in forms:
            for mat in materials:
                t = form.replace("{material}", mat)
                members = [i for i in tags.get(t, []) if i not in IGNORED_ITEMS_SET and i.split(":", 1)[0] not in REMOVED_MODS]
                if len(members) > 1:
                    wanted[t] = members
    for t in (*METAL_EXTRA_TAGS, *MINERAL_EXTRA_TAGS):
        members = [i for i in tags.get(t, []) if i not in IGNORED_ITEMS_SET and i.split(":", 1)[0] not in REMOVED_MODS]
        if len(members) > 1:
            wanted[t] = members
    return wanted


def mod_rank(item: str) -> int:
    ns = item.split(":", 1)[0]
    return MOD_RANK.get(ns, len(MOD_ORDER))


def pick_targets(ages, tags, pref: set[str] | None = None):
    if pref is None:
        pref = preferred_items()
    out = {}
    for t, members in sorted(unify_tags(tags).items()):
        low = min(ages.get(i, 16) for i in members)
        cands = [i for i in members if ages.get(i, 16) == low]
        canon = CANONICAL_MOD_OVERRIDES.get(t)
        cands.sort(key=lambda i: (i.split(":", 1)[0] != canon, i not in pref, mod_rank(i), i))
        out[t] = (cands[0], members, low)
    return out


def check(ages, targets) -> list[str]:
    bad = []
    for t, (target, members, low) in targets.items():
        if ages.get(target, 16) != min(ages.get(i, 16) for i in members):
            bad.append(f"{t}: target {target} Age {ages.get(target)} but the tag's lowest Age is {low}")
        if target in IGNORED_ITEMS_SET:
            bad.append(f"{t}: target {target} is ignored")
    return bad


def split_overrides(targets) -> dict[str, dict[str, str]]:
    """Split target mod-id overrides into metal vs mineral config maps."""
    over = {"metal": {}, "mineral": {}}
    for t, (target, members, _) in targets.items():
        ns = target.split(":", 1)[0]
        if sum(1 for m in members if m.split(":", 1)[0] == ns) != 1:
            raise SystemExit(f"{t}: {ns} has several items in the tag; a mod-id override can't pick {target}")
        kind = "metal" if t in METAL_TAGS else "mineral"
        over[kind][t] = ns
    return {k: dict(sorted(v.items())) for k, v in over.items()}


def check_config_sync(targets) -> list[str]:
    bad = []
    expected = split_overrides(targets)
    for kind, filename in (("metal", "materials.json"), ("mineral", "minerals.json")):
        path = OUT / filename
        if not path.is_file():
            bad.append(f"missing {path.relative_to(ROOT).as_posix()}")
            continue
        actual = json.loads(path.read_text(encoding="utf-8")).get("priority_overrides", {})
        if actual != expected[kind]:
            for tag in sorted(set(actual) | set(expected[kind])):
                if actual.get(tag) != expected[kind].get(tag):
                    bad.append(f"{filename}: {tag} committed={actual.get(tag)!r} generated={expected[kind].get(tag)!r}")
    return bad


def main():
    if "--compare" in sys.argv:
        i = sys.argv.index("--compare")
        rc = compare(Path(sys.argv[i + 1]), Path(sys.argv[i + 2]))
        if "--duplicates" in sys.argv:
            rc |= 1 if check_duplicates(Path(sys.argv[i + 1]), Path(sys.argv[sys.argv.index("--duplicates") + 1])) else 0
        sys.exit(rc)
    custom_dump = "--dump" in sys.argv
    src = Path(sys.argv[sys.argv.index("--dump") + 1]) if custom_dump else REG
    ages, tags = load(src)
    targets = pick_targets(ages, tags)
    for t, (target, members, low) in targets.items():
        print(f"{t:34s} Age {low:2d} -> {target}   ({len(members) - 1} replaced)")
    bad = check(ages, targets)
    if "--check" not in sys.argv:
        write_config(targets, {i.split(":", 1)[0] for i in ages})
    elif not custom_dump:
        bad.extend(check_config_sync(targets))
    if bad:
        print("\n".join(["AGE CHECK FAILED"] + bad)); sys.exit(1)
    print(f"{len(targets)} tags, {sum(len(m) - 1 for _, m, _ in targets.values())} items folded into a target")


def write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(data, indent=2) + "\n")


def unification_file(forms, placeholder, overrides, namespaces, extra_tags=()):
    return {
        "mod_priorities": [m for m in MOD_ORDER if m in namespaces and m not in REMOVED_MODS],
        "priority_overrides": dict(sorted(overrides.items())),
        "stone_variants": [],
        "tags": [f.replace("{material}", "{" + placeholder + "}") for f in forms] + list(extra_tags),
        "ignored_tags": [],
        "ignored_items": IGNORED_ITEMS,
        "ignored_recipe_types": IGNORED_RECIPE_TYPES,
        "ignored_recipe_ids": [],
        "recipe_viewer_hiding": True,
        # Disabled because RecipeManagerMixin is omitted on MC 26.4; kubejs/server_scripts/unify_loot.js owns loot.
        "loot_unification": False,
        "ignored_loot_tables": [],
    }


def write_config(targets, namespaces):
    """Almost Unified 1.4 config: placeholders.json, unification/materials.json (metals), unification/minerals.json.
    priority_overrides takes a mod id per tag, so a target mod must have exactly one item in that tag."""
    over = split_overrides(targets)
    write_json(OUT.parent / "placeholders.json", {"metal": METALS, "mineral": MINERALS})
    write_json(OUT / "materials.json", unification_file(METAL_FORMS, "metal", over["metal"], namespaces,
                                                        extra_tags=METAL_EXTRA_TAGS))
    write_json(OUT / "minerals.json", unification_file(MINERAL_FORMS, "mineral", over["mineral"], namespaces,
                                                       extra_tags=MINERAL_EXTRA_TAGS))


def recipes(root: Path):
    out = {}
    for r in read_tsv("recipes.tsv", root):
        r += [""] * (5 - len(r))
        out[r[0]] = {"type": r[1], "result": r[2], "count": r[3], "ingredients": r[4]}
    return out


def compare(off: Path, on: Path) -> int:
    """Recipes of the two dumps by id. Fails if a recipe output moved to a later Age, if a recipe disappeared that
    was not a duplicate (its output no longer made by any recipe), or if a recipe still outputs a replaced item."""
    ages, tags = load(off)
    targets = pick_targets(ages, tags)
    replaced = {m: t for _, (t, ms, _) in targets.items() for m in ms if m != t}
    a, b = recipes(off), recipes(on)
    made_on = collections.Counter(r["result"] for r in b.values())
    changed = later = 0
    problems = []
    for rid, r in a.items():
        if rid not in b:
            continue
        x, y = r["result"], b[rid]["result"]
        if x != y:
            changed += 1
            if ages.get(y, 16) > ages.get(x, 16):
                later += 1
                problems.append(f"later Age: {rid}: {x} (Age {ages.get(x)}) -> {y} (Age {ages.get(y)})")
    gone = [rid for rid in a if rid not in b]
    lost = [f"{rid} ({a[rid]['result']})" for rid in gone
            if a[rid]["result"] and made_on[replaced.get(a[rid]["result"], a[rid]["result"])] == 0]
    still = sorted({f"{rid}: {r['result']}" for rid, r in b.items() if r["result"] in replaced})
    broken = sorted(parse_errors(on) - parse_errors(off))
    print(f"recipes: {len(a)} without, {len(b)} with Almost Unified ({len(gone)} duplicates removed, "
          f"{len([r for r in b if r not in a])} new)")
    print(f"outputs changed to the target item: {changed}; moved to a later Age: {later}")
    print(f"removed recipes whose output no recipe makes any more: {len(lost)}")
    for line in lost[:40]:
        print("   ", line)
    print(f"recipes that still output a replaced item: {len(still)}")
    for line in still[:40]:
        print("   ", line)
    for line in problems[:40]:
        print("   ", line)
    print(f"recipes that fail to load only with Almost Unified: {len(broken)}")
    for line in broken[:40]:
        print("   ", line)
    return 1 if (later or lost or broken) else 0


def check_duplicates(off: Path, dup_file: Path) -> int:
    """Almost Unified removes recipes that are identical after unification (debug dump_duplicates writes the groups).
    Each group must really be one recipe: same type, same output and count, and the same ingredients once every item
    is mapped to its tag's target. A group whose members differ was an alternative recipe, and removing it loses a
    way to craft something."""
    ages, tags = load(off)
    rep = {m: t for t, ms, _ in pick_targets(ages, tags).values() for m in ms if m != t}
    rec = recipes(off)

    def norm(rid):
        r = rec.get(rid)
        if r is None:
            return None
        ings = sorted(rep.get(i, i) for i in r["ingredients"].split(",") if i)
        return (r["type"], rep.get(r["result"], r["result"]), r["count"], tuple(ings))

    groups, cur, kind = [], None, ""
    for line in dup_file.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.endswith("{"):
            kind = s[:-1].strip()
        elif line.startswith("\t\t- "):
            cur["members"].append(s[2:])
        elif line.startswith("\t") and s and s != "}":
            cur = {"type": kind, "kept": s, "members": []}
            groups.append(cur)
    bad, unseen = [], []
    for g in groups:
        sigs = {m: norm(m) for m in g["members"]}
        if all(v is None for v in sigs.values()):
            unseen.append(g)   # recipe types the dump doesn't list (Oritech machines): compare their JSON by hand
        elif None in sigs.values() or len(set(sigs.values())) > 1:
            bad.append(g)
    print(f"duplicate groups: {len(groups)}, recipes removed: {sum(len(g['members']) - 1 for g in groups)}, "
          f"groups whose members differ: {len(bad)}, groups not in the dump: {len(unseen)} "
          f"({', '.join(sorted({g['type'] for g in unseen}))})")
    for g in bad[:30]:
        print(f"    {g['type']} kept {g['kept']}")
        for m in g["members"]:
            print(f"        {m}: {norm(m)}")
    return len(bad)


def parse_errors(dump: Path) -> set[str]:
    """Recipe ids the server could not load, from the boot log au_measure.py saved next to the dump."""
    log = dump.parent / "logs" / (dump.name.removesuffix("_dump") + ".log")
    if not log.exists():
        raise SystemExit(f"missing {log} (written by scripts/au_measure.py)")
    return set(re.findall(r"Parsing error loading recipe (\S+?):? ", log.read_text(encoding="utf-8", errors="replace")))


if __name__ == "__main__":
    main()
