#!/usr/bin/env python3
"""
Deterministic MC 26.4 Multi-Piece Jigsaw Large Structure Generator for LatexCraft V3 (Wave 2):
  Worker: lc2-str-large-12
  12 Handcrafted Large Structures (v3_str_lg_*), 40 Jigsaw .nbt pieces, 40 template pools,
  12 worldgen structures, 4 balanced structure_sets, 12 strict MC 26.4 chest loot tables,
  12 exclusive has_structure biome tags, and tools/v3_fragments/lc2_str_large_12.json.

All 12 Large Structures (assembled footprints 30x30 to 44x38, every piece <= 26x31x28):
  1.  v3_str_lg_rubber_steel_refinery    (42x25x24, 3 pieces) - Industrial multi-bay refinery
  2.  v3_str_lg_fanatic_monastery        (36x26x36, 4 pieces) - Cloistered gothic fanatic abbey
  3.  v3_str_lg_volcanic_slag_foundry    (44x25x24, 3 pieces) - Molten black-latex smelting fortress
  4.  v3_str_lg_sunken_aqueduct_ruins    (44x22x22, 3 pieces) - Submerged phosphor arches (fluid-logged)
  5.  v3_str_lg_hollow_tree_sanctuary    (34x29x34, 4 pieces) - Colossal living hollow-root temple
  6.  v3_str_lg_crystal_amphitheater     (38x25x38, 4 pieces) - Tiered prismatic arena & bell pavilion
  7.  v3_str_lg_ferro_garrison           (42x23x26, 3 pieces) - Fortified chrome-rubber military outpost
  8.  v3_str_lg_abyssal_dome_station     (44x23x24, 3 pieces) - Underwater reinforced glass dome complex
  9.  v3_str_lg_obsidian_spire_keep      (30x31x30, 3 pieces) - Vertical obsidian crag fortress
  10. v3_str_lg_alchemical_conservatory  (36x25x36, 4 pieces) - Domed latex-flora greenhouse & bio-hall
  11. v3_str_lg_zealot_inquisition_hall  (42x25x26, 3 pieces) - Fanatic courtroom & containment wing
  12. v3_str_lg_sovereign_viaduct        (44x26x28, 3 pieces) - Monumental arched canyon bridge

Engineering invariants enforced automatically:
  - Native MC 26.4 NBT: DataVersion = 5136, strictly lowercase 'id'/'properties' palette keys.
  - Deterministic gzip (mtime=0) and UTF-8 without BOM + LF line endings across all JSONs.
  - Deep 5+ block solid foundation skirts (y=0..4) on every piece, 0 floating blocks (6-neighbor BFS).
  - Full 3D MC 26.4 Jigsaw assembly simulation across all 4 rotations (0/90/180/270 deg) -> 0 overlaps.
  - 100% validated block IDs & blockstate properties against live assets/latexcraft/blockstates/*.json
    and Java StateDefinition rules, 0 legacy minecraft:chain, 0 boss entities in spawners/overrides,
    0 boss-exclusive items in loot tables, strict MC 26.4 'modifier' (never 'function'/'functions').
"""

from __future__ import annotations

import collections
import gzip
import io
import json
import math
import pathlib
import re
import struct
import sys
from typing import Any

DATA_VERSION = 5136  # MC 26.4 world_version

MOD_ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO_ROOT = MOD_ROOT.parents[2]
RES_ROOT = MOD_ROOT / "src" / "main" / "resources"
DATA_ROOT = RES_ROOT / "data" / "latexcraft"
ASSETS_ROOT = RES_ROOT / "assets" / "latexcraft"
FRAGMENTS_DIR = MOD_ROOT / "tools" / "v3_fragments"

# ---------------------------------------------------------------------------
# Minimal Deterministic Big-Endian Binary NBT Writer (MC 26.4 Native)
# ---------------------------------------------------------------------------

TAG_END = 0
TAG_BYTE = 1
TAG_SHORT = 2
TAG_INT = 3
TAG_LONG = 4
TAG_FLOAT = 5
TAG_DOUBLE = 6
TAG_BYTE_ARRAY = 7
TAG_STRING = 8
TAG_LIST = 9
TAG_COMPOUND = 10
TAG_INT_ARRAY = 11
TAG_LONG_ARRAY = 12


class NbtTag:
    __slots__ = ("tag_type", "value")

    def __init__(self, tag_type: int, value: Any) -> None:
        self.tag_type = tag_type
        self.value = value


def nbt_byte(v: int) -> NbtTag:
    return NbtTag(TAG_BYTE, int(v))


def nbt_short(v: int) -> NbtTag:
    return NbtTag(TAG_SHORT, int(v))


def nbt_int(v: int) -> NbtTag:
    return NbtTag(TAG_INT, int(v))


def nbt_str(v: str) -> NbtTag:
    return NbtTag(TAG_STRING, str(v))


def nbt_list(elem_type: int, items: list[NbtTag]) -> NbtTag:
    return NbtTag(TAG_LIST, (elem_type, items))


def nbt_compound(mapping: dict[str, NbtTag]) -> NbtTag:
    return NbtTag(TAG_COMPOUND, mapping)


def _write_str(out: bytearray, s: str) -> None:
    b = s.encode("utf-8")
    out.extend(struct.pack(">H", len(b)))
    out.extend(b)


def _write_payload(out: bytearray, tag: NbtTag) -> None:
    t = tag.tag_type
    v = tag.value
    if t == TAG_BYTE:
        out.extend(struct.pack(">b", v))
    elif t == TAG_SHORT:
        out.extend(struct.pack(">h", v))
    elif t == TAG_INT:
        out.extend(struct.pack(">i", v))
    elif t == TAG_LONG:
        out.extend(struct.pack(">q", v))
    elif t == TAG_FLOAT:
        out.extend(struct.pack(">f", v))
    elif t == TAG_DOUBLE:
        out.extend(struct.pack(">d", v))
    elif t == TAG_STRING:
        _write_str(out, v)
    elif t == TAG_LIST:
        elem_type, items = v
        out.append(elem_type if items else elem_type)
        out.extend(struct.pack(">i", len(items)))
        for item in items:
            assert item.tag_type == elem_type
            _write_payload(out, item)
    elif t == TAG_COMPOUND:
        for k, child in v.items():
            out.append(child.tag_type)
            _write_str(out, k)
            _write_payload(out, child)
        out.append(TAG_END)
    else:
        raise ValueError(f"Unsupported NBT tag type: {t}")


def encode_nbt_gzip(root_compound: dict[str, NbtTag]) -> bytes:
    out = bytearray()
    out.append(TAG_COMPOUND)
    _write_str(out, "")
    _write_payload(out, nbt_compound(root_compound))
    bio = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=bio, mtime=0) as gz:
        gz.write(bytes(out))
    return bio.getvalue()


def write_json_utf8(path: pathlib.Path, obj: Any, *, sort_keys: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=sort_keys) + "\n"
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


# ---------------------------------------------------------------------------
# Block Classification Constants (100% Verified Against Java Source)
# ---------------------------------------------------------------------------

DIR_DELTA: dict[str, tuple[int, int, int]] = {
    "north": (0, 0, -1),
    "south": (0, 0, 1),
    "east": (1, 0, 0),
    "west": (-1, 0, 0),
    "up": (0, 1, 0),
    "down": (0, -1, 0),
}

OPPOSITE_DIR: dict[str, str] = {
    "north": "south",
    "south": "north",
    "east": "west",
    "west": "east",
    "up": "down",
    "down": "up",
}

CW_DIR: dict[str, str] = {"north": "east", "east": "south", "south": "west", "west": "north"}

PERP_DIRS: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
    "north": ((-1, 0, 0), (1, 0, 0)),
    "south": ((1, 0, 0), (-1, 0, 0)),
    "east": ((0, 0, -1), (0, 0, 1)),
    "west": ((0, 0, 1), (0, 0, -1)),
}

ALLOWED_VANILLA_BLOCKS: set[str] = {
    "minecraft:air",
    "minecraft:structure_void",
    "minecraft:jigsaw",
    "minecraft:chest",
    "minecraft:spawner",
    "minecraft:water",
    "minecraft:iron_chain",
    "minecraft:iron_bars",
    "minecraft:soul_lantern",
    "minecraft:lantern",
    "minecraft:bookshelf",
    "minecraft:cauldron",
    "minecraft:anvil",
    "minecraft:blast_furnace",
    "minecraft:smithing_table",
    "minecraft:brewing_stand",
    "minecraft:crafting_table",
    "minecraft:lever",
    "minecraft:obsidian",
    "minecraft:crying_obsidian",
    "minecraft:deepslate_bricks",
    "minecraft:polished_blackstone_bricks",
    "minecraft:amethyst_block",
    "minecraft:tinted_glass",
    "minecraft:moss_block",
    "minecraft:gravel",
    "minecraft:sea_lantern",
}

AQUATIC_DECOR_IDS: set[str] = {
    "latexcraft:v3_decor_jelly_lantern",
    "latexcraft:v3_decor_abyssal_sonar_buoy",
    "latexcraft:v3_decor_sunken_anchor_pillar",
    "latexcraft:v3_decor_tide_brazier",
}

WALL_MOUNTED_DECOR_IDS: set[str] = {
    "latexcraft:v3_decor_wall_sconce_molten",
    "latexcraft:v3_decor_wall_sconce_biolum",
    "latexcraft:v3_decor_pressure_gauge_panel",
    "latexcraft:v3_decor_vent_fan_louver",
    "latexcraft:v3_decor_emergency_shutoff_lever",
}

HANGING_DECOR_IDS: set[str] = {
    "latexcraft:v3_decor_chain_censer",
    "latexcraft:v3_decor_suspended_cage_lantern",
    "latexcraft:v3_decor_bone_rubber_chandelier",
    "latexcraft:v3_decor_hanging_hook_rack",
}

V3_WALL_BLOCKS: set[str] = {
    "latexcraft:v3_struct_vulcanized_ashlar_wall",
    "latexcraft:v3_struct_temple_monolith_wall",
    "latexcraft:v3_struct_ribbed_bulkhead_wall",
    "latexcraft:v3_struct_sunken_phosphor_wall",
    "latexcraft:v3_struct_obsidian_fortress_wall",
    "latexcraft:vulcanized_basalt_wall",
}

BAR_BLOCKS: set[str] = {
    "latexcraft:steel_prison_bars",
    "latexcraft:rubber_prison_bars",
    "latexcraft:latex_prison_bars",
    "latexcraft:industrial_steel_railing",
    "minecraft:iron_bars",
}

PILLAR_AXIS_BLOCKS: set[str] = {
    "latexcraft:v3_struct_fluted_temple_column",
    "latexcraft:v3_struct_hazard_steel_girder",
    "latexcraft:v3_struct_citadel_reinforced_column",
    "latexcraft:v3_struct_abyssal_sanctuary_pillar",
    "latexcraft:v3_struct_caldera_arena_pillar",
    "latexcraft:industrial_steel_pillar",
    "latexcraft:vulcanized_basalt_pillar",
    "latexcraft:banyan_rubber_log",
    "latexcraft:banyan_rubber_wood",
    "latexcraft:hollow_root_giant_log",
    "latexcraft:hollow_root_giant_wood",
    "latexcraft:weeping_white_latex_log",
    "latexcraft:weeping_white_latex_wood",
    "latexcraft:obsidian_spirewood_log",
    "latexcraft:obsidian_spirewood_wood",
    "latexcraft:biolum_coralwood_log",
    "latexcraft:biolum_coralwood_wood",
    "latexcraft:crystal_blossom_log",
    "latexcraft:crystal_blossom_wood",
}

PIPE_CONNECTABLE_IDS: set[str] = {
    "latexcraft:v3_decor_pressurized_pipe",
    "latexcraft:v3_decor_pressurized_pipe_straight",
    "latexcraft:v3_decor_pressurized_pipe_elbow",
    "latexcraft:v3_decor_pressurized_pipe_valve",
    "latexcraft:v3_decor_fluid_manifold_hub",
    "latexcraft:v3_decor_specimen_tube",
    "latexcraft:v3_decor_pressure_gauge_panel",
    "latexcraft:pressurized_latex_pipe",
}

FLUID_BLOCKS: set[str] = {
    "minecraft:water",
    "latexcraft:molten_latex_block",
    "latexcraft:black_liquid_latex_block",
    "latexcraft:white_liquid_latex_block",
    "latexcraft:liquid_goo_block",
}

STACKED_VERTICAL_BLOCKS: set[str] = {
    "latexcraft:v3_flora_aqua_neon_kelp",
    "latexcraft:v3_flora_aqua_phosphor_sea_fan",
    "latexcraft:v3_flora_vine_biolum_curtain",
    "latexcraft:v3_flora_vine_crystal_beaded",
    "latexcraft:v3_flora_vine_glowing_spore",
    "latexcraft:v3_flora_vine_white_silk",
    "latexcraft:banyan_rubber_aerial_root",
    "latexcraft:weeping_white_latex_vine",
}

VALID_PLANTING_SOILS: set[str] = {
    "latexcraft:dim_rubber_grass",
    "latexcraft:glossy_obsidian_turf",
    "latexcraft:latex_basin_mud",
    "latexcraft:vulcanized_cobble",
    "latexcraft:rubber_waste_rock",
    "latexcraft:citadel_slate_block",
    "latexcraft:crimson_resin_stone",
    "latexcraft:vulcanized_basalt",
    "latexcraft:metallic_rubber_shale",
    "latexcraft:striated_rubber_strata",
    "latexcraft:mossy_vulcanized_cobble",
    "latexcraft:resin_veined_slate",
    "latexcraft:pearlescent_latex_shale",
    "latexcraft:glowing_mycelium_turf",
    "latexcraft:velvet_mossy_obsidian",
    "latexcraft:mossy_rubber_slate",
    "minecraft:moss_block",
}

# Verified non-boss registered LatexCraft entities (from ModIdsV2.ENTITY_IDS)
NON_BOSS_ENTITIES: set[str] = {
    "latexcraft:goo_slime_stalker",
    "latexcraft:latex_drone",
    "latexcraft:latex_cultist",
    "latexcraft:latex_prowler",
    "latexcraft:rubber_weaver",
    "latexcraft:goo_swooper",
    "latexcraft:vulcanized_juggernaut",
    "latexcraft:spire_sentinel",
    "latexcraft:abyssal_goo_hound",
    "latexcraft:latex_manta_ray",
    "latexcraft:goo_jellyfish",
    "latexcraft:obsidian_eel_serpent",
    "latexcraft:pearlescent_nautilus",
    "latexcraft:stalactite_lurker",
    "latexcraft:crystal_golem_crawler",
    "latexcraft:cavern_spore_stalker",
    "latexcraft:basalt_burrower",
    "latexcraft:latex_tendril_horror",
    "latexcraft:velvet_lasher_polyp",
    "latexcraft:abyssal_kraken_spawn",
    "latexcraft:abyssal_angler_leviathan",
    "latexcraft:coral_mimic_crab",
    "latexcraft:amethyst_mimic_sentinel",
    "latexcraft:abyssal_seahorse_drake",
    "latexcraft:obsidian_cave_centipede",
    "latexcraft:velvet_tentacle_mimic",
    "latexcraft:crystal_mantis_stalker",
    "latexcraft:abyssal_ribbon_leviathan",
    "latexcraft:crimson_tendril_weaver",
    "latexcraft:prismatic_crystal_wraith",
    "latexcraft:geode_crystal_crab",
    "latexcraft:abyssal_magma_salamander",
    "latexcraft:velvet_spore_drifter",
    "latexcraft:obsidian_gargoyle_stalker",
    "latexcraft:luminous_koi_swimmer",
    "latexcraft:pearlescent_jelly_leviathan",
}

NON_FULL_OR_TRANSPARENT: set[str] = (
    {
        "minecraft:air",
        "minecraft:structure_void",
        "minecraft:jigsaw",
        "minecraft:chest",
        "minecraft:spawner",
        "minecraft:iron_chain",
        "minecraft:soul_lantern",
        "minecraft:lantern",
        "minecraft:lever",
        "minecraft:brewing_stand",
        "minecraft:anvil",
        "minecraft:cauldron",
        "latexcraft:v3_struct_scorched_chrome_grating",
        "latexcraft:industrial_catwalk",
        "latexcraft:drain_grate",
        "latexcraft:rubber_steel_grate",
        "latexcraft:cell_light_strip",
        "latexcraft:latex_tank_small",
    }
    | FLUID_BLOCKS
    | BAR_BLOCKS
    | V3_WALL_BLOCKS
    | STACKED_VERTICAL_BLOCKS
)


def is_full_cube_id(bid: str, props: dict[str, str] | None = None) -> bool:
    if bid in NON_FULL_OR_TRANSPARENT:
        return False
    if bid.endswith("_stairs") or bid.endswith("_door") or bid.endswith("_trapdoor") or bid.endswith("_fence") or bid.endswith("_fence_gate"):
        return False
    if bid.endswith("_slab"):
        return bool(props and props.get("type") == "double")
    if bid.startswith("latexcraft:v3_decor_") or bid.startswith("latexcraft:v3_flora_") or bid.startswith("latexcraft:v3_geo_spire_"):
        return False
    if bid.startswith("latexcraft:v3_geo_gem_") and not bid.endswith("_budding_core"):
        return False
    if bid.endswith("_leaves") or bid.endswith("_sapling"):
        return False
    return True


# ---------------------------------------------------------------------------
# PieceBuilder — Architectural Voxel & Jigsaw Helper
# ---------------------------------------------------------------------------


class PieceBuilder:
    def __init__(self, name: str, sx: int, sy: int, sz: int, *, fill_void_exterior: bool = False) -> None:
        assert 1 <= sx <= 32 and 1 <= sy <= 32 and 1 <= sz <= 32, (
            f"[{name}] Dimensions ({sx}x{sy}x{sz}) must be <= 32x32x32!"
        )
        self.name = name
        self.sx = sx
        self.sy = sy
        self.sz = sz
        self.fill_void_exterior = fill_void_exterior
        self.grid: dict[tuple[int, int, int], tuple[str, dict[str, str], dict[str, NbtTag] | None]] = {}

    def in_bounds(self, x: int, y: int, z: int) -> bool:
        return 0 <= x < self.sx and 0 <= y < self.sy and 0 <= z < self.sz

    def set(
        self,
        x: int,
        y: int,
        z: int,
        bid: str,
        props: dict[str, str] | None = None,
        be: dict[str, NbtTag] | None = None,
    ) -> None:
        if not self.in_bounds(x, y, z):
            raise IndexError(f"[{self.name}] Out of bounds ({x},{y},{z}) in ({self.sx},{self.sy},{self.sz})")
        if bid == "minecraft:chain":
            raise ValueError(f"[{self.name}] Use minecraft:iron_chain in MC 26.4!")
        if bid in ("latexcraft:latex_tree_seeds", "latexcraft:latex_tree_sapling", "latexcraft:latex_tree_fruit_block"):
            raise ValueError(f"[{self.name}] Forbidden boss-exclusive tree block {bid}")
        if bid in ("latexcraft:latex_tank_medium", "latexcraft:latex_tank_large", "latexcraft:latex_tank_giant"):
            raise ValueError(f"[{self.name}] Never place multi-column tanks in Jigsaw NBT")
        self.grid[(x, y, z)] = (bid, dict(props) if props else {}, be)

    def get(self, x: int, y: int, z: int) -> tuple[str, dict[str, str], dict[str, NbtTag] | None] | None:
        return self.grid.get((x, y, z))

    def get_id(self, x: int, y: int, z: int) -> str:
        e = self.grid.get((x, y, z))
        return e[0] if e else ("minecraft:structure_void" if self.fill_void_exterior else "minecraft:air")

    def get_props(self, x: int, y: int, z: int) -> dict[str, str]:
        e = self.grid.get((x, y, z))
        return e[1] if e else {}

    def clear(self, x: int, y: int, z: int) -> None:
        self.set(x, y, z, "minecraft:air")

    def void(self, x: int, y: int, z: int) -> None:
        self.grid.pop((x, y, z), None)

    def fill(
        self,
        x0: int,
        y0: int,
        z0: int,
        x1: int,
        y1: int,
        z1: int,
        bid: str,
        props: dict[str, str] | None = None,
    ) -> None:
        for y in range(min(y0, y1), max(y0, y1) + 1):
            for z in range(min(z0, z1), max(z0, z1) + 1):
                for x in range(min(x0, x1), max(x0, x1) + 1):
                    self.set(x, y, z, bid, props)

    def fill_air(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> None:
        self.fill(x0, y0, z0, x1, y1, z1, "minecraft:air")

    def fill_void(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> None:
        for y in range(min(y0, y1), max(y0, y1) + 1):
            for z in range(min(z0, z1), max(z0, z1) + 1):
                for x in range(min(x0, x1), max(x0, x1) + 1):
                    self.grid.pop((x, y, z), None)

    def hollow_box(
        self,
        x0: int,
        y0: int,
        z0: int,
        x1: int,
        y1: int,
        z1: int,
        wall: str,
        floor: str | None = None,
        ceiling: str | None = None,
        interior: str | None = "minecraft:air",
    ) -> None:
        for y in range(y0, y1 + 1):
            for z in range(z0, z1 + 1):
                for x in range(x0, x1 + 1):
                    on_edge = x == x0 or x == x1 or z == z0 or z == z1
                    if y == y0 and floor is not None:
                        self.set(x, y, z, floor)
                    elif y == y1 and ceiling is not None:
                        self.set(x, y, z, ceiling)
                    elif on_edge:
                        self.set(x, y, z, wall)
                    elif interior is not None:
                        self.set(x, y, z, interior)

    def foundation_skirt(
        self,
        x0: int,
        z0: int,
        x1: int,
        z1: int,
        y_top: int,
        base_rock: str,
        wall_block: str,
        floor_block: str,
        *,
        trim_block: str | None = None,
    ) -> None:
        """Builds a solid deep anti-floating foundation skirt from y=0..y_top with deck floor at y_top."""
        for y in range(0, y_top):
            blk = base_rock if y < 2 else wall_block
            self.fill(x0, y, z0, x1, y, z1, blk)
            if trim_block and y == y_top - 1:
                for x in range(x0, x1 + 1):
                    self.set(x, y, z0, trim_block)
                    self.set(x, y, z1, trim_block)
                for z in range(z0, z1 + 1):
                    self.set(x0, y, z, trim_block)
                    self.set(x1, y, z, trim_block)
        self.fill(x0, y_top, z0, x1, y_top, z1, floor_block)

    def pillar(self, x: int, y0: int, y1: int, z: int, bid: str) -> None:
        props = {"axis": "y"} if bid in PILLAR_AXIS_BLOCKS else None
        for y in range(min(y0, y1), max(y0, y1) + 1):
            self.set(x, y, z, bid, props)

    def beam_x(self, x0: int, x1: int, y: int, z: int, bid: str) -> None:
        props = {"axis": "x"} if bid in PILLAR_AXIS_BLOCKS else None
        for x in range(min(x0, x1), max(x0, x1) + 1):
            self.set(x, y, z, bid, props)

    def beam_z(self, x: int, y: int, z0: int, z1: int, bid: str) -> None:
        props = {"axis": "z"} if bid in PILLAR_AXIS_BLOCKS else None
        for z in range(min(z0, z1), max(z0, z1) + 1):
            self.set(x, y, z, bid, props)

    def stair(
        self,
        x: int,
        y: int,
        z: int,
        bid: str,
        facing: str,
        *,
        half: str = "bottom",
        shape: str = "straight",
        waterlogged: bool = False,
    ) -> None:
        self.set(
            x,
            y,
            z,
            bid,
            {"facing": facing, "half": half, "shape": shape, "waterlogged": "true" if waterlogged else "false"},
        )

    def slab(self, x: int, y: int, z: int, bid: str, slab_type: str = "bottom", *, waterlogged: bool = False) -> None:
        self.set(x, y, z, bid, {"type": slab_type, "waterlogged": "true" if waterlogged else "false"})

    def wall(self, x: int, y: int, z: int, bid: str, *, waterlogged: bool = False) -> None:
        self.set(
            x,
            y,
            z,
            bid,
            {
                "north": "none",
                "south": "none",
                "east": "none",
                "west": "none",
                "up": "true",
                "waterlogged": "true" if waterlogged else "false",
            },
        )

    def bar(self, x: int, y: int, z: int, bid: str = "latexcraft:steel_prison_bars", *, waterlogged: bool = False) -> None:
        self.set(
            x,
            y,
            z,
            bid,
            {
                "north": "false",
                "south": "false",
                "east": "false",
                "west": "false",
                "waterlogged": "true" if waterlogged else "false",
            },
        )

    def grate(self, x: int, y: int, z: int, *, waterlogged: bool = False) -> None:
        self.set(x, y, z, "latexcraft:v3_struct_scorched_chrome_grating", {"waterlogged": "true" if waterlogged else "false"})

    def pipe(self, x: int, y: int, z: int, *, pressurized: bool = True, waterlogged: bool = False) -> None:
        self.set(
            x,
            y,
            z,
            "latexcraft:v3_decor_pressurized_pipe",
            {
                "north": "false",
                "south": "false",
                "east": "false",
                "west": "false",
                "up": "false",
                "down": "false",
                "waterlogged": "true" if waterlogged else "false",
                "pressurized": "true" if pressurized else "false",
            },
        )

    def decor(
        self,
        x: int,
        y: int,
        z: int,
        bid: str,
        facing: str = "north",
        *,
        mode: int = 1,
        waterlogged: bool = False,
        latex_fluid: str = "none",
    ) -> None:
        if bid == "latexcraft:v3_decor_emergency_shutoff_lever":
            self.set(
                x,
                y,
                z,
                bid,
                {
                    "facing": facing,
                    "waterlogged": "true" if waterlogged else "false",
                    "powered": "false",
                },
            )
            return
        props: dict[str, str] = {
            "facing": facing,
            "waterlogged": "true" if waterlogged else "false",
            "mode": str(mode),
        }
        if bid in AQUATIC_DECOR_IDS:
            props["latex_fluid"] = latex_fluid
        self.set(x, y, z, bid, props)

    def leaves(self, x: int, y: int, z: int, bid: str) -> None:
        self.set(x, y, z, bid, {"distance": "1", "persistent": "true", "waterlogged": "false"})

    def fluid_log_block(
        self,
        x: int,
        y: int,
        z: int,
        bid: str,
        *,
        waterlogged: bool = False,
        latex_fluid: str = "none",
        extra: dict[str, str] | None = None,
    ) -> None:
        props: dict[str, str] = {
            "waterlogged": "true" if waterlogged else "false",
            "latex_fluid": latex_fluid,
        }
        if extra:
            props.update(extra)
        self.set(x, y, z, bid, props)

    def crystal(
        self,
        x: int,
        y: int,
        z: int,
        bid: str,
        facing: str = "up",
        *,
        waterlogged: bool = False,
        latex_fluid: str = "none",
    ) -> None:
        self.fluid_log_block(x, y, z, bid, waterlogged=waterlogged, latex_fluid=latex_fluid, extra={"facing": facing})

    def stalactite(
        self,
        x: int,
        y: int,
        z: int,
        bid: str,
        *,
        hanging: bool = True,
        waterlogged: bool = False,
        latex_fluid: str = "none",
    ) -> None:
        self.fluid_log_block(
            x,
            y,
            z,
            bid,
            waterlogged=waterlogged,
            latex_fluid=latex_fluid,
            extra={"hanging": "true" if hanging else "false"},
        )

    def machine(self, x: int, y: int, z: int, bid: str, facing: str = "north") -> None:
        if bid in ("latexcraft:curing_autoclave", "latexcraft:polymer_centrifuge"):
            self.set(x, y, z, bid, {"facing": facing, "active": "true"})
        else:
            self.set(x, y, z, bid, {"facing": facing, "lit": "true"})

    def molten(self, x: int, y: int, z: int) -> None:
        self.set(x, y, z, "latexcraft:molten_latex_block", {"level": "0"})

    def water(self, x: int, y: int, z: int) -> None:
        self.set(x, y, z, "minecraft:water", {"level": "0"})

    def black_latex(self, x: int, y: int, z: int) -> None:
        self.set(x, y, z, "latexcraft:black_liquid_latex_block", {"level": "0"})

    def white_latex(self, x: int, y: int, z: int) -> None:
        self.set(x, y, z, "latexcraft:white_liquid_latex_block", {"level": "0"})

    def framed_door(
        self,
        x: int,
        y: int,
        z: int,
        facing: str,
        door_id: str = "latexcraft:v3_decor_bulkhead_door",
        *,
        frame_block: str = "latexcraft:v3_struct_citadel_reinforced_column",
        floor_block: str | None = None,
        hinge: str = "left",
    ) -> None:
        """Places a properly framed 2-block-tall door with solid floor, flanking jambs & lintel."""
        if floor_block:
            self.set(x, y - 1, z, floor_block)
        (lx, _, lz), (rx, _, rz) = PERP_DIRS[facing]
        fprops = {"axis": "y"} if frame_block in PILLAR_AXIS_BLOCKS else None
        for dy in (0, 1):
            if self.in_bounds(x + lx, y + dy, z + lz):
                self.set(x + lx, y + dy, z + lz, frame_block, fprops)
            if self.in_bounds(x + rx, y + dy, z + rz):
                self.set(x + rx, y + dy, z + rz, frame_block, fprops)
        if self.in_bounds(x, y + 2, z):
            lprops = {"axis": "x" if facing in ("north", "south") else "z"} if frame_block in PILLAR_AXIS_BLOCKS else None
            self.set(x, y + 2, z, frame_block, lprops)
        common = {"facing": facing, "hinge": hinge, "open": "false", "powered": "false"}
        self.set(x, y, z, door_id, {**common, "half": "lower"})
        self.set(x, y + 1, z, door_id, {**common, "half": "upper"})

    def staircase(
        self,
        x0: int,
        y0: int,
        z0: int,
        steps: int,
        direction: str,
        stair_id: str,
        support_block: str,
        *,
        width: int = 1,
        clear_headroom: bool = True,
        waterlogged: bool = False,
    ) -> None:
        """Builds an ascending staircase with solid under-support and guaranteed 3-block headroom."""
        dx, _, dz = DIR_DELTA[direction]
        (px, _, pz), _ = PERP_DIRS[direction]
        for i in range(steps):
            for w in range(width):
                x = x0 + dx * i + px * w
                y = y0 + i
                z = z0 + dz * i + pz * w
                if y - 1 >= 0:
                    self.set(x, y - 1, z, support_block)
                self.stair(x, y, z, stair_id, direction, half="bottom", waterlogged=waterlogged)
                if clear_headroom:
                    for hy in (1, 2, 3):
                        if self.in_bounds(x, y + hy, z):
                            if waterlogged:
                                self.water(x, y + hy, z)
                            else:
                                self.clear(x, y + hy, z)

    def small_tank(self, x: int, y: int, z: int, facing: str, liquid: str = "black_latex", fill_mb: int = 12000) -> None:
        assert liquid in ("empty", "black_latex", "white_latex", "goo"), f"Invalid tank liquid '{liquid}'"
        be_bot = {
            "id": nbt_str("latexcraft:latex_tank_be"),
            "LiquidType": nbt_str(liquid),
            "FillAmountMb": nbt_int(fill_mb if liquid != "empty" else 0),
            "Assembled": nbt_byte(1),
            "MasterOffsetX": nbt_int(0),
            "MasterOffsetY": nbt_int(0),
            "MasterOffsetZ": nbt_int(0),
            "LocalX": nbt_int(0),
            "LocalY": nbt_int(0),
            "LocalZ": nbt_int(0),
        }
        be_top = {
            "id": nbt_str("latexcraft:latex_tank_be"),
            "LiquidType": nbt_str("empty"),
            "FillAmountMb": nbt_int(0),
            "Assembled": nbt_byte(1),
            "MasterOffsetX": nbt_int(0),
            "MasterOffsetY": nbt_int(-1),
            "MasterOffsetZ": nbt_int(0),
            "LocalX": nbt_int(0),
            "LocalY": nbt_int(1),
            "LocalZ": nbt_int(0),
        }
        self.set(x, y, z, "latexcraft:latex_tank_small", {"facing": facing, "liquid": liquid, "part": "bottom", "controller": "true"}, be_bot)
        self.set(x, y + 1, z, "latexcraft:latex_tank_small", {"facing": facing, "liquid": liquid, "part": "top", "controller": "false"}, be_top)

    def chest(self, x: int, y: int, z: int, facing: str, loot_table: str, *, waterlogged: bool = False) -> None:
        be = {"id": nbt_str("minecraft:chest"), "LootTable": nbt_str(loot_table)}
        self.set(
            x,
            y,
            z,
            "minecraft:chest",
            {"facing": facing, "type": "single", "waterlogged": "true" if waterlogged else "false"},
            be,
        )
        if self.in_bounds(x, y + 1, z):
            if waterlogged:
                self.water(x, y + 1, z)
            else:
                self.clear(x, y + 1, z)

    def spawner(self, x: int, y: int, z: int, entity_id: str, spawn_count: int = 1, max_nearby: int = 3) -> None:
        assert entity_id in NON_BOSS_ENTITIES, f"Entity '{entity_id}' not in verified non-boss allowlist!"
        assert 1 <= spawn_count <= 2 and 1 <= max_nearby <= 4
        ent = nbt_compound({"id": nbt_str(entity_id)})
        be = {
            "id": nbt_str("minecraft:mob_spawner"),
            "Delay": nbt_short(60),
            "MinSpawnDelay": nbt_short(280),
            "MaxSpawnDelay": nbt_short(560),
            "SpawnCount": nbt_short(spawn_count),
            "MaxNearbyEntities": nbt_short(max_nearby),
            "RequiredPlayerRange": nbt_short(20),
            "SpawnRange": nbt_short(4),
            "SpawnData": nbt_compound({"entity": ent}),
            "SpawnPotentials": nbt_list(
                TAG_COMPOUND,
                [nbt_compound({"data": nbt_compound({"entity": ent}), "weight": nbt_int(1)})],
            ),
        }
        self.set(x, y, z, "minecraft:spawner", None, be)

    def jigsaw(
        self,
        x: int,
        y: int,
        z: int,
        facing: str,
        *,
        name: str,
        target: str,
        pool: str,
        final_state: str,
        joint: str = "aligned",
        selection_priority: int = 0,
        placement_priority: int = 0,
    ) -> None:
        be = {
            "id": nbt_str("minecraft:jigsaw"),
            "name": nbt_str(name),
            "target": nbt_str(target),
            "pool": nbt_str(pool),
            "final_state": nbt_str(final_state),
            "joint": nbt_str(joint),
            "selection_priority": nbt_int(selection_priority),
            "placement_priority": nbt_int(placement_priority),
        }
        self.set(x, y, z, "minecraft:jigsaw", {"orientation": f"{facing}_up"}, be)

    def chain_fixture(self, x: int, y_ceil: int, z: int, chain_len: int, fixture_id: str, facing: str = "north") -> None:
        """Hangs a chain from solid ceiling y_ceil down chain_len blocks with a hanging fixture at bottom."""
        for i in range(1, chain_len + 1):
            self.set(x, y_ceil - i, z, "minecraft:iron_chain", {"axis": "y", "waterlogged": "false"})
        fy = y_ceil - chain_len - 1
        if fixture_id in ("minecraft:soul_lantern", "minecraft:lantern"):
            self.set(x, fy, z, fixture_id, {"hanging": "true", "waterlogged": "false"})
        else:
            self.decor(x, fy, z, fixture_id, facing, mode=1)

    def vine_column(
        self,
        x: int,
        y_top: int,
        z: int,
        length: int,
        bid: str,
        *,
        waterlogged: bool = False,
        latex_fluid: str = "none",
    ) -> None:
        """Places a ceiling-hanging vine column with automatic part=top|middle|bottom|single."""
        for i in range(length):
            y = y_top - i
            if length == 1:
                part = "single"
            elif i == 0:
                part = "top"
            elif i == length - 1:
                part = "bottom"
            else:
                part = "middle"
            self.fluid_log_block(x, y, z, bid, waterlogged=waterlogged, latex_fluid=latex_fluid, extra={"part": part})

    def kelp_column(
        self,
        x: int,
        y_bot: int,
        z: int,
        height: int,
        bid: str,
        *,
        waterlogged: bool = False,
        latex_fluid: str = "black_latex",
    ) -> None:
        """Places a floor-standing stacked aquatic flora column with automatic part=bottom|middle|top|single."""
        for i in range(height):
            y = y_bot + i
            if height == 1:
                part = "single"
            elif i == 0:
                part = "bottom"
            elif i == height - 1:
                part = "top"
            else:
                part = "middle"
            self.fluid_log_block(x, y, z, bid, waterlogged=waterlogged, latex_fluid=latex_fluid, extra={"part": part})

    def _connects_solid(self, x: int, y: int, z: int) -> bool:
        if not self.in_bounds(x, y, z):
            return False
        bid = self.get_id(x, y, z)
        if bid in BAR_BLOCKS or bid in V3_WALL_BLOCKS:
            return True
        return is_full_cube_id(bid, self.get_props(x, y, z))

    def solve_connections(self) -> None:
        updates = []
        for (x, y, z), (bid, props, be) in self.grid.items():
            if bid in BAR_BLOCKS:
                new_props = {
                    "north": "true" if self._connects_solid(x, y, z - 1) else "false",
                    "south": "true" if self._connects_solid(x, y, z + 1) else "false",
                    "east": "true" if self._connects_solid(x + 1, y, z) else "false",
                    "west": "true" if self._connects_solid(x - 1, y, z) else "false",
                    "waterlogged": props.get("waterlogged", "false"),
                }
                updates.append(((x, y, z), bid, new_props, be))
            elif bid in V3_WALL_BLOCKS:
                n = self._connects_solid(x, y, z - 1)
                s = self._connects_solid(x, y, z + 1)
                e = self._connects_solid(x + 1, y, z)
                w = self._connects_solid(x - 1, y, z)
                above = self.get_id(x, y + 1, z) not in ("minecraft:air", "minecraft:structure_void")
                straight_ns = n and s and not e and not w
                straight_ew = e and w and not n and not s
                up = above or (not straight_ns and not straight_ew)
                new_props = {
                    "north": "low" if n else "none",
                    "south": "low" if s else "none",
                    "east": "low" if e else "none",
                    "west": "low" if w else "none",
                    "up": "true" if up else "false",
                    "waterlogged": props.get("waterlogged", "false"),
                }
                updates.append(((x, y, z), bid, new_props, be))
            elif bid == "latexcraft:v3_decor_pressurized_pipe":
                new_props = {
                    "north": "true" if self.get_id(x, y, z - 1) in PIPE_CONNECTABLE_IDS else "false",
                    "south": "true" if self.get_id(x, y, z + 1) in PIPE_CONNECTABLE_IDS else "false",
                    "east": "true" if self.get_id(x + 1, y, z) in PIPE_CONNECTABLE_IDS else "false",
                    "west": "true" if self.get_id(x - 1, y, z) in PIPE_CONNECTABLE_IDS else "false",
                    "up": "true" if self.get_id(x, y + 1, z) in PIPE_CONNECTABLE_IDS else "false",
                    "down": "true" if self.get_id(x, y - 1, z) in PIPE_CONNECTABLE_IDS else "false",
                    "waterlogged": props.get("waterlogged", "false"),
                    "pressurized": props.get("pressurized", "true"),
                }
                updates.append(((x, y, z), bid, new_props, be))
        for pos, bid, new_props, be in updates:
            self.grid[pos] = (bid, new_props, be)

    def to_nbt_bytes(self) -> bytes:
        """Serializes this piece to native MC 26.4 GZIP NBT (DataVersion 5136, lowercase id/properties)."""
        self.solve_connections()
        palette_map: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}
        palette_tags: list[NbtTag] = []
        block_tags: list[NbtTag] = []

        for (x, y, z) in sorted(self.grid.keys(), key=lambda p: (p[1], p[2], p[0])):
            bid, props, be = self.grid[(x, y, z)]
            if bid == "minecraft:structure_void":
                continue
            pkey = (bid, tuple(sorted(props.items())))
            if pkey not in palette_map:
                palette_map[pkey] = len(palette_tags)
                entry: dict[str, NbtTag] = {"id": nbt_str(bid)}
                if props:
                    entry["properties"] = nbt_compound({k: nbt_str(v) for k, v in sorted(props.items())})
                palette_tags.append(nbt_compound(entry))
            state_idx = palette_map[pkey]
            bm: dict[str, NbtTag] = {
                "pos": nbt_list(TAG_INT, [nbt_int(x), nbt_int(y), nbt_int(z)]),
                "state": nbt_int(state_idx),
            }
            if be is not None:
                bm["nbt"] = nbt_compound(be)
            block_tags.append(nbt_compound(bm))

        root = {
            "DataVersion": nbt_int(DATA_VERSION),
            "size": nbt_list(TAG_INT, [nbt_int(self.sx), nbt_int(self.sy), nbt_int(self.sz)]),
            "palette": nbt_list(TAG_COMPOUND, palette_tags),
            "blocks": nbt_list(TAG_COMPOUND, block_tags),
            "entities": nbt_list(TAG_COMPOUND, []),
        }
        return encode_nbt_gzip(root)


# ===========================================================================
# STRUCTURE 1: v3_str_lg_rubber_steel_refinery (42 x 25 x 24, 3 pieces)
# Industrial multi-bay latex-steel refinery with pipes, tanks & catwalks
# ===========================================================================


def build_rubber_steel_refinery() -> dict[str, PieceBuilder]:
    loot = "latexcraft:chests/v3_str_lg_rubber_steel_refinery"
    # --- Core Distillation Bay (20 x 25 x 24) ---
    core = PieceBuilder("v3_str_lg_rubber_steel_refinery_core", 20, 25, 24)
    core.foundation_skirt(
        0, 0, 19, 23, 5,
        "latexcraft:v3_geo_rock_basalt_rubber",
        "latexcraft:v3_struct_ribbed_bulkhead",
        "latexcraft:v3_struct_chrome_deck_tile",
        trim_block="latexcraft:v3_struct_riveted_ferro_plating",
    )
    # Main industrial hall walls (y=6..18)
    core.hollow_box(
        0, 5, 0, 19, 19, 23,
        wall="latexcraft:v3_struct_ribbed_bulkhead",
        floor="latexcraft:v3_struct_chrome_deck_tile",
        ceiling="latexcraft:v3_struct_riveted_ferro_plating",
    )
    # Corner reinforced columns + vertical bays + blast windows
    for cx in (0, 19):
        for cz in (0, 6, 12, 17, 23):
            core.pillar(cx, 5, 20, cz, "latexcraft:v3_struct_citadel_reinforced_column")
    for cz in (0, 23):
        for cx in (5, 14):
            core.pillar(cx, 5, 20, cz, "latexcraft:v3_struct_citadel_reinforced_column")
        # Blast windows on North & South facades
        for x in (2, 3, 7, 8, 11, 12, 16, 17):
            for y in (8, 9, 14, 15):
                core.set(x, y, cz, "latexcraft:v3_struct_armored_blast_window")
        # Recessed LED strips along girder band y=11
        for x in (1, 4, 6, 9, 10, 13, 15, 18):
            core.set(x, 11, cz, "latexcraft:v3_struct_led_strip_paneling")
    # Roof superstructure: twin distillation smoke stacks + girder crane ridge (y=20..24)
    for sx_c in (5, 14):
        for dx in range(-1, 2):
            for dz in range(-1, 2):
                for y in range(20, 24):
                    if abs(dx) == 1 or abs(dz) == 1:
                        core.set(sx_c + dx, y, 11 + dz, "latexcraft:v3_struct_riveted_ferro_plating")
                    else:
                        core.clear(sx_c + dx, y, 11 + dz)
        core.set(sx_c, 20, 11, "latexcraft:v3_struct_scorched_chrome_grating", {"waterlogged": "false"})
        core.decor(sx_c - 1, 24, 11, "latexcraft:v3_decor_hazard_beacon", "west", mode=2)
        core.decor(sx_c + 1, 24, 11, "latexcraft:v3_decor_hazard_beacon", "east", mode=2)
    # Roof parapet walls
    for x in range(1, 19):
        core.wall(x, 20, 0, "latexcraft:v3_struct_ribbed_bulkhead_wall")
        core.wall(x, 20, 23, "latexcraft:v3_struct_ribbed_bulkhead_wall")
    for z in range(1, 23):
        core.wall(0, 20, z, "latexcraft:v3_struct_ribbed_bulkhead_wall")
        core.wall(19, 20, z, "latexcraft:v3_struct_ribbed_bulkhead_wall")

    # Twin central pressurized distillation columns (x=6..8, z=8..10 & x=11..13, z=13..15)
    for (vcx, vcz, fluid_blk) in ((7, 9, "black"), (12, 14, "molten")):
        core.fill(vcx - 1, 6, vcz - 1, vcx + 1, 6, vcz + 1, "latexcraft:v3_struct_riveted_ferro_plating")
        for y in range(7, 17):
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    if dx == 0 and dz == 0:
                        if fluid_blk == "molten":
                            core.molten(vcx, y, vcz)
                        else:
                            core.black_latex(vcx, y, vcz)
                    elif abs(dx) == 1 and abs(dz) == 1:
                        core.set(vcx + dx, y, vcz + dz, "latexcraft:v3_struct_citadel_reinforced_column", {"axis": "y"})
                    else:
                        core.set(vcx + dx, y, vcz + dz, "latexcraft:v3_struct_armored_blast_window")
        core.fill(vcx - 1, 17, vcz - 1, vcx + 1, 17, vcz + 1, "latexcraft:v3_struct_riveted_ferro_plating")
        core.decor(vcx, 18, vcz, "latexcraft:v3_decor_fluid_manifold_hub", "south", mode=2)

    # Overhead pressurized pipe network connecting columns to east/west walls (y=16)
    for x in range(1, 19):
        core.pipe(x, 16, 4)
        core.pipe(x, 16, 19)
    for z in range(4, 20):
        core.pipe(7, 18, z)
        core.pipe(12, 18, z)
    core.decor(7, 16, 4, "latexcraft:v3_decor_pressurized_pipe_valve", "south", mode=1)
    core.decor(12, 16, 19, "latexcraft:v3_decor_pressurized_pipe_valve", "north", mode=1)

    # Elevated catwalk mezzanine perimeter (y=12) on solid chrome deck + grating inlay
    for x in range(1, 19):
        for z in (1, 2, 3, 20, 21, 22):
            core.set(x, 12, z, "latexcraft:v3_struct_chrome_deck_tile")
        core.set(x, 12, 2, "latexcraft:v3_struct_scorched_chrome_grating", {"waterlogged": "false"})
        core.set(x, 12, 21, "latexcraft:v3_struct_scorched_chrome_grating", {"waterlogged": "false"})
        # Railings sit strictly on FULL chrome deck tiles at z=3 and z=20!
        if x not in (2, 3, 16, 17):
            core.bar(x, 13, 3, "latexcraft:industrial_steel_railing")
            core.bar(x, 13, 20, "latexcraft:industrial_steel_railing")
    # Support struts under mezzanine
    for sx_p in (4, 10, 15):
        core.pillar(sx_p, 6, 11, 3, "latexcraft:v3_struct_hazard_steel_girder")
        core.pillar(sx_p, 6, 11, 20, "latexcraft:v3_struct_hazard_steel_girder")

    # Twin staircases from ground floor (y=6) to catwalk (y=12)
    core.staircase(2, 6, 18, 7, "north", "latexcraft:v3_struct_riveted_ferro_stairs", "latexcraft:v3_struct_ribbed_bulkhead", width=2)
    core.staircase(16, 6, 5, 7, "south", "latexcraft:v3_struct_riveted_ferro_stairs", "latexcraft:v3_struct_ribbed_bulkhead", width=2)

    # Ground-floor Wave 1 refinery machinery bay + consoles + gauges
    core.machine(3, 6, 2, "latexcraft:industrial_vulcanizer", "south")
    core.machine(5, 6, 2, "latexcraft:polymer_extruder", "south")
    core.machine(10, 6, 2, "latexcraft:molten_latex_foundry", "south")
    core.machine(14, 6, 2, "latexcraft:latex_steel_infuser", "south")
    core.decor(9, 6, 21, "latexcraft:v3_decor_control_console", "north", mode=2)
    core.decor(10, 6, 21, "latexcraft:v3_decor_control_console", "north", mode=1)
    core.decor(1, 8, 5, "latexcraft:v3_decor_pressure_gauge_panel", "east", mode=1)
    core.decor(18, 8, 18, "latexcraft:v3_decor_emergency_shutoff_lever", "west")
    core.decor(1, 14, 1, "latexcraft:v3_decor_vent_fan_louver", "south", mode=2)

    # South framed grand bulkhead entry door + East/West open Jigsaw archways to wings
    core.framed_door(9, 6, 23, "north", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_citadel_reinforced_column", floor_block="latexcraft:v3_struct_chrome_deck_tile")
    core.framed_door(10, 6, 23, "north", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_citadel_reinforced_column", floor_block="latexcraft:v3_struct_chrome_deck_tile", hinge="right")

    # Carve East & West wing portals (z=10..13, y=6..10) + Jigsaw connectors at y=5
    for ex in (0, 19):
        core.fill_air(ex, 6, 10, ex, 9, 13)
        for z in (9, 14):
            core.pillar(ex, 5, 10, z, "latexcraft:v3_struct_hazard_steel_girder")
        for z in range(10, 14):
            core.set(ex, 10, z, "latexcraft:v3_struct_crimson_led_paneling")
    core.jigsaw(
        19, 5, 12, "east",
        name="latexcraft:v3_lg_refinery_east_out",
        target="latexcraft:v3_lg_refinery_east_in",
        pool="latexcraft:v3_str_lg_rubber_steel_refinery_east",
        final_state="latexcraft:v3_struct_chrome_deck_tile",
    )
    core.jigsaw(
        0, 5, 12, "west",
        name="latexcraft:v3_lg_refinery_west_out",
        target="latexcraft:v3_lg_refinery_west_in",
        pool="latexcraft:v3_str_lg_rubber_steel_refinery_west",
        final_state="latexcraft:v3_struct_chrome_deck_tile",
    )

    # Vault chests & spawner
    core.chest(9, 13, 1, "south", loot)
    core.chest(10, 13, 1, "south", loot)
    core.spawner(10, 6, 12, "latexcraft:latex_drone", 2, 3)

    # --- East Wing: Cylindrical Tank Farm & Laminator Bay (11 x 22 x 20) ---
    east = PieceBuilder("v3_str_lg_rubber_steel_refinery_east", 11, 22, 20)
    east.foundation_skirt(
        0, 0, 10, 19, 5,
        "latexcraft:v3_geo_rock_basalt_rubber",
        "latexcraft:v3_struct_ribbed_bulkhead",
        "latexcraft:v3_struct_chrome_deck_tile",
        trim_block="latexcraft:v3_struct_riveted_ferro_plating",
    )
    east.hollow_box(
        0, 5, 0, 10, 17, 19,
        wall="latexcraft:v3_struct_ribbed_bulkhead",
        floor="latexcraft:v3_struct_chrome_deck_tile",
        ceiling="latexcraft:v3_struct_riveted_ferro_plating",
    )
    for cx in (0, 10):
        for cz in (0, 9, 19):
            east.pillar(cx, 5, 18, cz, "latexcraft:v3_struct_citadel_reinforced_column")
    for z in (3, 4, 14, 15):
        for y in (8, 9, 13, 14):
            east.set(10, y, z, "latexcraft:v3_struct_armored_blast_window")
    for x in range(1, 10):
        east.wall(x, 18, 0, "latexcraft:v3_struct_ribbed_bulkhead_wall")
        east.wall(x, 18, 19, "latexcraft:v3_struct_ribbed_bulkhead_wall")
    for z in range(1, 19):
        east.wall(10, 18, z, "latexcraft:v3_struct_ribbed_bulkhead_wall")
    # Cylindrical Tank Farm (4 rotation-invariant small tanks + pipe manifolds)
    for tz, liq in ((3, "black_latex"), (6, "white_latex"), (13, "goo"), (16, "black_latex")):
        east.small_tank(7, 6, tz, "west", liq, 14000)
        east.pipe(7, 8, tz)
        east.pipe(7, 9, tz)
    for tz in range(3, 17):
        east.pipe(7, 10, tz)
    east.decor(7, 10, 10, "latexcraft:v3_decor_fluid_manifold_hub", "west", mode=2)
    east.machine(4, 6, 3, "latexcraft:steel_rubber_laminator", "south")
    east.decor(4, 6, 16, "latexcraft:v3_decor_specimen_tube", "north", mode=2)
    east.decor(9, 8, 10, "latexcraft:v3_decor_pressure_gauge_panel", "west", mode=2)
    east.decor(9, 8, 11, "latexcraft:v3_decor_emergency_shutoff_lever", "west")
    # Mezzanine balcony + stairs
    east.fill(1, 11, 1, 5, 11, 7, "latexcraft:v3_struct_chrome_deck_tile")
    for z in range(1, 8):
        east.bar(5, 12, z, "latexcraft:industrial_steel_railing")
    east.staircase(2, 6, 14, 6, "north", "latexcraft:v3_struct_riveted_ferro_stairs", "latexcraft:v3_struct_ribbed_bulkhead")
    east.chest(2, 12, 2, "south", loot)
    east.spawner(5, 6, 10, "latexcraft:vulcanized_juggernaut", 1, 2)
    # West portal connecting back to core (z=8..11, jigsaw at (0,5,10))
    east.fill_air(0, 6, 8, 0, 9, 11)
    east.set(0, 10, 8, "latexcraft:v3_struct_crimson_led_paneling")
    east.set(0, 10, 9, "latexcraft:v3_struct_crimson_led_paneling")
    east.set(0, 10, 10, "latexcraft:v3_struct_crimson_led_paneling")
    east.set(0, 10, 11, "latexcraft:v3_struct_crimson_led_paneling")
    east.jigsaw(
        0, 5, 10, "west",
        name="latexcraft:v3_lg_refinery_east_in",
        target="minecraft:empty",
        pool="minecraft:empty",
        final_state="latexcraft:v3_struct_chrome_deck_tile",
    )

    # --- West Wing: Centrifuge, Autoclave & Loading Bay (11 x 22 x 20) ---
    west = PieceBuilder("v3_str_lg_rubber_steel_refinery_west", 11, 22, 20)
    west.foundation_skirt(
        0, 0, 10, 19, 5,
        "latexcraft:v3_geo_rock_basalt_rubber",
        "latexcraft:v3_struct_ribbed_bulkhead",
        "latexcraft:v3_struct_chrome_deck_tile",
        trim_block="latexcraft:v3_struct_riveted_ferro_plating",
    )
    west.hollow_box(
        0, 5, 0, 10, 17, 19,
        wall="latexcraft:v3_struct_ribbed_bulkhead",
        floor="latexcraft:v3_struct_chrome_deck_tile",
        ceiling="latexcraft:v3_struct_riveted_ferro_plating",
    )
    for cx in (0, 10):
        for cz in (0, 9, 19):
            west.pillar(cx, 5, 18, cz, "latexcraft:v3_struct_citadel_reinforced_column")
    for z in (3, 4, 14, 15):
        for y in (8, 9, 13, 14):
            west.set(0, y, z, "latexcraft:v3_struct_armored_blast_window")
    for x in range(1, 10):
        west.wall(x, 18, 0, "latexcraft:v3_struct_ribbed_bulkhead_wall")
        west.wall(x, 18, 19, "latexcraft:v3_struct_ribbed_bulkhead_wall")
    for z in range(1, 19):
        west.wall(0, 18, z, "latexcraft:v3_struct_ribbed_bulkhead_wall")
    # Processing machines & loading gantry
    west.machine(3, 6, 3, "latexcraft:polymer_centrifuge", "east")
    west.machine(3, 6, 6, "latexcraft:curing_autoclave", "east")
    west.machine(3, 6, 15, "latexcraft:vacuum_latex_condenser", "east")
    west.decor(5, 6, 16, "latexcraft:v3_decor_control_console", "north", mode=1)
    west.decor(1, 12, 10, "latexcraft:v3_decor_vent_fan_louver", "east", mode=2)
    west.decor(2, 18, 9, "latexcraft:v3_decor_hazard_beacon", "west", mode=2)
    west.chain_fixture(5, 17, 10, 2, "latexcraft:v3_decor_hanging_hook_rack", "east")
    west.framed_door(0, 6, 10, "east", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_citadel_reinforced_column", floor_block="latexcraft:v3_struct_chrome_deck_tile")
    west.chest(7, 6, 2, "south", loot)
    west.spawner(6, 6, 12, "latexcraft:spire_sentinel", 1, 2)
    # East portal connecting to core (z=8..11, jigsaw at (10,5,10))
    west.fill_air(10, 6, 8, 10, 9, 11)
    for z in range(8, 12):
        west.set(10, 10, z, "latexcraft:v3_struct_crimson_led_paneling")
    west.jigsaw(
        10, 5, 10, "east",
        name="latexcraft:v3_lg_refinery_west_in",
        target="minecraft:empty",
        pool="minecraft:empty",
        final_state="latexcraft:v3_struct_chrome_deck_tile",
    )
    return {"core": core, "east": east, "west": west}


# ===========================================================================
# STRUCTURE 2: v3_str_lg_fanatic_monastery (36 x 26 x 36, 4-piece 2x2 Quad)
# Cloistered fanatic abbey with gothic arches, rose windows, dormitory & reliquary
# ===========================================================================


def build_fanatic_monastery() -> dict[str, PieceBuilder]:
    loot = "latexcraft:chests/v3_str_lg_fanatic_monastery"
    pieces: dict[str, PieceBuilder] = {}
    for q in ("nw", "ne", "sw", "se"):
        h = 26 if q in ("nw", "ne") else 22
        p = PieceBuilder(f"v3_str_lg_fanatic_monastery_{q}", 18, h, 18)
        p.foundation_skirt(
            0, 0, 17, 17, 5,
            "latexcraft:v3_geo_rock_rough_vulcanized",
            "latexcraft:v3_struct_vulcanized_ashlar_bricks",
            "latexcraft:v3_struct_temple_flagstone_paving",
            trim_block="latexcraft:v3_struct_temple_monolith_block",
        )
        pieces[q] = p

    # --- NW: Abbey Nave & West Rose-Window Facade (18x26x18) ---
    nw = pieces["nw"]
    nw.hollow_box(
        0, 5, 0, 17, 18, 17,
        wall="latexcraft:v3_struct_vulcanized_ashlar_bricks",
        floor="latexcraft:v3_struct_temple_flagstone_paving",
        ceiling="latexcraft:v3_struct_temple_monolith_block",
    )
    # Open east side to NE choir & south archway to SW cloister
    nw.fill_air(17, 6, 3, 17, 15, 14)
    nw.fill_air(6, 6, 17, 11, 10, 17)
    # Gothic pointed rib arches across nave
    for rx in (4, 10, 16):
        nw.pillar(rx, 6, 14, 1, "latexcraft:v3_struct_fluted_temple_column")
        nw.pillar(rx, 6, 14, 16, "latexcraft:v3_struct_fluted_temple_column")
        for z in range(2, 16):
            nw.set(rx, 17, z, "latexcraft:v3_struct_gothic_arch_trim")
        nw.set(rx, 17, 8, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        nw.set(rx, 17, 9, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        nw.chain_fixture(rx, 17, 9, 3, "latexcraft:v3_decor_chain_censer", "east")
    # West facade rose window & gothic entry portal
    for y in range(11, 16):
        for z in range(6, 12):
            nw.set(0, y, z, "latexcraft:v3_struct_carved_fanatic_relief_bricks")
    for y in (12, 13, 14):
        for z in (7, 8, 9, 10):
            nw.decor(0, y, z, "latexcraft:v3_decor_rose_window", "west", mode=1)
    nw.framed_door(0, 6, 8, "east", "latexcraft:obsidian_spirewood_door", frame_block="latexcraft:v3_struct_fluted_temple_column", floor_block="latexcraft:v3_struct_temple_flagstone_paving")
    nw.framed_door(0, 6, 9, "east", "latexcraft:obsidian_spirewood_door", frame_block="latexcraft:v3_struct_fluted_temple_column", floor_block="latexcraft:v3_struct_temple_flagstone_paving", hinge="right")
    # Pitched gothic nave roof (y=19..24)
    for step in range(6):
        y = 19 + step
        z_a, z_b = step, 17 - step
        for x in range(0, 18):
            nw.stair(x, y, z_a, "latexcraft:v3_struct_vulcanized_ashlar_stairs", "south")
            nw.stair(x, y, z_b, "latexcraft:v3_struct_vulcanized_ashlar_stairs", "north")
            if z_a + 1 <= z_b - 1:
                nw.fill(x, y, z_a + 1, x, y, z_b - 1, "latexcraft:v3_struct_temple_monolith_block")
    # Carpet runner, lectern, braziers
    for x in range(2, 17):
        nw.decor(x, 6, 8, "latexcraft:v3_decor_velvet_altar_carpet", "east", mode=1)
        nw.decor(x, 6, 9, "latexcraft:v3_decor_velvet_altar_carpet", "east", mode=1)
    for x in (4, 10, 15):
        nw.decor(x, 6, 5, "latexcraft:v3_decor_obsidian_brazier_crimson", "south", mode=1)
        nw.decor(x, 6, 12, "latexcraft:v3_decor_obsidian_brazier_crimson", "north", mode=1)
    nw.decor(12, 6, 7, "latexcraft:v3_decor_ornate_temple_lectern", "west", mode=1)
    nw.decor(2, 9, 1, "latexcraft:v3_decor_wall_sconce_molten", "south", mode=1)
    nw.decor(14, 9, 1, "latexcraft:v3_decor_wall_sconce_molten", "south", mode=1)
    nw.spawner(8, 6, 8, "latexcraft:latex_cultist", 2, 3)
    # Outgoing Jigsaw East (-> NE) and South (-> SW)
    nw.jigsaw(17, 5, 9, "east", name="latexcraft:v3_lg_monastery_nw_e", target="latexcraft:v3_lg_monastery_ne_w", pool="latexcraft:v3_str_lg_fanatic_monastery_ne", final_state="latexcraft:v3_struct_temple_flagstone_paving")
    nw.jigsaw(9, 5, 17, "south", name="latexcraft:v3_lg_monastery_nw_s", target="latexcraft:v3_lg_monastery_sw_n", pool="latexcraft:v3_str_lg_fanatic_monastery_sw", final_state="latexcraft:v3_struct_temple_flagstone_paving")

    # --- NE: Reliquary Chapel & Belfry Spire Tower (18x26x18) ---
    ne = pieces["ne"]
    ne.hollow_box(
        0, 5, 0, 17, 18, 17,
        wall="latexcraft:v3_struct_vulcanized_ashlar_bricks",
        floor="latexcraft:v3_struct_temple_flagstone_paving",
        ceiling="latexcraft:v3_struct_temple_monolith_block",
    )
    ne.fill_air(0, 6, 3, 0, 15, 14)
    ne.fill_air(6, 6, 17, 11, 10, 17)
    # Raised Reliquary Sanctum dais (x=9..15, z=4..13, y=6)
    ne.fill(9, 6, 4, 15, 6, 13, "latexcraft:v3_struct_molten_grouted_temple_bricks")
    for z in range(5, 13):
        ne.stair(8, 6, z, "latexcraft:v3_struct_temple_monolith_stairs", "east")
    ne.decor(13, 7, 8, "latexcraft:v3_decor_fanatic_effigy_statue", "west", mode=1)
    ne.decor(13, 7, 9, "latexcraft:v3_decor_ancient_seal_monolith", "west", mode=2)
    ne.decor(11, 7, 5, "latexcraft:v3_decor_emissive_rune_pedestal", "south", mode=2)
    ne.decor(11, 7, 12, "latexcraft:v3_decor_emissive_rune_pedestal", "north", mode=2)
    ne.decor(14, 7, 5, "latexcraft:v3_decor_cracked_vault_lockbox", "west", mode=1)
    ne.chest(14, 7, 11, "west", loot)
    ne.chest(14, 7, 6, "west", loot)
    # East rose window behind altar
    for y in (10, 11, 12):
        for z in (7, 8, 9, 10):
            ne.decor(17, y, z, "latexcraft:v3_decor_rose_window", "east", mode=1)
    # Belfry Spire rising to y=25 over NE corner (x=8..16, z=1..9)
    ne.hollow_box(8, 18, 1, 16, 24, 9, wall="latexcraft:v3_struct_temple_monolith_block", floor="latexcraft:v3_struct_temple_flagstone_paving", ceiling="latexcraft:v3_struct_gothic_arch_trim")
    for bz in (4, 5, 6):
        ne.fill_air(8, 20, bz, 8, 22, bz)
        ne.fill_air(16, 20, bz, 16, 22, bz)
    for bx in (11, 12, 13):
        ne.fill_air(bx, 20, 1, bx, 22, 1)
        ne.fill_air(bx, 20, 9, bx, 22, 9)
    ne.decor(12, 19, 5, "latexcraft:v3_decor_crystal_resonance_bell", "west", mode=2)
    for cx in (8, 16):
        for cz in (1, 9):
            ne.set(cx, 25, cz, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    ne.set(12, 25, 5, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle", {"waterlogged": "false", "latex_fluid": "none"})
    # Staircase up to gallery & belfry hatch
    ne.staircase(2, 6, 2, 7, "east", "latexcraft:v3_struct_vulcanized_ashlar_stairs", "latexcraft:v3_struct_vulcanized_ashlar_bricks")
    ne.fill(9, 12, 1, 16, 12, 3, "latexcraft:v3_struct_temple_flagstone_paving")
    ne.staircase(15, 13, 2, 6, "west", "latexcraft:v3_struct_vulcanized_ashlar_stairs", "latexcraft:v3_struct_temple_monolith_block")
    ne.fill_air(9, 18, 2, 10, 18, 3)
    ne.spawner(5, 6, 9, "latexcraft:obsidian_gargoyle_stalker", 1, 2)
    # Incoming Jigsaw West (<- NW), Outgoing Jigsaw South (-> SE)
    ne.jigsaw(0, 5, 9, "west", name="latexcraft:v3_lg_monastery_ne_w", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_temple_flagstone_paving")
    ne.jigsaw(9, 5, 17, "south", name="latexcraft:v3_lg_monastery_ne_s", target="latexcraft:v3_lg_monastery_se_n", pool="latexcraft:v3_str_lg_fanatic_monastery_se", final_state="latexcraft:v3_struct_temple_flagstone_paving")

    # --- SW: Cloister Arcade & Courtyard Garden (18x22x18) ---
    sw = pieces["sw"]
    # Outer perimeter walls on West & South, covered cloister walk around open courtyard
    sw.hollow_box(0, 5, 0, 17, 13, 17, wall="latexcraft:v3_struct_vulcanized_ashlar_bricks", floor="latexcraft:v3_struct_temple_flagstone_paving", ceiling=None)
    sw.fill_air(6, 6, 0, 11, 10, 0)  # North arch to NW nave
    sw.fill_air(17, 6, 4, 17, 10, 13)  # East arch to SE dormitory
    # Open sky cloister courtyard at x=5..15, z=5..13; roofed colonnade on outer belt
    for x in range(0, 18):
        for z in range(0, 18):
            if not (6 <= x <= 14 and 5 <= z <= 13):
                sw.set(x, 12, z, "latexcraft:v3_struct_temple_monolith_block")
                if x in (0, 5, 15, 17) or z in (0, 4, 14, 17):
                    sw.wall(x, 13, z, "latexcraft:v3_struct_vulcanized_ashlar_wall")
    for cx in (5, 10, 15):
        for cz in (4, 14):
            sw.pillar(cx, 6, 11, cz, "latexcraft:v3_struct_fluted_temple_column")
    # Courtyard offering basin & moss garden beds
    sw.fill(8, 5, 7, 12, 5, 11, "latexcraft:glossy_obsidian_turf")
    sw.set(10, 5, 9, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    sw.decor(10, 6, 9, "latexcraft:v3_decor_ritual_offering_basin", "north", mode=2)
    for (fx, fz) in ((8, 7), (12, 7), (8, 11), (12, 11)):
        sw.fluid_log_block(fx, 6, fz, "latexcraft:v3_flora_fern_crimson")
    # South & West gothic exterior detailing on SW cloister and SE dormitory
    for x in (3, 7, 13):
        sw.pillar(x, 5, 13, 17, "latexcraft:v3_struct_fluted_temple_column")
    for x in (4, 5, 9, 10, 14, 15):
        sw.decor(x, 9, 17, "latexcraft:v3_decor_rose_window", "south", mode=1)
        sw.set(x, 11, 17, "latexcraft:v3_struct_gothic_arch_trim")
    sw.decor(2, 6, 9, "latexcraft:v3_decor_fanatic_banner_totem", "east", mode=1)
    sw.decor(2, 6, 15, "latexcraft:v3_decor_ornate_temple_lectern", "north", mode=1)
    sw.chest(2, 6, 2, "south", loot)
    sw.jigsaw(9, 5, 0, "north", name="latexcraft:v3_lg_monastery_sw_n", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_temple_flagstone_paving")

    # --- SE: Dormitory, Refectory & Upper Scripture Gallery (18x22x18) ---
    se = pieces["se"]
    se.hollow_box(
        0, 5, 0, 17, 17, 17,
        wall="latexcraft:v3_struct_vulcanized_ashlar_bricks",
        floor="latexcraft:v3_struct_temple_flagstone_paving",
        ceiling="latexcraft:v3_struct_temple_monolith_block",
    )
    se.fill_air(6, 6, 0, 11, 10, 0)  # North arch to NE reliquary
    se.fill_air(0, 6, 4, 0, 10, 13)  # West arch to SW cloister
    # Second-floor dormitory deck at y=11 + staircase
    se.fill(1, 11, 1, 16, 11, 16, "latexcraft:obsidian_spirewood_planks")
    se.staircase(3, 6, 12, 6, "east", "latexcraft:obsidian_spirewood_stairs", "latexcraft:v3_struct_vulcanized_ashlar_bricks", width=2)
    se.fill_air(3, 11, 12, 9, 11, 13)
    # Dormitory cell partitions on upper floor
    for px in (6, 11):
        for y in range(12, 16):
            for z in range(1, 8):
                se.set(px, y, z, "latexcraft:v3_struct_carved_fanatic_relief_bricks")
        se.framed_door(px, 12, 4, "east", "latexcraft:obsidian_spirewood_door", frame_block="latexcraft:v3_struct_fluted_temple_column", floor_block="latexcraft:obsidian_spirewood_planks")
    se.chain_fixture(14, 17, 10, 2, "latexcraft:v3_decor_suspended_cage_lantern", "west")
    se.chain_fixture(9, 11, 6, 1, "latexcraft:v3_decor_suspended_cage_lantern", "south")
    # South gothic facade pilasters, rose windows & crimson relief trim on SE wing
    for x in (0, 5, 11, 17):
        se.pillar(x, 5, 18, 17, "latexcraft:v3_struct_fluted_temple_column")
    for x in (2, 3, 7, 8, 9, 13, 14):
        se.decor(x, 8, 17, "latexcraft:v3_decor_rose_window", "south", mode=1)
        se.decor(x, 14, 17, "latexcraft:v3_decor_rose_window", "south", mode=1)
        se.set(x, 11, 17, "latexcraft:v3_struct_molten_grouted_temple_bricks")
    se.decor(16, 8, 9, "latexcraft:v3_decor_wall_sconce_molten", "west", mode=1)
    se.decor(16, 14, 9, "latexcraft:v3_decor_wall_sconce_molten", "west", mode=1)
    # Sloped gable roof y=18..21
    for step in range(4):
        y = 18 + step
        for z in range(0, 18):
            se.stair(step, y, z, "latexcraft:v3_struct_vulcanized_ashlar_stairs", "east")
            se.stair(17 - step, y, z, "latexcraft:v3_struct_vulcanized_ashlar_stairs", "west")
        se.fill(step + 1, y, 0, 16 - step, y, 17, "latexcraft:v3_struct_temple_monolith_block")
    se.chest(14, 12, 2, "south", loot)
    se.chest(14, 6, 15, "north", loot)
    se.spawner(12, 6, 8, "latexcraft:latex_prowler", 2, 3)
    se.jigsaw(9, 5, 0, "north", name="latexcraft:v3_lg_monastery_se_n", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_temple_flagstone_paving")

    return pieces


# ===========================================================================
# STRUCTURE 3: v3_str_lg_volcanic_slag_foundry (44 x 25 x 24, 3 pieces)
# Molten black-latex aqueduct & smelting fortress over lava troughs
# ===========================================================================


def build_volcanic_slag_foundry() -> dict[str, PieceBuilder]:
    loot = "latexcraft:chests/v3_str_lg_volcanic_slag_foundry"
    # --- Core Smelting Hall over Molten Troughs (20 x 25 x 24) ---
    core = PieceBuilder("v3_str_lg_volcanic_slag_foundry_core", 20, 25, 24)
    core.foundation_skirt(
        0, 0, 19, 23, 5,
        "latexcraft:v3_geo_rock_fractured_basalt",
        "latexcraft:v3_struct_obsidian_latex_fortress_brick",
        "latexcraft:v3_struct_obsidian_latex_fortress_brick",
        trim_block="latexcraft:v3_struct_molten_veined_basalt_brick",
    )
    core.hollow_box(
        0, 5, 0, 19, 19, 23,
        wall="latexcraft:v3_struct_obsidian_latex_fortress_brick",
        floor="latexcraft:v3_struct_obsidian_latex_fortress_brick",
        ceiling="latexcraft:v3_struct_obsidian_latex_fortress_brick",
    )
    # Recessed molten black-latex smelting troughs (y=4..5) bridged by scorched chrome grating!
    for tx in (3, 4, 5, 14, 15, 16):
        for tz in range(3, 21):
            core.set(tx, 3, tz, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
            core.molten(tx, 4, tz)
            core.molten(tx, 5, tz)
    # Bridges over troughs at z=6, z=11..12, z=17
    for bz in (6, 11, 12, 17):
        for bx in (3, 4, 5, 14, 15, 16):
            core.grate(bx, 6, bz)
    # Central furnace walkway rune runner
    for tz in range(2, 22):
        core.set(9, 5, tz, "latexcraft:v3_struct_crimson_rune_tile")
        core.set(10, 5, tz, "latexcraft:v3_struct_crimson_rune_tile")
    # Overhead Molten-Latex Aqueduct flume crossing the hall at y=14 (x=0..19, z=10..13)
    for x in range(0, 20):
        core.set(x, 14, 10, "latexcraft:v3_struct_molten_veined_basalt_brick")
        core.set(x, 14, 13, "latexcraft:v3_struct_molten_veined_basalt_brick")
        core.set(x, 13, 11, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
        core.set(x, 13, 12, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
        core.set(x, 15, 10, "latexcraft:v3_struct_obsidian_fortress_wall", {"north": "none", "south": "none", "east": "low", "west": "low", "up": "false", "waterlogged": "false"})
        core.set(x, 15, 13, "latexcraft:v3_struct_obsidian_fortress_wall", {"north": "none", "south": "none", "east": "low", "west": "low", "up": "false", "waterlogged": "false"})
        core.molten(x, 14, 11)
        core.molten(x, 14, 12)
    # Caldera pillars & molten vents
    for px in (2, 7, 12, 17):
        for pz in (2, 9, 14, 21):
            core.pillar(px, 6, 18, pz, "latexcraft:v3_struct_caldera_arena_pillar")
    # Smelting crucibles & Wave 1 foundries
    core.machine(8, 6, 4, "latexcraft:molten_latex_foundry", "south")
    core.machine(11, 6, 4, "latexcraft:molten_latex_foundry", "south")
    core.decor(8, 6, 19, "latexcraft:v3_decor_molten_crucible_vat", "north", mode=1)
    core.decor(11, 6, 19, "latexcraft:v3_decor_molten_crucible_vat", "north", mode=1)
    core.decor(1, 9, 6, "latexcraft:v3_decor_wall_sconce_molten", "east", mode=1)
    core.decor(18, 9, 6, "latexcraft:v3_decor_wall_sconce_molten", "west", mode=1)
    core.decor(1, 9, 17, "latexcraft:v3_decor_wall_sconce_molten", "east", mode=1)
    core.decor(18, 9, 17, "latexcraft:v3_decor_wall_sconce_molten", "west", mode=1)
    # Roof thermal chimney vents + battlement battlements (y=20..24)
    for x in range(0, 20):
        if x % 2 == 0:
            core.set(x, 20, 0, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
            core.set(x, 20, 23, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
        core.wall(x, 20, 0, "latexcraft:v3_struct_obsidian_fortress_wall") if x % 2 == 1 else None
        core.wall(x, 20, 23, "latexcraft:v3_struct_obsidian_fortress_wall") if x % 2 == 1 else None
    for sx_v in (5, 14):
        core.fill(sx_v - 1, 20, 10, sx_v + 1, 22, 13, "latexcraft:v3_struct_molten_veined_basalt_brick")
        core.fluid_log_block(sx_v, 23, 11, "latexcraft:v3_geo_spire_thermal_chimney_vent")
        core.fluid_log_block(sx_v, 23, 12, "latexcraft:v3_geo_spire_thermal_chimney_vent")
    # Upper foundry mezzanine & stairs (z=1..3, y=11)
    core.fill(6, 11, 1, 13, 11, 4, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    core.staircase(7, 6, 10, 6, "north", "latexcraft:v3_struct_obsidian_fortress_stairs", "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    core.chest(9, 12, 2, "south", loot)
    core.chest(10, 12, 2, "south", loot)
    core.spawner(10, 6, 14, "latexcraft:vulcanized_juggernaut", 1, 3)
    # Exterior molten-veined buttress ribs, glowing furnace viewport bays & crimson rune frieze on South & North walls
    for cz in (0, 23):
        for cx in (0, 4, 8, 11, 15, 19):
            core.pillar(cx, 5, 19, cz, "latexcraft:v3_struct_caldera_arena_pillar")
        for x in (2, 6, 13, 17):
            for y in (9, 10, 14, 15):
                core.set(x, y, cz, "latexcraft:v3_struct_armored_blast_window")
            core.set(x, 12, cz, "latexcraft:v3_struct_crimson_rune_tile")
            core.set(x, 17, cz, "latexcraft:v3_struct_molten_veined_basalt_brick")
    # South gate + East/West portals
    core.framed_door(9, 6, 23, "north", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_caldera_arena_pillar", floor_block="latexcraft:v3_struct_obsidian_latex_fortress_brick")
    core.framed_door(10, 6, 23, "north", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_caldera_arena_pillar", floor_block="latexcraft:v3_struct_obsidian_latex_fortress_brick", hinge="right")
    for ex in (0, 19):
        core.fill_air(ex, 6, 10, ex, 9, 13)
        core.set(ex, 10, 10, "latexcraft:v3_struct_molten_veined_basalt_brick")
        core.set(ex, 10, 11, "latexcraft:v3_struct_crimson_rune_tile")
        core.set(ex, 10, 12, "latexcraft:v3_struct_crimson_rune_tile")
        core.set(ex, 10, 13, "latexcraft:v3_struct_molten_veined_basalt_brick")
    core.jigsaw(19, 5, 12, "east", name="latexcraft:v3_lg_foundry_east_out", target="latexcraft:v3_lg_foundry_east_in", pool="latexcraft:v3_str_lg_volcanic_slag_foundry_east", final_state="latexcraft:v3_struct_obsidian_latex_fortress_brick")
    core.jigsaw(0, 5, 12, "west", name="latexcraft:v3_lg_foundry_west_out", target="latexcraft:v3_lg_foundry_west_in", pool="latexcraft:v3_str_lg_volcanic_slag_foundry_west", final_state="latexcraft:v3_struct_obsidian_latex_fortress_brick")

    # --- East Wing: Elevated Molten Aqueduct Intake Tower (12 x 23 x 20) ---
    east = PieceBuilder("v3_str_lg_volcanic_slag_foundry_east", 12, 23, 20)
    east.foundation_skirt(0, 0, 11, 19, 5, "latexcraft:v3_geo_rock_fractured_basalt", "latexcraft:v3_struct_obsidian_latex_fortress_brick", "latexcraft:v3_struct_obsidian_latex_fortress_brick", trim_block="latexcraft:v3_struct_molten_veined_basalt_brick")
    east.hollow_box(0, 5, 0, 11, 18, 19, wall="latexcraft:v3_struct_obsidian_latex_fortress_brick", floor="latexcraft:v3_struct_obsidian_latex_fortress_brick", ceiling="latexcraft:v3_struct_obsidian_latex_fortress_brick")
    # Intake cistern feeding molten aqueduct at y=14 (z=8..11 aligns with core z=10..13)
    east.fill(5, 6, 6, 10, 14, 13, "latexcraft:v3_struct_molten_veined_basalt_brick")
    for y in range(7, 15):
        for x in range(6, 10):
            for z in range(7, 13):
                east.molten(x, y, z)
    for x in range(0, 6):
        east.set(x, 13, 9, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
        east.set(x, 13, 10, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
        east.set(x, 14, 8, "latexcraft:v3_struct_molten_veined_basalt_brick")
        east.set(x, 14, 11, "latexcraft:v3_struct_molten_veined_basalt_brick")
        east.molten(x, 14, 9)
        east.molten(x, 14, 10)
    # Rooftop spires & vulcanite cluster deposits
    for cx in (1, 10):
        for cz in (1, 18):
            east.pillar(cx, 19, 21, cz, "latexcraft:v3_struct_caldera_arena_pillar")
            east.fluid_log_block(cx, 22, cz, "latexcraft:v3_geo_spire_molten_vein_spike")
    # Glowing molten-veined buttresses & blast viewports on East & West foundry wings
    for wx in (2, 5, 8):
        east.set(wx, 11, 19, "latexcraft:v3_struct_crimson_rune_tile")
        east.set(wx, 11, 0, "latexcraft:v3_struct_crimson_rune_tile")
        east.set(wx, 14, 19, "latexcraft:v3_struct_molten_veined_basalt_brick")
        east.set(wx, 14, 0, "latexcraft:v3_struct_molten_veined_basalt_brick")
    east.set(3, 5, 3, "latexcraft:v3_geo_gem_vulcanite_budding_core")
    east.crystal(3, 6, 3, "latexcraft:v3_geo_gem_vulcanite_cluster_large", "up")
    east.decor(10, 9, 4, "latexcraft:v3_decor_wall_sconce_molten", "west", mode=1)
    east.decor(10, 9, 15, "latexcraft:v3_decor_wall_sconce_molten", "west", mode=1)
    east.chest(3, 6, 16, "north", loot)
    east.spawner(3, 6, 10, "latexcraft:abyssal_magma_salamander", 1, 2)
    east.fill_air(0, 6, 8, 0, 9, 11)
    east.jigsaw(0, 5, 10, "west", name="latexcraft:v3_lg_foundry_east_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_obsidian_latex_fortress_brick")

    # --- West Wing: Slag Casting Hall & Armored Gatehouse (12 x 23 x 20) ---
    west = PieceBuilder("v3_str_lg_volcanic_slag_foundry_west", 12, 23, 20)
    west.foundation_skirt(0, 0, 11, 19, 5, "latexcraft:v3_geo_rock_fractured_basalt", "latexcraft:v3_struct_obsidian_latex_fortress_brick", "latexcraft:v3_struct_obsidian_latex_fortress_brick", trim_block="latexcraft:v3_struct_molten_veined_basalt_brick")
    west.hollow_box(0, 5, 0, 11, 18, 19, wall="latexcraft:v3_struct_obsidian_latex_fortress_brick", floor="latexcraft:v3_struct_obsidian_latex_fortress_brick", ceiling="latexcraft:v3_struct_obsidian_latex_fortress_brick")
    # Overhead discharge trough from core into crucible basin
    for x in range(5, 12):
        west.set(x, 13, 9, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
        west.set(x, 13, 10, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
        west.set(x, 14, 8, "latexcraft:v3_struct_molten_veined_basalt_brick")
        west.set(x, 14, 11, "latexcraft:v3_struct_molten_veined_basalt_brick")
        west.molten(x, 14, 9)
        west.molten(x, 14, 10)
    west.fill(3, 6, 8, 5, 7, 11, "latexcraft:v3_struct_molten_veined_basalt_brick")
    west.molten(4, 7, 9)
    west.molten(4, 7, 10)
    # Casting ingots, vulcanite stacks, control console, braziers
    for wx in (3, 6, 9):
        west.set(wx, 11, 19, "latexcraft:v3_struct_crimson_rune_tile")
        west.set(wx, 11, 0, "latexcraft:v3_struct_crimson_rune_tile")
        west.set(wx, 14, 19, "latexcraft:v3_struct_molten_veined_basalt_brick")
        west.set(wx, 14, 0, "latexcraft:v3_struct_molten_veined_basalt_brick")
    west.set(3, 6, 3, "latexcraft:vulcanite_block")
    west.set(4, 6, 3, "latexcraft:ferro_polymer_block")
    west.decor(7, 6, 3, "latexcraft:v3_decor_control_console", "south", mode=2)
    west.decor(3, 6, 16, "latexcraft:v3_decor_obsidian_brazier_crimson", "east", mode=1)
    west.decor(8, 6, 16, "latexcraft:v3_decor_obsidian_brazier_crimson", "west", mode=1)
    west.framed_door(0, 6, 10, "east", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_caldera_arena_pillar", floor_block="latexcraft:v3_struct_obsidian_latex_fortress_brick")
    for cx in (1, 10):
        for cz in (1, 18):
            west.pillar(cx, 19, 21, cz, "latexcraft:v3_struct_caldera_arena_pillar")
            west.fluid_log_block(cx, 22, cz, "latexcraft:v3_geo_spire_twisted_basalt_fang")
    west.chest(8, 6, 15, "north", loot)
    west.spawner(7, 6, 12, "latexcraft:basalt_burrower", 1, 2)
    west.fill_air(11, 6, 8, 11, 9, 11)
    west.jigsaw(11, 5, 10, "east", name="latexcraft:v3_lg_foundry_west_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_obsidian_latex_fortress_brick")
    return {"core": core, "east": east, "west": west}


# ===========================================================================
# STRUCTURE 4: v3_str_lg_sunken_aqueduct_ruins (44 x 22 x 22, 3 pieces)
# Grand submerged bioluminescent arches & phosphor canal — STRICTLY FLUID-LOGGED!
# ===========================================================================


def build_sunken_aqueduct_ruins() -> dict[str, PieceBuilder]:
    loot = "latexcraft:chests/v3_str_lg_sunken_aqueduct_ruins"
    # --- Core Double-Tiered Submerged Aqueduct Crossing (20 x 22 x 22) ---
    core = PieceBuilder("v3_str_lg_sunken_aqueduct_ruins_core", 20, 22, 22, fill_void_exterior=True)
    core.foundation_skirt(
        0, 0, 19, 21, 5,
        "latexcraft:v3_geo_rock_abyssal_stone",
        "latexcraft:v3_struct_sunken_phosphor_bricks",
        "latexcraft:v3_struct_luminous_mosaic_floor",
        trim_block="latexcraft:v3_struct_coral_veined_masonry",
    )
    # Four monumental submerged aqueduct piers (y=6..15) supporting grand twin arches + upper canal
    for px in (2, 3, 16, 17):
        for pz in (4, 5, 16, 17):
            core.pillar(px, 6, 15, pz, "latexcraft:v3_struct_abyssal_sanctuary_pillar")
    for px in (9, 10):
        for pz in (4, 5, 16, 17):
            core.pillar(px, 6, 15, pz, "latexcraft:v3_struct_sunken_phosphor_bricks")
    # Archway spandrels along X (y=12..15) at z=5 and z=16
    for az in (5, 16):
        for x in range(0, 20):
            core.set(x, 15, az, "latexcraft:v3_struct_coral_veined_masonry")
            if x in (0, 1, 2, 3, 4, 8, 9, 10, 11, 15, 16, 17, 18, 19):
                core.set(x, 14, az, "latexcraft:v3_struct_sunken_phosphor_bricks")
            if x in (2, 3, 9, 10, 16, 17):
                core.set(x, 13, az, "latexcraft:v3_struct_sunken_phosphor_bricks")
        for sx_a, face in ((4, "west"), (8, "east"), (11, "west"), (15, "east")):
            core.stair(sx_a, 13, az, "latexcraft:v3_struct_sunken_phosphor_stairs", face, half="top", waterlogged=True)
    # Transverse arches across Z at x=3, x=10, x=16
    for ax in (3, 10, 16):
        for z in range(6, 16):
            core.set(ax, 15, z, "latexcraft:v3_struct_sunken_phosphor_bricks")
            if z in (6, 15):
                core.stair(ax, 14, z, "latexcraft:v3_struct_sunken_phosphor_stairs", "south" if z == 6 else "north", half="top", waterlogged=True)

    # Upper Bioluminescent Phosphor Canal Deck (y=15..18, z=6..15) filled with glowing water!
    core.fill(0, 15, 6, 19, 15, 15, "latexcraft:v3_struct_opalescent_tile")
    for x in range(0, 20):
        for y in (16, 17):
            core.set(x, y, 6, "latexcraft:v3_struct_sunken_phosphor_bricks")
            core.set(x, y, 15, "latexcraft:v3_struct_sunken_phosphor_bricks")
        core.wall(x, 18, 6, "latexcraft:v3_struct_sunken_phosphor_wall", waterlogged=True)
        core.wall(x, 18, 15, "latexcraft:v3_struct_sunken_phosphor_wall", waterlogged=True)
        for z in range(7, 15):
            core.water(x, 16, z)
            core.water(x, 17, z)
        if x % 4 == 2:
            core.decor(x, 16, 8, "latexcraft:v3_decor_jelly_lantern", "south", mode=1, waterlogged=True, latex_fluid="none")
            core.decor(x, 16, 13, "latexcraft:v3_decor_tide_brazier", "north", mode=1, waterlogged=True, latex_fluid="none")

    # Submerged seabed phosphor shrines, aquatic flora & fluid-logged props (black_latex seabed!)
    for (fx, fz) in ((6, 9), (6, 12), (13, 9), (13, 12)):
        core.set(fx, 5, fz, "latexcraft:v3_geo_gem_phosphor_budding_core")
        core.crystal(fx, 6, fz, "latexcraft:v3_geo_gem_phosphor_cluster_large", "up", latex_fluid="black_latex")
    for (kx, kz, kh) in ((5, 2, 4), (14, 2, 3), (5, 19, 3), (14, 19, 4)):
        core.set(kx, 5, kz, "latexcraft:pearlescent_latex_shale")
        core.kelp_column(kx, 6, kz, kh, "latexcraft:v3_flora_aqua_neon_kelp", latex_fluid="black_latex")
    for (ax, az) in ((1, 8), (1, 13), (18, 8), (18, 13)):
        core.set(ax, 5, az, "latexcraft:pearlescent_latex_shale")
        core.fluid_log_block(ax, 6, az, "latexcraft:v3_flora_aqua_abyssal_anemone", latex_fluid="black_latex")
    core.decor(9, 6, 10, "latexcraft:v3_decor_sunken_anchor_pillar", "south", mode=1, latex_fluid="black_latex")
    core.decor(10, 6, 11, "latexcraft:v3_decor_abyssal_sonar_buoy", "north", mode=2, latex_fluid="black_latex")
    # Underwater staircase ascending to canal parapet
    core.staircase(5, 6, 7, 10, "east", "latexcraft:v3_struct_sunken_phosphor_stairs", "latexcraft:v3_struct_sunken_phosphor_bricks", waterlogged=True)
    # Vault alcove & spawner
    core.chest(9, 6, 13, "north", loot, waterlogged=True)
    core.chest(10, 6, 8, "south", loot, waterlogged=True)
    core.spawner(10, 6, 10, "latexcraft:abyssal_kraken_spawn", 1, 2)
    core.jigsaw(19, 5, 11, "east", name="latexcraft:v3_lg_aqueduct_east_out", target="latexcraft:v3_lg_aqueduct_east_in", pool="latexcraft:v3_str_lg_sunken_aqueduct_ruins_east", final_state="latexcraft:v3_struct_luminous_mosaic_floor")
    core.jigsaw(0, 5, 11, "west", name="latexcraft:v3_lg_aqueduct_west_out", target="latexcraft:v3_lg_aqueduct_west_in", pool="latexcraft:v3_str_lg_sunken_aqueduct_ruins_west", final_state="latexcraft:v3_struct_luminous_mosaic_floor")

    # --- East Wing: Ruined Bioluminescent Span & Phosphor Cistern (12 x 20 x 20) ---
    east = PieceBuilder("v3_str_lg_sunken_aqueduct_ruins_east", 12, 20, 20, fill_void_exterior=True)
    east.foundation_skirt(0, 0, 11, 19, 5, "latexcraft:v3_geo_rock_abyssal_stone", "latexcraft:v3_struct_sunken_phosphor_bricks", "latexcraft:v3_struct_luminous_mosaic_floor", trim_block="latexcraft:v3_struct_coral_veined_masonry")
    for px in (2, 8):
        for pz in (4, 15):
            east.pillar(px, 6, 15, pz, "latexcraft:v3_struct_abyssal_sanctuary_pillar")
    # Continuing canal spanning x=0..8, broken/ruined east end at x=9..11
    east.fill(0, 15, 5, 8, 15, 14, "latexcraft:v3_struct_opalescent_tile")
    for x in range(0, 9):
        east.set(x, 16, 5, "latexcraft:v3_struct_sunken_phosphor_bricks")
        east.set(x, 16, 14, "latexcraft:v3_struct_sunken_phosphor_bricks")
        for z in range(6, 14):
            east.water(x, 16, z)
    east.decor(5, 6, 10, "latexcraft:v3_decor_tide_brazier", "west", mode=1, latex_fluid="black_latex")
    east.decor(9, 6, 10, "latexcraft:v3_decor_abyssal_sonar_buoy", "west", mode=2, latex_fluid="black_latex")
    for (fx, fz) in ((4, 3), (8, 3), (4, 16), (8, 16)):
        east.set(fx, 5, fz, "latexcraft:pearlescent_latex_shale")
        east.fluid_log_block(fx, 6, fz, "latexcraft:v3_flora_aqua_glowing_coral_branch", latex_fluid="black_latex")
    east.set(10, 5, 6, "latexcraft:pearlescent_latex_shale")
    east.kelp_column(10, 6, 6, 3, "latexcraft:v3_flora_aqua_phosphor_sea_fan", latex_fluid="black_latex")
    east.chest(6, 6, 13, "north", loot, waterlogged=True)
    east.spawner(5, 6, 7, "latexcraft:coral_mimic_crab", 1, 2)
    east.jigsaw(0, 5, 10, "west", name="latexcraft:v3_lg_aqueduct_east_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_luminous_mosaic_floor")

    # --- West Wing: Sunken Lockhouse & Fountain Rotunda (12 x 20 x 20) ---
    west = PieceBuilder("v3_str_lg_sunken_aqueduct_ruins_west", 12, 20, 20, fill_void_exterior=True)
    west.foundation_skirt(0, 0, 11, 19, 5, "latexcraft:v3_geo_rock_abyssal_stone", "latexcraft:v3_struct_sunken_phosphor_bricks", "latexcraft:v3_struct_luminous_mosaic_floor", trim_block="latexcraft:v3_struct_coral_veined_masonry")
    for px in (3, 9):
        for pz in (4, 15):
            west.pillar(px, 6, 15, pz, "latexcraft:v3_struct_abyssal_sanctuary_pillar")
    west.fill(3, 15, 5, 11, 15, 14, "latexcraft:v3_struct_opalescent_tile")
    for x in range(3, 12):
        west.set(x, 16, 5, "latexcraft:v3_struct_sunken_phosphor_bricks")
        west.set(x, 16, 14, "latexcraft:v3_struct_sunken_phosphor_bricks")
        for z in range(6, 14):
            west.water(x, 16, z)
    # Lockhouse end basin & glowing abyssal fangs
    for z in range(5, 15):
        west.set(3, 16, z, "latexcraft:v3_struct_coral_veined_masonry")
        west.set(3, 17, z, "latexcraft:v3_struct_sunken_phosphor_bricks")
    west.stalactite(4, 14, 7, "latexcraft:v3_geo_spire_abyssal_glow_fang", hanging=True, latex_fluid="black_latex")
    west.stalactite(4, 14, 12, "latexcraft:v3_geo_spire_abyssal_glow_fang", hanging=True, latex_fluid="black_latex")
    west.decor(6, 6, 10, "latexcraft:v3_decor_jelly_lantern", "east", mode=1, latex_fluid="black_latex")
    west.decor(2, 6, 10, "latexcraft:v3_decor_sunken_anchor_pillar", "east", mode=1, latex_fluid="black_latex")
    for (fx, fz) in ((2, 6), (2, 13), (7, 3), (7, 16)):
        west.set(fx, 5, fz, "latexcraft:pearlescent_latex_shale")
        west.fluid_log_block(fx, 6, fz, "latexcraft:v3_flora_aqua_jelly_bloom", latex_fluid="black_latex")
    west.chest(5, 6, 7, "south", loot, waterlogged=True)
    west.spawner(6, 6, 13, "latexcraft:abyssal_goo_hound", 1, 2)
    west.jigsaw(11, 5, 10, "east", name="latexcraft:v3_lg_aqueduct_west_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_luminous_mosaic_floor")
    return {"core": core, "east": east, "west": west}


# ===========================================================================
# STRUCTURE 5: v3_str_lg_hollow_tree_sanctuary (34 x 29 x 34, 4-piece 2x2 Quad)
# Colossal living hollow-root rainforest temple interwoven with banyan wood
# ===========================================================================


def build_hollow_tree_sanctuary() -> dict[str, PieceBuilder]:
    loot = "latexcraft:chests/v3_str_lg_hollow_tree_sanctuary"
    quads = {"nw": (0, 0), "ne": (17, 0), "sw": (0, 17), "se": (17, 17)}
    pieces: dict[str, PieceBuilder] = {}
    cx_g, cz_g = 16.5, 16.5

    for q, (ox, oz) in quads.items():
        p = PieceBuilder(f"v3_str_lg_hollow_tree_sanctuary_{q}", 17, 29, 17)
        # Deep organic mossy foundation (y=0..5) covering circular temple plinth + buttress roots
        for lx in range(17):
            for lz in range(17):
                gx, gz = ox + lx, oz + lz
                dist = math.hypot(gx - cx_g, gz - cz_g)
                # Ensure full solid foundation under the temple & root spread (dist <= 16.5)
                if dist <= 16.8:
                    for y in range(0, 5):
                        if y < 2:
                            p.set(lx, y, lz, "latexcraft:v3_geo_rock_mossy_vulcanized")
                        else:
                            p.set(lx, y, lz, "latexcraft:v3_struct_weathered_temple_bricks" if dist < 12.5 else "latexcraft:v3_geo_rock_mossy_vulcanized")
                    if dist <= 4.2:
                        p.set(lx, 4, lz, "latexcraft:v3_struct_temple_flagstone_paving")
                        p.white_latex(lx, 5, lz)
                    elif dist <= 11.5:
                        p.set(lx, 5, lz, "latexcraft:banyan_rubber_planks" if (gx + gz) % 2 == 0 else "latexcraft:hollow_root_giant_planks")
                    else:
                        p.set(lx, 5, lz, "latexcraft:dim_rubber_grass")
        # Colossal hollow trunk shell (r=9.5..12.2, y=6..21) with 4 cardinal arched portals & massive buttress roots
        for y in range(6, 22):
            r_outer = 12.4 - (y - 6) * 0.14 if y < 17 else 10.8 + (y - 17) * 0.45
            r_inner = 8.6 - (y - 6) * 0.08 if y < 17 else 7.8
            for lx in range(17):
                for lz in range(17):
                    gx, gz = ox + lx, oz + lz
                    dx, dz = gx - cx_g, gz - cz_g
                    dist = math.hypot(dx, dz)
                    # 4 cardinal temple entry arches (y=6..10, width 4 along center axes)
                    in_cardinal_arch = (y <= 10) and ((abs(dx) <= 2.1 and dist > 7.5) or (abs(dz) <= 2.1 and dist > 7.5))
                    # Diagonal buttress roots flaring outward at y=6..11
                    angle = math.atan2(dz, dx)
                    root_lobe = abs(math.cos(4.0 * angle - math.pi / 4.0)) > 0.86
                    is_buttress = root_lobe and (11.0 <= dist <= 15.2 - (y - 6) * 0.65) and y <= 11
                    if is_buttress:
                        p.set(lx, y, lz, "latexcraft:hollow_root_giant_wood", {"axis": "y"})
                    elif r_inner <= dist <= r_outer and not in_cardinal_arch:
                        # Interweave ancient carved temple masonry bands inside living trunk
                        if y in (6, 13, 19) and (gx + gz) % 3 == 0:
                            p.set(lx, y, lz, "latexcraft:v3_struct_weathered_temple_bricks")
                        else:
                            log_id = "latexcraft:hollow_root_giant_log" if (gx + gz + y) % 3 != 0 else "latexcraft:banyan_rubber_log"
                            p.set(lx, y, lz, log_id, {"axis": "y"})
                    elif dist < r_inner:
                        p.clear(lx, y, lz)

        # Second-floor wooden temple gallery ring (y=12, r=5.2..8.8)
        for lx in range(17):
            for lz in range(17):
                gx, gz = ox + lx, oz + lz
                dist = math.hypot(gx - cx_g, gz - cz_g)
                if 5.2 <= dist <= 8.8:
                    p.set(lx, 12, lz, "latexcraft:banyan_rubber_planks")
        # Third-floor canopy sanctum ring (y=18, r=5.8..9.5)
        for lx in range(17):
            for lz in range(17):
                gx, gz = ox + lx, oz + lz
                dist = math.hypot(gx - cx_g, gz - cz_g)
                if 5.8 <= dist <= 9.5:
                    p.set(lx, 18, lz, "latexcraft:hollow_root_giant_planks")

        # Lush Living Canopy Crown (y=21..28, persistent leaves + banyan timber boughs)
        for y in range(21, 29):
            canopy_r = 15.8 - abs(y - 24) * 1.65
            inner_hole = 3.2 if y < 26 else 0.0
            for lx in range(17):
                for lz in range(17):
                    gx, gz = ox + lx, oz + lz
                    dist = math.hypot(gx - cx_g, gz - cz_g)
                    if inner_hole <= dist <= canopy_r:
                        # Structural wood boughs at y=22 along spokes so canopy is 100% anchored!
                        if y == 22 and (abs(gx - cx_g) <= 1.2 or abs(gz - cz_g) <= 1.2 or abs(abs(gx - cx_g) - abs(gz - cz_g)) <= 1.2) and dist <= 13.5:
                            p.set(lx, y, lz, "latexcraft:banyan_rubber_wood", {"axis": "y"})
                        else:
                            leaf = "latexcraft:hollow_root_giant_leaves" if (gx + gz + y) % 2 == 0 else "latexcraft:banyan_rubber_leaves"
                            p.leaves(lx, y, lz, leaf)

        # Hanging aerial roots & bioluminescent curtains from solid canopy underside
        for lx in (3, 7, 12):
            for lz in (3, 7, 12):
                gx, gz = ox + lx, oz + lz
                dist = math.hypot(gx - cx_g, gz - cz_g)
                if 11.5 <= dist <= 14.5 and p.get_id(lx, 21, lz).endswith("_leaves"):
                    vine_id = "latexcraft:banyan_rubber_aerial_root" if (lx + lz) % 2 == 0 else "latexcraft:v3_flora_vine_biolum_curtain"
                    p.vine_column(lx, 20, lz, 4, vine_id)

        # Rainforest ground flora on mossy perimeter soil
        for lx in (2, 5, 11, 14):
            for lz in (2, 5, 11, 14):
                if p.get_id(lx, 5, lz) == "latexcraft:dim_rubber_grass" and p.get_id(lx, 6, lz) == "minecraft:air":
                    flora = "latexcraft:v3_flora_fern_dewy" if (lx + lz) % 2 == 0 else "latexcraft:v3_flora_fungi_cyan_lantern"
                    p.fluid_log_block(lx, 6, lz, flora)

        pieces[q] = p

    # Interior landmarks, staircases, sanctuary altar, chests & spawners per quadrant
    nw, ne, sw, se = pieces["nw"], pieces["ne"], pieces["sw"], pieces["se"]
    # Central sanctuary plinth corner pedestals around the white-latex sap pool
    nw.set(15, 5, 15, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    nw.decor(15, 6, 15, "latexcraft:v3_decor_illuminated_waystone", "south", mode=2)
    ne.set(1, 5, 15, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    ne.decor(1, 6, 15, "latexcraft:v3_decor_ritual_offering_basin", "west", mode=2)
    sw.set(15, 5, 1, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    sw.decor(15, 6, 1, "latexcraft:v3_decor_emissive_rune_pedestal", "east", mode=2)
    se.set(1, 5, 1, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    se.decor(1, 6, 1, "latexcraft:v3_decor_obsidian_brazier_cyan", "north", mode=1)

    # Staircase NW (ground y=6 -> gallery y=12) and SE (gallery y=12 -> canopy deck y=18)
    nw.staircase(9, 6, 12, 7, "north", "latexcraft:banyan_rubber_stairs", "latexcraft:banyan_rubber_planks")
    se.staircase(5, 13, 3, 6, "south", "latexcraft:hollow_root_giant_stairs", "latexcraft:hollow_root_giant_planks")

    # Root-vault chests & lanterns & non-boss rainforest guardians
    nw.chest(11, 13, 10, "east", loot)
    ne.chest(6, 6, 10, "west", loot)
    sw.chest(10, 13, 6, "north", loot)
    se.chest(6, 19, 6, "west", loot)
    ne.decor(5, 13, 11, "latexcraft:v3_decor_ornate_temple_lectern", "west", mode=1)
    sw.decor(11, 6, 6, "latexcraft:v3_decor_petrified_tendril_arch", "east", mode=1)
    nw.spawner(12, 6, 10, "latexcraft:rubber_weaver", 1, 3)
    ne.spawner(4, 13, 9, "latexcraft:goo_swooper", 1, 2)
    se.spawner(5, 6, 6, "latexcraft:velvet_tentacle_mimic", 1, 2)

    # 2x2 Quadrant Jigsaw connectors at y=5 (NW->NE, NW->SW, NE->SE)
    nw.jigsaw(16, 5, 10, "east", name="latexcraft:v3_lg_tree_nw_e", target="latexcraft:v3_lg_tree_ne_w", pool="latexcraft:v3_str_lg_hollow_tree_sanctuary_ne", final_state="latexcraft:banyan_rubber_planks")
    nw.jigsaw(10, 5, 16, "south", name="latexcraft:v3_lg_tree_nw_s", target="latexcraft:v3_lg_tree_sw_n", pool="latexcraft:v3_str_lg_hollow_tree_sanctuary_sw", final_state="latexcraft:banyan_rubber_planks")
    ne.jigsaw(0, 5, 10, "west", name="latexcraft:v3_lg_tree_ne_w", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:banyan_rubber_planks")
    ne.jigsaw(6, 5, 16, "south", name="latexcraft:v3_lg_tree_ne_s", target="latexcraft:v3_lg_tree_se_n", pool="latexcraft:v3_str_lg_hollow_tree_sanctuary_se", final_state="latexcraft:banyan_rubber_planks")
    sw.jigsaw(10, 5, 0, "north", name="latexcraft:v3_lg_tree_sw_n", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:banyan_rubber_planks")
    se.jigsaw(6, 5, 0, "north", name="latexcraft:v3_lg_tree_se_n", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:banyan_rubber_planks")

    return pieces


# ===========================================================================
# STRUCTURE 6: v3_str_lg_crystal_amphitheater (38 x 25 x 38, 4-piece 2x2 Quad)
# Tiered prismatic quartz arena & resonance bell pavilion
# ===========================================================================


def build_crystal_amphitheater() -> dict[str, PieceBuilder]:
    loot = "latexcraft:chests/v3_str_lg_crystal_amphitheater"
    quads = {"nw": (0, 0), "ne": (19, 0), "sw": (0, 19), "se": (19, 19)}
    pieces: dict[str, PieceBuilder] = {}
    cx_g, cz_g = 18.5, 18.5

    for q, (ox, oz) in quads.items():
        p = PieceBuilder(f"v3_str_lg_crystal_amphitheater_{q}", 19, 25, 19)
        for lx in range(19):
            for lz in range(19):
                gx, gz = ox + lx, oz + lz
                dx, dz = gx - cx_g, gz - cz_g
                dist = math.hypot(dx, dz)
                if dist <= 18.6:
                    # Deep circular foundation skirt y=0..4
                    for y in range(0, 5):
                        blk = "latexcraft:v3_geo_rock_gloss_polished" if y < 2 else "latexcraft:v3_struct_temple_monolith_block"
                        p.set(lx, y, lz, blk)
                    # Arena floor (dist <= 9.5) + undercroft floor (9.5 < dist <= 17.5)
                    if dist <= 9.5:
                        tile = "latexcraft:v3_struct_luminous_mosaic_floor" if int(dist) % 2 == 0 else "latexcraft:v3_struct_opalescent_tile"
                        p.set(lx, 5, lz, tile)
                    else:
                        p.set(lx, 5, lz, "latexcraft:v3_struct_temple_flagstone_paving")

                    # Clear arena airspace above floor first
                    for y in range(6, 24):
                        p.clear(lx, y, lz)

                    # Concentric stepped seating tiers (r = 9.5 .. 16.0, rising from y=6 to y=12)
                    # Leave 4 grand cardinal vomitorium tunnels open at y=6..9!
                    in_vomitorium = (abs(dx) <= 1.8 or abs(dz) <= 1.8)
                    if 9.5 < dist <= 16.2:
                        tier = int(dist - 9.5)  # 0..6 -> y = 6..12
                        seat_y = 6 + tier
                        # Undercroft gallery sits beneath tiers where tier >= 4 (y=6..9 open air)
                        if tier >= 4 and not (abs(dx) <= 2.2 and abs(dz) <= 2.2):
                            # Support ceiling at seat_y - 1 and solid seating block at seat_y
                            p.set(lx, seat_y - 1, lz, "latexcraft:v3_struct_temple_monolith_block")
                            p.set(lx, seat_y, lz, "latexcraft:v3_struct_opalescent_tile")
                        elif not in_vomitorium:
                            for y in range(6, seat_y + 1):
                                p.set(lx, y, lz, "latexcraft:v3_struct_temple_monolith_block" if y < seat_y else "latexcraft:v3_struct_opalescent_tile")
                        else:
                            # Vomitorium bridge deck above entrance tunnel (y=10..seat_y)
                            if seat_y >= 10:
                                for y in range(10, seat_y + 1):
                                    p.set(lx, y, lz, "latexcraft:v3_struct_temple_monolith_block" if y < seat_y else "latexcraft:v3_struct_opalescent_tile")

                    # Outer Grand Colonnade Wall & Prismatic Cornice (16.2 < dist <= 18.4)
                    if 16.2 < dist <= 18.4:
                        if in_vomitorium and dist > 16.2:
                            # Grand arched outer entryway (y=6..11 open, cornice y=12..19)
                            for y in range(12, 20):
                                p.set(lx, y, lz, "latexcraft:v3_struct_gothic_arch_trim" if y in (12, 18) else "latexcraft:v3_struct_temple_monolith_block")
                        else:
                            # Lower outer curtain wall y=6..13
                            for y in range(6, 14):
                                p.set(lx, y, lz, "latexcraft:v3_struct_temple_monolith_block")
                            # Open upper colonnade arcade y=14..18 with periodic fluted columns
                            angle_deg = (math.degrees(math.atan2(dz, dx)) + 360.0) % 360.0
                            is_col = (angle_deg % 22.5) < 5.5 or (angle_deg % 22.5) > 17.0
                            if is_col and dist <= 17.6:
                                p.pillar(lx, 14, 18, lz, "latexcraft:v3_struct_fluted_temple_column")
                            # Upper entablature cornice y=19..20
                            p.set(lx, 19, lz, "latexcraft:v3_struct_gothic_arch_trim")
                            p.set(lx, 20, lz, "latexcraft:v3_struct_opalescent_tile")
                            if is_col and dist <= 17.6:
                                p.fluid_log_block(lx, 21, lz, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")

        # Central Resonance Bell Pavilion (4 corner columns at dist ~ 3.5, canopy at y=13..16)
        for lx in range(19):
            for lz in range(19):
                gx, gz = ox + lx, oz + lz
                dx, dz = gx - cx_g, gz - cz_g
                dist = math.hypot(dx, dz)
                if 3.2 <= dist <= 4.3 and abs(abs(dx) - abs(dz)) <= 1.1:
                    p.pillar(lx, 6, 13, lz, "latexcraft:v3_struct_abyssal_sanctuary_pillar")
                if dist <= 4.5:
                    p.set(lx, 14, lz, "latexcraft:v3_struct_opalescent_tile" if dist > 2.2 else "latexcraft:prismatic_amber_block")
                if dist <= 2.6:
                    p.set(lx, 15, lz, "latexcraft:obsidian_quartz_block")
                if dist <= 1.2:
                    p.set(lx, 16, lz, "latexcraft:v3_geo_gem_prismatic_budding_core")
                    p.crystal(lx, 17, lz, "latexcraft:v3_geo_gem_prismatic_cluster_large", "up")

        pieces[q] = p

    nw, ne, sw, se = pieces["nw"], pieces["ne"], pieces["sw"], pieces["se"]
    # Central Resonance Bells, Conduit Obelisks, Prismatic Clusters & Undercroft Vaults
    nw.decor(17, 6, 17, "latexcraft:v3_decor_crystal_resonance_bell", "south", mode=2)
    ne.decor(1, 6, 17, "latexcraft:v3_decor_conduit_obelisk", "west", mode=2)
    sw.decor(17, 6, 1, "latexcraft:v3_decor_emissive_rune_pedestal", "east", mode=2)
    se.decor(1, 6, 1, "latexcraft:v3_decor_crystal_resonance_bell", "north", mode=2)
    # Four prismatic crystal outcrops flanking arena edge
    for q_p, lx, lz in ((nw, 13, 13), (ne, 5, 13), (sw, 13, 5), (se, 5, 5)):
        q_p.set(lx, 5, lz, "latexcraft:v3_geo_gem_amethyst_budding_core")
        q_p.crystal(lx, 6, lz, "latexcraft:v3_geo_gem_amethyst_cluster_large", "up")
    # Undercroft loot vaults & spawners beneath seating tiers
    nw.chest(7, 6, 9, "east", loot)
    ne.chest(11, 6, 9, "west", loot)
    sw.chest(9, 6, 11, "north", loot)
    se.chest(11, 6, 11, "west", loot)
    nw.decor(8, 6, 8, "latexcraft:v3_decor_obsidian_brazier_cyan", "south", mode=1)
    ne.decor(10, 6, 8, "latexcraft:v3_decor_obsidian_brazier_cyan", "south", mode=1)
    # Staircases from undercroft up to colonnade walkway
    nw.staircase(5, 6, 13, 6, "north", "latexcraft:v3_struct_sunken_phosphor_stairs", "latexcraft:v3_struct_temple_monolith_block")
    se.staircase(13, 6, 5, 6, "south", "latexcraft:v3_struct_sunken_phosphor_stairs", "latexcraft:v3_struct_temple_monolith_block")
    nw.spawner(14, 6, 14, "latexcraft:amethyst_mimic_sentinel", 1, 2)
    ne.spawner(5, 6, 14, "latexcraft:crystal_mantis_stalker", 1, 2)
    se.spawner(5, 6, 5, "latexcraft:prismatic_crystal_wraith", 1, 2)

    # 2x2 Quadrant Jigsaw connectors at y=5
    nw.jigsaw(18, 5, 14, "east", name="latexcraft:v3_lg_amphi_nw_e", target="latexcraft:v3_lg_amphi_ne_w", pool="latexcraft:v3_str_lg_crystal_amphitheater_ne", final_state="latexcraft:v3_struct_luminous_mosaic_floor")
    nw.jigsaw(14, 5, 18, "south", name="latexcraft:v3_lg_amphi_nw_s", target="latexcraft:v3_lg_amphi_sw_n", pool="latexcraft:v3_str_lg_crystal_amphitheater_sw", final_state="latexcraft:v3_struct_luminous_mosaic_floor")
    ne.jigsaw(0, 5, 14, "west", name="latexcraft:v3_lg_amphi_ne_w", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_luminous_mosaic_floor")
    ne.jigsaw(4, 5, 18, "south", name="latexcraft:v3_lg_amphi_ne_s", target="latexcraft:v3_lg_amphi_se_n", pool="latexcraft:v3_str_lg_crystal_amphitheater_se", final_state="latexcraft:v3_struct_luminous_mosaic_floor")
    sw.jigsaw(14, 5, 0, "north", name="latexcraft:v3_lg_amphi_sw_n", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_luminous_mosaic_floor")
    se.jigsaw(4, 5, 0, "north", name="latexcraft:v3_lg_amphi_se_n", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_luminous_mosaic_floor")

    return pieces


# ===========================================================================
# STRUCTURE 7: v3_str_lg_ferro_garrison (42 x 23 x 26, 3 pieces)
# Fortified chrome-rubber military outpost with blast windows & bulkhead doors
# ===========================================================================


def build_ferro_garrison() -> dict[str, PieceBuilder]:
    loot = "latexcraft:chests/v3_str_lg_ferro_garrison"
    # --- Core Armored Command Keep (20 x 23 x 26) ---
    core = PieceBuilder("v3_str_lg_ferro_garrison_core", 20, 23, 26)
    core.foundation_skirt(
        0, 0, 19, 25, 5,
        "latexcraft:v3_geo_rock_layered_shale",
        "latexcraft:v3_struct_riveted_ferro_plating",
        "latexcraft:v3_struct_chrome_deck_tile",
        trim_block="latexcraft:v3_struct_ribbed_bulkhead",
    )
    # Two-story fortified military bunker (y=6..11 ground armory/briefing, y=12..17 command ops, y=18..22 battlements & comms mast)
    core.hollow_box(0, 5, 0, 19, 17, 25, wall="latexcraft:v3_struct_riveted_ferro_plating", floor="latexcraft:v3_struct_chrome_deck_tile", ceiling="latexcraft:v3_struct_riveted_ferro_plating")
    core.fill(1, 11, 1, 18, 11, 24, "latexcraft:v3_struct_chrome_deck_tile")
    # Acoustic rubber interior lining panels + crimson tactical LED band
    for x in range(1, 19):
        core.set(x, 10, 1, "latexcraft:v3_struct_acoustic_rubber_panel")
        core.set(x, 10, 24, "latexcraft:v3_struct_acoustic_rubber_panel")
        if x % 3 == 0:
            core.set(x, 16, 0, "latexcraft:v3_struct_crimson_led_paneling")
            core.set(x, 16, 25, "latexcraft:v3_struct_crimson_led_paneling")
    # Blast-window firing slits on North & South faces (ground & upper levels)
    for cz in (0, 25):
        for cx in (0, 6, 13, 19):
            core.pillar(cx, 5, 19, cz, "latexcraft:v3_struct_citadel_reinforced_column")
        for x in (2, 3, 4, 15, 16, 17):
            for y in (8, 14):
                core.set(x, y, cz, "latexcraft:v3_struct_armored_blast_window")
    # Ground-level tactical partition dividing Briefing Room (north) & Armory Checkpoint (south)
    for x in range(1, 19):
        for y in range(6, 11):
            core.set(x, y, 13, "latexcraft:v3_struct_ribbed_bulkhead")
    core.framed_door(9, 6, 13, "south", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_citadel_reinforced_column", floor_block="latexcraft:v3_struct_chrome_deck_tile")
    core.framed_door(10, 6, 13, "south", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_citadel_reinforced_column", floor_block="latexcraft:v3_struct_chrome_deck_tile", hinge="right")
    # South main fortified bulkhead airlock entrance
    core.framed_door(9, 6, 25, "north", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_citadel_reinforced_column", floor_block="latexcraft:v3_struct_chrome_deck_tile")
    core.framed_door(10, 6, 25, "north", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_citadel_reinforced_column", floor_block="latexcraft:v3_struct_chrome_deck_tile", hinge="right")
    # Staircases: Ground -> Level 2 (y=6..11) and Level 2 -> Roof Battlements (y=12..17)
    core.staircase(2, 6, 11, 6, "north", "latexcraft:v3_struct_riveted_ferro_stairs", "latexcraft:v3_struct_ribbed_bulkhead", width=2)
    core.fill_air(2, 11, 5, 3, 11, 10)
    core.staircase(16, 12, 5, 6, "south", "latexcraft:v3_struct_riveted_ferro_stairs", "latexcraft:v3_struct_ribbed_bulkhead", width=2)
    core.fill_air(16, 17, 6, 17, 17, 11)
    # Battlements & central armored comms tower (y=18..22)
    for x in range(0, 20):
        core.set(x, 18, 0, "latexcraft:v3_struct_ribbed_bulkhead" if x % 2 == 0 else "latexcraft:v3_struct_ribbed_bulkhead_slab", None if x % 2 == 0 else {"type": "bottom", "waterlogged": "false"})
        core.set(x, 18, 25, "latexcraft:v3_struct_ribbed_bulkhead" if x % 2 == 0 else "latexcraft:v3_struct_ribbed_bulkhead_slab", None if x % 2 == 0 else {"type": "bottom", "waterlogged": "false"})
    for z in range(1, 25):
        core.wall(0, 18, z, "latexcraft:v3_struct_ribbed_bulkhead_wall")
        core.wall(19, 18, z, "latexcraft:v3_struct_ribbed_bulkhead_wall")
    # Radar / Comms mast centered at (9..10, 18..22, 12..13)
    core.fill(8, 18, 11, 11, 19, 14, "latexcraft:v3_struct_ribbed_bulkhead")
    core.pillar(9, 20, 22, 12, "latexcraft:v3_struct_hazard_steel_girder")
    core.pillar(10, 20, 22, 13, "latexcraft:v3_struct_hazard_steel_girder")
    core.decor(8, 20, 11, "latexcraft:v3_decor_hazard_beacon", "west", mode=2)
    core.decor(11, 20, 14, "latexcraft:v3_decor_hazard_beacon", "east", mode=2)
    # Tactical consoles, armory crates, shutoff levers, chests & spawner
    core.decor(8, 12, 3, "latexcraft:v3_decor_control_console", "south", mode=2)
    core.decor(10, 12, 3, "latexcraft:v3_decor_control_console", "south", mode=2)
    core.decor(12, 12, 3, "latexcraft:v3_decor_control_console", "south", mode=1)
    core.decor(1, 8, 19, "latexcraft:v3_decor_emergency_shutoff_lever", "east")
    core.decor(18, 8, 19, "latexcraft:v3_decor_pressure_gauge_panel", "west", mode=1)
    core.decor(5, 6, 3, "latexcraft:v3_decor_cracked_vault_lockbox", "south", mode=1)
    core.chest(6, 12, 2, "south", loot)
    core.chest(13, 12, 2, "south", loot)
    core.spawner(10, 6, 18, "latexcraft:spire_sentinel", 1, 3)
    # East & West wing corridor portals (z=15..18, y=6..9, jigsaw at y=5, z=16)
    for ex in (0, 19):
        core.fill_air(ex, 6, 15, ex, 9, 18)
        for z in range(15, 19):
            core.set(ex, 10, z, "latexcraft:v3_struct_led_strip_paneling")
    core.jigsaw(19, 5, 16, "east", name="latexcraft:v3_lg_garrison_east_out", target="latexcraft:v3_lg_garrison_east_in", pool="latexcraft:v3_str_lg_ferro_garrison_east", final_state="latexcraft:v3_struct_chrome_deck_tile")
    core.jigsaw(0, 5, 16, "west", name="latexcraft:v3_lg_garrison_west_out", target="latexcraft:v3_lg_garrison_west_in", pool="latexcraft:v3_str_lg_ferro_garrison_west", final_state="latexcraft:v3_struct_chrome_deck_tile")

    # --- East Wing: Bastion Guard Tower & Barracks (11 x 21 x 22) ---
    east = PieceBuilder("v3_str_lg_ferro_garrison_east", 11, 21, 22)
    east.foundation_skirt(0, 0, 10, 21, 5, "latexcraft:v3_geo_rock_layered_shale", "latexcraft:v3_struct_riveted_ferro_plating", "latexcraft:v3_struct_chrome_deck_tile", trim_block="latexcraft:v3_struct_ribbed_bulkhead")
    east.hollow_box(0, 5, 0, 10, 19, 21, wall="latexcraft:v3_struct_riveted_ferro_plating", floor="latexcraft:v3_struct_chrome_deck_tile", ceiling="latexcraft:v3_struct_riveted_ferro_plating")
    east.fill(1, 11, 1, 9, 11, 20, "latexcraft:v3_struct_chrome_deck_tile")
    for y in (8, 14):
        for z in (4, 5, 15, 16):
            east.set(10, y, z, "latexcraft:v3_struct_armored_blast_window")
    east.staircase(3, 6, 4, 6, "south", "latexcraft:v3_struct_riveted_ferro_stairs", "latexcraft:v3_struct_ribbed_bulkhead")
    east.fill_air(3, 11, 4, 3, 11, 9)
    east.decor(7, 6, 3, "latexcraft:v3_decor_steel_strut", "west", mode=0)
    east.decor(7, 12, 18, "latexcraft:v3_decor_control_console", "north", mode=1)
    east.decor(5, 20, 10, "latexcraft:v3_decor_hazard_beacon", "east", mode=2)
    east.chest(8, 12, 3, "south", loot)
    east.spawner(6, 6, 14, "latexcraft:latex_drone", 2, 3)
    east.fill_air(0, 6, 13, 0, 9, 16)
    east.jigsaw(0, 5, 14, "west", name="latexcraft:v3_lg_garrison_east_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_chrome_deck_tile")

    # --- West Wing: Armored Motor-Bay & Munitions Forge (11 x 21 x 22) ---
    west = PieceBuilder("v3_str_lg_ferro_garrison_west", 11, 21, 22)
    west.foundation_skirt(0, 0, 10, 21, 5, "latexcraft:v3_geo_rock_layered_shale", "latexcraft:v3_struct_riveted_ferro_plating", "latexcraft:v3_struct_chrome_deck_tile", trim_block="latexcraft:v3_struct_ribbed_bulkhead")
    west.hollow_box(0, 5, 0, 10, 17, 21, wall="latexcraft:v3_struct_riveted_ferro_plating", floor="latexcraft:v3_struct_chrome_deck_tile", ceiling="latexcraft:v3_struct_riveted_ferro_plating")
    for y in (8, 13):
        for z in (4, 5, 15, 16):
            west.set(0, y, z, "latexcraft:v3_struct_armored_blast_window")
    west.machine(3, 6, 3, "latexcraft:steel_rubber_laminator", "east")
    west.machine(3, 6, 6, "latexcraft:industrial_vulcanizer", "east")
    west.decor(1, 9, 11, "latexcraft:v3_decor_vent_fan_louver", "east", mode=2)
    west.decor(1, 9, 12, "latexcraft:v3_decor_pressure_gauge_panel", "east", mode=1)
    west.chain_fixture(5, 17, 10, 2, "latexcraft:v3_decor_hanging_hook_rack", "east")
    west.framed_door(0, 6, 10, "east", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_citadel_reinforced_column", floor_block="latexcraft:v3_struct_chrome_deck_tile")
    west.chest(7, 6, 18, "north", loot)
    west.spawner(5, 6, 14, "latexcraft:vulcanized_juggernaut", 1, 2)
    west.fill_air(10, 6, 13, 10, 9, 16)
    west.jigsaw(10, 5, 14, "east", name="latexcraft:v3_lg_garrison_west_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_chrome_deck_tile")
    return {"core": core, "east": east, "west": west}


# ===========================================================================
# STRUCTURE 8: v3_str_lg_abyssal_dome_station (44 x 23 x 24, 3 pieces)
# Underwater reinforced glass research dome complex — FLUID-LOGGED EXTERIOR!
# ===========================================================================


def _build_reinforced_dome(
    p: PieceBuilder,
    cx: float,
    cz: float,
    y_floor: int,
    radius: float,
    ry: float,
    *,
    glass_id: str = "latexcraft:v3_struct_abyssal_dome_glass",
    rib_id: str = "latexcraft:v3_struct_citadel_reinforced_column",
    hull_id: str = "latexcraft:v3_struct_ribbed_bulkhead",
    floor_id: str = "latexcraft:v3_struct_chrome_deck_tile",
) -> None:
    """Carves a watertight underwater dome with dry air inside and structure_void outside."""
    y_max = int(y_floor + ry) + 1
    for y in range(y_floor, min(p.sy, y_max + 1)):
        for z in range(p.sz):
            for x in range(p.sx):
                dx, dz = x - cx, z - cz
                hdist = math.hypot(dx, dz)
                if y == y_floor:
                    if hdist <= radius + 0.4:
                        p.set(x, y, z, floor_id if hdist < radius - 0.6 else hull_id)
                else:
                    dy = y - y_floor
                    if dy <= 2:
                        if hdist < radius - 0.85:
                            p.clear(x, y, z)
                        elif hdist <= radius + 0.35:
                            p.set(x, y, z, hull_id)
                        continue
                    ell = math.sqrt((dx / radius) ** 2 + (dz / radius) ** 2 + ((dy - 2.0) / max(1.0, ry - 2.0)) ** 2)
                    if ell < 0.85:
                        p.clear(x, y, z)
                    elif ell <= 1.05:
                        if abs(dx) <= 0.7 or abs(dz) <= 0.7:
                            p.set(x, y, z, rib_id, {"axis": "y"})
                        else:
                            p.set(x, y, z, glass_id)


def build_abyssal_dome_station() -> dict[str, PieceBuilder]:
    loot = "latexcraft:chests/v3_str_lg_abyssal_dome_station"
    # --- Core Main Research Dome (20 x 23 x 24) ---
    core = PieceBuilder("v3_str_lg_abyssal_dome_station_core", 20, 23, 24, fill_void_exterior=True)
    core.foundation_skirt(0, 0, 19, 23, 5, "latexcraft:v3_geo_rock_abyssal_stone", "latexcraft:v3_struct_ribbed_bulkhead", "latexcraft:v3_struct_sunken_phosphor_bricks", trim_block="latexcraft:v3_struct_coral_veined_masonry")
    _build_reinforced_dome(core, 9.5, 11.5, 5, 9.2, 11.5)
    # Pressurized airlock tunnels reaching East (x=19) & West (x=0) at z=10..13, y=5..9
    for tx_range in (range(0, 4), range(16, 20)):
        for x in tx_range:
            for z in range(9, 15):
                core.set(x, 5, z, "latexcraft:v3_struct_chrome_deck_tile")
                core.set(x, 10, z, "latexcraft:v3_struct_ribbed_bulkhead")
                for y in range(6, 10):
                    if z in (9, 14):
                        core.set(x, y, z, "latexcraft:v3_struct_abyssal_dome_glass" if y in (7, 8) else "latexcraft:v3_struct_ribbed_bulkhead")
                    else:
                        core.clear(x, y, z)
    # Dry interior lab deck + central glowing mosaic floor + upper observation gallery (y=11)
    for z in range(7, 17):
        for x in range(5, 15):
            if math.hypot(x - 9.5, z - 11.5) <= 5.2:
                core.set(x, 5, z, "latexcraft:v3_struct_luminous_mosaic_floor")
    # Observation deck platform (y=11, x=7..12, z=6..9) + staircase
    core.fill(7, 11, 6, 12, 11, 9, "latexcraft:v3_struct_chrome_deck_tile")
    core.staircase(6, 6, 15, 6, "north", "latexcraft:v3_struct_ribbed_bulkhead_stairs", "latexcraft:v3_struct_ribbed_bulkhead")
    # Wave 1 Bio-Synthesis & Condenser lab apparatus + specimen tubes + pipe loop
    core.machine(8, 6, 7, "latexcraft:bio_resin_synthesizer", "south")
    core.machine(11, 6, 7, "latexcraft:vacuum_latex_condenser", "south")
    core.decor(9, 6, 11, "latexcraft:v3_decor_specimen_tube", "south", mode=2)
    core.decor(10, 6, 11, "latexcraft:v3_decor_specimen_tube", "south", mode=2)
    core.decor(9, 12, 7, "latexcraft:v3_decor_control_console", "south", mode=2)
    core.decor(10, 12, 7, "latexcraft:v3_decor_control_console", "south", mode=1)
    for x in range(7, 13):
        core.pipe(x, 9, 11)
    core.pipe(9, 7, 11)
    core.pipe(9, 8, 11)
    core.pipe(10, 7, 11)
    core.pipe(10, 8, 11)
    # Framed interior bulkhead doors on East & West tunnel entries
    core.framed_door(2, 6, 11, "east", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_citadel_reinforced_column", floor_block="latexcraft:v3_struct_chrome_deck_tile")
    core.framed_door(17, 6, 11, "west", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_citadel_reinforced_column", floor_block="latexcraft:v3_struct_chrome_deck_tile")
    # Exterior seabed fluid-logged beacons, anchor pillars, phosphor crystals & aquatic flora!
    for (ex, ez) in ((2, 2), (17, 2), (2, 21), (17, 21)):
        core.decor(ex, 6, ez, "latexcraft:v3_decor_sunken_anchor_pillar", "south", mode=1, latex_fluid="black_latex")
    core.decor(9, 6, 1, "latexcraft:v3_decor_abyssal_sonar_buoy", "north", mode=2, latex_fluid="black_latex")
    core.decor(10, 6, 22, "latexcraft:v3_decor_abyssal_sonar_buoy", "south", mode=2, latex_fluid="black_latex")
    for (kx, kz) in ((4, 2), (15, 2), (4, 21), (15, 21)):
        core.set(kx, 5, kz, "latexcraft:pearlescent_latex_shale")
        core.kelp_column(kx, 6, kz, 4, "latexcraft:v3_flora_aqua_neon_kelp", latex_fluid="black_latex")
    core.set(1, 5, 6, "latexcraft:v3_geo_gem_phosphor_budding_core")
    core.crystal(1, 6, 6, "latexcraft:v3_geo_gem_phosphor_cluster_large", "up", latex_fluid="black_latex")
    core.set(18, 5, 17, "latexcraft:v3_geo_gem_phosphor_budding_core")
    core.crystal(18, 6, 17, "latexcraft:v3_geo_gem_phosphor_cluster_large", "up", latex_fluid="black_latex")
    # Vault chests & spawner
    core.chest(8, 12, 8, "south", loot)
    core.chest(11, 12, 8, "south", loot)
    core.spawner(10, 6, 15, "latexcraft:latex_drone", 2, 3)
    core.jigsaw(19, 5, 12, "east", name="latexcraft:v3_lg_dome_east_out", target="latexcraft:v3_lg_dome_east_in", pool="latexcraft:v3_str_lg_abyssal_dome_station_east", final_state="latexcraft:v3_struct_chrome_deck_tile")
    core.jigsaw(0, 5, 12, "west", name="latexcraft:v3_lg_dome_west_out", target="latexcraft:v3_lg_dome_west_in", pool="latexcraft:v3_str_lg_abyssal_dome_station_west", final_state="latexcraft:v3_struct_chrome_deck_tile")

    # --- East Wing: Specimen Biosphere Dome (12 x 21 x 20) ---
    east = PieceBuilder("v3_str_lg_abyssal_dome_station_east", 12, 21, 20, fill_void_exterior=True)
    east.foundation_skirt(0, 0, 11, 19, 5, "latexcraft:v3_geo_rock_abyssal_stone", "latexcraft:v3_struct_ribbed_bulkhead", "latexcraft:v3_struct_sunken_phosphor_bricks", trim_block="latexcraft:v3_struct_coral_veined_masonry")
    _build_reinforced_dome(east, 5.5, 9.5, 5, 5.4, 8.5)
    # West pressurized tunnel aligning with core z=10..13 -> local z=8..11
    for x in range(0, 3):
        for z in range(7, 13):
            east.set(x, 5, z, "latexcraft:v3_struct_chrome_deck_tile")
            east.set(x, 10, z, "latexcraft:v3_struct_ribbed_bulkhead")
            for y in range(6, 10):
                if z in (7, 12):
                    east.set(x, y, z, "latexcraft:v3_struct_abyssal_dome_glass" if y in (7, 8) else "latexcraft:v3_struct_ribbed_bulkhead")
                else:
                    east.clear(x, y, z)
    # Interior aquarium specimen vat & consoles
    east.fill(5, 6, 8, 7, 8, 11, "latexcraft:v3_struct_abyssal_dome_glass")
    east.water(6, 6, 9)
    east.water(6, 7, 9)
    east.water(6, 6, 10)
    east.water(6, 7, 10)
    east.decor(6, 8, 9, "latexcraft:v3_decor_jelly_lantern", "west", mode=1, waterlogged=True, latex_fluid="none")
    east.decor(4, 6, 6, "latexcraft:v3_decor_specimen_tube", "south", mode=2)
    east.decor(4, 6, 13, "latexcraft:v3_decor_control_console", "north", mode=1)
    # Exterior fluid-logged reef props (strictly outside dome hull r > 5.8!)
    for (fx, fz) in ((2, 2), (9, 2), (2, 17), (9, 17)):
        east.set(fx, 5, fz, "latexcraft:pearlescent_latex_shale")
        east.fluid_log_block(fx, 6, fz, "latexcraft:v3_flora_aqua_abyssal_anemone", latex_fluid="black_latex")
    east.decor(10, 6, 3, "latexcraft:v3_decor_tide_brazier", "west", mode=1, latex_fluid="black_latex")
    east.decor(10, 6, 16, "latexcraft:v3_decor_sunken_anchor_pillar", "west", mode=1, latex_fluid="black_latex")
    east.chest(8, 6, 9, "west", loot)
    east.spawner(5, 6, 12, "latexcraft:abyssal_kraken_spawn", 1, 2)
    east.jigsaw(0, 5, 10, "west", name="latexcraft:v3_lg_dome_east_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_chrome_deck_tile")

    # --- West Wing: Hydrothermal Power & Diving Airlock Pod (12 x 21 x 20) ---
    west = PieceBuilder("v3_str_lg_abyssal_dome_station_west", 12, 21, 20, fill_void_exterior=True)
    west.foundation_skirt(0, 0, 11, 19, 5, "latexcraft:v3_geo_rock_abyssal_stone", "latexcraft:v3_struct_ribbed_bulkhead", "latexcraft:v3_struct_sunken_phosphor_bricks", trim_block="latexcraft:v3_struct_coral_veined_masonry")
    _build_reinforced_dome(west, 5.5, 9.5, 5, 5.4, 8.5)
    for x in range(9, 12):
        for z in range(7, 13):
            west.set(x, 5, z, "latexcraft:v3_struct_chrome_deck_tile")
            west.set(x, 10, z, "latexcraft:v3_struct_ribbed_bulkhead")
            for y in range(6, 10):
                if z in (7, 12):
                    west.set(x, y, z, "latexcraft:v3_struct_abyssal_dome_glass" if y in (7, 8) else "latexcraft:v3_struct_ribbed_bulkhead")
                else:
                    west.clear(x, y, z)
    west.decor(5, 6, 9, "latexcraft:v3_decor_fluid_manifold_hub", "east", mode=2)
    west.decor(7, 6, 6, "latexcraft:v3_decor_control_console", "south", mode=2)
    west.decor(4, 7, 13, "latexcraft:v3_decor_emergency_shutoff_lever", "north")
    west.machine(4, 6, 7, "latexcraft:vacuum_latex_condenser", "east")
    for (fx, fz) in ((1, 3), (9, 3), (1, 16), (9, 16)):
        west.set(fx, 5, fz, "latexcraft:pearlescent_latex_shale")
        west.fluid_log_block(fx, 6, fz, "latexcraft:v3_flora_aqua_thermal_tube_worm", latex_fluid="black_latex")
    west.decor(1, 6, 1, "latexcraft:v3_decor_abyssal_sonar_buoy", "east", mode=2, latex_fluid="black_latex")
    west.decor(1, 6, 18, "latexcraft:v3_decor_tide_brazier", "east", mode=1, latex_fluid="black_latex")
    west.chest(3, 6, 10, "east", loot)
    west.spawner(6, 6, 12, "latexcraft:coral_mimic_crab", 1, 2)
    west.jigsaw(11, 5, 10, "east", name="latexcraft:v3_lg_dome_west_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_chrome_deck_tile")
    return {"core": core, "east": east, "west": west}


# ===========================================================================
# STRUCTURE 9: v3_str_lg_obsidian_spire_keep (30 x 31 x 30, 3 pieces)
# Vertical dark-obsidian fortress clinging to volcanic crags
# ===========================================================================


def build_obsidian_spire_keep() -> dict[str, PieceBuilder]:
    loot = "latexcraft:chests/v3_str_lg_obsidian_spire_keep"
    # --- Core Vertical Keep (20 x 31 x 20) ---
    base = PieceBuilder("v3_str_lg_obsidian_spire_keep_core", 20, 31, 20)
    # Deep 6-block volcanic crag foundation skirt (y=0..5) clinging tightly to jagged slopes
    base.foundation_skirt(
        0, 0, 19, 19, 5,
        "latexcraft:v3_geo_rock_obsidian_cobble",
        "latexcraft:v3_struct_obsidian_latex_fortress_brick",
        "latexcraft:v3_struct_obsidian_latex_fortress_brick",
        trim_block="latexcraft:v3_struct_molten_veined_basalt_brick",
    )
    # Level 1: Entry Guardhouse (y=5..11, 20x20 footprint)
    base.hollow_box(
        0, 5, 0, 19, 11, 19,
        wall="latexcraft:v3_struct_obsidian_latex_fortress_brick",
        floor="latexcraft:v3_struct_obsidian_latex_fortress_brick",
        ceiling="latexcraft:v3_struct_obsidian_latex_fortress_brick",
    )
    # Level 2: Stepped Obsidian War Hall (y=11..18, 16x16 footprint inset at x=2..17, z=2..17)
    base.hollow_box(
        2, 11, 2, 17, 18, 17,
        wall="latexcraft:v3_struct_obsidian_latex_fortress_brick",
        floor="latexcraft:v3_struct_obsidian_latex_fortress_brick",
        ceiling="latexcraft:v3_struct_obsidian_latex_fortress_brick",
    )
    # Level 3: Crown Spire Sanctum (y=18..25, 12x12 footprint inset at x=4..15, z=4..15)
    base.hollow_box(
        4, 18, 4, 15, 25, 15,
        wall="latexcraft:v3_struct_obsidian_latex_fortress_brick",
        floor="latexcraft:v3_struct_obsidian_latex_fortress_brick",
        ceiling="latexcraft:v3_struct_molten_veined_basalt_brick",
    )
    # Corner Caldera Arena Pillars & Crimson Rune Accents + Spire Needles (y=26..30)
    for (cx, cz) in ((0, 0), (19, 0), (0, 19), (19, 19)):
        base.pillar(cx, 5, 12, cz, "latexcraft:v3_struct_caldera_arena_pillar")
        base.fluid_log_block(cx, 13, cz, "latexcraft:v3_geo_spire_twisted_basalt_fang")
    for (cx, cz) in ((2, 2), (17, 2), (2, 17), (17, 17)):
        base.pillar(cx, 11, 19, cz, "latexcraft:v3_struct_caldera_arena_pillar")
        base.fluid_log_block(cx, 20, cz, "latexcraft:v3_geo_spire_molten_vein_spike")
    for (cx, cz) in ((4, 4), (15, 4), (4, 15), (15, 15)):
        base.pillar(cx, 18, 27, cz, "latexcraft:v3_struct_caldera_arena_pillar")
        base.stalactite(cx, 28, cz, "latexcraft:v3_geo_spire_emissive_obsidian_needle", hanging=False)
    # Crown spire apex at center (x=8..11, z=8..11, y=26..30)
    base.fill(7, 26, 7, 12, 26, 12, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    base.fill(8, 27, 8, 11, 28, 11, "latexcraft:v3_struct_molten_veined_basalt_brick")
    base.set(9, 29, 9, "latexcraft:v3_struct_crimson_rune_tile")
    base.set(10, 29, 10, "latexcraft:v3_struct_crimson_rune_tile")
    base.stalactite(9, 30, 9, "latexcraft:v3_geo_spire_emissive_obsidian_needle", hanging=False)
    base.stalactite(10, 30, 10, "latexcraft:v3_geo_spire_emissive_obsidian_needle", hanging=False)

    # Interior grand staircases linking all 3 vertical tiers cleanly
    base.staircase(4, 6, 15, 6, "north", "latexcraft:v3_struct_obsidian_fortress_stairs", "latexcraft:v3_struct_obsidian_latex_fortress_brick", width=2)
    base.fill_air(4, 11, 9, 5, 11, 14)
    base.staircase(14, 12, 5, 7, "south", "latexcraft:v3_struct_obsidian_fortress_stairs", "latexcraft:v3_struct_obsidian_latex_fortress_brick", width=2)
    base.fill_air(14, 18, 6, 15, 18, 11)

    # Level 2 War Hall molten hearth & bone-rubber chandelier
    base.fill(8, 12, 8, 11, 12, 11, "latexcraft:v3_struct_molten_veined_basalt_brick")
    base.molten(9, 12, 9)
    base.molten(10, 12, 10)
    base.molten(9, 12, 10)
    base.molten(10, 12, 9)
    base.chain_fixture(9, 18, 9, 2, "latexcraft:v3_decor_bone_rubber_chandelier", "south")
    base.decor(3, 14, 9, "latexcraft:v3_decor_wall_sconce_molten", "east", mode=1)
    base.decor(16, 14, 9, "latexcraft:v3_decor_wall_sconce_molten", "west", mode=1)

    # Level 3 Crown Sanctum throne/altar, cinnabar crystals & treasure vault
    base.decor(9, 19, 6, "latexcraft:v3_decor_ancient_seal_monolith", "south", mode=2)
    base.decor(10, 19, 6, "latexcraft:v3_decor_boss_trophy_plinth", "south", mode=2)
    base.decor(6, 19, 9, "latexcraft:v3_decor_obsidian_brazier_black", "east", mode=1)
    base.decor(13, 19, 9, "latexcraft:v3_decor_obsidian_brazier_black", "west", mode=1)
    base.set(6, 18, 13, "latexcraft:v3_geo_gem_cinnabar_budding_core")
    base.crystal(6, 19, 13, "latexcraft:v3_geo_gem_cinnabar_cluster_large", "up")
    base.chest(8, 19, 5, "south", loot)
    base.chest(11, 19, 5, "south", loot)
    base.spawner(10, 6, 10, "latexcraft:obsidian_gargoyle_stalker", 1, 3)

    # South gate + East crag turret portal & North barbican portal
    base.framed_door(9, 6, 19, "north", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_caldera_arena_pillar", floor_block="latexcraft:v3_struct_obsidian_latex_fortress_brick")
    base.framed_door(10, 6, 19, "north", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_caldera_arena_pillar", floor_block="latexcraft:v3_struct_obsidian_latex_fortress_brick", hinge="right")
    base.fill_air(19, 6, 8, 19, 9, 11)
    base.fill_air(8, 6, 0, 11, 9, 0)
    base.jigsaw(19, 5, 10, "east", name="latexcraft:v3_lg_keep_east_out", target="latexcraft:v3_lg_keep_east_in", pool="latexcraft:v3_str_lg_obsidian_spire_keep_east", final_state="latexcraft:v3_struct_obsidian_latex_fortress_brick")
    base.jigsaw(10, 5, 0, "north", name="latexcraft:v3_lg_keep_north_out", target="latexcraft:v3_lg_keep_north_in", pool="latexcraft:v3_str_lg_obsidian_spire_keep_north", final_state="latexcraft:v3_struct_obsidian_latex_fortress_brick")

    # --- East Wing: Clinging Crag Buttress Watch-Turret (10 x 24 x 16) ---
    east = PieceBuilder("v3_str_lg_obsidian_spire_keep_east", 10, 24, 16)
    east.foundation_skirt(0, 0, 9, 15, 5, "latexcraft:v3_geo_rock_obsidian_cobble", "latexcraft:v3_struct_obsidian_latex_fortress_brick", "latexcraft:v3_struct_obsidian_latex_fortress_brick", trim_block="latexcraft:v3_struct_molten_veined_basalt_brick")
    east.hollow_box(0, 5, 0, 9, 19, 15, wall="latexcraft:v3_struct_obsidian_latex_fortress_brick", floor="latexcraft:v3_struct_obsidian_latex_fortress_brick", ceiling="latexcraft:v3_struct_obsidian_latex_fortress_brick")
    east.fill(1, 12, 1, 8, 12, 14, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    east.staircase(3, 6, 12, 7, "north", "latexcraft:v3_struct_obsidian_fortress_stairs", "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    east.fill_air(3, 12, 6, 3, 12, 11)
    for (cx, cz) in ((0, 0), (9, 0), (0, 15), (9, 15)):
        east.pillar(cx, 20, 22, cz, "latexcraft:v3_struct_caldera_arena_pillar")
        east.stalactite(cx, 23, cz, "latexcraft:v3_geo_spire_emissive_obsidian_needle", hanging=False)
    east.decor(5, 13, 3, "latexcraft:v3_decor_obsidian_brazier_black", "south", mode=1)
    east.decor(8, 9, 8, "latexcraft:v3_decor_wall_sconce_molten", "west", mode=1)
    east.chest(7, 13, 12, "west", loot)
    east.spawner(5, 6, 7, "latexcraft:vulcanized_juggernaut", 1, 2)
    east.fill_air(0, 6, 6, 0, 9, 9)
    east.jigsaw(0, 5, 8, "west", name="latexcraft:v3_lg_keep_east_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_obsidian_latex_fortress_brick")

    # --- North Wing: Barbican Rampart & Gatehouse (16 x 24 x 10) ---
    north = PieceBuilder("v3_str_lg_obsidian_spire_keep_north", 16, 24, 10)
    north.foundation_skirt(0, 0, 15, 9, 5, "latexcraft:v3_geo_rock_obsidian_cobble", "latexcraft:v3_struct_obsidian_latex_fortress_brick", "latexcraft:v3_struct_obsidian_latex_fortress_brick", trim_block="latexcraft:v3_struct_molten_veined_basalt_brick")
    north.hollow_box(0, 5, 0, 15, 17, 9, wall="latexcraft:v3_struct_obsidian_latex_fortress_brick", floor="latexcraft:v3_struct_obsidian_latex_fortress_brick", ceiling="latexcraft:v3_struct_obsidian_latex_fortress_brick")
    north.framed_door(7, 6, 0, "south", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_caldera_arena_pillar", floor_block="latexcraft:v3_struct_obsidian_latex_fortress_brick")
    north.framed_door(8, 6, 0, "south", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_caldera_arena_pillar", floor_block="latexcraft:v3_struct_obsidian_latex_fortress_brick", hinge="right")
    for x in range(0, 16):
        north.wall(x, 18, 0, "latexcraft:v3_struct_obsidian_fortress_wall")
    for cx in (1, 14):
        north.pillar(cx, 18, 22, 1, "latexcraft:v3_struct_caldera_arena_pillar")
        north.fluid_log_block(cx, 23, 1, "latexcraft:v3_geo_spire_molten_vein_spike")
    north.decor(3, 6, 3, "latexcraft:v3_decor_fanatic_banner_totem", "south", mode=1)
    north.decor(12, 6, 3, "latexcraft:v3_decor_fanatic_banner_totem", "south", mode=1)
    north.chest(13, 6, 7, "north", loot)
    north.spawner(4, 6, 6, "latexcraft:obsidian_cave_centipede", 1, 2)
    north.fill_air(6, 6, 9, 9, 9, 9)
    north.jigsaw(8, 5, 9, "south", name="latexcraft:v3_lg_keep_north_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_obsidian_latex_fortress_brick")
    return {"core": base, "east": east, "north": north}


# ===========================================================================
# STRUCTURE 10: v3_str_lg_alchemical_conservatory (36 x 25 x 36, 4-piece 2x2 Quad)
# Domed botanical latex-flora greenhouse & bio-synthesis hall
# ===========================================================================


def build_alchemical_conservatory() -> dict[str, PieceBuilder]:
    loot = "latexcraft:chests/v3_str_lg_alchemical_conservatory"
    quads = {"nw": (0, 0), "ne": (18, 0), "sw": (0, 18), "se": (18, 18)}
    pieces: dict[str, PieceBuilder] = {}
    cx_g, cz_g = 17.5, 17.5

    for q, (ox, oz) in quads.items():
        p = PieceBuilder(f"v3_str_lg_alchemical_conservatory_{q}", 18, 25, 18)
        # Circular/octagonal mossy stone plinth trimmed cleanly to dome radius (dist <= 17.5)
        for lx in range(18):
            for lz in range(18):
                gx, gz = ox + lx, oz + lz
                hdist = math.hypot(gx - cx_g, gz - cz_g)
                if hdist <= 17.6:
                    for y in range(0, 5):
                        blk = "latexcraft:v3_geo_rock_mossy_vulcanized" if y < 2 else ("latexcraft:v3_struct_opalescent_tile" if (y == 4 and hdist > 16.0) else "latexcraft:v3_struct_vulcanized_ashlar_bricks")
                        p.set(lx, y, lz, blk)
                    p.set(lx, 5, lz, "latexcraft:v3_struct_temple_flagstone_paving")
        # Grand domed glass conservatory envelope centered at (17.5, 17.5) across 36x36 quad!
        for y in range(6, 25):
            for lx in range(18):
                for lz in range(18):
                    gx, gz = ox + lx, oz + lz
                    dx, dz = gx - cx_g, gz - cz_g
                    hdist = math.hypot(dx, dz)
                    # Outer octagonal stone & glass curtain wall up to y=13, transitioning to glass dome y=13..24
                    if y <= 13:
                        if hdist <= 15.8:
                            p.clear(lx, y, lz)
                        elif hdist <= 17.0:
                            # Arched greenhouse mullions & glass bays
                            angle = (math.degrees(math.atan2(dz, dx)) + 360.0) % 360.0
                            is_rib = (angle % 30.0) < 6.0 or (angle % 30.0) > 24.0
                            in_gate = (y <= 10) and (abs(dx) <= 2.2 or abs(dz) <= 2.2)
                            if in_gate:
                                p.clear(lx, y, lz)
                            elif y in (6, 7, 13):
                                p.set(lx, y, lz, "latexcraft:v3_struct_vulcanized_ashlar_bricks")
                            elif is_rib:
                                p.pillar(lx, y, y, lz, "latexcraft:v3_struct_fluted_temple_column")
                            else:
                                p.set(lx, y, lz, "latexcraft:v3_struct_abyssal_dome_glass")
                    else:
                        dy = y - 13.0
                        ell = math.sqrt((dx / 16.6) ** 2 + (dz / 16.6) ** 2 + (dy / 11.2) ** 2)
                        if ell < 0.89:
                            p.clear(lx, y, lz)
                        elif ell <= 1.04:
                            if abs(dx) <= 0.9 or abs(dz) <= 0.9 or abs(abs(dx) - abs(dz)) <= 1.0:
                                p.set(lx, y, lz, "latexcraft:v3_struct_opalescent_tile")
                            else:
                                p.set(lx, y, lz, "latexcraft:v3_struct_abyssal_dome_glass")

        # Central botanical sap fountain pool at r <= 3.5 (white liquid latex surrounded by opalescent rim)
        for lx in range(18):
            for lz in range(18):
                gx, gz = ox + lx, oz + lz
                dist = math.hypot(gx - cx_g, gz - cz_g)
                if dist <= 3.0:
                    p.set(lx, 4, lz, "latexcraft:v3_struct_luminous_mosaic_floor")
                    p.white_latex(lx, 5, lz)
                elif dist <= 4.0:
                    p.set(lx, 5, lz, "latexcraft:v3_struct_opalescent_tile")
                elif 11.5 <= dist <= 15.2:
                    # Raised mezzanine botanical walkway ring at y=12
                    p.set(lx, 12, lz, "latexcraft:weeping_white_latex_planks")
        pieces[q] = p

    nw, ne, sw, se = pieces["nw"], pieces["ne"], pieces["sw"], pieces["se"]

    # NW Quadrant: Lush Rainforest Planter Bed (on real LatexFloraSoils!)
    nw.fill(5, 5, 5, 12, 5, 12, "latexcraft:dim_rubber_grass")
    nw.fill(4, 6, 4, 13, 6, 4, "latexcraft:weeping_white_latex_slab", {"type": "bottom", "waterlogged": "false"})
    nw.fill(4, 6, 13, 13, 6, 13, "latexcraft:weeping_white_latex_slab", {"type": "bottom", "waterlogged": "false"})
    for (fx, fz, fid) in (
        (6, 6, "latexcraft:v3_flora_fern_dewy"),
        (8, 6, "latexcraft:v3_flora_fern_tall"),
        (10, 6, "latexcraft:v3_flora_bush_amber_bud"),
        (6, 9, "latexcraft:v3_flora_bush_velvet_hedgerow"),
        (9, 9, "latexcraft:v3_flora_bush_rubber_berry"),
        (11, 11, "latexcraft:v3_flora_fern_ivory"),
    ):
        nw.fluid_log_block(fx, 6, fz, fid)
    nw.decor(14, 6, 14, "latexcraft:v3_decor_specimen_tube", "south", mode=2)
    nw.chest(8, 13, 7, "south", loot)
    nw.spawner(11, 6, 14, "latexcraft:rubber_weaver", 1, 2)

    # NE Quadrant: Bio-Synthesis Alchemy Hall (Wave 1 Machines + Pressurized Pipe Manifold)
    ne.machine(5, 6, 6, "latexcraft:bio_resin_synthesizer", "south")
    ne.machine(7, 6, 6, "latexcraft:latex_steel_infuser", "south")
    ne.machine(9, 6, 6, "latexcraft:vacuum_latex_condenser", "south")
    ne.machine(11, 6, 6, "latexcraft:polymer_centrifuge", "south")
    for x in range(5, 12):
        ne.pipe(x, 8, 6)
    ne.decor(8, 6, 10, "latexcraft:v3_decor_control_console", "north", mode=2)
    ne.decor(3, 6, 14, "latexcraft:v3_decor_conduit_obelisk", "west", mode=2)
    ne.chest(11, 6, 10, "west", loot)
    ne.chest(9, 13, 7, "south", loot)

    # SW Quadrant: Bioluminescent Fungal & Silicone Crystal Terrarium
    sw.fill(5, 5, 5, 12, 5, 12, "latexcraft:glowing_mycelium_turf")
    for (fx, fz, fid) in (
        (6, 6, "latexcraft:v3_flora_fungi_biolum_cluster"),
        (8, 7, "latexcraft:v3_flora_fungi_cyan_lantern"),
        (10, 6, "latexcraft:v3_flora_fungi_violet_parasol"),
        (7, 10, "latexcraft:v3_flora_fungi_cave_umbrella"),
        (10, 10, "latexcraft:v3_flora_fungi_molten_cap"),
    ):
        sw.fluid_log_block(fx, 6, fz, fid)
    sw.set(11, 5, 8, "latexcraft:v3_geo_gem_silicone_budding_core")
    sw.crystal(11, 6, 8, "latexcraft:v3_geo_gem_silicone_cluster_large", "up")
    sw.decor(14, 6, 3, "latexcraft:v3_decor_specimen_tube", "north", mode=2)
    sw.spawner(13, 6, 9, "latexcraft:crimson_tendril_weaver", 1, 2)

    # SE Quadrant: Exotic Spire-Flora Bed, Mezzanine Staircase & Botanical Archive
    se.fill(5, 5, 5, 11, 5, 10, "latexcraft:velvet_mossy_obsidian")
    for (fx, fz, fid) in (
        (6, 6, "latexcraft:v3_flora_spire_glass_orchid"),
        (8, 6, "latexcraft:v3_flora_spire_ember_thistle"),
        (10, 6, "latexcraft:v3_flora_spire_ash_succulent"),
        (7, 9, "latexcraft:v3_flora_spire_magma_bloom"),
    ):
        se.fluid_log_block(fx, 6, fz, fid)
    se.staircase(3, 6, 11, 7, "east", "latexcraft:weeping_white_latex_stairs", "latexcraft:weeping_white_latex_planks")
    se.decor(3, 6, 3, "latexcraft:v3_decor_ornate_temple_lectern", "south", mode=1)
    se.chest(9, 13, 10, "north", loot)
    se.spawner(5, 6, 13, "latexcraft:latex_prowler", 1, 2)

    # 2x2 Quadrant Jigsaw connectors at y=5
    nw.jigsaw(17, 5, 11, "east", name="latexcraft:v3_lg_cons_nw_e", target="latexcraft:v3_lg_cons_ne_w", pool="latexcraft:v3_str_lg_alchemical_conservatory_ne", final_state="latexcraft:v3_struct_temple_flagstone_paving")
    nw.jigsaw(11, 5, 17, "south", name="latexcraft:v3_lg_cons_nw_s", target="latexcraft:v3_lg_cons_sw_n", pool="latexcraft:v3_str_lg_alchemical_conservatory_sw", final_state="latexcraft:v3_struct_temple_flagstone_paving")
    ne.jigsaw(0, 5, 11, "west", name="latexcraft:v3_lg_cons_ne_w", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_temple_flagstone_paving")
    ne.jigsaw(6, 5, 17, "south", name="latexcraft:v3_lg_cons_ne_s", target="latexcraft:v3_lg_cons_se_n", pool="latexcraft:v3_str_lg_alchemical_conservatory_se", final_state="latexcraft:v3_struct_temple_flagstone_paving")
    sw.jigsaw(11, 5, 0, "north", name="latexcraft:v3_lg_cons_sw_n", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_temple_flagstone_paving")
    se.jigsaw(6, 5, 0, "north", name="latexcraft:v3_lg_cons_se_n", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_temple_flagstone_paving")

    return pieces


# ===========================================================================
# STRUCTURE 11: v3_str_lg_zealot_inquisition_hall (42 x 25 x 26, 3 pieces)
# Imposing courtroom & containment wing of latex fanatics
# ===========================================================================


def build_zealot_inquisition_hall() -> dict[str, PieceBuilder]:
    loot = "latexcraft:chests/v3_str_lg_zealot_inquisition_hall"
    # --- Core Grand Inquisition Courtroom (20 x 25 x 26) ---
    core = PieceBuilder("v3_str_lg_zealot_inquisition_hall_core", 20, 25, 26)
    core.foundation_skirt(
        0, 0, 19, 25, 5,
        "latexcraft:v3_geo_rock_rough_vulcanized",
        "latexcraft:v3_struct_temple_monolith_block",
        "latexcraft:v3_struct_temple_flagstone_paving",
        trim_block="latexcraft:v3_struct_carved_fanatic_relief_bricks",
    )
    core.hollow_box(
        0, 5, 0, 19, 19, 25,
        wall="latexcraft:v3_struct_temple_monolith_block",
        floor="latexcraft:v3_struct_temple_flagstone_paving",
        ceiling="latexcraft:v3_struct_temple_monolith_block",
    )
    # Vaulted gothic courtroom arches & colonnade
    for rz in (4, 10, 16, 22):
        core.pillar(1, 6, 17, rz, "latexcraft:v3_struct_fluted_temple_column")
        core.pillar(18, 6, 17, rz, "latexcraft:v3_struct_fluted_temple_column")
        for x in range(2, 18):
            core.set(x, 18, rz, "latexcraft:v3_struct_gothic_arch_trim")
        core.set(9, 18, rz, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        core.set(10, 18, rz, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    # High Judge Inquisitor Dais at North end (x=4..15, z=2..7, y=6..7)
    core.fill(4, 6, 2, 15, 7, 7, "latexcraft:v3_struct_molten_grouted_temple_bricks")
    for x in range(6, 14):
        core.stair(x, 6, 8, "latexcraft:v3_struct_temple_monolith_stairs", "north")
        core.stair(x, 7, 7, "latexcraft:v3_struct_temple_monolith_stairs", "north")
    core.decor(9, 8, 4, "latexcraft:v3_decor_ornate_temple_lectern", "south", mode=1)
    core.decor(10, 8, 4, "latexcraft:v3_decor_fanatic_effigy_statue", "south", mode=1)
    core.decor(6, 8, 4, "latexcraft:v3_decor_boss_trophy_plinth", "south", mode=2)
    core.decor(13, 8, 4, "latexcraft:v3_decor_boss_trophy_plinth", "south", mode=2)
    core.decor(5, 8, 6, "latexcraft:v3_decor_obsidian_brazier_crimson", "south", mode=1)
    core.decor(14, 8, 6, "latexcraft:v3_decor_obsidian_brazier_crimson", "south", mode=1)
    # Grand Rose Window behind the Judge's bench on North wall (z=0)
    for y in (11, 12, 13, 14):
        for x in (7, 8, 9, 10, 11, 12):
            core.decor(x, y, 0, "latexcraft:v3_decor_rose_window", "north", mode=1)
    # Velvet crimson carpet aisle + defendant trial dock (x=8..11, z=13..16)
    for z in range(9, 24):
        core.decor(9, 6, z, "latexcraft:v3_decor_velvet_altar_carpet", "south", mode=1)
        core.decor(10, 6, z, "latexcraft:v3_decor_velvet_altar_carpet", "south", mode=1)
    for x in (7, 12):
        for z in (13, 14, 15, 16):
            core.wall(x, 6, z, "latexcraft:v3_struct_temple_monolith_wall")
    # Hanging chandeliers & censers
    core.chain_fixture(9, 19, 12, 3, "latexcraft:v3_decor_bone_rubber_chandelier", "south")
    core.chain_fixture(10, 19, 19, 3, "latexcraft:v3_decor_chain_censer", "south")
    # Twin upper Spectator Galleries at y=12 (x=1..4 and x=15..18) + staircases
    core.fill(1, 12, 8, 4, 12, 22, "latexcraft:v3_struct_temple_flagstone_paving")
    core.fill(15, 12, 8, 18, 12, 22, "latexcraft:v3_struct_temple_flagstone_paving")
    for z in range(8, 23):
        core.wall(4, 13, z, "latexcraft:v3_struct_temple_monolith_wall")
        core.wall(15, 13, z, "latexcraft:v3_struct_temple_monolith_wall")
    core.staircase(2, 6, 23, 7, "north", "latexcraft:v3_struct_temple_monolith_stairs", "latexcraft:v3_struct_temple_monolith_block")
    core.staircase(17, 6, 23, 7, "north", "latexcraft:v3_struct_temple_monolith_stairs", "latexcraft:v3_struct_temple_monolith_block")
    # Pitched imposing roof gable y=20..24
    for step in range(5):
        y = 20 + step
        for z in range(0, 26):
            core.stair(step, y, z, "latexcraft:v3_struct_vulcanized_ashlar_stairs", "east")
            core.stair(19 - step, y, z, "latexcraft:v3_struct_vulcanized_ashlar_stairs", "west")
        core.fill(step + 1, y, 0, 18 - step, y, 25, "latexcraft:v3_struct_temple_monolith_block")
    # Imposing South gothic facade: fluted buttresses, crimson rose window & relief arch on courtroom entrance
    for cx in (0, 5, 14, 19):
        core.pillar(cx, 5, 20, 25, "latexcraft:v3_struct_fluted_temple_column")
    for y in (12, 13, 14, 15):
        for x in (7, 8, 9, 10, 11, 12):
            core.decor(x, y, 25, "latexcraft:v3_decor_rose_window", "south", mode=1)
    for x in (2, 3, 16, 17):
        core.set(x, 10, 25, "latexcraft:v3_struct_crimson_led_paneling")
        core.set(x, 14, 25, "latexcraft:v3_struct_molten_grouted_temple_bricks")
    for x in range(6, 14):
        core.set(x, 17, 25, "latexcraft:v3_struct_gothic_arch_trim")
    core.set(9, 24, 25, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    core.set(10, 24, 25, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    # South double entry portal + East Containment Wing & West Reliquary Archive portals
    core.framed_door(9, 6, 25, "north", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_fluted_temple_column", floor_block="latexcraft:v3_struct_temple_flagstone_paving")
    core.framed_door(10, 6, 25, "north", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_fluted_temple_column", floor_block="latexcraft:v3_struct_temple_flagstone_paving", hinge="right")
    for ex in (0, 19):
        core.fill_air(ex, 6, 12, ex, 9, 15)
        for z in range(12, 16):
            core.set(ex, 10, z, "latexcraft:v3_struct_carved_fanatic_relief_bricks")
    core.chest(2, 13, 9, "east", loot)
    core.chest(17, 13, 9, "west", loot)
    core.spawner(10, 6, 16, "latexcraft:latex_cultist", 2, 3)
    core.jigsaw(19, 5, 14, "east", name="latexcraft:v3_lg_inq_east_out", target="latexcraft:v3_lg_inq_east_in", pool="latexcraft:v3_str_lg_zealot_inquisition_hall_east", final_state="latexcraft:v3_struct_temple_flagstone_paving")
    core.jigsaw(0, 5, 14, "west", name="latexcraft:v3_lg_inq_west_out", target="latexcraft:v3_lg_inq_west_in", pool="latexcraft:v3_str_lg_zealot_inquisition_hall_west", final_state="latexcraft:v3_struct_temple_flagstone_paving")

    # --- East Wing: Fanatic Detention & Containment Cells (11 x 21 x 22) ---
    east = PieceBuilder("v3_str_lg_zealot_inquisition_hall_east", 11, 21, 22)
    east.foundation_skirt(0, 0, 10, 21, 5, "latexcraft:v3_geo_rock_rough_vulcanized", "latexcraft:v3_struct_ribbed_bulkhead", "latexcraft:v3_struct_chrome_deck_tile", trim_block="latexcraft:v3_struct_temple_monolith_block")
    east.hollow_box(0, 5, 0, 10, 17, 21, wall="latexcraft:v3_struct_ribbed_bulkhead", floor="latexcraft:v3_struct_chrome_deck_tile", ceiling="latexcraft:v3_struct_temple_monolith_block")
    # 3 Padded & Barred Containment Cells along East wall (x=5..9)
    for cell_z0 in (1, 8, 15):
        for y in range(6, 11):
            for x in range(5, 10):
                east.set(x, y, cell_z0, "latexcraft:padded_cell_wall")
            for z in range(cell_z0 + 1, min(21, cell_z0 + 6)):
                east.set(9, y, z, "latexcraft:padded_cell_wall")
                if y in (6, 7, 8):
                    east.bar(5, y, z, "latexcraft:steel_prison_bars")
                else:
                    east.set(5, y, z, "latexcraft:v3_struct_crimson_led_paneling")
        door_z = cell_z0 + 3
        if door_z < 20:
            east.framed_door(5, 6, door_z, "west", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_citadel_reinforced_column", floor_block="latexcraft:v3_struct_chrome_deck_tile")
            east.decor(7, 6, door_z, "latexcraft:v3_decor_specimen_tube", "west", mode=2)
    east.decor(2, 6, 3, "latexcraft:v3_decor_control_console", "east", mode=2)
    east.chain_fixture(3, 17, 11, 3, "latexcraft:v3_decor_hanging_hook_rack", "west")
    # Exterior crimson detention stripe & blast windows on East wing South face
    for x in (2, 4, 6, 8):
        east.set(x, 10, 21, "latexcraft:v3_struct_crimson_led_paneling")
        east.set(x, 13, 21, "latexcraft:v3_struct_armored_blast_window")
    east.chest(2, 6, 18, "north", loot)
    east.spawner(3, 6, 12, "latexcraft:spire_sentinel", 1, 2)
    east.fill_air(0, 6, 10, 0, 9, 13)
    east.jigsaw(0, 5, 12, "west", name="latexcraft:v3_lg_inq_east_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_chrome_deck_tile")

    # --- West Wing: Inquisition Archive & Reliquary Vault (11 x 21 x 22) ---
    west = PieceBuilder("v3_str_lg_zealot_inquisition_hall_west", 11, 21, 22)
    west.foundation_skirt(0, 0, 10, 21, 5, "latexcraft:v3_geo_rock_rough_vulcanized", "latexcraft:v3_struct_vulcanized_ashlar_bricks", "latexcraft:v3_struct_temple_flagstone_paving", trim_block="latexcraft:v3_struct_carved_fanatic_relief_bricks")
    west.hollow_box(0, 5, 0, 10, 17, 21, wall="latexcraft:v3_struct_vulcanized_ashlar_bricks", floor="latexcraft:v3_struct_temple_flagstone_paving", ceiling="latexcraft:v3_struct_temple_monolith_block")
    # Archive bookshelves & upper scripture loft (y=11)
    for z in (2, 3, 4, 16, 17, 18):
        for y in (6, 7, 8):
            west.set(1, y, z, "minecraft:bookshelf")
    west.fill(1, 11, 1, 9, 11, 8, "latexcraft:v3_struct_temple_flagstone_paving")
    west.staircase(3, 6, 14, 6, "north", "latexcraft:v3_struct_vulcanized_ashlar_stairs", "latexcraft:v3_struct_vulcanized_ashlar_bricks")
    west.decor(5, 6, 5, "latexcraft:v3_decor_ancient_seal_monolith", "east", mode=2)
    west.decor(5, 12, 3, "latexcraft:v3_decor_emissive_rune_pedestal", "south", mode=2)
    west.decor(7, 12, 3, "latexcraft:v3_decor_cracked_vault_lockbox", "south", mode=1)
    west.decor(2, 6, 11, "latexcraft:v3_decor_fanatic_banner_totem", "east", mode=1)
    # Exterior gothic archive rose windows & relief pilasters on West wing South face
    for x in (2, 3, 6, 7):
        west.decor(x, 10, 21, "latexcraft:v3_decor_rose_window", "south", mode=1)
        west.set(x, 14, 21, "latexcraft:v3_struct_molten_grouted_temple_bricks")
    west.chest(3, 12, 3, "south", loot)
    west.chest(5, 6, 18, "north", loot)
    west.spawner(6, 6, 12, "latexcraft:obsidian_gargoyle_stalker", 1, 2)
    west.fill_air(10, 6, 10, 10, 9, 13)
    west.jigsaw(10, 5, 12, "east", name="latexcraft:v3_lg_inq_west_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_temple_flagstone_paving")
    return {"core": core, "east": east, "west": west}


# ===========================================================================
# STRUCTURE 12: v3_str_lg_sovereign_viaduct (44 x 26 x 28, 3 pieces)
# Monumental arched vulcanized-stone bridge spanning canyons
# ===========================================================================


def build_sovereign_viaduct() -> dict[str, PieceBuilder]:
    loot = "latexcraft:chests/v3_str_lg_sovereign_viaduct"
    # --- Core Monumental Triumphal Bridge Span & Pier Vault (20 x 26 x 28) ---
    core = PieceBuilder("v3_str_lg_sovereign_viaduct_core", 20, 26, 28)
    # Deep canyon piers on West (x=0..5) and East (x=14..19), connected by y=0..2 canyon floor apron so 0 floating!
    core.fill(0, 0, 4, 19, 2, 23, "latexcraft:v3_geo_rock_rough_vulcanized")
    # Twin massive buttressed piers rising y=3..12 with hollow under-arch vault chamber in West pier
    core.fill(0, 3, 4, 5, 12, 23, "latexcraft:v3_struct_vulcanized_ashlar_bricks")
    core.fill(14, 3, 4, 19, 12, 23, "latexcraft:v3_struct_vulcanized_ashlar_bricks")
    # Carve secret Pier Vault Room inside West pier (x=1..4, y=4..9, z=9..18)
    core.fill_air(1, 4, 9, 4, 9, 18)
    core.fill(1, 3, 9, 4, 3, 18, "latexcraft:v3_struct_temple_flagstone_paving")
    core.framed_door(5, 4, 13, "east", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_fluted_temple_column", floor_block="latexcraft:v3_struct_temple_flagstone_paving")
    core.chest(2, 4, 11, "east", loot)
    core.chest(2, 4, 16, "east", loot)
    core.decor(4, 6, 10, "latexcraft:v3_decor_wall_sconce_molten", "west", mode=1)
    core.spawner(3, 4, 14, "latexcraft:spire_sentinel", 1, 2)

    # Grand Parabolic Vaulted Bridge Arch spanning x=6..13 over canyon chasm (deck at y=12, z=6..21)
    for x in range(6, 14):
        dx = abs(x - 9.5)
        arch_bot = int(10 - (dx / 4.2) ** 2 * 4.5)  # 10 at crown, ~6 at haunches
        for y in range(arch_bot, 13):
            for z in range(6, 22):
                blk = "latexcraft:v3_struct_gothic_arch_trim" if (y == arch_bot and z in (6, 21)) else "latexcraft:v3_struct_vulcanized_ashlar_bricks"
                core.set(x, y, z, blk)
    # Wide Sovereign Roadway Deck at y=12 (x=0..19, z=6..21)
    core.fill(0, 12, 6, 19, 12, 21, "latexcraft:v3_struct_temple_flagstone_paving")
    for x in range(0, 20):
        core.set(x, 12, 13, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        core.set(x, 12, 14, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        # Battlement parapets on North (z=6) & South (z=21) sides
        core.wall(x, 13, 6, "latexcraft:v3_struct_vulcanized_ashlar_wall")
        core.wall(x, 13, 21, "latexcraft:v3_struct_vulcanized_ashlar_wall")
    # Soaring Central Triumphal Arch Gatehouse crowning the bridge (x=6..13, y=13..25, z=5..22)
    for px in (6, 7, 12, 13):
        for pz in (5, 6, 7, 20, 21, 22):
            core.pillar(px, 13, 22, pz, "latexcraft:v3_struct_temple_monolith_block")
        core.pillar(px, 13, 22, 8, "latexcraft:v3_struct_fluted_temple_column")
        core.pillar(px, 13, 22, 19, "latexcraft:v3_struct_fluted_temple_column")
    # Upper Triumphal Entablature & Pediment (y=21..25, spanning z=5..22)
    core.fill(6, 21, 5, 13, 22, 22, "latexcraft:v3_struct_temple_monolith_block")
    core.fill(7, 23, 6, 12, 23, 21, "latexcraft:v3_struct_carved_fanatic_relief_bricks")
    core.fill(8, 24, 8, 11, 24, 19, "latexcraft:v3_struct_gothic_arch_trim")
    core.set(9, 25, 13, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    core.set(10, 25, 14, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    core.decor(9, 25, 8, "latexcraft:v3_decor_illuminated_waystone", "north", mode=2)
    core.decor(10, 25, 19, "latexcraft:v3_decor_illuminated_waystone", "south", mode=2)
    core.chain_fixture(9, 21, 13, 2, "latexcraft:v3_decor_suspended_cage_lantern", "east")
    core.chain_fixture(10, 21, 14, 2, "latexcraft:v3_decor_suspended_cage_lantern", "west")
    # Bridge streetlamp braziers & canyon stair descent inside East pier
    for bx in (2, 17):
        core.decor(bx, 13, 8, "latexcraft:v3_decor_obsidian_brazier_crimson", "south", mode=1)
        core.decor(bx, 13, 19, "latexcraft:v3_decor_obsidian_brazier_crimson", "north", mode=1)
    # Staircase inside East pier descending from deck y=12 down to canyon floor y=3!
    core.fill_air(15, 3, 9, 18, 11, 18)
    core.staircase(16, 3, 17, 9, "north", "latexcraft:v3_struct_vulcanized_ashlar_stairs", "latexcraft:v3_struct_vulcanized_ashlar_bricks", width=2)
    core.fill_air(16, 12, 9, 17, 12, 12)
    # Jigsaw connectors on East & West roadway deck at y=12 (z=14)
    core.jigsaw(19, 12, 14, "east", name="latexcraft:v3_lg_viaduct_east_out", target="latexcraft:v3_lg_viaduct_east_in", pool="latexcraft:v3_str_lg_sovereign_viaduct_east", final_state="latexcraft:v3_struct_temple_flagstone_paving")
    core.jigsaw(0, 12, 14, "west", name="latexcraft:v3_lg_viaduct_west_out", target="latexcraft:v3_lg_viaduct_west_in", pool="latexcraft:v3_str_lg_sovereign_viaduct_west", final_state="latexcraft:v3_struct_temple_flagstone_paving")

    # --- East Wing: Arched Approach Span & Tollgate Bastion (12 x 22 x 20) ---
    east = PieceBuilder("v3_str_lg_sovereign_viaduct_east", 12, 22, 20)
    east.fill(0, 0, 2, 11, 2, 17, "latexcraft:v3_geo_rock_rough_vulcanized")
    # Canyon pier at x=6..11, arched bridge span at x=0..5
    east.fill(6, 3, 2, 11, 12, 17, "latexcraft:v3_struct_vulcanized_ashlar_bricks")
    for x in range(0, 6):
        arch_bot = 8 + (5 - x) // 2
        for y in range(arch_bot, 13):
            for z in range(2, 18):
                east.set(x, y, z, "latexcraft:v3_struct_vulcanized_ashlar_bricks")
    east.fill(0, 12, 2, 11, 12, 17, "latexcraft:v3_struct_temple_flagstone_paving")
    for x in range(0, 12):
        east.set(x, 12, 9, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        east.set(x, 12, 10, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        east.wall(x, 13, 2, "latexcraft:v3_struct_vulcanized_ashlar_wall")
        east.wall(x, 13, 17, "latexcraft:v3_struct_vulcanized_ashlar_wall")
    # Tollhouse Bastion guarding North side of East deck (x=6..11, y=13..19, z=2..7)
    east.hollow_box(6, 12, 2, 11, 18, 7, wall="latexcraft:v3_struct_temple_monolith_block", floor="latexcraft:v3_struct_temple_flagstone_paving", ceiling="latexcraft:v3_struct_temple_monolith_block")
    east.framed_door(8, 13, 7, "south", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_fluted_temple_column", floor_block="latexcraft:v3_struct_temple_flagstone_paving")
    east.decor(9, 13, 4, "latexcraft:v3_decor_control_console", "south", mode=1)
    east.chest(7, 13, 3, "south", loot)
    east.spawner(8, 13, 13, "latexcraft:latex_cultist", 1, 2)
    east.decor(10, 19, 4, "latexcraft:v3_decor_obsidian_brazier_crimson", "west", mode=1)
    # West Jigsaw at y=12, z=10 (aligns with core z=14)
    east.jigsaw(0, 12, 10, "west", name="latexcraft:v3_lg_viaduct_east_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_temple_flagstone_paving")

    # --- West Wing: Arched Approach Span & Watchtower Bastion (12 x 22 x 20) ---
    west = PieceBuilder("v3_str_lg_sovereign_viaduct_west", 12, 22, 20)
    west.fill(0, 0, 2, 11, 2, 17, "latexcraft:v3_geo_rock_rough_vulcanized")
    west.fill(0, 3, 2, 5, 12, 17, "latexcraft:v3_struct_vulcanized_ashlar_bricks")
    for x in range(6, 12):
        arch_bot = 8 + (x - 6) // 2
        for y in range(arch_bot, 13):
            for z in range(2, 18):
                west.set(x, y, z, "latexcraft:v3_struct_vulcanized_ashlar_bricks")
    west.fill(0, 12, 2, 11, 12, 17, "latexcraft:v3_struct_temple_flagstone_paving")
    for x in range(0, 12):
        west.set(x, 12, 9, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        west.set(x, 12, 10, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        west.wall(x, 13, 2, "latexcraft:v3_struct_vulcanized_ashlar_wall")
        west.wall(x, 13, 17, "latexcraft:v3_struct_vulcanized_ashlar_wall")
    # Sovereign Watchtower Bastion on South side of West deck (x=0..5, y=13..20, z=12..17)
    west.hollow_box(0, 12, 12, 5, 19, 17, wall="latexcraft:v3_struct_temple_monolith_block", floor="latexcraft:v3_struct_temple_flagstone_paving", ceiling="latexcraft:v3_struct_temple_monolith_block")
    west.framed_door(3, 13, 12, "north", "latexcraft:v3_decor_bulkhead_door", frame_block="latexcraft:v3_struct_fluted_temple_column", floor_block="latexcraft:v3_struct_temple_flagstone_paving")
    west.decor(2, 13, 15, "latexcraft:v3_decor_fanatic_banner_totem", "north", mode=1)
    west.set(4, 12, 15, "latexcraft:v3_geo_gem_cinnabar_budding_core")
    west.crystal(4, 13, 15, "latexcraft:v3_geo_gem_cinnabar_cluster_medium", "up")
    west.decor(2, 20, 15, "latexcraft:v3_decor_illuminated_waystone", "east", mode=2)
    west.chest(1, 13, 14, "east", loot)
    west.spawner(3, 13, 6, "latexcraft:obsidian_gargoyle_stalker", 1, 2)
    west.jigsaw(11, 12, 10, "east", name="latexcraft:v3_lg_viaduct_west_in", target="minecraft:empty", pool="minecraft:empty", final_state="latexcraft:v3_struct_temple_flagstone_paving")
    return {"core": core, "east": east, "west": west}


# ===========================================================================
# Structure Specs, Worldgen JSONs, Balanced Structure Sets & MC 26.4 Loot
# ===========================================================================


def _u(min_v: int, max_v: int) -> dict[str, Any]:
    return {"type": "minecraft:uniform", "min_inclusive": min_v, "max_inclusive": max_v}


def _loot_entry(item_id: str, weight: int, min_c: int = 1, max_c: int = 1) -> dict[str, Any]:
    entry: dict[str, Any] = {"type": "minecraft:item", "name": item_id, "weight": weight}
    if max_c > 1 or min_c != 1:
        entry["modifier"] = {
            "type": "minecraft:set_count",
            "count": {"type": "minecraft:uniform", "min": min_c, "max": max_c},
        }
    return entry


def _make_loot_table(struct_id: str, core_entries: list[dict[str, Any]], rare_entries: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "type": "minecraft:chest",
        "random_sequence": f"latexcraft:chests/{struct_id}",
        "pools": [
            {
                "rolls": {"type": "minecraft:uniform", "min": 3, "max": 5},
                "entries": core_entries,
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                "entries": rare_entries,
            },
        ],
    }


STRUCTURE_SPECS: list[dict[str, Any]] = [
    {
        "id": "v3_str_lg_rubber_steel_refinery",
        "builder": build_rubber_steel_refinery,
        "start_piece": "core",
        "jigsaw_size": 2,
        "max_distance": 64,
        "start_height": -5,
        "heightmap": "WORLD_SURFACE_WG",
        "liquid_settings": "ignore_waterlogging",
        "terrain_adaptation": "beard_box",
        "biomes": [
            "latexcraft:v3_crys_chrome_monolith_plains",
            "latexcraft:v3_crys_shattered_containment_grounds",
            "latexcraft:v3_crys_electro_polymer_marsh",
            "latexcraft:v3_volc_vulcanized_ash_flats",
            "latexcraft:containment_citadel_grounds",
            "latexcraft:rubber_wastes",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:latex_drone", "count": _u(1, 2), "weight": 8},
                    {"type": "latexcraft:vulcanized_juggernaut", "count": 1, "weight": 5},
                    {"type": "latexcraft:spire_sentinel", "count": 1, "weight": 6},
                ],
            }
        },
        "loot": _make_loot_table(
            "v3_str_lg_rubber_steel_refinery",
            [
                _loot_entry("latexcraft:ferro_polymer_ingot", 10, 2, 5),
                _loot_entry("latexcraft:chrome_ferrite_ingot", 9, 2, 5),
                _loot_entry("latexcraft:elastium_ingot", 8, 2, 4),
                _loot_entry("latexcraft:vulcanizer_rubber_sheet", 9, 3, 6),
                _loot_entry("latexcraft:polymer_extruder_tubing", 8, 2, 5),
                _loot_entry("latexcraft:steel_laminator_composite_sheet", 7, 1, 3),
                _loot_entry("latexcraft:v3_decor_pressurized_pipe", 7, 3, 8),
                _loot_entry("latexcraft:v3_struct_chrome_deck_tile", 6, 4, 10),
            ],
            [
                _loot_entry("latexcraft:molten_latex_bucket", 6, 1, 1),
                _loot_entry("latexcraft:steel_laminator_containment_bulkhead", 5, 1, 2),
                _loot_entry("latexcraft:molten_foundry_tempered_plate", 6, 1, 3),
                _loot_entry("latexcraft:polymer_extruder_weapon_chassis", 4, 1, 1),
            ],
        ),
    },
    {
        "id": "v3_str_lg_fanatic_monastery",
        "builder": build_fanatic_monastery,
        "start_piece": "nw",
        "jigsaw_size": 3,
        "max_distance": 64,
        "start_height": -5,
        "heightmap": "WORLD_SURFACE_WG",
        "liquid_settings": "ignore_waterlogging",
        "terrain_adaptation": "beard_box",
        "biomes": [
            "latexcraft:v3_crys_fanatic_cathedral_wastes",
            "latexcraft:v3_crys_sovereign_crown_plateau",
            "latexcraft:v3_crys_alabaster_rubber_terraces",
            "latexcraft:v3_volc_shattered_gloss_monoliths",
            "latexcraft:obsidian_spire_highlands",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:latex_cultist", "count": _u(1, 2), "weight": 9},
                    {"type": "latexcraft:obsidian_gargoyle_stalker", "count": 1, "weight": 6},
                    {"type": "latexcraft:latex_prowler", "count": _u(1, 2), "weight": 5},
                ],
            }
        },
        "loot": _make_loot_table(
            "v3_str_lg_fanatic_monastery",
            [
                _loot_entry("latexcraft:cinnabar_crystal", 10, 2, 5),
                _loot_entry("latexcraft:obsidian_quartz_shard", 9, 3, 6),
                _loot_entry("latexcraft:aether_elastomer_shard", 7, 1, 3),
                _loot_entry("latexcraft:v3_struct_vulcanized_ashlar_bricks", 8, 6, 12),
                _loot_entry("latexcraft:v3_decor_obsidian_brazier_crimson", 6, 1, 2),
                _loot_entry("latexcraft:v3_decor_velvet_altar_carpet", 7, 3, 6),
                _loot_entry("latexcraft:v3_decor_rose_window", 5, 1, 2),
            ],
            [
                _loot_entry("latexcraft:infusion_chamber_relic_matrix", 5, 1, 2),
                _loot_entry("latexcraft:v3_decor_ancient_seal_monolith", 4, 1, 1),
                _loot_entry("latexcraft:aether_elastomer_ingot", 6, 1, 2),
                _loot_entry("latexcraft:v3_decor_crystal_resonance_bell", 4, 1, 1),
            ],
        ),
    },
    {
        "id": "v3_str_lg_volcanic_slag_foundry",
        "builder": build_volcanic_slag_foundry,
        "start_piece": "core",
        "jigsaw_size": 2,
        "max_distance": 64,
        "start_height": -5,
        "heightmap": "WORLD_SURFACE_WG",
        "liquid_settings": "ignore_waterlogging",
        "terrain_adaptation": "beard_box",
        "biomes": [
            "latexcraft:v3_volc_molten_latex_caldera",
            "latexcraft:v3_volc_black_lava_cascade_chasm",
            "latexcraft:v3_volc_sulfur_vent_basin",
            "latexcraft:v3_volc_magma_vein_pillars",
            "latexcraft:v3_volc_vulcanized_ash_flats",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:vulcanized_juggernaut", "count": 1, "weight": 7},
                    {"type": "latexcraft:abyssal_magma_salamander", "count": _u(1, 2), "weight": 8},
                    {"type": "latexcraft:basalt_burrower", "count": 1, "weight": 6},
                ],
            }
        },
        "loot": _make_loot_table(
            "v3_str_lg_volcanic_slag_foundry",
            [
                _loot_entry("latexcraft:vulcanite_ingot", 10, 2, 5),
                _loot_entry("latexcraft:vulcanite_crystal", 9, 2, 5),
                _loot_entry("latexcraft:molten_foundry_steel_ingot", 9, 2, 5),
                _loot_entry("latexcraft:molten_foundry_slag_catalyst", 8, 2, 4),
                _loot_entry("latexcraft:molten_foundry_obsidian_rubber_ingot", 7, 1, 3),
                _loot_entry("latexcraft:v3_struct_molten_veined_basalt_brick", 7, 4, 10),
                _loot_entry("latexcraft:v3_struct_scorched_chrome_grating", 6, 4, 8),
            ],
            [
                _loot_entry("latexcraft:molten_latex_bucket", 8, 1, 1),
                _loot_entry("latexcraft:molten_foundry_structural_beam", 6, 2, 4),
                _loot_entry("latexcraft:v3_decor_molten_crucible_vat", 4, 1, 1),
                _loot_entry("latexcraft:vulcanite_block", 4, 1, 1),
            ],
        ),
    },
    {
        "id": "v3_str_lg_sunken_aqueduct_ruins",
        "builder": build_sunken_aqueduct_ruins,
        "start_piece": "core",
        "jigsaw_size": 2,
        "max_distance": 64,
        "start_height": -5,
        "heightmap": "OCEAN_FLOOR_WG",
        "liquid_settings": "apply_waterlogging",
        "terrain_adaptation": "beard_box",
        "biomes": [
            "latexcraft:v3_aqua_bioluminescent_trench",
            "latexcraft:v3_aqua_luminous_kelp_abyss",
            "latexcraft:v3_aqua_sunken_resin_atoll",
            "latexcraft:v3_aqua_phosphor_tidepools",
            "latexcraft:v3_aqua_glowing_estuary",
            "latexcraft:v3_aqua_opalescent_latex_lagoon",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:abyssal_kraken_spawn", "count": 1, "weight": 7},
                    {"type": "latexcraft:coral_mimic_crab", "count": _u(1, 2), "weight": 8},
                    {"type": "latexcraft:abyssal_goo_hound", "count": 1, "weight": 5},
                ],
            },
            "water_creature": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:obsidian_eel_serpent", "count": _u(1, 2), "weight": 6},
                    {"type": "latexcraft:abyssal_seahorse_drake", "count": _u(1, 2), "weight": 5},
                ],
            },
        },
        "loot": _make_loot_table(
            "v3_str_lg_sunken_aqueduct_ruins",
            [
                _loot_entry("latexcraft:phosphor_crystal", 10, 3, 6),
                _loot_entry("latexcraft:abyssal_latexite_ingot", 9, 2, 4),
                _loot_entry("latexcraft:silicone_beryl_crystal", 8, 2, 5),
                _loot_entry("latexcraft:v3_struct_sunken_phosphor_bricks", 8, 6, 12),
                _loot_entry("latexcraft:v3_decor_jelly_lantern", 7, 1, 3),
                _loot_entry("latexcraft:v3_decor_tide_brazier", 6, 1, 2),
                _loot_entry("latexcraft:elixir_abyssal_depths", 7, 1, 2),
            ],
            [
                _loot_entry("latexcraft:vacuum_condenser_rubber_pearl", 6, 1, 3),
                _loot_entry("latexcraft:bio_synthesizer_neon_core", 5, 1, 2),
                _loot_entry("latexcraft:v3_decor_abyssal_sonar_buoy", 5, 1, 2),
                _loot_entry("latexcraft:abyssal_latexite_block", 4, 1, 1),
            ],
        ),
    },
    {
        "id": "v3_str_lg_hollow_tree_sanctuary",
        "builder": build_hollow_tree_sanctuary,
        "start_piece": "nw",
        "jigsaw_size": 3,
        "max_distance": 64,
        "start_height": -5,
        "heightmap": "WORLD_SURFACE_WG",
        "liquid_settings": "ignore_waterlogging",
        "terrain_adaptation": "beard_thin",
        "biomes": [
            "latexcraft:v3_lush_primeval_rubber_rainforest",
            "latexcraft:v3_lush_giant_canopy_sanctuary",
            "latexcraft:v3_lush_silkbark_oldgrowth",
            "latexcraft:v3_lush_emerald_gloss_jungle",
            "latexcraft:v3_lush_elastomer_mangroves",
            "latexcraft:velvet_rubber_forest",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:rubber_weaver", "count": _u(1, 2), "weight": 8},
                    {"type": "latexcraft:velvet_tentacle_mimic", "count": 1, "weight": 6},
                    {"type": "latexcraft:goo_swooper", "count": _u(1, 2), "weight": 6},
                ],
            }
        },
        "loot": _make_loot_table(
            "v3_str_lg_hollow_tree_sanctuary",
            [
                _loot_entry("latexcraft:elastium_ingot", 10, 2, 5),
                _loot_entry("latexcraft:bio_synthesizer_luminous_resin", 9, 2, 5),
                _loot_entry("latexcraft:prismatic_amber_gem", 8, 2, 4),
                _loot_entry("latexcraft:hollow_root_giant_log", 8, 6, 12),
                _loot_entry("latexcraft:banyan_rubber_log", 8, 6, 12),
                _loot_entry("latexcraft:v3_decor_illuminated_waystone", 6, 1, 2),
                _loot_entry("latexcraft:bio_synthesizer_gel", 7, 2, 5),
            ],
            [
                _loot_entry("latexcraft:aether_elastomer_ingot", 6, 1, 2),
                _loot_entry("latexcraft:v3_decor_petrified_tendril_arch", 5, 1, 2),
                _loot_entry("latexcraft:infusion_chamber_aether_core", 4, 1, 1),
                _loot_entry("latexcraft:elastium_block", 4, 1, 1),
            ],
        ),
    },
    {
        "id": "v3_str_lg_crystal_amphitheater",
        "builder": build_crystal_amphitheater,
        "start_piece": "nw",
        "jigsaw_size": 3,
        "max_distance": 64,
        "start_height": -5,
        "heightmap": "WORLD_SURFACE_WG",
        "liquid_settings": "ignore_waterlogging",
        "terrain_adaptation": "beard_box",
        "biomes": [
            "latexcraft:v3_crys_prismatic_quartz_spirelands",
            "latexcraft:v3_crys_cinnabar_crystal_steppe",
            "latexcraft:v3_crys_violet_resonant_dunes",
            "latexcraft:v3_crys_mirror_gloss_salt_flats",
            "latexcraft:v3_crys_sovereign_crown_plateau",
            "latexcraft:amethyst_crystal_savanna",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:amethyst_mimic_sentinel", "count": 1, "weight": 7},
                    {"type": "latexcraft:crystal_mantis_stalker", "count": _u(1, 2), "weight": 7},
                    {"type": "latexcraft:prismatic_crystal_wraith", "count": 1, "weight": 6},
                ],
            }
        },
        "loot": _make_loot_table(
            "v3_str_lg_crystal_amphitheater",
            [
                _loot_entry("latexcraft:prismatic_amber_gem", 10, 2, 5),
                _loot_entry("latexcraft:polished_obsidian_quartz", 9, 2, 5),
                _loot_entry("latexcraft:silicone_beryl_crystal", 9, 2, 5),
                _loot_entry("latexcraft:v3_struct_opalescent_tile", 8, 6, 12),
                _loot_entry("latexcraft:v3_struct_luminous_mosaic_floor", 7, 4, 8),
                _loot_entry("latexcraft:v3_decor_conduit_obelisk", 6, 1, 2),
                _loot_entry("latexcraft:v3_decor_emissive_rune_pedestal", 6, 1, 2),
            ],
            [
                _loot_entry("latexcraft:v3_decor_crystal_resonance_bell", 6, 1, 1),
                _loot_entry("latexcraft:prismatic_amber_block", 5, 1, 1),
                _loot_entry("latexcraft:infusion_chamber_coil_cell", 5, 1, 2),
                _loot_entry("latexcraft:infusion_chamber_aether_core", 4, 1, 1),
            ],
        ),
    },
    {
        "id": "v3_str_lg_ferro_garrison",
        "builder": build_ferro_garrison,
        "start_piece": "core",
        "jigsaw_size": 2,
        "max_distance": 64,
        "start_height": -5,
        "heightmap": "WORLD_SURFACE_WG",
        "liquid_settings": "ignore_waterlogging",
        "terrain_adaptation": "beard_box",
        "biomes": [
            "latexcraft:v3_crys_chrome_monolith_plains",
            "latexcraft:v3_crys_shattered_containment_grounds",
            "latexcraft:v3_volc_cinder_rubber_crags",
            "latexcraft:v3_volc_charred_polymer_canyon",
            "latexcraft:containment_citadel_grounds",
            "latexcraft:rubber_wastes",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:spire_sentinel", "count": 1, "weight": 8},
                    {"type": "latexcraft:latex_drone", "count": _u(1, 2), "weight": 8},
                    {"type": "latexcraft:vulcanized_juggernaut", "count": 1, "weight": 5},
                ],
            }
        },
        "loot": _make_loot_table(
            "v3_str_lg_ferro_garrison",
            [
                _loot_entry("latexcraft:ferro_polymer_plate", 10, 2, 5),
                _loot_entry("latexcraft:chrome_ferrite_plate", 9, 2, 5),
                _loot_entry("latexcraft:steel_laminator_armored_plate", 8, 1, 3),
                _loot_entry("latexcraft:steel_laminator_ballistic_mesh", 8, 2, 4),
                _loot_entry("latexcraft:polymer_extruder_armor_plate", 7, 1, 3),
                _loot_entry("latexcraft:v3_struct_armored_blast_window", 7, 4, 8),
                _loot_entry("latexcraft:v3_decor_bulkhead_door", 6, 1, 2),
            ],
            [
                _loot_entry("latexcraft:steel_laminator_boss_armor_lining", 5, 1, 2),
                _loot_entry("latexcraft:infusion_chamber_weapon_blank", 5, 1, 1),
                _loot_entry("latexcraft:ferro_polymer_block", 5, 1, 1),
                _loot_entry("latexcraft:v3_decor_control_console", 5, 1, 2),
            ],
        ),
    },
    {
        "id": "v3_str_lg_abyssal_dome_station",
        "builder": build_abyssal_dome_station,
        "start_piece": "core",
        "jigsaw_size": 2,
        "max_distance": 64,
        "start_height": -5,
        "heightmap": "OCEAN_FLOOR_WG",
        "liquid_settings": "ignore_waterlogging",
        "terrain_adaptation": "beard_box",
        "biomes": [
            "latexcraft:v3_aqua_bioluminescent_trench",
            "latexcraft:v3_aqua_midnight_jellyfish_sea",
            "latexcraft:v3_aqua_abyssal_thermal_chimneys",
            "latexcraft:v3_aqua_neon_coral_goo_reef",
            "latexcraft:v3_aqua_crystal_shore_sea",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:latex_drone", "count": _u(1, 2), "weight": 8},
                    {"type": "latexcraft:abyssal_kraken_spawn", "count": 1, "weight": 6},
                    {"type": "latexcraft:coral_mimic_crab", "count": _u(1, 2), "weight": 6},
                ],
            },
            "water_creature": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:abyssal_angler_leviathan", "count": 1, "weight": 5},
                    {"type": "latexcraft:pearlescent_jelly_leviathan", "count": 1, "weight": 5},
                ],
            },
        },
        "loot": _make_loot_table(
            "v3_str_lg_abyssal_dome_station",
            [
                _loot_entry("latexcraft:refined_silicone", 10, 2, 5),
                _loot_entry("latexcraft:phosphor_crystal", 9, 2, 5),
                _loot_entry("latexcraft:vacuum_condenser_mist_canister", 8, 1, 3),
                _loot_entry("latexcraft:v3_struct_abyssal_dome_glass", 8, 4, 10),
                _loot_entry("latexcraft:v3_decor_specimen_tube", 7, 1, 2),
                _loot_entry("latexcraft:v3_decor_abyssal_sonar_buoy", 6, 1, 2),
                _loot_entry("latexcraft:elixir_abyssal_depths", 8, 1, 2),
            ],
            [
                _loot_entry("latexcraft:bio_synthesizer_light_module", 6, 1, 2),
                _loot_entry("latexcraft:vacuum_condenser_rubber_pearl", 6, 1, 2),
                _loot_entry("latexcraft:steel_laminator_hydraulic_seal", 6, 2, 4),
                _loot_entry("latexcraft:phosphor_latexite_block", 4, 1, 1),
            ],
        ),
    },
    {
        "id": "v3_str_lg_obsidian_spire_keep",
        "builder": build_obsidian_spire_keep,
        "start_piece": "core",
        "jigsaw_size": 2,
        "max_distance": 64,
        "start_height": -5,
        "heightmap": "WORLD_SURFACE_WG",
        "liquid_settings": "ignore_waterlogging",
        "terrain_adaptation": "beard_box",
        "biomes": [
            "latexcraft:v3_volc_obsidian_spire_wastes",
            "latexcraft:v3_volc_emissive_needle_badlands",
            "latexcraft:v3_volc_cinder_rubber_crags",
            "latexcraft:v3_volc_shattered_gloss_monoliths",
            "latexcraft:v3_volc_magma_vein_pillars",
            "latexcraft:obsidian_spire_highlands",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:obsidian_gargoyle_stalker", "count": _u(1, 2), "weight": 8},
                    {"type": "latexcraft:vulcanized_juggernaut", "count": 1, "weight": 6},
                    {"type": "latexcraft:obsidian_cave_centipede", "count": 1, "weight": 6},
                ],
            }
        },
        "loot": _make_loot_table(
            "v3_str_lg_obsidian_spire_keep",
            [
                _loot_entry("latexcraft:obsidian_quartz_shard", 10, 3, 6),
                _loot_entry("latexcraft:cinnabar_crystal", 9, 2, 5),
                _loot_entry("latexcraft:vulcanite_ingot", 9, 2, 4),
                _loot_entry("latexcraft:v3_struct_obsidian_latex_fortress_brick", 8, 6, 12),
                _loot_entry("latexcraft:v3_struct_crimson_rune_tile", 7, 3, 6),
                _loot_entry("latexcraft:v3_decor_obsidian_brazier_black", 6, 1, 2),
                _loot_entry("latexcraft:molten_foundry_obsidian_rubber_ingot", 7, 1, 3),
            ],
            [
                _loot_entry("latexcraft:obsidian_quartz_block", 5, 1, 1),
                _loot_entry("latexcraft:v3_decor_bone_rubber_chandelier", 5, 1, 1),
                _loot_entry("latexcraft:molten_latex_bucket", 5, 1, 1),
                _loot_entry("latexcraft:infusion_chamber_relic_matrix", 4, 1, 2),
            ],
        ),
    },
    {
        "id": "v3_str_lg_alchemical_conservatory",
        "builder": build_alchemical_conservatory,
        "start_piece": "nw",
        "jigsaw_size": 3,
        "max_distance": 64,
        "start_height": -5,
        "heightmap": "WORLD_SURFACE_WG",
        "liquid_settings": "ignore_waterlogging",
        "terrain_adaptation": "beard_box",
        "biomes": [
            "latexcraft:v3_lush_weeping_white_canopy",
            "latexcraft:v3_lush_amber_sap_fen",
            "latexcraft:v3_lush_velvet_moss_highlands",
            "latexcraft:v3_lush_dewdrop_latex_meadow",
            "latexcraft:v3_lush_overgrown_vine_gorge",
            "latexcraft:metallic_canopy_glades",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:rubber_weaver", "count": _u(1, 2), "weight": 8},
                    {"type": "latexcraft:crimson_tendril_weaver", "count": 1, "weight": 6},
                    {"type": "latexcraft:latex_prowler", "count": 1, "weight": 6},
                ],
            }
        },
        "loot": _make_loot_table(
            "v3_str_lg_alchemical_conservatory",
            [
                _loot_entry("latexcraft:bio_synthesizer_gel", 10, 2, 5),
                _loot_entry("latexcraft:bio_synthesizer_luminous_resin", 9, 2, 5),
                _loot_entry("latexcraft:silicone_beryl_crystal", 9, 2, 4),
                _loot_entry("latexcraft:elastium_sheet", 8, 2, 5),
                _loot_entry("latexcraft:v3_decor_specimen_tube", 7, 1, 2),
                _loot_entry("latexcraft:weeping_white_latex_log", 7, 6, 12),
                _loot_entry("latexcraft:v3_struct_abyssal_dome_glass", 6, 4, 8),
            ],
            [
                _loot_entry("latexcraft:bio_synthesizer_neon_core", 6, 1, 2),
                _loot_entry("latexcraft:vacuum_condenser_mist_canister", 6, 1, 2),
                _loot_entry("latexcraft:silicone_beryl_block", 4, 1, 1),
                _loot_entry("latexcraft:aether_elastomer_ingot", 5, 1, 2),
            ],
        ),
    },
    {
        "id": "v3_str_lg_zealot_inquisition_hall",
        "builder": build_zealot_inquisition_hall,
        "start_piece": "core",
        "jigsaw_size": 2,
        "max_distance": 64,
        "start_height": -5,
        "heightmap": "WORLD_SURFACE_WG",
        "liquid_settings": "ignore_waterlogging",
        "terrain_adaptation": "beard_box",
        "biomes": [
            "latexcraft:v3_crys_fanatic_cathedral_wastes",
            "latexcraft:v3_crys_shattered_containment_grounds",
            "latexcraft:v3_crys_alabaster_rubber_terraces",
            "latexcraft:v3_volc_obsidian_spire_wastes",
            "latexcraft:crimson_resin_grottos",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:latex_cultist", "count": _u(1, 2), "weight": 9},
                    {"type": "latexcraft:spire_sentinel", "count": 1, "weight": 6},
                    {"type": "latexcraft:obsidian_gargoyle_stalker", "count": 1, "weight": 6},
                ],
            }
        },
        "loot": _make_loot_table(
            "v3_str_lg_zealot_inquisition_hall",
            [
                _loot_entry("latexcraft:cinnabar_crystal", 10, 2, 5),
                _loot_entry("latexcraft:vulcanizer_hardened_core", 8, 2, 4),
                _loot_entry("latexcraft:ferro_polymer_ingot", 9, 2, 4),
                _loot_entry("latexcraft:v3_struct_carved_fanatic_relief_bricks", 8, 4, 10),
                _loot_entry("latexcraft:v3_decor_fanatic_banner_totem", 6, 1, 2),
                _loot_entry("latexcraft:v3_decor_cracked_vault_lockbox", 6, 1, 2),
                _loot_entry("latexcraft:v3_decor_bulkhead_door", 6, 1, 2),
            ],
            [
                _loot_entry("latexcraft:infusion_chamber_relic_matrix", 6, 1, 2),
                _loot_entry("latexcraft:v3_decor_boss_trophy_plinth", 5, 1, 1),
                _loot_entry("latexcraft:cinnabar_resin_block", 5, 1, 1),
                _loot_entry("latexcraft:infusion_chamber_weapon_blank", 4, 1, 1),
            ],
        ),
    },
    {
        "id": "v3_str_lg_sovereign_viaduct",
        "builder": build_sovereign_viaduct,
        "start_piece": "core",
        "jigsaw_size": 2,
        "max_distance": 64,
        "start_height": -6,
        "heightmap": "WORLD_SURFACE_WG",
        "liquid_settings": "ignore_waterlogging",
        "terrain_adaptation": "beard_thin",
        "biomes": [
            "latexcraft:v3_volc_charred_polymer_canyon",
            "latexcraft:v3_volc_black_lava_cascade_chasm",
            "latexcraft:v3_lush_overgrown_vine_gorge",
            "latexcraft:v3_crys_prismatic_quartz_spirelands",
            "latexcraft:v3_crys_electro_polymer_marsh",
            "latexcraft:bioluminescent_abyss_canyon",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:spire_sentinel", "count": 1, "weight": 8},
                    {"type": "latexcraft:latex_cultist", "count": _u(1, 2), "weight": 7},
                    {"type": "latexcraft:obsidian_gargoyle_stalker", "count": 1, "weight": 6},
                ],
            }
        },
        "loot": _make_loot_table(
            "v3_str_lg_sovereign_viaduct",
            [
                _loot_entry("latexcraft:vulcanite_ingot", 9, 2, 5),
                _loot_entry("latexcraft:chrome_ferrite_ingot", 9, 2, 5),
                _loot_entry("latexcraft:molten_foundry_alloy_rod", 8, 2, 5),
                _loot_entry("latexcraft:v3_struct_vulcanized_ashlar_bricks", 9, 6, 14),
                _loot_entry("latexcraft:v3_struct_chiseled_sovereign_keystone", 7, 2, 6),
                _loot_entry("latexcraft:v3_struct_gothic_arch_trim", 7, 4, 8),
                _loot_entry("latexcraft:v3_decor_illuminated_waystone", 6, 1, 2),
            ],
            [
                _loot_entry("latexcraft:aether_elastomer_ingot", 6, 1, 2),
                _loot_entry("latexcraft:molten_foundry_structural_beam", 6, 2, 4),
                _loot_entry("latexcraft:steel_laminator_armored_plate", 5, 1, 2),
                _loot_entry("latexcraft:chrome_ferrite_block", 4, 1, 1),
            ],
        ),
    },
]

# 4 Balanced Structure Sets (Unique 32-bit salts, spacing 54..60, separation 25..28)
STRUCTURE_SETS: list[dict[str, Any]] = [
    {
        "id": "v3_str_lg_industrial_fortresses",
        "salt": 1342177283,
        "spacing": 56,
        "separation": 26,
        "exclusion_zone": {"other_set": "latexcraft:leviathan_citadel", "chunk_count": 4},
        "structures": [
            {"structure": "latexcraft:v3_str_lg_rubber_steel_refinery", "weight": 3},
            {"structure": "latexcraft:v3_str_lg_ferro_garrison", "weight": 3},
            {"structure": "latexcraft:v3_str_lg_sovereign_viaduct", "weight": 3},
        ],
    },
    {
        "id": "v3_str_lg_fanatic_citadels",
        "salt": 1342891037,
        "spacing": 58,
        "separation": 28,
        "exclusion_zone": {"other_set": "latexcraft:leviathan_citadel", "chunk_count": 4},
        "structures": [
            {"structure": "latexcraft:v3_str_lg_fanatic_monastery", "weight": 3},
            {"structure": "latexcraft:v3_str_lg_zealot_inquisition_hall", "weight": 3},
            {"structure": "latexcraft:v3_str_lg_crystal_amphitheater", "weight": 3},
        ],
    },
    {
        "id": "v3_str_lg_volcanic_strongholds",
        "salt": 1343519261,
        "spacing": 60,
        "separation": 28,
        "exclusion_zone": {"other_set": "latexcraft:leviathan_citadel", "chunk_count": 4},
        "structures": [
            {"structure": "latexcraft:v3_str_lg_volcanic_slag_foundry", "weight": 3},
            {"structure": "latexcraft:v3_str_lg_obsidian_spire_keep", "weight": 3},
        ],
    },
    {
        "id": "v3_str_lg_sanctuaries_and_abyss",
        "salt": 1344198433,
        "spacing": 54,
        "separation": 25,
        "exclusion_zone": {"other_set": "latexcraft:leviathan_citadel", "chunk_count": 4},
        "structures": [
            {"structure": "latexcraft:v3_str_lg_sunken_aqueduct_ruins", "weight": 3},
            {"structure": "latexcraft:v3_str_lg_abyssal_dome_station", "weight": 3},
            {"structure": "latexcraft:v3_str_lg_hollow_tree_sanctuary", "weight": 3},
            {"structure": "latexcraft:v3_str_lg_alchemical_conservatory", "weight": 3},
        ],
    },
]


# ===========================================================================
# Exhaustive Validator & 3D MC 26.4 Jigsaw Assembly Simulator
# ===========================================================================


def load_known_blockstates() -> dict[str, dict[str, set[str]]]:
    """Loads all real latexcraft blockstate IDs and variant properties from disk."""
    out: dict[str, dict[str, set[str]]] = {}
    for p in sorted((ASSETS_ROOT / "blockstates").glob("*.json")):
        d = json.loads(p.read_text("utf-8"))
        props: dict[str, set[str]] = {}
        if "variants" in d:
            for k in d["variants"]:
                if not k:
                    continue
                for pair in k.split(","):
                    if "=" in pair:
                        pk, pv = pair.split("=", 1)
                        props.setdefault(pk, set()).add(pv)
        elif "multipart" in d:
            for m in d["multipart"]:
                w = m.get("when", {})
                for pk, pv in w.items():
                    if pk in ("OR", "AND"):
                        for sub in pv:
                            for sk, sv in sub.items():
                                for v in str(sv).split("|"):
                                    props.setdefault(sk, set()).add(v)
                    else:
                        for v in str(pv).split("|"):
                            props.setdefault(pk, set()).add(v)
        out[p.stem] = props
    return out


def load_known_items() -> set[str]:
    return {f"latexcraft:{p.stem}" for p in (ASSETS_ROOT / "items").glob("*.json")}


def load_known_biomes() -> set[str]:
    return {
        f"latexcraft:{p.stem}"
        for p in (DATA_ROOT / "worldgen" / "biome").glob("*.json")
        if not p.stem.startswith("_")
    }


def validate_piece(piece: PieceBuilder, known_bs: dict[str, dict[str, set[str]]], valid_loot_tables: set[str]) -> dict[str, int]:
    piece.solve_connections()
    errors: list[str] = []
    chests = 0
    spawners = 0
    jigsaws = 0

    # 1. Block ID, blockstate property, and per-block placement rules
    for (x, y, z), (bid, props, be) in piece.grid.items():
        if bid.startswith("latexcraft:"):
            short = bid.split(":", 1)[1]
            if short not in known_bs:
                errors.append(f"Unknown latexcraft block '{bid}' at ({x},{y},{z})")
                continue
            bs_props = known_bs[short]
            for pk, pv in props.items():
                if pk == "waterlogged":
                    if pv not in ("true", "false"):
                        errors.append(f"Bad waterlogged={pv} on {bid}")
                elif pk == "latex_fluid":
                    if pv not in ("none", "black_latex", "white_latex", "liquid_goo"):
                        errors.append(f"Bad latex_fluid={pv} on {bid}")
                elif pk in ("distance", "persistent") and bid.endswith("_leaves"):
                    continue
                elif pk == "powered" and bid.endswith("_door"):
                    if pv not in ("true", "false"):
                        errors.append(f"Bad powered={pv} on {bid}")
                elif pk == "level" and bid in FLUID_BLOCKS:
                    if pv != "0":
                        errors.append(f"Bad level={pv} on {bid}")
                elif bid in V3_WALL_BLOCKS and pk in ("north", "south", "east", "west", "up"):
                    continue
                elif bid in BAR_BLOCKS and pk in ("north", "south", "east", "west"):
                    continue
                elif bid == "latexcraft:v3_decor_pressurized_pipe" and pk in ("north", "south", "east", "west", "up", "down", "pressurized"):
                    continue
                elif bid == "latexcraft:latex_tank_small" and pk in ("facing", "liquid", "part", "controller"):
                    if pk == "liquid" and pv not in ("empty", "black_latex", "white_latex", "goo"):
                        errors.append(f"Bad latex_tank_small.liquid={pv} at ({x},{y},{z})")
                    continue
                else:
                    if pk not in bs_props:
                        errors.append(f"Invalid property '{pk}' on {bid} at ({x},{y},{z}) (valid={sorted(bs_props)})")
                    elif pv not in bs_props[pk]:
                        errors.append(f"Invalid value '{pv}' for {bid}.{pk} (valid={sorted(bs_props[pk])})")
        elif bid.startswith("minecraft:"):
            if bid not in ALLOWED_VANILLA_BLOCKS:
                errors.append(f"Unexpected vanilla block '{bid}' at ({x},{y},{z})")
        else:
            errors.append(f"Unexpected namespace '{bid}' at ({x},{y},{z})")

        # Doors: paired halves + solid floor + flanking jambs + lintel
        if bid.endswith("_door") and props.get("half") == "lower":
            up = piece.get(x, y + 1, z)
            if not up or up[0] != bid or up[1].get("half") != "upper":
                errors.append(f"Unpaired door at ({x},{y},{z})")
            below_id = piece.get_id(x, y - 1, z)
            if not is_full_cube_id(below_id, piece.get_props(x, y - 1, z)):
                errors.append(f"Door on non-full floor '{below_id}' at ({x},{y},{z})")
            lintel_id = piece.get_id(x, y + 2, z)
            if not is_full_cube_id(lintel_id, piece.get_props(x, y + 2, z)):
                errors.append(f"Door missing solid lintel '{lintel_id}' at ({x},{y},{z})")
        # Stairs: bottom stairs must have >= 2 blocks headroom
        if bid.endswith("_stairs") and props.get("half") == "bottom":
            for hy in (1, 2):
                if piece.in_bounds(x, y + hy, z):
                    ab = piece.get_id(x, y + hy, z)
                    if ab not in ("minecraft:air", "minecraft:structure_void", "minecraft:water"):
                        errors.append(f"Blocked stair headroom at ({x},{y},{z})+{hy} by {ab}")
        # Wall-mounted fixtures: solid wall behind facing
        if bid in WALL_MOUNTED_DECOR_IDS:
            dx, dy, dz = DIR_DELTA[OPPOSITE_DIR[props["facing"]]]
            sup = piece.get_id(x + dx, y + dy, z + dz)
            if not is_full_cube_id(sup, piece.get_props(x + dx, y + dy, z + dz)):
                errors.append(f"Floating wall decor {bid} at ({x},{y},{z}) backing={sup}")
        # Hanging fixtures: ceiling or iron_chain above
        if bid in HANGING_DECOR_IDS:
            ab = piece.get_id(x, y + 1, z)
            if ab != "minecraft:iron_chain" and not is_full_cube_id(ab, piece.get_props(x, y + 1, z)):
                errors.append(f"Floating hanging decor {bid} at ({x},{y},{z}) above={ab}")
        # Bars/railings: must sit on full cube or another bar
        if bid in BAR_BLOCKS:
            bl = piece.get_id(x, y - 1, z)
            if bl not in BAR_BLOCKS and not is_full_cube_id(bl, piece.get_props(x, y - 1, z)):
                errors.append(f"Bar/railing {bid} on non-full block {bl} at ({x},{y},{z})")
        # Chests
        if bid == "minecraft:chest":
            chests += 1
            ab = piece.get_id(x, y + 1, z)
            if ab not in ("minecraft:air", "minecraft:water", "minecraft:structure_void"):
                errors.append(f"Chest blocked above at ({x},{y},{z}) by {ab}")
            bl = piece.get_id(x, y - 1, z)
            if not is_full_cube_id(bl, piece.get_props(x, y - 1, z)):
                errors.append(f"Chest on non-full floor {bl} at ({x},{y},{z})")
            lt = be["LootTable"].value if be and "LootTable" in be else ""
            if lt not in valid_loot_tables:
                errors.append(f"Chest references unknown LootTable '{lt}' at ({x},{y},{z})")
        if bid == "minecraft:spawner":
            spawners += 1
            ent = be["SpawnData"].value["entity"].value["id"].value if be else ""
            if ent not in NON_BOSS_ENTITIES:
                errors.append(f"Spawner entity '{ent}' invalid/boss at ({x},{y},{z})")
        if bid == "minecraft:jigsaw":
            jigsaws += 1

    # 2. 6-Neighbor BFS connectivity from y=0 foundation skirt (matches LatexStructureTemplatesIntegrityTest!)
    non_air = {
        pos
        for pos, (bid, _, _) in piece.grid.items()
        if bid not in ("minecraft:air", "minecraft:cave_air", "minecraft:void_air", "minecraft:structure_void")
    }
    y0_solid = [p for p in non_air if p[1] == 0]
    y1_solid = sum(1 for p in non_air if p[1] == 1)
    y2_solid = sum(1 for p in non_air if p[1] == 2)
    min_y0 = max(4, min(piece.sx, piece.sz))
    if len(y0_solid) < min_y0 or y1_solid == 0 or y2_solid == 0:
        errors.append(f"Weak foundation skirt: y0={len(y0_solid)} (min {min_y0}), y1={y1_solid}, y2={y2_solid}")

    visited = set(y0_solid)
    q: collections.deque[tuple[int, int, int]] = collections.deque(y0_solid)
    while q:
        cx, cy, cz = q.popleft()
        for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
            nb = (cx + dx, cy + dy, cz + dz)
            if nb in non_air and nb not in visited:
                visited.add(nb)
                q.append(nb)
    floating = non_air - visited
    if floating:
        sample = [(p, piece.get_id(*p)) for p in sorted(floating)[:6]]
        errors.append(f"Found {len(floating)} floating/disconnected blocks! sample={sample}")

    if errors:
        raise AssertionError(f"Validation FAILED for {piece.name}:\n  - " + "\n  - ".join(errors))
    return {"blocks": len(non_air), "chests": chests, "spawners": spawners, "jigsaws": jigsaws}


def _rot_dir(d: str, steps: int) -> str:
    for _ in range(steps % 4):
        d = CW_DIR[d]
    return d


def _rot_pos(pos: tuple[int, int, int], sx: int, sz: int, steps: int) -> tuple[int, int, int]:
    x, y, z = pos
    for _ in range(steps % 4):
        x, z = sz - 1 - z, x
        sx, sz = sz, sx
    return (x, y, z)


def simulate_jigsaw_assembly(struct_id: str, start_piece: str, pieces: dict[str, PieceBuilder], max_depth: int) -> tuple[int, int, int]:
    """Simulates exact MC 26.4 Jigsaw assembly across all 4 rotations verifying 0 overlaps and 100% attachment."""
    pool_to_piece = {f"latexcraft:{struct_id}_{k}": k for k in pieces}

    def get_jigsaws(p: PieceBuilder) -> list[dict[str, Any]]:
        out = []
        for pos, (bid, props, be) in p.grid.items():
            if bid == "minecraft:jigsaw" and be is not None:
                facing = props["orientation"].split("_")[0]
                out.append(
                    {
                        "pos": pos,
                        "facing": facing,
                        "name": be["name"].value,
                        "target": be["target"].value,
                        "pool": be["pool"].value,
                    }
                )
        return out

    assembled_size = (0, 0, 0)
    for rot0 in range(4):
        placed: list[tuple[str, tuple[int, int, int], tuple[int, int, int], int]] = []
        p0 = pieces[start_piece]
        sz0 = (p0.sx, p0.sy, p0.sz) if rot0 % 2 == 0 else (p0.sz, p0.sy, p0.sx)
        placed.append((start_piece, (0, 0, 0), sz0, rot0))
        queue: collections.deque[tuple[int, int]] = collections.deque([(0, 0)])

        while queue:
            idx, depth = queue.popleft()
            if depth >= max_depth:
                continue
            pkey, origin, _, prot = placed[idx]
            p = pieces[pkey]
            for j in get_jigsaws(p):
                if j["pool"] == "minecraft:empty":
                    continue
                child_key = pool_to_piece.get(j["pool"])
                assert child_key is not None, f"{struct_id}: jigsaw pool '{j['pool']}' not found!"
                cp = pieces[child_key]
                jpos_rot = _rot_pos(j["pos"], p.sx, p.sz, prot)
                jface_rot = _rot_dir(j["facing"], prot)
                dx, dy, dz = DIR_DELTA[jface_rot]
                target_world = (origin[0] + jpos_rot[0] + dx, origin[1] + jpos_rot[1] + dy, origin[2] + jpos_rot[2] + dz)

                # Find matching incoming jigsaw on child
                matched = False
                for cj in get_jigsaws(cp):
                    if cj["name"] != j["target"]:
                        continue
                    needed_face = OPPOSITE_DIR[jface_rot]
                    for crot in range(4):
                        if _rot_dir(cj["facing"], crot) == needed_face:
                            cj_rot = _rot_pos(cj["pos"], cp.sx, cp.sz, crot)
                            c_orig = (
                                target_world[0] - cj_rot[0],
                                target_world[1] - cj_rot[1],
                                target_world[2] - cj_rot[2],
                            )
                            c_sz = (cp.sx, cp.sy, cp.sz) if crot % 2 == 0 else (cp.sz, cp.sy, cp.sx)
                            # Verify ZERO bounding-box overlap with all already-placed pieces
                            ax0, ay0, az0 = c_orig
                            ax1, ay1, az1 = ax0 + c_sz[0] - 1, ay0 + c_sz[1] - 1, az0 + c_sz[2] - 1
                            for okey, (bx0, by0, bz0), (bsx, bsy, bsz), _ in placed:
                                bx1, by1, bz1 = bx0 + bsx - 1, by0 + bsy - 1, bz0 + bsz - 1
                                overlap = not (ax1 < bx0 or ax0 > bx1 or ay1 < by0 or ay0 > by1 or az1 < bz0 or az0 > bz1)
                                assert not overlap, (
                                    f"{struct_id} rot={rot0*90}: OVERLAP between {child_key} "
                                    f"[{ax0}..{ax1},{ay0}..{ay1},{az0}..{az1}] and {okey} "
                                    f"[{bx0}..{bx1},{by0}..{by1},{bz0}..{bz1}]"
                                )
                            new_idx = len(placed)
                            placed.append((child_key, c_orig, c_sz, crot))
                            queue.append((new_idx, depth + 1))
                            matched = True
                            break
                    if matched:
                        break
                assert matched, f"{struct_id} rot={rot0*90}: failed to attach {child_key} from {pkey}!"

        assert len(placed) == len(pieces), (
            f"{struct_id} rot={rot0*90}: expected {len(pieces)} pieces assembled, got {len(placed)}"
        )
        min_x = min(o[0] for _, o, _, _ in placed)
        min_y = min(o[1] for _, o, _, _ in placed)
        min_z = min(o[2] for _, o, _, _ in placed)
        max_x = max(o[0] + sz[0] for _, o, sz, _ in placed)
        max_y = max(o[1] + sz[1] for _, o, sz, _ in placed)
        max_z = max(o[2] + sz[2] for _, o, sz, _ in placed)
        if rot0 == 0:
            assembled_size = (max_x - min_x, max_y - min_y, max_z - min_z)
    return assembled_size


def check_unique_salts() -> None:
    existing: dict[int, str] = {}
    our_names = {f"{s['id']}.json" for s in STRUCTURE_SETS}
    for p in (DATA_ROOT / "worldgen" / "structure_set").glob("*.json"):
        if p.name in our_names:
            continue
        d = json.loads(p.read_text("utf-8"))
        salt = d.get("placement", {}).get("salt")
        if isinstance(salt, int):
            existing[salt] = p.name
    cristel_dir = REPO_ROOT / "config" / "cristellib"
    if cristel_dir.is_dir():
        for p in cristel_dir.rglob("*.json*"):
            txt = p.read_text("utf-8", errors="ignore")
            for m in re.findall(r'"?salt"?\s*:\s*(\d+)', txt):
                existing.setdefault(int(m), p.name)
    seen_ours: set[int] = set()
    for ss in STRUCTURE_SETS:
        salt = ss["salt"]
        assert salt not in existing, f"Salt collision for {ss['id']}: {salt} already used by {existing[salt]}"
        assert salt not in seen_ours, f"Duplicate salt inside STRUCTURE_SETS: {salt}"
        seen_ours.add(salt)
        assert 52 <= ss["spacing"] <= 68, f"{ss['id']} spacing {ss['spacing']} outside [52..68]"
        assert 24 <= ss["separation"] <= 32, f"{ss['id']} separation {ss['separation']} outside [24..32]"
        assert ss["separation"] < ss["spacing"], f"{ss['id']} separation >= spacing"


def main() -> int:
    known_bs = load_known_blockstates()
    known_items = load_known_items()
    known_biomes = load_known_biomes()
    valid_loot_tables = {f"latexcraft:chests/{spec['id']}" for spec in STRUCTURE_SPECS}

    check_unique_salts()

    total_pieces = 0
    total_chests = 0
    total_spawners = 0
    total_blocks = 0
    fragment_tags: dict[str, list[str]] = {}
    structures_meta: list[dict[str, Any]] = []

    for spec in STRUCTURE_SPECS:
        sid = spec["id"]
        # Validate biomes
        for b in spec["biomes"]:
            assert b in known_biomes, f"{sid}: unknown biome '{b}'"
        # Validate loot table items & MC 26.4 strictness
        lt_json = spec["loot"]
        lt_raw = json.dumps(lt_json)
        assert '"function"' not in lt_raw and '"functions"' not in lt_raw, f"{sid}: legacy function key in loot table"
        assert "latex_tree_seeds" not in lt_raw, f"{sid}: forbidden boss seed in loot table"
        for pool in lt_json["pools"]:
            for entry in pool["entries"]:
                item_id = entry["name"]
                if item_id.startswith("latexcraft:"):
                    assert item_id in known_items, f"{sid}: unknown loot item '{item_id}'"
        # Validate spawn_overrides
        for cat_obj in spec["spawn_overrides"].values():
            for sp in cat_obj["spawns"]:
                assert sp["type"] in NON_BOSS_ENTITIES, f"{sid}: invalid/boss spawn_override '{sp['type']}'"
                assert "count" in sp and "minCount" not in sp and "maxCount" not in sp

        # Build & validate all Jigsaw pieces
        pieces = spec["builder"]()
        piece_summaries = []
        s_chests = 0
        s_spawners = 0
        for pkey, pb in pieces.items():
            stats = validate_piece(pb, known_bs, valid_loot_tables)
            total_pieces += 1
            total_blocks += stats["blocks"]
            s_chests += stats["chests"]
            s_spawners += stats["spawners"]
            nbt_name = f"{sid}_{pkey}"
            nbt_path = DATA_ROOT / "structure" / f"{nbt_name}.nbt"
            nbt_path.parent.mkdir(parents=True, exist_ok=True)
            nbt_path.write_bytes(pb.to_nbt_bytes())

            # Template pool for each piece (1-to-1 rigid single_pool_element)
            pool_doc = {
                "fallback": "minecraft:empty",
                "elements": [
                    {
                        "weight": 1,
                        "element": {
                            "element_type": "minecraft:single_pool_element",
                            "location": f"latexcraft:{nbt_name}",
                            "processors": {"processors": []},
                            "projection": "rigid",
                        },
                    }
                ],
            }
            write_json_utf8(DATA_ROOT / "worldgen" / "template_pool" / f"{nbt_name}.json", pool_doc)
            piece_summaries.append({"piece": nbt_name, "size": [pb.sx, pb.sy, pb.sz], **stats})

        assert s_chests >= 3, f"{sid}: expected >= 3 loot chests, got {s_chests}"
        assert s_spawners >= 2, f"{sid}: expected >= 2 spawners, got {s_spawners}"
        total_chests += s_chests
        total_spawners += s_spawners

        # Full 3D Jigsaw assembly check across all 4 rotations
        assembled = simulate_jigsaw_assembly(sid, spec["start_piece"], pieces, spec["jigsaw_size"])
        assert 28 <= max(assembled[0], assembled[2]) <= 46, f"{sid}: unexpected assembled footprint {assembled}"

        # Write worldgen/structure/<sid>.json
        struct_doc = {
            "type": "minecraft:jigsaw",
            "biomes": f"#latexcraft:has_structure/{sid}",
            "liquid_settings": spec["liquid_settings"],
            "max_distance_from_center": spec["max_distance"],
            "project_start_to_heightmap": spec["heightmap"],
            "size": spec["jigsaw_size"],
            "spawn_overrides": spec["spawn_overrides"],
            "start_height": {"absolute": spec["start_height"]},
            "start_pool": f"latexcraft:{sid}_{spec['start_piece']}",
            "step": "surface_structures",
            "terrain_adaptation": spec["terrain_adaptation"],
            "use_expansion_hack": False,
        }
        write_json_utf8(DATA_ROOT / "worldgen" / "structure" / f"{sid}.json", struct_doc)

        # Write loot_table/chests/<sid>.json
        write_json_utf8(DATA_ROOT / "loot_table" / "chests" / f"{sid}.json", lt_json)

        # Write exclusive biome tag data/latexcraft/tags/worldgen/biome/has_structure/<sid>.json
        sorted_biomes = sorted(set(spec["biomes"]))
        write_json_utf8(
            DATA_ROOT / "tags" / "worldgen" / "biome" / "has_structure" / f"{sid}.json",
            {"replace": False, "values": sorted_biomes},
        )
        fragment_tags[f"latexcraft:worldgen/biome/has_structure/{sid}"] = sorted_biomes

        structures_meta.append(
            {
                "id": f"latexcraft:{sid}",
                "tier": "large",
                "assembled_size": list(assembled),
                "piece_count": len(pieces),
                "pieces": piece_summaries,
                "chests": s_chests,
                "spawners": s_spawners,
                "heightmap": spec["heightmap"],
                "liquid_settings": spec["liquid_settings"],
                "start_height": spec["start_height"],
                "terrain_adaptation": spec["terrain_adaptation"],
                "loot_table": f"latexcraft:chests/{sid}",
                "biome_tag": f"#latexcraft:has_structure/{sid}",
                "biomes": sorted_biomes,
            }
        )
        print(
            f"[OK] {sid:36s} assembled={assembled[0]:2d}x{assembled[1]:2d}x{assembled[2]:2d} "
            f"pieces={len(pieces)} chests={s_chests} spawners={s_spawners}"
        )

    # Write 4 balanced structure_sets
    covered_in_sets: set[str] = set()
    sets_meta = []
    for ss in STRUCTURE_SETS:
        ss_doc = {
            "placement": {
                "type": "minecraft:random_spread",
                "exclusion_zone": ss["exclusion_zone"],
                "salt": ss["salt"],
                "separation": ss["separation"],
                "spacing": ss["spacing"],
            },
            "structures": ss["structures"],
        }
        write_json_utf8(DATA_ROOT / "worldgen" / "structure_set" / f"{ss['id']}.json", ss_doc)
        for entry in ss["structures"]:
            covered_in_sets.add(entry["structure"])
        sets_meta.append(
            {
                "id": f"latexcraft:{ss['id']}",
                "salt": ss["salt"],
                "spacing": ss["spacing"],
                "separation": ss["separation"],
                "structures": [e["structure"] for e in ss["structures"]],
            }
        )

    expected_all = {f"latexcraft:{spec['id']}" for spec in STRUCTURE_SPECS}
    assert covered_in_sets == expected_all, f"Structure sets mismatch: {expected_all ^ covered_in_sets}"

    # Structure tag for all 12 Large Structures (merged by lc2-integrator via fragment!)
    fragment_tags["latexcraft:worldgen/structure/v3_large_structures"] = sorted(expected_all)

    # Write tools/v3_fragments/lc2_str_large_12.json
    fragment_doc = {
        "schema_version": 1,
        "worker": "lc2-str-large-12",
        "tags": fragment_tags,
        "structures_meta": {
            "tier": "large",
            "count": len(STRUCTURE_SPECS),
            "total_nbt_pieces": total_pieces,
            "structure_sets": sets_meta,
            "structures": structures_meta,
        },
    }
    write_json_utf8(FRAGMENTS_DIR / "lc2_str_large_12.json", fragment_doc)

    print(
        f"\n[DONE] Generated 12 Large Structures | {total_pieces} multi-piece Jigsaw .nbt templates | "
        f"{total_blocks:,} structural blocks | {total_chests} chests | {total_spawners} spawners | "
        f"4 structure_sets | 0 invalid blocks | 0 floating blocks | 4-rotation Jigsaw assembly PASS"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
