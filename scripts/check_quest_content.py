#!/usr/bin/env python3
"""Validate OalgoCraft quest source data: quests/content/age_01.json .. age_16.json.

Owned by the quests agent. `scripts/gen_quests.py` runs this before generating FTB Quests SNBT.

Checks
  1. JSON schema per age file (18-50 quests, >=50% mandatory, titles, 2-4 description lines, categories).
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
EXTRA_CHAPTERS = ("latexcraft_omega",)
KEY_AGE = {k: i + 1 for i, k in enumerate(AGE_KEYS)}

ALLOWED_CATEGORIES = [
    "Getting Started", "Survival", "Mining", "Crafting", "Weapons and Armor", "Exploration", "Bosses",
    "Magic", "Technology", "Automation", "Farming", "Storage", "Dimensions", "Research", "Endgame",
]
TASK_TYPES = {"item", "checkmark", "kill", "dimension", "structure", "advancement", "observation", "biome", "xp"}
REWARD_TYPES = {"item", "xp", "xp_levels", "choice", "random", "command"}
# Dimensions exempt from requiring an FTB Quests dimension-visit task:
# spawn dimension, internal practice arena, and non-visitable Quantum Quarry simulation mocks.
EXEMPT_QUEST_DIMENSIONS = frozenset({
    "minecraft:overworld",
    "wcwt:practice",
    "quantum_quarry:overworld_dimension_mock",
    "quantum_quarry:nether_dimension_mock",
    "quantum_quarry:end_dimension_mock",
})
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
    def __init__(self, ages_json: Path | None = None, item_ages: Path | None = None,
                 reg_dir: Path | None = None, ci_reg_dir: Path | None = None) -> None:
        self.cfg: dict[str, Any] = {}
        self.dump: dict[str, int] = {}
        self.dump_path: Path | None = None
        self.item_tags: dict[str, set[str]] = {}
        self.tags_path: Path | None = None
        reg = reg_dir if reg_dir is not None else REG
        ci_reg = ci_reg_dir if ci_reg_dir is not None else CI_REG
        cfg_path = ages_json if ages_json is not None else AGES_JSON
        if cfg_path.is_file():
            try:
                self.cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                print(f"WARNING: cannot parse {cfg_path}: {exc}")
        self.fallback = int(self.cfg.get("fallback_age", 16))
        raw_exempt = list(self.cfg.get("exempt_items", []))
        self.exempt = {e for e in raw_exempt if isinstance(e, str) and "*" not in e and "?" not in e}
        self.exempt_globs = [
            (g, re.compile(fnmatch.translate(g)).match)
            for g in raw_exempt if isinstance(g, str) and ("*" in g or "?" in g)
        ]
        self.items = self.cfg.get("items", {}) or {}
        self.patterns = self._norm_patterns(self.cfg.get("patterns", []))
        self._pat_by_ns: dict[str, list[tuple[int, Any, str, int]]] = {}
        self._pat_wild: list[tuple[int, Any, str, int]] = []
        for idx_p, (pat, age) in enumerate(self.patterns):
            entry = (idx_p, re.compile(fnmatch.translate(pat)).match, pat, age)
            colon = pat.find(":")
            if colon > 0 and not any(ch in pat[:colon] for ch in "*?["):
                self._pat_by_ns.setdefault(pat[:colon], []).append(entry)
            else:
                self._pat_wild.append(entry)
        self._cache: dict[str, tuple[int, str]] = {}
        self.tags = {k.lstrip("#"): int(v) for k, v in (self.cfg.get("tags", {}) or {}).items()}
        self.namespaces = self.cfg.get("namespaces", {}) or {}
        cfg_populated = bool(self.items or self.patterns or self.namespaces or self.tags)

        # Prefer a live/unpacked item_ages.tsv (or explicit --item-ages). On a clean checkout without
        # _build/registry/item_ages.tsv, resolve ages.json directly against item_tags.tsv(.xz) so edits to
        # ages.json are checked immediately instead of against a stale ci/registry/item_ages.tsv.xz snapshot.
        cands = (
            (item_ages,)
            if item_ages is not None
            else (reg / "item_ages.tsv", ROOT / "_server" / "oalgocraft_dump" / "item_ages.tsv",
                  ROOT / "oalgocraft_dump" / "item_ages.tsv")
            + (() if cfg_populated else (ci_reg / "item_ages.tsv.xz",))
        )
        for cand in cands:
            if cand is not None and cand.is_file():
                if cfg_path.is_file() and item_ages is None and cfg_path.stat().st_mtime > cand.stat().st_mtime:
                    print(
                        f"NOTE: local dump {cand} is older than {cfg_path}; regenerate dump or delete it to "
                        "check updated ages.json rules."
                    )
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
        if not self.dump and cfg_populated:
            for tcand in (reg / "item_tags.tsv", ci_reg / "item_tags.tsv.xz"):
                if tcand.is_file():
                    if tcand.suffix == ".xz":
                        with lzma.open(tcand, "rt", encoding="utf-8", errors="replace") as fh:
                            tlines = fh.read().splitlines()
                    else:
                        tlines = tcand.read_text(encoding="utf-8", errors="replace").splitlines()
                    for line in tlines[1:]:
                        parts = line.split("\t")
                        if len(parts) >= 2 and parts[0]:
                            self.item_tags[parts[0]] = set(filter(None, parts[1].split(",")))
                    self.tags_path = tcand
                    break
        self.populated = bool(self.dump) or cfg_populated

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
            if isinstance(pat, str) and type(age) is int:
                out.append((pat, age))
        return out

    def resolve(self, item_id: str) -> tuple[int, str]:
        cached = self._cache.get(item_id)
        if cached is not None:
            return cached
        res = self._resolve_uncached(item_id)
        self._cache[item_id] = res
        return res

    def _resolve_uncached(self, item_id: str) -> tuple[int, str]:
        if self.dump:
            if item_id in self.dump:
                return self.dump[item_id], "dump"
        if item_id in self.exempt or item_id == "minecraft:air":
            return 1, "exempt"
        for g, matcher in self.exempt_globs:
            if matcher(item_id):
                return 1, f"exempt {g}"
        if item_id in self.items:
            return int(self.items[item_id]), "items"
        ns = item_id.split(":", 1)[0]
        ns_pats = self._pat_by_ns.get(ns)
        best_idx = -1
        best_match: tuple[int, str] | None = None
        if ns_pats:
            for idx_p, matcher, pat, age in ns_pats:
                if matcher(item_id):
                    best_idx = idx_p
                    best_match = (age, f"pattern {pat}")
                    break
        if self._pat_wild:
            for idx_p, matcher, pat, age in self._pat_wild:
                if best_idx != -1 and idx_p >= best_idx:
                    break
                if matcher(item_id):
                    best_match = (age, f"pattern {pat}")
                    break
        if best_match is not None:
            return best_match
        if self.item_tags and self.tags:
            itags = self.item_tags.get(item_id, ())
            if itags:
                for t, age in self.tags.items():
                    if t in itags:
                        return age, f"tag #{t}"
        if ns in self.namespaces:
            return int(self.namespaces[ns]), f"namespace {ns}"
        return self.fallback, "fallback"


# --------------------------------------------------------------------------------------------------
# Registry indices
# --------------------------------------------------------------------------------------------------
def _read_lines_with_presence(p: Path, ci_reg: Path = CI_REG) -> tuple[set[str], bool]:
    if p.is_file():
        return ({l.strip() for l in p.read_text(encoding="utf-8", errors="replace").splitlines()
                 if l.strip() and not l.startswith("#")}, True)
    xz = ci_reg / (p.name + ".xz")
    if xz.is_file():
        with lzma.open(xz, "rt", encoding="utf-8", errors="replace") as fh:
            return ({l.strip() for l in fh if l.strip() and not l.startswith("#")}, True)
    return set(), False


def read_lines(p: Path, ci_reg: Path = CI_REG) -> set[str]:
    return _read_lines_with_presence(p, ci_reg)[0]


def scan_data_ids() -> tuple[set[str], set[str]]:
    """Structures (+ '#tag' structure tags) and advancements from the vanilla server jar, mod jars, kubejs/data."""
    jars: list[Path] = []
    mcdir = ROOT / "_server" / "libraries" / "net" / "minecraft" / "server"
    if mcdir.is_dir():
        jars += sorted(mcdir.glob("*/server-*-extra.jar"))
    jars += sorted((ROOT / "mods").glob("*.jar"))
    sig = []
    for j in jars:
        st = j.stat()
        sig.append(f"{j.name}:{st.st_size}:{st.st_mtime_ns}")
    if INDEX_CACHE.is_file():
        try:
            cache = json.loads(INDEX_CACHE.read_text(encoding="utf-8"))
            if cache.get("sig") == sig:
                structs, advs = set(cache["structures"]), set(cache["advancements"])
                _add_kubejs_data(structs, advs)
                return structs, advs
        except (OSError, ValueError, KeyError, TypeError):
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
        except (OSError, zipfile.BadZipFile, KeyError) as exc:
            print(f"WARNING: skipping unreadable jar {j.name}: {exc}")
            continue
    if jars and INDEX_CACHE.parent.is_dir():
        try:
            INDEX_CACHE.write_text(json.dumps({"sig": sig, "structures": sorted(structs), "advancements": sorted(advs)}),
                                   encoding="utf-8", newline="\n")
        except OSError as exc:
            print(f"WARNING: could not write quest index cache {INDEX_CACHE}: {exc}")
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


def _add_port_mod_data(
    items: set[str],
    blocks: set[str],
    entities: set[str],
    dimensions: set[str],
    biomes: set[str],
    structures: set[str],
    advancements: set[str],
) -> None:
    """Index source-registered MC 26.4 port mods (e.g., port/mods-src/latexcraft) not yet in the 1.21.1 CI snapshot."""
    port_mods = ROOT / "port" / "mods-src"
    if not port_mods.is_dir():
        return
    for mod_dir in sorted(port_mods.iterdir()):
        res = mod_dir / "src" / "main" / "resources"
        if not res.is_dir():
            continue
        assets = res / "assets"
        if assets.is_dir():
            for ns_dir in sorted(assets.iterdir()):
                if not ns_dir.is_dir():
                    continue
                ns = ns_dir.name
                items_dir = ns_dir / "items"
                if items_dir.is_dir():
                    for f in items_dir.glob("*.json"):
                        items.add(f"{ns}:{f.stem}")
                bs_dir = ns_dir / "blockstates"
                if bs_dir.is_dir():
                    for f in bs_dir.glob("*.json"):
                        blocks.add(f"{ns}:{f.stem}")
        data_dir = res / "data"
        if data_dir.is_dir():
            for ns_dir in sorted(data_dir.iterdir()):
                if not ns_dir.is_dir():
                    continue
                ns = ns_dir.name
                dim_dir = ns_dir / "dimension"
                if dim_dir.is_dir():
                    for f in dim_dir.glob("*.json"):
                        dimensions.add(f"{ns}:{f.stem}")
                biome_dir = ns_dir / "worldgen" / "biome"
                if biome_dir.is_dir():
                    for f in biome_dir.rglob("*.json"):
                        biomes.add(f"{ns}:{f.relative_to(biome_dir).with_suffix('').as_posix()}")
                struct_dir = ns_dir / "worldgen" / "structure"
                if struct_dir.is_dir():
                    for f in struct_dir.rglob("*.json"):
                        structures.add(f"{ns}:{f.relative_to(struct_dir).with_suffix('').as_posix()}")
                adv_dir = ns_dir / "advancement"
                if adv_dir.is_dir():
                    for f in adv_dir.rglob("*.json"):
                        advancements.add(f"{ns}:{f.relative_to(adv_dir).with_suffix('').as_posix()}")
                ent_loot_dir = ns_dir / "loot_table" / "entities"
                if ent_loot_dir.is_dir():
                    for f in ent_loot_dir.rglob("*.json"):
                        entities.add(f"{ns}:{f.relative_to(ent_loot_dir).with_suffix('').as_posix()}")


class Index:
    def __init__(self, reg_dir: Path | None = None, ci_reg_dir: Path | None = None) -> None:
        reg = reg_dir if reg_dir is not None else REG
        ci_reg = ci_reg_dir if ci_reg_dir is not None else CI_REG
        self.reg_dir = reg
        self.ci_reg_dir = ci_reg
        self.missing_dumps: list[str] = []
        self.contract = contract_custom_items()
        self.items, ok_items = _read_lines_with_presence(reg / "items.txt", ci_reg)
        if not ok_items:
            self.missing_dumps.append("items.txt")
        self.kubejs_manifest = read_lines(reg / "kubejs_items.txt", ci_reg)
        # KubeJS registrations are created at startup and do not appear in the older
        # native registry snapshot. The checked gear spec and custom progression IDs
        # form the source-backed manifest when a live dump is not available.
        self.kubejs_manifest |= {item for item in self.contract if item.startswith("oalgocraft:")}
        self.items |= self.kubejs_manifest
        self.entities, ok_ents = _read_lines_with_presence(reg / "entities.txt", ci_reg)
        if not ok_ents:
            self.missing_dumps.append("entities.txt")
        self.dimensions, ok_dims = _read_lines_with_presence(reg / "dimensions.txt", ci_reg)
        if not ok_dims:
            self.missing_dumps.append("dimensions.txt")
        self.biomes = read_lines(reg / "biomes.txt", ci_reg)
        self.blocks = read_lines(reg / "blocks.txt", ci_reg)
        self.structures, self.advancements = scan_data_ids()
        self.structures |= read_lines(reg / "structures.txt", ci_reg)
        _add_port_mod_data(
            self.items, self.blocks, self.entities, self.dimensions,
            self.biomes, self.structures, self.advancements,
        )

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


def _geom_point_seg_dist_sq(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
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


def _geom_point_seg_dist(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    return _geom_point_seg_dist_sq(p[0], p[1], a[0], a[1], b[0], b[1]) ** 0.5


_FTB_TOKEN = re.compile(
    r"""(?P<ws>\s+|//[^\n]*|/\*.*?\*/|\#[^\n]*)
      | (?P<str>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')
      | (?P<arr>\[[BIL];)
      | (?P<word>[A-Za-z0-9_\-.+$]+)
      | (?P<punct>[{}\[\]:,])""",
    re.X | re.S,
)


def parse_ftb_text(text: str) -> Any:
    """Parse FTB Quests JSON, JSON5, or SNBT into Python objects (tolerant of FTB Quests rewrites)."""
    try:
        return json.loads(text)
    except ValueError:
        pass
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(text):
        m = _FTB_TOKEN.match(text, pos)
        if not m:
            raise ValueError(f"unexpected character {text[pos]!r} at offset {pos}")
        pos = m.end()
        if m.lastgroup != "ws":
            tokens.append((m.lastgroup or "", m.group()))
    tokens.append(("end", ""))
    i = 0

    def unquote(tok: str) -> str:
        if tok.startswith('"'):
            return json.loads(tok)
        body = tok[1:-1]
        return re.sub(r"\\(.)", lambda mm: {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", "'": "'", '"': '"'}.get(mm.group(1), mm.group(1)), body)

    def parse_atom(tok: str) -> Any:
        if tok == "true":
            return True
        if tok == "false":
            return False
        if tok == "null":
            return None
        m_int = re.fullmatch(r"([+-]?\d+)[bBsSlL]?", tok)
        if m_int:
            val = int(m_int.group(1))
            if tok[-1] in "bB" and val in (0, 1):
                return bool(val)
            return val
        m_flt = re.fullmatch(r"([+-]?(?:\d+\.\d*|\.\d+|\d+[eE][+-]?\d+|\d+\.\d*[eE][+-]?\d+))[fFdD]?", tok)
        if m_flt:
            return float(m_flt.group(1))
        return tok

    def parse_val() -> Any:
        nonlocal i
        kind, tok = tokens[i]
        i += 1
        if tok == "{":
            obj: dict[str, Any] = {}
            while tokens[i][1] != "}":
                if tokens[i][0] == "end":
                    raise ValueError("unclosed '{'")
                kkind, ktok = tokens[i]
                if kkind == "str":
                    key = unquote(ktok)
                elif kkind == "word":
                    key = ktok
                else:
                    raise ValueError(f"unexpected key token {ktok!r}")
                i += 1
                if tokens[i][1] != ":":
                    raise ValueError(f"expected ':' after {key!r}, got {tokens[i][1]!r}")
                i += 1
                obj[key] = parse_val()
                if tokens[i][1] == ",":
                    i += 1
            i += 1
            return obj
        if tok == "[" or kind == "arr":
            arr: list[Any] = []
            while tokens[i][1] != "]":
                if tokens[i][0] == "end":
                    raise ValueError("unclosed '['")
                arr.append(parse_val())
                if tokens[i][1] == ",":
                    i += 1
            i += 1
            return arr
        if kind == "str":
            return unquote(tok)
        if kind == "word":
            return parse_atom(tok)
        raise ValueError(f"unexpected token {tok!r}")

    val = parse_val()
    if tokens[i][0] != "end":
        raise ValueError(f"trailing token {tokens[i][1]!r}")
    return val


def parse_ftb_file(path: Path) -> Any:
    return parse_ftb_text(path.read_text(encoding="utf-8-sig"))


def _norm_item_field(raw: Any) -> tuple[str | None, int, dict[str, Any] | None]:
    if isinstance(raw, str):
        return raw, 1, None
    if isinstance(raw, dict):
        comps = raw.get("components")
        return raw.get("id"), int(raw.get("count", 1)), comps if comps else None
    return None, 1, None


def _norm_ftb_task(t: dict[str, Any]) -> tuple[Any, ...]:
    tt = t.get("type")
    tid = t.get("id")
    if tt == "item":
        item_id, item_cnt, _ = _norm_item_field(t.get("item"))
        cnt = int(t.get("count", item_cnt))
        return ("item", tid, item_id, cnt, bool(t.get("consume_items", False)))
    if tt == "kill":
        return ("kill", tid, t.get("entity"), int(t.get("value", 1)), t.get("custom_name") or None)
    if tt == "dimension":
        return ("dimension", tid, t.get("dimension"))
    if tt == "structure":
        return ("structure", tid, t.get("structure"))
    if tt == "biome":
        return ("biome", tid, t.get("biome"))
    if tt == "advancement":
        return ("advancement", tid, t.get("advancement"), t.get("criterion") or None)
    if tt == "observation":
        return ("observation", tid, t.get("observation_type"), t.get("to_observe"), int(t.get("timer", 0)))
    if tt == "xp":
        return ("xp", tid, int(t.get("value", 0)), bool(t.get("points", False)))
    return (tt, tid)


def _norm_content_task(qkey: str, ti: int, t: dict[str, Any]) -> tuple[Any, ...]:
    tt = t.get("type")
    tid = stable_quest_hex(f"task:{qkey}:{ti}")
    if tt == "item":
        return ("item", tid, t.get("item"), int(t.get("count", 1)), False)
    if tt == "kill":
        return ("kill", tid, t.get("entity"), int(t.get("count", 1)), t.get("custom_name") or None)
    if tt == "dimension":
        return ("dimension", tid, t.get("dimension"))
    if tt == "structure":
        return ("structure", tid, t.get("structure"))
    if tt == "biome":
        return ("biome", tid, t.get("biome"))
    if tt == "advancement":
        return ("advancement", tid, t.get("advancement"), t.get("criterion") or None)
    if tt == "observation":
        return ("observation", tid, t.get("observe"), t.get("target"), int(t.get("timer", 0)))
    if tt == "xp":
        return ("xp", tid, int(t.get("levels", 0)), False)
    return (tt, tid)


def _norm_ftb_reward(rw: dict[str, Any]) -> tuple[Any, ...]:
    rt = rw.get("type")
    rid = rw.get("id")
    if rt == "item":
        item_id, item_cnt, comps = _norm_item_field(rw.get("item"))
        cnt = int(rw.get("count", item_cnt))
        return ("item", rid, item_id, cnt, comps)
    if rt == "xp":
        return ("xp", rid, int(rw.get("xp", 0)))
    if rt == "xp_levels":
        return ("xp_levels", rid, int(rw.get("xp_levels", 0)))
    if rt == "command":
        return ("command", rid, rw.get("command"), rw.get("auto") or None)
    if rt in ("choice", "random"):
        return (rt, rid, rw.get("table_id") or rw.get("table"))
    return (rt, rid)


def _norm_content_reward(qkey: str, ri: int, rw: dict[str, Any]) -> tuple[Any, ...]:
    rt = rw.get("type")
    rid = stable_quest_hex(f"reward:{qkey}:{ri}")
    if rt == "item":
        comps = rw.get("components")
        return ("item", rid, rw.get("item"), int(rw.get("count", 1)), comps if comps else None)
    if rt == "xp":
        return ("xp", rid, int(rw.get("amount", 0)))
    if rt == "xp_levels":
        return ("xp_levels", rid, int(rw.get("amount", 0)))
    if rt == "command":
        return ("command", rid, rw.get("command"), rw.get("auto") or None)
    if rt in ("choice", "random"):
        table = rw.get("table")
        table_id = rw.get("table_id") or (stable_quest_hex(f"table:{table}") if isinstance(table, str) else table)
        return (rt, rid, table_id)
    return (rt, rid)


def _load_locale_table(lang_dir: Path, loc: str) -> dict[str, Any] | None:
    loc_dir = lang_dir / loc
    if loc_dir.is_dir():
        merged: dict[str, Any] = {}
        files = sorted(list(loc_dir.glob("*.json5")) + list(loc_dir.glob("*.snbt")))
        if files:
            for p in files:
                data = parse_ftb_file(p)
                if isinstance(data, dict):
                    merged.update(data)
            return merged
    for ext in (".json5", ".snbt"):
        p = lang_dir / f"{loc}{ext}"
        if p.is_file():
            data = parse_ftb_file(p)
            return data if isinstance(data, dict) else {}
    return None


def check_content_parity(
    chapters: dict[int, dict[str, Any]],
    quests_root: Path | None = None,
    unlock_path: Path | None = None,
    extra_chapters: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Compare parsed structure of config/ftbquests/quests against quests/content/age_01..16.json.

    Ignores formatting, key order, and visual x/y layout coordinates so FTB Quests rewrites or manual
    crossing tweaks stay valid while catching any drift in quest IDs, deps, tasks, rewards, or EN/IT text.
    """
    errs: list[str] = []
    qroot = quests_root if quests_root is not None else (ROOT / "config" / "ftbquests" / "quests")
    ch_dir = qroot / "chapters"
    lang_dir = qroot / "lang"
    if not ch_dir.is_dir():
        return [f"missing generated FTB Quests chapter directory: {ch_dir}"]

    all_source_chapters: list[dict[str, Any]] = list(chapters.values()) + list(extra_chapters or [])
    key_to_hex = {
        q["key"]: stable_quest_hex("quest:" + q["key"])
        for ch in all_source_chapters
        for q in ch.get("quests", [])
        if isinstance(q.get("key"), str)
    }

    en_lang = _load_locale_table(lang_dir, "en_us")
    it_lang = _load_locale_table(lang_dir, "it_it")
    if en_lang is None:
        errs.append(f"missing FTB Quests en_us lang under {lang_dir}")
    if it_lang is None:
        errs.append(f"missing FTB Quests it_it lang under {lang_dir}")

    for age in range(1, 17):
        if age not in chapters:
            continue
        ch = chapters[age]
        stem = f"{age:02d}_{AGE_KEYS[age - 1]}"
        ch_path = next((ch_dir / f"{stem}{ext}" for ext in (".json5", ".snbt") if (ch_dir / f"{stem}{ext}").is_file()), None)
        if ch_path is None:
            errs.append(f"parity: missing generated chapter for Age {age} ({stem}.json5)")
            continue
        try:
            doc = parse_ftb_file(ch_path)
        except Exception as exc:  # noqa: BLE001
            errs.append(f"parity: {ch_path.name}: failed to parse ({exc})")
            continue
        exp_cid = stable_quest_hex(f"chapter:{AGE_KEYS[age - 1]}")
        if doc.get("id") != exp_cid:
            errs.append(f"parity: {ch_path.name}: chapter id {doc.get('id')!r} != expected {exp_cid!r}")
        if doc.get("filename") != stem:
            errs.append(f"parity: {ch_path.name}: filename {doc.get('filename')!r} != expected {stem!r}")

        got_by_id = {q["id"]: q for q in doc.get("quests", []) if isinstance(q, dict) and isinstance(q.get("id"), str)}
        exp_ids: set[str] = set()
        for q in ch.get("quests", []):
            qk = q.get("key")
            if not isinstance(qk, str):
                continue
            qhex = key_to_hex[qk]
            exp_ids.add(qhex)
            gq = got_by_id.get(qhex)
            if gq is None:
                errs.append(f"parity: {ch_path.name}: missing quest {qk} ({qhex}) from quests/content/age_{age:02d}.json")
                continue
            exp_deps = sorted(key_to_hex[d] for d in q.get("depends_on", []) if d in key_to_hex)
            got_deps = sorted(gq.get("dependencies", []))
            if got_deps != exp_deps:
                errs.append(f"parity: {ch_path.name}:{qk}: dependencies {got_deps} != expected {exp_deps}")
            exp_opt = not bool(q.get("mandatory", True))
            got_opt = bool(gq.get("optional", False))
            if got_opt != exp_opt:
                errs.append(f"parity: {ch_path.name}:{qk}: optional={got_opt} != expected {exp_opt}")
            got_icon, _, _ = _norm_item_field(gq.get("icon"))
            if got_icon != q.get("icon"):
                errs.append(f"parity: {ch_path.name}:{qk}: icon {got_icon!r} != expected {q.get('icon')!r}")
            exp_tasks = [_norm_content_task(qk, ti, t) for ti, t in enumerate(q.get("tasks", []))]
            got_tasks = [_norm_ftb_task(t) for t in gq.get("tasks", [])]
            if got_tasks != exp_tasks:
                errs.append(f"parity: {ch_path.name}:{qk}: tasks mismatch (got={got_tasks}, expected={exp_tasks})")
            exp_rews = [_norm_content_reward(qk, ri, rw) for ri, rw in enumerate(q.get("rewards", []))]
            got_rews = [_norm_ftb_reward(rw) for rw in gq.get("rewards", [])]
            if got_rews != exp_rews:
                errs.append(f"parity: {ch_path.name}:{qk}: rewards mismatch (got={got_rews}, expected={exp_rews})")

            if en_lang is not None:
                if en_lang.get(f"quest.{qhex}.title") != q.get("title"):
                    errs.append(f"parity: en_us quest.{qhex}.title ({qk}) differs from quests/content")
                if en_lang.get(f"quest.{qhex}.quest_desc") != list(q.get("description", [])):
                    errs.append(f"parity: en_us quest.{qhex}.quest_desc ({qk}) differs from quests/content")
                for ti, t in enumerate(q.get("tasks", [])):
                    thex = stable_quest_hex(f"task:{qk}:{ti}")
                    exp_t = t.get("title", q.get("title"))
                    if en_lang.get(f"task.{thex}.title") != exp_t:
                        errs.append(f"parity: en_us task.{thex}.title ({qk}[{ti}]) differs from quests/content")
            if it_lang is not None:
                exp_it_title = q.get("title_it", q.get("title"))
                exp_it_desc = list(q.get("description_it", q.get("description", [])))
                if it_lang.get(f"quest.{qhex}.title") != exp_it_title:
                    errs.append(f"parity: it_it quest.{qhex}.title ({qk}) differs from quests/content")
                if it_lang.get(f"quest.{qhex}.quest_desc") != exp_it_desc:
                    errs.append(f"parity: it_it quest.{qhex}.quest_desc ({qk}) differs from quests/content")
                for ti, t in enumerate(q.get("tasks", [])):
                    thex = stable_quest_hex(f"task:{qk}:{ti}")
                    exp_ti = t.get("title_it", exp_it_title)
                    if it_lang.get(f"task.{thex}.title") != exp_ti:
                        errs.append(f"parity: it_it task.{thex}.title ({qk}[{ti}]) differs from quests/content")

        extra_ids = sorted(set(got_by_id) - exp_ids)
        if extra_ids:
            errs.append(f"parity: {ch_path.name}: {len(extra_ids)} extra quest(s) not in quests/content: {extra_ids[:5]}")
        if en_lang is not None and en_lang.get(f"chapter.{exp_cid}.title") != ch.get("chapter_title"):
            errs.append(f"parity: en_us chapter.{exp_cid}.title differs from age_{age:02d}.json")
        if it_lang is not None and ch.get("chapter_title_it") and it_lang.get(f"chapter.{exp_cid}.title") != ch.get("chapter_title_it"):
            errs.append(f"parity: it_it chapter.{exp_cid}.title differs from age_{age:02d}.json")

    for ch in extra_chapters or []:
        ckey = ch.get("key", "")
        stem = ch.get("filename", ckey)
        ch_path = next((ch_dir / f"{stem}{ext}" for ext in (".json5", ".snbt") if (ch_dir / f"{stem}{ext}").is_file()), None)
        if ch_path is None:
            errs.append(f"parity: missing generated extra chapter ({stem}.json5)")
            continue
        try:
            doc = parse_ftb_file(ch_path)
        except Exception as exc:  # noqa: BLE001
            errs.append(f"parity: {ch_path.name}: failed to parse ({exc})")
            continue
        exp_cid = stable_quest_hex(f"chapter:{ckey}")
        if doc.get("id") != exp_cid:
            errs.append(f"parity: {ch_path.name}: chapter id {doc.get('id')!r} != expected {exp_cid!r}")
        if doc.get("filename") != stem:
            errs.append(f"parity: {ch_path.name}: filename {doc.get('filename')!r} != expected {stem!r}")
        got_by_id = {q["id"]: q for q in doc.get("quests", []) if isinstance(q, dict) and isinstance(q.get("id"), str)}
        exp_ids_ex: set[str] = set()
        for q in ch.get("quests", []):
            qk = q.get("key")
            if not isinstance(qk, str):
                continue
            qhex = key_to_hex[qk]
            exp_ids_ex.add(qhex)
            gq = got_by_id.get(qhex)
            if gq is None:
                errs.append(f"parity: {ch_path.name}: missing quest {qk} ({qhex}) from quests/content/{ckey}.json")
                continue
            exp_deps = sorted(key_to_hex[d] for d in q.get("depends_on", []) if d in key_to_hex)
            got_deps = sorted(gq.get("dependencies", []))
            if got_deps != exp_deps:
                errs.append(f"parity: {ch_path.name}:{qk}: dependencies {got_deps} != expected {exp_deps}")
            exp_opt = not bool(q.get("mandatory", True))
            got_opt = bool(gq.get("optional", False))
            if got_opt != exp_opt:
                errs.append(f"parity: {ch_path.name}:{qk}: optional={got_opt} != expected {exp_opt}")
            got_icon, _, _ = _norm_item_field(gq.get("icon"))
            if got_icon != q.get("icon"):
                errs.append(f"parity: {ch_path.name}:{qk}: icon {got_icon!r} != expected {q.get('icon')!r}")
            exp_tasks = [_norm_content_task(qk, ti, t) for ti, t in enumerate(q.get("tasks", []))]
            got_tasks = [_norm_ftb_task(t) for t in gq.get("tasks", [])]
            if got_tasks != exp_tasks:
                errs.append(f"parity: {ch_path.name}:{qk}: tasks mismatch (got={got_tasks}, expected={exp_tasks})")
            exp_rews = [_norm_content_reward(qk, ri, rw) for ri, rw in enumerate(q.get("rewards", []))]
            got_rews = [_norm_ftb_reward(rw) for rw in gq.get("rewards", [])]
            if got_rews != exp_rews:
                errs.append(f"parity: {ch_path.name}:{qk}: rewards mismatch (got={got_rews}, expected={exp_rews})")
            if en_lang is not None:
                if en_lang.get(f"quest.{qhex}.title") != q.get("title"):
                    errs.append(f"parity: en_us quest.{qhex}.title ({qk}) differs from {ckey}.json")
                if en_lang.get(f"quest.{qhex}.quest_desc") != list(q.get("description", [])):
                    errs.append(f"parity: en_us quest.{qhex}.quest_desc ({qk}) differs from {ckey}.json")
                for ti, t in enumerate(q.get("tasks", [])):
                    thex = stable_quest_hex(f"task:{qk}:{ti}")
                    if en_lang.get(f"task.{thex}.title") != t.get("title", q.get("title")):
                        errs.append(f"parity: en_us task.{thex}.title ({qk}[{ti}]) differs from {ckey}.json")
            if it_lang is not None:
                exp_it_title = q.get("title_it", q.get("title"))
                exp_it_desc = list(q.get("description_it", q.get("description", [])))
                if it_lang.get(f"quest.{qhex}.title") != exp_it_title:
                    errs.append(f"parity: it_it quest.{qhex}.title ({qk}) differs from {ckey}.json")
                if it_lang.get(f"quest.{qhex}.quest_desc") != exp_it_desc:
                    errs.append(f"parity: it_it quest.{qhex}.quest_desc ({qk}) differs from {ckey}.json")
                for ti, t in enumerate(q.get("tasks", [])):
                    thex = stable_quest_hex(f"task:{qk}:{ti}")
                    if it_lang.get(f"task.{thex}.title") != t.get("title_it", exp_it_title):
                        errs.append(f"parity: it_it task.{thex}.title ({qk}[{ti}]) differs from {ckey}.json")
        extra_ids_ex = sorted(set(got_by_id) - exp_ids_ex)
        if extra_ids_ex:
            errs.append(f"parity: {ch_path.name}: {len(extra_ids_ex)} extra quest(s) not in {ckey}.json: {extra_ids_ex[:5]}")
        if en_lang is not None and en_lang.get(f"chapter.{exp_cid}.title") != ch.get("chapter_title"):
            errs.append(f"parity: en_us chapter.{exp_cid}.title differs from {ckey}.json")
        if it_lang is not None and ch.get("chapter_title_it") and it_lang.get(f"chapter.{exp_cid}.title") != ch.get("chapter_title_it"):
            errs.append(f"parity: it_it chapter.{exp_cid}.title differs from {ckey}.json")

    # Verify age_unlock_quests.json matches a01..a15_complete quest IDs.
    up = unlock_path if unlock_path is not None else (ROOT / "config" / "oalgocraft" / "age_unlock_quests.json")
    if up.is_file():
        try:
            unlocks = json.loads(up.read_text(encoding="utf-8"))
            for age in range(2, 17):
                ek = f"a{age - 1:02d}_complete"
                if ek in key_to_hex and unlocks.get(str(age)) != key_to_hex[ek]:
                    errs.append(f"parity: {up.name}: age {age} unlock id {unlocks.get(str(age))!r} != {ek} ({key_to_hex[ek]!r})")
        except Exception as exc:  # noqa: BLE001
            errs.append(f"parity: could not parse {up.name} ({exc})")

    # Verify chapter_groups.json5 covers every non-empty group referenced by generated chapters,
    # and every Codex chapter/quest/task has EN/IT lang entries.
    cg_path = next((qroot / f"chapter_groups{ext}" for ext in (".json5", ".snbt") if (qroot / f"chapter_groups{ext}").is_file()), None)
    valid_groups: set[str] = set()
    if cg_path is not None:
        try:
            cg_doc = parse_ftb_file(cg_path)
            valid_groups = {g["id"] for g in cg_doc.get("chapter_groups", []) if isinstance(g, dict) and g.get("id")}
        except Exception as exc:  # noqa: BLE001
            errs.append(f"parity: {cg_path.name}: failed to parse ({exc})")
    for cx_path in sorted(list(ch_dir.glob("cx_*.json5")) + list(ch_dir.glob("cx_*.snbt"))):
        try:
            doc = parse_ftb_file(cx_path)
        except Exception as exc:  # noqa: BLE001
            errs.append(f"parity: {cx_path.name}: failed to parse ({exc})")
            continue
        grp = doc.get("group", "")
        if grp and valid_groups and grp not in valid_groups:
            errs.append(f"parity: {cx_path.name}: group {grp!r} missing from chapter_groups")
        cid = doc.get("id", "")
        if en_lang is not None and cid and f"chapter.{cid}.title" not in en_lang:
            errs.append(f"parity: {cx_path.name}: missing en_us chapter.{cid}.title")
        if it_lang is not None and cid and f"chapter.{cid}.title" not in it_lang:
            errs.append(f"parity: {cx_path.name}: missing it_it chapter.{cid}.title")
        for q in doc.get("quests", []):
            qid = q.get("id", "")
            if en_lang is not None and f"quest.{qid}.title" not in en_lang:
                errs.append(f"parity: {cx_path.name}: missing en_us quest.{qid}.title")
            if it_lang is not None and f"quest.{qid}.title" not in it_lang:
                errs.append(f"parity: {cx_path.name}: missing it_it quest.{qid}.title")
    return errs


def _find_cycles_iterative(graph: dict[str, list[str]], label: str) -> list[str]:
    """Iterative 3-color DFS cycle detector (avoids recursion limits and global setrecursionlimit)."""
    errs: list[str] = []
    state: dict[str, int] = {}
    for start in sorted(graph):
        if state.get(start, 0) != 0:
            continue
        state[start] = 1
        trail: list[str] = [start]
        stack: list[tuple[str, int]] = [(start, 0)]
        while stack:
            node, idx = stack[-1]
            deps = graph.get(node, [])
            if idx < len(deps):
                stack[-1] = (node, idx + 1)
                nxt = deps[idx]
                if nxt not in graph:
                    continue
                st = state.get(nxt, 0)
                if st == 1:
                    errs.append(f"{label}: " + " -> ".join(trail + [nxt]))
                elif st == 0:
                    state[nxt] = 1
                    trail.append(nxt)
                    stack.append((nxt, 0))
            else:
                state[node] = 2
                trail.pop()
                stack.pop()
    return errs


def check_generated_chapters(
    idx: Index | None = None,
    resolver: AgeResolver | None = None,
) -> list[str]:
    """Verify generated Age and Codex chapter JSON5/SNBT files: autofocus, spacing/overlaps, deadlocks, and line clarity."""
    errs: list[str] = []
    if not GENERATED_CHAPTERS_DIR.is_dir():
        return errs
    all_q: dict[str, tuple[str, dict[str, Any]]] = {}
    age_files = {f"{n:02d}_{AGE_KEYS[n - 1]}.json5": n for n in range(1, 17)}

    ch_files = sorted(list(GENERATED_CHAPTERS_DIR.glob("*.json5")) + list(GENERATED_CHAPTERS_DIR.glob("*.snbt")))
    for gen_ch in ch_files:
        try:
            gdoc = parse_ftb_file(gen_ch)
        except Exception as exc:  # noqa: BLE001
            errs.append(f"{gen_ch.name}: could not parse generated chapter ({exc})")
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
            if gen_ch.name.startswith("cx_") and idx is not None:
                icon_id, _, _ = _norm_item_field(q.get("icon"))
                if isinstance(icon_id, str) and ":" in icon_id and not idx.item_known(icon_id):
                    errs.append(f"{gen_ch.name}:{qid}: unknown codex icon '{icon_id}'")
                for t in q.get("tasks", []):
                    if t.get("type") == "item":
                        iid, _, _ = _norm_item_field(t.get("item"))
                        if isinstance(iid, str) and ":" in iid and not idx.item_known(iid):
                            errs.append(f"{gen_ch.name}:{qid}: unknown codex task item '{iid}'")
                for rw in q.get("rewards", []):
                    if rw.get("type") == "item":
                        iid, _, _ = _norm_item_field(rw.get("item"))
                        if isinstance(iid, str) and ":" in iid and not idx.item_known(iid):
                            errs.append(f"{gen_ch.name}:{qid}: unknown codex reward item '{iid}'")

        # Pairwise node spacing / overlap check (using squared distance).
        coords = [(q.get("id"), float(q.get("x", 0.0)), float(q.get("y", 0.0)), float(q.get("size", 1.0))) for q in qs]
        for i in range(len(coords)):
            id1, x1, y1, _ = coords[i]
            for j in range(i + 1, len(coords)):
                id2, x2, y2, _ = coords[j]
                dx, dy = x1 - x2, y1 - y2
                dsq = dx * dx + dy * dy
                if dsq < 0.0001:
                    errs.append(f"{gen_ch.name}: overlapping quests {id1} and {id2} at ({x1}, {y1})")
                elif dsq < 3.24:
                    errs.append(f"{gen_ch.name}: crowded quests {id1} and {id2} (distance {dsq ** 0.5:.2f} < 1.8)")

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
            minx = pa[0] if pa[0] < pb[0] else pb[0]
            maxx = pb[0] if pa[0] < pb[0] else pa[0]
            miny = pa[1] if pa[1] < pb[1] else pb[1]
            maxy = pb[1] if pa[1] < pb[1] else pa[1]
            for qid, qx, qy, qsz in coords:
                if qid in (a, b):
                    continue
                lim = 0.70 * qsz
                if qx < minx - lim or qx > maxx + lim or qy < miny - lim or qy > maxy + lim:
                    continue
                dsq = _geom_point_seg_dist_sq(qx, qy, pa[0], pa[1], pb[0], pb[1])
                if dsq < lim * lim:
                    errs.append(f"{gen_ch.name}: visible edge {a}->{b} passes through node {qid} (dist {dsq ** 0.5:.2f})")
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
    gen_graph: dict[str, list[str]] = {}
    for qid, (fn, q) in all_q.items():
        deps = [dep for dep in q.get("dependencies", []) if dep in all_q]
        gen_graph[qid] = deps
        for dep in q.get("dependencies", []):
            if dep not in all_q:
                errs.append(f"{fn}:{qid}: dependency {dep} does not exist in generated chapters")
    errs.extend(_find_cycles_iterative(gen_graph, "generated quest cycle"))
    return errs


def text_problems(s: str) -> list[str]:
    out = []
    if TEXT_AMP.search(s.replace("\\\\", "").replace("\\&", "")):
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


def load_extra_chapters() -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    extras: list[dict[str, Any]] = []
    for name in EXTRA_CHAPTERS:
        p = CONTENT_DIR / f"{name}.json"
        if not p.is_file():
            continue
        try:
            extras.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{p.name}: invalid JSON ({exc})")
    return extras, errors


def validate_extra_chapters(
    extra_chapters: list[dict[str, Any]],
    main_chapters: dict[int, dict[str, Any]],
    idx: Index,
    resolver: AgeResolver,
) -> tuple[list[str], list[str], dict[str, int]]:
    """Validate optional expansion chapters (e.g. quests/content/latexcraft_omega.json)."""
    errors: list[str] = []
    warnings: list[str] = []
    counts: dict[str, int] = {}
    main_keys: dict[str, int] = {
        q["key"]: age
        for age, ch in main_chapters.items()
        for q in ch.get("quests", [])
        if isinstance(q.get("key"), str)
    }

    def chk_item(i: Any, ctx: str, age: int, role: str) -> None:
        if not isinstance(i, str) or ":" not in i:
            errors.append(f"{ctx}: invalid item id {i!r}")
            return
        if not idx.item_known(i):
            errors.append(f"{ctx}: unknown item '{i}' (not in items.txt / port mod / kubejs manifest / contract)")
            return
        ra, src = resolver.resolve(i)
        if src != "fallback" and ra > age:
            errors.append(f"{ctx}: {role} item '{i}' resolves to Age {ra} ({src}) > chapter Age {age}")

    def chk_text(s: Any, ctx: str) -> None:
        if isinstance(s, str):
            for prob in text_problems(s):
                errors.append(f"{ctx}: {prob}: {s[:60]!r}")

    seen_global: set[str] = set(main_keys)
    for data in extra_chapters:
        ckey = data.get("key", "")
        fn = f"{ckey}.json"
        age = data.get("age")
        if type(age) is not int or not 1 <= age <= 16:
            errors.append(f"{fn}: invalid 'age' {age!r}")
            continue
        for f in ("chapter_title", "chapter_subtitle", "icon", "entry_quest", "quests"):
            if f not in data:
                errors.append(f"{fn}: missing top-level '{f}'")
        chk_text(data.get("chapter_title"), fn)
        chk_text(data.get("chapter_subtitle"), fn)
        chk_text(data.get("chapter_title_it"), f"{fn}:chapter_title_it")
        chk_text(data.get("chapter_subtitle_it"), f"{fn}:chapter_subtitle_it")
        if isinstance(data.get("icon"), str):
            chk_item(data["icon"], f"{fn}:icon", age, "icon")
        quests = data.get("quests")
        if not isinstance(quests, list) or not quests:
            errors.append(f"{fn}: 'quests' must be a non-empty list")
            continue
        counts[ckey] = len(quests)
        local_q: dict[str, dict[str, Any]] = {}
        seen_icons: dict[str, list[str]] = {}
        seen_task_items: dict[str, list[str]] = {}
        for qi, q in enumerate(quests):
            key = q.get("key")
            if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]+", key):
                errors.append(f"{fn} quest[{qi}]: invalid key {key!r}")
                continue
            ctx = f"{fn}:{key}"
            if key in seen_global:
                errors.append(f"{ctx}: duplicate key")
                continue
            seen_global.add(key)
            local_q[key] = q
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
            if not isinstance(q.get("title_it"), str) or not q["title_it"].strip():
                errors.append(f"{ctx}: missing 'title_it'")
            else:
                chk_text(q["title_it"], ctx)
            d2 = q.get("description_it")
            if not isinstance(d2, list) or not 2 <= len(d2) <= 4 or any(not isinstance(s, str) or not s.strip() for s in d2):
                errors.append(f"{ctx}: 'description_it' must be a list of 2-4 non-empty strings")
            else:
                for s in d2:
                    chk_text(s, ctx)
                    if "Dimensione del Latex" in s:
                        errors.append(f"{ctx}: Italian text should use 'Dimensione del Lattice' instead of 'Dimensione del Latex'")
                    m_rt = EN_RECIPE_TYPE_IT.search(s)
                    if m_rt:
                        errors.append(f"{ctx}: untranslated English recipe type '({m_rt.group(1)})' in description_it")
            if q.get("category") not in ALLOWED_CATEGORIES:
                errors.append(f"{ctx}: invalid category {q.get('category')!r}")
            if q.get("mandatory") is not False:
                errors.append(f"{ctx}: extra chapter quest must have 'mandatory': false")
            ic = q.get("icon")
            if isinstance(ic, str):
                chk_item(ic, f"{ctx}:icon", age, "icon")
                seen_icons.setdefault(ic, []).append(key)
            else:
                errors.append(f"{ctx}: missing icon")
            deps = q.get("depends_on")
            if not isinstance(deps, list) or not deps or any(not isinstance(d, str) for d in deps):
                errors.append(f"{ctx}: 'depends_on' must be a non-empty list of strings")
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
                chk_text(t.get("title_it"), tctx)
                if tt == "item":
                    chk_item(t.get("item"), tctx, age, "task")
                    if isinstance(t.get("item"), str):
                        seen_task_items.setdefault(t["item"], []).append(key)
                    if type(t.get("count", 1)) is not int or t.get("count", 1) < 1:
                        errors.append(f"{tctx}: count must be >= 1")
                elif tt == "kill":
                    if t.get("entity") not in idx.entities:
                        errors.append(f"{tctx}: unknown entity {t.get('entity')!r}")
                    if type(t.get("count", 1)) is not int or t.get("count", 1) < 1:
                        errors.append(f"{tctx}: count must be >= 1")
                elif tt == "dimension":
                    d = t.get("dimension")
                    if d not in idx.dimensions:
                        errors.append(f"{tctx}: unknown dimension {d!r}")
                    else:
                        da = int((resolver.cfg.get("dimensions") or {}).get(d, resolver.fallback))
                        if da > age:
                            errors.append(f"{tctx}: dimension {d} requires Age {da} (ages.json) > {age}")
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
                    if ob == "block" and tg not in idx.blocks:
                        errors.append(f"{tctx}: unknown block {tg!r}")
                    elif ob == "entity" and tg not in idx.entities:
                        errors.append(f"{tctx}: unknown entity {tg!r}")
                    elif ob not in ("block", "entity"):
                        errors.append(f"{tctx}: observe must be 'block' or 'entity'")
                elif tt == "xp":
                    if type(t.get("levels")) is not int or t["levels"] < 1:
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
                    chk_item(r.get("item"), rctx, age, "reward")
                    if type(r.get("count", 1)) is not int or not 1 <= r.get("count", 1) <= 64:
                        errors.append(f"{rctx}: count must be 1-64")
                elif rt in ("xp", "xp_levels"):
                    if type(r.get("amount")) is not int or r["amount"] < 1:
                        errors.append(f"{rctx}: amount must be >= 1")
                elif rt == "command":
                    if not isinstance(r.get("command"), str) or not r["command"].startswith("/"):
                        errors.append(f"{rctx}: command reward needs a slash-prefixed 'command'")
        for ic, qks in sorted(seen_icons.items()):
            if len(qks) > 1:
                errors.append(f"{fn}: duplicate icon '{ic}' shared by {qks}")
        for it, qks in sorted(seen_task_items.items()):
            if len(qks) > 1:
                errors.append(f"{fn}: duplicate task item '{it}' shared by {qks}")
        entry_key = data.get("entry_quest")
        if entry_key not in local_q:
            errors.append(f"{fn}: entry_quest {entry_key!r} not found in chapter quests")
            continue
        children: dict[str, list[str]] = {}
        local_graph: dict[str, list[str]] = {}
        for k, q in local_q.items():
            qdeps = q.get("depends_on", []) if isinstance(q.get("depends_on"), list) else []
            local_graph[k] = [d for d in qdeps if d in local_q]
            for d in qdeps:
                if d in local_q:
                    children.setdefault(d, []).append(k)
                elif d in main_keys:
                    if main_keys[d] > age:
                        errors.append(f"{fn}:{k}: depends on later-Age quest {d} (Age {main_keys[d]} > {age})")
                else:
                    errors.append(f"{fn}:{k}: depends on unknown quest {d!r}")
        seen_r, stack = {entry_key}, [entry_key]
        while stack:
            c = stack.pop()
            for ch_k in children.get(c, []):
                if ch_k not in seen_r:
                    seen_r.add(ch_k)
                    stack.append(ch_k)
        for k in local_q:
            if k not in seen_r:
                errors.append(f"{fn}:{k}: not reachable from {entry_key}")
        errors.extend(_find_cycles_iterative(local_graph, f"{fn} dependency cycle"))
    return errors, warnings, counts


def validate(chapters: dict[int, dict[str, Any]], idx: Index, resolver: AgeResolver,
             allow_missing_ages: bool = False,
             extra_chapters: list[dict[str, Any]] | None = None) -> tuple[list[str], list[str], dict[str, Any]]:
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
        if not resolver.populated:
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
        chk_text(data.get("chapter_title_it"), f"{fn}:chapter_title_it")
        chk_text(data.get("chapter_subtitle_it"), f"{fn}:chapter_subtitle_it")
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
                if type(r.get("count", 1)) is not int or not 1 <= r.get("count", 1) <= 64:
                    errors.append(f"{fn}:table {tname}[{ri}]: count must be 1-64")
        quests = data.get("quests")
        if not isinstance(quests, list):
            errors.append(f"{fn}: 'quests' must be a list")
            continue
        if not 18 <= len(quests) <= 50:
            errors.append(f"{fn}: quest count {len(quests)} outside 18-50")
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
            if "title_it" in q:
                if not isinstance(q["title_it"], str) or not q["title_it"].strip():
                    errors.append(f"{ctx}: 'title_it' must be a non-empty string when present")
                else:
                    chk_text(q["title_it"], ctx)
            if "description_it" in q:
                d2 = q["description_it"]
                if not isinstance(d2, list) or not 2 <= len(d2) <= 4 or any(not isinstance(s, str) or not s.strip() for s in d2):
                    errors.append(f"{ctx}: 'description_it' must be a list of 2-4 non-empty strings when present")
                else:
                    for s in d2:
                        chk_text(s, ctx)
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
                deps = []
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
                chk_text(t.get("title_it"), tctx)
                if tt == "item":
                    chk_item(t.get("item"), tctx, n, "task")
                    if type(t.get("count", 1)) is not int or t.get("count", 1) < 1:
                        errors.append(f"{tctx}: count must be >= 1")
                elif tt == "kill":
                    if t.get("entity") not in idx.entities:
                        errors.append(f"{tctx}: unknown entity {t.get('entity')!r}")
                    elif not resolver.populated:
                        pa = PLANNED_NAMESPACE_AGE.get(t["entity"].split(":")[0], 1)
                        if pa > n:
                            warnings.append(f"{tctx}: entity '{t['entity']}' mod is planned for Age {pa} > {n}")
                    if type(t.get("count", 1)) is not int or t.get("count", 1) < 1:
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
                    if type(t.get("levels")) is not int or t["levels"] < 1:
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
                    if type(r.get("count", 1)) is not int or not 1 <= r.get("count", 1) <= 64:
                        errors.append(f"{rctx}: count must be 1-64")
                elif rt in ("xp", "xp_levels"):
                    if type(r.get("amount")) is not int or r["amount"] < 1:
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
                    if a == n and d not in EXEMPT_QUEST_DIMENSIONS]
        dims_used = {t.get("dimension") for q in quests for t in q.get("tasks", []) if t.get("type") == "dimension"}
        for ech in extra_chapters or []:
            if ech.get("age") == n:
                dims_used |= {
                    t.get("dimension")
                    for q in ech.get("quests", [])
                    for t in q.get("tasks", [])
                    if t.get("type") == "dimension"
                }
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

    # dependency graph checks (do not rely on mutated q["depends_on"])
    def _deps_of(q_obj: dict[str, Any]) -> list[str]:
        ds = q_obj.get("depends_on")
        return ds if isinstance(ds, list) and all(isinstance(d, str) for d in ds) else []

    for key, (n, q) in all_q.items():
        qdeps = _deps_of(q)
        for d in qdeps:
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
        if not key.endswith("_start") and not qdeps:
            errors.append(f"age_{n:02d}.json:{key}: non-entry quest without dependencies (would always be visible)")
    # reachability from entry
    children: dict[str, list[str]] = {}
    for key, (_, q) in all_q.items():
        for d in _deps_of(q):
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
    # cycles + depth (iterative 3-color DFS)
    graph = {k: [d for d in _deps_of(q) if d in all_q] for k, (_, q) in all_q.items()}
    errors.extend(_find_cycles_iterative(graph, "dependency cycle"))
    state: dict[str, int] = {}
    depth: dict[str, int] = {}
    for start in sorted(graph):
        if state.get(start, 0) != 0:
            continue
        state[start] = 1
        dfs_stack: list[tuple[str, int]] = [(start, 0)]
        while dfs_stack:
            node, di = dfs_stack[-1]
            nds = graph[node]
            if di < len(nds):
                dfs_stack[-1] = (node, di + 1)
                nxt = nds[di]
                if state.get(nxt, 0) == 0:
                    state[nxt] = 1
                    dfs_stack.append((nxt, 0))
            else:
                depth[node] = max((depth.get(d, 0) + 1 for d in nds if state.get(d) == 2), default=0)
                state[node] = 2
                dfs_stack.pop()
    maxd = max(depth.values(), default=0)
    stats["max_depth"] = maxd
    if maxd >= 1000:
        errors.append(f"longest dependency chain {maxd} >= 1000 (FTB Quests limit)")
    stats["total"] = len(all_q)
    return errors, warnings, stats


def check_codex_sources(
    resolver: AgeResolver,
    codex_dir: Path | None = None,
    idx: Index | None = None,
) -> list[str]:
    """Validate quests/codex/codex_01..16.json for over-age/unknown items, rewards, text hazards, deps, and cycles."""
    cdir = codex_dir if codex_dir is not None else (ROOT / "quests" / "codex")
    if not cdir.is_dir():
        return []
    errs: list[str] = []
    all_keys: dict[str, tuple[int, dict[str, Any]]] = {}
    main_starts = {f"a{n:02d}_start" for n in range(1, 17)}

    def _chk_codex_item(item_id: Any, ctx: str, age: int, role: str) -> None:
        if not isinstance(item_id, str) or ":" not in item_id:
            return
        if idx is not None and not idx.item_known(item_id):
            errs.append(f"{ctx}: unknown {role} '{item_id}'")
            return
        if resolver.populated:
            ra, src = resolver.resolve(item_id)
            if src != "fallback" and ra > age:
                errs.append(f"{ctx}: {role} '{item_id}' resolves to Age {ra} ({src}) > chapter Age {age}")

    for p in sorted(cdir.glob("codex_*.json")):
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            errs.append(f"{p.name}: invalid JSON ({exc})")
            continue
        age = doc.get("age")
        if type(age) is not int or not 1 <= age <= 16:
            errs.append(f"{p.name}: invalid age {age!r}")
            continue
        for ch in doc.get("chapters", []):
            ch_icon = ch.get("icon")
            _chk_codex_item(ch_icon, f"{p.name}:{ch.get('slug', '?')}", age, "chapter icon")
            for q in ch.get("quests", []):
                qk = q.get("key")
                if not isinstance(qk, str):
                    errs.append(f"{p.name}: codex quest missing string key")
                    continue
                if qk in all_keys:
                    errs.append(f"{p.name}: duplicate codex key {qk}")
                all_keys[qk] = (age, q)
                qctx = f"{p.name}:{qk}"
                _chk_codex_item(q.get("icon"), qctx, age, "icon")
                for field in ("title", "title_it"):
                    val = q.get(field)
                    if isinstance(val, str):
                        for prob in text_problems(val):
                            errs.append(f"{qctx}:{field}: {prob}: {val[:60]!r}")
                for field in ("description", "description_it"):
                    vals = q.get(field)
                    if isinstance(vals, list):
                        for s in vals:
                            if isinstance(s, str):
                                for prob in text_problems(s):
                                    errs.append(f"{qctx}:{field}: {prob}: {s[:60]!r}")
                for t in q.get("tasks", []):
                    if t.get("type") == "item":
                        _chk_codex_item(t.get("item"), qctx, age, "task item")
                for rw in q.get("rewards", []):
                    if rw.get("type") == "item":
                        _chk_codex_item(rw.get("item"), qctx, age, "reward item")
    codex_graph: dict[str, list[str]] = {}
    for qk, (age, q) in all_keys.items():
        qdeps = [d for d in q.get("depends_on", []) if d in all_keys]
        codex_graph[qk] = qdeps
        for dep in q.get("depends_on", []):
            if dep in main_starts:
                if int(dep[1:3]) != age:
                    errs.append(f"codex:{qk}: depends on wrong Age entry {dep} (chapter Age {age})")
            elif dep not in all_keys:
                errs.append(f"codex:{qk}: depends on unknown codex key {dep!r}")
            elif all_keys[dep][0] > age:
                errs.append(f"codex:{qk} (Age {age}): depends on later-Age codex quest {dep} (Age {all_keys[dep][0]})")
    errs.extend(_find_cycles_iterative(codex_graph, "codex dependency cycle"))
    return errs


def validate_lang_files() -> list[str]:
    """Reject FTB text-parser hazards and check EN/IT key parity in generated FTB Quests lang files."""
    lang_root = ROOT / "config" / "ftbquests" / "quests" / "lang"
    errs: list[str] = []
    if not lang_root.is_dir():
        return errs
    by_locale: dict[str, set[str]] = {}
    lang_files = sorted(list(lang_root.rglob("*.json5")) + list(lang_root.rglob("*.snbt")))
    for p in lang_files:
        try:
            data = parse_ftb_file(p)
        except Exception as exc:  # noqa: BLE001
            errs.append(f"{p.relative_to(ROOT)}: invalid JSON/JSON5 ({exc})")
            continue
        if not isinstance(data, dict):
            errs.append(f"{p.relative_to(ROOT)}: expected object root in lang file")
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
                if re.search(r"&\s", s.replace("\\\\", "").replace("\\&", "")):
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
    extra_chapters, extra_load_errors = load_extra_chapters()
    errors += extra_load_errors
    if a.allow_missing_ages:
        errors = [e for e in errors if not e.startswith("missing quest content file")]
    idx = Index()
    if idx.missing_dumps:
        print(
            f"ERROR: missing registry dump ({', '.join(idx.missing_dumps)}) under {idx.reg_dir} and {idx.ci_reg_dir}.\n"
            "Run 'python scripts/ci_registry.py unpack' (or '/oalgocraft dump' on a server) first.",
            file=sys.stderr,
        )
        return 1
    resolver = AgeResolver(ages_json=a.ages_json, item_ages=a.item_ages)
    e2, warnings, stats = validate(chapters, idx, resolver, a.allow_missing_ages, extra_chapters=extra_chapters)
    errors += e2
    ex_errs, ex_warns, ex_counts = validate_extra_chapters(extra_chapters, chapters, idx, resolver)
    errors += ex_errs
    warnings += ex_warns
    errors += check_generated_chapters(idx=idx, resolver=resolver)
    errors += check_content_parity(chapters, extra_chapters=extra_chapters)
    errors += check_codex_sources(resolver, idx=idx)
    errors += validate_lang_files()
    print(f"Index: {len(idx.items)} native and source-registered items (custom manifest {len(idx.kubejs_manifest)}), "
          f"{len(idx.entities)} entities, {len(idx.dimensions)} dimensions, {len(idx.structures)} structures, "
          f"{len(idx.advancements)} advancements")
    for n, (t, m, o) in sorted(stats["per_age"].items()):
        print(f"  Age {n:2d}: {t:2d} quests ({m} mandatory, {o} optional)")
    for ename, ecnt in sorted(ex_counts.items()):
        print(f"  Extra {ename}: {ecnt:2d} quests (0 mandatory, {ecnt} optional)")
    print(f"Total {stats.get('total', 0) + sum(ex_counts.values())} quests, longest dependency chain {stats.get('max_depth', 0)}")
    if resolver.dump_path:
        print(f"Age resolution: core-mod dump {resolver.dump_path}")
    elif resolver.tags_path:
        print(f"Age resolution: config/oalgocraft/ages.json + {resolver.tags_path}")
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
