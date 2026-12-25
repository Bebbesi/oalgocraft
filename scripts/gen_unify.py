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
METALS = ["aluminum", "bismuth", "bronze", "cast_iron", "chromium", "cobalt", "constantan", "copper", "draconium",
          "electrum", "gold", "invar", "iridium", "iron", "knightmetal", "lead", "lithium", "magnesium", "netherite",
          "nickel", "osmium", "platinum", "plutonium", "silicon", "silver", "stainless_steel", "steel", "thorium",
          "tin", "titanium", "tungsten", "uranium", "zinc", "brass", "signalum", "lumium", "enderium", "desh",
          "ostrum", "calorite"]
METAL_FORMS = ["c:ingots/{material}", "c:nuggets/{material}", "c:raw_materials/{material}",
               "c:storage_blocks/{material}", "c:storage_blocks/raw_{material}", "c:dusts/{material}",
               "c:plates/{material}", "c:rods/{material}", "c:gears/{material}"]
# Minerals: only their dusts (the gems, crystals and blocks themselves stay as they are).
MINERALS = ["coal", "charcoal", "diamond", "emerald", "lapis", "quartz", "obsidian", "sulfur", "saltpeter", "salt",
            "fluorite", "amethyst"]
MINERAL_FORMS = ["c:dusts/{material}"]

# Items that carry a unified tag but are a different thing: never a target, never replaced.
IGNORED_ITEMS = [
    "spelunkery:raw_magnetite", "spelunkery:raw_magnetite_block",   # magnetite, tagged as raw iron
    "createbigcannons:steel_scrap", "createbigcannons:bronze_scrap",  # Big Cannons scrap, tagged as nuggets
    "tfmg:rebar",                                                     # TFMG concrete reinforcement, tagged as steel rod
    "magistuarmory:steel_plate",                                      # Epic Knights armour part, tagged as steel plate
    "oritech:biosteel_ingot",                                         # Oritech biosteel, its own material
    "cluttered:chiseled_gold_block",                                  # decorative block, tagged as gold storage
]

# Recipe types Almost Unified must leave alone. Create Metallurgy's casting recipes only accept a tag as their result;
# unified, all 51 of them failed to load ("No key tag"), so they keep their tag results.
IGNORED_RECIPE_TYPES = ["cucumber:shaped_tag", "createmetallurgy:casting_in_table", "createmetallurgy:casting_in_basin"]

# Tie-break among the lowest-Age members (earlier = preferred). Items used by the Age quests/gear win before this.
MOD_ORDER = ["minecraft", "create", "bronze", "mekanism", "immersiveengineering", "immersivegeology",
             "immersivetechnology", "immersiveposts", "createaddition", "tconstruct", "iceandfire", "twilightforest",
             "oritech", "createnuclear", "bigreactors", "ad_astra", "enderio", "industrialforegoing",
             "draconicevolution", "moremekanismprocessing", "eidolon_repraised", "occultism", "magistuarmory",
             "primity", "spelunkery", "expandeddelight"]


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
    return ages, tags


def preferred_items() -> set[str]:
    """Item ids the hand-written content names: Age quests, KubeJS scripts and data."""
    ids = set()
    files = glob.glob(str(ROOT / "quests" / "content" / "*.json")) + glob.glob(str(ROOT / "kubejs" / "**" / "*.js"),
                                                                                recursive=True)
    for f in files:
        ids.update(re.findall(r"['\"]([a-z0-9_.-]+:[a-z0-9_/.-]+)['\"]", Path(f).read_text(encoding="utf-8",
                                                                                          errors="replace")))
    return ids


def unify_tags(tags) -> dict[str, list[str]]:
    """Every concrete unified tag (placeholders filled) that has 2+ members after IGNORED_ITEMS."""
    wanted = {}
    for forms, materials in ((METAL_FORMS, METALS), (MINERAL_FORMS, MINERALS)):
        for form in forms:
            for mat in materials:
                t = form.replace("{material}", mat)
                members = [i for i in tags.get(t, []) if i not in IGNORED_ITEMS]
                if len(members) > 1:
                    wanted[t] = members
    return wanted


def mod_rank(item: str) -> int:
    ns = item.split(":", 1)[0]
    return MOD_ORDER.index(ns) if ns in MOD_ORDER else len(MOD_ORDER)


def pick_targets(ages, tags):
    pref = preferred_items()
    out = {}
    for t, members in sorted(unify_tags(tags).items()):
        low = min(ages.get(i, 16) for i in members)
        cands = [i for i in members if ages.get(i, 16) == low]
        cands.sort(key=lambda i: (i not in pref, mod_rank(i), i))
        out[t] = (cands[0], members, low)
    return out


def check(ages, targets) -> list[str]:
    bad = []
    for t, (target, members, low) in targets.items():
        if ages.get(target, 16) != min(ages.get(i, 16) for i in members):
            bad.append(f"{t}: target {target} Age {ages.get(target)} but the tag's lowest Age is {low}")
        if target in IGNORED_ITEMS:
            bad.append(f"{t}: target {target} is ignored")
    return bad


def main():
    if "--compare" in sys.argv:
        i = sys.argv.index("--compare")
        rc = compare(Path(sys.argv[i + 1]), Path(sys.argv[i + 2]))
        if "--duplicates" in sys.argv:
            rc |= 1 if check_duplicates(Path(sys.argv[i + 1]), Path(sys.argv[sys.argv.index("--duplicates") + 1])) else 0
        sys.exit(rc)
    src = Path(sys.argv[sys.argv.index("--dump") + 1]) if "--dump" in sys.argv else REG
    ages, tags = load(src)
    targets = pick_targets(ages, tags)
    for t, (target, members, low) in targets.items():
        print(f"{t:34s} Age {low:2d} -> {target}   ({len(members) - 1} replaced)")
    bad = check(ages, targets)
    if "--check" not in sys.argv:
        write_config(targets, {i.split(":", 1)[0] for i in ages})
    if bad:
        print("\n".join(["AGE CHECK FAILED"] + bad)); sys.exit(1)
    print(f"{len(targets)} tags, {sum(len(m) - 1 for _, m, _ in targets.values())} items folded into a target")


def write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def unification_file(forms, placeholder, overrides, namespaces):
    return {
        "mod_priorities": [m for m in MOD_ORDER if m in namespaces],
        "priority_overrides": dict(sorted(overrides.items())),
        "stone_variants": ["stone", "andesite", "deepslate", "diorite", "granite", "netherrack", "end_stone"],
        "tags": [f.replace("{material}", "{" + placeholder + "}") for f in forms],
        "ignored_tags": [],
        "ignored_items": IGNORED_ITEMS,
        "ignored_recipe_types": IGNORED_RECIPE_TYPES,
        "ignored_recipe_ids": [],
        "recipe_viewer_hiding": True,
        "loot_unification": True,
        "ignored_loot_tables": [],
    }


def write_config(targets, namespaces):
    """Almost Unified 1.4 config: placeholders.json, unification/materials.json (metals), unification/minerals.json.
    priority_overrides takes a mod id per tag, so a target mod must have exactly one item in that tag."""
    over = {"metal": {}, "mineral": {}}
    for t, (target, members, _) in targets.items():
        ns = target.split(":", 1)[0]
        if sum(1 for m in members if m.split(":", 1)[0] == ns) != 1:
            raise SystemExit(f"{t}: {ns} has several items in the tag; a mod-id override can't pick {target}")
        kind = "metal" if any(re.fullmatch(f.replace("{material}", "(" + "|".join(METALS) + ")"), t)
                              for f in METAL_FORMS) else "mineral"
        over[kind][t] = ns
    write_json(OUT.parent / "placeholders.json", {"metal": METALS, "mineral": MINERALS})
    write_json(OUT / "materials.json", unification_file(METAL_FORMS, "metal", over["metal"], namespaces))
    write_json(OUT / "minerals.json", unification_file(MINERAL_FORMS, "mineral", over["mineral"], namespaces))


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
