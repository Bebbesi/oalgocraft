#!/usr/bin/env python3
"""
Deterministic MC 26.4 multi-piece Jigsaw Mega-Dungeon generator for LatexCraft Track F:
  Structure ID: latexcraft:mega_abyssal_labyrinth_vault

Builds an immense subterranean ancient obsidian labyrinth & treasury vault (Y=12..38,
assembled footprint 69x22x69 across 17 connected underground chambers drawn from 10
distinct sculpted <=32x32x32 Jigsaw .nbt pieces):

  Depth 0 (start):
    1. vault_central_treasury         (21x22x21)  Monumental domed rotunda, sunken goo moat,
                                                  mezzanine catwalk gallery, twin stairs, 6 chests, 2 spawners
  Depth 1 (corridors, 4 radiating arms, chiral-left intersecting branch):
    2. corridor_goo_trap_gauntlet     (11x14x11)  Snare & pressure-mine trap floor, catwalk ledges, guard alcove
    3. corridor_lever_lock_puzzle     (11x14x11)  Twin security bulkhead, lever-lamp puzzle array, specimen vault
    4. corridor_bouncer_chasm         (11x14x11)  Sunken liquid-goo canal, rubber-bumper & catwalk crossing
  Depth 2 straight (chambers, 4 grand outer wings):
    5. shrine_amethyst_crystal_sanctum(13x18x15)  Vaulted amethyst & rose-crystal cathedral shrine, glowing flora
    6. shrine_crimson_amber_reliquary (13x18x15)  Amber monolith over white-latex lotus reflecting pool
    7. chamber_obsidian_puzzle_vault  (13x18x15)  Two-tier cipher vault, lever gate, mezzanine gallery, portal frame
  Depth 2 chiral-left (side_rooms, 4 intersecting quadrant chambers):
    8. side_trap_crypt_alcove         ( 9x13x 9)  Trapped obsidian crypt & guard monitor nook
    9. side_crystal_meditation_niche  ( 9x13x 9)  Carved bioluminescent crystal grotto & geothermal vents
  Depth 3 & universal fallback (caps, 4 secret reliquary niches):
   10. cap_sealed_obsidian_reliquary  ( 7x11x 9)  Carved obsidian-amethyst vaulted reliquary alcove

Also generates:
  - data/latexcraft/worldgen/structure/mega_abyssal_labyrinth_vault.json
  - data/latexcraft/worldgen/template_pool/mega_abyssal_labyrinth_vault/{start,corridors,chambers,side_rooms,caps}.json
  - data/latexcraft/tags/worldgen/biome/has_structure/mega_abyssal_labyrinth_vault.json (all 10 latex_dimension biomes)
  - data/latexcraft/loot_table/chests/mega_abyssal_labyrinth_vault/{treasury,shrine,reliquary}.json (MC 26.4 native)

Engineering guarantees verified automatically before exiting:
  - Native MC 26.4 Option A (#1104): DataVersion = 5136 with strictly lowercase ("id"/"properties")
    palette keys and ZERO legacy ("Name"/"Properties") keys for 0-DFU native MC 26.4 decoding.
  - Deterministic gzip (mtime=0) and pure UTF-8 LF JSON (0 BOM, 0 CRLF).
  - ZERO latex_tank_medium, ZERO axis on plain vulcanized_basalt, ZERO minecraft:chain, ZERO boss seeds.
  - 0 floating/disconnected blocks (6-neighbor BFS from y=0 solid foundation skirt) on all 10 pieces.
  - Full 4-rotation invariance & full 3D MC 26.4 Jigsaw assembly simulation proving 17/17 rooms connect
    with 0 bounding-box overlaps, 100% portal alignment, 69x22x69 span, and 100% chest walkability.
"""

from __future__ import annotations

import collections
import gzip
import io
import json
import pathlib
import struct
from typing import Any

DATA_VERSION = 5136  # Minecraft 26.4 world_version
STRUCT_ID = "mega_abyssal_labyrinth_vault"
PORTAL_CONNECTOR = "latexcraft:labyrinth_portal"

MOD_ROOT = pathlib.Path(__file__).resolve().parents[1]
RES_ROOT = MOD_ROOT / "src" / "main" / "resources"
DATA_ROOT = RES_ROOT / "data" / "latexcraft"
ASSETS_ROOT = RES_ROOT / "assets" / "latexcraft"

TEN_DIMENSION_BIOMES = [
    "latexcraft:velvet_rubber_forest",
    "latexcraft:metallic_canopy_glades",
    "latexcraft:latex_basin",
    "latexcraft:crimson_resin_grottos",
    "latexcraft:rubber_wastes",
    "latexcraft:containment_citadel_grounds",
    "latexcraft:bioluminescent_abyss_canyon",
    "latexcraft:obsidian_spire_highlands",
    "latexcraft:amethyst_crystal_savanna",
    "latexcraft:pearlescent_latex_marsh",
    "latexcraft:bioluminescent_geode_caverns",
    "latexcraft:obsidian_magma_abyss",
]

# ---------------------------------------------------------------------------
# Deterministic Big-Endian Binary NBT Encoder/Decoder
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

    def __init__(self, tag_type: int, value: Any):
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
# Block Sets & Direction Math
# ---------------------------------------------------------------------------

BAR_BLOCKS = {
    "latexcraft:steel_prison_bars",
    "latexcraft:rubber_prison_bars",
    "latexcraft:latex_prison_bars",
    "latexcraft:industrial_steel_railing",
    "latexcraft:reinforced_latex_glass_pane",
    "minecraft:iron_bars",
}

WALL_BLOCKS = {
    "latexcraft:vulcanized_basalt_wall",
}

FLUID_BLOCKS = {
    "latexcraft:black_liquid_latex_block",
    "latexcraft:white_liquid_latex_block",
    "latexcraft:liquid_goo_block",
}

VALID_PLANTING_SOILS = {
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
}

EXOTIC_PLANTS = {
    "latexcraft:velvet_rubber_blossom",
    "latexcraft:chrome_orchid",
    "latexcraft:luminous_goo_bell",
    "latexcraft:rubber_clover_carpet",
    "latexcraft:metallic_bramble",
    "latexcraft:crimson_spore_cap",
    "latexcraft:latex_pitcher_plant",
}

GROUND_PROPS = {
    "latexcraft:rose_crystal_spire",
    "latexcraft:obsidian_latex_crystal",
    "latexcraft:crimson_crystal_cluster",
    "latexcraft:chrome_mineral_cluster",
    "latexcraft:glossy_pebble_cluster",
    "latexcraft:rubber_boulder",
}

NON_CONNECTING_BLOCKS = (
    {
        "minecraft:air",
        "minecraft:structure_void",
        "minecraft:jigsaw",
        "minecraft:chest",
        "minecraft:spawner",
        "minecraft:iron_chain",
        "minecraft:soul_lantern",
        "minecraft:lever",
        "latexcraft:cell_light_strip",
        "latexcraft:industrial_catwalk",
        "latexcraft:drain_grate",
        "latexcraft:rubber_steel_grate",
        "latexcraft:reinforced_prison_door",
        "latexcraft:padded_cell_door",
        "latexcraft:st_andrews_cross",
        "latexcraft:latex_tank_small",
        "latexcraft:latex_goo_trap",
        "latexcraft:pressure_goo_mine",
        "latexcraft:rubber_cage",
        "latexcraft:rubber_stake",
        "latexcraft:tether_post",
        "latexcraft:containment_monitor_terminal",
        "latexcraft:latex_specimen_jar",
        "latexcraft:latex_valve_wheel",
        "latexcraft:pressurized_latex_pipe",
        "latexcraft:rose_neon_tube",
        "latexcraft:cyan_neon_tube",
        "latexcraft:violet_neon_tube",
        "latexcraft:dripping_latex_stalactite",
        "latexcraft:hanging_goo_tendril",
        "latexcraft:bioluminescent_shelf_fungus",
        "latexcraft:spiral_latex_vine",
        "latexcraft:resin_lotus",
    }
    | FLUID_BLOCKS
    | EXOTIC_PLANTS
    | GROUND_PROPS
)

NON_PASSABLE_THIN = {
    "latexcraft:steel_prison_bars",
    "latexcraft:rubber_prison_bars",
    "latexcraft:latex_prison_bars",
    "latexcraft:industrial_steel_railing",
    "latexcraft:reinforced_latex_glass_pane",
    "latexcraft:vulcanized_basalt_wall",
    "minecraft:iron_bars",
}

DIR_DELTA = {
    "north": (0, 0, -1),
    "south": (0, 0, 1),
    "east": (1, 0, 0),
    "west": (-1, 0, 0),
    "up": (0, 1, 0),
    "down": (0, -1, 0),
}

OPPOSITE_DIR = {
    "north": "south",
    "south": "north",
    "east": "west",
    "west": "east",
    "up": "down",
    "down": "up",
}

CW_ROTATE_DIR = {"north": "east", "east": "south", "south": "west", "west": "north"}

PILLAR_BLOCKS = {
    "latexcraft:industrial_steel_pillar",
    "latexcraft:vulcanized_basalt_pillar",
    "latexcraft:chrome_latex_log",
    "latexcraft:crimson_resin_log",
    "latexcraft:latex_tree_log",
    "latexcraft:pressurized_latex_pipe",
    "latexcraft:rose_neon_tube",
    "latexcraft:cyan_neon_tube",
    "latexcraft:violet_neon_tube",
}

LOOT_TREASURY = f"latexcraft:chests/{STRUCT_ID}/treasury"
LOOT_SHRINE = f"latexcraft:chests/{STRUCT_ID}/shrine"
LOOT_RELIQUARY = f"latexcraft:chests/{STRUCT_ID}/reliquary"


# ---------------------------------------------------------------------------
# Voxel Piece Builder with Standardized Portal Carver & Strict Validator
# ---------------------------------------------------------------------------


class PieceBuilder:
    def __init__(self, name: str, sx: int, sy: int, sz: int):
        assert 1 <= sx <= 32 and 1 <= sy <= 32 and 1 <= sz <= 32, (
            f"[{name}] Piece dimensions ({sx}x{sy}x{sz}) exceed safe <=32x32x32 limit!"
        )
        self.name = name
        self.sx = sx
        self.sy = sy
        self.sz = sz
        self.grid: dict[tuple[int, int, int], tuple[str, dict[str, str], dict[str, NbtTag] | None]] = {}

    def in_bounds(self, x: int, y: int, z: int) -> bool:
        return 0 <= x < self.sx and 0 <= y < self.sy and 0 <= z < self.sz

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
            raise IndexError(f"[{self.name}] Out of bounds ({x},{y},{z}) in ({self.sx},{self.sy},{self.sz})")
        if block_id == "latexcraft:vulcanized_basalt" and props and "axis" in props:
            raise ValueError(f"[{self.name}] NEVER put 'axis' on plain vulcanized_basalt!")
        if block_id in ("latexcraft:latex_tank_medium", "latexcraft:latex_tank_large", "latexcraft:latex_tank_giant"):
            raise ValueError(f"[{self.name}] NEVER put multi-column tank '{block_id}' inside .nbt!")
        self.grid[(x, y, z)] = (block_id, dict(props) if props else {}, be_nbt)

    def get_id(self, x: int, y: int, z: int) -> str:
        e = self.grid.get((x, y, z))
        return e[0] if e else "minecraft:air"

    def clear(self, x: int, y: int, z: int) -> None:
        self.set(x, y, z, "minecraft:air")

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

    def fill_air(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> None:
        self.fill(x0, y0, z0, x1, y1, z1, "minecraft:air")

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
        fill_interior_air: bool = True,
    ) -> None:
        for y in range(y0, y1 + 1):
            for z in range(z0, z1 + 1):
                for x in range(x0, x1 + 1):
                    on_x = x == x0 or x == x1
                    on_z = z == z0 or z == z1
                    if y == y0 and floor is not None:
                        self.set(x, y, z, floor)
                    elif y == y1 and ceiling is not None:
                        self.set(x, y, z, ceiling)
                    elif on_x or on_z:
                        self.set(x, y, z, wall)
                    elif fill_interior_air:
                        self.set(x, y, z, "minecraft:air")

    def pillar(self, x: int, y0: int, y1: int, z: int, block_id: str = "latexcraft:vulcanized_basalt_pillar") -> None:
        props = {"axis": "y"} if block_id in PILLAR_BLOCKS else None
        for y in range(min(y0, y1), max(y0, y1) + 1):
            self.set(x, y, z, block_id, props)

    def beam_x(self, x0: int, x1: int, y: int, z: int, block_id: str = "latexcraft:vulcanized_basalt_pillar") -> None:
        props = {"axis": "x"} if block_id in PILLAR_BLOCKS else None
        for x in range(min(x0, x1), max(x0, x1) + 1):
            self.set(x, y, z, block_id, props)

    def beam_z(self, x: int, y: int, z0: int, z1: int, block_id: str = "latexcraft:vulcanized_basalt_pillar") -> None:
        props = {"axis": "z"} if block_id in PILLAR_BLOCKS else None
        for z in range(min(z0, z1), max(z0, z1) + 1):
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
        self.set(x, y, z, block_id, {"facing": facing, "half": half, "shape": shape, "waterlogged": "false"})

    def slab(self, x: int, y: int, z: int, block_id: str, slab_type: str = "bottom") -> None:
        self.set(x, y, z, block_id, {"type": slab_type, "waterlogged": "false"})

    def light(self, x: int, y: int, z: int, facing: str) -> None:
        self.set(x, y, z, "latexcraft:cell_light_strip", {"facing": facing, "waterlogged": "false"})

    def shelf_fungus(self, x: int, y: int, z: int, facing: str) -> None:
        self.set(x, y, z, "latexcraft:bioluminescent_shelf_fungus", {"facing": facing})

    def stalactite(self, x: int, y_top: int, z: int, length: int = 2) -> None:
        for i in range(length):
            self.set(x, y_top - i, z, "latexcraft:dripping_latex_stalactite", {"hanging": "true"})

    def stalagmite(self, x: int, y_bot: int, z: int, length: int = 2) -> None:
        for i in range(length):
            self.set(x, y_bot + i, z, "latexcraft:dripping_latex_stalactite", {"hanging": "false"})

    def tendril(self, x: int, y_top: int, z: int, length: int = 2) -> None:
        for i in range(length):
            tip = "true" if i == length - 1 else "false"
            self.set(x, y_top - i, z, "latexcraft:hanging_goo_tendril", {"tip": tip})

    def chandelier(self, x: int, y_ceil: int, z: int, chain_len: int = 2) -> None:
        for i in range(1, chain_len + 1):
            self.set(x, y_ceil - i, z, "minecraft:iron_chain", {"axis": "y", "waterlogged": "false"})
        self.set(x, y_ceil - chain_len - 1, z, "minecraft:soul_lantern", {"hanging": "true", "waterlogged": "false"})

    def door(self, x: int, y: int, z: int, facing: str, hinge: str = "left", door_id: str = "latexcraft:reinforced_prison_door") -> None:
        common = {"facing": facing, "hinge": hinge, "open": "false", "powered": "false"}
        self.set(x, y, z, door_id, {**common, "half": "lower"})
        self.set(x, y + 1, z, door_id, {**common, "half": "upper"})

    def lever(self, x: int, y: int, z: int, facing: str) -> None:
        self.set(x, y, z, "minecraft:lever", {"face": "wall", "facing": facing, "powered": "false"})

    def cross(self, x: int, y: int, z: int, facing: str, pose: str = "x_spread") -> None:
        self.set(x, y, z, "latexcraft:st_andrews_cross", {"facing": facing, "half": "lower", "occupied": "false", "pose": pose})
        self.set(x, y + 1, z, "latexcraft:st_andrews_cross", {"facing": facing, "half": "upper", "occupied": "false", "pose": pose})

    def small_tank(self, x: int, y: int, z: int, facing: str, liquid: str, fill_mb: int = 12000) -> None:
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

    def chest(self, x: int, y: int, z: int, facing: str, loot_table: str) -> None:
        be = {"id": nbt_str("minecraft:chest"), "LootTable": nbt_str(loot_table)}
        self.set(x, y, z, "minecraft:chest", {"facing": facing, "type": "single", "waterlogged": "false"}, be)

    def spawner(self, x: int, y: int, z: int, entity_id: str, spawn_count: int = 1, max_nearby: int = 3) -> None:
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
        final_state: str = "minecraft:air",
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

    def carve_portal(
        self,
        edge: str,
        mid: int,
        *,
        incoming: bool,
        pool: str = "minecraft:empty",
        priority: int = 0,
    ) -> None:
        """
        Carves the standardized 7-wide x 7-tall vaulted obsidian portal on edge ('north'|'south'|'east'|'west')
        centered at lateral coordinate `mid`, with walking floor at y=1 (air starts y=2..5) and Jigsaw at y=2.
        """
        def pt(lat: int, y: int) -> tuple[int, int, int]:
            if edge == "west":
                return (0, y, mid + lat)
            if edge == "east":
                return (self.sx - 1, y, mid + lat)
            if edge == "north":
                return (mid + lat, y, 0)
            if edge == "south":
                return (mid + lat, y, self.sz - 1)
            raise ValueError(edge)

        # Lateral inward-facing stair directions for d=-2 and d=+2 corbels
        if edge in ("west", "east"):
            corbel_neg, corbel_pos = "north", "south"
        else:
            corbel_neg, corbel_pos = "west", "east"

        # Floor & foundation threshold (y=0..1)
        for lat in range(-3, 4):
            self.set(*pt(lat, 0), "latexcraft:vulcanized_basalt_bricks")
            if abs(lat) <= 1:
                self.set(*pt(lat, 1), "latexcraft:citadel_slate_tiles")
            elif abs(lat) == 2:
                self.set(*pt(lat, 1), "latexcraft:polished_vulcanized_basalt")
            else:
                self.set(*pt(lat, 1), "latexcraft:latex_trim_molding")

        # Flanking jamb columns at lat = -3, +3 (y=2..7)
        for lat in (-3, 3):
            for y in range(2, 6):
                self.set(*pt(lat, y), "latexcraft:vulcanized_basalt_pillar", {"axis": "y"})
            self.set(*pt(lat, 6), "latexcraft:chiseled_vulcanized_basalt")
            self.set(*pt(lat, 7), "latexcraft:chiseled_vulcanized_basalt")

        # Open 5-wide shoulder / 3-wide crown archway (y=2..6)
        for lat in (-2, -1, 0, 1, 2):
            for y in range(2, 5):
                self.clear(*pt(lat, y))
        for lat in (-1, 0, 1):
            self.clear(*pt(lat, 5))
            self.slab(*pt(lat, 6), "latexcraft:vulcanized_basalt_slab", "top")
            self.set(*pt(lat, 7), "latexcraft:amethyst_latex_geode_core" if lat == 0 else "latexcraft:chiseled_vulcanized_basalt")

        # Corbels at lat = -2, +2, y = 5..7
        self.stair(*pt(-2, 5), "latexcraft:vulcanized_basalt_stairs", corbel_neg, half="top")
        self.stair(*pt(2, 5), "latexcraft:vulcanized_basalt_stairs", corbel_pos, half="top")
        for lat in (-2, 2):
            self.set(*pt(lat, 6), "latexcraft:polished_vulcanized_basalt")
            self.set(*pt(lat, 7), "latexcraft:chiseled_vulcanized_basalt")

        # Jigsaw connector block at (edge, y=2, mid) facing outward
        jx, jy, jz = pt(0, 2)
        if incoming:
            self.jigsaw(
                jx, jy, jz, edge,
                name=PORTAL_CONNECTOR,
                target="minecraft:empty",
                pool="minecraft:empty",
                final_state="minecraft:air",
            )
        else:
            self.jigsaw(
                jx, jy, jz, edge,
                name="minecraft:empty",
                target=PORTAL_CONNECTOR,
                pool=pool,
                final_state="minecraft:air",
                selection_priority=priority,
                placement_priority=priority,
            )

    def _connects_bar(self, x: int, y: int, z: int) -> bool:
        if not self.in_bounds(x, y, z):
            return False
        bid = self.get_id(x, y, z)
        if bid in BAR_BLOCKS or bid in WALL_BLOCKS:
            return True
        if bid in NON_CONNECTING_BLOCKS:
            return False
        if bid.endswith("_stairs") or bid.endswith("_slab"):
            return False
        return True

    def solve_connections(self) -> None:
        updates = []
        for (x, y, z), (bid, props, be) in self.grid.items():
            if bid in BAR_BLOCKS:
                new_props = {
                    "north": "true" if self._connects_bar(x, y, z - 1) else "false",
                    "south": "true" if self._connects_bar(x, y, z + 1) else "false",
                    "east": "true" if self._connects_bar(x + 1, y, z) else "false",
                    "west": "true" if self._connects_bar(x - 1, y, z) else "false",
                    "waterlogged": props.get("waterlogged", "false"),
                }
                updates.append(((x, y, z), bid, new_props, be))
            elif bid in WALL_BLOCKS:
                n = self._connects_bar(x, y, z - 1)
                s = self._connects_bar(x, y, z + 1)
                e = self._connects_bar(x + 1, y, z)
                w = self._connects_bar(x - 1, y, z)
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
        for pos, bid, new_props, be in updates:
            self.grid[pos] = (bid, new_props, be)

    def _is_sturdy_support(self, x: int, y: int, z: int) -> bool:
        if not self.in_bounds(x, y, z):
            return False
        bid = self.get_id(x, y, z)
        if bid in NON_CONNECTING_BLOCKS or bid in BAR_BLOCKS or bid in WALL_BLOCKS:
            return False
        if bid.endswith("_stairs") or bid.endswith("_slab"):
            return False
        return True

    def validate_piece(self, valid_latex_blocks: dict[str, dict[str, list[str]]]) -> None:
        self.solve_connections()

        # 1. Palette & property validation + per-block survival checks
        for (x, y, z), (bid, props, be) in self.grid.items():
            assert bid not in ("latexcraft:latex_tree_seeds", "latexcraft:latex_tree_sapling", "latexcraft:latex_tree_fruit_block"), (
                f"[{self.name}] Forbidden boss-exclusive tree block {bid}"
            )
            assert bid != "minecraft:chain", f"[{self.name}] Legacy minecraft:chain (use minecraft:iron_chain)"
            if bid.startswith("latexcraft:"):
                short = bid.split(":", 1)[1]
                assert short in valid_latex_blocks, f"[{self.name}] Unknown latexcraft block '{bid}'"
                bs_props = valid_latex_blocks[short]
                for pk, pv in props.items():
                    if pk == "waterlogged":
                        assert pv in ("true", "false")
                    elif pk == "powered" and bid in ("latexcraft:reinforced_prison_door", "latexcraft:padded_cell_door"):
                        assert pv in ("true", "false")
                    elif bid == "latexcraft:latex_tank_small" and pk in ("facing", "liquid", "part", "controller"):
                        continue
                    elif bid in FLUID_BLOCKS and pk == "level":
                        assert pv == "0"
                    elif bid == "latexcraft:industrial_steel_railing" and pk in ("north", "south", "east", "west"):
                        assert pv in ("true", "false")
                    elif bid == "latexcraft:vulcanized_basalt_wall" and pk in ("north", "south", "east", "west", "up"):
                        continue
                    else:
                        assert pk in bs_props, f"[{self.name}] Invalid prop '{pk}' on {bid} (valid={list(bs_props)})"
                        assert pv in bs_props[pk], f"[{self.name}] Invalid val '{pv}' for {bid}.{pk} (valid={bs_props[pk]})"

            if bid == "latexcraft:cell_light_strip":
                dx, dy, dz = DIR_DELTA[OPPOSITE_DIR[props["facing"]]]
                assert self._is_sturdy_support(x + dx, y + dy, z + dz), (
                    f"[{self.name}] Weak/floating cell_light_strip at ({x},{y},{z}) facing={props['facing']}"
                )
            elif bid == "latexcraft:bioluminescent_shelf_fungus":
                dx, dy, dz = DIR_DELTA[OPPOSITE_DIR[props["facing"]]]
                assert self._is_sturdy_support(x + dx, y + dy, z + dz), (
                    f"[{self.name}] Floating shelf fungus at ({x},{y},{z}) facing={props['facing']}"
                )
            elif bid == "minecraft:lever" and props.get("face") == "wall":
                dx, dy, dz = DIR_DELTA[OPPOSITE_DIR[props["facing"]]]
                assert self._is_sturdy_support(x + dx, y + dy, z + dz), (
                    f"[{self.name}] Floating wall lever at ({x},{y},{z}) facing={props['facing']}"
                )
            elif bid == "latexcraft:dripping_latex_stalactite":
                if props.get("hanging") == "true":
                    above = self.get_id(x, y + 1, z)
                    assert above == bid or self._is_sturdy_support(x, y + 1, z), (
                        f"[{self.name}] Floating hanging stalactite at ({x},{y},{z}) above={above}"
                    )
                else:
                    below = self.get_id(x, y - 1, z)
                    assert below == bid or self._is_sturdy_support(x, y - 1, z), (
                        f"[{self.name}] Floating standing stalagmite at ({x},{y},{z}) below={below}"
                    )
            elif bid == "latexcraft:hanging_goo_tendril":
                above = self.get_id(x, y + 1, z)
                assert above == bid or self._is_sturdy_support(x, y + 1, z), (
                    f"[{self.name}] Floating tendril at ({x},{y},{z}) above={above}"
                )
                below = self.get_id(x, y - 1, z)
                expected_tip = "false" if below == bid else "true"
                assert props.get("tip") == expected_tip, f"[{self.name}] Bad tendril tip at ({x},{y},{z})"
            elif bid in ("latexcraft:latex_goo_trap", "latexcraft:pressure_goo_mine"):
                assert self._is_sturdy_support(x, y - 1, z), (
                    f"[{self.name}] Trap {bid} at ({x},{y},{z}) lacks sturdy floor below ({self.get_id(x, y-1, z)})"
                )
            elif bid in EXOTIC_PLANTS:
                below = self.get_id(x, y - 1, z)
                assert below in VALID_PLANTING_SOILS, (
                    f"[{self.name}] Exotic plant {bid} at ({x},{y},{z}) on non-soil '{below}'"
                )
            elif bid in GROUND_PROPS:
                assert self._is_sturdy_support(x, y - 1, z), (
                    f"[{self.name}] Ground prop {bid} at ({x},{y},{z}) lacks sturdy support"
                )
            elif bid == "latexcraft:resin_lotus":
                below = self.get_id(x, y - 1, z)
                assert below in FLUID_BLOCKS, f"[{self.name}] resin_lotus at ({x},{y},{z}) must sit on liquid (found {below})"
            elif bid == "minecraft:iron_chain" and props.get("axis") == "y":
                assert self.get_id(x, y + 1, z) != "minecraft:air", f"[{self.name}] Floating chain at ({x},{y},{z})"
            elif bid == "minecraft:soul_lantern" and props.get("hanging") == "true":
                assert self.get_id(x, y + 1, z) != "minecraft:air", f"[{self.name}] Floating soul_lantern at ({x},{y},{z})"
            elif bid == "minecraft:chest":
                above = self.get_id(x, y + 1, z)
                assert above in ("minecraft:air", "latexcraft:containment_glass", "latexcraft:industrial_catwalk", "latexcraft:cell_light_strip"), (
                    f"[{self.name}] Chest blocked from above at ({x},{y},{z}) by {above}"
                )
                assert self._is_sturdy_support(x, y - 1, z), f"[{self.name}] Chest at ({x},{y},{z}) unsupported"
                assert be and "LootTable" in be
            elif bid == "latexcraft:reinforced_prison_door":
                if props["half"] == "lower":
                    up = self.grid.get((x, y + 1, z))
                    assert up and up[0] == bid and up[1]["half"] == "upper"
                    assert self._is_sturdy_support(x, y - 1, z), (
                        f"[{self.name}] Door at ({x},{y},{z}) lacks sturdy full-cube floor"
                    )
                    assert self._is_sturdy_support(x, y + 2, z), (
                        f"[{self.name}] Door at ({x},{y},{z}) lacks sturdy full-cube lintel"
                    )
                    facing = props["facing"]
                    perp = ((1, 0, 0), (-1, 0, 0)) if facing in ("north", "south") else ((0, 0, 1), (0, 0, -1))
                    for dx, _, dz in perp:
                        for dy in (0, 1):
                            nb = self.grid.get((x + dx, y + dy, z + dz))
                            if nb and nb[0] == bid:
                                continue
                            assert self._is_sturdy_support(x + dx, y + dy, z + dz), (
                                f"[{self.name}] Door at ({x},{y},{z}) has non-solid jamb at ({x+dx},{y+dy},{z+dz}): {self.get_id(x+dx, y+dy, z+dz)}"
                            )
                else:
                    dn = self.grid.get((x, y - 1, z))
                    assert dn and dn[0] == bid and dn[1]["half"] == "lower"
            elif bid in BAR_BLOCKS:
                below = self.get_id(x, y - 1, z)
                assert below == bid or self._is_sturdy_support(x, y - 1, z), (
                    f"[{self.name}] Bar/railing '{bid}' at ({x},{y},{z}) rests on non-full block '{below}'"
                )
            elif bid in (
                "latexcraft:rubber_cage",
                "latexcraft:rubber_stake",
                "latexcraft:tether_post",
                "latexcraft:containment_monitor_terminal",
                "latexcraft:latex_specimen_jar",
                "minecraft:spawner",
            ):
                assert self._is_sturdy_support(x, y - 1, z), (
                    f"[{self.name}] Prop '{bid}' at ({x},{y},{z}) lacks sturdy full-cube support ({self.get_id(x, y-1, z)})"
                )
            elif bid == "latexcraft:st_andrews_cross":
                if props["half"] == "lower":
                    up = self.grid.get((x, y + 1, z))
                    assert up and up[0] == bid and up[1]["half"] == "upper"
                    assert self._is_sturdy_support(x, y - 1, z)
                else:
                    dn = self.grid.get((x, y - 1, z))
                    assert dn and dn[0] == bid and dn[1]["half"] == "lower"
            elif bid == "latexcraft:latex_tank_small":
                if props["part"] == "bottom":
                    up = self.grid.get((x, y + 1, z))
                    assert up and up[0] == bid and up[1]["part"] == "top"
                    assert self._is_sturdy_support(x, y - 1, z)
                else:
                    dn = self.grid.get((x, y - 1, z))
                    assert dn and dn[0] == bid and dn[1]["part"] == "bottom"
            elif bid.endswith("_stairs") and props.get("half") == "bottom":
                for dy in (1, 2):
                    if y + dy < self.sy:
                        above = self.get_id(x, y + dy, z)
                        assert above in ("minecraft:air", "latexcraft:cell_light_strip", "latexcraft:hanging_goo_tendril"), (
                            f"[{self.name}] Stair headroom blocked at ({x},{y},{z}) y+{dy} by {above}"
                        )

        # 2. 6-neighbor BFS from y=0 foundation skirt: ZERO floating/disconnected blocks!
        non_air = {p for p, (bid, _, _) in self.grid.items() if bid not in ("minecraft:air", "minecraft:structure_void")}
        seeds = [p for p in non_air if p[1] == 0]
        assert len(seeds) >= max(4, min(self.sx, self.sz)), f"[{self.name}] Weak y=0 foundation skirt ({len(seeds)})"
        visited = set(seeds)
        q = collections.deque(seeds)
        while q:
            cx, cy, cz = q.popleft()
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                nb = (cx + dx, cy + dy, cz + dz)
                if nb in non_air and nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        floating = non_air - visited
        assert not floating, f"[{self.name}] Found {len(floating)} floating block(s): {list(floating)[:5]}"

    def to_nbt_bytes(self) -> bytes:
        palette_index: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}
        palette_tags: list[NbtTag] = []

        def get_pal_idx(bid: str, props: dict[str, str]) -> int:
            key = (bid, tuple(sorted(props.items())))
            idx = palette_index.get(key)
            if idx is not None:
                return idx
            idx = len(palette_tags)
            palette_index[key] = idx
            # Native MC 26.4 Option A (#1104): strictly lowercase "id" and "properties" (NEVER "Name"/"Properties")!
            entry: dict[str, NbtTag] = {
                "id": nbt_str(bid),
            }
            if props:
                pmap_lower = {k: nbt_str(v) for k, v in sorted(props.items())}
                entry["properties"] = nbt_compound(pmap_lower)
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
# Piece 1: Central Obsidian Rotunda Treasury Vault (21 x 22 x 21)
# ---------------------------------------------------------------------------


def build_vault_central_treasury() -> PieceBuilder:
    b = PieceBuilder("vault_central_treasury", 21, 22, 21)
    mid = 10

    # Solid reinforced base foundation (y=0..1) and octagonal vaulted shell (y=1..21)
    b.fill(0, 0, 0, 20, 0, 20, "latexcraft:vulcanized_basalt_bricks")
    b.fill(0, 1, 0, 20, 1, 20, "latexcraft:polished_citadel_slate")
    b.fill_air(1, 2, 1, 19, 20, 19)

    # Outer walls y=1..14 with alternating basalt brickwork, ribbed obsidian panels & resin-veined slate
    for y in range(2, 15):
        for i in range(0, 21):
            for (x, z) in ((i, 0), (i, 20), (0, i), (20, i)):
                if y in (2, 8, 14):
                    mat = "latexcraft:chiseled_vulcanized_basalt" if (i % 2 == 0) else "latexcraft:polished_vulcanized_basalt"
                elif i in (0, 20, 6, 14):
                    mat = "latexcraft:vulcanized_basalt_pillar"
                elif y in (4, 5, 6) and i in (3, 4, 16, 17):
                    mat = "latexcraft:amethyst_latex_panel"
                elif y in (10, 11, 12) and i in (4, 5, 15, 16):
                    mat = "latexcraft:quilted_obsidian_latex"
                else:
                    mat = "latexcraft:vulcanized_basalt_bricks"
                b.set(x, y, z, mat, {"axis": "y"} if mat == "latexcraft:vulcanized_basalt_pillar" else None)

    # Chamfered octagonal buttress corners (y=1..14)
    for cx, sx_dir in ((1, 1), (19, -1)):
        for cz, sz_dir in ((1, 1), (19, -1)):
            for y in range(1, 15):
                b.set(cx, y, cz, "latexcraft:vulcanized_basalt_bricks")
                b.set(cx + sx_dir, y, cz, "latexcraft:resin_veined_slate")
                b.set(cx, y, cz + sz_dir, "latexcraft:resin_veined_slate")
            b.pillar(cx + sx_dir, 2, 14, cz + sz_dir, "latexcraft:vulcanized_basalt_pillar")

    # Stepped vaulted dome cathedral roof (y=15..21) — airtight, monumental concentric tiers!
    b.fill(0, 15, 0, 20, 15, 20, "latexcraft:vulcanized_basalt_bricks")
    b.fill_air(2, 15, 2, 18, 15, 18)
    b.fill(1, 16, 1, 19, 16, 19, "latexcraft:vulcanized_basalt_bricks")
    b.fill_air(3, 16, 3, 17, 16, 17)
    b.fill(2, 17, 2, 18, 17, 18, "latexcraft:polished_vulcanized_basalt")
    b.fill_air(4, 17, 4, 16, 17, 16)
    b.fill(3, 18, 3, 17, 18, 17, "latexcraft:citadel_slate_block")
    b.fill_air(5, 18, 5, 15, 18, 15)
    b.fill(4, 19, 4, 16, 19, 16, "latexcraft:chiseled_vulcanized_basalt")
    b.fill_air(6, 19, 6, 14, 19, 14)
    b.fill(5, 20, 5, 15, 20, 15, "latexcraft:polished_vulcanized_basalt")
    b.fill_air(7, 20, 7, 13, 20, 13)
    # Cap dome top at y=21 with glowing amethyst & cyan oculus
    b.fill(6, 21, 6, 14, 21, 14, "latexcraft:vulcanized_basalt_bricks")
    for x in range(8, 13):
        for z in range(8, 13):
            if abs(x - mid) + abs(z - mid) <= 2:
                b.set(x, 20, z, "latexcraft:amethyst_latex_geode_core")
    b.beam_x(8, 12, 20, 7, "latexcraft:cyan_neon_tube")
    b.beam_x(8, 12, 20, 13, "latexcraft:cyan_neon_tube")
    b.beam_z(7, 20, 8, 12, "latexcraft:cyan_neon_tube")
    b.beam_z(13, 20, 8, 12, "latexcraft:cyan_neon_tube")

    # Sculpted vaulted arch ribs inside dome (y=15..19)
    for d in (-4, 4):
        b.beam_x(3, 17, 16, mid + d, "latexcraft:vulcanized_basalt_pillar")
        b.beam_z(mid + d, 16, 3, 17, "latexcraft:vulcanized_basalt_pillar")

    # 4 Monumental Interior Corner Monolith Piers at (5,5), (5,15), (15,5), (15,15)
    for px in (5, 15):
        for pz in (5, 15):
            b.pillar(px, 1, 16, pz, "latexcraft:industrial_steel_pillar")
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                for y in range(2, 16):
                    if y in (2, 8, 14):
                        b.set(px + dx, y, pz + dz, "latexcraft:chiseled_vulcanized_basalt")
                    elif y in (4, 5, 11, 12):
                        b.set(px + dx, y, pz + dz, "latexcraft:amethyst_latex_geode_core")
                    else:
                        b.set(px + dx, y, pz + dz, "latexcraft:vulcanized_basalt_pillar", {"axis": "y"})
            # Vertical violet neon rib facing center
            nx = px + (1 if px < mid else -1)
            nz = pz + (1 if pz < mid else -1)
            for y in range(3, 14):
                b.set(nx, y, nz, "latexcraft:violet_neon_tube", {"axis": "y"})
            # Wall-mounted cell lights facing inward along cardinal pier faces
            b.light(px + (2 if px < mid else -2), 5, pz, "east" if px < mid else "west")
            b.light(px, 5, pz + (2 if pz < mid else -2), "south" if pz < mid else "north")
            b.light(px + (2 if px < mid else -2), 12, pz, "east" if px < mid else "west")
            b.light(px, 12, pz + (2 if pz < mid else -2), "south" if pz < mid else "north")

    # Sunken Glowing Obsidian & Goo Moat (y=1) around Central Dais + 4 Cardinal Causeways
    for x in range(4, 17):
        for z in range(4, 17):
            dist = max(abs(x - mid), abs(z - mid))
            if dist in (4, 5):
                # Keep pier footprints solid!
                if not ((abs(x - 5) <= 1 or abs(x - 15) <= 1) and (abs(z - 5) <= 1 or abs(z - 15) <= 1)):
                    fluid = "latexcraft:liquid_goo_block" if (x + z) % 3 == 0 else "latexcraft:black_liquid_latex_block"
                    b.set(x, 1, z, fluid, {"level": "0"})
    # 4 Cardinal Walkable Causeways across the Moat (y=1, 3-wide)
    for d in (-1, 0, 1):
        for i in range(1, 20):
            tile = "latexcraft:glossy_latex_tile" if d == 0 else "latexcraft:citadel_slate_tiles"
            b.set(i, 1, mid + d, tile)
            b.set(mid + d, 1, i, tile)
    # Caution trim borders along causeway moat edges
    for s in (-1, 1):
        for k in (5, 6, 14, 15):
            b.set(k, 1, mid + 2 * s, "latexcraft:caution_trim_block")
            b.set(mid + 2 * s, 1, k, "latexcraft:caution_trim_block")

    # Central Elevated Obsidian Treasury Dais (x,z in 7..13, y=2)
    b.fill(7, 1, 7, 13, 1, 13, "latexcraft:polished_vulcanized_basalt")
    b.fill(7, 2, 7, 13, 2, 13, "latexcraft:citadel_slate_tiles")
    # Rim with vulcanized_portal_frame and access stairs on all 4 cardinal sides
    for i in range(7, 14):
        for (x, z) in ((i, 7), (i, 13), (7, i), (13, i)):
            b.set(x, 2, z, "latexcraft:vulcanized_portal_frame")
    for d in (-1, 0, 1):
        b.stair(7, 2, mid + d, "latexcraft:vulcanized_basalt_stairs", "east")
        b.stair(13, 2, mid + d, "latexcraft:vulcanized_basalt_stairs", "west")
        b.stair(mid + d, 2, 7, "latexcraft:vulcanized_basalt_stairs", "south")
        b.stair(mid + d, 2, 13, "latexcraft:vulcanized_basalt_stairs", "north")
    # 4 Corner Amber & Crystal Braziers on Dais
    for cx in (7, 13):
        for cz in (7, 13):
            b.set(cx, 2, cz, "latexcraft:cured_resin_amber_block")
            b.set(cx, 3, cz, "latexcraft:rose_crystal_spire")
    # Central Obelisk Monolith (x=10, z=10, y=3..7)
    b.set(mid, 2, mid, "latexcraft:chiseled_vulcanized_basalt")
    b.set(mid, 3, mid, "latexcraft:amethyst_latex_geode_core")
    b.set(mid, 4, mid, "latexcraft:chiseled_vulcanized_basalt")
    b.set(mid, 5, mid, "latexcraft:amethyst_latex_geode_core")
    b.set(mid, 6, mid, "latexcraft:violet_neon_tube", {"axis": "y"})
    b.set(mid, 7, mid, "latexcraft:containment_spire_cap")
    # 4 Grand Vault Treasury Chests on Dais diagonals (facing outward, guaranteed clear above!)
    b.chest(8, 3, 8, "west", LOOT_TREASURY)
    b.chest(12, 3, 8, "east", LOOT_TREASURY)
    b.chest(8, 3, 12, "west", LOOT_TREASURY)
    b.chest(12, 3, 12, "east", LOOT_TREASURY)
    # Crystal clusters accenting obelisk flanks
    b.set(9, 3, 10, "latexcraft:crimson_crystal_cluster")
    b.set(11, 3, 10, "latexcraft:chrome_mineral_cluster")

    # Upper Mezzanine Catwalk Gallery (y=8 floor, walkable at y=9, railing at y=9)
    # Ring at x in 1..3 / 17..19 and z in 1..3 / 17..19 (bridges cleanly over the 7-tall portals!)
    for x in range(1, 20):
        for z in range(1, 20):
            on_ring = (x <= 3 or x >= 17 or z <= 3 or z >= 17)
            if not on_ring:
                continue
            # Skip solid chamfer corner blocks
            if (x in (1, 19) and z in (1, 19)) or (x in (1, 19) and z in (2, 18)) or (x in (2, 18) and z in (1, 19)):
                continue
            is_inner_edge = (x in (3, 17) and 3 <= z <= 17) or (z in (3, 17) and 3 <= x <= 17)
            if is_inner_edge:
                b.set(x, 8, z, "latexcraft:citadel_slate_tiles")
                # Steel railing along inner balcony overlooking the central rotunda
                if not ((x == 3 and z in (4, 5, 6, 7, 8)) or (x == 17 and z in (12, 13, 14, 15, 16))):
                    b.set(x, 9, z, "latexcraft:industrial_steel_railing")
            else:
                b.set(x, 8, z, "latexcraft:industrial_catwalk", {"waterlogged": "false"})

    # Two Symmetric Grand Staircases from ground floor (y=2) up to Mezzanine Gallery (y=9)!
    # Stair 1 (West aisle, x=2..3, climbing north-to-south from z=4 (y=2) to z=10 (y=8)? Wait: avoid West portal z=7..13!)
    # Put Stair 1 along North wall (z=2, climbing west-to-east from x=3 (y=2) up to x=9 (y=8) -> lands on x=10, z=2 at y=9!)
    # Wait: North portal is x=7..13, y=2..7! So keep stairs along x=2..3 on NW and x=17..18 on SE? No, portal is 7..13!
    # Look at the open wall segments:
    #   North wall (z=1..3): x=2..6 is FREE (5 blocks), x=14..18 is FREE (5 blocks)!
    #   East wall (x=17..19): z=2..6 is FREE, z=14..18 is FREE!
    # Even cleaner: L-shaped twin staircases hugging the NW corner (x=3, z=2..6 -> corner landing -> z=3, x=3..6) —
    # Wait: let's climb straight from y=2 to y=8 in 7 steps inside x=3, z=2..8? No, z=7..13 is West portal!
    # Instead, build TWO 7-step staircases running INWARD beside the piers at:
    #   Stair A (NE quadrant, z=3, climbing east from x=11 (y=2) -> x=17 (y=8)!! Wait: z=3 is 3 blocks inside North portal z=0!)
    #   Let's check clearance at z=3, x=11..17:
    #     - North portal is at z=0, x=7..13 (player walks south from z=0 -> z=1 -> z=2 -> z=3 -> z=4..10).
    #     - If Stair A is at z=2..3, x=13..18? Only 6 steps (y=2..7, step up onto y=8 at x=18 -> 7 steps!).
    #     - Let's verify x=12..18 at z=3:
    #       x=12 y=2 (stair facing east, solid below y=1)
    #       x=13 y=3 (stair facing east, solid support y=2)
    #       x=14 y=4 (stair facing east, solid support y=2..3)
    #       x=15 y=5 (stair facing east, solid support y=2..4)
    #       x=16 y=6 (stair facing east, solid support y=2..5)
    #       x=17 y=7 (stair facing east, solid support y=2..6)
    #       x=18 y=8 (mezzanine floor, player stands at y=9!)
    #     - CHECK COLLISION WITH PIER (15, 5): Pier is x=14..16, z=4..6! Stair is at z=3 -> ZERO overlap with pier!
    #     - CHECK NORTH PORTAL (x=7..13, z=0..2): Portal walkway is x=9..11 (3-wide)! Stair starts at x=12, z=3 -> ZERO obstruction of North portal!
    #     - CHECK MEZZANINE FLOOR OVERHEAD: clear y=8..10 above x=12..17, z=3 so EVERY stair has 3+ blocks headroom!
    #     - AND mirror Stair B symmetrically at SW quadrant (z=17, climbing west from x=8 (y=2) -> x=3 (y=7) -> lands on x=2, z=17 (y=8/9))!
    #     - Let's double check Stair B vs Pier (5, 15) (x=4..6, z=14..16) and South portal (x=9..11, z=18..20): ZERO overlap!!
    for step in range(6):
        # Stair A (NE, z=3, climbing east x=12..17, y=2..7 -> lands on x=18, y=8!)
        sx = 12 + step
        sy = 2 + step
        for fy in range(2, sy):
            b.set(sx, fy, 3, "latexcraft:polished_citadel_slate")
        b.stair(sx, sy, 3, "latexcraft:citadel_slate_stairs", "east")
        for clr_y in range(sy + 1, min(sy + 5, 15)):
            b.clear(sx, clr_y, 3)
        # Keep adjacent z=2 open above step 4..5 so player smoothly steps onto mezzanine at (18, 9, 3)
        if step >= 2:
            b.clear(sx, 8, 3)
            b.clear(sx, 9, 3)

        # Stair B (SW, z=17, climbing west x=8..3, y=2..7 -> lands on x=2, y=8!)
        bx = 8 - step
        by = 2 + step
        for fy in range(2, by):
            b.set(bx, fy, 17, "latexcraft:polished_citadel_slate")
        b.stair(bx, by, 17, "latexcraft:citadel_slate_stairs", "west")
        for clr_y in range(by + 1, min(by + 5, 15)):
            b.clear(bx, clr_y, 17)
        if step >= 2:
            b.clear(bx, 8, 17)
            b.clear(bx, 9, 17)

    # Clear railing directly at stair top landings (x=17,z=3 is stair top, player steps east to x=18,z=3; and x=3,z=17 -> x=2,z=17)
    b.clear(18, 9, 3)
    b.clear(18, 10, 3)
    b.clear(2, 9, 17)
    b.clear(2, 10, 17)
    # Restore clean railing on non-stair mezzanine edges (remove stair collisions already cleared above)
    for x in range(4, 17):
        if x < 12:
            b.set(x, 8, 3, "latexcraft:citadel_slate_tiles")
            b.set(x, 9, 3, "latexcraft:industrial_steel_railing")
        if x > 8:
            b.set(x, 8, 17, "latexcraft:citadel_slate_tiles")
            b.set(x, 9, 17, "latexcraft:industrial_steel_railing")
    for z in range(4, 17):
        b.set(3, 8, z, "latexcraft:citadel_slate_tiles")
        b.set(3, 9, z, "latexcraft:industrial_steel_railing")
        b.set(17, 8, z, "latexcraft:citadel_slate_tiles")
        b.set(17, 9, z, "latexcraft:industrial_steel_railing")

    # Mezzanine Props, Reliquary Chests, Small Tanks & 2 Guardian Spawners (y=9 tucked cleanly along outer wall x=1/19, z=1/19!)
    for (px, pz) in ((1, 4), (1, 15), (1, 10), (19, 5), (19, 10), (19, 16), (10, 1), (10, 19), (4, 1), (16, 19)):
        b.set(px, 8, pz, "latexcraft:polished_citadel_slate")

    # 2 Mezzanine Reliquary Chests (tucked along outer wall leaving full open promenade!)
    b.chest(1, 9, 10, "east", LOOT_RELIQUARY)
    b.chest(19, 9, 10, "west", LOOT_RELIQUARY)
    # 2 Mezzanine Monitors & Specimen Jars
    b.set(10, 9, 1, "latexcraft:containment_monitor_terminal", {"facing": "south"})
    b.set(10, 9, 19, "latexcraft:containment_monitor_terminal", {"facing": "north"})
    b.set(4, 9, 1, "latexcraft:latex_specimen_jar", {"facing": "south"})
    b.set(16, 9, 19, "latexcraft:latex_specimen_jar", {"facing": "north"})
    # 2 Pre-assembled Small Tanks on Mezzanine (NW & SE)
    b.small_tank(1, 9, 4, "east", "black", 14000)
    b.small_tank(19, 9, 16, "west", "goo", 14000)
    # 2 TPS-Capped Vault Guardian Spawners on Mezzanine (SW & NE)
    b.spawner(1, 9, 15, "latexcraft:spire_sentinel", spawn_count=1, max_nearby=3)
    b.set(1, 8, 15, "latexcraft:chiseled_vulcanized_basalt")
    b.spawner(19, 9, 5, "latexcraft:vulcanized_juggernaut", spawn_count=1, max_nearby=3)
    b.set(19, 8, 5, "latexcraft:chiseled_vulcanized_basalt")

    # Mezzanine Wall Lighting (backed by outer walls x=0, x=20, z=0, z=20)
    for pos in (6, 14):
        b.light(1, 11, pos, "east")
        b.light(19, 11, pos, "west")
        b.light(pos, 11, 1, "south")
        b.light(pos, 11, 19, "north")

    # Vaulted Dome Chandeliers & Dripping Latex Stalactites
    for cx in (7, 13):
        for cz in (7, 13):
            b.chandelier(cx, 21, cz, chain_len=4)
    for sx, sz in ((3, 8), (3, 12), (17, 8), (17, 12), (8, 3), (12, 3), (8, 17), (12, 17)):
        b.stalactite(sx, 16, sz, length=2)
    for tx, tz in ((4, 8), (4, 12), (16, 8), (16, 12), (8, 4), (12, 4), (8, 16), (12, 16)):
        b.tendril(tx, 17, tz, length=3)

    # Carve all 4 Cardinal Outgoing Jigsaw Portals -> corridors pool!
    corridors_pool = f"latexcraft:{STRUCT_ID}/corridors"
    b.carve_portal("north", mid, incoming=False, pool=corridors_pool, priority=10)
    b.carve_portal("south", mid, incoming=False, pool=corridors_pool, priority=10)
    b.carve_portal("west", mid, incoming=False, pool=corridors_pool, priority=10)
    b.carve_portal("east", mid, incoming=False, pool=corridors_pool, priority=10)
    return b


# ---------------------------------------------------------------------------
# Shared Vaulted Corridor Shell Helper (11 x 14 x 11)
# ---------------------------------------------------------------------------


def _make_corridor_shell(name: str, neon_block: str) -> PieceBuilder:
    """
    Creates the dramatic 11x14x11 vaulted subterranean corridor base with:
      - Solid y=0 foundation & y=1 polished slate floor
      - Ribbed basalt barrel-vault ceiling rising to y=13
      - Incoming West Jigsaw (x=0, z=5)
      - Straight Outgoing East Jigsaw -> chambers (x=10, z=5, priority 8)
      - Chiral-Left Outgoing North Jigsaw -> side_rooms (x=5, z=0, priority 5)
    """
    b = PieceBuilder(name, 11, 14, 11)
    mid = 5
    b.fill(0, 0, 0, 10, 0, 10, "latexcraft:vulcanized_basalt_bricks")
    b.fill(0, 1, 0, 10, 1, 10, "latexcraft:citadel_slate_tiles")
    b.fill_air(1, 2, 1, 9, 12, 9)

    # Outer walls (y=2..9)
    for y in range(2, 10):
        for i in range(0, 11):
            for (x, z) in ((i, 0), (i, 10), (0, i), (10, i)):
                if i in (0, 10):
                    mat = "latexcraft:vulcanized_basalt_pillar"
                elif y in (2, 8, 9):
                    mat = "latexcraft:polished_vulcanized_basalt"
                else:
                    mat = "latexcraft:vulcanized_basalt_bricks"
                b.set(x, y, z, mat, {"axis": "y"} if mat == "latexcraft:vulcanized_basalt_pillar" else None)

    # Stepped vaulted ceiling (y=10..13)
    b.fill(0, 10, 0, 10, 10, 10, "latexcraft:vulcanized_basalt_bricks")
    b.fill_air(1, 10, 2, 9, 10, 8)
    b.fill(0, 11, 1, 10, 11, 9, "latexcraft:polished_vulcanized_basalt")
    b.fill_air(1, 11, 3, 9, 11, 7)
    b.fill(0, 12, 2, 10, 12, 8, "latexcraft:citadel_slate_block")
    b.fill_air(2, 12, 4, 8, 12, 6)
    b.fill(0, 13, 3, 10, 13, 7, "latexcraft:vulcanized_basalt_bricks")

    # Overhead neon spine & transverse basalt arch ribs
    b.beam_x(2, 8, 12, mid, neon_block)
    for rx in (2, 8):
        b.beam_z(rx, 9, 1, 9, "latexcraft:industrial_steel_pillar")
        b.pillar(rx, 2, 9, 1, "latexcraft:vulcanized_basalt_pillar")
        b.pillar(rx, 2, 9, 9, "latexcraft:vulcanized_basalt_pillar")

    # Carve West (in), East (straight -> chambers), North (chiral-left -> side_rooms)
    b.carve_portal("west", mid, incoming=True)
    b.carve_portal("east", mid, incoming=False, pool=f"latexcraft:{STRUCT_ID}/chambers", priority=8)
    b.carve_portal("north", mid, incoming=False, pool=f"latexcraft:{STRUCT_ID}/side_rooms", priority=5)
    return b


# ---------------------------------------------------------------------------
# Piece 2: Snare & Pressure-Mine Trap Corridor (11 x 14 x 11)
# ---------------------------------------------------------------------------


def build_corridor_goo_trap_gauntlet() -> PieceBuilder:
    b = _make_corridor_shell("corridor_goo_trap_gauntlet", "latexcraft:rose_neon_tube")

    # Floor hazard stripes & glowing cracked_goo_vent under drain grates along central trap lane
    for x in range(2, 9):
        b.set(x, 1, 3, "latexcraft:hazard_striped_concrete")
        b.set(x, 1, 7, "latexcraft:hazard_striped_concrete")
        for z in (4, 5, 6):
            b.set(x, 1, z, "latexcraft:polished_vulcanized_basalt")
    # Recessed black-latex gutters along x=3..7, z=2 (North side clear at x=4..6 for North portal!)
    b.set(3, 1, 2, "latexcraft:black_liquid_latex_block", {"level": "0"})
    b.set(7, 1, 2, "latexcraft:black_liquid_latex_block", {"level": "0"})
    # Cracked goo vent glow pockets in floor edges
    b.set(3, 1, 8, "latexcraft:cracked_goo_vent")
    b.set(7, 1, 8, "latexcraft:cracked_goo_vent")
    b.set(3, 2, 8, "latexcraft:drain_grate", {"waterlogged": "false"})
    b.set(7, 2, 8, "latexcraft:drain_grate", {"waterlogged": "false"})

    # Interactive Checkerboard of Goo Traps & Pressure Mines (still leaves clear walking weave!)
    trap_coords = [(3, 4), (4, 6), (6, 4), (7, 6)]
    mine_coords = [(3, 6), (5, 5), (7, 4)]
    for tx, tz in trap_coords:
        b.set(tx, 2, tz, "latexcraft:latex_goo_trap", {"temporary": "false"})
    for mx, mz in mine_coords:
        b.set(mx, 2, mz, "latexcraft:pressure_goo_mine")

    # South Wall Guard Alcove (x=4..6, z=8..9) with prison bars, monitor & reliquary chest
    b.fill(3, 2, 9, 7, 6, 9, "latexcraft:ribbed_black_latex_panel")
    b.fill_air(4, 2, 9, 6, 4, 9)
    b.set(4, 1, 9, "latexcraft:polished_citadel_slate")
    b.set(5, 1, 9, "latexcraft:polished_citadel_slate")
    b.set(6, 1, 9, "latexcraft:polished_citadel_slate")
    b.chest(5, 2, 9, "north", LOOT_RELIQUARY)
    b.set(4, 2, 9, "latexcraft:containment_monitor_terminal", {"facing": "north"})
    b.set(6, 2, 9, "latexcraft:latex_specimen_jar", {"facing": "north"})

    # Lighting & ceiling stalactites
    b.light(5, 5, 9, "north")
    b.light(1, 5, 8, "east")
    b.light(9, 5, 8, "west")
    b.stalactite(4, 11, 3, length=2)
    b.stalactite(6, 11, 7, length=2)
    b.stalactite(3, 12, 4, length=2)
    b.stalactite(7, 12, 6, length=2)
    return b


# ---------------------------------------------------------------------------
# Piece 3: Cipher Lever & Security Bulkhead Puzzle Corridor (11 x 14 x 11)
# ---------------------------------------------------------------------------


def build_corridor_lever_lock_puzzle() -> PieceBuilder:
    b = _make_corridor_shell("corridor_lever_lock_puzzle", "latexcraft:cyan_neon_tube")

    # Sleek obsidian-and-chrome wall paneling & pressurized overhead latex pipeline
    b.beam_x(1, 9, 8, 2, "latexcraft:pressurized_latex_pipe")
    b.beam_x(1, 9, 8, 8, "latexcraft:pressurized_latex_pipe")
    b.set(5, 7, 8, "latexcraft:latex_valve_wheel", {"facing": "north", "open": "false"})

    # Central Security Bulkhead Gate at x=7 (leaves North portal at x=3..7 completely open! Wait: North portal is x=2..8!
    # So put the bulkhead cleanly along z=7 (separating the South Puzzle Control & Specimen Vault from the main corridor!)
    # PLUS twin flanked lever-lamp cipher panels along the South wall & archway jambs!
    for x in range(2, 9):
        b.set(x, 1, 5, "latexcraft:glossy_latex_tile")
        b.set(x, 1, 7, "latexcraft:caution_trim_block")

    # Security Bulkhead Wall enclosing South Specimen Vault (z=7, x=1..9, y=2..6 — 100% sealed!)
    for y in range(2, 7):
        for x in range(1, 10):
            if x == 5 and y in (2, 3):
                continue
            elif x in (3, 7) and y in (3, 4):
                b.set(x, y, 7, "latexcraft:tinted_containment_glass")
            elif x in (4, 6) and y == 3:
                b.set(x, y, 7, "minecraft:redstone_lamp", {"lit": "false"})
            elif x in (2, 8):
                b.set(x, y, 7, "latexcraft:industrial_steel_pillar", {"axis": "y"})
            else:
                b.set(x, y, 7, "latexcraft:reinforced_prison_wall")
    # Hand + Redstone operable security vault door at (5, 2, 7)
    b.door(5, 2, 7, "north", hinge="left")
    # Puzzle Levers mounted directly on the bulkhead beside the lamps (face=wall, facing=north -> supported by z=7!)
    b.lever(4, 3, 6, "north")
    b.lever(6, 3, 6, "north")

    # Inside South Specimen Vault (x=2..8, z=8..9, y=2..6): Small Tank, Monitor, Specimen Jar & Reliquary Chest!
    b.fill(2, 1, 8, 8, 1, 9, "latexcraft:polished_citadel_slate")
    b.fill_air(2, 2, 8, 8, 5, 9)
    b.chest(5, 2, 9, "north", LOOT_RELIQUARY)
    b.small_tank(3, 2, 9, "north", "white", 12000)
    b.set(7, 2, 9, "latexcraft:containment_monitor_terminal", {"facing": "north"})
    b.set(4, 2, 9, "latexcraft:latex_specimen_jar", {"facing": "north"})
    b.set(6, 2, 9, "latexcraft:latex_specimen_jar", {"facing": "north"})
    b.light(5, 5, 9, "north")

    # Corridor sconce lights
    b.light(1, 4, 8, "east")
    b.light(9, 4, 8, "west")
    b.light(5, 5, 6, "north")
    return b


# ---------------------------------------------------------------------------
# Piece 4: Sunken Liquid-Goo Chasm & Rubber-Bumper Corridor (11 x 14 x 11)
# ---------------------------------------------------------------------------


def build_corridor_bouncer_chasm() -> PieceBuilder:
    b = _make_corridor_shell("corridor_bouncer_chasm", "latexcraft:violet_neon_tube")

    # Sunken glowing liquid_goo canal across x=2..8, z=2..8 (y=1), edged by goo_infused_basalt!
    for x in range(2, 9):
        for z in range(2, 9):
            b.set(x, 1, z, "latexcraft:liquid_goo_block", {"level": "0"})
    for z in range(2, 9):
        b.set(1, 1, z, "latexcraft:polished_vulcanized_basalt")
        b.set(9, 1, z, "latexcraft:polished_vulcanized_basalt")

    # Walkable Industrial Catwalk & Rubber-Bumper Stepping Bridge (crosses West<->East AND North<->Center!)
    for x in range(1, 10):
        b.set(x, 1, 5, "latexcraft:rubber_block" if x in (3, 7) else "latexcraft:citadel_slate_tiles")
    for z in range(1, 6):
        b.set(5, 1, z, "latexcraft:citadel_slate_tiles")
    # Central bounce-pad island + elevated catwalk flanking spans
    b.set(5, 1, 5, "latexcraft:rubber_bumper_block")
    b.set(4, 1, 4, "latexcraft:industrial_catwalk", {"waterlogged": "false"})
    b.set(6, 1, 4, "latexcraft:industrial_catwalk", {"waterlogged": "false"})
    b.set(4, 1, 6, "latexcraft:industrial_catwalk", {"waterlogged": "false"})
    b.set(6, 1, 6, "latexcraft:industrial_catwalk", {"waterlogged": "false"})

    # Floating Resin Lotuses on the luminous goo canal!
    for lx, lz in ((2, 3), (8, 3), (2, 7), (8, 7), (3, 7), (7, 7)):
        b.set(lx, 2, lz, "latexcraft:resin_lotus")

    # South Viewing Ledge (z=8..9) connected via catwalk bridge at x=5, z=6..8 -> Reliquary Chest!
    b.set(5, 1, 6, "latexcraft:citadel_slate_tiles")
    b.set(5, 1, 7, "latexcraft:citadel_slate_tiles")
    b.fill(3, 1, 8, 7, 1, 9, "latexcraft:polished_vulcanized_basalt")
    b.chest(5, 2, 9, "north", LOOT_RELIQUARY)
    b.set(3, 2, 9, "latexcraft:rose_crystal_spire")
    b.set(7, 2, 9, "latexcraft:obsidian_latex_crystal")
    b.light(5, 5, 9, "north")

    # Hanging Tendrils & Stalactites draping from vaulted arch
    b.tendril(3, 11, 3, length=3)
    b.tendril(7, 11, 3, length=3)
    b.stalactite(3, 11, 7, length=2)
    b.stalactite(7, 11, 7, length=2)
    b.light(1, 5, 8, "east")
    b.light(9, 5, 8, "west")
    return b


# ---------------------------------------------------------------------------
# Shared Grand Outer Chamber Vault Shell (13 x 18 x 15)
# ---------------------------------------------------------------------------


def _make_grand_chamber_shell(name: str, accent_panel: str, neon_block: str) -> PieceBuilder:
    """
    Monumental 13x18x15 cathedral-vaulted chamber with incoming West portal at (0, 2, 7).
    """
    b = PieceBuilder(name, 13, 18, 15)
    mid_z = 7
    b.fill(0, 0, 0, 12, 0, 14, "latexcraft:vulcanized_basalt_bricks")
    b.fill(0, 1, 0, 12, 1, 14, "latexcraft:polished_citadel_slate")
    b.fill_air(1, 2, 1, 11, 16, 13)

    # Outer walls (y=2..12)
    for y in range(2, 13):
        for x in range(0, 13):
            for z in (0, 14):
                if x in (0, 4, 8, 12):
                    b.set(x, y, z, "latexcraft:vulcanized_basalt_pillar", {"axis": "y"})
                elif y in (2, 7, 12):
                    b.set(x, y, z, "latexcraft:chiseled_vulcanized_basalt")
                elif y in (4, 5, 9, 10) and x in (2, 6, 10):
                    b.set(x, y, z, accent_panel)
                else:
                    b.set(x, y, z, "latexcraft:vulcanized_basalt_bricks")
        for z in range(1, 14):
            for x in (0, 12):
                if z in (3, 11):
                    b.set(x, y, z, "latexcraft:vulcanized_basalt_pillar", {"axis": "y"})
                elif y in (2, 7, 12):
                    b.set(x, y, z, "latexcraft:chiseled_vulcanized_basalt")
                elif x == 12 and y in (4, 5, 6, 9, 10) and z in (6, 7, 8):
                    b.set(x, y, z, accent_panel)
                else:
                    b.set(x, y, z, "latexcraft:vulcanized_basalt_bricks")

    # Soaring stepped gothic ceiling (y=13..17)
    b.fill(0, 13, 0, 12, 13, 14, "latexcraft:vulcanized_basalt_bricks")
    b.fill_air(1, 13, 2, 11, 13, 12)
    b.fill(0, 14, 1, 12, 14, 13, "latexcraft:polished_vulcanized_basalt")
    b.fill_air(2, 14, 3, 10, 14, 11)
    b.fill(1, 15, 2, 11, 15, 12, "latexcraft:citadel_slate_block")
    b.fill_air(2, 15, 4, 10, 15, 10)
    b.fill(1, 16, 3, 11, 16, 11, "latexcraft:chiseled_vulcanized_basalt")
    b.fill_air(3, 16, 5, 9, 16, 9)
    b.fill(2, 17, 4, 10, 17, 10, "latexcraft:vulcanized_basalt_bricks")

    # Overhead glowing neon cathedral spine & arched vault trusses
    b.beam_x(3, 9, 16, mid_z, neon_block)
    for rx in (4, 8):
        b.beam_z(rx, 13, 1, 13, "latexcraft:vulcanized_basalt_pillar")

    # Incoming West Jigsaw portal at (0, 2, 7)
    b.carve_portal("west", mid_z, incoming=True)
    return b


# ---------------------------------------------------------------------------
# Piece 5: Grand Amethyst & Rose Crystal Sanctum (13 x 18 x 15)
# ---------------------------------------------------------------------------


def build_shrine_amethyst_crystal_sanctum() -> PieceBuilder:
    b = _make_grand_chamber_shell(
        "shrine_amethyst_crystal_sanctum",
        "latexcraft:amethyst_latex_panel",
        "latexcraft:violet_neon_tube",
    )

    # Diagonal Amethyst & Pearlescent Floor Inlay + Ritual Flora Planters
    for x in range(1, 12):
        for z in range(1, 14):
            if (x + z) % 4 == 0:
                b.set(x, 1, z, "latexcraft:resin_veined_slate")
            elif abs(z - 7) <= 1:
                b.set(x, 1, z, "latexcraft:glossy_latex_tile")
            else:
                b.set(x, 1, z, "latexcraft:citadel_slate_tiles")

    # 4 Cathedral Colonnade Pillars (x=4, 8; z=3, 11) with Amethyst Geode Cores & Bioluminescent Shelf Fungus
    for px in (4, 8):
        for pz in (3, 11):
            b.pillar(px, 2, 13, pz, "latexcraft:vulcanized_basalt_pillar")
            b.set(px, 5, pz, "latexcraft:amethyst_latex_geode_core")
            b.set(px, 9, pz, "latexcraft:amethyst_latex_geode_core")
            # Shelf fungus facing inward toward aisle
            b.shelf_fungus(px, 4, pz + (1 if pz == 3 else -1), "south" if pz == 3 else "north")
            b.light(px, 7, pz + (1 if pz == 3 else -1), "south" if pz == 3 else "north")

    # North & South Ritual Bioluminescent Flora Planter Beds (glossy_obsidian_turf!)
    for z in (1, 13):
        for x in (2, 3, 5, 6, 7, 9, 10):
            b.set(x, 1, z, "latexcraft:glossy_obsidian_turf")
        b.set(2, 2, z, "latexcraft:luminous_goo_bell")
        b.set(3, 2, z, "latexcraft:velvet_rubber_blossom")
        b.set(6, 2, z, "latexcraft:chrome_orchid")
        b.set(9, 2, z, "latexcraft:velvet_rubber_blossom")
        b.set(10, 2, z, "latexcraft:luminous_goo_bell")

    # Central Terraced Crystal Geode Altar (x=6..10, z=5..9, y=2)
    b.fill(6, 2, 5, 10, 2, 9, "latexcraft:pearlescent_latex_shale")
    b.stair(6, 2, 6, "latexcraft:citadel_slate_stairs", "east")
    b.stair(6, 2, 7, "latexcraft:citadel_slate_stairs", "east")
    b.stair(6, 2, 8, "latexcraft:citadel_slate_stairs", "east")
    # Towering Amethyst Geode Monolith at (8, 3..8, 7)
    b.set(8, 2, 7, "latexcraft:chiseled_vulcanized_basalt")
    b.set(8, 3, 7, "latexcraft:amethyst_latex_geode_core")
    b.set(8, 4, 7, "latexcraft:amethyst_latex_geode_core")
    b.set(8, 5, 7, "latexcraft:cured_resin_amber_block")
    b.set(8, 6, 7, "latexcraft:rose_crystal_spire")
    # Flanking crystal clusters on altar
    b.set(7, 3, 5, "latexcraft:rose_crystal_spire")
    b.set(7, 3, 9, "latexcraft:rose_crystal_spire")
    b.set(9, 3, 5, "latexcraft:crimson_crystal_cluster")
    b.set(9, 3, 9, "latexcraft:chrome_mineral_cluster")
    b.set(10, 3, 6, "latexcraft:obsidian_latex_crystal")
    b.set(10, 3, 8, "latexcraft:obsidian_latex_crystal")

    # 3 Rich Loot Chests (2 Shrine + 1 Grand Treasury behind altar!) + 1 Guardian Spawner
    b.chest(8, 3, 5, "north", LOOT_SHRINE)
    b.chest(8, 3, 9, "south", LOOT_SHRINE)
    b.chest(10, 3, 7, "west", LOOT_TREASURY)
    b.spawner(5, 2, 2, "latexcraft:goo_slime_stalker", spawn_count=1, max_nearby=3)
    b.set(5, 1, 2, "latexcraft:chiseled_vulcanized_basalt")

    # Back Altar Wall Crystal Vein & Rose Neon Frame
    for y in range(3, 11):
        b.set(11, y, 5, "latexcraft:rose_neon_tube", {"axis": "y"})
        b.set(11, y, 9, "latexcraft:rose_neon_tube", {"axis": "y"})
    b.light(11, 8, 7, "west")
    b.light(6, 8, 1, "south")
    b.light(6, 8, 13, "north")

    # Hanging Chandeliers, Tendrils & Dripping Stalactites
    b.chandelier(6, 17, 5, chain_len=3)
    b.chandelier(6, 17, 9, chain_len=3)
    b.chandelier(9, 17, 6, chain_len=2)
    b.chandelier(9, 17, 8, chain_len=2)
    b.stalactite(3, 15, 4, length=3)
    b.stalactite(3, 15, 10, length=3)
    b.tendril(5, 15, 4, length=3)
    b.tendril(5, 15, 10, length=3)
    return b


# ---------------------------------------------------------------------------
# Piece 6: Grand Crimson Resin & Amber Reliquary Shrine (13 x 18 x 15)
# ---------------------------------------------------------------------------


def build_shrine_crimson_amber_reliquary() -> PieceBuilder:
    b = _make_grand_chamber_shell(
        "shrine_crimson_amber_reliquary",
        "latexcraft:crimson_latex_panel",
        "latexcraft:rose_neon_tube",
    )

    # Sunken White-Latex Reflecting Pool (y=1) with Crimson Plank Bridge & Floating Resin Lotuses
    for x in range(2, 11):
        for z in range(2, 13):
            b.set(x, 1, z, "latexcraft:white_liquid_latex_block", {"level": "0"})
    # Perimeter walkway + central bridge to the Amber Sanctuary Island
    for x in range(1, 12):
        b.set(x, 1, 1, "latexcraft:crimson_resin_stone")
        b.set(x, 1, 13, "latexcraft:crimson_resin_stone")
    for z in range(1, 14):
        b.set(1, 1, z, "latexcraft:crimson_resin_stone")
        b.set(11, 1, z, "latexcraft:crimson_resin_stone")
    for x in range(1, 12):
        for z in (6, 7, 8):
            b.set(x, 1, z, "latexcraft:crimson_resin_planks" if z == 7 else "latexcraft:glossy_latex_tile")

    # Floating Resin Lotuses on the White-Latex Pool
    for lx, lz in ((3, 3), (5, 4), (7, 3), (9, 3), (3, 11), (5, 10), (7, 11), (9, 11)):
        b.set(lx, 2, lz, "latexcraft:resin_lotus")

    # Crimson Spore Caps along perimeter crimson_resin_stone planters
    for sx, sz in ((2, 1), (6, 1), (10, 1), (2, 13), (6, 13), (10, 13)):
        b.set(sx, 2, sz, "latexcraft:crimson_spore_cap")

    # Central Amber Geode Island & Reliquary Monument (x=6..10, z=4..10)
    b.fill(6, 1, 4, 10, 1, 10, "latexcraft:polished_vulcanized_basalt")
    b.fill(7, 2, 5, 10, 2, 9, "latexcraft:crimson_resin_stone")
    b.stair(6, 2, 7, "latexcraft:crimson_resin_stairs", "east")
    # Towering Cured Resin Amber Monolith (x=9, z=7, y=3..8)
    for y in range(3, 8):
        b.set(9, y, 7, "latexcraft:cured_resin_amber_block" if y % 2 == 1 else "latexcraft:amethyst_latex_geode_core")
    b.set(9, 8, 7, "latexcraft:crimson_crystal_cluster")
    # Twin Pre-Assembled Illuminated Small Tanks flanking the Amber Monument
    b.small_tank(8, 3, 5, "west", "white", 15000)
    b.small_tank(8, 3, 9, "west", "goo", 15000)
    # 3 Loot Chests (2 Shrine + 1 Grand Treasury) + 1 Guardian Spawner
    b.chest(7, 3, 5, "west", LOOT_SHRINE)
    b.chest(7, 3, 9, "west", LOOT_SHRINE)
    b.chest(10, 3, 7, "west", LOOT_TREASURY)
    b.spawner(10, 2, 2, "latexcraft:abyssal_goo_hound", spawn_count=1, max_nearby=3)
    b.set(10, 1, 2, "latexcraft:chiseled_vulcanized_basalt")

    # Vaulted Crimson Timber Trusses & Wall Lights
    for rx in (4, 8):
        b.pillar(rx, 2, 12, 1, "latexcraft:crimson_resin_log")
        b.pillar(rx, 2, 12, 13, "latexcraft:crimson_resin_log")
        b.beam_z(rx, 12, 2, 12, "latexcraft:crimson_resin_log")
    b.light(6, 7, 1, "south")
    b.light(6, 7, 13, "north")
    b.light(11, 7, 7, "west")
    b.light(11, 7, 3, "west")
    b.light(11, 7, 11, "west")
    b.chandelier(5, 17, 5, chain_len=3)
    b.chandelier(5, 17, 9, chain_len=3)
    b.stalactite(7, 15, 4, length=2)
    b.stalactite(7, 15, 10, length=2)
    return b


# ---------------------------------------------------------------------------
# Piece 7: Grand Two-Tier Obsidian Cipher & Relic Vault (13 x 18 x 15)
# ---------------------------------------------------------------------------


def build_chamber_obsidian_puzzle_vault() -> PieceBuilder:
    b = _make_grand_chamber_shell(
        "chamber_obsidian_puzzle_vault",
        "latexcraft:quilted_obsidian_latex",
        "latexcraft:cyan_neon_tube",
    )

    # Lower Floor Security Apron with Goo Traps & Pressure Mines before Inner Vault Wall
    for x in range(1, 12):
        for z in range(1, 14):
            b.set(x, 1, z, "latexcraft:citadel_slate_tiles" if (x + z) % 2 == 0 else "latexcraft:polished_citadel_slate")
    for z in (5, 9):
        b.set(4, 2, z, "latexcraft:pressure_goo_mine")
    b.set(5, 2, 6, "latexcraft:latex_goo_trap", {"temporary": "false"})
    b.set(5, 2, 8, "latexcraft:latex_goo_trap", {"temporary": "false"})

    # Inner Armored Vault Bulkhead at x=7 (z=1..13, y=2..7) with Security Door, Glass & Lever Cipher!
    for y in range(2, 8):
        for z in range(1, 14):
            if z == 7 and y in (2, 3):
                continue
            elif z in (4, 5, 9, 10) and y in (3, 4):
                b.set(7, y, z, "latexcraft:tinted_containment_glass")
            elif z in (6, 8) and y == 3:
                b.set(7, y, z, "minecraft:redstone_lamp", {"lit": "false"})
            elif z in (3, 11):
                b.set(7, y, z, "latexcraft:industrial_steel_pillar", {"axis": "y"})
            else:
                b.set(7, y, z, "latexcraft:reinforced_prison_wall")
    b.door(7, 2, 7, "west", hinge="left")
    b.lever(6, 3, 6, "west")
    b.lever(6, 3, 8, "west")
    b.set(6, 2, 3, "latexcraft:containment_monitor_terminal", {"facing": "west"})
    b.set(6, 2, 11, "latexcraft:latex_specimen_jar", {"facing": "west"})

    # Inside Lower Vault Sanctuary (x=8..11, z=1..13, y=2..7): Portal Frame Rune Altar + 2 Treasury Chests + 2 Small Tanks!
    for y in range(2, 6):
        b.set(11, y, 5, "latexcraft:vulcanized_portal_frame")
        b.set(11, y, 9, "latexcraft:vulcanized_portal_frame")
    for z in range(5, 10):
        b.set(11, 6, z, "latexcraft:vulcanized_portal_frame")
        b.set(11, 2, z, "latexcraft:chiseled_vulcanized_basalt")
    b.set(11, 3, 7, "latexcraft:amethyst_latex_geode_core")
    b.set(11, 4, 7, "latexcraft:amethyst_latex_geode_core")
    b.chest(9, 2, 5, "west", LOOT_TREASURY)
    b.chest(9, 2, 9, "west", LOOT_TREASURY)
    b.small_tank(10, 2, 3, "west", "black", 16000)
    b.small_tank(10, 2, 11, "west", "white", 16000)
    b.light(11, 5, 7, "west")
    b.light(8, 5, 1, "south")
    b.light(8, 5, 13, "north")

    # Upper Mezzanine Overlook Balcony (y=8 floor, y=9 walkable, x=7..11, z=1..13)
    b.fill(7, 8, 1, 11, 8, 13, "latexcraft:industrial_catwalk", {"waterlogged": "false"})
    for z in range(1, 14):
        b.set(7, 8, z, "latexcraft:citadel_slate_tiles")
        if z not in (1, 2):
            b.set(7, 9, z, "latexcraft:industrial_steel_railing")
    # Solid bases on mezzanine for props/chest/spawner
    for (px, pz) in ((10, 7), (10, 4), (10, 10), (9, 12), (8, 7)):
        b.set(px, 8, pz, "latexcraft:polished_citadel_slate")

    # Interior Steel Staircase climbing North Wall (z=2, x=1..6 -> y=2..7 -> lands on (7, 9, 2)!)
    for step in range(6):
        sx = 1 + step
        sy = 2 + step
        for fy in range(2, sy):
            b.set(sx, fy, 2, "latexcraft:polished_citadel_slate")
        b.stair(sx, sy, 2, "latexcraft:industrial_steel_stairs", "east")
        for clr_y in range(sy + 1, min(sy + 4, 13)):
            b.clear(sx, clr_y, 2)
    b.clear(7, 9, 2)
    b.clear(7, 10, 2)

    # Mezzanine Display Gallery: Restraint Cross, Rubber Cage, Tether Post, Reliquary Chest & Cultist Spawner!
    b.cross(10, 9, 4, "west", pose="x_spread")
    b.set(10, 9, 10, "latexcraft:rubber_cage", {"waterlogged": "false"})
    b.set(8, 9, 7, "latexcraft:tether_post", {"waterlogged": "false"})
    b.chest(10, 9, 7, "west", LOOT_RELIQUARY)
    b.spawner(9, 9, 12, "latexcraft:latex_cultist", spawn_count=1, max_nearby=3)

    # Overhead pressurized pipes, valve wheel & lights
    b.beam_z(11, 11, 2, 12, "latexcraft:pressurized_latex_pipe")
    b.set(10, 11, 7, "latexcraft:latex_valve_wheel", {"facing": "west", "open": "false"})
    b.light(11, 11, 4, "west")
    b.light(11, 11, 10, "west")
    b.light(4, 6, 1, "south")
    b.light(4, 6, 13, "north")
    b.chandelier(4, 17, 5, chain_len=3)
    b.chandelier(4, 17, 9, chain_len=3)
    return b


# ---------------------------------------------------------------------------
# Shared Side Room Shell (9 x 13 x 9) — West In + East Out -> caps!
# ---------------------------------------------------------------------------


def _make_side_room_shell(name: str, neon_block: str) -> PieceBuilder:
    b = PieceBuilder(name, 9, 13, 9)
    mid = 4
    b.fill(0, 0, 0, 8, 0, 8, "latexcraft:vulcanized_basalt_bricks")
    b.fill(0, 1, 0, 8, 1, 8, "latexcraft:citadel_slate_tiles")
    b.fill_air(1, 2, 1, 7, 11, 7)

    for y in range(2, 9):
        for i in range(0, 9):
            for (x, z) in ((i, 0), (i, 8), (0, i), (8, i)):
                if i in (0, 8):
                    b.set(x, y, z, "latexcraft:vulcanized_basalt_pillar", {"axis": "y"})
                elif y in (2, 8):
                    b.set(x, y, z, "latexcraft:chiseled_vulcanized_basalt")
                else:
                    b.set(x, y, z, "latexcraft:vulcanized_basalt_bricks")

    # Stepped vaulted roof (y=9..12)
    b.fill(0, 9, 0, 8, 9, 8, "latexcraft:vulcanized_basalt_bricks")
    b.fill_air(1, 9, 2, 7, 9, 6)
    b.fill(0, 10, 1, 8, 10, 7, "latexcraft:polished_vulcanized_basalt")
    b.fill_air(2, 10, 3, 6, 10, 5)
    b.fill(1, 11, 2, 7, 11, 6, "latexcraft:citadel_slate_block")
    b.fill_air(3, 11, 4, 5, 11, 4)
    b.fill(1, 12, 3, 7, 12, 5, "latexcraft:vulcanized_basalt_bricks")
    b.beam_x(3, 5, 11, mid, neon_block)

    b.carve_portal("west", mid, incoming=True)
    b.carve_portal("east", mid, incoming=False, pool=f"latexcraft:{STRUCT_ID}/caps", priority=2)
    return b


# ---------------------------------------------------------------------------
# Piece 8: Intersecting Trapped Obsidian Crypt & Guard Alcove (9 x 13 x 9)
# ---------------------------------------------------------------------------


def build_side_trap_crypt_alcove() -> PieceBuilder:
    b = _make_side_room_shell("side_trap_crypt_alcove", "latexcraft:cyan_neon_tube")

    for x in range(2, 7):
        b.set(x, 1, 4, "latexcraft:glossy_latex_tile")
        b.set(x, 1, 2, "latexcraft:polished_vulcanized_basalt")
        b.set(x, 1, 6, "latexcraft:polished_vulcanized_basalt")
    # Pressure mines & goo traps flanking center crypt aisle
    b.set(3, 2, 3, "latexcraft:latex_goo_trap", {"temporary": "false"})
    b.set(5, 2, 5, "latexcraft:latex_goo_trap", {"temporary": "false"})
    b.set(4, 2, 4, "latexcraft:pressure_goo_mine")

    # North & South Crypt Alcoves
    b.chest(4, 2, 1, "south", LOOT_RELIQUARY)
    b.set(3, 2, 1, "latexcraft:latex_specimen_jar", {"facing": "south"})
    b.set(5, 2, 1, "latexcraft:rubber_stake", {"facing": "south", "waterlogged": "false"})
    b.set(4, 2, 7, "latexcraft:containment_monitor_terminal", {"facing": "north"})
    b.small_tank(6, 2, 7, "north", "black", 10000)
    b.set(2, 2, 7, "latexcraft:vulcanized_basalt_wall")

    # Lights & ceiling detail
    b.light(4, 5, 1, "south")
    b.light(4, 5, 7, "north")
    b.stalactite(3, 9, 2, length=2)
    b.stalactite(5, 9, 6, length=2)
    return b


# ---------------------------------------------------------------------------
# Piece 9: Intersecting Subterranean Bioluminescent Crystal Grotto (9 x 13 x 9)
# ---------------------------------------------------------------------------


def build_side_crystal_meditation_niche() -> PieceBuilder:
    b = _make_side_room_shell("side_crystal_meditation_niche", "latexcraft:violet_neon_tube")

    # Carved geological strata floor & glowing crystal walls
    for x in range(1, 8):
        for z in range(1, 8):
            if z in (1, 7):
                b.set(x, 1, z, "latexcraft:mossy_vulcanized_cobble")
            elif (x + z) % 3 == 0:
                b.set(x, 1, z, "latexcraft:striated_rubber_strata")
            else:
                b.set(x, 1, z, "latexcraft:resin_veined_slate")

    # Glowing geode veins in North & South walls
    for x in (3, 4, 5):
        b.set(x, 3, 0, "latexcraft:amethyst_latex_geode_core")
        b.set(x, 4, 8, "latexcraft:amethyst_latex_geode_core")
    # Cracked geothermal vents under grates
    b.set(2, 1, 2, "latexcraft:cracked_goo_vent")
    b.set(6, 1, 6, "latexcraft:cracked_goo_vent")

    # Crystals, stalagmites, flora & shrine chest
    b.chest(4, 2, 1, "south", LOOT_SHRINE)
    b.set(2, 2, 1, "latexcraft:luminous_goo_bell")
    b.set(6, 2, 1, "latexcraft:luminous_goo_bell")
    b.set(3, 2, 7, "latexcraft:crimson_crystal_cluster")
    b.set(5, 2, 7, "latexcraft:chrome_mineral_cluster")
    b.stalagmite(4, 2, 7, length=2)
    b.set(2, 2, 6, "latexcraft:glossy_pebble_cluster")
    b.shelf_fungus(3, 4, 1, "south")
    b.shelf_fungus(5, 4, 7, "north")

    # Ceiling stalactites & wall lights
    b.stalactite(3, 10, 3, length=2)
    b.stalactite(5, 10, 5, length=2)
    b.tendril(3, 9, 2, length=2)
    b.tendril(5, 9, 6, length=2)
    b.light(4, 6, 1, "south")
    b.light(4, 6, 7, "north")
    return b


# ---------------------------------------------------------------------------
# Piece 10: Sealed Obsidian Reliquary End-Cap (7 x 11 x 9) — Depth 3 & Fallback
# ---------------------------------------------------------------------------


def build_cap_sealed_obsidian_reliquary() -> PieceBuilder:
    b = PieceBuilder("cap_sealed_obsidian_reliquary", 7, 11, 9)
    mid = 4
    b.fill(0, 0, 0, 6, 0, 8, "latexcraft:vulcanized_basalt_bricks")
    b.fill(0, 1, 0, 6, 1, 8, "latexcraft:polished_citadel_slate")
    b.fill_air(1, 2, 1, 5, 9, 7)

    # Outer walls (y=2..8)
    for y in range(2, 9):
        for x in range(0, 7):
            for z in (0, 8):
                b.set(x, y, z, "latexcraft:vulcanized_basalt_pillar" if x in (0, 6) else "latexcraft:vulcanized_basalt_bricks",
                      {"axis": "y"} if x in (0, 6) else None)
        for z in range(1, 8):
            b.set(0, y, z, "latexcraft:vulcanized_basalt_bricks")
            b.set(6, y, z, "latexcraft:amethyst_latex_panel" if (z in (3, 4, 5) and y in (3, 4, 5)) else "latexcraft:chiseled_vulcanized_basalt")

    # Vaulted roof (y=8..10)
    b.fill(0, 8, 0, 6, 8, 8, "latexcraft:vulcanized_basalt_bricks")
    b.fill_air(1, 8, 2, 5, 8, 6)
    b.fill(0, 9, 1, 6, 9, 7, "latexcraft:polished_vulcanized_basalt")
    b.fill_air(2, 9, 3, 4, 9, 5)
    b.fill(1, 10, 2, 5, 10, 6, "latexcraft:vulcanized_basalt_bricks")

    # Relic pedestal niche on East back wall (x=4..5, z=3..5)
    b.set(5, 2, 4, "latexcraft:chiseled_vulcanized_basalt")
    b.chest(4, 2, 4, "west", LOOT_RELIQUARY)
    b.set(5, 3, 4, "latexcraft:amethyst_latex_geode_core")
    b.set(5, 2, 3, "latexcraft:rose_crystal_spire")
    b.set(5, 2, 5, "latexcraft:crimson_crystal_cluster")
    b.set(5, 3, 2, "latexcraft:violet_neon_tube", {"axis": "y"})
    b.set(5, 4, 2, "latexcraft:violet_neon_tube", {"axis": "y"})
    b.set(5, 3, 6, "latexcraft:violet_neon_tube", {"axis": "y"})
    b.set(5, 4, 6, "latexcraft:violet_neon_tube", {"axis": "y"})
    b.light(5, 6, 4, "west")
    b.light(3, 5, 1, "south")
    b.light(3, 5, 7, "north")
    b.stalactite(3, 9, 3, length=2)
    b.stalactite(3, 9, 5, length=2)

    # Incoming West Jigsaw portal (matches every outgoing labyrinth_portal connector!)
    b.carve_portal("west", mid, incoming=True)
    return b


# ---------------------------------------------------------------------------
# Full 3D MC 26.4 Jigsaw Assembly Simulator (All 4 Rotations + Collision + BFS)
# ---------------------------------------------------------------------------


def rotate_pos_cw(x: int, y: int, z: int, sx: int, sz: int, rot_steps: int) -> tuple[int, int, int]:
    r = rot_steps % 4
    if r == 0:
        return (x, y, z)
    if r == 1:  # 90 CW: (x, z) -> (sz - 1 - z, x)
        return (sz - 1 - z, y, x)
    if r == 2:  # 180 CW: (x, z) -> (sx - 1 - x, sz - 1 - z)
        return (sx - 1 - x, y, sz - 1 - z)
    return (z, y, sx - 1 - x)  # 270 CW


def rotate_dir_cw(d: str, rot_steps: int) -> str:
    for _ in range(rot_steps % 4):
        d = CW_ROTATE_DIR.get(d, d)
    return d


def simulate_full_jigsaw_assembly(
    pieces: dict[str, PieceBuilder],
    corridor_choice: str,
    chamber_choice: str,
    side_choice: str,
    start_rot: int,
) -> tuple[int, tuple[int, int, int], int, int]:
    """
    Simulates MC 26.4 JigsawPlacement (depth 0..3) and verifies:
      - Zero bounding-box overlaps across all 17 placed rooms
      - Exact portal alignment across every connected boundary
      - 3D player walkability from Central Vault to every single chest across all 17 rooms!
    """
    pool_map = {
        f"latexcraft:{STRUCT_ID}/corridors": corridor_choice,
        f"latexcraft:{STRUCT_ID}/chambers": chamber_choice,
        f"latexcraft:{STRUCT_ID}/side_rooms": side_choice,
        f"latexcraft:{STRUCT_ID}/caps": "cap_sealed_obsidian_reliquary",
    }

    def get_jigsaws(pb: PieceBuilder, rot: int, ox: int, oy: int, oz: int) -> list[dict[str, Any]]:
        res = []
        for (lx, ly, lz), (bid, props, be) in pb.grid.items():
            if bid != "minecraft:jigsaw" or be is None:
                continue
            rx, ry, rz = rotate_pos_cw(lx, ly, lz, pb.sx, pb.sz, rot)
            base_dir = props["orientation"].split("_")[0]
            wdir = rotate_dir_cw(base_dir, rot)
            res.append({
                "wpos": (ox + rx, oy + ry, oz + rz),
                "lpos": (lx, ly, lz),
                "dir": wdir,
                "name": be["name"].value,
                "target": be["target"].value,
                "pool": be["pool"].value,
                "priority": be["selection_priority"].value,
            })
        res.sort(key=lambda j: -j["priority"])
        return res

    def piece_bbox(pb: PieceBuilder, rot: int, ox: int, oy: int, oz: int) -> tuple[int, int, int, int, int, int]:
        rsx = pb.sx if rot % 2 == 0 else pb.sz
        rsz = pb.sz if rot % 2 == 0 else pb.sx
        return (ox, oy, oz, ox + rsx - 1, oy + pb.sy - 1, oz + rsz - 1)

    def boxes_overlap(a: tuple[int, int, int, int, int, int], c: tuple[int, int, int, int, int, int]) -> bool:
        return not (a[3] < c[0] or c[3] < a[0] or a[4] < c[1] or c[4] < a[1] or a[5] < c[2] or c[5] < a[2])

    start_pb = pieces["vault_central_treasury"]
    placed: list[tuple[PieceBuilder, int, int, int, int, tuple[int, int, int, int, int, int]]] = [
        (start_pb, start_rot, 0, 0, 0, piece_bbox(start_pb, start_rot, 0, 0, 0))
    ]
    queue = collections.deque([(0, 0)])  # (placed_idx, depth)

    while queue:
        pidx, depth = queue.popleft()
        if depth >= 3:
            continue
        pb, rot, ox, oy, oz, _ = placed[pidx]
        for j in get_jigsaws(pb, rot, ox, oy, oz):
            if j["pool"] == "minecraft:empty":
                continue
            child_name = pool_map[j["pool"]]
            child_pb = pieces[child_name]
            dx, dy, dz = DIR_DELTA[j["dir"]]
            attach_world = (j["wpos"][0] + dx, j["wpos"][1] + dy, j["wpos"][2] + dz)
            need_dir = OPPOSITE_DIR[j["dir"]]

            attached = False
            for crot in range(4):
                cjigs = get_jigsaws(child_pb, crot, 0, 0, 0)
                for cj in cjigs:
                    if cj["name"] == j["target"] and cj["dir"] == need_dir:
                        cox = attach_world[0] - cj["wpos"][0]
                        coy = attach_world[1] - cj["wpos"][1]
                        coz = attach_world[2] - cj["wpos"][2]
                        cbox = piece_bbox(child_pb, crot, cox, coy, coz)
                        for other in placed:
                            assert not boxes_overlap(cbox, other[5]), (
                                f"JIGSAW COLLISION! {child_name}@{cbox} overlaps {other[0].name}@{other[5]} (start_rot={start_rot})"
                            )
                        placed.append((child_pb, crot, cox, coy, coz, cbox))
                        queue.append((len(placed) - 1, depth + 1))
                        attached = True
                        break
                if attached:
                    break
            assert attached, f"Failed to attach {child_name} to {pb.name} at {j['wpos']} dir={j['dir']}"

    assert len(placed) == 17, f"Expected 17 assembled rooms, got {len(placed)}"

    # Build combined world voxel map (replacing jigsaw blocks with air) & run 3D player reachability BFS!
    world: dict[tuple[int, int, int], str] = {}
    chests: list[tuple[int, int, int]] = []
    min_x = min_y = min_z = 10**9
    max_x = max_y = max_z = -10**9

    for pb, rot, ox, oy, oz, box in placed:
        min_x = min(min_x, box[0]); min_y = min(min_y, box[1]); min_z = min(min_z, box[2])
        max_x = max(max_x, box[3]); max_y = max(max_y, box[4]); max_z = max(max_z, box[5])
        for (lx, ly, lz), (bid, _, _) in pb.grid.items():
            rx, ry, rz = rotate_pos_cw(lx, ly, lz, pb.sx, pb.sz, rot)
            wp = (ox + rx, oy + ry, oz + rz)
            eff = "minecraft:air" if bid == "minecraft:jigsaw" else bid
            world[wp] = eff
            if eff == "minecraft:chest":
                chests.append(wp)

    span = (max_x - min_x + 1, max_y - min_y + 1, max_z - min_z + 1)
    assert span == (69, 22, 69), f"Unexpected assembled span {span}"

    # 3D player walkability BFS (2-tall player standing on walkable blocks, can step up <=1, drop <=2, open doors)
    walkable_air = (
        {
            "minecraft:air",
            "minecraft:lever",
            "latexcraft:cell_light_strip",
            "latexcraft:reinforced_prison_door",
            "latexcraft:latex_goo_trap",
            "latexcraft:pressure_goo_mine",
            "latexcraft:hanging_goo_tendril",
            "latexcraft:bioluminescent_shelf_fungus",
            "latexcraft:resin_lotus",
        }
        | EXOTIC_PLANTS
    )

    def can_stand(x: int, y: int, z: int) -> bool:
        below = world.get((x, y - 1, z), "minecraft:air")
        if below in walkable_air or below in FLUID_BLOCKS or below in NON_PASSABLE_THIN:
            return False
        feet = world.get((x, y, z), "minecraft:air")
        head = world.get((x, y + 1, z), "minecraft:air")
        return feet in walkable_air and head in walkable_air

    # Start right on central causeway inside Central Treasury Vault (local (10, 2, 5))
    sx0, sy0, sz0 = rotate_pos_cw(10, 2, 5, start_pb.sx, start_pb.sz, start_rot)
    assert can_stand(sx0, sy0, sz0), f"Start pos {(sx0, sy0, sz0)} not standable!"
    visited = {(sx0, sy0, sz0)}
    q = collections.deque([(sx0, sy0, sz0)])
    while q:
        cx, cy, cz = q.popleft()
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            for dy in (0, 1, -1, -2):
                nx, ny, nz = cx + dx, cy + dy, cz + dz
                if (nx, ny, nz) not in visited and can_stand(nx, ny, nz):
                    # If stepping up, ensure clearance at (cx, cy+2, cz)
                    if dy == 1 and world.get((cx, cy + 2, cz), "minecraft:air") not in walkable_air:
                        continue
                    visited.add((nx, ny, nz))
                    q.append((nx, ny, nz))

    reachable_chests = 0
    for chx, chy, chz in chests:
        # Player can open chest if standing within Manhattan distance <= 2 horizontally and |dy| <= 1
        found = any(
            (chx + dx, chy + dy, chz + dz) in visited
            for dx in range(-2, 3)
            for dz in range(-2, 3)
            for dy in (-1, 0, 1)
            if abs(dx) + abs(dz) <= 2
        )
        assert found, f"Unreachable chest at {(chx, chy, chz)} (corridor={corridor_choice}, chamber={chamber_choice}, side={side_choice}, rot={start_rot})"
        reachable_chests += 1

    return len(placed), span, reachable_chests, len(chests)


# ---------------------------------------------------------------------------
# JSON Generators (Structure, Template Pools, 10-Biome Tag, 3 Loot Tables)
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


def build_loot_tables() -> dict[str, dict[str, Any]]:
    return {
        "treasury": {
            "type": "minecraft:chest",
            "random_sequence": LOOT_TREASURY,
            "pools": [
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                    "entries": [
                        item_entry("latexcraft:processed_latex_orb", 10, 2, 5),
                        item_entry("latexcraft:cult_goo_glaive", 4),
                        item_entry("latexcraft:rubber_rope_launcher", 4),
                        item_entry("latexcraft:rubber_steel_blade", 4),
                        item_entry("latexcraft:chain_bolas", 7, 2, 4),
                        item_entry("latexcraft:amethyst_latex_geode_core", 7, 1, 3),
                        item_entry("latexcraft:cured_resin_amber_block", 7, 2, 4),
                        item_entry("latexcraft:black_liquid_latex_bucket", 5),
                        item_entry("latexcraft:liquid_goo_bucket", 5),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 3, "max": 5},
                    "entries": [
                        item_entry("latexcraft:rubber_steel_ingot", 12, 4, 9),
                        item_entry("latexcraft:vulcanized_rubber", 12, 5, 12),
                        item_entry("latexcraft:latex_sheet", 10, 4, 10),
                        item_entry("latexcraft:rose_crystal_spire", 8, 2, 4),
                        item_entry("latexcraft:crimson_crystal_cluster", 8, 2, 4),
                        item_entry("latexcraft:filter_cartridge", 6, 1, 3),
                        item_entry("latexcraft:steel_ring", 8, 3, 6),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        item_entry("minecraft:diamond", 6, 1, 3),
                        item_entry("minecraft:netherite_scrap", 2, 1, 1),
                        item_entry("minecraft:golden_apple", 6, 1, 2),
                        item_entry("minecraft:enchanted_golden_apple", 1),
                        item_entry("minecraft:amethyst_shard", 10, 4, 10),
                        item_entry("minecraft:obsidian", 9, 4, 8),
                    ],
                },
            ],
        },
        "shrine": {
            "type": "minecraft:chest",
            "random_sequence": LOOT_SHRINE,
            "pools": [
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                    "entries": [
                        item_entry("latexcraft:amethyst_latex_geode_core", 10, 1, 3),
                        item_entry("latexcraft:rose_crystal_spire", 10, 2, 4),
                        item_entry("latexcraft:crimson_crystal_cluster", 10, 2, 5),
                        item_entry("latexcraft:chrome_mineral_cluster", 9, 2, 4),
                        item_entry("latexcraft:obsidian_latex_crystal", 9, 2, 5),
                        item_entry("latexcraft:cured_resin_amber_block", 8, 2, 4),
                        item_entry("latexcraft:processed_latex_orb", 7, 1, 3),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                    "entries": [
                        item_entry("latexcraft:luminous_goo_bell", 9, 2, 4),
                        item_entry("latexcraft:velvet_rubber_blossom", 8, 2, 4),
                        item_entry("latexcraft:chrome_orchid", 8, 2, 4),
                        item_entry("latexcraft:bioluminescent_shelf_fungus", 8, 2, 5),
                        item_entry("latexcraft:white_liquid_latex_bucket", 5),
                        item_entry("latexcraft:raw_latex_bottle", 9, 2, 6),
                        item_entry("latexcraft:latex_goo_ball", 9, 3, 7),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 1, "max": 3},
                    "entries": [
                        item_entry("minecraft:amethyst_shard", 12, 4, 12),
                        item_entry("minecraft:emerald", 6, 2, 5),
                        item_entry("minecraft:glowstone_dust", 9, 4, 10),
                        item_entry("minecraft:gold_ingot", 8, 3, 7),
                    ],
                },
            ],
        },
        "reliquary": {
            "type": "minecraft:chest",
            "random_sequence": LOOT_RELIQUARY,
            "pools": [
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                    "entries": [
                        item_entry("latexcraft:vulcanized_rubber", 12, 3, 8),
                        item_entry("latexcraft:rubber_steel_ingot", 10, 2, 6),
                        item_entry("latexcraft:latex_sheet", 10, 3, 8),
                        item_entry("latexcraft:latex_goo_ball", 10, 3, 7),
                        item_entry("latexcraft:steel_ring", 8, 2, 5),
                        item_entry("latexcraft:filter_cartridge", 6, 1, 2),
                        item_entry("latexcraft:chain_bolas", 5, 1, 3),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 1, "max": 3},
                    "entries": [
                        item_entry("latexcraft:latex_goo_trap", 8, 2, 5),
                        item_entry("latexcraft:pressure_goo_mine", 7, 1, 3),
                        item_entry("latexcraft:rose_neon_tube", 6, 2, 4),
                        item_entry("latexcraft:cyan_neon_tube", 6, 2, 4),
                        item_entry("latexcraft:violet_neon_tube", 6, 2, 4),
                        item_entry("latexcraft:latex_specimen_jar", 5, 1, 2),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 1, "max": 3},
                    "entries": [
                        item_entry("minecraft:iron_ingot", 10, 3, 8),
                        item_entry("minecraft:gold_ingot", 7, 2, 6),
                        item_entry("minecraft:cooked_beef", 9, 3, 7),
                        item_entry("minecraft:golden_carrot", 6, 2, 5),
                        item_entry("minecraft:torch", 9, 6, 14),
                    ],
                },
            ],
        },
    }


def pool_json(fallback: str, entries: list[tuple[str, int]]) -> dict[str, Any]:
    return {
        "fallback": fallback,
        "elements": [
            {
                "weight": w,
                "element": {
                    "element_type": "minecraft:single_pool_element",
                    "location": f"latexcraft:{STRUCT_ID}/{piece}",
                    "processors": {"processors": []},
                    "projection": "rigid",
                },
            }
            for piece, w in entries
        ],
    }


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
    return blocks


def main() -> None:
    valid_latex_blocks = load_valid_latex_blockstates()

    pieces: dict[str, PieceBuilder] = {
        "vault_central_treasury": build_vault_central_treasury(),
        "corridor_goo_trap_gauntlet": build_corridor_goo_trap_gauntlet(),
        "corridor_lever_lock_puzzle": build_corridor_lever_lock_puzzle(),
        "corridor_bouncer_chasm": build_corridor_bouncer_chasm(),
        "shrine_amethyst_crystal_sanctum": build_shrine_amethyst_crystal_sanctum(),
        "shrine_crimson_amber_reliquary": build_shrine_crimson_amber_reliquary(),
        "chamber_obsidian_puzzle_vault": build_chamber_obsidian_puzzle_vault(),
        "side_trap_crypt_alcove": build_side_trap_crypt_alcove(),
        "side_crystal_meditation_niche": build_side_crystal_meditation_niche(),
        "cap_sealed_obsidian_reliquary": build_cap_sealed_obsidian_reliquary(),
    }

    print(f"=== Validating {len(pieces)} sculpted Jigsaw pieces ===")
    for pname, pb in pieces.items():
        pb.validate_piece(valid_latex_blocks)
        n_chests = sum(1 for bid, _, _ in pb.grid.values() if bid == "minecraft:chest")
        n_spawners = sum(1 for bid, _, _ in pb.grid.values() if bid == "minecraft:spawner")
        n_jigs = sum(1 for bid, _, _ in pb.grid.values() if bid == "minecraft:jigsaw")
        print(f"  OK {pname:34s} {pb.sx:2d}x{pb.sy:2d}x{pb.sz:2d}  blocks={len(pb.grid):5d}  jigsaws={n_jigs}  chests={n_chests}  spawners={n_spawners}")

    print("=== Simulating Full 3D MC 26.4 Jigsaw Assembly (all 4 rotations x all piece variants) ===")
    corridors = ["corridor_goo_trap_gauntlet", "corridor_lever_lock_puzzle", "corridor_bouncer_chasm"]
    chambers = ["shrine_amethyst_crystal_sanctum", "shrine_crimson_amber_reliquary", "chamber_obsidian_puzzle_vault"]
    sides = ["side_trap_crypt_alcove", "side_crystal_meditation_niche"]
    combos_tested = 0
    for rot in range(4):
        for i in range(3):
            n_rooms, span, reach, total_ch = simulate_full_jigsaw_assembly(
                pieces, corridors[i], chambers[i], sides[i % 2], rot
            )
            combos_tested += 1
    print(f"  ALL {combos_tested} 3D Jigsaw assembly + walkability simulations PASSED: {n_rooms} rooms, span={span}, chests={reach}/{total_ch} reachable!")

    # Write all 10 .nbt templates
    out_struct_dir = DATA_ROOT / "structure" / STRUCT_ID
    out_struct_dir.mkdir(parents=True, exist_ok=True)
    for pname, pb in pieces.items():
        nbt_bytes = pb.to_nbt_bytes()
        (out_struct_dir / f"{pname}.nbt").write_bytes(nbt_bytes)

    # Write all 5 template_pool JSONs
    pool_dir = DATA_ROOT / "worldgen" / "template_pool" / STRUCT_ID
    caps_ref = f"latexcraft:{STRUCT_ID}/caps"
    write_json_lf(pool_dir / "start.json", pool_json("minecraft:empty", [("vault_central_treasury", 1)]))
    write_json_lf(pool_dir / "corridors.json", pool_json(caps_ref, [(c, 2) for c in corridors]))
    write_json_lf(pool_dir / "chambers.json", pool_json(caps_ref, [(c, 2) for c in chambers]))
    write_json_lf(pool_dir / "side_rooms.json", pool_json(caps_ref, [(s, 2) for s in sides]))
    write_json_lf(pool_dir / "caps.json", pool_json("minecraft:empty", [("cap_sealed_obsidian_reliquary", 1)]))

    # Write 12-biome has_structure tag JSON (preserves Audit68 cavern biome parity)
    write_json_lf(
        DATA_ROOT / "tags" / "worldgen" / "biome" / "has_structure" / f"{STRUCT_ID}.json",
        {"replace": False, "values": TEN_DIMENSION_BIOMES},
    )

    # Write worldgen/structure/mega_abyssal_labyrinth_vault.json (UNDERGROUND Y=12..38, 69x22x69!)
    write_json_lf(
        DATA_ROOT / "worldgen" / "structure" / f"{STRUCT_ID}.json",
        {
            "type": "minecraft:jigsaw",
            "biomes": f"#latexcraft:has_structure/{STRUCT_ID}",
            "dimension_padding": 4,
            "liquid_settings": "ignore_waterlogging",
            "max_distance_from_center": 80,
            "size": 3,
            "spawn_overrides": {
                "monster": {
                    "bounding_box": "full",
                    "spawns": [
                        {"type": "latexcraft:vulcanized_juggernaut", "count": 1, "weight": 4},
                        {"type": "latexcraft:spire_sentinel", "count": 1, "weight": 5},
                        {"type": "latexcraft:abyssal_goo_hound", "count": 2, "weight": 6},
                        {"type": "latexcraft:latex_cultist", "count": 2, "weight": 5},
                        {"type": "latexcraft:goo_slime_stalker", "count": 2, "weight": 6},
                    ],
                }
            },
            "start_height": {
                "type": "minecraft:uniform",
                "min_inclusive": {"absolute": 13},
                "max_inclusive": {"absolute": 15},
            },
            "start_pool": f"latexcraft:{STRUCT_ID}/start",
            "step": "underground_structures",
            "terrain_adaptation": "encapsulate",
            "use_expansion_hack": False,
        },
    )

    # Write all 3 dedicated MC 26.4 chest loot tables under chests/mega_abyssal_labyrinth_vault/
    loot_dir = DATA_ROOT / "loot_table" / "chests" / STRUCT_ID
    for lt_name, lt_obj in build_loot_tables().items():
        write_json_lf(loot_dir / f"{lt_name}.json", lt_obj)

    print("SUCCESS: Generated all 10 .nbt templates, 5 template pools, structure JSON, 10-biome tag, and 3 loot tables!")


if __name__ == "__main__":
    main()
