#!/usr/bin/env python3
"""
LatexCraft V3 Quantitative Structure Worldgen Balance, NBT Palette/Property,
Anti-Floating Skirt, Underground Enclosure, 200x200 Chunk Distribution Simulator,
and CristelLib 100% Parity Auditor & Sync Tool.

Audits ALL existing (140) + Wave 2 V3 (66 -> 206 total) structures, structure_sets,
template_pools, .nbt templates, loot tables, biome tags, boss mega-arena contracts,
and cross-mod CristelLib configs.

Usage:
  py -3.14 tools/audit_structure_balance_v3.py
  py -3.14 tools/audit_structure_balance_v3.py --wave2-only
  py -3.14 tools/audit_structure_balance_v3.py --owner lc2-str-small-20
  py -3.14 tools/audit_structure_balance_v3.py --sync-cristellib
  py -3.14 tools/audit_structure_balance_v3.py --strict --expect-total 206 --json-out build/audit_structure_balance_v3.json
"""

from __future__ import annotations

import argparse
import collections
import glob
import json
import math
import pathlib
import random
import re
import sys
import zipfile
from dataclasses import dataclass, field
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import nbt_io  # noqa: E402

MOD_ID = "latexcraft"
NS_PREFIX = f"{MOD_ID}:"
MC_26_4_DATA_VERSION = 5136

NON_STRUCTURAL_BLOCKS = frozenset({
    "minecraft:air",
    "minecraft:cave_air",
    "minecraft:void_air",
    "minecraft:structure_void",
})

AIR_BLOCKS = frozenset({
    "minecraft:air",
    "minecraft:cave_air",
    "minecraft:void_air",
})

FLUID_BLOCKS = frozenset({
    "minecraft:water",
    "minecraft:lava",
    "minecraft:bubble_column",
    "latexcraft:liquid_latex_block",
    "latexcraft:black_liquid_latex_block",
    "latexcraft:white_liquid_latex_block",
    "latexcraft:liquid_goo_block",
    "latexcraft:molten_latex_block",
})

FORBIDDEN_BOSS_TREE_BLOCKS = frozenset({
    "latexcraft:latex_tree_seeds",
    "latexcraft:latex_tree_sapling",
    "latexcraft:latex_tree_fruit_block",
})

FORBIDDEN_MULTI_COLUMN_TANKS = frozenset({
    "latexcraft:latex_tank_medium",
    "latexcraft:latex_tank_large",
    "latexcraft:latex_tank_giant",
})

GIANT_BOSS_ENTITY_IDS = frozenset({
    "latexcraft:v3_obsidian_leviathan",
    "latexcraft:v3_arch_inquisitor",
    "latexcraft:v3_abyssal_kraken_empress",
    "latexcraft:v3_ferro_juggernaut",
    "latexcraft:v3_prismatic_seraph",
    "latexcraft:v3_primordial_goomother",
})

BOSS_ARENA_CONTRACTS: dict[str, dict[str, Any]] = {
    "v3_boss_arena_caldera_crucible": {
        "owner": "lc2-str-boss-1",
        "altar": "latexcraft:v3_leviathan_summon_altar",
        "boss": "latexcraft:v3_obsidian_leviathan",
        "underground": False,
        "aquatic": False,
    },
    "v3_boss_arena_fanatic_basilica": {
        "owner": "lc2-str-boss-1",
        "altar": "latexcraft:v3_inquisitor_summon_altar",
        "boss": "latexcraft:v3_arch_inquisitor",
        "underground": False,
        "aquatic": False,
    },
    "v3_boss_arena_abyssal_maw": {
        "owner": "lc2-str-boss-2",
        "altar": "latexcraft:v3_kraken_summon_altar",
        "boss": "latexcraft:v3_abyssal_kraken_empress",
        "underground": False,
        "aquatic": True,
    },
    "v3_boss_arena_titan_foundry": {
        "owner": "lc2-str-boss-2",
        "altar": "latexcraft:v3_juggernaut_summon_altar",
        "boss": "latexcraft:v3_ferro_juggernaut",
        "underground": False,
        "aquatic": False,
    },
    "v3_boss_arena_prismatic_sanctum": {
        "owner": "lc2-str-boss-3",
        "altar": "latexcraft:v3_seraph_summon_altar",
        "boss": "latexcraft:v3_prismatic_seraph",
        "underground": False,
        "aquatic": False,
    },
    "v3_boss_arena_brood_nexus": {
        "owner": "lc2-str-boss-3",
        "altar": "latexcraft:v3_goomother_summon_altar",
        "boss": "latexcraft:v3_primordial_goomother",
        "underground": True,
        "aquatic": False,
    },
}

# Expected Wave 2 tier spacing & separation bands (from brief #3349 & builder briefs)
TIER_RULES: dict[str, dict[str, Any]] = {
    "v3_small":      {"label": "V3 Small",               "spacing": (22, 30),  "separation": (10, 15), "rank": 1, "wave": 2},
    "v3_medium":     {"label": "V3 Medium",              "spacing": (34, 44),  "separation": (16, 22), "rank": 2, "wave": 2},
    "v3_dungeon":    {"label": "V3 Underground Dungeon", "spacing": (40, 48),  "separation": (18, 24), "rank": 3, "wave": 2},
    "v3_large":      {"label": "V3 Large",               "spacing": (52, 68),  "separation": (24, 34), "rank": 4, "wave": 2},
    "v3_colossal":   {"label": "V3 Colossal",            "spacing": (86, 96),  "separation": (42, 50), "rank": 5, "wave": 2},
    "v3_boss_arena": {"label": "V3 Boss Mega-Arena",     "spacing": (100, 116), "separation": (50, 60), "rank": 6, "wave": 2},
    "legacy_mid":    {"label": "Legacy Mid-Tier",        "spacing": (16, 24),  "separation": (7, 11),  "rank": 0, "wave": 1},
    "legacy_major":  {"label": "Legacy Major",           "spacing": (26, 32),  "separation": (12, 16), "rank": 0, "wave": 1},
    "legacy_mega":   {"label": "Legacy Mega",            "spacing": (36, 52),  "separation": (18, 26), "rank": 0, "wave": 1},
}

LEGACY_MEGA_SETS = frozenset({
    "mega_boss_dungeons",
    "mega_complexes",
    "v63_apex_boss_palaces",
    "v64_primordial_mega_dungeons",
    "v65_imperial_grand_palace",
    "v66_apotheosis_mega_dungeons",
    "v67_grand_arena_and_basilica",
})

LEGACY_MAJOR_SETS = frozenset({
    "latex_fortresses",
    "leviathan_citadel",
    "v61_village_outposts",
    "v61_scenic_wonders",
    "v62_grand_sanctuaries",
    "v62_industrial_complexes",
})

SUPPORTED_TERRAIN_ADAPTATIONS = frozenset({
    "beard_box",
    "beard_thin",
    "bury",
    "encapsulate",
    "none",
})

BOOL_VALS = frozenset({"false", "true"})
CARDINAL_VALS = frozenset({"north", "south", "east", "west"})
ALL_FACING_VALS = frozenset({"north", "south", "east", "west", "up", "down"})
AXIS_VALS = frozenset({"x", "y", "z"})
WALL_SIDE_VALS = frozenset({"none", "low", "tall"})
STAIR_SHAPE_VALS = frozenset({"straight", "inner_left", "inner_right", "outer_left", "outer_right"})
SLAB_TYPE_VALS = frozenset({"bottom", "top", "double"})
HALF_VALS = frozenset({"bottom", "top"})
DOUBLE_HALF_VALS = frozenset({"lower", "upper"})
HINGE_VALS = frozenset({"left", "right"})
LATEX_FLUID_VALS = frozenset({"none", "black_latex", "white_latex", "liquid_goo"})
LIQUID_LEVEL_VALS = frozenset(str(i) for i in range(16))
LEAVES_DIST_VALS = frozenset(str(i) for i in range(1, 8))
ROTATION_16_VALS = frozenset(str(i) for i in range(16))
JIGSAW_ORIENTATION_VALS = frozenset({
    "down_east", "down_north", "down_south", "down_west",
    "up_east", "up_north", "up_south", "up_west",
    "west_up", "east_up", "north_up", "south_up",
})


@dataclass
class Issue:
    severity: str  # "ERROR" or "WARN"
    owner: str
    category: str
    subject: str
    message: str


@dataclass
class StructureMeta:
    struct_id: str
    owner: str
    tier: str
    is_wave2: bool
    step: str
    terrain_adaptation: str
    start_pool: str | None
    start_height: dict[str, Any] | None
    project_start_to_heightmap: str | None
    liquid_settings: str | None
    biomes_raw: Any
    resolved_biomes: set[str] = field(default_factory=set)
    is_underground: bool = False
    is_aquatic: bool = False
    set_id: str | None = None
    reachable_nbts: set[str] = field(default_factory=set)
    start_nbts: set[str] = field(default_factory=set)


def locate_roots() -> tuple[pathlib.Path, pathlib.Path]:
    mod_root = SCRIPT_DIR.parent
    if not (mod_root / "src" / "main" / "resources" / "data" / "latexcraft").is_dir():
        cur = pathlib.Path.cwd().resolve()
        while cur != cur.parent:
            if (cur / "src" / "main" / "resources" / "data" / "latexcraft").is_dir():
                mod_root = cur
                break
            cur = cur.parent
    repo_root = mod_root
    while repo_root != repo_root.parent:
        if (repo_root / "config" / "cristellib" / "latexcraft").is_dir():
            break
        repo_root = repo_root.parent
    return mod_root, repo_root


def read_text_no_bom(path: pathlib.Path, issues: list[Issue], owner: str, subject: str) -> str:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        issues.append(Issue("ERROR", owner, "ENCODING", subject, f"UTF-8 BOM forbidden in {path.name}"))
        return raw[3:].decode("utf-8")
    return raw.decode("utf-8")


def strip_json5_comments(raw: str) -> str:
    no_block = re.sub(r"/\*.*?\*/", "", raw, flags=re.S)
    no_line = re.sub(r"(?m)^\s*//.*$", "", no_block)
    return no_line


def infer_owner(name: str) -> str:
    n = name.lower().replace("\\", "/")
    base = n.split("/")[-1]
    for prefix in (n, base):
        if prefix.startswith("v3_str_sm") or "/v3_str_sm" in prefix:
            return "lc2-str-small-20"
        if prefix.startswith("v3_str_md") or "/v3_str_md" in prefix:
            return "lc2-str-medium-16"
        if prefix.startswith("v3_str_lg") or "/v3_str_lg" in prefix:
            return "lc2-str-large-12"
        if prefix.startswith("v3_str_col_cathedral") or "/v3_str_col_cathedral" in prefix:
            return "lc2-str-colossal-1"
        if prefix.startswith("v3_str_col_mega") or "/v3_str_col_mega" in prefix:
            return "lc2-str-colossal-2"
        if prefix.startswith("v3_str_dung") or "/v3_str_dung" in prefix:
            return "lc2-str-dungeons"
        if (
            prefix.startswith("v3_boss_arenas_1")
            or prefix.startswith("v3_boss_arena_caldera")
            or prefix.startswith("v3_boss_arena_fanatic")
            or prefix.startswith("v3_boss_arena_basilica")
        ):
            return "lc2-str-boss-1"
        if (
            prefix.startswith("v3_boss_arenas_2")
            or prefix.startswith("v3_boss_arena_abyssal")
            or prefix.startswith("v3_boss_arena_titan")
            or prefix.startswith("v3_boss_arena_foundry")
        ):
            return "lc2-str-boss-2"
        if (
            prefix.startswith("v3_boss_arenas_3")
            or prefix.startswith("v3_boss_arena_prismatic")
            or prefix.startswith("v3_boss_arena_brood")
        ):
            return "lc2-str-boss-3"
    return "legacy-v1-v2"


def infer_tier_for_set(set_id: str, member_ids: list[str]) -> str:
    sid = set_id.lower()
    if sid.startswith("v3_boss_arena") or any(m.startswith("v3_boss_arena") for m in member_ids):
        return "v3_boss_arena"
    if sid.startswith("v3_str_col") or any(m.startswith("v3_str_col") for m in member_ids):
        return "v3_colossal"
    if sid.startswith("v3_str_dung") or any(m.startswith("v3_str_dung") for m in member_ids):
        return "v3_dungeon"
    if sid.startswith("v3_str_lg") or any(m.startswith("v3_str_lg") for m in member_ids):
        return "v3_large"
    if sid.startswith("v3_str_md") or any(m.startswith("v3_str_md") for m in member_ids):
        return "v3_medium"
    if sid.startswith("v3_str_sm") or any(m.startswith("v3_str_sm") for m in member_ids):
        return "v3_small"
    if sid in LEGACY_MEGA_SETS:
        return "legacy_mega"
    if sid in LEGACY_MAJOR_SETS:
        return "legacy_major"
    return "legacy_mid"


def infer_tier_for_structure(struct_id: str) -> str:
    s = struct_id.lower()
    if s.startswith("v3_boss_arena"):
        return "v3_boss_arena"
    if s.startswith("v3_str_col"):
        return "v3_colossal"
    if s.startswith("v3_str_dung"):
        return "v3_dungeon"
    if s.startswith("v3_str_lg"):
        return "v3_large"
    if s.startswith("v3_str_md"):
        return "v3_medium"
    if s.startswith("v3_str_sm"):
        return "v3_small"
    if s.startswith("mega_"):
        return "legacy_mega"
    return "legacy_mid"


# =============================================================================
# 1. Authoritative Block ID & Blockstate Property Registry (MC 26.4 + LatexCraft)
# =============================================================================


class BlockPropertyRegistry:
    """Validates both block IDs AND every blockstate property key & value for MC 26.4 + LatexCraft."""

    def __init__(self, mod_root: pathlib.Path) -> None:
        self.mod_root = mod_root
        self.assets_dir = mod_root / "src" / "main" / "resources" / "assets" / "latexcraft"
        self.java_dir = mod_root / "src" / "main" / "java" / "com" / "latexcraft"
        self.lc_blocks: dict[str, dict[str, set[str]]] = {}
        self.lc_java_registered: set[str] = set()
        self.lc_items: set[str] = set()
        self.lc_entities: set[str] = set()
        self.mc_blocks: dict[str, dict[str, set[str]]] = {}
        self.mc_jar_used: str | None = None
        self._load_latex_items_and_entities()
        self._load_latex_blocks()
        self._load_vanilla_blocks()

    @staticmethod
    def _parse_blockstate_json(data: dict[str, Any]) -> dict[str, set[str]]:
        pmap: dict[str, set[str]] = {}
        if isinstance(data.get("variants"), dict):
            for k in data["variants"]:
                if not k:
                    continue
                for part in k.split(","):
                    if "=" in part:
                        pk, pv = part.split("=", 1)
                        pmap.setdefault(pk.strip(), set()).add(pv.strip())
        if isinstance(data.get("multipart"), list):
            def walk_when(w: Any) -> None:
                if isinstance(w, dict):
                    for wk, wv in w.items():
                        if wk in ("OR", "AND"):
                            if isinstance(wv, list):
                                for sub in wv:
                                    walk_when(sub)
                        else:
                            for v in str(wv).split("|"):
                                pmap.setdefault(str(wk).strip(), set()).add(v.strip())
            for mp in data["multipart"]:
                if isinstance(mp, dict) and "when" in mp:
                    walk_when(mp["when"])

        # Normalize implicit values omitted in multipart/variant rules
        for pk in list(pmap.keys()):
            vals = pmap[pk]
            if vals <= BOOL_VALS:
                pmap[pk] = set(BOOL_VALS)
            elif vals <= WALL_SIDE_VALS and ("low" in vals or "tall" in vals):
                pmap[pk] = set(WALL_SIDE_VALS)
        return pmap

    def _load_latex_items_and_entities(self) -> None:
        items_dir = self.assets_dir / "items"
        if items_dir.is_dir():
            for p in items_dir.glob("*.json"):
                self.lc_items.add(NS_PREFIX + p.stem)

        # Scan Java sources for entity registrations + ModIds / ModIdsV2 / V3
        ent_pat = re.compile(r'(?:ENTITIES|ENTITY_TYPES)\.register\(\s*"([a-z0-9_]+)"')
        const_ent_pat = re.compile(r'\bENTITY_IDS\b.*?Set\.of\((.*?)\)|\bENTITY_IDS\b.*?List\.of\((.*?)\)', re.S)
        str_lit_pat = re.compile(r'"([a-z0-9_]+)"')
        # Also collect from v3_fragments lang_en entity.latexcraft.<id> and entity_type tags
        for jf in self.java_dir.rglob("*.java"):
            txt = jf.read_text(encoding="utf-8", errors="replace")
            for m in ent_pat.finditer(txt):
                self.lc_entities.add(NS_PREFIX + m.group(1))
            if jf.name in ("ModIds.java", "ModIdsV2.java"):
                for m in const_ent_pat.finditer(txt):
                    grp = m.group(1) or m.group(2) or ""
                    for sm in str_lit_pat.finditer(grp):
                        self.lc_entities.add(NS_PREFIX + sm.group(1))
            # Match string constants like ENTITY_ID = "v3_..." or ID = "v3_..." in entity/boss/mob/aqua packages
            if any(seg in jf.parts for seg in ("entity", "boss", "mob", "aqua", "weapon")):
                for m in re.finditer(r'ENTITY_ID\s*=\s*"([a-z0-9_]+)"', txt):
                    self.lc_entities.add(NS_PREFIX + m.group(1))
                for m in re.finditer(r'registerEntity\w*\(\s*"([a-z0-9_]+)"', txt):
                    self.lc_entities.add(NS_PREFIX + m.group(1))

        # Supplement from lang_en / fragments entity.latexcraft.* and item.latexcraft.*
        lang_en = self.assets_dir / "lang" / "en_us.json"
        lang_dicts: list[dict[str, Any]] = []
        if lang_en.is_file():
            try:
                lang_dicts.append(json.loads(lang_en.read_text(encoding="utf-8")))
            except Exception:
                pass
        frag_dir = self.mod_root / "tools" / "v3_fragments"
        if frag_dir.is_dir():
            for fp in sorted(frag_dir.glob("*.json")):
                try:
                    fd = json.loads(fp.read_text(encoding="utf-8"))
                    if isinstance(fd.get("lang_en"), dict):
                        lang_dicts.append(fd["lang_en"])
                except Exception:
                    pass
        for ld in lang_dicts:
            for k in ld:
                if k.startswith("entity.latexcraft."):
                    eid = k[len("entity.latexcraft."):]
                    if "." not in eid:
                        self.lc_entities.add(NS_PREFIX + eid)
                elif k.startswith("item.latexcraft.") or k.startswith("block.latexcraft."):
                    iid = k.split(".", 2)[2]
                    if "." not in iid:
                        self.lc_items.add(NS_PREFIX + iid)

    def _load_latex_blocks(self) -> None:
        bs_dir = self.assets_dir / "blockstates"
        if bs_dir.is_dir():
            for p in sorted(bs_dir.glob("*.json")):
                bid = NS_PREFIX + p.stem
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    pmap = self._parse_blockstate_json(data)
                except Exception:
                    pmap = {}
                self.lc_blocks[bid] = pmap

        # Extract Java class -> properties mapping for non-visual properties (waterlogged, latex_fluid, etc.)
        class_props: dict[str, dict[str, set[str]]] = {}
        class_super: dict[str, str] = {}
        class_ifaces: dict[str, str] = {}
        cbs_re = re.compile(r"createBlockStateDefinition\s*\([^)]*\)\s*\{([^}]*)\}", re.S)
        cls_re = re.compile(
            r"class\s+([A-Za-z0-9_]+)\s*(?:extends\s+([A-Za-z0-9_]+))?\s*(?:implements\s+([^{]+))?\{"
        )

        # Known property token -> (name, values)
        prop_token_map: dict[str, tuple[str, set[str]]] = {
            "WATERLOGGED": ("waterlogged", set(BOOL_VALS)),
            "LATEX_FLUID": ("latex_fluid", set(LATEX_FLUID_VALS)),
            "FACING": ("facing", set(ALL_FACING_VALS)),
            "AXIS": ("axis", set(AXIS_VALS)),
            "LIT": ("lit", set(BOOL_VALS)),
            "ACTIVE": ("active", set(BOOL_VALS)),
            "ACTIVATED": ("activated", set(BOOL_VALS)),
            "SEALED": ("sealed", set(BOOL_VALS)),
            "PRESSURIZED": ("pressurized", set(BOOL_VALS)),
            "POWERED": ("powered", set(BOOL_VALS)),
            "OPEN": ("open", set(BOOL_VALS)),
            "HANGING": ("hanging", set(BOOL_VALS)),
            "OCCUPIED": ("occupied", set(BOOL_VALS)),
            "CONTROLLER": ("controller", set(BOOL_VALS)),
            "DRIPPING": ("dripping", set(BOOL_VALS)),
            "TEMPORARY": ("temporary", set(BOOL_VALS)),
            "TIP": ("tip", set(BOOL_VALS)),
            "USED": ("used", set(BOOL_VALS)),
            "PERSISTENT": ("persistent", set(BOOL_VALS)),
            "DISTANCE": ("distance", set(LEAVES_DIST_VALS)),
            "NORTH": ("north", set(BOOL_VALS)),
            "SOUTH": ("south", set(BOOL_VALS)),
            "EAST": ("east", set(BOOL_VALS)),
            "WEST": ("west", set(BOOL_VALS)),
            "UP": ("up", set(BOOL_VALS)),
            "DOWN": ("down", set(BOOL_VALS)),
            "PART": ("part", {"bottom", "middle", "top", "single", "head", "foot", "lower", "upper"}),
            "HALF": ("half", {"bottom", "top", "lower", "upper"}),
            "HINGE": ("hinge", set(HINGE_VALS)),
            "TYPE": ("type", set(SLAB_TYPE_VALS)),
            "SHAPE": ("shape", set(STAIR_SHAPE_VALS)),
            "MODE": ("mode", {str(i) for i in range(8)}),
            "INTERACTION_MODE": ("mode", {str(i) for i in range(8)}),
            "BREW_MODE": ("brew_mode", {str(i) for i in range(4)}),
            "RESONANCE_STEP": ("note", {str(i) for i in range(8)}),
            "NOTE": ("note", {str(i) for i in range(25)}),
            "FILL": ("fill", {str(i) for i in range(8)}),
            "POSE": ("pose", {str(i) for i in range(8)}),
            "AGE": ("age", {str(i) for i in range(16)}),
            "LIQUID": ("liquid", {"empty", "none", "black_latex", "white_latex", "goo", "liquid_goo", "molten_latex"}),
            "STAGE": ("stage", {"0", "1"}),
        }

        all_java_texts: dict[pathlib.Path, str] = {}
        for jf in self.java_dir.rglob("*.java"):
            txt = jf.read_text(encoding="utf-8", errors="replace")
            all_java_texts[jf] = txt
            for cm in cls_re.finditer(txt):
                cname = cm.group(1)
                if cm.group(2):
                    class_super[cname] = cm.group(2)
                if cm.group(3):
                    class_ifaces[cname] = cm.group(3)
            m = cbs_re.search(txt)
            if m:
                body = m.group(1)
                pm: dict[str, set[str]] = {}
                for tok, (pname, pvals) in prop_token_map.items():
                    if re.search(rf"\b{tok}\b", body):
                        pm.setdefault(pname, set()).update(pvals)
                class_props[jf.stem] = pm

        # Check all registered latexcraft blocks in Java (for cross-check against blockstates)
        for jf, txt in all_java_texts.items():
            for m in re.finditer(r'\bBLOCKS\.register(?:Block)?\(\s*"([a-z0-9_]+)"', txt):
                self.lc_java_registered.add(NS_PREFIX + m.group(1))
            for m in re.finditer(r'registerBlock\(\s*"([a-z0-9_]+)"', txt):
                self.lc_java_registered.add(NS_PREFIX + m.group(1))
            # Check Boss summon altar blocks & custom blocks even if registered via constant IDs
            for m in re.finditer(r'SUMMON_ALTAR(?:_BLOCK)?_ID\s*=\s*"([a-z0-9_]+)"', txt):
                self.lc_java_registered.add(NS_PREFIX + m.group(1))
            for m in re.finditer(r'"(v3_[a-z0-9_]+_summon_altar)"', txt):
                self.lc_java_registered.add(NS_PREFIX + m.group(1))

        # Apply standard block-family non-visual properties to all LatexCraft blocks
        for bid, pmap in self.lc_blocks.items():
            stem = bid[len(NS_PREFIX):]

            # Fluids
            if stem in (
                "liquid_latex_block",
                "black_liquid_latex_block",
                "white_liquid_latex_block",
                "liquid_goo_block",
                "molten_latex_block",
            ):
                pmap.setdefault("level", set()).update(LIQUID_LEVEL_VALS)

            # Stairs
            if stem.endswith("_stairs") or ("half" in pmap and "shape" in pmap):
                pmap.setdefault("facing", set()).update(CARDINAL_VALS)
                pmap.setdefault("half", set()).update(HALF_VALS)
                pmap.setdefault("shape", set()).update(STAIR_SHAPE_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)

            # Slabs
            if stem.endswith("_slab") or (set(pmap.get("type", ())) >= {"bottom", "top"}):
                pmap.setdefault("type", set()).update(SLAB_TYPE_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)

            # Walls (not full cube *_wall)
            if (stem.endswith("_wall") and stem not in ("reinforced_prison_wall", "padded_cell_wall")) or (
                "north" in pmap and ("low" in pmap["north"] or "tall" in pmap["north"])
            ):
                for d in ("north", "south", "east", "west"):
                    pmap.setdefault(d, set()).update(WALL_SIDE_VALS)
                pmap.setdefault("up", set()).update(BOOL_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)

            # Doors
            if stem.endswith("_door") and not stem.endswith("_trapdoor"):
                pmap.setdefault("facing", set()).update(CARDINAL_VALS)
                pmap.setdefault("half", set()).update(DOUBLE_HALF_VALS)
                pmap.setdefault("hinge", set()).update(HINGE_VALS)
                pmap.setdefault("open", set()).update(BOOL_VALS)
                pmap.setdefault("powered", set()).update(BOOL_VALS)

            # Trapdoors
            if stem.endswith("_trapdoor"):
                pmap.setdefault("facing", set()).update(CARDINAL_VALS)
                pmap.setdefault("half", set()).update(HALF_VALS)
                pmap.setdefault("open", set()).update(BOOL_VALS)
                pmap.setdefault("powered", set()).update(BOOL_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)

            # Fences, bars, railings, panes, cages, pipes
            if (
                stem.endswith("_fence")
                or stem.endswith("_bars")
                or stem.endswith("_pane")
                or stem.endswith("_railing")
                or stem == "rubber_cage"
            ):
                for d in ("north", "south", "east", "west"):
                    pmap.setdefault(d, set()).update(BOOL_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            if stem.endswith("_fence_gate"):
                pmap.setdefault("facing", set()).update(CARDINAL_VALS)
                pmap.setdefault("in_wall", set()).update(BOOL_VALS)
                pmap.setdefault("open", set()).update(BOOL_VALS)
                pmap.setdefault("powered", set()).update(BOOL_VALS)

            # Leaves
            if stem.endswith("_leaves"):
                pmap.setdefault("distance", set()).update(LEAVES_DIST_VALS)
                pmap.setdefault("persistent", set()).update(BOOL_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)

            # Saplings
            if stem.endswith("_sapling"):
                pmap.setdefault("stage", set()).update({"0", "1"})

            # V3 Pressurized pipes
            if stem.startswith("v3_decor_pressurized_pipe") or stem.startswith("v3_decor_pipe_"):
                for d in ("north", "south", "east", "west", "up", "down"):
                    pmap.setdefault(d, set()).update(BOOL_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
                pmap.setdefault("pressurized", set()).update(BOOL_VALS)

            # V3 Decor props (DecorPropV3Block & AquaticDecorPropV3Block)
            if stem.startswith("v3_decor_") and not stem.endswith("_door"):
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
                if stem in (
                    "v3_decor_jelly_lantern",
                    "v3_decor_abyssal_sonar_buoy",
                    "v3_decor_sunken_anchor_pillar",
                    "v3_decor_tide_brazier",
                ):
                    pmap.setdefault("latex_fluid", set()).update(LATEX_FLUID_VALS)
                if "facing" in pmap:
                    pmap.setdefault("mode", set()).update({"0", "1", "2"})

            # V3 Flora, Tree vines/roots & Geology clusters/stalactites/spires (LatexFluidLoggable)
            if (
                stem.startswith("v3_flora_")
                or stem.startswith("v3_tree_vine_")
                or stem.startswith("v3_tree_mangrove_roots_")
                or stem in ("banyan_rubber_aerial_root", "weeping_white_latex_vine", "tendril_mangrove_roots")
                or (stem.startswith("v3_geo_gem_") and not stem.endswith("_budding_core"))
                or stem.startswith("v3_geo_spire_")
            ):
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
                pmap.setdefault("latex_fluid", set()).update(LATEX_FLUID_VALS)

            # V3 Boss Summon Altars (extract live from Java class if present!)
            if stem.endswith("_summon_altar"):
                pmap.setdefault("facing", set()).update(CARDINAL_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
                # Inspect boss Java classes to add exact altar-specific properties (latex_fluid / activated)
                for jf, txt in all_java_texts.items():
                    if stem in txt or (stem.replace("v3_", "").split("_")[0] in jf.stem.lower() and "Altar" in jf.stem):
                        m = cbs_re.search(txt)
                        if m:
                            body = m.group(1)
                            for tok, (pname, pvals) in prop_token_map.items():
                                if re.search(rf"\b{tok}\b", body):
                                    pmap.setdefault(pname, set()).update(pvals)

            # V1/V2 known custom non-visual properties (waterlogged / latex_fluid / mode / note / brew_mode / tank)
            if stem in ("latex_tank_small", "latex_tank_medium", "latex_tank_large", "latex_tank_giant"):
                pmap.setdefault("facing", set()).update(CARDINAL_VALS)
                pmap.setdefault("part", set()).update({"bottom", "middle", "top", "single"})
                pmap.setdefault("liquid", set()).update({"empty", "black_latex", "white_latex", "goo"})
                pmap.setdefault("controller", set()).update(BOOL_VALS)
            if stem == "velvet_alchemy_cauldron":
                pmap.setdefault("brew_mode", set()).update({"0", "1", "2", "3"})
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            if stem in ("crystal_resonance_bell", "abyssal_tentacle_fountain"):
                pmap.setdefault("note", set()).update({"0", "1", "2", "3", "4"})
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            if stem == "gilded_bookshelf_archive":
                pmap.setdefault("mode", set()).update({"0", "1", "2", "3", "4"})
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            if stem == "volcanic_obsidian_vent_cap":
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
                pmap.setdefault("latex_fluid", set()).update(LATEX_FLUID_VALS)
            if "facing" in pmap or "hanging" in pmap or "part" in pmap or "latex_fluid" in pmap:
                # Most LatexCraft v2/v3 decorative/flora blocks implement SimpleWaterloggedBlock
                # Verify against known non-waterlogged machines/doors/beds/tanks before allowing waterlogged
                if not (
                    stem.endswith("_door")
                    or stem.endswith("_vacbed")
                    or stem.endswith("_cross")
                    or stem.startswith("latex_tank_")
                    or stem in ("latex_tap", "latex_valve_wheel", "latex_shower", "latex_specimen_jar", "containment_monitor_terminal")
                ):
                    pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            if any(
                kw in stem
                for kw in (
                    "anemone", "coral", "kelp", "sea_fan", "tube_worm", "reed_stalk",
                    "lily_pad", "pebbles", "shell_cluster", "vent_chimney", "stalactite",
                    "stalagmite", "geode_bud", "crystal_cluster", "crystal_step_stone",
                    "bonsai_pot", "lotus_lantern", "tall_fern", "mushroom", "fungus",
                    "orchid", "brazier", "lantern", "chandelier", "candelabra", "sconce",
                    "globe", "plinth", "pedestal", "urn", "statue", "banner", "organ",
                    "throne", "sofa", "ottoman", "canopy_bed", "curtain", "drape",
                    "carpet", "hearth", "prism_lamp", "holo_projector", "fountain",
                    "desk", "monitor", "display_case", "specimen_tube", "pressure_gauge",
                    "containment_sign", "window_frame", "arch_trim", "stained_glass_window",
                    "balustrade", "stake", "obelisk", "waystone", "beacon", "anvil",
                    "cell_light_strip", "catwalk", "grate", "sapling_cluster", "tether_post",
                )
            ):
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)

    def _find_mc_client_jar(self) -> pathlib.Path | None:
        candidates = [
            pathlib.Path.home() / ".gradle" / "caches" / "neoformruntime" / "artifacts" / "minecraft_26.4_client.jar",
            pathlib.Path.home() / ".gradle" / "caches" / "neoformruntime" / "artifacts" / "minecraft_26.4.1_client.jar",
        ]
        for c in candidates:
            if c.is_file():
                return c
        pattern = str(pathlib.Path.home() / ".gradle" / "caches" / "**" / "minecraft_26.4*_client.jar")
        matches = sorted(glob.glob(pattern, recursive=True))
        return pathlib.Path(matches[0]) if matches else None

    def _load_vanilla_blocks(self) -> None:
        jar = self._find_mc_client_jar()
        if jar is not None:
            self.mc_jar_used = str(jar)
            with zipfile.ZipFile(jar) as zf:
                for n in zf.namelist():
                    if n.startswith("assets/minecraft/blockstates/") and n.endswith(".json"):
                        bid = "minecraft:" + n[len("assets/minecraft/blockstates/"):-5]
                        try:
                            data = json.loads(zf.read(n))
                            pmap = self._parse_blockstate_json(data)
                        except Exception:
                            pmap = {}
                        self.mc_blocks[bid] = pmap

        # Augment all vanilla blocks with exact MC 26.4 non-visual blockstate properties
        for bid, pmap in self.mc_blocks.items():
            stem = bid[len("minecraft:"):]
            if stem in ("water", "lava"):
                pmap.setdefault("level", set()).update(LIQUID_LEVEL_VALS)
            if stem in ("chest", "trapped_chest"):
                pmap.setdefault("facing", set()).update(CARDINAL_VALS)
                pmap.setdefault("type", set()).update({"single", "left", "right"})
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            elif stem == "ender_chest":
                pmap.setdefault("facing", set()).update(CARDINAL_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            elif stem == "shulker_box" or stem.endswith("_shulker_box"):
                pmap.setdefault("facing", set()).update(ALL_FACING_VALS)
            elif stem == "barrel":
                pmap.setdefault("facing", set()).update(ALL_FACING_VALS)
                pmap.setdefault("open", set()).update(BOOL_VALS)
            elif stem == "bell":
                pmap.setdefault("powered", set()).update(BOOL_VALS)
            elif stem == "lectern":
                pmap.setdefault("has_book", set()).update(BOOL_VALS)
                pmap.setdefault("powered", set()).update(BOOL_VALS)
            elif stem == "jigsaw":
                pmap.setdefault("orientation", set()).update(JIGSAW_ORIENTATION_VALS)
            elif stem.endswith("_banner") and not stem.endswith("_wall_banner"):
                pmap.setdefault("rotation", set()).update(ROTATION_16_VALS)
            elif stem.endswith("_wall_banner"):
                pmap.setdefault("facing", set()).update(CARDINAL_VALS)
            elif stem.endswith("_sign") and not stem.endswith("_wall_sign") and not stem.endswith("_hanging_sign"):
                pmap.setdefault("rotation", set()).update(ROTATION_16_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            elif stem.endswith("_wall_sign"):
                pmap.setdefault("facing", set()).update(CARDINAL_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            elif stem.endswith("_wall_hanging_sign"):
                pmap.setdefault("facing", set()).update(CARDINAL_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            elif stem.endswith("_hanging_sign"):
                pmap.setdefault("attached", set()).update(BOOL_VALS)
                pmap.setdefault("rotation", set()).update(ROTATION_16_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            elif stem.endswith("_head") or stem.endswith("_skull"):
                if "_wall_" in stem:
                    pmap.setdefault("facing", set()).update(CARDINAL_VALS)
                else:
                    pmap.setdefault("rotation", set()).update(ROTATION_16_VALS)
                pmap.setdefault("powered", set()).update(BOOL_VALS)
            elif stem.endswith("_bed"):
                pmap.setdefault("facing", set()).update(CARDINAL_VALS)
                pmap.setdefault("occupied", set()).update(BOOL_VALS)
                pmap.setdefault("part", set()).update({"head", "foot"})
            elif stem == "decorated_pot":
                pmap.setdefault("cracked", set()).update(BOOL_VALS)
                pmap.setdefault("facing", set()).update(CARDINAL_VALS)
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            elif stem == "conduit":
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            elif stem == "heavy_core":
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
            elif stem == "kelp":
                pmap.setdefault("age", set()).update({str(i) for i in range(26)})
            elif stem in ("bubble_column",):
                pmap.setdefault("drag", set()).update(BOOL_VALS)
            elif stem == "sculk_sensor" or stem == "calibrated_sculk_sensor":
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
                pmap.setdefault("power", set()).update({str(i) for i in range(16)})
            elif stem == "sculk_shrieker":
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)
                pmap.setdefault("can_summon", set()).update(BOOL_VALS)
                pmap.setdefault("shrieking", set()).update(BOOL_VALS)

            # Broad vanilla waterlogged families
            if (
                stem.endswith("_stairs")
                or stem.endswith("_slab")
                or (stem.endswith("_wall") and not stem.endswith("_wall_torch") and not stem.endswith("_wall_sign") and not stem.endswith("_wall_banner"))
                or stem.endswith("_fence")
                or stem.endswith("_pane")
                or stem.endswith("_bars")
                or stem.endswith("_trapdoor")
                or stem.endswith("_leaves")
                or stem.endswith("_lantern")
                or stem in ("lantern", "soul_lantern")
                or stem.endswith("_chain")
                or stem.endswith("_grate")
                or stem.endswith("_candle")
                or stem == "candle"
                or stem.endswith("_coral")
                or stem.endswith("_coral_fan")
                or stem.endswith("_coral_wall_fan")
                or stem.endswith("_rail")
                or stem == "rail"
                or stem in (
                    "ladder", "lightning_rod", "scaffolding", "sea_pickle",
                    "big_dripleaf", "big_dripleaf_stem", "small_dripleaf",
                    "glow_lichen", "hanging_roots", "mangrove_roots",
                    "pointed_dripstone", "amethyst_cluster",
                    "large_amethyst_bud", "medium_amethyst_bud", "small_amethyst_bud",
                    "campfire", "soul_campfire", "light", "barrier", "cobweb",
                )
            ):
                pmap.setdefault("waterlogged", set()).update(BOOL_VALS)

            if stem.endswith("_leaves"):
                pmap.setdefault("distance", set()).update(LEAVES_DIST_VALS)
                pmap.setdefault("persistent", set()).update(BOOL_VALS)
            if stem.endswith("_door") and not stem.endswith("_trapdoor"):
                pmap.setdefault("powered", set()).update(BOOL_VALS)
            if stem.endswith("_trapdoor"):
                pmap.setdefault("powered", set()).update(BOOL_VALS)
            if stem.endswith("_fence_gate"):
                pmap.setdefault("powered", set()).update(BOOL_VALS)
            if stem == "lightning_rod":
                pmap.setdefault("powered", set()).update(BOOL_VALS)
            if stem in ("campfire", "soul_campfire"):
                pmap.setdefault("signal_fire", set()).update(BOOL_VALS)
            if stem == "light":
                pmap.setdefault("level", set()).update(LIQUID_LEVEL_VALS)
            if stem == "spawner":
                pass
            if stem == "trial_spawner":
                pmap.setdefault("ominous", set()).update(BOOL_VALS)
            if stem == "vault":
                pmap.setdefault("ominous", set()).update(BOOL_VALS)
            if stem.endswith("_wall") and "north" in pmap and ("low" in pmap["north"] or "tall" in pmap["north"]):
                for d in ("north", "south", "east", "west"):
                    pmap.setdefault(d, set()).update(WALL_SIDE_VALS)
                pmap.setdefault("up", set()).update(BOOL_VALS)

    def validate_block_state(self, block_id: str, props: dict[str, str]) -> list[str]:
        errs: list[str] = []
        if block_id == "minecraft:chain":
            return ["legacy 'minecraft:chain' forbidden in MC 26.4 (use 'minecraft:iron_chain')"]
        if block_id in FORBIDDEN_BOSS_TREE_BLOCKS:
            return [f"forbidden boss-exclusive tree block '{block_id}'"]
        if block_id in FORBIDDEN_MULTI_COLUMN_TANKS:
            return [f"multi-column tank '{block_id}' breaks Jigsaw rotation (use latex_tank_small)"]

        if block_id.startswith(NS_PREFIX):
            if block_id not in self.lc_blocks:
                return [f"unknown LatexCraft block ID '{block_id}' (no blockstates JSON)"]
            allowed_map = self.lc_blocks[block_id]
        elif block_id.startswith("minecraft:"):
            if not re.match(r"^minecraft:[a-z0-9_]+$", block_id):
                return [f"malformed vanilla block ID '{block_id}'"]
            if self.mc_blocks:
                if block_id not in self.mc_blocks:
                    return [f"unknown MC 26.4 vanilla block ID '{block_id}'"]
                allowed_map = self.mc_blocks[block_id]
            else:
                return []
        else:
            return [f"unexpected block namespace '{block_id}'"]

        for pk, pv in props.items():
            if pk not in allowed_map:
                valid_keys = sorted(allowed_map.keys())
                errs.append(f"{block_id}: invalid blockstate property '{pk}={pv}' (valid properties: {valid_keys})")
            elif pv not in allowed_map[pk]:
                valid_vals = sorted(allowed_map[pk])
                errs.append(f"{block_id}: invalid value '{pv}' for property '{pk}' (valid: {valid_vals})")
        return errs


# =============================================================================
# 2. Exact Minecraft RandomSpreadStructurePlacement 200x200 Chunk Simulator
# =============================================================================


class LegacyRandomSource:
    """Exact port of net.minecraft.world.level.levelgen.LegacyRandomSource (Java 48-bit LCG)."""

    __slots__ = ("seed",)
    MULTIPLIER = 25214903917
    INCREMENT = 11
    MASK = (1 << 48) - 1

    def __init__(self, seed: int) -> None:
        self.seed = (seed ^ self.MULTIPLIER) & self.MASK

    def next_bits(self, bits: int) -> int:
        self.seed = (self.seed * self.MULTIPLIER + self.INCREMENT) & self.MASK
        return self.seed >> (48 - bits)

    def next_int(self, bound: int) -> int:
        if bound <= 0:
            raise ValueError("bound must be positive")
        if (bound & -bound) == bound:
            return (bound * self.next_bits(31)) >> 31
        while True:
            bits = self.next_bits(31)
            val = bits % bound
            if bits - val + (bound - 1) >= 0:
                return val


def mc_random_spread_chunk(
    world_seed: int,
    region_x: int,
    region_z: int,
    spacing: int,
    separation: int,
    salt: int,
    spread_type: str = "linear",
) -> tuple[int, int]:
    """Exact MC RandomSpreadStructurePlacement.getPotentialStructureChunk."""
    # WorldgenRandom.setLargeFeatureWithSalt
    lcg_seed = (
        region_x * 341873128712
        + region_z * 132897987541
        + world_seed
        + salt
    ) & ((1 << 64) - 1)
    rng = LegacyRandomSource(lcg_seed)
    bound = max(1, spacing - separation)
    if spread_type == "triangular":
        ox = (rng.next_int(bound) + rng.next_int(bound)) // 2
        oz = (rng.next_int(bound) + rng.next_int(bound)) // 2
    else:
        ox = rng.next_int(bound)
        oz = rng.next_int(bound)
    return region_x * spacing + ox, region_z * spacing + oz


def compute_biome_area_fractions(data_root: pathlib.Path) -> tuple[dict[str, float], dict[str, float]]:
    """Compute surface & cavern area fractions for all 62 biomes from dimension/latex_dimension.json."""
    dim_path = data_root / "dimension" / "latex_dimension.json"
    if not dim_path.is_file():
        return {}, {}
    dim = json.loads(dim_path.read_text(encoding="utf-8"))
    biomes = dim["generator"]["biome_source"]["biomes"]

    def parse_r(el: Any) -> tuple[float, float]:
        if isinstance(el, list):
            return float(el[0]), float(el[1])
        v = float(el)
        return v, v

    boxes = []
    for entry in biomes:
        p = entry["parameters"]
        boxes.append((
            entry["biome"],
            parse_r(p["continentalness"]),
            parse_r(p["erosion"]),
            parse_r(p["temperature"]),
            parse_r(p["humidity"]),
            parse_r(p["weirdness"]),
            parse_r(p["depth"]),
            float(p.get("offset", 0.0)),
        ))

    def adist(v: float, r: tuple[float, float]) -> float:
        if v < r[0]:
            return r[0] - v
        if v > r[1]:
            return v - r[1]
        return 0.0

    def sample_layer(depth_vals: list[float], n_samples: int = 12000, seed: int = 0x57A71571) -> dict[str, float]:
        rng = random.Random(seed)
        counts: collections.Counter[str] = collections.Counter()
        for i in range(n_samples):
            c = max(-1.0, min(1.0, rng.gauss(0.0, 0.45)))
            e = max(-1.0, min(1.0, rng.gauss(0.0, 0.45)))
            t = max(-1.0, min(1.0, rng.gauss(0.0, 0.45)))
            h = max(-1.0, min(1.0, rng.gauss(0.0, 0.45)))
            w = max(-1.0, min(1.0, rng.gauss(0.0, 0.45)))
            d = depth_vals[i % len(depth_vals)]
            best_id = ""
            best_sq = 1e30
            for bid, rc, re_, rt, rh, rw, rd, off in boxes:
                dc = adist(c, rc)
                de = adist(e, re_)
                dt = adist(t, rt)
                dh = adist(h, rh)
                dw = adist(w, rw)
                dd = adist(d, rd)
                sq = dc * dc + de * de + dt * dt + dh * dh + dw * dw + dd * dd + off * off
                if sq < best_sq:
                    best_sq = sq
                    best_id = bid
                    if sq == 0.0:
                        break
            counts[best_id] += 1
        return {k: v / n_samples for k, v in counts.items()}

    surf_fracs = sample_layer([0.0], n_samples=10000, seed=0xA11CE)
    cave_fracs = sample_layer([0.45, 0.85], n_samples=8000, seed=0xCA7E5)
    return surf_fracs, cave_fracs


def simulate_200x200_distribution(
    sets_data: dict[str, dict[str, Any]],
    structures: dict[str, StructureMeta],
    surf_fracs: dict[str, float],
    cave_fracs: dict[str, float],
    seeds: tuple[int, ...] = (1337001, 42424242, 987654321),
    grid_size: int = 200,
) -> dict[str, Any]:
    """
    Simulate exact Minecraft RandomSpreadStructurePlacement across a 200x200 chunk world
    (40,000 chunks = 3,200 x 3,200 blocks), honoring exclusion_zone rules and computing:
      - raw placement candidates per set & per tier
      - biome-weighted expected in-world spawns per set & per tier
      - nearest-neighbor inter-structure distance (chunks & blocks)
      - exact chunk collision rates (surface vs surface, boss vs boss, colossal vs colossal)
      - sliding 16x16 chunk window peak expected density (overcrowding detector)
    """
    half = grid_size // 2
    min_c, max_c = -half, half - 1

    # Precompute each set's biome-match probability (weighted average across member structures)
    set_biome_prob: dict[str, float] = {}
    set_is_underground: dict[str, bool] = {}
    set_tier: dict[str, str] = {}
    for set_id, sdata in sets_data.items():
        members = [e["structure"].split(":", 1)[1] for e in sdata["structures"]]
        weights = [int(e.get("weight", 1)) for e in sdata["structures"]]
        tot_w = max(1, sum(weights))
        set_tier[set_id] = infer_tier_for_set(set_id, members)
        ug_votes = sum(w for m, w in zip(members, weights) if m in structures and structures[m].is_underground)
        is_ug = ug_votes * 2 >= tot_w
        set_is_underground[set_id] = is_ug

        # Compute effective biome match probability for this set
        eff_p = 0.0
        for m, w in zip(members, weights):
            sm = structures.get(m)
            if sm is None:
                continue
            fracs = cave_fracs if sm.is_underground else surf_fracs
            if not fracs:
                p_m = 0.25
            else:
                p_m = min(1.0, sum(fracs.get(b, 0.0) for b in sm.resolved_biomes))
            eff_p += (w / tot_w) * p_m
        set_biome_prob[set_id] = eff_p

    tier_raw_totals: collections.defaultdict[str, list[int]] = collections.defaultdict(list)
    tier_eff_totals: collections.defaultdict[str, list[float]] = collections.defaultdict(list)
    tier_min_nn: collections.defaultdict[str, list[float]] = collections.defaultdict(list)
    tier_mean_nn: collections.defaultdict[str, list[float]] = collections.defaultdict(list)
    boss_min_sep_chunks: list[float] = []
    colossal_min_sep_chunks: list[float] = []
    peak_16x16_eff_surface: list[float] = []
    peak_16x16_eff_v3_surface: list[float] = []
    surface_same_chunk_collisions: list[int] = []
    v3_surface_same_chunk_collisions: list[int] = []

    for world_seed in seeds:
        # 1. Generate raw candidates per set
        raw_by_set: dict[str, list[tuple[int, int]]] = {}
        for set_id, sdata in sets_data.items():
            pl = sdata["placement"]
            spacing = int(pl["spacing"])
            separation = int(pl["separation"])
            salt = int(pl["salt"])
            spread = str(pl.get("spread_type", "linear"))
            rmin_x = math.floor(min_c / spacing) - 1
            rmax_x = math.floor(max_c / spacing) + 1
            rmin_z = math.floor(min_c / spacing) - 1
            rmax_z = math.floor(max_c / spacing) + 1
            pts: list[tuple[int, int]] = []
            for rx in range(rmin_x, rmax_x + 1):
                for rz in range(rmin_z, rmax_z + 1):
                    cx, cz = mc_random_spread_chunk(world_seed, rx, rz, spacing, separation, salt, spread)
                    if min_c <= cx <= max_c and min_c <= cz <= max_c:
                        pts.append((cx, cz))
            raw_by_set[set_id] = pts

        # 2. Apply exclusion_zone filtering
        filtered_by_set: dict[str, list[tuple[int, int]]] = {}
        for set_id, sdata in sets_data.items():
            pl = sdata["placement"]
            pts = raw_by_set[set_id]
            ez = pl.get("exclusion_zone")
            if isinstance(ez, dict) and isinstance(ez.get("other_set"), str):
                other_id = ez["other_set"].split(":", 1)[-1]
                rad = int(ez.get("chunk_count", 0))
                other_pts = raw_by_set.get(other_id, [])
                if other_pts and rad > 0:
                    kept = []
                    for cx, cz in pts:
                        blocked = False
                        for ox, oz in other_pts:
                            if abs(cx - ox) <= rad and abs(cz - oz) <= rad:
                                blocked = True
                                break
                        if not blocked:
                            kept.append((cx, cz))
                    pts = kept
            filtered_by_set[set_id] = pts

        # 3. Aggregate per tier & compute nearest-neighbor + overcrowding windows
        tier_pts: collections.defaultdict[str, list[tuple[int, int, float]]] = collections.defaultdict(list)
        all_surf_pts: list[tuple[int, int, float, str]] = []
        v3_surf_pts: list[tuple[int, int, float, str]] = []

        for set_id, pts in filtered_by_set.items():
            tier = set_tier[set_id]
            prob = set_biome_prob[set_id]
            for cx, cz in pts:
                tier_pts[tier].append((cx, cz, prob))
                if not set_is_underground[set_id]:
                    all_surf_pts.append((cx, cz, prob, set_id))
                    if TIER_RULES[tier]["wave"] == 2:
                        v3_surf_pts.append((cx, cz, prob, set_id))

        for tier in TIER_RULES:
            pts_w = tier_pts.get(tier, [])
            tier_raw_totals[tier].append(len(pts_w))
            tier_eff_totals[tier].append(sum(p[2] for p in pts_w))
            if len(pts_w) >= 2:
                nns = []
                for i in range(len(pts_w)):
                    xi, zi, _ = pts_w[i]
                    best = 1e9
                    for j in range(len(pts_w)):
                        if i == j:
                            continue
                        d = math.hypot(xi - pts_w[j][0], zi - pts_w[j][1])
                        if d < best:
                            best = d
                    nns.append(best)
                tier_min_nn[tier].append(min(nns))
                tier_mean_nn[tier].append(sum(nns) / len(nns))

        # Boss arena & Colossal cross-set minimum distance (within their own tier)
        for bucket, target in (
            (tier_pts.get("v3_boss_arena", []), boss_min_sep_chunks),
            (tier_pts.get("v3_colossal", []), colossal_min_sep_chunks),
        ):
            if len(bucket) >= 2:
                best = 1e9
                for i in range(len(bucket)):
                    for j in range(i + 1, len(bucket)):
                        d = math.hypot(bucket[i][0] - bucket[j][0], bucket[i][1] - bucket[j][1])
                        if d < best:
                            best = d
                target.append(best)

        # Same-chunk collisions (expected biome-compatible overlap count)
        def count_chunk_overlaps(pts_list: list[tuple[int, int, float, str]]) -> int:
            by_chunk: collections.defaultdict[tuple[int, int], list[str]] = collections.defaultdict(list)
            for cx, cz, prob, sid in pts_list:
                if prob > 0.0:
                    by_chunk[(cx, cz)].append(sid)
            return sum(1 for v in by_chunk.values() if len(v) > 1)

        surface_same_chunk_collisions.append(count_chunk_overlaps(all_surf_pts))
        v3_surface_same_chunk_collisions.append(count_chunk_overlaps(v3_surf_pts))

        # Sliding 16x16 chunk window peak expected biome-weighted density (using 2D prefix sums!)
        def peak_window_density(pts_list: list[tuple[int, int, float, str]], win: int = 16) -> float:
            grid = [[0.0] * (grid_size + 1) for _ in range(grid_size + 1)]
            for cx, cz, prob, _ in pts_list:
                grid[cx - min_c + 1][cz - min_c + 1] += prob
            # Prefix sum
            for x in range(1, grid_size + 1):
                row = grid[x]
                prev = grid[x - 1]
                s = 0.0
                for z in range(1, grid_size + 1):
                    s += row[z]
                    row[z] = prev[z] + s
            best = 0.0
            for x in range(win, grid_size + 1):
                rx = grid[x]
                rx0 = grid[x - win]
                for z in range(win, grid_size + 1):
                    val = rx[z] - rx0[z] - rx[z - win] + rx0[z - win]
                    if val > best:
                        best = val
            return best

        peak_16x16_eff_surface.append(peak_window_density(all_surf_pts, 16))
        peak_16x16_eff_v3_surface.append(peak_window_density(v3_surf_pts, 16))

    tier_summary: dict[str, dict[str, Any]] = {}
    for tier, rule in TIER_RULES.items():
        raws = tier_raw_totals.get(tier, [0])
        effs = tier_eff_totals.get(tier, [0.0])
        mean_raw = sum(raws) / len(raws)
        mean_eff = sum(effs) / len(effs)
        eff_spacing_chunks = math.sqrt((grid_size * grid_size) / mean_eff) if mean_eff > 0.01 else float("inf")
        tier_summary[tier] = {
            "label": rule["label"],
            "wave": rule["wave"],
            "mean_raw_candidates_200x200": round(mean_raw, 2),
            "mean_biome_weighted_spawns_200x200": round(mean_eff, 2),
            "effective_avg_spacing_chunks": round(eff_spacing_chunks, 2) if math.isfinite(eff_spacing_chunks) else None,
            "effective_avg_spacing_blocks": round(eff_spacing_chunks * 16.0, 0) if math.isfinite(eff_spacing_chunks) else None,
            "mean_raw_nn_chunks": round(sum(tier_mean_nn[tier]) / len(tier_mean_nn[tier]), 2) if tier_mean_nn[tier] else None,
            "min_raw_nn_chunks": round(min(tier_min_nn[tier]), 2) if tier_min_nn[tier] else None,
        }

    total_v3_eff = sum(v["mean_biome_weighted_spawns_200x200"] for v in tier_summary.values() if v["wave"] == 2)
    total_all_eff = sum(v["mean_biome_weighted_spawns_200x200"] for v in tier_summary.values())

    return {
        "grid_chunks": f"{grid_size}x{grid_size}",
        "grid_blocks": f"{grid_size * 16}x{grid_size * 16}",
        "seeds_tested": list(seeds),
        "tiers": tier_summary,
        "total_v3_biome_weighted_200x200": round(total_v3_eff, 2),
        "total_all_biome_weighted_200x200": round(total_all_eff, 2),
        "peak_16x16_chunk_window_eff_all_surface": round(max(peak_16x16_eff_surface), 2) if peak_16x16_eff_surface else 0.0,
        "peak_16x16_chunk_window_eff_v3_surface": round(max(peak_16x16_eff_v3_surface), 2) if peak_16x16_eff_v3_surface else 0.0,
        "avg_surface_same_chunk_raw_overlaps": round(sum(surface_same_chunk_collisions) / len(surface_same_chunk_collisions), 2),
        "avg_v3_surface_same_chunk_raw_overlaps": round(sum(v3_surface_same_chunk_collisions) / len(v3_surface_same_chunk_collisions), 2),
        "boss_arena_min_raw_sep_chunks": round(min(boss_min_sep_chunks), 2) if boss_min_sep_chunks else None,
        "colossal_min_raw_sep_chunks": round(min(colossal_min_sep_chunks), 2) if colossal_min_sep_chunks else None,
    }


# =============================================================================
# 3. NBT Structural, Skirt, Underground Enclosure, Loot, Spawner & Jigsaw Audit
# =============================================================================


def load_fragment_biome_tags(mod_root: pathlib.Path) -> dict[str, list[str]]:
    """Collect pre-merge biome tags from tools/v3_fragments/*.json (tags & structure_biome_tags)."""
    out: dict[str, list[str]] = collections.defaultdict(list)
    frag_dir = mod_root / "tools" / "v3_fragments"
    if not frag_dir.is_dir():
        return out
    for fp in sorted(frag_dir.glob("*.json")):
        if fp.name.startswith("_") or fp.name.startswith("."):
            continue
        try:
            fd = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        tags_map = fd.get("tags")
        if isinstance(tags_map, dict):
            for tk, tv in tags_map.items():
                if tk.startswith("latexcraft:worldgen/biome/") and isinstance(tv, list):
                    rel = tk[len("latexcraft:worldgen/biome/"):]
                    for v in tv:
                        out[f"#latexcraft:{rel}"].append(v["id"] if isinstance(v, dict) else str(v))
        sbt = fd.get("structure_biome_tags")
        if isinstance(sbt, dict):
            for tk, tv in sbt.items():
                if not isinstance(tv, list):
                    continue
                if tk.startswith("#latexcraft:"):
                    key = tk
                elif tk.startswith("latexcraft:worldgen/biome/"):
                    key = "#latexcraft:" + tk[len("latexcraft:worldgen/biome/"):]
                elif tk.startswith("has_structure/"):
                    key = "#latexcraft:" + tk
                else:
                    key = "#latexcraft:has_structure/" + tk
                for v in tv:
                    out[key].append(v["id"] if isinstance(v, dict) else str(v))
    return out


def resolve_biome_tag(
    ref: str,
    data_root: pathlib.Path,
    valid_biomes: set[str],
    issues: list[Issue],
    owner: str,
    ctx: str,
    visited: set[str] | None = None,
    frag_biome_tags: dict[str, list[str]] | None = None,
) -> set[str]:
    if visited is None:
        visited = set()
    if ref.startswith("#latexcraft:"):
        if ref in visited:
            return set()
        visited.add(ref)
        rel = ref[len("#latexcraft:"):] + ".json"
        tag_path = data_root / "tags" / "worldgen" / "biome" / rel
        raw_vals: list[Any] = []
        if tag_path.is_file():
            try:
                obj = json.loads(read_text_no_bom(tag_path, issues, owner, f"biome_tag:{ref}"))
                raw_vals.extend(obj.get("values", []))
            except Exception as exc:
                issues.append(Issue("ERROR", owner, "BIOME_TAG", ctx, f"Invalid JSON in {tag_path}: {exc}"))
                return set()
        if frag_biome_tags and ref in frag_biome_tags:
            raw_vals.extend(frag_biome_tags[ref])
        if not raw_vals:
            issues.append(Issue("ERROR", owner, "BIOME_TAG", ctx, f"References missing biome tag {ref} ({tag_path.name})"))
            return set()
        out: set[str] = set()
        for val in raw_vals:
            entry_id = val["id"] if isinstance(val, dict) else str(val)
            out |= resolve_biome_tag(entry_id, data_root, valid_biomes, issues, owner, f"{ctx}->{ref}", visited, frag_biome_tags)
        if not out:
            issues.append(Issue("ERROR", owner, "BIOME_TAG", ctx, f"Biome tag {ref} resolves to 0 biomes"))
        return out
    if ref.startswith("#minecraft:"):
        return {ref}
    if ref not in valid_biomes:
        issues.append(Issue("ERROR", owner, "BIOME", ctx, f"Unknown biome '{ref}'"))
        return set()
    return {ref}


def audit_nbt_template(
    rel_id: str,
    nbt_path: pathlib.Path,
    registry: BlockPropertyRegistry,
    data_root: pathlib.Path,
    all_pools: set[str],
    owner: str,
    is_wave2: bool,
    is_start_piece: bool,
    is_underground: bool,
    is_aquatic: bool,
    issues: list[Issue],
    verified_loot_tables: set[str],
) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "id": rel_id,
        "owner": owner,
        "size": [0, 0, 0],
        "palette_size": 0,
        "block_count": 0,
        "blocks_seen": set(),
        "loot_tables": set(),
        "spawner_entities": set(),
        "jigsaw_pools": set(),
        "y0_solid": 0,
        "skirt_depth": 0,
        "enclosed_floor_pct": None,
        "enclosed_roof_pct": None,
    }
    raw = nbt_path.read_bytes()
    if len(raw) < 18 or raw[:2] != b"\x1f\x8b":
        issues.append(Issue("ERROR", owner, "NBT_FORMAT", rel_id, "Not a valid GZIP NBT file"))
        return meta

    try:
        nbt_file = nbt_io.load_nbt(nbt_path)
        struct = nbt_io.StructureNbt(nbt_file, path=nbt_path)
    except Exception as exc:
        issues.append(Issue("ERROR", owner, "NBT_FORMAT", rel_id, f"Failed to decode NBT: {exc}"))
        return meta

    meta["size"] = [struct.sx, struct.sy, struct.sz]
    meta["palette_size"] = len(struct.palette_tags)
    meta["block_count"] = len(struct.blocks)

    if struct.data_version != MC_26_4_DATA_VERSION:
        issues.append(Issue("ERROR", owner, "NBT_VERSION", rel_id, f"Expected DataVersion {MC_26_4_DATA_VERSION}, got {struct.data_version}"))
    if struct.sx <= 0 or struct.sy <= 0 or struct.sz <= 0:
        issues.append(Issue("ERROR", owner, "NBT_SIZE", rel_id, f"Non-positive size {struct.size}"))
    if is_wave2 and (struct.sx > 48 or struct.sy > 48 or struct.sz > 48):
        issues.append(Issue("WARN", owner, "NBT_SIZE", rel_id, f"Piece dimensions {struct.size} exceed vanilla 48x48x48 structure piece ceiling"))

    # Strict MC 26.4 lowercase 'id' / 'properties' palette keys
    for idx, ptag in enumerate(struct.palette_tags):
        pv = ptag.value
        if "Name" in pv or "Properties" in pv:
            issues.append(Issue("ERROR", owner, "NBT_SCHEMA", rel_id, f"palette[{idx}] uses legacy 'Name'/'Properties' instead of MC 26.4 lowercase 'id'/'properties'"))
        if "id" not in pv:
            issues.append(Issue("ERROR", owner, "NBT_SCHEMA", rel_id, f"palette[{idx}] missing lowercase 'id'"))

    # Validate every palette block ID + every blockstate property & value
    for idx, (bname, bprops) in enumerate(struct._palette_cache):
        meta["blocks_seen"].add(bname)
        errs = registry.validate_block_state(bname, bprops)
        for err in errs:
            issues.append(Issue("ERROR", owner, "NBT_PALETTE", rel_id, f"palette[{idx}]: {err}"))

    # Inspect blocks: bounds, state index, block entities (LootTable, Spawner, Jigsaw), topology
    structural_positions: set[tuple[int, int, int]] = set()
    jigsaw_positions: set[tuple[int, int, int]] = set()
    solid_by_y: collections.Counter[int] = collections.Counter()
    non_air_cols: dict[tuple[int, int], list[tuple[int, str]]] = collections.defaultdict(list)
    air_cols: dict[tuple[int, int], list[int]] = collections.defaultdict(list)

    for pos, bname, bprops, be_tag in struct.iter_blocks():
        x, y, z = pos
        if not struct.in_bounds(x, y, z):
            issues.append(Issue("ERROR", owner, "NBT_BOUNDS", rel_id, f"Block at {pos} out of bounds {struct.size}"))
            continue
        if bname not in NON_STRUCTURAL_BLOCKS:
            structural_positions.add(pos)
            solid_by_y[y] += 1
            if bname not in FLUID_BLOCKS:
                non_air_cols[(x, z)].append((y, bname))
        elif bname in AIR_BLOCKS:
            air_cols[(x, z)].append(y)

        if bname == "minecraft:jigsaw":
            jigsaw_positions.add(pos)
            if be_tag is not None:
                be = nbt_io.nbt_to_plain(be_tag)
                pool = str(be.get("pool", ""))
                meta["jigsaw_pools"].add(pool)
                if pool and pool != "minecraft:empty":
                    if pool.startswith(NS_PREFIX):
                        pkey = pool[len(NS_PREFIX):]
                        if pkey not in all_pools:
                            issues.append(Issue("ERROR", owner, "JIGSAW_POOL", rel_id, f"Jigsaw at {pos} references missing pool '{pool}'"))
                final_state = str(be.get("final_state", "minecraft:air"))
                fs_id = final_state.split("[", 1)[0]
                if fs_id:
                    fs_props: dict[str, str] = {}
                    if "[" in final_state and final_state.endswith("]"):
                        inner = final_state.split("[", 1)[1][:-1]
                        for kv in inner.split(","):
                            if "=" in kv:
                                fk, fv = kv.split("=", 1)
                                fs_props[fk.strip()] = fv.strip()
                    for err in registry.validate_block_state(fs_id, fs_props):
                        issues.append(Issue("ERROR", owner, "JIGSAW_FINAL_STATE", rel_id, f"Jigsaw at {pos} final_state '{final_state}': {err}"))

        if be_tag is not None:
            be = nbt_io.nbt_to_plain(be_tag)
            # LootTable check
            lt = be.get("LootTable")
            if lt is not None:
                lt_str = str(lt)
                meta["loot_tables"].add(lt_str)
                if lt_str.startswith(NS_PREFIX):
                    rel_lt = lt_str[len(NS_PREFIX):]
                    lt_file = data_root / "loot_table" / f"{rel_lt}.json"
                    if not lt_file.is_file():
                        issues.append(Issue("ERROR", owner, "LOOT_TABLE", rel_id, f"Missing loot table data/latexcraft/loot_table/{rel_lt}.json referenced at {pos}"))
                    elif lt_str not in verified_loot_tables:
                        verified_loot_tables.add(lt_str)
                        validate_loot_table_file(lt_str, lt_file, registry, owner, issues)
                elif not lt_str.startswith("minecraft:"):
                    issues.append(Issue("ERROR", owner, "LOOT_TABLE", rel_id, f"Unexpected LootTable namespace '{lt_str}' at {pos}"))

            # Spawner check
            if bname == "minecraft:spawner":
                sd = be.get("SpawnData")
                ent_id = None
                if isinstance(sd, dict) and isinstance(sd.get("entity"), dict):
                    ent_id = sd["entity"].get("id")
                if not ent_id:
                    issues.append(Issue("ERROR", owner, "SPAWNER", rel_id, f"Spawner at {pos} missing SpawnData.entity.id"))
                else:
                    ent_str = str(ent_id)
                    meta["spawner_entities"].add(ent_str)
                    if ent_str in GIANT_BOSS_ENTITY_IDS:
                        issues.append(Issue("ERROR", owner, "BOSS_SPAWNER", rel_id, f"Giant boss '{ent_str}' forbidden inside mob spawner at {pos} (must summon via altar!)"))
                    elif ent_str.startswith(NS_PREFIX) and ent_str not in registry.lc_entities:
                        issues.append(Issue("ERROR", owner, "SPAWNER_ENTITY", rel_id, f"Spawner at {pos} references unknown entity '{ent_str}'"))
                # TPS safety caps on Wave 2 spawners
                if is_wave2:
                    max_nearby = be.get("MaxNearbyEntities")
                    if isinstance(max_nearby, int) and max_nearby > 6:
                        issues.append(Issue("WARN", owner, "SPAWNER_TPS", rel_id, f"Spawner at {pos} MaxNearbyEntities={max_nearby} (>6)"))
                    min_delay = be.get("MinSpawnDelay")
                    if isinstance(min_delay, int) and min_delay < 150:
                        issues.append(Issue("WARN", owner, "SPAWNER_TPS", rel_id, f"Spawner at {pos} MinSpawnDelay={min_delay} (<150)"))

    y0_solid = solid_by_y.get(0, 0)
    meta["y0_solid"] = y0_solid

    # Anti-floating connectivity check (6-neighbor BFS from y=0 + jigsaw anchors for attached sub-pieces)
    anchors = {p for p in structural_positions if p[1] == 0}
    if not is_start_piece:
        anchors |= jigsaw_positions
    if not anchors and structural_positions:
        issues.append(Issue("ERROR", owner, "FOUNDATION", rel_id, "Missing y=0 solid foundation skirt (0 solid blocks at y=0)"))
    elif structural_positions:
        visited: set[tuple[int, int, int]] = set(anchors)
        q: collections.deque[tuple[int, int, int]] = collections.deque(anchors)
        while q:
            cx, cy, cz = q.popleft()
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                nb = (cx + dx, cy + dy, cz + dz)
                if nb in structural_positions and nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        floating = len(structural_positions) - len(visited)
        if floating > 0:
            sample = [p for p in structural_positions if p not in visited][:5]
            issues.append(Issue(
                "ERROR", owner, "FLOATING_BLOCKS", rel_id,
                f"Found {floating} floating/disconnected block(s) not anchored to y=0 foundation skirt, sample={sample}",
            ))

    # Surface anti-floating skirt depth check (for Wave 2 surface start pieces)
    if is_wave2 and is_start_piece and not is_underground:
        min_base = max(4, min(struct.sx, struct.sz))
        if y0_solid < min_base:
            issues.append(Issue(
                "ERROR", owner, "SURFACE_SKIRT", rel_id,
                f"Weak surface foundation skirt: y=0 has only {y0_solid} solid blocks (expected >= {min_base} for {struct.sx}x{struct.sz} footprint)",
            ))
        # Estimate continuous skirt depth from y=0 upward (supports both solid foundation pedestals AND hollow buried crypts with full perimeter masonry walls)
        perim_by_y: collections.Counter[int] = collections.Counter()
        for x, y, z in structural_positions:
            if y < 10 and (x == 0 or x == struct.sx - 1 or z == 0 or z == struct.sz - 1):
                perim_by_y[y] += 1
        y0_perim = perim_by_y.get(0, 0)
        skirt_layers = 0
        thresh_solid = max(min_base, int(y0_solid * 0.30))
        thresh_perim = max(8, int(y0_perim * 0.50)) if y0_perim > 0 else 10**9
        for y in range(min(struct.sy, 10)):
            if solid_by_y.get(y, 0) >= thresh_solid or perim_by_y.get(y, 0) >= thresh_perim:
                skirt_layers += 1
            else:
                break
        meta["skirt_depth"] = skirt_layers
        if skirt_layers < 3:
            issues.append(Issue(
                "WARN", owner, "SURFACE_SKIRT_DEPTH", rel_id,
                f"Shallow surface foundation skirt (only {skirt_layers} contiguous solid base layers; target >= 3-6 blocks to prevent hillside floating)",
            ))

    # Underground dungeon enclosure audit (enclosed solid floor + enclosed solid roof over interior air!)
    if is_wave2 and is_underground and air_cols:
        interior_cols = 0
        floored_cols = 0
        roofed_cols = 0
        for (x, z), ys in air_cols.items():
            # Only evaluate interior columns (ignore 1-block outer margin if exterior void)
            if x == 0 or x == struct.sx - 1 or z == 0 or z == struct.sz - 1:
                continue
            solid_ys = [sy for sy, _ in non_air_cols.get((x, z), [])]
            if not solid_ys:
                continue
            min_air_y = min(ys)
            max_air_y = max(ys)
            interior_cols += 1
            if any(sy < min_air_y for sy in solid_ys):
                floored_cols += 1
            if any(sy > max_air_y for sy in solid_ys):
                roofed_cols += 1
        if interior_cols > 0:
            floor_pct = 100.0 * floored_cols / interior_cols
            roof_pct = 100.0 * roofed_cols / interior_cols
            meta["enclosed_floor_pct"] = round(floor_pct, 1)
            meta["enclosed_roof_pct"] = round(roof_pct, 1)
            if floor_pct < 90.0:
                issues.append(Issue(
                    "ERROR", owner, "DUNGEON_FLOOR", rel_id,
                    f"Underground piece has unenclosed floor: only {floor_pct:.1f}% ({floored_cols}/{interior_cols}) of interior air columns have solid floor below",
                ))
            if roof_pct < 85.0:
                issues.append(Issue(
                    "ERROR", owner, "DUNGEON_ROOF", rel_id,
                    f"Underground piece has unenclosed ceiling/roof: only {roof_pct:.1f}% ({roofed_cols}/{interior_cols}) of interior air columns have solid roof above",
                ))

    return meta


def validate_loot_table_file(
    lt_id: str,
    lt_path: pathlib.Path,
    registry: BlockPropertyRegistry,
    owner: str,
    issues: list[Issue],
) -> None:
    raw = read_text_no_bom(lt_path, issues, owner, f"loot_table:{lt_id}")
    if "latex_tree_seeds" in raw:
        issues.append(Issue("ERROR", owner, "LOOT_FORBIDDEN", lt_id, "Boss-exclusive 'latex_tree_seeds' leaked into chest loot table"))
    if '"functions"' in raw or '"function"' in raw:
        issues.append(Issue("ERROR", owner, "LOOT_MC264", lt_id, "Legacy 'functions'/'function' forbidden in MC 26.4 loot table (use 'modifiers'/'modifier')"))
    if '"conditions"' in raw:
        issues.append(Issue("ERROR", owner, "LOOT_MC264", lt_id, "Legacy plural 'conditions' forbidden in MC 26.4 loot table (use singular 'condition' / 'conditions' only where MC 26.4 permits — check schema)"))
    try:
        obj = json.loads(raw)
    except Exception as exc:
        issues.append(Issue("ERROR", owner, "LOOT_JSON", lt_id, f"Invalid JSON: {exc}"))
        return
    pools = obj.get("pools")
    if not isinstance(pools, list) or not pools:
        issues.append(Issue("ERROR", owner, "LOOT_POOLS", lt_id, "Missing or empty 'pools' array"))
        return
    for pool in pools:
        for entry in pool.get("entries", []):
            if entry.get("type") in (None, "minecraft:item"):
                item_id = entry.get("name")
                if isinstance(item_id, str):
                    if item_id.startswith(NS_PREFIX):
                        if item_id not in registry.lc_items and item_id not in registry.lc_blocks:
                            issues.append(Issue("ERROR", owner, "LOOT_ITEM", lt_id, f"References unknown LatexCraft item '{item_id}'"))
                    elif not re.match(r"^minecraft:[a-z0-9_]+$", item_id):
                        issues.append(Issue("ERROR", owner, "LOOT_ITEM", lt_id, f"Malformed item ID '{item_id}'"))


# =============================================================================
# 4. CristelLib 100% Parity Checker & Sync Generator
# =============================================================================


def format_cristellib_json5(data: dict[str, dict[str, Any]]) -> str:
    """Format JSON5 with exact CristelLib header, tab indentation, sorted keys, UTF-8 no BOM."""
    lines = ["/*", "Automatically generated by Cristel Lib", "*/", "{"]
    outer_keys = sorted(data.keys())
    for i, ok in enumerate(outer_keys):
        lines.append(f'\t"{ok}": {{')
        inner = data[ok]
        inner_keys = sorted(inner.keys())
        for j, ik in enumerate(inner_keys):
            val = inner[ik]
            if isinstance(val, bool):
                vstr = "true" if val else "false"
            elif isinstance(val, int):
                vstr = str(val)
            else:
                vstr = json.dumps(val)
            comma = "," if j < len(inner_keys) - 1 else ""
            lines.append(f'\t\t"{ik}": {vstr}{comma}')
        outer_comma = "," if i < len(outer_keys) - 1 else ""
        lines.append(f"\t}}{outer_comma}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def sync_cristellib_configs(
    repo_root: pathlib.Path,
    sets_data: dict[str, dict[str, Any]],
) -> tuple[pathlib.Path, pathlib.Path]:
    cristel_dir = repo_root / "config" / "cristellib" / "latexcraft"
    cristel_dir.mkdir(parents=True, exist_ok=True)
    placement_out: dict[str, dict[str, Any]] = {}
    toggle_out: dict[str, dict[str, bool]] = {}

    for set_id in sorted(sets_data.keys()):
        sdata = sets_data[set_id]
        pl = sdata["placement"]
        placement_out[set_id] = {
            "salt": int(pl["salt"]),
            "separation": int(pl["separation"]),
            "spacing": int(pl["spacing"]),
        }
        toggles: dict[str, bool] = {}
        for entry in sdata["structures"]:
            sid = entry["structure"].split(":", 1)[1]
            toggles[sid] = True
        toggle_out[set_id] = toggles

    p_path = cristel_dir / "structure_placement_config.json5"
    t_path = cristel_dir / "structure_toggle_config.json5"
    p_path.write_bytes(format_cristellib_json5(placement_out).encode("utf-8"))
    t_path.write_bytes(format_cristellib_json5(toggle_out).encode("utf-8"))
    return p_path, t_path


def audit_cristellib_parity(
    repo_root: pathlib.Path,
    sets_data: dict[str, dict[str, Any]],
    issues: list[Issue],
) -> dict[str, Any]:
    cristel_dir = repo_root / "config" / "cristellib" / "latexcraft"
    p_path = cristel_dir / "structure_placement_config.json5"
    t_path = cristel_dir / "structure_toggle_config.json5"
    result = {"pass": True, "placement_sets": 0, "toggle_sets": 0, "toggle_structures": 0, "diffs": []}

    for path in (p_path, t_path):
        if not path.is_file():
            issues.append(Issue("ERROR", "lc2-str-balance", "CRISTELLIB", path.name, f"Missing CristelLib config {path}"))
            result["pass"] = False
            return result

    p_raw = read_text_no_bom(p_path, issues, "lc2-str-balance", p_path.name)
    t_raw = read_text_no_bom(t_path, issues, "lc2-str-balance", t_path.name)
    if "Automatically generated by Cristel Lib" not in p_raw:
        issues.append(Issue("ERROR", "lc2-str-balance", "CRISTELLIB", p_path.name, "Missing CristelLib header"))
        result["pass"] = False
    if "Automatically generated by Cristel Lib" not in t_raw:
        issues.append(Issue("ERROR", "lc2-str-balance", "CRISTELLIB", t_path.name, "Missing CristelLib header"))
        result["pass"] = False

    p_cfg = json.loads(strip_json5_comments(p_raw))
    t_cfg = json.loads(strip_json5_comments(t_raw))
    result["placement_sets"] = len(p_cfg)
    result["toggle_sets"] = len(t_cfg)

    expected_sets = set(sets_data.keys())
    for extra in sorted(set(p_cfg.keys()) - expected_sets):
        msg = f"Extra set in structure_placement_config.json5: {extra}"
        issues.append(Issue("ERROR", "lc2-str-balance", "CRISTELLIB", extra, msg))
        result["diffs"].append(msg)
        result["pass"] = False
    for extra in sorted(set(t_cfg.keys()) - expected_sets):
        msg = f"Extra set in structure_toggle_config.json5: {extra}"
        issues.append(Issue("ERROR", "lc2-str-balance", "CRISTELLIB", extra, msg))
        result["diffs"].append(msg)
        result["pass"] = False

    total_enabled = 0
    for set_id in sorted(expected_sets):
        pl = sets_data[set_id]["placement"]
        if set_id not in p_cfg:
            msg = f"Missing set '{set_id}' in structure_placement_config.json5"
            issues.append(Issue("ERROR", "lc2-str-balance", "CRISTELLIB", set_id, msg))
            result["diffs"].append(msg)
            result["pass"] = False
        else:
            cp = p_cfg[set_id]
            if set(cp.keys()) != {"salt", "separation", "spacing"}:
                msg = f"{set_id}: unexpected placement keys {sorted(cp.keys())}"
                issues.append(Issue("ERROR", "lc2-str-balance", "CRISTELLIB", set_id, msg))
                result["diffs"].append(msg)
                result["pass"] = False
            for k in ("salt", "spacing", "separation"):
                if int(cp.get(k, -1)) != int(pl[k]):
                    msg = f"{set_id}: CristelLib {k}={cp.get(k)} != structure_set {k}={pl[k]}"
                    issues.append(Issue("ERROR", "lc2-str-balance", "CRISTELLIB", set_id, msg))
                    result["diffs"].append(msg)
                    result["pass"] = False

        expected_members = {e["structure"].split(":", 1)[1] for e in sets_data[set_id]["structures"]}
        if set_id not in t_cfg:
            msg = f"Missing set '{set_id}' in structure_toggle_config.json5"
            issues.append(Issue("ERROR", "lc2-str-balance", "CRISTELLIB", set_id, msg))
            result["diffs"].append(msg)
            result["pass"] = False
        else:
            ct = t_cfg[set_id]
            if set(ct.keys()) != expected_members:
                msg = f"{set_id}: toggle member mismatch (missing={sorted(expected_members - set(ct.keys()))}, extra={sorted(set(ct.keys()) - expected_members)})"
                issues.append(Issue("ERROR", "lc2-str-balance", "CRISTELLIB", set_id, msg))
                result["diffs"].append(msg)
                result["pass"] = False
            for m in expected_members:
                if ct.get(m) is not True:
                    msg = f"{set_id}/{m}: disabled or missing in toggle config"
                    issues.append(Issue("ERROR", "lc2-str-balance", "CRISTELLIB", set_id, msg))
                    result["diffs"].append(msg)
                    result["pass"] = False
                else:
                    total_enabled += 1

    result["toggle_structures"] = total_enabled
    return result


# =============================================================================
# 5. Master Audit Orchestrator
# =============================================================================


def run_audit(
    mod_root: pathlib.Path,
    repo_root: pathlib.Path,
    *,
    wave2_only: bool = False,
    sync_cristellib: bool = False,
    force_sync: bool = False,
    expect_total: int | None = None,
) -> dict[str, Any]:
    data_root = mod_root / "src" / "main" / "resources" / "data" / "latexcraft"
    ss_dir = data_root / "worldgen" / "structure_set"
    st_dir = data_root / "worldgen" / "structure"
    tp_dir = data_root / "worldgen" / "template_pool"
    nbt_dir = data_root / "structure"
    biome_dir = data_root / "worldgen" / "biome"

    issues: list[Issue] = []
    registry = BlockPropertyRegistry(mod_root)

    # 1. Valid biomes on disk
    valid_biomes: set[str] = set()
    for bp in sorted(biome_dir.glob("*.json")):
        if not bp.stem.startswith("_"):
            valid_biomes.add(NS_PREFIX + bp.stem)

    # 2. Load cross-mod CristelLib salts
    cristel_root = repo_root / "config" / "cristellib"
    other_mod_salts: dict[int, list[str]] = collections.defaultdict(list)
    salt_re = re.compile(r'"salt"\s*:\s*(\d+)')
    if cristel_root.is_dir():
        for cfg in sorted(cristel_root.glob("*/structure_placement_config.json5")):
            mname = cfg.parent.name
            if mname == "latexcraft":
                continue
            txt = cfg.read_text(encoding="utf-8", errors="replace")
            for m in salt_re.finditer(txt):
                other_mod_salts[int(m.group(1))].append(mname)

    # 3. Load all template_pools
    all_pools: dict[str, dict[str, Any]] = {}
    pool_to_nbts: dict[str, set[str]] = {}
    for pp in sorted(tp_dir.rglob("*.json")):
        rel = pp.relative_to(tp_dir).as_posix()[:-5]
        owner = infer_owner(rel)
        try:
            pobj = json.loads(read_text_no_bom(pp, issues, owner, f"template_pool:{rel}"))
        except Exception as exc:
            issues.append(Issue("ERROR", owner, "TEMPLATE_POOL", rel, f"Invalid JSON: {exc}"))
            continue
        all_pools[rel] = pobj
        locs: set[str] = set()
        fb = pobj.get("fallback")
        if not isinstance(fb, str) or not fb:
            issues.append(Issue("ERROR", owner, "TEMPLATE_POOL", rel, "Missing 'fallback'"))
        elems = pobj.get("elements")
        if not isinstance(elems, list) or not elems:
            issues.append(Issue("ERROR", owner, "TEMPLATE_POOL", rel, "Missing or empty 'elements'"))
        else:
            for idx, wrap in enumerate(elems):
                el = wrap.get("element", {}) if isinstance(wrap, dict) else {}
                etype = el.get("element_type", "")
                if etype == "minecraft:empty_pool_element":
                    continue
                if etype == "minecraft:list_pool_element":
                    for sub in el.get("elements", []):
                        loc = sub.get("location", "")
                        if isinstance(loc, str) and loc.startswith(NS_PREFIX):
                            locs.add(loc[len(NS_PREFIX):])
                else:
                    loc = el.get("location", "")
                    if isinstance(loc, str) and loc.startswith(NS_PREFIX):
                        locs.add(loc[len(NS_PREFIX):])
        pool_to_nbts[rel] = locs

    # Check pool fallback targets
    for rel, pobj in all_pools.items():
        fb = pobj.get("fallback", "")
        if isinstance(fb, str) and fb.startswith(NS_PREFIX):
            fb_key = fb[len(NS_PREFIX):]
            if fb_key not in all_pools:
                issues.append(Issue("ERROR", infer_owner(rel), "TEMPLATE_POOL", rel, f"Fallback pool '{fb}' does not exist"))

    # 4. Load all worldgen/structure/*.json
    frag_biome_tags = load_fragment_biome_tags(mod_root)
    structures: dict[str, StructureMeta] = {}
    for sp in sorted(st_dir.rglob("*.json")):
        sid = sp.relative_to(st_dir).as_posix()[:-5]
        owner = infer_owner(sid)
        is_w2 = owner != "legacy-v1-v2" or sid.startswith("v3_")
        tier = infer_tier_for_structure(sid)
        try:
            sobj = json.loads(read_text_no_bom(sp, issues, owner, f"structure:{sid}"))
        except Exception as exc:
            issues.append(Issue("ERROR", owner, "STRUCTURE_JSON", sid, f"Invalid JSON: {exc}"))
            continue

        step = str(sobj.get("step", "surface_structures"))
        adapt = str(sobj.get("terrain_adaptation", "none"))
        if adapt not in SUPPORTED_TERRAIN_ADAPTATIONS:
            issues.append(Issue("ERROR", owner, "STRUCTURE_JSON", sid, f"Invalid terrain_adaptation '{adapt}'"))

        start_pool = sobj.get("start_pool")
        if sobj.get("type") == "minecraft:jigsaw" or start_pool is not None:
            if not isinstance(start_pool, str) or not start_pool.startswith(NS_PREFIX):
                issues.append(Issue("ERROR", owner, "STRUCTURE_JSON", sid, f"Invalid start_pool '{start_pool}'"))
            elif start_pool[len(NS_PREFIX):] not in all_pools:
                issues.append(Issue("ERROR", owner, "STRUCTURE_JSON", sid, f"start_pool '{start_pool}' missing on disk"))

        # Biomes resolution (checks both disk tags & pending Wave 2 fragments)
        biomes_raw = sobj.get("biomes")
        resolved: set[str] = set()
        if isinstance(biomes_raw, str):
            resolved |= resolve_biome_tag(biomes_raw, data_root, valid_biomes, issues, owner, f"structure:{sid}", frag_biome_tags=frag_biome_tags)
        elif isinstance(biomes_raw, list):
            for b in biomes_raw:
                resolved |= resolve_biome_tag(str(b), data_root, valid_biomes, issues, owner, f"structure:{sid}", frag_biome_tags=frag_biome_tags)
        else:
            issues.append(Issue("ERROR", owner, "STRUCTURE_JSON", sid, "Missing or invalid 'biomes' field"))

        # Spawn overrides validation
        so_map = sobj.get("spawn_overrides")
        if isinstance(so_map, dict):
            for cat, cobj in so_map.items():
                if not isinstance(cobj, dict):
                    continue
                for entry in cobj.get("spawns", []):
                    if not isinstance(entry, dict):
                        continue
                    etype = str(entry.get("type", ""))
                    if etype in GIANT_BOSS_ENTITY_IDS:
                        issues.append(Issue("ERROR", owner, "BOSS_SPAWN_OVERRIDE", sid, f"Giant boss '{etype}' forbidden in spawn_overrides"))
                    elif etype.startswith(NS_PREFIX) and etype not in registry.lc_entities:
                        issues.append(Issue("ERROR", owner, "SPAWN_OVERRIDE_ENTITY", sid, f"spawn_overrides references unknown entity '{etype}'"))
                    if "minCount" in entry or "maxCount" in entry:
                        issues.append(Issue("ERROR", owner, "SPAWN_OVERRIDE_MC264", sid, "Legacy minCount/maxCount forbidden in MC 26.4 (use 'count')"))

        is_ug = (
            step == "underground_structures"
            or sid.startswith("v3_str_dung")
            or sid == "v3_boss_arena_brood_nexus"
            or (resolved and all("_cave_" in b or "cavern" in b or "magma_abyss" in b or "geode_caverns" in b for b in resolved))
        )
        is_aq = (
            sobj.get("project_start_to_heightmap") == "OCEAN_FLOOR_WG"
            or (resolved and all("_aqua_" in b or "abyssal" in b for b in resolved))
            or any(kw in sid for kw in ("sunken_", "reef_", "tidal_", "abyssal_sonar", "abyssal_research", "abyssal_dome", "abyssal_temple", "abyssal_maw"))
        )

        # Surface anti-floating start_height / terrain_adaptation check for Wave 2
        sh = sobj.get("start_height")
        if is_w2:
            if is_ug:
                if step != "underground_structures":
                    issues.append(Issue("ERROR", owner, "UNDERGROUND_STEP", sid, f"Underground structure should use step='underground_structures', got '{step}'"))
                if adapt not in ("bury", "encapsulate"):
                    issues.append(Issue("WARN", owner, "UNDERGROUND_ADAPT", sid, f"Underground structure terrain_adaptation='{adapt}' (recommended 'bury' or 'encapsulate')"))
                if isinstance(sh, dict):
                    if sh.get("type") == "minecraft:uniform":
                        min_y = sh.get("min_inclusive", {}).get("absolute")
                        max_y = sh.get("max_inclusive", {}).get("absolute")
                        if min_y is None or max_y is None or min_y >= max_y or min_y < -58 or max_y > 42:
                            issues.append(Issue("ERROR", owner, "UNDERGROUND_Y", sid, f"Underground start_height [{min_y}..{max_y}] out of safe subterranean bounds [-58..42]"))
                    elif "absolute" in sh:
                        ay = int(sh["absolute"])
                        if ay < -58 or ay > 42:
                            issues.append(Issue("ERROR", owner, "UNDERGROUND_Y", sid, f"Underground absolute start_height={ay} out of [-58..42]"))
            else:
                if isinstance(sh, dict) and "absolute" in sh:
                    sy = int(sh["absolute"])
                    if sy > -2 and adapt not in ("beard_box", "beard_thin"):
                        issues.append(Issue("WARN", owner, "SURFACE_EMBED", sid, f"Surface start_height.absolute={sy} with terrain_adaptation='{adapt}' may float on slopes (recommend <= -3 or beard_box/beard_thin)"))
                if adapt == "none" and not is_aq:
                    issues.append(Issue("WARN", owner, "SURFACE_ADAPT", sid, "Surface structure uses terrain_adaptation='none' (recommend beard_thin/beard_box + deep skirt)"))

        smeta = StructureMeta(
            struct_id=sid,
            owner=owner,
            tier=tier,
            is_wave2=is_w2,
            step=step,
            terrain_adaptation=adapt,
            start_pool=start_pool if isinstance(start_pool, str) else None,
            start_height=sh if isinstance(sh, dict) else None,
            project_start_to_heightmap=sobj.get("project_start_to_heightmap"),
            liquid_settings=sobj.get("liquid_settings"),
            biomes_raw=biomes_raw,
            resolved_biomes=resolved,
            is_underground=is_ug,
            is_aquatic=is_aq,
        )
        if smeta.start_pool and smeta.start_pool.startswith(NS_PREFIX):
            smeta.start_nbts = set(pool_to_nbts.get(smeta.start_pool[len(NS_PREFIX):], set()))
        structures[sid] = smeta

    # 5. Load & validate ALL worldgen/structure_set/*.json
    sets_data: dict[str, dict[str, Any]] = {}
    salts_seen: dict[int, str] = {}
    covered_structures: dict[str, str] = {}
    tier_set_spacings: collections.defaultdict[str, list[tuple[str, int, int, int, int]]] = collections.defaultdict(list)

    for ssp in sorted(ss_dir.glob("*.json")):
        set_id = ssp.stem
        owner = infer_owner(set_id)
        try:
            sobj = json.loads(read_text_no_bom(ssp, issues, owner, f"structure_set:{set_id}"))
        except Exception as exc:
            issues.append(Issue("ERROR", owner, "STRUCTURE_SET", set_id, f"Invalid JSON: {exc}"))
            continue
        sets_data[set_id] = sobj

        pl = sobj.get("placement")
        entries = sobj.get("structures")
        if not isinstance(pl, dict):
            issues.append(Issue("ERROR", owner, "STRUCTURE_SET", set_id, "Missing 'placement' object"))
            continue
        if not isinstance(entries, list) or not entries:
            issues.append(Issue("ERROR", owner, "STRUCTURE_SET", set_id, "Missing or empty 'structures' array"))
            continue

        members: list[str] = []
        for entry in entries:
            ref = str(entry.get("structure", ""))
            weight = entry.get("weight", 0)
            if not ref.startswith(NS_PREFIX):
                issues.append(Issue("ERROR", owner, "STRUCTURE_SET", set_id, f"Invalid structure ref '{ref}'"))
                continue
            mid = ref[len(NS_PREFIX):]
            members.append(mid)
            if not isinstance(weight, int) or weight < 1:
                issues.append(Issue("ERROR", owner, "STRUCTURE_SET", set_id, f"Invalid weight {weight} for '{mid}'"))
            if mid not in structures:
                issues.append(Issue("ERROR", owner, "STRUCTURE_SET", set_id, f"References missing worldgen/structure/{mid}.json"))
            else:
                structures[mid].set_id = set_id
            if mid in covered_structures:
                issues.append(Issue("ERROR", owner, "DUPLICATE_STRUCTURE", set_id, f"Structure '{mid}' assigned to multiple sets: '{covered_structures[mid]}' and '{set_id}'"))
            else:
                covered_structures[mid] = set_id

        # Re-infer owner from members if set name wasn't prefix-obvious
        if owner == "legacy-v1-v2" and members:
            m_owner = infer_owner(members[0])
            if m_owner != "legacy-v1-v2":
                owner = m_owner

        if pl.get("type") != "minecraft:random_spread":
            issues.append(Issue("ERROR", owner, "PLACEMENT", set_id, f"Expected minecraft:random_spread, got '{pl.get('type')}'"))
        spacing = int(pl.get("spacing", -1))
        separation = int(pl.get("separation", -1))
        salt = int(pl.get("salt", -1))

        # Salt checks (positive 32-bit, unique internally + across all cross-mod CristelLib configs)
        if salt <= 0 or salt > 2147483647:
            issues.append(Issue("ERROR", owner, "SALT_RANGE", set_id, f"salt={salt} must be positive signed 32-bit integer [1..2147483647]"))
        if salt in salts_seen:
            issues.append(Issue("ERROR", owner, "SALT_DUPLICATE", set_id, f"Duplicate LatexCraft salt {salt} (collides with '{salts_seen[salt]}')"))
        else:
            salts_seen[salt] = set_id
        if salt in other_mod_salts:
            issues.append(Issue("ERROR", owner, "SALT_CROSSMOD", set_id, f"salt {salt} collides with CristelLib mod(s): {other_mod_salts[salt]}"))

        # Spacing & separation tier checks
        if separation < 1 or separation >= spacing:
            issues.append(Issue("ERROR", owner, "SPACING", set_id, f"Invalid separation={separation} vs spacing={spacing} (must satisfy 1 <= separation < spacing)"))

        tier = infer_tier_for_set(set_id, members)
        rule = TIER_RULES[tier]
        sp_lo, sp_hi = rule["spacing"]
        sep_lo, sep_hi = rule["separation"]
        if not (sp_lo <= spacing <= sp_hi):
            issues.append(Issue("ERROR", owner, "TIER_SPACING", set_id, f"{rule['label']} spacing={spacing} outside target [{sp_lo}..{sp_hi}]"))
        if not (sep_lo <= separation <= sep_hi):
            issues.append(Issue("ERROR", owner, "TIER_SEPARATION", set_id, f"{rule['label']} separation={separation} outside target [{sep_lo}..{sep_hi}]"))
        tier_set_spacings[tier].append((set_id, spacing, separation, salt, len(members)))

        # Exclusion zone validation
        ez = pl.get("exclusion_zone")
        if ez is not None:
            other_ref = str(ez.get("other_set", ""))
            cc = int(ez.get("chunk_count", -1))
            if not other_ref.startswith(NS_PREFIX):
                issues.append(Issue("ERROR", owner, "EXCLUSION_ZONE", set_id, f"Invalid exclusion_zone.other_set '{other_ref}'"))
            else:
                other_id = other_ref[len(NS_PREFIX):]
                if other_id == set_id:
                    issues.append(Issue("ERROR", owner, "EXCLUSION_ZONE", set_id, "Self-referencing exclusion_zone"))
                elif not (ss_dir / f"{other_id}.json").is_file():
                    issues.append(Issue("ERROR", owner, "EXCLUSION_ZONE", set_id, f"exclusion_zone references missing set '{other_ref}'"))
            if not (1 <= cc <= 16):
                issues.append(Issue("ERROR", owner, "EXCLUSION_ZONE", set_id, f"exclusion_zone.chunk_count={cc} outside [1..16]"))

    # Check uncovered worldgen/structure/*.json
    for sid, smeta in structures.items():
        if sid not in covered_structures:
            issues.append(Issue("ERROR", smeta.owner, "ORPHAN_STRUCTURE", sid, "worldgen/structure JSON not referenced by any structure_set"))

    # Check every template_pool location resolves to an existing .nbt & trace reachability
    all_nbt_files = {p.relative_to(nbt_dir).as_posix()[:-4]: p for p in sorted(nbt_dir.rglob("*.nbt"))}
    referenced_nbts: set[str] = set()
    for pool_id, locs in pool_to_nbts.items():
        p_owner = infer_owner(pool_id)
        for nbt_key in locs:
            if nbt_key not in all_nbt_files:
                issues.append(Issue("ERROR", p_owner, "MISSING_NBT", pool_id, f"template_pool references missing data/latexcraft/structure/{nbt_key}.nbt"))
            else:
                referenced_nbts.add(nbt_key)

    for nbt_key in sorted(all_nbt_files.keys()):
        if nbt_key not in referenced_nbts:
            issues.append(Issue("ERROR", infer_owner(nbt_key), "ORPHAN_NBT", nbt_key, f"Orphan .nbt not referenced by any template_pool"))

    # Map each NBT to its owning structure(s) & flags (start_piece, underground, aquatic)
    nbt_to_structs: collections.defaultdict[str, list[StructureMeta]] = collections.defaultdict(list)
    start_nbt_set: set[str] = set()
    for smeta in structures.values():
        for nk in smeta.start_nbts:
            start_nbt_set.add(nk)
            nbt_to_structs[nk].append(smeta)

    # Audit every .nbt template
    verified_loot_tables: set[str] = set()
    nbt_metas: dict[str, dict[str, Any]] = {}
    all_pool_keys = set(all_pools.keys())
    for nbt_key, nbt_path in all_nbt_files.items():
        owner = infer_owner(nbt_key)
        is_w2 = owner != "legacy-v1-v2" or nbt_key.startswith("v3_")
        if wave2_only and not is_w2:
            continue
        linked = nbt_to_structs.get(nbt_key, [])
        is_start = nbt_key in start_nbt_set
        is_ug = any(s.is_underground for s in linked) or nbt_key.startswith("v3_str_dung") or nbt_key.startswith("v3_boss_arena_brood")
        is_aq = any(s.is_aquatic for s in linked) or nbt_key.startswith("v3_boss_arena_abyssal")
        nbt_metas[nbt_key] = audit_nbt_template(
            rel_id=nbt_key,
            nbt_path=nbt_path,
            registry=registry,
            data_root=data_root,
            all_pools=all_pool_keys,
            owner=owner,
            is_wave2=is_w2,
            is_start_piece=is_start,
            is_underground=is_ug,
            is_aquatic=is_aq,
            issues=issues,
            verified_loot_tables=verified_loot_tables,
        )

    # Propagate Jigsaw pool -> NBT reachability per Wave 2 structure for Boss Mega-Arena verification
    for smeta in structures.values():
        if not smeta.is_wave2 or not smeta.start_pool:
            continue
        visited_pools: set[str] = set()
        pq: collections.deque[str] = collections.deque()
        if smeta.start_pool.startswith(NS_PREFIX):
            sp_key = smeta.start_pool[len(NS_PREFIX):]
            visited_pools.add(sp_key)
            pq.append(sp_key)
        while pq:
            pk = pq.popleft()
            for nk in pool_to_nbts.get(pk, ()):
                smeta.reachable_nbts.add(nk)
                nm = nbt_metas.get(nk)
                if nm:
                    for child_pool in nm["jigsaw_pools"]:
                        if child_pool.startswith(NS_PREFIX):
                            ck = child_pool[len(NS_PREFIX):]
                            if ck not in visited_pools and ck in pool_to_nbts:
                                visited_pools.add(ck)
                                pq.append(ck)

    # 6. Boss Mega-Arena contracts (summon altar + v3_struct_arena_sealed_trim + #latexcraft:v3_boss_arenas tag)
    boss_tag_entries: set[str] = set()
    boss_tag_file = data_root / "tags" / "worldgen" / "structure" / "v3_boss_arenas.json"
    if boss_tag_file.is_file():
        try:
            bt = json.loads(read_text_no_bom(boss_tag_file, issues, "lc2-integrator", "tag:v3_boss_arenas"))
            for v in bt.get("values", []):
                boss_tag_entries.add(v["id"] if isinstance(v, dict) else str(v))
        except Exception:
            pass
    # Also scan fragments for #latexcraft:v3_boss_arenas before merge
    frag_dir = mod_root / "tools" / "v3_fragments"
    if frag_dir.is_dir():
        for fp in sorted(frag_dir.glob("lc2_*.json")):
            try:
                fd = json.loads(fp.read_text(encoding="utf-8"))
                for src_key in ("tags", "structure_tags"):
                    tmap = fd.get(src_key, {})
                    if isinstance(tmap, dict):
                        for tk, tv in tmap.items():
                            if tk in ("latexcraft:worldgen/structure/v3_boss_arenas", "v3_boss_arenas", "latexcraft:v3_boss_arenas"):
                                for v in (tv if isinstance(tv, list) else []):
                                    boss_tag_entries.add(v["id"] if isinstance(v, dict) else str(v))
            except Exception:
                pass

    boss_arena_report: dict[str, dict[str, Any]] = {}
    for arena_id, contract in BOSS_ARENA_CONTRACTS.items():
        if arena_id not in structures:
            boss_arena_report[arena_id] = {"present": False, "owner": contract["owner"]}
            continue
        smeta = structures[arena_id]
        union_blocks: set[str] = set()
        for nk in smeta.reachable_nbts:
            if nk in nbt_metas:
                union_blocks |= nbt_metas[nk]["blocks_seen"]
        has_altar = contract["altar"] in union_blocks
        has_trim = "latexcraft:v3_struct_arena_sealed_trim" in union_blocks
        in_tag = (NS_PREFIX + arena_id) in boss_tag_entries
        if not has_altar:
            issues.append(Issue("ERROR", contract["owner"], "BOSS_ALTAR", arena_id, f"Missing required summon altar block '{contract['altar']}' in arena NBT pieces"))
        if not has_trim:
            issues.append(Issue("ERROR", contract["owner"], "BOSS_ARENA_TRIM", arena_id, "Missing required 'latexcraft:v3_struct_arena_sealed_trim' perimeter blocks"))
        if not in_tag:
            issues.append(Issue("WARN", contract["owner"], "BOSS_TAG", arena_id, "Not yet listed in #latexcraft:v3_boss_arenas (tag or lc2_str_boss_* fragment)"))
        boss_arena_report[arena_id] = {
            "present": True,
            "owner": contract["owner"],
            "pieces": len(smeta.reachable_nbts),
            "has_altar": has_altar,
            "has_sealed_trim": has_trim,
            "in_v3_boss_arenas_tag": in_tag,
        }

    # 7. Sync CristelLib if requested
    synced_paths: list[str] = []
    salt_or_set_errors = [i for i in issues if i.severity == "ERROR" and i.category in ("SALT_DUPLICATE", "SALT_CROSSMOD", "SALT_RANGE", "STRUCTURE_SET", "DUPLICATE_STRUCTURE")]
    if sync_cristellib:
        if salt_or_set_errors and not force_sync:
            issues.append(Issue("ERROR", "lc2-str-balance", "CRISTELLIB_SYNC", "sync", f"Refusing --sync-cristellib due to {len(salt_or_set_errors)} salt/set error(s); fix first or pass --force"))
        else:
            p_path, t_path = sync_cristellib_configs(repo_root, sets_data)
            synced_paths = [str(p_path), str(t_path)]

    # 8. CristelLib 100% parity check
    cristel_report = audit_cristellib_parity(repo_root, sets_data, issues)

    # 9. 200x200 Chunk Worldgen Distribution Simulation
    surf_fracs, cave_fracs = compute_biome_area_fractions(data_root)
    sim_report = simulate_200x200_distribution(sets_data, structures, surf_fracs, cave_fracs)

    # Flag genuine worldgen overcrowding in 200x200 sim
    if sim_report["peak_16x16_chunk_window_eff_v3_surface"] > 4.5:
        issues.append(Issue(
            "WARN", "lc2-str-balance", "OVERCROWDING", "200x200_sim",
            f"Peak 16x16 chunk window V3 surface effective density={sim_report['peak_16x16_chunk_window_eff_v3_surface']} (> 4.5)",
        ))
    if sim_report["boss_arena_min_raw_sep_chunks"] is not None and sim_report["boss_arena_min_raw_sep_chunks"] < 12.0:
        issues.append(Issue(
            "WARN", "lc2-str-balance", "BOSS_PROXIMITY", "200x200_sim",
            f"Two Boss Mega-Arena sets placed raw candidates only {sim_report['boss_arena_min_raw_sep_chunks']} chunks apart (consider cross-set exclusion_zone)",
        ))

    # 10. Optional expected total check
    total_structures = len(structures)
    wave2_structures = sum(1 for s in structures.values() if s.is_wave2)
    legacy_structures = total_structures - wave2_structures
    if expect_total is not None and total_structures != expect_total:
        issues.append(Issue("ERROR", "lc2-str-balance", "COUNT", "structures", f"Expected {expect_total} total structures, found {total_structures} (legacy={legacy_structures}, wave2={wave2_structures})"))

    # Per-owner progress summary across the 9 Wave 2 builders
    expected_by_owner = {
        "lc2-str-small-20": 20,
        "lc2-str-medium-16": 16,
        "lc2-str-large-12": 12,
        "lc2-str-colossal-1": 3,
        "lc2-str-colossal-2": 3,
        "lc2-str-dungeons": 6,
        "lc2-str-boss-1": 2,
        "lc2-str-boss-2": 2,
        "lc2-str-boss-3": 2,
    }
    owner_progress: dict[str, dict[str, int]] = {}
    for w_name, exp_cnt in expected_by_owner.items():
        w_structs = [s for s in structures.values() if s.owner == w_name]
        w_nbts = [k for k in all_nbt_files if infer_owner(k) == w_name]
        w_errs = sum(1 for i in issues if i.owner == w_name and i.severity == "ERROR")
        w_warns = sum(1 for i in issues if i.owner == w_name and i.severity == "WARN")
        owner_progress[w_name] = {
            "structures": len(w_structs),
            "expected": exp_cnt,
            "nbts": len(w_nbts),
            "errors": w_errs,
            "warnings": w_warns,
        }

    # Tier table
    tier_table: dict[str, dict[str, Any]] = {}
    for tier, rule in TIER_RULES.items():
        rows = tier_set_spacings.get(tier, [])
        tier_table[tier] = {
            "label": rule["label"],
            "wave": rule["wave"],
            "target_spacing": list(rule["spacing"]),
            "target_separation": list(rule["separation"]),
            "sets": len(rows),
            "structures": sum(r[4] for r in rows),
            "spacing_range": [min(r[1] for r in rows), max(r[1] for r in rows)] if rows else None,
            "separation_range": [min(r[2] for r in rows), max(r[2] for r in rows)] if rows else None,
            "set_details": [{"set": r[0], "spacing": r[1], "separation": r[2], "salt": r[3], "structures": r[4]} for r in rows],
        }

    # Suggest 20 guaranteed collision-free 32-bit salts in 980_000_000..999_999_999 range
    used_all = set(salts_seen.keys()) | set(other_mod_salts.keys())
    free_salts: list[int] = []
    cand = 981_100_007
    while len(free_salts) < 20:
        if cand not in used_all:
            free_salts.append(cand)
        cand += 1_000_033

    errors = [i for i in issues if i.severity == "ERROR"]
    warnings = [i for i in issues if i.severity == "WARN"]

    return {
        "counts": {
            "total_structure_sets": len(sets_data),
            "total_structures": total_structures,
            "legacy_structures": legacy_structures,
            "wave2_structures": wave2_structures,
            "total_template_pools": len(all_pools),
            "total_nbts_on_disk": len(all_nbt_files),
            "nbts_audited": len(nbt_metas),
            "valid_biomes": len(valid_biomes),
            "unique_lc_salts": len(salts_seen),
            "cross_mod_cristellib_salts": len(other_mod_salts),
            "mc_client_jar_blocks": len(registry.mc_blocks),
            "latexcraft_blocks": len(registry.lc_blocks),
            "errors": len(errors),
            "warnings": len(warnings),
        },
        "owner_progress": owner_progress,
        "tier_table": tier_table,
        "boss_arenas": boss_arena_report,
        "cristellib_parity": cristel_report,
        "synced_cristellib_paths": synced_paths,
        "simulation_200x200": sim_report,
        "suggested_free_salts": free_salts,
        "issues": [
            {
                "severity": i.severity,
                "owner": i.owner,
                "category": i.category,
                "subject": i.subject,
                "message": i.message,
            }
            for i in issues
        ],
    }


def print_report(report: dict[str, Any], owner_filter: str | None = None) -> None:
    c = report["counts"]
    print("=" * 84)
    print("LATEXCRAFT V3 STRUCTURE WORLDGEN BALANCE & CRISTELLIB PARITY AUDIT")
    print("=" * 84)
    print(
        f"Structures: {c['total_structures']} total ({c['legacy_structures']} legacy + {c['wave2_structures']} Wave 2) | "
        f"Sets: {c['total_structure_sets']} | Pools: {c['total_template_pools']} | "
        f"NBTs: {c['nbts_audited']}/{c['total_nbts_on_disk']} audited"
    )
    print(
        f"Registries: {c['latexcraft_blocks']} LatexCraft blocks, {c['mc_client_jar_blocks']} MC 26.4 vanilla blocks, "
        f"{c['valid_biomes']} biomes | Salts: {c['unique_lc_salts']} LC vs {c['cross_mod_cristellib_salts']} cross-mod"
    )
    cp = report["cristellib_parity"]
    print(
        f"CristelLib Parity: {'PASS' if cp['pass'] else 'FAIL'} "
        f"(placement_sets={cp['placement_sets']}, toggle_sets={cp['toggle_sets']}, enabled_structures={cp['toggle_structures']})"
    )
    if report["synced_cristellib_paths"]:
        print(f"Synced CristelLib files: {', '.join(report['synced_cristellib_paths'])}")

    print("\n--- WAVE 2 BUILDER PROGRESS (Target: 66 new structures -> 206 total) ---")
    print(f"{'Worker':<20} {'Structs':>9} {'NBTs':>6} {'Errors':>7} {'Warns':>6}")
    for w, info in report["owner_progress"].items():
        mark = "OK" if info["structures"] == info["expected"] and info["errors"] == 0 else ""
        print(f"{w:<20} {info['structures']:>4}/{info['expected']:<4} {info['nbts']:>6} {info['errors']:>7} {info['warnings']:>6}  {mark}")

    print("\n--- TIER SPACING & 200x200 CHUNK DISTRIBUTION SIMULATION (3,200 x 3,200 blocks) ---")
    print(f"{'Tier':<24} {'Sets':>4} {'Str':>4} {'Spacing':>10} {'Sep':>8} {'Raw200':>7} {'Eff200':>7} {'AvgDist':>10}")
    sim_tiers = report["simulation_200x200"]["tiers"]
    for tkey, tinfo in report["tier_table"].items():
        if tinfo["sets"] == 0 and tinfo["wave"] == 1:
            continue
        sp = f"{tinfo['spacing_range'][0]}-{tinfo['spacing_range'][1]}" if tinfo["spacing_range"] else "-"
        sep = f"{tinfo['separation_range'][0]}-{tinfo['separation_range'][1]}" if tinfo["separation_range"] else "-"
        st = sim_tiers[tkey]
        avg_b = f"{int(st['effective_avg_spacing_blocks'])}b" if st["effective_avg_spacing_blocks"] else "-"
        print(
            f"{tinfo['label']:<24} {tinfo['sets']:>4} {tinfo['structures']:>4} {sp:>10} {sep:>8} "
            f"{st['mean_raw_candidates_200x200']:>7.1f} {st['mean_biome_weighted_spawns_200x200']:>7.1f} {avg_b:>10}"
        )

    sim = report["simulation_200x200"]
    print(
        f"200x200 Combined: all_eff={sim['total_all_biome_weighted_200x200']:.1f}, "
        f"v3_eff={sim['total_v3_biome_weighted_200x200']:.1f} | "
        f"Peak 16x16 chunk window: all_surf={sim['peak_16x16_chunk_window_eff_all_surface']:.2f}, "
        f"v3_surf={sim['peak_16x16_chunk_window_eff_v3_surface']:.2f} | "
        f"Boss min raw sep={sim['boss_arena_min_raw_sep_chunks']} ch | "
        f"Colossal min raw sep={sim['colossal_min_raw_sep_chunks']} ch"
    )

    filtered = report["issues"]
    if owner_filter:
        filtered = [i for i in filtered if i["owner"] == owner_filter]
    errs = [i for i in filtered if i["severity"] == "ERROR"]
    warns = [i for i in filtered if i["severity"] == "WARN"]
    print(f"\n--- ISSUES ({len(errs)} ERROR, {len(warns)} WARN" + (f" for {owner_filter}" if owner_filter else "") + ") ---")
    for item in errs[:80]:
        print(f"  [ERROR] [{item['owner']}] {item['category']} | {item['subject']}: {item['message']}")
    if len(errs) > 80:
        print(f"  ... and {len(errs) - 80} more ERROR(s)")
    for item in warns[:40]:
        print(f"  [WARN]  [{item['owner']}] {item['category']} | {item['subject']}: {item['message']}")
    if len(warns) > 40:
        print(f"  ... and {len(warns) - 40} more WARN(s)")
    print("=" * 84)


def main() -> int:
    ap = argparse.ArgumentParser(description="LatexCraft V3 Structure Worldgen Balance & CristelLib Parity Auditor")
    ap.add_argument("--wave2-only", action="store_true", help="Only audit Wave 2 .nbt files (still runs global salt & 200x200 sim)")
    ap.add_argument("--sync-cristellib", action="store_true", help="Regenerate config/cristellib/latexcraft/*.json5 for 100%% parity")
    ap.add_argument("--force", action="store_true", help="Allow --sync-cristellib even if errors exist")
    ap.add_argument("--owner", type=str, default=None, help="Filter printed issues to a specific worker owner")
    ap.add_argument("--expect-total", type=int, default=None, help="Assert exact total structure count (e.g., 206)")
    ap.add_argument("--strict", action="store_true", help="Return non-zero exit code on ANY error")
    ap.add_argument("--json-out", type=str, default=None, help="Write detailed JSON report to path")
    args = ap.parse_args()

    mod_root, repo_root = locate_roots()
    report = run_audit(
        mod_root,
        repo_root,
        wave2_only=args.wave2_only,
        sync_cristellib=args.sync_cristellib,
        force_sync=args.force,
        expect_total=args.expect_total,
    )
    print_report(report, owner_filter=args.owner)

    if args.json_out:
        out_p = pathlib.Path(args.json_out)
        if not out_p.is_absolute():
            out_p = mod_root / out_p
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote JSON report: {out_p}")

    if args.strict and report["counts"]["errors"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
