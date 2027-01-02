#!/usr/bin/env python3
"""
Deterministic MC 26.4 Multi-Piece Jigsaw Generator for the 3 Colossal (Immani)
LatexCraft V3 Fanatic Cathedrals & Basilicas (owner: lc2-str-colossal-1).

Generates:
  1. latexcraft:v3_str_col_cathedral_grand_basilica   (71 x 64 x 75, 8 unique NBT pieces -> 9 assembled)
     "Grand Basilica of the Black Sheen"
     Cruciform gothic high cathedral with twin 64-block bell-spires, soaring octagonal
     crossing lantern spire, flying-buttressed nave, east/west transepts with 7x7 stained-latex
     rose windows, semicircular sanctuary apse with colossal 9x9 rose window & high altar,
     climbable bell-tower stairs, and interconnected subterranean reliquary crypt wings.

  2. latexcraft:v3_str_col_cathedral_crimson_abbey    (71 x 62 x 71, 6 unique NBT pieces -> 6 assembled)
     "Crimson Abbey of Vulcanization"
     Vaulted molten-grouted gothic abbey centered on a sunken octagonal Ritual Molten-Latex Font
     (latexcraft:molten_latex_block), dual-tier vaulted choir balconies reachable via sweeping
     stairs, fortified gatehouse with crenellated brazier turrets, west/east cloister wings,
     ribbed censer belfry crown, elevated relic treasury & subterranean vulcanization crypt.

  3. latexcraft:v3_str_col_cathedral_obsidian_pantheon (73 x 64 x 73, 6 unique NBT pieces -> 6 assembled)
     "Obsidian Pantheon of the Zealots"
     Monumental circular domed monolith temple ringed internally by 12 colossal fluted/monolith
     pillars (30-degree dodecagonal ring), glowing 12-spoke crimson/mosaic rune floor mandala,
     coffered 64-block ribbed dome with open oculus lantern, hexastyle pediment portico,
     north/west/east vaulted exedrae & full circular subterranean ring cloister.

Also emits:
  - data/latexcraft/worldgen/template_pool/v3_str_col_cathedral_*.json
  - data/latexcraft/worldgen/structure/v3_str_col_cathedral_*.json
  - data/latexcraft/worldgen/structure_set/v3_str_col_cathedrals.json (spacing=88, sep=44, salt=731942851)
  - data/latexcraft/tags/worldgen/biome/has_structure/v3_str_col_cathedral_*.json
  - data/latexcraft/loot_table/chests/v3_str_col_cathedral_*.json (6 strict MC 26.4 tables)
  - tools/v3_fragments/lc2_str_colossal_1.json (strictly schema-compliant, EN/IT parity, tags + metadata)

Automated self-verification before exiting:
  - Native MC 26.4 GZIP NBT (DataVersion=5136, lowercase id/properties, mtime=0, dims <= 48x48x48).
  - Live palette validation against assets/latexcraft/blockstates/*.json & valid vanilla MC 26.4 IDs.
  - Strict blockstate property validation (waterlogged, mode, facing, axis, level, wall connections).
  - 6-neighbor BFS float=0 check on EVERY individual .nbt piece AND on each assembled cathedral.
  - Full 3D MC 26.4 Jigsaw assembly simulation (horizontal + aligned vertical) across all 4 rotations.
  - 3D 2-block-tall player walkability BFS from grand entrance to sanctums, crypts, galleries & ALL chests.
  - Liquid containment check (0 leaks for molten_latex_block), TPS-safe spawner caps, loot item validation.
  - Optional --render-qa renders top-down, isometric & cutaway PNG previews into build/qa_structures_v3/.
"""

from __future__ import annotations

import argparse
import collections
import gzip
import io
import json
import math
import pathlib
import struct
import sys
from typing import Any

# ---------------------------------------------------------------------------
# Constants & Paths
# ---------------------------------------------------------------------------

DATA_VERSION = 5136  # MC 26.4 world_version
MOD_ID = "latexcraft"
MAX_PIECE_DIM = 48

MOD_ROOT = pathlib.Path(__file__).resolve().parents[1]
RES_ROOT = MOD_ROOT / "src" / "main" / "resources"
DATA_ROOT = RES_ROOT / "data" / MOD_ID
ASSETS_ROOT = RES_ROOT / "assets" / MOD_ID
FRAG_PATH = MOD_ROOT / "tools" / "v3_fragments" / "lc2_str_colossal_1.json"

STRUCTURE_SET_ID = "v3_str_col_cathedrals"
STRUCTURE_SET_SPACING = 88
STRUCTURE_SET_SEPARATION = 44
STRUCTURE_SET_SALT = 731942851  # Unique 32-bit salt (far outside existing 842M..977M range)

# Verified Latex Fanatic Cultist & Cathedral Guardian Mobs (Wave 2 v3_fanatic_* + ModIdsV2)
MOB_FANATIC_ACOLYTE = "latexcraft:v3_fanatic_acolyte"
MOB_FANATIC_FLAGELLANT = "latexcraft:v3_fanatic_flagellant"
MOB_FANATIC_WARDEN = "latexcraft:v3_fanatic_cenobite_warden"
MOB_FANATIC_CHORISTER = "latexcraft:v3_fanatic_chorister"
MOB_CULTIST = "latexcraft:latex_cultist"
MOB_GARGOYLE = "latexcraft:obsidian_gargoyle_stalker"
MOB_SENTINEL = "latexcraft:spire_sentinel"
MOB_WRAITH = "latexcraft:prismatic_crystal_wraith"

# Block IDs (Wave 1 v3_struct_* + v3_decor_* + molten_latex_block + vanilla MC 26.4)
AIR = "minecraft:air"
CHAIN = "minecraft:iron_chain"
SOUL_LANTERN = "minecraft:soul_lantern"
LANTERN = "minecraft:lantern"
IRON_BARS = "minecraft:iron_bars"
CHEST = "minecraft:chest"
SPAWNER = "minecraft:spawner"
JIGSAW = "minecraft:jigsaw"
TINTED_GLASS = "minecraft:tinted_glass"
RED_STAINED_GLASS = "minecraft:red_stained_glass"
PURPLE_STAINED_GLASS = "minecraft:purple_stained_glass"
BLACK_STAINED_GLASS = "minecraft:black_stained_glass"
CRYING_OBSIDIAN = "minecraft:crying_obsidian"
GILDED_BLACKSTONE = "minecraft:gilded_blackstone"

# Wave 1 Temple Masonry Suite
ASHLAR = "latexcraft:v3_struct_vulcanized_ashlar_bricks"
ASHLAR_STAIRS = "latexcraft:v3_struct_vulcanized_ashlar_stairs"
ASHLAR_SLAB = "latexcraft:v3_struct_vulcanized_ashlar_slab"
ASHLAR_WALL = "latexcraft:v3_struct_vulcanized_ashlar_wall"

MONOLITH = "latexcraft:v3_struct_temple_monolith_block"
MONOLITH_STAIRS = "latexcraft:v3_struct_temple_monolith_stairs"
MONOLITH_SLAB = "latexcraft:v3_struct_temple_monolith_slab"
MONOLITH_WALL = "latexcraft:v3_struct_temple_monolith_wall"

RELIEF = "latexcraft:v3_struct_carved_fanatic_relief_bricks"
CRACKED = "latexcraft:v3_struct_cracked_temple_bricks"
WEATHERED = "latexcraft:v3_struct_weathered_temple_bricks"
MOLTEN_BRICK = "latexcraft:v3_struct_molten_grouted_temple_bricks"
FLUTED_COL = "latexcraft:v3_struct_fluted_temple_column"
ARCH_TRIM = "latexcraft:v3_struct_gothic_arch_trim"
KEYSTONE = "latexcraft:v3_struct_chiseled_sovereign_keystone"
FLAGSTONE = "latexcraft:v3_struct_temple_flagstone_paving"

# Wave 1 Volcanic Fortress & Arena Suite
OBS_BRICK = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
OBS_STAIRS = "latexcraft:v3_struct_obsidian_fortress_stairs"
OBS_SLAB = "latexcraft:v3_struct_obsidian_fortress_slab"
OBS_WALL = "latexcraft:v3_struct_obsidian_fortress_wall"
MOLTEN_BASALT = "latexcraft:v3_struct_molten_veined_basalt_brick"
CRIMSON_RUNE = "latexcraft:v3_struct_crimson_rune_tile"
CALDERA_PILLAR = "latexcraft:v3_struct_caldera_arena_pillar"

# Wave 1 Accent Glass & Mosaic
DOME_GLASS = "latexcraft:v3_struct_abyssal_dome_glass"
LUM_MOSAIC = "latexcraft:v3_struct_luminous_mosaic_floor"
PHOSPHOR_BRICK = "latexcraft:v3_struct_sunken_phosphor_bricks"

# Wave 1 Molten Fluid
MOLTEN_LATEX = "latexcraft:molten_latex_block"

# Wave 1 Fanatic Temple & Dungeon Decor Props (all DecorPropV3Block: facing, mode, waterlogged)
BRAZIER_BLACK = "latexcraft:v3_decor_obsidian_brazier_black"
BRAZIER_CRIMSON = "latexcraft:v3_decor_obsidian_brazier_crimson"
BRAZIER_CYAN = "latexcraft:v3_decor_obsidian_brazier_cyan"
BANNER_TOTEM = "latexcraft:v3_decor_fanatic_banner_totem"
RUNE_PEDESTAL = "latexcraft:v3_decor_emissive_rune_pedestal"
CHAIN_CENSER = "latexcraft:v3_decor_chain_censer"
ROSE_WINDOW = "latexcraft:v3_decor_rose_window"
EFFIGY_STATUE = "latexcraft:v3_decor_fanatic_effigy_statue"
OFFERING_BASIN = "latexcraft:v3_decor_ritual_offering_basin"
CONDUIT_OBELISK = "latexcraft:v3_decor_conduit_obelisk"
SCONCE_MOLTEN = "latexcraft:v3_decor_wall_sconce_molten"
SCONCE_BIOLUM = "latexcraft:v3_decor_wall_sconce_biolum"
CAGE_LANTERN = "latexcraft:v3_decor_suspended_cage_lantern"
LECTERN = "latexcraft:v3_decor_ornate_temple_lectern"
VELVET_CARPET = "latexcraft:v3_decor_velvet_altar_carpet"
RESONANCE_BELL = "latexcraft:v3_decor_crystal_resonance_bell"
CRUCIBLE_VAT = "latexcraft:v3_decor_molten_crucible_vat"
SEAL_MONOLITH = "latexcraft:v3_decor_ancient_seal_monolith"
TROPHY_PLINTH = "latexcraft:v3_decor_boss_trophy_plinth"
BONE_CHANDELIER = "latexcraft:v3_decor_bone_rubber_chandelier"
VAULT_LOCKBOX = "latexcraft:v3_decor_cracked_vault_lockbox"
WAYSTONE = "latexcraft:v3_decor_illuminated_waystone"

PILLAR_BLOCKS = {FLUTED_COL, CALDERA_PILLAR, CHAIN}
WALL_BLOCKS = {ASHLAR_WALL, MONOLITH_WALL, OBS_WALL}
BAR_BLOCKS = {IRON_BARS}
STAIR_BLOCKS = {ASHLAR_STAIRS, MONOLITH_STAIRS, OBS_STAIRS}
SLAB_BLOCKS = {ASHLAR_SLAB, MONOLITH_SLAB, OBS_SLAB}
FLUID_BLOCKS = {MOLTEN_LATEX}

DECOR_PROPS_ALL = {
    BRAZIER_BLACK, BRAZIER_CRIMSON, BRAZIER_CYAN, BANNER_TOTEM, RUNE_PEDESTAL,
    CHAIN_CENSER, ROSE_WINDOW, EFFIGY_STATUE, OFFERING_BASIN, CONDUIT_OBELISK,
    SCONCE_MOLTEN, SCONCE_BIOLUM, CAGE_LANTERN, LECTERN, VELVET_CARPET,
    RESONANCE_BELL, CRUCIBLE_VAT, SEAL_MONOLITH, TROPHY_PLINTH, BONE_CHANDELIER,
    VAULT_LOCKBOX, WAYSTONE,
}

NON_SOLID_FOR_WALL_CONN = (
    {AIR, CHAIN, SOUL_LANTERN, LANTERN, CHEST, SPAWNER, JIGSAW, MOLTEN_LATEX}
    | DECOR_PROPS_ALL
    | STAIR_BLOCKS
    | SLAB_BLOCKS
)

# ---------------------------------------------------------------------------
# Deterministic Binary NBT Encoder (MC 26.4 native: lowercase id/properties)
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


def write_json_nobom(path: pathlib.Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


# ---------------------------------------------------------------------------
# Direction & Rotation Math (MC 26.4 Jigsaw FrontAndTop)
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

CW_ROT: dict[str, str] = {
    "north": "east",
    "east": "south",
    "south": "west",
    "west": "north",
    "up": "up",
    "down": "down",
}


def rot_dir_cw(d: str, steps: int) -> str:
    cur = d
    for _ in range(steps & 3):
        cur = CW_ROT[cur]
    return cur


def rot_orientation_cw(ori: str, steps: int) -> str:
    front, top = ori.split("_", 1)
    return f"{rot_dir_cw(front, steps)}_{rot_dir_cw(top, steps)}"


def rot_pos_cw(x: int, y: int, z: int, sx: int, sz: int, steps: int) -> tuple[int, int, int]:
    s = steps & 3
    if s == 0:
        return (x, y, z)
    if s == 1:
        return (sz - 1 - z, y, x)
    if s == 2:
        return (sx - 1 - x, y, sz - 1 - z)
    return (z, y, sx - 1 - x)


# ---------------------------------------------------------------------------
# Voxel Piece Builder with Architectural Primitives & Auto-Connectors
# ---------------------------------------------------------------------------


class PieceBuilder:
    def __init__(self, piece_id: str, sx: int, sy: int, sz: int) -> None:
        assert 1 <= sx <= MAX_PIECE_DIM and 1 <= sy <= MAX_PIECE_DIM and 1 <= sz <= MAX_PIECE_DIM, (
            f"[{piece_id}] Dimensions ({sx}x{sy}x{sz}) exceed {MAX_PIECE_DIM}^3!"
        )
        self.piece_id = piece_id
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
            return
        self.grid[(x, y, z)] = (block_id, dict(props) if props else {}, be_nbt)

    def set_strict(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        props: dict[str, str] | None = None,
        be_nbt: dict[str, NbtTag] | None = None,
    ) -> None:
        if not self.in_bounds(x, y, z):
            raise IndexError(f"[{self.piece_id}] ({x},{y},{z}) out of ({self.sx},{self.sy},{self.sz})")
        self.grid[(x, y, z)] = (block_id, dict(props) if props else {}, be_nbt)

    def get_id(self, x: int, y: int, z: int) -> str:
        e = self.grid.get((x, y, z))
        return e[0] if e else AIR

    def clear(self, x: int, y: int, z: int) -> None:
        if self.in_bounds(x, y, z):
            self.grid[(x, y, z)] = (AIR, {}, None)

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
        xa, xb = max(0, min(x0, x1)), min(self.sx - 1, max(x0, x1))
        ya, yb = max(0, min(y0, y1)), min(self.sy - 1, max(y0, y1))
        za, zb = max(0, min(z0, z1)), min(self.sz - 1, max(z0, z1))
        for y in range(ya, yb + 1):
            for z in range(za, zb + 1):
                for x in range(xa, xb + 1):
                    self.set(x, y, z, block_id, props)

    def fill_air(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> None:
        self.fill(x0, y0, z0, x1, y1, z1, AIR)

    def fill_weathered(
        self,
        x0: int,
        y0: int,
        z0: int,
        x1: int,
        y1: int,
        z1: int,
        primary: str = ASHLAR,
        alt_a: str = WEATHERED,
        alt_b: str = CRACKED,
        relief_y: int | None = None,
    ) -> None:
        """Deterministic masonry texture variation without noisy randomness."""
        xa, xb = max(0, min(x0, x1)), min(self.sx - 1, max(x0, x1))
        ya, yb = max(0, min(y0, y1)), min(self.sy - 1, max(y0, y1))
        za, zb = max(0, min(z0, z1)), min(self.sz - 1, max(z0, z1))
        for y in range(ya, yb + 1):
            for z in range(za, zb + 1):
                for x in range(xa, xb + 1):
                    if relief_y is not None and y == relief_y:
                        self.set(x, y, z, RELIEF)
                    else:
                        h = (x * 73856093 ^ y * 19349663 ^ z * 83492791) & 31
                        if h == 0:
                            self.set(x, y, z, alt_b)
                        elif h in (1, 2, 3):
                            self.set(x, y, z, alt_a)
                        else:
                            self.set(x, y, z, primary)

    def pillar(self, x: int, y0: int, y1: int, z: int, block_id: str = FLUTED_COL) -> None:
        props = {"axis": "y"} if block_id in PILLAR_BLOCKS else None
        for y in range(min(y0, y1), max(y0, y1) + 1):
            self.set(x, y, z, block_id, props)

    def beam_x(self, x0: int, x1: int, y: int, z: int, block_id: str = FLUTED_COL) -> None:
        props = {"axis": "x"} if block_id in PILLAR_BLOCKS else None
        for x in range(min(x0, x1), max(x0, x1) + 1):
            self.set(x, y, z, block_id, props)

    def beam_z(self, x: int, y: int, z0: int, z1: int, block_id: str = FLUTED_COL) -> None:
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

    def wall(self, x: int, y: int, z: int, block_id: str = ASHLAR_WALL) -> None:
        # Connections auto-solved in finalize()
        self.set(
            x,
            y,
            z,
            block_id,
            {"east": "none", "north": "none", "south": "none", "up": "true", "waterlogged": "false", "west": "none"},
        )

    def bars(self, x: int, y: int, z: int, block_id: str = IRON_BARS) -> None:
        self.set(
            x,
            y,
            z,
            block_id,
            {"east": "false", "north": "false", "south": "false", "waterlogged": "false", "west": "false"},
        )

    def decor(self, x: int, y: int, z: int, block_id: str, facing: str = "north", mode: int = 1) -> None:
        assert block_id in DECOR_PROPS_ALL, f"Unknown decor block: {block_id}"
        self.set(x, y, z, block_id, {"facing": facing, "mode": str(mode), "waterlogged": "false"})

    def molten(self, x: int, y: int, z: int) -> None:
        self.set(x, y, z, MOLTEN_LATEX, {"level": "0"})

    def hanging_censer(self, x: int, y_ceil: int, z: int, chain_len: int = 2, prop: str = CHAIN_CENSER, facing: str = "north") -> None:
        """Hangs a censer/lantern/chandelier from a guaranteed solid ceiling block at or above y_ceil."""
        top_y = y_ceil
        while top_y < self.sy and self.get_id(x, top_y, z) in ({AIR, CHAIN} | DECOR_PROPS_ALL):
            top_y += 1
        if top_y >= self.sy:
            # Anchor explicitly to a keystone boss at y_ceil if caller passed open shaft
            self.set(x, y_ceil, z, ARCH_TRIM)
            top_y = y_ceil
        y_prop = y_ceil - chain_len - 1
        for y in range(y_prop + 1, top_y):
            self.set(x, y, z, CHAIN, {"axis": "y", "waterlogged": "false"})
        self.decor(x, y_prop, z, prop, facing=facing, mode=1)

    def chest(self, x: int, y: int, z: int, facing: str, loot_table: str) -> None:
        be = {"id": nbt_str("minecraft:chest"), "LootTable": nbt_str(loot_table)}
        self.set_strict(x, y, z, CHEST, {"facing": facing, "type": "single", "waterlogged": "false"}, be)
        # Ensure clear air directly above chest so it is always openable
        if self.in_bounds(x, y + 1, z):
            self.clear(x, y + 1, z)

    def spawner(self, x: int, y: int, z: int, entity_id: str, spawn_count: int = 1, max_nearby: int = 3) -> None:
        assert 1 <= spawn_count <= 2 and 1 <= max_nearby <= 4
        ent = nbt_compound({"id": nbt_str(entity_id)})
        be = {
            "id": nbt_str("minecraft:mob_spawner"),
            "Delay": nbt_short(80),
            "MinSpawnDelay": nbt_short(260),
            "MaxSpawnDelay": nbt_short(540),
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
        self.set_strict(x, y, z, SPAWNER, None, be)

    def jigsaw(
        self,
        x: int,
        y: int,
        z: int,
        orientation: str,
        *,
        name: str,
        target: str,
        pool: str,
        final_state: str = AIR,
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
        self.set_strict(x, y, z, JIGSAW, {"orientation": orientation}, be)

    def gothic_pointed_arch_z(
        self,
        cx: int,
        y_base: int,
        z: int,
        half_w: int,
        spring_h: int,
        crown_h: int,
        frame_block: str = ARCH_TRIM,
        stair_block: str = ASHLAR_STAIRS,
        keystone_block: str = KEYSTONE,
        clear_inside: bool = True,
    ) -> None:
        """Carves and trims a soaring gothic pointed arch in the X-Y plane at constant Z."""
        for dx in range(-half_w, half_w + 1):
            ax = abs(dx)
            # Pointed ogival profile: rises steeply from spring_h to crown_h at center
            t = 1.0 - (ax / max(1, half_w))
            top_y = y_base + spring_h + int(round((crown_h - spring_h) * (t ** 0.72)))
            if clear_inside:
                for y in range(y_base, top_y):
                    self.clear(cx + dx, y, z)
            if ax == 0:
                self.set(cx, top_y, z, keystone_block)
            else:
                self.set(cx + dx, top_y, z, frame_block)
                if ax >= half_w - 1 and top_y > y_base + spring_h:
                    self.stair(cx + dx, top_y - 1, z, stair_block, "west" if dx < 0 else "east", half="top")

    def gothic_pointed_arch_x(
        self,
        x: int,
        y_base: int,
        cz: int,
        half_w: int,
        spring_h: int,
        crown_h: int,
        frame_block: str = ARCH_TRIM,
        stair_block: str = ASHLAR_STAIRS,
        keystone_block: str = KEYSTONE,
        clear_inside: bool = True,
    ) -> None:
        """Carves and trims a soaring gothic pointed arch in the Z-Y plane at constant X."""
        for dz in range(-half_w, half_w + 1):
            az = abs(dz)
            t = 1.0 - (az / max(1, half_w))
            top_y = y_base + spring_h + int(round((crown_h - spring_h) * (t ** 0.72)))
            if clear_inside:
                for y in range(y_base, top_y):
                    self.clear(x, y, cz + dz)
            if az == 0:
                self.set(x, top_y, cz, keystone_block)
            else:
                self.set(x, top_y, cz + dz, frame_block)
                if az >= half_w - 1 and top_y > y_base + spring_h:
                    self.stair(x, top_y - 1, cz + dz, stair_block, "north" if dz < 0 else "south", half="top")

    def rose_window_z(self, cx: int, cy: int, z: int, radius: int, facing: str = "south") -> None:
        """Sculpts a circular Gothic Stained-Latex Rose Window in an X-Y wall at constant Z."""
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                d2 = dx * dx + dy * dy
                r_in = (radius - 0.6) ** 2
                r_out = (radius + 0.45) ** 2
                x, y = cx + dx, cy + dy
                if d2 <= r_in:
                    if dx == 0 and dy == 0:
                        self.decor(x, y, z, ROSE_WINDOW, facing=facing, mode=1)
                    elif abs(dx) == abs(dy) or dx == 0 or dy == 0:
                        if max(abs(dx), abs(dy)) == radius - 1:
                            self.set(x, y, z, ARCH_TRIM)
                        else:
                            self.decor(x, y, z, ROSE_WINDOW, facing=facing, mode=1)
                    else:
                        self.set(x, y, z, RED_STAINED_GLASS if (abs(dx) + abs(dy)) % 2 == 0 else PURPLE_STAINED_GLASS)
                elif d2 <= r_out:
                    self.set(x, y, z, KEYSTONE if (dx == 0 or dy == 0) else ARCH_TRIM)

    def rose_window_x(self, x: int, cy: int, cz: int, radius: int, facing: str = "east") -> None:
        """Sculpts a circular Gothic Stained-Latex Rose Window in a Z-Y wall at constant X."""
        for dy in range(-radius, radius + 1):
            for dz in range(-radius, radius + 1):
                d2 = dz * dz + dy * dy
                r_in = (radius - 0.6) ** 2
                r_out = (radius + 0.45) ** 2
                z, y = cz + dz, cy + dy
                if d2 <= r_in:
                    if dz == 0 and dy == 0:
                        self.decor(x, y, z, ROSE_WINDOW, facing=facing, mode=1)
                    elif abs(dz) == abs(dy) or dz == 0 or dy == 0:
                        if max(abs(dz), abs(dy)) == radius - 1:
                            self.set(x, y, z, ARCH_TRIM)
                        else:
                            self.decor(x, y, z, ROSE_WINDOW, facing=facing, mode=1)
                    else:
                        self.set(x, y, z, RED_STAINED_GLASS if (abs(dz) + abs(dy)) % 2 == 0 else PURPLE_STAINED_GLASS)
                elif d2 <= r_out:
                    self.set(x, y, z, KEYSTONE if (dz == 0 or dy == 0) else ARCH_TRIM)

    def flying_buttress_x(self, x_wall: int, outward_sign: int, y_base: int, y_top: int, z: int, wall_blk: str = MONOLITH, trim_blk: str = ARCH_TRIM) -> None:
        """Builds a 6-neighbor face-connected stepped Gothic flying buttress jutting outward by 4 blocks along X."""
        x_pier = x_wall + outward_sign * 4
        # Grounded outer buttress pier with stepped plinth & pinnacle finial down to y=0
        self.fill(x_pier, 0, z, x_pier, y_base + 15, z, wall_blk)
        self.fill(x_pier - outward_sign, 0, z, x_pier - outward_sign, y_base + 4, z, wall_blk)
        self.set(x_pier, y_base + 16, z, KEYSTONE)
        self.wall(x_pier, y_base + 17, z, MONOLITH_WALL)
        # Solid 2-thick face-connected flying arch bridging pier -> wall (no diagonal gaps!)
        for step in range(1, 4):
            bx = x_wall + outward_sign * step
            y_low = y_base + 10 + (3 - step)
            self.set(bx, y_low, z, trim_blk)
            self.set(bx, y_low + 1, z, trim_blk)
            # Connect cleanly at y_low + 1 so step k and step k+1 share an orthogonal face!

    def flying_buttress_z(self, x: int, z_wall: int, outward_sign: int, y_base: int, y_top: int, wall_blk: str = MONOLITH, trim_blk: str = ARCH_TRIM) -> None:
        """Builds a 6-neighbor face-connected stepped Gothic flying buttress jutting outward by 4 blocks along Z."""
        z_pier = z_wall + outward_sign * 4
        self.fill(x, 0, z_pier, x, y_base + 15, z_pier, wall_blk)
        self.fill(x, 0, z_pier - outward_sign, x, y_base + 4, z_pier - outward_sign, wall_blk)
        self.set(x, y_base + 16, z_pier, KEYSTONE)
        self.wall(x, y_base + 17, z_pier, MONOLITH_WALL)
        for step in range(1, 4):
            bz = z_wall + outward_sign * step
            y_low = y_base + 10 + (3 - step)
            self.set(x, y_low, bz, trim_blk)
            self.set(x, y_low + 1, bz, trim_blk)

    def _connects_wall(self, x: int, y: int, z: int) -> bool:
        if not self.in_bounds(x, y, z):
            return False
        bid = self.get_id(x, y, z)
        return bid not in NON_SOLID_FOR_WALL_CONN

    def finalize_connections(self) -> None:
        """Auto-solves WallBlock (north/south/east/west/up) and Iron Bars connection states."""
        updates: list[tuple[tuple[int, int, int], str, dict[str, str], dict[str, NbtTag] | None]] = []
        for (x, y, z), (bid, props, be) in self.grid.items():
            if bid in WALL_BLOCKS:
                above_id = self.get_id(x, y + 1, z)
                above_wall_or_solid = above_id != AIR and above_id not in DECOR_PROPS_ALL
                new_p = {"waterlogged": "false"}
                conn_dirs: list[str] = []
                for d, (dx, _, dz) in (("north", (0, 0, -1)), ("south", (0, 0, 1)), ("east", (1, 0, 0)), ("west", (-1, 0, 0))):
                    if self._connects_wall(x + dx, y, z + dz):
                        conn_dirs.append(d)
                        tall = above_wall_or_solid and self._connects_wall(x + dx, y + 1, z + dz)
                        new_p[d] = "tall" if tall else "low"
                    else:
                        new_p[d] = "none"
                straight_ns = set(conn_dirs) == {"north", "south"}
                straight_ew = set(conn_dirs) == {"east", "west"}
                need_up = not (straight_ns or straight_ew) or above_wall_or_solid
                new_p["up"] = "true" if need_up else "false"
                updates.append(((x, y, z), bid, new_p, be))
            elif bid in BAR_BLOCKS:
                new_p = {"waterlogged": "false"}
                for d, (dx, _, dz) in (("north", (0, 0, -1)), ("south", (0, 0, 1)), ("east", (1, 0, 0)), ("west", (-1, 0, 0))):
                    new_p[d] = "true" if self._connects_wall(x + dx, y, z + dz) else "false"
                updates.append(((x, y, z), bid, new_p, be))
        for pos, bid, new_p, be in updates:
            self.grid[pos] = (bid, new_p, be)

    def to_nbt_bytes(self) -> bytes:
        self.finalize_connections()
        palette_index: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}
        palette_tags: list[NbtTag] = []

        def ensure_pal(bid: str, props: dict[str, str]) -> int:
            items = tuple(sorted((str(k), str(v)) for k, v in props.items()))
            key = (bid, items)
            idx = palette_index.get(key)
            if idx is not None:
                return idx
            entry: dict[str, NbtTag] = {"id": nbt_str(bid)}
            if items:
                entry["properties"] = nbt_compound({k: nbt_str(v) for k, v in items})
            idx = len(palette_tags)
            palette_tags.append(nbt_compound(entry))
            palette_index[key] = idx
            return idx

        block_tags: list[NbtTag] = []
        # Deterministic sorted order by (y, z, x)
        for (x, y, z) in sorted(self.grid.keys(), key=lambda p: (p[1], p[2], p[0])):
            bid, props, be = self.grid[(x, y, z)]
            state = ensure_pal(bid, props)
            bm: dict[str, NbtTag] = {}
            if be is not None:
                bm["nbt"] = nbt_compound(be)
            bm["pos"] = nbt_list(TAG_INT, [nbt_int(x), nbt_int(y), nbt_int(z)])
            bm["state"] = nbt_int(state)
            block_tags.append(nbt_compound(bm))

        root = {
            "DataVersion": nbt_int(DATA_VERSION),
            "size": nbt_list(TAG_INT, [nbt_int(self.sx), nbt_int(self.sy), nbt_int(self.sz)]),
            "palette": nbt_list(TAG_COMPOUND, palette_tags),
            "blocks": nbt_list(TAG_COMPOUND, block_tags),
            "entities": nbt_list(TAG_COMPOUND, []),
        }
        return gzip_deterministic(encode_nbt_root(root))

    def save(self, out_path: pathlib.Path) -> None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(self.to_nbt_bytes())


# ---------------------------------------------------------------------------
# Shared Cathedral Crypt & Portal Helpers
# ---------------------------------------------------------------------------


def build_base_crypt_undercroft(
    p: PieceBuilder,
    x0: int,
    x1: int,
    z0: int,
    z1: int,
    *,
    wall_blk: str = MONOLITH,
    floor_blk: str = FLAGSTONE,
    trim_blk: str = ASHLAR,
    sconce_blk: str = SCONCE_MOLTEN,
) -> None:
    """
    Constructs a rock-solid 9-block-deep foundation skirt & vaulted subterranean crypt (y=0..9):
      - y=0: 100% solid monolith bedrock plinth (0 float guarantee)
      - y=1: solid crypt floor
      - y=2..6: vaulted crypt interior enclosed by 2-block-thick solid outer skirt walls
      - y=7..8: solid masonry vault deck
      - y=9: main sanctuary floor level
    """
    p.fill(x0, 0, z0, x1, 0, z1, wall_blk)
    p.fill(x0, 1, z0, x1, 8, z1, wall_blk)
    p.fill(x0, 9, z0, x1, 9, z1, floor_blk)
    # Carve vaulted crypt room inside 2-block perimeter skirt
    if x1 - x0 >= 8 and z1 - z0 >= 8:
        ix0, ix1 = x0 + 2, x1 - 2
        iz0, iz1 = z0 + 2, z1 - 2
        p.fill(ix0, 1, iz0, ix1, 1, iz1, floor_blk)
        p.fill_air(ix0, 2, iz0, ix1, 6, iz1)
        # Groin-ribbed crypt ceiling beams at y=6
        for x in range(ix0, ix1 + 1):
            p.set(x, 6, iz0, trim_blk)
            p.set(x, 6, iz1, trim_blk)
        for z in range(iz0, iz1 + 1):
            p.set(ix0, 6, z, trim_blk)
            p.set(ix1, 6, z, trim_blk)
        # Wall sconces along inner crypt walls
        mx = (ix0 + ix1) // 2
        mz = (iz0 + iz1) // 2
        if p.get_id(ix0 - 1, 4, mz) != AIR:
            p.decor(ix0, 4, mz, sconce_blk, facing="east", mode=1)
        if p.get_id(ix1 + 1, 4, mz) != AIR:
            p.decor(ix1, 4, mz, sconce_blk, facing="west", mode=1)
        if p.get_id(mx, 4, iz0 - 1) != AIR:
            p.decor(mx, 4, iz0, sconce_blk, facing="south", mode=1)
        if p.get_id(mx, 4, iz1 + 1) != AIR:
            p.decor(mx, 4, iz1, sconce_blk, facing="north", mode=1)


def carve_crypt_passage_z(p: PieceBuilder, cx: int, z0: int, z1: int, floor_blk: str = FLAGSTONE) -> None:
    """Carves a 5-wide, 4-tall vaulted subterranean crypt passage along Z (y=2..5) without walling off side vaults."""
    za, zb = min(z0, z1), max(z0, z1)
    p.fill(cx - 2, 1, za, cx + 2, 1, zb, floor_blk)
    p.fill_air(cx - 2, 2, za, cx + 2, 5, zb)
    p.fill(cx - 2, 6, za, cx + 2, 6, zb, ARCH_TRIM)
    for z in range(za, zb + 1):
        p.set(cx, 1, z, CRIMSON_RUNE if z % 2 == 0 else floor_blk)


def carve_crypt_passage_x(p: PieceBuilder, x0: int, x1: int, cz: int, floor_blk: str = FLAGSTONE) -> None:
    """Carves a 5-wide, 4-tall vaulted subterranean crypt passage along X (y=2..5) without walling off side vaults."""
    xa, xb = min(x0, x1), max(x0, x1)
    p.fill(xa, 1, cz - 2, xb, 1, cz + 2, floor_blk)
    p.fill_air(xa, 2, cz - 2, xb, 5, cz + 2)
    p.fill(xa, 6, cz - 2, xb, 6, cz + 2, ARCH_TRIM)
    for x in range(xa, xb + 1):
        p.set(x, 1, cz, CRIMSON_RUNE if x % 2 == 0 else floor_blk)


def build_crypt_staircase_z(
    p: PieceBuilder,
    x_left: int,
    z_top: int,
    direction_z: int,
    stair_blk: str = ASHLAR_STAIRS,
) -> None:
    """
    Builds a 2-wide walkable masonry staircase descending from main floor (y=9 -> standing y=10)
    down to crypt floor (y=1 -> standing y=2) along Z over 8 steps.
    direction_z = +1 means descending toward +Z (stairs face north when walking up).
    direction_z = -1 means descending toward -Z (stairs face south when walking up).
    """
    facing_up = "north" if direction_z > 0 else "south"
    for step in range(8):
        z = z_top + direction_z * step
        y_step = 9 - step  # 9, 8, 7, 6, 5, 4, 3, 2
        for x in (x_left, x_left + 1):
            # Solid foundation underneath stair
            p.fill(x, 1, z, x, y_step - 1, z, MONOLITH)
            p.stair(x, y_step, z, stair_blk, facing_up, half="bottom")
            # Clear generous headroom up to y=13 so player never hits ceiling
            p.fill_air(x, y_step + 1, z, x, max(y_step + 4, 12), z)
    # Landing at bottom (step 8) & top (step -1)
    z_bot = z_top + direction_z * 8
    z_entry = z_top - direction_z
    for x in (x_left, x_left + 1):
        p.set(x, 1, z_bot, FLAGSTONE)
        p.fill_air(x, 2, z_bot, x, 6, z_bot)
        p.set(x, 9, z_entry, FLAGSTONE)
        p.fill_air(x, 10, z_entry, x, 13, z_entry)


# ===========================================================================
# CATHEDRAL 1: GRAND BASILICA OF THE BLACK SHEEN (71 x 64 x 75)
# ===========================================================================


def build_grand_basilica() -> dict[str, Any]:
    sid = "v3_str_col_cathedral_grand_basilica"
    lt_sanc = f"{MOD_ID}:chests/{sid}_sanctuary"
    lt_vault = f"{MOD_ID}:chests/{sid}_vault"

    pieces: dict[str, PieceBuilder] = {}

    # -----------------------------------------------------------------------
    # Piece 1: CROSSING (START, 27 x 38 x 27) at world (0, 0, 0)
    # -----------------------------------------------------------------------
    cr = PieceBuilder(f"{sid}_crossing", 27, 38, 27)
    build_base_crypt_undercroft(cr, 0, 26, 0, 26)
    # Open crypt passages to all 4 cardinal wings!
    carve_crypt_passage_z(cr, 13, 0, 26)
    carve_crypt_passage_x(cr, 0, 26, 13)

    # Grand central crypt ossuary pillars & glowing floor rune
    for px in (8, 18):
        for pz in (8, 18):
            cr.pillar(px, 2, 6, pz, FLUTED_COL)
            cr.set(px, 7, pz, KEYSTONE)
    cr.set(13, 1, 13, KEYSTONE)
    for d in (-2, -1, 1, 2):
        cr.set(13 + d, 1, 13, CRIMSON_RUNE)
        cr.set(13, 1, 13 + d, CRIMSON_RUNE)
    cr.decor(13, 2, 13, RUNE_PEDESTAL, facing="south", mode=2)
    cr.spawner(13, 2, 6, MOB_FANATIC_ACOLYTE, spawn_count=1, max_nearby=3)
    cr.chest(5, 2, 5, "east", lt_vault)
    cr.chest(21, 2, 21, "west", lt_vault)
    cr.decor(5, 2, 21, VAULT_LOCKBOX, facing="east", mode=1)
    cr.decor(21, 2, 5, VAULT_LOCKBOX, facing="west", mode=1)

    # Main Crossing Floor (y=9): Sacred Black-Sheen Cruciform Mosaic
    cr.fill(0, 9, 0, 26, 9, 26, FLAGSTONE)
    for i in range(0, 27):
        cr.set(13, 9, i, CRIMSON_RUNE if i % 2 == 0 else KEYSTONE)
        cr.set(i, 9, 13, CRIMSON_RUNE if i % 2 == 0 else KEYSTONE)
        if 3 <= i <= 23:
            cr.set(12, 9, i, OBS_BRICK)
            cr.set(14, 9, i, OBS_BRICK)
            cr.set(i, 9, 12, OBS_BRICK)
            cr.set(i, 9, 14, OBS_BRICK)
    # Velvet royal aisle cross carpet (kept 2 blocks back from jigsaw edges)
    for i in range(2, 25):
        cr.decor(13, 10, i, VELVET_CARPET, facing="south", mode=1)
        cr.decor(i, 10, 13, VELVET_CARPET, facing="east", mode=1)
    # Circular rune ring around crossing center
    for dz in range(-6, 7):
        for dx in range(-6, 7):
            r = math.hypot(dx, dz)
            if 5.3 <= r <= 6.3:
                cr.set(13 + dx, 9, 13 + dz, CRIMSON_RUNE)
            elif 3.3 <= r <= 4.1:
                cr.set(13 + dx, 9, 13 + dz, KEYSTONE)

    # Four colossal corner tower-piers (6x6 stepped gothic clusters rising to y=34)
    for cx0, cz0 in ((0, 0), (21, 0), (0, 21), (21, 21)):
        cr.fill_weathered(cx0, 10, cz0, cx0 + 5, 31, cz0 + 5, ASHLAR, relief_y=15)
        cr.fill(cx0 + 1, 10, cz0 + 1, cx0 + 4, 33, cz0 + 4, MONOLITH)
        # Interior fluted shafts facing the crossing
        ix = cx0 + 5 if cx0 == 0 else cx0
        iz = cz0 + 5 if cz0 == 0 else cz0
        cr.pillar(ix, 10, 31, iz, FLUTED_COL)
        cr.set(ix, 32, iz, KEYSTONE)
        # Exterior stepped plinth & parapet pinnacles
        cr.fill(cx0, 32, cz0, cx0 + 5, 33, cz0 + 5, ARCH_TRIM)
        for ox in (0, 5):
            for oz in (0, 5):
                cr.set(cx0 + ox, 34, cz0 + oz, MONOLITH)
                cr.set(cx0 + ox, 35, cz0 + oz, KEYSTONE)
                cr.wall(cx0 + ox, 36, cz0 + oz, MONOLITH_WALL)

    # Descending Grand Staircases from Crossing into Subterranean Crypt (NW and SE inner flanks)
    build_crypt_staircase_z(cr, 3, 18, -1, ASHLAR_STAIRS)  # z=18 down to z=11 -> lands z=10 (open to crypt!)
    # Clear staircase entry from main crossing aisle at z=19
    cr.fill_air(3, 10, 19, 6, 14, 20)
    cr.fill_air(5, 10, 17, 6, 14, 19)
    # Protective railing along staircase drop
    for z in range(11, 19):
        cr.wall(5, 10, z, ASHLAR_WALL)

    # Four Great Crossing Triumphal Arches (N, S, E, W) opening onto the 4 wings
    for z_edge in (0, 1, 25, 26):
        cr.fill_weathered(6, 10, z_edge, 20, 32, z_edge, ASHLAR, relief_y=28)
        cr.gothic_pointed_arch_z(13, 10, z_edge, half_w=7, spring_h=10, crown_h=20, frame_block=ARCH_TRIM)
    for x_edge in (0, 1, 25, 26):
        cr.fill_weathered(x_edge, 10, 6, x_edge, 32, 20, ASHLAR, relief_y=28)
        cr.gothic_pointed_arch_x(x_edge, 10, 13, half_w=7, spring_h=10, crown_h=20, frame_block=ARCH_TRIM)

    # High Crossing Vaults & Octagonal Lantern Drum Base (y=31..37)
    # Seat crossing pendentives firmly across all 4 corner tower-piers AND all 4 triumphal arch crowns!
    cr.fill(5, 31, 5, 21, 33, 21, MONOLITH)
    cr.fill(6, 31, 0, 20, 32, 5, MONOLITH)
    cr.fill(6, 31, 21, 20, 32, 26, MONOLITH)
    cr.fill(0, 31, 6, 5, 32, 20, MONOLITH)
    cr.fill(21, 31, 6, 26, 32, 20, MONOLITH)
    # Octagonal open sky-lantern well inside y=31..37 (radius 6)
    for y in range(31, 38):
        for dz in range(-8, 9):
            for dx in range(-8, 9):
                adx, adz = abs(dx), abs(dz)
                oct_d = max(adx, adz, (adx + adz) * 0.72)
                x, z = 13 + dx, 13 + dz
                if oct_d < 5.5:
                    cr.clear(x, y, z)
                elif oct_d <= 7.8:
                    if y in (34, 35, 36) and (dx == 0 or dz == 0 or abs(adx - adz) <= 1):
                        if oct_d < 7.0 and (dx == 0 or dz == 0):
                            cr.decor(x, y, z, ROSE_WINDOW, facing="north" if dx == 0 else "east", mode=1)
                        else:
                            cr.set(x, y, z, ARCH_TRIM if y == 37 else ASHLAR)
                    else:
                        cr.set(x, y, z, MONOLITH if y == 37 else ASHLAR)
    # Diagonal 6-neighbor face-connected gothic groin vault ribs anchoring into the 4 piers & lantern drum
    for t in range(-7, 8):
        if abs(t) < 5:
            continue  # Keep central sky-lantern oculus open!
        y_rib = 31 - (abs(t) - 5)
        sx_t = 1 if t > 0 else -1
        for x_r, z_r in ((13 + t, 13 + t), (13 + t, 13 - t)):
            sz_t = 1 if z_r > 13 else -1
            cr.fill(x_r, y_rib, z_r, x_r, 31, z_r, ARCH_TRIM)
            cr.set(x_r - sx_t, y_rib, z_r, ARCH_TRIM)
            cr.set(x_r, y_rib, z_r - sz_t, ARCH_TRIM)
    # Hanging Bone-Rubber Chandeliers & Chain-Censers suspended from the solid pendentive ceiling
    for hx, hz in ((8, 8), (18, 8), (8, 18), (18, 18)):
        cr.hanging_censer(hx, 31, hz, chain_len=5, prop=CHAIN_CENSER, facing="south")
    for hx, hz in ((13, 6), (13, 20), (6, 13), (20, 13)):
        cr.hanging_censer(hx, 31, hz, chain_len=6, prop=BONE_CHANDELIER, facing="south")

    # Crossing Floor Furnishing: 4 Crimson Braziers + 4 Fanatic Effigy Statues + Banner Totems
    for bx, bz, bf in ((8, 8, "south"), (18, 8, "south"), (8, 18, "north"), (18, 18, "north")):
        cr.decor(bx, 10, bz, BRAZIER_CRIMSON, facing=bf, mode=1)
    for sx, sz, sf in ((7, 6, "east"), (19, 6, "west"), (7, 20, "east"), (19, 20, "west")):
        cr.decor(sx, 10, sz, EFFIGY_STATUE, facing=sf, mode=1)
    for tx, tz, tf in ((10, 6, "south"), (16, 6, "south"), (10, 20, "north"), (16, 20, "north")):
        cr.decor(tx, 10, tz, BANNER_TOTEM, facing=tf, mode=1)

    # 5 Outgoing Jigsaws on Crossing (S->nave, N->apse, W->transept_w, E->transept_e, UP->lantern_spire)
    cr.jigsaw(13, 10, 26, "south_up", name="minecraft:empty", target=f"{MOD_ID}:basilica_nave", pool=f"{MOD_ID}:{sid}_nave", final_state=AIR, selection_priority=10, placement_priority=10)
    cr.jigsaw(13, 10, 0, "north_up", name="minecraft:empty", target=f"{MOD_ID}:basilica_apse", pool=f"{MOD_ID}:{sid}_apse", final_state=AIR, selection_priority=10, placement_priority=10)
    cr.jigsaw(0, 10, 13, "west_up", name="minecraft:empty", target=f"{MOD_ID}:basilica_tw", pool=f"{MOD_ID}:{sid}_transept_w", final_state=AIR, selection_priority=10, placement_priority=10)
    cr.jigsaw(26, 10, 13, "east_up", name="minecraft:empty", target=f"{MOD_ID}:basilica_te", pool=f"{MOD_ID}:{sid}_transept_e", final_state=AIR, selection_priority=10, placement_priority=10)
    cr.jigsaw(13, 37, 6, "up_north", name="minecraft:empty", target=f"{MOD_ID}:basilica_lantern", pool=f"{MOD_ID}:{sid}_lantern_spire", final_state=MONOLITH, selection_priority=12, placement_priority=12)
    pieces["crossing"] = cr

    # -----------------------------------------------------------------------
    # Piece 2: LANTERN SPIRE (Depth 1 vertical, 17 x 26 x 17) at world (5, 38, 5)
    # -----------------------------------------------------------------------
    ls = PieceBuilder(f"{sid}_lantern_spire", 17, 26, 17)
    cx = cz = 8
    # Octagonal lantern drum (y=0..10) with tall stained-latex lancet windows + corner spirelets
    for y in range(0, 11):
        for dz in range(-7, 8):
            for dx in range(-7, 8):
                adx, adz = abs(dx), abs(dz)
                oct_d = max(adx, adz, (adx + adz) * 0.72)
                x, z = cx + dx, cz + dz
                if oct_d < 5.0:
                    ls.clear(x, y, z)
                elif oct_d <= 7.2:
                    is_window = (2 <= y <= 8) and (dx == 0 or dz == 0) and oct_d > 5.0
                    if is_window:
                        ls.decor(x, y, z, ROSE_WINDOW, facing="north" if dx == 0 else "east", mode=1)
                    else:
                        ls.set(x, y, z, ARCH_TRIM if y in (0, 9, 10) else ASHLAR)
    # 4 corner pinnacle turretlets on drum shoulder
    for sx, sz in ((2, 2), (14, 2), (2, 14), (14, 14)):
        ls.fill(sx, 0, sz, sx, 14, sz, MONOLITH)
        ls.set(sx, 15, sz, KEYSTONE)
        ls.wall(sx, 16, sz, MONOLITH_WALL)
    # Crystal Resonance Bell suspended inside lantern cupola on vaulted N-S / E-W cross-beams
    ls.fill(cx - 6, 10, cz, cx + 6, 10, cz, ARCH_TRIM)
    ls.fill(cx, 10, cz - 6, cx, 10, cz + 6, ARCH_TRIM)
    ls.fill(cx - 1, 10, cz - 1, cx + 1, 10, cz + 1, ARCH_TRIM)
    ls.set(cx, 11, cz, KEYSTONE)
    ls.hanging_censer(cx, 10, cz, chain_len=2, prop=BONE_CHANDELIER, facing="south")
    ls.decor(cx, 12, cz, RESONANCE_BELL, facing="south", mode=2)
    # Steep tapered Gothic Needle Spire rising from y=11 to y=25 (World Y = 63 -> 64 tall!)
    for y in range(11, 23):
        rad = max(0.8, 5.5 * (1.0 - (y - 11) / 12.0))
        for dz in range(-6, 7):
            for dx in range(-6, 7):
                d = math.hypot(dx, dz)
                if d <= rad:
                    if d >= rad - 1.3 or y >= 20:
                        ls.set(cx + dx, y, cz + dz, OBS_BRICK if y % 2 == 0 else MONOLITH)
                    else:
                        ls.clear(cx + dx, y, cz + dz)
    # Glowing pinnacle finial at y=23..25 (seated on solid keystone!)
    ls.set(cx, 23, cz, MONOLITH)
    ls.set(cx, 24, cz, KEYSTONE)
    ls.decor(cx, 25, cz, CONDUIT_OBELISK, facing="south", mode=2)
    # Incoming vertical Jigsaw matching crossing (13, 37, 6) -> local (8, 0, 1)
    ls.jigsaw(8, 0, 1, "down_north", name=f"{MOD_ID}:basilica_lantern", target="minecraft:empty", pool="minecraft:empty", final_state=MONOLITH)
    pieces["lantern_spire"] = ls

    # -----------------------------------------------------------------------
    # Piece 3: NAVE (Depth 1 South, 27 x 36 x 16) at world (0, 0, 27)
    # -----------------------------------------------------------------------
    nv = PieceBuilder(f"{sid}_nave", 27, 36, 16)
    build_base_crypt_undercroft(nv, 4, 22, 0, 15)
    # Solid skirt wings beneath exterior flying buttresses (x=0..3 and x=23..26)
    nv.fill(0, 0, 0, 3, 8, 15, MONOLITH)
    nv.fill(23, 0, 0, 26, 8, 15, MONOLITH)
    carve_crypt_passage_z(nv, 13, 0, 15)
    # Crypt side alcoves with braziers & fanatic spawner
    nv.spawner(13, 2, 8, MOB_FANATIC_CHORISTER, spawn_count=1, max_nearby=3)
    nv.decor(9, 2, 4, BRAZIER_BLACK, facing="east", mode=1)
    nv.decor(17, 2, 4, BRAZIER_BLACK, facing="west", mode=1)
    nv.decor(9, 2, 11, BRAZIER_BLACK, facing="east", mode=1)
    nv.decor(17, 2, 11, BRAZIER_BLACK, facing="west", mode=1)

    # Main Nave Floor (y=9) with royal velvet carpet runner & rune trim
    nv.fill(4, 9, 0, 22, 9, 15, FLAGSTONE)
    for z in range(0, 16):
        nv.set(13, 9, z, CRIMSON_RUNE if z % 2 == 0 else KEYSTONE)
        nv.set(12, 9, z, OBS_BRICK)
        nv.set(14, 9, z, OBS_BRICK)
        if 1 <= z <= 14:
            nv.decor(13, 10, z, VELVET_CARPET, facing="south", mode=1)

    # Nave Outer Side Walls (x=4 and x=22) with lancet stained glass windows + Flying Buttresses!
    nv.fill_weathered(4, 10, 0, 4, 23, 15, ASHLAR, relief_y=15)
    nv.fill_weathered(22, 10, 0, 22, 23, 15, ASHLAR, relief_y=15)
    # Inner arcade colonnades (x=8 and x=18) supporting soaring clerestory walls (y=10..29)
    for z in (1, 5, 10, 14):
        nv.pillar(8, 10, 26, z, FLUTED_COL)
        nv.pillar(18, 10, 26, z, FLUTED_COL)
        nv.set(8, 27, z, KEYSTONE)
        nv.set(18, 27, z, KEYSTONE)
        # Exterior flying buttresses aligned with nave bays!
        nv.flying_buttress_x(4, -1, 10, 27, z)
        nv.flying_buttress_x(22, +1, 10, 27, z)
        # Wall sconces & banners on nave columns
        nv.decor(9, 13, z, SCONCE_MOLTEN, facing="east", mode=1)
        nv.decor(17, 13, z, SCONCE_MOLTEN, facing="west", mode=1)

    # Lancet windows in side aisle walls (z=3, 7..8, 12)
    for z_win in (3, 7, 8, 12):
        for y in range(13, 19):
            nv.decor(4, y, z_win, ROSE_WINDOW, facing="west", mode=1)
            nv.decor(22, y, z_win, ROSE_WINDOW, facing="east", mode=1)
        nv.set(4, 19, z_win, ARCH_TRIM)
        nv.set(22, 19, z_win, ARCH_TRIM)

    # Clerestory Upper Walls (x=8 and x=18, y=22..28) with rose-window lights
    for z in range(0, 16):
        nv.fill_weathered(8, 22, z, 8, 28, z, ASHLAR)
        nv.fill_weathered(18, 22, z, 18, 28, z, ASHLAR)
        if z in (2, 3, 7, 8, 12, 13):
            for y in range(24, 27):
                nv.decor(8, y, z, ROSE_WINDOW, facing="west", mode=1)
                nv.decor(18, y, z, ROSE_WINDOW, facing="east", mode=1)
        # Side aisle pitched lean-to roof (x=4..7 and x=19..22, y=21..24, 2-thick face-connected)
        for s in range(4):
            nv.set(4 + s, 21 + s, z, MONOLITH)
            nv.set(4 + s, 22 + s, z, MONOLITH)
            nv.stair(4 + s, 23 + s, z, MONOLITH_STAIRS, "east", half="bottom")
            nv.set(22 - s, 21 + s, z, MONOLITH)
            nv.set(22 - s, 22 + s, z, MONOLITH)
            nv.stair(22 - s, 23 + s, z, MONOLITH_STAIRS, "west", half="bottom")

    # High Pointed Nave Vault & Steep Gable Roof (x=8..18, y=28..35, watertight face-connected)
    for z in range(0, 16):
        is_rib = z in (1, 5, 10, 14)
        for step in range(6):
            y_roof = 29 + step
            lx, rx = 8 + step, 18 - step
            if lx <= rx:
                nv.set(lx, y_roof - 1, z, ARCH_TRIM if is_rib else MONOLITH)
                nv.set(lx, y_roof, z, ARCH_TRIM if is_rib else MONOLITH)
                nv.set(rx, y_roof - 1, z, ARCH_TRIM if is_rib else MONOLITH)
                nv.set(rx, y_roof, z, ARCH_TRIM if is_rib else MONOLITH)
                if step < 5:
                    nv.stair(lx, y_roof + 1, z, OBS_STAIRS, "east", half="bottom")
                    nv.stair(rx, y_roof + 1, z, OBS_STAIRS, "west", half="bottom")
        nv.set(13, 34, z, ARCH_TRIM if is_rib else MONOLITH)
        nv.set(13, 35, z, KEYSTONE if is_rib else ARCH_TRIM)

    # Nave pews, lecterns, crimson braziers & suspended censers
    for z in (3, 8, 12):
        nv.stair(10, 10, z, ASHLAR_STAIRS, "south", half="bottom")
        nv.stair(11, 10, z, ASHLAR_STAIRS, "south", half="bottom")
        nv.stair(15, 10, z, ASHLAR_STAIRS, "south", half="bottom")
        nv.stair(16, 10, z, ASHLAR_STAIRS, "south", half="bottom")
        nv.decor(6, 10, z, LECTERN, facing="east", mode=1)
        nv.decor(20, 10, z, LECTERN, facing="west", mode=1)
    for z in (5, 10):
        nv.hanging_censer(13, 34, z, chain_len=5, prop=BONE_CHANDELIER, facing="south")
        nv.hanging_censer(6, 21, z, chain_len=3, prop=CHAIN_CENSER, facing="south")
        nv.hanging_censer(20, 21, z, chain_len=3, prop=CHAIN_CENSER, facing="south")
    nv.chest(5, 10, 1, "south", lt_sanc)
    nv.chest(21, 10, 1, "south", lt_sanc)

    # Incoming North Jigsaw (from Crossing) + Outgoing South Jigsaw (to Narthex)
    nv.jigsaw(13, 10, 0, "north_up", name=f"{MOD_ID}:basilica_nave", target="minecraft:empty", pool="minecraft:empty", final_state=AIR)
    nv.jigsaw(13, 10, 15, "south_up", name="minecraft:empty", target=f"{MOD_ID}:basilica_narthex", pool=f"{MOD_ID}:{sid}_narthex", final_state=AIR, selection_priority=8, placement_priority=8)
    pieces["nave"] = nv

    # -----------------------------------------------------------------------
    # Piece 4: NARTHEX & TWIN BELL-TOWER BASES (Depth 2 South, 35 x 38 x 16) at world (-4, 0, 43)
    # -----------------------------------------------------------------------
    nx = PieceBuilder(f"{sid}_narthex", 35, 38, 16)
    # Deep monolithic foundation across all 35x16 footprint (zero float!)
    build_base_crypt_undercroft(nx, 0, 34, 0, 11)
    # Stepped grand exterior porch foundation skirt (z=12..15, y=0..9)
    nx.fill(0, 0, 12, 34, 7, 15, MONOLITH)
    nx.fill(10, 8, 12, 24, 8, 14, ASHLAR)
    nx.fill(11, 9, 12, 23, 9, 13, FLAGSTONE)
    # Exterior grand entrance stairs rising smoothly from terrain y=8 -> porch y=10!
    for x in range(12, 23):
        nx.stair(x, 8, 15, ASHLAR_STAIRS, "north", half="bottom")
        nx.stair(x, 9, 14, ASHLAR_STAIRS, "north", half="bottom")
        nx.set(x, 9, 13, CRIMSON_RUNE if x == 17 else FLAGSTONE)
        nx.fill_air(x, 9, 15, x, 13, 15)
        nx.fill_air(x, 10, 14, x, 13, 14)
    # Flanking porch brazier plinths
    for px in (10, 24):
        nx.fill(px, 8, 13, px, 10, 14, MONOLITH)
        nx.decor(px, 11, 14, BRAZIER_CRIMSON, facing="south", mode=1)
        nx.decor(px, 11, 13, EFFIGY_STATUE, facing="south", mode=1)

    # Connect crypt from Nave into Narthex crypt vestibule
    carve_crypt_passage_z(nx, 17, 0, 9)
    nx.chest(6, 2, 5, "east", lt_vault)
    nx.chest(28, 2, 5, "west", lt_vault)
    nx.decor(17, 2, 8, SEAL_MONOLITH, facing="north", mode=2)

    # Main Narthex Vestibule Floor (y=9)
    nx.fill(1, 9, 0, 33, 9, 12, FLAGSTONE)
    for z in range(0, 13):
        nx.set(17, 9, z, CRIMSON_RUNE if z % 2 == 0 else KEYSTONE)
        if 1 <= z <= 11:
            nx.decor(17, 10, z, VELVET_CARPET, facing="south", mode=1)

    # Central Narthex Hall & Monumental Westwork Facade Wall (x=11..23, z=0..12)
    nx.fill_weathered(11, 10, 12, 23, 33, 12, ASHLAR, relief_y=18)
    nx.fill_weathered(11, 10, 11, 23, 33, 11, ASHLAR)
    # Triple-recessed Gothic Grand Portal Arch (z=11..12, open 7-wide x 9-tall!)
    nx.gothic_pointed_arch_z(17, 10, 12, half_w=4, spring_h=5, crown_h=10, frame_block=ARCH_TRIM)
    nx.gothic_pointed_arch_z(17, 10, 11, half_w=3, spring_h=5, crown_h=9, frame_block=KEYSTONE)
    # Clear vestibule interior connecting cleanly to Nave (z=0..10)
    nx.fill_air(11, 10, 0, 23, 27, 10)
    # Colossal 7x7 Central Westwork Stained-Latex Rose Window above the portal (y=21..27, z=11..12)
    nx.rose_window_z(17, 24, 12, radius=3, facing="south")
    nx.fill_air(14, 21, 11, 20, 27, 11)
    # High gable pediment crowning central facade (y=29..36, face-connected)
    for step in range(7):
        lx, rx = 11 + step, 23 - step
        y_g = 29 + step
        if lx <= rx:
            nx.fill(lx, y_g - 1, 0, lx, y_g, 12, MONOLITH)
            nx.fill(rx, y_g - 1, 0, rx, y_g, 12, MONOLITH)
            if step < 6:
                nx.stair(lx, y_g + 1, 12, OBS_STAIRS, "east", half="bottom")
                nx.stair(rx, y_g + 1, 12, OBS_STAIRS, "west", half="bottom")
    nx.set(17, 36, 12, KEYSTONE)
    nx.decor(17, 37, 12, CONDUIT_OBELISK, facing="south", mode=2)
    nx.hanging_censer(17, 34, 6, chain_len=5, prop=BONE_CHANDELIER, facing="south")

    # TWIN FLANKING SQUARE BELL-TOWER BASES (Left x=0..10, Right x=24..34; z=2..12; y=10..37!)
    for tx0, is_left in ((0, True), (24, False)):
        tx1 = tx0 + 10
        nx.fill_weathered(tx0, 10, 2, tx1, 37, 12, ASHLAR, relief_y=20)
        # Hollow interior stairwell tower chamber (tx0+2..tx1-2, z=4..10)
        nx.fill_air(tx0 + 2, 10, 4, tx1 - 2, 37, 10)
        # Corner massive monolith buttress columns on all 4 corners of each bell tower
        for cx_c in (tx0, tx1):
            for cz_c in (2, 12):
                nx.fill(cx_c, 10, cz_c, cx_c, 37, cz_c, MONOLITH)
                nx.pillar(cx_c + (1 if cx_c == tx0 else -1), 10, 36, cz_c, FLUTED_COL)
        # Tall gothic facade lancet windows on south & outer faces
        tm_x = tx0 + 5
        for wy in range(15, 22):
            nx.decor(tm_x, wy, 12, ROSE_WINDOW, facing="south", mode=1)
        for wy in range(26, 33):
            nx.decor(tm_x, wy, 12, ROSE_WINDOW, facing="south", mode=1)
        # Doorway opening from Narthex Vestibule into Tower Ground Chamber
        door_x = tx1 if is_left else tx0
        nx.fill_air(door_x - 1, 10, 6, door_x + 1, 13, 8)
        nx.set(door_x, 14, 7, KEYSTONE)
        # Walkable perimeter spiral stone staircase climbing all the way from y=10 to y=37!
        stair_pts = [
            (tx0 + 3, 4, "east"), (tx0 + 4, 4, "east"), (tx0 + 5, 4, "east"), (tx0 + 6, 4, "east"), (tx0 + 7, 4, "east"),
            (tx0 + 8, 5, "south"), (tx0 + 8, 6, "south"), (tx0 + 8, 7, "south"), (tx0 + 8, 8, "south"), (tx0 + 8, 9, "south"),
            (tx0 + 7, 10, "west"), (tx0 + 6, 10, "west"), (tx0 + 5, 10, "west"), (tx0 + 4, 10, "west"), (tx0 + 3, 10, "west"),
            (tx0 + 2, 9, "north"), (tx0 + 2, 8, "north"), (tx0 + 2, 7, "north"), (tx0 + 2, 6, "north"), (tx0 + 2, 5, "north"),
        ]
        # Build corner landings & stair flights around tower interior walls
        y_cur = 10
        idx_s = 0
        while y_cur <= 36:
            sx, sz, sfac = stair_pts[idx_s % len(stair_pts)]
            if idx_s % 5 == 0:
                # Corner landing slab
                nx.set(sx, y_cur, sz, ASHLAR)
            else:
                nx.stair(sx, y_cur, sz, ASHLAR_STAIRS, sfac, half="bottom")
                y_cur += 1
            idx_s += 1
        # Central solid spiral newel column supporting stairs (guarantees zero floating stairs!)
        nx.pillar(tx0 + 5, 9, 36, 7, FLUTED_COL)
        nx.set(tx0 + 5, 37, 7, KEYSTONE)
        # Tower ground chest & sconce
        nx.chest(tx0 + 5, 10, 9, "north", lt_sanc)
        nx.decor(tx0 + 5, 13, 3, SCONCE_MOLTEN, facing="south", mode=1)
        # Outgoing vertical UP Jigsaw on tower North wall rim -> attaches Bell Spire!
        nx.jigsaw(
            tx0 + 5, 37, 2, "up_north",
            name="minecraft:empty",
            target=f"{MOD_ID}:basilica_bell_spire",
            pool=f"{MOD_ID}:{sid}_bell_spire",
            final_state=ASHLAR,
            selection_priority=12,
            placement_priority=12,
        )

    # Incoming North Jigsaw from Nave: world x=13 -> local x=17 (offset x=-4)
    nx.jigsaw(17, 10, 0, "north_up", name=f"{MOD_ID}:basilica_narthex", target="minecraft:empty", pool="minecraft:empty", final_state=AIR)
    pieces["narthex"] = nx

    # -----------------------------------------------------------------------
    # Piece 5: BELL SPIRE (Depth 3 vertical, reused on BOTH twin towers, 11 x 26 x 11)
    # -----------------------------------------------------------------------
    bs = PieceBuilder(f"{sid}_bell_spire", 11, 26, 11)
    # Belfry open arched gallery chamber (y=0..10)
    bs.fill(0, 0, 0, 10, 0, 10, ASHLAR)
    bs.fill_air(2, 0, 2, 8, 9, 8)
    for cx_c in (0, 10):
        for cz_c in (0, 10):
            bs.fill(cx_c, 0, cz_c, cx_c, 14, cz_c, MONOLITH)
            bs.set(cx_c, 15, cz_c, KEYSTONE)
            bs.wall(cx_c, 16, cz_c, MONOLITH_WALL)
    # Four pointed gothic belfry louver openings (y=1..9)
    for z_e in (0, 10):
        bs.fill(1, 0, z_e, 9, 10, z_e, ASHLAR)
        bs.gothic_pointed_arch_z(5, 1, z_e, half_w=3, spring_h=5, crown_h=9, frame_block=ARCH_TRIM)
        bs.fill(2, 1, z_e, 8, 1, z_e, ASHLAR_WALL)  # Safety belfry parapet
    for x_e in (0, 10):
        bs.fill(x_e, 0, 1, x_e, 10, 9, ASHLAR)
        bs.gothic_pointed_arch_x(x_e, 1, 5, half_w=3, spring_h=5, crown_h=9, frame_block=ARCH_TRIM)
        bs.fill(x_e, 1, 2, x_e, 1, 8, ASHLAR_WALL)
    # Belfry ceiling & Giant Crystal Resonance Bell + Lantern
    bs.fill(1, 10, 1, 9, 10, 9, MONOLITH)
    bs.set(5, 9, 5, CHAIN, {"axis": "y", "waterlogged": "false"})
    bs.decor(5, 8, 5, CAGE_LANTERN, facing="south", mode=1)
    bs.decor(5, 11, 5, RESONANCE_BELL, facing="south", mode=2)
    # Steep Gothic Octagonal Spire (y=11..23) rising to World Y=63 (64 blocks tall!)
    for y in range(11, 24):
        rad = max(0.7, 4.4 * (1.0 - (y - 11) / 13.0))
        for dz in range(-4, 5):
            for dx in range(-4, 5):
                d = math.hypot(dx, dz)
                if d <= rad:
                    bs.set(5 + dx, y, 5 + dz, OBS_BRICK if y % 2 == 0 else MONOLITH)
    bs.set(5, 24, 5, KEYSTONE)
    bs.decor(5, 25, 5, CONDUIT_OBELISK, facing="south", mode=2)
    # Incoming vertical DOWN Jigsaw on North wall rim (5, 0, 0)
    bs.jigsaw(5, 0, 0, "down_north", name=f"{MOD_ID}:basilica_bell_spire", target="minecraft:empty", pool="minecraft:empty", final_state=ASHLAR)
    pieces["bell_spire"] = bs

    # -----------------------------------------------------------------------
    # Piece 6: APSE & HIGH ALTAR + SUBTERRANEAN RELIQUARY VAULT (Depth 1 North, 27 x 36 x 16) at (0, 0, -16)
    # -----------------------------------------------------------------------
    ap = PieceBuilder(f"{sid}_apse", 27, 36, 16)
    build_base_crypt_undercroft(ap, 2, 24, 0, 15)
    ap.fill(0, 0, 0, 26, 8, 15, MONOLITH)  # Deep skirt across full 27x16
    # Carve grand Subterranean Reliquary Vault (y=1..6, x=4..22, z=2..14)
    ap.fill(4, 1, 2, 22, 1, 14, FLAGSTONE)
    ap.fill_air(4, 2, 2, 22, 6, 14)
    carve_crypt_passage_z(ap, 13, 12, 15)
    # Vault pillars, 4 Vault Chests, Trophy Plinth, Lockboxes & Spawner
    for px in (7, 19):
        for pz in (5, 11):
            ap.pillar(px, 2, 6, pz, FLUTED_COL)
    ap.set(13, 1, 5, KEYSTONE)
    ap.decor(13, 2, 5, TROPHY_PLINTH, facing="south", mode=2)
    ap.chest(9, 2, 3, "south", lt_vault)
    ap.chest(17, 2, 3, "south", lt_vault)
    ap.chest(5, 2, 8, "east", lt_vault)
    ap.chest(21, 2, 8, "west", lt_vault)
    ap.decor(11, 2, 3, VAULT_LOCKBOX, facing="south", mode=1)
    ap.decor(15, 2, 3, VAULT_LOCKBOX, facing="south", mode=1)
    ap.spawner(13, 2, 9, MOB_FANATIC_WARDEN, spawn_count=1, max_nearby=2)
    ap.decor(13, 4, 2, SCONCE_MOLTEN, facing="south", mode=1)

    # Semicircular Gothic Apse Walls (center (13, y, 15), radius ~11..13)
    ap.fill(2, 9, 0, 24, 9, 15, FLAGSTONE)
    for y in range(10, 31):
        for z in range(0, 16):
            for x in range(0, 27):
                r = math.hypot(x - 13, z - 15)
                if 10.2 <= r <= 12.6:
                    ap.set(x, y, z, ARCH_TRIM if y in (10, 20, 30) else ASHLAR)
                elif r < 10.2:
                    ap.clear(x, y, z)
    # Conical ribbed Apse Half-Dome Roof (y=30..35)
    for step in range(6):
        y_r = 30 + step
        rad_out = 12.5 - step * 1.9
        for z in range(0, 16):
            for x in range(0, 27):
                r = math.hypot(x - 13, z - 15)
                if r <= rad_out and (r >= rad_out - 2.4 or step == 5):
                    ap.set(x, y_r, z, OBS_BRICK if step % 2 == 0 else MONOLITH)
    # Exterior flying buttresses around apse curve
    ap.flying_buttress_z(13, 3, -1, 10, 28)
    ap.flying_buttress_x(2, -1, 10, 28, 12)
    ap.flying_buttress_x(24, +1, 10, 28, 12)

    # COLOSSAL APSE ROSE WINDOW (radius=4 -> 9x9!) on the North apse wall behind the High Altar
    ap.fill(8, 15, 3, 18, 25, 4, ASHLAR)
    ap.rose_window_z(13, 20, 3, radius=4, facing="south")
    ap.fill_air(9, 16, 4, 17, 24, 5)

    # Raised 3-Step Sanctuary Dais & Grand Fanatic High Altar
    for step_i, (r_dais, y_dais) in enumerate(((7.5, 10), (5.5, 11), (3.5, 12))):
        for z in range(4, 15):
            for x in range(5, 22):
                if math.hypot(x - 13, z - 8) <= r_dais:
                    ap.set(x, y_dais, z, CRIMSON_RUNE if step_i == 2 else FLAGSTONE)
    # Approach steps up dais along center aisle
    for dx in (-1, 0, 1):
        ap.stair(13 + dx, 10, 14, ASHLAR_STAIRS, "north", half="bottom")
        ap.stair(13 + dx, 11, 12, ASHLAR_STAIRS, "north", half="bottom")
        ap.stair(13 + dx, 12, 10, ASHLAR_STAIRS, "north", half="bottom")
    # High Altar Table & Sacred Relics on top dais (y=13)
    ap.fill(11, 13, 7, 15, 13, 8, OBS_BRICK)
    ap.set(13, 13, 7, KEYSTONE)
    ap.decor(13, 14, 7, SEAL_MONOLITH, facing="south", mode=2)
    ap.decor(11, 14, 7, OFFERING_BASIN, facing="south", mode=2)
    ap.decor(15, 14, 7, OFFERING_BASIN, facing="south", mode=2)
    ap.decor(13, 13, 9, LECTERN, facing="south", mode=1)
    ap.decor(13, 11, 13, VELVET_CARPET, facing="south", mode=1)
    ap.decor(13, 12, 11, VELVET_CARPET, facing="south", mode=1)
    # Ring of 6 Crimson Braziers + 2 Sanctuary Chests + Hanging Censers
    for bx, bz in ((8, 9), (18, 9), (7, 12), (19, 12), (9, 6), (17, 6)):
        y_fl = 11 if math.hypot(bx - 13, bz - 8) <= 7.5 else 10
        ap.decor(bx, y_fl, bz, BRAZIER_CRIMSON, facing="south", mode=1)
    ap.chest(6, 10, 13, "east", lt_sanc)
    ap.chest(20, 10, 13, "west", lt_sanc)
    ap.hanging_censer(13, 29, 9, chain_len=5, prop=BONE_CHANDELIER, facing="south")
    ap.hanging_censer(9, 28, 12, chain_len=4, prop=CHAIN_CENSER, facing="south")
    ap.hanging_censer(17, 28, 12, chain_len=4, prop=CHAIN_CENSER, facing="south")

    # Incoming South Jigsaw (connecting to Crossing North)
    ap.jigsaw(13, 10, 15, "south_up", name=f"{MOD_ID}:basilica_apse", target="minecraft:empty", pool="minecraft:empty", final_state=AIR)
    pieces["apse"] = ap

    # -----------------------------------------------------------------------
    # Pieces 7 & 8: WEST & EAST TRANSEPTS (Depth 1, 22 x 36 x 27) at (-22,0,0) and (27,0,0)
    # -----------------------------------------------------------------------
    for side in ("w", "e"):
        is_w = side == "w"
        tr = PieceBuilder(f"{sid}_transept_{side}", 22, 36, 27)
        build_base_crypt_undercroft(tr, 0, 21, 3, 23)
        tr.fill(0, 0, 0, 21, 8, 26, MONOLITH)
        carve_crypt_passage_x(tr, 4 if is_w else 0, 21 if is_w else 17, 13)
        # Crypt catacomb vault chest & spawner
        cx_c = 5 if is_w else 16
        tr.chest(cx_c, 2, 10, "south", lt_vault)
        tr.chest(cx_c, 2, 16, "north", lt_vault)
        tr.spawner(11, 2, 13, MOB_FANATIC_FLAGELLANT if is_w else MOB_CULTIST, spawn_count=1, max_nearby=3)
        tr.decor(cx_c, 2, 13, RUNE_PEDESTAL, facing="east" if is_w else "west", mode=2)

        # Main Transept Floor (y=9)
        tr.fill(2, 9, 4, 19, 9, 22, FLAGSTONE)
        for x in range(2, 20):
            tr.set(x, 9, 13, CRIMSON_RUNE if x % 2 == 0 else KEYSTONE)
            if 4 <= x <= 18:
                tr.decor(x, 10, 13, VELVET_CARPET, facing="east", mode=1)

        # Transept Outer Side Walls (z=4 and z=22) + Gable End Wall (x=2 for West, x=19 for East)
        end_x = 2 if is_w else 19
        in_dir = 1 if is_w else -1
        tr.fill_weathered(2, 10, 4, 19, 27, 4, ASHLAR, relief_y=16)
        tr.fill_weathered(2, 10, 22, 19, 27, 22, ASHLAR, relief_y=16)
        tr.fill_weathered(end_x, 10, 4, end_x, 34, 22, ASHLAR, relief_y=16)
        # Clear wide open side toward Crossing
        join_x = 21 if is_w else 0
        tr.fill_air(min(join_x, end_x + in_dir), 10, 5, max(join_x, end_x + in_dir), 27, 21)

        # Interior Colonnade Piers & Flying Buttresses along N/S walls
        for px in (5, 11, 17):
            tr.pillar(px, 10, 26, 7, FLUTED_COL)
            tr.pillar(px, 10, 26, 19, FLUTED_COL)
            tr.set(px, 27, 7, KEYSTONE)
            tr.set(px, 27, 19, KEYSTONE)
            tr.flying_buttress_z(px, 4, -1, 10, 26)
            tr.flying_buttress_z(px, 22, +1, 10, 26)

        # Pointed Gothic Vault & Steep Gable Roof along X (y=27..35, watertight face-connected)
        for x in range(2 if is_w else 0, 22 if is_w else 20):
            is_rib = x in (5, 11, 17)
            for step in range(9):
                y_r = 27 + step
                nz, sz = 4 + step, 22 - step
                if nz <= sz:
                    tr.set(x, y_r - 1, nz, ARCH_TRIM if is_rib else MONOLITH)
                    tr.set(x, y_r, nz, ARCH_TRIM if is_rib else MONOLITH)
                    tr.set(x, y_r - 1, sz, ARCH_TRIM if is_rib else MONOLITH)
                    tr.set(x, y_r, sz, ARCH_TRIM if is_rib else MONOLITH)
                    if step < 8:
                        tr.stair(x, y_r + 1, nz, OBS_STAIRS, "south", half="bottom")
                        tr.stair(x, y_r + 1, sz, OBS_STAIRS, "north", half="bottom")
            tr.set(x, 35, 13, KEYSTONE if is_rib else ARCH_TRIM)

        # Colossal 7x7 Transept Rose Window on Gable End Wall!
        tr.rose_window_x(end_x, 22, 13, radius=3, facing="west" if is_w else "east")
        # Side Chapel Shrine at end of transept
        shrine_x = end_x + in_dir * 3
        tr.fill(shrine_x - 1, 10, 10, shrine_x + 1, 10, 16, OBS_BRICK)
        tr.decor(shrine_x, 11, 13, EFFIGY_STATUE if is_w else BANNER_TOTEM, facing="east" if is_w else "west", mode=1)
        tr.decor(shrine_x, 11, 11, BRAZIER_CRIMSON, facing="east" if is_w else "west", mode=1)
        tr.decor(shrine_x, 11, 15, BRAZIER_CRIMSON, facing="east" if is_w else "west", mode=1)
        tr.decor(shrine_x + in_dir * 2, 10, 13, LECTERN, facing="east" if is_w else "west", mode=1)
        tr.chest(shrine_x, 10, 8, "south", lt_sanc)
        tr.chest(shrine_x, 10, 18, "north", lt_sanc)
        tr.hanging_censer(11, 34, 13, chain_len=5, prop=BONE_CHANDELIER, facing="south")
        tr.hanging_censer(8, 29, 13, chain_len=4, prop=CHAIN_CENSER, facing="south")
        tr.hanging_censer(14, 29, 13, chain_len=4, prop=CHAIN_CENSER, facing="south")

        # Incoming Jigsaw connecting back to Crossing
        tr.jigsaw(
            join_x, 10, 13,
            "east_up" if is_w else "west_up",
            name=f"{MOD_ID}:basilica_t{side}",
            target="minecraft:empty",
            pool="minecraft:empty",
            final_state=AIR,
        )
        pieces[f"transept_{side}"] = tr

    return {
        "id": sid,
        "en_name": "Grand Basilica of the Black Sheen",
        "it_name": "Grande Basilica dello Splendore Nero",
        "pieces": pieces,
        "start_piece": "crossing",
        "size": 4,
        "max_distance_from_center": 100,
        "start_height": -8,
        "entrance_local": ("narthex", (17, 10, 13)),
        "biomes": [
            f"{MOD_ID}:v3_crys_fanatic_cathedral_wastes",
            f"{MOD_ID}:v3_crys_sovereign_crown_plateau",
            f"{MOD_ID}:v3_crys_alabaster_rubber_terraces",
            f"{MOD_ID}:v3_crys_violet_resonant_dunes",
            f"{MOD_ID}:obsidian_spire_highlands",
        ],
        "spawns": [
            {"type": MOB_FANATIC_ACOLYTE, "weight": 12, "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 3}},
            {"type": MOB_FANATIC_CHORISTER, "weight": 8, "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}},
            {"type": MOB_FANATIC_FLAGELLANT, "weight": 8, "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}},
            {"type": MOB_FANATIC_WARDEN, "weight": 4, "count": 1},
            {"type": MOB_CULTIST, "weight": 8, "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}},
            {"type": MOB_GARGOYLE, "weight": 5, "count": 1},
        ],
    }


# ===========================================================================
# CATHEDRAL 2: CRIMSON ABBEY OF VULCANIZATION (71 x 62 x 71)
# ===========================================================================


def build_crimson_abbey() -> dict[str, Any]:
    sid = "v3_str_col_cathedral_crimson_abbey"
    lt_choir = f"{MOD_ID}:chests/{sid}_choir"
    lt_treas = f"{MOD_ID}:chests/{sid}_treasury"

    pieces: dict[str, PieceBuilder] = {}

    # -----------------------------------------------------------------------
    # Piece 1: FONT HALL (START, 31 x 38 x 31) at world (0, 0, 0)
    # -----------------------------------------------------------------------
    fh = PieceBuilder(f"{sid}_font_hall", 31, 38, 31)
    build_base_crypt_undercroft(fh, 0, 30, 0, 30, wall_blk=OBS_BRICK, floor_blk=FLAGSTONE, trim_blk=MOLTEN_BRICK)
    carve_crypt_passage_z(fh, 15, 0, 30)
    carve_crypt_passage_x(fh, 0, 30, 15)

    # Subterranean Vulcanization Crucible Chamber beneath the Font (y=1..6)
    fh.fill(12, 2, 12, 18, 6, 18, OBS_BRICK)  # Solid central crucible pier supporting molten font above!
    fh.fill(13, 3, 13, 17, 5, 17, MOLTEN_BASALT)
    for bx, bz in ((11, 11), (19, 11), (11, 19), (19, 19)):
        fh.decor(bx, 2, bz, BRAZIER_CRIMSON, facing="south", mode=1)
    fh.chest(5, 2, 5, "east", lt_treas)
    fh.chest(25, 2, 25, "west", lt_treas)
    fh.spawner(15, 2, 7, MOB_FANATIC_FLAGELLANT, spawn_count=1, max_nearby=3)
    fh.spawner(15, 2, 23, MOB_FANATIC_WARDEN, spawn_count=1, max_nearby=2)

    # Main Chapter Hall Floor (y=9)
    fh.fill(0, 9, 0, 30, 9, 30, FLAGSTONE)
    for dz in range(-12, 13):
        for dx in range(-12, 13):
            r = math.hypot(dx, dz)
            if 9.2 <= r <= 10.2:
                fh.set(15 + dx, 9, 15 + dz, CRIMSON_RUNE)
            elif 6.2 <= r <= 7.1:
                fh.set(15 + dx, 9, 15 + dz, MOLTEN_BRICK)

    # SIGNATURE FEATURE: Sunken Octagonal RITUAL MOLTEN-LATEX FONT (center 15,15; radius 4.5)
    # 100% safely contained in solid obsidian curb & balustrades (ZERO liquid leaks!)
    for dz in range(-5, 6):
        for dx in range(-5, 6):
            adx, adz = abs(dx), abs(dz)
            oct_d = max(adx, adz, (adx + adz) * 0.72)
            x, z = 15 + dx, 15 + dz
            if oct_d <= 3.6:
                fh.set(x, 7, z, OBS_BRICK)
                fh.set(x, 8, z, OBS_BRICK)
                fh.molten(x, 9, z)  # Glowing Molten Black Latex Lava basin!
                fh.clear(x, 10, z)
            elif oct_d <= 4.7:
                fh.set(x, 8, z, OBS_BRICK)
                fh.set(x, 9, z, OBS_BRICK)
                fh.set(x, 10, z, OBS_BRICK if (dx == 0 or dz == 0) else MOLTEN_BRICK)
                if not (dx == 0 or dz == 0):
                    fh.wall(x, 11, z, OBS_WALL)
                else:
                    fh.decor(x, 11, z, CRUCIBLE_VAT, facing="south", mode=1)
    # Central Molten Pedestal Island inside the Font
    fh.fill(14, 7, 14, 16, 10, 16, OBS_BRICK)
    fh.set(15, 11, 15, KEYSTONE)
    fh.decor(15, 12, 15, SEAL_MONOLITH, facing="south", mode=2)

    # Outer Molten-Grouted Abbey Walls (31x31) with 4 Grand Portal Arches
    fh.fill_weathered(0, 10, 0, 30, 32, 1, MOLTEN_BRICK, ASHLAR, OBS_BRICK, relief_y=16)
    fh.fill_weathered(0, 10, 29, 30, 32, 30, MOLTEN_BRICK, ASHLAR, OBS_BRICK, relief_y=16)
    fh.fill_weathered(0, 10, 0, 1, 32, 30, MOLTEN_BRICK, ASHLAR, OBS_BRICK, relief_y=16)
    fh.fill_weathered(29, 10, 0, 30, 32, 30, MOLTEN_BRICK, ASHLAR, OBS_BRICK, relief_y=16)
    for z_e in (0, 1, 29, 30):
        fh.gothic_pointed_arch_z(15, 10, z_e, half_w=5, spring_h=9, crown_h=17, frame_block=ARCH_TRIM, stair_block=OBS_STAIRS)
    for x_e in (0, 1, 29, 30):
        fh.gothic_pointed_arch_x(x_e, 10, 15, half_w=5, spring_h=9, crown_h=17, frame_block=ARCH_TRIM, stair_block=OBS_STAIRS)

    # 8 Colossal Caldera Arena Pillars ringing the Abbey Hall (octagonal ring, radius 9)
    ring8 = [(9, 7), (21, 7), (23, 9), (23, 21), (21, 23), (9, 23), (7, 21), (7, 9)]
    for px, pz in ring8:
        fh.pillar(px, 10, 32, pz, CALDERA_PILLAR)
        fh.set(px, 33, pz, KEYSTONE)
        # Brazier beside each pillar
        dx_in = 1 if px < 15 else -1
        dz_in = 1 if pz < 15 else -1
        fh.decor(px + dx_in, 10, pz + dz_in, BRAZIER_CRIMSON, facing="south", mode=1)

    # TIER-1 CHOIR BALCONY (y=17 floor, y=18 walkable!) encircling perimeter x=2..6 & x=24..28 & z=2..6 & z=24..28
    for y_deck, y_rail, r_inner in ((17, 18, 9), (25, 26, 11)):
        for z in range(2, 29):
            for x in range(2, 29):
                if abs(x - 15) >= r_inner or abs(z - 15) >= r_inner:
                    # Keep portal arch shafts open at y=17..23
                    if y_deck == 17 and ((abs(x - 15) <= 4 and (z <= 3 or z >= 27)) or (abs(z - 15) <= 4 and (x <= 3 or x >= 27))):
                        continue
                    fh.set(x, y_deck, z, OBS_BRICK if (x + z) % 2 == 0 else FLAGSTONE)
                    on_inner = (abs(x - 15) == r_inner and abs(z - 15) <= r_inner) or (abs(z - 15) == r_inner and abs(x - 15) <= r_inner)
                    if on_inner:
                        fh.wall(x, y_rail, z, OBS_WALL)
        # Choir lecterns & banner totems lining balconies
        for lx in (4, 26):
            for lz in (8, 22):
                fh.decor(lx, y_rail, lz, LECTERN if y_deck == 17 else BANNER_TOTEM, facing="east" if lx < 15 else "west", mode=1)
        fh.chest(4, y_rail, 4, "south", lt_choir)
        fh.chest(26, y_rail, 26, "north", lt_choir)

    # Sweeping Grand Staircase connecting Ground Floor (y=10) -> Tier-1 Choir (y=18) -> Tier-2 Choir (y=26)
    for step in range(8):
        # West-North staircase from y=10 -> y=18 along x=3..4, z=10..3
        z_s = 10 - step
        for x in (3, 4):
            fh.fill(x, 10, z_s, x, 9 + step, z_s, OBS_BRICK)
            fh.stair(x, 10 + step, z_s, OBS_STAIRS, "north", half="bottom")
            fh.fill_air(x, 11 + step, z_s, x, 14 + step, z_s)
    # Tier-1 -> Tier-2 staircase along North wall z=3..4, x=5..12
    for step in range(8):
        x_s = 5 + step
        for z in (3, 4):
            fh.fill(x_s, 18, z, x_s, 17 + step, z, OBS_BRICK)
            fh.stair(x_s, 18 + step, z, OBS_STAIRS, "east", half="bottom")
            fh.fill_air(x_s, 19 + step, z, x_s, 22 + step, z)
    # Clear any floating Tier-2 balcony wall over the staircase stairwell opening!
    fh.fill_air(5, 26, 3, 12, 26, 4)

    # Descending Staircase to Subterranean Vulcanization Crypt (SE corner x=25..26, z=19..26)
    build_crypt_staircase_z(fh, 25, 19, +1, OBS_STAIRS)
    fh.fill_air(24, 10, 18, 27, 14, 19)

    # Upper Vaulted Ceiling & Octagonal Spire Drum Base (y=32..37)
    fh.fill(1, 33, 1, 29, 34, 29, OBS_BRICK)
    for y in range(32, 38):
        for dz in range(-11, 12):
            for dx in range(-11, 12):
                adx, adz = abs(dx), abs(dz)
                oct_d = max(adx, adz, (adx + adz) * 0.72)
                x, z = 15 + dx, 15 + dz
                if oct_d < 8.5:
                    fh.clear(x, y, z)
                elif oct_d <= 10.6:
                    fh.set(x, y, z, OBS_BRICK if y in (32, 37) else MOLTEN_BRICK)
    # Suspended Chandeliers anchored firmly to the solid ceiling deck ringing the octagonal spire well
    for hx, hz in ((6, 6), (24, 6), (6, 24), (24, 24)):
        fh.hanging_censer(hx, 33, hz, chain_len=4, prop=BONE_CHANDELIER, facing="south")
    for hx, hz in ((15, 5), (15, 25), (5, 15), (25, 15)):
        fh.hanging_censer(hx, 33, hz, chain_len=4, prop=CHAIN_CENSER, facing="south")

    # 5 Outgoing Jigsaws (S->gatehouse, N->treasury, W->choir_w, E->choir_e, UP->spire_crown)
    fh.jigsaw(15, 10, 30, "south_up", name="minecraft:empty", target=f"{MOD_ID}:abbey_gate", pool=f"{MOD_ID}:{sid}_gatehouse", final_state=AIR, selection_priority=10, placement_priority=10)
    fh.jigsaw(15, 10, 0, "north_up", name="minecraft:empty", target=f"{MOD_ID}:abbey_treasury", pool=f"{MOD_ID}:{sid}_treasury", final_state=AIR, selection_priority=10, placement_priority=10)
    fh.jigsaw(0, 10, 15, "west_up", name="minecraft:empty", target=f"{MOD_ID}:abbey_cw", pool=f"{MOD_ID}:{sid}_choir_w", final_state=AIR, selection_priority=10, placement_priority=10)
    fh.jigsaw(30, 10, 15, "east_up", name="minecraft:empty", target=f"{MOD_ID}:abbey_ce", pool=f"{MOD_ID}:{sid}_choir_e", final_state=AIR, selection_priority=10, placement_priority=10)
    fh.jigsaw(15, 37, 5, "up_north", name="minecraft:empty", target=f"{MOD_ID}:abbey_crown", pool=f"{MOD_ID}:{sid}_spire_crown", final_state=OBS_BRICK, selection_priority=12, placement_priority=12)
    pieces["font_hall"] = fh

    # -----------------------------------------------------------------------
    # Piece 2: SPIRE CROWN (Depth 1 vertical, 23 x 24 x 23) at world (4, 38, 4)
    # -----------------------------------------------------------------------
    sc = PieceBuilder(f"{sid}_spire_crown", 23, 24, 23)
    cx = cz = 11
    # Ribbed volcanic-gothic octagonal drum (y=0..10) with 4 stained rose-window lancets
    for y in range(0, 11):
        for dz in range(-10, 11):
            for dx in range(-10, 11):
                adx, adz = abs(dx), abs(dz)
                oct_d = max(adx, adz, (adx + adz) * 0.72)
                x, z = cx + dx, cz + dz
                if oct_d < 7.8:
                    sc.clear(x, y, z)
                elif oct_d <= 10.2:
                    if (2 <= y <= 7) and (abs(dx) <= 1 or abs(dz) <= 1) and oct_d > 7.8:
                        sc.decor(x, y, z, ROSE_WINDOW, facing="north" if abs(dx) <= 1 else "east", mode=1)
                    else:
                        sc.set(x, y, z, OBS_BRICK if y in (0, 10) else MOLTEN_BRICK)
    # 4 corner molten-veined pinnacle spires
    for sx, sz in ((3, 3), (19, 3), (3, 19), (19, 19)):
        sc.fill(sx, 0, sz, sx, 14, sz, OBS_BRICK)
        sc.set(sx, 15, sz, CRIMSON_RUNE)
        sc.decor(sx, 16, sz, BRAZIER_CRIMSON, facing="south", mode=1)
    # Stepped Ribbed Gothic Dome-Spire rising from y=10 to y=23 (World Y=61 -> 62 tall!)
    for y in range(10, 21):
        rad = max(1.0, 8.8 * (1.0 - (y - 10) / 11.0))
        for dz in range(-9, 10):
            for dx in range(-9, 10):
                d = math.hypot(dx, dz)
                if d <= rad:
                    if d >= rad - 1.6 or y >= 18:
                        is_rib = dx == 0 or dz == 0 or abs(dx) == abs(dz)
                        sc.set(cx + dx, y, cz + dz, MOLTEN_BASALT if is_rib else OBS_BRICK)
                    else:
                        sc.clear(cx + dx, y, cz + dz)
    # Central Resonance Bell & Glowing Beacon Spire Finial (anchored by cross-ribs at y=18)
    sc.fill(cx - 3, 18, cz, cx + 3, 18, cz, OBS_BRICK)
    sc.fill(cx, 18, cz - 3, cx, 18, cz + 3, OBS_BRICK)
    sc.fill(cx - 1, 18, cz - 1, cx + 1, 18, cz + 1, OBS_BRICK)
    sc.hanging_censer(cx, 18, cz, chain_len=3, prop=BONE_CHANDELIER, facing="south")
    sc.set(cx, 21, cz, CRIMSON_RUNE)
    sc.set(cx, 22, cz, KEYSTONE)
    sc.decor(cx, 23, cz, CONDUIT_OBELISK, facing="south", mode=2)
    # Incoming vertical DOWN Jigsaw matching font_hall (15, 37, 5) -> local (11, 0, 1)
    sc.jigsaw(11, 0, 1, "down_north", name=f"{MOD_ID}:abbey_crown", target="minecraft:empty", pool="minecraft:empty", final_state=OBS_BRICK)
    pieces["spire_crown"] = sc

    # -----------------------------------------------------------------------
    # Piece 3: GATEHOUSE (Depth 1 South, 27 x 34 x 20) at world (2, 0, 31)
    # -----------------------------------------------------------------------
    gh = PieceBuilder(f"{sid}_gatehouse", 27, 34, 20)
    build_base_crypt_undercroft(gh, 1, 25, 0, 15, wall_blk=OBS_BRICK, floor_blk=FLAGSTONE, trim_blk=MOLTEN_BRICK)
    gh.fill(0, 0, 16, 26, 7, 19, OBS_BRICK)
    carve_crypt_passage_z(gh, 13, 0, 12)
    gh.chest(6, 2, 10, "east", lt_treas)
    gh.chest(20, 2, 10, "west", lt_treas)

    # Grand Stepped Exterior Processional Stairs (z=16..19, rising y=8 -> y=10)
    gh.fill(8, 8, 16, 18, 8, 18, OBS_BRICK)
    gh.fill(9, 9, 16, 17, 9, 17, FLAGSTONE)
    for x in range(9, 18):
        gh.stair(x, 8, 19, OBS_STAIRS, "north", half="bottom")
        gh.stair(x, 9, 18, OBS_STAIRS, "north", half="bottom")
        gh.fill_air(x, 9, 19, x, 13, 19)
        gh.fill_air(x, 10, 18, x, 13, 18)

    # Twin Fortified Gatehouse Turrets (x=1..7 and x=19..25, z=10..16, rising to y=33!)
    for tx0 in (1, 19):
        gh.fill_weathered(tx0, 10, 10, tx0 + 6, 30, 16, MOLTEN_BRICK, OBS_BRICK, ASHLAR, relief_y=18)
        gh.fill_air(tx0 + 2, 10, 12, tx0 + 4, 28, 14)
        # Crenellated turret parapet & crimson brazier beacon
        for ox in range(7):
            for oz in range(7):
                if ox in (0, 6) or oz in (0, 6):
                    if (ox + oz) % 2 == 0:
                        gh.set(tx0 + ox, 31, 10 + oz, OBS_BRICK)
                        gh.wall(tx0 + ox, 32, 10 + oz, OBS_WALL)
        gh.fill(tx0 + 1, 30, 11, tx0 + 5, 30, 15, OBS_BRICK)
        gh.decor(tx0 + 3, 31, 13, BRAZIER_CRIMSON, facing="south", mode=1)
        gh.decor(tx0 + 3, 11, 17, EFFIGY_STATUE, facing="south", mode=1)
        gh.fill(tx0 + 2, 8, 17, tx0 + 4, 10, 17, OBS_BRICK)

    # Central Vaulted Gatehouse Hall & Facade Rose Window
    gh.fill(8, 9, 0, 18, 9, 16, FLAGSTONE)
    for z in range(0, 17):
        gh.set(13, 9, z, CRIMSON_RUNE if z % 2 == 0 else KEYSTONE)
        if 1 <= z <= 15:
            gh.decor(13, 10, z, VELVET_CARPET, facing="south", mode=1)
    gh.fill_weathered(8, 10, 0, 8, 25, 16, MOLTEN_BRICK, OBS_BRICK, ASHLAR)
    gh.fill_weathered(18, 10, 0, 18, 25, 16, MOLTEN_BRICK, OBS_BRICK, ASHLAR)
    gh.fill_weathered(8, 10, 16, 18, 28, 16, MOLTEN_BRICK, OBS_BRICK, ASHLAR)
    gh.gothic_pointed_arch_z(13, 10, 16, half_w=4, spring_h=5, crown_h=9, frame_block=ARCH_TRIM, stair_block=OBS_STAIRS)
    gh.rose_window_z(13, 22, 16, radius=3, facing="south")
    # Vaulted gable roof over hall (z=0..16, y=24..30, face-connected)
    for z in range(0, 17):
        for step in range(6):
            lx, rx = 8 + step, 18 - step
            if lx <= rx:
                gh.set(lx, 24 + step, z, OBS_BRICK)
                gh.set(lx, 25 + step, z, OBS_BRICK)
                gh.set(rx, 24 + step, z, OBS_BRICK)
                gh.set(rx, 25 + step, z, OBS_BRICK)
    gh.hanging_censer(13, 29, 8, chain_len=4, prop=BONE_CHANDELIER, facing="south")
    gh.chest(9, 10, 5, "east", lt_choir)
    gh.chest(17, 10, 5, "west", lt_choir)
    gh.jigsaw(13, 10, 0, "north_up", name=f"{MOD_ID}:abbey_gate", target="minecraft:empty", pool="minecraft:empty", final_state=AIR)
    pieces["gatehouse"] = gh

    # -----------------------------------------------------------------------
    # Piece 4: RELIC TREASURY & CRUCIBLE APSE (Depth 1 North, 27 x 36 x 20) at (2, 0, -20)
    # -----------------------------------------------------------------------
    tr = PieceBuilder(f"{sid}_treasury", 27, 36, 20)
    build_base_crypt_undercroft(tr, 2, 24, 2, 19, wall_blk=OBS_BRICK, floor_blk=FLAGSTONE, trim_blk=MOLTEN_BRICK)
    tr.fill(0, 0, 0, 26, 8, 19, OBS_BRICK)
    # Lower Crypt Vault
    tr.fill(5, 1, 4, 21, 1, 18, FLAGSTONE)
    tr.fill_air(5, 2, 4, 21, 6, 18)
    carve_crypt_passage_z(tr, 13, 15, 19)
    tr.chest(8, 2, 5, "south", lt_treas)
    tr.chest(18, 2, 5, "south", lt_treas)
    tr.decor(13, 2, 5, TROPHY_PLINTH, facing="south", mode=2)
    tr.spawner(13, 2, 11, MOB_FANATIC_CHORISTER, spawn_count=1, max_nearby=3)

    # Vaulted Treasury Hall (x=3..23, z=2..19)
    tr.fill(3, 9, 2, 23, 9, 19, FLAGSTONE)
    tr.fill_weathered(3, 10, 2, 23, 28, 2, MOLTEN_BRICK, OBS_BRICK, ASHLAR, relief_y=15)
    tr.fill_weathered(3, 10, 2, 3, 28, 19, MOLTEN_BRICK, OBS_BRICK, ASHLAR, relief_y=15)
    tr.fill_weathered(23, 10, 2, 23, 28, 19, MOLTEN_BRICK, OBS_BRICK, ASHLAR, relief_y=15)
    # Flying buttresses on treasury exterior
    for bz in (5, 11, 17):
        tr.flying_buttress_x(3, -1, 10, 26, bz, wall_blk=OBS_BRICK)
        tr.flying_buttress_x(23, +1, 10, 26, bz, wall_blk=OBS_BRICK)
    # Pointed roof vault (y=25..35, watertight face-connected)
    for z in range(2, 20):
        is_rib = z in (5, 11, 17)
        for step in range(11):
            lx, rx = 3 + step, 23 - step
            if lx <= rx:
                tr.set(lx, 24 + step, z, ARCH_TRIM if is_rib else OBS_BRICK)
                tr.set(lx, 25 + step, z, ARCH_TRIM if is_rib else OBS_BRICK)
                tr.set(rx, 24 + step, z, ARCH_TRIM if is_rib else OBS_BRICK)
                tr.set(rx, 25 + step, z, ARCH_TRIM if is_rib else OBS_BRICK)
    tr.rose_window_z(13, 20, 2, radius=4, facing="south")
    # Elevated Relic Dais & Crucible Sanctuary
    tr.fill(7, 10, 4, 19, 11, 10, OBS_BRICK)
    for x in range(11, 16):
        tr.stair(x, 10, 12, OBS_STAIRS, "north", half="bottom")
        tr.stair(x, 11, 11, OBS_STAIRS, "north", half="bottom")
    for z in range(13, 19):
        tr.decor(13, 10, z, VELVET_CARPET, facing="south", mode=1)
    tr.decor(13, 12, 6, SEAL_MONOLITH, facing="south", mode=2)
    tr.decor(10, 12, 6, CRUCIBLE_VAT, facing="south", mode=1)
    tr.decor(16, 12, 6, CRUCIBLE_VAT, facing="south", mode=1)
    tr.decor(13, 12, 9, LECTERN, facing="south", mode=1)
    # 4 Treasury Chests + Lockboxes + Braziers
    tr.chest(8, 12, 5, "south", lt_treas)
    tr.chest(18, 12, 5, "south", lt_treas)
    tr.chest(5, 10, 15, "east", lt_treas)
    tr.chest(21, 10, 15, "west", lt_treas)
    tr.decor(8, 12, 8, VAULT_LOCKBOX, facing="east", mode=1)
    tr.decor(18, 12, 8, VAULT_LOCKBOX, facing="west", mode=1)
    tr.decor(6, 10, 12, BRAZIER_CRIMSON, facing="east", mode=1)
    tr.decor(20, 10, 12, BRAZIER_CRIMSON, facing="west", mode=1)
    tr.hanging_censer(13, 34, 11, chain_len=5, prop=BONE_CHANDELIER, facing="south")
    tr.jigsaw(13, 10, 19, "south_up", name=f"{MOD_ID}:abbey_treasury", target="minecraft:empty", pool="minecraft:empty", final_state=AIR)
    pieces["treasury"] = tr

    # -----------------------------------------------------------------------
    # Pieces 5 & 6: WEST & EAST CHOIR CLOISTER WINGS (Depth 1, 20 x 32 x 27) at (-20,0,2) & (31,0,2)
    # -----------------------------------------------------------------------
    for side in ("w", "e"):
        is_w = side == "w"
        cw = PieceBuilder(f"{sid}_choir_{side}", 20, 32, 27)
        build_base_crypt_undercroft(cw, 0, 19, 3, 23, wall_blk=OBS_BRICK, floor_blk=FLAGSTONE, trim_blk=MOLTEN_BRICK)
        cw.fill(0, 0, 0, 19, 8, 26, OBS_BRICK)
        join_x = 19 if is_w else 0
        end_x = 2 if is_w else 17
        in_dir = 1 if is_w else -1
        carve_crypt_passage_x(cw, 4 if is_w else 0, 19 if is_w else 15, 13)
        cw.chest(6 if is_w else 13, 2, 10, "south", lt_treas)
        cw.spawner(10, 2, 13, MOB_FANATIC_ACOLYTE if is_w else MOB_CULTIST, spawn_count=1, max_nearby=3)

        cw.fill(2, 9, 4, 17, 9, 22, FLAGSTONE)
        cw.fill_weathered(2, 10, 4, 17, 25, 4, MOLTEN_BRICK, OBS_BRICK, ASHLAR, relief_y=15)
        cw.fill_weathered(2, 10, 22, 17, 25, 22, MOLTEN_BRICK, OBS_BRICK, ASHLAR, relief_y=15)
        cw.fill_weathered(end_x, 10, 4, end_x, 30, 22, MOLTEN_BRICK, OBS_BRICK, ASHLAR, relief_y=15)
        cw.fill_air(min(join_x, end_x + in_dir), 10, 5, max(join_x, end_x + in_dir), 25, 21)

        # Cloister buttresses + vaulted gable roof (y=24..31)
        for bx in (5, 10, 15):
            cw.flying_buttress_z(bx, 4, -1, 10, 24, wall_blk=OBS_BRICK)
            cw.flying_buttress_z(bx, 22, +1, 10, 24, wall_blk=OBS_BRICK)
        for x in range(2 if is_w else 0, 20 if is_w else 18):
            is_rib = x in (5, 10, 15)
            for step in range(9):
                nz, sz = 4 + step, 22 - step
                if nz <= sz:
                    cw.set(x, 22 + step, nz, ARCH_TRIM if is_rib else OBS_BRICK)
                    cw.set(x, 23 + step, nz, ARCH_TRIM if is_rib else OBS_BRICK)
                    cw.set(x, 22 + step, sz, ARCH_TRIM if is_rib else OBS_BRICK)
                    cw.set(x, 23 + step, sz, ARCH_TRIM if is_rib else OBS_BRICK)
        cw.rose_window_x(end_x, 19, 13, radius=3, facing="west" if is_w else "east")

        # Choir Lectern Rows / Crucible Scriptorium Stations + Chests + Braziers
        for x in (6, 10, 14):
            cw.decor(x, 10, 8, LECTERN if is_w else CRUCIBLE_VAT, facing="south", mode=1)
            cw.decor(x, 10, 18, LECTERN if is_w else OFFERING_BASIN, facing="north", mode=1)
            cw.set(x, 9, 13, CRIMSON_RUNE)
            cw.decor(x, 10, 13, VELVET_CARPET, facing="east", mode=1)
        sh_x = end_x + in_dir * 2
        cw.decor(sh_x, 10, 13, EFFIGY_STATUE if is_w else RUNE_PEDESTAL, facing="east" if is_w else "west", mode=1)
        cw.decor(sh_x, 10, 10, BRAZIER_CRIMSON, facing="east" if is_w else "west", mode=1)
        cw.decor(sh_x, 10, 16, BRAZIER_CRIMSON, facing="east" if is_w else "west", mode=1)
        cw.chest(sh_x, 10, 6, "south", lt_choir)
        cw.chest(sh_x, 10, 20, "north", lt_choir)
        cw.hanging_censer(10, 30, 13, chain_len=5, prop=BONE_CHANDELIER, facing="south")
        cw.jigsaw(
            join_x, 10, 13,
            "east_up" if is_w else "west_up",
            name=f"{MOD_ID}:abbey_c{side}",
            target="minecraft:empty",
            pool="minecraft:empty",
            final_state=AIR,
        )
        pieces[f"choir_{side}"] = cw

    return {
        "id": sid,
        "en_name": "Crimson Abbey of Vulcanization",
        "it_name": "Abbazia Cremisi della Vulcanizzazione",
        "pieces": pieces,
        "start_piece": "font_hall",
        "size": 3,
        "max_distance_from_center": 96,
        "start_height": -8,
        "entrance_local": ("gatehouse", (13, 10, 17)),
        "biomes": [
            f"{MOD_ID}:v3_crys_cinnabar_crystal_steppe",
            f"{MOD_ID}:v3_crys_fanatic_cathedral_wastes",
            f"{MOD_ID}:v3_volc_obsidian_spire_wastes",
            f"{MOD_ID}:v3_volc_vulcanized_ash_flats",
            f"{MOD_ID}:v3_volc_cinder_rubber_crags",
            f"{MOD_ID}:crimson_resin_grottos",
        ],
        "spawns": [
            {"type": MOB_FANATIC_FLAGELLANT, "weight": 12, "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 3}},
            {"type": MOB_FANATIC_ACOLYTE, "weight": 10, "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}},
            {"type": MOB_FANATIC_CHORISTER, "weight": 8, "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}},
            {"type": MOB_FANATIC_WARDEN, "weight": 5, "count": 1},
            {"type": MOB_CULTIST, "weight": 8, "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}},
            {"type": MOB_SENTINEL, "weight": 4, "count": 1},
        ],
    }


# ===========================================================================
# CATHEDRAL 3: OBSIDIAN PANTHEON OF THE ZEALOTS (73 x 64 x 73)
# ===========================================================================


def build_obsidian_pantheon() -> dict[str, Any]:
    sid = "v3_str_col_cathedral_obsidian_pantheon"
    lt_clois = f"{MOD_ID}:chests/{sid}_cloister"
    lt_reliq = f"{MOD_ID}:chests/{sid}_reliquary"

    pieces: dict[str, PieceBuilder] = {}

    # -----------------------------------------------------------------------
    # Piece 1: CIRCULAR MONOLITH ROTUNDA (START, 39 x 38 x 39) at world (0, 0, 0)
    # -----------------------------------------------------------------------
    rt = PieceBuilder(f"{sid}_rotunda", 39, 38, 39)
    cx = cz = 19

    # Circular deep anti-floating monolith foundation plinth (y=0..9, radius <= 19.3)
    for z in range(39):
        for x in range(39):
            r = math.hypot(x - cx, z - cz)
            if r <= 19.3:
                rt.fill(x, 0, z, x, 8, z, MONOLITH)
                rt.set(x, 9, z, FLAGSTONE)
    # Ensure exact cardinal portal edge bases touch outer bbox cleanly for all 4 wing seams!
    for w_lat in range(-5, 6):
        rt.fill(cx + w_lat, 0, 0, cx + w_lat, 8, 3, MONOLITH)
        rt.fill(cx + w_lat, 0, 35, cx + w_lat, 8, 38, MONOLITH)
        rt.fill(0, 0, cz + w_lat, 3, 8, cz + w_lat, MONOLITH)
        rt.fill(35, 0, cz + w_lat, 38, 8, cz + w_lat, MONOLITH)
        rt.fill(cx + w_lat, 9, 0, cx + w_lat, 9, 3, FLAGSTONE)
        rt.fill(cx + w_lat, 9, 35, cx + w_lat, 9, 38, FLAGSTONE)
        rt.fill(0, 9, cz + w_lat, 3, 9, cz + w_lat, FLAGSTONE)
        rt.fill(35, 9, cz + w_lat, 38, 9, cz + w_lat, FLAGSTONE)

    # SUBTERRANEAN RING CLOISTER (y=1..6): walkable circular cloister ring (r=7..14.5) + central crypt (r<=4.5)
    for z in range(39):
        for x in range(39):
            r = math.hypot(x - cx, z - cz)
            if (7.2 <= r <= 14.5) or (r <= 4.5):
                rt.set(x, 1, z, LUM_MOSAIC if (8.2 <= r <= 9.2 or 12.8 <= r <= 13.8) else FLAGSTONE)
                rt.fill_air(x, 2, z, x, 6, z)
    # Cardinal subterranean passages uniting central crypt, ring cloister & all 4 outer wing crypts!
    carve_crypt_passage_z(rt, cx, 0, 38)
    carve_crypt_passage_x(rt, 0, 38, cz)
    # Subterranean cloister furnishings, chests & spawners
    rt.decor(cx, 2, cz, RUNE_PEDESTAL, facing="south", mode=2)
    for bx, bz in ((cx - 10, cz - 10), (cx + 10, cz - 10), (cx - 10, cz + 10), (cx + 10, cz + 10)):
        rt.decor(bx, 2, bz, BRAZIER_CYAN, facing="south", mode=1)
    rt.chest(cx - 11, 2, cz - 5, "east", lt_clois)
    rt.chest(cx + 11, 2, cz + 5, "west", lt_clois)
    rt.spawner(cx - 11, 2, cz + 5, MOB_FANATIC_CHORISTER, spawn_count=1, max_nearby=3)
    rt.spawner(cx + 11, 2, cz - 5, MOB_FANATIC_WARDEN, spawn_count=1, max_nearby=2)

    # GLOWING RUNE FLOOR MANDALA (y=9): 12-Spoke Star + Concentric Luminous & Crimson Rune Rings!
    for z in range(39):
        for x in range(39):
            dx, dz = x - cx, z - cz
            r = math.hypot(dx, dz)
            if r > 18.0:
                continue
            ang = math.degrees(math.atan2(dz, dx)) % 360.0
            near_spoke = min(ang % 30.0, 30.0 - (ang % 30.0)) < (5.5 if r < 8 else 2.8)
            if 15.2 <= r <= 16.2 or 9.4 <= r <= 10.2 or 4.2 <= r <= 5.0:
                rt.set(x, 9, z, CRIMSON_RUNE)
            elif 11.8 <= r <= 12.6 or 6.6 <= r <= 7.4:
                rt.set(x, 9, z, LUM_MOSAIC)
            elif near_spoke and r >= 3.0:
                rt.set(x, 9, z, CRIMSON_RUNE if int(r) % 2 == 0 else KEYSTONE)
            elif r <= 3.0:
                rt.set(x, 9, z, OBS_BRICK)

    # Circular Monolith Drum Outer Wall (y=10..37, radius 17.0..19.2) with 12 Buttresses & Lancet Rose Windows
    for y in range(10, 38):
        for z in range(39):
            for x in range(39):
                dx, dz = x - cx, z - cz
                r = math.hypot(dx, dz)
                if 16.8 <= r <= 19.2:
                    ang = math.degrees(math.atan2(dz, dx)) % 360.0
                    is_buttress = min(ang % 30.0, 30.0 - (ang % 30.0)) < 4.5
                    is_window = (15 <= y <= 24) and (abs((ang % 30.0) - 15.0) < 3.6) and (r < 18.5)
                    if is_window:
                        # Orient rose window tangent to drum wall
                        face = "north" if abs(dz) >= abs(dx) else "east"
                        rt.decor(x, y, z, ROSE_WINDOW, facing=face, mode=1)
                    elif y in (10, 25, 32, 37):
                        rt.set(x, y, z, MONOLITH if y == 37 else ARCH_TRIM)
                    elif is_buttress:
                        rt.set(x, y, z, MONOLITH)
                    else:
                        rt.set(x, y, z, ASHLAR if y % 4 != 0 else RELIEF)
                elif r < 16.8:
                    rt.clear(x, y, z)

    # Four Monumental Cardinal Archway Portals piercing the Circular Drum (N, S, E, W)
    for z_e in (0, 1, 2, 3, 35, 36, 37, 38):
        rt.fill_weathered(cx - 5, 10, z_e, cx + 5, 25, z_e, MONOLITH)
        rt.gothic_pointed_arch_z(cx, 10, z_e, half_w=4, spring_h=7, crown_h=13, frame_block=ARCH_TRIM)
    for x_e in (0, 1, 2, 3, 35, 36, 37, 38):
        rt.fill_weathered(x_e, 10, cz - 5, x_e, 25, cz + 5, MONOLITH)
        rt.gothic_pointed_arch_x(x_e, 10, cz, half_w=4, spring_h=7, crown_h=13, frame_block=ARCH_TRIM)

    # SIGNATURE FEATURE: 12 COLOSSAL PILLARS (exact 30-deg dodecagonal circle, r=13.4, angles 15°..345°)
    # Each pillar is a monumental 26-block-tall (y=10..35) fluted/monolith column with sculpted base & capital!
    pillar_coords: list[tuple[int, int]] = []
    for k in range(12):
        rad_a = math.radians(15.0 + k * 30.0)
        px = cx + int(round(13.4 * math.cos(rad_a)))
        pz = cz + int(round(13.4 * math.sin(rad_a)))
        pillar_coords.append((px, pz))
        # Stepped 3x3 monolith plinth (y=10..11)
        rt.fill(px - 1, 10, pz - 1, px + 1, 10, pz + 1, MONOLITH)
        rt.set(px, 11, pz, KEYSTONE)
        for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            rt.set(px + ox, 11, pz + oz, ASHLAR)
        # Towering Fluted Column Shaft + Cruciform Rib Flutes (y=12..32)
        rt.pillar(px, 12, 32, pz, FLUTED_COL)
        for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            rt.pillar(px + ox, 12, 31, pz + oz, FLUTED_COL)
            rt.set(px + ox, 32, pz + oz, ARCH_TRIM)
        # Sculpted Sovereign Capital & Radial Arch Rib tying Pillar into Outer Drum (y=33..37)
        rt.fill(px - 1, 33, pz - 1, px + 1, 34, pz + 1, ARCH_TRIM)
        rt.set(px, 35, pz, KEYSTONE)
        # Tie capital cleanly out to outer circular drum wall (r=13.0 -> 18.2) via 6-neighbor face-connected arch rib
        prev_tx, prev_tz = px, pz
        for step_half in range(26, 37):
            step_r = step_half * 0.5
            tx = cx + int(round(step_r * math.cos(rad_a)))
            tz = cz + int(round(step_r * math.sin(rad_a)))
            if tx != prev_tx and tz != prev_tz:
                rt.fill(tx, 34, prev_tz, tx, 37, prev_tz, MONOLITH)
            rt.fill(tx, 34, tz, tx, 37, tz, MONOLITH)
            prev_tx, prev_tz = tx, tz
        # Ritual Brazier standing inward of each colossal pillar!
        bx = cx + int(round(10.6 * math.cos(rad_a)))
        bz = cz + int(round(10.6 * math.sin(rad_a)))
        rt.decor(bx, 10, bz, BRAZIER_CRIMSON if k % 2 == 0 else BRAZIER_BLACK, facing="south", mode=1)

    # Central Zealot Monolith Dais (r<=3)
    rt.fill(cx - 2, 10, cz - 2, cx + 2, 10, cz + 2, OBS_BRICK)
    rt.set(cx, 11, cz, KEYSTONE)
    rt.decor(cx, 12, cz, SEAL_MONOLITH, facing="south", mode=2)
    for ox, oz in ((2, 0), (-2, 0), (0, 2), (0, -2)):
        rt.decor(cx + ox, 11, cz + oz, RUNE_PEDESTAL, facing="south", mode=2)
    rt.decor(cx, 10, cz + 4, LECTERN, facing="south", mode=1)
    for d_c in range(5, 17):
        rt.decor(cx, 10, cz + d_c, VELVET_CARPET, facing="south", mode=1)
        rt.decor(cx, 10, cz - d_c, VELVET_CARPET, facing="north", mode=1)

    # Grand Descending Staircase from Rotunda into Subterranean Ring Cloister (W-S quadrant)
    build_crypt_staircase_z(rt, cx - 7, cz + 3, +1, MONOLITH_STAIRS)
    rt.fill_air(cx - 8, 10, cz + 1, cx - 5, 14, cz + 3)
    for z in range(cz + 3, cz + 11):
        rt.wall(cx - 5, 10, z, MONOLITH_WALL)

    # 5 Outgoing Jigsaws (S->portico, N->sanctum, W->exedra_w, E->exedra_e, UP->dome)
    rt.jigsaw(cx, 10, 38, "south_up", name="minecraft:empty", target=f"{MOD_ID}:pantheon_portico", pool=f"{MOD_ID}:{sid}_portico", final_state=AIR, selection_priority=10, placement_priority=10)
    rt.jigsaw(cx, 10, 0, "north_up", name="minecraft:empty", target=f"{MOD_ID}:pantheon_sanctum", pool=f"{MOD_ID}:{sid}_sanctum", final_state=AIR, selection_priority=10, placement_priority=10)
    rt.jigsaw(0, 10, cz, "west_up", name="minecraft:empty", target=f"{MOD_ID}:pantheon_ew", pool=f"{MOD_ID}:{sid}_exedra_w", final_state=AIR, selection_priority=10, placement_priority=10)
    rt.jigsaw(38, 10, cz, "east_up", name="minecraft:empty", target=f"{MOD_ID}:pantheon_ee", pool=f"{MOD_ID}:{sid}_exedra_e", final_state=AIR, selection_priority=10, placement_priority=10)
    rt.jigsaw(cx, 37, 1, "up_north", name="minecraft:empty", target=f"{MOD_ID}:pantheon_dome", pool=f"{MOD_ID}:{sid}_dome", final_state=MONOLITH, selection_priority=12, placement_priority=12)
    pieces["rotunda"] = rt

    # -----------------------------------------------------------------------
    # Piece 2: COLOSSAL COFFERED DOME & OCULUS CROWN (Depth 1 vertical, 37 x 26 x 37) at (1, 38, 1)
    # -----------------------------------------------------------------------
    dm = PieceBuilder(f"{sid}_dome", 37, 26, 37)
    dc = 18
    # True spherical/parabolic 12-ribbed Coffered Dome rising from y=0 (r=18) -> y=20 (oculus r=4)
    for y in range(0, 21):
        # Smooth ellipsoid dome profile
        t = y / 20.5
        r_out = 18.2 * math.sqrt(max(0.05, 1.0 - (t * 0.94) ** 2))
        r_in = max(3.6, r_out - 2.3)
        for z in range(37):
            for x in range(37):
                dx, dz = x - dc, z - dc
                r = math.hypot(dx, dz)
                if r_in <= r <= r_out:
                    ang = math.degrees(math.atan2(dz, dx)) % 360.0
                    is_rib = min(ang % 30.0, 30.0 - (ang % 30.0)) < 4.0
                    if y in (0, 1):
                        dm.set(x, y, z, MONOLITH)
                    elif y in (2, 3, 4) and not is_rib and r < r_out - 0.5 and abs((ang % 30.0) - 15.0) < 3.5:
                        face = "north" if abs(dz) >= abs(dx) else "east"
                        dm.decor(x, y, z, ROSE_WINDOW, facing=face, mode=1)
                    elif is_rib:
                        dm.set(x, y, z, OBS_BRICK if y % 2 == 0 else ARCH_TRIM)
                    elif r <= r_in + 0.8 and (y % 4 == 2):
                        dm.set(x, y, z, LUM_MOSAIC)  # Glowing interior dome coffers!
                    else:
                        dm.set(x, y, z, MONOLITH if y % 3 == 0 else ASHLAR)
    # Oculus Lantern Ring & Crown Pinnacle (y=20..25 -> World Y=63 -> 64 blocks tall!)
    for y in range(20, 25):
        for z in range(dc - 6, dc + 7):
            for x in range(dc - 6, dc + 7):
                r = math.hypot(x - dc, z - dc)
                if 3.6 <= r <= 5.4:
                    if y in (21, 22) and (x == dc or z == dc):
                        dm.set(x, y, z, DOME_GLASS)
                    else:
                        dm.set(x, y, z, KEYSTONE if y == 24 else OBS_BRICK)
    # 4 Oculus Crown Obelisks + Suspended Censers inside the dome!
    for ox, oz in ((4, 0), (-4, 0), (0, 4), (0, -4)):
        dm.decor(dc + ox, 25, dc + oz, CONDUIT_OBELISK, facing="south", mode=2)
        dm.hanging_censer(dc + ox, 20, dc + oz, chain_len=5, prop=CHAIN_CENSER, facing="south")
    # Incoming vertical DOWN Jigsaw matching rotunda (19, 37, 1) -> local (18, 0, 0)
    dm.jigsaw(18, 0, 0, "down_north", name=f"{MOD_ID}:pantheon_dome", target="minecraft:empty", pool="minecraft:empty", final_state=MONOLITH)
    pieces["dome"] = dm

    # -----------------------------------------------------------------------
    # Piece 3: MONUMENTAL HEXASTYLE PORTICO (Depth 1 South, 25 x 30 x 17) at (7, 0, 39)
    # -----------------------------------------------------------------------
    pt = PieceBuilder(f"{sid}_portico", 25, 30, 17)
    build_base_crypt_undercroft(pt, 1, 23, 0, 12, wall_blk=MONOLITH, floor_blk=FLAGSTONE, trim_blk=ASHLAR)
    pt.fill(0, 0, 13, 24, 7, 16, MONOLITH)
    carve_crypt_passage_z(pt, 12, 0, 10)
    pt.chest(5, 2, 6, "east", lt_clois)
    pt.chest(19, 2, 6, "west", lt_clois)

    # Grand Pantheon Exterior Steps (z=13..16, rising y=8 -> y=10)
    pt.fill(2, 8, 13, 22, 8, 15, MONOLITH)
    pt.fill(2, 9, 13, 22, 9, 14, FLAGSTONE)
    for x in range(3, 22):
        pt.stair(x, 8, 16, MONOLITH_STAIRS, "north", half="bottom")
        pt.stair(x, 9, 15, MONOLITH_STAIRS, "north", half="bottom")
        pt.fill_air(x, 9, 16, x, 13, 16)
        pt.fill_air(x, 10, 15, x, 13, 15)

    # Portico Floor & Carpeted Processional
    pt.fill(1, 9, 0, 23, 9, 14, FLAGSTONE)
    for z in range(0, 15):
        pt.set(12, 9, z, CRIMSON_RUNE if z % 2 == 0 else KEYSTONE)
        if 1 <= z <= 13:
            pt.decor(12, 10, z, VELVET_CARPET, facing="south", mode=1)

    # 6 Colossal Hexastyle Facade Columns (z=13, x=2, 6, 10, 14, 18, 22; y=10..21) + 4 Flanking Side Columns
    for fx in (2, 6, 10, 14, 18, 22):
        pt.pillar(fx, 10, 20, 13, FLUTED_COL)
        pt.set(fx, 21, 13, KEYSTONE)
    for fz in (3, 8):
        pt.pillar(2, 10, 20, fz, FLUTED_COL)
        pt.pillar(22, 10, 20, fz, FLUTED_COL)
        pt.set(2, 21, fz, KEYSTONE)
        pt.set(22, 21, fz, KEYSTONE)
    # Entablature & Monumental Triangular Pediment (y=22..29)
    pt.fill(1, 22, 0, 23, 23, 14, MONOLITH)
    for step in range(7):
        lx, rx = 1 + step * 2, 23 - step * 2
        y_p = 23 + step
        if lx <= rx:
            pt.fill(lx, y_p, 0, rx, y_p, 14, MONOLITH if step < 6 else KEYSTONE)
            if step >= 1:
                pt.fill_air(lx + 1, y_p, 1, rx - 1, y_p, 13)  # Hollow attic behind pediment
    pt.rose_window_z(12, 25, 14, radius=2, facing="south")
    pt.decor(12, 29, 14, CONDUIT_OBELISK, facing="south", mode=2)
    pt.decor(4, 10, 11, EFFIGY_STATUE, facing="south", mode=1)
    pt.decor(20, 10, 11, EFFIGY_STATUE, facing="south", mode=1)
    pt.decor(8, 10, 11, BRAZIER_CRIMSON, facing="south", mode=1)
    pt.decor(16, 10, 11, BRAZIER_CRIMSON, facing="south", mode=1)
    pt.hanging_censer(12, 22, 7, chain_len=3, prop=CHAIN_CENSER, facing="south")

    pt.jigsaw(12, 10, 0, "north_up", name=f"{MOD_ID}:pantheon_portico", target="minecraft:empty", pool="minecraft:empty", final_state=AIR)
    pieces["portico"] = pt

    # -----------------------------------------------------------------------
    # Piece 4: NORTH ZEALOT SANCTUM EXEDRA (Depth 1 North, 25 x 30 x 17) at (7, 0, -17)
    # -----------------------------------------------------------------------
    sn = PieceBuilder(f"{sid}_sanctum", 25, 30, 17)
    build_base_crypt_undercroft(sn, 1, 23, 1, 16, wall_blk=MONOLITH, floor_blk=FLAGSTONE, trim_blk=ASHLAR)
    sn.fill(0, 0, 0, 24, 8, 16, MONOLITH)
    sn.fill(4, 1, 3, 20, 1, 15, FLAGSTONE)
    sn.fill_air(4, 2, 3, 20, 6, 15)
    carve_crypt_passage_z(sn, 12, 12, 16)
    sn.chest(7, 2, 4, "south", lt_reliq)
    sn.chest(17, 2, 4, "south", lt_reliq)
    sn.decor(12, 2, 4, TROPHY_PLINTH, facing="south", mode=2)
    sn.spawner(12, 2, 9, MOB_FANATIC_ACOLYTE, spawn_count=1, max_nearby=3)

    # Semicircular Sanctum Exedra Shell & Half-Dome (center 12, 16; r=10..11.5)
    sn.fill(1, 9, 1, 23, 9, 16, FLAGSTONE)
    for y in range(10, 23):
        for z in range(1, 17):
            for x in range(1, 24):
                r = math.hypot(x - 12, z - 16)
                if 9.5 <= r <= 11.4:
                    sn.set(x, y, z, ARCH_TRIM if y in (10, 22) else MONOLITH)
                elif r < 9.5:
                    sn.clear(x, y, z)
    for step in range(7):
        y_d = 23 + step
        rad = 11.4 * math.sqrt(max(0.05, 1.0 - (step / 6.8) ** 2))
        prev_rad = 11.4 * math.sqrt(max(0.05, 1.0 - (max(0, step - 1) / 6.8) ** 2))
        r_inner = max(0.0, rad - 3.4) if step < 6 else 0.0
        for z in range(1, 17):
            for x in range(1, 24):
                r = math.hypot(x - 12, z - 16)
                if r_inner <= r <= max(rad, prev_rad - 1.5) and r <= rad + 0.5:
                    sn.set(x, y_d, z, OBS_BRICK if step % 2 == 0 else MONOLITH)
    sn.rose_window_z(12, 16, 5, radius=3, facing="south")
    # High Zealot Throne-Altar Dais
    sn.fill(8, 10, 7, 16, 10, 11, OBS_BRICK)
    sn.stair(11, 10, 12, MONOLITH_STAIRS, "north", half="bottom")
    sn.stair(12, 10, 12, MONOLITH_STAIRS, "north", half="bottom")
    sn.stair(13, 10, 12, MONOLITH_STAIRS, "north", half="bottom")
    sn.decor(12, 11, 8, SEAL_MONOLITH, facing="south", mode=2)
    sn.decor(9, 11, 8, CONDUIT_OBELISK, facing="south", mode=2)
    sn.decor(15, 11, 8, CONDUIT_OBELISK, facing="south", mode=2)
    sn.decor(12, 11, 10, LECTERN, facing="south", mode=1)
    sn.chest(9, 11, 10, "south", lt_reliq)
    sn.chest(15, 11, 10, "south", lt_reliq)
    sn.chest(5, 10, 14, "east", lt_reliq)
    sn.decor(19, 10, 14, VAULT_LOCKBOX, facing="west", mode=1)
    sn.hanging_censer(12, 27, 12, chain_len=4, prop=BONE_CHANDELIER, facing="south")

    sn.jigsaw(12, 10, 16, "south_up", name=f"{MOD_ID}:pantheon_sanctum", target="minecraft:empty", pool="minecraft:empty", final_state=AIR)
    pieces["sanctum"] = sn

    # -----------------------------------------------------------------------
    # Pieces 5 & 6: WEST & EAST EXEDRA PAVILIONS (Depth 1, 17 x 28 x 25) at (-17,0,7) & (39,0,7)
    # -----------------------------------------------------------------------
    for side in ("w", "e"):
        is_w = side == "w"
        ex = PieceBuilder(f"{sid}_exedra_{side}", 17, 28, 25)
        build_base_crypt_undercroft(ex, 1, 15, 1, 23, wall_blk=MONOLITH, floor_blk=FLAGSTONE, trim_blk=ASHLAR)
        ex.fill(0, 0, 0, 16, 8, 24, MONOLITH)
        join_x = 16 if is_w else 0
        arc_cx = 16 if is_w else 0
        carve_crypt_passage_x(ex, 4 if is_w else 0, 16 if is_w else 12, 12)
        ex.chest(5 if is_w else 11, 2, 10, "south", lt_clois)
        ex.spawner(8, 2, 12, MOB_FANATIC_FLAGELLANT if is_w else MOB_GARGOYLE, spawn_count=1, max_nearby=3)

        ex.fill(0, 9, 1, 16, 9, 23, FLAGSTONE)
        for y in range(10, 21):
            for z in range(1, 24):
                for x in range(0, 17):
                    r = math.hypot(x - arc_cx, z - 12)
                    if 9.5 <= r <= 11.4:
                        ex.set(x, y, z, ARCH_TRIM if y in (10, 20) else MONOLITH)
                    elif r < 9.5:
                        ex.clear(x, y, z)
        for step in range(7):
            y_d = 21 + step
            rad = 11.4 * math.sqrt(max(0.05, 1.0 - (step / 6.8) ** 2))
            prev_rad = 11.4 * math.sqrt(max(0.05, 1.0 - (max(0, step - 1) / 6.8) ** 2))
            r_inner = max(0.0, rad - 3.4) if step < 6 else 0.0
            for z in range(1, 24):
                for x in range(0, 17):
                    r = math.hypot(x - arc_cx, z - 12)
                    if r_inner <= r <= max(rad, prev_rad - 1.5) and r <= rad + 0.5:
                        ex.set(x, y_d, z, OBS_BRICK if step % 2 == 0 else MONOLITH)

        end_x = 5 if is_w else 11
        in_face = "east" if is_w else "west"
        ex.rose_window_x(end_x, 15, 12, radius=2, facing="west" if is_w else "east")
        sh_x = 8
        ex.decor(sh_x, 10, 12, EFFIGY_STATUE if is_w else RESONANCE_BELL, facing=in_face, mode=2 if not is_w else 1)
        ex.decor(sh_x, 10, 9, BRAZIER_BLACK if is_w else BRAZIER_CYAN, facing=in_face, mode=1)
        ex.decor(sh_x, 10, 15, BRAZIER_BLACK if is_w else BRAZIER_CYAN, facing=in_face, mode=1)
        ex.decor(sh_x + (2 if is_w else -2), 10, 12, LECTERN if is_w else WAYSTONE, facing=in_face, mode=1)
        ex.chest(sh_x, 10, 6, "south", lt_clois if is_w else lt_reliq)
        ex.chest(sh_x, 10, 18, "north", lt_clois if is_w else lt_reliq)
        ex.hanging_censer(11 if is_w else 5, 25, 12, chain_len=4, prop=CHAIN_CENSER, facing="south")
        ex.jigsaw(
            join_x, 10, 12,
            "east_up" if is_w else "west_up",
            name=f"{MOD_ID}:pantheon_e{side}",
            target="minecraft:empty",
            pool="minecraft:empty",
            final_state=AIR,
        )
        pieces[f"exedra_{side}"] = ex

    return {
        "id": sid,
        "en_name": "Obsidian Pantheon of the Zealots",
        "it_name": "Pantheon d'Ossidiana degli Zeloti",
        "pieces": pieces,
        "start_piece": "rotunda",
        "size": 3,
        "max_distance_from_center": 96,
        "start_height": -8,
        "entrance_local": ("portico", (12, 10, 14)),
        "biomes": [
            f"{MOD_ID}:v3_crys_sovereign_crown_plateau",
            f"{MOD_ID}:v3_crys_fanatic_cathedral_wastes",
            f"{MOD_ID}:v3_crys_chrome_monolith_plains",
            f"{MOD_ID}:v3_crys_prismatic_quartz_spirelands",
            f"{MOD_ID}:v3_volc_shattered_gloss_monoliths",
            f"{MOD_ID}:obsidian_spire_highlands",
        ],
        "spawns": [
            {"type": MOB_FANATIC_ACOLYTE, "weight": 11, "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 3}},
            {"type": MOB_FANATIC_CHORISTER, "weight": 9, "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}},
            {"type": MOB_FANATIC_FLAGELLANT, "weight": 7, "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}},
            {"type": MOB_FANATIC_WARDEN, "weight": 5, "count": 1},
            {"type": MOB_CULTIST, "weight": 8, "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2}},
            {"type": MOB_WRAITH, "weight": 5, "count": 1},
        ],
    }


# ---------------------------------------------------------------------------
# Strict MC 26.4 Chest Loot Tables (6 distinct themed cathedral tables)
# ---------------------------------------------------------------------------


def _loot_item(name: str, weight: int, min_c: int | None = None, max_c: int | None = None) -> dict[str, Any]:
    ent: dict[str, Any] = {"type": "minecraft:item", "name": name, "weight": weight}
    if min_c is not None and max_c is not None:
        ent["modifier"] = {
            "type": "minecraft:set_count",
            "count": {"type": "minecraft:uniform", "min": min_c, "max": max_c},
        }
    return ent


def build_loot_tables() -> dict[str, dict[str, Any]]:
    tables: dict[str, dict[str, Any]] = {}

    def add_table(name: str, pools: list[dict[str, Any]]) -> None:
        tables[name] = {
            "type": "minecraft:chest",
            "random_sequence": f"{MOD_ID}:chests/{name}",
            "pools": pools,
        }

    # 1. Grand Basilica — Sanctuary
    add_table("v3_str_col_cathedral_grand_basilica_sanctuary", [
        {
            "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
            "entries": [
                _loot_item(f"{MOD_ID}:processed_latex_orb", 10, 2, 5),
                _loot_item(f"{MOD_ID}:cult_goo_glaive", 4),
                _loot_item(f"{MOD_ID}:tactical_gas_mask", 4),
                _loot_item(f"{MOD_ID}:v3_decor_chain_censer", 7, 1, 3),
                _loot_item(f"{MOD_ID}:v3_decor_rose_window", 7, 1, 4),
                _loot_item(f"{MOD_ID}:v3_decor_velvet_altar_carpet", 8, 2, 6),
                _loot_item(f"{MOD_ID}:v3_decor_ornate_temple_lectern", 5, 1, 2),
            ],
        },
        {
            "rolls": {"type": "minecraft:uniform", "min": 3, "max": 5},
            "entries": [
                _loot_item(f"{MOD_ID}:elastium_ingot", 10, 3, 7),
                _loot_item(f"{MOD_ID}:chrome_ferrite_ingot", 9, 3, 7),
                _loot_item(f"{MOD_ID}:cinnabar_crystal", 9, 2, 6),
                _loot_item(f"{MOD_ID}:rubber_steel_ingot", 10, 3, 8),
                _loot_item(f"{MOD_ID}:vulcanized_rubber", 10, 5, 12),
                _loot_item(f"{MOD_ID}:v3_struct_vulcanized_ashlar_bricks", 8, 8, 16),
            ],
        },
        {
            "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
            "entries": [
                _loot_item("minecraft:diamond", 7, 1, 4),
                _loot_item("minecraft:golden_apple", 8, 1, 2),
                _loot_item("minecraft:amethyst_shard", 9, 4, 10),
                _loot_item("minecraft:crying_obsidian", 7, 2, 6),
            ],
        },
    ])

    # 2. Grand Basilica — Subterranean Reliquary Vault
    add_table("v3_str_col_cathedral_grand_basilica_vault", [
        {
            "rolls": {"type": "minecraft:uniform", "min": 3, "max": 4},
            "entries": [
                _loot_item(f"{MOD_ID}:aether_elastomer_shard", 7, 1, 3),
                _loot_item(f"{MOD_ID}:ferro_polymer_plate", 8, 2, 5),
                _loot_item(f"{MOD_ID}:rubber_steel_chestplate", 4),
                _loot_item(f"{MOD_ID}:rubber_steel_blade", 5),
                _loot_item(f"{MOD_ID}:rubber_rope_launcher", 5),
                _loot_item(f"{MOD_ID}:v3_decor_fanatic_effigy_statue", 6, 1, 2),
                _loot_item(f"{MOD_ID}:v3_decor_cracked_vault_lockbox", 6, 1, 2),
                _loot_item(f"{MOD_ID}:obsidian_relic_pedestal", 5, 1, 2),
            ],
        },
        {
            "rolls": {"type": "minecraft:uniform", "min": 3, "max": 5},
            "entries": [
                _loot_item(f"{MOD_ID}:processed_latex_orb", 10, 3, 7),
                _loot_item(f"{MOD_ID}:abyssal_latexite_ingot", 9, 2, 6),
                _loot_item(f"{MOD_ID}:polished_obsidian_quartz", 9, 3, 8),
                _loot_item(f"{MOD_ID}:elastium_sheet", 8, 3, 6),
                _loot_item(f"{MOD_ID}:amethyst_latex_geode_core", 8, 2, 4),
                _loot_item(f"{MOD_ID}:black_liquid_latex_bucket", 6),
            ],
        },
        {
            "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
            "entries": [
                _loot_item("minecraft:diamond", 8, 2, 5),
                _loot_item("minecraft:netherite_scrap", 3, 1, 2),
                _loot_item("minecraft:golden_apple", 8, 1, 3),
                _loot_item("minecraft:enchanted_golden_apple", 1),
                _loot_item("minecraft:obsidian", 8, 4, 10),
            ],
        },
    ])

    # 3. Crimson Abbey — Choir & Cloister
    add_table("v3_str_col_cathedral_crimson_abbey_choir", [
        {
            "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
            "entries": [
                _loot_item(f"{MOD_ID}:vulcanite_ingot", 10, 3, 7),
                _loot_item(f"{MOD_ID}:cinnabar_crystal", 10, 3, 8),
                _loot_item(f"{MOD_ID}:molten_latex_bucket", 6),
                _loot_item(f"{MOD_ID}:v3_decor_obsidian_brazier_crimson", 7, 1, 3),
                _loot_item(f"{MOD_ID}:v3_struct_molten_grouted_temple_bricks", 8, 6, 14),
                _loot_item(f"{MOD_ID}:chain_bolas", 7, 2, 5),
            ],
        },
        {
            "rolls": {"type": "minecraft:uniform", "min": 3, "max": 4},
            "entries": [
                _loot_item(f"{MOD_ID}:rubber_steel_ingot", 10, 4, 9),
                _loot_item(f"{MOD_ID}:vulcanized_rubber", 10, 5, 12),
                _loot_item(f"{MOD_ID}:chrome_ferrite_plate", 8, 2, 5),
                _loot_item(f"{MOD_ID}:crimson_crystal_cluster", 8, 2, 5),
                _loot_item(f"{MOD_ID}:steel_ring", 8, 3, 8),
            ],
        },
        {
            "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
            "entries": [
                _loot_item("minecraft:diamond", 7, 1, 4),
                _loot_item("minecraft:golden_apple", 8, 1, 2),
                _loot_item("minecraft:blaze_powder", 8, 3, 7),
                _loot_item("minecraft:gilded_blackstone", 7, 2, 6),
            ],
        },
    ])

    # 4. Crimson Abbey — Relic Treasury
    add_table("v3_str_col_cathedral_crimson_abbey_treasury", [
        {
            "rolls": {"type": "minecraft:uniform", "min": 3, "max": 4},
            "entries": [
                _loot_item(f"{MOD_ID}:aether_elastomer_ingot", 4, 1, 2),
                _loot_item(f"{MOD_ID}:vulcanite_crystal", 9, 2, 6),
                _loot_item(f"{MOD_ID}:ferro_polymer_ingot", 9, 3, 6),
                _loot_item(f"{MOD_ID}:rubber_steel_maul", 5),
                _loot_item(f"{MOD_ID}:rubber_steel_helmet", 5),
                _loot_item(f"{MOD_ID}:cult_goo_glaive", 5),
                _loot_item(f"{MOD_ID}:molten_latex_bucket", 7),
                _loot_item(f"{MOD_ID}:v3_struct_crimson_rune_tile", 7, 2, 6),
            ],
        },
        {
            "rolls": {"type": "minecraft:uniform", "min": 3, "max": 5},
            "entries": [
                _loot_item(f"{MOD_ID}:processed_latex_orb", 10, 3, 7),
                _loot_item(f"{MOD_ID}:rubber_steel_ingot", 10, 4, 10),
                _loot_item(f"{MOD_ID}:prismatic_amber_gem", 8, 2, 5),
                _loot_item(f"{MOD_ID}:cured_resin_amber_block", 8, 2, 4),
                _loot_item(f"{MOD_ID}:latex_tank_small", 5, 1, 2),
            ],
        },
        {
            "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
            "entries": [
                _loot_item("minecraft:diamond", 8, 2, 5),
                _loot_item("minecraft:netherite_scrap", 3, 1, 2),
                _loot_item("minecraft:golden_apple", 8, 1, 3),
                _loot_item("minecraft:enchanted_golden_apple", 1),
                _loot_item("minecraft:magma_cream", 8, 3, 7),
            ],
        },
    ])

    # 5. Obsidian Pantheon — Subterranean Cloister
    add_table("v3_str_col_cathedral_obsidian_pantheon_cloister", [
        {
            "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
            "entries": [
                _loot_item(f"{MOD_ID}:polished_obsidian_quartz", 10, 3, 8),
                _loot_item(f"{MOD_ID}:phosphor_crystal", 9, 3, 7),
                _loot_item(f"{MOD_ID}:silicone_beryl_crystal", 9, 2, 6),
                _loot_item(f"{MOD_ID}:v3_decor_emissive_rune_pedestal", 7, 1, 2),
                _loot_item(f"{MOD_ID}:v3_decor_crystal_resonance_bell", 6, 1, 2),
                _loot_item(f"{MOD_ID}:liquid_goo_bucket", 6),
            ],
        },
        {
            "rolls": {"type": "minecraft:uniform", "min": 3, "max": 5},
            "entries": [
                _loot_item(f"{MOD_ID}:elastium_ingot", 10, 3, 8),
                _loot_item(f"{MOD_ID}:chrome_ferrite_ingot", 10, 3, 8),
                _loot_item(f"{MOD_ID}:obsidian_latex_crystal", 9, 2, 5),
                _loot_item(f"{MOD_ID}:vulcanized_rubber", 10, 5, 12),
                _loot_item(f"{MOD_ID}:v3_struct_chiseled_sovereign_keystone", 7, 2, 6),
            ],
        },
        {
            "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
            "entries": [
                _loot_item("minecraft:diamond", 7, 1, 4),
                _loot_item("minecraft:golden_apple", 8, 1, 2),
                _loot_item("minecraft:amethyst_shard", 10, 5, 12),
                _loot_item("minecraft:ender_pearl", 7, 2, 4),
            ],
        },
    ])

    # 6. Obsidian Pantheon — High Zealot Reliquary
    add_table("v3_str_col_cathedral_obsidian_pantheon_reliquary", [
        {
            "rolls": {"type": "minecraft:uniform", "min": 3, "max": 4},
            "entries": [
                _loot_item(f"{MOD_ID}:aether_elastomer_shard", 7, 2, 4),
                _loot_item(f"{MOD_ID}:prismatic_amber_gem", 9, 2, 6),
                _loot_item(f"{MOD_ID}:abyssal_latexite_ingot", 9, 3, 7),
                _loot_item(f"{MOD_ID}:rubber_steel_leggings", 4),
                _loot_item(f"{MOD_ID}:rubber_steel_boots", 4),
                _loot_item(f"{MOD_ID}:rubber_steel_blade", 5),
                _loot_item(f"{MOD_ID}:v3_decor_ancient_seal_monolith", 6, 1, 2),
                _loot_item(f"{MOD_ID}:obsidian_relic_pedestal", 5, 1, 2),
            ],
        },
        {
            "rolls": {"type": "minecraft:uniform", "min": 3, "max": 5},
            "entries": [
                _loot_item(f"{MOD_ID}:processed_latex_orb", 10, 3, 7),
                _loot_item(f"{MOD_ID}:ferro_polymer_plate", 9, 2, 5),
                _loot_item(f"{MOD_ID}:rubber_steel_ingot", 10, 4, 10),
                _loot_item(f"{MOD_ID}:amethyst_latex_geode_core", 8, 2, 4),
                _loot_item(f"{MOD_ID}:elastium_sheet", 8, 3, 6),
            ],
        },
        {
            "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
            "entries": [
                _loot_item("minecraft:diamond", 8, 2, 5),
                _loot_item("minecraft:netherite_scrap", 3, 1, 2),
                _loot_item("minecraft:golden_apple", 8, 1, 3),
                _loot_item("minecraft:enchanted_golden_apple", 1),
                _loot_item("minecraft:crying_obsidian", 8, 4, 8),
            ],
        },
    ])

    return tables


# ---------------------------------------------------------------------------
# Strict Automated Validator + Full 3D MC 26.4 Jigsaw Assembly Simulator
# ---------------------------------------------------------------------------


def validate_and_simulate(
    cathedral: dict[str, Any],
    valid_latex_blocks: set[str],
    valid_loot_tables: set[str],
) -> dict[str, Any]:
    sid = cathedral["id"]
    pieces: dict[str, PieceBuilder] = cathedral["pieces"]
    start_key: str = cathedral["start_piece"]

    # Map pool name -> piece key (every pool in our cathedrals has 1 deterministic piece)
    pool_to_piece: dict[str, str] = {}
    for pk in pieces:
        pool_to_piece[f"{MOD_ID}:{sid}_{pk}"] = pk
        if pk == start_key:
            pool_to_piece[f"{MOD_ID}:{sid}_start"] = pk

    # 1. Per-piece checks: bounds, valid blocks, liquid containment, float=0 BFS, chest/spawner rules
    piece_stats: dict[str, dict[str, Any]] = {}
    total_chests_pieces = 0
    total_spawners_pieces = 0
    referenced_tables: set[str] = set()

    for pk, pb in pieces.items():
        pb.finalize_connections()
        assert 1 <= pb.sx <= MAX_PIECE_DIM and 1 <= pb.sy <= MAX_PIECE_DIM and 1 <= pb.sz <= MAX_PIECE_DIM

        non_air: set[tuple[int, int, int]] = set()
        seeds: set[tuple[int, int, int]] = set()
        chests = 0
        spawners = 0

        for pos, (bid, props, be) in pb.grid.items():
            if bid.startswith(f"{MOD_ID}:"):
                assert bid in valid_latex_blocks, f"[{pb.piece_id}] Invalid latexcraft block: {bid}"
            elif bid.startswith("minecraft:"):
                assert bid != "minecraft:chain", f"[{pb.piece_id}] Forbidden legacy minecraft:chain!"
            else:
                raise AssertionError(f"[{pb.piece_id}] Unexpected namespace: {bid}")

            if bid != AIR:
                non_air.add(pos)
                if pos[1] == 0:
                    seeds.add(pos)

            # Check fluid containment
            if bid in FLUID_BLOCKS:
                assert props.get("level") == "0", f"[{pb.piece_id}] Fluid must have level=0 at {pos}"
                x, y, z = pos
                assert pb.get_id(x, y - 1, z) not in (AIR, MOLTEN_LATEX), f"[{pb.piece_id}] Fluid floor leak at {pos}"
                for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nb = pb.get_id(x + ox, y, z + oz)
                    assert nb != AIR, f"[{pb.piece_id}] Fluid side leak at {pos} -> ({x+ox},{y},{z+oz})"

            # Check floor-prop support (braziers, carpets, lecterns, statues, chests)
            if bid in (
                BRAZIER_BLACK, BRAZIER_CRIMSON, BRAZIER_CYAN, VELVET_CARPET, LECTERN,
                EFFIGY_STATUE, BANNER_TOTEM, RUNE_PEDESTAL, OFFERING_BASIN,
                SEAL_MONOLITH, TROPHY_PLINTH, VAULT_LOCKBOX, WAYSTONE, CHEST,
            ):
                below = pb.get_id(pos[0], pos[1] - 1, pos[2])
                assert below not in (AIR, MOLTEN_LATEX) and below not in STAIR_BLOCKS and below not in SLAB_BLOCKS and below not in DECOR_PROPS_ALL, (
                    f"[{pb.piece_id}] Prop {bid} at {pos} sits on non-solid {below}"
                )

            if bid == CHEST:
                chests += 1
                assert pb.get_id(pos[0], pos[1] + 1, pos[2]) == AIR, f"[{pb.piece_id}] Blocked chest at {pos}"
                assert be is not None and "LootTable" in be
                lt = be["LootTable"].value
                assert lt in valid_loot_tables, f"[{pb.piece_id}] Unknown loot table {lt}"
                referenced_tables.add(lt)

            if bid == SPAWNER:
                spawners += 1
                assert be is not None and be["id"].value == "minecraft:mob_spawner"
                assert 1 <= be["SpawnCount"].value <= 2
                assert 1 <= be["MaxNearbyEntities"].value <= 4
                assert be["MinSpawnDelay"].value >= 200

        # 6-neighbor BFS from y=0 -> ZERO floating blocks per piece!
        assert seeds, f"[{pb.piece_id}] Empty y=0 foundation!"
        vis = set(seeds)
        q = collections.deque(seeds)
        while q:
            cx, cy, cz = q.popleft()
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                nb = (cx + dx, cy + dy, cz + dz)
                if nb in non_air and nb not in vis:
                    vis.add(nb)
                    q.append(nb)
        floating = non_air - vis
        assert not floating, (
            f"[{pb.piece_id}] {len(floating)} floating blocks! Sample: "
            + str([(p, pb.get_id(*p)) for p in list(floating)[:8]])
        )

        total_chests_pieces += chests
        total_spawners_pieces += spawners
        piece_stats[pk] = {
            "file": f"{pb.piece_id}.nbt",
            "size": [pb.sx, pb.sy, pb.sz],
            "non_air_blocks": len(non_air),
            "chests": chests,
            "spawners": spawners,
        }

    # 2. Full 3D MC 26.4 Jigsaw Assembly Simulation across ALL 4 base rotations (0, 90, 180, 270 deg)
    canonical_assembled_world: dict[tuple[int, int, int], str] = {}
    canonical_instances: list[dict[str, Any]] = []
    span = (0, 0, 0)
    assembled_chests = 0
    assembled_spawners = 0

    for base_rot in range(4):
        # Placed piece record: (pk, rot, origin_xyz)
        placed: list[tuple[str, int, tuple[int, int, int]]] = [(start_key, base_rot, (0, 0, 0))]
        queue: collections.deque[tuple[int, int]] = collections.deque([(0, 0)])  # (placed_idx, depth)

        def piece_bbox(pk: str, rot: int, orig: tuple[int, int, int]) -> tuple[int, int, int, int, int, int]:
            pb = pieces[pk]
            rsx = pb.sx if rot % 2 == 0 else pb.sz
            rsz = pb.sz if rot % 2 == 0 else pb.sx
            return (orig[0], orig[1], orig[2], orig[0] + rsx - 1, orig[1] + pb.sy - 1, orig[2] + rsz - 1)

        def extract_jigsaws(pk: str, rot: int) -> list[dict[str, Any]]:
            pb = pieces[pk]
            out = []
            for (x, y, z), (bid, props, be) in pb.grid.items():
                if bid == JIGSAW and be is not None:
                    rx, ry, rz = rot_pos_cw(x, y, z, pb.sx, pb.sz, rot)
                    ori = rot_orientation_cw(props["orientation"], rot)
                    front, top = ori.split("_", 1)
                    out.append({
                        "pos": (rx, ry, rz),
                        "front": front,
                        "top": top,
                        "name": be["name"].value,
                        "target": be["target"].value,
                        "pool": be["pool"].value,
                        "joint": be["joint"].value,
                        "final_state": be["final_state"].value,
                    })
            return out

        while queue:
            p_idx, depth = queue.popleft()
            if depth >= cathedral["size"]:
                continue
            pk, prot, porig = placed[p_idx]
            for jg in extract_jigsaws(pk, prot):
                pool = jg["pool"]
                if pool == "minecraft:empty":
                    continue
                assert pool in pool_to_piece, f"[{sid}] Unknown pool {pool}"
                child_pk = pool_to_piece[pool]
                jwx = porig[0] + jg["pos"][0]
                jwy = porig[1] + jg["pos"][1]
                jwz = porig[2] + jg["pos"][2]
                fdx, fdy, fdz = DIR_DELTA[jg["front"]]
                tx, ty, tz = jwx + fdx, jwy + fdy, jwz + fdz
                want_front = OPPOSITE_DIR[jg["front"]]

                matched = None
                for crot in range(4):
                    for cjg in extract_jigsaws(child_pk, crot):
                        if cjg["name"] != jg["target"]:
                            continue
                        if cjg["front"] != want_front:
                            continue
                        if cjg["joint"] == "aligned" and cjg["top"] != jg["top"]:
                            continue
                        corig = (tx - cjg["pos"][0], ty - cjg["pos"][1], tz - cjg["pos"][2])
                        matched = (child_pk, crot, corig)
                        break
                    if matched is not None:
                        break
                assert matched is not None, (
                    f"[{sid}] rot={base_rot*90}: Failed to mate jigsaw {jg} from {pk} -> {child_pk}"
                )
                # Verify disjoint bounding box against ALL already-placed pieces
                cb = piece_bbox(*matched)
                for other in placed:
                    ob = piece_bbox(*other)
                    overlap = (
                        cb[0] <= ob[3] and cb[3] >= ob[0]
                        and cb[1] <= ob[4] and cb[4] >= ob[1]
                        and cb[2] <= ob[5] and cb[5] >= ob[2]
                    )
                    assert not overlap, (
                        f"[{sid}] rot={base_rot*90}: BBox overlap between {matched[0]} {cb} and {other[0]} {ob}"
                    )
                new_idx = len(placed)
                placed.append(matched)
                queue.append((new_idx, depth + 1))

        # Assemble complete voxel grid for this rotation
        world: dict[tuple[int, int, int], str] = {}
        chest_coords: list[tuple[int, int, int]] = []
        spawner_count = 0
        min_x = min_y = min_z = 10**9
        max_x = max_y = max_z = -10**9

        for pk, rot, orig in placed:
            pb = pieces[pk]
            for (x, y, z), (bid, _props, be) in pb.grid.items():
                rx, ry, rz = rot_pos_cw(x, y, z, pb.sx, pb.sz, rot)
                wp = (orig[0] + rx, orig[1] + ry, orig[2] + rz)
                final_bid = be["final_state"].value if (bid == JIGSAW and be is not None) else bid
                assert wp not in world, f"[{sid}] Coordinate collision at {wp}"
                world[wp] = final_bid
                if final_bid != AIR:
                    min_x = min(min_x, wp[0])
                    max_x = max(max_x, wp[0])
                    min_y = min(min_y, wp[1])
                    max_y = max(max_y, wp[1])
                    min_z = min(min_z, wp[2])
                    max_z = max(max_z, wp[2])
                if final_bid == CHEST:
                    chest_coords.append(wp)
                elif final_bid == SPAWNER:
                    spawner_count += 1

        if base_rot == 0:
            span = (max_x - min_x + 1, max_y - min_y + 1, max_z - min_z + 1)
            canonical_assembled_world = world
            assembled_chests = len(chest_coords)
            assembled_spawners = spawner_count
            canonical_instances = [
                {"piece": pk, "origin": list(orig), "size": [pieces[pk].sx, pieces[pk].sy, pieces[pk].sz]}
                for pk, _r, orig in placed
            ]

            # 3. 3D 2-Block-Tall Player Walkability BFS from Grand Entrance -> ALL Chests!
            ent_pk, ent_local = cathedral["entrance_local"]
            ent_orig = next(orig for pk, _r, orig in placed if pk == ent_pk)
            start_pos = (ent_orig[0] + ent_local[0], ent_orig[1] + ent_local[1], ent_orig[2] + ent_local[2])

            passable = {AIR, VELVET_CARPET, SCONCE_MOLTEN, SCONCE_BIOLUM, CHAIN_CENSER, CAGE_LANTERN, BONE_CHANDELIER, CHAIN}
            non_stand = {AIR, MOLTEN_LATEX, VELVET_CARPET, SCONCE_MOLTEN, SCONCE_BIOLUM}

            def can_stand(p: tuple[int, int, int]) -> bool:
                feet = world.get(p, AIR)
                head = world.get((p[0], p[1] + 1, p[2]), AIR)
                below = world.get((p[0], p[1] - 1, p[2]), AIR)
                if feet in STAIR_BLOCKS:
                    return head in passable and world.get((p[0], p[1] + 2, p[2]), AIR) in passable
                return feet in passable and head in passable and below not in non_stand

            assert can_stand(start_pos), f"[{sid}] Entrance {start_pos} not walkable!"
            wvis = {start_pos}
            wq = collections.deque([start_pos])
            while wq:
                cx_w, cy_w, cz_w = wq.popleft()
                for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    for dy in (0, 1, -1, -2):
                        nb = (cx_w + dx, cy_w + dy, cz_w + dz)
                        if nb in wvis:
                            continue
                        if dy == 1 and world.get((cx_w, cy_w + 2, cz_w), AIR) not in passable:
                            continue
                        if can_stand(nb):
                            wvis.add(nb)
                            wq.append(nb)

            unreachable = [
                c for c in chest_coords
                if not any(abs(v[0] - c[0]) + abs(v[2] - c[2]) <= 2 and abs(v[1] - c[1]) <= 1 for v in wvis)
            ]
            assert not unreachable, (
                f"[{sid}] {len(unreachable)}/{len(chest_coords)} chests unreachable from entrance {start_pos}: {unreachable}"
            )

    return {
        "id": sid,
        "en_name": cathedral["en_name"],
        "it_name": cathedral["it_name"],
        "unique_pieces": len(pieces),
        "assembled_pieces": len(canonical_instances),
        "assembled_footprint": {"x": span[0], "y": span[1], "z": span[2]},
        "chests": assembled_chests,
        "spawners": assembled_spawners,
        "referenced_loot_tables": sorted(referenced_tables),
        "piece_details": piece_stats,
        "world_grid": canonical_assembled_world,
    }


# ---------------------------------------------------------------------------
# Optional Visual QA Renderer (Top-Down + Isometric + Cross-Section PNGs)
# ---------------------------------------------------------------------------


BLOCK_RGB: dict[str, tuple[int, int, int]] = {
    ASHLAR: (62, 58, 72),
    ASHLAR_STAIRS: (72, 68, 84),
    ASHLAR_SLAB: (72, 68, 84),
    ASHLAR_WALL: (68, 62, 80),
    MONOLITH: (36, 32, 44),
    MONOLITH_STAIRS: (44, 40, 54),
    MONOLITH_SLAB: (44, 40, 54),
    MONOLITH_WALL: (48, 44, 58),
    RELIEF: (86, 72, 98),
    CRACKED: (52, 48, 60),
    WEATHERED: (56, 54, 66),
    MOLTEN_BRICK: (118, 44, 48),
    FLUTED_COL: (96, 90, 114),
    ARCH_TRIM: (110, 96, 128),
    KEYSTONE: (168, 138, 88),
    FLAGSTONE: (76, 72, 88),
    OBS_BRICK: (28, 22, 34),
    OBS_STAIRS: (34, 28, 42),
    OBS_SLAB: (34, 28, 42),
    OBS_WALL: (40, 32, 48),
    MOLTEN_BASALT: (165, 58, 36),
    CRIMSON_RUNE: (224, 46, 82),
    CALDERA_PILLAR: (88, 48, 62),
    DOME_GLASS: (66, 212, 228),
    LUM_MOSAIC: (84, 218, 232),
    MOLTEN_LATEX: (245, 92, 28),
    ROSE_WINDOW: (218, 68, 168),
    RED_STAINED_GLASS: (208, 36, 58),
    PURPLE_STAINED_GLASS: (146, 52, 206),
    VELVET_CARPET: (158, 22, 46),
    BRAZIER_CRIMSON: (255, 84, 42),
    BRAZIER_BLACK: (146, 68, 232),
    BRAZIER_CYAN: (52, 236, 245),
    CONDUIT_OBELISK: (196, 118, 255),
    SEAL_MONOLITH: (236, 72, 126),
    CHEST: (224, 174, 62),
    SPAWNER: (72, 186, 152),
    EFFIGY_STATUE: (148, 138, 162),
    LECTERN: (196, 146, 74),
    BONE_CHANDELIER: (242, 216, 152),
    CHAIN_CENSER: (218, 176, 112),
    RESONANCE_BELL: (118, 232, 246),
}


def render_qa_previews(summaries: list[dict[str, Any]], out_dir: pathlib.Path) -> None:
    from PIL import Image, ImageDraw

    out_dir.mkdir(parents=True, exist_ok=True)
    sheet_panels: list[Image.Image] = []

    for s in summaries:
        world: dict[tuple[int, int, int], str] = s["world_grid"]
        non_air = [(p, b) for p, b in world.items() if b != AIR]
        min_x = min(p[0] for p, _ in non_air)
        max_x = max(p[0] for p, _ in non_air)
        min_y = min(p[1] for p, _ in non_air)
        max_y = max(p[1] for p, _ in non_air)
        min_z = min(p[2] for p, _ in non_air)
        max_z = max(p[2] for p, _ in non_air)
        sx = max_x - min_x + 1
        sy = max_y - min_y + 1
        sz = max_z - min_z + 1

        # 1) Top-Down Height-Shaded Map
        scale = 4
        td = Image.new("RGB", (sx * scale, sz * scale), (14, 12, 18))
        td_px = td.load()
        top_map: dict[tuple[int, int], tuple[int, str]] = {}
        for (x, y, z), b in non_air:
            k = (x - min_x, z - min_z)
            if k not in top_map or y > top_map[k][0]:
                top_map[k] = (y, b)
        for (gx, gz), (gy, b) in top_map.items():
            base = BLOCK_RGB.get(b, (104, 96, 118))
            shade = 0.58 + 0.55 * ((gy - min_y) / max(1, sy - 1))
            col = tuple(min(255, int(c * shade)) for c in base)
            for oy in range(scale):
                for ox in range(scale):
                    td_px[gx * scale + ox, gz * scale + oy] = col

        # 2) Isometric 3D Exterior Render
        iso_w, iso_h = 460, 420
        iso = Image.new("RGB", (iso_w, iso_h), (16, 14, 24))
        idraw = ImageDraw.Draw(iso)
        ox0 = iso_w // 2
        oy0 = iso_h - 42
        # Painter's sort back-to-front by (x + z, y)
        ordered = sorted(non_air, key=lambda item: (item[0][0] + item[0][2], item[0][1]))
        step_x = 2.6
        step_y = 1.4
        step_v = 3.2
        cx_m = (min_x + max_x) / 2.0
        cz_m = (min_z + max_z) / 2.0
        for (x, y, z), b in ordered:
            rx = x - cx_m
            rz = z - cz_m
            ry = y - min_y
            px = int(ox0 + (rx - rz) * step_x)
            py = int(oy0 + (rx + rz) * step_y - ry * step_v)
            if 2 <= px < iso_w - 2 and 2 <= py < iso_h - 2:
                base = BLOCK_RGB.get(b, (104, 96, 118))
                shade = 0.65 + 0.42 * (ry / max(1, sy - 1))
                col = tuple(min(255, int(c * shade)) for c in base)
                idraw.rectangle((px - 1, py - 2, px + 1, py + 1), fill=col)

        # 3) Center Cutaway Cross-Section (X-Y slice at mid Z showing crypt, nave, vaults, spire/dome!)
        mid_z = (min_z + max_z) // 2
        cs = Image.new("RGB", (sx * scale, sy * scale), (12, 10, 16))
        cs_px = cs.load()
        for (x, y, z), b in non_air:
            if abs(z - mid_z) <= 1:
                gx = x - min_x
                gy = (sy - 1) - (y - min_y)
                base = BLOCK_RGB.get(b, (104, 96, 118))
                shade = 1.0 if z == mid_z else 0.52
                col = tuple(min(255, int(c * shade)) for c in base)
                for oy in range(scale):
                    for ox in range(scale):
                        if z == mid_z or cs_px[gx * scale + ox, gy * scale + oy] == (12, 10, 16):
                            cs_px[gx * scale + ox, gy * scale + oy] = col

        # Composite horizontal triptych for this cathedral
        pad = 16
        hdr = 30
        pw = td.width + iso.width + cs.width + pad * 4
        ph = max(td.height, iso.height, cs.height) + hdr + pad * 2
        panel = Image.new("RGB", (pw, ph), (22, 18, 30))
        pdraw = ImageDraw.Draw(panel)
        fp = s["assembled_footprint"]
        title = f"{s['en_name']} ({s['id']}) - {fp['x']}x{fp['y']}x{fp['z']} | {s['unique_pieces']} pieces ({s['assembled_pieces']} placed) | {s['chests']} chests | {s['spawners']} spawners"
        pdraw.text((pad, 8), title, fill=(242, 224, 245))
        panel.paste(td, (pad, hdr + pad))
        panel.paste(iso, (pad * 2 + td.width, hdr + pad))
        panel.paste(cs, (pad * 3 + td.width + iso.width, hdr + pad))
        panel.save(out_dir / f"{s['id']}_qa.png")
        sheet_panels.append(panel)

    # Combined 3-Cathedral Master Sheet
    mw = max(p.width for p in sheet_panels)
    mh = sum(p.height for p in sheet_panels) + 12 * (len(sheet_panels) - 1)
    sheet = Image.new("RGB", (mw, mh), (12, 10, 16))
    y_off = 0
    for p in sheet_panels:
        sheet.paste(p, (0, y_off))
        y_off += p.height + 12
    sheet.save(out_dir / "v3_colossal_cathedrals_sheet.png")


# ---------------------------------------------------------------------------
# Main Generation Pipeline
# ---------------------------------------------------------------------------


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate the 3 Colossal LatexCraft V3 Fanatic Cathedrals")
    ap.add_argument("--render-qa", action="store_true", help="Render visual QA preview PNGs into build/qa_structures_v3/")
    args = ap.parse_args()

    # Load live registered latexcraft blockstates & item IDs for 100% zero-defect validation
    valid_latex_blocks = {
        f"{MOD_ID}:{p.stem}" for p in (ASSETS_ROOT / "blockstates").glob("*.json")
    }
    valid_latex_items = {
        f"{MOD_ID}:{p.stem}" for p in (ASSETS_ROOT / "items").glob("*.json")
    }
    assert len(valid_latex_blocks) >= 300, f"Unexpectedly few blockstates: {len(valid_latex_blocks)}"

    # 1. Build & validate all 6 MC 26.4 chest loot tables
    loot_tables = build_loot_tables()
    valid_loot_ids: set[str] = set()
    for lt_name, lt_doc in loot_tables.items():
        seen_items: set[str] = set()
        for pool in lt_doc["pools"]:
            for ent in pool["entries"]:
                item_id = ent["name"]
                assert item_id not in seen_items, f"Duplicate loot item {item_id} in {lt_name}"
                seen_items.add(item_id)
                assert item_id != f"{MOD_ID}:latex_tree_seeds", f"Boss seed leak in {lt_name}"
                if item_id.startswith(f"{MOD_ID}:"):
                    assert item_id in valid_latex_items, f"Unknown latexcraft loot item {item_id} in {lt_name}"
        lt_path = DATA_ROOT / "loot_table" / "chests" / f"{lt_name}.json"
        write_json_nobom(lt_path, lt_doc)
        valid_loot_ids.add(f"{MOD_ID}:chests/{lt_name}")

    # 2. Build, verify, simulate & emit all 3 Colossal Cathedrals
    cathedrals = [
        build_grand_basilica(),
        build_crimson_abbey(),
        build_obsidian_pantheon(),
    ]

    summaries: list[dict[str, Any]] = []
    all_referenced_tables: set[str] = set()

    for cath in cathedrals:
        sid = cath["id"]
        summary = validate_and_simulate(cath, valid_latex_blocks, valid_loot_ids)
        summaries.append(summary)
        all_referenced_tables.update(summary["referenced_loot_tables"])

        # Emit .nbt pieces (flat under data/latexcraft/structure/v3_str_col_cathedral_*.nbt)
        for pk, pb in cath["pieces"].items():
            pb.save(DATA_ROOT / "structure" / f"{pb.piece_id}.nbt")

            # Emit corresponding template_pool JSON
            pool_doc = {
                "fallback": "minecraft:empty",
                "elements": [
                    {
                        "weight": 1,
                        "element": {
                            "element_type": "minecraft:single_pool_element",
                            "location": f"{MOD_ID}:{pb.piece_id}",
                            "processors": {"processors": []},
                            "projection": "rigid",
                        },
                    }
                ],
            }
            write_json_nobom(DATA_ROOT / "worldgen" / "template_pool" / f"{pb.piece_id}.json", pool_doc)
            if pk == cath["start_piece"]:
                write_json_nobom(DATA_ROOT / "worldgen" / "template_pool" / f"{sid}_start.json", pool_doc)

        # Emit per-cathedral biome tag (has_structure/v3_str_col_cathedral_*.json)
        biome_tag_doc = {"replace": False, "values": cath["biomes"]}
        write_json_nobom(DATA_ROOT / "tags" / "worldgen" / "biome" / "has_structure" / f"{sid}.json", biome_tag_doc)

        # Emit worldgen/structure/<sid>.json (MC 26.4 Jigsaw schema)
        struct_doc = {
            "type": "minecraft:jigsaw",
            "biomes": f"#{MOD_ID}:has_structure/{sid}",
            "liquid_settings": "ignore_waterlogging",
            "max_distance_from_center": cath["max_distance_from_center"],
            "project_start_to_heightmap": "WORLD_SURFACE_WG",
            "size": cath["size"],
            "spawn_overrides": {
                "monster": {
                    "bounding_box": "full",
                    "spawns": cath["spawns"],
                }
            },
            "start_height": {"absolute": cath["start_height"]},
            "start_pool": f"{MOD_ID}:{sid}_start",
            "step": "surface_structures",
            "terrain_adaptation": "beard_thin",
            "use_expansion_hack": False,
        }
        write_json_nobom(DATA_ROOT / "worldgen" / "structure" / f"{sid}.json", struct_doc)

    # Verify ZERO orphaned chest loot tables among our 6 tables!
    orphans = valid_loot_ids - all_referenced_tables
    assert not orphans, f"Unreferenced cathedral chest loot tables: {orphans}"

    # 3. Emit worldgen/structure_set/v3_str_col_cathedrals.json (verify unique salt across ALL sets!)
    ss_dir = DATA_ROOT / "worldgen" / "structure_set"
    existing_salts = set()
    for p in ss_dir.glob("*.json"):
        if p.stem == STRUCTURE_SET_ID:
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        existing_salts.add(int(doc["placement"]["salt"]))
    assert STRUCTURE_SET_SALT not in existing_salts, f"Salt collision: {STRUCTURE_SET_SALT}"

    ss_doc = {
        "placement": {
            "type": "minecraft:random_spread",
            "exclusion_zone": {
                "chunk_count": 6,
                "other_set": f"{MOD_ID}:mega_boss_dungeons",
            },
            "salt": STRUCTURE_SET_SALT,
            "separation": STRUCTURE_SET_SEPARATION,
            "spacing": STRUCTURE_SET_SPACING,
        },
        "structures": [
            {"structure": f"{MOD_ID}:{c['id']}", "weight": 3}
            for c in cathedrals
        ],
    }
    write_json_nobom(ss_dir / f"{STRUCTURE_SET_ID}.json", ss_doc)

    # 4. Emit tools/v3_fragments/lc2_str_colossal_1.json (V3_FRAGMENT_SCHEMA compliant!)
    frag_tags: dict[str, list[str]] = {
        f"{MOD_ID}:worldgen/structure/v3_colossal_cathedrals": [f"{MOD_ID}:{c['id']}" for c in cathedrals],
        f"{MOD_ID}:worldgen/structure/v3_colossal_structures": [f"{MOD_ID}:{c['id']}" for c in cathedrals],
    }
    for c in cathedrals:
        frag_tags[f"{MOD_ID}:worldgen/biome/has_structure/{c['id']}"] = list(c["biomes"])

    lang_en = {f"structure.{MOD_ID}.{c['id']}": c["en_name"] for c in cathedrals}
    lang_it = {f"structure.{MOD_ID}.{c['id']}": c["it_name"] for c in cathedrals}

    fragment_doc = {
        "schema_version": 1,
        "worker": "lc2-str-colossal-1",
        "lang_en": lang_en,
        "lang_it": lang_it,
        "tags": frag_tags,
        "structure_sets": [
            {
                "id": f"{MOD_ID}:{STRUCTURE_SET_ID}",
                "tier": "colossal",
                "spacing": STRUCTURE_SET_SPACING,
                "separation": STRUCTURE_SET_SEPARATION,
                "salt": STRUCTURE_SET_SALT,
                "structures": [f"{MOD_ID}:{c['id']}" for c in cathedrals],
            }
        ],
        "structures": [
            {
                "id": f"{MOD_ID}:{s['id']}",
                "tier": "colossal",
                "structure_set": f"{MOD_ID}:{STRUCTURE_SET_ID}",
                "unique_pieces": s["unique_pieces"],
                "assembled_pieces": s["assembled_pieces"],
                "assembled_footprint": s["assembled_footprint"],
                "chests": s["chests"],
                "spawners": s["spawners"],
                "loot_tables": s["referenced_loot_tables"],
                "piece_details": s["piece_details"],
            }
            for s in summaries
        ],
    }
    write_json_nobom(FRAG_PATH, fragment_doc)

    # 5. Optional QA Visual Render
    if args.render_qa:
        render_qa_previews(summaries, MOD_ROOT / "build" / "qa_structures_v3")

    # Summary Output
    print("=== Colossal Fanatic Cathedrals Generation & Verification PASS ===")
    for s in summaries:
        fp = s["assembled_footprint"]
        print(
            f"  [OK] {s['id']}: {fp['x']}x{fp['y']}x{fp['z']} | "
            f"{s['unique_pieces']} unique NBTs ({s['assembled_pieces']} assembled) | "
            f"{s['chests']} chests (100% walkable) | {s['spawners']} spawners | 0 floating | 0 invalid blocks"
        )
    print(f"  [OK] structure_set: {STRUCTURE_SET_ID}.json (spacing={STRUCTURE_SET_SPACING}, sep={STRUCTURE_SET_SEPARATION}, salt={STRUCTURE_SET_SALT})")
    print(f"  [OK] fragment: {FRAG_PATH.relative_to(MOD_ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
