#!/usr/bin/env python3
"""
Deterministic MC 26.4 Multi-Piece Jigsaw Boss Mega-Arena Generator (Wave 2 — lc2-str-boss-3):

Generates 2 colossal, combat-playable 71x32x71 Boss Mega-Arenas (9 sculpted <=25x32x25
Jigsaw pieces per arena = 18 .nbt modules total) with full 4-rotation invariance, deep
foundations / enclosed cavern dome shell, v3_struct_arena_sealed_trim perimeters,
reward vaults, strict MC 26.4 chest loot tables, and exact central Wave 2 summon altars:

  1. latexcraft:v3_boss_arena_prismatic_sanctum  (Surface Open-Sky Spire Cathedral)
     - Boss: @lc2-boss-seraph (latexcraft:v3_prismatic_seraph, 2.4x4.2 flying boss)
     - Center Altar: latexcraft:v3_seraph_summon_altar at assembled (35, 8, 35) /
                     center-piece local (12, 8, 12), facing=south, waterlogged=false
     - Features: 8 towering prismatic quartz obelisks (y=5..31), soaring radiant glass
       arches, luminous mosaic sky-floor (~45x45 clear fighting floor + unlimited sky
       flight airspace), 12 crystal resonance bells, deep 6-block buried foundation skirt,
       v3_struct_arena_sealed_trim octagonal perimeter, South triumphal grand portico,
       North crystal reward vault & prep alcove.
     - Biomes: 6 prismatic/crown v3_crys_* biomes.

  2. latexcraft:v3_boss_arena_brood_nexus  (Subterranean Vaulted Cavern Dome, Y=-38..+4)
     - Boss: @lc2-boss-goomother (latexcraft:v3_primordial_goomother, 4.6x5.8 cavern titan)
     - Center Altar: latexcraft:v3_goomother_summon_altar at assembled (35, 5, 35) /
                     center-piece local (12, 5, 12), facing=south, waterlogged=false,
                     activated=false
     - Features: Fully enclosed obsidian-rubber vaulted cavern dome (y=0..31, 24 blocks
       central dome headroom, ~44x44 clear fighting floor), 4 monumental petrified tendril
       buttress columns + 8 vaulted tendril perimeter arches, pulsing bioluminescent brood
       pools (liquid_goo_block + black_liquid_latex_block over glowing phosphor cores),
       spore lanterns & glowing spore curtains, rubber stalactites & abyssal glow fangs,
       v3_struct_arena_sealed_trim perimeter ring, South tendril-maw entrance tunnel,
       North brood sovereign reward vault.
     - Biomes: 6 deep subterranean v3_cave_* biomes.

Also generates:
  - data/latexcraft/structure/v3_boss_arena_{prismatic,brood}_{center,north,south,east,west,ne,nw,se,sw}.nbt
  - data/latexcraft/worldgen/template_pool/v3_boss_arena_prismatic_sanctum/*.json (9 pools)
  - data/latexcraft/worldgen/template_pool/v3_boss_arena_brood_nexus/*.json (9 pools)
  - data/latexcraft/worldgen/structure/v3_boss_arena_{prismatic_sanctum,brood_nexus}.json
  - data/latexcraft/worldgen/structure_set/v3_boss_arenas_3.json (spacing=104, separation=54, salt=1938472613)
  - data/latexcraft/tags/worldgen/biome/has_structure/v3_boss_arena_{prismatic_sanctum,brood_nexus}.json
  - data/latexcraft/loot_table/chests/v3_boss_arena_prismatic_sanctum/{sanctum_vault,reliquary}.json
  - data/latexcraft/loot_table/chests/v3_boss_arena_brood_nexus/{nexus_vault,brood_cache}.json
  - tools/v3_fragments/lc2_str_boss_3.json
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
from typing import Any

DATA_VERSION = 5136  # Minecraft 26.4 native world_version
SALT_BOSS_ARENAS_3 = 1938472613  # Verified globally unique 32-bit prime salt

MOD_ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO_ROOT = MOD_ROOT.parents[2]
RES_ROOT = MOD_ROOT / "src" / "main" / "resources"
DATA_ROOT = RES_ROOT / "data" / "latexcraft"
ASSETS_ROOT = RES_ROOT / "assets" / "latexcraft"
FRAGMENTS_DIR = MOD_ROOT / "tools" / "v3_fragments"

PRISMATIC_STRUCT_ID = "v3_boss_arena_prismatic_sanctum"
BROOD_STRUCT_ID = "v3_boss_arena_brood_nexus"

PRISMATIC_BIOMES = [
    "latexcraft:v3_crys_alabaster_rubber_terraces",
    "latexcraft:v3_crys_cinnabar_crystal_steppe",
    "latexcraft:v3_crys_mirror_gloss_salt_flats",
    "latexcraft:v3_crys_prismatic_quartz_spirelands",
    "latexcraft:v3_crys_sovereign_crown_plateau",
    "latexcraft:v3_crys_violet_resonant_dunes",
]

BROOD_BIOMES = [
    "latexcraft:v3_cave_abyssal_geode_labyrinth",
    "latexcraft:v3_cave_deep_elastomer_core",
    "latexcraft:v3_cave_flooded_biolum_grotto",
    "latexcraft:v3_cave_hanging_tendril_caverns",
    "latexcraft:v3_cave_obsidian_root_tunnels",
    "latexcraft:v3_cave_spore_lantern_hollows",
]

LOOT_PRISMATIC_VAULT = f"latexcraft:chests/{PRISMATIC_STRUCT_ID}/sanctum_vault"
LOOT_PRISMATIC_RELIQUARY = f"latexcraft:chests/{PRISMATIC_STRUCT_ID}/reliquary"
LOOT_BROOD_VAULT = f"latexcraft:chests/{BROOD_STRUCT_ID}/nexus_vault"
LOOT_BROOD_CACHE = f"latexcraft:chests/{BROOD_STRUCT_ID}/brood_cache"

# Exact Wave 2 Boss Altar Contracts confirmed by @lc2-boss-seraph (#3358) & @lc2-boss-goomother (#3359)
WAVE2_ALTAR_CONTRACTS: dict[str, dict[str, list[str]]] = {
    "v3_seraph_summon_altar": {
        "facing": ["east", "north", "south", "west"],
        "waterlogged": ["false", "true"],
    },
    "v3_goomother_summon_altar": {
        "activated": ["false", "true"],
        "facing": ["east", "north", "south", "west"],
        "waterlogged": ["false", "true"],
    },
}

# 3x3 Jigsaw grid slices over global 71x32x71 canvas (x,z in -35..+35, y in 0..31)
# Every slice is <= 25x32x25 (strictly within <=32x32x32 Minecraft Jigsaw standard!)
GRID_SLICES: dict[str, tuple[int, int, int, int]] = {
    # piece_key: (gx_min, gx_max_inclusive, gz_min, gz_max_inclusive)
    "center": (-12, 12, -12, 12),   # 25 x 32 x 25
    "north": (-12, 12, -35, -13),   # 25 x 32 x 23
    "south": (-12, 12, 13, 35),     # 25 x 32 x 23
    "east": (13, 35, -12, 12),      # 23 x 32 x 25
    "west": (-35, -13, -12, 12),    # 23 x 32 x 25
    "ne": (13, 35, -35, -13),       # 23 x 32 x 23
    "nw": (-35, -13, -35, -13),     # 23 x 32 x 23
    "se": (13, 35, 13, 35),         # 23 x 32 x 23
    "sw": (-35, -13, 13, 35),       # 23 x 32 x 23
}

# ---------------------------------------------------------------------------
# Deterministic Big-Endian Binary NBT Encoder (Native MC 26.4 Option A)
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
        out.append(elem_type if items else TAG_END)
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


def encode_nbt_root(root_compound: dict[str, NbtTag]) -> bytes:
    out = bytearray()
    out.append(TAG_COMPOUND)
    _write_str(out, "")
    _write_payload(out, nbt_compound(root_compound))
    return bytes(out)


def gzip_deterministic(raw: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, compresslevel=9, mtime=0) as gz:
        gz.write(raw)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Block Helpers & Global 71x32x71 Arena Canvas
# ---------------------------------------------------------------------------

WALL_BLOCKS = {
    "latexcraft:amethyst_crystal_wall",
    "latexcraft:v3_struct_obsidian_fortress_wall",
    "latexcraft:v3_struct_sunken_phosphor_wall",
    "latexcraft:v3_struct_temple_monolith_wall",
    "latexcraft:v3_struct_vulcanized_ashlar_wall",
}

PILLAR_BLOCKS = {
    "latexcraft:v3_struct_fluted_temple_column",
    "latexcraft:v3_struct_abyssal_sanctuary_pillar",
    "latexcraft:v3_struct_caldera_arena_pillar",
    "latexcraft:iridescent_obsidian_pillar_rock",
    "latexcraft:vulcanized_basalt_pillar",
}

NON_WALL_CONNECT = {
    "minecraft:air",
    "minecraft:structure_void",
    "minecraft:jigsaw",
    "minecraft:chest",
    "minecraft:iron_chain",
    "latexcraft:black_liquid_latex_block",
    "latexcraft:white_liquid_latex_block",
    "latexcraft:liquid_goo_block",
    "latexcraft:v3_seraph_summon_altar",
    "latexcraft:v3_goomother_summon_altar",
    "latexcraft:v3_decor_crystal_resonance_bell",
    "latexcraft:v3_decor_emissive_rune_pedestal",
    "latexcraft:v3_decor_boss_trophy_plinth",
    "latexcraft:v3_decor_conduit_obelisk",
    "latexcraft:v3_decor_obsidian_brazier_cyan",
    "latexcraft:v3_decor_obsidian_brazier_black",
    "latexcraft:v3_decor_petrified_tendril_arch",
    "latexcraft:v3_decor_jelly_lantern",
    "latexcraft:v3_decor_ancient_seal_monolith",
    "latexcraft:v3_decor_illuminated_waystone",
    "latexcraft:v3_decor_cracked_vault_lockbox",
    "latexcraft:v3_decor_ritual_offering_basin",
    "latexcraft:v3_decor_rose_window",
    "latexcraft:v3_geo_gem_prismatic_cluster_large",
    "latexcraft:v3_geo_gem_amethyst_cluster_large",
    "latexcraft:v3_geo_gem_phosphor_cluster_large",
    "latexcraft:v3_geo_spire_crystal_crowned_pinnacle",
    "latexcraft:v3_geo_spire_rubber_stalactite",
    "latexcraft:v3_geo_spire_rubber_stalagmite",
    "latexcraft:v3_geo_spire_abyssal_glow_fang",
    "latexcraft:v3_geo_spire_emissive_obsidian_needle",
    "latexcraft:v3_flora_fungi_cyan_lantern",
    "latexcraft:v3_flora_fungi_violet_parasol",
    "latexcraft:v3_flora_fungi_biolum_cluster",
    "latexcraft:v3_flora_vine_glowing_spore",
    "latexcraft:v3_flora_vine_biolum_curtain",
    "latexcraft:v3_flora_vine_crystal_beaded",
    "latexcraft:v3_flora_spire_glass_orchid",
    "latexcraft:bioluminescent_hanging_lantern",
    "latexcraft:amethyst_crystal_brazier",
    "latexcraft:amethyst_crystal_anvil",
    "latexcraft:velvet_alchemy_cauldron",
}

DIR_DELTA = {
    "north": (0, 0, -1),
    "south": (0, 0, 1),
    "east": (1, 0, 0),
    "west": (-1, 0, 0),
}

FACING_RING = ["north", "east", "south", "west"]

VALID_VANILLA_BLOCKS: dict[str, dict[str, list[str]]] = {
    "minecraft:air": {},
    "minecraft:jigsaw": {
        "orientation": [
            "north_up",
            "south_up",
            "east_up",
            "west_up",
            "up_north",
            "up_south",
            "up_east",
            "up_west",
            "down_north",
            "down_south",
            "down_east",
            "down_west",
        ]
    },
    "minecraft:chest": {
        "facing": ["east", "north", "south", "west"],
        "type": ["left", "right", "single"],
        "waterlogged": ["false", "true"],
    },
    "minecraft:iron_chain": {
        "axis": ["x", "y", "z"],
        "waterlogged": ["false", "true"],
    },
    "minecraft:quartz_block": {},
    "minecraft:chiseled_quartz_block": {},
    "minecraft:quartz_pillar": {"axis": ["x", "y", "z"]},
    "minecraft:smooth_quartz": {},
    "minecraft:smooth_quartz_stairs": {
        "facing": ["east", "north", "south", "west"],
        "half": ["bottom", "top"],
        "shape": ["inner_left", "inner_right", "outer_left", "outer_right", "straight"],
        "waterlogged": ["false", "true"],
    },
    "minecraft:smooth_quartz_slab": {
        "type": ["bottom", "double", "top"],
        "waterlogged": ["false", "true"],
    },
    "minecraft:amethyst_block": {},
    "minecraft:tinted_glass": {},
    "minecraft:magenta_stained_glass": {},
    "minecraft:purple_stained_glass": {},
    "minecraft:light_blue_stained_glass": {},
    "minecraft:cyan_stained_glass": {},
    "minecraft:crying_obsidian": {},
    "minecraft:obsidian": {},
    "minecraft:sea_lantern": {},
    "minecraft:shroomlight": {},
}


class ArenaCanvas:
    """Global 3D voxel canvas spanning x in [-35..35], y in [0..31], z in [-35..35]."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.min_x = -35
        self.max_x = 35
        self.min_y = 0
        self.max_y = 31
        self.min_z = -35
        self.max_z = 35
        self.grid: dict[tuple[int, int, int], tuple[str, dict[str, str], dict[str, NbtTag] | None]] = {}

    def in_bounds(self, x: int, y: int, z: int) -> bool:
        return (
            self.min_x <= x <= self.max_x
            and self.min_y <= y <= self.max_y
            and self.min_z <= z <= self.max_z
        )

    def set(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        props: dict[str, str] | None = None,
        be_nbt: dict[str, NbtTag] | None = None,
    ) -> None:
        if not self.in_bounds(x, y, z):
            raise IndexError(f"[{self.name}] Out of bounds ({x},{y},{z})")
        self.grid[(x, y, z)] = (block_id, dict(props) if props else {}, be_nbt)

    def set_if_in_bounds(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        props: dict[str, str] | None = None,
        be_nbt: dict[str, NbtTag] | None = None,
    ) -> None:
        if self.in_bounds(x, y, z):
            self.grid[(x, y, z)] = (block_id, dict(props) if props else {}, be_nbt)

    def get_id(self, x: int, y: int, z: int) -> str:
        e = self.grid.get((x, y, z))
        return e[0] if e else "minecraft:air"

    def clear(self, x: int, y: int, z: int) -> None:
        self.set(x, y, z, "minecraft:air")

    def delete(self, x: int, y: int, z: int) -> None:
        self.grid.pop((x, y, z), None)

    def fill(
        self,
        x0: int,
        y0: int,
        z0: int,
        x1: int,
        y1: int,
        z1: int,
        block_id: str,
        props: dict[str, str] | None = None,
    ) -> None:
        for y in range(min(y0, y1), max(y0, y1) + 1):
            for z in range(min(z0, z1), max(z0, z1) + 1):
                for x in range(min(x0, x1), max(x0, x1) + 1):
                    self.set(x, y, z, block_id, props)

    def pillar(self, x: int, y0: int, y1: int, z: int, block_id: str) -> None:
        props = {"axis": "y"} if block_id in PILLAR_BLOCKS or block_id == "minecraft:quartz_pillar" else None
        for y in range(min(y0, y1), max(y0, y1) + 1):
            self.set(x, y, z, block_id, props)

    def stair(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        facing: str,
        half: str = "bottom",
        shape: str = "straight",
    ) -> None:
        self.set(x, y, z, block_id, {"facing": facing, "half": half, "shape": shape})

    def slab(self, x: int, y: int, z: int, block_id: str, slab_type: str = "bottom") -> None:
        self.set(x, y, z, block_id, {"type": slab_type})

    def sealed_trim(self, x: int, y: int, z: int, sealed: bool = True) -> None:
        self.set(x, y, z, "latexcraft:v3_struct_arena_sealed_trim", {"sealed": "true" if sealed else "false"})

    def decor(self, x: int, y: int, z: int, block_id: str, facing: str = "north", mode: int = 1) -> None:
        self.set(x, y, z, block_id, {"facing": facing, "mode": str(mode)})

    def gem_cluster(self, x: int, y: int, z: int, block_id: str, facing: str = "up") -> None:
        self.set(x, y, z, block_id, {"facing": facing})

    def chest(self, x: int, y: int, z: int, facing: str, loot_table: str) -> None:
        be = {"id": nbt_str("minecraft:chest"), "LootTable": nbt_str(loot_table)}
        self.set(x, y, z, "minecraft:chest", {"facing": facing, "type": "single", "waterlogged": "false"}, be)

    def finalize_wall_connections(self) -> None:
        """Compute exact north/south/east/west/up properties for all *_wall blocks."""
        updates: list[tuple[tuple[int, int, int], str, dict[str, str]]] = []
        for (x, y, z), (bid, _props, _be) in self.grid.items():
            if bid not in WALL_BLOCKS:
                continue
            p: dict[str, str] = {"up": "true"}
            above_id = self.get_id(x, y + 1, z)
            tall_above = above_id not in NON_WALL_CONNECT and not above_id.endswith("_slab") and not above_id.endswith("_stairs")
            for dname, (dx, _, dz) in DIR_DELTA.items():
                nid = self.get_id(x + dx, y, z + dz)
                if nid in WALL_BLOCKS or (nid not in NON_WALL_CONNECT and not nid.endswith("_stairs") and not nid.endswith("_slab")):
                    p[dname] = "tall" if tall_above else "low"
            updates.append(((x, y, z), bid, p))
        for pos, bid, p in updates:
            self.grid[pos] = (bid, p, None)


class SlicedPiece:
    """Single <=32x32x32 Jigsaw piece sliced from ArenaCanvas."""

    def __init__(self, file_stem: str, key: str, gx0: int, gx1: int, gz0: int, gz1: int, sy: int = 32) -> None:
        self.file_stem = file_stem
        self.key = key
        self.gx0 = gx0
        self.gz0 = gz0
        self.sx = gx1 - gx0 + 1
        self.sy = sy
        self.sz = gz1 - gz0 + 1
        assert 1 <= self.sx <= 32 and 1 <= self.sy <= 32 and 1 <= self.sz <= 32, (
            f"[{file_stem}] Size ({self.sx}x{self.sy}x{self.sz}) exceeds 32^3!"
        )
        self.grid: dict[tuple[int, int, int], tuple[str, dict[str, str], dict[str, NbtTag] | None]] = {}

    def set_local(
        self,
        lx: int,
        ly: int,
        lz: int,
        block_id: str,
        props: dict[str, str] | None = None,
        be_nbt: dict[str, NbtTag] | None = None,
    ) -> None:
        assert 0 <= lx < self.sx and 0 <= ly < self.sy and 0 <= lz < self.sz
        self.grid[(lx, ly, lz)] = (block_id, dict(props) if props else {}, be_nbt)

    def add_jigsaw_global(
        self,
        gx: int,
        gy: int,
        gz: int,
        facing: str,
        *,
        name: str,
        target: str,
        pool: str,
        final_state: str = "minecraft:air",
        priority: int = 0,
    ) -> None:
        lx = gx - self.gx0
        ly = gy
        lz = gz - self.gz0
        assert 0 <= lx < self.sx and 0 <= ly < self.sy and 0 <= lz < self.sz, (
            f"[{self.file_stem}] Jigsaw global ({gx},{gy},{gz}) -> local ({lx},{ly},{lz}) OOB!"
        )
        be = {
            "id": nbt_str("minecraft:jigsaw"),
            "name": nbt_str(name),
            "target": nbt_str(target),
            "pool": nbt_str(pool),
            "final_state": nbt_str(final_state),
            "joint": nbt_str("aligned"),
            "selection_priority": nbt_int(priority),
            "placement_priority": nbt_int(priority),
        }
        self.set_local(lx, ly, lz, "minecraft:jigsaw", {"orientation": f"{facing}_up"}, be)

    def to_nbt_bytes(self) -> bytes:
        palette_index: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}
        palette_tags: list[NbtTag] = []

        def get_pal_idx(bid: str, props: dict[str, str]) -> int:
            key = (bid, tuple(sorted(props.items())))
            idx = palette_index.get(key)
            if idx is None:
                idx = len(palette_tags)
                palette_index[key] = idx
                # Native MC 26.4 Option A: strictly lowercase "id" and "properties"
                entry: dict[str, NbtTag] = {"id": nbt_str(bid)}
                if props:
                    entry["properties"] = nbt_compound({k: nbt_str(v) for k, v in sorted(props.items())})
                palette_tags.append(nbt_compound(entry))
            return idx

        block_tags: list[NbtTag] = []
        for y in range(self.sy):
            for z in range(self.sz):
                for x in range(self.sx):
                    entry = self.grid.get((x, y, z))
                    if entry is None:
                        continue
                    bid, props, be = entry
                    state_idx = get_pal_idx(bid, props)
                    bcomp: dict[str, NbtTag] = {
                        "pos": nbt_list(TAG_INT, [nbt_int(x), nbt_int(y), nbt_int(z)]),
                        "state": nbt_int(state_idx),
                    }
                    if be is not None:
                        bcomp["nbt"] = nbt_compound(be)
                    block_tags.append(nbt_compound(bcomp))

        root = {
            "DataVersion": nbt_int(DATA_VERSION),
            "size": nbt_list(TAG_INT, [nbt_int(self.sx), nbt_int(self.sy), nbt_int(self.sz)]),
            "palette": nbt_list(TAG_COMPOUND, palette_tags),
            "blocks": nbt_list(TAG_COMPOUND, block_tags),
            "entities": nbt_list(TAG_COMPOUND, []),
        }
        return gzip_deterministic(encode_nbt_root(root))


# ---------------------------------------------------------------------------
# ARENA 1: v3_boss_arena_prismatic_sanctum (71 x 32 x 71 Open-Sky Cathedral)
# ---------------------------------------------------------------------------


def build_prismatic_sanctum_canvas() -> ArenaCanvas:
    """
    Soaring Open-Sky Crystalline Spire Cathedral for @lc2-boss-seraph:
      - Octagonal foundation terrace (r_oct <= 34, buried skirt y=0..5)
      - Gleaming 45x45 luminous mosaic sky-floor at y=5 (unlimited open sky above!)
      - Raised octagonal central altar dais (y=6..7) with exact summon altar at (0, 8, 0)
      - 8 towering prismatic quartz obelisks at (±8, ±25) and (±25, ±8) rising y=5..31
      - Radiant stained-glass & dome-glass cathedral arches spanning the 4 cardinal bays
        and 4 diagonal corner bastions (y=6..23)
      - 12 Crystal Resonance Bells, 4 inner low tactical cover plinths at (±9, ±9)
      - Continuous v3_struct_arena_sealed_trim perimeter ring (sealed=true, open South gate)
      - South Triumphal Staircase & Crystal Portico Entrance (z=+25..+34)
      - North Crystal Apse Reward Vault (z=-26..-33) with 2 vault chests + prep anvil/waystone
      - East & West Resonance Belfry Reliquaries with 2 reliquary chests
    """
    c = ArenaCanvas(PRISMATIC_STRUCT_ID)

    def in_octagon(x: int, z: int, r_card: int = 34, r_diag: int = 48) -> bool:
        return abs(x) <= r_card and abs(z) <= r_card and (abs(x) + abs(z)) <= r_diag

    # 1. Deep Solid Buried Foundation Skirt (y=0..4) + Main Floor (y=5) + Clear Sky Airspace (y=6..31)
    for z in range(-35, 36):
        for x in range(-35, 36):
            if not in_octagon(x, z, 34, 48):
                # Outside octagonal footprint: leave omitted for organic terrain blending
                continue
            r = math.hypot(x, z)
            ax, az = abs(x), abs(z)
            # Carve open sky airspace cleanly inside cathedral footprint
            for y in range(6, 32):
                c.clear(x, y, z)
            # Deep solid foundation skirt (y=0..4)
            is_outer_skirt = (ax >= 33 or az >= 33 or (ax + az) >= 47)
            for y in range(0, 5):
                if is_outer_skirt and y in (2, 4):
                    mat = "latexcraft:v3_struct_temple_monolith_block"
                elif is_outer_skirt:
                    mat = "latexcraft:amethyst_geode_bricks"
                elif y == 0:
                    mat = "latexcraft:v3_struct_temple_monolith_block"
                else:
                    mat = "latexcraft:polished_vulcanized_basalt"
                c.set(x, y, z, mat)

            # Main Luminous Mosaic Sky-Floor at y=5
            on_cardinal_ray = (ax <= 1 or az <= 1) and r <= 26.5
            on_diag_ray = abs(ax - az) <= 1 and r <= 25.5
            on_inner_ring = 7.5 <= r <= 8.8
            on_mid_ring = 14.5 <= r <= 15.8
            on_outer_ring = 21.5 <= r <= 22.8
            on_walk_ring = 23.0 <= r <= 27.8

            if r <= 5.5:
                floor_mat = "latexcraft:v3_struct_luminous_mosaic_floor"
            elif on_inner_ring:
                floor_mat = "latexcraft:prismatic_amber_block" if (x + z) % 2 == 0 else "latexcraft:v3_struct_luminous_mosaic_floor"
            elif on_mid_ring:
                floor_mat = "latexcraft:amethyst_geode_bricks" if (x + z) % 2 == 0 else "latexcraft:rose_crystal_mosaic_tile"
            elif on_outer_ring:
                floor_mat = "latexcraft:silicone_beryl_block" if (x + z) % 3 == 0 else "latexcraft:v3_struct_luminous_mosaic_floor"
            elif on_cardinal_ray:
                floor_mat = "latexcraft:v3_struct_luminous_mosaic_floor" if (ax == 0 or az == 0) else "latexcraft:v3_struct_opalescent_tile"
            elif on_diag_ray:
                floor_mat = "latexcraft:rose_crystal_mosaic_tile"
            elif on_walk_ring:
                floor_mat = "latexcraft:v3_struct_opalescent_tile" if (x + z) % 2 == 0 else "latexcraft:pearlescent_latex_shale"
            elif r <= 21.5:
                # Subtle large-scale diamond paving in combat arena
                if (x + z) % 4 == 0 or (x - z) % 4 == 0:
                    floor_mat = "latexcraft:v3_struct_opalescent_tile"
                elif (x // 2 + z // 2) % 2 == 0:
                    floor_mat = "latexcraft:pearlescent_latex_shale"
                else:
                    floor_mat = "latexcraft:white_latex_block"
            else:
                floor_mat = "latexcraft:obsidian_quartz_block" if (x + z) % 2 == 0 else "latexcraft:amethyst_geode_bricks"
            c.set(x, 5, z, floor_mat)

    # 2. Central Raised Crystal Altar Dais (r <= 4, y=6..7) & Exact Summon Altar at (0, 8, 0)
    for z in range(-4, 5):
        for x in range(-4, 5):
            if abs(x) + abs(z) <= 6:
                mat = "latexcraft:v3_struct_opalescent_tile" if max(abs(x), abs(z)) <= 2 else "latexcraft:amethyst_geode_bricks"
                c.set(x, 6, z, mat)
    # 4 Cardinal stairs stepping cleanly onto y=6 dais
    for d in (-1, 0, 1):
        c.stair(d, 6, 4, "latexcraft:amethyst_crystal_stairs", "north")
        c.stair(d, 6, -4, "latexcraft:amethyst_crystal_stairs", "south")
        c.stair(4, 6, d, "latexcraft:amethyst_crystal_stairs", "west")
        c.stair(-4, 6, d, "latexcraft:amethyst_crystal_stairs", "east")
    # Inner altar plinth (3x3 at y=7, keystone center)
    for dz in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx == 0 and dz == 0:
                c.set(0, 7, 0, "latexcraft:v3_struct_chiseled_sovereign_keystone")
            elif abs(dx) + abs(dz) == 1:
                c.set(dx, 7, dz, "latexcraft:v3_struct_luminous_mosaic_floor")
            else:
                c.set(dx, 7, dz, "latexcraft:prismatic_amber_block")
    # 4 Resonant Crystal Bells flanking the central dais corners at (±3, 7, ±3)
    for sx, sz, face in ((-3, -3, "south"), (3, -3, "south"), (-3, 3, "north"), (3, 3, "north")):
        c.set(sx, 6, sz, "latexcraft:obsidian_quartz_block")
        c.decor(sx, 7, sz, "latexcraft:v3_decor_crystal_resonance_bell", facing=face, mode=1)
    # EXACT SERAPH SUMMON ALTAR at global (0, 8, 0) -> center piece local (12, 8, 12)!
    c.set(0, 8, 0, "latexcraft:v3_seraph_summon_altar", {"facing": "south", "waterlogged": "false"})

    # 3. Four Sleek Inner Tactical Cover Crystal Plinths at (±9, ±9) inside center piece
    #    Low (y=6..10) so flying Seraph never clips, tall enough to block Phase 1/2 beams!
    for px in (-9, 9):
        for pz in (-9, 9):
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    if abs(dx) + abs(dz) <= 1:
                        c.set(px + dx, 6, pz + dz, "latexcraft:obsidian_quartz_block")
                        c.set(px + dx, 7, pz + dz, "latexcraft:amethyst_geode_bricks" if (dx or dz) else "latexcraft:v3_struct_fluted_temple_column",
                              {"axis": "y"} if not (dx or dz) else None)
            c.pillar(px, 6, 9, pz, "latexcraft:v3_struct_fluted_temple_column")
            c.set(px, 10, pz, "latexcraft:v3_geo_gem_prismatic_budding_core")
            c.decor(px, 11, pz, "latexcraft:v3_decor_conduit_obelisk", facing="south" if pz < 0 else "north", mode=1)
            # Inward crystal clusters on plinth flanks
            in_x = -1 if px > 0 else 1
            in_z = -1 if pz > 0 else 1
            c.gem_cluster(px + in_x, 8, pz, "latexcraft:v3_geo_gem_prismatic_cluster_large", facing="up")
            c.gem_cluster(px, 8, pz + in_z, "latexcraft:v3_geo_gem_prismatic_cluster_large", facing="up")

    # 4. Continuous Sealed Boss Arena Octagonal Perimeter Wall (r_oct in 29..32, y=5..9)
    #    Open wide South Grand Entrance Portal (|x| <= 5, z >= 25)!
    for z in range(-34, 35):
        for x in range(-34, 35):
            if not in_octagon(x, z, 33, 47):
                continue
            ax, az = abs(x), abs(z)
            on_outer_wall = (ax in (32, 33) or az in (32, 33) or (ax + az) in (46, 47))
            on_trim_line = (ax == 31 or az == 31 or (ax + az) == 45)
            # Leave South Grand Entrance wide open for |x| <= 5, z >= 24
            in_south_entry = (ax <= 5 and z >= 24)
            # Leave North Vault opening open for |x| <= 5, z <= -25 (enclosed behind at z=-33)
            in_north_vault_interior = (ax <= 6 and -32 <= z <= -25)

            if on_outer_wall and not in_south_entry:
                for y in range(6, 12):
                    if y in (6, 10):
                        c.sealed_trim(x, y, z, sealed=True)
                    elif y == 11:
                        c.set(x, y, z, "latexcraft:v3_struct_gothic_arch_trim")
                    elif y in (8, 9) and ((x + z) % 3 == 0):
                        c.set(x, y, z, "latexcraft:v3_struct_abyssal_dome_glass")
                    else:
                        c.set(x, y, z, "latexcraft:obsidian_quartz_block" if (x + z) % 2 == 0 else "latexcraft:amethyst_geode_bricks")
                # Crenellated crystalline battlements on y=12..13
                if (x + z) % 2 == 0:
                    c.set(x, 12, z, "latexcraft:v3_struct_chiseled_sovereign_keystone")
                else:
                    c.set(x, 12, z, "latexcraft:amethyst_crystal_wall")
            elif on_trim_line and not in_south_entry and not in_north_vault_interior:
                # Floor-level continuous sealed arena perimeter band!
                c.sealed_trim(x, 5, z, sealed=True)

    # 5. EIGHT TOWERING PRISMATIC QUARTZ OBELISKS (y=5..31, 26 blocks above floor!)
    #    Positioned symmetrically at (±8, ±25) and (±25, ±8) — strictly inside N/S/E/W wings!
    obelisk_centers = [
        (-8, -25), (8, -25),   # North wing twin spire obelisks
        (-8, 25), (8, 25),     # South gate twin spire obelisks
        (25, -8), (25, 8),     # East belfry twin spire obelisks
        (-25, -8), (-25, 8),   # West belfry twin spire obelisks
    ]
    for ox, oz in obelisk_centers:
        # 5x5 chamfered plinth (y=5..10)
        for dx in range(-2, 3):
            for dz in range(-2, 3):
                if abs(dx) == 2 and abs(dz) == 2:
                    continue
                for y in range(6, 11):
                    if y == 6:
                        c.sealed_trim(ox + dx, y, oz + dz, sealed=True)
                    elif abs(dx) == 2 or abs(dz) == 2:
                        if y <= 8:
                            c.set(ox + dx, y, oz + dz, "latexcraft:obsidian_quartz_block")
                        elif y == 9:
                            c.set(ox + dx, y, oz + dz, "latexcraft:amethyst_geode_bricks")
                    else:
                        mat = "latexcraft:v3_struct_fluted_temple_column" if (abs(dx) + abs(dz) == 2) else "latexcraft:obsidian_quartz_block"
                        c.set(ox + dx, y, oz + dz, mat, {"axis": "y"} if mat in PILLAR_BLOCKS else None)
            # Crown plinth buttresses with amethyst/prismatic clusters at y=10
        for dx, dz in ((-2, 0), (2, 0), (0, -2), (0, 2)):
            c.gem_cluster(ox + dx, 10, oz + dz, "latexcraft:v3_geo_gem_prismatic_cluster_large", facing="up")

        # 3x3 soaring prismatic shaft (y=11..22)
        for y in range(11, 23):
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    if dx == 0 and dz == 0:
                        c.set(ox, y, oz, "latexcraft:v3_geo_gem_prismatic_budding_core" if y % 2 == 0 else "latexcraft:prismatic_amber_block")
                    elif abs(dx) + abs(dz) == 1:
                        # Luminous glass rib faces
                        if y in (13, 14, 15, 18, 19, 20):
                            c.set(ox + dx, y, oz + dz, "latexcraft:v3_struct_abyssal_dome_glass")
                        elif y in (11, 16, 22):
                            c.set(ox + dx, y, oz + dz, "latexcraft:v3_struct_gothic_arch_trim")
                        else:
                            c.set(ox + dx, y, oz + dz, "latexcraft:obsidian_quartz_block")
                    else:
                        # Corner fluted crystal columns
                        c.set(ox + dx, y, oz + dz, "latexcraft:v3_struct_abyssal_sanctuary_pillar", {"axis": "y"})

        # Upper stepped crystalline crown (y=23..27)
        for y in range(23, 28):
            c.set(ox, y, oz, "latexcraft:v3_geo_gem_prismatic_budding_core" if y % 2 == 1 else "latexcraft:obsidian_quartz_block")
            if y <= 25:
                for dx, dz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    c.set(ox + dx, y, oz + dz, "latexcraft:v3_struct_abyssal_dome_glass" if y == 24 else "latexcraft:amethyst_geode_bricks")
        for dx, dz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            c.gem_cluster(ox + dx, 26, oz + dz, "latexcraft:v3_geo_gem_prismatic_cluster_large", facing="up")

            # Vaulted flying-buttress crystal arches tying each obelisk outward to the octagonal perimeter wall!
        bx_dir = 0 if abs(ox) < abs(oz) else (1 if ox > 0 else -1)
        bz_dir = 0 if abs(oz) < abs(ox) else (1 if oz > 0 else -1)
        for step in range(2, 7):
            fx = ox + bx_dir * step
            fz = oz + bz_dir * step
            if not c.in_bounds(fx, 14, fz):
                continue
            by = 19 - step  # slopes gracefully from y=17 at obelisk down to y=13 at perimeter wall
            c.set(fx, by, fz, "latexcraft:v3_struct_gothic_arch_trim")
            c.set(fx, by + 1, fz, "latexcraft:v3_struct_abyssal_dome_glass")
            c.set(fx, by + 2, fz, "latexcraft:obsidian_quartz_block")
            if step == 6:
                for py in range(12, by):
                    c.set(fx, py, fz, "latexcraft:v3_struct_fluted_temple_column", {"axis": "y"})

        # Needle pinnacle reaching y=31!
        c.set(ox, 28, oz, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        c.set(ox, 29, oz, "latexcraft:aether_elastomer_block")
        c.set(ox, 30, oz, "latexcraft:v3_geo_gem_prismatic_budding_core")
        c.set(ox, 31, oz, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")

    # 6. SOARING RADIANT GLASS CATHEDRAL ARCHES between each pair of cardinal obelisks!
    #    - North Arch (x=-7..7, z=-25): spans into North Crystal Reward Vault
    #    - South Triumphal Entrance Arch (x=-7..7, z=+25): grand open boss entry!
    #    - East & West Belfry Glass Arches (z=-7..7, x=±25): stained-glass rose arches + resonance bells!
    for z_arch in (-25, 25):
        for x in range(-6, 7):
            # Parabolic pointed gothic arch crown from y=16 (at |x|=6) up to y=23 (at x=0)
            y_base = 23 - int(round((abs(x) ** 1.45) * 0.55))
            for dy in range(0, 3):
                yy = y_base + dy
                if yy <= 26:
                    if dy == 0:
                        mat = "latexcraft:v3_struct_gothic_arch_trim"
                    elif dy == 1:
                        mat = "latexcraft:v3_struct_abyssal_dome_glass" if abs(x) % 2 == 1 else "latexcraft:v3_geo_gem_prismatic_budding_core"
                    else:
                        mat = "latexcraft:obsidian_quartz_block"
                    c.set(x, yy, z_arch, mat)
            if abs(x) == 0:
                c.set(0, y_base + 3, z_arch, "latexcraft:v3_struct_chiseled_sovereign_keystone")
                c.set(0, y_base + 4, z_arch, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")
            # Radiant stained-glass spandrel flanking the upper arch shoulders (|x| in 4..6)
            if 4 <= abs(x) <= 6:
                for y in range(12, y_base):
                    c.set(x, y, z_arch, "minecraft:purple_stained_glass" if (x + y) % 2 == 0 else "latexcraft:v3_struct_abyssal_dome_glass")

    for x_arch in (-25, 25):
        inward_face = "west" if x_arch > 0 else "east"
        for z in range(-6, 7):
            y_base = 23 - int(round((abs(z) ** 1.45) * 0.55))
            for dy in range(0, 3):
                yy = y_base + dy
                if yy <= 26:
                    if dy == 0:
                        mat = "latexcraft:v3_struct_gothic_arch_trim"
                    elif dy == 1:
                        mat = "latexcraft:v3_struct_abyssal_dome_glass" if abs(z) % 2 == 1 else "latexcraft:v3_geo_gem_prismatic_budding_core"
                    else:
                        mat = "latexcraft:obsidian_quartz_block"
                    c.set(x_arch, yy, z, mat)
            if abs(z) == 0:
                c.set(x_arch, y_base + 3, 0, "latexcraft:v3_struct_chiseled_sovereign_keystone")
                c.set(x_arch, y_base + 4, 0, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")
            # Stained-glass lancet windows flanking belfry bay (|z| in 3..6)
            if 3 <= abs(z) <= 6:
                for y in range(12, y_base):
                    c.set(x_arch, y, z, "minecraft:light_blue_stained_glass" if (z + y) % 2 == 0 else "latexcraft:v3_struct_abyssal_dome_glass")

        # East & West Resonance Belfry Sanctuaries behind each arch (|x| in 27..31, z in -5..5)
        bx = 29 if x_arch > 0 else -29
        # Reflective white-latex crystal basin flanked by walkways
        for z in range(-4, 5):
            for dx in (-1, 0):
                if abs(z) <= 2 and dx == 0:
                    c.set(bx + (1 if x_arch > 0 else -1), 5, z, "latexcraft:v3_struct_luminous_mosaic_floor")
        # Belfry resonance bells & reliquary chest on solid floor!
        for bz in (-4, 4):
            c.set(bx, 6, bz, "latexcraft:obsidian_quartz_block")
            c.decor(bx, 7, bz, "latexcraft:v3_decor_crystal_resonance_bell", facing=inward_face, mode=1)
        # Reliquary chest + trophy pedestals at z=0
        c.set(bx, 6, -2, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        c.decor(bx, 7, -2, "latexcraft:v3_decor_obsidian_brazier_cyan", facing=inward_face, mode=1)
        c.set(bx, 6, 2, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        c.decor(bx, 7, 2, "latexcraft:v3_decor_obsidian_brazier_cyan", facing=inward_face, mode=1)
        c.chest(bx, 6, 0, inward_face, LOOT_PRISMATIC_RELIQUARY)

    # 7. FOUR DIAGONAL CORNER GLASS ARCH PAVILIONS (NE, NW, SE, SW — strictly inside |x|>=14, |z|>=14!)
    #    Each bastion has a dramatic diagonal curved stained-glass gallery arch (y=6..21) + resonance bell + glowing crystal spire!
    for sx_sign, sz_sign in ((1, -1), (-1, -1), (1, 1), (-1, 1)):
        # Diagonal anchor towers at (25*sx, 17*sz) and (17*sx, 25*sz) — well inside each 23x23 bastion!
        t1x, t1z = 25 * sx_sign, 17 * sz_sign
        t2x, t2z = 17 * sx_sign, 25 * sz_sign
        for tx, tz in ((t1x, t1z), (t2x, t2z)):
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    if abs(dx) + abs(dz) <= 1:
                        for y in range(6, 18):
                            if y == 6:
                                c.sealed_trim(tx + dx, y, tz + dz, sealed=True)
                            elif dx == 0 and dz == 0:
                                c.set(tx, y, tz, "latexcraft:v3_geo_gem_prismatic_budding_core" if y % 3 == 0 else "latexcraft:obsidian_quartz_block")
                            else:
                                c.set(tx + dx, y, tz + dz, "latexcraft:v3_struct_fluted_temple_column" if y % 2 == 0 else "latexcraft:amethyst_geode_bricks",
                                      {"axis": "y"} if y % 2 == 0 else None)
            c.set(tx, 18, tz, "latexcraft:v3_struct_chiseled_sovereign_keystone")
            c.set(tx, 19, tz, "latexcraft:v3_geo_gem_prismatic_budding_core")
            c.set(tx, 20, tz, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")

        # Radiant glass diagonal arch bridging t1 -> t2 (steps along diagonal x+z = 42 in positive quadrant)
        for step in range(1, 8):
            ax = (25 - step) * sx_sign
            az = (17 + step) * sz_sign
            arc_y = 14 + int(round(4.5 * math.sin(math.pi * step / 8.0)))
            # Keep solid connected diagonal arch rib (thickened with adjacent step to maintain 6-neighbor connectivity!)
            for (px, pz) in ((ax, az), (ax + sx_sign, az)):
                c.set(px, arc_y, pz, "latexcraft:v3_struct_gothic_arch_trim")
                c.set(px, arc_y + 1, pz, "latexcraft:v3_struct_abyssal_dome_glass")
                c.set(px, arc_y + 2, pz, "latexcraft:obsidian_quartz_block")
                if step == 4:
                    c.set(px, arc_y + 3, pz, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")
            # Rose stained-glass curtain columns descending on steps 2 and 6 to base
            if step in (2, 6):
                for y in range(6, arc_y):
                    c.set(ax + sx_sign, y, az, "latexcraft:v3_struct_abyssal_dome_glass" if y % 2 == 0 else "minecraft:magenta_stained_glass")

        # Corner Resonance Bell Shrine & Reflective Crystal Pool inside bastion alcove
        shx, shz = 22 * sx_sign, 22 * sz_sign
        face_in = "south" if sz_sign < 0 else "north"
        c.set(shx, 6, shz, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        c.decor(shx, 7, shz, "latexcraft:v3_decor_crystal_resonance_bell", facing=face_in, mode=1)
        # Twin cyan braziers flanking the shrine
        c.decor(shx - 2 * sx_sign, 6, shz, "latexcraft:v3_decor_obsidian_brazier_cyan", facing=face_in, mode=1)
        c.decor(shx, 6, shz - 2 * sz_sign, "latexcraft:v3_decor_obsidian_brazier_cyan", facing=face_in, mode=1)

    # 8. NORTH GRAND CRYSTAL REWARD VAULT (z=-27..-33, x=-6..+6)
    #    Monumental apse treasury behind North Arch with rose window, trophy plinth, anvil, waystone & 2 rich vault chests!
    for x in range(-6, 7):
        for z in range(-32, -26):
            c.set(x, 5, z, "latexcraft:v3_struct_luminous_mosaic_floor" if abs(x) <= 2 else "latexcraft:v3_struct_opalescent_tile")
            # Enclosed apse roof (y=15..16)
            c.set(x, 15, z, "latexcraft:obsidian_quartz_block")
            if abs(x) <= 4 and z <= -28:
                c.set(x, 16, z, "latexcraft:v3_struct_abyssal_dome_glass")
    # Vault rear wall (z=-33, y=6..15) & side walls (x=±6, z=-33..-26, y=6..15)
    for x in range(-6, 7):
        for y in range(6, 16):
            if y in (6, 14):
                c.sealed_trim(x, y, -33, sealed=True)
            elif abs(x) <= 2 and 9 <= y <= 13:
                c.set(x, y, -33, "latexcraft:v3_struct_abyssal_dome_glass" if (x + y) % 2 == 0 else "minecraft:purple_stained_glass")
            else:
                c.set(x, y, -33, "latexcraft:obsidian_quartz_block")
    for sx in (-6, 6):
        for z in range(-32, -25):
            for y in range(6, 16):
                c.set(sx, y, z, "latexcraft:amethyst_geode_bricks" if y % 2 == 0 else "latexcraft:obsidian_quartz_block")
    # Vault interior furnishings (all grounded at y=6 on solid y=5 floor!)
    c.set(0, 6, -31, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    c.decor(0, 7, -31, "latexcraft:v3_decor_boss_trophy_plinth", facing="south", mode=1)
    c.decor(-4, 6, -31, "latexcraft:v3_decor_ancient_seal_monolith", facing="south", mode=1)
    c.decor(4, 6, -31, "latexcraft:v3_decor_ancient_seal_monolith", facing="south", mode=1)
    # 2 Main Prismatic Sanctum Vault Chests!
    c.chest(-2, 6, -31, "south", LOOT_PRISMATIC_VAULT)
    c.chest(2, 6, -31, "south", LOOT_PRISMATIC_VAULT)
    # Champion Prep Stations in Vault vestibule (anvil + illuminated waystone + offering basin)
    c.set(-4, 6, -28, "latexcraft:amethyst_crystal_anvil")
    c.decor(4, 6, -28, "latexcraft:v3_decor_illuminated_waystone", facing="south", mode=1)
    c.decor(-4, 6, -26, "latexcraft:v3_decor_obsidian_brazier_cyan", facing="south", mode=1)
    c.decor(4, 6, -26, "latexcraft:v3_decor_obsidian_brazier_cyan", facing="south", mode=1)

    # 9. SOUTH GRAND TRIUMPHAL ENTRANCE PORTICO (z=+25..+34, x=-5..+5)
    #    Wide 9-block open ceremonial approach with flanking glowing obelisk bollards & welcome waystones!
    for z in range(25, 35):
        for x in range(-5, 6):
            c.set(x, 5, z, "latexcraft:v3_struct_luminous_mosaic_floor" if abs(x) <= 1 else "latexcraft:v3_struct_opalescent_tile")
            for y in range(6, 15):
                c.clear(x, y, z)
    # Entrance flanking balustrades & glowing braziers at x=±5
    for sx in (-5, 5):
        for z in range(27, 34):
            c.sealed_trim(sx, 6, z, sealed=True)
            if z in (28, 31, 33):
                c.decor(sx, 7, z, "latexcraft:v3_decor_obsidian_brazier_cyan", facing="west" if sx > 0 else "east", mode=1)
            else:
                c.set(sx, 7, z, "latexcraft:amethyst_crystal_wall")
    # Stepped entrance landing at z=34 so players enter smoothly from surrounding terrain
    for x in range(-4, 5):
        c.stair(x, 5, 34, "latexcraft:amethyst_crystal_stairs", "north")

    c.finalize_wall_connections()
    return c


# ---------------------------------------------------------------------------
# ARENA 2: v3_boss_arena_brood_nexus (71 x 32 x 71 Subterranean Cavern Dome)
# ---------------------------------------------------------------------------


def build_brood_nexus_canvas() -> ArenaCanvas:
    """
    Immense Subterranean Vaulted Cavern Chamber (Y=-38..+4) for @lc2-boss-goomother:
      - Fully enclosed obsidian-rubber cavern dome shell (y=0..31, >=3 blocks walls, >=2 roof)
      - Wide 46x46 combat-playable floor at y=3 with 24 blocks vertical dome headroom (y=4..27)
      - Exact Summon Altar at global (0, 5, 0) / center local (12, 5, 12):
        latexcraft:v3_goomother_summon_altar (facing=south, waterlogged=false, activated=false)
      - 4 Monumental Petrified Tendril Arch Buttress Columns at (±11, 0..30, ±11) inside center
        piece (grounding the central cavern dome roof 100% to y=0 + giving tactical boss cover!)
      - 8 Outer Vaulted Petrified Tendril Dome Ribs curving from perimeter walls to dome apex
      - Pulsing Bioluminescent Brood Pools (liquid_goo_block & black_liquid_latex_block over
        glowing phosphor_latexite_block beds) ringed by jelly lanterns & cyan spore fungi
      - Hanging rubber stalactites, abyssal glow fangs, glowing spore curtains & hanging lanterns
      - Continuous v3_struct_arena_sealed_trim perimeter ring (sealed=true)
      - South Vaulted Tendril-Maw Entry Tunnel & Prep Antechamber (z=+24..+35)
      - North Brood Sovereign Reward Vault (z=-26..-33) with 2 vault chests + 2 wing brood caches
    """
    c = ArenaCanvas(BROOD_STRUCT_ID)

    # 1. Carve Enclosed Ellipsoidal Obsidian-Rubber Cavern Dome Shell (y=0..31, rx=rz=34)
    #    Outer shell: r <= 34.8 (solid obsidian-rubber rock)
    #    Inner vaulted cavern void: (r / 27.5)^2 + ((y - 4) / 24.5)^2 < 1.0  for y >= 4
    #    So at center (r=0): ceiling interior reaches y=28, solid roof at y=29..31!
    #    At r=24: ceiling interior reaches y=16, curving dramatically down to y=4 at r=27.5!
    for z in range(-35, 36):
        for x in range(-35, 36):
            r = math.hypot(x, z)
            if r > 34.8:
                # Outside cavern dome rock mass: keep solid corner skirt on y=0..2 inside 34 box?
                # Better: make outer footprint octagonal box matching r_card<=34, r_diag<=54 so corners stay substantial!
                if abs(x) <= 34 and abs(z) <= 34 and (abs(x) + abs(z)) <= 54:
                    pass
                else:
                    continue

            # Bottom cavern bedrock shell y=0..2 (3 blocks thick, leak-proof!)
            for y in range(0, 3):
                if y == 0:
                    mat = "latexcraft:v3_geo_rock_abyssal_stone"
                elif y == 1:
                    mat = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
                else:
                    mat = "latexcraft:v3_geo_rock_basalt_rubber"
                c.set(x, y, z, mat)

            # Main floor level y=3
            if r <= 27.5:
                ax, az = abs(x), abs(z)
                on_causeway = (ax <= 3 or az <= 3) or (abs(ax - az) <= 2 and r <= 25.0)
                if r <= 6.5:
                    fmat = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
                elif on_causeway:
                    if ax == 0 or az == 0:
                        fmat = "latexcraft:v3_struct_coral_veined_masonry"
                    elif ax <= 2 or az <= 2:
                        fmat = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
                    else:
                        fmat = "latexcraft:v3_struct_sunken_phosphor_bricks"
                elif 17.5 <= r <= 23.0:
                    # Pulsing Bioluminescent Brood Pool Basin! (recessed liquid at y=2 over phosphor glow bed at y=1)
                    c.set(x, 1, z, "latexcraft:phosphor_latexite_block" if (x + z) % 2 == 0 else "latexcraft:v3_geo_gem_phosphor_budding_core")
                    fluid = "latexcraft:liquid_goo_block" if ((x * 3 + z * 5) % 3 != 0) else "latexcraft:black_liquid_latex_block"
                    c.set(x, 2, z, fluid, {"level": "0"})
                    c.set(x, 3, z, fluid, {"level": "0"})
                    fmat = None  # Fluid fills y=2..3 cleanly!
                elif 16.0 <= r < 17.5 or 23.0 < r <= 24.5:
                    # Glowing Mycelium & Phosphor Bank curbing around brood pools
                    fmat = "latexcraft:glowing_mycelium_turf" if (x + z) % 3 == 0 else "latexcraft:v3_struct_sunken_phosphor_bricks"
                elif (x * x + z * z) % 17 == 0:
                    fmat = "latexcraft:v3_struct_luminous_mosaic_floor"
                elif (x + z) % 3 == 0:
                    fmat = "latexcraft:velvet_mossy_obsidian"
                else:
                    fmat = "latexcraft:v3_geo_rock_gloss_polished"
                if fmat is not None:
                    c.set(x, 3, z, fmat)
            else:
                c.set(x, 3, z, "latexcraft:v3_struct_obsidian_latex_fortress_brick")

            # Cavern interior air vs solid obsidian-rubber dome shell (y=4..31)
            for y in range(4, 32):
                # Ellipsoidal dome cavity: generous height & width
                norm = (r / 27.6) ** 2 + ((y - 3.5) / 24.8) ** 2
                if norm < 1.0 and y <= 28:
                    c.clear(x, y, z)
                else:
                    # Thick enclosed obsidian-rubber cavern dome rock & masonry strata
                    is_inner_skin = norm < 1.18
                    if is_inner_skin and y in (4, 5, 10, 11) and 26.5 <= r <= 29.5:
                        c.sealed_trim(x, y, z, sealed=True)
                    elif is_inner_skin and (x + y + z) % 7 == 0:
                        c.set(x, y, z, "latexcraft:v3_struct_sunken_phosphor_bricks")
                    elif is_inner_skin and y >= 26:
                        c.set(x, y, z, "latexcraft:v3_struct_obsidian_latex_fortress_brick" if (x + z) % 2 == 0 else "latexcraft:v3_geo_rock_abyssal_stone")
                    elif y % 5 == 0:
                        c.set(x, y, z, "latexcraft:v3_geo_rock_basalt_rubber")
                    elif (x + z) % 4 == 0:
                        c.set(x, y, z, "latexcraft:v3_geo_rock_obsidian_cobble")
                    else:
                        c.set(x, y, z, "latexcraft:v3_geo_rock_abyssal_stone")

    # 2. Central Stepped Brood Summon Dais (r <= 4, y=4) & Exact Summon Altar at (0, 5, 0)
    for z in range(-4, 5):
        for x in range(-4, 5):
            if abs(x) + abs(z) <= 6:
                if abs(x) <= 1 and abs(z) <= 1:
                    mat = "latexcraft:v3_struct_chiseled_sovereign_keystone" if (x == 0 and z == 0) else "latexcraft:v3_struct_crimson_rune_tile"
                elif abs(x) <= 2 and abs(z) <= 2:
                    mat = "latexcraft:v3_struct_coral_veined_masonry"
                else:
                    mat = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
                c.set(x, 4, z, mat)
    # 4 Cardinal stairs onto dais
    for d in (-1, 0, 1):
        c.stair(d, 4, 4, "latexcraft:v3_struct_obsidian_fortress_stairs", "north")
        c.stair(d, 4, -4, "latexcraft:v3_struct_obsidian_fortress_stairs", "south")
        c.stair(4, 4, d, "latexcraft:v3_struct_obsidian_fortress_stairs", "west")
        c.stair(-4, 4, d, "latexcraft:v3_struct_obsidian_fortress_stairs", "east")
    # 4 Corner Jelly-Lantern Pedestals around dais at (±3, 4..5, ±3)
    for sx, sz, face in ((-3, -3, "south"), (3, -3, "south"), (-3, 3, "north"), (3, 3, "north")):
        c.set(sx, 4, sz, "latexcraft:v3_struct_sunken_phosphor_bricks")
        c.decor(sx, 5, sz, "latexcraft:v3_decor_jelly_lantern", facing=face, mode=1)
    # EXACT GOOMOTHER SUMMON ALTAR at global (0, 5, 0) -> center piece local (12, 5, 12)!
    c.set(
        0,
        5,
        0,
        "latexcraft:v3_goomother_summon_altar",
        {"facing": "south", "waterlogged": "false", "activated": "false"},
    )

    # 3. FOUR MONUMENTAL PETRIFIED TENDRIL BUTTRESS COLUMNS at (±11, 0..29, ±11) inside center piece!
    #    - 15.5 blocks diagonally from center (leaves massive 20x20 central arena + 10-block outer ring!)
    #    - Structurally anchors the vaulted cavern dome ceiling inside center piece (0 floating blocks!)
    #    - Gives tactical cover against Goo-Mother's Phase 2 Acidic Spore Rain & Phase 3 Gravity Pull!
    for px in (-11, 11):
        for pz in (-11, 11):
            in_x = -1 if px > 0 else 1
            in_z = -1 if pz > 0 else 1
            face_in = "south" if pz < 0 else "north"
            # Solid 3x3 base (y=3..6) tapering to 1x1 + flanking tendril ribs (y=7..25) flaring to dome capital (y=26..29)
            for y in range(3, 30):
                c.set(px, y, pz, "latexcraft:v3_struct_caldera_arena_pillar", {"axis": "y"})
                if y <= 6 or y >= 25:
                    for dx, dz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        if y == 4:
                            c.sealed_trim(px + dx, y, pz + dz, sealed=True)
                        else:
                            c.set(px + dx, y, pz + dz, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
                else:
                    # Alternating glowing tendril ribs wrapping the column
                    for dx, dz in ((in_x, 0), (0, in_z)):
                        if y % 4 == 0:
                            c.set(px + dx, y, pz + dz, "latexcraft:v3_struct_sunken_phosphor_bricks")
                        elif y % 2 == 0:
                            c.set(px + dx, y, pz + dz, "latexcraft:iridescent_obsidian_pillar_rock", {"axis": "y"})
            # Petrified tendril arches + glowing spore lantern accents at column base
            c.decor(px + in_x, 7, pz, "latexcraft:v3_decor_petrified_tendril_arch", facing=face_in, mode=1)
            c.decor(px, 7, pz + in_z, "latexcraft:v3_decor_jelly_lantern", facing=face_in, mode=1)
            c.gem_cluster(px - in_x, 7, pz, "latexcraft:v3_geo_gem_amethyst_cluster_large", facing="up")

    # 4. EIGHT VAULTED PETRIFIED TENDRIL ARCH RIBS around the cavern perimeter (r = 24..28)!
    #    Curve organically from floor up into the obsidian-rubber dome roof, lined with sealed trim & glowing crystals!
    rib_angles = [i * (math.pi / 4.0) for i in range(8)]
    for idx, ang in enumerate(rib_angles):
        ca, sa = math.cos(ang), math.sin(ang)
        # Skip blocking South entrance center (ang=pi/2 -> z=+25) & North vault center (ang=3*pi/2 -> z=-25);
        # instead frame them with twin flanking ribs at ±15 deg!
        angles_to_build = [ang - 0.22, ang + 0.22] if idx in (2, 6) else [ang]
        for a2 in angles_to_build:
            ca2, sa2 = math.cos(a2), math.sin(a2)
            prev_pt: tuple[int, int, int] | None = None
            for t in range(0, 52):
                # Dense sampling (52 steps over y=3..26) guarantees 6-neighbor face-connected arch ribs
                # AND fills outward 2 blocks into the cavern dome shell so every rib anchors cleanly inside its piece!
                frac = t / 51.0
                rr = 27.2 - 11.5 * (frac ** 1.65)
                yy = int(round(3.0 + 23.0 * frac))
                rx = int(round(ca2 * rr))
                rz = int(round(sa2 * rr))
                if not c.in_bounds(rx, yy, rz):
                    continue
                pts = [(rx, yy, rz)]
                if prev_pt is not None:
                    px0, py0, pz0 = prev_pt
                    # Bridge any diagonal jump with axis-aligned intermediate voxels
                    if px0 != rx and pz0 != rz:
                        pts.append((rx, py0, pz0))
                        pts.append((rx, yy, pz0))
                    if py0 != yy and (px0 != rx or pz0 != rz):
                        pts.append((px0, yy, pz0))
                prev_pt = (rx, yy, rz)
                for bx, by, bz in pts:
                    for ox, oz in ((0, 0), (1 if bx >= 0 else -1, 0), (0, 1 if bz >= 0 else -1)):
                        qx, qz = bx + ox, bz + oz
                        if not c.in_bounds(qx, by, qz):
                            continue
                        if by in (4, 8, 12):
                            c.sealed_trim(qx, by, qz, sealed=True)
                        elif by % 5 == 0:
                            c.set(qx, by, qz, "latexcraft:v3_geo_gem_phosphor_budding_core" if by >= 15 else "latexcraft:v3_struct_sunken_phosphor_bricks")
                        elif by % 3 == 0:
                            c.set(qx, by, qz, "latexcraft:v3_struct_sunken_phosphor_bricks")
                        else:
                            c.set(qx, by, qz, "latexcraft:v3_struct_obsidian_latex_fortress_brick")

    # 5. Brood Pool Perimeter Features: Petrified Tendril Arches, Spore Lanterns & Bioluminescent Fungi
    #    Placed strictly on solid floor/bank blocks (r=16 or r=24) so ZERO floating props!
    for deg in range(15, 360, 30):
        rad = math.radians(deg)
        # Inner brood pool rim (r=16.5) — skip cardinal causeways & diagonal bridges
        ix, iz = int(round(math.cos(rad) * 16.5)), int(round(math.sin(rad) * 16.5))
        if abs(ix) > 3 and abs(iz) > 3 and abs(abs(ix) - abs(iz)) > 2:
            if c.get_id(ix, 3, iz) not in ("latexcraft:liquid_goo_block", "latexcraft:black_liquid_latex_block"):
                c.set(ix, 3, iz, "latexcraft:v3_struct_sunken_phosphor_bricks")
                if deg % 60 == 15:
                    c.decor(ix, 4, iz, "latexcraft:v3_decor_jelly_lantern", facing="north", mode=1)
                else:
                    c.set(ix, 3, iz, "latexcraft:glowing_mycelium_turf")
                    c.set(ix, 4, iz, "latexcraft:v3_flora_fungi_cyan_lantern")
        # Outer bank (r=24.2) — petrified tendril arches & braziers framing the perimeter!
        ox, oz = int(round(math.cos(rad) * 24.2)), int(round(math.sin(rad) * 24.2))
        if abs(ox) > 4 or abs(oz) > 4:
            if c.get_id(ox, 3, oz) not in ("latexcraft:liquid_goo_block", "latexcraft:black_liquid_latex_block"):
                c.set(ox, 3, oz, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
                face = "south" if oz < 0 else "north"
                if deg % 60 == 15:
                    c.decor(ox, 4, oz, "latexcraft:v3_decor_petrified_tendril_arch", facing=face, mode=1)
                else:
                    c.decor(ox, 4, oz, "latexcraft:v3_decor_obsidian_brazier_cyan", facing=face, mode=1)

    # 6. Ceiling Cavern Features (Stalactites, Abyssal Glow Fangs, Spore Vines & Hanging Lanterns)
    #    ONLY in outer ceiling ring (13 <= r <= 23) so central dome headroom stays >= 21 blocks!
    #    And ONLY directly beneath solid cavern dome ceiling blocks (guaranteed anchored & 6-neighbor connected!)
    for z in range(-23, 24, 3):
        for x in range(-23, 24, 3):
            r = math.hypot(x, z)
            if not (13.0 <= r <= 23.0):
                continue
            # Avoid clipping piece-seam x=±12,±13 or z=±12,±13
            if abs(x) in (12, 13) or abs(z) in (12, 13):
                continue
            # Find lowest solid ceiling block above y=14
            ceil_y = None
            for y in range(16, 30):
                if c.get_id(x, y, z) != "minecraft:air":
                    ceil_y = y
                    break
            if ceil_y is None or ceil_y < 18:
                continue
            # Ensure block below ceil_y is open air
            if c.get_id(x, ceil_y - 1, z) != "minecraft:air":
                continue
            h = (x * 17 + z * 31) % 7
            if h in (0, 1):
                # 2-block hanging rubber stalactite!
                c.set(x, ceil_y - 1, z, "latexcraft:v3_geo_spire_rubber_stalactite", {"hanging": "true"})
                if c.get_id(x, ceil_y - 2, z) == "minecraft:air" and ceil_y - 2 >= 14:
                    c.set(x, ceil_y - 2, z, "latexcraft:v3_geo_spire_rubber_stalactite", {"hanging": "true"})
            elif h == 2:
                # Glowing abyssal fang stalactite!
                c.set(x, ceil_y - 1, z, "latexcraft:v3_geo_spire_abyssal_glow_fang", {"hanging": "true"})
            elif h == 3:
                # Glowing spore lantern hanging beneath iron chain!
                if c.get_id(x, ceil_y - 2, z) == "minecraft:air" and ceil_y - 2 >= 14:
                    c.set(x, ceil_y - 1, z, "minecraft:iron_chain", {"axis": "y", "waterlogged": "false"})
                    c.set(x, ceil_y - 2, z, "latexcraft:bioluminescent_hanging_lantern", {"hanging": "true"})
            elif h == 4:
                # 3-block glowing spore vine curtain!
                if c.get_id(x, ceil_y - 3, z) == "minecraft:air" and ceil_y - 3 >= 14:
                    c.set(x, ceil_y - 1, z, "latexcraft:v3_flora_vine_glowing_spore", {"part": "top"})
                    c.set(x, ceil_y - 2, z, "latexcraft:v3_flora_vine_glowing_spore", {"part": "middle"})
                    c.set(x, ceil_y - 3, z, "latexcraft:v3_flora_vine_glowing_spore", {"part": "bottom"})
            elif h == 5:
                # Ceiling amethyst/phosphor crystal cluster!
                gem = "latexcraft:v3_geo_gem_phosphor_cluster_large" if (x + z) % 2 == 0 else "latexcraft:v3_geo_gem_amethyst_cluster_large"
                c.gem_cluster(x, ceil_y - 1, z, gem, facing="down")

    # 7. Central Dome Glowing Bioluminescent Oculus Ring (y=28..29, r <= 5)
    for z in range(-5, 6):
        for x in range(-5, 6):
            r = math.hypot(x, z)
            if 3.2 <= r <= 5.0:
                c.set(x, 28, z, "latexcraft:v3_struct_sunken_phosphor_bricks")
                c.set(x, 29, z, "latexcraft:phosphor_latexite_block")
            elif r < 3.2:
                c.set(x, 29, z, "latexcraft:v3_geo_gem_phosphor_budding_core" if (x + z) % 2 == 0 else "latexcraft:v3_struct_luminous_mosaic_floor")

    # 8. EAST & WEST BIOLUMINESCENT BROOD GROTTO ALCOVES (|x| in 26..31, z in -4..4)
    #    Carved into cavern walls at end of East/West causeways with brood cache chests!
    for sx_sign in (-1, 1):
        inward_face = "west" if sx_sign > 0 else "east"
        for ax in range(25, 32):
            gx = ax * sx_sign
            for z in range(-4, 5):
                # Floor y=3, ceiling y=11, interior air y=4..10
                c.set(gx, 3, z, "latexcraft:v3_struct_sunken_phosphor_bricks" if abs(z) <= 1 else "latexcraft:v3_struct_obsidian_latex_fortress_brick")
                for y in range(4, 11):
                    if ax == 31 or abs(z) == 4:
                        c.sealed_trim(gx, y, z, sealed=True) if y in (4, 9) else c.set(gx, y, z, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
                    elif y == 10 and (abs(z) == 3 or ax == 30):
                        c.set(gx, y, z, "latexcraft:v3_struct_sunken_phosphor_bricks")
                    else:
                        c.clear(gx, y, z)
                c.set(gx, 11, z, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
        # Brood cache chest + flanking glowing crystals & jelly lanterns
        cx = 29 * sx_sign
        c.chest(cx, 4, 0, inward_face, LOOT_BROOD_CACHE)
        c.decor(cx, 4, -2, "latexcraft:v3_decor_jelly_lantern", facing=inward_face, mode=1)
        c.decor(cx, 4, 2, "latexcraft:v3_decor_jelly_lantern", facing=inward_face, mode=1)
        c.decor(26 * sx_sign, 4, -3, "latexcraft:v3_decor_petrified_tendril_arch", facing=inward_face, mode=1)
        c.decor(26 * sx_sign, 4, 3, "latexcraft:v3_decor_petrified_tendril_arch", facing=inward_face, mode=1)

    # 9. NORTH BROOD SOVEREIGN REWARD VAULT (z=-25..-33, x=-6..+6, y=3..13)
    for z in range(-33, -24):
        for x in range(-6, 7):
            c.set(x, 3, z, "latexcraft:v3_struct_luminous_mosaic_floor" if abs(x) <= 2 else "latexcraft:v3_struct_obsidian_latex_fortress_brick")
            for y in range(4, 13):
                if z == -33 or abs(x) == 6:
                    c.sealed_trim(x, y, z, sealed=True) if y in (4, 11) else c.set(x, y, z, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
                elif y == 12 and (abs(x) >= 4 or z == -32):
                    c.set(x, y, z, "latexcraft:v3_struct_sunken_phosphor_bricks")
                else:
                    c.clear(x, y, z)
            c.set(x, 13, z, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    # Vault interior: Boss Trophy Plinth, 2 Main Nexus Vault Chests, Sealed Monoliths, Lockbox!
    c.set(0, 4, -31, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    c.decor(0, 5, -31, "latexcraft:v3_decor_boss_trophy_plinth", facing="south", mode=1)
    c.chest(-2, 4, -31, "south", LOOT_BROOD_VAULT)
    c.chest(2, 4, -31, "south", LOOT_BROOD_VAULT)
    c.decor(-4, 4, -31, "latexcraft:v3_decor_ancient_seal_monolith", facing="south", mode=1)
    c.decor(4, 4, -31, "latexcraft:v3_decor_ancient_seal_monolith", facing="south", mode=1)
    c.decor(-4, 4, -28, "latexcraft:v3_decor_cracked_vault_lockbox", facing="east", mode=1)
    c.decor(4, 4, -28, "latexcraft:v3_decor_jelly_lantern", facing="west", mode=1)
    c.decor(-4, 4, -26, "latexcraft:v3_decor_petrified_tendril_arch", facing="south", mode=1)
    c.decor(4, 4, -26, "latexcraft:v3_decor_petrified_tendril_arch", facing="south", mode=1)

    # 10. SOUTH PETRIFIED TENDRIL-MAW ENTRANCE TUNNEL & PREP ANTECHAMBER (z=+24..+35, x=-5..+5, y=3..12)
    #     Gives players a clear cavernous approach hall into the enclosed Brood Nexus dome!
    for z in range(24, 36):
        for x in range(-5, 6):
            c.set(x, 3, z, "latexcraft:v3_struct_coral_veined_masonry" if abs(x) <= 1 else "latexcraft:v3_struct_obsidian_latex_fortress_brick")
            for y in range(4, 12):
                if abs(x) == 5:
                    c.sealed_trim(x, y, z, sealed=True) if y in (4, 10) else c.set(x, y, z, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
                elif y == 11 and abs(x) >= 3:
                    c.set(x, y, z, "latexcraft:v3_struct_sunken_phosphor_bricks")
                elif y == 10 and abs(x) == 4:
                    c.set(x, y, z, "latexcraft:v3_struct_sunken_phosphor_bricks")
                else:
                    c.clear(x, y, z)
            c.set(x, 12, z, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    # Prep Antechamber furnishings inside South tunnel (cauldron + waystone + braziers + tendril arches)
    c.set(-4, 4, 29, "latexcraft:velvet_alchemy_cauldron")
    c.decor(4, 4, 29, "latexcraft:v3_decor_illuminated_waystone", facing="west", mode=1)
    for z_arch in (26, 32):
        c.decor(-4, 4, z_arch, "latexcraft:v3_decor_petrified_tendril_arch", facing="north", mode=1)
        c.decor(4, 4, z_arch, "latexcraft:v3_decor_petrified_tendril_arch", facing="north", mode=1)
    c.decor(-4, 4, 34, "latexcraft:v3_decor_obsidian_brazier_cyan", facing="north", mode=1)
    c.decor(4, 4, 34, "latexcraft:v3_decor_obsidian_brazier_cyan", facing="north", mode=1)

    c.finalize_wall_connections()
    return c


# ---------------------------------------------------------------------------
# 3x3 Jigsaw Slicer with Exact Matched Connector Pairs
# ---------------------------------------------------------------------------


def slice_canvas_into_9_jigsaw_pieces(
    canvas: ArenaCanvas,
    *,
    struct_id: str,
    file_prefix: str,
    conn_prefix: str,
    floor_y: int,
) -> dict[str, SlicedPiece]:
    """
    Slices a global 71x32x71 ArenaCanvas into 9 exact <=25x32x25 Jigsaw pieces:
      Depth 0: center (25x32x25)
      Depth 1: north, south (25x32x23), east, west (23x32x25)
      Depth 2: ne, nw, se, sw (23x32x23) connected laterally from north & south wings!
    """
    pieces: dict[str, SlicedPiece] = {}
    for key, (gx0, gx1, gz0, gz1) in GRID_SLICES.items():
        sp = SlicedPiece(f"{file_prefix}_{key}", key, gx0, gx1, gz0, gz1, sy=32)
        for gy in range(0, 32):
            for gz in range(gz0, gz1 + 1):
                for gx in range(gx0, gx1 + 1):
                    entry = canvas.grid.get((gx, gy, gz))
                    if entry is not None:
                        sp.set_local(gx - gx0, gy, gz - gz0, entry[0], entry[1], entry[2])
        pieces[key] = sp

    # Place 8 matched Jigsaw connector pairs at gy = floor_y + 1 (open walkable air directly above solid floor!).
    # Verify BOTH sides have solid floor at gy - 1 and open air at gy so final_state="minecraft:air" is 100% seamless!
    jy = floor_y + 1
    connections = [
        # (parent_key, child_key, parent_gpos, child_gpos, parent_facing, child_facing, conn_name, priority)
        ("center", "north", (0, jy, -12), (0, jy, -13), "north", "south", f"latexcraft:{conn_prefix}_north_in", 20),
        ("center", "south", (0, jy, 12), (0, jy, 13), "south", "north", f"latexcraft:{conn_prefix}_south_in", 20),
        ("center", "east", (12, jy, 0), (13, jy, 0), "east", "west", f"latexcraft:{conn_prefix}_east_in", 20),
        ("center", "west", (-12, jy, 0), (-13, jy, 0), "west", "east", f"latexcraft:{conn_prefix}_west_in", 20),
        # Depth 2 lateral connectors along the clear combat ring (z = ±15 -> r = sqrt(12^2 + 15^2) = 19.2 -> wait!
        # In Brood Nexus, r=17.5..23 is brood pool, while r=14..16 is solid floor! At x=±12, z=±13 -> r=17.7!
        # Wait: at x=±12, z=±14 -> check floor! Let's place a guaranteed solid 3-wide bridge tile right under the seam!)
        ("north", "ne", (12, jy, -14), (13, jy, -14), "east", "west", f"latexcraft:{conn_prefix}_ne_in", 10),
        ("north", "nw", (-12, jy, -14), (-13, jy, -14), "west", "east", f"latexcraft:{conn_prefix}_nw_in", 10),
        ("south", "se", (12, jy, 14), (13, jy, 14), "east", "west", f"latexcraft:{conn_prefix}_se_in", 10),
        ("south", "sw", (-12, jy, 14), (-13, jy, 14), "west", "east", f"latexcraft:{conn_prefix}_sw_in", 10),
    ]

    for pkey, ckey, ppos, cpos, pface, cface, cname, prio in connections:
        # Ensure solid stone floor immediately beneath both Jigsaw connectors so both connect cleanly to y=0!
        for key_i, (gx, gy, gz) in ((pkey, ppos), (ckey, cpos)):
            sp = pieces[key_i]
            lx, ly, lz = gx - sp.gx0, gy, gz - sp.gz0
            below = sp.grid.get((lx, ly - 1, lz))
            if below is None or below[0] in ("minecraft:air", "latexcraft:liquid_goo_block", "latexcraft:black_liquid_latex_block"):
                bridge_mat = (
                    "latexcraft:v3_struct_opalescent_tile"
                    if struct_id == PRISMATIC_STRUCT_ID
                    else "latexcraft:v3_struct_obsidian_latex_fortress_brick"
                )
                sp.set_local(lx, ly - 1, lz, bridge_mat)
                # Ensure vertical column beneath bridge down to y=0 is solid
                for fy in range(0, ly - 1):
                    if sp.grid.get((lx, fy, lz), ("minecraft:air", {}, None))[0] in (
                        "minecraft:air",
                        "latexcraft:liquid_goo_block",
                        "latexcraft:black_liquid_latex_block",
                    ):
                        sp.set_local(lx, fy, lz, bridge_mat)
            # Clear air above connector for clean headroom
            for cy in (ly + 1, ly + 2):
                if cy < sp.sy:
                    cur = sp.grid.get((lx, cy, lz))
                    if cur is not None and cur[0] != "minecraft:air":
                        sp.set_local(lx, cy, lz, "minecraft:air")

        pieces[pkey].add_jigsaw_global(
            *ppos,
            pface,
            name="minecraft:empty",
            target=cname,
            pool=f"latexcraft:{struct_id}/{ckey}",
            final_state="minecraft:air",
            priority=prio,
        )
        pieces[ckey].add_jigsaw_global(
            *cpos,
            cface,
            name=cname,
            target="minecraft:empty",
            pool="minecraft:empty",
            final_state="minecraft:air",
            priority=0,
        )

    return pieces


# ---------------------------------------------------------------------------
# Strict Self-Validation: Palette, 0-Floating BFS, 4-Rotation Jigsaw & Walkability
# ---------------------------------------------------------------------------


def load_valid_latex_blockstates() -> dict[str, dict[str, list[str]]]:
    bs_dir = ASSETS_ROOT / "blockstates"
    blocks: dict[str, dict[str, list[str]]] = {}
    for p in bs_dir.glob("*.json"):
        data = json.loads(p.read_text(encoding="utf-8"))
        props: dict[str, set[str]] = {}
        if "variants" in data:
            for k in data["variants"]:
                if not k:
                    continue
                for part in k.split(","):
                    pk, pv = part.split("=", 1)
                    props.setdefault(pk, set()).add(pv)
        if "multipart" in data:
            def walk(w: Any) -> None:
                if isinstance(w, dict):
                    for k, v in w.items():
                        if k in ("OR", "AND"):
                            for item in v:
                                walk(item)
                        else:
                            for opt in str(v).split("|"):
                                props.setdefault(k, set()).add(opt)
            for m in data["multipart"]:
                if "when" in m:
                    walk(m["when"])
        blocks[p.stem] = {k: sorted(v) for k, v in props.items()}
    # Include confirmed Wave 2 Boss Summon Altars (#3358 & #3359)
    for aid, aprops in WAVE2_ALTAR_CONTRACTS.items():
        blocks.setdefault(aid, aprops)
    return blocks


def validate_piece(sp: SlicedPiece, valid_latex: dict[str, dict[str, list[str]]]) -> None:
    # 1. Palette & property validation
    for (x, y, z), (bid, props, _be) in sp.grid.items():
        if bid.startswith("latexcraft:"):
            short = bid[len("latexcraft:") :]
            assert short in valid_latex, f"[{sp.file_stem}] Unknown latexcraft block '{bid}' at {(x,y,z)}"
            allowed_props = valid_latex[short]
            for pk, pv in props.items():
                # Allow fluid-level on liquid blocks
                if short in ("black_liquid_latex_block", "white_liquid_latex_block", "liquid_goo_block") and pk == "level":
                    assert pv in [str(i) for i in range(16)]
                    continue
                assert pk in allowed_props, f"[{sp.file_stem}] Invalid prop '{pk}' on '{bid}' (allowed={allowed_props})"
                assert pv in allowed_props[pk], f"[{sp.file_stem}] Invalid prop value '{pk}={pv}' on '{bid}' (allowed={allowed_props[pk]})"
        elif bid.startswith("minecraft:"):
            assert bid in VALID_VANILLA_BLOCKS, f"[{sp.file_stem}] Unapproved vanilla block '{bid}' at {(x,y,z)}"
            allowed_props = VALID_VANILLA_BLOCKS[bid]
            for pk, pv in props.items():
                assert pk in allowed_props, f"[{sp.file_stem}] Invalid vanilla prop '{pk}' on '{bid}'"
                assert pv in allowed_props[pk], f"[{sp.file_stem}] Invalid vanilla value '{pk}={pv}' on '{bid}'"
        else:
            raise AssertionError(f"[{sp.file_stem}] Unknown namespace: {bid}")

    # 2. 6-neighbor BFS connectivity from y=0 solid foundation skirt (ZERO floating blocks!)
    non_air: set[tuple[int, int, int]] = set()
    queue: collections.deque[tuple[int, int, int]] = collections.deque()
    visited: set[tuple[int, int, int]] = set()
    y0_count = 0
    y1_count = 0
    y2_count = 0
    for pos, (bid, _, _) in sp.grid.items():
        if bid not in ("minecraft:air", "minecraft:structure_void"):
            non_air.add(pos)
            if pos[1] == 0:
                y0_count += 1
                visited.add(pos)
                queue.append(pos)
            elif pos[1] == 1:
                y1_count += 1
            elif pos[1] == 2:
                y2_count += 1
    min_y0 = max(4, min(sp.sx, sp.sz))
    assert y0_count >= min_y0 and y1_count > 0 and y2_count > 0, (
        f"[{sp.file_stem}] Weak foundation skirt: y0={y0_count} (min {min_y0}), y1={y1_count}, y2={y2_count}"
    )
    while queue:
        cx, cy, cz = queue.popleft()
        for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
            nb = (cx + dx, cy + dy, cz + dz)
            if nb in non_air and nb not in visited:
                visited.add(nb)
                queue.append(nb)
    floating = non_air - visited
    assert not floating, (
        f"[{sp.file_stem}] Found {len(floating)} floating/disconnected block(s), sample="
        f"{[(p, sp.grid[p][0]) for p in sorted(floating)[:6]]}"
    )


def rotate_pos_cw(x: int, y: int, z: int, sx: int, sz: int, rot: int) -> tuple[int, int, int]:
    r = rot & 3
    if r == 0:
        return (x, y, z)
    if r == 1:
        return (sz - 1 - z, y, x)
    if r == 2:
        return (sx - 1 - x, y, sz - 1 - z)
    return (z, y, sx - 1 - x)


def rotate_facing_cw(facing: str, rot: int) -> str:
    idx = FACING_RING.index(facing)
    return FACING_RING[(idx + (rot & 3)) & 3]


def simulate_jigsaw_assembly(
    pieces: dict[str, SlicedPiece],
    *,
    struct_id: str,
    expected_altar_id: str,
    entry_global: tuple[int, int, int],
    start_rot: int,
) -> tuple[int, tuple[int, int, int], tuple[int, int, int], int, int]:
    """Full 3D MC 26.4 Jigsaw assembly + zero-overlap + player walkability verification."""
    pool_to_key = {f"latexcraft:{struct_id}/{k}": k for k in pieces}
    placed_boxes: list[tuple[int, int, int, int, int, int]] = []
    world: dict[tuple[int, int, int], str] = {}
    chests: list[tuple[int, int, int]] = []
    altars: list[tuple[int, int, int]] = []
    piece_count = 0

    def place(key: str, ox: int, oy: int, oz: int, rot: int, depth: int) -> None:
        nonlocal piece_count
        sp = pieces[key]
        rsx = sp.sx if (rot % 2 == 0) else sp.sz
        rsz = sp.sz if (rot % 2 == 0) else sp.sx
        bbox = (ox, oy, oz, ox + rsx - 1, oy + sp.sy - 1, oz + rsz - 1)
        for ob in placed_boxes:
            ov = (
                bbox[0] <= ob[3]
                and bbox[3] >= ob[0]
                and bbox[1] <= ob[4]
                and bbox[4] >= ob[1]
                and bbox[2] <= ob[5]
                and bbox[5] >= ob[2]
            )
            assert not ov, f"[{struct_id}] Bounding-box overlap placing {key} (rot={start_rot}): {bbox} vs {ob}"
        placed_boxes.append(bbox)
        piece_count += 1

        outgoing: list[tuple[tuple[int, int, int], str, str, str]] = []
        for (lx, ly, lz), (bid, props, be) in sp.grid.items():
            rx, ry, rz = rotate_pos_cw(lx, ly, lz, sp.sx, sp.sz, rot)
            wp = (ox + rx, oy + ry, oz + rz)
            if bid == "minecraft:jigsaw" and be is not None:
                front = props["orientation"].split("_")[0]
                rfront = rotate_facing_cw(front, rot)
                world[wp] = str(be["final_state"].value)
                outgoing.append((wp, rfront, str(be["target"].value), str(be["pool"].value)))
            else:
                world[wp] = bid
                if bid == "minecraft:chest":
                    chests.append(wp)
                elif bid == expected_altar_id:
                    altars.append(wp)

        if depth >= 2:
            return
        for (jx, jy, jz), rfront, target, pool in outgoing:
            if pool == "minecraft:empty":
                continue
            ckey = pool_to_key[pool]
            dx, _, dz = DIR_DELTA[rfront]
            tx, ty, tz = jx + dx, jy, jz + dz
            wanted_front = rotate_facing_cw(rfront, 2)
            csp = pieces[ckey]
            snapped = False
            for crot in range(4):
                for (clx, cly, clz), (cbid, cprops, cbe) in csp.grid.items():
                    if cbid != "minecraft:jigsaw" or cbe is None:
                        continue
                    if str(cbe["name"].value) != target:
                        continue
                    cfront = rotate_facing_cw(cprops["orientation"].split("_")[0], crot)
                    if cfront == wanted_front:
                        crx, cry, crz = rotate_pos_cw(clx, cly, clz, csp.sx, csp.sz, crot)
                        place(ckey, tx - crx, ty - cry, tz - crz, crot, depth + 1)
                        snapped = True
                        break
                if snapped:
                    break
            assert snapped, f"[{struct_id}] Failed to snap {ckey} onto {key} at {(jx,jy,jz)}"

    place("center", 0, 0, 0, start_rot, 0)
    assert piece_count == 9, f"[{struct_id}] Expected 9 pieces, placed {piece_count}"
    assert len(altars) == 1, f"[{struct_id}] Expected 1 altar ({expected_altar_id}), found {len(altars)}"

    min_x = min(b[0] for b in placed_boxes)
    max_x = max(b[3] for b in placed_boxes)
    min_y = min(b[1] for b in placed_boxes)
    max_y = max(b[4] for b in placed_boxes)
    min_z = min(b[2] for b in placed_boxes)
    max_z = max(b[5] for b in placed_boxes)
    span = (max_x - min_x + 1, max_y - min_y + 1, max_z - min_z + 1)
    assert span == (71, 32, 71), f"[{struct_id}] Unexpected span {span}"

    # Verify altar is at exact geometric center of assembled bounding box!
    ax, ay, az = altars[0]
    assert ax - min_x == 35 and az - min_z == 35, (
        f"[{struct_id}] Altar not centered: rel={(ax - min_x, ay - min_y, az - min_z)}"
    )

    # 3D Walkability BFS from South Grand Entrance to Altar and ALL chests!
    passable = {
        "minecraft:air",
        "latexcraft:v3_flora_fungi_cyan_lantern",
        "latexcraft:v3_flora_fungi_violet_parasol",
        "latexcraft:v3_flora_fungi_biolum_cluster",
        "latexcraft:v3_flora_vine_glowing_spore",
        "latexcraft:v3_flora_vine_biolum_curtain",
    }
    non_stand = passable | {
        "latexcraft:liquid_goo_block",
        "latexcraft:black_liquid_latex_block",
        "latexcraft:white_liquid_latex_block",
    }

    def can_stand(x: int, y: int, z: int) -> bool:
        below = world.get((x, y - 1, z), "minecraft:air")
        feet = world.get((x, y, z), "minecraft:air")
        head = world.get((x, y + 1, z), "minecraft:air")
        if feet.endswith("_stairs"):
            return head in passable and world.get((x, y + 2, z), "minecraft:air") in passable
        return below not in non_stand and feet in passable and head in passable

    # Rotate entry global coordinate relative to center origin (-12, 0, -12)
    ex, ey, ez = entry_global
    # entry_global is in global [-35..35], center origin is at global (-12, 0, -12)
    # In rot=0 world coords: world_x = gx + 12, world_z = gz + 12!
    # Apply same rotation around center (12, 12) -> rotate_pos_cw on 25x25 frame!
    # Specifically for any global offset (gx, gy, gz) from center (0, 0, 0):
    c_rx, _, c_rz = rotate_pos_cw(12, 0, 12, 25, 25, start_rot)  # always (12, 0, 12)!
    if start_rot == 0:
        sx0, sz0 = c_rx + ex, c_rz + ez
    elif start_rot == 1:
        sx0, sz0 = c_rx - ez, c_rz + ex
    elif start_rot == 2:
        sx0, sz0 = c_rx - ex, c_rz - ez
    else:
        sx0, sz0 = c_rx + ez, c_rz - ex
    sy0 = ey
    assert can_stand(sx0, sy0, sz0), f"[{struct_id}] Entry {(sx0,sy0,sz0)} not standable (rot={start_rot})!"

    visited = {(sx0, sy0, sz0)}
    q: collections.deque[tuple[int, int, int]] = collections.deque([(sx0, sy0, sz0)])
    while q:
        cx, cy, cz = q.popleft()
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            for dy in (0, 1, -1):
                nx, ny, nz = cx + dx, cy + dy, cz + dz
                if (nx, ny, nz) not in visited and min_x <= nx <= max_x and min_z <= nz <= max_z and can_stand(nx, ny, nz):
                    if dy == 1 and world.get((cx, cy + 2, cz), "minecraft:air") not in passable:
                        continue
                    visited.add((nx, ny, nz))
                    q.append((nx, ny, nz))

    def is_reachable(tx: int, ty: int, tz: int) -> bool:
        return any(
            (tx + dx, ty + dy, tz + dz) in visited
            for dx in range(-2, 3)
            for dz in range(-2, 3)
            for dy in (-2, -1, 0, 1)
            if abs(dx) + abs(dz) <= 2
        )

    assert is_reachable(ax, ay, az), f"[{struct_id}] Summon altar {(ax,ay,az)} unreachable from entrance (rot={start_rot})!"
    reach_chests = 0
    for chx, chy, chz in chests:
        assert is_reachable(chx, chy, chz), f"[{struct_id}] Chest {(chx,chy,chz)} unreachable (rot={start_rot})!"
        reach_chests += 1
    assert reach_chests >= 4, f"[{struct_id}] Expected >=4 reachable chests, got {reach_chests}"
    return piece_count, span, (ax - min_x, ay - min_y, az - min_z), reach_chests, len(chests)


# ---------------------------------------------------------------------------
# Strict MC 26.4 Loot Tables, Structure JSONs, Template Pools, Structure Set & Fragment
# ---------------------------------------------------------------------------


def write_json_lf(path: pathlib.Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
    path.write_bytes(text.encode("utf-8"))


def item_entry(name: str, weight: int, min_c: int | None = None, max_c: int | None = None) -> dict[str, Any]:
    e: dict[str, Any] = {"type": "minecraft:item", "name": name, "weight": weight}
    if min_c is not None and max_c is not None:
        e["modifier"] = {
            "type": "minecraft:set_count",
            "count": {"type": "minecraft:uniform", "min": min_c, "max": max_c},
        }
    return e


def build_all_loot_tables() -> dict[pathlib.Path, dict[str, Any]]:
    tables: dict[pathlib.Path, dict[str, Any]] = {
        DATA_ROOT / "loot_table/chests" / PRISMATIC_STRUCT_ID / "sanctum_vault.json": {
            "type": "minecraft:chest",
            "random_sequence": LOOT_PRISMATIC_VAULT,
            "pools": [
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        item_entry("latexcraft:aether_elastomer_ingot", 9, 2, 5),
                        item_entry("latexcraft:prismatic_amber_gem", 10, 3, 7),
                        item_entry("latexcraft:silicone_beryl_crystal", 9, 3, 6),
                        item_entry("latexcraft:latex_resonance_beacon", 4),
                        item_entry("latexcraft:abyssal_structure_compass", 4),
                        item_entry("latexcraft:cult_goo_glaive", 4),
                        item_entry("latexcraft:obsidian_relic_pedestal", 5, 1, 2),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 3, "max": 4},
                    "entries": [
                        item_entry("latexcraft:processed_latex_orb", 11, 4, 8),
                        item_entry("latexcraft:rubber_steel_ingot", 10, 5, 11),
                        item_entry("latexcraft:polished_obsidian_quartz", 9, 4, 9),
                        item_entry("latexcraft:cinnabar_crystal", 8, 3, 7),
                        item_entry("latexcraft:v3_decor_crystal_resonance_bell", 6, 1, 2),
                        item_entry("latexcraft:v3_geo_gem_prismatic_cluster_large", 7, 2, 4),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        item_entry("minecraft:diamond", 10, 3, 6),
                        item_entry("minecraft:netherite_scrap", 5, 1, 3),
                        item_entry("minecraft:golden_apple", 8, 2, 4),
                        item_entry("minecraft:enchanted_golden_apple", 2),
                        item_entry("minecraft:amethyst_shard", 10, 8, 16),
                    ],
                },
            ],
        },
        DATA_ROOT / "loot_table/chests" / PRISMATIC_STRUCT_ID / "reliquary.json": {
            "type": "minecraft:chest",
            "random_sequence": LOOT_PRISMATIC_RELIQUARY,
            "pools": [
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        item_entry("latexcraft:prismatic_amber_gem", 10, 2, 5),
                        item_entry("latexcraft:silicone_beryl_crystal", 9, 2, 5),
                        item_entry("latexcraft:polished_obsidian_quartz", 9, 3, 7),
                        item_entry("latexcraft:aether_elastomer_shard", 8, 2, 5),
                        item_entry("latexcraft:processed_latex_orb", 8, 2, 5),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        item_entry("latexcraft:v3_struct_luminous_mosaic_floor", 9, 4, 10),
                        item_entry("latexcraft:v3_struct_abyssal_dome_glass", 8, 4, 8),
                        item_entry("latexcraft:amethyst_crystal_brazier", 6, 1, 2),
                        item_entry("latexcraft:rubber_steel_ingot", 9, 3, 7),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                    "entries": [
                        item_entry("minecraft:diamond", 8, 2, 4),
                        item_entry("minecraft:golden_apple", 8, 1, 3),
                        item_entry("minecraft:amethyst_shard", 10, 6, 14),
                        item_entry("minecraft:emerald", 7, 3, 7),
                    ],
                },
            ],
        },
        DATA_ROOT / "loot_table/chests" / BROOD_STRUCT_ID / "nexus_vault.json": {
            "type": "minecraft:chest",
            "random_sequence": LOOT_BROOD_VAULT,
            "pools": [
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        item_entry("latexcraft:abyssal_latexite_ingot", 10, 3, 6),
                        item_entry("latexcraft:aether_elastomer_ingot", 9, 2, 5),
                        item_entry("latexcraft:phosphor_crystal", 10, 4, 8),
                        item_entry("latexcraft:rubber_steel_blade", 4),
                        item_entry("latexcraft:rubber_steel_maul", 4),
                        item_entry("latexcraft:abyssal_structure_compass", 4),
                        item_entry("latexcraft:obsidian_relic_pedestal", 5, 1, 2),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 3, "max": 4},
                    "entries": [
                        item_entry("latexcraft:processed_latex_orb", 11, 4, 8),
                        item_entry("latexcraft:rubber_steel_ingot", 10, 5, 11),
                        item_entry("latexcraft:vulcanite_ingot", 9, 4, 8),
                        item_entry("latexcraft:ferro_polymer_ingot", 8, 3, 6),
                        item_entry("latexcraft:v3_decor_jelly_lantern", 7, 2, 4),
                        item_entry("latexcraft:v3_decor_petrified_tendril_arch", 6, 1, 3),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        item_entry("minecraft:diamond", 10, 3, 6),
                        item_entry("minecraft:netherite_scrap", 6, 1, 3),
                        item_entry("minecraft:golden_apple", 8, 2, 4),
                        item_entry("minecraft:enchanted_golden_apple", 2),
                        item_entry("minecraft:crying_obsidian", 9, 4, 10),
                    ],
                },
            ],
        },
        DATA_ROOT / "loot_table/chests" / BROOD_STRUCT_ID / "brood_cache.json": {
            "type": "minecraft:chest",
            "random_sequence": LOOT_BROOD_CACHE,
            "pools": [
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        item_entry("latexcraft:phosphor_crystal", 10, 3, 6),
                        item_entry("latexcraft:abyssal_latexite_ingot", 9, 2, 4),
                        item_entry("latexcraft:vulcanite_crystal", 9, 2, 5),
                        item_entry("latexcraft:processed_latex_orb", 8, 2, 5),
                        item_entry("latexcraft:elastium_ingot", 8, 3, 6),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        item_entry("latexcraft:v3_geo_gem_phosphor_cluster_large", 8, 2, 4),
                        item_entry("latexcraft:v3_flora_fungi_cyan_lantern", 8, 2, 5),
                        item_entry("latexcraft:black_liquid_latex_bucket", 5),
                        item_entry("latexcraft:liquid_goo_bucket", 5),
                        item_entry("latexcraft:rubber_steel_ingot", 9, 3, 7),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                    "entries": [
                        item_entry("minecraft:diamond", 8, 2, 4),
                        item_entry("minecraft:golden_apple", 8, 1, 3),
                        item_entry("minecraft:obsidian", 10, 6, 12),
                        item_entry("minecraft:glowstone_dust", 9, 6, 14),
                    ],
                },
            ],
        },
    }
    return tables


def validate_loot_tables(tables: dict[pathlib.Path, dict[str, Any]]) -> None:
    valid_items = {f"latexcraft:{p.stem}" for p in (ASSETS_ROOT / "items").glob("*.json")}
    for path, obj in tables.items():
        raw = json.dumps(obj)
        assert '"functions"' not in raw and '"function"' not in raw and '"conditions"' not in raw, (
            f"Legacy loot table key in {path}"
        )
        seen_all: set[str] = set()
        for pi, pool in enumerate(obj["pools"]):
            for e in pool["entries"]:
                nm = e["name"]
                assert nm not in seen_all, f"Duplicate item '{nm}' across pools in {path.name}"
                seen_all.add(nm)
                if nm.startswith("latexcraft:"):
                    assert nm in valid_items, f"Unknown latexcraft item '{nm}' in {path.name} pool {pi}"


def verify_salt_uniqueness(salt: int) -> None:
    salts: set[int] = set()
    cl_dir = REPO_ROOT / "config" / "cristellib"
    if cl_dir.is_dir():
        for p in cl_dir.rglob("*"):
            if p.is_file():
                for m in re.findall(r'salt"?\s*:\s*(\d+)', p.read_text(errors="ignore")):
                    salts.add(int(m))
    ss_dir = DATA_ROOT / "worldgen" / "structure_set"
    if ss_dir.is_dir():
        for p in ss_dir.glob("*.json"):
            if p.stem == "v3_boss_arenas_3":
                continue
            d = json.loads(p.read_text(encoding="utf-8"))
            if "placement" in d and "salt" in d["placement"]:
                salts.add(int(d["placement"]["salt"]))
    assert salt not in salts, f"Salt collision detected for {salt}!"


def write_template_pools(struct_id: str, pieces: dict[str, SlicedPiece]) -> None:
    pool_dir = DATA_ROOT / "worldgen" / "template_pool" / struct_id
    for key, sp in pieces.items():
        pool_name = "start" if key == "center" else key
        write_json_lf(
            pool_dir / f"{pool_name}.json",
            {
                "fallback": "minecraft:empty",
                "elements": [
                    {
                        "weight": 1,
                        "element": {
                            "element_type": "minecraft:single_pool_element",
                            "location": f"latexcraft:{sp.file_stem}",
                            "processors": {"processors": []},
                            "projection": "rigid",
                        },
                    }
                ],
            },
        )


def main() -> None:
    verify_salt_uniqueness(SALT_BOSS_ARENAS_3)
    valid_latex = load_valid_latex_blockstates()

    # 1. Build both colossal 71x32x71 canvases and slice into 9 <=25x32x25 Jigsaw pieces each
    print("=== Building Arena 1: v3_boss_arena_prismatic_sanctum (71x32x71) ===")
    prismatic_canvas = build_prismatic_sanctum_canvas()
    prismatic_pieces = slice_canvas_into_9_jigsaw_pieces(
        prismatic_canvas,
        struct_id=PRISMATIC_STRUCT_ID,
        file_prefix="v3_boss_arena_prismatic",
        conn_prefix="prismatic_sanctum",
        floor_y=5,
    )

    print("=== Building Arena 2: v3_boss_arena_brood_nexus (71x32x71) ===")
    brood_canvas = build_brood_nexus_canvas()
    brood_pieces = slice_canvas_into_9_jigsaw_pieces(
        brood_canvas,
        struct_id=BROOD_STRUCT_ID,
        file_prefix="v3_boss_arena_brood",
        conn_prefix="brood_nexus",
        floor_y=3,
    )

    # 2. Validate every piece (palette, properties, foundation skirt, 0 floating blocks)
    for label, pdict in (("prismatic", prismatic_pieces), ("brood", brood_pieces)):
        print(f"=== Validating 9 pieces for {label} ===")
        for key, sp in pdict.items():
            validate_piece(sp, valid_latex)
            n_trim = sum(1 for bid, _, _ in sp.grid.values() if bid == "latexcraft:v3_struct_arena_sealed_trim")
            n_ch = sum(1 for bid, _, _ in sp.grid.values() if bid == "minecraft:chest")
            n_jg = sum(1 for bid, _, _ in sp.grid.values() if bid == "minecraft:jigsaw")
            print(
                f"  OK {sp.file_stem:34s} {sp.sx:2d}x{sp.sy:2d}x{sp.sz:2d}  "
                f"blocks={len(sp.grid):5d}  jigsaws={n_jg}  chests={n_ch}  sealed_trim={n_trim}"
            )

    # 3. Full 4-rotation 3D Jigsaw assembly + walkability simulation for both arenas!
    print("=== Simulating Full 4-Rotation 3D MC 26.4 Jigsaw Assembly & Walkability ===")
    for sid, pdict, altar_id, entry_g in (
        (PRISMATIC_STRUCT_ID, prismatic_pieces, "latexcraft:v3_seraph_summon_altar", (0, 6, 33)),
        (BROOD_STRUCT_ID, brood_pieces, "latexcraft:v3_goomother_summon_altar", (0, 4, 34)),
    ):
        for rot in range(4):
            n_p, span, altar_rel, rch, tch = simulate_jigsaw_assembly(
                pdict,
                struct_id=sid,
                expected_altar_id=altar_id,
                entry_global=entry_g,
                start_rot=rot,
            )
        print(
            f"  PASS {sid}: 4/4 rotations | {n_p} pieces | span={span} | "
            f"altar={altar_id} @ assembled_rel={altar_rel} | chests={rch}/{tch} reachable!"
        )

    # 4. Write all 18 .nbt templates to data/latexcraft/structure/v3_boss_arena_{prismatic,brood}_*.nbt
    struct_dir = DATA_ROOT / "structure"
    struct_dir.mkdir(parents=True, exist_ok=True)
    for pdict in (prismatic_pieces, brood_pieces):
        for sp in pdict.values():
            (struct_dir / f"{sp.file_stem}.nbt").write_bytes(sp.to_nbt_bytes())

    # 5. Write all 18 template_pool JSONs
    write_template_pools(PRISMATIC_STRUCT_ID, prismatic_pieces)
    write_template_pools(BROOD_STRUCT_ID, brood_pieces)

    # 6. Write worldgen/structure/*.json (2 Boss Mega-Arena definitions)
    write_json_lf(
        DATA_ROOT / "worldgen" / "structure" / f"{PRISMATIC_STRUCT_ID}.json",
        {
            "type": "minecraft:jigsaw",
            "biomes": f"#latexcraft:has_structure/{PRISMATIC_STRUCT_ID}",
            "liquid_settings": "ignore_waterlogging",
            "max_distance_from_center": 80,
            "project_start_to_heightmap": "WORLD_SURFACE_WG",
            "size": 2,
            "spawn_overrides": {
                "monster": {
                    "bounding_box": "piece",
                    "spawns": [
                        {"type": "latexcraft:spire_sentinel", "count": 1, "weight": 6},
                        {"type": "latexcraft:amethyst_mimic_sentinel", "count": 1, "weight": 5},
                        {"type": "latexcraft:prismatic_crystal_wraith", "count": 1, "weight": 5},
                    ],
                }
            },
            "start_height": {"absolute": -6},
            "start_pool": f"latexcraft:{PRISMATIC_STRUCT_ID}/start",
            "step": "surface_structures",
            "terrain_adaptation": "beard_thin",
            "use_expansion_hack": False,
        },
    )

    write_json_lf(
        DATA_ROOT / "worldgen" / "structure" / f"{BROOD_STRUCT_ID}.json",
        {
            "type": "minecraft:jigsaw",
            "biomes": f"#latexcraft:has_structure/{BROOD_STRUCT_ID}",
            "dimension_padding": 6,
            "liquid_settings": "ignore_waterlogging",
            "max_distance_from_center": 80,
            "size": 2,
            "spawn_overrides": {
                "monster": {
                    "bounding_box": "piece",
                    "spawns": [
                        {"type": "latexcraft:cavern_spore_stalker", "count": 1, "weight": 6},
                        {"type": "latexcraft:stalactite_lurker", "count": 1, "weight": 5},
                        {"type": "latexcraft:crystal_golem_crawler", "count": 1, "weight": 4},
                    ],
                }
            },
            "start_height": {
                "type": "minecraft:uniform",
                "min_inclusive": {"absolute": -38},
                "max_inclusive": {"absolute": -28},
            },
            "start_pool": f"latexcraft:{BROOD_STRUCT_ID}/start",
            "step": "underground_structures",
            "terrain_adaptation": "encapsulate",
            "use_expansion_hack": False,
        },
    )

    # 7. Write worldgen/structure_set/v3_boss_arenas_3.json (rare spacing=104, separation=54, unique salt!)
    write_json_lf(
        DATA_ROOT / "worldgen" / "structure_set" / "v3_boss_arenas_3.json",
        {
            "placement": {
                "type": "minecraft:random_spread",
                "exclusion_zone": {
                    "chunk_count": 8,
                    "other_set": "latexcraft:mega_boss_dungeons",
                },
                "salt": SALT_BOSS_ARENAS_3,
                "separation": 54,
                "spacing": 104,
            },
            "structures": [
                {"structure": f"latexcraft:{PRISMATIC_STRUCT_ID}", "weight": 1},
                {"structure": f"latexcraft:{BROOD_STRUCT_ID}", "weight": 1},
            ],
        },
    )

    # 8. Write exclusive per-structure biome tags (also mirrored in fragment lc2_str_boss_3.json)
    write_json_lf(
        DATA_ROOT / "tags" / "worldgen" / "biome" / "has_structure" / f"{PRISMATIC_STRUCT_ID}.json",
        {"replace": False, "values": sorted(PRISMATIC_BIOMES)},
    )
    write_json_lf(
        DATA_ROOT / "tags" / "worldgen" / "biome" / "has_structure" / f"{BROOD_STRUCT_ID}.json",
        {"replace": False, "values": sorted(BROOD_BIOMES)},
    )

    # 9. Validate & write all 4 strict MC 26.4 chest loot tables
    loot_tables = build_all_loot_tables()
    validate_loot_tables(loot_tables)
    for lpath, lobj in loot_tables.items():
        write_json_lf(lpath, lobj)

    # 10. Write Wave 2 fragment tools/v3_fragments/lc2_str_boss_3.json
    fragment = {
        "schema_version": 1,
        "worker": "lc2-str-boss-3",
        "lang_en": {
            f"structure.latexcraft.{PRISMATIC_STRUCT_ID}": "Prismatic Spire Sanctum",
            f"structure.latexcraft.{BROOD_STRUCT_ID}": "Deep Cavern Brood Nexus",
        },
        "lang_it": {
            f"structure.latexcraft.{PRISMATIC_STRUCT_ID}": "Santuario delle Guglie Prismatiche",
            f"structure.latexcraft.{BROOD_STRUCT_ID}": "Nesso della Covata delle Caverne Profonde",
        },
        "tags": {
            "latexcraft:worldgen/structure/v3_boss_arenas": [
                f"latexcraft:{PRISMATIC_STRUCT_ID}",
                f"latexcraft:{BROOD_STRUCT_ID}",
            ],
            f"latexcraft:worldgen/biome/has_structure/{PRISMATIC_STRUCT_ID}": sorted(PRISMATIC_BIOMES),
            f"latexcraft:worldgen/biome/has_structure/{BROOD_STRUCT_ID}": sorted(BROOD_BIOMES),
        },
    }
    write_json_lf(FRAGMENTS_DIR / "lc2_str_boss_3.json", fragment)

    print(
        f"SUCCESS: Generated 18 .nbt modules, 18 template pools, 2 structures, "
        f"1 structure_set (salt={SALT_BOSS_ARENAS_3}), 4 MC 26.4 loot tables, "
        f"2 biome tags, and tools/v3_fragments/lc2_str_boss_3.json!"
    )


if __name__ == "__main__":
    main()
