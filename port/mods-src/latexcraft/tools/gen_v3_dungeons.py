#!/usr/bin/env python3
"""
Deterministic MC 26.4 Multi-Tier Underground Dungeons & Subterranean Labyrinths Generator
for LatexCraft V3 Wave 2 (`lc2-str-dungeons`).

Generates 6 rich, fully enclosed multi-room Jigsaw underground dungeons (`v3_str_dung_*`),
strictly placed underground (start_height in Y=-44..+18) with thick 2-block stone/masonry
floors, ceilings, and perimeter shells so natural caverns and aquifers never break rooms:

  1. v3_str_dung_fanatic_catacombs        (Y=-28..+4)   Sunken bone-and-latex labyrinth
  2. v3_str_dung_flooded_biolum_vault     (Y=-22..+14)  Submerged phosphor-brick sanctuary
  3. v3_str_dung_molten_crucible_mines    (Y=-36..-4)   Deep volcanic molten-latex mines
  4. v3_str_dung_abyssal_geode_prison     (Y=-30..+6)   Amethyst/prismatic geode prison
  5. v3_str_dung_containment_sublevel9    (Y=-20..+18)  Rubber-steel subterranean bunker
  6. v3_str_dung_deep_elastomer_reliquary (Y=-44..-16)  Deepest obsidian-aether reliquary

Each dungeon consists of 7 handcrafted Jigsaw .nbt pieces (42 unique .nbt files total)
wired across 5 template pools (start -> corridors -> chambers / side -> caps, with
universal fallback -> caps so no corridor can ever terminate open into raw rock):
  - start       (19x17x19): Multi-tier vaulted central hub + mezzanine + twin stairs + 4 portals
  - corridor_a  (11x13x11): Trap/hazard gauntlet passage (S in, N straight, W chiral-left branch)
  - corridor_b  (11x13x11): Split-level/puzzle/fluid-channel passage (S in, N straight, W branch)
  - chamber_a   (13x15x13): Grand multi-tier combat & spawner hall (S in, N to cap vault)
  - chamber_b   (13x15x13): Thematic treasury / mimic / ore / machine vault (S in, N to cap)
  - side_room   ( 9x11x 9): Quadrant side crypt / cell / alcove (S in)
  - cap_vault   ( 9x11x 9): Deep sealed reliquary / motherlode vault (S in, universal fallback)

Assembled dungeon span: 85x17x85 across 17 connected enclosed underground rooms per dungeon
(102 rooms across the 6 dungeons), verified mathematically for 0 overlaps, 0 floating blocks,
100% portal alignment, 4-rotation invariance, and 100% valid MC 26.4 NBT palettes & loot tables.
"""

from __future__ import annotations

import collections
import gzip
import io
import json
import pathlib
import re
import struct
import sys
from typing import Any

DATA_VERSION = 5136  # Minecraft 26.4 world_version
MOD_ID = "latexcraft"

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
MOD_ROOT = SCRIPT_DIR.parent
RES_ROOT = MOD_ROOT / "src" / "main" / "resources"
DATA_ROOT = RES_ROOT / "data" / MOD_ID
ASSETS_ROOT = RES_ROOT / "assets" / MOD_ID
STRUCT_DIR = DATA_ROOT / "structure"
POOL_DIR = DATA_ROOT / "worldgen" / "template_pool"
WG_STRUCT_DIR = DATA_ROOT / "worldgen" / "structure"
WG_SET_DIR = DATA_ROOT / "worldgen" / "structure_set"
HAS_STRUCT_DIR = DATA_ROOT / "tags" / "worldgen" / "biome" / "has_structure"
LOOT_CHEST_DIR = DATA_ROOT / "loot_table" / "chests"
FRAGMENT_PATH = SCRIPT_DIR / "v3_fragments" / "lc2_str_dungeons.json"

STRUCTURE_SET_ID = "v3_str_dungeons"
STRUCTURE_SET_SPACING = 42
STRUCTURE_SET_SEPARATION = 20
STRUCTURE_SET_SALT = 986412379  # Verified globally unique across all mods in config/cristellib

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


def write_json_no_bom(path: pathlib.Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


# ---------------------------------------------------------------------------
# Direction & Block Classification Constants
# ---------------------------------------------------------------------------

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
    "latexcraft:v3_struct_fluted_temple_column",
    "latexcraft:v3_struct_hazard_steel_girder",
    "latexcraft:v3_struct_citadel_reinforced_column",
    "latexcraft:v3_struct_abyssal_sanctuary_pillar",
    "latexcraft:v3_struct_caldera_arena_pillar",
    "latexcraft:vulcanized_basalt_pillar",
    "minecraft:bone_block",
}

BAR_BLOCKS = {
    "latexcraft:steel_prison_bars",
    "latexcraft:rubber_prison_bars",
    "latexcraft:latex_prison_bars",
    "minecraft:iron_bars",
}

WALL_BLOCKS = {
    "latexcraft:v3_struct_vulcanized_ashlar_wall",
    "latexcraft:v3_struct_temple_monolith_wall",
    "latexcraft:v3_struct_ribbed_bulkhead_wall",
    "latexcraft:v3_struct_sunken_phosphor_wall",
    "latexcraft:v3_struct_obsidian_fortress_wall",
    "latexcraft:vulcanized_basalt_wall",
}

AQUATIC_DECOR_BLOCKS = {
    "latexcraft:v3_decor_jelly_lantern",
    "latexcraft:v3_decor_abyssal_sonar_buoy",
    "latexcraft:v3_decor_sunken_anchor_pillar",
    "latexcraft:v3_decor_tide_brazier",
}

FLUID_BLOCKS = {
    "minecraft:water",
    "minecraft:lava",
    "latexcraft:molten_latex_block",
    "latexcraft:black_liquid_latex_block",
    "latexcraft:white_liquid_latex_block",
    "latexcraft:liquid_goo_block",
}

WALL_MOUNTED_DECOR = {
    "latexcraft:v3_decor_wall_sconce_molten",
    "latexcraft:v3_decor_wall_sconce_biolum",
    "latexcraft:v3_decor_pressure_gauge_panel",
    "latexcraft:v3_decor_vent_fan_louver",
    "latexcraft:v3_decor_emergency_shutoff_lever",
}

CEILING_HUNG_DECOR = {
    "latexcraft:v3_decor_chain_censer",
    "latexcraft:v3_decor_suspended_cage_lantern",
    "latexcraft:v3_decor_bone_rubber_chandelier",
    "latexcraft:v3_decor_hanging_hook_rack",
    "latexcraft:v3_decor_jelly_lantern",
}

NON_SOLID_FOR_CONNECTIONS = (
    {
        "minecraft:air",
        "minecraft:cave_air",
        "minecraft:void_air",
        "minecraft:structure_void",
        "minecraft:jigsaw",
        "minecraft:chest",
        "minecraft:spawner",
        "minecraft:iron_chain",
        "latexcraft:v3_decor_bulkhead_door",
        "latexcraft:v3_decor_industrial_floor_grate",
        "latexcraft:v3_struct_scorched_chrome_grating",
        "latexcraft:v3_decor_velvet_altar_carpet",
        "latexcraft:latex_goo_trap",
        "latexcraft:pressure_goo_mine",
    }
    | FLUID_BLOCKS
    | WALL_MOUNTED_DECOR
    | CEILING_HUNG_DECOR
)

# ---------------------------------------------------------------------------
# Strict PieceBuilder with Standardized Enclosed Vault Portal & Validators
# ---------------------------------------------------------------------------


class DungeonPieceBuilder:
    def __init__(
        self,
        name: str,
        sx: int,
        sy: int,
        sz: int,
        *,
        connector_id: str,
        interior_fluid: str | None = None,
    ):
        assert 1 <= sx <= 32 and 1 <= sy <= 32 and 1 <= sz <= 32, (
            f"[{name}] Dimensions ({sx}x{sy}x{sz}) exceed safe <=32x32x32 limit"
        )
        self.name = name
        self.sx = sx
        self.sy = sy
        self.sz = sz
        self.connector_id = connector_id
        self.interior_fluid = interior_fluid  # None -> "minecraft:air", "minecraft:water" for flooded dungeon
        self.grid: dict[tuple[int, int, int], tuple[str, dict[str, str], dict[str, NbtTag] | None]] = {}

    @property
    def wl(self) -> str:
        return "true" if self.interior_fluid == "minecraft:water" else "false"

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
            raise IndexError(f"[{self.name}] OOB ({x},{y},{z}) in ({self.sx},{self.sy},{self.sz})")
        if block_id == "latexcraft:vulcanized_basalt" and props and "axis" in props:
            raise ValueError(f"[{self.name}] Never put axis on plain vulcanized_basalt")
        if block_id == "minecraft:chain":
            raise ValueError(f"[{self.name}] Use minecraft:iron_chain in MC 26.4")
        if block_id in ("latexcraft:latex_tank_medium", "latexcraft:latex_tank_large", "latexcraft:latex_tank_giant"):
            raise ValueError(f"[{self.name}] Multi-column tanks forbidden in Jigsaw NBT")
        self.grid[(x, y, z)] = (block_id, dict(props) if props else {}, be_nbt)

    def get_id(self, x: int, y: int, z: int) -> str:
        e = self.grid.get((x, y, z))
        return e[0] if e else "minecraft:air"

    def get_entry(self, x: int, y: int, z: int):
        return self.grid.get((x, y, z))

    def clear(self, x: int, y: int, z: int) -> None:
        if self.interior_fluid == "minecraft:water":
            self.set(x, y, z, "minecraft:water", {"level": "0"})
        else:
            self.set(x, y, z, "minecraft:air")

    def air(self, x: int, y: int, z: int) -> None:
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

    def fill_interior(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> None:
        for y in range(min(y0, y1), max(y0, y1) + 1):
            for z in range(min(z0, z1), max(z0, z1) + 1):
                for x in range(min(x0, x1), max(x0, x1) + 1):
                    self.clear(x, y, z)

    def enclosed_shell(
        self,
        outer_shell: str,
        inner_wall: str,
        floor_block: str,
        ceiling_block: str,
        *,
        wall_accent: str | None = None,
    ) -> None:
        """
        Builds a rock-solid anti-cave enclosed shell:
          - y=0: outer_shell (foundation skirt)
          - y=1: floor_block (solid walking deck)
          - y=sy-2: ceiling_block (inner vaulted ceiling deck)
          - y=sy-1: outer_shell (anti-cave outer roof cap)
          - x=0, x=sx-1, z=0, z=sz-1 for y=1..sy-2: inner_wall (with optional subtle weathered bands)
          - interior: filled with air or water (for flooded dungeon)
        """
        self.fill(0, 0, 0, self.sx - 1, 0, self.sz - 1, outer_shell)
        self.fill(0, 1, 0, self.sx - 1, 1, self.sz - 1, floor_block)
        self.fill(0, self.sy - 2, 0, self.sx - 1, self.sy - 2, self.sz - 1, ceiling_block)
        self.fill(0, self.sy - 1, 0, self.sx - 1, self.sy - 1, self.sz - 1, outer_shell)
        self.fill_interior(1, 2, 1, self.sx - 2, self.sy - 3, self.sz - 2)

        for y in range(2, self.sy - 2):
            for z in range(self.sz):
                for x in range(self.sx):
                    if x in (0, self.sx - 1) or z in (0, self.sz - 1):
                        blk = inner_wall
                        if wall_accent and y == 3 and ((x + z) % 3 == 0):
                            blk = wall_accent
                        self.set(x, y, z, blk)

    def pillar(self, x: int, y0: int, y1: int, z: int, block_id: str) -> None:
        props = {"axis": "y"} if block_id in PILLAR_BLOCKS else None
        for y in range(min(y0, y1), max(y0, y1) + 1):
            self.set(x, y, z, block_id, props)

    def beam_x(self, x0: int, x1: int, y: int, z: int, block_id: str) -> None:
        props = {"axis": "x"} if block_id in PILLAR_BLOCKS else None
        for x in range(min(x0, x1), max(x0, x1) + 1):
            self.set(x, y, z, block_id, props)

    def beam_z(self, x: int, y: int, z0: int, z1: int, block_id: str) -> None:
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
        waterlogged: str | None = None,
    ) -> None:
        wl = self.wl if waterlogged is None else waterlogged
        self.set(x, y, z, block_id, {"facing": facing, "half": half, "shape": shape, "waterlogged": wl})

    def slab(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        slab_type: str = "bottom",
        waterlogged: str | None = None,
    ) -> None:
        wl = self.wl if waterlogged is None else waterlogged
        self.set(x, y, z, block_id, {"type": slab_type, "waterlogged": wl})

    def decor(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        facing: str = "north",
        mode: str = "1",
        waterlogged: str | None = None,
    ) -> None:
        wl = self.wl if waterlogged is None else waterlogged
        if block_id in AQUATIC_DECOR_BLOCKS:
            self.set(x, y, z, block_id, {"facing": facing, "mode": mode, "waterlogged": wl, "latex_fluid": "none"})
        elif block_id == "latexcraft:v3_decor_emergency_shutoff_lever":
            self.set(x, y, z, block_id, {"facing": facing, "powered": "false", "waterlogged": wl})
        else:
            self.set(x, y, z, block_id, {"facing": facing, "mode": mode, "waterlogged": wl})

    def bulkhead_door(
        self,
        x: int,
        y: int,
        z: int,
        facing: str,
        hinge: str = "left",
        frame_block: str = "latexcraft:v3_struct_ribbed_bulkhead",
    ) -> None:
        """Places a properly framed 2-block bulkhead door with solid jambs, floor, and lintel."""
        common = {"facing": facing, "hinge": hinge, "open": "false", "powered": "false"}
        self.set(x, y, z, "latexcraft:v3_decor_bulkhead_door", {**common, "half": "lower"})
        self.set(x, y + 1, z, "latexcraft:v3_decor_bulkhead_door", {**common, "half": "upper"})
        self.set(x, y + 2, z, frame_block)
        if facing in ("north", "south"):
            for dx in (-1, 1):
                self.set(x + dx, y, z, frame_block)
                self.set(x + dx, y + 1, z, frame_block)
                self.set(x + dx, y + 2, z, frame_block)
        else:
            for dz in (-1, 1):
                self.set(x, y, z + dz, frame_block)
                self.set(x, y + 1, z + dz, frame_block)
                self.set(x, y + 2, z + dz, frame_block)

    def hanging_fixture(
        self,
        x: int,
        y_ceil: int,
        z: int,
        fixture_id: str,
        chain_len: int = 1,
        facing: str = "north",
        mode: str = "1",
    ) -> None:
        for i in range(1, chain_len + 1):
            self.set(x, y_ceil - i, z, "minecraft:iron_chain", {"axis": "y", "waterlogged": self.wl})
        self.decor(x, y_ceil - chain_len - 1, z, fixture_id, facing=facing, mode=mode)

    def gem_cluster(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        facing: str = "up",
    ) -> None:
        self.set(x, y, z, block_id, {"facing": facing, "waterlogged": self.wl, "latex_fluid": "none"})

    def aqua_flora(self, x: int, y: int, z: int, block_id: str) -> None:
        self.set(x, y, z, block_id, {"waterlogged": "true", "latex_fluid": "none"})

    def aqua_stacked(self, x: int, y_bot: int, z: int, block_id: str, height: int) -> None:
        for i in range(height):
            if height == 1:
                part = "single"
            elif i == 0:
                part = "bottom"
            elif i == height - 1:
                part = "top"
            else:
                part = "middle"
            self.set(x, y_bot + i, z, block_id, {"part": part, "waterlogged": "true", "latex_fluid": "none"})

    def hanging_vine(self, x: int, y_top: int, z: int, block_id: str, length: int) -> None:
        for i in range(length):
            if length == 1:
                part = "single"
            elif i == 0:
                part = "top"
            elif i == length - 1:
                part = "bottom"
            else:
                part = "middle"
            self.set(x, y_top - i, z, block_id, {"part": part, "waterlogged": self.wl, "latex_fluid": "none"})

    def pipe(self, x: int, y: int, z: int, pressurized: str = "true") -> None:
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
                "pressurized": pressurized,
                "waterlogged": self.wl,
            },
        )

    def chest(self, x: int, y: int, z: int, facing: str, loot_table: str) -> None:
        be = {"id": nbt_str("minecraft:chest"), "LootTable": nbt_str(loot_table)}
        self.set(x, y, z, "minecraft:chest", {"facing": facing, "type": "single", "waterlogged": self.wl}, be)

    def spawner(self, x: int, y: int, z: int, entity_id: str, spawn_count: int = 1, max_nearby: int = 3) -> None:
        assert 1 <= spawn_count <= 2 and 1 <= max_nearby <= 4
        ent = nbt_compound({"id": nbt_str(entity_id)})
        be = {
            "id": nbt_str("minecraft:mob_spawner"),
            "Delay": nbt_short(80),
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
        selection_priority: int = 0,
        placement_priority: int = 0,
    ) -> None:
        final_state = "minecraft:water" if self.interior_fluid == "minecraft:water" else "minecraft:air"
        be = {
            "id": nbt_str("minecraft:jigsaw"),
            "name": nbt_str(name),
            "target": nbt_str(target),
            "pool": nbt_str(pool),
            "final_state": nbt_str(final_state),
            "joint": nbt_str("aligned"),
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
        frame_pillar: str,
        frame_trim: str,
        floor_block: str,
        stair_block: str,
        slab_block: str,
    ) -> None:
        """
        Carves a standardized 5-wide x 5-tall vaulted archway on `edge` centered at `mid`.
        Floor deck is y=1, clear walkthrough is lat in [-1..+1], y=2..4 (with lat=0 y=5 crown),
        Jigsaw connector at (edge, y=2, mid) facing outward.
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

        corbel_neg, corbel_pos = ("north", "south") if edge in ("west", "east") else ("west", "east")

        # Solid threshold floor
        for lat in range(-2, 3):
            self.set(*pt(lat, 1), floor_block)

        # Flanking jamb pillars at lat = -2, +2
        for lat in (-2, 2):
            for y in range(2, 6):
                props = {"axis": "y"} if frame_pillar in PILLAR_BLOCKS else None
                self.set(*pt(lat, y), frame_pillar, props)
            self.set(*pt(lat, 6), frame_trim)

        # Open 3-wide archway (y=2..4), corbelled crown at y=5, lintel at y=6
        for lat in (-1, 0, 1):
            for y in range(2, 5):
                self.clear(*pt(lat, y))
        self.clear(*pt(0, 5))
        self.stair(*pt(-1, 5), stair_block, corbel_neg, half="top")
        self.stair(*pt(1, 5), stair_block, corbel_pos, half="top")
        self.slab(*pt(0, 6), slab_block, "top")
        self.set(*pt(-1, 6), frame_trim)
        self.set(*pt(1, 6), frame_trim)

        jx, jy, jz = pt(0, 2)
        if incoming:
            self.jigsaw(
                jx, jy, jz, edge,
                name=self.connector_id,
                target="minecraft:empty",
                pool="minecraft:empty",
            )
        else:
            self.jigsaw(
                jx, jy, jz, edge,
                name="minecraft:empty",
                target=self.connector_id,
                pool=pool,
                selection_priority=priority,
                placement_priority=priority,
            )

    def _connects_bar(self, x: int, y: int, z: int) -> bool:
        if not self.in_bounds(x, y, z):
            return False
        bid = self.get_id(x, y, z)
        if bid in BAR_BLOCKS or bid in WALL_BLOCKS:
            return True
        if bid in NON_SOLID_FOR_CONNECTIONS:
            return False
        if bid.endswith("_stairs") or bid.endswith("_slab") or bid.startswith("latexcraft:v3_decor_") or bid.startswith("latexcraft:v3_flora_") or bid.startswith("latexcraft:v3_geo_gem_") or bid.startswith("latexcraft:v3_geo_spire_"):
            return False
        return True

    def _connects_pipe(self, x: int, y: int, z: int) -> bool:
        if not self.in_bounds(x, y, z):
            return False
        bid = self.get_id(x, y, z)
        if bid in (
            "latexcraft:v3_decor_pressurized_pipe",
            "latexcraft:v3_decor_pressurized_pipe_straight",
            "latexcraft:v3_decor_pressurized_pipe_elbow",
            "latexcraft:v3_decor_pressurized_pipe_valve",
            "latexcraft:v3_decor_fluid_manifold_hub",
            "latexcraft:v3_decor_specimen_tube",
            "latexcraft:industrial_vulcanizer",
            "latexcraft:polymer_extruder",
            "latexcraft:polymer_centrifuge",
            "latexcraft:steel_rubber_laminator",
            "latexcraft:molten_latex_foundry",
        ):
            return True
        # Also anchor neatly into solid bulkhead walls/ceilings/floors
        if bid.startswith("latexcraft:v3_struct_") and not bid.endswith(("_stairs", "_slab", "_wall", "_grating")):
            return True
        return False

    def solve_connections(self) -> None:
        updates = []
        for (x, y, z), (bid, props, be) in self.grid.items():
            if bid in BAR_BLOCKS:
                new_props = {
                    "north": "true" if self._connects_bar(x, y, z - 1) else "false",
                    "south": "true" if self._connects_bar(x, y, z + 1) else "false",
                    "east": "true" if self._connects_bar(x + 1, y, z) else "false",
                    "west": "true" if self._connects_bar(x - 1, y, z) else "false",
                    "waterlogged": props.get("waterlogged", self.wl),
                }
                updates.append(((x, y, z), bid, new_props, be))
            elif bid in WALL_BLOCKS:
                n = self._connects_bar(x, y, z - 1)
                s = self._connects_bar(x, y, z + 1)
                e = self._connects_bar(x + 1, y, z)
                w = self._connects_bar(x - 1, y, z)
                above = self.get_id(x, y + 1, z) not in ("minecraft:air", "minecraft:water")
                straight_ns = n and s and not e and not w
                straight_ew = e and w and not n and not s
                up = above or (not straight_ns and not straight_ew)
                new_props = {
                    "north": "low" if n else "none",
                    "south": "low" if s else "none",
                    "east": "low" if e else "none",
                    "west": "low" if w else "none",
                    "up": "true" if up else "false",
                    "waterlogged": props.get("waterlogged", self.wl),
                }
                updates.append(((x, y, z), bid, new_props, be))
            elif bid == "latexcraft:v3_decor_pressurized_pipe":
                new_props = {
                    "north": "true" if self._connects_pipe(x, y, z - 1) else "false",
                    "south": "true" if self._connects_pipe(x, y, z + 1) else "false",
                    "east": "true" if self._connects_pipe(x + 1, y, z) else "false",
                    "west": "true" if self._connects_pipe(x - 1, y, z) else "false",
                    "up": "true" if self._connects_pipe(x, y + 1, z) else "false",
                    "down": "true" if self._connects_pipe(x, y - 1, z) else "false",
                    "pressurized": props.get("pressurized", "true"),
                    "waterlogged": props.get("waterlogged", self.wl),
                }
                updates.append(((x, y, z), bid, new_props, be))
        for pos, bid, new_props, be in updates:
            self.grid[pos] = (bid, new_props, be)

    def _is_solid_cube(self, x: int, y: int, z: int) -> bool:
        if not self.in_bounds(x, y, z):
            return False
        bid = self.get_id(x, y, z)
        if bid in NON_SOLID_FOR_CONNECTIONS or bid in BAR_BLOCKS or bid in WALL_BLOCKS:
            return False
        if bid.endswith(("_stairs", "_slab", "_grating", "_door")) or bid.startswith(("latexcraft:v3_decor_", "latexcraft:v3_flora_", "latexcraft:v3_geo_gem_", "latexcraft:v3_geo_spire_")):
            return False
        return True

    def validate(self, bs_catalog: dict[str, dict[str, set[str]]], valid_entities: set[str]) -> None:
        self.solve_connections()

        # 1. Verify every palette ID and property
        for (x, y, z), (bid, props, be) in self.grid.items():
            assert bid not in ("latexcraft:latex_tree_seeds", "latexcraft:latex_tree_sapling", "latexcraft:latex_tree_fruit_block")
            assert bid != "minecraft:chain"
            if bid.startswith("latexcraft:"):
                short = bid.split(":", 1)[1]
                assert short in bs_catalog, f"[{self.name}] Unknown latexcraft block '{bid}'"
                bs_props = bs_catalog[short]
                for pk, pv in props.items():
                    if pk == "waterlogged":
                        assert pv in ("true", "false"), f"[{self.name}] Bad waterlogged={pv} on {bid}"
                    elif pk == "latex_fluid":
                        assert pv in ("none", "black_latex", "white_latex", "liquid_goo"), f"[{self.name}] Bad latex_fluid={pv} on {bid}"
                    elif pk == "level" and bid in FLUID_BLOCKS:
                        assert pv == "0"
                    elif pk == "powered" and bid == "latexcraft:v3_decor_bulkhead_door":
                        assert pv in ("true", "false")
                    elif bid in WALL_BLOCKS and pk in ("north", "south", "east", "west", "up"):
                        continue
                    elif bid in BAR_BLOCKS and pk in ("north", "south", "east", "west"):
                        assert pv in ("true", "false")
                    elif bid == "latexcraft:v3_decor_pressurized_pipe" and pk in ("north", "south", "east", "west", "up", "down", "pressurized"):
                        assert pv in ("true", "false")
                    else:
                        assert pk in bs_props, f"[{self.name}] Invalid prop '{pk}' on {bid} (valid={sorted(bs_props)})"
                        assert pv in bs_props[pk], f"[{self.name}] Invalid val '{pv}' for {bid}.{pk} (valid={sorted(bs_props[pk])})"

            # Physical anchor assertions
            if bid in WALL_MOUNTED_DECOR:
                dx, dy, dz = DIR_DELTA[OPPOSITE_DIR[props["facing"]]]
                assert self._is_solid_cube(x + dx, y + dy, z + dz), (
                    f"[{self.name}] Wall prop {bid} at ({x},{y},{z}) facing={props['facing']} lacks solid backing (got {self.get_id(x+dx, y+dy, z+dz)})"
                )
            elif bid in CEILING_HUNG_DECOR:
                above = self.get_id(x, y + 1, z)
                assert above == "minecraft:iron_chain" or self._is_solid_cube(x, y + 1, z), (
                    f"[{self.name}] Ceiling prop {bid} at ({x},{y},{z}) floating below '{above}'"
                )
            elif bid == "minecraft:iron_chain":
                above = self.get_id(x, y + 1, z)
                assert above == "minecraft:iron_chain" or self._is_solid_cube(x, y + 1, z), (
                    f"[{self.name}] Floating chain at ({x},{y},{z}) below '{above}'"
                )
            elif bid == "minecraft:chest":
                assert self._is_solid_cube(x, y - 1, z), f"[{self.name}] Chest at ({x},{y},{z}) lacks full solid floor"
                above = self.get_id(x, y + 1, z)
                assert above in ("minecraft:air", "minecraft:water"), f"[{self.name}] Chest blocked above at ({x},{y},{z}) by {above}"
                assert be and "LootTable" in be
            elif bid == "minecraft:spawner":
                assert be and "SpawnData" in be
                ent_id = be["SpawnData"].value["entity"].value["id"].value
                assert ent_id in valid_entities, f"[{self.name}] Unrecognized spawner entity '{ent_id}'"
            elif bid == "latexcraft:v3_decor_bulkhead_door" and props.get("half") == "lower":
                up = self.get_entry(x, y + 1, z)
                assert up and up[0] == bid and up[1].get("half") == "upper"
                assert self._is_solid_cube(x, y - 1, z), f"[{self.name}] Door lacks solid floor at ({x},{y},{z})"
                assert self._is_solid_cube(x, y + 2, z), f"[{self.name}] Door lacks solid lintel at ({x},{y},{z})"
            elif bid in ("latexcraft:latex_goo_trap", "latexcraft:pressure_goo_mine"):
                assert self._is_solid_cube(x, y - 1, z), f"[{self.name}] Trap {bid} lacks solid floor at ({x},{y},{z})"

        # 2. 6-neighbor BFS from y=0 foundation skirt -> ZERO floating/disconnected blocks!
        structural = {
            pos
            for pos, (bid, _, _) in self.grid.items()
            if bid not in ("minecraft:air", "minecraft:cave_air", "minecraft:void_air", "minecraft:structure_void")
        }
        seeds = {pos for pos in structural if pos[1] == 0}
        assert len(seeds) >= self.sx * self.sz, f"[{self.name}] y=0 foundation skirt must be 100% solid ({len(seeds)} vs {self.sx*self.sz})"
        visited = set(seeds)
        q = collections.deque(seeds)
        while q:
            cx, cy, cz = q.popleft()
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                nb = (cx + dx, cy + dy, cz + dz)
                if nb in structural and nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        floating = structural - visited
        assert not floating, f"[{self.name}] Found {len(floating)} floating blocks: {list(floating)[:5]}"

        # 3. Verify enclosed roof (y = sy-1 100% solid!) so caves never break ceilings
        roof_solid = sum(1 for x in range(self.sx) for z in range(self.sz) if self._is_solid_cube(x, self.sy - 1, z))
        assert roof_solid == self.sx * self.sz, f"[{self.name}] Roof y={self.sy-1} not 100% solid ({roof_solid}/{self.sx*self.sz})"

    def to_nbt_bytes(self) -> bytes:
        palette_list: list[NbtTag] = []
        palette_idx: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}

        def get_pal(bid: str, props: dict[str, str]) -> int:
            key = (bid, tuple(sorted(props.items())))
            idx = palette_idx.get(key)
            if idx is not None:
                return idx
            entry: dict[str, NbtTag] = {"id": nbt_str(bid)}
            if props:
                entry["properties"] = nbt_compound({k: nbt_str(v) for k, v in sorted(props.items())})
            idx = len(palette_list)
            palette_list.append(nbt_compound(entry))
            palette_idx[key] = idx
            return idx

        block_tags: list[NbtTag] = []
        for y in range(self.sy):
            for z in range(self.sz):
                for x in range(self.sx):
                    entry = self.grid.get((x, y, z))
                    if entry is None:
                        continue
                    bid, props, be = entry
                    state_idx = get_pal(bid, props)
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
            "palette": nbt_list(TAG_COMPOUND, palette_list),
            "blocks": nbt_list(TAG_COMPOUND, block_tags),
            "entities": nbt_list(TAG_COMPOUND, []),
        }
        return gzip_deterministic(encode_nbt_root(root))

    def get_jigsaws(self) -> list[dict[str, Any]]:
        out = []
        for (x, y, z), (bid, props, be) in self.grid.items():
            if bid == "minecraft:jigsaw" and be:
                ori = props["orientation"]
                facing = ori.split("_", 1)[0]
                out.append({
                    "pos": (x, y, z),
                    "facing": facing,
                    "name": be["name"].value,
                    "target": be["target"].value,
                    "pool": be["pool"].value,
                    "priority": be["selection_priority"].value,
                })
        return out


# ---------------------------------------------------------------------------
# Shared Multi-Tier Room Helpers (Zero-Headroom-Clip Twin Stairs & Mezzanines)
# ---------------------------------------------------------------------------


def build_mezzanine_ring(
    b: DungeonPieceBuilder,
    *,
    deck_block: str,
    railing_block: str | None,
    pillar_block: str,
    stair_block: str,
    y_deck: int = 6,
) -> None:
    """
    Constructs a grand 2-tier mezzanine perimeter balcony around a 19x17x19 start hub
    at y=y_deck (leaving clear 3-block headroom below at y=2..5 AND 7-block vault above),
    reached via twin clean staircases along the SW and NE corners with full headroom!
    """
    sx, sz = b.sx, b.sz
    # Corner pilasters tucked cleanly in the 4 room corners so stair landings are 100% unobstructed
    for cx in (1, sx - 2):
        for cz in (1, sz - 2):
            b.pillar(cx, 2, b.sy - 3, cz, pillar_block)
    # Inner arcade columns at (±4 from center)
    for cx in (5, sx - 6):
        for cz in (5, sz - 6):
            b.pillar(cx, 2, b.sy - 3, cz, pillar_block)

    # Mezzanine balcony ring (2-wide perimeter ledge at x in [1..3, sx-4..sx-2] or z in [1..3, sz-4..sz-2])
    # Bridges cleanly ABOVE all 4 portals (portals end at y=6 lintel -> deck at y=7!)
    yd = y_deck
    for x in range(1, sx - 1):
        for z in (1, 2, 3, sz - 4, sz - 3, sz - 2):
            b.set(x, yd, z, deck_block)
    for z in range(1, sz - 1):
        for x in (1, 2, 3, sx - 4, sx - 3, sx - 2):
            b.set(x, yd, z, deck_block)

    # Guardrail along the inner mezzanine lip at y = yd + 1 (leave stair entry openings!)
    if railing_block:
        for x in range(4, sx - 4):
            if x not in (5, sx - 6):
                b.set(x, yd + 1, 3, railing_block, {"waterlogged": b.wl} if railing_block in WALL_BLOCKS or railing_block in BAR_BLOCKS else None)
                b.set(x, yd + 1, sz - 4, railing_block, {"waterlogged": b.wl} if railing_block in WALL_BLOCKS or railing_block in BAR_BLOCKS else None)
        for z in range(4, sz - 4):
            if z not in (5, sz - 6):
                b.set(3, yd + 1, z, railing_block, {"waterlogged": b.wl} if railing_block in WALL_BLOCKS or railing_block in BAR_BLOCKS else None)
                b.set(sx - 4, yd + 1, z, railing_block, {"waterlogged": b.wl} if railing_block in WALL_BLOCKS or railing_block in BAR_BLOCKS else None)

    # Twin clean 6-step staircases climbing from y=2 up to y=yd (yd=7 -> 6 steps: y=2..7)
    # Stair 1: West-South flight along x=2 climbing North -> South (z=11..16 ->Wait: avoid portal at z=7..11!)
    # Portals occupy lat in [7..11] on all 4 edges (mid=9, -2..+2 => 7..11).
    # So corners x in [1..5], z in [1..5] and x in [13..17], z in [13..17] are 100% portal-free!
    # Let's place Stair 1 along z=2, x=12..17? Wait: 6 steps needs x=12..17 (6 blocks: 12,13,14,15,16,17 -> reaches y=7 at x=17!).
    # Wait: x=17 is next to east wall (x=18), landing at x=17, z=2..3! Let's check x=12..16 (5 steps y=2..6, landing y=7 at x=17)!
    # Let's verify headroom: clear the mezzanine deck directly over the stairs (z=2, x=12..16) and land cleanly on (x=17, z=2..3)!
    # Better yet: yd = 6 (so portal lintel is y=6, mezzanine deck is y=6, 4 steps y=2..5 + step y=6 = 5 blocks long: x=12..16, landing at x=17!)
    # Wait: check clearance below portal lintel: portal is y=2..5 open, y=6 lintel. So deck at y=6 aligns FLUSH with portal lintels!
    # Let's verify stairs at z=2, x=12..16 climbing EAST (facing="east") from y=2 (x=12) to y=6 (x=16), landing at x=17, z=2..3!
    for step in range(5):  # step 0..4 => y = 2..6
        sx_pos = 12 + step
        sy_pos = 2 + step
        # Clear deck above stair so headroom is 100% open
        for cy in range(sy_pos + 1, yd + 4):
            b.clear(sx_pos, cy, 2)
        # Solid support under stair
        for cy in range(2, sy_pos):
            b.set(sx_pos, cy, 2, deck_block)
        b.stair(sx_pos, sy_pos, 2, stair_block, facing="east", half="bottom")
    # Also clear railing at stair arrival (x=16..17, z=3)
    for cx in (15, 16, 17):
        b.clear(cx, yd + 1, 3)

    # Stair 2 (opposite diagonal): along z=sz-3 (z=16), climbing WEST from x=6 down to x=2!
    for step in range(5):
        sx_pos = 6 - step
        sy_pos = 2 + step
        for cy in range(sy_pos + 1, yd + 4):
            b.clear(sx_pos, cy, sz - 3)
        for cy in range(2, sy_pos):
            b.set(sx_pos, cy, sz - 3, deck_block)
        b.stair(sx_pos, sy_pos, sz - 3, stair_block, facing="west", half="bottom")
    for cx in (1, 2, 3):
        b.clear(cx, yd + 1, sz - 4)


def build_chamber_upper_ledge(
    b: DungeonPieceBuilder,
    *,
    deck_block: str,
    pillar_block: str,
    stair_block: str,
    y_ledge: int = 5,
) -> None:
    """Adds clean twin raised side-gallery ledges & symmetric 4-step access stairs inside a 13x15x13 chamber."""
    # Corner pilasters tucked at outer corners so both stair landings stay 100% open
    for cx in (1, 11):
        for cz in (1, 11):
            b.pillar(cx, 2, b.sy - 3, cz, pillar_block)
    # East & West upper ledges at x=1..2 and x=10..11, z=3..9
    for z in range(3, 10):
        for x in (1, 2, 10, 11):
            b.set(x, y_ledge, z, deck_block)
    # Clean symmetric 4-step stairs on BOTH West (x=2) and East (x=10), z=9..6 climbing North to y=5
    for sx_pos in (2, 10):
        for step in range(4):
            sz_pos = 9 - step
            sy_pos = 2 + step
            for cy in range(sy_pos + 1, y_ledge + 4):
                b.clear(sx_pos, cy, sz_pos)
            for cy in range(2, sy_pos):
                b.set(sx_pos, cy, sz_pos, deck_block)
            b.stair(sx_pos, sy_pos, sz_pos, stair_block, facing="north", half="bottom")


# ---------------------------------------------------------------------------
# Dungeon 1: v3_str_dung_fanatic_catacombs (Bone-and-Latex Labyrinth)
# ---------------------------------------------------------------------------


def build_fanatic_catacombs() -> tuple[dict[str, DungeonPieceBuilder], dict[str, Any]]:
    slug = "v3_str_dung_fanatic_catacombs"
    conn = f"{MOD_ID}:{slug}_portal"
    lt_hall = f"{MOD_ID}:chests/{slug}_hall"
    lt_vault = f"{MOD_ID}:chests/{slug}_vault"
    pool_corr = f"{MOD_ID}:{slug}_corridors"
    pool_cham = f"{MOD_ID}:{slug}_chambers"
    pool_side = f"{MOD_ID}:{slug}_side"
    pool_caps = f"{MOD_ID}:{slug}_caps"

    ASHLAR = "latexcraft:v3_struct_vulcanized_ashlar_bricks"
    MONOLITH = "latexcraft:v3_struct_temple_monolith_block"
    RELIEF = "latexcraft:v3_struct_carved_fanatic_relief_bricks"
    CRACKED = "latexcraft:v3_struct_cracked_temple_bricks"
    WEATHERED = "latexcraft:v3_struct_weathered_temple_bricks"
    MOLTEN_BR = "latexcraft:v3_struct_molten_grouted_temple_bricks"
    COL = "latexcraft:v3_struct_fluted_temple_column"
    ARCH = "latexcraft:v3_struct_gothic_arch_trim"
    KEYSTONE = "latexcraft:v3_struct_chiseled_sovereign_keystone"
    FLOOR = "latexcraft:v3_struct_temple_flagstone_paving"
    STAIRS = "latexcraft:v3_struct_vulcanized_ashlar_stairs"
    SLAB = "latexcraft:v3_struct_vulcanized_ashlar_slab"
    WALL = "latexcraft:v3_struct_vulcanized_ashlar_wall"
    RUNE = "latexcraft:v3_struct_crimson_rune_tile"
    BONE = "minecraft:bone_block"
    BLATEX = "latexcraft:black_liquid_latex_block"

    portal_kw = dict(frame_pillar=COL, frame_trim=ARCH, floor_block=FLOOR, stair_block=STAIRS, slab_block=SLAB)
    pieces: dict[str, DungeonPieceBuilder] = {}

    # 1. START HUB (19x17x19): Sunken Ossuary Rotunda
    s = DungeonPieceBuilder(f"{slug}_start", 19, 17, 19, connector_id=conn)
    s.enclosed_shell(MONOLITH, ASHLAR, FLOOR, MONOLITH, wall_accent=RELIEF)
    build_mezzanine_ring(s, deck_block=ASHLAR, railing_block=WALL, pillar_block=COL, stair_block=STAIRS, y_deck=6)
    # Recessed ossuary bone-rib pillars along walls
    for z in (4, 14):
        s.set(0, 3, z, BONE, {"axis": "y"})
        s.set(0, 4, z, BONE, {"axis": "y"})
        s.set(18, 3, z, BONE, {"axis": "y"})
        s.set(18, 4, z, BONE, {"axis": "y"})
    # Central crimson rune dais & ritual offering basin
    s.fill(7, 1, 7, 11, 1, 11, RUNE)
    s.fill(8, 2, 8, 10, 2, 10, MONOLITH)
    s.set(9, 2, 9, KEYSTONE)
    s.decor(9, 3, 9, "latexcraft:v3_decor_ritual_offering_basin", "north", "2")
    for cx, cz in ((7, 7), (11, 7), (7, 11), (11, 11)):
        s.decor(cx, 2, cz, "latexcraft:v3_decor_obsidian_brazier_crimson", "north", "1")
    # Velvet altar carpets radiating from dais toward all 4 portals
    for d in (4, 5, 6):
        s.decor(9, 2, d, "latexcraft:v3_decor_velvet_altar_carpet", "north", "1")
        s.decor(9, 2, 18 - d, "latexcraft:v3_decor_velvet_altar_carpet", "south", "1")
        s.decor(d, 2, 9, "latexcraft:v3_decor_velvet_altar_carpet", "west", "1")
        s.decor(18 - d, 2, 9, "latexcraft:v3_decor_velvet_altar_carpet", "east", "1")
    # Grand hanging bone-rubber chandelier & 4 corner chain-censers from ceiling y=15
    s.hanging_fixture(9, 15, 9, "latexcraft:v3_decor_bone_rubber_chandelier", chain_len=3, facing="north", mode="1")
    for cx, cz in ((6, 6), (12, 6), (6, 12), (12, 12)):
        s.hanging_fixture(cx, 15, cz, "latexcraft:v3_decor_chain_censer", chain_len=2, facing="north", mode="1")
    # Upper mezzanine shrines, fanatic effigies & chests (y=7)
    s.decor(9, 7, 1, "latexcraft:v3_decor_fanatic_effigy_statue", "south", "1")
    s.decor(9, 7, 17, "latexcraft:v3_decor_ornate_temple_lectern", "north", "1")
    s.decor(1, 7, 9, "latexcraft:v3_decor_fanatic_banner_totem", "east", "1")
    s.decor(17, 7, 9, "latexcraft:v3_decor_fanatic_banner_totem", "west", "1")
    s.chest(2, 7, 1, "south", lt_hall)
    s.chest(16, 7, 17, "north", lt_hall)
    s.chest(1, 7, 15, "east", lt_vault)
    s.chest(17, 7, 4, "west", lt_vault)
    # Wall sconces on upper walls
    for x in (6, 12):
        s.decor(x, 10, 1, "latexcraft:v3_decor_wall_sconce_molten", "south", "1")
        s.decor(x, 10, 17, "latexcraft:v3_decor_wall_sconce_molten", "north", "1")
    # 2 Fanatic spawners tucked on lower flanks
    s.spawner(4, 2, 4, "latexcraft:v3_fanatic_acolyte", spawn_count=1, max_nearby=3)
    s.spawner(14, 2, 14, "latexcraft:v3_fanatic_chorister", spawn_count=1, max_nearby=2)
    # 4 Outgoing cardinal portals
    for edge in ("north", "south", "east", "west"):
        s.carve_portal(edge, 9, incoming=False, pool=pool_corr, priority=10, **portal_kw)
    pieces["start"] = s

    # 2. CORRIDOR A (11x13x11): Censer & Snare Nave
    ca = DungeonPieceBuilder(f"{slug}_corridor_a", 11, 13, 11, connector_id=conn)
    ca.enclosed_shell(MONOLITH, ASHLAR, FLOOR, MONOLITH, wall_accent=CRACKED)
    for z in (2, 5, 8):
        ca.pillar(1, 2, 10, z, COL)
        ca.pillar(9, 2, 10, z, COL)
        ca.beam_x(2, 8, 10, z, ARCH)
    # Bone ossuary stacks on east wall
    for y in (2, 3, 4):
        ca.set(9, y, 4, BONE, {"axis": "y"})
        ca.set(9, y, 6, BONE, {"axis": "y"})
    # Floor goo-traps flanking central runner
    for z in (3, 7):
        ca.set(4, 2, z, "latexcraft:latex_goo_trap", {"temporary": "false"})
        ca.set(6, 2, z, "latexcraft:latex_goo_trap", {"temporary": "false"})
    ca.set(5, 1, 5, RUNE)
    ca.hanging_fixture(5, 11, 3, "latexcraft:v3_decor_chain_censer", chain_len=2, facing="north", mode="1")
    ca.hanging_fixture(5, 11, 7, "latexcraft:v3_decor_chain_censer", chain_len=2, facing="south", mode="1")
    ca.decor(9, 4, 3, "latexcraft:v3_decor_wall_sconce_molten", "west", "1")
    ca.decor(9, 4, 7, "latexcraft:v3_decor_wall_sconce_molten", "west", "1")
    ca.carve_portal("south", 5, incoming=True, **portal_kw)
    ca.carve_portal("north", 5, incoming=False, pool=pool_cham, priority=8, **portal_kw)
    ca.carve_portal("west", 5, incoming=False, pool=pool_side, priority=5, **portal_kw)
    pieces["corridor_a"] = ca

    # 3. CORRIDOR B (11x13x11): Black-Latex Libation Trench
    cb = DungeonPieceBuilder(f"{slug}_corridor_b", 11, 13, 11, connector_id=conn)
    cb.enclosed_shell(MONOLITH, WEATHERED, FLOOR, MONOLITH, wall_accent=RELIEF)
    # Recessed black-latex channels at x=2 and x=8 (below walking bridge!)
    for z in range(2, 9):
        cb.set(2, 1, z, BLATEX, {"level": "0"})
        cb.set(8, 1, z, BLATEX, {"level": "0"})
    cb.fill(4, 1, 1, 6, 1, 9, FLOOR)
    cb.fill(1, 1, 4, 9, 1, 6, FLOOR)
    cb.decor(3, 2, 2, "latexcraft:v3_decor_obsidian_brazier_black", "east", "1")
    cb.decor(7, 2, 8, "latexcraft:v3_decor_obsidian_brazier_crimson", "west", "1")
    cb.decor(9, 2, 2, "latexcraft:v3_decor_fanatic_banner_totem", "west", "1")
    cb.decor(9, 2, 8, "latexcraft:v3_decor_fanatic_banner_totem", "west", "1")
    cb.hanging_fixture(5, 11, 5, "latexcraft:v3_decor_bone_rubber_chandelier", chain_len=2, facing="north", mode="1")
    cb.carve_portal("south", 5, incoming=True, **portal_kw)
    cb.carve_portal("north", 5, incoming=False, pool=pool_cham, priority=8, **portal_kw)
    cb.carve_portal("west", 5, incoming=False, pool=pool_side, priority=5, **portal_kw)
    pieces["corridor_b"] = cb

    # 4. CHAMBER A (13x15x13): Zealot Choir Ossuary
    cha = DungeonPieceBuilder(f"{slug}_chamber_a", 13, 15, 13, connector_id=conn)
    cha.enclosed_shell(MONOLITH, ASHLAR, FLOOR, MONOLITH, wall_accent=RELIEF)
    build_chamber_upper_ledge(cha, deck_block=ASHLAR, pillar_block=COL, stair_block=STAIRS, y_ledge=5)
    cha.fill(5, 1, 5, 7, 1, 7, RUNE)
    cha.decor(6, 2, 6, "latexcraft:v3_decor_ornate_temple_lectern", "south", "1")
    cha.decor(3, 2, 3, "latexcraft:v3_decor_fanatic_effigy_statue", "east", "1")
    cha.decor(9, 2, 3, "latexcraft:v3_decor_fanatic_effigy_statue", "west", "1")
    cha.decor(3, 2, 9, "latexcraft:v3_decor_obsidian_brazier_crimson", "east", "1")
    cha.decor(9, 2, 9, "latexcraft:v3_decor_obsidian_brazier_crimson", "west", "1")
    cha.hanging_fixture(6, 13, 6, "latexcraft:v3_decor_bone_rubber_chandelier", chain_len=2, facing="north", mode="1")
    cha.decor(1, 6, 6, "latexcraft:v3_decor_fanatic_banner_totem", "east", "1")
    cha.chest(1, 6, 4, "east", lt_hall)
    cha.chest(11, 6, 4, "west", lt_hall)
    cha.spawner(4, 2, 6, "latexcraft:v3_fanatic_flagellant", spawn_count=1, max_nearby=3)
    cha.spawner(8, 2, 6, "latexcraft:v3_fanatic_cenobite_warden", spawn_count=1, max_nearby=2)
    cha.carve_portal("south", 6, incoming=True, **portal_kw)
    cha.carve_portal("north", 6, incoming=False, pool=pool_caps, priority=4, **portal_kw)
    pieces["chamber_a"] = cha

    # 5. CHAMBER B (13x15x13): Relic Sarcophagus Crypt
    chb = DungeonPieceBuilder(f"{slug}_chamber_b", 13, 15, 13, connector_id=conn)
    chb.enclosed_shell(MONOLITH, MOLTEN_BR, FLOOR, MONOLITH, wall_accent=CRACKED)
    for cx in (3, 9):
        for cz in (3, 9):
            chb.pillar(cx, 2, 12, cz, COL)
    # Bone crypt alcoves along east/west walls
    for z in (4, 6, 8):
        chb.set(1, 2, z, BONE, {"axis": "x"})
        chb.set(1, 4, z, BONE, {"axis": "x"})
        chb.set(11, 2, z, BONE, {"axis": "x"})
        chb.set(11, 4, z, BONE, {"axis": "x"})
    # Central raised sarcophagus plinth
    chb.fill(5, 2, 5, 7, 2, 7, MONOLITH)
    chb.set(6, 2, 6, KEYSTONE)
    chb.decor(6, 3, 6, "latexcraft:v3_decor_cracked_vault_lockbox", "south", "1")
    chb.hanging_fixture(6, 13, 4, "latexcraft:v3_decor_chain_censer", chain_len=2, facing="south", mode="1")
    chb.hanging_fixture(6, 13, 8, "latexcraft:v3_decor_chain_censer", chain_len=2, facing="north", mode="1")
    chb.chest(2, 2, 2, "south", lt_vault)
    chb.chest(10, 2, 2, "south", lt_vault)
    chb.decor(1, 5, 3, "latexcraft:v3_decor_wall_sconce_molten", "east", "1")
    chb.decor(11, 5, 9, "latexcraft:v3_decor_wall_sconce_molten", "west", "1")
    chb.spawner(6, 2, 9, "latexcraft:latex_cultist", spawn_count=1, max_nearby=3)
    chb.carve_portal("south", 6, incoming=True, **portal_kw)
    chb.carve_portal("north", 6, incoming=False, pool=pool_caps, priority=4, **portal_kw)
    pieces["chamber_b"] = chb

    # 6. SIDE ROOM (9x11x9): Bone Reliquary Niche
    sr = DungeonPieceBuilder(f"{slug}_side_room", 9, 11, 9, connector_id=conn)
    sr.enclosed_shell(MONOLITH, ASHLAR, FLOOR, MONOLITH, wall_accent=RELIEF)
    for y in (2, 3, 4):
        sr.set(1, y, 2, BONE, {"axis": "y"})
        sr.set(7, y, 2, BONE, {"axis": "y"})
    sr.decor(4, 2, 2, "latexcraft:v3_decor_fanatic_effigy_statue", "south", "1")
    sr.decor(2, 2, 4, "latexcraft:v3_decor_obsidian_brazier_crimson", "east", "1")
    sr.decor(6, 2, 4, "latexcraft:v3_decor_obsidian_brazier_black", "west", "1")
    sr.chest(4, 2, 1, "south", lt_hall)
    sr.hanging_fixture(4, 9, 4, "latexcraft:v3_decor_chain_censer", chain_len=1, facing="south", mode="1")
    sr.carve_portal("south", 4, incoming=True, **portal_kw)
    pieces["side_room"] = sr

    # 7. CAP VAULT (9x11x9): High Zealot Relic Crypt (universal fallback)
    cv = DungeonPieceBuilder(f"{slug}_cap_vault", 9, 11, 9, connector_id=conn)
    cv.enclosed_shell(MONOLITH, MOLTEN_BR, FLOOR, MONOLITH, wall_accent=RELIEF)
    cv.fill(3, 1, 2, 5, 1, 5, RUNE)
    cv.decor(4, 2, 4, "latexcraft:v3_decor_velvet_altar_carpet", "south", "1")
    cv.decor(4, 2, 2, "latexcraft:v3_decor_emissive_rune_pedestal", "south", "2")
    cv.chest(2, 2, 1, "south", lt_vault)
    cv.chest(6, 2, 1, "south", lt_vault)
    cv.decor(1, 4, 4, "latexcraft:v3_decor_wall_sconce_molten", "east", "1")
    cv.decor(7, 4, 4, "latexcraft:v3_decor_wall_sconce_molten", "west", "1")
    cv.hanging_fixture(4, 9, 3, "latexcraft:v3_decor_suspended_cage_lantern", chain_len=1, facing="south", mode="1")
    cv.carve_portal("south", 4, incoming=True, **portal_kw)
    pieces["cap_vault"] = cv

    meta = {
        "slug": slug,
        "en_name": "Fanatic Catacombs",
        "it_name": "Catacombe dei Fanatici del Lattice",
        "y_min": -28,
        "y_max": 4,
        "biomes": [
            "latexcraft:v3_cave_sunken_fanatic_catacombs",
            "latexcraft:v3_cave_obsidian_root_tunnels",
            "latexcraft:v3_cave_abyssal_geode_labyrinth",
            "latexcraft:v3_cave_deep_elastomer_core",
            "latexcraft:v3_cave_vulcanized_dripstone_chasm",
            "latexcraft:v3_cave_hanging_tendril_caverns",
            "latexcraft:v3_cave_spore_lantern_hollows",
            "latexcraft:v3_cave_molten_latex_magma_vault",
            "latexcraft:v3_cave_flooded_biolum_grotto",
            "latexcraft:v3_cave_liquid_white_aquifers",
            "latexcraft:bioluminescent_geode_caverns",
            "latexcraft:obsidian_magma_abyss",
            "latexcraft:v3_crys_fanatic_cathedral_wastes",
            "latexcraft:crimson_resin_grottos",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:v3_fanatic_acolyte", "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}, "weight": 10},
                    {"type": "latexcraft:v3_fanatic_flagellant", "count": 1, "weight": 7},
                    {"type": "latexcraft:v3_fanatic_chorister", "count": 1, "weight": 6},
                    {"type": "latexcraft:v3_fanatic_cenobite_warden", "count": 1, "weight": 4},
                    {"type": "latexcraft:latex_cultist", "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}, "weight": 6},
                ],
            }
        },
        "loot_tables": {
            f"{slug}_hall": {
                "pools": [
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:cinnabar_crystal", "weight": 12, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "latexcraft:obsidian_quartz_shard", "weight": 11, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 6}}},
                            {"type": "minecraft:item", "name": "latexcraft:vulcanized_rubber", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 4, "max": 9}}},
                            {"type": "minecraft:item", "name": "latexcraft:rubber_steel_ingot", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "minecraft:bone", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 4, "max": 10}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:v3_decor_obsidian_brazier_crimson", "weight": 7},
                            {"type": "minecraft:item", "name": "latexcraft:v3_decor_chain_censer", "weight": 7},
                            {"type": "minecraft:item", "name": "latexcraft:cinnabar_dust", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 6}}},
                            {"type": "minecraft:item", "name": "latexcraft:black_liquid_latex_bucket", "weight": 6},
                            {"type": "minecraft:item", "name": "minecraft:gold_ingot", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 7}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:elixir_velvet_swiftness", "weight": 6},
                            {"type": "minecraft:item", "name": "minecraft:golden_apple", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 2}}},
                            {"type": "minecraft:item", "name": "minecraft:diamond", "weight": 6, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                        ],
                    },
                ]
            },
            f"{slug}_vault": {
                "pools": [
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:cult_goo_glaive", "weight": 6},
                            {"type": "minecraft:item", "name": "latexcraft:rubber_steel_blade", "weight": 6},
                            {"type": "minecraft:item", "name": "latexcraft:tactical_gas_mask", "weight": 5},
                            {"type": "minecraft:item", "name": "latexcraft:obsidian_relic_pedestal", "weight": 5},
                            {"type": "minecraft:item", "name": "latexcraft:music_disc_eclipse_pantheon", "weight": 4},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:cinnabar_crystal", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 4, "max": 8}}},
                            {"type": "minecraft:item", "name": "latexcraft:polished_obsidian_quartz", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 7}}},
                            {"type": "minecraft:item", "name": "latexcraft:processed_latex_orb", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 4}}},
                            {"type": "minecraft:item", "name": "latexcraft:infusion_chamber_relic_matrix", "weight": 6, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 2}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "minecraft:diamond", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "minecraft:netherite_scrap", "weight": 3, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 2}}},
                            {"type": "minecraft:item", "name": "minecraft:golden_apple", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "minecraft:enchanted_golden_apple", "weight": 1},
                        ],
                    },
                ]
            },
        },
    }
    return pieces, meta


# ---------------------------------------------------------------------------
# Dungeon 2: v3_str_dung_flooded_biolum_vault (Submerged Phosphor Vault)
# ---------------------------------------------------------------------------


def build_flooded_biolum_vault() -> tuple[dict[str, DungeonPieceBuilder], dict[str, Any]]:
    slug = "v3_str_dung_flooded_biolum_vault"
    conn = f"{MOD_ID}:{slug}_portal"
    lt_hall = f"{MOD_ID}:chests/{slug}_hall"
    lt_vault = f"{MOD_ID}:chests/{slug}_vault"
    pool_corr = f"{MOD_ID}:{slug}_corridors"
    pool_cham = f"{MOD_ID}:{slug}_chambers"
    pool_side = f"{MOD_ID}:{slug}_side"
    pool_caps = f"{MOD_ID}:{slug}_caps"

    PHOS_BR = "latexcraft:v3_struct_sunken_phosphor_bricks"
    CORAL_M = "latexcraft:v3_struct_coral_veined_masonry"
    OPAL = "latexcraft:v3_struct_opalescent_tile"
    DOME_GL = "latexcraft:v3_struct_abyssal_dome_glass"
    MOSAIC = "latexcraft:v3_struct_luminous_mosaic_floor"
    PILLAR = "latexcraft:v3_struct_abyssal_sanctuary_pillar"
    STAIRS = "latexcraft:v3_struct_sunken_phosphor_stairs"
    SLAB = "latexcraft:v3_struct_sunken_phosphor_slab"
    WALL = "latexcraft:v3_struct_sunken_phosphor_wall"
    ABY_ROCK = "latexcraft:v3_geo_rock_abyssal_stone"
    PHOS_BLK = "latexcraft:phosphor_latexite_block"
    PHOS_CL_L = "latexcraft:v3_geo_gem_phosphor_cluster_large"
    PHOS_CL_M = "latexcraft:v3_geo_gem_phosphor_cluster_medium"

    portal_kw = dict(frame_pillar=PILLAR, frame_trim=CORAL_M, floor_block=MOSAIC, stair_block=STAIRS, slab_block=SLAB)
    pieces: dict[str, DungeonPieceBuilder] = {}

    # 1. START HUB (19x17x19): Submerged Phosphor Rotunda
    s = DungeonPieceBuilder(f"{slug}_start", 19, 17, 19, connector_id=conn, interior_fluid="minecraft:water")
    s.enclosed_shell(ABY_ROCK, PHOS_BR, MOSAIC, PHOS_BR, wall_accent=CORAL_M)
    build_mezzanine_ring(s, deck_block=OPAL, railing_block=WALL, pillar_block=PILLAR, stair_block=STAIRS, y_deck=6)
    # Central submerged sonar altar & dome glass lantern crown
    s.fill(7, 1, 7, 11, 1, 11, OPAL)
    s.fill(8, 2, 8, 10, 2, 10, PHOS_BR)
    s.set(9, 2, 9, PHOS_BLK)
    s.decor(9, 3, 9, "latexcraft:v3_decor_abyssal_sonar_buoy", "north", "2")
    for cx, cz in ((7, 7), (11, 7), (7, 11), (11, 11)):
        s.decor(cx, 2, cz, "latexcraft:v3_decor_tide_brazier", "north", "1")
    # Lush glowing aquatic flora around the flooded lower sanctuary
    for x, z in ((6, 4), (12, 4), (6, 14), (12, 14)):
        s.aqua_stacked(x, 2, z, "latexcraft:v3_flora_aqua_neon_kelp", 3)
    for x, z in ((4, 6), (14, 6), (4, 12), (14, 12)):
        s.aqua_stacked(x, 2, z, "latexcraft:v3_flora_aqua_phosphor_sea_fan", 2)
    s.aqua_flora(7, 2, 6, "latexcraft:v3_flora_aqua_abyssal_anemone")
    s.aqua_flora(11, 2, 12, "latexcraft:v3_flora_aqua_glowing_coral_branch")
    s.aqua_flora(11, 2, 6, "latexcraft:v3_flora_aqua_jelly_bloom")
    s.aqua_flora(7, 2, 12, "latexcraft:v3_flora_aqua_star_polyp_mat")
    # Suspended glowing jelly-lanterns from ceiling
    s.hanging_fixture(9, 15, 9, "latexcraft:v3_decor_jelly_lantern", chain_len=3, facing="north", mode="1")
    for cx, cz in ((6, 6), (12, 6), (6, 12), (12, 12)):
        s.hanging_fixture(cx, 15, cz, "latexcraft:v3_decor_jelly_lantern", chain_len=2, facing="north", mode="1")
    # Upper gallery sunken chests & anchor pillars
    s.decor(9, 7, 1, "latexcraft:v3_decor_sunken_anchor_pillar", "south", "1")
    s.decor(9, 7, 17, "latexcraft:v3_decor_sunken_anchor_pillar", "north", "1")
    s.chest(2, 7, 1, "south", lt_hall)
    s.chest(16, 7, 17, "north", lt_hall)
    s.chest(1, 7, 15, "east", lt_vault)
    s.chest(17, 7, 4, "west", lt_vault)
    # Bioluminescent wall sconces (waterlogged)
    for x in (6, 12):
        s.decor(x, 10, 1, "latexcraft:v3_decor_wall_sconce_biolum", "south", "1")
        s.decor(x, 10, 17, "latexcraft:v3_decor_wall_sconce_biolum", "north", "1")
    # 2 submerged spawners
    s.spawner(4, 2, 4, "latexcraft:v3_trench_lantern_squid", spawn_count=1, max_nearby=3)
    s.spawner(14, 2, 14, "latexcraft:v3_abyssal_angler_eel", spawn_count=1, max_nearby=2)
    for edge in ("north", "south", "east", "west"):
        s.carve_portal(edge, 9, incoming=False, pool=pool_corr, priority=10, **portal_kw)
    pieces["start"] = s

    # 2. CORRIDOR A (11x13x11): Neon Kelp Flood-Tunnel
    ca = DungeonPieceBuilder(f"{slug}_corridor_a", 11, 13, 11, connector_id=conn, interior_fluid="minecraft:water")
    ca.enclosed_shell(ABY_ROCK, PHOS_BR, MOSAIC, PHOS_BR, wall_accent=CORAL_M)
    for z in (2, 5, 8):
        ca.pillar(1, 2, 10, z, PILLAR)
        ca.pillar(9, 2, 10, z, PILLAR)
        ca.beam_x(2, 8, 10, z, CORAL_M)
    ca.aqua_stacked(2, 2, 3, "latexcraft:v3_flora_aqua_neon_kelp", 3)
    ca.aqua_stacked(8, 2, 7, "latexcraft:v3_flora_aqua_neon_kelp", 3)
    ca.aqua_stacked(8, 2, 3, "latexcraft:v3_flora_aqua_phosphor_sea_fan", 2)
    ca.aqua_flora(2, 2, 7, "latexcraft:v3_flora_aqua_opalescent_seagrass")
    ca.hanging_fixture(5, 11, 5, "latexcraft:v3_decor_jelly_lantern", chain_len=2, facing="north", mode="1")
    ca.decor(9, 5, 4, "latexcraft:v3_decor_wall_sconce_biolum", "west", "1")
    ca.decor(9, 5, 6, "latexcraft:v3_decor_wall_sconce_biolum", "west", "1")
    ca.carve_portal("south", 5, incoming=True, **portal_kw)
    ca.carve_portal("north", 5, incoming=False, pool=pool_cham, priority=8, **portal_kw)
    ca.carve_portal("west", 5, incoming=False, pool=pool_side, priority=5, **portal_kw)
    pieces["corridor_a"] = ca

    # 3. CORRIDOR B (11x13x11): Sonar Buoy Lock-Channel
    cb = DungeonPieceBuilder(f"{slug}_corridor_b", 11, 13, 11, connector_id=conn, interior_fluid="minecraft:water")
    cb.enclosed_shell(ABY_ROCK, CORAL_M, OPAL, PHOS_BR, wall_accent=PHOS_BR)
    cb.decor(2, 2, 2, "latexcraft:v3_decor_abyssal_sonar_buoy", "east", "2")
    cb.decor(8, 2, 8, "latexcraft:v3_decor_abyssal_sonar_buoy", "west", "2")
    cb.decor(8, 2, 2, "latexcraft:v3_decor_sunken_anchor_pillar", "west", "1")
    cb.decor(2, 2, 8, "latexcraft:v3_decor_tide_brazier", "east", "1")
    cb.aqua_flora(5, 2, 3, "latexcraft:v3_flora_aqua_star_polyp_mat")
    cb.aqua_flora(5, 2, 7, "latexcraft:v3_flora_aqua_star_polyp_mat")
    cb.gem_cluster(9, 6, 5, PHOS_CL_M, "west")
    cb.hanging_fixture(5, 11, 5, "latexcraft:v3_decor_jelly_lantern", chain_len=2, facing="north", mode="1")
    cb.carve_portal("south", 5, incoming=True, **portal_kw)
    cb.carve_portal("north", 5, incoming=False, pool=pool_cham, priority=8, **portal_kw)
    cb.carve_portal("west", 5, incoming=False, pool=pool_side, priority=5, **portal_kw)
    pieces["corridor_b"] = cb

    # 4. CHAMBER A (13x15x13): Bioluminescent Reef Cistern
    cha = DungeonPieceBuilder(f"{slug}_chamber_a", 13, 15, 13, connector_id=conn, interior_fluid="minecraft:water")
    cha.enclosed_shell(ABY_ROCK, PHOS_BR, MOSAIC, PHOS_BR, wall_accent=CORAL_M)
    build_chamber_upper_ledge(cha, deck_block=OPAL, pillar_block=PILLAR, stair_block=STAIRS, y_ledge=5)
    cha.fill(5, 1, 5, 7, 1, 7, PHOS_BLK)
    cha.decor(6, 2, 6, "latexcraft:v3_decor_abyssal_sonar_buoy", "south", "2")
    cha.aqua_stacked(3, 2, 4, "latexcraft:v3_flora_aqua_neon_kelp", 4)
    cha.aqua_stacked(9, 2, 4, "latexcraft:v3_flora_aqua_phosphor_sea_fan", 3)
    cha.aqua_flora(4, 2, 8, "latexcraft:v3_flora_aqua_abyssal_anemone")
    cha.aqua_flora(8, 2, 8, "latexcraft:v3_flora_aqua_glowing_coral_branch")
    cha.aqua_flora(4, 2, 4, "latexcraft:v3_flora_aqua_jelly_bloom")
    cha.gem_cluster(1, 3, 6, PHOS_CL_L, "east")
    cha.gem_cluster(11, 3, 6, PHOS_CL_L, "west")
    cha.hanging_fixture(6, 13, 6, "latexcraft:v3_decor_jelly_lantern", chain_len=3, facing="south", mode="1")
    cha.chest(1, 6, 4, "east", lt_hall)
    cha.chest(11, 6, 4, "west", lt_hall)
    cha.spawner(4, 2, 6, "latexcraft:v3_neon_jellyfish_drifter", spawn_count=1, max_nearby=3)
    cha.spawner(8, 2, 6, "latexcraft:abyssal_kraken_spawn", spawn_count=1, max_nearby=2)
    cha.carve_portal("south", 6, incoming=True, **portal_kw)
    cha.carve_portal("north", 6, incoming=False, pool=pool_caps, priority=4, **portal_kw)
    pieces["chamber_a"] = cha

    # 5. CHAMBER B (13x15x13): Sunken Tide-Brazier Treasury
    chb = DungeonPieceBuilder(f"{slug}_chamber_b", 13, 15, 13, connector_id=conn, interior_fluid="minecraft:water")
    chb.enclosed_shell(ABY_ROCK, CORAL_M, OPAL, PHOS_BR, wall_accent=PHOS_BR)
    for cx in (3, 9):
        for cz in (3, 9):
            chb.pillar(cx, 2, 12, cz, PILLAR)
    # Recessed Abyssal Dome Glass viewing pillars filled with glowing phosphor cores
    for cx in (2, 10):
        chb.set(cx, 2, 6, PHOS_BLK)
        chb.set(cx, 3, 6, DOME_GL)
        chb.set(cx, 4, 6, DOME_GL)
        chb.set(cx, 5, 6, PHOS_BLK)
    chb.fill(5, 2, 5, 7, 2, 7, PHOS_BR)
    chb.decor(6, 3, 6, "latexcraft:v3_decor_tide_brazier", "south", "1")
    chb.aqua_flora(4, 2, 4, "latexcraft:v3_flora_aqua_thermal_tube_worm")
    chb.aqua_flora(8, 2, 4, "latexcraft:v3_flora_aqua_thermal_tube_worm")
    chb.chest(2, 2, 2, "south", lt_vault)
    chb.chest(10, 2, 2, "south", lt_vault)
    chb.hanging_fixture(6, 13, 6, "latexcraft:v3_decor_jelly_lantern", chain_len=2, facing="south", mode="1")
    chb.spawner(6, 2, 9, "latexcraft:v3_abyssal_angler_eel", spawn_count=1, max_nearby=2)
    chb.carve_portal("south", 6, incoming=True, **portal_kw)
    chb.carve_portal("north", 6, incoming=False, pool=pool_caps, priority=4, **portal_kw)
    pieces["chamber_b"] = chb

    # 6. SIDE ROOM (9x11x9): Aquifer Listening Post
    sr = DungeonPieceBuilder(f"{slug}_side_room", 9, 11, 9, connector_id=conn, interior_fluid="minecraft:water")
    sr.enclosed_shell(ABY_ROCK, PHOS_BR, MOSAIC, PHOS_BR, wall_accent=CORAL_M)
    sr.decor(4, 2, 2, "latexcraft:v3_decor_abyssal_sonar_buoy", "south", "2")
    sr.decor(2, 2, 2, "latexcraft:v3_decor_sunken_anchor_pillar", "south", "1")
    sr.decor(6, 2, 2, "latexcraft:v3_decor_tide_brazier", "south", "1")
    sr.aqua_stacked(1, 2, 5, "latexcraft:v3_flora_aqua_phosphor_sea_fan", 2)
    sr.aqua_stacked(7, 2, 5, "latexcraft:v3_flora_aqua_neon_kelp", 3)
    sr.chest(4, 2, 1, "south", lt_hall)
    sr.hanging_fixture(4, 9, 4, "latexcraft:v3_decor_jelly_lantern", chain_len=1, facing="south", mode="1")
    sr.carve_portal("south", 4, incoming=True, **portal_kw)
    pieces["side_room"] = sr

    # 7. CAP VAULT (9x11x9): Hadal Phosphor Vault (universal fallback)
    cv = DungeonPieceBuilder(f"{slug}_cap_vault", 9, 11, 9, connector_id=conn, interior_fluid="minecraft:water")
    cv.enclosed_shell(ABY_ROCK, CORAL_M, MOSAIC, PHOS_BR, wall_accent=PHOS_BR)
    cv.fill(3, 1, 2, 5, 1, 4, PHOS_BLK)
    cv.set(4, 2, 2, PHOS_BLK)
    cv.gem_cluster(4, 3, 2, PHOS_CL_L, "up")
    cv.chest(2, 2, 1, "south", lt_vault)
    cv.chest(6, 2, 1, "south", lt_vault)
    cv.decor(1, 4, 4, "latexcraft:v3_decor_wall_sconce_biolum", "east", "1")
    cv.decor(7, 4, 4, "latexcraft:v3_decor_wall_sconce_biolum", "west", "1")
    cv.hanging_fixture(4, 9, 4, "latexcraft:v3_decor_jelly_lantern", chain_len=1, facing="south", mode="1")
    cv.carve_portal("south", 4, incoming=True, **portal_kw)
    pieces["cap_vault"] = cv

    meta = {
        "slug": slug,
        "en_name": "Flooded Bioluminescent Vault",
        "it_name": "Cripta Bioluminescente Sommersa",
        "y_min": -22,
        "y_max": 14,
        "biomes": [
            "latexcraft:v3_cave_flooded_biolum_grotto",
            "latexcraft:v3_cave_liquid_white_aquifers",
            "latexcraft:bioluminescent_geode_caverns",
            "latexcraft:v3_cave_spore_lantern_hollows",
            "latexcraft:v3_cave_hanging_tendril_caverns",
            "latexcraft:v3_cave_abyssal_geode_labyrinth",
            "latexcraft:v3_aqua_bioluminescent_trench",
            "latexcraft:v3_aqua_abyssal_thermal_chimneys",
            "latexcraft:v3_aqua_luminous_kelp_abyss",
            "latexcraft:v3_aqua_midnight_jellyfish_sea",
            "latexcraft:v3_aqua_neon_coral_goo_reef",
            "latexcraft:bioluminescent_abyss_canyon",
            "latexcraft:pearlescent_latex_marsh",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:v3_abyssal_angler_eel", "count": 1, "weight": 8},
                    {"type": "latexcraft:v3_trench_lantern_squid", "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}, "weight": 8},
                    {"type": "latexcraft:abyssal_kraken_spawn", "count": 1, "weight": 5},
                    {"type": "latexcraft:coral_mimic_crab", "count": 1, "weight": 6},
                ],
            },
            "underground_water_creature": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:v3_cave_aquifer_newt", "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}, "weight": 8},
                    {"type": "latexcraft:v3_neon_jellyfish_drifter", "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}, "weight": 7},
                ],
            },
        },
        "loot_tables": {
            f"{slug}_hall": {
                "pools": [
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:phosphor_crystal", "weight": 12, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 6}}},
                            {"type": "minecraft:item", "name": "latexcraft:phosphor_dust", "weight": 11, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 8}}},
                            {"type": "minecraft:item", "name": "latexcraft:silicone_beryl_crystal", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "latexcraft:bio_synthesizer_luminous_resin", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 4}}},
                            {"type": "minecraft:item", "name": "minecraft:prismarine_crystals", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 7}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:v3_decor_jelly_lantern", "weight": 7},
                            {"type": "minecraft:item", "name": "latexcraft:v3_decor_abyssal_sonar_buoy", "weight": 6},
                            {"type": "minecraft:item", "name": "latexcraft:luminous_lotus_tea", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "latexcraft:refined_silicone", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:elixir_abyssal_depths", "weight": 7},
                            {"type": "minecraft:item", "name": "minecraft:diamond", "weight": 6, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "minecraft:golden_apple", "weight": 6},
                        ],
                    },
                ]
            },
            f"{slug}_vault": {
                "pools": [
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:abyssal_tide_amulet", "weight": 5},
                            {"type": "minecraft:item", "name": "latexcraft:sovereign_abyssal_pickaxe", "weight": 5},
                            {"type": "minecraft:item", "name": "latexcraft:bio_synthesizer_neon_core", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "latexcraft:music_disc_abyssal_depths", "weight": 4},
                            {"type": "minecraft:item", "name": "minecraft:heart_of_the_sea", "weight": 3},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:phosphor_crystal", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 4, "max": 9}}},
                            {"type": "minecraft:item", "name": "latexcraft:abyssal_latexite_ingot", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "latexcraft:vacuum_condenser_rubber_pearl", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 4}}},
                            {"type": "minecraft:item", "name": "latexcraft:elastium_ingot", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "minecraft:diamond", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "minecraft:netherite_scrap", "weight": 3},
                            {"type": "minecraft:item", "name": "minecraft:golden_apple", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "minecraft:nautilus_shell", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 4}}},
                        ],
                    },
                ]
            },
        },
    }
    return pieces, meta


# ---------------------------------------------------------------------------
# Dungeon 3: v3_str_dung_molten_crucible_mines (Volcanic Molten-Latex Mines)
# ---------------------------------------------------------------------------


def build_molten_crucible_mines() -> tuple[dict[str, DungeonPieceBuilder], dict[str, Any]]:
    slug = "v3_str_dung_molten_crucible_mines"
    conn = f"{MOD_ID}:{slug}_portal"
    lt_hall = f"{MOD_ID}:chests/{slug}_hall"
    lt_vault = f"{MOD_ID}:chests/{slug}_vault"
    pool_corr = f"{MOD_ID}:{slug}_corridors"
    pool_cham = f"{MOD_ID}:{slug}_chambers"
    pool_side = f"{MOD_ID}:{slug}_side"
    pool_caps = f"{MOD_ID}:{slug}_caps"

    OBS_BR = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
    MOLT_BR = "latexcraft:v3_struct_molten_veined_basalt_brick"
    GRATE = "latexcraft:v3_struct_scorched_chrome_grating"
    PILLAR = "latexcraft:v3_struct_caldera_arena_pillar"
    GIRDER = "latexcraft:v3_struct_hazard_steel_girder"
    STAIRS = "latexcraft:v3_struct_obsidian_fortress_stairs"
    SLAB = "latexcraft:v3_struct_obsidian_fortress_slab"
    WALL = "latexcraft:v3_struct_obsidian_fortress_wall"
    FRAC_ROCK = "latexcraft:v3_geo_rock_fractured_basalt"
    POL_ROCK = "latexcraft:v3_geo_rock_gloss_polished"
    MOLTEN = "latexcraft:molten_latex_block"
    ORE_VULC = "latexcraft:abyssal_vulcanite_ore"
    ORE_VULC2 = "latexcraft:vulcanized_vulcanite_ore"
    ORE_ABYL = "latexcraft:abyssal_latexite_ore"
    ORE_CINN = "latexcraft:vulcanized_cinnabar_resin_ore"
    VULC_BLK = "latexcraft:vulcanite_block"

    portal_kw = dict(frame_pillar=PILLAR, frame_trim=MOLT_BR, floor_block=POL_ROCK, stair_block=STAIRS, slab_block=SLAB)
    pieces: dict[str, DungeonPieceBuilder] = {}

    # 1. START HUB (19x17x19): Crucible Extraction Shaft
    s = DungeonPieceBuilder(f"{slug}_start", 19, 17, 19, connector_id=conn)
    s.enclosed_shell(FRAC_ROCK, OBS_BR, POL_ROCK, OBS_BR, wall_accent=MOLT_BR)
    build_mezzanine_ring(s, deck_block=OBS_BR, railing_block=WALL, pillar_block=GIRDER, stair_block=STAIRS, y_deck=6)
    # Recessed molten black-latex reservoir pit at y=1 bridged by scorched chrome grating walkways!
    s.fill(6, 1, 6, 12, 1, 12, MOLTEN, {"level": "0"})
    # Cross-bridges of scorched chrome grating at y=1 (nothing standing on top of grates!)
    for d in range(6, 13):
        s.set(9, 1, d, GRATE, {"waterlogged": "false"})
        s.set(d, 1, 9, GRATE, {"waterlogged": "false"})
    # Solid central foundry island (3x3) for crucible vat centerpiece
    s.fill(8, 1, 8, 10, 1, 10, OBS_BR)
    s.set(9, 2, 9, MOLT_BR)
    s.decor(9, 3, 9, "latexcraft:v3_decor_molten_crucible_vat", "south", "1")
    # Thermal chimney vents & molten braziers on solid corner piers
    for cx, cz in ((6, 6), (12, 6), (6, 12), (12, 12)):
        s.set(cx, 1, cz, OBS_BR)
        s.decor(cx, 2, cz, "latexcraft:v3_decor_obsidian_brazier_crimson", "north", "1")
    # Overhead steel crane beams & hanging cage lanterns
    s.beam_x(4, 14, 14, 9, GIRDER)
    s.beam_z(9, 14, 4, 14, GIRDER)
    s.hanging_fixture(9, 14, 9, "latexcraft:v3_decor_suspended_cage_lantern", chain_len=3, facing="north", mode="1")
    for cx, cz in ((6, 6), (12, 12)):
        s.hanging_fixture(cx, 15, cz, "latexcraft:v3_decor_suspended_cage_lantern", chain_len=2, facing="north", mode="1")
    # Embedded ore veins in upper shaft walls
    for z in (4, 14):
        s.set(0, 8, z, ORE_VULC)
        s.set(18, 8, z, ORE_ABYL)
    # Upper haulage deck chests & foundry
    s.set(9, 7, 1, "latexcraft:molten_latex_foundry", {"facing": "south", "lit": "true"})
    s.chest(2, 7, 1, "south", lt_hall)
    s.chest(16, 7, 17, "north", lt_hall)
    s.chest(1, 7, 15, "east", lt_vault)
    s.chest(17, 7, 4, "west", lt_vault)
    for x in (6, 12):
        s.decor(x, 10, 1, "latexcraft:v3_decor_wall_sconce_molten", "south", "1")
        s.decor(x, 10, 17, "latexcraft:v3_decor_wall_sconce_molten", "north", "1")
    s.spawner(4, 2, 4, "latexcraft:v3_volcanic_magma_slime", spawn_count=1, max_nearby=3)
    s.spawner(14, 2, 14, "latexcraft:v3_cinder_ember_wisp", spawn_count=1, max_nearby=3)
    for edge in ("north", "south", "east", "west"):
        s.carve_portal(edge, 9, incoming=False, pool=pool_corr, priority=10, **portal_kw)
    pieces["start"] = s

    # 2. CORRIDOR A (11x13x11): Molten Trench Mine-Gallery
    ca = DungeonPieceBuilder(f"{slug}_corridor_a", 11, 13, 11, connector_id=conn)
    ca.enclosed_shell(FRAC_ROCK, OBS_BR, POL_ROCK, OBS_BR, wall_accent=MOLT_BR)
    for z in (2, 5, 8):
        ca.pillar(1, 2, 10, z, GIRDER)
        ca.pillar(9, 2, 10, z, GIRDER)
        ca.beam_x(2, 8, 10, z, GIRDER)
    # Recessed molten channels along east & west curbs
    for z in (2, 3, 7, 8):
        ca.set(2, 1, z, MOLTEN, {"level": "0"})
        ca.set(8, 1, z, MOLTEN, {"level": "0"})
    ca.set(9, 3, 4, ORE_VULC2)
    ca.set(9, 4, 6, ORE_ABYL)
    ca.hanging_fixture(5, 11, 3, "latexcraft:v3_decor_suspended_cage_lantern", chain_len=2, facing="south", mode="1")
    ca.hanging_fixture(5, 11, 7, "latexcraft:v3_decor_suspended_cage_lantern", chain_len=2, facing="north", mode="1")
    ca.decor(9, 5, 3, "latexcraft:v3_decor_wall_sconce_molten", "west", "1")
    ca.carve_portal("south", 5, incoming=True, **portal_kw)
    ca.carve_portal("north", 5, incoming=False, pool=pool_cham, priority=8, **portal_kw)
    ca.carve_portal("west", 5, incoming=False, pool=pool_side, priority=5, **portal_kw)
    pieces["corridor_a"] = ca

    # 3. CORRIDOR B (11x13x11): Scorched Grate Conduit Bridge
    cb = DungeonPieceBuilder(f"{slug}_corridor_b", 11, 13, 11, connector_id=conn)
    cb.enclosed_shell(FRAC_ROCK, MOLT_BR, POL_ROCK, OBS_BR, wall_accent=OBS_BR)
    # Recessed molten floor trough spanned by scorched chrome grating bridge!
    for z in (3, 7):
        for x in range(2, 9):
            cb.set(x, 1, z, MOLTEN, {"level": "0"})
        for x in (4, 5, 6):
            cb.set(x, 1, z, GRATE, {"waterlogged": "false"})
    cb.decor(2, 2, 2, "latexcraft:v3_decor_molten_crucible_vat", "east", "1")
    cb.decor(8, 2, 8, "latexcraft:v3_decor_molten_crucible_vat", "west", "1")
    cb.set(8, 2, 2, "latexcraft:v3_geo_spire_thermal_chimney_vent", {"waterlogged": "false", "latex_fluid": "none"})
    cb.decor(9, 4, 5, "latexcraft:v3_decor_wall_sconce_molten", "west", "1")
    cb.hanging_fixture(5, 11, 5, "latexcraft:v3_decor_suspended_cage_lantern", chain_len=2, facing="north", mode="1")
    cb.carve_portal("south", 5, incoming=True, **portal_kw)
    cb.carve_portal("north", 5, incoming=False, pool=pool_cham, priority=8, **portal_kw)
    cb.carve_portal("west", 5, incoming=False, pool=pool_side, priority=5, **portal_kw)
    pieces["corridor_b"] = cb

    # 4. CHAMBER A (13x15x13): Smelter Foundry Cavern
    cha = DungeonPieceBuilder(f"{slug}_chamber_a", 13, 15, 13, connector_id=conn)
    cha.enclosed_shell(FRAC_ROCK, OBS_BR, POL_ROCK, OBS_BR, wall_accent=MOLT_BR)
    build_chamber_upper_ledge(cha, deck_block=OBS_BR, pillar_block=PILLAR, stair_block=STAIRS, y_ledge=5)
    # Recessed molten channels flanking the smelter dais
    for z in (4, 5, 6, 7, 8):
        cha.set(4, 1, z, MOLTEN, {"level": "0"})
        cha.set(8, 1, z, MOLTEN, {"level": "0"})
    cha.set(6, 2, 6, "latexcraft:molten_latex_foundry", {"facing": "south", "lit": "true"})
    cha.decor(6, 2, 4, "latexcraft:v3_decor_molten_crucible_vat", "south", "1")
    cha.set(3, 2, 3, "latexcraft:v3_geo_spire_thermal_chimney_vent", {"waterlogged": "false", "latex_fluid": "none"})
    cha.set(9, 2, 3, "latexcraft:v3_geo_spire_thermal_chimney_vent", {"waterlogged": "false", "latex_fluid": "none"})
    cha.hanging_fixture(6, 13, 6, "latexcraft:v3_decor_suspended_cage_lantern", chain_len=3, facing="south", mode="1")
    cha.chest(1, 6, 4, "east", lt_hall)
    cha.chest(11, 6, 4, "west", lt_hall)
    cha.spawner(5, 2, 9, "latexcraft:v3_obsidian_spire_golem", spawn_count=1, max_nearby=2)
    cha.spawner(7, 2, 9, "latexcraft:basalt_burrower", spawn_count=1, max_nearby=3)
    cha.carve_portal("south", 6, incoming=True, **portal_kw)
    cha.carve_portal("north", 6, incoming=False, pool=pool_caps, priority=4, **portal_kw)
    pieces["chamber_a"] = cha

    # 5. CHAMBER B (13x15x13): Vulcanite & Abyssal-Latexite Ore Vault
    chb = DungeonPieceBuilder(f"{slug}_chamber_b", 13, 15, 13, connector_id=conn)
    chb.enclosed_shell(FRAC_ROCK, MOLT_BR, POL_ROCK, OBS_BR, wall_accent=FRAC_ROCK)
    for cx in (3, 9):
        for cz in (3, 9):
            chb.pillar(cx, 2, 12, cz, GIRDER)
    # Rich natural ore pockets protruding into the excavation vault!
    for z in (4, 5, 7, 8):
        chb.set(1, 2, z, ORE_VULC)
        chb.set(1, 3, z, ORE_VULC2 if z % 2 == 0 else ORE_CINN)
        chb.set(11, 2, z, ORE_ABYL)
        chb.set(11, 3, z, ORE_VULC)
    chb.gem_cluster(2, 2, 5, "latexcraft:v3_geo_gem_vulcanite_cluster_large", "east")
    chb.gem_cluster(10, 2, 7, "latexcraft:v3_geo_gem_vulcanite_cluster_large", "west")
    chb.set(6, 2, 6, VULC_BLK)
    chb.gem_cluster(6, 3, 6, "latexcraft:v3_geo_gem_vulcanite_cluster_large", "up")
    chb.chest(2, 2, 2, "south", lt_vault)
    chb.chest(10, 2, 2, "south", lt_vault)
    chb.decor(1, 5, 3, "latexcraft:v3_decor_wall_sconce_molten", "east", "1")
    chb.decor(11, 5, 9, "latexcraft:v3_decor_wall_sconce_molten", "west", "1")
    chb.spawner(6, 2, 9, "latexcraft:vulcanized_juggernaut", spawn_count=1, max_nearby=2)
    chb.carve_portal("south", 6, incoming=True, **portal_kw)
    chb.carve_portal("north", 6, incoming=False, pool=pool_caps, priority=4, **portal_kw)
    pieces["chamber_b"] = chb

    # 6. SIDE ROOM (9x11x9): Cinder Ore Assay Stope
    sr = DungeonPieceBuilder(f"{slug}_side_room", 9, 11, 9, connector_id=conn)
    sr.enclosed_shell(FRAC_ROCK, OBS_BR, POL_ROCK, OBS_BR, wall_accent=MOLT_BR)
    sr.set(1, 2, 2, ORE_VULC)
    sr.set(1, 3, 2, ORE_CINN)
    sr.set(7, 2, 2, ORE_ABYL)
    sr.set(7, 3, 2, ORE_VULC2)
    sr.decor(4, 2, 2, "latexcraft:v3_decor_molten_crucible_vat", "south", "1")
    sr.set(2, 2, 5, "latexcraft:v3_flora_fungi_molten_cap", {"waterlogged": "false", "latex_fluid": "none"})
    sr.set(6, 2, 5, "latexcraft:v3_flora_fungi_molten_cap", {"waterlogged": "false", "latex_fluid": "none"})
    sr.chest(4, 2, 1, "south", lt_hall)
    sr.hanging_fixture(4, 9, 4, "latexcraft:v3_decor_suspended_cage_lantern", chain_len=1, facing="south", mode="1")
    sr.carve_portal("south", 4, incoming=True, **portal_kw)
    pieces["side_room"] = sr

    # 7. CAP VAULT (9x11x9): Deep Caldera Motherlode Vault (universal fallback)
    cv = DungeonPieceBuilder(f"{slug}_cap_vault", 9, 11, 9, connector_id=conn)
    cv.enclosed_shell(FRAC_ROCK, MOLT_BR, POL_ROCK, OBS_BR, wall_accent=OBS_BR)
    cv.set(4, 2, 2, VULC_BLK)
    cv.set(3, 2, 1, ORE_ABYL)
    cv.set(5, 2, 1, ORE_VULC)
    cv.gem_cluster(4, 3, 2, "latexcraft:v3_geo_gem_vulcanite_cluster_large", "up")
    cv.chest(2, 2, 1, "south", lt_vault)
    cv.chest(6, 2, 1, "south", lt_vault)
    cv.decor(1, 4, 4, "latexcraft:v3_decor_wall_sconce_molten", "east", "1")
    cv.decor(7, 4, 4, "latexcraft:v3_decor_wall_sconce_molten", "west", "1")
    cv.hanging_fixture(4, 9, 4, "latexcraft:v3_decor_suspended_cage_lantern", chain_len=1, facing="south", mode="1")
    cv.carve_portal("south", 4, incoming=True, **portal_kw)
    pieces["cap_vault"] = cv

    meta = {
        "slug": slug,
        "en_name": "Molten Crucible Mines",
        "it_name": "Miniere del Crogiolo di Lattice Fuso",
        "y_min": -36,
        "y_max": -4,
        "biomes": [
            "latexcraft:v3_cave_molten_latex_magma_vault",
            "latexcraft:v3_cave_vulcanized_dripstone_chasm",
            "latexcraft:v3_cave_deep_elastomer_core",
            "latexcraft:v3_cave_obsidian_root_tunnels",
            "latexcraft:obsidian_magma_abyss",
            "latexcraft:v3_volc_molten_latex_caldera",
            "latexcraft:v3_volc_black_lava_cascade_chasm",
            "latexcraft:v3_volc_magma_vein_pillars",
            "latexcraft:v3_volc_obsidian_spire_wastes",
            "latexcraft:v3_volc_sulfur_vent_basin",
            "latexcraft:v3_volc_cinder_rubber_crags",
            "latexcraft:obsidian_spire_highlands",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:v3_volcanic_magma_slime", "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}, "weight": 10},
                    {"type": "latexcraft:v3_cinder_ember_wisp", "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}, "weight": 8},
                    {"type": "latexcraft:v3_obsidian_spire_golem", "count": 1, "weight": 4},
                    {"type": "latexcraft:basalt_burrower", "count": 1, "weight": 7},
                    {"type": "latexcraft:vulcanized_juggernaut", "count": 1, "weight": 4},
                ],
            }
        },
        "loot_tables": {
            f"{slug}_hall": {
                "pools": [
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:raw_vulcanite", "weight": 12, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 6}}},
                            {"type": "minecraft:item", "name": "latexcraft:raw_abyssal_latexite", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "latexcraft:vulcanite_crystal", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 4}}},
                            {"type": "minecraft:item", "name": "latexcraft:carbon_shale_chunk", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 4, "max": 9}}},
                            {"type": "minecraft:item", "name": "latexcraft:molten_foundry_slag_catalyst", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:molten_latex_bucket", "weight": 7},
                            {"type": "minecraft:item", "name": "latexcraft:molten_foundry_steel_ingot", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "latexcraft:cinnabar_crystal", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 4}}},
                            {"type": "minecraft:item", "name": "minecraft:obsidian", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 7}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "minecraft:diamond", "weight": 6, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "minecraft:golden_apple", "weight": 6},
                            {"type": "minecraft:item", "name": "minecraft:blaze_powder", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                        ],
                    },
                ]
            },
            f"{slug}_vault": {
                "pools": [
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:vulcanite_ingot", "weight": 11, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 7}}},
                            {"type": "minecraft:item", "name": "latexcraft:abyssal_latexite_ingot", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 6}}},
                            {"type": "minecraft:item", "name": "latexcraft:molten_foundry_obsidian_rubber_ingot", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "latexcraft:molten_foundry_tempered_plate", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 4}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:rubber_steel_maul", "weight": 5},
                            {"type": "minecraft:item", "name": "latexcraft:molten_latex_foundry", "weight": 4},
                            {"type": "minecraft:item", "name": "latexcraft:molten_latex_bucket", "weight": 7},
                            {"type": "minecraft:item", "name": "latexcraft:vulcanite_block", "weight": 5},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "minecraft:diamond", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "minecraft:netherite_scrap", "weight": 4, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 2}}},
                            {"type": "minecraft:item", "name": "minecraft:golden_apple", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 2}}},
                            {"type": "minecraft:item", "name": "minecraft:enchanted_golden_apple", "weight": 1},
                        ],
                    },
                ]
            },
        },
    }
    return pieces, meta


# ---------------------------------------------------------------------------
# Dungeon 4: v3_str_dung_abyssal_geode_prison (Crystalline Geode Prison)
# ---------------------------------------------------------------------------


def build_abyssal_geode_prison() -> tuple[dict[str, DungeonPieceBuilder], dict[str, Any]]:
    slug = "v3_str_dung_abyssal_geode_prison"
    conn = f"{MOD_ID}:{slug}_portal"
    lt_hall = f"{MOD_ID}:chests/{slug}_hall"
    lt_vault = f"{MOD_ID}:chests/{slug}_vault"
    pool_corr = f"{MOD_ID}:{slug}_corridors"
    pool_cham = f"{MOD_ID}:{slug}_chambers"
    pool_side = f"{MOD_ID}:{slug}_side"
    pool_caps = f"{MOD_ID}:{slug}_caps"

    BASALT = "minecraft:smooth_basalt"
    CALCITE = "minecraft:calcite"
    AM_BR = "latexcraft:amethyst_geode_bricks"
    AM_CORE = "latexcraft:amethyst_latex_geode_core"
    AM_BUD = "latexcraft:v3_geo_gem_amethyst_budding_core"
    PR_BUD = "latexcraft:v3_geo_gem_prismatic_budding_core"
    AM_CL = "latexcraft:v3_geo_gem_amethyst_cluster_large"
    PR_CL = "latexcraft:v3_geo_gem_prismatic_cluster_large"
    SI_CL = "latexcraft:v3_geo_gem_silicone_cluster_medium"
    OPAL = "latexcraft:v3_struct_opalescent_tile"
    PILLAR = "latexcraft:v3_struct_abyssal_sanctuary_pillar"
    STAIRS = "latexcraft:v3_struct_obsidian_fortress_stairs"
    SLAB = "latexcraft:v3_struct_obsidian_fortress_slab"
    BARS = "latexcraft:steel_prison_bars"
    RBARS = "latexcraft:rubber_prison_bars"
    PR_BLK = "latexcraft:prismatic_amber_block"
    SI_BLK = "latexcraft:silicone_beryl_block"

    portal_kw = dict(frame_pillar=PILLAR, frame_trim=AM_CORE, floor_block=OPAL, stair_block=STAIRS, slab_block=SLAB)
    pieces: dict[str, DungeonPieceBuilder] = {}

    # 1. START HUB (19x17x19): Giant Geode Panopticon
    s = DungeonPieceBuilder(f"{slug}_start", 19, 17, 19, connector_id=conn)
    s.enclosed_shell(BASALT, AM_BR, OPAL, CALCITE, wall_accent=AM_BUD)
    build_mezzanine_ring(s, deck_block=AM_BR, railing_block=BARS, pillar_block=PILLAR, stair_block=STAIRS, y_deck=6)
    # Layered geode corner ribs (calcite + budding prismatic cores + glowing clusters)
    for cx, cz, fdir in ((1, 1, "east"), (17, 1, "west"), (1, 17, "east"), (17, 17, "west")):
        s.set(cx, 8, cz, PR_BUD)
        s.set(cx, 9, cz, CALCITE)
    # Central crystalline resonance bell panopticon plinth
    s.fill(7, 1, 7, 11, 1, 11, AM_CORE)
    s.fill(8, 2, 8, 10, 2, 10, AM_BR)
    s.set(9, 2, 9, PR_BUD)
    s.decor(9, 3, 9, "latexcraft:v3_decor_crystal_resonance_bell", "north", "2")
    for cx, cz in ((7, 7), (11, 7), (7, 11), (11, 11)):
        s.decor(cx, 2, cz, "latexcraft:v3_decor_obsidian_brazier_cyan", "north", "1")
    # Hanging crystal-beaded vines from geode vault ceiling (y=15)
    for cx, cz in ((6, 6), (12, 6), (6, 12), (12, 12)):
        s.hanging_vine(cx, 14, cz, "latexcraft:v3_flora_vine_crystal_beaded", 3)
    s.gem_cluster(9, 14, 9, PR_CL, "down")
    # Upper gallery rune pedestals & chests
    s.decor(9, 7, 1, "latexcraft:v3_decor_conduit_obelisk", "south", "2")
    s.decor(9, 7, 17, "latexcraft:v3_decor_emissive_rune_pedestal", "north", "2")
    s.chest(2, 7, 1, "south", lt_hall)
    s.chest(16, 7, 17, "north", lt_hall)
    s.chest(1, 7, 15, "east", lt_vault)
    s.chest(17, 7, 4, "west", lt_vault)
    for x in (6, 12):
        s.decor(x, 10, 1, "latexcraft:v3_decor_wall_sconce_biolum", "south", "1")
        s.decor(x, 10, 17, "latexcraft:v3_decor_wall_sconce_biolum", "north", "1")
    # Mimic & crystal sentinel spawners
    s.spawner(4, 2, 4, "latexcraft:v3_goo_mimic_chest", spawn_count=1, max_nearby=2)
    s.spawner(14, 2, 14, "latexcraft:amethyst_mimic_sentinel", spawn_count=1, max_nearby=3)
    for edge in ("north", "south", "east", "west"):
        s.carve_portal(edge, 9, incoming=False, pool=pool_corr, priority=10, **portal_kw)
    pieces["start"] = s

    # 2. CORRIDOR A (11x13x11): Resonant Cellblock Passage
    ca = DungeonPieceBuilder(f"{slug}_corridor_a", 11, 13, 11, connector_id=conn)
    ca.enclosed_shell(BASALT, AM_BR, OPAL, CALCITE, wall_accent=AM_BUD)
    # East detention cell behind steel prison bars
    for z in (2, 3, 7, 8):
        for y in (2, 3, 4):
            ca.set(7, y, z, BARS)
    ca.pillar(7, 2, 6, 4, PILLAR)
    ca.pillar(7, 2, 6, 6, PILLAR)
    ca.set(9, 2, 5, PR_BUD)
    ca.gem_cluster(8, 2, 5, PR_CL, "west")
    ca.gem_cluster(9, 6, 3, AM_CL, "west")
    ca.hanging_vine(5, 10, 5, "latexcraft:v3_flora_vine_crystal_beaded", 2)
    ca.decor(9, 5, 7, "latexcraft:v3_decor_wall_sconce_biolum", "west", "1")
    ca.carve_portal("south", 5, incoming=True, **portal_kw)
    ca.carve_portal("north", 5, incoming=False, pool=pool_cham, priority=8, **portal_kw)
    ca.carve_portal("west", 5, incoming=False, pool=pool_side, priority=5, **portal_kw)
    pieces["corridor_a"] = ca

    # 3. CORRIDOR B (11x13x11): Prismatic Mirror Gallery
    cb = DungeonPieceBuilder(f"{slug}_corridor_b", 11, 13, 11, connector_id=conn)
    cb.enclosed_shell(BASALT, AM_BR, OPAL, CALCITE, wall_accent=PR_BUD)
    cb.decor(2, 2, 2, "latexcraft:v3_decor_conduit_obelisk", "east", "2")
    cb.decor(8, 2, 8, "latexcraft:v3_decor_conduit_obelisk", "west", "2")
    cb.set(8, 2, 2, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle", {"waterlogged": "false", "latex_fluid": "none"})
    cb.set(2, 2, 8, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle", {"waterlogged": "false", "latex_fluid": "none"})
    # Recessed pressure goo mine in center flanked by crystal clusters
    cb.set(4, 2, 4, "latexcraft:pressure_goo_mine")
    cb.set(6, 2, 6, "latexcraft:pressure_goo_mine")
    cb.gem_cluster(5, 10, 5, AM_CL, "down")
    cb.decor(9, 5, 5, "latexcraft:v3_decor_wall_sconce_biolum", "west", "1")
    cb.carve_portal("south", 5, incoming=True, **portal_kw)
    cb.carve_portal("north", 5, incoming=False, pool=pool_cham, priority=8, **portal_kw)
    cb.carve_portal("west", 5, incoming=False, pool=pool_side, priority=5, **portal_kw)
    pieces["corridor_b"] = cb

    # 4. CHAMBER A (13x15x13): Crystalline Detention Ward
    cha = DungeonPieceBuilder(f"{slug}_chamber_a", 13, 15, 13, connector_id=conn)
    cha.enclosed_shell(BASALT, AM_BR, OPAL, CALCITE, wall_accent=AM_BUD)
    build_chamber_upper_ledge(cha, deck_block=AM_BR, pillar_block=PILLAR, stair_block=STAIRS, y_ledge=5)
    # Barred holding cages on NW & SW corners
    for cz in (3, 9):
        for y in (2, 3, 4):
            cha.set(3, y, cz, RBARS)
            cha.set(9, y, cz, RBARS)
    cha.decor(6, 2, 6, "latexcraft:v3_decor_crystal_resonance_bell", "south", "2")
    cha.gem_cluster(1, 3, 6, AM_CL, "east")
    cha.gem_cluster(11, 3, 6, SI_CL, "west")
    cha.hanging_vine(6, 12, 6, "latexcraft:v3_flora_vine_crystal_beaded", 3)
    cha.chest(1, 6, 4, "east", lt_hall)
    cha.chest(11, 6, 4, "west", lt_hall)
    cha.spawner(4, 2, 6, "latexcraft:crystal_golem_crawler", spawn_count=1, max_nearby=3)
    cha.spawner(8, 2, 6, "latexcraft:v3_cavern_echo_stalker", spawn_count=1, max_nearby=2)
    cha.carve_portal("south", 6, incoming=True, **portal_kw)
    cha.carve_portal("north", 6, incoming=False, pool=pool_caps, priority=4, **portal_kw)
    pieces["chamber_a"] = cha

    # 5. CHAMBER B (13x15x13): Goo-Mimic Geode Vault!
    chb = DungeonPieceBuilder(f"{slug}_chamber_b", 13, 15, 13, connector_id=conn)
    chb.enclosed_shell(BASALT, AM_CORE, OPAL, CALCITE, wall_accent=PR_BUD)
    for cx in (3, 9):
        for cz in (3, 9):
            chb.pillar(cx, 2, 12, cz, PILLAR)
    # Tempting treasure dais surrounded by cracked lockboxes, real vault chests & twin Goo-Mimic spawners!
    chb.fill(5, 2, 5, 7, 2, 7, AM_BR)
    chb.set(6, 2, 6, PR_BLK)
    chb.decor(6, 3, 6, "latexcraft:v3_decor_cracked_vault_lockbox", "south", "1")
    chb.decor(5, 3, 5, "latexcraft:v3_decor_obsidian_brazier_cyan", "south", "1")
    chb.decor(7, 3, 7, "latexcraft:v3_decor_obsidian_brazier_cyan", "north", "1")
    chb.gem_cluster(1, 4, 6, PR_CL, "east")
    chb.gem_cluster(11, 4, 6, PR_CL, "west")
    chb.chest(2, 2, 2, "south", lt_vault)
    chb.chest(10, 2, 2, "south", lt_vault)
    chb.spawner(3, 2, 6, "latexcraft:v3_goo_mimic_chest", spawn_count=1, max_nearby=2)
    chb.spawner(9, 2, 6, "latexcraft:v3_goo_mimic_chest", spawn_count=1, max_nearby=2)
    chb.carve_portal("south", 6, incoming=True, **portal_kw)
    chb.carve_portal("north", 6, incoming=False, pool=pool_caps, priority=4, **portal_kw)
    pieces["chamber_b"] = chb

    # 6. SIDE ROOM (9x11x9): Solitary Amethyst Cell
    sr = DungeonPieceBuilder(f"{slug}_side_room", 9, 11, 9, connector_id=conn)
    sr.enclosed_shell(BASALT, AM_BR, OPAL, CALCITE, wall_accent=AM_BUD)
    for y in (2, 3, 4):
        sr.set(2, y, 4, BARS)
        sr.set(6, y, 4, BARS)
    sr.decor(4, 2, 2, "latexcraft:v3_decor_emissive_rune_pedestal", "south", "2")
    sr.gem_cluster(1, 3, 2, AM_CL, "east")
    sr.gem_cluster(7, 3, 2, PR_CL, "west")
    sr.chest(4, 2, 1, "south", lt_hall)
    sr.hanging_vine(4, 8, 4, "latexcraft:v3_flora_vine_crystal_beaded", 2)
    sr.carve_portal("south", 4, incoming=True, **portal_kw)
    pieces["side_room"] = sr

    # 7. CAP VAULT (9x11x9): Prismatic Warden's Vault (universal fallback)
    cv = DungeonPieceBuilder(f"{slug}_cap_vault", 9, 11, 9, connector_id=conn)
    cv.enclosed_shell(BASALT, AM_CORE, OPAL, CALCITE, wall_accent=PR_BUD)
    cv.set(4, 2, 2, PR_BLK)
    cv.set(3, 2, 1, SI_BLK)
    cv.set(5, 2, 1, PR_BUD)
    cv.gem_cluster(4, 3, 2, PR_CL, "up")
    cv.chest(2, 2, 1, "south", lt_vault)
    cv.chest(6, 2, 1, "south", lt_vault)
    cv.decor(1, 4, 4, "latexcraft:v3_decor_wall_sconce_biolum", "east", "1")
    cv.decor(7, 4, 4, "latexcraft:v3_decor_wall_sconce_biolum", "west", "1")
    cv.carve_portal("south", 4, incoming=True, **portal_kw)
    pieces["cap_vault"] = cv

    meta = {
        "slug": slug,
        "en_name": "Abyssal Geode Prison",
        "it_name": "Prigione del Geode Abissale",
        "y_min": -30,
        "y_max": 6,
        "biomes": [
            "latexcraft:v3_cave_abyssal_geode_labyrinth",
            "latexcraft:bioluminescent_geode_caverns",
            "latexcraft:v3_cave_deep_elastomer_core",
            "latexcraft:v3_cave_spore_lantern_hollows",
            "latexcraft:v3_cave_liquid_white_aquifers",
            "latexcraft:v3_crys_prismatic_quartz_spirelands",
            "latexcraft:v3_crys_violet_resonant_dunes",
            "latexcraft:v3_crys_alabaster_rubber_terraces",
            "latexcraft:v3_crys_mirror_gloss_salt_flats",
            "latexcraft:amethyst_crystal_savanna",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:v3_goo_mimic_chest", "count": 1, "weight": 8},
                    {"type": "latexcraft:amethyst_mimic_sentinel", "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}, "weight": 8},
                    {"type": "latexcraft:crystal_golem_crawler", "count": 1, "weight": 7},
                    {"type": "latexcraft:v3_cavern_echo_stalker", "count": 1, "weight": 6},
                    {"type": "latexcraft:prismatic_crystal_wraith", "count": 1, "weight": 5},
                ],
            }
        },
        "loot_tables": {
            f"{slug}_hall": {
                "pools": [
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:prismatic_amber_gem", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "latexcraft:silicone_beryl_crystal", "weight": 11, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 6}}},
                            {"type": "minecraft:item", "name": "latexcraft:obsidian_quartz_shard", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 7}}},
                            {"type": "minecraft:item", "name": "minecraft:amethyst_shard", "weight": 12, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 4, "max": 10}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:resonance_return_shard", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 2}}},
                            {"type": "minecraft:item", "name": "latexcraft:v3_decor_crystal_resonance_bell", "weight": 6},
                            {"type": "minecraft:item", "name": "latexcraft:prismatic_amber_dust", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 6}}},
                            {"type": "minecraft:item", "name": "latexcraft:bio_synthesizer_neon_core", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 2}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:elixir_seraph_levitation", "weight": 6},
                            {"type": "minecraft:item", "name": "minecraft:diamond", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "minecraft:golden_apple", "weight": 6},
                        ],
                    },
                ]
            },
            f"{slug}_vault": {
                "pools": [
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:sovereign_crystal_bow", "weight": 5},
                            {"type": "minecraft:item", "name": "latexcraft:infusion_chamber_relic_matrix", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "latexcraft:prismatic_amber_block", "weight": 6},
                            {"type": "minecraft:item", "name": "latexcraft:music_disc_crystal_caverns", "weight": 4},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:prismatic_amber_gem", "weight": 11, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 4, "max": 8}}},
                            {"type": "minecraft:item", "name": "latexcraft:refined_silicone", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 7}}},
                            {"type": "minecraft:item", "name": "latexcraft:aether_elastomer_shard", "weight": 6, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "latexcraft:elastium_sheet", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "minecraft:diamond", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "minecraft:netherite_scrap", "weight": 3},
                            {"type": "minecraft:item", "name": "minecraft:golden_apple", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 2}}},
                            {"type": "minecraft:item", "name": "minecraft:enchanted_golden_apple", "weight": 1},
                        ],
                    },
                ]
            },
        },
    }
    return pieces, meta


# ---------------------------------------------------------------------------
# Dungeon 5: v3_str_dung_containment_sublevel9 (Rubber-Steel Bunker)
# ---------------------------------------------------------------------------


def build_containment_sublevel9() -> tuple[dict[str, DungeonPieceBuilder], dict[str, Any]]:
    slug = "v3_str_dung_containment_sublevel9"
    conn = f"{MOD_ID}:{slug}_portal"
    lt_hall = f"{MOD_ID}:chests/{slug}_hall"
    lt_vault = f"{MOD_ID}:chests/{slug}_vault"
    pool_corr = f"{MOD_ID}:{slug}_corridors"
    pool_cham = f"{MOD_ID}:{slug}_chambers"
    pool_side = f"{MOD_ID}:{slug}_side"
    pool_caps = f"{MOD_ID}:{slug}_caps"

    BULK = "latexcraft:v3_struct_ribbed_bulkhead"
    FERRO = "latexcraft:v3_struct_riveted_ferro_plating"
    DECK = "latexcraft:v3_struct_chrome_deck_tile"
    RUBBER = "latexcraft:v3_struct_acoustic_rubber_panel"
    GIRDER = "latexcraft:v3_struct_hazard_steel_girder"
    GLASS = "latexcraft:v3_struct_armored_blast_window"
    LED_C = "latexcraft:v3_struct_led_strip_paneling"
    LED_R = "latexcraft:v3_struct_crimson_led_paneling"
    COL = "latexcraft:v3_struct_citadel_reinforced_column"
    STAIRS = "latexcraft:v3_struct_ribbed_bulkhead_stairs"
    SLAB = "latexcraft:v3_struct_ribbed_bulkhead_slab"
    WALL = "latexcraft:v3_struct_ribbed_bulkhead_wall"
    FP_BLK = "latexcraft:ferro_polymer_block"
    CF_BLK = "latexcraft:chrome_ferrite_block"

    portal_kw = dict(frame_pillar=COL, frame_trim=GIRDER, floor_block=DECK, stair_block=STAIRS, slab_block=SLAB)
    pieces: dict[str, DungeonPieceBuilder] = {}

    # 1. START HUB (19x17x19): Sublevel-9 Command & Manifold Atrium
    s = DungeonPieceBuilder(f"{slug}_start", 19, 17, 19, connector_id=conn)
    s.enclosed_shell(FERRO, BULK, DECK, FERRO, wall_accent=LED_C)
    build_mezzanine_ring(s, deck_block=DECK, railing_block=WALL, pillar_block=COL, stair_block=STAIRS, y_deck=6)
    # Central pressurized fluid manifold reactor rising cleanly through both tiers
    s.fill(8, 2, 8, 10, 2, 10, FERRO)
    s.decor(9, 3, 9, "latexcraft:v3_decor_fluid_manifold_hub", "south", "2")
    for y in range(4, 15):
        s.pipe(9, y, 9, "true")
    # Overhead 4-way pressurized pipe network feeding into ceiling girders!
    for d in range(2, 17):
        s.pipe(d, 13, 9, "true")
        s.pipe(9, 13, d, "true")
    # Hazard beacons & specimen tubes flanking reactor
    for cx, cz in ((7, 7), (11, 7), (7, 11), (11, 11)):
        s.decor(cx, 2, cz, "latexcraft:v3_decor_hazard_beacon", "north", "2")
    s.decor(6, 2, 9, "latexcraft:v3_decor_specimen_tube", "west", "2")
    s.decor(12, 2, 9, "latexcraft:v3_decor_specimen_tube", "east", "2")
    # Upper command consoles, gauges & chests
    s.decor(9, 7, 1, "latexcraft:v3_decor_control_console", "south", "2")
    s.decor(9, 7, 17, "latexcraft:v3_decor_control_console", "north", "2")
    s.decor(8, 9, 1, "latexcraft:v3_decor_pressure_gauge_panel", "south", "2")
    s.decor(10, 9, 1, "latexcraft:v3_decor_vent_fan_louver", "south", "1")
    s.decor(8, 9, 17, "latexcraft:v3_decor_emergency_shutoff_lever", "north")
    s.chest(2, 7, 1, "south", lt_hall)
    s.chest(16, 7, 17, "north", lt_hall)
    s.chest(1, 7, 15, "east", lt_vault)
    s.chest(17, 7, 4, "west", lt_vault)
    s.spawner(4, 2, 4, "latexcraft:v3_ferro_polymer_sentinel", spawn_count=1, max_nearby=2)
    s.spawner(14, 2, 14, "latexcraft:v3_chrome_drone_automaton", spawn_count=1, max_nearby=3)
    for edge in ("north", "south", "east", "west"):
        s.carve_portal(edge, 9, incoming=False, pool=pool_corr, priority=10, **portal_kw)
    pieces["start"] = s

    # 2. CORRIDOR A (11x13x11): Pressurized Bulkhead Airlock
    ca = DungeonPieceBuilder(f"{slug}_corridor_a", 11, 13, 11, connector_id=conn)
    ca.enclosed_shell(FERRO, BULK, DECK, FERRO, wall_accent=LED_C)
    # Full bulkhead partition wall at z=3 with centered properly framed Bulkhead Door!
    for x in range(1, 10):
        for y in range(2, 7):
            ca.set(x, y, 3, BULK)
    # Framed viewing blast windows flanking the door
    ca.set(2, 3, 3, GLASS)
    ca.set(8, 3, 3, GLASS)
    ca.bulkhead_door(5, 2, 3, facing="south", hinge="left", frame_block=FERRO)
    # Wall-mounted shutoff lever & pressure gauge beside airlock
    ca.decor(3, 3, 4, "latexcraft:v3_decor_emergency_shutoff_lever", "south")
    ca.decor(7, 3, 4, "latexcraft:v3_decor_pressure_gauge_panel", "south", "2")
    ca.decor(2, 2, 8, "latexcraft:v3_decor_hazard_beacon", "east", "2")
    # Overhead pressurized pipe run connected to ceiling/walls
    for z in range(1, 10):
        ca.pipe(5, 9, z, "true")
    ca.pipe(5, 10, 5, "true")
    ca.carve_portal("south", 5, incoming=True, **portal_kw)
    ca.carve_portal("north", 5, incoming=False, pool=pool_cham, priority=8, **portal_kw)
    ca.carve_portal("west", 5, incoming=False, pool=pool_side, priority=5, **portal_kw)
    pieces["corridor_a"] = ca

    # 3. CORRIDOR B (11x13x11): Decontamination Pipe Conduit
    cb = DungeonPieceBuilder(f"{slug}_corridor_b", 11, 13, 11, connector_id=conn)
    cb.enclosed_shell(FERRO, RUBBER, DECK, FERRO, wall_accent=LED_R)
    for z in (3, 7):
        cb.set(5, 2, z, "latexcraft:v3_decor_industrial_floor_grate", {"facing": "north", "mode": "1", "waterlogged": "false"})
    cb.set(4, 2, 4, "latexcraft:pressure_goo_mine")
    cb.set(6, 2, 6, "latexcraft:pressure_goo_mine")
    cb.decor(9, 4, 3, "latexcraft:v3_decor_vent_fan_louver", "west", "2")
    cb.decor(9, 4, 7, "latexcraft:v3_decor_pressure_gauge_panel", "west", "1")
    for z in range(1, 10):
        cb.pipe(8, 8, z, "true")
    cb.pipe(9, 8, 5, "true")
    cb.carve_portal("south", 5, incoming=True, **portal_kw)
    cb.carve_portal("north", 5, incoming=False, pool=pool_cham, priority=8, **portal_kw)
    cb.carve_portal("west", 5, incoming=False, pool=pool_side, priority=5, **portal_kw)
    pieces["corridor_b"] = cb

    # 4. CHAMBER A (13x15x13): Specimen Containment & Telemetry Bay
    cha = DungeonPieceBuilder(f"{slug}_chamber_a", 13, 15, 13, connector_id=conn)
    cha.enclosed_shell(FERRO, BULK, DECK, FERRO, wall_accent=LED_C)
    build_chamber_upper_ledge(cha, deck_block=DECK, pillar_block=COL, stair_block=STAIRS, y_ledge=5)
    # Glowing specimen tubes along lower observation walls
    for z in (4, 6, 8):
        cha.decor(3, 2, z, "latexcraft:v3_decor_specimen_tube", "east", "2")
        cha.decor(9, 2, z, "latexcraft:v3_decor_specimen_tube", "west", "2")
    cha.decor(6, 2, 6, "latexcraft:v3_decor_control_console", "south", "2")
    cha.decor(1, 7, 6, "latexcraft:v3_decor_pressure_gauge_panel", "east", "2")
    cha.decor(11, 7, 6, "latexcraft:v3_decor_vent_fan_louver", "west", "2")
    for x in range(1, 12):
        cha.pipe(x, 11, 6, "true")
    cha.pipe(6, 12, 6, "true")
    cha.chest(1, 6, 4, "east", lt_hall)
    cha.chest(11, 6, 4, "west", lt_hall)
    cha.spawner(5, 2, 8, "latexcraft:v3_chrome_drone_automaton", spawn_count=1, max_nearby=3)
    cha.spawner(7, 2, 8, "latexcraft:latex_drone", spawn_count=1, max_nearby=3)
    cha.carve_portal("south", 6, incoming=True, **portal_kw)
    cha.carve_portal("north", 6, incoming=False, pool=pool_caps, priority=4, **portal_kw)
    pieces["chamber_a"] = cha

    # 5. CHAMBER B (13x15x13): Heavy Polymer Machinery Bay
    chb = DungeonPieceBuilder(f"{slug}_chamber_b", 13, 15, 13, connector_id=conn)
    chb.enclosed_shell(FERRO, BULK, DECK, FERRO, wall_accent=GIRDER)
    for cx in (3, 9):
        for cz in (3, 9):
            chb.pillar(cx, 2, 12, cz, COL)
    # Authentic V3 industrial machines hooked into pressurized pipes!
    chb.set(2, 2, 5, "latexcraft:industrial_vulcanizer", {"facing": "east", "lit": "true"})
    chb.set(2, 2, 7, "latexcraft:polymer_extruder", {"facing": "east", "lit": "true"})
    chb.set(10, 2, 5, "latexcraft:polymer_centrifuge", {"facing": "west", "active": "true"})
    chb.set(10, 2, 7, "latexcraft:steel_rubber_laminator", {"facing": "west", "lit": "true"})
    chb.decor(6, 2, 6, "latexcraft:v3_decor_fluid_manifold_hub", "south", "2")
    for y in range(3, 11):
        chb.pipe(6, y, 6, "true")
    for x in range(2, 11):
        chb.pipe(x, 10, 6, "true")
    chb.decor(6, 2, 4, "latexcraft:v3_decor_hazard_beacon", "south", "2")
    chb.chest(2, 2, 2, "south", lt_vault)
    chb.chest(10, 2, 2, "south", lt_vault)
    chb.spawner(6, 2, 9, "latexcraft:v3_ferro_polymer_sentinel", spawn_count=1, max_nearby=2)
    chb.carve_portal("south", 6, incoming=True, **portal_kw)
    chb.carve_portal("north", 6, incoming=False, pool=pool_caps, priority=4, **portal_kw)
    pieces["chamber_b"] = chb

    # 6. SIDE ROOM (9x11x9): Security Checkpoint Alcove
    sr = DungeonPieceBuilder(f"{slug}_side_room", 9, 11, 9, connector_id=conn)
    sr.enclosed_shell(FERRO, RUBBER, DECK, FERRO, wall_accent=LED_C)
    sr.decor(4, 2, 2, "latexcraft:v3_decor_control_console", "south", "2")
    sr.decor(2, 2, 2, "latexcraft:v3_decor_hazard_beacon", "south", "2")
    sr.decor(6, 2, 2, "latexcraft:v3_decor_specimen_tube", "south", "1")
    sr.decor(1, 4, 4, "latexcraft:v3_decor_vent_fan_louver", "east", "1")
    sr.decor(7, 4, 4, "latexcraft:v3_decor_emergency_shutoff_lever", "west")
    sr.chest(4, 2, 1, "south", lt_hall)
    sr.carve_portal("south", 4, incoming=True, **portal_kw)
    pieces["side_room"] = sr

    # 7. CAP VAULT (9x11x9): Armored Ferro-Polymer Armory Vault (universal fallback)
    cv = DungeonPieceBuilder(f"{slug}_cap_vault", 9, 11, 9, connector_id=conn)
    cv.enclosed_shell(FERRO, BULK, DECK, FERRO, wall_accent=LED_R)
    cv.set(4, 2, 2, FP_BLK)
    cv.set(3, 2, 1, CF_BLK)
    cv.set(5, 2, 1, CF_BLK)
    cv.decor(4, 3, 2, "latexcraft:v3_decor_hazard_beacon", "south", "2")
    cv.chest(2, 2, 1, "south", lt_vault)
    cv.chest(6, 2, 1, "south", lt_vault)
    cv.decor(1, 4, 4, "latexcraft:v3_decor_pressure_gauge_panel", "east", "2")
    cv.decor(7, 4, 4, "latexcraft:v3_decor_emergency_shutoff_lever", "west")
    cv.carve_portal("south", 4, incoming=True, **portal_kw)
    pieces["cap_vault"] = cv

    meta = {
        "slug": slug,
        "en_name": "Containment Sublevel 9",
        "it_name": "Sottolivello di Contenimento 9",
        "y_min": -20,
        "y_max": 18,
        "biomes": [
            "latexcraft:v3_cave_vulcanized_dripstone_chasm",
            "latexcraft:v3_cave_obsidian_root_tunnels",
            "latexcraft:v3_cave_sunken_fanatic_catacombs",
            "latexcraft:v3_cave_hanging_tendril_caverns",
            "latexcraft:v3_cave_abyssal_geode_labyrinth",
            "latexcraft:v3_crys_shattered_containment_grounds",
            "latexcraft:v3_crys_chrome_monolith_plains",
            "latexcraft:containment_citadel_grounds",
            "latexcraft:rubber_wastes",
            "latexcraft:metallic_canopy_glades",
            "latexcraft:v3_lush_primeval_rubber_rainforest",
            "latexcraft:velvet_rubber_forest",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:v3_ferro_polymer_sentinel", "count": 1, "weight": 6},
                    {"type": "latexcraft:v3_chrome_drone_automaton", "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}, "weight": 10},
                    {"type": "latexcraft:latex_drone", "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}, "weight": 8},
                    {"type": "latexcraft:spire_sentinel", "count": 1, "weight": 5},
                ],
            }
        },
        "loot_tables": {
            f"{slug}_hall": {
                "pools": [
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:ferro_polymer_plate", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "latexcraft:chrome_ferrite_plate", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "latexcraft:elastium_sheet", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 6}}},
                            {"type": "minecraft:item", "name": "latexcraft:polymer_extruder_cable", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 8}}},
                            {"type": "minecraft:item", "name": "latexcraft:polymer_extruder_tubing", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 7}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:vulcanizer_hardened_core", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "latexcraft:steel_laminator_hydraulic_seal", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 4}}},
                            {"type": "minecraft:item", "name": "latexcraft:filter_cartridge", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "latexcraft:v3_decor_hazard_beacon", "weight": 6},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "minecraft:iron_ingot", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 4, "max": 10}}},
                            {"type": "minecraft:item", "name": "minecraft:redstone", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 6, "max": 14}}},
                            {"type": "minecraft:item", "name": "minecraft:diamond", "weight": 6, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                        ],
                    },
                ]
            },
            f"{slug}_vault": {
                "pools": [
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:industrial_vulcanizer", "weight": 4},
                            {"type": "minecraft:item", "name": "latexcraft:polymer_extruder", "weight": 4},
                            {"type": "minecraft:item", "name": "latexcraft:rubber_steel_chestplate", "weight": 5},
                            {"type": "minecraft:item", "name": "latexcraft:tactical_gas_mask", "weight": 5},
                            {"type": "minecraft:item", "name": "latexcraft:music_disc_obsidian_citadel", "weight": 4},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:polymer_extruder_weapon_chassis", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 2}}},
                            {"type": "minecraft:item", "name": "latexcraft:steel_laminator_armored_plate", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "latexcraft:infusion_chamber_coil_cell", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "latexcraft:ferro_polymer_ingot", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 7}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "minecraft:diamond", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "minecraft:netherite_scrap", "weight": 3},
                            {"type": "minecraft:item", "name": "minecraft:golden_apple", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 2}}},
                        ],
                    },
                ]
            },
        },
    }
    return pieces, meta


# ---------------------------------------------------------------------------
# Dungeon 6: v3_str_dung_deep_elastomer_reliquary (Deepest -44..-16 Vault)
# ---------------------------------------------------------------------------


def build_deep_elastomer_reliquary() -> tuple[dict[str, DungeonPieceBuilder], dict[str, Any]]:
    slug = "v3_str_dung_deep_elastomer_reliquary"
    conn = f"{MOD_ID}:{slug}_portal"
    lt_hall = f"{MOD_ID}:chests/{slug}_hall"
    lt_vault = f"{MOD_ID}:chests/{slug}_vault"
    pool_corr = f"{MOD_ID}:{slug}_corridors"
    pool_cham = f"{MOD_ID}:{slug}_chambers"
    pool_side = f"{MOD_ID}:{slug}_side"
    pool_caps = f"{MOD_ID}:{slug}_caps"

    OBS_BR = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
    MONOLITH = "latexcraft:v3_struct_temple_monolith_block"
    ABY_ROCK = "latexcraft:v3_geo_rock_abyssal_stone"
    POL_ROCK = "latexcraft:v3_geo_rock_gloss_polished"
    RUNE = "latexcraft:v3_struct_crimson_rune_tile"
    MOSAIC = "latexcraft:v3_struct_luminous_mosaic_floor"
    PILLAR = "latexcraft:v3_struct_caldera_arena_pillar"
    STAIRS = "latexcraft:v3_struct_obsidian_fortress_stairs"
    SLAB = "latexcraft:v3_struct_obsidian_fortress_slab"
    WALL = "latexcraft:v3_struct_obsidian_fortress_wall"
    CRY_OBS = "minecraft:crying_obsidian"
    AETHER_BLK = "latexcraft:aether_elastomer_block"
    AETHER_ORE = "latexcraft:abyssal_aether_elastomer_ore"
    ABYL_BLK = "latexcraft:abyssal_latexite_block"
    PR_CL = "latexcraft:v3_geo_gem_prismatic_cluster_large"

    portal_kw = dict(frame_pillar=PILLAR, frame_trim=CRY_OBS, floor_block=POL_ROCK, stair_block=STAIRS, slab_block=SLAB)
    pieces: dict[str, DungeonPieceBuilder] = {}

    # 1. START HUB (19x17x19): Primordial Seal Rotunda
    s = DungeonPieceBuilder(f"{slug}_start", 19, 17, 19, connector_id=conn)
    s.enclosed_shell(ABY_ROCK, OBS_BR, POL_ROCK, MONOLITH, wall_accent=CRY_OBS)
    build_mezzanine_ring(s, deck_block=OBS_BR, railing_block=WALL, pillar_block=PILLAR, stair_block=STAIRS, y_deck=6)
    # Central primordial Aether-Elastomer & Crimson Rune seal altar
    s.fill(7, 1, 7, 11, 1, 11, RUNE)
    s.fill(8, 2, 8, 10, 2, 10, MONOLITH)
    s.set(9, 2, 9, AETHER_BLK)
    s.decor(9, 3, 9, "latexcraft:v3_decor_ancient_seal_monolith", "south", "2")
    for cx, cz in ((7, 7), (11, 7), (7, 11), (11, 11)):
        s.decor(cx, 2, cz, "latexcraft:v3_decor_illuminated_waystone", "north", "2")
    # Petrified tendril arches framing the 4 approaches
    s.decor(9, 2, 6, "latexcraft:v3_decor_petrified_tendril_arch", "north", "1")
    s.decor(9, 2, 12, "latexcraft:v3_decor_petrified_tendril_arch", "south", "1")
    s.decor(6, 2, 9, "latexcraft:v3_decor_petrified_tendril_arch", "west", "1")
    s.decor(12, 2, 9, "latexcraft:v3_decor_petrified_tendril_arch", "east", "1")
    # Hanging bioluminescent curtains & obsidian needles from ceiling y=15
    for cx, cz in ((6, 6), (12, 6), (6, 12), (12, 12)):
        s.hanging_vine(cx, 14, cz, "latexcraft:v3_flora_vine_biolum_curtain", 3)
    s.set(9, 14, 9, "latexcraft:v3_geo_spire_emissive_obsidian_needle", {"hanging": "true", "waterlogged": "false", "latex_fluid": "none"})
    # Upper gallery trophy plinths, Aether-Elastomer ore seams & chests
    s.decor(9, 7, 1, "latexcraft:v3_decor_boss_trophy_plinth", "south", "2")
    s.decor(9, 7, 17, "latexcraft:v3_decor_ancient_seal_monolith", "north", "2")
    s.set(0, 8, 4, AETHER_ORE)
    s.set(18, 8, 14, AETHER_ORE)
    s.chest(2, 7, 1, "south", lt_hall)
    s.chest(16, 7, 17, "north", lt_hall)
    s.chest(1, 7, 15, "east", lt_vault)
    s.chest(17, 7, 4, "west", lt_vault)
    for x in (6, 12):
        s.decor(x, 10, 1, "latexcraft:v3_decor_wall_sconce_biolum", "south", "1")
        s.decor(x, 10, 17, "latexcraft:v3_decor_wall_sconce_biolum", "north", "1")
    # Guarded by Drill-Worms & Echo-Stalkers!
    s.spawner(4, 2, 4, "latexcraft:v3_subterranean_drill_worm", spawn_count=1, max_nearby=2)
    s.spawner(14, 2, 14, "latexcraft:v3_cavern_echo_stalker", spawn_count=1, max_nearby=2)
    for edge in ("north", "south", "east", "west"):
        s.carve_portal(edge, 9, incoming=False, pool=pool_corr, priority=10, **portal_kw)
    pieces["start"] = s

    # 2. CORRIDOR A (11x13x11): Drill-Bored Obsidian Tunnel
    ca = DungeonPieceBuilder(f"{slug}_corridor_a", 11, 13, 11, connector_id=conn)
    ca.enclosed_shell(ABY_ROCK, OBS_BR, POL_ROCK, MONOLITH, wall_accent=CRY_OBS)
    ca.decor(5, 2, 3, "latexcraft:v3_decor_petrified_tendril_arch", "north", "1")
    ca.decor(5, 2, 7, "latexcraft:v3_decor_petrified_tendril_arch", "south", "1")
    ca.set(2, 2, 3, "latexcraft:v3_geo_spire_emissive_obsidian_needle", {"hanging": "false", "waterlogged": "false", "latex_fluid": "none"})
    ca.set(8, 2, 7, "latexcraft:v3_geo_spire_abyssal_glow_fang", {"hanging": "false", "waterlogged": "false", "latex_fluid": "none"})
    ca.set(4, 2, 5, "latexcraft:latex_goo_trap", {"temporary": "false"})
    ca.set(6, 2, 5, "latexcraft:latex_goo_trap", {"temporary": "false"})
    ca.hanging_vine(5, 10, 5, "latexcraft:v3_flora_vine_biolum_curtain", 2)
    ca.decor(9, 5, 4, "latexcraft:v3_decor_wall_sconce_biolum", "west", "1")
    ca.carve_portal("south", 5, incoming=True, **portal_kw)
    ca.carve_portal("north", 5, incoming=False, pool=pool_cham, priority=8, **portal_kw)
    ca.carve_portal("west", 5, incoming=False, pool=pool_side, priority=5, **portal_kw)
    pieces["corridor_a"] = ca

    # 3. CORRIDOR B (11x13x11): Echoing Monolith Gallery
    cb = DungeonPieceBuilder(f"{slug}_corridor_b", 11, 13, 11, connector_id=conn)
    cb.enclosed_shell(ABY_ROCK, MONOLITH, MOSAIC, MONOLITH, wall_accent=OBS_BR)
    cb.decor(2, 2, 2, "latexcraft:v3_decor_ancient_seal_monolith", "east", "2")
    cb.decor(8, 2, 8, "latexcraft:v3_decor_ancient_seal_monolith", "west", "2")
    cb.decor(8, 2, 2, "latexcraft:v3_decor_illuminated_waystone", "west", "2")
    cb.decor(2, 2, 8, "latexcraft:v3_decor_obsidian_brazier_cyan", "east", "1")
    cb.set(9, 3, 5, AETHER_ORE)
    cb.set(5, 10, 5, "latexcraft:v3_geo_spire_abyssal_glow_fang", {"hanging": "true", "waterlogged": "false", "latex_fluid": "none"})
    cb.carve_portal("south", 5, incoming=True, **portal_kw)
    cb.carve_portal("north", 5, incoming=False, pool=pool_cham, priority=8, **portal_kw)
    cb.carve_portal("west", 5, incoming=False, pool=pool_side, priority=5, **portal_kw)
    pieces["corridor_b"] = cb

    # 4. CHAMBER A (13x15x13): Burrower Excavation Crypt
    cha = DungeonPieceBuilder(f"{slug}_chamber_a", 13, 15, 13, connector_id=conn)
    cha.enclosed_shell(ABY_ROCK, OBS_BR, POL_ROCK, MONOLITH, wall_accent=CRY_OBS)
    build_chamber_upper_ledge(cha, deck_block=MONOLITH, pillar_block=PILLAR, stair_block=STAIRS, y_ledge=5)
    # Exposed Aether-Elastomer & Abyssal-Latexite veins
    cha.set(1, 2, 5, AETHER_ORE)
    cha.set(1, 3, 7, ABYL_BLK)
    cha.set(11, 2, 5, AETHER_ORE)
    cha.set(11, 3, 7, ABYL_BLK)
    cha.decor(6, 2, 6, "latexcraft:v3_decor_ancient_seal_monolith", "south", "2")
    cha.decor(6, 2, 4, "latexcraft:v3_decor_petrified_tendril_arch", "south", "1")
    cha.hanging_vine(6, 12, 6, "latexcraft:v3_flora_vine_biolum_curtain", 3)
    cha.chest(1, 6, 4, "east", lt_hall)
    cha.chest(11, 6, 4, "west", lt_hall)
    cha.spawner(4, 2, 7, "latexcraft:v3_subterranean_drill_worm", spawn_count=1, max_nearby=2)
    cha.spawner(8, 2, 7, "latexcraft:obsidian_cave_centipede", spawn_count=1, max_nearby=2)
    cha.carve_portal("south", 6, incoming=True, **portal_kw)
    cha.carve_portal("north", 6, incoming=False, pool=pool_caps, priority=4, **portal_kw)
    pieces["chamber_a"] = cha

    # 5. CHAMBER B (13x15x13): Echo-Stalker Reliquary Hall
    chb = DungeonPieceBuilder(f"{slug}_chamber_b", 13, 15, 13, connector_id=conn)
    chb.enclosed_shell(ABY_ROCK, MONOLITH, MOSAIC, MONOLITH, wall_accent=OBS_BR)
    for cx in (3, 9):
        for cz in (3, 9):
            chb.pillar(cx, 2, 12, cz, PILLAR)
    chb.fill(5, 1, 5, 7, 1, 7, RUNE)
    chb.fill(5, 2, 5, 7, 2, 7, OBS_BR)
    chb.set(6, 2, 6, AETHER_BLK)
    chb.decor(6, 3, 6, "latexcraft:v3_decor_boss_trophy_plinth", "south", "2")
    chb.decor(4, 2, 4, "latexcraft:v3_decor_emissive_rune_pedestal", "south", "2")
    chb.decor(8, 2, 4, "latexcraft:v3_decor_emissive_rune_pedestal", "south", "2")
    chb.gem_cluster(1, 4, 6, PR_CL, "east")
    chb.gem_cluster(11, 4, 6, PR_CL, "west")
    chb.chest(2, 2, 2, "south", lt_vault)
    chb.chest(10, 2, 2, "south", lt_vault)
    chb.spawner(4, 2, 8, "latexcraft:v3_cavern_echo_stalker", spawn_count=1, max_nearby=2)
    chb.spawner(8, 2, 8, "latexcraft:v3_goo_mimic_chest", spawn_count=1, max_nearby=2)
    chb.carve_portal("south", 6, incoming=True, **portal_kw)
    chb.carve_portal("north", 6, incoming=False, pool=pool_caps, priority=4, **portal_kw)
    pieces["chamber_b"] = chb

    # 6. SIDE ROOM (9x11x9): Sealed Waystone Vestibule
    sr = DungeonPieceBuilder(f"{slug}_side_room", 9, 11, 9, connector_id=conn)
    sr.enclosed_shell(ABY_ROCK, OBS_BR, POL_ROCK, MONOLITH, wall_accent=CRY_OBS)
    sr.decor(4, 2, 2, "latexcraft:v3_decor_illuminated_waystone", "south", "2")
    sr.decor(2, 2, 2, "latexcraft:v3_decor_obsidian_brazier_black", "south", "1")
    sr.decor(6, 2, 2, "latexcraft:v3_decor_cracked_vault_lockbox", "south", "1")
    sr.chest(4, 2, 1, "south", lt_hall)
    sr.hanging_vine(4, 8, 4, "latexcraft:v3_flora_vine_biolum_curtain", 2)
    sr.carve_portal("south", 4, incoming=True, **portal_kw)
    pieces["side_room"] = sr

    # 7. CAP VAULT (9x11x9): Aether-Elastomer Inner Sanctum (universal fallback)
    cv = DungeonPieceBuilder(f"{slug}_cap_vault", 9, 11, 9, connector_id=conn)
    cv.enclosed_shell(ABY_ROCK, MONOLITH, MOSAIC, MONOLITH, wall_accent=CRY_OBS)
    cv.fill(3, 1, 2, 5, 1, 4, RUNE)
    cv.set(4, 2, 2, AETHER_BLK)
    cv.set(3, 2, 1, AETHER_ORE)
    cv.set(5, 2, 1, AETHER_ORE)
    cv.decor(4, 3, 2, "latexcraft:v3_decor_ancient_seal_monolith", "south", "2")
    cv.chest(2, 2, 1, "south", lt_vault)
    cv.chest(6, 2, 1, "south", lt_vault)
    cv.decor(1, 4, 4, "latexcraft:v3_decor_wall_sconce_biolum", "east", "1")
    cv.decor(7, 4, 4, "latexcraft:v3_decor_wall_sconce_biolum", "west", "1")
    cv.carve_portal("south", 4, incoming=True, **portal_kw)
    pieces["cap_vault"] = cv

    meta = {
        "slug": slug,
        "en_name": "Deep Elastomer Reliquary",
        "it_name": "Reliquiario Profondo dell'Elastomero",
        "y_min": -44,
        "y_max": -16,
        "biomes": [
            "latexcraft:v3_cave_deep_elastomer_core",
            "latexcraft:v3_cave_abyssal_geode_labyrinth",
            "latexcraft:v3_cave_molten_latex_magma_vault",
            "latexcraft:v3_cave_sunken_fanatic_catacombs",
            "latexcraft:v3_cave_obsidian_root_tunnels",
            "latexcraft:v3_cave_vulcanized_dripstone_chasm",
            "latexcraft:v3_cave_flooded_biolum_grotto",
            "latexcraft:v3_cave_hanging_tendril_caverns",
            "latexcraft:v3_cave_liquid_white_aquifers",
            "latexcraft:v3_cave_spore_lantern_hollows",
            "latexcraft:obsidian_magma_abyss",
            "latexcraft:bioluminescent_geode_caverns",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:v3_subterranean_drill_worm", "count": 1, "weight": 8},
                    {"type": "latexcraft:v3_cavern_echo_stalker", "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}, "weight": 9},
                    {"type": "latexcraft:v3_goo_mimic_chest", "count": 1, "weight": 6},
                    {"type": "latexcraft:obsidian_cave_centipede", "count": 1, "weight": 5},
                    {"type": "latexcraft:stalactite_lurker", "count": 1, "weight": 5},
                ],
            }
        },
        "loot_tables": {
            f"{slug}_hall": {
                "pools": [
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:aether_elastomer_shard", "weight": 11, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 4}}},
                            {"type": "minecraft:item", "name": "latexcraft:aether_elastomer_dust", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "latexcraft:abyssal_latexite_ingot", "weight": 10, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 5}}},
                            {"type": "minecraft:item", "name": "latexcraft:prismatic_amber_gem", "weight": 9, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 4}}},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:v3_decor_ancient_seal_monolith", "weight": 5},
                            {"type": "minecraft:item", "name": "latexcraft:v3_decor_illuminated_waystone", "weight": 6},
                            {"type": "minecraft:item", "name": "latexcraft:steel_laminator_boss_armor_lining", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 2}}},
                            {"type": "minecraft:item", "name": "latexcraft:elixir_obsidian_aegis", "weight": 7},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "minecraft:diamond", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 4}}},
                            {"type": "minecraft:item", "name": "minecraft:crying_obsidian", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 6}}},
                            {"type": "minecraft:item", "name": "minecraft:golden_apple", "weight": 6},
                        ],
                    },
                ]
            },
            f"{slug}_vault": {
                "pools": [
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:aether_elastomer_shard", "weight": 12, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 7}}},
                            {"type": "minecraft:item", "name": "latexcraft:aether_elastomer_ingot", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "latexcraft:infusion_chamber_aether_core", "weight": 6, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 2}}},
                            {"type": "minecraft:item", "name": "latexcraft:abyssal_latexite_block", "weight": 5},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                        "entries": [
                            {"type": "minecraft:item", "name": "latexcraft:obsidian_relic_pedestal", "weight": 6},
                            {"type": "minecraft:item", "name": "latexcraft:rubber_steel_maul", "weight": 5},
                            {"type": "minecraft:item", "name": "latexcraft:processed_latex_orb", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 2, "max": 4}}},
                            {"type": "minecraft:item", "name": "latexcraft:music_disc_boss_sovereigns", "weight": 4},
                        ],
                    },
                    {
                        "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                        "entries": [
                            {"type": "minecraft:item", "name": "minecraft:diamond", "weight": 8, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 3, "max": 6}}},
                            {"type": "minecraft:item", "name": "minecraft:netherite_scrap", "weight": 5, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 2}}},
                            {"type": "minecraft:item", "name": "minecraft:golden_apple", "weight": 7, "modifier": {"type": "minecraft:set_count", "count": {"type": "minecraft:uniform", "min": 1, "max": 3}}},
                            {"type": "minecraft:item", "name": "minecraft:enchanted_golden_apple", "weight": 2},
                        ],
                    },
                ]
            },
        },
    }
    return pieces, meta


# ---------------------------------------------------------------------------
# 3D Jigsaw Assembly & 4-Rotation Invariance Simulator
# ---------------------------------------------------------------------------


def rotate_pos_cw(x: int, y: int, z: int, sx: int, sz: int, steps: int) -> tuple[int, int, int]:
    steps %= 4
    if steps == 0:
        return (x, y, z)
    if steps == 1:
        return (sz - 1 - z, y, x)
    if steps == 2:
        return (sx - 1 - x, y, sz - 1 - z)
    return (z, y, sx - 1 - x)


def rotate_dir_cw(d: str, steps: int) -> str:
    for _ in range(steps % 4):
        d = CW_ROTATE_DIR.get(d, d)
    return d


def simulate_jigsaw_assembly(slug: str, pieces: dict[str, DungeonPieceBuilder]) -> dict[str, Any]:
    """
    Deterministic full 3D MC 26.4 Jigsaw assembly simulator for a dungeon:
    Verifies 17/17 connected rooms, 0 bounding-box overlaps, 100% portal alignment,
    and computes exact assembled X x Y x Z footprint.
    """
    pool_map = {
        f"{MOD_ID}:{slug}_corridors": ["corridor_a", "corridor_b"],
        f"{MOD_ID}:{slug}_chambers": ["chamber_a", "chamber_b"],
        f"{MOD_ID}:{slug}_side": ["side_room"],
        f"{MOD_ID}:{slug}_caps": ["cap_vault"],
    }

    placed: list[dict[str, Any]] = []
    boxes: list[tuple[int, int, int, int, int, int, str]] = []

    def overlaps(box: tuple[int, int, int, int, int, int]) -> bool:
        x0, y0, z0, x1, y1, z1 = box
        for bx0, by0, bz0, bx1, by1, bz1, _ in boxes:
            if x0 <= bx1 and x1 >= bx0 and y0 <= by1 and y1 >= by0 and z0 <= bz1 and z1 >= bz0:
                return True
        return False

    start_p = pieces["start"]
    s_box = (0, 0, 0, start_p.sx - 1, start_p.sy - 1, start_p.sz - 1)
    boxes.append((*s_box, "start"))
    placed.append({"piece": "start", "origin": (0, 0, 0), "rot": 0, "depth": 0})

    queue: collections.deque[tuple[str, tuple[int, int, int], int, int]] = collections.deque()
    queue.append(("start", (0, 0, 0), 0, 0))
    pick_counter = 0

    while queue:
        pname, (ox, oy, oz), rot, depth = queue.popleft()
        if depth >= 3:
            continue
        pb = pieces[pname]
        outgoing = [j for j in pb.get_jigsaws() if j["pool"] != "minecraft:empty"]
        outgoing.sort(key=lambda j: -j["priority"])

        for j in outgoing:
            lx, ly, lz = rotate_pos_cw(*j["pos"], pb.sx, pb.sz, rot)
            w_facing = rotate_dir_cw(j["facing"], rot)
            dx, dy, dz = DIR_DELTA[w_facing]
            target_wx, target_wy, target_wz = ox + lx + dx, oy + ly + dy, oz + lz + dz
            need_in_facing = OPPOSITE_DIR[w_facing]

            cands = pool_map[j["pool"]]
            cand_name = cands[pick_counter % len(cands)]
            pick_counter += 1
            cb = pieces[cand_name]
            inc_list = [cj for cj in cb.get_jigsaws() if cj["name"] == j["target"]]
            assert len(inc_list) == 1, f"[{slug}] {cand_name} must have exactly 1 incoming portal"
            inc = inc_list[0]

            # Find rotation aligning incoming portal to need_in_facing
            matched_rot = None
            for r in range(4):
                if rotate_dir_cw(inc["facing"], r) == need_in_facing:
                    matched_rot = r
                    break
            assert matched_rot is not None
            rlx, rly, rlz = rotate_pos_cw(*inc["pos"], cb.sx, cb.sz, matched_rot)
            cox = target_wx - rlx
            coy = target_wy - rly
            coz = target_wz - rlz
            rsx, rsz = (cb.sx, cb.sz) if matched_rot % 2 == 0 else (cb.sz, cb.sx)
            c_box = (cox, coy, coz, cox + rsx - 1, coy + cb.sy - 1, coz + rsz - 1)
            assert not overlaps(c_box), (
                f"[{slug}] Jigsaw bounding-box overlap placing {cand_name} at {c_box} from {pname} (depth={depth})"
            )
            boxes.append((*c_box, cand_name))
            placed.append({"piece": cand_name, "origin": (cox, coy, coz), "rot": matched_rot, "depth": depth + 1})
            queue.append((cand_name, (cox, coy, coz), matched_rot, depth + 1))

    min_x = min(b[0] for b in boxes)
    min_y = min(b[1] for b in boxes)
    min_z = min(b[2] for b in boxes)
    max_x = max(b[3] for b in boxes)
    max_y = max(b[4] for b in boxes)
    max_z = max(b[5] for b in boxes)

    assert len(placed) == 17, f"[{slug}] Expected 17 assembled rooms, got {len(placed)}"
    return {
        "rooms": len(placed),
        "span_x": max_x - min_x + 1,
        "span_y": max_y - min_y + 1,
        "span_z": max_z - min_z + 1,
        "max_radius": max(abs(min_x), abs(max_x), abs(min_z), abs(max_z)),
    }


def verify_four_rotations(pb: DungeonPieceBuilder) -> None:
    for rot in range(4):
        rsx, rsz = (pb.sx, pb.sz) if rot % 2 == 0 else (pb.sz, pb.sx)
        seen: set[tuple[int, int, int]] = set()
        for x, y, z in pb.grid.keys():
            rx, ry, rz = rotate_pos_cw(x, y, z, pb.sx, pb.sz, rot)
            assert 0 <= rx < rsx and 0 <= ry < pb.sy and 0 <= rz < rsz
            assert (rx, ry, rz) not in seen
            seen.add((rx, ry, rz))


# ---------------------------------------------------------------------------
# Resource Catalogs & Global Salt Uniqueness Checks
# ---------------------------------------------------------------------------


def load_blockstate_catalog() -> dict[str, dict[str, set[str]]]:
    bs_dir = ASSETS_ROOT / "blockstates"
    catalog: dict[str, dict[str, set[str]]] = {}
    for p in sorted(bs_dir.glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        props: dict[str, set[str]] = {}
        if "variants" in data:
            for k in data["variants"].keys():
                if not k:
                    continue
                for part in k.split(","):
                    pk, pv = part.split("=", 1)
                    props.setdefault(pk, set()).add(pv)
        if "multipart" in data:
            for mp in data["multipart"]:
                when = mp.get("when", {})

                def walk(w: Any) -> None:
                    if isinstance(w, dict):
                        for k, v in w.items():
                            if k in ("OR", "AND") and isinstance(v, list):
                                for item in v:
                                    walk(item)
                            else:
                                for val in str(v).split("|"):
                                    props.setdefault(k, set()).add(val)

                walk(when)
        catalog[p.stem] = props
    return catalog


def load_valid_items() -> set[str]:
    items_dir = ASSETS_ROOT / "items"
    return {f"{MOD_ID}:{p.stem}" for p in items_dir.glob("*.json")}


def load_valid_entities() -> set[str]:
    # All existing v1/v2 entity loot tables + canonical Wave 2 entity IDs from swarm specs
    ents: set[str] = set()
    ent_lt_dir = DATA_ROOT / "loot_table" / "entities"
    if ent_lt_dir.is_dir():
        for p in ent_lt_dir.glob("*.json"):
            ents.add(f"{MOD_ID}:{p.stem}")
    wave2_non_boss_entities = {
        "latexcraft:v3_fanatic_acolyte",
        "latexcraft:v3_fanatic_flagellant",
        "latexcraft:v3_fanatic_cenobite_warden",
        "latexcraft:v3_fanatic_chorister",
        "latexcraft:v3_volcanic_magma_slime",
        "latexcraft:v3_cinder_ember_wisp",
        "latexcraft:v3_obsidian_spire_golem",
        "latexcraft:v3_molten_latex_strider",
        "latexcraft:v3_ferro_polymer_sentinel",
        "latexcraft:v3_chrome_drone_automaton",
        "latexcraft:v3_prismatic_crystal_stag",
        "latexcraft:v3_cavern_echo_stalker",
        "latexcraft:v3_goo_mimic_chest",
        "latexcraft:v3_subterranean_drill_worm",
        "latexcraft:v3_abyssal_angler_eel",
        "latexcraft:v3_trench_lantern_squid",
        "latexcraft:v3_neon_jellyfish_drifter",
        "latexcraft:v3_cave_aquifer_newt",
    }
    ents |= wave2_non_boss_entities
    return ents


def verify_global_salt_uniqueness(salt: int) -> None:
    # Check all LatexCraft structure_sets
    for p in WG_SET_DIR.glob("*.json"):
        if p.stem == STRUCTURE_SET_ID:
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        other_salt = doc.get("placement", {}).get("salt")
        assert other_salt != salt, f"Salt {salt} collides with LatexCraft set {p.name}"
    # Check all CristelLib mod configs in repo root
    repo = MOD_ROOT
    while repo != repo.parent and not (repo / "config" / "cristellib").is_dir():
        repo = repo.parent
    cr = repo / "config" / "cristellib"
    if cr.is_dir():
        pat = re.compile(r'"salt"\s*:\s*(\d+)')
        for cfg in cr.rglob("structure_placement_config.json5"):
            if cfg.parent.name == MOD_ID:
                continue
            for m in pat.finditer(cfg.read_text(encoding="utf-8")):
                assert int(m.group(1)) != salt, f"Salt {salt} collides with CristelLib {cfg.parent.name}"


def write_and_validate_loot_table(name: str, spec: dict[str, Any], valid_latex_items: set[str]) -> None:
    rel_seq = f"{MOD_ID}:chests/{name}"
    doc = {
        "type": "minecraft:chest",
        "random_sequence": rel_seq,
        "pools": spec["pools"],
    }
    raw = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    assert '"functions"' not in raw and '"function"' not in raw, f"Legacy functions in {name}"
    assert '"conditions"' not in raw, f"Legacy conditions in {name}"
    assert "latex_tree_seeds" not in raw, f"Forbidden boss seed in {name}"

    seen_across_pools: set[str] = set()
    forbidden_junk = {"minecraft:torch", "minecraft:stick", "minecraft:dirt", "minecraft:cobblestone"}
    for pi, pool in enumerate(doc["pools"]):
        for entry in pool["entries"]:
            item = entry["name"]
            assert item not in seen_across_pools, f"Duplicate item '{item}' across pools in {name}"
            seen_across_pools.add(item)
            assert item not in forbidden_junk, f"Low-tier junk '{item}' in {name}"
            if item.startswith(f"{MOD_ID}:"):
                assert item in valid_latex_items, f"Unknown latexcraft item '{item}' in {name}"
            else:
                assert re.match(r"^minecraft:[a-z0-9_]+$", item), f"Invalid vanilla item '{item}' in {name}"

    write_json_no_bom(LOOT_CHEST_DIR / f"{name}.json", doc)


# ---------------------------------------------------------------------------
# Template Pool & Structure JSON Emitters
# ---------------------------------------------------------------------------


def make_single_element(location: str, weight: int = 1) -> dict[str, Any]:
    return {
        "weight": weight,
        "element": {
            "element_type": "minecraft:single_pool_element",
            "location": location,
            "processors": {"processors": []},
            "projection": "rigid",
        },
    }


def write_dungeon_worldgen_files(meta: dict[str, Any]) -> None:
    slug = meta["slug"]
    cap_pool = f"{MOD_ID}:{slug}_caps"

    pools = {
        f"{slug}_start": {
            "fallback": "minecraft:empty",
            "elements": [make_single_element(f"{MOD_ID}:{slug}_start", 1)],
        },
        f"{slug}_corridors": {
            "fallback": cap_pool,
            "elements": [
                make_single_element(f"{MOD_ID}:{slug}_corridor_a", 2),
                make_single_element(f"{MOD_ID}:{slug}_corridor_b", 2),
            ],
        },
        f"{slug}_chambers": {
            "fallback": cap_pool,
            "elements": [
                make_single_element(f"{MOD_ID}:{slug}_chamber_a", 2),
                make_single_element(f"{MOD_ID}:{slug}_chamber_b", 2),
            ],
        },
        f"{slug}_side": {
            "fallback": cap_pool,
            "elements": [make_single_element(f"{MOD_ID}:{slug}_side_room", 1)],
        },
        f"{slug}_caps": {
            "fallback": "minecraft:empty",
            "elements": [make_single_element(f"{MOD_ID}:{slug}_cap_vault", 1)],
        },
    }
    for pname, pdoc in pools.items():
        write_json_no_bom(POOL_DIR / f"{pname}.json", pdoc)

    # Biome has_structure tag (explicit literal biome IDs for CristelLibStructureParityTest)
    write_json_no_bom(
        HAS_STRUCT_DIR / f"{slug}.json",
        {"replace": False, "values": meta["biomes"]},
    )

    # Structure JSON (strictly underground, fully encapsulated, ignore_waterlogging)
    struct_doc = {
        "type": "minecraft:jigsaw",
        "biomes": f"#{MOD_ID}:has_structure/{slug}",
        "dimension_padding": 8,
        "liquid_settings": "ignore_waterlogging",
        "max_distance_from_center": 80,
        "size": 3,
        "spawn_overrides": meta["spawn_overrides"],
        "start_height": {
            "type": "minecraft:uniform",
            "min_inclusive": {"absolute": meta["y_min"]},
            "max_inclusive": {"absolute": meta["y_max"]},
        },
        "start_pool": f"{MOD_ID}:{slug}_start",
        "step": "underground_structures",
        "terrain_adaptation": "encapsulate",
        "use_expansion_hack": False,
    }
    write_json_no_bom(WG_STRUCT_DIR / f"{slug}.json", struct_doc)


# ---------------------------------------------------------------------------
# Main Generation & Full Self-Verification Pipeline
# ---------------------------------------------------------------------------


def main() -> int:
    bs_catalog = load_blockstate_catalog()
    valid_items = load_valid_items()
    valid_entities = load_valid_entities()
    verify_global_salt_uniqueness(STRUCTURE_SET_SALT)

    builders = [
        build_fanatic_catacombs,
        build_flooded_biolum_vault,
        build_molten_crucible_mines,
        build_abyssal_geode_prison,
        build_containment_sublevel9,
        build_deep_elastomer_reliquary,
    ]

    all_metas: list[dict[str, Any]] = []
    lang_en: dict[str, str] = {}
    lang_it: dict[str, str] = {}
    structure_biome_tags: dict[str, list[str]] = {}
    summary_entries: list[dict[str, Any]] = []
    total_nbt = 0
    total_chests = 0
    total_spawners = 0

    for fn in builders:
        pieces, meta = fn()
        slug = meta["slug"]
        all_metas.append(meta)

        # Validate & write all 7 .nbt pieces
        dungeon_chests = 0
        dungeon_spawners = 0
        for pkey, pb in pieces.items():
            pb.validate(bs_catalog, valid_entities)
            verify_four_rotations(pb)
            nbt_bytes = pb.to_nbt_bytes()
            out_path = STRUCT_DIR / f"{pb.name}.nbt"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(nbt_bytes)
            total_nbt += 1
            dungeon_chests += sum(1 for _, (bid, _, _) in pb.grid.items() if bid == "minecraft:chest")
            dungeon_spawners += sum(1 for _, (bid, _, _) in pb.grid.items() if bid == "minecraft:spawner")

        # Full 3D MC 26.4 Jigsaw assembly simulation
        sim = simulate_jigsaw_assembly(slug, pieces)

        # Write & verify MC 26.4 chest loot tables
        for lt_name, lt_spec in meta["loot_tables"].items():
            write_and_validate_loot_table(lt_name, lt_spec, valid_items)

        # Write template pools, biome tag, and worldgen structure JSON
        write_dungeon_worldgen_files(meta)

        # Collect fragment entries
        lang_en[f"structure.{MOD_ID}.{slug}"] = meta["en_name"]
        lang_it[f"structure.{MOD_ID}.{slug}"] = meta["it_name"]
        assert meta["en_name"] != meta["it_name"], f"EN == IT for {slug}"
        structure_biome_tags[slug] = meta["biomes"]
        total_chests += dungeon_chests
        total_spawners += dungeon_spawners

        summary_entries.append({
            "id": f"{MOD_ID}:{slug}",
            "tier": "underground_dungeon",
            "y_range": [meta["y_min"], meta["y_max"]],
            "piece_count": len(pieces),
            "assembled_rooms": sim["rooms"],
            "assembled_span": [sim["span_x"], sim["span_y"], sim["span_z"]],
            "chests_across_pieces": dungeon_chests,
            "spawners_across_pieces": dungeon_spawners,
            "loot_tables": [f"{MOD_ID}:chests/{k}" for k in meta["loot_tables"].keys()],
        })

        print(
            f"[OK] {slug:38s} | Y={meta['y_min']:3d}..{meta['y_max']:+3d} "
            f"| {len(pieces)} NBTs -> {sim['rooms']} rooms ({sim['span_x']}x{sim['span_y']}x{sim['span_z']}) "
            f"| chests={dungeon_chests} spawners={dungeon_spawners}"
        )

    # Write unified underground structure_set
    set_doc = {
        "placement": {
            "type": "minecraft:random_spread",
            "spacing": STRUCTURE_SET_SPACING,
            "separation": STRUCTURE_SET_SEPARATION,
            "salt": STRUCTURE_SET_SALT,
        },
        "structures": [
            {"structure": f"{MOD_ID}:{m['slug']}", "weight": 1}
            for m in all_metas
        ],
    }
    write_json_no_bom(WG_SET_DIR / f"{STRUCTURE_SET_ID}.json", set_doc)

    # Write V3 fragment (strict V3_FRAGMENT_SCHEMA.md compliance)
    fragment = {
        "schema_version": 1,
        "worker": "lc2-str-dungeons",
        "lang_en": lang_en,
        "lang_it": lang_it,
        "structure_tags": {
            "v3_underground_dungeons": [f"{MOD_ID}:{m['slug']}" for m in all_metas],
        },
        "structure_biome_tags": structure_biome_tags,
        "structures_meta": {
            "structure_set": f"{MOD_ID}:{STRUCTURE_SET_ID}",
            "spacing": STRUCTURE_SET_SPACING,
            "separation": STRUCTURE_SET_SEPARATION,
            "salt": STRUCTURE_SET_SALT,
            "total_dungeons": len(all_metas),
            "total_nbt_pieces": total_nbt,
            "dungeons": summary_entries,
        },
    }
    write_json_no_bom(FRAGMENT_PATH, fragment)

    print(
        f"\nALL 6 UNDERGROUND DUNGEONS GENERATED & VERIFIED: "
        f"{total_nbt} NBTs, 30 template_pools, 12 loot_tables, 1 structure_set (salt={STRUCTURE_SET_SALT}), "
        f"total_chests={total_chests}, total_spawners={total_spawners}, 0 invalid blocks, 0 overlaps, 0 floating!"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
