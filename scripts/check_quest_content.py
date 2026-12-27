#!/usr/bin/env python3
"""Validate OalgoCraft quest source data: quests/content/age_01.json .. age_16.json.

Owned by the quests agent. `scripts/gen_quests.py` runs this before generating FTB Quests SNBT.

Checks
  1. JSON schema per age file (18-44 quests, >=50% mandatory, titles, 2-4 description lines, categories).
  2. Globally unique quest keys; entry quest a<NN>_start (depends on a<NN-1>_complete, or nothing for Age 1);
     final quest a<NN>_complete depends on EXACTLY all other mandatory quests of its age and requires oalgocraft:relic_<key>.
  3. Every dependency exists, no cycles, never on a later age, mandatory never depends on optional,
     every non-entry quest has >=1 dependency and is reachable from its age's entry quest (FTB shows quests
     without dependencies unconditionally, which would break the "hidden until reached" visibility).
  4. Longest dependency chain < 1000 (FTB Quests DependencyDepthException limit).
  5. IDs exist: items/blocks in _build/registry/items.txt (+ contract KubeJS ids + _build/registry/kubejs_items.txt),
     entities in entities.txt, dimensions in dimensions.txt, structures/advancements scanned from the MC server jar,
     mod jars and kubejs/data.
  6. Item ages: task + reward items resolved through config/oalgocraft/ages.json using the contract order
     (exempt_items -> items -> patterns -> tags -> namespaces -> fallback_age). If the core mod's dump
     (`item_ages.tsv`) exists it is used instead (it also resolves tags). An item resolving to a LATER age than the
     chapter is an error. While ages.json is still unpopulated, an internal design table (PLANNED_*) is used and
     violations of it are reported as warnings.
  7. Text safety for FTB Library's text parser: no bare '&' (only colour codes &0-&f, &k-&o, &r, &#RRGGBB) and no '{' '}'.

Usage:  python scripts/check_quest_content.py [--strict-warnings] [--quiet]
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import lzma
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIR = ROOT / "quests" / "content"
REG = ROOT / "_build" / "registry"
CI_REG = ROOT / "ci" / "registry"
AGES_JSON = ROOT / "config" / "oalgocraft" / "ages.json"
INDEX_CACHE = ROOT / "_build" / "registry" / "quest_index_cache.json"
GENERATED_CHAPTERS_DIR = ROOT / "config" / "ftbquests" / "quests" / "chapters"

AGE_KEYS = ["primitive", "stone", "copper", "bronze", "iron", "medieval", "renaissance", "industrial",
            "electrical", "atomic", "futuristic", "cosmic", "divine", "dimensional", "oblivion", "singularity"]
KEY_AGE = {k: i + 1 for i, k in enumerate(AGE_KEYS)}

ALLOWED_CATEGORIES = [
    "Getting Started", "Survival", "Mining", "Crafting", "Weapons and Armor", "Exploration", "Bosses",
    "Magic", "Technology", "Automation", "Farming", "Storage", "Dimensions", "Research", "Endgame",
]
TASK_TYPES = {"item", "checkmark", "kill", "dimension", "structure", "advancement", "observation", "biome", "xp"}
REWARD_TYPES = {"item", "xp", "xp_levels", "choice", "random", "command"}
GEAR = ["pickaxe", "axe", "shovel", "hoe", "sword", "spear", "dagger", "greatsword", "halberd", "battle_axe",
        "helmet", "chestplate", "leggings", "boots"]
ATTUNEMENT_AGES = [7, 9, 13, 14, 15, 16]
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


def contract_custom_items() -> dict[str, int]:
    """Custom OalgoCraft item ids from the checked KubeJS gear spec and progression registrations."""
    out: dict[str, int] = {}
    spec_path = ROOT / "scripts" / "gear_spec.json"
    if spec_path.is_file():
        try:
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
            out.update({item: int(value["age"]) for item, value in spec.items()})
        except (OSError, ValueError, KeyError, TypeError):
            pass
    for k in AGE_KEYS:
        a = KEY_AGE[k]
        out[f"oalgocraft:relic_{k}"] = a
    for a in ATTUNEMENT_AGES:
        out[f"oalgocraft:attunement_age{a:02d}"] = a
    out["oalgocraft:age_guide"] = 1
    out["oalgocraft:singularity_catalyst"] = 16
    return out


# --------------------------------------------------------------------------------------------------
# Planned (design) ages used only while ages.json has no mapping yet.  Warnings, not errors.
# --------------------------------------------------------------------------------------------------
PLANNED_NAMESPACE_AGE: dict[str, int] = {
    "minecraft": 1, "twigs": 1, "spearsmod": 1, "simple_flint_tools": 1, "notreepunchingremastered": 1,
    "naturalist": 1, "comforts": 1, "primity": 1, "nourished": 1, "ftbquests": 1,
    "farmersdelight": 2, "justhammers": 2, "supplementaries": 2, "handcrafted": 2,
    "ironfurnaces": 3, "spelunkery": 3, "aquaculture": 3,
    "the_bumblezone": 4, "magistuarmory": 4, "productivebees": 4,
    "aether": 5, "deep_aether": 5, "mowziesmobs": 4, "artifacts": 5, "waystones": 6,
    "simplyswords": 6, "guardvillagers": 6, "immersive_armors": 6, "undergarden": 6, "armoroftheages": 6,
    "ars_nouveau": 7, "irons_spellbooks": 7, "eidolon_repraised": 7, "hexerei": 7, "forbidden_arcanus": 7,
    "create": 8, "railways": 8, "createbigcannons": 8, "tfmg": 8, "immersiveengineering": 8, "pneumaticcraft": 8,
    "sophisticatedstorage": 8, "sophisticatedbackpacks": 8, "storagedrawers": 8, "immersive_aircraft": 8,
    "pointblank": 8, "create_enchantment_industry": 8, "createdieselgenerators": 8,
    "createaddition": 9, "powah": 9, "enderio": 9, "refinedstorage": 9, "oritech": 9,
    "functionalstorage": 9, "toms_storage": 9,
    "mekanism": 10, "mekanismgenerators": 10, "mekanismtools": 10, "mekanismadditions": 10, "createnuclear": 10,
    "industrialforegoing": 10, "deeperdarker": 10, "enderscape": 10,
    "ad_astra": 11, "computercraft": 11, "advancedperipherals": 11, "ae2": 11, "ironjetpacks": 11, "cccbridge": 11,
    "ae2wtlib": 11, "sfm": 11,
    "eternal_starlight": 12, "extendedae": 12, "advanced_ae": 12, "appmek": 12,
    "occultism": 13, "malum": 13, "relics": 13, "mysticalagriculture": 13, "mysticalagradditions": 13,
    "draconicevolution": 14, "rftoolsbase": 14, "rftoolsutility": 14, "xnet": 14,
    "goety": 15, "cataclysm": 15,
    "avaritia": 16,
}
PLANNED_PATTERNS: list[tuple[re.Pattern[str], int]] = [
    (re.compile(r"^minecraft:(netherite_|ancient_debris|nether_star|beacon|end_crystal|dragon_|elytra|shulker_)"), 6),
    (re.compile(r"^minecraft:(blaze_|ghast_tear|nether_wart|quartz|glowstone|magma_cream|ender_eye)"), 6),
    (re.compile(r"^minecraft:(diamond|enchanting_table|golden_apple|enchanted_golden_apple|obsidian)"), 5),
    (re.compile(r"^minecraft:(iron_|raw_iron|bucket|shears|anvil|shield|crossbow|milk_bucket|water_bucket|chain)"), 5),
    (re.compile(r"^minecraft:(copper_|raw_copper|lightning_rod|spyglass|cut_copper)"), 3),
    (re.compile(r"^minecraft:(stone_|cobblestone|furnace|smoker|blast_furnace|brick|bricks|charcoal|coal)"), 2),
    (re.compile(r"^mekanism:(raw_tin|ingot_tin|tin_ore|deepslate_tin_ore|ingot_bronze)$"), 4),
    (re.compile(r"^magistuarmory:(steel|knight|crusader|jousting|gothic|maximilian|armet|kettlehat)"), 6),
    (re.compile(r"^(immersiveengineering|mekanism):ingot_steel$"), 6),
    (re.compile(r"^ad_astra:.*(calorite|ostrum|tier_3|tier_4|mars|venus|mercury|glacio)"), 12),
    (re.compile(r"^draconicevolution:.*(chaotic|chaos)"), 15),
    (re.compile(r"^mysticalagriculture:.*(supremium|insanium)"), 14),
]


def planned_age(item_id: str, contract: dict[str, int]) -> int:
    if item_id in contract:
        return contract[item_id]
    ns, _, path = item_id.partition(":")
    if ns in ("kubejs", "oalgocraft"):
        for k in sorted(AGE_KEYS, key=len, reverse=True):
            if path.startswith(k + "_") or path.endswith("_" + k):
                return KEY_AGE[k]
        return 1
    for pat, a in PLANNED_PATTERNS:
        if pat.search(item_id):
            return a
    return PLANNED_NAMESPACE_AGE.get(ns, 1)


# --------------------------------------------------------------------------------------------------
# Contract resolution against ages.json (or the core mod dump)
# --------------------------------------------------------------------------------------------------
class AgeResolver:
    def __init__(self, ages_json: Path | None = None, item_ages: Path | None = None) -> None:
        self.cfg: dict[str, Any] = {}
        self.dump: dict[str, int] = {}
        self.dump_path: Path | None = None
        cfg_path = ages_json if ages_json is not None else AGES_JSON
        if cfg_path.is_file():
            try:
                self.cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                print(f"WARNING: cannot parse {cfg_path}: {exc}")
        cands = (
            (item_ages,)
            if item_ages is not None
            else (REG / "item_ages.tsv", ROOT / "_server" / "oalgocraft_dump" / "item_ages.tsv",
                  ROOT / "oalgocraft_dump" / "item_ages.tsv", CI_REG / "item_ages.tsv.xz")
        )
        for cand in cands:
            if cand is not None and cand.is_file():
                if cand.suffix == ".xz":
                    with lzma.open(cand, "rt", encoding="utf-8", errors="replace") as fh:
                        lines = fh.read().splitlines()
                else:
                    lines = cand.read_text(encoding="utf-8", errors="replace").splitlines()
                for line in lines:
                    parts = line.strip().split("\t")
                    if len(parts) >= 2 and parts[1].strip().lstrip("-").isdigit():
                        self.dump[parts[0].strip()] = int(parts[1])
                self.dump_path = cand
                break
        self.fallback = int(self.cfg.get("fallback_age", 16))
        self.exempt = set(self.cfg.get("exempt_items", []))
        self.items = self.cfg.get("items", {}) or {}
        self.patterns = self._norm_patterns(self.cfg.get("patterns", []))
        self.tags = self.cfg.get("tags", {}) or {}
        self.namespaces = self.cfg.get("namespaces", {}) or {}
        self.populated = bool(self.dump) or bool(self.items or self.patterns or self.namespaces or self.tags)

    @staticmethod
    def _norm_patterns(raw: Any) -> list[tuple[str, int]]:
        out: list[tuple[str, int]] = []
        if isinstance(raw, dict):
            raw = [[k, v] for k, v in raw.items()]
        for p in raw or []:
            if isinstance(p, dict):
                pat = p.get("pattern") or p.get("glob") or p.get("match")
                age = p.get("age")
            elif isinstance(p, (list, tuple)) and len(p) == 2:
                pat, age = p
            else:
                continue
            if isinstance(pat, str) and isinstance(age, int):
                out.append((pat, age))
        return out

    def resolve(self, item_id: str) -> tuple[int, str]:
        if self.dump:
            if item_id in self.dump:
                return self.dump[item_id], "dump"
        if item_id in self.exempt:
            return 1, "exempt"
        if item_id in self.items:
            return int(self.items[item_id]), "items"
        for pat, age in self.patterns:
            if fnmatch.fnmatchcase(item_id, pat):
                return age, f"pattern {pat}"
        # tags cannot be resolved offline (no tag dump) -> skipped unless the core mod dump exists
        ns = item_id.split(":", 1)[0]
        if ns in self.namespaces:
            return int(self.namespaces[ns]), f"namespace {ns}"
        return self.fallback, "fallback"


# --------------------------------------------------------------------------------------------------
# Registry indices
# --------------------------------------------------------------------------------------------------
def read_lines(p: Path) -> set[str]:
    if p.is_file():
        return {l.strip() for l in p.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip() and not l.startswith("#")}
    xz = CI_REG / (p.name + ".xz")
    if xz.is_file():
        with lzma.open(xz, "rt", encoding="utf-8", errors="replace") as fh:
            return {l.strip() for l in fh if l.strip() and not l.startswith("#")}
    return set()


def scan_data_ids() -> tuple[set[str], set[str]]:
    """Structures (+ '#tag' structure tags) and advancements from the vanilla server jar, mod jars, kubejs/data."""
    jars: list[Path] = []
    mcdir = ROOT / "_server" / "libraries" / "net" / "minecraft" / "server"
    if mcdir.is_dir():
        jars += sorted(mcdir.glob("*/server-*-extra.jar"))
    jars += sorted((ROOT / "mods").glob("*.jar"))
    sig = [f"{j.name}:{j.stat().st_size}" for j in jars]
    if INDEX_CACHE.is_file():
        try:
            cache = json.loads(INDEX_CACHE.read_text(encoding="utf-8"))
            if cache.get("sig") == sig:
                structs, advs = set(cache["structures"]), set(cache["advancements"])
                _add_kubejs_data(structs, advs)
                return structs, advs
        except Exception:  # noqa: BLE001
            pass
    structs: set[str] = set()
    advs: set[str] = set()
    rx_s = re.compile(r"^data/([^/]+)/worldgen/structure/(.+)\.json$")
    rx_st = re.compile(r"^data/([^/]+)/tags/worldgen/structure/(.+)\.json$")
    rx_a = re.compile(r"^data/([^/]+)/advancements?/(.+)\.json$")
    for j in jars:
        try:
            with zipfile.ZipFile(j) as z:
                for n in z.namelist():
                    m = rx_s.match(n)
                    if m:
                        structs.add(f"{m.group(1)}:{m.group(2)}")
                        continue
                    m = rx_st.match(n)
                    if m:
                        structs.add(f"#{m.group(1)}:{m.group(2)}")
                        continue
                    m = rx_a.match(n)
                    if m:
                        advs.add(f"{m.group(1)}:{m.group(2)}")
        except Exception:  # noqa: BLE001
            continue
    try:
        INDEX_CACHE.write_text(json.dumps({"sig": sig, "structures": sorted(structs), "advancements": sorted(advs)}),
                               encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    _add_kubejs_data(structs, advs)
    return structs, advs


def _add_kubejs_data(structs: set[str], advs: set[str]) -> None:
    d = ROOT / "kubejs" / "data"
    if not d.is_dir():
        return
    for f in d.glob("*/worldgen/structure/**/*.json"):
        ns = f.relative_to(d).parts[0]
        structs.add(f"{ns}:{f.relative_to(d / ns / 'worldgen' / 'structure').with_suffix('').as_posix()}")
    for f in d.glob("*/advancement/**/*.json"):
        ns = f.relative_to(d).parts[0]
        advs.add(f"{ns}:{f.relative_to(d / ns / 'advancement').with_suffix('').as_posix()}")


class Index:
    def __init__(self) -> None:
        self.contract = contract_custom_items()
        self.items = read_lines(REG / "items.txt")
        self.kubejs_manifest = read_lines(REG / "kubejs_items.txt")
        # KubeJS registrations are created at startup and do not appear in the older
        # native registry snapshot. The checked gear spec and custom progression IDs
        # form the source-backed manifest when a live dump is not available.
        self.kubejs_manifest |= {item for item in self.contract if item.startswith("oalgocraft:")}
        self.items |= self.kubejs_manifest
        self.entities = read_lines(REG / "entities.txt")
        self.dimensions = read_lines(REG / "dimensions.txt")
        self.biomes = read_lines(REG / "biomes.txt")
        self.blocks = read_lines(REG / "blocks.txt")
        self.structures, self.advancements = scan_data_ids()
        self.structures |= read_lines(REG / "structures.txt")

    def item_known(self, i: str) -> bool:
        return i in self.items or i in self.contract

    def item_registered(self, i: str) -> bool:
        """True only if the id is really in a registry dump / manifest (contract ids may not exist yet)."""
        return i in self.items


# --------------------------------------------------------------------------------------------------
TEXT_AMP = re.compile(r"&(?![0-9a-fk-or]|#[0-9A-Fa-f]{6})")
EN_RECIPE_TYPE_IT = re.compile(
    r"\((crafting|smelting|blasting|smoking|stonecutting|smithing|campfire|haunting|splashing|pressing|milling|"
    r"crushing|mixing|compacting|deploying|filling|emptying|cutting|sandpaper_polishing|mechanical_crafting|"
    r"sequenced_assembly|enriching|infusing|metallurgic_infusing|combining|sawing|purifying|injecting|"
    r"crystallizing|dissolution|washing|reaction|painting|nucleosynthesizing|brewing|cooking|cutting_board|"
    r"enchanting_apparatus|imbuement|ritual|spirit_infusion|casting|melting|alloying)\)\."
)


def stable_quest_hex(key: str) -> str:
    raw = int.from_bytes(hashlib.sha256(("oalgocraft:" + key).encode()).digest()[:8], "big") & 0x7FFFFFFFFFFFFFFF
    return f"{(raw or 1):016X}"


def _geom_seg_cross(p1: tuple[float, float], p2: tuple[float, float],
                    p3: tuple[float, float], p4: tuple[float, float]) -> bool:
    if p1 in (p3, p4) or p2 in (p3, p4):
        return False
    o1 = (p2[0] - p1[0]) * (p3[1] - p1[1]) - (p2[1] - p1[1]) * (p3[0] - p1[0])
    o2 = (p2[0] - p1[0]) * (p4[1] - p1[1]) - (p2[1] - p1[1]) * (p4[0] - p1[0])
    o3 = (p4[0] - p3[0]) * (p1[1] - p3[1]) - (p4[1] - p3[1]) * (p1[0] - p3[0])
    o4 = (p4[0] - p3[0]) * (p2[1] - p3[1]) - (p4[1] - p3[1]) * (p2[0] - p3[0])
    return (o1 * o2 < -1e-9) and (o3 * o4 < -1e-9)


def _geom_point_seg_dist(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return ((p[0] - a[0]) ** 2 + (p[1] - a[1]) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return ((p[0] - (a[0] + t * dx)) ** 2 + (p[1] - (a[1] + t * dy)) ** 2) ** 0.5


def check_generated_chapters() -> list[str]:
    """Verify generated Age and Codex chapter JSON5 files: autofocus, spacing/overlaps, deadlocks, and line clarity."""
    errs: list[str] = []
    if not GENERATED_CHAPTERS_DIR.is_dir():
        return errs
    all_q: dict[str, tuple[str, dict[str, Any]]] = {}
    age_files = {f"{n:02d}_{AGE_KEYS[n - 1]}.json5": n for n in range(1, 17)}

    for gen_ch in sorted(GENERATED_CHAPTERS_DIR.glob("*.json5")):
        try:
            gdoc = json.loads(gen_ch.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            errs.append(f"{gen_ch.name}: could not parse generated chapter JSON5 ({exc})")
            continue
        qs = gdoc.get("quests", [])
        by_id = {q["id"]: q for q in qs if isinstance(q.get("id"), str)}
        if gen_ch.name in age_files:
            n = age_files[gen_ch.name]
            exp_af = stable_quest_hex(f"quest:a{n:02d}_start")
            got_af = gdoc.get("autofocus_id")
            if got_af != exp_af:
                errs.append(f"{gen_ch.name}: autofocus_id is {got_af!r}, expected a{n:02d}_start ({exp_af!r})")
        elif gdoc.get("autofocus_id") and gdoc["autofocus_id"] not in by_id:
            errs.append(f"{gen_ch.name}: autofocus_id {gdoc['autofocus_id']!r} not in chapter")

        for q in qs:
            qid = q.get("id")
            if not isinstance(qid, str):
                errs.append(f"{gen_ch.name}: quest missing string id")
                continue
            if qid in all_q:
                errs.append(f"{gen_ch.name}: duplicate quest id {qid} (also in {all_q[qid][0]})")
            else:
                all_q[qid] = (gen_ch.name, q)

        # Pairwise node spacing / overlap check.
        for i in range(len(qs)):
            q1 = qs[i]
            x1, y1 = float(q1.get("x", 0.0)), float(q1.get("y", 0.0))
            for j in range(i + 1, len(qs)):
                q2 = qs[j]
                x2, y2 = float(q2.get("x", 0.0)), float(q2.get("y", 0.0))
                d = ((x1 - x2) ** 2 + (y1 - y2) ** 2) ** 0.5
                if d < 0.01:
                    errs.append(f"{gen_ch.name}: overlapping quests {q1.get('id')} and {q2.get('id')} at ({x1}, {y1})")
                elif d < 1.8:
                    errs.append(f"{gen_ch.name}: crowded quests {q1.get('id')} and {q2.get('id')} (distance {d:.2f} < 1.8)")

        # Visible dependency edge geometry checks (crossings, node pass-throughs, backward lines).
        default_hide = bool(gdoc.get("default_hide_dependency_lines", False))
        edges: list[tuple[str, str, tuple[float, float], tuple[float, float]]] = []
        for q in qs:
            if bool(q.get("hide_dependency_lines", default_hide)):
                continue
            for dep in q.get("dependencies", []):
                if dep in by_id:
                    dq = by_id[dep]
                    pa = (float(dq.get("x", 0.0)), float(dq.get("y", 0.0)))
                    pb = (float(q.get("x", 0.0)), float(q.get("y", 0.0)))
                    edges.append((dep, q["id"], pa, pb))
        for a, b, pa, pb in edges:
            if pb[0] <= pa[0] + 1e-6:
                errs.append(f"{gen_ch.name}: non-forward visible edge {a} {pa} -> {b} {pb}")
            for q in qs:
                qid = q.get("id")
                if qid in (a, b):
                    continue
                dist = _geom_point_seg_dist((float(q.get("x", 0.0)), float(q.get("y", 0.0))), pa, pb)
                if dist < 0.70 * float(q.get("size", 1.0)):
                    errs.append(f"{gen_ch.name}: visible edge {a}->{b} passes through node {qid} (dist {dist:.2f})")
        crossings: list[tuple[str, str]] = []
        for i in range(len(edges)):
            for j in range(i + 1, len(edges)):
                if _geom_seg_cross(edges[i][2], edges[i][3], edges[j][2], edges[j][3]):
                    crossings.append((f"{edges[i][0]}->{edges[i][1]}", f"{edges[j][0]}->{edges[j][1]}"))
        # Strictly x-monotone graphs with K_{2,m} (m >= 3) or converging multi-parent DAG subdivisions
        # have unavoidable straight-line crossings; fail only if crossings exceed max(K2m_min, multi_dep_nodes).
        kids_of: dict[str, set[str]] = {}
        parents_of: dict[str, set[str]] = {}
        for a, b, _, _ in edges:
            kids_of.setdefault(a, set()).add(b)
            parents_of.setdefault(b, set()).add(a)
        min_k2m = 0
        src_list = sorted(kids_of)
        for i in range(len(src_list)):
            for j in range(i + 1, len(src_list)):
                m = len(kids_of[src_list[i]] & kids_of[src_list[j]])
                if m >= 3:
                    p = m // 2
                    r = m - p
                    min_k2m += (p * (p - 1)) // 2 + (r * (r - 1)) // 2
        multi_dep_nodes = sum(1 for ps in parents_of.values() if len(ps) >= 2)
        allowed_cross = max(min_k2m, multi_dep_nodes) if (min_k2m > 0 or multi_dep_nodes >= 3) else 0
        if len(crossings) > allowed_cross:
            errs.append(
                f"{gen_ch.name}: {len(crossings)} crossing visible edge pair(s) exceeds DAG budget ({allowed_cross}): "
                f"{crossings[:4]}"
            )

    # Global dependency existence + cycle/deadlock check across all generated chapters.
    for qid, (fn, q) in all_q.items():
        for dep in q.get("dependencies", []):
            if dep not in all_q:
                errs.append(f"{fn}:{qid}: dependency {dep} does not exist in generated chapters")
    state: dict[str, int] = {}
    sys.setrecursionlimit(10000)

    def dfs_gen(k: str, trail: list[str]) -> None:
        st = state.get(k, 0)
        if st == 1:
            errs.append("generated quest cycle: " + " -> ".join(trail + [k]))
            return
        if st == 2:
            return
        state[k] = 1
        for dep in all_q[k][1].get("dependencies", []):
            if dep in all_q:
                dfs_gen(dep, trail + [k])
        state[k] = 2

    for qid in sorted(all_q):
        if state.get(qid, 0) == 0:
            dfs_gen(qid, [])
    return errs


def text_problems(s: str) -> list[str]:
    out = []
    if TEXT_AMP.search(s.replace("\\&", "")):
        out.append("bare '&' (FTB text parser: use 'and' or a colour code)")
    if "{" in s or "}" in s:
        out.append("'{' or '}' (FTB text parser substitution)")
    return out


def load_content() -> tuple[dict[int, dict[str, Any]], list[str]]:
    errors: list[str] = []
    chapters: dict[int, dict[str, Any]] = {}
    for n in range(1, 17):
        p = CONTENT_DIR / f"age_{n:02d}.json"
        if not p.is_file():
            errors.append(f"missing quest content file: {p.relative_to(ROOT)}")
            continue
        try:
            chapters[n] = json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{p.name}: invalid JSON ({exc})")
    return chapters, errors


def validate(chapters: dict[int, dict[str, Any]], idx: Index, resolver: AgeResolver,
             allow_missing_ages: bool = False) -> tuple[list[str], list[str], dict[str, Any]]:
    errors: list[str] = []
    warnings: list[str] = []
    stats: dict[str, Any] = {"per_age": {}, "unregistered_contract_ids": set(), "fallback_items": set()}
    all_q: dict[str, tuple[int, dict[str, Any]]] = {}

    def chk_item(i: str, ctx: str, age: int, role: str) -> None:
        if not isinstance(i, str) or ":" not in i:
            errors.append(f"{ctx}: invalid item id {i!r}")
            return
        if not idx.item_known(i):
            errors.append(f"{ctx}: unknown item '{i}' (not in items.txt / kubejs manifest / contract)")
            return
        if not idx.item_registered(i):
            stats["unregistered_contract_ids"].add(i)
        ra, src = resolver.resolve(i)
        if src != "fallback" and ra > age:
            errors.append(f"{ctx}: {role} item '{i}' resolves to Age {ra} ({src}) > chapter Age {age}")
        if src == "fallback":
            stats["fallback_items"].add(i)
            if resolver.populated and ra > age:
                warnings.append(f"{ctx}: {role} item '{i}' is unmapped in ages.json -> fallback Age {ra} > {age}")
        pa = planned_age(i, idx.contract)
        if pa > age:
            warnings.append(f"{ctx}: {role} item '{i}' is planned for Age {pa} (design table) > chapter Age {age}")

    def chk_text(s: Any, ctx: str) -> None:
        if isinstance(s, str):
            for prob in text_problems(s):
                errors.append(f"{ctx}: {prob}: {s[:60]!r}")

    for n in range(1, 17):
        if n not in chapters:
            if not allow_missing_ages:
                errors.append(f"age_{n:02d}.json missing")
            continue
        data = chapters[n]
        fn = f"age_{n:02d}.json"
        if data.get("age") != n:
            errors.append(f"{fn}: 'age' must be {n}")
        if data.get("key") != AGE_KEYS[n - 1]:
            errors.append(f"{fn}: 'key' must be '{AGE_KEYS[n - 1]}'")
        for f in ("chapter_title", "chapter_subtitle", "icon", "quests"):
            if f not in data:
                errors.append(f"{fn}: missing top-level '{f}'")
        chk_text(data.get("chapter_title"), fn)
        chk_text(data.get("chapter_subtitle"), fn)
        if isinstance(data.get("icon"), str):
            chk_item(data["icon"], f"{fn}:icon", n, "icon")
        tables = data.get("reward_tables", {}) or {}
        for tname, t in tables.items():
            if not isinstance(t, dict) or not isinstance(t.get("rewards"), list) or not t["rewards"]:
                errors.append(f"{fn}: reward table '{tname}' needs a non-empty 'rewards' list")
                continue
            chk_text(t.get("title", ""), f"{fn}:table {tname}")
            for ri, r in enumerate(t["rewards"]):
                chk_item(r.get("item"), f"{fn}:table {tname}[{ri}]", n, "reward")
                if not isinstance(r.get("count", 1), int) or not 1 <= r.get("count", 1) <= 64:
                    errors.append(f"{fn}:table {tname}[{ri}]: count must be 1-64")
        quests = data.get("quests")
        if not isinstance(quests, list):
            errors.append(f"{fn}: 'quests' must be a list")
            continue
        if not 18 <= len(quests) <= 44:
            errors.append(f"{fn}: quest count {len(quests)} outside 18-44")
        mand = [q for q in quests if q.get("mandatory") is True]
        if quests and len(mand) / len(quests) < 0.50:
            errors.append(f"{fn}: mandatory ratio {len(mand)}/{len(quests)} < 50%")
        stats["per_age"][n] = (len(quests), len(mand), len(quests) - len(mand))
        keys_here: set[str] = set()
        for qi, q in enumerate(quests):
            key = q.get("key")
            if not isinstance(key, str) or not re.fullmatch(rf"a{n:02d}_[a-z0-9_]+", key):
                errors.append(f"{fn} quest[{qi}]: key must match a{n:02d}_<snake_case>, got {key!r}")
                continue
            ctx = f"{fn}:{key}"
            if key in all_q:
                errors.append(f"{ctx}: duplicate key")
                continue
            all_q[key] = (n, q)
            keys_here.add(key)
            if not isinstance(q.get("title"), str) or not q["title"].strip():
                errors.append(f"{ctx}: missing title")
            chk_text(q.get("title"), ctx)
            chk_text(q.get("subtitle"), ctx)
            desc = q.get("description")
            if not isinstance(desc, list) or not 2 <= len(desc) <= 4 or any(not isinstance(s, str) or not s.strip() for s in desc):
                errors.append(f"{ctx}: 'description' must be a list of 2-4 non-empty strings")
            else:
                for s in desc:
                    chk_text(s, ctx)
            for opt in ("title_it",):
                if opt in q:
                    chk_text(q[opt], ctx)
            if "description_it" in q:
                d2 = q["description_it"]
                if not isinstance(d2, list) or not 2 <= len(d2) <= 4:
                    errors.append(f"{ctx}: 'description_it' must be a list of 2-4 strings when present")
                else:
                    for s in d2:
                        chk_text(s, ctx)
                        if isinstance(s, str):
                            m_rt = EN_RECIPE_TYPE_IT.search(s)
                            if m_rt:
                                errors.append(f"{ctx}: untranslated English recipe type '({m_rt.group(1)})' in description_it")
            if q.get("category") not in ALLOWED_CATEGORIES:
                errors.append(f"{ctx}: invalid category {q.get('category')!r}")
            if not isinstance(q.get("mandatory"), bool):
                errors.append(f"{ctx}: 'mandatory' must be boolean")
            if isinstance(q.get("icon"), str):
                chk_item(q["icon"], f"{ctx}:icon", n, "icon")
            else:
                errors.append(f"{ctx}: missing icon")
            deps = q.get("depends_on")
            if not isinstance(deps, list) or any(not isinstance(d, str) for d in deps):
                errors.append(f"{ctx}: 'depends_on' must be a list of strings")
                q["depends_on"] = []
            tasks = q.get("tasks")
            if not isinstance(tasks, list) or not tasks:
                errors.append(f"{ctx}: needs at least one task")
                tasks = []
            for ti, t in enumerate(tasks):
                tt = t.get("type")
                tctx = f"{ctx}.tasks[{ti}]"
                if tt not in TASK_TYPES:
                    errors.append(f"{tctx}: unknown task type {tt!r}")
                    continue
                chk_text(t.get("title"), tctx)
                if tt == "item":
                    chk_item(t.get("item"), tctx, n, "task")
                    if not isinstance(t.get("count", 1), int) or t.get("count", 1) < 1:
                        errors.append(f"{tctx}: count must be >= 1")
                elif tt == "kill":
                    if t.get("entity") not in idx.entities:
                        errors.append(f"{tctx}: unknown entity {t.get('entity')!r}")
                    else:
                        pa = PLANNED_NAMESPACE_AGE.get(t["entity"].split(":")[0], 1)
                        if pa > n:
                            warnings.append(f"{tctx}: entity '{t['entity']}' mod is planned for Age {pa} > {n}")
                    if not isinstance(t.get("count", 1), int) or t.get("count", 1) < 1:
                        errors.append(f"{tctx}: count must be >= 1")
                elif tt == "dimension":
                    d = t.get("dimension")
                    if d not in idx.dimensions:
                        errors.append(f"{tctx}: unknown dimension {d!r}")
                    else:
                        da = int((resolver.cfg.get("dimensions") or {}).get(d, resolver.fallback))
                        if da > n:
                            errors.append(f"{tctx}: dimension {d} requires Age {da} (ages.json) > {n}")
                elif tt == "structure":
                    if t.get("structure") not in idx.structures:
                        errors.append(f"{tctx}: unknown structure {t.get('structure')!r}")
                elif tt == "advancement":
                    if t.get("advancement") not in idx.advancements:
                        errors.append(f"{tctx}: unknown advancement {t.get('advancement')!r}")
                elif tt == "biome":
                    b = t.get("biome", "")
                    if not (b.startswith("#") or b in idx.biomes):
                        errors.append(f"{tctx}: unknown biome {b!r}")
                elif tt == "observation":
                    ob, tg = t.get("observe"), t.get("target")
                    if ob == "block":
                        if tg not in idx.blocks:
                            errors.append(f"{tctx}: unknown block {tg!r}")
                    elif ob == "entity":
                        if tg not in idx.entities:
                            errors.append(f"{tctx}: unknown entity {tg!r}")
                    else:
                        errors.append(f"{tctx}: observe must be 'block' or 'entity'")
                elif tt == "xp":
                    if not isinstance(t.get("levels"), int) or t["levels"] < 1:
                        errors.append(f"{tctx}: xp task needs integer 'levels' >= 1")
            rewards = q.get("rewards")
            if not isinstance(rewards, list):
                errors.append(f"{ctx}: 'rewards' must be a list")
                rewards = []
            for ri, r in enumerate(rewards):
                rt = r.get("type")
                rctx = f"{ctx}.rewards[{ri}]"
                if rt not in REWARD_TYPES:
                    errors.append(f"{rctx}: unknown reward type {rt!r}")
                elif rt == "item":
                    chk_item(r.get("item"), rctx, n, "reward")
                    if not isinstance(r.get("count", 1), int) or not 1 <= r.get("count", 1) <= 64:
                        errors.append(f"{rctx}: count must be 1-64")
                elif rt in ("xp", "xp_levels"):
                    if not isinstance(r.get("amount"), int) or r["amount"] < 1:
                        errors.append(f"{rctx}: amount must be >= 1")
                elif rt == "command":
                    if not isinstance(r.get("command"), str) or not r["command"].startswith("/"):
                        errors.append(f"{rctx}: command reward needs a slash-prefixed 'command'")
                elif rt in ("choice", "random"):
                    if r.get("table") not in tables:
                        errors.append(f"{rctx}: unknown reward table {r.get('table')!r}")
        # entry / final conventions
        sk, ek = f"a{n:02d}_start", f"a{n:02d}_complete"
        if sk not in keys_here:
            errors.append(f"{fn}: missing entry quest {sk}")
        else:
            sq = all_q[sk][1]
            exp = [] if n == 1 else [f"a{n - 1:02d}_complete"]
            if sq.get("mandatory") is not True:
                errors.append(f"{fn}:{sk}: entry quest must be mandatory")
            if sq.get("depends_on") != exp:
                errors.append(f"{fn}:{sk}: depends_on must be {exp}, got {sq.get('depends_on')}")
        if ek not in keys_here:
            errors.append(f"{fn}: missing final quest {ek}")
        else:
            eq = all_q[ek][1]
            if eq.get("mandatory") is not True:
                errors.append(f"{fn}:{ek}: final quest must be mandatory")
            exp_m = {q["key"] for q in quests if q.get("mandatory") is True and q.get("key") != ek and isinstance(q.get("key"), str)}
            got = set(eq.get("depends_on", []))
            if got != exp_m:
                errors.append(f"{fn}:{ek}: depends_on must equal all mandatory quests; missing={sorted(exp_m - got)} extra={sorted(got - exp_m)}")
            relic = f"oalgocraft:relic_{AGE_KEYS[n - 1]}"
            if not any(t.get("type") == "item" and t.get("item") == relic for t in eq.get("tasks", [])):
                errors.append(f"{fn}:{ek}: final quest must have an item task for {relic}")
            if n < 16:
                unlock = f"/oalgocraft age unlock @s {n + 1}"
                if not any(r.get("type") == "command" and r.get("command") == unlock for r in eq.get("rewards", [])):
                    errors.append(f"{fn}:{ek}: final quest must unlock Age {n + 1} with {unlock}")
            elif not any(r.get("type") == "item" and r.get("item") == "oalgocraft:singularity_catalyst"
                         for r in eq.get("rewards", [])):
                errors.append(f"{fn}:{ek}: final quest must reward oalgocraft:singularity_catalyst")
        # required content presence
        used = {t.get("item") for q in quests for t in q.get("tasks", []) if t.get("type") == "item"}
        k = AGE_KEYS[n - 1]
        for must in (SIGNATURE_ITEMS[n], f"oalgocraft:relic_{k}"):
            if must not in used:
                errors.append(f"{fn}: no quest task uses {must}")
        gear_for_age = [item for item, data in idx.contract.items()
                        if item.startswith("oalgocraft:") and data == n
                        and item.rsplit("_", 1)[-1] in GEAR]
        gear_used = [item for item in gear_for_age if item in used]
        if len(gear_used) < 4:
            errors.append(f"{fn}: only {len(gear_used)} OalgoCraft Age {n} gear pieces appear in tasks (need >= 4)")
        dims_cfg = [d for d, a in (resolver.cfg.get("dimensions") or {}).items()
                    if a == n and d not in ("minecraft:overworld", "wcwt:practice")]
        dims_used = {t.get("dimension") for q in quests for t in q.get("tasks", []) if t.get("type") == "dimension"}
        for d in dims_cfg:
            if d in idx.dimensions and d not in dims_used:
                warnings.append(f"{fn}: ages.json dimension {d} (Age {n}) has no dimension task in this chapter")
        # Intra-chapter duplicate icon and duplicate task item checks
        seen_icons: dict[str, list[str]] = {}
        seen_task_items: dict[str, list[str]] = {}
        for q in quests:
            qk = q.get("key", "?")
            ic = q.get("icon")
            if isinstance(ic, str) and ic:
                seen_icons.setdefault(ic, []).append(qk)
            for t in q.get("tasks", []):
                if t.get("type") == "item" and isinstance(t.get("item"), str):
                    seen_task_items.setdefault(t["item"], []).append(qk)
        for ic, qks in sorted(seen_icons.items()):
            if len(qks) > 1:
                errors.append(f"{fn}: duplicate icon '{ic}' shared by {qks}")
        for it, qks in sorted(seen_task_items.items()):
            if len(qks) > 1:
                errors.append(f"{fn}: duplicate task item '{it}' shared by {qks}")

    # dependency graph checks
    for key, (n, q) in all_q.items():
        for d in q.get("depends_on", []):
            if d not in all_q:
                errors.append(f"age_{n:02d}.json:{key}: depends on unknown quest {d!r}")
                continue
            dn, dq = all_q[d]
            if dn > n:
                errors.append(f"age_{n:02d}.json:{key}: depends on later-Age quest {d}")
            if dn < n and not key.endswith("_start"):
                errors.append(f"age_{n:02d}.json:{key}: only the entry quest may depend on another age ({d})")
            if q.get("mandatory") is True and dq.get("mandatory") is False:
                errors.append(f"age_{n:02d}.json:{key}: mandatory quest depends on optional quest {d}")
        if not key.endswith("_start") and not q.get("depends_on"):
            errors.append(f"age_{n:02d}.json:{key}: non-entry quest without dependencies (would always be visible)")
    # reachability from entry
    children: dict[str, list[str]] = {}
    for key, (_, q) in all_q.items():
        for d in q.get("depends_on", []):
            children.setdefault(d, []).append(key)
    for n in chapters:
        sk = f"a{n:02d}_start"
        if sk not in all_q:
            continue
        seen, stack = {sk}, [sk]
        while stack:
            c = stack.pop()
            for ch in children.get(c, []):
                if all_q[ch][0] == n and ch not in seen:
                    seen.add(ch)
                    stack.append(ch)
        for key, (an, _) in all_q.items():
            if an == n and key not in seen:
                errors.append(f"age_{n:02d}.json:{key}: not reachable from {sk}")
    # cycles + depth
    state: dict[str, int] = {}
    depth: dict[str, int] = {}
    sys.setrecursionlimit(10000)

    def dfs(k: str, trail: list[str]) -> int:
        st = state.get(k, 0)
        if st == 1:
            errors.append("dependency cycle: " + " -> ".join(trail + [k]))
            return 0
        if st == 2:
            return depth[k]
        state[k] = 1
        best = 0
        for d in all_q[k][1].get("depends_on", []):
            if d in all_q:
                best = max(best, dfs(d, trail + [k]) + 1)
        state[k] = 2
        depth[k] = best
        return best

    maxd = max((dfs(k, []) for k in sorted(all_q)), default=0)
    stats["max_depth"] = maxd
    if maxd >= 1000:
        errors.append(f"longest dependency chain {maxd} >= 1000 (FTB Quests limit)")
    stats["total"] = len(all_q)
    return errors, warnings, stats


def validate_lang_files() -> list[str]:
    """Reject FTB text-parser hazards and check EN/IT key parity in generated FTB Quests lang files."""
    lang_root = ROOT / "config" / "ftbquests" / "quests" / "lang"
    errs: list[str] = []
    if not lang_root.is_dir():
        return errs
    by_locale: dict[str, set[str]] = {}
    for p in sorted(lang_root.rglob("*.json5")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            errs.append(f"{p.relative_to(ROOT)}: invalid JSON/JSON5 ({exc})")
            continue
        rel = p.relative_to(ROOT).as_posix()
        loc = p.parent.name
        by_locale.setdefault(loc, set()).update(data.keys())
        for k, v in data.items():
            vals = v if isinstance(v, list) else [v]
            for s in vals:
                if not isinstance(s, str):
                    continue
                for prob in text_problems(s):
                    errs.append(f"{rel}:{k}: {prob}: {s[:60]!r}")
                if re.search(r"(?<!\\)&\s", s):
                    errs.append(f"{rel}:{k}: unescaped whitespace after '&': {s[:60]!r}")
    if "en_us" in by_locale and "it_it" in by_locale:
        en_only = sorted(by_locale["en_us"] - by_locale["it_it"])
        it_only = sorted(by_locale["it_it"] - by_locale["en_us"])
        if en_only:
            errs.append(f"lang parity: {len(en_only)} key(s) missing in it_it (first: {en_only[:5]})")
        if it_only:
            errs.append(f"lang parity: {len(it_only)} key(s) missing in en_us (first: {it_only[:5]})")
    return errs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate OalgoCraft quest content JSON.")
    ap.add_argument("--strict-warnings", action="store_true", help="treat warnings as errors")
    ap.add_argument("--allow-missing-ages", action="store_true", help="do not fail on missing age files (development)")
    ap.add_argument("--ages-json", type=Path, default=None, help="override config/oalgocraft/ages.json")
    ap.add_argument("--item-ages", type=Path, default=None, help="override item_ages.tsv(.xz)")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    chapters, errors = load_content()
    if a.allow_missing_ages:
        errors = [e for e in errors if not e.startswith("missing quest content file")]
    idx = Index()
    resolver = AgeResolver(ages_json=a.ages_json, item_ages=a.item_ages)
    e2, warnings, stats = validate(chapters, idx, resolver, a.allow_missing_ages)
    errors += e2
    errors += check_generated_chapters()
    errors += validate_lang_files()
    print(f"Index: {len(idx.items)} native and source-registered items (custom manifest {len(idx.kubejs_manifest)}), "
          f"{len(idx.entities)} entities, {len(idx.dimensions)} dimensions, {len(idx.structures)} structures, "
          f"{len(idx.advancements)} advancements")
    for n, (t, m, o) in sorted(stats["per_age"].items()):
        print(f"  Age {n:2d}: {t:2d} quests ({m} mandatory, {o} optional)")
    print(f"Total {stats.get('total', 0)} quests, longest dependency chain {stats.get('max_depth', 0)}")
    if resolver.dump_path:
        print(f"Age resolution: core-mod dump {resolver.dump_path}")
    elif resolver.populated:
        print("Age resolution: config/oalgocraft/ages.json (tags not resolvable offline)")
    else:
        print("Age resolution: ages.json has no item mapping yet -> design table used (warnings only)")
    if stats["fallback_items"] and resolver.populated:
        print(f"  {len(stats['fallback_items'])} referenced items fall back to fallback_age (unmapped)")
    if stats["unregistered_contract_ids"]:
        print(f"NOTE: {len(stats['unregistered_contract_ids'])} custom item ids are not yet in a registry dump or source manifest")
    if warnings and not a.quiet:
        print(f"\n{len(warnings)} warning(s):")
        for w in warnings[:80]:
            print("  ~ " + w)
        if len(warnings) > 80:
            print(f"  ... and {len(warnings) - 80} more")
    if a.strict_warnings:
        errors += warnings
    if errors:
        print(f"\nFAILED with {len(errors)} error(s):")
        for e in errors[:150]:
            print("  - " + e)
        if len(errors) > 150:
            print(f"  ... and {len(errors) - 150} more")
        return 1
    print("\nPASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
